"""右邊面板的「調色」與「速度曲線」分頁：曲線、HSL、色輪、速度曲線編輯器。
滑鼠滾輪絕對不改值；拖曳點來調整；數字一律用 Excel 式表格輸入。"""
from __future__ import annotations

import math

from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QPainter, QPen, QColor, QBrush, QPainterPath, QConicalGradient, QRadialGradient, QFont
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QButtonGroup, QScrollArea, QFrame

from mvmaker.ui_table import ExcelTable, Col

from . import theme
from . import speed as SPEED
from .color import HSL_COLORS, HSL_SWATCH, WHEELS

CH_COLORS = {"rgb": "#EDEDED", "r": "#FF5A5A", "g": "#4CD07D", "b": "#5A9BFF"}
CH_NAMES = {"rgb": "全部", "r": "紅", "g": "綠", "b": "藍"}


def _btn(text, slot=None, obj="", checkable=False, tip=None):
    b = QPushButton(text)
    b.setObjectName(obj)
    b.setCursor(Qt.PointingHandCursor)
    b.setCheckable(checkable)
    if tip:
        b.setToolTip(tip)
    if slot:
        b.clicked.connect(slot)
    return b


# ================================================================ 曲線
class CurveEditor(QWidget):
    """拖曳點調整；在線上點兩下加點；右鍵刪點。"""
    changed = Signal()          # 拖曳中
    committed = Signal()        # 放開滑鼠

    def __init__(self):
        super().__init__()
        self.setMinimumSize(240, 240)
        self.channel = "rgb"
        self.points = {"rgb": [[0, 0], [1, 1]]}
        self.drag = -1
        self.setMouseTracking(True)

    def set_curves(self, curves: dict):
        self.points = {k: [list(p) for p in v] for k, v in (curves or {}).items()}
        for ch in ("rgb", "r", "g", "b"):
            self.points.setdefault(ch, [[0, 0], [1, 1]])
        self.update()

    def curves(self) -> dict:
        out = {}
        for k, v in self.points.items():
            if any(abs(x - y) > 1e-3 for x, y in v):
                out[k] = [[round(x, 4), round(y, 4)] for x, y in sorted(v)]
        return out

    def heightForWidth(self, w):
        return w

    def _area(self):
        s = min(self.width(), self.height()) - 20
        return QRectF((self.width() - s) / 2, 10, s, s)

    def _to_px(self, p):
        a = self._area()
        return QPointF(a.left() + p[0] * a.width(), a.bottom() - p[1] * a.height())

    def _from_px(self, pos):
        a = self._area()
        return [min(1, max(0, (pos.x() - a.left()) / a.width())), min(1, max(0, (a.bottom() - pos.y()) / a.height()))]

    def paintEvent(self, e):
        from .color import _monotone_lut
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        a = self._area()
        p.fillRect(a, QColor(theme.C["panel2"]))
        p.setPen(QPen(QColor(theme.C["border"]), 1))
        for i in range(1, 4):
            p.drawLine(QPointF(a.left() + a.width() * i / 4, a.top()), QPointF(a.left() + a.width() * i / 4, a.bottom()))
            p.drawLine(QPointF(a.left(), a.top() + a.height() * i / 4), QPointF(a.right(), a.top() + a.height() * i / 4))
        p.drawRect(a)
        p.setPen(QPen(QColor(theme.C["text3"]), 1, Qt.DashLine))
        p.drawLine(a.bottomLeft(), a.topRight())
        # 其他頻道淡淡地畫
        for ch in ("r", "g", "b", "rgb"):
            pts = self.points[ch]
            on = ch == self.channel
            if not on and all(abs(x - y) < 1e-3 for x, y in pts):
                continue
            lut = _monotone_lut(pts)
            path = QPainterPath()
            for i in range(256):
                q = QPointF(a.left() + a.width() * i / 255, a.bottom() - a.height() * lut[i] / 255)
                path.moveTo(q) if i == 0 else path.lineTo(q)
            col = QColor(CH_COLORS[ch])
            if not on:
                col.setAlpha(90)
            p.setPen(QPen(col, 2.5 if on else 1.5))
            p.drawPath(path)
        col = QColor(CH_COLORS[self.channel])
        for i, pt in enumerate(sorted(self.points[self.channel])):
            q = self._to_px(pt)
            p.setBrush(QBrush(col))
            p.setPen(QPen(QColor(theme.C["panel"]), 2))
            p.drawEllipse(q, 7, 7)
        p.end()

    def _hit(self, pos):
        pts = self.points[self.channel]
        for i, pt in enumerate(pts):
            q = self._to_px(pt)
            if (q.x() - pos.x()) ** 2 + (q.y() - pos.y()) ** 2 < 14 ** 2:
                return i
        return -1

    def mousePressEvent(self, e):
        pos = e.position()
        i = self._hit(pos)
        pts = self.points[self.channel]
        if e.button() == Qt.RightButton:
            if i >= 0 and len(pts) > 2 and 0 < sorted(pts).index(pts[i]) < len(pts) - 1:
                pts.pop(i)
                self.update()
                self.changed.emit()
                self.committed.emit()
            return
        if i < 0:
            np_ = self._from_px(pos)
            if any(abs(np_[0] - x) < 0.03 for x, _ in pts):
                return
            pts.append(np_)
            i = len(pts) - 1
            self.changed.emit()
        self.drag = i
        self.update()

    def mouseMoveEvent(self, e):
        if self.drag < 0:
            return
        pts = self.points[self.channel]
        v = self._from_px(e.position())
        srt = sorted(range(len(pts)), key=lambda k: pts[k][0])
        rank = srt.index(self.drag)
        lo = pts[srt[rank - 1]][0] + 0.02 if rank > 0 else 0.0
        hi = pts[srt[rank + 1]][0] - 0.02 if rank < len(srt) - 1 else 1.0
        if rank == 0:
            v[0] = min(v[0], hi)
        elif rank == len(srt) - 1:
            v[0] = max(v[0], lo)
        else:
            v[0] = min(hi, max(lo, v[0]))
        pts[self.drag] = v
        self.update()
        self.changed.emit()

    def mouseReleaseEvent(self, e):
        if self.drag >= 0:
            self.drag = -1
            self.committed.emit()

    def wheelEvent(self, e):
        e.ignore()


