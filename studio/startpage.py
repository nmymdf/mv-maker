"""首頁（v6.1，學 Filmora）：左邊選單；中間 1 大 8 小的功能格，每格都在播影片（放進去 → 製作過程 → 完成），
按下去就帶著做（app.start_way）；下面是最近的影片，有縮圖。
示範影片 data/home/*.mp4 + steps.json 由 tools/make_home.py 用自己的引擎算好，隨程式附上。"""
from __future__ import annotations

import json
import os
import threading
import time

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout,
                               QWidget)

from . import theme

FPS = 20
GOLD, TEAL = QColor("#E8B44A"), QColor("#2EC4A6")
# (代號, 名字, 說明（只有大格）, 三個步驟, 滑鼠提示)
CARDS = [
    ("photos", "用照片做影片", "選一個資料夾，配樂、轉場、標題全部自動", ("放照片", "自動剪", "完成"), "選照片的資料夾，電腦幫你做成一支影片"),
    ("mv", "幫一首歌做 MV", "", ("放歌", "對歌詞", "跟著唱"), "選放了歌、歌詞和照片的資料夾，字幕會跟著唱"),
    ("hot", "套流行範本", "", ("挑範本", "放照片", "完成"), "先選幾張照片，馬上看到自己的照片放進範本的樣子"),
    ("photo3d", "照片變立體", "", ("選照片", "看出遠近", "會動了"), "選幾張照片，AI 看出遠近，照片就會動"),
    ("fix", "照片一鍵變漂亮", "", ("修之前", "AI 修圖", "修好了"), "選照片，太暗、偏黃、霧霧的自動修好"),
    ("vertical", "抖音直式短片", "", ("橫的照片", "對準人臉", "卡節拍"), "選照片，做成手機看的直式短片"),
    ("greet", "節日祝福影片", "", ("選節日", "放照片", "傳 LINE"), "選照片，做成節日祝福，傳給親友"),
    ("subs", "說話變字幕", "", ("有人說話", "AI 聽打", "上字幕"), "選一支有人說話的影片，自動打好字幕"),
    ("edit", "自己剪影片", "", ("排順序", "加轉場", "播放"), "選照片影片，幫你排上時間軸，自己慢慢剪"),
]


def home_dir() -> str:
    from .ai_local import data_file
    return os.path.dirname(data_file(os.path.join("home", "steps.json")) or "")


def when_text(ts: float) -> str:
    t, n = time.localtime(ts), time.localtime()
    if t[:3] == n[:3]:
        return time.strftime("今天 %H:%M", t)
    return time.strftime("%m/%d" if t[0] == n[0] else "%Y/%m/%d", t).lstrip("0").replace("/0", "/")


def long_text(d: float) -> str:
    m, s = divmod(int(round(d)), 60)
    return (f"{m} 分 {s} 秒" if s else f"{m} 分") if m else f"{s} 秒"


def recent_list(qs, n=3) -> list:
    """最近的專案 [(名稱, 時間・長度, 路徑)]；檔案不在了、讀不懂的跳過。"""
    out = []
    for p in json.loads(qs.value("recent", "[]") or "[]"):
        try:
            d = json.loads(open(p, encoding="utf-8").read())
            dur = max((c["start"] + c["dur"] for c in d.get("clips", [])), default=0)
            name = d.get("name") or ""
            if name in ("", "未命名專案"):
                name = os.path.splitext(os.path.basename(p))[0]
            out.append((name, f"{when_text(os.path.getmtime(p))}・{long_text(dur)}", p))
        except Exception:
            continue
        if len(out) >= n:
            break
    return out


# ---------------------------------------------------------------- 背景：解影片、縮到剛好大小（不佔畫面的執行緒）
def _cover(im: np.ndarray, w: int, h: int) -> np.ndarray:
    import cv2
    s = max(w / im.shape[1], h / im.shape[0])
    W, H = max(w, round(im.shape[1] * s)), max(h, round(im.shape[0] * s))
    im = cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    x, y = (W - w) // 2, (H - h) // 2
    return im[y:y + h, x:x + w]


