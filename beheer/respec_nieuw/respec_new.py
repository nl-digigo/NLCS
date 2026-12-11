#!/usr/bin/env python3
"""
respec_new.py - Maak/vul een ReSpec-document (DigiGO/stichting-crow-build).

Genereert in de doelmap een ReSpec-document zoals in NLCSdev/docs/ gebruikt wordt:
  - index.html      (ReSpec-shell: titel + config.js + Markdown-includes per sectie)
  - config.js       (respecConfig: specStatus, shortName, specType, editors/authors, ...)
  - 0-samenvatting.md  (abstract)        -- alleen als er nog niets klaarstaat
  - 1.md .. N.md       (hoofdstukken)    -- alleen als er nog niets klaarstaat
  - begrippen.md       (ALTIJD)          -- verkorte begrippenlijst, in de index opgenomen

Bestaande md-bestanden worden INGELEZEN: staan er al hoofdstukken (ook met
beschrijvende namen zoals "2. besluit-en-definities.md"), dan worden die als
includes gebruikt en wordt er NIETS gefabriceerd. Een abstract wordt herkend als
0-samenvatting.md / _samenvatting.md / samenvatting.md. Staat er niets, dan worden
0-samenvatting.md + 1.md aangemaakt.

Begrippen/definities (zoals in use-cases-door):
  * ALTIJD een aparte `begrippen.md` (een `<dl data-sort>` met per begrip
    <dt><dfn data-lt="...">..</dfn></dt><dd>..</dd>), in index.html opgenomen.
  * De begrippen komen uit een CENTRAAL brondocument
    (standaard docs/begrippen-en-definities.md), aangemaakt met een NLCS-startset
    als het ontbreekt. Elk begrip waarvan de term of een data-lt-synoniem in de
    inhoud voorkomt, wordt verbatim naar begrippen.md gekopieerd. Definities staan
    dus niet meer inline in de tekst; verwijs ernaar met [=term=].

localBiblio-referenties:
  * Een CENTRAAL overzicht (standaard docs/localbiblio-bron.js) houdt alle
    localBiblio-entries bij (var nlcsLocalBiblio = { KEY: {title, href, ...} }).
  * Voor elke `[[KEY]]`/`[[?KEY]]`-referentie in de inhoud die in dat overzicht
    staat, wordt de entry toegevoegd aan de localBiblio in config.js (bij een
    bestaand config.js worden ontbrekende entries toegevoegd, niets overschreven).

Pad/versie-logica (zoals in de repo):
  * VERSIONED : <pad>/<versie>/   met shortName "NLCS/<doctype>/<versie>"
  * LEVEND    : <pad>/            met shortName "NLCS/<doctype>", specStatus "LD"
  * ADVIES    : <pad>/            met shortName "NLCS/<doctype>", specStatus "DOC"
waarbij <doctype> de laatste mapnaam van <pad> is.

Gebruik:
  python respec_new.py --path "<pad naar doctype-map>" --version "6-0" --title "..."
  python respec_new.py --path "<pad>" --advies --title "..." --content-dir "<map md>"
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from urllib.parse import quote

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

RESPEC_SRC = ("https://cdn.jsdelivr.net/gh/stichting-crow/respec@latest/builds/"
              "respec-stichting-crow.js")

SPEC_STATUSES = ["LD", "IR", "DRAFT", "DOC", "REG", "PFB", "NP", "WD", "CR",
                 "PR", "OR", "DEF", "REPL", "RESC", "RQR"]

DEFS_FILENAME = "begrippen.md"                       # verkorte begrippenlijst per document
ABSTRACT_FILENAME = "0-samenvatting.md"              # standaard-abstractnaam
ABSTRACT_CANDIDATES = ["0-samenvatting.md", "_samenvatting.md", "samenvatting.md"]

DEFAULT_DEFS_SOURCE_REL = "begrippen-en-definities.md"   # relatief t.o.v. docs/
DEFAULT_BIBLIO_SOURCE_REL = "localbiblio-bron.js"        # relatief t.o.v. docs/

# --------------------------------------------------------------------------- #
# Startsets voor de centrale brondocumenten
# --------------------------------------------------------------------------- #
# Begrippen: zelfde opzet als use-cases-door/docs/begrippen-en-definities.md.
SEED_DL_ENTRIES = """<dt><dfn data-lt="NLCS|Nederlandse CAD Standaard|Nederlandse CAD-standaard">NLCS</dfn></dt>
<dd>
De <abbr title="Nederlandse CAD Standaard">NLCS</abbr> is een 2D-tekenstandaard voor de openbare ruimte en infrastructuur. Deze open standaard bevat afspraken voor het omgaan met metadata, digitaal tekenen, het uiterlijk van de tekening en de coderingssystematiek en lagenstructuur van tekenwerk.
</dd>

