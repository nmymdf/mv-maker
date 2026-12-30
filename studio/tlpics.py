"""v5.6（F155）時間軸上的圖：能畫出樣子的都畫真正的樣子。

文字、字卡、貼圖 → 一張去背的圖；元素、效果、濾鏡、範本場景、動態 → 一格一格的畫面；轉場 → 前後兩段正在換的樣子。
全部用真正的引擎（Engine）算，在背景慢慢補（播放、拖曳、匯出時先停），算過的記住，內容改了才重算。
"""
from __future__ import annotations

import copy
import dataclasses
import os
import threading
from collections import OrderedDict

import cv2
import numpy as np
from PySide6.QtCore import QThread, Signal

from .jobs import np_qimage
from .model import Clip, Project, Track

SHORT = 144                 # 一格算多大（短邊）
KEEP = 700                  # 最多記住幾張
NAVY = (24, 27, 42)         # 去背圖後面的底色
PAPER = (226, 222, 212)     # 字很暗（黑字）時換淺色底

_SKIP = {"id", "track", "start", "name", "linked", "group", "color_label", "volume", "mute", "fade_in", "fade_out",
         "pitch", "denoise", "denoise_ai", "voice", "eq", "vol_points", "trans", "trans_dur", "trans_at", "auto",
         "matte", "words", "blend"}
_GEO = {"x", "y", "scale", "rotation", "opacity", "keyframes", "anim_in", "anim_out", "text_in", "text_out", "text_loop",
        "motion", "motion_amount", "motion_blur", "dur", "part", "joint_in", "joint_out"}
_DEF = {f.name: (f.default if f.default is not dataclasses.MISSING else f.default_factory())
        for f in dataclasses.fields(Clip) if f.default is not dataclasses.MISSING or f.default_factory is not dataclasses.MISSING}
_FIELDS = [f.name for f in dataclasses.fields(Clip)]
# 照片、影片用了這些就要用引擎算（不然用原本的縮圖比較快）
_LOOK = ("filter", "brightness", "contrast", "saturation", "temperature", "tint", "highlights", "shadows", "vignette",
         "effect", "lut", "curves", "hsl", "wheels", "match", "mosaic", "mask", "flip_h", "flip_v", "rotation", "motion",
         "keyframes", "crop_l", "crop_t", "crop_r", "crop_b", "chroma")


def is_sticker(c: Clip) -> bool:
    return c.kind == "photo" and os.path.basename(os.path.dirname(c.path or "")).startswith("stickers")


def is_scene(c: Clip) -> bool:
    return c.kind in ("photo", "video") and c.scene not in ("", "無") and bool(c.scene_media or c.path)


def is_solo(c: Clip) -> bool:
    """一張去背的圖放左邊、名字放旁邊。"""
    return c.kind in ("text", "card") or is_sticker(c)


def has_look(c: Clip) -> bool:
    return any(getattr(c, k) != _DEF[k] for k in _LOOK)


def tag_of(c: Clip) -> list:
    """小標籤：[(種類, 名字)]。"""
    if c.kind == "element":
        return [("元素", c.elem or "")]
    if c.kind == "card":
        return [("字卡", c.card or "")]
    if c.kind == "text":
        return [("", c.text_style or "")]
    out = []
    if is_sticker(c):
        return [("", c.name or "貼圖")]
    if is_scene(c):
        out.append(("範本", c.scene))
    for tag, k in (("濾鏡", "filter"), ("效果", "effect"), ("動態", "motion"), ("進場", "anim_in"), ("出場", "anim_out"),
                   ("鏡頭", "sig"), ("3D", "photo3d"), ("人物", "person_fx")):
        v = getattr(c, k)
        if v not in ("", "無", None):
            out.append((tag, v))
    if c.lut:
        out.append(("調色", os.path.splitext(os.path.basename(c.lut))[0]))
    elif c.curves or c.hsl or c.wheels or c.match:
        out.append(("調色", ""))
    return out


def signature(c: Clip) -> int:
    skip = _SKIP | _GEO if is_solo(c) else _SKIP
    return hash(repr([getattr(c, k) for k in _FIELDS if k not in skip]))


# ---------------------------------------------------------------- 背景算圖
def _mini(ratio: str, bg: str, short: int):
    from .model import canvas_size
    p = Project()
    p.ratio, p.bg_color = ratio, bg
    p.tracks = [Track("video", "上"), Track("video", "下")]
    p.clips = []
    return p, canvas_size(ratio, short)


