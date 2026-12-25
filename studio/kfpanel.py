"""右邊「關鍵影格」分頁（v3.5.1，照爸爸看過的示意圖）。

上：這個片段的小時間軸，四列（大小、位置、旋轉、透明），◆ 是關鍵影格，紅線是播放位置；
    點 ◆ 跳到那個時間，左右拖 ◆ 改時間。
中：Excel 式關鍵影格表（勾選｜時間｜大小｜左右｜上下｜旋轉｜透明｜快慢），最下面空白列打時間就新增。
下：快慢曲線預覽 + 快慢按鈕（套用到勾選的列；沒勾就套用全部）、在播放位置加一個、勾選的刪除、一鍵動作。
"""
from __future__ import annotations

import random

from PySide6.QtCore import Qt, QRectF, QPointF, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QPainterPath, QFont
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QMenu

from mvmaker.ui_table import ExcelTable, Col
from .model import EASES, interp_keyframes, _ease

GOLD = QColor(232, 184, 74)
ROWS = [("大小", ("scale",)), ("位置", ("x", "y")), ("旋轉", ("rotation",)), ("透明", ("opacity",))]
EASE_BTNS = [("慢進慢出", "慢進慢出"), ("直線", "線性"), ("彈跳", "彈跳"), ("衝過頭", "衝過頭再回來"),
             ("慢慢停", "慢慢停下")]
ACTIONS = ["推近", "拉遠", "甩入左", "甩入右", "彈出", "旋轉推近", "左飄", "右飄", "呼吸", "衝擊推近"]


def _changes(kfs, keys):
    """這一列（例如「位置」）在哪些關鍵影格有變化：前後值不同就算。"""
    out = []
    for i, k in enumerate(kfs):
        prev = kfs[i - 1] if i else None
        nxt = kfs[i + 1] if i + 1 < len(kfs) else None
        diff = any((prev is not None and abs(k.get(a, 0) - prev.get(a, 0)) > 1e-4) or
                   (nxt is not None and abs(k.get(a, 0) - nxt.get(a, 0)) > 1e-4) for a in keys)
        if diff:
            out.append(i)
    return out


