#!/usr/bin/env python3
"""
publicatie_changelog.py - vergelijkt twee NLCS-publicaties (merged split publication,
Turtle) en maakt PER HOOFDGROEP een opsomming van de gewijzigde objecten, symbolen,
arceringen en lijntypes, elk met de naam + de wijziging in één natuurlijke zin.

Gecombineerde aanpak:
  * CATALOGUS-diff per categorie (objecten, symbolen, arceringen, lijntypes) op hun
    URI -> vangt toegevoegd / vervallen / definitie-edits (bv. fase, optie, autocaddef).
  * OBJECTGERICHTE koppeling: symbolen en arceringen hebben zelf geen hoofdgroep, dus
    worden ze onder de hoofdgroep(en) geplaatst van de objecten die ze gebruiken; ook
    reference-wijzigingen (een object wijst nu naar een ander symbool/arcering/lijntype)
    worden gemeld.

Model (leesbare property-URI's van de merged split publication):
  objecten   : owl:Class met skos:prefLabel, rdfs:subClassOf+ onder een hoofdgroep die
               rdfs:subClassOf het topconcept "NLCS-object" is.
  symbolen   : leaf-klasse subClassOf* topconcept "Symbool"; bibliotheek = directe
               subklasse van "Symbool". Attributen nlcs:ID/Fase/Optie, schema:url.
  arceringen : leaf-klasse subClassOf* topconcept "Arcering"; bibliotheek = directe
               subklasse. Attributen nlcs:ID/Fase/Optie/Schaal/VRKL_KORT/VRKL_LANG, url.
  lijntypes  : klasse subClassOf* een hoofdgroep onder topconcept "Lijntype".
               Attributen nlcs:ID/Fase/Optie, skos:definition (autocaddef).
  object->symbool/arcering: objectURI rdfs:subClassOf [owl:onProperty
               nen2660:isDescribedBy ; owl:onClass ?s].
  object->lijntype (per fase): nlcs:BLinetype/NLinetype/VLinetype/TLinetype.

Gebruik:
    python publicatie_changelog.py --old OUD.ttl --new NIEUW.ttl [--out PAD.md]
"""

from __future__ import annotations

import argparse
import os
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

NLCS = "http://digitalbuildingdata.tech/nlcs/def/"
SCHEMA_URL = "https://schema.org/url"
ISDESCRIBEDBY = "https://w3id.org/nen2660/def#isDescribedBy"
PHASES = [("b", "bestaand"), ("n", "nieuw"), ("v", "vervallen"), ("t", "tijdelijk")]
LT_SPECIAL = {"V-CONTINUOUS-SO", "CONTINUOUS", "NLCS_HIDDEN-SO"}
NOHG = "(zonder hoofdgroep)"
ALGEMEEN = "Algemeen (bibliotheken en disciplines)"

# Secties binnen een (hoofd)groep, in weergavevolgorde.
SECTIONS = [("objecten", "Objecten"), ("symbolen", "Symbolen"),
            ("arceringen", "Arceringen"), ("lijntypes", "Lijntypes"),
            ("sbiblio", "Symboolbibliotheken"), ("abiblio", "Arceringbibliotheken"),
            ("disciplines", "Disciplines")]
SECTION_KEYS = [k for k, _ in SECTIONS]


def _die(msg: str, code: int = 2):
    print(f"FOUT: {msg}", file=sys.stderr)
    sys.exit(code)


