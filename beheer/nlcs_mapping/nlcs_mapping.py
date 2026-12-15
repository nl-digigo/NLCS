#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nlcs_mapping.py - console-tool voor de NLCS-mapping/classificatie-exports.

Opgeknipt uit de oude GUI (Mapping-Exporter). Vier subcommando's, 1-op-1 op de
export-functies in ex_core (ONGEWIJZIGD hergebruikt uit ../nlcs_exporter_tool):

  bgt     -> ex_core.run_bgt_mapping_export        (BGT -> NLCS mapping)
  gwsw    -> ex_core.run_gwsw_mapping_export        (GWSW -> NLCS, direct)
  class   -> ex_core.run_gwsw_ri_mapping_export      (GWSW -> NLCS via classificatie-RI)
  viewer  -> ex_core.run_classificatie_export + gen_classificatie_html.build
             (classificatie-boom-CSV -> interactieve boom-pagina)

De SPARQL-adressen (endpoint + NLCS named graph [+ IMBOR CombiGraph]) staan per skill
in een klein tekstbestand <skill>.endpoints naast dit script (zoals de merger-testlijst).
De skill opent dat bestand, vraagt of de adressen nog actueel zijn en draait daarna dit
commando. CLI-vlaggen (--endpoint/--nlcs-graph/--imbor) overschrijven het bestand.

