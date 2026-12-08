#!/usr/bin/env python3
"""
figuur_invoegen.py - plaatst een ReSpec/NLCS <figure>-blok in een Markdown-bestand
dat verwijst naar een of meer afbeeldingen in de bijbehorende media-map.

De NLCS-docs gebruiken GEEN Markdown-afbeeldingen (`![]()`) maar een HTML-figure:

    <figure>
    <img src="../../media/NAAM.png" alt="...">
    <figcaption>Onderschrift</figcaption>
    </figure>

De src-prefix (`../../media`) hangt af van hoe diep het md-bestand onder de media-map
zit; die wordt hier automatisch relatief berekend. (Bestaande docs sluiten de caption
per abuis met </caption>; deze tool schrijft correct </figcaption>.)

Subcommando's:
  scan  --file <md> [--media <map>]
        Toont de media-map, de relatieve prefix, en welke afbeeldingen al in het
        md-bestand voorkomen en welke nog NIEUW zijn (nog niet verwezen).
  add   --file <md> --image NAAM [--image NAAM2 ...] --caption "..."
        [--alt "..." ...] [--width 100%] [--media <map>]
        [--heading "<kop>" | --at-end] [--dry-run]
        Voegt EEN <figure>-blok toe met de opgegeven afbeelding(en) + onderschrift.

Gebruik:
    python figuur_invoegen.py scan --file "pad/naar/hoofdstuk.md"
    python figuur_invoegen.py add  --file "..." --image foo.png \
        --caption "Onderschrift" --alt "Beschrijving voor toegankelijkheid"
"""

from __future__ import annotations

import argparse
import os
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp", ".tif", ".tiff"}


def _die(msg: str, code: int = 2) -> None:
    print(f"FOUT: {msg}", file=sys.stderr)
    sys.exit(code)


# --------------------------------------------------------------------------- IO
def _read(path: str):
    """Lees tekst; geef (regels_zonder_newline, newline-stijl) terug."""
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        raw = f.read()
    nl = "\r\n" if "\r\n" in raw else "\n"
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    return text.split("\n"), nl, text