# ================================================================ 色輪
class ColorWheel(QWidget):
    changed = Signal()
    committed = Signal()

    def __init__(self, title):
        super().__init__()
        self.title = title
        self.val = [0.0, 0.0, 0.0]          # x, y, 亮度
        self.setMinimumSize(110, 130)
        self.drag = False

    def _geo(self):
        s = min(self.width(), self.height() - 26) - 8
        return QPointF(self.width() / 2, 4 + s / 2), s / 2

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c, r = self._geo()
        g = QConicalGradient(c, 0)
        for i in range(7):
            g.setColorAt(i / 6, QColor.fromHsvF((i / 6) % 1.0, 0.85, 0.95))
        p.setBrush(QBrush(g))
        p.setPen(QPen(QColor(theme.C["border"]), 1))
        p.drawEllipse(c, r, r)
        rg = QRadialGradient(c, r)
        rg.setColorAt(0, QColor(128, 128, 128, 255))
        rg.setColorAt(1, QColor(128, 128, 128, 0))
        p.setBrush(QBrush(rg))
        p.setPen(Qt.NoPen)
        p.drawEllipse(c, r, r)
        q = QPointF(c.x() + self.val[0] * r, c.y() + self.val[1] * r)
        p.setPen(QPen(QColor("#FFFFFF"), 2))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(q, 7, 7)
        p.setPen(QColor(theme.C["text2"]))
        f = p.font()
        f.setPointSize(12)
        p.setFont(f)
        p.drawText(QRectF(0, self.height() - 24, self.width(), 24), Qt.AlignCenter, self.title)
        p.end()

    def _set(self, pos):
        c, r = self._geo()
        x, y = (pos.x() - c.x()) / r, (pos.y() - c.y()) / r
        m = math.hypot(x, y)
        if m > 1:
            x, y = x / m, y / m
        self.val[0], self.val[1] = round(x, 3), round(y, 3)
        self.update()
        self.changed.emit()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.drag = True
            self._set(e.position())

    def mouseDoubleClickEvent(self, e):
        self.val[0] = self.val[1] = 0.0
        self.update()
        self.changed.emit()
        self.committed.emit()

    def mouseMoveEvent(self, e):
        if self.drag:
            self._set(e.position())

    def mouseReleaseEvent(self, e):
        if self.drag:
            self.drag = False
            self.committed.emit()

    def wheelEvent(self, e):
        e.ignore()


