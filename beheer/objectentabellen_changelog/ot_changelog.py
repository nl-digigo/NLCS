"""ot_changelog.py - headless genereer-engine voor de tabellen-changelogs.

Bevat de profielen (PROFILES) en de volledige genereer-logica die voorheen in de
tkinter-worker van ot_gui.py zat, nu als pure functies zodat zowel de GUI als de
console-skills (changelog_cli.py) ze kunnen aanroepen - EEN bron van waarheid.

  build_worklist(profile, new_dir, old, version_new)
      -> (pairs, combined_new, only_new, only_old)
  generate(profile, *, new_dir, old, out_dir, pub_root="", objecten_dir="",
           symbols_dir="", symbols_old_dir="", version_new, version_old,
           only_codes=None, open_after=False, log=print)
      -> (made, files, first)   # schrijft per hoofdgroep de twee HTML's

De vergelijk-/HTML-opbouw komt 1-op-1 uit ot_compare + ot_html.
"""

import glob
import html
import os
import re
from urllib.parse import quote

import ot_compare
import ot_html


PROFILES = [
    {
        "key": "obj",
        "label": "Objectentabellen",
        "match_key": "objectURI",
        # gedeelde mappen (blok 'Locaties'): rol -> sleutel in app.loc
        "locations": {"new": "obj_new", "old": "obj_old"},
        # verberg het blok status..streepje3 én de losse kolom 'streepje2'
        # (een '-'-scheidingsteken dat ná streepje3 in de query staat en dus
        # buiten het bereik viel)
        "visible": lambda headers: [
            i for i in ot_html.hide_range_indices(headers, "status", "streepje3")
            if headers[i] != "streepje2"],
        # vrij zoekveld voor omschrijving, laagnaam en URI's; rest = keuzelijst
        "text_search": lambda h: h in ("omschrijving", "laagnaam")
        or "uri" in h.lower(),
        # markeer in de changelog elk vervallen object waarvan de naam
        # (deze kolom) ook voorkomt in de nieuwe release (waarschijnlijk
        # hernoemd/vervangen: nieuwe URI + ID)
        "deleted_name_check": "omschrijving",
        # sobject/aobject: als de OUDE (5.0) waarde een lange puntkomma-lijst was
        # ('multiple links'), neem dan aan dat de waarde gelijk is gebleven en toon
        # alleen de nieuwe (5.2) waarde i.p.v. een schijnwijziging. Zelfde kolommen
        # als de 'multiple links'-weergave in ot_html.
        "multilink_cols": ot_html._MULTI_LINK_COLS,
        # Status/discipline-placeholders zijn gelijkwaardig tussen 5.0 en 5.2
        # (status-/discipline-onafhankelijk, m.n. AL): '*'=='X', '**'=='XX' en in de
        # laagnaam '*_**_'=='X_XX_'. Zo'n verschil telt niet als wijziging.
        "equiv_prefix": {"laagnaam": ["*_**_", "X_XX_"],
                         "status": ["*", "X"], "discipline": ["**", "XX"]},
        # Pure scheidingsteken-kolommen ('_' en '-'; 5.0 bevat soms "'-"): een
        # verschil hierin mag een rij niet 'gewijzigd' maken.
        "ignore_change_cols": ["underscore", "underscore2", "underscore3",
                               "underscore4", "underscore5", "underscore6",
                               "underscore7", "underscore8",
                               "streepje", "streepje2", "streepje3"],
        # volledige tabel op één pagina tonen (geen paginering van 25 rijen);
        # alle rijen scrollen in het venster met bevroren kop
        "single_page": True,
    },
    {
        "key": "sym",
        "label": "Symbolentabellen",
        "match_key": "symboolURI",
        "locations": {"new": "sym_new", "old": "sym_old",
                      "dwg_new": "dwg_new", "dwg_old": "dwg_old",
                      "objecten": "obj_new"},
        # toon deze kolommen; URI's achteraan (de zoekfilter/svg-kolommen komen
        # vooraan als front_columns in de volledige tabel)
        "visible": lambda headers: ot_html.show_names_ordered(
            headers, ["sbibliotheek", "fase", "id", "symbool", "optie",
                      "symboolURI"]),
        # vrij zoekveld voor URI's, symbool en id; rest (sbibliotheek, fase,
        # optie) = keuzelijst
        "text_search": lambda h: "uri" in h.lower() or h in ("symbool", "id"),
        # symbolen: extra map met de nieuwe .dwg's + svg/.dwg-kolommen in de changelog
        "needs_symbol_files": True,
        "symbol_name_col": "symbool",
        # zoekfilter-kolom (vooraan in de volledige tabel): welke sobject-term uit
        # de objectentabel het symbool vindt; svg-kolom erbij.
        "needs_objecten": True,
        "objecten_col": "sobject",
        "zoekfilter_name_col": "symbool",
        "zoekfilter_scope": "per_code",
        "front_svg": True,
        # symbolen-changelog sorteerbaar op elke kolom (DataTables)
        "sortable_changelog": True,
        # rijen groeperen per zoekfilter (sobject-term) en binnen die groep
        # alfabetisch op symboolnaam, zowel in de volledige tabel als de changelog
        "group_by_zoekfilter": True,
        # oude versie = één grote CSV; scope per bibliotheek zodat 'vervallen'
        # beperkt blijft tot dezelfde hoofdgroep
        "old_is_file": True,
        "scope_col": "sbibliotheek",
        # Nieuw mag óók één gecombineerd bestand zijn (symbolen-<versie>.csv); dat
        # wordt dan intern per hoofdgroep vergeleken. Zonder dit veld verwacht de
        # tool losse per-hoofdgroep-bestanden.
        "combined_stem": "symbolen",
        # sbibliotheek = 'S' + hoofdgroepcode: 'S' eraf bij het splitsen van CO
        "scope_strip_s": True,
        # in de HTML-tabellen de kolomkop 'fase' tonen als 'status'
        "header_labels": {"fase": "status"},
        # volledige tabel op één pagina tonen (geen paginering van 25 rijen)
        "single_page": True,
    },
    {
        "key": "lijn",
        "label": "Lijntypes",
        "match_key": "lijntypeURI",
        "locations": {"new": "lijn_new", "old": "lijn_old"},
        # toon de informatieve kolommen (in CSV-volgorde); finalCleanName weg.
        # id blijft zichtbaar (elke tabel toont het ID-nummer).
        "visible": lambda headers: ot_html.show_names_indices(
            headers, ["lijntypeURI", "id", "hoofdgroep", "omschrijving", "fase",
                      "optie", "autocaddef"]),
        # vrij zoekveld voor URI, id, omschrijving en autocaddef; rest = keuzelijst
        "text_search": lambda h: h in ("omschrijving", "autocaddef", "id")
        or "uri" in h.lower(),
        # oude versie = één grote CSV met alle lijntypes; scope op hoofdgroep zodat
        # 'vervallen' beperkt blijft tot de vergeleken hoofdgroep
        "old_is_file": True,
        "combined_stem": "lijntypes",
        "scope_col": "hoofdgroep",
        # hoofdgroep bevat de code al letterlijk (BV, BC, ...); NIET de 'S' strippen
        # (anders wordt bijv. 'SB' foutief 'B'). Verzamelbestand CO valt zo net als
        # bij symbolen uiteen in aparte hoofdgroep-bestanden.
        "scope_strip_s": False,
        # De generieke lijnen 'CONTINUOUS' en 'V-CONTINUOUS-SO' komen uit een andere
        # publicatie; neem ze op met blanco fase/optie/autocaddef (die kolommen aan
        # beide kanten leegmaken zodat ze niet als wijziging tellen).
        "blank_spec": {
            "match_col": "omschrijving",
            "values": {"CONTINUOUS", "V-CONTINUOUS-SO"},
            "columns": ["fase", "optie", "autocaddef"],
        },
        # In de changelog helemaal GEEN wijzigingen tonen voor deze generieke
        # lijnen (geen gewijzigde cellen, niet groen 'nieuw', niet 'vervallen').
        "suppress_change": {
            "match_col": "omschrijving",
            "values": {"CONTINUOUS", "V-CONTINUOUS-SO"},
        },
        # Verzamelbestand (CO): de generieke lijntypes (lege hoofdgroep) vallen
        # bij het splitsen buiten de hoofdgroep-bestanden. Draai ze dan toch uit
        # als eigen bestand onder de bestandscode (bijv. lijntypes-5-2-CO), en
        # sla voor een uitdraai met alleen generieke lijntypes de changelog over.
        "generic_fallback": True,
        # in de HTML-tabellen de kolomkop 'fase' tonen als 'status'
        "header_labels": {"fase": "status"},
        # volledige tabel op één pagina tonen (geen paginering van 25 rijen)
        "single_page": True,
    },
    {
        "key": "arc",
        "label": "Arceringen",
        "match_key": "arceringURI",
        "locations": {"new": "arc_new", "old": "arc_old",
                      "objecten": "obj_new"},
        # toon de informatieve kolommen (in CSV-volgorde); searchterm,
        # abibliotheekURI en finalCleanName weglaten
        "visible": lambda headers: ot_html.show_names_indices(
            headers, ["arceringURI", "abibliotheek", "fase", "id", "arcering",
                      "optie", "schaal", "vrkl_kort", "vrkl_lang", "fileURL"]),
        # vrij zoekveld voor URI, arcering, id, de verklaringen en de fileURL;
        # rest (abibliotheek, fase, optie, schaal) = keuzelijst
        "text_search": lambda h: h in ("arcering", "vrkl_kort", "vrkl_lang",
                                       "id", "fileURL") or "uri" in h.lower(),
        # zoekfilter-kolom (vooraan in de volledige tabel): welke aobject-term uit
        # de objectentabellen de arcering vindt. Arceringen zijn één gedeelde groep,
        # dus de termen komen uit ALLE objectentabellen samen.
        "needs_objecten": True,
        "objecten_col": "aobject",
        "zoekfilter_name_col": "arcering",
        "zoekfilter_scope": "all",
        "front_svg": False,
        # rijen groeperen per zoekfilter (aobject-term) en binnen die groep
        # alfabetisch op arceringnaam; DataTables sorteert op de zoekfilter-kolom
        "group_by_zoekfilter": True,
        # oude versie = één grote CSV met alle arceringen; scope op abibliotheek
        # zodat 'vervallen' beperkt blijft tot de vergeleken groep
        "old_is_file": True,
        "combined_stem": "arceringen",
        "scope_col": "abibliotheek",
        # abibliotheek bevat de groepscode al letterlijk (ACO, ...); NIET strippen.
        # CO werkt als één hoofdgroep met groep 'ACO', dus geen split.
        "scope_strip_s": False,
        # in de HTML-tabellen de kolomkop 'fase' tonen als 'status'
        "header_labels": {"fase": "status"},
        # volledige tabel op één pagina tonen (geen paginering van 25 rijen)
        "single_page": True,
        # Verzamelbestand -> welke hoofdgroepen het dekt. Het CO-arceringbestand
        # bevat ACO (gedeelde constructie-arceringen -> CO) + AMW (-> MW). Door MW
        # hier mee te nemen blijft een verdwenen AMW-arcering als 'vervallen' in de
        # MW-changelog staan (ook als AMW uit de nieuwe versie is gehaald).
        "verzamel_hoofdgroepen": {"CO": ("CO", "MW")},
    },
]


