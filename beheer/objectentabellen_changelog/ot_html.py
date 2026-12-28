"""
ot_html.py - HTML-generatoren voor de objectentabellen-changelog tool.

Twee pagina's in digiGO-huisstijl uit het vergelijkingsresultaat van
ot_compare.compare():

1. build_full_html   - de volledige nieuwe tabel, alfabetisch op de eerste
                       kolom, sorteerbaar EN filterbaar op ALLE kolommen
                       (DataTables, met horizontale scroll voor de 60 kolommen).

2. build_changelog_html - dezelfde rijen, alfabetisch op de eerste kolom, maar
                       als changelog: een gewijzigde cel toont de oude en de
                       nieuwe waarde in BLAUW, geheel nieuwe rijen in GROEN, en
                       vervallen rijen onderaan in ROOD. Met versienaam-labels
                       en een legenda. Statisch (geen DataTables).

DataTables/jQuery via CDN (internet nodig voor de volledige tabel).
"""

import html as _html
import json as _json
import os as _os
import re as _re

from ot_assets import LOGO_DATA_URI, BANNER_DATA_URI


# Objectentabellen: verberg in beide HTML's het blok 'status' t/m 'streepje3'
# (inclusief). De vergelijking zelf gebruikt nog wel alle kolommen; alleen de
# weergave laat dit blok weg.
HIDE_FROM = "status"
HIDE_TO = "streepje3"


def hide_range_indices(headers: list[str], hide_from: str, hide_to: str) -> list[int]:
    """Alle kolomindices behalve het aaneengesloten blok hide_from..hide_to.

    Valt terug op 'alles tonen' als een van de grenskolommen ontbreekt."""
    try:
        i_from = headers.index(hide_from)
        i_to = headers.index(hide_to)
    except ValueError:
        return list(range(len(headers)))
    lo, hi = min(i_from, i_to), max(i_from, i_to)
    return [i for i in range(len(headers)) if not (lo <= i <= hi)]


def show_names_indices(headers: list[str], names) -> list[int]:
    """De kolomindices van alleen de opgegeven kolomnamen, in CSV-volgorde.

    Namen die niet bestaan worden genegeerd."""
    wanted = set(names)
    return [i for i, h in enumerate(headers) if h in wanted]


def show_names_ordered(headers: list[str], names) -> list[int]:
    """De kolomindices van de opgegeven kolomnamen, in de VOLGORDE van `names`
    (dus niet de CSV-volgorde). Namen die niet bestaan worden overgeslagen.

    Zo kun je de weergave-volgorde sturen, bijv. de symboolnaam vooraan en de
    URI-kolom achteraan."""
    idx = {h: i for i, h in enumerate(headers)}
    return [idx[n] for n in names if n in idx]


def _visible_indices(headers: list[str]) -> list[int]:
    """Standaard (objectentabellen): het blok HIDE_FROM..HIDE_TO weg."""
    return hide_range_indices(headers, HIDE_FROM, HIDE_TO)


# ---------------------------------------------------------------------------
# Gedeelde huisstijl
# ---------------------------------------------------------------------------
_STYLE = """
    :root {
        --dg-yellow: #FFE103;
        --dg-black:  #000000;
        --dg-ink:    #1D1D1B;
        --dg-blue:   #009DDB;
        --dg-red:    #FF404B;
        --dg-green:  #3FA534;
        --dg-grey:   #DCDCDC;
        --dg-grey2:  #818181;
    }
    * { box-sizing: border-box; }
    body { font-family: Calibri, "Segoe UI", Candara, Optima, sans-serif;
           margin: 0; background-color: #f4f5f6; color: var(--dg-ink); }

    .site-header { background: var(--dg-black); border-bottom: 6px solid var(--dg-yellow);
                   display: flex; align-items: center; gap: 22px; padding: 16px 28px; }
    .site-header img.logo { height: 46px; width: auto; display: block; }
    .site-header .divider { width: 1px; align-self: stretch; background: #444; }
    .site-header h1 { color: #fff; font-size: 1.35rem; font-weight: 600;
                      margin: 0; letter-spacing: .2px; }

    img.banner { display: block; width: 100%; height: 132px;
                 object-fit: cover; object-position: center bottom; }

    .wrap { max-width: 100%; margin: 0 auto; padding: 22px 28px 40px; }
    .info { color: var(--dg-grey2); margin: 4px 0 18px; font-size: .95rem; }

    table.otab { background-color: #fff; border-collapse: collapse; font-size: .85rem; }
    table.otab thead th { background-color: var(--dg-black); color: #fff;
                    border-bottom: 3px solid var(--dg-yellow); font-weight: 600;
                    white-space: nowrap; padding: 6px 8px; }
    table.otab tbody td { vertical-align: top; white-space: nowrap;
                    padding: 4px 8px; border-bottom: 1px solid var(--dg-grey); }

    .site-footer { border-top: 4px solid var(--dg-yellow); background: var(--dg-black);
                   color: #cfcfcf; padding: 14px 28px; font-size: .85rem; }
    .site-footer strong { color: var(--dg-yellow); }
"""

_HEADER = """<header class="site-header">
  <img class="logo" src="__LOGO__" alt="digiGO">
  <div class="divider"></div>
  <h1>__TITLE__</h1>
</header>
<img class="banner" src="__BANNER__" alt="">
"""

_FOOTER = """<footer class="site-footer">
  <strong>digiGO</strong> &middot; digitaal samenwerken in de Gebouwde Omgeving
</footer>
</body>
</html>
"""


def _esc(text) -> str:
    return _html.escape("" if text is None else str(text), quote=True)


# ---------------------------------------------------------------------------
# Overzichtstabel zonder changelog: statische volledige tabel (digiGO-stijl) voor
# de 'overige tabellen' (bibliotheken, bewerkingen, disciplines, hoofdgroepen,
# lijnkleuren, lijnweights, statussen). Alle kolommen, alle rijen.
# ---------------------------------------------------------------------------
_OVERVIEW_STYLE = """
    .tablescroll { overflow: auto; max-height: 80vh; }
    table.otab thead th { position: sticky; top: 0; z-index: 3; }
    table.otab tbody td { white-space: normal; }
    table.otab tbody tr:hover td { background-color: #FFF8CC; }
"""


def build_table_overview_html(headers, rows, title: str,
                              version: str = "") -> str:
    """Statische volledige-tabel-pagina (digiGO-stijl) voor een overzichtstabel
    zonder changelog. `headers` = kolomnamen, `rows` = lijst rij-lijsten (zoals
    ot_compare.read_table teruggeeft). Toont alle kolommen en alle rijen."""
    head = _shell_head(title, extra_style=_OVERVIEW_STYLE, cdn=False)
    thead = "".join(f"<th>{_esc(h)}</th>" for h in headers)
    body = []
    for r in rows:
        tds = "".join(f"<td>{_esc(r[i] if i < len(r) else '')}</td>"
                      for i in range(len(headers)))
        body.append(f"<tr>{tds}</tr>")
    info = f"{len(rows)} rij(en)" + (f" &middot; versie {_esc(version)}"
                                     if version else "")
    return (
        head
        + '<div class="wrap">\n'
        + f'<p class="info">{info}</p>\n'
        + '<div class="tablescroll"><table class="otab"><thead><tr>'
        + thead + "</tr></thead><tbody>\n"
        + "\n".join(body)
        + "\n</tbody></table></div>\n</div>\n"
        + _FOOTER
    )


def build_mapping_html(headers, rows, title: str, version: str = "") -> str:
    """Sorteerbare/filterbare mappingstabel-pagina (digiGO-stijl, DataTables).

    `headers`/`rows` zoals ot_compare.read_mapping teruggeeft. Alle kolommen en
    rijen worden getoond; kolommen met veel unieke waarden krijgen een vrij
    zoekveld, kolommen met weinig unieke waarden een keuzelijst. Hergebruikt de
    DataTables-machinerie van build_full_html via een result-structuur."""
    from ot_compare import non_uri_column_indices
    result = {
        "headers": list(headers),
        "rows": [{"cells": [{"value": (r[i] if i < len(r) else "")}
                            for i in range(len(headers))]} for r in rows],
    }
    # URI-kolommen (naam bevat 'uri' of http-waarden) niet tonen.
    vis = non_uri_column_indices(headers, rows)
    # Hoog-kardinale kolommen (>30 unieke waarden) -> vrij zoekveld i.p.v. een
    # onhandige lange keuzelijst.
    text_cols = []
    for i in vis:
        uniq = {(r[i] if i < len(r) else "").strip() for r in rows}
        uniq.discard("")
        if len(uniq) > 30:
            text_cols.append(headers[i])
    return build_full_html(
        result, title, version_new=version,
        visible_indices=vis,
        text_columns=text_cols, paginate=False)


def _shell_head(title: str, extra_style: str = "", cdn: bool = False) -> str:
    cdn_tags = ""
    if cdn:
        cdn_tags = (
            '<link rel="stylesheet" '
            'href="https://cdn.datatables.net/1.13.8/css/jquery.dataTables.min.css">\n'
            '<script src="https://code.jquery.com/jquery-3.7.1.min.js"></script>\n'
            '<script src="https://cdn.datatables.net/1.13.8/js/'
            'jquery.dataTables.min.js"></script>\n')
    header = _HEADER.replace("__LOGO__", LOGO_DATA_URI) \
                    .replace("__BANNER__", BANNER_DATA_URI) \
                    .replace("__TITLE__", _esc(title))
    return (
        "<!DOCTYPE html>\n<html lang=\"nl\">\n<head>\n"
        "<meta charset=\"UTF-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\">\n"
        f"<title>{_esc(title)}</title>\n"
        f"{cdn_tags}"
        f"<style>{_STYLE}{extra_style}</style>\n"
        "</head>\n<body>\n"
        f"{header}"
    )


# ---------------------------------------------------------------------------
# 1. Volledige tabel (sorteer + filter op alle kolommen)
# ---------------------------------------------------------------------------
_FULL_STYLE = """
    /* Bevroren kop + scroll: DataTables levert via scrollX/scrollY een eigen
       scrollvenster, zodat de kop (incl. filterrij) blijft staan tijdens
       verticaal scrollen en de kolommen uitgelijnd blijven. */
    div.dataTables_scrollBody { border-bottom: 1px solid var(--dg-grey); }
    table.dataTable thead th { background-color: var(--dg-black); color: #fff;
                    border-bottom: 3px solid var(--dg-yellow); }
    table.dataTable tbody tr:hover td { background-color: #FFF8CC; }
    thead tr.filters th { padding: 3px 4px; background-color: #ececec;
                    border-bottom: 1px solid var(--dg-grey); }
    thead tr.filters input,
    thead tr.filters select { width: 100%; box-sizing: border-box; padding: 2px;
                    font-size: 0.8em; font-weight: normal; }
    thead tr.filters select { cursor: pointer; }
    /* Extra kolommen (zoekfilter / svg / .dwg) */
    td.svgcell { text-align: center; }
    td.svgcell img { max-height: 46px; max-width: 90px; vertical-align: middle; }
    span.dwg-ja { color: var(--dg-green); font-weight: bold; }
    span.dwg-nee { color: var(--dg-red); font-weight: bold; }
    span.zf-term { font-family: Consolas, "Courier New", monospace; }
    span.zf-geen { color: var(--dg-grey2); font-style: italic; }
    .dataTables_wrapper .dataTables_paginate .paginate_button.current,
    .dataTables_wrapper .dataTables_paginate .paginate_button.current:hover {
        background: var(--dg-yellow) !important; border-color: var(--dg-yellow) !important;
        color: #000 !important; }
"""

def _full_script(no_sort_indices=None, order=None, paginate: bool = True) -> str:
    """Het DataTables-init-script. `no_sort_indices` = kolommen die niet
    sorteerbaar mogen zijn (bijv. de svg-afbeeldingskolom). `order` = de
    standaardsortering ([[kolomindex, 'asc'|'desc'], ...]); None -> [[0,'asc']].
    `paginate=False` toont alle rijen op één pagina (geen 25-rij-limiet), binnen
    het scrollY-venster met bevroren kop."""
    coldefs = ""
    if no_sort_indices:
        coldefs = ("\n        columnDefs: [{ orderable: false, targets: "
                   + _json.dumps(list(no_sort_indices)) + " }],")
    order_js = _json.dumps(order if order else [[0, "asc"]])
    if paginate:
        paging_js = """
        pageLength: 25,
        lengthMenu: [[10, 25, 50, 100, -1], [10, 25, 50, 100, "Alle"]],"""
    else:
        # Alle rijen op één pagina; paginering + lengtekeuze verbergen.
        paging_js = """
        paging: false,"""
    return """
<script>
$(document).ready(function () {
    var table = $('#otab').DataTable({""" + paging_js + """
        scrollX: true,
        scrollY: '65vh',
        scrollCollapse: true,""" + coldefs + """
        order: """ + order_js + """,
        orderCellsTop: true
    });
    // Kolombreedtes opnieuw uitlijnen na laden en bij venstergrootte-wijziging
    // (scrollX kan bij het initieel tekenen minimaal afwijken).
    table.columns.adjust();
    $(window).on('resize', function () { table.columns.adjust(); });
    // Filters via event-delegatie op de wrapper: blijft werken ongeacht hoe
    // DataTables de kop opnieuw opbouwt. De kolomindex volgt uit de positie
    // van de <th> in de filterrij.
    var $wrap = $('#otab_wrapper');
    // niet sorteren als je in een filtervak klikt
    $wrap.on('click', 'tr.filters th', function (e) { e.stopPropagation(); });
    // vrije-tekstkolommen: zoek terwijl je typt
    $wrap.on('keyup change search', 'tr.filters input', function () {
        var i = $(this).closest('th').index();
        if (table.column(i).search() !== this.value) {
            table.column(i).search(this.value).draw();
        }
    });
    // keuzelijst-kolommen: exact filteren op de gekozen waarde
    $wrap.on('change', 'tr.filters select', function () {
        var i = $(this).closest('th').index();
        var v = this.value;
        var term = v ? '^' + $.fn.dataTable.util.escapeRegex(v) + '$' : '';
        table.column(i).search(term, true, false).draw();
    });
});
</script>
"""


def _default_is_text(header: str) -> bool:
    """Standaard: vrij zoekveld voor omschrijving, laagnaam en alle URI-kolommen;
    de overige kolommen krijgen een keuzelijst."""
    return header in ("omschrijving", "laagnaam") or "uri" in header.lower()


def _filter_cell(index: int, header: str, is_text: bool, rows: list) -> str:
    """De inhoud van één filter-cel: een zoekveld (vrije tekst) of een keuzelijst
    met de voorkomende waarden in die kolom."""
    if is_text:
        return f'<th><input type="text" placeholder="Zoek {_esc(header)}" /></th>'
    # keuzelijst: unieke, niet-lege waarden uit deze kolom, alfabetisch
    seen: list[str] = []
    seen_set: set[str] = set()
    for row in rows:
        v = row["cells"][index]["value"]
        if v and v not in seen_set:
            seen_set.add(v)
            seen.append(v)
    seen.sort(key=str.casefold)
    options = '<option value="">Alle</option>' + "".join(
        f'<option value="{_esc(v)}">{_esc(v)}</option>' for v in seen)
    return f"<th><select>{options}</select></th>"


def _extra_filter_cell(col: dict) -> str:
    """Filter-cel voor een extra kolom (dwg-aanwezigheid / svg)."""
    kind = col.get("filter", "none")
    if kind == "text":
        return f'<th><input type="text" placeholder="Zoek {_esc(col["header"])}" /></th>'
    if kind == "select":
        vals = col.get("filter_values") or []
        seen: list[str] = []
        seen_set: set[str] = set()
        for v in vals:
            if v and v not in seen_set:
                seen_set.add(v)
                seen.append(v)
        seen.sort(key=str.casefold)
        options = '<option value="">Alle</option>' + "".join(
            f'<option value="{_esc(v)}">{_esc(v)}</option>' for v in seen)
        return f"<th><select>{options}</select></th>"
    return "<th></th>"


def build_full_html(result: dict, title: str, version_new: str = "",
                    visible_indices=None, text_columns=None,
                    extra_columns=None, front_columns=None, order=None,
                    paginate: bool = True, header_labels=None) -> str:
    """Volledige nieuwe tabel als sorteerbare/filterbare DataTables-pagina.

    text_columns  : kolomnamen die een vrij zoekveld krijgen; alle andere
                    zichtbare kolommen krijgen een keuzelijst. None -> standaard
                    (_default_is_text: omschrijving, laagnaam en URI-kolommen).
    extra_columns : optionele extra kolommen ACHTERAAN (bijv. symbolen: '.dwg
                    aanwezig' + 'svg'). Elk een dict met:
                      header        : koptekst
                      cells         : lijst rauwe-HTML-cellen (op volgorde van
                                      result['rows'])
                      filter        : 'none' | 'select' | 'text'
                      filter_values : lijst platte waarden per rij (voor 'select')
                      orderable     : bool (svg-kolom = False)
                      td_class      : optionele class op de <td>
    front_columns : idem, maar VOORAAN (bijv. symbolen: 'zoekfilter' + 'svg').
                    De eerste front-kolom moet sorteerbaar zijn (order [[0]]).
    order         : DataTables-standaardsortering ([[kolomindex, richting], ...]);
                    None -> [[0, 'asc']]. Symbolen groeperen zo op de zoekfilter-
                    kolom (0) met de symboolnaam-kolom als secundaire sortering.
    header_labels : optionele {kolomnaam: weergavenaam} om ALLEEN de getoonde
                    koptekst (en het zoekveld-label) te hernoemen; de kolomnaam
                    zelf (matching/filtering) blijft ongewijzigd. Bijv. sym/lijn/
                    arc tonen 'fase' als 'status'."""
    headers = result["headers"]
    rows = result["rows"]
    front = front_columns or []
    extra = extra_columns or []
    hlabels = header_labels or {}
    vis = _visible_indices(headers) if visible_indices is None else visible_indices

    def _hlabel(name: str) -> str:
        return hlabels.get(name, name)

    if text_columns is None:
        text_set = {headers[i] for i in vis if _default_is_text(headers[i])}
    else:
        text_set = set(text_columns)

    # Volgorde overal gelijk: front -> zichtbaar -> extra (de filter-JS koppelt op
    # de DOM-index van de <th>).
    head_cells = "".join(f"<th>{_esc(col['header'])}</th>" for col in front)
    head_cells += "".join(f"<th>{_esc(_hlabel(headers[i]))}</th>" for i in vis)
    head_cells += "".join(f"<th>{_esc(col['header'])}</th>" for col in extra)
    filter_cells = "".join(_extra_filter_cell(col) for col in front)
    filter_cells += "".join(
        _filter_cell(i, _hlabel(headers[i]), headers[i] in text_set, rows)
        for i in vis)
    filter_cells += "".join(_extra_filter_cell(col) for col in extra)

    def _cell_td(col, ri):
        cls = col.get("td_class")
        cell = col["cells"][ri] if ri < len(col["cells"]) else ""
        return f'<td class="{cls}">{cell}</td>' if cls else f"<td>{cell}</td>"

    body = []
    for ri, row in enumerate(rows):
        tds = "".join(_cell_td(col, ri) for col in front)
        tds += "".join(f"<td>{_esc(row['cells'][i]['value'])}</td>" for i in vis)
        tds += "".join(_cell_td(col, ri) for col in extra)
        body.append(f"<tr>{tds}</tr>")

    # svg-achtige kolommen niet sorteerbaar maken (front vooraan, extra achteraan)
    no_sort = [j for j, col in enumerate(front) if not col.get("orderable", True)]
    no_sort += [len(front) + len(vis) + j for j, col in enumerate(extra)
                if not col.get("orderable", True)]

    n_text = sum(1 for i in vis if headers[i] in text_set)
    info = (f"{len(rows)} rijen &middot; {len(vis)} van {len(headers)} kolommen"
            + (f" + {len(front) + len(extra)} extra" if (front or extra) else "")
            + (f" &middot; versie {_esc(version_new)}" if version_new else "")
            + f" &middot; {n_text} kolommen met vrij zoekveld, de rest met keuzelijst")

    return (
        _shell_head(title, extra_style=_FULL_STYLE, cdn=True)
        + f'<div class="wrap">\n<p class="info">{info}</p>\n'
        + '<table id="otab" class="otab display" style="width:100%">\n<thead>\n'
        + f"<tr>{head_cells}</tr>\n"
        + f'<tr class="filters">{filter_cells}</tr>\n'
        + "</thead>\n<tbody>\n"
        + "\n".join(body)
        + "\n</tbody>\n</table>\n"
        + _full_script(no_sort, order, paginate=paginate)
        + "</div>\n"
        + _FOOTER
    )


# ---------------------------------------------------------------------------
# 2. Changelog (statisch, gekleurd)
# ---------------------------------------------------------------------------
_CHANGELOG_STYLE = """
    /* Excel-achtig: kop bevriezen, de rest van de tabel scrollt in het venster
       (zowel horizontaal als verticaal). */
    .tablescroll { overflow: auto; max-height: 78vh; }
    table.otab thead th { position: sticky; top: 0; z-index: 3; }
    table.otab { width: auto; }
    table.otab tbody tr.new-row td { background-color: #e5f5e0; }   /* groen: nieuw */
    table.otab tbody tr.deleted td { background-color: #ffe0e2; }   /* rood: vervallen */
    td.changed { background-color: #e0f3fb; }                       /* blauw: gewijzigd */
    td.changed .old-val { color: var(--dg-grey2); text-decoration: line-through;
                          display: block; font-size: .92em; }
    td.changed .new-val { color: var(--dg-blue); font-weight: 600; display: block; }
    td.changed .lbl { font-weight: 700; font-size: .78em; letter-spacing: .3px; }

    tr.section-header th { background-color: var(--dg-grey); color: var(--dg-ink);
                    text-align: left; padding: 10px 8px; font-size: 1rem;
                    border-top: 3px solid var(--dg-red); }

    .legend { display: flex; flex-wrap: wrap; gap: 18px; margin: 6px 0 20px;
              font-size: .9rem; }
    .legend span { display: inline-flex; align-items: center; gap: 7px; }
    .swatch { width: 16px; height: 16px; border-radius: 3px; display: inline-block;
              border: 1px solid var(--dg-grey2); }
    .sw-new { background-color: #e5f5e0; }
    .sw-changed { background-color: #e0f3fb; }
    .sw-deleted { background-color: #ffe0e2; }

    /* Badge bij een vervallen object met een naamgenoot in de nieuwe release */
    span.naamgenoot { display: inline-block; background-color: var(--dg-green);
                    color: #fff; font-size: .72rem; font-weight: 700;
                    padding: 1px 7px; border-radius: 10px; white-space: nowrap;
                    vertical-align: middle; }

    /* Extra symbolen-kolommen (alleen in de changelog) */
    td.svgcell { text-align: center; }
    td.svgcell img { max-height: 46px; max-width: 90px; vertical-align: middle; }
    span.dwg-ja { color: var(--dg-green); font-weight: bold; }
    span.dwg-nee { color: var(--dg-red); font-weight: bold; }
    span.hash-gelijk { color: var(--dg-green); font-weight: bold; }
    span.hash-wijz { color: var(--dg-blue); font-weight: bold; }
    span.hash-neutraal { color: var(--dg-grey2); }
    span.zf-term { font-family: Consolas, "Courier New", monospace; }
    span.zf-geen { color: var(--dg-grey2); font-style: italic; }

    /* Wees-.dwg's: bestanden zonder regel in deze symbolentabel */
    tr.section-header.wees th { border-top-color: var(--dg-grey2); }
    table.otab tbody tr.orphan td { background-color: #f0f0f0; }
    table.otab tbody tr.orphan td.weespad { color: var(--dg-grey2);
                    white-space: normal; }
    .sw-wees { background-color: #f0f0f0; }

    /* Melding bovenaan als er geen wijzigingen zijn */
    p.geen-wijzigingen { margin: 0 0 14px; padding: 12px 16px;
                    background-color: #eef7ee; border-left: 6px solid var(--dg-green);
                    font-size: 1.05em; font-weight: 600; color: #1f6b23; }

    /* Sorteerbare changelog (DataTables): kop zwart/geel, hover, svg-cel */
    table.dataTable thead th { background-color: var(--dg-black); color: #fff;
                    border-bottom: 3px solid var(--dg-yellow); white-space: nowrap; }
    table.dataTable tbody tr:hover td { background-color: #FFF8CC; }
    .dataTables_wrapper .dataTables_paginate .paginate_button.current,
    .dataTables_wrapper .dataTables_paginate .paginate_button.current:hover {
        background: var(--dg-yellow) !important; border-color: var(--dg-yellow) !important;
        color: #000 !important; }
    h2.wees-kop { font-size: 1rem; margin: 20px 0 6px;
                    border-top: 3px solid var(--dg-grey2); padding-top: 10px; }
    table.weestab { width: auto; }
"""


# Kolommen waarvan een waarde uit meerdere puntkomma-gescheiden termen kan bestaan
# (objecten: sobject/aobject verwijzen soms naar tien+ symbolen/arceringen). In de
# changelog tonen we zo'n lange lijst niet letterlijk, maar de tekst 'multiple links'.
_MULTI_LINK_COLS = {"sobject", "aobject"}


def _cl_val(headers: list[str], i: int, value: str) -> str:
    """Celtekst voor de changelog: voor sobject/aobject een lange puntkomma-lijst
    tonen als 'multiple links', anders de (ge-escapete) waarde zelf."""
    if headers and headers[i] in _MULTI_LINK_COLS:
        parts = [p for p in (value or "").split(";") if p.strip()]
        if len(parts) > 1:
            return "multiple links"
    return _esc(value)


def _changelog_row(row: dict, version_new: str, version_old: str,
                   vis: list[int], extra=None, ri: int = 0,
                   headers: list[str] = None) -> str:
    tds = []
    for i in vis:
        cell = row["cells"][i]
        if cell["changed"]:
            old_lbl = f'<span class="lbl">{_esc(version_old or "oud")}:</span> ' \
                      f'{_cl_val(headers, i, cell["old"])}'
            new_lbl = f'<span class="lbl">{_esc(version_new or "nieuw")}:</span> ' \
                      f'{_cl_val(headers, i, cell["value"])}'
            tds.append(f'<td class="changed">'
                       f'<span class="old-val">{old_lbl}</span>'
                       f'<span class="new-val">{new_lbl}</span></td>')
        else:
            tds.append(f"<td>{_cl_val(headers, i, cell['value'])}</td>")
    for col in (extra or []):
        cls = col.get("td_class")
        cell = col["cells"][ri] if ri < len(col["cells"]) else ""
        tds.append(f'<td class="{cls}">{cell}</td>' if cls else f"<td>{cell}</td>")
    cls = ' class="new-row"' if row["status"] == "new" else ""
    return f"<tr{cls}>{''.join(tds)}</tr>"


