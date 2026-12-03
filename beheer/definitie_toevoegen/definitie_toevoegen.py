#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""definitie_toevoegen — voeg een begripdefinitie toe aan het CENTRALE
begrippen-brondocument (docs/begrippen-en-definities.md) EN aan de verkorte
begrippen.md van een document, uitgaande van een (nog) niet-gedefinieerde
[=term=] in een openstaand .md-bestand.

Subcommando's
-------------
  scan --file <md> [--central <pad>]
        Toont de [=term=]-verwijzingen in <md> die (nog) NIET in het centrale
        brondocument gedefinieerd zijn (dangling refs) — handig om te zien welk
        begrip nog een definitie mist.

  add  --term "Canoniek" --definition "..." [--aliases "Syn1|Syn2"]
       --file <md> [--central <pad>] [--doc-begrippen <pad>]
       [--update] [--dry-run]
        Zet het begrip als <dt><dfn data-lt="…">Canoniek</dfn></dt> + <dd>…</dd>
        in het centrale brondocument EN in de begrippen.md van het document.
        Bestaat het begrip al: overslaan (of met --update de definitie vervangen).

De schrijfwijze die in de tekst als [=…=] gebruikt wordt, moet in data-lt staan
(ReSpec matcht hoofdletter-/synoniemongevoelig). Geef afwijkende schrijfwijzen
daarom mee via --aliases.
"""
import argparse
import os
import re
import sys

CENTRAL_NAME = "begrippen-en-definities.md"
DOC_DEFS_NAME = "begrippen.md"

_REF_RE = re.compile(r"\[=\s*([^\]=|]+?)\s*(?:\|[^\]]*)?=\]")
# Eén volledige <dl>-entry: <dt><dfn data-lt="...">…</dfn></dt> <dd>…</dd>
_ENTRY_RE = re.compile(
    r'<dt>\s*<dfn\b[^>]*\bdata-lt="([^"]*)"[^>]*>.*?</dfn>\s*</dt>\s*<dd>.*?</dd>',
    re.IGNORECASE | re.DOTALL,
)


def _read(path: str) -> str:
    with open(path, "r", encoding="utf-8-sig") as f:
        return f.read()


def _write(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _find_central(file_path: str, explicit: str | None) -> str | None:
    if explicit:
        return os.path.abspath(explicit)
    d = os.path.dirname(os.path.abspath(file_path))
    prev = None
    while d and d != prev:
        for cand in (os.path.join(d, CENTRAL_NAME),
                     os.path.join(d, "docs", CENTRAL_NAME)):
            if os.path.exists(cand):
                return cand
        prev, d = d, os.path.dirname(d)
    return None


def _alias_set(central_text: str) -> set:
    """Alle data-lt-tokens (lowercase) uit het centrale document."""
    out = set()
    for m in _ENTRY_RE.finditer(central_text):
        for tok in m.group(1).split("|"):
            tok = tok.strip().lower()
            if tok:
                out.add(tok)
    return out


def _tokens_of(data_lt: str) -> set:
    return {t.strip().lower() for t in data_lt.split("|") if t.strip()}


def _refs_in(text: str) -> list:
    """Unieke [=term=]-verwijzingen, in volgorde van voorkomen."""
    seen, out = set(), []
    for m in _REF_RE.finditer(text):
        term = m.group(1).strip()
        key = term.lower()
        if key and key not in seen:
            seen.add(key)
            out.append(term)
    return out


def _build_data_lt(term: str, aliases: str | None) -> str:
    toks = [term.strip()]
    if aliases:
        toks += [a.strip() for a in aliases.split("|") if a.strip()]
    seen, ordered = set(), []
    for t in toks:
        if t and t.lower() not in seen:
            seen.add(t.lower())
            ordered.append(t)
    return "|".join(ordered)


def _build_entry(term: str, data_lt: str, definition: str) -> str:
    return (f'<dt><dfn data-lt="{data_lt}">{term}</dfn></dt>\n'
            f'<dd>\n{definition.strip()}\n</dd>')


def _find_dl_close(text: str) -> int:
    idx = text.rfind("</dl>")
    return idx


def _insert_entry(text: str, entry: str) -> str:
    idx = _find_dl_close(text)
    if idx == -1:
        # Geen <dl>: bouw een minimaal document.
        base = text.rstrip("\n")
        head = base + "\n\n" if base else ""
        return f"{head}<dl data-sort>\n\n{entry}\n\n</dl>\n"
    before = text[:idx].rstrip("\n")
    after = text[idx:]
    return f"{before}\n\n{entry}\n\n{after}"


def _existing_entry(text: str, term: str, data_lt: str):
    """Geef (start, end) van een bestaande entry die term/alias dekt, of None."""
    wanted = _tokens_of(data_lt) | {term.strip().lower()}
    for m in _ENTRY_RE.finditer(text):
        if _tokens_of(m.group(1)) & wanted:
            return (m.start(), m.end())
    return None


def _skeleton() -> str:
    return "# Definities\n\n<dl data-sort>\n\n</dl>\n"


def _apply(path: str, create_if_missing: bool, term: str, data_lt: str,
           entry: str, update: bool) -> str:
    """Verwerk één doelbestand; geeft een statuswoord terug."""
    if not os.path.exists(path):
        if not create_if_missing:
            return "ontbreekt"
        text = _skeleton()
    else:
        text = _read(path)

    span = _existing_entry(text, term, data_lt)
    if span and not update:
        return "bestond al (overgeslagen)"
    if span and update:
        new = text[:span[0]] + entry + text[span[1]:]
        status = "bijgewerkt"
    else:
        new = _insert_entry(text, entry)
        status = "toegevoegd"

    _apply.pending = new  # stash for caller (dry-run aware)
    return status


def cmd_scan(args) -> int:
    central = _find_central(args.file, args.central)
    if not central:
        print("FOUT: centraal begrippen-brondocument niet gevonden "
              "(geef --central op).", file=sys.stderr)
        return 2
    file_text = _read(args.file)
    known = _alias_set(_read(central))
    refs = _refs_in(file_text)
    dangling = [r for r in refs if r.lower() not in known]
    print(f"Bestand:  {args.file}")
    print(f"Centraal: {central}")
    print(f"[=refs=] totaal: {len(refs)} | niet gedefinieerd: {len(dangling)}")
    if dangling:
        print("Nog te definiëren begrippen:")
        for r in dangling:
            print(f"  - {r}")
    else:
        print("Alle [=refs=] zijn gedefinieerd in het centrale brondocument.")
    return 0


def cmd_add(args) -> int:
    central = _find_central(args.file, args.central)
    if not central:
        print("FOUT: centraal begrippen-brondocument niet gevonden "
              "(geef --central op).", file=sys.stderr)
        return 2
    doc_defs = (os.path.abspath(args.doc_begrippen) if args.doc_begrippen
                else os.path.join(os.path.dirname(os.path.abspath(args.file)),
                                  DOC_DEFS_NAME))

    if args.definition_file:
        definition = _read(os.path.abspath(args.definition_file))
    elif args.definition is not None:
        definition = args.definition
    else:
        print("FOUT: geef --definition of --definition-file op.", file=sys.stderr)
        return 2

    data_lt = _build_data_lt(args.term, args.aliases)
    entry = _build_entry(args.term.strip(), data_lt, definition)

    print(f"Begrip:    {args.term.strip()}")
    print(f"data-lt:   {data_lt}")
    print("Entry:")
    for ln in entry.splitlines():
        print(f"    {ln}")
    print()

    targets = [("centraal", central, False), ("document", doc_defs, True)]
    for label, path, create in targets:
        status = _apply(path, create, args.term, data_lt, entry, args.update)
        note = ""
        if status in ("toegevoegd", "bijgewerkt"):
            if args.dry_run:
                note = "  (dry-run: niet geschreven)"
            else:
                _write(path, _apply.pending)
        print(f"{label:9} {status:24} {path}{note}")

    if args.dry_run:
        print("\nDry-run: er is niets weggeschreven.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Voeg een begripdefinitie toe aan het centrale brondocument "
                    "én aan de begrippen.md van een document.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("scan", help="Toon niet-gedefinieerde [=refs=] in een .md.")
    sp.add_argument("--file", required=True, help="Het .md-bestand (bv. het openstaande).")
    sp.add_argument("--central", default=None, help="Pad naar begrippen-en-definities.md.")
    sp.set_defaults(func=cmd_scan)

    ap2 = sub.add_parser("add", help="Voeg een definitie toe (centraal + document).")
    ap2.add_argument("--term", required=True, help="Canonieke term (weergave in <dfn>).")
    ap2.add_argument("--definition", default=None,
                     help="Definitietekst (<dd>). Bij HTML met dubbele quotes beter "
                          "--definition-file gebruiken.")
    ap2.add_argument("--definition-file", default=None,
                     help="Bestand met de definitietekst (<dd>) — robuust voor HTML "
                          "zoals <abbr title=\"…\">.")
    ap2.add_argument("--aliases", default=None,
                     help="Synoniemen/schrijfwijzen, gescheiden door | (in data-lt). "
                          "Neem hier de exacte [=…=]-schrijfwijze uit de tekst in op.")
    ap2.add_argument("--file", required=True,
                     help="Het .md-bestand met de [=term=] (bepaalt ook de doc-map).")
    ap2.add_argument("--central", default=None, help="Pad naar begrippen-en-definities.md.")
    ap2.add_argument("--doc-begrippen", default=None,
                     help="Pad naar de begrippen.md van het document "
                          "(standaard: naast --file).")
    ap2.add_argument("--update", action="store_true",
                     help="Bestaat het begrip al, vervang dan de definitie.")
    ap2.add_argument("--dry-run", action="store_true", help="Toon alleen, schrijf niets.")
    ap2.set_defaults(func=cmd_add)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
