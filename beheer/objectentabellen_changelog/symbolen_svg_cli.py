"""symbolen_svg_cli.py - headless symbool-hulpmiddelen uit de GUI NLCS-Changelog.

Console-aandrijving achter de skill /symbolen-svg. Hergebruikt EXACT dezelfde
ot_compare-functies als de symbolen-knoppen in de GUI - niets gekopieerd.

Subcommando's (--soort):
  ontbrekend   genereer alleen de SVG's die nog ontbreken (DWG -> DXF -> SVG)
  gewijzigd    vernieuw de SVG's waarvan de .dwg INHOUD is gewijzigd (SHA-256)
  import       schrijf per hoofdgroep een IMPORT_NLCS_Symbolen-xlsx voor de
               .dwg-symbolen die nog niet in de symbolentabellen zitten (wees-.dwg)

LET OP:
  - 'ontbrekend' en 'gewijzigd' gebruiken ODA File Converter + Inkscape; die
    moeten op deze machine geïnstalleerd zijn. Zonder deze tools faalt de stap.
  - 'import' vereist alleen openpyxl (geen externe tools).

De bronlocaties komen uit changelog-locaties.md (gedeeld met /changelog-* en
/overzichten): nieuwe tabellen, DWG-symbolen, Vorige DWG-symbolen, Uitvoer.

Draai:
  python -I symbolen_svg_cli.py --config
  python -I symbolen_svg_cli.py --soort ontbrekend
  python -I symbolen_svg_cli.py --soort gewijzigd
  python -I symbolen_svg_cli.py --soort import --out-dir "<map>" [--only KL,RI]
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
import changelog_cli as clc  # noqa: E402


def _sym_src(cfg, version):
    """De symbolenbron: wijst 'Nieuwe tabellen' naar een platte gecombineerde map,
    kies dan symbolen-<versie>.csv (anders de map/het bestand zelf)."""
    folder = cfg["new_tab"]
    vdash = version.replace(".", "-")
    if os.path.isdir(folder):
        flat = (glob.glob(os.path.join(folder, "disciplines-*.csv"))
                or glob.glob(os.path.join(folder, "statussen-*.csv")))
        if flat:
            pref = os.path.join(folder, f"symbolen-{vdash}.csv")
            if os.path.isfile(pref):
                return pref
            cands = sorted(glob.glob(os.path.join(folder, "symbolen-*.csv")))
            if cands:
                return cands[0]
    return folder


def _progress(done, total, msg):
    print(f"[{done}/{total}] {msg}")


def _svgs(cfg, version, which, log):
    sym_src = _sym_src(cfg, version)
    dwg_new = cfg["dwg"]
    svg_root = cfg["out"]
    if not (os.path.isdir(sym_src) or os.path.isfile(sym_src)):
        log(f"OVERGESLAGEN: symbolenbron ontbreekt: {sym_src}")
        return
    if not os.path.isdir(dwg_new):
        log(f"OVERGESLAGEN: DWG-map ontbreekt: {dwg_new}")
        return
    if not os.path.isdir(svg_root):
        log(f"OVERGESLAGEN: publicatie-map (SVG-wortel) ontbreekt: {svg_root}")
        return

    if which == "ontbrekend":
        res = ot_compare.find_missing_svgs(sym_src, dwg_new, svg_root)
        if res is None:
            log("OVERGESLAGEN: geen symboolnaam-kolom ('symbool') gevonden.")
            return
        items, no_dwg = res["missing"], res["no_dwg"]
        log(f"{res['have']} met SVG, {len(items)} te maken"
            + (f", {len(no_dwg)} zonder bron-.dwg overgeslagen" if no_dwg else "")
            + ".")
    else:  # gewijzigd
        dwg_old = cfg["old_dwg"]
        if not os.path.isdir(dwg_old):
            log(f"OVERGESLAGEN: Vorige DWG-map ontbreekt: {dwg_old}")
            return
        res = ot_compare.find_changed_svgs(sym_src, dwg_new, dwg_old, svg_root)
        if res is None:
            log("OVERGESLAGEN: geen symboolnaam-kolom ('symbool') gevonden.")
            return
        items = res["changed"]
        log(f"{len(items)} gewijzigde .dwg('s), {res['identical']} identiek van "
            f"{res['total']} gecontroleerd.")

    if not items:
        log("Niets te doen: geen SVG's te genereren.")
        return
    try:
        out = ot_compare.generate_svgs(items, progress=_progress)
    except FileNotFoundError as exc:
        log(f"FOUT: externe tool niet gevonden ({exc}). "
            "ODA File Converter + Inkscape zijn vereist voor SVG-generatie.")
        return
    log(f"Klaar: {out['converted']} SVG('s) gemaakt, {out['failed']} mislukt.")
    for e in out.get("errors", [])[:10]:
        log(f"  fout: {e}")


def _import(cfg, version, out_dir, only, log):
    sym_src = _sym_src(cfg, version)
    dwg_new = cfg["dwg"]
    if not (os.path.isdir(sym_src) or os.path.isfile(sym_src)):
        log(f"OVERGESLAGEN: symbolenbron ontbreekt: {sym_src}")
        return
    if not os.path.isdir(dwg_new):
        log(f"OVERGESLAGEN: DWG-map ontbreekt: {dwg_new}")
        return
    res = ot_compare.find_orphan_symbols(sym_src, dwg_new)
    if res is None:
        log("OVERGESLAGEN: geen symboolnaam-kolom ('symbool') gevonden.")
        return
    groups = res["groups"]
    if only:
        groups = {hg: r for hg, r in groups.items() if hg in only}
    if not groups:
        log("Niets te doen: alle .dwg-symbolen staan al in de tabellen"
            + (" (voor de gekozen hoofdgroepen)" if only else "") + ".")
        return
    os.makedirs(out_dir, exist_ok=True)
    made, total = 0, sum(len(r) for r in groups.values())
    for hg in sorted(groups):
        path = os.path.join(out_dir, f"IMPORT_NLCS_Symbolen {hg}.xlsx")
        try:
            ot_compare.write_symbol_import_xlsx(groups[hg], path)
            made += 1
            log(f"  {os.path.basename(path)}: {len(groups[hg])} symbool(en).")
        except Exception as exc:  # noqa: BLE001
            log(f"  FOUT {os.path.basename(path)}: {exc}")
    log(f"Klaar: {made}/{len(groups)} bestand(en), {total} symbool(en), in {out_dir}.")
    return out_dir


def main():
    ap = argparse.ArgumentParser(
        description="Headless symbool-hulpmiddelen (SVG's genereren / "
                    "IMPORT_NLCS_Symbolen) uit NLCS-Changelog.")
    ap.add_argument("--soort", choices=("ontbrekend", "gewijzigd", "import"),
                    help="Welke bewerking.")
    ap.add_argument("--config", action="store_true",
                    help="Maak/toon het configbestand (changelog-locaties.md) en stop.")
    ap.add_argument("--force", action="store_true",
                    help="Bij --config: overschrijf met de standaardinhoud.")
    ap.add_argument("--locaties", default="", help="Pad naar het configbestand.")
    ap.add_argument("--out-dir", default="",
                    help="Bij --soort import: doelmap voor de xlsx-bestanden.")
    ap.add_argument("--only", default="",
                    help="Bij --soort import: komma-lijst hoofdgroepcodes.")
    ap.add_argument("--version-new", default="", help="Label nieuwe versie (bv. 5.2).")
    ap.add_argument("--open", action="store_true",
                    help="Bij --soort import: open de doelmap na afloop.")
    args = ap.parse_args()

    cfg_path = clc._config_path(args.locaties)
    if args.config:
        made = clc._ensure_config(cfg_path, force=args.force)
        print(("Aangemaakt: " if made else "Bestaat al: ") + cfg_path)
        return
    if not args.soort:
        ap.error("geef --soort ontbrekend|gewijzigd|import (of --config).")

    clc._ensure_config(cfg_path)
    cfg = clc._parse_config(cfg_path)
    print(f"Config: {cfg_path}")
    version = args.version_new or cfg["vnew"]
    print(f"=== {args.soort} (versie {version}) ===")

    if args.soort in ("ontbrekend", "gewijzigd"):
        _svgs(cfg, version, args.soort, log=print)
    else:
        out_dir = args.out_dir or os.path.join(cfg["new_tab"], "symbool-import")
        only = {c.strip().upper() for c in args.only.split(",") if c.strip()}
        dest = _import(cfg, version, out_dir, only, log=print)
        if args.open and dest:
            webbrowser.open(os.path.abspath(dest))


if __name__ == "__main__":
    main()
