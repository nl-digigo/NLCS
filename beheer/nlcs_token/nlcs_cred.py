#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nlcs_cred - gedeelde Laces-tokenopslag in de Windows Credential Manager.

Bewaart per NLCS-omgeving (test / acceptance / live) EEN Laces access token
(Token-ID + wachtwoord/secret) in de Windows-kluis (DPAPI, per gebruiker). Geen
platte tekst op schijf, geen extra pip-dependency: puur ctypes op advapi32
(CredWriteW/CredReadW/CredDeleteW/CredEnumerateW).

Alle query-tools lezen hieruit, zodat je het token maar EEN keer hoeft klaar te
zetten. De juiste omgeving wordt afgeleid uit de publicatielink (/test/,
/acceptance/, /live/).

CLI (eenmalig klaarzetten):
    nlcs_cred.py set    --env test        # vraagt Token-ID + secret (verborgen)
    nlcs_cred.py set    --env live --key <id>   # secret via verborgen prompt
    nlcs_cred.py list                      # welke omgevingen staan klaar
    nlcs_cred.py delete --env test
    nlcs_cred.py detect --endpoint <link>  # toont de afgeleide omgeving

Als module:
    from nlcs_cred import detect_env, load_token, store_token
    env = detect_env("http://hub.laces.tech/.../nlcs/test/.../versions/5-2-15")
    key, secret = load_token(env)          # of (None, None)
"""
import argparse
import ctypes
import sys
from ctypes import wintypes

# ---- Windows Credential Manager (advapi32) via ctypes ----------------------
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
TARGET_PREFIX = "NLCS-Laces:"          # kluis-sleutel per omgeving
ENVIRONMENTS = ("test", "acceptance", "live")


class CREDENTIAL(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_byte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


PCREDENTIAL = ctypes.POINTER(CREDENTIAL)
_advapi = ctypes.WinDLL("advapi32", use_last_error=True)

_advapi.CredWriteW.argtypes = [PCREDENTIAL, wintypes.DWORD]
_advapi.CredWriteW.restype = wintypes.BOOL
_advapi.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                              ctypes.POINTER(PCREDENTIAL)]
_advapi.CredReadW.restype = wintypes.BOOL
_advapi.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
_advapi.CredDeleteW.restype = wintypes.BOOL
_advapi.CredFree.argtypes = [ctypes.c_void_p]
_advapi.CredFree.restype = None


def _target(env: str) -> str:
    return TARGET_PREFIX + env


def _norm_env(env: str) -> str:
    e = (env or "").strip().lower()
    aliases = {"acc": "acceptance", "acceptatie": "acceptance",
               "accept": "acceptance", "prod": "live", "productie": "live",
               "tst": "test"}
    e = aliases.get(e, e)
    if e not in ENVIRONMENTS:
        raise ValueError(f"onbekende omgeving {env!r}; kies uit {', '.join(ENVIRONMENTS)}")
    return e


def detect_env(link: str):
    """Leid test/acceptance/live af uit een publicatielink (of None)."""
    s = (link or "").lower()
    for env in ENVIRONMENTS:
        if f"/{env}/" in s:
            return env
    # losse varianten
    if "/acceptatie/" in s or "/acc/" in s:
        return "acceptance"
    return None


def store_token(env: str, key: str, secret: str) -> None:
    env = _norm_env(env)
    blob = secret.encode("utf-16-le")
    buf = (ctypes.c_byte * len(blob)).from_buffer_copy(blob)
    cred = CREDENTIAL()
    cred.Type = CRED_TYPE_GENERIC
    cred.TargetName = _target(env)
    cred.UserName = key
    cred.CredentialBlobSize = len(blob)
    cred.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte))
    cred.Persist = CRED_PERSIST_LOCAL_MACHINE
    if not _advapi.CredWriteW(ctypes.byref(cred), 0):
        err = ctypes.get_last_error()
        raise OSError(f"CredWrite mislukte (WinError {err})")


def load_token(env: str):
    """(key, secret) voor de omgeving, of (None, None) als niet gezet."""
    try:
        env = _norm_env(env)
    except ValueError:
        return None, None
    ptr = PCREDENTIAL()
    if not _advapi.CredReadW(_target(env), CRED_TYPE_GENERIC, 0, ctypes.byref(ptr)):
        return None, None
    try:
        cred = ptr.contents
        key = cred.UserName or ""
        size = cred.CredentialBlobSize
        if size and cred.CredentialBlob:
            raw = ctypes.string_at(cred.CredentialBlob, size)
            secret = raw.decode("utf-16-le")
        else:
            secret = ""
        return key, secret
    finally:
        _advapi.CredFree(ptr)


def delete_token(env: str) -> bool:
    env = _norm_env(env)
    return bool(_advapi.CredDeleteW(_target(env), CRED_TYPE_GENERIC, 0))


def available_envs():
    return [e for e in ENVIRONMENTS if load_token(e)[0]]


# ---- CLI -------------------------------------------------------------------
def _cmd_set(args) -> int:
    import getpass
    env = _norm_env(args.env)
    key = args.key or input(f"Token-ID (username) voor {env}: ").strip()
    secret = getpass.getpass(f"Secret/wachtwoord voor {env} (verborgen): ")
    if not key or not secret:
        print("FOUT: zowel Token-ID als secret zijn verplicht.", file=sys.stderr)
        return 2
    store_token(env, key, secret)
    print(f"OK: token voor '{env}' opgeslagen in de Windows-kluis "
          f"(target '{_target(env)}'). Niet geprint, versleuteld door Windows.")
    return 0


def _cmd_list(args) -> int:
    envs = available_envs()
    print("Klaargezette omgevingen:", ", ".join(envs) if envs else "(geen)")
    for e in ENVIRONMENTS:
        k, _ = load_token(e)
        mark = "V" if k else "-"
        hint = f"  (Token-ID begint met {k[:8]}...)" if k else ""
        print(f"  [{mark}] {e}{hint}")
    return 0


def _cmd_delete(args) -> int:
    env = _norm_env(args.env)
    ok = delete_token(env)
    print(f"{'Verwijderd' if ok else 'Niets te verwijderen'}: '{env}'.")
    return 0


def _cmd_detect(args) -> int:
    env = detect_env(args.endpoint)
    print(env or "(onbekend - geen /test/ /acceptance/ /live/ in de link)")
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="NLCS Laces-tokens in de Windows-kluis.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("set", help="Token voor een omgeving opslaan.")
    s.add_argument("--env", required=True, help="test | acceptance | live")
    s.add_argument("--key", default=None, help="Token-ID (anders gevraagd).")
    s.set_defaults(func=_cmd_set)
    lp = sub.add_parser("list", help="Toon welke omgevingen klaarstaan.")
    lp.set_defaults(func=_cmd_list)
    d = sub.add_parser("delete", help="Token van een omgeving verwijderen.")
    d.add_argument("--env", required=True)
    d.set_defaults(func=_cmd_delete)
    dt = sub.add_parser("detect", help="Leid de omgeving af uit een link.")
    dt.add_argument("--endpoint", required=True)
    dt.set_defaults(func=_cmd_detect)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
