"""Find supported links in text."""

import re

IG_RE = re.compile(r"https?://(?:www\.)?instagram\.com/(?:reels?|p|tv)/[\w-]+[^\s]*")
YT_RE = re.compile(
    r"https?://(?:www\.|m\.|music\.)?"
    r"(?:youtube\.com/(?:watch\?[^\s]*v=|shorts/|live/)[\w-]+|youtu\.be/[\w-]+)[^\s]*"
)
SP_RE = re.compile(r"https?://open\.spotify\.com/(?:intl-[a-z-]+/)?track/([A-Za-z0-9]+)[^\s]*")

PATTERNS = (("instagram", IG_RE), ("youtube", YT_RE), ("spotify", SP_RE))
SITE_NAMES = {"instagram": "Instagram", "youtube": "YouTube", "spotify": "Spotify"}


def find_url(text: str):
    """Return (kind, url) for the first supported link, or None."""
    for kind, rx in PATTERNS:
        m = rx.search(text or "")
        if m:
            return kind, m.group(0)
    return None


def find_urls(text: str):
    """Every supported link in the text, in order, without duplicates (for pasted or dropped lists)."""
    found = []
    for kind, rx in PATTERNS:
        found += [(m.start(), kind, m.group(0)) for m in rx.finditer(text or "")]
    seen, out = set(), []
    for _, kind, url in sorted(found):
        if url not in seen:
            seen.add(url)
            out.append((kind, url))
    return out
