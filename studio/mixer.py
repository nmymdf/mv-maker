"""v5.5（F153）音量表和混音台。

‧ MeterBar：時間軸右邊窄窄的左右聲道音量表，播放時跟著跳（資料＝預覽用的混音檔），點一下打開混音台。
‧ MixerPanel：右邊面板的混音台，一軌一條：音量表、拉桿（滾輪不會改值）、直接打數字、左右、靜、獨；最右邊總音量固定不捲動。
每一軌的音量表＝這一軌自己先算好的大小聲 × 拉桿，所以拉桿一拉表就跟著變；聲音放開滑鼠後重新混好就聽得到。
"""
from __future__ import annotations

import json
import math
import os
import re
import tempfile

import numpy as np
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QRectF
from PySide6.QtGui import QPainter, QColor, QLinearGradient
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QScrollArea,
                               QCheckBox, QSizePolicy)

from mvmaker.ui_table import NoWheelLine
from .model import Project

ENV_HZ = 20                # 音量表每秒幾格
DB_FLOOR = -48.0           # 表的最下面
FADE_LO, FADE_HI = -40.0, 12.0      # 拉桿範圍（最下面＝完全沒聲音）
OK_DB, HOT_DB = -6.0, -1.0           # 綠 → 黃 → 紅
VOICE_WORDS = ("旁白", "配音", "錄音", "人聲", "說話")
SFX_WORDS = ("音效",)


# ---------------------------------------------------------------- 計算
def gain_db(v: float) -> float:
    return FADE_LO if v <= 0.0001 else max(FADE_LO, 20 * math.log10(v))


def db_gain(db: float) -> float:
    return 0.0 if db <= FADE_LO + 0.01 else round(10 ** (db / 20), 4)


def level_db(a) -> float:
    return -99.0 if a <= 1e-5 else 20 * math.log10(float(a))


def fmt_db(db: float) -> str:
    if db <= FADE_LO + 0.01:
        return "沒聲音"
    s = f"{db:+.1f}"
    return "0.0" if s in ("+0.0", "-0.0") else s


def parse_db(text: str):
    """「-6」「+3.5」「3 dB」「沒聲音」→ dB；看不懂或超過範圍回 None。"""
    t = text.strip().lower().replace("db", "").replace("−", "-").replace("－", "-").replace("＋", "+").strip()
    if t in ("沒聲音", "-∞", "∞", "靜音"):
        return FADE_LO
    try:
        v = float(t)
    except ValueError:
        return None
    if not math.isfinite(v) or v > FADE_HI or v < -60:
        return None
    return max(FADE_LO, round(v, 1))


def fmt_pan(p: float) -> str:
    n = int(round(abs(p) * 100))
    return "中" if n == 0 else ("左 " if p < 0 else "右 ") + str(n)


def parse_pan(text: str):
    """「中」「左 30」「右20」「-30」「30」→ -1～1。"""
    t = text.strip().replace("−", "-").replace("－", "-")
    if t in ("中", "中間", "0", ""):
        return 0.0
    m = re.fullmatch(r"(左|右|[-+])?\s*(\d{1,3})\s*%?", t)
    if not m or int(m.group(2)) > 100:
        return None
    v = int(m.group(2)) / 100
    return -v if m.group(1) in ("左", "-") else v