def extract(path: str) -> dict:
    """Geef objecten + de drie catalogi uit één TTL terug."""
    import rdflib
    from rdflib import RDF, RDFS, OWL, URIRef, BNode, Literal
    from rdflib.namespace import SKOS

    if not os.path.isfile(path):
        _die(f"bestand niet gevonden: {path}")
    g = rdflib.Graph()
    print(f"Inlezen {path} ...")
    g.parse(path, format="turtle")
    print(f"  {len(g)} triples")

    PREF = SKOS.prefLabel
    DEFN = SKOS.definition

    def pref(s):
        v = g.value(s, PREF)
        return str(v) if v is not None else None

    def attr(s, local):
        v = g.value(s, URIRef(NLCS + local))
        return str(v) if v is not None else None

    # directe URIRef-superklassen + welke klassen kinderen hebben
    parents: dict = {}
    has_children = set()
    for s, o in g.subject_objects(RDFS.subClassOf):
        if isinstance(s, URIRef) and isinstance(o, URIRef):
            parents.setdefault(s, set()).add(o)
            has_children.add(o)

    _anc: dict = {}

    def ancestors(c):
        if c in _anc:
            return _anc[c]
        seen, stack = set(), list(parents.get(c, ()))
        while stack:
            p = stack.pop()
            if p in seen:
                continue
            seen.add(p)
            stack.extend(parents.get(p, ()))
        _anc[c] = seen
        return seen

    def find_top(label):
        for s in g.subjects(PREF, Literal(label)):
            return s
        for s, o in g.subject_objects(PREF):
            if str(o) == label:
                return s
        return None

    top_obj = find_top("NLCS-object")
    top_sym = find_top("Symbool")
    top_arc = find_top("Arcering")
    top_lt = find_top("Lijntype")
    if top_obj is None:
        _die(f"topconcept 'NLCS-object' niet gevonden in {path}")

    def direct_children(top):
        out = {}
        if top is None:
            return out
        for s in g.subjects(RDFS.subClassOf, top):
            if isinstance(s, URIRef):
                nm = pref(s)
                if nm:
                    out[s] = nm
        return out

    hoofdgroepen = direct_children(top_obj)   # URIRef -> naam
    sbiblio = direct_children(top_sym)
    abiblio = direct_children(top_arc)
    lt_hg = direct_children(top_lt)

    def lib_of(c, lib_map):
        hit = sorted(lib_map[a] for a in ancestors(c) if a in lib_map)
        return hit[0] if len(hit) == 1 else (" / ".join(hit) if hit else "")

    def reaches(c, top):
        return top is not None and (c == top or top in ancestors(c))

    lt_props = {ph: URIRef(NLCS + name) for ph, name in
                [("b", "BLinetype"), ("n", "NLinetype"),
                 ("v", "VLinetype"), ("t", "TLinetype")]}
    isdesc = URIRef(ISDESCRIBEDBY)
    url_prop = URIRef(SCHEMA_URL)

    # ---- objecten ----
    objecten = {}
    ref_sym, ref_arc = {}, {}   # referentie-URI (symbool/arcering) -> set(hoofdgroep)
    for obj in parents:
        naam = pref(obj)
        if not naam:
            continue
        anc = ancestors(obj)
        hgs = sorted(hoofdgroepen[h] for h in anc if h in hoofdgroepen)
        if not hgs:
            continue
        hoofdgroep = hgs[0] if len(hgs) == 1 else " / ".join(hgs)
        symbolen, arceringen = set(), set()
        for b in g.objects(obj, RDFS.subClassOf):
            if isinstance(b, BNode) and (b, OWL.onProperty, isdesc) in g:
                for oc in g.objects(b, OWL.onClass):
                    nm = pref(oc)
                    if not nm:
                        continue
                    if reaches(oc, top_sym):
                        symbolen.add(nm)
                        ref_sym.setdefault(oc, set()).add(hoofdgroep)
                    elif reaches(oc, top_arc):
                        arceringen.add(nm)
                        ref_arc.setdefault(oc, set()).add(hoofdgroep)
        lt = {}
        for ph, prop in lt_props.items():
            u = g.value(obj, prop)
            lt[ph] = pref(u) if u is not None else None
        objecten[str(obj)] = {"hoofdgroep": hoofdgroep, "naam": naam,
                              "symbolen": symbolen, "arceringen": arceringen, "lt": lt}

    def hgs_via(c, refmap):
        """Hoofdgroep(en) waar leaf c gebruikt wordt (c of een voorouder-groep)."""
        hgs = set()
        for u in (c, *ancestors(c)):
            hgs |= refmap.get(u, set())
        return sorted(hgs)

    # ---- symbolen-catalogus (leaves onder "Symbool") ----
    symcat = {}
    if top_sym is not None:
        for c in parents:
            if c in has_children or not reaches(c, top_sym):
                continue
            nm = pref(c)
            if not nm:
                continue
            symcat[str(c)] = {"naam": nm, "bib": lib_of(c, sbiblio),
                              "fase": attr(c, "Fase"), "optie": attr(c, "Optie"),
                              "id": attr(c, "ID"),
                              "url": (str(g.value(c, url_prop))
                                      if g.value(c, url_prop) else None),
                              "hgs": hgs_via(c, ref_sym)}

    # ---- arceringen-catalogus (leaves onder "Arcering") ----
    arccat = {}
    if top_arc is not None:
        for c in parents:
            if c in has_children or not reaches(c, top_arc):
                continue
            nm = pref(c)
            if not nm:
                continue
            arccat[str(c)] = {"naam": nm, "bib": lib_of(c, abiblio),
                              "fase": attr(c, "Fase"), "optie": attr(c, "Optie"),
                              "id": attr(c, "ID"), "schaal": attr(c, "Schaal"),
                              "vrkl_kort": attr(c, "VRKL_KORT"),
                              "vrkl_lang": attr(c, "VRKL_LANG"),
                              "url": (str(g.value(c, url_prop))
                                      if g.value(c, url_prop) else None),
                              "hgs": hgs_via(c, ref_arc)}

    # ---- lijntypes-catalogus (onder een hoofdgroep van "Lijntype") ----
    ltcat = {}
    if top_lt is not None:
        for c in parents:
            if not reaches(c, top_lt):
                continue
            nm = pref(c)
            if not nm:
                continue
            if c in lt_hg and nm not in LT_SPECIAL:
                continue  # hoofdgroep-knoop zelf, geen lijntype
            defn = g.value(c, DEFN)
            autocad = str(defn).replace("\n", "") if defn is not None else None
            ltcat[str(c)] = {"naam": nm, "hoofdgroep": lib_of(c, lt_hg),
                             "fase": attr(c, "Fase"), "optie": attr(c, "Optie"),
                             "id": attr(c, "ID"), "autocaddef": autocad}

    # ---- symbool-/arceringbibliotheken (directe subklassen van het topconcept) ----
    sbcat, abcat = {}, {}
    for uri, nm in sbiblio.items():
        oms = g.value(uri, DEFN)
        sbcat[str(uri)] = {"naam": nm, "omschrijving": str(oms) if oms else None,
                           "id": attr(uri, "ID")}
    for uri, nm in abiblio.items():
        oms = g.value(uri, DEFN)
        abcat[str(uri)] = {"naam": nm, "omschrijving": str(oms) if oms else None,
                           "id": attr(uri, "ID")}

    # ---- disciplines (instanties van topconcept "Disciplines") ----
    disccat = {}
    top_disc = find_top("Disciplines")
    if top_disc is not None:
        for s in g.subjects(RDF.type, top_disc):
            if not isinstance(s, URIRef):
                continue
            code = pref(s)
            if not code:
                continue
            verkl = g.value(s, SKOS.altLabel)
            oms = g.value(s, DEFN)
            disccat[str(s)] = {"naam": code,
                               "verklaring": str(verkl) if verkl else None,
                               "omschrijving": str(oms) if oms else None,
                               "id": attr(s, "ID")}

    print(f"  objecten={len(objecten)} symbolen={len(symcat)} "
          f"arceringen={len(arccat)} lijntypes={len(ltcat)} "
          f"sbiblio={len(sbcat)} abiblio={len(abcat)} disciplines={len(disccat)}")
    return {"objecten": objecten, "symcat": symcat, "arccat": arccat, "ltcat": ltcat,
            "sbcat": sbcat, "abcat": abcat, "disccat": disccat}


