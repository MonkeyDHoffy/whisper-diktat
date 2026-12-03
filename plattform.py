"""Alles, was sich zwischen Windows und macOS unterscheidet:
Tasten und Maustasten abfangen/senden, Toene, Einzelinstanz, Autostart, Verknuepfungen."""
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

ORDNER = Path(__file__).resolve().parent
MAC = sys.platform == "darwin"
WIN = sys.platform == "win32"
MOD = "cmd" if MAC else "ctrl"  # Zusatztaste fuer Kopieren/Einfuegen
APP_ID = "WhisperDiktat.Fenster"
MAC_APP = Path.home() / "Applications" / "Whisper-Diktat.app"

FAMILIEN = ("ctrl", "alt", "shift", "cmd")
ALIAS = {"strg": "ctrl", "control": "ctrl", "umschalt": "shift", "windows": "cmd", "win": "cmd",
         "linke windows": "cmd_l", "rechte windows": "cmd_r", "option": "alt", "command": "cmd",
         "return": "enter", "eingabe": "enter", "escape": "esc", "leertaste": "space",
         "alt gr": "alt_r", "altgr": "alt_r", "alt_gr": "alt_r"}

# Windows: virtuelle Tastencodes -> Namen (unbekannte Tasten heissen "vk<Nummer>")
VK = {0x08: "backspace", 0x09: "tab", 0x0D: "enter", 0x13: "pause", 0x14: "caps_lock", 0x1B: "esc",
      0x20: "space", 0x21: "page_up", 0x22: "page_down", 0x23: "end", 0x24: "home", 0x25: "left",
      0x26: "up", 0x27: "right", 0x28: "down", 0x2C: "print_screen", 0x2D: "insert", 0x2E: "delete",
      0x5B: "cmd_l", 0x5C: "cmd_r", 0x5D: "menu", 0x90: "num_lock", 0x91: "scroll_lock",
      0xA0: "shift_l", 0xA1: "shift_r", 0xA2: "ctrl_l", 0xA3: "ctrl_r", 0xA4: "alt_l", 0xA5: "alt_r"}
VK.update({c: chr(c).lower() for c in range(0x30, 0x3A)})
VK.update({c: chr(c).lower() for c in range(0x41, 0x5B)})
VK.update({0x60 + i: "num%d" % i for i in range(10)})
VK.update({0x70 + i: "f%d" % (i + 1) for i in range(24)})
NAME_VK = {n: c for c, n in VK.items()}
FAMILIEN_VK = {"ctrl": [0x11], "alt": [0x12], "shift": [0x10], "cmd": [0x5B, 0x5C]}


def zerlegen(kombi):
    """'Strg+Alt+F9' -> ['ctrl', 'alt', 'f9']"""
    teile = [t.strip().lower() for t in (kombi or "").split("+")]
    return [ALIAS.get(t, t) for t in teile if t]


def familie(name):
    kopf = name.split("_")[0]
    return kopf if kopf in FAMILIEN else None


def passt(wunsch, name):
    """'ctrl' passt auf linke und rechte Strg-Taste, 'alt_r' nur auf die rechte."""
    return wunsch == name or wunsch == familie(name)


def anzeige(kombi):
    """Lesbarer Name einer Belegung fuer das Bedienfenster."""
    if not kombi:
        return "(nicht belegt)"
    namen = {"ctrl": "Ctrl" if MAC else "Strg", "alt": "Option" if MAC else "Alt", "shift": "Umschalt",
             "cmd": "Cmd" if MAC else "Win", "enter": "Enter", "esc": "Esc", "space": "Leertaste",
             "backspace": "Rücktaste", "delete": "Entf", "maus_mitte": "Mittlere Maustaste",
             "maus_x1": "Maustaste 4", "maus_x2": "Maustaste 5"}
    teile = []
    for t in zerlegen(kombi):
        seite = ""
        if familie(t) and "_" in t:
            t, s = t.split("_")
            seite = " rechts" if s == "r" else " links"
        if t.startswith("maus_") and t not in namen:
            teile.append("Maustaste " + t[5:])
        elif t.startswith("vk"):
            teile.append("Taste " + t[2:])
        else:
            teile.append(namen.get(t, t.upper() if len(t) <= 3 else t.replace("_", " ").title()) + seite)
    return " + ".join(teile)


