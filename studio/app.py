"""影音工坊 主視窗。"""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
from dataclasses import dataclass, asdict

from PySide6.QtCore import Qt, QTimer, QSettings, QStandardPaths, QSize, QPoint, QUrl
from PySide6.QtGui import QKeySequence, QShortcut, QIcon, QFont, QColor, QAction, QGuiApplication, QDesktopServices
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QSplitter, QFrame, QStackedWidget, QFileDialog, QMessageBox, QProgressBar, QMenu,
                               QButtonGroup, QSizePolicy, QInputDialog)

from mvmaker.core import parse_lyrics_text, fmt_time
from mvmaker.media import probe

from . import theme, fx, proxy
from .audiomode import WaveEditor
from .jobs import JobRunner, np_qimage
from .library import Library, media_kind
from .app_actions import MEDIA_FILTER
from .app_help import HelpActions
from .model import (Project, Clip, Track, Marker, History, VERSION, APP_NAME, RATIOS, RESOLUTIONS, split_clip,
                    ripple_delete, interp_keyframes, unstack_audio, new_id)
from .preview import Canvas, AudioPrep, audio_signature
from .props import PropTable
from .timeline import Timeline, kind_track

PREVIEW_Q = {"流暢": 360, "標準": 480, "清晰": 720}
UI_SCALE = {"小": 0.8, "標準": 1.0, "大": 1.25, "特大": 1.5}
FONT_SCALE = {"最小": 0.7, "較小": 0.78, "小": 0.86, "標準": 1.0, "大": 1.15, "特大": 1.3}
UI_ZOOM = {"自動（依螢幕）": "auto", "跟 Windows 一樣": "", "70%": "0.7", "80%": "0.8", "90%": "0.9", "110%": "1.1",
           "125%": "1.25", "150%": "1.5", "175%": "1.75", "200%": "2"}


def auto_zoom(logical_w: int, logical_h: int = 0) -> str:
    """v4.15：依螢幕大小自動放大（像 Filmora）：2560×1440（Windows 100%）→ 1.5 倍。
    回傳 QT_SCALE_FACTOR 字串，""=不放大。logical_w 是 Windows 縮放之後的寬度。"""
    if logical_w >= 3400:
        return "2"
    if logical_w >= 2400:
        return "1.5"
    if logical_w >= 2000:
        return "1.25"
    return ""


def _screen_logical_size():
    """建立 QApplication 之前讀主螢幕大小（Windows：還沒宣告 DPI 感知時拿到的就是縮放後的大小）。"""
    if os.name == "nt":
        try:
            import ctypes
            u = ctypes.windll.user32
            return int(u.GetSystemMetrics(0)), int(u.GetSystemMetrics(1))
        except Exception:
            return 0, 0
    try:
        return tuple(int(x) for x in os.environ.get("AV_SCREEN", "0x0").split("x"))[:2]
    except Exception:
        return 0, 0


class OverflowRow(QWidget):
    """一排按鈕：寬度不夠時，從「彈性空白」前面那一段的最後面開始收進「更多 ▾」選單（滑鼠點了一樣能用）。"""

    def __init__(self):
        super().__init__()
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(4)
        self.more = QPushButton("更多 ▾")
        self.more.setObjectName("tool")
        self.more.setToolTip("更多工具")
        self.more.clicked.connect(self._show_more)
        self.more.hide()
        self._hidden = []

    def finish(self):
        # 彈性空白前面是可以收起來的工具；後面（吸附、縮放）一直顯示
        self.left = []
        for i in range(self.lay.count()):
            it = self.lay.itemAt(i)
            if it.spacerItem() is not None and it.spacerItem().expandingDirections() & Qt.Horizontal:
                self.lay.insertWidget(i, self.more)
                break
            if it.widget() is not None:
                self.left.append(it.widget())
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def event(self, e):
        # 字體、樣式套好後按鈕會變寬（不會有 resize）→ 重新算哪些要收進「更多 ▾」，字才不會被切掉
        if e.type() == e.Type.LayoutRequest and hasattr(self, "left") and not getattr(self, "_wait", False):
            sig = sum(b.sizeHint().width() for b in self.findChildren(QPushButton))
            if sig != getattr(self, "_sig", None):
                self._sig, self._wait = sig, True
                QTimer.singleShot(0, self._refit)
        return super().event(e)

    def paintEvent(self, e):
        # 最後一道保險（v5.6）：畫的時候發現有按鈕比自己需要的窄（字會被切掉）→ 重新算一次
        super().paintEvent(e)
        if hasattr(self, "left") and not getattr(self, "_wait", False):
            bs = [b for b in self.findChildren(QPushButton) if b.isVisible()]
            if any(b.width() < b.sizeHint().width() for b in bs):
                key = (self.width(), sum(b.sizeHint().width() for b in bs), len(bs))
                if key != getattr(self, "_tried", None):          # 同樣情況只試一次（真的太窄就不要一直重排）
                    self._tried, self._wait = key, True
                    QTimer.singleShot(0, self._refit)

    def _refit(self):
        self._wait = False
        QTimer.singleShot(400, lambda: setattr(self, "_tried", None))
        for b in self.findChildren(QPushButton):       # 版面記著套字體以前的寬度：叫它忘掉、重新量
            b.updateGeometry()
        self.lay.invalidate()
        self._fit(self.width())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit(e.size().width())

    def _fit(self, W):
        sp = self.lay.spacing()
        right = 0
        seen_more = False
        for i in range(self.lay.count()):
            it = self.lay.itemAt(i)
            w = it.widget()
            if w is self.more:
                seen_more = True
                continue
            if seen_more and w is not None:
                right += max(w.sizeHint().width(), w.minimumWidth()) + sp
            elif seen_more:                                   # 固定的空白也要算（以前漏掉，字大時會切到字）
                right += it.sizeHint().width() + sp
        avail = W - right - self.more.sizeHint().width() - 5 * sp
        used, self._hidden = 0, []
        for w in self.left:
            need = w.sizeHint().width() + sp
            if used + need <= avail and not self._hidden:
                w.setVisible(not getattr(w, "_force_hidden", False))
                used += need
            else:
                w.setVisible(False)
                if isinstance(w, QPushButton):
                    self._hidden.append(w)
        if not self._hidden:                        # 全部放得下：不要「更多 ▾」，空間也還回去
            for w in self.left:
                w.setVisible(not getattr(w, "_force_hidden", False))
        self.more.setVisible(bool(self._hidden))
        self.lay.invalidate()
        self.lay.activate()                          # 馬上照新的排，不要先用舊的位置畫一次（字會閃一下被切掉）

    def _show_more(self):
        m = QMenu(self)
        for b in self._hidden:
            if getattr(b, "_force_hidden", False):
                continue
            m.addAction(b.text(), b.click)
        m.exec(self.more.mapToGlobal(self.more.rect().bottomLeft()))


class TriSplit:
    """v4.15：兩層分隔線（上面 素材｜預覽，再加右邊整條屬性）當成以前的三欄 [素材, 預覽, 屬性] 來用。"""

    def __init__(self, top, outer):
        self.top, self.outer = top, outer

    def sizes(self):
        t, o = self.top.sizes(), self.outer.sizes()
        return [t[0], t[1], o[1]] if len(t) >= 2 and len(o) >= 2 else [0, 0, 0]

    def setSizes(self, sz):
        a, b, c = (list(sz) + [0, 0, 0])[:3]
        hw = self.top.handleWidth()
        self.outer.setSizes([max(1, a + b + (hw if a > 0 else 0)), c])
        self.top.setSizes([a, b])

    def width(self):
        return self.outer.width()

    @property
    def splitterMoved(self):
        return _BothMoved(self.top, self.outer)


class _BothMoved:
    def __init__(self, a, b):
        self.a, self.b = a, b

    def connect(self, fn):
        self.a.splitterMoved.connect(fn)
        self.b.splitterMoved.connect(fn)


@dataclass
class Settings:
    theme: str = "深色"
    ui_scale: str = "標準"
    font_size: str = "標準"
    ui_zoom: str = "自動（依螢幕）"
    preview_q: str = "標準"
    whisper: str = "標準（small）"
    api_key: str = ""
    model: str = "claude-sonnet-5-5"
    autosave: bool = True
    brain: str = ""                    # 自己選的本機 AI 模型檔；空白 = 共用資料夾裡的那一個
    use_brain: bool = False            # 使用本機 AI 模型（Archie 12/30：平常關著，有需要的時候再開）
    net: str = "每次先問我"            # 上網：每次先問我／可以自動看有沒有新版／全部不要上網
    guide: bool = True                 # 使用指引（提醒、技巧、步驟卡）全部的開關


@dataclass
class ExportSettings:
    preset: str = "自訂"
    fmt: str = "MP4（H.264，最通用）"
    resolution: str = "1080p"
    fps: int = 30
    quality: str = "高"
    hw: str = "自動（有顯示卡就用）"
    range: str = "全部"
    afmt: str = "MP3"
    bitrate: str = "自動（依畫質）"
    abitrate: str = "256 kbps"
    also: str = "不要"            # 同時輸出其他比例（直式、方形）
    gl: str = "自動（比較快才用）"   # v4.16：放照片影片、疊畫面用顯示卡（OpenGL）
    filename: str = ""            # v4.21 匯出頁：檔名（沒有副檔名）
    folder: str = ""              # 保存至
    dest: str = "存到電腦"          # 左邊「要放到哪裡」
    chapter_bar: str = "不要"       # v5.2 章節進度條


ALSO_RATIOS = {"不要": [], "加一支直式 9:16（抖音）": ["9:16"], "加一支方形 1:1（IG）": ["1:1"],
               "直式＋方形都要": ["9:16", "1:1"], "加一支橫式 16:9（YouTube）": ["16:9"]}


def data_dir() -> str:
    d = os.path.join(os.path.dirname(proxy.cache_dir()))
    os.makedirs(d, exist_ok=True)
    return d


def tbtn(text, slot=None, tip=None, obj="tool", checkable=False):
    b = QPushButton(text)
    b.setObjectName(obj)
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    if checkable:
        b.setCheckable(True)
    if slot:
        b.clicked.connect(slot)
    return b


from .app_actions import Actions
from .app_ai import AIActions
from .app_more import MoreActions
from .app_edit import EditActions
from .app_trans import TransActions


class CurrentStack(QStackedWidget):
    """大小只看目前顯示的那一頁（隱藏的頁不會撐大視窗）。"""

    def sizeHint(self):
        w = self.currentWidget()
        return w.sizeHint() if w else super().sizeHint()

    def minimumSizeHint(self):
        w = self.currentWidget()
        return w.minimumSizeHint() if w else super().minimumSizeHint()


