"""changelog_cli.py - headless changelogs + overzichtstabellen voor symbolen,
arceringen, lijntypes (en objecten), via de gedeelde engine ot_changelog.

Dit is de console-aandrijving achter de skills /changelog-symbolen,
/changelog-arceringen, /changelog-lijntypes en /changelog-all. Het hergebruikt
EXACT dezelfde genereer-logica als de grote GUI NLCS-Changelog (ot_changelog.generate,
dezelfde profielen) - niets gekopieerd, alleen headless aangeroepen.

Per hoofdgroep komen er twee HTML's (net als de GUI):
  <soort>-<versie>-<HG>.html            -> volledige, sorteer-/filterbare tabel
  changelog-<soort>-<versie>-<HG>.html  -> changelog (gewijzigd blauw, nieuw
                                           groen, vervallen rood)

De bronlocaties staan in een markdown-configbestand (changelog-locaties.md) dat de
gebruiker zelf kan aanpassen; CLI-vlaggen overschrijven het.

Draai:
  python -I changelog_cli.py --config                 # maak/toon het configbestand
  python -I changelog_cli.py --soort lijn [--out-dir "<docs/changelog>"] [--open]
  python -I changelog_cli.py --soort all              # obj + sym + arc + lijn
"""
import argparse
import os
import re
import sys

# De engine (ot_changelog + ot_compare/ot_html) staat in deze map. Onder `python
# -I` is de scriptmap NIET in sys.path; expliciet toevoegen. (ot_gui wordt NIET
# geimporteerd: dat trekt tkinter mee; de profielen zitten in ot_changelog.)
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import ot_changelog  # noqa: E402


# --- defaults (overschrijfbaar via het configbestand of CLI) -----------------
_GH = r"C:\Users\100289\OneDrive - CROW\Documents\GitHub"
DEF_NEW_TABELLEN = os.path.join(_GH, "NLCSacc", "tabellen")
DEF_OBJECTEN = os.path.join(DEF_NEW_TABELLEN, "objectentabellen")
DEF_DWG = os.path.join(_GH, "NLCSacc", "symbolen", "autocad")
DEF_OLD_DWG = os.path.join(_GH, "NLCSmain", "NLCS", "symbolen", "autocad")
DEF_OLD_OBJ = os.path.join(_GH, "NLCSdev", "tabellen", "publicatie",
                           "objectentabellen", "5-0")
DEF_OLD_SYM = os.path.join(_GH, "NLCSdev", "tabellen", "publicatie",
                           "symbolentabellen", "5-0", "symbolen-5-0.csv")
DEF_OLD_ARC = os.path.join(_GH, "NLCSdev", "tabellen", "publicatie",
                           "arceringen", "5.0", "arceringen-5-0.csv")
DEF_OLD_LIJN = os.path.join(_GH, "NLCSdev", "tabellen", "publicatie",
                            "lijntypes", "5-0", "lijntypes-5-0.csv")
DEF_OUT = os.path.join(_GH, "NLCSdev", "docs", "changelog")
DEF_VNEW = "5.2"
DEF_VOLD = "5.0"
# Extra velden voor /overzichten (publicatie-kaart + mappingen).
# Alles onder docs/ wordt gepubliceerd op nl-digigo.github.io/NLCS; de kaart-links
# plakken dit v00r het subpad (moet dus op '/' eindigen).
DEF_BASE_URL = "https://nl-digigo.github.io/NLCS/"
DEF_KAART = os.path.join(DEF_OUT, "index.html")
DEF_MAP_NEW = os.path.join(DEF_NEW_TABELLEN, "mappingen")
DEF_MAP_OLD = ""

SOORTEN = ("obj", "sym", "arc", "lijn")
_LABEL = {"obj": "objecten", "sym": "symbolen", "arc": "arceringen",
          "lijn": "lijntypes"}


# --- configbestand (changelog-locaties.md) ----------------------------------
def _config_path(path):
    return os.path.abspath(path) if path else os.path.join(
        _HERE, "changelog-locaties.md")


