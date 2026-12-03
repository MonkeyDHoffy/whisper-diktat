# Whisper-Diktat unter Windows installieren oder aktualisieren.
#
# Ohne vorherigen Download, in PowerShell:
#   irm https://raw.githubusercontent.com/MonkeyDHoffy/whisper-diktat/main/install.ps1 | iex
# Oder im heruntergeladenen Ordner: Doppelklick auf install.bat
#
# (Meldungen bewusst ohne Umlaute, damit Windows PowerShell 5.1 die Datei immer richtig liest.)
$ErrorActionPreference = "Stop"
$repo = "https://github.com/MonkeyDHoffy/whisper-diktat"

function Finde-Python {
    $kandidaten = @(
        @("py", "-3"), @("python"), @("python3"),
        @("$env:LOCALAPPDATA\Programs\Python\Python313\python.exe"),
        @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"),
        @("$env:LOCALAPPDATA\Programs\Python\Python311\python.exe")
    )
    foreach ($k in $kandidaten) {
        try {
            $rest = @(); if ($k.Count -gt 1) { $rest = $k[1..($k.Count - 1)] }
            $pfad = & $k[0] @rest -c "import sys; print(sys.executable if sys.version_info >= (3, 10) else '')" 2>$null
            if ($LASTEXITCODE -eq 0 -and $pfad) { return "$pfad".Trim() }
        } catch { }
    }
    return $null
}

# 1. Programmordner: der Ordner dieses Skripts, sonst %USERPROFILE%\WhisperDiktat (wird heruntergeladen)
if ($PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot "diktat.py"))) {
    $ziel = $PSScriptRoot
} else {
    $ziel = Join-Path $HOME "WhisperDiktat"
    Write-Host "Lade Whisper-Diktat nach $ziel ..."
    $tmp = Join-Path $env:TEMP ("whisper-diktat-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Force $tmp | Out-Null
    Invoke-WebRequest "$repo/archive/refs/heads/main.zip" -OutFile "$tmp\main.zip" -UseBasicParsing
    Expand-Archive "$tmp\main.zip" -DestinationPath $tmp
    New-Item -ItemType Directory -Force $ziel | Out-Null
    Copy-Item "$tmp\whisper-diktat-main\*" $ziel -Recurse -Force   # eigene config.json bleibt erhalten
    Remove-Item $tmp -Recurse -Force
}

# 2. Python
$python = Finde-Python
if (-not $python) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Host "Python fehlt, installiere Python 3.12 ueber winget ..."
        winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
        $python = Finde-Python
    }
    if (-not $python) {
        Write-Host "Python 3.10 oder neuer wurde nicht gefunden. Bitte von https://www.python.org/downloads/ installieren und install.bat erneut starten." -ForegroundColor Red
        exit 1
    }
}
Write-Host "Python: $python"

# 3. Eigene Umgebung mit den Paketen
$venv = Join-Path $ziel "venv"
if (-not (Test-Path "$venv\Scripts\python.exe")) {
    Write-Host "Lege Umgebung an ..."
    & $python -m venv $venv
}
Write-Host "Installiere Pakete (beim ersten Mal einige Minuten) ..."
& "$venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
& "$venv\Scripts\python.exe" -m pip install -r "$ziel\requirements.txt" --quiet
if ($LASTEXITCODE -ne 0) { Write-Host "Die Pakete liessen sich nicht installieren." -ForegroundColor Red; exit 1 }
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    Write-Host "Nvidia-Grafikkarte gefunden, installiere CUDA-Bibliotheken (ca. 1,5 GB) ..."
    & "$venv\Scripts\python.exe" -m pip install -r "$ziel\requirements-nvidia.txt" --quiet
} else {
    Write-Host "Keine Nvidia-Grafikkarte gefunden: die Erkennung laeuft auf dem Prozessor. Im Fenster am besten das Modell 'small' oder 'medium' waehlen."
}

# 4. Starten (legt beim ersten Start Verknuepfungen im Startmenue und auf dem Desktop an)
Start-Process "$venv\Scripts\pythonw.exe" -ArgumentList "`"$ziel\einstellungen.py`"" -WorkingDirectory $ziel
Write-Host ""
Write-Host "Fertig. Das Bedienfenster oeffnet sich; beim ersten Start wird das Sprachmodell (ca. 1,6 GB) geladen." -ForegroundColor Green
Write-Host "Spaeter starten: 'Whisper-Diktat' im Startmenue oder auf dem Desktop."
