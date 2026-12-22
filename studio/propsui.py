"""v4.18（F148-3）右邊屬性照 Filmora：上面大分頁、小分頁、可收起來的區塊（前面的勾＝開／關）、拉桿＋數字、◆ 關鍵影格。

輸入方式還是同一種（Excel 式）：每一區的內容就是一個小小的 ExcelTable，背後全部交給原本的屬性表（props.PropTable）
算顯示文字、檢查、存檔、復原；所以兩種看法（分區／完整表格）改的是同一份資料、規則一模一樣：
- 點一下或 Tab 開始輸入；Enter 確定並跳下一格（區塊的最後一格會跳到下一個打開的區塊）；
- 下拉要再點一下或按 ↓ 才打開，↑↓ 不換值；滑鼠滾輪不會改到值（拉桿也不會）；錯誤標紅不存。
"""
from __future__ import annotations

import dataclasses
import json

from PySide6.QtCore import Qt, QTimer, Signal, QSettings
from PySide6.QtGui import QColor, QBrush
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QScrollArea,
                               QSlider, QCheckBox, QButtonGroup, QSizePolicy, QAbstractItemView)

from mvmaker.ui_table import ExcelTable, Col

from . import theme
from .model import Clip, KF_KEYS

# 分頁 → 小分頁 → 區塊（名稱, [欄位], 開關）
# 開關：None = 沒有勾；"def" = 有改過任何一格就算開（取消勾＝全部回到預設）；(欄位, 關的值) = 那一格不是關的值就算開
S = lambda title, keys, tog=None: (title, keys, tog)
CLIP_INFO = S("片段", ["name", "start", "dur"])
TRANSFORM = S("變形", ["scale", "x", "y", "rotation", "flip_h", "flip_v"], "def")
COMPOSE = S("合成", ["blend", "opacity", "matte"], "def")
FIT = S("畫面填法", ["fit"])
CROP = S("裁切", ["crop_l", "crop_r", "crop_t", "crop_b"], "def")
MOTION = S("動態效果", ["motion", "motion_amount"], ("motion", "無"))
TRANS = S("進場轉場", ["trans", "trans_dur", "trans_at"], ("trans", "無"))
MASK = S("遮罩", ["mask", "mask_size", "mask_feather", "mask_invert"], ("mask", "無"))
CHROMA = S("綠幕去背", ["chroma", "chroma_color", "chroma_tol"], ("chroma", False))
BGREM = S("人像去背（AI）", ["bg_remove"], ("bg_remove", False))
MOSAIC = S("馬賽克", ["mosaic"], ("mosaic", False))
DEFLICK = S("去閃爍", ["deflicker"], ("deflicker", False))
BEAUTY = S("美顏", ["beauty_smooth", "beauty_white"], "def")
EFFECT = S("特效", ["effect"], ("effect", "無"))
SIG = S("招牌鏡頭", ["sig", "sig_text", "sig_t", "sig_n"], ("sig", "無"))
SCENE = S("爆款場景", ["scene", "scene_text", "scene_m:*"], ("scene", "無"))
AI3D = S("AI 3D 照片", ["photo3d", "photo3d_amount"], ("photo3d", "無"))
PERSON = S("AI 人物特效", ["person_fx", "person_color"], ("person_fx", "無"))
FILTER = S("濾鏡", ["filter", "filter_amount"], ("filter", "無"))
ADJUST = S("調整", ["brightness", "contrast", "saturation", "temperature", "tint", "highlights", "shadows"], "def")
DETAIL = S("細節", ["sharpen", "pdenoise", "blur", "vignette", "grain"], "def")
LUTS = S("LUT 色彩風格", ["lut", "lut_amount"], "def")
SKY = S("天空替換", ["sky"], "def")
ANIM = S("進出場動畫", ["anim_in", "anim_out"], "def")
KFS = S("關鍵影格", ["kf_ease", "motion_blur"])
SPEED = S("速度", ["speed", "curve_name", "smooth_slow", "reverse", "freeze", "src_in"])
AUDIO = S("聲音", ["volume", "mute", "fade_in", "fade_out"])
AUDIO2 = S("變調、降噪", ["pitch", "voice", "denoise", "denoise_ai"], "def")
AUDIOEQ = S("等化器", ["eq"], ("eq", "無"))
TEXT = S("文字", ["text", "text_style", "font", "font_size", "color", "bold", "italic", "align", "line_space", "letter_space"])
STROKE = S("外框、陰影、光暈", ["stroke_color", "stroke_w", "shadow", "glow"])
BOX = S("底框", ["box", "box_color", "box_opacity"], ("box", False))
TPOS = S("位置", ["x", "y", "scale", "rotation", "opacity"], "def")
TANIM = S("文字動畫", ["text_in", "text_out", "text_loop", "hl_color"])