def _dwg_cell(naam: str, dwg_stems: set) -> str:
    present = bool(naam) and naam.lower() in dwg_stems
    return ('<span class="dwg-ja">ja</span>' if present
            else '<span class="dwg-nee">nee</span>')


def _svg_cell(naam: str) -> str:
    if not naam:
        return ""
    # De svg's staan in een submap per bibliotheek, genoemd naar de bibliotheek-
    # code (SAM/SAL/SFC...). Die code is het eerste naamsegment dat met 'S'
    # begint: 'SAM-ASPUNTNUMMER-SO' -> ./SAM/. Symboolnamen kunnen een prefix
    # 'V-'/'B-' hebben ('V-SFC-PAAL_BETON_PREFAB_01-SO'); die segmenten beginnen
    # nooit met 'S', dus 'V-SFC-...' -> ./SFC/ (niet ./V/). De svg-BESTANDSnaam
    # blijft de volledige symboolnaam (incl. eventueel voorvoegsel).
    segs = naam.split("-")
    prefix = next((s for s in segs if s[:1].upper() == "S" and len(s) > 1), "")
    if not prefix:
        prefix = segs[0] if len(segs) > 1 else ""
    folder = ("./" + quote(prefix) + "/") if prefix else "./"
    href = folder + quote(naam + ".svg")
    alt = html.escape(naam, quote=True)
    return (f'<a href="{href}" target="_blank">'
            f'<img src="{href}" alt="{alt}" loading="lazy" '
            f'onerror="this.parentNode.style.display=\'none\'"></a>')


