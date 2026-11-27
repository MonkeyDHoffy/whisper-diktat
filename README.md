# Whisper-Diktat

Lokales Diktieren für Windows: Taste (oder Maustaste) halten, sprechen, loslassen – der Text landet dort, wo der Cursor steht. Die Erkennung läuft mit [faster-whisper](https://github.com/SYSTRAN/faster-whisper) komplett auf dem eigenen Rechner: kein Abo, kein Limit, keine Cloud.

## Funktionen

- **Push-to-talk** per frei wählbarer Taste oder Tastenkombination (Standard: `Strg+Alt+F9`), alternativ Start/Stopp per Druck
- **Sprachwelle am Mauszeiger** mit Live-Vorschau des erkannten Textes
- **Sprachbefehle**, wenn eine Aufnahme nur aus dem Befehl besteht:

  | Gesagt | Wirkung |
  |---|---|
  | „Enter“, „Absenden“ | Enter |
  | „Neue Zeile“ | Umschalt+Enter |
  | „Löschen“, „Lösch das“ | letztes Diktat entfernen bzw. markierten Text löschen |
  | „Kopieren“, „Einfügen“, „Ausschneiden“ | Strg+C / Strg+V / Strg+X |
  | „Alles markieren“ | Strg+A |

- **Bedienfenster** mit Status, An/Aus, Mikrofon- und Modellwahl, Autostart
- **Symbol im Infobereich** (grün = bereit, rot = Aufnahme, gelb = schreibt, grau = aus)

## Voraussetzungen

- Windows 10/11, Python 3.10 oder neuer
- Empfohlen: Nvidia-Grafikkarte (ohne läuft es auf der CPU, dann spürbar langsamer – in dem Fall ein kleineres Modell wählen)

## Installation

```powershell
git clone https://github.com/MonkeyDHoffy/whisper-diktat.git
cd whisper-diktat
python -m venv venv
venv\Scripts\python -m pip install -r requirements.txt
```

Starten per Doppelklick auf `Diktat starten.bat` (nur das Diktat im Hintergrund) oder mit dem Bedienfenster:

```powershell
venv\Scripts\pythonw einstellungen.py
```

Beim ersten Start wird das Modell `large-v3-turbo` (ca. 1,6 GB) von Hugging Face heruntergeladen.

## Maustaste verwenden

In der Software der Maus eine Taste mit derselben Kombination belegen, die im Bedienfenster unter „Taste“ steht. Zusatztasten wie Strg/Alt müssen beim Drücken gehalten sein, damit die Aufnahme startet; die Haupttaste allein bleibt für andere Programme frei.

## Einstellungen

Alles Wichtige steht im Bedienfenster. Weitere Optionen (z. B. die Wortlisten der Sprachbefehle) liegen in `config.json`, die beim ersten Start angelegt wird. Änderungen werden ohne Neustart übernommen.

## Hinweise

- Bei „Mikrofon offen halten“ bleibt das Mikrofon geöffnet, damit der Satzanfang nicht fehlt. Aufgezeichnet wird nur, solange die Taste gehalten wird.
- Der Text wird über die Zwischenablage eingefügt; ihr vorheriger Inhalt wird danach wiederhergestellt.
- In Fenstern, die als Administrator laufen, kommen Taste und Einfügen nicht an.

## Lizenz

MIT, siehe [LICENSE](LICENSE).
