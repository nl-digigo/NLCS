#!/usr/bin/env python3
"""
respec_from_word.py - Maak een nieuw ReSpec-document op basis van een Word-document.

Elk HOOFDSTUK (kop-niveau 1: "Kop 1"/"Heading 1") wordt een apart Markdown-bestand
in de doelmap; sub-koppen, vet/cursief, hyperlinks, lijsten, tabellen en afbeeldingen
worden naar Markdown omgezet. Een inleidende samenvatting/abstract wordt
`0-samenvatting.md`. Daarna wordt de bestaande respec_new-tool aangeroepen, die de
ReSpec-shell (index.html, config.js, begrippen.md, localBiblio, [=term=]-linking)
rond die hoofdstukken bouwt met de door jou opgegeven titel, auteur(s) en redacteur(s).

Gebruik:
  python respec_from_word.py --docx "<bestand.docx>" --path "<doctype-map>" \
      --version 6-0 --title "..." --author "Naam;Bedrijf" --editor "Naam;Bedrijf"
  (of --living / --advies i.p.v. --version)
"""
from __future__ import annotations

import argparse
import os
import re
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# respec_new (zusttool) importeren: naast dit script (exe-bundel) of ../respec_nieuw.
_HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (_HERE, os.path.join(_HERE, "..", "respec_nieuw")):
    _d = os.path.abspath(_d)
    if os.path.isfile(os.path.join(_d, "respec_new.py")):
        sys.path.insert(0, _d)
        break

try:
    from docx import Document
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    from docx.text.run import Run
except ImportError:
    sys.exit("FOUT: python-docx ontbreekt. Installeer met:  pip install python-docx")

ABSTRACT_FILENAME = "0-samenvatting.md"
# Kopstijlen: de standaard "Heading 1"/"Kop 1", maar ook sjabloonstijlen met een
# prefix die op het kernwoord heading/kop/hoofd eindigen (bv. "ITA-Hoofd 1").
_HEADING_RE = re.compile(r"^(?:.*?[-_])?(?:heading|kop|hoofd)\s*(\d+)$", re.I)
_ABSTRACT_RE = re.compile(r"(samenvatting|abstract)", re.I)


def set_custom_heading_style(base: str):
    """Laat een eigen kopstijl-basisnaam (bv. 'ITA-Hoofd') ook als kop-niveau gelden.
    De bijbehorende stijlen heten dan '<base> 1', '<base> 2', ... (spatie/streep/
    underscore vóór het cijfer mag)."""
    global _HEADING_RE
    base = (base or "").strip()
    if not base:
        return
    esc = re.escape(base)
    _HEADING_RE = re.compile(
        rf"^(?:{esc}|(?:.*?[-_])?(?:heading|kop|hoofd))[-_ ]*(\d+)$", re.I)


# --------------------------------------------------------------------------- #
# Word -> Markdown
# --------------------------------------------------------------------------- #
def _heading_level(style_name: str):
    m = _HEADING_RE.match((style_name or "").strip())
    return int(m.group(1)) if m else None


def _wrap(text: str, marker: str) -> str:
    """Wrap de niet-witruimte van text in marker (behoudt voor/na-spaties)."""
    stripped = text.strip()
    if not stripped:
        return text
    lead = text[:len(text) - len(text.lstrip())]
    trail = text[len(text.rstrip()):]
    return f"{lead}{marker}{stripped}{marker}{trail}"


def _iter_blocks(doc):
    """Paragrafen én tabellen in documentvolgorde."""
    for child in doc.element.body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, doc)
        elif child.tag == qn("w:tbl"):
            yield Table(child, doc)


def _make_image_saver(doc, media_dir: str, rel_prefix: str,
                      name_prefix: str, enable: bool):
    """Schrijf ingesloten afbeeldingen weg naar media_dir met een document-gerelateerde
    naam (<name_prefix>-<n>.<ext>) en lever een relatieve src op (rel_prefix + naam),
    zodat alle documenten uit dezelfde gedeelde media-map kunnen putten."""
    seen: dict = {}
    prefix = (name_prefix or "afbeelding").strip("-") or "afbeelding"
    rel = rel_prefix if rel_prefix.endswith("/") else rel_prefix + "/"

    def save(rid: str):
        if not enable or not rid:
            return None
        if rid in seen:
            return seen[rid]
        part = doc.part.related_parts.get(rid)
        if part is None:
            return None
        ext = os.path.splitext(part.partname)[1] or ".png"
        os.makedirs(media_dir, exist_ok=True)
        name = f"{prefix}-{len(seen) + 1}{ext}"
        with open(os.path.join(media_dir, name), "wb") as f:
            f.write(part.blob)
        ref = f"{rel}{name}"
        seen[rid] = ref
        return ref

    save.seen = seen
    return save


