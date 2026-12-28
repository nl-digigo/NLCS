"""
ot_compare.py - Twee versies van een objectentabel (CSV) inlezen en vergelijken.

De CSV's zijn komma-gescheiden, met alle velden tussen dubbele quotes en een
kop-rij. Rijen worden gematcht op de kolom `id_nummer`. Alle gemeenschappelijke
kolommen worden LETTERLIJK vergeleken (alleen omringende spaties worden
genegeerd); er zijn geen semantische uitzonderingen.

Resultaat per (nieuwe) rij:
  - 'new'     : id_nummer komt niet voor in de oude versie
  - 'changed' : zelfde id, minstens één andere celwaarde
  - 'same'    : zelfde id, geen verschillen

Daarnaast de 'deleted' rijen: id_nummer wel in de oude, niet in de nieuwe versie.

Los te testen:
    python ot_compare.py nieuw.csv oud.csv
"""

import csv
import glob
import hashlib
import os
import re
import shutil
import subprocess
import tempfile

KEY = "objectURI"          # kolom waarop rijen gematcht worden (stabiele unieke URI;
                           # id_nummer is in oudere versies leeg)
SORT_COLUMN = 0            # eerste kolom (omschrijving) -> alfabetische sortering


def hoofdgroep_code(path: str) -> str:
    """De hoofdgroep-/bibliotheekcode uit een bestandsnaam. Ondersteunt beide
    naamconventies:
      - oud: 'objecten-5-2-AL.csv'  -> 'AL'  (code achteraan)
      - nieuw: 'objecten-AL-5-2.csv' -> 'AL' (code vóór het versienummer)
      - gecombineerd: 'symbolen-5-2.csv' -> '' (geen hoofdgroep in de naam)

    Regel: het eerste segment is het onderwerp (objecten/symbolen/…), het
    versienummer bestaat uit numerieke segmenten (5-2, 5-0). De hoofdgroep-code is
    het laatste PUUR ALFABETISCHE segment ná het onderwerp (NLCS-codes als AL, BC,
    VH, ACO, SGW zijn altijd letters). Teruggegeven in hoofdletters, '' als er geen
    aparte code in de naam staat."""
    stem = os.path.splitext(os.path.basename(path))[0]
    parts = stem.split("-")
    alpha = [p for p in parts[1:] if p and p.isalpha()]
    return alpha[-1].strip().upper() if alpha else ""


# Symbolen met het achtervoegsel '_dyn' (dynamische symbolen) worden overal in de
# kwaliteitscontroles overgeslagen. '_dyn' moet een losse afsluiting zijn (eind, of
# gevolgd door een optie-suffix als '-SO'); 'DATA_..._DYNAMISCH' matcht dus NIET.
_RE_DYN_SUFFIX = re.compile(r"_dyn(-[A-Za-z0-9]+)?$", re.IGNORECASE)


def is_dyn_name(name) -> bool:
    """True als de (symbool)naam het achtervoegsel '_dyn' heeft (eventueel gevolgd
    door een optie-suffix). Zulke dynamische symbolen vallen buiten de controles."""
    return bool(_RE_DYN_SUFFIX.search(name or ""))


# Map met dynamische symbolen: .dwg's die hierin staan hoeven NIET in de
# symbolentabellen te staan (worden niet als wees-.dwg gemeld).
DYN_SYMBOL_FOLDER = "dynamische-symbolen"


def in_dyn_folder(relpath) -> bool:
    """True als het (relatieve) pad in de map 'dynamische-symbolen' staat."""
    parts = str(relpath or "").replace("\\", "/").lower().split("/")
    return DYN_SYMBOL_FOLDER in parts


# Overige tabellen die als los OVERZICHT (zonder changelog) worden gegenereerd:
# (csv-stam in de export, pagina-/bestandstitel). Lijntypes/arceringen/symbolen
# NIET — die zitten in de per-hoofdgroep changelogs.
OVERZICHT_TABELLEN = [
    ("abibliotheken", "Arceringsbibliotheken"),
    ("sbibliotheken", "Symbolenbibliotheken"),
    ("bewerkingen", "Bewerkingen"),
    ("disciplines", "Disciplines"),
    ("hoofdgroepen", "Hoofdgroepen"),
    ("lijnkleuren", "Lijnkleuren"),
    ("lijnweights", "Lijnweights"),
    ("statussen", "Statussen"),
]


def find_overzicht_csv(folder: str, stem: str, vdash: str = "") -> str:
    """Zoek het CSV-bestand voor een onderwerp in `folder`. Voorkeur voor
    '<stem>-<vdash>.csv', anders '<stem>.csv' of een '<stem>-*.csv'. '' als niets
    gevonden. Matcht op segment-grens zodat 'lijnkleuren' niet 'lijnweights' pakt."""
    if not folder or not os.path.isdir(folder):
        return ""
    if vdash:
        exact = os.path.join(folder, f"{stem}-{vdash}.csv")
        if os.path.isfile(exact):
            return exact
    plain = os.path.join(folder, f"{stem}.csv")
    if os.path.isfile(plain):
        return plain
    cands = sorted(glob.glob(os.path.join(folder, f"{stem}-*.csv")))
    return cands[0] if cands else ""


def pair_folders(new_dir: str, old_dir: str) -> tuple[list[tuple[str, str, str]],
                                                        list[str], list[str]]:
    """Koppel CSV's uit twee mappen op hun laatste code (hoofdgroep).

    Geeft terug:
      pairs        : lijst (code, nieuw_pad, oud_pad) voor codes in beide mappen
      only_new     : codes die alleen in de nieuwe map zitten
      only_old     : codes die alleen in de oude map zitten
    """
    def index(folder: str) -> dict[str, str]:
        out: dict[str, str] = {}
        for path in sorted(glob.glob(os.path.join(folder, "*.csv"))):
            out.setdefault(hoofdgroep_code(path), path)
        return out

    new_idx = index(new_dir)
    old_idx = index(old_dir)
    pairs = [(code, new_idx[code], old_idx[code])
             for code in sorted(new_idx) if code in old_idx]
    only_new = sorted(c for c in new_idx if c not in old_idx)
    only_old = sorted(c for c in old_idx if c not in new_idx)
    return pairs, only_new, only_old


def pair_folder_to_file(new_dir: str, old_file: str) -> tuple[
        list[tuple[str, str, str]], list[str], list[str]]:
    """Koppel elke nieuwe CSV (per hoofdgroep) aan één groot oud CSV-bestand.

    Gebruikt voor symbolen: de oude versie zit in één grote CSV, de nieuwe per
    hoofdgroep. Geeft (pairs, [], []) waarbij pairs = (code, nieuw_pad, oud_bestand).
    """
    pairs = [(hoofdgroep_code(path), path, old_file)
             for path in sorted(glob.glob(os.path.join(new_dir, "*.csv")))]
    return pairs, [], []


def dwg_index(folder: str, ext: str = ".dwg") -> dict:
    """Verzamel recursief alle bestanden met de gegeven extensie onder `folder`.

    Geeft een dict terug: {bestandsnaam-zonder-extensie-in-kleine-letters:
    relatief pad t.o.v. `folder`} (eerste voorkomen wint). Zo kun je per symbool
    controleren of `<symbool>.dwg` aanwezig is (via `stem in index`) én weten waar
    een wees-bestand staat. Bestaat de map niet, dan een lege dict."""
    index: dict = {}
    if not folder or not os.path.isdir(folder):
        return index
    ext = ext.lower()
    for root, _dirs, files in os.walk(folder):
        for name in files:
            stem, e = os.path.splitext(name)
            if e.lower() == ext:
                key = stem.strip().lower()
                if key and key not in index:
                    index[key] = os.path.relpath(os.path.join(root, name), folder)
    return index


def collect_column_values(folder: str, column: str) -> set:
    """Verzamel de (niet-lege, kleine-letter) waarden van kolom `column` uit alle
    CSV's in `folder`. Voor symbolen levert dit alle symboolnamen die in de tabel
    voorkomen; wat daar niet in staat is een 'wees'-bestand."""
    values: set = set()
    if not folder or not os.path.isdir(folder):
        return values
    for path in sorted(glob.glob(os.path.join(folder, "*.csv"))):
        headers, rows = read_table(path)
        if column not in headers:
            continue
        ci = headers.index(column)
        for r in rows:
            if ci < len(r):
                v = r[ci].strip().lower()
                if v:
                    values.add(v)
    return values


def file_sha256(path: str) -> str:
    """SHA-256 (hex) van een bestand, in blokken gelezen. "" bij leesfouten."""
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def dwg_hash_status(names, new_abs: dict, old_abs: dict) -> dict:
    """Bepaal per symboolnaam of het .dwg-bestand inhoudelijk gewijzigd is.

    Parameters:
      names   : iterable van symboolnamen (originele schrijfwijze uit de tabel)
      new_abs : dict {stem.lower(): absoluut pad} van de nieuwe versie
      old_abs : dict {stem.lower(): absoluut pad} van de oude versie

    Geeft een dict {stem.lower(): status}, met status:
      'identiek'      : bestand in beide versies, zelfde hash
      'gewijzigd'     : bestand in beide versies, andere hash
      'alleen nieuw'  : bestand alleen in de nieuwe versie
      'alleen oud'    : bestand alleen in de oude versie
      ''              : in geen van beide versies gevonden
    Hashes worden gecachet zodat elk bestand hooguit één keer wordt gelezen."""
    cache: dict = {}

    def h(path: str) -> str:
        if path not in cache:
            cache[path] = file_sha256(path)
        return cache[path]

    out: dict = {}
    for naam in names:
        key = (naam or "").strip().lower()
        if not key or key in out:
            continue
        np = new_abs.get(key)
        op = old_abs.get(key)
        if np and op:
            hn, ho = h(np), h(op)
            out[key] = "identiek" if (hn and hn == ho) else "gewijzigd"
        elif np:
            out[key] = "alleen nieuw"
        elif op:
            out[key] = "alleen oud"
        else:
            out[key] = ""
    return out


def find_csv_by_code(folder: str, code: str) -> str:
    """Zoek in `folder` de CSV waarvan de hoofdgroep-code gelijk is aan `code`
    (bijv. code 'AM' -> 'objecten-5-2-AM.csv'). "" als er niets past."""
    if not folder or not os.path.isdir(folder) or not code:
        return ""
    code = code.strip().upper()
    for path in sorted(glob.glob(os.path.join(folder, "*.csv"))):
        if hoofdgroep_code(path) == code:
            return path
    return ""


# ---------------------------------------------------------------------------
# Publicatie-overzicht ("kaart"): gepubliceerde HTML's per hoofdgroep vinden
# ---------------------------------------------------------------------------
def version_variants(version: str) -> set:
    """Alle schrijfwijzen van een versie die in bestandsnamen voorkomen.

    De versie staat soms met punt ('objecten-concept-5.2-AL.html') en soms met
    koppelteken ('changelog-lijntypes-5-2-AM.html'). Geef daarom beide vormen
    terug: '5.2' -> {'5.2', '5-2'}. Lege invoer -> lege set."""
    v = (version or "").strip()
    if not v:
        return set()
    return {v, v.replace(".", "-"), v.replace("-", ".")}


def docs_root_of(folder: str) -> str:
    """De 'docs'-map boven `folder`, waarvan de online-URL de basis is.

    De site wordt vanaf de docs-map gepubliceerd, dus het online sub-pad van een
    bestand is zijn pad t.o.v. deze map. Zoekt omhoog naar een map met de naam
    'docs'; valt terug op de oudermap van `folder` als die niet bestaat."""
    cur = os.path.abspath(folder)
    while True:
        if os.path.basename(cur).lower() == "docs":
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return os.path.dirname(os.path.abspath(folder))


def index_kind(filename: str) -> str:
    """'changelog' voor changelog-/vergelijkingspagina's, anders 'tabel'."""
    low = filename.lower()
    if low.startswith("changelog") or "vergelijking" in low:
        return "changelog"
    return "tabel"


def nice_index_label(filename: str, group_code: str = "") -> str:
    """Leesbaar knop-label uit een bestandsnaam.

    'changelog-lijntypes-5-2-AM.html' -> 'Changelog lijntypes' (in de AM-kaart).
    Weggelaten: het 'NLCS_'-voorvoegsel, versienummers (5, 2, 5.2), het woordje
    'vs', de groepscode zelf en de bibliotheek-varianten daarvan (de kaart toont
    de hoofdgroep al): de code 'AL' én 'SAL'/'ACO' e.d. (de code met één
    bibliotheek-letter ervoor) worden allemaal weggelaten."""
    stem = os.path.splitext(filename)[0]
    if stem.lower().startswith("nlcs_"):
        stem = stem[5:]
    code = (group_code or "").strip().upper()

    def _is_code(tok: str) -> bool:
        # De hoofdgroepcode zelf (AL) of een bibliotheek-variant: de code met één
        # letter ervoor (SAL, ACO, SBC). Alleen op hoofdletter-tokens.
        tu = tok.upper()
        return bool(code) and (tu == code
                               or (len(tu) == len(code) + 1 and tu.endswith(code)))

    out = []
    for t in re.split(r"[-_ ]+", stem):
        if not t:
            continue
        if re.fullmatch(r"\d+(\.\d+)?", t):   # 5, 2, 5.2, 5.0 -> weg
            continue
        if t.lower() == "vs":
            continue
        if _is_code(t):                        # groepscode + bib-variant -> weg
            continue
        out.append(t)
    label = " ".join(out).strip()
    if label:
        label = label[0].upper() + label[1:]
    return label or os.path.splitext(filename)[0]


def _canon_group_code(code: str, all_codes: set) -> str:
    """Vouw een arcering-/symbool-bibliotheekmap (A/S + hoofdgroep) samen in de
    gewone hoofdgroep, zodat het overzicht ze niet als aparte groep toont:
    'AGW' -> 'GW', 'AIE' -> 'IE', 'AKG' -> 'KG', 'AGR' -> 'GR', 'ACO' -> 'CO',
    'AMO' -> 'MO', 'AMW' -> 'MW' (idem 'S<HG>' voor symbolen).

    REGEL (gebruiker): een DRIEletterige code die met A/S begint is ALTIJD de
    arcering-/symboolbibliotheek van de hoofdgroep gevormd door de laatste twee
    letters. Hoofdgroepen zijn zelf tweeletterig, dus de tweeletterige codes die
    met A/S beginnen (AL, AM, SB, SC, ...) zijn ECHTE hoofdgroepen en blijven
    ongemoeid (len==2 -> geen samenvouw). Voor eventuele langere A/S-mappen geldt
    de terughoudende regel: alleen vouwen als de hoofdgroep echt voorkomt."""
    c = (code or "").strip().upper()
    if len(c) == 3 and c[0] in ("A", "S"):
        return c[1:]
    if len(c) > 3 and c[0] in ("A", "S") and c[1:] in all_codes:
        return c[1:]
    return c


def hoofdgroep_from_coded_name(name, all_codes=None) -> str:
    """Hoofdgroep-code uit een gecodeerde symbool-/lijntype-/arceringnaam.

    De naam is `[<fase>-]<hoofdgroep>-<rest>[-<optie>]`, bijv.
    'V-SB-OMGRENZINGSPROFIEL_DYNAMISCH-SO' -> 'SB', 'IW-DRIP-SO' -> 'IW',
    'SIE-MEUBILAIR_X-SO' -> 'IE', 'AGW-GROND-SO' -> 'GW'. Een leidend
    één-letter fase-voorvoegsel (V/B/N/T) wordt overgeslagen; daarna geeft
    `_canon_group_code` de echte hoofdgroep (A/S-bibliotheek -> hoofdgroep,
    tweeletterige echte hoofdgroepen zoals SB blijven ongemoeid)."""
    segs = [s for s in str(name or "").split("-") if s.strip()]
    if not segs:
        return ""
    if len(segs) > 1 and len(segs[0]) == 1 and segs[0].isalpha():
        segs = segs[1:]
    code = (segs[0] if segs else "").strip().upper()
    return _canon_group_code(code, all_codes or set())


# Topmappen in docs/changelog die mapping-pagina's bevatten (geen hoofdgroepen):
# die worden in het overzicht als één 'Mappingen'-blok bij elkaar gehouden. Ook
# lege mappen verschijnen (als placeholder). Volgorde = weergavevolgorde.
MAPPING_FOLDERS = ("BGT", "GWSW", "RI-objectgericht", "NDW", "VH-objectgericht")
_MAPPING_DISP = {f.upper(): f for f in MAPPING_FOLDERS}
_MAPPING_UP = set(_MAPPING_DISP)


def scan_publication(root: str, version: str, exclude_names=None) -> dict:
    """Doorzoek `root` (bijv. docs/changelog) recursief naar HTML-bestanden
    waarvan de bestandsnaam een versie-variant bevat (zowel '5.2' als '5-2').

    Groepeer op de eerste submap onder `root` (de hoofdgroep-code, bijv. 'AM');
    bestanden direct in `root` komen in de algemene groep ('voor alle
    hoofdgroepen'). Bijzonderheden:
      * release notes (`releasenotes...`) worden ook zonder versienummer in de
        naam opgenomen. Een per-hoofdgroep release note in een hoofdgroep-submap
        (bv. 'AL/releasenotes-5-2-AL.html') komt bij DIE hoofdgroep; alleen een
        overkoepelende release note buiten een hoofdgroep-submap (direct in
        `root` of in een niet-hoofdgroep-map zoals 'releasenotes/') komt in de
        algemene groep. Hun knop-label is steeds 'Release notes'.
      * HTML's in de submap 'expertcommissie' komen (ook zonder versienummer in
        de naam) in een aparte lijst `expertcommissie` -> eigen blok onderaan het
        overzicht ('Voor de expertcommissie').
      * publicatie-overzichten (het bestand dat deze functie voedt) worden NOOIT
        opgenomen: bestanden die met 'publicatieoverzicht' beginnen of waarvan de
        naam in `exclude_names` staat, worden overgeslagen.

    Geeft:
      {"groups": [(code, [entry, ...]), ...],   # gesorteerd op code
       "general": [entry, ...],
       "expertcommissie": [entry, ...],
       "docs_root": <pad>, "count": <int>}
    entry = {"filename", "subpath", "kind", "label"} waarbij subpath het pad is
    t.o.v. de docs-map (posix, voor de online-URL). Per groep staan de tabellen
    vooraan, dan de changelogs, elk alfabetisch op label."""
    variants = version_variants(version)
    docs_root = docs_root_of(root)
    exclude = {n.strip().lower() for n in (exclude_names or ()) if n and n.strip()}
    grouped: list = []      # [(raw_code, entry), ...] — code na de walk canoniek maken
    general: list = []
    expertcommissie: list = []   # HTML's uit de submap 'expertcommissie'
    mappingen: dict = {}         # mapping-topmap -> [entry, ...] (BGT/GWSW/RI-object/NDW)
    count = 0
    if variants and os.path.isdir(root):
        for dirpath, _dirs, files in os.walk(root):
            for name in sorted(files):
                low = name.lower()
                if not low.endswith((".html", ".htm")):
                    continue
                # Het overzicht zelf (deze pagina) nooit opnemen.
                if low in exclude or low.startswith("publicatieoverzicht") \
                        or low.startswith("publicatie-overzicht"):
                    continue
                full = os.path.join(dirpath, name)
                rel_parts = os.path.relpath(full, root).replace("\\", "/").split("/")
                first = rel_parts[0].strip()
                # De submap 'expertcommissie' krijgt een eigen blok onderaan het
                # overzicht; die bestanden worden altijd opgenomen (ook zonder
                # versienummer in de naam), net als de release notes.
                is_expert = len(rel_parts) > 1 and first.lower() == "expertcommissie"
                is_mapping = len(rel_parts) > 1 and first.upper() in _MAPPING_UP
                is_releasenotes = low.startswith("releasenotes")
                if not is_expert and not is_mapping and not is_releasenotes \
                        and not any(v in name for v in variants):
                    continue
                entry = {
                    "filename": name,
                    "subpath": os.path.relpath(full, docs_root).replace("\\", "/"),
                    "kind": index_kind(name),
                }
                # Zit het bestand in een hoofdgroep-submap? De eerste submap moet
                # dan een hoofdgroep-code zijn (2 letters, of een 3-letterige
                # A/S-bibliotheekmap). Zo ja: ALTIJD bij die hoofdgroep indelen,
                # ook een per-hoofdgroep release note (releasenotes-5-2-AL.html in
                # map AL/). De algemene map 'releasenotes/' is géén hoofdgroep.
                first_up = first.upper()
                in_hoofdgroep = len(rel_parts) > 1 and bool(
                    re.fullmatch(r"[A-Z]{2,3}", first_up))
                if is_expert:
                    entry["label"] = nice_index_label(name, "")
                    expertcommissie.append(entry)
                elif is_mapping:
                    # Label = de mappingnaam zonder 'changelog-'/'NLCS-<versie>-'
                    # ('NLCS-5-2-NDW' -> 'NDW', 'changelog-NLCS-5-2-NDW' -> 'NDW');
                    # changelog-bestanden houden hun 'kind' en komen in dezelfde map.
                    stem = os.path.splitext(name)[0]
                    lbl = re.sub(r"(?i)^(changelog-)?nlcs[-_ ]*\d+[.\-]\d+[-_ ]*",
                                 "", stem)
                    lbl = re.sub(r"(?i)^(changelog-)?", "", lbl)
                    entry["label"] = lbl or stem
                    mappingen.setdefault(_MAPPING_DISP[first.upper()], []).append(entry)
                elif in_hoofdgroep:
                    grouped.append((first_up, entry))
                elif is_releasenotes or len(rel_parts) == 1:
                    # Overkoepelende release note of los bestand in root -> algemeen.
                    entry["label"] = ("Release notes" if is_releasenotes
                                      else nice_index_label(name, ""))
                    general.append(entry)
                else:
                    grouped.append((first_up, entry))
                count += 1

    # Arcering-/symbool-bibliotheekmappen (AGW, AIE, ...) samenvouwen in de gewone
    # hoofdgroep, behalve ACO. Het label krijgt dan de CANONIEKE code mee, zodat de
    # groepscode ('GW') netjes uit de knoptekst wordt weggelaten.
    all_codes = {rc for rc, _ in grouped}
    groups: dict = {}
    for rc, entry in grouped:
        code = _canon_group_code(rc, all_codes)
        if entry["filename"].lower().startswith("releasenotes"):
            entry["label"] = "Release notes"
        else:
            entry["label"] = nice_index_label(entry["filename"], code)
        groups.setdefault(code, []).append(entry)

    def _sortkey(e: dict) -> tuple:
        return (0 if e["kind"] == "tabel" else 1, e["label"].casefold())

    def _dedupe(code: str, entries: list) -> list:
        # Zelfde bestandsnaam kan na het samenvouwen uit twee mappen komen (bijv.
        # docs/changelog/GW/ én docs/changelog/AGW/). Houd er één; geef voorrang aan
        # het exemplaar dat al direct in de canonieke hoofdgroep-map staat.
        best: dict = {}
        for e in entries:
            key = e["filename"].lower()
            parts = e["subpath"].split("/")
            parent = parts[-2].upper() if len(parts) >= 2 else ""
            prefer = parent == code
            cur = best.get(key)
            if cur is None or (prefer and not cur[0]):
                best[key] = (prefer, e)
        return [v[1] for v in best.values()]

    for code in list(groups):
        groups[code] = sorted(_dedupe(code, groups[code]), key=_sortkey)
    general.sort(key=_sortkey)
    expertcommissie.sort(key=_sortkey)
    # Mappingen als geordende lijst (vaste weergavevolgorde). Bestaande, maar lege
    # mapping-mappen verschijnen als placeholder (zodat de structuur zichtbaar is).
    for folder in MAPPING_FOLDERS:
        if folder not in mappingen and os.path.isdir(os.path.join(root, folder)):
            mappingen[folder] = []
    mappingen_list = [(folder, sorted(mappingen[folder], key=_sortkey))
                      for folder in MAPPING_FOLDERS if folder in mappingen]
    n_mapping = sum(len(v) for _f, v in mappingen_list)
    count = (sum(len(v) for v in groups.values()) + len(general)
             + len(expertcommissie) + n_mapping)
    return {
        "groups": sorted(groups.items()),
        "general": general,
        "expertcommissie": expertcommissie,
        "mappingen": mappingen_list,
        "docs_root": docs_root,
        "count": count,
    }


def findings_by_hoofdgroep(report_html: str) -> dict:
    """Tel per hoofdgroep-code het aantal foutregels in een gegenereerd
    kwaliteitsrapport (ot_html.build_all_checks_html).

    Elke foutregel met een hoofdgroep rendert daar als
    ``<td class="hg">CODE</td>`` (via ot_html._hg_table); die tellen we per
    code. Foutregels zonder hoofdgroep (lege cel, bijv. ID-mismatches en
    zoekterm-treffers) tellen niet mee — die zijn niet aan één hoofdgroep toe
    te wijzen. Lege/ontbrekende invoer -> lege dict."""
    counts: dict = {}
    for m in re.finditer(r'<td class="hg">([^<]*)</td>', report_html or ""):
        code = m.group(1).strip().upper()
        if code:
            counts[code] = counts.get(code, 0) + 1
    return counts


