"""overzichten_cli.py - headless 'overzicht'-generators uit de GUI NLCS-Changelog.

Dit is de console-aandrijving achter de skill /overzichten. Het hergebruikt EXACT
dezelfde ot_compare-analyse + ot_html-opbouw als het tabblad 'Overzicht' van de
grote GUI - niets gekopieerd, alleen headless aangeroepen. Geen endpoint/login.

Subcommando's (--soort):
  kaart              publicatie-overzicht (per hoofdgroep knoppen) + .md
  boom               objectenboom-overzicht            (--ltv = lt_v-variant)
  gedeelde           objecttypes in meerdere hoofdgroepen
  dubbele            inverse: per objecttype de hoofdgroepen
  visualisatiekeuzen unieke lw_b..lt_t-combinaties      (--standaard = 10/12 zwart)
  unieke-lijntypes   lijntypes met gelijke autocaddef samengevoegd
  tabellen           overzichts-HTML per 'overige tabel' (bibliotheken, ...)
  mappingen          per mapping-CSV een HTML (+ changelog bij een vorige versie)
  all                alle bovenstaande achter elkaar

De bronlocaties komen uit changelog-locaties.md (gedeeld met /changelog-*); de
sectie 'Overzichten' bevat de basis-URL, het kaart-uitvoerbestand en de mappingen-
mappen. CLI-vlaggen overschrijven.

Draai:
  python -I overzichten_cli.py --config                 # maak/toon het configbestand
  python -I overzichten_cli.py --soort kaart [--open]
  python -I overzichten_cli.py --soort all
"""
import argparse
import glob
import os
import sys
import webbrowser

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import ot_compare   # noqa: E402
import ot_html      # noqa: E402
import changelog_cli as clc  # noqa: E402 (gedeeld configbestand + parser)


SOORTEN = ("kaart", "boom", "gedeelde", "dubbele", "visualisatiekeuzen",
           "unieke-lijntypes", "tabellen", "mappingen")


# --- helpers ----------------------------------------------------------------
def _vdash(version):
    return version.replace(".", "-")


def _combined_table_src(folder, subject, vdash):
    """Repliceert App.table_src: wijst `folder` naar een PLATTE map met alle
    gecombineerde tabellen (herkenbaar aan disciplines-*/statussen-*.csv), kies
    dan het losse <onderwerp>-<versie>.csv i.p.v. de hele map. Een per-hoofdgroep-
    map of los bestand blijft ongewijzigd."""
    if not os.path.isdir(folder):
        return folder
    flat = (glob.glob(os.path.join(folder, "disciplines-*.csv"))
            or glob.glob(os.path.join(folder, "statussen-*.csv")))
    if not flat:
        return folder
    cands = sorted(glob.glob(os.path.join(folder, f"{subject}-*.csv")))
    if not cands:
        return folder
    pref = os.path.join(folder, f"{subject}-{vdash}.csv")
    return pref if (vdash and os.path.isfile(pref)) else cands[0]


def _write(path, text, log):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    log(f"  geschreven: {path}")


def _expert(out_root, stem, vdash):
    fname = f"{stem}-{vdash}.html" if vdash else f"{stem}.html"
    return os.path.join(out_root, "expertcommissie", fname)


# --- de losse generators (1-op-1 met de GUI-knoppen) ------------------------
def _checkmarks(cfg, version, root, groups, log):
    """Kwaliteitsvinkjes uit het rapport (optioneel; niet-blokkerend)."""
    vdash = _vdash(version)
    rep = os.path.join(root, f"kwaliteitscontroles-{vdash}.html" if vdash
                       else "kwaliteitscontroles.html")
    if not os.path.isfile(rep):
        log("  geen kwaliteitsrapport gevonden - zonder vinkjes.")
        return None
    try:
        with open(rep, encoding="utf-8") as fh:
            report_html = fh.read()
    except OSError:
        return None
    codes = [c for c, _ in groups]
    marks = ot_compare.quality_checkmarks(report_html, cfg["objecten"], codes) or None
    if marks:
        n_ok = sum(1 for m in marks.values() if not m["errors"])
        log(f"  kwaliteitsrapport gebruikt: {n_ok} groen, "
            f"{len(marks) - n_ok} met fouten.")
    return marks


