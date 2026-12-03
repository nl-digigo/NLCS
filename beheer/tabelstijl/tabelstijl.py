#!/usr/bin/env python3
"""
tabelstijl.py - Geef een tabel in een Markdown-bestand een bestaande NLCS-tabelstijl.

De gebruiker wijst een tabel aan via het **kopje erboven**; de tool zet de
Markdown-pipe-tabel om naar een HTML-tabel met de gekozen class en borgt het
bijbehorende <style>-blok éénmalig in het bestand. De stijlcatalogus bevat de
tabelstijlen die al in deze repo (NLCSdev/docs) gebruikt worden.

Subcommando's:
  list                         -> toon de beschikbare stijlen.
  overview --out <html>        -> schrijf een HTML-overzicht van alle stijlen.
  apply --file <md> --heading "<kop>" --style tabel3 [--occurrence N]
        [--caption "<tekst>"] [--dry-run]
                               -> zet de aangewezen tabel om naar de stijl.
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

# --------------------------------------------------------------------------- #
# Stijlcatalogus (exact zoals in NLCSdev/docs gebruikt)
# --------------------------------------------------------------------------- #
STYLES = {
    "tabel1": {
        "omschrijving": "Tweede kolom in blauw — voor NLCS-specifieke toevoegingen.",
        "css": (
            '  /* Stijlen voor tabel 1 met class "tabel1" */\n'
            "  .tabel1 td:nth-child(2) {\n"
            "    color: blue; /* Stel de tekstkleur in op blauw */\n"
            "  }\n"
        ),
    },
    "tabel2": {
        "omschrijving": "Eerste twee rijen lichtblauwe achtergrond — koppen gemarkeerd.",
        "css": (
            '  /* Stijlen voor tabel 2 met class "tabel2" */\n'
            "  .tabel2 tr:nth-child(1),\n"
            "  .tabel2 tr:nth-child(2) {\n"
            "    background-color: lightblue;\n"
            "  }\n"
        ),
    },
    "tabel3": {
        "omschrijving": "Randen (1px zwart, collapsed) + lichtblauwe koprij.",
        "css": (
            '  /* Stijlen voor tabel 3 met class "tabel3" */\n'
            "  .tabel3 {\n"
            "    border-collapse: collapse;\n"
            "  }\n"
            "  .tabel3 th, .tabel3 td {\n"
            "    border: 1px solid black;\n"
            "    padding: 8px;\n"
            "  }\n"
            "  .tabel3 tr:nth-child(1) {\n"
            "    background-color: lightblue;\n"
            "  }\n"
        ),
    },
}


# --------------------------------------------------------------------------- #
# Markdown-tabel -> HTML
# --------------------------------------------------------------------------- #
_SEP_RE = re.compile(r"^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$")


def _is_table_row(line: str) -> bool:
    return "|" in line and line.strip() != ""


def _split_cells(line: str) -> list:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    # Splits op niet-geëscapete pipes.
    parts = re.split(r"(?<!\\)\|", s)
    return [p.replace("\\|", "|").strip() for p in parts]


def _inline_md(s: str) -> str:
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', s)
    return s.strip()


def find_heading(lines: list, heading: str):
    """Index van de kopregel (#..) die `heading` bevat (case-insensitive)."""
    want = heading.strip().lower()
    matches = []
    for i, ln in enumerate(lines):
        m = re.match(r"^#{1,6}\s+(.*?)\s*$", ln)
        if m and want in m.group(1).strip().lower():
            matches.append(i)
    return matches


def find_table_block(lines: list, start: int):
    """Vind het eerste pipe-tabelblok vanaf regel `start`. Retourneert
    (begin, eind_exclusief) of None."""
    i = start
    n = len(lines)
    while i < n - 1:
        # Stop niet bij een volgende kop? We zoeken gewoon de eerste tabel.
        if _is_table_row(lines[i]) and _SEP_RE.match(lines[i + 1] or ""):
            begin = i
            j = i + 2
            while j < n and _is_table_row(lines[j]):
                j += 1
            return begin, j
        i += 1
    return None


def find_all_table_blocks(lines: list) -> list:
    """Alle pipe-tabelblokken in volgorde (niet-overlappend)."""
    blocks = []
    i = 0
    while True:
        b = find_table_block(lines, i)
        if not b:
            break
        blocks.append(b)
        i = b[1]
    return blocks


def table_to_html(header_line: str, body_lines: list, style: str, caption: str) -> str:
    cls = style
    out = [f'<table class="{cls}">']
    if caption:
        out.append(f"  <caption>{_inline_md(caption)}</caption>")
    hdr = _split_cells(header_line)
    out.append("  <tr>")
    for c in hdr:
        out.append(f"    <th>{_inline_md(c)}</th>")
    out.append("  </tr>")
    for bl in body_lines:
        cells = _split_cells(bl)
        out.append("  <tr>")
        for c in cells:
            out.append(f"    <td>{_inline_md(c)}</td>")
        out.append("  </tr>")
    out.append("</table>")
    return "\n".join(out)


def style_block(style: str) -> str:
    return "<style>\n" + STYLES[style]["css"] + "</style>"


# --------------------------------------------------------------------------- #
# Subcommando's
# --------------------------------------------------------------------------- #
def cmd_list(_args) -> int:
    print("Beschikbare tabelstijlen (NLCSdev):")
    for name, info in STYLES.items():
        print(f"  {name:8} - {info['omschrijving']}")
    return 0


def _style_present(text: str, style: str) -> bool:
    return (f".{style} " in text or f".{style}{{" in text or f".{style}\n" in text)


def _apply_blocks(lines: list, blocks: list, style: str, text: str,
                  caption: str = "") -> tuple:
    """Vervang de opgegeven blokken (in volgorde) door HTML-tabellen. Voegt het
    stijlblok éénmalig toe vóór het eerste blok als de class nog niet bestaat.
    Retourneert (nieuwe_lines, aantal, stijl_toegevoegd)."""
    result = lines[:]
    need_style = not _style_present(text, style)
    # Van achter naar voren vervangen zodat indices kloppen.
    for idx in range(len(blocks) - 1, -1, -1):
        begin, end = blocks[idx]
        header_line = result[begin]
        body_lines = result[begin + 2:end]
        cap = caption if (idx == 0 and caption) else ""
        html_table = table_to_html(header_line, body_lines, style, cap)
        repl = [html_table]
        if need_style and idx == 0:
            repl = [style_block(style), "", html_table]
        result[begin:end] = repl
    return result, len(blocks), need_style


def _process_file(path: str, style: str, mode: str, heading: str,
                  occurrence: int, caption: str, dry_run: bool) -> tuple:
    """Verwerk één bestand. Retourneert (aantal_tabellen, melding)."""
    with open(path, "r", encoding="utf-8-sig") as f:
        text = f.read()
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").split("\n")

    if mode == "all":
        blocks = find_all_table_blocks(lines)
        if not blocks:
            return 0, "geen tabellen gevonden"
    else:
        hmatches = find_heading(lines, heading)
        if not hmatches:
            heads = [re.match(r"^#{1,6}\s+(.*)$", l).group(1)
                     for l in lines if re.match(r"^#{1,6}\s+", l)]
            msg = f"geen kop met '{heading}'"
            if heads:
                msg += " — koppen: " + "; ".join(heads)
            return 0, msg
        hidx = hmatches[0]
        block = None
        search_from = hidx + 1
        for _ in range(max(occurrence, 1)):
            block = find_table_block(lines, search_from)
            if not block:
                break
            search_from = block[1]
        if not block:
            return 0, (f"geen tabel #{occurrence} onder kop "
                       f"'{lines[hidx].lstrip('# ').strip()}'")
        blocks = [block]

    new_lines, count, added = _apply_blocks(lines, blocks, style, text, caption)
    if dry_run:
        return count, (f"[dry-run] {count} tabel(len) → {style}; "
                       f"stijlblok {'toevoegen' if added else 'al aanwezig'}")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(newline.join(new_lines))
    return count, (f"{count} tabel(len) → {style}; "
                   f"stijlblok {'toegevoegd' if added else 'al aanwezig'}")


def cmd_apply(args) -> int:
    style = args.style
    if style not in STYLES:
        print(f"FOUT: onbekende stijl '{style}'. Kies uit: {', '.join(STYLES)}")
        return 2

    if not args.file and not args.dir:
        print("FOUT: geef --file <md> of --dir <map>.")
        return 2
    all_mode = args.all or bool(args.dir)
    if not all_mode and not args.heading:
        print("FOUT: geef --heading (één tabel) of --all (alle tabellen in het "
              "bestand), of gebruik --dir (alle tabellen in een map).")
        return 2
    mode = "all" if all_mode else "one"

    # Doelbestanden bepalen.
    targets = []
    if args.dir:
        base = os.path.abspath(args.dir)
        if not os.path.isdir(base):
            print(f"FOUT: map niet gevonden: {base}")
            return 2
        for root, _dirs, files in os.walk(base):
            for n in sorted(files):
                if n.lower().endswith(".md"):
                    targets.append(os.path.join(root, n))
        if not targets:
            print(f"FOUT: geen .md gevonden in {base}")
            return 2
    else:
        path = os.path.abspath(args.file)
        if not os.path.isfile(path):
            print(f"FOUT: bestand niet gevonden: {path}")
            return 2
        targets = [path]

    total = 0
    touched = 0
    for path in targets:
        count, msg = _process_file(path, style, mode, args.heading,
                                   args.occurrence, args.caption, args.dry_run)
        total += count
        if count:
            touched += 1
        rel = os.path.basename(path) if len(targets) > 1 else path
        print(f"{rel}: {msg}")
    if len(targets) > 1:
        verb = "zou worden omgezet" if args.dry_run else "omgezet"
        print(f"Totaal: {total} tabel(len) in {touched}/{len(targets)} "
              f"bestand(en) {verb} naar stijl {style}.")
    return 0


def _sample_table(style: str) -> str:
    return (
        f'<table class="{style}">\n'
        "  <tr><th>Veldnaam</th><th>Attribuutnaam</th><th>Verplicht</th></tr>\n"
        "  <tr><td>Wettige eigenaar</td><td>NL_META_EIGENAAR</td><td>ja</td></tr>\n"
        "  <tr><td>Identificatienummer</td><td>NL_META_ID_NUMMER</td><td>ja</td></tr>\n"
        "  <tr><td>Uitgavedatum</td><td>NL_META_UITGAVE</td><td>nee</td></tr>\n"
        "</table>"
    )


def cmd_overview(args) -> int:
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    css_all = "\n".join(STYLES[s]["css"] for s in STYLES)
    cards = []
    for name, info in STYLES.items():
        cards.append(
            f'<section class="card">\n'
            f'  <h2><span class="pill">{name}</span></h2>\n'
            f'  <p class="desc">{info["omschrijving"]}</p>\n'
            f'  <h3>Voorbeeld</h3>\n'
            f'  {_sample_table(name)}\n'
            f'  <h3>CSS</h3>\n'
            f'  <pre><code>{_html_escape(info["css"])}</code></pre>\n'
            f'  <h3>Gebruik</h3>\n'
            f'  <pre><code>/tabelstijl → apply --style {name} '
            f'--heading "&lt;kop&gt;" --file &lt;md&gt;</code></pre>\n'
            f'</section>'
        )
    html = f"""<!DOCTYPE html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NLCS tabelstijlen</title>
<style>
  :root {{ --geel:#FFE103; --blauw:#0563C1; --rand:#e2e2e2; --tekst:#1a1a1a; }}
  * {{ box-sizing:border-box; }}
  body {{ font-family:Calibri,"Segoe UI",system-ui,sans-serif; color:var(--tekst);
         margin:0; background:#fafafa; }}
  header {{ background:var(--geel); padding:28px 20px; border-bottom:3px solid #000; }}
  header h1 {{ margin:0; font-size:26px; }}
  header p {{ margin:6px 0 0; }}
  main {{ max-width:900px; margin:0 auto; padding:24px 16px 60px; }}
  .card {{ background:#fff; border:1px solid var(--rand); border-radius:8px;
           padding:18px 20px; margin:0 0 22px; box-shadow:0 1px 3px rgba(0,0,0,.05); }}
  .card h2 {{ margin:0 0 6px; font-size:18px; }}
  .pill {{ background:#000; color:var(--geel); border-radius:5px; padding:2px 10px;
           font-family:Consolas,monospace; font-size:15px; }}
  .desc {{ margin:4px 0 14px; color:#444; }}
  .card h3 {{ font-size:13px; text-transform:uppercase; letter-spacing:.04em;
              color:#666; margin:16px 0 6px; }}
  pre {{ background:#f4f4f4; border:1px solid var(--rand); border-radius:6px;
         padding:10px 12px; overflow:auto; font-size:13px; }}
  table {{ border-collapse:collapse; margin:4px 0; font-size:14px; width:100%; }}
  th, td {{ padding:6px 10px; text-align:left; }}
  a {{ color:var(--blauw); }}
{css_all}
</style>
</head>
<body>
<header>
  <h1>NLCS tabelstijlen</h1>
  <p>Overzicht van de tabelstijlen in deze repo — te gebruiken via de skill
     <strong>/tabelstijl</strong>.</p>
</header>
<main>
{chr(10).join(cards)}
</main>
</body>
</html>
"""
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"OK: overzicht geschreven naar {out} ({len(STYLES)} stijlen).")
    return 0


