"""Reusable widgets: download card, toast, and small layout helpers."""

import os
import subprocess
import sys

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from ..core.detect import SITE_NAMES


class Icon:
    """Segoe Fluent Icons / MDL2 Assets glyphs (built into Windows 10 and 11)."""
    DOWNLOAD = ""
    HISTORY = ""
    SETTINGS = ""
    ACCOUNT = ""
    INFO = ""
    THEME = ""
    CANCEL = ""
    RETRY = ""
    PLAY = ""
    FOLDER = ""
    VIDEO = ""
    MUSIC = ""
    DONE = ""
    WARNING = ""
    CLOSE = ""


def icon_button(glyph: str, tooltip: str, slot=None) -> QToolButton:
    b = QToolButton()
    b.setObjectName("iconButton")
    b.setText(glyph)
    b.setToolTip(tooltip)
    b.setAccessibleName(tooltip)
    b.setCursor(Qt.PointingHandCursor)
    if slot:
        b.clicked.connect(slot)
    return b


def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def repolish(w: QWidget) -> None:
    """Re-apply the stylesheet after a dynamic property changed."""
    w.style().unpolish(w)
    w.style().polish(w)


def card(*, spacing: int = 12) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(20, 16, 20, 18)
    lay.setSpacing(spacing)
    return f, lay


def setting_row(title: str, hint: str, control: QWidget) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    text = QVBoxLayout()
    text.setSpacing(2)
    text.addWidget(label(title))
    if hint:
        text.addWidget(label(hint, "muted", wrap=True))
    lay.addLayout(text, 1)
    lay.addWidget(control, 0, Qt.AlignVCenter)
    return w


def human_size(n) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024


def human_eta(seconds) -> str:
    if seconds is None:
        return ""
    seconds = int(seconds)
    return f"{seconds // 60}:{seconds % 60:02d} left" if seconds >= 60 else f"{seconds}s left"


def open_path(path: str) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def show_in_folder(path: str) -> None:
    if sys.platform == "win32" and os.path.exists(path):
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    else:
        open_path(os.path.dirname(path))