def gen_kaart(cfg, version, out_file, log):
    """Drie losse publicatie-overzichten in dezelfde map:
      index.html                 -> NLCS Tekenstandaard (per-hoofdgroep + algemeen)
      index-objectgericht.html   -> NLCS Objectgericht (map docs/changelog/objectgericht)
      index-expertcommissie.html -> Voor de expertcommissie (map .../expertcommissie)
    Geen mappingen-blok (er is geen hoofdgroep 'mappingen')."""
    root = cfg["out"]
    if not os.path.isdir(root):
        log(f"OVERGESLAGEN: publicatie-root bestaat niet: {root}")
        return None
    base_url = cfg["base_url"]
    out_dir = os.path.dirname(os.path.abspath(out_file))
    tek_file = out_file
    obj_file = os.path.join(out_dir, "index-objectgericht.html")
    exp_file = os.path.join(out_dir, "index-expertcommissie.html")
    exclude = {os.path.basename(p) for p in (tek_file, obj_file, exp_file)}

    data = ot_compare.scan_publication(root, version, exclude_names=exclude)
    # De objectgericht-submap krijgt een EIGEN overzicht -> niet in de
    # tekenstandaard-groepen laten lekken. 'MAPPINGEN' is geen hoofdgroep (de
    # mappingen staan in hun eigen regio) -> ook eruit, zodat er geen onzinnige
    # 'Hoofdgroep Mappingen'-kop verschijnt.
    _skip = {"OBJECTGERICHT", "MAPPINGEN"}
    groups = [(c, e) for c, e in data["groups"] if c.upper() not in _skip]

    # 1) Tekenstandaard (per-hoofdgroep + algemeen + mappingen-regio; GEEN
    #    expertcommissie-blok -> dat is een eigen pagina).
    checkmarks = _checkmarks(cfg, version, root, groups, log)
    mappingen = data.get("mappingen")
    title_t = f"NLCS publicatie-overzicht tekenstandaard {version}".strip()
    _write(tek_file, ot_html.build_index_html(
        groups, data["general"], title=title_t, version=version,
        base_url=base_url, checkmarks=checkmarks,
        expertcommissie=None, mappingen=mappingen), log)
    _write(os.path.splitext(tek_file)[0] + ".md", ot_html.build_index_markdown(
        groups, data["general"], title=title_t, version=version,
        base_url=base_url, checkmarks=checkmarks,
        expertcommissie=None, mappingen=mappingen), log)
    n_map = sum(len(v) for _f, v in (mappingen or []))
    log(f"  tekenstandaard: {len(groups)} hoofdgroep(en), {n_map} mapping(en).")

    # 2) Expertcommissie (eigen pagina met alleen de expertcommissie-bestanden).
    experts = data.get("expertcommissie") or []
    title_e = f"NLCS expertcommissie-overzicht {version}".strip()
    _write(exp_file, ot_html.build_index_html(
        [], [], title=title_e, version=version, base_url=base_url,
        expertcommissie=experts), log)
    log(f"  expertcommissie: {len(experts)} bestand(en).")

    # 3) NLCS Objectgericht (aparte map docs/changelog/objectgericht; nu leeg).
    obj_root = os.path.join(root, "objectgericht")
    if os.path.isdir(obj_root):
        odata = ot_compare.scan_publication(
            obj_root, version, exclude_names={os.path.basename(obj_file)})
        ogroups, ogeneral = odata["groups"], odata["general"]
    else:
        ogroups, ogeneral = [], []
        log(f"  objectgericht-map nog niet aanwezig ({obj_root}); lege pagina.")
    title_o = f"NLCS Objectgericht-overzicht {version}".strip()
    _write(obj_file, ot_html.build_index_html(
        ogroups, ogeneral, title=title_o, version=version, base_url=base_url,
        region_title="NLCS Objectgericht"), log)
    n_o = sum(len(e) for _c, e in ogroups) + len(ogeneral)
    log(f"  objectgericht: {n_o} bestand(en).")

    return os.path.abspath(tek_file)


