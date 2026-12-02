"""Where the app keeps its files. Everything per-user lives in the app folder, never in the repo."""

import os
import shutil
import sys
from pathlib import Path

from . import APP_NAME

APP_DIR = Path(os.environ.get("APPDATA") or Path.home() / ".config") / APP_NAME
SETTINGS_FILE = APP_DIR / "settings.json"
COOKIES_FILE = APP_DIR / "cookies.txt"
HISTORY_DB = APP_DIR / "history.db"
USER_THEMES_DIR = APP_DIR / "themes"
LOG_DIR = APP_DIR / "logs"

FROZEN = getattr(sys, "frozen", False)
# Read-only files shipped with the app (themes, icon). PyInstaller unpacks them under _MEIPASS.
PACKAGE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "media_downloader"


def ensure_app_dir() -> None:
    for d in (APP_DIR, USER_THEMES_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)


def ffmpeg_location():
    """An ffmpeg\\ folder next to the .exe (or the repo root when run from source), else None
    so yt-dlp searches PATH."""
    base = Path(sys.executable).parent if FROZEN else PACKAGE_DIR.parent
    for d in (base / "ffmpeg", base):
        if (d / "ffmpeg.exe").exists():
            return str(d)
    return None


def ffmpeg_available() -> bool:
    return bool(ffmpeg_location() or shutil.which("ffmpeg"))
