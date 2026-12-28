#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""queryoverzicht - bouwt de bijlage "Query's" in de beheerhandleiding.

Loopt de SPARQL-query's (`*.rq`) onder `code/` langs, **gegroepeerd per map**
(de mappenstructuur onder `code/`), en schrijft per query:

  * de **naam** als link naar GitHub (branch development),
  * de **soort** (SELECT / CONSTRUCT / ASK),
  * de **kolomkoppen** (de geprojecteerde `?variabelen` bij een SELECT;
    een CONSTRUCT levert triples, geen kolommen),
  * **in welke skill** de query gebruikt wordt — en een **rode stip** bij
    query's die (nog) in geen enkele skill gebruikt worden.

"Gebruikt in een skill" = de query wordt door een beheer-/skill-tool uitgevoerd
of er expliciet naar verwezen (bv. gelinkt vanuit `/controle-overzicht`). Een
rode stip betekent dus: wel in de repo, maar niet via de skill-tooling bereikt
(bv. een database-controle die handmatig in de triplestore draait, een
publicatie-opbouwquery of een nog niet-gewirede changelog-query).

De koppeling query -> skill staat in EEN plek: `SKILL_BY_QUERY` hieronder. Komt
er een query bij of wordt hij in een skill opgenomen, werk dan die tabel bij en
draai dit opnieuw.

Uitvoer: `docs/managementmanual/12.md` (bijlage in de ReSpec-handleiding).

CLI:
    queryoverzicht.py [--repo <NLCSdev>] [--out <12.md>] [--branch development]
