"""左邊的功能面板：素材、音樂、文字、轉場、濾鏡、特效、AI。"""
from __future__ import annotations

import os

import cv2
import numpy as np
from PySide6.QtCore import Qt, QSize, QMimeData, QByteArray, Signal, QTimer
from PySide6.QtGui import QIcon, QPixmap, QDrag, QColor, QPainter, QFont
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QListWidget, QListWidgetItem,
                               QStackedWidget, QFrame, QScrollArea, QButtonGroup, QComboBox, QLineEdit,
                               QPlainTextEdit, QMenu, QAbstractItemView, QGridLayout, QSizePolicy)

from mvmaker.core import IMAGE_EXT, VIDEO_EXT, AUDIO_EXT, fmt_time
from . import fx, theme
from .jobs import AsyncCache, np_qimage
from .text import TEXT_STYLES, render_text
from .model import Clip


def media_kind(path: str) -> str | None:
    e = os.path.splitext(path)[1].lower()
    if e in VIDEO_EXT:
        return "video"
    if e in IMAGE_EXT:
        return "photo"
    if e in AUDIO_EXT:
        return "audio"
    return None


def btn(text, slot=None, obj=None, tip=None):
    b = QPushButton(text)
    if obj:
        b.setObjectName(obj)
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


def heading(text):
    l = QLabel(text)
    l.setObjectName("h2")
    return l


def cat_bar(cats, on_pick, per_row=3):
    """分類選擇：一個按鈕「分類：全部 ▾」，點一下出現選單（窄的面板也放得下）。"""
    b = QPushButton(f"分類：{cats[0]}  ▾")
    b.setObjectName("cat")
    b.setCursor(Qt.PointingHandCursor)
    b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def show():
        m = QMenu(b)
        for c in cats:
            act = m.addAction(c, lambda c=c: pick(c))
            act.setCheckable(True)
            act.setChecked(b.text().startswith(f"分類：{c} "))
        m.exec(b.mapToGlobal(b.rect().bottomLeft()))

    def pick(c):
        b.setText(f"分類：{c}  ▾")
        on_pick(c)
    b.clicked.connect(show)
    b.pick = pick
    return b


def _filter_list(lst, names):
    for i in range(lst.count()):
        it = lst.item(i)
        it.setHidden(it.data(Qt.UserRole) not in names)


class AnimGrid(QListWidget):
    """會動的縮圖格子：先畫靜態縮圖（分批，不卡畫面），滑鼠移上去就播放動畫。"""
    TW, TH = 128, 72

    def __init__(self, render_fn, names, bg="dark"):
        super().__init__()
        self.render_fn = render_fn
        self.bg_kind = bg
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(QSize(self.TW, self.TH))
        self.setGridSize(QSize(self.TW + 14, self.TH + 40))
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setWordWrap(True)
        self.setMouseTracking(True)
        for n in names:
            it = QListWidgetItem(n)
            it.setData(Qt.UserRole, n)
            self.addItem(it)
        self._todo = list(range(self.count()))
        self._loader = QTimer(self)
        self._loader.timeout.connect(self._load_some)
        self._anim = QTimer(self)
        self._anim.timeout.connect(self._tick)
        self._hover = None
        self._t = 0.0
        self.itemEntered.connect(self._enter)
        self._bg = None

    def _background(self):
        if self._bg is None:
            if self.bg_kind == "photo":
                img = _sample_image()
                from mvmaker.media import fit_cover
                self._bg = (fit_cover(np.ascontiguousarray(img[:, :, :3]), self.TW, self.TH).astype(np.float32) * 0.8)
            else:
                y = np.linspace(0, 1, self.TH, dtype=np.float32)[:, None, None]
                self._bg = np.repeat(np.array((52, 60, 78), np.float32) * (1 - y) + np.array((28, 30, 40), np.float32) * y,
                                     self.TW, axis=1)
        return self._bg

    def _frame(self, name, t):
        try:
            rgba = self.render_fn(name, t, self.TW * 2, self.TH * 2)
        except Exception:
            return None
        import cv2
        rgba = cv2.resize(rgba, (self.TW, self.TH), interpolation=cv2.INTER_AREA)
        a = rgba[:, :, 3:4].astype(np.float32) / 255
        out = (self._background() * (1 - a) + rgba[:, :, :3].astype(np.float32) * a).astype(np.uint8)
        return QIcon(QPixmap.fromImage(np_qimage(np.ascontiguousarray(out))))

    def start_loading(self):
        if self._todo and not self._loader.isActive():
            self._loader.start(15)

    def _load_some(self):
        for _ in range(4):
            if not self._todo:
                self._loader.stop()
                return
            i = self._todo.pop(0)
            it = self.item(i)
            ic = self._frame(it.data(Qt.UserRole), 0.45)
            if ic:
                it.setIcon(ic)

    def _enter(self, it):
        if self._hover is not None and self._hover is not it:
            ic = self._frame(self._hover.data(Qt.UserRole), 0.45)
            if ic:
                self._hover.setIcon(ic)
        self._hover = it
        self._t = 0.0
        self._anim.start(90)

    def leaveEvent(self, e):
        self._anim.stop()
        if self._hover is not None:
            ic = self._frame(self._hover.data(Qt.UserRole), 0.45)
            if ic:
                self._hover.setIcon(ic)
        self._hover = None
        super().leaveEvent(e)

    def _tick(self):
        if self._hover is None:
            self._anim.stop()
            return
        self._t = (self._t + 0.03) % 1.0
        ic = self._frame(self._hover.data(Qt.UserRole), 0.05 + self._t * 0.9)
        if ic:
            self._hover.setIcon(ic)


