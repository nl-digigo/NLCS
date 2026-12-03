#!/usr/bin/env python3
"""
generate_lijndiktes.py - HTML-overzicht van lijndiktes per hoofdgroep.

Leest de NLCS-objectentabellen (per hoofdgroep één CSV: objecten-<CODE>-<versie>.csv)
en maakt per hoofdgroep een objectenboom (object -> subobject01..05) met bij elk
object de 4 lineweights lw_b/lw_n/lw_v/lw_t (bestaand/nieuw/vervallen/tijdelijk).

Inklappen: een tak wordt ingeklapt (alleen het bovenste object getoond) zodra dat
object ÉN alle onderliggende objecten exact dezelfde 4 diktes hebben (volledig
homogene tak). Zit er ergens dieper een afwijkende dikte, dan wordt de hele tak
getoond. Bedoeld als overzicht voor de expertcommissie.

Gebruik:
    python generate_lijndiktes.py --objectentabellen "<map>" [--output "<pad.html>"]
"""

from __future__ import annotations

import argparse
import csv
import datetime
import glob
import html as _html
import os
import re

LW_COLS = ["lw_b", "lw_n", "lw_v", "lw_t"]
LW_LABEL = {"lw_b": "B", "lw_n": "N", "lw_v": "V", "lw_t": "T"}
LW_TITLE = {"lw_b": "bestaand", "lw_n": "nieuw",
            "lw_v": "vervallen", "lw_t": "tijdelijk"}
SUBCOLS = ["object", "subobject01", "subobject02", "subobject03",
           "subobject04", "subobject05"]

# Standaard-uitvoermap (expertcommissie); de bestandsnaam bevat de versie.
DEFAULT_OUTPUT_DIR = (r"C:\Users\100289\OneDrive - CROW\Documents\GitHub"
                      r"\NLCSdev\docs\changelog\expertcommissie")


def esc(t) -> str:
    return _html.escape("" if t is None else str(t), quote=True)


def hoofdgroep_from_filename(path: str) -> str:
    """'objecten-BC-5-2.csv' -> 'BC' (laatste puur-alfabetische segment)."""
    stem = os.path.splitext(os.path.basename(path))[0]
    alpha = [p for p in stem.split("-")[1:] if p.isalpha()]
    return alpha[-1].upper() if alpha else stem.upper()


def version_from_filename(path: str) -> str:
    m = re.search(r"(\d+)-(\d+)", os.path.basename(path))
    return f"{m.group(1)}.{m.group(2)}" if m else ""


# ---------------------------------------------------------------------------
# Boom
# ---------------------------------------------------------------------------
class Node:
    __slots__ = ("name", "diktes", "children")

    def __init__(self, name: str):
        self.name = name
        self.diktes = None            # tuple(4) of None (geen eigen rij)
        self.children: dict[str, "Node"] = {}

    def child(self, name: str) -> "Node":
        if name not in self.children:
            self.children[name] = Node(name)
        return self.children[name]


def build_tree(rows: list[dict]) -> Node:
    root = Node("")
    for r in rows:
        path = [(r.get(c) or "").strip() for c in SUBCOLS]
        path = [p for p in path if p]
        if not path:
            continue
        node = root
        for seg in path:
            node = node.child(seg)
        node.diktes = tuple((r.get(c) or "").strip() for c in LW_COLS)
    return root


def collect_diktes(node: Node, acc: set) -> None:
    if node.diktes is not None:
        acc.add(node.diktes)
    for ch in node.children.values():
        collect_diktes(ch, acc)


def subtree_rows(node: Node) -> int:
    """Aantal objecten (rijen met eigen diktes) in deze tak, incl. de knoop zelf."""
    n = 1 if node.diktes is not None else 0
    for ch in node.children.values():
        n += subtree_rows(ch)
    return n


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------
# Lijndikte (mm) -> dikte van het voorbeeldlijntje in px (zichtbaar verschil).
def _px(mm: str) -> float:
    try:
        return max(1.0, round(float(mm) * 7.0, 2))
    except (TypeError, ValueError):
        return 0.0


