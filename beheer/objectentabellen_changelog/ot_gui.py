"""
ot_gui.py - tkinter-venster voor de NLCS tabellen-changelog tool.

Twee tabbladen met dezelfde werkwijze, voor verschillende tabelsoorten:
  - Objectentabellen (match op objectURI; verbergt de kolommen status..streepje3)
  - Symbolentabellen (match op symboolURI; toont alleen symboolURI, sbibliotheek,
    fase, id, symbool, optie)

De versienamen (nieuw/oud) vul je maar één keer in; ze gelden voor beide
tabbladen. Per tabblad kies je de map met de nieuwe en de vorige versie, klik je
'Zoek hoofdgroepen' en vink je aan welke je vergelijkt (één, een paar of alle).
Per gekozen paar komen er twee HTML's:
  - <naam-inputfile>.html            : volledige tabel, sorteer/filter alle kolommen
  - changelog-<naam-inputfile>.html  : changelog met gekleurde wijzigingen

Instellingen worden onthouden via ot_config.
"""

import html
import glob
import os
import queue
import re
import threading
import webbrowser
from urllib.parse import quote

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import ot_compare
import ot_config
import ot_html
import gen_classificatie_html
import bgt_changelog
import gwsw_check
import docs_overview


# ---------------------------------------------------------------------------
# Profielen: wat verschilt er per tabelsoort
# ---------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------
# Herbruikbaar: scrollbare lijst met aanvinkvakjes
# ---------------------------------------------------------------------------
class ScrollableChecklist(ttk.Frame):
    """Een aanvinklijst met scrollbalk en 'Alles'/'Niets'-knoppen."""

    def __init__(self, master, title: str, height: int = 130):
        super().__init__(master)

        header = ttk.Frame(self)
        header.pack(fill="x")
        ttk.Label(header, text=title, font=("Segoe UI", 9, "bold")).pack(side="left")
        ttk.Button(header, text="Niets", width=6,
                   command=lambda: self.set_all(False)).pack(side="right")
        ttk.Button(header, text="Alles", width=6,
                   command=lambda: self.set_all(True)).pack(side="right")

        container = ttk.Frame(self)
        container.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(container, height=height, highlightthickness=1,
                                highlightbackground="#c8ccd0")
        scrollbar = ttk.Scrollbar(container, orient="vertical",
                                  command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self.inner.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.canvas.bind("<Enter>",
                         lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>",
                         lambda e: self.canvas.unbind_all("<MouseWheel>"))

        self.vars: dict[str, tk.BooleanVar] = {}

    def _wheel(self, event) -> None:
        self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def set_items(self, items: list[str], checked=None) -> None:
        checked = set(checked or [])
        for widget in self.inner.winfo_children():
            widget.destroy()
        self.vars = {}
        for item in items:
            var = tk.BooleanVar(value=(item in checked))
            ttk.Checkbutton(self.inner, text=item, variable=var).pack(anchor="w")
            self.vars[item] = var

    def checked(self) -> list[str]:
        return [name for name, var in self.vars.items() if var.get()]

    def set_all(self, value: bool) -> None:
        for var in self.vars.values():
            var.set(value)


# ---------------------------------------------------------------------------
# Eén tabblad voor één tabelsoort
# ---------------------------------------------------------------------------
class TableTab(ttk.Frame):
    def __init__(self, master, app: "App", profile: dict):
        super().__init__(master, padding=10)
        self.app = app
        self.profile = profile
        self._queue: queue.Queue = queue.Queue()
        self.pairs: dict[str, tuple[str, str]] = {}   # code -> (nieuw, oud)
        self._combined_new = ""   # gezet als 'nieuw' één gecombineerd bestand is

        self._build()

    # -- opbouw ------------------------------------------------------------
    def _build(self) -> None:
        self.old_is_file = bool(self.profile.get("old_is_file"))

        # De mappen staan in het gedeelde tabblad 'Locaties'; hier alleen een
        # korte herinnering welke velden dit tabblad gebruikt.
        info = ttk.Frame(self)
        info.pack(fill="x")
        ttk.Label(
            info, foreground="#555",
            text="Vul de mappen in op het tabblad 'Locaties'; kies hier de "
                 "hoofdgroepen en klik 'Genereer'.").pack(anchor="w")

        groups = ttk.LabelFrame(self, text="Hoofdgroepen (kies wat je vergelijkt)",
                                padding=8)
        groups.pack(fill="both", expand=True, pady=8)
        top = ttk.Frame(groups)
        top.pack(fill="x")
        ttk.Button(top, text="Zoek hoofdgroepen", command=self.on_scan
                   ).pack(side="left")
        self.scan_status_var = tk.StringVar(
            value="Vul de mappen in bij 'Locaties' en klik 'Zoek hoofdgroepen'.")
        ttk.Label(top, textvariable=self.scan_status_var, foreground="#555"
                  ).pack(side="left", padx=10)
        self.code_list = ScrollableChecklist(groups, "Hoofdgroep-codes")
        self.code_list.pack(fill="both", expand=True, pady=(8, 0))

        out = ttk.Frame(self)
        out.pack(fill="x")
        self.gen_btn = ttk.Button(out, text="Genereer HTML's",
                                  command=self.on_generate)
        self.gen_btn.pack(side="right")
        # Alleen voor symbolen (front_svg): ontbrekende SVG's opsporen én maken,
        # plus SVG's vernieuwen van symbolen waarvan de .dwg is gewijzigd.
        self.svg_btn = None
        self.changed_btn = None
        self.import_btn = None
        if self.profile.get("front_svg"):
            self.svg_btn = ttk.Button(out, text="Genereer ontbrekende SVG's",
                                      command=self.on_generate_svgs)
            self.svg_btn.pack(side="right", padx=(0, 6))
            self.changed_btn = ttk.Button(
                out, text="Vernieuw SVG's van gewijzigde symbolen",
                command=self.on_generate_changed_svgs)
            self.changed_btn.pack(side="right", padx=(0, 6))
            # Wees-.dwg's (wel .dwg, niet in de tabel) als IMPORT-xlsx per HG.
            self.import_btn = ttk.Button(
                out, text="Genereer IMPORT-symbolen (ontbrekend in tabel)",
                command=self.on_generate_symbol_import)
            self.import_btn.pack(side="right", padx=(0, 6))

        logframe = ttk.LabelFrame(self, text="Voortgang", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=7, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    # -- config ------------------------------------------------------------
    def load_cfg(self, codes) -> None:
        """Alleen de aangevinkte hoofdgroep-codes worden per tabblad onthouden;
        de mappen komen uit het gedeelde 'Locaties'-tabblad (app.loc)."""
        self._saved_codes = list(codes or [])
        if os.path.isdir(self._loc("new")) and self._old_ok():
            self.on_scan(silent=True)

    def collect_cfg(self) -> dict:
        return {"codes": self.code_list.checked()}

    # -- helpers -----------------------------------------------------------
    def _loc(self, role: str) -> str:
        """De gedeelde locatie voor een rol ('new'/'old'/'dwg_new'/...) van dit
        profiel, uit app.loc. Lege string als de rol niet bestaat."""
        key = self.profile.get("locations", {}).get(role)
        return self.app.loc[key].get().strip() if key else ""

    def _logmsg(self, msg: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _old_ok(self) -> bool:
        old = self._loc("old")
        return os.path.isfile(old) if self.old_is_file else os.path.isdir(old)

    # -- hoofdgroepen zoeken ----------------------------------------------
    def on_scan(self, silent: bool = False) -> None:
        new_dir = self._loc("new")
        old = self._loc("old")
        if not (os.path.isdir(new_dir) and self._old_ok()):
            if not silent:
                msg = ("Vul bij 'Locaties' een geldige map voor de nieuwe versie "
                       "én een CSV-bestand voor de vorige versie in."
                       if self.old_is_file
                       else "Vul bij 'Locaties' een geldige map voor de nieuwe "
                       "én de vorige versie in.")
                messagebox.showwarning("Locaties ontbreken", msg)
            return

        self._combined_new = ""
        if self.old_is_file:
            # Nieuw mag losse per-hoofdgroep-bestanden zijn OF één gecombineerd
            # bestand (symbolen-<versie>.csv). Bij een gecombineerd bestand leiden
            # we de hoofdgroepen uit de scope-kolom af; de vergelijking draait dan
            # één keer op het hele bestand en wordt per hoofdgroep uitgesplitst.
            stem = self.profile.get("combined_stem", "")
            vdash = self.app.version_new_var.get().strip().replace(".", "-")
            combined = (ot_compare.combined_table_file(new_dir, stem, vdash)
                        if stem else "")
            if combined:
                self._combined_new = combined
                scope_col = self.profile.get("scope_col", "")
                strip_s = self.profile.get("scope_strip_s", True)
                codes = ot_compare.combined_hoofdgroepen(combined, scope_col, strip_s)
                self.pairs = {c: (combined, old) for c in codes}
                only_new, only_old = [], []
            else:
                pairs, only_new, only_old = ot_compare.pair_folder_to_file(new_dir, old)
                self.pairs = {code: (npath, opath) for code, npath, opath in pairs}
        else:
            pairs, only_new, only_old = ot_compare.pair_folders(new_dir, old)
            self.pairs = {code: (npath, opath) for code, npath, opath in pairs}

        # Hoofdgroepen die alleen in de nieuwe versie bestaan (nog niet in de
        # vorige, bijv. nieuw in 5.2): toch meenemen met een lege oude kant, zodat
        # er een changelog met alleen nieuwe (groene) regels uit komt. Geldt voor
        # de map-koppeling (objecten); bij een groot oud bestand (symbolen/
        # lijntypes) is only_new leeg en levert de scope dat vanzelf al op.
        new_only_added = []
        if not self.old_is_file:
            for code in only_new:
                np = ot_compare.find_csv_by_code(new_dir, code)
                if np:
                    self.pairs[code] = (np, "")
                    new_only_added.append(code)
        codes = sorted(self.pairs)

        saved = set(getattr(self, "_saved_codes", []) or [])
        checked = [c for c in codes if c in saved] if saved else codes
        self.code_list.set_items(codes, checked=checked or codes)

        msg = f"{len(codes)} hoofdgroep(en) gevonden."
        self.scan_status_var.set(msg)
        if not silent:
            self._logmsg(msg + (" (" + ", ".join(codes) + ")" if codes else ""))
            if new_only_added:
                self._logmsg(
                    "Nieuw in deze versie (geen vorige) -> changelog met alleen "
                    "nieuwe regels: " + ", ".join(new_only_added))
            if only_old:
                self._logmsg("Alleen in vorige map (geen paar): "
                             + ", ".join(only_old))
            if not codes:
                messagebox.showinfo(
                    "Niets gekoppeld",
                    "Geen CSV's met een gedeelde hoofdgroep-code in beide mappen.")

    # -- genereren (in aparte thread) -------------------------------------
    def on_generate(self) -> None:
        out_dir = self.app.loc["output_dir"].get().strip()
        if not self.pairs:
            self.on_scan()
            if not self.pairs:
                return
        if not out_dir:
            messagebox.showwarning(
                "Geen uitvoermap",
                "Vul bij 'Locaties' een uitvoermap in.")
            return

        chosen = self.code_list.checked()
        if not chosen:
            messagebox.showwarning(
                "Niets aangevinkt",
                "Vink minstens één hoofdgroep aan (of klik 'Alles').")
            return

        os.makedirs(out_dir, exist_ok=True)
        version_new = self.app.version_new_var.get().strip()
        version_old = self.app.version_old_var.get().strip()
        vdash = version_new.replace(".", "-")
        open_after = self.app.open_after_var.get()
        match_key = self.profile["match_key"]
        visible_fn = self.profile["visible"]
        text_search_fn = self.profile["text_search"]
        needs_files = self.profile.get("needs_symbol_files", False)
        symbol_name_col = self.profile.get("symbol_name_col", "")
        scope_col = self.profile.get("scope_col", "")
        scope_strip_s = self.profile.get("scope_strip_s", True)
        blank_spec = self.profile.get("blank_spec")
        suppress_change = self.profile.get("suppress_change")
        multilink_cols = self.profile.get("multilink_cols")
        generic_fallback = self.profile.get("generic_fallback", False)
        needs_objecten = self.profile.get("needs_objecten", False)
        objecten_col = self.profile.get("objecten_col", "")
        zf_name_col = self.profile.get("zoekfilter_name_col", "")
        zf_scope = self.profile.get("zoekfilter_scope", "per_code")
        front_svg = self.profile.get("front_svg", False)
        group_by_zf = self.profile.get("group_by_zoekfilter", False)
        objecten_dir = self._loc("objecten")
        symbols_dir = self._loc("dwg_new")
        symbols_old_dir = self._loc("dwg_old")
        new_dir = self._loc("new")
        # Publicatie-overzichtmap (docs/changelog). Staat die ingevuld, dan komt
        # elk hoofdgroep-bestand in de bijbehorende hoofdgroep-submap daarvan
        # (docs/changelog/<HG>) — dezelfde plek waar het overzicht de bestanden
        # vindt en waar de svg-submappen (S<HG>/A<HG>) al staan. Anders vallen ze
        # in de platte uitvoermap.
        pub_root = self.app.loc["index_root"].get().strip()
        selected = [(code, self.pairs[code][0], self.pairs[code][1])
                    for code in chosen if code in self.pairs]
        # Gecombineerd nieuw bestand: alle gekozen hoofdgroepen wijzen naar hetzelfde
        # bestand. Draai dan ÉÉN vergelijking op het hele bestand en schrijf alleen
        # de gekozen hoofdgroepen uit de uitsplitsing (anders zou elke hoofdgroep de
        # volledige vergelijking overdoen). `wanted_combined` = de gekozen HG-codes.
        wanted_combined = None
        if self._combined_new and selected:
            wanted_combined = {c for c, _, _ in selected}
            selected = [("", self._combined_new, selected[0][2])]

        self.gen_btn.config(state="disabled")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

        def dest_dir_for(hg: str) -> str:
            """Doelmap voor de HTML van hoofdgroep `hg`. Is er een publicatie-
            overzichtmap ingevuld, dan de hoofdgroep-submap daarvan
            (docs/changelog/<HG>, aangemaakt als die nog niet bestaat); anders de
            platte uitvoermap."""
            hgu = (hg or "").strip().upper()
            if pub_root and os.path.isdir(pub_root) and hgu:
                d = os.path.join(pub_root, hgu)
                os.makedirs(d, exist_ok=True)
                return d
            return out_dir

        def worker():
            try:
                if pub_root and os.path.isdir(pub_root):
                    self._queue.put(("log",
                        f"Bestanden gaan naar de hoofdgroep-submappen van "
                        f"{pub_root}."))
                self._queue.put(("log", f"{len(selected)} hoofdgroep(en) verwerken: "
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
                        self._queue.put(("log",
                            "Geen map met nieuwe symbolen gekozen: '.dwg aanwezig' "
                            "wordt overal 'nee', geen hash-vergelijking en geen "
                            "wees-controle."))
                    elif not os.path.isdir(symbols_dir):
                        self._queue.put(("log",
                            f"Let op: map nieuwe symbolen bestaat niet: {symbols_dir}"))
                    else:
                        dwg_map = ot_compare.dwg_index(symbols_dir)
                        new_abs = {k: os.path.join(symbols_dir, v)
                                   for k, v in dwg_map.items()}
                        self._queue.put(("log",
                            f"{len(dwg_map)} nieuwe .dwg-bestand(en) gevonden."))

                    if not symbols_old_dir:
                        self._queue.put(("log",
                            "Geen map met oude symbolen gekozen: geen "
                            "hash-vergelijking (kolom '.dwg t.o.v. oud' vervalt)."))
                    elif not os.path.isdir(symbols_old_dir):
                        self._queue.put(("log",
                            f"Let op: map oude symbolen bestaat niet: "
                            f"{symbols_old_dir}"))
                    else:
                        old_map = ot_compare.dwg_index(symbols_old_dir)
                        old_abs = {k: os.path.join(symbols_old_dir, v)
                                   for k, v in old_map.items()}
                        do_hash = bool(new_abs)
                        self._queue.put(("log",
                            f"{len(old_map)} oude .dwg-bestand(en) gevonden."))

                # Objectentabellen voor de zoekfilter-kolom (sobject/aobject-term).
                use_zf = False
                if needs_objecten:
                    if not objecten_dir:
                        self._queue.put(("log",
                            f"Geen map objectentabellen gekozen: kolom "
                            f"'zoekfilter ({objecten_col})' wordt weggelaten."))
                    elif not os.path.isdir(objecten_dir):
                        self._queue.put(("log",
                            f"Let op: map objectentabellen bestaat niet: "
                            f"{objecten_dir}"))
                    else:
                        use_zf = True
                        self._queue.put(("log",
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
                        scope_codes=self.profile.get("verzamel_hoofdgroepen",
                                                     {}).get(code),
                        equiv_prefix=self.profile.get("equiv_prefix"),
                        ignore_change_cols=self.profile.get("ignore_change_cols"))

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
                        self._queue.put(("log",
                            f"[{code}] verzameling hoofdgroepen -> {per}: "
                            f"{len(groups)} aparte bestanden."))
                        # Waarschuw als rijen geen herkenbare hoofdgroep hadden
                        # en dus niet in een uitvoerbestand terechtkomen.
                        assigned = sum(len(r["rows"]) + len(r["deleted"])
                                       for _c, r in groups)
                        total_in = (len(full_result["rows"])
                                    + len(full_result["deleted"]))
                        if assigned < total_in:
                            self._queue.put(("log",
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
                        if self.profile.get("key") == "obj":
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
                                    self._queue.put(("log",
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
                            paginate=not self.profile.get("single_page", False),
                            header_labels=self.profile.get("header_labels"))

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
                        dnc = self.profile.get("deleted_name_check")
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
                                header_labels=self.profile.get("header_labels"),
                                sortable=self.profile.get("sortable_changelog", False))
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
                            self._queue.put(("log",
                                f"[{gcode_c or code}] {base}: alleen generieke "
                                f"lijntypes ({s['new'] + s['changed'] + s['deleted']}"
                                f" wijziging(en)) -> {base}.html "
                                f"(geen changelog nodig)"))
                            files += 1
                        else:
                            self._queue.put(("log",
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

                self._queue.put(("done", (made, files, first, open_after)))
            except Exception as exc:  # noqa: BLE001 - tonen in de GUI
                self._queue.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()
        self.after(100, self._poll_queue)

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "log":
                    self._logmsg(payload)
                elif kind == "done":
                    made, files, first, open_after = payload
                    self._logmsg(f"Klaar: {made} hoofdgroep(en) verwerkt "
                                 f"({files} HTML-bestanden).")
                    self.gen_btn.config(state="normal")
                    self.app.save_config()
                    if open_after and first:
                        webbrowser.open(os.path.abspath(first))
                    return
                elif kind == "svg_done":
                    conv, failed, errors = payload
                    if errors:
                        for e in errors:
                            self._logmsg("FOUT: " + e)
                    self._logmsg(f"Klaar: {conv} SVG('s) gemaakt"
                                 + (f", {len(failed)} mislukt" if failed else "")
                                 + ".")
                    for f in failed:
                        self._logmsg(f"  ⚠ {f['name']}: {f['reason']}")
                    self.gen_btn.config(state="normal")
                    if self.svg_btn is not None:
                        self.svg_btn.config(state="normal")
                    if self.changed_btn is not None:
                        self.changed_btn.config(state="normal")
                    if self.import_btn is not None:
                        self.import_btn.config(state="normal")
                    return
                elif kind == "error":
                    messagebox.showerror("Fout", payload)
                    self._logmsg("FOUT: " + payload)
                    self.gen_btn.config(state="normal")
                    if self.svg_btn is not None:
                        self.svg_btn.config(state="normal")
                    if self.changed_btn is not None:
                        self.changed_btn.config(state="normal")
                    if self.import_btn is not None:
                        self.import_btn.config(state="normal")
                    return
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    def on_generate_svgs(self) -> None:
        """Zoek symbolen zonder SVG en genereer alleen die (DWG → DXF → SVG)."""
        sym_src = self._loc("new")
        dwg_dir = self._loc("dwg_new")
        svg_root = self.app.loc["index_root"].get().strip()
        if not sym_src or not os.path.isdir(sym_src):
            messagebox.showwarning(
                "Geen symbolentabellen",
                "Vul bij 'Locaties' de map met de nieuwe symbolentabellen in.")
            return
        if not dwg_dir or not os.path.isdir(dwg_dir):
            messagebox.showwarning(
                "Geen .dwg-map",
                "Vul bij 'Locaties' de map met de symbool-.dwg's in.")
            return
        if not svg_root or not os.path.isdir(svg_root):
            messagebox.showwarning(
                "Geen publicatie-map",
                "Vul bij 'Locaties' de publicatie-overzichtmap (docs/changelog) in;"
                " daaronder staan de SVG's per hoofdgroep.")
            return

        res = ot_compare.find_missing_svgs(sym_src, dwg_dir, svg_root)
        if res is None:
            messagebox.showwarning(
                "Niet gevonden",
                "Geen symboolnaam-kolom ('symbool') in de tabellen gevonden.")
            return
        missing = res["missing"]
        no_dwg = res["no_dwg"]
        if not missing and not no_dwg:
            messagebox.showinfo(
                "Niets te doen",
                f"Alle {res['total']} symbolen hebben al een SVG.")
            return
        if not missing:
            messagebox.showinfo(
                "Geen bron-.dwg",
                f"{len(no_dwg)} symbool(en) missen een SVG, maar er is voor geen "
                "enkele een bron-.dwg gevonden. Er valt niets te converteren.")
            return

        skip_txt = (f"\n{len(no_dwg)} symbool(en) worden overgeslagen "
                    "(geen bron-.dwg)." if no_dwg else "")
        if not messagebox.askyesno(
                "Ontbrekende SVG's genereren",
                f"{len(missing)} ontbrekende SVG('s) genereren uit de .dwg's?"
                f"{skip_txt}\n\nDit gebruikt ODA File Converter en Inkscape en kan "
                "even duren."):
            return

        self._disable_svg_btns()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._logmsg(f"{res['have']} met SVG, {len(missing)} te maken"
                     + (f", {len(no_dwg)} zonder .dwg overgeslagen" if no_dwg else "")
                     + ".")

        def worker():
            try:
                def progress(done, total, msg):
                    self._queue.put(("log", f"[{done}/{total}] {msg}"))
                out = ot_compare.generate_svgs(missing, progress=progress)
                self._queue.put(("svg_done", (out["converted"], out["failed"],
                                              out["errors"])))
            except Exception as exc:  # noqa: BLE001 - tonen in de GUI
                self._queue.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()
        self.after(100, self._poll_queue)

    def _disable_svg_btns(self) -> None:
        self.gen_btn.config(state="disabled")
        if self.svg_btn is not None:
            self.svg_btn.config(state="disabled")
        if self.changed_btn is not None:
            self.changed_btn.config(state="disabled")
        if self.import_btn is not None:
            self.import_btn.config(state="disabled")

    def on_generate_changed_svgs(self) -> None:
        """Vernieuw de SVG's van symbolen waarvan de .dwg-inhoud is gewijzigd
        tussen de oude en de nieuwe versie (SHA-256 verschilt)."""
        sym_src = self._loc("new")
        dwg_new = self._loc("dwg_new")
        dwg_old = self._loc("dwg_old")
        svg_root = self.app.loc["index_root"].get().strip()
        if not sym_src or not os.path.isdir(sym_src):
            messagebox.showwarning(
                "Geen symbolentabellen",
                "Vul bij 'Locaties' de map met de nieuwe symbolentabellen in.")
            return
        if not dwg_new or not os.path.isdir(dwg_new):
            messagebox.showwarning(
                "Geen .dwg-map (nieuw)",
                "Vul bij 'Locaties' de map met de nieuwe symbool-.dwg's in.")
            return
        if not dwg_old or not os.path.isdir(dwg_old):
            messagebox.showwarning(
                "Geen .dwg-map (oud)",
                "Vul bij 'Locaties' de map met de oude symbool-.dwg's in;"
                " die is nodig om te bepalen welke .dwg's zijn gewijzigd.")
            return
        if not svg_root or not os.path.isdir(svg_root):
            messagebox.showwarning(
                "Geen publicatie-map",
                "Vul bij 'Locaties' de publicatie-overzichtmap (docs/changelog) in;"
                " daaronder staan de SVG's per hoofdgroep.")
            return

        res = ot_compare.find_changed_svgs(sym_src, dwg_new, dwg_old, svg_root)
        if res is None:
            messagebox.showwarning(
                "Niet gevonden",
                "Geen symboolnaam-kolom ('symbool') in de tabellen gevonden.")
            return
        changed = res["changed"]
        if not changed:
            messagebox.showinfo(
                "Niets te doen",
                f"Geen enkel symbool heeft een gewijzigde .dwg "
                f"({res['identical']} identiek van {res['total']} gecontroleerd).")
            return

        if not messagebox.askyesno(
                "Gewijzigde SVG's vernieuwen",
                f"{len(changed)} symbool(en) hebben een gewijzigde .dwg. De "
                "bestaande SVG's worden overschreven met een nieuwe versie.\n\n"
                "Dit gebruikt ODA File Converter en Inkscape en kan even duren."):
            return

        self._disable_svg_btns()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._logmsg(f"{len(changed)} gewijzigde .dwg('s), {res['identical']} "
                     f"identiek van {res['total']} gecontroleerd.")

        def worker():
            try:
                def progress(done, total, msg):
                    self._queue.put(("log", f"[{done}/{total}] {msg}"))
                out = ot_compare.generate_svgs(changed, progress=progress)
                self._queue.put(("svg_done", (out["converted"], out["failed"],
                                              out["errors"])))
            except Exception as exc:  # noqa: BLE001 - tonen in de GUI
                self._queue.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()
        self.after(100, self._poll_queue)

    def on_generate_symbol_import(self) -> None:
        """Maak per hoofdgroep een IMPORT_NLCS_Symbolen-xlsx met de symbolen die
        wél als .dwg klaarstaan maar nog niet in de symbolentabellen zitten.
        Beperkt tot de aangevinkte hoofdgroepen als er een selectie is."""
        sym_src = self._loc("new")
        dwg_dir = self._loc("dwg_new")
        if not sym_src or not os.path.isdir(sym_src):
            messagebox.showwarning(
                "Geen symbolentabellen",
                "Vul bij 'Locaties' de map met de nieuwe symbolentabellen in.")
            return
        if not dwg_dir or not os.path.isdir(dwg_dir):
            messagebox.showwarning(
                "Geen .dwg-map",
                "Vul bij 'Locaties' de map met de symbool-.dwg's in.")
            return

        res = ot_compare.find_orphan_symbols(sym_src, dwg_dir)
        if res is None:
            messagebox.showwarning(
                "Niet gevonden",
                "Geen symboolnaam-kolom ('symbool') in de tabellen gevonden.")
            return
        groups = res["groups"]
        selected = set(self.code_list.checked())
        if selected:
            groups = {hg: rows for hg, rows in groups.items() if hg in selected}
        if not groups:
            scope = " voor de gekozen hoofdgroep(en)" if selected else ""
            messagebox.showinfo(
                "Niets te doen",
                f"Alle .dwg-symbolen staan al in de tabellen{scope}.")
            return

        total = sum(len(r) for r in groups.values())
        overzicht = "\n".join(f"  • {hg}: {len(groups[hg])} symbool(en)"
                              for hg in sorted(groups))
        out_dir = filedialog.askdirectory(
            title="Map voor de IMPORT_NLCS_Symbolen-bestanden",
            initialdir=sym_src)
        if not out_dir:
            return
        if not messagebox.askyesno(
                "IMPORT-symbolen genereren",
                f"{len(groups)} bestand(en) met in totaal {total} symbool(en) "
                f"schrijven naar:\n{out_dir}\n\n{overzicht}\n\n"
                "Bestaande bestanden met dezelfde naam worden overschreven."):
            return

        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        made = 0
        for hg in sorted(groups):
            path = os.path.join(out_dir, f"IMPORT_NLCS_Symbolen {hg}.xlsx")
            try:
                ot_compare.write_symbol_import_xlsx(groups[hg], path)
                made += 1
                self._logmsg(f"{os.path.basename(path)}: {len(groups[hg])} symbool(en).")
            except Exception as exc:  # noqa: BLE001 - tonen in de GUI
                self._logmsg(f"FOUT bij {os.path.basename(path)}: {exc}")
        self._logmsg(f"Klaar: {made}/{len(groups)} bestand(en) geschreven "
                     f"in {out_dir}.")
        if made:
            try:
                webbrowser.open(os.path.abspath(out_dir))
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Tabblad 'Overzicht': een kaart-pagina met knoppen naar de gepubliceerde HTML's
# ---------------------------------------------------------------------------
class IndexTab(ttk.Frame):
    """Doorzoekt een map (docs/changelog) naar gepubliceerde HTML's van een
    gekozen versie en maakt daar één overzichtspagina van: per hoofdgroep een
    blok met knoppen naar de tabellen en changelogs, plus een algemeen blok."""

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._last = None       # laatste scan-resultaat (ot_compare.scan_publication)
        self._build()

    def _build(self) -> None:
        info = ttk.Frame(self)
        info.pack(fill="x")
        ttk.Label(
            info, foreground="#555",
            text="Bron-map (docs/changelog), basis-URL en uitvoerbestand staan "
                 "op het tabblad 'Locaties'; de versie komt uit 'Versies'. Klik "
                 "hier 'Zoek bestanden' en 'Genereer overzicht'.").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(fill="x", pady=8)
        self.gen_btn = ttk.Button(btns, text="Genereer overzicht",
                                  command=self.on_generate)
        self.tree_btn = ttk.Button(btns, text="Genereer objectenboom",
                                   command=self.on_generate_tree)
        self.tree_ltv_btn = ttk.Button(
            btns, text="Genereer objectenboom (lt_v)",
            command=lambda: self.on_generate_tree(mark_ltv=True))
        self.shared_btn = ttk.Button(
            btns, text="Genereer gedeelde objecttypes",
            command=self.on_generate_shared)
        self.shared_inv_btn = ttk.Button(
            btns, text="Genereer dubbele objecten (per object)",
            command=self.on_generate_shared_inverse)
        self.vk_btn = ttk.Button(
            btns, text="Genereer visualisatiekeuzen",
            command=lambda: self.on_generate_visualisatiekeuzen(collapse=False))
        self.vk_std_btn = ttk.Button(
            btns, text="Genereer standaard visualisatiekeuzen",
            command=lambda: self.on_generate_visualisatiekeuzen(collapse=True))
        self.lt_btn = ttk.Button(
            btns, text="Genereer unieke lijntypes",
            command=self.on_generate_unieke_lijntypes)
        self.tab_btn = ttk.Button(
            btns, text="Genereer overzichtstabellen",
            command=self.on_generate_overzichtstabellen)
        self.map_btn = ttk.Button(
            btns, text="Genereer mappingen",
            command=self.on_generate_mappingen)
        # 4 knoppen naast elkaar, daarna een nieuwe rij
        row_btns = [
            ttk.Button(btns, text="Zoek bestanden", command=self.on_scan),
            self.gen_btn, self.tree_btn, self.tree_ltv_btn,
            self.shared_btn, self.shared_inv_btn, self.vk_btn, self.vk_std_btn,
            self.lt_btn, self.tab_btn, self.map_btn,
        ]
        for i, b in enumerate(row_btns):
            b.grid(row=i // 4, column=i % 4, sticky="ew", padx=4, pady=3)
        for c in range(4):
            btns.columnconfigure(c, weight=1)

        logframe = ttk.LabelFrame(self, text="Voortgang", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=12, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    # -- helpers -----------------------------------------------------------
    def _logmsg(self, msg: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    # -- zoeken + genereren ------------------------------------------------
    def on_scan(self):
        root = self.app.loc["index_root"].get().strip()
        version = self.app.version_new_var.get().strip()
        if not os.path.isdir(root):
            messagebox.showwarning(
                "Geen map", "Vul bij 'Locaties' een geldige map in om te "
                "doorzoeken (bijv. de map docs/changelog).")
            return None
        if not version:
            messagebox.showwarning(
                "Geen versie", "Vul bij 'Versies' een nieuwe versie in "
                "(bijv. 5.2).")
            return None

        # Het overzicht dat we zelf genereren nooit in de lijst opnemen: sluit
        # de basisnaam van het uitvoerbestand uit (naast de generieke
        # 'publicatieoverzicht*'-filter in scan_publication).
        out = self.app.loc["index_output"].get().strip()
        if os.path.isdir(out) or out.endswith(("/", "\\")):
            out = os.path.join(out, "index.html")
        exclude = {os.path.basename(out)} if out else set()
        data = ot_compare.scan_publication(root, version, exclude_names=exclude)
        self._last = data
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._logmsg(f"{data['count']} bestand(en) gevonden voor versie "
                     f"{version} ({', '.join(ot_compare.version_variants(version))}).")
        if data["general"]:
            self._logmsg(f"  (algemeen, voor alle hoofdgroepen): "
                         f"{len(data['general'])} bestand(en)")
        if data.get("mappingen"):
            self._logmsg(f"  (mappingen): {len(data['mappingen'])} bestand(en)")
        for code, entries in data["groups"]:
            self._logmsg(f"  {code}: {len(entries)} bestand(en)")
        self._logmsg(f"online basis-map (docs): {data['docs_root']}")
        if data["count"] == 0:
            self._logmsg("Geen bestanden met deze versie in de bestandsnaam "
                         "gevonden. Controleer map en versie.")
        return data

    def _quality_checkmarks(self, version: str, groups):
        """Lees het kwaliteitsrapport uit de changelog-map en bepaal per
        hoofdgroep (met objectentabel-CSV) het aantal foutregels. Retourneert
        de dict voor build_index_html/-markdown, of None als er geen rapport
        is (dan geen vinkjes; niet-blokkerend)."""
        root = self.app.loc["index_root"].get().strip()
        vdash = version.replace(".", "-")
        rep_name = (f"kwaliteitscontroles-{vdash}.html" if vdash
                    else "kwaliteitscontroles.html")
        rep_path = os.path.join(root, rep_name)
        if not os.path.isfile(rep_path):
            self._logmsg(
                f"Geen kwaliteitsrapport ({rep_name}) in de map — overzicht "
                "zonder vinkjes. Genereer het eerst via het tabblad 'Controles'.")
            return None
        try:
            with open(rep_path, encoding="utf-8") as f:
                report_html = f.read()
        except OSError as exc:
            self._logmsg("Kon kwaliteitsrapport niet lezen: " + str(exc)
                         + " — overzicht zonder vinkjes.")
            return None
        codes = [code for code, _entries in groups]
        marks = ot_compare.quality_checkmarks(
            report_html, self.app.table_src("obj_new"), codes)
        if not marks:
            self._logmsg(
                f"Kwaliteitsrapport gevonden ({rep_name}), maar geen enkele "
                "hoofdgroep in het overzicht heeft een objectentabel-CSV in de "
                "map bij 'Locaties' — geen vinkjes.")
            return marks
        n_ok = sum(1 for m in marks.values() if not m["errors"])
        n_err = len(marks) - n_ok
        self._logmsg(
            f"Kwaliteitsrapport gebruikt ({rep_name}): {n_ok} hoofdgroep(en) "
            f"zonder fouten (groen vinkje), {n_err} met foutmeldingen (rood kruis).")
        return marks

    def on_generate(self) -> None:
        # Altijd opnieuw scannen zodat net-gegenereerde bestanden (mappingen,
        # overzichtstabellen, objectenboom…) meteen in het overzicht staan; de
        # gecachte scan (`self._last`) kan verouderd zijn.
        data = self.on_scan()
        if not data:
            return
        if data["count"] == 0:
            messagebox.showinfo(
                "Niets gevonden",
                "Geen gepubliceerde bestanden met deze versie in de map.")
            return
        output = self.app.loc["index_output"].get().strip()
        if not output:
            messagebox.showwarning(
                "Geen uitvoerbestand",
                "Vul bij 'Locaties' een uitvoerbestand voor het overzicht in.")
            return
        # Is er een MAP ingevuld i.p.v. een bestand (of een pad dat op een
        # separator eindigt)? Dan zou open(output,'w') een map openen ->
        # '[Errno 13] Permission denied' op Windows. Vul 'index.html' aan.
        if os.path.isdir(output) or output.endswith(("/", "\\")):
            output = os.path.join(output, "index.html")
            self._logmsg(f"Map ingevuld; overzicht wordt geschreven naar: {output}")

        version = self.app.version_new_var.get().strip()
        base_url = self.app.loc["base_url"].get().strip()

        # Het kwaliteitsrapport (Controles-tab) als input: hoofdgroepen met een
        # objectentabel-CSV krijgen een vinkje op basis van de foutregels in het
        # rapport. Het rapport staat in dezelfde docs/changelog-map (index_root).
        checkmarks = self._quality_checkmarks(version, data["groups"])

        html_txt = ot_html.build_index_html(
            data["groups"], data["general"],
            title=f"NLCS publicatie-overzicht {version}".strip(),
            version=version, base_url=base_url, checkmarks=checkmarks,
            expertcommissie=data.get("expertcommissie"),
            mappingen=data.get("mappingen"))
        try:
            parent = os.path.dirname(os.path.abspath(output))
            os.makedirs(parent, exist_ok=True)
            with open(output, "w", encoding="utf-8") as f:
                f.write(html_txt)
        except OSError as exc:
            messagebox.showerror("Fout", str(exc))
            self._logmsg("FOUT: " + str(exc))
            return

        self._logmsg(f"Overzicht geschreven: {output}")

        # Naast de HTML ook een Markdown-versie (kop per hoofdgroep + links)
        # voor gebruik in GitHub-issues; zelfde basisnaam, extensie .md.
        md_path = os.path.splitext(output)[0] + ".md"
        md_txt = ot_html.build_index_markdown(
            data["groups"], data["general"],
            title=f"NLCS publicatie-overzicht {version}".strip(),
            version=version, base_url=base_url, checkmarks=checkmarks,
            expertcommissie=data.get("expertcommissie"),
            mappingen=data.get("mappingen"))
        try:
            with open(md_path, "w", encoding="utf-8") as f:
                f.write(md_txt)
            self._logmsg(f"Markdown geschreven: {md_path}")
        except OSError as exc:
            self._logmsg("FOUT bij Markdown: " + str(exc))

        self.app.save_config()
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(output))

    def on_generate_tree(self, mark_ltv: bool = False) -> None:
        """Objectenboom-overzicht: per hoofdgroep een inklapbare boom, in dezelfde
        stijl als het publicatie-overzicht. Bron is de map objectentabellen-nieuw.

        mark_ltv=True maakt de lt_v-variant: elk blokje krijgt een linker-streep op
        basis van de V-dekking (groen = object + alle onderliggende objecten hebben
        een lt_v die met 'V-' begint, blauw = ergens ontbreekt een 'V-'-lt_v);
        uitvoer -> objectenboom-ltv-."""
        src = self.app.table_src("obj_new")
        if not os.path.isdir(src):
            messagebox.showwarning(
                "Geen map", "Vul bij 'Locaties' de map objectentabellen-nieuw in "
                "(bijv. tabellen/publicatie/objectentabellen/5-2).")
            return

        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._logmsg("Objectenboom inlezen…")
        tree = ot_compare.check_object_tree(src)
        if tree["count"] == 0:
            messagebox.showinfo(
                "Niets gevonden",
                "Geen objecten gevonden in de map objectentabellen-nieuw.")
            self._logmsg("Geen objecten gevonden.")
            return

        version = self.app.version_new_var.get().strip()
        vdash = version.replace(".", "-")

        # Uitvoerpad afleiden van het overzicht-uitvoerbestand: schrijf de
        # objectenboom in dezelfde map als 'objectenboom-<versie>.html'.
        base_out = self.app.loc["index_output"].get().strip()
        if os.path.isdir(base_out) or base_out.endswith(("/", "\\")):
            out_dir = base_out
        elif base_out:
            out_dir = os.path.dirname(base_out)
        else:
            out_dir = src
        # De lt_v-variant is een expertcommissie-document: in de submap
        # 'expertcommissie' zetten (het publicatie-overzicht toont die apart).
        if mark_ltv:
            out_dir = os.path.join(out_dir, "expertcommissie")
        stem = "objectenboom-ltv" if mark_ltv else "objectenboom"
        fname = f"{stem}-{vdash}.html" if vdash else f"{stem}.html"
        output = os.path.join(out_dir, fname)

        ttl = "NLCS objectenboom" + (" (lt_v)" if mark_ltv else "")
        html_txt = ot_html.build_objecttree_overview_html(
            tree, title=f"{ttl} {version}".strip(), version=version,
            mark_ltv=mark_ltv)
        try:
            parent = os.path.dirname(os.path.abspath(output))
            os.makedirs(parent, exist_ok=True)
            with open(output, "w", encoding="utf-8") as f:
                f.write(html_txt)
        except OSError as exc:
            messagebox.showerror("Fout", str(exc))
            self._logmsg("FOUT: " + str(exc))
            return

        self._logmsg(f"{tree['count']} object(en) in "
                     f"{tree['max_depth'] + 1} niveau(s); "
                     f"{len(tree['roots'])} hoofdobject(en).")
        if mark_ltv:
            n_gap = sum(1 for nd in tree["nodes"].values()
                        if not (nd.get("lt_v", "") or "").strip().startswith("V-"))
            self._logmsg(f"lt_v-variant (V-dekking): {n_gap} object(en) zonder "
                         f"'V-'-lijntype (blauwe streep); rest groen.")
        self._logmsg(f"Objectenboom geschreven: {output}")
        self.app.save_config()
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(output))

    def on_generate_overzichtstabellen(self) -> None:
        """Genereer per 'overige tabel' (bibliotheken, bewerkingen, disciplines,
        hoofdgroepen, lijnkleuren, lijnweights, statussen) een statische digiGO-
        overzichts-HTML uit het CSV-bestand. GEEN changelog. Bron = de map 'tab_new';
        uitvoer in index_root (docs/changelog), anders de map van het overzicht-
        uitvoerbestand, anders de bronmap."""
        folder = self.app.loc["tab_new"].get().strip()
        if not os.path.isdir(folder):
            messagebox.showwarning(
                "Geen map", "Vul bij 'Locaties' onder 'Overige tabellen' de map "
                "met de CSV-tabellen in (bijv. tabellen/).")
            return
        version = self.app.version_new_var.get().strip()
        vdash = version.replace(".", "-")

        out_dir = self.app.loc["index_root"].get().strip()
        if not os.path.isdir(out_dir):
            base_out = self.app.loc["index_output"].get().strip()
            out_dir = (os.path.dirname(base_out) if base_out else "") or folder

        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._logmsg(f"Overzichtstabellen genereren uit {folder} …")

        made, first = 0, None
        for stem, titel in ot_compare.OVERZICHT_TABELLEN:
            csv_path = ot_compare.find_overzicht_csv(folder, stem, vdash)
            if not csv_path:
                self._logmsg(f"  overgeslagen (geen CSV): {stem}")
                continue
            try:
                headers, rows = ot_compare.read_table(csv_path)
                html_txt = ot_html.build_table_overview_html(
                    headers, rows, title=f"{titel} {version}".strip(),
                    version=version)
                fname = f"{titel}-{vdash}.html" if vdash else f"{titel}.html"
                output = os.path.join(out_dir, fname)
                os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
                with open(output, "w", encoding="utf-8") as f:
                    f.write(html_txt)
                self._logmsg(f"  {fname}  ({len(rows)} rijen)")
                made += 1
                first = first or os.path.abspath(output)
            except Exception as exc:  # noqa: BLE001
                self._logmsg(f"  FOUT {stem}: {exc}")

        self._logmsg(f"Klaar: {made} overzichtstabel(len) geschreven in {out_dir}.")
        self.app.save_config()
        if made and self.app.open_after_var.get() and first:
            webbrowser.open(first)

    def on_generate_mappingen(self) -> None:
        """Genereer per mappingstabel-CSV een sorteerbare digiGO-HTML, en als er
        een vorige versie beschikbaar is ook een changelog.

        Bron nieuwe versie: 'Mappingen nieuwe versie' bij 'Locaties'; is die leeg,
        dan de submap 'mappingen' van de map 'Overige tabellen'. Bron vorige
        versie: 'Mappingen vorige versie' (optioneel). Uitvoer in
        docs/changelog/mappingen/ als 'NLCS-<versie>-<NAAM>.html' (volledige
        tabel) en 'changelog-NLCS-<versie>-<NAAM>.html' (als er een gelijknamige
        mapping in de vorige versie staat). Mappings worden per NAAM gekoppeld
        (mapping_name_from_filename). Deze bestanden komen in het publicatie-
        overzicht als apart blok 'Mappingen'."""
        src = self.app.loc["map_new"].get().strip()
        if not os.path.isdir(src):
            base_folder = self.app.loc["tab_new"].get().strip()
            src = os.path.join(base_folder, "mappingen") if base_folder else ""
        if not os.path.isdir(src):
            messagebox.showwarning(
                "Geen map", "Vul bij 'Locaties' onder 'Overige tabellen' de map "
                "'Mappingen nieuwe versie' in (of een submap 'mappingen' in de map "
                "'Overige tabellen').")
            return
        old_src = self.app.loc["map_old"].get().strip()
        version = self.app.version_new_var.get().strip()
        version_old = self.app.version_old_var.get().strip()
        vdash = version.replace(".", "-")

        # Oude mappings per NAAM, zodat we ze aan de nieuwe kunnen koppelen.
        old_by_name: dict = {}
        if os.path.isdir(old_src):
            for p in sorted(glob.glob(os.path.join(old_src, "*.csv"))):
                old_by_name.setdefault(
                    ot_compare.mapping_name_from_filename(p), p)

        # Uitvoer in docs/changelog/mappingen (submap van index_root).
        root = self.app.loc["index_root"].get().strip()
        if not os.path.isdir(root):
            base_out = self.app.loc["index_output"].get().strip()
            root = (os.path.dirname(base_out) if base_out else "") or src
        out_dir = os.path.join(root, "mappingen")

        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._logmsg(f"Mappingen genereren uit {src} …")
        if old_by_name:
            self._logmsg(f"Vorige versie: {old_src} "
                         f"({len(old_by_name)} mapping(en) gevonden).")

        csvs = sorted(glob.glob(os.path.join(src, "*.csv")))
        if not csvs:
            messagebox.showinfo("Niets gevonden",
                                "Geen CSV-bestanden in de mappingen-map.")
            self._logmsg("Geen CSV-bestanden gevonden.")
            return

        made, n_cl, first = 0, 0, None
        for csv_path in csvs:
            try:
                naam = ot_compare.mapping_name_from_filename(csv_path)
                headers, rows = ot_compare.read_mapping(csv_path)
                fname = (f"NLCS-{vdash}-{naam}.html" if vdash
                         else f"NLCS-{naam}.html")
                titel = f"Mapping {naam} · NLCS {version}".strip()
                html_txt = ot_html.build_mapping_html(
                    headers, rows, title=titel, version=version)
                output = os.path.join(out_dir, fname)
                os.makedirs(os.path.dirname(os.path.abspath(output)),
                            exist_ok=True)
                with open(output, "w", encoding="utf-8") as f:
                    f.write(html_txt)
                self._logmsg(f"  {fname}  ({len(rows)} rijen, {len(headers)} "
                             f"kolommen)  ← {os.path.basename(csv_path)}")
                made += 1
                first = first or os.path.abspath(output)

                # Changelog als er een gelijknamige mapping in de vorige versie is.
                old_path = old_by_name.get(naam)
                if old_path:
                    result = ot_compare.compare_mapping(csv_path, old_path)
                    cl_vis = ot_compare.non_uri_column_indices(
                        result["headers"], rows)
                    cl_html = ot_html.build_changelog_html(
                        result, title=f"Changelog mapping {naam} · NLCS {version}",
                        version_new=version, version_old=version_old,
                        visible_indices=cl_vis)
                    cl_name = (f"changelog-NLCS-{vdash}-{naam}.html" if vdash
                               else f"changelog-NLCS-{naam}.html")
                    cl_out = os.path.join(out_dir, cl_name)
                    with open(cl_out, "w", encoding="utf-8") as f:
                        f.write(cl_html)
                    s = result["stats"]
                    self._logmsg(f"    changelog: {cl_name}  "
                                 f"({s['new']} nieuw, {s['deleted']} vervallen)")
                    n_cl += 1
            except Exception as exc:  # noqa: BLE001
                self._logmsg(f"  FOUT {os.path.basename(csv_path)}: {exc}")

        self._logmsg(f"Klaar: {made} mapping(en) + {n_cl} changelog(s) "
                     f"geschreven in {out_dir}.")
        self.app.save_config()
        if made and self.app.open_after_var.get() and first:
            webbrowser.open(first)

    def on_generate_shared(self) -> None:
        """Overzicht van objecttypes die in meerdere hoofdgroepen voorkomen: per
        hoofdgroep een blok met die types en bij welke andere hoofdgroep(en) ze
        horen (bijv. TRAMSIGNALERING in IW én VW). Bron is de map objecten-nieuw."""
        src = self.app.table_src("obj_new")
        if not os.path.isdir(src):
            messagebox.showwarning(
                "Geen map", "Vul bij 'Locaties' de map objectentabellen-nieuw in "
                "(bijv. tabellen/publicatie/objectentabellen/5-2).")
            return

        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._logmsg("Gedeelde objecttypes zoeken…")
        data = ot_compare.find_shared_objecttypes(src)
        if data["total"] == 0:
            messagebox.showinfo(
                "Niets gevonden",
                "Geen objecttypes gevonden die in meer dan één hoofdgroep "
                "voorkomen.")
            self._logmsg("Geen gedeelde objecttypes.")
            return

        version = self.app.version_new_var.get().strip()
        vdash = version.replace(".", "-")
        base_out = self.app.loc["index_output"].get().strip()
        if os.path.isdir(base_out) or base_out.endswith(("/", "\\")):
            out_dir = base_out
        elif base_out:
            out_dir = os.path.dirname(base_out)
        else:
            out_dir = src
        # Expertcommissie-document: in de submap 'expertcommissie' zetten (het
        # publicatie-overzicht toont die apart, niet in de algemene groep).
        out_dir = os.path.join(out_dir, "expertcommissie")
        fname = f"gedeelde-objecttypes-{vdash}.html" if vdash else "gedeelde-objecttypes.html"
        output = os.path.join(out_dir, fname)

        html_txt = ot_html.build_shared_objecttypes_html(
            data, title=f"NLCS gedeelde objecttypes {version}".strip(),
            version=version)
        try:
            os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
            with open(output, "w", encoding="utf-8") as f:
                f.write(html_txt)
        except OSError as exc:
            messagebox.showerror("Fout", str(exc))
            self._logmsg("FOUT: " + str(exc))
            return

        self._logmsg(f"{data['total']} gedeeld objecttype(n) over "
                     f"{len(data['codes'])} hoofdgroep(en).")
        self._logmsg(f"Overzicht geschreven: {output}")
        self.app.save_config()
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(output))

    def on_generate_shared_inverse(self) -> None:
        """Inverse van 'gedeelde objecttypes': één blok per objecttype dat in
        meerdere hoofdgroepen voorkomt, met per hoofdgroep een voorbeeld-
        objectnaam. Uitvoer in de submap 'expertcommissie'."""
        src = self.app.table_src("obj_new")
        if not os.path.isdir(src):
            messagebox.showwarning(
                "Geen map", "Vul bij 'Locaties' de map objectentabellen-nieuw in "
                "(bijv. tabellen/publicatie/objectentabellen/5-2).")
            return

        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._logmsg("Dubbele objecten (per object) zoeken…")
        data = ot_compare.find_shared_objecttypes(src)
        if data["total"] == 0:
            messagebox.showinfo(
                "Niets gevonden",
                "Geen objecttypes gevonden die in meer dan één hoofdgroep "
                "voorkomen.")
            self._logmsg("Geen dubbele objecten.")
            return

        version = self.app.version_new_var.get().strip()
        vdash = version.replace(".", "-")
        base_out = self.app.loc["index_output"].get().strip()
        if os.path.isdir(base_out) or base_out.endswith(("/", "\\")):
            out_dir = base_out
        elif base_out:
            out_dir = os.path.dirname(base_out)
        else:
            out_dir = src
        out_dir = os.path.join(out_dir, "expertcommissie")
        fname = f"dubbele-objecten-{vdash}.html" if vdash else "dubbele-objecten.html"
        output = os.path.join(out_dir, fname)

        html_txt = ot_html.build_shared_objects_inverse_html(
            data, title=f"NLCS dubbele objecten {version}".strip(),
            version=version)
        try:
            os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
            with open(output, "w", encoding="utf-8") as f:
                f.write(html_txt)
        except OSError as exc:
            messagebox.showerror("Fout", str(exc))
            self._logmsg("FOUT: " + str(exc))
            return

        self._logmsg(f"{data['total']} objecttype(n) in meerdere hoofdgroepen.")
        self._logmsg(f"Overzicht geschreven: {output}")
        self.app.save_config()
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(output))

    def on_generate_visualisatiekeuzen(self, collapse: bool = False) -> None:
        """Overzicht visualisatiekeuzen: unieke combinaties van de visualisatie-
        kolommen lw_b..lt_t over alle objecten, als sorteerbare/filterbare lijst
        (met hoofdgroep). Uitvoer in de submap 'expertcommissie'.

        collapse=True → 'standaard visualisatiekeuzen': alle kleuren uit de 10- en
        12-serie worden samengevoegd tot één zwarte waarde, zodat alleen de
        basisvariatie overblijft."""
        src = self.app.table_src("obj_new")
        if not os.path.isdir(src):
            messagebox.showwarning(
                "Geen map", "Vul bij 'Locaties' de map objectentabellen-nieuw in "
                "(bijv. tabellen/publicatie/objectentabellen/5-2).")
            return

        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._logmsg("Visualisatiekeuzen tellen (lw_b..lt_t)"
                     + (" — 10/12-serie samengevoegd" if collapse else "") + "…")
        data = ot_compare.visualisatie_combinaties(src, collapse_black=collapse)
        if data["total_objects"] == 0:
            messagebox.showinfo(
                "Niets gevonden",
                "Geen objecten met visualisatie-kolommen (lw_b..lt_t) gevonden.")
            self._logmsg("Geen objecten gevonden.")
            return

        version = self.app.version_new_var.get().strip()
        vdash = version.replace(".", "-")
        base_out = self.app.loc["index_output"].get().strip()
        if os.path.isdir(base_out) or base_out.endswith(("/", "\\")):
            overview_dir = base_out
        elif base_out:
            overview_dir = os.path.dirname(base_out)
        else:
            overview_dir = src
        out_dir = os.path.join(overview_dir, "expertcommissie")
        stem = "standaard-visualisatiekeuzen" if collapse else "visualisatiekeuzen"
        fname = f"{stem}-{vdash}.html" if vdash else f"{stem}.html"
        output = os.path.join(out_dir, fname)

        # Kleurnummer -> hex uit het Lijnkleuren-overzicht (voor de kleurblokjes).
        pub_root = self.app.loc["index_root"].get().strip()
        color_map = {}
        for d in (pub_root, overview_dir):
            if not d:
                continue
            lk = os.path.join(d, f"Lijnkleuren-{vdash}.html" if vdash
                              else "Lijnkleuren.html")
            color_map = ot_compare.read_lijnkleuren_mapping(lk)
            if color_map:
                self._logmsg(f"{len(color_map)} kleurnummers uit {os.path.basename(lk)}.")
                break
        if not color_map:
            self._logmsg("Geen Lijnkleuren-overzicht gevonden; kleurblokjes alleen "
                         "voor letterlijke R,G,B-waarden.")

        titel = ("Overzicht standaard visualisatiekeuzen" if collapse
                 else "Overzicht visualisatiekeuzen")
        html_txt = ot_html.build_visualisatiekeuzen_html(
            data, title=f"{titel} {version}".strip(),
            version=version, color_map=color_map, collapsed=collapse)
        try:
            os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
            with open(output, "w", encoding="utf-8") as f:
                f.write(html_txt)
        except OSError as exc:
            messagebox.showerror("Fout", str(exc))
            self._logmsg("FOUT: " + str(exc))
            return

        self._logmsg(f"{data['unique']} unieke visualisatiekeuze(n) over "
                     f"{data['total_objects']} object(en).")
        self._logmsg(f"Overzicht geschreven: {output}")
        self.app.save_config()
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(output))

    def on_generate_unieke_lijntypes(self) -> None:
        """Overzicht unieke lijntypes: lijntypes met dezelfde autocaddef worden
        samengevoegd. Bron is de lijntypes-map. Uitvoer in 'expertcommissie'."""
        src = self.app.table_src("lijn_new")
        if not os.path.isdir(src):
            messagebox.showwarning(
                "Geen map", "Vul bij 'Locaties' de map lijntypes-nieuw in "
                "(bijv. tabellen/publicatie/lijntypes/5-2).")
            return

        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._logmsg("Lijntypes groeperen op autocaddef…")
        data = ot_compare.lijntype_autocaddef_groups(src)
        if data["total_rows"] == 0:
            messagebox.showinfo(
                "Niets gevonden", "Geen lijntypes met een autocaddef-kolom gevonden.")
            self._logmsg("Geen lijntypes gevonden.")
            return

        version = self.app.version_new_var.get().strip()
        vdash = version.replace(".", "-")
        base_out = self.app.loc["index_output"].get().strip()
        if os.path.isdir(base_out) or base_out.endswith(("/", "\\")):
            out_dir = base_out
        elif base_out:
            out_dir = os.path.dirname(base_out)
        else:
            out_dir = src
        out_dir = os.path.join(out_dir, "expertcommissie")
        fname = f"unieke-lijntypes-{vdash}.html" if vdash else "unieke-lijntypes.html"
        output = os.path.join(out_dir, fname)

        html_txt = ot_html.build_unieke_lijntypes_html(
            data, title=f"Overzicht unieke lijntypes {version}".strip(),
            version=version)
        try:
            os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
            with open(output, "w", encoding="utf-8") as f:
                f.write(html_txt)
        except OSError as exc:
            messagebox.showerror("Fout", str(exc))
            self._logmsg("FOUT: " + str(exc))
            return

        self._logmsg(f"{data['unique']} unieke autocaddef-definitie(s) over "
                     f"{data['total_names']} lijntype(s).")
        self._logmsg(f"Overzicht geschreven: {output}")
        self.app.save_config()
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(output))


# ---------------------------------------------------------------------------
# Tabblad 'ID's': eerstvolgende vrije ID per soort + controles
# ---------------------------------------------------------------------------
# Elke soort heeft zijn EIGEN ID-reeks (gehele getallen, beginnend bij 1). Per
# soort: (sleutel, label, loc-key nieuw, loc-key vorig, ID-kolom, URI-kolom, het
# woord voor de rij-eenheid in de log, exclude-dict of None, naamkolom). De naam-
# kolom (omschrijving/symbool/arcering) toont een mensleesbare naam i.p.v. alleen
# de URI. De generieke lijntypes CONTINUOUS/V-CONTINUOUS-SO komen uit een andere
# publicatie en horen niet bij de eigen ID-reeks -> buiten de ID-analyse laten.
_LIJN_ID_EXCLUDE = {"match_col": "omschrijving",
                    "values": {"CONTINUOUS", "V-CONTINUOUS-SO"}}
# Laatste twee velden: scope_col + scope_strip — waaruit de hoofdgroep per rij
# wordt afgeleid als de bestandsnaam er geen bevat (één gecombineerd bestand,
# bijv. symbolen-5-2.csv). Symbolen: 'sbibliotheek' (SGR -> strip S -> GR);
# arceringen: 'abibliotheek' (AGR -> strip A -> GR); lijntypes/objecten hebben de
# kolom 'hoofdgroep' met de code al letterlijk (geen strip). Zo rollen ook
# dubbele-ID-fouten uit een combinatiebestand op naar de juiste hoofdgroep (en
# naar het publicatie-overzicht).
_ID_PROFILES = [
    ("obj",  "Objecten",   "obj_new",  "obj_old",  "id_nummer", "objectURI",   "objecten",  None,            "omschrijving", "hoofdgroep",   False),
    ("sym",  "Symbolen",   "sym_new",  "sym_old",  "id",        "symboolURI",  "symbolen",  None,            "symbool",      "sbibliotheek", True),
    ("arc",  "Arceringen", "arc_new",  "arc_old",  "id",        "arceringURI", "arceringen", None,            "arcering",     "abibliotheek", True),
    ("lijn", "Lijntypes",  "lijn_new", "lijn_old", "id",        "lijntypeURI", "lijntypes", _LIJN_ID_EXCLUDE, "omschrijving", "hoofdgroep",   False),
]

# Naam ↔ URI-controle: dubbele namen (binnen een hoofdgroep) die aan >1 URI hangen,
# over beide publicaties heen. Per soort: (key, new_key, old_key, name_col, uri_col,
# hoofd_col, exclude). hoofd_col wordt gebruikt om de hoofdgroep te bepalen wanneer
# de oude bron één gecombineerd bestand is (symbolen/arceringen/lijntypes); voor
# objecten staat oud per hoofdgroep en komt de hoofdgroep uit de bestandsnaam.
_NAME_URI_PROFILES = [
    ("obj",  "obj_new",  "obj_old",  "omschrijving", "objectURI",   "",             None),
    ("sym",  "sym_new",  "sym_old",  "symbool",      "symboolURI",  "sbibliotheek", None),
    ("arc",  "arc_new",  "arc_old",  "arcering",     "arceringURI", "abibliotheek", None),
    ("lijn", "lijn_new", "lijn_old", "omschrijving", "lijntypeURI", "hoofdgroep",   _LIJN_ID_EXCLUDE),
]


class IdTab(ttk.Frame):
    """Bepaalt PER soort (objecten, symbolen, arceringen, lijntypes) — elk met
    een eigen ID-reeks van gehele getallen vanaf 1 — het eerstvolgende vrije ID
    op basis van de nieuwe én de vorige publicatie. Toont ook de rijen zonder ID
    en controleert op dubbel gebruikte ID's en op URI's met een verschillend ID
    in beide publicaties. Mappen/bestanden komen van het tabblad 'Locaties'."""

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self.next_vars: dict[str, tk.StringVar] = {}
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555",
            text="Bepaalt per soort (objecten, symbolen, arceringen, lijntypes) "
                 "het eerstvolgende vrije ID-nummer — elke soort heeft een eigen "
                 "reeks gehele getallen vanaf 1. Gebaseerd op de nieuwe én vorige "
                 "publicatie (mappen/bestanden op 'Locaties'). Controleert ook op "
                 "dubbel gebruikte ID's en op URI's met een verschillend ID.").pack(
            anchor="w")

        # Bovenaan per soort een readonly 'eerstvolgende vrije ID' + kopieer-knop.
        summary = ttk.LabelFrame(self, text="Eerstvolgende vrije ID per soort",
                                 padding=8)
        summary.pack(fill="x", pady=8)
        for row, (key, label, *_rest) in enumerate(_ID_PROFILES):
            ttk.Label(summary, text=f"{label}:").grid(
                row=row, column=0, sticky="w", pady=1)
            var = tk.StringVar(value="—")
            self.next_vars[key] = var
            ttk.Entry(summary, textvariable=var, width=10, state="readonly",
                      font=("Consolas", 11, "bold")).grid(
                row=row, column=1, sticky="w", padx=(8, 4), pady=1)
            ttk.Button(summary, text="Kopieer",
                       command=lambda k=key: self._copy(k)).grid(
                row=row, column=2, padx=2)

        btns = ttk.Frame(self)
        btns.pack(anchor="w")
        ttk.Button(btns, text="Analyseer ID's", command=self.on_analyze
                   ).pack(side="left")
        ttk.Button(btns, text="Bewaar als HTML", command=self.on_save_html
                   ).pack(side="left", padx=(8, 0))

        logframe = ttk.LabelFrame(self, text="Resultaat", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=16, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    # -- helpers -----------------------------------------------------------
    def _logmsg(self, msg: str = "") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clearlog(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _copy(self, key: str) -> None:
        val = self.next_vars[key].get().strip()
        if val and val != "—":
            self.clipboard_clear()
            self.clipboard_append(val)

    @staticmethod
    def _valid(path: str) -> bool:
        return bool(path) and (os.path.isdir(path) or os.path.isfile(path))

    # -- analyse -----------------------------------------------------------
    def _run(self) -> tuple[list, bool]:
        """Voer de analyse per soort uit. Geeft (sections, any_source) terug;
        elke section = {key,label,id_col,woord,skipped,res}. Zet ook de
        'eerstvolgende vrije ID'-velden."""
        sections = []
        any_source = False
        for (key, label, new_key, old_key, id_col, uri_col, woord, exclude,
             name_col, scope_col, scope_strip) in _ID_PROFILES:
            new_src = self.app.table_src(new_key)
            old_src = self.app.table_src(old_key)
            if not self._valid(new_src) and not self._valid(old_src):
                self.next_vars[key].set("—")
                sections.append({"key": key, "label": label, "id_col": id_col,
                                 "woord": woord, "skipped": True, "res": None})
                continue
            any_source = True
            res = ot_compare.analyze_ids(new_src, old_src, id_col, uri_col,
                                         exclude=exclude, name_col=name_col,
                                         scope_col=scope_col,
                                         scope_strip=scope_strip)
            self.next_vars[key].set(str(res["next_free"]))
            sections.append({"key": key, "label": label, "id_col": id_col,
                             "woord": woord, "skipped": False, "res": res})
        return sections, any_source

    def on_analyze(self) -> None:
        self._clearlog()
        sections, any_source = self._run()
        if not any_source:
            messagebox.showwarning(
                "Geen bronnen", "Vul bij 'Locaties' minstens één map/bestand in "
                "voor objecten, symbolen, arceringen of lijntypes.")
            return
        for s in sections:
            if s["skipped"]:
                self._logmsg(f"══ {s['label']} ══")
                self._logmsg("  Overgeslagen: geen geldige map/bestand ingevuld "
                             "bij 'Locaties'.")
                self._logmsg()
                continue
            self._report(s["label"], s["id_col"], s["woord"], s["res"])
        self.app.save_config()

    def on_save_html(self) -> None:
        out_dir = self.app.loc["output_dir"].get().strip()
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen uitvoermap", "Vul bij 'Locaties' een geldige uitvoermap in "
                "om de HTML op te slaan.")
            return
        sections, any_source = self._run()
        if not any_source:
            messagebox.showwarning(
                "Geen bronnen", "Vul bij 'Locaties' minstens één map/bestand in "
                "voor objecten, symbolen, arceringen of lijntypes.")
            return
        html = ot_html.build_id_report_html(
            sections, title="ID-controle",
            version_new=self.app.version_new_var.get().strip(),
            version_old=self.app.version_old_var.get().strip())
        path = os.path.join(out_dir, "id-controle.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        self._logmsg(f"HTML opgeslagen: {path}")
        self.app.save_config()
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(path))

    def _report(self, label: str, id_col: str, woord: str, res: dict) -> None:
        self._logmsg(f"══ {label} ══")
        self._logmsg(f"{label} ingelezen: {len(res['new'])} (nieuw) + "
                     f"{len(res['old'])} (vorig) = "
                     f"{len(res['new']) + len(res['old'])}.")
        self._logmsg(f"Hoogste bestaande ID: {res['highest']}")
        self._logmsg(f"EERSTVOLGENDE VRIJE ID: {res['next_free']}")
        self._logmsg()

        # Rijen zonder ID (beide publicaties).
        blanks_new = res["blanks_new"]
        blanks_old = res["blanks_old"]
        total_blanks = len(blanks_new) + len(blanks_old)
        if total_blanks == 0:
            self._logmsg(f"{woord.upper()} ZONDER {id_col}: geen.")
            self._logmsg()
        else:
            self._logmsg(f"{woord.upper()} ZONDER {id_col}: {total_blanks} "
                         f"({len(blanks_new)} nieuw, {len(blanks_old)} vorig).")
            if blanks_new:
                self._logmsg(f"  Nieuwe publicatie ({len(blanks_new)}) — voorstel: "
                             f"ken achtereenvolgens {res['next_free']} t/m "
                             f"{res['next_free'] + len(blanks_new) - 1} toe:")
                for i, rec in enumerate(blanks_new):
                    self._logmsg(f"   {res['next_free'] + i:>6}  "
                                 f"{self._name_of(rec)}  "
                                 f"[{rec['file']} r{rec['row']}]")
            if blanks_old:
                self._logmsg(f"  Vorige publicatie ({len(blanks_old)}):")
                for rec in blanks_old:
                    self._logmsg(f"          {self._name_of(rec)}  "
                                 f"[{rec['file']} r{rec['row']}]")
            self._logmsg()

        # Controle 1: dubbel gebruikte ID's.
        dups = res["duplicates"]
        if dups:
            self._logmsg(f"⚠ DUBBELE ID'S: {len(dups)} ID('s) worden door meer "
                         f"dan één {woord[:-1] if woord.endswith('en') else woord}"
                         f" gebruikt:")
            for d in dups:
                self._logmsg(f"   ID {d['id']} -> {len(d['uris'])} stuks:")
                for rec in d["records"]:
                    self._logmsg(f"        {rec['source']}: {self._name_of(rec)}  "
                                 f"[{rec['file']} r{rec['row']}]")
        else:
            self._logmsg("✓ Geen dubbel gebruikte ID's gevonden.")
        self._logmsg()

        # Controle 2: zelfde URI, ander ID in oud vs. nieuw.
        mism = res["mismatches"]
        if mism:
            self._logmsg(f"⚠ VERSCHILLEND ID: {len(mism)} met dezelfde URI hebben "
                         f"in de vorige en nieuwe publicatie een ander ID:")
            for m in mism:
                naam = m.get("name") or m["uri"] or "(geen naam)"
                self._logmsg(f"   {naam}: nieuw={m['new_id']}  "
                             f"vorig={m['old_id']}")
        else:
            self._logmsg("✓ Elke URI die in beide publicaties voorkomt heeft "
                         "hetzelfde ID.")

        # Niet-gehele ID's (uitgesloten van de 'hoogste'-berekening).
        nonint = res["noninteger"]
        if nonint:
            self._logmsg()
            self._logmsg(f"Let op: {len(nonint)} niet-geheel ID('s) genegeerd bij "
                         f"het bepalen van het hoogste nummer:")
            for rec in nonint[:20]:
                self._logmsg(f"   '{rec['id']}'  {self._name_of(rec)}  "
                             f"[{rec['source']}: {rec['file']} r{rec['row']}]")
            if len(nonint) > 20:
                self._logmsg(f"   … en nog {len(nonint) - 20}.")
        self._logmsg()

    @staticmethod
    def _name_of(rec: dict) -> str:
        """Mensleesbare naam voor een ID-record; valt terug op de URI."""
        return rec.get("name") or rec.get("uri") or "(geen naam)"


# ---------------------------------------------------------------------------
# Tabblad 'Optie-fase-check': fase/optie consistent met de gecodeerde naam
# ---------------------------------------------------------------------------
# Per soort: (sleutel, label, loc-key nieuw, naamkolom, over te slaan namen).
# Alleen symbolen, lijntypes en arceringen (NIET de objectentabellen). De
# generieke lijntypes CONTINUOUS/V-CONTINUOUS-SO komen uit een andere publicatie
# met bewust lege fase/optie -> overslaan.
_NAME_PROFILES = [
    ("sym",  "Symbolen",   "sym_new",  "symbool",      ()),
    ("lijn", "Lijntypes",  "lijn_new", "omschrijving", ("CONTINUOUS", "V-CONTINUOUS-SO")),
    ("arc",  "Arceringen", "arc_new",  "arcering",     ()),
]


class OptieFaseCheckTab(ttk.Frame):
    """Controleert voor symbolen, lijntypes en arceringen of de kolommen 'fase'
    en 'optie' kloppen met de gecodeerde naam. Voorvoegsel V-/B-/… hoort als
    die letter in 'fase' te staan; een achtervoegsel -SO/-SOMM/-SOD/-SODMM/-D/
    -MM/-DMM hoort (zonder '-') in 'optie' te staan. Leest de nieuwe publicatie
    uit het tabblad 'Locaties'."""

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555", justify="left",
            text="Controleert symbolen, lijntypes en arceringen op een 'fase' en "
                 "'optie' die klopt met de naam. Voorvoegsel V-/B-/… → die letter "
                 "hoort in 'fase'; achtervoegsel -S/-SO/-SOMM/-SOD/-SODMM/-D/-MM/"
                 "-DMM → dat (zonder '-') hoort in 'optie'. Gebaseerd op de nieuwe "
                 "publicatie (mappen op 'Locaties').").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(anchor="w", pady=(8, 0))
        ttk.Button(btns, text="Analyseer optie/fase", command=self.on_analyze
                   ).pack(side="left")
        ttk.Button(btns, text="Bewaar als HTML", command=self.on_save_html
                   ).pack(side="left", padx=(8, 0))

        logframe = ttk.LabelFrame(self, text="Resultaat", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=18, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str = "") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clearlog(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    @staticmethod
    def _valid(path: str) -> bool:
        return bool(path) and (os.path.isdir(path) or os.path.isfile(path))

    def _run(self) -> tuple[list, bool]:
        """Voer de optie/fase-controle per soort uit. Geeft (sections,
        any_source) terug; elke section = {label, skipped, violations}."""
        sections = []
        any_source = False
        for key, label, new_key, name_col, excl in _NAME_PROFILES:
            src = self.app.table_src(new_key)
            if not self._valid(src):
                sections.append({"label": label, "skipped": True,
                                 "violations": []})
                continue
            any_source = True
            viol = ot_compare.check_fase_optie(src, name_col, exclude_names=excl)
            sections.append({"label": label, "skipped": False, "violations": viol})
        return sections, any_source

    def on_analyze(self) -> None:
        self._clearlog()
        sections, any_source = self._run()
        if not any_source:
            messagebox.showwarning(
                "Geen bronnen", "Vul bij 'Locaties' minstens één map in voor "
                "symbolen, lijntypes of arceringen.")
            return
        total = 0
        for s in sections:
            self._logmsg(f"══ {s['label']} ══")
            if s["skipped"]:
                self._logmsg("  Overgeslagen: geen geldige map/bestand ingevuld "
                             "bij 'Locaties'.")
                self._logmsg()
                continue
            total += len(s["violations"])
            self._report(s["violations"])
        if total == 0:
            self._logmsg("Geen afwijkingen gevonden — alle 'fase' en 'optie' "
                         "kloppen met de naam.")

    def on_save_html(self) -> None:
        out_dir = self.app.loc["output_dir"].get().strip()
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen uitvoermap", "Vul bij 'Locaties' een geldige uitvoermap in "
                "om de HTML op te slaan.")
            return
        sections, any_source = self._run()
        if not any_source:
            messagebox.showwarning(
                "Geen bronnen", "Vul bij 'Locaties' minstens één map in voor "
                "symbolen, lijntypes of arceringen.")
            return
        html = ot_html.build_fase_optie_html(
            sections, title="Optie-fase-check",
            version_new=self.app.version_new_var.get().strip())
        path = os.path.join(out_dir, "optie-fase-check.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        self._logmsg(f"HTML opgeslagen: {path}")
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(path))

    def _report(self, viol: list) -> None:
        if not viol:
            self._logmsg("  ✓ Alle 'fase' en 'optie' kloppen met de naam.")
            self._logmsg()
            return
        fase = [v for v in viol if v["kind"] == "fase"]
        optie = [v for v in viol if v["kind"] == "optie"]

        def dump(titel: str, items: list, col: str) -> None:
            if not items:
                return
            self._logmsg(f"  {titel}: {len(items)}")
            for v in items:
                got = v["got"] or "(leeg)"
                exp = v["expected"] or "(leeg)"
                self._logmsg(f"     {v['name']}")
                self._logmsg(f"        {col}: is '{got}'  →  verwacht '{exp}'  "
                             f"[{v['file']} r{v['row']}]")

        dump("FASE-afwijkingen (fout)", fase, "fase")
        dump("OPTIE-afwijkingen (fout)", optie, "optie")
        self._logmsg()


# ---------------------------------------------------------------------------
# Tabblad 'Objectenboom': controleert de hiërarchie van de objecten
# ---------------------------------------------------------------------------
_TREE_ERR_LABELS = {
    "count": "verkeerd aantal segmenten (geen +1 t.o.v. ouder)",
    "prefix": "naam is geen uitbreiding van de oudernaam",
    "separator": "scheidingsteken klopt niet (oudernaam niet exact vooraan)",
    "orphan": "bovenliggend id onbekend",
    "root_multi": "hoofdobject met meer dan één segment",
    "subobjecten": "meer dan 5 subobjecten in de laagnaam",
}


class ObjectTreeTab(ttk.Frame):
    """Controleert de boomstructuur van de objecten. De objecten vormen een boom
    via 'kind_van' (= id_nummer van het bovenliggende object; leeg = bovenaan).
    Regel: een onderliggend object heeft precies één segment (gescheiden door
    '-'/'_') méér dan zijn ouder, en de oudernaam is het begin van de kindnaam.
    Leest de nieuwe objectenmap uit het tabblad 'Locaties'."""

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555", justify="left",
            text="Controleert de boomstructuur van de objecten. De boom volgt "
                 "uit 'kind_van' (het id_nummer van het bovenliggende object; "
                 "leeg = bovenaan). Een onderliggend object hoort precies één "
                 "segment méér te hebben dan zijn ouder — niet meer, niet "
                 "minder — en de oudernaam hoort het begin van de kindnaam te "
                 "zijn. Ook wordt gecontroleerd of een laagnaam niet meer dan "
                 "5 subobjecten bevat. Gebaseerd op de nieuwe objectenmap "
                 "(tabblad 'Locaties').").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(anchor="w", pady=(8, 0))
        ttk.Button(btns, text="Controleer boomstructuur", command=self.on_analyze
                   ).pack(side="left")
        ttk.Button(btns, text="Bewaar als HTML", command=self.on_save_html
                   ).pack(side="left", padx=(8, 0))

        logframe = ttk.LabelFrame(self, text="Resultaat", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=18, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str = "") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clearlog(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    @staticmethod
    def _valid(path: str) -> bool:
        return bool(path) and (os.path.isdir(path) or os.path.isfile(path))

    def _run(self) -> dict | None:
        src = self.app.table_src("obj_new")
        if not self._valid(src):
            return None
        return ot_compare.check_object_tree(src)

    def on_analyze(self) -> None:
        self._clearlog()
        res = self._run()
        if res is None:
            messagebox.showwarning(
                "Geen bron", "Vul bij 'Locaties' een geldige map voor de nieuwe "
                "objectentabellen in.")
            return
        n_layers = (res["max_depth"] + 1) if res["nodes"] else 0
        self._logmsg(f"Objecten ingelezen: {res['count']}")
        self._logmsg(f"Hoofdobjecten (roots): {len(res['roots'])}")
        self._logmsg(f"Aantal lagen: {n_layers}")
        self._logmsg()
        errors = res["errors"]
        if not errors:
            self._logmsg("✓ Geen fouten gevonden — elk onderliggend object heeft "
                         "precies één segment meer dan zijn bovenliggende object.")
            return
        self._logmsg(f"⚠ {len(errors)} fout(en) gevonden:")
        self._logmsg()
        # groeperen per type voor een leesbaar rapport
        by_type: dict[str, list] = {}
        for e in errors:
            by_type.setdefault(e["type"], []).append(e)
        for t, items in by_type.items():
            self._logmsg(f"── {t}: {_TREE_ERR_LABELS.get(t, t)} ({len(items)}) ──")
            for e in items:
                par = (f"ouder '{e['parent_name']}' (#{e['parent']})"
                       if e.get("parent") else "geen ouder")
                self._logmsg(f"   {e['name']} (#{e['id']}) — {par}")
                self._logmsg(f"      {e['detail']}")
            self._logmsg()

    def on_save_html(self) -> None:
        out_dir = self.app.loc["output_dir"].get().strip()
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen uitvoermap", "Vul bij 'Locaties' een geldige uitvoermap in "
                "om de HTML op te slaan.")
            return
        res = self._run()
        if res is None:
            messagebox.showwarning(
                "Geen bron", "Vul bij 'Locaties' een geldige map voor de nieuwe "
                "objectentabellen in.")
            return
        html = ot_html.build_object_tree_html(
            res, title="Objectenboom",
            version_new=self.app.version_new_var.get().strip())
        path = os.path.join(out_dir, "objectenboom.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        self._logmsg(f"HTML opgeslagen: {path}")
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(path))


# ---------------------------------------------------------------------------
# Tabblad 'Lijntype-gebruik': wordt elk lijntype ook in de objecten gebruikt?
# ---------------------------------------------------------------------------
class LijntypeUsageTab(ttk.Frame):
    """Controleert of elk bestaand lijntype ook in de objectentabel wordt
    gebruikt. Detectie op NAAM: de objecten verwijzen in de kolommen
    lt_b/lt_n/lt_v/lt_t naar de naam ('omschrijving') van een lijntype. Leest de
    nieuwe lijntypes- én objectenmap uit het tabblad 'Locaties'."""

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555", justify="left",
            text="Controleert of elk lijntype ook in de objectentabel wordt "
                 "gebruikt. De objecten verwijzen op naam (kolommen "
                 "lt_b/lt_n/lt_v/lt_t) naar een lijntype. Welke lijntypes "
                 "bestaan wel maar worden nergens gebruikt? Gebaseerd op de "
                 "nieuwe lijntypes- en objectenmap (tabblad "
                 "'Locaties').").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(anchor="w", pady=(8, 0))
        ttk.Button(btns, text="Controleer lijntype-gebruik", command=self.on_analyze
                   ).pack(side="left")
        ttk.Button(btns, text="Bewaar als HTML", command=self.on_save_html
                   ).pack(side="left", padx=(8, 0))

        logframe = ttk.LabelFrame(self, text="Resultaat", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=18, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str = "") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clearlog(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    @staticmethod
    def _valid(path: str) -> bool:
        return bool(path) and (os.path.isdir(path) or os.path.isfile(path))

    def _run(self) -> dict | None:
        lijn = self.app.table_src("lijn_new")
        obj = self.app.table_src("obj_new")
        if not self._valid(lijn) or not self._valid(obj):
            return None
        return ot_compare.check_lijntype_usage(lijn, obj)

    def on_analyze(self) -> None:
        self._clearlog()
        res = self._run()
        if res is None:
            messagebox.showwarning(
                "Geen bronnen", "Vul bij 'Locaties' een geldige map in voor "
                "zowel de nieuwe lijntypes als de nieuwe objectentabellen.")
            return
        variant = res.get("unused_variant", [])
        self._logmsg(f"Lijntypes: {res['lijn_total']}  "
                     f"(gebruikt: {len(res['used'])}, "
                     f"niet gebruikt: {len(res['unused'])}, "
                     f"variant-waarschuwing: {len(variant)})")
        self._logmsg()
        unused = res["unused"]
        if not unused:
            self._logmsg("✓ Elk lijntype wordt in de objectentabel gebruikt.")
        else:
            self._logmsg(f"✗ {len(unused)} fout(en): lijntype(s) niet gebruikt "
                         "in de objecten:")
            for u in unused:
                self._logmsg(f"   {u['name']}   [hoofdgroep {u['hoofdgroep']}, "
                             f"{u['file']}]")
        if variant:
            self._logmsg()
            self._logmsg(f"⚠ Waarschuwing: {len(variant)} niet-gebruikt(e) "
                         "lijntype(s) met 'VARIANT' in de naam (bewust toegestaan, "
                         "geen fout):")
            for u in variant:
                self._logmsg(f"   {u['name']}   [hoofdgroep {u['hoofdgroep']}, "
                             f"{u['file']}]")

    def on_save_html(self) -> None:
        out_dir = self.app.loc["output_dir"].get().strip()
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen uitvoermap", "Vul bij 'Locaties' een geldige uitvoermap in "
                "om de HTML op te slaan.")
            return
        res = self._run()
        if res is None:
            messagebox.showwarning(
                "Geen bronnen", "Vul bij 'Locaties' een geldige map in voor "
                "zowel de nieuwe lijntypes als de nieuwe objectentabellen.")
            return
        html = ot_html.build_lijntype_usage_html(
            res, title="Lijntype-gebruik",
            version_new=self.app.version_new_var.get().strip())
        path = os.path.join(out_dir, "lijntype-gebruik.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        self._logmsg(f"HTML opgeslagen: {path}")
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(path))


class SearchtermTab(ttk.Frame):
    """Controleert of elk symbool/elke arcering via een zoekterm in de
    objectentabel gevonden wordt. De zoekterm is de sobject-waarde (symbolen)
    resp. aobject-waarde (arceringen) uit de objecten; een naam is 'gevonden' als
    zo'n waarde als tekst in de symbool-/arceringnaam voorkomt. Leest de nieuwe
    symbolen-, arceringen- en objectenmap uit het tabblad 'Locaties'."""

    # (naam-map-sleutel, naam-kolom, objecten-kolom, label)
    _SOORTEN = [
        ("sym_new", "symbool", "sobject", "symbolen"),
        ("arc_new", "arcering", "aobject", "arceringen"),
    ]

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555", justify="left",
            text="Controleert of elk symbool/elke arcering via een zoekterm in "
                 "de objectentabel wordt gevonden. De zoekterm is de sobject- "
                 "(symbolen) resp. aobject-waarde (arceringen) uit de objecten; "
                 "een naam telt als 'gevonden' als zo'n waarde als tekst in de "
                 "naam voorkomt. Gebaseerd op de nieuwe symbolen-, arceringen- en "
                 "objectenmap (tabblad 'Locaties').").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(anchor="w", pady=(8, 0))
        ttk.Button(btns, text="Controleer zoektermen", command=self.on_analyze
                   ).pack(side="left")
        ttk.Button(btns, text="Bewaar als HTML", command=self.on_save_html
                   ).pack(side="left", padx=(8, 0))

        logframe = ttk.LabelFrame(self, text="Resultaat", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=18, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str = "") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clearlog(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    @staticmethod
    def _valid(path: str) -> bool:
        return bool(path) and (os.path.isdir(path) or os.path.isfile(path))

    def _run(self) -> list | None:
        obj = self.app.table_src("obj_new")
        if not self._valid(obj):
            return None
        sections = []
        for name_key, name_col, obj_col, label in self._SOORTEN:
            src = self.app.table_src(name_key)
            if not self._valid(src):
                continue
            res = ot_compare.check_searchterm_coverage(src, obj, name_col, obj_col)
            res["label"] = label
            res["obj_col"] = obj_col
            sections.append(res)
        return sections or None

    def on_analyze(self) -> None:
        self._clearlog()
        sections = self._run()
        if sections is None:
            messagebox.showwarning(
                "Geen bronnen", "Vul bij 'Locaties' een geldige objectenmap in "
                "en minstens één van de symbolen- of arceringenmap.")
            return
        for s in sections:
            self._logmsg(f"{s['label'].capitalize()}: {s['total']}  "
                         f"(gevonden: {s['found']}, "
                         f"niet gevonden: {len(s['not_found'])}; "
                         f"{s['term_count']} zoektermen)")
            nf = s["not_found"]
            if not nf:
                self._logmsg("   ✓ Elke naam bevat een zoekterm.")
            else:
                for d in nf:
                    self._logmsg(f"   {d['name']}   [{d['file']}]")
            self._logmsg()

    def on_save_html(self) -> None:
        out_dir = self.app.loc["output_dir"].get().strip()
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen uitvoermap", "Vul bij 'Locaties' een geldige uitvoermap in "
                "om de HTML op te slaan.")
            return
        sections = self._run()
        if sections is None:
            messagebox.showwarning(
                "Geen bronnen", "Vul bij 'Locaties' een geldige objectenmap in "
                "en minstens één van de symbolen- of arceringenmap.")
            return
        html = ot_html.build_searchterm_html(
            sections, title="Zoekterm-controle",
            version_new=self.app.version_new_var.get().strip())
        path = os.path.join(out_dir, "zoekterm-controle.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        self._logmsg(f"HTML opgeslagen: {path}")
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(path))


class SearchtermMinTab(ttk.Frame):
    """Controleert de omgekeerde richting van SearchtermTab: vindt elke zoekterm
    (sobject-waarde voor symbolen, aobject-waarde voor arceringen) uit de
    objectentabel minstens één symbool/arcering? Er moet er minimaal 1 zijn.
    Leest de nieuwe symbolen-, arceringen- en objectenmap uit 'Locaties'."""

    # (naam-map-sleutel, naam-kolom, objecten-kolom, label)
    _SOORTEN = [
        ("sym_new", "symbool", "sobject", "symbolen"),
        ("arc_new", "arcering", "aobject", "arceringen"),
    ]

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555", justify="left",
            text="Controleert of elke zoekterm uit de objectentabel minstens één "
                 "symbool/arcering vindt (minimaal 1 vereist). De zoekterm is de "
                 "sobject-waarde (symbolen) resp. aobject-waarde (arceringen) uit "
                 "de objecten; een symbool/arcering telt als 'gevonden' als de "
                 "zoekterm als tekst in de naam voorkomt. Gebaseerd op de nieuwe "
                 "symbolen-, arceringen- en objectenmap (tabblad 'Locaties').").pack(
                     anchor="w")

        btns = ttk.Frame(self)
        btns.pack(anchor="w", pady=(8, 0))
        ttk.Button(btns, text="Controleer zoektermen", command=self.on_analyze
                   ).pack(side="left")
        ttk.Button(btns, text="Bewaar als HTML", command=self.on_save_html
                   ).pack(side="left", padx=(8, 0))

        logframe = ttk.LabelFrame(self, text="Resultaat", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=18, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str = "") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clearlog(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    @staticmethod
    def _valid(path: str) -> bool:
        return bool(path) and (os.path.isdir(path) or os.path.isfile(path))

    def _run(self) -> list | None:
        obj = self.app.table_src("obj_new")
        if not self._valid(obj):
            return None
        sections = []
        for name_key, name_col, obj_col, label in self._SOORTEN:
            src = self.app.table_src(name_key)
            if not self._valid(src):
                continue
            res = ot_compare.check_searchterm_min(obj, src, obj_col, name_col)
            res["label"] = label
            res["obj_col"] = obj_col
            sections.append(res)
        return sections or None

    def on_analyze(self) -> None:
        self._clearlog()
        sections = self._run()
        if sections is None:
            messagebox.showwarning(
                "Geen bronnen", "Vul bij 'Locaties' een geldige objectenmap in "
                "en minstens één van de symbolen- of arceringenmap.")
            return
        for s in sections:
            self._logmsg(f"{s['obj_col']}: {s['total']} zoektermen  "
                         f"(met treffer: {s['ok']}, "
                         f"zonder treffer: {len(s['empty'])}; "
                         f"{s['name_count']} {s['label']})")
            empty = s["empty"]
            if not empty:
                self._logmsg(f"   ✓ Elke zoekterm vindt minstens één {s['label']}.")
            else:
                for d in empty:
                    files = ", ".join(d.get("files", []))
                    self._logmsg(f"   {d['term']}   [{files}]")
            self._logmsg()

    def on_save_html(self) -> None:
        out_dir = self.app.loc["output_dir"].get().strip()
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen uitvoermap", "Vul bij 'Locaties' een geldige uitvoermap in "
                "om de HTML op te slaan.")
            return
        sections = self._run()
        if sections is None:
            messagebox.showwarning(
                "Geen bronnen", "Vul bij 'Locaties' een geldige objectenmap in "
                "en minstens één van de symbolen- of arceringenmap.")
            return
        html = ot_html.build_searchterm_min_html(
            sections, title="Zoekterm-treffers",
            version_new=self.app.version_new_var.get().strip())
        path = os.path.join(out_dir, "zoekterm-treffers.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        self._logmsg(f"HTML opgeslagen: {path}")
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(path))


class FaseVisualisatieTab(ttk.Frame):
    """Controleert of elk object voor alle fasen (Bestaand/Nieuw/Vervallen/
    Tijdelijk) een visualisatie heeft. De hoofdgroepen AL en ZZ hebben alleen
    een bestaande-situatie-visualisatie (fase B). Leest de nieuwe objectenmap
    uit het tabblad 'Locaties'."""

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555", justify="left",
            text="Controleert of elk object voor alle fasen een visualisatie "
                 "heeft: Bestaand, Nieuw, Vervallen en Tijdelijk (velden "
                 "lw/kl*/lt per fase). De hoofdgroepen AL en ZZ hebben alleen "
                 "een visualisatie voor de bestaande situatie (fase B). "
                 "Gebaseerd op de nieuwe objectenmap (tabblad "
                 "'Locaties').").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(anchor="w", pady=(8, 0))
        ttk.Button(btns, text="Controleer fase-visualisatie",
                   command=self.on_analyze).pack(side="left")
        ttk.Button(btns, text="Bewaar als HTML", command=self.on_save_html
                   ).pack(side="left", padx=(8, 0))

        logframe = ttk.LabelFrame(self, text="Resultaat", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=18, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str = "") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clearlog(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    @staticmethod
    def _valid(path: str) -> bool:
        return bool(path) and (os.path.isdir(path) or os.path.isfile(path))

    def _run(self) -> dict | None:
        obj = self.app.table_src("obj_new")
        if not self._valid(obj):
            return None
        return ot_compare.check_fase_visualisatie(obj)

    def on_analyze(self) -> None:
        self._clearlog()
        res = self._run()
        if res is None:
            messagebox.showwarning(
                "Geen bron", "Vul bij 'Locaties' een geldige map in voor de "
                "nieuwe objectentabellen.")
            return
        self._logmsg(f"Objecten: {res['total']}  "
                     f"(volledig: {res['ok']}, "
                     f"fase ontbreekt: {len(res['missing'])})")
        self._logmsg()
        missing = res["missing"]
        if not missing:
            self._logmsg("✓ Elk object heeft voor alle verwachte fasen een "
                         "visualisatie.")
        else:
            self._logmsg(f"⚠ {len(missing)} object(en) missen een fase-"
                         "visualisatie:")
            for m in missing:
                self._logmsg(f"   {m['name']}   [hoofdgroep {m['hoofdgroep']}] "
                             f"ontbreekt: {', '.join(m['missing'])}")
        unexpected = res["unexpected"]
        if unexpected:
            self._logmsg()
            self._logmsg(f"⚠ {len(unexpected)} object(en) in AL/ZZ met een "
                         "onverwachte fase-visualisatie:")
            for u in unexpected:
                self._logmsg(f"   {u['name']}   [hoofdgroep {u['hoofdgroep']}] "
                             f"onverwacht: {', '.join(u['extra'])}")

    def on_save_html(self) -> None:
        out_dir = self.app.loc["output_dir"].get().strip()
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen uitvoermap", "Vul bij 'Locaties' een geldige uitvoermap in "
                "om de HTML op te slaan.")
            return
        res = self._run()
        if res is None:
            messagebox.showwarning(
                "Geen bron", "Vul bij 'Locaties' een geldige map in voor de "
                "nieuwe objectentabellen.")
            return
        html = ot_html.build_fase_visualisatie_html(
            res, title="Fase-visualisatie",
            version_new=self.app.version_new_var.get().strip())
        path = os.path.join(out_dir, "fase-visualisatie.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        self._logmsg(f"HTML opgeslagen: {path}")
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(path))


class DuplicateNamesTab(ttk.Frame):
    """Controleert of er binnen één hoofdgroep dubbele namen voorkomen, voor
    objecten, symbolen, lijntypes en arceringen. Een dubbele naam is dezelfde
    naam die binnen hetzelfde bestand (= één hoofdgroep) meer dan eens voorkomt;
    dezelfde naam in verschillende hoofdgroepen telt niet als dubbel. Leest de
    nieuwe mappen uit het tabblad 'Locaties'."""

    # (naam-map-sleutel, naam-kolom, label)
    _SOORTEN = [
        ("obj_new", "omschrijving", "objecten"),
        ("sym_new", "symbool", "symbolen"),
        ("lijn_new", "omschrijving", "lijntypes"),
        ("arc_new", "arcering", "arceringen"),
    ]

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555", justify="left",
            text="Controleert of er binnen één hoofdgroep dubbele namen "
                 "voorkomen, voor objecten, symbolen, lijntypes en arceringen. "
                 "Een dubbele naam is dezelfde naam die binnen hetzelfde bestand "
                 "(één hoofdgroep) meer dan eens voorkomt; dezelfde naam in "
                 "verschillende hoofdgroepen telt niet als dubbel. Gebaseerd op "
                 "de nieuwe mappen (tabblad 'Locaties').").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(anchor="w", pady=(8, 0))
        ttk.Button(btns, text="Controleer dubbele namen", command=self.on_analyze
                   ).pack(side="left")
        ttk.Button(btns, text="Bewaar als HTML", command=self.on_save_html
                   ).pack(side="left", padx=(8, 0))

        logframe = ttk.LabelFrame(self, text="Resultaat", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=18, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str = "") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clearlog(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    @staticmethod
    def _valid(path: str) -> bool:
        return bool(path) and (os.path.isdir(path) or os.path.isfile(path))

    def _run(self) -> list | None:
        sections = []
        for name_key, name_col, label in self._SOORTEN:
            src = self.app.table_src(name_key)
            if not self._valid(src):
                continue
            res = ot_compare.check_duplicate_names(src, name_col)
            res["label"] = label
            res["name_col"] = name_col
            sections.append(res)
        return sections or None

    def on_analyze(self) -> None:
        self._clearlog()
        sections = self._run()
        if sections is None:
            messagebox.showwarning(
                "Geen bronnen", "Vul bij 'Locaties' minstens één geldige map in "
                "voor objecten, symbolen, lijntypes of arceringen.")
            return
        for s in sections:
            dups = s["duplicates"]
            self._logmsg(f"{s['label'].capitalize()}: {s['total']}  "
                         f"(uniek per hoofdgroep: {s['unique']}, "
                         f"dubbel: {len(dups)})")
            if not dups:
                self._logmsg("   ✓ Geen dubbele namen binnen een hoofdgroep.")
            else:
                for d in dups:
                    self._logmsg(f"   {d['name']}  {d['count']}×   "
                                 f"[{d['file']}]  rij(en) "
                                 f"{', '.join(str(r) for r in d['rows'])}")
            self._logmsg()

    def on_save_html(self) -> None:
        out_dir = self.app.loc["output_dir"].get().strip()
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen uitvoermap", "Vul bij 'Locaties' een geldige uitvoermap in "
                "om de HTML op te slaan.")
            return
        sections = self._run()
        if sections is None:
            messagebox.showwarning(
                "Geen bronnen", "Vul bij 'Locaties' minstens één geldige map in "
                "voor objecten, symbolen, lijntypes of arceringen.")
            return
        html = ot_html.build_duplicate_names_html(
            sections, title="Dubbele namen",
            version_new=self.app.version_new_var.get().strip())
        path = os.path.join(out_dir, "dubbele-namen.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        self._logmsg(f"HTML opgeslagen: {path}")
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(path))