def envelope_of(path: str) -> np.ndarray:
    """wav（16 位元立體聲）→ 每 1/20 秒左右聲道最大值，形狀 (n, 2)，0～1。"""
    import wave
    with wave.open(path, "rb") as w:
        sr, ch = w.getframerate(), w.getnchannels()
        if w.getsampwidth() != 2:
            return np.zeros((0, 2), np.float32)
        step = max(1, sr // ENV_HZ)
        out = []
        while True:                        # 一次讀 20 秒，長影片也不佔記憶體
            raw = w.readframes(step * ENV_HZ * 20)
            if not raw:
                break
            a = np.frombuffer(raw, np.int16).reshape(-1, ch)
            if ch == 1:
                a = np.repeat(a, 2, axis=1)
            n = -(-len(a) // step)
            pad = np.zeros((n * step, 2), np.int32)
            pad[:len(a)] = a[:, :2]
            out.append(np.abs(pad).reshape(n, step, 2).max(axis=1) / 32768.0)
    return np.concatenate(out).astype(np.float32) if out else np.zeros((0, 2), np.float32)


def mixable_tracks(p: Project) -> list:
    """混音台要列的軌道：上面有聲音片段的（影片軌要真的有聲音）；都沒有就列聲音軌。"""
    from .audio import probe
    out = []
    for t in p.tracks:
        if t.kind == "text":
            continue
        for c in p.clips:
            if c.track != t.id or not c.has_audio() or c.freeze:
                continue
            try:
                if c.kind == "video" and not probe(c.path)["has_audio"]:
                    continue
            except Exception:
                continue
            out.append(t)
            break
    return out or [t for t in p.tracks if t.kind == "audio"]


def role_of(t) -> str:
    if any(k in t.name for k in VOICE_WORDS):
        return "voice"
    if any(k in t.name for k in SFX_WORDS):
        return "sfx"
    return "video" if t.kind == "video" else "music"


def track_sig(p: Project, t) -> str:
    """這一軌「自己的聲音」有沒有變（不含拉桿、左右、靜、獨 → 那些直接乘上去，不用重算）。"""
    from .preview import AUDIO_KEYS
    return json.dumps([[str(getattr(c, k, "")) for k in AUDIO_KEYS] for c in p.track_clips(t.id) if c.has_audio()]
                      + [round(p.duration(), 2)], ensure_ascii=False)


def track_envelope(p: Project, tid: str) -> np.ndarray:
    """單獨算這一軌（拉桿 0、不壓縮），給音量表用。"""
    from .audio import render_audio
    q = p.copy()
    q.clips = [c for c in q.clips if c.track == tid]
    total = p.duration()
    for t in q.tracks:
        t.solo = t.muted = t.duck = False
        t.volume, t.pan = 1.0, 0.0
    q.master_volume, q.master_pan = 0.5, 0.0       # 先減半再乘回來：太大聲也量得到（不會被最後的限制器壓掉）
    fd, fp = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        render_audio(q, fp, ["-c:a", "pcm_s16le", "-ar", "22050"], 0.0, max(0.1, total))
        return envelope_of(fp) * 2.0
    finally:
        try:
            os.remove(fp)
        except OSError:
            pass


def loud_db(env: np.ndarray) -> float | None:
    """這一軌平均大概多大聲（只看有聲音的時候）。"""
    if env is None or not len(env):
        return None
    m = env.max(axis=1)
    m = m[m > 0.01]
    return 20 * math.log10(float(np.sqrt(np.mean(m ** 2)))) if len(m) >= 5 else None


def at(env, t: float) -> tuple[float, float]:
    if env is None or not len(env):
        return 0.0, 0.0
    i = int(t * ENV_HZ)
    if not 0 <= i < len(env):
        return 0.0, 0.0
    return float(env[i, 0]), float(env[i, 1])


def pan_gains(pan: float) -> tuple[float, float]:
    return min(1.0, 1.0 - pan), min(1.0, 1.0 + pan)


# ---------------------------------------------------------------- 畫表
def db_y(db: float, h: float) -> float:
    return h * (1 - (max(DB_FLOOR, min(0.0, db)) - DB_FLOOR) / -DB_FLOOR)


def paint_level(p: QPainter, r: QRectF, db: float, hold: float = -99.0):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(15, 16, 19))
    p.drawRoundedRect(r, 2, 2)
    if db > DB_FLOOR:
        g = QLinearGradient(0, r.bottom(), 0, r.top())
        k = lambda d: 1 - db_y(d, 1.0)
        for d, c in ((DB_FLOOR, "#1fb58f"), (OK_DB - 2, "#1fb58f"), (OK_DB, "#d9b13b"), (HOT_DB - 1.5, "#d9b13b"), (HOT_DB, "#e35454")):
            g.setColorAt(min(1.0, k(d)), QColor(c))
        p.setBrush(g)
        y = db_y(db, r.height())
        p.drawRect(QRectF(r.x(), r.y() + y, r.width(), r.height() - y))
    if hold > DB_FLOOR:
        p.setBrush(QColor("#e35454" if hold >= HOT_DB else "#cfd3da"))
        p.drawRect(QRectF(r.x(), r.y() + min(r.height() - 2, db_y(hold, r.height())), r.width(), 2))


class _Decay:
    """表往上馬上跳，往下慢慢掉；最高點停一下。"""

    def __init__(self):
        self.v, self.h, self.t = [-99.0, -99.0], [-99.0, -99.0], [0, 0]

    def feed(self, l, r):
        for i, x in enumerate((level_db(l), level_db(r))):
            self.v[i] = x if x >= self.v[i] else max(x, self.v[i] - 3.0, -99.0)
            if x >= self.h[i]:
                self.h[i], self.t[i] = x, 16
            elif self.t[i] > 0:
                self.t[i] -= 1
            else:
                self.h[i] = max(x, self.h[i] - 2.0)

    def idle(self):
        return max(self.v + self.h) <= DB_FLOOR


class MeterBar(QFrame):
    """時間軸右邊的總音量表。"""

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setObjectName("panel")
        self.setFixedWidth(64)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("總音量（播放時會跳）\n綠＝剛好　黃＝偏大　紅＝快破音\n點一下打開混音台；「檢視」可以關掉")
        self.lv = _Decay()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.app.show_right("props" if self.app.right_mode == "mixer" else "mixer")

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        from .theme import C
        f = p.font()
        f.setPointSizeF(max(8.0, f.pointSizeF() * 0.78))
        p.setFont(f)
        fh = p.fontMetrics().height()
        W, H = self.width(), self.height()
        p.setPen(QColor(C["text2"]))
        p.drawText(QRectF(0, 5, W, fh), Qt.AlignCenter, "音量")
        top, h = fh + 10, H - 2 * fh - 22
        if h < 20:
            return
        for i in range(2):
            paint_level(p, QRectF(8 + i * 13, top, 10, h), self.lv.v[i], self.lv.h[i])
        f2 = p.font()
        f2.setPointSizeF(max(7.0, f.pointSizeF() * 0.8))
        p.setFont(f2)
        th = p.fontMetrics().height()
        p.setPen(QColor(C["text2"]))
        last = -99
        for d in (0, -6, -12, -24, -36, -48):
            y = top + db_y(d, h)
            if y - last < th:
                continue
            last = y
            p.drawText(QRectF(34, min(max(y - th / 2, top - 2), top + h - th + 2), W - 36, th), Qt.AlignLeft | Qt.AlignVCenter, str(d))
        p.setFont(f)
        m = max(self.lv.h)
        p.setPen(QColor("#f07070" if m >= HOT_DB else C["text"]))
        p.drawText(QRectF(0, H - fh - 6, W, fh), Qt.AlignCenter, f"{m:.1f}" if m > DB_FLOOR else "—")


class Fader(QWidget):
    """兩條音量表＋直的拉桿。滾輪不改值；點兩下回到 0。"""
    moved = Signal(float)          # 拉的時候（dB）
    released = Signal()

    def __init__(self, gold=False):
        super().__init__()
        self.db, self.gold = 0.0, gold
        self.lv = _Decay()
        self._drag = None
        self.setMinimumHeight(110)
        self.setMinimumWidth(62)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("上下拉調大小聲；點兩下回到 0；拉到最下面＝沒聲音")

    def wheelEvent(self, e):
        e.ignore()

    def _y(self, db):
        return 10 + (self.height() - 20) * (1 - (max(FADE_LO, min(FADE_HI, db)) - FADE_LO) / (FADE_HI - FADE_LO))

    def _db(self, y):
        k = 1 - (y - 10) / max(1, self.height() - 20)
        db = FADE_LO + max(0.0, min(1.0, k)) * (FADE_HI - FADE_LO)
        return 0.0 if abs(db) < 0.7 else round(db, 1)          # 靠近 0 會吸住

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        y = e.position().y()
        ky = self._y(self.db)
        self._drag = y - ky if abs(y - ky) < 14 else None
        if self._drag is None and e.position().x() < self.width() / 2:
            return                                 # 點在音量表上不要亂跳
        if self._drag is None:
            self._drag = 0.0
            self._set(self._db(y))

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self._set(self._db(e.position().y() - self._drag))

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.released.emit()

    def mouseDoubleClickEvent(self, e):
        self._set(0.0)
        self._drag = None
        self.released.emit()

    def _set(self, db):
        if db != self.db:
            self.db = db
            self.moved.emit(db)
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        from .theme import C
        W, H = self.width(), self.height()
        x0 = max(2.0, W / 2 - 29)
        for i in range(2):
            paint_level(p, QRectF(x0 + i * 12, 10, 9, H - 20), self.lv.v[i], self.lv.h[i])
        cx = x0 + 44
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C["border"]))
        p.drawRoundedRect(QRectF(cx - 2, 10, 4, H - 20), 2, 2)
        z = self._y(0.0)
        p.setBrush(QColor(C["text3"]))
        p.drawRect(QRectF(cx - 9, z - 0.5, 18, 1.5))
        y = self._y(self.db)
        p.setBrush(QColor("#E8B84A" if self.gold else "#20C9B4"))
        p.drawRoundedRect(QRectF(cx - 13, y - 9, 26, 18), 5, 5)
        p.setBrush(QColor(0, 0, 0, 110))
        p.drawRect(QRectF(cx - 8, y - 1, 16, 2))


