#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdf_to_html.py — zet een PDF om naar een zelfstandig HTML-bestand.

Geen ReSpec: gewoon nette, leesbare HTML (koppen, alinea's, lijsten, tabellen en
afbeeldingen) met een klein CSS-blok, in één .html-bestand.

Modi:
  flow    (standaard) — SEMANTISCHE HTML. Koppen uit de lettergrootte, alinea's per
          tekstblok, lijstdetectie (-, •, 1.), tabellen, afbeeldingen in leesvolgorde.
          Het beste voor doorlopende documenten.
  layout  — behoudt de VISUELE PLAATSING van de pagina (absolute posities).
  embed   — toont de ORIGINELE PDF via de browser-PDF-viewer (selecteerbaar/zoombaar).
  render  — elke pagina als afbeelding (ziet er exact zo uit, niet selecteerbaar).
  snippet — een <figure>-blok dat de PDF EMBEDDED toont met een relatief media-pad, om in
          een ReSpec-/Markdown-doc te plakken; zet de PDF tevens in de media-map.

Afbeeldingen: standaard inline als data-URI (één zelfstandig bestand). Met --media-dir
worden ze als losse bestanden naast de HTML gezet.

Gebruik:
  python -I pdf_to_html.py --pdf "<bestand.pdf>" [--out "<uitvoer.html>"]
      [--mode flow|layout|embed|render] [--title "..."] [--media-dir media]
  python -I pdf_to_html.py --pdf "<bestand.pdf>" --mode snippet --file "<doc.md>"
      [--caption "..."] [--width 100%] [--height 600px]