class ElementLinkTab(ttk.Frame):
    """Controleert in de objectentabel de koppeling tussen de `element`-kolom en
    sobject/aobject: bevat `element` het token S dan moet er een sobject zijn (en
    omgekeerd), bevat het A dan moet er een aobject zijn (en omgekeerd). Leest de
    nieuwe objectenmap uit het tabblad 'Locaties'."""

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555", justify="left",
            text="Controleert in de objectentabel of de element-kolom (tokens "
                 "S=symbool, A=arcering) overeenkomt met sobject/aobject: een S "
                 "vereist een sobject en omgekeerd, een A vereist een aobject en "
                 "omgekeerd. Gebaseerd op de nieuwe objectenmap (tabblad "
                 "'Locaties').").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(anchor="w", pady=(8, 0))
        ttk.Button(btns, text="Controleer element-koppeling",
                   command=self.on_analyze).pack(side="left")
        ttk.Button(btns, text="Bewaar als HTML", command=self.on_save_html
                   ).pack(side="left", padx=(8, 0))

        logframe = ttk.LabelFrame(self, text="Resultaat", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=18, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str = "") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clearlog(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    @staticmethod
    def _valid(path: str) -> bool:
        return bool(path) and (os.path.isdir(path) or os.path.isfile(path))

    def _run(self) -> dict | None:
        obj = self.app.table_src("obj_new")
        if not self._valid(obj):
            return None
        return ot_compare.check_element_object_link(obj)

    def on_analyze(self) -> None:
        self._clearlog()
        res = self._run()
        if res is None:
            messagebox.showwarning(
                "Geen bron", "Vul bij 'Locaties' een geldige map in voor de "
                "nieuwe objectentabellen.")
            return
        self._logmsg(f"Objecten: {res['total']}  "
                     f"(correct: {res['ok']}, "
                     f"afwijkend: {len(res['violations'])})")
        self._logmsg()
        violations = res["violations"]
        if not violations:
            self._logmsg("✓ Elk object heeft een consistente element-koppeling.")
        else:
            self._logmsg(f"⚠ {len(violations)} object(en) met een afwijkende "
                         "koppeling:")
            for v in violations:
                self._logmsg(f"   {v['name']}  [element {v['element']}]  "
                             f"{'; '.join(v['problems'])}   "
                             f"[{v['file']} r{v['row']}]")

    def on_save_html(self) -> None:
        out_dir = self.app.loc["output_dir"].get().strip()
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen uitvoermap", "Vul bij 'Locaties' een geldige uitvoermap in "
                "om de HTML op te slaan.")
            return
        res = self._run()
        if res is None:
            messagebox.showwarning(
                "Geen bron", "Vul bij 'Locaties' een geldige map in voor de "
                "nieuwe objectentabellen.")
            return
        html = ot_html.build_element_link_html(
            res, title="Element-koppeling",
            version_new=self.app.version_new_var.get().strip())
        path = os.path.join(out_dir, "element-koppeling.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        self._logmsg(f"HTML opgeslagen: {path}")
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(path))


