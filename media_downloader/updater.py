"""Self-update from GitHub Releases. Only the built app updates itself; running from source never does.

Each release (made by .github/workflows/release.yml) carries MediaDownloader-win64.zip (the whole app
folder) and MediaDownloader-win64.zip.sha256. The zip is downloaded into the app folder, checked against
the SHA-256, unpacked to _update\\, and copied over the app by a small script that waits for this process
to exit (files of a running app can't be replaced). If the copy fails, the script puts the old files back."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from . import APP_NAME, REPO_URL, __version__

ASSET = "MediaDownloader-win64.zip"
SHA = ASSET + ".sha256"
EXE = "MediaDownloader.exe"


def repo() -> str:
    m = re.search(r"github\.com/([^/\s]+/[^/\s#?]+)", REPO_URL)
    return m.group(1).removesuffix(".git") if m else ""


def can_update() -> bool:
    return sys.platform == "win32" and getattr(sys, "frozen", False) and bool(repo())


def app_dir() -> Path:
    return Path(sys.executable).parent


def staging_dir(base: Path | None = None) -> Path:
    return (base or app_dir()) / "_update"


def parse_version(v: str):
    try:
        return tuple(int(x) for x in v.strip().lstrip("vV").split("."))
    except ValueError:
        return ()


def _get(url: str, timeout: int = 20):
    req = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}-updater",
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def pick_update(release: dict, current: str = __version__):
    """{version, zip_url, sha_url, notes} when the release is newer and complete, else None."""
    ver = release.get("tag_name", "")
    if release.get("draft") or release.get("prerelease") or not parse_version(ver) \
            or parse_version(ver) <= parse_version(current):
        return None
    urls = {a.get("name"): a.get("browser_download_url") for a in release.get("assets", [])}
    if not urls.get(ASSET) or not urls.get(SHA):
        return None  # never install a build we can't verify
    return {"version": ver.lstrip("vV"), "zip_url": urls[ASSET], "sha_url": urls[SHA],
            "notes": release.get("body") or ""}


def check():
    with _get(f"https://api.github.com/repos/{repo()}/releases/latest") as r:
        return pick_update(json.load(r))


def expected_hash(text: str) -> str:
    """First token of a `sha256sum`-style line, lowercased; '' if it isn't a SHA-256."""
    h = (text.split() or [""])[0].lower()
    return h if len(h) == 64 and all(c in "0123456789abcdef" for c in h) else ""


def download(info: dict, dest: Path, progress=lambda done, total: None, stop=None) -> Path:
    """Downloads the zip to `dest` and verifies it. Raises ValueError on a hash mismatch."""
    with _get(info["sha_url"]) as r:
        want = expected_hash(r.read(4096).decode("ascii", "replace"))
    if not want:
        raise ValueError("the release has no valid SHA-256")
    h = hashlib.sha256()
    try:
        with _get(info["zip_url"], timeout=60) as r, open(dest, "wb") as fh:
            total, done = int(r.headers.get("Content-Length") or 0), 0
            while chunk := r.read(1 << 20):
                if stop is not None and stop():
                    raise InterruptedError("cancelled")
                fh.write(chunk)
                h.update(chunk)
                done += len(chunk)
                progress(done, total)
        if h.hexdigest() != want:
            raise ValueError("the download is damaged (SHA-256 does not match)")
    except BaseException:
        _remove(dest)
        raise
    return dest


def unpack(zip_path: Path, staging: Path) -> Path:
    """Extracts the verified zip to `staging`; rejects archives that would write outside it."""
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    root = staging.resolve()
    try:
        with zipfile.ZipFile(zip_path) as z:
            for name in z.namelist():
                if not (root / name).resolve().is_relative_to(root):
                    raise ValueError(f"unsafe path in update: {name}")
            z.extractall(staging)
        if not (staging / EXE).is_file():
            raise ValueError(f"the update has no {EXE}")
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        _remove(zip_path)
    return staging


def swap_script(staging: Path, app: Path, pid: int, restart: bool = True) -> str:
    # shortcut: a path containing "%" breaks cmd quoting; don't install the app in such a folder.
    a, n, old = str(app), str(staging), "_internal.old"
    return "\r\n".join([
        "@echo off",
        "set n=0",
        ":wait",  # until this app's process has exited (up to ~2 minutes)
        f'tasklist /FI "PID eq {pid}" /NH | find "{pid}" >nul || goto swap',
        "set /a n+=1",
        "if %n% geq 120 goto end",
        "ping -n 2 127.0.0.1 >nul",
        "goto wait",
        ":swap",
        f'if exist "{a}\\{old}" rmdir /s /q "{a}\\{old}"',
        f'if exist "{a}\\{EXE}.old" del /q "{a}\\{EXE}.old"',
        f'ren "{a}\\{EXE}" {EXE}.old || goto end',
        f'if exist "{a}\\_internal" ren "{a}\\_internal" {old} || goto rollback',
        f'robocopy "{n}" "{a}" /E /R:3 /W:1 /NFL /NDL /NJH /NJS /NP >nul',
        "if errorlevel 8 goto rollback",
        f'if not exist "{a}\\{EXE}" goto rollback',
        f'rmdir /s /q "{a}\\{old}"',
        f'del /q "{a}\\{EXE}.old"',
        f'rmdir /s /q "{n}"',
        "goto run",
        ":rollback",  # put the old version back so the app still starts
        f'if exist "{a}\\{old}" (rmdir /s /q "{a}\\_internal" & ren "{a}\\{old}" _internal)',
        f'if exist "{a}\\{EXE}.old" (del /q "{a}\\{EXE}" & ren "{a}\\{EXE}.old" {EXE})',
        ":run",
        f'start "" "{a}\\{EXE}"' if restart else "rem not restarting",
        ":end",
        'del "%~f0"',
        ""])


def install(staging: Path, restart: bool = True) -> None:
    """Starts the swap script hidden; the caller must quit the app right after."""
    fd, bat = tempfile.mkstemp(prefix="mediadownloader-update-", suffix=".cmd")
    with os.fdopen(fd, "w", encoding="mbcs") as fh:
        fh.write(swap_script(staging, app_dir(), os.getpid(), restart))
    subprocess.Popen(["cmd.exe", "/c", bat], close_fds=True, creationflags=0x08000000)  # CREATE_NO_WINDOW


def cleanup() -> None:
    """Removes leftovers of an interrupted update."""
    if can_update():
        shutil.rmtree(staging_dir(), ignore_errors=True)
        _remove(app_dir() / (ASSET + ".part"))
        shutil.rmtree(app_dir() / "_internal.old", ignore_errors=True)
        _remove(app_dir() / (EXE + ".old"))


def _remove(path) -> None:
    try:
        os.remove(path)
    except OSError:
        pass
