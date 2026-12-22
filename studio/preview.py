"""預覽畫面：顯示目前時間的畫面，可以直接拖曳片段改位置、大小、旋轉；播放（含混音）。"""
from __future__ import annotations

import json
import math
import os
import tempfile
import time

from PySide6.QtCore import Qt, QRectF, QPointF, Signal, QTimer, QThread, QObject
from PySide6.QtGui import QPainter, QColor, QPen, QImage, QBrush, QTransform, QPolygonF
from PySide6.QtWidgets import QWidget

from . import theme
from .jobs import np_qimage
from .model import Project


class Canvas(QWidget):
    """顯示畫面 + 拖曳框。"""
    edited_live = Signal()

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.img: QImage | None = None
        self.canvas_wh = (1920, 1080)
        self.drag = None
        self.show_grid = False
        self.setMinimumSize(280, 150)
        self.setMouseTracking(True)

    def set_frame(self, img: QImage, canvas_wh):
        self.img = img
        self.canvas_wh = canvas_wh
        self.update()

    def view_rect(self) -> QRectF:
        W, H = self.canvas_wh
        w, h = self.width() - 16, self.height() - 16
        s = min(w / W, h / H)
        vw, vh = W * s, H * s
        return QRectF((self.width() - vw) / 2, (self.height() - vh) / 2, vw, vh)

    def to_view(self, x, y):
        r = self.view_rect()
        W, H = self.canvas_wh
        return QPointF(r.left() + x / W * r.width(), r.top() + y / H * r.height())

    def to_canvas(self, pt: QPointF):
        r = self.view_rect()
        W, H = self.canvas_wh
        return (pt.x() - r.left()) / r.width() * W, (pt.y() - r.top()) / r.height() * H

    def selected_geom(self):
        c = self.app.primary_clip()
        if not c or not c.is_visual():
            return None, None
        if not (c.start <= self.app.playhead < c.end + 1e-6):
            return c, None
        eng = self.app.prev_engine()
        if not eng:
            return c, None
        from .engine import clip_geometry
        try:
            return c, clip_geometry(eng, c, self.app.playhead)
        except Exception:
            return c, None

    def _corners(self, g):
        cx, cy, w, h, rot = g
        a = math.radians(rot)
        ca, sa = math.cos(a), math.sin(a)
        pts = []
        for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)):
            pts.append(self.to_view(cx + dx * ca - dy * sa, cy + dx * sa + dy * ca))
        top_mid = self.to_view(cx + 0 * ca - (-h / 2 - 0) * sa, cy + 0 * sa + (-h / 2) * ca)
        rot_h = self.to_view(cx - (-h / 2 - 40 * self.canvas_wh[1] / max(1, self.view_rect().height())) * sa,
                             cy + (-h / 2 - 40 * self.canvas_wh[1] / max(1, self.view_rect().height())) * ca)
        return pts, top_mid, rot_h

    def paintEvent(self, e):
        C = theme.C
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#0B0C0E"))
        r = self.view_rect()
        if self.img is not None:
            p.drawImage(r, self.img)
        else:
            p.fillRect(r, QColor("#000"))
        p.setPen(QPen(QColor(C["border"]), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(r)
        if self.show_grid:
            p.setPen(QPen(QColor(255, 255, 255, 70), 1, Qt.DashLine))
            for k in (1, 2):
                x = r.left() + r.width() * k / 3
                y = r.top() + r.height() * k / 3
                p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(QPen(QColor(232, 184, 74, 90), 1))
            p.drawRect(r.adjusted(r.width() * 0.05, r.height() * 0.05, -r.width() * 0.05, -r.height() * 0.05))
        if self.app.playing:
            return
        c, g = self.selected_geom()
        if g:
            pts, top_mid, rot_h = self._corners(g)
            p.setPen(QPen(QColor(C["gold"]), 2))
            p.drawPolygon(QPolygonF(pts + [pts[0]]))
            p.drawLine(top_mid, rot_h)
            p.setBrush(QColor("#FFFFFF"))
            for pt in pts:
                p.drawEllipse(pt, 7, 7)
            p.setBrush(QColor(C["gold"]))
            p.drawEllipse(rot_h, 8, 8)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton or self.app.playing:
            return
        c, g = self.selected_geom()
        pos = e.position()
        if not g:
            self._pick(pos)
            return
        pts, top_mid, rot_h = self._corners(g)
        mode = None
        if (rot_h - pos).manhattanLength() < 16:
            mode = "rotate"
        elif any((pt - pos).manhattanLength() < 16 for pt in pts):
            mode = "scale"
        elif QPolygonF(pts).containsPoint(pos, Qt.OddEvenFill):
            mode = "move"
        if not mode:
            self._pick(pos)
            return
        self.app.checkpoint()
        self.drag = {"mode": mode, "pos": pos, "clip": c.id, "g": g,
                     "orig": (c.x, c.y, c.scale, c.rotation, [dict(k) for k in c.keyframes])}

    def _pick(self, pos):
        """點畫面選取最上面的片段。"""
        eng = self.app.prev_engine()
        if not eng:
            return
        from .engine import clip_geometry
        cx, cy = self.to_canvas(pos)
        t = self.app.playhead
        p = self.app.p
        for tr in reversed(p.visual_order()):
            if tr.hidden:
                continue
            for c in p.track_clips(tr.id):
                if c.start <= t < c.end:
                    try:
                        gx, gy, w, h, rot = clip_geometry(eng, c, t)
                    except Exception:
                        continue
                    a = -math.radians(rot)
                    dx, dy = cx - gx, cy - gy
                    lx, ly = dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)
                    if abs(lx) <= w / 2 and abs(ly) <= h / 2:
                        self.app.select([c.id])
                        return
        self.app.select([])

    def mouseMoveEvent(self, e):
        d = self.drag
        if not d:
            return
        c = self.app.p.clip(d["clip"])
        if not c:
            return
        W, H = self.canvas_wh
        r = self.view_rect()
        x0, y0, s0, r0, kf0 = d["orig"]
        cx, cy, w, h, rot = d["g"]
        pos = e.position()
        if d["mode"] == "move":
            dx = (pos.x() - d["pos"].x()) / r.width()
            dy = (pos.y() - d["pos"].y()) / r.height()
            # 貼齊中線
            nx, ny = x0 + dx, y0 + dy
            if abs(nx) < 0.012:
                nx = 0.0
            if abs(ny) < 0.012:
                ny = 0.0
            self._set(c, "x", nx, x0, kf0)
            self._set(c, "y", ny, y0, kf0)
        elif d["mode"] == "scale":
            ccx, ccy = self.to_view(cx, cy).x(), self.to_view(cx, cy).y()
            d0 = math.hypot(d["pos"].x() - ccx, d["pos"].y() - ccy)
            d1 = math.hypot(pos.x() - ccx, pos.y() - ccy)
            k = d1 / max(1.0, d0)
            self._set(c, "scale", max(0.02, round(s0 * k, 3)), s0, kf0, mul=True)
        else:
            ccx, ccy = self.to_view(cx, cy).x(), self.to_view(cx, cy).y()
            ang = math.degrees(math.atan2(pos.y() - ccy, pos.x() - ccx)) + 90
            if e.modifiers() & Qt.ShiftModifier or abs(ang % 45) < 3 or abs(ang % 45) > 42:
                ang = round(ang / 45) * 45
            self._set(c, "rotation", round(ang, 1), r0, kf0)
        self.app.live_update(props=True)

    def _set(self, c, key, val, orig, kf0, mul=False):
        """沒有關鍵影格：直接改；有關鍵影格：改目前時間那一格（沒有就整體一起動）。"""
        if not c.keyframes:
            setattr(c, key, val)
            return
        lt = self.app.playhead - c.start
        near = [k for k in c.keyframes if abs(k["t"] - lt) < 0.08]
        if near:
            i = c.keyframes.index(near[0])
            k0 = kf0[i] if i < len(kf0) else near[0]
            near[0][key] = val if not mul else k0.get(key, 1) * (val / max(1e-6, orig))
        else:
            for k, k0 in zip(c.keyframes, kf0):
                if mul:
                    k[key] = k0.get(key, 1) * (val / max(1e-6, orig))
                else:
                    k[key] = k0.get(key, 0) + (val - orig)

    def mouseReleaseEvent(self, e):
        if self.drag:
            self.drag = None
            self.app.after_edit()


# ---------------------------------------------------------------- 預覽用的混音
class AudioPrep(QThread):
    ready = Signal(str, str)        # 簽名, 檔案

    def __init__(self, project_json, sig, path):
        super().__init__()
        self.pj, self.sig, self.path = project_json, sig, path

    def run(self):
        try:
            from .audio import render_audio
            p = Project.from_json(self.pj)
            render_audio(p, self.path)
            try:
                from .mixer import envelope_of
                self.env = envelope_of(self.path)          # 音量表用
            except Exception:
                self.env = None
            self.ready.emit(self.sig, self.path)
        except Exception as ex:
            import traceback
            traceback.print_exc()
            self.ready.emit(self.sig, "")


AUDIO_KEYS = ("path", "start", "dur", "src_in", "speed", "volume", "mute", "fade_in", "fade_out", "pitch", "voice",
              "denoise", "reverse", "track", "freeze", "kind", "denoise_ai", "eq", "vol_points", "speed_curve")


def audio_signature(p: Project) -> str:
    keys = AUDIO_KEYS
    d = {"c": sorted([[getattr(c, k) for k in keys] for c in p.clips if c.has_audio()], key=str),
         "t": [[t.id, t.muted, t.solo, t.duck, t.volume, t.pan] for t in p.tracks],
         "m": [p.master_volume, p.master_pan, p.limiter],
         "d": round(p.duration(), 2)}
    return json.dumps(d, ensure_ascii=False, sort_keys=True)
