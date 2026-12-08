import math

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


def gradient(x, y, end_x, end_y, stops):
    colors = QLinearGradient(x, y, end_x, end_y)
    for offset, color in stops:
        colors.setColorAt(offset, QColor(color))
    return colors


class WaveMark(QWidget):
    phase = 0.0

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.width() / 256, self.height() / 256)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(gradient(15, 8, 242, 247, [(0, '#3839fa'), (.48, '#7423e4'), (1, '#e63094')]))
        p.drawRoundedRect(QRectF(4, 4, 248, 248), 66, 66)
        p.translate(128, 128)
        p.rotate(12)
        heights = (45, 93, 141, 90, 47)
        colors = ('#ffce75', '#ffd26a', '#ffecaf', '#ffa7bb', '#ff8ec5')
        for index, (height, color) in enumerate(zip(heights, colors)):
            h = height * (1 + .16 * math.sin(2 * self.phase + index))
            p.setBrush(QColor(color))
            p.drawRoundedRect(QRectF(35 * index - 83, -h / 2, 26, h), 13, 13)
        p.end()


class RibbonBackdrop(QWidget):
    phase = 0.0

    def __init__(self):
        super().__init__()
        self.base = gradient(30, 0, 820, 560, [(0, '#1c18a9'), (.31, '#3a37ed'),
                                                (.65, '#7033e0'), (1, '#fb4289')])
        self.spectrum = gradient(15, 367, 925, 163, [(0, '#ff4795'), (.19, '#ff8058'),
            (.31, '#ffd956'), (.46, '#ffd7ac'), (.57, '#fe71b4'), (.71, '#f852fe'),
            (.85, '#ffb148'), (1, '#fff59d')])
        self.shade = gradient(0, 340, 0, 520, [(0, '#00151241'), (1, '#d0151241')])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addStretch()
        hint = QLabel('اختَر نتيجة واضغط تشغيل.')
        hint.setObjectName('playHint')
        layout.addWidget(hint)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.width() / 920, self.height() / 510)
        bounds = QRectF(0, 0, 920, 510)
        p.fillRect(bounds, self.base)
        # Each point has a centre and an offset to either edge of the folded ribbon.
        points = []
        phase = self.phase
        for i in range(81):
            t = i / 80
            y = 280 + 146 * math.sin(2.25 * math.pi * t - .54 + .42 * math.sin(phase)) - 125 * t
            angle = 2.7 * math.pi * t - .65 + .65 * math.sin(phase + 2*t)
            points.append((-80 + 1080*t, y, 37*math.cos(angle), 57*math.sin(angle) + 15))
        p.setPen(QPen(QBrush(self.spectrum), 2.9))
        for index in range(51):
            layer = index / 25 - 1
            line = QPainterPath()
            x, y, dx, dy = points[0]
            line.moveTo(x + layer*dx, y + layer*dy)
            for x, y, dx, dy in points[1:]:
                line.lineTo(x + layer*dx, y + layer*dy)
            p.setOpacity(.92 if index % 4 else .48)
            p.drawPath(line)
        p.setOpacity(1)
        p.fillRect(bounds, self.shade)
        p.end()