# 頁面："sec" = 區塊；"color" / "speed" / "kf" = 原本的調色、變速、關鍵影格面板；"ai" = AI 小幫手
_VISUAL = {
    "基本": ("sec", [CLIP_INFO, TRANSFORM, COMPOSE, FIT, CROP, MOTION, TRANS]),
    "遮罩": ("sec", [MASK, CHROMA, BGREM, MOSAIC]),
    "修飾": ("sec", [BEAUTY, DEFLICK, EFFECT, SIG, SCENE, AI3D, PERSON]),
}
_COLOR = {"基本": ("sec", [FILTER, ADJUST, DETAIL, LUTS, SKY]), "曲線・HSL・色輪": ("color", [])}
_ANIMS = {"進出場": ("sec", [ANIM, KFS]), "◆ 關鍵影格": ("kf", [])}
LAYOUT = {
    "photo": [("照片", _VISUAL), ("調色", _COLOR), ("動畫", _ANIMS), ("AI", {"": ("ai", [])})],
    "video": [("影片", _VISUAL), ("音訊", {"": ("sec", [AUDIO, AUDIOEQ, AUDIO2])}), ("調色", _COLOR),
              ("變速", {"基本": ("sec", [SPEED]), "速度曲線": ("speed", [])}), ("動畫", _ANIMS), ("AI", {"": ("ai", [])})],
    "audio": [("音訊", {"": ("sec", [CLIP_INFO, AUDIO, AUDIOEQ, AUDIO2])}),
              ("變速", {"基本": ("sec", [SPEED]), "速度曲線": ("speed", [])})],
    "text": [("文字", {"": ("sec", [TEXT, STROKE, BOX, TPOS, CLIP_INFO])}),
             ("動畫", {"文字動畫": ("sec", [TANIM, MOTION, TRANS, ANIM, KFS]), "◆ 關鍵影格": ("kf", [])})],
    "color": [("色塊", {"": ("sec", [S("色塊", ["fill_color"]), CLIP_INFO, TRANSFORM, COMPOSE, FIT, CROP, MOTION, TRANS])}),
              ("動畫", {"進出場": ("sec", [ANIM, KFS]), "◆ 關鍵影格": ("kf", [])}),
              ("修飾", {"": ("sec", [EFFECT, SIG, MASK])})],
    "adjust": [("調整圖層", {"": ("sec", [CLIP_INFO, S("強度與動畫", ["opacity", "anim_in", "anim_out"])])}),
               ("調色", {"基本": ("sec", [FILTER, ADJUST, DETAIL, LUTS]), "曲線・HSL・色輪": ("color", [])}),
               ("特效", {"": ("sec", [EFFECT, MASK, BEAUTY, SIG, AI3D, PERSON, CHROMA, BGREM, MOSAIC, DEFLICK])})],
    "element": [("元素", {"": ("sec", [S("元素", ["elem", "accent"]), CLIP_INFO, TPOS, ANIM])})],
    "card": [("字卡", {"": ("sec", [S("字卡", ["card", "text", "accent", "font"]), CLIP_INFO, TPOS])})],
}

# 拉桿的範圍（顯示的單位）；沒寫的用屬性表的上下限
SLIDER = {"scale": (1, 400), "x": (-100, 100), "y": (-100, 100), "rotation": (-180, 180), "font_size": (8, 200),
          "speed": (0.1, 4), "volume": (0, 200), "fade_in": (0, 10), "fade_out": (0, 10), "trans_dur": (0.1, 3)}

_DEFAULTS: dict = {}


def default_of(key):
    if not _DEFAULTS:
        for f in dataclasses.fields(Clip):
            if f.default is not dataclasses.MISSING:
                _DEFAULTS[f.name] = f.default
            elif f.default_factory is not dataclasses.MISSING:      # type: ignore[misc]
                _DEFAULTS[f.name] = f.default_factory()               # type: ignore[misc]
    return _DEFAULTS.get(key)