# ================================================================ HSL 表格
class HSLTable(ExcelTable):
    def __init__(self, panel):
        super().__init__([Col("name", "顏色", "label", 90), Col("h", "色相", "number", 90),
                          Col("s", "飽和度", "number", 90), Col("l", "明亮度", "number", 90)], row_height=40)
        self.panel = panel
        self.names = list(HSL_COLORS)
        self.hsl = {}

    def row_count(self):
        return len(self.names)

    def cell_text(self, r, key):
        n = self.names[r]
        if key == "name":
            return n
        v = self.hsl.get(n, [0, 0, 0])[{"h": 0, "s": 1, "l": 2}[key]]
        return f"{v * 100:,.0f}"

    def editable(self, r, col):
        return col.key != "name"

    def decorate(self, r, items):
        from PySide6.QtGui import QPixmap, QIcon
        pm = QPixmap(16, 16)
        pm.fill(QColor(HSL_SWATCH[self.names[r]]))
        items["name"].setIcon(QIcon(pm))

    def set_value(self, r, key, text):
        try:
            v = float(text.replace(",", "").strip())
        except ValueError:
            return False
        if not -100 <= v <= 100:
            return False
        n = self.names[r]
        cur = list(self.hsl.get(n, [0, 0, 0]))
        cur[{"h": 0, "s": 1, "l": 2}[key]] = v / 100
        self.hsl[n] = cur
        self.panel.commit("hsl", {k: v for k, v in self.hsl.items() if any(abs(x) > 1e-3 for x in v)})
        return True


class WheelTable(ExcelTable):
    """色輪的亮度與偏移數字（也可以直接打數字）"""

    def __init__(self, panel):
        super().__init__([Col("name", "色輪", "label", 90), Col("x", "左右", "number", 80),
                          Col("y", "上下", "number", 80), Col("lum", "亮度", "number", 80)], row_height=40)
        self.panel = panel
        self.wheels = {}

    def row_count(self):
        return 3

    def cell_text(self, r, key):
        n = WHEELS[r]
        if key == "name":
            return n
        v = self.wheels.get(n, [0, 0, 0])[{"x": 0, "y": 1, "lum": 2}[key]]
        return f"{v * 100:,.0f}"

    def editable(self, r, col):
        return col.key != "name"

    def set_value(self, r, key, text):
        try:
            v = float(text.replace(",", "").strip())
        except ValueError:
            return False
        if not -100 <= v <= 100:
            return False
        n = WHEELS[r]
        cur = list(self.wheels.get(n, [0, 0, 0]))
        cur[{"x": 0, "y": 1, "lum": 2}[key]] = v / 100
        self.wheels[n] = cur
        self.panel.commit("wheels", dict(self.wheels))
        return True


