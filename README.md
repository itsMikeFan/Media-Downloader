# Media Downloader

Download Instagram reels, YouTube videos and Spotify songs with one hotkey. Open a reel or video in your browser, press **F9**, and it's saved. Built with PySide6 (Qt) and [yt-dlp](https://github.com/yt-dlp/yt-dlp), on Windows 10 and 11.

- **Instagram** reels and posts → MP4
- **YouTube** → MP3 (128–320 kbps) or MP4
- **Spotify** tracks → MP3, by finding the studio version of the song on YouTube (Spotify's own audio is DRM-protected and is never downloaded)
- Download queue with live progress, speed, ETA, thumbnails, cancel and retry
- Five themes (Midnight, Daylight, Graphite OLED, Forest, High contrast), an accent colour picker, a "System" mode that follows Windows, and support for your own themes
- Runs in the tray. The global hotkey works while any app is focused.
- Searchable download history

## Install

### From source

Requires Python 3.10+ on Windows.

```powershell
git clone https://github.com/itsMikeFan/EasyLoader.git
cd EasyLoader
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

**ffmpeg** is needed for MP3s and for merging video with audio. Either install it (`winget install Gyan.FFmpeg`) or put `ffmpeg.exe` and `ffprobe.exe` in an `ffmpeg\` folder next to `run.py`.

### Build the .exe

```powershell
.\build.ps1
```

This produces `dist\MediaDownloader\MediaDownloader.exe`. If an `ffmpeg\` folder exists, it is bundled too.

## Logging in (cookies)

Instagram, and some YouTube videos (age-restricted or members-only), only download when you're logged in. Media Downloader never asks for your password. It uses your browser's login cookies instead, and **every user adds their own** on the **Accounts & cookies** page:

1. Install a cookies.txt exporter in your browser, for example "Get cookies.txt LOCALLY" (Chrome, Edge, Brave) or "cookies.txt" (Firefox).
2. Open instagram.com (or youtube.com) while logged in, and export the cookies for that site.
3. In the app, open **Accounts & cookies** (the person icon) and drop the file in, or click **Choose cookies.txt…**. Instagram and YouTube files can both be added; they are merged.

The page shows whether you're logged in and when the login expires. If downloads start asking you to log in again, export a fresh file and import it.

Firefox users can instead pick **Firefox** as the cookie source, so the app reads cookies straight from the browser. Reading directly from Chrome or Edge usually fails on Windows, because those browsers lock and encrypt their cookie database.

> **Your cookies are as sensitive as your password.** They are stored only on your computer in `%APPDATA%\MediaDownloader\cookies.txt`. They are never shown in the app or written to logs, and are sent only to the site you download from. Never share that file or commit it to a repository. `.gitignore` already excludes `cookies*.txt`.

## Where your data lives

Everything personal is kept in `%APPDATA%\MediaDownloader\`, never in the app folder:

| File | What |
| --- | --- |
| `settings.json` | Your settings |
| `cookies.txt` | Your imported login cookies |
| `history.db` | Download history |
| `themes\` | Your own themes |
| `logs\app.log` | Warnings and errors |

## Custom themes

Drop a `.json` file into `%APPDATA%\MediaDownloader\themes\` and pick it in **Settings → Appearance**. Any token you leave out falls back to Midnight, so a theme can change only a few colours:

```json
{
  "name": "Ocean",
  "dark": true,
  "bg": "#0B1320",
  "surface": "#111B2E",
  "accent": "#38BDF8"
}
```

Tokens: `bg`, `surface`, `surface_2`, `border`, `text`, `text_muted`, `accent`, `success`, `warning`, `danger`, and `dark` (true/false). The built-in themes in `media_downloader/themes/` show every token.

## When downloads fail

Sites change often, and old yt-dlp versions stop working. Click **About → Update yt-dlp** (from source), or download the latest release (`.exe`). Failed downloads also show a fix button on the download card when the app recognises the cause: **Add cookies**, **Update yt-dlp** or **Get ffmpeg**.

## Development

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

```
media_downloader/
  core/          # no UI: link detection, yt-dlp, Spotify matching, settings, cookies, history
  integrations/  # global hotkey, Windows helpers
  ui/            # Qt window, pages, widgets, theme engine, download queue
  themes/        # built-in themes + the stylesheet template
```

Please only download content you have the right to download, and respect each site's terms of service.

## License

[MIT](LICENSE)
