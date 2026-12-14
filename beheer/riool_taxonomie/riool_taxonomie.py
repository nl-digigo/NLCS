#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""riool_taxonomie.py - taxonomie-objectenboom van de classificatie-RI als HTML.

Toont ALLEEN de objecttypen die ZELF een directe koppeling (skos:exactMatch) naar GWSW
en/of IMBOR introduceren; objecttypen die zo'n koppeling alleen erven (een bovenliggend
type heeft dezelfde koppeling al) worden weggelaten. Naast de objectnaam staan badges
GWSW/IMBOR. Een IMBOR-koppeling geldt als het object zelf naar IMBOR verwijst OF als zijn
gekoppelde GWSW-concept ook in de IMBOR-kern 2025 zit.

Bron: de classificatie-RI-publicatie wordt live gequeryd (directe exactMatch + boom);
login uit de Windows-kluis. De GWSW- en IMBOR-kern-2025-TTL (voor labels + kern-
lidmaatschap) worden lokaal met rdflib gelezen. De SPARQL-/TTL-locaties staan in een los
locaties-bestand (taxonomie-riolering.locaties) dat de skill eerst opent en bevestigt.

Uitvoer: één zelfstandig HTML-bestand (geneste boom + badges + figcaption).
"""
import argparse
import csv
import html
import io
import os
import sys
import webbrowser
from collections import defaultdict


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


GWSW_NS = "data.gwsw.nl"
IMBOR_NS = "data.crow.nl/imbor"

QUERY = """PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
PREFIX nen2660: <https://w3id.org/nen2660/def#>
SELECT ?uri ?name ?parent ?gwsw ?imbor WHERE {
  ?uri a owl:Class .
  ?uri rdfs:subClassOf+ nen2660:RealObject .
  FILTER (CONTAINS(STR(?uri), "nlcs-class/"))
  ?uri skos:prefLabel ?name .
  FILTER (?name NOT IN ("actor"@nl, "agent"@en))
  OPTIONAL {
    ?uri rdfs:subClassOf ?parent .
    ?parent rdfs:subClassOf+ nen2660:RealObject .
    FILTER (CONTAINS(STR(?parent), "nlcs-class/"))
  }
  OPTIONAL { ?uri skos:exactMatch ?gwsw .  FILTER (CONTAINS(STR(?gwsw),  "%s")) }
  OPTIONAL { ?uri skos:exactMatch ?imbor . FILTER (CONTAINS(STR(?imbor), "%s")) }
}""" % (GWSW_NS, IMBOR_NS)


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


# -- data ophalen -----------------------------------------------------------
class Obj:
    __slots__ = ("uri", "name", "parents", "gwsw", "imbor")

    def __init__(self, uri, name):
        self.uri = uri
        self.name = name
        self.parents = set()
        self.gwsw = set()
        self.imbor = set()


def fetch_objects(endpoint, key, secret) -> dict:
    """Draai de query en aggregeer per object-URI."""
    text = run_sparql(endpoint, QUERY, key, secret, accept="text/csv", timeout=300)
    objs = {}
    for r in csv.DictReader(io.StringIO(text)):
        uri = (r.get("uri") or "").strip()
        if not uri:
            continue
        o = objs.get(uri)
        if o is None:
            o = objs[uri] = Obj(uri, (r.get("name") or "").strip())
        p = (r.get("parent") or "").strip()
        if p:
            o.parents.add(p)
        g = (r.get("gwsw") or "").strip()
        if g:
            o.gwsw.add(g)
        i = (r.get("imbor") or "").strip()
        if i:
            o.imbor.add(i)
    return objs


# -- TTL's parsen -----------------------------------------------------------
def parse_gwsw_labels(ttl_path, log) -> dict:
    """{gwswURI: prefLabel} uit de GWSW-model-TTL (voor de badge-tooltip)."""
    labels = {}
    if not ttl_path or not os.path.isfile(ttl_path):
        log(f"  LET OP: GWSW-TTL niet gevonden ({ttl_path or 'leeg'}); "
            f"GWSW-labels vallen terug op de URI.")
        return labels
    from rdflib import Graph
    from rdflib.namespace import SKOS, RDFS
    g = Graph()
    g.parse(ttl_path)
    for s, _p, o in g:
        su = str(s)
        if GWSW_NS in su and su not in labels and _p in (SKOS.prefLabel, RDFS.label):
            labels[su] = str(o)
    log(f"  GWSW-TTL: {len(labels)} concept-labels.")
    return labels


def parse_imbor_kern_gwsw(ttl_path, log) -> set:
    """Verzameling GWSW-concept-URI's die in de IMBOR-kern-2025-TTL voorkomen."""
    kern = set()
    if not ttl_path or not os.path.isfile(ttl_path):
        log(f"  LET OP: IMBOR-kern-TTL niet gevonden ({ttl_path or 'leeg'}); "
            f"IMBOR via GWSW-kern wordt NIET bepaald (alleen directe IMBOR-exactMatch).")
        return kern
    from rdflib import Graph
    g = Graph()
    g.parse(ttl_path)
    for s, p, o in g:
        for term in (s, p, o):
            ts = str(term)
            if GWSW_NS in ts:
                kern.add(ts)
    log(f"  IMBOR-kern-TTL: {len(kern)} GWSW-concept-URI's in de kern.")
    return kern


