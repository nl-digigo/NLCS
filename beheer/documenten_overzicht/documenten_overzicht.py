#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""documenten_overzicht — overzicht van alle gepubliceerde documenten in docs,
gegroepeerd per standaardversie (5.0, 5.1, 5.2, 6.0, …), plus een blok
'Handleidingen' voor versieloze documenten.

Dit is de **headless** variant van het documentenoverzicht dat de grote
GUI-changelogtool (NLCS-Changelog.exe, tabblad "Genereer documentenoverzicht")
maakt: het draait exact dezelfde engine `docs_overview.generate(...)` uit
`beheer/objectentabellen_changelog`, met dezelfde standaarden. Reviewversies
(`reviewversies/`) en de map `archive` blijven buiten beschouwing; `changelog`
wordt overgeslagen op het publicatieoverzicht en de hoofd-release-notes per versie
na (precies zoals de bestaande tool).

Schrijft twee bestanden met dezelfde inhoud: `<out>.html` (digiGO-huisstijl) en
`<out>.md` (plat Markdown).

CLI:
    documenten_overzicht.py [--docs <docs-map>] [--out <uitvoer.html>]
                            [--base-url <github.io-basis>] [--title "..."]
"""
import argparse
import os
import sys

# Zustermodules (docs_overview, ot_html, ot_assets) staan in de
# objectentabellen_changelog-tool; bij de .py-fallback het pad toevoegen.
_SIB = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "..", "objectentabellen_changelog")
if os.path.isdir(_SIB):
    sys.path.insert(0, _SIB)

import docs_overview  # noqa: E402

DEFAULT_DOCS = r"C:\Users\100289\OneDrive - CROW\Documents\GitHub\NLCSdev\docs"
DEFAULT_BASE_URL = "https://nl-digigo.github.io/NLCS/"
DEFAULT_TITLE = "Documentenoverzicht NLCS"


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

    ap = argparse.ArgumentParser(
        description="Documentenoverzicht van docs, per versie gegroepeerd "
                    "(zelfde engine en uitvoer als de GUI-changelogtool).")
    ap.add_argument("--docs", default=DEFAULT_DOCS, help="De docs-map om te scannen.")
    ap.add_argument("--out", default=None,
                    help="Uitvoer-HTML (standaard <docs>/documentenoverzicht.html; "
                         "er wordt ook een gelijknamige .md geschreven).")
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL,
                    help="github.io-basis-URL voor de links (leeg = lokale paden).")
    ap.add_argument("--title", default=DEFAULT_TITLE, help="Paginatitel.")
    args = ap.parse_args()

    docs = os.path.abspath(args.docs)
    if not os.path.isdir(docs):
        print(f"FOUT: docs-map niet gevonden: {docs}", file=sys.stderr)
        return 2
    out = os.path.abspath(args.out) if args.out \
        else os.path.join(docs, "documentenoverzicht.html")

    res = docs_overview.generate(docs, out, base_url=args.base_url, title=args.title)

    print(f"OK: {res['count']} document(en) in {res['versions']} versie-blok(ken).")
    print(f"HTML: {res['html']}")
    print(f"MD  : {res['md']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
