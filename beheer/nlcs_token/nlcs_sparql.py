#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nlcs_sparql - gedeelde helpers voor de NLCS-console-querytools.

- normalize_endpoint: http->https en /sparql erachter (zoals nlcs-laagnamen).
- get_credentials(endpoint): 1) token uit de Windows-kluis o.b.v. de omgeving in de
  link, 2) env NLCS_KEY/NLCS_SECRET, 3) verborgen prompt. Nooit op schijf, nooit
  geprint.
- run_sparql: POST de query (urllib, HTTP Basic-auth, Accept text/csv) en geef de
  tekst terug; nette foutafhandeling (401/403 = login geweigerd).

Wordt geimporteerd door nlcs_query.py (en kan door andere tools hergebruikt worden).
Stdlib-only.
"""
import base64
import os
import sys
import urllib.error
import urllib.request

# Tokenopslag (Windows Credential Manager). Zelfde map als deze module.
try:
    import nlcs_cred
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import nlcs_cred
    except ImportError:
        nlcs_cred = None


def normalize_endpoint(raw: str) -> str:
    """http -> https en /sparql eraan plakken (zonder dubbel toe te voegen)."""
    url = (raw or "").strip()
    if url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    elif not url.startswith("https://"):
        url = "https://" + url.lstrip("/")
    url = url.split("#", 1)[0].split("?", 1)[0].rstrip("/")
    if not url.endswith("/sparql"):
        url += "/sparql"
    return url


def get_credentials(endpoint=None):
    """(key, secret) ophalen. Volgorde:
      1) Windows-kluis op basis van de omgeving (test/acceptance/live) uit de link;
      2) omgevingsvariabelen NLCS_KEY/NLCS_SECRET;
      3) verborgen prompt (getpass).
    Nooit printen, nooit opslaan."""
    if nlcs_cred is not None and endpoint:
        env = nlcs_cred.detect_env(endpoint)
        if env:
            key, secret = nlcs_cred.load_token(env)
            if key and secret:
                print(f"Login: token voor omgeving '{env}' uit de Windows-kluis "
                      f"gebruikt.")
                return key, secret
    key = os.environ.get("NLCS_KEY")
    secret = os.environ.get("NLCS_SECRET")
    if key and secret:
        print("Login: NLCS_KEY/NLCS_SECRET uit omgevingsvariabelen gebruikt.")
        return key, secret
    import getpass
    print("Login voor het NLCS-endpoint (Laces access token). "
          "Invoer blijft verborgen en wordt niet bewaard.")
    try:
        key = key or getpass.getpass("  Access key (username): ")
        secret = secret or getpass.getpass("  Access secret (password): ")
    except (EOFError, KeyboardInterrupt):
        print("\nAfgebroken: geen login ingevoerd.", file=sys.stderr)
        raise SystemExit(1)
    if not key or not secret:
        print("FOUT: key en secret zijn allebei verplicht.", file=sys.stderr)
        raise SystemExit(2)
    return key, secret


def run_sparql(endpoint: str, query: str, key: str, secret: str,
               accept: str = "text/csv", timeout: int = 180) -> str:
    """POST de SPARQL-query en geef de responstekst terug. SystemExit bij fouten."""
    token = base64.b64encode(f"{key}:{secret}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        endpoint, data=query.encode("utf-8"), method="POST",
        headers={
            "Content-Type": "application/sparql-query",
            "Accept": accept,
            "Authorization": "Basic " + token,
            "User-Agent": "nlcs-query/1.0",
        })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:400]
        if e.code in (401, 403):
            print("FOUT: login geweigerd (controleer je access key/secret en of je "
                  "rechten op deze publicatie hebt).", file=sys.stderr)
        else:
            print(f"FOUT: endpoint gaf HTTP {e.code}. {body}", file=sys.stderr)
        raise SystemExit(1)
    except urllib.error.URLError as e:
        print(f"FOUT: kan het endpoint niet bereiken ({e.reason}).", file=sys.stderr)
        raise SystemExit(1)
