"""controle_overzicht.py - werkt de sectie "Controletabellen" in de
beheerhandleiding bij (docs/managementmanual/5.md).

Schrijft PER TABEL-TYPE (objecten, symbolen, arceringen, lijntypes) EEN VERRIJKTE
TABEL: per (groep) kolomkop welke GENUMMERDE controle de changelog-controletool
uitvoert, met de uitleg uit de tool zelf (`ot_html._D_*`) EN een kolom "waar
uitgevoerd" (Script `.rq` / Handmatig / Changelog-tool). Puur handmatige of
niet-kolomgebonden controles komen eronder in een blokje "Handmatige en overige
controles"; de release-brede controles staan in een "Overige controles"-sectie.

Het gegenereerde blok wordt in 5.md tussen de markers
    <!-- CONTROLETABELLEN:START ... -->  ...  <!-- CONTROLETABELLEN:END -->
geschreven; de rest van het hoofdstuk blijft met de hand onderhouden. De
controle-BESCHRIJVINGEN komen rechtstreeks uit `ot_html`, zodat ze meelopen als een
controle wordt aangepast. Alleen de CATALOGUS (welke nummers bestaan), de MAPPING
(welke kolom -> welke controle) en de RUN/EXTRA-info (waar de controle draait) worden
hier onderhouden.

Draaien:
    controle_overzicht.py [--md "<pad naar 5.md>"] [--version 5-2] [--open]
"""

import argparse
import html as _html
import os
import re
import sys


def _add_sibling_path():
    here = os.path.dirname(os.path.abspath(__file__))
    sib = os.path.join(here, "..", "objectentabellen_changelog")
    sys.path.insert(0, os.path.abspath(sib))


def _import_ot_html():
    """ot_html (+ ot_assets) importeren; in de .exe gebundeld, als script uit de
    zustermap objectentabellen_changelog/."""
    try:
        import ot_html
        return ot_html
    except ModuleNotFoundError:
        _add_sibling_path()
        import ot_html
        return ot_html


def _import_ot_compare():
    """ot_compare importeren (voor FASE_VELDEN); mag ontbreken."""
    try:
        import ot_compare
        return ot_compare
    except ModuleNotFoundError:
        try:
            _add_sibling_path()
            import ot_compare
            return ot_compare
        except Exception:
            return None


def _fasevis_cols_html(ot_compare) -> str:
    """Bouw de lijst gecontroleerde kolommen voor Fasevisualisatie uit
    ot_compare.FASE_VELDEN (fase B als sjabloon; fase-token -> <f>)."""
    velden = getattr(ot_compare, "FASE_VELDEN", None) if ot_compare else None
    if not velden or "B" not in velden:
        return ""
    cols = []
    for veld in velden["B"]:
        parts = ["&lt;f&gt;" if p == "b" else p for p in veld.split("_")]
        cols.append("_".join(parts))
    codes = " ".join(f"<code>{c}</code>" for c in cols)
    return ("<div class=\"kc-cols-note\"><b>Gecontroleerde kolommen</b> &mdash; per fase "
            "(f = b/n/v/t) &lsquo;heeft visualisatie&rsquo; als <b>alle</b> "
            f"van deze velden gevuld zijn: {codes}.</div>")


# Per controlenummer een expliciete kolomlijst onder de beschrijving in de catalogus.
CATALOG_COLS: dict[int, str] = {}