class NumCell(NoWheelLine):
    """一格輸入：平常像文字，點一下或 Tab 開始輸入，Enter 確定並跳下一格，Esc 取消；打錯標紅不存。"""

    def __init__(self, get, put, tip=""):
        super().__init__()
        self.get, self.put = get, put
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setObjectName("numcell")
        self.setMinimumWidth(40)
        self.setToolTip(tip)
        self.bad = False
        self.nxt = None
        self.show_value()

    def show_value(self):
        if self.hasFocus() or self.bad:
            return
        t = self.get()
        self.setText(t)
        self._style("#f07070" if t.startswith("-") else "")

    def _style(self, col="", bg=""):
        self.setStyleSheet((f"color:{col};" if col else "") + (f"background:{bg};" if bg else ""))

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self._style()
        QTimer.singleShot(0, self.selectAll)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.commit()

    def commit(self) -> bool:
        if self.text().strip() == self.get():
            ok = True
        else:
            ok = self.put(self.text())
        self.bad = not ok
        if ok:
            t = self.get()
            self.setText(t)
            self._style("#f07070" if t.startswith("-") else "")
        else:
            self._style("#FFB0B0", "#4A1B1B")
        return ok

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            if self.commit() and self.nxt is not None:
                self.nxt.setFocus(Qt.TabFocusReason)
            return
        if e.key() == Qt.Key_Escape:
            self.bad = False
            self.setText(self.get())
            self.clearFocus()
            return
        if e.key() in (Qt.Key_Up, Qt.Key_Down):
            return
        super().keyPressEvent(e)


