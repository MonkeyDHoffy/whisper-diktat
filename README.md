<img src="symbol.png" width="96" align="right" alt="">

# Whisper-Diktat

Lokales Diktieren für Windows und macOS: Taste (oder Maustaste) halten, sprechen, loslassen – der Text landet dort, wo der Cursor steht. Die Erkennung läuft mit Whisper komplett auf dem eigenen Rechner: kein Abo, kein Limit, keine Cloud.

<p align="center"><img src="bedienfenster.png" width="561" alt="Bedienfenster von Whisper-Diktat"></p>

## So funktioniert es

1. Installieren (siehe unten) – das Bedienfenster öffnet sich, der Punkt oben wird grün, sobald das Modell geladen ist.
2. Irgendwo hinklicken, wo man tippen kann (Browser, Chat, Editor …).
3. Diktiertaste **halten**, sprechen, **loslassen**. Der Text erscheint an der Schreibmarke.

Das Diktat läuft im Hintergrund weiter, auch wenn das Bedienfenster geschlossen ist. Beenden geht über das Symbol im Infobereich (Windows) bzw. in der Menüleiste (macOS) oder im Bedienfenster über „Diktat beenden“.

## Installation

Platzbedarf: rund 2 GB (Programm und Sprachmodell), mit Nvidia-Grafikkarte etwa 4 GB.

### Windows

In PowerShell einfügen und Enter drücken:

```powershell
irm https://raw.githubusercontent.com/MonkeyDHoffy/whisper-diktat/main/install.ps1 | iex
```

Oder das Repo als ZIP herunterladen, entpacken und `install.bat` doppelklicken.

Das Skript lädt das Programm nach `%USERPROFILE%\WhisperDiktat`, installiert bei Bedarf Python (über winget), richtet alles ein und öffnet das Bedienfenster. Danach gibt es „Whisper-Diktat“ im Startmenü und auf dem Desktop. Mit einer Nvidia-Grafikkarte läuft die Erkennung dort, sonst auf dem Prozessor (dann besser das Modell `small` oder `medium` wählen).

### macOS

Im Terminal einfügen und Enter drücken:

```bash
curl -fsSL https://raw.githubusercontent.com/MonkeyDHoffy/whisper-diktat/main/install.sh | bash
```