class SpecialCharsTab(ttk.Frame):
    """Controleert namen van objecten/symbolen/lijntypes/arceringen op tekens die
    in CAD-laag-/symboolnamen niet zijn toegestaan (AutoCAD, MicroStation, LISP).
    Spatie, punt, '-' en '_' zijn toegestaan. Leest de vier nieuwe mappen uit
    'Locaties'. Kleine letters worden apart, informatief, getoond (geen fout)."""

    # (map-sleutel, naam-kolom, label)
    _SOORTEN = [
        ("obj_new", "omschrijving", "objecten"),
        ("sym_new", "symbool", "symbolen"),
        ("lijn_new", "omschrijving", "lijntypes"),
        ("arc_new", "arcering", "arceringen"),
    ]

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555", justify="left",
            text="Controleert de namen op tekens die in CAD-laag- of "
                 "symboolnamen niet werken (AutoCAD, MicroStation) of LISP-tools "
                 "breken, bijv. \\ / , [ ] ( ) < > \" ' : ; ? * | = `. Spaties, "
                 "de punt (decimaalteken), - en _ zijn toegestaan. Kleine letters "
                 "worden apart en informatief getoond (toegestaan voor eenheden "
                 "als mm/Mm en elementsymbolen als Cu). Gebaseerd op de vier "
                 "nieuwe mappen (tabblad 'Locaties').").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(anchor="w", pady=(8, 0))
        ttk.Button(btns, text="Controleer speciale tekens",
                   command=self.on_analyze).pack(side="left")
        ttk.Button(btns, text="Bewaar als HTML", command=self.on_save_html
                   ).pack(side="left", padx=(8, 0))

        logframe = ttk.LabelFrame(self, text="Resultaat", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=18, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str = "") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clearlog(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    @staticmethod
    def _valid(path: str) -> bool:
        return bool(path) and (os.path.isdir(path) or os.path.isfile(path))

    def _run(self) -> list | None:
        sections = []
        for name_key, name_col, label in self._SOORTEN:
            src = self.app.table_src(name_key)
            if not self._valid(src):
                continue
            # ZZ-objecten mogen haakjes in de naam hebben (stramien-/
            # maatvoeringlabels (M), (T1.8), …) — alleen voor de objecten.
            hg_allowed = (ot_compare.OBJECT_SPECIAL_CHAR_UITZONDERINGEN
                          if label == "objecten" else None)
            res = ot_compare.check_special_chars(src, name_col,
                                                 hg_allowed=hg_allowed)
            res["label"] = label
            res["name_col"] = name_col
            sections.append(res)
        return sections or None

    def on_analyze(self) -> None:
        self._clearlog()
        sections = self._run()
        if sections is None:
            messagebox.showwarning(
                "Geen bronnen", "Vul bij 'Locaties' minstens één geldige map in "
                "(objecten/symbolen/lijntypes/arceringen).")
            return
        for s in sections:
            self._logmsg(f"{s['label'].capitalize()}: {s['total']}  "
                         f"(zonder verboden teken: {s['ok']}, "
                         f"met verboden teken: {len(s['violations'])}; "
                         f"HG-uitzondering: {len(s.get('hg_exception', []))}; "
                         f"kleine letter: {len(s['lowercase'])})")
            viol = s["violations"]
            if not viol:
                self._logmsg("   ✓ Geen niet-toegestane tekens.")
            else:
                for d in viol:
                    chars = " ".join(d.get("chars", []))
                    self._logmsg(f"   {d['name']}   [{chars}]   "
                                 f"[{d['file']} r{d['row']}]")
            self._logmsg()

    def on_save_html(self) -> None:
        out_dir = self.app.loc["output_dir"].get().strip()
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen uitvoermap", "Vul bij 'Locaties' een geldige uitvoermap in "
                "om de HTML op te slaan.")
            return
        sections = self._run()
        if sections is None:
            messagebox.showwarning(
                "Geen bronnen", "Vul bij 'Locaties' minstens één geldige map in "
                "(objecten/symbolen/lijntypes/arceringen).")
            return
        html = ot_html.build_special_chars_html(
            sections, title="Speciale tekens",
            forbidden=ot_compare.FORBIDDEN_NAME_CHARS,
            version_new=self.app.version_new_var.get().strip())
        path = os.path.join(out_dir, "speciale-tekens.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        self._logmsg(f"HTML opgeslagen: {path}")
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(path))