Login komt uit de Windows-kluis via nlcs_sparql.get_credentials (omgeving uit de link);
nooit op schijf, nooit geprint. De queries komen live uit de repo (code/...), dus
query-edits vragen geen rebuild.
"""
import argparse
import os
import sys
import webbrowser


# -- imports van de hergebruikte modules (werkt zowel frozen als los script) --
def _pkg_dir() -> str:
    """De map van dit script / naast de exe (waar de .endpoints-bestanden staan)."""
    if getattr(sys, "frozen", False):
        # exe staat in beheer/nlcs_mapping/dist/ -> een niveau omhoog
        return os.path.dirname(os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.abspath(__file__))


def _add_sibling_paths() -> None:
    """Zorg dat ex_core / gen_classificatie_html / nlcs_sparql importeerbaar zijn
    als dit als los script draait (bij de exe doet PyInstaller dit via --paths)."""
    here = os.path.dirname(os.path.abspath(__file__))
    beheer = os.path.dirname(here)
    for sub in ("nlcs_exporter_tool", "objectentabellen_changelog", "nlcs_token"):
        p = os.path.join(beheer, sub)
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)


_add_sibling_paths()
import ex_core                     # noqa: E402  (de export-engine)
from nlcs_sparql import get_credentials  # noqa: E402  (kluis-login)


# -- endpoint-bestand -------------------------------------------------------
def _endpoints_path(skill: str, override: str = "") -> str:
    if override:
        return override
    return os.path.join(_pkg_dir(), f"{skill}.endpoints")


def read_endpoints(path: str) -> dict:
    """Lees een <skill>.endpoints-bestand (sleutel = waarde, # = commentaar)."""
    values = {}
    if not os.path.isfile(path):
        return values
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            key, _, val = s.partition("=")
            values[key.strip().lower()] = val.strip()
    return values


def _require(value: str, label: str, endpoints_file: str) -> str:
    if value:
        return value
    print(f"FOUT: geen '{label}' ingevuld. Vul het aan in {endpoints_file} of geef "
          f"het met de bijbehorende --vlag mee.", file=sys.stderr)
    raise SystemExit(2)


# -- default locaties -------------------------------------------------------
def default_mappingen_dir(version: str) -> str:
    """NLCSacc/tabellen/publicatie/mappingen/<versie> (sibling van NLCSdev) als die
    bestaat, anders de repo-root."""
    repo = ex_core.default_repo_root()
    acc = os.path.join(os.path.dirname(repo), "NLCSacc")
    base = acc if os.path.isdir(acc) else repo
    v = (version or "").replace("-", ".")
    return os.path.join(base, "tabellen", "publicatie", "mappingen", v)


def default_docs_changelog() -> str:
    return os.path.join(ex_core.default_repo_root(), "docs", "changelog")


def _bgt_query(repo_root: str) -> str:
    return os.path.join(repo_root, "code", "bgt-nlcs", "queryNLCS_BGT.rq")


# -- subcommando's ----------------------------------------------------------
def cmd_bgt(args) -> None:
    epf = _endpoints_path("query-bgt", args.endpoints)
    cfg = read_endpoints(epf)
    endpoint = _require(args.endpoint or cfg.get("bgt-endpoint", ""),
                        "bgt-endpoint", epf)
    graph = args.nlcs_graph or cfg.get("nlcs-graph", "") or ex_core.DEFAULT_NLCS_GRAPH
    repo = ex_core.default_repo_root()
    query = args.query or _bgt_query(repo)
    out_dir = args.out_dir or default_mappingen_dir(args.version)
    key, secret = get_credentials(endpoint)
    ex_core.run_bgt_mapping_export(endpoint, key, secret, graph, args.version,
                                   query, out_dir, std_version=args.std_version)


def cmd_gwsw(args) -> None:
    epf = _endpoints_path("query-gwsw-mapping", args.endpoints)
    cfg = read_endpoints(epf)
    endpoint = _require(args.endpoint or cfg.get("gwsw-endpoint", ""),
                        "gwsw-endpoint", epf)
    graph = args.nlcs_graph or cfg.get("nlcs-graph", "") or ex_core.DEFAULT_NLCS_GRAPH
    repo = ex_core.default_repo_root()
    query = args.query or ex_core.default_gwsw_query(repo)
    out_dir = args.out_dir or default_mappingen_dir(args.version)
    key, secret = get_credentials(endpoint)
    ex_core.run_gwsw_mapping_export(endpoint, key, secret, graph, args.version,
                                    query, out_dir, out_name="GWSW",
                                    std_version=args.std_version)


def cmd_class(args) -> None:
    epf = _endpoints_path("query-class", args.endpoints)
    cfg = read_endpoints(epf)
    endpoint = _require(args.endpoint or cfg.get("classificatie-endpoint", ""),
                        "classificatie-endpoint", epf)
    graph = args.nlcs_graph or cfg.get("nlcs-graph", "") or ex_core.DEFAULT_NLCS_GRAPH
    repo = ex_core.default_repo_root()
    query = args.query or ex_core.default_gwsw_ri_query(repo)
    out_dir = args.out_dir or default_mappingen_dir(args.version)
    key, secret = get_credentials(endpoint)
    ex_core.run_gwsw_ri_mapping_export(endpoint, key, secret, graph, args.version,
                                       query, out_dir, out_name="GWSW-RI",
                                       std_version=args.std_version)


def cmd_viewer(args) -> None:
    import gen_classificatie_html  # alleen hier nodig

    # CSV-modus: bouw de pagina uit een BESTAANDE export-CSV (geen login/query).
    if args.from_csv:
        csv_path = args.from_csv
        if not os.path.isfile(csv_path):
            print(f"FOUT: CSV niet gevonden ({csv_path}).", file=sys.stderr)
            raise SystemExit(2)
        # versie uit de bestandsnaam NLCS-<versie>-classificatie.csv, anders --version
        import re
        m = re.search(r"NLCS-([0-9][0-9._-]*?)-classificatie", os.path.basename(csv_path))
        vdash = (m.group(1).replace(".", "-").replace("_", "-") if m
                 else (args.version or "5-0").replace(".", "-"))
        vlabel = vdash.replace("-", ".")
        out_html = args.out_html or os.path.join(default_docs_changelog(),
                                                 f"classificatie-{vdash}.html")
        os.makedirs(os.path.dirname(out_html), exist_ok=True)
        n, roots = gen_classificatie_html.build(csv_path, out_html,
                                                args.title, vlabel)
        print(f"Pagina: {out_html}  ({n} objecten, {roots} roots)  [uit CSV]")
        if not args.no_open:
            webbrowser.open(os.path.abspath(out_html))
        return

    epf = _endpoints_path("viewer-classificatie", args.endpoints)
    cfg = read_endpoints(epf)
    endpoint = _require(args.endpoint or cfg.get("classificatie-endpoint", ""),
                        "classificatie-endpoint", epf)
    graph = args.nlcs_graph or cfg.get("nlcs-graph", "") or ex_core.DEFAULT_NLCS_GRAPH
    imbor = args.imbor or cfg.get("imbor-combigraph", "")
    if imbor:
        ex_core.IMBOR_COMBIGRAPH_EP = imbor  # override de IMBOR-bron indien opgegeven
    repo = ex_core.default_repo_root()
    query = args.query or ex_core.default_classificatie_query(repo)
    out_dir = args.out_dir or default_mappingen_dir(args.version)
    key, secret = get_credentials(endpoint)

    # 1) classificatie-boom-CSV exporteren
    csv_path = ex_core.run_classificatie_export(endpoint, key, secret, graph,
                                                args.version, query, out_dir)
    # 2) interactieve boom-pagina bouwen
    vdash = (args.version or "5-0").replace(".", "-")
    vlabel = vdash.replace("-", ".")
    out_html = args.out_html or os.path.join(default_docs_changelog(),
                                             f"classificatie-{vdash}.html")
    os.makedirs(os.path.dirname(out_html), exist_ok=True)
    n, roots = gen_classificatie_html.build(csv_path, out_html,
                                            args.title, vlabel)
    print(f"Pagina: {out_html}  ({n} objecten, {roots} roots)")
    if not args.no_open:
        webbrowser.open(os.path.abspath(out_html))


# -- CLI --------------------------------------------------------------------
def _add_common(p, endpoint_flag_help):
    p.add_argument("--endpoints", default="",
                   help="pad naar het <skill>.endpoints-bestand (default: naast de tool)")
    p.add_argument("--endpoint", default="", help=endpoint_flag_help)
    p.add_argument("--nlcs-graph", default="",
                   help="NLCS named graph (overschrijft het endpoint-bestand)")
    p.add_argument("--query", default="", help="pad naar de .rq-query (default: uit de repo)")
    p.add_argument("--out-dir", default="", help="uitvoermap voor de CSV")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="NLCS-Mapping",
        description="NLCS-mapping/classificatie-exports (console).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("bgt", help="BGT -> NLCS mapping")
    _add_common(p, "BGT SPARQL-endpoint")
    p.add_argument("--version", default="5-0", help="NLCS-versielabel (default 5-0)")
    p.add_argument("--std-version", default="", help="BGT-versie (in bestandsnaam)")
    p.set_defaults(func=cmd_bgt)

    p = sub.add_parser("gwsw", help="GWSW -> NLCS mapping (direct)")
    _add_common(p, "GWSW-mapping SPARQL-endpoint")
    p.add_argument("--version", default="5-2", help="NLCS-versielabel (default 5-2)")
    p.add_argument("--std-version", default="1-6", help="GWSW-versie (in bestandsnaam)")
    p.set_defaults(func=cmd_gwsw)

    p = sub.add_parser("class", help="GWSW -> NLCS via classificatie-RI (overerving)")
    _add_common(p, "classificatie SPARQL-endpoint")
    p.add_argument("--version", default="5-0", help="NLCS-versielabel (default 5-0)")
    p.add_argument("--std-version", default="", help="GWSW-versie (in bestandsnaam)")
    p.set_defaults(func=cmd_class)

    p = sub.add_parser("viewer", help="classificatie-boom-CSV + interactieve pagina")
    _add_common(p, "classificatie SPARQL-endpoint")
    p.add_argument("--version", default="5-0", help="NLCS-versielabel (default 5-0)")
    p.add_argument("--imbor", default="", help="IMBOR CombiGraph-endpoint (optioneel)")
    p.add_argument("--from-csv", default="",
                   help="bouw de pagina uit een BESTAANDE NLCS-<v>-classificatie.csv "
                        "(geen login/query)")
    p.add_argument("--out-html", default="", help="pad naar de uitvoer-HTML")
    p.add_argument("--title", default="Classificatie RI", help="paginatitel")
    p.add_argument("--no-open", action="store_true", help="de pagina niet openen")
    p.set_defaults(func=cmd_viewer)

    args = ap.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