Das Skript lädt das Programm nach `~/WhisperDiktat`, richtet alles ein und legt `Whisper-Diktat.app` unter `~/Applications` an. Voraussetzung ist Python 3.10 oder neuer mit Tk (der Installer von [python.org](https://www.python.org/downloads/macos/) bringt beides mit); fehlt es, sagt das Skript, was zu tun ist.

macOS fragt beim ersten Benutzen nach drei Freigaben unter *Systemeinstellungen → Datenschutz & Sicherheit*: **Mikrofon**, **Eingabeüberwachung** (Diktiertaste erkennen) und **Bedienungshilfen** (Text einfügen). Je nach System steht dort „Whisper-Diktat“ oder „Python“. Nach dem Erlauben das Diktat einmal beenden und neu starten.

> **Stand der Mac-Version:** Sie ist geschrieben, aber noch nicht auf einem echten Mac getestet. Rückmeldungen und Fehlerberichte sind willkommen.

Auf Macs mit Apple-Chip rechnet [mlx-whisper](https://github.com/ml-explore/mlx-examples/tree/main/whisper) auf dem Grafikkern, auf Intel-Macs [faster-whisper](https://github.com/SYSTRAN/faster-whisper) auf dem Prozessor.

### Aktualisieren

Denselben Installationsbefehl noch einmal ausführen. Die eigenen Einstellungen (`config.json`) bleiben erhalten.

Beim ersten Start wird das Modell `large-v3-turbo` (ca. 1,6 GB) von Hugging Face heruntergeladen. Danach braucht das Diktat kein Internet mehr.

## Funktionen

- **Push-to-talk** per frei wählbarer Taste, Tastenkombination oder Maustaste; alternativ Start/Stopp per Druck
- **Frei belegbare Tasten** für: Diktieren (zwei Tasten möglich), Diktat ein-/ausschalten, Aufnahme verwerfen, letztes Diktat löschen, letztes Diktat noch einmal einfügen, Bedienfenster öffnen
- **Sprachwelle am Mauszeiger** mit Live-Vorschau des erkannten Textes
- **Sprachbefehle**, wenn eine Aufnahme nur aus dem Befehl besteht (Formulierungen im Fenster änderbar):

  | Gesagt | Wirkung |
  |---|---|
  | „Enter“, „Absenden“ | Enter |
  | „Neue Zeile“ | Umschalt+Enter |
  | „Löschen“, „Lösch das“ | letztes Diktat entfernen bzw. markierten Text löschen |
  | „Kopieren“, „Einfügen“, „Ausschneiden“ | Strg/Cmd + C / V / X |
  | „Alles markieren“ | Strg/Cmd + A |

- **Verlauf** der letzten 30 Diktate zum Nachschlagen und Kopieren (liegt nur lokal, abschaltbar)
- **Bedienfenster** mit Status, An/Aus, Mikrofon- und Modellwahl, Autostart
- **Symbol im Infobereich bzw. in der Menüleiste** (grün = bereit, rot = Aufnahme, gelb = schreibt, grau = aus)

## Tasten belegen

Im Bedienfenster unter **Tasten** auf „Belegen“ klicken und die gewünschte Taste, Kombination oder Maustaste (Mitte, Seitentasten) drücken, danach „Speichern“.

- **Windows:** Standard ist `Strg+Alt+F9`. Belegte Tasten werden abgefangen und kommen im aktiven Programm nicht an.
- **macOS:** Standard ist die rechte Option-Taste. Belegte Tasten kommen zusätzlich im aktiven Programm an – am besten eine Taste nehmen, die sonst nichts tut (rechte Option-Taste, F13–F19).
- **Makrotasten einer Maus:** In der Software der Maus eine Tastenkombination auf die Taste legen und im Bedienfenster dieselbe Kombination aufnehmen.

## Einstellungen

Alles Wichtige steht im Bedienfenster; Änderungen werden ohne Neustart übernommen. Gespeichert wird in `config.json` im Programmordner.

## Hinweise

- Bei „Mikrofon offen halten“ bleibt das Mikrofon geöffnet, damit der Satzanfang nicht fehlt. Aufgezeichnet wird nur, solange die Taste gehalten wird.
- Der Text wird über die Zwischenablage eingefügt; ihr vorheriger Inhalt wird danach wiederhergestellt.
- Windows: In Fenstern, die als Administrator laufen, kommen Taste und Einfügen nicht an.
- Ohne Grafikkarte bzw. Apple-Chip ist die Live-Vorschau rechenintensiv; sie lässt sich im Fenster abschalten.

## Wenn etwas nicht klappt

- **Taste reagiert nicht:** Im Bedienfenster prüfen, ob „Diktat läuft“ (grün) dasteht und der Haken „Diktat eingeschaltet“ gesetzt ist. Unter macOS die Freigaben *Eingabeüberwachung* und *Bedienungshilfen* kontrollieren und das Diktat danach neu starten.
- **Es kommt kein oder falscher Text:** Unter *Allgemein* das richtige Mikrofon wählen. Eigennamen und Fachbegriffe bei „Eigene Begriffe“ eintragen.
- **Die Erkennung ist langsam:** In der Kopfzeile steht, worauf gerechnet wird. Bei „Prozessor“ ein kleineres Modell wählen und die Live-Vorschau abschalten.
- **Genauer nachsehen:** Rechtsklick auf das Symbol im Infobereich → „Protokoll öffnen“ (Datei `diktat.log` im Programmordner).

## Deinstallieren

Im Bedienfenster den Haken „Beim Anmelden automatisch starten“ entfernen, speichern und das Diktat beenden. Dann löschen:

- **Windows:** den Ordner `%USERPROFILE%\WhisperDiktat` und die Verknüpfungen „Whisper-Diktat“ auf dem Desktop und im Startmenü
- **macOS:** den Ordner `~/WhisperDiktat` und `~/Applications/Whisper-Diktat.app`
- Die heruntergeladenen Sprachmodelle liegen im Hugging-Face-Cache: `%USERPROFILE%\.cache\huggingface` bzw. `~/.cache/huggingface`

## Von Hand installieren

Windows (PowerShell):

```powershell
git clone https://github.com/MonkeyDHoffy/whisper-diktat.git
cd whisper-diktat
python -m venv venv
venv\Scripts\python -m pip install -r requirements.txt
venv\Scripts\python -m pip install -r requirements-nvidia.txt   # nur mit Nvidia-Grafikkarte
venv\Scripts\pythonw einstellungen.py
```

macOS (Terminal):

```bash
git clone https://github.com/MonkeyDHoffy/whisper-diktat.git
cd whisper-diktat
python3 -m venv venv
venv/bin/python -m pip install -r requirements.txt
venv/bin/python einstellungen.py
```

## Aufbau

| Datei | Aufgabe |
|---|---|
| `diktat.py` | Hintergrundprogramm: Aufnahme, Erkennung, Einfügen, Symbol im Infobereich |
| `einstellungen.py` | Bedienfenster |
| `overlay.py` | Sprachwelle am Mauszeiger |
| `plattform.py` | alles, was sich zwischen Windows und macOS unterscheidet |

## Lizenz

MIT, siehe [LICENSE](LICENSE).
