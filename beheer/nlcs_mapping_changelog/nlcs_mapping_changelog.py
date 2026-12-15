#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nlcs_mapping_changelog.py - console-tool voor de mapping-PAGINA's (blauwe
C-familie), opgeknipt uit de GUI Mapping-Changelog (mode="mapping").

Drie subcommando's, 1-op-1 op de ONGEWIJZIGDE engine-functies in
../objectentabellen_changelog:

  bgt         -> bgt_changelog.build_table_page + build_changelog_page (key="uri")
  gwsw        -> idem, samengestelde sleutel StelselType+Type+Laagnaam
  gwsw-check  -> gwsw_check.check + write_excel (bestaan de GWSW-URI's in de
                 GWSW-ontologie-TTL? ontbrekende rood in Excel)

De invoer-CSV's komen uit de query-skills (NLCS-<v>-BGT.csv / -GWSW-<std>.csv);
er is GEEN SPARQL-login nodig (puur bestands-in/uit). Alleen gwsw-check leest een
lokale GWSW-ontologie-TTL; het pad staat in check-gwsw-uri.locaties (de skill
opent dat en vraagt of het nog klopt). rdflib leest de TTL.
"""
import argparse
import os
import sys
import webbrowser


# -- imports van de hergebruikte engine (werkt frozen en als los script) -----
def _pkg_dir() -> str:
    """De map van dit script / naast de exe (waar de .locaties-bestanden staan)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.abspath(__file__))


def _add_sibling_paths() -> None:
    here = os.path.dirname(os.path.abspath(__file__))
    beheer = os.path.dirname(here)
    p = os.path.join(beheer, "objectentabellen_changelog")
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)


_add_sibling_paths()
import bgt_changelog  # noqa: E402  (tabel + changelog van een mappingtabel)
import gwsw_check     # noqa: E402  (GWSW-URI-check -> Excel)


