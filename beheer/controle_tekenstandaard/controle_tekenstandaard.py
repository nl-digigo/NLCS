"""controle_tekenstandaard.py - headless kwaliteitscontrole van ALLE NLCS-
tekenstandaard-tabellen (objecten, symbolen, arceringen, lijntypes).

Draait dezelfde controles als het tabblad "Controles + Overzicht" van
NLCS-Changelog (de knop "Draai alle controles → HTML") en schrijft één
HTML-rapport via `ot_html.build_all_checks_html` - zonder de GUI, zodat Claude
het rechtstreeks kan draaien. De controles + de HTML-opbouw komen 1-op-1 uit de
changelog-engine (`ot_compare` + `ot_html`); hier wordt niets gekopieerd, alleen
headless samengesteld (dezelfde profielen als ot_gui.ControlesTab._gather).

Het is een controle van ÉÉN (de nieuwe) publicatie: de vorige-versie-bronnen
blijven leeg, net als bij /objecten-controle. De bronlocaties staan in een klein
markdown-configbestand (`locaties.md`) zodat de gebruiker ze zelf kan aanpassen.

Subcommando's:
  config [--config PATH] [--force]            # maak/toon het configbestand
  run    [--config PATH] [--out PATH] [--open]

Engine-modules (`ot_compare`, `ot_html`) staan in de zustermap
`beheer/objectentabellen_changelog/`; in de .exe zijn ze meegebundeld.
"""

import argparse
import glob
import os
import re
import sys


# --- engine-modules importeren (uit de changelog-tool) ----------------------
def _import_engine():
    """Importeer ot_compare + ot_html. In de .exe meegebundeld; als script
    liggen ze in de zustermap objectentabellen_changelog/. (ot_gui wordt NIET
    geïmporteerd: dat trekt tkinter mee; de profielen staan hieronder inline.)"""
    try:
        import ot_compare, ot_html          # noqa: F401 (gebundeld in de exe)
        return ot_compare, ot_html
    except ModuleNotFoundError:
        here = os.path.dirname(os.path.abspath(__file__))
        sib = os.path.join(here, "..", "objectentabellen_changelog")
        sys.path.insert(0, os.path.abspath(sib))
        import ot_compare, ot_html          # noqa: F401
        return ot_compare, ot_html


# --- profielen (identiek aan ot_gui) ----------------------------------------
_LIJN_ID_EXCLUDE = {"match_col": "omschrijving",
                    "values": {"CONTINUOUS", "V-CONTINUOUS-SO"}}
_LIJN_DEF_EXCLUDE = ("CONTINUOUS", "V-CONTINUOUS-SO")

# (key, label, new_key, old_key, id_col, uri_col, woord, exclude, name_col, scope_col, scope_strip)
_ID_PROFILES = [
    ("obj",  "Objecten",   "obj_new",  "obj_old",  "id_nummer", "objectURI",   "objecten",   None,             "omschrijving", "hoofdgroep",   False),
    ("sym",  "Symbolen",   "sym_new",  "sym_old",  "id",        "symboolURI",  "symbolen",   None,             "symbool",      "sbibliotheek", True),
    ("arc",  "Arceringen", "arc_new",  "arc_old",  "id",        "arceringURI", "arceringen", None,             "arcering",     "abibliotheek", True),
    ("lijn", "Lijntypes",  "lijn_new", "lijn_old", "id",        "lijntypeURI", "lijntypes",  _LIJN_ID_EXCLUDE, "omschrijving", "hoofdgroep",   False),
]

# (key, new_key, old_key, name_col, uri_col, hoofd_col, exclude)
_NAME_URI_PROFILES = [
    ("obj",  "obj_new",  "obj_old",  "omschrijving", "objectURI",   "",             None),
    ("sym",  "sym_new",  "sym_old",  "symbool",      "symboolURI",  "sbibliotheek", None),
    ("arc",  "arc_new",  "arc_old",  "arcering",     "arceringURI", "abibliotheek", None),
    ("lijn", "lijn_new", "lijn_old", "omschrijving", "lijntypeURI", "hoofdgroep",   _LIJN_ID_EXCLUDE),
]

# optie/fase (symbolen, lijntypes, arceringen): (key, label, new_key, name_col, exclude)
_NAME_PROFILES = [
    ("sym",  "Symbolen",   "sym_new",  "symbool",      ()),
    ("lijn", "Lijntypes",  "lijn_new", "omschrijving", ("CONTINUOUS", "V-CONTINUOUS-SO")),
    ("arc",  "Arceringen", "arc_new",  "arcering",     ()),
]

