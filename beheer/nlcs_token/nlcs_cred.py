#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nlcs_cred - gedeelde Laces-tokenopslag in de Windows Credential Manager.

Bewaart per NLCS-omgeving (test / acceptance / live) EEN Laces access token
(Token-ID + wachtwoord/secret). Het wordt door Windows versleuteld met DPAPI
(CryptProtectData, per gebruiker) en als cijfertekst in een bestand onder
%LOCALAPPDATA%\\NLCS-Laces\\<omgeving>.bin bewaard. Geen platte tekst op schijf, geen
extra pip-dependency (puur ctypes op crypt32). DPAPI heeft geen kleine groottelimiet,
dus ook lange (JWT-achtige) secrets passen. Oude tokens die nog in de Windows
Credential Manager staan, worden bij het lezen als fallback meegenomen.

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
import json
import os
import sys
from ctypes import wintypes

# ---- Windows Credential Manager (advapi32) via ctypes ----------------------
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
TARGET_PREFIX = "NLCS-Laces:"          # oude kluis-sleutel per omgeving (fallback-lezen)
ENVIRONMENTS = ("test", "acceptance", "live")
STORE_DIRNAME = "NLCS-Laces"           # map onder %LOCALAPPDATA% met de .bin-bestanden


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


# ---- DPAPI (crypt32) voor versleutelde bestandsopslag ----------------------
class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_byte))]


_crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_crypt32.CryptProtectData.argtypes = [
    ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR, ctypes.POINTER(DATA_BLOB),
    ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
_crypt32.CryptProtectData.restype = wintypes.BOOL
_crypt32.CryptUnprotectData.argtypes = _crypt32.CryptProtectData.argtypes
_crypt32.CryptUnprotectData.restype = wintypes.BOOL
_kernel32.LocalFree.argtypes = [ctypes.c_void_p]
_kernel32.LocalFree.restype = ctypes.c_void_p


def _dpapi(func, data: bytes) -> bytes:
    buf = ctypes.create_string_buffer(bytes(data), len(data))
    blob_in = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    blob_out = DATA_BLOB()
    if not func(ctypes.byref(blob_in), None, None, None, None, 0,
                ctypes.byref(blob_out)):
        raise OSError(f"DPAPI {func.__name__} mislukte "
                      f"(WinError {ctypes.get_last_error()})")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        _kernel32.LocalFree(blob_out.pbData)


def _protect(data: bytes) -> bytes:
    return _dpapi(_crypt32.CryptProtectData, data)


def _unprotect(data: bytes) -> bytes:
    return _dpapi(_crypt32.CryptUnprotectData, data)


def _store_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = os.path.join(base, STORE_DIRNAME)
    os.makedirs(d, exist_ok=True)
    return d


def _store_file(env: str) -> str:
    return os.path.join(_store_dir(), f"{env}.bin")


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
    """Sla (key, secret) versleuteld (DPAPI) op in %LOCALAPPDATA%/NLCS-Laces/<env>.bin.
    Een eventueel oud token in de Windows Credential Manager wordt opgeruimd."""
    env = _norm_env(env)
    payload = json.dumps({"key": key, "secret": secret}).encode("utf-8")
    enc = _protect(payload)
    tmp = _store_file(env) + ".tmp"
    with open(tmp, "wb") as f:
        f.write(enc)
    os.replace(tmp, _store_file(env))
    # oude Credential-Manager-entry opruimen zodat er één bron van waarheid is
    try:
        _advapi.CredDeleteW(_target(env), CRED_TYPE_GENERIC, 0)
    except Exception:
        pass


def _load_from_credman(env: str):
    """Fallback: oud token uit de Windows Credential Manager, of (None, None)."""
    ptr = PCREDENTIAL()
    if not _advapi.CredReadW(_target(env), CRED_TYPE_GENERIC, 0, ctypes.byref(ptr)):
        return None, None
    try:
        cred = ptr.contents
        key = cred.UserName or ""
        size = cred.CredentialBlobSize
        secret = (ctypes.string_at(cred.CredentialBlob, size).decode("utf-16-le")
                  if size and cred.CredentialBlob else "")
        return key, secret
    finally:
        _advapi.CredFree(ptr)


def load_token(env: str):
    """(key, secret) voor de omgeving, of (None, None) als niet gezet.
    Leest eerst het DPAPI-bestand, daarna (fallback) de Credential Manager."""
    try:
        env = _norm_env(env)
    except ValueError:
        return None, None
    fp = _store_file(env)
    if os.path.isfile(fp):
        try:
            with open(fp, "rb") as f:
                data = json.loads(_unprotect(f.read()).decode("utf-8"))
            key = data.get("key") or ""
            secret = data.get("secret") or ""
            if key and secret:
                return key, secret
        except Exception:
            pass
    return _load_from_credman(env)


def delete_token(env: str) -> bool:
    """Verwijder het token uit beide opslagen (DPAPI-bestand + Credential Manager)."""
    env = _norm_env(env)
    removed = False
    fp = _store_file(env)
    if os.path.isfile(fp):
        try:
            os.remove(fp)
            removed = True
        except OSError:
            pass
    if _advapi.CredDeleteW(_target(env), CRED_TYPE_GENERIC, 0):
        removed = True
    return removed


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
    try:
        store_token(env, key, secret)
    except ValueError as e:
        print(f"FOUT: {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"FOUT: opslaan in de Windows-kluis mislukte ({e}).", file=sys.stderr)
        return 1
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
