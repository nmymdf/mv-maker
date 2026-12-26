"""左邊的縮圖格子 + 中間的示範播放。

‧ 每一格是用真正的合成引擎算的一張代表畫面（背景執行緒算，存在快取，下次打開馬上有）；
  滑鼠移到格子上才播放小動畫（v5.3，像 Filmora：不動的時候安靜、排得緊、每格照片不同）。
‧ 點一下：中間大畫面播放示範；雙擊或按「套用」：套用 / 加入；也可以直接拖到時間軸（拖到片段上就套用到那個片段）。
"""
from __future__ import annotations

import threading
import time
import traceback
from collections import OrderedDict

import cv2
import numpy as np
from PySide6.QtCore import Qt, QThread, Signal, QSize, QTimer, QMimeData, QByteArray, QRect, QRectF
from PySide6.QtGui import QIcon, QPixmap, QDrag, QImage, QPainter, QColor, QFont, QPainterPath, QPen
from PySide6.QtWidgets import (QListWidget, QListWidgetItem, QAbstractItemView, QWidget, QVBoxLayout, QHBoxLayout,
                               QLabel, QPushButton, QSizePolicy, QFrame, QStyledItemDelegate, QStyle)

from .jobs import np_qimage

MIME = "application/x-av-fx"
THUMB = QSize(132, 74)          # 拖曳時的小圖大小
STORE = QSize(240, 135)         # 縮圖實際存的大小（介面放大 150% 也清楚）
CELL_MIN = 98                   # 一格最窄多寬 → 決定一排放幾張（v5.3：排緊）
CELL_MAX = 168
NF = 10                       # 縮圖動畫幾張
DEMO_W, DEMO_H, DEMO_NF = 640, 360, 48
DEMO_FPS = 12                 # 示範用真實速度播放


class StripWorker(QThread):
    """背景算動畫：縮圖（小、10 張）和示範（大、48 張，一張一張送出去，邊算邊播）。"""
    still_ready = Signal(str, str, object)          # kind, name, QImage 或 None（格子平常顯示的那一張）
    strip_ready = Signal(str, str, object)          # kind, name, [QImage]（滑鼠移上去才算）
    demo_frame = Signal(int, str, str, int, int, object)   # 要求編號, kind, name, 第幾張, 共幾張, QImage

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cv = threading.Condition()
        self._pending: dict = {}      # (kind,name) -> 優先序（越大越先）
        self._demo = None             # (編號, kind, name)
        self._seq = 0
        self._stop = False
        self._demo_id = 0
        self.paused = False           # 輸出影片時暫停（把電腦讓給輸出）

    def want(self, kind, name, prio=0, strip=False):
        with self._cv:
            self._seq += 1
            self._pending[("strip" if strip else "still", kind, name)] = self._seq + prio * 100000
            self._cv.notify()

    def set_paused(self, on):
        with self._cv:
            self.paused = bool(on)
            self._cv.notify()

    def drop_all(self):
        with self._cv:
            self._pending.clear()

    def demo(self, kind, name) -> int:
        with self._cv:
            self._demo_id += 1
            self._demo = (self._demo_id, kind, name)
            self._cv.notify()
            return self._demo_id

    def cancel_demo(self):
        with self._cv:
            self._demo_id += 1
            self._demo = None

    def stop(self):
        with self._cv:
            self._stop = True
            self._cv.notify()
        self.wait(3000)

    def run(self):
        from .demo import Renderer
        small = Renderer(max_items=6)
        big = Renderer(max_items=3)
        try:
            self.setPriority(QThread.LowPriority)
        except Exception:
            pass
        while True:
            with self._cv:
                while (not self._pending or self.paused) and self._demo is None and not self._stop:
                    self._cv.wait(0.5)
                if self._stop:
                    break
                job = None
                if self._demo is not None:
                    job = ("demo",) + self._demo
                    self._demo = None
                else:
                    key = max(self._pending, key=self._pending.get)
                    self._pending.pop(key)
                    job = key
            try:
                if job[0] == "demo":
                    _, did, kind, name = job
                    try:
                        span = big.duration(kind, name)
                    except Exception:
                        span = 4.0
                    nf = int(max(36, min(120, span * DEMO_FPS)))
                    dw, dh = DEMO_W, DEMO_H
                    if kind == "hotmy":                     # 剪同款：照專案的比例（直式就看到直式）
                        from .demo import MY_RATIO
                        a_, b_ = (int(x) for x in MY_RATIO.get(name, "16:9").split(":"))
                        k_ = min(640 / a_, 640 / b_) if b_ > a_ else min(640 / a_, 480 / b_)
                        dw, dh = int(a_ * k_) // 2 * 2, int(b_ * k_) // 2 * 2
                    for i in range(nf):
                        if did != self._demo_id or self._stop:
                            break
                        arr = big.frame(kind, name, dw, dh, (i + 0.5) / nf)
                        self.demo_frame.emit(did, kind, name, i, nf, np_qimage(np.ascontiguousarray(arr)))
                elif job[0] == "still":
                    _, kind, name = job
                    self.still_ready.emit(kind, name, make_still(small, kind, name))
                else:
                    _, kind, name = job
                    imgs = []
                    for i in range(NF):
                        if self._stop:
                            break
                        arr = small.frame(kind, name, STORE.width(), STORE.height(), (i + 0.5) / NF)
                        imgs.append(np_qimage(np.ascontiguousarray(arr)))
                    self.strip_ready.emit(kind, name, imgs)
            except Exception:
                traceback.print_exc()
                if job[0] == "strip":
                    self.strip_ready.emit(job[1], job[2], [])
                elif job[0] == "still":
                    self.still_ready.emit(job[1], job[2], None)
        small.close()
        big.close()


