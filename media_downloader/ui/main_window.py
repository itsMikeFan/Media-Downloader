"""Main window: sidebar + pages, and the glue between queue, hotkey, clipboard, tray and themes."""

import os

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QGraphicsOpacityEffect, QHBoxLayout,
                               QMainWindow, QMenu, QMessageBox, QStackedWidget, QSystemTrayIcon,
                               QToolButton, QVBoxLayout, QWidget)

from .. import APP_TITLE
from ..core.detect import find_url, find_urls
from ..core.history import History
from ..core.settings import Settings
from ..integrations import system
from ..integrations.hotkey import GlobalHotkey, copy_address_bar
from . import theme
from .icon import app_icon, icon_pixmap
from .jobs import JobManager
from .pages import AboutPage, AccountsPage, DownloadsPage, HistoryPage, SettingsPage
from .widgets import Icon, Toast, label

NAV = [  # (glyph, tooltip)
    (Icon.DOWNLOAD, "Downloads"),
    (Icon.HISTORY, "History"),
    (Icon.ACCOUNT, "Accounts & cookies"),
    (Icon.SETTINGS, "Settings (Ctrl+,)"),
    (Icon.INFO, "About"),
]
DOWNLOADS, HISTORY, ACCOUNTS, SETTINGS, ABOUT = range(5)


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.history = History()
        self.jobs = JobManager(settings)
        self.themes = theme.load_themes()
        self.hotkey = GlobalHotkey()
        self.grabbing = False
        self.last_clip = self.clipboard_text()
        self.quitting = False
        self.tray_hint_shown = False

        self.setWindowTitle(APP_TITLE)
        self.setWindowIcon(app_icon())
        self.resize(960, 640)
        self.setMinimumSize(720, 520)
        self.setAcceptDrops(True)

        root = QWidget()
        root.setObjectName("root")
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._sidebar())
        self.stack = QStackedWidget()
        h.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.downloads = DownloadsPage(self)
        self.history_page = HistoryPage(self)
        self.accounts = AccountsPage(self)
        self.settings_page = SettingsPage(self)
        self.about = AboutPage(self)
        for p in (self.downloads, self.history_page, self.accounts, self.settings_page, self.about):
            p.setObjectName("page")
            self.stack.addWidget(p)
        self.toast_widget = Toast(self)
        self.go(DOWNLOADS, animate=False)

        QShortcut(QKeySequence("Ctrl+,"), self, activated=lambda: self.go(SETTINGS))
        QGuiApplication.clipboard().dataChanged.connect(self._clipboard_changed)
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda *_: self.apply_theme())
        self.hotkey.pressed.connect(self.on_hotkey)
        self.jobs.sig.finished.connect(self._job_finished)
        self.jobs.sig.failed.connect(self._job_failed)

        self._tray()
        self.apply_theme()
        self.register_hotkey()
        self.downloads.link.setFocus()

    animate = system.animations_enabled()  # off when Windows "Animation effects" is off

    # ---------- layout ----------
    def _sidebar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("sidebar")
        bar.setFixedWidth(64)
        v = QVBoxLayout(bar)
        v.setContentsMargins(10, 16, 10, 16)
        v.setSpacing(6)
        logo = label()
        logo.setPixmap(icon_pixmap(32))
        logo.setAlignment(Qt.AlignCenter)
        logo.setToolTip(APP_TITLE)
        v.addWidget(logo)
        v.addSpacing(14)
        self.nav = QButtonGroup(self)
        for i, (glyph, tip) in enumerate(NAV):
            b = QToolButton()
            b.setObjectName("navButton")
            b.setText(glyph)
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.nav.addButton(b, i)
            v.addWidget(b, 0, Qt.AlignHCenter)
            if i == len(NAV) - 3:
                v.addStretch()  # Settings and About sit at the bottom
        self.nav.idClicked.connect(self.go)
        tb = QToolButton()
        tb.setObjectName("navButton")
        tb.setText(Icon.THEME)
        tb.setToolTip("Switch light / dark")
        tb.setAccessibleName("Switch light or dark theme")
        tb.setCursor(Qt.PointingHandCursor)
        tb.clicked.connect(self.toggle_dark)
        v.addWidget(tb, 0, Qt.AlignHCenter)
        return bar

    def go(self, index: int, animate: bool = True) -> None:
        self.nav.button(index).setChecked(True)
        if index == HISTORY:
            self.history_page.refresh()
        elif index == ACCOUNTS:
            self.accounts.refresh()
        elif index == ABOUT:
            self.about.refresh()
        self.stack.setCurrentIndex(index)
        if animate and self.animate:
            page = self.stack.currentWidget()
            effect = QGraphicsOpacityEffect(page)
            page.setGraphicsEffect(effect)
            anim = QPropertyAnimation(effect, b"opacity", page)
            anim.setDuration(160)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.OutCubic)
            anim.finished.connect(lambda: page.setGraphicsEffect(None))
            anim.start(QPropertyAnimation.DeleteWhenStopped)

    def toast(self, text: str, kind: str = "info", ms: int = 4000) -> None:
        if self.isVisible() and not self.isMinimized():
            self.toast_widget.show_message(text, kind, ms)
        elif self.tray and self.settings.notifications:
            icon = QSystemTrayIcon.Critical if kind == "error" else QSystemTrayIcon.Information
            self.tray.showMessage(APP_TITLE, text, icon, ms)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.toast_widget.isVisible():
            t = self.toast_widget
            t.move(self.width() - t.width() - 24, self.height() - t.height() - 24)

    # ---------- theme ----------
    def apply_theme(self) -> None:
        key = theme.resolve(self.settings.theme, self.themes)
        tokens = theme.tokens_for(self.themes[key], self.settings.accent)
        QApplication.instance().setStyleSheet(theme.stylesheet(tokens))
        theme.set_dark_title_bar(self, bool(tokens.get("dark", True)))
        self.current_dark = bool(tokens.get("dark", True))

    def toggle_dark(self) -> None:
        self.settings.theme = theme.DEFAULT_LIGHT if self.current_dark else theme.DEFAULT_DARK
        combo = self.settings_page.theme
        combo.blockSignals(True)
        combo.setCurrentIndex(max(0, combo.findData(self.settings.theme)))
        combo.blockSignals(False)
        self.save_settings("theme")

    # ---------- settings ----------
    def save_settings(self, key: str | None = None) -> None:
        self.settings.save()
        if key in ("theme", "accent"):
            self.apply_theme()
        elif key == "hotkey":
            self.register_hotkey()
            self.downloads.settings_changed()
        elif key == "youtube_mode":
            self.downloads.settings_changed()
        elif key == "parallel":
            self.jobs.set_paused(self.jobs.paused)  # starts more jobs if the limit went up
        elif key == "start_with_windows":
            try:
                system.set_start_with_windows(self.settings.start_with_windows)
            except OSError as e:
                self.toast(f"Couldn't change startup setting: {e}", "error")

    def register_hotkey(self) -> None:
        ok, msg = self.hotkey.register(self.settings.hotkey)
        self.settings_page.set_hotkey_status(ok, msg)
        if not ok:
            self.toast(msg, "error", 6000)

    # ---------- links ----------
    @staticmethod
    def clipboard_text() -> str:
        return (QGuiApplication.clipboard().text() or "").strip()

    def set_clipboard(self, text: str) -> None:
        self.last_clip = text
        QGuiApplication.clipboard().setText(text)

    def queue_text(self, text: str, mode: str | None = None) -> bool:
        links = find_urls(text)
        if not links:
            self.toast("No Instagram, YouTube or Spotify link found.", "error")
            return False
        added = [self.jobs.add(kind, url, mode if kind == "youtube" else None) for kind, url in links]
        n = sum(1 for j in added if j)
        if n:
            self.toast(f"Added {n} download{'s' if n > 1 else ''} to the queue.")
        else:
            self.toast("Already in the queue.")
        return True

    def on_hotkey(self) -> None:
        exe, pid = system.foreground_info()
        in_spotify = exe == "spotify.exe"
        if not self.settings.browser_grab or in_spotify or pid == os.getpid():
            found = find_url(self.clipboard_text())
            if found and (found[0] == "spotify" or not in_spotify):
                self.queue_text(found[1])
            elif in_spotify:
                self.toast("In Spotify: right-click the song → Share → Copy Song Link, then press the hotkey.",
                           "error", 6000)
            else:
                self.toast("No Instagram, YouTube or Spotify link on the clipboard.", "error")
            return

        self.grabbing = True
        old = self.clipboard_text()
        try:
            copy_address_bar(QApplication.processEvents)
            grabbed = self.clipboard_text()
        finally:
            self.last_clip = old
            if old:  # put the user's previous clipboard text back
                QGuiApplication.clipboard().setText(old)
            self.grabbing = False
        found = find_url(grabbed)
        if found:
            self.queue_text(found[1])
        else:
            self.toast("No supported link found. Focus your browser on an Instagram reel, a YouTube video "
                       "or a Spotify track first.", "error", 6000)

    def _clipboard_changed(self) -> None:
        if self.grabbing:
            return
        text = self.clipboard_text()
        if text == self.last_clip:
            return
        self.last_clip = text
        if self.settings.clipboard_auto and find_url(text):
            self.queue_text(text)

    def dragEnterEvent(self, e):
        md = e.mimeData()
        if md.hasText() or md.hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        md = e.mimeData()
        text = md.text() if md.hasText() else ""
        for u in md.urls():
            if u.isLocalFile() and u.toLocalFile().lower().endswith(".txt"):
                try:
                    with open(u.toLocalFile(), encoding="utf-8", errors="replace") as f:
                        text += "\n" + f.read(1_000_000)
                except OSError:
                    pass
            elif not u.isLocalFile():
                text += "\n" + u.toString()
        if text.strip():
            self.go(DOWNLOADS)
            self.queue_text(text)

    # ---------- job results ----------
    def _job_finished(self, job_id: int, result) -> None:
        job = self.jobs.jobs.get(job_id)
        self.history.add(result.title, job.kind if job else "", job.url if job else "", result.path, result.size)
        if self.settings.sound:
            system.beep(True)
        self.toast(f"Saved: {result.title}", "ok")  # in-window toast, or a Windows notification when hidden
        self.tray.setToolTip(self._tray_tip())

    def _job_failed(self, job_id: int, message: str, action, _details: str) -> None:
        if self.settings.sound:
            system.beep(False)
        self.toast(f"Download failed: {message}", "error", 8000)

    def fix(self, action) -> None:
        if action == "cookies":
            self.go(ACCOUNTS)
        elif action == "ffmpeg":
            self.go(ABOUT)
        elif action == "update":
            self.go(ABOUT)
            self.about.update_ytdlp()

    # ---------- tray ----------
    def _tray(self) -> None:
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(APP_TITLE)
        menu = QMenu()
        menu.addAction("Open Media Downloader", self.show_window)
        menu.addAction("Download link on clipboard", lambda: self.queue_text(self.clipboard_text()))
        self.pause_action = QAction("Pause queue", menu, checkable=True)
        self.pause_action.toggled.connect(self._tray_pause)
        menu.addAction(self.pause_action)
        menu.addSeparator()
        menu.addAction("Quit", self.quit)
        self.tray.setContextMenu(menu)
        self.tray_menu = menu
        self.tray.activated.connect(
            lambda reason: self.show_window() if reason == QSystemTrayIcon.Trigger else None)
        self.tray.messageClicked.connect(self.show_window)
        self.tray.show()

    def _tray_tip(self) -> str:
        n = self.jobs.active_count()
        return f"{APP_TITLE}: {n} downloading" if n else APP_TITLE

    def _tray_pause(self, paused: bool) -> None:
        if paused != self.jobs.paused:
            self.downloads._toggle_pause()

    def tray_pause_changed(self, paused: bool) -> None:
        self.pause_action.blockSignals(True)
        self.pause_action.setChecked(paused)
        self.pause_action.blockSignals(False)

    def show_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, e):
        if not self.quitting and self.settings.minimize_to_tray and QSystemTrayIcon.isSystemTrayAvailable():
            e.ignore()
            self.hide()
            if not self.tray_hint_shown:
                self.tray_hint_shown = True
                self.tray.showMessage(APP_TITLE, "Still running in the tray. The hotkey keeps working.",
                                      QSystemTrayIcon.Information, 3000)
            return
        if not self.quitting and not self._confirm_quit():
            e.ignore()
            return
        self.hotkey.unregister()
        self.tray.hide()
        e.accept()
        QApplication.instance().quit()

    def _confirm_quit(self) -> bool:
        n = self.jobs.active_count()
        return n == 0 or QMessageBox.question(
            self, "Quit", f"{n} download{'s are' if n > 1 else ' is'} still running. Quit anyway?") == QMessageBox.Yes

    def quit(self) -> None:
        if not self._confirm_quit():
            return
        self.quitting = True
        self.close()
