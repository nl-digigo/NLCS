#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""imbor_gwsw.py - overzicht van de GWSW-concepten in de IMBOR-kern 2025.

Leest de IMBOR-kern-2025-TTL (rdflib) en bepaalt de GWSW-concepten die in de kern zijn
opgenomen, plus de IMBOR-concepten die zelf (via rdfs:subClassOf) een GWSW-concept als
bovenliggend type hebben. Uitvoer:

* een CSV (tabellen/objectgericht/hulpmiddelen/gwsw-in-imbor.csv) met per concept soort,
  URI, naam, definitie, bovenliggend concept, gekoppeld GWSW-concept en of het concept ook
  in de NLCS-rioleringsclassificatie zit;
* een zelfstandige HTML-taxonomie (verweven IMBOR/GWSW-boom): GWSW-concepten blauw, de
  IMBOR-concepten met een directe GWSW-koppeling gemarkeerd, de overige (bovenliggende)
  IMBOR-concepten grijs, en een badge NLCS bij de GWSW-concepten die ook in de
  NLCS-rioleringsclassificatie voorkomen.

De NLCS-overlap wordt live uit de classificatie-RI gequeryd (skos:exactMatch -> GWSW);
login uit de Windows-kluis. TTL-pad + endpoint staan in een los locaties-bestand
(taxonomie-gwsw-in-imbor.locaties) dat de skill eerst opent en bevestigt.
"""
import argparse
import csv
import html
import io
import os
import sys
import webbrowser
from collections import defaultdict


GWSW_NS = "data.gwsw.nl"
IMBOR_NS = "data.crow.nl/imbor"


def _pkg_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.abspath(__file__))


def _add_sibling_paths() -> None:
    here = os.path.dirname(os.path.abspath(__file__))
    p = os.path.join(os.path.dirname(here), "nlcs_token")
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)


_add_sibling_paths()
from nlcs_sparql import get_credentials, normalize_endpoint, run_sparql  # noqa: E402


# -- locaties-bestand -------------------------------------------------------
def read_locaties(path: str) -> dict:
    out = {}
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, _, v = s.partition("=")
                out[k.strip().lower()] = v.strip()
    return out


def default_repo_root() -> str:
    d = _pkg_dir()
    for _ in range(8):
        if os.path.isdir(os.path.join(d, "docs")) and \
           os.path.isdir(os.path.join(d, "code")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return _pkg_dir()


# -- IMBOR-kern-TTL parsen --------------------------------------------------
class Kern:
    """Geparste IMBOR-kern: labels, definities en de subClassOf-relaties."""

    def __init__(self):
        self.pref = {}                     # uri -> prefLabel
        self.label = {}                    # uri -> rdfs:label (fallback-naam)
        self.defi = {}                     # uri -> definition
        self.parents = defaultdict(set)    # child -> {parent}
        self.children = defaultdict(set)   # parent -> {child}
        self.gwsw = set()                  # alle GWSW-concept-URI's in de kern
        self.imbor = set()                 # alle IMBOR-concept-URI's in de kern

    def kind(self, uri: str) -> str:
        if GWSW_NS in uri:
            return "gwsw"
        if IMBOR_NS in uri:
            return "imbor"
        return "other"

    def name(self, uri: str) -> str:
        return self.pref.get(uri) or self.label.get(uri) \
            or uri.rsplit("/", 1)[-1].rsplit("#", 1)[-1]

    def nodes(self) -> set:
        """Alle knopen die in de subClassOf-relaties voorkomen (child of parent)."""
        out = set(self.parents) | set(self.children)
        for ps in self.parents.values():
            out |= ps
        return out


# Externe (niet-IMBOR/niet-GWSW) ontologieen -> korte bron-labels voor de chips.
_NS_LABELS = [
    ("w3id.org/nen2660/def", "NEN2660-2"),
    ("nen3610", "NEN3610"),
    ("inspire.ec.europa.eu", "INSPIRE"),
    ("w3id.org/sml/def", "SML"),
    ("qudt.org", "QUDT"),
    ("identifier.overheid.nl/tooi", "TOOI"),
    ("opengis.net/ont/sf", "OGC-SF"),
]


def source_label(uri: str) -> str:
    for frag, lab in _NS_LABELS:
        if frag in uri:
            return lab
    return "EXTERN"


def parse_kern(ttl_path: str, log) -> Kern:
    if not ttl_path or not os.path.isfile(ttl_path):
        print(f"FOUT: IMBOR-kern-TTL niet gevonden ({ttl_path or 'leeg'}).",
              file=sys.stderr)
        raise SystemExit(2)
    from rdflib import Graph
    from rdflib.namespace import RDFS, SKOS
    g = Graph()
    g.parse(ttl_path)
    k = Kern()
    for s, o in g.subject_objects(SKOS.prefLabel):
        k.pref[str(s)] = str(o)
    for s, o in g.subject_objects(RDFS.label):
        su = str(s)
        if su not in k.label:
            k.label[su] = str(o)
    for s, o in g.subject_objects(SKOS.definition):
        su = str(s)
        if su not in k.defi:
            k.defi[su] = str(o)
    for s, o in g.subject_objects(RDFS.subClassOf):
        cu, pu = str(s), str(o)
        k.parents[cu].add(pu)
        k.children[pu].add(cu)
    for s in set(g.subjects()):
        su = str(s)
        if GWSW_NS in su:
            k.gwsw.add(su)
        elif IMBOR_NS in su:
            k.imbor.add(su)
    log(f"  IMBOR-kern: {len(k.imbor)} IMBOR- en {len(k.gwsw)} GWSW-concepten "
        f"({len(g)} triples).")
    return k


# -- NLCS-rioleringsclassificatie (endpoint) --------------------------------
NLCS_QUERY = """PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
SELECT DISTINCT ?gwsw ?name WHERE {
  ?o skos:exactMatch ?gwsw .
  FILTER (CONTAINS(STR(?gwsw), "%s"))
  OPTIONAL { ?o skos:prefLabel ?name }
}""" % GWSW_NS


def fetch_nlcs_gwsw(endpoint, key, secret, log):
    """(uri_set, name_tail_set, titles) van de GWSW-concepten waar de
    NLCS-classificatie-RI met skos:exactMatch naar verwijst."""
    text = run_sparql(endpoint, NLCS_QUERY, key, secret, accept="text/csv",
                      timeout=300)
    uris, tails, titles = set(), set(), defaultdict(set)
    for r in csv.DictReader(io.StringIO(text)):
        u = (r.get("gwsw") or "").strip()
        if not u:
            continue
        uris.add(u)
        tails.add(u.rsplit("/", 1)[-1])
        nm = (r.get("name") or "").strip()
        if nm:
            titles[u].add(nm)
    log(f"  NLCS-rioleringsclassificatie: {len(uris)} GWSW-concepten "
        f"met een skos:exactMatch.")
    return uris, tails, titles


# -- analyse: kept-set + verweven boom --------------------------------------
def _walk(seeds, adj):
    """Alle knopen bereikbaar vanuit seeds via adjacency-map (excl. de seeds)."""
    seen, stack = set(), []
    for s in seeds:
        stack.extend(adj.get(s, ()))
    while stack:
        n = stack.pop()
        if n in seen:
            continue
        seen.add(n)
        stack.extend(adj.get(n, ()))
    return seen


def analyse(k: Kern, log):
    """Bepaal de getoonde knopen, hun soort en de her-ouderde boom."""
    ancestors_of_gwsw = _walk(k.gwsw, k.parents)       # alle voorouders (elk soort)
    descendants_of_gwsw = _walk(k.gwsw, k.children)    # alle afstammelingen
    # externe (top-ontologie) concepten die boven een GWSW/IMBOR-concept liggen
    external = {u for u in k.nodes() if k.kind(u) == "other"}
    external_anc = ancestors_of_gwsw & external
    kept = set(k.gwsw) \
        | (ancestors_of_gwsw & k.imbor) \
        | (descendants_of_gwsw & k.imbor) \
        | external_anc

    # IMBOR-concepten met een DIRECTE GWSW-parent (de "koppelende" concepten)
    link_parent = {}       # imbor-uri -> gwsw-parent-uri
    for u in (kept & k.imbor):
        gps = sorted(p for p in k.parents.get(u, ()) if p in k.gwsw)
        if gps:
            link_parent[u] = gps[0]

    # soort per knoop
    node_kind = {}
    for u in kept:
        if u in k.gwsw:
            node_kind[u] = "gwsw"
        elif u in k.imbor:
            node_kind[u] = "link" if u in link_parent else "imbor"
        else:
            node_kind[u] = "top"   # externe top-ontologie (NEN2660-2, NEN3610, ...)

    # her-ouderen: dichtstbijzijnde behouden voorouder (BFS omhoog)
    display_parent = {}
    for u in kept:
        dp, seen = None, set()
        frontier = sorted(k.parents.get(u, ()))
        while frontier and dp is None:
            nxt = []
            for p in frontier:
                if p in seen:
                    continue
                seen.add(p)
                if p in kept:
                    dp = p
                    break
                nxt.extend(sorted(k.parents.get(p, ())))
            frontier = nxt
        display_parent[u] = dp

    children = defaultdict(list)
    roots = []
    for u in kept:
        dp = display_parent.get(u)
        (children[dp] if dp else roots).append(u)

    n_gwsw = sum(1 for v in node_kind.values() if v == "gwsw")
    n_link = len(link_parent)
    n_top = sum(1 for v in node_kind.values() if v == "top")
    log(f"  Getoond: {len(kept)} knopen ({n_gwsw} GWSW-concepten, "
        f"{n_link} IMBOR-concepten met directe GWSW-koppeling, "
        f"{n_top} externe top-ontologie-concepten, {len(roots)} roots).")
    return kept, node_kind, link_parent, children, roots, n_gwsw, n_link, n_top


# -- HTML -------------------------------------------------------------------
_CSS = """
.nlcs-tax{margin:0 auto;max-width:1000px;color:#1a1a2e;
  font:15px/1.5 "Segoe UI",system-ui,sans-serif}
