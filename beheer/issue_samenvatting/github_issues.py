#!/usr/bin/env python3
"""
github_issues.py - NLCS GitHub-issues ophalen, filteren en samenvatten.

Zelfstandig script voor de skill 'issue-samenvatting'. Drie subcommando's:

  fetch   Log in op GitHub (browser, OAuth device flow) en haal de milestones,
          labels en issues (titel + tekst + comments) op -> JSON. Print de
          beschikbare milestones en labels zodat er een keuze gemaakt kan worden.

  filter  Selecteer uit die JSON de issues die bij de gekozen milestone(s) EN
          het gekozen label horen -> kleinere JSON (alleen die issues + tekst).

  build   Bouw een digiGO-HTML-pagina met per issue een samenvatting van maximaal
          10 korte zinnen (de samenvattingen komen uit een apart JSON-bestand).

De tekstanalyse/samenvatting zelf doet Claude (de skill): die leest de gefilterde
issues en schrijft per issue maximaal 10 korte zinnen naar een summaries.json.

Login: OAuth device flow met een publieke client-ID (geen geheim). Het token
blijft alleen in het geheugen van het 'fetch'-proces; het wordt NOOIT op schijf
bewaard en NOOIT geprint. Een Personal Access Token kan met --token (of de
omgevingsvariabele GITHUB_TOKEN) worden meegegeven; dan wordt niet ingelogd.
"""

from __future__ import annotations

import argparse
import datetime
import html as _html
import json
import os
import sys
import tempfile
import time
import webbrowser

try:
    import requests
except ImportError:
    sys.stderr.write(
        "FOUT: de module 'requests' ontbreekt. Installeer met:\n"
        "  python -m pip install requests\n")
    raise SystemExit(2)

# Publieke client-ID van de GitHub OAuth App (met 'Device Flow' aan). Dit is
# GEEN geheim: OAuth client-id's zijn publieke identifiers. Zelfde App als de
# NLCS release-notes-tool.
DEFAULT_CLIENT_ID = "Ov23liOSBHq0H7pG5sd4"
DEFAULT_OWNER = "nl-digigo"
DEFAULT_REPO = "NLCS"
DEFAULT_SCOPE = "repo"

DEVICE_CODE_URL = "https://github.com/login/device/code"
TOKEN_URL = "https://github.com/login/oauth/access_token"
GRANT_TYPE = "urn:ietf:params:oauth:grant-type:device_code"
GRAPHQL_URL = "https://api.github.com/graphql"

WORKDIR = os.path.join(tempfile.gettempdir(), "nlcs-issues")
DEFAULT_OUTPUT_DIR = (r"C:\Users\100289\OneDrive - CROW\Documents\GitHub"
                      r"\NLCSdev\docs\changelog\expertcommissie")


for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _eprint(msg: str = "") -> None:
    sys.stderr.write(msg + "\n")
    sys.stderr.flush()