def section_on(targets, sec) -> bool:
    _t, keys, tog = sec
    if tog is None or not targets:
        return True
    c = targets[0]
    if tog == "def":
        return any(getattr(c, k, None) != default_of(k) for k in keys if hasattr(c, k) and not k.endswith("*"))
    k, off = tog
    return getattr(c, k, off) not in (off, "", None)


# ---------------------------------------------------------------- 一個區塊裡的表
class NoWheelSlider(QSlider):
    def wheelEvent(self, e):
        e.ignore()


class SecTable(ExcelTable):
    """區塊內容：名稱｜拉桿｜數字（或下拉、文字、勾選，跨兩格）｜◆。顯示、檢查、存檔都交給原本的屬性表。"""

    def __init__(self, panel, idx: list[int]):
        super().__init__([Col("label", "項目", "label", 104), Col("slider", "", "label", stretch=True),
                          Col("value", "設定", "text", 112), Col("kf", "", "label", 34)], row_height=40)
        self.panel = panel
        self.props = panel.app.props
        self.idx = idx
        self.horizontalHeader().setVisible(False)
        self.setShowGrid(False)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        self.sliders: dict = {}
        self._spans = set()
        self.cellClicked.connect(self._clicked)
        self.refresh()

    # 每一列是屬性表的第幾列
    def _row(self, r):
        return self.props.rows[self.idx[r]]

    def _is_num(self, r):
        return self._row(r)[2] == "number"

    def row_count(self):
        return len(self.idx)

    def col_at(self, r, ci):
        if r >= len(self.idx):
            return self.cols[ci]
        if ci == 1 and not self._is_num(r):
            pc = self.props.col_at(self.idx[r], 1)
            return Col("value", "設定", pc.kind, stretch=True)
        if ci == 2 and self._is_num(r):
            return Col("value", "設定", "number", 112)
        if ci == 2:
            return Col("pad", "", "label", 112)
        return self.cols[ci]

    def editable(self, r, col):
        if col.key != "value" or r >= len(self.idx):
            return False
        return self.props.editable(self.idx[r], self.props.col_at(self.idx[r], 1))

    def options_for(self, r, col):
        return self.props.options_for(self.idx[r], self.props.col_at(self.idx[r], 1))

    def raw_text(self, r, ci):
        return self.props.raw_text(self.idx[r], 1)

    def cell_text(self, r, key):
        if key == "label":
            return self._row(r)[1]
        if key == "value":
            return self.props.cell_text(self.idx[r], "value")
        if key == "kf":
            return self._kf_mark(r)
        return ""

    def cell_check(self, r, key):
        if key != "value":
            return None
        return self.props.cell_check(self.idx[r], "value")

    def set_check(self, r, key, v):
        self.props.set_check(self.idx[r], "value", v)
        QTimer.singleShot(0, self.panel.refresh_values)

    def set_value(self, r, key, text):
        ok = self.props.set_value(self.idx[r], "value", text)
        return ok is not False

    def decorate(self, r, items):
        items["label"].setForeground(QBrush(QColor(theme.C["text2"])))
        it = items.get("kf")
        if it is not None:
            it.setTextAlignment(Qt.AlignCenter)
            it.setForeground(QBrush(QColor(theme.C["gold"] if it.text() == "◆" else theme.C["text3"])))
            it.setToolTip("在播放位置記一個關鍵影格（位置、大小、旋轉、透明、亮度…一起記）" if it.text() else "")
        try:
            self.props.decorate(self.idx[r], {"label": QTableItemProxy(), "value": items.get("value") or QTableItemProxy()})
        except Exception:
            pass

    def refresh(self):
        super().refresh()
        n = len(self.idx)
        for r in range(n):
            num = self._is_num(r)
            want = not num
            if want and r not in self._spans:
                self.setSpan(r, 1, 1, 2)
                self._spans.add(r)
            elif not want and r in self._spans:
                self.setSpan(r, 1, 1, 1)
                self._spans.discard(r)
            if num:
                self._slider(r)
        self.setFixedHeight(max(1, n) * 40 + 2)

    def _range(self, r):
        row = self._row(r)
        spec = row[3]
        lo, hi = SLIDER.get(row[0], (spec["lo"], spec["hi"]))
        return lo, hi, spec

    def _slider(self, r):
        lo, hi, spec = self._range(r)
        s = self.sliders.get(r)
        if s is None:
            s = NoWheelSlider(Qt.Horizontal)
            s.setRange(0, 1000)
            s.setFocusPolicy(Qt.NoFocus)
            s.setStyleSheet("QSlider { background: transparent; margin: 0 6px; }")
            s.sliderMoved.connect(lambda v, r=r: self._drag(r, v))
            s.sliderReleased.connect(lambda r=r: self._release(r))
            self.setCellWidget(r, 1, s)
            self.sliders[r] = s
        key = self._row(r)[0]
        t = self.props.targets[0] if self.props.targets else None
        v = (getattr(t, key, 0) or 0) * spec["scale"] if t is not None else 0
        if not s.isSliderDown():
            s.blockSignals(True)
            s.setValue(int(round((min(hi, max(lo, v)) - lo) / max(1e-9, hi - lo) * 1000)))
            s.blockSignals(False)

    def _drag(self, r, v):
        lo, hi, spec = self._range(r)
        key = self._row(r)[0]
        dv = lo + (hi - lo) * v / 1000.0
        dv = round(dv, spec["dec"]) if spec["dec"] else round(dv)
        app = self.panel.app
        if not getattr(self, "_dragging", False):
            self._dragging = True
            app.checkpoint()
        for t in self.props.targets:
            if hasattr(t, key):
                setattr(t, key, type(getattr(t, key))(dv / spec["scale"]) if not isinstance(getattr(t, key), bool) else dv)
        it = self.item(r, 2)
        if it is not None:
            self._loading = True
            it.setText(f"{dv:,.{spec['dec']}f}{spec['unit']}")
            self._loading = False
        app.live_update()

    def _release(self, r):
        if getattr(self, "_dragging", False):
            self._dragging = False
            self.panel.app.after_edit(audio=self._row(r)[0] in ("volume", "speed", "fade_in", "fade_out"),
                                      refresh_props=False)

    def _kf_mark(self, r):
        key = self._row(r)[0]
        if key not in KF_KEYS:
            return ""
        c = self.props.targets[0] if self.props.targets else None
        if c is None or not getattr(c, "is_visual", lambda: False)():
            return ""
        lt = self.panel.app.playhead - c.start
        on = any(abs(k["t"] - lt) <= 0.05 and key in k for k in (c.keyframes or []))
        return "◆" if on else "◇"

    def _clicked(self, r, ci):
        if ci == 3 and r < len(self.idx) and self._kf_mark(r):
            self.panel.app.add_keyframe()

    def wheelEvent(self, e):
        e.ignore()               # 讓外面的捲動區捲動（這個表本身沒有捲軸）

    def move_next(self, step: int):
        r, ci = self.currentRow(), self.currentColumn()
        total = self.rowCount()
        for _ in range(total * len(self.cols) + 1):
            ci += step
            if ci >= len(self.cols):
                ci, r = 0, r + 1
            elif ci < 0:
                ci, r = len(self.cols) - 1, r - 1
            if r < 0 or r >= total:
                self.panel.jump_from(self, step)
                return
            it = self.item(r, ci)
            if it and it.flags() & Qt.ItemIsEditable and (ci != 2 or self._is_num(r)):
                self.setCurrentCell(r, ci)
                if self.state() != QAbstractItemView.EditingState:
                    self.edit(self.currentIndex())
                return

    def start_first(self, last=False):
        rows = range(len(self.idx) - 1, -1, -1) if last else range(len(self.idx))
        for r in rows:
            ci = 2 if self._is_num(r) else 1
            it = self.item(r, ci)
            if it and it.flags() & Qt.ItemIsEditable:
                self.setFocus()
                self.setCurrentCell(r, ci)
                self.edit(self.currentIndex())
                return True
        return False


