"""Kleine Sprachwelle am Mauszeiger mit Live-Vorschau.

Wird von diktat.py als eigener Prozess gestartet (unter macOS muss ein Fenster im
Hauptthread laufen) und zeilenweise ueber die Standardeingabe mit dem Zustand versorgt:
{"z": "aufnahme" | "arbeit" | "", "p": Pegel, "t": Vorschautext}"""
import json
import math
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import font as tkfont

from plattform import MAC, WIN


def main():
    lage = {"z": "", "p": 0.0, "t": ""}

    def lesen():
        for zeile in sys.stdin.buffer:
            try:
                lage.update(json.loads(zeile.decode("utf-8")))
            except ValueError:
                pass
        os._exit(0)  # diktat.py wurde beendet

    threading.Thread(target=lesen, daemon=True).start()

    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    if MAC:
        durchsichtig = "systemTransparent"
        root.attributes("-transparent", True)
        try:  # kein Dock-Symbol und dem aktiven Programm nicht den Fokus nehmen
            from AppKit import NSApplication
            NSApplication.sharedApplication().setActivationPolicy_(1)
        except Exception:
            pass
    else:
        durchsichtig = "#010203"
        root.attributes("-transparentcolor", durchsichtig)
    root.config(bg=durchsichtig)
    breite, hoehe, anzahl = 48, 26, 8
    c = tk.Canvas(root, width=breite, height=hoehe, bg=durchsichtig, highlightthickness=0)
    c.pack()

    def verstecken():
        if MAC:
            # nicht ab- und wieder anmelden: das wuerde das Fenster in den Vordergrund holen
            c.delete("all")
            root.geometry("+-500+-500")
        else:
            root.withdraw()

    verstecken()
    root.update_idletasks()
    if WIN:
        # Fenster nimmt weder Fokus noch Klicks an und taucht nicht in der Taskleiste auf
        import ctypes
        u = ctypes.windll.user32
        hwnd = u.GetParent(root.winfo_id())
        u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x08000000 | 0x20 | 0x80 | 0x80000)

    schrift = tkfont.nametofont("TkDefaultFont").copy()
    schrift.configure(size=12 if MAC else 9)
    werte = [0.0] * anzahl
    sichtbar = [False]

    def tick():
        z = lage["z"]
        if z in ("aufnahme", "arbeit"):
            root.geometry("+%d+%d" % (root.winfo_pointerx() + 16, root.winfo_pointery() + 18))
            if not sichtbar[0]:
                if not MAC:
                    root.deiconify()
                root.attributes("-topmost", True)
                sichtbar[0] = True
            if z == "aufnahme":
                werte.pop(0)
                werte.append(min(1.0, lage["p"] * 14))
                farbe = "#ff5050"
            else:
                t = time.time()
                werte[:] = [0.35 + 0.3 * math.sin(t * 8 + i * 0.9) for i in range(anzahl)]
                farbe = "#f0b428"
            # Live-Vorschau: das Ende des bisher erkannten Satzes rechts neben der Welle
            satz = lage["t"] or ""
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
            verstecken()
            sichtbar[0] = False
            werte[:] = [0.0] * anzahl
        root.after(33, tick)

    tick()
    root.mainloop()


if __name__ == "__main__":
    main()
