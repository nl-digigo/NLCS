"""
pat_core.py - incrementele .pat-generatie uit de NLCS-database.

Haalt de arceringen op uit het (acceptance) nlcs-acceptatie SPARQL-endpoint
(retrieveArceringInfo.rq) en schrijft per arcering een .pat-bestand. Essentieel:

  * ALLEEN nieuwe of inhoudelijk gewijzigde bestanden worden (over)geschreven;
    bestaande .pat's met ongewijzigde inhoud blijven onaangeroerd.
  * "Inhoud" = alles VANAF REGEL 4 (de 3-regelige header met de versie telt NIET
    mee bij de vergelijking) -> een andere versie-regel geldt dus niet als wijziging.
  * Nieuw/gewijzigde bestanden krijgen versie "5-2" in de header; onaangeroerde
    bestanden houden hun bestaande header (bv. concept-5-2-12).

Login komt uit de Windows-kluis (zelfde kluis als de query-skills, /nlcs-token);
er wordt NOOIT om een wachtwoord gevraagd en niets wordt op schijf geprint.
"""

import csv
import io
import os
import sys

# De versie in de header van NIEUWE/gewijzigde .pat-bestanden komt uit het centrale
# versiebestand (de "huidige versie" van de NLCS Tekenstandaard), zodat die niet
# telkens gevraagd hoeft te worden. Dash-stijl zoals de bestaande bestanden ("5-2").
VERSIES_FILE = (r"C:/Users/100289/OneDrive - CROW/Documents/GitHub/NLCSdev/"
                r"beheer/versies/huidige-versies.txt")
STANDAARD = "tekenstandaard"   # PAT/LIN/symbolen horen bij de Tekenstandaard
PAT_VERSION_FALLBACK = "5-2"


def read_version(standaard: str = STANDAARD, path: str | None = None) -> str:
    """Huidige versie van een NLCS-standaard uit het centrale versiebestand.
    Zoekt eerst de centrale repo-bron (zodat een versiewijziging zonder herbouw
    doorwerkt), dan een meegebundelde kopie; valt terug op PAT_VERSION_FALLBACK."""
    for cand in (path, VERSIES_FILE, _find("huidige-versies.txt")):
        if cand and os.path.isfile(cand):
            with open(cand, encoding="utf-8-sig") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, val = line.split("=", 1)
                    if key.strip().lower() == standaard.lower() and val.strip():
                        return val.strip()
    return PAT_VERSION_FALLBACK

# Standaard-endpoint: de dynamische concept-publicatie (laatste acceptance-versie).
# Overschrijfbaar via pat-endpoint.txt (naast de tool / meegebundeld).
DEFAULT_ENDPOINT = ("https://hub.laces.tech/digitalbuildingdata/nlcs/acceptance/"
                    "nlcs-acceptatie/sparql")

ARCERING_QUERY = "retrieveArceringInfo.rq"
ALLINONE_SUBDIR = "all-in-one"
ALLINONE_NAME = "NLCS-allPatInOne.pat"

# Standaard-uitvoermap: de gepubliceerde arceringen-map in NLCSacc.
DEFAULT_OUTDIR = r"C:/Users/100289/OneDrive - CROW/Documents/GitHub/NLCSacc/arceringen"


def _head(version: str) -> str:
    """De 3-regelige .pat-header (regels 1-3)."""
    return (";;\n"
            f";;pat definitie/bestand gegenereerd uit de NLCS database versie {version}\n"
            ";;")


def _base_dir() -> str:
    if getattr(sys, "frozen", False):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


def _find(name: str) -> str:
    """Zoek een meegeleverd bestand. In de .exe meegebundeld (_MEIPASS); in dev
    naast dit script en op de bekende repo-locaties (query onder generateLIN-PATfiles,
    versiebestand onder beheer/versies)."""
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(_base_dir(), name),
        os.path.join(here, name),
        os.path.join(here, "..", "generateLIN-PATfiles", "resources", name),
        os.path.join(here, "..", "versies", name),
    ]
    for cand in candidates:
        if os.path.isfile(cand):
            return os.path.abspath(cand)
    return candidates[0]


def _load_token_modules():
    """Importeer nlcs_sparql + nlcs_cred (meegebundeld of uit ../nlcs_token)."""
    try:
        import nlcs_sparql
        import nlcs_cred
        return nlcs_sparql, nlcs_cred
    except ImportError:
        pass
    here = os.path.dirname(os.path.abspath(__file__))
    for d in (_base_dir(),                                   # exe: _MEIPASS-root
              os.path.join(_base_dir(), "nlcs_token"),
              os.path.join(here, "..", "nlcs_token")):       # dev
        d = os.path.abspath(d)
        if os.path.isfile(os.path.join(d, "nlcs_sparql.py")):
            sys.path.insert(0, d)
    import nlcs_sparql
    import nlcs_cred
    return nlcs_sparql, nlcs_cred