class KfLane(QWidget):
    """片段的小時間軸：◆ 點一下跳過去、左右拖改時間。"""
    seek = Signal(float)
    moved = Signal(int, float)          # 第幾個關鍵影格、新的時間

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.setMinimumHeight(116)
        self.setMouseTracking(True)
        self._drag = None
        self.setToolTip("◆ 是關鍵影格：點一下跳到那個時間；按住左右拖可以改時間。點空白的地方移動播放位置。")

    def _geo(self):
        lab = 58                        # 左邊字的寬度（◆ 從這裡往右畫，留一點空才不會壓到字）
        return lab, self.width() - lab - 12, 22

    def t2x(self, t):
        lab, w, _ = self._geo()
        d = max(0.05, self.panel.clip.dur if self.panel.clip else 1)
        return lab + w * max(0.0, min(1.0, t / d))

    def x2t(self, x):
        lab, w, _ = self._geo()
        d = max(0.05, self.panel.clip.dur if self.panel.clip else 1)
        return max(0.0, min(d, (x - lab) / max(1, w) * d))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.panel.clip
        lab, w, rh = self._geo()
        pal = self.palette()
        txt = pal.color(pal.ColorRole.Text)
        bg = pal.color(pal.ColorRole.Base)
        p.fillRect(QRectF(lab - 8, 2, w + 16, rh * len(ROWS) + 6), bg.darker(115) if bg.lightness() > 128 else bg.lighter(120))
        f = QFont(self.font())
        f.setPointSizeF(max(10.0, f.pointSizeF() * 0.9))
        p.setFont(f)
        kfs = sorted(c.keyframes, key=lambda k: k["t"]) if c else []
        for ri, (name, keys) in enumerate(ROWS):
            y = 4 + ri * rh + rh / 2
            p.setPen(txt)
            p.drawText(QRectF(0, y - rh / 2, lab - 14, rh), Qt.AlignRight | Qt.AlignVCenter, name)
            p.setPen(QPen(QColor(128, 128, 128, 90), 1))
            p.drawLine(QPointF(lab, y), QPointF(lab + w, y))
            for i in _changes(kfs, keys):
                x = self.t2x(kfs[i]["t"])
                sz = 6.5
                path = QPainterPath()
                path.moveTo(x, y - sz)
                path.lineTo(x + sz, y)
                path.lineTo(x, y + sz)
                path.lineTo(x - sz, y)
                path.closeSubpath()
                p.fillPath(path, GOLD if i not in self.panel.checked() else QColor(255, 120, 60))
        # 播放位置
        if c:
            lt = self.panel.app.playhead - c.start
            if 0 <= lt <= c.dur:
                x = self.t2x(lt)
                p.setPen(QPen(QColor(255, 77, 77), 2))
                p.drawLine(QPointF(x, 0), QPointF(x, 4 + rh * len(ROWS) + 4))
        p.setPen(QColor(150, 150, 150))
        y0 = 4 + rh * len(ROWS) + 8
        msg = (f"這個片段 {c.dur:.1f} 秒・{len(kfs)} 個關鍵影格" if c else "先在時間軸點一個片段") if c is not None else ""
        p.drawText(QRectF(lab, y0, w, 20), Qt.AlignLeft | Qt.AlignVCenter, msg)

    def _hit(self, pos):
        c = self.panel.clip
        if not c:
            return None
        kfs = sorted(c.keyframes, key=lambda k: k["t"])
        best, bd = None, 9.0
        for i, k in enumerate(kfs):
            d = abs(self.t2x(k["t"]) - pos.x())
            if d < bd:
                best, bd = i, d
        return best

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton or not self.panel.clip:
            return
        i = self._hit(e.position())
        if i is not None:
            self._drag = (i, e.position().x(), False)
            self.panel.app.checkpoint()
        else:
            self.seek.emit(self.x2t(e.position().x()))

    def mouseMoveEvent(self, e):
        if self._drag:
            i, x0, moved = self._drag
            if moved or abs(e.position().x() - x0) > 4:
                self._drag = (i, x0, True)
                self.moved.emit(i, self.x2t(e.position().x()))
        else:
            self.setCursor(Qt.SizeHorCursor if self._hit(e.position()) is not None else Qt.ArrowCursor)

    def mouseReleaseEvent(self, e):
        if self._drag:
            i, _, moved = self._drag
            self._drag = None
            if not moved:
                kfs = sorted(self.panel.clip.keyframes, key=lambda k: k["t"])
                self.seek.emit(kfs[i]["t"])
            else:
                self.panel.after_change(refresh_lane_only=False)


class EaseCurve(QWidget):
    def __init__(self):
        super().__init__()
        self.kind = "慢進慢出"
        self.setFixedSize(96, 56)

    def set_kind(self, k):
        self.kind = k
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        p.fillRect(r, QColor(128, 128, 128, 40))
        path = QPainterPath()
        for i in range(41):
            f = i / 40
            v = _ease(f, self.kind)
            x = r.left() + 6 + (r.width() - 12) * f
            y = r.bottom() - 8 - (r.height() - 16) * v
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        p.setPen(QPen(GOLD, 2.5))
        p.drawPath(path)