class Tasten:
    """Faengt Tasten und Maustasten systemweit ab und sendet Tastendruecke.

    belegen([(kombi, bei_druecken, bei_loslassen), ...]) legt fest, worauf reagiert wird.
    Unter Windows werden belegte Tasten geschluckt, unter macOS laufen sie zusaetzlich
    an das aktive Programm durch (dort am besten eine sonst wirkungslose Taste nehmen)."""

    def __init__(self):
        from pynput import keyboard, mouse
        self.belegungen = []
        self.gehalten = {}
        self.unten = set()
        self.beobachter = None      # wird bei jeder echten Taste / jedem Linksklick gerufen
        self._aufnahme = None
        self._aufn_zusatz = []
        self._arbeit = queue.Queue()
        self._kb = keyboard.Controller()
        threading.Thread(target=self._abarbeiten, daemon=True).start()

        if WIN:
            def tastatur(msg, data):
                echt = not data.flags & 0x10  # nicht von einem Programm erzeugt
                if self._ereignis(VK.get(data.vkCode, "vk%d" % data.vkCode), msg in (0x100, 0x104), echt):
                    self._kl.suppress_event()
                return False

            def maus(msg, data):
                if msg == 0x200:      # Mausbewegung
                    return False
                if msg == 0x201:      # Linksklick
                    if self.beobachter:
                        self.beobachter()
                    return False
                if msg in (0x207, 0x208):
                    name, runter = "maus_mitte", msg == 0x207
                elif msg in (0x20B, 0x20C):
                    name, runter = "maus_x%d" % (data.mouseData >> 16), msg == 0x20B
                else:
                    return False
                if self._ereignis(name, runter):
                    self._ml.suppress_event()
                return False

            self._kl = keyboard.Listener(win32_event_filter=tastatur)
            self._ml = mouse.Listener(win32_event_filter=maus)
        else:
            def name_von(taste):
                taste = self._kl.canonical(taste)
                if getattr(taste, "name", None):
                    return taste.name
                if getattr(taste, "char", None):
                    return taste.char.lower()
                return "vk%s" % getattr(taste, "vk", "")

            def klick(_x, _y, knopf, runter):
                if knopf.name == "left":
                    if runter and self.beobachter:
                        self.beobachter()
                elif knopf.name not in ("right", "unknown"):
                    self._ereignis("maus_mitte" if knopf.name == "middle" else "maus_" + knopf.name, runter)

            self._kl = keyboard.Listener(on_press=lambda t: self._ereignis(name_von(t), True),
                                         on_release=lambda t: self._ereignis(name_von(t), False))
            self._ml = mouse.Listener(on_click=klick)
        self._kl.start()
        self._ml.start()

    # ---------- abfangen ----------
    def belegen(self, liste):
        neu = []
        for kombi, runter, hoch in liste:
            teile = zerlegen(kombi)
            if teile:
                neu.append((teile[:-1], teile[-1], runter, hoch))
        neu.sort(key=lambda b: -len(b[0]))  # "Strg+Alt+F9" gewinnt gegen "F9"
        self.gehalten = {}
        self.belegungen = neu

    def _abarbeiten(self):
        import logging
        while True:
            aufgabe = self._arbeit.get()
            try:
                aufgabe()
            except Exception:
                logging.exception("Fehler in einer Tastenaktion")

    def _zusatz_unten(self, wunsch):
        if WIN:
            import ctypes
            codes = FAMILIEN_VK.get(wunsch)
            if codes is None:
                code = NAME_VK.get(wunsch) or (int(wunsch[2:]) if wunsch[2:].isdigit() else None)
                codes = [code] if code else []
            return any(ctypes.windll.user32.GetAsyncKeyState(c) & 0x8000 for c in codes)
        return any(passt(wunsch, n) for n in self.unten)

    def _ereignis(self, name, runter, echt=True):
        """True = Taste schlucken (nur unter Windows wirksam)."""
        if self._aufnahme:
            return self._aufnahme_schritt(name, runter)
        if runter:
            if name in self.gehalten:
                return True  # Tastenwiederholung
            if name not in self.unten:
                self.unten.add(name)
                if echt and self.beobachter:
                    self.beobachter()
            for b in self.belegungen:
                if passt(b[1], name) and all(self._zusatz_unten(z) for z in b[0]):
                    self.gehalten[name] = b
                    if b[2]:
                        self._arbeit.put(b[2])
                    return True
            return False
        self.unten.discard(name)
        b = self.gehalten.pop(name, None)
        if b is None:
            return False
        if b[3]:
            self._arbeit.put(b[3])
        return True

    def zusatztasten_frei(self, hoechstens=1.5):
        """Wartet, bis Strg/Alt/Umschalt losgelassen sind, damit gesendete Tasten nicht verfaelscht werden."""
        ende = time.time() + hoechstens
        while time.time() < ende and any(self._zusatz_unten(f) for f in FAMILIEN):
            time.sleep(0.02)

    # ---------- Belegung aufnehmen (Bedienfenster) ----------
    def aufnehmen(self, fertig):
        """Ruft fertig('ctrl+alt+f9') mit der naechsten gedrueckten Taste oder Maustaste."""
        self._aufn_zusatz = []
        self._aufnahme = fertig

    def aufnahme_abbrechen(self):
        self._aufnahme = None

    def _aufnahme_schritt(self, name, runter):
        def melden(zusatz, haupt):
            fertig, self._aufnahme = self._aufnahme, None
            sortiert = [f for f in FAMILIEN if f in {familie(z) for z in zusatz}]
            self._arbeit.put(lambda: fertig("+".join(sortiert + [haupt])))

        if familie(name):
            if runter:
                if name not in self._aufn_zusatz:
                    self._aufn_zusatz.append(name)
            elif name in self._aufn_zusatz:  # nur Zusatztaste(n) gedrueckt und losgelassen
                melden([z for z in self._aufn_zusatz if z != name], name)
        elif runter:
            melden(self._aufn_zusatz, name)
        return True

    # ---------- senden ----------
    def senden(self, kombi, anzahl=1):
        """senden('mod+v'): 'mod' ist Strg unter Windows und Cmd unter macOS."""
        from pynput.keyboard import Key, KeyCode

        def taste(t):
            if t == "mod":
                t = MOD
            if hasattr(Key, t):
                return getattr(Key, t)
            if t.startswith("vk") and t[2:].isdigit():
                return KeyCode.from_vk(int(t[2:]))
            if len(t) == 1:
                return KeyCode.from_vk(ord(t.upper())) if WIN else t
            raise ValueError("unbekannte Taste: " + t)

        *zusatz, haupt = [taste(t) for t in zerlegen(kombi)]
        for z in zusatz:
            self._kb.press(z)
        for i in range(anzahl):
            self._kb.press(haupt)
            self._kb.release(haupt)
            if i % 20 == 19:
                time.sleep(0.01)
        for z in reversed(zusatz):
            self._kb.release(z)