def build_changelog_html(result: dict, title: str,
                         version_new: str = "", version_old: str = "",
                         visible_indices=None, extra_columns=None,
                         orphans=None, deleted_notes=None,
                         header_labels=None, sortable: bool = False,
                         separate_deleted: bool = False) -> str:
    """Changelog-pagina: gewijzigde cellen blauw (oud + nieuw), nieuwe rijen
    groen, vervallen rijen onderaan rood.

    extra_columns : optionele extra kolommen achteraan (symbolen: '.dwg aanwezig'
                    + 'svg'). Elk een dict met header, cells (op volgorde van
                    result['rows']), deleted_cells (op volgorde van
                    result['deleted']) en optioneel td_class.
    orphans       : optionele lijst (bestandsnaam, relatief pad) van .dwg-
                    bestanden die bij GEEN regel in deze symbolentabel horen;
                    onderaan getoond in een aparte 'wees'-sectie.
    deleted_notes : optionele lijst (op volgorde van result['deleted']) met per
                    vervallen rij een korte notitie of None. Is er een notitie,
                    dan verschijnt die als groene badge in de eerste kolom van
                    die vervallen rij (objecten: 'naamgenoot in de nieuwe
                    release').
    header_labels : optionele {kolomnaam: weergavenaam} om ALLEEN de getoonde
                    koptekst te hernoemen (bijv. sym/lijn/arc: 'fase' -> 'status');
                    de kolomnaam zelf blijft ongewijzigd."""
    headers = result["headers"]
    rows = result["rows"]
    deleted = result["deleted"]
    stats = result["stats"]
    extra = extra_columns or []
    orphans = orphans or []
    deleted_notes = deleted_notes or []
    hlabels = header_labels or {}
    vis = _visible_indices(headers) if visible_indices is None else visible_indices

    head_cells = "".join(
        f"<th>{_esc(hlabels.get(headers[i], headers[i]))}</th>" for i in vis)
    head_cells += "".join(f"<th>{_esc(col['header'])}</th>" for col in extra)
    ncols = len(vis) + len(extra)

    norm_rows = [_changelog_row(r, version_new, version_old, vis, extra, ri, headers)
                 for ri, r in enumerate(rows)]

    # Vervallen rijen als gewone (rode) rijen met evenveel cellen als de rest.
    deleted_rows = []
    for di, drow in enumerate(deleted):
        note = deleted_notes[di] if di < len(deleted_notes) else None
        note_html = (f' <span class="naamgenoot">{_esc(note)}</span>'
                     if note else "")
        tds = "".join(
            f"<td>{_cl_val(headers, i, drow[i])}"
            f"{note_html if pos == 0 else ''}</td>"
            for pos, i in enumerate(vis))
        for col in extra:
            cls = col.get("td_class")
            dcells = col.get("deleted_cells") or []
            cell = dcells[di] if di < len(dcells) else ""
            tds += (f'<td class="{cls}">{cell}</td>' if cls
                    else f"<td>{cell}</td>")
        deleted_rows.append(f'<tr class="deleted">{tds}</tr>')

    versie_txt = ""
    if version_new or version_old:
        versie_txt = (f" &middot; {_esc(version_old or '?')} "
                      f"&rarr; {_esc(version_new or '?')}")
    info = (f"{stats['new']} nieuw &middot; {stats['changed']} gewijzigd &middot; "
            f"{stats['deleted']} vervallen"
            + (f" &middot; {len(orphans)} wees-.dwg" if orphans else "")
            + f" &middot; {len(rows)} rijen totaal"
            + versie_txt)

    legend = (
        '<div class="legend">'
        '<span><span class="swatch sw-new"></span> nieuwe rij</span>'
        '<span><span class="swatch sw-changed"></span> gewijzigde cel '
        '(oud doorgestreept, nieuw in blauw)</span>'
        '<span><span class="swatch sw-deleted"></span> vervallen rij</span>'
        + ('<span><span class="swatch sw-wees"></span> wees-.dwg '
           '(geen tabelregel)</span>' if orphans else "")
        + ('<span><span class="naamgenoot">naamgenoot</span> vervallen object '
           'met dezelfde naam in de nieuwe release</span>'
           if any(deleted_notes) else "")
        + '</div>')

    # Melding bovenaan wanneer er niets aan de tabel is veranderd (geen nieuwe,
    # gewijzigde of vervallen rijen). Wees-.dwg's tellen niet als tabelwijziging.
    geen_wijzigingen = (stats["new"] == 0 and stats["changed"] == 0
                        and stats["deleted"] == 0)
    banner = ""
    if geen_wijzigingen:
        banner = (f'<p class="geen-wijzigingen">Versie '
                  f'{_esc(version_new or "?")} bevat geen wijzigingen ten '
                  f'opzichte van versie {_esc(version_old or "?")}.</p>\n')

    if sortable:
        # Sorteerbaar op elke kolom (DataTables): nieuwe + vervallen rijen in één
        # tabel; de kleuren tonen de status, dus geen tussen-kop. svg-kolom niet
        # sorteerbaar. Wees-.dwg's komen in een aparte tabel eronder.
        base = len(vis)
        no_sort = [base + j for j, col in enumerate(extra)
                   if (not col.get("orderable", True))
                   or (col.get("header", "").strip().lower() == "svg")
                   or (col.get("td_class") == "svgcell")]
        orphan_html = ""
        if orphans:
            orows = "\n".join(
                f'<tr class="orphan"><td>{_esc(naam)}.dwg</td>'
                f'<td class="weespad">{_esc(pad)}</td></tr>' for naam, pad in orphans)
            orphan_html = (
                f'<h2 class="wees-kop">Wees-.dwg\'s ({len(orphans)}) &middot; '
                '.dwg-bestand aanwezig, maar geen regel in deze symbolentabel</h2>\n'
                '<table class="otab weestab">\n<thead><tr><th>.dwg</th><th>pad</th>'
                f'</tr></thead>\n<tbody>\n{orows}\n</tbody>\n</table>\n')
        # Vervallen (rode) rijen desgewenst in een EIGEN tabel eronder i.p.v. in
        # dezelfde tabel (separate_deleted). Eigen DataTable (#otab-del).
        main_rows = norm_rows + deleted_rows
        del_html = ""
        del_script = ""
        if separate_deleted and deleted_rows:
            main_rows = norm_rows
            del_html = (
                f'<h2 class="wees-kop">Vervallen rijen ({len(deleted)}) &middot; '
                f'aanwezig in {_esc(version_old or "de oude versie")}, niet meer '
                f'in {_esc(version_new or "de nieuwe versie")}</h2>\n'
                '<table id="otab-del" class="otab display" style="width:100%">\n'
                f'<thead>\n<tr>{head_cells}</tr>\n</thead>\n<tbody>\n'
                + "\n".join(deleted_rows)
                + "\n</tbody>\n</table>\n")
            del_script = (
                "\n<script>\n$(document).ready(function () {\n"
                "  if ($('#otab-del').length) {\n"
                "    var td = $('#otab-del').DataTable({ paging: false,\n"
                "      scrollX: true, scrollY: '30vh', scrollCollapse: true,\n"
                "      order: [], orderCellsTop: true });\n"
                "    td.columns.adjust();\n"
                "    $(window).on('resize', function () { td.columns.adjust(); });\n"
                "  }\n});\n</script>\n")
        return (
            _shell_head(title, extra_style=_CHANGELOG_STYLE, cdn=True)
            + f'<div class="wrap">\n{banner}<p class="info">{info}</p>\n{legend}\n'
            + '<table id="otab" class="otab display" style="width:100%">\n<thead>\n'
            + f"<tr>{head_cells}</tr>\n</thead>\n<tbody>\n"
            + "\n".join(main_rows)
            + "\n</tbody>\n</table>\n"
            + _full_script(no_sort, order=None, paginate=False)
            + del_html + del_script
            + orphan_html
            + "</div>\n"
            + _FOOTER
        )

    # Statische variant (ongewijzigd): vervallen rijen onder een tussenkop,
    # wees-.dwg's onder een eigen tussenkop.
    body = list(norm_rows)
    if deleted:
        body.append(
            f'<tr class="section-header"><th colspan="{ncols}">'
            f'Vervallen rijen ({len(deleted)}) &middot; aanwezig in '
            f'{_esc(version_old or "de oude versie")}, niet meer in '
            f'{_esc(version_new or "de nieuwe versie")}</th></tr>')
        body.extend(deleted_rows)
    if orphans:
        body.append(
            f'<tr class="section-header wees"><th colspan="{ncols}">'
            f'Wees-.dwg\'s ({len(orphans)}) &middot; .dwg-bestand aanwezig, '
            f'maar geen regel in deze symbolentabel</th></tr>')
        pad_span = ncols - 1 if ncols > 1 else 1
        for naam, pad in orphans:
            body.append(
                f'<tr class="orphan"><td>{_esc(naam)}.dwg</td>'
                f'<td class="weespad" colspan="{pad_span}">{_esc(pad)}</td></tr>')

    return (
        _shell_head(title, extra_style=_CHANGELOG_STYLE, cdn=False)
        + f'<div class="wrap">\n{banner}<p class="info">{info}</p>\n{legend}\n'
        + '<div class="tablescroll">\n<table class="otab">\n<thead>\n'
        + f"<tr>{head_cells}</tr>\n</thead>\n<tbody>\n"
        + "\n".join(body)
        + "\n</tbody>\n</table>\n</div>\n</div>\n"
        + _FOOTER
    )


# ---------------------------------------------------------------------------
# 3. Publicatie-overzicht ("kaart"): één blok per hoofdgroep met knoppen
# ---------------------------------------------------------------------------
_INDEX_STYLE = """
    .card-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
                 gap: 18px; align-items: start; }
    @media (max-width: 1180px) { .card-grid { grid-template-columns: repeat(3, minmax(0,1fr)); } }
    @media (max-width: 900px)  { .card-grid { grid-template-columns: repeat(2, minmax(0,1fr)); } }
    @media (max-width: 600px)  { .card-grid { grid-template-columns: 1fr; } }

    .card { background:#fff; border:1px solid var(--dg-grey);
            border-top:5px solid var(--dg-yellow); border-radius:6px;
            padding:14px 16px 16px; display:flex; flex-direction:column;
            min-height:210px; box-shadow:0 1px 3px rgba(0,0,0,.06); }
    .card.general { border-top-color: var(--dg-blue); }
    .region-head { margin:26px 0 10px; font-size:1.1rem; color:var(--dg-ink);
            border-bottom:2px solid var(--dg-yellow); padding-bottom:4px; }
    .region-note { margin:-4px 0 12px; font-size:.85rem; font-style:italic;
            color:var(--dg-grey2); }
    .card-grid.mappingen .card { border-top-color: var(--dg-blue); }
    .card h2 { margin:0; font-size:1.2rem; color:var(--dg-ink); }
    .card h2 .hg-check { float:right; font-size:.9rem; font-weight:700;
            padding:1px 9px; border-radius:12px; line-height:1.5; }
    .card h2 .hg-check.ok  { color:#fff; background:var(--dg-green); }
    .card h2 .hg-check.err { color:#fff; background:#C0392B; }
    p.legend-check { color:var(--dg-grey2); font-size:.8rem; margin:0 0 12px; }
    p.legend-check .sw { display:inline-block; color:#fff; font-weight:700;
            border-radius:10px; padding:0 7px; margin-right:3px; }
    p.legend-check .sw.ok  { background:var(--dg-green); }
    p.legend-check .sw.err { background:#C0392B; }
    .card .subtitle { color:var(--dg-grey2); font-size:.8rem; margin:2px 0 10px; }
    .card .section-lbl { font-size:.7rem; text-transform:uppercase; letter-spacing:.5px;
            color:var(--dg-grey2); font-weight:700; margin:10px 0 5px; }
    .card .section-lbl:first-of-type { margin-top:4px; }
    .card .empty { color:var(--dg-grey2); font-style:italic; font-size:.85rem; }

    .btn { display:block; text-decoration:none; color:var(--dg-ink);
            border:1px solid var(--dg-grey); border-left:4px solid var(--dg-grey2);
            border-radius:4px; padding:6px 9px; margin:4px 0; font-size:.86rem;
            background:#fbfbfb; transition:background .12s, border-color .12s; }
    a.btn:hover { background:#FFF8CC; }
    a.btn.tabel { border-left-color: var(--dg-green); }
    a.btn.changelog { border-left-color: var(--dg-blue); }
    span.btn.nvt { color:var(--dg-grey2); background:#f4f4f4;
            border-style:dashed; border-left-color:var(--dg-grey);
            cursor:default; font-style:italic; }
"""


# Stijl voor het objectenboom-overzicht: net als het publicatie-overzicht. De
# kaarten tonen alleen de objecten op het EERSTE niveau als knop; een klik opent
# een pop-up (<dialog>) met de objectenboom daaronder.
_TREE_STYLE = """
    .card .tree-count { font-size:.72rem; font-weight:400; color:var(--dg-grey2); }
    /* Gewone objectenboom: een KLIKBAAR object (met onderliggende objecten, opent
       een pop-up) is groen; een LOS object zonder onderliggende objecten is blauw.
       (In de lt_v-variant overschrijven .v-ok/.v-gap deze kleuren.) */
    a.btn.otbtn { border-left-color: var(--dg-green); cursor:pointer;
            display:flex; align-items:center; justify-content:space-between;
            gap:10px; }
    a.btn.otbtn .otname { overflow-wrap:anywhere; }
    a.btn.otbtn .kids { flex:none; margin-left:auto; color:var(--dg-grey2);
            font-size:.72rem; font-weight:600; background:#eee; border-radius:10px;
            padding:1px 8px; }
    span.btn.otleaf { color:var(--dg-ink); border-left-color:var(--dg-blue); }

    dialog.tree-dialog { border:none; border-radius:8px; padding:0;
            width:min(560px, 92vw); max-height:82vh;
            box-shadow:0 8px 30px rgba(0,0,0,.28); }
    dialog.tree-dialog::backdrop { background:rgba(0,0,0,.42); }
    .dlg-head { position:sticky; top:0; background:#fff;
            border-bottom:2px solid var(--dg-yellow); padding:12px 16px;
            display:flex; align-items:center; gap:10px; }
    .dlg-head h3 { margin:0; font-size:1.05rem; color:var(--dg-ink); flex:1; }
    .dlg-head .dlg-close { border:1px solid var(--dg-grey); background:#fbfbfb;
            border-radius:6px; font-size:1.1rem; line-height:1; cursor:pointer;
            padding:3px 9px; color:var(--dg-grey2); }
    .dlg-head .dlg-close:hover { background:#FFF8CC; }
    .dlg-body { padding:12px 16px 16px; overflow:auto; }

    .otree, .otree ul { list-style:none; margin:0; padding:0; }
    .otree ul { padding-left:15px; border-left:1px dotted var(--dg-grey); }
    .otree li { margin:1px 0; }
    .otree details > summary { list-style:none; cursor:pointer; padding:2px 5px;
            border-radius:4px; font-size:.88rem; color:var(--dg-ink); }
    .otree details > summary::-webkit-details-marker { display:none; }
    .otree details > summary::before { content:"\\25B8"; display:inline-block;
            width:1em; color:var(--dg-grey2); transition:transform .12s; }
    .otree details[open] > summary::before { transform:rotate(90deg); }
    .otree details > summary:hover { background:#FFF8CC; }
    .otree li.leaf { padding:2px 5px 2px calc(1em + 5px); font-size:.88rem;
            color:var(--dg-ink); }
    .otree .empty { color:var(--dg-grey2); font-style:italic; font-size:.86rem; }

    /* lt_v-variant (V-dekking): groen = object EN alle onderliggende objecten
       hebben een lt_v die met 'V-' begint; blauw = ergens (object zelf of een
       onderliggend object) ontbreekt een 'V-'-lt_v (leeg of andere waarde).
       Kleuren zoals het publicatie-overzicht (--dg-green / --dg-blue). */
    a.btn.otbtn.v-ok,  span.btn.otleaf.v-ok  { border-left-color:var(--dg-green); }
    a.btn.otbtn.v-gap, span.btn.otleaf.v-gap { border-left-color:var(--dg-blue); }
    .otree li.leaf.v-ok, .otree summary.node.v-ok {
            border-left:4px solid var(--dg-green); border-radius:4px; }
    .otree li.leaf.v-gap, .otree summary.node.v-gap {
            border-left:4px solid var(--dg-blue); border-radius:4px; }
    .kids .badltv { display:inline-block; margin-right:6px; background:var(--dg-blue);
            color:#fff; border-radius:10px; padding:1px 8px; font-size:.72rem;
            font-weight:700; }
    .tree-count .ltv-cnt { color:var(--dg-blue); font-weight:600; }
    .ltv-legend { margin:0 0 14px; font-size:.9rem; color:var(--dg-ink);
            display:flex; flex-wrap:wrap; gap:6px 18px; align-items:center; }
    .ltv-legend code { background:#f2f2f2; border-radius:3px; padding:0 4px; }
    .ltv-swatch { display:inline-block; width:14px; height:14px; vertical-align:-2px;
            border-radius:2px; }
    .ltv-swatch.ok  { background:#eef7ee; border-left:3px solid var(--dg-green); }
    .ltv-swatch.gap { background:#e8f6fc; border-left:3px solid var(--dg-blue); }
"""

# Kleine, zelfstandige JS voor de pop-ups: knop opent het bijbehorende <dialog>
# (native modal); klik op de achtergrond sluit hem (Esc werkt al native).
_TREE_SCRIPT = """
<script>
document.addEventListener('click', function (e) {
  var btn = e.target.closest('[data-dlg]');
  if (btn) {
    var d = document.getElementById(btn.getAttribute('data-dlg'));
    if (d && d.showModal) { d.showModal(); }
    return;
  }
  var dlg = e.target.closest('dialog.tree-dialog');
  if (dlg && e.target === dlg) { dlg.close(); }   // klik op de achtergrond
});
</script>
"""