def _cells_html(diktes, parent_diktes=None) -> str:
    """De 4 lineweight-cellen (B/N/V/T) met waarde + voorbeeldlijntje. Wijkt een
    waarde af van het bovenliggende object (`parent_diktes`), dan krijgt die cel
    de class 'diff' (gekleurde waarde/label)."""
    if not diktes:
        diktes = ("", "", "", "")
    out = ['<span class="cells">']
    for i, (col, val) in enumerate(zip(LW_COLS, diktes)):
        px = _px(val)
        line = (f'<span class="ln" style="border-top:{px}px solid var(--ink)"></span>'
                if px else '<span class="ln none"></span>')
        shown = esc(val) if val else "—"
        diff = (parent_diktes is not None and i < len(parent_diktes)
                and val != parent_diktes[i])
        cls = "cell diff" if diff else "cell"
        out.append(
            f'<span class="{cls}" title="{esc(LW_TITLE[col])}">'
            f'<span class="lab">{LW_LABEL[col]}</span>'
            f'<span class="val">{shown}</span>{line}</span>')
    out.append("</span>")
    return "".join(out)


def _render_node(node: Node, out: list, parent_diktes=None) -> None:
    acc: set = set()
    collect_diktes(node, acc)
    homogeneous = len(acc) <= 1
    rows = subtree_rows(node)
    # Representatieve diktes: eigen rij, anders de gemeenschappelijke waarde.
    diktes = node.diktes if node.diktes is not None else (
        next(iter(acc)) if acc else None)
    # Afwijkend t.o.v. het bovenliggende object? -> kleurmarkering op de regel.
    afwijkend = (parent_diktes is not None and diktes is not None
                 and diktes != parent_diktes)
    mark = " afwijkend" if afwijkend else ""

    if homogeneous or not node.children:
        extra = (f' <small class="col">(+{rows - 1} gelijk)</small>'
                 if rows > 1 else "")
        out.append(
            f'<li class="leaf{mark}"><div class="row">'
            f'<span class="nm">{esc(node.name)}{extra}</span>'
            f'{_cells_html(diktes, parent_diktes)}</div></li>')
        return

    # Niet-homogene tak: toon de knoop en klap de kinderen uit.
    out.append(f'<li class="branch{mark}"><details open><summary><div class="row">'
               f'<span class="nm">{esc(node.name)}</span>'
               f'{_cells_html(node.diktes, parent_diktes)}</div></summary>'
               '<ul class="tree">')
    # Kinderen vergelijken met de getoonde diktes van deze knoop (of, bij een
    # gat-knoop zonder eigen rij, met wat hierboven gold).
    child_parent = node.diktes if node.diktes is not None else parent_diktes
    for name in sorted(node.children, key=str.lower):
        _render_node(node.children[name], out, child_parent)
    out.append("</ul></details></li>")


