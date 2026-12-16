"""controle_overzicht.py - genereert een HTML-overzicht van de NLCS-controles.

Beschrijft PER TABEL-TYPE (objecten, symbolen, arceringen, lijntypes + de
overige/overkoepelende tabellen) en PER (groep) KOLOMKOP welke controle(s) de
changelog-controletool uitvoert. De controles zijn GENUMMERD; bij herhaling in
een andere tabel wordt naar het nummer terugverwezen i.p.v. de beschrijving te
herhalen.

De controle-BESCHRIJVINGEN komen rechtstreeks uit `ot_html` (de `_D_*`-teksten
die ook in het publicatie-overzicht staan), zodat ze automatisch meelopen als een
controle wordt aangepast. Alleen de CATALOGUS (welke nummers bestaan) en de
MAPPING (welke kolom → welke controle) worden hier onderhouden: bij een
tool-wijziging pas je die op één plek aan en draai je de generator opnieuw.

Draaien:
    controle_overzicht.py [--out "<uitvoer.html>"] [--open]
"""

import argparse
import html as _html
import os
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
    """ot_compare importeren (voor FASE_VELDEN); zelfde vindlogica als ot_html.
    Mag ontbreken — dan vervalt de automatisch afgeleide kolomlijst."""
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
    ot_compare.FASE_VELDEN (fase B als sjabloon; fase-token → <f>)."""
    velden = getattr(ot_compare, "FASE_VELDEN", None) if ot_compare else None
    if not velden or "B" not in velden:
        return ""
    cols = []
    for veld in velden["B"]:
        parts = ["&lt;f&gt;" if p == "b" else p for p in veld.split("_")]
        cols.append("_".join(parts))
    codes = " ".join(f"<code>{c}</code>" for c in cols)
    return ("<div class=\"cols-note\"><b>Gecontroleerde kolommen</b> &mdash; per fase "
            "(f = b/n/v/t) &lsquo;heeft visualisatie&rsquo; als <b>alle</b> "
            f"van deze velden gevuld zijn: {codes}.</div>")


# Per controlenummer een expliciete kolomlijst onder de beschrijving in de
# catalogus (aangevuld door automatisch afgeleide lijsten in build_html).
CATALOG_COLS: dict[int, str] = {}


# --- CATALOGUS: (nr, naam, ot_html._D_-constante, is_waarschuwing) -----------
# Elke controle één keer genummerd. De beschrijving wordt uit ot_html gehaald via
# de genoemde _D_-constante (None = inline-tekst in INLINE_DESC hieronder).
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
# kolommen = lijst kolomkoppen (of groep-label); [nrs] = toepasselijke
# controlenummers (leeg = geen controle); note = korte toelichting (of None).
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
    ("Abibliotheken", "abibliotheken-&lt;versie&gt;.csv", [
        (["abibliotheekURI", "id", "abibliotheek", "omschrijving"], [],
         "nog geen specifieke controle"),
    ]),
    ("Sbibliotheken", "sbibliotheken-&lt;versie&gt;.csv", [
        (["sbibliotheekURI", "id", "sbibliotheek", "omschrijving"], [],
         "nog geen specifieke controle"),
    ]),
    ("Bewerkingen", "bewerkingen-&lt;versie&gt;.csv", [
        (["hoofdgroep", "bewerking"], [], "nog geen specifieke controle"),
    ]),
    ("Disciplines", "disciplines-&lt;versie&gt;.csv", [
        (["disciplineURI", "id", "code", "verklaring", "omschrijving"], [],
         "nog geen specifieke controle"),
    ]),
    ("Hoofdgroepen", "hoofdgroepen-&lt;versie&gt;.csv", [
        (["hoofdgroepURI", "id", "hoofdgroep", "afkorting"], [],
         "nog geen specifieke controle"),
    ]),
    ("Lijnkleuren", "lijnkleuren-&lt;versie&gt;.csv", [
        (["lijnkleurURI", "id", "fase", "nummer", "hex", "R", "G", "B", "optie"],
         [], "nog geen specifieke controle"),
    ]),
    ("Lijnweights", "lijnweights-&lt;versie&gt;.csv", [
        (["lijnweightURI", "id", "omschrijving", "unit", "lijngroep35", "dunner",
          "dikker", "microstation"], [], "nog geen specifieke controle"),
    ]),
    ("Statussen", "statussen-&lt;versie&gt;.csv", [
        (["statusURI", "id", "status", "omschrijving", "weergave_als"], [],
         "nog geen specifieke controle"),
    ]),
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
        # De _D_-teksten bevatten vaak een "Label: " voorloop + HTML (<code>…);
        # die laten we staan (al nette HTML).
        out[nr] = txt
    return out


_STYLE = """
  .wrap { max-width: 1100px; }
  h2.sect { margin-top: 2.2rem; border-bottom: 2px solid var(--dg-blue,#0a4a7a);
            padding-bottom: .2rem; }
  table.co { border-collapse: collapse; width: 100%; margin: .6rem 0 1.4rem; }
  table.co th, table.co td { border: 1px solid #c7d2dd; padding: 6px 9px;
            vertical-align: top; text-align: left; }
  table.co thead th { background: #eaf1fa; position: sticky; top: 0; }
  table.co td.cols code { background:#f2f5f9; padding:1px 4px; border-radius:3px; }
  table.co td.cols { background:#fafcff; }
  .colnote { margin-top:.35rem; font-size:.85em; color:#667; font-style:italic; }
  .nrcell { text-align:center; white-space:nowrap; }
  .nrpill { display:inline-block; min-width:1.6em; text-align:center;
           padding:0 5px; border-radius:10px;
           background:#0a4a7a; color:#fff; font-weight:600; }
  .nrpill.warn { background:#b8860b; }
  .none { color:#777; font-style:italic; }
  table.det td.nm2 { font-weight:600; }
  table.det td.uitleg { font-size:.93em; }
  table.det td.uitleg code { background:#f2f5f9; padding:1px 4px; border-radius:3px; }
  .legenda { font-size:.9em; color:#555; margin:.3rem 0 1rem; }
  .anchor { scroll-margin-top: 70px; }
  .cols-note { margin-top:.5rem; font-size:.92em; color:#334; }
  .cols-note code { background:#f2f5f9; padding:1px 4px; border-radius:3px; }
"""


def build_html(ot_html, version: str = "", ot_compare=None) -> str:
    desc = _descriptions(ot_html)
    warnset = {nr for nr, _n, _d, w in CATALOG if w}
    naam_van = {nr: naam for nr, naam, _d, _w in CATALOG}

    # Afgeleide kolomlijsten bij de uitleg voegen (bv. welke kolommen
    # Fasevisualisatie bekijkt), zodat ze overal waar de controle voorkomt zichtbaar
    # zijn en meelopen met de tool.
    for nr, extra in dict(CATALOG_COLS).items():
        if extra:
            desc[nr] = desc.get(nr, "") + extra
    fv = _fasevis_cols_html(ot_compare)
    if fv:
        desc[2] = desc.get(2, "") + fv  # Fasevisualisatie

    ver = f" &middot; versie {_esc(version)}" if version else ""
    body = [
        '<div class="wrap">',
        '<p class="info">Per tabel-type en per (groep) kolomkop: welke controle(s) de '
        'changelog-controletool uitvoert, <b>met de uitleg erbij in de tabel</b>. Heeft '
        'een kolom meerdere controles, dan staat elke controle op een eigen regel.'
        f'{ver}</p>',
        '<p class="legenda">Blauw nummer = fout-controle (telt mee in het '
        'publicatie-overzicht). Oker = waarschuwing (telt niet als fout). De uitleg komt '
        'uit de tool zelf (ot_html).</p>',
    ]

    # --- Per tabel: kolom(men) | nr | controle | uitleg ---
    for tabel, bestand, rows in TABLES:
        anchor = tabel.lower().replace(" ", "-")
        body.append(f'<h2 class="sect anchor" id="t-{anchor}">{_esc(tabel)} '
                    f'<span style="font-weight:400;font-size:.7em;color:#666">'
                    f'({_esc(bestand)})</span></h2>')
        body.append('<table class="co det"><thead><tr><th style="width:24%">kolom(men)'
                    '</th><th style="width:3%">nr</th><th style="width:20%">controle</th>'
                    '<th>uitleg</th></tr></thead><tbody>')
        for cols, nrs, note in rows:
            colhtml = " ".join(f"<code>{_esc(c)}</code>" for c in cols)
            if note:
                colhtml += f'<div class="colnote">{_esc(note)}</div>'
            if not nrs:
                body.append(
                    f'<tr><td class="cols">{colhtml}</td>'
                    f'<td class="nrcell"><span class="none">&mdash;</span></td>'
                    f'<td colspan="2"><span class="none">geen specifieke controle</span>'
                    f'</td></tr>')
                continue
            span = len(nrs)
            for i, n in enumerate(nrs):
                wc = ' warn' if n in warnset else ''
                nrbadge = f'<span class="nrpill{wc}" title="controle {n}">{n}</span>'
                cells = ''
                if i == 0:
                    cells = f'<td class="cols" rowspan="{span}">{colhtml}</td>'
                cells += (f'<td class="nrcell">{nrbadge}</td>'
                          f'<td class="nm2">{_esc(naam_van.get(n, ""))}</td>'
                          f'<td class="uitleg">{desc.get(n, "")}</td>')
                body.append(f'<tr>{cells}</tr>')
        body.append('</tbody></table>')

    body.append('</div>')

    return (ot_html._shell_head("Controle-overzicht", extra_style=_STYLE, cdn=False)
            + "\n".join(body)
            + ot_html._FOOTER)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

    ap = argparse.ArgumentParser(
        description="Genereer het HTML-overzicht van de NLCS-controles "
                    "(per tabel-type en kolomkop, genummerd).")
    ap.add_argument("--out", default=None,
                    help="HTML-uitvoerbestand (default: "
                         "docs/beheer/controle-overzicht.html in NLCSdev).")
    ap.add_argument("--version", default="", help="Versielabel voor in de titel.")
    ap.add_argument("--open", action="store_true",
                    help="Open het rapport na afloop in de browser.")
    args = ap.parse_args()

    ot_html = _import_ot_html()
    ot_compare = _import_ot_compare()
    html = build_html(ot_html, args.version, ot_compare)

    out = args.out
    if not out:
        # default: ...\NLCSdev\docs\beheer\controle-overzicht.html
        here = os.path.dirname(os.path.abspath(__file__))
        out = os.path.abspath(os.path.join(
            here, "..", "..", "docs", "beheer", "controle-overzicht.html"))
    out = os.path.abspath(out)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(html)

    n_fout = sum(1 for _n, _nm, _d, w in CATALOG if not w)
    n_warn = sum(1 for _n, _nm, _d, w in CATALOG if w)
    print(f"OK: {len(CATALOG)} controles ({n_fout} fout + {n_warn} waarschuwing), "
          f"{len(TABLES)} tabellen -> {out}", file=sys.stderr)

    if args.open:
        try:
            os.startfile(out)                 # noqa: S606 (Windows)
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