def _calm(c: Clip) -> Clip:
    """算縮圖用的複本：不跑 AI 模型（慢）、影片只取一格。"""
    c.sky = ""
    c.photo3d = c.person_fx = "無"
    c.bg_remove = False
    c.sig = "無"
    c.face_mosaic = "無"
    c.trans = "無"
    c.linked = c.group = ""
    c.matte = "無"
    c.deflicker = False
    return c


def _frozen(c: Clip, lt: float) -> Clip:
    """影片只要這一格（不用開一條讀影片的程式）。"""
    if c.kind == "video" and not is_scene(c) and not c.freeze:
        from .speed import src_offset
        off = src_offset(c, lt) if c.speed_curve else lt * c.speed
        c.src_in = max(0.0, c.src_in + (c.src_span() - off if c.reverse else off))
        if c.src_len:
            c.src_in = min(c.src_in, max(0.0, c.src_len - 0.1))
        c.freeze, c.reverse, c.speed_curve, c.smooth_slow = True, False, [], False
    return c


def _shrink(im, h: int):
    k = h / im.shape[0]
    if k >= 1:
        return np.ascontiguousarray(im)
    return cv2.resize(im, (max(1, int(round(im.shape[1] * k))), h), interpolation=cv2.INTER_AREA)


def job_solo(c: Clip, ratio: str, bg: str, h: int):
    """文字、字卡、貼圖：只留有東西的範圍，背景透明（字很暗時墊淺色底）。"""
    from .engine import Engine
    q, (W, H) = _mini(ratio, bg, 432)
    c = _calm(c)
    for k in _GEO - {"dur"}:
        setattr(c, k, copy.copy(_DEF[k]))
    c.text_in = c.text_out = c.text_loop = "無"
    c.start = 0.0
    c.track = q.tracks[0].id
    q.clips = [c]
    e = Engine(q, W, H, 30, preview=True)
    e.may_ask = False
    try:
        lay = e.clip_layer(c, min(c.dur * 0.5, max(0.0, c.dur - 0.05)))
    finally:
        e.close()
    if lay is None:
        return None
    rgb, a = lay[0], lay[1]
    if a is None:
        a = np.full(rgb.shape[:2], 255, np.uint8)
    m = a > 24
    if m.mean() > 0.9:                     # 整張不透明的字卡：整張縮小
        return np_qimage(_shrink(np.dstack([rgb, a]), h))
    ys, xs = np.flatnonzero(m.any(axis=1)), np.flatnonzero(m.any(axis=0))
    if len(ys) < 3 or len(xs) < 3:
        return None
    pad = 3
    y0, y1, x0, x1 = max(0, ys[0] - pad), ys[-1] + 1 + pad, max(0, xs[0] - pad), xs[-1] + 1 + pad
    im = np.dstack([rgb, a])[y0:y1, x0:x1]
    if c.kind != "photo":
        w = im[:, :, 3].astype(np.float32)
        lum = float((im[:, :, :3].mean(axis=2) * w).sum() / max(1.0, w.sum()))
        if lum < 60:
            back = np.empty_like(im[:, :, :3])
            back[:] = PAPER
            k = (w / 255.0)[:, :, None]
            im = np.dstack([(im[:, :, :3] * k + back * (1 - k)).astype(np.uint8), np.full(w.shape, 255, np.uint8)])
    return np_qimage(_shrink(np.ascontiguousarray(im), h))