_NO_DISK = ("media", "hotmy", "pack", "photo3d", "person")      # 會隨素材 / AI 模型改變 → 不存檔


def _still_dir():
    """縮圖快取資料夾（每個版本一個，舊版的刪掉）。自動測試不用快取，才真的會算。"""
    global _STILL_DIR
    if _STILL_DIR is None:
        import os
        import shutil
        from .model import VERSION
        from .proxy import cache_dir
        base = cache_dir()
        d = os.path.join(base, "thumb_" + VERSION)
        try:
            for f in os.listdir(base):
                if f.startswith("thumb_") and f != "thumb_" + VERSION:
                    shutil.rmtree(os.path.join(base, f), ignore_errors=True)
            os.makedirs(d, exist_ok=True)
        except OSError:
            d = ""
        _STILL_DIR = "" if os.environ.get("AV_SMOKE") else d
    return _STILL_DIR


_STILL_DIR = None


def make_still(renderer, kind, name):
    """格子平常顯示的那一張（QImage）；算過的存成檔案，下次開 App 馬上有。"""
    import hashlib
    import os
    d = _still_dir() if kind not in _NO_DISK else ""
    fp = os.path.join(d, hashlib.sha1(f"{kind}|{name}".encode("utf-8")).hexdigest()[:20] + ".png") if d else ""
    if fp and os.path.exists(fp):
        im = QImage(fp)
        if not im.isNull():
            return im
    arr = renderer.still(kind, name, STORE.width(), STORE.height())
    im = np_qimage(np.ascontiguousarray(arr))
    if fp:
        im.save(fp + ".tmp", "PNG")
        try:
            os.replace(fp + ".tmp", fp)
        except OSError:
            pass
    return im


def favorites(kind) -> list:
    from PySide6.QtCore import QSettings
    v = QSettings("ArchieKUO", "影音工坊").value(f"favs_{kind}", [])
    if isinstance(v, str):
        v = [v] if v else []
    return list(v or [])


def recents(kind) -> list:
    from PySide6.QtCore import QSettings
    v = QSettings("ArchieKUO", "影音工坊").value(f"recent_{kind}", [])
    if isinstance(v, str):
        v = [v] if v else []
    return list(v or [])


def add_recent(kind, name):
    from PySide6.QtCore import QSettings
    r = [x for x in recents(kind) if x != name]
    r.insert(0, name)
    QSettings("ArchieKUO", "影音工坊").setValue(f"recent_{kind}", r[:12])


def set_favorites(kind, names):
    from PySide6.QtCore import QSettings
    QSettings("ArchieKUO", "影音工坊").setValue(f"favs_{kind}", list(names))


