"""The user's login cookies (Netscape cookies.txt format).

Every user brings their own file, exported from their browser. It is stored only in the app folder,
its values are never shown or logged, and importing merges it with what is already there so an
Instagram file and a YouTube file can both be added."""

import shutil
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..paths import COOKIES_FILE

HEADER = "# Netscape HTTP Cookie File\n# Managed by Media Downloader. Do not share this file.\n\n"

# Cookie names that mean "logged in" for each site
LOGIN_COOKIES = {
    "instagram": ("instagram.com", {"sessionid"}),
    "youtube": ("youtube.com", {"LOGIN_INFO", "SID", "__Secure-1PSID", "__Secure-3PSID"}),
}


@dataclass
class SiteStatus:
    logged_in: bool = False
    expires: datetime | None = None  # earliest expiry of the login cookies; None = session cookie
    expired: bool = False


def _parse(text: str) -> dict:
    """{(domain, path, name): line} for every valid cookie line."""
    out = {}
    for line in text.splitlines():
        raw = line.strip()
        if raw.startswith("#HttpOnly_"):
            raw = raw[len("#HttpOnly_"):]
        elif not raw or raw.startswith("#"):
            continue
        parts = raw.split("\t")
        if len(parts) != 7 or parts[1] not in ("TRUE", "FALSE"):
            continue
        out[(parts[0], parts[2], parts[5])] = line.rstrip("\n")
    return out


def _field(line: str, i: int) -> str:
    return line.removeprefix("#HttpOnly_").split("\t")[i]


def read_cookies(path: Path = COOKIES_FILE) -> dict:
    try:
        return _parse(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return {}


def status(path: Path = COOKIES_FILE, now: float | None = None) -> dict:
    """{'instagram': SiteStatus, 'youtube': SiteStatus}; never exposes cookie values."""
    now = time.time() if now is None else now
    cookies = read_cookies(path)
    result = {}
    for site, (domain, names) in LOGIN_COOKIES.items():
        st = SiteStatus()
        exps = []
        for (dom, _, name), line in cookies.items():
            if name in names and dom.lstrip(".").endswith(domain):
                st.logged_in = True
                exp = int(_field(line, 4) or 0)
                if exp:
                    exps.append(exp)
        if exps:
            st.expires = datetime.fromtimestamp(min(exps))
            st.expired = min(exps) < now
        result[site] = st
    return result


def import_file(src: Path, dest: Path = COOKIES_FILE) -> int:
    """Validate src and merge it into dest (new values win). Returns how many cookies were imported."""
    new = _parse(Path(src).read_text(encoding="utf-8", errors="replace"))
    if not new:
        raise ValueError("This doesn't look like a cookies.txt file. Export it with a "
                         "'cookies.txt' browser extension (Netscape format) and try again.")
    merged = read_cookies(dest)
    merged.update(new)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(HEADER + "\n".join(merged.values()) + "\n", encoding="utf-8")
    tmp.replace(dest)
    return len(new)


def forget(dest: Path = COOKIES_FILE) -> None:
    dest.unlink(missing_ok=True)


def job_copy(dest: Path = COOKIES_FILE):
    """A private temp copy for one download, or None if there are no cookies.
    yt-dlp rewrites its cookie file when it finishes; parallel jobs sharing one file could corrupt it.
    shortcut: cookies yt-dlp refreshes during a job are dropped; merge them back if logins start expiring early."""
    if not dest.exists():
        return None
    fd, tmp = tempfile.mkstemp(prefix="md-cookies-", suffix=".txt")
    with open(fd, "wb") as out, open(dest, "rb") as src:
        shutil.copyfileobj(src, out)
    return tmp
