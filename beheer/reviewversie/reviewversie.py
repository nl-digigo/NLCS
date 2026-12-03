#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reviewversie — maak een reviewversie (specStatus CR, hypothes.is aan, reviewDateEnd)
van een ReSpec-document ZONDER kopieën: de tool past tijdelijk de eigen config.js van
het document aan, jij maakt in ReSpec een snapshot ("bewaar snapshot"), daarna zet de
tool de config weer terug naar het origineel.

Werkwijze
---------
  1) enable   -> config.js -> specStatus "CR" + hypothesisComments "true" + reviewDateEnd
                 (origineel wordt als config.js.reviewbak bewaard). Maakt reviewversies/.
  2) serve    -> lokale server vanuit deze .exe (python.exe mag soms niet) + browser;
                 laat ReSpec index.html renderen -> "bewaar snapshot" -> download de HTML
                 en sla op in reviewversies/ onder de voorgestelde naam.
  3) finalize -> zet config.js terug (reset) EN corrigeert de relatieve mediapaden in de
                 snapshot (die staat een map dieper in reviewversies/).

Losse commando's: reset (alleen config terugzetten), fix-paths (alleen mediapaden).
"""
import argparse
import calendar
import os
import re
import sys
from datetime import date, datetime, timedelta

REVIEW_DIR = "reviewversies"
CONFIG_NAME = "config.js"
BACKUP_NAME = "config.js.reviewbak"

# Attribuutwaarden die NIET met ../ voorangegaan worden.
_SKIP_PREFIXES = ("http://", "https://", "//", "data:", "#", "mailto:", "tel:",
                  "/", "../", "./")
# Alleen echte media-/assetverwijzingen corrigeren (niet data-include; in een snapshot
# is dat dood).
_MEDIA_ATTR_RE = re.compile(r'(\b(?:src|href)\s*=\s*)(["\'])(.*?)\2')


def _read(path: str) -> str:
    with open(path, "r", encoding="utf-8-sig") as f:
        return f.read()


def _write(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


# --------------------------------------------------------------------------- #
# Datum / reviewperiode
# --------------------------------------------------------------------------- #
def _add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    day = min(d.day, calendar.monthrange(y, m)[1])
    return date(y, m, day)


def _compute_review_end(args) -> date:
    if args.review_end:
        try:
            return datetime.strptime(args.review_end, "%Y-%m-%d").date()
        except ValueError:
            raise SystemExit("FOUT: --review-end moet JJJJ-MM-DD zijn.")
    base = date.today()
    months = args.months or 0
    weeks = args.weeks or 0
    days = args.days or 0
    if not (months or weeks or days):
        months = 1  # standaard: 1 maand
    return _add_months(base, months) + timedelta(weeks=weeks, days=days)


# --------------------------------------------------------------------------- #
# config.js -> review-instellingen (in place)
# --------------------------------------------------------------------------- #
def _shortname(config_text: str) -> str:
    m = re.search(r'shortName\s*:\s*"([^"]*)"', config_text)
    return m.group(1) if m else "document"


def apply_review_settings(config_text: str, review_end: str) -> str:
    lines = config_text.split("\n")
    out = []
    for line in lines:
        if re.match(r'\s*//?\s*hypothesisComments\s*:', line):
            continue
        if re.match(r'\s*//?\s*reviewDateEnd\s*:', line):
            continue
        m = re.match(r'(\s*)specStatus\s*:\s*"[^"]*"\s*,?\s*$', line)
        if m:
            indent = m.group(1) or "  "
            out.append(f'{indent}specStatus: "CR",')
            out.append(f'{indent}reviewDateEnd: "{review_end}",')
            out.append(f'{indent}hypothesisComments: "true",')
            continue
        out.append(line)
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# Mediapaden in snapshot ../-corrigeren
# --------------------------------------------------------------------------- #
def _fix_media_paths(text: str):
    changes = []

    def repl(m):
        pre, q, val = m.group(1), m.group(2), m.group(3)
        if not val or val.startswith(_SKIP_PREFIXES):
            return m.group(0)
        changes.append(val)
        return f"{pre}{q}../{val}{q}"

    return _MEDIA_ATTR_RE.sub(repl, text), changes


def _report_media(path: str, changes: list) -> None:
    print(f"Mediapaden in {os.path.basename(path)}: "
          f"{len(changes)} relatieve verwijzing(en) te corrigeren.")
    for c in changes[:50]:
        print(f"  {c}  =>  ../{c}")
    if len(changes) > 50:
        print(f"  ... (+{len(changes) - 50} meer)")
    if not changes:
        print("  (geen relatieve media-/assetpaden gevonden - niets te corrigeren.)")


# --------------------------------------------------------------------------- #
# Commando's
# --------------------------------------------------------------------------- #
def _paths(base: str):
    return (os.path.join(base, CONFIG_NAME),
            os.path.join(base, "index.html"),
            os.path.join(base, BACKUP_NAME))


def cmd_enable(args) -> int:
    base = os.path.abspath(args.path)
    config_path, index_path, backup_path = _paths(base)
    if not os.path.exists(config_path) or not os.path.exists(index_path):
        print(f"FOUT: index.html en/of config.js niet gevonden in {base}.",
              file=sys.stderr)
        return 2
    if os.path.exists(backup_path) and not args.force:
        print("LET OP: dit document staat al in reviewmodus "
              f"({BACKUP_NAME} bestaat). Zet eerst terug met 'reset' of gebruik --force.")
        return 1

    review_end = _compute_review_end(args).strftime("%Y-%m-%d")
    orig = _read(config_path)
    if not os.path.exists(backup_path):
        _write(backup_path, orig)
    _write(config_path, apply_review_settings(orig, review_end))
    os.makedirs(os.path.join(base, REVIEW_DIR), exist_ok=True)

    slug = _shortname(orig).replace("/", "_")
    stamp = args.date or date.today().strftime("%Y%m%d")
    suggested = f"CR-{slug}-{stamp}.html"

    print("Reviewmodus AAN - config.js tijdelijk aangepast (origineel bewaard).")
    print(f"Document:      {base}")
    print(f"specStatus:    CR   |   hypothesisComments: true   |   "
          f"reviewDateEnd: {review_end}")
    print(f"Back-up:       {BACKUP_NAME}")
    print()
    print("Volgende stappen (snapshot maakt ReSpec zelf, in de browser):")
    print("  1) reviewversie serve --path \"<DOCUMENTMAP>\"   (of VS Code 'Go Live' op "
          "index.html)")
    print("  2) Laat index.html renderen -> ReSpec-balk 'bewaar snapshot' -> download HTML.")
    print(f"  3) Sla op als: {REVIEW_DIR}/{suggested}")
    print(f"  4) reviewversie finalize --path \"<DOCUMENTMAP>\" "
          f"--file \"{os.path.join(base, REVIEW_DIR, suggested)}\"")
    print("     (zet config.js terug EN corrigeert de mediapaden)")
    return 0


def cmd_reset(args) -> int:
    base = os.path.abspath(args.path)
    config_path, _index, backup_path = _paths(base)
    if not os.path.exists(backup_path):
        print(f"Geen back-up gevonden ({BACKUP_NAME}) - document staat niet in "
              "reviewmodus. Niets te doen.")
        return 0
    if args.dry_run:
        print(f"Dry-run: zou config.js terugzetten uit {BACKUP_NAME} en de back-up "
              "verwijderen.")
        return 0
    _write(config_path, _read(backup_path))
    os.remove(backup_path)
    print("Reviewmodus UIT - config.js hersteld naar origineel; back-up verwijderd.")
    return 0


def cmd_fix_paths(args) -> int:
    path = os.path.abspath(args.file)
    if not os.path.exists(path):
        print(f"FOUT: bestand niet gevonden: {path}", file=sys.stderr)
        return 2
    new, changes = _fix_media_paths(_read(path))
    _report_media(path, changes)
    if changes and not args.dry_run:
        _write(path, new)
        print("Gecorrigeerd en opgeslagen.")
    elif changes:
        print("Dry-run: niets weggeschreven.")
    return 0


def cmd_finalize(args) -> int:
    base = os.path.abspath(args.path)
    path = os.path.abspath(args.file)
    if not os.path.exists(path):
        print(f"FOUT: snapshot niet gevonden: {path}", file=sys.stderr)
        return 2

    # 1) Mediapaden checken/corrigeren (standaard, ook als er niets te doen is).
    new, changes = _fix_media_paths(_read(path))
    _report_media(path, changes)
    if changes and not args.dry_run:
        _write(path, new)
        print("Mediapaden gecorrigeerd en opgeslagen.")

    # 2) config.js terugzetten.
    _config, _index, backup_path = _paths(base)
    if not os.path.exists(backup_path):
        print(f"config.js: geen back-up ({BACKUP_NAME}) - niet teruggezet "
              "(stond het document wel in reviewmodus?).")
    elif args.dry_run:
        print(f"Dry-run: zou config.js terugzetten uit {BACKUP_NAME}.")
    else:
        _write(_config, _read(backup_path))
        os.remove(backup_path)
        print("config.js hersteld naar origineel; back-up verwijderd.")

    if args.dry_run:
        print("\nDry-run: er is niets gewijzigd.")
    return 0


def cmd_serve(args) -> int:
    import functools
    import http.server
    import socketserver
    import webbrowser

    docdir = os.path.abspath(args.path)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=docdir)

    class _Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    start = args.port or 8787
    httpd = None
    for port in range(start, start + 20):
        try:
            httpd = _Server(("127.0.0.1", port), handler)
            break
        except OSError:
            continue
    if httpd is None:
        print(f"FOUT: geen vrije poort gevonden vanaf {start}.", file=sys.stderr)
        return 2

    port = httpd.server_address[1]
    target = args.open or "index.html"
    url = f"http://localhost:{port}/{target}"
    print(f"Server draait (root: {docdir}).")
    print(f"Open: {url}")
    print("Stop met Ctrl+C (of sluit dit venster).")
    if not args.no_open:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nServer gestopt.")
    finally:
        httpd.server_close()
    return 0


def _add_period_args(p):
    p.add_argument("--months", type=int, default=None, help="Reviewperiode in maanden (standaard 1).")
    p.add_argument("--weeks", type=int, default=None, help="Reviewperiode in weken (optelbaar).")
    p.add_argument("--days", type=int, default=None, help="Reviewperiode in dagen (optelbaar).")
    p.add_argument("--review-end", default=None, help="Vaste einddatum JJJJ-MM-DD (overschrijft de periode).")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

    ap = argparse.ArgumentParser(
        description="Reviewversie (CR, hypothes.is aan, reviewDateEnd) van een "
                    "ReSpec-document zonder kopieën: config tijdelijk aanpassen, "
                    "snapshot in ReSpec, config terugzetten.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("enable", help="config.js tijdelijk op CR + hypothes.is + reviewDateEnd zetten.")
    e.add_argument("--path", required=True, help="De documentmap (met index.html + config.js).")
    _add_period_args(e)
    e.add_argument("--date", default=None, help="Stempel JJJJMMDD voor de voorgestelde bestandsnaam.")
    e.add_argument("--force", action="store_true", help="Forceer ook als er al een back-up is.")
    e.set_defaults(func=cmd_enable)

    r = sub.add_parser("reset", help="config.js terugzetten naar het origineel.")
    r.add_argument("--path", required=True, help="De documentmap.")
    r.add_argument("--dry-run", action="store_true", help="Toon alleen, wijzig niets.")
    r.set_defaults(func=cmd_reset)

    s = sub.add_parser("serve", help="Lokale server starten vanuit de .exe (zonder python.exe).")
    s.add_argument("--path", required=True, help="De documentmap (server-root).")
    s.add_argument("--port", type=int, default=None, help="Poort (standaard 8787; zoekt anders een vrije).")
    s.add_argument("--open", default=None, help="Pad om te openen (standaard index.html).")
    s.add_argument("--no-open", action="store_true", help="Open de browser niet automatisch.")
    s.set_defaults(func=cmd_serve)

    fz = sub.add_parser("finalize", help="Afronden: mediapaden corrigeren + config.js terugzetten.")
    fz.add_argument("--path", required=True, help="De documentmap (voor de config-reset).")
    fz.add_argument("--file", required=True, help="De gedownloade snapshot-HTML in reviewversies/.")
    fz.add_argument("--dry-run", action="store_true", help="Toon alleen, wijzig niets.")
    fz.set_defaults(func=cmd_finalize)

    f = sub.add_parser("fix-paths", help="Alleen de relatieve mediapaden in een snapshot ../-corrigeren.")
    f.add_argument("--file", required=True, help="De snapshot-HTML in reviewversies/.")
    f.add_argument("--dry-run", action="store_true", help="Toon alleen, schrijf niets.")
    f.set_defaults(func=cmd_fix_paths)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