# --- CATALOGUS: (nr, naam, ot_html._D_-constante, is_waarschuwing) -----------
CATALOG = [
    (1,  "Objectenboom (hiërarchie)",        "_D_OBJECTENBOOM", False),
    (2,  "Fasevisualisatie",                 "_D_FASEVIS",      False),
    (3,  "Lijndikte gevuld",                 "_D_LWFILL",       False),
    (4,  "Lijntype gevuld",                  "_D_LTFILL",       False),
    (5,  "ID-controle",                      "_D_ID",           False),
    (6,  "Dubbele namen",                    "_D_DUP",          False),
    (7,  "Naam ↔ URI (wijziging t.o.v. vorige versie)", "_D_NAMEURI", False),
    (8,  "Element-koppeling (S/A ↔ sobject/aobject)",   "_D_ELEMLINK", False),
    (9,  "Element gevuld",                   "_D_ELEMFILL",     False),
    (10, "Lijntype 'V-' alleen in lt_v",     "_D_LTVMIS",       False),
    (11, "Verboden kleur (50)",              "_D_VERBKLEUR",    False),
    (12, "Kleur geldig",                     "_D_KLEURGELDIG",  False),
    (13, "Zoekterm-treffers (elke zoekterm ≥ 1 symbool/arcering)", "_D_ZOEKTERM_MIN", False),
    (14, "Speciale tekens in de naam",       "_D_SPECIAL",      False),
    (15, "Optie-fase (naam ↔ fase/optie)",   "_D_OPTIEFASE",    False),
    (16, "Zoekterm-dekking symbolen",        "_D_SEARCHCOV_SYM", False),
    (17, "Zoekterm-dekking arceringen",      "_D_SEARCHCOV_ARC", False),
    (18, "DWG-koppeling (symbool ↔ .dwg)",   "_D_DWG",          False),
    (19, "Verklaring aanwezig (arcering)",   "_D_VERKLARING",   False),
    (20, "Naamlengte (arcering)",            "_D_NAAMLENGTE",   False),
    (21, "Korte verklaring vrkl_kort (één woord)", "_D_VRKLKORT", False),
    (22, "Lijntype-gebruik (elk lijntype gebruikt)", "_D_LIJNUSAGE", False),
    (23, "AutoCAD-definitie (lijntype)",     "_D_AUTOCADDEF",   False),
    (24, "Vervallen lijntype lt_v (waarschuwing)", "_D_LTV",    True),
    (25, "VERWIJDEREN2-schaal (waarschuwing)", "_D_VERWSCALE",  True),
    (26, "Lijnstijl-inhoud (autocaddef-syntax + tekststijl)", "_D_LIJNSTIJL", False),
]

# Fallback-beschrijvingen als een _D_-constante ontbreekt in ot_html.
INLINE_DESC: dict[int, str] = {}