class ColorPanel(QScrollArea):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(10)

        def h2(t):
            l = QLabel(t)
            l.setObjectName("h3")
            return l

        v.addWidget(h2("曲線"))
        row = QHBoxLayout()
        row.setSpacing(6)
        self.ch_group = QButtonGroup(self)
        for i, ch in enumerate(("rgb", "r", "g", "b")):
            b = _btn(CH_NAMES[ch], obj="seg", checkable=True)
            b.setChecked(i == 0)
            self.ch_group.addButton(b, i)
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(_btn("重設", self.reset_curve, tip="這個頻道的曲線回到直線"))
        v.addLayout(row)
        self.ch_group.idClicked.connect(self._channel)
        self.curve = CurveEditor()
        self.curve.setMinimumHeight(260)
        self.curve.changed.connect(lambda: self.live("curves", self.curve.curves()))
        self.curve.committed.connect(lambda: self.commit("curves", self.curve.curves()))
        v.addWidget(self.curve)
        tip = QLabel("拖曳點調整；點線上加點；右鍵刪點。")
        tip.setObjectName("muted")
        v.addWidget(tip)

        v.addWidget(h2("色輪（暗部 / 中間調 / 亮部）"))
        wr = QHBoxLayout()
        self.wheels = []
        for name in WHEELS:
            cw = ColorWheel(name)
            cw.changed.connect(self._wheel_live)
            cw.committed.connect(self._wheel_commit)
            self.wheels.append(cw)
            wr.addWidget(cw, 1)
        v.addLayout(wr)
        self.wtable = WheelTable(self)
        self.wtable.setFixedHeight(40 * 4 + 6)
        v.addWidget(self.wtable)
        tip2 = QLabel("拖曳色輪中間的圈圈改變顏色；點兩下回到中間。")
        tip2.setObjectName("muted")
        v.addWidget(tip2)

        v.addWidget(h2("HSL（分別調整每一種顏色）"))
        self.hsl = HSLTable(self)
        self.hsl.setFixedHeight(40 * 9 + 6)
        v.addWidget(self.hsl)

        v.addWidget(h2("色彩比對"))
        mr = QHBoxLayout()
        mr.addWidget(_btn("跟參考片段一樣的顏色…", self.app.ai_color_match, obj="ai",
                          tip="先選要調的片段，再按這裡，然後在時間軸上點參考片段"))
        mr.addWidget(_btn("取消比對", lambda: self.commit("match", {})))
        mr.addStretch(1)
        v.addLayout(mr)
        rr = QHBoxLayout()
        rr.addStretch(1)
        rr.addWidget(_btn("全部調色重設", self.reset_all))
        v.addLayout(rr)
        v.addStretch(1)
        self.setWidget(w)
        self.clip = None

    def load(self, clip):
        self.clip = clip
        if clip is None:
            return
        self.curve.set_curves(clip.curves)
        for cw, name in zip(self.wheels, WHEELS):
            cw.val = list(clip.wheels.get(name, [0, 0, 0]))
            cw.update()
        self.wtable.wheels = {k: list(v) for k, v in clip.wheels.items()}
        self.wtable.refresh()
        self.hsl.hsl = {k: list(v) for k, v in clip.hsl.items()}
        self.hsl.refresh()

    def _channel(self, i):
        self.curve.channel = ("rgb", "r", "g", "b")[i]
        self.curve.update()

    def _wheels_value(self):
        out = {}
        for cw, name in zip(self.wheels, WHEELS):
            if any(abs(a) > 1e-3 for a in cw.val):
                out[name] = list(cw.val)
        return out

    def _wheel_live(self):
        for cw, name in zip(self.wheels, WHEELS):
            self.wtable.wheels[name] = list(cw.val)
        self.wtable.refresh()
        self.live("wheels", self._wheels_value())

    def _wheel_commit(self):
        self.commit("wheels", self._wheels_value())

    def targets(self):
        return [c for cid in self.app.sel if (c := self.app.p.clip(cid)) and c.kind in ("video", "photo", "adjust")]

    def live(self, key, val):
        """拖曳中：直接改值並更新預覽（放開時才記錄復原）"""
        if not getattr(self, "_live_cp", False):
            self.app.checkpoint()
            self._live_cp = True
        for c in self.targets():
            setattr(c, key, val)
        self.app.live_update()

    def commit(self, key, val):
        if not getattr(self, "_live_cp", False):
            self.app.checkpoint()
        self._live_cp = False
        for c in self.targets():
            setattr(c, key, val)
        if key == "wheels":
            for cw, name in zip(self.wheels, WHEELS):
                cw.val = list(val.get(name, [0, 0, 0]))
                cw.update()
        self.app.after_edit(audio=False, refresh_props=False)

    def reset_curve(self):
        self.curve.points[self.curve.channel] = [[0, 0], [1, 1]]
        self.curve.update()
        self.commit("curves", self.curve.curves())

    def reset_all(self):
        self.app.checkpoint()
        self._live_cp = True
        for c in self.targets():
            c.curves, c.hsl, c.wheels, c.match = {}, {}, {}, {}
            c.lut, c.lut_amount = "", 0.0
        self._live_cp = False
        self.load(self.clip)
        self.app.after_edit(audio=False, refresh_props=False)


