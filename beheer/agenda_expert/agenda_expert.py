#!/usr/bin/env python3
"""
agenda_expert.py - Agenda NLCS-expertcommissie in digiGO-huisstijl -> PDF.

Bouwt een vergaderagenda die de digiGO-agendasjabloon nabootst: digiGO-logo +
tagline bovenaan, grote titel "Agenda" met lijn, "Betreft", een tabel
(Nummer | Onderwerp | Bijlage), een rechterkolom met Datum/Locatie/Tijd/Verslag
door, en de gele skyline-footer. De agendapunten komen uit een JSON-bestand; een
issue-samenvatting (uit de skill /issue-samenvatting) wordt als BIJLAGE bij een
agendapunt gelinkt - dit script haalt zelf geen issues op.

De uitvoer is een PDF (HTML -> PDF via headless Chrome/Edge). Met --html-only
wordt alleen de HTML geschreven.

Agenda-JSON (--agenda):
  {
    "meta": {"datum": "10 september 2026", "tijd": "11:00 - 12:00 u",
             "locatie": "online", "verslag": "Elisabeth de Vries",
             "betreft": "Expertcommissie NLCS", "titel": "Agenda"},
    "rijen": [
      {"onderwerp": "Opening en mededelingen"},
      {"onderwerp": "Verslag vorige vergadering", "bijlagen": [{"tekst": "Bijlage 1"}]},
      {"onderwerp": "Prioritering issues backlog 6.0",
       "bijlagen": [{"tekst": "Issue-samenvatting Lijnen", "href": "issue-samenvatting-....html"}]},
      {"onderwerp": "Wvttk"}
    ]
  }
CLI-argumenten (--datum/--tijd/--locatie/--verslag/--betreft/--titel) overschrijven
de meta uit de JSON.
"""

from __future__ import annotations

import argparse
import base64
import html as _html
import json
import os
import subprocess
import sys
import tempfile

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

