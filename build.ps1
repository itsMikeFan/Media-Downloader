# Builds dist\MediaDownloader\ (MediaDownloader.exe + its files) and the release files
# dist\MediaDownloader-win64.zip and dist\MediaDownloader-win64.zip.sha256, which the app's updater installs.
# Locally:  .\build.ps1          GitHub Actions (.github/workflows/release.yml) runs the same script.
param([string]$Python = "")

# Native tools write progress to stderr, which "Stop" would treat as failure in Windows PowerShell; check exit codes instead.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
$py = if ($Python) { $Python } elseif (Test-Path .\.venv\Scripts\python.exe) { ".\.venv\Scripts\python.exe" } else { "python" }

& $py -m pip install -q -r requirements.txt pyinstaller
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
& $py -m unittest discover -s tests -t . 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { throw "Tests failed" }

New-Item -ItemType Directory -Force build | Out-Null
& $py -c "from PySide6.QtGui import QGuiApplication; app = QGuiApplication([]); from media_downloader.ui.icon import icon_pixmap; assert icon_pixmap(256).save('build/icon.ico')"
if ($LASTEXITCODE -ne 0) { throw "Icon generation failed" }

# Version details shown in the .exe's Properties, from media_downloader/__init__.py
$version = (& $py -c "import media_downloader as m; print(m.__version__)").Trim()
$tuple = (($version.Split(".") + @("0", "0", "0", "0"))[0..3]) -join ", "
$info = (Get-Content packaging\version_info.template.txt -Raw).Replace("@VERSION_TUPLE@", $tuple).Replace("@VERSION@", $version)
[IO.File]::WriteAllText((Join-Path $PWD "build\version_info.txt"), $info)  # no BOM: PyInstaller parses this as Python

# --clean: no stale modules from older builds. --noupx: UPX-packed files are a common antivirus trigger.
& $py -m PyInstaller --noconfirm --clean --noupx --windowed --name MediaDownloader --icon build/icon.ico `
    --version-file build/version_info.txt `
    --add-data "media_downloader/themes;media_downloader/themes" `
    --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets `
    --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml `
    --exclude-module PySide6.QtMultimedia --exclude-module PySide6.QtPdf `
    run.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

if (Test-Path ffmpeg\ffmpeg.exe) {
    Copy-Item -Recurse -Force ffmpeg dist\MediaDownloader\ffmpeg
} else {
    Write-Warning "No ffmpeg\ffmpeg.exe found: the build will need ffmpeg on PATH for MP3s. See README."
}

# Release files: the whole app folder zipped (files at the zip's root), plus its SHA-256.
$zip = "dist\MediaDownloader-win64.zip"
Remove-Item $zip, "$zip.sha256" -ErrorAction SilentlyContinue
Compress-Archive -Path dist\MediaDownloader\* -DestinationPath $zip -CompressionLevel Optimal
$hash = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
[IO.File]::WriteAllText((Join-Path $PWD "$zip.sha256"), "$hash  MediaDownloader-win64.zip`n")
Write-Host "Built Media Downloader ${version}: dist\MediaDownloader\MediaDownloader.exe and $zip"