class MainWindow(HelpActions, TransActions, EditActions, MoreActions, AIActions, Actions, QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{VERSION}")
        self.qs = QSettings("ArchieKUO", APP_NAME)
        self.proj_token = str(self.qs.value("proj_token", "") or "")
        if not self.proj_token:
            self.new_token()
        from . import packs as _packs
        if self.qs.value("pack_dir"):
            _packs.set_dir(str(self.qs.value("pack_dir")))
        self.cfg = Settings(**{k: v for k, v in json.loads(self.qs.value("settings", "{}") or "{}").items()
                               if k in Settings.__dataclass_fields__})
        self.exp = ExportSettings()
        try:                                  # v4.21：記住上次的匯出設定
            _ec = json.loads(self.qs.value("export_cfg", "{}") or "{}")
            for _k, _v in _ec.items():
                if hasattr(self.exp, _k):
                    setattr(self.exp, _k, _v)
            if self.exp.filename:
                self.exp.filename = ""       # 檔名每次重新取（不要蓋掉上次的檔）
        except Exception:
            pass
        self.p = Project.new()
        self.hist = History()
        self.sel: list[str] = []
        self.sel_track = ""
        self.sel_gap = None       # (軌道 id, 開始, 結束)：選取的空白
        self.playhead = 0.0
        self.playing = False
        self.in_out = None
        self.snapping = True
        self.magnetic = False
        self.vol_mode = False
        self.ripple = False
        self.track_scale = UI_SCALE.get(self.cfg.ui_scale, 1.0)
        self.clipboard: list[dict] = []
        self._eng = None
        self._eng_key = None
        self.audio_sig = ""
        self.audio_file = ""
        self.audio_prep = None
        self.want_play = False
        self.player = None
        self.last_out = ""
        self.jobs = JobRunner(self)
        from .guide import Guide
        self.guide = Guide(self)
        self.init_ai()
        self._build()
        self._apply_density()
        self._shortcuts()
        self._init_player()
        self.render_timer = QTimer(self, singleShot=True, interval=0, timeout=self.render_now)
        self.hq_timer = QTimer(self, singleShot=True, interval=220, timeout=lambda: self.render_now(fast=False))
        from .render import RenderWorker
        self._req_seq = 0
        self._shown_seq = 0
        self.p_rev = 0
        self.renderer = RenderWorker(self)
        self.renderer.use_gl = getattr(self.exp, "gl", "") != "不使用"     # v4.22：預覽也用顯示卡
        self.renderer.ready.connect(self._frame_ready)
        self.renderer.start()
        QApplication.instance().aboutToQuit.connect(self.renderer.stop)
        import atexit
        atexit.register(self.renderer.stop)
        self.save_timer = QTimer(self, singleShot=True, interval=1500, timeout=self.autosave)
        self.play_timer = QTimer(self, interval=30, timeout=self._tick)
        self.jobs.started.connect(self._job_started)
        self.jobs.progress.connect(lambda f: self.progress.setValue(int(f * 1000)))
        self.jobs.message.connect(lambda m: self.say(m))
        self.jobs.finished.connect(self._job_finished)
        self.jobs.busy_changed.connect(self._job_busy)
        self.restore_session()
        self.refresh_all()
        self.show_right("props")

    # ================================================================ 版面
    def _build(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # ---- 上方列
        top = QFrame()
        top.setObjectName("topbar")
        th = QHBoxLayout(top)
        th.setContentsMargins(14, 8, 14, 8)
        th.setSpacing(8)
        title = QLabel(APP_NAME)
        title.setObjectName("appTitle")
        th.addWidget(title)
        th.addSpacing(10)
        self.b_file = tbtn("檔案", self._file_menu, obj="menubtn")
        th.addWidget(self.b_file)
        # v4.15：Filmora 式選單：編輯、工具、檢視、說明
        self.b_menu_edit = tbtn("編輯", lambda: self._top_menu("編輯"), obj="menubtn")
        self.b_menu_tools = tbtn("工具", lambda: self._top_menu("工具"), obj="menubtn")
        self.b_menu_view = tbtn("檢視", lambda: self._top_menu("檢視"), obj="menubtn")
        self.b_menu_help = tbtn("說明", lambda: self._top_menu("說明"), obj="menubtn")
        for b_ in (self.b_menu_edit, self.b_menu_tools, self.b_menu_view, self.b_menu_help):
            th.addWidget(b_)
        th.addSpacing(10)
        self.mode_group = QButtonGroup(self)
        for i, name in enumerate(["影片剪輯", "只剪音樂"]):
            b = tbtn(name, obj="seg", checkable=True)
            self.mode_group.addButton(b, i)
            th.addWidget(b)
        self.mode_group.idClicked.connect(lambda i: self.set_mode("video" if i == 0 else "audio"))
        th.addSpacing(10)
        from .finder import Finder                          # v5.9：想做什麼，用平常的話打字找（復原／重做在時間軸工具列）
        self.finder = Finder(self)
        th.addWidget(self.finder, 1)
        th.addStretch(0)
        th.addSpacing(6)
        self.ratio_group = QButtonGroup(self)
        self.ratio_btns = {}
        for r in ["16:9", "9:16", "1:1"]:
            b = tbtn(r, obj="seg", checkable=True, tip="畫面比例")
            self.ratio_group.addButton(b)
            self.ratio_btns[r] = b
            b.clicked.connect(lambda _=False, r=r: self.set_ratio(r))
            th.addWidget(b)
        # 小螢幕（1366 寬）上面一列放不下：比例收成一顆「16:9 ▾」，點了一樣可以選全部
        scr_ = QApplication.primaryScreen()
        sw_ = int(os.environ["AV_SCREEN"].split("x")[0]) if os.environ.get("AV_SCREEN") else scr_.availableGeometry().width() if scr_ else 0
        self.compact_top = 1000 <= sw_ < 1540
        for b in self.ratio_btns.values():
            b.setVisible(not self.compact_top)
        self.b_more_ratio = tbtn("▾", self._ratio_menu, "更多比例：4:3、3:4、21:9", obj="seg")
        th.addWidget(self.b_more_ratio)
        th.addSpacing(10)
        self.b_layout = tbtn("版面 ▾", self._layout_menu, "預設、大預覽、大時間軸、隱藏屬性、字體大小", obj="")
        th.addWidget(self.b_layout)
        th.addWidget(tbtn("設定", lambda: self.show_right("settings"), obj=""))
        self.b_export = tbtn("匯出", lambda: self.show_right("export"), "輸出成 MP4 等影片檔（只剪音樂模式是音樂檔）", obj="gold")
        th.addWidget(self.b_export)
        author = QLabel(f"作者：ArchieKUO　v{VERSION}")
        author.setObjectName("author")
        th.addSpacing(8)
        th.addWidget(author)
        v.addWidget(top)

        # ---- 中間
        body = QWidget()
        bv = QVBoxLayout(body)
        bv.setContentsMargins(10, 10, 10, 6)
        bv.setSpacing(0)
        self.vsplit = QSplitter(Qt.Vertical)
        self.vsplit.setChildrenCollapsible(False)
        self.vsplit.setHandleWidth(10)
        # v4.15：Filmora 經典版面：右邊屬性從上到下整條；左邊上面是素材＋預覽、下面是時間軸
        self.outer_split = QSplitter(Qt.Horizontal)
        self.outer_split.setChildrenCollapsible(False)
        self.outer_split.setHandleWidth(10)
        self.top_split = QSplitter(Qt.Horizontal)
        self.top_split.setChildrenCollapsible(False)
        self.top_split.setHandleWidth(10)
        self.hsplit = TriSplit(self.top_split, self.outer_split)     # [素材, 預覽, 屬性] 三個寬度（舊程式照用）

        self.library = Library(self)
        self.library.setMinimumWidth(300)
        self.top_split.addWidget(self.library)

        # 預覽 / 波形
        self.center_stack = CurrentStack()
        self.center_stack.currentChanged.connect(lambda _: self.center_stack.updateGeometry())
        pv = QFrame()
        pv.setObjectName("panel")
        pl = QVBoxLayout(pv)
        pl.setContentsMargins(10, 10, 10, 10)
        pl.setSpacing(8)
        self.canvas = Canvas(self)
        pl.addWidget(self.canvas, 1)
        pl.addLayout(self._transport())
        self.center_stack.addWidget(pv)
        av = QFrame()
        av.setObjectName("panel")
        al = QVBoxLayout(av)
        al.setContentsMargins(10, 10, 10, 10)
        al.setSpacing(8)
        head = QHBoxLayout()
        lab = QLabel("拖曳選範圍，點一下移動播放位置")
        lab.setObjectName("muted")
        lab.setToolTip("Ctrl + 滾輪可以放大縮小波形")
        head.addWidget(lab)
        head.addStretch(1)
        head.addWidget(tbtn("放大", lambda: self.wave.zoom(1.5)))
        head.addWidget(tbtn("縮小", lambda: self.wave.zoom(1 / 1.5)))
        head.addWidget(tbtn("整首", lambda: self.wave.zoom_fit()))
        al.addLayout(head)
        self.wave = WaveEditor(self)
        self.wave.seek.connect(self.set_playhead)
        self.wave.range_changed.connect(lambda: self.timeline.viewport().update())
        al.addWidget(self.wave, 1)
        rows = [[("✂ 剪開", self.split_at_playhead, "在播放位置把所有音訊剪開"),
                 ("刪除選取", lambda: self.range_op("delete"), "刪掉選取的範圍，後面往前接"),
                 ("只留選取", lambda: self.range_op("keep"), "只保留選取的範圍"),
                 ("選取區靜音", lambda: self.range_op("silence"), "選取範圍變安靜（長度不變）"),
                 ("淡入", lambda: self.range_op("fade_in"), "選取的範圍做淡入"),
                 ("淡出", lambda: self.range_op("fade_out"), "選取的範圍做淡出")],
                [("人聲分離", self.ai_separate, "把歌曲分成人聲和伴奏"),
                 ("降噪", lambda: self.set_on_selected("denoise", True), "去除選取片段的雜音"),
                 ("接上另一首", self.append_song, "在最後面接上另一首歌"),
                 ("輸出音樂", lambda: self.show_right("export"), "存成 MP3 等音樂檔")]]
        for row in rows:
            tools = QHBoxLayout()
            tools.setSpacing(6)
            for text, fn, tip in row:
                tools.addWidget(tbtn(text, fn, tip, obj=""))
            tools.addStretch(1)
            al.addLayout(tools)
        al.addLayout(self._transport(mini=True))
        self.center_stack.addWidget(av)
        from .fxgrid import DemoView
        self.demo_view = DemoView(self)
        self.demo_view.closed.connect(self.close_demo)
        self.center_stack.addWidget(self.demo_view)
        self.top_split.addWidget(self.center_stack)

        # 右邊
        self.right = QFrame()
        self.right.setObjectName("panel")
        self.right.setMinimumWidth(280)
        rl = QVBoxLayout(self.right)
        rl.setContentsMargins(10, 10, 10, 10)
        rl.setSpacing(8)
        rh = QHBoxLayout()
        self.right_title = QLabel("屬性")
        self.right_title.setObjectName("h2")
        rh.addWidget(self.right_title)
        rh.addStretch(1)
        self.b_back = tbtn("返回屬性", lambda: self.show_right("props"), obj="")
        rh.addWidget(self.b_back)
        self.props_view = QSettings("ArchieKUO", APP_NAME).value("props_view", "分區") or "分區"
        self.b_view = tbtn("完整表格", self._toggle_props_view, "切換看法：分區（像 Filmora）／完整表格（全部項目一張表）",
                           obj="", checkable=True)
        self.b_view.setChecked(self.props_view == "表格")
        rh.addWidget(self.b_view)
        rl.addLayout(rh)
        self.kf_bar = QHBoxLayout()
        self.kf_bar.setSpacing(6)
        self.kf_bar.addWidget(tbtn("◆ 關鍵影格", self.add_keyframe, "在目前位置記住位置、大小、旋轉、透明度（做出移動、放大的動畫）", obj=""))
        self.kf_bar.addWidget(tbtn("清除", self.clear_keyframes, "清除這個片段所有的關鍵影格", obj=""))
        self.kf_bar.addWidget(tbtn("重設", self.reset_props, "位置、大小、調色回到預設", obj=""))
        self.kf_bar.addStretch(1)
        self.kf_wrap = QWidget()
        self.kf_wrap.setLayout(self.kf_bar)
        rl.addWidget(self.kf_wrap)
        # 分頁：屬性 / 調色 / 速度曲線
        self.tab_wrap = QWidget()
        tl = QHBoxLayout(self.tab_wrap)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(6)
        self.tab_group = QButtonGroup(self)
        self.tab_btns = []
        for i, name in enumerate(["屬性", "調色", "變速", "◆ 關鍵影格"]):
            b = tbtn(name, obj="seg", checkable=True)
            self.tab_group.addButton(b, i)
            self.tab_btns.append(b)
            tl.addWidget(b, 1)
        self.tab_btns[0].setChecked(True)
        self.tab_group.idClicked.connect(self.set_prop_tab)
        rl.addWidget(self.tab_wrap)
        # v4.17：選到時間軸上的轉場小方塊時：前後兩段的名字、轉場縮圖
        self.trans_info = QLabel("")
        self.trans_info.setObjectName("muted")
        self.trans_info.setWordWrap(True)
        rl.addWidget(self.trans_info)
        self.trans_pic = QLabel()
        self.trans_pic.setAlignment(Qt.AlignCenter)
        self.trans_pic.setMinimumHeight(60)
        rl.addWidget(self.trans_pic)
        from .colorpanel import ColorPanel, SpeedPanel
        # v4.18：Filmora 式 大分頁＋小分頁（分區看法）
        from .propsui import PropNav, SectionPanel, ai_page
        self.prop_nav = PropNav(self)
        self.prop_nav.changed.connect(self._apply_nav)
        self.prop_nav.hide()
        rl.addWidget(self.prop_nav)
        self.prop_stack = CurrentStack()
        self.props = PropTable(self)
        self.props.setMinimumHeight(120)
        self.props_page = CurrentStack()
        self.section_panel = SectionPanel(self)
        self.props_page.addWidget(self.section_panel)
        self.props_page.addWidget(self.props)
        self.ai_props = ai_page(self)
        self.props_page.addWidget(self.ai_props)
        self.props_page.setCurrentWidget(self.props)
        self.prop_stack.addWidget(self.props_page)
        self.color_panel = ColorPanel(self)
        self.prop_stack.addWidget(self.color_panel)
        self.speed_panel = SpeedPanel(self)
        self.prop_stack.addWidget(self.speed_panel)
        from .subpanel import SubPanel
        self.sub_panel = SubPanel(self)
        self.prop_stack.addWidget(self.sub_panel)
        from .kfpanel import KeyframePanel
        self.kf_panel = KeyframePanel(self, tbtn)
        self.prop_stack.addWidget(self.kf_panel)          # 第 5 頁（index 4）
        from .wizard import WizardPanel
        self.wizard_panel = WizardPanel(self)
        self.prop_stack.addWidget(self.wizard_panel)      # 第 6 頁（index 5）：影片精靈
        from .mixer import MixerPanel, MeterBar
        self.master_env = None                            # 預覽混音檔的音量（音量表用）
        self.mixer_panel = MixerPanel(self)
        self.prop_stack.addWidget(self.mixer_panel)       # 第 7 頁（index 6）：混音台
        from .aipanel import AssistantPanel
        self.ai_panel = AssistantPanel(self)
        self.prop_stack.addWidget(self.ai_panel)          # 第 8 頁（index 7）：剪片助手
        self.prop_tab = 0
        rl.addWidget(self.prop_stack, 1)
        self.right_hint = QLabel("")
        self.right_hint.setObjectName("muted")
        self.right_hint.setWordWrap(True)
        rl.addWidget(self.right_hint)
        self.trans_wrap = QWidget()
        twl = QHBoxLayout(self.trans_wrap)
        twl.setContentsMargins(0, 0, 0, 0)
        twl.setSpacing(6)
        self.b_trans_all = tbtn("套用到全部接縫", lambda: self.trans_to_all_seams(), "同一軌每一個接縫都用這個轉場（種類和長度）", obj="")
        self.b_trans_del = tbtn("拿掉這個轉場", lambda: self.remove_trans(), "Delete 也可以", obj="")
        twl.addWidget(self.b_trans_all, 1)
        twl.addWidget(self.b_trans_del, 1)
        rl.addWidget(self.trans_wrap)
        for w_ in (self.trans_info, self.trans_pic, self.trans_wrap):
            w_.hide()
        self.b_do_export = tbtn("開始輸出…", self.do_export, obj="gold")
        self.b_do_export.setMinimumHeight(48)
        rl.addWidget(self.b_do_export)
        self.right_mode = "props"
        self.top_split.setStretchFactor(0, 1)
        self.top_split.setStretchFactor(1, 1)
        self.vsplit.addWidget(self.top_split)

        # 時間軸
        tlw = QFrame()
        tlw.setObjectName("tlbar")
        tv = QVBoxLayout(tlw)
        tv.setContentsMargins(6, 6, 6, 6)
        tv.setSpacing(4)
        tbw = OverflowRow()                         # v4.15：放不下的按鈕收進最右邊「更多 ▾」（像 Filmora）
        tb = tbw.lay
        self.tl_btns = {}
        for text, fn, tip in [("↶ 復原", self.undo, "回到上一步（Ctrl+Z）"), ("↷ 重做", self.redo, "剛才復原的再做一次（Ctrl+Y）"), ("|", None, ""),
                              ("✂ 分割", self.split_at_playhead, "在播放位置剪開（S 或 Ctrl+B）"),
                              ("刪除", lambda: self.delete_selected(), "刪除選取的片段或空白（Delete）"),
                              ("刪除並接上", lambda: self.delete_selected(True), "刪除並把後面往前接上（Shift+Delete）"),
                              ("|", None, ""),
                              ("裁切", self.focus_crop, "裁掉畫面的上下左右"),
                              ("變速 ▾", self._speed_menu, "快轉、慢動作、速度曲線"),
                              ("倒轉", self.toggle_reverse, "倒著播放"),
                              ("定格", self.freeze_frame, "在播放位置定格 2 秒"),
                              ("分離音訊", self.detach_audio, "把影片的聲音分開成一段"),
                              ("|", None, ""),
                              ("標記", self.add_marker, "在播放位置加標記（M）")]:
            if text == "|":
                sep = QFrame()
                sep.setFrameShape(QFrame.VLine)
                sep.setObjectName("vsep")
                tb.addWidget(sep)
                continue
            b = tbtn(text, fn, tip)
            self.tl_btns[text] = b
            tb.addWidget(b)
        tb.addStretch(1)
        # v5.9：吸附／磁吸主軌／自動接合三顆收成一個選單（打勾 = 開著）
        from PySide6.QtGui import QAction
        self.align_menu = QMenu(self)

        def opt(text, fn, on=False):
            x = QAction(text, self)
            x.setCheckable(True)
            x.setChecked(on)
            x.triggered.connect(lambda _=False: fn())
            self.align_menu.addAction(x)
            return x
        self.b_snap = opt("拖曳時自動貼齊　N", lambda: self._toggle("snapping"), True)
        self.b_magnet = opt("最下面的影片軌不留空白，拖曳就是插入", self.toggle_magnetic)
        self.b_ripple = opt("刪除、修短以後，後面自動往前接", self.toggle_auto_ripple)
        self.b_align = tbtn("對齊與接合 ▾", lambda: self.align_menu.exec(self.b_align.mapToGlobal(self.b_align.rect().bottomLeft())),
                            "拖曳貼齊、不留空白、自動往前接：打勾就是開著")
        tb.addWidget(self.b_align)
        self.b_vol = tbtn("音量線", self.toggle_vol_mode, "在聲音片段上點一下加點、拖曳調整音量、右鍵刪點",
                          checkable=True)
        tb.addWidget(self.b_vol)
        tb.addWidget(tbtn("＋ 軌道 ▾", self._track_menu, "加影片軌、音訊軌、文字軌"))
        tb.addSpacing(8)
        tb.addWidget(tbtn("－", lambda: self.timeline.set_zoom(self.timeline.pps / 1.4), "縮小時間軸（Ctrl+滾輪）"))
        from PySide6.QtWidgets import QSlider
        self.zoom_slider = QSlider(Qt.Horizontal)
        self.zoom_slider.setRange(0, 1000)
        self.zoom_slider.setFixedWidth(120)
        self.zoom_slider.setToolTip("時間軸放大縮小（拖曳）")
        self.zoom_slider.setFocusPolicy(Qt.NoFocus)
        self.zoom_slider.installEventFilter(self)      # 滾輪不能改值
        self.zoom_slider.valueChanged.connect(self._zoom_from_slider)
        tb.addWidget(self.zoom_slider)
        tb.addWidget(tbtn("＋", lambda: self.timeline.set_zoom(self.timeline.pps * 1.4), "放大時間軸（Ctrl+滾輪）"))
        tb.addWidget(tbtn("全部", lambda: self.timeline.zoom_fit(), "整個時間軸放進畫面（Ctrl+0）"))
        tbw.finish()
        tv.addWidget(tbw)
        self.timeline = Timeline(self)
        self.timeline.seek.connect(self.set_playhead)
        self.timeline.context.connect(self._clip_menu)
        self.timeline.files_dropped.connect(self.add_media_at)
        tlr = QHBoxLayout()
        tlr.setSpacing(6)
        tlr.addWidget(self.timeline, 1)
        self.meter = MeterBar(self)                       # v5.5：時間軸右邊的音量表
        self.meter.setVisible(str(self.qs.value("show_meter", "1")) != "0")
        tlr.addWidget(self.meter)
        tv.addLayout(tlr, 1)
        self.meter_timer = QTimer(self, interval=50, timeout=self._meter_tick)
        self.meter_timer.start()
        self.vsplit.addWidget(tlw)
        self._layout_timer = QTimer(self, singleShot=True, interval=500, timeout=self._save_layout)
        self.hsplit.splitterMoved.connect(lambda *_: self._layout_timer.start())
        self.vsplit.splitterMoved.connect(lambda *_: self._layout_timer.start())
        self.vsplit.setStretchFactor(0, 5)
        self.vsplit.setStretchFactor(1, 4)
        self.outer_split.addWidget(self.vsplit)
        self.outer_split.addWidget(self.right)
        self.outer_split.setStretchFactor(0, 4)
        self.outer_split.setStretchFactor(1, 1)
        # v4.21：匯出頁（整個主畫面換成匯出頁，不跳視窗）
        self.main_stack = QStackedWidget()
        self.main_stack.addWidget(self.outer_split)
        self.start_page = None
        self.hot_mine = None                              # 從首頁選照片套範本的那一支（proj_token）
        self.export_page = None
        bv.addWidget(self.main_stack, 1)
        v.addWidget(body, 1)

        # ---- 下方工作列
        jb = QFrame()
        jb.setObjectName("jobbar")
        jh = QHBoxLayout(jb)
        jh.setContentsMargins(14, 6, 14, 6)
        jh.setSpacing(10)
        self.status = QLabel("")
        self.status.setObjectName("status")
        line, sw = self.guide.build_bar(self.status)     # v5.9 使用指引：訊息和提醒輪流用同一行，右邊是總開關
        jh.addWidget(line, 1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setFixedWidth(320)
        self.progress.hide()
        jh.addWidget(self.progress)
        self.b_cancel = tbtn("取消", self.cancel_job, obj="")
        self.b_cancel.hide()
        jh.addWidget(self.b_cancel)
        self.b_open = tbtn("開啟資料夾", lambda: self.open_location(self.last_out), obj="")
        self.b_open.hide()
        jh.addWidget(self.b_open)
        jh.addWidget(sw)
        v.addWidget(jb)
        self.setAcceptDrops(True)

    def _transport(self, mini=False):
        h = QHBoxLayout()
        h.setSpacing(6)
        if not mini:
            # v4.15：像 Filmora 分兩排：上面 時間｜格線、截圖、畫質、全螢幕；下面 播放按鈕置中（預覽區可以比較窄）
            outer = QVBoxLayout()
            outer.setSpacing(4)
            top = QHBoxLayout()
            top.setSpacing(6)
            self.time_label = QLabel("00:00.0 / 00:00.0")
            self.time_label.setObjectName("time")
            top.addWidget(self.time_label)
            top.addStretch(1)
            outer.addLayout(top)
            outer.addLayout(h)
        h.addStretch(1)
        for b in (tbtn("⇤", lambda: self.set_playhead(0), "回到開頭（Home）", obj="big"),
                  tbtn("◀", lambda: self.step(-1), "上一格（←）", obj="big")):
            h.addWidget(b)
        b = QPushButton("▶")
        b.setObjectName("play")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(self.toggle_play)
        b.setToolTip("播放 / 暫停（空白鍵）")
        if mini:
            self.b_play2 = b
        else:
            self.b_play = b
        h.addWidget(b)
        h.addWidget(tbtn("▶", lambda: self.step(1), "下一格（→）", obj="big"))
        h.addWidget(tbtn("⇥", lambda: self.set_playhead(self.p.duration()), "到最後（End）", obj="big"))
        h.addStretch(1)
        if not mini:
            self.b_grid = tbtn("格線", lambda: self._grid(), "顯示三分線和安全框", checkable=True)
            top.addWidget(self.b_grid)
            top.addWidget(tbtn("截圖", self.snapshot, "把目前畫面存成圖片"))
            self.b_pq = tbtn(f"畫質：{self.cfg.preview_q} ▾", self._pq_menu, "預覽畫質：電腦慢就選「流暢」（不影響輸出）")
            top.addWidget(self.b_pq)
            top.addWidget(tbtn("⛶", self.fullscreen_preview, "全螢幕播放（F11，Esc 離開）", obj="big"))
            return outer
        else:
            self.time_label2 = QLabel("")
            self.time_label2.setObjectName("time")
            h.addWidget(self.time_label2)
        return h

    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_sized", False):
            self._sized = True
            QTimer.singleShot(0, self._initial_sizes)

    def _initial_sizes(self):
        saved = self.qs.value("layout_sizes_v415b", "")
        if saved:
            try:
                d = json.loads(saved)
                self.right.setVisible(d.get("right", True))
                self.library.setVisible(d.get("left", True))
                self.hsplit.setSizes(d["h"])
                self.vsplit.setSizes(d["v"])
                self.timeline.zoom_fit()
                return
            except Exception:
                pass
        self.apply_layout("預設")

    def _save_layout(self):
        try:
            self.qs.setValue("layout_sizes_v415b", json.dumps({"h": self.hsplit.sizes(), "v": self.vsplit.sizes(),
                                                         "right": self.right.isVisible(),
                                                         "left": self.library.isVisible()}))
        except Exception:
            pass

    def _top_menu(self, which):
        """上面的選單（檔案在 _file_menu）。"""
        if which == "檢視":
            return self._layout_menu(self.b_menu_view)
        m = QMenu(self)
        if which == "編輯":
            for t, fn in [("復原　Ctrl+Z", self.undo), ("重做　Ctrl+Y", self.redo), (None, None),
                          ("剪下　Ctrl+X", self.cut), ("複製　Ctrl+C", self.copy), ("貼上　Ctrl+V", self.paste),
                          ("複製一份　Ctrl+D", self.duplicate), ("刪除　Delete", self.delete_selected), (None, None),
                          ("在播放位置分割　Ctrl+B", self.split_at_playhead), ("全選　Ctrl+A", self.select_all), (None, None),
                          ("複製效果　Ctrl+Alt+C", self.copy_fx), ("貼上效果　Ctrl+Alt+V", self.paste_fx)]:
                m.addSeparator() if t is None else m.addAction(t, fn)
            b_ = self.b_menu_edit
        elif which == "工具":
            for t, fn in [("剪片助手（用說的，我來做）", self.open_assistant), ("影片精靈（選資料夾做成影片）", self.wizard_open), ("AI 健檢（找出整支影片的問題，一次修好）", self.ai_checkup),
                          ("一鍵 AI 修圖　Alt+Shift+A", self.ai_autofix_toggle),
                          ("AI 智慧濾鏡　Alt+Shift+C", self.smart_filter_toggle), (None, None), ("字幕表（整批編輯字幕）", self.open_subs), ("產生配樂", self.make_music),
                          ("剪接點對齊拍子", self.snap_cuts_to_beats), ("挑最好的照片", self.pick_best_media), (None, None),
                          ("設定", lambda: self.show_right("settings"))]:
                m.addSeparator() if t is None else m.addAction(t, fn)
                if t and t.startswith("AI 智慧濾鏡"):
                    from .smartfilter import GROUPS
                    sm = m.addMenu("AI 找照片（照內容選起來）")
                    for g in GROUPS:
                        if g != "其他":
                            sm.addAction(g, lambda g=g: self.select_topic(g))
            b_ = self.b_menu_tools
        else:
            m.addAction("現在適合的技巧", self.guide.show_now)
            m.addAction("全部技巧", self.guide.show_all)
            x = m.addAction("使用指引（提醒和技巧）", lambda: self.guide.set_on(not self.guide.on))
            x.setCheckable(True)
            x.setChecked(self.guide.on)
            m.addSeparator()
            m.addAction("使用說明書　F1", self.show_help)
            m.addAction("快速鍵　Ctrl+Alt+K", self.show_keys)
            m.addAction("新功能", lambda: self.open_help("新功能"))
            m.addAction("顯示卡狀態", lambda: self.open_help("顯示卡"))
            m.addSeparator()
            m.addAction("★ 更新到新版", self.check_update)
            b_ = self.b_menu_help
        m.exec(b_.mapToGlobal(b_.rect().bottomLeft()))

    def _layout_menu(self, anchor=None):
        m = QMenu(self)
        for name, tip in [("預設", "左邊素材、中間預覽、右邊屬性、下面時間軸"), ("大預覽", "預覽畫面最大"),
                          ("大時間軸", "時間軸最高，方便剪輯"), ("大素材區", "左邊素材格子比較寬")]:
            a = m.addAction(f"{name}　（{tip}）", lambda n=name: self.apply_layout(n))
        m.addSeparator()
        a = m.addAction("顯示右邊屬性", lambda: self.toggle_panel("right"))
        a.setCheckable(True)
        a.setChecked(self.right.isVisible())
        a = m.addAction("顯示音量表（時間軸右邊）", self.toggle_meter)
        a.setCheckable(True)
        a.setChecked(not self.meter.isHidden())
        m.addAction("混音台…", lambda: self.show_right("mixer"))
        a = m.addAction("顯示左邊素材", lambda: self.toggle_panel("left"))
        a.setCheckable(True)
        a.setChecked(self.library.isVisible())
        m.addSeparator()
        fm = m.addMenu("字體大小")
        for n in FONT_SCALE:
            a = fm.addAction(n, lambda n=n: self.set_font_size(n))
            a.setCheckable(True)
            a.setChecked(self.cfg.font_size == n)
        zm = m.addMenu("介面縮放（整個畫面放大縮小，重新開啟後生效）")
        for n in UI_ZOOM:
            a = zm.addAction(n, lambda n=n: self._set_zoom(n))
            a.setCheckable(True)
            a.setChecked(self.cfg.ui_zoom == n)
        tm = m.addMenu("時間軸高度")
        for n in UI_SCALE:
            a = tm.addAction(n, lambda n=n: self._set_cfg("ui_scale", n))
            a.setCheckable(True)
            a.setChecked(self.cfg.ui_scale == n)
        m.addSeparator()
        m.addAction("每條分隔線都可以用滑鼠拖曳調整大小，會自動記住").setEnabled(False)
        anchor = anchor if isinstance(anchor, QWidget) else self.b_layout      # 按鈕 clicked 會傳 False 進來
        m.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _set_zoom(self, n):
        self.cfg.ui_zoom = n
        self.qs.setValue("settings", json.dumps(asdict(self.cfg), ensure_ascii=False))
        self.say(f"介面縮放改成 {n}：關掉再重新開啟影音工坊後生效", "ok")

    def _set_cfg(self, key, val):
        setattr(self.cfg, key, val)
        self.settings_changed(key)

    def set_font_size(self, name, save=True):
        self.cfg.font_size = name
        if save:
            self.qs.setValue("settings", json.dumps(asdict(self.cfg), ensure_ascii=False))
        apply_theme(QApplication.instance(), self.cfg.theme == "深色", FONT_SCALE.get(name, 1.0))
        self._apply_density()
        self.say(f"字體大小：{name}", "ok")

    def _apply_density(self):
        """字體大小變了，表格列高、時間軸字也跟著變。"""
        k = FONT_SCALE.get(self.cfg.font_size, 0.86)
        self.timeline.set_font_scale(k)
        self.props.verticalHeader().setDefaultSectionSize(max(28, int(42 * k)))
        try:
            self.sub_panel.table.verticalHeader().setDefaultSectionSize(max(34, int(52 * k)))
        except Exception:
            pass

    def toggle_panel(self, which):
        w = self.right if which == "right" else self.library
        w.setVisible(not w.isVisible())
        self._save_layout()

    def apply_layout(self, name):
        self.right.setVisible(True)
        self.library.setVisible(True)
        W = max(800, self.hsplit.width())
        H = max(500, self.vsplit.height())
        if name == "大預覽":
            side = max(300, int(W * 0.2))
            self.hsplit.setSizes([side, W - side * 2, side])
            self.vsplit.setSizes([int(H * 0.68), H - int(H * 0.68)])
        elif name == "大時間軸":
            side = max(320, int(W * 0.24))
            self.hsplit.setSizes([side, W - side * 2, side])
            self.vsplit.setSizes([int(H * 0.42), H - int(H * 0.42)])
        elif name == "大素材區":
            left = max(420, int(W * 0.36))
            right = max(300, int(W * 0.2))
            self.hsplit.setSizes([left, W - left - right, right])
            self.vsplit.setSizes([int(H * 0.56), H - int(H * 0.56)])
        else:
            # v4.15：照 Filmora 經典版面的比例：素材 38%、預覽 39%、右邊屬性 23%（整條）；上面 57%
            left = max(420, int(W * 0.38))
            right = max(300, int(W * 0.23))
            if W < 1250:            # 小螢幕（1366 寬）：兩邊窄一點，預覽才不會太小
                left, right = max(380, int(W * 0.34)), max(270, int(W * 0.21))
            top = 0.64 if H < 720 else 0.57     # 矮螢幕（768 高）：上面大一點
            self.hsplit.setSizes([left, W - left - right, right])
            self.vsplit.setSizes([int(H * top), H - int(H * top)])
        self.timeline.zoom_fit()
        self._save_layout()

    def eventFilter(self, obj, e):
        from PySide6.QtCore import QEvent
        if e.type() == QEvent.Wheel and obj is getattr(self, "zoom_slider", None):
            return True
        return super().eventFilter(obj, e)

    def _zoom_from_slider(self, v):
        if getattr(self, "_zoom_sync", False):
            return
        import math
        pps = math.exp(math.log(2.0) + (math.log(800.0) - math.log(2.0)) * v / 1000)
        self.timeline.set_zoom(pps)

    def sync_zoom_slider(self):
        import math
        if not hasattr(self, "zoom_slider"):
            return
        v = int((math.log(max(2.0, self.timeline.pps)) - math.log(2.0)) / (math.log(800.0) - math.log(2.0)) * 1000)
        self._zoom_sync = True
        self.zoom_slider.setValue(v)
        self._zoom_sync = False

    def _pq_menu(self):
        m = QMenu(self)
        for n, tip in [("流暢", "最快，畫面比較粗"), ("標準", ""), ("清晰", "最清楚，電腦要快")]:
            a = m.addAction(n + (f"（{tip}）" if tip else ""), lambda n=n: self._set_pq(n))
            a.setCheckable(True)
            a.setChecked(self.cfg.preview_q == n)
        m.exec(self.b_pq.mapToGlobal(self.b_pq.rect().bottomLeft()))

    def _set_pq(self, n):
        self.cfg.preview_q = n
        self.b_pq.setText(f"畫質：{n} ▾")
        self.settings_changed("preview_q")

    def focus_crop(self):
        c = self.primary_clip()
        if not c or c.kind not in ("video", "photo"):
            self.say("先點選要裁切的影片或照片", "warn")
            return
        self.show_right("props")
        self.set_prop_tab(0)
        if not self.right.isVisible():
            self.right.show()
        try:
            self.focus_prop_key("crop_l")
        except Exception:
            pass
        self.say("右邊「裁切左 / 右 / 上 / 下」輸入要裁掉的百分比，按 Enter 確定")

    def _grid(self):
        self.canvas.show_grid = self.b_grid.isChecked()
        self.canvas.update()

    def toggle_snap_key(self):
        self._toggle("snapping")
        if hasattr(self, "b_snap"):
            self.b_snap.setChecked(self.snapping)

    def _toggle(self, attr):
        setattr(self, attr, not getattr(self, attr))
        self.say(("開啟" if getattr(self, attr) else "關閉") + {"snapping": "拖曳時自動貼齊"}.get(attr, attr))

    def focus_finder(self):
        self.finder.setFocus(Qt.ShortcutFocusReason)

    def _shortcuts(self):
        def sc(key, fn):
            s = QShortcut(QKeySequence(key), self)
            s.setContext(Qt.WindowShortcut)
            s.activated.connect(fn)
        sc("Ctrl+F", self.focus_finder)      # 想做什麼：打字找功能
        sc("Space", self.toggle_play)
        sc("S", self.split_at_playhead)
        sc("Ctrl+B", self.split_at_playhead)
        sc("Delete", lambda: self.delete_selected())
        sc("Shift+Delete", lambda: self.delete_selected(True))
        sc("Ctrl+Z", self.undo)
        sc("Ctrl+Y", self.redo)
        sc("Ctrl+Shift+Z", self.redo)
        sc("Ctrl+C", self.copy)
        sc("Ctrl+V", self.paste)
        sc("Ctrl+D", self.duplicate)
        sc("Ctrl+Alt+C", self.copy_fx)
        sc("Ctrl+Alt+V", self.paste_fx)
        sc("Ctrl+A", self.select_all)
        sc("Ctrl+S", self.save)
        sc("Ctrl+Shift+S", self.save_as)
        sc("Ctrl+O", self.open_project)
        sc("Ctrl+N", self.new_project)
        sc("Ctrl+E", lambda: self.show_right("export"))
        sc("Ctrl+I", self.import_media)
        # ← →：有選片段就移動片段（一格），沒選就移動播放位置；Shift 一次 1 秒；Ctrl 一定移動播放位置
        sc("Left", lambda: self.arrow(-1, False))
        sc("Right", lambda: self.arrow(1, False))
        sc("Shift+Left", lambda: self.arrow(-1, True))
        sc("Shift+Right", lambda: self.arrow(1, True))
        # ---- 和 Filmora 一樣的快速鍵
        sc(",", lambda: self.step(-1))                  # 一定是播放位置上一格 / 下一格
        sc(".", lambda: self.step(1))
        sc("Ctrl+Left", lambda: self.select_neighbor(-1))
        sc("Ctrl+Right", lambda: self.select_neighbor(1))
        sc("Alt+Left", lambda: self.arrow(-1, False))
        sc("Alt+Right", lambda: self.arrow(1, False))
        sc("Ctrl+T", self.default_transition)                  # 加預設轉場
        sc("Alt+Shift+Left", lambda: self.swap_neighbor(-1))     # 和前 / 後一個片段交換
        sc("Alt+Shift+Right", lambda: self.swap_neighbor(1))
        sc("Alt+Up", lambda: self.nudge_track(-1))
        sc("Alt+Down", lambda: self.nudge_track(1))
        sc("Shift+Up", lambda: self.goto_marker(-1))
        sc("Shift+Down", lambda: self.goto_marker(1))
        sc("Shift+Home", lambda: self.goto_clip_edge(False))
        sc("Shift+End", lambda: self.goto_clip_edge(True))
        sc("Shift+Z", lambda: self.timeline.zoom_fit())
        sc("Ctrl+X", self.cut)
        sc("Alt+Del", self.close_gaps_or_gap)
        sc("Alt+[", lambda: self.trim_to_playhead("start"))
        sc("Alt+]", lambda: self.trim_to_playhead("end"))
        sc("Q", lambda: self.ripple_trim("start"))           # 剪映：刪左邊並接上
        sc("W", lambda: self.ripple_trim("end"))             # 剪映：刪右邊並接上
        sc("Ctrl+Shift+B", self.split_all_tracks)
        sc("J", lambda: self.shuttle(-1))                   # J 倒退 5 秒、K 暫停、L 播放
        sc("K", lambda: self.shuttle(0))
        sc("L", lambda: self.shuttle(1))
        sc("N", self.toggle_snap_key)                        # 吸附開關
        sc("Ctrl+Up", lambda: self.volume_step(1))           # 選取片段音量 ±10%
        sc("Ctrl+Down", lambda: self.volume_step(-1))
        sc("Ctrl+Alt+F", self.audio_fade_toggle)             # 聲音淡入淡出 1 秒（再按拿掉）
        sc("Ctrl+Alt+U", self.loudness_match)                # 選取片段音量統一（量大聲小聲調成一樣）
        sc("Ctrl+Alt+O", self.sort_by_time)                   # 選取的連續片段依拍攝時間排（只選一個 = 同一軌全部）
        sc("Ctrl+Alt+W", self.select_duplicates)             # 找出重複（幾乎一樣）的照片並選起來
        sc("Ctrl+Alt+J", self.select_blurry)                 # 找出拍糊（失焦、手震）的照片並選起來
        sc("Ctrl+Shift+I", self.dull_speed_toggle)           # 影片裡不動又安靜的無聊段落自動 3 倍速（再按改回）
        sc("Ctrl+Shift+W", self.black_bars_toggle)           # 自動裁掉影片／照片的黑邊（再按改回）
        sc("Ctrl+Shift+Y", self.text_beat_toggle)            # 標題、字卡的出現和消失對齊音樂拍子（再按改回）
        sc("Ctrl+Shift+Q", self.safe_zone_toggle)            # 直式影片的字躲開抖音／Shorts 介面擋住的地方（再按改回）
        sc("Ctrl+Shift+U", self.select_bad_exposure)         # 找出曝光壞掉（全黑、白掉）的照片並選起來
        sc("Ctrl+Alt+Q", self.blur_fill_toggle)              # 比例不合的照片改模糊背景（再按改回填滿）
        sc("Ctrl+Shift+F", self.face_crop_toggle)            # 照片填滿時對準人臉（不切到頭，再按改回置中）
        sc("Ctrl+Shift+K", self.highlight_trim_toggle)       # 長影片只留最精彩的 6 秒（再按改回）
        sc("Ctrl+Shift+P", self.face_push_toggle)            # 照片慢慢推近人臉（再按拿掉）
        sc("Alt+Shift+B", self.beauty_toggle)                # 有人臉的照片影片自動自然美顏（再按拿掉）
        sc("Alt+Shift+Y", self.audio_sync)                   # v5.2 聲音對齊：選的片段照聲音波形自動對齊第一段
        sc("Alt+Shift+W", self.white_balance_toggle)         # AI 白平衡：偏黃、偏藍、偏綠自動校正（再按拿掉）
        sc("Alt+Shift+S", self.ai_sharpen_toggle)            # AI 清晰：有點糊的照片影片自動加銳利（再按拿掉）
        sc("Alt+Shift+H", self.dehaze_toggle)                # AI 去霧：霧濛濛、灰灰白白的照片影片拉回清楚（再按拿掉）
        sc("Alt+Shift+N", self.ai_denoise_toggle)            # AI 降噪：夜景、暗處的顆粒變乾淨（再按拿掉）
        sc("Alt+Shift+C", self.smart_filter_toggle)          # AI 智慧濾鏡：看懂照片內容挑濾鏡（再按拿掉）
        sc("Alt+Shift+V", self.vivid_toggle)                 # AI 鮮豔：灰灰淡淡的照片影片顏色變漂亮（再按拿掉）
        sc("Alt+Shift+A", self.ai_autofix_toggle)            # 一鍵 AI 修圖：白平衡＋去霧＋補光＋降噪＋清晰＋鮮豔（再按全部拿掉）
        sc("Alt+Shift+M", self.face_mosaic_toggle)           # AI 人臉馬賽克（再按改模糊，第三次拿掉）
        sc("Alt+Shift+P", self.portrait_pair_toggle)         # 橫式影片裡的直式照片兩張兩張並排（再按改回）
        sc("Alt+Shift+F", self.face_align_toggle)            # 臉部對齊：每張照片兩眼在同一個位置、一樣大（孩子長大影片，再按改回）
        sc("Ctrl+Shift+T", self.rhythm_durations)            # 照片跟著音樂快慢（副歌快、前奏慢，再按回原本）
        sc("Ctrl+Shift+H", self.flash_beats_toggle)          # 副歌、爆點的強拍加白光閃（再按拿掉）
        sc("Ctrl+Shift+L", self.level_horizon_toggle)        # 拍歪的照片自動轉正（再按改回）
        sc("Ctrl+Shift+E", self.music_remix_toggle)          # 音樂中間自動拿掉小節，結尾剛好配影片（再按接回）
        sc("Ctrl+Shift+D", self.burst_best)                  # 連拍挑最好的一張，其他選起來（按 Shift+Delete 刪掉）
        sc("Ctrl+Shift+O", self.travel_titles_toggle)        # 旅行片頭、每天章節、片尾（讀照片日期和 GPS；再按拿掉）
        sc("Ctrl+Shift+N", self.slowmo_peak_toggle)          # 影片最精彩的一刻自動慢動作（再按改回）
        sc("Ctrl+Shift+J", self.smart_transitions)           # AI 依前後畫面挑轉場（換一天黑場、相似疊影、亮暗差閃白…）
        sc("Ctrl+Shift+A", self.backlight_fix_toggle)        # AI 補光：逆光人臉、太暗、天空過曝（再按拿掉）
        sc("Ctrl+Shift+V", self.spread_similar)              # 很像的照片（同地方連拍）不要排在一起，盡量保持原本順序
        sc("Ctrl+Alt+Z", self.date_place_toggle)             # 照片上方加「拍攝日期 · 城市」小字（再按拿掉）
        sc("Ctrl+Alt+E", self.fit_to_music)                  # 選取的照片拉長／縮短到剛好在音樂結束時結束
        sc("Ctrl+Alt+T", self.transition_to_all)             # 第一個有轉場的那一種套到其他選取的（或同一軌全部）
        sc("Ctrl+Alt+Y", self.transition_mix)                # 每個接點換不同的柔和轉場（再按換一組）
        sc("Ctrl+Alt+N", self.color_unify)                  # 色調統一（只選一個 = 同一軌全部）
        sc("Ctrl+Alt+A", self.trans_sfx_toggle)             # 有轉場的地方自動配「咻」音效（再按拿掉）
        sc("Ctrl+Alt+B", self.bookend_fade)                 # 開頭淡入、結尾淡出到黑畫面（再按拿掉）
        sc("Ctrl+Alt+I", self.rainbow_order)                 # 選取的連續片段依照片顏色排成彩虹（只選一個 = 同一軌全部）
        sc("Ctrl+Alt+P", self.smart_durations)               # 照片依內容調長短（人多、細節多久一點；總長不變；再按回原本）
        sc("Ctrl+Alt+X", self.transition_clear)              # 拿掉選取片段的轉場（只選一個 = 同一軌全部）
        sc("Ctrl+Alt+M", self.auto_motion_toggle)            # 選取的照片加不同的慢慢運鏡（再按確認後拿掉）
        sc("Ctrl+Shift+Up", lambda: self.dur_step(1))        # 選取片段長 / 短 0.5 秒，後面跟著移
        sc("Ctrl+Shift+Down", lambda: self.dur_step(-1))
        sc("Ctrl+Alt+L", self.dur_match)                     # 選取的片段都跟第一個點的一樣長
        sc("Ctrl+Alt+R", self.reverse_order)                 # 選取的連續片段順序倒過來
        sc("Ctrl+Alt+H", self.shuffle_order)                 # 選取的連續片段打亂順序
        sc("Ctrl+Shift+Right", lambda: self.select_side(True))
        sc("Ctrl+Shift+Left", lambda: self.select_side(False))
        sc("Alt+C", self.focus_crop)
        sc("Ctrl+Alt+Right", lambda: self.rotate90(1))
        sc("Ctrl+Alt+Left", lambda: self.rotate90(-1))
        sc("Ctrl+Alt+G", self.ungroup_selected)
        sc("Ctrl+R", self._speed_menu)
        sc("Alt+F", self.freeze_frame)
        sc("Ctrl+Alt+D", self.detach_audio)
        sc("Ctrl+Shift+M", self.mute_selected)
        sc("Alt+S", self.ai_stabilize)
        sc("Ctrl+Shift+C", lambda: (self.show_right("props"), self.set_prop_tab(1)))
        sc("Alt+M", self.ai_color_match)
        sc("Alt+X", self.ai_motion_track)
        sc("Alt+R", self.toggle_record)
        sc("[", lambda: self.goto_keyframe(-1))
        sc("]", lambda: self.goto_keyframe(1))
        sc("Alt+Return", self.fullscreen_preview)
        sc("Ctrl+Alt+S", self.snapshot)
        sc("Ctrl+Shift+X", self.clear_in_out)
        sc("X", self.select_clip_range)
        sc("Shift+X", self.clear_in_out)
        sc("F2", self.rename_clip)
        sc("Ctrl+Shift+R", self.reveal_clip)
        sc("F1", self.show_help)
        sc("Ctrl+Alt+K", self.show_keys)
        sc("Ctrl+/", self.pause)
        for i in range(8):
            sc(f"Alt+{i + 1}", lambda i=i: self.add_color_marker(i))
        sc("Shift+I", lambda: self.insert_media(self.library.selected_media()))
        sc("Shift+O", lambda: self.overwrite_media(self.library.selected_media()))
        sc("Up", lambda: self.jump_edit(-1))
        sc("Down", lambda: self.jump_edit(1))
        sc("Home", lambda: self.set_playhead(0))
        sc("End", lambda: self.set_playhead(self.p.duration()))
        sc("I", lambda: self.set_in_out(0))
        sc("O", lambda: self.set_in_out(1))
        sc("M", self.add_marker)
        sc("Escape", lambda: self.select([]))
        sc("Ctrl+=", lambda: self.timeline.set_zoom(self.timeline.pps * 1.5))
        sc("Ctrl+-", lambda: self.timeline.set_zoom(self.timeline.pps / 1.5))
        sc("Ctrl+0", lambda: self.timeline.zoom_fit())
        sc("F11", self.fullscreen_preview)
        sc("Ctrl+G", self.group_selected)
        sc("Ctrl+Shift+G", lambda: self.set_on_selected("chroma", True))

    def _init_player(self):
        if os.environ.get("AV_SMOKE") and not os.environ.get("AV_AUDIO_TEST"):
            return
        try:
            from mvmaker.player import AudioPlayer
            self.player = AudioPlayer(self)
            self.player.message.connect(lambda m: self.say(m, "warn"))
            self.player.stateChanged.connect(self._player_state)
        except Exception:
            traceback.print_exc()
            self.player = None

    # ================================================================ 狀態 / 編輯基礎
    def say(self, msg, kind=""):
        self.status.setText(msg)
        self.status.setProperty("kind", kind)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.guide.said(kind)
        self.helper.on_say(msg, kind)

    def checkpoint(self):
        self.hist.push(self.p)
        self.p_rev += 1

    def cancel_checkpoint(self):
        if self.hist.undo_stack:
            self.hist.undo_stack.pop()

    def after_edit(self, audio=True, refresh_props=True):
        """每次修改完：重畫、存檔、（需要時）重新準備聲音。"""
        self.p_rev += 1
        self.sel = [cid for cid in self.sel if self.p.clip(cid)]
        if self.magnetic and self.p.mode == "video":
            self.p.pack_track(self.p.main_track().id)
        unstack_audio(self.p)
        if audio:
            self.audio_sig = ""
        self._check_reverse()
        self.timeline.update_scroll()
        self.render_timer.start()
        self.wave.update()
        if self.right_mode == "subs":
            QTimer.singleShot(0, self.sub_panel.reload)
        if refresh_props and self.right_mode == "props":
            self.refresh_props()
        elif self.right_mode == "props":
            self.props.refresh()
        elif self.right_mode == "mixer" and refresh_props:
            self.mixer_panel.load()
        self.save_timer.start()
        self.update_time_label()

    def live_update(self, props=False):
        self.p_rev += 1
        self.render_timer.start()
        self.timeline.viewport().update()
        if props and self.right_mode == "props":
            self.props.refresh()

    def refresh_all(self):
        self.p_rev += 1
        self.mode_group.button(0 if self.p.mode == "video" else 1).setChecked(True)
        for r, b in self.ratio_btns.items():
            b.setChecked(self.p.ratio == r)
        self.b_more_ratio.setChecked(self.p.ratio not in self.ratio_btns)
        if self.compact_top:
            self.b_more_ratio.setText(f"{self.p.ratio} ▾")
        self.library.refresh_media()
        self.set_mode(self.p.mode, quiet=True)
        self.timeline.update_scroll()
        self.refresh_props()
        self.render_timer.start()
        self.update_time_label()
        self.setWindowTitle(f"{APP_NAME} v{VERSION} — {self.p.name}" + (f"（{self.p.path}）" if self.p.path else ""))

    def update_time_label(self):
        txt = f"{fmt_time(self.playhead)} / {fmt_time(self.p.duration())}"
        self.time_label.setText(txt)
        self.time_label2.setText(txt)

    # ================================================================ 選取 / 屬性
    def select(self, ids):
        if getattr(self, "_pick_ref", False) and len(ids) == 1:
            ref = self.p.clip(ids[0])
            if ref and ref.id not in getattr(self, "_match_targets", []):
                self.finish_color_match(ref)
                ids = list(self._match_targets)
        ids = self.expand_groups(ids)
        self.sel = list(dict.fromkeys(ids))
        self.sel_track = ""
        self.sel_gap = None
        self.sel_trans = ""
        self.timeline.viewport().update()
        if self.right_mode == "assistant":
            pass
        elif self.right_mode != "props":
            self.show_right("props")
        else:
            self.refresh_props()
        self.canvas.update()

    def select_gap(self, gap):
        self.sel_trans = ""
        self.sel = []
        self.sel_track = ""
        self.sel_gap = gap
        if gap:
            self.say(f"選取了 {gap[2] - gap[1]:.1f} 秒的空白：按 Delete（或右鍵）把後面的片段往前接上", "")
        self.timeline.viewport().update()
        if self.right_mode == "props":
            self.refresh_props()

    def select_track(self, tid):
        self.sel_trans = ""
        self.sel = []
        self.sel_gap = None
        self.sel_track = tid
        self.show_right("props")
        self.timeline.viewport().update()

    def select_all(self):
        self.select([c.id for c in self.p.clips])

    def select_side(self, after: bool):
        """Ctrl+Shift+→ / ←：選取播放位置後面 / 前面的全部片段（有選片段就只選那一軌，沒選就全部軌道；鎖住的軌道不算）。"""
        t = self.playhead
        cur = self.primary_clip()
        tracks = {cur.track} if cur else {tr.id for tr in self.p.tracks if not tr.locked}
        ids = [c.id for c in self.p.clips if c.track in tracks and
               ((c.start >= t - 1e-3) if after else (c.end <= t + 1e-3))]
        if not ids:
            self.say("播放位置" + ("後面" if after else "前面") + "沒有片段", "warn")
            return
        self.select(ids)
        self.say(f"選了播放位置{'後面' if after else '前面'} {len(ids)} 個片段（可以一起拖、按 Delete 刪除）")

    def primary_clip(self) -> Clip | None:
        return self.p.clip(self.sel[0]) if self.sel else None

    def focus_props(self):
        self.show_right("props")
        if self.props_page.currentWidget() is self.section_panel:
            self.section_panel.setFocus()
        else:
            self.props.setFocus()

    def _sections_mode(self) -> bool:
        return getattr(self, "props_view", "分區") != "表格"

    def _toggle_props_view(self):
        self.props_view = "表格" if self.b_view.isChecked() else "分區"
        self.qs.setValue("props_view", self.props_view)
        self.section_panel.clear()
        self.refresh_props()

    def _props_refreshed(self):
        sp = getattr(self, "section_panel", None)
        if sp is not None and self.props_page.currentWidget() is sp:
            sp.refresh_values()

    def _apply_nav(self):
        """分區看法：依大分頁／小分頁決定右邊顯示什麼。"""
        c = self.primary_clip()
        if not (self._sections_mode() and c and not self.prop_nav.isHidden() and self.prop_nav.kind == c.kind):
            self.props_page.setCurrentWidget(self.props)
            return
        _sname, (page, secs) = self.prop_nav.current()
        if page == "sec":
            self.props_page.setCurrentWidget(self.section_panel)
            self.section_panel.load(secs)
            self.set_prop_tab(0, sync=False)
        elif page == "ai":
            self.props_page.setCurrentWidget(self.ai_props)
            self.set_prop_tab(0, sync=False)
        else:
            self.set_prop_tab({"color": 1, "speed": 2, "kf": 3}[page], sync=False)

    def focus_prop_key(self, key) -> bool:
        """跳到某一個屬性讓使用者輸入（分區看法會先切到那一區、打開它）。"""
        c = self.primary_clip()
        if self._sections_mode() and c and not self.prop_nav.isHidden():
            hit = self.prop_nav.find_key(key)
            if hit:
                self.prop_nav.pick(*hit)
                return self.section_panel.focus_key(key)
        return self.props.focus_key(key)

    def set_prop_tab(self, i, sync=True):
        if sync and self._sections_mode() and getattr(self, "prop_nav", None) is not None and not self.prop_nav.isHidden():
            want = {1: "color", 2: "speed", 3: "kf"}.get(i)
            if want and self.prop_nav.select_page(want):
                pass
            elif i == 0:
                _sn, (pg, _s) = self.prop_nav.current()
                if pg not in ("sec", "ai"):
                    self.prop_nav.pick(self.prop_nav.tabs()[0])
                    return
        self.prop_tab = i
        for k, b in enumerate(self.tab_btns):
            b.setChecked(k == i)
        self.prop_stack.setCurrentIndex(4 if i == 3 else i)
        # 關鍵影格表欄位多：右邊暫時加寬，離開這一頁再還原
        if i == 3 and not getattr(self, "_kf_hs", None):
            sz = self.hsplit.sizes()
            if len(sz) == 3 and sz[2] < 520:
                self._kf_hs = sz
                add = 520 - sz[2]
                self.hsplit.setSizes([sz[0], max(300, sz[1] - add), 520])
        elif i != 3 and getattr(self, "_kf_hs", None):
            self.hsplit.setSizes(self._kf_hs)
            self._kf_hs = None
        self.kf_wrap.setVisible(i != 3 and self.right_mode == "props" and bool(self.primary_clip() and self.primary_clip().is_visual()))
        self.right_hint.setVisible(i != 3)
        c = self.primary_clip()
        if i == 1:
            self.color_panel.load(c)
        elif i == 2:
            self.speed_panel.load(c)
        elif i == 3:
            self.kf_panel.load(c)

    def _update_tabs(self, c):
        if self._sections_mode():
            self.tab_wrap.hide()
            if c is not None and self.right_mode == "props" and self.prop_nav.load(c.kind):
                return                      # 等屬性表換好再 _apply_nav（refresh_props 後面）
            self.prop_nav.hide()
            self.props_page.setCurrentWidget(self.props)
            self.set_prop_tab(0, sync=False)
            return
        self.prop_nav.hide()
        self.props_page.setCurrentWidget(self.props)
        can_color = bool(c and c.kind in ("video", "photo", "adjust")) and self.right_mode == "props"
        can_speed = bool(c and c.kind in ("video", "audio")) and self.right_mode == "props"
        self.tab_btns[1].setVisible(can_color)
        self.tab_btns[2].setVisible(can_speed)
        can_kf = bool(c and c.is_visual()) and self.right_mode == "props"
        self.tab_btns[3].setVisible(can_kf)
        self.tab_wrap.setVisible(can_color or can_speed or can_kf)
        tab = self.prop_tab
        if (tab == 1 and not can_color) or (tab == 2 and not can_speed) or (tab == 3 and not can_kf):
            tab = 0
        self.set_prop_tab(tab)

    def refresh_props(self):
        if self.right_mode == "mixer":           # 混音台開著（復原、換專案）：重新列軌道
            self.mixer_panel.load()
            return
        if self.right_mode == "assistant":       # 助手開著：點時間軸是為了說「這張…」，不要換成屬性
            return
        for w_ in (self.trans_info, self.trans_pic, self.trans_wrap):
            w_.hide()
        if not self.sel and self.sel_trans:
            tc = self.trans_clip()
            if tc is not None:
                self.kf_wrap.hide()
                self._update_tabs(None)
                self.prop_stack.setCurrentIndex(0)
                self.show_trans_props(tc)
                return
            self.sel_trans = ""
        c = self.primary_clip()
        self.kf_wrap.setVisible(self.right_mode == "props" and bool(c and c.is_visual()))      # 字幕表、精靈、設定用不到
        self._update_tabs(c)
        if c:
            same = [x for cid in self.sel if (x := self.p.clip(cid)) and x.kind == c.kind]
            self.props.set_targets(c.kind, same)
            if self._sections_mode() and not self.prop_nav.isHidden():
                self._apply_nav()
            name = {"video": "影片", "photo": "照片", "audio": "聲音", "text": "文字", "color": "色塊",
                    "adjust": "調整圖層", "element": "元素", "card": "字卡"}.get(c.kind, c.kind)
            self.right_title.setText(f"屬性：{name}" + (f"（{len(same)} 個）" if len(same) > 1 else ""))
            hint = f"關鍵影格 {len(c.keyframes)} 個。" if c.keyframes else ""
            self.right_hint.setText(hint + "數字欄位可以直接打數字，按 Enter 確定。")
        elif self.sel_track and self.p.track(self.sel_track):
            t = self.p.track(self.sel_track)
            self.props.set_targets("track_audio" if t.kind == "audio" else "track", [t])
            self.right_title.setText(f"軌道：{t.name}")
            self.right_hint.setText("")
        else:
            self.props.set_targets("project", [self.p])
            self.right_title.setText("專案設定")
            self.right_hint.setText("點時間軸上的片段，這裡就會顯示它的屬性。")

    # ---------------------------------------------------------------- v4.21 匯出頁
    def open_export_page(self):
        if self.export_page is None:
            from .exportpage import ExportPage
            self.export_page = ExportPage(self)
            self.main_stack.addWidget(self.export_page)
        self.pause()
        self.main_stack.setCurrentWidget(self.export_page)
        self.export_page.load()

    # ---------------------------------------------------------------- v5.9 開始畫面
    def show_start_page(self):
        if self.start_page is None:
            from .startpage import StartPage
            self.start_page = StartPage(self)
            self.main_stack.addWidget(self.start_page)
        if self.export_page_open():
            self.close_export_page()
            if self.export_page_open():                  # 匯出中不能離開
                return
        self.pause()
        self.start_page.load()
        self.main_stack.setCurrentWidget(self.start_page)
        self._home_top(True)

    def start_page_open(self) -> bool:
        return self.start_page is not None and self.main_stack.currentWidget() is self.start_page

    def close_start_page(self):
        if self.start_page_open():
            self.main_stack.setCurrentWidget(self.outer_split)
            self._home_top(False)
            QTimer.singleShot(0, self.timeline.zoom_fit)

    def start_continue(self, path):
        """繼續上次的：None = 現在開著的這一支；"?" = 選檔案。"""
        if path == "?":
            path, _ = QFileDialog.getOpenFileName(self, "開啟專案", self._start_dir("proj_dir"), "影音工坊專案 (*.avproj)")
            if not path:
                return
        if path:
            self.load_project(path)
        self.close_start_page()

    def start_way(self, k):
        """首頁的每一格：先選檔案（按取消就留在首頁），再開一支新的（做到一半的先存好），一路帶到做好或可以開始改。"""
        lib = self.library
        photo_f = "照片 (*.jpg *.jpeg *.png *.webp *.bmp *.heic *.heif)"
        if k in ("photos", "mv"):
            d = QFileDialog.getExistingDirectory(self, "選照片的資料夾" if k == "photos" else "選放了歌、歌詞和照片的資料夾", self._start_dir())
            if not d:
                return
            self.qs.setValue("media_dir", d)
            self._start_new()
            self.wizard_open() if k == "photos" else self.lyric_mv_open()
            self.wizard_panel.set_folder(d)
            self.say("看一下右邊的設定，不改也可以，再按最下面金色的「★ 做成影片」", "ok")
            return
        if k in ("blank", "templates", "tips"):
            if k == "blank" or not self.p.clips:
                self._start_new()
            else:
                self.close_start_page()
            if k == "templates":
                lib.show_page("爆款")
            elif k == "tips":
                self.guide.show_all()
            else:
                lib.show_page("素材")
            return
        title, flt = {"photo3d": ("選要變立體的照片（可以選好幾張）", photo_f), "fix": ("選要修的照片（可以選好幾張）", photo_f),
                      "subs": ("選一支有人說話的影片", "影片 (*.mp4 *.mov *.m4v *.mkv *.avi *.webm *.mts)"),
                      "edit": ("選照片和影片（可以選好幾個）", MEDIA_FILTER)}.get(k, ("選幾張照片或影片（6 張以上最好看）", MEDIA_FILTER))
        files, _ = QFileDialog.getOpenFileNames(self, title, self._start_dir(), flt)
        if not files:
            return
        self.qs.setValue("media_dir", os.path.dirname(files[0]))
        self._start_new()
        self.add_to_library(files)
        if k in ("hot", "vertical", "greet"):
            return self._start_template(k)
        lib.show_page("素材")
        self.append_media(files)
        self.select([])
        self.set_playhead(0.0)
        self.timeline.zoom_fit()
        if k == "photo3d":
            def go():
                self.checkpoint()
                ways = ("3D推近", "3D左右", "3D環繞", "3D上下")
                for i, c in enumerate(c for c in self.p.clips if c.kind == "photo"):
                    c.photo3d, c.photo3d_amount = ways[i % len(ways)], 1.4
                self.after_edit()
                from .guide import _page
                _page("效果", "AI 3D 照片")(self)
                self.say("照片變立體了，按 ▶ 播放看看。想換動法：點一張照片，雙擊左邊別的樣子", "ok")
            self.ensure_model("midas", go, "AI 3D 照片")
        elif k == "fix":
            self.ai_autofix_toggle()
        elif k == "subs":
            self.ai_subtitles()
        else:
            self.say("都排上時間軸了：拖著走可以換順序，把左邊的「轉場」拖到兩段中間", "ok")

    def _start_new(self):
        if self.p.clips or self.p.media:
            self.fresh_project()
        if self.p.ratio != "16:9":                           # 上一支是直式，新的一支先回橫式
            self.p.ratio = "16:9"
            self.refresh_all()
        self.close_start_page()
        self.show_right("props")                             # 上一支開著的精靈、混音台先收起來

    def _start_template(self, k):
        """範本：開到那一類，用剛選的照片直接預覽第一款（換別款，照片會留著）。"""
        from . import hot
        from .guide import _page
        cat, name = None, "照片牆拉近"
        if k == "vertical":
            cat, name = "熱門卡點", "發光卡點"
            self.p.ratio = "9:16"
            self.refresh_all()
        elif k == "greet":
            import datetime
            from .autodirector import HOLIDAY_TPL, holiday_of
            cat, name = "節日祝福", "紅包開好運"
            try:                                             # 接近哪個節日就先放哪一款
                t = datetime.datetime.now()
                for d in range(0, 21):
                    h = holiday_of(t + datetime.timedelta(days=d))
                    names = [n for n in HOLIDAY_TPL.get(h, []) if n in hot.HOT] if h else []
                    if names:
                        name = names[0]
                        break
            except Exception:
                pass
        if name not in hot.HOT:
            name = next(n for n in hot.HOT if cat in (None, hot.HOT[n]["cat"]))
        ti, ei = self.library.pages["爆款"]
        self.library._switch(ti)
        self.library.tab_pages[ti].select(ei, cat)
        self._vs_saved = self.vsplit.sizes()                 # 時間軸還是空的：預覽先放大（離開示範就還原）
        tot = sum(self._vs_saved)
        self.vsplit.setSizes([int(tot * 0.76), tot - int(tot * 0.76)])
        self.demo_view.hot_panel.slots = []
        self.demo_view.hot_panel.auto_fill()
        self.hot_mine = self.proj_token
        self.show_demo("hot", name)
        self.say("這是你的照片套進去的樣子。左邊可以換別款，喜歡就按「★ 做成影片」" + ("（做好是手機直式）" if k == "vertical" else ""), "ok")

    def _home_top(self, home: bool):
        """首頁上面只留選單、搜尋、設定；剪輯用的按鈕先收起來。"""
        ws = [*self.mode_group.buttons(), *self.ratio_btns.values(), self.b_more_ratio, self.b_layout, self.b_export]
        if home and not getattr(self, "_home_hidden", None):
            self._home_hidden = [w for w in ws if not w.isHidden()]
            for w in self._home_hidden:
                w.hide()
        elif not home and getattr(self, "_home_hidden", None):
            for w in self._home_hidden:
                w.show()
            self._home_hidden = None

    def close_export_page(self):
        if self.export_page is not None and self.export_page.state == "run":
            self.say("匯出中：要先按「停止」才能回到剪輯（或等它做完）", "warn")
            return
        self.main_stack.setCurrentWidget(self.outer_split)
        if self.export_page is not None and self.export_page.state == "done":
            self.export_page._set_state("edit")

    def export_page_open(self) -> bool:
        return self.export_page is not None and self.main_stack.currentWidget() is self.export_page

    def export_folders(self) -> list:
        from .exportpage import FOLDER_PICK, _videos_dir
        try:
            lst = json.loads(self.qs.value("out_dirs", "[]") or "[]")
        except Exception:
            lst = []
        cur = self.exp.folder
        out = [d for d in [cur] + lst + [_videos_dir()] if d and os.path.isdir(d)]
        return list(dict.fromkeys(out))[:8] + [FOLDER_PICK]

    def export_pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "保存至哪個資料夾", self.exp.folder or self._start_dir("out_dir"))
        if d:
            self.exp.folder = d
            self.settings_changed("folder")

    def save_export_cfg(self):
        try:
            self.qs.setValue("export_cfg", json.dumps(asdict(self.exp), ensure_ascii=False))
            if self.exp.folder:
                lst = json.loads(self.qs.value("out_dirs", "[]") or "[]")
                lst = [self.exp.folder] + [d for d in lst if d != self.exp.folder]
                self.qs.setValue("out_dirs", json.dumps(lst[:8], ensure_ascii=False))
        except Exception:
            pass

    def show_right(self, mode):
        if mode == "export":                 # v4.21：匯出改成整頁
            if self.start_page_open():
                self.close_start_page()
            self.open_export_page()
            return
        self.close_start_page()
        if self.export_page_open() and self.export_page.state != "run":
            self.close_export_page()          # 按設定、屬性…：回到剪輯畫面
        if mode not in ("subs", "wizard") and getattr(self, "_vs_saved", None):
            self.vsplit.setSizes(self._vs_saved)
            self._vs_saved = None
            if getattr(self, "_hs_saved", None):
                if getattr(self, "_lib_was", True):
                    self.library.show()
                self.hsplit.setSizes(self._hs_saved)
                self._hs_saved = None
        self.right_mode = mode
        for w_ in (self.trans_info, self.trans_pic, self.trans_wrap):
            w_.hide()
        self.b_back.setVisible(mode != "props")
        self.b_view.setVisible(mode == "props")
        if mode != "props":
            self.prop_nav.hide()
            self.props_page.setCurrentWidget(self.props)
        self.b_do_export.setVisible(mode == "export")
        if mode == "props":
            self.refresh_props()
        elif mode == "export":
            self.kf_wrap.hide()
            self._update_tabs(None)
            self.right_title.setText("輸出")
            self.props.set_targets("export_audio" if self.p.mode == "audio" else "export", [self.exp])
            if not getattr(self, "_exp_touched", False):
                # 第一次打開：跟專案一樣；之後保留使用者自己選的
                self.exp.resolution = self.p.resolution
                self.exp.fps = self.p.fps
            self.props.refresh()
            W, H = self.p.size(RESOLUTIONS.get(self.exp.resolution, 1080))
            from .export import BITRATES, AUDIO_ONLY
            d = self.p.duration()
            if self.p.mode == "video" and self.exp.fmt not in AUDIO_ONLY:
                mb = BITRATES.get(self.exp.bitrate) or {"最高": 1.6, "高": 1.0, "標準": 0.6, "較小檔案": 0.35}.get(
                    self.exp.quality, 1.0) * 8 * (W * H) / (1920 * 1080) * (int(self.exp.fps) / 30) ** 0.5
                size = (mb + 0.3) * d / 8
                self.right_hint.setText(f"畫面 {W}×{H}（{self.p.ratio}），長度 {fmt_time(d)}，"
                                        f"檔案大約 {size:,.0f} MB。用電腦所有的核心一起算。")
            else:
                self.right_hint.setText(f"只輸出聲音，長度 {fmt_time(d)}。")
        elif mode == "subs":
            # 字幕表需要比較高：上方區域暫時變高
            if not getattr(self, "_vs_saved", None):
                self._vs_saved = self.vsplit.sizes()
                tot = sum(self._vs_saved)
                self.vsplit.setSizes([int(tot * 0.72), tot - int(tot * 0.72)])
                # 右邊也加寬，字幕文字才看得到
                self.right.show()
                self._hs_saved = self.hsplit.sizes()
                self._lib_was = self.library.isVisible()
                hs = self._hs_saved
                W = sum(hs)
                if W < 1700:
                    # 螢幕不夠寬：編字幕時先把左邊素材區收起來
                    self.library.hide()
                    self.hsplit.setSizes([0, int(W * 0.55), W - int(W * 0.55)])
                else:
                    want = max(hs[2], int(W * 0.38))
                    self.hsplit.setSizes([hs[0], W - hs[0] - want, want])
            self.kf_wrap.hide()
            self._update_tabs(None)
            self.prop_stack.setCurrentIndex(3)
            self.sub_panel.reload()
            self.right_hint.setText("")
        elif mode == "wizard":
            self.right.show()
            # 精靈的設定表和每段表比較高：上方區域暫時變高（跟字幕表一樣，離開就還原）
            if getattr(self, "_hs_saved", None):          # 從字幕表過來：左右寬度先還原
                if getattr(self, "_lib_was", True):
                    self.library.show()
                self.hsplit.setSizes(self._hs_saved)
                self._hs_saved = None
            if not getattr(self, "_vs_saved", None):
                self._vs_saved = self.vsplit.sizes()
                tot = sum(self._vs_saved)
                if self._vs_saved[0] < int(tot * 0.7):
                    self.vsplit.setSizes([int(tot * 0.7), tot - int(tot * 0.7)])
            self.kf_wrap.hide()
            self._update_tabs(None)
            self.right_title.setText("影片精靈")
            self.prop_stack.setCurrentIndex(5)
            self.wizard_panel.form.refresh()
            self.right_hint.setText("")
        elif mode == "mixer":
            self.right.show()
            self.kf_wrap.hide()
            self._update_tabs(None)
            self.right_title.setText("混音台")
            self.prop_stack.setCurrentIndex(6)
            self.right_hint.setText("")
            self.mixer_panel.load()
        elif mode == "assistant":
            self.right.show()
            self.kf_wrap.hide()
            self._update_tabs(None)
            self.right_title.setText("剪片助手")
            self.prop_stack.setCurrentIndex(7)
            self.right_hint.setText("")
            self.ai_panel.opened()
        elif mode == "settings":
            self.kf_wrap.hide()
            self._update_tabs(None)
            self.right_title.setText("設定")
            self.props.set_targets("settings", [self.cfg])
            self.right_hint.setText("Claude API 金鑰到 console.anthropic.com 申請（另外計費）。"
                                    "沒有金鑰也可以用「AI 交換包」配合 claude.ai 對話使用。")

    def settings_json(self) -> str:
        return json.dumps(asdict(self.cfg), ensure_ascii=False)

    def settings_changed(self, key):
        self.qs.setValue("settings", self.settings_json())
        if key == "guide":
            self.guide.set_on(self.cfg.guide)
        if key == "net":
            self.net_changed()
        if key == "theme":
            apply_theme(QApplication.instance(), self.cfg.theme == "深色", FONT_SCALE.get(self.cfg.font_size, 1.0))
            self.timeline.viewport().update()
        elif key == "font_size":
            self.set_font_size(self.cfg.font_size, save=False)
        elif key == "api_key":
            on = bool(self.cfg.api_key)
            for b in getattr(self.library, "api_buttons", []) + [self.library.song_panel.b_write]:
                b.setVisible(on)
        elif key == "ui_zoom":
            self.say(f"介面縮放改成 {self.cfg.ui_zoom}：關掉再重新開啟影音工坊後生效", "ok")
        elif key == "ui_scale":
            self.track_scale = UI_SCALE.get(self.cfg.ui_scale, 1.0)
            self.timeline.update_scroll()
        elif key == "preview_q":
            self._eng_key = None
            self.b_pq.setText(f"畫質：{self.cfg.preview_q} ▾")
            self.render_timer.start()
        if self.export_page_open():
            self.save_export_cfg()
            self.export_page.changed(key)
            self.export_page.table.refresh()
        self.props.refresh()

    # ================================================================ 預覽 / 播放
    def prev_engine(self):
        from .engine import Engine
        short = PREVIEW_Q.get(self.cfg.preview_q, 480)
        W, H = self.p.size(short)
        key = (W, H, self.p.bg_color)
        if self._eng is None or self._eng_key != key:
            if self._eng:
                self._eng.close()
            self._eng = Engine(self.p, W, H, 30, preview=True)
            self._eng_key = key
        self._eng.p = self.p
        self._eng.bg = fx.hex_rgb(self.p.bg_color)
        return self._eng

    def render_now(self, fast=None):
        """要一張預覽畫面（背景算，不會卡住視窗）。
        播放、拖曳時先給快速的低解析度畫面，停下來 0.2 秒後再補清楚的。"""
        if self.p.mode == "audio":
            self.wave.update()
            return
        if fast is None:
            fast = self.playing or bool(self.timeline.drag) or bool(getattr(self.canvas, "drag", None)) \
                or getattr(self, "_scrubbing", False)
        short = PREVIEW_Q.get(self.cfg.preview_q, 480)
        if fast:
            short = max(216, int(short * 0.6))
            if not self.playing:
                self.hq_timer.start()
        else:
            self.hq_timer.stop()
        self._req_seq += 1
        # 專案有改（或換了一個專案）才重新複製一份給背景；拖播放頭、播放時不用每次複製
        # 停下來的清晰畫面一定拿最新的（保險）
        if not fast and not self.playing:
            self.p_rev += 1
        rev = (id(self.p), self.p_rev)
        self.renderer.request(rev, self.p, self.playhead, short, self._req_seq)

    def _frame_ready(self, img, wh, t, seq):
        if seq < self._shown_seq:
            return
        self._shown_seq = seq
        self.canvas.set_frame(img, wh)

    def render_sync(self):
        """馬上算好（自動測試截圖用）。"""
        if self.p.mode == "audio":
            self.wave.update()
            return
        try:
            eng = self.prev_engine()
            arr = eng.frame(self.playhead)
            self._req_seq += 1
            self._shown_seq = self._req_seq
            self.canvas.set_frame(np_qimage(arr), (eng.W, eng.H))
        except Exception:
            traceback.print_exc()

    def set_playhead(self, t):
        self.playhead = max(0.0, min(float(t), max(0.0, self.p.duration())))
        if getattr(self, "prop_tab", 0) == 3 and hasattr(self, "kf_panel"):
            self.kf_panel.refresh_playhead()
        if self.playing and self.player:
            self.player.setPosition(int(self.playhead * 1000))
        self.timeline.viewport().update()
        self.wave.update()
        self.update_time_label()
        if not self.playing:
            self.render_timer.start()

    def step(self, n):
        self.set_playhead(round(self.playhead * self.p.fps + n) / self.p.fps)

    def toggle_play(self):
        if self.playing or self.want_play:
            self.pause()
        else:
            self.play()

    def play(self):
        self.close_demo()
        if self.p.duration() <= 0:
            self.say("時間軸上還沒有東西，先從左邊加入素材", "warn")
            return
        if not self.player:
            self.say("這台電腦無法播放聲音", "error")
            return
        if self.playhead >= self.p.duration() - 0.05:
            self.playhead = 0.0
        sig = audio_signature(self.p)
        if sig != self.audio_sig or not self.audio_file or not os.path.exists(self.audio_file):
            self.want_play = True
            self.say("正在準備聲音…")
            self._prep_audio(sig)
            return
        self._start_playback()

    def _prep_audio(self, sig):
        if self.audio_prep and self.audio_prep.isRunning():
            self.audio_prep.ready.disconnect()
            self.audio_prep.ready.connect(lambda *_: QTimer.singleShot(0, lambda: self._prep_audio(audio_signature(self.p))))
            return
        path = os.path.join(proxy.cache_dir(), f"preview_{int(time.time() * 1000) % 100000}.wav")
        self.audio_prep = AudioPrep(self.p.to_json(), sig, path)
        self.audio_prep.ready.connect(self._audio_ready)
        self.audio_prep.start()

    def _audio_ready(self, sig, path):
        old = self.audio_file
        if not path:
            self.want_play = False
            self.say("準備聲音失敗", "error")
            return
        self.audio_sig, self.audio_file = sig, path
        self.master_env = getattr(self.audio_prep, "env", None)
        if self.right_mode == "mixer":
            self.mixer_panel.sync()
        if old and old != path:
            import glob
            for f in glob.glob(os.path.join(proxy.cache_dir(), "preview_*.wav")):
                if os.path.normpath(f) != os.path.normpath(path):       # 播放器還開著的刪不掉，下一次再刪（不會越積越多）
                    try:
                        os.remove(f)
                    except OSError:
                        pass
        if self.want_play:
            self.want_play = False
            self.say("")
            self._start_playback()

    def remix_soon(self):
        """混音台改了：正在播就在背後重新混音，混好從現在的位置接著播（這段時間先聽舊的）。"""
        if self.playing or self.want_play:
            self.want_play = True
            self._prep_audio(audio_signature(self.p))

    def toggle_meter(self):
        on = self.meter.isHidden()
        self.meter.setVisible(on)
        self.qs.setValue("show_meter", "1" if on else "0")

    def _meter_tick(self):
        """每 1/20 秒：音量表和混音台跟著播放跳；沒在播就慢慢掉到底。"""
        mix = self.right_mode == "mixer" and self.mixer_panel.isVisible()
        if not mix and (not self.meter.isVisible() or (not self.playing and self.meter.lv.idle())):
            return
        from .mixer import at
        t = self.player.position() / 1000 if (self.playing and self.player) else 0.0
        l, r = at(self.master_env, t) if self.playing else (0.0, 0.0)
        self.meter.lv.feed(l, r)
        self.meter.update()
        if mix:
            self.mixer_panel.feed(t, self.playing, l, r)

    def _start_playback(self):
        if getattr(self, "_player_src", "") != self.audio_file:
            self.player.setSource(self.audio_file)
            self._player_src = self.audio_file
        self.player.setPosition(int(self.playhead * 1000))
        self.player.play()
        self.playing = True
        self.play_timer.start()
        self.b_play.setText("❚❚")
        self.b_play2.setText("❚❚")
        self.canvas.update()

    def pause(self):
        self.want_play = False
        if self.player:
            self.player.pause()
        self.playing = False
        self.play_timer.stop()
        self.b_play.setText("▶")
        self.b_play2.setText("▶")
        self.render_timer.start()
        self.canvas.update()
        self.timeline.viewport().update()             # 停下來：時間軸上還沒算好的圖繼續補

    def _player_state(self, on):
        if not on and self.playing:
            # 播放器自己停了（播完）
            self.pause()

    def _tick(self):
        if not self.player:
            return
        t = self.player.position() / 1000
        end = self.in_out[1] if (self.in_out and self.playhead < self.in_out[1]) else self.p.duration()
        if t >= end - 0.01:
            self.pause()
            self.set_playhead(end)
            return
        self.playhead = t
        if not self.renderer.busy:
            self.render_now(fast=True)
        if self.prop_tab == 3:
            self.kf_panel.refresh_playhead()      # 關鍵影格小時間軸的紅線跟著跑
        self.timeline.ensure_visible(t)
        self.timeline.viewport().update()
        self.wave.update()
        self.update_time_label()

    def sample_frame(self):
        c = self.primary_clip()
        if not c or c.kind not in ("video", "photo"):
            return None
        from .engine import load_picture
        from mvmaker.media import video_frame
        if c.kind == "photo":
            return load_picture(c.path, 600)[:, :, :3]
        return video_frame(c.path, c.src_in + 0.5, 480)


# ================================================================ 啟動
def apply_theme(app, dark: bool, scale: float = 1.0):
    theme.set_mode(dark)
    app.setPalette(theme.palette())
    f = app.font()
    f.setPointSize(max(9, round(13 * scale)))
    app.setFont(f)
    app.setStyleSheet(theme.stylesheet(data_dir(), dark, scale))


def main():
    import multiprocessing
    multiprocessing.freeze_support()
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ArchieKUO.AVStudio")
        except Exception:
            pass
    try:
        _qs0 = QSettings("ArchieKUO", APP_NAME)
        _cfg0 = json.loads(_qs0.value("settings", "{}") or "{}")
        if _cfg0 and not _qs0.value("ui_v415"):
            # v4.15：以前預設太小（字「小」、不放大）→ 改成「標準」＋「自動（依螢幕）」；自己改過的不動
            if _cfg0.get("font_size", "小") == "小":
                _cfg0["font_size"] = "標準"
            if _cfg0.get("ui_zoom", "跟 Windows 一樣") == "跟 Windows 一樣":
                _cfg0["ui_zoom"] = "自動（依螢幕）"
            _qs0.setValue("settings", json.dumps(_cfg0, ensure_ascii=False))
        _qs0.setValue("ui_v415", "1")
        z = UI_ZOOM.get(_cfg0.get("ui_zoom", "自動（依螢幕）"), "auto")
        if z == "auto":
            z = auto_zoom(*_screen_logical_size())
        if z and not os.environ.get("QT_SCALE_FACTOR"):
            os.environ["QT_SCALE_FACTOR"] = z
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("ArchieKUO")
    app.setStyle("Fusion")
    f = QFont("Microsoft JhengHei UI" if os.name == "nt" else "Noto Sans CJK TC")
    f.setPointSize(13)
    app.setFont(f)
    from mvmaker.media import _app_dir
    ic = os.path.join(_app_dir(), "icon.ico")
    if os.path.exists(ic):
        app.setWindowIcon(QIcon(ic))
    qs = QSettings("ArchieKUO", APP_NAME)
    try:
        cfg = json.loads(qs.value("settings", "{}") or "{}")
    except Exception:
        cfg = {}
    dark = os.environ.get("AV_THEME", "dark" if cfg.get("theme", "深色") == "深色" else "light") == "dark"
    apply_theme(app, dark, FONT_SCALE.get(cfg.get("font_size", "標準"), 1.0))
    w = MainWindow()
    try:
        from .accel import start_background
        start_background()          # 量這台電腦的 CPU / 顯示卡，決定分工（第一次約幾秒，背景進行）
    except Exception:
        pass
    if os.environ.get("AV_SMOKE"):
        try:                         # 測試時程式整個當掉（顯示卡驅動、Qt）也印出卡在哪一行
            import faulthandler
            faulthandler.enable(all_threads=True)
        except Exception:
            pass
        from .smoke import run_smoke
        run_smoke(app, w)
    else:
        QTimer.singleShot(8000, w.auto_check_update)
        w.show_start_page()
        w.showMaximized()
    sys.exit(app.exec())
