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
        tabs = [("素材", self._page_media), ("爆款", self._page_hot), ("音樂", self._page_audio), ("音效", self._page_sfx), ("文字", self._page_text),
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
        h = QGridLayout()
        h.setSpacing(4)
        h.addWidget(btn("＋ 匯入素材", self.app.import_media, "gold", "匯入影片、照片、音樂"), 0, 0)
        h.addWidget(btn("＋ 資料夾", self.app.import_folder, tip="整個資料夾一起匯入"), 0, 1)
        h.addWidget(btn("★ 挑最好的照片", self.app.pick_best_media,
                        tip="素材很多時：自動挑出最清楚、有人臉笑臉、不重複的幾張，選取起來給範本用"), 1, 0, 1, 2)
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
        self.media_list.itemClicked.connect(lambda it: media_kind(it.data(Qt.UserRole)) in ("video", "photo")
                                            and self.app.show_demo("media", it.data(Qt.UserRole)))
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
        from .stickers import STICKERS
        w = self._fx_page("貼圖", [("貼圖", "sticker", STICKERS, None,
                                    "雙擊加在播放位置；在預覽畫面上可以拖曳位置、拉角落放大縮小。")])
        w.layout().addWidget(btn("＋ 用自己的圖", self.app.add_own_sticker, tip="PNG 透明背景的圖片最好看"))
        self.sticker_grid = w.grids[0]
        return w

    # ------------------------------------------------------------ 範本
    def _page_template(self):
        from .templates import TEMPLATES, TEMPLATE_CATS, QUICK
        from .tpl2 import PRO, PRO_CATS
        cats = {c: [n for n, t in TEMPLATES.items() if t["cat"] == c] for c in TEMPLATE_CATS if c != "全部"}
        pro_names = [n for n, t in PRO.items() if not t.get("hot")]      # 爆款範本在自己的頁
        pcats = {c: [n for n in pro_names if PRO[n]["cat"] == c] for c in PRO_CATS}
        pcats = {c: v for c, v in pcats.items() if v}
        w = self._fx_page("範本", [
            ("一鍵成片", "pro", pro_names, pcats,
             "像剪映、Filmora 的範本：每一段都有運鏡、變速、節拍重擊、拼貼、大字。"
             "用「素材」裡的照片影片和音樂自動做成整支影片。先點一下看示範，滿意就雙擊。"),
            ("風格範本", "template", list(TEMPLATES), cats,
             "一鍵換整支影片的風格：濾鏡、色彩、轉場、動態、片頭片尾、元素。不喜歡按「復原」或換別的。"),
        ])
        self.pro_grid, self.tpl_grid = w.grids
        self.quick_grid = self.pro_grid
        from . import autopanel
        self.auto_card = autopanel.build(self.app, btn, heading)
        w.layout().insertWidget(1, self.auto_card)
        return w

    # ------------------------------------------------------------ 爆款
    def _page_hot(self):
        from .hot import HOT, HOT_CATS, need_text
        cats = {c: [n for n, t in HOT.items() if t["cat"] == c] for c in HOT_CATS}
        w = self._fx_page("爆款範本", [
            ("爆款", "hot", list(HOT), cats,
             "照剪映、CapCut、抖音、Filmora 最紅的格式做的：照片牆、九宮格、取景框、日記本、今昔對比、倒數、速度卡點…"
             "每一款都有自己的示範素材。點一下看示範，示範下面「剪同款」放素材、做成影片。")])
        self.hot_grid = w.grids[0]
        # 搜尋：打字就篩選（例如：生日、九宮格、慢動作）
        from PySide6.QtWidgets import QLineEdit
        self.hot_search = QLineEdit()
        self.hot_search.setPlaceholderText("搜尋範本，例如：生日、九宮格、慢動作")
        self.hot_search.setClearButtonEnabled(True)

        def _filt(txt):
            t = txt.strip()
            self.hot_grid.filter_names(None if not t else
                                       {n for n, h in HOT.items() if t in n or t in h["desc"] or t in h["cat"]})
        self.hot_search.textChanged.connect(_filt)
        w.layout().insertWidget(1, self.hot_search)
        for n, it in self.hot_grid._items.items():
            it.setToolTip(f"{n}\n{HOT[n]['desc']}\n{need_text(n)}\n點一下看示範，雙擊用全部素材做")
        return w

    # ------------------------------------------------------------ 會動的格子頁（共用）
    def _fx_page(self, title, sections, top_buttons=()):
        """sections：[(分段名稱, kind, 名稱清單, 分類 dict 或 None, 說明)]。
        每一格都會動；點一下中間播放示範，雙擊套用，也可以拖到時間軸。"""
        from .fxgrid import FxGrid
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        h = QHBoxLayout()
        h.addWidget(heading(title))
        h.addStretch(1)
        for text, fn, tip in top_buttons:
            h.addWidget(btn(text, fn, tip=tip))
        v.addLayout(h)
        w.seg_changed = []
        stack = QStackedWidget()
        grids = []
        cat_stack = QStackedWidget()
        tips = []
        for label, kind, names, cats, tip in sections:
            g = FxGrid(kind, names)
            g.preview.connect(self.app.show_demo)
            g.activate.connect(self.app.fx_apply)
            stack.addWidget(g)
            grids.append(g)
            if cats:
                allc = ["全部", "★ 我的最愛", "最近用過"] + list(cats)

                def _pick(c, g=g, cats=cats):
                    if c == "全部":
                        g.filter_names(None)
                    elif c == "最近用過":
                        from .fxgrid import recents
                        rc = set(recents(g.kind))
                        g.filter_names(rc)
                        if not rc:
                            self.app.say("還沒有用過這一頁的東西", "warn")
                    elif c == "★ 我的最愛":
                        fv = set(g.favs())
                        g.filter_names(fv)
                        if not fv:
                            self.app.say("還沒有我的最愛：在格子上按右鍵 →「★ 加到我的最愛」", "warn")
                    else:
                        g.filter_names(set(cats[c]))
                cb = cat_bar(allc, _pick)
            else:
                cb = QWidget()
                cb.setFixedHeight(0)
            cat_stack.addWidget(cb)
            tips.append(tip)
        tip_lab = QLabel(tips[0] if tips else "")
        tip_lab.setObjectName("muted")
        tip_lab.setWordWrap(True)
        if len(sections) > 1:
            seg = QGridLayout()
            seg.setSpacing(4)
            grp = QButtonGroup(w)
            longest = max(len(sec[0]) for sec in sections)
            per = 2 if (len(sections) == 4 or len(sections) > 4 or longest > 4) else min(3, len(sections))
            for i, sec in enumerate(sections):
                b = QPushButton(sec[0])
                b.setObjectName("seg")
                b.setCheckable(True)
                b.setCursor(Qt.PointingHandCursor)
                grp.addButton(b, i)
                seg.addWidget(b, i // per, i % per)
            grp.button(0).setChecked(True)

            def sw(i):
                for fn in w.seg_changed:
                    fn(i)
                stack.setCurrentIndex(i)
                cat_stack.setCurrentIndex(i)
                tip_lab.setText(tips[i])
                cat_stack.setFixedHeight(cat_stack.currentWidget().sizeHint().height() if sections[i][3] else 0)
            grp.idClicked.connect(sw)
            v.addLayout(seg)
        v.addWidget(cat_stack)
        cat_stack.setFixedHeight(cat_stack.currentWidget().sizeHint().height() if sections[0][3] else 0)
        how = QLabel("點一下看示範・示範下面「剪同款」做成影片" if sections[0][1] == "hot"
                     else "點一下看示範・雙擊套用・可拖到時間軸")
        how.setObjectName("gold_note")
        how.setWordWrap(True)
        how.setToolTip(tips[0] if tips else "")
        v.addWidget(how)
        tip_lab.hide()          # 說明改放在中間的示範畫面下面（省空間，多放幾格）
        v.addWidget(stack, 1)
        w.grids = grids
        return w

    def _media_menu(self, pos):
        it = self.media_list.itemAt(pos)
        if not it:
            return
        paths = [i.data(Qt.UserRole) for i in self.media_list.selectedItems()] or [it.data(Qt.UserRole)]
        m = QMenu(self)
        m.addAction("加到時間軸（播放位置）", lambda: self.app.add_media_at(paths, None, None))
        m.addAction("插入（後面的片段往後推）　Shift+I", lambda: self.app.insert_media(paths))
        m.addAction("覆蓋（蓋掉播放位置那一段）　Shift+O", lambda: self.app.overwrite_media(paths))
        m.addAction("加到最後面", lambda: self.app.append_media(paths))
        m.addAction("加到新軌道", lambda: self.app.media_new_track(paths))
        m.addAction("預覽", lambda: self.app.show_demo("media", paths[0]))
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
        h = QGridLayout()
        h.setSpacing(4)
        h.addWidget(btn("＋ 匯入音樂", self.app.import_media, "gold"), 0, 0)
        h.addWidget(btn("♪ 產生配樂", self.app.make_music,
                        tip="沒有音樂時：電腦自己產生一首背景音樂（6 種風格，長度跟影片一樣，沒有版權問題）"), 0, 1)
        h.addWidget(btn("♪ 剪接點對齊拍子", self.app.snap_cuts_to_beats,
                        tip="主軌上每個剪接點移到最近的拍子上（自己剪的影片也能卡點），後面的片段跟著移"), 1, 0, 1, 2)
        v.addLayout(h)
        self.audio_list = MediaList(icon_mode=False)
        self.audio_list.itemDoubleClicked.connect(lambda it: self.app.add_media_at([it.data(Qt.UserRole)], None, None))
        self.audio_list.setFixedHeight(140)
        v.addWidget(self.audio_list)
        from .songpanel import SongPanel
        self.song_panel = SongPanel(self.app, btn, heading)
        v.addWidget(self.song_panel)
        v.addSpacing(6)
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
        self.tts_voice.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.tts_voice.setMinimumContentsLength(6)
        h2.addWidget(self.tts_voice, 1)
        v.addLayout(h2)
        v.addWidget(btn("產生旁白", lambda: self.app.ai_tts(self.tts_text.toPlainText(), self.tts_voice.currentText()), "gold"))
        tip = QLabel("台灣口音語音需要網路；沒有網路時會用 Windows 內建語音。")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        v.addWidget(tip)
        return w

    # ------------------------------------------------------------ 文字
    def _page_text(self):
        from . import textanim as TA
        w = self._fx_page("文字與字幕", [
            ("樣式", "style", list(TEXT_STYLES), None, "雙擊：在播放位置加上這個樣式的文字；有選文字時是換樣式。"),
            ("進場動畫", "text_in", [n for n in TA.ALL_IN if n != "無"], None, "雙擊：套用到選取的文字（沒選就加一段新文字）。"),
            ("出場動畫", "text_out", [n for n in TA.ALL_OUT if n != "無"], None, "雙擊：套用到選取的文字。"),
            ("循環動畫", "text_loop", [n for n in TA.ALL_LOOP if n != "無"], None, "文字一直在動（呼吸、波浪…）。雙擊套用到選取的文字。"),
        ])
        v = w.layout()
        h2 = QGridLayout()
        h2.setSpacing(4)
        h2.addWidget(btn("字幕表（整批編輯）", self.app.open_subs, "gold", tip="像 Excel 一樣編輯全部字幕：時間、文字、雙語、樣式"), 0, 0)
        h2.addWidget(btn("匯入字幕檔", self.app.import_subtitles, tip="SRT、VTT、LRC、ASS、TXT"), 1, 0)
        v.insertLayout(1, h2)
        self.text_grids = w.grids
        return w

    # ------------------------------------------------------------ 轉場
    def _page_trans(self):
        from . import fx2
        names = [n for n in fx.TRANSITIONS if n != "無"]
        w = self._fx_page("轉場", [("轉場", "trans", names, None,
                                    "轉場加在片段的開頭（和前一段之間）。雙擊套用到選取的片段，或直接拖到片段上。")],
                          [("套用全部", lambda: self.app.apply_to_all("trans"), "把選取片段的轉場套用到全部片段")])
        self.trans_grid = w.grids[0]
        return w

    # ------------------------------------------------------------ 濾鏡
    def _page_filter(self):
        names = [n for n in fx.FILTERS if n != "無"]
        cats = {c: [n for n in v if n in fx.FILTERS] for c, v in fx.FILTER_CATS.items()}
        w = self._fx_page("濾鏡", [("濾鏡", "filter", names, cats,
                                    "金線左邊是套用後、右邊是原圖。雙擊套用到選取的片段，或拖到片段上。")],
                          [("套用全部", lambda: self.app.apply_to_all("filter"), "把選取片段的濾鏡套用到全部片段")])
        self.filter_grid = w.grids[0]
        return w

    # ------------------------------------------------------------ 特效
    def _page_effect(self):
        from .ai3d import PHOTO3D as _P3D, PERSON_FX as _PFX
        from .signature import NAMES as _SIG
        w = self._fx_page("特效與動畫", [
            ("特效", "effect", [n for n in fx.EFFECTS if n != "無"], None, "雙擊套用到選取的影片照片，或拖到片段上。"),
            ("動態", "motion", [n for n in fx.MOTIONS if n != "無"], None, "照片慢慢放大、移動（運鏡）。"),
            ("進場動畫", "anim_in", [n for n in fx.CLIP_ANIMS_IN if n != "無"], None, "片段出現的方式（子母畫面、貼圖最常用）。"),
            ("出場動畫", "anim_out", [n for n in fx.CLIP_ANIMS_OUT if n != "無"], None, "片段消失的方式。"),
            ("招牌鏡頭", "sig", [n for n in _SIG if n != "無"], None,
             "剪映熱門的「哇」鏡頭：字在人物後面、定格人物介紹、拍立得、雜誌封面、手機框、分屏卡點、人物分身、寬銀幕。"
             "右邊可以改上面的字。"),
            ("AI 3D 照片", "photo3d", [n for n in _P3D if n != "無"], None,
             "AI 算出照片的遠近，前景背景分開移動（剪映的 3D 推鏡）。第一次用會下載 AI 模型約 66MB。"),
            ("AI 人物特效", "person", [n for n in _PFX if n != "無"], None,
             "AI 把人分出來：描邊、霓虹外框、發光、背景黑白 / 模糊、人物跳出。照片和影片都可以。"),
        ])
        self.effect_grids = w.grids
        return w

    def set_recording(self, on):
        self.b_rec.setText("■ 停止錄音" if on else "● 錄音旁白")
        self.b_rec.setStyleSheet("background:#C0392B;color:white;font-weight:bold;" if on else "")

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
        w = self._fx_page("字卡", [("字卡", "card", cards.names(), {c: cards.names(c) for c in cards.CATS},
                                    "片頭、電影片頭片尾名單、人名條、說明標註…雙擊加到播放位置，或拖到時間軸。")])
        self.card_grid = w.grids[0]
        return w

    def _page_elements(self):
        from . import elements, packs
        w = self._fx_page("元素", [("元素", "element", elements.names(), {c: elements.names(c) for c in elements.CATS},
                                    "會動的光效、粒子、邊框、箭頭、背景。雙擊加到播放位置，或拖到時間軸。"),
                                   ("我的素材包", "pack", [packs.label(p) for p in packs.files()], None,
                                    "自己下載的真實光效影片（漏光、灰塵、散景、粒子…，Pexels / Mixkit 免費）。"
                                    "放進素材包資料夾就會出現；專業範本也會自動改用它們。")])
        self.elem_grid, self.pack_grid = w.grids
        row = QHBoxLayout()
        row.setSpacing(4)
        row.addWidget(btn("📁 換資料夾", self.app.pack_choose_dir, tip="選放光效影片的資料夾"))
        row.addWidget(btn("開啟資料夾", self.app.pack_open_dir, tip="在檔案總管打開素材包資料夾"))
        row.addWidget(btn("⟳ 重新讀取", self.refresh_packs, tip="加了新影片後按這裡"))
        row.addStretch(1)
        row2 = QHBoxLayout()
        row2.setSpacing(4)
        b_rec = btn("⬇ 推薦下載 ▾", tip="打開免費素材網站（Mixkit、Pexels），下載後放進素材包資料夾")
        from PySide6.QtWidgets import QMenu
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        m = QMenu(b_rec)
        for lab, u1, u2 in packs.RECOMMEND:
            sub = m.addMenu(lab)
            sub.addAction("Mixkit（免費）", lambda u=u1: QDesktopServices.openUrl(QUrl(u)))
            sub.addAction("Pexels（免費）", lambda u=u2: QDesktopServices.openUrl(QUrl(u)))
        b_rec.setMenu(m)
        row2.addWidget(b_rec)
        row2.addStretch(1)
        self.pack_row = QWidget()
        pv = QVBoxLayout(self.pack_row)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(2)
        pv.addLayout(row)
        pv.addLayout(row2)
        note = QLabel("把網路下載的光效影片（Pexels、Mixkit 搜尋 light leak、dust、bokeh、particles）放進資料夾")
        note.setObjectName("muted")
        note.setWordWrap(True)
        pv.addWidget(note)
        self.pack_row.setVisible(False)
        w.layout().insertWidget(w.layout().count() - 1, self.pack_row)
        w.seg_changed.append(lambda i: self.pack_row.setVisible(i == 1))
        return w

    def refresh_packs(self):
        from . import packs
        names = [packs.label(p) for p in packs.files()]
        self.pack_grid.set_names(names)
        self.app.say(f"素材包：{len(names)} 個影片（{packs.pack_dir()}）" if names else
                     f"素材包資料夾裡還沒有影片：{packs.pack_dir()}", "warn" if not names else "")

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
                b.setMinimumHeight(64 if "\n" in text else 48)
                v.addWidget(b)

        bw = btn("影片精靈", a.wizard_open, "gold", "選一個資料夾（旅遊、聚會、工作專案…），自動分段、挑好照片、配音樂，做成影片專案")
        bw.setMinimumHeight(46)
        self.wizard_btn = bw
        v.addWidget(bw)
        self.helper_btns = {}
        note = QLabel("按一下套用，再按一下改回；沒選片段 = 全部。按鈕下面的小字是快速鍵。")
        note.setObjectName("muted")
        note.setWordWrap(True)
        v.addWidget(note)
        for title, items in HELPERS:                       # v4.12：小幫手（原本只能按快速鍵）
            v.addWidget(heading(title))
            bs = []
            for name, key, meth, tip in items:
                fn = getattr(a, meth, None)
                b = HelperButton(name, key, fn, tip)
                b.setEnabled(fn is not None)
                self.helper_btns[name] = b
                bs.append(b)
            hg = HelperGrid(bs, self.helper_btns)            # 每一組都用全部按鈕算要不要兩欄（各組一樣寬）
            v.addWidget(hg)
        group("一鍵完成（原本的）", [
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
            ("去掉晃動／模糊的段落", "選取的影片（沒選就是主軌）自動剪掉手震、失焦糊掉、太暗的地方，後面接上來", a.ai_cut_bad),
            ("精華短片\n（長片剪成短片）", "長影片自動剪成 15 秒～3 分鐘的精華，可以再改成直式", a.ai_highlight_reel),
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
        b1 = btn("① 匯出 AI 交換包\n（Pro 方案不另收費）",
                 lambda: a.claude_pack(self.claude_task.currentText(), self.claude_req.toPlainText()), "ai",
                 "存成 zip，拖到 claude.ai 對話裡請 Claude 幫忙")
        b2 = btn("② 匯入 AI 回覆", a.claude_import, "ai", "Claude 回給你的 AI回覆.json")
        b3 = btn("③ 直接送給 Claude\n（要 API 金鑰）",
                 lambda: a.claude_api(self.claude_task.currentText(), self.claude_req.toPlainText()), "ai")
        b1.setMinimumHeight(64)                             # 兩行字（以前一行太長，整頁被撐寬、右邊被切掉）
        b3.setMinimumHeight(64)
        for b in (b1, b2, b3):
            b.setMinimumHeight(max(48, b.minimumHeight()))
            v.addWidget(b)
        b3.setVisible(bool(getattr(a.cfg, "api_key", "")))     # 付費 API：設定裡有填金鑰才出現
        self.api_buttons = [b3]
        v.addStretch(1)
        outer.setWidget(w)
        return outer


# ---------------------------------------------------------------- 一鍵AI 頁的小幫手（v4.12）
# (名字, 快速鍵, 主視窗方法, 說明)；每一顆都是「按一下套用、再按一下改回」或「找出來選起來」
HELPERS = [
    ("照片小幫手：修畫面", [
        ("一鍵 AI 修圖", "Alt+Shift+A", "ai_autofix_toggle", "白平衡、去霧、補光、降噪、清晰、鮮豔一次做完，每樣只動需要的（沒選 = 全部）"),
        ("AI 補光", "Ctrl+Shift+A", "backlight_fix_toggle", "逆光人臉、太暗、天空過曝自動補光（沒選 = 全部）"),
        ("AI 白平衡", "Alt+Shift+W", "white_balance_toggle", "偏黃、偏藍、偏綠自動調回自然的顏色"),
        ("AI 清晰", "Alt+Shift+S", "ai_sharpen_toggle", "有點糊的照片影片自動加銳利"),
        ("AI 去霧", "Alt+Shift+H", "dehaze_toggle", "霧濛濛、灰灰白白的畫面拉回清楚"),
        ("AI 降噪", "Alt+Shift+N", "ai_denoise_toggle", "夜景、暗處的顆粒變乾淨"),
        ("AI 鮮豔", "Alt+Shift+V", "vivid_toggle", "灰灰淡淡的照片顏色變漂亮"),
        ("自然美顏", "Alt+Shift+B", "beauty_toggle", "有人臉的照片影片輕輕磨皮提亮"),
        ("拍歪轉正", "Ctrl+Shift+L", "level_horizon_toggle", "拍歪的照片自動轉正"),
        ("裁掉黑邊", "Ctrl+Shift+W", "black_bars_toggle", "自動裁掉影片、照片的黑邊"),
    ]),
    ("照片小幫手：人臉整理", [
        ("臉部對齊", "Alt+Shift+F", "face_align_toggle", "每張照片的兩隻眼睛在同一個位置、一樣大（孩子長大影片）"),
        ("對準人臉", "Ctrl+Shift+F", "face_crop_toggle", "照片填滿時不切到頭"),
        ("推近人臉", "Ctrl+Shift+P", "face_push_toggle", "照片慢慢推近人臉"),
        ("人臉馬賽克", "Alt+Shift+M", "face_mosaic_toggle", "自動找出人臉打馬賽克（再按改模糊，第三次拿掉）"),
        ("直式並排", "Alt+Shift+P", "portrait_pair_toggle", "橫式影片裡的直式照片兩張兩張並排"),
        ("挑連拍", "Ctrl+Shift+D", "burst_best", "連拍挑最好的一張，其他選起來"),
        ("找拍糊的", "Ctrl+Alt+J", "select_blurry", "找出拍糊的照片並選起來"),
        ("找曝光壞的", "Ctrl+Shift+U", "select_bad_exposure", "找出全黑、白掉的照片並選起來"),
        ("分散相似照片", "Ctrl+Shift+V", "spread_similar", "很像的照片不要排在一起"),
        ("照片智慧長度", "Ctrl+Alt+P", "smart_durations", "人多、細節多的看久一點（總長不變）"),
    ]),
    ("音樂小幫手", [
        ("卡點閃光", "Ctrl+Shift+H", "flash_beats_toggle", "副歌、爆點的強拍加白光閃"),
        ("剪接點對齊拍子", "音樂頁", "snap_cuts_to_beats", "主軌的剪接點對齊音樂拍子"),
        ("音樂配影片長度", "Ctrl+Shift+E", "music_remix_toggle", "音樂中間自動拿掉小節，結尾剛好配影片"),
        ("跟音樂快慢", "Ctrl+Shift+T", "rhythm_durations", "副歌照片換快、前奏慢"),
        ("文字對齊拍子", "Ctrl+Shift+Y", "text_beat_toggle", "標題、字卡的出現和消失對齊拍子"),
        ("精彩處慢動作", "Ctrl+Shift+N", "slowmo_peak_toggle", "影片最精彩的一刻自動慢動作"),
    ]),
]


class HelperGrid(QWidget):
    """小幫手按鈕格：放得下就兩欄（一樣寬），面板太窄就改一欄，字不會被切掉。"""

    def __init__(self, buttons, peers=None):
        super().__init__()
        self.buttons = buttons
        self.peers = peers if peers is not None else {}
        self.cols = 0
        self.g = QGridLayout(self)
        self.g.setContentsMargins(0, 0, 0, 0)
        self.g.setHorizontalSpacing(6)
        self.g.setVerticalSpacing(6)
        self._place(2)

    def _need2(self):
        return 2 * max(b.sizeHint().width() for b in list(self.buttons) + list(self.peers.values())) + 6

    def _place(self, cols):
        if cols == self.cols:
            return
        self.cols = cols
        for b in self.buttons:
            self.g.removeWidget(b)
        for i, b in enumerate(self.buttons):
            self.g.addWidget(b, i // cols, i % cols)
        for c in range(2):
            self.g.setColumnStretch(c, 1 if c < cols else 0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place(2 if e.size().width() >= self._need2() else 1)

    def minimumSizeHint(self):
        return QSize(max(b.sizeHint().width() for b in self.buttons), super().minimumSizeHint().height())


class HelperButton(QPushButton):
    """小幫手按鈕：上面名字、下面小小的灰色快速鍵，兩欄排列一樣寬（窄的左邊面板也放得下）。"""

    def __init__(self, name, key, slot, tip):
        super().__init__()
        self.setObjectName("helper")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"{tip}\n快速鍵：{key}")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        h = QVBoxLayout(self)
        h.setContentsMargins(4, 5, 4, 5)
        h.setSpacing(0)
        self.name_lbl = QLabel(name)
        self.key_lbl = QLabel(key)
        pt = self.name_lbl.font().pointSizeF()
        if pt <= 0:
            pt = 11.0
        self.key_lbl.setStyleSheet(f"background: transparent; color: #8a8f98; font-size: {max(7.5, pt * 0.74):.1f}pt;")
        self.name_lbl.setStyleSheet("background: transparent;")
        for l in (self.name_lbl, self.key_lbl):
            l.setAttribute(Qt.WA_TransparentForMouseEvents)
            l.setAlignment(Qt.AlignCenter)
            l.setMinimumWidth(0)
            h.addWidget(l)
        self.setMinimumHeight(self.name_lbl.sizeHint().height() + self.key_lbl.sizeHint().height() + 12)
        if slot is not None:
            self.clicked.connect(lambda _=False, f=slot: f())

    def sizeHint(self):
        return QSize(max(self.name_lbl.sizeHint().width(), self.key_lbl.sizeHint().width()) + 12, self.minimumHeight())

    def minimumSizeHint(self):
        return QSize(40, self.minimumHeight())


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