.nlcs-tax .tax-legend{display:flex;gap:16px;flex-wrap:wrap;align-items:center;
  margin:0 0 16px;font-size:13px;color:#555}
.nlcs-tax .tax-legend .item{display:inline-flex;align-items:center;gap:6px}
.nlcs-tax .tax-legend .sw{display:inline-block;width:12px;height:12px;border-radius:3px;
  vertical-align:middle}
.nlcs-tax .tax-boom ul{list-style:none;margin:0;padding-left:18px;
  border-left:1px solid #d7d9e0}
.nlcs-tax .tax-boom>ul{border-left:0;padding-left:0}
.nlcs-tax .tax-boom li{margin:3px 0}
.nlcs-tax .tax-boom summary{cursor:pointer}
.nlcs-tax .tax-boom summary::-webkit-details-marker{color:#8a8a99}
.nlcs-tax .tax-boom .leaf{list-style:none}
.nlcs-tax .label{font-weight:600}
.nlcs-tax .label.n-gwsw{color:#0b5bd3}
.nlcs-tax .label.n-link{color:#1a1a2e}
.nlcs-tax .label.n-imbor{color:#8a8a99;font-weight:500}
.nlcs-tax .label.n-top{color:#8a8a99;font-weight:500;font-style:italic}
.nlcs-tax .chip{display:inline-block;font:600 10px/1 "Segoe UI";letter-spacing:.04em;
  padding:3px 6px;border-radius:4px;color:#fff;text-transform:uppercase;
  margin-left:6px;vertical-align:middle;white-space:nowrap}
.nlcs-tax .chip.gwsw{background:#0b5bd3}
.nlcs-tax .chip.link{background:#5a7fb5}
.nlcs-tax .chip.nlcs{background:#e8590c}
.nlcs-tax .chip.ext{background:#adb3c0}
.nlcs-tax figcaption{margin-top:16px;font-size:13px;color:#444;
  border-top:1px solid #d7d9e0;padding-top:10px}
.nlcs-tax .count{font-weight:600}
"""


def _esc(s):
    return html.escape(s or "", quote=True)


def render_figure(k, kept, node_kind, link_parent, children, roots,
                  nlcs_uris, nlcs_tails, nlcs_titles, caption):
    """Bouw alleen het <figure>-blok (met gescopete <style> erin). Dit blok is
    zelfstandig en kan rechtstreeks in een ReSpec-/Markdown-document worden opgenomen.
    Bewust zonder lege regels binnenin, zodat een Markdown-parser het als één
    (raw) HTML-blok doorlaat."""
    def in_nlcs(uri):
        return uri in nlcs_uris or uri.rsplit("/", 1)[-1] in nlcs_tails

    def chips(uri):
        kind = node_kind[uri]
        parts = []
        if kind == "gwsw":
            parts.append('<span class="chip gwsw">GWSW</span>')
            if in_nlcs(uri):
                t = "; ".join(sorted(nlcs_titles.get(uri, []))) \
                    or "in de NLCS-rioleringsclassificatie"
                parts.append(f'<span class="chip nlcs" title="{_esc(t)}">NLCS</span>')
        elif kind == "link":
            gp = link_parent[uri]
            parts.append(f'<span class="chip link" title="{_esc(k.name(gp))}">'
                         f'GWSW: {_esc(k.name(gp))}</span>')
        elif kind == "top":
            src = source_label(uri)
            parts.append(f'<span class="chip ext" title="{_esc(uri)}">{_esc(src)}</span>')
        return "".join(parts)

    # externe/top-ontologie-knopen eerst, dan op naam (zodat NEN2660-2 bovenaan begint)
    def sort_key(u):
        return (0 if node_kind[u] == "top" else 1, k.name(u).casefold())

    def node(uri):
        kids = sorted(children.get(uri, []), key=sort_key)
        cls = {"gwsw": "n-gwsw", "link": "n-link", "imbor": "n-imbor",
               "top": "n-top"}[node_kind[uri]]
        label = f'<span class="label {cls}">{_esc(k.name(uri))}</span>{chips(uri)}'
        if kids:
            inner = "".join(node(c) for c in kids)
            return (f'<li><details open><summary>{label}</summary>'
                    f'<ul>{inner}</ul></details></li>')
        return f'<li class="leaf">{label}</li>'

    roots_sorted = sorted(roots, key=sort_key)
    tree = "".join(node(u) for u in roots_sorted)

    legend = (
        '<div class="tax-legend">'
        '<span class="item"><span class="sw" style="background:#0b5bd3"></span>'
        'GWSW-concept</span>'
        '<span class="item"><span class="sw" style="background:#5a7fb5"></span>'
        'IMBOR-concept met directe GWSW-koppeling</span>'
        '<span class="item"><span class="sw" style="background:#c9ccd6"></span>'
        'bovenliggend IMBOR-concept</span>'
        '<span class="item"><span class="chip ext">NEN2660-2</span>'
        'externe top-ontologie (NEN2660-2, NEN3610, ...)</span>'
        '<span class="item"><span class="chip nlcs">NLCS</span>'
        'ook in de NLCS-rioleringsclassificatie</span>'
        '</div>'
    )
    return (
        '<figure class="nlcs-tax">\n'
        f'<style>{_CSS}</style>\n'
        f'{legend}\n'
        f'<div class="tax-boom"><ul>{tree}</ul></div>\n'
        f'<figcaption>{caption}</figcaption>\n'
        '</figure>\n'
    )


def wrap_page(figure, title):
    """Zelfstandige HTML-pagina rond het figure-blok (om te openen in de browser)."""
    return (
        '<!doctype html>\n<html lang="nl"><head><meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f'<title>{_esc(title)}</title></head>\n<body>\n{figure}</body></html>\n'
    )


# -- CSV --------------------------------------------------------------------
def write_csv(path, k, nlcs_uris, nlcs_tails, link_parent, log):
    def in_nlcs(uri):
        return uri in nlcs_uris or uri.rsplit("/", 1)[-1] in nlcs_tails

    def parent_names(uri):
        return "; ".join(sorted(k.name(p) for p in k.parents.get(uri, ())))

    rows = []
    # 1) alle GWSW-concepten in de kern
    for u in sorted(k.gwsw, key=lambda x: k.name(x).casefold()):
        rows.append({
            "soort": "GWSW-concept",
            "concept-URI": u,
            "naam": k.name(u),
            "definitie": k.defi.get(u, ""),
            "bovenliggend-concept": parent_names(u),
            "gekoppeld-GWSW-concept": "",
            "in-NLCS-rioleringsclassificatie": "ja" if in_nlcs(u) else "nee",
        })
    # 2) IMBOR-concepten met een directe GWSW-koppeling
    for u in sorted(link_parent, key=lambda x: k.name(x).casefold()):
        gp = link_parent[u]
        rows.append({
            "soort": "IMBOR-met-GWSW",
            "concept-URI": u,
            "naam": k.name(u),
            "definitie": k.defi.get(u, ""),
            "bovenliggend-concept": parent_names(u),
            "gekoppeld-GWSW-concept": k.name(gp),
            "in-NLCS-rioleringsclassificatie": "ja" if in_nlcs(gp) else "nee",
        })
    cols = ["soort", "concept-URI", "naam", "definitie", "bovenliggend-concept",
            "gekoppeld-GWSW-concept", "in-NLCS-rioleringsclassificatie"]
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    n_nlcs = sum(1 for r in rows if r["in-NLCS-rioleringsclassificatie"] == "ja")
    log(f"  CSV: {len(rows)} rijen ({len(k.gwsw)} GWSW + {len(link_parent)} "
        f"IMBOR-koppelingen); {n_nlcs} met in-NLCS = ja.")
    return len(rows), n_nlcs


DEFAULT_CAPTION = (
    "GWSW-concepten in de IMBOR-kern 2025 en hun plaats in de IMBOR-taxonomie: "
    "GWSW-concepten zijn blauw, de IMBOR-concepten die zelf een GWSW-concept als "
    "bovenliggend type hebben zijn gemarkeerd, en de overige (bovenliggende) "
    "IMBOR-concepten die naar die koppelingen leiden zijn grijs. Een badge NLCS geeft aan "
    "dat het GWSW-concept ook in de NLCS-rioleringsclassificatie voorkomt "
    "(skos:exactMatch). De bovenliggende externe concepten (met NEN2660-2 als "
    "top-ontologie, daaronder o.a. NEN3610-2022) zijn grijs-cursief met hun bron als "
    "label. {n_gwsw} GWSW-concepten in de kern, waarvan "
    "<span class=\"count\">{n_nlcs}</span> ook in de NLCS-rioleringsclassificatie; "
    "{n_link} IMBOR-concepten met een directe GWSW-koppeling."
)


# -- CLI --------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="GWSW-in-IMBOR",
        description="Overzicht (CSV + HTML-taxonomie) van de GWSW-concepten in de "
                    "IMBOR-kern 2025, met NLCS-rioleringsclassificatie-overlap.")
    ap.add_argument("--locaties", default="",
                    help="pad naar taxonomie-gwsw-in-imbor.locaties (default: naast de tool)")
    ap.add_argument("--imbor-ttl", default="", help="pad naar de IMBOR-kern-2025-TTL")
    ap.add_argument("--endpoint", default="",
                    help="classificatie-RI SPARQL-endpoint (NLCS-overlap)")
    ap.add_argument("--out-html", default="", help="uitvoer-HTML (default docs/changelog/...)")
    ap.add_argument("--out-fragment", default="",
                    help="uitvoer-fragment: alleen het <figure>-blok voor opname in een "
                         "ReSpec-/Markdown-doc (default: naast de HTML, "
                         "...-fragment.html)")
    ap.add_argument("--out-csv", default="",
                    help="uitvoer-CSV (default tabellen/objectgericht/hulpmiddelen/gwsw-in-imbor.csv)")
    ap.add_argument("--title", default="", help="paginatitel")
    ap.add_argument("--no-nlcs", action="store_true",
                    help="sla de NLCS-overlap-query over (geen login/endpoint nodig)")
    ap.add_argument("--no-open", action="store_true")
    args = ap.parse_args(argv)
    log = print

    locf = args.locaties or os.path.join(_pkg_dir(), "taxonomie-gwsw-in-imbor.locaties")
    cfg = read_locaties(locf)
    imbor_ttl = args.imbor_ttl or cfg.get("imbor-ttl", "")
    endpoint = args.endpoint or cfg.get("classificatie-endpoint", "") \
        or cfg.get("endpoint", "")
    root = default_repo_root()
    out_html = args.out_html or os.path.join(root, "docs", "changelog",
                                             "taxonomie-gwsw-in-imbor.html")
    out_csv = args.out_csv or os.path.join(root, "tabellen", "objectgericht",
                                           "hulpmiddelen", "gwsw-in-imbor.csv")
    base, _ext = os.path.splitext(out_html)
    out_frag = args.out_fragment or (base + "-fragment.html")
    title = args.title or "GWSW-concepten in IMBOR-kern 2025"

    log(f"IMBOR-TTL  : {imbor_ttl or '(geen)'}")
    log(f"Endpoint   : {endpoint or '(geen - NLCS-overlap overgeslagen)'}")
    log(f"Uitvoer    : {out_html}")
    log(f"             {out_frag}")
    log(f"             {out_csv}\n")

    k = parse_kern(imbor_ttl, log)

    nlcs_uris, nlcs_tails, nlcs_titles = set(), set(), {}
    if args.no_nlcs or not endpoint:
        if not endpoint and not args.no_nlcs:
            log("  LET OP: geen classificatie-endpoint; NLCS-overlap NIET bepaald "
                "(NLCS-label/kolom blijft leeg).")
    else:
        endpoint_n = normalize_endpoint(endpoint)
        key, secret = get_credentials(endpoint_n)
        log("NLCS-rioleringsclassificatie queryen (skos:exactMatch -> GWSW)...")
        nlcs_uris, nlcs_tails, nlcs_titles = fetch_nlcs_gwsw(
            endpoint_n, key, secret, log)

    kept, node_kind, link_parent, children, roots, n_gwsw, n_link, n_top = analyse(k, log)
    n_rows, n_nlcs = write_csv(out_csv, k, nlcs_uris, nlcs_tails, link_parent, log)

    caption = DEFAULT_CAPTION.replace("{n_gwsw}", str(len(k.gwsw))) \
                             .replace("{n_nlcs}", str(n_nlcs)) \
                             .replace("{n_link}", str(n_link))
    figure = render_figure(k, kept, node_kind, link_parent, children, roots,
                           nlcs_uris, nlcs_tails, nlcs_titles, caption)
    page = wrap_page(figure, title)
    os.makedirs(os.path.dirname(out_html) or ".", exist_ok=True)
    with open(out_html, "w", encoding="utf-8") as f:
        f.write(page)
    os.makedirs(os.path.dirname(out_frag) or ".", exist_ok=True)
    with open(out_frag, "w", encoding="utf-8") as f:
        f.write(figure)
    log(f"\nGeschreven HTML     : {out_html}  ({len(kept)} knopen, {len(roots)} roots)")
    log(f"Geschreven fragment : {out_frag}  (<figure>-blok voor ReSpec/Markdown)")
    log(f"Geschreven CSV      : {out_csv}  ({n_rows} rijen)")
    if not args.no_open:
        webbrowser.open(os.path.abspath(out_html))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
