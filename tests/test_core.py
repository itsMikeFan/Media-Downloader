import tempfile
import unittest
from pathlib import Path

from media_downloader.core import cookies
from media_downloader.core.detect import find_url, find_urls
from media_downloader.core.downloader import friendly_error
from media_downloader.core.history import History
from media_downloader.core.settings import Settings
from media_downloader.core.spotify import pick_best

IG = "https://www.instagram.com/reel/ABC123/"
YT = "https://youtu.be/dQw4w9WgXcQ"
SP = "https://open.spotify.com/intl-de/track/4uLU6hMCjMI75M1A2tKUQC?si=x"


def cookie_line(domain, name, value, exp=2000000000):
    return f"{domain}\tTRUE\t/\tTRUE\t{exp}\t{name}\t{value}"


class DetectTests(unittest.TestCase):
    def test_find_url(self):
        self.assertEqual(find_url(f"look {IG} now"), ("instagram", IG))
        self.assertEqual(find_url(YT), ("youtube", YT))
        self.assertEqual(find_url(SP)[0], "spotify")
        self.assertIsNone(find_url("https://example.com"))

    def test_find_urls_keeps_order_and_dedupes(self):
        self.assertEqual([k for k, _ in find_urls(f"{YT}\n{IG}\n{YT}")], ["youtube", "instagram"])


class CookieTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.dest = self.dir / "cookies.txt"

    def write(self, name, *lines):
        p = self.dir / name
        p.write_text("# Netscape HTTP Cookie File\n" + "\n".join(lines) + "\n", encoding="utf-8")
        return p

    def test_import_merges_sites_and_reports_status(self):
        cookies.import_file(self.write("ig.txt", cookie_line(".instagram.com", "sessionid", "a")), self.dest)
        cookies.import_file(self.write("yt.txt", "#HttpOnly_" + cookie_line(".youtube.com", "LOGIN_INFO", "b")), self.dest)
        st = cookies.status(self.dest, now=0)
        self.assertTrue(st["instagram"].logged_in and st["youtube"].logged_in)
        self.assertFalse(st["instagram"].expired)
        self.assertNotIn("sessionid\ta", str(st))  # status never carries values

    def test_newer_import_wins_and_expiry_detected(self):
        cookies.import_file(self.write("a.txt", cookie_line(".instagram.com", "sessionid", "old", 100)), self.dest)
        self.assertTrue(cookies.status(self.dest, now=200)["instagram"].expired)
        cookies.import_file(self.write("b.txt", cookie_line(".instagram.com", "sessionid", "new")), self.dest)
        self.assertEqual(len(cookies.read_cookies(self.dest)), 1)
        self.assertFalse(cookies.status(self.dest, now=200)["instagram"].expired)

    def test_rejects_non_cookie_file(self):
        bad = self.dir / "bad.txt"
        bad.write_text("hello world", encoding="utf-8")
        with self.assertRaises(ValueError):
            cookies.import_file(bad, self.dest)
        self.assertFalse(self.dest.exists())

    def test_not_logged_in_without_file(self):
        self.assertFalse(cookies.status(self.dest)["instagram"].logged_in)


class SettingsTests(unittest.TestCase):
    def test_roundtrip_and_bad_values(self):
        p = Path(tempfile.mkdtemp()) / "s.json"
        s = Settings(theme="forest", parallel=3)
        s.save(p)
        self.assertEqual(Settings.load(p).theme, "forest")
        p.write_text('{"parallel": 99, "cookie_source": "netscape", "theme": 5}', encoding="utf-8")
        loaded = Settings.load(p)
        self.assertEqual((loaded.parallel, loaded.cookie_source, loaded.theme), (4, "file", "system"))


class HistoryTests(unittest.TestCase):
    def test_add_and_search(self):
        h = History(Path(tempfile.mkdtemp()) / "h.db")
        h.add("Song A", "youtube", YT, "C:/a.mp3", 10)
        h.add("Reel B", "instagram", IG, "C:/b.mp4", 20)
        self.assertEqual([r["title"] for r in h.search("song")], ["Song A"])
        self.assertEqual(len(h.search(site="instagram")), 1)
        h.db.close()


class ErrorTests(unittest.TestCase):
    def test_login_error_points_to_cookies(self):
        msg = ("ERROR: [Instagram] X: Requested content is not available, rate-limit reached or login required. "
               "Use --cookies-from-browser or --cookies")
        self.assertEqual(friendly_error(Exception(msg))[1], "cookies")

    def test_chrome_cookie_db(self):
        self.assertEqual(friendly_error(Exception("ERROR: Could not copy Chrome cookie database."))[1], "cookies")

    def test_unknown_error_is_first_line(self):
        self.assertEqual(friendly_error(Exception("ERROR: boom\ntrace"))[0], "boom")


class SpotifyMatchTests(unittest.TestCase):
    def test_prefers_topic_channel_with_matching_length(self):
        entries = [
            {"title": "Song (Live)", "channel": "Artist", "duration": 200},
            {"title": "Song", "channel": "Artist - Topic", "duration": 181},
        ]
        self.assertEqual(pick_best(entries, "Song", "Artist", 180)["channel"], "Artist - Topic")


class HotkeyParseTests(unittest.TestCase):
    def test_parses_settings_and_qt_formats(self):
        from media_downloader.integrations.hotkey import MOD_CONTROL, MOD_SHIFT, parse_hotkey
        self.assertEqual(parse_hotkey("f9"), (0, 0x78))
        self.assertEqual(parse_hotkey("Ctrl+Shift+D"), (MOD_CONTROL | MOD_SHIFT, ord("D")))
        self.assertEqual(parse_hotkey("ctrl+pgdown"), (MOD_CONTROL, 0x22))

    def test_rejects_bad_combos(self):
        from media_downloader.integrations.hotkey import parse_hotkey
        for bad in ("", "ctrl", "hyper+x", "ctrl+§"):
            with self.assertRaises(ValueError):
                parse_hotkey(bad)


if __name__ == "__main__":
    unittest.main()


class ThemeFilesTests(unittest.TestCase):
    def test_builtin_themes_have_every_token(self):
        import json
        d = Path(__file__).resolve().parent.parent / "media_downloader" / "themes"
        keys = set(json.loads((d / "midnight.json").read_text(encoding="utf-8")))
        for f in d.glob("*.json"):
            self.assertEqual(set(json.loads(f.read_text(encoding="utf-8"))), keys, f.name)
        for key in ("nord", "espresso", "dusk", "lagoon"):
            self.assertTrue((d / f"{key}.json").exists(), key)