def gen_boom(cfg, version, out_root, log, mark_ltv=False):
    src = cfg["objecten"]
    if not os.path.isdir(src):
        log(f"OVERGESLAGEN: objectentabellen-map bestaat niet: {src}")
        return None
    tree = ot_compare.check_object_tree(src)
    if tree["count"] == 0:
        log("OVERGESLAGEN: geen objecten gevonden.")
        return None
    vdash = _vdash(version)
    stem = "objectenboom-ltv" if mark_ltv else "objectenboom"
    out = (_expert(out_root, stem, vdash) if mark_ltv
           else os.path.join(out_root, f"{stem}-{vdash}.html" if vdash
                             else f"{stem}.html"))
    ttl = "NLCS objectenboom" + (" (lt_v)" if mark_ltv else "")
    html_txt = ot_html.build_objecttree_overview_html(
        tree, title=f"{ttl} {version}".strip(), version=version,
        mark_ltv=mark_ltv)
    _write(out, html_txt, log)
    log(f"  {tree['count']} object(en), {len(tree['roots'])} hoofdobject(en).")
    return os.path.abspath(out)


def gen_gedeelde(cfg, version, out_root, log, inverse=False):
    src = cfg["objecten"]
    if not os.path.isdir(src):
        log(f"OVERGESLAGEN: objectentabellen-map bestaat niet: {src}")
        return None
    data = ot_compare.find_shared_objecttypes(src)
    if data["total"] == 0:
        log("OVERGESLAGEN: geen gedeelde objecttypes.")
        return None
    vdash = _vdash(version)
    if inverse:
        out = _expert(out_root, "dubbele-objecten", vdash)
        html_txt = ot_html.build_shared_objects_inverse_html(
            data, title=f"NLCS dubbele objecten {version}".strip(),
            version=version)
    else:
        out = _expert(out_root, "gedeelde-objecttypes", vdash)
        html_txt = ot_html.build_shared_objecttypes_html(
            data, title=f"NLCS gedeelde objecttypes {version}".strip(),
            version=version)
    _write(out, html_txt, log)
    log(f"  {data['total']} objecttype(n) over {len(data['codes'])} "
        f"hoofdgroep(en).")
    return os.path.abspath(out)


def gen_visualisatiekeuzen(cfg, version, out_root, log, collapse=False):
    src = cfg["objecten"]
    if not os.path.isdir(src):
        log(f"OVERGESLAGEN: objectentabellen-map bestaat niet: {src}")
        return None
    data = ot_compare.visualisatie_combinaties(src, collapse_black=collapse)
    if data["total_objects"] == 0:
        log("OVERGESLAGEN: geen objecten met visualisatie-kolommen.")
        return None
    vdash = _vdash(version)
    stem = "standaard-visualisatiekeuzen" if collapse else "visualisatiekeuzen"
    out = _expert(out_root, stem, vdash)
    # Kleurnummer -> hex uit het Lijnkleuren-overzicht (voor de kleurblokjes).
    lk = os.path.join(cfg["out"], f"Lijnkleuren-{vdash}.html" if vdash
                      else "Lijnkleuren.html")
    color_map = ot_compare.read_lijnkleuren_mapping(lk) if os.path.isfile(lk) else {}
    if color_map:
        log(f"  {len(color_map)} kleurnummers uit {os.path.basename(lk)}.")
    titel = ("Overzicht standaard visualisatiekeuzen" if collapse
             else "Overzicht visualisatiekeuzen")
    html_txt = ot_html.build_visualisatiekeuzen_html(
        data, title=f"{titel} {version}".strip(), version=version,
        color_map=color_map, collapsed=collapse)
    _write(out, html_txt, log)
    log(f"  {data['unique']} unieke keuze(n) over {data['total_objects']} "
        f"object(en).")
    return os.path.abspath(out)


def gen_unieke_lijntypes(cfg, version, out_root, log):
    src = _combined_table_src(cfg["new_tab"], "lijntypes", _vdash(version))
    if not (os.path.isdir(src) or os.path.isfile(src)):
        log(f"OVERGESLAGEN: lijntypes-bron bestaat niet: {src}")
        return None
    data = ot_compare.lijntype_autocaddef_groups(src)
    if data["total_rows"] == 0:
        log("OVERGESLAGEN: geen lijntypes met autocaddef gevonden.")
        return None
    vdash = _vdash(version)
    out = _expert(out_root, "unieke-lijntypes", vdash)
    html_txt = ot_html.build_unieke_lijntypes_html(
        data, title=f"Overzicht unieke lijntypes {version}".strip(),
        version=version)
    _write(out, html_txt, log)
    log(f"  {data['unique']} unieke autocaddef over {data['total_names']} "
        f"lijntype(s).")
    return os.path.abspath(out)


