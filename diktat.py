"""Whisper-Diktat: Taste halten, sprechen, loslassen -> Text landet am Cursor.

Laeuft komplett lokal: unter Windows mit faster-whisper (Nvidia-Grafikkarte oder CPU),
auf Macs mit Apple-Chip mit mlx-whisper, sonst faster-whisper auf der CPU.
Einstellungen: config.json im selben Ordner. Protokoll: diktat.log.
"""
import collections
import json
import logging
import os
import platform
import queue
import subprocess
import sys
import threading
import time

import plattform
from plattform import MAC, ORDNER

CONFIG_DATEI = ORDNER / "config.json"
LOG_DATEI = ORDNER / "diktat.log"
STATUS_DATEI = ORDNER / "status.json"
VERLAUF_DATEI = ORDNER / "verlauf.json"
VERLAUF_LAENGE = 30

STANDARD = {
    # Diktiertaste: Tastenkombination oder Maustaste, z. B. "ctrl+alt+f9", "f8", "maus_x2", "alt_r"
    "hotkey": "alt_r" if MAC else "ctrl+alt+f9",
    "hotkey2": "",              # zweite Diktiertaste (optional)
    "tasten": {                 # weitere frei belegbare Tasten, leer = nicht belegt
        "an_aus": "",           # Diktat ein-/ausschalten
        "abbrechen": "",        # laufende Aufnahme verwerfen
        "loeschen": "",         # letztes Diktat wieder entfernen
        "nochmal": "",          # letztes Diktat noch einmal einfuegen
        "fenster": "",          # Bedienfenster oeffnen
    },
    "modus": "halten",          # "halten" = Push-to-talk, "umschalten" = 1x druecken Start, 1x Stopp
    "sprache": "de",            # "de", "en", ... oder null fuer automatische Erkennung
    "modell": "large-v3-turbo",
    "mikrofon": None,           # null = Standardgeraet, sonst Teil des Geraetenamens
    "mikro_offen_halten": True, # True = sofort startklar (Mikro dauerhaft geoeffnet), False = erst beim Druecken oeffnen
    "toene": True,              # Piepton bei Start/Stopp
    "cursor_symbol": True,      # kleine Sprachwelle neben dem Mauszeiger
    "aktiv": True,              # Diktat eingeschaltet
    "vorschau": True,           # erkannten Text schon beim Sprechen am Cursor zeigen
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
    "verlauf": True,            # die letzten Diktate lokal merken (verlauf.json)
    "woerter": "",              # Eigennamen/Fachbegriffe, die Whisper kennen soll
}

RATE = 16000
MLX_MODELLE = {"large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
               "large-v3": "mlx-community/whisper-large-v3-mlx",
               "medium": "mlx-community/whisper-medium-mlx",
               "small": "mlx-community/whisper-small-mlx"}


def lade_config():
    cfg = json.loads(json.dumps(STANDARD))
    if CONFIG_DATEI.exists():
        try:
            cfg.update(json.loads(CONFIG_DATEI.read_text(encoding="utf-8-sig")))
            # neu hinzugekommene Befehle und Tasten auch bei aelterer config.json bereitstellen
            cfg["befehle"] = {**STANDARD["befehle"], **(cfg.get("befehle") or {})}
            cfg["tasten"] = {**STANDARD["tasten"], **(cfg.get("tasten") or {})}
        except Exception as e:  # kaputte Datei -> Standardwerte
            logging.error("config.json nicht lesbar: %s", e)
    else:
        schreibe_config(cfg)
    return cfg


def schreibe_config(cfg):
    CONFIG_DATEI.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def lade_verlauf():
    try:
        return json.loads(VERLAUF_DATEI.read_text(encoding="utf-8"))
    except Exception:
        return []


def cuda_pfade_setzen():
    """Die per pip installierten CUDA-DLLs fuer ctranslate2 auffindbar machen."""
    from pathlib import Path
    for sp in sys.path:
        nv = Path(sp) / "nvidia"
        if nv.is_dir():
            for b in nv.glob("*/bin"):
                os.environ["PATH"] = str(b) + os.pathsep + os.environ.get("PATH", "")
                try:
                    os.add_dll_directory(str(b))
                except (OSError, AttributeError):
                    pass