<dt><dfn data-lt="CAD-tekening|CAD tekening|CAD-tekeningen">CAD-tekening</dfn></dt>
<dd>
Een met CAD-software vervaardigde digitale tekening.
</dd>

<dt><dfn data-lt="CAD-model|CAD model|CAD-modellen">CAD-model</dfn></dt>
<dd>
Een digitaal model waarin de informatie van een tekening in een lagenstructuur volgens de [=NLCS=] is geordend.
</dd>

<dt><dfn data-lt="Metadata">Metadata</dfn></dt>
<dd>
De (minimale) set van informatie over een tekening die noodzakelijk is voor adequaat documentmanagement; wordt als regel opgenomen in het titelblok van de tekening.
</dd>

<dt><dfn data-lt="BIM|bouwwerk informatie management|Bouwwerk Informatie Management">BIM</dfn></dt>
<dd>
<abbr title="Bouwwerk Informatie Management">BIM</abbr>: objectgericht werken waarbij informatie direct aan de objecten wordt gekoppeld, volgens de principes van bouwwerk informatie management.
</dd>

<dt><dfn data-lt="Harmonicamodel">Harmonicamodel</dfn></dt>
<dd>
Werkwijze waarbij eerst een generiek objecttype wordt getekend en later, in een detailuitwerking, een specifiekere objectkeuze wordt gemaakt (van grof naar fijn ontwerpen).
</dd>

<dt><dfn data-lt="STATUS|Status|NLCS-status|NLCS-statussen|NLCS_Status|statusletter">NLCS-status</dfn></dt>
<dd>
De NLCS-status geeft per object de situatie binnen het project aan. Waarden: B (Bestaand) — bestaande situatie die ongewijzigd wordt gehandhaafd; N (Nieuw) — nieuwe situatie ten opzichte van de startsituatie, nog niet als gerealiseerd vastgelegd; G (Te wijzigen) — bestaande situatie met een voorgenomen wijziging, met behoud van objectidentiteit; V (Te verwijderen) — bestaande situatie waarvan verwijdering is voorgenomen; R (Revisie) — vastgestelde en vastgelegde toevoeging, wijziging of verwijdering; T (Tijdelijk) — situatie die tijdelijk binnen het project wordt aangebracht; X (Onafhankelijk) — onafhankelijk van status of fase. Een numerieke substatus (01–99) is toegestaan.
</dd>
"""

# localBiblio: startset met veelgebruikte NEN-referenties. 2-spatie key-indent,
# 4-spatie veld-indent, sluit op "  }" — zodat elke entry verbatim in config.js
# (localBiblio) past.
SEED_BIBLIO_ENTRIES = """  NEN_2660_1_2022: {
    title: "NEN 2660-1 Rules for information modelling of the built environment - Part 1: Conceptual models",
    href: "https://www.nen.nl/en/nen-2660-1-2022-nl-291666",
    status: "Actueel",
    publisher: "NEN",
  },
  NEN_2660_2_2022: {
    title: "NEN 2660-2 Regels voor informatiemodellering van de gebouwde omgeving - Deel 2: Praktische configuratie, extensie en implementatie van NEN 2660-1",
    href: "https://www.nen.nl/en/nen-2660-2-2022-nl-291667",
    status: "Actueel",
    publisher: "NEN",
  },
  NEN_EN_ISO_7200_2004: {
    title: "NEN-EN-ISO 7200 Technische productdocumentatie - Gegevensvelden in titelblokken en documenthoofden",
    href: "https://www.nen.nl/nen-en-iso-7200-2004-en-85624",
    status: "Actueel",
    publisher: "NEN",
  },
