"""Whisper-Diktat: Bedienfenster (Status, An/Aus, Tasten, Sprachbefehle, Verlauf).
Speichert in config.json; das laufende Diktat uebernimmt Aenderungen automatisch."""
import json
import queue
import sys
import tkinter as tk
from tkinter import ttk

import plattform
from diktat import STANDARD, STATUS_DATEI, VERLAUF_DATEI, lade_config, lade_verlauf, schreibe_config
from plattform import MAC, ORDNER, anzeige

SPRACHEN = {"Deutsch": "de", "Englisch": "en", "Französisch": "fr", "Spanisch": "es", "Italienisch": "it",
            "Automatisch erkennen": None}
MODELLE = ["large-v3-turbo", "large-v3", "medium", "small"]
STANDARD_MIK = "Standardgerät des Systems"
PAUSE = ORDNER / "pause.flag"

# (Schluessel, Beschriftung); "hotkey"/"hotkey2" liegen direkt in der config, der Rest unter "tasten"
TASTEN = [("hotkey", "Diktieren"),
          ("hotkey2", "Diktieren (zweite Taste)"),
          ("an_aus", "Diktat ein-/ausschalten"),
          ("abbrechen", "Aufnahme verwerfen"),
          ("loeschen", "Letztes Diktat löschen"),
          ("nochmal", "Letztes Diktat noch einmal einfügen"),
          ("fenster", "Dieses Fenster öffnen")]
BEFEHLE = [("enter", "Enter"), ("neue_zeile", "Neue Zeile"), ("loeschen", "Löschen"),
           ("kopieren", "Kopieren"), ("einfuegen", "Einfügen"), ("ausschneiden", "Ausschneiden"),
           ("alles_markieren", "Alles markieren")]


def mikrofone():
    import sounddevice as sd
    apis = sd.query_hostapis()
    namen = []
    for d in sd.query_devices():
        # Windows meldet jedes Geraet mehrfach (je Audio-Schnittstelle): nur eine davon zeigen
        if d["max_input_channels"] > 0 and (not plattform.WIN or apis[d["hostapi"]]["name"] == "MME") \
                and "Soundmapper" not in d["name"] and d["name"] not in namen:
            namen.append(d["name"])
    return namen


def diktat_starten():
    # eine zweite Instanz beendet sich selbst, der Aufruf ist also immer sicher
    plattform.starten("diktat.py")


