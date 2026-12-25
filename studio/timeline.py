"""多軌時間軸。"""
from __future__ import annotations

import math
import os

import numpy as np
from PySide6.QtCore import Qt, QRectF, QPointF, QPoint, Signal, QTimer, QMimeData
from PySide6.QtGui import (QPainter, QColor, QPen, QBrush, QFont, QPainterPath, QImage, QLinearGradient,
                           QFontMetrics, QPolygonF, QCursor)
from PySide6.QtWidgets import QAbstractScrollArea, QToolTip

from . import theme
from .jobs import AsyncCache, np_qimage
from .model import Clip, Project
from . import tlpics

HEADER_W = 196
RULER_H = 36
EDGE = 8
SNAP_PX = 10
VISUAL_KINDS = {"video", "photo", "color", "adjust", "element"}


def kind_track(kind: str) -> str:
    if kind == "card":
        return "text"
    return "video" if kind in VISUAL_KINDS else kind


def fmt_tc(t: float, fine=False) -> str:
    t = max(0.0, t)
    m, s = int(t // 60), t - int(t // 60) * 60
    if fine:
        return f"{m:02d}:{s:04.1f}"
    return f"{m:02d}:{int(s):02d}"


class Timeline(QAbstractScrollArea):
    seek = Signal(float)
    selection_changed = Signal()
    context = Signal(object, QPoint, float, str)    # 片段或 None、螢幕位置、時間、軌道 id
    files_dropped = Signal(list, float, str)

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.pps = 40.0           # 每秒幾像素
        self.xoff = 0.0           # 左邊是第幾秒
        self.visible_kinds: set | None = None
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.horizontalScrollBar().valueChanged.connect(self._hscroll)
        self.verticalScrollBar().valueChanged.connect(lambda v: self.viewport().update())
        self.drag = None
        self.hover = None
        self.snap_x = None
        self.rubber = None
        self.drop_hint = None
        self.trans_drop = None        # 拖轉場時滑鼠附近的接縫（(片段 id, 放的位置, 種類)；() = 不在接縫上）
        self.thumbs = AsyncCache(2)
        self.thumbs.updated.connect(lambda k: self.viewport().update())
        self.pics = tlpics.TimelinePics(self)      # v5.6 文字、效果、濾鏡、範本、轉場的樣子
        self.waves = AsyncCache(1)
        self.waves.updated.connect(lambda k: self.viewport().update())
        self.font_small = QFont(self.font())
        self.font_small.setPointSize(10)
        self.font_clip = QFont(self.font())
        self.font_clip.setPointSize(11)
        self.font_head = QFont(self.font())
        self.font_head.setPointSize(12)
        self.font_head.setBold(True)
        self.set_font_scale(1.0)

    def set_font_scale(self, k):
        self.font_small.setPointSize(max(8, round(10 * k)))
        self.font_clip.setPointSize(max(9, round(11 * k)))
        self.font_head.setPointSize(max(9, round(12 * k)))
        self.viewport().update()

    # ------------------------------------------------------------ 座標
    @property
    def p(self) -> Project:
        return self.app.p

    def tracks(self):
        if self.visible_kinds:
            return [t for t in self.p.tracks if t.kind in self.visible_kinds]
        return list(self.p.tracks)

    def track_h(self, t) -> int:
        base = {"video": 58, "audio": 52, "text": 40}.get(t.kind, 52)
        return int(base * self.app.track_scale)

    def t2x(self, t: float) -> float:
        return HEADER_W + (t - self.xoff) * self.pps

    def x2t(self, x: float) -> float:
        return max(0.0, self.xoff + (x - HEADER_W) / self.pps)

    def rows(self):
        """[(track, y0, h)]（已扣掉垂直捲動）"""
        y = RULER_H - self.verticalScrollBar().value()
        out = []
        for t in self.tracks():
            h = self.track_h(t)
            out.append((t, y, h))
            y += h
        return out

    def row_at(self, y):
        for t, y0, h in self.rows():
            if y0 <= y < y0 + h:
                return t, y0, h
        return None

    def add_row_rect(self):
        """最下面「＋ 加軌道」那一列。"""
        rows = self.rows()
        y = rows[-1][1] + rows[-1][2] if rows else RULER_H
        return QRectF(6, y + 6, HEADER_W - 14, 34)

    def gap_at(self, track, t):
        """片段之間的空白：(開始, 結束)；最後一個片段後面不算。"""
        prev_end = 0.0
        for c in self.p.track_clips(track.id):
            if c.start > prev_end + 0.01 and prev_end - 1e-6 <= t < c.start:
                return (round(prev_end, 3), round(c.start, 3))
            prev_end = max(prev_end, c.end)
        return None

    def clip_rect(self, c: Clip, y0, h) -> QRectF:
        x0, x1 = self.t2x(c.start), self.t2x(c.end)
        return QRectF(x0, y0 + 3, max(3.0, x1 - x0), h - 6)

    def clip_at(self, pos):
        r = self.row_at(pos.y())
        if not r or pos.x() < HEADER_W:
            return None, None
        t, y0, h = r
        for c in reversed(self.p.track_clips(t.id)):
            rc = self.clip_rect(c, y0, h)
            if rc.adjusted(-2, 0, 2, 0).contains(QPointF(pos)):
                if pos.x() - rc.left() <= EDGE and rc.width() > EDGE * 3:
                    return c, "left"
                if rc.right() - pos.x() <= EDGE and rc.width() > EDGE * 3:
                    return c, "right"
                return c, "move"
        return None, None

    # ------------------------------------------------------------ 轉場框（v5.6：畫出正在換的樣子，左右都能拉）
    def trans_rect(self, c: Clip, y0, h, dur=None, at=None) -> QRectF:
        """轉場在時間軸上的範圍。時間軸縮很小時也至少留一點寬度，才看得到、抓得到。"""
        prev = self.p.prev_adjacent(c)
        d = c.trans_dur if dur is None else dur
        k = max(0.0, min(1.0, c.trans_at if at is None else at)) if prev is not None else 0.0
        near = min(c.dur, prev.dur if prev is not None else c.dur) * self.pps
        w = max(d * self.pps, min(30.0, max(10.0, near * 0.7)))
        return QRectF(self.t2x(c.start) - w * k, y0 + 3, w, h - 6)

    def trans_at(self, pos):
        """滑鼠在轉場上：(片段, "body")；在左右兩邊的把手上：(片段, "left" / "right")。"""
        r = self.row_at(pos.y())
        if not r or pos.x() < HEADER_W or r[0].kind != "video":
            return None, None
        t, y0, h = r
        if pos.y() < y0 + 3 + min(14, h * 0.25):       # 最上面留給片段：轉場底下的接縫還是可以拉長短
            seam = any(c.trans not in ("", "無") and abs(pos.x() - self.t2x(c.start)) <= EDGE
                       for c in self.p.track_clips(t.id))
            if seam:
                return None, None
        best = None
        for c in self.p.track_clips(t.id):
            if not c.trans or c.trans == "無":
                continue
            q = self.trans_rect(c, y0, h)
            if not (q.left() - 5 <= pos.x() <= q.right() + 5 and q.top() <= pos.y() <= q.bottom()):
                continue
            k = min(7.0, q.width() * 0.28)             # 框裡面留給「點一下選取」的部分
            dl, dr = pos.x() - q.left(), q.right() - pos.x()
            can_left = self.p.prev_adjacent(c) is not None
            where = "left" if dl <= k and can_left else "right" if dr <= k else "body"
            d = abs(pos.x() - q.center().x())
            if best is None or d < best[0]:
                best = (d, c, where)
        return (best[1], best[2]) if best else (None, None)

    def seam_at(self, pos, rad: float = 18.0):
        """滑鼠附近的接縫（後面那一段）。"""
        r = self.row_at(pos.y())
        if not r or pos.x() < HEADER_W or r[0].kind != "video":
            return None
        t, y0, h = r
        best, bd = None, rad
        for c in self.p.track_clips(t.id):
            if c.start <= 0.01 or not self.p.prev_adjacent(c) or c.kind in ("text", "card", "adjust"):
                continue
            d = abs(pos.x() - self.t2x(c.start))
            if d <= bd:
                best, bd = c, d
        return best

    def seam_drop(self, pos):
        """拖轉場時：（接縫後面那一段, 放的位置）。接縫左邊＝上一段結尾 1、上面＝正中間 0.5、右邊＝下一段開頭 0。"""
        c = self.seam_at(pos, 90.0)
        if c is None:
            return None, 0.5
        dx = pos.x() - self.t2x(c.start)
        prev = self.p.prev_adjacent(c)
        side = prev.dur if dx < 0 else c.dur
        if abs(dx) > max(18.0, side * self.pps * 0.5):
            return None, 0.5
        return c, 0.5 if abs(dx) <= 12 else (1.0 if dx < 0 else 0.0)

    def update_scroll(self):
        if hasattr(self.app, "sync_zoom_slider"):
            self.app.sync_zoom_slider()
        total = max(self.p.duration() + 30, 60)
        vw = max(1, self.viewport().width() - HEADER_W)
        hs = self.horizontalScrollBar()
        hs.blockSignals(True)
        hs.setRange(0, max(0, int(total * self.pps - vw)))
        hs.setPageStep(vw)
        hs.setSingleStep(40)
        hs.setValue(int(self.xoff * self.pps))
        hs.blockSignals(False)
        th = sum(self.track_h(t) for t in self.tracks()) + RULER_H + 60
        vs = self.verticalScrollBar()
        vs.setRange(0, max(0, th - self.viewport().height()))
        vs.setPageStep(self.viewport().height())
        self.viewport().update()

    def _hscroll(self, v):
        self.xoff = v / self.pps
        self.viewport().update()

    def set_zoom(self, pps, anchor_x=None):
        pps = max(2.0, min(800.0, pps))
        if anchor_x is None:
            anchor_x = self.t2x(self.app.playhead) if HEADER_W <= self.t2x(self.app.playhead) <= self.viewport().width() \
                else HEADER_W + (self.viewport().width() - HEADER_W) / 2
        t_anchor = self.x2t(anchor_x)
        self.pps = pps
        self.xoff = max(0.0, t_anchor - (anchor_x - HEADER_W) / pps)
        self.update_scroll()

    def zoom_fit(self):
        d = max(5.0, self.p.duration())
        vw = max(100, self.viewport().width() - HEADER_W - 30)
        self.pps = max(2.0, min(800.0, vw / d))
        self.xoff = 0.0
        self.update_scroll()

    def ensure_visible(self, t):
        x = self.t2x(t)
        w = self.viewport().width()
        if x < HEADER_W or x > w - 40:
            self.xoff = max(0.0, t - (w - HEADER_W) * 0.3 / self.pps)
            self.update_scroll()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.update_scroll()

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        if e.modifiers() & Qt.ControlModifier:
            self.set_zoom(self.pps * (1.18 if d > 0 else 1 / 1.18), e.position().x())
        elif e.modifiers() & Qt.ShiftModifier:
            vs = self.verticalScrollBar()
            vs.setValue(vs.value() - d // 2)
        else:
            hs = self.horizontalScrollBar()
            hs.setValue(hs.value() - d)
        e.accept()

    # ------------------------------------------------------------ 畫
    def paintEvent(self, e):
        C = theme.C
        self.pics.sync()
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        W, H = self.viewport().width(), self.viewport().height()
        p.fillRect(0, 0, W, H, QColor(C["track"]))
        rows = self.rows()
        sel = self.app.sel

        # 軌道底色
        for i, (t, y0, h) in enumerate(rows):
            p.fillRect(HEADER_W, y0, W - HEADER_W, h, QColor(C["track_alt"] if i % 2 else C["track"]))
            p.setPen(QPen(QColor(C["border"]), 1))
            p.drawLine(HEADER_W, y0 + h - 1, W, y0 + h - 1)

        # 標記線
        for m in self.p.markers:
            x = self.t2x(m.t)
            if HEADER_W <= x <= W:
                p.setPen(QPen(QColor(m.color), 1, Qt.DashLine))
                p.drawLine(QPointF(x, RULER_H), QPointF(x, H))

        # 片段
        p.setClipRect(HEADER_W, RULER_H, W - HEADER_W, H - RULER_H)
        for t, y0, h in rows:
            if y0 + h < RULER_H or y0 > H:
                continue
            for c in self.p.track_clips(t.id):
                r = self.clip_rect(c, y0, h)
                if r.right() < HEADER_W or r.left() > W:
                    continue
                self._paint_clip(p, c, r, c.id in sel, t)
        self._paint_trans(p, rows, H)
        # 選取的空白
        g = getattr(self.app, "sel_gap", None)
        if g:
            for t, y0, h in rows:
                if t.id == g[0]:
                    gr = QRectF(self.t2x(g[1]), y0 + 3, max(3.0, (g[2] - g[1]) * self.pps), h - 6)
                    p.setBrush(QColor(232, 184, 74, 55))
                    p.setPen(QPen(QColor(C["gold"]), 2, Qt.DashLine))
                    p.drawRoundedRect(gr, 6, 6)
                    p.setPen(QColor(C["gold"]))
                    p.setFont(self.font_clip)
                    p.drawText(gr.adjusted(4, 0, -4, 0), Qt.AlignCenter,
                               QFontMetrics(self.font_clip).elidedText(f"空白 {g[2] - g[1]:.1f} 秒・按 Delete 接起來",
                                                                        Qt.ElideRight, int(max(0, gr.width() - 8))))
        # 拖放提示
        if self.drop_hint:
            x, y0, h = self.drop_hint
            p.setPen(QPen(QColor(C["gold"]), 3))
            p.drawLine(QPointF(x, y0), QPointF(x, y0 + h))
        if self.rubber:
            p.setPen(QPen(QColor(C["gold"]), 1, Qt.DashLine))
            p.setBrush(QColor(232, 184, 74, 40))
            p.drawRect(self.rubber)
        p.setClipping(False)

        # 軌道標頭
        p.fillRect(0, RULER_H, HEADER_W, H, QColor(C["panel"]))
        for t, y0, h in rows:
            if y0 + h < RULER_H:
                continue
            self._paint_header(p, t, y0, h)
        ar = self.add_row_rect()
        if ar.top() < H:
            p.setPen(QPen(QColor(C["gold"]), 1.5, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(ar, 6, 6)
            p.setPen(QColor(C["gold"]))
            p.setFont(self.font_head)
            p.drawText(ar, Qt.AlignCenter, "＋ 加軌道")
        p.setPen(QPen(QColor(C["border"]), 1))
        p.drawLine(HEADER_W - 1, 0, HEADER_W - 1, H)

        # 尺規
        self._paint_ruler(p, W)

        # 吸附線
        if self.snap_x is not None:
            p.setPen(QPen(QColor(C["gold"]), 1))
            p.drawLine(QPointF(self.snap_x, RULER_H), QPointF(self.snap_x, H))
        # 播放頭
        x = self.t2x(self.app.playhead)
        if x >= HEADER_W - 1:
            p.setPen(QPen(QColor("#FF4D4D"), 2))
            p.drawLine(QPointF(x, 8), QPointF(x, H))
            p.setBrush(QColor("#FF4D4D"))
            p.setPen(Qt.NoPen)
            p.drawPolygon(QPolygonF([QPointF(x - 8, 2), QPointF(x + 8, 2), QPointF(x + 8, 14), QPointF(x, 22),
                                     QPointF(x - 8, 14)]))
        # 入點 / 出點
        io = self.app.in_out
        if io:
            a, b = self.t2x(io[0]), self.t2x(io[1])
            p.fillRect(QRectF(max(HEADER_W, a), RULER_H - 6, max(0, b - max(HEADER_W, a)), 6), QColor(C["gold"]))
        p.end()

    def _paint_trans(self, p, rows, H):
        """轉場框：裡面是前後兩段正在換的樣子；拖轉場時先亮出要放的位置。"""
        st = getattr(self.app, "sel_trans", "")
        drop = getattr(self, "trans_drop", None)
        W = self.viewport().width()
        for t, y0, h in rows:
            if t.kind != "video" or y0 + h < RULER_H or y0 > H:
                continue
            for c in self.p.track_clips(t.id):
                has = bool(c.trans and c.trans != "無")
                prev = self.p.prev_adjacent(c)
                if drop is not None and c.start > 0.01 and prev is not None:
                    x = self.t2x(c.start)
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(32, 201, 180, 90))
                    p.drawRoundedRect(QRectF(x - 2.5, y0 + 2, 5, h - 4), 3, 3)
                if drop and drop[0] == c.id:           # 拖著轉場停在這個接縫：先畫出放開後的樣子
                    _, at, name = drop
                    from .app_trans import max_trans
                    d = min(c.trans_dur or 1.0, max_trans(self.p, c, at))
                    q = self.trans_rect(c, y0, h, max(d, 34.0 / self.pps), at)
                    self._paint_trans_box(p, c, prev, name, q, d, True, t)
                    from .app_trans import pos_name
                    self._pill(p, pos_name(at), q.center().x(), q.top() + 12, QColor(theme.C["gold"]), QColor("#15171C"), W)
                    continue
                if not has:
                    continue
                q = self.trans_rect(c, y0, h)
                if q.right() < HEADER_W or q.left() > W:
                    continue
                self._paint_trans_box(p, c, prev, c.trans, q, c.trans_dur, st == c.id, t)

    def _pill(self, p, s, cx, cy, bg, fg, W):
        """小標籤（置中在 cx，不超出畫面）。"""
        p.setFont(self.font_clip)
        fm = QFontMetrics(self.font_clip)
        w, h = fm.horizontalAdvance(s) + 12, fm.height() + 2
        x = min(max(cx - w / 2, HEADER_W + 2), W - w - 2)
        r = QRectF(x, cy - h / 2, w, h)
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, 4, 4)
        p.setPen(fg)
        p.drawText(r, Qt.AlignCenter, s)

    def _paint_trans_box(self, p, c, prev, name, q, dur, hot, track):
        from . import tlpics as TP
        hover = self.hover == "trans:" + c.id
        path = QPainterPath()
        path.addRoundedRect(q, 5, 5)
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        p.fillPath(path, QColor(18, 92, 84))
        n = max(1, min(5, int(q.width() / max(20.0, q.height() * 1.1))))
        cw, got = q.width() / n, False
        for i in range(n):
            im = self.pics.trans(prev, c, name, i, n, q.height() * self.devicePixelRatioF())
            if im is None:
                continue
            got = True
            s_ = min(float(im.width()), im.height() * cw / max(1.0, q.height()))
            p.drawImage(QRectF(q.left() + i * cw, q.top(), cw + 0.5, q.height()), im,
                        QRectF((im.width() - s_) / 2, 0, s_, im.height()))
        p.restore()
        if not got and TP:                                # 還在算：先畫蝴蝶結圖示
            k = min(8.0, q.width() * 0.26)
            cx, cy = q.center().x(), q.center().y()
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#FFFFFF"))
            p.drawPolygon(QPolygonF([QPointF(cx - k * 1.2, cy - k), QPointF(cx, cy), QPointF(cx - k * 1.2, cy + k)]))
            p.drawPolygon(QPolygonF([QPointF(cx + k * 1.2, cy - k), QPointF(cx, cy), QPointF(cx + k * 1.2, cy + k)]))
        col = QColor(theme.C["gold"]) if hot else QColor(32, 201, 180)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(col, 3 if hot else 2.6 if hover else 2))
        p.drawRoundedRect(q, 5, 5)
        # 左右把手
        p.setPen(QPen(QColor(0, 0, 0, 120), 0.8))
        p.setBrush(col)
        hh = min(26.0, q.height() * 0.45)
        hw = 7.0 if q.width() >= 26 else 5.0
        p.drawRoundedRect(QRectF(q.right() - hw / 2, q.center().y() - hh / 2, hw, hh), 2.5, 2.5)
        if prev is not None:
            p.drawRoundedRect(QRectF(q.left() - hw / 2, q.center().y() - hh / 2, hw, hh), 2.5, 2.5)
        fm = QFontMetrics(self.font_clip)
        s_ = f"{dur:.4g} 秒"
        dragging = bool(self.drag and self.drag.get("mode") == "trans_dur" and self.drag.get("clip") == c.id)
        if dragging or q.width() > fm.horizontalAdvance(s_) + 20:
            self._pill(p, s_, q.center().x(), q.bottom() - fm.height() / 2 - 4, QColor(0, 0, 0, 185), QColor("#FFFFFF"),
                       self.viewport().width())

    def _paint_ruler(self, p, W):
        C = theme.C
        p.fillRect(0, 0, W, RULER_H, QColor(C["ruler"]))
        p.setPen(QPen(QColor(C["border"]), 1))
        p.drawLine(0, RULER_H - 1, W, RULER_H - 1)
        steps = [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1200]
        step = next((s for s in steps if s * self.pps >= 90), 1200)
        sub = step / 5
        t0 = math.floor(self.xoff / step) * step
        p.setFont(self.font_small)
        t = t0
        tend = self.x2t(W) + step
        while t <= tend:
            x = self.t2x(t)
            if x >= HEADER_W:
                p.setPen(QPen(QColor(C["text3"]), 1))
                p.drawLine(QPointF(x, RULER_H - 14), QPointF(x, RULER_H - 1))
                p.setPen(QColor(C["text2"]))
                p.drawText(QPointF(x + 4, RULER_H - 16), fmt_tc(t, step < 1))
            for k in range(1, 5):
                xs = self.t2x(t + sub * k)
                if xs >= HEADER_W:
                    p.setPen(QPen(QColor(C["border"]), 1))
                    p.drawLine(QPointF(xs, RULER_H - 6), QPointF(xs, RULER_H - 1))
            t += step
        # 節拍點：金色小點（強拍比較大），拖片段時會吸到拍子上
        bm = self.beat_marks()
        if len(bm) > 1 and (bm[1][0] - bm[0][0]) * self.pps >= 5:
            p.setPen(Qt.NoPen)
            gold = QColor(C["gold"])
            x_end = self.viewport().width()
            for t, strong in bm:
                x = self.t2x(t)
                if x < HEADER_W or x > x_end:
                    continue
                r_ = 3.2 if strong else 1.8
                gold.setAlpha(255 if strong else 170)
                p.setBrush(gold)
                p.drawEllipse(QPointF(x, RULER_H - 4.5), r_, r_)
        for m in self.p.markers:
            x = self.t2x(m.t)
            if x >= HEADER_W:
                p.setBrush(QColor(m.color))
                p.setPen(Qt.NoPen)
                p.drawPolygon(QPolygonF([QPointF(x - 6, RULER_H - 14), QPointF(x + 6, RULER_H - 14),
                                         QPointF(x, RULER_H - 4)]))
        p.fillRect(0, 0, HEADER_W, RULER_H, QColor(C["panel"]))
        p.setPen(QColor(C["text2"]))
        p.setFont(self.font_head)
        p.drawText(QRectF(12, 0, HEADER_W - 12, RULER_H), Qt.AlignVCenter | Qt.AlignLeft,
                   fmt_tc(self.app.playhead, True))

    def _header_icons(self, y0, h):
        """回傳四個按鈕的區域：顯示、聲音、鎖定、刪除軌道"""
        cy = y0 + h / 2
        s = 24
        x = HEADER_W - 4 * (s + 4) - 4
        return [QRectF(x + i * (s + 4), cy - s / 2, s, s) for i in range(4)]

    def _paint_header(self, p, t, y0, h):
        C = theme.C
        p.fillRect(QRectF(0, y0, HEADER_W - 1, h), QColor(C["panel"]))
        p.setPen(QPen(QColor(C["border"]), 1))
        p.drawLine(0, y0 + h - 1, HEADER_W, y0 + h - 1)
        col = {"video": theme.CLIP_COLORS["video"], "audio": theme.CLIP_COLORS["audio"],
               "text": theme.CLIP_COLORS["text"]}[t.kind]
        p.fillRect(QRectF(0, y0 + 2, 5, h - 4), QColor(col))
        p.setPen(QColor(C["text"]))
        p.setFont(self.font_head)
        icons = self._header_icons(y0, h)
        p.drawText(QRectF(14, y0, icons[0].left() - 18, h), Qt.AlignVCenter | Qt.AlignLeft,
                   QFontMetrics(self.font_head).elidedText(t.name, Qt.ElideRight, int(icons[0].left() - 18)))
        states = [not t.hidden if t.kind != "audio" else None, not t.muted if t.kind != "text" else None, not t.locked,
                  True]
        if self.app.sel_track == t.id:
            p.fillRect(QRectF(5, y0 + 1, HEADER_W - 7, h - 2), QColor(232, 184, 74, 45))
        for i, (r, on) in enumerate(zip(icons, states)):
            if on is None:
                continue
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(C["panel3"]) if on else QColor("#5A2A2A"))
            p.drawRoundedRect(r, 6, 6)
            pen = QPen(QColor(C["text"] if on else "#FF8A8A"), 2)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            cx, cy = r.center().x(), r.center().y()
            if i == 0:          # 眼睛
                path = QPainterPath()
                path.moveTo(cx - 8, cy)
                path.quadTo(cx, cy - 8, cx + 8, cy)
                path.quadTo(cx, cy + 8, cx - 8, cy)
                p.drawPath(path)
                p.drawEllipse(QPointF(cx, cy), 2.5, 2.5)
            elif i == 3:        # 垃圾桶
                p.setPen(QPen(QColor("#FF9B9B"), 2))
                p.drawLine(QPointF(cx - 7, cy - 5), QPointF(cx + 7, cy - 5))
                p.drawLine(QPointF(cx - 2, cy - 8), QPointF(cx + 2, cy - 8))
                p.drawRect(QRectF(cx - 5, cy - 4, 10, 11))
                continue
            elif i == 1:        # 喇叭
                p.drawPolygon(QPolygonF([QPointF(cx - 7, cy - 3), QPointF(cx - 3, cy - 3), QPointF(cx + 2, cy - 7),
                                         QPointF(cx + 2, cy + 7), QPointF(cx - 3, cy + 3), QPointF(cx - 7, cy + 3)]))
                if on:
                    p.drawArc(QRectF(cx, cy - 5, 8, 10), -60 * 16, 120 * 16)
            else:               # 鎖
                p.drawRect(QRectF(cx - 6, cy - 1, 12, 9))
                p.drawArc(QRectF(cx - 4, cy - 8, 8, 10), 0, 180 * 16 if not on else 180 * 16)
            if not on:
                p.setPen(QPen(QColor("#FF8A8A"), 2))
                p.drawLine(QPointF(r.left() + 5, r.bottom() - 5), QPointF(r.right() - 5, r.top() + 5))

    def _paint_look(self, p, c: Clip, r: QRectF):
        """v5.6：畫出這一段真正的樣子。回傳 "solo"（一張圖＋名字，已經畫好）、"tiles"（一格一格）或 None（照舊）。"""
        P = self.pics
        dpr = self.devicePixelRatioF()
        W = self.viewport().width()
        if tlpics.is_solo(c):
            im = P.solo(c, r.height() * dpr)
            if im is None or im.isNull():
                return None
            hh = r.height() - 6
            ww = hh * im.width() / im.height()
            room = r.width() - 10
            if ww > room:
                ww, hh = room, room * im.height() / im.width()
            if hh < 11 or ww < 8:                     # 縮到看不清楚：用原本的文字
                return None
            p.fillRect(r, QColor(*tlpics.NAVY))
            x = max(r.left() + 5, min(HEADER_W + 5.0, r.right() - ww - 5))
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(QRectF(x, r.center().y() - hh / 2, ww, hh), im)
            nm = tlpics.tag_of(c)[0][1]
            p.setFont(self.font_clip)
            fm = QFontMetrics(self.font_clip)
            left = r.right() - (x + ww + 8) - 6
            if nm and left > fm.horizontalAdvance("字") * 2.2:
                p.setPen(QColor(200, 205, 214))
                p.drawText(QRectF(x + ww + 8, r.top(), left, r.height()), Qt.AlignVCenter | Qt.AlignLeft,
                           fm.elidedText(nm, Qt.ElideRight, int(left)))
            return "solo"
        kind = "element" if c.kind == "element" else "adjust" if c.kind == "adjust" else \
            "frame" if c.kind in ("photo", "video") and (tlpics.is_scene(c) or tlpics.has_look(c)) else ""
        if not kind or r.height() <= 20:
            return None
        cw, ch = self.p.size(144)
        ih = r.height()
        tw = max(18.0, ih * cw / max(1, ch))
        x = r.left() + int(max(0, (max(r.left(), HEADER_W) - r.left()) // tw)) * tw
        got = False
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        while x < r.right() and x < W:
            lt = min(c.dur * 0.98, max(0.0, (x + min(tw, r.right() - x) / 2 - r.left()) / self.pps))
            if kind == "element":
                im = P.element(c, (int((x - r.left()) / tw) % 4) / 4 + 0.01, ih * dpr)
            elif kind == "adjust":
                im = P.adjust(c, c.start + lt, ih * dpr)
            else:
                im = P.frame(c, lt, ih * dpr, tw / self.pps)
            if im is not None:
                if not got and kind != "frame":
                    p.fillRect(r, QColor(*tlpics.NAVY))
                got = True
                p.drawImage(QRectF(x, r.top(), tw + 0.6, ih), im)
            x += tw
        return "tiles" if got else None

    def _paint_label(self, p, c: Clip, r: QRectF, label: str, badges: list):
        """左上角的小標籤：種類（青綠）＋名字，後面是檔名和其他標記。"""
        fm = QFontMetrics(self.font_clip)
        tags = tlpics.tag_of(c) if c.kind not in ("text", "card", "audio") else []
        x = max(r.left(), float(HEADER_W)) + 4
        if c.kind in ("photo", "video") and c.trans not in ("", "無"):       # 不要被轉場框蓋住
            q = self.trans_rect(c, 0, 40)
            if q.right() + 8 > x and r.right() - q.right() > 30:
                x = q.right() + 8
        right = r.right() - 4
        hh = min(fm.height() + 2.0, r.height())
        if tags and c.kind in ("element", "adjust"):
            label = "" if c.kind == "element" else label
        used = {n for _, n in tags}
        rest = [b for b in badges if b not in used and not (tags and b in ("LUT", "調色"))]
        parts = [(QColor(56, 214, 194), t + " ", QColor("#FFFFFF"), n + "　") for t, n in tags]
        tail = label + ("  [" + "・".join(rest) + "]" if rest else "")
        if tail:
            parts.append((None, "", QColor("#FFFFFF") if not tags else QColor(205, 210, 218), tail))
        if not parts or right - x < 14:
            return
        total = sum(fm.horizontalAdvance(a) + fm.horizontalAdvance(b) for _, a, _, b in parts)
        w = min(total + 8, right - x)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        p.drawRoundedRect(QRectF(x - 2, r.top() + 2, w + 2, hh), 4, 4)
        cx = x + 3
        for c1, a, c2, b in parts:
            for col, s_ in ((c1, a), (c2, b)):
                room = right - cx - 3
                if not s_ or room < 8:
                    continue
                p.setPen(col)
                p.drawText(QRectF(cx, r.top() + 2, room, hh), Qt.AlignVCenter | Qt.AlignLeft,
                           fm.elidedText(s_, Qt.ElideRight, int(room)))
                cx += fm.horizontalAdvance(s_)

    def _paint_clip(self, p, c: Clip, r: QRectF, selected: bool, track):
        C = theme.C
        col = QColor(theme.CLIP_COLORS.get(c.kind, "#555"))
        if track.hidden or (track.muted and c.kind == "audio"):
            col = col.darker(170)
        path = QPainterPath()
        path.addRoundedRect(r, 6, 6)
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        p.fillPath(path, col)
        ih = int(r.height())
        solo = self._paint_look(p, c, r) if ih > 14 else None
        # 縮圖
        if solo is None and c.kind in ("video", "photo") and ih > 20:
            tw = max(20, int(ih * 16 / 9))
            x = r.left()
            vis_l = max(r.left(), HEADER_W)
            k0 = int(max(0, (vis_l - r.left()) // tw))
            x = r.left() + k0 * tw
            while x < r.right() and x < self.viewport().width():
                if c.kind == "photo" and c.scene not in ("", "無") and c.scene_media:
                    # 爆款場景：一格一張，看得出用了哪些素材
                    k_ = int(round((x - r.left()) / tw)) % len(c.scene_media)
                    sp_ = c.scene_media[k_]
                    from mvmaker.core import VIDEO_EXT as _VX
                    if os.path.splitext(sp_)[1].lower() in _VX:
                        key = ("v", sp_, 1.0, ih)
                        img = self.thumbs.get(key, lambda sp_=sp_, ih=ih: _video_thumb(sp_, 1.0, ih))
                    else:
                        key = ("p", sp_, ih)
                        img = self.thumbs.get(key, lambda sp_=sp_, ih=ih: _photo_thumb(sp_, ih))
                elif c.kind == "photo":
                    key = ("p", c.path, ih)
                    img = self.thumbs.get(key, lambda c=c, ih=ih: _photo_thumb(c.path, ih))
                else:
                    tt = c.src_in + ((x - r.left()) / self.pps) * c.speed
                    step = max(0.5, tw / self.pps * c.speed)
                    tq = round(tt / step) * step
                    key = ("v", c.path, round(tq, 1), ih)
                    img = self.thumbs.get(key, lambda c=c, tq=tq, ih=ih: _video_thumb(c.path, tq, ih))
                if img is not None:
                    p.setOpacity(0.85)
                    p.drawImage(QRectF(x, r.top(), tw, ih), img)
                    p.setOpacity(1.0)
                x += tw
        # 波形
        if c.kind in ("audio", "video") and ih > 16:
            key = ("w", c.path)
            pk = self.waves.get(key, lambda c=c: _peaks(c.path))
            if pk is not None and len(pk) > 1:
                base = r.bottom() - 2
                wh = (r.height() - 18) if c.kind == "audio" else r.height() * 0.32
                p.setPen(QPen(QColor(150, 240, 200, 210) if c.kind == "audio" else QColor(255, 255, 255, 130), 1))
                x0 = int(max(r.left(), HEADER_W))
                x1 = int(min(r.right(), self.viewport().width()))
                vol = min(2.0, c.volume) * (0 if c.mute else 1)
                for x in range(x0, x1, 2):
                    lt = (x - r.left()) / self.pps
                    if c.reverse:
                        st = c.src_in + (c.dur - lt) * c.speed
                    else:
                        st = c.src_in + lt * c.speed
                    i = int(st * 100)
                    if 0 <= i < len(pk):
                        v = float(pk[max(0, i - 1):i + 2].max()) * vol
                        hh = min(wh, v * wh)
                        if c.kind == "audio":
                            mid = r.top() + 16 + (r.height() - 16) / 2
                            p.drawLine(QPointF(x, mid - hh / 2), QPointF(x, mid + hh / 2))
                        else:
                            p.drawLine(QPointF(x, base), QPointF(x, base - hh))
        # 淡入淡出
        if c.has_audio() and (c.fade_in > 0 or c.fade_out > 0):
            p.setPen(QPen(QColor(255, 255, 255, 200), 1.5))
            if c.fade_in > 0:
                p.drawLine(QPointF(r.left(), r.bottom()), QPointF(r.left() + c.fade_in * self.pps, r.top() + 14))
            if c.fade_out > 0:
                p.drawLine(QPointF(r.right() - c.fade_out * self.pps, r.top() + 14), QPointF(r.right(), r.bottom()))
        # 音量線
        if c.has_audio() and (c.vol_points or getattr(self.app, "vol_mode", False)) and ih > 16:
            pts = sorted(c.vol_points) if c.vol_points else [[0.0, 1.0], [c.dur, 1.0]]
            top, bot = r.top() + 18, r.bottom() - 3

            def vy(g):
                return bot - min(2.0, g) / 2.0 * (bot - top)
            path = QPainterPath()
            path.moveTo(QPointF(r.left(), vy(pts[0][1])))
            for t_, g in pts:
                path.lineTo(QPointF(r.left() + t_ * self.pps, vy(g)))
            path.lineTo(QPointF(r.right(), vy(pts[-1][1])))
            p.setPen(QPen(QColor(255, 214, 90), 2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            if c.vol_points:
                p.setBrush(QColor(255, 214, 90))
                for t_, g in pts:
                    p.drawEllipse(QPointF(r.left() + t_ * self.pps, vy(g)), 4.5, 4.5)
        # 文字標籤
        if c.kind == "text":
            label = c.text.replace("\n", " ")
        elif c.kind == "card":
            label = "字卡：" + (c.card or "") + "　" + c.text.split("\n")[0]
        elif c.kind == "element":
            label = "元素：" + (c.elem or "")
        elif c.kind == "adjust":
            label = (c.name or "調整圖層") if not tlpics.tag_of(c) else ""
        else:
            label = c.name or os.path.basename(c.path)
        badges = []
        if c.speed != 1:
            badges.append(f"{c.speed:g}x")
        if c.reverse:
            badges.append("倒轉")
        if c.freeze:
            badges.append("定格")
        if c.filter != "無":
            badges.append(c.filter)
        if c.effect != "無":
            badges.append(c.effect)
        if c.motion != "無":
            badges.append(c.motion)
        if c.keyframes:
            badges.append("◆")
        if c.speed_curve:
            badges.append("曲線:" + c.curve_name)
        if c.lut:
            badges.append("LUT")
        if c.curves or c.hsl or c.wheels or c.match:
            badges.append("調色")
        if c.enhanced:
            badges.append("增強")
        if c.smooth_slow:
            badges.append("補影格")
        if c.group:
            badges.append("群組")
        if c.denoise_ai:
            badges.append("AI降噪")
        p.setFont(self.font_clip)
        if solo is None or solo == "tiles":
            self._paint_label(p, c, r, label, badges)
        if c.color_label:
            p.fillRect(QRectF(r.left(), r.bottom() - 5, r.width(), 5), QColor(c.color_label))
        p.restore()
        # 外框
        if selected:
            p.setPen(QPen(QColor(C["gold"]), 3))
        elif self.hover == c.id:
            p.setPen(QPen(QColor(255, 255, 255, 160), 1.5))
        elif solo is not None:                       # 畫了圖案：外框用這一類的顏色，還是分得出種類
            p.setPen(QPen(QColor(theme.CLIP_COLORS.get(c.kind, "#555")).lighter(135), 1.8))
        else:
            p.setPen(QPen(QColor(0, 0, 0, 120), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r, 6, 6)
        if selected and r.width() > 30:
            p.setBrush(QColor(C["gold"]))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(r.left(), r.center().y() - 12, 5, 24), 2, 2)
            p.drawRoundedRect(QRectF(r.right() - 5, r.center().y() - 12, 5, 24), 2, 2)

    # ------------------------------------------------------------ 滑鼠
    def mousePressEvent(self, e):
        self.setFocus()
        if hasattr(self.app, "close_demo"):
            self.app.close_demo()
        pos = e.position().toPoint()
        if e.button() == Qt.RightButton and pos.x() < HEADER_W:
            r = self.row_at(pos.y())
            if r:
                self.app.select_track(r[0].id)
            self.app._track_menu()
            return
        if e.button() == Qt.RightButton:
            tc, tw = self.trans_at(pos)
            if tc is not None and tw == "body":
                self.app.trans_menu(tc, e.globalPosition().toPoint())
                return
            c, _ = self.clip_at(pos)
            r = self.row_at(pos.y())
            if c and c.id not in self.app.sel:
                self.app.select([c.id])
            if not c and r:
                g = self.gap_at(r[0], self.x2t(pos.x()))
                self.app.select_gap((r[0].id,) + g if g else None)
            self.context.emit(c, e.globalPosition().toPoint(), self.x2t(pos.x()), r[0].id if r else "")
            return
        if e.button() != Qt.LeftButton:
            return
        # 尺規：移動播放頭
        if pos.y() < RULER_H and pos.x() >= HEADER_W:
            self.drag = {"mode": "seek"}
            self.seek.emit(self.x2t(pos.x()))
            return
        # 軌道標頭按鈕
        if pos.x() < HEADER_W:
            if self.add_row_rect().contains(QPointF(pos)):
                self.app._track_menu()
                return
            r = self.row_at(pos.y())
            if r:
                t, y0, h = r
                for i, rc in enumerate(self._header_icons(y0, h)):
                    if rc.contains(QPointF(pos)):
                        if (i == 0 and t.kind == "audio") or (i == 1 and t.kind == "text"):
                            return
                        if i == 3:
                            self.app.select_track(t.id)
                            self.app._del_track()
                            return
                        self.app.checkpoint()
                        if i == 0:
                            t.hidden = not t.hidden
                        elif i == 1:
                            t.muted = not t.muted
                        else:
                            t.locked = not t.locked
                        self.app.after_edit(audio=(i == 1))
                        return
                self.app.select_track(t.id)
            return
        tc, tw = self.trans_at(pos)
        if tc is not None:
            tr_ = self.p.track(tc.track)
            self.app.select_trans(tc.id, seek=tw == "body" and not (tr_ and tr_.hidden))
            if tw in ("left", "right") and not (tr_ and tr_.locked):
                q = self.trans_rect(tc, 0, 40)
                k = tc.trans_at if self.p.prev_adjacent(tc) else 0.0
                # 時間軸縮很小時，框會畫得比真的寬：從畫出來的寬度開始拉，拉一點點不會跳
                self.drag = {"mode": "trans_dur", "x0": pos.x(), "y0": pos.y(), "started": False, "clip": tc.id,
                             "side": tw, "dur0": tc.trans_dur, "at0": k, "extra": q.width() / self.pps - tc.trans_dur}
            return
        c, where = self.clip_at(pos)
        if c and where in ("left", "right") and (e.modifiers() & Qt.ControlModifier):
            # Ctrl + 拉片段邊緣 = 改速度（和 Filmora 一樣），不要當成加選
            if c.id not in self.app.sel:
                self.app.select([c.id])
            tr = self.p.track(c.track)
            if tr and not tr.locked:
                self.drag = {"mode": where, "x0": pos.x(), "y0": pos.y(), "started": False, "clip": c.id,
                             "speed": c.kind in ("video", "audio") and not c.freeze,
                             "orig": {c.id: (c.start, c.dur, c.src_in, c.track)}, "speed0": c.speed}
            return
        if c and getattr(self.app, "vol_mode", False) and c.has_audio() and where == "move":
            if self._vol_press(c, pos, e.button()):
                return
        if c:
            tr = self.p.track(c.track)
            if e.modifiers() & Qt.ControlModifier:
                s = set(self.app.sel)
                s.symmetric_difference_update({c.id})
                self.app.select(list(s))
                return
            if c.id not in self.app.sel:
                self.app.select([c.id])
            if tr and tr.locked:
                self.app.say("這一軌已鎖定，按軌道名稱旁的鎖頭可以解鎖", "warn")
                return
            self.drag = {"mode": where, "x0": pos.x(), "y0": pos.y(), "started": False, "clip": c.id,
                         "speed": bool(e.modifiers() & Qt.ControlModifier) and where in ("left", "right")
                         and c.kind in ("video", "audio") and not c.freeze,
                         "orig": {cid: (cl.start, cl.dur, cl.src_in, cl.track) for cid in self.app.sel
                                  if (cl := self.p.clip(cid))}}
        else:
            if not (e.modifiers() & Qt.ControlModifier):
                self.app.select([])
            self.drag = {"mode": "rubber", "x0": pos.x(), "y0": pos.y()}
            r = self.row_at(pos.y())
            if r:
                g = self.gap_at(r[0], self.x2t(pos.x()))
                if g:
                    self.drag["gap"] = (r[0].id,) + g

    def _vol_geom(self, c):
        for t, y0, h in self.rows():
            if t.id == c.track:
                r = self.clip_rect(c, y0, h)
                return r, r.top() + 18, r.bottom() - 3
        return None, 0, 1

    def _vol_press(self, c, pos, button) -> bool:
        r, top, bot = self._vol_geom(c)
        if r is None:
            return False
        lt = max(0.0, min(c.dur, (pos.x() - r.left()) / self.pps))
        g = max(0.0, min(2.0, (bot - pos.y()) / max(1, bot - top) * 2.0))
        pts = [list(x) for x in sorted(c.vol_points)] if c.vol_points else [[0.0, 1.0], [round(c.dur, 3), 1.0]]
        hit = -1
        for i, (t_, gg) in enumerate(pts):
            px, py = r.left() + t_ * self.pps, bot - min(2.0, gg) / 2.0 * (bot - top)
            if (px - pos.x()) ** 2 + (py - pos.y()) ** 2 < 10 ** 2:
                hit = i
        self.app.checkpoint()
        if button == Qt.RightButton:
            if hit >= 0 and len(pts) > 2:
                pts.pop(hit)
                c.vol_points = pts
                self.app.after_edit(audio=True, refresh_props=False)
            else:
                self.app.cancel_checkpoint()
            return True
        if hit < 0:
            pts.append([round(lt, 3), round(g, 3)])
            pts.sort()
            hit = next(i for i, x in enumerate(pts) if abs(x[0] - lt) < 1e-3 and abs(x[1] - g) < 1e-3)
        c.vol_points = pts
        self.app.select([c.id]) if c.id not in self.app.sel else None
        self.drag = {"mode": "vol", "clip": c.id, "idx": hit, "started": True}
        self.viewport().update()
        return True

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        d = self.drag
        if d and d["mode"] == "vol":
            c = self.p.clip(d["clip"])
            r, top, bot = self._vol_geom(c)
            if c and r is not None:
                pts = c.vol_points
                i = d["idx"]
                lo = pts[i - 1][0] + 0.02 if i > 0 else 0.0
                hi = pts[i + 1][0] - 0.02 if i < len(pts) - 1 else c.dur
                lt = max(lo, min(hi, (pos.x() - r.left()) / self.pps))
                g = max(0.0, min(2.0, (bot - pos.y()) / max(1, bot - top) * 2.0))
                pts[i] = [round(lt, 3), round(g, 3)]
                self.app.say(f"音量 {g * 100:.0f}%（{lt:.1f} 秒）")
                self.viewport().update()
            return
        if not d:
            tc, tw = self.trans_at(pos)
            if tc is not None:
                if self.hover != "trans:" + tc.id:
                    self.hover = "trans:" + tc.id
                    self.viewport().update()
                self.viewport().setCursor(Qt.SizeHorCursor if tw != "body" else Qt.PointingHandCursor)
                from .app_trans import pos_name
                self.setToolTip(f"轉場「{tc.trans}」{tc.trans_dur:g} 秒（{pos_name(tc.trans_at)}）　拉左右兩邊改長短、點一下換種類或位置、右鍵選單")
                return
            self.setToolTip("")
            c, where = self.clip_at(pos)
            hid = c.id if c else None
            if hid != self.hover:
                self.hover = hid
                self.viewport().update()
            if where in ("left", "right"):
                self.viewport().setCursor(Qt.SizeHorCursor)
            elif c:
                self.viewport().setCursor(Qt.OpenHandCursor)
            elif pos.y() < RULER_H:
                self.viewport().setCursor(Qt.PointingHandCursor)
            else:
                self.viewport().unsetCursor()
            return
        if d["mode"] == "seek":
            self.seek.emit(self.x2t(pos.x()))
            self._autoscroll(pos.x())
            return
        if d["mode"] == "rubber":
            self.rubber = QRectF(QPointF(d["x0"], d["y0"]), QPointF(pos)).normalized()
            self.viewport().update()
            return
        if d["mode"] == "trans_dur":
            c = self.p.clip(d["clip"])
            if c is None:
                return
            if not d["started"]:
                if abs(pos.x() - d["x0"]) < 3:
                    return
                d["started"] = True
                self.app.checkpoint()
            self.app.drag_trans(c, d, (pos.x() - d["x0"]) / self.pps)
            self.app.say(f"轉場長度 {c.trans_dur:g} 秒")
            self.app.live_update()
            self.viewport().update()
            return
        if not d["started"]:
            if abs(pos.x() - d["x0"]) < 4 and abs(pos.y() - d["y0"]) < 4:
                return
            d["started"] = True
            self.app.checkpoint()
        dt = (pos.x() - d["x0"]) / self.pps
        if d["mode"] == "move":
            self._drag_move(dt, pos)
        else:
            self._drag_trim(dt, d["mode"])
        self._autoscroll(pos.x())
        self.app.live_update()
        self.viewport().update()

    def mouseReleaseEvent(self, e):
        d = self.drag
        self.drag = None
        self.snap_x = None
        if not d:
            return
        if d["mode"] == "vol":
            self.app.after_edit(audio=True, refresh_props=False)
            return
        if d["mode"] == "trans_dur":
            if d.get("started"):
                self.app.after_edit(audio=False)
            return
        if d["mode"] == "rubber":
            if self.rubber and (self.rubber.width() > 4 or self.rubber.height() > 4):
                ids = []
                for t, y0, h in self.rows():
                    for c in self.p.track_clips(t.id):
                        if self.clip_rect(c, y0, h).intersects(self.rubber):
                            ids.append(c.id)
                self.app.select(ids)
            elif d.get("gap"):
                self.app.select_gap(d["gap"])
            self.rubber = None
            self.viewport().update()
            return
        if d["mode"] == "move" and d.get("started") and d.get("new_track"):
            # 開新軌道，把拖曳的片段放上去
            self.drop_hint = None
            kinds = {kind_track(self.p.clip(cid).kind) for cid in d["orig"] if self.p.clip(cid)}
            if len(kinds) == 1:
                k = kinds.pop()
                nt = self.p.add_track(k)
                for cid in d["orig"]:
                    c = self.p.clip(cid)
                    if c:
                        c.track = nt.id
                self.app.after_edit(audio=True)
                self.app.say(f"開了新的「{nt.name}」，片段放在上面", "ok")
                self.update_scroll()
                return
        if d["mode"] in ("move", "left", "right") and d.get("started"):
            main = self.p.main_track().id
            if getattr(self.app, "magnetic", False) and d["mode"] == "move" and \
                    all((c := self.p.clip(cid)) and c.track == main for cid in d["orig"]):
                # 磁吸主軌：拖到哪裡就插在哪裡，其他片段自動往後 / 往前補
                lead = self.p.clip(d["clip"])
                others = [c for c in self.p.track_clips(main) if c.id not in d["orig"]]
                moving = sorted([self.p.clip(cid) for cid in d["orig"]], key=lambda c: c.start)
                mid = lead.start + lead.dur / 2
                k = sum(1 for o in others if o.start + o.dur / 2 < mid)
                order = [o.id for o in others[:k]] + [c.id for c in moving] + [o.id for o in others[k:]]
                self.p.pack_track(main, order)
                self.app.after_edit(audio=True)
                self.update_scroll()
                return
            if d["mode"] == "move" and not self._valid_positions(set(d["orig"])):
                for cid, (s, du, si, tr) in d["orig"].items():
                    c = self.p.clip(cid)
                    if c:
                        c.start, c.dur, c.src_in, c.track = s, du, si, tr
                self.app.say("那個位置已經有片段了，已放回原處（可以先移開，或放到別的軌道）", "warn")
                self.app.cancel_checkpoint()
            else:
                self._move_linked(d)
                self.app.after_edit(audio=True)
        self.update_scroll()

    def mouseDoubleClickEvent(self, e):
        c, _ = self.clip_at(e.position().toPoint())
        if c:
            self.app.select([c.id])
            self.app.focus_props()
        elif e.position().y() >= RULER_H:
            self.seek.emit(self.x2t(e.position().x()))

    def _autoscroll(self, x):
        w = self.viewport().width()
        hs = self.horizontalScrollBar()
        if x > w - 30:
            hs.setValue(hs.value() + 20)
        elif x < HEADER_W + 10 and hs.value() > 0:
            hs.setValue(hs.value() - 20)

    # ------------------------------------------------------------ 節拍點（音樂分析，背景算好才畫）
    def beat_marks(self) -> list:
        """時間軸上的節拍 [(秒數, 是否強拍), …]：來自時間軸上 8 秒以上的音樂。"""
        if not hasattr(self, "_beat_cache"):
            self._beat_cache = {}
        out = []
        for c in self.p.clips:
            if c.kind != "audio" or c.dur < 8 or not c.path or c.mute:
                continue
            tr_ = next((t for t in self.p.tracks if t.id == c.track), None)
            if tr_ is not None and any(k in tr_.name for k in ("旁白", "音效", "配音")):
                continue
            m = self._beat_cache.get(c.path)
            if m is None:
                self._beat_cache[c.path] = "…"
                import threading

                def bg(path=c.path):
                    try:
                        from .music import analyze
                        self._beat_cache[path] = analyze(path)
                    except Exception:
                        self._beat_cache[path] = "x"
                    from PySide6.QtCore import QMetaObject
                    QMetaObject.invokeMethod(self.viewport(), "update", Qt.QueuedConnection)
                threading.Thread(target=bg, daemon=True).start()
                continue
            if isinstance(m, str):
                continue
            sp = max(0.01, c.speed)
            down = set(round(x, 2) for x in (m.downbeats or []))
            for b in m.beats:
                t = c.start + (b - c.src_in) / sp
                if c.start <= t <= c.end:
                    out.append((t, round(b, 2) in down))
        return out

    # ------------------------------------------------------------ 拖曳細節
    def _snap_points(self, exclude: set) -> list[float]:
        pts = [0.0, self.app.playhead] + [m.t for m in self.p.markers]
        bm = self.beat_marks()
        if len(bm) > 1 and (bm[1][0] - bm[0][0]) * self.pps >= 8:
            pts += [t for t, _ in bm]           # 拍子夠寬才吸（拉太遠時不吸，免得到處亂黏）
        for c in self.p.clips:
            if c.id not in exclude:
                pts += [c.start, c.end]
        if self.app.in_out:
            pts += list(self.app.in_out)
        return pts

    def _snap(self, times: list[float], exclude: set) -> float:
        """回傳要修正的秒數（讓 times 其中一個貼齊吸附點）"""
        self.snap_x = None
        if not self.app.snapping:
            return 0.0
        best, best_d = 0.0, SNAP_PX / self.pps
        for t in times:
            for s in self._snap_points(exclude):
                if abs(s - t) < best_d:
                    best, best_d = s - t, abs(s - t)
                    self.snap_x = self.t2x(s)
        return best

    def _drag_move(self, dt, pos):
        d = self.drag
        orig = d["orig"]
        lead = self.p.clip(d["clip"])
        ls, ldur = orig[d["clip"]][0], orig[d["clip"]][1]
        dt = max(dt, -min(o[0] for o in orig.values()))
        dt += self._snap([ls + dt, ls + dt + ldur], set(orig))
        dt = max(dt, -min(o[0] for o in orig.values()))
        # 換軌
        rows = self.tracks()
        r0 = self.row_at(d["y0"])
        r1 = self.row_at(pos.y())
        # 拖到最下面的空白處：放開時開一條新軌道
        allr = self.rows()
        d["new_track"] = bool(allr) and r1 is None and pos.y() >= allr[-1][1] + allr[-1][2]
        if d["new_track"]:
            ar = self.add_row_rect()
            self.drop_hint = (HEADER_W, ar.top(), ar.height())
        else:
            self.drop_hint = None
        drow = 0
        if r0 and r1:
            drow = rows.index(r1[0]) - rows.index(r0[0])
        for cid, (s, du, si, tr) in orig.items():
            c = self.p.clip(cid)
            if not c:
                continue
            c.start = round(s + dt, 3)
            if drow:
                i0 = next((i for i, t in enumerate(rows) if t.id == tr), None)
                if i0 is not None:
                    j = i0 + drow
                    if 0 <= j < len(rows) and rows[j].kind == kind_track(c.kind) and not rows[j].locked:
                        c.track = rows[j].id
                    else:
                        c.track = tr
            else:
                c.track = tr
        self.drag_valid = self._valid_positions(set(orig))

    def _valid_positions(self, ids: set) -> bool:
        for cid in ids:
            c = self.p.clip(cid)
            if c and not self.p.free_at(c.track, c.start, c.dur, ids):
                return False
        return True

    def _drag_trim(self, dt, side):
        d = self.drag
        c = self.p.clip(d["clip"])
        s0, du0, si0, _ = d["orig"][c.id]
        if d.get("speed"):
            # 改速度：原始內容不變，長度變了 → 速度跟著變
            span = du0 * d.get("speed0", c.speed)
            nd = max(0.1, du0 + (dt if side == "right" else -dt))
            others = [o for o in self.p.track_clips(c.track) if o.id != c.id]
            if side == "right":
                lim = min([o.start for o in others if o.start >= s0 + du0 - 0.02], default=1e9) - s0
            else:
                lim = s0 + du0 - max([o.end for o in others if o.end <= s0 + 1e-6], default=0.0)
            nd = min(nd, lim)
            sp = max(0.1, min(16.0, span / nd))
            nd = span / sp
            c.speed = round(sp, 3)
            c.dur = round(nd, 3)
            if side == "left":
                c.start = round(s0 + du0 - nd, 3)
            self.app.say(f"速度 {sp:.2f} 倍（長度 {nd:.1f} 秒）")
            return
        others = [o for o in self.p.track_clips(c.track) if o.id != c.id]
        media = c.kind in ("video", "audio") and not c.freeze
        src_len = c.src_len or 0
        if side == "left":
            ns = s0 + dt
            ns += self._snap([ns], {c.id})
            left_limit = max([o.end for o in others if o.end <= s0 + 1e-6], default=0.0)
            ns = max(ns, left_limit)
            if media and not c.reverse:
                ns = max(ns, s0 - si0 / c.speed)
            ns = min(ns, s0 + du0 - 0.1)
            delta = ns - s0
            c.start = round(ns, 3)
            c.dur = round(du0 - delta, 3)
            if media and not c.reverse:
                c.src_in = round(si0 + delta * c.speed, 3)
        else:
            ne = s0 + du0 + dt
            ne += self._snap([ne], {c.id})
            right_limit = min([o.start for o in others if o.start >= s0 + du0 - 0.02], default=1e9)
            ne = min(ne, right_limit)
            if media and src_len:
                ne = min(ne, s0 + (src_len - si0) / c.speed)
            ne = max(ne, s0 + 0.1)
            c.dur = round(ne - s0, 3)

    def _move_linked(self, d):
        """移動時，分離出來的音訊跟著走（如果它沒有被選取）。"""
        for cid, (s, du, si, tr) in d["orig"].items():
            c = self.p.clip(cid)
            if not c or not c.linked or c.linked in d["orig"]:
                continue
            o = self.p.clip(c.linked)
            if o and d["mode"] == "move":
                o.start = round(o.start + (c.start - s), 3)

    # ------------------------------------------------------------ 拖放
    def dragEnterEvent(self, e):
        md = e.mimeData()
        if md.hasUrls() or md.hasFormat("application/x-av-media") or md.hasFormat("application/x-av-fx"):
            e.acceptProposedAction()

    def _fx_of(self, md):
        if not md.hasFormat("application/x-av-fx"):
            return None
        k, n = bytes(md.data("application/x-av-fx")).decode("utf-8").split("\n", 1)
        return k, n

    def dragMoveEvent(self, e):
        pos = e.position().toPoint()
        fxk = self._fx_of(e.mimeData())
        if fxk and fxk[0] == "trans":
            # 轉場：接縫發亮（照 Filmora）；不在接縫上但在片段上 → 片段發亮（放在它的開頭）
            sc, at = self.seam_drop(pos)
            self.trans_drop = (sc.id, at, fxk[1]) if sc else ()
            c, _ = (None, None) if sc else self.clip_at(pos)
            self.hover = c.id if c else None
            self.drop_hint = None
            self.viewport().update()
            e.acceptProposedAction()
            return
        if fxk and fxk[0] not in ("sticker", "card", "element", "pack"):
            # 效果類：拖到片段上，那個片段發亮
            c, _ = self.clip_at(pos)
            self.drop_hint = None
            self.hover = c.id if c else None
            self.viewport().update()
            e.acceptProposedAction()
            return
        r = self.row_at(pos.y())
        if r:
            self.drop_hint = (max(HEADER_W, pos.x()), r[1], r[2])
        else:
            self.drop_hint = None
        self.viewport().update()
        e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self.drop_hint = None
        self.trans_drop = None
        self.viewport().update()

    def dropEvent(self, e):
        self.drop_hint = None
        md = e.mimeData()
        fxk = self._fx_of(md)
        if fxk:
            pos = e.position().toPoint()
            c, _ = self.clip_at(pos)
            r = self.row_at(pos.y())
            t = self.x2t(max(HEADER_W, pos.x()))
            k, n = fxk
            self.trans_drop = None
            if k == "trans":
                sc, at = self.seam_drop(pos)
                if sc is None and c is not None and c.is_visual() and c.kind not in ("text", "card", "adjust"):
                    sc = c
                self.app.apply_trans_at(n, sc, at)
                e.acceptProposedAction()
                self.viewport().update()
                return
            if k in ("sticker", "card", "element", "pack"):
                self.app.fx_apply(k, n, t=t, track=r[0].id if r else None)
            elif k in ("template", "quick"):
                self.app.fx_apply(k, n)
            elif c:
                self.app.fx_apply(k, n, clip=c)
            else:
                self.app.say("要拖到片段上才能套用", "warn")
            e.acceptProposedAction()
            self.viewport().update()
            return
        if md.hasFormat("application/x-av-media"):
            paths = bytes(md.data("application/x-av-media")).decode("utf-8").split("\n")
        else:
            paths = [u.toLocalFile() for u in md.urls() if u.isLocalFile()]
        pos = e.position().toPoint()
        r = self.row_at(pos.y())
        self.files_dropped.emit([p for p in paths if p], self.x2t(max(HEADER_W, pos.x())), r[0].id if r else "")
        e.acceptProposedAction()
        self.viewport().update()


# ---------------------------------------------------------------- 背景載入的縮圖 / 波形
def _photo_thumb(path, h):
    from .engine import load_picture
    from mvmaker.media import fit_cover
    img = load_picture(path, 400)[:, :, :3]
    return np_qimage(fit_cover(img, max(8, int(h * 16 / 9)), h))


def _video_thumb(path, t, h):
    from mvmaker.media import video_frame, fit_cover
    f = video_frame(path, t, 240)
    if f is None:
        return None
    return np_qimage(fit_cover(f, max(8, int(h * 16 / 9)), h))


def _peaks(path):
    from .audio import peaks
    return peaks(path)
