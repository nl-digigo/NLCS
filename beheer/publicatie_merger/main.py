"""Startpunt voor de NLCS Publicatie-Merger.

  * zonder argumenten -> de GUI (gebruiker klikt op 'Samenvoegen');
  * met --auto / --headless -> zonder venster samenvoegen o.b.v. de
    merger-testlijst + token uit de Windows-kluis (voor automatisering/Claude),
    schrijft naar de standaard-uitvoer of naar --out <pad>.

Inloggegevens worden nooit op schijf geschreven of geprint.
"""

import sys


def _headless(argv) -> int:
    import logging
    import os

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # Zorg dat de buurmodules importeren, ook in isolated mode (python -I haalt de
    # scriptmap uit sys.path).
    _here = os.path.dirname(os.path.abspath(__file__))
    if _here not in sys.path:
        sys.path.insert(0, _here)
    import pm_auto
    import pm_core

    out = None
    if "--out" in argv:
        i = argv.index("--out")
        if i + 1 < len(argv):
            out = argv[i + 1]

    version = None
    if "--version" in argv:
        i = argv.index("--version")
        if i + 1 < len(argv):
            version = argv[i + 1].strip()

    urls = pm_auto.read_testlijst()
    if not urls:
        print("FOUT: merger-testlijst leeg of niet gevonden.")
        return 2
    env = pm_auto.env_of(urls)
    print(f"{len(urls)} publicatie(s) uit merger-testlijst (omgeving: {env}).")

    key, secret = pm_auto.vault_token(urls)
    if not (key and secret):
        print("FOUT: geen token in de Windows-kluis gevonden. "
              "Zet het eerst klaar met /nlcs-token.")
        return 2

    if not out:
        default = pm_core.DEFAULT_OUTPUT
        if not os.path.isabs(default):
            here = os.path.dirname(os.path.abspath(__file__))
            root = os.path.abspath(os.path.join(here, "..", ".."))
            default = os.path.normpath(os.path.join(root, default))
        if version:
            # merged_publications-<versie>.ttl in dezelfde map
            base = os.path.dirname(default)
            out = os.path.join(base, f"merged_publications-{version}.ttl")
        else:
            out = default

    graph = pm_core.merge_publications(urls, key, secret)
    pm_core.save_graph(graph, out)
    print(f"Klaar: {len(graph)} triples opgeslagen in {out}")
    return 0


if __name__ == "__main__":
    if "--auto" in sys.argv or "--headless" in sys.argv:
        raise SystemExit(_headless(sys.argv))
    import pm_gui
    pm_gui.main()
