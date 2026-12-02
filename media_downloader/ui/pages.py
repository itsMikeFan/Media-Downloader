"""The app's pages: Downloads, History, Accounts & cookies, Settings, About."""

import os
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QColorDialog, QComboBox,
                               QFileDialog, QFrame, QHBoxLayout, QHeaderView, QKeySequenceEdit,
                               QLineEdit, QMenu, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSpinBox, QToolButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import APP_TITLE, REPO_URL, __version__, updater
from ..core import cookies
from ..core.detect import SITE_NAMES, find_url
from ..paths import APP_DIR, COOKIES_FILE, USER_THEMES_DIR, FROZEN, ffmpeg_available
from ..integrations.hotkey import parse_hotkey
from .theme import ACCENT_PRESETS
from .widgets import (DownloadCard, Icon, card, human_size, label, open_path, repolish,
                      setting_row, show_in_folder)


def scaffold(title: str, subtitle: str = ""):
    """A scrollable page with a title. Returns (page widget, content layout)."""
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.NoFrame)
    body = QWidget()
    body.setObjectName("scrollBody")
    lay = QVBoxLayout(body)
    lay.setContentsMargins(32, 28, 32, 28)
    lay.setSpacing(16)
    lay.addWidget(label(title, "pageTitle"))
    if subtitle:
        lay.addWidget(label(subtitle, "muted", wrap=True))
    scroll.setWidget(body)
    return scroll, lay


def primary(text: str, slot=None) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("primary")
    b.setCursor(Qt.PointingHandCursor)
    if slot:
        b.clicked.connect(slot)
    return b


