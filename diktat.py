"""Whisper-Diktat: Taste halten, sprechen, loslassen -> Text landet am Cursor.

Laeuft komplett lokal (faster-whisper auf der Grafikkarte).
Einstellungen: config.json im selben Ordner. Protokoll: diktat.log.
"""
import ctypes
import json
import logging
import os
import queue
import sys
import threading
import time
from pathlib import Path

ORDNER = Path(__file__).resolve().parent
CONFIG_DATEI = ORDNER / "config.json"
LOG_DATEI = ORDNER / "diktat.log"

STANDARD = {
    "hotkey": "ctrl+alt+f9",           # Taste, die die Maus sendet
    "modus": "halten",          # "halten" = Push-to-talk, "umschalten" = 1x druecken Start, 1x Stopp
    "sprache": "de",            # "de", "en", ... oder null fuer automatische Erkennung
    "modell": "large-v3-turbo",
    "mikrofon": None,           # null = Windows-Standardgeraet, sonst Teil des Geraetenamens
    "mikro_offen_halten": True, # True = sofort startklar (Mikro dauerhaft geoeffnet), False = erst beim Druecken oeffnen
    "toene": True,              # Piepton bei Start/Stopp
    "cursor_symbol": True,      # kleine Sprachwelle neben dem Mauszeiger
    "aktiv": True,              # Diktat eingeschaltet
    "vorschau": True,          # erkannten Text schon beim Sprechen am Cursor zeigen
    "sprachbefehle": True,      # Aufnahme, die NUR aus einem Befehl besteht, fuehrt ihn aus
    "befehle": {
        "enter": ["enter", "enter drücken", "absenden", "abschicken"],
        "loeschen": ["löschen", "lösch das", "text löschen", "rückgängig"],
        "neue_zeile": ["neue zeile", "neuer absatz"],
        "kopieren": ["kopieren", "kopier das", "kopiere das"],
        "einfuegen": ["einfügen", "füg das ein", "füge das ein"],
        "ausschneiden": ["ausschneiden", "schneid das aus"],
        "alles_markieren": ["alles markieren", "alles auswählen"],
    },
    "leerzeichen_anhaengen": True,
    "woerter": "",              # Eigennamen/Fachbegriffe, die Whisper kennen soll
}

RATE = 16000


def lade_config():
    cfg = dict(STANDARD)
    if CONFIG_DATEI.exists():
        try:
            cfg.update(json.loads(CONFIG_DATEI.read_text(encoding="utf-8-sig")))
            # neu hinzugekommene Sprachbefehle auch bei aelterer config.json bereitstellen
            cfg["befehle"] = {**STANDARD["befehle"], **(cfg.get("befehle") or {})}
        except Exception as e:  # kaputte Datei -> Standardwerte
            logging.error("config.json nicht lesbar: %s", e)
    else:
        CONFIG_DATEI.write_text(json.dumps(STANDARD, indent=2, ensure_ascii=False), encoding="utf-8")
    return cfg


def cuda_pfade_setzen():
    """Die per pip installierten CUDA-DLLs fuer ctranslate2 auffindbar machen."""
    for sp in sys.path:
        nv = Path(sp) / "nvidia"
        if nv.is_dir():
            for b in nv.glob("*/bin"):
                os.environ["PATH"] = str(b) + os.pathsep + os.environ.get("PATH", "")
                try:
                    os.add_dll_directory(str(b))
                except OSError:
                    pass


def lade_modell(cfg):
    cuda_pfade_setzen()
    from faster_whisper import WhisperModel
    def bauen(**kw):
        try:
            # Modell liegt schon auf der Platte: ganz ohne Internetanfrage laden
            return WhisperModel(cfg["modell"], local_files_only=True, **kw)
        except Exception:
            # erster Start mit diesem Modell: einmalig herunterladen
            return WhisperModel(cfg["modell"], **kw)

    try:
        m = bauen(device="cuda", compute_type="float16")
        logging.info("Modell %s auf der Grafikkarte geladen", cfg["modell"])
        return m
    except Exception as e:
        logging.warning("Grafikkarte nicht nutzbar (%s), nehme CPU", e)
        return bauen(device="cpu", compute_type="int8")


def transkribiere(modell, audio, cfg, schnell=False):
    segmente, _ = modell.transcribe(
        audio,
        language=cfg["sprache"] or None,
        beam_size=1 if schnell else 5,
        vad_filter=True,
        condition_on_previous_text=False,
        initial_prompt=cfg["woerter"] or None,
    )
    return " ".join(s.text.strip() for s in segmente).strip()