class MediaList(QListWidget):
    """可以拖到時間軸的素材清單。"""

    def __init__(self, icon_mode=True):
        super().__init__()
        self.setDragEnabled(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        if icon_mode:
            self.setViewMode(QListWidget.IconMode)
            self.setIconSize(QSize(118, 66))
            self.setGridSize(QSize(130, 108))
            self.setResizeMode(QListWidget.Adjust)
            self.setMovement(QListWidget.Static)
            self.setWordWrap(True)
        else:
            self.setIconSize(QSize(48, 48))
        self.setSpacing(4)
        self.setMinimumHeight(120)
        # 注意：setMovement(Static) 會把拖曳關掉，所以一定要放在最後再打開
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragOnly)

    def startDrag(self, actions):
        items = self.selectedItems()
        if not items:
            return
        md = QMimeData()
        md.setData("application/x-av-media", QByteArray("\n".join(i.data(Qt.UserRole) for i in items).encode("utf-8")))
        dr = QDrag(self)
        dr.setMimeData(md)
        ic = items[0].icon()
        if not ic.isNull():
            dr.setPixmap(ic.pixmap(120, 68))
        dr.exec(Qt.CopyAction)


class Library(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.thumbs = AsyncCache(2)
        self.thumbs.updated.connect(self._thumb_ready)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        rail = QFrame()
        rail.setObjectName("rail")
        rv = QVBoxLayout(rail)
        rv.setContentsMargins(4, 6, 4, 6)
        rv.setSpacing(1)
        self.stack = QStackedWidget()
        self.group = QButtonGroup(self)
        self.pages = {}
        tabs = [("素材", self._page_media), ("音樂", self._page_audio), ("音效", self._page_sfx), ("文字", self._page_text),
                ("字卡", self._page_cards), ("轉場", self._page_trans), ("濾鏡", self._page_filter),
                ("特效", self._page_effect), ("元素", self._page_elements), ("貼圖", self._page_sticker),
                ("範本", self._page_template), ("一鍵\nAI", self._page_ai)]
        for i, (name, fn) in enumerate(tabs):
            b = QPushButton(name.replace("\n", ""))
            b.setObjectName("rail")
            b.setCheckable(True)
            b.setFixedWidth(62)
            b.setCursor(Qt.PointingHandCursor)
            self.group.addButton(b, i)
            rv.addWidget(b)
            page = fn()
            page.setMinimumHeight(0)
            wrap = QFrame()
            wrap.setObjectName("panel")
            wl = QVBoxLayout(wrap)
            wl.setContentsMargins(12, 10, 12, 10)
            if not isinstance(page, QScrollArea):
                sc = QScrollArea()
                sc.setWidgetResizable(True)
                sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
                sc.setFrameShape(QFrame.NoFrame)
                sc.setWidget(page)
                sc.setMinimumHeight(0)
                page = sc
            wl.addWidget(page)
            wrap.setMinimumHeight(0)
            self.stack.addWidget(wrap)
            self.pages[name] = i
        rv.addStretch(1)
        rail_sc = QScrollArea()
        rail_sc.setObjectName("railscroll")
        rail_sc.setWidget(rail)
        rail_sc.setWidgetResizable(True)
        rail_sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rail_sc.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        rail_sc.setFrameShape(QFrame.NoFrame)
        rail_sc.setFixedWidth(72 + 10)
        rail.setMinimumHeight(0)
        self.stack.setMinimumHeight(0)
        self.group.idClicked.connect(self._switch)
        self.group.button(0).setChecked(True)
        lay.addWidget(rail_sc)
        lay.addWidget(self.stack, 1)

    def _switch(self, i):
        self.stack.setCurrentIndex(i)
        if i in (self.pages.get("濾鏡"), self.pages.get("特效")):
            QTimer.singleShot(0, self.refresh_previews)
        if i == self.pages.get("元素"):
            self.elem_grid.start_loading()
        if i == self.pages.get("字卡"):
            self.card_grid.start_loading()
        if i == self.pages.get("貼圖"):
            QTimer.singleShot(0, self._load_sticker_icons)

    def show_page(self, name):
        i = self.pages.get(name, 0)
        self.group.button(i).setChecked(True)
        self._switch(i)

    # ------------------------------------------------------------ 素材
    def _page_media(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        h = QHBoxLayout()
        h.addWidget(btn("＋ 匯入素材", self.app.import_media, "gold", "匯入影片、照片、音樂"), 1)
        h.addWidget(btn("資料夾", self.app.import_folder, tip="整個資料夾一起匯入"))
        v.addLayout(h)
        seg = QHBoxLayout()
        seg.setSpacing(0)
        self.filter_group = QButtonGroup(self)
        for i, name in enumerate(["全部", "影片", "照片", "音樂"]):
            b = QPushButton(name)
            b.setObjectName("seg")
            b.setCheckable(True)
            self.filter_group.addButton(b, i)
            seg.addWidget(b)
        self.filter_group.button(0).setChecked(True)
        self.filter_group.idClicked.connect(lambda _: self.refresh_media())
        seg.addStretch(1)
        v.addLayout(seg)
        self.media_list = MediaList()
        self.media_list.itemDoubleClicked.connect(lambda it: self.app.add_media_at([it.data(Qt.UserRole)], None, None))
        self.media_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.media_list.customContextMenuRequested.connect(self._media_menu)
        v.addWidget(self.media_list, 1)
        tip = QLabel("雙擊加到時間軸，或直接拖到想放的軌道。也可以從檔案總管把檔案拖進來。")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        v.addWidget(tip)
        v.addWidget(heading("錄製與其他"))
        r1 = QHBoxLayout()
        self.b_screen = btn("● 錄螢幕", self.app.toggle_screen_record, tip="錄下電腦畫面（再按一次停止），錄好自動匯入")
        self.b_cam = btn("● 錄鏡頭", self.app.toggle_cam_record, tip="用電腦的攝影機錄影（再按一次停止）")
        r1.addWidget(self.b_screen, 1)
        r1.addWidget(self.b_cam, 1)
        v.addLayout(r1)
        r2 = QHBoxLayout()
        r2.addWidget(btn("＋ 調整圖層", self.app.add_adjustment_layer,
                         tip="一條透明的圖層：放在影片上面，下面所有畫面一起調色、套特效"), 1)
        r2.addWidget(btn("分割畫面 ▾", self.app.split_screen_menu, tip="兩格、三格、四格同時播放"), 1)
        v.addLayout(r2)
        return w

    def set_screen_recording(self, which, on):
        b = self.b_screen if which == "screen" else self.b_cam
        name = "錄螢幕" if which == "screen" else "錄鏡頭"
        b.setText(("■ 停止" + name) if on else ("● " + name))
        b.setStyleSheet("background:#C0392B;color:white;font-weight:bold;" if on else "")

    # ------------------------------------------------------------ 貼圖
    def _page_sticker(self):
        from .stickers import STICKERS, sticker_path
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(heading("貼圖"))
        tip = QLabel("點一下加在播放位置，在預覽畫面上可以拖曳、放大縮小。")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        v.addWidget(tip)
        self.sticker_list = QListWidget()
        self.sticker_list.setViewMode(QListWidget.IconMode)
        self.sticker_list.setIconSize(QSize(64, 64))
        self.sticker_list.setGridSize(QSize(96, 112))
        self.sticker_list.setResizeMode(QListWidget.Adjust)
        self.sticker_list.setMovement(QListWidget.Static)
        for name in STICKERS:
            it = QListWidgetItem(name)
            it.setData(Qt.UserRole, name)
            self.sticker_list.addItem(it)
        self._stickers_loaded = False
        self.sticker_list.itemClicked.connect(lambda it: self.app.add_sticker(it.data(Qt.UserRole)))
        v.addWidget(self.sticker_list, 1)
        v.addWidget(btn("＋ 用自己的圖", self.app.add_own_sticker, tip="PNG 透明背景的圖片最好看"))
        return w

    def _load_sticker_icons(self):
        if self._stickers_loaded:
            return
        from .stickers import sticker_path
        for i in range(self.sticker_list.count()):
            it = self.sticker_list.item(i)
            it.setIcon(QIcon(QPixmap(sticker_path(it.data(Qt.UserRole)))))
        self._stickers_loaded = True
        self.sticker_list.doItemsLayout()
        self.sticker_list.scrollToTop()
        self.sticker_list.viewport().update()

    # ------------------------------------------------------------ 範本
    def _page_template(self):
        from .templates import TEMPLATES, TEMPLATE_CATS, QUICK
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(8)
        v.addWidget(heading("一鍵成片"))
        tip = QLabel("用「素材」裡的照片影片（有選取就只用選取的）和音樂，自動做成一整支影片："
                     "片頭、分段、轉場、元素、片尾名單都排好。")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        v.addWidget(tip)
        for name, q in QUICK.items():
            b = QPushButton(f"✦ {name}\n{q['desc']}")
            b.setObjectName("tpl")
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumHeight(64)
            b.setToolTip(q["desc"])
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            b.clicked.connect(lambda _=False, n=name: self.app.quick_film(n))
            v.addWidget(b)
        v.addWidget(heading("風格範本"))
        tip2 = QLabel("一鍵換整支影片的風格：濾鏡、色彩、轉場、動態、字卡片頭片尾、元素。不喜歡按「復原」。")
        tip2.setObjectName("muted")
        tip2.setWordWrap(True)
        v.addWidget(tip2)
        self.tpl_btns = {}

        def pick(cat):
            for n, b in self.tpl_btns.items():
                b.setVisible(cat == "全部" or TEMPLATES[n]["cat"] == cat)
        v.addWidget(cat_bar(TEMPLATE_CATS, pick, 4))
        for name, tp in TEMPLATES.items():
            b = QPushButton(f"{name}\n{tp['desc']}")
            b.setObjectName("tpl")
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumHeight(64)
            b.setToolTip(tp["desc"])
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            b.clicked.connect(lambda _=False, n=name: self.app.apply_template(n))
            v.addWidget(b)
            self.tpl_btns[name] = b
        v.addStretch(1)
        return w

    def _media_menu(self, pos):
        it = self.media_list.itemAt(pos)
        if not it:
            return
        paths = [i.data(Qt.UserRole) for i in self.media_list.selectedItems()] or [it.data(Qt.UserRole)]
        m = QMenu(self)
        m.addAction("加到時間軸（目前位置）", lambda: self.app.add_media_at(paths, None, None))
        m.addAction("依序加到時間軸最後面", lambda: self.app.append_media(paths))
        m.addSeparator()
        m.addAction("從素材庫移除", lambda: self.app.remove_media(paths))
        m.addAction("開啟檔案位置", lambda: self.app.open_location(paths[0]))
        m.exec(self.media_list.mapToGlobal(pos))

    def refresh_media(self):
        f = self.filter_group.checkedId()
        want = {0: None, 1: "video", 2: "photo", 3: "audio"}[f]
        self.media_list.clear()
        self.audio_list.clear()
        for path in self.app.p.media:
            k = media_kind(path)
            if not k or not os.path.exists(path):
                continue
            name = os.path.basename(path)
            if k == "audio":
                it2 = QListWidgetItem(name)
                it2.setData(Qt.UserRole, path)
                from mvmaker.media import probe
                it2.setToolTip(path)
                self.audio_list.addItem(it2)
            if want and k != want:
                continue
            it = QListWidgetItem(name if len(name) < 22 else name[:20] + "…")
            it.setData(Qt.UserRole, path)
            it.setToolTip(path)
            icon = self.thumbs.get(("m", path), lambda p=path, k=k: _media_thumb(p, k))
            if icon is not None:
                it.setIcon(QIcon(QPixmap.fromImage(icon)))
            self.media_list.addItem(it)

    def _thumb_ready(self, key):
        if key[0] != "m":
            return
        img = self.thumbs.data.get(key)
        if img is None:
            return
        for i in range(self.media_list.count()):
            it = self.media_list.item(i)
            if it.data(Qt.UserRole) == key[1]:
                it.setIcon(QIcon(QPixmap.fromImage(img)))

    # ------------------------------------------------------------ 音樂
    def _page_audio(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        h = QHBoxLayout()
        h.addWidget(btn("＋ 匯入音樂", self.app.import_media, "gold"), 1)
        v.addLayout(h)
        self.audio_list = MediaList(icon_mode=False)
        self.audio_list.itemDoubleClicked.connect(lambda it: self.app.add_media_at([it.data(Qt.UserRole)], None, None))
        v.addWidget(self.audio_list, 1)
        self.b_rec = btn("● 錄音旁白", self.app.toggle_record, "gold",
                         "用麥克風錄旁白：影片會從播放位置開始播，邊看邊說，再按一次停止")
        self.b_rec.setMinimumHeight(44)
        v.addWidget(self.b_rec)
        v.addWidget(heading("文字轉語音旁白"))
        self.tts_text = QPlainTextEdit()
        self.tts_text.setPlaceholderText("輸入要唸的文字，例如：歡迎收看我們一家的旅遊影片")
        self.tts_text.setFixedHeight(90)
        v.addWidget(self.tts_text)
        h2 = QHBoxLayout()
        from .ai_local import TTS_VOICES
        self.tts_voice = QComboBox()
        self.tts_voice.addItems(list(TTS_VOICES))
        self.tts_voice.wheelEvent = lambda e: e.ignore()
        h2.addWidget(self.tts_voice, 1)
        h2.addWidget(btn("產生旁白", lambda: self.app.ai_tts(self.tts_text.toPlainText(), self.tts_voice.currentText()), "gold"))
        v.addLayout(h2)
        tip = QLabel("台灣口音語音需要網路；沒有網路時會用 Windows 內建語音。")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        v.addWidget(tip)
        return w

    # ------------------------------------------------------------ 文字
    def _page_text(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        h = QHBoxLayout()
        h.addWidget(heading("文字與字幕"))
        h.addStretch(1)
        v.addLayout(h)
        h2 = QHBoxLayout()
        h2.addWidget(btn("字幕表（整批編輯）", self.app.open_subs, "gold", tip="像 Excel 一樣編輯全部字幕：時間、文字、雙語、樣式"), 2)
        h2.addWidget(btn("匯入字幕檔", self.app.import_subtitles, tip="SRT、VTT、LRC、ASS、TXT"), 1)
        v.addLayout(h2)
        self.text_list = QListWidget()
        self.text_list.setViewMode(QListWidget.IconMode)
        self.text_list.setIconSize(QSize(118, 56))
        self.text_list.setGridSize(QSize(130, 94))
        self.text_list.setResizeMode(QListWidget.Adjust)
        self.text_list.setMovement(QListWidget.Static)
        for name in TEXT_STYLES:
            it = QListWidgetItem(name)
            it.setData(Qt.UserRole, name)
            it.setIcon(QIcon(QPixmap.fromImage(_style_icon(name))))
            self.text_list.addItem(it)
        self.text_list.itemClicked.connect(lambda it: self.app.add_text(it.data(Qt.UserRole)))
        v.addWidget(QLabel("點一個樣式，就在目前位置加上文字："))
        v.addWidget(self.text_list, 1)
        return w

    # ------------------------------------------------------------ 轉場
    def _page_trans(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        h = QHBoxLayout()
        h.addWidget(heading("轉場"))
        h.addStretch(1)
        h.addWidget(btn("套用全部", lambda: self.app.apply_to_all("trans"), tip="把選取片段的轉場套用到全部片段"))
        v.addLayout(h)
        tip = QLabel("先選片段，再點轉場（加在片段開頭）。")
        tip.setObjectName("muted")
        v.addWidget(tip)
        self.trans_list = QListWidget()
        self.trans_list.setViewMode(QListWidget.IconMode)
        self.trans_list.setIconSize(QSize(112, 63))
        self.trans_list.setGridSize(QSize(128, 100))
        self.trans_list.setResizeMode(QListWidget.Adjust)
        self.trans_list.setMovement(QListWidget.Static)
        for name in fx.TRANSITIONS:
            it = QListWidgetItem(name)
            it.setData(Qt.UserRole, name)
            it.setIcon(QIcon(QPixmap.fromImage(_trans_icon(name))))
            self.trans_list.addItem(it)
        self.trans_list.itemClicked.connect(lambda it: self.app.set_on_selected("trans", it.data(Qt.UserRole)))
        v.addWidget(self.trans_list, 1)
        return w

    # ------------------------------------------------------------ 濾鏡
    def _page_filter(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        h = QHBoxLayout()
        h.addWidget(heading("濾鏡"))
        h.addStretch(1)
        h.addWidget(btn("套用全部", lambda: self.app.apply_to_all("filter"), tip="把選取片段的濾鏡套用到全部片段"))
        v.addLayout(h)
        v.addWidget(cat_bar(["全部"] + list(fx.FILTER_CATS), self._filter_cat, 4))
        self.filter_list = QListWidget()
        self.filter_list.setViewMode(QListWidget.IconMode)
        self.filter_list.setIconSize(QSize(116, 65))
        self.filter_list.setGridSize(QSize(130, 100))
        self.filter_list.setResizeMode(QListWidget.Adjust)
        self.filter_list.setMovement(QListWidget.Static)
        for name in fx.FILTERS:
            it = QListWidgetItem(name)
            it.setData(Qt.UserRole, name)
            self.filter_list.addItem(it)
        self.filter_list.itemClicked.connect(lambda it: self.app.set_on_selected("filter", it.data(Qt.UserRole)))
        v.addWidget(self.filter_list, 1)
        return w

    # ------------------------------------------------------------ 特效
    def _page_effect(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(heading("特效"))
        self.effect_list = QListWidget()
        self.effect_list.setViewMode(QListWidget.IconMode)
        self.effect_list.setIconSize(QSize(116, 65))
        self.effect_list.setGridSize(QSize(130, 100))
        self.effect_list.setResizeMode(QListWidget.Adjust)
        self.effect_list.setMovement(QListWidget.Static)
        for name in fx.EFFECTS:
            it = QListWidgetItem(name)
            it.setData(Qt.UserRole, name)
            self.effect_list.addItem(it)
        self.effect_list.itemClicked.connect(lambda it: self.app.set_on_selected("effect", it.data(Qt.UserRole)))
        v.addWidget(self.effect_list, 3)
        v.addWidget(heading("動態（放大縮小、移動）"))
        self.motion_list = QListWidget()
        self.motion_list.setViewMode(QListWidget.IconMode)
        self.motion_list.setGridSize(QSize(120, 46))
        self.motion_list.setResizeMode(QListWidget.Adjust)
        self.motion_list.setMovement(QListWidget.Static)
        for name in fx.MOTIONS:
            it = QListWidgetItem(name)
            it.setData(Qt.UserRole, name)
            it.setTextAlignment(Qt.AlignCenter)
            self.motion_list.addItem(it)
        self.motion_list.itemClicked.connect(lambda it: self.app.set_on_selected("motion", it.data(Qt.UserRole)))
        v.addWidget(self.motion_list, 1)
        return w

    def set_recording(self, on):
        self.b_rec.setText("■ 停止錄音" if on else "● 錄音旁白")
        self.b_rec.setStyleSheet("background:#C0392B;color:white;font-weight:bold;" if on else "")

    def _filter_cat(self, cat):
        names = set(fx.FILTERS) if cat == "全部" else set(fx.FILTER_CATS.get(cat, []))
        for i in range(self.filter_list.count()):
            it = self.filter_list.item(i)
            it.setHidden(it.data(Qt.UserRole) not in names)

    def selected_media(self):
        return [i.data(Qt.UserRole) for i in self.media_list.selectedItems()]

    # ------------------------------------------------------------ 音效
    def _page_sfx(self):
        from . import sfx
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(heading("音效"))
        tip = QLabel("點一下試聽，雙擊（或按下面的按鈕）加到播放位置。全部是程式做的，沒有版權問題。")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        v.addWidget(tip)
        self.sfx_list = QListWidget()
        v.addWidget(cat_bar(["全部"] + sfx.CATS, lambda c: _filter_list(self.sfx_list, set(sfx.names(c))), 4))
        for n in sfx.names():
            it = QListWidgetItem(f"♪  {n}　（{sfx.SFX[n][0]}）")
            it.setData(Qt.UserRole, n)
            self.sfx_list.addItem(it)
        self.sfx_list.itemClicked.connect(lambda it: self.app.preview_sfx(it.data(Qt.UserRole)))
        self.sfx_list.itemDoubleClicked.connect(lambda it: self.app.add_sfx(it.data(Qt.UserRole)))
        v.addWidget(self.sfx_list, 1)
        v.addWidget(btn("＋ 加到播放位置", lambda: self.sfx_list.currentItem() and
                        self.app.add_sfx(self.sfx_list.currentItem().data(Qt.UserRole)), "gold"))
        return w

    # ------------------------------------------------------------ 字卡
    def _page_cards(self):
        from . import cards
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(heading("字卡"))
        tip = QLabel("片頭、片尾名單、人名條、說明標註…滑鼠移上去會播放動畫，點一下加到播放位置。")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        v.addWidget(tip)
        self.card_grid = AnimGrid(lambda n, t, W, H: cards.render(n, t * cards.default_dur(n), cards.default_dur(n), W, H),
                                  cards.names(), bg="dark")
        v.addWidget(cat_bar(["全部"] + cards.CATS, lambda c: _filter_list(self.card_grid, set(cards.names(c)))))
        self.card_grid.itemClicked.connect(lambda it: self.app.add_card(it.data(Qt.UserRole)))
        v.addWidget(self.card_grid, 1)
        return w

    # ------------------------------------------------------------ 元素
    def _page_elements(self):
        from . import elements
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(heading("元素"))
        tip = QLabel("會動的光效、粒子、邊框、箭頭、背景。滑鼠移上去會播放動畫，點一下加到播放位置。")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        v.addWidget(tip)
        self.elem_grid = AnimGrid(lambda n, t, W, H: elements.render(n, t * 3.0, 3.0, W, H, ""), elements.names(),
                                  bg="photo")
        v.addWidget(cat_bar(["全部"] + elements.CATS, lambda c: _filter_list(self.elem_grid, set(elements.names(c)))))
        self.elem_grid.itemClicked.connect(lambda it: self.app.add_element(it.data(Qt.UserRole)))
        v.addWidget(self.elem_grid, 1)
        return w

    def refresh_previews(self):
        """濾鏡 / 特效縮圖用目前選取片段的畫面。"""
        img = self.app.sample_frame()
        if img is None:
            img = _sample_image()
        from mvmaker.media import fit_cover
        small = fit_cover(np.ascontiguousarray(img[:, :, :3]), 116, 65)
        for i in range(self.filter_list.count()):
            it = self.filter_list.item(i)
            c = Clip("photo", "", 0, 1, filter=it.data(Qt.UserRole))
            out = fx.apply_color(small.copy(), fx.clip_color_params(c))
            it.setIcon(QIcon(QPixmap.fromImage(np_qimage(np.ascontiguousarray(out)))))
        for i in range(self.effect_list.count()):
            it = self.effect_list.item(i)
            out = fx.apply_effect(small.copy(), it.data(Qt.UserRole), 0.5, 3.0)
            it.setIcon(QIcon(QPixmap.fromImage(np_qimage(np.ascontiguousarray(out)))))

    # ------------------------------------------------------------ AI
    def _page_ai(self):
        outer = QScrollArea()
        outer.setWidgetResizable(True)
        outer.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.setFrameShape(QFrame.NoFrame)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(8)
        a = self.app

        def group(title, items):
            v.addWidget(heading(title))
            for text, tip, fn in items:
                b = btn(text, fn, "ai", tip)
                b.setMinimumHeight(48)
                v.addWidget(b)

        group("一鍵完成", [
            ("✦ 一鍵做 MV", "選歌、歌詞、照片影片，自動排好整支 MV（字幕、轉場、跟著節拍）", a.ai_mv),
            ("✦ 歌詞自動對時間", "把字幕軌的歌詞（或匯入的 txt）自動對準歌聲", a.ai_lyrics),
            ("✦ 語音自動產生字幕", "聽影片或旁白說的話，自動打成字幕", a.ai_subtitles),
        ])
        group("聲音", [
            ("人聲 / 伴奏分離", "把選取的歌曲分成人聲和伴奏兩軌", a.ai_separate),
            ("降噪（去除雜音）", "選取的片段開啟降噪", lambda: a.set_on_selected("denoise", True)),
            ("AI 人聲降噪", "說話的影片去掉背景噪音，只留人聲（RNNoise）", lambda: a.set_on_selected("denoise_ai", True)),
            ("刪除沒聲音的段落", "自動剪掉選取片段裡安靜的地方", a.ai_silence),
            ("跟著節拍剪", "偵測音樂節拍，照片影片的切換點對齊拍子", a.ai_beats),
        ])
        group("畫面", [
            ("自動調色", "自動調整選取片段的亮度、對比、色溫", a.ai_autocolor),
            ("防手震", "穩定選取的影片（需要一點時間）", a.ai_stabilize),
            ("人臉追蹤裁切（直式）", "直式影片自動跟著人臉移動畫面", a.ai_reframe),
            ("人像去背", "選取的照片 / 影片把人物去背", lambda: a.set_on_selected("bg_remove", True)),
            ("場景偵測切段", "長影片在換場景的地方自動剪開", a.ai_scenes),
            ("智慧挑片段（本機）", "從長影片挑出清楚、有人、穩定的好片段", a.ai_highlights),
            ("精華短片（長片剪成短片）", "長影片自動剪成 15 秒～3 分鐘的精華，可以再改成直式", a.ai_highlight_reel),
            ("畫質增強（AI 放大）", "模糊、小張的照片或影片變清楚（影片很慢）", a.ai_enhance),
            ("平滑慢動作（補影格）", "慢動作不卡頓：用光流補出中間的畫面", a.ai_smooth_slow),
            ("動態追蹤", "文字或貼圖跟著畫面裡的東西移動", a.ai_motion_track),
            ("色彩比對", "讓選取的片段變成跟參考片段一樣的顏色", a.ai_color_match),
            ("美顏", "選取片段磨皮、美白（右邊可以調強度）", lambda: a.set_many({"beauty_smooth": 0.5, "beauty_white": 0.3})),
            ("天空替換", "把天空換成藍天白雲（右邊可以換其他天空）", lambda: a.set_on_selected("sky", "藍天白雲")),
            ("預覽代理檔（4K 順暢）", "大影片先做小檔給預覽用，輸出時還是用原檔", a.make_proxies),
        ])
        v.addWidget(heading("Claude（看懂內容）"))
        self.claude_task = QComboBox()
        from .ai_claude import TASKS
        self.claude_task.addItems(list(TASKS))
        self.claude_task.wheelEvent = lambda e: e.ignore()
        v.addWidget(self.claude_task)
        self.claude_req = QPlainTextEdit()
        self.claude_req.setPlaceholderText("想怎麼剪？例如：副歌的照片換快一點、片頭加「Lucy 一家回台」")
        self.claude_req.setFixedHeight(80)
        v.addWidget(self.claude_req)
        b1 = btn("① 匯出 AI 交換包（用 Pro 方案，不另外收費）",
                 lambda: a.claude_pack(self.claude_task.currentText(), self.claude_req.toPlainText()), "ai",
                 "存成 zip，拖到 claude.ai 對話裡請 Claude 幫忙")
        b2 = btn("② 匯入 AI 回覆", a.claude_import, "ai", "Claude 回給你的 AI回覆.json")
        b3 = btn("③ 直接送給 Claude（要 API 金鑰）",
                 lambda: a.claude_api(self.claude_task.currentText(), self.claude_req.toPlainText()), "ai")
        for b in (b1, b2, b3):
            b.setMinimumHeight(48)
            v.addWidget(b)
        v.addStretch(1)
        outer.setWidget(w)
        return outer


# ---------------------------------------------------------------- 圖示
def _media_thumb(path, kind):
    from mvmaker.media import fit_cover, video_frame, probe
    if kind == "photo":
        from .engine import load_picture
        img = load_picture(path, 400)[:, :, :3]
    elif kind == "video":
        img = video_frame(path, min(1.0, (probe(path)["duration"] or 2) / 3), 320)
        if img is None:
            return None
    else:
        from .audio import peaks
        pk = peaks(path)
        img = np.full((84, 150, 3), (31, 107, 79), np.uint8)
        if len(pk) > 2:
            xs = np.linspace(0, len(pk) - 1, 150).astype(int)
            for x, i in enumerate(xs):
                h = int(pk[i] * 34)
                img[42 - h:42 + h, x] = (150, 240, 200)
    out = fit_cover(img, 150, 84)
    if kind in ("video", "audio"):
        d = probe(path)["duration"]
        txt = fmt_time(d)[:-2] if d else ""
        cv2.rectangle(out, (150 - 52, 84 - 20), (150, 84), (0, 0, 0), -1)
        cv2.putText(out, txt, (150 - 49, 84 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 1, cv2.LINE_AA)
    return np_qimage(np.ascontiguousarray(out))


def _sample_image():
    h, w = 158, 280
    y = np.linspace(0, 1, h)[:, None]
    sky = (np.array([90, 150, 220]) * (1 - y) + np.array([250, 190, 120]) * y)
    img = np.repeat(sky[:, None, :], w, axis=1)
    img = img.reshape(h, w, 3)
    img[int(h * 0.62):] = (60, 120, 70)
    cv2.circle(img, (int(w * 0.72), int(h * 0.35)), 22, (255, 230, 150), -1)
    pts = np.array([[0, int(h * 0.62)], [w * 0.3, h * 0.3], [w * 0.55, h * 0.62]], np.int32)
    cv2.fillPoly(img, [pts], (70, 90, 110))
    return np.ascontiguousarray(img.astype(np.uint8))


def _trans_icon(name):
    W, H = 120, 68
    a = np.zeros((H, W, 3), np.uint8)
    a[:] = (47, 95, 158)
    cv2.putText(a, "A", (46, 46), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 255), 2, cv2.LINE_AA)
    b = np.zeros((H, W, 3), np.uint8)
    b[:] = (232, 184, 74)
    cv2.putText(b, "B", (46, 46), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (40, 30, 0), 2, cv2.LINE_AA)
    if name == "無":
        out = b
    else:
        out, _ = fx.transition(name, (a, None), (b, None), 0.45, W, H)
    return np_qimage(np.ascontiguousarray(out))


def _style_icon(name):
    c = Clip("text", "", 0, 1, text="文字樣式", font_size=150)
    for k, v in TEXT_STYLES[name].items():
        setattr(c, k, v)
    arr = render_text(c, 360)
    W, H = 150, 70
    bg = np.zeros((H, W, 4), np.uint8)
    bg[:] = (55, 60, 70, 255)
    h, w = arr.shape[:2]
    s = min((W - 8) / w, (H - 8) / h)
    sm = cv2.resize(arr, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA)
    y, x = (H - sm.shape[0]) // 2, (W - sm.shape[1]) // 2
    a = sm[:, :, 3:4].astype(np.float32) / 255
    roi = bg[y:y + sm.shape[0], x:x + sm.shape[1], :3].astype(np.float32)
    bg[y:y + sm.shape[0], x:x + sm.shape[1], :3] = (roi * (1 - a) + sm[:, :, :3] * a).astype(np.uint8)
    return np_qimage(np.ascontiguousarray(bg))