"""
import argparse
import os
import re
import sys
import urllib.parse

GH_BASE = "https://github.com/nl-digigo/NLCS/blob/{branch}/"

# Mapvolgorde + leesbare koptitels (mappen onder code/, posix-pad).
FOLDER_ORDER = [
    ("nlcs/publicatie",              "Tekenstandaard — onderwerp- en objecttabellen"),
    ("nlcs-object/vocabulaire",      "Objectstandaard — Vocabulaire"),
    ("nlcs-object/kern",             "Objectstandaard — Kern (Concepten + Kenmerken)"),
    ("nlcs-object/domeinwaarden",    "Objectstandaard — Domeinwaarden"),
    ("nlcs-object/controles",        "Objectstandaard — kwaliteitscontroles"),
    ("gwsw-nlcs",                    "Mappingen — GWSW en classificatie-RI"),
    ("bgt-nlcs",                     "Mappingen — BGT"),
    ("nlcs/controlesdatabase",       "Database-controles (handmatig in de triplestore)"),
    ("nlcs/changelog",               "Changelog-query's (objectgericht)"),
    ("nlcs/split",                   "Split-publicatie (CONSTRUCT)"),
    ("nlcs/controls_within_versions","Versiecontrole-templates"),
    ("nlcs/nlcs_exporter",           "Exporter"),
]

# ---------------------------------------------------------------------------
# De AUTORITATIEVE koppeling query -> skill(s). Sleutel = pad onder code/
# (posix). Een query die hier NIET in staat, krijgt de rode stip.
# ---------------------------------------------------------------------------
SKILL_BY_QUERY: dict[str, list[str]] = {
    # --- Tekenstandaard: 11 onderwerptabellen (NLCS-Query.exe) ---------------
    "nlcs/publicatie/NLCS_Query_Abibliotheken.rq": ["/query-abibliotheken", "/query-all"],
    "nlcs/publicatie/NLCS_Query_Arceringen.rq":    ["/query-arceringen", "/query-all"],
    "nlcs/publicatie/NLCS_Query_Bewerkingen.rq":   ["/query-bewerkingen", "/query-all"],
    "nlcs/publicatie/NLCS_Query_Disciplines.rq":   ["/query-disciplines", "/query-all"],
    "nlcs/publicatie/NLCS_Query_Hoofdgroepen.rq":  ["/query-hoofdgroepen", "/query-all", "/query-all-objects"],
    "nlcs/publicatie/NLCS_Query_Lijnkleuren.rq":   ["/query-lijnkleuren", "/query-all"],
    "nlcs/publicatie/NLCS_Query_Lijntypes.rq":     ["/query-lijntypes", "/query-all"],
    "nlcs/publicatie/NLCS_Query_Lijnweights.rq":   ["/query-lijnweights", "/query-all"],
    "nlcs/publicatie/NLCS_Query_Sbibliotheken.rq": ["/query-sbibliotheken", "/query-all"],
    "nlcs/publicatie/NLCS_Query_Statussen.rq":     ["/query-statussen", "/query-all"],
    "nlcs/publicatie/NLCS_Query_Symbolen.rq":      ["/query-symbolen", "/query-all"],
    # De objecten-query is INGEBED in NLCS-Query.exe; de "classic robuust"-variant
    # is de ingebedde query (zelfde leesbare property-URI's). De andere twee
    # varianten worden niet door een skill gelezen.
    "nlcs/publicatie/query objects classic robuust.rq":
        ["/query-objecten", "/query-all-objects", "/query-objectentabellen", "/query-all"],

    # --- Objectstandaard: ontologie-publicaties (NLCS-Object-Query.exe) -------
    "nlcs-object/vocabulaire/retrieve-concepts.rq":           ["/query-ontologie-vocabulaire", "/query-ontologie-all"],
    "nlcs-object/kern/retrievePhysicalObjects.rq":           ["/query-ontologie-concepten", "/query-ontologie-all", "/kwaliteitscontrole-objectgericht"],
    "nlcs-object/kern/retrieveAspectDomeinwaardelijsten.rq": ["/query-ontologie-kenmerken", "/query-ontologie-all"],
    "nlcs-object/kern/retrieveMaterialen.rq":                ["/query-ontologie-kenmerken", "/query-ontologie-all"],
    "nlcs-object/kern/retrieveActiviteiten.rq":              ["/query-ontologie-kenmerken", "/query-ontologie-all"],
    "nlcs-object/domeinwaarden/retrieveDomeinwaarden.rq":    ["/query-ontologie-domeinwaarden", "/query-ontologie-all"],

    # --- Objectstandaard: kwaliteitscontroles --------------------------------
    "nlcs-object/controles/retrieveObjectenZonderStelsel.rq":    ["/kwaliteitscontrole-objectgericht"],
    "nlcs-object/controles/retrieveObjectenZelfdeNaam.rq":       ["/kwaliteitscontrole-objectgericht"],
    "nlcs-object/controles/retrieveTekenstandaardLaagnamen.rq":  ["/kwaliteitscontrole-objectgericht"],
    "nlcs-object/controles/retrieveObjectstandaardLaaglinks.rq": ["/kwaliteitscontrole-objectgericht"],

    # --- Mappingen (NLCS-Mapping.exe) ----------------------------------------
    "gwsw-nlcs/GWSW-NLCS mapping tabel met NLCS-ID.rq":               ["/query-gwsw-mapping", "/viewer-gwsw-mapping"],
    "gwsw-nlcs/GWSW-NLCS mapping via classificatie-RI (overerving).rq": ["/query-class"],
    "gwsw-nlcs/classificatie-export.rq":                             ["/viewer-classificatie"],
    "bgt-nlcs/queryNLCS_BGT.rq":                                     ["/query-bgt", "/viewer-bgt-mapping"],

    # --- Database-controles die /controle-overzicht documenteert/linkt -------
    "nlcs/controlesdatabase/controle_nlcs-objecten_te_veel_subobjecten.rq": ["/controle-overzicht"],
    "nlcs/controlesdatabase/controle_identiekenamen.rq":                    ["/controle-overzicht"],
    "nlcs/controlesdatabase/controle_property_afwijkendeURIs.rq":           ["/controle-overzicht"],
    "nlcs/controlesdatabase/laces-controle_arceringsymbool_zonder_objectRelatie.rq": ["/controle-overzicht"],
    "nlcs/controlesdatabase/laces-controle_lijntypes_zonder_objectRelatie.rq":       ["/controle-overzicht"],
    "nlcs/controlesdatabase/laces-controle_nietBestaande_lijntype_in_object.rq":     ["/controle-overzicht"],
}


DEFAULT_REPO = r"C:\Users\100289\OneDrive - CROW\Documents\GitHub\NLCSdev"


def _walk_up(start: str) -> str:
    d = os.path.abspath(start)
    while True:
        if os.path.isdir(os.path.join(d, "code", "nlcs", "publicatie")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return ""
        d = parent


def find_repo() -> str:
    # Zoek vanaf de werkmap, dan vanaf de (ont)locatie van het script/de exe;
    # val anders terug op het bekende NLCSdev-pad. Werkt ook als bevroren exe
    # (PyInstaller pakt uit naar een temp-map, die geen repo bevat).
    starts = [os.getcwd()]
    if getattr(sys, "frozen", False):
        starts.append(os.path.dirname(os.path.abspath(sys.executable)))
    else:
        starts.append(os.path.dirname(os.path.abspath(__file__)))
    for s in starts:
        found = _walk_up(s)
        if found:
            return found
    return DEFAULT_REPO


def _strip_comments(text: str) -> str:
    # SPARQL-commentaar begint met # tot einde regel (buiten strings; voor onze
    # kop-extractie volstaat de simpele variant).
    out = []
    for line in text.splitlines():
        h = line.find("#")
        out.append(line if h < 0 else line[:h])
    return "\n".join(out)


def parse_query(path: str):
    """Geef (soort, kolommen-tekst) terug."""
    try:
        with open(path, encoding="utf-8") as fh:
            raw = fh.read()
    except Exception as exc:  # noqa: BLE001
        return ("?", f"(kon niet lezen: {exc})")
    body = _strip_comments(raw)
    low = body.lower()

    # Eerste sleutelwoord (construct/ask/select) bepaalt de soort.
    kinds = []
    for kw in ("construct", "ask", "select", "describe"):
        m = re.search(r"\b" + kw + r"\b", low)
        if m:
            kinds.append((m.start(), kw))
    kinds.sort()
    if not kinds:
        return ("?", "(geen SELECT/CONSTRUCT gevonden)")
    kind = kinds[0][1]

    if kind == "construct":
        return ("CONSTRUCT", "&mdash; (triples, geen kolommen)")
    if kind == "ask":
        return ("ASK", "&mdash; (booleaans)")
    if kind == "describe":
        return ("DESCRIBE", "&mdash; (RDF-beschrijving)")

    # SELECT: pak alles tussen SELECT en WHERE (of de eerste '{').
    sel_start = kinds[0][0]
    rest = body[sel_start + len("select"):]
    rlow = rest.lower()
    stop = len(rest)
    mw = re.search(r"\bwhere\b", rlow)
    if mw:
        stop = mw.start()
    brace = rest.find("{")
    if brace >= 0:
        stop = min(stop, brace)
    head = rest[:stop]
    # DISTINCT/REDUCED weghalen.
    head = re.sub(r"^\s*(distinct|reduced)\b", " ", head, flags=re.I)
    if "*" in head:
        return ("SELECT", "<code>*</code> (alle variabelen uit de WHERE)")

    cols = []
    # (expr AS ?alias) -> alias; losse ?var/$var.
    for m in re.finditer(r"\bAS\s+[?$]([A-Za-z0-9_]+)|[?$]([A-Za-z0-9_]+)", head, flags=re.I):
        name = m.group(1) or m.group(2)
        if name and name not in cols:
            cols.append(name)
    if not cols:
        return ("SELECT", "(geen variabelen herkend)")
    return ("SELECT", ", ".join("<code>%s</code>" % c for c in cols))


def collect(repo: str):
    code = os.path.join(repo, "code")
    found: dict[str, list[str]] = {}
    for root, _dirs, files in os.walk(code):
        for fn in files:
            if fn.lower().endswith(".rq"):
                rel = os.path.relpath(os.path.join(root, fn), code).replace("\\", "/")
                folder = os.path.dirname(rel)
                found.setdefault(folder, []).append(rel)
    for folder in found:
        found[folder].sort(key=str.lower)
    return found


def gh_link(rel_under_code: str, branch: str) -> str:
    rel = "code/" + rel_under_code
    quoted = urllib.parse.quote(rel)
    return GH_BASE.format(branch=branch) + quoted


def build_md(repo: str, branch: str) -> tuple[str, int, int]:
    found = collect(repo)
    known = set(SKILL_BY_QUERY)
    total = sum(len(v) for v in found.values())
    unused = 0

    out = []
    out.append("# Bijlage: Query's\n")
    out.append(
        "Alle SPARQL-query's (`*.rq`) onder `code/` in de NLCS-repository, "
        "geordend volgens de **mappenstructuur**. Per query staan de soort, de "
        "**kolomkoppen** (de geprojecteerde variabelen van een SELECT; een "
        "CONSTRUCT levert triples) en **in welke skill** de query gebruikt wordt. "
        'Een <span class="q-none">&#9679;</span> markeert een query die in '
        "**geen enkele skill** gebruikt wordt &mdash; hij staat wel in de repo, "
        "maar wordt niet via de skill-tooling uitgevoerd (bijvoorbeeld een "
        "database-controle die handmatig in de triplestore draait, een "
        "publicatie-opbouwquery, of een nog niet-gewirede changelog-query).\n")

    # Mappen in de vaste volgorde, daarna eventuele resterende mappen.
    ordered = [f for f, _t in FOLDER_ORDER if f in found]
    for folder in sorted(found):
        if folder not in ordered:
            ordered.append(folder)
    titles = dict(FOLDER_ORDER)

    for folder in ordered:
        rels = found[folder]
        n_un = sum(1 for r in rels if r not in known)
        unused += n_un
        title = titles.get(folder, folder)
        out.append(f"\n## {title}\n")
        out.append(f"`code/{folder}/` &mdash; {len(rels)} query's"
                   + (f", waarvan {n_un} zonder skill" if n_un else "") + ".\n")
        out.append("<table class=\"querytabel\">")
        out.append("<thead><tr><th>Query</th><th>Soort</th>"
                   "<th>Kolomkoppen</th><th>Gebruikt in skill</th></tr></thead>")
        out.append("<tbody>")
        for rel in rels:
            name = os.path.basename(rel)
            soort, cols = parse_query(os.path.join(repo, "code", rel))
            link = gh_link(rel, branch)
            skills = SKILL_BY_QUERY.get(rel)
            if skills:
                skillcell = ", ".join("<code>%s</code>" % s for s in skills)
            else:
                skillcell = ('<span class="q-none">&#9679;</span> '
                             "<span class=\"q-nouse\">niet in een skill</span>")
            out.append(
                "<tr>"
                f'<td><a href="{link}"><code>{_esc(name)}</code></a></td>'
                f"<td>{soort}</td>"
                f"<td>{cols}</td>"
                f"<td>{skillcell}</td>"
                "</tr>")
        out.append("</tbody></table>")

    return ("\n".join(out) + "\n", total, unused)


def _esc(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Bijlage Query's voor de beheerhandleiding.")
    ap.add_argument("--repo", default="", help="NLCSdev-repo (default: automatisch).")
    ap.add_argument("--out", default="", help="uitvoer-md (default: docs/managementmanual/12.md).")
    ap.add_argument("--branch", default="development", help="GitHub-branch voor de links.")
    args = ap.parse_args(argv)

    repo = os.path.abspath(args.repo) if args.repo else find_repo()
    out = os.path.abspath(args.out) if args.out else os.path.join(
        repo, "docs", "managementmanual", "12.md")

    md, total, unused = build_md(repo, args.branch)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(md)
    print(f"OK: {total} query's ({unused} zonder skill) -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
