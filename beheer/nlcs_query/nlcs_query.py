#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nlcs_query - console-tool die de NLCS-publicatiequery's rechtstreeks tegen een
Laces SPARQL-endpoint draait en CSV's schrijft. Opvolger van de NLCS-publicatie-GUI,
opgeknipt in subcommando's (een skill per query).

Login (Laces access token = key + secret):
  1) uit de Windows-kluis o.b.v. de omgeving (test/acceptance/live) in de link;
  2) env NLCS_KEY/NLCS_SECRET;
  3) verborgen prompt.
Nooit op schijf, nooit geprint. Zie /nlcs-token.

Subcommando's:
  <onderwerp>            abibliotheken|arceringen|bewerkingen|disciplines|hoofdgroepen|
                        lijnkleuren|lijntypes|lijnweights|sbibliotheken|statussen|symbolen
                        -> <onderwerp>-<versie>.csv (de NLCS_Query_*.rq live uit de repo)
  all-objects           alle objecten, ALTIJD alle hoofdgroepen -> all-objects-<versie>.csv
  objecten --hoofdgroep <HG>   objectentabellen/objecten-<HG>-<versie>.csv
  lin | pat             .lin resp. .pat (+ losse .pat per arcering) uit een versioned endpoint

Gemeenschappelijke args: --endpoint (verplicht, http mag -> https+/sparql),
--version (default 5-2), --out-dir (default ...NLCSacc/tabellen; overschrijfbaar).
"""
import argparse
import csv
import io
import os
import re
import sys

# Gedeelde helpers (normalize_endpoint, get_credentials, run_sparql) uit nlcs_token.
try:
    import nlcs_sparql
except ImportError:
    sys.path.insert(0, os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "nlcs_token"))
    import nlcs_sparql

DEFAULT_VERSION = "5-2"
DEFAULT_OUTDIR = r"C:\Users\100289\OneDrive - CROW\Documents\GitHub\NLCSacc\tabellen"

SUBJECTS = [
    "abibliotheken", "arceringen", "bewerkingen", "disciplines", "hoofdgroepen",
    "lijnkleuren", "lijntypes", "lijnweights", "sbibliotheken", "statussen", "symbolen",
]
HOOFDGROEPEN_QUERY = "NLCS_Query_Hoofdgroepen.rq"
OBJECT_PLACEHOLDER = '"?hoofdgroepCode"'

# LIN/PAT-queries (los te draaien), relatief aan de repo-root.
LIN_QUERY_REL = os.path.join("beheer", "generateLIN-PATfiles", "resources",
                             "retrieveLinetypeInfo.rq")
PAT_QUERY_REL = os.path.join("beheer", "generateLIN-PATfiles", "resources",
                             "retrieveArceringInfo.rq")
ARCERINGEN_SUBDIR = "arceringen"
OBJECTEN_SUBDIR = "objectentabellen"

# Ingebedde objecten-query (classic, split-publicatie met leesbare property-URI's;
# live geverifieerd tegen nlcs-test 5-2-16). Placeholder "?hoofdgroepCode".
OBJECT_QUERY = r'''PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
PREFIX dcterms: <http://purl.org/dc/terms/>
PREFIX sh: <http://www.w3.org/ns/shacl#>
PREFIX nlcs: <http://digitalbuildingdata.tech/nlcs/def/>

SELECT DISTINCT ?omschrijving ?status ?underscore ?discipline ?underscore2 ?hoofdgroep ?underscore3 ?object ?underscore4 ?subobject01 ?underscore5 ?subobject02 ?underscore6 ?subobject03 ?underscore7 ?subobject04 ?underscore8 ?subobject05
?streepje ?bewerking
?streepje3 ?element
?streepje2 ?aobject ?sobject ?laagnaam ?element
?lw_b ?kl_b ?kl_b_a ?kl_b_gd ?kl_b_gn ?kl_b_v ?lt_b
?lw_n ?kl_n ?kl_n_a ?kl_n_gd ?kl_n_gn ?kl_n_v ?lt_n
?lw_v ?kl_v ?kl_v_a ?kl_v_gd ?kl_v_gn ?kl_v_v ?lt_v
?lw_t ?kl_t ?kl_t_a ?kl_t_gd ?kl_t_gn ?kl_t_v ?lt_t

?vrkl_kort ?vrkl_lang
?id_nummer ?kind_van ?objectURI ?kind_vanURI
WHERE {
  ?NLCSObjectTopConcept a owl:Class .
  ?NLCSObjectTopConcept skos:prefLabel "NLCS-object" .
  ?hoofdgroepURI rdfs:subClassOf ?NLCSObjectTopConcept .
  ?hoofdgroepURI skos:prefLabel ?hoofdgroep .
  ?objectURI rdfs:subClassOf+ ?hoofdgroepURI .
  ?objectURI skos:prefLabel ?omschrijving .
  FILTER (?hoofdgroep = "?hoofdgroepCode") .
  OPTIONAL {
    ?objectURI nlcs:ID ?id_nummer .
  }
  OPTIONAL {
    ?objectURI nlcs:VRKL_KORT ?vrkl_kort .
  }
  OPTIONAL {
    ?objectURI nlcs:VRKL_LANG ?vrkl_lang .
  }
  OPTIONAL {
    ?objectURI rdfs:subClassOf ?kind_vanURI .
    ?kind_vanURI rdfs:subClassOf+ ?hoofdgroepURI .
    OPTIONAL {
      ?kind_vanURI nlcs:ID ?kind_van .
    }
  }
  OPTIONAL {
    ?objectURI rdfs:subClassOf ?bnodeStatus .
    ?bnodeStatus owl:onProperty nlcs:580a54a5-3f8e-4d92-afac-24eb23707884 .
    OPTIONAL {
      ?bnodeStatus owl:hasValue/skos:prefLabel ?StatusValue .
    }
    BIND( COALESCE(?StatusValue, "*") AS ?status) .
  }
  OPTIONAL {
    ?objectURI rdfs:subClassOf ?bnodeDiscipline .
    ?bnodeDiscipline owl:onProperty nlcs:d01031dc-9abe-47d3-9656-17185c986709 .
    OPTIONAL {
      ?bnodeDiscipline owl:hasValue/skos:prefLabel ?DisciplineValue .
    }
    BIND( COALESCE(?DisciplineValue, "**") AS ?discipline) .
  }
  OPTIONAL {
    SELECT ?objectURI (GROUP_CONCAT(?sobject; separator="; ") AS ?sobject) WHERE {
      SELECT DISTINCT ?objectURI ?sobject WHERE {
        ?objectURI rdfs:subClassOf ?bnodeSymbool .
        ?bnodeSymbool owl:onProperty <https://w3id.org/nen2660/def#isDescribedBy> .
        ?bnodeSymbool owl:onClass ?sobjectURI .
        ?sobjectURI rdfs:subClassOf* ?SymboolTopConcept .
        ?SymboolTopConcept skos:prefLabel "Symbool" .
        ?sobjectURI skos:prefLabel ?sobject .
      } ORDER BY ?objectURI ?sobject
    } GROUP BY ?objectURI
  }
  OPTIONAL {
    SELECT ?objectURI (GROUP_CONCAT(?aobject; separator="; ") AS ?aobject) WHERE {
      SELECT DISTINCT ?objectURI ?aobject WHERE {
        ?objectURI rdfs:subClassOf ?bnodeArcering .
        ?bnodeArcering owl:onProperty <https://w3id.org/nen2660/def#isDescribedBy> .
        ?bnodeArcering owl:onClass ?aobjectURI .
        ?aobjectURI rdfs:subClassOf* ?ArceringTopConcept .
        ?ArceringTopConcept skos:prefLabel "Arcering" .
        ?aobjectURI skos:prefLabel ?aobject .
      } ORDER BY ?objectURI ?aobject
    } GROUP BY ?objectURI
  }
  OPTIONAL {
    FILTER(CONTAINS(?omschrijving, "-"))
    BIND(STRAFTER(?omschrijving, "-") AS ?bewerking)
  }
  OPTIONAL {
    ?objectURI nlcs:Element ?element .
  }

  OPTIONAL { ?objectURI nlcs:BLineweight ?lw_bURI . ?lw_bURI skos:prefLabel ?lw_b . }
  OPTIONAL { ?objectURI nlcs:BColor ?kl_bURI_temp . OPTIONAL { ?kl_bURI_temp skos:prefLabel ?kl_b_temp . } BIND( COALESCE(?kl_b_temp, ?kl_bURI_temp) AS ?kl_b) . }
  OPTIONAL { ?objectURI nlcs:BColorA ?kl_b_aURI_temp . OPTIONAL { ?kl_b_aURI_temp skos:prefLabel ?kl_b_a_temp . } BIND( COALESCE(?kl_b_a_temp, ?kl_b_aURI_temp) AS ?kl_b_a) . }
  OPTIONAL { ?objectURI nlcs:BColorGd ?kl_b_gdURI_temp . OPTIONAL { ?kl_b_gdURI_temp skos:prefLabel ?kl_b_gd_temp . } BIND( COALESCE(?kl_b_gd_temp, ?kl_b_gdURI_temp) AS ?kl_b_gd) . }
  OPTIONAL { ?objectURI nlcs:BColorGn ?kl_b_gnURI_temp . OPTIONAL { ?kl_b_gnURI_temp skos:prefLabel ?kl_b_gn_temp . } BIND( COALESCE(?kl_b_gn_temp, ?kl_b_gnURI_temp) AS ?kl_b_gn) . }
  OPTIONAL { ?objectURI nlcs:BColorV ?kl_b_vURI_temp . OPTIONAL { ?kl_b_vURI_temp skos:prefLabel ?kl_b_v_temp . } BIND( COALESCE(?kl_b_v_temp, ?kl_b_vURI_temp) AS ?kl_b_v) . }
  OPTIONAL { ?objectURI nlcs:BLinetype ?lt_bURI . ?lt_bURI skos:prefLabel ?lt_b . }

  OPTIONAL { ?objectURI nlcs:NLineweight ?lw_nURI . ?lw_nURI skos:prefLabel ?lw_n . }
  OPTIONAL { ?objectURI nlcs:NColor ?kl_nURI_temp . OPTIONAL { ?kl_nURI_temp skos:prefLabel ?kl_n_temp . } BIND( COALESCE(?kl_n_temp, ?kl_nURI_temp) AS ?kl_n) . }
  OPTIONAL { ?objectURI nlcs:NColorA ?kl_n_aURI_temp . OPTIONAL { ?kl_n_aURI_temp skos:prefLabel ?kl_n_a_temp . } BIND( COALESCE(?kl_n_a_temp, ?kl_n_aURI_temp) AS ?kl_n_a) . }
  OPTIONAL { ?objectURI nlcs:NColorGd ?kl_n_gdURI_temp . OPTIONAL { ?kl_n_gdURI_temp skos:prefLabel ?kl_n_gd_temp . } BIND( COALESCE(?kl_n_gd_temp, ?kl_n_gdURI_temp) AS ?kl_n_gd) . }
  OPTIONAL { ?objectURI nlcs:NColorGn ?kl_n_gnURI_temp . OPTIONAL { ?kl_n_gnURI_temp skos:prefLabel ?kl_n_gn_temp . } BIND( COALESCE(?kl_n_gn_temp, ?kl_n_gnURI_temp) AS ?kl_n_gn) . }
  OPTIONAL { ?objectURI nlcs:NColorV ?kl_n_vURI_temp . OPTIONAL { ?kl_n_vURI_temp skos:prefLabel ?kl_n_v_temp . } BIND( COALESCE(?kl_n_v_temp, ?kl_n_vURI_temp) AS ?kl_n_v) . }
  OPTIONAL { ?objectURI nlcs:NLinetype ?lt_nURI . ?lt_nURI skos:prefLabel ?lt_n . }

  OPTIONAL { ?objectURI nlcs:TLineweight ?lw_tURI . ?lw_tURI skos:prefLabel ?lw_t . }
  OPTIONAL { ?objectURI nlcs:TColor ?kl_tURI_temp . OPTIONAL { ?kl_tURI_temp skos:prefLabel ?kl_t_temp . } BIND( COALESCE(?kl_t_temp, ?kl_tURI_temp) AS ?kl_t) . }
  OPTIONAL { ?objectURI nlcs:TColorA ?kl_t_aURI_temp . OPTIONAL { ?kl_t_aURI_temp skos:prefLabel ?kl_t_a_temp . } BIND( COALESCE(?kl_t_a_temp, ?kl_t_aURI_temp) AS ?kl_t_a) . }
  OPTIONAL { ?objectURI nlcs:TColorGd ?kl_t_gdURI_temp . OPTIONAL { ?kl_t_gdURI_temp skos:prefLabel ?kl_t_gd_temp . } BIND( COALESCE(?kl_t_gd_temp, ?kl_t_gdURI_temp) AS ?kl_t_gd) . }
  OPTIONAL { ?objectURI nlcs:TColorGn ?kl_t_gnURI_temp . OPTIONAL { ?kl_t_gnURI_temp skos:prefLabel ?kl_t_gn_temp . } BIND( COALESCE(?kl_t_gn_temp, ?kl_t_gnURI_temp) AS ?kl_t_gn) . }
  OPTIONAL { ?objectURI nlcs:TColorV ?kl_t_vURI_temp . OPTIONAL { ?kl_t_vURI_temp skos:prefLabel ?kl_t_v_temp . } BIND( COALESCE(?kl_t_v_temp, ?kl_t_vURI_temp) AS ?kl_t_v) . }
  OPTIONAL { ?objectURI nlcs:TLinetype ?lt_tURI . ?lt_tURI skos:prefLabel ?lt_t . }

  OPTIONAL { ?objectURI nlcs:VLineweight ?lw_vURI . ?lw_vURI skos:prefLabel ?lw_v . }
  OPTIONAL { ?objectURI nlcs:VColor ?kl_vURI_temp . OPTIONAL { ?kl_vURI_temp skos:prefLabel ?kl_v_temp . } BIND( COALESCE(?kl_v_temp, ?kl_vURI_temp) AS ?kl_v) . }
  OPTIONAL { ?objectURI nlcs:VColorA ?kl_v_aURI_temp . OPTIONAL { ?kl_v_aURI_temp skos:prefLabel ?kl_v_a_temp . } BIND( COALESCE(?kl_v_a_temp, ?kl_v_aURI_temp) AS ?kl_v_a) . }
  OPTIONAL { ?objectURI nlcs:VColorGd ?kl_v_gdURI_temp . OPTIONAL { ?kl_v_gdURI_temp skos:prefLabel ?kl_v_gd_temp . } BIND( COALESCE(?kl_v_gd_temp, ?kl_v_gdURI_temp) AS ?kl_v_gd) . }
  OPTIONAL { ?objectURI nlcs:VColorGn ?kl_v_gnURI_temp . OPTIONAL { ?kl_v_gnURI_temp skos:prefLabel ?kl_v_gn_temp . } BIND( COALESCE(?kl_v_gn_temp, ?kl_v_gnURI_temp) AS ?kl_v_gn) . }
  OPTIONAL { ?objectURI nlcs:VColorV ?kl_v_vURI_temp . OPTIONAL { ?kl_v_vURI_temp skos:prefLabel ?kl_v_v_temp . } BIND( COALESCE(?kl_v_v_temp, ?kl_v_vURI_temp) AS ?kl_v_v) . }
  OPTIONAL { ?objectURI nlcs:VLinetype ?lt_vURI . ?lt_vURI skos:prefLabel ?lt_v . }

  BIND ("_" AS ?underscore) .
  BIND ("_" AS ?underscore2) .
  BIND ("_" AS ?underscore3) .
  BIND ("_" AS ?underscore4) .
  BIND ("_" AS ?underscore5) .
  BIND ("_" AS ?underscore6) .
  BIND ("_" AS ?underscore7) .
  BIND ("_" AS ?underscore8) .
  BIND ("-" AS ?streepje) .
  BIND ("-" AS ?streepje2) .
  BIND ("-" AS ?streepje3) .

  BIND (IF(CONTAINS(?omschrijving, "-"), STRBEFORE(?omschrijving, "-"), ?omschrijving) AS ?objectClean) .
  BIND (STRBEFORE(?objectClean, "_") AS ?objectAttempt) .
  BIND (IF(?objectAttempt != "", ?objectAttempt, ?objectClean) AS ?object) .
  BIND (IF(?objectAttempt != "", STRAFTER(?objectClean, "_"), 1/0) AS ?rest) .

  BIND (STRBEFORE(?rest, "_") AS ?subobject01Attempt) .
  BIND (IF(?subobject01Attempt != "", ?subobject01Attempt, ?rest) AS ?subobject01) .
  BIND (IF(?subobject01Attempt != "", STRAFTER(?rest, "_"), 1/0) AS ?rest2) .

  BIND (STRBEFORE(?rest2, "_") AS ?subobject02Attempt) .
  BIND (IF(?subobject02Attempt != "", ?subobject02Attempt, ?rest2) AS ?subobject02) .
  BIND (IF(?subobject02Attempt != "", STRAFTER(?rest2, "_"), 1/0) AS ?rest3) .

  BIND (STRBEFORE(?rest3, "_") AS ?subobject03Attempt) .
  BIND (IF(?subobject03Attempt != "", ?subobject03Attempt, ?rest3) AS ?subobject03) .
  BIND (IF(?subobject03Attempt != "", STRAFTER(?rest3, "_"), 1/0) AS ?rest4) .

  BIND (STRBEFORE(?rest4, "_") AS ?subobject04Attempt) .
  BIND (IF(?subobject04Attempt != "", ?subobject04Attempt, ?rest4) AS ?subobject04) .
  BIND (IF(?subobject04Attempt != "", STRAFTER(?rest4, "_"), 1/0) AS ?rest5) .

  BIND (STRBEFORE(?rest5, "_") AS ?subobject05Attempt) .
  BIND (IF(?subobject05Attempt != "", ?subobject05Attempt, ?rest5) AS ?subobject05) .

  BIND (CONCAT(STR(?status), STR(?underscore), STR(?discipline), STR(?underscore2),
               STR(?hoofdgroep), STR(?underscore3), STR(?object),
               IF(BOUND(?subobject01), CONCAT(STR(?underscore4), STR(?subobject01)), ""),
               IF(BOUND(?subobject02), CONCAT(STR(?underscore5), STR(?subobject02)), ""),
               IF(BOUND(?subobject03), CONCAT(STR(?underscore6), STR(?subobject03)), ""),
               IF(BOUND(?subobject04), CONCAT(STR(?underscore7), STR(?subobject04)), ""),
               IF(BOUND(?subobject05), CONCAT(STR(?underscore8), STR(?subobject05)), ""),
               IF(BOUND(?bewerking), CONCAT(STR(?streepje), STR(?bewerking)), ""))
        AS ?laagnaam) .

} ORDER BY ?omschrijving ?objectURI
'''


# -- helpers ---------------------------------------------------------------
def default_repo_root() -> str:
    if getattr(sys, "frozen", False):
        start = os.path.dirname(os.path.abspath(sys.executable))
    else:
        start = os.path.dirname(os.path.abspath(__file__))
    d = start
    for _ in range(8):
        if os.path.isdir(os.path.join(d, "code", "nlcs", "publicatie")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return start


def publicatie_dir(repo_root: str) -> str:
    return os.path.join(repo_root, "code", "nlcs", "publicatie")


def _read_text(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def _write_csv(text: str, out_path: str) -> int:
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        f.write(text if text.endswith("\n") else text + "\n")
    return max(0, sum(1 for _ in io.StringIO(text)) - 1)


def _parse_hoofdgroep_codes(csv_text: str) -> list:
    reader = csv.DictReader(io.StringIO(csv_text))
    cols = reader.fieldnames or []
    col = "afkorting" if "afkorting" in cols else (
        "hoofdgroep" if "hoofdgroep" in cols else (cols[-1] if cols else None))
    if not col:
        return []
    codes = []
    for row in reader:
        v = (row.get(col) or "").strip()
        if v and v not in codes:
            codes.append(v)
    return sorted(codes)


def _prep(args):
    endpoint = nlcs_sparql.normalize_endpoint(args.endpoint)
    repo = default_repo_root()
    out_dir = args.out_dir or DEFAULT_OUTDIR
    print(f"Endpoint:   {endpoint}")
    print(f"Uitvoermap: {out_dir}")
    key, secret = nlcs_sparql.get_credentials(endpoint)
    return endpoint, repo, out_dir, key, secret


# -- subcommando's ---------------------------------------------------------
def cmd_subject(args) -> int:
    slug = args.cmd
    endpoint, repo, out_dir, key, secret = _prep(args)
    qpath = os.path.join(publicatie_dir(repo), f"NLCS_Query_{slug.capitalize()}.rq")
    if not os.path.isfile(qpath):
        print(f"FOUT: query niet gevonden: {qpath}", file=sys.stderr)
        return 2
    out = nlcs_sparql.run_sparql(endpoint, _read_text(qpath), key, secret)
    dest = os.path.join(out_dir, f"{slug}-{args.version}.csv")
    rows = _write_csv(out, dest)
    print(f"\nOK: {rows} rij(en) -> {dest}")
    return 0


def cmd_objecten(args) -> int:
    code = (args.hoofdgroep or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9]{1,8}", code):
        print("FOUT: hoofdgroepcode mag alleen letters/cijfers (bv. AL, VH).",
              file=sys.stderr)
        return 2
    endpoint, repo, out_dir, key, secret = _prep(args)
    q = OBJECT_QUERY.replace(OBJECT_PLACEHOLDER, f'"{code}"')
    out = nlcs_sparql.run_sparql(endpoint, q, key, secret)
    dest = os.path.join(out_dir, OBJECTEN_SUBDIR, f"objecten-{code}-{args.version}.csv")
    rows = _write_csv(out, dest)
    print(f"\nOK: {rows} object(en) in {code} -> {dest}")
    return 0


def cmd_all_objects(args) -> int:
    endpoint, repo, out_dir, key, secret = _prep(args)
    hg_path = os.path.join(publicatie_dir(repo), HOOFDGROEPEN_QUERY)
    if not os.path.isfile(hg_path):
        print(f"FOUT: hoofdgroepen-query niet gevonden: {hg_path}", file=sys.stderr)
        return 2
    hg_csv = nlcs_sparql.run_sparql(endpoint, _read_text(hg_path), key, secret)
    codes = _parse_hoofdgroep_codes(hg_csv)
    if not codes:
        print("FOUT: geen hoofdgroepcodes gevonden.", file=sys.stderr)
        return 1
    print(f"Hoofdgroepen ({len(codes)}): {', '.join(codes)}\n")
    all_header = None
    all_body = []
    done = 0
    for hg in codes:
        q = OBJECT_QUERY.replace(OBJECT_PLACEHOLDER, f'"{hg}"')
        txt = nlcs_sparql.run_sparql(endpoint, q, key, secret)
        lines = txt.splitlines()
        if not lines:
            print(f"  {hg}: leeg", file=sys.stderr)
            continue
        if all_header is None:
            all_header = lines[0]
        all_body.extend(l for l in lines[1:] if l)
        done += 1
        print(f"  {hg}: {len(lines) - 1} objecten", file=sys.stderr)
    if all_header is None:
        print("FOUT: geen objecten opgehaald.", file=sys.stderr)
        return 1
    dest = os.path.join(out_dir, f"all-objects-{args.version}.csv")
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    with open(dest, "w", encoding="utf-8", newline="") as f:
        f.write(all_header + "\n")
        if all_body:
            f.write("\n".join(all_body) + "\n")
    print(f"\nOK: all-objects-{args.version}.csv  ({len(all_body)} rijen uit "
          f"{done} hoofdgroep(en)) -> {dest}")
    return 0


# -- LIN/PAT ---------------------------------------------------------------
def _clean_csv(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\n\n", "\n")


def _derive_type_version(endpoint: str, fallback: str = ""):
    type_pub = "definitief"
    try:
        repo = endpoint.split("digitalbuildingdata/nlcs/", 1)[1].split("/", 1)[0]
        if repo in ("test", "acceptance"):
            type_pub = "concept"
    except Exception:
        pass
    version = fallback
    parts = endpoint.rstrip("/").split("/")
    if parts:
        seg = parts[-2] if (parts[-1].lower() == "sparql" and len(parts) >= 2) \
            else parts[-1]
        if seg and seg.lower() != "sparql":
            version = seg.replace("_", ".")
    return type_pub, (version or fallback or "onbekend")


def cmd_lin(args) -> int:
    endpoint, repo, out_dir, key, secret = _prep(args)
    type_pub, version = _derive_type_version(endpoint, args.version)
    qpath = os.path.join(repo, LIN_QUERY_REL)
    if not os.path.isfile(qpath):
        print(f"FOUT: LIN-query niet gevonden: {qpath}", file=sys.stderr)
        return 2
    txt = nlcs_sparql.run_sparql(endpoint, _read_text(qpath), key, secret)
    rows = list(csv.DictReader(io.StringIO(_clean_csv(txt))))
    lines = []
    for r in rows:
        name = (r.get("tgtLinetypeName") or "").strip()
        lid = (r.get("tgtLinetypeID") or "").strip()
        lines.append(f"\n*{name},{lid}")
        info = (r.get("tgtLinetypeInfo") or "").replace("\\", "")
        info = (info.replace("\u201c", '"').replace("\u201d", '"')
                    .replace("\u2018", "'").replace("\u2019", "'"))
        info = ",".join(p.strip() for p in info.split(","))
        lines.append(info)
    dest = os.path.join(out_dir, f"NLCS-{type_pub}-{version.replace('.', '-')}_linetypes.lin")
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    with open(dest, "w", encoding="utf-8") as f:
        f.write("\n".join(lines).lstrip("\n"))
    print(f"\nOK: {os.path.basename(dest)}  ({len(rows)} lijntypes) -> {dest}")
    return 0


def cmd_pat(args) -> int:
    endpoint, repo, out_dir, key, secret = _prep(args)
    type_pub, version = _derive_type_version(endpoint, args.version)
    qpath = os.path.join(repo, PAT_QUERY_REL)
    if not os.path.isfile(qpath):
        print(f"FOUT: PAT-query niet gevonden: {qpath}", file=sys.stderr)
        return 2
    txt = nlcs_sparql.run_sparql(endpoint, _read_text(qpath), key, secret)
    rows = list(csv.DictReader(io.StringIO(_clean_csv(txt))))
    head = (f";;\n;;pat definitie/bestand gegenereerd uit de NLCS database versie "
            f"{type_pub}-{version}\n;;")
    allpat = head
    pat_dir = os.path.join(out_dir, ARCERINGEN_SUBDIR)
    os.makedirs(pat_dir, exist_ok=True)
    n = 0
    for r in rows:
        name = (r.get("tgtArceringName") or "").strip()
        kort = (r.get("tgtArceringVRKL_KORT") or "").strip()
        lang = (r.get("tgtArceringVRKL_LANG") or "").strip()
        if not name:
            continue
        block = f"\n*{name},{kort}\n{lang}\n".replace(" ", "\n")
        allpat += block
        safe = name.replace("/", "_").replace("\\", "_")
        with open(os.path.join(pat_dir, f"{safe}.pat"), "w", encoding="utf-8") as f:
            f.write(head + block)
        n += 1
    dest = os.path.join(out_dir, "NLCS-allPatInOne.pat")
    with open(dest, "w", encoding="utf-8") as f:
        f.write(allpat)
    print(f"\nOK: NLCS-allPatInOne.pat + {n} losse .pat in {ARCERINGEN_SUBDIR}/ -> {out_dir}")
    return 0


# -- CLI -------------------------------------------------------------------
def _add_common(p):
    p.add_argument("--endpoint", required=True,
                   help="Publicatielink (http mag; wordt https + /sparql).")
    p.add_argument("--version", default=DEFAULT_VERSION,
                   help=f"Versielabel in de bestandsnaam (default {DEFAULT_VERSION}).")
    p.add_argument("--out-dir", default=None,
                   help="Uitvoermap (default ...NLCSacc/tabellen; overschrijfbaar).")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(
        description="NLCS-publicatiequery's naar CSV, rechtstreeks van het endpoint.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    for slug in SUBJECTS:
        p = sub.add_parser(slug, help=f"{slug}-<versie>.csv")
        _add_common(p)
        p.set_defaults(func=cmd_subject)

    p = sub.add_parser("all-objects", help="Alle objecten, altijd alle hoofdgroepen.")
    _add_common(p)
    p.set_defaults(func=cmd_all_objects)

    p = sub.add_parser("objecten", help="Objecten van één hoofdgroep.")
    _add_common(p)
    p.add_argument("--hoofdgroep", required=True, help="Hoofdgroepcode, bv. VH.")
    p.set_defaults(func=cmd_objecten)

    p = sub.add_parser("lin", help="Lijntypes -> .lin (versioned endpoint).")
    _add_common(p)
    p.set_defaults(func=cmd_lin)

    p = sub.add_parser("pat", help="Arceringen -> .pat (versioned endpoint).")
    _add_common(p)
    p.set_defaults(func=cmd_pat)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
