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
from .fxgrid import CardList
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


class MediaList(CardList):
    """可以拖到時間軸的素材清單（v5.3：跟其他頁一樣的縮圖卡，一排剛好排滿）。"""

    def __init__(self, icon_mode=True):
        super().__init__()
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setMinimumHeight(100)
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

        # v4.15：Filmora 式：上面一排大圖示分頁，每頁左邊分類欄、右上搜尋、右邊縮圖格
        v = QVBoxLayout()
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        lay.addLayout(v, 1)
        olds = {}
        self.pages = {}
        for name, fn in [("素材", self._page_media), ("爆款", self._page_hot), ("音樂", self._page_audio),
                         ("音效", self._page_sfx), ("文字", self._page_text), ("字卡", self._page_cards),
                         ("轉場", self._page_trans), ("濾鏡", self._page_filter), ("特效", self._page_effect),
                         ("元素", self._page_elements), ("貼圖", self._page_sticker), ("範本", self._page_template),
                         ("一鍵\nAI", self._page_ai)]:
            page = fn()
            page.setMinimumHeight(0)
            olds[name] = page
        self.old_pages = olds
        self._tidy_old_pages()
        tabbar = QFrame()
        tabbar.setObjectName("libtabs")
        tb = QHBoxLayout(tabbar)
        tb.setContentsMargins(6, 4, 6, 0)
        tb.setSpacing(0)
        self.group = QButtonGroup(self)
        self.stack = QStackedWidget()
        self.tab_pages = []
        for i, (tname, entries) in enumerate(self._tab_spec()):
            b = LibTabButton(tname)
            self.group.addButton(b, i)
            tb.addWidget(b, 1)
            tp = LibTabPage(self, tname, entries)
            self.stack.addWidget(tp)
            self.tab_pages.append(tp)
        tabbar.setFixedHeight(self.group.button(0)._h + 6)
        v.addWidget(tabbar)
        v.addWidget(self.stack, 1)
        self.stack.setMinimumHeight(0)
        self.group.idClicked.connect(self._switch)
        self.group.button(0).setChecked(True)
        # 舊的頁名（程式其他地方、自動測試用）→ 新的分頁＋側欄項目
        for ti, tp in enumerate(self.tab_pages):
            for ei, e in enumerate(tp.entries):
                self.pages.setdefault(e["old"], (ti, ei))

    def _tidy_old_pages(self):
        """舊頁裡面的標題、分段按鈕、分類選單改由新的側欄負責，藏起來（功能都還在）。"""
        for name, w in self.old_pages.items():
            for attr in ("title_lab", "segw", "cat_stack"):
                x = getattr(w, attr, None)
                if x is not None:
                    x.hide()
                    if attr == "cat_stack":
                        x.setFixedHeight(0)
        self.hot_search.hide()
        self.sfx_catbar.hide()

    def _tab_spec(self):
        """[(分頁名, [側欄項目])]；項目 = {label 名稱, old 舊頁, seg 分段, cats 分類 dict, grid 會動的格子}。"""
        from . import sfx, cards, elements
        from .hot import HOT, HOT_CATS
        from .templates import TEMPLATES, TEMPLATE_CATS
        from .tpl2 import PRO, PRO_CATS
        o = self.old_pages

        def E(label, old, seg=None, cats=None):
            w = o[old]
            grid = w.grids[seg or 0] if hasattr(w, "grids") and w.grids else None
            return {"label": label, "old": old, "seg": seg, "cats": cats, "grid": grid}
        pro_names = [n for n, t in PRO.items() if not t.get("hot")]
        return [
            ("媒體", [E("專案素材", "素材", cats={"影片": None, "照片": None, "音樂": None})]),
            ("音訊", [E("音樂", "音樂"), E("音效", "音效", cats={c: sfx.names(c) for c in sfx.CATS})]),
            ("標題", [E("文字樣式", "文字", 0), E("文字進場", "文字", 1), E("文字出場", "文字", 2), E("文字循環", "文字", 3),
                      E("字卡", "字卡", 0, {c: cards.names(c) for c in cards.CATS})]),
            ("轉場", [E("轉場", "轉場", 0, transition_cats())]),
            ("效果", [E("特效", "特效", 0), E("動態運鏡", "特效", 1), E("進場動畫", "特效", 2), E("出場動畫", "特效", 3),
                      E("招牌鏡頭", "特效", 4), E("AI 3D 照片", "特效", 5), E("AI 人物特效", "特效", 6),
                      E("元素", "元素", 0, {c: elements.names(c) for c in elements.CATS}), E("我的素材包", "元素", 1)]),
            ("濾鏡", [E("濾鏡", "濾鏡", 0, {c: [n for n in v if n in fx.FILTERS] for c, v in fx.FILTER_CATS.items()})]),
            ("貼圖", [E("貼圖", "貼圖", 0)]),
            ("範本", [E("爆款範本", "爆款", 0, {c: [n for n, t in HOT.items() if t["cat"] == c] for c in HOT_CATS}),
                      E("一鍵成片", "範本", 0, {c: v for c in PRO_CATS if (v := [n for n in pro_names if PRO[n]["cat"] == c])}),
                      E("風格範本", "範本", 1, {c: [n for n, t in TEMPLATES.items() if t["cat"] == c]
                                              for c in TEMPLATE_CATS if c != "全部"})]),
            ("AI", [E("一鍵 AI", "一鍵\nAI", cats={k: None for k in self.ai_heads})]),
        ]

    def _switch(self, i):
        self.stack.setCurrentIndex(i)
        self.group.button(i).setChecked(True)
        self.tab_pages[i].on_show()

    def show_page(self, name):
        ti, ei = self.pages.get(name, (0, 0))
        self._switch(ti)
        self.tab_pages[ti].select(ei)

    # ------------------------------------------------------------ 素材
    def _page_media(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        v.setSpacing(6)
        v.addWidget(HelperGrid([
            CardButton("匯入素材", "folder", self.app.import_media, "匯入影片、照片、音樂（也可以從檔案總管把檔案拖進來）", gold=True),
            CardButton("匯入資料夾", "folder", self.app.import_folder, "整個資料夾一起匯入"),
            CardButton("挑好照片", "star", self.app.pick_best_media,
                       "素材很多時：自動挑出最清楚、有人臉笑臉、不重複的幾張，選取起來給範本用")]))
        segw = QWidget()                          # 全部 / 影片 / 照片 / 音樂：改由左邊分類欄負責
        seg = QHBoxLayout(segw)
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
        w.segw = segw
        segw.hide()
        v.addWidget(segw)
        self.media_list = MediaList()
        self.media_list.itemDoubleClicked.connect(lambda it: self.app.add_media_at([it.data(Qt.UserRole)], None, None))
        self.media_list.itemClicked.connect(lambda it: media_kind(it.data(Qt.UserRole)) in ("video", "photo")
                                            and self.app.show_demo("media", it.data(Qt.UserRole)))
        self.media_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.media_list.customContextMenuRequested.connect(self._media_menu)
        v.addWidget(self.media_list, 1)
        self.media_list.setToolTip("雙擊加到時間軸，或直接拖到想放的軌道。也可以從檔案總管把檔案拖進來。")
        self.b_screen = CardButton("錄螢幕", "rec", self.app.toggle_screen_record, "錄下電腦畫面（再按一次停止），錄好自動匯入")
        self.b_cam = CardButton("錄鏡頭", "camera", self.app.toggle_cam_record, "用電腦的攝影機錄影（再按一次停止）")
        v.addWidget(HelperGrid([
            self.b_screen, self.b_cam,
            CardButton("調整圖層", "layers", self.app.add_adjustment_layer,
                       "一條透明的圖層：放在影片上面，下面所有畫面一起調色、套特效"),
            CardButton("分割畫面", "split", self.app.split_screen_menu, "兩格、三格、四格同時播放")], maxcols=4))
        return w

    def set_screen_recording(self, which, on):
        b = self.b_screen if which == "screen" else self.b_cam
        name = "錄螢幕" if which == "screen" else "錄鏡頭"
        b.setText(("停止" + name[1:]) if on else name)
        b.set_active(on)

    # ------------------------------------------------------------ 貼圖
    def _page_sticker(self):
        from .stickers import STICKERS
        w = self._fx_page("貼圖", [("貼圖", "sticker", STICKERS, None,
                                    "雙擊加在播放位置；在預覽畫面上可以拖曳位置、拉角落放大縮小。")])
        w.lib_buttons = [("＋ 自己的圖", self.app.add_own_sticker, "PNG 透明背景的圖片最好看")]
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
        w.layout().insertWidget(0, self.auto_card)
        self.auto_card.hide()              # v5.3：平常收起來，按搜尋框旁邊的「★ 自動成片」才打開（範本先看得到）
        w.lib_buttons = [("★ 自動成片", lambda: self.auto_card.setVisible(self.auto_card.isHidden()),
                          "用「素材」裡的照片、影片和音樂，電腦自己當導演：選風格、長度就做好（再按一次收起來）")]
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
        hw = QWidget()
        h = QHBoxLayout(hw)
        h.setContentsMargins(0, 0, 0, 0)
        w.title_lab = heading(title)
        h.addWidget(w.title_lab)
        h.addStretch(1)
        w.lib_buttons = list(top_buttons)          # 小按鈕放在搜尋框旁邊（LibTabPage）
        v.addWidget(hw)
        hw.hide()
        w.head_row = hw
        w.seg_changed = []
        w.picks = []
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
                w.picks.append(_pick)
            else:
                cb = QWidget()
                cb.setFixedHeight(0)
                w.picks.append(None)
            cat_stack.addWidget(cb)
            tips.append(tip)
        tip_lab = QLabel(tips[0] if tips else "")
        tip_lab.setObjectName("muted")
        tip_lab.setWordWrap(True)
        def sw(i):
            for fn in w.seg_changed:
                fn(i)
            stack.setCurrentIndex(i)
            cat_stack.setCurrentIndex(i)
            tip_lab.setText(tips[i])
            cat_stack.setFixedHeight(cat_stack.currentWidget().sizeHint().height() if sections[i][3] else 0)
        w.switch = sw
        w.segw = None
        if len(sections) > 1:
            segw = QWidget()
            w.segw = segw
            seg = QGridLayout(segw)
            seg.setContentsMargins(0, 0, 0, 0)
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
            w.seg_group = grp
            grp.idClicked.connect(sw)
            v.addWidget(segw)
        v.addWidget(cat_stack)
        w.cat_stack = cat_stack
        cat_stack.setFixedHeight(cat_stack.currentWidget().sizeHint().height() if sections[0][3] else 0)
        w.how = None            # v5.3：「點一下看・雙擊套用」不再佔一行，滑鼠停在縮圖上才提示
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
                ic2 = self.thumbs.get(("m", path), lambda p=path: _media_thumb(p, "audio"))
                if ic2 is not None:
                    it2.setIcon(QIcon(QPixmap.fromImage(ic2)))
                from mvmaker.media import probe
                it2.setToolTip(path)
                self.audio_list.addItem(it2)
            if want and k != want:
                continue
            it = QListWidgetItem(name)
            it.setData(Qt.UserRole, path)
            it.setToolTip(path)
            icon = self.thumbs.get(("m", path), lambda p=path, k=k: _media_thumb(p, k))
            if icon is not None:
                it.setIcon(QIcon(QPixmap.fromImage(icon)))
            self.media_list.addItem(it)
        # 音樂清單：一排就只佔一排的高度（最多兩排，再多就捲動）
        al = self.audio_list
        rows = max(1, min(2, -(-al.count() // max(1, al.cols))))
        al.setFixedHeight(rows * al.gridSize().height() + 6)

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
        v.setSpacing(6)
        self.b_rec = CardButton("錄音旁白", "mic", self.app.toggle_record,
                                "用麥克風錄旁白：影片會從播放位置開始播，邊看邊說，再按一次停止")
        v.addWidget(HelperGrid([
            CardButton("匯入音樂", "note", self.app.import_media, "把電腦裡的歌加進來", gold=True),
            CardButton("產生配樂", "wand", self.app.make_music,
                       "沒有音樂時：電腦自己產生一首背景音樂（24 種風格，長度跟影片一樣，沒有版權問題）"),
            CardButton("剪點對拍", "beat", self.app.snap_cuts_to_beats,
                       "主軌上每個剪接點移到最近的拍子上（自己剪的影片也能卡點），後面的片段跟著移"),
            self.b_rec], maxcols=4))
        self.audio_list = MediaList(icon_mode=True)          # v4.15：卡片式
        self.audio_list.itemDoubleClicked.connect(lambda it: self.app.add_media_at([it.data(Qt.UserRole)], None, None))
        self.audio_list.setFixedHeight(190)
        v.addWidget(self.audio_list)
        from .songpanel import SongPanel
        self.song_panel = SongPanel(self.app, btn, heading)
        v.addWidget(self.song_panel)
        v.addSpacing(6)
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
        v.insertWidget(0, HelperGrid([
            CardButton("字幕表", "list", self.app.open_subs, "像 Excel 一樣整批編輯全部字幕：時間、文字、雙語、樣式"),
            CardButton("匯入字幕檔", "import", self.app.import_subtitles, "SRT、VTT、LRC、ASS、TXT"),
            CardButton("AI 聽寫字幕", "mic", self.app.ai_subtitles, "聽影片或旁白說的話，自動打成字幕")]))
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
        self.b_rec.setText("停止錄音" if on else "錄音旁白")
        self.b_rec.set_active(on)

    def selected_media(self):
        return [i.data(Qt.UserRole) for i in self.media_list.selectedItems()]

    # ------------------------------------------------------------ 音效
    def _page_sfx(self):
        from . import sfx
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.sfx_list = CardList()                       # 跟其他頁一樣的縮圖卡
        self.sfx_list.setToolTip("點一下試聽，雙擊加到播放位置。全部是程式做的，沒有版權問題。")
        self.sfx_catbar = cat_bar(["全部"] + sfx.CATS, lambda c: _filter_list(self.sfx_list, set(sfx.names(c))), 4)
        v.addWidget(self.sfx_catbar)
        for n in sfx.names():
            it = QListWidgetItem(n)
            it.setData(Qt.UserRole, n)
            it.setToolTip(f"{n}（{sfx.SFX[n][0]}）\n點一下試聽，雙擊加到播放位置")
            it.setIcon(QIcon(_sound_card(sfx.SFX[n][0], n)))
            self.sfx_list.addItem(it)
        self.sfx_list.itemClicked.connect(lambda it: self.app.preview_sfx(it.data(Qt.UserRole)))
        self.sfx_list.itemDoubleClicked.connect(lambda it: self.app.add_sfx(it.data(Qt.UserRole)))
        v.addWidget(self.sfx_list, 1)
        w.lib_buttons = [("＋ 加入", lambda: self.sfx_list.currentItem() and
                          self.app.add_sfx(self.sfx_list.currentItem().data(Qt.UserRole)), "把選到的音效加到播放位置")]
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
        """AI 頁：先看到「最常用」和「照片影片有什麼問題」，要更多再按「全部 AI 功能」。"""
        self.ai_stack = QStackedWidget()
        full = self._page_ai_full()
        front = QScrollArea()
        front.setWidgetResizable(True)
        front.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        front.setFrameShape(QFrame.NoFrame)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 0, 6, 0)
        v.setSpacing(6)
        a = self.app
        wiz = CardButton("影片精靈", "wand", a.wizard_open, "選一個資料夾，自動分段、挑好照片、配音樂，做成影片", gold=True)
        many = lambda *fs: [f() for f in fs]
        common = [wiz,
                  CardButton("一鍵 AI 修圖", "sun", a.ai_autofix_toggle, "太暗、偏黃、霧霧的才會修；沒選 = 全部；再按一次改回"),
                  CardButton("歌詞對時間", "clock", a.ai_lyrics, "歌詞自動對準歌聲"),
                  CardButton("語音轉字幕", "mic", a.ai_subtitles, "影片裡說的話，自動打成字幕"),
                  CardButton("精華短片", "star", a.ai_highlight_reel, "長影片自動剪成 15 秒～3 分鐘"),
                  CardButton("去除雜音", "noise", lambda: a.set_on_selected("denoise_ai", True), "先選說話的影片：去掉背景噪音，只留人聲")]
        probs = [CardButton("太暗、逆光", "sun", a.backlight_fix_toggle, "AI 補光；沒選 = 全部；再按一次改回"),
                 CardButton("顏色怪怪的", "contrast", a.white_balance_toggle, "AI 白平衡：偏黃、偏藍、偏綠調回自然；再按一次改回"),
                 CardButton("糊糊的", "target", a.ai_sharpen_toggle, "AI 清晰；沒選 = 全部；再按一次改回"),
                 CardButton("歪了、有黑邊", "rotate", lambda: many(a.level_horizon_toggle, a.black_bars_toggle), "自動轉正，再裁掉四邊的黑邊"),
                 CardButton("手震、晃動", "crop", a.ai_stabilize, "先選影片，再按這裡（需要一點時間）"),
                 CardButton("頭被切掉", "face", a.face_crop_toggle, "照片填滿畫面時自動對準人臉；再按一次改回")]
        peers = {b.text(): b for b in common + probs}
        for title, bs in (("最常用", common), ("照片影片有什麼問題？", probs)):
            lab = heading(title)
            lab.setObjectName("h3")
            v.addWidget(lab)
            v.addWidget(HelperGrid(bs, peers))
        v.addSpacing(8)
        v.addWidget(HelperGrid([
            CardButton("AI 健檢", "search", a.ai_checkup, "不知道哪裡有問題？整支影片看一遍，列出來一次修好"),
            CardButton("全部 AI 功能", "layers", lambda: self.show_ai("全部"), "三十幾個 AI 小幫手"),
            CardButton("請 Claude 幫忙", "export", lambda: self.show_ai("Claude"), "請 Claude 看影片內容，幫忙剪、寫歌詞、寫旁白")], peers))
        v.addStretch(1)
        front.setWidget(w)
        self.ai_front, self.ai_front_btns = front, peers
        self.ai_stack.addWidget(front)
        self.ai_stack.addWidget(full)
        return self.ai_stack

    def show_ai(self, cat):
        ti, ei = self.pages["一鍵\nAI"]
        self._switch(ti)
        self.tab_pages[ti].select(ei, cat)

    def _page_ai_full(self):
        outer = QScrollArea()
        outer.setWidgetResizable(True)
        outer.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.setFrameShape(QFrame.NoFrame)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(8)
        a = self.app

        v.setSpacing(6)
        self.ai_heads = {}

        def head(title, key=None):
            lab = heading(title)
            v.addWidget(lab)
            self.ai_heads[key or title] = lab

        def group(title, items):
            head(title)
            v.addWidget(HelperGrid([CardButton(n, ic, fn, tip) for n, ic, tip, fn in items]))

        self.helper_btns = {}
        head("一鍵完成")
        bw = CardButton("影片精靈", "wand", a.wizard_open,
                        "選一個資料夾（旅遊、聚會、工作專案…），自動分段、挑好照片、配音樂，做成影片專案", gold=True)
        self.wizard_btn = bw
        v.addWidget(HelperGrid([
            bw,
            CardButton("一鍵做 MV", "note", a.ai_mv, "選歌、歌詞、照片影片，自動排好整支 MV（字幕、轉場、跟著節拍）"),
            CardButton("歌詞對時間", "clock", a.ai_lyrics, "把字幕軌的歌詞（或匯入的 txt）自動對準歌聲"),
            CardButton("語音轉字幕", "mic", a.ai_subtitles, "聽影片或旁白說的話，自動打成字幕"),
            CardButton("精華短片", "star", a.ai_highlight_reel, "長影片自動剪成 15 秒～3 分鐘的精華，可以再改成直式"),
            CardButton("智慧挑片段", "search", a.ai_highlights, "從長影片挑出清楚、有人、穩定的好片段（本機）")]))
        for title, items in HELPERS:                       # v4.12：小幫手（按一下套用、再按一下改回）
            head(title, title.split("：")[-1])
            bs = []
            for name, key, meth, tip in items:
                fn = getattr(a, meth, None)
                b = HelperButton(name, key, fn, tip + "\n按一下套用，再按一下改回；沒選片段 = 全部")
                b.setEnabled(fn is not None)
                self.helper_btns[name] = b
                bs.append(b)
            v.addWidget(HelperGrid(bs, self.helper_btns))    # 每一組都用全部按鈕算放幾欄（各組一樣寬）
        group("聲音", [
            ("人聲伴奏分離", "wave", "把選取的歌曲分成人聲和伴奏兩軌", a.ai_separate),
            ("降噪", "noise", "選取的片段去除雜音", lambda: a.set_on_selected("denoise", True)),
            ("AI 人聲降噪", "mic", "說話的影片去掉背景噪音，只留人聲（RNNoise）", lambda: a.set_on_selected("denoise_ai", True)),
            ("剪掉沒聲音", "cut", "自動剪掉選取片段裡安靜的地方", a.ai_silence),
            ("跟著節拍剪", "beat", "偵測音樂節拍，照片影片的切換點對齊拍子", a.ai_beats),
        ])
        group("畫面", [
            ("自動調色", "palette", "自動調整選取片段的亮度、對比、色溫", a.ai_autocolor),
            ("防手震", "crop", "穩定選取的影片（需要一點時間）", a.ai_stabilize),
            ("人臉追蹤", "face", "直式影片自動跟著人臉移動畫面（裁切）", a.ai_reframe),
            ("人像去背", "person", "選取的照片 / 影片把人物去背", lambda: a.set_on_selected("bg_remove", True)),
            ("場景切段", "cut", "長影片在換場景的地方自動剪開", a.ai_scenes),
            ("去晃動模糊", "drop", "選取的影片（沒選就是主軌）自動剪掉手震、失焦糊掉、太暗的地方，後面接上來", a.ai_cut_bad),
            ("畫質增強", "zoom", "AI 放大：模糊、小張的照片或影片變清楚（影片很慢）", a.ai_enhance),
            ("平滑慢動作", "slow", "慢動作不卡頓：用光流補出中間的畫面", a.ai_smooth_slow),
            ("動態追蹤", "target", "文字或貼圖跟著畫面裡的東西移動", a.ai_motion_track),
            ("色彩比對", "contrast", "讓選取的片段變成跟參考片段一樣的顏色", a.ai_color_match),
            ("美顏", "face", "選取片段磨皮、美白（右邊可以調強度）", lambda: a.set_many({"beauty_smooth": 0.5, "beauty_white": 0.3})),
            ("天空替換", "cloud", "把天空換成藍天白雲（右邊可以換其他天空）", lambda: a.set_on_selected("sky", "藍天白雲")),
            ("預覽代理檔", "layers", "4K 順暢：大影片先做小檔給預覽用，輸出時還是用原檔", a.make_proxies),
        ])
        head("Claude（看懂內容）", "Claude")
        self.claude_task = QComboBox()
        from .ai_claude import TASKS
        self.claude_task.addItems(list(TASKS))
        self.claude_task.wheelEvent = lambda e: e.ignore()
        v.addWidget(self.claude_task)
        self.claude_req = QPlainTextEdit()
        self.claude_req.setPlaceholderText("想怎麼剪？例如：副歌的照片換快一點、片頭加「Lucy 一家回台」")
        self.claude_req.setFixedHeight(64)
        v.addWidget(self.claude_req)
        _hints = {"改這一段": "先在時間軸選要改的片段，再寫想怎麼改，例如：這段換快一點、換成淡入淡出",
                  "依影片寫歌詞（Suno）": "想要什麼樣的歌？例如：溫馨民謠、男女對唱、講一家人去桂林（可以不寫）",
                  "寫故事旁白": "故事想要什麼感覺？例如：用孫子的口吻寫給阿公阿嬤（可以不寫）"}
        _def = self.claude_req.placeholderText()
        self.claude_task.currentTextChanged.connect(lambda t: self.claude_req.setPlaceholderText(_hints.get(t, _def)))
        b1 = CardButton("① 匯出交換包", "export", lambda: a.claude_pack(self.claude_task.currentText(), self.claude_req.toPlainText()),
                        "存成 zip，拖到 claude.ai 對話裡請 Claude 幫忙（Pro 方案不另收費）")
        b2 = CardButton("② 匯入回覆", "import", a.claude_import, "Claude 回給你的 AI回覆.json")
        b3 = CardButton("③ 直接送出", "wand", lambda: a.claude_api(self.claude_task.currentText(), self.claude_req.toPlainText()),
                        "直接送給 Claude（要 API 金鑰）")
        v.addWidget(HelperGrid([b1, b2, b3]))
        b3.setVisible(bool(getattr(a.cfg, "api_key", "")))     # 付費 API：設定裡有填金鑰才出現
        self.api_buttons = [b3]
        v.addStretch(1)
        outer.setWidget(w)
        self.ai_scroll = outer
        return outer

    def ai_jump(self, key):
        """AI 頁左邊分類：捲到那一組。"""
        lab = self.ai_heads.get(key)
        bar = self.ai_scroll.verticalScrollBar()
        bar.setValue(0 if lab is None else max(0, lab.mapTo(self.ai_scroll.widget(), lab.rect().topLeft()).y() - 2))


# ---------------------------------------------------------------- v4.15：Filmora 式分頁
_TRANS_KEYS = [("基礎溶解", ("淡入淡出", "溶解", "疊影", "黑場", "白場", "閃白", "閃黑", "閃光")),
               ("推移滑動", ("滑入", "推", "滑出", "輪播", "拉伸", "甩動", "上滑", "左滑")),
               ("擦除", ("擦", "百葉", "開門", "窗簾", "鐵捲門", "拉鍊", "分割", "條", "分屏", "掃過")),
               ("縮放模糊", ("縮放", "模糊", "放大", "縮小", "對焦", "拉遠", "穿越", "旋轉")),
               ("3D 翻轉", ("3D", "翻", "方塊", "摺紙", "卡片", "對摺")),
               ("光效", ("光", "霓虹", "散景", "流星", "燈塔", "閃")),
               ("形狀", ("圓", "菱形", "愛心", "星形", "十字", "三角", "方格", "圓點", "棋盤", "時鐘", "萬花筒")),
               ("故障炫光", ("故障", "RGB", "色彩扭曲", "晃動", "電視")),
               ("紙張手作", ("撕紙", "翻頁", "墨", "刮開", "幻燈機", "膠片", "照片", "相機", "快門")),
               ("節日可愛", ("雪花", "花瓣", "泡泡", "彩紙", "雲朵", "融化", "熱氣", "漩渦", "水波", "煙霧"))]


def transition_cats() -> dict:
    """轉場分類（照名字裡的字分；每個轉場只放一類，分不到的放「其他」）。"""
    out = {c: [] for c, _ in _TRANS_KEYS}
    out["其他"] = []
    for n in fx.TRANSITIONS:
        if n == "無":
            continue
        c = next((c for c, ks in _TRANS_KEYS if any(k in n for k in ks)), "其他")
        out[c].append(n)
    return {c: v for c, v in out.items() if v}


_TAB_COL = QColor(64, 214, 190)


def _tab_icon(name: str, col: QColor, px: int) -> QPixmap:
    """分頁的小圖示（程式畫，不用外部圖檔）。"""
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    from PySide6.QtGui import QPen, QPolygonF, QFont as _QF
    from PySide6.QtCore import QPointF, QRectF
    pen = QPen(col, max(1.5, px / 14))
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    s = px / 28.0

    def P(*pts):
        return QPolygonF([QPointF(x * s, y * s) for x, y in pts])
    if name == "媒體":
        p.drawRoundedRect(QRectF(2 * s, 6 * s, 24 * s, 17 * s), 3 * s, 3 * s)
        p.setBrush(col)
        p.drawPolygon(P((11, 10), (11, 19), (19, 14.5)))
    elif name == "音訊":
        p.setBrush(col)
        p.drawEllipse(QRectF(3 * s, 18 * s, 8 * s, 7 * s))
        p.drawEllipse(QRectF(16 * s, 15 * s, 8 * s, 7 * s))
        p.setBrush(Qt.NoBrush)
        p.drawPolyline(P((10, 21), (10, 5), (23, 2), (23, 18)))
    elif name in ("標題", "AI"):
        f = _QF(p.font())
        f.setBold(True)
        f.setPixelSize(int((24 if name == "標題" else 17) * s))
        p.setFont(f)
        p.drawText(QRectF(0, 0, px, px), Qt.AlignCenter, "T" if name == "標題" else "AI")
    elif name == "轉場":
        p.setBrush(col)
        p.drawPolygon(P((2, 4), (14, 14), (2, 24)))
        p.drawPolygon(P((26, 4), (14, 14), (26, 24)))
    elif name == "效果":
        p.setBrush(col)
        import math
        pts = []
        for k in range(10):
            r_ = 12 if k % 2 == 0 else 5
            a_ = -math.pi / 2 + k * math.pi / 5
            pts.append((14 + r_ * math.cos(a_), 15 + r_ * math.sin(a_)))
        p.drawPolygon(P(*pts))
    elif name == "濾鏡":
        for cx, cy in ((14, 9), (9, 18), (19, 18)):
            p.drawEllipse(QRectF((cx - 7) * s, (cy - 7) * s, 14 * s, 14 * s))
    elif name == "貼圖":
        p.setBrush(col)
        p.drawPie(QRectF(2 * s, 2 * s, 24 * s, 24 * s), 0, 300 * 16)
    elif name == "範本":
        p.setBrush(col)
        p.drawRoundedRect(QRectF(2 * s, 3 * s, 24 * s, 9 * s), 2 * s, 2 * s)
        p.drawRoundedRect(QRectF(2 * s, 15 * s, 11 * s, 10 * s), 2 * s, 2 * s)
        p.drawRoundedRect(QRectF(15 * s, 15 * s, 11 * s, 10 * s), 2 * s, 2 * s)
    p.end()
    return pm


class LibTabButton(QPushButton):
    """上面一排的大圖示分頁：圖示在上、字在下；選到的變青綠色，下面一條線。"""

    def __init__(self, name):
        super().__init__()
        self.name = name
        self.setObjectName("libtab")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(name)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        fm = self.fontMetrics()
        self._h = int(fm.height() * 2.9)
        self.setFixedHeight(self._h)
        self.setMinimumWidth(fm.horizontalAdvance("音訊") + 8)

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance("音訊") + 24, self._h)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = self.palette()
        col = _TAB_COL if self.isChecked() else pal.buttonText().color()
        fm = self.fontMetrics()
        ip = int(fm.height() * 1.25)
        pm = _tab_icon(self.name, col, ip * 2)
        x = (self.width() - ip) // 2
        y = int(fm.height() * 0.2)
        p.drawPixmap(x, y, ip, ip, pm)
        f = self.font()
        f.setBold(self.isChecked())
        p.setFont(f)
        p.setPen(col)
        from PySide6.QtCore import QRect
        p.drawText(QRect(0, y + ip + 2, self.width(), fm.height() + 4), Qt.AlignHCenter | Qt.AlignTop, self.name)
        if self.isChecked():
            p.fillRect(int(self.width() * 0.18), self.height() - 3, int(self.width() * 0.64), 3, _TAB_COL)
        p.end()


class LibTabPage(QWidget):
    """一個分頁：左邊分類欄（可以收起來）、右邊上面搜尋、下面舊頁的內容。"""

    def __init__(self, lib, name, entries):
        super().__init__()
        self.lib, self.name, self.entries = lib, name, entries
        self.cur = 0
        self.cat_names = None
        from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem, QLineEdit
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 5, 0, 0)
        h.setSpacing(5)
        self.tree = QTreeWidget()
        self.tree.setObjectName("libcats")
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(12)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tree.setFocusPolicy(Qt.NoFocus)
        fm = self.fontMetrics()
        self._tree_w = max(132, int(fm.horizontalAdvance("AI 人物特效＋＋") + 26))
        self.tree.setFixedWidth(self._tree_w)
        self.items = []
        bold = QFont(self.font())
        bold.setBold(True)
        for ei, e in enumerate(entries):
            top = QTreeWidgetItem([e["label"]])
            top.setFont(0, bold)
            top.setData(0, Qt.UserRole, (ei, None))
            self.tree.addTopLevelItem(top)
            subs = []
            if e["grid"] is not None:
                subs += ["全部", "★ 我的最愛", "最近用過"]
            elif e["old"] == "一鍵\nAI":
                subs += ["★ 常用", "全部"]
            elif e["cats"]:
                subs += ["全部"]
            subs += list(e["cats"] or {})
            for c in subs:
                ch = QTreeWidgetItem([c])
                ch.setData(0, Qt.UserRole, (ei, c))
                top.addChild(ch)
            self.items.append(top)
        if self.items:
            self.items[0].setExpanded(True)
        if len(entries) == 1 and self.items[0].childCount():      # 只有一項：不多一層標題，直接列分類（省一行、少縮排）
            self.tree.setRootIndex(self.tree.indexFromItem(self.items[0]))
            self.tree.setIndentation(4)
        self.tree.itemClicked.connect(self._clicked)
        h.addWidget(self.tree)
        rv = QVBoxLayout()
        rv.setSpacing(5)
        self.search = QLineEdit()
        self.search.setObjectName("libsearch")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self._apply_filter())
        sr = QHBoxLayout()
        sr.setSpacing(5)
        sr.addWidget(self.search, 1)
        self.extra = {}                                   # 舊頁 → 搜尋框旁邊的小按鈕（套用全部…）
        for old in dict.fromkeys(e["old"] for e in entries):
            for text, fn, tip in getattr(lib.old_pages[old], "lib_buttons", []):
                b = btn(text, fn, "libsmall", tip)
                sr.addWidget(b)
                self.extra.setdefault(old, []).append(b)
        rv.addLayout(sr)
        self.stack = QStackedWidget()
        self.wraps = {}
        for e in entries:
            if e["old"] in self.wraps:
                continue
            page = lib.old_pages[e["old"]]
            wrap = QFrame()
            wrap.setObjectName("panel")
            wl = QVBoxLayout(wrap)
            wl.setContentsMargins(6, 6, 4, 6)
            if not isinstance(page, (QScrollArea, QStackedWidget)):
                sc = QScrollArea()
                sc.setWidgetResizable(True)
                sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
                sc.setFrameShape(QFrame.NoFrame)
                sc.setWidget(page)
                sc.setMinimumHeight(0)
                page = sc
            wl.addWidget(page)
            wrap.setMinimumHeight(0)
            self.wraps[e["old"]] = self.stack.count()
            self.stack.addWidget(wrap)
        rv.addWidget(self.stack, 1)
        h.addLayout(rv, 1)
        self.select(0)

    def on_show(self):
        pass

    def resizeEvent(self, e):
        super().resizeEvent(e)
        # 素材區很窄時分類欄跟著窄一點，右邊的格子才放得下（最窄 96）
        self.tree.setFixedWidth(max(96, min(self._tree_w, int(e.size().width() * 0.3))))

    def _clicked(self, it, _col=0):
        ei, c = it.data(0, Qt.UserRole)
        if c is None:
            it.setExpanded(True)
        self.select(ei, c)

    def select(self, ei, cat=None):
        e = self.entries[ei]
        self.cur = ei
        self.stack.setCurrentIndex(self.wraps[e["old"]])
        w = self.lib.old_pages[e["old"]]
        if e["seg"] is not None and hasattr(w, "switch"):
            w.switch(e["seg"])
            if getattr(w, "seg_group", None) is not None:
                w.seg_group.button(e["seg"]).setChecked(True)
        for k, top in enumerate(self.items):            # 只展開選到的那一項（像 Filmora）
            top.setExpanded(k == ei)
        self.tree.setCurrentItem(self._item_for(ei, cat))
        lab = e["label"]
        self.search.setVisible(e["grid"] is not None or e["old"] == "音效")
        self.search.setPlaceholderText(f"搜尋{lab}")
        for old, bs in self.extra.items():
            for b in bs:
                b.setVisible(old == e["old"])
        if e["old"] == "一鍵\nAI":
            home = cat in (None, "★ 常用")
            self.lib.ai_stack.setCurrentIndex(0 if home else 1)
            self.tree.setVisible(not home)                    # 常用頁不用分類欄，比較寬
            if not home:
                self.lib.ai_jump(cat)
            return
        # 分類
        g = e["grid"]
        if e["old"] == "素材":
            k = {"影片": 1, "照片": 2, "音樂": 3}.get(cat, 0)
            self.lib.filter_group.button(k).setChecked(True)
            self.lib.refresh_media()
            return
        if e["old"] == "音效":
            from . import sfx
            self.cat_names = None if cat in (None, "全部") else set(sfx.names(cat))
            self._apply_filter()
            return
        if g is None:
            self.cat_names = None
            return
        if cat in (None, "全部"):
            self.cat_names = None
        elif cat == "★ 我的最愛":
            self.cat_names = set(g.favs())
            if not self.cat_names:
                self.lib.app.say("還沒有我的最愛：在格子上按右鍵 →「★ 加到我的最愛」", "warn")
        elif cat == "最近用過":
            from .fxgrid import recents
            self.cat_names = set(recents(g.kind))
            if not self.cat_names:
                self.lib.app.say("還沒有用過這一頁的東西", "warn")
        else:
            self.cat_names = set((e["cats"] or {}).get(cat, []))
        self._apply_filter()

    def _item_for(self, ei, cat):
        top = self.items[ei]
        if cat is None and len(self.entries) == 1 and top.childCount():
            return top.child(0)
        if cat is None:
            return top
        for k in range(top.childCount()):
            if top.child(k).text(0) == cat:
                return top.child(k)
        return top

    def _apply_filter(self):
        e = self.entries[self.cur]
        t = self.search.text().strip()
        if e["old"] == "音效":
            lst = self.lib.sfx_list
            for i in range(lst.count()):
                it = lst.item(i)
                n = it.data(Qt.UserRole)
                it.setHidden((self.cat_names is not None and n not in self.cat_names) or (bool(t) and t not in it.text()))
            return
        g = e["grid"]
        if g is None:
            return
        names = self.cat_names
        if t:
            match = {n for n in g._items if t in n}
            if e["old"] == "爆款":
                from .hot import HOT
                match |= {n for n, h in HOT.items() if t in h["desc"] or t in h["cat"]}
            names = match if names is None else (names & match)
        g.filter_names(names)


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
        ("AI 智慧濾鏡", "Alt+Shift+C", "smart_filter_toggle", "AI 看懂照片是美食、夜景、人像、海邊…自動套適合的濾鏡"),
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
        ("分散相似照", "Ctrl+Shift+V", "spread_similar", "很像的照片不要排在一起"),
        ("智慧長度", "Ctrl+Alt+P", "smart_durations", "人多、細節多的看久一點（總長不變）"),
    ]),
    ("音樂小幫手", [
        ("卡點閃光", "Ctrl+Shift+H", "flash_beats_toggle", "副歌、爆點的強拍加白光閃"),
        ("剪接點對拍", "音樂頁", "snap_cuts_to_beats", "主軌的剪接點對齊音樂拍子"),
        ("歌長配影片", "Ctrl+Shift+E", "music_remix_toggle", "歌太長：中間自動拿掉小節；歌太短：副歌多唱幾次。結尾剛好配影片"),
        ("跟音樂快慢", "Ctrl+Shift+T", "rhythm_durations", "副歌照片換快、前奏慢"),
        ("文字對齊拍子", "Ctrl+Shift+Y", "text_beat_toggle", "標題、字卡的出現和消失對齊拍子"),
        ("精彩處慢動作", "Ctrl+Shift+N", "slowmo_peak_toggle", "影片最精彩的一刻自動慢動作"),
        ("聲音對齊", "Alt+Shift+Y", "audio_sync", "影片＋另外錄的聲音（或兩台相機）照聲音自動對齊；先選片段，第一段當基準"),
    ]),
]


