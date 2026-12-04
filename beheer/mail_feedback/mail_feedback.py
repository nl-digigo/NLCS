#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mail_feedback - zet feedback-punten (door Claude uit een mail gehaald) om naar een
GitHub-klare Markdown met per punt: een letterlijke quote, een leeg Antwoord-veld en
een afvinkbaar GitHub-actieblok.

Werkverdeling (modulair): CLAUDE leest de geplakte mail, splitst 'm in punten met
LETTERLIJKE quotes (groepen zoals 'Lage risico'/'Hoge risico' behouden, een lange
sub-lijst = EEN punt), en schrijft dat als JSON. DEZE TOOL rendert die JSON
deterministisch naar .md (nummering, blockquote, lege velden, checkbox).

Invoer-JSON (UTF-8):
{
  "titel":     "Feedback acceptatieversie NLCS 5.2",      # verplicht
  "bron":      "E-mail van <afzender>, <datum>",          # optioneel
  "inleiding": "optionele introtekst (platte tekst)",     # optioneel
  "slot":      "optionele slottekst",                     # optioneel
  "groepen": [                                            # verplicht, >=1
    {
      "naam":   "Lage risico",                            # verplicht
      "prefix": "L",                                      # optioneel (anders 1e letter)
      "punten": [
        { "titel": "Korte omschrijving",                  # optioneel
          "quote": "LETTERLIJKE tekst uit de mail\n(mag meerdere regels/sub-bullets)" }
      ]
    }
  ]
}

Gebruik:
  Mail-Feedback.exe build --json "<pad>\feedback.json" [--out "<pad>.md"] [--title "..."]
                          [--no-github] [--owner nl-digigo] [--repo NLCS]

