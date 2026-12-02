"""User settings, saved as JSON in the app folder."""

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from ..paths import SETTINGS_FILE

THEMES_SYSTEM = "system"
COOKIE_SOURCES = ("file", "firefox", "chrome", "edge", "brave", "opera", "none")


@dataclass
class Settings:
    video_folder: str = str(Path.home() / "Downloads")
    music_folder: str = str(Path.home() / "Music")
    youtube_mode: str = "mp3"  # "mp3" or "mp4"
    bitrate: str = "192"
    parallel: int = 2
    hotkey: str = "f9"
    browser_grab: bool = True
    clipboard_auto: bool = False
    cookie_source: str = "file"
    theme: str = THEMES_SYSTEM
    accent: str = ""  # "" = the theme's own accent
    sound: bool = True
    notifications: bool = True
    minimize_to_tray: bool = True
    start_with_windows: bool = False
    auto_update: bool = True

    @classmethod
    def load(cls, path: Path = SETTINGS_FILE) -> "Settings":
        s = cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return s  # first run or unreadable file: defaults
        for f in fields(cls):
            if f.name in data and isinstance(data[f.name], type(getattr(s, f.name))):
                setattr(s, f.name, data[f.name])
        if s.cookie_source not in COOKIE_SOURCES:
            s.cookie_source = "file"
        s.parallel = min(4, max(1, s.parallel))
        return s

    def save(self, path: Path = SETTINGS_FILE) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        tmp.replace(path)  # atomic, so a crash mid-write never leaves a half-written file