class ArceringVerklaringTab(ttk.Frame):
    """Controleert of elke arcering een (lange) verklaring heeft in de kolom
    `vrkl_lang`. Leest de nieuwe arceringenmap uit het tabblad 'Locaties'."""

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555", justify="left",
            text="Controleert of elke arcering een verklaring heeft in de kolom "
                 "vrkl_lang (de tekst voor de legenda/verklaring). Gebaseerd op "
                 "de nieuwe arceringenmap (tabblad 'Locaties').").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(anchor="w", pady=(8, 0))
        ttk.Button(btns, text="Controleer verklaring",
                   command=self.on_analyze).pack(side="left")
        ttk.Button(btns, text="Bewaar als HTML", command=self.on_save_html
                   ).pack(side="left", padx=(8, 0))

        logframe = ttk.LabelFrame(self, text="Resultaat", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=18, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str = "") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clearlog(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    @staticmethod
    def _valid(path: str) -> bool:
        return bool(path) and (os.path.isdir(path) or os.path.isfile(path))

    def _run(self) -> dict | None:
        arc = self.app.table_src("arc_new")
        if not self._valid(arc):
            return None
        return ot_compare.check_arcering_verklaring(arc)

    def on_analyze(self) -> None:
        self._clearlog()
        res = self._run()
        if res is None:
            messagebox.showwarning(
                "Geen bron", "Vul bij 'Locaties' een geldige map in voor de "
                "nieuwe arceringen.")
            return
        self._logmsg(f"Arceringen: {res['total']}  "
                     f"(met verklaring: {res['ok']}, "
                     f"zonder: {len(res['missing'])})")
        self._logmsg()
        missing = res["missing"]
        if not missing:
            self._logmsg("✓ Elke arcering heeft een verklaring.")
        else:
            self._logmsg(f"⚠ {len(missing)} arcering(en) zonder verklaring:")
            for m in missing:
                self._logmsg(f"   {m['name']}   [{m['file']} r{m['row']}]")

    def on_save_html(self) -> None:
        out_dir = self.app.loc["output_dir"].get().strip()
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen uitvoermap", "Vul bij 'Locaties' een geldige uitvoermap in "
                "om de HTML op te slaan.")
            return
        res = self._run()
        if res is None:
            messagebox.showwarning(
                "Geen bron", "Vul bij 'Locaties' een geldige map in voor de "
                "nieuwe arceringen.")
            return
        html = ot_html.build_arcering_verklaring_html(
            res, title="Verklaring",
            version_new=self.app.version_new_var.get().strip())
        path = os.path.join(out_dir, "arcering-verklaring.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        self._logmsg(f"HTML opgeslagen: {path}")
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(path))