# --- MAPPING per tabel: (tabel, bestandspatroon, [(kolommen, [nrs], note)]) ---
TABLES = [
    ("Objecten", "objecten-&lt;HG&gt;-&lt;versie&gt;.csv", [
        (["omschrijving"], [1, 6, 7, 14],
         "objectnaam; basis voor boom, dubbele namen, naam↔URI en tekens"),
        (["object", "subobject01–05", "bewerking"], [1],
         "vormen samen de naam/boom"),
        (["kind_van", "kind_vanURI"], [1], "bovenliggend object (hiërarchie)"),
        (["lw_b", "lw_n", "lw_v", "lw_t"], [2, 3], "lijndikte per fase"),
        (["lt_b", "lt_n", "lt_t"], [2, 4, 10], "lijntype per fase (niet-vervallen)"),
        (["lt_v"], [2, 4, 10, 24], "lijntype in de vervallen-fase"),
        (["kl_b*", "kl_n*", "kl_v*", "kl_t*"], [2, 11, 12],
         "kleuren per fase (incl. _a/_gd/_gn/_v)"),
        (["element"], [8, 9], None),
        (["aobject", "sobject"], [8, 13], "element-koppeling + zoekterm"),
        (["id_nummer"], [5], None),
        (["objectURI"], [6, 7], "identiteit"),
        (["status", "discipline", "hoofdgroep", "laagnaam", "vrkl_kort",
          "vrkl_lang"], [], "context / geen eigen fout-controle"),
    ]),
    ("Symbolen", "symbolen-&lt;versie&gt;.csv", [
        (["symbool"], [6, 14, 18, 7], "symboolnaam"),
        (["searchterm"], [16], "koppeling object → symbool"),
        (["finalCleanName", "fase", "optie"], [15], "naam ↔ fase/optie"),
        (["id"], [5], None),
        (["symboolURI"], [6, 7], "identiteit"),
        (["sbibliotheek"], [], "context (bibliotheekcode)"),
    ]),
    ("Arceringen", "arceringen-&lt;versie&gt;.csv", [
        (["arcering"], [6, 14, 20, 7], "arceringnaam (max-lengte via 20)"),
        (["searchterm"], [17], "koppeling object → arcering"),
        (["finalCleanName", "fase", "optie"], [15], "naam ↔ fase/optie"),
        (["vrkl_lang"], [19], "lange verklaring aanwezig"),
        (["vrkl_kort"], [21], "één aaneengesloten woord"),
        (["id"], [5], None),
        (["arceringURI"], [6, 7], "identiteit"),
        (["abibliotheek", "abibliotheekURI", "schaal", "fileURL"], [],
         "context / geen eigen fout-controle"),
    ]),
    ("Lijntypes", "lijntypes-&lt;versie&gt;.csv", [
        (["omschrijving"], [6, 14, 22, 7, 25], "lijntypenaam + gebruik"),
        (["finalCleanName", "fase", "optie"], [15], "naam ↔ fase/optie"),
        (["autocaddef"], [23, 26], "AutoCAD-definitie aanwezig + inhoud/syntax"),
        (["id"], [5], None),
        (["lijntypeURI"], [6, 7], "identiteit"),
        (["hoofdgroep"], [], "context"),
    ]),
]

# De vier tabel-typen die als sectie in de handleiding komen: (naam, anker, titel).
MD_MAIN = [
    ("Objecten",   "kc-objecten",   "Controle objectentabel"),
    ("Symbolen",   "kc-symbolen",   "Controles symbolen"),
    ("Arceringen", "kc-arceringen", "Controles arceringen"),
    ("Lijntypes",  "kc-lijntypes",  "Controles lijntypes"),
]

_GH = ("https://github.com/nl-digigo/NLCS/blob/development/code/nlcs/"
       "controlesdatabase/")


def _rq(name: str):
    return (name, _GH + name + ".rq")


# --- WAAR WORDT DE CONTROLE UITGEVOERD (per catalogusnummer) ------------------
# rq = (naam, url) of None (database-script); handmatig = bool; changelog = tekst
# of None (de plek in de changelog-controletool).
RUN: dict[int, dict] = {
    1:  dict(rq=_rq("controle_nlcs-objecten_te_veel_subobjecten"), handmatig=False, changelog="tabblad Objectenboom"),
    2:  dict(rq=None, handmatig=True,  changelog="tabblad Fase-visualisatie"),
    3:  dict(rq=None, handmatig=False, changelog="controle Lijndikte gevuld"),
    4:  dict(rq=None, handmatig=False, changelog="controle Lijntype gevuld"),
    5:  dict(rq=None, handmatig=True,  changelog="tabblad ID's"),
    6:  dict(rq=_rq("controle_identiekenamen"), handmatig=False, changelog="tabblad Dubbele namen"),
    7:  dict(rq=None, handmatig=False, changelog="controle Naam ↔ URI"),
    8:  dict(rq=None, handmatig=True,  changelog="tabblad Element-koppeling"),
    9:  dict(rq=None, handmatig=True,  changelog="controle Element gevuld"),
    10: dict(rq=None, handmatig=False, changelog="controle Lijntype V- alleen in lt_v"),
    11: dict(rq=None, handmatig=False, changelog="controle Verboden kleur"),
    12: dict(rq=None, handmatig=False, changelog="controle Kleur geldig"),
    13: dict(rq=None, handmatig=True,  changelog="tabblad Zoekterm-treffers"),
    14: dict(rq=None, handmatig=True,  changelog="tabblad Speciale tekens"),
    15: dict(rq=None, handmatig=False, changelog="tabblad Optie-fase-check"),
    16: dict(rq=_rq("laces-controle_arceringsymbool_zonder_objectRelatie"), handmatig=False, changelog="tabblad Zoekterm-controle"),
    17: dict(rq=_rq("laces-controle_arceringsymbool_zonder_objectRelatie"), handmatig=False, changelog="tabblad Zoekterm-controle"),
    18: dict(rq=None, handmatig=True,  changelog="symbolen-changelog: .dwg aanwezig (regel-zonder-dwg / dwg-zonder-tabelregel)"),
    19: dict(rq=None, handmatig=True,  changelog="tabblad Verklaring"),
    20: dict(rq=None, handmatig=True,  changelog="controle Naamlengte"),
    21: dict(rq=None, handmatig=True,  changelog="controle Korte verklaring"),
    22: dict(rq=_rq("laces-controle_lijntypes_zonder_objectRelatie"), handmatig=False, changelog="tabblad Lijntype-gebruik"),
    23: dict(rq=None, handmatig=True,  changelog="tabblad AutoCAD-definitie"),
    24: dict(rq=None, handmatig=False, changelog="controle Vervallen lijntype (lt_v) — waarschuwing"),
    25: dict(rq=None, handmatig=True,  changelog="controle VERWIJDEREN-scrap"),
    26: dict(rq=None, handmatig=False, changelog="controle Lijnstijl-inhoud"),
}