def button(text: str, slot=None, name: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    if name:
        b.setObjectName(name)
    if slot:
        b.clicked.connect(slot)
    return b


# ---------------------------------------------------------------- Downloads
class DownloadsPage(QScrollArea):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.cards: dict[int, DownloadCard] = {}
        page, lay = scaffold("Downloads", "")
        self.setWidget(page.takeWidget())
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)

        # Link bar
        bar_card, bar = card()
        row = QHBoxLayout()
        self.site = label(Icon.DOWNLOAD, "icon")
        self.site.setStyleSheet("font-size: 16pt;")
        self.site.setFixedWidth(32)
        row.addWidget(self.site)
        self.link = QLineEdit()
        self.link.setObjectName("linkInput")
        self.link.setPlaceholderText("Paste an Instagram, YouTube or Spotify link")
        self.link.setAccessibleName("Link to download")
        self.link.setClearButtonEnabled(True)
        self.link.textChanged.connect(self._on_text)
        self.link.returnPressed.connect(self._download)
        row.addWidget(self.link, 1)
        self.format = QComboBox()
        self.format.addItem("MP3 audio", "mp3")
        self.format.addItem("MP4 video", "mp4")
        self.format.setAccessibleName("YouTube format")
        self.format.setVisible(False)
        row.addWidget(self.format)
        row.addWidget(primary("Download", self._download))
        bar.addLayout(row)
        self.hint = label("", "muted")
        bar.addWidget(self.hint)
        lay.addWidget(bar_card)

        # Queue header
        head = QHBoxLayout()
        head.addWidget(label("Queue", "sectionTitle"))
        head.addStretch()
        self.pause_btn = button("Pause queue", self._toggle_pause)
        head.addWidget(self.pause_btn)
        head.addWidget(button("Clear finished", self.clear_finished))
        lay.addLayout(head)

        # Empty state
        self.empty = QWidget()
        e = QVBoxLayout(self.empty)
        e.setContentsMargins(0, 48, 0, 48)
        big = label(Icon.DOWNLOAD, "icon")
        big.setAlignment(Qt.AlignCenter)
        e.addWidget(big)
        self.empty_text = label("", "muted", wrap=True)
        self.empty_text.setAlignment(Qt.AlignCenter)
        e.addWidget(self.empty_text)
        lay.addWidget(self.empty)
        self._update_hint()

        self.list = QVBoxLayout()
        self.list.setSpacing(10)
        lay.addLayout(self.list)
        lay.addStretch()

        paste = QShortcut(QKeySequence.Paste, self)
        paste.setContext(Qt.WidgetWithChildrenShortcut)
        paste.activated.connect(self._paste_anywhere)

        jobs = win.jobs
        jobs.added.connect(self._add_card)
        jobs.sig.progress.connect(lambda i, *a: self._card(i, "set_progress", *a))
        jobs.sig.meta.connect(lambda i, *a: self._card(i, "set_meta", *a))
        jobs.sig.status.connect(lambda i, *a: self._card(i, "set_status", *a))
        jobs.sig.finished.connect(lambda i, *a: self._card(i, "set_done", *a))
        jobs.sig.failed.connect(lambda i, *a: self._card(i, "set_failed", *a))
        jobs.sig.cancelled.connect(lambda i: self._card(i, "set_cancelled"))
        self._refresh_empty()

    def _update_hint(self):
        hk = self.win.settings.hotkey.upper()
        self.hint.setText(f"Tip: press {hk} on a reel or video in your browser, or Ctrl+V anywhere on this page.")
        self.empty_text.setText(f"Nothing here yet.\nPress {hk} on a reel or video in your browser, "
                                "or paste a link above.")

    def settings_changed(self):
        self._update_hint()
        self.format.setCurrentIndex(0 if self.win.settings.youtube_mode == "mp3" else 1)

    def _on_text(self, text: str):
        found = find_url(text)
        kind = found[0] if found else None
        self.site.setText({"instagram": Icon.VIDEO, "youtube": Icon.PLAY, "spotify": Icon.MUSIC}.get(kind, Icon.DOWNLOAD))
        self.site.setToolTip(SITE_NAMES.get(kind, ""))
        self.format.setVisible(kind == "youtube")
        if kind == "youtube":
            self.format.setCurrentIndex(0 if self.win.settings.youtube_mode == "mp3" else 1)

    def _download(self):
        text = self.link.text().strip()
        mode = self.format.currentData() if self.format.isVisible() else None
        if self.win.queue_text(text, mode):
            self.link.clear()

    def _paste_anywhere(self):
        if self.link.hasFocus():
            self.link.paste()
        else:
            self.win.queue_text(self.win.clipboard_text())

    def _toggle_pause(self):
        paused = not self.win.jobs.paused
        self.win.jobs.set_paused(paused)
        self.pause_btn.setText("Resume queue" if paused else "Pause queue")
        self.win.tray_pause_changed(paused)

    def _add_card(self, job):
        c = DownloadCard(job, self.win.animate)
        c.cancel_clicked.connect(self.win.jobs.cancel)
        c.retry_clicked.connect(self._retry)
        c.remove_clicked.connect(self._remove)
        c.fix_clicked.connect(self.win.fix)
        self.cards[job.id] = c
        self.list.insertWidget(0, c)  # newest on top
        self._refresh_empty()

    def _card(self, job_id: int, method: str, *args):
        c = self.cards.get(job_id)
        if c:
            getattr(c, method)(*args)

    def _retry(self, job_id: int):
        self._card(job_id, "set_queued")
        self.win.jobs.retry(job_id)

    def _remove(self, job_id: int):
        c = self.cards.pop(job_id, None)
        if c:
            c.deleteLater()
        self.win.jobs.forget(job_id)
        self._refresh_empty()

    def clear_finished(self):
        for jid, c in list(self.cards.items()):
            if c.state not in ("queued", "running"):
                self._remove(jid)

    def _refresh_empty(self):
        self.empty.setVisible(not self.cards)