# ---------- Toene ----------
def ton(hz, ms=90):
    def spielen():
        try:
            if WIN:
                import winsound
                winsound.Beep(hz, ms)
            else:
                import numpy as np
                import sounddevice as sd
                n = int(44100 * ms / 1000)
                welle = 0.2 * np.sin(2 * np.pi * hz * np.arange(n) / 44100)
                welle *= np.minimum(1, np.minimum(np.arange(n), n - np.arange(n)) / 200)  # kein Knacken
                sd.play(welle.astype("float32"), 44100)
        except Exception:
            pass
    threading.Thread(target=spielen, daemon=True).start()


# ---------- Programme und Dateien ----------
def python_fenster():
    """Python ohne Konsolenfenster."""
    if WIN:
        ohne = Path(sys.executable).with_name("pythonw.exe")
        return str(ohne if ohne.exists() else sys.executable)
    return sys.executable


def starten(skript, *argumente, **kw):
    return subprocess.Popen([python_fenster(), str(ORDNER / skript), *argumente], cwd=str(ORDNER), **kw)


def oeffnen(pfad):
    if WIN:
        os.startfile(pfad)
    else:
        subprocess.Popen(["open" if MAC else "xdg-open", str(pfad)])


# ---------- Einzelinstanz ----------
MUTEX = "WhisperDiktatEinzelinstanz"
SPERRDATEI = ORDNER / "diktat.lock"


