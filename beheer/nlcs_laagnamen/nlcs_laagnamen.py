#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nlcs_laagnamen — haalt van NLCS-objecten de LAAGNAAM + de CONCEPT-URI op van ÉÉN
hoofdgroep, rechtstreeks van het NLCS-SPARQL-endpoint (Laces).

Endpoint-invoer: je geeft de (http-)publicatielink; de tool maakt er https van en
plakt /sparql erachter.

Login (Laces access token = key + secret, HTTP Basic-auth):
  - staan NLCS_KEY en NLCS_SECRET als omgevingsvariabele, dan gebruikt de tool die;
  - anders vraagt hij ze met een VERBORGEN prompt (getpass).
  De token wordt alleen in het geheugen gebruikt: nooit op schijf, nooit geprint.

Subcommando's:
  hoofdgroepen --endpoint <link>
        Lijst de beschikbare hoofdgroepcodes (met aantal objecten).
  laagnamen    --endpoint <link> --hoofdgroep <CODE> [--out <bestand.csv>]
        Laagnaam + concept-URI voor die hoofdgroep (CSV).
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

# %HG% = hoofdgroepcode (gevalideerd op [A-Za-z0-9]).
Q_LAAGNAMEN = PREFIXES + """
SELECT DISTINCT ?laagnaam ?objectURI
WHERE {
  ?NLCSObjectTopConcept a owl:Class .
  ?NLCSObjectTopConcept skos:prefLabel "NLCS-object" .
  ?hoofdgroepURI rdfs:subClassOf ?NLCSObjectTopConcept .
  ?hoofdgroepURI skos:prefLabel ?hoofdgroep .
  ?objectURI rdfs:subClassOf+ ?hoofdgroepURI .
  ?objectURI skos:prefLabel ?omschrijving .
  FILTER (?hoofdgroep = "%HG%") .
  OPTIONAL {
    ?objectURI rdfs:subClassOf ?bnodeStatus .
    ?bnodeStatus owl:onProperty nlcs:580a54a5-3f8e-4d92-afac-24eb23707884 .
    OPTIONAL { ?bnodeStatus owl:hasValue/skos:prefLabel ?StatusValue . }
    BIND( COALESCE(?StatusValue, "*") AS ?status) .
  }
  OPTIONAL {
    ?objectURI rdfs:subClassOf ?bnodeDiscipline .
    ?bnodeDiscipline owl:onProperty nlcs:d01031dc-9abe-47d3-9656-17185c986709 .
    OPTIONAL { ?bnodeDiscipline owl:hasValue/skos:prefLabel ?DisciplineValue . }
    BIND( COALESCE(?DisciplineValue, "**") AS ?discipline) .
  }
  OPTIONAL {
    FILTER(CONTAINS(?omschrijving, "-"))
    BIND(STRAFTER(?omschrijving, "-") AS ?bewerking)
  }
  BIND ("_" AS ?underscore) .
  BIND ("_" AS ?underscore2) .
  BIND ("_" AS ?underscore3) .
  BIND ("_" AS ?underscore4) .
  BIND ("_" AS ?underscore5) .
  BIND ("_" AS ?underscore6) .
  BIND ("_" AS ?underscore7) .
  BIND ("_" AS ?underscore8) .
  BIND ("-" AS ?streepje) .
  BIND (IF(CONTAINS(?omschrijving, "-"), STRBEFORE(?omschrijving, "-"), ?omschrijving) AS ?objectClean) .
  BIND (STRBEFORE(?objectClean, "_") AS ?objectAttempt) .
  BIND (IF(?objectAttempt != "", ?objectAttempt, ?objectClean) AS ?object) .
  BIND (IF(?objectAttempt != "", STRAFTER(?objectClean, "_"), 1/0) AS ?rest) .
  BIND (STRBEFORE(?rest, "_") AS ?subobject01Attempt) .
  BIND (IF(?subobject01Attempt != "", ?subobject01Attempt, ?rest) AS ?subobject01) .
  BIND (IF(?subobject01Attempt != "", STRAFTER(?rest, "_"), 1/0) AS ?rest2) .
  BIND (STRBEFORE(?rest2, "_") AS ?subobject02Attempt) .
  BIND (IF(?subobject02Attempt != "", ?subobject02Attempt, ?rest2) AS ?subobject02) .
  BIND (IF(?subobject02Attempt != "", STRAFTER(?rest2, "_"), 1/0) AS ?rest3) .
  BIND (STRBEFORE(?rest3, "_") AS ?subobject03Attempt) .
  BIND (IF(?subobject03Attempt != "", ?subobject03Attempt, ?rest3) AS ?subobject03) .
  BIND (IF(?subobject03Attempt != "", STRAFTER(?rest3, "_"), 1/0) AS ?rest4) .
  BIND (STRBEFORE(?rest4, "_") AS ?subobject04Attempt) .
  BIND (IF(?subobject04Attempt != "", ?subobject04Attempt, ?rest4) AS ?subobject04) .
  BIND (IF(?subobject04Attempt != "", STRAFTER(?rest4, "_"), 1/0) AS ?rest5) .
  BIND (STRBEFORE(?rest5, "_") AS ?subobject05Attempt) .
  BIND (IF(?subobject05Attempt != "", ?subobject05Attempt, ?rest5) AS ?subobject05) .
  BIND (CONCAT(STR(?status), STR(?underscore), STR(?discipline), STR(?underscore2),
               STR(?hoofdgroep), STR(?underscore3), STR(?object),
               IF(BOUND(?subobject01), CONCAT(STR(?underscore4), STR(?subobject01)), ""),
               IF(BOUND(?subobject02), CONCAT(STR(?underscore5), STR(?subobject02)), ""),
               IF(BOUND(?subobject03), CONCAT(STR(?underscore6), STR(?subobject03)), ""),
               IF(BOUND(?subobject04), CONCAT(STR(?underscore7), STR(?subobject04)), ""),
               IF(BOUND(?subobject05), CONCAT(STR(?underscore8), STR(?subobject05)), ""),
               IF(BOUND(?bewerking), CONCAT(STR(?streepje), STR(?bewerking)), ""))
        AS ?laagnaam) .
}
ORDER BY ?laagnaam
"""