# zoekterm-dekking / zoekterm-treffers: (name_key, name_col, obj_col, label)
_SEARCH_SOORTEN = [
    ("sym_new", "symbool",  "sobject", "symbolen"),
    ("arc_new", "arcering", "aobject", "arceringen"),
]

# dubbele namen / speciale tekens: (name_key, name_col, label)
_NAAM_SOORTEN = [
    ("obj_new",  "omschrijving", "objecten"),
    ("sym_new",  "symbool",      "symbolen"),
    ("lijn_new", "omschrijving", "lijntypes"),
    ("arc_new",  "arcering",     "arceringen"),
]


# --- configbestand (locaties.md) --------------------------------------------
DEFAULT_TABELLEN = (r"C:\Users\100289\OneDrive - CROW\Documents\GitHub"
                    r"\NLCSacc\tabellen")
DEFAULT_OBJECTEN = os.path.join(DEFAULT_TABELLEN, "objectentabellen")
DEFAULT_VERSIE = "5-2"


def _default_config_text() -> str:
    return (
        "# Controle tekenstandaard \u2014 locaties\n"
        "\n"
        "Pas hieronder de paden aan en **sla op**. De controle draait alle\n"
        "kwaliteitscontroles op objecten, symbolen, arceringen en lijntypes.\n"
        "\n"
        f"- **Objectentabellen:** `{DEFAULT_OBJECTEN}`\n"
        f"- **Tabellen:** `{DEFAULT_TABELLEN}`\n"
        "- **DWG-symbolen:** ``\n"
        f"- **Versie:** `{DEFAULT_VERSIE}`\n"
        "\n"
        "> **Objectentabellen** = de map met de per-hoofdgroep `objecten-<HG>-"
        "<versie>.csv`.\n"
        "> **Tabellen** = de map met de losse `symbolen-<versie>.csv`, "
        "`arceringen-<versie>.csv`\n"
        "> en `lijntypes-<versie>.csv` (bv. `...\\NLCSacc\\tabellen`).\n"
        "> **DWG-symbolen** (optioneel) = map met de `.dwg`-symboolbestanden; "
        "leeg = die\n"
        "> controle overslaan. **Versie** komt in de titel/bestandsnaam en kiest "
        "het juiste\n"
        "> `<onderwerp>-<versie>.csv`.\n"
    )


def _base_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _resolve_config(path):
    return os.path.abspath(path) if path else os.path.join(_base_dir(),
                                                            "locaties.md")


def _ensure_config(path, force=False) -> bool:
    if force or not os.path.isfile(path):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(_default_config_text())
        return True
    return False


def _parse_config(path):
    """Lees Objectentabellen / Tabellen / DWG-symbolen / Versie uit de markdown."""
    def _clean(s: str) -> str:
        return re.sub(r"[`*]", "", s).strip()

    obj_dir = tab_dir = dwg_dir = ""
    versie = DEFAULT_VERSIE
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = re.search(r"Objectentabellen\s*:\**\s*(.*)", line, re.I)
            if m:
                obj_dir = _clean(m.group(1))
                continue
            m = re.search(r"Tabellen\s*:\**\s*(.*)", line, re.I)
            if m:
                tab_dir = _clean(m.group(1))
                continue
            m = re.search(r"DWG-symbolen\s*:\**\s*(.*)", line, re.I)
            if m:
                dwg_dir = _clean(m.group(1))
                continue
            m = re.search(r"Versie\s*:\**\s*(.*)", line, re.I)
            if m:
                versie = _clean(m.group(1)) or DEFAULT_VERSIE
    return obj_dir, tab_dir, dwg_dir, versie


# --- bron-resolver (zoals ot_gui.table_src) ---------------------------------
_SUBJECT_BY_KEY = {"sym_new": "symbolen", "arc_new": "arceringen",
                   "lijn_new": "lijntypes"}


def _make_table_src(obj_dir, tab_dir, dwg_dir, versie):
    """Geef een functie key -> bronpad. obj_* => per-HG objectenmap;
    sym/arc/lijn => het losse <onderwerp>-<versie>.csv in de tabellen-map;
    dwg_new => de .dwg-map; *_old => leeg (controle van één versie)."""
    vdash = (versie or "").replace(".", "-")

    def pick(subject):
        if not tab_dir or not os.path.isdir(tab_dir):
            return ""
        pref = os.path.join(tab_dir, f"{subject}-{vdash}.csv")
        if vdash and os.path.isfile(pref):
            return pref
        cands = sorted(glob.glob(os.path.join(tab_dir, f"{subject}-*.csv")))
        return cands[0] if cands else ""

    def table_src(key):
        if key == "obj_new":
            return obj_dir
        if key == "dwg_new":
            return dwg_dir
        if key.endswith("_old"):
            return ""
        subj = _SUBJECT_BY_KEY.get(key)
        return pick(subj) if subj else ""

    return table_src


