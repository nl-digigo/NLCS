#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reviewdoc_overview — overzicht van alle reviewversies (consultatieversies) in docs.

Scant de docs-map naar `reviewversies/`-mappen en maakt één digiGO-pagina
(net als het documentenoverzicht, maar dan de reviewdocumenten): per reviewversie
de documenttitel, de ReSpec-status (meestal CR = in consultatie), de **reviewDateEnd**
en een link naar de gepubliceerde github.io-pagina. Gegroepeerd in **Lopende** en
**Afgelopen** consultaties.

Hergebruikt de huisstijl + status-badges van het documentenoverzicht
(ot_html / docs_overview uit de objectentabellen_changelog-tool).

CLI:
    reviewdoc_overview.py [--docs <docs-map>] [--out <uitvoer.html>]
                          [--base-url <github.io-basis>]
"""
import argparse
import datetime
import os
import re
import sys

# Zustermodules (ot_html, docs_overview, ot_assets) staan in de
# objectentabellen_changelog-tool; bij de .py-fallback het pad toevoegen.
_SIB = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "..", "objectentabellen_changelog")
if os.path.isdir(_SIB):
    sys.path.insert(0, _SIB)

import ot_html  # noqa: E402
from docs_overview import (  # noqa: E402
    STATUS_MAP, _badge_html, extract_title, detect_version,
)

REVIEW_DIRNAME = "reviewversies"
DEFAULT_DOCS = r"C:\Users\100289\OneDrive - CROW\Documents\GitHub\NLCSdev\docs"
DEFAULT_BASE_URL = "https://nl-digigo.github.io/NLCS/"

_RDE_RE = re.compile(r'reviewDateEnd["\']?\s*[:=]\s*["\']([0-9]{4}-[0-9]{2}-[0-9]{2})')
_STAT_RE = re.compile(r'specStatus["\']?\s*[:=]\s*["\']([A-Za-z]+)')
_DATE_IN_NAME = re.compile(r'(\d{8})')
_DOC_EXTS = (".html", ".htm")


def _read_head(path: str, n: int = 65536) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read(n)
    except OSError:
        return ""


def _parse_stamp(s: str) -> str:
    """'20261203' -> '2026-12-03' (anders '')."""
    if len(s) == 8 and s.isdigit():
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
    return ""


def scan(root: str, out_dir: str, base_url: str) -> list:
    root = os.path.abspath(root)
    out_dir = os.path.abspath(out_dir)
    items = []
    for dirpath, _dirs, files in os.walk(root):
        if os.path.basename(dirpath).lower() != REVIEW_DIRNAME:
            continue
        docdir = os.path.dirname(dirpath)
        doc_title = extract_title(os.path.join(docdir, "index.html")) \
            or os.path.basename(docdir)
        for fn in files:
            if not fn.lower().endswith(_DOC_EXTS):
                continue
            full = os.path.join(dirpath, fn)
            head = _read_head(full)
            title = extract_title(full) or os.path.splitext(fn)[0]
            m = _RDE_RE.search(head)
            review_end = m.group(1) if m else ""
            ms = _STAT_RE.search(head)
            code = (ms.group(1).upper() if ms else "CR")
            dm = _DATE_IN_NAME.search(fn)
            made = _parse_stamp(dm.group(1)) if dm else ""
            rel = os.path.relpath(full, root).replace("\\", "/")
            if base_url:
                href = base_url.rstrip("/") + "/" + rel
            else:
                href = os.path.relpath(full, out_dir).replace("\\", "/")
            label, color = STATUS_MAP.get(code, ("", ""))
            items.append({
                "title": title,
                "doc_title": doc_title,
                "filename": fn,
                "rel": rel,
                "href": href,
                "review_end": review_end,
                "made": made,
                "version": detect_version(rel),
                "status": code,
                "status_label": label,
                "status_color": color,
            })
    return items


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------
_STYLE = """
    .wrap { max-width: 1100px; }
    .doc-intro { color: var(--dg-grey2); margin: 0 0 20px; font-size: .95rem; }

    section.verblok { background:#fff; border:1px solid var(--dg-grey);
        border-left:6px solid var(--dg-yellow); border-radius:4px;
        padding:14px 18px; margin:0 0 18px; }
    section.verblok.afgelopen { border-left-color:var(--dg-grey2); }
    section.verblok > h2 { margin:0 0 10px; color:var(--dg-ink); font-weight:600;
        font-size:1.2rem; }
    section.verblok > h2 .count { color:var(--dg-grey2); font-weight:400;
        font-size:.8rem; margin-left:8px; }

    ul.doclist { list-style:none; margin:0; padding:0;
        display:grid; grid-template-columns:repeat(auto-fill,minmax(320px,1fr));
        gap:10px; }
    ul.doclist li { background:#f7f8f9; border:1px solid #e6e8ea; border-radius:4px;
        padding:9px 11px; }
    ul.doclist li a { color:#0067a3; text-decoration:none; font-weight:600;
        display:block; margin-top:2px; }
    ul.doclist li a:hover { text-decoration:underline; }
    ul.doclist li .meta { display:block; margin-top:4px; font-size:.82rem;
        color:var(--dg-ink); }
    ul.doclist li .meta .end { font-weight:600; }
    ul.doclist li .meta .left { color:var(--dg-grey2); }
    ul.doclist li .meta .over { color:var(--dg-red); font-weight:600; }
    ul.doclist li .fn { display:block; color:var(--dg-grey2);
        font-family:Consolas,"Courier New",monospace; font-size:.76rem;
        margin-top:3px; word-break:break-all; }

    .status-badge { display:inline-block; font-size:.68rem; font-weight:700;
        padding:1px 8px; border-radius:10px; text-transform:uppercase;
        letter-spacing:.3px; }