class Diktat:
    def __init__(self, cfg):
        self.cfg = cfg
        self.modell = None
        self.aufnahme = False
        self.stream = None
        self.bloecke = []
        self.vorlauf = []
        self.aktiv = bool(cfg["aktiv"])
        self.pegel = 0.0
        self.zustand = "laden"
        self.vorschau = ""
        self.letzter_text = ""
        # Zeitpunkte der letzten Tastendruecke/Mausklicks, um zu erkennen,
        # ob seit dem letzten Diktat etwas markiert oder getippt wurde
        import collections
        self.eingaben = collections.deque(maxlen=200)
        self.start_zeit = 0.0
        self.einfuege_zeit = 0.0
        self.auftraege = queue.Queue()
        self.icon = None
        self.sperre = threading.Lock()

    # ---------- Anzeige ----------
    def status(self, name):
        if name == "bereit" and not self.aktiv:
            name = "aus"
        self.zustand = name
        farben = {"laden": (120, 120, 120), "bereit": (60, 170, 90), "aus": (70, 70, 70),
                  "aufnahme": (220, 50, 50), "arbeit": (230, 170, 30)}
        texte = {"laden": "Whisper-Diktat: lade Modell ...", "bereit": "Whisper-Diktat: bereit",
                 "aus": "Whisper-Diktat: ausgeschaltet",
                 "aufnahme": "Whisper-Diktat: Aufnahme", "arbeit": "Whisper-Diktat: schreibe ..."}
        if self.icon:
            from PIL import Image, ImageDraw
            img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            ImageDraw.Draw(img).ellipse((6, 6, 58, 58), fill=farben[name])
            self.icon.icon = img
            self.icon.title = texte[name]

    def cursor_symbol(self):
        """Kleine Sprachwelle, die waehrend Aufnahme/Erkennung dem Mauszeiger folgt."""
        import math
        import tkinter as tk
        try:
            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            durchsichtig = "#010203"
            root.config(bg=durchsichtig)
            root.attributes("-transparentcolor", durchsichtig)
            breite, hoehe, anzahl = 48, 26, 8
            c = tk.Canvas(root, width=breite, height=hoehe, bg=durchsichtig, highlightthickness=0)
            c.pack()
            root.withdraw()
            root.update_idletasks()
            # Fenster nimmt weder Fokus noch Klicks an und taucht nicht in der Taskleiste auf
            u = ctypes.windll.user32
            hwnd = u.GetParent(root.winfo_id())
            u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x08000000 | 0x20 | 0x80 | 0x80000)
            from tkinter import font as tkfont
            schrift = tkfont.Font(root=root, family="Segoe UI", size=9)
            werte = [0.0] * anzahl
            sichtbar = [False]

            def tick():
                z = self.zustand
                if self.cfg["cursor_symbol"] and z in ("aufnahme", "arbeit"):
                    root.geometry("+%d+%d" % (root.winfo_pointerx() + 16, root.winfo_pointery() + 18))
                    if not sichtbar[0]:
                        root.deiconify()
                        root.attributes("-topmost", True)
                        sichtbar[0] = True
                    if z == "aufnahme":
                        werte.pop(0)
                        werte.append(min(1.0, self.pegel * 14))
                        farbe = "#ff5050"
                    else:
                        t = time.time()
                        werte[:] = [0.35 + 0.3 * math.sin(t * 8 + i * 0.9) for i in range(anzahl)]
                        farbe = "#f0b428"
                    # Live-Vorschau: das Ende des bisher erkannten Satzes rechts neben der Welle
                    satz = self.vorschau if self.cfg["vorschau"] else ""
                    if len(satz) > 70:
                        satz = "…" + satz[-70:]
                    gesamt = breite + (schrift.measure(satz) + 12 if satz else 0)
                    c.config(width=gesamt)
                    c.delete("all")
                    r = hoehe // 2
                    c.create_oval(0, 0, hoehe, hoehe, fill="#1c1c1c", outline="")
                    c.create_oval(gesamt - hoehe, 0, gesamt, hoehe, fill="#1c1c1c", outline="")
                    c.create_rectangle(r, 0, gesamt - r, hoehe + 1, fill="#1c1c1c", outline="")
                    if satz:
                        c.create_text(breite - 2, hoehe / 2, text=satz, anchor="w", fill="#f2f2f2", font=schrift)
                    for i, v in enumerate(werte):
                        h = 3 + v * (hoehe - 11)
                        x = 8.5 + i * 4.5
                        c.create_line(x, hoehe / 2 - h / 2, x, hoehe / 2 + h / 2,
                                      fill=farbe, width=3, capstyle="round")
                elif sichtbar[0]:
                    root.withdraw()
                    sichtbar[0] = False
                    werte[:] = [0.0] * anzahl
                root.after(33, tick)

            tick()
            root.mainloop()
        except Exception:
            logging.exception("Cursor-Symbol nicht verfuegbar")

    def ton(self, hz):
        if self.cfg["toene"]:
            import winsound
            threading.Thread(target=winsound.Beep, args=(hz, 90), daemon=True).start()

    # ---------- Aufnahme ----------
    def mikrofon(self):
        import sounddevice as sd
        name = self.cfg["mikrofon"]
        if not name:
            return None
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] > 0 and name.lower() in d["name"].lower():
                return i
        logging.warning("Mikrofon '%s' nicht gefunden, nehme Standardgeraet", name)
        return None

    def audio_block(self, data, *_):
        if self.aufnahme:
            self.bloecke.append(data.copy())
            self.pegel = float((data * data).mean() ** 0.5)
        else:
            # kleiner Vorlauf, damit die erste Silbe nicht fehlt
            self.vorlauf.append(data.copy())
            while sum(len(b) for b in self.vorlauf) > RATE * 0.3:
                self.vorlauf.pop(0)

    def stream_oeffnen(self):
        import sounddevice as sd
        if self.stream is not None:
            return True
        try:
            self.stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                                         device=self.mikrofon(), callback=self.audio_block)
            self.stream.start()
            return True
        except Exception as e:
            logging.error("Mikrofon laesst sich nicht oeffnen: %s", e)
            self.stream = None
            return False

    def start(self):
        with self.sperre:
            if self.aufnahme or self.modell is None or not self.aktiv:
                return
            if not self.stream_oeffnen():
                self.ton(200)
                return
            self.bloecke = list(self.vorlauf)
            self.vorlauf = []
            self.vorschau = ""
            self.start_zeit = time.time()
            self.aufnahme = True
        self.status("aufnahme")
        self.ton(880)
        logging.info("Aufnahme gestartet")

    def stopp(self):
        import numpy as np
        with self.sperre:
            if not self.aufnahme:
                return
            self.aufnahme = False
            if not self.cfg["mikro_offen_halten"]:
                self.stream.stop()
                self.stream.close()
                self.stream = None
            audio = np.concatenate(self.bloecke)[:, 0] if self.bloecke else np.zeros(0, "float32")
        self.ton(660)
        logging.info("Aufnahme gestoppt (%.1f s)", len(audio) / RATE)
        if len(audio) < RATE * 0.3:
            self.status("bereit")
            return
        self.status("arbeit")
        self.auftraege.put(audio)

    # ---------- Verarbeitung ----------
    def arbeiter(self):
        self.modell = lade_modell(self.cfg)
        if self.cfg["mikro_offen_halten"]:
            self.stream_oeffnen()
        self.status("bereit")
        self.ton(1000)
        while True:
            audio = self.auftraege.get()
            if isinstance(audio, str):  # "modell": anderes Modell in den Einstellungen gewaehlt
                self.status("laden")
                self.modell = None
                self.modell = lade_modell(self.cfg)
                self.status("bereit")
                continue
            try:
                t = time.time()
                text = transkribiere(self.modell, audio, self.cfg)
                logging.info("Erkannt in %.2f s: %d Zeichen", time.time() - t, len(text))
                if text and not self.befehl_ausfuehren(text):
                    self.einfuegen(text)
            except Exception:
                logging.exception("Fehler bei der Erkennung")
            if not self.aufnahme:
                self.status("bereit")

    def befehl_ausfuehren(self, text):
        """True, wenn die Aufnahme nur aus einem Sprachbefehl bestand und ausgefuehrt wurde."""
        import re
        import keyboard
        if not self.cfg["sprachbefehle"]:
            return False
        gesagt = re.sub(r"[^a-zäöüß ]", "", text.lower()).strip()
        befehl = next((name for name, worte in self.cfg["befehle"].items() if gesagt in worte), None)
        if befehl is None:
            return False
        if befehl == "enter":
            keyboard.send("enter")
        elif befehl == "neue_zeile":
            keyboard.send("shift+enter")
        elif befehl == "kopieren":
            keyboard.send("ctrl+c")
        elif befehl == "einfuegen":
            keyboard.send("ctrl+v")
        elif befehl == "ausschneiden":
            keyboard.send("ctrl+x")
        elif befehl == "alles_markieren":
            keyboard.send("ctrl+a")
        elif befehl == "loeschen":
            # Wurde seit dem letzten Diktat geklickt oder getippt (z. B. Text markiert)?
            # Die Zusatztasten des Hotkeys kommen kurz vor dem Start und zaehlen nicht mit.
            beruehrt = any(self.einfuege_zeit < t < self.start_zeit - 0.25 for t in self.eingaben)
            if self.letzter_text and not beruehrt:
                for _ in range(len(self.letzter_text)):
                    keyboard.send("backspace")
                befehl = "loeschen (letztes Diktat)"
            else:
                keyboard.send("delete")  # entfernt die Markierung
                befehl = "loeschen (Markierung)"
            self.letzter_text = ""
        logging.info("Sprachbefehl: %s", befehl)
        self.ton(1200)
        return True

    def maus_beobachten(self):
        """Merkt sich Klicks der linken Maustaste (damit laesst sich Text markieren)."""
        unten = False
        while True:
            time.sleep(0.02)
            jetzt = bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
            if jetzt and not unten:
                self.eingaben.append(time.time())
            unten = jetzt

    def vorschau_schleife(self):
        """Erkennt waehrend der Aufnahme laufend den bisherigen Ton fuer die Anzeige am Cursor."""
        import numpy as np
        while True:
            time.sleep(0.15)
            if not (self.aufnahme and self.cfg["vorschau"] and self.modell is not None):
                continue
            bloecke = list(self.bloecke)
            if sum(len(b) for b in bloecke) < RATE * 0.8:
                continue
            audio = np.concatenate(bloecke)[:, 0][-RATE * 25:]  # hoechstens die letzten 25 s
            try:
                text = transkribiere(self.modell, audio, self.cfg, schnell=True)
            except Exception:
                logging.exception("Fehler bei der Vorschau")
                continue
            if self.aufnahme:
                self.vorschau = text

    def einfuegen(self, text):
        import keyboard
        import pyperclip
        if self.cfg["leerzeichen_anhaengen"]:
            text += " "
        self.letzter_text = text
        try:
            alt = pyperclip.paste()
        except Exception:
            alt = None
        pyperclip.copy(text)
        time.sleep(0.05)
        keyboard.send("ctrl+v")
        time.sleep(0.4)
        if alt is not None:
            pyperclip.copy(alt)
        self.einfuege_zeit = time.time()

    # ---------- Hotkey ----------
    def stream_schliessen(self):
        with self.sperre:
            if self.stream is not None and not self.aufnahme:
                self.stream.stop()
                self.stream.close()
                self.stream = None
                self.vorlauf = []

    def aktiv_umschalten(self):
        self.aktiv_setzen(not self.aktiv)
        self.cfg["aktiv"] = self.aktiv
        CONFIG_DATEI.write_text(json.dumps(self.cfg, indent=2, ensure_ascii=False), encoding="utf-8")

    def aktiv_setzen(self, wert):
        self.aktiv = wert
        if self.aktiv:
            if self.cfg["mikro_offen_halten"] and self.modell is not None:
                self.stream_oeffnen()
        else:
            self.stopp()
            self.stream_schliessen()
        if self.modell is not None:
            self.status("bereit")
        logging.info("Diktat %s", "eingeschaltet" if self.aktiv else "ausgeschaltet")

    def einstellungen_oeffnen(self):
        import subprocess
        subprocess.Popen([sys.executable, str(ORDNER / "einstellungen.py")], cwd=str(ORDNER))

    def config_beobachten(self):
        """Uebernimmt Aenderungen aus dem Einstellungsfenster ohne Neustart."""
        import keyboard
        stand = CONFIG_DATEI.stat().st_mtime
        pause = ORDNER / "pause.flag"
        beenden = ORDNER / "beenden.flag"
        beenden.unlink(missing_ok=True)
        while True:
            time.sleep(1)
            if beenden.exists():  # "Diktat beenden" im Einstellungsfenster
                beenden.unlink(missing_ok=True)
                logging.info("Beendet ueber das Einstellungsfenster")
                self.icon.stop()
                return
            if pause.exists():
                # Einstellungsfenster sendet gleich F13 an die Maus-Software: Taste solange freigeben
                keyboard.unhook_all()
                ende = time.time() + 30
                while pause.exists() and time.time() < ende:
                    time.sleep(0.5)
                pause.unlink(missing_ok=True)
                self.hotkey_einrichten()
            try:
                neu = CONFIG_DATEI.stat().st_mtime
            except OSError:
                continue
            if neu == stand or self.aufnahme:
                continue
            stand = neu
            alt, self.cfg = self.cfg, lade_config()
            try:
                keyboard.unhook_all()
            except Exception:
                pass
            self.hotkey_einrichten()
            self.stream_schliessen()
            if bool(self.cfg["aktiv"]) != self.aktiv:
                self.aktiv_setzen(bool(self.cfg["aktiv"]))
            if self.aktiv and self.cfg["mikro_offen_halten"] and self.modell is not None:
                self.stream_oeffnen()
            if alt["modell"] != self.cfg["modell"]:
                self.auftraege.put("modell")
            logging.info("Einstellungen neu geladen")

    def hotkey_einrichten(self):
        import keyboard
        taste = self.cfg["hotkey"]
        halten = self.cfg["modus"] == "halten"
        keyboard.hook(lambda e: self.eingaben.append(time.time()) if e.event_type == "down" else None)

        if halten:
            # "ctrl+alt+shift+f9" -> Haupttaste f9, Zusatztasten muessen beim Druecken gehalten sein
            *zusatz, haupt = [t.strip() for t in taste.split("+")]
            gedrueckt = {"an": False}

            def ereignis(e):
                # Rueckgabe True = Taste an andere Programme durchlassen, False = schlucken
                if e.event_type == "down":
                    if gedrueckt["an"]:
                        return False  # Tastenwiederholung
                    if not all(keyboard.is_pressed(z) for z in zusatz):
                        return True
                    gedrueckt["an"] = True
                    self.start()
                    return False
                if gedrueckt["an"]:
                    gedrueckt["an"] = False
                    self.stopp()
                    return False
                return True
            keyboard.hook_key(haupt, ereignis, suppress=True)
        else:
            def umschalten():
                self.stopp() if self.aufnahme else self.start()
            keyboard.add_hotkey(taste, umschalten, suppress=True)
        logging.info("Hotkey '%s' aktiv (%s)", taste, "halten" if halten else "umschalten")

    # ---------- Start ----------
    def laufen(self):
        import pystray
        from PIL import Image
        menue = pystray.Menu(
            pystray.MenuItem("Diktat aktiv", lambda: self.aktiv_umschalten(), checked=lambda _: self.aktiv),
            pystray.MenuItem("Einstellungen ...", lambda: self.einstellungen_oeffnen(), default=True),
            pystray.MenuItem("Protokoll öffnen", lambda: os.startfile(LOG_DATEI)),
            pystray.MenuItem("Beenden", lambda: self.icon.stop()),
        )
        self.icon = pystray.Icon("whisper-diktat", Image.new("RGBA", (64, 64)), "Whisper-Diktat", menue)

        def bereit(icon):
            icon.visible = True
            self.status("laden")
            self.hotkey_einrichten()
            threading.Thread(target=self.arbeiter, daemon=True).start()
            threading.Thread(target=self.config_beobachten, daemon=True).start()
            threading.Thread(target=self.cursor_symbol, daemon=True).start()
            threading.Thread(target=self.vorschau_schleife, daemon=True).start()
            threading.Thread(target=self.maus_beobachten, daemon=True).start()

        self.icon.run(setup=bereit)