def _default_config_text():
    return (
        "# Changelog tabellen \u2014 locaties\n"
        "\n"
        "Pas hieronder de paden aan en **sla op**. Gebruikt door "
        "/changelog-symbolen,\n"
        "/changelog-arceringen, /changelog-lijntypes en /changelog-all.\n"
        "\n"
        f"- **Nieuwe tabellen (map):** `{DEF_NEW_TABELLEN}`\n"
        f"- **Objectentabellen (map):** `{DEF_OBJECTEN}`\n"
        f"- **DWG-symbolen (map):** `{DEF_DWG}`\n"
        f"- **Vorige DWG-symbolen (map):** `{DEF_OLD_DWG}`\n"
        f"- **Vorige objecten (map):** `{DEF_OLD_OBJ}`\n"
        f"- **Vorige symbolen (bestand):** `{DEF_OLD_SYM}`\n"
        f"- **Vorige arceringen (bestand):** `{DEF_OLD_ARC}`\n"
        f"- **Vorige lijntypes (bestand):** `{DEF_OLD_LIJN}`\n"
        f"- **Uitvoer (publicatie-root):** `{DEF_OUT}`\n"
        f"- **Versie nieuw:** `{DEF_VNEW}`\n"
        f"- **Versie vorig:** `{DEF_VOLD}`\n"
        "\n"
        "## Overzichten (alleen voor /overzichten)\n"
        "\n"
        f"- **Basis-URL (GitHub Pages):** `{DEF_BASE_URL}`\n"
        f"- **Publicatie-overzicht (uitvoerbestand):** `{DEF_KAART}`\n"
        f"- **Mappingen nieuwe versie (map):** `{DEF_MAP_NEW}`\n"
        f"- **Mappingen vorige versie (map):** `{DEF_MAP_OLD}`\n"
        "\n"
        "> **Nieuwe tabellen** = de map met de gecombineerde "
        "`symbolen-<versie>.csv`,\n"
        "> `arceringen-<versie>.csv`, `lijntypes-<versie>.csv` (uit /query-all).\n"
        "> **Objectentabellen** = de per-hoofdgroep `objecten-<HG>-<versie>.csv` "
        "(zoekfilter\n"
        "> sobject/aobject \u00e9n de objecten-changelog). **DWG-symbolen** "
        "(alleen symbolen;\n"
        "> leeg = kolom `.dwg aanwezig` overslaan). **Vorige DWG-symbolen** = de "
        "vorige\n"
        "> symbool-`.dwg`'s; leeg = kolom `.dwg t.o.v. oud` (hash-vergelijking) "
        "overslaan.\n"
        "> **Vorige \u2026 (bestand/map)** = de 5-0 referentiebronnen.\n"
        "> **Uitvoer** = docs/changelog; elk bestand komt in de hoofdgroep-submap "
        "`<HG>/`.\n"
    )


def _ensure_config(path, force=False):
    if force or not os.path.isfile(path):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(_default_config_text())
        return True
    return False


def _parse_config(path):
    """Lees de paden + versies uit de markdown. Ontbrekende velden -> default."""
    def _clean(s):
        return re.sub(r"[`*]", "", s).strip()

    cfg = {
        "new_tab": DEF_NEW_TABELLEN, "objecten": DEF_OBJECTEN, "dwg": DEF_DWG,
        "old_dwg": DEF_OLD_DWG,
        "old_obj": DEF_OLD_OBJ, "old_sym": DEF_OLD_SYM, "old_arc": DEF_OLD_ARC,
        "old_lijn": DEF_OLD_LIJN, "out": DEF_OUT,
        "vnew": DEF_VNEW, "vold": DEF_VOLD,
        "base_url": DEF_BASE_URL, "kaart": DEF_KAART,
        "map_new": DEF_MAP_NEW, "map_old": DEF_MAP_OLD,
    }
    patterns = [
        ("new_tab", r"Nieuwe tabellen[^:]*:\**\s*(.*)"),
        ("objecten", r"Objectentabellen[^:]*:\**\s*(.*)"),
        # 'Vorige DWG-symbolen' moet v000r 'DWG-symbolen' matchen.
        ("old_dwg", r"Vorige DWG-symbolen[^:]*:\**\s*(.*)"),
        ("dwg", r"\*DWG-symbolen[^:]*:\**\s*(.*)"),
        ("old_obj", r"Vorige objecten[^:]*:\**\s*(.*)"),
        ("old_sym", r"Vorige symbolen[^:]*:\**\s*(.*)"),
        ("old_arc", r"Vorige arceringen[^:]*:\**\s*(.*)"),
        ("old_lijn", r"Vorige lijntypes[^:]*:\**\s*(.*)"),
        ("out", r"Uitvoer \(publicatie-root\)[^:]*:\**\s*(.*)"),
        ("vnew", r"Versie nieuw\s*:\**\s*(.*)"),
        ("vold", r"Versie vorig\s*:\**\s*(.*)"),
        ("base_url", r"Basis-URL[^:]*:\**\s*(.*)"),
        ("kaart", r"Publicatie-overzicht[^:]*:\**\s*(.*)"),
        ("map_new", r"Mappingen nieuwe[^:]*:\**\s*(.*)"),
        ("map_old", r"Mappingen vorige[^:]*:\**\s*(.*)"),
    ]
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            for key, pat in patterns:
                m = re.search(pat, line, re.I)
                if m:
                    val = _clean(m.group(1))
                    if val:
                        cfg[key] = val
                    break
    return cfg


