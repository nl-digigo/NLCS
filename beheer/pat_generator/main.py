"""Startpunt voor de NLCS PAT-Generator.

  * zonder argumenten -> de GUI (gebruiker klikt op 'Genereer / bijwerken');
  * met --auto / --headless -> zonder venster genereren (voor automatisering/Claude),
    endpoint uit pat-endpoint.txt (of --endpoint) en token uit de Windows-kluis,
    uitvoer naar --out of de standaard arceringen-map.

Login komt uit de Windows-kluis (/nlcs-token); nooit een prompt, nooit geprint.
"""

import sys


def _arg(argv, name):
    if name in argv:
        i = argv.index(name)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


def _headless(argv) -> int:
    import os
    # Zorg dat buurmodules importeren, ook in isolated mode (python -I haalt de
    # scriptmap uit sys.path).
    _here = os.path.dirname(os.path.abspath(__file__))
    if _here not in sys.path:
        sys.path.insert(0, _here)
    import pat_core

    endpoint = _arg(argv, "--endpoint") or pat_core.read_endpoint()
    out_dir = _arg(argv, "--out") or pat_core.DEFAULT_OUTDIR
    print(f"Endpoint:   {endpoint}")
    print(f"Uitvoermap: {out_dir}")

    key, secret, env = pat_core.vault_token(endpoint)
    if not (key and secret):
        print(f"FOUT: geen token voor omgeving '{env}' in de Windows-kluis. "
              "Zet het eerst klaar met /nlcs-token.")
        return 2

    try:
        r = pat_core.generate(endpoint, out_dir, key, secret)
    except SystemExit as exc:
        return exc.code or 1

    print(f"\nBron: {r['total']} arcering(en). Versie nieuwe/gewijzigde: {r['version']}.")
    print(f"  nieuw      : {len(r['new'])}")
    print(f"  gewijzigd  : {len(r['changed'])}")
    print(f"  ongewijzigd: {len(r['unchanged'])}")
    print(f"  all-in-one : {r['allinone']}")
    if r["new"]:
        print("  NIEUW: " + ", ".join(r["new"]))
    if r["changed"]:
        print("  GEWIJZIGD: " + ", ".join(r["changed"]))
    if r["orphan"]:
        print(f"  LET OP ({len(r['orphan'])}) lokaal maar niet meer in bron "
              "(niet verwijderd): " + ", ".join(r["orphan"]))
    print(f"\nOK: {len(r['new'])} nieuw, {len(r['changed'])} gewijzigd -> {r['out_dir']}")
    return 0


if __name__ == "__main__":
    if "--auto" in sys.argv or "--headless" in sys.argv:
        raise SystemExit(_headless(sys.argv))
    import pat_gui
    pat_gui.main()