def quality_checkmarks(report_html, obj_dir: str, codes) -> dict:
    """Combineer het kwaliteitsrapport met de beschikbare objectentabellen tot
    een 'vinkje' per hoofdgroep, voor het publicatie-overzicht.

    Voor elke hoofdgroep-code uit `codes` waarvan een objecten-CSV in
    `obj_dir` staat (find_csv_by_code): ``{code: {"errors": <aantal
    foutregels in het rapport>}}``. 0 fouten -> groen vinkje in het overzicht,
    >0 -> rood kruis met aantal. Codes zonder objecten-CSV komen NIET in de
    dict (geen vinkje). `report_html` leeg/None -> errors telt als 0 voor elke
    beschikbare objectentabel.

    Uitzondering CO: CO is een verzameling hoofdgroepen en heeft zelf geen
    objecten-CSV. De CO-arceringen worden gedekt door zoektermen in de
    hoofdgroepen BC, FC, GC, HC, MC en SC; eventuele foutregels die aan CO/ACO
    hangen zijn daardoor false positives. Staat CO in `codes`, dan krijgt CO
    altijd een groen vinkje (errors=0)."""
    counts = findings_by_hoofdgroep(report_html)
    marks: dict = {}
    for code in (codes or []):
        c = (code or "").strip().upper()
        if not c:
            continue
        if c == "CO":
            # CO-arceringen zijn gedekt via zoektermen in BC/FC/GC/HC/MC/SC;
            # forceer groen, ook zonder eigen objecten-CSV.
            marks[c] = {"errors": 0}
        elif find_csv_by_code(obj_dir, c):
            marks[c] = {"errors": counts.get(c, 0)}
    return marks


def sbib_to_code(sbib: str) -> str:
    """Hoofdgroep-code bij een `sbibliotheek`-waarde: de leidende 'S' eraf.

    De symbolen-bibliotheek is 'S' + de objecten-hoofdgroepcode (SAM->AM,
    SAL->AL, SBV->BV, SBC->BC, SFC->FC, SGC->GC). Zo vind je bij elk symbool de
    juiste objectentabel. Nodig voor CO: dat symbolenbestand bevat meerdere
    bibliotheken (SBC/SFC/SGC), dus meerdere hoofdgroepen. Lege invoer -> ""."""
    s = (sbib or "").strip().upper()
    if len(s) > 1 and s.startswith("S"):
        return s[1:]
    return s


def split_result_by_bib(result: dict, scope_col: str = "sbibliotheek",
                         strip_s: bool = True) -> list:
    """Splits een compare()-resultaat op in deelresultaten per hoofdgroep.

    De hoofdgroep-code wordt afgeleid uit de `scope_col`-kolom. Bij symbolen is
    dat de `sbibliotheek` (SBC), waar `strip_s=True` de leidende 'S' afhaalt
    (SBC->BC). Bij lijntypes is `scope_col` de kolom `hoofdgroep` die de code al
    letterlijk bevat (BV, BC, ...); geef daar `strip_s=False` zodat een code als
    'SB' niet foutief tot 'B' wordt gestript. Nodig voor CO: dat verzamelbestand
    bevat meerdere hoofdgroepen en moet uiteenvallen in aparte bestanden.

    Geeft een lijst (code, deelresultaat), gesorteerd op code. Ontbreekt de
    kolom of is er maar één code, dan één paar (die code, het originele
    resultaat) zodat gewone bestanden onveranderd blijven. Elk deelresultaat
    heeft dezelfde headers; rows/deleted zijn gefilterd en stats herberekend."""
    headers = result["headers"]
    if not scope_col or scope_col not in headers:
        return [("", result)]
    bi = headers.index(scope_col)

    def code_of(value: str) -> str:
        return sbib_to_code(value) if strip_s else (value or "").strip().upper()

    def rcode(row: dict) -> str:
        return code_of(row["cells"][bi]["value"])

    def dcode(drow: list) -> str:
        return code_of(drow[bi] if bi < len(drow) else "")

    codes = sorted({rcode(r) for r in result["rows"] if rcode(r)}
                   | {dcode(d) for d in result["deleted"] if dcode(d)})
    if len(codes) <= 1:
        return [(codes[0] if codes else "", result)]

    out = []
    for c in codes:
        rows = [r for r in result["rows"] if rcode(r) == c]
        deleted = [d for d in result["deleted"] if dcode(d) == c]
        out.append((c, {
            "headers": headers,
            "rows": rows,
            "deleted": deleted,
            "stats": {
                "new": sum(1 for x in rows if x["status"] == "new"),
                "changed": sum(1 for x in rows if x["status"] == "changed"),
                "deleted": len(deleted),
                "total_new": len(rows),
            },
        }))
    return out


def combined_table_file(folder: str, stem: str, vdash: str = "") -> str:
    """Het GECOMBINEERDE tabelbestand (één bestand voor alle hoofdgroepen) in
    `folder`, of "" als de map per-hoofdgroep-bestanden bevat. Zo kan de
    changelog-tool zowel losse per-HG-bestanden als één gecombineerd bestand aan.
    Een gecombineerd bestand heeft geen hoofdgroep in de naam (hoofdgroep_code
    == ""), bijv. 'symbolen-5-2.csv'; per-HG is 'symbolen-5-2-IE.csv'."""
    if not folder or not os.path.isdir(folder):
        return ""
    if vdash:
        p = os.path.join(folder, f"{stem}-{vdash}.csv")
        if os.path.isfile(p):
            return p
    for p in sorted(glob.glob(os.path.join(folder, f"{stem}-*.csv"))):
        if hoofdgroep_code(p) == "":
            return p
    p = os.path.join(folder, f"{stem}.csv")
    return p if os.path.isfile(p) else ""


def combined_hoofdgroepen(path: str, scope_col: str, strip_s: bool = True) -> list:
    """Canonieke hoofdgroep-codes in een gecombineerd tabelbestand, afgeleid uit
    `scope_col` (zelfde regel als split_result_by_bib: sbib_to_code bij strip_s,
    daarna _canon_group_code zodat ACO->CO, AMW->MW, SIE->IE)."""
    codes = set()
    for v in column_values(path, scope_col):
        raw = sbib_to_code(v) if strip_s else (v or "").strip().upper()
        hg = _canon_group_code(raw, set()) or raw
        if hg:
            codes.add(hg)
    return sorted(codes)


def column_values(path: str, column: str) -> list:
    """Distinct, niet-lege waarden van kolom `column` uit één CSV, in
    oorspronkelijke schrijfwijze en op volgorde van eerste voorkomen."""
    headers, rows = read_table(path)
    if column not in headers:
        return []
    ci = headers.index(column)
    seen: set = set()
    out: list = []
    for r in rows:
        v = r[ci].strip() if ci < len(r) else ""
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    return out


def zoekfilter_map(names, terms) -> dict:
    """Bepaal per symbool-/arceringnaam de zoekfilter-term waarmee het gevonden
    wordt: de langste `terms`-waarde die als SUBSTRING in de naam voorkomt.

    Parameters:
      names : iterable van symbool-/arceringnamen (bijv. 'SAM-ASPUNTNUMMER-SO'
              of 'AGR-SPORTVELD_GRAS_NATUUR-SO')
      terms : iterable van zoekfilter-termen — de `sobject`-kolom (symbolen) of
              `aobject`-kolom (arceringen) uit de objectentabel. Zo'n term is een
              STUK van de naam (bijv. 'SAM-ASPUNTNUMMER', 'AGR-SPORTVELD').

    De term moet als substring in de naam voorkomen (niet per se vooraan), dus
    een variant-voorvoegsel ('V-', 'B-', ...) telt vanzelf niet mee:
    'AGR-SPORTVELD' zit in 'AGR-SPORTVELD_GRAS_NATUUR-SO', en 'SGR-BOOM' in
    'V-SGR-BOOM_17'. Dit spiegelt de zoekterm-controle (check_searchterm_coverage).

    Geeft {naam.lower(): term} (lege string als geen enkele term past).
    Bij meerdere passende termen wint de langste (meest specifieke)."""
    terms_sorted = sorted({t.strip() for t in terms if t and t.strip()},
                          key=len, reverse=True)
    out: dict = {}
    for nm in names:
        s = (nm or "").strip()
        if not s:
            continue
        key = s.lower()
        if key in out:
            continue
        out[key] = ""
        for t in terms_sorted:
            if t in s:
                out[key] = t
                break
    return out


def collect_column_values_list(folder: str, column: str) -> list:
    """Distinct, niet-lege waarden van kolom `column` uit ALLE CSV's in `folder`,
    in oorspronkelijke schrijfwijze en op volgorde van eerste voorkomen (over de
    bestanden heen, alfabetisch op bestandsnaam). Anders dan
    `collect_column_values` (set, kleine letters) blijft de schrijfwijze behouden;
    nodig om bijv. alle arceringnamen te tonen. Lege map -> lege lijst."""
    out: list = []
    seen: set = set()
    if not folder or not os.path.isdir(folder):
        return out
    for path in sorted(glob.glob(os.path.join(folder, "*.csv"))):
        for v in column_values(path, column):
            key = v.lower()
            if key not in seen:
                seen.add(key)
                out.append(v)
    return out


def read_table(path: str) -> tuple[list[str], list[list[str]]]:
    """Lees een CSV in als (headers, rijen). Elke rij is een lijst strings met
    dezelfde lengte als headers (aangevuld/afgekapt waar nodig). UTF-8, BOM-ok."""
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        raw = [row for row in csv.reader(f) if any(c.strip() for c in row)]
    if not raw:
        return [], []
    headers = [h.strip() for h in raw[0]]
    n = len(headers)
    rows = []
    for r in raw[1:]:
        vals = list(r) + [""] * (n - len(r))
        rows.append(vals[:n])
    return headers, rows


def read_mapping(path: str) -> tuple[list[str], list[list[str]]]:
    """Lees een mappingstabel-CSV in als (headers, rijen), met automatische
    scheidingsteken-detectie (`;`, `,` of tab). Mappingbestanden gebruiken vaak
    puntkomma's (bijv. 'Mapping NDW - NLCS 5.2.csv'). Verder als read_table."""
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        first_line = f.readline()
    delim = max((";", ",", "\t"), key=first_line.count)
    if first_line.count(delim) == 0:
        delim = ","
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        raw = [row for row in csv.reader(f, delimiter=delim)
               if any(c.strip() for c in row)]
    if not raw:
        return [], []
    headers = [h.strip() for h in raw[0]]
    n = len(headers)
    rows = []
    for r in raw[1:]:
        vals = list(r) + [""] * (n - len(r))
        rows.append(vals[:n])
    return headers, rows


def mapping_name_from_filename(path: str) -> str:
    """Korte mappingnaam uit een bestandsnaam, voor de uitvoernaam
    'NLCS-<versie>-<NAAM>'. Haalt 'Mapping'/'NLCS' en versienummers eruit:
    'Mapping NDW - NLCS 5.2.csv' -> 'NDW', 'NLCS-BGT-5.0.xls' -> 'BGT'. Al een
    kant-en-klare 'NLCS-5-2-NDW' -> 'NDW'. Lege rest -> de hele stam uppercase."""
    stem = os.path.splitext(os.path.basename(path))[0]
    tokens = [t for t in re.split(r"[^A-Za-z0-9]+", stem) if t]
    skip = {"mapping", "mappingen", "nlcs"}
    parts = [t for t in tokens
             if t.lower() not in skip
             and not re.fullmatch(r"\d+([.,-]\d+)*", t)]
    return "-".join(p.upper() for p in parts) if parts else stem.upper()


def non_uri_column_indices(headers, rows=None) -> list:
    """Indices van de kolommen die GEEN URI's zijn (om URI-kolommen uit de HTML
    weg te laten). Een kolom is een URI-kolom als de naam 'uri' bevat, of als
    (vrijwel) alle gevulde waarden met 'http' beginnen."""
    rows = rows or []
    keep = []
    for i, h in enumerate(headers):
        if "uri" in (h or "").lower():
            continue
        nonempty = [r[i].strip() for r in rows if i < len(r) and r[i].strip()]
        if nonempty and sum(1 for v in nonempty
                            if v.lower().startswith("http")) >= 0.8 * len(nonempty):
            continue
        keep.append(i)
    return keep


def compare_mapping(new_path: str, old_path: str) -> dict:
    """Vergelijk twee versies van een mappingstabel en geef een changelog-
    resultaat (zoals `compare`) terug. Mappingtabellen hebben GEEN stabiele
    sleutelkolom (URI/ID), dus matchen we op de VOLLEDIGE rij: een rij die in
    beide versies identiek voorkomt is ongewijzigd, een rij die alleen in de
    nieuwe versie staat is 'nieuw' (groen), een rij die alleen in de oude versie
    staat is 'vervallen' (rood). Een inhoudelijke wijziging verschijnt dus als
    één vervallen + één nieuwe regel (er is geen cel-niveau 'gewijzigd').

    `new_path`/`old_path` worden met read_mapping gelezen (;/,/tab-detectie). De
    kolomindeling volgt de NIEUWE versie; oude waarden worden per kolomnaam
    uitgelijnd. Lege/ontbrekende oude versie -> alles 'nieuw'.

    Resultaat: {headers, rows:[{status,id,cells:[{value,changed,old}]}],
    deleted:[rij-als-lijst], stats:{new,changed,deleted,total_new}}."""
    new_headers, new_rows = read_mapping(new_path)
    if old_path and os.path.isfile(old_path):
        old_headers, old_rows = read_mapping(old_path)
    else:
        old_headers, old_rows = list(new_headers), []
    oidx = {h: i for i, h in enumerate(old_headers)}

    def _ident_new(r):
        return tuple((r[i] if i < len(r) else "").strip()
                     for i in range(len(new_headers)))

    def _old_in_new_order(r):
        # Oude rij uitgelijnd op de NIEUWE kolomvolgorde (per kolomnaam).
        return [(r[oidx[h]] if h in oidx and oidx[h] < len(r) else "")
                for h in new_headers]

    def _ident_old(r):
        return tuple(v.strip() for v in _old_in_new_order(r))

    old_set = {_ident_old(r) for r in old_rows}
    new_set: set = set()
    rows = []
    n_new = 0
    for r in new_rows:
        idn = _ident_new(r)
        new_set.add(idn)
        status = "same" if idn in old_set else "new"
        if status == "new":
            n_new += 1
        cells = [{"value": (r[i] if i < len(r) else ""), "changed": False,
                  "old": None} for i in range(len(new_headers))]
        rows.append({"status": status, "id": "", "cells": cells})
    rows.sort(key=lambda row: (row["cells"][0]["value"].casefold()
                               if row["cells"] else ""))

    deleted = []
    for r in old_rows:
        if _ident_old(r) not in new_set:
            deleted.append(_old_in_new_order(r))
    deleted.sort(key=lambda d: (d[0].casefold() if d else ""))

    stats = {"new": n_new, "changed": 0, "deleted": len(deleted),
             "total_new": len(rows)}
    return {"headers": new_headers, "rows": rows, "deleted": deleted,
            "stats": stats}


def _collect_id_records(source_path: str, source: str,
                        id_col: str = "id_nummer",
                        uri_col: str = KEY, exclude: dict = None,
                        name_col: str = "", scope_col: str = "",
                        scope_strip: bool = False) -> list[dict]:
    """Lees per rij het ID en de URI uit `source_path`.

    `source_path` mag een MAP zijn (dan worden alle *.csv erin gelezen, bijv. de
    per-hoofdgroep objectentabellen/symbolentabellen) OF één CSV-BESTAND (bijv. de
    ene grote oude symbolen-/arceringen-/lijntypes-CSV).

    `exclude` : optioneel {"match_col": <kolom>, "values": {<waarde>, ...}}. Rijen
                waarvan `match_col` (hoofdletterongevoelig) in `values` zit worden
                helemaal overgeslagen — bijv. de generieke lijntypes CONTINUOUS/
                V-CONTINUOUS-SO die uit een andere publicatie komen en geen eigen
                ID-reeks hebben.

    `name_col` : optionele kolom met een mensleesbare naam (bijv. 'omschrijving',
                 'symbool', 'arcering'); komt als "name" in elk record (leeg als
                 de kolom ontbreekt). Handig omdat de URI slecht leesbaar is.

    `scope_col` : optionele kolom waaruit de hoofdgroep-code wordt afgeleid als
                 die NIET uit de bestandsnaam te halen is (bij één gecombineerd
                 bestand, bijv. symbolen-5-2.csv). Bij symbolen is dat
                 'sbibliotheek' (SGR) en bij arceringen 'abibliotheek' (AGR):
                 `scope_strip=True` haalt de leidende type-letter eraf (SGR->GR,
                 AGR->GR). Bij lijntypes/objecten bevat de kolom 'hoofdgroep' de
                 code al letterlijk -> `scope_strip=False`.

    Geeft een lijst dicts terug:
      {"uri": <URI>, "id": <ID, ruwe string>, "name": <mensleesbare naam>,
       "hoofdgroep": <code of "">, "file": <bestandsnaam>,
       "row": <rijnummer in het bestand, 1-based incl. kop>,
       "source": <source-label>}
    De hoofdgroep komt uit de bestandsnaam (per-hoofdgroep-bestanden) of, als die
    leeg is, uit `scope_col` — zo rollen ook findings uit één gecombineerd bestand
    op naar de juiste hoofdgroep in het controle-overzicht.
    Rijen zonder ID hebben "id": "" (nieuwe objecten die nog een nummer nodig
    hebben). Bestaat de bron niet, dan een lege lijst."""
    out: list[dict] = []
    if not source_path:
        return out
    if os.path.isdir(source_path):
        paths = sorted(glob.glob(os.path.join(source_path, "*.csv")))
    elif os.path.isfile(source_path):
        paths = [source_path]
    else:
        return out
    ex_col = (exclude or {}).get("match_col", "")
    ex_vals = {(v or "").strip().upper() for v in (exclude or {}).get("values", [])}
    for path in paths:
        headers, rows = read_table(path)
        if id_col not in headers:
            continue
        ci = headers.index(id_col)
        ui = headers.index(uri_col) if uri_col in headers else -1
        xi = headers.index(ex_col) if ex_col and ex_col in headers else -1
        mi = headers.index(name_col) if name_col and name_col in headers else -1
        si = headers.index(scope_col) if scope_col and scope_col in headers else -1
        name = os.path.basename(path)
        # Hoofdgroep uit de bestandsnaam (per-hoofdgroep-bestanden); leeg bij een
        # gecombineerd bestand -> dan per rij uit scope_col afleiden.
        file_code = hoofdgroep_code(path)
        for n, r in enumerate(rows, start=2):   # +1 kop, +1 want 1-based
            if 0 <= xi < len(r) and r[xi].strip().upper() in ex_vals:
                continue
            idv = r[ci].strip() if ci < len(r) else ""
            uri = r[ui].strip() if 0 <= ui < len(r) else ""
            nm = r[mi].strip() if 0 <= mi < len(r) else ""
            hg = file_code
            if not hg and 0 <= si < len(r):
                sval = r[si].strip().upper()
                if sval:
                    hg = sval[1:] if (scope_strip and len(sval) > 1) else sval
            out.append({"uri": uri, "id": idv, "name": nm, "hoofdgroep": hg,
                        "file": name, "row": n, "source": source})
    return out


def _is_int_id(value: str) -> bool:
    """True als `value` een geheel getal is (evt. met min-teken)."""
    return bool(value) and value.lstrip("-").isdigit()


def analyze_ids(new_src: str, old_src: str,
                id_col: str = "id_nummer", uri_col: str = KEY,
                exclude: dict = None, name_col: str = "",
                scope_col: str = "", scope_strip: bool = False) -> dict:
    """Analyseer de ID's (kolom `id_col`) uit de nieuwe en de vorige publicatie.

    `new_src`/`old_src` mogen een MAP (CSV's per hoofdgroep) of één CSV-BESTAND
    zijn (de oude symbolen-/arceringen-/lijntypes-CSV is één groot bestand).
    Voor objecten is `id_col="id_nummer"`, `uri_col="objectURI"`; voor symbolen/
    arceringen/lijntypes `id_col="id"` met de bijbehorende URI-kolom.

    `exclude` : optioneel {"match_col", "values"} — rijen die hierop matchen
    worden volledig buiten de analyse gehouden (bijv. de generieke lijntypes
    CONTINUOUS/V-CONTINUOUS-SO, die uit een andere publicatie komen).

    Geeft een dict terug met:
      new / old         : lijst records per publicatie (zie _collect_id_records)
      highest           : hoogste gehele ID over beide publicaties (0 als geen)
      next_free         : eerstvolgende vrije ID (highest + 1), altijd hoger dan
                          elk bestaand geheel ID
      duplicates        : lijst {"id", "uris":[...], "records":[...]} waar één ID
                          aan meer dan één verschillende URI hangt (over beide
                          publicaties heen) — dubbel gebruikte ID's
      mismatches        : lijst {"uri", "new_id", "old_id", ...} waar dezelfde URI
                          in de vorige én nieuwe publicatie een ander ID heeft
      blanks_new / blanks_old : records zonder ID (nieuwe objecten zonder nummer)
      noninteger        : records met een niet-geheel ID (uitgesloten van 'highest')
    """
    new_recs = _collect_id_records(new_src, "nieuw", id_col, uri_col, exclude,
                                   name_col, scope_col, scope_strip)
    old_recs = _collect_id_records(old_src, "vorig", id_col, uri_col, exclude,
                                   name_col, scope_col, scope_strip)
    all_recs = new_recs + old_recs

    # Hoogste gehele ID -> eerstvolgende vrije nummer.
    ints = [int(rec["id"]) for rec in all_recs if _is_int_id(rec["id"])]
    highest = max(ints) if ints else 0

    # Dubbele ID's: één ID gekoppeld aan >1 verschillende URI (over beide
    # publicaties heen). Dezelfde URI met hetzelfde ID in oud én nieuw telt
    # NIET als dubbel (dat is juist correct). Rijen ZONDER URI worden hierbij
    # genegeerd: een lege URI is geen echte identiteit en mag geen dubbele-ID-
    # melding veroorzaken (anders zou bijv. eenzelfde symbool met dezelfde URI
    # in 5.0 en 5.2 tóch als dubbel gemeld worden zodra ergens een regel met dat
    # ID maar zonder URI staat).
    id_to_uris: dict[str, set] = {}
    id_to_recs: dict[str, list] = {}
    for rec in all_recs:
        if not rec["id"] or not rec["uri"]:
            continue
        id_to_uris.setdefault(rec["id"], set()).add(rec["uri"])
        id_to_recs.setdefault(rec["id"], []).append(rec)
    duplicates = [
        {"id": idv, "uris": sorted(uris), "records": id_to_recs[idv]}
        for idv, uris in id_to_uris.items() if len(uris) > 1
    ]
    duplicates.sort(key=lambda d: (not _is_int_id(d["id"]),
                                   int(d["id"]) if _is_int_id(d["id"]) else 0,
                                   d["id"]))

    # URI-mismatch: dezelfde URI in oud én nieuw, maar met een ander ID.
    def uri_ids(recs):
        m: dict[str, set] = {}
        for rec in recs:
            if rec["uri"] and rec["id"]:
                m.setdefault(rec["uri"], set()).add(rec["id"])
        return m
    # mensleesbare naam per URI (nieuwe publicatie eerst, anders de oude).
    uri_name: dict[str, str] = {}
    for rec in old_recs + new_recs:
        if rec["uri"] and rec.get("name"):
            uri_name[rec["uri"]] = rec["name"]
    new_uri_ids = uri_ids(new_recs)
    old_uri_ids = uri_ids(old_recs)
    mismatches = []
    for uri in sorted(set(new_uri_ids) & set(old_uri_ids)):
        n_ids = new_uri_ids[uri]
        o_ids = old_uri_ids[uri]
        if n_ids != o_ids:
            mismatches.append({
                "uri": uri,
                "name": uri_name.get(uri, ""),
                "new_id": ", ".join(sorted(n_ids)),
                "old_id": ", ".join(sorted(o_ids)),
            })

    return {
        "new": new_recs,
        "old": old_recs,
        "highest": highest,
        "next_free": highest + 1,
        "duplicates": duplicates,
        "mismatches": mismatches,
        "blanks_new": [r for r in new_recs if not r["id"]],
        "blanks_old": [r for r in old_recs if not r["id"]],
        "noninteger": [r for r in all_recs
                       if r["id"] and not _is_int_id(r["id"])],
    }