# --- een soort draaien -------------------------------------------------------
def _run_soort(soort, cfg, args, log):
    profile = next((p for p in ot_changelog.PROFILES if p["key"] == soort), None)
    if profile is None:
        log(f"FOUT: onbekend profiel '{soort}'.")
        return (0, 0, None)

    if soort == "obj":
        new_dir = args.new_dir or cfg["objecten"]
        old = cfg["old_obj"]
        objecten_dir = ""
        dwg_dir = ""
        dwg_old_dir = ""
    else:
        new_dir = args.new_dir or cfg["new_tab"]
        old = {"sym": cfg["old_sym"], "arc": cfg["old_arc"],
               "lijn": cfg["old_lijn"]}[soort]
        objecten_dir = (args.objecten_dir or cfg["objecten"]) \
            if profile.get("needs_objecten") else ""
        dwg_dir = (args.dwg_dir or cfg["dwg"]) \
            if profile.get("needs_symbol_files") else ""
        dwg_old_dir = (args.dwg_old_dir or cfg["old_dwg"]) \
            if profile.get("needs_symbol_files") else ""
        # Vorige-DWG-map alleen gebruiken als hij echt bestaat (anders geen
        # hash-kolom i.p.v. een foutmelding).
        if dwg_old_dir and not os.path.isdir(dwg_old_dir):
            log(f"[{_LABEL[soort]}] let op: vorige DWG-map niet gevonden "
                f"({dwg_old_dir}); kolom '.dwg t.o.v. oud' wordt overgeslagen.")
            dwg_old_dir = ""

    out_dir = args.out_dir or cfg["out"]
    pub_root = "" if args.flat else out_dir
    vnew = args.version_new or cfg["vnew"]
    vold = args.version_old or cfg["vold"]
    only = ([c.strip().upper() for c in args.only.split(",") if c.strip()]
            if args.only else None)

    # Controles vooraf (duidelijke melding i.p.v. een stacktrace).
    if not os.path.isdir(new_dir):
        log(f"[{_LABEL[soort]}] OVERGESLAGEN: nieuwe map bestaat niet: {new_dir}")
        return (0, 0, None)
    old_ok = os.path.isdir(old) if soort == "obj" else os.path.isfile(old)
    if not old_ok:
        log(f"[{_LABEL[soort]}] OVERGESLAGEN: vorige bron ontbreekt: {old}")
        return (0, 0, None)

    log(f"=== {_LABEL[soort]} (nieuw {vnew} vs vorig {vold}) ===")
    made, files, first = ot_changelog.generate(
        profile, new_dir=new_dir, old=old, out_dir=out_dir, pub_root=pub_root,
        objecten_dir=objecten_dir, symbols_dir=dwg_dir,
        symbols_old_dir=dwg_old_dir,
        version_new=vnew, version_old=vold, only_codes=only,
        open_after=args.open, log=log)
    return (made, files, first)


def main():
    ap = argparse.ArgumentParser(
        description="Headless changelogs voor symbolen/arceringen/lijntypes/"
                    "objecten (gedeelde engine ot_changelog).")
    ap.add_argument("--soort", choices=("obj", "sym", "arc", "lijn", "all"),
                    help="Welke tabel-soort (of 'all' = alle vier).")
    ap.add_argument("--config", action="store_true",
                    help="Maak/toon het configbestand (changelog-locaties.md) en stop.")
    ap.add_argument("--force", action="store_true",
                    help="Bij --config: overschrijf met de standaardinhoud.")
    ap.add_argument("--locaties", default="", help="Pad naar het configbestand.")
    ap.add_argument("--new-dir", default="", help="Overschrijf de nieuwe-bronmap.")
    ap.add_argument("--objecten-dir", default="",
                    help="Overschrijf de objectentabellen-map (zoekfilter).")
    ap.add_argument("--dwg-dir", default="", help="Overschrijf de .dwg-symbolenmap.")
    ap.add_argument("--dwg-old-dir", default="",
                    help="Overschrijf de VORIGE .dwg-symbolenmap (hash-kolom).")
    ap.add_argument("--out-dir", default="",
                    help="Publicatie-root (docs/changelog); per-HG submap tenzij --flat.")
    ap.add_argument("--version-new", default="", help="Label nieuwe versie (bv. 5.2).")
    ap.add_argument("--version-old", default="", help="Label vorige versie (bv. 5.0).")
    ap.add_argument("--only", default="",
                    help="Komma-lijst hoofdgroepcodes om alleen die te doen.")
    ap.add_argument("--flat", action="store_true",
                    help="Alles in --out-dir zelf i.p.v. per hoofdgroep-submap.")
    ap.add_argument("--open", action="store_true",
                    help="Open de eerste gegenereerde pagina na afloop.")
    args = ap.parse_args()

    cfg_path = _config_path(args.locaties)

    if args.config:
        made = _ensure_config(cfg_path, force=args.force)
        print(("Aangemaakt: " if made else "Bestaat al: ") + cfg_path)
        return

    if not args.soort:
        ap.error("geef --soort sym|arc|lijn|obj|all (of --config).")

    _ensure_config(cfg_path)
    cfg = _parse_config(cfg_path)
    print(f"Config: {cfg_path}")

    soorten = list(SOORTEN) if args.soort == "all" else [args.soort]
    tot_made = tot_files = 0
    first_overall = None
    for soort in soorten:
        made, files, first = _run_soort(soort, cfg, args, log=print)
        tot_made += made
        tot_files += files
        if first_overall is None:
            first_overall = first

    print(f"\nKLAAR: {tot_made} hoofdgroep(en) verwerkt, {tot_files} "
          f"HTML-bestand(en). Uitvoer-root: {args.out_dir or cfg['out']}")

    if args.open and first_overall:
        import webbrowser
        webbrowser.open(os.path.abspath(first_overall))


if __name__ == "__main__":
    main()