# --- HANDMATIGE / OVERIGE CONTROLES die niet aan één kolom hangen -------------
# desc mag HTML bevatten (vertrouwde constante, niet ge-escaped).
EXTRA: dict[str, list] = {
    "Objecten": [
        dict(naam="Vervallen object met naamgenoot",
             desc="Bij de vervallen objecten controleren of er in de nieuwe release een object met dezelfde naam bestaat.",
             rq=None, handmatig=True,
             changelog="vervallen objecten met een naamgenoot krijgen een <em>naamgenoot</em>-markering"),
        dict(naam="Versievergelijking",
             desc="Nieuwe, gewijzigde en vervallen regels t.o.v. de vorige versie.",
             rq=None, handmatig=False, changelog="changelog objecten"),
    ],
    "Symbolen": [
        dict(naam="Werking in AutoCAD",
             desc="Symbolen werken in AutoCAD, zijn geoptimaliseerd en hebben een preview.",
             rq=None, handmatig=True, changelog=None),
        dict(naam="Informatie-attributen volledig",
             desc="Alle velden van een status moeten zijn ingevuld, anders wordt deze informatie niet gepubliceerd.",
             rq=None, handmatig=True, changelog=None),
        dict(naam="Versievergelijking",
             desc="Nieuwe, gewijzigde en vervallen regels t.o.v. de vorige versie.",
             rq=None, handmatig=False, changelog="changelog symbolen"),
    ],
    "Arceringen": [
        dict(naam=".PAT-bestanden",
             desc="Controleer of de <code>.PAT</code>-bestanden goed werken.",
             rq=None, handmatig=True, changelog=None),
        dict(naam="Informatie-attributen volledig",
             desc="Alle velden van een status moeten zijn ingevuld, anders wordt deze informatie niet gepubliceerd.",
             rq=None, handmatig=True, changelog=None),
        dict(naam="Versievergelijking",
             desc="Nieuwe, gewijzigde en vervallen regels t.o.v. de vorige versie.",
             rq=None, handmatig=False, changelog="changelog arceringen"),
    ],
    "Lijntypes": [
        dict(naam="Niet-bestaand lijntype in object",
             desc="Controleer of er naar een niet-bestaand lijntype wordt verwezen.",
             rq=_rq("laces-controle_nietBestaande_lijntype_in_object"), handmatig=False,
             changelog="deels (intern berekend, niet in de interface getoond)"),
        dict(naam="SHAPES in NLCS.SHX",
             desc="Alle SHAPES die bij een lijntype genoemd worden, komen voor in <code>NLCS.SHX</code>.",
             rq=None, handmatig=True, changelog=None),
        dict(naam=".LIN-bestanden",
             desc="Controleer of de <code>.LIN</code>-bestanden goed zijn.",
             rq=None, handmatig=True, changelog=None),
        dict(naam=".SHX-bestand",
             desc="Controleer of het <code>.SHX</code>-bestand compleet is.",
             rq=None, handmatig=True, changelog=None),
        dict(naam="Informatie-attributen volledig",
             desc="Alle velden van een status moeten zijn ingevuld, anders wordt deze informatie niet gepubliceerd.",
             rq=None, handmatig=True, changelog=None),
        dict(naam="Versievergelijking",
             desc="Nieuwe, gewijzigde en vervallen regels t.o.v. de vorige versie.",
             rq=None, handmatig=False, changelog="changelog lijntypes"),
    ],
}