# Generieke lijnen die uit een andere publicatie komen en bewust geen
# autocaddef hebben (CONTINUOUS = ingebouwde AutoCAD-lijn) -> overslaan.
_LIJN_DEF_EXCLUDE = ("CONTINUOUS", "V-CONTINUOUS-SO")


class LijntypeDefTab(ttk.Frame):
    """Controleert of elk lijntype een AutoCAD-definitie heeft in de kolom
    `autocaddef`. Leest de nieuwe lijntypesmap uit het tabblad 'Locaties'."""

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555", justify="left",
            text="Controleert of elk lijntype een AutoCAD-definitie heeft in de "
                 "kolom autocaddef. De generieke lijnen CONTINUOUS en "
                 "V-CONTINUOUS-SO worden overgeslagen (die hebben bewust geen "
                 "definitie). Gebaseerd op de nieuwe lijntypesmap (tabblad "
                 "'Locaties').").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(anchor="w", pady=(8, 0))
        ttk.Button(btns, text="Controleer AutoCAD-definitie",
                   command=self.on_analyze).pack(side="left")
        ttk.Button(btns, text="Bewaar als HTML", command=self.on_save_html
                   ).pack(side="left", padx=(8, 0))

        logframe = ttk.LabelFrame(self, text="Resultaat", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=18, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str = "") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clearlog(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    @staticmethod
    def _valid(path: str) -> bool:
        return bool(path) and (os.path.isdir(path) or os.path.isfile(path))

    def _run(self) -> dict | None:
        lijn = self.app.table_src("lijn_new")
        if not self._valid(lijn):
            return None
        return ot_compare.check_lijntype_autocaddef(
            lijn, exclude_names=_LIJN_DEF_EXCLUDE)

    def on_analyze(self) -> None:
        self._clearlog()
        res = self._run()
        if res is None:
            messagebox.showwarning(
                "Geen bron", "Vul bij 'Locaties' een geldige map in voor de "
                "nieuwe lijntypes.")
            return
        self._logmsg(f"Lijntypes: {res['total']}  "
                     f"(met definitie: {res['ok']}, "
                     f"zonder: {len(res['missing'])})")
        self._logmsg("(CONTINUOUS en V-CONTINUOUS-SO worden overgeslagen.)")
        self._logmsg()
        missing = res["missing"]
        if not missing:
            self._logmsg("✓ Elk lijntype heeft een AutoCAD-definitie.")
        else:
            self._logmsg(f"⚠ {len(missing)} lijntype(s) zonder definitie:")
            for m in missing:
                self._logmsg(f"   {m['name']}   [{m['file']} r{m['row']}]")

    def on_save_html(self) -> None:
        out_dir = self.app.loc["output_dir"].get().strip()
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen uitvoermap", "Vul bij 'Locaties' een geldige uitvoermap in "
                "om de HTML op te slaan.")
            return
        res = self._run()
        if res is None:
            messagebox.showwarning(
                "Geen bron", "Vul bij 'Locaties' een geldige map in voor de "
                "nieuwe lijntypes.")
            return
        html = ot_html.build_lijntype_autocaddef_html(
            res, title="AutoCAD-definitie",
            version_new=self.app.version_new_var.get().strip())
        path = os.path.join(out_dir, "lijntype-autocaddef.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        self._logmsg(f"HTML opgeslagen: {path}")
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(path))