class Strip(QFrame):
    def __init__(self, panel, track=None):
        super().__init__()
        self.panel, self.tid = panel, track.id if track else None
        self.setObjectName("mixmaster" if track is None else "mixstrip")
        self.setFixedWidth(84)
        v = QVBoxLayout(self)
        v.setContentsMargins(5, 6, 5, 6)
        v.setSpacing(5)
        nm = track.name if track else "總音量"
        lab = QLabel()
        lab.setAlignment(Qt.AlignCenter)
        lab.setText(lab.fontMetrics().elidedText(nm, Qt.ElideRight, 74))
        lab.setToolTip(nm)
        col = {"video": "#3a78c9", "voice": "#c98b3a", "sfx": "#8a6fd0"}.get(role_of(track), "#2f9b6b") if track else "#E8B84A"
        lab.setStyleSheet(f"font-weight:bold; border-bottom:3px solid {col}; padding-bottom:3px;")
        self.name = lab
        v.addWidget(lab)
        self.pan = NumCell(self._get_pan, self._put_pan, "聲音偏左或偏右：打「左 30」「右 20」或「中」")
        v.addWidget(self.pan)
        self.fader = Fader(track is None)
        self.fader.moved.connect(self._moved)
        self.fader.released.connect(panel.commit)
        v.addWidget(self.fader, 1)
        self.num = NumCell(self._get_db, self._put_db, "音量（dB）：0＝原本大小，-6＝大約小一半，最大 +12")
        v.addWidget(self.num)
        if track:
            h = QHBoxLayout()
            h.setSpacing(4)
            self.b_mute = self._tog("靜", "這一軌不出聲", "mixmute")
            self.b_solo = self._tog("獨", "只聽這一軌", "mixsolo")
            self.b_mute.clicked.connect(lambda on: panel.set_flag(self.tid, "muted", on))
            self.b_solo.clicked.connect(lambda on: panel.set_flag(self.tid, "solo", on))
            h.addWidget(self.b_mute)
            h.addWidget(self.b_solo)
            v.addLayout(h)
        else:
            self.maxi = QLabel("")
            self.maxi.setAlignment(Qt.AlignCenter)
            self.maxi.setObjectName("muted")
            self.maxi.setToolTip("整支影片最大聲的地方（0 就是滿了）")
            self.maxi.setFixedHeight(30)
            v.addWidget(self.maxi)
        self.sync()

    @staticmethod
    def _tog(t, tip, obj):
        b = QPushButton(t)
        b.setObjectName(obj)
        b.setCheckable(True)
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        b.setFocusPolicy(Qt.NoFocus)
        return b

    @property
    def track(self):
        return self.panel.app.p.track(self.tid) if self.tid else None

    def vol(self):
        t = self.track
        return (t.volume if t else 1.0) if self.tid else self.panel.app.p.master_volume

    def panv(self):
        t = self.track
        return (t.pan if t else 0.0) if self.tid else self.panel.app.p.master_pan

    def _get_db(self):
        return fmt_db(gain_db(self.vol()))

    def _get_pan(self):
        return fmt_pan(self.panv())

    def _write(self, **kw):
        if self.tid:
            t = self.track
            if t is None:
                return
            for k, v in kw.items():
                setattr(t, k, v)
        else:
            for k, v in kw.items():
                setattr(self.panel.app.p, "master_" + k, v)

    def _put_db(self, text):
        db = parse_db(text)
        if db is None:
            return False
        self.panel.begin()
        self._write(volume=db_gain(db))
        self.panel.commit()
        return True

    def _put_pan(self, text):
        v = parse_pan(text)
        if v is None:
            return False
        self.panel.begin()
        self._write(pan=v)
        self.panel.commit()
        return True

    def _moved(self, db):
        self.panel.begin()
        self._write(volume=db_gain(db))
        self.num.bad = False
        self.num.show_value()

    def sync(self):
        self.fader.db = gain_db(self.vol())
        self.fader.update()
        self.num.show_value()
        self.pan.show_value()
        t = self.track
        if t:
            self.b_mute.setChecked(t.muted)
            self.b_solo.setChecked(t.solo)

    def feed(self, l, r):
        idle = self.fader.lv.idle() and l <= 1e-4 and r <= 1e-4
        self.fader.lv.feed(l, r)
        if not idle:
            self.fader.update()


