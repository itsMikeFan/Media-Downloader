"""Runs one download with yt-dlp and reports progress through callbacks. No UI code here."""

import logging
import os
import re
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import yt_dlp
from yt_dlp.utils import sanitize_filename

from ..paths import ffmpeg_location
from . import cookies
from .settings import Settings
from .spotify import SpotifyError, fetch_spotify_meta, pick_best


class Cancelled(Exception):
    pass


@dataclass
class Job:
    kind: str  # instagram | youtube | spotify
    url: str
    mode: str  # mp3 | mp4
    id: int = 0
    title: str = ""
    cancel_requested: bool = field(default=False, repr=False)


@dataclass
class Result:
    path: str
    title: str
    size: int


def _mp3_opts(folder: Path, template: str, bitrate: str, tags=None) -> dict:
    pps = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": bitrate}]
    opts = {"format": "bestaudio/best", "outtmpl": str(folder / template), "postprocessors": pps}
    if tags:  # (title, artist) from Spotify
        opts["postprocessor_args"] = {"ffmpeg": ["-metadata", f"title={tags[0]}", "-metadata", f"artist={tags[1]}"]}
    else:
        pps.append({"key": "FFmpegMetadata"})  # writes YouTube's title/uploader into the mp3
    return opts


def _mp4_opts(folder: Path, template: str) -> dict:
    return {
        "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "outtmpl": str(folder / template),
        "merge_output_format": "mp4",
    }


LOG = logging.getLogger("media_downloader.yt_dlp")  # app.py sends this to logs\app.log


def _common_opts(s: Settings, cookie_copy) -> dict:
    opts = {"noplaylist": True, "quiet": True, "no_warnings": True, "noprogress": True, "logger": LOG}
    if s.cookie_source == "file" and cookie_copy:
        opts["cookiefile"] = cookie_copy
    elif s.cookie_source not in ("file", "none"):
        opts["cookiesfrombrowser"] = (s.cookie_source,)
    loc = ffmpeg_location()
    if loc:
        opts["ffmpeg_location"] = loc
    return opts


def _fetch(url: str, limit: int = 2_000_000):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read(limit)
    except Exception:
        return None  # a missing thumbnail never fails the download


def run_job(job: Job, s: Settings, on_progress, on_meta, on_status) -> Result:
    """on_progress(fraction|None, downloaded, total, speed, eta); on_meta(title, thumbnail_bytes); on_status(text)."""

    def hook(d):
        if job.cancel_requested:
            raise Cancelled()
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            on_progress(done / total if total else None, done, total, d.get("speed"), d.get("eta"))
        elif d.get("status") == "finished":
            on_progress(1.0, d.get("total_bytes") or 0, d.get("total_bytes") or 0, None, None)

    def pp_hook(d):
        if job.cancel_requested:
            raise Cancelled()
        if d.get("status") == "started":
            on_status({"ExtractAudio": "Converting to MP3", "Merger": "Merging video and audio"}
                      .get(d.get("postprocessor"), "Processing"))

    cookie_copy = cookies.job_copy() if s.cookie_source == "file" else None
    try:
        common = {**_common_opts(s, cookie_copy), "progress_hooks": [hook], "postprocessor_hooks": [pp_hook]}
        if job.kind == "spotify":
            return _run_spotify(job, s, common, on_meta, on_status)

        if job.kind == "instagram":
            folder = Path(s.video_folder)
            opts = {**_mp4_opts(folder, "%(uploader)s_%(id)s.%(ext)s"), **common}
        elif job.mode == "mp3":
            folder = Path(s.music_folder)
            opts = {**_mp3_opts(folder, "%(title)s.%(ext)s", s.bitrate), **common}
        else:
            folder = Path(s.video_folder)
            opts = {**_mp4_opts(folder, "%(title)s.%(ext)s"), **common}
        folder.mkdir(parents=True, exist_ok=True)

        with yt_dlp.YoutubeDL(opts) as ydl:
            on_status("Reading video info")
            info = ydl.extract_info(job.url, download=False)
            title = info.get("title") or info.get("id") or job.url
            on_meta(title, _fetch(info["thumbnail"]) if info.get("thumbnail") else None)
            on_status("Downloading")
            info = ydl.process_ie_result(info, download=True)
            return _result(ydl, info, ".mp3" if job.kind == "youtube" and job.mode == "mp3" else ".mp4", title)
    except yt_dlp.utils.DownloadError as e:
        if job.cancel_requested:
            raise Cancelled() from e
        raise
    finally:
        if cookie_copy:
            Path(cookie_copy).unlink(missing_ok=True)


