#!/usr/bin/env python3
"""apply_indeling.py - zet per skill het `group:` (categorie) en `subgroup:` veld in
de SKILL.md-frontmatter volgens de NLCS-indeling (generiek / Tekenstandaard /
Objectgericht), met een subgroep daaronder.

Idempotent: draai opnieuw na een mapping-wijziging. Raakt alleen group/subgroup aan.

    python apply_indeling.py [--skills-dir <map>] [--dry-run]
"""
from __future__ import annotations

import argparse
import os
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

DEFAULT_SKILLS_DIR = os.path.join(os.path.expanduser("~"), ".claude", "skills")

G = "Generiek"
T = "NLCS Tekenstandaard"
O = "NLCS Objectgericht"

# naam -> (categorie, subgroep)
MAPPING = {
    # --- Generiek ---------------------------------------------------------
    "agenda-expert":          (G, "Agenda's en verslagen"),
    "verslag-expert":         (G, "Agenda's en verslagen"),
    "issue-samenvatting":     (G, "Issues"),
    "mail-feedback":          (G, "Issues"),
    "issue-aanmaken":         (G, "Issues"),
    "respec-nieuw":           (G, "Documenten"),
    "respec-word":            (G, "Documenten"),
    "pdf-naar-html":          (G, "Documenten"),
    "reviewversie":           (G, "Documenten"),
    "reviewdoc-overzicht":    (G, "Documenten"),
    "definitie-toevoegen":    (G, "Documenten"),
    "issue-summary-opschonen":(G, "Documenten"),
    "figuur-invoegen":        (G, "Documenten"),
    "review-inschrijving":    (G, "Documenten"),
    "tabelstijl":             (G, "Documenten"),
    "start":                  (G, "Beheer"),
    "skills-overzicht":       (G, "Beheer"),
    "nlcs-token":             (G, "Beheer"),
    "publicatie-merger":      (G, "Beheer"),
    # --- NLCS Tekenstandaard ---------------------------------------------
    "query-symbolen":         (T, "Query's"),
    "query-sbibliotheken":    (T, "Query's"),
    "query-arceringen":       (T, "Query's"),
    "query-abibliotheken":    (T, "Query's"),
    "query-lijntypes":        (T, "Query's"),
    "query-lijnkleuren":      (T, "Query's"),
    "query-lijnweights":      (T, "Query's"),
    "query-hoofdgroepen":     (T, "Query's"),
    "query-disciplines":      (T, "Query's"),
    "query-statussen":        (T, "Query's"),
    "query-bewerkingen":      (T, "Query's"),
    "query-all-objects":      (T, "Query's"),
    "query-objecten":         (T, "Query's"),
    "query-objectentabellen": (T, "Query's"),
    "query-lin":              (T, "Genereren (.lin/.pat)"),
    "pat-generator":          (T, "Genereren (.lin/.pat)"),
    "check-symbolen":         (T, "Controles"),
    "check-lijntypes":        (T, "Controles"),
    "check-arceringen":       (T, "Controles"),
    "objecten-controle":      (T, "Controles"),
    "controle-overzicht":     (T, "Controles"),
    "lijndiktes-overzicht":   (T, "Overzichten"),
    "changelog-objecten":     (T, "Changelogs en viewer"),
    "publicatie-changelog":   (T, "Changelogs en viewer"),
    # --- NLCS Objectgericht ----------------------------------------------
    # Eerste en (voorlopig) enige objectgerichte skill; de rest van de
    # Objectstandaard komt later.
    "nlcs-laagnamen":         (O, "Query's"),
}


def _name_of(frontmatter: str, fallback: str) -> str:
    m = re.search(r"^name:\s*(.+?)\s*$", frontmatter, re.M)
    val = m.group(1).strip() if m else fallback
    if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
        val = val[1:-1]
    return val.strip()


def _set_field(fm_lines: list[str], key: str, value: str) -> list[str]:
    """Vervang of voeg een `key: value`-regel toe in de frontmatter-regels."""
    out = []
    replaced = False
    for ln in fm_lines:
        if re.match(rf"^{key}:\s*", ln):
            out.append(f"{key}: {value}")
            replaced = True
        else:
            out.append(ln)
    if not replaced:
        # na 'group:' invoegen indien aanwezig, anders achteraan
        if key == "subgroup":
            for i, ln in enumerate(out):
                if re.match(r"^group:\s*", ln):
                    out.insert(i + 1, f"{key}: {value}")
                    return out
        out.append(f"{key}: {value}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--skills-dir", default=DEFAULT_SKILLS_DIR)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not os.path.isdir(args.skills_dir):
        print(f"FOUT: skills-map niet gevonden: {args.skills_dir}")
        return 2

    changed = unchanged = skipped = 0
    seen = set()
    for entry in sorted(os.listdir(args.skills_dir), key=str.casefold):
        md = os.path.join(args.skills_dir, entry, "SKILL.md")
        if not os.path.isfile(md):
            continue
        with open(md, encoding="utf-8-sig") as f:
            text = f.read()
        m = re.match(r"^(\s*---\s*\n)(.*?)(\n---\s*\n)(.*)$", text, re.S)
        if not m:
            print(f"  ! geen frontmatter: {entry}")
            skipped += 1
            continue
        open_fm, block, close_fm, body = m.groups()
        name = _name_of(block, entry)
        if name not in MAPPING:
            print(f"  ? niet in mapping, overgeslagen: {name}")
            skipped += 1
            continue
        seen.add(name)
        cat, sub = MAPPING[name]
        lines = block.split("\n")
        lines = _set_field(lines, "group", cat)
        lines = _set_field(lines, "subgroup", sub)
        new_block = "\n".join(lines)
        if new_block == block:
            unchanged += 1
            continue
        new_text = open_fm + new_block + close_fm + body
        if not args.dry_run:
            with open(md, "w", encoding="utf-8") as f:
                f.write(new_text)
        changed += 1
        print(f"  * {name:26} -> {cat} / {sub}")

    missing = sorted(set(MAPPING) - seen)
    if missing:
        print(f"\nLET OP: in mapping maar geen SKILL.md gevonden: {missing}")
    print(f"\n{'[dry-run] ' if args.dry_run else ''}gewijzigd: {changed}, "
          f"ongewijzigd: {unchanged}, overgeslagen: {skipped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