class QTableItemProxy:
    """props.decorate 會改字色、圖示；在小表裡只取需要的（顏色格的色塊圖示會照樣設上去）。"""

    def __getattr__(self, name):
        return lambda *a, **k: None


# ---------------------------------------------------------------- 區塊
class Section(QFrame):
    toggled = Signal()

    def __init__(self, panel, sec, idx):
        super().__init__()
        self.setObjectName("propsec")
        self.panel, self.sec, self.title = panel, sec, sec[0]
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 4)
        v.setSpacing(0)
        self.head = QPushButton()
        self.head.setObjectName("sechead")
        self.head.setCursor(Qt.PointingHandCursor)
        self.head.clicked.connect(self.flip)
        hl = QHBoxLayout(self.head)
        hl.setContentsMargins(8, 0, 8, 0)
        hl.setSpacing(8)
        self.arrow = QLabel()
        self.arrow.setFixedWidth(18)
        self.arrow.setAttribute(Qt.WA_TransparentForMouseEvents)
        hl.addWidget(self.arrow)
        self.check = None
        if sec[2] is not None:
            self.check = QCheckBox()
            self.check.setToolTip("勾＝打開這一區；取消勾＝這一區回到預設（關掉）")
            self.check.clicked.connect(lambda on: panel.toggle_section(self, on))
            hl.addWidget(self.check)
        self.lab = QLabel(sec[0])
        self.lab.setObjectName("sectitle")
        self.lab.setAttribute(Qt.WA_TransparentForMouseEvents)
        hl.addWidget(self.lab, 1)
        v.addWidget(self.head)
        self.table = SecTable(panel, idx)
        v.addWidget(self.table)
        self.opened = panel.is_open(sec[0])
        self._apply_open()

    def flip(self):
        self.opened = not self.opened
        self.panel.set_open(self.title, self.opened)
        self._apply_open()

    def _apply_open(self):
        self.arrow.setText("▼" if self.opened else "▶")
        self.table.setVisible(self.opened)

    def refresh(self):
        if self.check is not None:
            self.check.blockSignals(True)
            self.check.setChecked(section_on(self.panel.app.props.targets, self.sec))
            self.check.blockSignals(False)
        self.table.refresh()


