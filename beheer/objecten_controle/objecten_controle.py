"""objecten_controle.py - headless kwaliteitscontrole van de NLCS-objectentabel.

Draait de objectentabel-controles uit `ot_compare` (dezelfde als het tabblad
"Controles + Overzicht" van NLCS-Changelog, objecten-sectie) en schrijft één
HTML-overzicht via `ot_html.build_objecten_checks_html` — zonder de GUI, zodat
Claude het rechtstreeks kan draaien.

De locatie van de objectentabellen staat in een klein markdown-configbestand
(`locaties.md`), zodat de gebruiker die zelf kan aanpassen. Subcommando's:

  config [--config PATH] [--force]   # maak/toon het configbestand (eerste stap)
  run    [--config PATH] [--out PATH] [--open]

De controles komen 1-op-1 uit `ot_compare` (geen kopie); dit script bundelt ze
alleen headless. Engine-modules (`ot_compare`, `ot_html`) staan in de
zustermap `beheer/objectentabellen_changelog/`.
"""

import argparse
import os
import re
import sys


# --- engine-modules importeren (uit de changelog-tool) ----------------------
def _import_engine():
    """Importeer ot_compare + ot_html. In de .exe zijn ze meegebundeld; als
    script liggen ze in de zustermap objectentabellen_changelog/."""
    try:
        import ot_compare, ot_html          # noqa: F401 (gebundeld in de exe)
        return ot_compare, ot_html
    except ModuleNotFoundError:
        here = os.path.dirname(os.path.abspath(__file__))
        sib = os.path.join(here, "..", "objectentabellen_changelog")
        sys.path.insert(0, os.path.abspath(sib))
        import ot_compare, ot_html          # noqa: F401
        return ot_compare, ot_html


# --- configbestand (locaties.md) --------------------------------------------
DEFAULT_TABELLEN = (r"C:\Users\100289\OneDrive - CROW\Documents\GitHub"
                    r"\NLCSacc\tabellen\objectentabellen")
DEFAULT_VERSIE = "5-2"


def _default_config_text() -> str:
    return (
        "# Objecten-controle \u2014 locaties\n"
        "\n"
        "Pas hieronder de paden aan en **sla op**. De controle leest alle\n"
        "`objecten-<HG>-<versie>.csv` uit de map achter **Objectentabellen**.\n"
        "\n"
        f"- **Objectentabellen:** `{DEFAULT_TABELLEN}`\n"
        f"- **Versie:** `{DEFAULT_VERSIE}`\n"
        "\n"
        "> Tip: wijs met **Objectentabellen** de map aan met de per-hoofdgroep\n"
        "> CSV's (bv. `...\\NLCSacc\\tabellen\\objectentabellen`). **Versie** komt\n"
        "> alleen in de titel/bestandsnaam van het rapport.\n"
    )