def main():
    logging.basicConfig(filename=LOG_DATEI, level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")
    for h in logging.getLogger().handlers:
        h.addFilter(lambda r: not r.name.startswith(("httpx", "huggingface_hub", "faster_whisper")))
    cfg = lade_config()

    # Testmodus: python diktat.py --datei aufnahme.wav
    if len(sys.argv) == 3 and sys.argv[1] == "--datei":
        logging.getLogger().addHandler(logging.StreamHandler())
        import wave
        import numpy as np
        with wave.open(sys.argv[2]) as w:
            roh = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
            roh = roh.reshape(-1, w.getnchannels())[:, 0].astype("float32") / 32768
            quelle = w.getframerate()
        ziel = np.arange(0, len(roh), quelle / RATE)
        audio = np.interp(ziel, np.arange(len(roh)), roh).astype("float32")
        modell = lade_modell(cfg)
        t = time.time()
        print(transkribiere(modell, audio, cfg))
        print("Dauer: %.2f s" % (time.time() - t))
        return

    # Nur eine Instanz zulassen
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "WhisperDiktatEinzelinstanz")
    if ctypes.windll.kernel32.GetLastError() == 183:
        return
    try:
        Diktat(cfg).laufen()
    except Exception:
        logging.exception("Abbruch")
    finally:
        ctypes.windll.kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    main()