# -- analyse: introducers + boom -------------------------------------------
def ancestors(uri, objs) -> set:
    seen, stack = set(), list(objs[uri].parents)
    while stack:
        p = stack.pop()
        if p in seen or p not in objs:
            continue
        seen.add(p)
        stack.extend(objs[p].parents)
    return seen


def build_tree(objs, kern_gwsw, log):
    """Bepaal getoonde (introducer-)objecten + badges + her-ouderde boom."""
    shown = {}          # uri -> {"gwsw": bool, "imbor": bool}
    for uri, o in objs.items():
        anc = ancestors(uri, objs)
        anc_targets = set()
        for a in anc:
            anc_targets |= objs[a].gwsw | objs[a].imbor
        new_gwsw = o.gwsw - anc_targets
        new_imbor = o.imbor - anc_targets
        # IMBOR ook via een GWSW-concept dat in de IMBOR-kern zit
        imbor_via_kern = any(g in kern_gwsw for g in new_gwsw)
        gwsw_badge = bool(new_gwsw)
        imbor_badge = bool(new_imbor) or imbor_via_kern
        if gwsw_badge or imbor_badge:
            shown[uri] = {"gwsw": gwsw_badge, "imbor": imbor_badge}

    # her-ouderen naar dichtstbijzijnde getoonde voorouder (BFS over parents)
    display_parent = {}
    for uri in shown:
        dp, frontier, seen = None, list(objs[uri].parents), set()
        while frontier:
            nxt = []
            for p in frontier:
                if p in seen or p not in objs:
                    continue
                seen.add(p)
                if p in shown:
                    dp = p
                    break
                nxt.extend(objs[p].parents)
            if dp:
                break
            frontier = nxt
        display_parent[uri] = dp

    children = defaultdict(list)
    roots = []
    for uri in shown:
        dp = display_parent.get(uri)
        (children[dp] if dp else roots).append(uri)
    n_g = sum(1 for v in shown.values() if v["gwsw"])
    n_i = sum(1 for v in shown.values() if v["imbor"])
    log(f"  Getoond: {len(shown)} objecttypen "
        f"({n_g} met GWSW-, {n_i} met IMBOR-koppeling).")
    return shown, children, roots, n_g, n_i


# -- HTML -------------------------------------------------------------------
_CSS = """
:root{--ink:#1a1a2e;--line:#d7d9e0;--gwsw:#0b7285;--imbor:#8f3f00;--bg:#fff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
  font:15px/1.5 "Segoe UI",system-ui,sans-serif;padding:24px 16px}
figure{margin:0 auto;max-width:960px}
h1{font-size:20px;margin:0 0 4px}
.tree,.tree ul{list-style:none;margin:0;padding:0}
.tree ul{margin-left:18px;border-left:1px solid var(--line);padding-left:14px}
.tree li{margin:3px 0}
.node{display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap}
.nm{font-weight:600}
.badge{font:600 10px/1 "Segoe UI";letter-spacing:.04em;padding:3px 6px;border-radius:4px;
  color:#fff;text-transform:uppercase}
.badge.gwsw{background:var(--gwsw)}
.badge.imbor{background:var(--imbor)}
figcaption{margin-top:16px;font-size:13px;color:#444;border-top:1px solid var(--line);
  padding-top:10px}
.count{font-weight:600}
"""


def _esc(s):
    return html.escape(s or "", quote=True)