_STYLE = """
:root{--yellow:#FFE103;--black:#000;--ink:#1D1D1B;--blue:#009DDB;
      --red:#FF404B;--green:#3FA534;--grey:#DCDCDC;--grey2:#818181;
      --mark:#E8601C;}
*{box-sizing:border-box;}
body{font-family:Calibri,"Segoe UI",sans-serif;margin:0;background:#f4f5f6;color:var(--ink);}
.site-header{background:var(--black);border-bottom:6px solid var(--yellow);
    padding:16px 28px;display:flex;align-items:center;gap:16px;}
.site-header .mark{color:var(--yellow);font-weight:800;font-size:1.2rem;letter-spacing:.5px;}
.site-header h1{color:#fff;font-size:1.25rem;font-weight:600;margin:0;}
.wrap{max-width:1100px;margin:0 auto;padding:22px 28px 48px;}
.info{color:var(--grey2);margin:0 0 18px;font-size:.95rem;}
.legend{background:#fff;border:1px solid var(--grey);border-left:5px solid var(--yellow);
    border-radius:4px;padding:12px 16px;margin:0 0 22px;}
.legend h2{margin:0 0 8px;font-size:1rem;}
.legend .items{display:flex;flex-wrap:wrap;gap:16px;}
.legend .it{display:flex;align-items:center;gap:8px;font-size:.85rem;}
.legend .it .ln{width:70px;}
.legend .st{color:var(--grey2);font-size:.82rem;margin-top:6px;}
section.hg{background:#fff;border:1px solid var(--grey);border-left:5px solid var(--blue);
    border-radius:4px;padding:12px 16px;margin:0 0 16px;}
section.hg>h2{margin:0 0 4px;font-size:1.1rem;}
section.hg>h2 .cnt{color:var(--grey2);font-weight:400;font-size:.8rem;margin-left:8px;}
ul.tree{list-style:none;margin:0;padding:0 0 0 4px;}
ul.tree ul.tree{padding-left:18px;border-left:1px dashed var(--grey);margin-left:6px;}
.row{display:flex;justify-content:space-between;align-items:center;gap:16px;
    padding:3px 4px;border-bottom:1px solid #f0f1f2;}
li.branch>details>summary{list-style:none;cursor:pointer;}
li.branch>details>summary::-webkit-details-marker{display:none;}
li.branch>details>summary .nm::before{content:"\\25B8  ";color:var(--grey2);}
li.branch>details[open]>summary .nm::before{content:"\\25BE  ";}
li.branch>details>summary:hover .row{background:#FFF8CC;}
li.leaf .nm{padding-left:1.1em;}
.nm{font-size:.9rem;}
.nm small.col{color:var(--grey2);font-weight:400;}
.cells{display:flex;gap:14px;flex:0 0 auto;}
.cell{display:flex;align-items:center;gap:5px;min-width:86px;}
.cell .lab{display:inline-block;width:1.1em;height:1.1em;line-height:1.1em;text-align:center;
    background:var(--grey);color:var(--ink);border-radius:3px;font-size:.68rem;font-weight:700;}
.cell .val{font-family:Consolas,monospace;font-size:.8rem;min-width:2.4em;}
.cell .ln{display:inline-block;width:42px;}
.cell .ln.none{border-top:1px dotted var(--grey2);}
/* Afwijkend kind: oranje accent op de regel + gekleurde afwijkende cel(len). */
li.afwijkend>.row,
li.afwijkend>details>summary>.row{background:#fff4ec;border-radius:3px;
    box-shadow:inset 3px 0 0 var(--mark);}
.cell.diff .val{color:var(--mark);font-weight:700;}
.cell.diff .lab{background:var(--mark);color:#fff;}
.site-footer{border-top:4px solid var(--yellow);background:var(--black);color:#cfcfcf;
    padding:12px 28px;font-size:.82rem;}
.site-footer b{color:var(--yellow);}
"""


def _legend_html() -> str:
    diktes = ["0.13", "0.18", "0.25", "0.35", "0.50", "0.70"]
    items = "".join(
        f'<span class="it"><span class="ln" '
        f'style="border-top:{_px(d)}px solid var(--ink)"></span>{d} mm</span>'
        for d in diktes)
    status = " · ".join(f'<b>{LW_LABEL[c]}</b> = {LW_TITLE[c]}' for c in LW_COLS)
    return (
        '<div class="legend"><h2>Lijndiktes (mm)</h2>'
        f'<div class="items">{items}</div>'
        f'<div class="st">Per object vier diktes: {status}.</div>'
        '<div class="st">Een object dat qua dikte <b style="color:var(--mark)">'
        'afwijkt van zijn bovenliggende object</b> is oranje gemarkeerd; de '
        'afwijkende waarde(n) zijn oranje.</div></div>')