# Weergave van de hash-vergelijking (oude .dwg t.o.v. nieuwe .dwg).
_HASH_LABEL = {
    "identiek": '<span class="hash-gelijk">identiek</span>',
    "gewijzigd": '<span class="hash-wijz">inhoudelijk gewijzigd</span>',
    "alleen nieuw": '<span class="hash-neutraal">alleen nieuw</span>',
    "alleen oud": '<span class="hash-neutraal">alleen oud</span>',
}


def _hash_cell(naam: str, hash_status: dict) -> str:
    if not naam:
        return ""
    return _HASH_LABEL.get(hash_status.get(naam.lower(), ""), "")


def _zoekfilter_cell(naam: str, zoekfilters: dict) -> str:
    if not naam:
        return ""
    term = zoekfilters.get(naam.lower(), "")
    if not term:
        return '<span class="zf-geen">(geen)</span>'
    return f'<span class="zf-term">{html.escape(term)}</span>'


def _leftover_generic(result: dict, scope_col: str):
    """Deelresultaat met alleen de rijen zonder hoofdgroep (lege `scope_col`):
    de generieke lijntypes CONTINUOUS/V-CONTINUOUS-SO uit een verzamelbestand die
    bij het splitsen per hoofdgroep buiten de boot vallen. Geeft None als er geen
    zulke rijen zijn."""
    headers = result["headers"]
    if scope_col not in headers:
        return None
    bi = headers.index(scope_col)

    def empty_r(r):
        return not (r["cells"][bi]["value"] or "").strip()

    def empty_d(d):
        return not ((d[bi] if bi < len(d) else "") or "").strip()

    rows = [r for r in result["rows"] if empty_r(r)]
    deleted = [d for d in result["deleted"] if empty_d(d)]
    if not rows and not deleted:
        return None
    return {
        "headers": headers,
        "rows": rows,
        "deleted": deleted,
        "stats": {
            "new": sum(1 for x in rows if x["status"] == "new"),
            "changed": sum(1 for x in rows if x["status"] == "changed"),
            "deleted": len(deleted),
            "total_new": len(rows),
        },
    }


def _is_generic_only(result: dict, scope_col: str) -> bool:
    """True als geen enkele (gewone of vervallen) rij een hoofdgroep heeft: een
    uitdraai met uitsluitend generieke lijntypes. Voor zo'n uitdraai is geen
    changelog nodig."""
    headers = result["headers"]
    if scope_col not in headers or not (result["rows"] or result["deleted"]):
        return False
    bi = headers.index(scope_col)
    if any((r["cells"][bi]["value"] or "").strip() for r in result["rows"]):
        return False
    if any(((d[bi] if bi < len(d) else "") or "").strip()
           for d in result["deleted"]):
        return False
    return True


def _base_for_code(stem: str, code: str) -> str:
    """Vervang de laatste code in een bestandsnaam-stam door `code`.

    'symbolen-5-2-CO' + 'BC' -> 'symbolen-5-2-BC'. Gebruikt om bij het
    uiteenvallen van een verzamelbestand (CO) een naam per hoofdgroep te maken."""
    if not code:
        return stem
    left, sep, _last = stem.rpartition("-")
    return f"{left}-{code}" if sep else code


def _bib_of_stem(stem: str, known_bibs) -> str:
    """De bibliotheek-code die als los segment in een bestands-/symboolnaam staat.

    Symboolnamen kunnen een prefix hebben (bijv. 'V-SFC-PAAL...', 'B-SGC-...'),
    dus het EERSTE naam-segment is geen betrouwbare bibliotheek. We zoeken daarom
    welke bekende bibliotheek (uit de `sbibliotheek`-kolom, bijv. SFC/SGC/SAM) als
    hyphen-segment in de naam voorkomt; het eerste passende segment wint. Geeft ""
    als geen enkele bekende bibliotheek in de naam zit (dan hoort het .dwg-bestand
    niet bij een verwerkte hoofdgroep)."""
    if not stem or not known_bibs:
        return ""
    known = {b.upper() for b in known_bibs if b}
    for seg in stem.upper().split("-"):
        if seg in known:
            return seg
    return ""


