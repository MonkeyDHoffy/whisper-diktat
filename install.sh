#!/bin/bash
# Whisper-Diktat unter macOS installieren oder aktualisieren.
#
# Ohne vorherigen Download, im Terminal:
#   curl -fsSL https://raw.githubusercontent.com/MonkeyDHoffy/whisper-diktat/main/install.sh | bash
# Oder im heruntergeladenen Ordner:  bash install.sh
set -e
REPO="https://github.com/MonkeyDHoffy/whisper-diktat"

if [ "$(uname)" != "Darwin" ]; then
  echo "Dieses Skript ist für macOS. Unter Windows bitte install.bat verwenden."
  exit 1
fi

# 1. Programmordner: der Ordner dieses Skripts, sonst ~/WhisperDiktat (wird heruntergeladen)
HIER="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
if [ -n "$HIER" ] && [ -f "$HIER/diktat.py" ]; then
  ZIEL="$HIER"
else
  ZIEL="$HOME/WhisperDiktat"
  echo "Lade Whisper-Diktat nach $ZIEL ..."
  mkdir -p "$ZIEL"
  curl -fsSL "$REPO/archive/refs/heads/main.tar.gz" | tar -xz --strip-components=1 -C "$ZIEL"
fi

# 2. Python 3.10+ mit Tk (für das Bedienfenster)
PYTHON=""
for p in python3.13 python3.12 python3.11 python3.10 python3 \
         /opt/homebrew/bin/python3 /usr/local/bin/python3 \
         /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
  if command -v "$p" >/dev/null 2>&1 && \
     "$p" -c 'import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
    PYTHON="$(command -v "$p")"
    break
  fi
done
if [ -z "$PYTHON" ]; then
  echo
  echo "Es wurde kein Python 3.10 oder neuer mit Tk gefunden. Bitte eines davon installieren:"
  echo "  - Installer von https://www.python.org/downloads/macos/ (enthält Tk), oder"
  echo "  - mit Homebrew:  brew install python@3.12 python-tk@3.12"
  echo "Danach dieses Skript noch einmal starten."
  exit 1
fi
echo "Python: $PYTHON"

# 3. Eigene Umgebung mit den Paketen
if [ ! -x "$ZIEL/venv/bin/python" ]; then
  echo "Lege Umgebung an ..."
  "$PYTHON" -m venv "$ZIEL/venv"
fi
echo "Installiere Pakete (beim ersten Mal einige Minuten) ..."
"$ZIEL/venv/bin/python" -m pip install --upgrade pip --quiet
"$ZIEL/venv/bin/python" -m pip install -r "$ZIEL/requirements.txt" --quiet

# 4. App zum Anklicken in ~/Applications
APP="$HOME/Applications/Whisper-Diktat.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$ZIEL/symbol.icns" "$APP/Contents/Resources/symbol.icns" 2>/dev/null || true
cat > "$APP/Contents/MacOS/Whisper-Diktat" <<EOF
#!/bin/bash
cd "$ZIEL"
if [ "\$1" = "--nur-diktat" ]; then
  exec "$ZIEL/venv/bin/python" diktat.py
fi
exec "$ZIEL/venv/bin/python" einstellungen.py
EOF
chmod +x "$APP/Contents/MacOS/Whisper-Diktat"
cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Whisper-Diktat</string>
  <key>CFBundleDisplayName</key><string>Whisper-Diktat</string>
  <key>CFBundleIdentifier</key><string>de.whisperdiktat.app</string>
  <key>CFBundleExecutable</key><string>Whisper-Diktat</string>
  <key>CFBundleIconFile</key><string>symbol</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>NSMicrophoneUsageDescription</key><string>Whisper-Diktat nimmt deine Sprache auf, solange du die Diktiertaste hältst, und wandelt sie lokal in Text um.</string>
</dict>
</plist>
EOF

echo
echo "Fertig. Whisper-Diktat liegt unter ~/Applications und wird jetzt geöffnet."
echo "Beim ersten Start wird das Sprachmodell (ca. 1,6 GB) geladen."
echo
echo "macOS fragt beim ersten Benutzen nach drei Freigaben (Systemeinstellungen > Datenschutz & Sicherheit):"
echo "  - Mikrofon"
echo "  - Eingabeüberwachung  (damit die Diktiertaste erkannt wird)"
echo "  - Bedienungshilfen    (damit der Text eingefügt werden kann)"
echo "Je nach System steht dort 'Whisper-Diktat' oder 'Python'. Nach dem Erlauben das Diktat einmal beenden und neu starten."
open "$APP"