def build_index_html(groups, general, title: str = "NLCS publicatie-overzicht",
                     version: str = "", base_url: str = "",
                     checkmarks=None, expertcommissie=None,
                     mappingen=None, region_title: str = "NLCS Tekenstandaard") -> str:
    """Overzichtspagina ('kaart') met één blok per hoofdgroep en knoppen naar de
    gepubliceerde tabellen en changelogs.

    groups  : lijst (code, [entry, ...]) zoals ot_compare.scan_publication levert.
    general : lijst entries voor het algemene blok ('voor alle hoofdgroepen').
    base_url: online basis (bijv. 'https://nl-digigo.github.io/NLCS/'); het
              entry-subpad wordt eraan geplakt. Leeg -> relatieve links.
    checkmarks : optioneel {code: {"errors": n}} (ot_compare.quality_checkmarks)
              voor hoofdgroepen met een objectentabel-CSV; 0 fouten -> groen
              vinkje in de kop, >0 -> rood kruis met aantal. None/leeg -> geen
              vinkjes.
    expertcommissie : optioneel lijst entries uit de map 'expertcommissie'; komt
              als apart blok 'Voor de expertcommissie' onderaan het overzicht.
    Elke entry heeft: filename, subpath, kind ('tabel'|'changelog'), label."""
    base = (base_url or "").strip()
    if base and not base.endswith("/"):
        base += "/"
    marks = checkmarks or {}

    def _btn(entry: dict) -> str:
        url = (base + entry["subpath"]) if base else entry["subpath"]
        cls = "changelog" if entry.get("kind") == "changelog" else "tabel"
        return (f'<a class="btn {cls}" href="{_esc(url)}" target="_blank" '
                f'title="{_esc(entry["filename"])}">{_esc(entry["label"])}</a>')

    def _check_badge(mark) -> str:
        if mark is None:
            return ""
        errs = mark.get("errors", 0)
        if errs:
            return (f'<span class="hg-check err" title="{errs} foutmelding(en) '
                    f'in het kwaliteitsrapport">&#10007; {errs}</span>')
        return ('<span class="hg-check ok" title="geen foutmeldingen in het '
                'kwaliteitsrapport">&#10003;</span>')

    def _card(heading: str, subtitle: str, entries: list, general: bool,
              mark=None) -> str:
        tabellen = [e for e in entries if e.get("kind") != "changelog"]
        changelogs = [e for e in entries if e.get("kind") == "changelog"]
        parts = [f'<div class="card{" general" if general else ""}">',
                 f"<h2>{_esc(heading)}{_check_badge(mark)}</h2>",
                 f'<p class="subtitle">{_esc(subtitle)}</p>']
        if tabellen:
            parts.append('<div class="section-lbl">Tabellen</div>')
            parts += [_btn(e) for e in tabellen]
        if changelogs:
            parts.append('<div class="section-lbl">Changelogs</div>')
            parts += [_btn(e) for e in changelogs]
        # Per hoofdgroep (niet in het algemene blok): een knop-zonder-link
        # "<categorie> nvt" tonen voor elke categorie waarvoor geen enkel
        # bestand aanwezig is.
        if not general:
            fnames = " ".join(e.get("filename", "").lower() for e in entries)
            ontbreekt = [woord for woord in ("symbolen", "lijntypes", "arceringen")
                         if woord not in fnames]
            if ontbreekt:
                parts.append('<div class="section-lbl">Niet van toepassing</div>')
                parts += [f'<span class="btn nvt">{w} nvt</span>' for w in ontbreekt]
        if not entries:
            parts.append('<p class="empty">geen bestanden</p>')
        parts.append("</div>")
        return "\n".join(parts)

    cards = []
    if general:
        cards.append(_card("Voor alle hoofdgroepen",
                           f"{len(general)} algemeen bestand(en)", general, True))
    for code, entries in groups:
        cards.append(_card(code, f"hoofdgroep {code} &middot; "
                           f"{len(entries)} bestand(en)", entries, False,
                           mark=marks.get(code)))

    # mappingen = [(mapnaam, [entry, ...]), ...] -> apart 'Mappingen'-blok,
    # de mapping-mappen (BGT, GWSW, RI-object, NDW) bij elkaar.
    maps = mappingen or []
    n_maps = sum(len(e) for _f, e in maps)
    total = sum(len(e) for _c, e in groups) + len(general) + n_maps
    info = (f"{len(groups)} hoofdgroep(en) &middot; {total} bestand(en)"
            + (f" &middot; versie {_esc(version)}" if version else "")
            + (f' &middot; <a href="{_esc(base)}" target="_blank">{_esc(base)}</a>'
               if base else ""))

    # Legenda voor de vinkjes (alleen als er een kwaliteitsrapport gebruikt is).
    legend = ""
    if marks:
        legend = ('<p class="legend-check">'
                  '<span class="sw ok">&#10003;</span> objectentabel zonder '
                  'foutmeldingen in het kwaliteitsrapport &nbsp;&middot;&nbsp; '
                  '<span class="sw err">&#10007;</span> objectentabel mét '
                  'foutmeldingen (aantal erbij).</p>')

    # De pagina in secties met een kopje (region-head), elk met een eigen
    # card-grid: NLCS Tekenstandaard (hoofdgroepen) · Mappingen Tekenstandaard
    # (BGT/GWSW/NDW) · NLCS Objectgericht (RI-object) · Voor de expertcommissie.
    def _region(title_txt, inner, grid="card-grid", note=""):
        note_html = f'<p class="region-note">{_esc(note)}</p>\n' if note else ""
        return (f'<h2 class="region-head">{_esc(title_txt)}</h2>\n' + note_html
                + f'<div class="{grid}">\n{inner}\n</div>')

    # mapping-mappen splitsen: RI-object/VH-objectgericht -> Objectgericht, rest
    # -> Mappingen. Weergavenaam van de kaart evt. hernoemd (VH-objectgericht ->
    # VH-Object).
    obj_folders = {"RI-objectgericht", "VH-objectgericht"}
    obj_label = {"RI-objectgericht": "RI-Object", "VH-objectgericht": "VH-Object"}
    teken_maps = [(f, e) for f, e in maps if f not in obj_folders]
    obj_maps = [(f, e) for f, e in maps if f in obj_folders]

    regions = []
    if cards:
        regions.append(_region(region_title, "\n".join(cards)))
    if teken_maps:
        mc = [_card(f, f"{len(e)} bestand(en)", e, True) for f, e in teken_maps]
        regions.append(_region("Mappingen Tekenstandaard", "\n".join(mc),
                               "card-grid mappingen"))
    if obj_maps:
        oc = [_card(obj_label.get(f, f), f"{len(e)} bestand(en)", e, True)
              for f, e in obj_maps]
        regions.append(_region("NLCS Objectgericht", "\n".join(oc),
                               "card-grid mappingen", note="In ontwikkeling"))
    experts = expertcommissie or []
    if experts:
        ec = ['<div class="card general">',
              f'<p class="subtitle">{len(experts)} bestand(en)</p>']
        ec += [_btn(e) for e in experts]
        ec.append('</div>')
        regions.append(_region("Voor de expertcommissie", "\n".join(ec)))

    body = ("\n".join(regions) if regions else
            '<p class="empty">Geen gepubliceerde bestanden gevonden voor deze '
            'versie.</p>')

    return (
        _shell_head(title, extra_style=_INDEX_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">{info}</p>\n'
        + legend + ("\n" if legend else "")
        + body + "\n"
        + "</div>\n"
        + _FOOTER
    )


def build_objecttree_overview_html(tree, title: str = "NLCS objectenboom",
                                   version: str = "", mark_ltv: bool = False) -> str:
    """Overzichtspagina in dezelfde stijl als build_index_html. Per hoofdgroep een
    kaart met alleen de objecten op het EERSTE niveau (de roots) als knop; een klik
    opent een pop-up (<dialog>) met de volledige objectenboom onder dat object.

    tree : het resultaat van ot_compare.check_object_tree() met
           {"count","roots","nodes","max_depth","errors"}. Elke node heeft
           "id","name","children","file" (bron-CSV), "depth" en "lt_v".

    mark_ltv : als True krijgt elk 'blokje' (objectknop en boom-knoop) een linker-
           streep: BLAUW als het object of een onderliggend object een GEVULDE lt_v
           heeft die NIET met 'V-' begint (een niet-vervallen lijntype op de
           vervallen plek — precies wat de lt_v-controle flagt); GROEN als er in de
           hele tak geen enkele zo'n afwijkende lt_v staat (een lege lt_v telt als
           oké). Kleuren als het publicatie-overzicht; met legenda en telling van
           objecten met een niet-'V-'-lijntype.
    """
    from ot_compare import hoofdgroep_code

    nodes = tree.get("nodes", {}) if tree else {}
    roots = tree.get("roots", []) if tree else []

    def _bad_v(idn: str) -> bool:
        """True als dit object een GEVULDE lt_v heeft die niet met 'V-' begint.
        Een lege lt_v is geen probleem (niet elk object heeft een vervallen
        visualisatie)."""
        nd = nodes.get(idn)
        val = (nd.get("lt_v", "") or "").strip() if nd else ""
        return bool(val) and not val.upper().startswith("V-")

    _badin_cache: dict[str, int] = {}

    def _bad_in(idn: str) -> int:
        """Aantal objecten in deze tak (incl. zichzelf) met een niet-'V-'-lt_v."""
        if idn in _badin_cache:
            return _badin_cache[idn]
        nd = nodes.get(idn)
        if not nd:
            return 0
        res = (1 if _bad_v(idn) else 0) + sum(_bad_in(c) for c in nd.get("children", []))
        _badin_cache[idn] = res
        return res

    # Roots per hoofdgroep (op bron-CSV-basename). Roots en kinderen zijn in
    # check_object_tree al op naam gesorteerd -> volgorde overnemen.
    groups: dict[str, list] = {}
    for idn in roots:
        nd = nodes.get(idn)
        if not nd:
            continue
        code = hoofdgroep_code(nd.get("file", "")) or "?"
        groups.setdefault(code, []).append(idn)

    def _count_in(idn: str) -> int:
        nd = nodes.get(idn)
        if not nd:
            return 0
        return 1 + sum(_count_in(c) for c in nd.get("children", []))

    def _dlg_id(idn: str) -> str:
        return "dlg-" + _re.sub(r"[^A-Za-z0-9_-]", "_", str(idn))

    # De boom BINNEN de pop-up: alle takken open, elk los inklapbaar.
    def _node_html(idn: str) -> str:
        nd = nodes.get(idn)
        if not nd:
            return ""
        name = _esc(nd.get("name", idn))
        vcls = vttl = ""
        if mark_ltv:
            bad = _bad_in(idn)
            if bad:
                vcls = " v-gap"
                vttl = f' title="{bad} object(en) met een niet-\'V-\'-lijntype"'
            else:
                vcls, vttl = " v-ok", ' title="geen niet-\'V-\'-lijntype"'
        kids = nd.get("children", [])
        if not kids:
            return f'<li class="leaf{vcls}"{vttl}>{name}</li>'
        inner = "\n".join(_node_html(c) for c in kids)
        return (f'<li><details class="tree" open>'
                f'<summary class="node{vcls}"{vttl}>{name}</summary>\n'
                f'<ul>\n{inner}\n</ul></details></li>')

    cards, dialogs = [], []
    total_gap = 0
    for code in sorted(groups):
        root_ids = groups[code]
        n_obj = sum(_count_in(r) for r in root_ids)
        n_gap_card = sum(_bad_in(r) for r in root_ids)
        total_gap += n_gap_card
        btns = []
        for r in root_ids:
            nd = nodes[r]
            name = _esc(nd.get("name", r))
            kids = nd.get("children", [])
            n_gap = _bad_in(r)
            root_v = ((" v-gap" if n_gap else " v-ok") if mark_ltv else "")
            badge = (f'<span class="badltv" title="{n_gap} object(en) met een '
                     f'niet-\'V-\'-lijntype">{n_gap}</span>' if mark_ltv and n_gap else "")
            if kids:
                did = _dlg_id(r)
                n_sub = _count_in(r) - 1
                btns.append(
                    f'<a class="btn otbtn{root_v}" data-dlg="{did}" '
                    f'title="{name} — {n_sub} onderliggend(e) object(en)">'
                    f'<span class="otname">{name}</span>'
                    f'<span class="kids">{badge}{n_sub}</span></a>')
                # bijbehorende pop-up met de boom onder deze root
                subtree = "\n".join(_node_html(c) for c in kids)
                dialogs.append(
                    f'<dialog id="{did}" class="tree-dialog">'
                    f'<div class="dlg-head"><h3>{name}</h3>'
                    f'<button class="dlg-close" onclick="this.closest(\'dialog\')'
                    f'.close()" aria-label="Sluiten">&times;</button></div>'
                    f'<div class="dlg-body"><ul class="otree">\n{subtree}\n'
                    f'</ul></div></dialog>')
            else:
                # geen onderliggende objecten -> geen pop-up, alleen een label
                btns.append(f'<span class="btn otleaf{root_v}" title="{name} — '
                            f'geen onderliggende objecten">'
                            f'<span class="otname">{name}</span></span>')
        card_cnt = (f'<span class="tree-count">{n_obj} object(en)'
                    + (f' &middot; <span class="ltv-cnt">{n_gap_card} met niet-V</span>'
                       if mark_ltv and n_gap_card else "")
                    + '</span>')
        cards.append(
            '<div class="card">'
            f'<h2>{_esc(code)} {card_cnt}</h2>'
            f'<p class="subtitle">hoofdgroep {_esc(code)} &middot; '
            f'{len(root_ids)} object(en) op het eerste niveau</p>'
            + "\n".join(btns)
            + '</div>')

    total = tree.get("count", 0) if tree else 0
    info = (f"{len(groups)} hoofdgroep(en) &middot; {total} object(en)"
            + (f" &middot; {total_gap} object(en) met een niet-'V-'-lijntype"
               if mark_ltv else "")
            + (f" &middot; versie {_esc(version)}" if version else ""))

    legend = (
        '<p class="ltv-legend">'
        '<span><span class="ltv-swatch ok"></span> geen enkel object in deze tak '
        'heeft een afwijkend vervallen-lijntype (<code>lt_v</code> leeg of begint '
        'met <code>V-</code>)</span>'
        '<span><span class="ltv-swatch gap"></span> object of een onderliggend '
        'object heeft een gevulde <code>lt_v</code> die <strong>niet</strong> met '
        '<code>V-</code> begint</span>'
        '</p>' if mark_ltv else "")

    body = ('<p class="empty">Geen objecten gevonden.</p>' if not cards else
            legend + '<div class="card-grid">\n' + "\n".join(cards) + "\n</div>")

    return (
        _shell_head(title, extra_style=_INDEX_STYLE + _TREE_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">{info}</p>\n'
        + body + "\n"
        + "</div>\n"
        + "\n".join(dialogs) + "\n"
        + _TREE_SCRIPT
        + _FOOTER
    )


_SHARED_STYLE = """
    .shared-item { display:flex; align-items:center; justify-content:space-between;
            gap:10px; padding:5px 9px; margin:4px 0; font-size:.86rem;
            background:#fbfbfb; border:1px solid var(--dg-grey);
            border-left:4px solid var(--dg-blue); border-radius:4px; }
    .shared-item .nm { font-weight:600; overflow-wrap:anywhere; }
    .shared-item .others { flex:none; color:var(--dg-grey2); font-size:.74rem;
            white-space:nowrap; }
    .shared-item .others .hgchip { display:inline-block; background:#eef4f8;
            color:var(--dg-ink); border-radius:10px; padding:1px 7px;
            margin-left:3px; font-weight:700; }
    .ex-item { display:flex; align-items:baseline; gap:9px; padding:4px 9px;
            margin:3px 0; font-size:.86rem; background:#fbfbfb;
            border:1px solid var(--dg-grey); border-left:4px solid var(--dg-green);
            border-radius:4px; }
    .ex-item .hgchip { flex:none; display:inline-block; background:#eef4f8;
            color:var(--dg-ink); border-radius:10px; padding:1px 8px;
            font-weight:700; font-size:.74rem; min-width:30px; text-align:center; }
    .ex-item .nm { overflow-wrap:anywhere; }
    .zone-head { margin:28px 0 10px; font-size:1.15rem; color:var(--dg-ink);
            border-bottom:3px solid var(--dg-yellow); padding-bottom:5px; }
    .zone-head .zone-codes { font-size:.8rem; font-weight:400;
            color:var(--dg-grey2); margin-left:10px; }
    .zone-head.cross { border-bottom-color:var(--dg-blue); }
    /* objecten die meerdere zones overlappen: blauw zijkantstreepje i.p.v. groen */
    .card.cross .ex-item { border-left-color:var(--dg-blue); }
"""


# Zone-indeling voor het 'dubbele objecten'-overzicht (gebruikerskeuze): verwante
# hoofdgroepen samen onder één kopje. 'Overig' = al het andere; objecten die meer
# dan één zone raken komen in een aparte sectie 'Meerdere zones'.
_OBJECT_ZONES = [
    ("Constructies", ("BC", "FC", "GC", "HC", "KC", "HU", "MC", "MW", "SC")),
    ("Verkeerskunde", ("VV", "VW")),
    ("Installaties", ("IW", "IV", "IS")),
    ("Ondergrondse netten", ("KL", "RI")),
]


def build_shared_objecttypes_html(data, title: str = "NLCS gedeelde objecttypes",
                                  version: str = "") -> str:
    """Overzicht in dezelfde kaartstijl als het publicatie-overzicht: per
    hoofdgroep een blok met de objecttypes die ook in een andere hoofdgroep
    voorkomen (zie ot_compare.find_shared_objecttypes). Elk type toont bij welke
    andere hoofdgroep(en) het hoort."""
    per_code = data.get("per_code", []) if data else []
    total = data.get("total", 0) if data else 0

    cards = []
    for code, items in per_code:
        rows = []
        for name, others in items:
            chips = "".join(f'<span class="hgchip">{_esc(c)}</span>' for c in others)
            rows.append(f'<div class="shared-item"><span class="nm">{_esc(name)}</span>'
                        f'<span class="others">ook in:{chips}</span></div>')
        cards.append(
            '<div class="card">'
            f'<h2>{_esc(code)}</h2>'
            f'<p class="subtitle">hoofdgroep {_esc(code)} &middot; '
            f'{len(items)} gedeeld objecttype(n)</p>'
            + "\n".join(rows) + '</div>')

    info = (f"{len(per_code)} hoofdgroep(en) &middot; {total} gedeeld objecttype(n) "
            "(komen in minstens twee hoofdgroepen voor)"
            + (f" &middot; versie {_esc(version)}" if version else ""))

    body = ('<p class="empty">Geen objecttypes gevonden die in meerdere '
            'hoofdgroepen voorkomen.</p>' if not cards else
            '<div class="card-grid">\n' + "\n".join(cards) + "\n</div>")

    return (
        _shell_head(title, extra_style=_INDEX_STYLE + _SHARED_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">{info}</p>\n'
        + body + "\n</div>\n"
        + _FOOTER
    )


def build_shared_objects_inverse_html(data,
                                      title: str = "NLCS dubbele objecten",
                                      version: str = "") -> str:
    """Inverse van build_shared_objecttypes_html: één blok per objecttype dat in
    meerdere hoofdgroepen voorkomt, met per hoofdgroep een voorbeeld-objectnaam
    (de omschrijving zoals die hoofdgroep het modelleert). Zie
    ot_compare.find_shared_objecttypes (sleutel 'examples')."""
    examples = data.get("examples", {}) if data else {}
    names = data.get("names", {}) if data else {}
    total = len(examples)
    n_hg = len(data.get("codes", [])) if data else 0

    def _zone_of(code: str) -> str:
        c = (code or "").strip().upper()
        for zname, zcodes in _OBJECT_ZONES:
            if c in zcodes:
                return zname
        return "Overig"

    order = [z for z, _ in _OBJECT_ZONES] + ["Overig"]
    # elk objecttype in precies één zone: de EERSTE zone (in bovenstaande vaste
    # volgorde) die het raakt. Raakt het meerdere zones, dan markeren we de kaart
    # (blauw zijkantstreepje) zodat zichtbaar is dat het ook elders voorkomt.
    buckets: dict = {}
    cross_name: set = set()
    for name in sorted(examples, key=str.casefold):
        codes = names.get(name) or [c for c, _ in examples[name]]
        zones = {_zone_of(c) for c in codes}
        bucket = next((z for z in order if z in zones), "Overig")
        buckets.setdefault(bucket, []).append(name)
        if len(zones) > 1:
            cross_name.add(name)

    def _card(name: str) -> str:
        rows = [f'<div class="ex-item"><span class="hgchip">{_esc(c)}</span>'
                f'<span class="nm">{_esc(v or "—")}</span></div>'
                for c, v in examples[name]]
        cls = "card cross" if name in cross_name else "card"
        return (f'<div class="{cls}">'
                f'<h2>{_esc(name)}</h2>'
                f'<p class="subtitle">in {len(examples[name])} hoofdgroepen</p>'
                + "\n".join(rows) + '</div>')

    sections = []
    for zname in order:
        objs = buckets.get(zname)
        if not objs:
            continue
        if zname == "Overig":
            codes_lbl = "overige hoofdgroepen"
        else:
            codes_lbl = " &middot; ".join(dict(_OBJECT_ZONES)[zname])
        sections.append(
            f'<h2 class="zone-head">{_esc(zname)} <span class="zone-codes">'
            f'{codes_lbl}</span></h2>\n'
            f'<div class="card-grid">\n'
            + "\n".join(_card(n) for n in objs)
            + "\n</div>")

    info = (f"{total} objecttype(n) in meerdere hoofdgroepen &middot; "
            f"{n_hg} hoofdgroep(en)"
            + (f" &middot; versie {_esc(version)}" if version else ""))

    body = ('<p class="empty">Geen objecttypes gevonden die in meerdere '
            'hoofdgroepen voorkomen.</p>' if not sections else
            "\n".join(sections))

    return (
        _shell_head(title, extra_style=_INDEX_STYLE + _SHARED_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">{info}</p>\n'
        + body + "\n</div>\n"
        + _FOOTER
    )


_VK_STYLE = """
    .wrap { max-width: 100%; }
    table.otab { font-size: .8rem; }
    table.dataTable thead th { background-color: var(--dg-black); color:#fff;
            border-bottom: 3px solid var(--dg-yellow); white-space: nowrap;
            padding: 5px 7px; }
    table.dataTable tbody td { white-space: nowrap; padding: 3px 7px;
            border-bottom: 1px solid var(--dg-grey); }
    table.dataTable tbody tr:hover td { background-color: #FFF8CC; }
    td.vk-cnt { text-align: right; font-weight: 600; }
    td.vk-hg { font-weight: 600; }
    .vk-sw { display: inline-block; width: 12px; height: 12px; border-radius: 2px;
            border: 1px solid #888; vertical-align: middle; margin-right: 5px; }
    .vk-note { background: #FFF8CC; border-left: 4px solid var(--dg-yellow);
            padding: 9px 13px; margin: 8px 0 16px; font-size: .9rem;
            color: var(--dg-ink); border-radius: 4px; }
    .vk-filter { margin: 10px 0 6px; font-size: .9rem; display: flex;
            align-items: center; gap: 8px; }
    .vk-filter select { font-size: .9rem; padding: 3px 7px; }
    .dataTables_wrapper .dataTables_paginate .paginate_button.current,
    .dataTables_wrapper .dataTables_paginate .paginate_button.current:hover {
        background: var(--dg-yellow) !important; border-color: var(--dg-yellow) !important;
        color: #000 !important; }
"""


_RGB_TRIPLE = _re.compile(r"^\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*$")


def _color_hex(value: str, color_map: dict) -> str:
    """'#RRGGBB' voor een kleurwaarde: een kleurnummer (via `color_map`, de
    Lijnkleuren-tabel) of een letterlijke 'R,G,B'-triple. "" als het geen kleur is.

    NLCS-regel: kleuren uit de 10-serie (10, 20, 30, … t/m 240 = X0) en de
    12-serie (12, 22, … t/m 242 = X2) worden ZWART weergegeven (dat zijn de
    lijn-/arceerkleuren die zwart plotten); de grijstinten 250-254 vallen erbuiten."""
    v = (value or "").strip()
    if not v:
        return ""
    if v.lower() == "zwart":          # samengevoegde 10/12-serie (basisvariatie)
        return "#000000"
    if v.isdigit():
        n = int(v)
        if 10 <= n <= 242 and n % 10 in (0, 2):
            return "#000000"
        return color_map.get(v, "")
    m = _RGB_TRIPLE.match(v)
    if m:
        rgb = [int(x) for x in m.groups()]
        if all(0 <= x <= 255 for x in rgb):
            return "#%02X%02X%02X" % tuple(rgb)
    return ""


def build_visualisatiekeuzen_html(data, title: str = "Overzicht visualisatiekeuzen",
                                  version: str = "", color_map=None,
                                  collapsed: bool = False) -> str:
    """Lijst van unieke visualisatiekeuzen (combinaties van lw_b..lt_t) als
    sorteerbare/filterbare DataTables-tabel. Kolommen: aantal objecten,
    hoofdgroep(en), een voorbeeld-objectnaam en de 28 visualisatie-kolommen.
    Standaard gesorteerd op hoofdgroep; dropdown-filter op hoofdgroep (houdt de
    rijen waarvan de combinatie in die hoofdgroep voorkomt). Zie
    ot_compare.visualisatie_combinaties."""
    columns = data.get("columns", []) if data else []
    combos = data.get("combos", []) if data else []
    unique = data.get("unique", len(combos))
    total_obj = data.get("total_objects", 0)
    cmap = color_map or {}
    # kolommen die met 'kl' beginnen zijn kleuren -> toon een kleurblokje
    kl_idx = {i for i, cn in enumerate(columns) if cn.lower().startswith("kl")}

    all_codes = sorted({c for combo in combos for c in combo.get("codes", [])})
    options = '<option value="">(alle hoofdgroepen)</option>' + "".join(
        f'<option value="{_esc(c)}">{_esc(c)}</option>' for c in all_codes)

    head_cells = ("<th>aantal</th><th>hoofdgroep</th><th>voorbeeld</th>"
                  + "".join(f"<th>{_esc(c)}</th>" for c in columns))
    body_rows = []
    row_codes = []
    for combo in combos:
        codes = combo.get("codes", [])
        row_codes.append(codes)
        cells = []
        for i, v in enumerate(combo.get("values", [])):
            if i in kl_idx:
                hexv = _color_hex(v, cmap)
                sw = (f'<span class="vk-sw" style="background:{hexv}"></span>'
                      if hexv else "")
                cells.append(f"<td>{sw}{_esc(v)}</td>")
            else:
                cells.append(f"<td>{_esc(v)}</td>")
        body_rows.append(
            f'<tr><td class="vk-cnt">{combo.get("count", 0)}</td>'
            f'<td class="vk-hg">{_esc(", ".join(codes))}</td>'
            f'<td>{_esc(combo.get("example", ""))}</td>' + "".join(cells) + "</tr>")

    info = (f"{unique} unieke visualisatiekeuze(n) over {total_obj} object(en)"
            + (f" &middot; versie {_esc(version)}" if version else ""))
    note = ('<p class="vk-note">De NLCS Database gebruikt de aanname dat de '
            'kleurnummers vertaald worden naar kleuren volgens de meegeleverde '
            'tabel; waarbij kleuren uit de 10- en 12-serie zwart worden '
            'weergegeven.'
            + (' In dit overzicht zijn alle kleuren uit de 10- en 12-serie '
               'samengevoegd tot één waarde (<code>zwart</code>), zodat alleen de '
               'basisvariatie in visualisatiekeuzen overblijft.' if collapsed else "")
            + '</p>')

    script = (
        "<script>\n"
        "var vkCodes = " + _json.dumps(row_codes) + ";\n"
        "$.fn.dataTable.ext.search.push(function(settings, data, dataIndex){\n"
        "  var f = document.getElementById('vkHg').value;\n"
        "  if(!f) return true;\n"
        "  var c = vkCodes[dataIndex] || [];\n"
        "  return c.indexOf(f) !== -1;\n"
        "});\n"
        "$(function(){\n"
        "  var t = $('#vk').DataTable({ paging: false, scrollX: true,\n"
        "     scrollY: '72vh', scrollCollapse: true,\n"
        "     order: [[1,'asc'],[0,'desc']],\n"
        "     language: { search: 'Zoek:', info: '_TOTAL_ visualisatiekeuze(n)',\n"
        "       infoFiltered: ' (gefilterd uit _MAX_)' } });\n"
        "  document.getElementById('vkHg').addEventListener('change', function(){ t.draw(); });\n"
        "});\n"
        "</script>\n")

    body = ('<p class="empty">Geen objecten gevonden.</p>' if not combos else
            '<div class="vk-filter"><label for="vkHg">Hoofdgroep:</label>'
            f'<select id="vkHg">{options}</select></div>\n'
            '<table id="vk" class="otab display" style="width:100%">\n'
            f'<thead><tr>{head_cells}</tr></thead>\n<tbody>\n'
            + "\n".join(body_rows) + "\n</tbody></table>\n" + script)

    return (
        _shell_head(title, extra_style=_VK_STYLE, cdn=True)
        + f'<div class="wrap">\n<p class="info">{info}</p>\n'
        + note + "\n"
        + body + "\n</div>\n"
        + _FOOTER
    )


_LT_STYLE = """
    .wrap { max-width: 100%; }
    .tablescroll { overflow: auto; max-height: 78vh; }
    table.otab { width: auto; font-size: .84rem; }
    table.otab thead th { position: sticky; top: 0; z-index: 3; }
    table.otab tbody td { white-space: normal; vertical-align: top;
            padding: 4px 8px; border-bottom: 1px solid var(--dg-grey); }
    table.otab tbody tr:hover td { background-color: #FFF8CC; }
    td.lt-cnt { text-align: right; font-weight: 600; width: 1%; }
    td.lt-def { font-family: Consolas, "Courier New", monospace; font-size: .8rem;
            white-space: pre-wrap; }
    .lt-geen { color: var(--dg-grey2); font-style: italic; }
    td.lt-line { width: 180px; }
    svg.ltsvg { display: block; width: 170px; height: 18px; background: #fff;
            border: 1px solid var(--dg-grey); border-radius: 2px; }
    tr.lt-multi td { background-color: #eef4f8; }
    tr.lt-multi:hover td { background-color: #FFF8CC; }
"""


def _parse_autocaddef(ad: str) -> list:
    """Ontleed een AutoCAD-lijntypedefinitie in elementen:
    ('dash', lengte) / ('gap', lengte) / ('dot',) / ('shape', naam). De
    [SHAPE,SHX,params]-blokken worden op hun plek als 'shape' opgenomen
    (ze verbruiken zelf geen lijnlengte). Het leidende 'A' wordt genegeerd."""
    s = (ad or "").strip()
    tokens, buf, i, n = [], "", 0, len(s)
    while i < n:
        ch = s[i]
        if ch == "[":
            if buf.strip():
                tokens.append(buf.strip())
                buf = ""
            j = s.find("]", i)
            if j == -1:
                j = n - 1
            tokens.append(s[i:j + 1])
            i = j + 1
        elif ch == ",":
            if buf.strip():
                tokens.append(buf.strip())
            buf = ""
            i += 1
        else:
            buf += ch
            i += 1
    if buf.strip():
        tokens.append(buf.strip())

    elems = []
    for t in tokens:
        if t.upper() == "A":
            continue
        if t.startswith("["):
            first = t[1:-1].split(",")[0].strip()
            # tekst-element: eerste token staat tussen (eventueel escaped) quotes,
            # bv. ["VS",standard,...] of [\"VS\",standard,...]. Anders een SHX-shape.
            fnorm = first.replace('\\"', '"').replace("\\'", "'")
            if len(fnorm) >= 2 and fnorm[0] in "\"'" and fnorm[-1] in "\"'":
                elems.append(("text", fnorm[1:-1]))
            else:
                elems.append(("shape", first))
            continue
        try:
            v = float(t)
        except ValueError:
            continue
        if v > 0:
            elems.append(("dash", v))
        elif v < 0:
            elems.append(("gap", -v))
        else:
            elems.append(("dot",))
    return elems


def lijntype_preview_svg(autocaddef: str, name: str = "", width: int = 190,
                         height: int = 18, scale: float = 6.0) -> str:
    """Inline-SVG met een voorbeeld van de lijn volgens `autocaddef`. Streepjes
    worden getekend, gaten overgeslagen, punten als stip, scrap-shapes als een
    blauw verticaal tickje (de echte SHX-vorm wordt niet getekend, wel de plek) en
    ingebedde tekst-elementen (bv. ["VS",...]) als die tekst op de lijn.

    `name` wordt gebruikt voor lijntypes met een LEGE autocaddef: 'CONTINUOUS' ->
    doorgetrokken lijn; een vervallen continue (naam begint met 'V-' en bevat
    'CONTINUOUS', bv. V-CONTINUOUS-SO) -> doorgetrokken lijn met verwijderen-scraps.
    Herbruikbaar in elke tabel met lijntypes."""
    y = height / 2.0
    nm = (name or "").strip().upper()
    elems = _parse_autocaddef(autocaddef)
    line_len = sum(e[1] for e in elems if e[0] in ("dash", "gap"))
    BLACK, BLUE = "#1D1D1B", "#009DDB"
    parts = [f'<svg class="ltsvg" viewBox="0 0 {width} {height}" width="{width}" '
             f'height="{height}" preserveAspectRatio="none" role="img" '
             f'aria-label="lijnvoorbeeld">']

    def _tick(x):
        return (f'<line x1="{x:.1f}" y1="{y-5:.1f}" x2="{x:.1f}" y2="{y+5:.1f}" '
                f'stroke="{BLUE}" stroke-width="1.2"/>')

    def _text(x, s):
        return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="9" fill="{BLACK}" '
                f'dominant-baseline="central" text-anchor="middle" '
                f'style="paint-order:stroke;stroke:#fff;stroke-width:2.5px">'
                f'{_esc(s)}</text>')

    if line_len <= 0:
        # geen streeppatroon -> doorgetrokken lijn
        parts.append(f'<line x1="0" y1="{y:.1f}" x2="{width}" y2="{y:.1f}" '
                     f'stroke="{BLACK}" stroke-width="1.4"/>')
        if "CONTINUOUS" in nm and nm.startswith("V-"):
            # vervallen continue lijn: doorgetrokken met verwijderen-scraps
            step = 34
            xx = step / 2
            while xx < width:
                parts.append(_tick(xx))
                xx += step
        else:
            # eventuele losse tekst/shape-elementen die wél in de def staan
            xx = 10
            for e in elems:
                if e[0] == "shape":
                    parts.append(_tick(xx)); xx += 24
                elif e[0] == "text":
                    parts.append(_text(xx + 6, e[1])); xx += 24
    else:
        x = 0.0
        guard = 0
        while x < width and guard < 20000:
            for e in elems:
                guard += 1
                if x >= width:
                    break
                if e[0] == "dash":
                    x2 = min(x + e[1] * scale, width)
                    parts.append(f'<line x1="{x:.1f}" y1="{y:.1f}" x2="{x2:.1f}" '
                                 f'y2="{y:.1f}" stroke="{BLACK}" stroke-width="1.4"/>')
                    x += e[1] * scale
                elif e[0] == "gap":
                    x += e[1] * scale
                elif e[0] == "dot":
                    parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="1.4" '
                                 f'fill="{BLACK}"/>')
                elif e[0] == "shape":
                    parts.append(_tick(x))
                elif e[0] == "text":
                    parts.append(_text(x, e[1]))
    parts.append("</svg>")
    return "".join(parts)


def build_unieke_lijntypes_html(data, title: str = "Overzicht unieke lijntypes",
                                version: str = "") -> str:
    """Lijst van unieke lijntype-definities: per unieke `autocaddef` de lijntypes
    die die definitie delen (zie ot_compare.lijntype_autocaddef_groups). Groepen
    met meer dan één lijntype staan vooraan en zijn licht gemarkeerd."""
    groups = data.get("groups", []) if data else []
    unique = data.get("unique", len(groups))
    total_names = data.get("total_names", 0)

    all_codes = sorted({c for g in groups for c in g.get("codes", [])})
    options = '<option value="">(alle hoofdgroepen)</option>' + "".join(
        f'<option value="{_esc(c)}">{_esc(c)}</option>' for c in all_codes)

    rows = []
    row_codes = []
    for g in groups:
        codes = g.get("codes", [])
        row_codes.append(codes)
        ad = g.get("autocaddef", "")
        names = g.get("names", [])
        # Bij een lege autocaddef is de groep per naam gesplitst -> gebruik die
        # naam voor het juiste voorbeeld (CONTINUOUS vs. V-CONTINUOUS-SO).
        pname = names[0] if (not ad and names) else ""
        if ad:
            defcell = _esc(ad)
        elif "CONTINUOUS" in pname.upper() and pname.upper().startswith("V-"):
            defcell = ('<span class="lt-geen">doorgetrokken lijn met '
                       'verwijderen-scraps</span>')
        else:
            defcell = '<span class="lt-geen">doorgetrokken lijn</span>'
        cls = ' class="lt-multi"' if g.get("count", 0) > 1 else ""
        rows.append(
            f'<tr{cls}><td class="lt-cnt">{g.get("count", 0)}</td>'
            f'<td>{_esc(", ".join(names))}</td>'
            f'<td>{_esc(", ".join(codes))}</td>'
            f'<td class="lt-line">{lijntype_preview_svg(ad, name=pname)}</td>'
            f'<td class="lt-def">{defcell}</td></tr>')

    info = (f"{unique} unieke autocaddef-definitie(s) over {total_names} lijntype(s)"
            + (f" &middot; versie {_esc(version)}" if version else ""))
    note = ('<p class="vk-note">Lijntypes met exact dezelfde <code>autocaddef</code> '
            'zijn samengevoegd tot één regel. Groepen met meer dan één lijntype '
            '(zelfde definitie, verschillende naam) staan bovenaan.</p>')

    script = (
        "<script>\n"
        "var ltCodes = " + _json.dumps(row_codes) + ";\n"
        "$.fn.dataTable.ext.search.push(function(settings, data, dataIndex){\n"
        "  if(settings.nTable.id !== 'lt') return true;\n"
        "  var f = document.getElementById('ltHg').value;\n"
        "  if(!f) return true;\n"
        "  var c = ltCodes[dataIndex] || [];\n"
        "  return c.indexOf(f) !== -1;\n"
        "});\n"
        "$(function(){\n"
        "  var t = $('#lt').DataTable({ paging: false, scrollX: true,\n"
        "     scrollY: '70vh', scrollCollapse: true, order: [[0,'desc']],\n"
        "     language: { search: 'Zoek:', info: '_TOTAL_ definitie(s)',\n"
        "       infoFiltered: ' (gefilterd uit _MAX_)' } });\n"
        "  document.getElementById('ltHg').addEventListener('change', function(){ t.draw(); });\n"
        "});\n"
        "</script>\n")

    body = ('<p class="empty">Geen lijntypes gevonden.</p>' if not groups else
            '<div class="vk-filter"><label for="ltHg">Hoofdgroep:</label>'
            f'<select id="ltHg">{options}</select></div>\n'
            '<table id="lt" class="otab display" style="width:100%">\n'
            '<thead><tr><th>aantal</th><th>lijntypes</th><th>hoofdgroep</th>'
            '<th>lijn</th><th>autocaddef</th></tr></thead>\n<tbody>\n'
            + "\n".join(rows) + "\n</tbody></table>\n" + script)

    return (
        _shell_head(title, extra_style=_VK_STYLE + _LT_STYLE, cdn=True)
        + f'<div class="wrap">\n<p class="info">{info}</p>\n'
        + note + "\n" + body + "\n</div>\n"
        + _FOOTER
    )


def build_index_markdown(groups, general,
                         title: str = "NLCS publicatie-overzicht",
                         version: str = "", base_url: str = "",
                         checkmarks=None, expertcommissie=None,
                         mappingen=None) -> str:
    """Zelfde overzicht als build_index_html, maar als Markdown voor gebruik in
    GitHub-issues: één kop (##) per hoofdgroep met daaronder de links,
    gesplitst in Tabellen en Changelogs. base_url wordt aan het subpad geplakt
    (leeg -> alleen het relatieve subpad, wat in een issue niet klikbaar is).

    checkmarks : optioneel {code: {"errors": n}} — hoofdgroepen met een
    objectentabel-CSV krijgen ✅ (0 fouten) of ❌ (N fouten) achter de kop."""
    base = (base_url or "").strip()
    if base and not base.endswith("/"):
        base += "/"
    marks = checkmarks or {}

    def _mdesc(text: str) -> str:
        # markdown-linktekst veilig maken: [] en backslash escapen
        return (str(text).replace("\\", "\\\\")
                .replace("[", "\\[").replace("]", "\\]"))

    def _link(entry: dict) -> str:
        url = (base + entry["subpath"]) if base else entry["subpath"]
        return f'- [{_mdesc(entry["label"])}]({url})'

    def _section(heading: str, entries: list, mark=None, level: int = 2) -> list:
        suffix = ""
        if mark is not None:
            errs = mark.get("errors", 0)
            suffix = " ✅" if not errs else f" ❌ ({errs} fout(en))"
        out = [f"{'#' * level} {heading}{suffix}", ""]
        tabellen = [e for e in entries if e.get("kind") != "changelog"]
        changelogs = [e for e in entries if e.get("kind") == "changelog"]
        if tabellen:
            out.append("**Tabellen**")
            out += [_link(e) for e in tabellen]
            out.append("")
        if changelogs:
            out.append("**Changelogs**")
            out += [_link(e) for e in changelogs]
            out.append("")
        if not entries:
            out += ["_geen bestanden_", ""]
        return out

    maps = mappingen or []   # [(mapnaam, [entry, ...]), ...]
    n_maps = sum(len(e) for _f, e in maps)
    total = sum(len(e) for _c, e in groups) + len(general) + n_maps
    lines = [f"# {title}".rstrip(), ""]
    meta = f"{len(groups)} hoofdgroep(en) · {total} bestand(en)"
    if version:
        meta += f" · versie {version}"
    lines += [meta, ""]
    if base:
        lines += [f"Basis-URL: {base}", ""]

    obj_folders = {"RI-objectgericht", "VH-objectgericht"}
    obj_label = {"RI-objectgericht": "RI-Object", "VH-objectgericht": "VH-Object"}
    teken_maps = [(f, e) for f, e in maps if f not in obj_folders]
    obj_maps = [(f, e) for f, e in maps if f in obj_folders]

    # Secties met koppen, zoals in de HTML-pagina.
    if general or groups:
        lines += ["## NLCS Tekenstandaard", ""]
        if general:
            lines += _section("Voor alle hoofdgroepen", general, level=3)
        for code, entries in groups:
            lines += _section(code, entries, mark=marks.get(code), level=3)
    if teken_maps:
        lines += ["## Mappingen Tekenstandaard", ""]
        for folder, entries in teken_maps:
            lines += _section(folder, entries, level=3)
    if obj_maps:
        lines += ["## NLCS Objectgericht", "", "_In ontwikkeling_", ""]
        for folder, entries in obj_maps:
            lines += _section(obj_label.get(folder, folder), entries, level=3)

    experts = expertcommissie or []
    if experts:
        lines += ["## Voor de expertcommissie", ""]
        lines += [_link(e) for e in experts]
        lines += [""]

    if not groups and not general and not experts and not maps:
        lines += ["_Geen gepubliceerde bestanden gevonden voor deze versie._", ""]

    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------
# 4. Wees-.dwg's: bestanden zonder een regel in de symbolentabel
# ---------------------------------------------------------------------------
_ORPHAN_STYLE = """
    table.otab thead th { position: sticky; top: 0; z-index: 3; }
    table.otab tbody td { white-space: normal; }
    table.otab tbody tr:nth-child(even) td { background-color: #fafafa; }
    p.leeg { color: var(--dg-green); font-weight: 600; }
"""


def build_orphans_html(orphans, title: str, symbols_dir: str = "",
                       version_new: str = "") -> str:
    """Pagina met de .dwg-bestanden die bij GEEN enkele regel in de
    symbolentabellen horen.

    orphans : lijst (bestandsnaam, relatief pad t.o.v. de symbolenmap),
              alfabetisch op bestandsnaam."""
    src = (f" &middot; map: {_esc(symbols_dir)}" if symbols_dir else "")
    ver = (f" &middot; versie {_esc(version_new)}" if version_new else "")
    info = f"{len(orphans)} .dwg-bestand(en) zonder regel in de symbolentabellen{ver}{src}"

    if orphans:
        head = "<tr><th>#</th><th>bestand (.dwg)</th><th>pad in de map</th></tr>"
        body = "\n".join(
            f"<tr><td>{i}</td><td>{_esc(naam)}.dwg</td><td>{_esc(pad)}</td></tr>"
            for i, (naam, pad) in enumerate(orphans, start=1))
        table = ('<div class="tablescroll">\n<table class="otab">\n<thead>\n'
                 f"{head}\n</thead>\n<tbody>\n{body}\n</tbody>\n</table>\n</div>\n")
    else:
        table = ('<p class="leeg">Alle .dwg-bestanden in de map horen bij een '
                 'regel in de symbolentabellen.</p>\n')

    return (
        _shell_head(title, extra_style=_ORPHAN_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">{info}</p>\n'
        + table
        + "</div>\n"
        + _FOOTER
    )


def build_missing_dwg_html(missing, title: str, symbols_dir: str = "",
                           version_new: str = "") -> str:
    """Pagina met de regels in de symbolentabellen waarvoor GEEN .dwg-bestand in
    de map gevonden is — de omgekeerde controle van build_orphans_html
    (bestand zonder regel <-> regel zonder bestand).

    missing : lijst (symboolnaam, hoofdgroepcode), gesorteerd op hoofdgroep+naam."""
    src = (f" &middot; map: {_esc(symbols_dir)}" if symbols_dir else "")
    ver = (f" &middot; versie {_esc(version_new)}" if version_new else "")
    info = (f"{len(missing)} regel(s) in de symbolentabellen zonder "
            f".dwg-bestand{ver}{src}")

    if missing:
        head = ("<tr><th>#</th><th>symbool (regel)</th><th>hoofdgroep</th>"
                "<th>verwacht bestand</th></tr>")
        body = "\n".join(
            f"<tr><td>{i}</td><td>{_esc(naam)}</td><td>{_esc(code)}</td>"
            f"<td>{_esc(naam)}.dwg</td></tr>"
            for i, (naam, code) in enumerate(missing, start=1))
        table = ('<div class="tablescroll">\n<table class="otab">\n<thead>\n'
                 f"{head}\n</thead>\n<tbody>\n{body}\n</tbody>\n</table>\n</div>\n")
    else:
        table = ('<p class="leeg">Bij elke regel in de symbolentabellen is een '
                 '.dwg-bestand gevonden.</p>\n')

    return (
        _shell_head(title, extra_style=_ORPHAN_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">{info}</p>\n'
        + table
        + "</div>\n"
        + _FOOTER
    )


# ---------------------------------------------------------------------------
# 6. Controle-rapporten (ID-controle en Optie-fase-check) als HTML
# ---------------------------------------------------------------------------
_CHECK_STYLE = """
    .wrap { max-width: 1100px; }
    .card { background:#fff; border:1px solid var(--dg-grey); border-radius:8px;
            padding:16px 18px; margin-bottom:18px; box-shadow:0 1px 3px rgba(0,0,0,.05); }
    .card h2 { margin:0 0 8px; font-size:1.2rem; border-bottom:3px solid var(--dg-yellow);
               padding-bottom:6px; }
    .card h3 { margin:16px 0 6px; font-size:.98rem; color:var(--dg-ink); }
    .kpi { display:flex; gap:14px; flex-wrap:wrap; margin:10px 0 4px; }
    .kpi .box { background:#fafafa; border:1px solid var(--dg-grey); border-radius:6px;
                padding:6px 14px; font-size:.85rem; color:var(--dg-grey2); }
    .kpi .box b { display:block; font-size:1.3rem; font-weight:700; color:var(--dg-ink); }
    .kpi .box.free { border-color:var(--dg-green); background:#f0f8ef; }
    .kpi .box.free b { color:var(--dg-green); }
    .kpi .box.bad { border-color:var(--dg-red); background:#fdeff0; }
    .kpi .box.bad b { color:var(--dg-red); }
    .kpi .box.warn { border-color:#E0A800; background:#fff8e6; }
    .kpi .box.warn b { color:#8a6d00; }
    p.ok { color:var(--dg-green); font-weight:600; margin:8px 0; }
    p.warn { color:var(--dg-red); font-weight:700; margin:14px 0 4px; }
    p.skip { color:var(--dg-grey2); font-style:italic; }
    table.otab { width:100%; margin:4px 0 10px; }
    /* Bevroren kolomkoppen: blijven bovenaan staan bij verticaal scrollen. */
    table.otab thead th { position:sticky; top:0; z-index:3; }
    table.otab tbody td { white-space:normal; }
    table.otab tbody tr:nth-child(even) td { background:#fafafa; }
    td.num { text-align:right; font-family:Consolas,"Courier New",monospace;
             white-space:nowrap; }
    td.loc { color:var(--dg-grey2); white-space:nowrap; font-size:.8rem; }
    .is-was { font-family:Consolas,"Courier New",monospace; }
    .is-was .is { color:var(--dg-red); }
    .is-was .exp { color:var(--dg-green); font-weight:600; }
    ul.charlist { margin:6px 0 2px; padding-left:20px; columns:2; column-gap:28px; }
    ul.charlist li { margin:2px 0; font-size:.88rem; color:var(--dg-grey2);
                     break-inside:avoid; }
    ul.charlist li code { font-size:.9rem; }
"""


def _name_of(rec) -> str:
    """Mensleesbare naam voor een ID-record; valt terug op de URI."""
    return rec.get("name") or rec.get("uri") or "(geen naam)"


def _otab(head_cells: str, rows: list[str]) -> str:
    return ('<table class="otab"><thead><tr>' + head_cells
            + '</tr></thead><tbody>\n' + "\n".join(rows) + '\n</tbody></table>')


def build_id_report_html(sections, title: str = "ID-controle",
                         version_new: str = "", version_old: str = "") -> str:
    """Rapportpagina voor de ID-controle (tabblad 'ID's').

    sections : lijst dicts per soort met
        {"label", "id_col", "woord", "skipped"(bool), "res"(analyze_ids-dict|None)}.
    """
    cards = []
    for s in sections:
        label = s["label"]
        if s.get("skipped") or not s.get("res"):
            cards.append(
                f'<div class="card"><h2>{_esc(label)}</h2>'
                '<p class="skip">Overgeslagen: geen geldige map/bestand ingevuld '
                'bij ‘Locaties’.</p></div>')
            continue
        res = s["res"]
        id_col = s["id_col"]
        parts = [f'<div class="card"><h2>{_esc(label)}</h2>']
        ing = len(res["new"]) + len(res["old"])
        parts.append(
            '<div class="kpi">'
            f'<div class="box"><b>{ing}</b>ingelezen '
            f'({len(res["new"])} nieuw / {len(res["old"])} vorig)</div>'
            f'<div class="box"><b>{res["highest"]}</b>hoogste ID</div>'
            f'<div class="box free"><b>{res["next_free"]}</b>'
            'eerstvolgende vrije ID</div></div>')

        # Rijen zonder ID.
        bn = res["blanks_new"]
        bo = res["blanks_old"]
        if bn or bo:
            parts.append(f'<h3>Zonder {_esc(id_col)}: {len(bn) + len(bo)} '
                         f'({len(bn)} nieuw, {len(bo)} vorig)</h3>')
            rows = []
            for i, rec in enumerate(bn):
                rows.append(
                    f'<tr><td class="num">{res["next_free"] + i}</td>'
                    f'<td>{_esc(_name_of(rec))}</td><td>nieuw</td>'
                    f'<td class="loc">{_esc(rec["file"])} r{rec["row"]}</td></tr>')
            for rec in bo:
                rows.append(
                    '<tr><td class="num">—</td>'
                    f'<td>{_esc(_name_of(rec))}</td><td>vorig</td>'
                    f'<td class="loc">{_esc(rec["file"])} r{rec["row"]}</td></tr>')
            parts.append(_otab(
                '<th>voorgesteld ID</th><th>naam</th><th>publicatie</th>'
                '<th>bestand (rij)</th>', rows))
        else:
            parts.append(f'<p class="ok">✓ Elke rij heeft een {_esc(id_col)}.</p>')

        # Dubbele ID's.
        dups = res["duplicates"]
        if dups:
            parts.append(f'<p class="warn">⚠ {len(dups)} dubbel gebruikte '
                         'ID(’s)</p>')
            rows = []
            for d in dups:
                for rec in d["records"]:
                    rows.append(
                        f'<tr><td class="num">{_esc(d["id"])}</td>'
                        f'<td>{_esc(_name_of(rec))}</td>'
                        f'<td>{_esc(rec["source"])}</td>'
                        f'<td class="loc">{_esc(rec["file"])} r{rec["row"]}</td></tr>')
            parts.append(_otab(
                '<th>ID</th><th>naam</th><th>publicatie</th><th>bestand (rij)</th>',
                rows))
        else:
            parts.append('<p class="ok">✓ Geen dubbel gebruikte ID’s.</p>')

        # Verschillend ID voor dezelfde URI.
        mism = res["mismatches"]
        if mism:
            parts.append(f'<p class="warn">⚠ {len(mism)} met een verschillend '
                         'ID in de vorige en nieuwe publicatie</p>')
            rows = []
            for m in mism:
                naam = m.get("name") or m.get("uri") or "(geen naam)"
                rows.append(
                    f'<tr><td>{_esc(naam)}</td>'
                    f'<td class="num">{_esc(m["new_id"])}</td>'
                    f'<td class="num">{_esc(m["old_id"])}</td></tr>')
            parts.append(_otab('<th>naam</th><th>nieuw ID</th><th>vorig ID</th>', rows))
        else:
            parts.append('<p class="ok">✓ Elke URI heeft in beide publicaties '
                         'hetzelfde ID.</p>')

        # Niet-gehele ID's.
        nonint = res["noninteger"]
        if nonint:
            parts.append(f'<h3>Niet-gehele ID’s genegeerd: {len(nonint)}</h3>')
            rows = [
                f'<tr><td class="num">{_esc(rec["id"])}</td>'
                f'<td>{_esc(_name_of(rec))}</td><td>{_esc(rec["source"])}</td>'
                f'<td class="loc">{_esc(rec["file"])} r{rec["row"]}</td></tr>'
                for rec in nonint]
            parts.append(_otab(
                '<th>ID</th><th>naam</th><th>publicatie</th><th>bestand (rij)</th>',
                rows))
        parts.append('</div>')
        cards.append("\n".join(parts))

    ver = ""
    if version_new or version_old:
        ver = f" &middot; {_esc(version_old or '?')} &rarr; {_esc(version_new or '?')}"
    info = f"Controle van de ID-nummers per soort{ver}"
    body = "\n".join(cards) if cards else '<p class="info">Geen bronnen.</p>'
    return (
        _shell_head(title, extra_style=_CHECK_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">{info}</p>\n{body}\n</div>\n'
        + _FOOTER
    )


def build_fase_optie_html(sections, title: str = "Optie-fase-check",
                          version_new: str = "") -> str:
    """Rapportpagina voor de optie-fase-check (tabblad 'Optie-fase-check').

    sections : lijst dicts per soort met
        {"label", "skipped"(bool), "violations"(lijst check_fase_optie-dicts)}.
    """
    cards = []
    total = 0
    for s in sections:
        label = s["label"]
        if s.get("skipped"):
            cards.append(
                f'<div class="card"><h2>{_esc(label)}</h2>'
                '<p class="skip">Overgeslagen: geen geldige map/bestand ingevuld '
                'bij ‘Locaties’.</p></div>')
            continue
        viol = s.get("violations") or []
        total += len(viol)
        parts = [f'<div class="card"><h2>{_esc(label)}</h2>']
        if not viol:
            parts.append('<p class="ok">✓ Alle ‘fase’ en '
                         '‘optie’ kloppen met de naam.</p>')
        else:
            fase = [v for v in viol if v["kind"] == "fase"]
            optie = [v for v in viol if v["kind"] == "optie"]
            for titel, items, col in (("FASE-afwijkingen", fase, "fase"),
                                      ("OPTIE-afwijkingen", optie, "optie")):
                if not items:
                    continue
                parts.append(f'<p class="warn">⚠ {titel}: {len(items)}</p>')
                rows = []
                for v in items:
                    got = v["got"] or "(leeg)"
                    exp = v["expected"] or "(leeg)"
                    rows.append(
                        f'<tr><td>{_esc(v["name"])}</td>'
                        f'<td class="is-was"><span class="is">{_esc(got)}</span> '
                        f'&rarr; <span class="exp">{_esc(exp)}</span></td>'
                        f'<td class="loc">{_esc(v["file"])} r{v["row"]}</td></tr>')
                parts.append(_otab(
                    f'<th>naam</th><th>{_esc(col)} (is &rarr; verwacht)</th>'
                    '<th>bestand (rij)</th>', rows))
        parts.append('</div>')
        cards.append("\n".join(parts))

    ver = f" &middot; versie {_esc(version_new)}" if version_new else ""
    info = f"{total} afwijking(en) in totaal{ver}"
    body = "\n".join(cards) if cards else '<p class="info">Geen bronnen.</p>'
    return (
        _shell_head(title, extra_style=_CHECK_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">{info}</p>\n{body}\n</div>\n'
        + _FOOTER
    )


# ---------------------------------------------------------------------------
# 7. Objectenboom (hiërarchie-controle)
# ---------------------------------------------------------------------------

# Kleuren per diepte-laag (root = laag 0). Herhaalt zich cyclisch bij >8 lagen.
_TREE_LAYER_COLORS = [
    "#009DDB", "#3FA534", "#E8A200", "#9B59B6",
    "#E67E22", "#16A085", "#C0392B", "#2C3E50",
]

_TREECHECK_STYLE = """
    .wrap { max-width: 1100px; }
    .card { background:#fff; border:1px solid var(--dg-grey); border-radius:8px;
            padding:16px 18px; margin-bottom:18px; box-shadow:0 1px 3px rgba(0,0,0,.05); }
    .card h2 { margin:0 0 8px; font-size:1.2rem; border-bottom:3px solid var(--dg-yellow);
               padding-bottom:6px; }
    .kpi { display:flex; gap:14px; flex-wrap:wrap; margin:10px 0 4px; }
    .kpi .box { background:#fafafa; border:1px solid var(--dg-grey); border-radius:6px;
                padding:6px 14px; font-size:.85rem; color:var(--dg-grey2); }
    .kpi .box b { display:block; font-size:1.3rem; font-weight:700; color:var(--dg-ink); }
    .kpi .box.bad { border-color:var(--dg-red); background:#fdeff0; }
    .kpi .box.bad b { color:var(--dg-red); }
    .kpi .box.warn { border-color:#E0A800; background:#fff8e6; }
    .kpi .box.warn b { color:#8a6d00; }
    p.ok { color:var(--dg-green); font-weight:600; margin:8px 0; }
    p.warn { color:var(--dg-red); font-weight:700; margin:14px 0 6px; }
    .legend { display:flex; gap:10px; flex-wrap:wrap; margin:8px 0 4px;
              font-size:.8rem; color:var(--dg-grey2); }
    .legend span { display:inline-flex; align-items:center; gap:5px; }
    .legend i { width:14px; height:14px; border-radius:3px; display:inline-block; }
    table.errtab { width:100%; margin:6px 0 10px; }
    table.errtab tbody td { white-space:normal; }
    table.errtab tbody tr:nth-child(even) td { background:#fafafa; }
    td.tid { font-family:Consolas,"Courier New",monospace; white-space:nowrap;
             color:var(--dg-grey2); }
    .badge { display:inline-block; font-size:.72rem; font-weight:700;
             padding:1px 7px; border-radius:10px; color:#fff; white-space:nowrap; }
    .badge.count { background:var(--dg-red); }
    .badge.prefix { background:#9B59B6; }
    .badge.separator { background:#2980B9; }
    .badge.orphan { background:var(--dg-grey2); }
    .badge.root_multi { background:#E67E22; }
    .badge.subobjecten { background:#C0392B; }
    ul.tree, ul.tree ul { list-style:none; margin:0; padding-left:20px; }
    ul.tree { padding-left:2px; }
    ul.tree li { margin:2px 0; position:relative; }
    .node { display:inline-flex; align-items:center; gap:8px; padding:2px 10px;
            border-radius:4px; border-left:4px solid var(--dg-grey);
            background:#fff; font-size:.9rem; }
    .node .nm { font-weight:600; }
    .node .cnt { font-size:.72rem; color:var(--dg-grey2);
                 font-family:Consolas,"Courier New",monospace; }
    .node.err { outline:2px solid var(--dg-red); background:#fdeff0; }
    details > summary { cursor:pointer; list-style:none; }
    details > summary::-webkit-details-marker { display:none; }
    details > summary .node::before { content:"▸ "; color:var(--dg-grey2); }
    details[open] > summary .node::before { content:"▾ "; }
    li.leaf .node { margin-left:0; }
"""


def _tree_node_html(nid: str, nodes: dict, err_ids: dict) -> str:
    """Render één knoop (recursief). `err_ids` : id -> lijst fouttypes."""
    nd = nodes[nid]
    color = _TREE_LAYER_COLORS[nd["depth"] % len(_TREE_LAYER_COLORS)]
    errs = err_ids.get(nid, [])
    cls = "node err" if errs else "node"
    badges = "".join(
        f'<span class="badge {t}">{_esc(t)}</span>' for t in errs)
    label = (f'<span class="{cls}" style="border-left-color:{color}">'
             f'<span class="nm">{_esc(nd["name"])}</span>'
             f'<span class="cnt">#{_esc(nd["id"])}</span>{badges}</span>')
    kids = nd["children"]
    if not kids:
        return f'<li class="leaf">{label}</li>'
    inner = "\n".join(_tree_node_html(c, nodes, err_ids) for c in kids)
    return (f'<li><details open><summary>{label}</summary>\n'
            f'<ul>{inner}</ul></details></li>')


def build_object_tree_html(result: dict, title: str = "Objectenboom",
                           version_new: str = "") -> str:
    """Rapportpagina voor de boomstructuur-controle van de objecten.

    `result` is de dict van ot_compare.check_object_tree. De boom wordt getoond
    met elke laag in een eigen kleur; foute knopen worden rood omrand met een
    label per fouttype. Boven de boom staat een samenvatting van de fouten (of
    de melding dat er geen fouten zijn)."""
    nodes = result.get("nodes", {})
    roots = result.get("roots", [])
    errors = result.get("errors", [])
    max_depth = result.get("max_depth", 0)

    err_ids: dict[str, list[str]] = {}
    for e in errors:
        err_ids.setdefault(e["id"], []).append(e["type"])

    ver = f" &middot; versie {_esc(version_new)}" if version_new else ""
    kpi = (
        '<div class="kpi">'
        f'<div class="box"><b>{result.get("count", 0)}</b>objecten</div>'
        f'<div class="box"><b>{len(roots)}</b>hoofdobjecten (roots)</div>'
        f'<div class="box"><b>{max_depth + 1 if nodes else 0}</b>lagen</div>'
        f'<div class="box {"bad" if errors else ""}"><b>{len(errors)}</b>'
        'fout(en)</div>'
        '</div>')

    # foutmelding / -tabel
    parts = [f'<div class="card"><h2>Controle</h2>{kpi}']
    _LABELS = {
        "count": "verkeerd aantal segmenten (geen +1 t.o.v. ouder)",
        "prefix": "naam is geen uitbreiding van de oudernaam",
        "separator": "scheidingsteken klopt niet (oudernaam niet exact vooraan)",
        "orphan": "bovenliggend id onbekend",
        "root_multi": "hoofdobject met meer dan één segment",
        "subobjecten": "meer dan 5 subobjecten in de laagnaam",
    }
    if not errors:
        parts.append('<p class="ok">✓ Geen fouten gevonden: elk onderliggend '
                     'object heeft precies één segment meer dan zijn '
                     'bovenliggende object.</p>')
    else:
        parts.append(f'<p class="warn">⚠ {len(errors)} fout(en) gevonden:</p>')
        rows = []
        for e in errors:
            det = _esc(e.get("detail", ""))
            par = (f'{_esc(e["parent_name"])} <span class="tid">#{_esc(e["parent"])}</span>'
                   if e.get("parent") else '<span class="tid">—</span>')
            rows.append(
                f'<tr><td><span class="badge {e["type"]}">{_esc(e["type"])}</span></td>'
                f'<td>{_esc(e["name"])} <span class="tid">#{_esc(e["id"])}</span></td>'
                f'<td>{par}</td><td>{det}</td></tr>')
        parts.append('<table class="errtab"><thead><tr><th>type</th>'
                     '<th>object</th><th>bovenliggend</th><th>toelichting</th>'
                     '</tr></thead><tbody>\n' + "\n".join(rows)
                     + '\n</tbody></table>')
        # legenda fouttypes
        parts.append('<div class="legend">' + "".join(
            f'<span><i style="background:'
            + {"count": "var(--dg-red)", "prefix": "#9B59B6",
               "separator": "#2980B9",
               "orphan": "var(--dg-grey2)", "root_multi": "#E67E22",
               "subobjecten": "#C0392B"}[t]
            + f'"></i>{_esc(t)} — {_esc(lbl)}</span>'
            for t, lbl in _LABELS.items()) + '</div>')
    parts.append('</div>')

    # kleurlegenda per laag
    n_layers = (max_depth + 1) if nodes else 0
    legend_layers = "".join(
        f'<span><i style="background:{_TREE_LAYER_COLORS[d % len(_TREE_LAYER_COLORS)]}">'
        f'</i>laag {d}</span>' for d in range(n_layers))

    # de boom zelf
    tree_items = "\n".join(_tree_node_html(r, nodes, err_ids) for r in roots)
    tree = (f'<div class="card"><h2>Boomstructuur</h2>'
            f'<div class="legend">{legend_layers}</div>'
            f'<ul class="tree">\n{tree_items}\n</ul></div>')

    body = "\n".join(parts) + "\n" + tree
    return (
        _shell_head(title, extra_style=_TREECHECK_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">Boomstructuur-controle{ver}</p>\n'
        + body + '\n</div>\n'
        + _FOOTER
    )


# ---------------------------------------------------------------------------
# 8. Lijntype-gebruik (worden bestaande lijntypes in de objecten gebruikt?)
# ---------------------------------------------------------------------------

def build_lijntype_usage_html(result: dict, title: str = "Lijntype-gebruik",
                              version_new: str = "") -> str:
    """Rapportpagina voor de lijntype-gebruik-controle.

    `result` is de dict van ot_compare.check_lijntype_usage. Toont welke
    bestaande lijntypes NIET in de objectentabel worden gebruikt (hoofdvraag) en,
    als tweede controle, objecten die naar een niet-bestaand lijntype verwijzen."""
    lijn_total = result.get("lijn_total", 0)
    used = result.get("used", [])
    unused = result.get("unused", [])
    variant = result.get("unused_variant", [])

    ver = f" &middot; versie {_esc(version_new)}" if version_new else ""
    kpi = (
        '<div class="kpi">'
        f'<div class="box"><b>{lijn_total}</b>lijntypes</div>'
        f'<div class="box"><b>{len(used)}</b>gebruikt in objecten</div>'
        f'<div class="box {"bad" if unused else "free"}"><b>{len(unused)}</b>'
        'niet gebruikt (fout)</div>'
        f'<div class="box {"warn" if variant else "free"}"><b>{len(variant)}</b>'
        'variant (waarschuwing)</div>'
        '</div>')

    # ongebruikte lijntypes (de hoofdvraag)
    c1 = ['<div class="card"><h2>Lijntypes niet gebruikt in de objectentabel</h2>',
          kpi]
    if not unused:
        c1.append('<p class="ok">✓ Elk lijntype wordt in de objectentabel '
                  'gebruikt (verwijzing op naam via lt_b/lt_n/lt_v/lt_t).</p>')
    else:
        c1.append(f'<p class="warn">✗ {len(unused)} <b>fout(en)</b>: lijntype(s) '
                  'bestaan wel maar worden nergens in de objecten gebruikt:</p>')
        rows = [
            f'<tr><td>{_esc(u["name"])}</td>'
            f'<td>{_esc(u.get("hoofdgroep", ""))}</td>'
            f'<td class="loc">{_esc(u.get("file", ""))}</td></tr>'
            for u in unused]
        c1.append(_otab('<th>lijntype</th><th>hoofdgroep</th><th>bestand</th>',
                        rows))
    if variant:
        c1.append(f'<p class="warn">⚠ Waarschuwing: {len(variant)} niet-gebruikt(e) '
                  "lijntype(s) met 'VARIANT' in de naam. Dit zijn bewust toegestane "
                  'varianten en tellen niet als fout:</p>')
        vrows = [
            f'<tr><td>{_esc(u["name"])}</td>'
            f'<td>{_esc(u.get("hoofdgroep", ""))}</td>'
            f'<td class="loc">{_esc(u.get("file", ""))}</td></tr>'
            for u in variant]
        c1.append(_otab('<th>lijntype</th><th>hoofdgroep</th><th>bestand</th>',
                        vrows))
    c1.append('</div>')

    body = "\n".join(c1)
    return (
        _shell_head(title, extra_style=_CHECK_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">Lijntype-gebruik-controle{ver}</p>\n'
        + body + '\n</div>\n'
        + _FOOTER
    )


def _searchterm_card(section: dict) -> str:
    """Eén kaart voor een soort (symbolen of arceringen)."""
    label = section.get("label", "")
    obj_col = section.get("obj_col", "")
    total = section.get("total", 0)
    found = section.get("found", 0)
    term_count = section.get("term_count", 0)
    not_found = section.get("not_found", [])

    kpi = (
        '<div class="kpi">'
        f'<div class="box"><b>{total}</b>{_esc(label)}</div>'
        f'<div class="box"><b>{found}</b>gevonden via zoekterm</div>'
        f'<div class="box {"bad" if not_found else "free"}"><b>{len(not_found)}</b>'
        'niet gevonden</div>'
        '</div>')

    c = [f'<div class="card"><h2>{_esc(label.capitalize())} zonder zoekterm-treffer</h2>',
         f'<p class="info">Zoekterm = <code>{_esc(obj_col)}</code>-waarde uit de '
         f'objectentabel ({term_count} unieke termen); een naam telt als '
         '“gevonden” als zo’n term als tekst in de naam voorkomt.</p>',
         kpi]
    if not not_found:
        c.append('<p class="ok">✓ Elke naam bevat een zoekterm uit de '
                 'objectentabel.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(not_found)} naam/namen worden via geen '
                 'enkele zoekterm gevonden:</p>')
        rows = [
            f'<tr><td>{_esc(d["name"])}</td>'
            f'<td class="loc">{_esc(d.get("file", ""))}</td></tr>'
            for d in not_found]
        c.append(_otab('<th>naam</th><th>bestand</th>', rows))
    c.append('</div>')
    return "\n".join(c)


def build_searchterm_html(sections: list, title: str = "Zoekterm-controle",
                          version_new: str = "") -> str:
    """Rapportpagina voor de zoekterm-controle van symbolen en arceringen.

    `sections` is een lijst dicts met o.a. label, obj_col, total, found,
    term_count, not_found (uit ot_compare.check_searchterm_coverage, aangevuld
    met label/obj_col)."""
    ver = f" &middot; versie {_esc(version_new)}" if version_new else ""
    body = "\n".join(_searchterm_card(s) for s in sections)
    return (
        _shell_head(title, extra_style=_CHECK_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">Zoekterm-controle{ver}</p>\n'
        + body + '\n</div>\n'
        + _FOOTER
    )


def _searchterm_min_card(section: dict) -> str:
    """Eén kaart voor een soort: zoektermen die géén symbool/arcering vinden."""
    label = section.get("label", "")
    obj_col = section.get("obj_col", "")
    total = section.get("total", 0)
    name_count = section.get("name_count", 0)
    ok = section.get("ok", 0)
    empty = section.get("empty", [])

    kpi = (
        '<div class="kpi">'
        f'<div class="box"><b>{total}</b>zoektermen ({_esc(obj_col)})</div>'
        f'<div class="box"><b>{ok}</b>met &ge;1 {_esc(label[:-1] if label.endswith("en") else label)}</div>'
        f'<div class="box {"bad" if empty else "free"}"><b>{len(empty)}</b>'
        'zonder treffer</div>'
        '</div>')

    c = [f'<div class="card"><h2>Zoektermen zonder {_esc(label)}-treffer</h2>',
         f'<p class="info">Zoekterm = <code>{_esc(obj_col)}</code>-waarde uit de '
         f'objectentabel; elke zoekterm moet minstens één {_esc(label)} vinden '
         f'({name_count} {_esc(label)} doorzocht). Een {_esc(label)} telt als '
         '“gevonden” als de zoekterm als tekst in de naam voorkomt.</p>',
         kpi]
    if not empty:
        c.append(f'<p class="ok">✓ Elke zoekterm vindt minstens één '
                 f'{_esc(label)}.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(empty)} zoekterm(en) vinden geen enkele '
                 f'{_esc(label)}:</p>')
        rows = [
            f'<tr><td><code>{_esc(d["term"])}</code></td>'
            f'<td class="loc">{_esc(", ".join(d.get("files", [])))}</td></tr>'
            for d in empty]
        c.append(_otab('<th>zoekterm</th><th>objectbestand(en)</th>', rows))
    c.append('</div>')
    return "\n".join(c)


def build_searchterm_min_html(sections: list, title: str = "Zoekterm-treffers",
                              version_new: str = "") -> str:
    """Rapportpagina: vindt elke zoekterm (sobject/aobject uit de objectentabel)
    minstens één symbool/arcering? (minimaal 1 vereist).

    `sections` is een lijst dicts uit ot_compare.check_searchterm_min, aangevuld
    met label/obj_col."""
    ver = f" &middot; versie {_esc(version_new)}" if version_new else ""
    body = "\n".join(_searchterm_min_card(s) for s in sections)
    return (
        _shell_head(title, extra_style=_CHECK_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">Zoekterm-treffers (min. 1){ver}</p>\n'
        + body + '\n</div>\n'
        + _FOOTER
    )


def build_fase_visualisatie_html(result: dict,
                                 title: str = "Fase-visualisatie",
                                 version_new: str = "") -> str:
    """Rapportpagina voor de fase-visualisatie-controle.

    `result` is de dict van ot_compare.check_fase_visualisatie. Toont welke
    objecten voor een verwachte fase (Bestaand/Nieuw/Vervallen/Tijdelijk) geen
    visualisatie hebben, en — als tweede controle — de alleen-B-hoofdgroepen
    (AL/ZZ) die tóch een N/V/T-visualisatie hebben."""
    total = result.get("total", 0)
    ok = result.get("ok", 0)
    missing = result.get("missing", [])
    unexpected = result.get("unexpected", [])

    ver = f" &middot; versie {_esc(version_new)}" if version_new else ""
    kpi = (
        '<div class="kpi">'
        f'<div class="box"><b>{total}</b>objecten</div>'
        f'<div class="box {"free" if ok == total else ""}"><b>{ok}</b>volledig</div>'
        f'<div class="box {"bad" if missing else "free"}"><b>{len(missing)}</b>'
        'fase ontbreekt</div>'
        '</div>')

    # hoofdvraag: objecten met een ontbrekende verwachte fase
    c1 = ['<div class="card"><h2>Objecten zonder visualisatie voor een fase</h2>',
          '<p class="info">Verwacht zijn de fasen Bestaand, Nieuw, Vervallen en '
          'Tijdelijk; de hoofdgroepen AL en ZZ hebben alleen een visualisatie voor '
          'de bestaande situatie (fase B). Een object heeft een visualisatie voor '
          'een fase als <b>alle</b> bijbehorende velden '
          '(lw/kl*/lt) gevuld zijn.</p>',
          kpi]
    if not missing:
        c1.append('<p class="ok">✓ Elk object heeft voor alle verwachte fasen '
                  'een visualisatie.</p>')
    else:
        c1.append(f'<p class="warn">⚠ {len(missing)} object(en) missen een '
                  'visualisatie voor een verwachte fase:</p>')
        rows = [
            f'<tr><td>{_esc(m["name"])}</td>'
            f'<td>{_esc(m.get("hoofdgroep", ""))}</td>'
            f'<td>{_esc(", ".join(m.get("missing", [])))}</td>'
            f'<td class="loc">{_esc(m.get("file", ""))}</td></tr>'
            for m in missing]
        c1.append(_otab('<th>object</th><th>hoofdgroep</th>'
                        '<th>onvolledige/ontbrekende fase(n)</th><th>bestand</th>',
                        rows))
    c1.append('</div>')

    # tweede controle: alleen-B-hoofdgroep met onverwachte N/V/T-visualisatie
    # (ZZ is vrijgesteld — mag bewust extra fasen dragen; alleen AL telt hier)
    c2 = ['<div class="card"><h2>Onverwachte fase-visualisatie (AL)</h2>',
          '<p class="info">AL hoort alleen een bestaande-situatie-'
          'visualisatie te hebben. Deze objecten hebben tóch een N/V/T-'
          'visualisatie. (ZZ is hiervan vrijgesteld.)</p>']
    if not unexpected:
        c2.append('<p class="ok">✓ Geen onverwachte fase-visualisaties.</p>')
    else:
        c2.append(f'<p class="warn">⚠ {len(unexpected)} object(en) met een '
                  'onverwachte fase-visualisatie:</p>')
        rows = [
            f'<tr><td>{_esc(u["name"])}</td>'
            f'<td>{_esc(u.get("hoofdgroep", ""))}</td>'
            f'<td>{_esc(", ".join(u.get("extra", [])))}</td>'
            f'<td class="loc">{_esc(u.get("file", ""))}</td></tr>'
            for u in unexpected]
        c2.append(_otab('<th>object</th><th>hoofdgroep</th>'
                        '<th>onverwachte fase(n)</th><th>bestand</th>', rows))
    c2.append('</div>')

    body = "\n".join(c1) + "\n" + "\n".join(c2)
    return (
        _shell_head(title, extra_style=_CHECK_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">Fase-visualisatie-controle{ver}</p>\n'
        + body + '\n</div>\n'
        + _FOOTER
    )


def _duplicate_names_card(section: dict) -> str:
    """Eén kaart voor een soort (objecten/symbolen/lijntypes/arceringen)."""
    label = section.get("label", "")
    name_col = section.get("name_col", "")
    total = section.get("total", 0)
    unique = section.get("unique", 0)
    duplicates = section.get("duplicates", [])

    kpi = (
        '<div class="kpi">'
        f'<div class="box"><b>{total}</b>{_esc(label)}</div>'
        f'<div class="box"><b>{unique}</b>unieke namen per hoofdgroep</div>'
        f'<div class="box {"bad" if duplicates else "free"}"><b>{len(duplicates)}</b>'
        'dubbele namen</div>'
        '</div>')

    c = [f'<div class="card"><h2>{_esc(label.capitalize())} met een dubbele naam</h2>',
         f'<p class="info">Naam = <code>{_esc(name_col)}</code>-kolom. Een dubbele '
         'naam is dezelfde naam die binnen één hoofdgroep (één bestand) meer dan '
         'eens voorkomt. Dezelfde naam in verschillende hoofdgroepen telt niet als '
         'dubbel.</p>',
         kpi]
    if not duplicates:
        c.append('<p class="ok">✓ Geen dubbele namen binnen een hoofdgroep.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(duplicates)} naam/namen komen binnen '
                 'dezelfde hoofdgroep meer dan eens voor:</p>')
        rows = [
            f'<tr><td>{_esc(d["name"])}</td>'
            f'<td class="loc">{_esc(d.get("file", ""))}</td>'
            f'<td>{d.get("count", 0)}&times;</td>'
            f'<td class="loc">{_esc(", ".join(str(r) for r in d.get("rows", [])))}</td>'
            '</tr>'
            for d in duplicates]
        c.append(_otab('<th>naam</th><th>bestand</th><th>aantal</th>'
                       '<th>rij(en)</th>', rows))
    c.append('</div>')
    return "\n".join(c)


def build_duplicate_names_html(sections: list, title: str = "Dubbele namen",
                               version_new: str = "") -> str:
    """Rapportpagina voor de dubbele-namen-controle (identieke namen binnen een
    hoofdgroep) van objecten, symbolen, lijntypes en arceringen.

    `sections` is een lijst dicts uit ot_compare.check_duplicate_names, aangevuld
    met label/name_col."""
    ver = f" &middot; versie {_esc(version_new)}" if version_new else ""
    body = "\n".join(_duplicate_names_card(s) for s in sections)
    return (
        _shell_head(title, extra_style=_CHECK_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">Dubbele-namen-controle{ver}</p>\n'
        + body + '\n</div>\n'
        + _FOOTER
    )


def _special_chars_card(section: dict) -> str:
    """Eén kaart voor een soort (objecten/symbolen/lijntypes/arceringen)."""
    label = section.get("label", "")
    name_col = section.get("name_col", "")
    total = section.get("total", 0)
    ok = section.get("ok", 0)
    violations = section.get("violations", [])
    hg_exc = section.get("hg_exception", [])
    lowercase = section.get("lowercase", [])

    kpi = (
        '<div class="kpi">'
        f'<div class="box"><b>{total}</b>{_esc(label)}</div>'
        f'<div class="box {"free" if ok == total else ""}"><b>{ok}</b>zonder verboden teken</div>'
        f'<div class="box {"bad" if violations else "free"}"><b>{len(violations)}</b>'
        'met verboden teken</div>'
        '</div>')

    c = [f'<div class="card"><h2>{_esc(label.capitalize())} met een niet-toegestaan teken</h2>',
         f'<p class="info">Naam = <code>{_esc(name_col)}</code>-kolom. Spaties, de '
         'punt (decimaalteken), <code>-</code> en <code>_</code> zijn toegestaan; '
         'de tekens hieronder niet.</p>',
         kpi]
    if not violations:
        c.append('<p class="ok">✓ Geen niet-toegestane tekens gevonden.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(violations)} naam/namen bevatten een '
                 'niet-toegestaan teken:</p>')
        rows = []
        for d in violations:
            chars = " ".join(f'<code>{_esc(ch)}</code>' for ch in d.get("chars", []))
            rows.append(
                f'<tr><td>{_esc(d["name"])}</td>'
                f'<td>{chars}</td>'
                f'<td class="loc">{_esc(d.get("file", ""))} r{d.get("row", "")}</td>'
                '</tr>')
        c.append(_otab('<th>naam</th><th>verboden teken(s)</th><th>bestand</th>',
                       rows))
    # waarschuwing: per-hoofdgroep toegestane tekens (bv. ZZ-()-labels), geen fout
    if hg_exc:
        c.append(f'<p class="info">Waarschuwing: {len(hg_exc)} naam/namen met een '
                 'per-hoofdgroep <b>toegestaan</b> teken (bv. de ZZ-stramien-/'
                 'maatlabels <code>(M)</code>, <code>(T1.8)</code>, …) — bewuste '
                 'uitzondering, geen fout:</p>')
        rows = [
            f'<tr><td>{_esc(d["name"])}</td>'
            f'<td>' + " ".join(f'<code>{_esc(ch)}</code>'
                               for ch in d.get("chars", [])) + '</td>'
            f'<td class="loc">{_esc(d.get("file", ""))} r{d.get("row", "")}</td></tr>'
            for d in hg_exc]
        c.append(_otab('<th>naam</th><th>toegestaan teken(s)</th><th>bestand</th>',
                       rows))
    # informatief: namen met kleine letters (geen fout)
    if lowercase:
        c.append(f'<p class="info">Ter info: {len(lowercase)} naam/namen bevatten '
                 'een kleine letter. Dat is toegestaan voor eenheden '
                 '(<code>mm</code>/<code>Mm</code>) en elementsymbolen '
                 '(<code>Cu</code>) — controleer of het hier bewust is:</p>')
        rows = [
            f'<tr><td>{_esc(d["name"])}</td>'
            f'<td class="loc">{_esc(d.get("file", ""))} r{d.get("row", "")}</td></tr>'
            for d in lowercase]
        c.append(_otab('<th>naam</th><th>bestand</th>', rows))
    c.append('</div>')
    return "\n".join(c)


def build_special_chars_html(sections: list, title: str = "Speciale tekens",
                             forbidden: dict = None, version_new: str = "") -> str:
    """Rapportpagina voor de controle op niet-toegestane tekens in namen van
    objecten, symbolen, lijntypes en arceringen.

    `sections` = lijst dicts uit ot_compare.check_special_chars, aangevuld met
    label/name_col. `forbidden` = de tekenset-met-reden (FORBIDDEN_NAME_CHARS)
    voor de legenda bovenaan."""
    ver = f" &middot; versie {_esc(version_new)}" if version_new else ""
    legend = ""
    if forbidden:
        items = "".join(
            f'<li><code>{_esc(ch)}</code> — {_esc(reason)}</li>'
            for ch, reason in forbidden.items())
        legend = ('<div class="card"><h2>Niet-toegestane tekens</h2>'
                  '<p class="info">Deze tekens werken technisch niet in CAD-laag- '
                  'of symboolnamen (AutoCAD, MicroStation) of breken LISP-tools. '
                  'De lijst is mogelijk niet volledig — check bij twijfel bij de '
                  'NLCS-expertcommissie.</p>'
                  f'<ul class="charlist">{items}</ul></div>')
    body = "\n".join(_special_chars_card(s) for s in sections)
    return (
        _shell_head(title, extra_style=_CHECK_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">Controle speciale tekens{ver}</p>\n'
        + legend + "\n" + body + '\n</div>\n'
        + _FOOTER
    )


def build_element_link_html(result: dict, title: str = "Element-koppeling",
                            version_new: str = "") -> str:
    """Rapportpagina voor de element ↔ sobject/aobject-koppelingscontrole.

    `result` is de dict van ot_compare.check_element_object_link. Toont de
    objecten waarbij het `element`-token (S/A) niet overeenkomt met de aan- of
    afwezigheid van `sobject`/`aobject`."""
    total = result.get("total", 0)
    ok = result.get("ok", 0)
    violations = result.get("violations", [])

    ver = f" &middot; versie {_esc(version_new)}" if version_new else ""
    kpi = (
        '<div class="kpi">'
        f'<div class="box"><b>{total}</b>objecten</div>'
        f'<div class="box {"free" if ok == total else ""}"><b>{ok}</b>correct</div>'
        f'<div class="box {"bad" if violations else "free"}"><b>{len(violations)}</b>'
        'afwijkend</div>'
        '</div>')

    c = ['<div class="card"><h2>Element ↔ sobject/aobject</h2>',
         '<p class="info">De kolom <code>element</code> bevat de tokens '
         '<code>S</code> (symbool) en/of <code>A</code> (arcering). Bevat '
         '<code>element</code> een <code>S</code>, dan moet <code>sobject</code> '
         'gevuld zijn — en omgekeerd; hetzelfde geldt voor <code>A</code> en '
         '<code>aobject</code>.</p>',
         kpi]
    if not violations:
        c.append('<p class="ok">✓ Elk object heeft een consistente '
                 'element-koppeling.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(violations)} object(en) met een '
                 'afwijkende koppeling:</p>')
        rows = [
            f'<tr><td>{_esc(v["name"])}</td>'
            f'<td>{_esc(v.get("element", ""))}</td>'
            f'<td>{_esc("; ".join(v.get("problems", [])))}</td>'
            f'<td class="loc">{_esc(v.get("file", ""))} r{v.get("row", "")}</td>'
            '</tr>'
            for v in violations]
        c.append(_otab('<th>object</th><th>element</th><th>probleem</th>'
                       '<th>bestand</th>', rows))
    c.append('</div>')

    return (
        _shell_head(title, extra_style=_CHECK_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">Element-koppelingscontrole{ver}</p>\n'
        + "\n".join(c) + '\n</div>\n'
        + _FOOTER
    )


def build_arcering_verklaring_html(result: dict, title: str = "Verklaring",
                                   version_new: str = "") -> str:
    """Rapportpagina voor de arcering-verklaringcontrole.

    `result` is de dict van ot_compare.check_arcering_verklaring. Toont de
    arceringen zonder gevulde `vrkl_lang` (verklaring lang)."""
    total = result.get("total", 0)
    ok = result.get("ok", 0)
    missing = result.get("missing", [])

    ver = f" &middot; versie {_esc(version_new)}" if version_new else ""
    kpi = (
        '<div class="kpi">'
        f'<div class="box"><b>{total}</b>arceringen</div>'
        f'<div class="box {"free" if ok == total else ""}"><b>{ok}</b>'
        'met verklaring</div>'
        f'<div class="box {"bad" if missing else "free"}"><b>{len(missing)}</b>'
        'zonder verklaring</div>'
        '</div>')

    c = ['<div class="card"><h2>Arceringen zonder verklaring</h2>',
         '<p class="info">Elke arcering moet een (lange) verklaring hebben in de '
         'kolom <code>vrkl_lang</code>; deze tekst verschijnt in de legenda/'
         'verklaring.</p>',
         kpi]
    if not missing:
        c.append('<p class="ok">✓ Elke arcering heeft een verklaring.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(missing)} arcering(en) zonder '
                 'verklaring:</p>')
        rows = [
            f'<tr><td>{_esc(m["name"])}</td>'
            f'<td class="loc">{_esc(m.get("file", ""))} r{m.get("row", "")}</td>'
            '</tr>'
            for m in missing]
        c.append(_otab('<th>arcering</th><th>bestand</th>', rows))
    c.append('</div>')

    return (
        _shell_head(title, extra_style=_CHECK_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">Verklaringcontrole arceringen{ver}</p>\n'
        + "\n".join(c) + '\n</div>\n'
        + _FOOTER
    )


def build_lijntype_autocaddef_html(result: dict, title: str = "AutoCAD-definitie",
                                   version_new: str = "") -> str:
    """Rapportpagina voor de lijntype-autocaddef-controle.

    `result` is de dict van ot_compare.check_lijntype_autocaddef. Toont de
    lijntypes zonder gevulde `autocaddef` (AutoCAD-definitiestring)."""
    total = result.get("total", 0)
    ok = result.get("ok", 0)
    missing = result.get("missing", [])

    ver = f" &middot; versie {_esc(version_new)}" if version_new else ""
    kpi = (
        '<div class="kpi">'
        f'<div class="box"><b>{total}</b>lijntypes</div>'
        f'<div class="box {"free" if ok == total else ""}"><b>{ok}</b>'
        'met definitie</div>'
        f'<div class="box {"bad" if missing else "free"}"><b>{len(missing)}</b>'
        'zonder definitie</div>'
        '</div>')

    c = ['<div class="card"><h2>Lijntypes zonder AutoCAD-definitie</h2>',
         '<p class="info">Elk lijntype moet een AutoCAD-definitie hebben in de '
         'kolom <code>autocaddef</code> (bijv. <code>A,4,-.8,.8,-.8</code>). De '
         'generieke lijnen <code>CONTINUOUS</code> en <code>V-CONTINUOUS-SO</code> '
         'worden overgeslagen — die hebben bewust geen definitiestring.</p>',
         kpi]
    if not missing:
        c.append('<p class="ok">✓ Elk lijntype heeft een AutoCAD-definitie.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(missing)} lijntype(s) zonder '
                 'definitie:</p>')
        rows = [
            f'<tr><td>{_esc(m["name"])}</td>'
            f'<td class="loc">{_esc(m.get("file", ""))} r{m.get("row", "")}</td>'
            '</tr>'
            for m in missing]
        c.append(_otab('<th>lijntype</th><th>bestand</th>', rows))
    c.append('</div>')

    return (
        _shell_head(title, extra_style=_CHECK_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">AutoCAD-definitiecontrole lijntypes{ver}</p>\n'
        + "\n".join(c) + '\n</div>\n'
        + _FOOTER
    )


# ---------------------------------------------------------------------------
# Gecombineerd controle-rapport ('Controles'): alle kwaliteitscontroles in één
# HTML, ingedeeld PER TABEL in de volgorde van docs/managementmanual/2.md
# (Objecten -> Symbolen -> Arceringen -> Lijntypes). Elke findings-tabel krijgt
# een sorteerbare kolom 'hoofdgroep' vooraan (afgeleid uit de bestandsnaam).
# ---------------------------------------------------------------------------

_ALL_STYLE = """
    .wrap { max-width: 1180px; }
    h1.sect { font-size:1.5rem; margin:34px 0 4px; padding-bottom:6px;
              border-bottom:4px solid var(--dg-black); }
    h1.sect:first-of-type { margin-top:8px; }
    p.sectnote { color:var(--dg-grey2); margin:0 0 14px; font-size:.9rem; }
    .card { background:#fff; border:1px solid var(--dg-grey); border-radius:8px;
            padding:16px 18px; margin-bottom:16px; box-shadow:0 1px 3px rgba(0,0,0,.05); }
    .card h2 { margin:0 0 8px; font-size:1.12rem; border-bottom:3px solid var(--dg-yellow);
               padding-bottom:6px; }
    .card h3 { margin:14px 0 6px; font-size:.95rem; color:var(--dg-ink); }
    p.ctrldesc { margin:0 0 10px; font-size:.9rem; color:var(--dg-grey2);
                 border-left:3px solid var(--dg-grey); padding-left:10px; }
    p.ctrldesc code { background:#f3f3f3; padding:0 3px; border-radius:3px; }
    table.otab thead th { cursor:pointer; user-select:none;
                          position:sticky; top:0; z-index:3; }
    table.otab thead th:hover { background:#333; }
    td.hg { font-family:Consolas,"Courier New",monospace; font-weight:700;
            white-space:nowrap; color:var(--dg-ink); }
    .badge { display:inline-block; font-size:.72rem; font-weight:700;
             padding:1px 7px; border-radius:10px; color:#fff; white-space:nowrap; }
    .badge.count { background:var(--dg-red); } .badge.prefix { background:#9B59B6; }
    .badge.separator { background:#2980B9; } .badge.orphan { background:var(--dg-grey2); }
    .badge.root_multi { background:#E67E22; } .badge.subobjecten { background:#C0392B; }
    .toc { background:#fff; border:1px solid var(--dg-grey); border-radius:8px;
           padding:12px 18px; margin-bottom:18px; }
    .toc a { color:var(--dg-blue); text-decoration:none; margin-right:16px;
             font-weight:600; white-space:nowrap; }
    .toc a:hover { text-decoration:underline; }
    .toc a.warn-link { color:#8a6d00; }
    .hgnav { background:#fff; border:1px solid var(--dg-grey); border-radius:8px;
             padding:12px 18px; margin-bottom:18px; display:flex; flex-wrap:wrap;
             gap:8px; align-items:center; }
    .hgnav-lbl { font-weight:700; margin-right:6px; }
    .hgnav a { display:inline-flex; align-items:center; gap:6px;
               font-family:Consolas,"Courier New",monospace; font-weight:700;
               text-decoration:none; color:var(--dg-ink);
               background:#fff4f4; border:1px solid var(--dg-red);
               border-radius:6px; padding:2px 8px; white-space:nowrap; }
    .hgnav a:hover { background:var(--dg-red); color:#fff; }
    .hgnav a .n { font-family:inherit; font-size:.78rem; font-weight:700;
                  background:var(--dg-red); color:#fff; border-radius:9px;
                  padding:0 6px; }
    .hgnav a:hover .n { background:#fff; color:var(--dg-red); }
    /* Waarschuwings-variant (amberkleurig, spiegelt de fouten-nav). */
    .hgnav.warn a { background:#fff9e8; border-color:#d9a400; }
    .hgnav.warn a:hover { background:#d9a400; color:#fff; }
    .hgnav.warn a .n { background:#d9a400; color:#fff; }
    .hgnav.warn a:hover .n { background:#fff; color:#8a6d00; }
    .card.hgblock h2 { display:flex; align-items:baseline; gap:10px;
                       flex-wrap:wrap; }
    .card.hgblock .hgcount { font-size:.85rem; font-weight:600;
                             color:var(--dg-grey2); }
    .card.hgblock .toplink { margin-left:auto; font-size:.82rem; font-weight:600;
                             color:var(--dg-blue); text-decoration:none; }
    .card.hgblock .toplink:hover { text-decoration:underline; }
    .card.hgblock.warnblock { border-left:4px solid #d9a400; }
    .card.hgblock.warnblock .hgcount { color:#8a6d00; }
    td.loc { white-space:nowrap; color:var(--dg-grey2); }
"""

# Klein sorteerscript: klik op een kolomkop om die kolom te sorteren (numeriek
# waar mogelijk, anders alfabetisch NL). Werkt op elke table.otab, offline.
_ALL_SORT_JS = """
<script>
document.querySelectorAll('table.otab').forEach(function(tb){
  var body = tb.tBodies[0]; if(!body) return;
  tb.querySelectorAll('thead th').forEach(function(th, idx){
    th.addEventListener('click', function(){
      var rows = Array.prototype.slice.call(body.rows);
      var asc = th.getAttribute('data-asc') !== 'true';
      th.setAttribute('data-asc', asc);
      rows.sort(function(a, b){
        var x = (a.cells[idx] ? a.cells[idx].innerText : '').trim();
        var y = (b.cells[idx] ? b.cells[idx].innerText : '').trim();
        var nx = parseFloat(x.replace(',', '.')), ny = parseFloat(y.replace(',', '.'));
        if(!isNaN(nx) && !isNaN(ny)) return asc ? nx - ny : ny - nx;
        return asc ? x.localeCompare(y, 'nl') : y.localeCompare(x, 'nl');
      });
      rows.forEach(function(r){ body.appendChild(r); });
    });
  });
});
</script>
"""

_TREE_ERR_LABELS = {
    "count": "verkeerd aantal segmenten (geen +1 t.o.v. ouder)",
    "prefix": "naam is geen uitbreiding van de oudernaam",
    "separator": "scheidingsteken klopt niet (oudernaam niet exact vooraan)",
    "orphan": "bovenliggend id onbekend",
    "root_multi": "hoofdobject met meer dan één segment",
    "subobjecten": "meer dan 5 subobjecten in de laagnaam",
}


def _hg(file) -> str:
    """Hoofdgroep-code uit een bestandsnaam. Delegeert aan
    ot_compare.hoofdgroep_code zodat beide naamconventies kloppen
    ('objecten-5-2-AL.csv' én 'objecten-AL-5-2.csv' -> 'AL')."""
    from ot_compare import hoofdgroep_code
    return hoofdgroep_code(str(file or ""))


def _hgval(it: dict) -> str:
    """Hoofdgroep van een finding: het expliciete veld of afgeleid uit 'file'."""
    return it.get("hoofdgroep") or _hg(it.get("file", ""))


def _hg_table(head_inner: str, items: list, tdfns: list,
              hg_class: str = "hg") -> str:
    """Findings-tabel met een sorteerbare kolom 'hoofdgroep' vooraan.

    head_inner : de <th>-cellen NA de hoofdgroep-kolom.
    tdfns      : lijst functies item -> volledige <td>…</td>-cel.
    hg_class   : class op de hoofdgroep-cel. Standaard 'hg' (die telt mee als
                 foutregel in findings_by_hoofdgroep → publicatie-vinkje). Geef
                 'hg info' voor INFORMATIEVE tabellen (bijv. kleine-letter-
                 waarschuwingen) die géén fout zijn: de telling-regex matcht
                 alleen exact class=\"hg\", dus die regels tellen niet mee, terwijl
                 de CSS-opmaak (td.hg) én het sorteren behouden blijven."""
    rows = []
    for it in items:
        tds = "".join(fn(it) for fn in tdfns)
        rows.append(f'<tr><td class="{hg_class}">{_esc(_hgval(it))}</td>{tds}</tr>')
    return _otab('<th>hoofdgroep</th>' + head_inner, rows)


def _skip_card(title: str) -> str:
    return (f'<div class="card"><h2>{_esc(title)}</h2>'
            '<p class="skip">Overgeslagen: geen geldige map/bestand ingevuld '
            'bij ‘Locaties’.</p></div>')


# -- kaart per controle (compact, met hoofdgroep-kolom) ---------------------

def _c_object_tree(result) -> str:
    if not result:
        return _skip_card("Objectenboom")
    errors = result.get("errors", [])
    kpi = _kpi_boxes(
        (result.get("count", 0), "objecten", ""),
        (len(result.get("roots", [])), "hoofdobjecten", ""),
        (len(errors), "fout(en)", "bad" if errors else "free"))
    nodes = result.get("nodes", {})
    c = [f'<div class="card"><h2>Objectenboom (hiërarchie)</h2>{kpi}']
    if not errors:
        c.append('<p class="ok">✓ Elk onderliggend object heeft precies één '
                 'segment meer dan zijn bovenliggende object.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(errors)} fout(en):</p>')
        # De fout-dicts dragen zelf geen bestandsnaam; die zit op de knoop
        # (nodes[id]["file"]) — zo krijgt ook deze tabel een hoofdgroep-kolom.
        items = [dict(e, file=nodes.get(e.get("id"), {}).get("file", ""))
                 for e in errors]

        def _par(e):
            return (f'{_esc(e.get("parent_name",""))} #{_esc(e.get("parent",""))}'
                    if e.get("parent") else '—')

        c.append(_hg_table(
            '<th>type</th><th>object</th><th>bovenliggend</th>'
            '<th>toelichting</th>', items,
            [lambda e: f'<td><span class="badge {e["type"]}">{_esc(e["type"])}</span></td>',
             lambda e: f'<td>{_esc(e.get("name",""))} #{_esc(e.get("id",""))}</td>',
             lambda e: f'<td>{_par(e)}</td>',
             lambda e: f'<td>{_esc(e.get("detail",""))}</td>']))
        c.append('<div class="legend" style="font-size:.78rem;color:var(--dg-grey2)">'
                 + " · ".join(f'{_esc(t)}: {_esc(lbl)}'
                              for t, lbl in _TREE_ERR_LABELS.items()) + '</div>')
    c.append('</div>')
    return "\n".join(c)


def _c_fasevis(result) -> str:
    if not result:
        return _skip_card("Fase-visualisatie")
    missing = result.get("missing", [])
    unexpected = result.get("unexpected", [])
    kpi = _kpi_boxes(
        (result.get("total", 0), "objecten", ""),
        (result.get("ok", 0), "volledig", "free" if result.get("ok") == result.get("total") else ""),
        (len(missing), "fase ontbreekt", "bad" if missing else "free"))
    c = [f'<div class="card"><h2>Fase-visualisatie</h2>{kpi}']
    if not missing:
        c.append('<p class="ok">✓ Elk object heeft voor alle verwachte fasen een '
                 'visualisatie.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(missing)} object(en) missen een fase-'
                 'visualisatie:</p>')
        c.append(_hg_table(
            '<th>object</th><th>ontbrekende fase(n)</th>', missing,
            [lambda m: f'<td>{_esc(m.get("name",""))}</td>',
             lambda m: f'<td>{_esc(", ".join(m.get("missing", [])))}</td>']))
    if unexpected:
        c.append(f'<p class="warn">⚠ {len(unexpected)} object(en) met een '
                 'onverwachte N/V/T-visualisatie (AL):</p>')
        c.append(_hg_table(
            '<th>object</th><th>onverwachte fase(n)</th>', unexpected,
            [lambda u: f'<td>{_esc(u.get("name",""))}</td>',
             lambda u: f'<td>{_esc(", ".join(u.get("extra", [])))}</td>']))
    c.append('</div>')
    return "\n".join(c)


def _c_lineweight(result) -> str:
    if not result:
        return _skip_card("Lijndikte gevuld")
    missing = result.get("missing", [])
    total, ok = result.get("total", 0), result.get("ok", 0)
    kpi = _kpi_boxes(
        (total, "objecten", ""),
        (ok, "lijndikte compleet", "free" if ok == total else ""),
        (len(missing), "lijndikte ontbreekt", "bad" if missing else "free"))
    c = [f'<div class="card"><h2>Lijndikte gevuld</h2>{kpi}']
    if not missing:
        c.append('<p class="ok">✓ Elk object heeft voor elke aanwezige fase een '
                 'lijndikte (lw).</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(missing)} object(en) met een aanwezige '
                 'fase (kleur/lijntype) zonder lijndikte:</p>')
        c.append(_hg_table(
            '<th>object</th><th>fase(n) zonder lijndikte</th>', missing,
            [lambda m: f'<td>{_esc(m.get("name",""))}</td>',
             lambda m: f'<td>{_esc(", ".join(m.get("missing", [])))}</td>']))
    c.append('</div>')
    return "\n".join(c)


def _c_linetype(result) -> str:
    if not result:
        return _skip_card("Lijntype gevuld")
    missing = result.get("missing", [])
    total, ok = result.get("total", 0), result.get("ok", 0)
    kpi = _kpi_boxes(
        (total, "objecten", ""),
        (ok, "lijntype compleet", "free" if ok == total else ""),
        (len(missing), "lijntype ontbreekt", "bad" if missing else "free"))
    c = [f'<div class="card"><h2>Lijntype gevuld</h2>{kpi}']
    if not missing:
        c.append('<p class="ok">✓ Elk object heeft voor elke aanwezige fase een '
                 'lijntype (lt).</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(missing)} object(en) met een aanwezige '
                 'fase (kleur/lijndikte) zonder lijntype:</p>')
        c.append(_hg_table(
            '<th>object</th><th>fase(n) zonder lijntype</th>', missing,
            [lambda m: f'<td>{_esc(m.get("name",""))}</td>',
             lambda m: f'<td>{_esc(", ".join(m.get("missing", [])))}</td>']))
    c.append('</div>')
    return "\n".join(c)


def _c_element_link(result) -> str:
    if not result:
        return _skip_card("Element-koppeling")
    viol = result.get("violations", [])
    kpi = _kpi_boxes(
        (result.get("total", 0), "objecten", ""),
        (result.get("ok", 0), "correct", "free" if result.get("ok") == result.get("total") else ""),
        (len(viol), "afwijkend", "bad" if viol else "free"))
    c = [f'<div class="card"><h2>Element-koppeling (S/A ↔ sobject/aobject)</h2>{kpi}']
    if not viol:
        c.append('<p class="ok">✓ Elk object heeft een consistente '
                 'element-koppeling.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(viol)} object(en) met een afwijkende '
                 'koppeling:</p>')
        c.append(_hg_table(
            '<th>object</th><th>element</th><th>probleem</th><th>rij</th>', viol,
            [lambda v: f'<td>{_esc(v.get("name",""))}</td>',
             lambda v: f'<td>{_esc(v.get("element",""))}</td>',
             lambda v: f'<td>{_esc("; ".join(v.get("problems", [])))}</td>',
             lambda v: f'<td class="loc">r{_esc(v.get("row",""))}</td>']))
    c.append('</div>')
    return "\n".join(c)


def _c_lijntype_usage(result) -> str:
    if not result:
        return _skip_card("Lijntype-gebruik")
    unused = result.get("unused", [])
    variant = result.get("unused_variant", [])
    kpi = _kpi_boxes(
        (result.get("lijn_total", 0), "lijntypes", ""),
        (len(result.get("used", [])), "gebruikt", ""),
        (len(unused), "niet gebruikt (fout)", "bad" if unused else "free"),
        (len(variant), "variant (waarsch.)", "warn" if variant else "free"))
    c = [f'<div class="card"><h2>Lijntype-gebruik</h2>{kpi}']
    if not unused:
        c.append('<p class="ok">✓ Elk lijntype wordt in de objectentabel '
                 'gebruikt.</p>')
    else:
        c.append(f'<p class="warn">✗ {len(unused)} <b>fout(en)</b>: lijntype(s) '
                 'worden nergens in de objecten gebruikt:</p>')
        c.append(_hg_table('<th>lijntype</th>', unused,
                           [lambda u: f'<td>{_esc(u.get("name",""))}</td>']))
    if variant:
        c.append(f'<p class="warn">⚠ Waarschuwing: {len(variant)} niet-gebruikt(e) '
                 "lijntype(s) met 'VARIANT' in de naam (bewust toegestane "
                 'varianten, tellen niet als fout):</p>')
        c.append(_hg_table('<th>lijntype</th>', variant,
                           [lambda u: f'<td>{_esc(u.get("name",""))}</td>'],
                           hg_class="hg info"))
    c.append('</div>')
    return "\n".join(c)


def _c_lijnstijl_inhoud(result) -> str:
    """Kaart voor de lijnstijl-inhoud-controle (autocaddef-syntax + tekststijl).
    result met total/ok, errors[...] (FOUTEN: tekststijl ≠ standard of ongeldige
    syntax) en warnings[...] (hoofdletter-/quote-inconsistentie, onbekende
    transform-sleutel, lege definitie). Fouten tellen mee in het overzicht
    (hg_class 'hg'); waarschuwingen niet (hg_class 'hg info')."""
    title = "Lijnstijl-inhoud"
    if not result:
        return _skip_card(title)
    errors = result.get("errors", []) or []
    warnings = result.get("warnings", []) or []
    total, ok = result.get("total", 0), result.get("ok", 0)
    kpi = _kpi_boxes(
        (total, "lijntypes", ""),
        (len(errors), "fout", "bad" if errors else "free"),
        (len(warnings), "waarschuwing (opmaak)", "warn" if warnings else "free"))
    c = [f'<div class="card"><h2>{_esc(title)}</h2>{kpi}',
         '<p class="info">Controle op de inhoud van de AutoCAD-lijnstijldefinitie '
         '(<code>autocaddef</code>): alleen de tekststijl <code>standard</code> is '
         'toegestaan, en de definitie-syntax moet kloppen (begint met '
         '<code>A</code>, gebalanceerde <code>[&nbsp;]</code>, elk segment compleet, '
         'shape-bestand op <code>.shx</code>, numerieke lengtes/transforms). '
         'Hoofdletter- en quote-inconsistentie (canoniek <code>NLCS.SHX</code>, '
         'sleutels <code>S/R/A/U/X/Y</code>, <code>standard</code>, gewone quotes) '
         'telt als <b>waarschuwing</b>, niet als fout.</p>']
    if not errors and not warnings:
        c.append('<p class="ok">✓ Elke lijnstijldefinitie is syntactisch correct, '
                 'gebruikt alleen tekststijl <code>standard</code> en de canonieke '
                 'schrijfwijze.</p>')
    if errors:
        c.append(f'<p class="warn">✗ {len(errors)} <b>fout(en)</b> (verboden '
                 'tekststijl of ongeldige definitie-syntax):</p>')
        c.append(_hg_table(
            '<th>lijntype</th><th>gevonden</th><th>rij</th>', errors,
            [lambda m: f'<td>{_esc(m.get("name",""))}</td>',
             lambda m: f'<td class="loc">{_esc(m.get("found",""))}</td>',
             lambda m: f'<td class="loc">r{_esc(m.get("row",""))}</td>']))
    if warnings:
        c.append(f'<p class="warn">⚠ {len(warnings)} <b>waarschuwing(en)</b> '
                 '(hoofdletter-/quote-inconsistentie of onbekende transform-'
                 'sleutel) — telt niet als fout:</p>')
        c.append(_hg_table(
            '<th>lijntype</th><th>gevonden</th><th>rij</th>', warnings,
            [lambda m: f'<td>{_esc(m.get("name",""))}</td>',
             lambda m: f'<td class="loc">{_esc(m.get("found",""))}</td>',
             lambda m: f'<td class="loc">r{_esc(m.get("row",""))}</td>'],
            hg_class="hg info"))
    c.append('</div>')
    return "\n".join(c)


def _c_missing(result, title, kpi_labels, warn, name_head) -> str:
    """Generieke kaart voor een 'X zonder Y'-controle (arcering-verklaring,
    lijntype-autocaddef): result met total/ok/missing[{name,file,row}]."""
    if not result:
        return _skip_card(title)
    missing = result.get("missing", [])
    total, ok = result.get("total", 0), result.get("ok", 0)
    kpi = _kpi_boxes(
        (total, kpi_labels[0], ""),
        (ok, kpi_labels[1], "free" if ok == total else ""),
        (len(missing), kpi_labels[2], "bad" if missing else "free"))
    c = [f'<div class="card"><h2>{_esc(title)}</h2>{kpi}']
    if not missing:
        c.append(f'<p class="ok">✓ {_esc(warn)}</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(missing)} zonder:</p>')
        c.append(_hg_table(
            f'{name_head}<th>rij</th>', missing,
            [lambda m: f'<td>{_esc(m.get("name",""))}</td>',
             lambda m: f'<td class="loc">r{_esc(m.get("row",""))}</td>']))
    c.append('</div>')
    return "\n".join(c)


def _c_verwijderen_scale(result) -> str:
    """Kaart voor de VERWIJDEREN-scrap-controle op lijntypes: result met
    total/ok/expected/exempt/exceptions/hg_exceptions, errors[...] (FOUTEN:
    VERWIJDEREN1 of VERWIJDEREN buiten fase V) en warnings[...] (afwijkende
    schaal/y-offset/geen VERWIJDEREN2)."""
    title = "VERWIJDEREN-scrap (vervallen lijntypes)"
    if not result:
        return _skip_card(title)
    # Terugval: oudere resultaten hadden alleen 'missing' (allemaal waarschuwing).
    errors = result.get("errors")
    warnings = result.get("warnings")
    if errors is None and warnings is None:
        errors, warnings = [], result.get("missing", [])
    errors = errors or []
    warnings = warnings or []
    total, ok = result.get("total", 0), result.get("ok", 0)
    exp = result.get("expected", 0.5)
    kpi = _kpi_boxes(
        (total, "beoordeelde lijntypes", ""),
        (len(errors), "fout", "bad" if errors else "free"),
        (len(warnings), "waarschuwing (schaal / y-offset)",
         "warn" if warnings else "free"))
    c = [f'<div class="card"><h2>{_esc(title)}</h2>{kpi}']
    # Toelichting op de uitgezonderde lijntypes/hoofdgroepen (indien aanwezig).
    exempt = result.get("exempt", 0)
    names = result.get("exceptions", [])
    hgs = result.get("hg_exceptions", [])
    if exempt or names or hgs:
        parts = []
        if names:
            parts.append("lijntype(s) " + ", ".join(_esc(n) for n in names))
        if hgs:
            parts.append("hoofdgroep(en) " + ", ".join(_esc(h) for h in hgs))
        c.append(f'<p class="skip">Uitgezonderd van de schaalcontrole: '
                 f'{" en ".join(parts)} — {exempt} vervallen lijntype(s) '
                 f'overgeslagen (bewust afwijkende VERWIJDEREN2-opzet).</p>')
    if not errors and not warnings:
        c.append(f'<p class="ok">✓ Elke VERWIJDEREN-scrap is een VERWIJDEREN2 bij '
                 f'een vervallen lijntype (fase V), op schaal s={exp} zonder '
                 f'verticale y-verschuiving.</p>')
    # FOUTEN (tellen mee als fout in het publicatie-overzicht → hg_class 'hg')
    if errors:
        c.append(f'<p class="warn">⚠ {len(errors)} <b>fout(en)</b>: VERWIJDEREN1 '
                 f'moet VERWIJDEREN2 zijn, en een VERWIJDEREN-scrap mag alléén bij '
                 f'een vervallen lijntype (fase V) voorkomen:</p>')
        c.append(_hg_table(
            '<th>lijntype</th><th>gevonden</th><th>rij</th>', errors,
            [lambda m: f'<td>{_esc(m.get("name",""))}</td>',
             lambda m: f'<td class="loc">{_esc(m.get("found",""))}</td>',
             lambda m: f'<td class="loc">r{_esc(m.get("row",""))}</td>']))
    # WAARSCHUWINGEN (hg_class 'hg info' → geen fout-vinkje in het overzicht)
    if warnings:
        c.append(f'<p class="warn">⚠ {len(warnings)} met een afwijkende (of '
                 f'ontbrekende) schaal of een ongewenste verticale y-offset '
                 f'(een horizontale x-offset is prima) — <b>waarschuwing</b>, '
                 f'telt niet als fout in het publicatie-overzicht:</p>')
        c.append(_hg_table(
            '<th>lijntype</th><th>gevonden</th><th>rij</th>', warnings,
            [lambda m: f'<td>{_esc(m.get("name",""))}</td>',
             lambda m: f'<td class="loc">{_esc(m.get("found",""))}</td>',
             lambda m: f'<td class="loc">r{_esc(m.get("row",""))}</td>'],
            hg_class="hg info"))
    c.append('</div>')
    return "\n".join(c)


def _c_lt_v_vervallen(result) -> str:
    """Kaart voor de lt_v-controle (objectentabel): elke gevulde lt_v hoort naar
    een vervallen lijntype (naam begint met 'V-') te wijzen. result met
    total/ok/prefix/exempt/exceptions/missing[{name,file,row,found}].
    Waarschuwing, geen fout."""
    title = "Vervallen lijntype (lt_v)"
    if not result:
        return _skip_card(title)
    missing = result.get("missing", [])
    total, ok = result.get("total", 0), result.get("ok", 0)
    pref = result.get("prefix", "V-")
    kpi = _kpi_boxes(
        (total, "objecten met lt_v", ""),
        (ok, f"begint met {pref}", "free" if ok == total else ""),
        (len(missing), f"zonder {pref}", "warn" if missing else "free"))
    c = [f'<div class="card"><h2>{_esc(title)}</h2>{kpi}']
    exempt = result.get("exempt", 0)
    names = result.get("exceptions", [])
    hgs = result.get("hg_exceptions", [])
    objs = result.get("object_exceptions", [])
    npfx = result.get("name_prefix_exceptions", [])
    nms = result.get("name_exceptions", [])
    if exempt or names or hgs or objs or npfx or nms:
        parts = []
        if names:
            parts.append("lt_v-waarde(n) " + ", ".join(_esc(n) for n in names))
        if hgs:
            parts.append("hoofdgroep(en) " + ", ".join(_esc(h) for h in hgs))
        if objs:
            parts.append("object(en) " + ", ".join(_esc(o) for o in objs)
                         + " (incl. onderliggende objecten)")
        if npfx:
            parts.append("object-tak(ken) " + ", ".join(_esc(p) for p in npfx)
                         + " (incl. onderliggende objecten)")
        if nms:
            parts.append("object(en) " + ", ".join(_esc(n) for n in nms))
        c.append(f'<p class="skip">Uitgezonderd (bewust toegestaan zonder '
                 f'{_esc(pref)}-prefix): {" en ".join(parts)} — {exempt} '
                 f'object(en) overgeslagen.</p>')
    if not missing:
        c.append(f'<p class="ok">✓ Elke gevulde lt_v verwijst naar een vervallen '
                 f'lijntype (begint met {_esc(pref)}).</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(missing)} object(en) met een lt_v die '
                 f'niet met {_esc(pref)} begint — <b>waarschuwing</b>, telt niet '
                 f'als fout in het publicatie-overzicht:</p>')
        # hg_class 'hg info' → uitgesloten van findings_by_hoofdgroep, dus geen
        # fout-vinkje in het overzicht; dit is een waarschuwing (gebruikerskeuze).
        c.append(_hg_table(
            '<th>object</th><th>lt_v</th><th>rij</th>', missing,
            [lambda m: f'<td>{_esc(m.get("name",""))}</td>',
             lambda m: f'<td class="loc">{_esc(m.get("found",""))}</td>',
             lambda m: f'<td class="loc">r{_esc(m.get("row",""))}</td>'],
            hg_class="hg info"))
    c.append('</div>')
    return "\n".join(c)


def _c_lt_v_misplaatst(result) -> str:
    """Kaart: een 'V-'-lijntype (vervallen lijntype) hoort alleen in de kolom
    lt_v. result met total/ok/prefix/columns/bad[{name,file,row,column,found}].
    Dit is een FOUT (telt mee in het publicatie-overzicht)."""
    title = "Vervallen lijntype buiten lt_v"
    if not result:
        return _skip_card(title)
    bad = result.get("bad", [])
    total, ok = result.get("total", 0), result.get("ok", 0)
    pref = result.get("prefix", "V-")
    cols = result.get("columns", [])
    colstr = "/".join(cols) if cols else "lt_b/lt_n/lt_t"
    kpi = _kpi_boxes(
        (total, f"{colstr} gevuld", ""),
        (ok, f"zonder {pref}", "free" if ok == total else ""),
        (len(bad), f"{pref} op verkeerde plek", "bad" if bad else "free"))
    c = [f'<div class="card"><h2>{_esc(title)}</h2>{kpi}']
    if not bad:
        c.append(f'<p class="ok">✓ Geen enkel {_esc(pref)}-lijntype in '
                 f'{_esc(colstr)}; vervallen lijntypes staan alleen in lt_v.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(bad)} keer een {_esc(pref)}-lijntype in '
                 f'een andere kolom dan lt_v ({_esc(colstr)}). Een '
                 f'{_esc(pref)}-lijntype is een vervallen lijntype en hoort '
                 'uitsluitend in lt_v:</p>')
        c.append(_hg_table(
            '<th>object</th><th>kolom</th><th>lijntype</th><th>rij</th>', bad,
            [lambda m: f'<td>{_esc(m.get("name",""))}</td>',
             lambda m: f'<td class="loc">{_esc(m.get("column",""))}</td>',
             lambda m: f'<td class="loc">{_esc(m.get("found",""))}</td>',
             lambda m: f'<td class="loc">r{_esc(m.get("row",""))}</td>']))
    c.append('</div>')
    return "\n".join(c)


def _c_verboden_kleur(result) -> str:
    """Kaart: verboden kleur(nummers) in de objectentabel. result met
    total/ok/forbidden/columns/bad[{name,file,row,column,found}]. FOUT (telt mee
    in het publicatie-overzicht)."""
    title = "Verboden kleur"
    if not result:
        return _skip_card(title)
    bad = result.get("bad", [])
    total, ok = result.get("total", 0), result.get("ok", 0)
    fb = result.get("forbidden", [])
    fbstr = ", ".join(fb) if fb else "50"
    kpi = _kpi_boxes(
        (total, "kleur-cellen", ""),
        (ok, "toegestaan", "free" if ok == total else ""),
        (len(bad), f"kleur {fbstr}", "bad" if bad else "free"))
    c = [f'<div class="card"><h2>{_esc(title)}</h2>{kpi}']
    if not bad:
        c.append(f'<p class="ok">✓ Kleur {_esc(fbstr)} komt niet voor in de '
                 'kleur-kolommen.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(bad)} keer kleur {_esc(fbstr)} in een '
                 'kleur-kolom; die kleur mag niet meer gebruikt worden:</p>')
        c.append(_hg_table(
            '<th>object</th><th>kolom</th><th>kleur</th><th>rij</th>', bad,
            [lambda m: f'<td>{_esc(m.get("name",""))}</td>',
             lambda m: f'<td class="loc">{_esc(m.get("column",""))}</td>',
             lambda m: f'<td class="loc">{_esc(m.get("found",""))}</td>',
             lambda m: f'<td class="loc">r{_esc(m.get("row",""))}</td>']))
    c.append('</div>')
    return "\n".join(c)


def _c_kleur_geldig(result) -> str:
    """Kaart: geldigheid van de kleurwaarden in de objectentabel. result met
    total/ok/columns/bad[{name,file,row,column,found}]. Geldig = leeg / 1-255 /
    RGB-tripel; alles anders (bv. kleur 0) is FOUT (telt mee in het
    publicatie-overzicht)."""
    title = "Kleur geldig"
    if not result:
        return _skip_card(title)
    bad = result.get("bad", [])
    total, ok = result.get("total", 0), result.get("ok", 0)
    kpi = _kpi_boxes(
        (total, "kleur-cellen", ""),
        (ok, "geldig", "free" if ok == total else ""),
        (len(bad), "ongeldig", "bad" if bad else "free"))
    c = [f'<div class="card"><h2>{_esc(title)}</h2>{kpi}']
    if not bad:
        c.append('<p class="ok">✓ Elke gevulde kleur-cel is een geldige kleur '
                 '(1–255 of een RGB-tripel).</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(bad)} ongeldige kleurwaarde(n) in een '
                 'kleur-kolom (moet leeg zijn, 1–255, of een RGB-tripel '
                 '<code>r,g,b</code>):</p>')
        c.append(_hg_table(
            '<th>object</th><th>kolom</th><th>kleur</th><th>rij</th>', bad,
            [lambda m: f'<td>{_esc(m.get("name",""))}</td>',
             lambda m: f'<td class="loc">{_esc(m.get("column",""))}</td>',
             lambda m: f'<td class="loc">{_esc(m.get("found",""))}</td>',
             lambda m: f'<td class="loc">r{_esc(m.get("row",""))}</td>']))
    c.append('</div>')
    return "\n".join(c)


def _c_arc_length(result) -> str:
    """Kaart voor de maximale-naamlengte-controle van arceringen:
    result met total/ok/max_len/toolong[{name,file,row,length}]."""
    title = "Naamlengte"
    if not result:
        return _skip_card(title)
    toolong = result.get("toolong", [])
    total, ok = result.get("total", 0), result.get("ok", 0)
    mx = result.get("max_len", 31)
    kpi = _kpi_boxes(
        (total, "arceringen", ""),
        (ok, f"max {mx} tekens", "free" if ok == total else ""),
        (len(toolong), "te lang", "bad" if toolong else "free"))
    c = [f'<div class="card"><h2>{_esc(title)}</h2>{kpi}']
    if not toolong:
        c.append(f'<p class="ok">✓ Elke arceringnaam is maximaal {mx} '
                 f'tekens lang.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(toolong)} langer dan {mx} tekens:</p>')
        c.append(_hg_table(
            '<th>arcering</th><th>lengte</th><th>rij</th>', toolong,
            [lambda m: f'<td>{_esc(m.get("name",""))}</td>',
             lambda m: f'<td class="loc">{_esc(m.get("length",""))}</td>',
             lambda m: f'<td class="loc">r{_esc(m.get("row",""))}</td>']))
    c.append('</div>')
    return "\n".join(c)


def _c_arc_vrkl_kort(result) -> str:
    """Kaart voor de 'vrkl_kort = één aaneengesloten tekst'-controle van
    arceringen: result met total/ok/violations[{name,file,row,value}]."""
    title = "Korte verklaring"
    if not result:
        return _skip_card(title)
    viol = result.get("violations", [])
    total, ok = result.get("total", 0), result.get("ok", 0)
    kpi = _kpi_boxes(
        (total, "met vrkl_kort", ""),
        (ok, "zonder spatie", "free" if ok == total else ""),
        (len(viol), "met spatie (fout)", "bad" if viol else "free"))
    c = [f'<div class="card"><h2>{_esc(title)}</h2>{kpi}']
    if not viol:
        c.append('<p class="ok">✓ Elke korte verklaring (vrkl_kort) is één '
                 'aaneengesloten tekst zonder spaties.</p>')
    else:
        c.append(f'<p class="warn">✗ {len(viol)} <b>fout(en)</b>: spatie in '
                 f'vrkl_kort (moet één aaneengesloten tekst zijn):</p>')
        c.append(_hg_table(
            '<th>arcering</th><th>vrkl_kort</th><th>rij</th>', viol,
            [lambda m: f'<td>{_esc(m.get("name",""))}</td>',
             lambda m: f'<td>{_esc(m.get("value",""))}</td>',
             lambda m: f'<td class="loc">r{_esc(m.get("row",""))}</td>']))
    c.append('</div>')
    return "\n".join(c)


def _c_id(section) -> str:
    if not section or section.get("skipped") or not section.get("res"):
        return _skip_card("ID-controle")
    res = section["res"]
    id_col = section.get("id_col", "id")
    blanks = ([dict(r, _pub="nieuw") for r in res.get("blanks_new", [])]
              + [dict(r, _pub="vorig") for r in res.get("blanks_old", [])])
    dups = res.get("duplicates", [])
    mism = res.get("mismatches", [])
    kpi = _kpi_boxes(
        (len(res.get("new", [])) + len(res.get("old", [])), "ingelezen", ""),
        (res.get("highest", 0), "hoogste ID", ""),
        (res.get("next_free", 0), "eerstvolgende vrij", "free"))
    c = [f'<div class="card"><h2>ID-controle</h2>{kpi}']
    if blanks:
        c.append(f'<p class="warn">⚠ {len(blanks)} zonder {_esc(id_col)}:</p>')
        c.append(_hg_table(
            '<th>naam</th><th>publicatie</th><th>rij</th>', blanks,
            [lambda r: f'<td>{_esc(_name_of(r))}</td>',
             lambda r: f'<td>{_esc(r.get("_pub",""))}</td>',
             lambda r: f'<td class="loc">r{_esc(r.get("row",""))}</td>']))
    else:
        c.append(f'<p class="ok">✓ Elke rij heeft een {_esc(id_col)}.</p>')
    if dups:
        dup_recs = []
        for d in dups:
            for rec in d["records"]:
                dup_recs.append(dict(rec, _id=d["id"]))
        c.append(f'<p class="warn">⚠ {len(dups)} dubbel gebruikte ID(’s):</p>')
        c.append(_hg_table(
            '<th>ID</th><th>naam</th><th>publicatie</th><th>rij</th>', dup_recs,
            [lambda r: f'<td class="num">{_esc(r.get("_id",""))}</td>',
             lambda r: f'<td>{_esc(_name_of(r))}</td>',
             lambda r: f'<td>{_esc(r.get("source",""))}</td>',
             lambda r: f'<td class="loc">r{_esc(r.get("row",""))}</td>']))
    else:
        c.append('<p class="ok">✓ Geen dubbel gebruikte ID’s.</p>')
    if mism:
        c.append(f'<p class="warn">⚠ {len(mism)} URI’s met een verschillend ID in '
                 'de vorige en nieuwe publicatie:</p>')
        rows = [f'<tr><td>{_esc(m.get("name") or m.get("uri") or "(geen naam)")}</td>'
                f'<td class="num">{_esc(m.get("new_id",""))}</td>'
                f'<td class="num">{_esc(m.get("old_id",""))}</td></tr>' for m in mism]
        c.append(_otab('<th>naam</th><th>nieuw ID</th><th>vorig ID</th>', rows))
    else:
        c.append('<p class="ok">✓ Elke URI heeft in beide publicaties hetzelfde '
                 'ID.</p>')
    c.append('</div>')
    return "\n".join(c)


def _c_optie_fase(section) -> str:
    if not section or section.get("skipped"):
        return _skip_card("Optie-fase-check")
    viol = section.get("violations", [])
    kpi = _kpi_boxes((len(viol), "fout(en)", "bad" if viol else "free"))
    c = [f'<div class="card"><h2>Optie-fase-check</h2>{kpi}']
    if not viol:
        c.append('<p class="ok">✓ ‘fase’ en ‘optie’ kloppen met de naam.</p>')
    else:
        for titel, kind, col in (("FASE-afwijkingen", "fase", "fase"),
                                 ("OPTIE-afwijkingen", "optie", "optie")):
            items = [v for v in viol if v["kind"] == kind]
            if not items:
                continue
            c.append(f'<p class="warn">✗ {titel} (<b>fout</b>): {len(items)}</p>')
            c.append(_hg_table(
                f'<th>naam</th><th>{_esc(col)} (is → verwacht)</th><th>rij</th>',
                items,
                [lambda v: f'<td>{_esc(v.get("name",""))}</td>',
                 lambda v: ('<td class="is-was"><span class="is">'
                            f'{_esc(v.get("got") or "(leeg)")}</span> → '
                            f'<span class="exp">{_esc(v.get("expected") or "(leeg)")}'
                            '</span></td>'),
                 lambda v: f'<td class="loc">r{_esc(v.get("row",""))}</td>']))
    c.append('</div>')
    return "\n".join(c)


def _c_searchcov(section) -> str:
    if not section:
        return _skip_card("Zoekterm-controle")
    nf = section.get("not_found", [])
    kpi = _kpi_boxes(
        (section.get("total", 0), "namen", ""),
        (section.get("found", 0), "via zoekterm gevonden", ""),
        (len(nf), "niet gevonden", "bad" if nf else "free"))
    c = [f'<div class="card"><h2>Zoekterm-controle '
         f'(<code>{_esc(section.get("obj_col",""))}</code>)</h2>{kpi}']
    if not nf:
        c.append('<p class="ok">✓ Elke naam bevat een zoekterm uit de '
                 'objectentabel.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(nf)} naam/namen via geen enkele zoekterm '
                 'gevonden:</p>')
        c.append(_hg_table('<th>naam</th>', nf,
                           [lambda d: f'<td>{_esc(d.get("name",""))}</td>']))
    c.append('</div>')
    return "\n".join(c)


def _c_searchmin(section) -> str:
    if not section:
        return _skip_card("Zoekterm-treffers")
    empty = section.get("empty", [])
    label = section.get("label", "")
    kpi = _kpi_boxes(
        (section.get("total", 0), f"zoektermen ({_esc(section.get('obj_col',''))})", ""),
        (section.get("ok", 0), "met treffer", ""),
        (len(empty), "zonder treffer", "bad" if empty else "free"))
    c = [f'<div class="card"><h2>Zoekterm-treffers → {_esc(label)}</h2>{kpi}']
    if not empty:
        c.append(f'<p class="ok">✓ Elke zoekterm vindt minstens één '
                 f'{_esc(label)}.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(empty)} zoekterm(en) zonder treffer:</p>')
        rows = [f'<tr><td><code>{_esc(d.get("term",""))}</code></td>'
                f'<td class="loc">{_esc(", ".join(d.get("files", [])))}</td></tr>'
                for d in empty]
        c.append(_otab('<th>zoekterm</th><th>objectbestand(en)</th>', rows))
    c.append('</div>')
    return "\n".join(c)


def _c_duplicate(section) -> str:
    if not section:
        return _skip_card("Dubbele namen")
    dups = section.get("duplicates", [])
    kpi = _kpi_boxes(
        (section.get("total", 0), "namen", ""),
        (section.get("unique", 0), "uniek per hoofdgroep", ""),
        (len(dups), "dubbel", "bad" if dups else "free"))
    c = [f'<div class="card"><h2>Dubbele namen</h2>{kpi}']
    if not dups:
        c.append('<p class="ok">✓ Geen dubbele namen binnen een hoofdgroep.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(dups)} naam/namen komen binnen dezelfde '
                 'hoofdgroep meer dan eens voor:</p>')
        c.append(_hg_table(
            '<th>naam</th><th>aantal</th><th>rij(en)</th>', dups,
            [lambda d: f'<td>{_esc(d.get("name",""))}</td>',
             lambda d: f'<td>{d.get("count", 0)}&times;</td>',
             lambda d: ('<td class="loc">'
                        f'{_esc(", ".join(str(r) for r in d.get("rows", [])))}</td>')]))
    c.append('</div>')
    return "\n".join(c)


def _c_name_uri(section) -> str:
    """Naam ↔ URI: een naam die — binnen een hoofdgroep — in de nieuwe versie zélf
    aan >1 URI hangt, óf die in de vorige versie voorkwam en nu aan een andere URI
    hangt dan toen. Namen die enkel in de vorige versie al dubbel stonden (en waar
    de nieuwe versie een bestaande naam+URI-combinatie van overneemt) tellen niet
    mee. Naam-tegenhanger van de dubbele-ID-controle."""
    if not section:
        return _skip_card("Naam ↔ URI")
    dups = section.get("duplicates", [])
    kpi = _kpi_boxes(
        (section.get("total", 0), "namen", ""),
        (section.get("unique", 0), "uniek per hoofdgroep", ""),
        (len(dups), "naam met meerdere URI’s", "bad" if dups else "free"))
    c = [f'<div class="card"><h2>Naam ↔ URI</h2>{kpi}']
    if not dups:
        c.append('<p class="ok">✓ Geen naam hangt binnen een hoofdgroep aan '
                 'meerdere URI’s (ook niet tussen versies).</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(dups)} naam/namen hangen binnen dezelfde '
                 'hoofdgroep aan meerdere URI’s (dubbele naam, ook tussen '
                 'versies):</p>')
        recs = [rec for d in dups for rec in d["records"]]
        c.append(_hg_table(
            '<th>naam</th><th>URI</th><th>publicatie</th><th>rij</th>', recs,
            [lambda r: f'<td>{_esc(r.get("name",""))}</td>',
             lambda r: f'<td class="loc">{_esc(r.get("uri",""))}</td>',
             lambda r: f'<td>{_esc(r.get("source",""))}</td>',
             lambda r: f'<td class="loc">r{_esc(r.get("row",""))}</td>']))
    c.append('</div>')
    return "\n".join(c)


def _c_special(section) -> str:
    if not section:
        return _skip_card("Speciale tekens")
    viol = section.get("violations", [])
    hg_exc = section.get("hg_exception", [])
    lowercase = section.get("lowercase", [])
    total, ok = section.get("total", 0), section.get("ok", 0)
    kpi = _kpi_boxes(
        (total, "namen", ""),
        (ok, "zonder verboden teken", "free" if ok == total else ""),
        (len(viol), "met verboden teken", "bad" if viol else "free"))
    c = [f'<div class="card"><h2>Speciale tekens</h2>{kpi}']
    if not viol:
        c.append('<p class="ok">✓ Geen niet-toegestane tekens gevonden.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(viol)} naam/namen met een niet-toegestaan '
                 'teken:</p>')
        c.append(_hg_table(
            '<th>naam</th><th>verboden teken(s)</th><th>rij</th>', viol,
            [lambda d: f'<td>{_esc(d.get("name",""))}</td>',
             lambda d: ('<td>' + " ".join(f'<code>{_esc(ch)}</code>'
                        for ch in d.get("chars", [])) + '</td>'),
             lambda d: f'<td class="loc">r{_esc(d.get("row",""))}</td>']))
    if hg_exc:
        c.append(f'<p class="info">Waarschuwing ({len(hg_exc)} naam/namen): '
                 'per-hoofdgroep <b>toegestane</b> tekens (bv. de ZZ-stramien-/'
                 'maatlabels <code>(M)</code>, <code>(T1.8)</code>, …) — bewuste '
                 'uitzondering, geen fout:</p>')
        # WAARSCHUWING (geen fout): 'hg info' zodat deze regels NIET als foutregel
        # meetellen in het publicatie-overzicht (findings_by_hoofdgroep).
        c.append(_hg_table(
            '<th>naam</th><th>toegestaan teken(s)</th><th>rij</th>', hg_exc,
            [lambda d: f'<td>{_esc(d.get("name",""))}</td>',
             lambda d: ('<td>' + " ".join(f'<code>{_esc(ch)}</code>'
                        for ch in d.get("chars", [])) + '</td>'),
             lambda d: f'<td class="loc">r{_esc(d.get("row",""))}</td>'],
            hg_class="hg info"))
    if lowercase:
        c.append(f'<p class="info">Ter info: {len(lowercase)} naam/namen met een '
                 'kleine letter (toegestaan voor eenheden mm/Mm en elementsymbool '
                 'Cu — controleer of bewust):</p>')
        # INFORMATIEF (geen fout): 'hg info' zodat deze regels NIET meetellen als
        # foutregel in het publicatie-overzicht (findings_by_hoofdgroep).
        c.append(_hg_table('<th>naam</th><th>rij</th>', lowercase,
                           [lambda d: f'<td>{_esc(d.get("name",""))}</td>',
                            lambda d: f'<td class="loc">r{_esc(d.get("row",""))}</td>'],
                           hg_class="hg info"))
    c.append('</div>')
    return "\n".join(c)


def _c_dwg(result) -> str:
    """Symbool ↔ .dwg, twee kanten op: regels zonder .dwg-bestand én .dwg-
    bestanden zonder tabelregel (wees)."""
    if not result:
        return _skip_card("Symbool ↔ .dwg")
    missing = result.get("missing", [])
    orphans = result.get("orphans", [])
    total, ok = result.get("total", 0), result.get("ok", 0)
    kpi = _kpi_boxes(
        (total, "tabelregels", ""),
        (ok, "met .dwg", "free" if not missing else ""),
        (len(missing), "regel zonder .dwg", "bad" if missing else "free"),
        (result.get("dwg_count", 0), ".dwg-bestanden", ""),
        (len(orphans), ".dwg zonder regel", "bad" if orphans else "free"))
    c = [f'<div class="card"><h2>Symbool ↔ .dwg</h2>{kpi}']
    # Richting 1: tabelregel zonder bestand.
    if not missing:
        c.append('<p class="ok">✓ Bij elke symboolregel is een .dwg-bestand '
                 'gevonden.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(missing)} symboolregel(s) zonder '
                 '.dwg-bestand:</p>')
        c.append(_hg_table(
            '<th>symbool (regel)</th><th>verwacht bestand</th>', missing,
            [lambda m: f'<td>{_esc(m.get("name",""))}</td>',
             lambda m: f'<td class="loc">{_esc(m.get("name",""))}.dwg</td>']))
    # Richting 2: bestand zonder tabelregel (wees).
    if not orphans:
        c.append('<p class="ok">✓ Elk .dwg-bestand van een verwerkte bibliotheek '
                 'heeft een tabelregel.</p>')
    else:
        c.append(f'<p class="warn">⚠ {len(orphans)} .dwg-bestand(en) zonder '
                 'tabelregel:</p>')
        c.append(_hg_table(
            '<th>.dwg (bestand)</th><th>pad</th>', orphans,
            [lambda o: f'<td>{_esc(o.get("name",""))}</td>',
             lambda o: f'<td class="loc">{_esc(o.get("file",""))}</td>']))
    c.append('</div>')
    return "\n".join(c)


def _kpi_boxes(*boxes) -> str:
    """boxes = (waarde, label, css-klasse) tuples."""
    inner = "".join(
        f'<div class="box {cls}"><b>{_esc(val)}</b>{label}</div>'
        for val, label, cls in boxes)
    return f'<div class="kpi">{inner}</div>'


# Beschrijvende teksten per controle, overgenomen uit de eerste kolom van de
# kwaliteitscontroletabellen in docs/managementmanual/2.md, zodat in het rapport
# duidelijk is WELKE controle wordt uitgevoerd. Inline <code> mag; geen block-
# elementen (nested <p>) want de tekst rendert binnen een <p class="ctrldesc">.
_D_OBJECTENBOOM = (
    "Naam-/laagnaamhiërarchie: elk onderliggend object heeft precies één segment "
    "meer dan zijn ouder, de oudernaam staat exact vooraan (prefix) en het "
    "scheidingsteken (- of _) klopt. Ook: niet meer dan 5 subobjecten in een "
    "laagnaam (<code>controle_nlcs-objecten_te_veel_subobjecten</code>).")
_D_FASEVIS = (
    "Controleer of elk object voor alle NLCS-statussen (Bestaand, Nieuw, "
    "Vervallen, Tijdelijk) een <b>volledige</b> visualisatie heeft: álle velden "
    "van die fase (lw/kl*/lt) moeten gevuld zijn — een fase met één of meer lege "
    "velden wordt gemeld. AL en ZZ hebben alleen een visualisatie voor de "
    "bestaande situatie.")
_D_LWFILL = (
    "Lijndikte gevuld: voor elke fase (Bestaand, Nieuw, Vervallen, Tijdelijk) die "
    "een visualisatie heeft, moet de lijndikte <code>lw_&lt;fase&gt;</code> zijn "
    "ingevuld. Gemeld wordt een fase die wél een kleur of lijntype draagt maar "
    "géén lijndikte (bv. een object met <code>lt_t</code> maar zonder "
    "<code>lw_t</code>).")

_D_LTFILL = (
    "Lijntype gevuld: voor elke fase (Bestaand, Nieuw, Vervallen, Tijdelijk) die "
    "een visualisatie heeft, moet het lijntype <code>lt_&lt;fase&gt;</code> zijn "
    "ingevuld. Gemeld wordt een fase die wél een kleur of lijndikte draagt maar "
    "géén lijntype (bv. een object met <code>kl_n</code> maar zonder "
    "<code>lt_n</code>).")
_D_ID = ("Controleer (in de outputtabellen) of alles een ID heeft &amp; geen "
         "dubbele ID.")
_D_DUP = ("<code>identiekenamen</code> — controleer of er dubbele namen "
          "voorkomen: namen die binnen één hoofdgroep meer dan eens voorkomen.")
_D_NAMEURI = (
    "Dubbele namen tussen versies — gemeld wordt een naam die (a) binnen de nieuwe "
    "versie zélf aan meerdere URI’s hangt, of (b) in de vorige versie voorkwam en nu "
    "aan een andere URI hangt dan toen. Een naam die enkel in de vorige versie al "
    "dubbel stond wordt niet gemeld zolang de nieuwe versie een van die bestaande "
    "naam+URI-combinaties overneemt.")
_D_ELEMLINK = (
    "Element-koppeling: als de kolom <code>element</code> een S (symbool) of A "
    "(arcering) bevat, moet er ook een <code>sobject</code> resp. "
    "<code>aobject</code> zijn ingevuld — en omgekeerd. Uitzondering: MW-objecten "
    "met A zonder <code>aobject</code> (o.a. <code>AANGRENZENDECONSTRUCTIE</code>) "
    "worden gearceerd met de gedeelde ACO-arceringen (arceringen van constructies) "
    "en gelden daarom als correct.")
_D_ELEMFILL = (
    "Element gevuld: de kolom <code>element</code> van elk object bevat minimaal "
    "één waarde (G=geometrie, A=arcering, S=symbool en/of T=tekst).")
_D_SPECIAL = (
    "Speciale tekens in de naam: geen niet-toegestane tekens; spaties en "
    "<code>.</code> als decimaalteken zijn wel toegestaan.")
_D_ZOEKTERM_MIN = (
    "Zoekterm-dekking: elke <code>sobject</code>-/<code>aobject</code>-waarde in "
    "een object moet minstens één symbool resp. arcering vinden (de zoekterm moet "
    "als tekst in de symbool-/arceringnaam voorkomen).")
_D_SEARCHCOV_SYM = (
    "<code>controle_arceringsymbool_zonder_objectRelatie</code> — symbolen die "
    "via geen enkele zoekterm (<code>sobject</code>) in de objectentabel gevonden "
    "worden.")
_D_SEARCHCOV_ARC = (
    "<code>controle_arceringsymbool_zonder_objectRelatie</code> — arceringen die "
    "via geen enkele zoekterm (<code>aobject</code>) in de objectentabel gevonden "
    "worden.")
_D_OPTIEFASE = (
    "Consistentie fase/optie t.o.v. de gecodeerde naam (voorvoegsel V-/B- → fase, "
    "achtervoegsel -SO/-S/… → optie).")
_D_DWG = ("Controleer of alle symbolen in de database ook als bestand (.dwg) "
          "beschikbaar zijn — en omgekeerd (.dwg zonder tabelregel).")
_D_VERKLARING = (
    "Verklaring: elke arcering heeft een (lange) verklaring in de kolom "
    "<code>vrkl_lang</code> (de tekst voor de legenda/verklaring).")
_D_NAAMLENGTE = ("Naamlengte: de arceringnaam (kolom <code>arcering</code>) is "
                 "maximaal 31 tekens lang.")
_D_VRKLKORT = ("Korte verklaring: de kolom <code>vrkl_kort</code> bevat één "
               "aaneengesloten tekst — een spatie erin is niet toegestaan.")
_D_LIJNUSAGE = (
    "<code>controle_lijntypes_zonder_objectRelatie</code> — lijntypes die bestaan "
    "maar in geen enkel object (lt_b/lt_n/lt_v/lt_t) gebruikt worden.")
_D_AUTOCADDEF = (
    "AutoCAD-definitie: elk lijntype heeft een definitiestring in de kolom "
    "<code>autocaddef</code> (de generieke lijnen CONTINUOUS/V-CONTINUOUS-SO "
    "worden overgeslagen).")
_D_LIJNSTIJL = (
    "Lijnstijl-inhoud: controleer de AutoCAD-lijnstijldefinitie (kolom "
    "<code>autocaddef</code>). FOUT bij een tekststijl &ne; <code>standard</code> "
    "(alleen 'standard' toegestaan, bv. niet <code>NLCS-ISO</code>) of ongeldige "
    "syntax (begint met <code>A</code>, gebalanceerde <code>[&nbsp;]</code>, elk "
    "segment heeft een 2e element, shape-bestand eindigt op <code>.shx</code>, "
    "numerieke streep/gat-lengtes en transform-waarden, <code>U=</code> is 0/1). "
    "WAARSCHUWING (geen fout) bij hoofdletter-inconsistentie (canoniek "
    "<code>NLCS.SHX</code>, sleutels <code>S/R/A/U/X/Y</code>, <code>standard</code>), "
    "backslash-escapete quotes of een onbekende transform-sleutel.")

_D_LTV = (
    "Vervallen lijntype (lt_v): de kolom <code>lt_v</code> in de objectentabel "
    "verwijst naar het lijntype voor de vervallen situatie. Vervallen lijntypes "
    "heten in NLCS altijd <code>V-…</code>, dus een gevulde <code>lt_v</code> "
    "hoort met <code>V-</code> te beginnen. Een waarde die daar niet mee begint "
    "is verdacht (waarschijnlijk een bestaand/nieuw lijntype) — een waarschuwing, "
    "geen fout. Uitzondering: de grenzen van gemeenten, provincies enzovoorts "
    "zijn eigendomsgrenzen die buiten de scope van engineering liggen; daarom "
    "hebben deze grenzen geen vervallen lijnstijl. Daarnaast is de waarde "
    "<code>BC-SLOOPLIJN-SO</code> (een sloop-lijntype) bewust toegestaan en "
    "wordt die niet gemeld. Verder zijn de hoofdgroepen <code>IS</code>, "
    "<code>ES</code> en <code>SB</code> uitgezonderd, en mogen "
    "<code>terrein</code>, <code>bebouwing</code>, <code>water</code>, "
    "<code>greppel</code> en <code>baggervak</code> (inclusief hun "
    "onderliggende objecten) én de OG-objecten <code>weg</code> en "
    "<code>zone</code> (inclusief hun onderliggende objecten) én de "
    "fase-objecten in OG (Fase1 t/m Fase7) "
    "bewust het lijntype <code>CONTINUOUS</code> als vervallen lijntype "
    "hebben — die worden niet gemeld. Hetzelfde geldt voor de takken "
    "<code>HYDRAULIEKVORM_SCHEMA</code> en <code>PNEUMATIEKVORM_SCHEMA</code> "
    "(inclusief hun onderliggende objecten) en voor de losse objecten "
    "<code>GRENS_VLAKAFSLUITER</code> en <code>GRENS_WIJK</code>.")

_D_LTVMIS = (
    "Vervallen lijntype buiten lt_v: een lijntype waarvan de naam met "
    "<code>V-</code> begint is een vervallen lijntype en hoort uitsluitend in de "
    "kolom <code>lt_v</code> te staan. De kolommen <code>lt_b</code>, "
    "<code>lt_n</code> en <code>lt_t</code> (begin-, nieuwe- en tijdelijke fase) "
    "mogen dus géén <code>V-…</code>-waarde bevatten; staat daar toch een "
    "<code>V-</code>-lijntype, dan is dat een fout.")

_D_VERBKLEUR = (
    "Verboden kleur: kleurnummer <code>50</code> mag niet meer gebruikt worden. "
    "Alle kleur-kolommen (<code>kl_*</code>) van de objectentabel worden "
    "gecontroleerd; staat er in een cel kleur <code>50</code>, dan is dat een "
    "fout en moet er een andere kleur gekozen worden.")

_D_KLEURGELDIG = (
    "Kleur geldig: elke gevulde kleur-cel (<code>kl_*</code>) moet een geldige "
    "kleur bevatten — een AutoCAD-kleurindex <code>1–255</code> of een "
    "RGB-tripel <code>r,g,b</code> (elk component 0–255). Een leeg veld "
    "betekent 'niet tekenen' en is toegestaan; een losse <code>0</code> is dat "
    "NIET (dan hoort het veld leeg te zijn). Zo worden o.a. kleur <code>0</code> "
    "en per ongeluk in een kleurkolom belande waarden (bv. een lijntype-naam) "
    "gevangen.")

_D_VERWSCALE = (
    "VERWIJDEREN-scrap: elk vervallen lijntype (kolom <code>fase</code> = V) "
    "kreeg bij de transitie een scrap met de shape <code>VERWIJDEREN2</code> uit "
    "<code>NLCS.shx</code> op schaal 0.5. <b>FOUT</b> (telt mee in het overzicht): "
    "<code>VERWIJDEREN1</code> wordt gebruikt — dat moet <code>VERWIJDEREN2</code> "
    "zijn; of er staat een VERWIJDEREN-scrap op een niet-vervallen lijntype — een "
    "VERWIJDEREN mag alléén bij <code>fase</code> = V. <b>WAARSCHUWING</b> (geen "
    "fout-vinkje): de <code>s=</code>-waarde in het <code>[VERWIJDEREN2,…]</code>-"
    "segment is niet 0.5, er staat een verticale <code>y=</code>-verschuiving in "
    "(scraps niet gecentreerd), of er is geen VERWIJDEREN2. Een horizontale "
    "<code>x=</code>-offset is prima en blijft ongemoeid. Uitgezonderd van de "
    "schaalcontrole (bewust afwijkende opzet): het lijntype "
    "<code>V-GR-PLANTSOEN-SO</code>.")


def _desc(card_html: str, text: str) -> str:
    """Voeg de beschrijvende tekst (uit 2.md) toe als <p class="ctrldesc"> direct
    onder de <h2> van een controle-kaart. Werkt ook op _skip_card."""
    if not text or "</h2>" not in card_html:
        return card_html
    return card_html.replace(
        "</h2>", f'</h2>\n<p class="ctrldesc">{text}</p>', 1)


_RE_H2 = _re.compile(r'<h2[^>]*>(.*?)</h2>', _re.DOTALL)
_RE_TR = _re.compile(r'<tr>(.*?)</tr>', _re.DOTALL)
# Alléén exact class="hg" telt als foutregel (net als findings_by_hoofdgroep);
# 'hg info'-regels (waarschuwingen) matchen dit patroon bewust niet.
_RE_HG_CELL = _re.compile(r'<td class="hg">([^<]*)</td>')
# 'hg info' → waarschuwingsregels (tellen niet als fout).
_RE_HG_INFO_CELL = _re.compile(r'<td class="hg info">([^<]*)</td>')
_RE_TD = _re.compile(r'<td[^>]*>(.*?)</td>', _re.DOTALL)
_RE_TAGS = _re.compile(r'<[^>]+>')
_RE_SECT = _re.compile(r'<h1 class="sect"[^>]*>(.*?)</h1>', _re.DOTALL)


def _plain(html: str) -> str:
    """HTML-fragment → platte tekst (tags weg, entiteiten simpel terug, witruimte
    genormaliseerd)."""
    t = _RE_TAGS.sub("", html or "")
    t = (t.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
          .replace("&middot;", "·").replace("&nbsp;", " ").replace("&#39;", "'")
          .replace("&quot;", '"'))
    return " ".join(t.split())


def _collect_hg_groups(sections: list, cell_re) -> dict:
    """Verzamel per hoofdgroep-code de regels uit de al-gerenderde secties.

    `cell_re` bepaalt welke rijen meetellen: exact ``class="hg"`` voor fouten,
    ``class="hg info"`` voor waarschuwingen. Per regel bewaren we de sectie
    (Objecten/Symbolen/…), de controle (de <h2> van de kaart) en de melding
    (de overige cellen als platte tekst). Geeft {code: [{sect,check,msg}, …]}."""
    groups: dict = {}
    for sect_html in sections:
        ms = _RE_SECT.search(sect_html)
        sect = _plain(ms.group(1)) if ms else ""
        # Kaarten bevatten geneste <div>'s (o.a. _kpi_boxes: <div class="kpi">
        # <div class="box">…</div>…</div>), dus een non-greedy </div>-match zou
        # de kaart vóór de findings-tabel afkappen. Splits daarom op de
        # kaart-grens: elk stuk ná de eerste bevat precies één kaart.
        for card in sect_html.split('<div class="card"')[1:]:
            hm = _RE_H2.search(card)
            check = _plain(hm.group(1)) if hm else ""
            for tm in _RE_TR.finditer(card):
                row = tm.group(1)
                cell = cell_re.search(row)
                if not cell:
                    continue
                code = cell.group(1).strip().upper()
                if not code:
                    continue
                # melding = de overige cellen (de hg-cel eruit) als platte tekst
                rest = row.replace(cell.group(0), "", 1)
                parts = [_plain(td) for td in _RE_TD.findall(rest)]
                msg = " · ".join(p for p in parts if p)
                groups.setdefault(code, []).append(
                    {"sect": sect, "check": check, "msg": msg})
    return groups


def _hoofdgroep_overview(sections: list) -> tuple:
    """Bouw uit de al-gerenderde controle-secties een overzicht per hoofdgroep.

    Elke foutregel rendert als ``<tr>…<td class="hg">CODE</td>…</tr>`` (via
    _hg_table met de standaard-class 'hg'); waarschuwingen ('hg info') tellen
    NIET mee — precies dezelfde regel als findings_by_hoofdgroep, zodat de
    aantallen hier en de vinkjes in het publicatie-overzicht overeenkomen.

    Geeft terug: (overzicht_html, [(code, aantal), …] gesorteerd op code). Zonder
    fouten: ("", [])."""
    groups = _collect_hg_groups(sections, _RE_HG_CELL)
    if not groups:
        return "", []

    order = sorted(groups.items())
    counts = [(code, len(items)) for code, items in order]

    out = ['<h1 class="sect" id="overzicht-hg">Fouten per hoofdgroep</h1>',
           '<p class="sectnote">Alle foutmeldingen gegroepeerd per hoofdgroep. '
           'Waarschuwingen (zoals afwijkende VERWIJDEREN2-schaal of kleine '
           'letters) tellen niet als fout en staan hier niet bij.</p>']
    for code, items in order:
        out.append(f'<div class="card hgblock" id="hg-{_esc(code)}">')
        out.append(f'<h2>{_esc(code)} <span class="hgcount">{len(items)} '
                   f'fout(en)</span> <a class="toplink" href="#overzicht-hg">'
                   f'&uarr; overzicht</a></h2>')
        rows = "".join(
            f'<tr><td class="loc">{_esc(it["sect"])}</td>'
            f'<td>{_esc(it["check"])}</td>'
            f'<td>{_esc(it["msg"])}</td></tr>'
            for it in items)
        out.append('<div class="tablescroll">\n<table class="otab">\n<thead>\n'
                   '<tr><th>tabel</th><th>controle</th><th>melding</th></tr>\n'
                   '</thead>\n<tbody>\n' + rows + '\n</tbody>\n</table>\n</div>')
        out.append('</div>')
    return "\n".join(out), counts


def _waarschuwing_overview(sections: list) -> tuple:
    """Zoals _hoofdgroep_overview, maar voor waarschuwingsregels ('hg info').

    Toont per hoofdgroep de controle + melding. De 'tabel'-kolom vervalt: alle
    waarschuwingen staan in dezelfde sectie, dus die kolom zou niets toevoegen.

    Geeft terug: (overzicht_html, [(code, aantal), …]). Zonder waarschuwingen:
    ("", [])."""
    groups = _collect_hg_groups(sections, _RE_HG_INFO_CELL)
    if not groups:
        return "", []

    order = sorted(groups.items())
    counts = [(code, len(items)) for code, items in order]

    out = ['<h1 class="sect" id="overzicht-hg-warn">Waarschuwingen per '
           'hoofdgroep</h1>',
           '<p class="sectnote">Alle waarschuwingen gegroepeerd per hoofdgroep. '
           'Dit zijn aandachtspunten die NIET als fout tellen in het '
           'publicatie-overzicht.</p>']
    for code, items in order:
        out.append(f'<div class="card hgblock warnblock" id="hgw-{_esc(code)}">')
        out.append(f'<h2>{_esc(code)} <span class="hgcount">{len(items)} '
                   f'waarschuwing(en)</span> <a class="toplink" '
                   f'href="#overzicht-hg-warn">&uarr; overzicht</a></h2>')
        rows = "".join(
            f'<tr><td class="loc">{_esc(it["check"])}</td>'
            f'<td>{_esc(it["msg"])}</td></tr>'
            for it in items)
        out.append('<div class="tablescroll">\n<table class="otab">\n<thead>\n'
                   '<tr><th>controle</th><th>melding</th></tr>\n'
                   '</thead>\n<tbody>\n' + rows + '\n</tbody>\n</table>\n</div>')
        out.append('</div>')
    return "\n".join(out), counts


def build_all_checks_html(data: dict, version_new: str = "") -> str:
    """Eén gecombineerd controle-rapport met alle kwaliteitscontroles, ingedeeld
    per tabel in de volgorde van docs/managementmanual/2.md. Elke findings-tabel
    heeft een sorteerbare kolom 'hoofdgroep' vooraan.

    `data` bevat de ruwe controle-resultaten (zie ot_gui.ControlesTab._gather):
      tree, fasevis, elemlink, elemfill, ltvmis, verbkleur, lijnusage, arcverkl, arclen, vrklkort, lijndef, lijnstijl, verwscale, dwg  -> dict|None
      id       -> {soort: id-section|None}
      optie    -> {soort: optie-section|None}
      nameuri  -> {soort: analyze_name_uri-dict|None}
      searchcov, searchmin, dup, special -> {soort: section|None}
    Soort ∈ {objecten, symbolen, arceringen, lijntypes}."""
    idd = data.get("id", {})
    opt = data.get("optie", {})
    cov = data.get("searchcov", {})
    smin = data.get("searchmin", {})
    dup = data.get("dup", {})
    nu = data.get("nameuri", {})
    spec = data.get("special", {})

    sections = []

    # -- OBJECTEN (Controle objectentabel) ---------------------------------
    obj = ['<h1 class="sect" id="objecten">Objecten</h1>',
           '<p class="sectnote">Controle objectentabel — in de volgorde van de '
           'managementhandleiding.</p>',
           _desc(_c_object_tree(data.get("tree")), _D_OBJECTENBOOM),
           _desc(_c_fasevis(data.get("fasevis")), _D_FASEVIS),
           _desc(_c_lineweight(data.get("lwfill")), _D_LWFILL),
           _desc(_c_linetype(data.get("ltfill")), _D_LTFILL),
           _desc(_c_id(idd.get("obj")), _D_ID),
           _desc(_c_duplicate(dup.get("objecten")), _D_DUP),
           _desc(_c_name_uri(nu.get("obj")), _D_NAMEURI),
           _desc(_c_element_link(data.get("elemlink")), _D_ELEMLINK),
           _desc(_c_missing(data.get("elemfill"), "Element gevuld",
                            ("objecten", "gevuld", "leeg"),
                            "Elk object heeft minimaal één waarde in de kolom "
                            "element.", "<th>object</th>"), _D_ELEMFILL),
           _desc(_c_lt_v_misplaatst(data.get("ltvmis")), _D_LTVMIS),
           _desc(_c_verboden_kleur(data.get("verbkleur")), _D_VERBKLEUR),
           _desc(_c_kleur_geldig(data.get("kleurgeldig")), _D_KLEURGELDIG)]
    if smin.get("symbolen") or smin.get("arceringen"):
        obj.append(_desc(_c_searchmin(smin.get("symbolen")), _D_ZOEKTERM_MIN))
        obj.append(_desc(_c_searchmin(smin.get("arceringen")), _D_ZOEKTERM_MIN))
    else:
        obj.append(_desc(_skip_card("Zoekterm-treffers"), _D_ZOEKTERM_MIN))
    obj.append(_desc(_c_special(spec.get("objecten")), _D_SPECIAL))
    sections.append("\n".join(obj))

    # -- SYMBOLEN (Controle symbolentabel) ---------------------------------
    sym = ['<h1 class="sect" id="symbolen">Symbolen</h1>',
           '<p class="sectnote">Controle symbolentabel.</p>',
           _desc(_c_searchcov(cov.get("symbolen")), _D_SEARCHCOV_SYM),
           _desc(_c_optie_fase(opt.get("symbolen")), _D_OPTIEFASE),
           _desc(_c_id(idd.get("sym")), _D_ID),
           _desc(_c_duplicate(dup.get("symbolen")), _D_DUP),
           _desc(_c_name_uri(nu.get("sym")), _D_NAMEURI),
           _desc(_c_special(spec.get("symbolen")), _D_SPECIAL),
           _desc(_c_dwg(data.get("dwg")), _D_DWG)]
    sections.append("\n".join(sym))

    # -- ARCERINGEN (Controle arceringentabel) -----------------------------
    arc = ['<h1 class="sect" id="arceringen">Arceringen</h1>',
           '<p class="sectnote">Controle arceringentabel.</p>',
           _desc(_c_searchcov(cov.get("arceringen")), _D_SEARCHCOV_ARC),
           _desc(_c_optie_fase(opt.get("arceringen")), _D_OPTIEFASE),
           _desc(_c_id(idd.get("arc")), _D_ID),
           _desc(_c_duplicate(dup.get("arceringen")), _D_DUP),
           _desc(_c_name_uri(nu.get("arc")), _D_NAMEURI),
           _desc(_c_special(spec.get("arceringen")), _D_SPECIAL),
           _desc(_c_missing(data.get("arcverkl"), "Verklaring",
                            ("arceringen", "met verklaring", "zonder verklaring"),
                            "Elke arcering heeft een verklaring (vrkl_lang).",
                            "<th>arcering</th>"), _D_VERKLARING),
           _desc(_c_arc_length(data.get("arclen")), _D_NAAMLENGTE),
           _desc(_c_arc_vrkl_kort(data.get("vrklkort")), _D_VRKLKORT)]
    sections.append("\n".join(arc))

    # -- LIJNTYPES (Controle lijntypetabel) --------------------------------
    lijn = ['<h1 class="sect" id="lijntypes">Lijntypes</h1>',
            '<p class="sectnote">Controle lijntypetabel.</p>',
            _desc(_c_lijntype_usage(data.get("lijnusage")), _D_LIJNUSAGE),
            _desc(_c_optie_fase(opt.get("lijntypes")), _D_OPTIEFASE),
            _desc(_c_id(idd.get("lijn")), _D_ID),
            _desc(_c_duplicate(dup.get("lijntypes")), _D_DUP),
            _desc(_c_name_uri(nu.get("lijn")), _D_NAMEURI),
            _desc(_c_special(spec.get("lijntypes")), _D_SPECIAL),
            _desc(_c_missing(data.get("lijndef"), "AutoCAD-definitie",
                             ("lijntypes", "met definitie", "zonder definitie"),
                             "Elk lijntype heeft een AutoCAD-definitie (autocaddef); "
                             "CONTINUOUS/V-CONTINUOUS-SO overgeslagen.",
                             "<th>lijntype</th>"), _D_AUTOCADDEF),
            _desc(_c_lijnstijl_inhoud(data.get("lijnstijl")), _D_LIJNSTIJL)]
    sections.append("\n".join(lijn))

    # -- WAARSCHUWINGEN (apart, helemaal onderaan) -------------------------
    # Aandachtspunten die NIET als fout tellen (hg info): ze staan los onderaan
    # zodat hun (vaak vele) meldingen de fout-controles hierboven niet overstemmen.
    waarsch = ['<h1 class="sect" id="waarschuwingen">Waarschuwingen</h1>',
               '<p class="sectnote">Aandachtspunten die NIET als fout tellen in het '
               'publicatie-overzicht (geen fout-vinkje). Bewust apart onderaan gezet '
               'zodat ze de controles hierboven niet overstemmen.</p>',
               _desc(_c_lt_v_vervallen(data.get("ltv")), _D_LTV),
               _desc(_c_verwijderen_scale(data.get("verwscale")), _D_VERWSCALE)]
    waarsch_html = "\n".join(waarsch)

    ver = f" &middot; versie {_esc(version_new)}" if version_new else ""
    toc = ('<div class="toc"><a href="#objecten">Objecten</a>'
           '<a href="#symbolen">Symbolen</a><a href="#arceringen">Arceringen</a>'
           '<a href="#lijntypes">Lijntypes</a>')

    # Overzicht per hoofdgroep uit de al-gerenderde secties (alleen fouten). De
    # waarschuwingen-sectie zit bewust NIET in `sections`, dus die telt hier niet
    # mee (en zou als 'hg info' sowieso al niet meetellen).
    overview_html, hg_counts = _hoofdgroep_overview(sections)
    if hg_counts:
        toc += '<a href="#overzicht-hg">Fouten per hoofdgroep</a>'
    toc += '<a href="#waarschuwingen" class="warn-link">Waarschuwingen</a>'
    # Waarschuwingen per hoofdgroep (uit de aparte waarschuwingen-sectie).
    warn_overview_html, warn_counts = _waarschuwing_overview([waarsch_html])
    if warn_counts:
        toc += ('<a href="#overzicht-hg-warn" class="warn-link">'
                'Waarschuwingen per hoofdgroep</a>')
    toc += "</div>"

    # Klikbare balk met de hoofdgroepen die fouten hebben → spring naar het blok.
    hgnav = ""
    if hg_counts:
        links = "".join(
            f'<a href="#hg-{_esc(code)}">{_esc(code)} '
            f'<span class="n">{n}</span></a>'
            for code, n in hg_counts)
        hgnav = ('<div class="hgnav"><span class="hgnav-lbl">Hoofdgroepen met '
                 'fouten:</span>' + links + '</div>\n')
    # Idem voor de waarschuwingen → spring naar het waarschuwings-blok (#hgw-…).
    if warn_counts:
        wlinks = "".join(
            f'<a href="#hgw-{_esc(code)}">{_esc(code)} '
            f'<span class="n">{n}</span></a>'
            for code, n in warn_counts)
        hgnav += ('<div class="hgnav warn"><span class="hgnav-lbl">Hoofdgroepen '
                  'met waarschuwingen:</span>' + wlinks + '</div>\n')

    body = "\n".join(sections)
    if overview_html:
        body += "\n" + overview_html
    # Waarschuwingen helemaal onderaan, ná het fouten-overzicht.
    body += "\n" + waarsch_html
    # …en daaronder het waarschuwingen-per-hoofdgroep-overzicht.
    if warn_overview_html:
        body += "\n" + warn_overview_html
    return (
        _shell_head("Controles", extra_style=_CHECK_STYLE + _ALL_STYLE, cdn=False)
        + f'<div class="wrap">\n<p class="info">Alle kwaliteitscontroles in de '
          f'volgorde van de managementhandleiding{ver}. Klik op een kolomkop om '
          f'te sorteren (bijv. op hoofdgroep).</p>\n'
        + toc + "\n" + hgnav + body + '\n</div>\n'
        + _ALL_SORT_JS
        + _FOOTER
    )


def build_objecten_checks_html(data: dict, version_new: str = "") -> str:
    """Controle-rapport met ALLEEN de objectentabel-controles (voor de headless
    objecten-controle-skill). Zelfde kaarten, opmaak en 'fouten per hoofdgroep'-
    overzicht als build_all_checks_html, maar zonder de symbolen/arceringen/
    lijntypes-secties. `data` bevat dezelfde objecten-sleutels als daar:
      tree, fasevis, lwfill, ltfill, elemlink, elemfill, ltvmis, ltv, verbkleur,
      kleurgeldig -> dict|None; id/dup/special -> {soort: section|None}."""
    idd = data.get("id", {})
    dup = data.get("dup", {})
    spec = data.get("special", {})

    obj = ['<h1 class="sect" id="objecten">Objecten</h1>',
           '<p class="sectnote">Controle objectentabel — in de volgorde van de '
           'managementhandleiding.</p>',
           _desc(_c_object_tree(data.get("tree")), _D_OBJECTENBOOM),
           _desc(_c_fasevis(data.get("fasevis")), _D_FASEVIS),
           _desc(_c_lineweight(data.get("lwfill")), _D_LWFILL),
           _desc(_c_linetype(data.get("ltfill")), _D_LTFILL),
           _desc(_c_id(idd.get("obj")), _D_ID),
           _desc(_c_duplicate(dup.get("objecten")), _D_DUP),
           _desc(_c_element_link(data.get("elemlink")), _D_ELEMLINK),
           _desc(_c_missing(data.get("elemfill"), "Element gevuld",
                            ("objecten", "gevuld", "leeg"),
                            "Elk object heeft minimaal één waarde in de kolom "
                            "element.", "<th>object</th>"), _D_ELEMFILL),
           _desc(_c_lt_v_misplaatst(data.get("ltvmis")), _D_LTVMIS),
           _desc(_c_verboden_kleur(data.get("verbkleur")), _D_VERBKLEUR),
           _desc(_c_kleur_geldig(data.get("kleurgeldig")), _D_KLEURGELDIG),
           _desc(_c_special(spec.get("objecten")), _D_SPECIAL)]
    sections = ["\n".join(obj)]

    waarsch = ['<h1 class="sect" id="waarschuwingen">Waarschuwingen</h1>',
               '<p class="sectnote">Aandachtspunten die NIET als fout tellen in '
               'het overzicht (geen fout-vinkje).</p>',
               _desc(_c_lt_v_vervallen(data.get("ltv")), _D_LTV)]
    waarsch_html = "\n".join(waarsch)

    ver = f" &middot; versie {_esc(version_new)}" if version_new else ""
    toc = '<div class="toc"><a href="#objecten">Objecten</a>'
    overview_html, hg_counts = _hoofdgroep_overview(sections)
    if hg_counts:
        toc += '<a href="#overzicht-hg">Fouten per hoofdgroep</a>'
    toc += '<a href="#waarschuwingen" class="warn-link">Waarschuwingen</a>'
    warn_overview_html, warn_counts = _waarschuwing_overview([waarsch_html])
    if warn_counts:
        toc += ('<a href="#overzicht-hg-warn" class="warn-link">'
                'Waarschuwingen per hoofdgroep</a>')
    toc += "</div>"

    hgnav = ""
    if hg_counts:
        links = "".join(
            f'<a href="#hg-{_esc(code)}">{_esc(code)} '
            f'<span class="n">{n}</span></a>' for code, n in hg_counts)
        hgnav = ('<div class="hgnav"><span class="hgnav-lbl">Hoofdgroepen met '
                 'fouten:</span>' + links + '</div>\n')
    if warn_counts:
        wlinks = "".join(
            f'<a href="#hgw-{_esc(code)}">{_esc(code)} '
            f'<span class="n">{n}</span></a>' for code, n in warn_counts)
        hgnav += ('<div class="hgnav warn"><span class="hgnav-lbl">Hoofdgroepen '
                  'met waarschuwingen:</span>' + wlinks + '</div>\n')

    body = "\n".join(sections)
    if overview_html:
        body += "\n" + overview_html
    body += "\n" + waarsch_html
    if warn_overview_html:
        body += "\n" + warn_overview_html
    return (
        _shell_head("Objecten-controle", extra_style=_CHECK_STYLE + _ALL_STYLE,
                    cdn=False)
        + f'<div class="wrap">\n<p class="info">Kwaliteitscontroles op de '
          f'objectentabel{ver}. Klik op een kolomkop om te sorteren (bijv. op '
          f'hoofdgroep).</p>\n'
        + toc + "\n" + hgnav + body + '\n</div>\n'
        + _ALL_SORT_JS
        + _FOOTER
    )