"""


def _meta_line(d: dict, today: datetime.date) -> str:
    rde = d["review_end"]
    if not rde:
        return '<span class="meta"><span class="left">reviewperiode onbekend</span></span>'
    try:
        end = datetime.date.fromisoformat(rde)
    except ValueError:
        return f'<span class="meta"><span class="end">t/m {ot_html._esc(rde)}</span></span>'
    days = (end - today).days
    if days > 0:
        tail = f'<span class="left">nog {days} dag{"" if days == 1 else "en"}</span>'
    elif days == 0:
        tail = '<span class="over">loopt vandaag af</span>'
    else:
        tail = f'<span class="over">afgelopen ({-days} dag{"" if -days == 1 else "en"} geleden)</span>'
    return (f'<span class="meta"><span class="end">reviewperiode t/m {ot_html._esc(rde)}</span> '
            f'&middot; {tail}</span>')


def _render_block(heading: str, docs: list, today: datetime.date, out: list,
                  afgelopen: bool = False) -> None:
    if not docs:
        return
    cls = "verblok afgelopen" if afgelopen else "verblok"
    n = len(docs)
    out.append(f'<section class="{cls}">')
    out.append(f'  <h2>{ot_html._esc(heading)}'
               f'<span class="count">{n} reviewversie{"" if n == 1 else "s"}</span></h2>')
    out.append('  <ul class="doclist">')
    for d in docs:
        badge = _badge_html(d)
        out.append(
            f'    <li>{badge}'
            f'<a href="{ot_html._esc(d["href"])}">{ot_html._esc(d["title"])}</a>'
            f'{_meta_line(d, today)}'
            f'<span class="fn">{ot_html._esc(d["rel"])}</span></li>')
    out.append('  </ul>')
    out.append('</section>')


def _sort_end(d: dict):
    return d["review_end"] or "0000-00-00"


def build_html(items: list, source: str,
               title: str = "Reviewversie-overzicht NLCS") -> str:
    today = datetime.date.today()
    lopend, afgelopen = [], []
    for d in items:
        rde = d["review_end"]
        try:
            open_ = bool(rde) and datetime.date.fromisoformat(rde) >= today
        except ValueError:
            open_ = False
        (lopend if open_ else afgelopen).append(d)
    lopend.sort(key=_sort_end)                 # eerst wat het snelst afloopt
    afgelopen.sort(key=_sort_end, reverse=True)  # recent afgelopen bovenaan

    head = ot_html._shell_head(title, extra_style=_STYLE, cdn=False)
    total = len(items)
    parts = [head, '<div class="wrap">',
             f'<p class="doc-intro">Gegenereerd op {today.isoformat()} &middot; '
             f'{total} reviewversie{"" if total == 1 else "s"} in '
             f'<strong>{ot_html._esc(source)}</strong> (mappen '
             f'<code>reviewversies/</code>). De badge toont de ReSpec-status, de regel '
             f'eronder de reviewperiode (reviewDateEnd).</p>']
    _render_block("Lopende consultaties", lopend, today, parts)
    _render_block("Afgelopen consultaties", afgelopen, today, parts, afgelopen=True)
    if not items:
        parts.append('<p class="doc-intro">Geen reviewversies gevonden.</p>')
    parts.append('</div>')
    parts.append(ot_html._FOOTER)
    return "\n".join(parts)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

    ap = argparse.ArgumentParser(
        description="Overzicht van alle reviewversies (reviewDateEnd) in docs, "
                    "in de huisstijl van het documentenoverzicht.")
    ap.add_argument("--docs", default=DEFAULT_DOCS, help="De docs-map om te scannen.")
    ap.add_argument("--out", default=None,
                    help="Uitvoer-HTML (standaard <docs>/reviewdocumentenoverzicht.html).")
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL,
                    help="github.io-basis-URL voor de links (leeg = lokale paden).")
    args = ap.parse_args()

    docs = os.path.abspath(args.docs)
    if not os.path.isdir(docs):
        print(f"FOUT: docs-map niet gevonden: {docs}", file=sys.stderr)
        return 2
    out = os.path.abspath(args.out) if args.out \
        else os.path.join(docs, "reviewdocumentenoverzicht.html")
    out_dir = os.path.dirname(out) or "."

    items = scan(docs, out_dir, args.base_url)
    os.makedirs(out_dir, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(build_html(items, os.path.basename(docs)))

    lopend = sum(1 for d in items
                 if d["review_end"] and d["review_end"] >= datetime.date.today().isoformat())
    print(f"OK: {len(items)} reviewversie(s) gevonden "
          f"({lopend} lopend, {len(items) - lopend} afgelopen/onbekend).")
    for d in items:
        print(f"  [{d['status'] or '?'}] t/m {d['review_end'] or '?'}  {d['rel']}")
    print(f"HTML: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
