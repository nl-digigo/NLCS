#!/usr/bin/env python3
"""
review_inschrijving.py - inschrijfblok voor een review-HTML beheren.

Zet bovenaan een (statische) review-/overzichtspagina een blokje met de onderwerpen
en per onderwerp een naam-veld, plus een knop naar een Microsoft Form. De inschrijving
zelf loopt via dat formulier (de gebruiker krijgt een e-mail); met `add` zet je daarna
de naam handmatig bij het juiste onderwerp in de HTML.

Subcommando's:
  init  --file INDEX.html [--topics "A,B,.."] [--form-url URL] [--title TXT] [--intro TXT]
        Plaatst (of ververst) het inschrijfblok bovenaan de pagina. Zonder --topics
        worden de onderwerpen uit de objectenboom-navigatie (href="#h-XXX") gehaald.
        Idempotent: bestaat het blok al, dan blijven al ingevulde namen behouden.
  add   --file INDEX.html --topic NAAM --name "Voor- en achternaam"
        Zet een naam bij een onderwerp (meerdere namen mogelijk; dubbel = overgeslagen).
  remove --file INDEX.html --topic NAAM --name "..."
        Haalt een naam weg bij een onderwerp.
  list  --file INDEX.html
        Toont de huidige inschrijvingen per onderwerp.

Geen netwerk, geen geheimen: puur mechanische HTML-bewerking.
"""

from __future__ import annotations

import argparse
import html as _html
import os
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

START = "<!-- REVIEW-SIGNUP:START -->"
END = "<!-- REVIEW-SIGNUP:END -->"
DEFAULT_TITLE = "Inschrijven voor de review"
DEFAULT_INTRO = ("Kies een onderwerp en schrijf je in via het formulier. "
                 "Je naam verschijnt daarna in de lijst hieronder.")
NO_FORM = "#formulier-url-nog-instellen"


def esc(t) -> str:
    return _html.escape("" if t is None else str(t), quote=True)


# --------------------------------------------------------------- lezen/vinden
def _read(path: str) -> str:
    if not os.path.isfile(path):
        _die(f"bestand niet gevonden: {path}")
    with open(path, encoding="utf-8") as f:
        return f.read()


def _write(path: str, text: str):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _die(msg: str, code: int = 2):
    print(f"FOUT: {msg}", file=sys.stderr)
    sys.exit(code)


def _block_span(text: str):
    """(start, end) van het blok incl. markers, of None."""
    i = text.find(START)
    if i < 0:
        return None
    j = text.find(END, i)
    if j < 0:
        return None
    return i, j + len(END)


def _topics_from_nav(text: str) -> list:
    """Onderwerpcodes uit de objectenboom-nav (href="#h-XXX"), in volgorde, uniek."""
    out, seen = [], set()
    for m in re.finditer(r'href="#h-([^"]+)"', text):
        code = m.group(1).strip()
        if code and code.upper() not in seen:
            seen.add(code.upper())
            out.append(code)
    return out


def _parse_existing_names(block: str) -> dict:
    """Map onderwerp(upper) -> lijst namen, uit een bestaand blok."""
    res = {}
    for m in re.finditer(r'<td class="rsu-names" data-topic="([^"]*)">(.*?)</td>',
                         block, re.S):
        topic = _html.unescape(m.group(1)).upper()
        names = [_html.unescape(x) for x in
                 re.findall(r'<span class="rsu-name">(.*?)</span>', m.group(2), re.S)]
        res[topic] = names
    return res