# ---------------------------------------------------------------------------
# Tabblad 'Controles': draait ALLE kwaliteitscontroles in één keer en schrijft
# één gecombineerd rapport (controles.html), ingedeeld per tabel in de volgorde
# van docs/managementmanual/2.md. Vervangt de losse controle-tabbladen.
# ---------------------------------------------------------------------------
class ControlesTab(ttk.Frame):
    """Eén knop die alle kwaliteitscontroles draait op de mappen uit 'Locaties'
    en het resultaat in één HTML zet (controles.html), per tabel in de volgorde
    van de managementhandleiding. Elke findings-tabel heeft een sorteerbare
    kolom 'hoofdgroep'. Hergebruikt de _run()-logica van de controle-tabs."""

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555", justify="left",
            text="Draait in één keer alle kwaliteitscontroles (objecten, "
                 "symbolen, arceringen, lijntypes) op de mappen uit het tabblad "
                 "'Locaties' en schrijft het resultaat in één HTML-rapport "
                 "(kwaliteitscontroles-<versie>.html) direct in de changelog-map "
                 "(docs/changelog), ingedeeld per tabel in de volgorde van de "
                 "managementhandleiding. Elke findings-tabel heeft een "
                 "sorteerbare kolom 'hoofdgroep' — klik op een kolomkop om te "
                 "sorteren.").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(anchor="w", pady=(8, 0))
        ttk.Button(btns, text="Draai alle controles → HTML",
                   command=self.on_generate).pack(side="left")

        logframe = ttk.LabelFrame(self, text="Resultaat", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=18, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str = "") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clearlog(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _gather(self) -> dict:
        """Verzamel de ruwe resultaten van alle controles via hun _run()."""
        app = self.app
        id_sections, _ = app.id_tab._run()
        opt_sections, _ = app.optiefase_tab._run()

        def by_label(lst) -> dict:
            return {s["label"].lower(): s for s in (lst or [])}

        def valid_src(p: str) -> bool:
            return bool(p) and (os.path.isdir(p) or os.path.isfile(p))

        def name_uri(nk, ok, name_col, uri_col, hcol, exc):
            ns = app.table_src(nk)
            os_ = app.table_src(ok)
            if not valid_src(ns) and not valid_src(os_):
                return None
            return ot_compare.analyze_name_uri(ns, os_, name_col, uri_col,
                                               hoofd_col=hcol, exclude=exc)

        return {
            "tree": app.objecttree_tab._run(),
            "fasevis": app.fasevis_tab._run(),
            "lwfill": ot_compare.check_lineweight_filled(
                app.table_src("obj_new")),
            "ltfill": ot_compare.check_linetype_filled(
                app.table_src("obj_new")),
            "elemlink": app.elemlink_tab._run(),
            "elemfill": ot_compare.check_element_filled(
                app.table_src("obj_new")),
            "ltv": ot_compare.check_lt_v_vervallen(
                app.table_src("obj_new")),
            "ltvmis": ot_compare.check_lt_v_misplaatst(
                app.table_src("obj_new")),
            "verbkleur": ot_compare.check_verboden_kleur(
                app.table_src("obj_new")),
            "kleurgeldig": ot_compare.check_kleur_geldig(
                app.table_src("obj_new")),
            "lijnusage": app.lijnusage_tab._run(),
            "arcverkl": app.arceringverklaring_tab._run(),
            "arclen": ot_compare.check_arcering_name_length(
                app.table_src("arc_new")),
            "vrklkort": ot_compare.check_arcering_vrkl_kort_single(
                app.table_src("arc_new")),
            "lijndef": app.lijntypedef_tab._run(),
            "verwscale": ot_compare.check_verwijderen_scale(
                app.table_src("lijn_new")),
            "dwg": ot_compare.check_dwg_symbols(
                app.table_src("sym_new"),
                app.loc["dwg_new"].get().strip()),
            "id": {s["key"]: s for s in id_sections},
            "optie": {s["label"].lower(): s for s in opt_sections},
            "nameuri": {key: name_uri(nk, ok, name_col, uri_col, hcol, exc)
                        for (key, nk, ok, name_col, uri_col, hcol, exc)
                        in _NAME_URI_PROFILES},
            "searchcov": by_label(app.searchterm_tab._run()),
            "searchmin": by_label(app.searchtermmin_tab._run()),
            "dup": by_label(app.dupnames_tab._run()),
            "special": by_label(app.specialchars_tab._run()),
        }

    def on_generate(self) -> None:
        self._clearlog()
        # Het rapport wordt direct in de changelog-map (docs/changelog) geplaatst,
        # zodat het meelift met de publicatie; die map staat bij 'Locaties' als
        # 'Map om te doorzoeken (docs/changelog)' (index_root).
        out_dir = self.app.loc["index_root"].get().strip()
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen changelog-map", "Vul bij 'Locaties' een geldige map "
                "'docs/changelog' (Overzicht) in om het rapport op te slaan.")
            return
        self._logmsg("Controles draaien…")
        version = self.app.version_new_var.get().strip()
        data = self._gather()
        html = ot_html.build_all_checks_html(data, version_new=version)
        # Bestandsnaam met versienummer in koppelteken-vorm (5.2 -> 5-2);
        # zonder versie een nette terugval.
        vdash = version.replace(".", "-")
        fname = f"kwaliteitscontroles-{vdash}.html" if vdash else "kwaliteitscontroles.html"
        path = os.path.join(out_dir, fname)
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        self._logmsg(f"Rapport opgeslagen: {path}")
        self.app.save_config()
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(path))


