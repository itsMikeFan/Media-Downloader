import hashlib
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from media_downloader import updater as U


def release(tag, assets=(U.ASSET, U.SHA), **kw):
    return dict(tag_name=tag, assets=[dict(name=a, browser_download_url="https://x/" + a) for a in assets], **kw)


class _Resp(io.BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}


def make_zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


class PickUpdateTests(unittest.TestCase):
    def test_versions_and_assets(self):
        self.assertEqual(U.pick_update(release("v2.0.7"), "2.0.0")["version"], "2.0.7")
        self.assertTrue(U.pick_update(release("v2.0.10"), "2.0.9"))  # numeric, not text, order
        self.assertIsNone(U.pick_update(release("v2.0.0"), "2.0.0"))
        self.assertIsNone(U.pick_update(release("v1.9.9"), "2.0.0"))
        self.assertIsNone(U.pick_update(release("v2.1.0", assets=(U.ASSET,)), "2.0.0"))  # no hash, no install
        self.assertIsNone(U.pick_update(release("v2.1.0", prerelease=True), "2.0.0"))
        self.assertIsNone(U.pick_update(release("nightly"), "2.0.0"))

    def test_repo_from_url(self):
        self.assertEqual(U.repo(), "itsMikeFan/EasyLoader")

    def test_expected_hash(self):
        h = "a" * 64
        self.assertEqual(U.expected_hash(h.upper() + "  MediaDownloader-win64.zip\n"), h)
        self.assertEqual(U.expected_hash("not a hash"), "")


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.zip = make_zip({U.EXE: b"new exe", "_internal/lib.dll": b"lib"})
        self.files = {"https://x/" + U.ASSET: self.zip,
                      "https://x/" + U.SHA: (hashlib.sha256(self.zip).hexdigest() + "  x.zip\n").encode()}
        self.orig_get = U._get
        U._get = lambda url, timeout=20: _Resp(self.files[url])
        self.info = U.pick_update(release("v9.0.0"), "2.0.0")

    def tearDown(self):
        U._get = self.orig_get

    def test_download_verifies_and_unpacks(self):
        part = self.dir / "u.part"
        U.download(self.info, part)
        staging = U.unpack(part, self.dir / "_update")
        self.assertEqual((staging / U.EXE).read_bytes(), b"new exe")
        self.assertFalse(part.exists())

    def test_tampered_download_is_rejected(self):
        mid = len(self.zip) // 2
        self.files["https://x/" + U.ASSET] = self.zip[:mid] + bytes([self.zip[mid] ^ 0xFF]) + self.zip[mid + 1:]
        with self.assertRaises(ValueError):
            U.download(self.info, self.dir / "u.part")
        self.assertFalse((self.dir / "u.part").exists())

    def test_unpack_rejects_unsafe_paths_and_missing_exe(self):
        for files in ({"../evil.txt": b"x", U.EXE: b"x"}, {"readme.txt": b"x"}):
            p = self.dir / "bad.zip"
            p.write_bytes(make_zip(files))
            with self.assertRaises(ValueError):
                U.unpack(p, self.dir / "_update")
            self.assertFalse((self.dir / "evil.txt").exists())


@unittest.skipUnless(sys.platform == "win32", "the swap script is a Windows batch file")
class SwapScriptTests(unittest.TestCase):
    def run_swap(self, staging_files):
        app = Path(tempfile.mkdtemp()) / "Media Downloader"  # a space in the path, like real installs
        (app / "_internal").mkdir(parents=True)
        (app / U.EXE).write_text("old exe")
        (app / "_internal" / "old.dll").write_text("old")
        (app / "ffmpeg").mkdir()
        (app / "ffmpeg" / "ffmpeg.exe").write_text("ff")
        staging = app / "_update"
        for name, data in staging_files.items():
            (staging / name).parent.mkdir(parents=True, exist_ok=True)
            (staging / name).write_text(data)
        # Stand-in for the running app: the script must wait until it exits.
        dummy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(2)"])
        bat = app.parent / "swap.cmd"
        bat.write_text(U.swap_script(staging, app, dummy.pid, restart=False), encoding="mbcs")
        start = time.monotonic()
        subprocess.run(["cmd.exe", "/c", str(bat)], timeout=60, capture_output=True)
        self.assertGreaterEqual(time.monotonic() - start, 1.0)  # it waited for the process
        dummy.wait()
        return app

    def test_swaps_files_and_cleans_up(self):
        app = self.run_swap({U.EXE: "new exe", "_internal/new.dll": "new"})
        self.assertEqual((app / U.EXE).read_text(), "new exe")
        self.assertTrue((app / "_internal" / "new.dll").exists())
        self.assertFalse((app / "_internal" / "old.dll").exists())  # old runtime files don't linger
        self.assertTrue((app / "ffmpeg" / "ffmpeg.exe").exists())   # untouched files stay
        for leftover in ("_update", "_internal.old", U.EXE + ".old"):
            self.assertFalse((app / leftover).exists(), leftover)
        self.assertFalse((app.parent / "swap.cmd").exists())  # the script deletes itself

    def test_restart_flag(self):
        self.assertIn('start ""', U.swap_script(Path("C:/a/_update"), Path("C:/a"), 1, restart=True))
        self.assertNotIn('start ""', U.swap_script(Path("C:/a/_update"), Path("C:/a"), 1, restart=False))


if __name__ == "__main__":
    unittest.main()
