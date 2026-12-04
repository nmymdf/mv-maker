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
from .model import (Project, Clip, Track, Marker, History, VERSION, APP_NAME, RATIOS, RESOLUTIONS, split_clip,
                    ripple_delete, interp_keyframes, new_id)
from .preview import Canvas, AudioPrep, audio_signature
from .props import PropTable
from .timeline import Timeline, kind_track

PREVIEW_Q = {"流暢": 360, "標準": 480, "清晰": 720}
UI_SCALE = {"小": 0.8, "標準": 1.0, "大": 1.25, "特大": 1.5}


@dataclass
class Settings:
    theme: str = "深色"
    ui_scale: str = "標準"
    preview_q: str = "標準"
    whisper: str = "標準（small）"
    api_key: str = ""
    model: str = "claude-sonnet-5-5"
    autosave: bool = True


@dataclass
class ExportSettings:
    fmt: str = "MP4（H.264，最通用）"
    resolution: str = "1080p"
    fps: int = 30
    quality: str = "高"
    hw: str = "自動（有顯示卡就用）"
    range: str = "全部"
    afmt: str = "MP3"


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


class CurrentStack(QStackedWidget):
    """大小只看目前顯示的那一頁（隱藏的頁不會撐大視窗）。"""

    def sizeHint(self):
        w = self.currentWidget()
        return w.sizeHint() if w else super().sizeHint()

    def minimumSizeHint(self):
        w = self.currentWidget()
        return w.minimumSizeHint() if w else super().minimumSizeHint()


