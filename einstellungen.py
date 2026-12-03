"""Whisper-Diktat: kleines Bedienfenster (Status, An/Aus, Einstellungen).
Speichert in config.json; das laufende Diktat uebernimmt Aenderungen automatisch."""
import ctypes
import json
import subprocess
import sys
import threading
import tkinter as tk
import winreg
from tkinter import ttk

from diktat import CONFIG_DATEI, ORDNER, lade_config

AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_NAME = "WhisperDiktat"
PYTHONW = ORDNER / "venv" / "Scripts" / "pythonw.exe"
STARTBEFEHL = f'"{PYTHONW}" "{ORDNER / "diktat.py"}"'
SPRACHEN = {"Deutsch": "de", "Englisch": "en", "Automatisch erkennen": None}
MODELLE = ["large-v3-turbo", "large-v3", "medium", "small"]
STANDARD_MIK = "Windows-Standardgerät"


def autostart_an():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY) as k:
            winreg.QueryValueEx(k, AUTOSTART_NAME)
            return True
    except OSError:
        return False


def autostart_setzen(an):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if an:
            winreg.SetValueEx(k, AUTOSTART_NAME, 0, winreg.REG_SZ, STARTBEFEHL)
        else:
            try:
                winreg.DeleteValue(k, AUTOSTART_NAME)
            except OSError:
                pass


def mikrofone():
    import sounddevice as sd
    apis = sd.query_hostapis()
    return [d["name"] for d in sd.query_devices()
            if d["max_input_channels"] > 0 and apis[d["hostapi"]]["name"] == "MME"
            and "Soundmapper" not in d["name"]]


def diktat_laeuft():
    k = ctypes.windll.kernel32
    h = k.OpenMutexW(0x00100000, False, "WhisperDiktatEinzelinstanz")
    if h:
        k.CloseHandle(h)
    return bool(h)


def diktat_starten():
    # eine zweite Instanz beendet sich selbst, der Aufruf ist also immer sicher
    subprocess.Popen([str(PYTHONW), str(ORDNER / "diktat.py")], cwd=str(ORDNER))


APP_ID = "WhisperDiktat.Fenster"


def verknuepfungen_anlegen():
    """Legt Startmenue- und Desktop-Verknuepfung mit der App-Kennung des Fensters an.
    Nur damit ordnet Windows das Fenster der Verknuepfung zu, und 'An Taskleiste anheften'
    startet spaeter wirklich dieses Fenster statt des nackten Python."""
    import os
    from pathlib import Path
    try:
        import pythoncom
        from win32com.propsys import propsys, pscon
        from win32com.shell import shell, shellcon
    except ImportError:
        return
    ziele = [
        Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Whisper-Diktat.lnk",
        Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0)) / "Whisper-Diktat.lnk",
    ]
    marke = ORDNER / "verknuepfung.ok"
    if marke.exists() and all(z.exists() for z in ziele[:1]):
        return
    try:
        for ziel in ziele:
            link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None,
                                              pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
            link.SetPath(str(PYTHONW))
            link.SetArguments(f'"{ORDNER / "einstellungen.py"}"')
            link.SetWorkingDirectory(str(ORDNER))
            link.SetIconLocation(str(ORDNER / "symbol.ico"), 0)
            link.SetDescription("Whisper-Diktat")
            eigenschaften = link.QueryInterface(propsys.IID_IPropertyStore)
            eigenschaften.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(APP_ID))
            eigenschaften.Commit()
            link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(ziel), 0)
        marke.write_text("")
    except Exception:
        pass