# ---------------------------------------------------------------- History
class HistoryPage(QScrollArea):
    def __init__(self, win):
        super().__init__()
        self.win = win
        page, lay = scaffold("History", "Everything you've downloaded. Double-click to open.")
        self.setWidget(page.takeWidget())
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)

        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by title")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)
        row.addWidget(self.search, 1)
        self.site = QComboBox()
        self.site.addItem("All sites", "")
        for key, name in SITE_NAMES.items():
            self.site.addItem(name, key)
        self.site.currentIndexChanged.connect(self.refresh)
        row.addWidget(self.site)
        row.addWidget(button("Clear history", self._clear, "danger"))
        lay.addLayout(row)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Title", "Site", "Date", "Size"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.setMinimumHeight(420)
        h = self.tree.header()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        for i in (1, 2, 3):
            h.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        self.tree.itemDoubleClicked.connect(lambda it: self._open(it.data(0, Qt.UserRole)))
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.tree, 1)
        self.refresh()

    def refresh(self):
        self.tree.clear()
        for r in self.win.history.search(self.search.text(), self.site.currentData() or ""):
            when = datetime.fromtimestamp(r["finished_at"]).strftime("%d %b %Y, %H:%M")
            it = QTreeWidgetItem([r["title"], SITE_NAMES.get(r["site"], r["site"]), when, human_size(r["size"])])
            it.setData(0, Qt.UserRole, r)
            it.setToolTip(0, r["path"])
            self.tree.addTopLevelItem(it)

    def _open(self, r):
        if os.path.exists(r["path"]):
            open_path(r["path"])
        else:
            self.win.toast("That file was moved or deleted.", "error")

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        if not it:
            return
        r = it.data(0, Qt.UserRole)
        m = QMenu(self)
        m.addAction("Open", lambda: self._open(r))
        m.addAction("Show in folder", lambda: show_in_folder(r["path"]))
        m.addAction("Copy link", lambda: self.win.set_clipboard(r["url"]))
        m.addAction("Download again", lambda: self.win.queue_text(r["url"]))
        m.addSeparator()
        m.addAction("Remove from history", lambda: (self.win.history.delete(r["id"]), self.refresh()))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def _clear(self):
        if QMessageBox.question(self, "Clear history",
                                "Remove every entry from the history list?\nYour downloaded files are not deleted.") \
                == QMessageBox.Yes:
            self.win.history.clear()
            self.refresh()


# ---------------------------------------------------------------- Accounts & cookies
class DropZone(QFrame):
    file_dropped = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)

    def _set_active(self, on: bool):
        self.setProperty("active", "true" if on else "false")
        repolish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._set_active(True)

    def dragLeaveEvent(self, e):
        self._set_active(False)

    def dropEvent(self, e):
        self._set_active(False)
        urls = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if urls:
            e.acceptProposedAction()
            self.file_dropped.emit(urls[0])


SOURCES = [
    ("file", "Imported cookies file (recommended)"),
    ("firefox", "Firefox (read directly from the browser)"),
    ("chrome", "Chrome"),
    ("edge", "Edge"),
    ("brave", "Brave"),
    ("opera", "Opera"),
    ("none", "Don't use cookies"),
]