def gen_tabellen(cfg, version, out_root, log):
    folder = cfg["new_tab"]
    if not os.path.isdir(folder):
        log(f"OVERGESLAGEN: map 'overige tabellen' bestaat niet: {folder}")
        return None
    vdash = _vdash(version)
    made, first = 0, None
    for stem, titel in ot_compare.OVERZICHT_TABELLEN:
        csv_path = ot_compare.find_overzicht_csv(folder, stem, vdash)
        if not csv_path:
            continue
        try:
            headers, rows = ot_compare.read_table(csv_path)
            html_txt = ot_html.build_table_overview_html(
                headers, rows, title=f"{titel} {version}".strip(),
                version=version)
            out = os.path.join(out_root, f"{titel}-{vdash}.html" if vdash
                               else f"{titel}.html")
            _write(out, html_txt, log)
            log(f"    {titel}: {len(rows)} rijen")
            made += 1
            first = first or os.path.abspath(out)
        except Exception as exc:  # noqa: BLE001
            log(f"    FOUT {stem}: {exc}")
    log(f"  {made} overzichtstabel(len).")
    return first


def gen_mappingen(cfg, version, version_old, out_root, log):
    src = cfg["map_new"]
    if not os.path.isdir(src):
        log(f"OVERGESLAGEN: mappingen-map bestaat niet: {src}")
        return None
    old_src = cfg["map_old"]
    old_by_name = {}
    if old_src and os.path.isdir(old_src):
        for p in sorted(glob.glob(os.path.join(old_src, "*.csv"))):
            old_by_name.setdefault(ot_compare.mapping_name_from_filename(p), p)
    vdash = _vdash(version)
    # Elke mapping in ZIJN eigen map (BGT/GWSW/RI-object/NDW/VH-objectgericht),
    # zodat scan_publication ze als mappingen-regio herkent (niet als
    # pseudo-hoofdgroep 'MAPPINGEN').
    _disp = {f.upper(): f for f in ot_compare.MAPPING_FOLDERS}
    csvs = sorted(glob.glob(os.path.join(src, "*.csv")))
    if not csvs:
        log(f"OVERGESLAGEN: geen CSV-bestanden in {src}.")
        return None
    made, n_cl, first = 0, 0, None
    for csv_path in csvs:
        try:
            naam = ot_compare.mapping_name_from_filename(csv_path)
            out_dir = os.path.join(out_root, _disp.get(naam.upper(), naam))
            headers, rows = ot_compare.read_mapping(csv_path)
            out = os.path.join(out_dir, f"NLCS-{vdash}-{naam}.html" if vdash
                               else f"NLCS-{naam}.html")
            html_txt = ot_html.build_mapping_html(
                headers, rows, title=f"Mapping {naam} · NLCS {version}".strip(),
                version=version)
            _write(out, html_txt, log)
            made += 1
            first = first or os.path.abspath(out)
            old_path = old_by_name.get(naam)
            if old_path:
                result = ot_compare.compare_mapping(csv_path, old_path)
                cl_vis = ot_compare.non_uri_column_indices(result["headers"], rows)
                cl_html = ot_html.build_changelog_html(
                    result, title=f"Changelog mapping {naam} · NLCS {version}",
                    version_new=version, version_old=version_old,
                    visible_indices=cl_vis)
                cl_out = os.path.join(out_dir, f"changelog-NLCS-{vdash}-{naam}.html"
                                      if vdash else f"changelog-NLCS-{naam}.html")
                _write(cl_out, cl_html, log)
                n_cl += 1
        except Exception as exc:  # noqa: BLE001
            log(f"    FOUT {os.path.basename(csv_path)}: {exc}")
    log(f"  {made} mapping(en) + {n_cl} changelog(s).")
    return first