# --------------------------------------------------------------- zinbouw
def _fielddiff(old: dict, new: dict, fields):
    out = []
    for f in fields:
        o, n = old.get(f), new.get(f)
        if o != n:
            out.append(f"{f}: '{o or ''}' -> '{n or ''}'")
    return out


def _setchange(naam, soort, old: set, new: set):
    added, removed = sorted(new - old), sorted(old - new)
    if not added and not removed:
        return None
    if added and not removed:
        return f"**{naam}**: {soort} toegevoegd: {', '.join(added)}."
    if removed and not added:
        return f"**{naam}**: {soort} verwijderd: {', '.join(removed)}."
    return f"**{naam}**: {soort} gewijzigd (- {', '.join(removed)}; + {', '.join(added)})."


def _ltchange(naam, fase_lang, old, new):
    if old == new:
        return None
    if not old:
        return f"**{naam}**: lijntype {fase_lang} toegevoegd: '{new}'."
    if not new:
        return f"**{naam}**: lijntype {fase_lang} verwijderd (was '{old}')."
    return f"**{naam}**: lijntype {fase_lang} gewijzigd van '{old}' naar '{new}'."


def diff(old: dict, new: dict) -> dict:
    report: dict = {}

    def bucket(hg):
        return report.setdefault(hg or NOHG, {k: [] for k in SECTION_KEYS})

    o_obj, n_obj = old["objecten"], new["objecten"]

    # ---- objecten: identiteit (toegevoegd / vervallen / hernoemd) ----
    for k in set(n_obj) - set(o_obj):
        bucket(n_obj[k]["hoofdgroep"])["objecten"].append(
            f"**{n_obj[k]['naam']}**: nieuw object toegevoegd.")
    for k in set(o_obj) - set(n_obj):
        bucket(o_obj[k]["hoofdgroep"])["objecten"].append(
            f"**{o_obj[k]['naam']}**: object vervallen.")
    # ---- objecten: reference-wijzigingen (symbool/arcering/lijntype) ----
    for k in set(o_obj) & set(n_obj):
        o, n = o_obj[k], n_obj[k]
        b = bucket(n["hoofdgroep"])
        if o["naam"] != n["naam"]:
            b["objecten"].append(f"**{n['naam']}**: hernoemd (was '{o['naam']}').")
        s = _setchange(n["naam"], "symbool", o["symbolen"], n["symbolen"])
        if s:
            b["symbolen"].append(s)
        a = _setchange(n["naam"], "arcering", o["arceringen"], n["arceringen"])
        if a:
            b["arceringen"].append(a)
        for ph, lang in PHASES:
            lc = _ltchange(n["naam"], lang, o["lt"].get(ph), n["lt"].get(ph))
            if lc:
                b["lijntypes"].append(lc)

    # ---- catalogus-diffs ----
    def cat_diff(okey, section, fields, soort, hg_for):
        oc, nc = old[okey], new[okey]
        for k in set(nc) - set(oc):
            r = nc[k]
            for hg in hg_for(r, "new"):
                bucket(hg)[section].append(
                    f"**{r['naam']}**: {soort} toegevoegd"
                    + (f" (bibliotheek {r['bib']})" if r.get('bib') else "") + ".")
        for k in set(oc) - set(nc):
            r = oc[k]
            for hg in hg_for(r, "old"):
                bucket(hg)[section].append(f"**{r['naam']}**: {soort} vervallen.")
        for k in set(oc) & set(nc):
            ch = _fielddiff(oc[k], nc[k], fields)
            if ch:
                r = nc[k]
                for hg in hg_for(r, "new"):
                    bucket(hg)[section].append(
                        f"**{r['naam']}**: {soort}-definitie gewijzigd "
                        f"({'; '.join(ch)}).")

    def hg_sym(r, _side):
        return r.get("hgs") or [NOHG]

    def hg_arc(r, _side):
        return r.get("hgs") or [NOHG]

    def hg_lt(r, _side):
        return [r["hoofdgroep"] or NOHG]

    def hg_alg(r, _side):
        return [ALGEMEEN]

    cat_diff("symcat", "symbolen", ["naam", "fase", "optie", "id", "url"],
             "symbool", hg_sym)
    cat_diff("arccat", "arceringen",
             ["naam", "fase", "optie", "id", "schaal", "vrkl_kort", "vrkl_lang", "url"],
             "arcering", hg_arc)
    cat_diff("ltcat", "lijntypes", ["naam", "fase", "optie", "id", "autocaddef"],
             "lijntype", hg_lt)
    cat_diff("sbcat", "sbiblio", ["naam", "omschrijving", "id"],
             "symboolbibliotheek", hg_alg)
    cat_diff("abcat", "abiblio", ["naam", "omschrijving", "id"],
             "arceringbibliotheek", hg_alg)
    cat_diff("disccat", "disciplines", ["naam", "verklaring", "omschrijving", "id"],
             "discipline", hg_alg)

    return {hg: v for hg, v in report.items()
            if any(v[c] for c in SECTION_KEYS)}


