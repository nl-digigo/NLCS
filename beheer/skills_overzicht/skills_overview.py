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
# Twee niveaus: categorie (`group:`) met daaronder een subgroep (`subgroup:`).
CATEGORY_ORDER = ["Generiek", "NLCS Tekenstandaard", "NLCS Objectgericht", "Overig"]
DEFAULT_CATEGORY = "Overig"

SUBGROUP_ORDER = {
    "Generiek": ["Agenda's en verslagen", "Issues", "Documenten", "Beheer", "Overig"],
    "NLCS Tekenstandaard": ["Query's", "Genereren (.lin/.pat)", "Controles",
                            "Overzichten", "Changelogs en viewer",
                            "Hulpmiddelen expertcommissie", "Overig"],
    "NLCS Objectgericht": ["Query's", "Changelogs en viewer",
                           "Genereren 1e versie Classificatie", "Overig"],
    "Overig": ["Overig"],
}
DEFAULT_SUBGROUP = "Overig"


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
    for key in ("name", "description", "group", "subgroup"):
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
.group-block{margin:0 0 26px;}
.category{margin:0 0 16px;padding:10px 16px;background:var(--black);color:#fff;
    border-left:8px solid var(--yellow);border-radius:4px;font-size:1.35rem;
    font-weight:800;display:flex;align-items:baseline;gap:10px;}
.category .count{font-size:.8rem;font-weight:600;color:var(--yellow);}
.cat-block{margin:0 0 44px;}
.cat-block .group-block{padding-left:6px;}
.site-footer{border-top:4px solid var(--yellow);background:var(--black);color:#cfcfcf;
    padding:14px 30px;font-size:.82rem;}
.site-footer b{color:var(--yellow);}
.catnav{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 22px;}
.catnav a{display:inline-block;text-decoration:none;font-weight:700;font-size:.9rem;
    color:var(--ink);background:#fff;border:1px solid var(--grey);border-radius:999px;
    padding:5px 14px;}
