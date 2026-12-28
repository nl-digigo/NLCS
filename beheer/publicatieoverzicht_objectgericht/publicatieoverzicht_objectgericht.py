#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""publicatieoverzicht_objectgericht — publicatie-overzicht van de NLCS-objectstandaard.

Lijst de gepubliceerde **objectgericht-pagina's uit de changelog** — de mappen
`docs/changelog/RI-objectgericht`, `VH-objectgericht` en `objectgericht` — gegroepeerd
**per versie** (nu 5.0), in de digiGO-huisstijl. Dit is een **publicatie-overzicht** (de
objectgericht-tegenhanger van het tekenstandaard-publicatieoverzicht), niet het
documentenoverzicht: het documentenoverzicht (`/documenten-overzicht`) lijst alle
ReSpec-documenten, terwijl deze pagina de objectgericht-changelog-/overzichtspagina's bij
elkaar zet.

Kenmerken:
  * bron = drie vaste objectgericht-mappen binnen `docs/changelog/`;
  * pagina's ZONDER versie-token in pad/naam (bv. `VH-objectgericht/index.html`) komen
    onder de **standaardversie** (`--default-version`, standaard 5.0);
  * **reviewversies** (`reviewversie*`-mappen) worden overgeslagen.

Herbruikt de engine `docs_overview` (uit `beheer/objectentabellen_changelog`) voor de
pagina-records en de HTML/Markdown-opbouw, zodat de uitvoer consistent is.

CLI:
    publicatieoverzicht_objectgericht.py [--docs <docs-map>] [--out <uitvoer.html>]
        [--base-url <github.io-basis>] [--title "..."] [--default-version 5.0]
"""
import argparse
import os
import sys

# Zustermodules (docs_overview, ot_html, ot_assets) staan in de
# objectentabellen_changelog-tool.
_SIB = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "..", "objectentabellen_changelog")
if os.path.isdir(_SIB):
    sys.path.insert(0, _SIB)

import docs_overview  # noqa: E402

DEFAULT_DOCS = r"C:\Users\100289\OneDrive - CROW\Documents\GitHub\NLCSdev\docs"
DEFAULT_BASE_URL = "https://nl-digigo.github.io/NLCS/"
DEFAULT_TITLE = "Publicatie-overzicht NLCS Objectgericht"
DEFAULT_VERSION = "5.0"

# De objectgericht-mappen binnen docs/changelog die we lijsten.
OBJ_FOLDERS = ["RI-objectgericht", "VH-objectgericht", "objectgericht"]


def _is_reviewversie(rel_posix: str) -> bool:
    """True als een pad-segment een reviewversie is (die laten we weg)."""
    return any(seg.lower().startswith("reviewversie") or seg.lower() == "reviewversies"
               for seg in rel_posix.split("/"))


def collect(docs_root: str, out_file: str, base_url: str,
            default_version: str) -> dict:
    """Scan de drie objectgericht-mappen en bouw het scan-resultaat (zoals
    docs_overview.scan) met versieloze pagina's onder de standaardversie."""
    docs_root = os.path.abspath(docs_root)
    out_dir = os.path.dirname(os.path.abspath(out_file)) or "."
    skip = os.path.abspath(out_file)
    changelog = os.path.join(docs_root, "changelog")
    status_cache: dict = {}

    records = []
    for folder in OBJ_FOLDERS:
        froot = os.path.join(changelog, folder)
        if not os.path.isdir(froot):
            continue
        for dirpath, _dirnames, filenames in os.walk(froot):
            for fn in filenames:
                if not fn.lower().endswith(".html"):
                    continue
                full = os.path.join(dirpath, fn)
                if os.path.abspath(full) == skip:
                    continue
                rel = os.path.relpath(full, docs_root).replace("\\", "/")
                if _is_reviewversie(rel):
                    continue
                rec = docs_overview._doc_entry(
                    full, docs_root, out_dir, status_cache, base_url)
                if not rec["version"]:
                    rec["version"] = docs_overview.normalize_version(default_version)
                records.append(rec)

    by_ver: dict = {}
    for d in records:
        by_ver.setdefault(d["version"], []).append(d)
    for lst in by_ver.values():
        lst.sort(key=docs_overview._doc_sort_key)
    versions = sorted(by_ver.items(),
                      key=lambda kv: docs_overview._version_tuple(kv[0]),
                      reverse=True)
    return {
        "versions": versions,
        "handleidingen": [],
        "total": len(records),
        "source": "changelog (objectgericht)",
    }


def generate(docs_root: str, out_html: str, base_url: str, title: str,
             default_version: str) -> dict:
    data = collect(docs_root, out_html, base_url, default_version)
    out_dir = os.path.dirname(os.path.abspath(out_html)) or "."
    os.makedirs(out_dir, exist_ok=True)
    with open(out_html, "w", encoding="utf-8") as f:
        f.write(docs_overview.build_html(data, title=title))
    out_md = os.path.splitext(out_html)[0] + ".md"
    with open(out_md, "w", encoding="utf-8") as f:
        f.write(docs_overview.build_markdown(data, title=title))
    return {"html": os.path.abspath(out_html), "md": os.path.abspath(out_md),
            "count": data["total"], "versions": len(data["versions"])}


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

    ap = argparse.ArgumentParser(
        description="Publicatie-overzicht van de NLCS-objectstandaard "
                    "(objectgericht-pagina's uit de changelog, per versie).")
    ap.add_argument("--docs", default=DEFAULT_DOCS, help="De docs-map.")
    ap.add_argument("--out", default=None,
                    help="Uitvoer-HTML (standaard "
                         "<docs>/changelog/publicatieoverzicht-objectgericht.html; er "
                         "wordt ook een gelijknamige .md geschreven).")
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL,
                    help="github.io-basis-URL voor de links (leeg = lokale paden).")
    ap.add_argument("--title", default=DEFAULT_TITLE, help="Paginatitel.")
    ap.add_argument("--default-version", default=DEFAULT_VERSION,
                    help="Versie voor pagina's zonder versie-token (standaard 5.0).")
    args = ap.parse_args()

    docs = os.path.abspath(args.docs)
    if not os.path.isdir(docs):
        print(f"FOUT: docs-map niet gevonden: {docs}", file=sys.stderr)
        return 2
    out = os.path.abspath(args.out) if args.out \
        else os.path.join(docs, "changelog", "publicatieoverzicht-objectgericht.html")

    res = generate(docs, out, args.base_url, args.title, args.default_version)
    print(f"OK: {res['count']} pagina('s) in {res['versions']} versie-blok(ken).")
    print(f"HTML: {res['html']}")
    print(f"MD  : {res['md']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