def _qimg(im: np.ndarray) -> QImage:
    im = np.ascontiguousarray(im)
    return QImage(im.data, im.shape[1], im.shape[0], im.shape[1] * 3, QImage.Format_BGR888).copy()


def load_reel(path: str) -> list:
    """整支示範影片 → 一格一張 jpg（放記憶體，循環播放不用一直開 ffmpeg；9 支約 40MB）。"""
    from mvmaker.media import run, tool
    out = run([tool("ffmpeg"), "-v", "error", "-i", path, "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4", "-"],
              capture_output=True, stdin=-3, timeout=60).stdout
    if not out:
        return []
    parts = out.split(b"\xff\xd9\xff\xd8")
    n = len(parts)
    return [(b"" if i == 0 else b"\xff\xd8") + x + (b"" if i == n - 1 else b"\xff\xd9") for i, x in enumerate(parts)]


def project_picture(clips) -> np.ndarray | None:
    """影片的代表畫面：第一張讀得到的照片（或影片的一格），BGR。"""
    import cv2
    vis = sorted((c for c in clips if c.kind in ("photo", "video")), key=lambda c: c.start)
    for c in vis[:12]:
        p = c.path or next((m for m in (c.scene_media or []) if m), "")
        if not p or not os.path.exists(p):
            continue
        try:
            if c.kind == "video" and c.path:
                from mvmaker.media import run, tool
                b = run([tool("ffmpeg"), "-v", "error", "-ss", str(max(0.0, c.src_in + min(1.0, c.dur / 2))), "-i", p, "-frames:v", "1",
                         "-vf", "scale=480:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-"], capture_output=True, stdin=-3, timeout=20).stdout
                im = cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR) if b else None
            else:
                from .engine import load_picture
                im = load_picture(p, 480)[:, :, :3][:, :, ::-1]
            if im is not None:
                return np.ascontiguousarray(im)
        except Exception:
            continue
    return None


class Reel(QThread):
    """一條執行緒輪流算 9 格：只算看得到的大小，畫面來不及就跳過，不會越積越慢。"""
    frame = Signal(str, object, float)          # 代號, QImage, 影片第幾秒
    thumb = Signal(str, object)

    def __init__(self):
        super().__init__()
        self.sizes: dict = {}                   # 代號 → (寬, 高)（實際像素）
        self.busy: set = set()                  # 還沒畫出來的格子
        self.want: list = []                    # 要做縮圖的 [(key, 片段或專案路徑)]
        self.on = False
        self._quit = False
        self.wake = threading.Event()
        self.data: dict = {}
        self.t0: dict = {}

    def stop(self):
        self._quit = True
        self.wake.set()
        self.wait(5000)

    def play(self, on: bool):
        self.on = on
        if on:
            self.wake.set()

    def _thumbs(self):
        while self.want and not self._quit:
            key, src = self.want.pop(0)
            try:
                if isinstance(src, str):
                    from .model import Project
                    src = Project.from_json(open(src, encoding="utf-8").read(), os.path.dirname(os.path.abspath(src))).clips
                im = project_picture(src)
                self.thumb.emit(key, _qimg(_cover(im, 480, 270)) if im is not None else None)
            except Exception:
                self.thumb.emit(key, None)

    def run(self):
        import cv2
        d = home_dir()
        todo = [c[0] for c in CARDS]
        while not self._quit:
            self._thumbs()
            if not self.on:
                self.wake.wait(1.0)
                self.wake.clear()
                continue
            t = time.monotonic()
            if todo and self.sizes:             # 一次載一支，先載好的先動
                k = todo.pop(0)
                try:
                    fs = load_reel(os.path.join(d, k + ".mp4"))
                    if fs:
                        self.data[k] = fs
                        self.t0[k] = time.monotonic()
                except Exception:
                    pass
            for k, fs in list(self.data.items()):
                sz = self.sizes.get(k)
                if not sz or k in self.busy or self._quit or not self.on:
                    continue
                i = int((time.monotonic() - self.t0[k]) * FPS) % len(fs)
                try:
                    im = cv2.imdecode(np.frombuffer(fs[i], np.uint8), cv2.IMREAD_COLOR)
                    self.busy.add(k)
                    self.frame.emit(k, _qimg(_cover(im, *sz)), i / FPS)
                except Exception:
                    self.busy.discard(k)
            self.wake.wait(max(0.004, 1 / FPS - (time.monotonic() - t)))
            self.wake.clear()


