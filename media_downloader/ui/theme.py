"""Themes = JSON files of colour tokens, poured into one stylesheet template."""

import ctypes
import hashlib
import json
import sys
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication

from ..paths import PACKAGE_DIR, USER_THEMES_DIR

BUILTIN_DIR = PACKAGE_DIR / "themes"
DEFAULT_DARK, DEFAULT_LIGHT = "midnight", "daylight"
BUILTIN_ORDER = ["midnight", "daylight", "graphite", "forest", "nord", "espresso", "dusk", "lagoon", "high_contrast"]
ACCENT_PRESETS = ["#7C5CFF", "#3B82F6", "#22D3EE", "#10B981", "#84CC16", "#F59E0B", "#F43F5E", "#EC4899"]


def load_themes() -> dict:
    """{key: tokens}. Built-ins first; user themes in the app folder may add or override.
    Missing tokens fall back to Midnight, so a user theme can change just one colour."""
    base = json.loads((BUILTIN_DIR / f"{DEFAULT_DARK}.json").read_text(encoding="utf-8"))
    themes = {}
    for d in (BUILTIN_DIR, USER_THEMES_DIR):
        for f in sorted(d.glob("*.json")) if d.exists() else []:
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue  # a broken user theme is skipped, never crashes the app
            if isinstance(data, dict):
                themes[f.stem] = {**base, "name": f.stem.replace("_", " ").title(), **data}
    order = [k for k in BUILTIN_ORDER if k in themes] + sorted(k for k in themes if k not in BUILTIN_ORDER)
    return {k: themes[k] for k in order}


def system_is_dark() -> bool:
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def resolve(theme_key: str, themes: dict) -> str:
    if theme_key == "system" or theme_key not in themes:
        return DEFAULT_DARK if theme_key != "system" or system_is_dark() else DEFAULT_LIGHT
    return theme_key


def _rgba(color: QColor, alpha: int) -> str:
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {alpha})"


def tokens_for(theme: dict, accent_override: str = "") -> dict:
    t = dict(theme)
    if accent_override:
        t["accent"] = accent_override
    accent = QColor(t["accent"])
    dark = bool(t.get("dark", True))
    t["accent_hover"] = (accent.lighter(112) if dark else accent.darker(110)).name()
    t["accent_pressed"] = (accent.darker(115) if dark else accent.darker(125)).name()
    t["accent_soft"] = _rgba(accent, 46)
    # Text on the accent: black or white, whichever reads better.
    luminance = 0.2126 * accent.redF() + 0.7152 * accent.greenF() + 0.0722 * accent.blueF()
    t["on_accent"] = "#000000" if luminance > 0.5 else "#FFFFFF"
    return t


SVGS = {
    "arrow_icon": "<svg xmlns='http://www.w3.org/2000/svg' width='10' height='6' viewBox='0 0 10 6'>"
                  "<path d='M1 1l4 4 4-4' fill='none' stroke='{text_muted}' stroke-width='1.6' "
                  "stroke-linecap='round' stroke-linejoin='round'/></svg>",
    "switch_off": "<svg xmlns='http://www.w3.org/2000/svg' width='36' height='20' viewBox='0 0 36 20'>"
                  "<rect x='0.5' y='0.5' width='35' height='19' rx='9.5' fill='{surface_2}' stroke='{border}'/>"
                  "<circle cx='10' cy='10' r='6' fill='{text_muted}'/></svg>",
    "switch_on": "<svg xmlns='http://www.w3.org/2000/svg' width='36' height='20' viewBox='0 0 36 20'>"
                 "<rect width='36' height='20' rx='10' fill='{accent}'/>"
                 "<circle cx='26' cy='10' r='6' fill='{on_accent}'/></svg>",
}


def _write_svgs(tokens: dict) -> dict:
    """Qt stylesheets can only draw arrows and switch knobs from image files, so write themed SVGs."""
    cache = USER_THEMES_DIR.parent / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    paths = {}
    for key, svg in SVGS.items():
        body = svg.format(**tokens)
        f = cache / f"{key}-{hashlib.md5(body.encode()).hexdigest()[:10]}.svg"  # stable across runs
        if not f.exists():
            f.write_text(body, encoding="utf-8")
        paths[key] = f.as_posix()
    return paths


def stylesheet(tokens: dict) -> str:
    template = Template((BUILTIN_DIR / "style.qss").read_text(encoding="utf-8"))
    values = {k: v for k, v in tokens.items() if isinstance(v, str)}
    values.update(_write_svgs(values))
    return template.safe_substitute(values)


def set_dark_title_bar(widget, dark: bool) -> None:
    """Windows 10 1809+/11: make the native title bar match the theme."""
    if sys.platform != "win32":
        return
    try:
        value = ctypes.c_int(1 if dark else 0)
        hwnd = int(widget.winId())
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (19 on older Windows 10 builds)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), 4) == 0:
                break
    except Exception:
        pass