# --------------------------------------------------------------- renderen
_STYLE = """
<style>
.rsu-box{border:1px solid #d7d9dc;border-top:5px solid var(--dg-yellow,#FFE103);
  border-radius:8px;background:#fff;padding:16px 18px 6px;margin:0 0 22px;
  font-family:Calibri,"Segoe UI",Arial,sans-serif;}
.rsu-box h2{margin:0 0 6px;font-size:1.15rem;color:#1D1D1B;}
.rsu-intro{margin:0 0 12px;font-size:.92rem;color:#555;}
.rsu-cta{display:inline-block;text-decoration:none;font-weight:700;font-size:.92rem;
  background:var(--dg-blue,#009DDB);color:#fff;border-radius:6px;padding:7px 16px;
  margin:0 0 14px;}
.rsu-cta:hover{filter:brightness(.93);}
.rsu-table{border-collapse:collapse;width:100%;font-size:.9rem;}
.rsu-table th,.rsu-table td{border:1px solid #e3e5e8;padding:5px 10px;text-align:left;
  vertical-align:top;}
.rsu-table th{background:#eef7fb;font-weight:700;}
.rsu-topic{font-weight:600;white-space:nowrap;}
.rsu-names{width:60%;}
.rsu-name{display:inline-block;background:#eef7fb;border:1px solid #cfe8f4;
  border-radius:999px;padding:1px 10px;margin:0 4px 3px 0;font-size:.85rem;}
.rsu-empty{color:#9a9a9a;font-style:italic;}
</style>
"""


def _names_cell_inner(names: list) -> str:
    if names:
        return "".join(f'<span class="rsu-name">{esc(n)}</span>' for n in names)
    return '<span class="rsu-empty">— nog vrij —</span>'


def _render_block(topics: list, form_url: str, title: str, intro: str,
                  names_map: dict) -> str:
    rows = []
    for t in topics:
        inner = _names_cell_inner(names_map.get(t.upper(), []))
        rows.append(f'<tr><td class="rsu-topic">{esc(t)}</td>'
                    f'<td class="rsu-names" data-topic="{esc(t)}">{inner}</td></tr>')
    url = form_url or NO_FORM
    cta = (f'<a class="rsu-cta" href="{esc(url)}" target="_blank" '
           f'rel="noopener">\U0001F4DD Inschrijven via het formulier</a>')
    return (f"{START}\n"
            f'<section class="rsu-box" id="review-inschrijven">{_STYLE}'
            f'<h2>{esc(title)}</h2>'
            f'<p class="rsu-intro">{esc(intro)}</p>'
            f'{cta}'
            f'<table class="rsu-table"><thead><tr><th>Onderwerp</th>'
            f'<th>Reviewer(s)</th></tr></thead><tbody>'
            f'{"".join(rows)}</tbody></table>'
            f'</section>\n{END}')


def _insert_point(text: str) -> int:
    """Positie net na de openende .wrap/id=top-div, anders na <body>."""
    m = re.search(r'<div class="wrap"[^>]*id="top"[^>]*>', text)
    if not m:
        m = re.search(r'<div class="wrap"[^>]*>', text)
    if not m:
        m = re.search(r'<body[^>]*>', text)
    if not m:
        _die("kon geen invoegpunt vinden (<div class=\"wrap\"> of <body>).")
    return m.end()


# --------------------------------------------------------------- commando's
def cmd_init(args):
    text = _read(args.file)
    topics = ([t.strip() for t in args.topics.split(",") if t.strip()]
              if args.topics else _topics_from_nav(text))
    if not topics:
        _die("geen onderwerpen gevonden; geef ze met --topics \"A,B,C\".")

    span = _block_span(text)
    names_map = _parse_existing_names(text[span[0]:span[1]]) if span else {}
    form_url = args.form_url
    if span and not form_url:  # behoud bestaande form-url bij verversen
        m = re.search(r'class="rsu-cta" href="([^"]*)"', text[span[0]:span[1]])
        if m and m.group(1) != NO_FORM:
            form_url = _html.unescape(m.group(1))

    block = _render_block(topics, form_url, args.title, args.intro, names_map)
    if span:
        new = text[:span[0]] + block + text[span[1]:]
        action = "ververst"
    else:
        p = _insert_point(text)
        new = text[:p] + "\n" + block + "\n" + text[p:]
        action = "toegevoegd"
    if args.dry_run:
        print(f"[dry-run] inschrijfblok zou worden {action}: {len(topics)} onderwerp(en).")
        print("  " + ", ".join(topics))
        return 0
    _write(args.file, new)
    print(f"OK: inschrijfblok {action} ({len(topics)} onderwerpen) in {args.file}")
    if not form_url:
        print("LET OP: nog geen formulier-URL; draai init opnieuw met "
              "--form-url \"<MS-Forms-link>\".")
    return 0