def main():
    plattform.fenster_vorbereiten()
    cfg = lade_config()
    diktat_starten()

    w = tk.Tk()
    w.title("Whisper-Diktat")
    w.resizable(False, False)
    plattform.fenster_symbol(w)
    f = ttk.Frame(w, padding=16)
    f.grid()
    fett = ("TkDefaultFont", 11, "bold")
    grau = "#666666"
    hinweis = tk.StringVar()
    meldungen = queue.Queue()  # aus anderen Threads: Funktionen, die im Fenster-Thread laufen sollen

    # ---------- Kopf: Status und Schalter ----------
    kopf = ttk.Frame(f)
    kopf.grid(row=0, column=0, sticky="ew")
    punkt = tk.Canvas(kopf, width=16, height=16, highlightthickness=0)
    punkt.grid(row=0, column=0, rowspan=2, padx=(0, 8))
    kreis = punkt.create_oval(2, 2, 14, 14, fill="#888", outline="")
    statustext = tk.StringVar()
    geraettext = tk.StringVar()
    ttk.Label(kopf, textvariable=statustext, font=fett).grid(row=0, column=1, sticky="w")
    ttk.Label(kopf, textvariable=geraettext, foreground=grau).grid(row=1, column=1, sticky="w")
    kopf.columnconfigure(1, weight=1)
    startknopf = ttk.Button(kopf, width=16)
    startknopf.grid(row=0, column=2, rowspan=2, padx=(12, 0))

    aktiv = tk.BooleanVar(value=cfg["aktiv"])

    def aktiv_geklickt():
        aktuell = lade_config()
        aktuell["aktiv"] = aktiv.get()
        schreibe_config(aktuell)

    ttk.Checkbutton(f, text="Diktat eingeschaltet (Taste reagiert)", variable=aktiv,
                    command=aktiv_geklickt).grid(row=1, column=0, sticky="w", pady=(8, 10))

    def start_oder_stopp():
        if plattform.diktat_laeuft():
            (ORDNER / "beenden.flag").write_text("")
        else:
            diktat_starten()

    startknopf.config(command=start_oder_stopp)

    reiter = ttk.Notebook(f)
    reiter.grid(row=2, column=0, sticky="nsew")

    def seite(titel):
        rahmen = ttk.Frame(reiter, padding=12)
        reiter.add(rahmen, text=titel)
        return rahmen

    # ---------- Reiter: Allgemein ----------
    allg = seite("Allgemein")
    zeile = [0]

    def feld(text, widget_bauen):
        ttk.Label(allg, text=text).grid(row=zeile[0], column=0, sticky="w", pady=5, padx=(0, 12))
        widget_bauen().grid(row=zeile[0], column=1, sticky="w")
        zeile[0] += 1

    modus = tk.StringVar(value=cfg["modus"])

    def modus_bauen():
        mf = ttk.Frame(allg)
        ttk.Radiobutton(mf, text="Halten und sprechen", variable=modus, value="halten").grid(row=0, column=0)
        ttk.Radiobutton(mf, text="Drücken = Start / Stopp", variable=modus, value="umschalten").grid(row=0, column=1, padx=10)
        return mf

    feld("Auslösen", modus_bauen)
    sprache = tk.StringVar(value=next((n for n, c in SPRACHEN.items() if c == cfg["sprache"]), "Deutsch"))
    feld("Sprache", lambda: ttk.Combobox(allg, textvariable=sprache, values=list(SPRACHEN), state="readonly", width=30))
    mik = tk.StringVar(value=cfg["mikrofon"] or STANDARD_MIK)
    try:
        mik_liste = mikrofone()
    except Exception:
        mik_liste = []
    feld("Mikrofon", lambda: ttk.Combobox(allg, textvariable=mik, values=[STANDARD_MIK] + mik_liste, state="readonly", width=38))
    modell = tk.StringVar(value=cfg["modell"])
    feld("Modell", lambda: ttk.Combobox(allg, textvariable=modell, values=MODELLE, state="readonly", width=30))
    woerter = tk.StringVar(value=cfg["woerter"])
    feld("Eigene Begriffe", lambda: ttk.Entry(allg, textvariable=woerter, width=41))

    schalter = {
        "cursor_symbol": "Sprachwelle neben dem Mauszeiger anzeigen",
        "vorschau": "Erkannten Text schon beim Sprechen anzeigen",
        "mikro_offen_halten": "Mikrofon offen halten (startet ohne Verzögerung)",
        "toene": "Signalton bei Start und Stopp",
        "leerzeichen_anhaengen": "Leerzeichen nach dem Text anhängen",
    }
    schaltervar = {k: tk.BooleanVar(value=cfg[k]) for k in schalter}
    for k, text in schalter.items():
        ttk.Checkbutton(allg, text=text, variable=schaltervar[k]).grid(row=zeile[0], column=1, sticky="w", pady=2)
        zeile[0] += 1
    auto = tk.BooleanVar(value=plattform.autostart_an())
    ttk.Checkbutton(allg, text="Beim Anmelden automatisch starten", variable=auto).grid(row=zeile[0], column=1, sticky="w", pady=2)

    # ---------- Reiter: Tasten ----------
    tast = seite("Tasten")
    ttk.Label(tast, foreground=grau, justify="left", text=(
        "„Belegen“ klicken und dann die gewünschte Taste, Tastenkombination oder\n"
        "Maustaste (Mitte, Seitentasten) drücken. Für Makrotasten der Maus: in der\n"
        "Maus-Software eine Kombination hinterlegen und hier dieselbe aufnehmen."
        + ("\nmacOS: Belegte Tasten kommen auch im aktiven Programm an – am besten eine\n"
           "Taste nehmen, die sonst nichts tut (z. B. rechte Option-Taste, F13–F19)." if MAC else "")
    )).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
    belegung = {k: (cfg.get(k) or "") if k.startswith("hotkey") else (cfg["tasten"].get(k) or "") for k, _ in TASTEN}
    belegungstext = {k: tk.StringVar(value=anzeige(v)) for k, v in belegung.items()}
    waechter = []  # wird erst beim ersten Aufnehmen angelegt

    def belegung_setzen(k, wert):
        belegung[k] = wert
        belegungstext[k].set(anzeige(wert))

    def aufnahme_ende():
        PAUSE.unlink(missing_ok=True)
        for kn in belegknoepfe.values():
            kn.config(state="normal")

    def belegen(k):
        if not waechter:
            try:
                waechter.append(plattform.Tasten())
            except Exception as e:
                hinweis.set(f"Tasten lassen sich nicht aufnehmen: {e}")
                return
        PAUSE.write_text("")  # das laufende Diktat gibt seine Tasten solange frei
        for kn in belegknoepfe.values():
            kn.config(state="disabled")
        w.focus_set()
        belegungstext[k].set("Jetzt drücken ...")
        hinweis.set("Warte auf Taste oder Maustaste ...")

        def fertig(kombi):
            def uebernehmen():
                aufnahme_ende()
                belegung_setzen(k, kombi)
                hinweis.set(f"Aufgenommen: {anzeige(kombi)} – mit „Speichern“ übernehmen.")
            meldungen.put(uebernehmen)
        waechter[0].aufnehmen(fertig)

    belegknoepfe = {}
    for i, (k, text) in enumerate(TASTEN, start=1):
        ttk.Label(tast, text=text).grid(row=i, column=0, sticky="w", pady=4, padx=(0, 12))
        ttk.Label(tast, textvariable=belegungstext[k], width=26, relief="sunken", padding=(6, 2)).grid(row=i, column=1, sticky="w")
        belegknoepfe[k] = ttk.Button(tast, text="Belegen", width=9, command=lambda k=k: belegen(k))
        belegknoepfe[k].grid(row=i, column=2, padx=(6, 2))
        ttk.Button(tast, text="Leeren", width=7, command=lambda k=k: belegung_setzen(k, "")).grid(row=i, column=3)

    # ---------- Reiter: Sprachbefehle ----------
    bef = seite("Sprachbefehle")
    befehle_an = tk.BooleanVar(value=cfg["sprachbefehle"])
    ttk.Checkbutton(bef, text="Sprachbefehle verwenden", variable=befehle_an).grid(row=0, column=0, columnspan=2, sticky="w")
    ttk.Label(bef, foreground=grau, justify="left", text=(
        "Ein Befehl wird ausgeführt, wenn eine Aufnahme nur aus ihm besteht.\n"
        "Mehrere Formulierungen mit Komma trennen.")).grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 8))
    befehlvar = {}
    for i, (k, text) in enumerate(BEFEHLE, start=2):
        ttk.Label(bef, text=text).grid(row=i, column=0, sticky="w", pady=4, padx=(0, 12))
        befehlvar[k] = tk.StringVar(value=", ".join(cfg["befehle"].get(k, [])))
        ttk.Entry(bef, textvariable=befehlvar[k], width=48).grid(row=i, column=1, sticky="w")

    def befehle_zuruecksetzen():
        for k, var in befehlvar.items():
            var.set(", ".join(STANDARD["befehle"][k]))

    ttk.Button(bef, text="Standard wiederherstellen", command=befehle_zuruecksetzen).grid(
        row=len(BEFEHLE) + 2, column=1, sticky="e", pady=(8, 0))

    # ---------- Reiter: Verlauf ----------
    verl = seite("Verlauf")
    verlauf_an = tk.BooleanVar(value=cfg["verlauf"])
    ttk.Checkbutton(verl, text="Die letzten Diktate merken (nur auf diesem Rechner)", variable=verlauf_an).grid(
        row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
    liste = tk.Listbox(verl, width=62, height=11, activestyle="none")
    liste.grid(row=1, column=0, columnspan=3, sticky="nsew")
    eintraege = []
    verlauf_stand = [None]

    def verlauf_laden():
        try:
            stand = VERLAUF_DATEI.stat().st_mtime
        except OSError:
            stand = 0
        if stand == verlauf_stand[0]:
            return
        verlauf_stand[0] = stand
        eintraege[:] = lade_verlauf() if stand else []
        liste.delete(0, "end")
        for e in eintraege:
            liste.insert("end", f'{e.get("zeit", "")}   {e.get("text", "")}')

    def verlauf_kopieren(*_):
        wahl = liste.curselection()
        if wahl:
            w.clipboard_clear()
            w.clipboard_append(eintraege[wahl[0]]["text"])
            hinweis.set("In die Zwischenablage kopiert.")

    def verlauf_leeren():
        VERLAUF_DATEI.unlink(missing_ok=True)
        verlauf_laden()

    liste.bind("<Double-Button-1>", verlauf_kopieren)
    ttk.Label(verl, text="Doppelklick kopiert den Eintrag.", foreground=grau).grid(row=2, column=0, sticky="w", pady=(6, 0))
    ttk.Button(verl, text="Kopieren", command=verlauf_kopieren).grid(row=2, column=1, sticky="e", pady=(6, 0), padx=6)
    ttk.Button(verl, text="Verlauf leeren", command=verlauf_leeren).grid(row=2, column=2, sticky="e", pady=(6, 0))
    verl.columnconfigure(0, weight=1)

    # ---------- Fuss ----------
    def speichern():
        belegt = [v for v in belegung.values() if v]
        doppelt = {anzeige(v) for v in belegt if belegt.count(v) > 1}
        if doppelt:
            hinweis.set("Doppelt belegt: " + ", ".join(sorted(doppelt)))
            reiter.select(tast)
            return
        if not (belegung["hotkey"] or belegung["hotkey2"]):
            hinweis.set("Es ist keine Taste zum Diktieren belegt.")
            reiter.select(tast)
            return
        neu = lade_config()
        neu.update({
            "hotkey": belegung["hotkey"],
            "hotkey2": belegung["hotkey2"],
            "tasten": {k: v for k, v in belegung.items() if not k.startswith("hotkey")},
            "modus": modus.get(),
            "sprache": SPRACHEN[sprache.get()],
            "mikrofon": None if mik.get() == STANDARD_MIK else mik.get(),
            "modell": modell.get(),
            "woerter": woerter.get().strip(),
            "sprachbefehle": befehle_an.get(),
            "befehle": {k: [t.strip().lower() for t in var.get().split(",") if t.strip()] for k, var in befehlvar.items()},
            "verlauf": verlauf_an.get(),
            "aktiv": aktiv.get(),
        })
        neu.update({k: var.get() for k, var in schaltervar.items()})
        schreibe_config(neu)
        try:
            plattform.autostart_setzen(auto.get())
        except Exception as e:
            hinweis.set(f"Gespeichert, aber Autostart ließ sich nicht ändern: {e}")
            return
        hinweis.set("Gespeichert.")

    fuss = ttk.Frame(f)
    fuss.grid(row=3, column=0, sticky="ew", pady=(12, 0))
    ttk.Label(fuss, textvariable=hinweis, foreground=grau, wraplength=330, justify="left").grid(row=0, column=0, sticky="w")
    fuss.columnconfigure(0, weight=1)
    ttk.Button(fuss, text="Schließen", command=lambda: schliessen()).grid(row=0, column=1, padx=6)
    ttk.Button(fuss, text="Speichern", command=speichern).grid(row=0, column=2)

    def schliessen():
        PAUSE.unlink(missing_ok=True)
        w.destroy()

    w.protocol("WM_DELETE_WINDOW", schliessen)

    # ---------- laufende Aktualisierung ----------
    def status_aktualisieren():
        laeuft = plattform.diktat_laeuft()
        try:
            an = lade_config()["aktiv"]
        except Exception:
            an = True
        if aktiv.get() != an:  # z. B. ueber das Symbol im Infobereich oder eine Taste umgeschaltet
            aktiv.set(an)
        lage = {}
        if laeuft:
            try:
                lage = json.loads(STATUS_DATEI.read_text(encoding="utf-8"))
            except Exception:
                pass
        if not laeuft:
            farbe, text = "#888888", "Diktat läuft nicht"
        elif lage.get("zustand") == "laden":
            farbe, text = "#888888", "Modell wird geladen ..."
        elif not an:
            farbe, text = "#d09a20", "Diktat läuft, ist aber ausgeschaltet"
        elif lage.get("zustand") == "aufnahme":
            farbe, text = "#dc3232", "Aufnahme läuft"
        else:
            farbe, text = "#3caa5a", "Diktat läuft"
        punkt.itemconfig(kreis, fill=farbe)
        statustext.set(text)
        geraettext.set(f'Erkennung: {lage["geraet"]}' if laeuft and lage.get("geraet") else "")
        startknopf.config(text="Diktat beenden" if laeuft else "Diktat starten")
        verlauf_laden()
        w.after(1000, status_aktualisieren)

    def meldungen_abholen():
        while True:
            try:
                meldungen.get_nowait()()
            except queue.Empty:
                break
        w.after(100, meldungen_abholen)

    status_aktualisieren()
    meldungen_abholen()
    w.mainloop()


if __name__ == "__main__":
    sys.exit(main())
