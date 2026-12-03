#!/usr/bin/env python3
"""
github_comment.py - Plaats per besproken issue een comment met de verslagtekst.

Leest het verslag-JSON (zelfde bestand als verslag_expert.py). Voor elk issue met
een ingevulde verslagtekst wordt een comment op dat GitHub-issue geplaatst in de
vorm:

    [[expertcommissie-JJJJ-MM-DD]]

    <verslagtekst>

Login: OAuth device flow met publieke client-ID (geen geheim). Het token blijft
alleen in het geheugen; het wordt NOOIT op schijf bewaard en NOOIT geprint. Een
Personal Access Token kan met --token of de omgevingsvariabele GITHUB_TOKEN.

Subcommando's:
  request-code  Stap 1 login: toon device-code + GitHub-URL (machine-leesbaar JSON).
  post          Plaats de comments. Met --dry-run wordt NIETS geplaatst, alleen
                getoond wat er geplaatst zou worden (geen login nodig).

Voorbeeld:
  python github_comment.py post --verslag verslag.json --date 2026-09-10 --dry-run
  python github_comment.py request-code
  python github_comment.py post --verslag verslag.json --date 2026-09-10 \
      --device-code <code>
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import webbrowser

try:
    import requests
except ImportError:
    sys.stderr.write("FOUT: module 'requests' ontbreekt. Installeer: "
                     "python -m pip install requests\n")
    raise SystemExit(2)

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

DEFAULT_CLIENT_ID = "Ov23liOSBHq0H7pG5sd4"
DEFAULT_OWNER = "nl-digigo"
DEFAULT_REPO = "NLCS"
DEFAULT_SCOPE = "repo"

DEVICE_CODE_URL = "https://github.com/login/device/code"
TOKEN_URL = "https://github.com/login/oauth/access_token"
GRANT_TYPE = "urn:ietf:params:oauth:grant-type:device_code"
API = "https://api.github.com"


def _eprint(msg: str = "") -> None:
    sys.stderr.write(msg + "\n")
    sys.stderr.flush()


# ---------------------------------------------------------------------------
# Login (device flow) - zelfde aanpak als github_issues.py
# ---------------------------------------------------------------------------
def request_device_code(client_id: str = DEFAULT_CLIENT_ID,
                        scope: str = DEFAULT_SCOPE) -> dict:
    try:
        resp = requests.post(DEVICE_CODE_URL, headers={"Accept": "application/json"},
                             data={"client_id": client_id, "scope": scope}, timeout=30)
    except requests.exceptions.RequestException as exc:
        raise SystemExit(f"Netwerkfout bij verbinden met GitHub: {exc}")
    if resp.status_code != 200:
        raise SystemExit(f"GitHub gaf status {resp.status_code}: {resp.text[:200]}")
    data = resp.json()
    if data.get("error") or "device_code" not in data:
        raise SystemExit(f"Inloggen mislukt: {data.get('error_description') or data}")
    return data


def poll_for_token(client_id: str, device_code: str, interval: int = 5,
                   expires_in: int = 900) -> str:
    waited, wait = 0, max(int(interval or 5), 5)
    while waited < expires_in:
        time.sleep(wait)
        waited += wait
        try:
            r = requests.post(TOKEN_URL, headers={"Accept": "application/json"},
                              data={"client_id": client_id, "device_code": device_code,
                                    "grant_type": GRANT_TYPE}, timeout=30)
        except requests.exceptions.RequestException as exc:
            raise SystemExit(f"Netwerkfout tijdens inloggen: {exc}")
        d = r.json()
        if d.get("access_token"):
            return d["access_token"]
        err = d.get("error")
        if err == "authorization_pending":
            continue
        if err == "slow_down":
            wait += 5
            continue
        if err == "expired_token":
            raise SystemExit("De inlogcode is verlopen. Probeer opnieuw.")
        if err == "access_denied":
            raise SystemExit("Inloggen is in de browser geweigerd.")
        raise SystemExit(f"Inloggen mislukt: {d.get('error_description') or err}")
    raise SystemExit("Time-out: te lang gewacht op goedkeuring in de browser.")


# ---------------------------------------------------------------------------
# Verslag -> comments
# ---------------------------------------------------------------------------
def collect_comments(verslag_path: str, date_iso: str, tag_prefix: str):
    """Geef lijst van (number, title, body) voor issues met verslagtekst."""
    with open(verslag_path, encoding="utf-8-sig") as f:
        data = json.load(f)
    if not date_iso:
        date_iso = ((data.get("meta") or {}).get("datum_iso") or "").strip()
    if not date_iso:
        raise SystemExit("Geen datum: geef --date JJJJ-MM-DD (of meta.datum_iso).")
    tag = f"[[{tag_prefix}-{date_iso}]]"

    out = []
    seen = set()
    for rij in data.get("rijen", []):
        for it in (rij.get("issues") or []):
            nummer = it.get("number")
            tekst = (it.get("verslag") or "").strip()
            if nummer is None or not tekst:
                continue
            key = int(nummer)
            if key in seen:
                continue
            seen.add(key)
            body = f"{tag}\n\n{tekst}"
            out.append((key, it.get("title", ""), body))
    return out, tag


def post_comment(token, owner, repo, number, body) -> str:
    url = f"{API}/repos/{owner}/{repo}/issues/{number}/comments"
    try:
        r = requests.post(url, headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }, json={"body": body}, timeout=30)
    except requests.exceptions.RequestException as exc:
        raise SystemExit(f"Netwerkfout bij plaatsen comment #{number}: {exc}")
    if r.status_code == 401:
        raise SystemExit("Token geweigerd (401). Controleer de login (scope 'repo').")
    if r.status_code not in (200, 201):
        raise SystemExit(f"Comment #{number} mislukt (status {r.status_code}): "
                         f"{r.text[:200]}")
    return r.json().get("html_url", "")


def cmd_request_code(args) -> int:
    data = request_device_code(args.client_id)
    verify_uri = data.get("verification_uri", "https://github.com/login/device")
    try:
        webbrowser.open(verify_uri)
    except Exception:
        pass
    print(json.dumps({
        "user_code": data["user_code"],
        "verification_uri": verify_uri,
        "device_code": data["device_code"],
        "interval": int(data.get("interval", 5)),
        "expires_in": int(data.get("expires_in", 900)),
    }, ensure_ascii=False))
    return 0


def cmd_post(args) -> int:
    comments, tag = collect_comments(args.verslag, args.date, args.tag_prefix)
    if not comments:
        print("Geen issues met verslagtekst gevonden; niets te plaatsen.")
        return 0

    print(f"Tag: {tag}")
    print(f"{len(comments)} comment(s) in {args.owner}/{args.repo}:\n")
    for number, title, body in comments:
        print(f"  #{number}  {title}")
        for line in body.splitlines():
            print(f"      {line}")
        print()

    if args.dry_run:
        print("DRY-RUN: er is niets geplaatst.")
        return 0

    token = args.token or os.environ.get("GITHUB_TOKEN") or ""
    if not token:
        if not args.device_code:
            raise SystemExit("Geen token en geen --device-code. Doe eerst "
                             "'request-code' en geef --device-code mee.")
        token = poll_for_token(args.client_id, args.device_code,
                               args.interval, args.expires)
        _eprint("Ingelogd.")

    ok = 0
    for number, title, body in comments:
        link = post_comment(token, args.owner, args.repo, number, body)
        ok += 1
        print(f"GEPLAATST  #{number}  -> {link}")
    del token
    print(f"\nKlaar: {ok}/{len(comments)} comment(s) geplaatst.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    rc = sub.add_parser("request-code", help="Login stap 1: device-code tonen.")
    rc.add_argument("--client-id", default=DEFAULT_CLIENT_ID)
    rc.set_defaults(func=cmd_request_code)

    po = sub.add_parser("post", help="Comments plaatsen (of --dry-run tonen).")
    po.add_argument("--verslag", required=True, help="verslag-JSON.")
    po.add_argument("--date", default="", help="Vergaderdatum JJJJ-MM-DD (voor de tag).")
    po.add_argument("--tag-prefix", default="expertcommissie")
    po.add_argument("--dry-run", action="store_true",
                    help="Toon alleen wat geplaatst zou worden; plaats niets.")
    po.add_argument("--device-code", default="", help="Device-code uit request-code.")
    po.add_argument("--interval", type=int, default=5)
    po.add_argument("--expires", type=int, default=900)
    po.add_argument("--token", default="", help="PAT i.p.v. browser-login (optioneel).")
    po.add_argument("--owner", default=DEFAULT_OWNER)
    po.add_argument("--repo", default=DEFAULT_REPO)
    po.add_argument("--client-id", default=DEFAULT_CLIENT_ID)
    po.set_defaults(func=cmd_post)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