"""


# --------------------------------------------------------------------------- #
# Paden
# --------------------------------------------------------------------------- #
def _norm_version(v: str) -> str:
    return v.strip().replace(".", "-").replace("_", "-")


def _find_docs_dir(path: str):
    cur = os.path.abspath(path)
    while True:
        if os.path.basename(cur).lower() == "docs":
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def _default_source(base: str, rel: str) -> str:
    docs = _find_docs_dir(base)
    if docs:
        return os.path.join(docs, rel)
    return os.path.join(os.path.dirname(os.path.abspath(base)), rel)


def _read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return f.read()
    except OSError:
        return ""


# --------------------------------------------------------------------------- #
# config.js
# --------------------------------------------------------------------------- #
def _persons_js(persons: list) -> str:
    out = []
    for name, company in persons:
        out.append("    {\n"
                   f'      name: "{name}",\n'
                   f'      company: "{company}",\n'
                   "    },")
    return "\n".join(out)


def build_config_js(short_name, spec_status, spec_type, editors, authors,
                    github, license_, imprint, biblio_block, add_prev) -> str:
    prev = '  previousPublishDate: "null",\n' if add_prev else ""
    block = biblio_block or ""
    return f"""var respecConfig = {{
  // => https://github.com/stichting-crow/respec/wiki
  specStatus: "{spec_status}",
{prev}  shortName: "{short_name}",
  specType: "{spec_type}", // vrije tekst, kleine letter
  imprint: "{imprint}",
  editors: [
    // alleen `name` is verplicht, https://respec.org/docs/#person
{_persons_js(editors)}
  ],
  authors: [
    // alleen `name` is verplicht, https://respec.org/docs/#person
{_persons_js(authors)}
  ],
  github: "{github}",
  license: "{license_}",
  lint: {{ "no-unused-dfns": false }},
  localBiblio: {{
{block}  }},
}};
"""


# --------------------------------------------------------------------------- #
# index.html
# --------------------------------------------------------------------------- #
def _enc(name: str) -> str:
    return quote(name)


def build_index_html(title, abstract_name, chapter_files, has_defs) -> str:
    secs = [
        f'  <section id="abstract" data-include-format="markdown" '
        f'data-include="{_enc(abstract_name)}"></section>',
        '  <section id="sotd"></section>',
        '  <section id="conformance"></section>',
    ]
    for i, fn in enumerate(chapter_files):
        cls = "informative" if i == 0 else "conformance"
        secs.append(f'  <section class="{cls}" data-include-format="markdown" '
                    f'data-include="{_enc(fn)}"></section>')
    if has_defs:
        secs.append('  <section data-include-format="markdown" '
                    f'data-include="{DEFS_FILENAME}"></section>')
    secs.append('  <section id="index"></section>')
    body = "\n".join(secs)
    return f"""<!DOCTYPE html>
<html lang="nl">

<head>
  <meta charset='utf-8'>
  <meta name="viewport" content="width=device-width, initial-scale=1, shrink-to-fit=no">
  <!-- Pas hier de titel van het document aan -->
  <title>{title}</title>
  <script src="config.js" class="remove"></script>
  <script src='{RESPEC_SRC}' async class='remove'></script>
</head>

<body>
  <!-- Op https://github.com/stichting-crow/respec/wiki staat een beknopte handleiding voor ReSpec. -->
{body}
</body>

