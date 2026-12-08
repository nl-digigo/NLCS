"""
pm_gui.py - Tkinter-GUI voor het samenvoegen van de NLCS-publicaties.

Laat de gebruiker inloggen (Laces token-id + wachtwoord; NIET opgeslagen), een
BASIS-URL kiezen (bijv. .../nlcs/live of .../nlcs/test) en daaronder aangeven
WELKE publicaties (op naam) worden opgenomen. De volledige publicatie-URL wordt
opgebouwd als <basis-URL>/<publicatienaam>. De eigenlijke merge-logica komt uit
publication_merger.py (via pm_core).
"""

import logging
import os
import queue
import re
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import pm_auto
import pm_core


class QueueLogHandler(logging.Handler):
    """Stuurt logregels (van publication_merger) naar de GUI-queue."""

    def __init__(self, q: "queue.Queue"):
        super().__init__(level=logging.INFO)
        self.q = q

    def emit(self, record):
        try:
            self.q.put(("log", self.format(record)))
        except Exception:
            pass


class App(ttk.Frame):
    def __init__(self, master):
        super().__init__(master, padding=12)
        self.pack(fill="both", expand=True)
        self._queue: "queue.Queue" = queue.Queue()
        self._busy = False
        self.names: list[str] = []
        self._build()
        self._autoload()
        self.after(120, self._poll)

    # -- opbouw ------------------------------------------------------------
    def _build(self) -> None:
        ttk.Label(self, text="NLCS publicaties samenvoegen",
                  font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(self, foreground="#555",
                  text="De publicatielijst (merger-testlijst) en de login (uit de "
                       "Windows-kluis, /nlcs-token) worden automatisch geladen — "
                       "klik gewoon op 'Samenvoegen'. Alles hieronder is desgewenst "
                       "aan te passen. Inloggegevens worden niet opgeslagen."
                  ).pack(anchor="w", pady=(0, 10))

        # Inloggen
        login = ttk.LabelFrame(self, text="Inloggen (Laces)", padding=8)
        login.pack(fill="x")
        ttk.Label(login, text="Token-ID:").grid(row=0, column=0, sticky="w", padx=4, pady=3)
        self.token_var = tk.StringVar()
        ttk.Entry(login, textvariable=self.token_var, width=48).grid(
            row=0, column=1, sticky="we", padx=4, pady=3)
        ttk.Label(login, text="Wachtwoord:").grid(row=1, column=0, sticky="w", padx=4, pady=3)
        self.pw_var = tk.StringVar()
        self.pw_entry = ttk.Entry(login, textvariable=self.pw_var, width=48, show="*")
        self.pw_entry.grid(row=1, column=1, sticky="we", padx=4, pady=3)
        self.show_pw = tk.BooleanVar(value=False)
        ttk.Checkbutton(login, text="Toon", variable=self.show_pw,
                        command=self._toggle_pw).grid(row=1, column=2, padx=4)
        login.columnconfigure(1, weight=1)

        # Basis-URL
        basef = ttk.LabelFrame(self, text="Basis-URL van de publicaties", padding=8)
        basef.pack(fill="x", pady=(8, 0))
        self.base_var = tk.StringVar(value=self._default_base())
        ttk.Entry(basef, textvariable=self.base_var).pack(
            side="left", fill="x", expand=True, padx=(4, 6))
        ttk.Label(basef, text="bijv. …/nlcs/live  of  …/nlcs/test",
                  foreground="#777").pack(side="right")

        # Versie (optioneel)
        verf = ttk.LabelFrame(self, text="Versie (optioneel)", padding=8)
        verf.pack(fill="x", pady=(8, 0))
        self.ver_var = tk.StringVar(value="")
        ttk.Entry(verf, textvariable=self.ver_var, width=12).pack(side="left", padx=4)
        ttk.Label(verf, foreground="#777",
                  text="bijv. 5-2 — kiest per publicatie de hoogste matchende "
                       "versie (…/versions/5-2-14). Leeg = de huidige versie."
                  ).pack(side="left", padx=6)

        # Publicaties
        pubs = ttk.LabelFrame(self, text="Publicaties (naam onder de basis-URL)",
                              padding=8)
        pubs.pack(fill="both", expand=True, pady=8)
        topbar = ttk.Frame(pubs)
        topbar.pack(fill="x")
        ttk.Button(topbar, text="Alles", width=8,
                   command=lambda: self._select_all(True)).pack(side="left")
        ttk.Button(topbar, text="Niets", width=8,
                   command=lambda: self._select_all(False)).pack(side="left", padx=4)
        ttk.Button(topbar, text="Standaard", width=10,
                   command=self._reset_names).pack(side="left", padx=4)
        self.fetch_btn = ttk.Button(topbar, text="Ophalen uit hub",
                                    command=self.on_fetch)
        self.fetch_btn.pack(side="left", padx=4)
        self.count_var = tk.StringVar(value="")
        ttk.Label(topbar, textvariable=self.count_var, foreground="#555"
                  ).pack(side="right")

        listwrap = ttk.Frame(pubs)
        listwrap.pack(fill="both", expand=True, pady=(6, 0))
        self.listbox = tk.Listbox(listwrap, selectmode="extended", height=11,
                                  activestyle="none", exportselection=False)
        sb = ttk.Scrollbar(listwrap, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=sb.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.listbox.bind("<<ListboxSelect>>", lambda e: self._update_count())

        addbar = ttk.Frame(pubs)
        addbar.pack(fill="x", pady=(6, 0))
        self.add_var = tk.StringVar()
        e = ttk.Entry(addbar, textvariable=self.add_var)
        e.pack(side="left", fill="x", expand=True, padx=(0, 6))
        e.bind("<Return>", lambda ev: self._add_name())
        ttk.Button(addbar, text="Toevoegen", command=self._add_name).pack(side="left")
        ttk.Button(addbar, text="Verwijder selectie",
                   command=self._remove_names).pack(side="left", padx=4)

        self._set_names(self._default_names())

        # Uitvoer
        out = ttk.LabelFrame(self, text="Uitvoer (Turtle)", padding=8)
        out.pack(fill="x")
        self.out_var = tk.StringVar(value=self._default_output())
        ttk.Entry(out, textvariable=self.out_var).pack(
            side="left", fill="x", expand=True, padx=(4, 6))
        ttk.Button(out, text="Bladeren…", command=self._browse).pack(side="right")

        # Actie + voortgang
        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=(10, 4))
        self.run_btn = ttk.Button(actions, text="Samenvoegen", command=self.on_run)
        self.run_btn.pack(side="left")
        self.status_var = tk.StringVar(value="Klaar.")
        ttk.Label(actions, textvariable=self.status_var, foreground="#555"
                  ).pack(side="left", padx=10)

        logframe = ttk.LabelFrame(self, text="Voortgang", padding=6)
        logframe.pack(fill="both", expand=True)
        self.log = tk.Text(logframe, height=9, wrap="word", state="disabled",
                           font=("Consolas", 9), background="#fbfbfb")
        ls = ttk.Scrollbar(logframe, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=ls.set)
        self.log.pack(side="left", fill="both", expand=True)
        ls.pack(side="right", fill="y")

    # -- automatisch laden (testlijst + kluis-token) -----------------------
    def _autoload(self) -> None:
        """Vul de publicatielijst uit `merger-testlijst` en de login uit de
        Windows-kluis, zodat de gebruiker alleen nog 'Samenvoegen' hoeft te klikken.
        Faalt er iets, dan blijft de handmatige invoer gewoon bruikbaar."""
        # 1. Publicatielijst uit merger-testlijst (volledige, versioned URL's).
        try:
            urls = pm_auto.read_testlijst()
        except Exception as exc:  # noqa: BLE001
            urls = []
            self._logmsg(f"merger-testlijst niet geladen: {exc}")
        if urls:
            self._set_names(urls)  # volledige URL's -> direct gebruikt (bevatten '://')
            self._logmsg(f"{len(urls)} publicatie(s) geladen uit merger-testlijst.")

        # 2. Login uit de Windows-kluis (op basis van de omgeving in de eerste URL).
        key, secret = pm_auto.vault_token(urls or pm_core.PUBLICATIONS)
        env = pm_auto.env_of(urls or pm_core.PUBLICATIONS)
        if key and secret:
            self.token_var.set(key)
            self.pw_var.set(secret)
            self.status_var.set(f"Klaar — token ({env or '?'}) uit de Windows-kluis. "
                                "Klik 'Samenvoegen'.")
            self._logmsg(f"Login: token voor omgeving '{env}' geladen uit de "
                         "Windows-kluis (zie /nlcs-token).")
        else:
            self._logmsg("Geen token in de Windows-kluis gevonden — vul handmatig in "
                         "of draai eerst /nlcs-token.")

    # -- helpers -----------------------------------------------------------
    def _toggle_pw(self) -> None:
        self.pw_entry.configure(show="" if self.show_pw.get() else "*")

    def _default_base(self) -> str:
        urls = pm_core.PUBLICATIONS
        if urls:
            return urls[0].rstrip("/").rsplit("/", 1)[0]
        return "https://hub.laces.tech/digitalbuildingdata/nlcs/live"

    def _default_names(self) -> list[str]:
        return [u.rstrip("/").rsplit("/", 1)[-1] for u in pm_core.PUBLICATIONS]

    def _set_names(self, names) -> None:
        self.names = list(names)
        self.listbox.delete(0, "end")
        for n in self.names:
            self.listbox.insert("end", n)
        self._select_all(True)

    def _reset_names(self) -> None:
        self.base_var.set(self._default_base())
        try:
            urls = pm_auto.read_testlijst()
        except Exception:  # noqa: BLE001
            urls = []
        self._set_names(urls or self._default_names())

    def _add_name(self) -> None:
        raw = self.add_var.get().strip()
        if not raw:
            return
        # meerdere tegelijk mogen: gescheiden door spatie, komma of enter
        for tok in re.split(r"[\s,]+", raw):
            entry = tok.strip().rstrip("/")
            # volledige URL behouden -> wordt direct als publicatie-URL gebruikt;
            # anders een losse naam onder de basis-URL
            if entry and entry not in self.names:
                self.names.append(entry)
                self.listbox.insert("end", entry)
                self.listbox.select_set("end")
        self.add_var.set("")
        self._update_count()

    def _remove_names(self) -> None:
        for i in reversed(self.listbox.curselection()):
            del self.names[i]
            self.listbox.delete(i)
        self._update_count()

    def _default_output(self) -> str:
        p = pm_core.DEFAULT_OUTPUT
        if not os.path.isabs(p):
            here = os.path.dirname(os.path.abspath(__file__))
            root = os.path.abspath(os.path.join(here, "..", ".."))
            p = os.path.normpath(os.path.join(root, p))
        return p

    def _select_all(self, state: bool) -> None:
        if state:
            self.listbox.select_set(0, "end")
        else:
            self.listbox.select_clear(0, "end")
        self._update_count()

    def _update_count(self) -> None:
        self.count_var.set(f"{len(self.listbox.curselection())} van "
                           f"{len(self.names)} geselecteerd")

    def _browse(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Opslaan als", defaultextension=".ttl",
            initialfile=os.path.basename(self.out_var.get() or "merged.ttl"),
            filetypes=[("Turtle", "*.ttl"), ("Alle bestanden", "*.*")])
        if path:
            self.out_var.set(path)

    def _logmsg(self, msg: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    # -- publicaties ophalen uit de hub ------------------------------------
    def on_fetch(self) -> None:
        if self._busy:
            return
        token = self.token_var.get().strip()
        pw = self.pw_var.get().strip()
        if not token or not pw:
            messagebox.showwarning(
                "Inloggen", "Vul token-id én wachtwoord in om op te halen.")
            return
        base = self.base_var.get().strip().rstrip("/")
        if not base:
            messagebox.showwarning("Basis-URL", "Vul een basis-URL in.")
            return
        self._busy = True
        self.run_btn.configure(state="disabled")
        self.fetch_btn.configure(state="disabled")
        self.status_var.set("Publicaties ophalen…")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._logmsg(f"Publicaties ophalen onder {base} …")
        t = threading.Thread(target=self._fetch_worker, args=(base, token, pw),
                             daemon=True)
        t.start()

    def _fetch_worker(self, base, token, pw) -> None:
        handler = QueueLogHandler(self._queue)
        handler.setFormatter(logging.Formatter("%(message)s"))
        root_logger = logging.getLogger()
        prev = root_logger.level
        root_logger.addHandler(handler)
        root_logger.setLevel(logging.INFO)
        try:
            names = pm_core.fetch_publication_names(base, token, pw)
            self._queue.put(("names", names))
        except Exception as exc:  # noqa: BLE001
            self._queue.put(("fetch_error", str(exc)))
        finally:
            root_logger.removeHandler(handler)
            root_logger.setLevel(prev)

    # -- uitvoeren ---------------------------------------------------------
    def on_run(self) -> None:
        if self._busy:
            return
        token = self.token_var.get().strip()
        pw = self.pw_var.get().strip()
        if not token or not pw:
            messagebox.showwarning("Inloggen", "Vul token-id én wachtwoord in.")
            return
        base = self.base_var.get().strip().rstrip("/")
        if not base:
            messagebox.showwarning("Basis-URL", "Vul een basis-URL in.")
            return
        sel_names = [self.names[i] for i in self.listbox.curselection()]
        if not sel_names:
            messagebox.showwarning("Publicaties", "Selecteer minstens één publicatie.")
            return
        output = self.out_var.get().strip()
        if not output:
            messagebox.showwarning("Uitvoer", "Kies een uitvoerbestand.")
            return
        # volledige URL's (geplakt) direct gebruiken; losse namen onder de basis-URL
        sel = [n.rstrip("/") if "://" in n else f"{base}/{n}" for n in sel_names]
        version = self.ver_var.get().strip()

        self._busy = True
        self.run_btn.configure(state="disabled")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.status_var.set("Bezig…")
        self._logmsg(f"{len(sel)} publicatie(s) samenvoegen → {output}")
        if version:
            self._logmsg(f"Versie-filter: hoogste versie die matcht met '{version}'.")

        t = threading.Thread(target=self._worker,
                             args=(sel, token, pw, output, version),
                             daemon=True)
        t.start()

    def _worker(self, sel, token, pw, output, version="") -> None:
        handler = QueueLogHandler(self._queue)
        handler.setFormatter(logging.Formatter("%(message)s"))
        root_logger = logging.getLogger()
        root_logger.addHandler(handler)
        try:
            if version:
                sel, notes = pm_core.resolve_versioned(sel, version, token, pw)
                for n in notes:
                    self._queue.put(("log", "  " + n))
            graph = pm_core.merge_publications(sel, token, pw)
            pm_core.save_graph(graph, output)
            self._queue.put(("done", (len(graph), output)))
        except Exception as exc:  # noqa: BLE001 - alles netjes naar de GUI
            self._queue.put(("error", str(exc)))
        finally:
            root_logger.removeHandler(handler)

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "log":
                    self._logmsg(payload)
                elif kind == "done":
                    n, output = payload
                    self._logmsg(f"Klaar: {n} triples opgeslagen in {output}")
                    self.status_var.set(f"Klaar — {n} triples.")
                    self._busy = False
                    self.run_btn.configure(state="normal")
                elif kind == "error":
                    self._logmsg("FOUT: " + payload)
                    self.status_var.set("Fout.")
                    self._busy = False
                    self.run_btn.configure(state="normal")
                    messagebox.showerror("Fout bij samenvoegen", payload)
                elif kind == "names":
                    self._busy = False
                    self.run_btn.configure(state="normal")
                    self.fetch_btn.configure(state="normal")
                    if payload:
                        self._set_names(payload)
                        self.status_var.set(f"{len(payload)} publicaties opgehaald.")
                    else:
                        self.status_var.set("Geen publicaties gevonden.")
                        messagebox.showinfo(
                            "Ophalen",
                            "Geen publicaties gevonden onder deze basis-URL.")
                elif kind == "fetch_error":
                    self._busy = False
                    self.run_btn.configure(state="normal")
                    self.fetch_btn.configure(state="normal")
                    self.status_var.set("Fout bij ophalen.")
                    messagebox.showerror("Fout bij ophalen publicaties", payload)
        except queue.Empty:
            pass
        self.after(120, self._poll)


def main() -> None:
    root = tk.Tk()
    root.title("NLCS Publicatie-Merger")
    root.geometry("760x760")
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