def _symbol_extra_columns(result: dict, name_col: str, dwg_stems: set,
                          hash_status: dict = None,
                          zoekfilters: dict = None) -> list:
    """Bouw de extra changelog-kolommen voor de symbolen:
      1. 'zoekfilter'      : de sobject-term uit de objectentabel waarmee het
                             symbool gevonden wordt (langste voorvoegsel-match).
                             Alleen als `zoekfilters` is meegegeven.
      2. '.dwg aanwezig'   : ja/nee, of <symbool>.dwg in de nieuwe map (recursief)
                             gevonden is.
      3. '.dwg t.o.v. oud' : identiek / inhoudelijk gewijzigd (op basis van een
                             SHA-256 hash van het oude en nieuwe .dwg-bestand),
                             of 'alleen nieuw'/'alleen oud'. Alleen als
                             `hash_status` is meegegeven.
      4. 'svg'             : de svg als klikbare afbeelding via een relatief pad
                             (./<PREFIX>/<symbool>.svg, verondersteld naast de HTML).
    De bestandsnaam komt uit de kolom `name_col` (doorgaans 'symbool'). Elke kolom
    levert cellen voor de gewone rijen én voor de vervallen rijen (beide in de
    nieuwe-kolomindeling)."""
    headers = result["headers"]
    if name_col not in headers:
        return []
    ni = headers.index(name_col)

    def naam_of(row):      # gewone rij: cells[i]["value"]
        return (row["cells"][ni]["value"] or "").strip()

    def naam_of_del(drow):  # vervallen rij: platte lijst in nieuwe-indeling
        return (drow[ni] if ni < len(drow) else "" or "").strip()

    rows = result["rows"]
    deleted = result["deleted"]

    cols = []
    if zoekfilters is not None:
        cols.append({
            "header": "zoekfilter (sobject)",
            "cells": [_zoekfilter_cell(naam_of(r), zoekfilters) for r in rows],
            "deleted_cells": [_zoekfilter_cell(naam_of_del(d), zoekfilters)
                              for d in deleted],
        })

    cols.append({
        "header": ".dwg aanwezig",
        "cells": [_dwg_cell(naam_of(r), dwg_stems) for r in rows],
        "deleted_cells": [_dwg_cell(naam_of_del(d), dwg_stems) for d in deleted],
    })

    if hash_status is not None:
        cols.append({
            "header": ".dwg t.o.v. oud",
            "cells": [_hash_cell(naam_of(r), hash_status) for r in rows],
            "deleted_cells": [_hash_cell(naam_of_del(d), hash_status)
                              for d in deleted],
        })

    cols.append({
        "header": "svg",
        "cells": [_svg_cell(naam_of(r)) for r in rows],
        "deleted_cells": [_svg_cell(naam_of_del(d)) for d in deleted],
        "td_class": "svgcell",
    })
    return cols


def _front_columns(result: dict, name_col: str, zoekfilters: dict,
                   objecten_col: str, want_svg: bool) -> list:
    """Kolommen die VOORAAN in de volledige (basis-)tabel komen:
      1. 'zoekfilter (<objecten_col>)' : de sobject/aobject-term waarmee het
         symbool/de arcering gevonden wordt (langste voorvoegsel-match). Keuzelijst.
      2. 'svg' (alleen `want_svg`)      : de svg als klikbare afbeelding.
    De eerste kolom (zoekfilter) is sorteerbaar zodat DataTables' standaardsortering
    (kolom 0) blijft werken; de svg-kolom is niet sorteerbaar."""
    headers = result["headers"]
    if name_col not in headers:
        return []
    ni = headers.index(name_col)

    def naam(row):
        return (row["cells"][ni]["value"] or "").strip()

    rows = result["rows"]
    cols = []
    if zoekfilters is not None:
        cols.append({
            "header": f"zoekfilter ({objecten_col})",
            "cells": [_zoekfilter_cell(naam(r), zoekfilters) for r in rows],
            "filter": "select",
            "filter_values": [zoekfilters.get(naam(r).lower(), "") for r in rows],
        })
    if want_svg:
        cols.append({
            "header": "svg",
            "cells": [_svg_cell(naam(r)) for r in rows],
            "orderable": False,
            "td_class": "svgcell",
            "filter": "none",
        })
    return cols


def build_worklist(profile, new_dir, old, version_new):
    """Koppel de nieuwe en vorige bronnen per hoofdgroep (zoals ot_gui.on_scan).

    - old_is_file + combined_stem: nieuw is EEN gecombineerd bestand dat intern
      per hoofdgroep wordt uitgesplitst; `combined_new` = dat bestand.
    - old_is_file zonder combined: losse per-HG nieuw-bestanden tegen het grote
      oude bestand (pair_folder_to_file).
    - anders: map-tegen-map (pair_folders) + alleen-nieuw-hoofdgroepen.
    Retourneert (pairs{code:(nieuw, oud)}, combined_new, only_new, only_old).
    """
    old_is_file = bool(profile.get("old_is_file"))
    combined_new = ""
    pairs = {}
    only_new, only_old = [], []
    if old_is_file:
        stem = profile.get("combined_stem", "")
        vdash = (version_new or "").strip().replace(".", "-")
        combined = (ot_compare.combined_table_file(new_dir, stem, vdash)
                    if stem else "")
        if combined:
            combined_new = combined
            scope_col = profile.get("scope_col", "")
            strip_s = profile.get("scope_strip_s", True)
            codes = ot_compare.combined_hoofdgroepen(combined, scope_col, strip_s)
            pairs = {c: (combined, old) for c in codes}
        else:
            prs, only_new, only_old = ot_compare.pair_folder_to_file(new_dir, old)
            pairs = {code: (npath, opath) for code, npath, opath in prs}
    else:
        prs, only_new, only_old = ot_compare.pair_folders(new_dir, old)
        pairs = {code: (npath, opath) for code, npath, opath in prs}
    # Hoofdgroepen die alleen in de nieuwe versie bestaan: meenemen met lege oude
    # kant (changelog met alleen nieuwe regels). Alleen voor de map-koppeling.
    if not old_is_file:
        for code in only_new:
            np = ot_compare.find_csv_by_code(new_dir, code)
            if np:
                pairs[code] = (np, "")
    return pairs, combined_new, only_new, only_old