def job_element(c: Clip, lt: float, ratio: str, bg: str, h: int):
    from . import elements
    from .model import canvas_size
    W, H = canvas_size(ratio, 288)
    o = elements.render(c.elem, lt, c.dur, W, H, c.accent)
    particle = elements.ELEMENTS.get(c.elem, ("",))[0] == "粒子"
    if particle:                           # 粒子很小：放大中間來看，才看得出是什麼
        o = o[H // 4:H // 4 + H // 2, W // 4:W // 4 + W // 2]
    if o.shape[2] == 4:
        k = np.clip(o[:, :, 3:].astype(np.float32) / 255.0 * (1.5 if particle else 1.15), 0, 1)
        o = (o[:, :, :3] * k + np.float32(NAVY) * (1 - k)).astype(np.uint8)
    return np_qimage(_shrink(np.ascontiguousarray(o), h))


def job_frame(c: Clip, lt: float, under: Clip | None, under_lt: float, ratio: str, bg: str, h: int):
    """照片、影片、範本場景、調整圖層在 lt 秒的樣子。"""
    from .engine import Engine
    q, (W, H) = _mini(ratio, bg, SHORT)
    c = _frozen(_calm(c), lt)
    c.start, c.track = 0.0, q.tracks[0].id
    c.anim_in = c.anim_out = "無"
    q.clips = [c]
    if under is not None:
        u = _frozen(_calm(under), under_lt)
        u.start, u.dur, u.track = 0.0, max(c.dur, 1.0), q.tracks[1].id
        u.anim_in = u.anim_out = u.motion = "無"
        q.clips.append(u)
    e = Engine(q, W, H, 30, preview=True)
    e.may_ask = False
    try:
        return np_qimage(_shrink(e.frame(min(lt, c.dur - 0.02)), h))
    finally:
        e.close()


def job_trans(a: Clip | None, b: Clip, name: str, f: float, ratio: str, bg: str, h: int):
    """轉場做到 f（0~1）時的畫面，用自己的前後兩段。"""
    from .engine import Engine
    q, (W, H) = _mini(ratio, bg, SHORT)
    tid = q.tracks[0].id
    b = _frozen(_calm(b), min(0.3, b.dur * 0.2))
    b.id, b.start, b.dur, b.track, b.trans, b.trans_dur, b.trans_at = "b", 2.0, 2.0, tid, name, 1.0, 0.0
    b.anim_in = b.anim_out = "無"
    b.keyframes = []
    q.clips = [b]
    if a is not None:
        a = _frozen(_calm(a), max(0.0, a.dur - 0.1))
        a.id, a.start, a.dur, a.track, a.keyframes = "a", 0.0, 2.0, tid, []
        a.anim_in = a.anim_out = "無"
        q.clips.append(a)
    e = Engine(q, W, H, 30, preview=True)
    e.may_ask = False
    try:
        return np_qimage(_shrink(e.frame(2.0 + min(0.98, max(0.02, f))), h))
    finally:
        e.close()


class PicWorker(QThread):
    done = Signal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cv = threading.Condition()
        self._todo: OrderedDict = OrderedDict()
        self._stop = False
        self.paused = False

    def add(self, key, fn, args):
        with self._cv:
            self._todo[key] = (fn, args)
            self._todo.move_to_end(key)
            while len(self._todo) > 400:          # 捲過去、已經看不到的就不算了
                k, _ = self._todo.popitem(last=False)
                self.done.emit(k, "drop")
            self._cv.notify()

    def set_paused(self, on: bool):
        with self._cv:
            if self.paused != bool(on):
                self.paused = bool(on)
                self._cv.notify()

    def left(self) -> int:
        with self._cv:
            return len(self._todo)

    def stop(self):
        with self._cv:
            self._stop = True
            self._cv.notify()
        self.wait(4000)

    def run(self):
        try:
            self.setPriority(QThread.LowPriority)
        except Exception:
            pass
        while True:
            with self._cv:
                while (not self._todo or self.paused) and not self._stop:
                    self._cv.wait(0.5)
                if self._stop:
                    return
                key, (fn, args) = self._todo.popitem()      # 最新要的先算
            try:
                r = fn(*args)
            except Exception:
                if os.environ.get("AV_SMOKE"):
                    import traceback
                    traceback.print_exc()
                r = None                                    # 算不出來就用原本的樣子（顏色＋名字）
            self.done.emit(key, r)


class TimelinePics:
    """時間軸用：要圖就給，還沒有就排進背景、先給這一格上一次的圖。"""

    def __init__(self, timeline):
        self.tl = timeline
        self.data: OrderedDict = OrderedDict()
        self.pending: set = set()
        self.last: dict = {}            # 這一格上一次的圖（內容剛改、還在算時先用）
        self._sigs: dict = {}
        self._rev = None
        self.w: PicWorker | None = None
        self.stopped = False
        self.hold = False

    # ---- 共用
    def sig(self, c: Clip) -> int:
        app = self.tl.app
        rev = (id(app.p), getattr(app, "p_rev", 0))
        if rev != self._rev:
            self._rev = rev
            self._sigs = {}
        s = self._sigs.get(c.id)
        if s is None:
            s = self._sigs[c.id] = signature(c)
        return s

    def busy(self) -> bool:
        a = self.tl.app
        return bool(getattr(a, "playing", False) or self.tl.drag)

    def get(self, slot, key, fn, make_args):
        im = self.data.get(key, False)
        if im is not False:
            self.data.move_to_end(key)
            if im is not None:
                self.last[slot] = im
            return im
        if key not in self.pending and not self.busy() and not self.stopped:
            if self.w is None:
                self.w = PicWorker()
                self.w.done.connect(self._done)
                self.w.start()
            self.pending.add(key)
            self.w.add(key, fn, make_args())
        return self.last.get(slot)

    def _done(self, key, res):
        self.pending.discard(key)
        if isinstance(res, str):
            return
        self.data[key] = res
        while len(self.data) > KEEP:
            self.data.popitem(last=False)
        if len(self.last) > KEEP:
            self.last.clear()
        self.tl.viewport().update()

    def idle(self) -> bool:
        return not self.pending

    def set_paused(self, on):
        """匯出等背景工作在跑：先不要算圖，電腦讓給它。"""
        self.hold = bool(on)
        self.sync()

    def sync(self):
        """播放、拖曳、匯出時停一下，停下來再繼續補。"""
        if self.w is not None:
            self.w.set_paused(self.hold or self.busy())

    def stop(self):
        self.stopped = True
        if self.w is not None:
            self.w.stop()
            self.w = None

    def _env(self, h):
        p = self.tl.p
        return p.ratio, p.bg_color, h

    @staticmethod
    def _q(h: float) -> int:
        """圖的高度取固定幾種，拉高度時不會一直重算。"""
        return 72 if h <= 72 else 144

    # ---- 各種圖
    def solo(self, c: Clip, h: float):
        q = self._q(h)
        env = self._env(q)
        return self.get(("s", c.id), ("s", self.sig(c), env), job_solo, lambda: (copy.deepcopy(c),) + env)

    def element(self, c: Clip, f: float, h: float):
        k = min(3, int(f * 4))
        env = self._env(self._q(h))
        return self.get(("e", c.id, k), ("e", self.sig(c), k, env), job_element,
                        lambda: (copy.deepcopy(c), c.dur * (k + 0.5) / 4) + env)

    def frame(self, c: Clip, lt: float, h: float, step: float):
        """照片（有套東西）、影片、範本場景。step = 一格幾秒。"""
        env = self._env(self._q(h))
        moving = is_scene(c) or c.motion != "無" or c.keyframes
        if c.kind == "video" and not is_scene(c):
            step = max(0.5, step)
            k = int(lt / step)
            t = min(c.dur * 0.98, (k + 0.5) * step)
            k = (k, round(step, 2))
        elif moving:
            k = min(11, int(lt / max(0.05, c.dur) * 12))
            t = c.dur * (k + 0.5) / 12
        else:
            k, t = 0, c.dur * 0.5
        return self.get(("f", c.id, k), ("f", self.sig(c), k, env), job_frame,
                        lambda: (copy.deepcopy(c), t, None, 0.0) + env)

    def adjust(self, c: Clip, t: float, h: float):
        """效果、濾鏡：套在它下面那一段的畫面上。"""
        u = self.under(c, t)
        if u is None:
            return None
        env = self._env(self._q(h))
        ut = min(u.dur * 0.98, max(0.0, t - u.start))
        ut = round(ut / 2.0) * 2.0 if u.kind == "video" or is_scene(u) else 0.0
        return self.get(("a", c.id, u.id), ("a", self.sig(c), self.sig(u), ut, env), job_frame,
                        lambda: (copy.deepcopy(c), c.dur * 0.5, copy.deepcopy(u), min(ut, u.dur * 0.98)) + env)

    def under(self, c: Clip, t: float):
        p = self.tl.p
        ids = [x.id for x in p.tracks]
        below = ids[ids.index(c.track) + 1:] if c.track in ids else []
        for tid in below:
            tr = p.track(tid)
            if tr is None or tr.hidden or tr.kind != "video":
                continue
            for o in p.track_clips(tid):
                if o.start <= t < o.end and o.kind in ("photo", "video", "color") and not is_sticker(o):
                    return o
        return None

    def trans(self, a: Clip | None, b: Clip, name: str, k: int, n: int, h: float):
        env = self._env(self._q(h))
        sa = self.sig(a) if a is not None else 0
        return self.get(("x", b.id, name, k, n), ("x", sa, self.sig(b), name, k, n, env), job_trans,
                        lambda: (copy.deepcopy(a), copy.deepcopy(b), name, (k + 1) / (n + 1) if n > 1 else 0.5) + env)