class KfTable(ExcelTable):
    COLS = [Col("chk", "", "check", 30), Col("t", "時間", "seconds", 62, right=True),
            Col("scale", "大小", "number", 62, right=True), Col("x", "左右", "number", 52, right=True),
            Col("y", "上下", "number", 52, right=True), Col("rotation", "旋轉", "number", 52, right=True),
            Col("opacity", "透明", "number", 58, right=True), Col("ease", "快慢", "combo", 96, EASES, stretch=True)]

    def __init__(self, panel):
        super().__init__(self.COLS, blank_row=True, row_height=40)
        self.panel = panel
        self._chk = set()

    def kfs(self):
        c = self.panel.clip
        return sorted(c.keyframes, key=lambda k: k["t"]) if c else []

    def row_count(self):
        return len(self.kfs())

    def cell_text(self, r, key):
        k = self.kfs()[r]
        c = self.panel.clip
        if key == "t":
            return f"{k['t']:.2f}"
        if key == "ease":
            return k.get("ease", "慢進慢出")
        v = k.get(key, getattr(c, key))
        if key in ("scale", "opacity"):
            return f"{v * 100:.0f}%"
        if key in ("x", "y"):
            return f"{v * 100:.0f}"
        if key == "rotation":
            return f"{v:.0f}°"
        return str(v)

    def cell_check(self, r, key):
        return r in self._chk

    def set_check(self, r, key, v):
        if v:
            self._chk.add(r)
        else:
            self._chk.discard(r)
        self.panel.lane.update()

    def editable(self, r, col):
        return col.kind in ("seconds", "number", "combo")

    def set_value(self, r, key, text):
        c = self.panel.clip
        if not c:
            return False
        t = text.replace("%", "").replace("°", "").replace("秒", "").strip()
        kfs = self.kfs()
        if r >= len(kfs):                       # 空白列：打時間就新增一個
            if key != "t":
                return False
            try:
                tv = float(t)
            except ValueError:
                return False
            if not 0 <= tv <= c.dur:
                return False
            self.panel.add_at(tv)
            return True
        k = kfs[r]
        try:
            if key == "ease":
                if text not in EASES:
                    return False
                v = text
            elif key == "t":
                v = float(t)
                if not 0 <= v <= c.dur:
                    return False
            else:
                v = float(t)
                if key in ("scale", "opacity"):
                    v /= 100
                    if key == "opacity" and not 0 <= v <= 1:
                        return False
                    if key == "scale" and not 0.01 <= v <= 10:
                        return False
                elif key in ("x", "y"):
                    v /= 100
        except ValueError:
            return False
        self.panel.app.checkpoint()
        k[key] = round(v, 4) if isinstance(v, float) else v
        c.keyframes = sorted(kfs, key=lambda kk: kk["t"])
        self.panel.after_change()
        return True


