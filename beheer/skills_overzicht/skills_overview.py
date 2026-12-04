#!/usr/bin/env python3
"""
skills_overview.py - HTML-overzicht van de (zelfgebouwde) Claude Code-skills.

Scant de skills-map (standaard %USERPROFILE%\\.claude\\skills) op `*/SKILL.md`,
leest uit de YAML-frontmatter de `name` en `description`, en schrijft een
digiGO-HTML-pagina met per skill een blokje: de naam als `/skill` plus de
toelichting. Als er een bijbehorende tool in `beheer/<naam_met_underscores>/dist/`
staat, worden de .exe's erbij vermeld (modulaire opzet: skill + executable).

Gebruik:
    python skills_overview.py [--skills-dir <map>] [--beheer-dir <map>] [--out <pad.html>]
"""

from __future__ import annotations

import argparse
import datetime
import glob
import html as _html
import os
import re
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

DEFAULT_SKILLS_DIR = os.path.join(os.path.expanduser("~"), ".claude", "skills")
DEFAULT_BEHEER = (r"C:\Users\100289\OneDrive - CROW\Documents\GitHub"
                  r"\NLCSdev\beheer")
DEFAULT_OUT = (r"C:\Users\100289\OneDrive - CROW\Documents\GitHub"
               r"\NLCSdev\docs\beheer\skills-overzicht.html")

# Volgorde van de groepen in het overzicht. Skills zonder (herkende) `group:`
# komen onder "Overig".
GROUP_ORDER = [
    "Agenda's en verslagen",
    "Issues",
    "Expertoverzichten maken",
    "Respecs maken",
    "NLCS-Object",
    "Query's",
    "Changelogs en viewer",
    "Overig",
]
DEFAULT_GROUP = "Overig"


def esc(t) -> str:
    return _html.escape("" if t is None else str(t), quote=True)