_WORKER: StripWorker | None = None
_STRIPS: OrderedDict = OrderedDict()     # (kind,name) -> [QIcon]
_MAX_STRIPS = 60
_STILLS: dict = {}                       # (kind,name) -> QIcon 或 None（算不出來）
_GRIDS: list = []


def worker() -> StripWorker:
    global _WORKER
    if _WORKER is None:
        _WORKER = StripWorker()
        _WORKER.strip_ready.connect(_on_strip)
        _WORKER.still_ready.connect(_on_still)
        _WORKER.start()
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(shutdown)
        import atexit
        atexit.register(shutdown)
    return _WORKER


def shutdown():
    global _WORKER
    if _WORKER is not None:
        _WORKER.stop()
        _WORKER = None


def _on_still(kind, name, im):
    _STILLS[(kind, name)] = QIcon(QPixmap.fromImage(im)) if im is not None else None
    for g in list(_GRIDS):
        try:
            g.still_arrived(kind, name)
        except RuntimeError:
            pass


def _on_strip(kind, name, imgs):
    icons = [QIcon(QPixmap.fromImage(im)) for im in imgs]
    if not icons:
        icons = [None]
    _STRIPS[(kind, name)] = icons
    _STRIPS.move_to_end((kind, name))
    while len(_STRIPS) > _MAX_STRIPS:
        _STRIPS.popitem(last=False)
    for g in list(_GRIDS):
        try:
            g.strip_arrived(kind, name)
        except RuntimeError:
            pass


class CardDelegate(QStyledItemDelegate):
    """縮圖卡：圓角圖片、下面一行名字（太長就「…」），滑鼠移上去 / 選到畫青綠框，最愛右上角 ★。"""
    TEAL = QColor(32, 201, 180)

    def paint(self, p, opt, idx):
        view = self.parent()
        r = opt.rect.adjusted(3, 2, -3, -2)
        w = r.width()
        h = view.icon_h()
        box = QRectF(r.x() + 0.5, r.y() + 0.5, w - 1, h - 1)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(box, 6, 6)
        ic = idx.data(Qt.DecorationRole)
        p.fillPath(path, QColor(44, 48, 58))
        if ic is not None and not ic.isNull():
            pm = ic.pixmap(QSize(4096, 4096))
            p.setClipPath(path)
            # 填滿整格（比例不同就裁掉一點）
            s_ = max(w / pm.width(), h / pm.height())
            pw, ph = pm.width() * s_, pm.height() * s_
            p.drawPixmap(QRectF(r.x() + (w - pw) / 2, r.y() + (h - ph) / 2, pw, ph), pm, QRectF(pm.rect()))
            p.setClipping(False)
        sel = bool(opt.state & QStyle.State_Selected)
        if sel or opt.state & QStyle.State_MouseOver:
            p.setPen(QPen(self.TEAL, 2.4 if sel else 1.4))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(box, 6, 6)
        txt = idx.data(Qt.DisplayRole) or ""
        fm = opt.fontMetrics
        if txt.startswith("★ "):
            txt = txt[2:]
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 150))
            d = fm.height()
            sr = QRectF(box.right() - d - 2, box.top() + 3, d, d)
            p.drawEllipse(sr)
            p.setPen(QColor(240, 190, 70))
            p.setFont(opt.font)
            p.drawText(sr, Qt.AlignCenter, "★")
        p.setFont(opt.font)
        p.setPen(self.TEAL if sel else view.palette().text().color())
        p.drawText(QRect(r.x() + 1, r.y() + h + 1, w - 2, fm.height() + 2), Qt.AlignHCenter | Qt.AlignVCenter,
                   fm.elidedText(txt, Qt.ElideRight, w - 2))
        p.restore()

    def sizeHint(self, opt, idx):
        return self.parent().gridSize()