# ---------------------------------------------------------------- 功能格
class FilmCard(QPushButton):
    def __init__(self, page, key, title, desc, steps, tip):
        super().__init__(page.body)
        self.page, self.key, self.title, self.desc, self.steps = page, key, title, desc, steps
        self.big = bool(desc)
        self.at = page.steps.get(key, {}).get("steps", [0, 1, 2])
        self.t = page.steps.get(key, {}).get("dur", 1.0)
        self.img = QImage(os.path.join(page.dir, key + ".jpg"))       # 影片載好以前先放這一張
        self.frames = 0
        self._top_key = self._top = None
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip(tip)
        self.setAccessibleName(title)
        self.clicked.connect(lambda _=False: page.app.start_way(key))

    def set_frame(self, img, t):
        self.img, self.t = img, t
        self.frames += 1
        self.update()

    def step(self) -> int:
        return max(0, sum(self.t >= a for a in self.at) - 1)

    def paintEvent(self, _e):
        p = QPainter(self)
        W, H, r = self.width(), self.height(), self.devicePixelRatioF()
        p.fillRect(self.rect(), QColor("#101216"))
        if not self.img.isNull():
            iw, ih = self.img.width(), self.img.height()
            if abs(iw - W * r) < 2 and abs(ih - H * r) < 2:
                p.drawImage(QRectF(0, 0, W, H), self.img)
            else:
                p.setRenderHint(QPainter.SmoothPixmapTransform)
                s = max(W / iw, H / ih)
                p.drawImage(QRectF((W - iw * s) / 2, (H - ih * s) / 2, iw * s, ih * s), self.img)
        key = (W, H, r, self.step(), self.underMouse(), theme.C["bg"], self.font().toString())
        if self._top_key != key:                                        # 字、陰影、圓角很少變：畫好一張一直用
            self._top_key, self._top = key, self._overlay(W, H, r)
        p.drawPixmap(0, 0, self._top)
        p.end()
        self.page.reel.busy.discard(self.key)                           # 畫好了，可以算下一格

    def _overlay(self, W, H, r):
        pm = QPixmap(round(W * r), round(H * r))
        pm.setDevicePixelRatio(r)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        f = QFont(self.font())
        base = f.pointSizeF() if f.pointSizeF() > 0 else 13.0
        fs = QFont(f)
        fs.setPointSizeF(base * (1.12 if self.big else 0.96))
        ms = QFontMetrics(fs)
        ft = QFont(f)
        ft.setPointSizeF(base * (2.0 if self.big else 1.28))
        ft.setBold(True)
        mt = QFontMetrics(ft)
        m = 24 if self.big else 14
        ys = H - (20 if self.big else 11)                               # 步驟那一行的底
        yd = ys - ms.height() - 8
        yt = (yd - ms.height() - 6) if self.big else ys - ms.height() - 3
        g = QLinearGradient(0, yt - mt.height() * 1.5, 0, H)
        g.setColorAt(0, QColor(0, 0, 0, 0))
        g.setColorAt(0.5, QColor(0, 0, 0, 165))
        g.setColorAt(1, QColor(0, 0, 0, 225))
        p.fillRect(QRectF(0, yt - mt.height() * 1.5, W, H), g)
        p.setFont(ft)
        p.setPen(QColor(0, 0, 0, 170))
        p.drawText(QPointF(m + 1, yt - mt.descent() + 2), self.title)
        p.setPen(QColor("white"))
        p.drawText(QPointF(m, yt - mt.descent()), self.title)
        p.setFont(fs)
        if self.big:
            p.setPen(QColor(225, 229, 236))
            p.drawText(QPointF(m, yd - ms.descent()), self.desc)
        x, cur = float(m), self.step()
        for i, s in enumerate(self.steps):
            fb = QFont(fs)
            fb.setBold(i == cur)
            p.setFont(fb)
            p.setPen(QColor("#F6C968") if i == cur else QColor(178, 184, 196))
            p.drawText(QPointF(x, ys - ms.descent()), s)
            x += QFontMetrics(fb).horizontalAdvance(s) + 6
            if i < 2:
                p.setFont(fs)
                p.setPen(QColor(140, 146, 158))
                p.drawText(QPointF(x, ys - ms.descent()), "›")
                x += ms.horizontalAdvance("›") + 6
        hot = self.underMouse()
        if self.big:
            fb = QFont(f)
            fb.setPointSizeF(base * 1.2)
            fb.setBold(True)
            mb = QFontMetrics(fb)
            bw, bh = mb.horizontalAdvance("開始做") + 48, mb.height() + 22
            br = QRectF(W - bw - 22, H - bh - 22, bw, bh)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#F6C968") if hot else GOLD)
            p.drawRoundedRect(br, 10, 10)
            p.setPen(QColor("#1B1508"))
            p.setFont(fb)
            p.drawText(br, Qt.AlignCenter, "開始做")
        corner = QPainterPath()                                         # 四個角塗成背景色 = 圓角
        corner.setFillRule(Qt.OddEvenFill)
        corner.addRect(QRectF(-1, -1, W + 2, H + 2))
        corner.addRoundedRect(QRectF(0, 0, W, H), 12, 12)
        p.fillPath(corner, QColor(theme.C["bg"]))
        if self.big or hot:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(GOLD, 4 if hot else 2))
            k = 2 if hot else 1
            p.drawRoundedRect(QRectF(k, k, W - 2 * k, H - 2 * k), 12, 12)
        p.end()
        return pm

    def enterEvent(self, e):
        super().enterEvent(e)
        self.update()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self.update()