def _unquote(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        v = v[1:-1]
    return v.strip()


def parse_frontmatter(path: str) -> dict:
    """Lees name + description uit de YAML-frontmatter (--- ... ---)."""
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    m = re.match(r"^\s*---\s*\n(.*?)\n---\s*\n", text, re.S)
    block = m.group(1) if m else text[:2000]
    out = {}
    for key in ("name", "description", "group"):
        km = re.search(rf"^{key}:\s*(.+?)\s*$", block, re.M)
        if km:
            out[key] = _unquote(km.group(1))
    return out


def find_exes(beheer_dir: str, skill_name: str) -> list:
    """Zoek de .exe's van de bijbehorende beheer-tool (naam met underscores)."""
    tool = skill_name.replace("-", "_")
    dist = os.path.join(beheer_dir, tool, "dist")
    if not os.path.isdir(dist):
        return []
    return sorted(os.path.basename(p) for p in glob.glob(os.path.join(dist, "*.exe")))


_STYLE = """
:root{--yellow:#FFE103;--black:#000;--ink:#1D1D1B;--blue:#009DDB;--grey:#DCDCDC;
      --grey2:#6f6f6f;--card:#fff;--bg:#f4f5f6;}
*{box-sizing:border-box;}
body{font-family:Calibri,"Segoe UI",Arial,sans-serif;margin:0;background:var(--bg);
     color:var(--ink);}
.site-header{background:var(--black);border-bottom:6px solid var(--yellow);
    padding:18px 30px;display:flex;align-items:center;gap:16px;flex-wrap:wrap;}
.mark{display:inline-block;background:#000;border:2px solid #fff;border-radius:999px;
    padding:3px 14px;font-weight:800;font-size:1.15rem;color:#fff;}
.mark .go{color:var(--yellow);}
.site-header h1{color:#fff;font-size:1.3rem;font-weight:600;margin:0;}
.wrap{max-width:1100px;margin:0 auto;padding:26px 30px 56px;}
.info{color:var(--grey2);margin:0 0 22px;font-size:.95rem;}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:18px;}
.card{background:var(--card);border:1px solid var(--grey);border-radius:8px;
    border-top:4px solid var(--yellow);padding:16px 18px 18px;display:flex;
    flex-direction:column;}
.cmd{display:inline-block;align-self:flex-start;background:var(--yellow);color:#000;
    font-family:Consolas,"Courier New",monospace;font-weight:700;font-size:1rem;
    border-radius:6px;padding:4px 12px;margin:0 0 10px;}
.desc{margin:0;font-size:.95rem;line-height:1.5;}
.exe{margin:12px 0 0;padding-top:10px;border-top:1px dashed var(--grey);
    font-size:.8rem;color:var(--grey2);}
.exe b{color:var(--ink);font-weight:700;}
.exe code{font-family:Consolas,monospace;background:#f0f0f0;border-radius:3px;
    padding:1px 6px;}
.empty{color:var(--grey2);font-style:italic;}
.group{margin:0 0 10px;padding:0 0 6px;border-bottom:3px solid var(--yellow);
    font-size:1.15rem;font-weight:800;color:var(--ink);display:flex;
    align-items:baseline;gap:10px;}
.group .count{font-size:.8rem;font-weight:600;color:var(--grey2);}
.group-block{margin:0 0 34px;}
.site-footer{border-top:4px solid var(--yellow);background:var(--black);color:#cfcfcf;
    padding:14px 30px;font-size:.82rem;}
.site-footer b{color:var(--yellow);}
"""


def _card_html(s: dict) -> str:
    name = s.get("name", "?")
    desc = s.get("description", "")
    exes = s.get("exes", [])
    exe_html = ""
    if exes:
        codes = " ".join(f"<code>{esc(e)}</code>" for e in exes)
        exe_html = f'<div class="exe"><b>Executable:</b> {codes}</div>'
    desc_html = esc(desc) if desc else '<span class="empty">(geen beschrijving)</span>'
    return ('<div class="card">'
            f'<span class="cmd">/{esc(name)}</span>'
            f'<p class="desc">{desc_html}</p>'
            f'{exe_html}</div>')


def _group_of(s: dict) -> str:
    g = (s.get("group") or "").strip()
    return g if g in GROUP_ORDER else DEFAULT_GROUP


def build_html(skills: list, generated: str) -> str:
    # Groepeer op group; binnen een groep alfabetisch op naam.
    by_group = {}
    for s in skills:
        by_group.setdefault(_group_of(s), []).append(s)

    blocks = []
    for group in GROUP_ORDER:
        items = sorted(by_group.get(group, []), key=lambda x: x.get("name", "").casefold())
        if not items:
            continue
        cards = "".join(_card_html(s) for s in items)
        blocks.append(
            '<section class="group-block">'
            f'<h2 class="group">{esc(group)}'
            f'<span class="count">{len(items)} skill(s)</span></h2>'
            f'<div class="grid">{cards}</div>'
            '</section>')
    body = "".join(blocks) if blocks else '<p class="empty">Geen skills gevonden.</p>'

    return f"""<!DOCTYPE html>
<html lang="nl"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>NLCS-skills overzicht</title><style>{_STYLE}</style></head>
<body>
<header class="site-header">
  <span class="mark">digi<span class="go">GO</span></span>
  <h1>NLCS-skills — overzicht</h1>
</header>
<div class="wrap">
  <p class="info">{len(skills)} skill(s) · gegenereerd op {esc(generated)}. Roep een
  skill aan met de getoonde <b>/naam</b>. Skills zijn modulair opgezet: elke skill
  heeft een SKILL.md (instructies) en meestal een kleine standalone executable in
  <code>beheer/</code>.</p>
  {body}
</div>
<footer class="site-footer"><b>digiGO</b> · NLCS skills-overzicht</footer>
</body></html>"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skills-dir", default=DEFAULT_SKILLS_DIR)
    ap.add_argument("--beheer-dir", default=DEFAULT_BEHEER)
    ap.add_argument("--out", default=DEFAULT_OUT)
    args = ap.parse_args()

    if not os.path.isdir(args.skills_dir):
        print(f"FOUT: skills-map niet gevonden: {args.skills_dir}")
        return 2

    skills = []
    for entry in sorted(os.listdir(args.skills_dir), key=str.casefold):
        md = os.path.join(args.skills_dir, entry, "SKILL.md")
        if not os.path.isfile(md):
            continue
        fm = parse_frontmatter(md)
        name = fm.get("name") or entry
        skills.append({
            "name": name,
            "description": fm.get("description", ""),
            "group": fm.get("group", ""),
            "exes": find_exes(args.beheer_dir, name),
        })

    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    generated = datetime.date.today().isoformat()
    with open(out, "w", encoding="utf-8") as f:
        f.write(build_html(skills, generated))

    print(f"OK: {len(skills)} skill(s) in het overzicht.")
    for group in GROUP_ORDER:
        items = sorted((s for s in skills if _group_of(s) == group),
                       key=lambda x: x.get("name", "").casefold())
        if not items:
            continue
        print(f"  [{group}]")
        for s in items:
            exe = (" [" + ", ".join(s["exes"]) + "]") if s["exes"] else ""
            print(f"    /{s['name']}{exe}")
    print(f"HTML: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