def _write(path: str, lines, nl: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(nl.join(lines))


# ---------------------------------------------------------------------- media
def find_media_dir(md_path: str, override: str | None) -> str:
    """Bepaal de media-map: expliciete --media, of omhoog lopen tot een map 'media'."""
    if override:
        if not os.path.isdir(override):
            _die(f"opgegeven media-map bestaat niet: {override}")
        return os.path.abspath(override)
    d = os.path.dirname(os.path.abspath(md_path))
    prev = None
    while d and d != prev:
        cand = os.path.join(d, "media")
        if os.path.isdir(cand):
            return cand
        prev, d = d, os.path.dirname(d)
    _die("geen 'media'-map gevonden boven het md-bestand; geef die op met --media")


def rel_prefix(media_dir: str, md_path: str) -> str:
    """Relatief pad van het md-bestand naar de media-map, met forward slashes."""
    md_dir = os.path.dirname(os.path.abspath(md_path))
    rel = os.path.relpath(media_dir, md_dir)
    return rel.replace(os.sep, "/")


def list_images(media_dir: str) -> list:
    out = []
    for name in sorted(os.listdir(media_dir)):
        if os.path.splitext(name)[1].lower() in IMG_EXT and \
           os.path.isfile(os.path.join(media_dir, name)):
            out.append(name)
    return out


def _resolve_image(media_dir: str, given: str) -> str:
    """Accepteer een basename of pad; geef de werkelijke bestandsnaam in media_dir."""
    base = os.path.basename(given)
    if os.path.isfile(os.path.join(media_dir, base)):
        return base
    # case-insensitieve match
    low = base.lower()
    for name in list_images(media_dir):
        if name.lower() == low:
            return name
    _die(f"afbeelding niet gevonden in media-map: {base}")


def headings(lines) -> list:
    out = []
    for i, ln in enumerate(lines):
        s = ln.lstrip()
        if s.startswith("#"):
            txt = s.lstrip("#").strip()
            if txt:
                out.append((i, txt))
    return out


# ------------------------------------------------------------------- figure
def build_figure(src_prefix: str, images: list, alts: list,
                 caption: str, width: str | None) -> list:
    block = ["<figure>"]
    for idx, img in enumerate(images):
        alt = alts[idx] if idx < len(alts) and alts[idx] else ""
        attrs = f'src="{src_prefix}/{img}" alt="{alt}"'
        if width:
            attrs += f' width="{width}"'
        block.append(f"<img {attrs}>")
    block.append(f"<figcaption>{caption}</figcaption>")
    block.append("</figure>")
    return block


# ---------------------------------------------------------------------- scan
def cmd_scan(args) -> None:
    lines, _nl, text = _read(args.file)
    media_dir = find_media_dir(args.file, args.media)
    prefix = rel_prefix(media_dir, args.file)
    imgs = list_images(media_dir)
    referenced, new = [], []
    low_text = text.lower()
    for name in imgs:
        (referenced if name.lower() in low_text else new).append(name)

    print(f"md-bestand : {os.path.abspath(args.file)}")
    print(f"media-map  : {media_dir}")
    print(f"src-prefix : {prefix}/  (dus src=\"{prefix}/<naam>\")")
    print(f"afbeeldingen in media-map: {len(imgs)}")
    print("")
    print(f"NIEUW (nog niet verwezen) [{len(new)}]:")
    for n in new:
        print(f"  - {n}")
    if not new:
        print("  (geen)")
    print("")
    print(f"al verwezen in dit md [{len(referenced)}]:")
    for n in referenced:
        print(f"  - {n}")
    if not referenced:
        print("  (geen)")
    hs = headings(lines)
    if hs:
        print("")
        print(f"koppen (voor --heading) [{len(hs)}]:")
        for _i, txt in hs:
            print(f"  - {txt}")


# ----------------------------------------------------------------------- add
def cmd_add(args) -> None:
    lines, nl, text = _read(args.file)
    media_dir = find_media_dir(args.file, args.media)
    prefix = rel_prefix(media_dir, args.file)

    images = [_resolve_image(media_dir, g) for g in args.image]
    alts = list(args.alt or [])

    # Idempotent: afbeeldingen die al in het bestand verwezen worden, overslaan.
    low_text = text.lower()
    already = [im for im in images if f"/{im}".lower() in low_text or
               f'"{im}"'.lower() in low_text or im.lower() in low_text]
    todo = [im for im in images if im not in already]
    if already:
        print(f"Al aanwezig, overgeslagen: {', '.join(already)}")
    if not todo:
        print("Niets toe te voegen (alle opgegeven afbeeldingen staan er al).")
        return
    # alts opnieuw uitlijnen op todo
    alt_map = {images[i]: (alts[i] if i < len(alts) else "") for i in range(len(images))}
    todo_alts = [alt_map.get(im, "") for im in todo]

    block = build_figure(prefix, todo, todo_alts, args.caption, args.width)

    # Plaatsingspunt bepalen.
    if args.heading:
        hs = headings(lines)
        target = None
        want = args.heading.strip().lower()
        for i, txt in hs:
            if want in txt.lower():
                target = i
                break
        if target is None:
            msg = ["kop niet gevonden: " + args.heading, "beschikbare koppen:"]
            msg += [f"  - {t}" for _i, t in hs] or ["  (geen koppen)"]
            _die("\n".join(msg))
        insert_at = target + 1  # direct na de kopregel
        new_lines = lines[:insert_at] + [""] + block + [""] + lines[insert_at:]
    else:
        # einde van het bestand
        new_lines = list(lines)
        while new_lines and new_lines[-1].strip() == "":
            new_lines.pop()
        new_lines += [""] + block + [""]

    rendered = nl.join(block)
    if args.dry_run:
        where = f'na kop "{args.heading}"' if args.heading else "aan het einde"
        print(f"[dry-run] zou dit blok {where} invoegen in {args.file}:\n")
        print(rendered)
        return

    _write(args.file, new_lines, nl)
    where = f'na kop "{args.heading}"' if args.heading else "aan het einde"
    print(f"OK: figure-blok ({len(todo)} afbeelding(en)) {where} ingevoegd in "
          f"{os.path.abspath(args.file)}")
    print("")
    print(rendered)


# ---------------------------------------------------------------------- main
def main() -> None:
    p = argparse.ArgumentParser(description="Plaats een <figure>-blok in Markdown.")
    sub = p.add_subparsers(dest="cmd", required=True)

    ps = sub.add_parser("scan", help="toon media-map, prefix en nieuwe afbeeldingen")
    ps.add_argument("--file", required=True)
    ps.add_argument("--media", default=None)
    ps.set_defaults(func=cmd_scan)

    pa = sub.add_parser("add", help="voeg een figure-blok toe")
    pa.add_argument("--file", required=True)
    pa.add_argument("--image", action="append", required=True,
                    help="bestandsnaam in de media-map (herhaalbaar)")
    pa.add_argument("--alt", action="append", default=None,
                    help="alt-tekst, op volgorde van --image (herhaalbaar)")
    pa.add_argument("--caption", required=True, help="onderschrift (figcaption)")
    pa.add_argument("--width", default=None, help="bv. 100% of 50%")
    pa.add_argument("--media", default=None)
    g = pa.add_mutually_exclusive_group()
    g.add_argument("--heading", default=None, help="voeg in direct na deze kop")
    g.add_argument("--at-end", action="store_true", help="voeg aan het einde toe (default)")
    pa.add_argument("--dry-run", action="store_true")
    pa.set_defaults(func=cmd_add)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