def _find_shared_media(out_dir: str) -> str:
    """Zoek de gedeelde media-map waar alle documenten uit putten: de eerste ouder met
    een bestaande 'media'-submap, of <docs>/media als er een 'docs'-ouder is. Valt terug
    op <out_dir>/media als er niets gevonden wordt."""
    cur = os.path.abspath(out_dir)
    while True:
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        if os.path.isdir(os.path.join(parent, "media")):
            return os.path.join(parent, "media")
        if os.path.basename(parent).lower() == "docs":
            return os.path.join(parent, "media")
        cur = parent
    return os.path.join(out_dir, "media")


def _run_md(run: "Run", img) -> str:
    out = ""
    for blip in run._r.findall(".//" + qn("a:blip")):
        ref = img(blip.get(qn("r:embed")))
        if ref:
            out += f"![]({ref})"
    t = run.text or ""
    if t:
        if run.bold:
            t = _wrap(t, "**")
        if run.italic:
            t = _wrap(t, "*")
    return out + t


def _paragraph_text(para: "Paragraph", img) -> str:
    """Inline-Markdown van een paragraaf, inclusief hyperlinks en afbeeldingen."""
    parts = []
    for child in para._p.iterchildren():
        if child.tag == qn("w:r"):
            parts.append(_run_md(Run(child, para), img))
        elif child.tag == qn("w:hyperlink"):
            rid = child.get(qn("r:id"))
            url = ""
            if rid and rid in para.part.rels:
                url = para.part.rels[rid].target_ref
            inner = "".join(_run_md(Run(r, para), img)
                            for r in child.findall(qn("w:r"))).strip()
            parts.append(f"[{inner}]({url})" if url and inner else inner)
    return "".join(parts)


_LIST_STYLE_RE = re.compile(r"(bullet|opsom|number|nummer)", re.I)
_ORDERED_STYLE_RE = re.compile(r"(number|nummer)", re.I)


def _list_info(para: "Paragraph"):
    """(inspringniveau, geordend?) als de paragraaf een lijstitem is, anders None.
    Herkent zowel directe numbering (numPr) als lijststijlen (List Bullet/Number,
    Lijst met opsommingstekens, Lijstnummer). Generieke 'List Paragraph'/'Lijstalinea'
    zonder numPr geldt NIET als lijst (dat is vaak alleen inspringing)."""
    pPr = para._p.find(qn("w:pPr"))
    numPr = pPr.find(qn("w:numPr")) if pPr is not None else None
    sname = para.style.name or ""
    style_is_list = bool(_LIST_STYLE_RE.search(sname))
    if numPr is None and not style_is_list:
        return None
    level = 0
    if numPr is not None:
        ilvl = numPr.find(qn("w:ilvl"))
        try:
            level = int(ilvl.get(qn("w:val"))) if ilvl is not None else 0
        except (TypeError, ValueError):
            level = 0
    else:
        m = re.search(r"(\d+)\s*$", sname)   # "List Bullet 2" -> niveau 1
        if m:
            level = max(int(m.group(1)) - 1, 0)
    return level, bool(_ORDERED_STYLE_RE.search(sname))


def _table_md(tbl: "Table") -> str:
    rows = tbl.rows
    if not rows:
        return ""

    def cell(c):
        txt = " ".join(p.text.strip() for p in c.paragraphs if p.text.strip())
        return txt.replace("|", "\\|").strip() or " "

    # Lege (opmaak)tabellen overslaan: alle cellen blanco.
    if not any(cell(c).strip() for r in rows for c in r.cells):
        return ""

    ncol = max(len(r.cells) for r in rows)

    def row_md(r):
        cells = [cell(c) for c in r.cells]
        cells += [" "] * (ncol - len(cells))
        return "| " + " | ".join(cells) + " |"

    lines = [row_md(rows[0]), "| " + " | ".join(["---"] * ncol) + " |"]
    lines += [row_md(r) for r in rows[1:]]
    return "\n".join(lines)


def _block_md(block, img) -> str:
    if isinstance(block, Table):
        return _table_md(block)
    para = block
    text = _paragraph_text(para, img).strip()
    lvl = _heading_level(para.style.name)
    if lvl:
        return ("#" * min(lvl, 6) + " " + text) if text else ""
    li = _list_info(para)
    if li is not None:
        level, ordered = li
        marker = "1." if ordered else "*"
        return ("  " * level + marker + " " + text) if text else ""
    return text


def _slug(title: str) -> str:
    t = re.sub(r"^\s*\d+[.)]?\s*", "", title or "")   # leidend hoofdstuknummer weg
    s = re.sub(r"[^0-9a-zA-Z]+", "-", t.lower()).strip("-")
    return s or "hoofdstuk"


_TITLE_STYLES = {"title", "titel"}
_SUBTITLE_STYLES = {"subtitle", "ondertitel", "subtitel"}