# -- endpoint + login --------------------------------------------------------
def read_endpoint(path: str | None = None) -> str:
    """Endpoint uit pat-endpoint.txt (eerste niet-lege, niet-#-regel), of default."""
    p = path or _find("pat-endpoint.txt")
    if os.path.isfile(p):
        with open(p, encoding="utf-8-sig") as f:
            for line in f:
                u = line.strip()
                if u and not u.startswith("#"):
                    return u
    return DEFAULT_ENDPOINT


def vault_token(endpoint: str):
    """(key, secret, env) uit de Windows-kluis o.b.v. de omgeving in het endpoint.
    (None, None, env) als er geen token is; nooit een prompt, nooit een exception."""
    try:
        _, cred = _load_token_modules()
        env = cred.detect_env(endpoint)
        if not env:
            return None, None, None
        key, secret = cred.load_token(env)
        return (key, secret, env) if key and secret else (None, None, env)
    except Exception:
        return None, None, None


# -- generatie ---------------------------------------------------------------
def _clean_csv(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\n\n", "\n")


def fetch_arceringen(endpoint: str, key: str, secret: str):
    """Rijen uit retrieveArceringInfo.rq (tgtArceringName/VRKL_KORT/VRKL_LANG)."""
    sparql, _ = _load_token_modules()
    ep = sparql.normalize_endpoint(endpoint)
    with open(_find(ARCERING_QUERY), encoding="utf-8") as f:
        query = f.read()
    txt = sparql.run_sparql(ep, query, key, secret)
    return list(csv.DictReader(io.StringIO(_clean_csv(txt))))


def _block(name: str, kort: str, lang: str) -> str:
    """Het .pat-blok (regel 4+): *naam,kort gevolgd door de patroonregels.
    Identiek aan de bestaande tool: spaties in het blok worden newlines."""
    return f"\n*{name},{kort}\n{lang}\n".replace(" ", "\n")


def _body_lines(text: str):
    """De inhoud VANAF regel 4 (header = 3 regels), newline-genormaliseerd en
    zonder lege staartregels -> de vergelijkingssleutel."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    body = lines[3:]
    while body and body[-1] == "":
        body.pop()
    return body


def _write_crlf(dest: str, content: str) -> None:
    """Schrijf met CRLF (zoals de bestaande .pat-bestanden)."""
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    with open(dest, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(content)


def generate(endpoint: str, out_dir: str, key: str, secret: str, log=print) -> dict:
    """Incrementele generatie. Retourneert tellingen + lijsten (new/changed/
    unchanged/orphan)."""
    rows = fetch_arceringen(endpoint, key, secret)
    os.makedirs(out_dir, exist_ok=True)
    version = read_version()
    head_new = _head(version)

    new, changed, unchanged = [], [], []
    seen = set()
    allpat = head_new  # all-in-one krijgt (indien herschreven) ook versie 5-2

    for r in rows:
        name = (r.get("tgtArceringName") or "").strip()
        kort = (r.get("tgtArceringVRKL_KORT") or "").strip()
        lang = (r.get("tgtArceringVRKL_LANG") or "").strip()
        if not name:
            continue
        block = _block(name, kort, lang)
        allpat += block
        safe = name.replace("/", "_").replace("\\", "_")
        seen.add(safe)
        dest = os.path.join(out_dir, f"{safe}.pat")
        new_content = head_new + block
        new_body = _body_lines(new_content)

        if not os.path.isfile(dest):
            _write_crlf(dest, new_content)
            new.append(safe)
            continue
        with open(dest, encoding="utf-8", errors="replace") as f:
            old = f.read()
        if _body_lines(old) == new_body:
            unchanged.append(safe)          # ongewijzigd -> niet aanraken
        else:
            _write_crlf(dest, new_content)  # inhoud gewijzigd -> versie 5-2
            changed.append(safe)

    # All-in-one: zelfde incrementele regel (alleen schrijven als de inhoud wijzigt).
    all_dir = os.path.join(out_dir, ALLINONE_SUBDIR)
    all_dest = os.path.join(all_dir, ALLINONE_NAME)
    all_status = "ongewijzigd"
    if not os.path.isfile(all_dest):
        _write_crlf(all_dest, allpat)
        all_status = "nieuw"
    else:
        with open(all_dest, encoding="utf-8", errors="replace") as f:
            old_all = f.read()
        if _body_lines(old_all) != _body_lines(allpat):
            _write_crlf(all_dest, allpat)
            all_status = "bijgewerkt"

    # Verweesd: .pat's die lokaal bestaan maar niet meer in de bron zitten.
    existing = {os.path.splitext(f)[0] for f in os.listdir(out_dir)
                if f.lower().endswith(".pat")}
    orphan = sorted(existing - seen)

    return {
        "total": len(rows),
        "version": version,
        "new": sorted(new),
        "changed": sorted(changed),
        "unchanged": sorted(unchanged),
        "orphan": orphan,
        "allinone": all_status,
        "out_dir": out_dir,
    }