.catnav a:hover{border-color:var(--blue);}
.catnav a.current{background:var(--black);color:#fff;border-color:var(--black);}
a.catcard{text-decoration:none;color:inherit;}
a.catcard:hover{border-top-color:var(--blue);box-shadow:0 2px 10px rgba(0,0,0,.08);}
a.catcard .cmd{background:var(--black);color:#fff;}
a.catcard .more{margin-top:10px;font-size:.82rem;font-weight:700;color:var(--blue);}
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


def _category_of(s: dict) -> str:
    g = (s.get("group") or "").strip()
    return g if g in CATEGORY_ORDER else DEFAULT_CATEGORY


def _subgroup_of(s: dict, category: str) -> str:
    sg = (s.get("subgroup") or "").strip()
    return sg if sg in SUBGROUP_ORDER.get(category, []) else DEFAULT_SUBGROUP


def _ordered_subgroups(category: str, present) -> list:
    """Subgroepen in vaste volgorde, gevolgd door onbekende (alfabetisch)."""
    order = SUBGROUP_ORDER.get(category, [])
    extra = sorted(sg for sg in present if sg not in order)
    return [sg for sg in order if sg in present] + extra


def _slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")
    return s or "overig"


def _page(title: str, info_html: str, body: str, nav_html: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="nl"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title)}</title><style>{_STYLE}</style></head>
<body>
<header class="site-header">
  <span class="mark">digi<span class="go">GO</span></span>
  <h1>{esc(title)}</h1>
</header>
<div class="wrap">
  {nav_html}
  <p class="info">{info_html}</p>
  {body}
</div>
<footer class="site-footer"><b>digiGO</b> · NLCS skills-overzicht</footer>
</body></html>"""


def _category_block(cat: str, subs: dict) -> str:
    """HTML-blok (cat-header + subgroepen + kaarten) voor één categorie."""
    total = sum(len(v) for v in subs.values())
    sub_html = []
    for sg in _ordered_subgroups(cat, subs):
        items = sorted(subs[sg], key=lambda x: x.get("name", "").casefold())
        cards = "".join(_card_html(s) for s in items)
        sub_html.append(
            '<section class="group-block">'
            f'<h3 class="group">{esc(sg)}'
            f'<span class="count">{len(items)} skill(s)</span></h3>'
            f'<div class="grid">{cards}</div>'
            '</section>')
    return ('<section class="cat-block">'
            f'<h2 class="category">{esc(cat)}'
            f'<span class="count">{total} skill(s)</span></h2>'
            + "".join(sub_html) + '</section>')


def _nav(cats_present: list, current: str | None, index_name: str, filenames: dict) -> str:
    links = ['<a href="{}"{}>Alle onderwerpen</a>'.format(
        esc(index_name), ' class="current"' if current is None else "")]
    for cat in cats_present:
        cur = ' class="current"' if cat == current else ""
        links.append(f'<a href="{esc(filenames[cat])}"{cur}>{esc(cat)}</a>')
    return '<nav class="catnav">' + "".join(links) + '</nav>'


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skills-dir", default=DEFAULT_SKILLS_DIR)
    ap.add_argument("--beheer-dir", default=DEFAULT_BEHEER)
    ap.add_argument("--out", default=DEFAULT_OUT,
                    help="pad van de INDEX-pagina; de per-onderwerp-pagina's komen "
                         "ernaast als <stam>-<onderwerp>.html")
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
            "subgroup": fm.get("subgroup", ""),
            "exes": find_exes(args.beheer_dir, name),
        })

    # Groepeer op categorie -> subgroep.
    by_cat: dict = {}
    for s in skills:
        cat = _category_of(s)
        by_cat.setdefault(cat, {}).setdefault(_subgroup_of(s, cat), []).append(s)
    cats_present = [c for c in CATEGORY_ORDER if c in by_cat] + \
                   [c for c in by_cat if c not in CATEGORY_ORDER]

    out = os.path.abspath(args.out)
    out_dir = os.path.dirname(out)
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(out))[0]
    index_name = os.path.basename(out)
    filenames = {cat: f"{stem}-{_slug(cat)}.html" for cat in cats_present}
    generated = datetime.date.today().isoformat()

    # Per hoofdonderwerp (categorie) een eigen HTML.
    written = []
    for cat in cats_present:
        subs = by_cat[cat]
        total = sum(len(v) for v in subs.values())
        nav = _nav(cats_present, cat, index_name, filenames)
        info = (f"{total} skill(s) in <b>{esc(cat)}</b> · gegenereerd op "
                f"{esc(generated)}. Roep een skill aan met de getoonde <b>/naam</b>.")
        page = _page(f"NLCS-skills — {cat}", info, _category_block(cat, subs), nav)
        path = os.path.join(out_dir, filenames[cat])
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        written.append((cat, path, total))

    # Index-pagina met een kaart per hoofdonderwerp.
    cards = []
    for cat in cats_present:
        subs = by_cat[cat]
        total = sum(len(v) for v in subs.values())
        samenvatting = " · ".join(
            f"{esc(sg)} ({len(subs[sg])})" for sg in _ordered_subgroups(cat, subs))
        cards.append(
            f'<a class="card catcard" href="{esc(filenames[cat])}">'
            f'<span class="cmd">{esc(cat)}</span>'
            f'<p class="desc">{total} skill(s) · {samenvatting}</p>'
            f'<div class="more">Bekijk de {esc(cat)}-skills &rarr;</div></a>')
    body = (f'<div class="grid">{"".join(cards)}</div>' if cards
            else '<p class="empty">Geen skills gevonden.</p>')
    info = (f"{len(skills)} skill(s) over {len(cats_present)} hoofdonderwerp(en) · "
            f"gegenereerd op {esc(generated)}. Kies een onderwerp voor de bijbehorende "
            f"skills. Elke skill heeft een SKILL.md en meestal een kleine executable in "
            f"<code>beheer/</code>.")
    with open(out, "w", encoding="utf-8") as f:
        f.write(_page("NLCS-skills — overzicht", info, body,
                      _nav(cats_present, None, index_name, filenames)))

    print(f"OK: {len(skills)} skill(s) over {len(cats_present)} hoofdonderwerp(en).")
    for cat, path, total in written:
        print(f"[{cat}] ({total}) -> {os.path.basename(path)}")
        subs = by_cat[cat]
        for sg in _ordered_subgroups(cat, subs):
            print(f"  [{sg}]")
            for s in sorted(subs[sg], key=lambda x: x.get("name", "").casefold()):
                exe = (" [" + ", ".join(s["exes"]) + "]") if s["exes"] else ""
                print(f"    /{s['name']}{exe}")
    print(f"INDEX: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
