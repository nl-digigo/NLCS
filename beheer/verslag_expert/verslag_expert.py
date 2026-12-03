#!/usr/bin/env python3
"""
verslag_expert.py - Verslag NLCS-expertcommissie in digiGO-huisstijl -> PDF.

Zelfde opmaak als de agenda (digiGO-logo, titel + lijn, tabel
Nummer/Onderwerp/Bijlage, rechterkolom Datum/Locatie/Tijd/Verslag door,
skyline-footer), maar de titel is "Verslag" en onder elk agendapunt staat een
EXTRA tabelregel met het verslag. Punten die issues uit een issue-samenvatting
bespreken krijgen PER ISSUE een eigen verslagregel. De verslagtekst wordt door de
gebruiker aangeleverd (via het verslag-JSON); dit script rendert alleen.

De layout loopt over meerdere pagina's als het verslag lang is.

Verslag-JSON (--verslag):
  {
    "meta": {"datum": "10 september 2026", "tijd": "11:00 - 12:00 u",
             "locatie": "online", "verslag": "Elisabeth de Vries",
             "betreft": "Expertcommissie NLCS", "titel": "Verslag"},
    "rijen": [
      {"onderwerp": "Opening en mededelingen", "verslag": "..."},
      {"onderwerp": "Prioritering issues 6.0",
       "bijlagen": [{"tekst": "Issue-samenvatting Lijnen", "href": "...html"}],
       "verslag": "algemene bespreking ...",
       "issues": [
         {"number": 456, "title": "...", "url": "https://github.com/...",
          "verslag": "besluit over issue 456 ..."}
       ]}
    ]
  }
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
    "titel": "Verslag",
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
body { font-family: Calibri, "Segoe UI", Arial, sans-serif; color: #000; font-size: 11pt;
       padding: 14mm 20mm 42mm 20mm; }
.top { position: relative; }
.logo { display: block; height: 15mm; margin: 0 0 13mm; }
h1.title { font-size: 20pt; font-weight: 700; margin: 0 0 6pt; line-height: 1.1; width: 124mm; }
.rule { border: none; border-top: 1pt solid #000; margin: 0 0 6pt; width: 124mm; }
.betreft { margin: 0 0 6mm; width: 124mm; }
.betreft .lbl { font-size: 9pt; font-weight: 700; display: block; margin-bottom: .3mm; }
.betreft .val { font-size: 11pt; }
.aside { position: absolute; right: 0; top: 28mm; width: 46mm; }
.aside .field { margin: 0 0 5mm; }
.aside .field .lbl { font-size: 9pt; font-weight: 700; display: block; margin-bottom: .3mm; }
.aside .field .val { font-size: 11pt; }
table.v { width: 124mm; border-collapse: collapse; }
table.v thead { display: table-header-group; }
table.v th, table.v td { border: .5pt solid #000; padding: 1.4mm 1.9mm;
    vertical-align: top; text-align: left; font-size: 11pt; font-weight: 400; }
th.c-nr, td.c-nr { width: 17mm; }
th.c-bijlage, td.c-bijlage { width: 43mm; }
.bijlage-item { margin: 0 0 2mm; }
.bijlage-item:last-child { margin-bottom: 0; }
tr.vrow td { background: #fbfbf0; }
.v-label { font-size: 9pt; font-weight: 700; display: block; margin-bottom: .8mm; }
.v-label a { color: #0563C1; }
.v-text { font-size: 11pt; white-space: pre-wrap; line-height: 1.35; }
.v-empty { color: #9a9a9a; font-style: italic; }
a { color: #0563C1; text-decoration: underline; }
.skyline { position: fixed; left: 0; bottom: 0; width: 210mm; line-height: 0; }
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


def _v_text(txt) -> str:
    txt = (txt or "").strip()
    if not txt:
        return '<div class="v-text v-empty">(nog in te vullen)</div>'
    return f'<div class="v-text">{esc(txt)}</div>'


def _vrow(label_html: str, verslag) -> str:
    return (f'<tr class="vrow"><td class="c-nr"></td>'
            f'<td colspan="2"><span class="v-label">{label_html}</span>'
            f'{_v_text(verslag)}</td></tr>')


def build_html(meta: dict, rijen: list) -> str:
    rows = []
    for i, r in enumerate(rijen, 1):
        onderwerp = esc(r.get("onderwerp", "")).replace("\n", "<br>")
        rows.append(
            "<tr>"
            f'<td class="c-nr">{i}.</td>'
            f'<td>{onderwerp}</td>'
            f'<td class="c-bijlage">{_bijlagen_html(r.get("bijlagen"))}</td>'
            "</tr>")
        issues = r.get("issues") or []
        # Algemene verslagregel voor het punt (ook als er issues zijn, indien ingevuld).
        if r.get("verslag") or not issues:
            rows.append(_vrow("Verslag", r.get("verslag")))
        # Per issue een eigen verslagregel.
        for it in issues:
            nummer = esc(it.get("number"))
            titel = esc(it.get("title", ""))
            url = it.get("url")
            ref = f"#{nummer} — {titel}" if titel else f"#{nummer}"
            label = (f'<a href="{esc(url)}" target="_blank" rel="noopener">{ref}</a>'
                     if url else ref)
            rows.append(_vrow(label, it.get("verslag")))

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
<title>{esc(meta.get('titel', 'Verslag'))} {esc(meta.get('betreft', ''))}</title>
<style>{_STYLE}</style></head>
<body>
<div class="top">
  <img class="logo" src="{_data_uri(LOGO)}" alt="digiGO">
  <h1 class="title">{esc(meta.get('titel', 'Verslag'))}</h1>
  <hr class="rule">
  <div class="betreft"><span class="lbl">Betreft</span>
    <span class="val">{esc(meta.get('betreft', ''))}</span></div>
  <div class="aside">{aside}</div>
</div>
<table class="v">
  <thead><tr>
    <th class="c-nr">Nummer</th>
    <th>Onderwerp</th>
    <th class="c-bijlage">Bijlage</th>
  </tr></thead>
  <tbody>
    {''.join(rows)}
  </tbody>
</table>
<div class="skyline"><img src="{_data_uri(SKYLINE)}" alt=""></div>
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
    prof = tempfile.mkdtemp(prefix="verslag-chrome-")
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
    ap.add_argument("--verslag", required=True, help="JSON met 'rijen' (+ 'meta').")
    ap.add_argument("--out", required=True, help="Pad van de PDF (of HTML bij --html-only).")
    ap.add_argument("--html-only", action="store_true", help="Alleen HTML, geen PDF.")
    for k in ("titel", "betreft", "datum", "tijd", "locatie", "verslag_door"):
        ap.add_argument(f"--{k}", default=None)
    args = ap.parse_args()

    if not os.path.isfile(args.verslag):
        print(f"FOUT: verslag-JSON niet gevonden: {args.verslag}")
        return 2
    with open(args.verslag, encoding="utf-8-sig") as f:
        data = json.load(f)
    rijen = data.get("rijen", [])
    if not rijen:
        print("FOUT: geen 'rijen' in de verslag-JSON.")
        return 2

    meta = dict(DEFAULT_META)
    meta.update({k: v for k, v in (data.get("meta") or {}).items() if v is not None})
    cli = {"titel": args.titel, "betreft": args.betreft, "datum": args.datum,
           "tijd": args.tijd, "locatie": args.locatie, "verslag": args.verslag_door}
    for k, v in cli.items():
        if v is not None:
            meta[k] = v

    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    html = build_html(meta, rijen)

    n_pts = len(rijen)
    n_issues = sum(len(r.get("issues") or []) for r in rijen)

    if args.html_only:
        if not out.lower().endswith((".html", ".htm")):
            out += ".html"
        with open(out, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"OK: verslag ({n_pts} punt(en), {n_issues} issue-regel(s)).")
        print(f"HTML: {out}")
        return 0

    if not out.lower().endswith(".pdf"):
        out += ".pdf"
    html_path = os.path.splitext(out)[0] + ".html"
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)
    ok = html_to_pdf(html_path, out)
    print(f"OK: verslag ({n_pts} punt(en), {n_issues} issue-regel(s)).")
    print(f"HTML: {html_path}")
    if ok:
        print(f"PDF:  {out}")
    else:
        print("PDF:  (niet gemaakt - open de HTML en print naar PDF)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