# ---------------------------------------------------------------- 整個分區畫面
class SectionPanel(QScrollArea):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.inner = QWidget()
        self.lay = QVBoxLayout(self.inner)
        self.lay.setContentsMargins(0, 0, 4, 0)
        self.lay.setSpacing(6)
        self.setWidget(self.inner)
        self.sections: list[Section] = []
        self.extra: list = []
        self._sig = None
        self._first_two: list = []
        self._saved: dict = {}       # 取消勾之前的值（再勾回來還原）：(片段 id, 區塊) → {欄位: 值}
        try:
            self._open = json.loads(QSettings("ArchieKUO", "影音工坊").value("props_open", "{}") or "{}")
        except Exception:
            self._open = {}

    # ---- 收起 / 打開（記住）
    def is_open(self, title):
        if title in self._open:
            return bool(self._open[title])
        return self._first_two.__contains__(title)

    def set_open(self, title, on):
        self._open[title] = bool(on)
        try:
            QSettings("ArchieKUO", "影音工坊").setValue("props_open", json.dumps(self._open, ensure_ascii=False))
        except Exception:
            pass

    # ---- 建立
    def load(self, secs: list, extra_buttons: list | None = None):
        props = self.app.props
        keys = [r[0] for r in props.rows]
        plan = []
        for sec in secs:
            idx = []
            for k in sec[1]:
                if k.endswith("*"):
                    idx += [i for i, kk in enumerate(keys) if str(kk).startswith(k[:-1])]
                elif k in keys:
                    idx.append(keys.index(k))
            if idx:
                plan.append((sec, idx))
        sig = (props.kind, tuple(keys), tuple((s[0], tuple(i)) for s, i in plan), tuple(b[0] for b in extra_buttons or []))
        if sig == self._sig:
            self.refresh_values()
            return
        self._sig = sig
        for w in self.sections + self.extra:
            w.hide()
            w.deleteLater()
        self.sections, self.extra = [], []
        while self.lay.count():
            self.lay.takeAt(0)
        self._first_two = [s[0] for s, _ in plan[:2]]
        for sec, idx in plan:
            w = Section(self, sec, idx)
            self.sections.append(w)
            self.lay.addWidget(w)
            w.refresh()
        for text, fn, tip in extra_buttons or []:
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            self.extra.append(b)
            self.lay.addWidget(b)
        self.lay.addStretch(1)

    def refresh_values(self):
        if not self._sig or self._sig[1] != tuple(r[0] for r in self.app.props.rows):
            return                       # 屬性表已經換成別的東西：等 load 重建
        for s in self.sections:
            try:
                s.refresh()
            except RuntimeError:
                pass

    def clear(self):
        self._sig = None

    # ---- Enter 跳到下一區
    def jump_from(self, table, step):
        opened = [s for s in self.sections if s.opened]
        tabs = [s.table for s in opened]
        if table not in tabs:
            return
        i = tabs.index(table) + (1 if step > 0 else -1)
        while 0 <= i < len(tabs):
            if tabs[i].start_first(last=step < 0):
                self.ensureWidgetVisible(tabs[i])
                return
            i += 1 if step > 0 else -1

    def focus_key(self, key) -> bool:
        props = self.app.props
        for s in self.sections:
            for r, i in enumerate(s.table.idx):
                if props.rows[i][0] == key:
                    if not s.opened:
                        s.flip()
                    t = s.table
                    ci = 2 if t._is_num(r) else 1
                    t.setFocus()
                    t.setCurrentCell(r, ci)
                    t.edit(t.currentIndex())
                    QTimer.singleShot(0, lambda: self.ensureWidgetVisible(t))
                    return True
        return False

    # ---- 區塊前面的勾
    def toggle_section(self, sec_w: Section, on: bool):
        app = self.app
        targets = [t for t in app.props.targets if isinstance(t, Clip)]
        if not targets:
            return
        title, keys, tog = sec_w.sec
        keys = [k for k in keys if not k.endswith("*")]
        app.checkpoint()
        if not on:
            for t in targets:
                self._saved[(t.id, title)] = {k: getattr(t, k) for k in keys if hasattr(t, k)}
                if tog == "def":
                    for k in keys:
                        if hasattr(t, k):
                            setattr(t, k, default_of(k))
                else:
                    setattr(t, tog[0], tog[1])
        else:
            restored = False
            for t in targets:
                old = self._saved.pop((t.id, title), None)
                if old and (tog == "def" or old.get(tog[0], tog[1]) not in (tog[1], "", None)):
                    for k, v in old.items():
                        setattr(t, k, v)
                    restored = True
                elif tog != "def":
                    if tog[0] == "trans":
                        app.new_trans(t, _ON_VALUE.get("trans", "淡入淡出"))
                    else:
                        setattr(t, tog[0], _ON_VALUE.get(tog[0], True))
                    restored = True
            if not restored:
                app.cancel_checkpoint()
                app.say(f"改一下「{title}」下面的數值，這一區就會打開", "warn")
                sec_w.refresh()
                return
            if not sec_w.opened:
                sec_w.flip()
        app.after_edit(audio=title.startswith("聲音") or title.startswith("變調"), refresh_props=False)
        app.say(f"「{title}」{'打開' if on else '關掉（回到預設）'}", "ok")