def _require_block(text: str):
    span = _block_span(text)
    if not span:
        _die("geen inschrijfblok gevonden; draai eerst 'init'.")
    return span


def _find_topic(block: str, topic: str):
    for m in re.finditer(r'(<td class="rsu-names" data-topic="([^"]*)">)(.*?)(</td>)',
                         block, re.S):
        if _html.unescape(m.group(2)).upper() == topic.upper():
            return m
    return None


def _apply_names(args, mutate):
    text = _read(args.file)
    s, e = _require_block(text)
    block = text[s:e]
    m = _find_topic(block, args.topic)
    if not m:
        topics = re.findall(r'data-topic="([^"]*)"', block)
        _die(f"onderwerp '{args.topic}' niet gevonden. Beschikbaar: "
             + ", ".join(sorted(set(_html.unescape(t) for t in topics))))
    names = [_html.unescape(x) for x in
             re.findall(r'<span class="rsu-name">(.*?)</span>', m.group(3), re.S)]
    names, msg = mutate(names)
    if msg:
        print(msg)
        if args.dry_run:
            return 0
    new_cell = m.group(1) + _names_cell_inner(names) + m.group(4)
    new_block = block[:m.start()] + new_cell + block[m.end():]
    if args.dry_run:
        print("[dry-run] niet weggeschreven.")
        return 0
    _write(args.file, text[:s] + new_block + text[e:])
    return 0


def cmd_add(args):
    def mut(names):
        if any(n.casefold() == args.name.casefold() for n in names):
            return names, (f"'{args.name}' stond al bij {args.topic}; overgeslagen.")
        names.append(args.name)
        return names, f"OK: '{args.name}' toegevoegd bij {args.topic}."
    return _apply_names(args, mut)


def cmd_remove(args):
    def mut(names):
        keep = [n for n in names if n.casefold() != args.name.casefold()]
        if len(keep) == len(names):
            return names, f"'{args.name}' stond niet bij {args.topic}."
        return keep, f"OK: '{args.name}' verwijderd bij {args.topic}."
    return _apply_names(args, mut)


def cmd_list(args):
    text = _read(args.file)
    s, e = _require_block(text)
    block = text[s:e]
    rows = re.findall(r'<td class="rsu-names" data-topic="([^"]*)">(.*?)</td>',
                      block, re.S)
    if not rows:
        print("(geen onderwerpen)")
        return 0
    for topic, inner in rows:
        names = [_html.unescape(x) for x in
                 re.findall(r'<span class="rsu-name">(.*?)</span>', inner, re.S)]
        print(f"- {_html.unescape(topic)}: " + (", ".join(names) if names else "(vrij)"))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("init", help="inschrijfblok (opnieuw) plaatsen")
    pi.add_argument("--file", required=True)
    pi.add_argument("--topics", default=None, help="komma-gescheiden; anders uit de nav")
    pi.add_argument("--form-url", default=None, help="link naar de Microsoft Form")
    pi.add_argument("--title", default=DEFAULT_TITLE)
    pi.add_argument("--intro", default=DEFAULT_INTRO)
    pi.add_argument("--dry-run", action="store_true")
    pi.set_defaults(func=cmd_init)

    pa = sub.add_parser("add", help="naam bij een onderwerp zetten")
    pa.add_argument("--file", required=True)
    pa.add_argument("--topic", required=True)
    pa.add_argument("--name", required=True)
    pa.add_argument("--dry-run", action="store_true")
    pa.set_defaults(func=cmd_add)

    pr = sub.add_parser("remove", help="naam bij een onderwerp weghalen")
    pr.add_argument("--file", required=True)
    pr.add_argument("--topic", required=True)
    pr.add_argument("--name", required=True)
    pr.add_argument("--dry-run", action="store_true")
    pr.set_defaults(func=cmd_remove)

    pl = sub.add_parser("list", help="huidige inschrijvingen tonen")
    pl.add_argument("--file", required=True)
    pl.set_defaults(func=cmd_list)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