def analyze_name_uri(new_src: str, old_src: str, name_col: str, uri_col: str,
                     hoofd_col: str = "", exclude: dict = None) -> dict:
    """Zoek namen die — BINNEN één hoofdgroep — aan meer dan één verschillende URI
    hangen, over de nieuwe én de vorige publicatie heen.

    Dit is de naam-tegenhanger van de dubbele-ID-controle in `analyze_ids`, maar
    gericht op de VERANDERING tussen twee versies. Een naam is een probleem als:
      (a) de NIEUWE versie hem zélf aan >1 verschillende URI hangt, of
      (b) de naam ook in de VORIGE versie voorkwam én de nieuwe versie hem aan
          een URI hangt die de vorige versie voor die naam niet had.
    Een naam die alléén in de vorige versie dubbel stond (en waarvan de nieuwe
    versie een van die bestaande naam+URI-combinaties overneemt) is GEEN probleem
    en wordt niet gemeld. Zo blijven alleen echte 'verhuizingen' over: dezelfde
    naam die nu aan een andere URI hangt dan voorheen.

    Alleen binnen dezelfde hoofdgroep: dezelfde naam in verschillende hoofdgroepen
    is GEEN dubbele naam. De hoofdgroep komt uit de bestandsnaam (nieuw én — voor
    objecten — oud staan per hoofdgroep). Is de bron één gecombineerd bestand (de
    oude symbolen-/arceringen-/lijntypes-CSV), dan komt de hoofdgroep uit
    `hoofd_col`; bibliotheek-codes (S.. / A..) worden op de nieuwe hoofdgroep-codes
    teruggebracht (SGW/AGW/GW -> GW).

    Rijen zonder naam of zonder URI worden genegeerd (net als bij `analyze_ids`).
    `exclude` : optioneel {"match_col", "values"} — rijen die hierop matchen worden
    overgeslagen (bijv. de generieke lijntypes CONTINUOUS/V-CONTINUOUS-SO).

    Geeft terug:
      total      : aantal meegetelde (niet-lege) naam-voorkomens
      unique     : aantal unieke (hoofdgroep, naam)-combinaties
      duplicates : [ {name, hoofdgroep, uris:[...], records:[...]} ], gesorteerd op
                   (hoofdgroep, naam). Elk record = {name, uri, file, row, source,
                   hoofdgroep}.
    """
    ex_col = (exclude or {}).get("match_col", "")
    ex_vals = {(v or "").strip().upper() for v in (exclude or {}).get("values", [])}

    def collect(source_path: str, source_label: str) -> list[dict]:
        recs: list[dict] = []
        if not source_path:
            return recs
        if os.path.isdir(source_path):
            paths = sorted(glob.glob(os.path.join(source_path, "*.csv")))
            per_file = True
        elif os.path.isfile(source_path):
            paths = [source_path]
            per_file = False
        else:
            return recs
        for path in paths:
            headers, rows = read_table(path)
            if name_col not in headers or uri_col not in headers:
                continue
            ni = headers.index(name_col)
            ui = headers.index(uri_col)
            xi = headers.index(ex_col) if ex_col and ex_col in headers else -1
            hi = headers.index(hoofd_col) if hoofd_col and hoofd_col in headers else -1
            fn = os.path.basename(path)
            file_code = hoofdgroep_code(path)
            for n, r in enumerate(rows, start=2):   # +1 kop, +1 want 1-based
                if 0 <= xi < len(r) and r[xi].strip().upper() in ex_vals:
                    continue
                nm = r[ni].strip() if ni < len(r) else ""
                if is_dyn_name(nm):          # dynamische symbolen overslaan
                    continue
                uri = r[ui].strip() if ui < len(r) else ""
                raw_hg = file_code if per_file else (
                    r[hi].strip() if 0 <= hi < len(r) else "")
                recs.append({"name": nm, "uri": uri, "file": fn, "row": n,
                             "source": source_label, "_raw_hg": raw_hg,
                             "_per_file": per_file})
        return recs

    new_recs = collect(new_src, "nieuw")
    old_recs = collect(old_src, "vorig")

    # Canonieke hoofdgroep-codes uit de NIEUWE publicatie (die staat per
    # hoofdgroep). Ruwe (bibliotheek)codes uit een gecombineerd bestand worden
    # hierop teruggebracht: 'AGW'/'SGW'/'GW' -> 'GW'.
    new_codes = {r["_raw_hg"].upper() for r in new_recs
                 if r["_per_file"] and r["_raw_hg"]}

    def canon(raw: str) -> str:
        u = (raw or "").strip().upper()
        if not u or u in new_codes:
            return u
        cands = [c for c in new_codes if u.endswith(c)]
        return max(cands, key=len) if cands else u

    for rec in new_recs + old_recs:
        rec["hoofdgroep"] = (rec["_raw_hg"].upper() if rec["_per_file"]
                             else canon(rec["_raw_hg"]))
        del rec["_raw_hg"], rec["_per_file"]

    # Groepeer per (hoofdgroep, naam) over beide publicaties heen; rijen zonder
    # naam of zonder URI tellen niet mee (een lege URI is geen echte identiteit).
    # De URI's worden per publicatie apart bijgehouden, want een naam is alléén
    # een probleem wanneer de NIEUWE versie hem aan een andere URI hangt dan de
    # vorige — niet wanneer hij enkel in de vorige versie al dubbel stond.
    key_to_uris: dict[tuple, set] = {}
    key_to_new_uris: dict[tuple, set] = {}
    key_to_old_uris: dict[tuple, set] = {}
    key_to_recs: dict[tuple, list] = {}
    total = 0
    for rec in new_recs + old_recs:
        if not rec["name"] or not rec["uri"]:
            continue
        total += 1
        k = (rec["hoofdgroep"], rec["name"])
        key_to_uris.setdefault(k, set()).add(rec["uri"])
        (key_to_new_uris if rec["source"] == "nieuw"
         else key_to_old_uris).setdefault(k, set()).add(rec["uri"])
        key_to_recs.setdefault(k, []).append(rec)

    def is_problem(k: tuple) -> bool:
        new_uris = key_to_new_uris.get(k, set())
        old_uris = key_to_old_uris.get(k, set())
        # (a) de naam hangt binnen de NIEUWE versie zélf al aan >1 URI, of
        # (b) de naam bestond in de vorige versie én de nieuwe versie hangt hem
        #     aan een URI die de vorige versie voor die naam niet kende. Komt de
        #     nieuwe URI wél overeen met een van de vorige naam+URI-combinaties,
        #     dan is er geen probleem (ook niet als de naam vroeger dubbel stond).
        return len(new_uris) > 1 or (
            bool(old_uris) and bool(new_uris) and bool(new_uris - old_uris))

    duplicates = [
        {"name": nm, "hoofdgroep": hg, "uris": sorted(key_to_uris[(hg, nm)]),
         "records": key_to_recs[(hg, nm)]}
        for (hg, nm) in key_to_uris if is_problem((hg, nm))
    ]
    duplicates.sort(key=lambda d: (d["hoofdgroep"], d["name"].casefold()))
    return {"total": total, "unique": len(key_to_uris), "duplicates": duplicates}


# Geldige optie-codes: het achtervoegsel achteraan de naam (zonder '-'). Staat er
# achteraan iets uit deze set, dan hoort dat in de kolom 'optie'; staat er niets
# uit deze set, dan hoort 'optie' leeg te zijn.
FASE_OPTIE_CODES = ("S", "SO", "SOMM", "SOD", "SODMM", "D", "MM", "DMM")


def _expected_fase_optie(name: str) -> tuple[str, str]:
    """Leidt uit een gecodeerde naam af wat er in 'fase' en 'optie' hoort te staan.

    Voorvoegsel: het eerste '-'-segment als dat één letter is (V, B, …) — dat
    hoort de fase te zijn (bibliotheek-/hoofdgroepcodes zijn altijd ≥2 tekens:
    SAL, SFC, AL, AM, ACO, …). Geen zo'n voorvoegsel → fase hoort leeg te zijn.
    Achtervoegsel: het laatste '-'-segment als dat een geldige optie-code is
    (FASE_OPTIE_CODES) — dat hoort de optie te zijn, zónder '-'. Anders → optie
    hoort leeg te zijn."""
    segs = name.split("-")
    pref = ""
    if len(segs) > 1 and len(segs[0]) == 1 and segs[0].isalpha():
        pref = segs[0].upper()
    suf = ""
    if len(segs) > 1 and segs[-1].strip().upper() in FASE_OPTIE_CODES:
        suf = segs[-1].strip().upper()
    return pref, suf


def check_fase_optie(src: str, name_col: str, exclude_names=()) -> list[dict]:
    """Controleer per rij of de kolommen 'fase' en 'optie' kloppen met de naam.

    `src` mag een MAP (CSV's per hoofdgroep) of één CSV-BESTAND zijn. `name_col`
    is de kolom met de gecodeerde naam: 'symbool' (symbolen), 'omschrijving'
    (lijntypes) of 'arcering' (arceringen). `exclude_names` : namen die worden
    overgeslagen (bijv. de generieke lijntypes CONTINUOUS/V-CONTINUOUS-SO uit een
    andere publicatie, met bewust lege fase/optie).

    Geeft een lijst afwijkingen terug — dicts {"kind": 'fase'|'optie', "name",
    "got", "expected", "file", "row"} — één per verkeerd gevulde kolom. Rijen
    zonder naam of zonder de betreffende kolom leveren niets op."""
    out: list[dict] = []
    if not src:
        return out
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return out
    skip = {(n or "").strip().upper() for n in exclude_names}
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers:
            continue
        ni = headers.index(name_col)
        fi = headers.index("fase") if "fase" in headers else -1
        oi = headers.index("optie") if "optie" in headers else -1
        name = os.path.basename(path)
        for n, r in enumerate(rows, start=2):   # +1 kop, +1 want 1-based
            nm = (r[ni] if ni < len(r) else "").strip()
            if not nm or nm.upper() in skip or is_dyn_name(nm):  # dyn overslaan
                continue
            ef, eo = _expected_fase_optie(nm)
            hg = hoofdgroep_from_coded_name(nm)
            if fi >= 0:
                fa = (r[fi] if fi < len(r) else "").strip()
                if fa.upper() != ef:
                    out.append({"kind": "fase", "name": nm, "got": fa,
                                "expected": ef, "file": name, "row": n,
                                "hoofdgroep": hg})
            if oi >= 0:
                op = (r[oi] if oi < len(r) else "").strip()
                if op.upper() != eo:
                    out.append({"kind": "optie", "name": nm, "got": op,
                                "expected": eo, "file": name, "row": n,
                                "hoofdgroep": hg})
    return out


def _name_segments(name: str) -> list[str]:
    """Splits een objectnaam in segmenten op de scheidingstekens '-' en '_'.
    Lege segmenten (dubbele scheidingstekens) worden weggelaten."""
    return [s for s in re.split(r"[-_]", (name or "").strip()) if s]


OBJECT_SEGMENT_COLS = ("object", "subobject01", "subobject02", "subobject03",
                       "subobject04", "subobject05")


def find_shared_objecttypes(src: str, object_col: str = "object",
                            segment_cols=OBJECT_SEGMENT_COLS,
                            name_col: str = "omschrijving",
                            min_hoofdgroepen: int = 2) -> dict:
    """Zoek objecttypes die in meerdere hoofdgroepen voorkomen.

    Een 'objecttype' is een top-niveau `object`-waarde (bijv. TRAMSIGNALERING).
    Het 'komt voor' in een hoofdgroep als die naam daar ergens in de naam-
    hiërarchie staat: als `object` OF als een van de `subobject`-kolommen. Zo telt
    TRAMSIGNALERING mee in IW (daar is het het object) én in VW (daar staat het
    als subobject onder VERKEERSTEKEN).

    `src` is de map met objectentabellen per hoofdgroep (of één CSV). De
    hoofdgroep-code komt uit de bestandsnaam (`hoofdgroep_code`). Alleen namen die
    in minstens `min_hoofdgroepen` verschillende hoofdgroepen voorkomen tellen mee.

    Retour:
      {
        "names":    {NAAM: [codes...]},            # gedeelde naam -> hoofdgroepen
        "per_code": [(code, [(NAAM, [andere codes]), ...]), ...],  # per hoofdgroep
                    (op code gesorteerd; binnen een hoofdgroep op naam)
        "examples": {NAAM: [(code, voorbeeld-omschrijving), ...]},  # per gedeelde
                    naam, per hoofdgroep een voorbeeld-`name_col` (de kortste
                    omschrijving waarin die naam als segment voorkomt)
        "total":    aantal gedeelde namen,
        "codes":    [codes...],                     # hoofdgroepen met >=1 gedeelde
      }
    """
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        paths = []

    seg2hg: dict[str, set] = {}     # NAAM(upper) -> {hoofdgroep-codes}
    display: dict[str, str] = {}    # NAAM(upper) -> weergave-spelling
    objnames: set = set()           # NAAM(upper) van top-niveau objecten
    ex: dict[tuple, str] = {}       # (NAAM(upper), code) -> kortste omschrijving
    for path in paths:
        code = (hoofdgroep_code(path) or "").strip().upper()
        headers, rows = read_table(path)
        seg_idx = [headers.index(c) for c in segment_cols if c in headers]
        obj_i = headers.index(object_col) if object_col in headers else -1
        nm_i = headers.index(name_col) if name_col in headers else -1
        for r in rows:
            oms = r[nm_i].strip() if 0 <= nm_i < len(r) else ""
            if 0 <= obj_i < len(r) and r[obj_i].strip():
                ov = r[obj_i].strip()
                objnames.add(ov.upper())
                display.setdefault(ov.upper(), ov)
            for i in seg_idx:
                v = (r[i] if i < len(r) else "").strip()
                if v:
                    key = v.upper()
                    seg2hg.setdefault(key, set()).add(code)
                    display.setdefault(key, v)
                    if oms:
                        cur = ex.get((key, code))
                        if cur is None or (len(oms), oms) < (len(cur), cur):
                            ex[(key, code)] = oms

    names: dict = {}
    examples: dict = {}
    for key in objnames:
        codes = seg2hg.get(key, set())
        if len(codes) >= min_hoofdgroepen:
            nm = display.get(key, key)
            scodes = sorted(codes)
            names[nm] = scodes
            examples[nm] = [(c, ex.get((key, c), "")) for c in scodes]

    per_code: dict = {}
    for name, codes in names.items():
        for code in codes:
            per_code.setdefault(code, []).append(
                (name, [c for c in codes if c != code]))
    for code in per_code:
        per_code[code].sort(key=lambda t: t[0].casefold())

    return {
        "names": names,
        "per_code": sorted(per_code.items()),
        "examples": examples,
        "total": len(names),
        "codes": sorted(per_code),
    }


def is_zwart_kleurnummer(value: str) -> bool:
    """True als `value` een kleurNUMMER uit de 10-serie (X0: 10, 20, … 240) of de
    12-serie (X2: 12, 22, … 242) is. Die worden in NLCS zwart geplot; de
    grijstinten 250-254 vallen erbuiten. Letterlijke 'R,G,B'-waarden en andere
    nummers zijn geen 10/12-serie."""
    v = (value or "").strip()
    if not v.isdigit():
        return False
    n = int(v)
    return 10 <= n <= 242 and n % 10 in (0, 2)


def visualisatie_combinaties(src: str, start_col: str = "lw_b",
                             end_col: str = "lt_t",
                             name_col: str = "omschrijving",
                             collapse_black: bool = False) -> dict:
    """Tel de unieke combinaties van visualisatie-waarden over de objecten.

    De 'visualisatiekeuze' van een object is de rij waarden in de aaneengesloten
    kolommen van `start_col` t/m `end_col` (standaard lw_b .. lt_t: lijngewicht,
    kleuren en lijntype voor de vier fasen B/N/V/T — 28 kolommen). Twee objecten
    met exact dezelfde waarden in die kolommen delen één visualisatiekeuze.

    `src` is de map met objectentabellen per hoofdgroep (of één CSV).

    `collapse_black`: als True worden in de kleur-kolommen (naam begint met 'kl')
    alle waarden uit de 10- en 12-serie (die zwart plotten) vervangen door één
    waarde 'zwart' vóór het vergelijken. Verschillende zwart-plottende
    kleurnummers tellen dan als dezelfde keuze, zodat je de 'standaard'
    basisvariatie overhoudt.

    Retour:
      {
        "columns":       [kolomnamen in de range],
        "combos":        [{"values":[...], "count":n, "example":<omschrijving>,
                           "codes":[hoofdgroepen]}],  # op aantal aflopend
        "unique":        aantal unieke combinaties,
        "total_objects": aantal gecontroleerde objecten,
      }
    """
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        paths = []

    columns: list = []
    combos: dict = {}      # values-tuple -> {count, example, codes}
    total = 0
    for path in paths:
        headers, rows = read_table(path)
        if start_col not in headers or end_col not in headers:
            continue
        a = headers.index(start_col)
        b = headers.index(end_col)
        if a > b:
            a, b = b, a
        if not columns:
            columns = headers[a:b + 1]
        ni = headers.index(name_col) if name_col in headers else -1
        code = (hoofdgroep_code(path) or "").strip().upper()
        is_kl = [headers[j].lower().startswith("kl") for j in range(a, b + 1)]
        for r in rows:
            cells = []
            for k, j in enumerate(range(a, b + 1)):
                cell = (r[j] if j < len(r) else "").strip()
                if collapse_black and is_kl[k] and is_zwart_kleurnummer(cell):
                    cell = "zwart"
                cells.append(cell)
            vals = tuple(cells)
            total += 1
            e = combos.get(vals)
            if e is None:
                combos[vals] = {
                    "count": 1,
                    "example": (r[ni].strip() if 0 <= ni < len(r) else ""),
                    "codes": {code} if code else set(),
                }
            else:
                e["count"] += 1
                if code:
                    e["codes"].add(code)

    combolist = [{"values": list(vals), "count": info["count"],
                  "example": info["example"], "codes": sorted(info["codes"])}
                 for vals, info in combos.items()]
    combolist.sort(key=lambda d: (-d["count"],
                                  [x.casefold() for x in d["values"]]))
    return {
        "columns": columns,
        "combos": combolist,
        "unique": len(combolist),
        "total_objects": total,
    }


def lijntype_autocaddef_groups(src: str, def_col: str = "autocaddef",
                               name_col: str = "omschrijving",
                               hg_col: str = "hoofdgroep") -> dict:
    """Groepeer de lijntypes op hun `autocaddef`: lijntypes met exact dezelfde
    AutoCAD-definitie worden samengevoegd tot één groep.

    `src` is de map met lijntype-CSV's per hoofdgroep (of één CSV). De hoofdgroep
    komt uit kolom `hg_col` (val terug op de bestandsnaam-code).

    Retour:
      {
        "groups": [{"autocaddef": <def>, "names": [lijntype-namen],
                    "codes": [hoofdgroepen], "count": aantal unieke namen}],
                   # op aantal aflopend, dan op autocaddef
        "unique":      aantal unieke autocaddef-definities,
        "total_rows":  aantal lijntype-rijen,
        "total_names": aantal unieke lijntype-namen,
      }
    """
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        paths = []

    groups: dict = {}          # autocaddef -> {"names": set, "codes": set}
    total_rows = 0
    total_names: set = set()
    for path in paths:
        headers, rows = read_table(path)
        if def_col not in headers:
            continue
        di = headers.index(def_col)
        ni = headers.index(name_col) if name_col in headers else -1
        hi = headers.index(hg_col) if hg_col in headers else -1
        fn_hg = (hoofdgroep_code(path) or "").strip().upper()
        for r in rows:
            ad = (r[di] if di < len(r) else "").strip()
            nm = (r[ni] if 0 <= ni < len(r) else "").strip()
            code = ((r[hi] if 0 <= hi < len(r) else "").strip().upper() or fn_hg)
            total_rows += 1
            # Lijntypes met een LEGE autocaddef (CONTINUOUS, V-CONTINUOUS-SO) zien
            # er niet hetzelfde uit (doorgetrokken vs. doorgetrokken + verwijderen-
            # scraps), dus die niet op elkaar gooien: groepeer ze dan per naam.
            gkey = ad if ad else ("\x00" + nm.upper())
            g = groups.setdefault(gkey, {"autocaddef": ad, "names": set(),
                                         "codes": set()})
            if nm:
                g["names"].add(nm)
                total_names.add(nm)
            if code:
                g["codes"].add(code)

    glist = [{"autocaddef": info["autocaddef"],
              "names": sorted(info["names"], key=str.casefold),
              "codes": sorted(info["codes"]),
              "count": len(info["names"])}
             for info in groups.values()]
    glist.sort(key=lambda d: (-d["count"], d["autocaddef"].casefold()))
    return {
        "groups": glist,
        "unique": len(glist),
        "total_rows": total_rows,
        "total_names": len(total_names),
    }


def read_lijnkleuren_mapping(path: str) -> dict:
    """Lees {kleurnummer: '#RRGGBB'} uit een Lijnkleuren-overzicht-HTML.

    De tabel heeft koppen o.a. 'nummer' en 'hex'; we zoeken die kolommen op in de
    <thead> en lezen daarna per rij het nummer -> hex. Lege dict als het bestand
    ontbreekt of geen bruikbare kolommen heeft. Nodig om in andere overzichten een
    kleurblokje bij een kleurnummer te tonen."""
    mapping: dict = {}
    if not path or not os.path.isfile(path):
        return mapping
    try:
        with open(path, encoding="utf-8") as f:
            html = f.read()
    except OSError:
        return mapping
    heads = re.findall(r"<th[^>]*>(.*?)</th>", html, re.S)
    heads = [re.sub(r"<[^>]+>", "", h).strip().lower() for h in heads]
    if "nummer" not in heads or "hex" not in heads:
        return mapping
    ni, hi = heads.index("nummer"), heads.index("hex")
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) <= max(ni, hi):
            continue
        num = re.sub(r"<[^>]+>", "", tds[ni]).strip()
        hexv = re.sub(r"<[^>]+>", "", tds[hi]).strip()
        if num.isdigit() and re.fullmatch(r"#[0-9A-Fa-f]{6}", hexv):
            mapping.setdefault(num, hexv.upper())
    return mapping


