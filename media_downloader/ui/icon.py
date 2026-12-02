"""The app icon, drawn in code so there are no binary assets to keep in sync."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def icon_pixmap(size: int = 256, color: str = "#7C5CFF") -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 256
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(8 * s, 8 * s, 240 * s, 240 * s), 56 * s, 56 * s)
    pen = QPen(QColor("#FFFFFF"), 22 * s, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawLine(QPointF(128 * s, 56 * s), QPointF(128 * s, 160 * s))  # arrow shaft
    arrow = QPainterPath(QPointF(80 * s, 116 * s))
    arrow.lineTo(128 * s, 164 * s)
    arrow.lineTo(176 * s, 116 * s)
    p.drawPath(arrow)
    p.drawLine(QPointF(72 * s, 198 * s), QPointF(184 * s, 198 * s))  # tray line
    p.end()
    return pm


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(icon_pixmap(size))
    return icon