def _res(name: str) -> str:
    """Pad naar een meegeleverd bestand (werkt als script én als PyInstaller-exe)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


LOGO = _res("digigo-logo.png")
SKYLINE = _res("digigo-skyline.png")
WORKDIR = os.path.join(tempfile.gettempdir(), "nlcs-issues")
DEFAULT_OUTPUT_DIR = (r"C:\Users\100289\OneDrive - CROW\Documents\GitHub"
                      r"\NLCSdev\docs\changelog\expertcommissie")

DEFAULT_META = {
    "titel": "Agenda",
    "betreft": "Expertcommissie NLCS",
    "datum": "",
    "tijd": "",
    "locatie": "online",
    "verslag": "Elisabeth de Vries",
}


def esc(t) -> str:
    return _html.escape("" if t is None else str(t), quote=True)


def _data_uri(path: str) -> str:
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    return f"data:image/png;base64,{b64}"


_STYLE = """
@page { size: A4 portrait; margin: 0; }
* { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
html, body { margin: 0; padding: 0; }
body { font-family: Calibri, "Segoe UI", Arial, sans-serif; color: #000; font-size: 11pt; }
.page { position: relative; width: 210mm; min-height: 297mm; }
/* logo in de header (12,5 mm van boven, 20 mm van links) */
.logo { position: absolute; left: 20mm; top: 12.5mm; height: 15mm; }
/* hoofdinhoud: titel, lijn, betreft, tabel - breedte 124 mm */
.main { position: absolute; left: 20mm; top: 43.5mm; width: 124mm; }
h1.title { font-size: 20pt; font-weight: 700; margin: 0 0 6pt; line-height: 1.1; }
.rule { border: none; border-top: 1pt solid #000; margin: 0 0 6pt; }
.betreft { margin: 0 0 6mm; }
.betreft .lbl { font-size: 9pt; font-weight: 700; display: block; margin-bottom: .3mm; }
.betreft .val { font-size: 11pt; }
table.agenda { width: 124mm; border-collapse: collapse; }
table.agenda th, table.agenda td { border: .5pt solid #000; padding: 1.4mm 1.9mm;
    vertical-align: top; text-align: left; font-size: 11pt; font-weight: 400; }
table.agenda th.c-nr, table.agenda td.c-nr { width: 17mm; }
table.agenda th.c-bijlage, table.agenda td.c-bijlage { width: 43mm; }
.bijlage-item { margin: 0 0 2mm; }
.bijlage-item:last-child { margin-bottom: 0; }
a { color: #0563C1; text-decoration: underline; }
/* Datum/Locatie/Tijd/Verslag door in de rechtermarge */
.aside { position: absolute; left: 146mm; top: 43.5mm; width: 50mm; }
.aside .field { margin: 0 0 5mm; }
.aside .field .lbl { font-size: 9pt; font-weight: 700; display: block; margin-bottom: .3mm; }
.aside .field .val { font-size: 11pt; }
/* skyline in de footer, full-bleed onderaan */
.skyline { position: absolute; left: 0; right: 0; bottom: 0; width: 210mm; line-height: 0; }
.skyline img { width: 100%; display: block; }
"""


def _bijlagen_html(bijlagen) -> str:
    if not bijlagen:
        return ""
    out = []
    for b in bijlagen:
        if not isinstance(b, dict):
            b = {"tekst": str(b)}
        tekst = esc(b.get("tekst", "")).replace("\n", "<br>")
        href = b.get("href")
        if href:
            out.append(f'<div class="bijlage-item">'
                       f'<a href="{esc(href)}" target="_blank" rel="noopener">{tekst}</a></div>')
        else:
            out.append(f'<div class="bijlage-item">{tekst}</div>')
    return "".join(out)


def build_html(meta: dict, rijen: list) -> str:
    rows_html = []
    for i, r in enumerate(rijen, 1):
        onderwerp = esc(r.get("onderwerp", "")).replace("\n", "<br>")
        rows_html.append(
            "<tr>"
            f'<td class="c-nr">{i}.</td>'
            f'<td class="c-onderwerp">{onderwerp}</td>'
            f'<td class="c-bijlage">{_bijlagen_html(r.get("bijlagen"))}</td>'
            "</tr>")

    def field(label, value):
        value = esc(value).replace("\n", "<br>")
        return (f'<div class="field"><span class="lbl">{esc(label)}</span>'
                f'<span class="val">{value}</span></div>') if value else ""

    aside = "".join([
        field("Datum", meta.get("datum", "")),
        field("Locatie", meta.get("locatie", "")),
        field("Tijd", meta.get("tijd", "")),
        field("Verslag door", meta.get("verslag", "")),
    ])

    return f"""<!DOCTYPE html>
<html lang="nl"><head><meta charset="UTF-8">
<title>{esc(meta.get('titel', 'Agenda'))} {esc(meta.get('betreft', ''))}</title>
<style>{_STYLE}</style></head>
<body>
<div class="page">
  <img class="logo" src="{_data_uri(LOGO)}" alt="digiGO">
  <div class="main">
    <h1 class="title">{esc(meta.get('titel', 'Agenda'))}</h1>
    <hr class="rule">
    <div class="betreft"><span class="lbl">Betreft</span>
      <span class="val">{esc(meta.get('betreft', ''))}</span></div>
    <table class="agenda">
      <thead><tr>
        <th class="c-nr">Nummer</th>
        <th class="c-onderwerp">Onderwerp</th>
        <th class="c-bijlage">Bijlage</th>
      </tr></thead>
      <tbody>
        {''.join(rows_html)}
      </tbody>
    </table>
  </div>
  <div class="aside">{aside}</div>
  <div class="skyline"><img src="{_data_uri(SKYLINE)}" alt=""></div>
</div>
</body></html>"""


def _find_chrome() -> str | None:
    cands = [
        os.environ.get("CHROME_PATH"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def html_to_pdf(html_path: str, pdf_path: str) -> bool:
    chrome = _find_chrome()
    if not chrome:
        print("WAARSCHUWING: geen Chrome/Edge gevonden; alleen HTML geschreven.")
        return False
    url = "file:///" + os.path.abspath(html_path).replace("\\", "/")
    prof = tempfile.mkdtemp(prefix="agenda-chrome-")
    cmd = [chrome, "--headless=new", "--disable-gpu", "--no-sandbox",
           f"--user-data-dir={prof}",
           "--no-pdf-header-footer", "--print-to-pdf-no-header-footer",
           "--run-all-compositor-stages-before-draw", "--virtual-time-budget=5000",
           f"--print-to-pdf={os.path.abspath(pdf_path)}", url]
    try:
        subprocess.run(cmd, check=True, timeout=120,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print(f"WAARSCHUWING: PDF-conversie mislukt ({e}); alleen HTML geschreven.")
        return False
    return os.path.isfile(pdf_path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--agenda", required=True, help="JSON met 'rijen' (+ optioneel 'meta').")
    ap.add_argument("--out", required=True, help="Pad van de PDF (of HTML bij --html-only).")
    ap.add_argument("--html-only", action="store_true", help="Alleen HTML, geen PDF.")
    for k in ("titel", "betreft", "datum", "tijd", "locatie", "verslag"):
        ap.add_argument(f"--{k}", default=None)
    args = ap.parse_args()

    if not os.path.isfile(args.agenda):
        print(f"FOUT: agenda-JSON niet gevonden: {args.agenda}")
        return 2
    with open(args.agenda, encoding="utf-8-sig") as f:
        data = json.load(f)
    rijen = data.get("rijen", [])
    if not rijen:
        print("FOUT: geen 'rijen' in de agenda-JSON.")
        return 2

    meta = dict(DEFAULT_META)
    meta.update({k: v for k, v in (data.get("meta") or {}).items() if v is not None})
    for k in ("titel", "betreft", "datum", "tijd", "locatie", "verslag"):
        v = getattr(args, k)
        if v is not None:
            meta[k] = v

    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    html = build_html(meta, rijen)

    if args.html_only:
        if not out.lower().endswith((".html", ".htm")):
            out += ".html"
        with open(out, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"OK: agenda ({len(rijen)} punt(en)).")
        print(f"HTML: {out}")
        return 0

    if not out.lower().endswith(".pdf"):
        out += ".pdf"
    html_path = os.path.splitext(out)[0] + ".html"
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)
    ok = html_to_pdf(html_path, out)
    print(f"OK: agenda ({len(rijen)} punt(en)).")
    print(f"HTML: {html_path}")
    if ok:
        print(f"PDF:  {out}")
    else:
        print("PDF:  (niet gemaakt - open de HTML en print naar PDF)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