def check_object_tree(src: str, name_col: str = "omschrijving",
                      id_col: str = "id_nummer",
                      parent_col: str = "kind_van",
                      lt_col: str = "lt_v") -> dict:
    """Controleer de boomstructuur van de objecten.

    De objecten vormen een boom: `parent_col` (standaard 'kind_van') bevat het
    `id_col` (standaard 'id_nummer') van het bovenliggende object; is dat leeg,
    dan staat het object bovenaan (root). De naam (`name_col`, standaard
    'omschrijving') bestaat uit segmenten gescheiden door '-' en '_'. Regel: een
    onderliggend object heeft *precies één* segment meer dan zijn ouder — niet
    meer en niet minder — en de naam van de ouder is exact het begin van de naam
    van het kind (het kind = ouder + één toevoeging).

    `src` mag een MAP met CSV's per hoofdgroep of één CSV-bestand zijn.

    Geeft een dict terug:
      {
        "count":   totaal aantal objecten,
        "roots":   [id, ...]  (op naam gesorteerd),
        "nodes":   {id: {"id","name","parent","children":[...],"depth","segs",
                         "file","lt_v"}},
        "max_depth": grootste diepte,
        "errors":  [ {"type","id","name","parent","parent_name","got",
                      "expected","detail"} , ... ],
      }
    Fouttypes: 'orphan' (ouder-id onbekend), 'count' (geen +1 segment),
    'prefix' (naam is geen uitbreiding van de oudernaam),
    'separator' (segmenten kloppen wel, maar de oudernaam staat niet exact
    vooraan mét hetzelfde scheidingsteken '-'/'_'),
    'root_multi' (root met meer dan één segment: mogelijk ontbrekende ouder),
    'subobjecten' (het deel vóór het eerste koppelteken '-' — de laagnaam
    zonder fase/optie-achtervoegsel — bevat meer dan 5 subobjecten, d.w.z.
    meer dan 5 scheidingstekens '_'; komt overeen met de SPARQL-controle
    controle_nlcs-objecten_te_veel_subobjecten)."""
    empty = {"count": 0, "roots": [], "nodes": {}, "max_depth": 0, "errors": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    nodes: dict[str, dict] = {}
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers or id_col not in headers:
            continue
        ni = headers.index(name_col)
        ii = headers.index(id_col)
        pi = headers.index(parent_col) if parent_col in headers else -1
        vi = headers.index(lt_col) if lt_col in headers else -1
        fn = os.path.basename(path)
        for r in rows:
            idn = (r[ii] if ii < len(r) else "").strip()
            if not idn:
                continue
            name = (r[ni] if ni < len(r) else "").strip()
            parent = (r[pi] if pi >= 0 and pi < len(r) else "").strip()
            ltv = (r[vi] if 0 <= vi < len(r) else "").strip()
            # eerste voorkomen wint (zoals elders in de tool)
            nodes.setdefault(idn, {
                "id": idn, "name": name, "parent": parent,
                "children": [], "segs": _name_segments(name),
                "depth": 0, "file": fn, "lt_v": ltv,
            })

    # kinderen koppelen + diepte bepalen
    errors: list[dict] = []
    roots: list[str] = []
    for idn, nd in nodes.items():
        p = nd["parent"]
        if not p:
            roots.append(idn)
        elif p in nodes:
            nodes[p]["children"].append(idn)
        else:
            roots.append(idn)   # wees: behandel als top zodat hij zichtbaar blijft
            errors.append({
                "type": "orphan", "id": idn, "name": nd["name"],
                "parent": p, "parent_name": "",
                "got": "", "expected": "",
                "detail": f"bovenliggend id '{p}' niet gevonden",
            })

    # diepte via iteratieve afdaling vanaf de roots (cyclus-veilig)
    max_depth = 0
    for rid in roots:
        stack = [(rid, 0)]
        seen = set()
        while stack:
            cur, depth = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            nodes[cur]["depth"] = depth
            max_depth = max(max_depth, depth)
            for ch in nodes[cur]["children"]:
                stack.append((ch, depth + 1))

    # naamregels controleren
    for idn, nd in nodes.items():
        # te veel subobjecten: neem het deel van de naam vóór het eerste
        # koppelteken '-' (de laagnaam zonder fase/optie-achtervoegsel) en tel
        # de scheidingstekens '_'. Meer dan 5 subobjecten (= meer dan 5 '_')
        # mag niet in een laagnaam staan. Gelijk aan de SPARQL-controle
        # controle_nlcs-objecten_te_veel_subobjecten.
        clean = nd["name"].split("-", 1)[0]
        n_sub = clean.count("_")
        if n_sub > 5:
            errors.append({
                "type": "subobjecten", "id": idn, "name": nd["name"],
                "parent": nd["parent"], "parent_name": "",
                "got": n_sub, "expected": 5,
                "detail": f"{n_sub} subobjecten in de laagnaam '{clean}' "
                          f"(meer dan 5 mag niet)",
            })
        p = nd["parent"]
        if not p:
            if len(nd["segs"]) > 1:
                errors.append({
                    "type": "root_multi", "id": idn, "name": nd["name"],
                    "parent": "", "parent_name": "",
                    "got": len(nd["segs"]), "expected": 1,
                    "detail": "object zonder bovenliggend id heeft meer dan "
                              "één segment",
                })
            continue
        if p not in nodes:
            continue   # al als wees gemeld
        par = nodes[p]
        ps, cs = par["segs"], nd["segs"]
        count_ok = len(cs) == len(ps) + 1
        prefix_ok = cs[:len(ps)] == ps
        if not count_ok:
            errors.append({
                "type": "count", "id": idn, "name": nd["name"],
                "parent": p, "parent_name": par["name"],
                "got": len(cs), "expected": len(ps) + 1,
                "detail": f"{len(cs)} segmenten; ouder heeft er {len(ps)} "
                          f"(verwacht {len(ps) + 1})",
            })
        if not prefix_ok:
            errors.append({
                "type": "prefix", "id": idn, "name": nd["name"],
                "parent": p, "parent_name": par["name"],
                "got": nd["name"], "expected": par["name"] + "_…",
                "detail": "naam is geen uitbreiding van de oudernaam",
            })
        # scheidingsteken: de oudernaam moet LETTERLIJK (mét eigen '-'/'_')
        # vooraan in de kindnaam staan, gevolgd door precies één scheidingsteken
        # en de toevoeging. Alleen zinvol als segment-inhoud + aantal al kloppen;
        # anders is 'count'/'prefix' de relevante melding.
        elif count_ok and par["name"]:
            pn = par["name"]
            ok = (nd["name"].startswith(pn)
                  and len(nd["name"]) > len(pn)
                  and nd["name"][len(pn)] in "-_")
            if not ok:
                errors.append({
                    "type": "separator", "id": idn, "name": nd["name"],
                    "parent": p, "parent_name": pn,
                    "got": nd["name"], "expected": f"{pn}- / {pn}_",
                    "detail": "scheidingsteken klopt niet: de oudernaam moet "
                              "exact vooraan staan, gevolgd door '-' of '_'",
                })

    roots.sort(key=lambda i: nodes[i]["name"].casefold())
    for nd in nodes.values():
        nd["children"].sort(key=lambda i: nodes[i]["name"].casefold())
    return {
        "count": len(nodes), "roots": roots, "nodes": nodes,
        "max_depth": max_depth, "errors": errors,
    }


# Kolommen in de objectentabel die naar een lijntype-naam verwijzen
# (per variant: bestaand/nieuw/vervallen/tijdelijk).
LIJNTYPE_REF_COLS = ("lt_b", "lt_n", "lt_v", "lt_t")
# Lijntypes-VERZAMELbestanden: bestandscodes waarin lijntypes van MEERDERE echte
# hoofdgroepen staan. Voor deze bestanden meldt check_lijntype_usage de
# 'hoofdgroep'-kolom van de rij (de eigen code, bijv. BC/MC) i.p.v. de
# bestandscode, zodat je de lijntypes bij hun eigen hoofdgroep terugvindt.
LIJNTYPE_VERZAMELBESTANDEN = ("CO",)

# Visualisatie-velden per fase in de objectentabel: lijngewicht (lw), de kleuren
# (kl*) en het lijntype (lt). Een object "heeft een visualisatie" voor een fase
# als minstens één van deze velden gevuld is.
FASE_VELDEN = {
    "B": ("lw_b", "kl_b", "kl_b_a", "kl_b_gd", "kl_b_gn", "kl_b_v", "lt_b"),
    "N": ("lw_n", "kl_n", "kl_n_a", "kl_n_gd", "kl_n_gn", "kl_n_v", "lt_n"),
    "V": ("lw_v", "kl_v", "kl_v_a", "kl_v_gd", "kl_v_gn", "kl_v_v", "lt_v"),
    "T": ("lw_t", "kl_t", "kl_t_a", "kl_t_gd", "kl_t_gn", "kl_t_v", "lt_t"),
}
FASE_LABELS = {"B": "Bestaand", "N": "Nieuw", "V": "Vervallen", "T": "Tijdelijk"}
FASE_VOLGORDE = ("B", "N", "V", "T")
# Hoofdgroepen die alleen een visualisatie voor de bestaande situatie (fase B)
# hebben; voor deze codes worden N/V/T niet verwacht.
FASE_ALLEEN_B_CODES = ("AL", "ZZ")
# Alleen-B-hoofdgroepen die daarnaast tóch N/V/T-velden gevuld MOGEN hebben
# zonder dat dit een (onverwachte-fase)fout is. ZZ bevat statusonafhankelijke
# hulpobjecten (grids, grenzen, peilen, …) die bewust extra fasen dragen; AL
# wordt wél gemeld als het N/V/T heeft.
FASE_EXTRA_TOEGESTAAN_CODES = ("ZZ",)
# Objecten (omschrijving) die bewust NIET voor alle fasen een visualisatie
# hoeven te hebben; deze worden in check_fase_visualisatie overgeslagen.
FASE_VIS_UITZONDERINGEN = ("GESLOTENVERHARDING_ASFALT_ZAAGSNEDE",)


def check_lijntype_usage(lijn_src: str, obj_src: str,
                         name_col: str = "omschrijving",
                         obj_name_col: str = "omschrijving",
                         ref_cols=LIJNTYPE_REF_COLS,
                         exclude_names=()) -> dict:
    """Controleer of elk lijntype ook in de objectentabel wordt gebruikt.

    Detectie op NAAM: de objectentabel verwijst in de kolommen `ref_cols`
    (standaard lt_b/lt_n/lt_v/lt_t) naar de naam van een lijntype (kolom
    `name_col`, standaard 'omschrijving'). `lijn_src` en `obj_src` mogen elk een
    MAP met CSV's of één CSV-bestand zijn. `exclude_names` : lijntype-namen die
    buiten beschouwing blijven (bijv. generieke lijnen uit een andere publicatie).

    Geeft een dict terug:
      {
        "lijn_total":     aantal unieke lijntypes,
        "used":           [naam, ...]  (lijntypes die in objecten voorkomen),
        "unused":         [ {name, hoofdgroep, file} ]  (bestaat wel, niet gebruikt;
                          `hoofdgroep` = code van het lijntypesbestand, bijv. SB;
                          telt als fout),
        "unused_variant": [ {name, hoofdgroep, file} ]  (niet gebruikt én met
                          'VARIANT' in de naam: WAARSCHUWING, geen fout),
        "obj_refs_total": aantal unieke verwezen namen in de objecten,
        "missing":        [ {name, count, objects[]} ]  (objecten verwijzen naar
                          een naam die geen bestaand lijntype is),
      }
    Niet-gebruikte lijntypes met 'VARIANT' in de naam (bijv. GAZONBAND_VARIANT01)
    zijn bewust toegestane varianten; die komen in `unused_variant` als
    waarschuwing te staan i.p.v. in `unused` (dat als fout telt).
    """
    def _paths(src):
        if not src:
            return []
        if os.path.isdir(src):
            return sorted(glob.glob(os.path.join(src, "*.csv")))
        if os.path.isfile(src):
            return [src]
        return []

    skip = {(n or "").strip().upper() for n in exclude_names}

    # bestaande lijntypes: naam -> (hoofdgroep, bestand) — eerste voorkomen wint.
    # De hoofdgroep komt uit het LIJNTYPESBESTAND (bestandscode via
    # hoofdgroep_code), niet uit de 'hoofdgroep'-kolom: die kolom bevat soms de
    # code uit de lijntypenaam (bijv. ZZ-…-SO in het SB-bestand krijgt daar 'ZZ'),
    # terwijl je wilt weten in welk bestand het lijntype staat (hier: SB).
    # UITZONDERING: het CO-verzamelbestand bevat lijntypes van meerdere echte
    # hoofdgroepen (BC/MC, …); daar melden we juist de 'hoofdgroep'-kolom van de
    # rij, zodat de eigen code (BC/MC) zichtbaar blijft en niet alles 'CO' wordt.
    lijn: dict[str, dict] = {}
    for path in _paths(lijn_src):
        headers, rows = read_table(path)
        if name_col not in headers:
            continue
        ni = headers.index(name_col)
        hi = headers.index("hoofdgroep") if "hoofdgroep" in headers else -1
        code_fn = hoofdgroep_code(path)
        is_verzamel = code_fn in LIJNTYPE_VERZAMELBESTANDEN
        fn = os.path.basename(path)
        for r in rows:
            nm = (r[ni] if ni < len(r) else "").strip()
            if not nm or nm.upper() in skip:
                continue
            row_hg = (r[hi] if 0 <= hi < len(r) else "").strip().upper()
            # Verzamelbestand → eigen code uit de kolom (val terug op de
            # bestandscode als de kolom leeg is, bijv. generieke CONTINUOUS).
            hg = (row_hg or code_fn) if is_verzamel else code_fn
            lijn.setdefault(nm, {
                "name": nm,
                "hoofdgroep": hg,
                "file": fn,
            })

    # verwijzingen vanuit de objecten: naam -> lijst object-omschrijvingen
    refs: dict[str, list[str]] = {}
    for path in _paths(obj_src):
        headers, rows = read_table(path)
        idxs = [headers.index(c) for c in ref_cols if c in headers]
        oi = headers.index(obj_name_col) if obj_name_col in headers else -1
        for r in rows:
            oname = (r[oi] if oi >= 0 and oi < len(r) else "").strip()
            for i in idxs:
                v = (r[i] if i < len(r) else "").strip()
                if not v or v.upper() in skip:
                    continue
                refs.setdefault(v, [])
                if oname and oname not in refs[v]:
                    refs[v].append(oname)

    used = sorted((n for n in lijn if n in refs), key=str.casefold)
    unused_all = [lijn[n] for n in sorted(lijn, key=str.casefold) if n not in refs]

    # Hoofdgroep uit de LIJNTYPENAAM afleiden als het bestand/kolom er geen gaf
    # (een gecombineerd bestand als lijntypes-5-2.csv heeft geen hoofdgroep in de
    # bestandsnaam), zodat de fout in het publicatie-overzicht onder de juiste
    # hoofdgroep (bijv. SB voor V-SB-…) terechtkomt.
    def _withhg(u):
        if not u.get("hoofdgroep"):
            return dict(u, hoofdgroep=hoofdgroep_from_coded_name(u["name"]))
        return u
    unused_all = [_withhg(u) for u in unused_all]

    # Lijntypes met 'VARIANT' in de naam zijn bewust toegestane varianten: die
    # tellen niet als fout maar komen in een aparte waarschuwingslijst.
    unused_variant = [u for u in unused_all if "VARIANT" in u["name"].upper()]
    unused = [u for u in unused_all if "VARIANT" not in u["name"].upper()]
    missing = [
        {"name": n, "count": len(refs[n]), "objects": sorted(refs[n], key=str.casefold)}
        for n in sorted(refs, key=str.casefold) if n not in lijn
    ]
    return {
        "lijn_total": len(lijn),
        "used": used,
        "unused": unused,
        "unused_variant": unused_variant,
        "obj_refs_total": len(refs),
        "missing": missing,
    }


def check_searchterm_coverage(name_src: str, obj_src: str,
                              name_col: str, obj_col: str) -> dict:
    """Controleer of elk symbool/elke arcering via een zoekterm in de
    objectentabel gevonden wordt.

    De zoekterm is een `obj_col`-waarde (sobject voor symbolen, aobject voor
    arceringen) uit de objectentabel. Een symbool/arcering wordt GEVONDEN als
    zo'n zoekterm als string (substring) in de naam (`name_col`: 'symbool' resp.
    'arcering') voorkomt. `name_src` en `obj_src` mogen elk een MAP met CSV's of
    één CSV-bestand zijn.

    Geeft terug:
      {
        "total":       aantal namen,
        "term_count":  aantal unieke zoektermen (obj_col-waarden),
        "found":       aantal gevonden,
        "not_found":   [ {name, file} ]  (op naam gesorteerd, uniek),
      }
    """
    def _paths(src):
        if not src:
            return []
        if os.path.isdir(src):
            return sorted(glob.glob(os.path.join(src, "*.csv")))
        if os.path.isfile(src):
            return [src]
        return []

    # zoektermen verzamelen uit de objectentabel
    terms: set[str] = set()
    for path in _paths(obj_src):
        headers, rows = read_table(path)
        if obj_col not in headers:
            continue
        ci = headers.index(obj_col)
        for r in rows:
            v = (r[ci] if ci < len(r) else "").strip()
            if v:
                terms.add(v)
    # langste eerst zodat een 'gevonden'-treffer de meest specifieke term is
    terms_sorted = sorted(terms, key=len, reverse=True)

    total = 0
    found = 0
    not_found: list[dict] = []
    seen: set[str] = set()
    for path in _paths(name_src):
        headers, rows = read_table(path)
        if name_col not in headers:
            continue
        ni = headers.index(name_col)
        fn = os.path.basename(path)
        for r in rows:
            name = (r[ni] if ni < len(r) else "").strip()
            if not name or name in seen or is_dyn_name(name):  # dyn overslaan
                continue
            seen.add(name)
            total += 1
            if any(t in name for t in terms_sorted):
                found += 1
            else:
                not_found.append({"name": name, "file": fn})
    not_found.sort(key=lambda d: d["name"].casefold())
    return {
        "total": total, "term_count": len(terms),
        "found": found, "not_found": not_found,
    }


def check_searchterm_min(obj_src: str, name_src: str,
                         obj_col: str, name_col: str) -> dict:
    """Controleer of elke zoekterm uit de objectentabel minstens één symbool/
    arcering vindt (minimaal 1 vereist).

    De zoekterm is een `obj_col`-waarde (sobject voor symbolen, aobject voor
    arceringen) uit de objectentabel. Een symbool/arcering wordt GEVONDEN als de
    zoekterm als string (substring) in de naam (`name_col`: 'symbool' resp.
    'arcering') voorkomt. Dit is de omgekeerde richting van
    `check_searchterm_coverage`: dáár moet elke naam een term hebben, hier moet
    elke term een naam vinden. `obj_src` en `name_src` mogen elk een MAP met
    CSV's of één CSV-bestand zijn.

    Geeft terug:
      {
        "total":      aantal unieke zoektermen (obj_col-waarden),
        "name_count": aantal namen (symbolen/arceringen),
        "ok":         aantal zoektermen met >=1 treffer,
        "empty":      [ {term, files} ]  (zoektermen zonder treffer, gesorteerd;
                       'files' = objectbestanden waarin de term voorkomt),
      }
    """
    def _paths(src):
        if not src:
            return []
        if os.path.isdir(src):
            return sorted(glob.glob(os.path.join(src, "*.csv")))
        if os.path.isfile(src):
            return [src]
        return []

    # zoektermen verzamelen uit de objectentabel (met bronbestanden)
    term_files: dict[str, set] = {}
    for path in _paths(obj_src):
        headers, rows = read_table(path)
        if obj_col not in headers:
            continue
        ci = headers.index(obj_col)
        fn = os.path.basename(path)
        for r in rows:
            v = (r[ci] if ci < len(r) else "").strip()
            if v:
                term_files.setdefault(v, set()).add(fn)

    # alle namen (symbolen/arceringen) verzamelen
    names: list[str] = []
    for path in _paths(name_src):
        headers, rows = read_table(path)
        if name_col not in headers:
            continue
        ni = headers.index(name_col)
        for r in rows:
            nm = (r[ni] if ni < len(r) else "").strip()
            if nm and not is_dyn_name(nm):   # dynamische symbolen overslaan
                names.append(nm)

    ok = 0
    empty: list[dict] = []
    for term in term_files:
        if any(term in nm for nm in names):
            ok += 1
        else:
            empty.append({
                "term": term,
                "files": sorted(term_files[term]),
            })
    empty.sort(key=lambda d: d["term"].casefold())
    return {
        "total": len(term_files), "name_count": len(names),
        "ok": ok, "empty": empty,
    }


# Tekens die in CAD-laag-/symboolnamen niet zijn toegestaan, met de reden.
# Samengesteld uit de restricties van AutoCAD (symboolnaam / EXTNAMES / snvalid),
# MicroStation (level names) en AutoLISP. Spatie, punt (decimaalteken), '-' en
# '_' zijn WEL toegestaan (die worden in NLCS-namen bewust gebruikt).
FORBIDDEN_NAME_CHARS = {
    "\\": "backslash — tekenscheiding, niet toegestaan (AutoCAD, MicroStation)",
    "/": "schuine streep — tekenscheiding, niet toegestaan (AutoCAD, MicroStation)",
    ",": "komma — niet toegestaan (AutoCAD, MicroStation); gebruik een punt als decimaalteken",
    "[": "blokhaak openen — niet toegestaan",
    "]": "blokhaak sluiten — niet toegestaan",
    "<": "kleiner-dan — niet toegestaan (AutoCAD, MicroStation)",
    ">": "groter-dan — niet toegestaan (AutoCAD, MicroStation)",
    '"': "dubbele aanhalingstekens — niet toegestaan (AutoCAD, MicroStation, LISP)",
    "'": "apostrof — niet toegestaan (MicroStation, LISP)",
    ":": "dubbele punt — niet toegestaan (AutoCAD)",
    ";": "puntkomma — niet toegestaan (AutoCAD; commentaarteken in LISP)",
    "?": "vraagteken — jokerteken, niet toegestaan (AutoCAD, MicroStation)",
    "*": "asterisk — jokerteken, niet toegestaan (AutoCAD)",
    "|": "verticale streep — xref-scheiding, niet toegestaan (AutoCAD)",
    "=": "is-gelijkteken — niet toegestaan (AutoCAD, MicroStation)",
    "`": "accent grave — niet toegestaan (AutoCAD)",
    "(": "haakje openen — breekt LISP-expressies",
    ")": "haakje sluiten — breekt LISP-expressies",
}

# Per-hoofdgroep toegestane 'verboden' tekens voor de objectnamen: in ZZ staan
# stramien-/maatvoeringlabels als (M), (T1.8), (T2.5), … waarvan de haakjes
# bewust zijn toegestaan. Alleen de hier genoemde tekens tellen voor die
# hoofdgroep niet als overtreding; andere verboden tekens blijven fout.
OBJECT_SPECIAL_CHAR_UITZONDERINGEN = {"ZZ": "()"}


def check_special_chars(src: str, name_col: str,
                        forbidden: dict = None,
                        hg_allowed: dict = None) -> dict:
    """Controleer namen op tekens die in CAD-laag-/symboolnamen niet zijn
    toegestaan (zie FORBIDDEN_NAME_CHARS). Spaties, de punt (decimaalteken), '-'
    en '_' zijn WEL toegestaan. `src` mag een MAP met CSV's of één CSV zijn.

    `hg_allowed` (optioneel): {hoofdgroep-code: "tekens"} — per hoofdgroep tekens
    die daar wél zijn toegestaan en dus niet als FOUT tellen (bijv.
    `{"ZZ": "()"}` voor de stramien-/maatvoeringlabels (M), (T1.8), …). De
    hoofdgroep wordt uit de bestandsnaam afgeleid (`hoofdgroep_code`). Zulke namen
    komen niet bij `violations` (fout) maar bij `hg_exception` (waarschuwing).

    Geeft terug:
      {
        "total":      aantal gecontroleerde namen,
        "ok":         aantal namen zonder verboden teken,
        "violations": [ {name, file, row, chars:[verboden tekens, uniek]} ]
                      (gesorteerd op (file, name)),
        "hg_exception": [ {name, file, row, chars:[uitgezonderde tekens]} ]
                      (per-hoofdgroep toegestane 'verboden' tekens, bv. ZZ-()-labels;
                      WAARSCHUWING — geen fout),
        "lowercase":  [ {name, file, row} ]  (namen met een kleine letter;
                      INFORMATIEF — kleine letters zijn toegestaan voor bv.
                      eenheden (mm/Mm) en elementsymbolen (Cu), dus geen fout),
      }
    """
    fb = forbidden if forbidden is not None else FORBIDDEN_NAME_CHARS
    hga = {(k or "").strip().upper(): set(v or "")
           for k, v in (hg_allowed or {}).items()}
    empty = {"total": 0, "ok": 0, "violations": [], "hg_exception": [],
             "lowercase": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    total = 0
    ok = 0
    violations: list[dict] = []
    hg_exception: list[dict] = []
    lowercase: list[dict] = []
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers:
            continue
        ni = headers.index(name_col)
        fn = os.path.basename(path)
        allowed_here = hga.get((hoofdgroep_code(path) or "").upper(), set())
        for i, r in enumerate(rows):
            name = (r[ni] if ni < len(r) else "").strip()
            if not name or is_dyn_name(name):   # dynamische symbolen overslaan
                continue
            total += 1
            found = [ch for ch in fb if ch in name and ch not in allowed_here]
            excepted = [ch for ch in fb if ch in name and ch in allowed_here]
            if found:
                violations.append({"name": name, "file": fn, "row": i + 2,
                                   "chars": found})
            else:
                ok += 1
                if excepted:   # per-hoofdgroep toegestaan: waarschuwing, geen fout
                    hg_exception.append({"name": name, "file": fn, "row": i + 2,
                                         "chars": excepted})
            if any(c.islower() for c in name):
                lowercase.append({"name": name, "file": fn, "row": i + 2})
    violations.sort(key=lambda d: (d["file"], d["name"].casefold()))
    hg_exception.sort(key=lambda d: (d["file"], d["name"].casefold()))
    lowercase.sort(key=lambda d: (d["file"], d["name"].casefold()))
    return {"total": total, "ok": ok, "violations": violations,
            "hg_exception": hg_exception, "lowercase": lowercase}


def check_fase_visualisatie(src: str, name_col: str = "omschrijving",
                            hoofdgroep_col: str = "hoofdgroep",
                            only_b_codes=FASE_ALLEEN_B_CODES,
                            extra_allowed_codes=FASE_EXTRA_TOEGESTAAN_CODES,
                            exclude_names=FASE_VIS_UITZONDERINGEN) -> dict:
    """Controleer of elk object voor alle fasen een visualisatie heeft.

    Elke fase (B=bestaand, N=nieuw, V=vervallen, T=tijdelijk) heeft in de
    objectentabel een groep velden (lijngewicht `lw`, kleuren `kl*`, lijntype
    `lt`, zie `FASE_VELDEN`). Een object "heeft een visualisatie" voor een fase
    als ALLE velden van die fase gevuld zijn (een fase waarvan één of meer velden
    leeg zijn wordt gemeld). Verwacht worden alle vier de
    fasen, BEHALVE voor de hoofdgroepen in `only_b_codes` (standaard AL en ZZ):
    die hoeven alleen een visualisatie voor de bestaande situatie (fase B) te
    hebben. Een alleen-B-hoofdgroep die daarnaast tóch N/V/T gevuld heeft wordt
    normaal als 'onverwachte fase' gemeld, BEHALVE voor de codes in
    `extra_allowed_codes` (standaard ZZ): die statusonafhankelijke hulpobjecten
    mogen bewust extra fasen dragen en worden niet gemeld (AL wordt wél gemeld).
    Objecten waarvan de `omschrijving` in `exclude_names` staat (standaard
    `FASE_VIS_UITZONDERINGEN`) worden helemaal overgeslagen — bewuste
    uitzonderingen die geen fout zijn.

    De hoofdgroep wordt per rij uit kolom `hoofdgroep_col` gelezen (valt terug op
    de code in de bestandsnaam). `src` mag een MAP met CSV's of één CSV-bestand
    zijn.

    Geeft een dict terug:
      {
        "total":      aantal gecontroleerde objecten,
        "ok":         aantal objecten zonder afwijking,
        "missing":    [ {name, hoofdgroep, file, missing:[fase-labels],
                         expected:[fase-labels]} ]  (verwachte fase ontbreekt),
        "unexpected": [ {name, hoofdgroep, file, extra:[fase-labels]} ]
                      (alleen-B-hoofdgroep met N/V/T gevuld),
      }
    """
    empty = {"total": 0, "ok": 0, "missing": [], "unexpected": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    only_b = {(c or "").strip().upper() for c in only_b_codes}
    extra_ok = {(c or "").strip().upper() for c in extra_allowed_codes}
    excl = {(n or "").strip().casefold() for n in exclude_names}
    total = 0
    ok = 0
    missing: list[dict] = []
    unexpected: list[dict] = []
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers:
            continue
        ni = headers.index(name_col)
        hi = headers.index(hoofdgroep_col) if hoofdgroep_col in headers else -1
        # kolom (naam + index) per fase-veld (alleen bestaande kolommen), zodat
        # we per ontbrekende fase ook de lege veldnaam (bijv. lt_b) kunnen melden
        fase_cols = {
            fase: [(c, headers.index(c)) for c in cols if c in headers]
            for fase, cols in FASE_VELDEN.items()
        }
        code_fn = hoofdgroep_code(path)
        fn = os.path.basename(path)
        for r in rows:
            name = (r[ni] if ni < len(r) else "").strip()
            if not name:
                continue
            if name.casefold() in excl:
                continue
            total += 1
            code = ((r[hi] if hi >= 0 and hi < len(r) else "").strip()
                    or code_fn).upper()
            expected = ("B",) if code in only_b else FASE_VOLGORDE

            def _empty_fields(fase: str) -> list:
                return [c for c, i in fase_cols.get(fase, ())
                        if not (r[i] if i < len(r) else "").strip()]

            def _has(fase: str) -> bool:
                return any((r[i] if i < len(r) else "").strip()
                           for _c, i in fase_cols.get(fase, ()))

            def _complete(fase: str) -> bool:
                cols = fase_cols.get(fase, ())
                return bool(cols) and all(
                    (r[i] if i < len(r) else "").strip() for _c, i in cols)

            # Een verwachte fase moet VOLLEDIG gevuld zijn (alle velden); een fase
            # met één of meer lege velden wordt gemeld — met de lege veldnaam erbij.
            miss = [f for f in expected if not _complete(f)]
            # Onverwachte fasen: een alleen-B-hoofdgroep met N/V/T gevuld. De
            # codes in extra_ok (standaard ZZ) zijn hiervan vrijgesteld — die
            # mogen bewust extra fasen dragen; AL wordt wél gemeld.
            extra = ([f for f in FASE_VOLGORDE
                      if f not in expected and _has(f)]
                     if code in only_b and code not in extra_ok else [])
            if miss:
                miss_empty = {f: _empty_fields(f) for f in miss}
                missing.append({
                    "name": name, "hoofdgroep": code, "file": fn,
                    # per ontbrekende fase het label + de lege veldnaam/-namen,
                    # bijv. "Bestaand (lt_b)"; meerdere velden kommagescheiden
                    "missing": [
                        (f"{FASE_LABELS[f]} ({', '.join(miss_empty[f])})"
                         if miss_empty[f] else FASE_LABELS[f])
                        for f in miss],
                    # platte lijst van alle lege velden (handig voor filteren)
                    "missing_fields": sorted(
                        {c for f in miss for c in miss_empty[f]}),
                    "expected": [FASE_LABELS[f] for f in expected],
                })
            if extra:
                unexpected.append({
                    "name": name, "hoofdgroep": code, "file": fn,
                    "extra": [FASE_LABELS[f] for f in extra],
                })
            if not miss and not extra:
                ok += 1

    missing.sort(key=lambda d: (d["hoofdgroep"], d["name"].casefold()))
    unexpected.sort(key=lambda d: (d["hoofdgroep"], d["name"].casefold()))
    return {"total": total, "ok": ok,
            "missing": missing, "unexpected": unexpected}


def check_lineweight_filled(src: str, name_col: str = "omschrijving",
                            hoofdgroep_col: str = "hoofdgroep",
                            exclude_names=FASE_VIS_UITZONDERINGEN) -> dict:
    """Controleer of elk object voor elke AANWEZIGE fase een lijndikte (lw) heeft.

    Een fase (B=bestaand, N=nieuw, V=vervallen, T=tijdelijk) is 'aanwezig' als
    minstens één van de fase-velden (`FASE_VELDEN`: lijngewicht `lw`, kleuren
    `kl*`, lijntype `lt`) gevuld is — dezelfde definitie als
    check_fase_visualisatie. Voor elke aanwezige fase hoort de lijndikte-kolom
    `lw_<fase>` gevuld te zijn. Gemeld worden objecten waar een fase wél een
    visualisatie heeft (bijvoorbeeld een kleur of lijntype) maar de lijndikte
    `lw_<fase>` leeg is.

    Omdat alleen AANWEZIGE fasen worden geëist, blijven objecten die een fase
    helemaal niet visualiseren buiten schot: een AL-object (alleen fase B, `lw_b`
    gevuld) is in orde, terwijl bv. CONSTRUCTIEVE AFSCHEIDING_SCHUTTING (fase T
    heeft wél `lt_t` maar géén `lw_t`) wordt gemeld. `src` mag een MAP met CSV's
    of één CSV-bestand zijn.

    Geeft een dict terug (zelfde vorm als check_fase_visualisatie, zodat
    ot_html._c_lineweight hem kan renderen):
      {
        "total":   aantal gecontroleerde objecten,
        "ok":      aantal objecten met alle aanwezige fasen van een lijndikte,
        "missing": [ {name, hoofdgroep, file, missing:[fase-labels]} ],
      }
    """
    empty = {"total": 0, "ok": 0, "missing": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    excl = {(n or "").strip().casefold() for n in exclude_names}
    total = 0
    ok = 0
    missing: list[dict] = []
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers:
            continue
        ni = headers.index(name_col)
        hi = headers.index(hoofdgroep_col) if hoofdgroep_col in headers else -1
        fase_idx = {
            fase: [headers.index(c) for c in cols if c in headers]
            for fase, cols in FASE_VELDEN.items()
        }
        # De lijndikte-kolom per fase is het eerste veld in FASE_VELDEN (lw_*).
        lw_idx = {
            fase: (headers.index(cols[0]) if cols[0] in headers else -1)
            for fase, cols in FASE_VELDEN.items()
        }
        code_fn = hoofdgroep_code(path)
        fn = os.path.basename(path)
        for r in rows:
            name = (r[ni] if ni < len(r) else "").strip()
            if not name:
                continue
            if name.casefold() in excl:
                continue
            total += 1
            code = ((r[hi] if hi >= 0 and hi < len(r) else "").strip()
                    or code_fn).upper()
            miss = []
            for fase in FASE_VOLGORDE:
                present = any((r[i] if i < len(r) else "").strip()
                              for i in fase_idx.get(fase, ()))
                if not present:
                    continue
                li = lw_idx.get(fase, -1)
                lw = (r[li] if 0 <= li < len(r) else "").strip()
                if not lw:
                    miss.append(FASE_LABELS[fase])
            if miss:
                missing.append({"name": name, "hoofdgroep": code, "file": fn,
                                "missing": miss})
            else:
                ok += 1

    missing.sort(key=lambda d: (d["hoofdgroep"], d["name"].casefold()))
    return {"total": total, "ok": ok, "missing": missing}


def check_linetype_filled(src: str, name_col: str = "omschrijving",
                          hoofdgroep_col: str = "hoofdgroep",
                          exclude_names=FASE_VIS_UITZONDERINGEN) -> dict:
    """Controleer of elk object voor elke AANWEZIGE fase een lijntype (lt) heeft.

    Spiegelbeeld van check_lineweight_filled, maar voor het lijntype. Een fase
    (B/N/V/T) is 'aanwezig' als minstens één van de fase-velden (`FASE_VELDEN`:
    lijngewicht `lw`, kleuren `kl*`, lijntype `lt`) gevuld is — dezelfde definitie
    als check_fase_visualisatie. Voor elke aanwezige fase hoort de lijntype-kolom
    `lt_<fase>` gevuld te zijn. Gemeld worden objecten waar een fase wél een
    visualisatie heeft (bijvoorbeeld een kleur of lijndikte) maar het lijntype
    `lt_<fase>` leeg is. `src` mag een MAP met CSV's of één CSV-bestand zijn.

    Geeft een dict terug (zelfde vorm als check_lineweight_filled, zodat
    ot_html._c_linetype hem kan renderen):
      {
        "total":   aantal gecontroleerde objecten,
        "ok":      aantal objecten met alle aanwezige fasen van een lijntype,
        "missing": [ {name, hoofdgroep, file, missing:[fase-labels]} ],
      }
    """
    empty = {"total": 0, "ok": 0, "missing": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    excl = {(n or "").strip().casefold() for n in exclude_names}
    total = 0
    ok = 0
    missing: list[dict] = []
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers:
            continue
        ni = headers.index(name_col)
        hi = headers.index(hoofdgroep_col) if hoofdgroep_col in headers else -1
        fase_idx = {
            fase: [headers.index(c) for c in cols if c in headers]
            for fase, cols in FASE_VELDEN.items()
        }
        # De lijntype-kolom per fase is het LAATSTE veld in FASE_VELDEN (lt_*).
        lt_idx = {
            fase: (headers.index(cols[-1]) if cols[-1] in headers else -1)
            for fase, cols in FASE_VELDEN.items()
        }
        code_fn = hoofdgroep_code(path)
        fn = os.path.basename(path)
        for r in rows:
            name = (r[ni] if ni < len(r) else "").strip()
            if not name:
                continue
            if name.casefold() in excl:
                continue
            total += 1
            code = ((r[hi] if hi >= 0 and hi < len(r) else "").strip()
                    or code_fn).upper()
            miss = []
            for fase in FASE_VOLGORDE:
                present = any((r[i] if i < len(r) else "").strip()
                              for i in fase_idx.get(fase, ()))
                if not present:
                    continue
                li = lt_idx.get(fase, -1)
                lt = (r[li] if 0 <= li < len(r) else "").strip()
                if not lt:
                    miss.append(FASE_LABELS[fase])
            if miss:
                missing.append({"name": name, "hoofdgroep": code, "file": fn,
                                "missing": miss})
            else:
                ok += 1

    missing.sort(key=lambda d: (d["hoofdgroep"], d["name"].casefold()))
    return {"total": total, "ok": ok, "missing": missing}


_HG_KOLOMMEN = ("hoofdgroep", "sbibliotheek", "abibliotheek")


def check_duplicate_names(src: str, name_col: str) -> dict:
    """Zoek namen die binnen één hoofdgroep aan meer dan één VERSCHILLENDE
    identiteit (URI) hangen.

    Werkt met BEIDE invoervormen:
      - losse hoofdgroep-bestanden (map): de hoofdgroep komt uit de bestandsnaam
        (`hoofdgroep_code`);
      - één gecombineerd 'totaal'-bestand: de hoofdgroep komt uit een kolom
        (hoofdgroep / sbibliotheek / abibliotheek).
    Dezelfde naam in verschillende hoofdgroepen is GEEN dubbele naam.

    Rijen met dezelfde naam ÉN dezelfde URI binnen één hoofdgroep tellen als één
    (bijv. een arcering die via twee zoekterm-paden twee keer in de export staat):
    dat is één identiteit, geen naamconflict. Een naam telt pas als dubbel wanneer
    hij binnen dezelfde hoofdgroep aan >1 verschillende URI hangt (of, als er
    helemaal geen URI-kolom is, in >1 rij voorkomt). Komt overeen met de SPARQL-
    controle `identiekenamen` (per naam het aantal URI's binnen de hoofdgroep).

    Naamkolom per soort: objecten/lijntypes 'omschrijving', symbolen 'symbool',
    arceringen 'arcering'.

    Geeft terug:
      {
        "total":      aantal (niet-lege) namen,
        "unique":     aantal unieke (hoofdgroep, naam)-combinaties,
        "duplicates": [ {name, hoofdgroep, file, count, rows:[rijnummers],
                         uris:[...]} ] (op hoofdgroep + bestand + naam gesorteerd),
      }
    """
    def _paths(s):
        if not s:
            return []
        if os.path.isdir(s):
            return sorted(glob.glob(os.path.join(s, "*.csv")))
        if os.path.isfile(s):
            return [s]
        return []

    # (hoofdgroep, naam) -> {rows, files, uris}
    occ: dict[tuple, dict] = {}
    total = 0
    for path in _paths(src):
        headers, rows = read_table(path)
        if name_col not in headers:
            continue
        ni = headers.index(name_col)
        ui = next((i for i, h in enumerate(headers) if "uri" in h.lower()), -1)
        hc = next((headers.index(h) for h in _HG_KOLOMMEN if h in headers), -1)
        fn = os.path.basename(path)
        file_hg = hoofdgroep_code(path)   # '' bij een gecombineerd totaal-bestand
        for i, r in enumerate(rows):
            name = (r[ni] if ni < len(r) else "").strip()
            if not name or is_dyn_name(name):   # dynamische symbolen overslaan
                continue
            total += 1
            hg = file_hg or ((r[hc].strip() if 0 <= hc < len(r) else "") or "")
            uri = (r[ui].strip() if 0 <= ui < len(r) else "")
            e = occ.setdefault((hg, name),
                               {"rows": [], "files": set(), "uris": set()})
            e["rows"].append(i + 2)   # kopregel = 1, eerste datarij = 2
            e["files"].add(fn)
            if uri:
                e["uris"].add(uri)

    duplicates = []
    for (hg, name), e in occ.items():
        uris = e["uris"]
        is_dup = (len(uris) > 1) if uris else (len(e["rows"]) > 1)
        if is_dup:
            duplicates.append({
                "name": name, "hoofdgroep": hg,
                "file": sorted(e["files"])[0] if e["files"] else "",
                "count": len(e["rows"]), "rows": sorted(e["rows"]),
                "uris": sorted(uris),
            })
    duplicates.sort(key=lambda d: (d["hoofdgroep"], d["file"],
                                   d["name"].casefold()))
    return {"total": total, "unique": len(occ), "duplicates": duplicates}


def check_element_object_link(src: str, name_col: str = "omschrijving",
                              element_col: str = "element",
                              sobject_col: str = "sobject",
                              aobject_col: str = "aobject",
                              hoofd_col: str = "hoofdgroep",
                              aobject_exempt=("MW",)) -> dict:
    """Controleer de koppeling tussen de `element`-kolom en sobject/aobject.

    De `element`-kolom van de objectentabel bevat `/`-gescheiden tokens
    (G=geometrie, S=symbool, A=arcering). De regel is tweezijdig:
      * bevat `element` het token S, dan moet `sobject` gevuld zijn (en omgekeerd);
      * bevat `element` het token A, dan moet `aobject` gevuld zijn (en omgekeerd).

    Uitzondering (`aobject_exempt`, standaard MW): voor objecten van deze
    hoofdgroep(en) is 'element bevat A maar aobject is leeg' GEEN afwijking. De
    MW-objecten 'AANGRENZENDECONSTRUCTIE_*' e.d. worden gearceerd met de gedeelde
    ACO-arceringen (arceringen van constructies, hoofdgroep CO); die arcering
    wordt via een zoekterm gevonden en hoort daarom niet in de eigen `aobject`.
    De andere drie regels (S-token, en 'aobject gevuld zonder A') blijven ook
    voor deze hoofdgroepen gewoon van kracht.

    `src` mag een MAP met CSV's of één CSV-bestand zijn.

    Geeft een dict terug:
      {
        "total":      aantal gecontroleerde objecten,
        "ok":         aantal objecten zonder afwijking,
        "violations": [ {name, element, file, row, problems:[labels]} ],
      }
    """
    exempt = {(c or "").strip().upper() for c in (aobject_exempt or ())}
    empty = {"total": 0, "ok": 0, "violations": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    total = 0
    ok = 0
    violations: list[dict] = []
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers or element_col not in headers:
            continue
        ni = headers.index(name_col)
        ei = headers.index(element_col)
        si = headers.index(sobject_col) if sobject_col in headers else -1
        ai = headers.index(aobject_col) if aobject_col in headers else -1
        hi = headers.index(hoofd_col) if hoofd_col in headers else -1
        fn = os.path.basename(path)
        for i, r in enumerate(rows):
            name = (r[ni] if ni < len(r) else "").strip()
            if not name:
                continue
            total += 1
            element = (r[ei] if ei < len(r) else "").strip()
            tokens = {t.strip().upper() for t in element.split("/") if t.strip()}
            has_s = "S" in tokens
            has_a = "A" in tokens
            so = (r[si] if 0 <= si < len(r) else "").strip()
            ao = (r[ai] if 0 <= ai < len(r) else "").strip()
            hg = (r[hi] if 0 <= hi < len(r) else "").strip().upper()

            problems = []
            if has_s and not so:
                problems.append("element bevat S maar sobject is leeg")
            if not has_s and so:
                problems.append("sobject is ingevuld maar element bevat geen S")
            if has_a and not ao and hg not in exempt:
                # Uitzondering (bijv. MW): gearceerd met gedeelde ACO-arceringen,
                # die via een zoekterm worden gevonden i.p.v. via eigen aobject.
                problems.append("element bevat A maar aobject is leeg")
            if not has_a and ao:
                problems.append("aobject is ingevuld maar element bevat geen A")

            if problems:
                violations.append({
                    "name": name, "element": element, "file": fn,
                    "row": i + 2, "problems": problems,
                })
            else:
                ok += 1

    violations.sort(key=lambda d: (d["file"], d["name"].casefold()))
    return {"total": total, "ok": ok, "violations": violations}


def check_element_filled(src: str, name_col: str = "omschrijving",
                         element_col: str = "element") -> dict:
    """Controleer of de `element`-kolom van de objectentabel gevuld is.

    Elke objectregel moet in `element` minimaal één waarde bevatten. De kolom
    bevat `/`-gescheiden tokens (G=geometrie, A=arcering, S=symbool, T=tekst);
    voor deze controle telt alleen dát er minstens één (niet-lege) waarde staat,
    niet welke. Regels met een lege `element`-kolom worden gemeld.

    `src` mag een MAP met CSV's of één CSV-bestand zijn.

    Geeft een dict terug (zelfde vorm als de andere 'X zonder Y'-controles, zodat
    ot_html._c_missing hem kan renderen):
      {
        "total":   aantal gecontroleerde objecten,
        "ok":      aantal met een gevulde element-kolom,
        "missing": [ {name, file, row} ],
      }
    """
    empty = {"total": 0, "ok": 0, "missing": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    total = 0
    ok = 0
    missing: list[dict] = []
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers or element_col not in headers:
            continue
        ni = headers.index(name_col)
        ei = headers.index(element_col)
        fn = os.path.basename(path)
        for i, r in enumerate(rows):
            name = (r[ni] if ni < len(r) else "").strip()
            if not name:
                continue
            total += 1
            element = (r[ei] if ei < len(r) else "").strip()
            tokens = [t.strip() for t in element.split("/") if t.strip()]
            if tokens:
                ok += 1
            else:
                missing.append({"name": name, "file": fn, "row": i + 2})

    missing.sort(key=lambda d: (d["file"], d["name"].casefold()))
    return {"total": total, "ok": ok, "missing": missing}


def check_arcering_verklaring(src: str, name_col: str = "arcering",
                              verklaring_col: str = "vrkl_lang") -> dict:
    """Controleer of elke arcering een (lange) verklaring heeft.

    De arceringentabel bevat een kolom `vrkl_lang` (verklaring lang) die de
    tekst voor de legenda/verklaring bevat. Elke arcering moet die gevuld
    hebben; regels met een lege `vrkl_lang` worden gemeld.

    `src` mag een MAP met CSV's of één CSV-bestand zijn.

    Geeft een dict terug:
      {
        "total":   aantal gecontroleerde arceringen,
        "ok":      aantal met een gevulde verklaring,
        "missing": [ {name, file, row} ],   # zonder verklaring
      }
    """
    empty = {"total": 0, "ok": 0, "missing": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    total = 0
    ok = 0
    missing: list[dict] = []
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers or verklaring_col not in headers:
            continue
        ni = headers.index(name_col)
        vi = headers.index(verklaring_col)
        fn = os.path.basename(path)
        for i, r in enumerate(rows):
            name = (r[ni] if ni < len(r) else "").strip()
            if not name:
                continue
            total += 1
            vl = (r[vi] if vi < len(r) else "").strip()
            if vl:
                ok += 1
            else:
                missing.append({"name": name, "file": fn, "row": i + 2})

    missing.sort(key=lambda d: (d["file"], d["name"].casefold()))
    return {"total": total, "ok": ok, "missing": missing}


def check_arcering_name_length(src: str, name_col: str = "arcering",
                               max_len: int = 31) -> dict:
    """Controleer of arceringnamen niet langer zijn dan `max_len` tekens.

    Arceringnamen mogen maximaal 31 tekens hebben. Namen die langer zijn worden
    gemeld met hun lengte. `src` mag een MAP met CSV's of één CSV-bestand zijn.

    Geeft een dict terug:
      {
        "total":   aantal gecontroleerde arceringen,
        "ok":      aantal met een toegestane lengte,
        "max_len": de gehanteerde maximale lengte,
        "toolong": [ {name, file, row, length} ],   # te lang
      }
    """
    empty = {"total": 0, "ok": 0, "max_len": max_len, "toolong": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    total = 0
    ok = 0
    toolong: list[dict] = []
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers:
            continue
        ni = headers.index(name_col)
        fn = os.path.basename(path)
        for i, r in enumerate(rows):
            name = (r[ni] if ni < len(r) else "").strip()
            if not name:
                continue
            total += 1
            if len(name) <= max_len:
                ok += 1
            else:
                toolong.append({"name": name, "file": fn, "row": i + 2,
                                "length": len(name)})

    toolong.sort(key=lambda d: (d["file"], d["name"].casefold()))
    return {"total": total, "ok": ok, "max_len": max_len, "toolong": toolong}


def check_arcering_vrkl_kort_single(src: str, name_col: str = "arcering",
                                    col: str = "vrkl_kort") -> dict:
    """Controleer dat `vrkl_kort` één aaneengesloten tekst is (geen spaties).

    De korte verklaring (`vrkl_kort`) moet uit één woord/aaneengesloten tekst
    bestaan — een spatie erin is niet toegestaan. Alleen gevulde cellen worden
    gecontroleerd; een lege `vrkl_kort` telt niet als overtreding.

    `src` mag een MAP met CSV's of één CSV-bestand zijn.

    Geeft een dict terug:
      {
        "total":      aantal gecontroleerde arceringen (met gevulde vrkl_kort),
        "ok":         aantal zonder spatie,
        "violations": [ {name, file, row, value} ],   # met spatie
      }
    """
    empty = {"total": 0, "ok": 0, "violations": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    total = 0
    ok = 0
    violations: list[dict] = []
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers or col not in headers:
            continue
        ni = headers.index(name_col)
        vi = headers.index(col)
        fn = os.path.basename(path)
        for i, r in enumerate(rows):
            name = (r[ni] if ni < len(r) else "").strip()
            val = (r[vi] if vi < len(r) else "").strip()
            if not val:
                continue
            total += 1
            if " " in val:
                violations.append({"name": name, "file": fn, "row": i + 2,
                                   "value": val,
                                   "hoofdgroep": hoofdgroep_from_coded_name(name)})
            else:
                ok += 1

    violations.sort(key=lambda d: (d["file"], d["name"].casefold()))
    return {"total": total, "ok": ok, "violations": violations}


def check_lijntype_autocaddef(src: str, name_col: str = "omschrijving",
                              def_col: str = "autocaddef",
                              exclude_names=()) -> dict:
    """Controleer of elk lijntype een AutoCAD-definitie heeft.

    De lijntypetabel bevat een kolom `autocaddef` met de AutoCAD-definitiestring
    (bijv. `A,4,-.8,.8,-.8`). Elk lijntype moet die gevuld hebben; regels met
    een lege `autocaddef` worden gemeld.

    `exclude_names` : namen die worden overgeslagen — de generieke lijnen
    CONTINUOUS/V-CONTINUOUS-SO komen uit een andere publicatie en hebben bewust
    geen definitiestring (CONTINUOUS is een ingebouwde AutoCAD-lijn).

    `src` mag een MAP met CSV's of één CSV-bestand zijn.

    Geeft een dict terug:
      {
        "total":   aantal gecontroleerde lijntypes (exclusief overgeslagen),
        "ok":      aantal met een gevulde autocaddef,
        "missing": [ {name, file, row} ],   # zonder autocaddef
      }
    """
    empty = {"total": 0, "ok": 0, "missing": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    skip = {(n or "").strip().upper() for n in exclude_names}
    total = 0
    ok = 0
    missing: list[dict] = []
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers or def_col not in headers:
            continue
        ni = headers.index(name_col)
        di = headers.index(def_col)
        fn = os.path.basename(path)
        for i, r in enumerate(rows):
            name = (r[ni] if ni < len(r) else "").strip()
            if not name or name.upper() in skip:
                continue
            total += 1
            ad = (r[di] if di < len(r) else "").strip()
            if ad:
                ok += 1
            else:
                missing.append({"name": name, "file": fn, "row": i + 2})

    missing.sort(key=lambda d: (d["file"], d["name"].casefold()))
    return {"total": total, "ok": ok, "missing": missing}


# Vervallen lijntypes (fase = 'V', naam begint met 'V-') kregen bij de transitie
# een 'scrap' met een VERWIJDEREN2-shape uit NLCS.shx op schaal 0.5. In de
# autocaddef staat dan een segment als '[VERWIJDEREN2,NLCS.SHX,s=0.5]' (soms met
# extra x=- en/of y=-offset). De juiste schaal is s=0.5. Een horizontale x=-offset
# is prima (zorgt voor een fraaie uitlijning op de lijn); een verticale y=-offset
# is ongewenst want dan staan de scraps niet meer gecentreerd op de lijn.
_RE_VERWIJDEREN2 = re.compile(r"\[\s*VERWIJDEREN2\b([^\]]*)\]", re.IGNORECASE)
# VERWIJDEREN1 is FOUT (moet VERWIJDEREN2 zijn); en elke VERWIJDEREN-scrap mag
# alléén bij een vervallen lijntype (fase V) voorkomen.
_RE_VERWIJDEREN1 = re.compile(r"\[\s*VERWIJDEREN1\b", re.IGNORECASE)
_RE_VERWIJDEREN_ANY = re.compile(r"\[\s*VERWIJDEREN\d*\b", re.IGNORECASE)
_RE_SCALE = re.compile(r"\bs\s*=\s*([0-9]*\.?[0-9]+)", re.IGNORECASE)
_RE_YOFFSET = re.compile(r"\by\s*=\s*(-?[0-9]*\.?[0-9]+)", re.IGNORECASE)


def check_verwijderen_scale(src: str, name_col: str = "omschrijving",
                            def_col: str = "autocaddef", fase_col: str = "fase",
                            expected: float = 0.5,
                            exceptions=None, hg_exceptions=None,
                            hg_col: str = "hoofdgroep") -> dict:
    """Controleer de VERWIJDEREN-scrap op (vervallen) lijntypes.

    Bij de transitie kregen alle vervallen lijntypes (kolom `fase` = 'V', naam
    begint met 'V-') een VERWIJDEREN2-shape uit NLCS.shx toegevoegd aan hun
    AutoCAD-definitie, met dezelfde afmetingen: de juiste eigenschap is
    `[VERWIJDEREN2,NLCS.shx,s=0.5]`.

    Twee soorten bevindingen:
      FOUTEN (`errors`):
        - VERWIJDEREN1 wordt gebruikt — dat is FOUT, het moet VERWIJDEREN2 zijn;
        - een VERWIJDEREN-scrap komt voor op een NIET-vervallen lijntype
          (fase ≠ V) — een VERWIJDEREN mag alléén bij fase V.
      WAARSCHUWINGEN (`warnings`, alleen voor vervallen lijntypes): de `s=`-waarde
        in het `[VERWIJDEREN2,…]`-segment is niet 0.5, er staat een verticale
        `y=`-verschuiving in, of er is helemaal geen VERWIJDEREN2. Een horizontale
        `x=`-offset is prima en blijft ongemoeid; een `y=`-offset ≠ 0 is ongewenst
        omdat de scraps dan niet gecentreerd op de lijn staan.

    Twee soorten uitzonderingen (allebei hoofdletter-ongevoelig, volledig
    overgeslagen — niet op schaal én niet op y-offset):
      - `exceptions`: lijntype-namen (kolom `name_col`) met een BEWUST afwijkende
        VERWIJDEREN2-opzet. Standaard `{"V-GR-PLANTSOEN-SO"}` (eigen schaal/offset).
      - `hg_exceptions`: hele HOOFDGROEPEN (kolom `hg_col`, val terug op de
        code uit de bestandsnaam) die niet aan deze controle onderhevig zijn.
        Standaard leeg — IS/ES/SB horen NIET hier thuis maar bij de
        lt_v-controle (`check_lt_v_vervallen`); de schaalcontrole geldt voor al
        hun vervallen lijntypes.

    `src` mag een MAP met CSV's of één CSV-bestand zijn.

    Geeft een dict terug (zelfde vorm als de andere 'X zonder Y'-controles, plus
    per melding het gevonden probleem-veld, zodat ot_html het kan tonen):
      {
        "total":     aantal beoordeelde lijntypes (vervallen, excl. uitzonderingen,
                     plus niet-vervallen die tóch een VERWIJDEREN bevatten),
        "ok":         aantal zonder fout én zonder waarschuwing,
        "expected":   de verwachte schaal (0.5),
        "exempt":     aantal overgeslagen uitzonderingen (naam + hoofdgroep),
        "exceptions": de gehanteerde lijntype-uitzonderingsnamen (gesorteerd),
        "hg_exceptions": de gehanteerde hoofdgroep-uitzonderingen (gesorteerd),
        "errors":    [ {name, file, row, found} ],  # FOUT (VERWIJDEREN1 / buiten V)
        "warnings":  [ {name, file, row, found} ],  # afwijkende s= / y= / geen VW2
        "missing":   errors + warnings (terugval voor oudere consumers),
      }
      `found` beschrijft het probleem: 'VERWIJDEREN1 (moet VERWIJDEREN2 zijn)',
      'VERWIJDEREN mag alleen bij fase V', de afwijkende schaal ('s=0.6'), een
      verticale offset ('y=0.3'), of '(geen VERWIJDEREN2)' / '(geen s=)'.
    """
    exc = {e.strip().upper() for e in
           (exceptions if exceptions is not None else ("V-GR-PLANTSOEN-SO",))
           if e and e.strip()}
    hgexc = {e.strip().upper() for e in
             (hg_exceptions if hg_exceptions is not None else ())
             if e and e.strip()}
    empty = {"total": 0, "ok": 0, "expected": expected, "exempt": 0,
             "exceptions": sorted(exc), "hg_exceptions": sorted(hgexc),
             "missing": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    total = 0
    ok = 0
    exempt = 0
    errors: list[dict] = []     # FOUTEN: VERWIJDEREN1 of VERWIJDEREN buiten fase V
    warnings: list[dict] = []   # WAARSCHUWINGEN: afwijkende s= / y-offset / geen VW2
    for path in paths:
        headers, rows = read_table(path)
        if def_col not in headers or fase_col not in headers:
            continue
        di = headers.index(def_col)
        fi = headers.index(fase_col)
        ni = headers.index(name_col) if name_col in headers else -1
        hi = headers.index(hg_col) if hg_col in headers else -1
        fn = os.path.basename(path)
        # Hoofdgroep uit de bestandsnaam als terugval wanneer de hoofdgroep-kolom
        # ontbreekt of leeg is (robuust voor beide naamconventies).
        fn_hg = hoofdgroep_code(fn)
        for i, r in enumerate(rows):
            fase = (r[fi] if fi < len(r) else "").strip().upper()
            name = (r[ni] if 0 <= ni < len(r) else "").strip()
            ad = (r[di] if di < len(r) else "")
            fase_v = (fase == "V")
            has_v1 = bool(_RE_VERWIJDEREN1.search(ad))
            has_any = bool(_RE_VERWIJDEREN_ANY.search(ad))
            # Buiten scope: geen vervallen lijntype én geen VERWIJDEREN-scrap.
            if not fase_v and not has_any:
                continue
            row_hg = (r[hi] if 0 <= hi < len(r) else "").strip().upper() or fn_hg

            err_problems: list[str] = []
            warn_problems: list[str] = []
            # FOUT 1: VERWIJDEREN1 is fout — moet VERWIJDEREN2 zijn.
            if has_v1:
                err_problems.append("VERWIJDEREN1 (moet VERWIJDEREN2 zijn)")
            # FOUT 2: een VERWIJDEREN-scrap mag alleen bij een vervallen lijntype.
            if has_any and not fase_v:
                err_problems.append("VERWIJDEREN mag alleen bij fase V")

            # WAARSCHUWING (schaal/opzet): alleen voor vervallen lijntypes, met de
            # bewuste uitzonderingen (per naam / per hoofdgroep).
            exempted = fase_v and (name.upper() in exc or row_hg in hgexc)
            if fase_v and not exempted:
                m = _RE_VERWIJDEREN2.search(ad)
                if not m:
                    if not has_v1:   # geen VW2 én geen VW1 op een vervallen lijntype
                        warn_problems.append("(geen VERWIJDEREN2)")
                else:
                    inner = m.group(1)
                    sm = _RE_SCALE.search(inner)
                    if not sm:
                        warn_problems.append("(geen s=)")
                    elif float(sm.group(1)) != expected:
                        warn_problems.append(f"s={sm.group(1)}")
                    ym = _RE_YOFFSET.search(inner)
                    if ym:
                        try:
                            yv = float(ym.group(1))
                        except ValueError:
                            yv = 0.0
                        if yv != 0:
                            warn_problems.append(f"y={ym.group(1)}")

            if exempted and not err_problems:
                exempt += 1
                continue
            total += 1
            if err_problems:
                errors.append({"name": name, "file": fn, "row": i + 2,
                               "found": " · ".join(err_problems)})
            elif warn_problems:
                warnings.append({"name": name, "file": fn, "row": i + 2,
                                 "found": " · ".join(warn_problems)})
            else:
                ok += 1

    errors.sort(key=lambda d: (d["file"], d["name"].casefold()))
    warnings.sort(key=lambda d: (d["file"], d["name"].casefold()))
    return {"total": total, "ok": ok, "expected": expected, "exempt": exempt,
            "exceptions": sorted(exc), "hg_exceptions": sorted(hgexc),
            "errors": errors, "warnings": warnings,
            "missing": errors + warnings}


# --- Lijnstijl-inhoud (autocaddef-syntax + tekststijl) ----------------------
# Canonieke schrijfwijze binnen een autocaddef: shape-bestanden in HOOFDLETTERS
# (NLCS.SHX), de transform-sleutels in HOOFDLETTERS (S/R/A/U/X/Y), de tekststijl
# 'standard' (kleine letters) en gewone, niet-escapete quotes rond de tekst
# ("WMB"). Alleen 'standard' is als tekststijl toegestaan; andere stijlen
# (bv. NLCS-ISO) zijn FOUT.
_LS_VALID_KEYS = {"S", "R", "A", "U", "X", "Y"}


def _ls_split_top(s: str) -> list:
    """Split een autocaddef op top-level komma's; respecteer [..]-segmenten en
    quotes (ook backslash-escaped \\")."""
    out, buf, depth, inq, i = [], "", 0, False, 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            buf += s[i:i + 2]; i += 2; continue
        if c == '"':
            inq = not inq; buf += c; i += 1; continue
        if not inq:
            if c == "[":
                depth += 1; buf += c; i += 1; continue
            if c == "]":
                depth -= 1; buf += c; i += 1; continue
            if c == "," and depth == 0:
                out.append(buf); buf = ""; i += 1; continue
        buf += c; i += 1
    out.append(buf)
    return out


def _ls_split_inner(s: str) -> list:
    """Split de binnenkant van een [..]-segment op komma's; respecteer quotes."""
    out, buf, inq, i = [], "", False, 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            buf += s[i:i + 2]; i += 2; continue
        if c == '"':
            inq = not inq; buf += c; i += 1; continue
        if c == "," and not inq:
            out.append(buf); buf = ""; i += 1; continue
        buf += c; i += 1
    out.append(buf)
    return out


def _ls_is_number(tok: str) -> bool:
    try:
        float((tok or "").strip())
        return True
    except (TypeError, ValueError):
        return False


def _ls_dedup(xs: list) -> list:
    seen, out = set(), []
    for x in xs:
        if x not in seen:
            seen.add(x); out.append(x)
    return out


def check_lijnstijl_inhoud(src: str, name_col: str = "omschrijving",
                           def_col: str = "autocaddef",
                           exclude_names=()) -> dict:
    """Controleer de INHOUD van de AutoCAD-lijnstijldefinitie (autocaddef).

    Per lijntype wordt de definitiestring ontleed in top-level tokens (de
    alignment 'A', de streep/gat-lengtes en de [..]-segmenten) en elk
    [..]-segment in zijn elementen (tekst/shape, stijl/bestand, transforms).

    FOUTEN (`errors`):
      - de tekststijl in een tekstsegment is niet 'standard' (alleen 'standard'
        is toegestaan; bv. 'NLCS-ISO');
      - C1: de definitie begint niet met 'A';
      - C2: de blokhaken [ ] zijn niet gebalanceerd;
      - C3: een [..]-segment heeft geen 2e element (stijl/shape-bestand ontbreekt);
      - C4: een shape-segment verwijst naar een bestand dat niet op '.shx' eindigt;
      - C6: een streep/gat-lengte of een transform-waarde (S=/R=/A=/X=/Y=) is niet
        numeriek, of U= is niet 0/1.

    WAARSCHUWINGEN (`warnings`, tellen niet als fout):
      - hoofdletter-inconsistentie t.o.v. de canonieke schrijfwijze (shape-bestand
        NLCS.SHX in hoofdletters, transform-sleutels S/R/A/U/X/Y in hoofdletters,
        tekststijl 'standard' in kleine letters);
      - de tekst staat tussen backslash-escapete quotes (\\"..\\") i.p.v. gewone
        quotes ("..");
      - C5: een onbekende transform-sleutel (geen van S/R/A/U/X/Y);
      - C7: een lege autocaddef (behalve de overgeslagen CONTINUOUS-lijnen).

    `exclude_names`: namen die worden overgeslagen (CONTINUOUS/V-CONTINUOUS-SO).
    `src` mag een MAP met CSV's of één CSV-bestand zijn.

    Geeft een dict terug: {total, ok, errors[...], warnings[...], missing=err+warn}
    met per melding {name, file, row, found, hoofdgroep}.
    """
    empty = {"total": 0, "ok": 0, "errors": [], "warnings": [], "missing": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    skip = {(n or "").strip().upper() for n in exclude_names}
    total = ok = 0
    errors: list = []
    warnings: list = []
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers or def_col not in headers:
            continue
        ni = headers.index(name_col)
        di = headers.index(def_col)
        fn = os.path.basename(path)
        fn_hg = hoofdgroep_code(fn)
        for i, r in enumerate(rows):
            name = (r[ni] if ni < len(r) else "").strip()
            if not name or name.upper() in skip:
                continue
            ad = (r[di] if di < len(r) else "").strip()
            total += 1
            hg = hoofdgroep_from_coded_name(name) or fn_hg
            errs: list = []
            warns: list = []

            # C7: lege definitie (CONTINUOUS is al overgeslagen) -> waarschuwing
            if not ad:
                warnings.append({"name": name, "file": fn, "row": i + 2,
                                 "found": "lege autocaddef", "hoofdgroep": hg})
                continue

            # C2: gebalanceerde haken
            if ad.count("[") != ad.count("]"):
                errs.append("ongebalanceerde [ ]")

            toks = _ls_split_top(ad)
            # C1: begint met 'A'
            if not toks or toks[0].strip().upper() != "A":
                errs.append("begint niet met 'A'")

            for t in toks[1:]:
                t = t.strip()
                if not t:
                    continue
                if t.startswith("["):
                    inner = t[1:-1] if t.endswith("]") else t[1:]
                    els = _ls_split_inner(inner)
                    # C3: >= 2 niet-lege elementen
                    if len([e for e in els if e.strip()]) < 2:
                        errs.append("segment zonder 2e element")
                        continue
                    first = els[0].strip()
                    second = els[1].strip()
                    is_text = first.lstrip("\\").startswith('"')
                    if is_text:
                        # quote-stijl (backslash-escaped i.p.v. gewoon)
                        if '\\"' in els[0] or '\\"' in els[1]:
                            warns.append("escaped quotes")
                        # tekststijl: alleen 'standard'
                        if second.lower() != "standard":
                            errs.append(f"tekststijl '{second}' (alleen "
                                        "'standard')")
                        elif second != "standard":
                            warns.append(f"tekststijl-casing '{second}'")
                    else:
                        # shape-segment: C4 (.shx) + hoofdletter-casing
                        if not second.lower().endswith(".shx"):
                            errs.append(f"shape-bestand '{second}' niet .shx")
                        elif second != second.upper():
                            warns.append(f"shape-casing '{second}'")
                    # transforms (vanaf element 3)
                    for e in els[2:]:
                        e = e.strip()
                        if not e:
                            continue
                        m = re.match(r"([A-Za-z]+)\s*=\s*(.*)$", e)
                        if not m:
                            warns.append(f"onbekende transform '{e}'")
                            continue
                        k, v = m.group(1), m.group(2).strip()
                        if k.upper() not in _LS_VALID_KEYS:
                            warns.append(f"onbekende transform-sleutel '{k}'")
                            continue
                        if k != k.upper():
                            warns.append("sleutel-casing (kleine letter)")
                        # C6: numeriek; U= moet 0/1
                        if not _ls_is_number(v):
                            errs.append(f"{k}= niet numeriek ('{v}')")
                        elif k.upper() == "U" and float(v) not in (0.0, 1.0):
                            errs.append(f"U={v} (moet 0 of 1)")
                else:
                    # streep/gat-lengte: C6 numeriek
                    if not _ls_is_number(t):
                        errs.append(f"lengte niet numeriek ('{t}')")

            errs = _ls_dedup(errs)
            warns = _ls_dedup(warns)
            if errs:
                errors.append({"name": name, "file": fn, "row": i + 2,
                               "found": " · ".join(errs), "hoofdgroep": hg})
            elif warns:
                warnings.append({"name": name, "file": fn, "row": i + 2,
                                 "found": " · ".join(warns), "hoofdgroep": hg})
            else:
                ok += 1

    errors.sort(key=lambda d: (d["file"], d["name"].casefold()))
    warnings.sort(key=lambda d: (d["file"], d["name"].casefold()))
    return {"total": total, "ok": ok, "errors": errors, "warnings": warnings,
            "missing": errors + warnings}


# lt_v-WAARDEN die bewust zijn toegestaan ook al beginnen ze niet met 'V-':
# BC-SLOOPLIJN-SO (sloop-lijntype) en VH-MATERIAALGRENS-SO (de materiaalgrens in
# hoofdgroep VH heeft als vervallen lijntype het gewone VH-MATERIAALGRENS-SO).
LT_V_VALUE_EXCEPTIONS = ("BC-SLOOPLIJN-SO", "VH-MATERIAALGRENS-SO")

# Objecten (kolom `object`) die BEWUST een vervallen lijntype CONTINUOUS
# (zonder 'V-'-prefix) mogen hebben, inclusief al hun onderliggende objecten:
# de kolom `object` staat bij elke onderliggende rij (subobject/element) op de
# naam van het bovenliggende object, dus matchen op `object` dekt "… en
# onderliggende objecten" automatisch. FASE1..FASE7 zijn de OG-fase-objecten;
# WEG en ZONE zijn OG-objecten (incl. onderliggende) die bewust CONTINUOUS houden.
LT_V_OBJECT_EXCEPTIONS = ("TERREIN", "BEBOUWING", "WATER", "GREPPEL", "BAGGERVAK",
                          "FASE1", "FASE2", "FASE3", "FASE4", "FASE5", "FASE6",
                          "FASE7", "WEG", "ZONE")

# Objecten die BEWUST CONTINUOUS als vervallen lijntype mogen hebben maar die
# alléén op naam (kolom `omschrijving`) te herkennen zijn — een subobject-tak,
# niet een heel `object`. Een rij is uitgezonderd als zijn omschrijving exact
# gelijk is aan zo'n waarde of ermee begint gevolgd door een scheidingsteken
# ('_' of '-'), zodat de tak én al zijn onderliggende objecten worden gedekt.
LT_V_NAME_PREFIX_EXCEPTIONS = ("HYDRAULIEKVORM_SCHEMA", "PNEUMATIEKVORM_SCHEMA")

# Losse objecten die BEWUST geen vervallen lijntype hoeven te hebben, herkend op
# hun EXACTE naam (kolom `omschrijving`) — nodig wanneer het `object` (bijv.
# GRENS) gedeeld wordt met andere objecten die wél een 'V-'-lt_v horen te hebben,
# zodat alleen deze specifieke objecten worden overgeslagen.
LT_V_NAME_EXCEPTIONS = ("GRENS_VLAKAFSLUITER", "GRENS_WIJK")


def ltv_is_bad(value: str, prefix: str = "V-") -> bool:
    """True als een `lt_v`-waarde gevuld is maar NIET met `prefix` ('V-') begint.

    Puur op de kolomwaarde (geen hoofdgroep-/object-uitzonderingen); een lege
    waarde is niet 'bad' (niet elk object heeft een vervallen lijntype). Gebruikt
    door de lt_v-variant van de objectenboom om zulke objecten te markeren."""
    v = (value or "").strip()
    return bool(v) and not v.upper().startswith(prefix.upper())


def check_lt_v_vervallen(src: str, name_col: str = "omschrijving",
                         lt_col: str = "lt_v", prefix: str = "V-",
                         exceptions=None, hg_exceptions=None,
                         object_exceptions=None, name_prefix_exceptions=None,
                         name_exceptions=None,
                         hg_col: str = "hoofdgroep",
                         object_col: str = "object") -> dict:
    """Controleer of de lijntype-verwijzing voor de VERVALLEN fase (kolom `lt_v`)
    in de objectentabel naar een vervallen lijntype wijst.

    Vervallen lijntypes heten in NLCS altijd met een 'V-'-prefix. In de
    objectentabel hoort de kolom `lt_v` (het lijntype voor de vervallen situatie)
    dus een naam te bevatten die met 'V-' begint. Een GEVULDE `lt_v`-waarde die
    NIET met 'V-' begint is verdacht — waarschijnlijk staat er per ongeluk een
    bestaand/nieuw lijntype in. Dit is een WAARSCHUWING, geen fout.

    Drie soorten uitzonderingen (alle hoofdletter-ongevoelig, volledig
    overgeslagen — tellen niet als waarschuwing en worden samen als `exempt`
    geteld):
      - `exceptions`: `lt_v`-WAARDEN die bewust zijn toegestaan ook al beginnen ze
        niet met 'V-' (bijv. een sloop-lijntype of de VH-materiaalgrens).
        Standaard `LT_V_VALUE_EXCEPTIONS` ({"BC-SLOOPLIJN-SO",
        "VH-MATERIAALGRENS-SO"}).
      - `hg_exceptions`: hele HOOFDGROEPEN (kolom `hg_col`, val terug op de code
        uit de bestandsnaam) waarvan de vervallen lijntypes geen 'V-'-naam hoeven
        te hebben. Standaard `{"IS", "ES", "SB"}`.
      - `object_exceptions`: OBJECTEN (kolom `object_col`, standaard `object`) die
        bewust CONTINUOUS als vervallen lijntype mogen hebben — inclusief al hun
        onderliggende objecten, want de `object`-kolom staat bij subobject-/
        element-rijen op de naam van het bovenliggende object. Standaard
        `LT_V_OBJECT_EXCEPTIONS` (terrein, bebouwing, water, greppel, baggervak en
        de OG-fase-objecten Fase1 t/m Fase7). Spaties in de objectnaam worden
        genegeerd bij het vergelijken ('FASE 1' == 'FASE1').
      - `name_prefix_exceptions`: subobject-TAKKEN, herkend op de naam (kolom
        `name_col`): een rij is uitgezonderd als zijn naam exact gelijk is aan de
        waarde of ermee begint gevolgd door '_' of '-' (dus de tak én al zijn
        onderliggende objecten). Standaard `LT_V_NAME_PREFIX_EXCEPTIONS`
        (HYDRAULIEKVORM_SCHEMA en PNEUMATIEKVORM_SCHEMA).
      - `name_exceptions`: losse OBJECTEN, herkend op hun EXACTE naam (kolom
        `name_col`) — nodig wanneer het `object` gedeeld is met objecten die wél
        een 'V-'-lt_v horen te hebben (bijv. object GRENS). Standaard
        `LT_V_NAME_EXCEPTIONS` (GRENS_VLAKAFSLUITER en GRENS_WIJK).

    Lege `lt_v`-waarden worden overgeslagen (niet elk object heeft een vervallen
    visualisatie). `src` mag een MAP met CSV's of één CSV-bestand zijn.

    Geeft terug (zelfde vorm als de andere waarschuwings-controles):
      {
        "total":      aantal objecten met een gevulde lt_v (excl. uitzonderingen),
        "ok":         aantal waarvan lt_v met 'V-' begint,
        "prefix":     de verwachte prefix ('V-'),
        "exempt":     aantal overgeslagen uitzonderingen (waarde + hoofdgroep +
                      object + naam-tak),
        "exceptions": de gehanteerde lt_v-waarde-uitzonderingen (gesorteerd),
        "hg_exceptions": de gehanteerde hoofdgroep-uitzonderingen (gesorteerd),
        "object_exceptions": de gehanteerde object-uitzonderingen (gesorteerd),
        "name_prefix_exceptions": de gehanteerde naam-tak-uitzonderingen (gesorteerd),
        "name_exceptions": de gehanteerde exacte-naam-uitzonderingen (gesorteerd),
        "missing":    [ {name, file, row, found} ],  # lt_v-waarde zonder 'V-'
      }
    """
    exc = {e.strip().upper() for e in
           (exceptions if exceptions is not None else LT_V_VALUE_EXCEPTIONS)
           if e and e.strip()}
    hgexc = {e.strip().upper() for e in
             (hg_exceptions if hg_exceptions is not None else ("IS", "ES", "SB"))
             if e and e.strip()}
    objexc = {e.strip().upper().replace(" ", "") for e in
              (object_exceptions if object_exceptions is not None
               else LT_V_OBJECT_EXCEPTIONS)
              if e and e.strip()}
    npexc = {e.strip().upper() for e in
             (name_prefix_exceptions if name_prefix_exceptions is not None
              else LT_V_NAME_PREFIX_EXCEPTIONS)
             if e and e.strip()}
    nexc = {e.strip().upper() for e in
            (name_exceptions if name_exceptions is not None
             else LT_V_NAME_EXCEPTIONS)
            if e and e.strip()}
    empty = {"total": 0, "ok": 0, "prefix": prefix, "exempt": 0,
             "exceptions": sorted(exc), "hg_exceptions": sorted(hgexc),
             "object_exceptions": sorted(objexc),
             "name_prefix_exceptions": sorted(npexc),
             "name_exceptions": sorted(nexc), "missing": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    pref = prefix.upper()
    total = 0
    ok = 0
    exempt = 0
    missing: list[dict] = []
    for path in paths:
        headers, rows = read_table(path)
        if lt_col not in headers:
            continue
        li = headers.index(lt_col)
        ni = headers.index(name_col) if name_col in headers else -1
        hi = headers.index(hg_col) if hg_col in headers else -1
        oi = headers.index(object_col) if object_col in headers else -1
        fn = os.path.basename(path)
        # Hoofdgroep uit de bestandsnaam ('objecten-5-2-IS.csv' -> 'IS') als
        # terugval wanneer de hoofdgroep-kolom ontbreekt of leeg is.
        fn_hg = os.path.splitext(fn)[0].split("-")[-1].strip().upper()
        for i, r in enumerate(rows):
            val = (r[li] if li < len(r) else "").strip()
            if not val:
                continue
            name = (r[ni] if 0 <= ni < len(r) else "").strip()
            nu = name.upper()
            row_hg = (r[hi] if 0 <= hi < len(r) else "").strip().upper() or fn_hg
            row_obj = (r[oi] if 0 <= oi < len(r) else "").strip().upper().replace(" ", "")
            # naam-tak: exact of gevolgd door een scheidingsteken ('_'/'-'), zodat
            # de tak én al zijn onderliggende objecten meetellen.
            name_hit = any(nu == p or nu.startswith(p + "_") or nu.startswith(p + "-")
                           for p in npexc)
            # Uitzondering: bewust toegestane lt_v-waarde (sloop-lijntype), hele
            # hoofdgroep (IS/ES/SB), object dat CONTINUOUS mag hebben (terrein/
            # bebouwing/water/greppel/baggervak/fase + onderliggende objecten),
            # een naam-tak (HYDRAULIEKVORM_SCHEMA/PNEUMATIEKVORM_SCHEMA + onder-
            # liggende) of een los object op exacte naam (GRENS_VLAKAFSLUITER/
            # GRENS_WIJK) → volledig overslaan, telt niet als waarschuwing.
            if (val.upper() in exc or row_hg in hgexc or row_obj in objexc
                    or name_hit or nu in nexc):
                exempt += 1
                continue
            total += 1
            if val.upper().startswith(pref):
                ok += 1
            else:
                missing.append({"name": name, "file": fn, "row": i + 2,
                                "found": val})

    missing.sort(key=lambda d: (d["file"], d["name"].casefold()))
    return {"total": total, "ok": ok, "prefix": prefix, "exempt": exempt,
            "exceptions": sorted(exc), "hg_exceptions": sorted(hgexc),
            "object_exceptions": sorted(objexc),
            "name_prefix_exceptions": sorted(npexc),
            "name_exceptions": sorted(nexc), "missing": missing}


def check_lt_v_misplaatst(src: str, prefix: str = "V-",
                          lt_cols=("lt_b", "lt_n", "lt_t"),
                          name_col: str = "omschrijving") -> dict:
    """Controleer dat een 'V-'-lijntype ALLEEN in de kolom lt_v voorkomt.

    Vervallen lijntypes heten in NLCS met een 'V-'-prefix en horen uitsluitend
    in de kolom `lt_v` (de vervallen fase) te staan. Een waarde die met 'V-'
    begint in `lt_b`, `lt_n` of `lt_t` is dus fout: daar hoort het lijntype van
    respectievelijk de begin-, nieuwe- of tijdelijke fase te staan, niet het
    vervallen lijntype.

    `src` mag een MAP met CSV's of één CSV-bestand zijn. Lege cellen worden
    overgeslagen; de kolom `lt_v` wordt niet gecontroleerd (daar mag 'V-' juist
    wel). Een bestand zonder één van de gecontroleerde kolommen wordt
    overgeslagen.

    Geeft terug:
      {
        "total":   aantal gevulde lt_b/lt_n/lt_t-waarden dat is gecontroleerd,
        "ok":      aantal daarvan dat NIET met 'V-' begint,
        "prefix":  de verboden prefix ('V-'),
        "columns": de gecontroleerde kolommen (kleine letters),
        "bad":     [ {name, file, row, column, found} ],  # 'V-' buiten lt_v
      }
    """
    cols = [c.strip().lower() for c in lt_cols if c and c.strip()]
    empty = {"total": 0, "ok": 0, "prefix": prefix, "columns": cols, "bad": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    pref = prefix.upper()
    total = 0
    ok = 0
    bad: list[dict] = []
    for path in paths:
        headers, rows = read_table(path)
        idx = [(c, headers.index(c)) for c in cols if c in headers]
        if not idx:
            continue
        ni = headers.index(name_col) if name_col in headers else -1
        fn = os.path.basename(path)
        for i, r in enumerate(rows):
            name = (r[ni] if 0 <= ni < len(r) else "").strip()
            for col, ci in idx:
                val = (r[ci] if ci < len(r) else "").strip()
                if not val:
                    continue
                total += 1
                if val.upper().startswith(pref):
                    bad.append({"name": name, "file": fn, "row": i + 2,
                                "column": col, "found": val})
                else:
                    ok += 1

    bad.sort(key=lambda d: (d["file"], d["name"].casefold(), d["column"]))
    return {"total": total, "ok": ok, "prefix": prefix,
            "columns": cols, "bad": bad}


def check_verboden_kleur(src: str, name_col: str = "omschrijving",
                         kl_prefix: str = "kl", forbidden=("50",)) -> dict:
    """Controleer dat verboden kleur(nummers) niet meer in de objectentabel staan.

    Scant alle KLEUR-kolommen (naam begint met `kl_prefix`, standaard 'kl' — de
    kl_*-kolommen van de vier fasen) en meldt elke cel waarvan de waarde exact een
    van de `forbidden` kleurnummers is (standaard '50', die niet meer gebruikt mag
    worden). Lege cellen en andere kleurwaarden worden overgeslagen.

    `src` mag een MAP met CSV's of één CSV-bestand zijn. Dit is een FOUT (telt mee
    in het publicatie-overzicht).

    Geeft terug:
      {
        "total":     aantal gecontroleerde (gevulde) kleur-cellen,
        "ok":        aantal daarvan zonder verboden kleur,
        "forbidden": de verboden kleurwaarden (gesorteerd),
        "columns":   de gecontroleerde kleur-kolommen,
        "bad":       [ {name, file, row, column, found} ],  # verboden kleur
      }
    """
    fb = {str(v).strip().upper() for v in (forbidden or ()) if str(v).strip()}
    pref = (kl_prefix or "kl").lower()
    empty = {"total": 0, "ok": 0, "forbidden": sorted(fb),
             "columns": [], "bad": []}
    if not src or not fb:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    total = 0
    ok = 0
    bad: list[dict] = []
    checked_cols: set = set()
    for path in paths:
        headers, rows = read_table(path)
        kcols = [(h, i) for i, h in enumerate(headers)
                 if h.lower().startswith(pref)]
        if not kcols:
            continue
        checked_cols.update(h for h, _ in kcols)
        ni = headers.index(name_col) if name_col in headers else -1
        fn = os.path.basename(path)
        for i, r in enumerate(rows):
            name = (r[ni] if 0 <= ni < len(r) else "").strip()
            for col, ci in kcols:
                val = (r[ci] if ci < len(r) else "").strip()
                if not val:
                    continue
                total += 1
                if val.upper() in fb:
                    bad.append({"name": name, "file": fn, "row": i + 2,
                                "column": col, "found": val})
                else:
                    ok += 1

    bad.sort(key=lambda d: (d["file"], d["name"].casefold(), d["column"]))
    return {"total": total, "ok": ok, "forbidden": sorted(fb),
            "columns": sorted(checked_cols), "bad": bad}


def _kleur_is_geldig(val: str) -> bool:
    """True als `val` een geldige kleurwaarde is: een AutoCAD-kleurindex 1..255,
    of een RGB-tripel `r,g,b` met elk component 0..255 (spaties en voorloopnullen
    toegestaan, bv. '0,0,0', '102,153,204', '056,067,070'). Een lege waarde wordt
    hier NIET als geldig geteld — die hoort vóór de aanroep te worden overgeslagen.
    Alles anders (bv. '0' los, een lijntype-naam) is ongeldig."""
    v = (val or "").strip()
    if not v:
        return False
    if v.isdigit():
        return 1 <= int(v) <= 255          # ACI-index: 1..255 (0 is ongeldig)
    parts = [p.strip() for p in v.split(",")]
    if len(parts) == 3 and all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
        return True                        # RGB-tripel (componenten 0..255)
    return False


def check_kleur_geldig(src: str, name_col: str = "omschrijving",
                       kl_prefix: str = "kl") -> dict:
    """Controleer dat elke gevulde KLEUR-cel een geldige kleur bevat.

    Scant alle kleur-kolommen (naam begint met `kl_prefix`, standaard 'kl' — de
    kl_*-kolommen van de vier fasen) en meldt elke NIET-lege cel waarvan de waarde
    geen geldige kleur is. Geldig = een AutoCAD-kleurindex `1..255`, of een
    RGB-tripel `r,g,b` (elk component 0..255). Een leeg veld betekent 'niet
    tekenen' en is toegestaan; een losse `0` is dat NIET (dan hoort het veld leeg
    te zijn). Zo worden o.a. kleur `0` en per ongeluk in een kleurkolom beland
    namen (bv. een lijntype) gevangen.

    `src` mag een MAP met CSV's of één CSV-bestand zijn. Dit is een FOUT (telt mee
    in het publicatie-overzicht).

    Geeft terug:
      {
        "total":   aantal gecontroleerde (gevulde) kleur-cellen,
        "ok":      aantal daarvan met een geldige kleur,
        "columns": de gecontroleerde kleur-kolommen,
        "bad":     [ {name, file, row, column, found} ],  # ongeldige kleur
      }
    """
    pref = (kl_prefix or "kl").lower()
    empty = {"total": 0, "ok": 0, "columns": [], "bad": []}
    if not src:
        return empty
    if os.path.isdir(src):
        paths = sorted(glob.glob(os.path.join(src, "*.csv")))
    elif os.path.isfile(src):
        paths = [src]
    else:
        return empty

    total = 0
    ok = 0
    bad: list[dict] = []
    checked_cols: set = set()
    for path in paths:
        headers, rows = read_table(path)
        kcols = [(h, i) for i, h in enumerate(headers)
                 if h.lower().startswith(pref)]
        if not kcols:
            continue
        checked_cols.update(h for h, _ in kcols)
        ni = headers.index(name_col) if name_col in headers else -1
        fn = os.path.basename(path)
        for i, r in enumerate(rows):
            name = (r[ni] if 0 <= ni < len(r) else "").strip()
            for col, ci in kcols:
                val = (r[ci] if ci < len(r) else "").strip()
                if not val:
                    continue
                total += 1
                if _kleur_is_geldig(val):
                    ok += 1
                else:
                    bad.append({"name": name, "file": fn, "row": i + 2,
                                "column": col, "found": val})

    bad.sort(key=lambda d: (d["file"], d["name"].casefold(), d["column"]))
    return {"total": total, "ok": ok,
            "columns": sorted(checked_cols), "bad": bad}


def bib_of_stem(stem: str, known_bibs) -> str:
    """De bibliotheek-code die als los hyphen-segment in een bestands-/symboolnaam
    staat. Symboolnamen kunnen een prefix hebben (bijv. 'V-SFC-PAAL...', 'B-SGC-…'),
    dus het EERSTE naam-segment is geen betrouwbare bibliotheek. We zoeken welke
    bekende bibliotheek (uit de `sbibliotheek`-kolom, bijv. SFC/SGC/SAM) als segment
    in de naam voorkomt; het eerste passende segment wint. Geeft "" als geen enkele
    bekende bibliotheek in de naam zit (dan hoort het .dwg-bestand niet bij een
    verwerkte hoofdgroep)."""
    if not stem or not known_bibs:
        return ""
    known = {b.upper() for b in known_bibs if b}
    for seg in stem.upper().split("-"):
        if seg in known:
            return seg
    return ""


def check_dwg_symbols(sym_src: str, dwg_dir: str, name_col: str = "symbool",
                      bib_col: str = "sbibliotheek") -> dict:
    """Controleer de koppeling tussen symbooltabelregels en .dwg-bestanden, TWEE
    kanten op:
      - regel zonder bestand: elke symbooltabelregel moet een <symbool>.dwg in de
        .dwg-map hebben (recursief);
      - bestand zonder regel (wees): elk .dwg-bestand van een VERWERKTE bibliotheek
        moet een tabelregel hebben.

    De wees-detectie is gescoped op de bibliotheken die daadwerkelijk in de
    symbolentabellen voorkomen (kolom `sbibliotheek`): de .dwg-map bevat álle
    bibliotheken, dus een .dwg van een niet-verwerkte bibliotheek is géén wees.
    Bib per .dwg wordt prefix-proof bepaald via `bib_of_stem` (V-/B-voorvoegsels).

    `sym_src` mag een MAP met symbolen-CSV's of één CSV zijn; `dwg_dir` is de map
    met .dwg-bestanden (recursief doorzocht).

    Geeft een dict terug:
      {
        "total":    aantal gecontroleerde tabelregels,
        "ok":       aantal regels met een .dwg-bestand,
        "missing":  [ {name, file, hoofdgroep} ],  # regel zonder .dwg
        "orphans":  [ {name, file, hoofdgroep} ],  # .dwg zonder regel
        "dwg_count": aantal .dwg-bestanden in de map,
        "bibs":     gesorteerde lijst verwerkte bibliotheken,
      }
    Als er geen symbolenbron of geen .dwg-map is, wordt None teruggegeven (de
    controle is dan niet van toepassing/overgeslagen)."""
    if not sym_src or not dwg_dir or not os.path.isdir(dwg_dir):
        return None
    if os.path.isdir(sym_src):
        paths = sorted(glob.glob(os.path.join(sym_src, "*.csv")))
    elif os.path.isfile(sym_src):
        paths = [sym_src]
    else:
        return None

    dwg_map = dwg_index(dwg_dir)          # {stem.lower(): relpad}
    all_symbols: set = set()
    processed_bibs: set = set()
    missing: list[dict] = []
    total = 0
    ok = 0
    have_names = False
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers:
            continue
        have_names = True
        ni = headers.index(name_col)
        bi = headers.index(bib_col) if bib_col in headers else -1
        fn = os.path.basename(path)
        code = hoofdgroep_code(path)
        for r in rows:
            nm = (r[ni] if ni < len(r) else "").strip()
            if not nm or is_dyn_name(nm):   # dynamische symbolen overslaan
                continue
            total += 1
            all_symbols.add(nm.lower())
            if bi >= 0:
                sb = (r[bi] if bi < len(r) else "").strip().upper()
                if sb:
                    processed_bibs.add(sb)
            if nm.lower() in dwg_map:
                ok += 1
            else:
                missing.append({"name": nm, "file": fn, "hoofdgroep": code})
    if not have_names:
        return None

    orphans = [
        {"name": stem, "file": dwg_map[stem],
         "hoofdgroep": sbib_to_code(bib_of_stem(stem, processed_bibs))}
        for stem in dwg_map
        if bib_of_stem(stem, processed_bibs) and stem not in all_symbols
        and not is_dyn_name(stem)                 # dynamische symbolen (_dyn) overslaan
        and not in_dyn_folder(dwg_map[stem])      # map 'dynamische-symbolen' overslaan
    ]
    missing.sort(key=lambda d: (d["hoofdgroep"], d["name"].casefold()))
    orphans.sort(key=lambda d: (d["hoofdgroep"], d["name"].casefold()))
    return {"total": total, "ok": ok, "missing": missing, "orphans": orphans,
            "dwg_count": len(dwg_map), "bibs": sorted(processed_bibs)}


# --- Ontbrekende SVG's zoeken en genereren --------------------------------
#
# De symbolen-SVG's staan onder <svg_root>/<HG>/<bib>/<symbool>.svg, waarbij
# `bib` de bibliotheek-code is (eerste 'S'-segment in de naam, V-/B-prefix-proof
# net als _svg_cell in ot_gui) en `HG` = bib zonder de leidende 'S'
# (sbib_to_code). Voorbeeld: 'B-SAL-...' -> docs/changelog/AL/SAL/B-SAL-....svg.
# Conversie DWG -> DXF -> SVG spiegelt beheer/releasenotesmaken/dwg_to_svg.sh.

ODA_EXE = r"C:\Program Files\ODA\ODAFileConverter 27.1.0\ODAFileConverter.exe"
INKSCAPE_EXE = r"C:\Program Files\Inkscape\bin\inkscape.exe"
DXF_VERSION = "ACAD2010"


def _svg_bib(name: str) -> str:
    """Bibliotheek-code (submapnaam) voor een symboolnaam, exact zoals `_svg_cell`
    in ot_gui: het eerste '-'-segment dat met 'S' begint (voorvoegsels 'V-'/'B-'
    beginnen nooit met 'S'), anders het eerste segment als er een koppelteken is."""
    segs = (name or "").split("-")
    bib = next((s for s in segs if s[:1].upper() == "S" and len(s) > 1), "")
    if not bib:
        bib = segs[0] if len(segs) > 1 else ""
    return bib


def _svg_target(name: str, svg_root: str) -> str:
    """Absoluut pad waar de SVG van `name` hoort: <svg_root>/<HG>/<bib>/<name>.svg.
    Geeft "" als er geen bibliotheek uit de naam te halen is."""
    bib = _svg_bib(name)
    if not bib:
        return ""
    hg = sbib_to_code(bib)
    return os.path.join(svg_root, hg, bib, name + ".svg")


def find_missing_svgs(sym_src: str, dwg_dir: str, svg_root: str,
                      name_col: str = "symbool") -> dict:
    """Zoek symbolen (uit de symbolentabellen) waarvan de SVG nog niet bestaat.

    `sym_src` mag een MAP met symbolen-CSV's of één CSV zijn; `dwg_dir` is de map
    met bron-.dwg's (recursief); `svg_root` is de publicatie-wortel (docs/changelog)
    waaronder <HG>/<bib>/<naam>.svg staat.

    Geeft terug:
      {
        "total":   aantal gecontroleerde symbolen,
        "have":    aantal met bestaande SVG,
        "missing": [ {name, dwg_abs, svg_target, hoofdgroep, bib} ],  # kan gemaakt
        "no_dwg":  [ {name, svg_target, hoofdgroep, bib} ],           # geen bron-.dwg
      }
    None als de symbolenbron of svg-wortel ontbreekt (controle niet van toepassing)."""
    if not sym_src or not svg_root or not os.path.isdir(svg_root):
        return None
    if os.path.isdir(sym_src):
        paths = sorted(glob.glob(os.path.join(sym_src, "*.csv")))
    elif os.path.isfile(sym_src):
        paths = [sym_src]
    else:
        return None

    dwg_map = dwg_index(dwg_dir)          # {stem.lower(): relpad}
    total = 0
    have = 0
    missing: list[dict] = []
    no_dwg: list[dict] = []
    seen: set = set()
    have_names = False
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers:
            continue
        have_names = True
        ni = headers.index(name_col)
        for r in rows:
            nm = (r[ni] if ni < len(r) else "").strip()
            if not nm or nm.lower() in seen:
                continue
            seen.add(nm.lower())
            target = _svg_target(nm, svg_root)
            if not target:
                continue
            total += 1
            if os.path.isfile(target):
                have += 1
                continue
            bib = _svg_bib(nm)
            hg = sbib_to_code(bib)
            rel = dwg_map.get(nm.lower())
            if rel:
                missing.append({"name": nm, "dwg_abs": os.path.join(dwg_dir, rel),
                                "svg_target": target, "hoofdgroep": hg, "bib": bib})
            else:
                no_dwg.append({"name": nm, "svg_target": target,
                               "hoofdgroep": hg, "bib": bib})
    if not have_names:
        return None

    missing.sort(key=lambda d: (d["hoofdgroep"], d["name"].casefold()))
    no_dwg.sort(key=lambda d: (d["hoofdgroep"], d["name"].casefold()))
    return {"total": total, "have": have, "missing": missing, "no_dwg": no_dwg}


def find_changed_svgs(sym_src: str, dwg_new_dir: str, dwg_old_dir: str,
                      svg_root: str, name_col: str = "symbool") -> dict:
    """Zoek symbolen waarvan de .dwg INHOUDELIJK is gewijzigd tussen de oude en
    nieuwe versie (SHA-256 verschilt); die SVG's moeten opnieuw gemaakt worden.

    `sym_src` = map/CSV met symbolentabellen; `dwg_new_dir`/`dwg_old_dir` = de
    nieuwe resp. oude .dwg-map (beide recursief); `svg_root` = publicatie-wortel.

    Geeft terug:
      {
        "total":    aantal gecontroleerde symbolen,
        "changed":  [ {name, dwg_abs, svg_target, hoofdgroep, bib} ],  # opnieuw maken
        "identical": aantal met ongewijzigde .dwg,
        "only_new":  aantal alleen in de nieuwe .dwg-map,
        "only_old":  aantal alleen in de oude .dwg-map,
      }
    `dwg_abs` is het NIEUWE .dwg-pad. None als bron/mappen ontbreken."""
    if not sym_src or not svg_root or not os.path.isdir(svg_root):
        return None
    if not dwg_new_dir or not os.path.isdir(dwg_new_dir):
        return None
    if not dwg_old_dir or not os.path.isdir(dwg_old_dir):
        return None
    if os.path.isdir(sym_src):
        paths = sorted(glob.glob(os.path.join(sym_src, "*.csv")))
    elif os.path.isfile(sym_src):
        paths = [sym_src]
    else:
        return None

    new_map = dwg_index(dwg_new_dir)      # {stem.lower(): relpad}
    old_map = dwg_index(dwg_old_dir)
    new_abs = {k: os.path.join(dwg_new_dir, v) for k, v in new_map.items()}
    old_abs = {k: os.path.join(dwg_old_dir, v) for k, v in old_map.items()}

    # symboolnamen (originele schrijfwijze) verzamelen
    names: list = []
    seen: set = set()
    have_names = False
    for path in paths:
        headers, rows = read_table(path)
        if name_col not in headers:
            continue
        have_names = True
        ni = headers.index(name_col)
        for r in rows:
            nm = (r[ni] if ni < len(r) else "").strip()
            if nm and nm.lower() not in seen:
                seen.add(nm.lower())
                names.append(nm)
    if not have_names:
        return None

    status = dwg_hash_status(names, new_abs, old_abs)
    total = 0
    identical = only_new = only_old = 0
    changed: list = []
    for nm in names:
        target = _svg_target(nm, svg_root)
        if not target:
            continue
        total += 1
        st = status.get(nm.lower(), "")
        if st == "gewijzigd":
            bib = _svg_bib(nm)
            changed.append({"name": nm, "dwg_abs": new_abs[nm.lower()],
                            "svg_target": target, "hoofdgroep": sbib_to_code(bib),
                            "bib": bib})
        elif st == "identiek":
            identical += 1
        elif st == "alleen nieuw":
            only_new += 1
        elif st == "alleen oud":
            only_old += 1

    changed.sort(key=lambda d: (d["hoofdgroep"], d["name"].casefold()))
    return {"total": total, "changed": changed, "identical": identical,
            "only_new": only_new, "only_old": only_old}


def _svg_add_mm(path: str) -> None:
    """Voeg 'mm' toe aan de root width/height van een Inkscape-SVG. Inkscape
    schrijft die zonder eenheid; browsers lezen dat als pixels (een 19-unit
    symbool wordt ~19px = onzichtbaar). Alleen de root-attributen (3 spaties
    inspringing) krijgen 'mm'; geneste <pattern>-elementen blijven unitless.
    Spiegelt de sed-stap uit dwg_to_svg.sh."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return
    pat = re.compile(r'^(   (?:width|height)=")([0-9.]+)(")\s*$')
    changed = False
    for i, ln in enumerate(lines):
        m = pat.match(ln.rstrip("\n"))
        if m:
            lines[i] = f"{m.group(1)}{m.group(2)}mm{m.group(3)}\n"
            changed = True
    if changed:
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.writelines(lines)
        except OSError:
            pass


def generate_svgs(items: list, oda_exe: str = ODA_EXE,
                  inkscape_exe: str = INKSCAPE_EXE, progress=None) -> dict:
    """Genereer SVG's voor precies de opgegeven `items` (uit `find_missing_svgs`'
    'missing'-lijst: dicts met `dwg_abs` en `svg_target`).

    Pipeline per batch: kopieer alleen de benodigde .dwg's naar een tijdelijke map,
    ODA File Converter (DWG -> DXF), Inkscape (DXF -> SVG, --export-area-drawing),
    'mm' op de root width/height, en verplaats elke SVG naar zijn `svg_target`.
    Zo worden ALLEEN de ontbrekende symbolen geconverteerd.

    `progress(done, total, msg)` (optioneel) meldt voortgang. Geeft terug:
      {"converted": int, "failed": [ {name, reason} ], "errors": [str, ...]}."""
    result = {"converted": 0, "failed": [], "errors": []}
    items = [it for it in (items or []) if it.get("dwg_abs") and it.get("svg_target")]
    if not items:
        return result
    if not os.path.isfile(oda_exe):
        result["errors"].append(f"ODA File Converter niet gevonden op: {oda_exe}")
        return result
    if not os.path.isfile(inkscape_exe):
        result["errors"].append(f"Inkscape niet gevonden op: {inkscape_exe}")
        return result

    total = len(items)

    def _say(done, msg):
        if progress:
            progress(done, total, msg)

    tmp = tempfile.mkdtemp(prefix="nlcs_svg_")
    tmp_dwg = os.path.join(tmp, "dwg")
    tmp_dxf = os.path.join(tmp, "dxf")
    os.makedirs(tmp_dwg, exist_ok=True)
    os.makedirs(tmp_dxf, exist_ok=True)
    try:
        # 1) alleen de benodigde .dwg's kopiëren (stem == symboolnaam)
        by_stem: dict = {}
        for it in items:
            src = it["dwg_abs"]
            if not os.path.isfile(src):
                result["failed"].append({"name": it["name"], "reason": "geen .dwg"})
                continue
            dst = os.path.join(tmp_dwg, it["name"] + ".dwg")
            try:
                shutil.copy2(src, dst)
                by_stem[it["name"].lower()] = it
            except OSError as e:
                result["failed"].append({"name": it["name"],
                                         "reason": f"kopie mislukt: {e}"})
        if not by_stem:
            return result

        # 2) ODA: DWG -> DXF (mapgebaseerd, alleen onze tijdelijke map)
        _say(0, f"ODA File Converter: {len(by_stem)} DWG → DXF ...")
        try:
            subprocess.run([oda_exe, tmp_dwg, tmp_dxf, DXF_VERSION, "DXF",
                            "0", "0", "*.DWG"],
                           check=False, capture_output=True, text=True)
        except OSError as e:
            result["errors"].append(f"ODA File Converter mislukte: {e}")
            return result
        dxfs = sorted(glob.glob(os.path.join(tmp_dxf, "*.dxf")))
        if not dxfs:
            result["errors"].append("ODA leverde geen DXF-bestanden op.")
            return result

        # 3) Inkscape: DXF -> SVG in chunks (cmdline-limiet)
        _say(0, f"Inkscape: {len(dxfs)} DXF → SVG ...")
        for i in range(0, len(dxfs), 100):
            chunk = dxfs[i:i + 100]
            try:
                subprocess.run([inkscape_exe, "--export-type=svg",
                                "--export-area-drawing", *chunk],
                               check=False, capture_output=True, text=True)
            except OSError as e:
                result["errors"].append(f"Inkscape mislukte: {e}")
                return result

        # 4) mm-fix + 5) verplaatsen naar svg_target
        done = 0
        for dxf in dxfs:
            stem = os.path.splitext(os.path.basename(dxf))[0]
            svg = os.path.join(tmp_dxf, stem + ".svg")
            it = by_stem.get(stem.lower())
            if not it:
                continue
            if not os.path.isfile(svg):
                result["failed"].append({"name": it["name"],
                                         "reason": "geen SVG uit Inkscape"})
                continue
            _svg_add_mm(svg)
            target = it["svg_target"]
            try:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                # Bestaand doel eerst weg: op Windows faalt een move naar een
                # bestaand bestand (nodig bij het vernieuwen van gewijzigde SVG's).
                if os.path.exists(target):
                    os.remove(target)
                shutil.move(svg, target)
                result["converted"] += 1
                done += 1
                _say(done, f"{it['name']} → {os.path.relpath(target, os.path.dirname(os.path.dirname(os.path.dirname(target))))}")
            except OSError as e:
                result["failed"].append({"name": it["name"],
                                         "reason": f"verplaatsen mislukt: {e}"})
        return result
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --- IMPORT_NLCS_Symbolen: ontbrekende (wees-).dwg's als importbestand ----
#
# Per hoofdgroep een xlsx (zelfde vorm als 'IMPORT_NLCS_Symbolen IW.xlsx':
# sheet 'Symbolen', kolommen sbib/fase/categorisering_symbool/symbool/optie/
# fileURL/description) met de symbolen die WEL als .dwg klaarstaan maar nog NIET
# in de symbolentabellen zitten (de wees-.dwg's uit `check_dwg_symbols`).

IMPORT_HEADER = ["sbib", "fase", "categorisering_symbool", "symbool",
                 "optie", "fileURL", "description"]
_FASE_PREFIXES = ("B", "V", "N", "O")


def _symbol_import_row(name: str) -> dict:
    """Leid de IMPORT_NLCS_Symbolen-kolommen af uit een symboolnaam.
    fase = leidend B/V/N/O-segment (anders leeg); sbib = eerste 'S'-segment
    (V-/B-prefix-proof, zoals `_svg_bib`); optie = 'SO' bij een '-SO'-
    achtervoegsel; categorisering_symbool/fileURL/description blijven leeg."""
    segs = (name or "").split("-")
    fase = segs[0] if segs and segs[0] in _FASE_PREFIXES else ""
    return {"sbib": _svg_bib(name), "fase": fase, "categorisering_symbool": "",
            "symbool": name, "optie": "SO" if name.endswith("-SO") else "",
            "fileURL": "", "description": ""}


def find_orphan_symbols(sym_src: str, dwg_dir: str, name_col: str = "symbool",
                        bib_col: str = "sbibliotheek") -> dict:
    """Zoek .dwg-symbolen die in de map klaarstaan maar niet in de
    symbolentabellen zitten (wees-.dwg's), gegroepeerd per hoofdgroep, met de
    afgeleide IMPORT_NLCS_Symbolen-kolommen per rij.

    Gescoped op de bibliotheken die in de tabellen voorkomen (kolom
    `sbibliotheek`), net als de wees-detectie in `check_dwg_symbols`.

    Retour: {"total_dwg", "count", "groups": {HG: [row, ...]}} — of None als er
    geen symbolenbron of geen .dwg-map is."""
    res = check_dwg_symbols(sym_src, dwg_dir, name_col=name_col, bib_col=bib_col)
    if res is None:
        return None
    groups: dict[str, list] = {}
    for orph in res["orphans"]:
        # `orph["name"]` is de lowercased dwg_index-sleutel; de originele casing
        # (nodig voor fase-/optie-detectie en de symbool-cel) staat in het pad.
        true_name = os.path.splitext(os.path.basename(orph["file"]))[0]
        groups.setdefault(orph["hoofdgroep"], []).append(
            _symbol_import_row(true_name))
    for hg in groups:
        groups[hg].sort(key=lambda d: d["symbool"].casefold())
    return {"total_dwg": res["dwg_count"], "count": len(res["orphans"]),
            "groups": groups}


def write_symbol_import_xlsx(rows: list, path: str) -> None:
    """Schrijf IMPORT_NLCS_Symbolen-rijen (dicts met de `IMPORT_HEADER`-sleutels)
    naar een xlsx met sheet 'Symbolen'. Lege waarden worden lege cellen."""
    import openpyxl  # lazy: alleen nodig bij deze knop
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Symbolen"
    ws.append(IMPORT_HEADER)
    for r in rows:
        ws.append([(r.get(c) or None) for c in IMPORT_HEADER])
    wb.save(path)


def _sort_key(row: list[str]) -> str:
    return (row[SORT_COLUMN] if len(row) > SORT_COLUMN else "").casefold()


# In sommige 5.0-objectentabellen staan kleurwaarden (kl_*-kolommen) met een
# 'file:///'-prefix vóór de RGB-waarde, bijv. 'file:///140,135,45'. In 5.2 staat
# daar alleen '140,135,45'. Voor het VERGELIJKEN telt alleen de RGB-waarde: strip
# de prefix (incl. eventuele 'file:' / 'file://' varianten) aan beide kanten.
_RE_FILE_PREFIX = re.compile(r"^\s*file:/{0,3}", re.IGNORECASE)


def _norm_cell(value: str) -> str:
    """Normaliseer een celwaarde voor changedetectie: strip omringende witruimte
    en een leidende 'file:///'-prefix (die alleen in oude versies vóór een
    RGB-waarde staat)."""
    return _RE_FILE_PREFIX.sub("", (value or "").strip()).strip()


def _canon_equiv_prefix(value: str, prefixes: list) -> str:
    """Normaliseer gelijkwaardige leidende prefixen voor de wijzigings-check:
    begint `value` met één van `prefixes`, vervang die door prefixes[0]. Zo tellen
    bijv. 'X_XX_AL_…' en '*_**_AL_…' als gelijk in de laagnaam (status/discipline-
    placeholders). De GETOONDE waarde blijft ongewijzigd; alleen de vergelijking."""
    for p in prefixes:
        if p and value.startswith(p):
            return prefixes[0] + value[len(p):]
    return value


def compare(new_path: str, old_path: str, key: str = KEY,
            scope_col: str = "", blank_spec: dict = None,
            suppress_change: dict = None, multilink_cols=None,
            scope_code: str = "", scope_strip_s: bool = False,
            scope_codes=None, equiv_prefix: dict = None,
            ignore_change_cols=None, blank_equiv_cols=None,
            key_ci: bool = False, empty_markers=None) -> dict:
    """Vergelijk twee CSV-versies en geef een resultaat-dict terug.

    Parameters:
      key        : kolom waarop rijen gematcht worden (standaard 'objectURI'; voor
                   symbolentabellen bijv. 'symboolURI').
      scope_col  : optioneel. Als de oude CSV meer bevat dan de nieuwe (bijv. één
                   grote symbolen-CSV voor alle bibliotheken), beperk de oude rijen
                   dan tot de waarden van deze kolom die ook in de nieuwe versie
                   voorkomen (bijv. 'sbibliotheek'). Zo blijven 'vervallen' rijen
                   beperkt tot dezelfde bibliotheek/hoofdgroep.
      scope_code : optioneel, de hoofdgroep-code uit de bestandsnaam. Alleen van
                   belang als de NIEUWE CSV geen rijen heeft (een hoofdgroep die in
                   de nieuwe versie leeg is): dan kan de scope niet uit de nieuwe
                   rijen worden afgeleid en vallen we terug op deze code, zodat de
                   oude rijen van die hoofdgroep als 'vervallen' verschijnen.
      scope_strip_s : hoe de scope-waarde naar een hoofdgroep-code wordt herleid bij
                   de scope_code-terugval: True haalt de leidende 'S' eraf
                   (sbibliotheek 'SZZ' -> 'ZZ', symbolen), False gebruikt de waarde
                   zelf (kolom 'hoofdgroep', lijntypes). Zelfde regel als
                   split_result_by_bib.
      scope_codes : optioneel, de hoofdgroep-codes die een VERZAMELbestand dekt
                   (bijv. CO-arceringen: ('CO','MW') voor ACO+AMW). Oude rijen
                   waarvan de hoofdgroep hierin valt blijven in scope, óók als die
                   bibliotheek niet meer in de nieuwe versie staat — zo verschijnt
                   een verdwenen bibliotheek tóch als 'vervallen' in zijn
                   hoofdgroep-changelog.
      blank_spec : optioneel. Maakt bepaalde kolommen leeg (aan BEIDE kanten) voor
                   rijen die uit een andere publicatie komen, zodat die kolommen
                   niet als 'wijziging' tellen. Vorm:
                   {"match_col": <kolom>, "values": {<waarde>, ...},
                    "columns": [<kolom>, ...]}. Voor lijntypes: de generieke lijnen
                   'CONTINUOUS' en 'V-CONTINUOUS-SO' (uit een andere publicatie)
                   met blanco fase/optie/autocaddef.
      suppress_change : optioneel {"match_col": <kolom>, "values": {<waarde>, ...}}.
                   Rijen waarvan `match_col` in `values` zit tonen in de changelog
                   NOOIT wijzigingen: geen enkele cel wordt als gewijzigd
                   gemarkeerd, de rij krijgt status 'same' (nooit 'nieuw'/groen) en
                   ze verschijnen niet in de vervallen-lijst. Voor lijntypes: de
                   generieke lijnen 'CONTINUOUS'/'V-CONTINUOUS-SO' — die willen we
                   in de changelog helemaal niet als wijziging zien.
      multilink_cols : optioneel, verzameling kolomnamen (objecten: sobject/aobject)
                   waarvan de OUDE waarde een lange puntkomma-lijst kon zijn (in de
                   changelog getoond als 'multiple links'). Die lijst kan niet zinvol
                   met de vereenvoudigde nieuwe waarde vergeleken worden; stond er in
                   de oude versie zo'n meervoudige lijst, dan nemen we AAN dat de
                   waarde gelijk is gebleven: de cel telt niet als wijziging en toont
                   alleen de nieuwe (5.2-)waarde.

    Keys in het resultaat:
      headers       : koppen van de nieuwe versie (bepalen de kolomindeling)
      rows          : lijst dicts {status, id, cells:[{value, changed, old}]}
                      alfabetisch gesorteerd op de eerste kolom
      deleted       : lijst rijen (lijst strings in nieuwe-kolomindeling),
                      alfabetisch gesorteerd op de eerste kolom
      stats         : {new, changed, deleted, total_new}
    """
    new_headers, new_rows = read_table(new_path)
    if not old_path or not os.path.isfile(old_path):
        # Geen vorige versie beschikbaar (deze hoofdgroep bestond nog niet):
        # lege oude kant, zodat elke nieuwe rij als 'nieuw' telt en er een
        # changelog met alleen nieuwe (groene) regels uitkomt.
        old_headers, old_rows = list(new_headers), []
    else:
        old_headers, old_rows = read_table(old_path)

    nidx = {h: i for i, h in enumerate(new_headers)}
    oidx = {h: i for i, h in enumerate(old_headers)}
    # key mag één kolomnaam zijn of een lijst (samengestelde sleutel). De sleutel
    # bepaalt de rij-identiteit en MOET in beide versies volledig aanwezig zijn;
    # anders zou een onvolledige sleutel rijen verkeerd matchen (schijnwijzigingen).
    key_cols = [key] if isinstance(key, str) else list(key)
    miss_n = [k for k in key_cols if k not in nidx]
    miss_o = [k for k in key_cols if k not in oidx]
    if miss_n:
        raise ValueError(
            f"Sleutelkolom(men) {miss_n} ontbreken in de nieuwe versie "
            f"({os.path.basename(new_path)}).")
    if miss_o:
        raise ValueError(
            f"Sleutelkolom(men) {miss_o} ontbreken in de OUDE versie "
            f"({os.path.basename(old_path)}). Hernoem die kolom(men) in de oude "
            f"tabel zodat ze overeenkomen met de nieuwe opzet (anders kan niet "
            f"betrouwbaar op rij-identiteit worden gematcht).")
    key_set = set(key_cols)

    _KSEP = "\u0001"

    def _rid(r, idx):
        parts = [(r[idx[k]].strip() if idx[k] < len(r) else "") for k in key_cols]
        if not any(parts):
            return ""
        if key_ci:
            parts = [p.casefold() for p in parts]
        return _KSEP.join(parts)

    # Andere-publicatie-rijen: bepaalde kolommen aan BEIDE kanten leegmaken zodat
    # ze niet als wijziging tellen (bijv. lijntypes CONTINUOUS/V-CONTINUOUS-SO met
    # blanco fase/optie/autocaddef). Match op de waarde in 'match_col'.
    if blank_spec:
        mcol = blank_spec.get("match_col", "")
        vals = {(v or "").strip().upper() for v in blank_spec.get("values", [])}
        cols = blank_spec.get("columns", [])

        def _blank(rows, idx):
            if not mcol or mcol not in idx:
                return
            mi = idx[mcol]
            cis = [idx[c] for c in cols if c in idx]
            for r in rows:
                if mi < len(r) and r[mi].strip().upper() in vals:
                    for ci in cis:
                        if ci < len(r):
                            r[ci] = ""

        _blank(new_rows, nidx)
        _blank(old_rows, oidx)

    # Scope: beperk de oude rijen tot de bibliotheken/waarden die ook in de
    # nieuwe versie voorkomen (voor de grote gedeelde symbolen-/lijntypes-CSV).
    # Heeft de nieuwe versie ook rijen met een LEGE scope-waarde (bijv. generieke
    # lijntypes als CONTINUOUS zonder hoofdgroep), dan tellen de oude lege-scope-
    # rijen ook mee, zodat die matchen i.p.v. onterecht 'nieuw' te lijken.
    if scope_col and scope_col in nidx and scope_col in oidx:
        allowed = {r[nidx[scope_col]].strip() for r in new_rows
                   if r[nidx[scope_col]].strip()}
        allow_empty = any(not r[nidx[scope_col]].strip() for r in new_rows)
        # Leeg nieuw bestand (een hoofdgroep die in de nieuwe versie geen rijen
        # meer heeft, bijv. symbolen-5-2-ZZ.csv met alleen een kop): dan levert
        # de nieuwe versie geen scope-waarde op en zouden er helemaal geen
        # 'vervallen' rijen verschijnen. Val in dat geval terug op de hoofdgroep-
        # code uit de bestandsnaam (`scope_code`): houd de oude rijen waarvan de
        # scope-waarde na code-afleiding gelijk is aan die code, zodat de
        # vergelijking met de oude versie (alles vervallen) tóch zichtbaar wordt.
        want_code = (scope_code or "").strip().upper()
        use_code = bool(want_code) and not new_rows
        # Hoofdgroepen die dit (verzamel)bestand dekt (bijv. CO-arceringen = CO
        # [ACO] + MW [AMW]). Oude rijen waarvan de hoofdgroep hierin zit blijven
        # staan, ook als die bibliotheek NIET meer in de nieuwe versie voorkomt —
        # zo verschijnt een verdwenen bibliotheek (bijv. AMW) tóch als 'vervallen'.
        owned = {c.strip().upper() for c in (scope_codes or ()) if c and c.strip()}

        def _scope_code(value: str) -> str:
            v = (value or "").strip().upper()
            return sbib_to_code(v) if scope_strip_s else v

        def _scope_hg(value: str) -> str:
            # scope-waarde -> hoofdgroep-code (ACO->CO, AMW->MW, SBC->BC)
            return _canon_group_code(_scope_code(value), set())

        old_rows = [r for r in old_rows
                    if r[oidx[scope_col]].strip() in allowed
                    or (allow_empty and not r[oidx[scope_col]].strip())
                    or (use_code and _scope_code(r[oidx[scope_col]]) == want_code)
                    or (owned and _scope_hg(r[oidx[scope_col]]) in owned)]

    # Rijen waarvoor GEEN wijzigingen getoond mogen worden (changelog): match op
    # een kolomwaarde (bijv. omschrijving = CONTINUOUS/V-CONTINUOUS-SO).
    sup = suppress_change or {}
    sup_col = sup.get("match_col", "")
    sup_vals = {(v or "").strip().upper() for v in sup.get("values", [])}
    sup_ni = nidx.get(sup_col, -1) if sup_col and sup_col in nidx else -1
    sup_oi = oidx.get(sup_col, -1) if sup_col and sup_col in oidx else -1

    # Multilink-kolommen (sobject/aobject): oude 'multiple links'-lijst = aanname
    # ongewijzigd.
    mlink = set(multilink_cols or ())

    # Gelijkwaardige leidende prefixen per kolom (bijv. laagnaam: '*_**_' == 'X_XX_');
    # zo'n verschil telt niet als wijziging.
    ep = {col: [p for p in prefs if p]
          for col, prefs in (equiv_prefix or {}).items() if any(prefs)}

    # Kolommen die NOOIT als wijziging tellen (pure constructie-/scheidingstekens
    # zoals '_' en '-'; in 5.0 soms als "'-" opgeslagen). Hun verschil mag een rij
    # niet 'gewijzigd' maken.
    ignore_cols = set(ignore_change_cols or ())
    # Kolommen waar een LEEG-aan-één-kant verschil niet als wijziging telt (de
    # waarde 'ontbreekt' aan één kant). Twee gevulde maar verschillende waarden
    # tellen wél als wijziging. (GWSW: NLCS ObjectID/SymbolID die nog niet
    # ingevuld waren.)
    be_cols = set(blank_equiv_cols or ())
    # Waarden die als 'leeg' tellen (bv. '-' als placeholder voor geen waarde).
    emarks = {m.strip() for m in (empty_markers or ()) if m and m.strip()}

    # Oude rijen op id (eerste voorkomen wint).
    old_by_id: dict[str, list[str]] = {}
    for r in old_rows:
        rid = _rid(r, oidx)
        if rid:
            old_by_id.setdefault(rid, r)

    new_sorted = sorted(new_rows, key=_sort_key)

    rows_out = []
    matched: set[str] = set()
    for r in new_sorted:
        rid = _rid(r, nidx)
        old = old_by_id.get(rid)
        is_new = old is None
        if not is_new:
            matched.add(rid)

        # Onderdruk wijzigingen voor deze rij? (generieke lijntypes)
        suppressed = (sup_ni >= 0 and sup_ni < len(r)
                      and r[sup_ni].strip().upper() in sup_vals)

        cells = []
        changed_any = False
        for h in new_headers:
            value = r[nidx[h]]
            changed = False
            old_value = None
            if (not is_new and not suppressed and h not in key_set and h in oidx
                    and h not in ignore_cols):
                ov = old[oidx[h]]
                nv_cmp, ov_cmp = _norm_cell(value), _norm_cell(ov)
                # Leeg-markeringen (bv. '-' voor 'geen waarde') gelijkstellen aan
                # leeg, zodat '-' vs '' geen wijziging is (maar '-' vs een echte
                # waarde wél).
                if emarks:
                    if nv_cmp.strip() in emarks:
                        nv_cmp = ""
                    if ov_cmp.strip() in emarks:
                        ov_cmp = ""
                if h in ep:
                    nv_cmp = _canon_equiv_prefix(nv_cmp, ep[h])
                    ov_cmp = _canon_equiv_prefix(ov_cmp, ep[h])
                # blank-equiv-kolom (bv. GWSW NLCS ObjectID/SymbolID): als de
                # waarde aan één kant ontbreekt, telt het verschil niet als
                # wijziging; alleen twee gevulde, verschillende waarden wel.
                if nv_cmp != ov_cmp and h in be_cols and (not nv_cmp or not ov_cmp):
                    pass
                elif nv_cmp != ov_cmp:
                    # Aanname bij multilink-kolommen (sobject/aobject): stond er in
                    # de oude versie een lange puntkomma-lijst ('multiple links'),
                    # dan is die niet zinvol te vergelijken met de vereenvoudigde
                    # nieuwe waarde -> neem aan dat hij gelijk is gebleven en toon
                    # alleen de nieuwe waarde (geen wijziging).
                    if not (mlink and h in mlink
                            and len([p for p in ov.split(";") if p.strip()]) > 1):
                        changed = True
                        changed_any = True
                        old_value = ov
                        # Kleuren in oude (5.0-)tabellen dragen soms een
                        # 'file:///'-prefix vóór de RGB-waarde (xxx,xxx,xxx). Die
                        # prefix is geen inhoud: toon in de changelog de kale
                        # 5.0-RGB-waarde (drie komma-gescheiden getallen) als
                        # 'oude' waarde.
                        if _RE_FILE_PREFIX.match(old_value):
                            old_value = _norm_cell(old_value)
            cells.append({"value": value, "changed": changed, "old": old_value})

        if suppressed:
            status = "same"
        else:
            status = "new" if is_new else ("changed" if changed_any else "same")
        rows_out.append({"status": status, "id": rid, "cells": cells})

    # Vervallen rijen: id wel in oud, niet gematcht. In nieuwe-kolomindeling zetten.
    # Onderdrukte rijen (generieke lijntypes) tellen nooit als vervallen.
    deleted_rows = [r for r in old_rows
                    if _rid(r, oidx) and _rid(r, oidx) not in matched
                    and not (sup_oi >= 0 and sup_oi < len(r)
                             and r[sup_oi].strip().upper() in sup_vals)]
    deleted_rows.sort(key=_sort_key)
    deleted_out = []
    for r in deleted_rows:
        deleted_out.append([r[oidx[h]] if h in oidx else "" for h in new_headers])

    stats = {
        "new": sum(1 for x in rows_out if x["status"] == "new"),
        "changed": sum(1 for x in rows_out if x["status"] == "changed"),
        "deleted": len(deleted_out),
        "total_new": len(new_rows),
    }
    return {
        "headers": new_headers,
        "rows": rows_out,
        "deleted": deleted_out,
        "stats": stats,
    }


def _main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Vergelijk twee objectentabel-CSV's.")
    parser.add_argument("new", help="pad naar de nieuwe CSV")
    parser.add_argument("old", help="pad naar de oude CSV")
    args = parser.parse_args()
    result = compare(args.new, args.old)
    s = result["stats"]
    print(f"kolommen: {len(result['headers'])}")
    print(f"nieuw: {s['new']} | gewijzigd: {s['changed']} | "
          f"vervallen: {s['deleted']} | totaal nieuw: {s['total_new']}")


if __name__ == "__main__":
    _main()