# ---------------------------------------------------------------------------
# Tabblad 'Locaties': alle mappen/bestanden die de tabbladen delen, één keer
# ---------------------------------------------------------------------------
# Velden in het Locaties-tabblad, gegroepeerd. Elke regel:
#   (sleutel in app.loc, label, soort) waarbij soort = "dir" (map),
#   "csv" (bestaand CSV-bestand) of "html" (op te slaan HTML-bestand).
_LOC_GROUPS = [
    ("Objectentabellen", [
        ("obj_new", "Map nieuwe versie:", "dir"),
        ("obj_old", "Map vorige versie:", "dir"),
    ]),
    ("Symbolentabellen", [
        ("sym_new", "Map nieuwe versie:", "dir"),
        ("sym_old", "CSV vorige versie (één bestand):", "csv"),
    ]),
    ("Symbolen .dwg-bestanden", [
        ("dwg_new", "Map nieuwe .dwg's:", "dir"),
        ("dwg_old", "Map oude .dwg's:", "dir"),
    ]),
    ("Lijntypes", [
        ("lijn_new", "Map nieuwe versie:", "dir"),
        ("lijn_old", "CSV vorige versie (één bestand):", "csv"),
    ]),
    ("Arceringen", [
        ("arc_new", "Map nieuwe versie:", "dir"),
        ("arc_old", "CSV vorige versie (één bestand):", "csv"),
    ]),
    ("Overige tabellen (overzichten)", [
        ("tab_new", "Map met de tabellen (CSV):", "dir"),
        ("map_new", "Mappingen nieuwe versie (map):", "dir"),
        ("map_old", "Mappingen vorige versie (map):", "dir"),
    ]),
    ("Overzicht (kaart)", [
        ("index_root", "Map om te doorzoeken (docs/changelog):", "dir"),
        ("base_url", "Basis-URL (online publicatie):", "text"),
        ("index_output", "Uitvoerbestand (HTML):", "html"),
    ]),
    ("Documentenoverzicht", [
        ("docsov_root", "Te scannen docs-map:", "dir"),
        ("docsov_output", "Uitvoerbestand (HTML; .md komt ernaast):", "html"),
    ]),
    ("Uitvoer", [
        ("output_dir", "Uitvoermap voor de changelog-HTML's:", "dir"),
    ]),
    ("Classificatie-pagina", [
        ("class_csv", "Export-CSV (NLCS-<versie>-classificatie.csv):", "csv"),
        ("class_output", "Uitvoermap voor de pagina (docs/changelog):", "dir"),
    ]),
    ("BGT-mapping", [
        ("bgt_new", "BGT-CSV nieuwe versie (NLCS-<versie>-BGT.csv):", "csv"),
        ("bgt_old", "BGT-CSV vorige versie:", "csv"),
        ("bgt_output", "Uitvoermap voor tabel + changelog:", "dir"),
    ]),
    ("GWSW-mapping", [
        ("gwsw_new", "GWSW-CSV nieuwe versie (NLCS-<versie>-GWSW-<std>.csv):", "csv"),
        ("gwsw_old", "GWSW-CSV vorige versie:", "csv"),
        ("gwsw_output", "Uitvoermap voor tabel + changelog:", "dir"),
    ]),
    ("GWSW-URI-check", [
        ("gwswchk_csv", "Te checken tabel (CSV met GWSW-URI's):", "csv"),
        ("gwswchk_ttl", "GWSW-ontologie (TTL, bv. Totaal-model):", "ttl"),
        ("gwswchk_output", "Uitvoermap voor de check (Excel):", "dir"),
    ]),
]


class LocationsTab(ttk.Frame):
    """Eerste tabblad: alle gedeelde mappen/bestanden één keer invullen. De
    waarden staan in app.loc (StringVars) zodat de andere tabbladen ze lezen."""

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555",
            text="Vul de mappen en bestanden hier één keer in; de tabbladen "
                 "hierboven gebruiken ze allemaal. Kies daarna per tabblad de "
                 "hoofdgroepen en klik 'Genereer'.").pack(anchor="w", pady=(0, 8))

        canvas = tk.Canvas(self, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind("<Configure>",
                   lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>",
                    lambda e: canvas.itemconfigure(win, width=e.width))
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        canvas.bind("<Enter>", lambda e: canvas.bind_all(
            "<MouseWheel>", lambda ev: canvas.yview_scroll(
                int(-ev.delta / 120), "units")))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))

        mapping_only = {"Classificatie-pagina", "BGT-mapping", "GWSW-mapping",
                        "GWSW-URI-check"}
        mode = getattr(self.app, "mode", "all")
        for title, fields in _LOC_GROUPS:
            if mode == "mapping" and title not in mapping_only:
                continue
            if mode == "nlcs" and title in mapping_only:
                continue
            frame = ttk.LabelFrame(inner, text=title, padding=8)
            frame.pack(fill="x", pady=(0, 8))
            frame.columnconfigure(1, weight=1)
            for row, (key, label, kind) in enumerate(fields):
                ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w")
                ttk.Entry(frame, textvariable=self.app.loc[key], width=52
                          ).grid(row=row, column=1, sticky="we", padx=4, pady=2)
                if kind != "text":
                    ttk.Button(
                        frame, text="Bladeren...",
                        command=lambda k=key, t=kind: self._browse(k, t)
                    ).grid(row=row, column=2, padx=4)

    def _browse(self, key: str, kind: str) -> None:
        var = self.app.loc[key]
        cur = var.get().strip()
        if kind == "dir":
            path = filedialog.askdirectory(initialdir=cur or os.getcwd())
        elif kind == "csv":
            path = filedialog.askopenfilename(
                initialdir=os.path.dirname(cur) if cur else os.getcwd(),
                filetypes=[("CSV-bestand", "*.csv"), ("Alle bestanden", "*.*")])
        elif kind == "ttl":
            path = filedialog.askopenfilename(
                initialdir=os.path.dirname(cur) if cur else os.getcwd(),
                filetypes=[("Turtle/RDF", "*.ttl"), ("Alle bestanden", "*.*")])
        else:  # html: op te slaan bestand
            path = filedialog.asksaveasfilename(
                initialdir=os.path.dirname(cur) if cur else os.getcwd(),
                initialfile=os.path.basename(cur) or "overzicht.html",
                defaultextension=".html",
                filetypes=[("HTML-bestand", "*.html"), ("Alle bestanden", "*.*")])
        if path:
            var.set(path)


class ClassificatiePaginaTab(ttk.Frame):
    """Genereert de interactieve classificatie-pagina (objectboom + 8 relatie-
    vakken incl. IMBOR) uit de export-CSV van de NLCS-Exporter
    (NLCS-<versie>-classificatie.csv). CSV en uitvoermap staan op 'Locaties'."""

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555", wraplength=780, justify="left",
            text="Bouwt de interactieve classificatie-pagina (objectboom links, "
                 "rechts 8 vakken: GWSW, NLCS, Aspects, Parts, Activiteiten, "
                 "Materiaal, informatie-attributen en IMBOR) uit de export-CSV "
                 "'NLCS-<versie>-classificatie.csv' van de NLCS-Exporter. Kies "
                 "het CSV-bestand en de uitvoermap bij 'Locaties'. De versie "
                 "wordt uit de CSV-bestandsnaam afgeleid.").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(fill="x", pady=8)
        self.gen_btn = ttk.Button(btns, text="Genereer classificatie-pagina",
                                  command=self.on_generate)
        self.gen_btn.pack(side="left")

        logframe = ttk.LabelFrame(self, text="Voortgang", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=12, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def on_generate(self) -> None:
        csv_path = self.app.loc["class_csv"].get().strip()
        out_dir = self.app.loc["class_output"].get().strip()
        if not csv_path or not os.path.isfile(csv_path):
            messagebox.showwarning(
                "Geen CSV", "Kies bij 'Locaties' een geldig export-CSV "
                "(NLCS-<versie>-classificatie.csv).")
            return
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen uitvoermap", "Kies bij 'Locaties' een geldige uitvoermap "
                "voor de classificatie-pagina (bijv. docs/changelog).")
            return
        # versie uit de CSV-bestandsnaam (NLCS-5-0-classificatie.csv -> 5-0),
        # anders de gedeelde 'nieuwe versie'.
        m = re.search(r"NLCS-([0-9][0-9._-]*?)-classificatie",
                      os.path.basename(csv_path))
        vdash = (m.group(1).replace(".", "-").replace("_", "-") if m
                 else self.app.version_new_var.get().strip().replace(".", "-")
                 or "5-0")
        vlabel = vdash.replace("-", ".")
        out_path = os.path.join(out_dir, f"classificatie-{vdash}.html")
        self._logmsg(f"CSV   : {csv_path}")
        self._logmsg(f"Uitvoer: {out_path}")
        try:
            n, roots = gen_classificatie_html.build(
                csv_path, out_path, "Classificatie RI", vlabel)
        except Exception as e:  # noqa: BLE001
            self._logmsg(f"FOUT: {e}")
            messagebox.showerror("Genereren mislukt", str(e))
            return
        self._logmsg(f"Geschreven: {n} objecten, {roots} roots.")
        self.app.save_config()
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(out_path))


