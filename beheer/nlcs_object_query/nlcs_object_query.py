#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nlcs_object_query - exporteert de NLCS Objectgericht-publicaties naar CSV.

Vanuit de objectgericht-ontologie worden vier publicaties gemaakt. Per publicatie
draait deze tool de bijbehorende SPARQL-query('s) uit `code/nlcs-object` tegen het
endpoint en schrijft de CSV-uitvoer weg.

De query's staan per publicatie-groep in een eigen submap van `code/nlcs-object`:
`vocabulaire/`, `kern/` (Concepten + Kenmerken) en `domeinwaarden/`.

Publicatie -> query('s)  (de "juiste query bij de juiste publicatie"):
  * vocabulaire   = vocabulaire/retrieve-concepts.rq
  * concepten     = kern/retrievePhysicalObjects.rq
  * kenmerken     = kern/retrieveAspectDomeinwaardelijsten.rq + kern/retrieveMaterialen.rq
                    + kern/retrieveActiviteiten.rq
  * domeinwaarden = domeinwaarden/retrieveDomeinwaarden.rq

Daarnaast zijn er **controle-query's** in `code/nlcs-object/controles/` die een publicatie
controleren (subcommando `controle`, skill /kwaliteitscontrole-objectgericht). Ze draaien
tegen het endpoint van de publicatie die ze controleren en schrijven naar een `controles/`-
submap van de CSV-uitvoermap:
  * concepten (controle op Ontologie: Concepten) = controles/retrieveObjectenZonderStelsel.rq
                                                  + controles/retrieveObjectenZelfdeNaam.rq

Per **hoofdgroep** worden vier publicaties gemaakt. Welke hoofdgroepen/publicaties er zijn,
tegen welk endpoint ze draaien en waar hun CSV-uitvoer komt, staat in een bij te houden
markdown-tabel `nlcs-object-publicaties.md` (naast de tool). De query-koppeling (technisch)
staat in PUBLICATIONS hieronder. De CSV heet `<basis>-<hoofdgroep>-<versie>.csv`
(bv. `concepten-RI-5-0.csv`).

Login via de Windows-kluis (/nlcs-token) uit de gedeelde module nlcs_sparql; het token
komt nooit op schijf en wordt nooit geprint. Stdlib-only.
"""
import argparse
import csv
import datetime
import html
import io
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
        ("vocabulaire/retrieve-concepts.rq", "vocabulaire"),
    ],
    "concepten": [
        ("kern/retrievePhysicalObjects.rq", "concepten"),
    ],
    "kenmerken": [
        ("kern/retrieveAspectDomeinwaardelijsten.rq", "kenmerken-aspecten"),
        ("kern/retrieveMaterialen.rq", "kenmerken-materialen"),
        ("kern/retrieveActiviteiten.rq", "kenmerken-activiteiten"),
    ],
    "domeinwaarden": [
        ("domeinwaarden/retrieveDomeinwaarden.rq", "domeinwaarden"),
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
    "vocabulaire": "vocabulaire/retrieve-concepts.rq",
    "concepten": "kern/retrievePhysicalObjects.rq",
    "kenmerken": "kern/retrieveAspectDomeinwaardelijsten.rq + kern/retrieveMaterialen.rq "
                 "+ kern/retrieveActiviteiten.rq",
    "domeinwaarden": "domeinwaarden/retrieveDomeinwaarden.rq",
}

# --- controles (kwaliteitscontrole-objectgericht) -----------------------------
# Controle-query's staan in code/nlcs-object/controles/ en controleren een publicatie.
# Elke controle hoort bij de publicatie-key waarvan hij het endpoint/out-dir gebruikt;
# de CSV gaat naar de `controles/`-submap van de CSV-uitvoermap.
CONTROLES = {
    "concepten": [
        ("retrieveObjectenZonderStelsel.rq", "concepten-zonder-stelsel"),
        ("retrieveObjectenZelfdeNaam.rq", "concepten-zelfde-naam"),
    ],
}
CONTROLE_ORDER = ["concepten"]
# Per controle-query: (titel, uitleg, severity, hoofdgroepen-of-None).
#  * severity = "fout" of "waarschuwing" (bepaalt de kleur/kop in het rapport).
#  * hoofdgroepen = None (alle) of een set codes waarvoor de controle geldt.
# Bevindingen = de rijen; een lege uitvoer betekent 'geen bevindingen' (OK).
CONTROLE_META = {
    "retrieveObjectenZonderStelsel.rq": (
        "Objecten zonder stelsel",
        "Objecten (concepten) die niet als onderdeel in een stelsel voorkomen.",
        "waarschuwing", {"RI"}),
    "retrieveObjectenZelfdeNaam.rq": (
        "Dezelfde naam (dubbele namen)",
        "Concepten die dezelfde naam (skos:prefLabel) delen.",
        "fout", None),
}

# --- kruis-controle: laagnamen (tekenstandaard) zonder objectlink -------------
# Deze controle vergelijkt TWEE publicaties: de NLCS-objecten (laagnamen) in de
# tekenstandaard-publicatie met de NLCS-object-URI's waarnaar de objectstandaard
# (Concepten) verwijst. Een laagnaam die wel in de tekenstandaard staat maar niet
# door de objectstandaard wordt gelinkt, is een waarschuwing. De tekenstandaard-
# publicatie-URI komt per hoofdgroep uit de config (tweede tabel) of --tekenstandaard-
# endpoint. Hoort bij de publicatie-key 'concepten' (diens endpoint is de objectstandaard).
CROSS_CONTROLE = {
    "pub": "concepten",
    "titel": "Laagnamen zonder objectlink",
    "uitleg": ("NLCS-objecten (laagnamen) uit de tekenstandaard die geen gekoppeld "
               "object in de objectstandaard hebben (geen nen2660:isDescribedBy)."),
    "severity": "waarschuwing",
    "hoofdgroepen": {"RI"},
    "out_base": "concepten-laagnaam-zonder-objectlink",
    "tekenstandaard_rq": "retrieveTekenstandaardLaagnamen.rq",
    "objectstandaard_rq": "retrieveObjectstandaardLaaglinks.rq",
}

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
| {hg} | Ontologie: Concepten | retrievePhysicalObjects.rq | {ep} | {out} |
| {hg} | Ontologie: Kenmerken | ...Aspect... + Materialen + Activiteiten | {ep} | {out} |
| {hg} | Ontologie: Domeinwaarden | retrieveDomeinwaarden.rq | {ep} | {out} |

> De query-koppeling is een **werkhypothese**; schuift een query bij het testen naar een
> andere publicatie, pas dan de tool-config (PUBLICATIONS) aan. Dit bestand houdt de
> hoofdgroepen, publicaties, endpoints en uitvoerlocaties bij.

## Tekenstandaard-publicatie per hoofdgroep (controle 'laagnamen zonder objectlink')

De kwaliteitscontrole **laagnamen zonder objectlink** vergelijkt de NLCS-objecten
(laagnamen) in de **tekenstandaard** met de objecten in de objectstandaard. Daarvoor is de
**publicatie-URI van de tekenstandaard** nodig (de hoofdgroep-publicatie waaruit de
objectstandaard is afgeleid). Laat de regel leeg om die controle over te slaan.

| Hoofdgroep | Tekenstandaard-endpoint |
|---|---|
| {hg} | {ts} |
"""


def ensure_config() -> str:
    p = config_path()
    if not os.path.isfile(p):
        with open(p, "w", encoding="utf-8") as f:
            f.write(CONFIG_TEMPLATE.format(
                versie=DEFAULT_VERSIE, ep=DEFAULT_ENDPOINT, out="",
                hg=DEFAULT_HOOFDGROEP, ts=""))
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
    cfg = {"versie": DEFAULT_VERSIE, "rows": {}, "hoofdgroepen": [],
           "tekenstandaard": {}}
    p = config_path()
    if not os.path.isfile(p):
        return cfg
    with open(p, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()

    header_idx = None
    ts_header_idx = None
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
        # tabelkop publicaties
        if line.strip().startswith("|") and "publicatie" in low \
                and "endpoint" in low:
            header_idx = i
        # tabelkop tekenstandaard-publicatie per hoofdgroep
        elif line.strip().startswith("|") and "tekenstandaard" in low \
                and "endpoint" in low:
            ts_header_idx = i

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

    # tweede tabel: tekenstandaard-endpoint per hoofdgroep
    if ts_header_idx is not None:
        for line in lines[ts_header_idx + 1:]:
            if not line.strip().startswith("|"):
                if line.strip() == "":
                    continue
                break
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not cells or set("".join(cells)) <= set("-: "):
                continue
            if len(cells) < 2:
                continue
            hg = _clean_cell(cells[0])
            ts = _clean_cell(cells[1])
            if hg and ts:
                cfg["tekenstandaard"][hg] = ts
    return cfg


# --- export -------------------------------------------------------------------
def _csv_rowcount(text: str) -> int:
    lines = [ln for ln in text.splitlines() if ln.strip() != ""]
    return max(0, len(lines) - 1)  # minus kop


def run_one(rq_name, out_base, hoofdgroep, endpoint, out_dir,
            versie, key, secret, qdir=None):
    """Draai één query -> CSV. Retourneert (rijen, out_file, csv_text);
    (-1, "", "") als de query niet gevonden is."""
    rq_path = os.path.join(qdir or query_dir(), rq_name)
    if not os.path.isfile(rq_path):
        print(f"  OVERGESLAGEN: query niet gevonden: {rq_path}", file=sys.stderr)
        return -1, "", ""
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
    return n, out_file, csv_text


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
                n, _, _ = run_one(rq_name, out_base, hg, endpoint, out_dir,
                                  versie, key, secret)
                if n >= 0:
                    total_files += 1
                    total_rows += n
    print(f"\nKLAAR: {total_files} CSV-bestand(en), {total_rows} rijen totaal.")
    return total_files


def _sparql_rows(endpoint, query, key, secret):
    """Draai een SPARQL-query en geef (header, rows) terug."""
    csv_text = nlcs_sparql.run_sparql(endpoint, query, key, secret)
    return _parse_csv(csv_text)


def run_cross_controle(hg, concepten_endpoint, ts_endpoint_raw, out_dir,
                       versie, creds):
    """Controle 'laagnamen zonder objectlink' (tekenstandaard vs objectstandaard).

    Retourneert een result-dict (zelfde vorm als run_controles) of None als er
    geen tekenstandaard-endpoint is of een query ontbreekt.
    """
    if not ts_endpoint_raw:
        print(f"  OVERGESLAGEN: {CROSS_CONTROLE['titel']} — geen tekenstandaard-"
              f"endpoint voor {hg} (zet die in de config).")
        return None
    cdir = controles_dir()
    ts_rq = os.path.join(cdir, CROSS_CONTROLE["tekenstandaard_rq"])
    os_rq = os.path.join(cdir, CROSS_CONTROLE["objectstandaard_rq"])
    for pth in (ts_rq, os_rq):
        if not os.path.isfile(pth):
            print(f"  OVERGESLAGEN: query niet gevonden: {pth}", file=sys.stderr)
            return None

    with open(ts_rq, "r", encoding="utf-8") as f:
        ts_query = f.read().replace("##HG##", hg)
    with open(os_rq, "r", encoding="utf-8") as f:
        os_query = f.read()

    ts_endpoint = nlcs_sparql.normalize_endpoint(ts_endpoint_raw)
    if ts_endpoint not in creds:
        creds[ts_endpoint] = nlcs_sparql.get_credentials(ts_endpoint)
    ts_key, ts_secret = creds[ts_endpoint]
    os_key, os_secret = creds[concepten_endpoint]

    # Tekenstandaard: alle laagnamen (objectURI + omschrijving) voor de hoofdgroep.
    ts_header, ts_rows = _sparql_rows(ts_endpoint, ts_query, ts_key, ts_secret)
    # Objectstandaard: de gelinkte NLCS-object-URI's.
    _, os_rows = _sparql_rows(concepten_endpoint, os_query, os_key, os_secret)

    def _idx(header, name):
        for j, h in enumerate(header):
            if h.strip().lower() == name:
                return j
        return 0
    ts_uri_i = _idx(ts_header, "objecturi")
    ts_name_i = _idx(ts_header, "omschrijving")
    linked = {r[0].strip() for r in os_rows if r}

    miss_header = ["objectURI", "omschrijving"]
    miss_rows = []
    for r in ts_rows:
        if not r:
            continue
        uri = r[ts_uri_i].strip() if ts_uri_i < len(r) else ""
        if not uri or uri in linked:
            continue
        naam = r[ts_name_i].strip() if ts_name_i < len(r) else ""
        miss_rows.append([uri, naam])

    os.makedirs(out_dir, exist_ok=True)
    out_file = os.path.join(
        out_dir, f"{CROSS_CONTROLE['out_base']}-{hg}-{versie}.csv")
    with open(out_file, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(miss_header)
        w.writerows(miss_rows)
    print(f"  {CROSS_CONTROLE['titel']}  ->  {out_file}  "
          f"({len(miss_rows)} van {len(ts_rows)} laagnamen zonder objectlink)")

    return {
        "hoofdgroep": hg, "pub": CROSS_CONTROLE["pub"],
        "pub_label": PUB_LABEL[CROSS_CONTROLE["pub"]],
        "rq": CROSS_CONTROLE["tekenstandaard_rq"],
        "titel": CROSS_CONTROLE["titel"], "uitleg": CROSS_CONTROLE["uitleg"],
        "severity": CROSS_CONTROLE["severity"],
        "out_file": out_file, "aantal": len(miss_rows),
        "header": miss_header, "rows": miss_rows,
    }


def run_controles(ctrl_keys, hoofdgroepen, cfg, ep_override, out_override,
                  versie, ts_override=""):
    """Draai de controle-query's (code/nlcs-object/controles) per hoofdgroep.

    Elke controle hoort bij een publicatie-key: hij gebruikt diens endpoint/out-dir
    uit de md en schrijft naar de `controles/`-submap van die out-dir.
    """
    cdir = controles_dir()
    total_files, total_rows = 0, 0
    creds = {}
    results = []  # per controle: dict voor het HTML-rapport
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
                titel, uitleg, severity, hgset = CONTROLE_META.get(
                    rq_name, (out_base, "", "fout", None))
                if hgset and hg not in hgset:
                    print(f"  OVERGESLAGEN: {rq_name} geldt alleen voor "
                          f"{', '.join(sorted(hgset))} (niet {hg}).")
                    continue
                n, out_file, csv_text = run_one(
                    rq_name, out_base, hg, endpoint, out_dir,
                    versie, key, secret, qdir=cdir)
                if n < 0:
                    continue
                total_files += 1
                total_rows += n
                header, rows = _parse_csv(csv_text)
                results.append({
                    "hoofdgroep": hg, "pub": pub, "pub_label": PUB_LABEL[pub],
                    "rq": rq_name, "titel": titel, "uitleg": uitleg,
                    "severity": severity,
                    "out_file": out_file, "aantal": n,
                    "header": header, "rows": rows,
                })

            # kruis-controle 'laagnamen zonder objectlink' (tekenstandaard vs object).
            if pub == CROSS_CONTROLE["pub"] \
                    and hg in CROSS_CONTROLE["hoofdgroepen"]:
                ts_raw = ts_override or cfg.get("tekenstandaard", {}).get(hg, "")
                cross = run_cross_controle(hg, endpoint, ts_raw, out_dir,
                                           versie, creds)
                if cross is not None:
                    total_files += 1
                    total_rows += cross["aantal"]
                    results.append(cross)
    print(f"\nKLAAR: {total_files} controle-CSV('s), {total_rows} rijen totaal.")
    return results


# --- HTML-rapport (kwaliteitscontrole objectgericht) --------------------------
def _parse_csv(csv_text):
    """Splits CSV-tekst in (header, rows)."""
    if not csv_text.strip():
        return [], []
    r = list(csv.reader(io.StringIO(csv_text)))
    if not r:
        return [], []
    return r[0], r[1:]


def default_html_path(versie) -> str:
    """docs/changelog/objectgericht/kwaliteitscontrole-objectgericht-<versie>.html."""
    base = _find_up(_base_dir(), "docs", "changelog")
    if not base:
        base = os.path.abspath(os.path.join(
            _base_dir(), "..", "..", "docs", "changelog"))
    return os.path.join(base, "objectgericht",
                        f"kwaliteitscontrole-objectgericht-{versie}.html")


_HTML_CSS = """
:root{--blue:#0b5bd3;--ink:#1a1a2e;--muted:#8a8a99;--line:#d7d9e0;
--green:#1c7c54;--orange:#e8590c;--red:#c92a2a;--bg:#f5f6f9;}
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,
sans-serif;color:var(--ink);background:var(--bg);line-height:1.5}
header{background:var(--ink);color:#fff;padding:28px 32px}
header h1{margin:0 0 4px;font-size:22px}
header .meta{color:#c9ccd6;font-size:13px}
main{max-width:1200px;margin:0 auto;padding:24px 32px 64px}
.summary{border-collapse:collapse;margin:8px 0 28px;width:100%;max-width:640px}
.summary th,.summary td{border:1px solid var(--line);padding:7px 12px;text-align:left;
font-size:14px}
.summary th{background:#eef1f7}
.badge{display:inline-block;min-width:26px;text-align:center;padding:2px 9px;
border-radius:11px;font-size:13px;font-weight:600;color:#fff}
.badge.ok{background:var(--green)}
.badge.warn{background:var(--orange)}
.badge.err{background:var(--red)}
.soort{font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.3px}
.soort.warn{color:var(--orange)}
.soort.err{color:var(--red)}
section.controle.warn{border-left:4px solid var(--orange)}
section.controle.err{border-left:4px solid var(--red)}
section.controle{background:#fff;border:1px solid var(--line);border-radius:8px;
padding:18px 20px;margin:0 0 20px}
section.controle h2{margin:0 0 2px;font-size:17px;color:var(--blue)}
section.controle .uitleg{color:var(--muted);font-size:13px;margin:0 0 12px}
.hg-chip{display:inline-block;background:#eef1f7;color:var(--ink);border:1px solid
var(--line);border-radius:4px;padding:1px 7px;font-size:12px;margin-left:8px;
vertical-align:middle}
.geen{color:var(--green);font-weight:600;font-size:14px}
.tbl-wrap{overflow:auto;max-height:520px;border:1px solid var(--line);border-radius:6px}
table.data{border-collapse:collapse;width:100%;font-size:13px}
table.data th,table.data td{border-bottom:1px solid var(--line);padding:6px 10px;
text-align:left;white-space:nowrap}
table.data thead th{position:sticky;top:0;background:#eef1f7;z-index:1}
table.data tbody tr:nth-child(even){background:#fafbfd}
.more{color:var(--muted);font-size:12px;padding:8px 10px}
""".strip()


def build_controle_html(results, versie, hoofdgroepen, max_rows=2000):
    """Bouw één zelfstandig HTML-rapport van de controle-resultaten."""
    esc = html.escape
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    hgs = ", ".join(hoofdgroepen)
    parts = []
    parts.append("<!doctype html><html lang='nl'><head><meta charset='utf-8'>")
    parts.append("<meta name='viewport' content='width=device-width,initial-scale=1'>")
    parts.append(f"<title>Kwaliteitscontrole NLCS Objectgericht — {esc(versie)}</title>")
    parts.append(f"<style>{_HTML_CSS}</style></head><body>")
    parts.append("<header><h1>Kwaliteitscontrole NLCS Objectgericht</h1>")
    parts.append(f"<div class='meta'>Versie {esc(versie)} &middot; hoofdgroep(en): "
                 f"{esc(hgs)} &middot; gegenereerd {esc(now)}</div></header><main>")

    if not results:
        parts.append("<p>Geen controles uitgevoerd (geen controle-query's voor de "
                     "gekozen hoofdgroep(en)).</p></main></html>")
        return "\n".join(parts)

    def _sev(r):
        """(badge-class, soort-class, soort-label) op basis van severity+aantal."""
        sev = r.get("severity", "fout")
        if r["aantal"] == 0:
            return "ok", "", ""
        if sev == "waarschuwing":
            return "warn", "warn", "Waarschuwing"
        return "err", "err", "Fout"

    # Samenvatting
    parts.append("<table class='summary'><thead><tr><th>Hoofdgroep</th>"
                 "<th>Controle</th><th>Soort</th><th>Bevindingen</th></tr>"
                 "</thead><tbody>")
    for i, r in enumerate(results):
        bcls, scls, slabel = _sev(r)
        soort = (f"<span class='soort {scls}'>{slabel}</span>" if slabel
                 else "<span class='soort'>&mdash;</span>")
        parts.append(f"<tr><td>{esc(r['hoofdgroep'])}</td>"
                     f"<td><a href='#c{i}'>{esc(r['titel'])}</a></td>"
                     f"<td>{soort}</td>"
                     f"<td><span class='badge {bcls}'>{r['aantal']}</span></td></tr>")
    parts.append("</tbody></table>")

    # Per controle een sectie
    for i, r in enumerate(results):
        bcls, scls, slabel = _sev(r)
        seccls = scls if (r["aantal"] and scls) else ""
        parts.append(f"<section class='controle {seccls}' id='c{i}'>")
        soortkop = (f"<span class='soort {scls}'>{slabel}</span> " if slabel
                    else "")
        parts.append(f"<h2>{soortkop}{esc(r['titel'])}"
                     f"<span class='hg-chip'>{esc(r['hoofdgroep'])} &middot; "
                     f"{esc(r['pub_label'])}</span></h2>")
        if r["uitleg"]:
            parts.append(f"<p class='uitleg'>{esc(r['uitleg'])}</p>")
        if r["aantal"] == 0:
            parts.append("<p class='geen'>Geen bevindingen.</p>")
        else:
            parts.append(f"<p class='uitleg'>{r['aantal']} bevinding(en).</p>")
            parts.append("<div class='tbl-wrap'><table class='data'><thead><tr>")
            for h in r["header"]:
                parts.append(f"<th>{esc(h)}</th>")
            parts.append("</tr></thead><tbody>")
            for row in r["rows"][:max_rows]:
                parts.append("<tr>" + "".join(
                    f"<td>{esc(c)}</td>" for c in row) + "</tr>")
            parts.append("</tbody></table>")
            if len(r["rows"]) > max_rows:
                parts.append(f"<div class='more'>… nog "
                             f"{len(r['rows']) - max_rows} rij(en); zie de CSV "
                             f"{esc(os.path.basename(r['out_file']))}.</div>")
            parts.append("</div>")
        parts.append("</section>")

    parts.append("</main></html>")
    return "\n".join(parts)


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
    ap.add_argument("--tekenstandaard-endpoint", dest="ts_endpoint",
                    help="publicatie-URI van de tekenstandaard voor de controle "
                         "'laagnamen zonder objectlink' (overschrijft de config).")
    ap.add_argument("--out-dir", help="overschrijft de CSV-uitvoermap uit de config.")
    ap.add_argument("--version", dest="versie",
                    help="overschrijft het versielabel uit de config.")
    ap.add_argument("--out-html", help="pad voor het controle-HTML-rapport "
                    "(standaard docs/changelog/kwaliteitscontrole-objectgericht-"
                    "<versie>.html); alleen bij subcommando 'controle'.")
    ap.add_argument("--no-html", action="store_true",
                    help="schrijf geen HTML-rapport (alleen de controle-CSV's).")
    ap.add_argument("--open", action="store_true",
                    help="open het HTML-rapport na afloop in de browser.")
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
        results = run_controles(CONTROLE_ORDER, hoofdgroepen, cfg,
                                args.endpoint, out_override, versie,
                                ts_override=(args.ts_endpoint or "").strip())
        if not args.no_html:
            out_html = os.path.abspath(args.out_html) if args.out_html \
                else default_html_path(versie)
            os.makedirs(os.path.dirname(out_html), exist_ok=True)
            with open(out_html, "w", encoding="utf-8") as f:
                f.write(build_controle_html(results, versie, hoofdgroepen))
            print(f"\nHTML-rapport: {out_html}")
            if args.open:
                try:
                    os.startfile(out_html)  # noqa: S606 (Windows)
                except (AttributeError, OSError):
                    pass
        return 0

    keys = PUB_ORDER if args.publicatie == "all" else [args.publicatie]
    run_publications(keys, hoofdgroepen, cfg, args.endpoint, out_override, versie)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