def convert_docx(docx_path: str, out_dir: str, chapter_level: int = 1,
                 images: bool = True, media_dir: str = None,
                 media_prefix: str = None):
    """Splits het Word-document in hoofdstukken en schrijf per hoofdstuk een .md.
    Retourneert (doc_titel, abstract_name|None, [chapter_files], n_afbeeldingen, media_dir).
    De documentnaam is de Word-Titel + eventuele Ondertitel.

    Afbeeldingen komen standaard in de gedeelde media-map (<docs>/media) waar alle
    documenten uit putten, met een document-gerelateerde naam (<media_prefix>-<n>) en een
    relatief src-pad daarheen. Met media_dir forceer je een andere media-map."""
    doc = Document(docx_path)
    if media_dir is None:
        media_dir = _find_shared_media(out_dir)
    rel_prefix = os.path.relpath(media_dir, out_dir).replace(os.sep, "/")
    name_prefix = _slug(media_prefix) if media_prefix else os.path.basename(
        os.path.normpath(out_dir))
    img = _make_image_saver(doc, media_dir, rel_prefix, name_prefix, images)

    title_txt = sub_txt = ""
    front: list = []
    chapters: list = []          # [ [title, [md-blokken]] ]
    cur = None
    for block in _iter_blocks(doc):
        if isinstance(block, Paragraph):
            sname = (block.style.name or "").strip().lower()
            # Titel/Ondertitel (alleen vóór het eerste hoofdstuk) = documentnaam.
            if cur is None and block.text.strip():
                if sname in _TITLE_STYLES and not title_txt:
                    title_txt = block.text.strip()
                    continue
                if sname in _SUBTITLE_STYLES and not sub_txt:
                    sub_txt = block.text.strip()
                    continue
            if _heading_level(block.style.name) == chapter_level:
                cur = [block.text.strip() or f"Hoofdstuk {len(chapters) + 1}", []]
                chapters.append(cur)
                continue
        md = _block_md(block, img)
        (cur[1] if cur is not None else front).append(md)

    doc_title = f"{title_txt}: {sub_txt}" if (title_txt and sub_txt) else (title_txt or sub_txt)

    def _join(blocks):
        return "\n\n".join(b for b in blocks if b and b.strip()).strip()

    # Abstract: inleidende tekst vóór hoofdstuk 1, of een hoofdstuk 'samenvatting'.
    abstract = None
    front_text = _join(front)
    if front_text:
        abstract = front_text
    elif chapters and _ABSTRACT_RE.search(chapters[0][0]):
        _title, body = chapters.pop(0)
        abstract = _join(body)

    os.makedirs(out_dir, exist_ok=True)
    abstract_name = None
    if abstract:
        with open(os.path.join(out_dir, ABSTRACT_FILENAME), "w", encoding="utf-8") as f:
            f.write(abstract + "\n")
        abstract_name = ABSTRACT_FILENAME

    chapter_files = []
    for i, (title, body) in enumerate(chapters, 1):
        fname = f"{i}-{_slug(title)}.md"
        content = f"# {title}\n\n" + _join(body)
        with open(os.path.join(out_dir, fname), "w", encoding="utf-8") as f:
            f.write(content.rstrip() + "\n")
        chapter_files.append(fname)

    return doc_title, abstract_name, chapter_files, len(img.seen), media_dir