# ================================================================ 速度曲線
class SpeedCurveEditor(QWidget):
    changed = Signal()
    committed = Signal()
    LOG_MIN, LOG_MAX = math.log(0.1), math.log(10)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(220)
        self.points = []
        self.drag = -1

    def _area(self):
        return QRectF(52, 12, self.width() - 64, self.height() - 40)

    def _y(self, v):
        a = self._area()
        k = (math.log(max(0.1, min(10, v))) - self.LOG_MIN) / (self.LOG_MAX - self.LOG_MIN)
        return a.bottom() - k * a.height()

    def _v(self, y):
        a = self._area()
        k = (a.bottom() - y) / a.height()
        return round(math.exp(self.LOG_MIN + max(0, min(1, k)) * (self.LOG_MAX - self.LOG_MIN)), 2)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        a = self._area()
        p.fillRect(a, QColor(theme.C["panel2"]))
        f = p.font()
        f.setPointSize(11)
        p.setFont(f)
        for v in (0.1, 0.5, 1, 2, 5, 10):
            y = self._y(v)
            p.setPen(QPen(QColor(theme.C["gold"] if v == 1 else theme.C["border"]), 1, Qt.SolidLine if v == 1 else Qt.DashLine))
            p.drawLine(QPointF(a.left(), y), QPointF(a.right(), y))
            p.setPen(QColor(theme.C["text2"]))
            p.drawText(QRectF(0, y - 10, 46, 20), Qt.AlignRight | Qt.AlignVCenter, f"{v:g}×")
        p.setPen(QPen(QColor(theme.C["border"]), 1))
        p.drawRect(a)
        p.setPen(QColor(theme.C["text3"]))
        p.drawText(QRectF(a.left(), a.bottom() + 4, a.width(), 20), Qt.AlignLeft, "片段開頭")
        p.drawText(QRectF(a.left(), a.bottom() + 4, a.width(), 20), Qt.AlignRight, "片段結尾")
        if self.points:
            path = QPainterPath()
            for i in range(121):
                u = i / 120
                v = SPEED.speed_at(self.points, u)
                q = QPointF(a.left() + u * a.width(), self._y(v))
                path.moveTo(q) if i == 0 else path.lineTo(q)
            p.setPen(QPen(QColor(theme.C["gold"]), 2.5))
            p.drawPath(path)
            for pt in self.points:
                p.setBrush(QBrush(QColor(theme.C["gold"])))
                p.setPen(QPen(QColor(theme.C["panel"]), 2))
                p.drawEllipse(QPointF(a.left() + pt[0] * a.width(), self._y(pt[1])), 7, 7)
        else:
            p.setPen(QColor(theme.C["text2"]))
            p.drawText(a, Qt.AlignCenter, "固定速度。點一下這裡加點，或從上面選一種曲線。")
        p.end()

    def _hit(self, pos):
        a = self._area()
        for i, pt in enumerate(self.points):
            if (a.left() + pt[0] * a.width() - pos.x()) ** 2 + (self._y(pt[1]) - pos.y()) ** 2 < 14 ** 2:
                return i
        return -1

    def mousePressEvent(self, e):
        pos = e.position()
        a = self._area()
        i = self._hit(pos)
        if e.button() == Qt.RightButton:
            if i >= 0:
                self.points.pop(i)
                if len(self.points) == 1:
                    self.points = []
                self.update()
                self.committed.emit()
            return
        if i < 0:
            if not self.points:
                self.points = [[0.0, 1.0], [1.0, 1.0]]
            u = min(1, max(0, (pos.x() - a.left()) / a.width()))
            self.points.append([round(u, 3), self._v(pos.y())])
            self.points.sort()
            i = self._hit(pos)
            self.changed.emit()
        self.drag = i
        self.update()

    def mouseMoveEvent(self, e):
        if self.drag < 0:
            return
        a = self._area()
        pos = e.position()
        pts = self.points
        u = min(1, max(0, (pos.x() - a.left()) / a.width()))
        if self.drag == 0:
            u = 0.0
        elif self.drag == len(pts) - 1:
            u = 1.0
        else:
            u = min(pts[self.drag + 1][0] - 0.02, max(pts[self.drag - 1][0] + 0.02, u))
        pts[self.drag] = [round(u, 3), self._v(pos.y())]
        self.update()
        self.changed.emit()

    def mouseReleaseEvent(self, e):
        if self.drag >= 0:
            self.drag = -1
            self.committed.emit()

    def wheelEvent(self, e):
        e.ignore()