# %HG% = hoofdgroepcode. Objecten van de hoofdgroep + hun directe (IRI-)ouderobject
# (voor de objectenboom / LCA-plaatsing van symbolen).
Q_OBJECTTREE = PREFIXES + """
SELECT DISTINCT ?hg ?objectURI ?objLabel ?parentURI WHERE {
  ?top a owl:Class ; skos:prefLabel "NLCS-object" .
  ?hg rdfs:subClassOf ?top ; skos:prefLabel "%HG%" .
  ?objectURI rdfs:subClassOf+ ?hg ; skos:prefLabel ?objLabel .
  OPTIONAL {
    ?objectURI rdfs:subClassOf ?parentURI .
    ?parentURI rdfs:subClassOf* ?hg .
    FILTER(isIRI(?parentURI))
  }
}
"""

# %HG% = hoofdgroepcode. Per object de NEUTRALE (fase-loze) symbolen: de concrete
# symbolen ONDER de placeholder/familie (owl:onClass), zonder nlcs:Fase. De
# gefaseerde B-/N-/V-/T-varianten (met nlcs:Fase) worden bewust overgeslagen.
Q_SYMBOLEN = PREFIXES + """
SELECT DISTINCT ?objectURI ?sym ?symLabel WHERE {
  ?top a owl:Class ; skos:prefLabel "NLCS-object" .
  ?hg rdfs:subClassOf ?top ; skos:prefLabel "%HG%" .
  ?objectURI rdfs:subClassOf+ ?hg .
  ?objectURI rdfs:subClassOf ?bn .
  ?bn owl:onProperty <https://w3id.org/nen2660/def#isDescribedBy> ; owl:onClass ?ph .
  ?symtop skos:prefLabel "Symbool" .
  ?ph rdfs:subClassOf* ?symtop .
  ?sym rdfs:subClassOf+ ?ph ; skos:prefLabel ?symLabel .
  FILTER NOT EXISTS { ?sym nlcs:Fase ?f }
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


def cmd_laagnamen(args) -> int:
    code = args.hoofdgroep.strip()
    if not re.fullmatch(r"[A-Za-z0-9]{1,8}", code):
        print("FOUT: hoofdgroepcode mag alleen letters/cijfers bevatten (bv. AL, RI).",
              file=sys.stderr)
        return 2
    endpoint = normalize_endpoint(args.endpoint)
    print(f"Endpoint:   {endpoint}")
    print(f"Hoofdgroep: {code}")
    key, secret = get_credentials(endpoint)
    query = Q_LAAGNAMEN.replace("%HG%", code)
    out = run_sparql(endpoint, query, key, secret)
    header, data = _parse_csv(out)
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="") as f:
            f.write(out if out.endswith("\n") else out + "\n")
        print(f"\n{len(data)} rij(en) geschreven naar: {args.out}")
    else:
        print()
        sys.stdout.write(out if out.endswith("\n") else out + "\n")
    # korte preview naar stderr zodat stdout zuivere CSV blijft bij --out leeg
    for r in data[:10]:
        laag = r[0] if r else ""
        uri = r[1] if len(r) > 1 else ""
        print(f"  {laag}   <{uri}>", file=sys.stderr)
    if len(data) > 10:
        print(f"  ... (+{len(data) - 10} meer)", file=sys.stderr)
    print(f"Totaal: {len(data)} object(en) in hoofdgroep {code}.", file=sys.stderr)
    return 0


DEFAULT_OUTDIR = r"C:\Users\100289\OneDrive - CROW\Documents\GitHub\NLCSacc\tabellen"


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


def cmd_objectsymbolen(args) -> int:
    """Objectenboom van één hoofdgroep met per object de neutrale (fase-loze)
    symbolen. Een gedeeld symbool staat niet bij elk object maar één keer bij het
    bovenliggende (gemeenschappelijke) object; over takken heen op hoofdgroep-niveau.
    Uitvoer = Excel (object-rij + symboolrijen eronder)."""
    code = args.hoofdgroep.strip()
    if not re.fullmatch(r"[A-Za-z0-9]{1,8}", code):
        print("FOUT: hoofdgroepcode mag alleen letters/cijfers bevatten (bv. VH, RI).",
              file=sys.stderr)
        return 2
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
    except ImportError:
        print("FOUT: 'openpyxl' ontbreekt (nodig voor Excel). Installeer met: "
              "python -m pip install openpyxl", file=sys.stderr)
        return 2

    endpoint = normalize_endpoint(args.endpoint)
    print(f"Endpoint:   {endpoint}")
    print(f"Hoofdgroep: {code}")
    key, secret = get_credentials(endpoint)

    _, obj_rows = _parse_csv(run_sparql(endpoint, Q_OBJECTTREE.replace("%HG%", code),
                                        key, secret))
    _, sym_rows = _parse_csv(run_sparql(endpoint, Q_SYMBOLEN.replace("%HG%", code),
                                        key, secret))
    if not obj_rows:
        print(f"FOUT: geen objecten gevonden voor hoofdgroep '{code}'.", file=sys.stderr)
        return 1

    # kolomvolgorde: [hg, objectURI, objLabel, parentURI] / [objectURI, sym, symLabel]
    hg_uri = obj_rows[0][0]
    label, parent = {}, {}
    for r in obj_rows:
        o, lbl, par = r[1], r[2], (r[3] if len(r) > 3 else "")
        label[o] = lbl
        if par and par != o and par != hg_uri and parent.get(o) in (None, hg_uri):
            parent[o] = par
        parent.setdefault(o, hg_uri)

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

    sym2objs, symlabel = {}, {}
    for r in sym_rows:
        o, s, sl = r[0], r[1], r[2]
        sym2objs.setdefault(s, set()).add(o)
        symlabel[s] = sl

    placed = {}
    n_uniek = n_hoist = n_hg = 0
    for s, objs in sym2objs.items():
        target = lca(objs)
        placed.setdefault(target, []).append((symlabel[s], s))
        if len(objs) == 1:
            n_uniek += 1
        elif target == hg_uri:
            n_hg += 1
        else:
            n_hoist += 1

    rows = []  # (soort, naam, uri)
    if placed.get(hg_uri):
        rows.append(("hoofdgroep", code, ""))
        for sl, su in sorted(set(placed[hg_uri])):
            rows.append(("symbool", sl, su))
    for o in sorted(label, key=lambda u: _objectnaam(code, label[u])):
        rows.append(("object", _objectnaam(code, label[o]), ""))
        for sl, su in sorted(set(placed.get(o, []))):
            rows.append(("symbool", sl, su))

    out = args.out or os.path.join(DEFAULT_OUTDIR, f"objectsymbolen-{code}.xlsx")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    wb = Workbook(); ws = wb.active; ws.title = code
    ws.append(["soort", "naam", "symbool-URI"])
    for c in ws[1]:
        c.font = Font(bold=True); c.fill = PatternFill("solid", fgColor="D6E4F0")
    hgfill = PatternFill("solid", fgColor="FFE103")
    objfill = PatternFill("solid", fgColor="EAF1FA")
    for soort, naam, uri in rows:
        ws.append([soort, naam, uri])
        if soort == "object":
            for c in ws[ws.max_row]:
                c.font = Font(bold=True); c.fill = objfill
        elif soort == "hoofdgroep":
            for c in ws[ws.max_row]:
                c.font = Font(bold=True); c.fill = hgfill
    ws.column_dimensions["A"].width = 11
    ws.column_dimensions["B"].width = 50
    ws.column_dimensions["C"].width = 72
    ws.freeze_panes = "A2"
    wb.save(out)

    n_sym = sum(1 for r in rows if r[0] == "symbool")
    print(f"\nOK: {len(label)} objecten, {len(sym2objs)} neutrale symbolen "
          f"({n_sym} symboolrijen) -> {out}", file=sys.stderr)
    print(f"  uniek: {n_uniek} | opgetild naar ouder: {n_hoist} | "
          f"hoofdgroep-niveau: {n_hg}", file=sys.stderr)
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

    l = sub.add_parser("laagnamen", help="Laagnaam + concept-URI voor één hoofdgroep.")
    l.add_argument("--endpoint", required=True,
                   help="Publicatielink (http-link mag; wordt https + /sparql).")
    l.add_argument("--hoofdgroep", required=True, help="Hoofdgroepcode, bv. AL of RI.")
    l.add_argument("--out", default=None, help="CSV-uitvoerbestand (anders naar stdout).")
    l.set_defaults(func=cmd_laagnamen)

    s = sub.add_parser("objectsymbolen",
                       help="Objectenboom + neutrale (fase-loze) symbolen -> Excel.")
    s.add_argument("--endpoint", required=True,
                   help="Publicatielink (http-link mag; wordt https + /sparql).")
    s.add_argument("--hoofdgroep", required=True, help="Hoofdgroepcode, bv. VH of RI.")
    s.add_argument("--out", default=None,
                   help="Excel-uitvoerbestand (default "
                        "...NLCSacc/tabellen/objectsymbolen-<HG>.xlsx).")
    s.set_defaults(func=cmd_objectsymbolen)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
