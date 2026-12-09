#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nlcs_laagnamen — haalt per NLCS-hoofdgroep de OBJECTENBOOM met de NEUTRALE
(fase-loze) SYMBOLEN op en schrijft die naar Excel, rechtstreeks van het
NLCS-SPARQL-endpoint (Laces).

Endpoint-invoer: je geeft de (http-)publicatielink; de tool maakt er https van en
plakt /sparql erachter.

Login (Laces access token = key + secret, HTTP Basic-auth):
  - staan NLCS_KEY en NLCS_SECRET als omgevingsvariabele, dan gebruikt de tool die;
  - anders vraagt hij ze met een VERBORGEN prompt (getpass).
  De token wordt alleen in het geheugen gebruikt: nooit op schijf, nooit geprint.

Subcommando's:
  hoofdgroepen --endpoint <link>
        Lijst de beschikbare hoofdgroepcodes (met aantal objecten).
  objectsymbolen --endpoint <link> --hoofdgroep <CODE> [--out <bestand.xlsx> | --out-dir <map>]
        Objectenboom + neutrale (fase-loze) symbolen (Excel).

Uitvoerlocatie: --out (exact bestand) overschrijft --out-dir (map, autonaam);
zonder beide gaat objectsymbolen naar de default-map (...NLCSdev/ontwikkeling).
"""
import argparse
import base64
import csv
import io
import os
import re
import sys
import urllib.error
import urllib.request

# Gedeelde Laces-tokenopslag (Windows Credential Manager). Bij de frozen .exe wordt
# nlcs_cred meegebundeld; als los script valt hij terug op ../nlcs_token.
try:
    import nlcs_cred
except ImportError:
    sys.path.insert(0, os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "nlcs_token"))
    try:
        import nlcs_cred
    except ImportError:
        nlcs_cred = None

PREFIXES = """PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
PREFIX nlcs: <http://digitalbuildingdata.tech/nlcs/def/>
"""

Q_HOOFDGROEPEN = PREFIXES + """
SELECT ?hoofdgroep (COUNT(DISTINCT ?objectURI) AS ?aantal) WHERE {
  ?top a owl:Class ; skos:prefLabel "NLCS-object" .
  ?hoofdgroepURI rdfs:subClassOf ?top ; skos:prefLabel ?hoofdgroep .
  ?objectURI rdfs:subClassOf+ ?hoofdgroepURI ; skos:prefLabel ?o .
} GROUP BY ?hoofdgroep ORDER BY ?hoofdgroep
"""

# %HG% = hoofdgroepcode. Objectenboom (object + directe IRI-ouder) PLUS de sobject-
# zoekterm: de prefLabel van de SYMBOOL-placeholder waar het object via
# isDescribedBy/onClass naar verwijst (de "zoekfilter-naam"; A...-placeholders zijn
# arceringen en vallen buiten de "Symbool"-subtree).
Q_OBJ_SOBJECT = PREFIXES + """
SELECT DISTINCT ?hg ?objectURI ?objLabel ?parentURI ?sobject WHERE {
  ?top a owl:Class ; skos:prefLabel "NLCS-object" .
  ?hg rdfs:subClassOf ?top ; skos:prefLabel "%HG%" .
  ?objectURI rdfs:subClassOf+ ?hg ; skos:prefLabel ?objLabel .
  OPTIONAL {
    ?objectURI rdfs:subClassOf ?parentURI .
    ?parentURI rdfs:subClassOf* ?hg .
    FILTER(isIRI(?parentURI))
  }
  OPTIONAL {
    ?objectURI rdfs:subClassOf ?bn .
    ?bn owl:onProperty <https://w3id.org/nen2660/def#isDescribedBy> ; owl:onClass ?ph .
    ?symtop skos:prefLabel "Symbool" .
    ?ph rdfs:subClassOf* ?symtop .
    ?ph skos:prefLabel ?sobject .
  }
}
"""

# %HG% = hoofdgroepcode. Per NEUTRAAL (fase-loos) symbool: onder welke object-gekoppelde
# SYMBOOL-placeholder(s) (sobject-zoekterm) het hangt. Een symbool kan onder meerdere
# (geneste) placeholders hangen; de toewijzing aan de juiste (langste/diepste) gebeurt in
# Python. De gefaseerde B-/N-/V-/T-varianten (met nlcs:Fase) worden overgeslagen.
Q_SYM_PH = PREFIXES + """
SELECT DISTINCT ?symURI ?symLabel ?phLabel WHERE {
  ?top a owl:Class ; skos:prefLabel "NLCS-object" .
  ?hg rdfs:subClassOf ?top ; skos:prefLabel "%HG%" .
  ?o rdfs:subClassOf+ ?hg .
  ?o rdfs:subClassOf ?bn .
  ?bn owl:onProperty <https://w3id.org/nen2660/def#isDescribedBy> ; owl:onClass ?ph .
  ?symtop skos:prefLabel "Symbool" .
  ?ph rdfs:subClassOf* ?symtop .
  ?ph skos:prefLabel ?phLabel .
  ?symURI rdfs:subClassOf+ ?ph ; skos:prefLabel ?symLabel .
  FILTER NOT EXISTS { ?symURI nlcs:Fase ?f }
}
"""


def normalize_endpoint(raw: str) -> str:
    """http -> https en /sparql eraan plakken (zonder dubbel toe te voegen)."""
    url = raw.strip()
    if url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    elif not url.startswith("https://"):
        url = "https://" + url.lstrip("/")
    url = url.split("#", 1)[0].split("?", 1)[0].rstrip("/")
    if not url.endswith("/sparql"):
        url += "/sparql"
    return url


def get_credentials(endpoint=None):
    """(key, secret) ophalen. Volgorde:
      1) Windows-kluis op basis van de omgeving (test/acceptance/live) uit de link;
      2) omgevingsvariabelen NLCS_KEY/NLCS_SECRET;
      3) verborgen prompt (getpass).
    Nooit printen, nooit opslaan."""
    if nlcs_cred is not None and endpoint:
        env = nlcs_cred.detect_env(endpoint)
        if env:
            key, secret = nlcs_cred.load_token(env)
            if key and secret:
                print(f"Login: token voor omgeving '{env}' uit de Windows-kluis "
                      f"gebruikt.")
                return key, secret
    key = os.environ.get("NLCS_KEY")
    secret = os.environ.get("NLCS_SECRET")
    if key and secret:
        print("Login: NLCS_KEY/NLCS_SECRET uit omgevingsvariabelen gebruikt.")
        return key, secret
    import getpass
    print("Login voor het NLCS-endpoint (Laces access token). "
          "Invoer blijft verborgen en wordt niet bewaard.")
    try:
        key = key or getpass.getpass("  Access key (username): ")
        secret = secret or getpass.getpass("  Access secret (password): ")
    except (EOFError, KeyboardInterrupt):
        print("\nAfgebroken: geen login ingevoerd.", file=sys.stderr)
        raise SystemExit(1)
    if not key or not secret:
        print("FOUT: key en secret zijn allebei verplicht.", file=sys.stderr)
        raise SystemExit(2)
    return key, secret


def run_sparql(endpoint: str, query: str, key: str, secret: str,
               accept: str = "text/csv") -> str:
    token = base64.b64encode(f"{key}:{secret}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        endpoint, data=query.encode("utf-8"), method="POST",
        headers={
            "Content-Type": "application/sparql-query",
            "Accept": accept,
            "Authorization": "Basic " + token,
            "User-Agent": "nlcs-laagnamen/1.0",
        })
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:400]
        if e.code in (401, 403):
            print("FOUT: login geweigerd (controleer je access key/secret en of je "
                  "rechten op deze publicatie hebt).", file=sys.stderr)
        else:
            print(f"FOUT: endpoint gaf HTTP {e.code}. {body}", file=sys.stderr)
        raise SystemExit(1)
    except urllib.error.URLError as e:
        print(f"FOUT: kan het endpoint niet bereiken ({e.reason}).", file=sys.stderr)
        raise SystemExit(1)


def _parse_csv(text: str):
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return [], []
    return rows[0], rows[1:]


def cmd_hoofdgroepen(args) -> int:
    endpoint = normalize_endpoint(args.endpoint)
    print(f"Endpoint: {endpoint}")
    key, secret = get_credentials(endpoint)
    out = run_sparql(endpoint, Q_HOOFDGROEPEN, key, secret)
    header, data = _parse_csv(out)
    print(f"\nHoofdgroepen ({len(data)}):")
    for r in data:
        code = r[0] if r else ""
        n = r[1] if len(r) > 1 else ""
        print(f"  {code:6} {n:>5} objecten")
    return 0


DEFAULT_OUTDIR = (r"C:\Users\100289\OneDrive - CROW\Documents\GitHub"
                  r"\NLCSdev\ontwikkeling")


def _objectnaam(hg: str, label: str) -> str:
    """HG-<object>_<sub01>_..._<sub05>[-bewerking] uit de prefLabel; zonder
    status/discipline (zoals in de laagnaam-opbouw)."""
    bew = label.split("-", 1)[1] if "-" in label else None
    clean = label.split("-", 1)[0] if "-" in label else label
    segs = clean.split("_")
    naam = hg + "-" + segs[0]
    for s in segs[1:6]:
        naam += "_" + s
    if bew:
        naam += "-" + bew
    return naam


def _bovenliggend(naam: str) -> str:
    """Het bovenliggende object volgens de laagnaam-opbouw: alles vóór het laatste "_"
    (elke extra `_`-sectie is een niveau dieper). Het eerste niveau zonder "_"
    (bv. VH-BEDRIJFSVLOERPLAAT) heeft geen bovenliggend object en geeft ""."""
    i = naam.rfind("_")
    return naam[:i] if i != -1 else ""


def _strip_s(name: str) -> str:
    """Haal de leidende S van de sbibliotheek uit de symboolnaam (SVH- -> VH-)."""
    return name[1:] if name[:1] == "S" else name


def _matcht(symdisp: str, objnaam: str) -> bool:
    """Begint de (S-loze) symboolnaam bij de objectnaam, op een naamgrens?"""
    return (symdisp == objnaam
            or symdisp.startswith(objnaam + "_")
            or symdisp.startswith(objnaam + "-"))


_OPTIE_SUFFIX = re.compile(r"-[^-_]+$")   # een eind-optie (bv. -SO), zonder underscore
_NUM_TOEV = re.compile(r"(?:_\d+)+")      # alleen nummer-segmenten, bv. _01 of _01_02


def _toevoeging(symdisp: str, objnaam: str):
    """Het stuk van de (S-loze) symboolnaam NA de objectnaam, met de optie (-SO e.d.)
    eraf. None als de symboolnaam niet bij de objectnaam begint; "" als het symbool
    (op de optie na) exact de objectnaam is."""
    if not _matcht(symdisp, objnaam):
        return None
    rest = symdisp[len(objnaam):]          # bv. "_01-SO", "_01_KL-SO", "-SO" of ""
    return _OPTIE_SUFFIX.sub("", rest)     # optie eraf -> "_01", "_01_KL", "" ...


def _is_overbodig(symdisp: str, objnaam) -> bool:
    """Voegt het symbool niets toe en hoeft het dus niet in de tabel?
    - De symboolnaam (op de optie na) eindigt op `_KL` → de klein-variant, altijd eruit,
      ongeacht of hij bij de objectnaam past.
    - Of de toevoeging t.o.v. de objectnaam bestaat alleen uit nummer-segmenten
      (`_01`, `_02`, ...). Een lege toevoeging (symbool == objectnaam) telt niet mee.
    objnaam mag None zijn (hoofdgroep-niveau): dan geldt alleen de `_KL`-regel."""
    if _OPTIE_SUFFIX.sub("", symdisp).endswith("_KL"):
        return True
    if objnaam is None:
        return False
    toev = _toevoeging(symdisp, objnaam)
    return bool(toev) and _NUM_TOEV.fullmatch(toev) is not None


_DIM = re.compile(r"^\d+(?:[Xx]\d+)*$")   # puur-numerieke maat, bv. 1000X1200 of 2X1


def _split_naam(naam: str):
    """Splits de naam voor de kolommen E en verder. Het kopstuk (HG-OBJECT, alles
    vóór de eerste "_") wordt genegeerd. Van de resterende segmenten is het eerste de
    *type*-term; een puur-numeriek segment (NxM[xP]) is een *maat* en wordt op de X
    in losse getallen gesplitst; elk ander segment is een *term*.
    Geeft (type, [maat-getallen], [term-segmenten]) terug."""
    rest = naam.split("_")[1:]
    if not rest:
        return "", [], []
    maten, terms = [], []
    for seg in rest[1:]:
        if _DIM.match(seg):
            maten.extend(re.split(r"[Xx]", seg))
        else:
            terms.append(seg)
    return rest[0], maten, terms


def cmd_objectsymbolen(args) -> int:
    """Objectenboom van één hoofdgroep met per object de neutrale (fase-loze) symbolen,
    gekoppeld via de sobject-zoekterm (de symbool-placeholder waar het object naar
    verwijst). Een symbool komt op het LAAGSTE niveau in de boom; hoort het bij meerdere
    objecten met dezelfde sobject, dan op hun gemeenschappelijke bovenliggende object
    (LCA), en over takken heen op hoofdgroep-niveau. De S van de sbibliotheek gaat uit de
    symboolnaam (SVH- -> VH-); symbolen waarvan de naam niet bij de objectnaam past worden
    gemarkeerd. Uitvoer = Excel: kolom A = URI, B = soort, C = naam."""
    code = args.hoofdgroep.strip()
    if not re.fullmatch(r"[A-Za-z0-9]{1,8}", code):
        print("FOUT: hoofdgroepcode mag alleen letters/cijfers bevatten (bv. VH, RI).",
              file=sys.stderr)
        return 2
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        print("FOUT: 'openpyxl' ontbreekt (nodig voor Excel). Installeer met: "
              "python -m pip install openpyxl", file=sys.stderr)
        return 2

    endpoint = normalize_endpoint(args.endpoint)
    print(f"Endpoint:   {endpoint}")
    print(f"Hoofdgroep: {code}")
    key, secret = get_credentials(endpoint)

    obj_rows = list(csv.DictReader(io.StringIO(
        run_sparql(endpoint, Q_OBJ_SOBJECT.replace("%HG%", code), key, secret))))
    sym_rows = list(csv.DictReader(io.StringIO(
        run_sparql(endpoint, Q_SYM_PH.replace("%HG%", code), key, secret))))
    if not obj_rows:
        print(f"FOUT: geen objecten gevonden voor hoofdgroep '{code}'.", file=sys.stderr)
        return 1

    hg_uri = obj_rows[0]["hg"]
    label, parent, sobj_objs = {}, {}, {}
    for r in obj_rows:
        o = r["objectURI"]; lbl = r["objLabel"]; par = (r.get("parentURI") or "").strip()
        sob = (r.get("sobject") or "").strip()
        label[o] = lbl
        if par and par != o and par != hg_uri and parent.get(o) in (None, hg_uri):
            parent[o] = par
        parent.setdefault(o, hg_uri)
        if sob:
            sobj_objs.setdefault(sob, set()).add(o)

    def path(o):
        seq, cur, seen = [], o, set()
        while cur is not None and cur not in seen:
            seen.add(cur); seq.append(cur)
            if cur == hg_uri:
                break
            cur = parent.get(cur, hg_uri)
        return list(reversed(seq))

    def lca(objs):
        common = hg_uri
        for tup in zip(*[path(o) for o in objs]):
            if len(set(tup)) == 1:
                common = tup[0]
            else:
                break
        return common

    # Elk neutraal symbool toewijzen aan de LANGSTE (diepste) object-gekoppelde sobject
    # waar het onder hangt (zo komt NOPPENTEGEL_300X300 bij ...NOPPENTEGEL, niet bij de
    # bredere VERKEERSTEGEL).
    sym_phs, symlabel = {}, {}
    for r in sym_rows:
        su = r["symURI"]; ph = (r.get("phLabel") or "").strip()
        symlabel[su] = r["symLabel"]
        if ph in sobj_objs:
            sym_phs.setdefault(su, set()).add(ph)
    assigned = {su: max(phs, key=len) for su, phs in sym_phs.items() if phs}

    # Plaatsen op de LCA van de objecten met die sobject.
    placed = {}  # targetObjURI (of hg_uri) -> [symURI]
    n_uniek = n_hoist = n_hg = 0
    for su, sob in assigned.items():
        objs = sobj_objs[sob]
        target = lca(objs)
        placed.setdefault(target, []).append(su)
        if target == hg_uri:
            n_hg += 1
        elif len(objs) == 1:
            n_uniek += 1
        else:
            n_hoist += 1

    # Rijen: (uri, soort, naam, mismatch). Symboolnaam zonder S; mismatch = naam past niet
    # bij de objectnaam waar het symbool onder komt. Overbodige symbolen (toevoeging _KL
    # of alleen _NN) worden overgeslagen: de objectnaam volstaat dan al.
    n_overbodig = 0

    def symrow(su, objnaam, boven):
        nonlocal n_overbodig
        disp = _strip_s(symlabel[su])
        if _is_overbodig(disp, objnaam):
            n_overbodig += 1
            return None
        disp = _OPTIE_SUFFIX.sub("", disp)      # optie (-SO, -D, ...) uit de naam
        mism = objnaam is not None and not _matcht(disp, objnaam)
        return (boven, su, "symbool", disp, mism)

    rows = []
    if placed.get(hg_uri):
        rows.append(("", "", "hoofdgroep", code, False))
        for su in sorted(set(placed[hg_uri]), key=lambda u: symlabel[u]):
            r = symrow(su, None, code)   # bovenliggend = hoofdgroep; alleen de _KL-regel
            if r is not None:
                rows.append(r)
    for o in sorted(label, key=lambda u: _objectnaam(code, label[u])):
        objnaam = _objectnaam(code, label[o])
        rows.append((_bovenliggend(objnaam), o, "object", objnaam, False))
        for su in sorted(set(placed.get(o, [])), key=lambda u: symlabel[u]):
            r = symrow(su, objnaam, objnaam)   # bovenliggend = de objectnaam erboven
            if r is not None:
                rows.append(r)

    # Uitvoerlocatie: --out (exact bestand) > --out-dir (map, autonaam) > default-map.
    out = args.out
    if not out:
        base = getattr(args, "out_dir", None) or DEFAULT_OUTDIR
        out = os.path.join(base, f"objectsymbolen-{code}.xlsx")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    # Naam-opsplitsing vanaf kolom E: <type-kolommen> | maat1.. | <term-kolommen>.
    # Kopstuk (HG-OBJECT, vóór de 1e "_") genegeerd; het 1e resterende segment is het
    # "type", elk ander niet-numeriek segment een "term" -> beide krijgen een eigen,
    # uitgelijnde kolom per waarde (waarde zelf in de cel). Een puur-numerieke maat
    # (NxM[xP]) wordt op de X gesplitst in gedeelde maat-kolommen. Object- én
    # symboolrijen worden gelijk behandeld.
    splits = [_split_naam(r[3]) for r in rows]
    maat_n = max((len(m) for _, m, _ in splits), default=0)
    type_order, term_order = [], []
    for typ, _, terms in splits:
        if typ and typ not in type_order:
            type_order.append(typ)
        for t in terms:
            if t not in term_order:
                term_order.append(t)

    wb = Workbook(); ws = wb.active; ws.title = code
    header = (["concept-URI", "naam", "soort", "bovenliggend object"]
              + list(type_order) + [f"maat{i+1}" for i in range(maat_n)]
              + list(term_order))
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True); c.fill = PatternFill("solid", fgColor="D6E4F0")
    hgfill = PatternFill("solid", fgColor="FFE103")
    objfill = PatternFill("solid", fgColor="EAF1FA")
    mismfill = PatternFill("solid", fgColor="FFC7CE")
    n_mism = 0
    for (boven, uri, soort, naam, mism), (typ, maten, terms) in zip(rows, splits):
        tset = set(terms)
        vals = ([uri, naam, soort, boven]
                + [typ if t == typ else "" for t in type_order]
                + [maten[i] if i < len(maten) else "" for i in range(maat_n)]
                + [t if t in tset else "" for t in term_order])
        ws.append(vals)
        cells = ws[ws.max_row]
        if soort == "object":
            for c in cells:
                c.font = Font(bold=True); c.fill = objfill
        elif soort == "hoofdgroep":
            for c in cells:
                c.font = Font(bold=True); c.fill = hgfill
        elif mism:
            n_mism += 1
            for c in cells:
                c.fill = mismfill; c.font = Font(color="9C0006")
    ws.column_dimensions["A"].width = 72
    ws.column_dimensions["B"].width = 50
    ws.column_dimensions["C"].width = 11
    ws.column_dimensions["D"].width = 50
    n_base = 4
    for j in range(len(type_order)):
        ws.column_dimensions[get_column_letter(n_base + 1 + j)].width = 16
    for i in range(maat_n):
        ws.column_dimensions[get_column_letter(n_base + 1 + len(type_order) + i)].width = 8
    for k in range(len(term_order)):
        ws.column_dimensions[
            get_column_letter(n_base + 1 + len(type_order) + maat_n + k)].width = 14
    ws.freeze_panes = "B2"
    wb.save(out)

    n_sym = sum(1 for r in rows if r[2] == "symbool")
    print(f"\nOK: {len(label)} objecten, {len(assigned)} neutrale symbolen "
          f"({n_sym} symboolrijen, {n_overbodig} gefilterd: _KL/_NN) -> {out}",
          file=sys.stderr)
    print(f"  uniek: {n_uniek} | opgetild naar ouder: {n_hoist} | "
          f"hoofdgroep-niveau: {n_hg} | naam-mismatch (gemarkeerd): {n_mism}",
          file=sys.stderr)
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

    ap = argparse.ArgumentParser(
        description="NLCS-objecten: laagnaam + concept-URI per hoofdgroep, van het "
                    "NLCS-SPARQL-endpoint.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    h = sub.add_parser("hoofdgroepen", help="Lijst de beschikbare hoofdgroepcodes.")
    h.add_argument("--endpoint", required=True,
                   help="Publicatielink (http-link mag; wordt https + /sparql).")
    h.set_defaults(func=cmd_hoofdgroepen)

    s = sub.add_parser("objectsymbolen",
                       help="Objectenboom + neutrale (fase-loze) symbolen -> Excel.")
    s.add_argument("--endpoint", required=True,
                   help="Publicatielink (http-link mag; wordt https + /sparql).")
    s.add_argument("--hoofdgroep", required=True, help="Hoofdgroepcode, bv. VH of RI.")
    s.add_argument("--out", default=None,
                   help="Exact Excel-uitvoerbestand (overschrijft --out-dir).")
    s.add_argument("--out-dir", default=None,
                   help="Uitvoermap; schrijft objectsymbolen-<HG>.xlsx daarin. "
                        "Default-map: ...NLCSdev/ontwikkeling.")
    s.set_defaults(func=cmd_objectsymbolen)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
