"""
pm_auto.py - automatische bron + login voor de Publicatie-Merger.

Zodat de gebruiker niets meer hoeft in te vullen (alleen op 'Samenvoegen' klikken):

  * de PUBLICATIELIJST komt uit het bestand `merger-testlijst` (naast de tool, en
    meegebundeld in de .exe) — dat zijn de volledige, versioned publicatie-URL's;
  * de LOGIN komt uit de Windows Credential Manager, dezelfde kluis als de andere
    NLCS-skills (zie /nlcs-token). De juiste omgeving (test/acceptance/live) wordt
    afgeleid uit de eerste URL in de lijst.

Credentials worden nooit op schijf geschreven of geprint.
"""

import os
import sys


def _base_dir() -> str:
    """Map waarin de meegeleverde bestanden staan (exe: sys._MEIPASS, anders hier)."""
    if getattr(sys, "frozen", False):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


def testlijst_path(explicit: str | None = None) -> str:
    """Pad naar `merger-testlijst` — expliciet, meegebundeld of naast dit script."""
    if explicit and os.path.isfile(explicit):
        return explicit
    cand = os.path.join(_base_dir(), "merger-testlijst")
    if os.path.isfile(cand):
        return cand
    # dev-fallback: altijd naast dit bronbestand
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "merger-testlijst")
    return here if os.path.isfile(here) else cand


def read_testlijst(path: str | None = None) -> list[str]:
    """Lees de publicatie-URL's uit `merger-testlijst`.

    Elke regel is een volledige URL met een trailing komma; lege regels en
    commentaar (#) worden overgeslagen, de komma en witruimte worden gestript.
    """
    p = testlijst_path(path)
    urls: list[str] = []
    with open(p, encoding="utf-8-sig") as f:
        for line in f:
            u = line.strip().rstrip(",").strip()
            if u and not u.startswith("#") and u.lower().startswith("http"):
                u = u.rstrip("/")
                if u not in urls:
                    urls.append(u)
    return urls


def _load_cred_module():
    """Importeer nlcs_cred (Windows-kluis) — meegebundeld of uit ../nlcs_token."""
    try:
        import nlcs_cred  # meegebundeld in de .exe (--add-data)
        return nlcs_cred
    except ImportError:
        pass
    for rel in ("nlcs_token", os.path.join("..", "nlcs_token")):
        d = os.path.abspath(os.path.join(_base_dir(), rel))
        if os.path.isfile(os.path.join(d, "nlcs_cred.py")):
            sys.path.insert(0, d)
            try:
                import nlcs_cred
                return nlcs_cred
            except ImportError:
                continue
    return None


def vault_token(urls: list[str]):
    """(key, secret) uit de Windows-kluis o.b.v. de omgeving in de eerste URL.

    Retourneert (None, None) als er geen module, geen URL of geen token is — de
    beller valt dan terug op handmatige invoer. Nooit een exception naar buiten.
    """
    cred = _load_cred_module()
    if not cred or not urls:
        return None, None
    try:
        env = cred.detect_env(urls[0])
        if not env:
            return None, None
        key, secret = cred.load_token(env)
        return (key, secret) if key and secret else (None, None)
    except Exception:
        return None, None


def env_of(urls: list[str]):
    """De omgeving (test/acceptance/live) van de lijst, of None."""
    cred = _load_cred_module()
    if not cred or not urls:
        return None
    try:
        return cred.detect_env(urls[0])
    except Exception:
        return None