# --------------------------------------------------------------------------- #
# Doelmap (zelfde logica als respec_new) + delegatie
# --------------------------------------------------------------------------- #
def _resolve_outdir(path: str, version, living: bool, advies: bool) -> str:
    base = os.path.abspath(path)
    if version:
        return os.path.join(base, version.strip().replace(".", "-").replace("_", "-"))
    return base  # living/advies: in de map zelf


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--docx", required=True, help="Pad naar het Word-document (.docx).")
    ap.add_argument("--path", required=True,
                    help="Pad naar de doctype-map (bv. .../docs/handboek).")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--version", help="Versie, bv. '6-0' (submap <pad>/<versie>/).")
    g.add_argument("--living", action="store_true", help="Levend document (specStatus LD).")
    g.add_argument("--advies", action="store_true", help="Eenmalig advies (specStatus DOC).")
    ap.add_argument("--title", default=None,
                    help="Documentnaam/-titel. Standaard: de Titel + Ondertitel uit "
                         "het Word-document.")
    ap.add_argument("--author", action="append", default=[],
                    help='Auteur als "Naam;Bedrijf" (herhaalbaar).')
    ap.add_argument("--editor", action="append", default=[],
                    help='Redacteur/editor als "Naam;Bedrijf" (herhaalbaar).')
    ap.add_argument("--chapter-level", type=int, default=1,
                    help="Kop-niveau dat een nieuw hoofdstuk begint (standaard 1).")
    ap.add_argument("--heading-style", default=None,
                    help="Basisnaam van een eigen kopstijl in het Word-document, bv. "
                         "'ITA-Hoofd' (de stijlen heten dan 'ITA-Hoofd 1', "
                         "'ITA-Hoofd 2', ...). Standaard worden al Heading/Kop/Hoofd-"
                         "stijlen herkend, ook met sjabloonprefix.")
    ap.add_argument("--no-images", action="store_true",
                    help="Afbeeldingen NIET extraheren.")
    ap.add_argument("--media-dir", default=None,
                    help="Map voor de afbeeldingen. Standaard de gedeelde media-map "
                         "(<docs>/media) waar alle documenten uit putten; de src-paden "
                         "verwijzen daar relatief naartoe.")
    ap.add_argument("--media-prefix", default=None,
                    help="Prefix voor de afbeeldingsnamen (<prefix>-1.png, ...). "
                         "Standaard de doctype-mapnaam, zodat de naam naar het document "
                         "verwijst i.p.v. img1/img2.")
    ap.add_argument("--no-shell", action="store_true",
                    help="Alleen de hoofdstuk-.md's maken; respec_new niet aanroepen.")
    ap.add_argument("--force", action="store_true",
                    help="Bestaande .md-hoofdstukken in de doelmap overschrijven.")
    # alles wat hierna komt wordt doorgegeven aan respec_new (bv. --status, --spectype)
    args, passthrough = ap.parse_known_args()

    if not os.path.isfile(args.docx):
        print(f"FOUT: Word-document niet gevonden: {args.docx}")
        return 2

    set_custom_heading_style(args.heading_style)

    out_dir = _resolve_outdir(args.path, args.version, args.living, args.advies)
    os.makedirs(out_dir, exist_ok=True)

    existing = [n for n in os.listdir(out_dir)
                if n.lower().endswith(".md") and n.lower() != "begrippen.md"]
    if existing and not args.force:
        print(f"FOUT: er staan al .md-bestanden in {out_dir}: {', '.join(sorted(existing))}.\n"
              "Gebruik --force om ze te overschrijven, of kies een lege (sub)map.")
        return 2

    # Default-prefix voor afbeeldingsnamen = de doctype-map (bv. 'handboek'), niet de
    # versiemap, zodat de naam naar het document verwijst.
    media_prefix = args.media_prefix or os.path.basename(os.path.normpath(args.path))
    doc_title, abstract_name, chapter_files, n_imgs, media_dir = convert_docx(
        args.docx, out_dir, chapter_level=args.chapter_level, images=not args.no_images,
        media_dir=args.media_dir, media_prefix=media_prefix)

    title = args.title or doc_title
    if not title:
        print("FOUT: geen documentnaam. Zet een Titel (+ Ondertitel) in het Word-"
              "document, of geef --title mee.")
        return 2
    print(f"Documentnaam: {title}"
          + ("  (uit Word Titel/Ondertitel)" if not args.title else "  (via --title)"))

    print(f"Word -> Markdown: {len(chapter_files)} hoofdstuk(ken)"
          + (f", abstract: {abstract_name}" if abstract_name else ", geen abstract")
          + (f", {n_imgs} afbeelding(en)" if n_imgs else "") + ".")
    if n_imgs:
        print(f"  afbeeldingen -> {media_dir}  (naam: "
              f"{_slug(args.media_prefix) if args.media_prefix else os.path.basename(os.path.normpath(out_dir))}-<n>)")
    for fn in chapter_files:
        print(f"  - {fn}")
    if not chapter_files:
        print("LET OP: geen hoofdstukken gevonden. Staan de koppen op 'Kop 1'/'Heading 1'? "
              "Probeer eventueel --chapter-level 2.")

    if args.no_shell:
        print(f"\nKlaar (alleen hoofdstukken). Map: {out_dir}")
        return 0

    # ReSpec-shell laten bouwen door respec_new (leest de zojuist gemaakte .md's in).
    try:
        import respec_new
    except ImportError:
        print("\nLET OP: respec_new niet gevonden; alleen de hoofdstukken zijn gemaakt. "
              "Draai zelf /respec-nieuw op dezelfde map.")
        return 0

    argv = ["--path", args.path, "--title", title]
    if args.version:
        argv += ["--version", args.version]
    elif args.living:
        argv += ["--living"]
    else:
        argv += ["--advies"]
    for a in args.author:
        argv += ["--author", a]
    for e in args.editor:
        argv += ["--editor", e]
    if args.force:          # ook de ReSpec-shell (index.html/config.js) herbouwen
        argv += ["--force"]
    argv += passthrough

    print("\n--- ReSpec-shell bouwen (respec_new) ---")
    old = sys.argv
    sys.argv = ["respec_new.py"] + argv
    try:
        rc = respec_new.main()
    finally:
        sys.argv = old
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