def einzelinstanz():
    """Gibt ein Objekt zurueck, das bis zum Programmende gehalten werden muss, oder None, wenn schon eines laeuft."""
    if WIN:
        import ctypes
        griff = ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX)
        if ctypes.windll.kernel32.GetLastError() == 183:
            return None
        return griff
    import fcntl
    datei = open(SPERRDATEI, "w")
    try:
        fcntl.flock(datei, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        datei.close()
        return None
    return datei


def diktat_laeuft():
    if WIN:
        import ctypes
        k = ctypes.windll.kernel32
        griff = k.OpenMutexW(0x00100000, False, MUTEX)
        if griff:
            k.CloseHandle(griff)
        return bool(griff)
    import fcntl
    try:
        with open(SPERRDATEI, "a") as datei:
            fcntl.flock(datei, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(datei, fcntl.LOCK_UN)
        return False
    except OSError:
        return True


# ---------- Autostart ----------
AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_NAME = "WhisperDiktat"
LAUNCH_AGENT = Path.home() / "Library" / "LaunchAgents" / "de.whisperdiktat.plist"


def autostart_an():
    if WIN:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY) as k:
                winreg.QueryValueEx(k, AUTOSTART_NAME)
                return True
        except OSError:
            return False
    return LAUNCH_AGENT.exists()


def autostart_setzen(an):
    if an == autostart_an():
        return
    if WIN:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if an:
                winreg.SetValueEx(k, AUTOSTART_NAME, 0, winreg.REG_SZ,
                                  f'"{python_fenster()}" "{ORDNER / "diktat.py"}"')
            else:
                winreg.DeleteValue(k, AUTOSTART_NAME)
    elif MAC:
        if not an:
            LAUNCH_AGENT.unlink(missing_ok=True)
            return
        import plistlib
        # ueber die App starten, damit die Mikrofon-Freigabe der App gilt
        if MAC_APP.exists():
            befehl = ["/usr/bin/open", "-g", "-a", str(MAC_APP), "--args", "--nur-diktat"]
        else:
            befehl = [sys.executable, str(ORDNER / "diktat.py")]
        LAUNCH_AGENT.parent.mkdir(parents=True, exist_ok=True)
        with open(LAUNCH_AGENT, "wb") as datei:
            plistlib.dump({"Label": "de.whisperdiktat", "ProgramArguments": befehl, "RunAtLoad": True}, datei)


# ---------- Fenster ----------
def fenster_vorbereiten():
    """Vor dem Anlegen des Bedienfensters: eigenes Taskleisten-Symbol und Verknuepfungen (Windows)."""
    if not WIN:
        return
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    verknuepfungen_anlegen()


def fenster_symbol(fenster):
    symbol = ORDNER / "symbol.ico"
    if WIN and symbol.exists():
        fenster.iconbitmap(str(symbol))


def verknuepfungen_anlegen():
    """Legt Startmenue- und Desktop-Verknuepfung mit der App-Kennung des Fensters an.
    Nur damit ordnet Windows das Fenster der Verknuepfung zu, und 'An Taskleiste anheften'
    startet spaeter wirklich dieses Fenster statt des nackten Python."""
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
    if marke.exists() and ziele[0].exists():
        return
    try:
        for ziel in ziele:
            link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None,
                                              pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
            link.SetPath(python_fenster())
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