def build_html(hoofdgroepen: list, version: str) -> str:
    today = datetime.date.today().isoformat()
    total_obj = sum(h["objects"] for h in hoofdgroepen)
    total_shown = sum(h["shown"] for h in hoofdgroepen)
    title = f"NLCS lijndiktes-overzicht{(' ' + version) if version else ''}"
    parts = [
        "<!DOCTYPE html>", '<html lang="nl"><head><meta charset="UTF-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">',
        f"<title>{esc(title)}</title><style>{_STYLE}</style></head><body>",
        '<header class="site-header"><span class="mark">digiGO</span>'
        f'<h1>{esc(title)}</h1></header>',
        '<div class="wrap">',
        f'<p class="info">Gegenereerd op {today} &middot; {len(hoofdgroepen)} '
        f'hoofdgroep(en) &middot; {total_obj} objecten, {total_shown} getoond na '
        f'inklappen van volledig gelijke takken. Voor de expertcommissie.</p>',
        _legend_html(),
    ]
    for h in hoofdgroepen:
        parts.append(f'<section class="hg"><h2>{esc(h["code"])}'
                     f'<span class="cnt">{h["objects"]} objecten &middot; '
                     f'{h["shown"]} getoond</span></h2>')
        parts.append('<ul class="tree">')
        parts.extend(h["body"])
        parts.append("</ul></section>")
    parts.append("</div>")
    parts.append('<footer class="site-footer"><b>digiGO</b> &middot; '
                 "NLCS lijndiktes-overzicht</footer></body></html>")
    return "\n".join(parts)


def _count_shown(body_html: list) -> int:
    return sum(1 for s in body_html
               if '<li class="leaf' in s or '<li class="branch' in s)


# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--objectentabellen", required=True,
                    help="Map met de objectentabellen (objecten-<CODE>-<versie>.csv).")
    ap.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR,
                    help="Map waarin de HTML wordt geschreven; de bestandsnaam "
                         "wordt automatisch lijndiktes-overzicht-<versie>.html. "
                         f"Standaard: {DEFAULT_OUTPUT_DIR}")
    ap.add_argument("--output", default="",
                    help="Volledig HTML-pad; overschrijft --output-dir en de "
                         "automatische bestandsnaam.")
    args = ap.parse_args()

    src = args.objectentabellen
    if not os.path.isdir(src):
        print(f"FOUT: map bestaat niet: {src}")
        return 2
    files = sorted(glob.glob(os.path.join(src, "objecten-*.csv")))
    if not files:
        files = sorted(glob.glob(os.path.join(src, "*.csv")))
    if not files:
        print(f"FOUT: geen objectentabellen-CSV's gevonden in {src}")
        return 2

    version = version_from_filename(files[0])
    hoofdgroepen = []
    for path in files:
        with open(path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        if not rows or not all(c in rows[0] for c in LW_COLS):
            continue
        tree = build_tree(rows)
        body: list = []
        for name in sorted(tree.children, key=str.lower):
            _render_node(tree.children[name], body)
        hoofdgroepen.append({
            "code": hoofdgroep_from_filename(path),
            "objects": sum(1 for r in rows
                           if any((r.get(c) or "").strip() for c in SUBCOLS)),
            "shown": _count_shown(body),
            "body": body,
        })

    hoofdgroepen.sort(key=lambda h: h["code"])
    # Bestandsnaam bevat altijd de versie (bv. lijndiktes-overzicht-5-2.html).
    if args.output:
        out = os.path.abspath(args.output)
    else:
        vdash = version.replace(".", "-") or "onbekend"
        out = os.path.abspath(os.path.join(
            args.output_dir, f"lijndiktes-overzicht-{vdash}.html"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(build_html(hoofdgroepen, version))

    tot = sum(h["objects"] for h in hoofdgroepen)
    shown = sum(h["shown"] for h in hoofdgroepen)
    print(f"OK: {len(hoofdgroepen)} hoofdgroepen, {tot} objecten, "
          f"{shown} getoond na inklappen.")
    print(f"HTML: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