def render_md(report, old_path, new_path) -> str:
    L = ["# Wijzigingen tussen twee NLCS-publicaties", "",
         f"- **Oud:** `{os.path.basename(old_path)}`",
         f"- **Nieuw:** `{os.path.basename(new_path)}`"]
    tot = {k: 0 for k in SECTION_KEYS}
    for v in report.values():
        for k in SECTION_KEYS:
            tot[k] += len(v[k])
    parts = [f"{tot[k]} {titel.lower()}" for k, titel in SECTIONS if tot[k]]
    L.append(f"- **Totaal:** {', '.join(parts) or 'geen'}, over "
             f"{len(report)} (hoofd)groep(en).")
    L.append("")
    if not report:
        L.append("_Geen wijzigingen gevonden._")
        return "\n".join(L) + "\n"

    def sortkey(hg):
        return (hg in (ALGEMEEN, NOHG), hg == NOHG, hg)
    for hg in sorted(report, key=sortkey):
        v = report[hg]
        L.append(f"## {hg}")
        for key, titel in SECTIONS:
            if not v[key]:
                continue
            L.append(f"### {titel}")
            L += [f"- {z}" for z in sorted(v[key])]
            L.append("")
    return "\n".join(L).rstrip() + "\n"


def main():
    p = argparse.ArgumentParser(description="Vergelijk twee NLCS-publicaties (TTL).")
    p.add_argument("--old", required=True)
    p.add_argument("--new", required=True)
    p.add_argument("--out", default=None, help="uitvoer .md (default: naast --new)")
    args = p.parse_args()

    old = extract(args.old)
    new = extract(args.new)
    report = diff(old, new)
    md = render_md(report, args.old, args.new)

    out = args.out
    if not out:
        base = os.path.dirname(os.path.abspath(args.new))
        on = os.path.splitext(os.path.basename(args.old))[0]
        nn = os.path.splitext(os.path.basename(args.new))[0]
        out = os.path.join(base, f"wijzigingen-{on}-vs-{nn}.md")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(md)

    tot = sum(len(v[c]) for v in report.values() for c in SECTION_KEYS)
    print(f"\nOK: {tot} wijziging(en) over {len(report)} (hoofd)groep(en) -> {out}\n")
    print(md)


if __name__ == "__main__":
    main()