class EnvWorker(QThread):
    one = Signal(str, str, object)        # 軌道, 簽名, 音量

    def __init__(self, p, jobs):
        super().__init__()
        self.p, self.jobs, self.stop = p, jobs, False

    def run(self):
        for tid, sig in self.jobs:
            if self.stop:
                return
            try:
                env = track_envelope(self.p, tid)
            except Exception:
                env = np.zeros((0, 2), np.float32)
            self.one.emit(tid, sig, env)


class MixerPanel(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.strips: list[Strip] = []
        self.envs: dict = {}              # 軌道 → (簽名, 音量)
        self._open = False                # 這次拉動已經存過復原點
        self._want_level = False
        self.worker = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.sc = QScrollArea()
        self.sc.setWidgetResizable(True)
        self.sc.setFrameShape(QFrame.NoFrame)
        self.sc.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.box = QWidget()
        self.bl = QHBoxLayout(self.box)
        self.bl.setContentsMargins(0, 0, 0, 0)
        self.bl.setSpacing(6)
        self.sc.setWidget(self.box)
        row.addWidget(self.sc, 1)
        self.master = Strip(self)
        row.addWidget(self.master)
        w = QWidget()
        w.setLayout(row)
        w.setMinimumHeight(300)
        w.setMaximumHeight(560)
        v.addWidget(w, 5)
        lab = QLabel("一鍵調好")
        lab.setObjectName("h3")
        v.addWidget(lab)
        from .library import CardButton, HelperGrid
        self.quick = [
            CardButton("說話清楚", "mic", lambda: self.preset("voice"), "旁白、說話變大，音樂變小，說話時音樂再自動壓低"),
            CardButton("音樂為主", "note", lambda: self.preset("music"), "音樂原本大小，影片現場聲變小"),
            CardButton("各軌一樣大", "list", lambda: self.preset("level"), "量每一軌有多大聲，調到差不多大"),
            CardButton("全部回到 0", "rotate", lambda: self.preset("zero"), "每一軌和總音量回到原本大小、聲音回到中間")]
        v.addWidget(HelperGrid(self.quick, maxcols=2))
        self.c_duck = QCheckBox("說話時音樂自動變小")
        self.c_duck.clicked.connect(self._duck)
        self.c_lim = QCheckBox("太大聲自動壓住，不破音")
        self.c_lim.clicked.connect(self._limit)
        v.addWidget(self.c_duck)
        v.addWidget(self.c_lim)
        v.addStretch(1)

    # ---- 開關、更新
    def load(self):
        """重新列出軌道（打開混音台、復原、加了軌道）。"""
        ts = mixable_tracks(self.app.p)
        if [s.tid for s in self.strips] != [t.id for t in ts] or \
                [s.name.toolTip() for s in self.strips] != [t.name for t in ts]:
            for s in self.strips:
                s.hide()
                s.deleteLater()
            while self.bl.count():
                self.bl.takeAt(0)
            self.strips = [Strip(self, t) for t in ts]
            for s in self.strips:
                self.bl.addWidget(s)
            self.bl.addStretch(1)
            cells = [c for s in self.strips + [self.master] for c in (s.num,)] + [s.pan for s in self.strips + [self.master]]
            for a, b in zip(cells, cells[1:] + cells[:1]):
                a.nxt = b
        self._fit()
        self.sync()
        self.want_envs()

    def sync(self):
        for s in self.strips + [self.master]:
            s.sync()
        mus = self._music()
        self.c_duck.setEnabled(bool(mus))
        self.c_duck.setChecked(bool(mus) and all(t.duck for t in mus))
        self.c_lim.setChecked(self.app.p.limiter)
        env = self.app.master_env
        m = level_db(env.max()) if env is not None and len(env) else -99.0
        self.master.maxi.setText(f"高 {m:.1f}" if m > -60 else "高 —")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def _fit(self):
        """放得下就每一條一樣寬、剛好排滿；軌道多就固定寬度、左右捲動。"""
        n = len(self.strips) + 1
        w = max(70, min(96, (self.width() - 6 * n) // n))
        for s in self.strips + [self.master]:
            s.setFixedWidth(w)

    def _music(self):
        return [t for t in self.app.p.tracks if t.kind == "audio" and role_of(t) == "music"]

    def want_envs(self):
        """背景算每一軌的音量（只算有變的）。"""
        if self.worker is not None and self.worker.isRunning():
            self.worker.stop = True
            QTimer.singleShot(250, self.want_envs)
            return
        p = self.app.p
        jobs = []
        for s in self.strips:
            t = p.track(s.tid)
            if t is None:
                continue
            sig = track_sig(p, t)
            if self.envs.get(s.tid, ("", None))[0] != sig:
                jobs.append((s.tid, sig))
        if not jobs:
            if self._want_level:
                self._want_level = False
                self.preset("level")
            return
        self.worker = EnvWorker(p.copy(), jobs)
        self.worker.one.connect(self._got_env)
        self.worker.finished.connect(lambda: self._want_level and self.want_envs())
        self.worker.start()

    def _got_env(self, tid, sig, env):
        self.envs[tid] = (sig, env)

    def stop(self):
        if self.worker is not None and self.worker.isRunning():
            self.worker.stop = True
            self.worker.wait(8000)

    def feed(self, t: float, playing: bool, ml: float, mr: float):
        p = self.app.p
        solo = any(x.solo for x in p.tracks)
        for s in self.strips:
            tr = p.track(s.tid)
            l = r = 0.0
            if playing and tr is not None and not tr.muted and (tr.solo or not solo):
                l, r = at(self.envs.get(s.tid, ("", None))[1], t)
                gl, gr = pan_gains(tr.pan)
                l, r = l * tr.volume * gl, r * tr.volume * gr
            s.feed(l, r)
        self.master.feed(ml, mr)

    # ---- 修改（一次拉動＝一個復原）
    def begin(self):
        if not self._open:
            self.app.checkpoint()
            self._open = True

    def commit(self):
        self._open = False
        self.app.after_edit(refresh_props=False)
        self.sync()
        self.app.remix_soon()

    def set_flag(self, tid, key, on):
        t = self.app.p.track(tid)
        if t is None:
            return
        self.begin()
        setattr(t, key, bool(on))
        self.commit()

    def _duck(self, on):
        self.begin()
        for t in self._music():
            t.duck = bool(on)
        self.commit()

    def _limit(self, on):
        self.begin()
        self.app.p.limiter = bool(on)
        self.commit()

    def preset(self, kind):
        p = self.app.p
        ts = [p.track(s.tid) for s in self.strips]
        ts = [t for t in ts if t is not None]
        if not ts:
            self.app.say("時間軸上還沒有聲音", "warn")
            return
        if kind == "level":
            miss = [t for t in ts if self.envs.get(t.id, ("", None))[0] != track_sig(p, t)]
            if miss:
                self._want_level = True
                self.app.say("正在量每一軌有多大聲…")
                self.want_envs()
                return
            loud = {t.id: loud_db(self.envs[t.id][1]) for t in ts}
            if not any(v is not None for v in loud.values()):
                self.app.say("這些軌道都沒有聲音，不用調", "warn")
                return
        self.begin()
        if kind == "zero":
            for t in ts:
                t.volume, t.pan = 1.0, 0.0
            p.master_volume, p.master_pan = 1.0, 0.0
            msg = "全部回到原本大小"
        elif kind == "level":
            for t in ts:
                v = loud[t.id]
                if v is not None:
                    t.volume = db_gain(max(-24.0, min(9.0, round(-14.0 - v, 1))))
            msg = "每一軌調到差不多大聲了"
        else:
            roles = {t.id: role_of(t) for t in ts}
            if kind == "voice":
                talk = "voice" if "voice" in roles.values() else "video"        # 沒有旁白軌：影片裡的說話當主角
                want = {"voice": 3.0, "video": 3.0 if talk == "video" else -9.0, "music": -12.0, "sfx": -9.0}
                for t in self._music():
                    t.duck = True
                msg = "說話變清楚：旁白變大、音樂變小" if talk == "voice" else "說話變清楚：影片的聲音變大、音樂變小"
            else:
                want = {"voice": 0.0, "video": -15.0, "music": 0.0, "sfx": -6.0}
                msg = "音樂為主：影片現場聲變小"
            for t in ts:
                t.volume = db_gain(want[roles[t.id]])
        self.commit()
        self.app.say(msg + "（Ctrl+Z 改回）", "ok")
