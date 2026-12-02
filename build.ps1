# Builds dist\MediaDownloader\MediaDownloader.exe (one folder, starts faster than --onefile with Qt).
# Run from the repo root:  .\build.ps1
# Native tools write progress to stderr, which "Stop" would treat as failure in Windows PowerShell; check exit codes instead.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
$py = ".\.venv\Scripts\python.exe"

& $py -m pip install -q -r requirements.txt pyinstaller
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
& $py -m unittest discover -s tests -t . 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { throw "Tests failed" }

New-Item -ItemType Directory -Force build | Out-Null
& $py -c "from PySide6.QtGui import QGuiApplication; app = QGuiApplication([]); from media_downloader.ui.icon import icon_pixmap; assert icon_pixmap(256).save('build/icon.ico')"
if ($LASTEXITCODE -ne 0) { throw "Icon generation failed" }

& $py -m PyInstaller --noconfirm --windowed --name MediaDownloader --icon build/icon.ico `
    --add-data "media_downloader/themes;media_downloader/themes" run.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

if (Test-Path ffmpeg\ffmpeg.exe) {
    Copy-Item -Recurse -Force ffmpeg dist\MediaDownloader\ffmpeg
} else {
    Write-Warning "No ffmpeg\ffmpeg.exe found: the build will need ffmpeg on PATH for MP3s. See README."
}
Write-Host "Built dist\MediaDownloader\MediaDownloader.exe"
