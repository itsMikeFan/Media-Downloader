"""Entry point: one instance per user, then the main window."""

import getpass
import logging
import logging.handlers
import sys

from PySide6.QtCore import QByteArray
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from . import APP_NAME, APP_TITLE
from .core.settings import Settings
from .paths import LOG_DIR, ensure_app_dir

SERVER_NAME = f"{APP_NAME}-{getpass.getuser()}"


def _already_running() -> bool:
    """If another copy is running, ask it to show its window and return True."""
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if sock.waitForConnected(300):
        sock.write(QByteArray(b"show"))
        sock.waitForBytesWritten(300)
        return True
    return False


def main() -> int:
    if sys.platform == "win32":
        import ctypes
        # Own taskbar icon instead of python.exe's when run from source
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_NAME)

    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setQuitOnLastWindowClosed(False)  # keeps running in the tray
    if _already_running():
        return 0

    ensure_app_dir()
    handler = logging.handlers.RotatingFileHandler(LOG_DIR / "app.log", maxBytes=1_000_000, backupCount=2,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log = logging.getLogger("media_downloader")
    log.addHandler(handler)
    log.setLevel(logging.WARNING)  # yt-dlp's debug output can include request headers; keep it out

    from .ui.main_window import MainWindow
    win = MainWindow(Settings.load())

    QLocalServer.removeServer(SERVER_NAME)  # clears a stale server left by a crash
    server = QLocalServer(app)
    server.newConnection.connect(lambda: (server.nextPendingConnection(), win.show_window()))
    server.listen(SERVER_NAME)

    if "--minimized" not in sys.argv:
        win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