def _lin(points, u):
    pts = sorted(points)
    if u <= pts[0][0]:
        return pts[0][1]
    for (u0, v0), (u1, v1) in zip(pts, pts[1:]):
        if u <= u1:
            k = (u - u0) / max(1e-6, u1 - u0)
            return math.exp(math.log(v0) * (1 - k) + math.log(v1) * k)
    return pts[-1][1]


class SpeedPanel(QScrollArea):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        self.setWidget(inner)
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(10)
        lab = QLabel("速度曲線")
        lab.setObjectName("h3")
        v.addWidget(lab)
        grid = QVBoxLayout()
        grid.setSpacing(6)
        names = list(SPEED.PRESETS)
        self.preset_btns = {}
        for i in range(0, len(names), 3):
            r = QHBoxLayout()
            r.setSpacing(6)
            for n in names[i:i + 3]:
                b = _btn(n, lambda _=False, n=n: self.apply(n), obj="seg", checkable=True)
                b.setMinimumHeight(40)
                self.preset_btns[n] = b
                r.addWidget(b, 1)
            grid.addLayout(r)
        v.addLayout(grid)
        self.editor = SpeedCurveEditor()
        self.editor.setMinimumHeight(240)
        self.editor.committed.connect(self.commit)
        self.editor.changed.connect(self._info)
        v.addWidget(self.editor)
        self.info = QLabel("")
        self.info.setObjectName("muted")
        self.info.setWordWrap(True)
        v.addWidget(self.info)
        tip = QLabel("拖曳金色的點：往上變快、往下變慢。點線上加點，右鍵刪點。影片內容不變，長度會跟著改。")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        v.addWidget(tip)
        v.addStretch(1)
        self.clip = None

    def load(self, clip):
        self.clip = clip
        if clip is None:
            return
        self.editor.points = [list(p) for p in clip.speed_curve]
        self.editor.update()
        for n, b in self.preset_btns.items():
            b.setChecked(n == (clip.curve_name if clip.speed_curve else "無"))
        self._info()

    def _info(self):
        c = self.clip
        if not c:
            return
        avg = SPEED.curve_avg(self.editor.points) if self.editor.points else 1.0
        dur = c.src_span() / max(0.01, c.speed * avg)
        from mvmaker.core import fmt_time
        self.info.setText(f"原始片段 {fmt_time(c.src_span())} → 時間軸上 {fmt_time(dur)}（平均 {c.speed * avg:.2f} 倍速）")

    def targets(self):
        return [c for cid in self.app.sel if (c := self.app.p.clip(cid)) and c.kind in ("video", "audio")]

    def _ripple(self, c, old):
        """長度變了：後面緊接的片段跟著移，不會疊在一起。"""
        from .model import retime_clip
        nd, c.dur = c.dur, old
        retime_clip(self.app.p, c, nd, scale=True)

    def apply(self, name):
        self.app.checkpoint()
        for c in self.targets():
            old = c.dur
            SPEED.apply_preset(c, name)
            self._ripple(c, old)
        self.load(self.app.primary_clip())
        self.app.after_edit(audio=True, refresh_props=False)

    def commit(self):
        self.app.checkpoint()
        pts = [list(p) for p in self.editor.points]
        for c in self.targets():
            span = c.src_span()
            c.speed_curve = [list(p) for p in pts]
            c.curve_name = "自訂" if pts else "無"
            old = c.dur
            c.dur = round(span / max(0.01, c.speed * (SPEED.curve_avg(pts) if pts else 1.0)), 3)
            self._ripple(c, old)
        for n, b in self.preset_btns.items():
            b.setChecked(False)
        self._info()
        self.app.after_edit(audio=True, refresh_props=False)