class AccountsPage(QScrollArea):
    def __init__(self, win):
        super().__init__()
        self.win = win
        page, lay = scaffold(
            "Accounts & cookies",
            "Instagram, and some YouTube videos, only download when you're logged in. Media Downloader "
            "uses your own browser login cookies for that. You never type a password here.",
        )
        self.setWidget(page.takeWidget())
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)

        # Status
        st_card, st = card()
        st.addWidget(label("Status", "sectionTitle"))
        self.status_labels = {}
        for site in ("instagram", "youtube"):
            row = QHBoxLayout()
            row.addWidget(label(SITE_NAMES[site]))
            row.addStretch()
            lb = label("")
            self.status_labels[site] = lb
            row.addWidget(lb)
            st.addLayout(row)
        self.source_note = label("", "muted", wrap=True)
        st.addWidget(self.source_note)
        lay.addWidget(st_card)

        # Import
        self.drop = DropZone()
        dz = QVBoxLayout(self.drop)
        dz.setContentsMargins(24, 24, 24, 24)
        dz.setSpacing(10)
        icon = label("", "icon")  # Upload arrow
        icon.setAlignment(Qt.AlignCenter)
        dz.addWidget(icon)
        t = label("Drop your cookies.txt here", "sectionTitle")
        t.setAlignment(Qt.AlignCenter)
        dz.addWidget(t)
        sub = label("Files for Instagram and YouTube can both be added; they are merged.", "muted", wrap=True)
        sub.setAlignment(Qt.AlignCenter)
        dz.addWidget(sub)
        b = primary("Choose cookies.txt…", self._choose)
        b.setMaximumWidth(220)
        dz.addWidget(b, 0, Qt.AlignCenter)
        self.drop.file_dropped.connect(self.import_file)
        lay.addWidget(self.drop)

        # How to
        how_card, how = card(spacing=8)
        how.addWidget(label("How to get your cookies.txt", "sectionTitle"))
        steps = [
            "1.  In your browser, install a cookies.txt exporter, for example “Get cookies.txt LOCALLY” "
            "(Chrome, Edge, Brave) or “cookies.txt” (Firefox).",
            "2.  Open instagram.com (or youtube.com) and make sure you're logged in.",
            "3.  Click the extension and export the cookies for the current site.",
            "4.  Drop the downloaded file above. You can delete the original afterwards.",
            "Cookies expire after a while, or when you log out in the browser. If downloads start asking you to "
            "log in again, export a fresh file and import it here.",
        ]
        for s in steps:
            how.addWidget(label(s, "muted" if not s[0].isdigit() else "", wrap=True))
        lay.addWidget(how_card)

        # Source
        src_card, src = card()
        src.addWidget(label("Where to get cookies from", "sectionTitle"))
        self.source = QComboBox()
        for key, text in SOURCES:
            self.source.addItem(text, key)
        self.source.currentIndexChanged.connect(self._source_changed)
        src.addWidget(self.source)
        self.warning = QFrame()
        self.warning.setObjectName("warningBox")
        w = QVBoxLayout(self.warning)
        w.setContentsMargins(12, 8, 12, 8)
        w.addWidget(label("On Windows, Chrome-based browsers lock and encrypt their cookies, so reading them "
                          "directly usually fails. Use an imported file or Firefox instead.", wrap=True))
        src.addWidget(self.warning)
        lay.addWidget(src_card)

        # Privacy + manage
        pv_card, pv = card()
        pv.addWidget(label("Privacy", "sectionTitle"))
        pv.addWidget(label(
            "Your cookies log you into your account, so treat them like a password. They are stored only on this "
            f"computer in {COOKIES_FILE}, are never shown in the app or written to logs, and are sent only to the "
            "site you download from. Never share this file or commit it to a repository.", "muted", wrap=True))
        row = QHBoxLayout()
        row.addWidget(button("Open cookies folder", lambda: open_path(str(APP_DIR))))
        row.addStretch()
        row.addWidget(button("Forget cookies", self._forget, "danger"))
        pv.addLayout(row)
        lay.addWidget(pv_card)
        lay.addStretch()

        self.refresh()

    def refresh(self):
        s = self.win.settings
        self.source.blockSignals(True)
        self.source.setCurrentIndex(max(0, [k for k, _ in SOURCES].index(s.cookie_source)))
        self.source.blockSignals(False)
        self.warning.setVisible(s.cookie_source in ("chrome", "edge", "brave", "opera"))

        st = cookies.status()
        for site, lb in self.status_labels.items():
            info = st[site]
            if not info.logged_in:
                text, name = "Not added", "muted"
            elif info.expired:
                text, name = "Expired. Import a fresh file", "statusBad"
            elif info.expires:
                text, name = f"Logged in · until {info.expires:%d %b %Y}", "statusGood"
            else:
                text, name = "Logged in", "statusGood"
            lb.setText(text)
            lb.setObjectName(name)
            repolish(lb)
        notes = {"file": "", "none": "Cookies are turned off. Login-only reels will fail."}
        self.source_note.setText(notes.get(
            s.cookie_source, f"Currently reading cookies from {s.cookie_source.title()}; the status above "
                             "shows the imported file only."))
        self.source_note.setVisible(bool(self.source_note.text()))

    def _source_changed(self):
        self.win.settings.cookie_source = self.source.currentData()
        self.win.save_settings()
        self.refresh()

    def _choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose cookies.txt", str(Path.home() / "Downloads"),
                                              "Cookie files (*.txt);;All files (*)")
        if path:
            self.import_file(path)

    def import_file(self, path: str):
        try:
            n = cookies.import_file(Path(path))
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Couldn't import cookies", str(e))
            return
        if self.win.settings.cookie_source != "file":
            self.win.settings.cookie_source = "file"
            self.win.save_settings()
        self.refresh()
        self.win.toast(f"Imported {n} cookies.", "ok")
        if Path(path).resolve() != COOKIES_FILE.resolve() and QMessageBox.question(
                self, "Delete the original?",
                f"The cookies are now stored safely by the app.\n\nDelete the original file?\n{path}") == QMessageBox.Yes:
            try:
                os.remove(path)
            except OSError as e:
                QMessageBox.warning(self, "Couldn't delete the file", str(e))

    def _forget(self):
        if QMessageBox.question(self, "Forget cookies",
                                "Delete the stored cookies file? Login-only downloads will stop working "
                                "until you import cookies again.") == QMessageBox.Yes:
            cookies.forget()
            self.refresh()
            self.win.toast("Cookies deleted.")