# --- orchestratie -----------------------------------------------------------
def _run(soort, cfg, args, log):
    version = args.version_new or cfg["vnew"]
    version_old = args.version_old or cfg["vold"]
    out_root = args.out_dir or cfg["out"]
    kaart_file = args.out or cfg["kaart"]
    if os.path.isdir(kaart_file) or kaart_file.endswith(("/", "\\")):
        kaart_file = os.path.join(kaart_file, "index.html")

    log(f"=== {soort} (versie {version}) ===")
    if soort == "kaart":
        return [gen_kaart(cfg, version, kaart_file, log)]
    if soort == "boom":
        return [gen_boom(cfg, version, out_root, log, mark_ltv=args.ltv)]
    if soort == "gedeelde":
        return [gen_gedeelde(cfg, version, out_root, log, inverse=False)]
    if soort == "dubbele":
        return [gen_gedeelde(cfg, version, out_root, log, inverse=True)]
    if soort == "visualisatiekeuzen":
        return [gen_visualisatiekeuzen(cfg, version, out_root, log,
                                       collapse=args.standaard)]
    if soort == "unieke-lijntypes":
        return [gen_unieke_lijntypes(cfg, version, out_root, log)]
    if soort == "tabellen":
        return [gen_tabellen(cfg, version, out_root, log)]
    if soort == "mappingen":
        return [gen_mappingen(cfg, version, version_old, out_root, log)]
    if soort == "all":
        res = []
        res.append(gen_tabellen(cfg, version, out_root, log))
        res.append(gen_mappingen(cfg, version, version_old, out_root, log))
        res.append(gen_boom(cfg, version, out_root, log, mark_ltv=False))
        res.append(gen_boom(cfg, version, out_root, log, mark_ltv=True))
        res.append(gen_gedeelde(cfg, version, out_root, log, inverse=False))
        res.append(gen_gedeelde(cfg, version, out_root, log, inverse=True))
        res.append(gen_visualisatiekeuzen(cfg, version, out_root, log,
                                          collapse=False))
        res.append(gen_visualisatiekeuzen(cfg, version, out_root, log,
                                          collapse=True))
        res.append(gen_unieke_lijntypes(cfg, version, out_root, log))
        # Kaart als laatste, zodat de net-gegenereerde bestanden erin staan.
        res.append(gen_kaart(cfg, version, kaart_file, log))
        return res
    log(f"FOUT: onbekend soort '{soort}'.")
    return []


def main():
    ap = argparse.ArgumentParser(
        description="Headless overzicht-generators uit NLCS-Changelog "
                    "(publicatie-kaart, objectenboom, gedeelde/dubbele objecten, "
                    "visualisatiekeuzen, unieke lijntypes, overzichtstabellen, "
                    "mappingen).")
    ap.add_argument("--soort", choices=SOORTEN + ("all",),
                    help="Welke overzicht (of 'all').")
    ap.add_argument("--config", action="store_true",
                    help="Maak/toon het configbestand (changelog-locaties.md) en stop.")
    ap.add_argument("--force", action="store_true",
                    help="Bij --config: overschrijf met de standaardinhoud.")
    ap.add_argument("--locaties", default="", help="Pad naar het configbestand.")
    ap.add_argument("--ltv", action="store_true",
                    help="Bij --soort boom: de lt_v-variant (V-dekking).")
    ap.add_argument("--standaard", action="store_true",
                    help="Bij --soort visualisatiekeuzen: 10/12-serie als zwart.")
    ap.add_argument("--out-dir", default="",
                    help="Publicatie-root (docs/changelog). Default uit config.")
    ap.add_argument("--out", default="",
                    help="Bij --soort kaart: het uitvoerbestand. Default uit config.")
    ap.add_argument("--version-new", default="", help="Label nieuwe versie (bv. 5.2).")
    ap.add_argument("--version-old", default="", help="Label vorige versie (bv. 5.0).")
    ap.add_argument("--open", action="store_true",
                    help="Open de eerste gegenereerde pagina na afloop.")
    args = ap.parse_args()

    cfg_path = clc._config_path(args.locaties)
    if args.config:
        made = clc._ensure_config(cfg_path, force=args.force)
        print(("Aangemaakt: " if made else "Bestaat al: ") + cfg_path)
        return
    if not args.soort:
        ap.error("geef --soort kaart|boom|gedeelde|dubbele|visualisatiekeuzen|"
                 "unieke-lijntypes|tabellen|mappingen|all (of --config).")

    clc._ensure_config(cfg_path)
    cfg = clc._parse_config(cfg_path)
    print(f"Config: {cfg_path}")

    results = _run(args.soort, cfg, args, log=print)
    made = [r for r in results if r]
    print(f"\nKLAAR: {len(made)} pagina('s) gegenereerd.")
    if args.open and made:
        webbrowser.open(made[0])


if __name__ == "__main__":
    main()