De PDF is niet-vertrouwde invoer: geef het pad als ARGUMENT mee en draai met -I.
"""
from __future__ import annotations

import argparse
import base64
import html
import os
import re
import shutil
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

try:
    import pymupdf  # PyMuPDF >= 1.24
except ImportError:
    try:
        import fitz as pymupdf  # oudere naam
    except ImportError:
        sys.exit("FOUT: PyMuPDF ontbreekt. Installeer met:  pip install pymupdf")


_CSS = """
:root{--ink:#1d1d1b;--muted:#6f6f6f;--line:#dcdcdc;--bg:#ffffff;--accent:#009ddb;}
*{box-sizing:border-box;}
body{font-family:Calibri,"Segoe UI",Arial,sans-serif;color:var(--ink);background:#f4f5f6;
     margin:0;line-height:1.5;}
.page{max-width:820px;margin:28px auto;background:var(--bg);padding:48px 56px;
      border:1px solid var(--line);border-radius:6px;}
h1,h2,h3,h4,h5,h6{line-height:1.25;margin:1.4em 0 .5em;}
h1{font-size:1.9rem;border-bottom:3px solid var(--accent);padding-bottom:.2em;}
h2{font-size:1.5rem;} h3{font-size:1.25rem;} h4{font-size:1.1rem;}
p{margin:.6em 0;} ul,ol{margin:.6em 0 .6em 1.4em;}
img{max-width:100%;height:auto;display:block;margin:1em 0;}
table{border-collapse:collapse;margin:1em 0;width:100%;font-size:.95rem;}
th,td{border:1px solid var(--line);padding:5px 8px;text-align:left;vertical-align:top;}
tr:first-child td{background:#eaf1fa;font-weight:600;}
.pdf-page{position:relative;margin:0 auto 24px;background:#fff;border:1px solid var(--line);
          box-shadow:0 1px 4px rgba(0,0,0,.08);overflow:hidden;}
.pdf-page p{position:absolute;margin:0;white-space:pre;}
.src{color:var(--muted);font-size:.8rem;margin-top:2em;border-top:1px solid var(--line);
     padding-top:1em;}
.page.wide{max-width:none;margin:0;padding:0;border:0;border-radius:0;background:var(--bg);}
.pdf-embed{width:100%;height:100vh;border:0;display:block;}
.pdf-render img{max-width:100%;height:auto;display:block;margin:0 auto 16px;
     box-shadow:0 1px 6px rgba(0,0,0,.12);}
"""


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def esc(t: str) -> str:
    return html.escape(t or "", quote=False)


_BULLET_RE = re.compile(r"^\s*[•‣▪●⁃\-\*]\s+(.*)$")
_NUM_RE = re.compile(r"^\s*(\d+)[.)]\s+(.*)$")


def _img_src(data: bytes, ext: str, media_dir, out_dir, counter: list) -> str:
    """Data-URI (inline) of een los bestand in media_dir -> src-waarde."""
    ext = (ext or "png").lstrip(".").lower()
    mime = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "gif": "gif",
            "bmp": "bmp", "tif": "tiff", "tiff": "tiff", "webp": "webp"}.get(ext, "png")
    if media_dir:
        os.makedirs(os.path.join(out_dir, media_dir), exist_ok=True)
        counter[0] += 1
        name = f"img{counter[0]}.{ext}"
        with open(os.path.join(out_dir, media_dir, name), "wb") as f:
            f.write(data)
        return f"{media_dir}/{name}"
    b64 = base64.b64encode(data).decode("ascii")
    return f"data:image/{mime};base64,{b64}"


# --------------------------------------------------------------------------- #
# FLOW-modus: semantische HTML
# --------------------------------------------------------------------------- #
def _body_size(doc) -> float:
    """De meest voorkomende lettergrootte (naar tekenaantal) = 'gewone tekst'."""
    from collections import Counter
    c = Counter()
    for page in doc:
        for b in page.get_text("dict").get("blocks", []):
            if b.get("type") != 0:
                continue
            for line in b["lines"]:
                for s in line["spans"]:
                    c[round(s["size"], 1)] += len(s["text"].strip())
    return c.most_common(1)[0][0] if c else 11.0


def _heading_tag(size: float, body: float, heads: list) -> str | None:
    """Kop-niveau op basis van hoe veel groter dan de gewone tekst.
    heads = oplopend gesorteerde unieke 'kopgroottes'; grootste = h1."""
    if size <= body * 1.12:
        return None
    # rang binnen de kopgroottes (grootste -> h1)
    order = sorted(set(heads), reverse=True)
    try:
        idx = order.index(round(size, 1))
    except ValueError:
        idx = 0
    return "h" + str(min(idx + 1, 6))


def _line_text(line) -> tuple[str, float, bool]:
    """(tekst, max-grootte, vet?) van een regel."""
    txt = "".join(s["text"] for s in line["spans"])
    size = max((s["size"] for s in line["spans"]), default=0.0)
    bold = any(("bold" in (s["font"] or "").lower()) or (s["flags"] & 16)
               for s in line["spans"])
    return txt, size, bold


def convert_flow(doc, out_dir, media_dir, images=True) -> tuple[str, int, int]:
    """Bouw semantische HTML uit de PDF. Retourneert (body_html, n_tabellen, n_afb)."""
    body = _body_size(doc)
    # kopgroottes verzamelen (groottes duidelijk groter dan body)
    headsizes = set()
    for page in doc:
        for b in page.get_text("dict").get("blocks", []):
            if b.get("type") != 0:
                continue
            for line in b["lines"]:
                _t, sz, _bd = _line_text(line)
                if _t.strip() and sz > body * 1.12:
                    headsizes.add(round(sz, 1))

    out: list[str] = []
    counter = [0]
    n_tab = n_img = 0

    for page in doc:
        # tabellen eerst, zodat we hun tekstblokken kunnen overslaan
        table_bboxes = []
        try:
            tabs = page.find_tables()
            for t in tabs.tables:
                table_bboxes.append(pymupdf.Rect(t.bbox))
        except Exception:
            tabs = None

        d = page.get_text("dict", sort=True)
        # tabellen renderen op volgorde van hun y-positie, vermengd met blokken
        rendered_tabs = set()

        def flush_tables_before(y):
            nonlocal n_tab
            if not tabs:
                return
            for i, t in enumerate(tabs.tables):
                if i in rendered_tabs:
                    continue
                if t.bbox[1] <= y + 1:
                    out.append(_table_html(t))
                    rendered_tabs.add(i)
                    n_tab += 1

        for b in d.get("blocks", []):
            by = b["bbox"][1]
            flush_tables_before(by)
            if b.get("type") == 1:  # afbeelding
                if images and b.get("image"):
                    src = _img_src(b["image"], b.get("ext", "png"),
                                   media_dir, out_dir, counter)
                    out.append(f'<img src="{esc(src)}" alt="">')
                    n_img += 1
                continue
            # tekstblok dat in een tabel valt -> overslaan (tabel dekt het al)
            bb = pymupdf.Rect(b["bbox"])
            if any(bb.intersects(tb) and bb & tb and (bb & tb).get_area() >
                   bb.get_area() * 0.5 for tb in table_bboxes):
                continue
            out.extend(_text_block_html(b, body, sorted(headsizes)))
        # resterende tabellen op deze pagina
        if tabs:
            for i, t in enumerate(tabs.tables):
                if i not in rendered_tabs:
                    out.append(_table_html(t))
                    n_tab += 1

    return "\n".join(x for x in out if x), n_tab, n_img


def _text_block_html(block, body, headsizes) -> list[str]:
    """Een tekstblok -> alinea('s)/kop/lijst. Regels in een blok vormen samen 1 alinea,
    tenzij het lijstitems of koppen zijn."""
    lines = [_line_text(l) for l in block["lines"]]
    lines = [(t.rstrip(), sz, bd) for (t, sz, bd) in lines if t.strip()]
    if not lines:
        return []

    out: list[str] = []
    para: list[str] = []

    def flush_para():
        if para:
            out.append("<p>" + esc(" ".join(para)).strip() + "</p>")
            para.clear()

    for text, size, _bold in lines:
        tag = _heading_tag(size, body, headsizes)
        if tag:
            flush_para()
            out.append(f"<{tag}>{esc(text.strip())}</{tag}>")
            continue
        mb = _BULLET_RE.match(text)
        mn = _NUM_RE.match(text)
        if mb:
            flush_para()
            if not out or not out[-1].startswith("<ul>"):
                out.append("<ul>")
            out.append("<li>" + esc(mb.group(1).strip()) + "</li>")
            continue
        if mn:
            flush_para()
            if not out or not out[-1].startswith("<ol>"):
                out.append("<ol>")
            out.append("<li>" + esc(mn.group(2).strip()) + "</li>")
            continue
        # gewone regel -> onderdeel van een alinea; eerst open lijsten sluiten
        if out and out[-1] in ("<ul>", "<ol>"):
            pass
        para.append(text.strip())
    flush_para()

    # losse <ul>/<ol>-markers netjes afsluiten
    fixed: list[str] = []
    stack: list[str] = []
    for item in out:
        if item in ("<ul>", "<ol>"):
            stack.append(item[1:-1])
            fixed.append(item)
        else:
            if stack and not item.startswith("<li>"):
                fixed.append(f"</{stack.pop()}>")
            fixed.append(item)
    while stack:
        fixed.append(f"</{stack.pop()}>")
    return fixed


def _table_html(table) -> str:
    try:
        data = table.extract()
    except Exception:
        return ""
    if not data:
        return ""
    rows = []
    for r in data:
        cells = "".join(f"<td>{esc((c or '').strip())}</td>" for c in r)
        rows.append(f"<tr>{cells}</tr>")
    return "<table>" + "".join(rows) + "</table>"


# --------------------------------------------------------------------------- #
# LAYOUT-modus: visuele plaatsing behouden
# --------------------------------------------------------------------------- #
def convert_layout(doc, out_dir, media_dir, images=True) -> tuple[str, int]:
    """Behoud de visuele plaatsing: elke pagina een vaste-maat vlak met absoluut
    geplaatste tekst en afbeeldingen."""
    out: list[str] = []
    counter = [0]
    n_img = 0
    for page in doc:
        w, h = page.rect.width, page.rect.height
        out.append(f'<div class="pdf-page" style="width:{w:.0f}px;height:{h:.0f}px;">')
        d = page.get_text("dict")
        for b in d.get("blocks", []):
            if b.get("type") == 1:
                if images and b.get("image"):
                    x0, y0, x1, y1 = b["bbox"]
                    src = _img_src(b["image"], b.get("ext", "png"),
                                   media_dir, out_dir, counter)
                    out.append(
                        f'<img src="{esc(src)}" alt="" style="position:absolute;'
                        f'left:{x0:.0f}px;top:{y0:.0f}px;width:{x1 - x0:.0f}px;'
                        f'height:{y1 - y0:.0f}px;margin:0;">')
                    n_img += 1
                continue
            for line in b["lines"]:
                txt = "".join(s["text"] for s in line["spans"])
                if not txt.strip():
                    continue
                x0, y0 = line["bbox"][0], line["bbox"][1]
                sz = max((s["size"] for s in line["spans"]), default=11)
                out.append(
                    f'<p style="left:{x0:.0f}px;top:{y0:.0f}px;'
                    f'font-size:{sz:.0f}px;">{esc(txt)}</p>')
        out.append("</div>")
    return "\n".join(out), n_img


# --------------------------------------------------------------------------- #
# EMBED-modus: de originele PDF in de pagina (browser-PDF-viewer)
# --------------------------------------------------------------------------- #
def convert_embed(doc, pdf_path, out_dir, media_dir) -> str:
    """Toon de ORIGINELE PDF in de pagina via <object>/<embed> (de ingebouwde
    PDF-viewer van de browser). Tekst blijft selecteerbaar en zoombaar."""
    with open(pdf_path, "rb") as f:
        data = f.read()
    if media_dir:
        os.makedirs(os.path.join(out_dir, media_dir), exist_ok=True)
        name = os.path.basename(pdf_path)
        with open(os.path.join(out_dir, media_dir, name), "wb") as f:
            f.write(data)
        src = f"{media_dir}/{name}"
        # losse PDF: <object> met nette <iframe>/link-fallback (src is kort)
        return (f'<object class="pdf-embed" data="{esc(src)}" '
                f'type="application/pdf">'
                f'<iframe class="pdf-embed" src="{esc(src)}"></iframe>'
                f'<p style="padding:1em">Je browser kan de PDF niet inline tonen. '
                f'<a href="{esc(src)}">Open de PDF</a>.</p>'
                f'</object>')
    # inline: één data-URI (niet dubbel insluiten → kleiner bestand)
    src = "data:application/pdf;base64," + base64.b64encode(data).decode("ascii")
    return f'<embed class="pdf-embed" src="{esc(src)}" type="application/pdf">'


# --------------------------------------------------------------------------- #
# RENDER-modus: elke pagina als afbeelding (ziet er altijd identiek uit)
# --------------------------------------------------------------------------- #
def convert_render(doc, out_dir, media_dir, dpi=150) -> tuple[str, int]:
    """Raster elke pagina naar een afbeelding en toon die; de weergave is exact gelijk
    aan de PDF (tekst is niet selecteerbaar)."""
    out = ['<div class="pdf-render">']
    counter = [0]
    for page in doc:
        pix = page.get_pixmap(dpi=dpi)
        src = _img_src(pix.tobytes("png"), "png", media_dir, out_dir, counter)
        out.append(f'<img src="{esc(src)}" alt="pagina {page.number + 1}">')
    out.append("</div>")
    return "\n".join(out), doc.page_count


# --------------------------------------------------------------------------- #
# SNIPPET-modus: een <figure> om in een ReSpec-/Markdown-doc te plakken
# --------------------------------------------------------------------------- #
def _find_media(md_file, media_override):
    """(media-map, src-prefix) t.o.v. het md-bestand. media_override heeft voorrang;
    anders vanaf de map van het md-bestand omhoog zoeken naar een map 'media'."""
    if md_file:
        start = os.path.dirname(os.path.abspath(md_file))
    else:
        start = os.path.abspath(".")
    if media_override:
        media = os.path.abspath(media_override)
    else:
        media = None
        d = start
        while True:
            cand = os.path.join(d, "media")
            if os.path.isdir(cand):
                media = cand
                break
            parent = os.path.dirname(d)
            if parent == d:
                break
            d = parent
        if media is None:
            media = os.path.join(start, "media")  # maak 'media' naast het md-bestand
    prefix = os.path.relpath(media, start).replace(os.sep, "/")
    return media, prefix


def make_snippet(pdf_path, md_file, media_override, caption, width, height,
                 copy=True) -> tuple[str, str]:
    """Zet de PDF in de media-map (tenzij copy=False) en bouw een <figure>-blok dat de
    PDF embedded toont met een relatief media-pad. Retourneert (snippet, media-pad)."""
    media, prefix = _find_media(md_file, media_override)
    name = os.path.basename(pdf_path)
    if copy:
        os.makedirs(media, exist_ok=True)
        dst = os.path.join(media, name)
        if os.path.abspath(dst) != os.path.abspath(pdf_path):
            shutil.copyfile(pdf_path, dst)
    src = f"{prefix}/{name}"
    # Zichtbare link die de PDF in een EIGEN BROWSERTABBLAD opent (target="_blank").
    newtab = (f'<a href="{esc(src)}" target="_blank" rel="noopener">'
              f'open in nieuw tabblad</a>')
    if caption:
        cap = f"\n<figcaption>{esc(caption)} — {newtab}</figcaption>"
    else:
        cap = (f'\n<figcaption><a href="{esc(src)}" target="_blank" '
               f'rel="noopener">Open in nieuw tabblad</a></figcaption>')
    snippet = (
        f'<figure>\n'
        f'<object data="{esc(src)}" type="application/pdf" '
        f'width="{esc(width)}" height="{esc(height)}">\n'
        f'<iframe src="{esc(src)}" width="{esc(width)}" height="{esc(height)}" '
        f'style="border:0"></iframe>\n'
        f'<p><a href="{esc(src)}" target="_blank" rel="noopener">'
        f'Open de PDF: {esc(name)}</a></p>\n'
        f'</object>{cap}\n'
        f'</figure>')
    return snippet, os.path.join(media, name)


# --------------------------------------------------------------------------- #
def _skeleton(title: str, body: str, src_name: str, wide: bool = False,
              footer: bool = True) -> str:
    foot = (f'<p class="src">Automatisch omgezet uit PDF: {esc(src_name)}</p>'
            if footer else "")
    cls = "page wide" if wide else "page"
    return f"""<!DOCTYPE html>
<html lang="nl"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title)}</title>
<style>{_CSS}</style></head>
<body>
<div class="{cls}">
{body}
{foot}
</div>
</body></html>"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdf", required=True, help="Pad naar het PDF-bestand.")
    ap.add_argument("--out", default=None,
                    help="Uitvoer-HTML (standaard: naast de PDF, zelfde naam .html).")
    ap.add_argument("--mode",
                    choices=["flow", "layout", "embed", "render", "snippet"],
                    default="flow",
                    help="flow = semantische HTML (standaard); layout = tekst op "
                         "absolute posities; embed = de ORIGINELE PDF tonen via de "
                         "browser-PDF-viewer (selecteerbaar); render = elke pagina als "
                         "afbeelding; snippet = een <figure>-blok met de embedded PDF "
                         "(media-pad) om in een ReSpec-/Markdown-doc te plakken.")
    ap.add_argument("--dpi", type=int, default=150,
                    help="Resolutie voor --mode render (standaard 150).")
    ap.add_argument("--title", default=None,
                    help="Documenttitel (standaard: PDF-metadata of de bestandsnaam).")
    ap.add_argument("--media-dir", default=None,
                    help="Map (naast de HTML) voor losse afbeeldingen/PDF. Standaard: "
                         "inline als data-URI (één zelfstandig bestand). Bij --mode "
                         "snippet: de media-map (overschrijft het automatisch zoeken).")
    ap.add_argument("--no-images", action="store_true",
                    help="Afbeeldingen NIET opnemen (flow/layout).")
    # --- alleen voor --mode snippet ---
    ap.add_argument("--file", default=None,
                    help="snippet: het .md-doc waarin je de PDF toont; bepaalt de "
                         "media-map (omhoog zoeken) en het relatieve pad.")
    ap.add_argument("--caption", default=None, help="snippet: onderschrift (figcaption).")
    ap.add_argument("--width", default="100%", help="snippet: breedte (standaard 100%%).")
    ap.add_argument("--height", default="600px",
                    help="snippet: hoogte van het PDF-kader (standaard 600px).")
    ap.add_argument("--no-copy", action="store_true",
                    help="snippet: de PDF NIET naar de media-map kopiëren (staat er al).")
    args = ap.parse_args()

    if not os.path.isfile(args.pdf):
        print(f"FOUT: PDF niet gevonden: {args.pdf}", file=sys.stderr)
        return 2

    # snippet-modus: geen hele pagina, maar een <figure>-blok om in een doc te plakken.
    if args.mode == "snippet":
        snippet, media_path = make_snippet(
            args.pdf, args.file, args.media_dir, args.caption,
            args.width, args.height, copy=not args.no_copy)
        if args.out:
            with open(os.path.abspath(args.out), "w", encoding="utf-8") as f:
                f.write(snippet + "\n")
        verb = "staat al in" if args.no_copy else "gezet in"
        print(f"PDF {verb}: {media_path}", file=sys.stderr)
        print("Plak dit <figure>-blok in je ReSpec-/Markdown-doc:\n", file=sys.stderr)
        print(snippet)   # naar stdout, zodat je het kunt doorsluizen/kopiëren
        return 0

    out = args.out or os.path.splitext(args.pdf)[0] + ".html"
    out = os.path.abspath(out)
    out_dir = os.path.dirname(out) or "."
    os.makedirs(out_dir, exist_ok=True)

    doc = pymupdf.open(args.pdf)
    meta_title = (doc.metadata or {}).get("title") or ""
    title = args.title or meta_title or os.path.splitext(os.path.basename(args.pdf))[0]

    extra = ""
    n_img = 0
    wide = False
    if args.mode == "flow":
        body, n_tab, n_img = convert_flow(
            doc, out_dir, args.media_dir, images=not args.no_images)
        extra = f", {n_tab} tabel(len)" if n_tab else ""
    elif args.mode == "layout":
        body, n_img = convert_layout(
            doc, out_dir, args.media_dir, images=not args.no_images)
    elif args.mode == "embed":
        body = convert_embed(doc, args.pdf, out_dir, args.media_dir)
        wide = True
    else:  # render
        body, _n = convert_render(doc, out_dir, args.media_dir, dpi=args.dpi)
        n_img = doc.page_count
        wide = True
        extra = f", {args.dpi} dpi"

    with open(out, "w", encoding="utf-8") as f:
        f.write(_skeleton(title, body, os.path.basename(args.pdf),
                          wide=wide, footer=not wide))

    where = (f" (los in {args.media_dir}/)" if args.media_dir
             else " (inline)")
    print(f"OK [{args.mode}]: {doc.page_count} pagina('s), {n_img} afbeelding(en)"
          f"{extra} -> {out}{where}", file=sys.stderr)
    doc.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