# -- helpers ----------------------------------------------------------------
def default_repo_root() -> str:
    d = _pkg_dir()
    for _ in range(8):
        if os.path.isdir(os.path.join(d, "docs")) and \
           os.path.isdir(os.path.join(d, "code")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return _pkg_dir()


def default_mappingen_out() -> str:
    return os.path.join(default_repo_root(), "docs", "changelog", "mappingen")


def read_locaties(path: str) -> dict:
    out = {}
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, _, v = s.partition("=")
                out[k.strip().lower()] = v.strip()
    return out


def _need_file(path: str, label: str) -> str:
    if path and os.path.isfile(path):
        return path
    print(f"FOUT: {label} niet gevonden ({path or 'leeg'}).", file=sys.stderr)
    raise SystemExit(2)


# -- gedeelde mapping-paginabouwer (BGT + GWSW) -----------------------------
def _build_mapping(args, *, naam, key, ignore_change=None, blank_equiv=None,
                   key_ci=False, empty_markers=None) -> None:
    new_csv = _need_file(args.new, f"{naam}-CSV (nieuwe versie)")
    out_dir = args.out_dir or default_mappingen_out()
    os.makedirs(out_dir, exist_ok=True)
    first = None

    table_out = bgt_changelog.build_table_page(new_csv, out_dir)
    print(f"Tabelpagina -> {table_out}")
    first = table_out

    if not args.only_table:
        old_csv = args.old
        if not old_csv or not os.path.isfile(old_csv):
            print("LET OP: geen (geldige) vorige-versie-CSV (--old); alleen de "
                  "tabelpagina is gemaakt. Geef --old voor de changelog.")
        else:
            cl_out, st = bgt_changelog.build_changelog_page(
                new_csv, old_csv, out_dir, key=key, ignore_change=ignore_change,
                blank_equiv=blank_equiv, key_ci=key_ci, empty_markers=empty_markers)
            print(f"Changelog   -> {cl_out}")
            print(f"  {st['new']} nieuw, {st['changed']} gewijzigd, "
                  f"{st['deleted']} vervallen.")
            first = cl_out

    if first and not args.no_open:
        webbrowser.open(os.path.abspath(first))


def cmd_bgt(args) -> None:
    # BGT: sleutel = unieke 'uri'; 'id' (volgnummer) telt niet als wijziging.
    _build_mapping(args, naam="BGT", key="uri",
                   ignore_change=["Versie", "Status", "Opmerkingen"])


def cmd_gwsw(args) -> None:
    # GWSW: samengestelde sleutel; 'id' telt niet mee; een leeg NLCS-ID aan één
    # kant telt niet als wijziging; '-' = leeg; sleutel hoofdletter-ongevoelig.
    _build_mapping(
        args, naam="GWSW",
        key=["GwswStelselTypeName", "GwswTypeName", "nameNLCSLaagnaam"],
        ignore_change=["Versie", "Status", "Opmerkingen", "id"],
        key_ci=True, empty_markers=["-"],
        blank_equiv=["NLCS ObjectID", "NLCS SymbolID",
                     "NLCSLaagnaamID", "NLCSSymboolID"])


def cmd_gwsw_check(args) -> None:
    csv_path = _need_file(args.csv, "tabel-CSV")
    locf = args.locaties or os.path.join(_pkg_dir(), "check-gwsw-uri.locaties")
    cfg = read_locaties(locf)
    ttl_path = _need_file(args.ttl or cfg.get("gwsw-ttl", ""),
                          "GWSW-ontologie-TTL (zet het pad in check-gwsw-uri.locaties "
                          "of geef --ttl)")
    out_dir = args.out_dir or os.path.dirname(os.path.abspath(csv_path))
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(csv_path))[0]
    out = os.path.join(out_dir, f"gwsw-uri-check-{base}.xlsx")

    print("GWSW-ontologie inlezen (even geduld)...")
    result, n_con, n_trip = gwsw_check.check(csv_path, ttl_path)
    weg = [r for r in result if not r["exists"]]
    gwsw_check.write_excel(result, out, base)
    print(f"Ontologie: {n_con} GWSW-concepten ({n_trip} triples).")
    print(f"Unieke GWSW-URI's in CSV: {len(result)} | bestaan: "
          f"{len(result) - len(weg)} | ONTBREKEN: {len(weg)}")
    for r in weg:
        print(f"  ONTBREEKT: {r['localname']}  ({r['cols']})")
    print(f"Geschreven: {out}")
    if not args.no_open:
        webbrowser.open(os.path.abspath(out))


# -- CLI --------------------------------------------------------------------
def _add_mapping_args(p):
    p.add_argument("--new", required=True, help="CSV van de nieuwe versie")
    p.add_argument("--old", default="", help="CSV van de vorige versie (voor de changelog)")
    p.add_argument("--out-dir", default="",
                   help="uitvoermap (default docs/changelog/mappingen)")
    p.add_argument("--only-table", action="store_true",
                   help="alleen de tabelpagina, geen changelog")
    p.add_argument("--no-open", action="store_true")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="NLCS-Mapping-Changelog",
        description="Mapping-pagina's (BGT/GWSW tabel+changelog) en GWSW-URI-check.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("bgt", help="BGT-mapping: tabelpagina + changelog")
    _add_mapping_args(p)
    p.set_defaults(func=cmd_bgt)

    p = sub.add_parser("gwsw", help="GWSW-mapping: tabelpagina + changelog")
    _add_mapping_args(p)
    p.set_defaults(func=cmd_gwsw)

    p = sub.add_parser("gwsw-check", help="GWSW-URI-check tegen een ontologie-TTL -> Excel")
    p.add_argument("--csv", required=True, help="tabel-CSV met GWSW-URI's")
    p.add_argument("--ttl", default="", help="GWSW-ontologie-TTL (overschrijft het locaties-bestand)")
    p.add_argument("--locaties", default="", help="pad naar check-gwsw-uri.locaties")
    p.add_argument("--out-dir", default="", help="uitvoermap (default: naast de CSV)")
    p.add_argument("--no-open", action="store_true")
    p.set_defaults(func=cmd_gwsw_check)

    args = ap.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