def _html_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="Toon beschikbare stijlen.")

    ov = sub.add_parser("overview", help="Schrijf een HTML-overzicht.")
    ov.add_argument("--out", required=True, help="Pad voor het HTML-overzicht.")

    ap_apply = sub.add_parser("apply", help="Pas een stijl toe op (een) tabel(len).")
    ap_apply.add_argument("--file", help="Markdown-bestand (één bestand).")
    ap_apply.add_argument("--dir", help="Map: alle tabellen in alle .md eronder.")
    ap_apply.add_argument("--heading", default="",
                          help="(deel van) de kop boven de tabel (één-tabel-modus).")
    ap_apply.add_argument("--all", action="store_true",
                          help="Alle tabellen in het bestand (i.p.v. --heading).")
    ap_apply.add_argument("--style", required=True,
                          help=f"Stijl: {', '.join(STYLES)}.")
    ap_apply.add_argument("--occurrence", type=int, default=1,
                          help="N-de tabel ná de kop (standaard 1).")
    ap_apply.add_argument("--caption", default="",
                          help="Optioneel <caption> (alleen in één-tabel-modus).")
    ap_apply.add_argument("--dry-run", action="store_true",
                          help="Toon de wijziging zonder te schrijven.")

    args = ap.parse_args()
    if args.cmd == "list":
        return cmd_list(args)
    if args.cmd == "overview":
        return cmd_overview(args)
    if args.cmd == "apply":
        return cmd_apply(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