class RecentCard(QPushButton):
    """最近的影片：左邊縮圖、右邊名字和長度。path=None 是現在開著的；"?" 是開啟其他專案。"""

    def __init__(self, page, name, sub, path, parent):
        super().__init__(parent)
        self.page, self.name, self.sub, self.path = page, name, sub, path
        self.img = None
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip(name if path in (None, "?") else f"{name}\n{path}")
        self.setAccessibleName(name)
        self.clicked.connect(lambda _=False: page.app.start_continue(path))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        W, H = self.width(), self.height()
        path = QPainterPath()
        path.addRoundedRect(QRectF(0.5, 0.5, W - 1, H - 1), 10, 10)
        p.fillPath(path, QColor(theme.C["panel3" if self.underMouse() else "panel2"]))
        f = QFont(self.font())
        fb = QFont(f)
        fb.setBold(True)
        if self.path == "?":
            p.setFont(fb)
            p.setPen(QColor(theme.C["text"]))
            p.drawText(self.rect(), Qt.AlignCenter, self.name)
        else:
            tw = min(int(H * 16 / 9), int(max(W * 0.3, min(W * 0.46, W - 28 - QFontMetrics(f).horizontalAdvance(self.sub)))))
            p.save()
            p.setClipPath(path)
            r = QRectF(0, 0, tw, H)
            p.fillRect(r, QColor("#2A3140"))
            if self.img is not None and not self.img.isNull():
                s = max(tw / self.img.width(), H / self.img.height())
                w, h = self.img.width() * s, self.img.height() * s
                p.setClipRect(r, Qt.IntersectClip)
                p.drawImage(QRectF((tw - w) / 2, (H - h) / 2, w, h), self.img)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 60))
                a = H * 0.16
                p.drawPolygon(QPolygonF([QPointF(tw / 2 - a * .7, H / 2 - a), QPointF(tw / 2 + a, H / 2), QPointF(tw / 2 - a * .7, H / 2 + a)]))
            p.restore()
            m, m2 = QFontMetrics(fb), QFontMetrics(f)
            w = W - tw - 24
            y = (H - m.height() - m2.height() - 4) / 2
            p.setFont(fb)
            p.setPen(QColor(theme.C["text"]))
            p.drawText(QPointF(tw + 12, y + m.ascent()), m.elidedText(self.name, Qt.ElideRight, w))
            p.setFont(f)
            p.setPen(QColor(theme.C["text2"]))
            p.drawText(QPointF(tw + 12, y + m.height() + 4 + m2.ascent()), m2.elidedText(self.sub, Qt.ElideRight, w))
        p.setPen(QPen(GOLD if self.underMouse() else QColor(theme.C["border"]), 2 if self.underMouse() else 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)

    def enterEvent(self, e):
        super().enterEvent(e)
        self.update()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self.update()


class NavButton(QPushButton):
    def __init__(self, icon, text, fn):
        super().__init__(text)
        self.icon_name = icon
        self.setObjectName("homenav")
        self.setCheckable(icon in ("home", "film"))
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.clicked.connect(lambda _=False: fn())

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(TEAL if self.isChecked() else QColor(theme.C["text2"]), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        s = 22 / 24
        p.translate(14, (self.height() - 22) / 2)
        p.scale(s, s)
        L = lambda *q: p.drawPolyline(QPolygonF([QPointF(*a) for a in q]))
        n = self.icon_name
        if n == "home":
            L((3, 11), (12, 3), (21, 11), (21, 21), (15, 21), (15, 14), (9, 14), (9, 21), (3, 21), (3, 11))
        elif n == "film":
            p.drawRoundedRect(QRectF(2, 4, 20, 16), 2, 2)
            L((10, 8.5), (15.5, 12), (10, 15.5), (10, 8.5))
        elif n == "tpl":
            p.drawRoundedRect(QRectF(3, 3, 8, 18), 1, 1)
            p.drawRoundedRect(QRectF(14, 3, 7, 8), 1, 1)
            p.drawRoundedRect(QRectF(14, 14, 7, 7), 1, 1)
        elif n == "bulb":
            p.drawEllipse(QRectF(6, 2, 12, 12))
            L((9.5, 14), (9.5, 17.5), (14.5, 17.5), (14.5, 14))
            L((10.5, 21), (13.5, 21))
        else:
            L((12, 6), (10, 4), (3, 4), (3, 19), (10, 19), (12, 21), (14, 19), (21, 19), (21, 4), (14, 4), (12, 6), (12, 21))


class StartPage(QFrame):
    GAP = 14

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setObjectName("homepage")
        self.dir = home_dir()
        try:
            self.steps = json.load(open(os.path.join(self.dir, "steps.json"), encoding="utf-8"))
        except Exception:
            self.steps = {}
        self.reel = Reel()
        self.reel.frame.connect(self._frame)
        self.reel.thumb.connect(self._thumb)
        o = QHBoxLayout(self)
        o.setContentsMargins(0, 0, 0, 0)
        o.setSpacing(0)
        side = QFrame()
        side.setObjectName("homeside")
        sv = QVBoxLayout(side)
        sv.setContentsMargins(12, 14, 12, 14)
        sv.setSpacing(6)
        new = QPushButton("＋ 新影片")
        new.setObjectName("homenew")
        new.setCursor(Qt.PointingHandCursor)
        new.setFocusPolicy(Qt.NoFocus)
        new.setToolTip("開一支空白的，直接進剪輯畫面")
        new.clicked.connect(lambda _=False: app.start_way("blank"))
        sv.addWidget(new)
        sv.addSpacing(8)
        self.nav = {}
        for k, icon, text, fn in (("home", "home", "首頁", lambda: self.show_view(0)), ("films", "film", "我的影片", lambda: self.show_view(1)),
                                  ("tpl", "tpl", "全部範本", lambda: app.start_way("templates")), ("tips", "bulb", "學技巧", lambda: app.start_way("tips")),
                                  ("book", "book", "說明書", lambda: app.show_help())):
            b = self.nav[k] = NavButton(icon, text, fn)
            sv.addWidget(b)
        sv.addStretch(1)
        side.setFixedWidth(max(170, side.fontMetrics().horizontalAdvance("＋ 新影片　　") + 70))
        o.addWidget(side)
        self.views = QStackedWidget()
        o.addWidget(self.views, 1)
        # 首頁
        self.sc = QScrollArea()
        self.sc.setFrameShape(QFrame.NoFrame)
        self.sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.sc.setWidget(self.body)
        self.sc.viewport().installEventFilter(self)
        self.cards = {c[0]: FilmCard(self, *c) for c in CARDS}
        self.lab = QLabel("繼續上次的", self.body)
        self.lab.setObjectName("h1")
        self.more = QPushButton("看全部 ›", self.body)
        self.more.setObjectName("homelink")
        self.more.setCursor(Qt.PointingHandCursor)
        self.more.setFocusPolicy(Qt.NoFocus)
        self.more.clicked.connect(lambda _=False: self.show_view(1))
        self.views.addWidget(self.sc)
        # 我的影片
        self.sc2 = QScrollArea()
        self.sc2.setFrameShape(QFrame.NoFrame)
        self.sc2.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body2 = QWidget()
        self.sc2.setWidget(self.body2)
        self.sc2.viewport().installEventFilter(self)
        self.lab2 = QLabel("我的影片", self.body2)
        self.lab2.setObjectName("h1")
        self.views.addWidget(self.sc2)
        self.recents, self.rows, self.all_rows, self.pics = [], [], [], {}
        self.watch = QTimer(self, interval=400, timeout=self._watch)
        self.show_view(0)

    # ---------------------------------------------------------------- 播放
    def _watch(self):
        """看得到首頁才算畫面；縮小到工作列、換到別頁就停。"""
        self.reel.play(self.isVisible() and self.views.currentIndex() == 0 and not self.window().isMinimized())

    def showEvent(self, e):
        super().showEvent(e)
        if not self.reel.isRunning() and not self.reel._quit:
            self.reel.start(QThread.LowPriority)
        self.watch.start()
        QTimer.singleShot(0, self.arrange)
        QTimer.singleShot(0, self._watch)

    def hideEvent(self, e):
        super().hideEvent(e)
        self.watch.stop()
        self.reel.play(False)

    def shutdown(self):
        self.watch.stop()
        self.reel.stop()

    def _frame(self, k, img, t):
        c = self.cards[k]
        c.set_frame(img, t)
        if c.visibleRegion().isEmpty():                     # 捲到看不到：不會重畫，這裡就放行
            self.reel.busy.discard(k)

    def _thumb(self, key, img):
        self.pics[key] = img
        for r in self.rows + self.all_rows:
            if r.property("key") == key:
                r.img = img
                r.update()

    # ---------------------------------------------------------------- 版面（自己算，永遠對齊、填滿）
    def eventFilter(self, obj, e):
        if e.type() == QEvent.Resize:
            QTimer.singleShot(0, self.arrange)
        return super().eventFilter(obj, e)

    def arrange(self):
        g, m = self.GAP, 16
        fh = self.fontMetrics().height()
        W, H = self.sc.viewport().width(), self.sc.viewport().height()
        rh, lh = int(fh * 3.5), int(fh * 1.9)
        cw = (W - 2 * m - 3 * g) / 4
        ch = max(fh * 6.2, min((H - 2 * m - 2 * g - lh - rh) / 3, cw * 0.72))
        X = lambda c: round(m + c * (cw + g))
        Y = lambda r: round(m + r * (ch + g))
        def place(k, c, r, n=1):
            self.cards[k].setGeometry(X(c), Y(r), X(c + n) - g - X(c), Y(r + n) - g - Y(r))
        place(CARDS[0][0], 0, 0, 2)
        for (k, *_), (c, r) in zip(CARDS[1:], ((2, 0), (3, 0), (2, 1), (3, 1), (0, 2), (1, 2), (2, 2), (3, 2))):
            place(k, c, r)
        y = Y(3) - g
        self.lab.setGeometry(X(0), y, W // 2, lh)
        s = self.more.sizeHint()
        self.more.setGeometry(X(4) - g - s.width(), y + (lh - s.height()) // 2, s.width(), s.height())
        for i, r in enumerate(self.rows):
            r.setGeometry(X(i), y + lh, X(i + 1) - g - X(i), rh)
        self.body.resize(W, max(H, y + lh + rh + m))
        d = self.devicePixelRatioF()
        self.reel.sizes = {k: (max(2, round(c.width() * d)), max(2, round(c.height() * d))) for k, c in self.cards.items()}
        # 我的影片：一排三個
        W, H = self.sc2.viewport().width(), self.sc2.viewport().height()
        cw, rh = (W - 2 * m - 2 * g) / 3, int(fh * 4.4)
        self.lab2.setGeometry(m, 10, W - 2 * m, lh)
        for i, r in enumerate(self.all_rows):
            r.setGeometry(round(m + i % 3 * (cw + g)), 14 + lh + i // 3 * (rh + g), int(cw), rh)
        self.body2.resize(W, max(H, 14 + lh + ((len(self.all_rows) + 2) // 3) * (rh + g) + m))

    def show_view(self, i):
        self.views.setCurrentIndex(i)
        self.nav["home"].setChecked(i == 0)
        self.nav["films"].setChecked(i == 1)
        QTimer.singleShot(0, self.arrange)
        self._watch()

    # ---------------------------------------------------------------- 最近的影片
    def load(self):
        for r in self.rows + self.all_rows:
            r.hide()
            r.deleteLater()
        self.rows, self.all_rows = [], []
        a = self.app
        rec = []
        cur = a.p.path
        if a.p.clips:                                        # 現在開著的（自動存檔裡的）放第一個
            nm = a.p.name if a.p.name not in ("", "未命名專案") else "剛才的影片"
            try:
                ts = os.path.getmtime(a.autosave_path())
            except OSError:
                ts = time.time()
            rec.append((nm, f"{when_text(ts)}・{long_text(a.p.duration())}", None))
        same = os.path.normcase(os.path.abspath(cur)) if cur and rec else ""
        rec += [r for r in recent_list(a.qs, 12) if os.path.normcase(os.path.abspath(r[2])) != same]
        self.recents = rec[:3]
        want = []
        for lst, body, items in ((self.rows, self.body, rec[:3]), (self.all_rows, self.body2, rec)):
            for n, s, p in items + [("開啟其他專案…", "", "?")]:
                r = RecentCard(self, n, s, p, body)
                if p != "?":
                    key = p or "*now"
                    try:
                        key += f"|{os.path.getmtime(p)}" if p else f"|{a.p_rev}"
                    except OSError:
                        pass
                    r.setProperty("key", key)
                    if key in self.pics:
                        r.img = self.pics[key]
                    elif key not in [w[0] for w in want]:
                        want.append((key, p if p else list(a.p.clips)))
                r.show()
                lst.append(r)
        self.lab.setText("繼續上次的" if rec else "以前的專案")
        self.more.setVisible(len(rec) > 3)
        self.reel.want += want
        self.reel.wake.set()
        self.show_view(0)
        self.arrange()
