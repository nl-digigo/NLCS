#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nlcs_object_query - exporteert de NLCS Objectgericht-publicaties naar CSV.

Vanuit de objectgericht-ontologie worden vier publicaties gemaakt. Per publicatie
draait deze tool de bijbehorende SPARQL-query('s) uit `code/nlcs-object` tegen het
endpoint en schrijft de CSV-uitvoer weg.

Publicatie -> query('s)  (de "juiste query bij de juiste publicatie"):
  * vocabulaire   = retrieve-concepts.rq
  * concepten     = retrievePhysicalObjects.rq
  * kenmerken     = retrieveAspectDomeinwaardelijsten.rq + retrieveMaterialen.rq
                    + retrieveActiviteiten.rq
  * domeinwaarden = retrieveDomeinwaarden.rq

Daarnaast zijn er **controle-query's** in `code/nlcs-object/controles/` die een publicatie
controleren (subcommando `controle`, skill /kwaliteitscontrole-objectgericht). Ze draaien
tegen het endpoint van de publicatie die ze controleren en schrijven naar een `controles/`-
submap van de CSV-uitvoermap:
  * concepten (controle op Ontologie: Concepten) = controles/retrieveObjectenZonderStelsel.rq

Per **hoofdgroep** worden vier publicaties gemaakt. Welke hoofdgroepen/publicaties er zijn,
tegen welk endpoint ze draaien en waar hun CSV-uitvoer komt, staat in een bij te houden
markdown-tabel `nlcs-object-publicaties.md` (naast de tool). De query-koppeling (technisch)
staat in PUBLICATIONS hieronder. De CSV heet `<basis>-<hoofdgroep>-<versie>.csv`
(bv. `concepten-RI-5-0.csv`).

Login via de Windows-kluis (/nlcs-token) uit de gedeelde module nlcs_sparql; het token
komt nooit op schijf en wordt nooit geprint. Stdlib-only.
"""
import argparse
import os
import sys

# --- gedeelde kluis-/SPARQL-helpers (beheer/nlcs_token) -----------------------
try:
    import nlcs_sparql  # bij een gebundelde exe meegeleverd
except ImportError:
    _here = os.path.dirname(os.path.abspath(__file__))
    for _cand in (os.path.join(_here, "..", "nlcs_token"),
                  os.path.join(_here, "nlcs_token")):
        _cand = os.path.abspath(_cand)
        if os.path.isdir(_cand):
            sys.path.insert(0, _cand)
            break
    import nlcs_sparql

# --- publicatie -> query('s) --------------------------------------------------
# Elke (bestandsnaam.rq, uitvoer-basisnaam). De uitvoer heet <basis>-<versie>.csv.
PUBLICATIONS = {
    "vocabulaire": [
        ("retrieve-concepts.rq", "vocabulaire"),
    ],
    "concepten": [
        ("retrievePhysicalObjects.rq", "concepten"),
    ],
    "kenmerken": [
        ("retrieveAspectDomeinwaardelijsten.rq", "kenmerken-aspecten"),
        ("retrieveMaterialen.rq", "kenmerken-materialen"),
        ("retrieveActiviteiten.rq", "kenmerken-activiteiten"),
    ],
    "domeinwaarden": [
        ("retrieveDomeinwaarden.rq", "domeinwaarden"),
    ],
}
PUB_ORDER = ["vocabulaire", "concepten", "kenmerken", "domeinwaarden"]
PUB_LABEL = {
    "vocabulaire": "Vocabulaire",
    "concepten": "Ontologie: Concepten",
    "kenmerken": "Ontologie: Kenmerken",
    "domeinwaarden": "Ontologie: Domeinwaarden",
}
PUB_QUERY_DESC = {
    "vocabulaire": "retrieve-concepts.rq",
    "concepten": "retrievePhysicalObjects.rq",
    "kenmerken": "retrieveAspectDomeinwaardelijsten.rq + retrieveMaterialen.rq "
                 "+ retrieveActiviteiten.rq",
    "domeinwaarden": "retrieveDomeinwaarden.rq",
}

# --- controles (kwaliteitscontrole-objectgericht) -----------------------------
# Controle-query's staan in code/nlcs-object/controles/ en controleren een publicatie.
# Elke controle hoort bij de publicatie-key waarvan hij het endpoint/out-dir gebruikt;
# de CSV gaat naar de `controles/`-submap van de CSV-uitvoermap.
CONTROLES = {
    "concepten": [
        ("retrieveObjectenZonderStelsel.rq", "concepten-zonder-stelsel"),
    ],
}
CONTROLE_ORDER = ["concepten"]

DEFAULT_ENDPOINT = (
    "http://hub.laces.tech/digitalbuildingdata/nlcs/test/"
    "nlcs-classificatie-ri---kern"
)
DEFAULT_VERSIE = "5-0"
DEFAULT_HOOFDGROEP = "RI"


# --- paden --------------------------------------------------------------------
def _base_dir() -> str:
    """Map van het script of (bij PyInstaller) van de exe."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _find_up(start: str, *rel) -> str:
    """Zoek omhoog vanaf `start` naar een bestaand pad start/.../<rel>."""
    cur = os.path.abspath(start)
    while True:
        cand = os.path.join(cur, *rel)
        if os.path.exists(cand):
            return cand
        parent = os.path.dirname(cur)
        if parent == cur:
            return ""
        cur = parent


def query_dir() -> str:
    """De map code/nlcs-object met de .rq-bestanden."""
    d = _find_up(_base_dir(), "code", "nlcs-object")
    if d:
        return d
    return os.path.abspath(os.path.join(
        _base_dir(), "..", "..", "code", "nlcs-object"))


def controles_dir() -> str:
    """De map code/nlcs-object/controles met de controle-.rq-bestanden."""
    return os.path.join(query_dir(), "controles")


def config_path() -> str:
    return os.path.join(_base_dir(), "nlcs-object-publicaties.md")


# --- config (markdown-tabel) --------------------------------------------------
CONFIG_TEMPLATE = """\
# NLCS Objectgericht — publicaties & CSV-locaties

Dit bestand houdt bij **per hoofdgroep** welke publicaties er zijn, tegen **welk endpoint**
de bijbehorende query('s) draaien en **waar de CSV-uitvoer** komt. `/query-ontologie-*`
toont dit bestand en vraagt of het nog klopt voordat er gequeryd wordt.

* **Versie-label** (in de bestandsnamen, bv. `concepten-{hg}-{versie}.csv`): `{versie}`
* Een **http**-endpoint mag (wordt automatisch `https` + `/sparql`).
* **CSV-uitvoermap** per rij; leeg = je moet `--out-dir` meegeven.
* **Per hoofdgroep** vier regels (Vocabulaire, Concepten, Kenmerken, Domeinwaarden).
  Een nieuwe hoofdgroep = vier regels erbij met die hoofdgroepcode.

| Hoofdgroep | Publicatie | Query('s) | Endpoint | CSV-uitvoermap |
|---|---|---|---|---|
| {hg} | Vocabulaire | retrieve-concepts.rq | {ep} | {out} |
| {hg} | Ontologie: Concepten | retrievePhysicalObjects.rq (+ ...ZonderStelsel) | {ep} | {out} |
| {hg} | Ontologie: Kenmerken | ...Aspect... + Materialen + Activiteiten | {ep} | {out} |
| {hg} | Ontologie: Domeinwaarden | retrieveDomeinwaarden.rq | {ep} | {out} |

> De query-koppeling is een **werkhypothese**; schuift een query bij het testen naar een
> andere publicatie, pas dan de tool-config (PUBLICATIONS) aan. Dit bestand houdt de
> hoofdgroepen, publicaties, endpoints en uitvoerlocaties bij.
"""


def ensure_config() -> str:
    p = config_path()
    if not os.path.isfile(p):
        with open(p, "w", encoding="utf-8") as f:
            f.write(CONFIG_TEMPLATE.format(
                versie=DEFAULT_VERSIE, ep=DEFAULT_ENDPOINT, out="",
                hg=DEFAULT_HOOFDGROEP))
    return p


def _clean_cell(s: str) -> str:
    s = (s or "").strip()
    # markdown-link [tekst](url) -> url; code-backticks eraf
    if s.startswith("[") and "](" in s and s.endswith(")"):
        s = s[s.index("](") + 2:-1]
    return s.strip().strip("`").strip()


def _pub_key_from_label(cell: str):
    low = _clean_cell(cell).lower()
    for key in PUB_ORDER:
        if key in low:
            return key
    return None


def load_config() -> dict:
    """Lees versie + per (hoofdgroep, publicatie) endpoint/out-dir uit de md-tabel.

    cfg = {"versie": str,
           "rows": {(hoofdgroep, pub): {"endpoint": str, "out-dir": str}},
           "hoofdgroepen": [hg, ...]  # in volgorde van voorkomen}
    """
    cfg = {"versie": DEFAULT_VERSIE, "rows": {}, "hoofdgroepen": []}
    p = config_path()
    if not os.path.isfile(p):
        return cfg
    with open(p, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()

    header_idx = None
    for i, line in enumerate(lines):
        low = line.lower()
        # versie-regel
        if "versie" in low and ("`" in line or ":" in line):
            # pak de laatste backtick-waarde, anders na de dubbelepunt
            if "`" in line:
                parts = line.split("`")
                if len(parts) >= 2 and parts[-2].strip():
                    cfg["versie"] = parts[-2].strip()
            elif ":" in line:
                cfg["versie"] = line.split(":", 1)[1].strip() or cfg["versie"]
        # tabelkop
        if line.strip().startswith("|") and "publicatie" in low \
                and "endpoint" in low:
            header_idx = i

    if header_idx is not None:
        cols = [c.strip().lower() for c in lines[header_idx].strip("|").split("|")]
        def col(name):
            for j, c in enumerate(cols):
                if name in c:
                    return j
            return -1
        c_hg = col("hoofdgroep")
        c_pub, c_ep = col("publicatie"), col("endpoint")
        c_out = col("uitvoer")
        if c_out < 0:
            c_out = col("csv")
        for line in lines[header_idx + 1:]:
            if not line.strip().startswith("|"):
                if line.strip() == "":
                    continue
                break
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not cells or set("".join(cells)) <= set("-: "):
                continue  # scheidingsregel |---|
            if c_pub < 0 or c_pub >= len(cells):
                continue
            key = _pub_key_from_label(cells[c_pub])
            if not key:
                continue
            hg = ""
            if 0 <= c_hg < len(cells):
                hg = _clean_cell(cells[c_hg])
            if hg and hg not in cfg["hoofdgroepen"]:
                cfg["hoofdgroepen"].append(hg)
            row = cfg["rows"].setdefault((hg, key),
                                        {"endpoint": "", "out-dir": ""})
            if 0 <= c_ep < len(cells):
                row["endpoint"] = _clean_cell(cells[c_ep])
            if 0 <= c_out < len(cells):
                row["out-dir"] = _clean_cell(cells[c_out])
    return cfg


# --- export -------------------------------------------------------------------
def _csv_rowcount(text: str) -> int:
    lines = [ln for ln in text.splitlines() if ln.strip() != ""]
    return max(0, len(lines) - 1)  # minus kop


def run_one(rq_name, out_base, hoofdgroep, endpoint, out_dir,
            versie, key, secret, qdir=None) -> int:
    rq_path = os.path.join(qdir or query_dir(), rq_name)
    if not os.path.isfile(rq_path):
        print(f"  OVERGESLAGEN: query niet gevonden: {rq_path}", file=sys.stderr)
        return -1
    with open(rq_path, "r", encoding="utf-8") as f:
        query = f.read()
    csv_text = nlcs_sparql.run_sparql(endpoint, query, key, secret)
    os.makedirs(out_dir, exist_ok=True)
    stem = f"{out_base}-{hoofdgroep}-{versie}" if hoofdgroep \
        else f"{out_base}-{versie}"
    out_file = os.path.join(out_dir, f"{stem}.csv")
    with open(out_file, "w", encoding="utf-8", newline="") as f:
        f.write(csv_text)
    n = _csv_rowcount(csv_text)
    print(f"  {rq_name}  ->  {out_file}  ({n} rijen)")
    return n


def run_publications(keys, hoofdgroepen, cfg, ep_override, out_override, versie):
    total_files, total_rows = 0, 0
    creds = {}  # endpoint -> (key, secret), zodat een gedeeld endpoint 1x inlogt
    for hg in hoofdgroepen:
        for pub in keys:
            row = cfg["rows"].get((hg, pub), {"endpoint": "", "out-dir": ""})
            ep_raw = ep_override or row["endpoint"] or DEFAULT_ENDPOINT
            out_dir = out_override or row["out-dir"] or ""
            print(f"=== {hg} — {PUB_LABEL[pub]} ===")
            if not out_dir:
                print("  OVERGESLAGEN: geen CSV-uitvoermap (zet die in de md of geef "
                      "--out-dir).", file=sys.stderr)
                continue
            out_dir = os.path.abspath(out_dir)
            endpoint = nlcs_sparql.normalize_endpoint(ep_raw)
            if endpoint not in creds:
                creds[endpoint] = nlcs_sparql.get_credentials(endpoint)
            key, secret = creds[endpoint]
            for rq_name, out_base in PUBLICATIONS[pub]:
                n = run_one(rq_name, out_base, hg, endpoint, out_dir,
                            versie, key, secret)
                if n >= 0:
                    total_files += 1
                    total_rows += n
    print(f"\nKLAAR: {total_files} CSV-bestand(en), {total_rows} rijen totaal.")
    return total_files


def run_controles(ctrl_keys, hoofdgroepen, cfg, ep_override, out_override, versie):
    """Draai de controle-query's (code/nlcs-object/controles) per hoofdgroep.

    Elke controle hoort bij een publicatie-key: hij gebruikt diens endpoint/out-dir
    uit de md en schrijft naar de `controles/`-submap van die out-dir.
    """
    cdir = controles_dir()
    total_files, total_rows = 0, 0
    creds = {}
    for hg in hoofdgroepen:
        for pub in ctrl_keys:
            row = cfg["rows"].get((hg, pub), {"endpoint": "", "out-dir": ""})
            ep_raw = ep_override or row["endpoint"] or DEFAULT_ENDPOINT
            base_out = out_override or row["out-dir"] or ""
            print(f"=== controle {hg} — {PUB_LABEL[pub]} ===")
            if not base_out:
                print("  OVERGESLAGEN: geen CSV-uitvoermap (zet die in de md of geef "
                      "--out-dir).", file=sys.stderr)
                continue
            out_dir = os.path.join(os.path.abspath(base_out), "controles")
            endpoint = nlcs_sparql.normalize_endpoint(ep_raw)
            if endpoint not in creds:
                creds[endpoint] = nlcs_sparql.get_credentials(endpoint)
            key, secret = creds[endpoint]
            for rq_name, out_base in CONTROLES[pub]:
                n = run_one(rq_name, out_base, hg, endpoint, out_dir,
                            versie, key, secret, qdir=cdir)
                if n >= 0:
                    total_files += 1
                    total_rows += n
    print(f"\nKLAAR: {total_files} controle-CSV('s), {total_rows} rijen totaal.")
    return total_files


# --- CLI ----------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Exporteer de NLCS Objectgericht-publicaties naar CSV.")
    ap.add_argument(
        "publicatie",
        choices=PUB_ORDER + ["all", "controle", "config"],
        help="welke publicatie (of 'all' voor alle vier, 'controle' voor de "
             "controle-query's, of 'config').")
    ap.add_argument("--hoofdgroep",
                    help="hoofdgroepcode (bv. RI), komma-lijst, of 'all'/leeg = "
                         "alle hoofdgroepen uit de config.")
    ap.add_argument("--endpoint", help="overschrijft het endpoint uit de config.")
    ap.add_argument("--out-dir", help="overschrijft de CSV-uitvoermap uit de config.")
    ap.add_argument("--version", dest="versie",
                    help="overschrijft het versielabel uit de config.")
    args = ap.parse_args(argv)

    if args.publicatie == "config":
        print(ensure_config())
        return 0

    cfg = load_config()
    versie = args.versie or cfg.get("versie") or DEFAULT_VERSIE

    # hoofdgroep(en) bepalen: expliciet meegegeven, anders alles uit de config.
    cfg_hgs = cfg.get("hoofdgroepen") or [DEFAULT_HOOFDGROEP]
    sel = (args.hoofdgroep or "").strip()
    if sel and sel.lower() != "all":
        hoofdgroepen = [h.strip() for h in sel.split(",") if h.strip()]
    else:
        hoofdgroepen = list(cfg_hgs)
    print(f"Hoofdgroep(en): {', '.join(hoofdgroepen)}  |  versie: {versie}")

    out_override = os.path.abspath(args.out_dir) if args.out_dir else ""
    if args.publicatie == "controle":
        run_controles(CONTROLE_ORDER, hoofdgroepen, cfg, args.endpoint,
                      out_override, versie)
        return 0

    keys = PUB_ORDER if args.publicatie == "all" else [args.publicatie]
    run_publications(keys, hoofdgroepen, cfg, args.endpoint, out_override, versie)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