# Release-brede controles (sectie "Overige controles").
OVERIG = [
    dict(naam="Aspecten aan waardelijst koppelen",
         desc="Aspecten (Status en Discipline) moeten in de beheeromgeving aan een waardelijst gekoppeld worden; anders wordt het NLCS-object niet gepubliceerd.",
         rq=None, handmatig=True, changelog=None),
    dict(naam="Outputtabellen nalopen",
         desc="De outputtabellen per hoofdgroep en per tabel nalopen (checklist AL…ZZ, Abibliotheken…all_objects).",
         rq=None, handmatig=True, changelog="per-hoofdgroep changelogs ondersteunen dit nalopen"),
    dict(naam="Afwijkende URI's",
         desc="Alle URI's moeten binnen de namespace <code>http://digitalbuildingdata.tech/nlcs/def/</code> passen.",
         rq=_rq("controle_property_afwijkendeURIs"), handmatig=False, changelog=None),
    dict(naam="Publicatie-overzicht",
         desc="Welke tabellen en changelogs per hoofdgroep gepubliceerd zijn (HTML-kaart + Markdown voor issues).",
         rq=None, handmatig=False, changelog="tabblad Overzicht"),
]


def _esc(s) -> str:
    return _html.escape("" if s is None else str(s), quote=True)


def _descriptions(ot_html) -> dict:
    """Haal per controlenummer de beschrijving op uit ot_html (_D_*)."""
    out = {}
    for nr, _naam, dconst, _warn in CATALOG:
        txt = getattr(ot_html, dconst, None) if dconst else None
        if not txt:
            txt = INLINE_DESC.get(nr, "")
        out[nr] = txt
    return out


def _waar_cell(nr: int) -> str:
    """De cel 'waar uitgevoerd' voor een catalogusnummer."""
    info = RUN.get(nr, {})
    parts = []
    rq = info.get("rq")
    if rq:
        parts.append(f'Script <a href="{rq[1]}"><code>{_esc(rq[0])}.rq</code></a>')
    if info.get("handmatig"):
        parts.append("Handmatig")
    cl = info.get("changelog")
    if cl:
        parts.append(f"Changelog-tool: {_esc(cl)}")
    if not parts:
        return '<span class="kc-none">&mdash;</span>'
    return " &middot; ".join(parts)


def _extra_li(e: dict) -> str:
    """Eén <li> voor een handmatige/overige controle (desc mag HTML bevatten)."""
    waar = []
    rq = e.get("rq")
    if rq:
        waar.append(f'Script <a href="{rq[1]}"><code>{_esc(rq[0])}.rq</code></a>')
    if e.get("handmatig"):
        waar.append("Handmatig")
    cl = e.get("changelog")
    if cl:
        waar.append(f"Changelog-tool: {_esc(cl)}")
    waarstr = (' <span class="kc-waar">[' + " &middot; ".join(waar) + "]</span>") if waar else ""
    desc = e.get("desc") or ""
    body = f" &mdash; {desc}" if desc else ""
    return f'<b>{_esc(e["naam"])}</b>{body}{waarstr}'