def _result(ydl, info, suffix: str, title: str) -> Result:
    downloads = info.get("requested_downloads") or []
    path = downloads[0].get("filepath") if downloads else None
    if not path:
        path = str(Path(ydl.prepare_filename(info)).with_suffix(suffix))
    size = os.path.getsize(path) if os.path.exists(path) else 0
    return Result(path=path, title=title, size=size)


def _run_spotify(job: Job, s: Settings, common: dict, on_meta, on_status) -> Result:
    on_status("Reading track info from Spotify")
    meta = fetch_spotify_meta(job.url)
    title, artist, duration = meta["title"], meta["artist"], meta["duration"]
    label = f"{artist} – {title}" if artist else title
    on_meta(label, None)

    on_status("Finding the studio version on YouTube")
    search = {k: v for k, v in common.items() if k not in ("progress_hooks", "postprocessor_hooks")}
    with yt_dlp.YoutubeDL({**search, "extract_flat": True, "skip_download": True}) as ydl:
        results = ydl.extract_info(f"ytsearch8:{artist + ' - ' if artist else ''}{title}", download=False)
    best = pick_best((results or {}).get("entries") or [], title, artist, duration)
    if not best:
        raise SpotifyError("No YouTube results found for this track.")
    vid_url = best.get("url") or f"https://www.youtube.com/watch?v={best.get('id')}"
    thumbs = best.get("thumbnails") or []
    if thumbs:
        on_meta(label, _fetch(thumbs[-1].get("url")))

    folder = Path(s.music_folder)
    folder.mkdir(parents=True, exist_ok=True)
    safe = sanitize_filename(label)[:150]
    opts = {**_mp3_opts(folder, safe.replace("%", "%%") + ".%(ext)s", s.bitrate, tags=(title, artist)), **common}
    on_status("Downloading")
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(vid_url, download=True)
        return _result(ydl, info, ".mp3", label)


# ---------- Errors in plain language ----------
# (pattern, message, action) — action names the fix the UI offers: cookies | ffmpeg | update | None
ERRORS = [
    (r"could not copy .* cookie database|failed to decrypt|dpapi|app-bound",
     "Couldn't read that browser's cookies. Import a cookies.txt file on the Accounts page instead.", "cookies"),
    (r"login required|rate-limit|requested content is not available|sign in to confirm|use --cookies|"
     r"confirm your age|age[- ]restricted|private",
     "Login needed. Add your cookies on the Accounts page, then retry.", "cookies"),
    (r"ffmpeg|ffprobe", "ffmpeg is missing. It's needed for MP3 and for merging video with audio.", "ffmpeg"),
    (r"unsupported url", "This link isn't supported.", None),
    (r"video unavailable|this video has been removed|does not exist|404", "This video is unavailable or was removed.", None),
    (r"unable to extract|requested format is not available|http error 403|nsig|signature",
     "The site changed how it works. Updating yt-dlp usually fixes this.", "update"),
    (r"urlopen error|timed out|getaddrinfo|connection", "Network problem. Check your connection and retry.", None),
]


def friendly_error(exc: BaseException):
    """(short message, action, full technical text)."""
    full = str(exc) or exc.__class__.__name__
    if isinstance(exc, SpotifyError):
        return full, None, full
    low = full.lower()
    for pattern, msg, action in ERRORS:
        if re.search(pattern, low):
            return msg, action, full
    first = full.replace("ERROR: ", "").splitlines()[0]
    return (first[:160] + "…") if len(first) > 160 else first, None, full
