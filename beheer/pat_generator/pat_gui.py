"""
pat_gui.py - Tkinter-GUI voor de incrementele .pat-generatie (één knop).

Bij het openen worden het endpoint (pat-endpoint.txt) en de login (Windows-kluis,
/nlcs-token) automatisch geladen; de gebruiker klikt alleen op "Genereer /
bijwerken". Alleen nieuwe of inhoudelijk gewijzigde .pat's worden geschreven
(versie 5-2); ongewijzigde bestanden blijven onaangeroerd.
"""

import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import pat_core


class App(ttk.Frame):
    def __init__(self, master):
        super().__init__(master, padding=12)
        self.pack(fill="both", expand=True)
        self._queue: "queue.Queue" = queue.Queue()
        self._busy = False
        self._build()
        self._autoload()
        self.after(120, self._poll)

    # -- opbouw ------------------------------------------------------------
    def _build(self) -> None:
        ttk.Label(self, text="NLCS arceringen -> .pat (incrementeel)",
                  font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(self, foreground="#555", justify="left",
                  text="Endpoint en login worden automatisch geladen — klik op "
                       "'Genereer / bijwerken'. Alleen NIEUWE of inhoudelijk "
                       "GEWIJZIGDE .pat's (vergeleken vanaf regel 4) worden "
                       "geschreven, met versie 5-2. Ongewijzigde bestanden blijven "
                       "onaangeroerd."
                  ).pack(anchor="w", pady=(0, 10))

        ep = ttk.LabelFrame(self, text="Endpoint (bron-publicatie)", padding=8)
        ep.pack(fill="x")
        self.ep_var = tk.StringVar()
        ttk.Entry(ep, textvariable=self.ep_var).pack(fill="x", padx=4, pady=2)

        out = ttk.LabelFrame(self, text="Uitvoermap (arceringen/)", padding=8)
        out.pack(fill="x", pady=(8, 0))
        self.out_var = tk.StringVar(value=pat_core.DEFAULT_OUTDIR)
        ttk.Entry(out, textvariable=self.out_var).pack(
            side="left", fill="x", expand=True, padx=(4, 6))
        ttk.Button(out, text="Bladeren…", command=self._browse).pack(side="right")

        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=(10, 4))
        self.run_btn = ttk.Button(actions, text="Genereer / bijwerken",
                                  command=self.on_run)
        self.run_btn.pack(side="left")
        self.status_var = tk.StringVar(value="Klaar.")
        ttk.Label(actions, textvariable=self.status_var, foreground="#555"
                  ).pack(side="left", padx=10)

        logframe = ttk.LabelFrame(self, text="Voortgang", padding=6)
        logframe.pack(fill="both", expand=True)
        self.log = tk.Text(logframe, height=14, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        ls = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=ls.set)
        self.log.pack(side="left", fill="both", expand=True)
        ls.pack(side="right", fill="y")

    # -- automatisch laden -------------------------------------------------
    def _autoload(self) -> None:
        endpoint = pat_core.read_endpoint()
        self.ep_var.set(endpoint)
        self._logmsg(f"Endpoint: {endpoint}")
        key, secret, env = pat_core.vault_token(endpoint)
        if key and secret:
            self.status_var.set(f"Klaar — token ({env}) uit de Windows-kluis. "
                                "Klik 'Genereer / bijwerken'.")
            self._logmsg(f"Login: token voor omgeving '{env}' uit de Windows-kluis.")
        else:
            self.status_var.set(f"Geen token voor '{env}' — draai eerst /nlcs-token.")
            self._logmsg(f"Geen token voor omgeving '{env}' in de Windows-kluis. "
                         "Zet het klaar met /nlcs-token en open deze tool opnieuw.")

    # -- helpers -----------------------------------------------------------
    def _browse(self) -> None:
        d = filedialog.askdirectory(title="Uitvoermap (arceringen)")
        if d:
            self.out_var.set(d)

    def _logmsg(self, msg: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    # -- uitvoeren ---------------------------------------------------------
    def on_run(self) -> None:
        if self._busy:
            return
        endpoint = self.ep_var.get().strip()
        out_dir = self.out_var.get().strip()
        if not endpoint or not out_dir:
            messagebox.showwarning("Invoer", "Endpoint en uitvoermap zijn verplicht.")
            return
        key, secret, env = pat_core.vault_token(endpoint)
        if not (key and secret):
            messagebox.showerror(
                "Geen token",
                f"Geen token voor omgeving '{env}' in de Windows-kluis.\n"
                "Zet het eerst klaar met /nlcs-token.")
            return
        self._busy = True
        self.run_btn.configure(state="disabled")
        self.status_var.set("Bezig…")
        self._logmsg(f"\nArceringen ophalen en vergelijken ({out_dir}) …")
        t = threading.Thread(target=self._worker,
                             args=(endpoint, out_dir, key, secret), daemon=True)
        t.start()

    def _worker(self, endpoint, out_dir, key, secret) -> None:
        try:
            res = pat_core.generate(endpoint, out_dir, key, secret)
            self._queue.put(("done", res))
        except SystemExit as exc:
            self._queue.put(("error", f"Query/login-fout (code {exc.code})."))
        except Exception as exc:  # noqa: BLE001
            self._queue.put(("error", str(exc)))

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "done":
                    r = payload
                    self._logmsg(
                        f"Bron: {r['total']} arcering(en). Versie nieuw/gewijzigd: "
                        f"{r['version']}. "
                        f"Nieuw: {len(r['new'])}, gewijzigd: {len(r['changed'])}, "
                        f"ongewijzigd: {len(r['unchanged'])}. "
                        f"all-in-one: {r['allinone']}.")
                    if r["new"]:
                        self._logmsg("  NIEUW: " + ", ".join(r["new"][:40])
                                     + (" …" if len(r["new"]) > 40 else ""))
                    if r["changed"]:
                        self._logmsg("  GEWIJZIGD: " + ", ".join(r["changed"][:40])
                                     + (" …" if len(r["changed"]) > 40 else ""))
                    if r["orphan"]:
                        self._logmsg(f"  LET OP: {len(r['orphan'])} .pat lokaal maar "
                                     "niet meer in de bron (niet verwijderd): "
                                     + ", ".join(r["orphan"][:20])
                                     + (" …" if len(r["orphan"]) > 20 else ""))
                    self.status_var.set(
                        f"Klaar — {len(r['new'])} nieuw, {len(r['changed'])} gewijzigd.")
                    self._busy = False
                    self.run_btn.configure(state="normal")
                elif kind == "error":
                    self._logmsg("FOUT: " + payload)
                    self.status_var.set("Fout.")
                    self._busy = False
                    self.run_btn.configure(state="normal")
                    messagebox.showerror("Fout", payload)
        except queue.Empty:
            pass
        self.after(120, self._poll)


def main() -> None:
    root = tk.Tk()
    root.title("NLCS PAT-Generator")
    root.geometry("720x560")
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        for name in ("M-red.ico", "geel.ico", "digigo.ico"):
            ico = os.path.join(here, name)
            if os.path.isfile(ico):
                root.iconbitmap(ico)
                break
    except Exception:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