def build_md_block(ot_html, version: str = "", ot_compare=None) -> str:
    """Bouw het HTML-blok dat tussen de CONTROLETABELLEN-markers in 5.md komt."""
    desc = _descriptions(ot_html)
    for nr, extra in dict(CATALOG_COLS).items():
        if extra:
            desc[nr] = desc.get(nr, "") + extra
    fv = _fasevis_cols_html(ot_compare)
    if fv:
        desc[2] = desc.get(2, "") + fv

    warnset = {nr for nr, _n, _d, w in CATALOG if w}
    naam_van = {nr: naam for nr, naam, _d, _w in CATALOG}
    tbl_by_name = {name: (bestand, rows) for name, bestand, rows in TABLES}

    out = []
    out.append('<p class="note">Per tabel-type en per (groep) kolomkop: welke '
               'genummerde controle de changelog-controletool uitvoert (met de uitleg '
               'uit de tool zelf), plus <b>waar</b> de controle wordt uitgevoerd. Dit '
               'blok wordt gegenereerd door <code>/controle-overzicht</code>.</p>')
    out.append('<p class="kc-legenda">Blauw nummer = fout-controle (telt mee in het '
               'publicatie-overzicht). Oker = waarschuwing (telt niet als fout). De '
               'uitleg komt rechtstreeks uit de controletool.</p>')

    for name, anchor, titel in MD_MAIN:
        bestand, rows = tbl_by_name[name]
        # bestand bevat al HTML-entities (&lt;HG&gt;); niet nogmaals escapen.
        out.append(f'<h3 id="{anchor}">{_esc(titel)} '
                   f'<span class="kc-file">({bestand})</span></h3>')
        out.append('<table class="kc-co"><thead><tr>'
                   '<th style="width:20%">kolom(men)</th>'
                   '<th style="width:3%">nr</th>'
                   '<th style="width:17%">controle</th>'
                   '<th>uitleg</th>'
                   '<th style="width:21%">waar uitgevoerd</th></tr></thead><tbody>')
        for cols, nrs, note in rows:
            colhtml = " ".join(f"<code>{_esc(c)}</code>" for c in cols)
            if note:
                colhtml += f'<div class="kc-colnote">{_esc(note)}</div>'
            if not nrs:
                out.append(
                    f'<tr><td class="kc-cols">{colhtml}</td>'
                    f'<td class="kc-nrcell"><span class="kc-none">&mdash;</span></td>'
                    f'<td colspan="3"><span class="kc-none">geen specifieke controle'
                    f'</span></td></tr>')
                continue
            span = len(nrs)
            for i, n in enumerate(nrs):
                wc = ' warn' if n in warnset else ''
                nrbadge = f'<span class="kc-nrpill{wc}" title="controle {n}">{n}</span>'
                cells = ''
                if i == 0:
                    cells = f'<td class="kc-cols" rowspan="{span}">{colhtml}</td>'
                cells += (f'<td class="kc-nrcell">{nrbadge}</td>'
                          f'<td class="kc-nm">{_esc(naam_van.get(n, ""))}</td>'
                          f'<td class="kc-uitleg">{desc.get(n, "")}</td>'
                          f'<td class="kc-waar">{_waar_cell(n)}</td>')
                out.append(f'<tr>{cells}</tr>')
        out.append('</tbody></table>')

        extras = EXTRA.get(name)
        if extras:
            out.append('<p class="kc-extra-h"><b>Handmatige en overige controles</b></p>')
            out.append('<ul class="kc-extra">')
            for e in extras:
                out.append(f'<li>{_extra_li(e)}</li>')
            out.append('</ul>')

    out.append('<h3 id="kc-overig">Overige controles</h3>')
    out.append('<p class="note">Controles die niet bij één tabel horen maar de release '
               'als geheel betreffen.</p>')
    out.append('<ul class="kc-extra">')
    for e in OVERIG:
        out.append(f'<li>{_extra_li(e)}</li>')
    out.append('</ul>')
    out.append('<p class="note">De overige tabellen &mdash; symbool-/arceringbibliotheken, '
               'bewerkingen, disciplines, hoofdgroepen, lijnkleuren, lijnweights en '
               'statussen &mdash; hebben nog geen specifieke geautomatiseerde controle.</p>')
    if version:
        out.append(f'<p class="kc-legenda">Gegenereerd voor versie {_esc(version)}.</p>')
    return "\n".join(out)