# ---------------------------------------------------------------- Settings
class HotkeyEdit(QKeySequenceEdit):
    """Records one key combination while this box has focus (normal in-window key events only)."""
    focused = Signal()
    done = Signal(str)  # 'ctrl+shift+d' style, the format the settings file uses

    def __init__(self, combo: str):
        super().__init__()
        self.setMaximumSequenceLength(1)
        self.set_combo(combo)
        self.editingFinished.connect(self._finish)

    def set_combo(self, combo: str):
        self.blockSignals(True)
        self.setKeySequence(QKeySequence("+".join(p.capitalize() for p in combo.split("+"))))
        self.blockSignals(False)

    def _finish(self):
        self.done.emit(self.keySequence().toString(QKeySequence.PortableText).lower())

    def focusInEvent(self, e):
        self.focused.emit()
        super().focusInEvent(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self._finish()  # always re-registers, even if nothing new was pressed


class SettingsPage(QScrollArea):
    def __init__(self, win):
        super().__init__()
        self.win = win
        s = win.settings
        page, lay = scaffold("Settings")
        self.setWidget(page.takeWidget())
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)

        # Appearance
        ap_card, ap = card()
        ap.addWidget(label("Appearance", "sectionTitle"))
        self.theme = QComboBox()
        self.theme.addItem("System (follows Windows)", "system")
        for key, t in win.themes.items():
            self.theme.addItem(t["name"], key)
        self.theme.setCurrentIndex(max(0, self.theme.findData(s.theme)))
        self.theme.currentIndexChanged.connect(self._theme_changed)
        ap.addWidget(setting_row("Theme", "Add your own: drop a JSON theme file into the themes folder.", self.theme))

        sw = QWidget()
        swl = QHBoxLayout(sw)
        swl.setContentsMargins(0, 0, 0, 0)
        swl.setSpacing(6)
        self.swatches = QButtonGroup(self)
        self.swatches.setExclusive(True)
        default = QToolButton()
        default.setObjectName("chip")
        default.setText("Theme")
        default.setCheckable(True)
        default.setToolTip("Use the theme's own accent")
        default.setProperty("accent", "")
        default.setCursor(Qt.PointingHandCursor)
        self.swatches.addButton(default)
        swl.addWidget(default)
        for color in ACCENT_PRESETS:
            b = QToolButton()
            b.setObjectName("swatch")
            b.setCheckable(True)
            b.setToolTip(color)
            b.setAccessibleName(f"Accent {color}")
            b.setProperty("accent", color)
            b.setStyleSheet(f"QToolButton#swatch {{ background: {color}; }}")
            b.setCursor(Qt.PointingHandCursor)
            self.swatches.addButton(b)
            swl.addWidget(b)
        custom = QToolButton()
        custom.setObjectName("chip")
        custom.setText("Custom…")
        custom.setCursor(Qt.PointingHandCursor)
        custom.clicked.connect(self._custom_accent)
        swl.addWidget(custom)
        for b in self.swatches.buttons():
            b.setChecked(b.property("accent") == s.accent)
        self.swatches.buttonClicked.connect(lambda b: self._set_accent(b.property("accent")))
        ap.addWidget(setting_row("Accent colour", "", sw))
        row = QHBoxLayout()
        row.addWidget(button("Open themes folder", lambda: open_path(str(USER_THEMES_DIR))))
        row.addStretch()
        ap.addLayout(row)
        lay.addWidget(ap_card)

        # Downloads
        dl_card, dl = card()
        dl.addWidget(label("Downloads", "sectionTitle"))
        self.video_folder = self._folder_row(dl, "Video folder", "Instagram reels and YouTube videos", "video_folder")
        self.music_folder = self._folder_row(dl, "Music folder", "MP3s from YouTube and Spotify", "music_folder")
        self.yt_mode = QComboBox()
        self.yt_mode.addItem("MP3 audio", "mp3")
        self.yt_mode.addItem("MP4 video", "mp4")
        self.yt_mode.setCurrentIndex(self.yt_mode.findData(s.youtube_mode))
        self.yt_mode.currentIndexChanged.connect(lambda: self._set("youtube_mode", self.yt_mode.currentData()))
        dl.addWidget(setting_row("YouTube saves as", "Used by the hotkey and clipboard", self.yt_mode))
        self.bitrate = QComboBox()
        for b in ("128", "192", "256", "320"):
            self.bitrate.addItem(f"{b} kbps", b)
        self.bitrate.setCurrentIndex(max(0, self.bitrate.findData(s.bitrate)))
        self.bitrate.currentIndexChanged.connect(lambda: self._set("bitrate", self.bitrate.currentData()))
        dl.addWidget(setting_row("MP3 quality", "", self.bitrate))
        self.parallel = QSpinBox()
        self.parallel.setRange(1, 4)
        self.parallel.setValue(s.parallel)
        self.parallel.valueChanged.connect(lambda v: self._set("parallel", v))
        dl.addWidget(setting_row("Downloads at the same time", "1 is gentlest on Instagram", self.parallel))
        lay.addWidget(dl_card)

        # Shortcuts
        sc_card, sc = card()
        sc.addWidget(label("Shortcuts", "sectionTitle"))
        hk = QWidget()
        hkl = QHBoxLayout(hk)
        hkl.setContentsMargins(0, 0, 0, 0)
        self.hotkey = HotkeyEdit(s.hotkey)
        self.hotkey.setFixedWidth(170)
        self.hotkey.setAccessibleName("Global hotkey. Click, then press the new key combination")
        self.hotkey.focused.connect(self.win.hotkey.unregister)  # so pressing the current hotkey records it
        self.hotkey.done.connect(self._hotkey_done)
        hkl.addWidget(self.hotkey)
        hkl.addWidget(button("Reset", lambda: self._hotkey_done("f9")))
        sc.addWidget(setting_row("Global hotkey", "Click the box and press the keys. Works while any app is focused",
                                 hk))
        self.grab = self._check(sc, "browser_grab", "Hotkey reads the link from the browser's address bar",
                                "Off: the hotkey downloads the link on your clipboard instead")
        self.clip = self._check(sc, "clipboard_auto", "Download links as soon as I copy them",
                                "Handy with Spotify's “Copy Song Link”")
        self.hotkey_status = label("", "muted")
        sc.addWidget(self.hotkey_status)
        lay.addWidget(sc_card)

        # System
        sy_card, sy = card()
        sy.addWidget(label("System", "sectionTitle"))
        self._check(sy, "minimize_to_tray", "Keep running in the tray when I close the window",
                    "The hotkey keeps working in the background")
        self._check(sy, "notifications", "Show a notification when a download finishes",
                    "Only while the window is hidden")
        self._check(sy, "sound", "Play a sound when a download finishes or fails", "")
        self._check(sy, "start_with_windows", "Start with Windows", "Starts minimised to the tray")
        lay.addWidget(sy_card)
        lay.addStretch()

    # helpers
    def _set(self, key: str, value):
        setattr(self.win.settings, key, value)
        self.win.save_settings(key)

    def _check(self, layout, key: str, title: str, hint: str) -> QCheckBox:
        cb = QCheckBox()
        cb.setAccessibleName(title)
        cb.setChecked(getattr(self.win.settings, key))
        cb.toggled.connect(lambda v: self._set(key, v))
        layout.addWidget(setting_row(title, hint, cb))
        return cb

    def _folder_row(self, layout, title: str, hint: str, key: str) -> QLineEdit:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        edit = QLineEdit(getattr(self.win.settings, key))
        edit.setReadOnly(True)
        edit.setMinimumWidth(280)
        h.addWidget(edit)

        def browse():
            d = QFileDialog.getExistingDirectory(self, title, edit.text())
            if d:
                edit.setText(os.path.normpath(d))
                self._set(key, edit.text())

        h.addWidget(button("Browse", browse))
        layout.addWidget(setting_row(title, hint, w))
        return edit

    def _theme_changed(self):
        self._set("theme", self.theme.currentData())

    def _set_accent(self, color: str):
        self._set("accent", color or "")

    def _custom_accent(self):
        c = QColorDialog.getColor(QColor(self.win.settings.accent or "#7C5CFF"), self, "Accent colour")
        if c.isValid():
            for b in self.swatches.buttons():
                b.setChecked(False)
            self._set_accent(c.name().upper())

    def _hotkey_done(self, combo: str):
        combo = combo.strip().lower() or self.win.settings.hotkey  # cleared box: keep the saved one
        try:
            parse_hotkey(combo)
        except ValueError as e:
            self.win.toast(str(e), "error")
            combo = self.win.settings.hotkey
        self.hotkey.set_combo(combo)
        if combo != self.win.settings.hotkey:
            self._set("hotkey", combo)  # saves and re-registers
        else:
            self.win.register_hotkey()  # put the unchanged hotkey back

    def set_hotkey_status(self, ok: bool, text: str):
        self.hotkey_status.setText(text)
        self.hotkey_status.setObjectName("muted" if ok else "statusBad")
        repolish(self.hotkey_status)