class CardList(QListWidget):
    """縮圖卡清單的底：一排放幾張依寬度算，每張一樣寬、剛好排滿，右邊不留空白（v5.3）。"""

    def __init__(self):
        super().__init__()
        self.setViewMode(QListWidget.IconMode)
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setSpacing(0)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)      # 「需要才出現」時 Qt 會多扣一次捲軸寬，最後一欄被擠到下一排
        self.verticalScrollBar().setSingleStep(24)
        self.setItemDelegate(CardDelegate(self))
        self.cols = 0
        self._fit_cells()

    def icon_h(self):
        return int(round((self.gridSize().width() - 6) * 9 / 16))

    def _fit_cells(self):
        vw = max(CELL_MIN, self.width() - self.verticalScrollBar().sizeHint().width() - 2 * self.frameWidth() - 2)
        n = max(2, min(vw // CELL_MIN, 12)) if vw >= CELL_MIN * 1.6 else 1
        while vw // n > CELL_MAX:
            n += 1
        cw = vw // n
        gs = QSize(cw, int(round((cw - 6) * 9 / 16)) + self.fontMetrics().height() + 9)
        if gs != self.gridSize():
            self.cols = n
            self.setGridSize(gs)
            self.setIconSize(QSize(cw - 6, int((cw - 6) * 9 / 16)))

    def resizeEvent(self, e):
        self._fit_cells()
        super().resizeEvent(e)

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (e.Type.FontChange, e.Type.StyleChange) and hasattr(self, "cols"):
            self._fit_cells()


class FxGrid(CardList):
    """一種東西的格子（轉場、濾鏡、特效、字卡…）。"""
    preview = Signal(str, str)      # 點一下：示範
    activate = Signal(str, str)     # 雙擊：套用 / 加入

    def __init__(self, kind, names, per_kind=None, drag=True):
        super().__init__()
        self.kind = kind
        self.per_kind = per_kind      # 一格一個 kind 時用：{name: kind}
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self._hover = ""              # 滑鼠在哪一格（那一格才播動畫）
        # 拖曳（setMovement(Static) 會關掉，所以放在後面）
        self.setDragEnabled(drag)
        self.setDragDropMode(QAbstractItemView.DragOnly if drag else QAbstractItemView.NoDragDrop)
        self._ph = _placeholder()
        self._items: dict = {}
        for n in names:
            it = QListWidgetItem(n)
            it.setData(Qt.UserRole, n)
            it.setIcon(self._ph)
            it.setToolTip(f"{n}\n點一下看示範，雙擊套用，或拖到時間軸（右鍵：加到我的最愛）")
            self.addItem(it)
            self._items[n] = it
        self._frame = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._want_timer = QTimer(self, singleShot=True, interval=60, timeout=self._request_visible)
        self.verticalScrollBar().valueChanged.connect(lambda _: self._want_timer.start())
        self.itemClicked.connect(lambda it: self.preview.emit(self.kind_of(it.data(Qt.UserRole)), it.data(Qt.UserRole)))
        self.itemDoubleClicked.connect(
            lambda it: self.activate.emit(self.kind_of(it.data(Qt.UserRole)), it.data(Qt.UserRole)))
        _GRIDS.append(self)
        self.destroyed.connect(lambda *_: _GRIDS.remove(self) if self in _GRIDS else None)
        self._mark_favs()

    # ---- 我的最愛（右鍵加入／拿掉；分類選「★ 我的最愛」只看這些）
    def favs(self) -> list:
        return favorites(self.kind)

    def _mark_favs(self):
        fv = set(self.favs())
        for n, it in self._items.items():
            it.setText(("★ " + n) if n in fv else n)

    def contextMenuEvent(self, e):
        from PySide6.QtWidgets import QMenu
        it = self.itemAt(e.pos())
        if it is None:
            return
        n = it.data(Qt.UserRole)
        m = QMenu(self)
        fv = self.favs()
        if n in fv:
            m.addAction("☆ 從我的最愛拿掉", lambda: self._set_fav(n, False))
        else:
            m.addAction("★ 加到我的最愛", lambda: self._set_fav(n, True))
        m.addAction("看示範", lambda: self.preview.emit(self.kind_of(n), n))
        m.exec(e.globalPos())

    def _set_fav(self, n, on):
        fv = [x for x in self.favs() if x != n]
        if on:
            fv.insert(0, n)
        set_favorites(self.kind, fv)
        for g in list(_GRIDS):
            try:
                if g.kind == self.kind:
                    g._mark_favs()
            except RuntimeError:
                pass

    def kind_of(self, name):
        return (self.per_kind or {}).get(name, self.kind)

    # 看得到才算、才動
    def showEvent(self, e):
        super().showEvent(e)
        self._want_timer.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._set_hover("")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._want_timer.start()

    def mouseMoveEvent(self, e):
        super().mouseMoveEvent(e)
        it = self.itemAt(e.position().toPoint())
        self._set_hover(it.data(Qt.UserRole) if it is not None else "")

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self._set_hover("")

    def _set_hover(self, n):
        """滑鼠移到另一格：上一格回到不動的畫面，這一格開始播（還沒算過就先算）。"""
        if n == self._hover:
            return
        old, self._hover = self._hover, n
        if old:
            self.still_arrived(self.kind_of(old), old)
        self._frame = 0
        if not n:
            self._timer.stop()
            return
        k = self.kind_of(n)
        if (k, n) not in _STRIPS:
            worker().want(k, n, prio=2, strip=True)
        self._timer.start(125)

    def visible_items(self):
        r = self.viewport().rect()
        out = []
        for n, it in self._items.items():
            if it.isHidden():
                continue
            if self.visualItemRect(it).intersects(r):
                out.append((n, it))
        return out

    def _request_visible(self):
        w = worker()
        vis = self.visible_items()
        # 由下往上送，最上面的優先序最高
        for n, it in reversed(vis):
            k = self.kind_of(n)
            if (k, n) not in _STILLS:
                w.want(k, n, prio=1)
        # 接著把其他的也慢慢算（優先序低）
        if not getattr(self, "_all_queued", False):
            self._all_queued = True
            for n in reversed(list(self._items)):
                k = self.kind_of(n)
                if (k, n) not in _STILLS:
                    w.want(k, n, prio=0)

    def still_arrived(self, kind, name):
        it = self._items.get(name)
        if it is not None and self.kind_of(name) == kind:
            ic = _STILLS.get((kind, name))
            it.setIcon(ic if ic is not None else self._ph)

    def strip_arrived(self, kind, name):
        if name == self._hover and self.kind_of(name) == kind:
            self._frame = 0

    def _tick(self):
        it = self._items.get(self._hover)
        if it is None or not self.isVisible():
            self._timer.stop()
            return
        ics = _STRIPS.get((self.kind_of(self._hover), self._hover))
        if ics and ics[0] is not None:
            it.setIcon(ics[self._frame % len(ics)])
            self._frame += 1

    def set_names(self, names):
        """重新列出（素材包資料夾換了 / 加了檔案）。"""
        self.clear()
        self._items = {}
        self._all_queued = False
        for n in names:
            it = QListWidgetItem(n)
            it.setData(Qt.UserRole, n)
            it.setIcon(_STILLS.get((self.kind_of(n), n)) or self._ph)
            it.setToolTip(f"{n}\n點一下看示範，雙擊套用，或拖到時間軸（右鍵：加到我的最愛）")
            self.addItem(it)
            self._items[n] = it
        self._want_timer.start()

    def filter_names(self, names: set | None):
        for n, it in self._items.items():
            it.setHidden(names is not None and n not in names)
        self._want_timer.start()

    def startDrag(self, actions):
        it = self.currentItem()
        if not it:
            return
        n = it.data(Qt.UserRole)
        md = QMimeData()
        md.setData(MIME, QByteArray(f"{self.kind_of(n)}\n{n}".encode("utf-8")))
        dr = QDrag(self)
        dr.setMimeData(md)
        ic = it.icon()
        if not ic.isNull():
            dr.setPixmap(ic.pixmap(THUMB))
        dr.exec(Qt.CopyAction)


def _placeholder():
    img = QImage(THUMB, QImage.Format_RGB32)
    img.fill(QColor(44, 48, 58))
    p = QPainter(img)
    p.setPen(QColor(150, 155, 170))
    f = QFont()
    f.setPointSize(10)
    p.setFont(f)
    p.drawText(QRect(0, 0, THUMB.width(), THUMB.height()), Qt.AlignCenter, "準備中…")
    p.end()
    return QIcon(QPixmap.fromImage(img))


# ---------------------------------------------------------------- 中間的示範
class DemoView(QFrame):
    """點左邊的格子，中間就播放這個示範（一直循環），可以直接套用。"""
    closed = Signal()

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setObjectName("panel")
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(8)
        top = QHBoxLayout()
        self.title = QLabel("")
        self.title.setObjectName("h2")
        top.addWidget(self.title, 1)
        self.b_close = QPushButton("✕ 回到影片預覽")
        self.b_close.setCursor(Qt.PointingHandCursor)
        self.b_close.clicked.connect(self.close_demo)
        top.addWidget(self.b_close)
        v.addLayout(top)
        self.screen = _Screen()
        v.addWidget(self.screen, 1)
        # 爆款範本：示範下面放「剪同款」格子
        from .hotpanel import HotPanel
        from .library import btn as _btn
        self.hot_panel = HotPanel(app, _btn)
        self.hot_panel.hide()
        v.addWidget(self.hot_panel)
        bot = QHBoxLayout()
        self.info = QLabel("")
        self.info.setObjectName("muted")
        self.info.setWordWrap(True)
        bot.addWidget(self.info, 1)
        self.b_apply = QPushButton("✓ 套用")
        self.b_apply.setObjectName("gold")
        self.b_apply.setMinimumHeight(44)
        self.b_apply.setCursor(Qt.PointingHandCursor)
        self.b_apply.clicked.connect(self._apply)
        bot.addWidget(self.b_apply)
        v.addLayout(bot)
        self.frames: list = []
        self.total = DEMO_NF
        self.idx = 0
        self.did = -1
        self.kind = self.name = ""
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        worker().demo_frame.connect(self._frame)

    def show_demo(self, kind, name):
        from .demo import KIND_NAMES
        self.kind, self.name = kind, name
        self.frames = []
        self.idx = 0
        self.did = worker().demo(kind, name)
        import os as _os
        shown = _os.path.basename(name) if kind == "media" else name
        self.title.setText(f"預覽：{shown}" if kind == "media" else f"示範：{KIND_NAMES.get(kind, kind)}「{shown}」")
        lab, tip = self.app.fx_apply_label(kind)
        self.b_apply.setText(lab)
        self.info.setText(tip)
        hot = kind in ("hot", "hotmy")
        self.hot_panel.setVisible(hot)
        self.info.setVisible(not hot)
        self.b_apply.setVisible(not hot)
        if kind == "hot":
            self.hot_panel.set_template(name)
        self.screen.set_image(None, "準備示範…")
        self.timer.start(int(1000 / DEMO_FPS))

    def _frame(self, did, kind, name, i, n, img):
        if did != self.did:
            return
        self.total = n
        if i == len(self.frames):
            self.frames.append(img)
        if len(self.frames) == 1:
            self.screen.set_image(img)

    def _tick(self):
        if not self.frames:
            return
        # 還在算的時候播到最新那張就等
        if len(self.frames) < self.total and self.idx >= len(self.frames) - 1:
            self.screen.set_image(self.frames[-1], f"準備示範… {len(self.frames) * 100 // self.total}%")
            return
        self.idx = (self.idx + 1) % len(self.frames)
        self.screen.set_image(self.frames[self.idx])

    def _apply(self):
        self.app.fx_apply(self.kind, self.name)

    def close_demo(self):
        self.timer.stop()
        worker().cancel_demo()
        self.closed.emit()

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)


class _Screen(QWidget):
    def __init__(self):
        super().__init__()
        self.img = None
        self.msg = ""
        self.setMinimumSize(280, 150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_image(self, img, msg=""):
        if img is not None:
            self.img = img
        self.msg = msg
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0))
        if self.img is not None:
            W, H = self.img.width(), self.img.height()
            s = min(self.width() / W, self.height() / H)
            w, h = int(W * s), int(H * s)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(QRect((self.width() - w) // 2, (self.height() - h) // 2, w, h), self.img)
        if self.msg:
            f = QFont()
            f.setPointSize(14)
            p.setFont(f)
            p.setPen(QColor(232, 184, 74))
            p.drawText(self.rect().adjusted(0, 0, 0, -12), Qt.AlignHCenter | Qt.AlignBottom, self.msg)
        p.end()