</html>
"""


def ensure_defs_in_index(index_path: str) -> bool:
    try:
        with open(index_path, "r", encoding="utf-8") as f:
            html = f.read()
    except OSError:
        return False
    if DEFS_FILENAME in html:
        return False
    section = ('  <section data-include-format="markdown" '
               f'data-include="{DEFS_FILENAME}"></section>\n')
    idx_marker = re.search(r'[ \t]*<section id="index">', html)
    if idx_marker:
        pos = idx_marker.start()
        new_html = html[:pos] + section + html[pos:]
    elif "</body>" in html:
        new_html = html.replace("</body>", section + "</body>", 1)
    else:
        new_html = html + "\n" + section
    with open(index_path, "w", encoding="utf-8") as f:
        f.write(new_html)
    return True


# --------------------------------------------------------------------------- #
# Inhoud: ontdekken + inlezen
# --------------------------------------------------------------------------- #
def chapter_stub(n: int) -> str:
    if n == 1:
        return "# Inleiding\n\nDit is de inleiding van dit document.\n"
    return f"# Hoofdstuk {n}\n\nInhoud van hoofdstuk {n}.\n"


def _chapter_sortkey(name: str):
    m = re.match(r"\s*(\d+)", name)
    if m:
        return (0, int(m.group(1)), name.lower())
    return (1, 0, name.lower())


def discover_md(outdir: str):
    """(abstract_name|None, [chapter_files]) uit de bestaande .md in outdir.
    begrippen.md wordt genegeerd. Abstract = eerste match uit ABSTRACT_CANDIDATES.
    Hoofdstukken gesorteerd op een leidend nummer, anders alfabetisch."""
    try:
        names = [n for n in os.listdir(outdir)
                 if n.lower().endswith(".md") and n != DEFS_FILENAME]
    except OSError:
        return None, []
    lower = {n.lower(): n for n in names}
    abstract = None
    for cand in ABSTRACT_CANDIDATES:
        if cand in lower:
            abstract = lower[cand]
            break
    chapters = [n for n in names if n != abstract]
    chapters.sort(key=_chapter_sortkey)
    return abstract, chapters


def collect_content_text(outdir, abstract_name, chapter_files, extra_dirs) -> str:
    parts = []
    if abstract_name:
        parts.append(_read_text(os.path.join(outdir, abstract_name)))
    for fn in chapter_files:
        parts.append(_read_text(os.path.join(outdir, fn)))
    for d in extra_dirs or []:
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if name.lower().endswith(".md") and name != DEFS_FILENAME:
                parts.append(_read_text(os.path.join(d, name)))
    return "\n".join(parts)


# --------------------------------------------------------------------------- #
# Begrippen-brondocument
# --------------------------------------------------------------------------- #
def build_seed_defs_source() -> str:
    return (
        "# Definities\n"
        "\n"
        "<dl data-sort>\n"
        "<!-- data-sort sorteert de <dt>'s automatisch in de weergave. -->\n"
        "<!-- Onderhoud dit CENTRALE brondocument met ALLE NLCS-begrippen.\n"
        "     Per begrip:\n"
        "       <dt><dfn data-lt=\"Canoniek|Synoniem1|Synoniem2\">Canoniek</dfn></dt>\n"
        "       <dd>Definitietekst. Verwijs naar een ander begrip met [=term=].</dd>\n"
        "     De /respec-nieuw-tool kopieert elk begrip waarvan de term (of een\n"
        "     data-lt-synoniem) in een document voorkomt naar de verkorte\n"
        "     begrippen.md van dat document. Onderstaande startset is afgeleid uit\n"
        "     bestaande NLCS-/DigiGO-documenten; controleer en vul aan. -->\n"
        "\n"
        + SEED_DL_ENTRIES +
        "\n</dl>\n"
    )


def _strip_tags(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s).strip()


def parse_defs_source(text: str) -> list:
    """Lijst van (display_term, [termen+aliassen], raw_block)."""
    entries = []
    block_re = re.compile(r"<dt>.*?</dt>\s*<dd>.*?</dd>", re.DOTALL | re.IGNORECASE)
    dfn_re = re.compile(r"<dfn\b([^>]*)>(.*?)</dfn>", re.DOTALL | re.IGNORECASE)
    lt_re = re.compile(r'data-lt\s*=\s*"([^"]*)"', re.IGNORECASE)
    for m in block_re.finditer(text):
        block = m.group(0).strip()
        dfn = dfn_re.search(block)
        if not dfn:
            continue
        display = _strip_tags(dfn.group(2))
        aliases = []
        lt = lt_re.search(dfn.group(1))
        if lt:
            aliases = [a.strip() for a in lt.group(1).split("|") if a.strip()]
        terms = []
        for t in [display] + aliases:
            if t and t not in terms:
                terms.append(t)
        if terms:
            entries.append((display, terms, block))
    return entries


def _term_pattern(term: str):
    return re.compile(
        r"(?<![0-9A-Za-zÀ-ÿ_])" + re.escape(term) + r"(?![0-9A-Za-zÀ-ÿ_])",
        re.IGNORECASE,
    )


_REF_RE = re.compile(r"\[=\s*([^\]=|]+?)\s*(?:\|[^\]]*)?=\]")


def _unwrap_dangling_refs(block: str, selected_terms_lower: set) -> str:
    """Maak [=term=]-kruisverwijzingen naar NIET-opgenomen begrippen tot gewone tekst
    (ReSpec zou er anders een dangling reference van maken). Verwijzingen naar begrippen
    die zelf wél in de lijst staan blijven gewoon een link. Zo wordt geen ongebruikt
    begrip meegesleept en ontstaat er toch geen dangling ref."""
    def repl(m):
        term = m.group(1).strip()
        if term.lower() in selected_terms_lower:
            return m.group(0)                     # link behouden
        inner = m.group(0)[2:-2]                  # tekst tussen [= en =]
        # [= term | weergave =] -> weergave; anders de term zelf.
        return inner.split("|", 1)[1].strip() if "|" in inner else term
    return _REF_RE.sub(repl, block)


def match_definitions(entries: list, content: str) -> list:
    """Begrippen waarvan de term/synoniem in de inhoud voorkomt. Er wordt GEEN
    transitieve sluiting gedaan: een begrip dat alleen via een kruisverwijzing in een
    andere definitie wordt genoemd (maar zelf niet in de tekst voorkomt) wordt niet
    opgenomen. Kruisverwijzingen naar zulke niet-opgenomen begrippen worden tot gewone
    tekst gemaakt, zodat er geen dangling references ontstaan."""
    selected = [i for i, (_d, terms, _b) in enumerate(entries)
                if any(_term_pattern(t).search(content) for t in terms)]

    selected_terms_lower = set()
    for i in selected:
        for t in entries[i][1]:
            selected_terms_lower.add(t.lower())

    return [(entries[i][0], entries[i][1],
             _unwrap_dangling_refs(entries[i][2], selected_terms_lower))
            for i in selected]


def build_defs_md(matched: list, source_rel: str) -> str:
    head = (
        "# Definities\n\n"
        f"<!-- Gegenereerd uit {source_rel}: alleen de begrippen die in dit "
        "document voorkomen. Niet handmatig bijwerken — pas het centrale "
        "brondocument aan en draai /respec-nieuw opnieuw. -->\n\n"
        "<dl data-sort>\n\n"
    )
    if not matched:
        return (head + "<!-- (nog) geen begrippen uit het brondocument in dit "
                "document aangetroffen -->\n\n</dl>\n")
    body = "\n\n".join(item[-1] for item in matched)
    return head + body + "\n\n</dl>\n"


# --------------------------------------------------------------------------- #
# Begrippen in de lopende tekst als [=term=] markeren
# --------------------------------------------------------------------------- #
# Beschermde stukken waarbinnen NIET gewrapt wordt (idempotent: bestaande
# [=...=] blijven ongemoeid, dus herhaald draaien verdubbelt niets):
#   `code`  |  [=term=]  |  [[biblio]]  |  [tekst](url)  |  <html-tag>
_LINK_PROTECT = re.compile(
    r"`[^`]*`|\[=[^\]]*=\]|\[\[[^\]]*\]\]|\[[^\]]*\]\([^)]*\)|<[^>]+>"
)
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}")


def _build_link_pattern(matched: list):
    """Eén alternatie van alle begrippen + synoniemen (langste eerst), heel woord,
    hoofdletterongevoelig. None als er niets te linken valt."""
    aliases = set()
    for display, alias_list, _block in matched:
        if display:
            aliases.add(display)
        for a in alias_list or []:
            if a:
                aliases.add(a)
    if not aliases:
        return None
    alts = sorted(aliases, key=len, reverse=True)
    group = "|".join(re.escape(a) for a in alts)
    return re.compile(
        r"(?<![0-9A-Za-zÀ-ÿ_])(" + group + r")(?![0-9A-Za-zÀ-ÿ_])",
        re.IGNORECASE,
    )


def _link_prose_line(line: str, pat) -> tuple:
    """Wrap ELK voorkomen van een begrip in de proza-delen van de regel als
    [=term=]; beschermde stukken blijven ongemoeid. Geeft (nieuwe_regel, aantal)."""
    out = []
    count = 0
    last = 0

    def _wrap(seg):
        nonlocal count
        new, n = pat.subn(lambda mm: "[=" + mm.group(0) + "=]", seg)
        count += n
        return new

    for m in _LINK_PROTECT.finditer(line):
        out.append(_wrap(line[last:m.start()]))
        out.append(m.group(0))
        last = m.end()
    out.append(_wrap(line[last:]))
    return "".join(out), count


def link_terms_in_file(path: str, matched: list) -> int:
    """Markeer in een md-bestand elk voorkomen van een gedefinieerd begrip als
    [=term=] — alleen in proza. Koppen, HTML-blokken (<style>/<table>),
    code-fences, pipe-tabelrijen en al bestaande [=...=] worden overgeslagen.
    Schrijft alleen bij wijziging. Geeft het aantal nieuw gewrapte voorkomens."""
    pat = _build_link_pattern(matched)
    if pat is None:
        return 0
    with open(path, "r", encoding="utf-8-sig") as f:
        text = f.read()
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").split("\n")

    in_fence = False
    in_html = False
    total = 0
    out = []
    for line in lines:
        st = line.strip()
        low = st.lower()
        if st.startswith("```") or st.startswith("~~~"):
            in_fence = not in_fence
            out.append(line)
            continue
        if in_fence:
            out.append(line)
            continue
        if re.match(r"<(style|table|pre|code|script)\b", low):
            in_html = True
        if in_html:
            out.append(line)
            if re.search(r"</(style|table|pre|code|script)>", low):
                in_html = False
            continue
        if (not st or st.startswith("#") or st.startswith("<")
                or st.startswith("|") or _TABLE_SEP_RE.match(line)):
            out.append(line)
            continue
        new, n = _link_prose_line(line, pat)
        total += n
        out.append(new)

    if total:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(newline.join(out))
    return total


# --------------------------------------------------------------------------- #
# localBiblio-brondocument
# --------------------------------------------------------------------------- #
def build_seed_biblio_source() -> str:
    return (
        "// Centraal overzicht van alle localBiblio-referenties voor NLCS-ReSpec-\n"
        "// documenten. Onderhoud dit bestand zelf. Formaat per referentie (zoals in\n"
        "// config.js):\n"
        "//     KEY: {\n"
        "//       title: \"...\",\n"
        "//       href: \"...\",\n"
        "//       status: \"Actueel\",\n"
        "//       publisher: \"...\",\n"
        "//     },\n"
        "// De /respec-nieuw-tool kopieert elke referentie waarnaar in een document\n"
        "// met [[KEY]] (of [[?KEY]]) wordt verwezen, naar de localBiblio in dat\n"
        "// config.js. Startset hieronder; controleer en vul aan.\n"
        "var nlcsLocalBiblio = {\n"
        + SEED_BIBLIO_ENTRIES +
        "};\n"
    )


def parse_biblio_source(text: str) -> dict:
    """key -> verbatim '{ ... }'-blok (brace-matched)."""
    entries = {}
    for m in re.finditer(r"(?m)^[ \t]*([A-Za-z_][\w-]*)[ \t]*:[ \t]*\{", text):
        key = m.group(1)
        i = text.index("{", m.start())
        depth = 0
        j = i
        while j < len(text):
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        entries[key] = text[i:j + 1]
    return entries


def find_references(content: str) -> set:
    """Alle [[KEY]]/[[?KEY]]-tokens (zonder eventuele | ...-display)."""
    refs = set()
    for m in re.finditer(r"\[\[\s*\??\s*([^\]\[\|]+?)\s*(?:\|[^\]]*)?\]\]", content):
        key = m.group(1).strip()
        if key:
            refs.add(key)
    return refs


def render_biblio_block(entries: dict, keys: list) -> str:
    """Render gekozen keys als localBiblio-inhoud (2-spatie indent, trailing komma)."""
    return "".join(f"  {k}: {entries[k]},\n" for k in keys)


def ensure_biblio_in_config(config_path: str, entries: dict, keys: list):
    """Voeg ontbrekende localBiblio-entries toe aan een bestaand config.js.
    Retourneert (toegevoegde_keys, melding)."""
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return [], "config.js niet leesbaar"
    m = re.search(r"localBiblio\s*:\s*\{", text)
    if not m:
        return [], "geen localBiblio in config.js"
    open_brace = text.index("{", m.start())
    depth = 0
    j = open_brace
    while j < len(text):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                break
        j += 1
    body = text[open_brace + 1:j]
    existing = set(re.findall(r"(?m)^[ \t]*([A-Za-z_][\w-]*)[ \t]*:[ \t]*\{", body))
    to_add = [k for k in keys if k not in existing]
    if not to_add:
        return [], "config.js: localBiblio ongewijzigd"
    insertion = render_biblio_block(entries, to_add)
    rest = text[open_brace + 1:]
    rest = rest[1:] if rest.startswith("\n") else rest
    new_text = text[:open_brace + 1] + "\n" + insertion + rest
    with open(config_path, "w", encoding="utf-8") as f:
        f.write(new_text)
    return to_add, f"config.js: {len(to_add)} localBiblio-entry(’s) toegevoegd"


_IDENT_RE = re.compile(r"^[A-Za-z][\w.:-]*$")


def unresolved_refs(refs: set, entries: dict) -> list:
    """Referentie-achtige [[..]]-tokens die nog niet in het brondocument staan."""
    out = []
    for r in refs:
        if r in entries:
            continue
        if _IDENT_RE.match(r) and ("_" in r or any(c.isdigit() for c in r) or r.isupper()):
            out.append(r)
    return sorted(out)


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--path", required=True,
                    help="Pad naar de doctype-map (bv. .../docs/functionalspecification).")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--version", help="Versie, bv. '6-0' (maakt submap <pad>/<versie>/).")
    g.add_argument("--living", action="store_true",
                   help="Levend document: in <pad>/ zelf, specStatus LD.")
    g.add_argument("--advies", action="store_true",
                   help="Eenmalig adviesdocument: in <pad>/ zelf, specStatus DOC.")
    ap.add_argument("--title", required=True, help="Documenttitel (<title> + ReSpec).")
    ap.add_argument("--spectype", default="technische documentatie",
                    help="specType (vrije tekst, kleine letter).")
    ap.add_argument("--status", default=None,
                    help=f"specStatus (een van: {', '.join(SPEC_STATUSES)}). "
                         "Standaard DEF (versioned) / LD (levend) / DOC (advies).")
    ap.add_argument("--editor", action="append", default=[],
                    help='Editor als "Naam;Bedrijf" (herhaalbaar).')
    ap.add_argument("--author", action="append", default=[],
                    help='Auteur als "Naam;Bedrijf" (herhaalbaar).')
    ap.add_argument("--chapters", type=int, default=1,
                    help="Aantal hoofdstuk-stubs als er nog niets klaarstaat.")
    ap.add_argument("--content-dir", action="append", default=[],
                    help="Extra map met .md om op begrippen/referenties te doorzoeken "
                         "(herhaalbaar).")
    ap.add_argument("--defs-source", default=None,
                    help="Centraal begrippen-brondocument "
                         "(standaard <docs>/begrippen-en-definities.md).")
    ap.add_argument("--biblio-source", default=None,
                    help="Centraal localBiblio-overzicht "
                         "(standaard <docs>/localbiblio-bron.js).")
    ap.add_argument("--github", default="https://github.com/nl-digigo/NLCS")
    ap.add_argument("--license", default="cc-by")
    ap.add_argument("--imprint", default="digigo")
    ap.add_argument("--no-biblio", action="store_true",
                    help="localBiblio niet aanraken/vullen.")
    ap.add_argument("--no-link-terms", action="store_true",
                    help="Gedefinieerde begrippen NIET als [=term=] in de tekst "
                         "markeren.")
    ap.add_argument("--force", action="store_true",
                    help="Herbouw een bestaande index.html/config.js.")
    args = ap.parse_args()

    base = os.path.abspath(args.path)
    doctype = os.path.basename(base.rstrip("\\/"))
    if not doctype:
        print("FOUT: kon de doctype-naam niet uit --path afleiden.")
        return 2

    if args.living:
        mode = "levend document"
        outdir = base
        short_name = f"NLCS/{doctype}"
        spec_status = args.status or "LD"
    elif args.advies:
        mode = "advies (eenmalig)"
        outdir = base
        short_name = f"NLCS/{doctype}"
        spec_status = args.status or "DOC"
    else:
        version = _norm_version(args.version)
        mode = f"versie {version}"
        outdir = os.path.join(base, version)
        short_name = f"NLCS/{doctype}/{version}"
        spec_status = args.status or "DEF"

    if spec_status not in SPEC_STATUSES:
        print(f"FOUT: onbekende specStatus '{spec_status}'. Kies uit: "
              f"{', '.join(SPEC_STATUSES)}")
        return 2

    def _persons(raw, default_name="Elisabeth de Vries", default_company="DigiGO"):
        if not raw:
            return [(default_name, default_company)]
        out = []
        for item in raw:
            parts = item.split(";", 1)
            name = parts[0].strip()
            company = parts[1].strip() if len(parts) > 1 else ""
            if name:
                out.append((name, company))
        return out or [(default_name, default_company)]

    editors = _persons(args.editor)
    authors = _persons(args.author)

    os.makedirs(outdir, exist_ok=True)
    index_path = os.path.join(outdir, "index.html")
    config_path = os.path.join(outdir, "config.js")

    rebuild_shell = args.force or not (os.path.exists(index_path) or
                                       os.path.exists(config_path))
    if not rebuild_shell:
        print("LET OP: index.html/config.js bestaan al — die blijven ongewijzigd "
              "(gebruik --force om te herbouwen). Begrippen/localBiblio worden "
              "wel bijgewerkt.")

    # 1) Inlezen welke md-bestanden er al klaarstaan.
    abstract_name, chapter_files = discover_md(outdir)

    md_written = []
    # 2) Niets klaar? Dan samenvatting + 1.md (..N).
    if abstract_name is None and not chapter_files:
        with open(os.path.join(outdir, ABSTRACT_FILENAME), "w", encoding="utf-8") as f:
            f.write(f"{args.title}: korte samenvatting van dit document.\n")
        abstract_name = ABSTRACT_FILENAME
        md_written.append(ABSTRACT_FILENAME)
        for n in range(1, max(args.chapters, 1) + 1):
            with open(os.path.join(outdir, f"{n}.md"), "w", encoding="utf-8") as f:
                f.write(chapter_stub(n))
            md_written.append(f"{n}.md")
        abstract_name, chapter_files = discover_md(outdir)
    else:
        # Er staat al iets; alleen aanvullen wat de index minimaal nodig heeft.
        if abstract_name is None:
            with open(os.path.join(outdir, ABSTRACT_FILENAME), "w", encoding="utf-8") as f:
                f.write(f"{args.title}: korte samenvatting van dit document.\n")
            abstract_name = ABSTRACT_FILENAME
            md_written.append(ABSTRACT_FILENAME)
        if not chapter_files:
            with open(os.path.join(outdir, "1.md"), "w", encoding="utf-8") as f:
                f.write(chapter_stub(1))
            chapter_files = ["1.md"]
            md_written.append("1.md")

    content = collect_content_text(outdir, abstract_name, chapter_files, args.content_dir)
    docs_dir = _find_docs_dir(base)

    # 3) Begrippen-brondocument + verkorte begrippen.md.
    defs_source = os.path.abspath(args.defs_source) if args.defs_source \
        else _default_source(base, DEFAULT_DEFS_SOURCE_REL)
    defs_source_created = False
    if not os.path.exists(defs_source):
        os.makedirs(os.path.dirname(defs_source), exist_ok=True)
        with open(defs_source, "w", encoding="utf-8") as f:
            f.write(build_seed_defs_source())
        defs_source_created = True
    defs_rel = (os.path.relpath(defs_source, docs_dir) if docs_dir else defs_source)
    defs_rel = defs_rel.replace("\\", "/")
    matched_defs = match_definitions(parse_defs_source(_read_text(defs_source)), content)
    with open(os.path.join(outdir, DEFS_FILENAME), "w", encoding="utf-8") as f:
        f.write(build_defs_md(matched_defs, defs_rel))

    # 3b) Gedefinieerde begrippen in de lopende tekst als [=term=] markeren
    #     (elk voorkomen; idempotent — bestaande [=...=] blijven ongemoeid).
    link_report = []
    if not args.no_link_terms and matched_defs:
        for fn in (([abstract_name] if abstract_name else []) + chapter_files):
            n = link_terms_in_file(os.path.join(outdir, fn), matched_defs)
            if n:
                link_report.append((fn, n))

    # 4) localBiblio-brondocument + referenties.
    biblio_added = []
    biblio_note = "overgeslagen (--no-biblio)" if args.no_biblio else ""
    biblio_source_created = False
    matched_biblio_keys = []
    biblio_entries = {}
    refs = set()
    unresolved = []
    if not args.no_biblio:
        biblio_source = os.path.abspath(args.biblio_source) if args.biblio_source \
            else _default_source(base, DEFAULT_BIBLIO_SOURCE_REL)
        if not os.path.exists(biblio_source):
            os.makedirs(os.path.dirname(biblio_source), exist_ok=True)
            with open(biblio_source, "w", encoding="utf-8") as f:
                f.write(build_seed_biblio_source())
            biblio_source_created = True
        biblio_entries = parse_biblio_source(_read_text(biblio_source))
        refs = find_references(content)
        matched_biblio_keys = [k for k in biblio_entries if k in refs]  # bron-volgorde
        unresolved = unresolved_refs(refs, biblio_entries)

    # 5) Shell schrijven (of alleen begrippen/biblio in bestaande bestanden borgen).
    if rebuild_shell:
        biblio_block = render_biblio_block(biblio_entries, matched_biblio_keys) \
            if not args.no_biblio else ""
        with open(index_path, "w", encoding="utf-8") as f:
            f.write(build_index_html(args.title, abstract_name, chapter_files,
                                     has_defs=True))
        with open(config_path, "w", encoding="utf-8") as f:
            f.write(build_config_js(short_name, spec_status, args.spectype, editors,
                                    authors, args.github, args.license, args.imprint,
                                    biblio_block, spec_status == "LD"))
        index_note = "index.html + config.js (nieuw)"
        if not args.no_biblio:
            biblio_added = matched_biblio_keys
            biblio_note = (f"{len(biblio_added)} entry(’s) in config.js"
                           if biblio_added else "geen referenties gevonden")
    else:
        changed = ensure_defs_in_index(index_path)
        index_note = ("index.html: begrippen-sectie toegevoegd"
                      if changed else "index.html: ongewijzigd")
        if not args.no_biblio:
            biblio_added, biblio_note = ensure_biblio_in_config(
                config_path, biblio_entries, matched_biblio_keys)

    # Rapport.
    print(f"OK: ReSpec-document bijgewerkt — {mode}, specStatus {spec_status}.")
    print(f"Map:          {outdir}")
    print(f"shortName:    {short_name}")
    print(f"Shell:        {index_note}")
    all_md = ([abstract_name] if abstract_name else []) + chapter_files
    if md_written:
        print(f"Md-stubs:     {', '.join(md_written)}")
    else:
        print(f"Md-stubs:     geen (ingelezen: {', '.join(all_md)})")
    print(f"Begrippenbron: {defs_source}"
          + ("  (NIEUW — controleer/vul aan)" if defs_source_created else ""))
    if matched_defs:
        print(f"begrippen.md: {len(matched_defs)} begrip(pen): "
              f"{', '.join(m[0] for m in matched_defs)}")
    else:
        print("begrippen.md: geen begrippen uit het brondocument gevonden.")
    if args.no_link_terms:
        print("Termen linken: overgeslagen (--no-link-terms).")
    elif link_report:
        total_links = sum(n for _, n in link_report)
        print(f"Termen gelinkt ([=term=]): {total_links} voorkomen(s) in "
              + ", ".join(f"{fn} ({n})" for fn, n in link_report))
    else:
        print("Termen gelinkt: geen nieuwe (al gelinkt of niet in proza gevonden).")
    if args.no_biblio:
        print("localBiblio:  overgeslagen (--no-biblio).")
    else:
        print(f"Bibliobron:   {biblio_source}"
              + ("  (NIEUW — controleer/vul aan)" if biblio_source_created else ""))
        print(f"localBiblio:  {biblio_note}"
              + (f" ({', '.join(biblio_added)})" if biblio_added else ""))
        if unresolved:
            print("  Let op — onbekende [[referentie]]s (voeg toe aan het "
                  f"bibliobron-bestand): {', '.join(unresolved)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
