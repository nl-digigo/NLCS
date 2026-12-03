#!/usr/bin/env python3
"""
opschonen.py - Verwijder een LEGE issue-summary-sectie uit ReSpec-index.html.

Een lege `<section ... id="issue-summary"></section>` veroorzaakt de ReSpec-lint
`no-headingless-sections` ("Alle secties moeten beginnen met een h2-6 element"),
omdat ReSpec die sectie alleen een kop geeft als er issues (`.issue`-blokken) zijn.
Deze tool verwijdert zo'n **lege** sectie uit één index.html of uit alle
`index.html` onder een map. Secties mét inhoud blijven staan.

Gebruik:
  opschonen.py --file "<index.html>" [--dry-run]
  opschonen.py --dir  "<docs-map>"  [--dry-run]
  opschonen.py --file "<index.html>" --id issue-summary   (andere sectie-id kan ook)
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


def _clean(text: str, sec_id: str):
    """Verwijder lege <section ... id="sec_id"></section>. Retour (nieuw, aantal)."""
    pat = re.compile(
        r'[ \t]*<section\b[^>]*\bid="' + re.escape(sec_id) + r'"[^>]*>\s*</section>'
        r'[ \t]*\r?\n?',
        re.IGNORECASE,
    )
    return pat.subn("", text)


def process_file(path: str, sec_id: str, dry_run: bool):
    with open(path, "r", encoding="utf-8-sig") as f:
        text = f.read()
    present = re.search(r'id="' + re.escape(sec_id) + r'"', text, re.IGNORECASE)
    new, n = _clean(text, sec_id)
    if n == 0:
        if present:
            return 0, f"'{sec_id}' aanwezig maar niet leeg — overgeslagen"
        return 0, f"geen lege '{sec_id}'-sectie"
    if not dry_run:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(new)
    return n, (f"{n} lege '{sec_id}'-sectie verwijderd"
               + (" (dry-run)" if dry_run else ""))


def collect_targets(args) -> list:
    if args.dir:
        base = os.path.abspath(args.dir)
        if not os.path.isdir(base):
            print(f"FOUT: map niet gevonden: {base}")
            return []
        out = []
        for root, _dirs, files in os.walk(base):
            for n in sorted(files):
                if n.lower() == "index.html":
                    out.append(os.path.join(root, n))
        return out
    path = os.path.abspath(args.file)
    if not os.path.isfile(path):
        print(f"FOUT: bestand niet gevonden: {path}")
        return []
    return [path]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", help="Eén index.html.")
    ap.add_argument("--dir", help="Map: alle index.html eronder.")
    ap.add_argument("--id", default="issue-summary",
                    help="Sectie-id om leeg te verwijderen (standaard issue-summary).")
    ap.add_argument("--dry-run", action="store_true",
                    help="Toon wat er zou gebeuren zonder te schrijven.")
    args = ap.parse_args()

    if not args.file and not args.dir:
        print("FOUT: geef --file <index.html> of --dir <map>.")
        return 2

    targets = collect_targets(args)
    if not targets:
        return 2

    total = 0
    touched = 0
    for path in targets:
        n, msg = process_file(path, args.id, args.dry_run)
        total += n
        if n:
            touched += 1
        label = os.path.relpath(path, os.path.abspath(args.dir)) if args.dir else path
        print(f"{label}: {msg}")
    if len(targets) > 1:
        verb = "zou worden verwijderd" if args.dry_run else "verwijderd"
        print(f"Totaal: {total} lege sectie(s) in {touched}/{len(targets)} "
              f"index.html {verb}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