Standaard opent de tool na het bouwen een VOORGEVULDE GitHub 'new issue'-pagina
(nl-digigo/NLCS): de titel in de URL en de volledige inhoud op het klembord (of in de
URL als die kort genoeg is). Met --no-github gebeurt dat niet. Zonder --out schrijft hij
%TEMP%/nlcs-mailfeedback/mail-feedback-<slug>.md (overschrijfbaar). Stdlib-only.
"""
import argparse
import json
import os
import re
import sys
import tempfile
import urllib.parse
import webbrowser

# GitHub-doel voor het standaard openen van een voorgevulde 'new issue'-pagina.
DEFAULT_OWNER = "nl-digigo"
DEFAULT_REPO = "NLCS"
# Boven deze (url-encoded) lengte vullen we de body niet in de URL maar via het
# klembord (GitHub/browser kappen een te lange URL-body af).
GITHUB_URL_BODY_LIMIT = 6500
WORKDIR = os.path.join(tempfile.gettempdir(), "nlcs-mailfeedback")


def _slug(text: str) -> str:
    s = (text or "feedback").lower()
    s = s.replace("ë", "e").replace("é", "e").replace("è", "e")
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "feedback"


def default_repo_root() -> str:
    if getattr(sys, "frozen", False):
        start = os.path.dirname(os.path.abspath(sys.executable))
    else:
        start = os.path.dirname(os.path.abspath(__file__))
    d = start
    for _ in range(8):
        if os.path.isdir(os.path.join(d, "docs")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return start


def _blockquote(text: str) -> str:
    """Elke regel van de letterlijke quote prefixen met '> ' (lege regel -> '>')."""
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = []
    for ln in lines:
        ln = ln.rstrip()
        out.append("> " + ln if ln else ">")
    return "\n".join(out) if out else "> "


def _group_prefix(group: dict, used: set) -> str:
    pref = (group.get("prefix") or "").strip()
    if not pref:
        name = (group.get("naam") or "").strip()
        m = re.search(r"[A-Za-z0-9]", name)
        pref = (m.group(0).upper() if m else "P")
    base = pref
    i = 2
    while pref in used:
        pref = f"{base}{i}"
        i += 1
    used.add(pref)
    return pref


def build_markdown(data: dict) -> str:
    titel = (data.get("titel") or "Feedback").strip()
    bron = (data.get("bron") or "").strip()
    inleiding = (data.get("inleiding") or "").strip()
    slot = (data.get("slot") or "").strip()
    groepen = data.get("groepen") or []
    if not groepen:
        raise ValueError("JSON bevat geen 'groepen'.")

    parts = [f"# {titel}", ""]
    if bron:
        parts += [f"> **Bron:** {bron}", ""]
    if inleiding:
        parts += [inleiding, ""]

    parts += [
        "> Per punt staat de **letterlijke quote** uit de mail. Vul zelf het "
        "**Antwoord** in en zet onder **Actie (GitHub)** de afvinkbare taken.",
        "",
    ]

    total = 0
    used_prefixes = set()
    for group in groepen:
        naam = (group.get("naam") or "Overig").strip()
        punten = group.get("punten") or []
        pref = _group_prefix(group, used_prefixes)
        parts += [f"## {naam}", ""]
        if not punten:
            parts += ["_(geen punten)_", ""]
            continue
        for n, punt in enumerate(punten, start=1):
            pid = f"{pref}{n}"
            titel_p = (punt.get("titel") or "").strip()
            head = f"### {pid}" + (f" — {titel_p}" if titel_p else "")
            quote = _blockquote(punt.get("quote") or "")
            parts += [
                head,
                "",
                quote,
                "",
                "**Antwoord:** _(vul zelf in)_",
                "",
                "**Actie (GitHub):**",
                "",
                "- [ ] _(vul actie in)_",
                "",
                "---",
                "",
            ]
            total += 1

    if slot:
        parts += [slot, ""]

    parts += [
        f"<!-- {total} punt(en) in {len(groepen)} groep(en), gegenereerd door "
        f"Mail-Feedback.exe -->",
        "",
    ]
    return "\n".join(parts), total


def _issue_body(md: str) -> str:
    """Issue-body = de Markdown zonder de eerste H1 (die wordt de issue-titel)."""
    return re.sub(r"^\#\s.*\r?\n\r?\n", "", md, count=1)


def _set_clipboard(text: str) -> bool:
    """Zet tekst op het Windows-klembord (CF_UNICODETEXT, via ctypes). Best-effort."""
    try:
        import ctypes
        from ctypes import wintypes
        CF_UNICODETEXT = 13
        GMEM_MOVEABLE = 0x0002
        u = ctypes.windll.user32
        k = ctypes.windll.kernel32
        k.GlobalAlloc.restype = wintypes.HGLOBAL
        k.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        k.GlobalLock.restype = wintypes.LPVOID
        k.GlobalLock.argtypes = [wintypes.HGLOBAL]
        k.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        u.OpenClipboard.argtypes = [wintypes.HWND]
        u.SetClipboardData.restype = wintypes.HANDLE
        u.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
        data = text.encode("utf-16-le") + b"\x00\x00"
        if not u.OpenClipboard(None):
            return False
        try:
            u.EmptyClipboard()
            h = k.GlobalAlloc(GMEM_MOVEABLE, len(data))
            if not h:
                return False
            ptr = k.GlobalLock(h)
            ctypes.memmove(ptr, data, len(data))
            k.GlobalUnlock(h)
            if not u.SetClipboardData(CF_UNICODETEXT, h):
                return False
            return True
        finally:
            u.CloseClipboard()
    except Exception:
        return False


def open_github_issue(data: dict, md: str, owner: str, repo: str) -> None:
    """Open de voorgevulde 'new issue'-pagina. Titel altijd in de URL; de body in de
    URL als die kort genoeg is, anders op het klembord om te plakken."""
    title = (data.get("titel") or "Feedback").strip()
    body = _issue_body(md)
    base = f"https://github.com/{owner}/{repo}/issues/new"
    clip_ok = _set_clipboard(body)
    enc_body = urllib.parse.quote(body, safe="")
    enc_title = urllib.parse.quote(title, safe="")
    if len(enc_body) <= GITHUB_URL_BODY_LIMIT:
        url = f"{base}?title={enc_title}&body={enc_body}"
        mode = "titel + volledige inhoud voorgevuld"
    else:
        note = ("De inhoud is te lang om via de URL voor te vullen en staat "
                + ("op je KLEMBORD" if clip_ok else "in het .md-bestand") +
                ". Plak die hier"
                + (" (Ctrl+V)" if clip_ok else "") +
                ", voeg milestone + label toe en dien in.")
        url = f"{base}?title={enc_title}&body={urllib.parse.quote(note, safe='')}"
        mode = ("titel voorgevuld; inhoud op het klembord"
                if clip_ok else "titel voorgevuld; inhoud staat in het .md-bestand")
    try:
        webbrowser.open(url)
        opened = True
    except Exception:
        opened = False
    print(f"\nGitHub: nieuwe-issue-pagina van {owner}/{repo} "
          f"{'geopend' if opened else 'kon niet automatisch openen'} ({mode}).")
    if clip_ok:
        print("        De volledige issue-inhoud staat op je klembord (Ctrl+V).")
    print("        Voeg in GitHub milestone + label toe en klik 'Submit new issue'.")
    if not opened:
        print(f"        Open handmatig: {url}")


def cmd_build(args) -> int:
    if not os.path.isfile(args.json):
        print(f"FOUT: JSON niet gevonden: {args.json}", file=sys.stderr)
        return 2
    with open(args.json, encoding="utf-8-sig") as f:
        data = json.load(f)
    if args.title:
        data["titel"] = args.title

    md, total = build_markdown(data)

    out = args.out
    if not out:
        slug = _slug(data.get("titel"))
        out = os.path.join(WORKDIR, f"mail-feedback-{slug}.md")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(md)
    print(f"OK: {total} punt(en) -> {out}")

    if not args.no_github:
        open_github_issue(data, md, args.owner, args.repo)
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(
        description="Feedback-punten (JSON) -> GitHub-klare Markdown.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("build", help="Bouw de Markdown uit een feedback-JSON en open "
                                     "standaard een voorgevulde GitHub-issue.")
    p.add_argument("--json", required=True, help="Pad naar de feedback-JSON.")
    p.add_argument("--out", default=None, help="Uitvoer-.md (default "
                                               "%TEMP%/nlcs-mailfeedback/mail-feedback-<slug>.md).")
    p.add_argument("--title", default=None, help="Titel overschrijven.")
    p.add_argument("--no-github", action="store_true",
                   help="Open GEEN GitHub-issue; schrijf alleen de .md.")
    p.add_argument("--owner", default=DEFAULT_OWNER,
                   help=f"GitHub-owner (default {DEFAULT_OWNER}).")
    p.add_argument("--repo", default=DEFAULT_REPO,
                   help=f"GitHub-repo (default {DEFAULT_REPO}).")
    p.set_defaults(func=cmd_build)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