def generate(profile, *, new_dir, old, out_dir, pub_root="", objecten_dir="",
             symbols_dir="", symbols_old_dir="", version_new, version_old,
             only_codes=None, open_after=False, log=print):
    """Genereer per hoofdgroep de overzichtstabel + changelog voor EEN profiel.

    Dezelfde logica als de oude ot_gui-worker; voortgang via de `log`-callback.
    `only_codes` beperkt tot die hoofdgroep-codes (None = alle). Retourneert
    (made, files, first-HTML-pad)."""
    version_new = (version_new or "").strip()
    version_old = (version_old or "").strip()
    vdash = version_new.replace(".", "-")
    match_key = profile["match_key"]
    visible_fn = profile["visible"]
    text_search_fn = profile["text_search"]
    needs_files = profile.get("needs_symbol_files", False)
    symbol_name_col = profile.get("symbol_name_col", "")
    scope_col = profile.get("scope_col", "")
    scope_strip_s = profile.get("scope_strip_s", True)
    blank_spec = profile.get("blank_spec")
    suppress_change = profile.get("suppress_change")
    multilink_cols = profile.get("multilink_cols")
    generic_fallback = profile.get("generic_fallback", False)
    needs_objecten = profile.get("needs_objecten", False)
    objecten_col = profile.get("objecten_col", "")
    zf_name_col = profile.get("zoekfilter_name_col", "")
    zf_scope = profile.get("zoekfilter_scope", "per_code")
    front_svg = profile.get("front_svg", False)
    group_by_zf = profile.get("group_by_zoekfilter", False)

    pairs, combined_new, only_new, only_old = build_worklist(
        profile, new_dir, old, version_new)
    codes = sorted(pairs)
    if only_codes:
        want = {str(c).strip().upper() for c in only_codes if str(c).strip()}
        codes = [c for c in codes if c in want]
    selected = [(code, pairs[code][0], pairs[code][1])
                for code in codes if code in pairs]
    wanted_combined = None
    if combined_new and selected:
        wanted_combined = {c for c, _, _ in selected}
        selected = [("", combined_new, selected[0][2])]

    os.makedirs(out_dir, exist_ok=True)

    def dest_dir_for(hg):
        hgu = (hg or "").strip().upper()
        if pub_root and os.path.isdir(pub_root) and hgu:
            d = os.path.join(pub_root, hgu)
            os.makedirs(d, exist_ok=True)
            return d
        return out_dir

    class _Q:
        @staticmethod
        def put(item):
            kind, payload = item
            if kind == "log":
                log(payload)

    _queue_obj = _Q()
    if pub_root and os.path.isdir(pub_root):
        _queue_obj.put(("log",
            f"Bestanden gaan naar de hoofdgroep-submappen van "
            f"{pub_root}."))
    _queue_obj.put(("log", f"{len(selected)} hoofdgroep(en) verwerken: "
                     + ", ".join(c for c, _, _ in selected)))
    # Symbolen-.dwg's uit twee aparte mappen (elk recursief). De nieuwe
    # map voedt '.dwg aanwezig' + wees-controle; nieuw + oud samen
    # voeden de hash-vergelijking.
    dwg_map = {}            # {stem: relpad} in de nieuwe map
    new_abs = {}            # {stem: absoluut pad} nieuwe map
    old_abs = {}            # {stem: absoluut pad} oude map
    do_hash = False
    if needs_files:
        if not symbols_dir:
            _queue_obj.put(("log",
                "Geen map met nieuwe symbolen gekozen: '.dwg aanwezig' "
                "wordt overal 'nee', geen hash-vergelijking en geen "
                "wees-controle."))
        elif not os.path.isdir(symbols_dir):
            _queue_obj.put(("log",
                f"Let op: map nieuwe symbolen bestaat niet: {symbols_dir}"))
        else:
            dwg_map = ot_compare.dwg_index(symbols_dir)
            new_abs = {k: os.path.join(symbols_dir, v)
                       for k, v in dwg_map.items()}
            _queue_obj.put(("log",
                f"{len(dwg_map)} nieuwe .dwg-bestand(en) gevonden."))

        if not symbols_old_dir:
            _queue_obj.put(("log",
                "Geen map met oude symbolen gekozen: geen "
                "hash-vergelijking (kolom '.dwg t.o.v. oud' vervalt)."))
        elif not os.path.isdir(symbols_old_dir):
            _queue_obj.put(("log",
                f"Let op: map oude symbolen bestaat niet: "
                f"{symbols_old_dir}"))
        else:
            old_map = ot_compare.dwg_index(symbols_old_dir)
            old_abs = {k: os.path.join(symbols_old_dir, v)
                       for k, v in old_map.items()}
            do_hash = bool(new_abs)
            _queue_obj.put(("log",
                f"{len(old_map)} oude .dwg-bestand(en) gevonden."))

    # Objectentabellen voor de zoekfilter-kolom (sobject/aobject-term).
    use_zf = False
    if needs_objecten:
        if not objecten_dir:
            _queue_obj.put(("log",
                f"Geen map objectentabellen gekozen: kolom "
                f"'zoekfilter ({objecten_col})' wordt weggelaten."))
        elif not os.path.isdir(objecten_dir):
            _queue_obj.put(("log",
                f"Let op: map objectentabellen bestaat niet: "
                f"{objecten_dir}"))
        else:
            use_zf = True
            _queue_obj.put(("log",
                f"Zoekfilter: {objecten_col}-termen uit de "
                f"objectentabellen."))

    made = 0
    files = 0
    first = None
    # Voor de wees-controle: symbolen uit de VERWERKTE nieuwe tabellen
    # en de bijbehorende bibliotheek-voorvoegsels (bijv. SAM, SAL).
    all_symbols: set = set()
    processed_bibs: set = set()
    # Andere kant op: regels waarvoor GEEN .dwg-bestand bestaat.
    # (naam, hoofdgroepcode), run-breed verzameld.
    missing_dwg: list = []
    for code, new_path, old_path in selected:
        orig_base = os.path.splitext(os.path.basename(new_path))[0]
        full_result = ot_compare.compare(
            new_path, old_path, key=match_key, scope_col=scope_col,
            blank_spec=blank_spec, suppress_change=suppress_change,
            multilink_cols=multilink_cols,
            scope_code=code, scope_strip_s=scope_strip_s,
            scope_codes=profile.get("verzamel_hoofdgroepen",
                                         {}).get(code),
            equiv_prefix=profile.get("equiv_prefix"),
            ignore_change_cols=profile.get("ignore_change_cols"))

        # Verzamelbestand (CO) uiteen laten vallen in aparte
        # hoofdgroepen; gewone bestanden blijven één geheel.
        groups = ot_compare.split_result_by_bib(
            full_result, scope_col, strip_s=scope_strip_s)
        # Generieke lijntypes (lege hoofdgroep) vallen bij het splitsen
        # buiten de hoofdgroep-bestanden. Zet ze vooraan in ELKE
        # hoofdgroep-uitdraai (BC, MC, ...) én draai ze apart uit onder
        # de bestandscode (bijv. CO), zodat de generieke lijntypes
        # overal zichtbaar zijn en CO niet zonder lijntypes komt.
        if generic_fallback and len(groups) > 1:
            leftover = _leftover_generic(full_result, scope_col)
            if leftover:
                for _c, r in groups:
                    r["rows"] = leftover["rows"] + r["rows"]
                    r["deleted"] = leftover["deleted"] + r["deleted"]
                    r["stats"] = {
                        "new": sum(1 for x in r["rows"]
                                   if x["status"] == "new"),
                        "changed": sum(1 for x in r["rows"]
                                       if x["status"] == "changed"),
                        "deleted": len(r["deleted"]),
                        "total_new": len(r["rows"]),
                    }
                groups = groups + [(code, leftover)]
        multi = len(groups) > 1
        all_gcodes = {g for g, _ in groups}
        if multi:
            # Per hoofdgroep het aantal rijen tonen, zodat direct
            # zichtbaar is welke hoofdgroepen in het verzamelbestand
            # zitten (bijv. CO: ACO->CO en AMW->MW, elk apart).
            per = ", ".join(
                f"{ot_compare._canon_group_code(c, all_gcodes)} "
                f"({len(r['rows'])})" for c, r in groups)
            _queue_obj.put(("log",
                f"[{code}] verzameling hoofdgroepen -> {per}: "
                f"{len(groups)} aparte bestanden."))
            # Waarschuw als rijen geen herkenbare hoofdgroep hadden
            # en dus niet in een uitvoerbestand terechtkomen.
            assigned = sum(len(r["rows"]) + len(r["deleted"])
                           for _c, r in groups)
            total_in = (len(full_result["rows"])
                        + len(full_result["deleted"]))
            if assigned < total_in:
                _queue_obj.put(("log",
                    f"[{code}] LET OP: {total_in - assigned} rij(en) "
                    f"zonder herkenbare hoofdgroep (kolom "
                    f"'{scope_col}') vallen buiten de uitvoer."))

        for gcode, result in groups:
            # Arcering-/symbool-bibliotheekcode (ACO/AMW/SBC) terug-
            # vouwen naar de hoofdgroep (CO/MW/BC) voor bestandsnaam én
            # doelmap, zodat een A-geprefixte bibliotheek niet in een
            # eigen ACO/AMW-map belandt. AMW -> MW blijft los van
            # ACO -> CO (aparte groepen).
            gcode_c = (ot_compare._canon_group_code(gcode, all_gcodes)
                       if multi else gcode)
            if wanted_combined is not None:
                # Gecombineerd bestand: alleen de gekozen hoofdgroepen
                # schrijven; naam = <stem>-<HG> (orig_base heeft nog
                # geen hoofdgroep-code achteraan).
                if gcode_c not in wanted_combined:
                    continue
                base = f"{orig_base}-{gcode_c}"
            else:
                base = (_base_for_code(orig_base, gcode_c) if multi
                        else orig_base)
            if profile.get("key") == "obj":
                # De exporter noemt de objecten-CSV
                # 'objecten-<HG>-<versie>' (bijv. objecten-AL-5-2),
                # maar de publicatie/changelog gebruikt juist
                # 'objecten-<versie>-<HG>' (objecten-5-2-AL). Herorden
                # de bestandsnaam naar dat formaat, los van de CSV-naam.
                # Het obj-profiel heeft GEEN scope_col, dus `gcode_c` is
                # leeg; de hoofdgroep zit in `code` (uit de bestandsnaam)
                # — net als bij dest_dir_for(gcode_c if multi else code).
                hg = gcode_c if multi else code
                subj = orig_base.split("-")[0]
                base = (f"{subj}-{vdash}-{hg}" if vdash
                        else f"{subj}-{hg}")
            vis = visible_fn(result["headers"])
            text_cols = [h for h in result["headers"]
                         if text_search_fn(h)]
            s = result["stats"]

            extra_cols = None
            front_cols = None
            orphans_this = None
            hash_summary = ""

            # Zoekfilter-map (langste voorvoegsel-match) voor de
            # front-kolom in de volledige tabel; symbolen gebruiken 'm
            # ook in de changelog. Werkt voor symbolen (per hoofdgroep-
            # code) én arceringen (termen uit ALLE objectentabellen).
            zoekfilters = None
            if use_zf and zf_name_col in result["headers"]:
                zni = result["headers"].index(zf_name_col)
                zf_names = (
                    [r["cells"][zni]["value"] for r in result["rows"]]
                    + [d[zni] if zni < len(d) else ""
                       for d in result["deleted"]])
                if zf_scope == "all":
                    terms = ot_compare.collect_column_values_list(
                        objecten_dir, objecten_col)
                else:
                    # Hoofdgroep(en) uit de sbibliotheek-kolom; na het
                    # splitsen één per bestand. Termen uit de bijbe-
                    # horende objectentabel(len) samenvoegen.
                    codes_needed: set = set()
                    if scope_col in result["headers"]:
                        bi = result["headers"].index(scope_col)
                        for r in result["rows"]:
                            ch = ot_compare.sbib_to_code(
                                r["cells"][bi]["value"])
                            if ch:
                                codes_needed.add(ch)
                    if not codes_needed:
                        codes_needed = {gcode_c or code}
                    terms = []
                    missing = []
                    for ch in sorted(codes_needed):
                        ocsv = ot_compare.find_csv_by_code(
                            objecten_dir, ch)
                        if ocsv:
                            terms += ot_compare.column_values(
                                ocsv, objecten_col)
                        else:
                            missing.append(ch)
                    if missing:
                        _queue_obj.put(("log",
                            f"[{gcode_c or code}] geen objectentabel "
                            f"voor: {', '.join(missing)} (zoekfilter "
                            f"voor die groep leeg)."))
                zoekfilters = ot_compare.zoekfilter_map(
                    zf_names, terms)

            # Rijen groeperen per zoekfilter en binnen die groep
            # alfabetisch op symboolnaam. Eén keer op result['rows']
            # (en de vervallen rijen) sorteren, VÓÓR de front-/extra-
            # kolommen worden gebouwd, zodat alle afgeleide cellen
            # (die positioneel met de rijen meelopen) mee sorteren.
            # Zelfde volgorde als DataTables in de volledige tabel
            # (tekstsortering op de zoekfilter-kolom): een lege
            # zoekfilter sorteert vooraan.
            gname_col = zf_name_col or symbol_name_col
            if (group_by_zf and zoekfilters is not None
                    and gname_col in result["headers"]):
                gni = result["headers"].index(gname_col)

                def _grp_key_row(r, _i=gni):
                    nm = (r["cells"][_i]["value"] or "").strip()
                    term = zoekfilters.get(nm.lower(), "")
                    return (term.casefold(), nm.casefold())

                def _grp_key_del(d, _i=gni):
                    nm = (d[_i] if _i < len(d) else "" or "").strip()
                    term = zoekfilters.get(nm.lower(), "")
                    return (term.casefold(), nm.casefold())

                result["rows"].sort(key=_grp_key_row)
                result["deleted"].sort(key=_grp_key_del)

            # Front-kolommen (zoekfilter [+ svg]) voor de basis-tabel.
            if needs_objecten or front_svg:
                front_cols = _front_columns(
                    result, zf_name_col or symbol_name_col,
                    zoekfilters, objecten_col, front_svg) or None

            if needs_files:
                has_name = symbol_name_col in result["headers"]
                # symboolnamen (gewone + vervallen rijen) verzamelen
                names = []
                this_symbols: set = set()
                this_bibs: set = set()
                if has_name:
                    ni = result["headers"].index(symbol_name_col)
                    row_names = [r["cells"][ni]["value"]
                                 for r in result["rows"]]
                    names = row_names + [d[ni] if ni < len(d) else ""
                                         for d in result["deleted"]]
                    # Wees-scope: alleen de symbolen uit de VERWERKTE
                    # nieuwe tabellen tellen mee (exacte namen, incl.
                    # eventueel prefix). Vervallen rijen niet: een
                    # achtergebleven .dwg van een vervallen symbool is
                    # juist een wees.
                    for nm in row_names:
                        stem = (nm or "").strip().lower()
                        if stem:
                            this_symbols.add(stem)
                    # Bibliotheek uit de sbibliotheek-kolom (betrouw-
                    # baar). De symboolnaam kan een prefix hebben
                    # (V-SFC-..., B-SGC-...), dus het eerste naam-
                    # segment deugt NIET als bibliotheek.
                    if scope_col and scope_col in result["headers"]:
                        bcol = result["headers"].index(scope_col)
                        for r in result["rows"]:
                            sb = (r["cells"][bcol]["value"]
                                  or "").strip().upper()
                            if sb:
                                this_bibs.add(sb)
                    all_symbols |= this_symbols
                    processed_bibs |= this_bibs
                    # Andere kant op: regels van DEZE hoofdgroep
                    # waarvoor geen <symbool>.dwg in de map staat.
                    # Alleen zinvol als er een .dwg-map gekozen is.
                    if dwg_map:
                        for nm in row_names:
                            disp = (nm or "").strip()
                            if disp and disp.lower() not in dwg_map:
                                missing_dwg.append(
                                    (disp, gcode_c or code))

                # Wezen van DEZE hoofdgroep (bibliotheek) voor de
                # changelog: .dwg's van dezelfde bib(s) zonder regel.
                # Bib per .dwg via segment-match (prefix-proof).
                if has_name and dwg_map and this_bibs:
                    orphans_this = sorted(
                        ((stem, dwg_map[stem]) for stem in dwg_map
                         if _bib_of_stem(stem, this_bibs)
                         and stem not in this_symbols),
                        key=lambda t: t[0])

                hash_status = None
                if do_hash and has_name:
                    hash_status = ot_compare.dwg_hash_status(
                        names, new_abs, old_abs)
                    gew = sum(1 for v in hash_status.values()
                              if v == "gewijzigd")
                    ident = sum(1 for v in hash_status.values()
                                if v == "identiek")
                    hash_summary = (f", .dwg: {ident} identiek/"
                                    f"{gew} gewijzigd")

                extra_cols = _symbol_extra_columns(
                    result, symbol_name_col, dwg_map, hash_status,
                    zoekfilters)

            # Groeperen in de volledige tabel: DataTables sorteert op
            # de zoekfilter-kolom (front[0]) en, binnen die groep, op
            # de symboolnaam-kolom (DOM-index = #front + positie in
            # de zichtbare kolommen).
            full_order = None
            if (group_by_zf and zoekfilters is not None
                    and front_cols and gname_col in result["headers"]):
                gidx = result["headers"].index(gname_col)
                if gidx in vis:
                    symb_dom = len(front_cols) + vis.index(gidx)
                    full_order = [[0, "asc"], [symb_dom, "asc"]]

            full_html = ot_html.build_full_html(
                result, title=base, version_new=version_new,
                visible_indices=vis, text_columns=text_cols,
                front_columns=front_cols, order=full_order,
                paginate=not profile.get("single_page", False),
                header_labels=profile.get("header_labels"))

            # Doelmap = de gewone hoofdgroep. Alleen bij een ECHTE
            # split (verzamelbestand CO -> BC/FC/GC, multi) is `gcode`
            # de hoofdgroep; anders is `gcode` de scope-waarde uit het
            # bestand zelf (arceringen: abibliotheek 'AGW'/'ACO',
            # strip_s=False) en dat mag GEEN eigen mapje worden. Val
            # dan terug op de bestandscode (arceringen-5-2-GW -> 'GW').
            dest_dir = dest_dir_for(gcode_c if multi else code)
            full_path = os.path.join(dest_dir, f"{base}.html")
            with open(full_path, "w", encoding="utf-8") as f:
                f.write(full_html)

            # Een uitdraai met uitsluitend generieke lijntypes (geen
            # hoofdgroep-specifieke rijen) krijgt geen changelog.
            skip_changelog = (generic_fallback
                              and _is_generic_only(result, scope_col))
            # Vervallen objecten met een naamgenoot in de nieuwe
            # release markeren (waarschijnlijk hernoemd/vervangen:
            # nieuwe URI + ID). Naamvergelijking hoofdletter-ongevoelig.
            deleted_notes = None
            dnc = profile.get("deleted_name_check")
            if dnc and dnc in result["headers"] and result["deleted"]:
                ncol = result["headers"].index(dnc)
                new_names = {
                    row["cells"][ncol]["value"].strip().casefold()
                    for row in result["rows"]
                    if ncol < len(row["cells"])
                    and row["cells"][ncol]["value"].strip()}
                label = (f"naamgenoot in {version_new}"
                         if version_new
                         else "naamgenoot in de nieuwe release")
                deleted_notes = [
                    label if (ncol < len(drow) and drow[ncol].strip()
                              and drow[ncol].strip().casefold()
                              in new_names)
                    else None
                    for drow in result["deleted"]]

            if not skip_changelog:
                changelog_html = ot_html.build_changelog_html(
                    result, title=f"Changelog {base}",
                    version_new=version_new, version_old=version_old,
                    visible_indices=vis, extra_columns=extra_cols,
                    orphans=orphans_this, deleted_notes=deleted_notes,
                    header_labels=profile.get("header_labels"),
                    sortable=profile.get("sortable_changelog", False))
                changelog_path = os.path.join(
                    dest_dir, f"changelog-{base}.html")
                with open(changelog_path, "w", encoding="utf-8") as f:
                    f.write(changelog_html)

            if first is None:
                first = full_path
            wees_txt = (f", {len(orphans_this)} wees-.dwg"
                        if orphans_this else "")
            ngn = sum(1 for n in (deleted_notes or []) if n)
            naamgenoot_txt = (f", {ngn} met naamgenoot" if ngn
                              else "")
            if skip_changelog:
                _queue_obj.put(("log",
                    f"[{gcode_c or code}] {base}: alleen generieke "
                    f"lijntypes ({s['new'] + s['changed'] + s['deleted']}"
                    f" wijziging(en)) -> {base}.html "
                    f"(geen changelog nodig)"))
                files += 1
            else:
                _queue_obj.put(("log",
                    f"[{gcode_c or code}] {base}: {s['new']} nieuw, "
                    f"{s['changed']} gewijzigd, {s['deleted']} vervallen"
                    f"{naamgenoot_txt}{hash_summary}{wees_txt} -> "
                    f"{base}.html + changelog-{base}.html"))
                files += 2
            made += 1

    # De losse run-brede pagina's 'dwg-zonder-tabelregel.html' en
    # 'regel-zonder-dwg.html' worden NIET meer geschreven: die twee
    # controles staan al in het gecombineerde kwaliteitscontroles-
    # rapport (tabblad 'Controles'). De wees-.dwg-sectie ONDERAAN elke
    # hoofdgroep-changelog (orphans_this) blijft wel bestaan.

    return made, files, first