def _base_dir() -> str:
    """Map naast de .exe (frozen) of naast dit script."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _resolve_config(path: str | None) -> str:
    return os.path.abspath(path) if path else os.path.join(_base_dir(),
                                                            "locaties.md")


def _ensure_config(path: str, force: bool = False) -> bool:
    """Schrijf het default-configbestand als het ontbreekt (of met force).
    Geeft True als er geschreven is."""
    if force or not os.path.isfile(path):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(_default_config_text())
        return True
    return False


def _parse_config(path: str) -> tuple[str, str]:
    """Lees het pad achter 'Objectentabellen:' en 'Versie:' uit de markdown."""
    def _clean(s: str) -> str:
        # markdown-opmaak (vet **, inline-code `) weg; paden bevatten die niet
        return re.sub(r"[`*]", "", s).strip()

    src, versie = "", DEFAULT_VERSIE
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = re.search(r"Objectentabellen\s*:\**\s*(.+)", line, re.I)
            if m:
                src = _clean(m.group(1))
            m = re.search(r"Versie\s*:\**\s*(.+)", line, re.I)
            if m:
                versie = _clean(m.group(1))
    return src, versie


# --- controles draaien -------------------------------------------------------
def _safe(fn, *a, **kw):
    """Draai een controle; bij een fout -> None (kaart wordt 'overgeslagen')."""
    try:
        return fn(*a, **kw)
    except Exception as e:      # pragma: no cover - defensief
        print(f"  (controle {getattr(fn, '__name__', fn)} overgeslagen: {e})",
              file=sys.stderr)
        return None


def _count(result, keys) -> int:
    if not isinstance(result, dict):
        return 0
    return sum(len(result.get(k) or []) if isinstance(result.get(k), list)
               else int(result.get(k) or 0)
               for k in keys)


# (label, data-sleutel of (sleutel, subkey), finding-keys, is_waarschuwing)
_SUMMARY = [
    ("Objectenboom",            "tree",       ["errors"],                 False),
    ("Fasevisualisatie",        "fasevis",    ["missing", "unexpected"],  False),
    ("Lijndikte gevuld",        "lwfill",     ["missing"],                False),
    ("Lijntype gevuld",         "ltfill",     ["missing"],                False),
    ("ID-controle",             ("id", "obj"),
     ["duplicates", "blanks_new", "noninteger"],                          False),
    ("Dubbele namen",           ("dup", "objecten"), ["duplicates"],      False),
    ("Element-koppeling",       "elemlink",   ["violations"],             False),
    ("Element gevuld",          "elemfill",   ["missing"],                False),
    ("Lijntype V-misplaatst",   "ltvmis",     ["bad"],                    False),
    ("Verboden kleur",          "verbkleur",  ["bad"],                    False),
    ("Kleur geldig",            "kleurgeldig", ["bad"],                   False),
    ("Speciale tekens",         ("special", "objecten"), ["violations"],  False),
    ("Vervallen lijntype lt_v", "ltv",        ["missing"],                True),
    ("Speciale tekens (HG-uitzondering)", ("special", "objecten"),
     ["hg_exception"],                                                    True),
    ("Kleine letters",          ("special", "objecten"), ["lowercase"],   True),
]


def _get(data, key):
    if isinstance(key, tuple):
        return (data.get(key[0]) or {}).get(key[1])
    return data.get(key)


def cmd_config(args) -> int:
    cfg = _resolve_config(args.config)
    made = _ensure_config(cfg, force=args.force)
    print(("Aangemaakt" if made else "Bestaat al") + f": {cfg}")
    return 0


def cmd_run(args) -> int:
    oc, oh = _import_engine()
    cfg = _resolve_config(args.config)
    if _ensure_config(cfg):
        print(f"Configbestand aangemaakt (pas de locatie zo nodig aan): {cfg}",
              file=sys.stderr)
    src, versie = _parse_config(cfg)
    if not src or not os.path.isdir(src):
        print(f"FOUT: objectentabellen-map niet gevonden: {src!r}\n"
              f"Pas het pad achter 'Objectentabellen:' aan in {cfg}.",
              file=sys.stderr)
        return 2

    data = {
        "tree":        _safe(oc.check_object_tree, src),
        "fasevis":     _safe(oc.check_fase_visualisatie, src),
        "lwfill":      _safe(oc.check_lineweight_filled, src),
        "ltfill":      _safe(oc.check_linetype_filled, src),
        "elemlink":    _safe(oc.check_element_object_link, src),
        "elemfill":    _safe(oc.check_element_filled, src),
        "ltvmis":      _safe(oc.check_lt_v_misplaatst, src),
        "ltv":         _safe(oc.check_lt_v_vervallen, src),
        "verbkleur":   _safe(oc.check_verboden_kleur, src),
        "kleurgeldig": _safe(oc.check_kleur_geldig, src),
        "id":      {"obj":      _safe(oc.analyze_ids, src, "")},
        "dup":     {"objecten": _safe(oc.check_duplicate_names, src, "omschrijving")},
        "special": {"objecten": _safe(
            oc.check_special_chars, src, "omschrijving",
            hg_allowed=getattr(oc, "OBJECT_SPECIAL_CHAR_UITZONDERINGEN", None))},
    }

    html = oh.build_objecten_checks_html(data, versie)
    out = (os.path.abspath(args.out) if args.out
           else os.path.join(os.path.dirname(cfg),
                             f"objecten-controle-{versie or 'x'}.html"))
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(html)

    # --- terminal-samenvatting ---
    print(f"\nObjecten-controle  (bron: {src})", file=sys.stderr)
    fouten = waarsch = 0
    for label, key, fkeys, is_warn in _SUMMARY:
        n = _count(_get(data, key), fkeys)
        if is_warn:
            waarsch += n
        else:
            fouten += n
        mark = "waarschuwing" if is_warn else "FOUT" if n else "ok"
        if n or not is_warn:
            print(f"  {label:<26} {n:>4}  {mark}", file=sys.stderr)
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
        description="Headless kwaliteitscontrole van de NLCS-objectentabel "
                    "(objecten-sectie van de changelog-controles).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("config", help="Maak/toon het configbestand (locaties.md).")
    c.add_argument("--config", default=None,
                   help="Pad naar locaties.md (default: naast de exe/het script).")
    c.add_argument("--force", action="store_true",
                   help="Overschrijf een bestaand configbestand met de default.")
    c.set_defaults(func=cmd_config)

    r = sub.add_parser("run", help="Draai de controles en schrijf het HTML-rapport.")
    r.add_argument("--config", default=None, help="Pad naar locaties.md.")
    r.add_argument("--out", default=None,
                   help="HTML-uitvoerbestand (default naast locaties.md).")
    r.add_argument("--open", action="store_true",
                   help="Open het rapport na afloop in de browser.")
    r.set_defaults(func=cmd_run)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