class Erkenner:
    """Kapselt das Whisper-Modell. geraet sagt, worauf gerechnet wird."""

    def __init__(self, cfg):
        self.mlx = None
        self.fw = None
        if MAC and platform.machine() == "arm64":
            try:
                self._mlx_laden(cfg)
                return
            except Exception as e:
                logging.warning("mlx-whisper nicht nutzbar (%s), nehme faster-whisper", e)
                self.mlx = None
        self._fw_laden(cfg)

    def _mlx_laden(self, cfg):
        from concurrent.futures import ThreadPoolExecutor
        self.repo = MLX_MODELLE.get(cfg["modell"], cfg["modell"])
        # MLX rechnet immer im selben Thread: Vorschau und Enderkennung kommen sich so nicht in die Quere
        self.reihe = ThreadPoolExecutor(max_workers=1)

        def laden():
            import mlx_whisper
            import numpy as np
            mlx_whisper.transcribe(np.zeros(RATE, "float32"), path_or_hf_repo=self.repo, language="de")
            return mlx_whisper
        self.mlx = self.reihe.submit(laden).result()
        self.geraet = "Apple-Chip (MLX)"
        logging.info("Modell %s mit MLX geladen", self.repo)

    def _fw_laden(self, cfg):
        cuda_pfade_setzen()
        from faster_whisper import WhisperModel

        def bauen(**kw):
            try:
                # Modell liegt schon auf der Platte: ganz ohne Internetanfrage laden
                return WhisperModel(cfg["modell"], local_files_only=True, **kw)
            except Exception:
                # erster Start mit diesem Modell: einmalig herunterladen
                return WhisperModel(cfg["modell"], **kw)

        if not MAC:
            try:
                self.fw = bauen(device="cuda", compute_type="float16")
                self.geraet = "Grafikkarte"
                logging.info("Modell %s auf der Grafikkarte geladen", cfg["modell"])
                return
            except Exception as e:
                logging.warning("Grafikkarte nicht nutzbar (%s), nehme CPU", e)
        self.fw = bauen(device="cpu", compute_type="int8")
        self.geraet = "Prozessor (langsamer)"
        logging.info("Modell %s auf der CPU geladen", cfg["modell"])

    def transkribiere(self, audio, cfg, schnell=False):
        if self.mlx is not None:
            def rechnen():
                # ohne Sprachpausen-Filter erfindet Whisper bei Stille Text
                if float((audio * audio).mean() ** 0.5) < 0.003:
                    return ""
                ergebnis = self.mlx.transcribe(
                    audio, path_or_hf_repo=self.repo, language=cfg["sprache"] or None,
                    initial_prompt=cfg["woerter"] or None, condition_on_previous_text=False)
                return ergebnis["text"].strip()
            return self.reihe.submit(rechnen).result()
        segmente, _ = self.fw.transcribe(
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
        self.tasten = None
        self.aufnahme = False
        self.stream = None
        self.bloecke = []
        self.vorlauf = []
        self.aktiv = bool(cfg["aktiv"])
        self.pegel = 0.0
        self.zustand = "laden"
        self.vorschau = ""
        self.letzter_text = ""     # zuletzt eingefuegt und noch nicht geloescht
        self.letztes_diktat = ""   # zuletzt erkannt (fuer "noch einmal einfuegen")
        # Zeitpunkte der letzten Tastendruecke/Mausklicks, um zu erkennen,
        # ob seit dem letzten Diktat etwas markiert oder getippt wurde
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
        try:
            STATUS_DATEI.write_text(json.dumps(
                {"zustand": name, "geraet": getattr(self.modell, "geraet", "")}), encoding="utf-8")
        except OSError:
            pass
        if self.icon:
            from PIL import Image, ImageDraw
            img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            ImageDraw.Draw(img).ellipse((6, 6, 58, 58), fill=farben[name])
            self.icon.icon = img
            self.icon.title = texte[name]

    def overlay_schleife(self):
        """Versorgt die Sprachwelle am Mauszeiger (eigener Prozess, siehe overlay.py) mit dem Zustand."""
        prozess = None
        zuletzt = None
        while True:
            time.sleep(0.033)
            an = self.cfg["cursor_symbol"] and self.zustand in ("aufnahme", "arbeit")
            lage = {"z": self.zustand if an else "", "p": round(self.pegel, 4) if an else 0,
                    "t": self.vorschau if an and self.cfg["vorschau"] else ""}
            if lage == zuletzt:
                continue
            try:
                if prozess is None or prozess.poll() is not None:
                    prozess = plattform.starten("overlay.py", stdin=subprocess.PIPE)
                prozess.stdin.write((json.dumps(lage) + "\n").encode("utf-8"))
                prozess.stdin.flush()
                zuletzt = lage
            except Exception:
                logging.exception("Cursor-Symbol nicht verfuegbar")
                prozess = None
                time.sleep(5)

    def ton(self, hz):
        if self.cfg["toene"]:
            plattform.ton(hz)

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

    def aufnahme_beenden(self):
        """Beendet die Aufnahme und gibt den Ton zurueck (None, wenn keine lief)."""
        import numpy as np
        with self.sperre:
            if not self.aufnahme:
                return None
            self.aufnahme = False
            if not self.cfg["mikro_offen_halten"]:
                self.stream.stop()
                self.stream.close()
                self.stream = None
            return np.concatenate(self.bloecke)[:, 0] if self.bloecke else np.zeros(0, "float32")

    def stopp(self):
        audio = self.aufnahme_beenden()
        if audio is None:
            return
        self.ton(660)
        logging.info("Aufnahme gestoppt (%.1f s)", len(audio) / RATE)
        if len(audio) < RATE * 0.3:
            self.status("bereit")
            return
        self.status("arbeit")
        self.auftraege.put(audio)

    def abbrechen(self):
        if self.aufnahme_beenden() is not None:
            self.ton(300)
            self.status("bereit")
            logging.info("Aufnahme verworfen")

    # ---------- Verarbeitung ----------
    def arbeiter(self):
        self.modell = Erkenner(self.cfg)
        if self.cfg["mikro_offen_halten"] and self.aktiv:
            self.stream_oeffnen()
        self.status("bereit")
        self.ton(1000)
        while True:
            audio = self.auftraege.get()
            if isinstance(audio, str):  # "modell": anderes Modell in den Einstellungen gewaehlt
                self.modell = None
                self.status("laden")
                self.modell = Erkenner(self.cfg)
                self.status("bereit")
                continue
            try:
                t = time.time()
                text = self.modell.transkribiere(audio, self.cfg)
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
        if not self.cfg["sprachbefehle"]:
            return False
        gesagt = re.sub(r"[^a-zäöüß ]", "", text.lower()).strip()
        befehl = next((name for name, worte in self.cfg["befehle"].items() if gesagt in worte), None)
        if befehl is None:
            return False
        self.tasten.zusatztasten_frei()
        einfach = {"enter": "enter", "neue_zeile": "shift+enter", "kopieren": "mod+c",
                   "einfuegen": "mod+v", "ausschneiden": "mod+x", "alles_markieren": "mod+a"}
        if befehl in einfach:
            self.tasten.senden(einfach[befehl])
        elif befehl == "loeschen":
            # Wurde seit dem letzten Diktat geklickt oder getippt (z. B. Text markiert)?
            # Die Zusatztasten des Hotkeys kommen kurz vor dem Start und zaehlen nicht mit.
            beruehrt = any(self.einfuege_zeit < t < self.start_zeit - 0.25 for t in list(self.eingaben))
            if self.letzter_text and not beruehrt:
                self.tasten.senden("backspace", len(self.letzter_text))
                befehl = "loeschen (letztes Diktat)"
            else:
                self.tasten.senden("delete")  # entfernt die Markierung
                befehl = "loeschen (Markierung)"
            self.letzter_text = ""
        logging.info("Sprachbefehl: %s", befehl)
        self.ton(1200)
        return True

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
                text = self.modell.transkribiere(audio, self.cfg, schnell=True)
            except Exception:
                logging.exception("Fehler bei der Vorschau")
                continue
            if self.aufnahme:
                self.vorschau = text

    def einfuegen(self, text, merken=True):
        import pyperclip
        if merken:
            if self.cfg["leerzeichen_anhaengen"]:
                text += " "
            self.letztes_diktat = text
            if self.cfg["verlauf"]:
                eintraege = lade_verlauf()
                eintraege.insert(0, {"zeit": time.strftime("%d.%m. %H:%M"), "text": text.strip()})
                try:
                    VERLAUF_DATEI.write_text(json.dumps(eintraege[:VERLAUF_LAENGE], indent=1, ensure_ascii=False),
                                             encoding="utf-8")
                except OSError:
                    pass
        self.letzter_text = text
        try:
            alt = pyperclip.paste()
        except Exception:
            alt = None
        pyperclip.copy(text)
        time.sleep(0.05)
        self.tasten.zusatztasten_frei()
        self.tasten.senden("mod+v")
        time.sleep(0.4)
        if alt is not None:
            pyperclip.copy(alt)
        self.einfuege_zeit = time.time()

    # ---------- Tastenaktionen ----------
    def letztes_loeschen(self):
        if self.letzter_text:
            self.tasten.zusatztasten_frei()
            self.tasten.senden("backspace", len(self.letzter_text))
            self.letzter_text = ""
            self.ton(1200)

    def nochmal_einfuegen(self):
        if self.letztes_diktat:
            self.einfuegen(self.letztes_diktat, merken=False)

    def letztes_kopieren(self):
        import pyperclip
        if self.letztes_diktat:
            pyperclip.copy(self.letztes_diktat.strip())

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
        schreibe_config(self.cfg)
        self.ton(1000 if self.aktiv else 400)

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
        plattform.starten("einstellungen.py")

    def config_beobachten(self):
        """Uebernimmt Aenderungen aus dem Bedienfenster ohne Neustart."""
        stand = CONFIG_DATEI.stat().st_mtime
        pause = ORDNER / "pause.flag"
        beenden = ORDNER / "beenden.flag"
        beenden.unlink(missing_ok=True)
        pause.unlink(missing_ok=True)
        while True:
            time.sleep(0.3)
            if beenden.exists():  # "Diktat beenden" im Bedienfenster
                beenden.unlink(missing_ok=True)
                logging.info("Beendet ueber das Bedienfenster")
                self.icon.stop()
                return
            if pause.exists():
                # im Bedienfenster wird gerade eine Taste aufgenommen: solange nichts abfangen
                self.tasten.belegen([])
                ende = time.time() + 30
                while pause.exists() and time.time() < ende:
                    time.sleep(0.1)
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
        halten = self.cfg["modus"] == "halten"

        def umschalten():
            self.stopp() if self.aufnahme else self.start()

        liste = []
        for taste in (self.cfg["hotkey"], self.cfg.get("hotkey2")):
            if taste:
                liste.append((taste, self.start, self.stopp) if halten else (taste, umschalten, None))
        aktionen = {"an_aus": self.aktiv_umschalten, "abbrechen": self.abbrechen,
                    "loeschen": self.letztes_loeschen, "nochmal": self.nochmal_einfuegen,
                    "fenster": self.einstellungen_oeffnen}
        for name, aktion in aktionen.items():
            taste = self.cfg["tasten"].get(name)
            if taste:
                # beim Loslassen ausfuehren, damit gesendete Tasten nicht mit der Belegung kollidieren
                liste.append((taste, None, aktion))
        self.tasten.belegen(liste)
        logging.info("Tasten aktiv: %s (%s)", ", ".join(t for t, _, _ in liste) or "keine",
                     "halten" if halten else "umschalten")

    # ---------- Start ----------
    def laufen(self):
        import pystray
        from PIL import Image
        menue = pystray.Menu(
            pystray.MenuItem("Diktat aktiv", lambda: self.aktiv_umschalten(), checked=lambda _: self.aktiv),
            pystray.MenuItem("Einstellungen ...", lambda: self.einstellungen_oeffnen(), default=True),
            pystray.MenuItem("Letztes Diktat kopieren", lambda: self.letztes_kopieren()),
            pystray.MenuItem("Protokoll öffnen", lambda: plattform.oeffnen(LOG_DATEI)),
            pystray.MenuItem("Beenden", lambda: self.icon.stop()),
        )
        self.icon = pystray.Icon("whisper-diktat", Image.new("RGBA", (64, 64)), "Whisper-Diktat", menue)

        def bereit(icon):
            icon.visible = True
            self.status("laden")
            try:
                self.tasten = plattform.Tasten()
                self.tasten.beobachter = lambda: self.eingaben.append(time.time())
                self.hotkey_einrichten()
            except Exception:
                logging.exception("Tasten lassen sich nicht abfangen")
            threading.Thread(target=self.arbeiter, daemon=True).start()
            threading.Thread(target=self.config_beobachten, daemon=True).start()
            threading.Thread(target=self.overlay_schleife, daemon=True).start()
            threading.Thread(target=self.vorschau_schleife, daemon=True).start()

        self.icon.run(setup=bereit)
        try:
            STATUS_DATEI.unlink(missing_ok=True)
        except OSError:
            pass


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
        modell = Erkenner(cfg)
        t = time.time()
        print(modell.transkribiere(audio, cfg))
        print("Dauer: %.2f s (%s)" % (time.time() - t, modell.geraet))
        return

    instanz = plattform.einzelinstanz()  # nur eine Instanz zulassen
    if instanz is None:
        return
    try:
        Diktat(cfg).laufen()
    except Exception:
        logging.exception("Abbruch")


if __name__ == "__main__":
    main()
