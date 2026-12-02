"""只剪音樂模式：大波形，拖曳選取範圍，對範圍做剪輯。"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, QRectF, QPointF, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QFont, QPolygonF
from PySide6.QtWidgets import QWidget

from . import theme
from .jobs import AsyncCache


class WaveEditor(QWidget):
    """顯示所有音訊軌合起來的波形（依時間軸），可拖曳選範圍、點一下移動播放頭。"""
    seek = Signal(float)
    range_changed = Signal()

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setMinimumHeight(110)
        self.setMouseTracking(True)
        self.view = None          # (t0, t1) 顯示範圍；None = 整首
        self.drag = None
        self.cache = AsyncCache(1)
        self.cache.updated.connect(lambda k: self.update())
        self.font_small = QFont(self.font())
        self.font_small.setPointSize(10)

    def span(self):
        d = max(5.0, self.app.p.duration())
        return self.view or (0.0, d * 1.02)

    def t2x(self, t):
        a, b = self.span()
        return 10 + (t - a) / max(1e-6, b - a) * (self.width() - 20)

    def x2t(self, x):
        a, b = self.span()
        return max(0.0, a + (x - 10) / max(1, self.width() - 20) * (b - a))

    def zoom(self, k):
        a, b = self.span()
        c = self.app.playhead
        w = max(1.0, (b - a) / k)
        a2 = max(0.0, c - w / 2)
        self.view = (a2, a2 + w)
        self.update()

    def zoom_fit(self):
        self.view = None
        self.update()

    def paintEvent(self, e):
        C = theme.C
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#0E0F12"))
        top, bot = 30, H - 10
        mid = (top + bot) / 2
        amp = (bot - top) / 2 - 4
        # 每個音訊片段畫波形
        from .audio import audible_clips
        a, b = self.span()
        cols = [QColor(95, 211, 163), QColor(120, 180, 255), QColor(255, 190, 110), QColor(220, 140, 255)]
        tracks = [t.id for t in self.app.p.tracks if t.kind == "audio"]
        for c in self.app.p.clips:
            if not c.has_audio():
                continue
            if c.end < a or c.start > b:
                continue
            pk = self.cache.get(("w", c.path), lambda c=c: _peaks(c.path))
            ti = tracks.index(c.track) if c.track in tracks else 0
            col = QColor(cols[ti % len(cols)])
            tr = self.app.p.track(c.track)
            if c.mute or (tr and tr.muted) or c.kind == "video":
                col.setAlpha(90)
            x0, x1 = max(10, int(self.t2x(c.start))), min(W - 10, int(self.t2x(c.end)))
            p.fillRect(QRectF(x0, top, max(1, x1 - x0), bot - top), QColor(255, 255, 255, 10))
            if pk is None or len(pk) < 2:
                continue
            p.setPen(QPen(col, 1))
            vol = min(2.5, c.volume) * (0 if c.mute else 1)
            for x in range(x0, x1):
                t = self.x2t(x)
                lt = t - c.start
                st = c.src_in + ((c.dur - lt) if c.reverse else lt) * c.speed
                i0 = int(st * 100)
                i1 = int((st + (b - a) / max(1, W) * c.speed) * 100) + 1
                if 0 <= i0 < len(pk):
                    v = float(pk[i0:max(i0 + 1, i1)].max()) * vol
                    if c.fade_in > 0 and lt < c.fade_in:
                        v *= lt / c.fade_in
                    if c.fade_out > 0 and c.dur - lt < c.fade_out:
                        v *= (c.dur - lt) / c.fade_out
                    h = min(amp, v * amp)
                    p.drawLine(QPointF(x, mid - h), QPointF(x, mid + h))
        # 中線
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawLine(QPointF(10, mid), QPointF(W - 10, mid))
        # 時間刻度
        p.setFont(self.font_small)
        steps = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300]
        step = next((s for s in steps if s / max(1e-6, b - a) * (W - 20) >= 80), 300)
        t = (a // step) * step
        from .timeline import fmt_tc
        while t <= b:
            x = self.t2x(t)
            if 10 <= x <= W - 10:
                p.setPen(QPen(QColor(255, 255, 255, 60), 1))
                p.drawLine(QPointF(x, top - 6), QPointF(x, top))
                p.setPen(QColor(C["text2"]))
                p.drawText(QPointF(x + 3, top - 10), fmt_tc(t, step < 1))
            t += step
        # 選取範圍
        io = self.app.in_out
        if io:
            xa, xb = self.t2x(io[0]), self.t2x(io[1])
            p.fillRect(QRectF(xa, top, xb - xa, bot - top), QColor(232, 184, 74, 55))
            p.setPen(QPen(QColor(C["gold"]), 2))
            p.drawLine(QPointF(xa, top), QPointF(xa, bot))
            p.drawLine(QPointF(xb, top), QPointF(xb, bot))
            p.setPen(QColor(C["gold"]))
            p.drawText(QPointF(xa + 4, bot - 6), f"選取 {fmt_tc(io[0], True)} – {fmt_tc(io[1], True)}（{io[1] - io[0]:.1f} 秒）")
        # 播放頭
        x = self.t2x(self.app.playhead)
        p.setPen(QPen(QColor("#FF4D4D"), 2))
        p.drawLine(QPointF(x, top - 8), QPointF(x, bot))
        p.end()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        t = self.x2t(e.position().x())
        io = self.app.in_out
        # 拖選取邊緣
        if io:
            if abs(self.t2x(io[0]) - e.position().x()) < 8:
                self.drag = ("edge", 1)
                return
            if abs(self.t2x(io[1]) - e.position().x()) < 8:
                self.drag = ("edge", 0)
                return
        self.drag = ("new", t, e.position().x())

    def mouseMoveEvent(self, e):
        x = e.position().x()
        io = self.app.in_out
        if not self.drag:
            if io and (abs(self.t2x(io[0]) - x) < 8 or abs(self.t2x(io[1]) - x) < 8):
                self.setCursor(Qt.SizeHorCursor)
            else:
                self.setCursor(Qt.IBeamCursor)
            return
        t = self.x2t(x)
        if self.drag[0] == "edge":
            fixed = io[self.drag[1]]
            self.app.in_out = (min(fixed, t), max(fixed, t))
        else:
            if abs(x - self.drag[2]) > 3:
                t0 = self.drag[1]
                self.app.in_out = (min(t0, t), max(t0, t))
        self.range_changed.emit()
        self.update()

    def mouseReleaseEvent(self, e):
        d = self.drag
        self.drag = None
        if d and d[0] == "new" and abs(e.position().x() - d[2]) <= 3:
            self.app.in_out = None
            self.seek.emit(self.x2t(e.position().x()))
            self.range_changed.emit()
        self.update()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(1.25 if e.angleDelta().y() > 0 else 0.8)
        else:
            a, b = self.span()
            d = (b - a) * (-0.1 if e.angleDelta().y() > 0 else 0.1)
            a2 = max(0.0, a + d)
            self.view = (a2, a2 + (b - a))
            self.update()
        e.accept()


def _peaks(path):
    from .audio import peaks
    return peaks(path)