# 勾起來時（之前沒有值）用的預設
_ON_VALUE = {"deflicker": True, "eq": "人聲清晰", "motion": "慢慢放大", "trans": "淡入淡出", "mask": "圓形", "effect": "柔光", "filter": "電影感",
             "sig": "", "scene": "", "photo3d": "", "person_fx": "", "chroma": True, "bg_remove": True, "mosaic": True,
             "box": True}


def _fix_on_values():
    """_ON_VALUE 裡的名稱要在清單裡（不然用清單第一個不是「無」的）。"""
    from . import fx
    from .ai3d import PHOTO3D, PERSON_FX
    from .signature import NAMES as SIGS
    from .scenes import NAMES as SCN
    lists = {"motion": fx.MOTIONS, "trans": fx.TRANSITIONS, "mask": fx.MASKS, "effect": fx.EFFECTS,
             "filter": list(fx.FILTERS), "sig": SIGS, "scene": SCN, "photo3d": PHOTO3D, "person_fx": PERSON_FX}
    for k, lst in lists.items():
        lst = list(lst)
        if _ON_VALUE.get(k) not in lst:
            _ON_VALUE[k] = next((x for x in lst if x not in ("無", "")), "無")


try:
    _fix_on_values()
except Exception:
    pass


# ---------------------------------------------------------------- 上面的大分頁 / 小分頁
class PropNav(QWidget):
    """大分頁（照片／調色／動畫／AI…）＋小分頁（基本／遮罩／修飾…）。changed(頁種類, 區塊)。"""
    changed = Signal()

    def __init__(self, app):
        super().__init__()
        self.app = app
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.big = QHBoxLayout()
        self.big.setSpacing(2)
        self.sub = QHBoxLayout()
        self.sub.setSpacing(6)
        bw, sw = QFrame(), QWidget()
        bw.setObjectName("bigtabs")
        bw.setLayout(self.big)
        sw.setLayout(self.sub)
        self.big.setContentsMargins(4, 0, 4, 0)
        self.sub.setContentsMargins(0, 0, 0, 0)
        v.addWidget(bw)
        v.addWidget(sw)
        self.sub_w = sw
        self.layout_ = []
        self.kind = ""
        self.tab = ""
        self.subtab = {}             # 每個大分頁記住上次的小分頁
        self.bg = QButtonGroup(self)
        self.sg = QButtonGroup(self)
        self.big_btns, self.sub_btns = [], []

    def load(self, kind: str) -> bool:
        lay = LAYOUT.get(kind)
        if not lay:
            self.hide()
            self.kind = ""
            return False
        self.show()
        if kind != self.kind:
            self.kind = kind
            self.layout_ = lay
            for b in self.big_btns:
                self.bg.removeButton(b)
                b.hide()
                b.deleteLater()
            self.big_btns = []
            while self.big.count():
                self.big.takeAt(0)
            for name, _subs in lay:
                b = QPushButton(name)
                b.setObjectName("bigtab")
                b.setCheckable(True)
                b.setCursor(Qt.PointingHandCursor)
                b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                b.clicked.connect(lambda _=False, n=name: self.pick(n))
                self.bg.addButton(b)
                self.big.addWidget(b)
                b.show()
                self.big_btns.append(b)
            if self.tab not in [n for n, _ in lay]:
                self.tab = lay[0][0]
        self._mark()
        return True

    def tabs(self):
        return [n for n, _ in self.layout_]

    def subs(self):
        return dict(self.layout_).get(self.tab, {})

    def current(self):
        subs = self.subs()
        sname = self.subtab.get(self.tab)
        if sname not in subs:
            sname = next(iter(subs))
        return sname, subs[sname]

    def pick(self, name, sub=None):
        if name not in self.tabs():
            return
        self.tab = name
        if sub is not None:
            self.subtab[name] = sub
        self._mark()
        self.changed.emit()

    def pick_sub(self, sname):
        self.subtab[self.tab] = sname
        self._mark()
        self.changed.emit()

    def select_page(self, ptype: str) -> bool:
        """外面直接切到某種頁（調色面板、變速、關鍵影格…）：分頁跟著亮（不發 changed）。"""
        for name, subs in self.layout_:
            for sname, (pt, _secs) in subs.items():
                if pt == ptype:
                    self.tab = name
                    self.subtab[name] = sname
                    self._mark()
                    return True
        return False

    def find_key(self, key: str):
        for name, subs in self.layout_:
            for sname, (pt, secs) in subs.items():
                if pt == "sec" and any(key in sec[1] for sec in secs):
                    return name, sname
        return None

    def _mark(self):
        for b in self.big_btns:
            b.setChecked(b.text() == self.tab)
        for b in self.sub_btns:
            self.sg.removeButton(b)
            b.hide()
            b.deleteLater()
        self.sub_btns = []
        while self.sub.count():
            self.sub.takeAt(0)
        subs = self.subs()
        cur, _ = self.current() if subs else ("", None)
        if len(subs) > 1:
            for sname in subs:
                b = QPushButton(sname)
                b.setObjectName("subtab")
                b.setCheckable(True)
                b.setChecked(sname == cur)
                b.setCursor(Qt.PointingHandCursor)
                b.clicked.connect(lambda _=False, n=sname: self.pick_sub(n))
                self.sg.addButton(b)
                self.sub.addWidget(b)
                b.show()
                self.sub_btns.append(b)
            self.sub.addStretch(1)
        self.sub_w.setVisible(len(subs) > 1)


def ai_page(app):
    """AI 分頁：照片小幫手的按鈕（跟左邊「AI」頁同一組，按下去對選取的片段做）。"""
    from .library import HELPERS, HelperButton, HelperGrid
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 0, 4, 0)
    v.setSpacing(8)
    note = QLabel("對選取的片段做（再按一次＝拿掉）。")
    note.setObjectName("muted")
    note.setWordWrap(True)
    v.addWidget(note)
    w.buttons = []
    for title, items in HELPERS[:2]:
        lab = QLabel(title)
        lab.setObjectName("h3")
        v.addWidget(lab)
        bs = []
        for name, key, meth, tip in items:
            fn = getattr(app, meth, None)
            b = HelperButton(name, key, fn, tip)
            bs.append(b)
            w.buttons.append(b)
        v.addWidget(HelperGrid(bs))
    v.addStretch(1)
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sa.setWidget(w)
    sa.inner = w
    return sa