class KeyframePanel(QWidget):
    def __init__(self, app, tbtn):
        super().__init__()
        self.app = app
        self.clip = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.lane = KfLane(self)
        self.lane.seek.connect(self._seek)
        self.lane.moved.connect(self._move)
        v.addWidget(self.lane)
        self.table = KfTable(self)
        self.table.setMinimumHeight(120)
        self.table.checked_changed.connect(self.lane.update)
        v.addWidget(self.table, 1)
        er = QHBoxLayout()
        er.setSpacing(6)
        self.curve = EaseCurve()
        er.addWidget(self.curve)
        eg = QGridLayout()
        eg.setSpacing(4)
        for i, (lab, kind) in enumerate(EASE_BTNS):
            b = tbtn(lab, lambda kind=kind: self.set_ease(kind), "勾選的關鍵影格改成這種快慢（沒勾就全部）", obj="")
            b.enterEvent = (lambda ev, kind=kind: self.curve.set_kind(kind))
            eg.addWidget(b, i // 3, i % 3)
        er.addLayout(eg, 1)
        v.addLayout(er)
        bg = QGridLayout()
        bg.setSpacing(4)
        bg.addWidget(tbtn("◆ 在播放位置加一個", self.add_here, "記住現在的位置、大小、旋轉、透明度", obj="gold"), 0, 0)
        bg.addWidget(tbtn("勾選的刪除", self.delete_checked, "刪除勾選的關鍵影格（會先問）", obj=""), 0, 1)
        self.b_act = tbtn("一鍵動作 ▾", self.action_menu, "整個片段套一種鏡頭動作：推近、拉遠、甩入、彈出…", obj="")
        bg.addWidget(self.b_act, 1, 0, 1, 2)
        v.addLayout(bg)
        self.hint = QLabel("")
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        v.addWidget(self.hint)

    # ---- 載入／更新
    def load(self, c):
        new = c if c is not None and c.is_visual() else None
        if new is None or self.clip is None or new.id != self.clip.id:
            self.table._chk = set()            # 換片段才清掉勾選
        else:
            n = len(new.keyframes)
            self.table._chk = {i for i in self.table._chk if i < n}
        self.clip = new
        self.table.refresh()
        self.lane.update()
        self.hint.setText("" if self.clip else "先在時間軸點一個畫面片段（影片、照片、文字、貼圖）")
        if self.clip and not self.clip.keyframes:
            self.hint.setText("還沒有關鍵影格：把播放位置移到要開始動的地方，按「◆ 在播放位置加一個」；"
                              "再移到別的時間、在畫面上拖或改表格數字，再加一個，就會動起來。")

    def checked(self):
        return self.table._chk

    def after_change(self, refresh_lane_only=False):
        self.lane.update()
        if not refresh_lane_only:
            self.table.refresh()
        self.app.after_edit(audio=False)

    def refresh_playhead(self):
        self.lane.update()

    # ---- 動作
    def _seek(self, lt):
        if self.clip:
            self.app.set_playhead(self.clip.start + lt)
            self.lane.update()

    def _move(self, i, t):
        kfs = sorted(self.clip.keyframes, key=lambda k: k["t"])
        if 0 <= i < len(kfs):
            kfs[i]["t"] = round(t, 3)
            self.clip.keyframes = kfs
            self.lane.update()
            self.app.after_edit(audio=False)

    def add_at(self, lt):
        c = self.clip
        self.app.checkpoint()
        cur = interp_keyframes(c, lt)
        kf = [k for k in c.keyframes if abs(k["t"] - lt) > 0.05]
        if not c.keyframes and lt > 0.05:
            kf.append(dict(t=0.0, **{k: getattr(c, k) for k in ("x", "y", "scale", "rotation", "opacity")}))
        kf.append(dict(t=round(lt, 3), ease="慢進慢出", **cur))
        c.keyframes = sorted(kf, key=lambda k: k["t"])
        self.after_change()

    def add_here(self):
        if not self.clip:
            self.app.say("先在時間軸點一個畫面片段", "warn")
            return
        lt = self.app.playhead - self.clip.start
        if not 0 <= lt <= self.clip.dur:
            self.app.say("播放位置要在這個片段上（紅線要在小時間軸裡面）", "warn")
            return
        self.add_at(lt)

    def delete_checked(self):
        rows = sorted(self.table._chk)
        if not self.clip or not rows:
            self.app.say("先在表格左邊勾選要刪除的關鍵影格", "warn")
            return
        if not self.app.confirm(f"刪除勾選的 {len(rows)} 個關鍵影格？"):
            return
        self.app.checkpoint()
        kfs = sorted(self.clip.keyframes, key=lambda k: k["t"])
        self.clip.keyframes = [k for i, k in enumerate(kfs) if i not in rows]
        self.table._chk = set()
        self.after_change()

    def set_ease(self, kind):
        self.curve.set_kind(kind)
        if not self.clip or not self.clip.keyframes:
            return
        self.app.checkpoint()
        kfs = sorted(self.clip.keyframes, key=lambda k: k["t"])
        rows = self.table._chk or set(range(len(kfs)))
        for i in rows:
            if i < len(kfs):
                kfs[i]["ease"] = kind
                kfs[i].pop("part", None)
        self.clip.keyframes = kfs
        self.after_change()
        self.app.say(f"{len(rows)} 個關鍵影格改成「{kind}」", "ok")

    def action_menu(self):
        m = QMenu(self)
        for a in ACTIONS:
            m.addAction(a, lambda a=a: self.apply_action(a))
        m.exec(self.b_act.mapToGlobal(self.b_act.rect().bottomLeft()))

    def apply_action(self, name):
        if not self.clip:
            self.app.say("先在時間軸點一個畫面片段", "warn")
            return
        from .tpl2 import move_keys
        ks = move_keys(name, self.clip.dur, random.Random(1))
        if not ks:
            return
        if self.clip.keyframes and not self.app.confirm("這個片段已經有關鍵影格，要換成「" + name + "」嗎？"):
            return
        self.app.checkpoint()
        base = {k: getattr(self.clip, k) for k in ("x", "y", "scale", "rotation", "opacity")}
        self.clip.keyframes = [dict(base, **k) for k in ks]
        self.after_change()
        self.app.say(f"套用「{name}」：{len(ks)} 個關鍵影格，可以在表格裡再改", "ok")