# --- controles draaien -------------------------------------------------------
def _safe(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except Exception as e:      # pragma: no cover - defensief
        print(f"  (controle {getattr(fn, '__name__', fn)} overgeslagen: {e})",
              file=sys.stderr)
        return None


def _valid(p) -> bool:
    return bool(p) and (os.path.isdir(p) or os.path.isfile(p))


def _gather(oc, src) -> dict:
    """Verzamel de ruwe controle-resultaten. 1-op-1 dezelfde aanroepen als
    ot_gui.ControlesTab._gather, maar met lege vorige-versie-bronnen."""

    # -- ID-controle per soort (gewrapt zoals _c_id verwacht) --
    id_map = {}
    for (key, label, nk, ok, id_col, uri_col, woord, exclude, name_col,
         scope_col, scope_strip) in _ID_PROFILES:
        ns = src(nk)
        if not _valid(ns):
            id_map[key] = {"key": key, "label": label, "id_col": id_col,
                           "woord": woord, "skipped": True, "res": None}
            continue
        res = _safe(oc.analyze_ids, ns, src(ok), id_col, uri_col,
                    exclude=exclude, name_col=name_col, scope_col=scope_col,
                    scope_strip=scope_strip)
        id_map[key] = {"key": key, "label": label, "id_col": id_col,
                       "woord": woord, "skipped": res is None, "res": res}

    # -- optie/fase per soort --
    opt_map = {}
    for key, label, nk, name_col, excl in _NAME_PROFILES:
        s = src(nk)
        if not _valid(s):
            opt_map[label.lower()] = {"label": label, "skipped": True,
                                      "violations": []}
            continue
        viol = _safe(oc.check_fase_optie, s, name_col, exclude_names=excl) or []
        opt_map[label.lower()] = {"label": label, "skipped": False,
                                  "violations": viol}

    # -- naam<->URI per soort --
    nu_map = {}
    for key, nk, ok, name_col, uri_col, hcol, exc in _NAME_URI_PROFILES:
        ns, os_ = src(nk), src(ok)
        if not _valid(ns) and not _valid(os_):
            nu_map[key] = None
        else:
            nu_map[key] = _safe(oc.analyze_name_uri, ns, os_, name_col, uri_col,
                                hoofd_col=hcol, exclude=exc)

    # -- zoekterm-dekking / -treffers (sym+arc tegen objecten) --
    obj = src("obj_new")
    cov_map, smin_map = {}, {}
    if _valid(obj):
        for nk, name_col, obj_col, label in _SEARCH_SOORTEN:
            s = src(nk)
            if not _valid(s):
                continue
            rc = _safe(oc.check_searchterm_coverage, s, obj, name_col, obj_col)
            if rc is not None:
                rc["label"] = label
                cov_map[label] = rc
            rm = _safe(oc.check_searchterm_min, obj, s, obj_col, name_col)
            if rm is not None:
                rm["label"] = label
                smin_map[label] = rm

    # -- dubbele namen / speciale tekens per soort --
    dup_map, spec_map = {}, {}
    for nk, name_col, label in _NAAM_SOORTEN:
        s = src(nk)
        if not _valid(s):
            continue
        rd = _safe(oc.check_duplicate_names, s, name_col)
        if rd is not None:
            rd["label"] = label
            dup_map[label] = rd
        hg_allowed = (getattr(oc, "OBJECT_SPECIAL_CHAR_UITZONDERINGEN", None)
                      if label == "objecten" else None)
        rs = _safe(oc.check_special_chars, s, name_col, hg_allowed=hg_allowed)
        if rs is not None:
            rs["label"] = label
            spec_map[label] = rs

    dwg_dir = src("dwg_new")
    return {
        "tree":        _safe(oc.check_object_tree, obj) if _valid(obj) else None,
        "fasevis":     _safe(oc.check_fase_visualisatie, obj) if _valid(obj) else None,
        "lwfill":      _safe(oc.check_lineweight_filled, obj) if _valid(obj) else None,
        "ltfill":      _safe(oc.check_linetype_filled, obj) if _valid(obj) else None,
        "elemlink":    _safe(oc.check_element_object_link, obj) if _valid(obj) else None,
        "elemfill":    _safe(oc.check_element_filled, obj) if _valid(obj) else None,
        "ltv":         _safe(oc.check_lt_v_vervallen, obj) if _valid(obj) else None,
        "ltvmis":      _safe(oc.check_lt_v_misplaatst, obj) if _valid(obj) else None,
        "verbkleur":   _safe(oc.check_verboden_kleur, obj) if _valid(obj) else None,
        "kleurgeldig": _safe(oc.check_kleur_geldig, obj) if _valid(obj) else None,
        "lijnusage":   (_safe(oc.check_lijntype_usage, src("lijn_new"), obj)
                        if _valid(src("lijn_new")) and _valid(obj) else None),
        "arcverkl":    (_safe(oc.check_arcering_verklaring, src("arc_new"))
                        if _valid(src("arc_new")) else None),
        "arclen":      (_safe(oc.check_arcering_name_length, src("arc_new"))
                        if _valid(src("arc_new")) else None),
        "vrklkort":    (_safe(oc.check_arcering_vrkl_kort_single, src("arc_new"))
                        if _valid(src("arc_new")) else None),
        "lijndef":     (_safe(oc.check_lijntype_autocaddef, src("lijn_new"),
                              exclude_names=_LIJN_DEF_EXCLUDE)
                        if _valid(src("lijn_new")) else None),
        "lijnstijl":   (_safe(oc.check_lijnstijl_inhoud, src("lijn_new"),
                              exclude_names=_LIJN_DEF_EXCLUDE)
                        if _valid(src("lijn_new")) else None),
        "verwscale":   (_safe(oc.check_verwijderen_scale, src("lijn_new"))
                        if _valid(src("lijn_new")) else None),
        "dwg":         (_safe(oc.check_dwg_symbols, src("sym_new"), dwg_dir)
                        if _valid(src("sym_new")) and _valid(dwg_dir) else None),
        "id":        id_map,
        "optie":     opt_map,
        "nameuri":   nu_map,
        "searchcov": cov_map,
        "searchmin": smin_map,
        "dup":       dup_map,
        "special":   spec_map,
    }


# --- terminal-samenvatting ---------------------------------------------------
_ERR_KEYS = ("errors", "missing", "unexpected", "duplicates", "mismatches",
             "blanks_new", "blanks_old", "noninteger", "violations", "bad")


def _nfind(result, keys) -> int:
    if not isinstance(result, dict):
        return 0
    tot = 0
    for k in keys:
        v = result.get(k)
        if isinstance(v, list):
            tot += len(v)
        elif isinstance(v, int):
            tot += v
    return tot


def _summary(data, src):
    """(regels, fouten, waarschuwingen) voor de terminal. 'per soort'-controles
    worden over objecten/symbolen/arceringen/lijntypes opgeteld."""
    rows, fouten, waarsch = [], 0, 0

    def add(label, n, warn=False):
        nonlocal fouten, waarsch
        if warn:
            waarsch += n
        else:
            fouten += n
        rows.append((label, n, warn))

    # objecten-fouten
    add("Objectenboom",        _nfind(data.get("tree"), ("errors",)))
    add("Fasevisualisatie",    _nfind(data.get("fasevis"), ("missing", "unexpected")))
    add("Lijndikte gevuld",    _nfind(data.get("lwfill"), ("missing",)))
    add("Lijntype gevuld",     _nfind(data.get("ltfill"), ("missing",)))
    add("Element-koppeling",   _nfind(data.get("elemlink"), ("violations",)))
    add("Element gevuld",      _nfind(data.get("elemfill"), ("missing",)))
    add("Lijntype V-misplaatst", _nfind(data.get("ltvmis"), ("bad",)))
    add("Verboden kleur",      _nfind(data.get("verbkleur"), ("bad",)))
    add("Kleur geldig",        _nfind(data.get("kleurgeldig"), ("bad",)))
    # tabel-overstijgend
    add("Lijntype-gebruik",    _nfind(data.get("lijnusage"), _ERR_KEYS))
    add("Verklaring (arc)",    _nfind(data.get("arcverkl"), ("missing",)))
    add("Naamlengte (arc)",    _nfind(data.get("arclen"), _ERR_KEYS))
    add("vrkl_kort (arc)",     _nfind(data.get("vrklkort"), _ERR_KEYS))
    add("AutoCAD-definitie (lijn)", _nfind(data.get("lijndef"), ("missing",)))
    add("Lijnstijl-inhoud",    _nfind(data.get("lijnstijl"), ("errors",)))
    # per soort
    add("ID-controle",         sum(_nfind(s.get("res"), _ERR_KEYS)
                                   for s in data.get("id", {}).values()))
    add("Optie/fase",          sum(_nfind(s, ("violations",))
                                   for s in data.get("optie", {}).values()))
    add("Naam<->URI",          sum(_nfind(s, _ERR_KEYS)
                                   for s in data.get("nameuri", {}).values()))
    add("Zoekterm-dekking",    sum(_nfind(s, _ERR_KEYS)
                                   for s in data.get("searchcov", {}).values()))
    add("Zoekterm-treffers",   sum(_nfind(s, _ERR_KEYS)
                                   for s in data.get("searchmin", {}).values()))
    add("Dubbele namen",       sum(_nfind(s, ("duplicates",))
                                   for s in data.get("dup", {}).values()))
    add("Speciale tekens",     sum(_nfind(s, ("violations",))
                                   for s in data.get("special", {}).values()))
    # waarschuwingen (tellen niet als fout)
    add("Lijnstijl-inhoud (opmaak)", _nfind(data.get("lijnstijl"), ("warnings",)),
        warn=True)
    add("Vervallen lijntype lt_v", _nfind(data.get("ltv"), ("missing",)), warn=True)
    add("Verwijderen-schaal",  _nfind(data.get("verwscale"), _ERR_KEYS), warn=True)
    add("Speciale tekens (HG-uitzondering)",
        sum(_nfind(s, ("hg_exception",)) for s in data.get("special", {}).values()),
        warn=True)
    add("Kleine letters",
        sum(_nfind(s, ("lowercase",)) for s in data.get("special", {}).values()),
        warn=True)
    return rows, fouten, waarsch


def cmd_config(args) -> int:
    cfg = _resolve_config(args.config)
    made = _ensure_config(cfg, force=args.force)
    print(("Aangemaakt" if made else "Bestaat al") + f": {cfg}")
    return 0


def cmd_run(args) -> int:
    oc, oh = _import_engine()
    cfg = _resolve_config(args.config)
    if _ensure_config(cfg):
        print(f"Configbestand aangemaakt (pas de locaties zo nodig aan): {cfg}",
              file=sys.stderr)
    obj_dir, tab_dir, dwg_dir, versie = _parse_config(cfg)
    if not _valid(obj_dir) and not _valid(tab_dir):
        print("FOUT: geen geldige bronmappen. Vul 'Objectentabellen' en/of "
              f"'Tabellen' in {cfg} in.", file=sys.stderr)
        return 2

    src = _make_table_src(obj_dir, tab_dir, dwg_dir, versie)
    data = _gather(oc, src)
    html = oh.build_all_checks_html(data, version_new=versie)

    vdash = (versie or "").replace(".", "-")
    out = (os.path.abspath(args.out) if args.out
           else os.path.join(os.path.dirname(cfg),
                             f"kwaliteitscontroles-{vdash or 'x'}.html"))
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(html)

    rows, fouten, waarsch = _summary(data, src)
    print(f"\nControle tekenstandaard  (versie {versie})", file=sys.stderr)
    print(f"  objecten: {obj_dir}", file=sys.stderr)
    print(f"  tabellen: {tab_dir}", file=sys.stderr)
    for label, n, warn in rows:
        mark = "waarschuwing" if warn else ("FOUT" if n else "ok")
        if n or not warn:
            print(f"  {label:<32} {n:>5}  {mark}", file=sys.stderr)
    print(f"\n  TOTAAL: {fouten} fout(en), {waarsch} waarschuwing(en)",
          file=sys.stderr)
    print(f"  Rapport: {out}", file=sys.stderr)

    if args.open:
        try:
            os.startfile(out)                        # noqa: S606 (Windows)
        except Exception:
            pass
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

    ap = argparse.ArgumentParser(
        description="Headless kwaliteitscontrole van alle NLCS-tekenstandaard-"
                    "tabellen (objecten, symbolen, arceringen, lijntypes).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("config", help="Maak/toon het configbestand (locaties.md).")
    c.add_argument("--config", default=None)
    c.add_argument("--force", action="store_true")
    c.set_defaults(func=cmd_config)

    r = sub.add_parser("run", help="Draai alle controles en schrijf het HTML-rapport.")
    r.add_argument("--config", default=None)
    r.add_argument("--out", default=None,
                   help="HTML-uitvoerbestand (default naast locaties.md).")
    r.add_argument("--open", action="store_true",
                   help="Open het rapport na afloop in de browser.")
    r.set_defaults(func=cmd_run)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
