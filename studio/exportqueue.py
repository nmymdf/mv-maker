"""v5.5（F152）匯出清單：一次匯出好幾支。

匯出頁上面的「匯出清單」：Excel 式表格，一列一支（專案、放到哪裡、比例、解析度、檔名），勾選後按一次就一支接一支做完。
同一支可以列好幾次（橫式、直式、LINE 小檔），也可以加別的專案檔（.avproj）。某一支失敗標紅，其他照樣做。

「目前的專案」加進來時存一份快照（data_dir/匯出清單/），只要還開著同一個專案，改了之後快照會自動更新；
開了別的專案，清單裡的還是原本那一支。
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from dataclasses import asdict

from PySide6.QtCore import Qt, QTimer, Signal, QObject, QRectF
from PySide6.QtGui import QPainter, QColor, QBrush, QPixmap
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QFileDialog,
                               QProgressBar, QCheckBox, QStyledItemDelegate, QStyle)

from mvmaker.ui_table import ExcelTable, Col, ERR_FG
from .jobs import np_qimage
from .model import Project, RESOLUTIONS

NONE, PICK = "（選一個專案）", "📁 選專案檔…"
RATIOS = ["16:9", "9:16", "1:1", "4:3", "3:4", "21:9"]
C_ON, C_PROJ, C_DEST, C_RATIO, C_RES, C_NAME, C_SIZE, C_STATE = range(8)
SAVE_KEYS = ("id", "on", "src", "pname", "token", "cfg", "ratio", "name", "state", "out")


def queue_dir() -> str:
    from .app import data_dir
    d = os.path.join(data_dir(), "匯出清單")
    os.makedirs(d, exist_ok=True)
    return d


class _Bridge(QObject):
    cover = Signal(str, object)


class _StateDelegate(QStyledItemDelegate):
    """進度欄：匯出中畫進度條，其他寫字。"""

    def paint(self, p, opt, idx):
        t = self.parent()
        it = t.item_at(idx.row())
        if it is None or it["state"] != "run":
            return super().paint(p, opt, idx)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if opt.state & QStyle.State_Selected:
            p.fillRect(opt.rect, opt.palette.highlight())
        r = opt.rect
        w = max(40, min(150, int(r.width() * 0.42)))
        bar = QRectF(r.x() + 8, r.center().y() - 4, w, 9)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(128, 134, 146, 70))
        p.drawRoundedRect(bar, 4, 4)
        p.setBrush(QColor("#20C9B4"))
        p.drawRoundedRect(QRectF(bar.x(), bar.y(), max(6.0, bar.width() * it["frac"]), bar.height()), 4, 4)
        p.setPen(opt.palette.text().color())
        p.drawText(r.adjusted(w + 18, 0, -4, 0), Qt.AlignLeft | Qt.AlignVCenter, t.page.state_text(it))
        p.restore()


class QueueTable(ExcelTable):
    def __init__(self, page):
        self.page = page
        self.bad: dict = {}                # (支, 欄位) → 原因（打錯沒存）
        super().__init__([Col("on", "✓", "check", 44), Col("proj", "專案", "combo", 190), Col("dest", "放到哪裡", "combo", 170),
                          Col("ratio", "比例", "combo", 84), Col("res", "解析度", "combo", 96, right=True),
                          Col("name", "檔名", "text", stretch=True), Col("size", "預估大小", "number", 116),
                          Col("state", "進度", "label", 250)], row_height=44)
        self.setItemDelegateForColumn(C_STATE, _StateDelegate(self))
        self.cellClicked.connect(self._click)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        W = e.size().width()
        big = W >= 1200                                     # 視窗窄：先不顯示大小（下面總和還有），檔名才放得下
        self.setColumnHidden(C_SIZE, W < 1080)
        for c, a, b in ((C_STATE, 250, 210), (C_PROJ, 190, 140), (C_DEST, 170, 160), (C_RATIO, 84, 72), (C_RES, 96, 84), (C_SIZE, 116, 104)):
            self.setColumnWidth(c, a if big else b)

    def item_at(self, r):
        q = self.page.items
        return q[r] if 0 <= r < len(q) else None

    def row_count(self):
        return len(self.page.items) + 1                      # 最下面一列空白：選專案就加一支

    def _key(self, r):
        it = self.item_at(r)
        return it["id"] if it else "new"

    def commit_text(self, r, ci, text):
        """錯誤跟著「那一支」走（換順序、刪除後還是標在對的那一列）。"""
        c = self.cols[ci]
        why = self.set_cell(r, c.key, text.strip())
        k = (self._key(r), c.key)
        if why:
            self.bad[k] = (text.strip(), why)
        else:
            self.bad.pop(k, None)
        QTimer.singleShot(0, self._after_commit)

    def refresh(self):
        ids = {it["id"]: r for r, it in enumerate(self.page.items)}
        keys = {c.key: i for i, c in enumerate(self.cols)}
        self.bad = {k: v for k, v in self.bad.items() if k[0] in ids}
        self.errors = {(ids[k[0]], keys[k[1]]): v[0] for k, v in self.bad.items()}
        super().refresh()

    def _after_commit(self):
        self.page.refresh()                                 # 連下面的支數、右邊的檢查一起更新
        self.changed.emit()

    def editable(self, r, col):
        if self.page.running:
            return False
        it = self.item_at(r)
        if it is None:
            return col.key == "proj"
        if col.key in ("ratio", "res") and self.page.is_audio(it):
            return False
        return col.key in ("proj", "dest", "ratio", "res", "name")

    def options_for(self, r, col):
        from .exportpage import DESTS
        it = self.item_at(r)
        if col.key == "proj":
            opts = [NONE] if it is None else [it["pname"]]
            return list(dict.fromkeys(opts + [n for n, _s in self.page.sources()] + [PICK]))
        if col.key == "dest":
            return [d[0] for d in DESTS]
        if col.key == "ratio":
            return RATIOS
        if col.key == "res":
            return list(RESOLUTIONS)
        return []

    def cell_text(self, r, key):
        it = self.item_at(r)
        if it is None:
            return "＋ 點這裡加一支…" if key == "proj" else ""
        a = self.page.is_audio(it)
        if key == "proj":
            return it["pname"]
        if key == "dest":
            return it["cfg"].dest
        if key == "ratio":
            return "—" if a else it["ratio"]
        if key == "res":
            return "—" if a else it["cfg"].resolution
        if key == "name":
            return it["name"]
        if key == "size":
            mb = self.page.size_of(it)
            return "" if mb is None else f"{mb:,.0f} MB" if mb >= 1 else "不到 1 MB"
        if key == "state":
            return self.page.state_text(it)
        return ""

    def cell_check(self, r, key):
        it = self.item_at(r)
        return bool(it["on"]) if it is not None and key == "on" else None

    def set_check(self, r, key, v):
        it = self.item_at(r)
        if it is None or self.page.running:
            QTimer.singleShot(0, self.refresh)
            return
        it["on"] = v
        if v and it["state"] in ("done", "fail"):
            it["state"] = ""
        self.page.changed()

    def set_cell(self, r, key, text) -> str:
        """存一格；回傳錯誤原因（空字串＝存好了）。"""
        from .exportpage import BAD_CHARS
        pg, it = self.page, self.item_at(r)
        if key == "proj":
            if text == PICK:
                QTimer.singleShot(0, lambda: pg.pick_file(it))
                return ""
            if text in (NONE, "") or text.startswith("＋") or (it and text == it["pname"]):
                return ""
            src = dict(pg.sources()).get(text)
            if src is None:
                return "找不到這個專案"
            if it is None:
                QTimer.singleShot(0, lambda: pg.add(src))
            else:
                pg.set_source(it, src)
            return ""
        if it is None:
            return ""
        if key == "dest":
            if text != it["cfg"].dest:
                pg.set_dest(it, text)
        elif key == "ratio":
            if text not in RATIOS:
                return "沒有這個比例"
            if text != it["ratio"]:
                old = pg.auto_name(it)
                it["ratio"] = text
                pg.rename_if_auto(it, old)
        elif key == "res":
            if text not in RESOLUTIONS:
                return "沒有這個解析度"
            it["cfg"].resolution = text
            it["cfg"].preset = "自訂"
        elif key == "name":
            if not text:
                return "檔名是空的"
            if BAD_CHARS.search(text):
                return "檔名不能有 \\ / : * ? \" < > |"
            n = pg.same_name(it, text)
            if n:
                return f"跟第 {n} 支同名"
            it["name"] = text
        if it["state"] in ("done", "fail"):
            it["state"] = ""
        pg.changed()
        return ""

    def decorate(self, r, items):
        it = self.item_at(r)
        dark = self.palette().base().color().lightness() < 128
        gray, red, green = QBrush(QColor(140, 145, 156)), QBrush(QColor("#FF8A8A") if dark else ERR_FG), QBrush(QColor("#2fb984"))
        for (rr, ci) in self.errors:
            if rr == r:
                items[self.cols[ci].key].setForeground(QBrush(QColor("#FFD6D6")) if dark else red)
        if it is None:
            items["proj"].setForeground(gray)
            return
        st = self.page.row_state(it)
        items["state"].setForeground(red if st == "bad" else green if st == "done" else gray)
        items["state"].setToolTip(self.page.state_text(it))
        items["name"].setToolTip(it["name"])
        items["proj"].setToolTip(it["src"] or "目前開著的專案")
        if not it["on"]:
            for k in ("proj", "dest", "ratio", "res", "name", "size"):
                if (r, [c.key for c in self.cols].index(k)) not in self.errors:
                    items[k].setForeground(gray)

    def _click(self, r, ci):
        it = self.item_at(r)
        self.page.show_info(it)
        if it and ci == C_STATE and it["state"] == "done" and it.get("out"):
            self.page.app.open_location(it["out"])


class QueuePage(QWidget):
    """「匯出清單」這一頁（放在 ExportPage 裡）。"""
    count_changed = Signal()

    def __init__(self, page):
        super().__init__()
        self.page, self.app = page, page.app
        self.items: list[dict] = []
        self.running = False
        self.cur = None                    # 正在做的那一支
        self.sel = None                    # 右邊顯示哪一支
        self._projs: dict = {}             # 支 → (時間戳, Project)
        self._checks: dict = {}
        self._covers: dict = {}
        self._stop = False
        self._br = _Bridge()
        self._br.cover.connect(self._got_cover)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        cols = QHBoxLayout()
        cols.setSpacing(10)
        v.addLayout(cols, 1)

        left = QFrame()
        left.setObjectName("panel")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 10, 10, 10)
        ll.setSpacing(8)
        tb = QHBoxLayout()
        tb.setSpacing(6)
        self.btns = {}
        for k, text, fn, tip, obj in (
                ("add", "＋ 加入這一支", self.add_current, "把現在開著的專案，照「這一支」的設定加進清單", "gold"),
                ("file", "＋ 加入專案檔…", lambda: self.pick_file(None), "加別的專案檔（可以一次選好幾個）", ""),
                ("copy", "複製", self.copy_checked, "勾選的各複製一份（同一支再出一種尺寸時用）", ""),
                ("up", "▲ 往前", lambda: self.move(-1), "勾選的往前移，先做", ""),
                ("down", "▼ 往後", lambda: self.move(1), "勾選的往後移，晚點做", ""),
                ("del", "刪除", self.delete_checked, "把勾選的從清單拿掉（不會刪掉專案和已經做好的影片）", "danger")):
            b = QPushButton(text)
            if obj:
                b.setObjectName(obj)
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, f=fn: f())
            tb.addWidget(b)
            self.btns[k] = b
        tb.addStretch(1)
        self.c_all = QCheckBox("全選")
        self.c_all.clicked.connect(self._check_all)
        tb.addWidget(self.c_all)
        ll.addLayout(tb)
        self.table = QueueTable(self)
        ll.addWidget(self.table, 1)
        cols.addWidget(left, 7)

        right = QFrame()
        right.setObjectName("panel")
        right.setMinimumWidth(230)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(10, 10, 10, 10)
        rl.setSpacing(6)
        self.cover = QLabel("")
        self.cover.setObjectName("cover")
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setMinimumHeight(120)
        rl.addWidget(self.cover)
        self.title = QLabel("")
        self.title.setObjectName("h3")
        self.title.setWordWrap(True)
        rl.addWidget(self.title)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.RichText)
        rl.addWidget(self.info)
        a = QLabel("輸出前檢查")
        a.setObjectName("muted")
        rl.addWidget(a)
        self.check = QLabel("")
        self.check.setWordWrap(True)
        self.check.setTextFormat(Qt.RichText)
        rl.addWidget(self.check)
        rl.addStretch(1)
        cols.addWidget(right, 2)

        bar = QFrame()
        bar.setObjectName("panel")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 8, 16, 8)
        bl.setSpacing(18)
        self.foot = QLabel("")
        bl.addWidget(self.foot)
        self.prog = QProgressBar()
        self.prog.setRange(0, 1000)
        self.prog.hide()
        bl.addWidget(self.prog, 1)
        bl.addStretch(1)
        self.c_open = QCheckBox("做完打開資料夾")
        self.c_open.setChecked(True)
        bl.addWidget(self.c_open)
        self.b_stop = QPushButton("停止")
        self.b_stop.setMinimumWidth(110)
        self.b_stop.clicked.connect(self.stop)
        self.b_stop.hide()
        bl.addWidget(self.b_stop)
        self.b_go = QPushButton("開始匯出")
        self.b_go.setObjectName("gold")
        self.b_go.setMinimumWidth(210)
        self.b_go.setMinimumHeight(52)
        self.b_go.clicked.connect(lambda: self.start())
        bl.addWidget(self.b_go)
        v.addWidget(bar)
        self._tick = QTimer(self, interval=1000, timeout=self._update_run)
        self.app.jobs.progress.connect(self._on_progress)
        self._load()

    # ------------------------------------------------------------ 存起來（關掉再開還在）
    def _save(self):
        rows = []
        for it in self.items:
            d = {k: it.get(k) for k in SAVE_KEYS}
            d["cfg"] = asdict(it["cfg"])
            d["state"] = it["state"] if it["state"] == "done" else ""
            rows.append(d)
        try:
            self.app.qs.setValue("export_queue", json.dumps(rows, ensure_ascii=False))
        except Exception:
            pass

    def _load(self):
        from .app import ExportSettings
        names = set(ExportSettings.__dataclass_fields__)
        try:
            rows = json.loads(self.app.qs.value("export_queue", "[]") or "[]")
        except Exception:
            rows = []
        for d in rows:
            try:
                d["cfg"] = ExportSettings(**{k: v for k, v in d["cfg"].items() if k in names})
                if not os.path.exists(self._file(d)):
                    continue
                d.update(frac=0.0, msg="", t0=0.0)
                if d["state"] == "done" and not os.path.exists(d.get("out") or ""):
                    d["state"] = ""
                self.items.append(d)
            except Exception:
                continue
        keep = {it["id"] + ".avproj" for it in self.items}
        for f in os.listdir(queue_dir()):                    # 清單裡已經沒有的快照刪掉
            if f.endswith(".avproj") and f not in keep:
                try:
                    os.remove(os.path.join(queue_dir(), f))
                except OSError:
                    pass

    # ------------------------------------------------------------ 專案
    def _file(self, it):
        return it["src"] or os.path.join(queue_dir(), it["id"] + ".avproj")

    def live(self, it) -> bool:
        """這一支就是現在開著的專案。"""
        return not it["src"] and it["token"] == self.app.proj_token

    def project(self, it) -> Project | None:
        """這一支的專案內容（改了比例之前的原樣）。讀不到回 None。"""
        if self.live(it):
            return self.app.p
        fp = self._file(it)
        try:
            mt = os.path.getmtime(fp)
            hit = self._projs.get(it["id"])
            if hit and hit[0] == (fp, mt):
                return hit[1]
            with open(fp, encoding="utf-8") as f:
                p = Project.from_json(f.read(), os.path.dirname(os.path.abspath(fp)) if it["src"] else None)
            self._projs[it["id"]] = ((fp, mt), p)
            return p
        except Exception:
            return None

    def _snap(self, it):
        """把現在開著的專案存成這一支的快照。"""
        try:
            with open(self._file(it), "w", encoding="utf-8") as f:
                f.write(self.app.p.to_json())
        except OSError as ex:
            self.app.say(f"存不了匯出清單：{ex}", "error")

    def sync_live(self):
        """現在開著的專案有改 → 清單裡的快照跟著更新（檔案、名字）。"""
        for it in self.items:
            if self.live(it):
                it["pname"] = self.cur_name()
                self._snap(it)

    def cur_name(self):
        return self.app.p.name if self.app.p.name != "未命名專案" else "目前的專案"

    def sources(self) -> list:
        """可以選的專案：[(名字, 檔案或 ""＝目前開著的)]。"""
        out = [(self.cur_name(), "")]
        try:
            rec = json.loads(self.app.qs.value("recent", "[]") or "[]")
        except Exception:
            rec = []
        for f in rec[:10]:
            if not os.path.exists(f) or os.path.normpath(f) == os.path.normpath(self.app.p.path or "?"):
                continue
            n = os.path.splitext(os.path.basename(f))[0]
            if n in dict(out):
                n = f"{n}（{os.path.basename(os.path.dirname(f))}）"
            if n not in dict(out):
                out.append((n, f))
        return out

    # ------------------------------------------------------------ 加、改
    def _new(self, src, cfg, ratio=None):
        it = {"id": uuid.uuid4().hex[:12], "on": True, "src": src, "token": "" if src else self.app.proj_token, "cfg": cfg,
              "pname": os.path.splitext(os.path.basename(src))[0] if src else self.cur_name(),
              "ratio": ratio or "16:9", "name": "", "state": "", "out": "", "frac": 0.0, "msg": "", "t0": 0.0}
        if not src:
            self._snap(it)
        return it

    def _cfg(self):
        from dataclasses import replace
        c = replace(self.app.exp)
        c.also, c.range = "不要", "全部"            # 清單裡每種尺寸各列一支；範圍一律整支
        return c

    def add(self, src="", say=True):
        cfg = self._cfg()
        it = self._new(src, cfg)
        p = self.project(it)
        if p is None:
            self.app.say(f"讀不到這個專案：{os.path.basename(src)}", "error")
            return None
        if not p.clips:
            self.app.say("這個專案的時間軸是空的，沒有東西可以匯出", "warn")
            return None
        from .export import PRESETS
        it["ratio"] = PRESETS.get(cfg.preset, {}).get("_ratio") or p.ratio
        used = [x["cfg"].dest for x in self.items if x["pname"] == it["pname"] and x["src"] == src]
        it["name"] = self.free_name(it)
        self.items.append(it)
        self.sel = it
        self.changed()
        if say:
            self.app.say(f"加進匯出清單：{it['pname']}（{cfg.dest}）" + ("。同一支已經有這一種了，可以在「放到哪裡」改別的" if cfg.dest in used else ""),
                         "warn" if cfg.dest in used else "ok")
        return it

    def add_current(self):
        self.add("")

    def pick_file(self, it):
        if it is None:
            fs, _ = QFileDialog.getOpenFileNames(self, "加入專案檔（可以選好幾個）", self.app._start_dir("proj_dir"), "影音工坊專案 (*.avproj)")
        else:
            f, _ = QFileDialog.getOpenFileName(self, "換成哪個專案", self.app._start_dir("proj_dir"), "影音工坊專案 (*.avproj)")
            fs = [f] if f else []
        if not fs:
            self.table.refresh()
            return
        self.app.qs.setValue("proj_dir", os.path.dirname(fs[0]))
        if it is not None:
            self.set_source(it, fs[0])
            return
        n = sum(self.add(f, say=False) is not None for f in fs)
        if n:
            self.app.say(f"加了 {n} 支", "ok")

    def set_source(self, it, src):
        old_auto = self.auto_name(it)
        new = self._new(src, it["cfg"])
        if self.project(new) is None:
            self.app.say("讀不到這個專案", "error")
            return
        self._drop_file(it)
        for k in ("id", "src", "token", "pname"):
            it[k] = new[k]
        it["state"] = ""
        self.rename_if_auto(it, old_auto)
        self.changed()

    def set_dest(self, it, dest):
        from .exportpage import apply_dest
        old = self.auto_name(it)
        apply_dest(it["cfg"], dest)
        from .export import PRESETS
        want = PRESETS.get(it["cfg"].preset, {}).get("_ratio")
        p = self.project(it)
        it["ratio"] = want or (p.ratio if p else it["ratio"])
        self.rename_if_auto(it, old)

    def auto_name(self, it) -> str:
        """專案名_放到哪裡（直式的寫直式）。"""
        from .exportpage import BAD_CHARS
        d = it["cfg"].dest
        tag = {"存到電腦": "", "YouTube": "YouTube", "抖音 / Shorts": "直式", "Facebook / IG": "FB", "LINE / 手機分享": "LINE",
               "電視播放": "電視", "高畫質保存": "高畫質", "只要聲音": "聲音", "GIF 動圖": "GIF"}.get(d, "")
        if not self.is_audio(it) and tag != "直式":
            rn = {"9:16": "直式", "1:1": "方形"}.get(it["ratio"], "")
            tag = "_".join(x for x in (tag, rn) if x)
        base = it["pname"] if it["pname"] != "目前的專案" else "影音工坊"
        return BAD_CHARS.sub("_", base + (f"_{tag}" if tag else ""))

    def rename_if_auto(self, it, old_auto):
        """檔名沒有自己改過 → 跟著換。"""
        if it["name"] == old_auto or it["name"].startswith(old_auto + "_"):
            it["name"] = self.free_name(it)
            self.table.bad.pop((it["id"], "name"), None)

    def free_name(self, it):
        base = self.auto_name(it)
        n, k = base, 1
        while self.same_name(it, n):
            k += 1
            n = f"{base}_{k}"
        return n

    def same_name(self, it, name) -> int:
        """清單裡第幾支會存成同一個檔案（0＝沒有）。"""
        me = os.path.join(it["cfg"].folder or "", name + self.ext(it)).lower()
        for i, x in enumerate(self.items, 1):
            if x is not it and self.path_of(x).lower() == me:
                return i
        return 0

    def ext(self, it):
        return self.app.export_plan(it["cfg"], self._mode(it))[2]

    def _mode(self, it):
        p = self.project(it)
        return p.mode if p else "video"

    def is_audio(self, it):
        return self.app.export_plan(it["cfg"], self._mode(it))[0]

    def path_of(self, it):
        return os.path.join(it["cfg"].folder or "", it["name"] + self.ext(it))

    def _drop_file(self, it):
        if not it["src"]:
            try:
                os.remove(self._file(it))
            except OSError:
                pass

    # ---- 批次（先勾選再按）
    def checked(self):
        return [it for it in self.items if it["on"]]

    def _need(self):
        c = self.checked()
        if not c:
            self.app.say("先勾選要做的那幾支", "warn")
        return c

    def copy_checked(self):
        for it in self._need():
            new = self._new(it["src"], it["cfg"].__class__(**asdict(it["cfg"])), it["ratio"])
            if not it["src"] and not self.live(it):            # 快照是別的專案：連快照一起複製
                import shutil
                shutil.copyfile(self._file(it), self._file(new))
                new["token"], new["pname"] = it["token"], it["pname"]
            new["name"] = self.free_name(new)
            self.items.insert(self.items.index(it) + 1, new)
            it["on"] = False
        self.changed()

    def move(self, d):
        q, on = self.items, {it["id"] for it in self._need()}
        idx = range(len(q)) if d < 0 else range(len(q) - 1, -1, -1)
        for i in idx:
            j = i + d
            if q[i]["id"] in on and 0 <= j < len(q) and q[j]["id"] not in on:
                q[i], q[j] = q[j], q[i]
        self.changed()

    def delete_checked(self):
        c = self._need()
        if not c or not self.app.confirm(f"要把勾選的 {len(c)} 支從匯出清單拿掉嗎？（專案和做好的影片不會刪）"):
            return
        for it in c:
            self._drop_file(it)
            self.items.remove(it)
        self.changed()

    def _check_all(self, on):
        for it in self.items:
            it["on"] = bool(on)
            if on and it["state"] in ("done", "fail"):
                it["state"] = ""
        self.changed()

    # ------------------------------------------------------------ 狀態、大小
    def size_wh(self, it):
        p = self.project(it)
        if p is None:
            return 0, 0
        from .model import canvas_size
        return canvas_size(it["ratio"], RESOLUTIONS.get(it["cfg"].resolution, 1080))

    def size_of(self, it):
        p = self.project(it)
        if p is None:
            return None
        W, H = self.size_wh(it)
        return self.page.size_mb(p.duration(), W, H, self.is_audio(it), it["cfg"])

    def problems(self, it):
        """(不能匯出的原因, 提醒)。"""
        from . import projtools
        p = self.project(it)
        if p is None:
            return ["專案檔讀不到（可能搬走或刪掉了）"], []
        key = (it["id"], id(p), self.app.p_rev if self.live(it) else 0)
        hit = self._checks.get(it["id"])
        if not hit or hit[0] != key:
            try:
                hit = (key, projtools.preflight(p, 0.0, p.duration()))
            except Exception as ex:
                hit = (key, ([], [f"檢查時出錯：{ex}"]))
            self._checks[it["id"]] = hit
        errs, warns = list(hit[1][0]), list(hit[1][1])
        errs += [w for (i, _k), (_t, w) in self.table.bad.items() if i == it["id"]]
        if not it["cfg"].folder or not os.path.isdir(it["cfg"].folder):
            errs.append("保存的資料夾不存在")
        n = self.same_name(it, it["name"])
        if n:
            errs.append(f"跟第 {n} 支同名")
        return errs, warns

    def row_state(self, it):
        if it["state"] in ("run", "done"):
            return it["state"]
        if it["state"] == "fail" or self.problems(it)[0]:
            return "bad"
        return "wait" if it["on"] else "off"

    def state_text(self, it):
        st = it["state"]
        if st == "run":
            el = time.time() - it["t0"]
            f = it["frac"]
            left = f"　還要 {self._mmss(el * (1 - f) / f)}" if f > 0.03 else ""
            return f"{int(f * 100)}%{left}"
        if st == "done":
            return "✓ 完成，點這裡打開"
        if st == "fail":
            return f"沒有成功：{it['msg']}"
        errs = self.problems(it)[0]
        if errs:
            return errs[0]
        if not it["on"]:
            return "沒勾，不匯出"
        return "排隊中" if self.running else "等著匯出"

    @staticmethod
    def _mmss(s):
        s = max(0, int(s))
        return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"

    # ------------------------------------------------------------ 畫面
    def load(self):
        if not self.running:
            self.sync_live()
        if self.sel not in self.items:
            self.sel = self.items[0] if self.items else None
        self.refresh()

    def changed(self):
        self._save()
        self.refresh()
        self.count_changed.emit()

    def refresh(self):
        self.table.refresh()
        on = [it for it in self.items if it["on"]]
        go = [it for it in on if it["state"] != "done" and not self.problems(it)[0]]
        self.c_all.setChecked(bool(self.items) and len(on) == len(self.items))
        self.c_all.setEnabled(bool(self.items) and not self.running)
        for b in self.btns.values():
            b.setEnabled(not self.running)
        if not self.running:
            mb = sum(self.size_of(it) or 0 for it in go)
            est = self._est(go)
            t = f"要匯出 {len(go)} 支　　共約 {mb:,.0f} MB" + (f"　　全部做完約 {self._words(est)}" if est else "")
            if len(on) > len([x for x in on if x["state"] == "done"]) + len(go):
                t += "　　（標紅的不會匯出）"
            self.foot.setText(t if self.items else "清單是空的：按「＋ 加入這一支」，或點表格最下面那一列")
            self.b_go.setText(f"開始匯出 {len(go)} 支" if go else "開始匯出")
            self.b_go.setEnabled(bool(go))
        self.show_info(self.sel)

    @staticmethod
    def _words(s):
        from .exportpage import fmt_dur_words
        return fmt_dur_words(s)

    def _est(self, its):
        tot = 0.0
        for it in its:
            p = self.project(it)
            if p is None:
                continue
            W, H = self.size_wh(it)
            e = self.page.time_est(p.duration(), W, H, self.is_audio(it), it["cfg"])
            if not e:
                return 0
            tot += e
        return tot

    def show_info(self, it):
        if it is None and self.items:
            it = self.sel if self.sel in self.items else self.items[0]
        self.sel = it
        if it is None:
            self.title.setText("還沒有要匯出的")
            self.info.setText("")
            self.check.setText("")
            self.cover.setPixmap(QPixmap())
            self.cover.setText("")
            return
        from .exportpage import fmt_hms
        import html
        p = self.project(it)
        n = self.items.index(it) + 1 if it in self.items else 0
        self.title.setText(f"第 {n} 支：{it['pname']}" + ("（正在做）" if it["state"] == "run" else ""))
        W, H = self.size_wh(it)
        a = self.is_audio(it)
        rows = [("放到", it["cfg"].dest), ("尺寸", "只有聲音" if a else f"{W} × {H}"),
                ("時長", fmt_hms(p.duration()) if p else "—"), ("存到", it["cfg"].folder or "—"),
                ("檔名", it["name"] + self.ext(it))]
        self.info.setText("<table cellspacing=3>" + "".join(
            f"<tr><td style='color:#8d929c; white-space:nowrap'>{k}&nbsp;&nbsp;</td><td>{html.escape(str(v))}</td></tr>" for k, v in rows) + "</table>")
        errs, warns = self.problems(it)
        lines = [f"<span style='color:#FF6B6B'>✗ {html.escape(e)}</span>" for e in errs] + \
                [f"<span style='color:#E8B84A'>！{html.escape(x)}</span>" for x in warns]
        self.check.setText("<br>".join(lines) or "<span style='color:#2fb984'>✓ 沒有問題</span>")
        self._want_cover(it, p)

    def _want_cover(self, it, p):
        if p is None or a_only(p):
            self.cover.setPixmap(QPixmap())
            self.cover.setText("（只有聲音）" if p is not None else "讀不到專案")
            return
        key = f"{it['id']}|{it['ratio']}|{self.app.p_rev if self.live(it) else 0}"
        self._cover_key = key
        if key in self._covers:
            self._put_cover(self._covers[key])
            return
        if self.running:                         # 匯出中不要搶電腦
            return
        self.cover.setText("準備封面…")
        q = p.copy()
        q.ratio = it["ratio"]

        def work():
            img = None
            try:
                from .cover import best_time
                from .engine import Engine
                e = Engine(q, *q.size(270), 30, preview=True)
                try:
                    img = e.frame(best_time(q, n=5))
                finally:
                    e.close()
            except Exception:
                pass
            self._br.cover.emit(key, img)
        threading.Thread(target=work, daemon=True).start()

    def _got_cover(self, key, img):
        if img is None:
            return
        if len(self._covers) > 40:
            self._covers.clear()
        self._covers[key] = QPixmap.fromImage(np_qimage(img))
        if key == getattr(self, "_cover_key", ""):
            self._put_cover(self._covers[key])

    def _put_cover(self, pm):
        w = max(180, self.cover.width() - 4)
        self.cover.setPixmap(pm.scaled(w, int(w * 0.72), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    # ------------------------------------------------------------ 匯出（一支接一支）
    def start(self):
        app = self.app
        if self.running:
            return
        if app.jobs.busy():
            app.say("還有工作在進行，請稍候", "warn")
            return
        self.table.setCurrentCell(-1, -1)                    # 還開著的那一格先存好、收起來
        self.sync_live()
        todo = [it for it in self.items if it["on"] and it["state"] != "done" and not self.problems(it)[0]]
        if not todo:
            app.say("沒有可以匯出的：先勾選，標紅的要先改好", "warn")
            return
        have = [it for it in todo if os.path.exists(self.path_of(it))]
        if have:
            names = "、".join(os.path.basename(self.path_of(it)) for it in have[:3]) + ("…" if len(have) > 3 else "")
            if not app.confirm(f"有 {len(have)} 個檔案已經有了，要取代嗎？\n{names}"):
                return
        self.todo, self.total, self.finished_n = todo, len(todo), 0
        self.outs, self.fails = [], 0
        self._stop, self._t_all = False, time.time()
        for it in todo:
            it["state"], it["msg"], it["frac"] = "", "", 0.0
        self._set_running(True)
        app.pause()
        self._next()

    def _set_running(self, on):
        self.running = on
        self.page.queue_running(on)
        self.b_go.setVisible(not on)
        self.b_stop.setVisible(on)
        self.b_stop.setEnabled(True)
        self.prog.setVisible(on)
        if on:
            self.prog.setValue(0)
            self._tick.start()
        else:
            self._tick.stop()
            self.cur = None

    def _next(self):
        if self._stop or not self.todo:
            self._finish()
            return
        it = self.cur = self.todo.pop(0)
        self.sel = it
        it["state"], it["frac"], it["t0"] = "run", 0.0, time.time()
        try:
            p = self.project(it).copy()
            p.ratio = it["ratio"]
            path = self.path_of(it)
            it["_t"] = (p.duration(), *self.size_wh(it))
            self.app.export_job(p, it["cfg"], path, 0.0, p.duration(), f"匯出 {it['name']}", self._ok, self._bad)
        except Exception as ex:
            QTimer.singleShot(0, lambda m=str(ex) or ex.__class__.__name__: self._bad(m))
        self.refresh()
        self._update_run()

    def _ok(self, res):
        it = self.cur
        it["state"], it["frac"], it["out"], it["on"] = "done", 1.0, res, False
        self.outs.append(res)
        self.app.last_out = res
        self.finished_n += 1
        dur, W, H = it.pop("_t", (0, 0, 0))
        if not self.is_audio(it):
            self.page.learn_speed(time.time() - it["t0"], dur, W, H, it["cfg"])
        self._save()
        self._next()

    def _bad(self, msg):
        it = self.cur
        if self._stop or "取消" in str(msg):
            it["state"] = ""
            self._stop = True
        else:
            it["state"], it["msg"] = "fail", str(msg)[:60]
            self.fails += 1
            self.finished_n += 1
        self._save()
        self._next()

    def _finish(self):
        secs, n = time.time() - self._t_all, len(self.outs)
        stopped = self._stop
        self._set_running(False)
        self.changed()
        # 等背景工作自己的「○○：完成」說完再說總結，才不會被蓋掉
        say = lambda *a: QTimer.singleShot(50, lambda: self.app.say(*a))
        if stopped:
            say(f"已停止，做好了 {n} 支。沒做完的還在清單裡，可以再按「開始匯出」", "warn")
        elif self.fails:
            say(f"做好 {n} 支，有 {self.fails} 支沒有成功（清單裡標紅的）", "error")
        else:
            say(f"{n} 支全部匯出完成（{self._words(secs)}）", "ok")
        if n:
            self.app.b_open.show()
            if self.c_open.isChecked() and not stopped and not os.environ.get("AV_SMOKE"):
                self.app.open_location(self.outs[-1])

    def stop(self):
        if self.running and self.app.confirm("要停止嗎？已經做好的會留著，沒做完的還在清單裡。"):
            if self.running:
                self._stop = True
                self.b_stop.setEnabled(False)
                self.app.jobs.cancel()

    def _on_progress(self, f):
        if self.running and self.cur is not None and self.cur["state"] == "run":
            self.cur["frac"] = max(0.0, min(1.0, float(f)))
            self.prog.setValue(int((self.finished_n + self.cur["frac"]) / max(1, self.total) * 1000))
            self.table.viewport().update()

    def _update_run(self):
        if not self.running:
            return
        self.table.viewport().update()
        rest = self._est(self.todo)
        c = self.cur
        t = ""
        if c is not None and c["frac"] > 0.03 and (rest or not self.todo):
            el = time.time() - c["t0"]
            t = f"　　還要約 {self._words(rest + el * (1 - c['frac']) / c['frac'])}"
        self.foot.setText(f"{self.finished_n} / {self.total} 支完成{t}")


def a_only(p) -> bool:
    return p.mode == "audio" or not any(c.is_visual() for c in p.clips)