class MainWindow(MoreActions, AIActions, Actions, QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{VERSION}")
        self.qs = QSettings("ArchieKUO", APP_NAME)
        self.cfg = Settings(**{k: v for k, v in json.loads(self.qs.value("settings", "{}") or "{}").items()
                               if k in Settings.__dataclass_fields__})
        self.exp = ExportSettings()
        self.p = Project.new()
        self.hist = History()
        self.sel: list[str] = []
        self.sel_track = ""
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
        self._build()
        self._shortcuts()
        self._init_player()
        self.render_timer = QTimer(self, singleShot=True, interval=0, timeout=self.render_now)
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
        self.b_file = tbtn("檔案 ▾", self._file_menu, obj="")
        th.addWidget(self.b_file)
        th.addSpacing(10)
        self.mode_group = QButtonGroup(self)
        for i, name in enumerate(["影片剪輯", "只剪音樂"]):
            b = tbtn(name, obj="seg", checkable=True)
            self.mode_group.addButton(b, i)
            th.addWidget(b)
        self.mode_group.idClicked.connect(lambda i: self.set_mode("video" if i == 0 else "audio"))
        th.addSpacing(10)
        th.addWidget(tbtn("↶", self.undo, "復原（Ctrl+Z）", obj="big"))
        th.addWidget(tbtn("↷", self.redo, "重做（Ctrl+Y）", obj="big"))
        th.addStretch(1)
        self.ratio_group = QButtonGroup(self)
        self.ratio_btns = {}
        for r in ["16:9", "9:16", "1:1"]:
            b = tbtn(r, obj="seg", checkable=True, tip="畫面比例")
            self.ratio_group.addButton(b)
            self.ratio_btns[r] = b
            b.clicked.connect(lambda _=False, r=r: self.set_ratio(r))
            th.addWidget(b)
        self.b_more_ratio = tbtn("▾", self._ratio_menu, "更多比例：4:3、3:4、21:9", obj="seg")
        th.addWidget(self.b_more_ratio)
        th.addSpacing(10)
        th.addWidget(tbtn("設定", lambda: self.show_right("settings"), obj=""))
        self.b_export = tbtn("輸出影片", lambda: self.show_right("export"), "輸出成 MP4 等影片檔（只剪音樂模式是音樂檔）", obj="gold")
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
        self.hsplit = QSplitter(Qt.Horizontal)
        self.hsplit.setChildrenCollapsible(False)
        self.hsplit.setHandleWidth(10)

        self.library = Library(self)
        self.library.setMinimumWidth(320)
        self.hsplit.addWidget(self.library)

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
        self.hsplit.addWidget(self.center_stack)

        # 右邊
        self.right = QFrame()
        self.right.setObjectName("panel")
        self.right.setMinimumWidth(320)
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
        for i, name in enumerate(["屬性", "調色", "速度曲線"]):
            b = tbtn(name, obj="seg", checkable=True)
            self.tab_group.addButton(b, i)
            self.tab_btns.append(b)
            tl.addWidget(b, 1)
        self.tab_btns[0].setChecked(True)
        self.tab_group.idClicked.connect(self.set_prop_tab)
        rl.addWidget(self.tab_wrap)
        from .colorpanel import ColorPanel, SpeedPanel
        self.prop_stack = CurrentStack()
        self.props = PropTable(self)
        self.props.setMinimumHeight(120)
        self.prop_stack.addWidget(self.props)
        self.color_panel = ColorPanel(self)
        self.prop_stack.addWidget(self.color_panel)
        self.speed_panel = SpeedPanel(self)
        self.prop_stack.addWidget(self.speed_panel)
        from .subpanel import SubPanel
        self.sub_panel = SubPanel(self)
        self.prop_stack.addWidget(self.sub_panel)
        self.prop_tab = 0
        rl.addWidget(self.prop_stack, 1)
        self.right_hint = QLabel("")
        self.right_hint.setObjectName("muted")
        self.right_hint.setWordWrap(True)
        rl.addWidget(self.right_hint)
        self.b_do_export = tbtn("開始輸出…", self.do_export, obj="gold")
        self.b_do_export.setMinimumHeight(48)
        rl.addWidget(self.b_do_export)
        self.right_mode = "props"
        self.hsplit.addWidget(self.right)
        self.hsplit.setStretchFactor(0, 3)
        self.hsplit.setStretchFactor(1, 6)
        self.hsplit.setStretchFactor(2, 3)
        self.vsplit.addWidget(self.hsplit)

        # 時間軸
        tlw = QFrame()
        tlw.setObjectName("tlbar")
        tv = QVBoxLayout(tlw)
        tv.setContentsMargins(6, 6, 6, 6)
        tv.setSpacing(4)
        tb = QHBoxLayout()
        tb.setSpacing(4)
        for text, fn, tip in [("✂ 剪開", self.split_at_playhead, "S"), ("刪除", lambda: self.delete_selected(), "Delete"),
                              ("漣漪刪除", lambda: self.delete_selected(True), "刪除並把後面往前補（Shift+Delete）"),
                              ("複製", self.copy, "Ctrl+C"), ("貼上", self.paste, "Ctrl+V"),
                              ("分離音訊", self.detach_audio, ""), ("定格", self.freeze_frame, "在播放位置定格 2 秒"),
                              ("變速 ▾", self._speed_menu, ""), ("標記", self.add_marker, "M"),
                              ("入點", lambda: self.set_in_out(0), "I"), ("出點", lambda: self.set_in_out(1), "O")]:
            tb.addWidget(tbtn(text, fn, tip))
        tb.addStretch(1)
        self.b_snap = tbtn("吸附", lambda: self._toggle("snapping"), "拖曳時自動貼齊", checkable=True)
        self.b_snap.setChecked(True)
        tb.addWidget(self.b_snap)
        self.b_vol = tbtn("音量線", self.toggle_vol_mode, "在聲音片段上點一下加點、拖曳調整音量、右鍵刪點",
                          checkable=True)
        tb.addWidget(self.b_vol)
        self.b_magnet = tbtn("磁吸主軌", self.toggle_magnetic, "最下面的影片軌自動接在一起，拖曳變成插入", checkable=True)
        tb.addWidget(self.b_magnet)
        tb.addWidget(tbtn("＋ 軌道 ▾", self._track_menu))
        tb.addSpacing(10)
        tb.addWidget(tbtn("－ 縮小", lambda: self.timeline.set_zoom(self.timeline.pps / 1.5), "縮小時間軸（Ctrl+滾輪）"))
        tb.addWidget(tbtn("＋ 放大", lambda: self.timeline.set_zoom(self.timeline.pps * 1.5), "放大時間軸（Ctrl+滾輪）"))
        tb.addWidget(tbtn("全部", lambda: self.timeline.zoom_fit(), "整個時間軸放進畫面"))
        tv.addLayout(tb)
        self.timeline = Timeline(self)
        self.timeline.seek.connect(self.set_playhead)
        self.timeline.context.connect(self._clip_menu)
        self.timeline.files_dropped.connect(self.add_media_at)
        tv.addWidget(self.timeline, 1)
        self.vsplit.addWidget(tlw)
        self.vsplit.setStretchFactor(0, 5)
        self.vsplit.setStretchFactor(1, 4)
        bv.addWidget(self.vsplit, 1)
        v.addWidget(body, 1)

        # ---- 下方工作列
        jb = QFrame()
        jb.setObjectName("jobbar")
        jh = QHBoxLayout(jb)
        jh.setContentsMargins(14, 6, 14, 6)
        jh.setSpacing(10)
        self.status = QLabel("")
        self.status.setObjectName("status")
        jh.addWidget(self.status, 1)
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
        v.addWidget(jb)
        self.setAcceptDrops(True)

    def _transport(self, mini=False):
        h = QHBoxLayout()
        h.setSpacing(10)
        if not mini:
            self.time_label = QLabel("00:00.0 / 00:00.0")
            self.time_label.setObjectName("time")
            h.addWidget(self.time_label)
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
            h.addWidget(self.b_grid)
            h.addWidget(tbtn("截圖", self.snapshot, "把目前畫面存成圖片"))
            h.addWidget(tbtn("全螢幕", self.fullscreen_preview, "全螢幕播放（F11，Esc 離開）"))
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
        w = self.hsplit.width()
        side = max(330, min(420, int(w * 0.24)))
        self.hsplit.setSizes([side + 20, max(400, w - side * 2 - 20), side])
        h = self.vsplit.height()
        self.vsplit.setSizes([int(h * 0.56), int(h * 0.44)])
        self.timeline.zoom_fit()

    def _grid(self):
        self.canvas.show_grid = self.b_grid.isChecked()
        self.canvas.update()

    def _toggle(self, attr):
        setattr(self, attr, not getattr(self, attr))
        self.say(("開啟" if getattr(self, attr) else "關閉") + {"snapping": "吸附"}.get(attr, attr))

    def _shortcuts(self):
        def sc(key, fn):
            s = QShortcut(QKeySequence(key), self)
            s.setContext(Qt.WindowShortcut)
            s.activated.connect(fn)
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
        sc("Ctrl+A", self.select_all)
        sc("Ctrl+S", self.save)
        sc("Ctrl+Shift+S", self.save_as)
        sc("Ctrl+O", self.open_project)
        sc("Ctrl+N", self.new_project)
        sc("Ctrl+E", lambda: self.show_right("export"))
        sc("Ctrl+I", self.import_media)
        sc("Left", lambda: self.step(-1))
        sc("Right", lambda: self.step(1))
        sc("Shift+Left", lambda: self.set_playhead(self.playhead - 1))
        sc("Shift+Right", lambda: self.set_playhead(self.playhead + 1))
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
        sc("Ctrl+Shift+G", self.ungroup_selected)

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

    def checkpoint(self):
        self.hist.push(self.p)

    def cancel_checkpoint(self):
        if self.hist.undo_stack:
            self.hist.undo_stack.pop()

    def after_edit(self, audio=True, refresh_props=True):
        """每次修改完：重畫、存檔、（需要時）重新準備聲音。"""
        self.sel = [cid for cid in self.sel if self.p.clip(cid)]
        if self.magnetic and self.p.mode == "video":
            self.p.pack_track(self.p.main_track().id)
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
        self.save_timer.start()
        self.update_time_label()

    def live_update(self, props=False):
        self.render_timer.start()
        self.timeline.viewport().update()
        if props and self.right_mode == "props":
            self.props.refresh()

    def refresh_all(self):
        self.mode_group.button(0 if self.p.mode == "video" else 1).setChecked(True)
        for r, b in self.ratio_btns.items():
            b.setChecked(self.p.ratio == r)
        self.b_more_ratio.setChecked(self.p.ratio not in self.ratio_btns)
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
        self.timeline.viewport().update()
        if self.right_mode != "props":
            self.show_right("props")
        else:
            self.refresh_props()
        self.canvas.update()

    def select_track(self, tid):
        self.sel = []
        self.sel_track = tid
        self.show_right("props")
        self.timeline.viewport().update()

    def select_all(self):
        self.select([c.id for c in self.p.clips])

    def primary_clip(self) -> Clip | None:
        return self.p.clip(self.sel[0]) if self.sel else None

    def focus_props(self):
        self.show_right("props")
        self.props.setFocus()

    def set_prop_tab(self, i):
        self.prop_tab = i
        for k, b in enumerate(self.tab_btns):
            b.setChecked(k == i)
        self.prop_stack.setCurrentIndex(i)
        c = self.primary_clip()
        if i == 1:
            self.color_panel.load(c)
        elif i == 2:
            self.speed_panel.load(c)

    def _update_tabs(self, c):
        can_color = bool(c and c.kind in ("video", "photo", "adjust")) and self.right_mode == "props"
        can_speed = bool(c and c.kind in ("video", "audio")) and self.right_mode == "props"
        self.tab_btns[1].setVisible(can_color)
        self.tab_btns[2].setVisible(can_speed)
        self.tab_wrap.setVisible(can_color or can_speed)
        tab = self.prop_tab
        if (tab == 1 and not can_color) or (tab == 2 and not can_speed):
            tab = 0
        self.set_prop_tab(tab)

    def refresh_props(self):
        c = self.primary_clip()
        self.kf_wrap.setVisible(bool(c and c.is_visual()))
        self._update_tabs(c)
        if c:
            same = [x for cid in self.sel if (x := self.p.clip(cid)) and x.kind == c.kind]
            self.props.set_targets(c.kind, same)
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

    def show_right(self, mode):
        if mode != "subs" and getattr(self, "_vs_saved", None):
            self.vsplit.setSizes(self._vs_saved)
            self._vs_saved = None
        self.right_mode = mode
        self.b_back.setVisible(mode != "props")
        self.b_do_export.setVisible(mode == "export")
        if mode == "props":
            self.refresh_props()
        elif mode == "export":
            self.kf_wrap.hide()
            self._update_tabs(None)
            self.right_title.setText("輸出")
            self.props.set_targets("export_audio" if self.p.mode == "audio" else "export", [self.exp])
            self.exp.resolution = self.p.resolution
            self.exp.fps = self.p.fps
            self.props.refresh()
            W, H = self.p.size(RESOLUTIONS.get(self.exp.resolution, 1080))
            self.right_hint.setText(f"畫面比例 {self.p.ratio}（{W}×{H}），長度 {fmt_time(self.p.duration())}。"
                                    "會用電腦所有的核心一起算，比較快。" if self.p.mode == "video" else
                                    f"長度 {fmt_time(self.p.duration())}。")
        elif mode == "subs":
            # 字幕表需要比較高：上方區域暫時變高
            if not getattr(self, "_vs_saved", None):
                self._vs_saved = self.vsplit.sizes()
                tot = sum(self._vs_saved)
                self.vsplit.setSizes([int(tot * 0.72), tot - int(tot * 0.72)])
            self.kf_wrap.hide()
            self._update_tabs(None)
            self.prop_stack.setCurrentIndex(3)
            self.sub_panel.reload()
            self.right_hint.setText("")
        elif mode == "settings":
            self.kf_wrap.hide()
            self._update_tabs(None)
            self.right_title.setText("設定")
            self.props.set_targets("settings", [self.cfg])
            self.right_hint.setText("Claude API 金鑰到 console.anthropic.com 申請（另外計費）。"
                                    "沒有金鑰也可以用「AI 交換包」配合 claude.ai 對話使用。")

    def settings_changed(self, key):
        self.qs.setValue("settings", json.dumps(asdict(self.cfg), ensure_ascii=False))
        if key == "theme":
            apply_theme(QApplication.instance(), self.cfg.theme == "深色")
            self.timeline.viewport().update()
        elif key == "ui_scale":
            self.track_scale = UI_SCALE.get(self.cfg.ui_scale, 1.0)
            self.timeline.update_scroll()
        elif key == "preview_q":
            self._eng_key = None
            self.render_timer.start()
        elif key in ("resolution", "fps") and self.right_mode == "export":
            self.show_right("export")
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

    def render_now(self):
        if self.p.mode == "audio":
            self.wave.update()
            return
        try:
            eng = self.prev_engine()
            arr = eng.frame(self.playhead)
            self.canvas.set_frame(np_qimage(arr), (eng.W, eng.H))
        except Exception:
            traceback.print_exc()

    def set_playhead(self, t):
        self.playhead = max(0.0, min(float(t), max(0.0, self.p.duration())))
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
        if old and old != path:
            try:
                os.remove(old)
            except OSError:
                pass
        if self.want_play:
            self.want_play = False
            self.say("")
            self._start_playback()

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
        self.render_now()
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
def apply_theme(app, dark: bool):
    theme.set_mode(dark)
    app.setPalette(theme.palette())
    app.setStyleSheet(theme.stylesheet(data_dir(), dark))


def main():
    import multiprocessing
    multiprocessing.freeze_support()
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ArchieKUO.AVStudio")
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
    apply_theme(app, dark)
    w = MainWindow()
    if os.environ.get("AV_SMOKE"):
        from .smoke import run_smoke
        run_smoke(app, w)
    else:
        w.showMaximized()
    sys.exit(app.exec())