# ---------------------------------------------------------------------------
# Inloggen (OAuth device flow)
# ---------------------------------------------------------------------------
def request_device_code(client_id: str = DEFAULT_CLIENT_ID,
                        scope: str = DEFAULT_SCOPE) -> dict:
    """Vraag een device-/gebruikerscode aan bij GitHub (geen token; geen geheim)."""
    try:
        resp = requests.post(
            DEVICE_CODE_URL, headers={"Accept": "application/json"},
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
    """Wacht (pollend) tot de gebruiker in de browser akkoord geeft; geef token."""
    waited = 0
    wait = max(int(interval or 5), 5)
    while waited < expires_in:
        time.sleep(wait)
        waited += wait
        try:
            r = requests.post(
                TOKEN_URL, headers={"Accept": "application/json"},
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


def login_device_flow(client_id: str = DEFAULT_CLIENT_ID,
                      scope: str = DEFAULT_SCOPE) -> str:
    """Volledige device-flow login in één aanroep (code tonen + pollen)."""
    data = request_device_code(client_id, scope)
    verify_uri = data.get("verification_uri", "https://github.com/login/device")
    _eprint("\n" + "=" * 54)
    _eprint("  INLOGGEN OP GITHUB (browser)")
    _eprint("  1. Open:  " + verify_uri)
    _eprint("  2. Typ de code:   " + data["user_code"])
    _eprint("=" * 54 + "\n")
    try:
        webbrowser.open(verify_uri)
    except Exception:
        pass
    token = poll_for_token(client_id, data["device_code"],
                           int(data.get("interval", 5)),
                           int(data.get("expires_in", 900)))
    _eprint("Ingelogd.\n")
    return token


# ---------------------------------------------------------------------------
# GraphQL
# ---------------------------------------------------------------------------
def graphql(token: str, query: str, variables: dict) -> dict:
    try:
        resp = requests.post(
            GRAPHQL_URL,
            headers={"Authorization": f"Bearer {token}",
                     "Content-Type": "application/json"},
            json={"query": query, "variables": variables}, timeout=30)
    except requests.exceptions.RequestException as exc:
        raise SystemExit(f"Netwerkfout bij verbinden met GitHub: {exc}")
    if resp.status_code == 401:
        raise SystemExit("Token geweigerd (401). Controleer de login/het token "
                         "(classic PAT met 'repo'-scope).")
    if resp.status_code != 200:
        raise SystemExit(f"GitHub gaf status {resp.status_code}: {resp.text[:200]}")
    payload = resp.json()
    if "errors" in payload:
        msgs = "; ".join(e.get("message", str(e)) for e in payload["errors"])
        raise SystemExit(f"GraphQL-fout: {msgs}")
    return payload["data"]


_ISSUES_QUERY = """
query($owner:String!,$repo:String!,$after:String,$states:[IssueState!]){
  repository(owner:$owner,name:$repo){
    issues(first:100,after:$after,states:$states,
           orderBy:{field:CREATED_AT,direction:ASC}){
      pageInfo{ hasNextPage endCursor }
      nodes{
        number title state url body
        labels(first:100){ nodes{ name } }
        milestone{ title }
        comments(first:100){ pageInfo{ hasNextPage } nodes{ body } }
      }
    }
  }
}
"""

_MILESTONES_QUERY = """
query($owner:String!,$repo:String!,$after:String){
  repository(owner:$owner,name:$repo){
    milestones(first:100,after:$after){
      pageInfo{ hasNextPage endCursor }
      nodes{ number title state }
    }
  }
}
"""

_LABELS_QUERY = """
query($owner:String!,$repo:String!,$after:String){
  repository(owner:$owner,name:$repo){
    labels(first:100,after:$after){
      pageInfo{ hasNextPage endCursor }
      nodes{ name }
    }
  }
}
"""


def _paginate(token, owner, repo, query, key, extra=None):
    nodes, after = [], None
    while True:
        variables = {"owner": owner, "repo": repo, "after": after}
        if extra:
            variables.update(extra)
        data = graphql(token, query, variables)
        repo_node = data.get("repository")
        if repo_node is None:
            raise SystemExit(f"Repository '{owner}/{repo}' niet gevonden of geen "
                             "toegang. Controleer owner/repo en de rechten.")
        conn = repo_node[key]
        nodes.extend(conn["nodes"])
        if conn["pageInfo"]["hasNextPage"]:
            after = conn["pageInfo"]["endCursor"]
        else:
            return nodes


def _node_to_issue(node: dict) -> dict:
    return {
        "number": node["number"],
        "title": node["title"],
        "state": node["state"],
        "url": node["url"],
        "milestone": node["milestone"]["title"] if node["milestone"] else None,
        "labels": [l["name"] for l in node["labels"]["nodes"]],
        "body": node.get("body") or "",
        "comments": [c.get("body") or "" for c in node["comments"]["nodes"]],
    }


# ---------------------------------------------------------------------------
# fetch
# ---------------------------------------------------------------------------
def _do_fetch_and_write(token: str, owner: str, repo: str, states_csv: str,
                        out: str) -> int:
    states = [s.strip().upper() for s in states_csv.split(",") if s.strip()]
    _eprint(f"Issues ophalen ({'/'.join(states)}) uit {owner}/{repo}...")

    issue_nodes = _paginate(token, owner, repo, _ISSUES_QUERY, "issues",
                            extra={"states": states})
    issues = [_node_to_issue(n) for n in issue_nodes]
    ms_nodes = _paginate(token, owner, repo, _MILESTONES_QUERY, "milestones")
    lbl_nodes = _paginate(token, owner, repo, _LABELS_QUERY, "labels")
    del token  # niet langer nodig; nooit bewaren

    milestones = sorted(({"number": n["number"], "title": n["title"],
                          "state": n.get("state")} for n in ms_nodes),
                        key=lambda m: m["title"].casefold())
    all_labels = sorted({n["name"] for n in lbl_nodes}, key=str.casefold)

    payload = {
        "owner": owner, "repo": repo, "states": states,
        "fetched_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "milestones": milestones, "labels": all_labels, "issues": issues,
    }
    out_path = os.path.abspath(out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    # Tellingen per milestone/label (binnen de opgehaalde status-selectie).
    ms_count: dict = {}
    lbl_count: dict = {}
    for it in issues:
        if it["milestone"]:
            ms_count[it["milestone"]] = ms_count.get(it["milestone"], 0) + 1
        for lb in it["labels"]:
            lbl_count[lb] = lbl_count.get(lb, 0) + 1

    print(f"OK: {len(issues)} issues ({'/'.join(states)}) opgehaald.")
    print(f"JSON: {out_path}\n")
    print("MILESTONES met issues (in deze status-selectie):")
    if ms_count:
        for title in sorted(ms_count, key=str.casefold):
            print(f"  - {title}  ({ms_count[title]})")
    else:
        print("  (geen enkele van de opgehaalde issues heeft een milestone)")
    print("\nLABELS met issues (in deze status-selectie):")
    if lbl_count:
        for name in sorted(lbl_count, key=str.casefold):
            print(f"  - {name}  ({lbl_count[name]})")
    else:
        print("  (geen labels op de opgehaalde issues)")
    return 0


def cmd_fetch(args) -> int:
    """Login (inline device flow of --token) + ophalen in één aanroep."""
    token = args.token or os.environ.get("GITHUB_TOKEN") or ""
    if not token:
        token = login_device_flow(args.client_id)
    return _do_fetch_and_write(token, args.owner, args.repo, args.states, args.out)


def cmd_request_code(args) -> int:
    """Stap 1 van de login: toon de code + URL (wacht niet)."""
    data = request_device_code(args.client_id)
    verify_uri = data.get("verification_uri", "https://github.com/login/device")
    try:
        webbrowser.open(verify_uri)
    except Exception:
        pass
    # Machine-leesbaar voor de volgende stap (device_code is GEEN access-token).
    print(json.dumps({
        "user_code": data["user_code"],
        "verification_uri": verify_uri,
        "device_code": data["device_code"],
        "interval": int(data.get("interval", 5)),
        "expires_in": int(data.get("expires_in", 900)),
    }, ensure_ascii=False))
    return 0


def cmd_poll(args) -> int:
    """Stap 2 van de login: wacht op goedkeuring, haal daarna de issues op."""
    token = poll_for_token(args.client_id, args.device_code,
                           args.interval, args.expires)
    return _do_fetch_and_write(token, args.owner, args.repo, args.states, args.out)


# ---------------------------------------------------------------------------
# filter
# ---------------------------------------------------------------------------
def cmd_filter(args) -> int:
    with open(args.inp, encoding="utf-8-sig") as f:
        data = json.load(f)
    chosen_ms = [m.strip() for m in args.milestones.split(",") if m.strip()]
    if not 1 <= len(chosen_ms) <= 2:
        raise SystemExit("Kies één of twee milestones (--milestones \"A,B\").")
    label = args.label.strip()
    if not label:
        raise SystemExit("Geef één label op (--label \"X\").")

    def _norm(s: str) -> str:
        # Negeer zero-width tekens (komen in sommige milestone-titels voor).
        return "".join(c for c in (s or "")
                       if c not in "​‌‍﻿").strip().casefold()

    ms_set = {_norm(m) for m in chosen_ms}
    matched = [it for it in data["issues"]
               if _norm(it["milestone"]) in ms_set
               and _norm(label) in {_norm(l) for l in it["labels"]}]
    matched.sort(key=lambda it: ((it["milestone"] or "").casefold(), it["number"]))

    out = {
        "owner": data.get("owner"), "repo": data.get("repo"),
        "states": data.get("states"), "milestones": chosen_ms, "label": label,
        "issues": matched,
    }
    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(f"OK: {len(matched)} issue(s) met milestone {chosen_ms} + label "
          f"'{label}'.")
    print(f"JSON: {out_path}\n")
    for it in matched:
        print(f"  #{it['number']}  [{it['milestone']}]  {it['title']}")
    if not matched:
        print("  (geen enkel issue voldoet aan deze combinatie)")
    return 0


# ---------------------------------------------------------------------------
# build (HTML)
# ---------------------------------------------------------------------------
def esc(t) -> str:
    return _html.escape("" if t is None else str(t), quote=True)


_STYLE = """
:root{--yellow:#FFE103;--black:#000;--ink:#1D1D1B;--blue:#009DDB;--red:#FF404B;
      --green:#3FA534;--orange:#EC641A;--grey:#DCDCDC;--grey2:#818181;}
*{box-sizing:border-box;}
body{font-family:Calibri,"Segoe UI",sans-serif;margin:0;background:#f4f5f6;color:var(--ink);}
.site-header{background:var(--black);border-bottom:6px solid var(--yellow);
    padding:16px 28px;display:flex;align-items:center;gap:16px;flex-wrap:wrap;}
.site-header .mark{color:var(--yellow);font-weight:800;font-size:1.2rem;letter-spacing:.5px;}
.site-header h1{color:#fff;font-size:1.25rem;font-weight:600;margin:0;}
.wrap{max-width:1000px;margin:0 auto;padding:22px 28px 48px;}
.info{color:var(--grey2);margin:0 0 6px;font-size:.95rem;}
.sel{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 20px;}
.chip{display:inline-block;background:#fff;border:1px solid var(--grey);border-radius:999px;
    padding:3px 12px;font-size:.82rem;}
.chip b{color:var(--ink);}
.chip.label{border-color:var(--blue);background:#eaf7fd;}
.ms-head{margin:26px 0 10px;font-size:1.05rem;border-left:5px solid var(--blue);
    padding-left:10px;}
.issue{background:#fff;border:1px solid var(--grey);border-radius:5px;
    padding:14px 18px;margin:0 0 14px;}
.issue h3{margin:0 0 4px;font-size:1rem;}
.issue h3 a{color:var(--ink);text-decoration:none;}
.issue h3 a:hover{text-decoration:underline;}
.issue .meta{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 10px;font-size:.78rem;
    color:var(--grey2);align-items:center;}
.badge{display:inline-block;border-radius:3px;padding:1px 8px;font-size:.72rem;
    font-weight:700;color:#fff;}
.badge.open{background:var(--green);}
.badge.closed{background:var(--grey2);}
.num{font-family:Consolas,monospace;color:var(--blue);font-weight:700;}
.issue .sum{margin:0 0 6px;}
.issue .sum:last-of-type{margin-bottom:0;}
.issue .sum p{margin:4px 0;font-size:.9rem;line-height:1.45;}
.lbl{display:inline-block;font-size:.68rem;font-weight:700;color:#fff;border-radius:3px;
    padding:1px 7px;margin-right:6px;vertical-align:1px;white-space:nowrap;}
.lbl.prob{background:var(--red);}
.lbl.opl{background:var(--green);}
.issue .nosum{color:var(--grey2);font-style:italic;font-size:.88rem;}
.site-footer{border-top:4px solid var(--yellow);background:var(--black);color:#cfcfcf;
    padding:12px 28px;font-size:.82rem;}
.site-footer b{color:var(--yellow);}
"""

def _issue_html(it: dict, summary) -> str:
    state = (it.get("state") or "").upper()
    badge_cls = "open" if state == "OPEN" else "closed"
    badge_txt = "open" if state == "OPEN" else "gesloten"
    labels = " · ".join(esc(l) for l in it.get("labels", [])) or "—"
    parts = ['<div class="issue">',
             f'<h3><a href="{esc(it.get("url"))}" target="_blank" rel="noopener">'
             f'<span class="num">#{esc(it.get("number"))}</span> '
             f'{esc(it.get("title"))}</a></h3>',
             '<div class="meta">'
             f'<span class="badge {badge_cls}">{badge_txt}</span>'
             f'<span>milestone: <b>{esc(it.get("milestone") or "—")}</b></span>'
             f'<span>labels: {labels}</span></div>']
    # Eén issue kan meerdere probleem/oplossing-paren hebben (als er meerdere
    # problemen door elkaar worden besproken). Accepteer zowel één object
    # {probleem, oplossing} als een lijst van zulke objecten.
    pairs = summary if isinstance(summary, list) else [summary] if summary else []
    pairs = [p for p in pairs if isinstance(p, dict)
             and (str(p.get("probleem", "")).strip()
                  or str(p.get("oplossing", "")).strip())]
    multi = len(pairs) > 1
    if pairs:
        for i, p in enumerate(pairs, 1):
            probleem = str(p.get("probleem", "")).strip()
            oplossing = str(p.get("oplossing", "")).strip()
            parts.append('<div class="sum">')
            nr = f" {i}" if multi else ""
            if probleem:
                parts.append(f'<p><span class="lbl prob">Probleem{nr}</span> '
                             f'{esc(probleem)}</p>')
            if oplossing:
                parts.append('<p><span class="lbl opl">Gewenste oplossing'
                             f'{nr}</span> {esc(oplossing)}</p>')
            parts.append('</div>')
    else:
        parts.append('<p class="nosum">(geen samenvatting beschikbaar)</p>')
    parts.append("</div>")
    return "".join(parts)


def cmd_build(args) -> int:
    with open(args.matched, encoding="utf-8-sig") as f:
        data = json.load(f)
    summaries = {}
    if args.summaries and os.path.isfile(args.summaries):
        with open(args.summaries, encoding="utf-8-sig") as f:
            raw = json.load(f)
        summaries = {str(k): v for k, v in raw.items()}

    issues = data.get("issues", [])
    label = data.get("label", "")
    chosen_ms = data.get("milestones", [])
    states = data.get("states", [])
    today = datetime.date.today().isoformat()

    # Waarschuw bij issues zonder samenvatting.
    for it in issues:
        if not summaries.get(str(it["number"])):
            _eprint(f"LET OP: issue #{it['number']} heeft geen samenvatting.")

    title = args.title or (
        f"Issue-samenvatting {' + '.join(chosen_ms)} — label '{label}'")

    # Groepeer per milestone (volgorde zoals gekozen).
    order = {m.casefold(): i for i, m in enumerate(chosen_ms)}
    groups: dict = {}
    for it in issues:
        groups.setdefault(it.get("milestone") or "—", []).append(it)

    body = []
    for ms in sorted(groups, key=lambda m: order.get(m.casefold(), 99)):
        body.append(f'<h2 class="ms-head">Milestone: {esc(ms)} '
                    f'<span style="color:var(--grey2);font-weight:400;font-size:.8rem">'
                    f'({len(groups[ms])} issue(s))</span></h2>')
        for it in groups[ms]:
            body.append(_issue_html(it, summaries.get(str(it["number"]), [])))

    sel_chips = "".join(
        [f'<span class="chip"><b>Milestone:</b> {esc(m)}</span>' for m in chosen_ms] +
        [f'<span class="chip label"><b>Label:</b> {esc(label)}</span>',
         f'<span class="chip"><b>Status:</b> {esc("/".join(states) or "—")}</span>',
         f'<span class="chip"><b>Issues:</b> {len(issues)}</span>'])

    page = [
        "<!DOCTYPE html>", '<html lang="nl"><head><meta charset="UTF-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">',
        f"<title>{esc(title)}</title><style>{_STYLE}</style></head><body>",
        '<header class="site-header"><span class="mark">digiGO</span>'
        f'<h1>{esc(title)}</h1></header>',
        '<div class="wrap">',
        f'<p class="info">Gegenereerd op {today} · '
        f'{data.get("owner")}/{data.get("repo")} · per issue het probleem en de '
        f'gewenste oplossing (elk 1–2 zinnen; meerdere paren als er meerdere '
        f'problemen spelen).</p>',
        f'<div class="sel">{sel_chips}</div>',
    ]
    page.extend(body)
    if not issues:
        page.append('<p class="nosum">Geen issues gevonden voor deze selectie.</p>')
    page.append("</div>")
    page.append('<footer class="site-footer"><b>digiGO</b> · '
                "NLCS issue-samenvatting</footer></body></html>")

    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(page))
    print(f"OK: {len(issues)} issue(s) in de pagina.")
    print(f"HTML: {out_path}")
    return 0


# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("fetch", help="Login + issues/milestones/labels ophalen.")
    f.add_argument("--owner", default=DEFAULT_OWNER)
    f.add_argument("--repo", default=DEFAULT_REPO)
    f.add_argument("--states", default="OPEN",
                   help="OPEN, CLOSED of OPEN,CLOSED (standaard OPEN).")
    f.add_argument("--out", default=os.path.join(WORKDIR, "issues.json"))
    f.add_argument("--token", default="", help="PAT i.p.v. browser-login (optioneel).")
    f.add_argument("--client-id", default=DEFAULT_CLIENT_ID)
    f.set_defaults(func=cmd_fetch)

    rc = sub.add_parser("request-code",
                        help="Login stap 1: toon de device-code + GitHub-URL.")
    rc.add_argument("--client-id", default=DEFAULT_CLIENT_ID)
    rc.set_defaults(func=cmd_request_code)

    po = sub.add_parser("poll",
                        help="Login stap 2: wacht op goedkeuring + haal op.")
    po.add_argument("--device-code", required=True)
    po.add_argument("--interval", type=int, default=5)
    po.add_argument("--expires", type=int, default=900)
    po.add_argument("--owner", default=DEFAULT_OWNER)
    po.add_argument("--repo", default=DEFAULT_REPO)
    po.add_argument("--states", default="OPEN")
    po.add_argument("--out", default=os.path.join(WORKDIR, "issues.json"))
    po.add_argument("--client-id", default=DEFAULT_CLIENT_ID)
    po.set_defaults(func=cmd_poll)

    fl = sub.add_parser("filter", help="Issues met milestone(s) + label selecteren.")
    fl.add_argument("--in", dest="inp", default=os.path.join(WORKDIR, "issues.json"))
    fl.add_argument("--milestones", required=True,
                    help="Eén of twee milestone-titels, komma-gescheiden.")
    fl.add_argument("--label", required=True, help="Eén labelnaam.")
    fl.add_argument("--out", default=os.path.join(WORKDIR, "matched.json"))
    fl.set_defaults(func=cmd_filter)

    b = sub.add_parser("build", help="HTML-pagina bouwen uit issues + samenvattingen.")
    b.add_argument("--matched", default=os.path.join(WORKDIR, "matched.json"))
    b.add_argument("--summaries", default=os.path.join(WORKDIR, "summaries.json"))
    b.add_argument("--out", required=True, help="Pad van de HTML-pagina.")
    b.add_argument("--title", default="")
    b.set_defaults(func=cmd_build)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
