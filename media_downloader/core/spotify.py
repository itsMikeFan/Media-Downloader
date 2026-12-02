"""Spotify track -> title/artist/duration, and picking the best YouTube match.
Spotify's own audio is DRM-protected and is never downloaded; the song is found on YouTube instead."""

import json
import re
import urllib.parse
import urllib.request
from html import unescape

from .detect import SP_RE

# Words that usually mean "not the studio version" when they appear in a YouTube result title
BAD_WORDS = ("live", "cover", "remix", "slowed", "sped up", "speed up", "reverb",
             "karaoke", "instrumental", "8d", "nightcore", "acoustic")
SP_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


class SpotifyError(Exception):
    pass


def _meta(html: str, prop: str) -> str:
    for pat in (
        rf'<meta[^>]+(?:property|name)=["\']{re.escape(prop)}["\'][^>]*content=["\']([^"\']*)["\']',
        rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]*(?:property|name)=["\']{re.escape(prop)}["\']',
    ):
        m = re.search(pat, html, re.I)
        if m:
            return unescape(m.group(1)).strip()
    return ""


def parse_spotify_html(html: str) -> dict:
    """Pull title / artist / duration out of a Spotify page's <meta> tags (may return empty fields)."""
    title = _meta(html, "og:title")
    artist = ""
    desc = _meta(html, "og:description")  # usually "Artist · Album · Song · Year"
    if " · " in desc:
        artist = desc.split(" · ")[0].strip()
    if not artist:  # fallback: <title>Song - song and lyrics by Artist | Spotify</title>
        m = re.search(r"<title>.*?(?:song|track)[^<]*? by (.+?)\s*\|", html, re.I | re.S)
        if m:
            artist = unescape(m.group(1)).strip()
    d = _meta(html, "music:duration")
    return {"title": title, "artist": artist, "duration": int(d) if d.isdigit() else None}


def _walk(obj):
    """Yield every dict nested anywhere inside a JSON structure."""
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def parse_embed_json(html: str) -> dict:
    """Spotify's embed page ships the track data as JSON in a __NEXT_DATA__ script tag."""
    m = re.search(r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>', html, re.S)
    if not m:
        return {}
    for d in _walk(json.loads(m.group(1))):
        if not isinstance(d.get("name"), str):
            continue
        names = []
        for a in d.get("artists") or []:
            if isinstance(a, dict):
                n = a.get("name") or (a.get("profile") or {}).get("name")
                if n:
                    names.append(n)
        artist = ", ".join(names) or (d.get("subtitle") if isinstance(d.get("subtitle"), str) else "")
        if not artist:
            continue
        dur = d.get("duration") if d.get("duration") is not None else d.get("duration_ms")
        if isinstance(dur, dict):
            dur = dur.get("totalMilliseconds")
        seconds = None
        if isinstance(dur, (int, float)) and dur > 0:
            seconds = int(dur / 1000) if dur > 1000 else int(dur)
        return {"title": d["name"].strip(), "artist": artist.strip(), "duration": seconds}
    return {}


def _get(url: str, accept: str = "text/html,application/json") -> str:
    req = urllib.request.Request(
        url, headers={"User-Agent": SP_UA, "Accept": accept, "Accept-Language": "en-US,en;q=0.9"}
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read().decode("utf-8", "replace")


def fetch_spotify_meta(url: str) -> dict:
    """Try several public sources and merge what they return; explain every failure if all fail."""
    m = SP_RE.search(url)
    if not m:
        raise SpotifyError("Not a Spotify track link.")
    tid = m.group(1)
    page = f"https://open.spotify.com/track/{tid}"
    meta = {"title": "", "artist": "", "duration": None}
    problems = []

    def merge(new: dict):
        for k in meta:
            if not meta[k] and new.get(k):
                meta[k] = new[k]

    try:  # 1) embed page: title + artist + duration as JSON
        merge(parse_embed_json(_get(f"https://open.spotify.com/embed/track/{tid}")))
        if not meta["title"]:
            problems.append("embed page: no track data found in it")
    except Exception as e:
        problems.append(f"embed page: {e}")

    if not meta["title"]:  # 2) official oEmbed endpoint: the title
        try:
            j = json.loads(_get(f"https://open.spotify.com/oembed?url={urllib.parse.quote(page, safe='')}",
                                "application/json"))
            merge({"title": (j.get("title") or "").strip()})
            if not meta["title"]:
                problems.append("oEmbed: response had no title")
        except Exception as e:
            problems.append(f"oEmbed: {e}")

    if not meta["title"] or not meta["artist"]:  # 3) track page <meta> tags
        try:
            merge(parse_spotify_html(_get(page)))
        except Exception as e:
            problems.append(f"track page: {e}")

    if not meta["title"]:
        raise SpotifyError("Couldn't read this track's info from Spotify. Details: "
                           + "; ".join(problems or ["unknown"]))
    return meta


def score_candidate(c: dict, title: str, artist: str, duration) -> int:
    """Higher = more likely to be the original studio recording."""
    score = 0
    yt_title = (c.get("title") or "").lower()
    channel = (c.get("channel") or c.get("uploader") or "").lower()
    sp_title = title.lower()
    first_artist = artist.split(",")[0].lower() if artist else ""

    if channel.endswith("- topic"):
        score += 4  # auto-generated official artist upload
    if "official audio" in yt_title:
        score += 1
    if first_artist and (first_artist in yt_title or first_artist in channel):
        score += 1
    if duration and c.get("duration"):
        diff = abs(c["duration"] - duration)
        score += 4 if diff <= 3 else 2 if diff <= 8 else -4 if diff > 15 else 0
    for w in BAD_WORDS:
        pat = rf"\b{re.escape(w)}\b"
        if re.search(pat, yt_title) and not re.search(pat, sp_title):
            score -= 3
    return score


def pick_best(entries: list, title: str, artist: str, duration):
    entries = [e for e in entries if e]
    if not entries:
        return None
    return max(entries, key=lambda e: score_candidate(e, title, artist, duration))