class DownloadCard(QFrame):
    cancel_clicked = Signal(int)
    retry_clicked = Signal(int)
    remove_clicked = Signal(int)
    fix_clicked = Signal(str)  # action name: cookies | ffmpeg | update

    def __init__(self, job, animate: bool = True):
        super().__init__()
        self.setObjectName("card")
        self.job_id = job.id
        self.path = ""
        self.action = None
        self.state = "queued"

        row = QHBoxLayout(self)
        row.setContentsMargins(14, 14, 14, 14)
        row.setSpacing(14)

        self.thumb = label(Icon.VIDEO if job.mode == "mp4" else Icon.MUSIC, "thumb")
        self.thumb.setFixedSize(128, 72)
        self.thumb.setAlignment(Qt.AlignCenter)
        row.addWidget(self.thumb)

        body = QVBoxLayout()
        body.setSpacing(6)
        top = QHBoxLayout()
        self.title = label(job.url, "cardTitle")
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        top.addWidget(self.title, 1)
        top.addWidget(label(f"{SITE_NAMES[job.kind]} · {job.mode.upper()}", "siteBadge"))
        body.addLayout(top)

        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        body.addWidget(self.bar)

        bottom = QHBoxLayout()
        self.meta = label("Waiting in queue", "cardMeta")
        self.meta.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bottom.addWidget(self.meta, 1)
        self.fix_btn = QPushButton("Fix")
        self.fix_btn.setCursor(Qt.PointingHandCursor)
        self.fix_btn.clicked.connect(lambda: self.fix_clicked.emit(self.action))
        self.retry_btn = icon_button(Icon.RETRY, "Retry", lambda: self.retry_clicked.emit(self.job_id))
        self.open_btn = icon_button(Icon.PLAY, "Open file", lambda: open_path(self.path))
        self.folder_btn = icon_button(Icon.FOLDER, "Show in folder", lambda: show_in_folder(self.path))
        self.cancel_btn = icon_button(Icon.CANCEL, "Cancel", lambda: self.cancel_clicked.emit(self.job_id))
        self.remove_btn = icon_button(Icon.CLOSE, "Remove from list", lambda: self.remove_clicked.emit(self.job_id))
        for b in (self.fix_btn, self.retry_btn, self.open_btn, self.folder_btn, self.cancel_btn, self.remove_btn):
            bottom.addWidget(b)
        body.addLayout(bottom)
        row.addLayout(body, 1)
        self._set_state("queued")
        if not animate:
            return

        # Fade in
        effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(effect)
        self._fade = QPropertyAnimation(effect, b"opacity", self)
        self._fade.setDuration(180)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.setEasingCurve(QEasingCurve.OutCubic)
        self._fade.finished.connect(lambda: self.setGraphicsEffect(None))  # effects blur text if left on
        self._fade.start()

    def _set_state(self, state: str) -> None:
        self.state = state
        active = state in ("queued", "running")
        self.cancel_btn.setVisible(active)
        self.retry_btn.setVisible(state in ("failed", "cancelled"))
        self.open_btn.setVisible(state == "done")
        self.folder_btn.setVisible(state == "done")
        self.remove_btn.setVisible(not active)
        self.fix_btn.setVisible(state == "failed" and bool(self.action))
        self.bar.setProperty("state", state)
        repolish(self.bar)

    def set_meta(self, title: str, thumb) -> None:
        self.title.setText(title)
        self.title.setToolTip(title)
        if thumb:
            pm = QPixmap()
            if pm.loadFromData(thumb):
                self.thumb.setPixmap(pm.scaled(self.thumb.size(), Qt.KeepAspectRatioByExpanding,
                                               Qt.SmoothTransformation).copy(0, 0, 128, 72))

    def set_status(self, text: str) -> None:
        if self.state == "queued":
            self._set_state("running")
        self.meta.setText(text)
        if text.startswith(("Converting", "Merging", "Processing", "Reading", "Finding")):
            self.bar.setRange(0, 0)  # busy animation while there is no byte progress

    def set_progress(self, fraction, done, total, speed, eta) -> None:
        if self.state == "queued":
            self._set_state("running")
        if fraction is None:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(fraction * 1000))
        parts = [f"{human_size(done)} of {human_size(total)}" if total else human_size(done)]
        if speed:
            parts.append(f"{human_size(speed)}/s")
        if eta:
            parts.append(human_eta(eta))
        self.meta.setText("  ·  ".join(parts))

    def set_done(self, result) -> None:
        self.path = result.path
        self.bar.setRange(0, 1000)
        self.bar.setValue(1000)
        self.meta.setText(f"Saved  ·  {human_size(result.size)}  ·  {os.path.basename(result.path)}")
        self.meta.setToolTip(result.path)
        self._set_state("done")

    def set_failed(self, message: str, action, details: str) -> None:
        self.action = action
        self.bar.setRange(0, 1000)
        self.bar.setValue(1000)
        self.meta.setText(message)
        self.meta.setToolTip(details)
        self.fix_btn.setText({"cookies": "Add cookies", "ffmpeg": "Get ffmpeg", "update": "Update yt-dlp"}
                             .get(action, "Fix"))
        self._set_state("failed")

    def set_cancelled(self) -> None:
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.meta.setText("Cancelled")
        self._set_state("cancelled")

    def set_queued(self) -> None:
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.meta.setText("Waiting in queue")
        self.meta.setToolTip("")
        self._set_state("queued")


class Toast(QFrame):
    """Small message in the bottom-right corner of the window, gone after a few seconds."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("toast")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        self.text = label("", wrap=True)
        self.text.setMaximumWidth(360)
        lay.addWidget(self.text)
        self.action_btn = QPushButton()
        self.action_btn.setObjectName("primary")
        self.action_btn.setCursor(Qt.PointingHandCursor)
        self.action_btn.clicked.connect(self._run_action)
        lay.addWidget(self.action_btn)
        self.action = None
        self.timer = QTimer(self, singleShot=True, timeout=self.hide)
        self.hide()

    def _run_action(self):
        self.hide()
        if self.action:
            self.action()

    def show_message(self, text: str, kind: str = "info", ms: int = 4000,
                     action_text: str = "", action=None) -> None:
        self.action = action
        self.action_btn.setText(action_text)
        self.action_btn.setVisible(bool(action_text and action))
        self.text.setText(text)
        self.setProperty("kind", kind)
        repolish(self)
        self.adjustSize()
        p = self.parentWidget()
        self.move(p.width() - self.width() - 24, p.height() - self.height() - 24)
        self.show()
        self.raise_()
        self.timer.start(ms)
