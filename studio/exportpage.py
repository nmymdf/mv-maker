"""v4.21（F148-4）匯出照 Filmora：按右上角「匯出」，整個主畫面換成匯出頁（不跳小視窗）。

左邊「要放到哪裡」（點一下就把設定帶好）、中間設定（跟屬性表同一種 Excel 式輸入）、右邊封面和摘要、
輸出前檢查；最下面時長、預估大小、匯出。輸出中這一頁顯示進度、已花時間、還要多久，可以停止；
完成後可以打開資料夾。YouTube、抖音…只是照它們的規格存檔，不會自己上傳。
"""
from __future__ import annotations

import os
import re
import threading
import time

from PySide6.QtCore import Qt, QTimer, Signal, QObject
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QProgressBar,
                               QScrollArea, QSizePolicy, QButtonGroup, QGridLayout, QStackedWidget)

from .model import RESOLUTIONS
from .jobs import np_qimage

# (名稱, 小字, 一鍵預設, 另外要改的設定, 圖示字)
DESTS = [
    ("存到電腦", "自己選格式", "自訂", {}, "💻"),
    ("YouTube", "1080p 橫式", "YouTube 1080p", {}, "▶"),
    ("抖音 / Shorts", "直式 9:16，IG 也能用", "抖音 / Shorts / Reels（直式）", {}, "♪"),
    ("Facebook / IG", "1080p", "Facebook / IG", {}, "f"),
    ("LINE / 手機分享", "720p 小檔案", "手機 / LINE 分享（小檔案）", {}, "✉"),
    ("電視播放", "60 格", "電視播放（60 格）", {}, "▣"),
    ("高畫質保存", "H.265", "高畫質保存", {}, "◆"),
    ("只要聲音", "MP3 / WAV", None, {"fmt": "MP3（只要聲音）"}, "♫"),
    ("GIF 動圖", "小短片", None, {"fmt": "GIF 動圖", "resolution": "480p", "fps": 24, "bitrate": "自動（依畫質）"}, "✦"),
]
FOLDER_PICK = "📁 選資料夾…"
BAD_CHARS = re.compile(r'[\\/:*?"<>|]')


def fmt_hms(sec: float) -> str:
    sec = max(0, int(round(sec)))
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def fmt_dur_words(sec: float) -> str:
    sec = max(0, int(round(sec)))
    if sec < 60:
        return f"{sec} 秒"
    m, s = divmod(sec, 60)
    if m < 60:
        return f"{m} 分 {s} 秒" if s else f"{m} 分鐘"
    h, m = divmod(m, 60)
    return f"{h} 小時 {m} 分"


def apply_dest(exp, name):
    """「要放到哪裡」→ 把格式、解析度、位元率…帶好（單支和匯出清單共用）。"""
    from .export import PRESETS, AUDIO_ONLY
    d = next((x for x in DESTS if x[0] == name), DESTS[0])
    exp.dest = d[0]
    if d[2] and d[2] in PRESETS:
        exp.preset = d[2]
        for k, v in PRESETS[d[2]].items():
            if not k.startswith("_"):
                setattr(exp, k, int(v) if k == "fps" else v)
    else:
        exp.preset = "自訂"
    for k, v in d[3].items():
        setattr(exp, k, v)
    if d[0] == "存到電腦" and (exp.fmt == "GIF 動圖" or exp.fmt in AUDIO_ONLY):
        exp.fmt = "MP4（H.264，最通用）"


class _Bridge(QObject):
    ready = Signal(object)


class ExportPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.state = "edit"          # edit / run / done
        self._t0 = 0.0
        self._frac = 0.0
        self._outs = []
        self._bridge = _Bridge()
        self._bridge.ready.connect(self._got_info)
        self._info_key = None
        self._info: dict = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)

        # ---- 上面：回到剪輯＋標題
        hd = QHBoxLayout()
        self.b_back = QPushButton("←  回到剪輯")
        self.b_back.setCursor(Qt.PointingHandCursor)
        self.b_back.clicked.connect(self.app.close_export_page)
        hd.addWidget(self.b_back)
        hd.addSpacing(16)
        t = QLabel("匯出")
        t.setObjectName("h1")
        hd.addWidget(t)
        hd.addSpacing(16)
        self.tabs = QButtonGroup(self)
        for i, (tx, tip) in enumerate((("這一支", "把現在開著的專案匯出成一支影片"),
                                       ("匯出清單", "一次匯出好幾支：不同尺寸、不同專案，一支接一支做"))):
            b = QPushButton(tx)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setMinimumWidth(130)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(tip)
            self.tabs.addButton(b, i)
            hd.addWidget(b)
        self.tabs.button(0).setChecked(True)
        self.tabs.idClicked.connect(self.show_tab)
        hd.addStretch(1)
        v.addLayout(hd)

        # ---- 兩頁：這一支 / 匯出清單（v5.5）
        self.body = QStackedWidget()
        v.addWidget(self.body, 1)
        single = QWidget()
        v1 = QVBoxLayout(single)
        v1.setContentsMargins(0, 0, 0, 0)
        v1.setSpacing(10)
        self.body.addWidget(single)

        # ---- 三欄
        cols = QHBoxLayout()
        cols.setSpacing(10)
        v1.addLayout(cols, 1)

        left = QFrame()
        left.setObjectName("panel")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 10, 10, 10)
        ll.setSpacing(6)
        lab = QLabel("要放到哪裡")
        lab.setObjectName("muted")
        ll.addWidget(lab)
        self.dest_group = QButtonGroup(self)
        self.dest_btns = []
        for i, (name, sub, _pre, _ex, icon) in enumerate(DESTS):
            b = QPushButton()
            b.setObjectName("dest")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            hl = QHBoxLayout(b)
            hl.setContentsMargins(12, 6, 10, 6)
            hl.setSpacing(12)
            ic = QLabel(icon)
            ic.setObjectName("desticon")
            ic.setFixedWidth(28)
            ic.setAlignment(Qt.AlignCenter)
            tv = QVBoxLayout()
            tv.setSpacing(0)
            n1 = QLabel(name)
            n1.setObjectName("destname")
            n2 = QLabel(sub)
            n2.setObjectName("destsub")
            tv.addWidget(n1)
            tv.addWidget(n2)
            for w in (ic, n1, n2):
                w.setAttribute(Qt.WA_TransparentForMouseEvents)
            hl.addWidget(ic)
            hl.addLayout(tv, 1)
            for w in (n1, n2):
                w.ensurePolished()
            b.setMinimumHeight(n1.fontMetrics().height() + n2.fontMetrics().height() + 22)
            b.clicked.connect(lambda _=False, i=i: self.pick_dest(i))
            self.dest_group.addButton(b, i)
            self.dest_btns.append(b)
            ll.addWidget(b)
        ll.addStretch(1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setWidget(left)
        sc.setMinimumWidth(260)
        sc.setMaximumWidth(360)
        cols.addWidget(sc, 0)

        mid = QFrame()
        mid.setObjectName("panel")
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(10, 10, 10, 10)
        ml.setSpacing(6)
        lab = QLabel("設定（跟屬性表一樣：點一下改，Enter 跳下一格）")
        lab.setObjectName("muted")
        ml.addWidget(lab)
        from .props import PropTable
        self.table = PropTable(app)
        self.table.setColumnWidth(0, 200)
        ml.addWidget(self.table, 1)
        cols.addWidget(mid, 3)

        right = QFrame()
        right.setObjectName("panel")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(10, 10, 10, 10)
        rl.setSpacing(6)
        self.cover = QLabel("準備封面…")
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setMinimumHeight(160)
        self.cover.setObjectName("cover")
        rl.addWidget(self.cover)
        self.cover_note = QLabel("封面（自動挑最清楚、有人臉的一格）")
        self.cover_note.setObjectName("muted")
        self.cover_note.setWordWrap(True)
        rl.addWidget(self.cover_note)
        self.sum_grid = QGridLayout()
        self.sum_grid.setHorizontalSpacing(14)
        self.sum_grid.setVerticalSpacing(4)
        self.sum_labels = {}
        for r, k in enumerate(("比例", "尺寸", "時長", "預估大小", "預估時間", "顯示卡")):
            a = QLabel(k)
            a.setObjectName("muted")
            b = QLabel("")
            b.setWordWrap(True)
            self.sum_grid.addWidget(a, r, 0, Qt.AlignTop)
            self.sum_grid.addWidget(b, r, 1)
            self.sum_labels[k] = b
        self.sum_grid.setColumnStretch(1, 1)
        rl.addLayout(self.sum_grid)
        rl.addSpacing(6)
        ct = QLabel("輸出前檢查")
        ct.setObjectName("muted")
        rl.addWidget(ct)
        self.check = QLabel("")
        self.check.setWordWrap(True)
        self.check.setTextFormat(Qt.RichText)
        rl.addWidget(self.check)
        self.b_ratio = QPushButton("")
        self.b_ratio.clicked.connect(self._fix_ratio)
        self.b_ratio.hide()
        rl.addWidget(self.b_ratio)
        rl.addStretch(1)
        cols.addWidget(right, 2)

        # ---- 下面
        bar = QFrame()
        bar.setObjectName("panel")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 8, 16, 8)
        bl.setSpacing(18)
        self.foot = QLabel("")
        bl.addWidget(self.foot)
        self.prog = QProgressBar()
        self.prog.setRange(0, 1000)
        self.prog.setMinimumWidth(320)
        self.prog.hide()
        bl.addWidget(self.prog, 1)
        self.run_lab = QLabel("")
        self.run_lab.hide()
        bl.addWidget(self.run_lab)
        bl.addStretch(1)
        self.b_open = QPushButton("打開資料夾")
        self.b_open.clicked.connect(lambda: self.app.open_location(self._outs[-1] if self._outs else ""))
        self.b_open.hide()
        bl.addWidget(self.b_open)
        self.b_cancel = QPushButton("取消")
        self.b_cancel.setMinimumWidth(130)
        self.b_cancel.clicked.connect(self._cancel)
        bl.addWidget(self.b_cancel)
        self.b_go = QPushButton("匯出")
        self.b_go.setObjectName("gold")
        self.b_go.setMinimumWidth(200)
        self.b_go.setMinimumHeight(52)
        self.b_go.clicked.connect(self.start)
        bl.addWidget(self.b_go)
        v1.addWidget(bar)

        from .exportqueue import QueuePage
        self.queue = QueuePage(self)
        self.queue.count_changed.connect(self._tab_text)
        self.body.addWidget(self.queue)
        self._tab_text()

        self._tick = QTimer(self, interval=1000, timeout=self._update_run)
        app.jobs.progress.connect(self._on_progress)

    # ------------------------------------------------------------ 這一支 / 匯出清單
    def show_tab(self, i):
        if self.state == "run":                     # 匯出中不換頁
            self.tabs.button(self.body.currentIndex()).setChecked(True)
            return
        self.tabs.button(i).setChecked(True)
        self.body.setCurrentIndex(i)
        if i == 1:
            self.queue.load()
        else:
            self.refresh()

    def _tab_text(self):
        n = len(self.queue.items)
        self.tabs.button(1).setText("匯出清單" + (f"　{n}" if n else ""))

    def queue_running(self, on):
        """匯出清單正在做：不能回到剪輯、不能換頁（跟單支匯出一樣）。"""
        self.state = "run" if on else "edit"
        self.b_back.setEnabled(not on)
        self.tabs.button(0).setEnabled(not on)
        if not on:
            self.refresh()

    # ------------------------------------------------------------ 打開 / 設定
    def load(self):
        app = self.app
        exp = app.exp
        if exp.dest == "抖音 / Shorts / Reels":       # v5.5 改短名字
            exp.dest = "抖音 / Shorts"
        if not getattr(exp, "folder", ""):
            exp.folder = app._start_dir("out_dir") if app.qs.value("out_dir", "") else _videos_dir()
        self.auto_name(force=not exp.filename)
        audio = app.p.mode == "audio"
        self.table.set_targets("export_audio" if audio else "export", [exp])
        for i, b in enumerate(self.dest_btns):
            b.setVisible(not audio or DESTS[i][0] in ("存到電腦", "只要聲音"))
            b.setChecked(DESTS[i][0] == getattr(exp, "dest", "存到電腦"))
        if self.state != "run":
            self._set_state("edit")
        self.refresh()
        if self.body.currentIndex() == 1:
            self.queue.load()

    def auto_name(self, force=False):
        """檔名：專案名_比例_解析度_v1（已經有就 v2、v3…）。自己改過檔名就不動。"""
        exp, app = self.app.exp, self.app
        audio, _af, ext = app.export_plan()
        base = app.p.name if app.p.name != "未命名專案" else "影音工坊"
        tag = "" if audio else f"_{app.p.ratio.replace(':', 'x')}_{exp.resolution}"
        if not force and exp.filename and exp.filename != getattr(self, "_auto", None):
            return
        from .app_actions import unique
        path = unique(os.path.join(exp.folder or _videos_dir(), f"{base}{tag}_v1{ext}"))
        exp.filename = os.path.splitext(os.path.basename(path))[0]
        self._auto = exp.filename

    def pick_dest(self, i):
        apply_dest(self.app.exp, DESTS[i][0])
        self.auto_name()
        self.app.save_export_cfg()
        self.load()

    def changed(self, key=""):
        """中間的設定改了（props 會呼叫 app.settings_changed → 這裡）。"""
        if key in ("resolution", "fmt", "afmt"):
            self.auto_name()
        exp = self.app.exp
        if key == "preset":
            exp.dest = next((d[0] for d in DESTS if d[2] == exp.preset), "存到電腦")
        elif key in ("fmt", "resolution", "fps", "quality", "bitrate", "abitrate"):
            exp.dest = next((d[0] for d in DESTS if d[3].get("fmt") == exp.fmt and d[2] is None), "存到電腦")
        if key:
            for i, b in enumerate(self.dest_btns):
                b.setChecked(DESTS[i][0] == self.app.exp.dest)
        self.refresh()

    # ------------------------------------------------------------ 右邊摘要
    def _range(self):
        app = self.app
        return app.in_out if (app.exp.range != "全部" and app.in_out) else (0.0, app.p.duration())

    def refresh(self):
        app, exp = self.app, self.app.exp
        a, b = self._range()
        dur = max(0.0, b - a)
        audio, _af, ext = app.export_plan()
        W, H = app.p.size(RESOLUTIONS.get(exp.resolution, 1080))
        r = app.p.ratio
        kind = "橫式" if W > H else "直式" if H > W else "方形"
        L = self.sum_labels
        L["比例"].setText("（只有聲音）" if audio else f"{r} {kind}")
        L["尺寸"].setText("—" if audio else f"{W} × {H}")
        L["時長"].setText(fmt_hms(dur))
        mb = self.size_mb(dur, W, H, audio)
        L["預估大小"].setText(f"約 {mb:,.0f} MB" if mb >= 1 else "不到 1 MB")
        est = self.time_est(dur, W, H, audio)
        L["預估時間"].setText(f"約 {fmt_dur_words(est)}" if est else "第一次匯出後會更準")
        L["顯示卡"].setText(self._info.get("gpu", "量測中…"))
        n = 1 + (0 if audio else len(self._also()))
        self.foot.setText(f"時長 {fmt_hms(dur)}　　預估大小 約 {mb * n:,.0f} MB　　同時輸出 {n} 支　　→ "
                          f"{os.path.join(exp.folder or '', (exp.filename or '') + ext)}")
        self._preflight(a, b)
        self._want_info()

    def size_mb(self, dur, W, H, audio, exp=None):
        from .export import BITRATES
        exp = exp or self.app.exp
        if audio:
            kb = {"MP3": 256, "M4A（AAC）": 256}.get(exp.afmt, 1411)
            return kb * dur / 8 / 1000
        if exp.fmt == "GIF 動圖":
            return 0.9 * dur * (W * H) / (854 * 480)
        mbps = BITRATES.get(exp.bitrate) or {"最高": 1.6, "高": 1.0, "標準": 0.6, "較小檔案": 0.35}.get(
            exp.quality, 1.0) * 8 * (W * H) / (1920 * 1080) * (int(exp.fps) / 30) ** 0.5
        return (mbps + 0.3) * dur / 8

    def time_est(self, dur, W, H, audio, exp=None):
        """上次匯出的速度（每 1080p 一秒影片花幾秒）× 這次的長度、畫面大小。"""
        if audio:
            return max(2.0, dur * 0.02)
        try:
            k = float(self.app.qs.value("export_speed", 0) or 0)
        except Exception:
            k = 0.0
        if k <= 0:
            return 0
        return k * dur * (W * H) / (1920 * 1080) * (int((exp or self.app.exp).fps) / 30)

    def learn_speed(self, secs, dur, W, H, exp):
        """記住這台電腦匯出的速度（下次預估時間用）。"""
        try:
            k = secs / (max(0.1, dur) * (W * H) / (1920 * 1080) * (int(exp.fps) / 30))
            if 0 < k < 100:
                self.app.qs.setValue("export_speed", round(k, 3))
        except Exception:
            pass

    def _also(self):
        from .app import ALSO_RATIOS
        return [r for r in ALSO_RATIOS.get(getattr(self.app.exp, "also", "不要"), []) if r != self.app.p.ratio]

    def _preflight(self, a, b):
        from . import projtools
        from .export import PRESETS
        app, exp = self.app, self.app.exp
        try:
            errs, warns = projtools.preflight(app.p, a, b)
        except Exception as ex:
            errs, warns = [], [f"檢查時出錯：{ex}"]
        name_err = self.name_error()
        if name_err:
            errs = [name_err] + errs
        lines = [f"<span style='color:#FF6B6B'>✗ {e}</span>" for e in errs]
        lines += [f"<span style='color:#E8B84A'>！{w}</span>" for w in warns]
        want = PRESETS.get(exp.preset, {}).get("_ratio")
        self._want_ratio = want if (want and app.p.ratio != want and app.p.mode != "audio") else None
        if self._want_ratio:
            lines.append(f"<span style='color:#E8B84A'>！這個用途是 {want}，現在是 {app.p.ratio}</span>")
            self.b_ratio.setText(f"畫面改成 {want}（照片影片會自動重新排）")
        self.b_ratio.setVisible(bool(self._want_ratio) and self.state == "edit")
        if not lines:
            lines = ["<span style='color:#3DDC97'>✓ 沒有問題</span>"]
        self.check.setText("<br>".join(lines))
        self._errs = errs
        self.b_go.setEnabled(not errs and self.state == "edit")

    def name_error(self):
        exp = self.app.exp
        n = (exp.filename or "").strip()
        if not n:
            return "檔名是空的"
        if BAD_CHARS.search(n):
            return "檔名不能有 \\ / : * ? \" < > | 這些字"
        if not exp.folder or not os.path.isdir(exp.folder):
            return "保存的資料夾不存在，請重新選"
        return ""

    def _fix_ratio(self):
        if self._want_ratio:
            self.app.set_ratio(self._want_ratio)
            self.auto_name()
            self.refresh()

    # ---- 背景：封面、顯示卡（不讓畫面卡住）
    def _want_info(self):
        app = self.app
        key = (app.p_rev if hasattr(app, "p_rev") else id(app.p), app.p.ratio, round(app.p.duration(), 2))
        if key == self._info_key:
            return
        self._info_key = key
        p = app.p.copy()
        hw = app.exp.hw

        def work():
            out = {"key": key}
            try:
                from .cover import best_time
                from .engine import Engine
                t = best_time(p, n=8)
                W, H = p.size(360)
                e = Engine(p, W, H, 30, preview=True)
                try:
                    out["img"] = e.frame(t)
                finally:
                    e.close()
            except Exception:
                pass
            out["gpu"] = gpu_text(hw)
            self._bridge.ready.emit(out)
        threading.Thread(target=work, daemon=True).start()

    def _got_info(self, out):
        if out.get("key") != self._info_key:
            return
        self._info = out
        img = out.get("img")
        if img is not None:
            pm = QPixmap.fromImage(np_qimage(img))
            w = max(200, self.cover.width())
            pm = pm.scaled(w, int(w * 0.75), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.cover.setPixmap(pm)
            self.cover.setMinimumHeight(pm.height() + 4)
        self.sum_labels["顯示卡"].setText(out.get("gpu", ""))

    # ------------------------------------------------------------ 匯出
    def target_path(self):
        exp = self.app.exp
        _a, _af, ext = self.app.export_plan()
        return os.path.join(exp.folder, exp.filename.strip() + ext)

    def start(self):
        app = self.app
        if self.state != "edit":
            return
        if app.jobs.busy():
            app.say("還有工作在進行，請稍候", "warn")
            return
        self.refresh()
        if self._errs:
            app.say("不能匯出：" + "；".join(self._errs), "error")
            return
        path = self.target_path()
        if os.path.exists(path) and not app.confirm(f"「{os.path.basename(path)}」已經有了，要取代嗎？"):
            return
        self._outs = []
        self._set_state("run")
        app.export_start(path, on_all=self._done, on_fail=self._fail)

    def _set_state(self, st):
        self.state = st
        run = st == "run"
        for b in self.dest_btns:
            b.setEnabled(not run)
        self.table.setEnabled(not run)
        self.prog.setVisible(run)
        self.run_lab.setVisible(st in ("run", "done"))
        self.foot.setVisible(st == "edit")
        self.b_go.setVisible(st == "edit")
        self.b_open.setVisible(st == "done")
        self.b_cancel.setText("停止" if run else ("回到剪輯" if st == "done" else "取消"))
        self.b_back.setEnabled(not run)
        if run:
            self._t0 = time.time()
            self._frac = 0.0
            self.prog.setValue(0)
            self._tick.start()
            self._update_run()
        else:
            self._tick.stop()

    def _on_progress(self, f):
        if self.state == "run" and not self.queue.running:
            self._frac = max(0.0, min(1.0, float(f)))
            self.prog.setValue(int(self._frac * 1000))

    def _update_run(self):
        el = time.time() - self._t0
        rest = el * (1 - self._frac) / self._frac if self._frac > 0.03 else None
        self.run_lab.setText(f"已花 {fmt_hms(el)}　還要 {fmt_hms(rest) if rest is not None else '計算中…'}")

    def _done(self, outs, secs):
        self._outs = outs
        app = self.app
        # 記住速度（下次預估時間用）
        try:
            a, b = self._range()
            W, H = app.p.size(RESOLUTIONS.get(app.exp.resolution, 1080))
            if app.export_plan()[0] is False:
                self.learn_speed(secs, max(0.1, b - a) * max(1, len(outs)), W, H, app.exp)
        except Exception:
            pass
        self._set_state("done")
        names = "、".join(os.path.basename(x) for x in outs)
        from . import export as ex
        st = ex.speed_text(ex.LAST_REPORT, 3)
        self.run_lab.setText(f"✓ 完成：{names}（{fmt_dur_words(secs)}）" + (f"　最花時間：{st}" if st else ""))
        self.auto_name(force=True)

    def _fail(self, msg):
        self._set_state("edit")
        self.run_lab.setVisible(True)
        self.run_lab.setText("已停止" if "取消" in str(msg) else f"沒有成功：{str(msg)[:80]}")
        self.refresh()

    def _cancel(self):
        if self.state == "run":
            if self.app.confirm("確定要停止匯出嗎？"):
                self.app.jobs.cancel()
            return
        self.app.close_export_page()


def _videos_dir():
    from PySide6.QtCore import QStandardPaths
    d = QStandardPaths.writableLocation(QStandardPaths.MoviesLocation) or os.path.expanduser("~")
    return d if os.path.isdir(d) else os.path.expanduser("~")


def gpu_text(hw) -> str:
    """這台電腦匯出時顯示卡會幫忙做哪些事。"""
    try:
        from . import accel
        from .export import hw_encoder
        p = accel.plan()
        name = p.get("gpu") or ""
        jobs = []
        if hw_encoder(hw):
            jobs.append("壓縮影片")
        if accel.gl_ok():
            jobs += ["放照片影片", "轉場", "調色"]
        if not name:
            return "沒有偵測到（全部用 CPU）"
        return f"{name}：" + ("、".join(jobs) if jobs else "這台用 CPU 比較快")
    except Exception:
        return "—"