class HelperGrid(QWidget):
    """按鈕卡片格：放得下就一行三張（一樣寬），面板窄就兩張、一張，字不會被切掉。"""

    def __init__(self, buttons, peers=None, maxcols=3):
        super().__init__()
        self.buttons = buttons
        self.peers = peers if peers is not None else {}
        self.maxcols = maxcols
        self.cols = 0
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.g = QGridLayout(self)
        self.g.setContentsMargins(0, 0, 0, 0)
        self.g.setHorizontalSpacing(5)
        self.g.setVerticalSpacing(5)
        self._place(min(2, maxcols))

    def _need(self, cols):
        return cols * max(b.sizeHint().width() for b in list(self.buttons) + list(self.peers.values())) + 5 * (cols - 1)

    def _place(self, cols):
        if cols == self.cols:
            return
        self.cols = cols
        for b in self.buttons:
            self.g.removeWidget(b)
        for i, b in enumerate(self.buttons):
            self.g.addWidget(b, i // cols, i % cols)
        for c in range(self.maxcols):
            self.g.setColumnStretch(c, 1 if c < cols else 0)
        self.updateGeometry()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = e.size().width()
        c = next((c for c in range(self.maxcols, 1, -1) if w >= self._need(c)), 1)
        if c == 3 and len(self.buttons) == 4:
            c = 2                                   # 四顆排 2×2，不要孤單剩一顆
        self._place(c)

    def minimumSizeHint(self):
        return QSize(max(b.sizeHint().width() for b in self.buttons), super().minimumSizeHint().height())


class CardButton(QPushButton):
    """卡片按鈕：左邊小圖示（程式畫）、右邊名字，下面可以有灰色小字（快速鍵）。"""

    def __init__(self, name, icon, slot, tip="", key="", gold=False):
        super().__init__()
        self.setObjectName("helpergold" if gold else "helper")
        self.setCursor(Qt.PointingHandCursor)
        if tip:
            self.setToolTip(tip)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.icon_name, self.gold = icon, gold
        h = QHBoxLayout(self)
        h.setContentsMargins(6, 3, 4, 3)
        h.setSpacing(5)
        self.icon_lbl = QLabel()
        self.name_lbl = QLabel(name)
        self.key_lbl = QLabel(key)
        pt = self.name_lbl.font().pointSizeF()
        if pt <= 0:
            pt = 11.0
        self.key_lbl.setStyleSheet(f"background: transparent; color: #8a8f98; font-size: {max(7.5, pt * 0.7):.1f}pt;")
        self.name_lbl.setStyleSheet("background: transparent;" + (" color: #2A1D00; font-weight: bold;" if gold else ""))
        tv = QVBoxLayout()
        tv.setContentsMargins(0, 0, 0, 0)
        tv.setSpacing(0)
        for l in (self.icon_lbl, self.name_lbl, self.key_lbl):
            l.setAttribute(Qt.WA_TransparentForMouseEvents)
            l.setMinimumWidth(0)
        ip = int(self.fontMetrics().height() * 1.05)
        self._ip = ip
        self.icon_lbl.setFixedSize(ip, ip)
        self.icon_lbl.setStyleSheet("background: transparent;")
        self._draw_icon(QColor(42, 29, 0) if gold else _TAB_COL)
        h.addWidget(self.icon_lbl)
        tv.addStretch(1)
        tv.addWidget(self.name_lbl)
        if key:
            tv.addWidget(self.key_lbl)
        tv.addStretch(1)
        h.addLayout(tv, 1)
        fh = self.name_lbl.sizeHint().height()
        self._h = fh + (self.key_lbl.sizeHint().height() + 6 if key else 15)     # 樣式表會蓋掉 minimumHeight，所以自己記
        if slot is not None:
            self.clicked.connect(lambda _=False, f=slot: f())

    def _draw_icon(self, col):
        pm = _card_icon(self.icon_name, col, self._ip * 2)
        pm.setDevicePixelRatio(2)
        self.icon_lbl.setPixmap(pm)

    def setText(self, t):
        self.name_lbl.setText(t)

    def text(self):
        return self.name_lbl.text()

    def set_active(self, on):
        """錄音、錄影中：整張變紅。"""
        self.setStyleSheet("QPushButton{background:#C0392B;}" if on else "")
        self.name_lbl.setStyleSheet("background: transparent;" + (" color: white; font-weight: bold;" if on else ""))
        self._draw_icon(QColor(255, 255, 255) if on else _TAB_COL)

    def sizeHint(self):
        kw = self.key_lbl.sizeHint().width() if self.key_lbl.text() else 0
        return QSize(self._ip + max(self.name_lbl.sizeHint().width(), kw) + 17, self._h)

    def minimumSizeHint(self):
        return QSize(40, self._h)


_HELPER_ICONS = {
    "一鍵 AI 修圖": "wand", "AI 補光": "sun", "AI 白平衡": "contrast", "AI 清晰": "target", "AI 去霧": "cloud", "AI 降噪": "noise",
    "AI 鮮豔": "palette", "自然美顏": "face", "拍歪轉正": "rotate", "裁掉黑邊": "crop", "臉部對齊": "face", "對準人臉": "target",
    "推近人臉": "zoom", "人臉馬賽克": "mosaic", "直式並排": "split", "挑連拍": "layers", "找拍糊的": "search", "找曝光壞的": "sun",
    "分散相似照": "shuffle", "智慧長度": "clock", "卡點閃光": "flash", "剪接點對拍": "cut", "歌長配影片": "note",
    "跟音樂快慢": "beat", "文字對齊拍子": "text", "精彩處慢動作": "slow", "聲音對齊": "wave"}


class HelperButton(CardButton):
    """小幫手按鈕：圖示、名字、下面小小的灰色快速鍵。"""

    def __init__(self, name, key, slot, tip):
        super().__init__(name, _HELPER_ICONS.get(name, "wand"), slot, f"{tip}\n快速鍵：{key}", key)


_CARD_ICONS: dict = {}


def _card_icon(name: str, col: QColor, px: int) -> QPixmap:
    """按鈕卡片的小圖示（程式畫，28×28 的格子）。"""
    k = (name, col.rgba(), px)
    if k in _CARD_ICONS:
        return QPixmap(_CARD_ICONS[k])
    import math
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QPen, QPolygonF
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(px / 28.0, px / 28.0)
    pen = QPen(col, 2.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)

    def L(*pts):
        p.drawPolyline(QPolygonF([QPointF(*q) for q in pts]))

    def Poly(*pts):
        p.setBrush(col)
        p.drawPolygon(QPolygonF([QPointF(*q) for q in pts]))
        p.setBrush(Qt.NoBrush)

    def O(x, y, r, fill=False):
        p.setBrush(col if fill else Qt.NoBrush)
        p.drawEllipse(QPointF(x, y), r, r)
        p.setBrush(Qt.NoBrush)

    def B(x, y, w, h, r=2, fill=False):
        p.setBrush(col if fill else Qt.NoBrush)
        p.drawRoundedRect(QRectF(x, y, w, h), r, r)
        p.setBrush(Qt.NoBrush)

    def star(cx, cy, R, r_, n):
        Poly(*[(cx + (R if q % 2 == 0 else r_) * math.sin(q * math.pi / n), cy - (R if q % 2 == 0 else r_) * math.cos(q * math.pi / n))
               for q in range(2 * n)])
    if name == "wand":
        L((4, 24), (16, 12))
        star(19, 8, 6, 2, 4)
    elif name == "star":
        star(14, 15, 11, 4.8, 5)
    elif name == "sun":
        O(14, 14, 5, True)
        for q in range(8):
            a = q * math.pi / 4
            L((14 + 8.5 * math.cos(a), 14 + 8.5 * math.sin(a)), (14 + 11.5 * math.cos(a), 14 + 11.5 * math.sin(a)))
    elif name == "contrast":
        O(14, 14, 10.5)
        p.setBrush(col)
        p.drawPie(QRectF(3.5, 3.5, 21, 21), 90 * 16, 180 * 16)
    elif name == "target":
        O(14, 14, 7)
        O(14, 14, 1.5, True)
        for a, b in (((14, 2), (14, 6)), ((14, 22), (14, 26)), ((2, 14), (6, 14)), ((22, 14), (26, 14))):
            L(a, b)
    elif name == "cloud":
        p.setPen(Qt.NoPen)
        O(10, 16, 6, True)
        O(17, 13, 7, True)
        B(6, 15, 18, 7, 3.5, True)
    elif name == "noise":
        p.setPen(Qt.NoPen)
        for q, (x, y) in enumerate([(5, 5), (14, 5), (23, 5), (5, 14), (14, 14), (23, 14), (5, 23), (14, 23), (23, 23)]):
            O(x, y, 3 if q % 2 == 0 else 1.7, True)
    elif name == "palette":
        O(14, 14, 11)
        for x, y in ((9, 10), (16, 8), (20, 14)):
            O(x, y, 1.6, True)
        O(12, 19, 2.6, True)
    elif name == "face":
        O(14, 14, 11)
        O(10, 12, 1.2, True)
        O(18, 12, 1.2, True)
        p.drawArc(QRectF(8.5, 9, 11, 11), 200 * 16, 140 * 16)
    elif name == "person":
        O(14, 8.5, 4.8, True)
        p.setBrush(col)
        p.drawChord(QRectF(4, 16, 20, 20), 0, 180 * 16)
    elif name == "rotate":
        p.drawArc(QRectF(4, 5, 19, 19), 40 * 16, 280 * 16)
        Poly((17, 9), (25, 10), (22, 3))
    elif name == "crop":
        L((8, 2), (8, 20), (26, 20))
        L((2, 8), (20, 8), (20, 26))
    elif name == "zoom":
        O(12, 12, 8)
        L((18, 18), (25, 25))
        L((8, 12), (16, 12))
        L((12, 8), (12, 16))
    elif name == "search":
        O(12, 12, 8)
        L((18, 18), (25, 25))
    elif name == "mosaic":
        p.setPen(Qt.NoPen)
        for r in range(4):
            for c in range(4):
                if (r + c) % 2 == 0:
                    B(3 + c * 5.6, 3 + r * 5.6, 5.2, 5.2, 0.8, True)
    elif name == "split":
        B(3, 4, 9.5, 20)
        B(15.5, 4, 9.5, 20, 2, True)
    elif name == "layers":
        Poly((14, 3), (25, 9), (14, 15), (3, 9))
        L((3, 14), (14, 20), (25, 14))
        L((3, 19), (14, 25), (25, 19))
    elif name == "shuffle":
        L((3, 8), (8, 8), (19, 20), (24, 20))
        L((3, 20), (8, 20), (19, 8), (24, 8))
        L((21, 5), (24, 8), (21, 11))
        L((21, 17), (24, 20), (21, 23))
    elif name == "clock":
        O(14, 14, 11)
        L((14, 7), (14, 14), (19, 17))
    elif name == "flash":
        Poly((16, 2), (6, 16), (13, 16), (11, 26), (22, 11), (15, 11))
    elif name == "cut":
        O(7, 21, 3.5)
        O(21, 21, 3.5)
        L((9.5, 18), (20, 3))
        L((18.5, 18), (8, 3))
    elif name == "note":
        O(8, 22, 3.3, True)
        O(20, 19, 3.3, True)
        L((11, 22), (11, 6), (23, 3), (23, 19))
    elif name == "beat":
        L((2, 14), (8, 14), (11, 5), (16, 23), (19, 14), (26, 14))
    elif name == "text":
        L((5, 8), (5, 4), (23, 4), (23, 8))
        L((14, 4), (14, 24))
        L((10, 24), (18, 24))
    elif name == "slow":
        O(14, 14, 11)
        Poly((11, 9), (11, 19), (19, 14))
    elif name == "wave":
        for x, y in ((4, 4), (9, 9), (14, 5), (19, 10), (24, 3)):
            L((x, 14 - y), (x, 14 + y))
    elif name == "mic":
        B(10, 2, 8, 14, 4, True)
        p.drawArc(QRectF(5, 7, 18, 14), 180 * 16, 180 * 16)
        L((14, 21), (14, 26))
    elif name == "list":
        for y in (6, 14, 22):
            O(5, y, 1.4, True)
            L((10, y), (25, y))
    elif name in ("import", "export"):
        L((4, 18), (4, 24), (24, 24), (24, 18))
        L((14, 4), (14, 17))
        L((9, 12), (14, 17), (19, 12)) if name == "import" else L((9, 9), (14, 4), (19, 9))
    elif name == "folder":
        L((3, 23), (3, 6), (11, 6), (14, 9), (25, 9), (25, 23), (3, 23))
    elif name == "rec":
        O(14, 14, 11)
        O(14, 14, 5, True)
    elif name == "camera":
        B(2, 8, 16, 13)
        Poly((20, 13), (26, 9), (26, 20), (20, 16))
    elif name == "drop":
        Poly((14, 3), (21, 14), (21, 19), (17, 24), (11, 24), (7, 19), (7, 14))
    p.end()
    _CARD_ICONS[k] = pm
    return QPixmap(pm)


_SOUND_COLS = {"轉場": (64, 140, 255), "介面": (120, 200, 255), "衝擊": (230, 90, 70), "趣味": (240, 180, 60),
               "生活": (90, 190, 120), "自然": (60, 170, 160)}
_SOUND_CACHE: dict = {}


def _sound_card(cat: str, name: str) -> QPixmap:
    """音效卡片：分類顏色的漸層底＋假波形＋音符（程式畫；同一個名字每次都一樣）。"""
    key = (cat, name)
    if key in _SOUND_CACHE:
        return _SOUND_CACHE[key]
    from .fxgrid import THUMB as _TH
    import zlib
    w, h = _TH.width(), _TH.height()
    c = _SOUND_COLS.get(cat, (150, 150, 160))
    img = np.zeros((h, w, 3), np.uint8)
    for y in range(h):
        k = 0.35 + 0.35 * y / h
        img[y] = (int(c[0] * k), int(c[1] * k), int(c[2] * k))
    rng = np.random.default_rng(zlib.crc32(name.encode("utf-8")))
    n = 26
    amp = np.abs(rng.normal(0, 1, n)) * np.hanning(n + 2)[1:-1]
    amp = amp / max(1e-6, amp.max())
    x0 = int(w * 0.08)
    bw = (w - 2 * x0) / n
    for i, a in enumerate(amp):
        hh = max(2, int(a * h * 0.34))
        cx = int(x0 + i * bw)
        cv2.rectangle(img, (cx, h // 2 - hh), (cx + max(1, int(bw * 0.55)), h // 2 + hh), (235, 240, 245), -1)
    cv2.circle(img, (w - 16, 14), 9, (255, 255, 255), -1, cv2.LINE_AA)
    cv2.putText(img, "", (0, 0), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 1)
    pm = QPixmap.fromImage(np_qimage(np.ascontiguousarray(img)))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    f = QFont(p.font())
    f.setPixelSize(13)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor(*[int(v * 0.5) for v in c]))
    from PySide6.QtCore import QRect
    p.drawText(QRect(w - 25, 5, 18, 18), Qt.AlignCenter, "♪")
    p.end()
    _SOUND_CACHE[key] = pm
    return pm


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