_START_RE = re.compile(
    r"(<!--\s*CONTROLETABELLEN:START.*?-->)(.*?)(<!--\s*CONTROLETABELLEN:END\s*-->)",
    re.S)


def inject_into_md(md_path: str, block: str) -> None:
    with open(md_path, encoding="utf-8") as fh:
        text = fh.read()
    if not _START_RE.search(text):
        raise SystemExit(
            "FOUT: de markers <!-- CONTROLETABELLEN:START --> ... "
            "<!-- CONTROLETABELLEN:END --> ontbreken in " + md_path)
    new = _START_RE.sub(lambda m: m.group(1) + "\n" + block + "\n" + m.group(3), text)
    with open(md_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new)


def _base_dir() -> str:
    """Map om vanaf omhoog te zoeken: de exe-map als bevroren, anders de scriptmap."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _default_md() -> str:
    """Zoek vanaf de exe-/scriptmap omhoog naar docs/managementmanual/5.md."""
    d = _base_dir()
    for _ in range(8):
        cand = os.path.join(d, "docs", "managementmanual", "5.md")
        if os.path.exists(cand):
            return cand
        nd = os.path.dirname(d)
        if nd == d:
            break
        d = nd
    # terugval: relatief t.o.v. de scriptmap (beheer/controle_overzicht/)
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.abspath(os.path.join(
        here, "..", "..", "docs", "managementmanual", "5.md"))


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

    ap = argparse.ArgumentParser(
        description="Werk de sectie 'Controletabellen' in de beheerhandleiding "
                    "(docs/managementmanual/5.md) bij.")
    ap.add_argument("--md", default=None,
                    help="Pad naar het hoofdstukbestand met de "
                         "CONTROLETABELLEN-markers (default: "
                         "docs/managementmanual/5.md).")
    ap.add_argument("--version", default="", help="Versielabel (cosmetisch).")
    ap.add_argument("--open", action="store_true",
                    help="Open het bijgewerkte .md-bestand na afloop in de editor.")
    ap.add_argument("--print", dest="to_stdout", action="store_true",
                    help="Druk het gegenereerde blok af op stdout i.p.v. te injecteren.")
    args = ap.parse_args()

    ot_html = _import_ot_html()
    ot_compare = _import_ot_compare()
    block = build_md_block(ot_html, args.version, ot_compare)

    if args.to_stdout:
        print(block)
        return 0

    md = os.path.abspath(args.md or _default_md())
    inject_into_md(md, block)

    n_fout = sum(1 for _n, _nm, _d, w in CATALOG if not w)
    n_warn = sum(1 for _n, _nm, _d, w in CATALOG if w)
    n_extra = sum(len(v) for v in EXTRA.values()) + len(OVERIG)
    print(f"OK: {len(CATALOG)} genummerde controles ({n_fout} fout + {n_warn} "
          f"waarschuwing) + {n_extra} handmatige/overige, {len(MD_MAIN)} tabel-typen "
          f"-> {md}", file=sys.stderr)

    if args.open:
        try:
            os.startfile(md)                  # noqa: S606 (Windows)
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