class MappingTab(ttk.Frame):
    """Generieke mapping-changelog-tab: maakt uit twee CSV-versies (1) een digiGO-
    tabelpagina van de nieuwe versie (alle kolommen op URI's na, sorteerbaar/
    filterbaar) en (2) een changelog met toegevoegd/vervallen/gewijzigd.

    Per mappingtype instelbaar: de app.loc-sleutels voor nieuw/vorig/uitvoer, de
    match-sleutel (kolomnaam of lijst van kolomnamen voor een samengestelde
    sleutel) en de kolommen die niet als wijziging tellen."""

    def __init__(self, master, app: "App", *, new_key, old_key, out_key, naam,
                 compare_key, ignore_change=None, blank_equiv=None,
                 key_ci=False, empty_markers=None):
        super().__init__(master, padding=10)
        self.app = app
        self.new_key, self.old_key, self.out_key = new_key, old_key, out_key
        self.naam = naam
        self.compare_key = compare_key
        self.ignore_change = ignore_change
        self.blank_equiv = blank_equiv
        self.key_ci = key_ci
        self.empty_markers = empty_markers
        self._build()

    def _build(self) -> None:
        sleutel = (self.compare_key if isinstance(self.compare_key, str)
                   else " + ".join(self.compare_key))
        ttk.Label(
            self, foreground="#555", wraplength=780, justify="left",
            text=f"Maakt uit de {self.naam}-CSV's twee pagina's: een tabelpagina "
                 "van de nieuwe versie (alle kolommen) en een changelog met "
                 "toegevoegde, vervallen en gewijzigde regels t.o.v. de vorige "
                 f"versie (match op sleutel: {sleutel}). Kies de CSV's en de "
                 "uitvoermap bij 'Locaties'.").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(fill="x", pady=8)
        self.gen_btn = ttk.Button(btns, text="Genereer tabel + changelog",
                                  command=self.on_generate)
        self.gen_btn.pack(side="left")
        self.tbl_btn = ttk.Button(btns, text="Alleen tabelpagina",
                                  command=lambda: self.on_generate(only_table=True))
        self.tbl_btn.pack(side="left", padx=(8, 0))

        logframe = ttk.LabelFrame(self, text="Voortgang", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=12, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def on_generate(self, only_table: bool = False) -> None:
        new_csv = self.app.loc[self.new_key].get().strip()
        old_csv = self.app.loc[self.old_key].get().strip()
        out_dir = self.app.loc[self.out_key].get().strip()
        if not new_csv or not os.path.isfile(new_csv):
            messagebox.showwarning(
                "Geen CSV", f"Kies bij 'Locaties' de {self.naam}-CSV van de "
                "nieuwe versie.")
            return
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen uitvoermap", "Kies bij 'Locaties' een geldige uitvoermap.")
            return
        first = None
        try:
            table_out = bgt_changelog.build_table_page(new_csv, out_dir)
            self._logmsg(f"Tabelpagina -> {os.path.basename(table_out)}")
            first = table_out
            if not only_table:
                if not old_csv or not os.path.isfile(old_csv):
                    messagebox.showwarning(
                        "Geen vorige versie", f"Kies bij 'Locaties' ook de "
                        f"{self.naam}-CSV van de vorige versie voor de changelog "
                        "(of gebruik 'Alleen tabelpagina').")
                else:
                    cl_out, st = bgt_changelog.build_changelog_page(
                        new_csv, old_csv, out_dir, key=self.compare_key,
                        ignore_change=self.ignore_change,
                        blank_equiv=self.blank_equiv, key_ci=self.key_ci,
                        empty_markers=self.empty_markers)
                    self._logmsg(
                        f"Changelog: {st['new']} nieuw, {st['changed']} gewijzigd, "
                        f"{st['deleted']} vervallen -> {os.path.basename(cl_out)}")
                    first = cl_out
        except Exception as e:  # noqa: BLE001
            self._logmsg(f"FOUT: {e}")
            messagebox.showerror("Genereren mislukt", str(e))
            return
        self.app.save_config()
        if first and self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(first))


class GWSWCheckTab(ttk.Frame):
    """Controleert of de GWSW-URI's in een tabel-CSV bestaan in een GWSW-
    ontologie (TTL van een release). Werkt voor elke CSV die naar GWSW-URI's
    verwijst (alle cellen met 'data.gwsw.nl' worden automatisch herkend).
    Schrijft een Excel met per unieke URI of hij bestaat (ontbrekende rood)."""

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555", wraplength=780, justify="left",
            text="Checkt of alle GWSW-URI's (data.gwsw.nl) in de gekozen tabel-CSV "
                 "bestaan in de GWSW-ontologie (TTL, bv. het Totaal-model van een "
                 "release). Herkent GWSW-URI's in elke kolom. Kies de CSV, de TTL "
                 "en de uitvoermap bij 'Locaties'. Resultaat: een Excel met per "
                 "unieke URI 'bestaat ja/nee' (ontbrekende rood gemarkeerd).").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(fill="x", pady=8)
        self.gen_btn = ttk.Button(btns, text="Check GWSW-URI's",
                                  command=self.on_check)
        self.gen_btn.pack(side="left")

        logframe = ttk.LabelFrame(self, text="Voortgang", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=12, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def on_check(self) -> None:
        csv_path = self.app.loc["gwswchk_csv"].get().strip()
        ttl_path = self.app.loc["gwswchk_ttl"].get().strip()
        out_dir = self.app.loc["gwswchk_output"].get().strip()
        if not csv_path or not os.path.isfile(csv_path):
            messagebox.showwarning("Geen CSV", "Kies bij 'Locaties' de tabel-CSV.")
            return
        if not ttl_path or not os.path.isfile(ttl_path):
            messagebox.showwarning(
                "Geen TTL", "Kies bij 'Locaties' de GWSW-ontologie (.ttl).")
            return
        if not out_dir or not os.path.isdir(out_dir):
            messagebox.showwarning(
                "Geen uitvoermap", "Kies bij 'Locaties' een geldige uitvoermap.")
            return
        self._logmsg("Ontologie inlezen (even geduld)…")
        self.update_idletasks()
        try:
            result, n_con, n_trip = gwsw_check.check(csv_path, ttl_path)
            weg = [r for r in result if not r["exists"]]
            base = os.path.splitext(os.path.basename(csv_path))[0]
            out = os.path.join(out_dir, f"gwsw-uri-check-{base}.xlsx")
            gwsw_check.write_excel(result, out, base)
        except Exception as e:  # noqa: BLE001
            self._logmsg(f"FOUT: {e}")
            messagebox.showerror("Check mislukt", str(e))
            return
        self._logmsg(f"Ontologie: {n_con} GWSW-concepten ({n_trip} triples).")
        self._logmsg(f"Unieke GWSW-URI's in CSV: {len(result)} | bestaan: "
                     f"{len(result) - len(weg)} | ONTBREKEN: {len(weg)}")
        for r in weg:
            self._logmsg(f"  ONTBREEKT: {r['localname']}  ({r['cols']})")
        self._logmsg(f"Geschreven: {os.path.basename(out)}")
        self.app.save_config()
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(out))


# ---------------------------------------------------------------------------
# Tabblad 'Documentenoverzicht': overzicht van alle gepubliceerde documenten in
# de docs-map (titel uit de HTML of de bestandsnaam), geneste blokken per map.
# ---------------------------------------------------------------------------
class DocsOverzichtTab(ttk.Frame):
    """Scant de docs-map en maakt één overzicht van alle gepubliceerde
    documenten: per map een blok, geneste blokken voor submappen; elk document
    krijgt zijn HTML-titel (of de bestandsnaam). Schrijft een HTML-pagina en een
    Markdown-overzicht. De mappen 'changelog' en 'archive' worden overgeslagen."""

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self._build()

    def _build(self) -> None:
        ttk.Label(
            self, foreground="#555", wraplength=780, justify="left",
            text="Maakt een overzicht van alle documenten in de docs-map: per "
                 "map een blok, met geneste blokken voor submappen. Elk document "
                 "heet naar zijn HTML-<title> (of de bestandsnaam als die "
                 "ontbreekt). De mappen 'changelog' en 'archive' worden "
                 "overgeslagen. Kies de docs-map en het uitvoerbestand bij "
                 "'Locaties'; de links wijzen naar de online publicatie (de "
                 "'Basis-URL (online publicatie)' bij 'Locaties', bijv. "
                 "https://nl-digigo.github.io/NLCS/). Resultaat: een HTML-pagina "
                 "én een Markdown-overzicht (.md naast de HTML).").pack(anchor="w")

        btns = ttk.Frame(self)
        btns.pack(fill="x", pady=8)
        self.gen_btn = ttk.Button(btns, text="Genereer documentenoverzicht",
                                  command=self.on_generate)
        self.gen_btn.pack(side="left")

        logframe = ttk.LabelFrame(self, text="Voortgang", padding=8)
        logframe.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(logframe, height=14, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        scroll = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _logmsg(self, msg: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def on_generate(self) -> None:
        root = self.app.loc["docsov_root"].get().strip()
        out = self.app.loc["docsov_output"].get().strip()
        if not root or not os.path.isdir(root):
            messagebox.showwarning(
                "Geen docs-map", "Kies bij 'Locaties' de te scannen docs-map.")
            return
        if not out:
            messagebox.showwarning(
                "Geen uitvoerbestand", "Kies bij 'Locaties' het uitvoerbestand "
                "(HTML) voor het documentenoverzicht.")
            return
        if os.path.isdir(out) or out.endswith(("/", "\\")):
            out = os.path.join(out, "documentenoverzicht.html")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        base_url = self.app.loc["base_url"].get().strip()
        self._logmsg(f"Scannen: {root}")
        if base_url:
            self._logmsg(f"Links -> online publicatie: {base_url}")
        else:
            self._logmsg("Geen basis-URL ingevuld; links worden lokaal/relatief.")
        self.update_idletasks()
        try:
            res = docs_overview.generate(root, out, base_url=base_url)
        except Exception as e:  # noqa: BLE001
            self._logmsg(f"FOUT: {e}")
            messagebox.showerror("Genereren mislukt", str(e))
            return
        self._logmsg(f"{res['count']} document(en) in {res['versions']} "
                     f"versie(s) gevonden (plus eventueel Handleidingen).")
        self._logmsg(f"HTML     -> {res['html']}")
        self._logmsg(f"Markdown -> {res['md']}")
        self.app.save_config()
        if self.app.open_after_var.get():
            webbrowser.open(os.path.abspath(res["html"]))


# ---------------------------------------------------------------------------
# Hoofdvenster
# ---------------------------------------------------------------------------
class App(ttk.Frame):
    # mode: "nlcs"    = objecten/symbolen/lijntypes/arceringen + Controles + Overzicht;
    #       "mapping" = classificatie-pagina + BGT-mapping (tabel + changelog);
    #       "all"     = alles (standaard, dev).
    def __init__(self, master: tk.Tk, mode: str = "all"):
        super().__init__(master, padding=10)
        self.master = master
        self.mode = mode
        self.pack(fill="both", expand=True)

        self.cfg = ot_config.load(mode)
        show_nlcs = mode in ("nlcs", "all")
        show_mapping = mode in ("mapping", "all")

        # Gedeeld: versienamen + 'openen na genereren' (versies alleen relevant
        # voor de NLCS-vergelijkingen; in de RI-app tonen we alleen 'openen na').
        shared = ttk.LabelFrame(self, text="Versies (voor alle vergelijkingen)",
                                padding=8)
        shared.pack(fill="x")
        self.version_new_var = tk.StringVar(value=self.cfg["version_new"])
        self.version_old_var = tk.StringVar(value=self.cfg["version_old"])
        if show_nlcs:
            ttk.Label(shared, text="Naam nieuwe versie:").pack(side="left")
            ttk.Entry(shared, textvariable=self.version_new_var, width=12
                      ).pack(side="left", padx=(4, 18))
            ttk.Label(shared, text="Naam vorige versie:").pack(side="left")
            ttk.Entry(shared, textvariable=self.version_old_var, width=12
                      ).pack(side="left", padx=4)
        self.open_after_var = tk.BooleanVar(value=bool(self.cfg["open_after"]))
        ttk.Checkbutton(shared, text="eerste HTML openen na genereren",
                        variable=self.open_after_var).pack(side="left", padx=(24, 0))

        # Gedeelde locaties (alle mappen/bestanden): één StringVar per sleutel,
        # gevuld uit config. De tabbladen lezen deze via app.loc.
        loc_cfg = self.cfg["locations"]
        self.loc: dict[str, tk.StringVar] = {
            key: tk.StringVar(value=loc_cfg.get(key, ""))
            for key in ot_config._locations()
        }

        # Tabbladen
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, pady=(8, 0))

        # Eerste tabblad: de gedeelde locaties (toont alleen de relevante groepen).
        self.locations_tab = LocationsTab(nb, self)
        nb.add(self.locations_tab, text="Locaties")

        self.tabs: dict[str, TableTab] = {}
        if show_nlcs:
            # Tabblad 'Controles': alle kwaliteitscontroles in één rapport.
            self.controles_tab = ControlesTab(nb, self)
            nb.add(self.controles_tab, text="Controles")

            # Per tabelsoort een vergelijk-tabblad; lezen de mappen uit app.loc.
            for prof in PROFILES:
                tab = TableTab(nb, self, prof)
                nb.add(tab, text=prof["label"])
                tab.load_cfg(self.cfg["codes"].get(prof["key"], []))
                self.tabs[prof["key"]] = tab

            # Publicatie-overzicht ('kaart') met knoppen naar de HTML's.
            self.index_tab = IndexTab(nb, self)
            nb.add(self.index_tab, text="Overzicht")

            # Documentenoverzicht: alle gepubliceerde docs, blok per versie.
            self.docsov_tab = DocsOverzichtTab(nb, self)
            nb.add(self.docsov_tab, text="Documentenoverzicht")

            # Losse controle-tabbladen: niet getoond, maar ControlesTab hergebruikt
            # hun _run()-logica voor het gecombineerde rapport.
            self.id_tab = IdTab(nb, self)
            self.optiefase_tab = OptieFaseCheckTab(nb, self)
            self.objecttree_tab = ObjectTreeTab(nb, self)
            self.lijnusage_tab = LijntypeUsageTab(nb, self)
            self.searchterm_tab = SearchtermTab(nb, self)
            self.searchtermmin_tab = SearchtermMinTab(nb, self)
            self.fasevis_tab = FaseVisualisatieTab(nb, self)
            self.dupnames_tab = DuplicateNamesTab(nb, self)
            self.elemlink_tab = ElementLinkTab(nb, self)
            self.specialchars_tab = SpecialCharsTab(nb, self)
            self.arceringverklaring_tab = ArceringVerklaringTab(nb, self)
            self.lijntypedef_tab = LijntypeDefTab(nb, self)

        if show_mapping:
            # Mapping-HTML: classificatie-pagina + mapping-changelogs.
            self.classificatie_tab = ClassificatiePaginaTab(nb, self)
            nb.add(self.classificatie_tab, text="Classificatie-pagina")
            # BGT: sleutel = unieke 'uri'; 'id' (volgnummer) telt niet als wijziging.
            self.bgt_tab = MappingTab(
                nb, self, new_key="bgt_new", old_key="bgt_old",
                out_key="bgt_output", naam="BGT-mapping",
                compare_key="uri",
                ignore_change=["Versie", "Status", "Opmerkingen"])
            nb.add(self.bgt_tab, text="BGT-mapping")
            # GWSW: samengestelde sleutel StelselType+Type; 'id' (volgnummer) telt
            # niet als wijziging; een ontbrekende NLCS ObjectID/SymbolID (leeg aan
            # één kant) telt óók niet als wijziging.
            self.gwsw_tab = MappingTab(
                nb, self, new_key="gwsw_new", old_key="gwsw_old",
                out_key="gwsw_output", naam="GWSW-mapping",
                compare_key=["GwswStelselTypeName", "GwswTypeName",
                             "nameNLCSLaagnaam"],
                ignore_change=["Versie", "Status", "Opmerkingen", "id"],
                key_ci=True, empty_markers=["-"],
                blank_equiv=["NLCS ObjectID", "NLCS SymbolID",
                             "NLCSLaagnaamID", "NLCSSymboolID"])
            nb.add(self.gwsw_tab, text="GWSW-mapping")
            # GWSW-URI-check: bestaan de GWSW-URI's in een ontologie (TTL)?
            self.gwswchk_tab = GWSWCheckTab(nb, self)
            nb.add(self.gwswchk_tab, text="GWSW-URI-check")

        master.protocol("WM_DELETE_WINDOW", self._on_close)

    def _collect_config(self) -> dict:
        return {
            "version_new": self.version_new_var.get().strip(),
            "version_old": self.version_old_var.get().strip(),
            "open_after": self.open_after_var.get(),
            "locations": {key: var.get().strip()
                          for key, var in self.loc.items()},
            "codes": {key: tab.collect_cfg()["codes"]
                      for key, tab in self.tabs.items()},
        }

    # Onderwerp per locatie-sleutel: nodig om bij een platte 'totaal'-map het
    # juiste tabelbestand te kiezen (zie table_src).
    _SUBJECT_BY_KEY = {
        "obj_new": "objecten", "obj_old": "objecten",
        "sym_new": "symbolen", "sym_old": "symbolen",
        "lijn_new": "lijntypes", "lijn_old": "lijntypes",
        "arc_new": "arceringen", "arc_old": "arceringen",
    }

    def table_src(self, key: str) -> str:
        """Geef de effectieve bron voor een tabel-locatie. Wijst de locatie naar
        een PLATTE map met álle gecombineerde tabellen (herkenbaar aan
        disciplines-*.csv / statussen-*.csv), dan het losse <onderwerp>-bestand
        kiezen (bijv. lijntypes-5-2.csv) i.p.v. de hele map te globben — anders
        zouden de controles disciplines/statussen/bibliotheken als lijntype/
        arcering/symbool lezen. Een per-hoofdgroep-map of los CSV-bestand blijft
        ongewijzigd."""
        val = self.loc[key].get().strip()
        subj = self._SUBJECT_BY_KEY.get(key)
        if subj and os.path.isdir(val):
            flat = (glob.glob(os.path.join(val, "disciplines-*.csv"))
                    or glob.glob(os.path.join(val, "statussen-*.csv")))
            if flat:
                cands = sorted(glob.glob(os.path.join(val, f"{subj}-*.csv")))
                if cands:
                    vdash = self.version_new_var.get().strip().replace(".", "-")
                    pref = os.path.join(val, f"{subj}-{vdash}.csv")
                    return pref if (vdash and os.path.isfile(pref)) else cands[0]
        return val

    def save_config(self) -> None:
        ot_config.save(self._collect_config(), self.mode)

    def _on_close(self) -> None:
        self.save_config()
        self.master.destroy()


def run(mode: str = "all", title: str = "NLCS Tabellen changelog",
        icon: str = "") -> None:
    root = tk.Tk()
    root.title(title)
    root.geometry("860x760")
    root.minsize(720, 660)
    if icon:
        try:
            here = os.path.dirname(os.path.abspath(__file__))
            ico = os.path.join(here, icon)
            if os.path.isfile(ico):
                root.iconbitmap(ico)
        except Exception:
            pass
    App(root, mode=mode)
    root.mainloop()


if __name__ == "__main__":
    run()