def render_html(objs, shown, children, roots, n_g, n_i, version, title, caption):
    def badges(uri):
        b = shown[uri]
        parts = []
        if b["gwsw"]:
            g = "; ".join(sorted(objs[uri].gwsw))
            parts.append(f'<span class="badge gwsw" title="{_esc(g)}">GWSW</span>')
        if b["imbor"]:
            i = "; ".join(sorted(objs[uri].imbor)) or "via GWSW-concept in IMBOR-kern 2025"
            parts.append(f'<span class="badge imbor" title="{_esc(i)}">IMBOR</span>')
        return "".join(parts)

    def node(uri, depth):
        kids = sorted(children.get(uri, []), key=lambda u: objs[u].name.casefold())
        li = [f'<li><span class="node"><span class="nm">{_esc(objs[uri].name)}</span>'
              f'{badges(uri)}</span>']
        if kids:
            li.append("<ul>")
            li.extend(node(k, depth + 1) for k in kids)
            li.append("</ul>")
        li.append("</li>")
        return "".join(li)

    roots_sorted = sorted(roots, key=lambda u: objs[u].name.casefold())
    tree = "".join(node(u, 0) for u in roots_sorted)
    cap = caption.replace("{n_imbor}", f'<span class="count">{n_i}</span>') \
                 .replace("{n_total}", str(len(shown))) \
                 .replace("{n_gwsw}", str(n_g))
    return f"""<!doctype html>
<html lang="nl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(title)}</title>
<style>{_CSS}</style></head>
<body><figure>
<h1>{_esc(title)}</h1>
<ul class="tree">{tree}</ul>
<figcaption>{cap}</figcaption>
</figure></body></html>
"""


DEFAULT_CAPTION = (
    "Taxonomie van NLCS Objectgericht Rioleringen {version}: objecttypen die zelf een "
    "directe koppeling (skos:exactMatch) naar GWSW of IMBOR introduceren; objecttypen "
    "waarvan een bovenliggend type al dezelfde koppeling heeft (overerving) zijn "
    "weggelaten. Een IMBOR-koppeling is aangegeven als het objecttype zelf naar IMBOR "
    "verwijst &oacute;f als het gekoppelde GWSW-concept ook in de IMBOR-kern 2025 is "
    "opgenomen. {n_total} objecttypen, waarvan {n_imbor} met een koppeling naar IMBOR."
)


# -- CLI --------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="Riool-Taxonomie",
        description="Classificatie-RI taxonomie (GWSW/IMBOR) als HTML-objectenboom.")
    ap.add_argument("--locaties", default="",
                    help="pad naar taxonomie-riolering.locaties (default: naast de tool)")
    ap.add_argument("--endpoint", default="", help="classificatie-RI SPARQL-endpoint")
    ap.add_argument("--gwsw-ttl", default="", help="pad naar de GWSW-model-TTL")
    ap.add_argument("--imbor-ttl", default="", help="pad naar de IMBOR-kern-2025-TTL")
    ap.add_argument("--version", default="5-0", help="versielabel (default 5-0)")
    ap.add_argument("--out", default="", help="uitvoer-HTML (default docs/changelog/...)")
    ap.add_argument("--title", default="", help="paginatitel")
    ap.add_argument("--no-open", action="store_true")
    args = ap.parse_args(argv)
    log = print

    locf = args.locaties or os.path.join(_pkg_dir(), "taxonomie-riolering.locaties")
    cfg = read_locaties(locf)
    endpoint = args.endpoint or cfg.get("endpoint", "")
    if not endpoint:
        print(f"FOUT: geen 'endpoint' ingevuld. Vul het aan in {locf} of geef "
              f"--endpoint mee.", file=sys.stderr)
        return 2
    endpoint = normalize_endpoint(endpoint)
    gwsw_ttl = args.gwsw_ttl or cfg.get("gwsw-ttl", "")
    imbor_ttl = args.imbor_ttl or cfg.get("imbor-ttl", "")
    vdash = (args.version or "5-0").replace(".", "-")
    title = args.title or f"Taxonomie NLCS Objectgericht Rioleringen {vdash.replace('-', '.')}"
    out = args.out or os.path.join(default_repo_root(), "docs", "changelog",
                                   f"taxonomie-riolering-{vdash}.html")

    log(f"Endpoint   : {endpoint}")
    log(f"GWSW-TTL   : {gwsw_ttl or '(geen)'}")
    log(f"IMBOR-TTL  : {imbor_ttl or '(geen)'}")
    log(f"Uitvoer    : {out}\n")

    key, secret = get_credentials(endpoint)
    log("Classificatie queryen (directe exactMatch + boom)...")
    objs = fetch_objects(endpoint, key, secret)
    log(f"  {len(objs)} classificatie-objecten opgehaald.")
    gwsw_labels = parse_gwsw_labels(gwsw_ttl, log)  # noqa: F841 (tooltip-reserve)
    kern_gwsw = parse_imbor_kern_gwsw(imbor_ttl, log)
    shown, children, roots, n_g, n_i = build_tree(objs, kern_gwsw, log)

    caption = DEFAULT_CAPTION.replace("{version}", vdash.replace("-", "."))
    page = render_html(objs, shown, children, roots, n_g, n_i, vdash, title, caption)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    log(f"\nGeschreven: {out}  ({len(shown)} objecttypen, {len(roots)} roots)")
    if not args.no_open:
        webbrowser.open(os.path.abspath(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
