"""Draw the application icon (original artwork) and save it as .ico/.png."""
import os
import sys

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen

OUT = os.path.join(os.path.dirname(__file__), "..", "src", "optlab", "resources")


def draw(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 256.0, size / 256.0)
    g = QLinearGradient(0, 0, 256, 256)
    g.setColorAt(0, QColor("#3a4148"))
    g.setColorAt(1, QColor("#1f2428"))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(g))
    p.drawRoundedRect(QRectF(8, 8, 240, 240), 40, 40)
    p.setBrush(QColor(15, 17, 20, 200))
    for i in range(5):
        for j in range(5):
            p.drawEllipse(QPointF(40 + 44 * i, 40 + 44 * j), 6, 6)
    # beam focused by a lens
    beam = QPainterPath()
    beam.moveTo(20, 100)
    beam.lineTo(128, 100)
    beam.lineTo(236, 128)
    beam.lineTo(128, 156)
    beam.lineTo(20, 156)
    beam.closeSubpath()
    p.setBrush(QColor(231, 76, 60, 150))
    p.drawPath(beam)
    p.setPen(QPen(QColor("#ff5b4a"), 5))
    p.drawLine(QPointF(20, 128), QPointF(236, 128))
    lens = QPainterPath()
    lens.moveTo(128, 56)
    lens.quadTo(156, 128, 128, 200)
    lens.quadTo(100, 128, 128, 56)
    lg = QLinearGradient(100, 0, 156, 0)
    lg.setColorAt(0, QColor(170, 210, 240, 230))
    lg.setColorAt(0.5, QColor(235, 248, 255, 240))
    lg.setColorAt(1, QColor(150, 195, 230, 230))
    p.setPen(QPen(QColor("#d6eaf8"), 3))
    p.setBrush(QBrush(lg))
    p.drawPath(lens)
    p.end()
    return img


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    os.makedirs(OUT, exist_ok=True)
    draw(256).save(os.path.join(OUT, "app.png"))
    ok = draw(256).save(os.path.join(OUT, "app.ico"))
    print("ico written:", ok)
