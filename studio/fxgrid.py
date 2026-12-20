"""左邊會動的縮圖格子 + 中間的示範播放。

‧ 每一格都是用真正的合成引擎算出來的小動畫（背景執行緒算，先算看得到的格子），算好就一直循環播放。
‧ 點一下：中間大畫面播放示範；雙擊或按「套用」：套用 / 加入；也可以直接拖到時間軸（拖到片段上就套用到那個片段）。
"""
from __future__ import annotations

import threading
import time
import traceback
from collections import OrderedDict

import cv2
import numpy as np
from PySide6.QtCore import Qt, QThread, Signal, QSize, QTimer, QMimeData, QByteArray, QRect
from PySide6.QtGui import QIcon, QPixmap, QDrag, QImage, QPainter, QColor, QFont
from PySide6.QtWidgets import (QListWidget, QListWidgetItem, QAbstractItemView, QWidget, QVBoxLayout, QHBoxLayout,
                               QLabel, QPushButton, QSizePolicy, QFrame)

from .jobs import np_qimage

MIME = "application/x-av-fx"
THUMB = QSize(132, 74)          # v4.15：縮圖大一點（像 Filmora）
NF = 10                       # 縮圖動畫幾張
DEMO_W, DEMO_H, DEMO_NF = 640, 360, 48
DEMO_FPS = 12                 # 示範用真實速度播放


class StripWorker(QThread):
    """背景算動畫：縮圖（小、10 張）和示範（大、48 張，一張一張送出去，邊算邊播）。"""
    strip_ready = Signal(str, str, object)          # kind, name, [QImage]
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

    def want(self, kind, name, prio=0):
        with self._cv:
            self._seq += 1
            self._pending[(kind, name)] = self._seq + prio * 100000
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
                    job = ("strip",) + key
            try:
                if job[0] == "demo":
                    _, did, kind, name = job
                    try:
                        span = big.duration(kind, name)
                    except Exception:
                        span = 4.0
                    nf = int(max(36, min(120, span * DEMO_FPS)))
                    for i in range(nf):
                        if did != self._demo_id or self._stop:
                            break
                        arr = big.frame(kind, name, DEMO_W, DEMO_H, (i + 0.5) / nf)
                        self.demo_frame.emit(did, kind, name, i, nf, np_qimage(np.ascontiguousarray(arr)))
                else:
                    _, kind, name = job
                    W, H = int(THUMB.width() * 1.5), int(THUMB.height() * 1.5)
                    imgs = []
                    for i in range(NF):
                        arr = small.frame(kind, name, W, H, (i + 0.5) / NF)
                        arr = cv2.resize(arr, (THUMB.width(), THUMB.height()), interpolation=cv2.INTER_AREA)
                        imgs.append(np_qimage(np.ascontiguousarray(arr)))
                    self.strip_ready.emit(kind, name, imgs)
            except Exception:
                traceback.print_exc()
                if job[0] == "strip":
                    self.strip_ready.emit(job[1], job[2], [])
        small.close()
        big.close()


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
_MAX_STRIPS = 260
_GRIDS: list = []


def worker() -> StripWorker:
    global _WORKER
    if _WORKER is None:
        _WORKER = StripWorker()
        _WORKER.strip_ready.connect(_on_strip)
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


class FxGrid(QListWidget):
    """一種東西的格子（轉場、濾鏡、特效、字卡…）。"""
    preview = Signal(str, str)      # 點一下：示範
    activate = Signal(str, str)     # 雙擊：套用 / 加入

    def __init__(self, kind, names, per_kind=None, drag=True):
        super().__init__()
        self.kind = kind
        self.per_kind = per_kind      # 一格一個 kind 時用：{name: kind}
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(THUMB)
        self.setGridSize(QSize(THUMB.width() + 10, THUMB.height() + 40))
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setWordWrap(True)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(24)
        # 拖曳（setMovement(Static) 會關掉，所以放在後面）
        self.setDragEnabled(drag)
        self.setDragDropMode(QAbstractItemView.DragOnly if drag else QAbstractItemView.NoDragDrop)
        self._ph = _placeholder()
        self._items: dict = {}
        for n in names:
            it = QListWidgetItem(n)
            it.setData(Qt.UserRole, n)
            it.setIcon(self._ph)
            it.setToolTip(f"{n}\n點一下看示範，雙擊套用，或拖到時間軸")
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
        self._timer.start(125)
        self._want_timer.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._timer.stop()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._want_timer.start()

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
            if (k, n) not in _STRIPS:
                w.want(k, n, prio=1)
        # 接著把其他的也慢慢算（優先序低）
        if not getattr(self, "_all_queued", False):
            self._all_queued = True
            for n in reversed(list(self._items)):
                k = self.kind_of(n)
                if (k, n) not in _STRIPS:
                    w.want(k, n, prio=0)

    def strip_arrived(self, kind, name):
        it = self._items.get(name)
        if it is not None and self.kind_of(name) == kind:
            ics = _STRIPS.get((kind, name))
            if ics and ics[0] is not None:
                it.setIcon(ics[0])

    def _tick(self):
        if not self.isVisible():
            return
        self._frame += 1
        for n, it in self.visible_items():
            ics = _STRIPS.get((self.kind_of(n), n))
            if ics and ics[0] is not None:
                it.setIcon(ics[self._frame % len(ics)])
            elif ics is None:
                pass

    def set_names(self, names):
        """重新列出（素材包資料夾換了 / 加了檔案）。"""
        self.clear()
        self._items = {}
        self._all_queued = False
        for n in names:
            it = QListWidgetItem(n)
            it.setData(Qt.UserRole, n)
            ics = _STRIPS.get((self.kind_of(n), n))
            it.setIcon(ics[0] if ics and ics[0] is not None else self._ph)
            it.setToolTip(f"{n}\n點一下看示範，雙擊套用，或拖到時間軸")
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