def schreibe(cfg):
    CONFIG_DATEI.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def main():
    # eigenes Taskleisten-Symbol statt des Python-Symbols
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    verknuepfungen_anlegen()
    cfg = lade_config()
    diktat_starten()

    w = tk.Tk()
    w.title("Whisper-Diktat")
    w.resizable(False, False)
    symbol = ORDNER / "symbol.ico"
    if symbol.exists():
        w.iconbitmap(str(symbol))
    f = ttk.Frame(w, padding=16)
    f.grid()

    # ---------- Kopf: Status und Schalter ----------
    kopf = ttk.Frame(f)
    kopf.grid(row=0, column=0, columnspan=2, sticky="ew")
    punkt = tk.Canvas(kopf, width=16, height=16, highlightthickness=0)
    punkt.grid(row=0, column=0, padx=(0, 8))
    kreis = punkt.create_oval(2, 2, 14, 14, fill="#888", outline="")
    statustext = tk.StringVar()
    ttk.Label(kopf, textvariable=statustext, font=("Segoe UI", 11, "bold")).grid(row=0, column=1, sticky="w")
    kopf.columnconfigure(1, weight=1)
    startknopf = ttk.Button(kopf, width=16)
    startknopf.grid(row=0, column=2, padx=(12, 0))

    aktiv = tk.BooleanVar(value=cfg["aktiv"])

    def aktiv_geklickt():
        aktuell = lade_config()
        aktuell["aktiv"] = aktiv.get()
        schreibe(aktuell)
        cfg["aktiv"] = aktiv.get()

    ttk.Checkbutton(f, text="Diktat eingeschaltet (Taste reagiert)", variable=aktiv,
                    command=aktiv_geklickt).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
    ttk.Separator(f).grid(row=2, column=0, columnspan=2, sticky="ew", pady=12)

    def start_oder_stopp():
        if diktat_laeuft():
            (ORDNER / "beenden.flag").write_text("")
        else:
            diktat_starten()

    startknopf.config(command=start_oder_stopp)

    def status_aktualisieren():
        laeuft = diktat_laeuft()
        try:
            an = lade_config()["aktiv"]
        except Exception:
            an = True
        if aktiv.get() != an:  # z. B. ueber das Symbol im Infobereich umgeschaltet
            aktiv.set(an)
        if not laeuft:
            farbe, text = "#888888", "Diktat läuft nicht"
        elif an:
            farbe, text = "#3caa5a", "Diktat läuft"
        else:
            farbe, text = "#d09a20", "Diktat läuft, ist aber ausgeschaltet"
        punkt.itemconfig(kreis, fill=farbe)
        statustext.set(text)
        startknopf.config(text="Diktat beenden" if laeuft else "Diktat starten")
        w.after(1000, status_aktualisieren)

    # ---------- Einstellungen ----------
    zeile = 3

    def label(text):
        ttk.Label(f, text=text).grid(row=zeile, column=0, sticky="w", pady=5, padx=(0, 12))

    label("Taste")
    taste = tk.StringVar(value=cfg["hotkey"])
    tf = ttk.Frame(f)
    tf.grid(row=zeile, column=1, sticky="w")
    ttk.Entry(tf, textvariable=taste, width=18).grid(row=0, column=0)
    hinweis = tk.StringVar()

    def aufnehmen():
        import keyboard
        hinweis.set("Jetzt Taste (oder Maustaste) drücken ...")

        def warte():
            k = keyboard.read_hotkey(suppress=False)
            taste.set(k)
            hinweis.set(f"Erkannt: {k}")
        threading.Thread(target=warte, daemon=True).start()

    ttk.Button(tf, text="Taste aufnehmen", command=aufnehmen).grid(row=0, column=1, padx=6)
    zeile += 1

    label("Auslösen")
    modus = tk.StringVar(value=cfg["modus"])
    mf = ttk.Frame(f)
    mf.grid(row=zeile, column=1, sticky="w")
    ttk.Radiobutton(mf, text="Halten und sprechen", variable=modus, value="halten").grid(row=0, column=0)
    ttk.Radiobutton(mf, text="Drücken = Start / Stopp", variable=modus, value="umschalten").grid(row=0, column=1, padx=10)
    zeile += 1

    label("Sprache")
    sprache = tk.StringVar(value=next((n for n, c in SPRACHEN.items() if c == cfg["sprache"]), "Deutsch"))
    ttk.Combobox(f, textvariable=sprache, values=list(SPRACHEN), state="readonly", width=30).grid(row=zeile, column=1, sticky="w")
    zeile += 1

    label("Mikrofon")
    mik = tk.StringVar(value=cfg["mikrofon"] or STANDARD_MIK)
    ttk.Combobox(f, textvariable=mik, values=[STANDARD_MIK] + mikrofone(), state="readonly", width=38).grid(row=zeile, column=1, sticky="w")
    zeile += 1

    label("Modell")
    modell = tk.StringVar(value=cfg["modell"])
    ttk.Combobox(f, textvariable=modell, values=MODELLE, state="readonly", width=30).grid(row=zeile, column=1, sticky="w")
    zeile += 1

    label("Eigene Begriffe")
    woerter = tk.StringVar(value=cfg["woerter"])
    ttk.Entry(f, textvariable=woerter, width=41).grid(row=zeile, column=1, sticky="w")
    zeile += 1

    welle = tk.BooleanVar(value=cfg["cursor_symbol"])
    vorschau = tk.BooleanVar(value=cfg["vorschau"])
    befehle = tk.BooleanVar(value=cfg["sprachbefehle"])
    offen = tk.BooleanVar(value=cfg["mikro_offen_halten"])
    toene = tk.BooleanVar(value=cfg["toene"])
    leer = tk.BooleanVar(value=cfg["leerzeichen_anhaengen"])
    auto = tk.BooleanVar(value=autostart_an())
    for text, var in (("Sprachwelle neben dem Mauszeiger anzeigen", welle),
                      ("Erkannten Text schon beim Sprechen anzeigen", vorschau),
                      ("Sprachbefehle: Enter, Löschen, Kopieren, Einfügen ...", befehle),
                      ("Mikrofon offen halten (startet ohne Verzögerung)", offen),
                      ("Signalton bei Start und Stopp", toene),
                      ("Leerzeichen nach dem Text anhängen", leer),
                      ("Mit Windows starten", auto)):
        ttk.Checkbutton(f, text=text, variable=var).grid(row=zeile, column=1, sticky="w", pady=2)
        zeile += 1

    ttk.Label(f, textvariable=hinweis, foreground="#666").grid(row=zeile, column=1, sticky="w")
    zeile += 1

    def speichern():
        neu = lade_config()
        neu.update({
            "hotkey": taste.get().strip().lower() or "ctrl+alt+f9",
            "modus": modus.get(),
            "sprache": SPRACHEN[sprache.get()],
            "mikrofon": None if mik.get() == STANDARD_MIK else mik.get(),
            "modell": modell.get(),
            "woerter": woerter.get().strip(),
            "mikro_offen_halten": offen.get(),
            "toene": toene.get(),
            "cursor_symbol": welle.get(),
            "vorschau": vorschau.get(),
            "sprachbefehle": befehle.get(),
            "leerzeichen_anhaengen": leer.get(),
            "aktiv": aktiv.get(),
        })
        schreibe(neu)
        autostart_setzen(auto.get())
        hinweis.set("Gespeichert.")

    bf = ttk.Frame(f)
    bf.grid(row=zeile, column=0, columnspan=2, sticky="e", pady=(14, 0))
    ttk.Button(bf, text="Schließen", command=w.destroy).grid(row=0, column=0, padx=6)
    ttk.Button(bf, text="Speichern", command=speichern).grid(row=0, column=1)

    status_aktualisieren()
    w.mainloop()


if __name__ == "__main__":
    sys.exit(main())