# ---------------------------------------------------------------- About
class AboutPage(QScrollArea):
    def __init__(self, win):
        super().__init__()
        self.win = win
        page, lay = scaffold("About")
        self.setWidget(page.takeWidget())
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)

        c, cl = card()
        cl.addWidget(label(f"{APP_TITLE} {__version__}", "sectionTitle"))
        cl.addWidget(label("Download Instagram reels, YouTube videos and Spotify songs with one hotkey.",
                           "muted", wrap=True))
        if REPO_URL:
            cl.addWidget(button("Project on GitHub", lambda: QDesktopServices.openUrl(QUrl(REPO_URL))),
                         0, Qt.AlignLeft)
        lay.addWidget(c)

        # Updates
        c, cl = card()
        cl.addWidget(label("Updates", "sectionTitle"))
        row = QHBoxLayout()
        self.app_status = label("", wrap=True)
        row.addWidget(self.app_status, 1)
        self.app_action = primary("", self._app_action)
        row.addWidget(self.app_action)
        self.check_btn = button("Check now", lambda: self.win.check_updates())
        row.addWidget(self.check_btn)
        cl.addLayout(row)
        self.app_progress = QProgressBar()
        self.app_progress.setRange(0, 100)
        self.app_progress.setVisible(False)
        cl.addWidget(self.app_progress)
        if updater.can_update():
            auto = QCheckBox()
            auto.setAccessibleName("Check for updates automatically")
            auto.setChecked(win.settings.auto_update)
            auto.toggled.connect(self._auto_toggled)
            cl.addWidget(setting_row("Check for updates automatically",
                                     "At start and twice a day. Updates install only when you agree.", auto))
        self.set_update_state("idle")
        lay.addWidget(c)

        c, cl = card()
        cl.addWidget(label("Components", "sectionTitle"))
        self.ytdlp = label("")
        self.update_btn = button("Update yt-dlp", self.update_ytdlp)
        self.update_btn.setVisible(not FROZEN)  # the built app gets new yt-dlp versions through app updates
        row = QHBoxLayout()
        row.addWidget(self.ytdlp, 1)
        row.addWidget(self.update_btn)
        cl.addLayout(row)
        self.update_note = label(
            "Sites change often. New app versions always include the newest yt-dlp." if FROZEN else
            "Sites change often; when downloads start failing, update yt-dlp first.", "muted", wrap=True)
        cl.addWidget(self.update_note)
        row = QHBoxLayout()
        self.ffmpeg = label("")
        row.addWidget(self.ffmpeg, 1)
        self.ffmpeg_btn = button("Get ffmpeg", lambda: QDesktopServices.openUrl(
            QUrl("https://www.gyan.dev/ffmpeg/builds/")))
        row.addWidget(self.ffmpeg_btn)
        cl.addLayout(row)
        lay.addWidget(c)

        c, cl = card()
        cl.addWidget(label("Your data", "sectionTitle"))
        cl.addWidget(label(f"Settings, cookies and history are stored in {APP_DIR}", "muted", wrap=True))
        cl.addWidget(button("Open app folder", lambda: open_path(str(APP_DIR))), 0, Qt.AlignLeft)
        lay.addWidget(c)
        lay.addStretch()
        self.proc = None
        self.refresh()

    def refresh(self):
        import yt_dlp
        self.ytdlp.setText(f"yt-dlp {yt_dlp.version.__version__}")
        ok = ffmpeg_available()
        self.ffmpeg.setText("ffmpeg: found" if ok else "ffmpeg: not found (needed for MP3 and merging video)")
        self.ffmpeg.setObjectName("" if ok else "statusBad")
        repolish(self.ffmpeg)
        self.ffmpeg_btn.setVisible(not ok)

    # app updates
    def _auto_toggled(self, on: bool):
        self.win.settings.auto_update = on
        self.win.save_settings()

    def set_update_state(self, state: str, version: str = "", percent=None, message: str = ""):
        self.update_state = state
        if not updater.can_update():
            text = "Running from source: update with git pull." if not FROZEN else \
                "Automatic updates aren't set up for this build."
        else:
            text = {
                "idle": f"You have version {__version__}.",
                "checking": "Checking for updates…",
                "current": f"You have the latest version ({__version__}).",
                "available": f"Version {version} is available.",
                "downloading": "Downloading the update…" + (f" {percent}%" if percent is not None else ""),
                "ready": f"Version {version} is ready. It installs when you quit the app.",
                "error": f"Update problem: {message}",
            }[state]
        self.app_status.setText(text)
        self.app_status.setObjectName("statusBad" if state == "error" else "")
        repolish(self.app_status)
        self.app_action.setText({"available": "Download and install", "ready": "Restart now"}.get(state, ""))
        self.app_action.setVisible(state in ("available", "ready"))
        self.check_btn.setVisible(updater.can_update() and state in ("idle", "current", "error"))
        self.app_progress.setVisible(state == "downloading")
        if state == "downloading":
            self.app_progress.setRange(0, 0 if percent is None else 100)
            self.app_progress.setValue(percent or 0)

    def _app_action(self):
        if self.update_state == "available":
            self.win.download_update()
        elif self.update_state == "ready":
            self.win.restart_for_update()

    def update_ytdlp(self):
        self.update_btn.setEnabled(False)
        self.update_btn.setText("Updating…")
        self.proc = QProcess(self)
        self.proc.finished.connect(self._updated)
        self.proc.start(sys.executable, ["-m", "pip", "install", "-U", "yt-dlp"])

    def _updated(self, code, _status):
        self.update_btn.setEnabled(True)
        self.update_btn.setText("Update yt-dlp")
        if code == 0:
            self.win.toast("yt-dlp updated. Restart the app to use the new version.", "ok", 6000)
        else:
            err = bytes(self.proc.readAllStandardError()).decode(errors="replace").strip().splitlines()
            self.win.toast("Update failed: " + (err[-1] if err else f"pip exited with {code}"), "error", 8000)
