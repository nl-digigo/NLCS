#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""issue_new.py - open een voorgevulde GitHub 'new issue'-pagina.

Bouwt de .../issues/new-URL met titel (+ optioneel body/labels/milestone) voor een
repo (standaard nl-digigo/NLCS), zet de volledige body op het Windows-klembord en opent
de pagina in de browser. De gebruiker voegt alleen nog milestone/label toe (indien niet
meegegeven) en klikt op 'Submit new issue'.

De issue wordt dus NIET automatisch ingediend; dat doet de gebruiker in de browser.

Gebruik:
  python -I issue_new.py --title "..." --body-file "<pad.md>" \
      [--repo nl-digigo/NLCS] [--label bug,data] [--milestone "6.0"]
  (of --body "korte tekst" i.p.v. --body-file)
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import urllib.parse
import webbrowser

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

DEFAULT_REPO = "nl-digigo/NLCS"
# GitHub kapt zelf af, maar een URL boven ~8 KB wordt door browsers/servers geweigerd;
# dan openen we de kale pagina en vertrouwen we op het klembord.
MAX_URL = 8000


def _set_clipboard(text: str) -> bool:
    """Zet text op het Windows-klembord via PowerShell (UTF-8-veilig)."""
    try:
        with tempfile.NamedTemporaryFile(
                "w", suffix=".txt", encoding="utf-8", delete=False) as tf:
            tf.write(text)
            tmp = tf.name
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 f"Get-Content -Raw -Encoding UTF8 '{tmp}' | Set-Clipboard"],
                check=True, capture_output=True)
            return True
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
    except Exception:
        return False


def build_url(repo: str, title: str, body: str, labels: str, milestone: str) -> str:
    base = f"https://github.com/{repo.strip('/')}/issues/new"
    params = {}
    if title:
        params["title"] = title
    if body:
        params["body"] = body
    if labels:
        params["labels"] = labels
    if milestone:
        params["milestone"] = milestone
    return base + ("?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
                   if params else "")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--title", required=True, help="Titel van de issue.")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--body-file", help="Pad naar een bestand met de body (Markdown).")
    g.add_argument("--body", default="", help="Body als tekst (voor korte issues).")
    ap.add_argument("--repo", default=DEFAULT_REPO,
                    help=f"owner/repo (standaard {DEFAULT_REPO}).")
    ap.add_argument("--label", default="",
                    help="Komma-gescheiden labelnamen (exact, bestaand).")
    ap.add_argument("--milestone", default="",
                    help="Milestone-titel of -nummer (exact, bestaand).")
    ap.add_argument("--no-open", action="store_true",
                    help="Alleen URL tonen + klembord vullen, niet openen.")
    args = ap.parse_args()

    body = args.body
    if args.body_file:
        if not os.path.isfile(args.body_file):
            print(f"FOUT: body-bestand niet gevonden: {args.body_file}")
            return 2
        with open(args.body_file, encoding="utf-8-sig") as f:
            body = f.read()

    url = build_url(args.repo, args.title, body, args.label, args.milestone)
    clip_ok = _set_clipboard(body) if body else False

    if len(url) > MAX_URL:
        url = build_url(args.repo, args.title, "", args.label, args.milestone)
        print(f"LET OP: body te lang voor de URL ({MAX_URL}+); "
              "titel staat voorgevuld, plak de body zelf uit het klembord.")

    print(f"Repo:      {args.repo}")
    print(f"Titel:     {args.title}")
    print(f"Body:      {'op klembord' if clip_ok else ('(geen)' if not body else 'kon klembord niet zetten')}")
    if args.label:
        print(f"Labels:    {args.label}")
    if args.milestone:
        print(f"Milestone: {args.milestone}")
    print(f"URL-lengte {len(url)}")

    if args.no_open:
        print(url)
        return 0
    webbrowser.open(url)
    print("Pagina geopend. Voeg indien nodig milestone/label toe en klik 'Submit new issue'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
