"""示範動畫：左邊每一格縮圖、和點一下後中間播放的示範，都用真正的合成引擎算，
所以看到的效果就是輸出出來的效果。

render(kind, name, W, H, frac) → RGB 畫面（frac 0~1 是示範的進度）
kind：trans 轉場、filter 濾鏡、effect 特效、motion 動態、anim_in / anim_out 進出場、
      style 文字樣式、text_in / text_out / text_loop 文字動畫、sticker 貼圖、card 字卡、
      element 元素、template 風格範本、quick 一鍵成片
"""
from __future__ import annotations

import os
import threading
from collections import OrderedDict

import cv2
import numpy as np

from .model import Clip, Project

_lock = threading.Lock()
_SAMPLES: list[str] = []

KIND_NAMES = {"media": "素材", "trans": "轉場", "filter": "濾鏡", "effect": "特效", "motion": "動態", "anim_in": "進場動畫",
              "anim_out": "出場動畫", "style": "文字樣式", "text_in": "文字進場", "text_out": "文字出場",
              "text_loop": "文字循環", "sticker": "貼圖", "card": "字卡", "element": "元素",
              "template": "風格範本", "quick": "一鍵成片"}


# ---------------------------------------------------------------- 示範用照片（程式畫，不用外部檔案）
def _sky(h, w, top, bottom):
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    return np.repeat(np.array(top, np.float32) * (1 - y) + np.array(bottom, np.float32) * y, w, axis=1)


def _ridge(img, base, amp, color, seed, freq=3.0):
    h, w = img.shape[:2]
    rng = np.random.default_rng(seed)
    x = np.linspace(0, 1, w)
    y = base * h + amp * h * (np.sin(x * freq * np.pi + rng.uniform(0, 6)) * 0.6
                               + np.sin(x * freq * 2.7 * np.pi + rng.uniform(0, 6)) * 0.3
                               + np.sin(x * freq * 7.1 * np.pi + rng.uniform(0, 6)) * 0.1)
    yy = np.arange(h)[:, None]
    m = yy >= y[None, :]
    img[m] = color
    return img


def _scene(i, W=1280, H=720):
    if i == 0:      # 夕陽山景 + 湖面
        img = _sky(H, W, (60, 70, 140), (250, 160, 90))
        cv2.circle(img, (int(W * 0.68), int(H * 0.46)), int(H * 0.09), (255, 225, 160), -1, cv2.LINE_AA)
        glow = np.zeros_like(img)
        cv2.circle(glow, (int(W * 0.68), int(H * 0.46)), int(H * 0.22), (255, 170, 90), -1, cv2.LINE_AA)
        img = np.clip(img + cv2.GaussianBlur(glow, (0, 0), H * 0.08) * 0.45, 0, 255)
        img = _ridge(img, 0.50, 0.08, (110, 80, 120), 1)
        img = _ridge(img, 0.56, 0.06, (70, 50, 90), 2, 4)
        lake = img[:int(H * 0.62)][::-1][:H - int(H * 0.62)] * 0.6 + np.array((20, 30, 60)) * 0.4
        img[int(H * 0.62):] = lake[:H - int(H * 0.62)]
        for k in range(14):
            y = int(H * 0.64 + k * H * 0.025)
            cv2.line(img, (int(W * 0.6), y), (int(W * 0.76), y), (255, 200, 140), 1, cv2.LINE_AA)
    elif i == 1:    # 藍天海邊
        img = _sky(H, W, (70, 140, 230), (190, 225, 250))
        rng = np.random.default_rng(5)
        for _ in range(6):
            cx, cy = rng.integers(0, W), rng.integers(int(H * 0.05), int(H * 0.35))
            for k in range(5):
                cv2.ellipse(img, (int(cx + k * 38), int(cy + rng.integers(-12, 12))), (60, 26), 0, 0, 360,
                            (250, 250, 252), -1, cv2.LINE_AA)
        img[int(H * 0.52):] = _sky(H - int(H * 0.52), W, (30, 120, 170), (40, 160, 190))
        img[int(H * 0.74):] = _sky(H - int(H * 0.74), W, (235, 210, 160), (220, 190, 140))
        for k in range(5):
            y = int(H * (0.56 + k * 0.035))
            cv2.line(img, (0, y), (W, y + 6), (200, 235, 245), 2, cv2.LINE_AA)
        cv2.circle(img, (int(W * 0.15), int(H * 0.16)), int(H * 0.06), (255, 250, 220), -1, cv2.LINE_AA)
    else:           # 夜晚城市
        img = _sky(H, W, (12, 16, 45), (60, 40, 90))
        rng = np.random.default_rng(9)
        for _ in range(140):
            cv2.circle(img, (int(rng.integers(0, W)), int(rng.integers(0, H * 0.5))), 1, (230, 230, 255), -1)
        x = 0
        while x < W:
            bw, bh = int(rng.integers(50, 120)), int(rng.integers(int(H * 0.25), int(H * 0.7)))
            col = (int(rng.integers(25, 45)), int(rng.integers(25, 45)), int(rng.integers(50, 75)))
            cv2.rectangle(img, (x, H - bh), (x + bw, H), col, -1)
            for wy in range(H - bh + 10, H - 10, 18):
                for wx in range(x + 8, x + bw - 8, 16):
                    if rng.random() < 0.45:
                        cv2.rectangle(img, (wx, wy), (wx + 7, wy + 9), (255, 210, 120), -1)
            x += bw + int(rng.integers(2, 10))
        cv2.circle(img, (int(W * 0.82), int(H * 0.18)), int(H * 0.07), (250, 245, 210), -1, cv2.LINE_AA)
    return np.clip(img, 0, 255).astype(np.uint8)


def samples() -> list[str]:
    """三張示範照片（第一次用時畫好存起來）。"""
    global _SAMPLES
    with _lock:
        if _SAMPLES and all(os.path.exists(p) for p in _SAMPLES):
            return _SAMPLES
        from .proxy import cache_dir
        d = os.path.join(cache_dir(), "demo_v1")
        os.makedirs(d, exist_ok=True)
        out = []
        for i in range(3):
            p = os.path.join(d, f"scene{i}.jpg")
            if not os.path.exists(p):
                img = _scene(i)
                cv2.imwrite(p, cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 90])
            out.append(p)
        _SAMPLES = out
        return out


# ---------------------------------------------------------------- 每一種示範的小專案
def _proj():
    p = Project.new("16:9")
    p.name = "示範"
    return p


def _track(p, kind, name=None):
    for t in p.tracks:
        if t.kind == kind and (name is None or t.name == name):
            return t
    return p.add_track(kind)


def _photo(p, path, start, dur, **kw):
    v = p.main_track()
    c = Clip("photo", v.id, start, dur, path, name=os.path.basename(path), **kw)
    p.clips.append(c)
    return c


def build(kind: str, name: str):
    """回傳 (專案, 示範開始秒, 示範結束秒)。"""
    s = samples()
    p = _proj()
    if kind == "media":
        from mvmaker.media import probe
        ext = os.path.splitext(name)[1].lower()
        from mvmaker.core import VIDEO_EXT
        if ext in VIDEO_EXT:
            d = probe(name)["duration"] or 5.0
            span = min(d, 8.0)
            p.clips.append(Clip("video", p.main_track().id, 0, span, name, name=os.path.basename(name), src_len=d))
            return p, 0.0, span
        _photo(p, name, 0, 3.0)
        return p, 0.0, 3.0
    if kind == "trans":
        _photo(p, s[0], 0, 2.4)
        _photo(p, s[1], 2.4, 2.4, trans=name, trans_dur=1.2)
        return p, 1.6, 4.4
    if kind == "filter":
        _photo(p, s[0], 0, 3.0, filter=name, filter_amount=1.0)
        return p, 0.0, 3.0
    if kind == "effect":
        _photo(p, s[0], 0, 3.0, effect=name)
        return p, 0.0, 3.0
    if kind == "motion":
        _photo(p, s[1], 0, 3.0, motion=name)
        return p, 0.0, 3.0
    if kind in ("anim_in", "anim_out"):
        _photo(p, s[2], 0, 3.0)
        v2 = p.add_track("video")
        c = Clip("photo", v2.id, 0.3, 2.4, s[1], scale=0.55, **{kind: name})
        p.clips.append(c)
        return p, 0.0, 3.0
    if kind in ("style", "text_in", "text_out", "text_loop"):
        from .text import TEXT_STYLES
        _photo(p, s[0], 0, 3.4)
        tx = _track(p, "text")
        c = Clip("text", tx.id, 0.2, 3.0, text="影音工坊" if kind != "style" else "文字樣式", font_size=230)
        st = TEXT_STYLES.get(name if kind == "style" else "金色質感", {})
        for k, v in st.items():
            if hasattr(c, k):
                setattr(c, k, v)
        if kind == "style":
            c.text_in = "淡入"
        else:
            setattr(c, kind, name)
            if kind == "text_out":
                c.text_in = "無"
        p.clips.append(c)
        return p, 0.0, 3.4
    if kind == "sticker":
        from .stickers import sticker_path
        _photo(p, s[1], 0, 3.0)
        v2 = p.add_track("video")
        p.clips.append(Clip("photo", v2.id, 0.1, 2.8, sticker_path(name), scale=0.45, fit="完整顯示",
                            anim_in="彈出", anim_out="淡出"))
        return p, 0.0, 3.0
    if kind == "card":
        from . import cards
        d = cards.default_dur(name)
        if cards.needs_canvas(name) if hasattr(cards, "needs_canvas") else False:
            _photo(p, s[0], 0, d)
        else:
            _photo(p, s[0], 0, d)
        tx = _track(p, "text")
        p.clips.append(Clip("card", tx.id, 0, d, card=name, text=cards.sample_text(name), name=name))
        return p, 0.0, d
    if kind == "element":
        from . import elements
        bg = elements.is_background(name)
        if not bg:
            _photo(p, s[2], 0, 3.0)
            v2 = p.add_track("video")
            p.clips.append(Clip("element", v2.id, 0, 3.0, elem=name, name=name))
        else:
            p.clips.append(Clip("element", p.main_track().id, 0, 3.0, elem=name, name=name))
        return p, 0.0, 3.0
    if kind == "template":
        from .templates import apply_template
        for i in range(3):
            _photo(p, s[i], i * 2.6, 2.6)
        tx = _track(p, "text")
        p.clips.append(Clip("text", tx.id, 3.0, 2.2, text="我們的故事", font_size=90))
        apply_template(p, name, "我們的故事")
        end = max(c.end for c in p.clips)
        outro = [c.start for c in p.clips if c.auto == "範本" and c.kind == "card" and c.start > 0.5]
        # 示範重點放在風格本身：片尾名單只看開頭一點
        return p, 0.0, min(end, (min(outro) + 2.0) if outro else end)
    if kind == "quick":
        from .templates import build_quick
        build_quick(p, name, list(s) + list(s[:2]), None, "我們的故事",
                    beats=[i * 0.5 for i in range(200)], durations={})
        return p, 0.0, p.duration()
    raise KeyError(kind)


# ---------------------------------------------------------------- 算畫面
class Renderer:
    """每個執行緒自己用一個（Engine 不能共用）。"""

    def __init__(self, max_items=12):
        self._items: OrderedDict = OrderedDict()   # (kind,name,W,H) -> (engine, t0, t1)
        self.max_items = max_items

    def _get(self, kind, name, W, H):
        from .engine import Engine
        key = (kind, name, W, H)
        it = self._items.get(key)
        if it is None:
            p, t0, t1 = build(kind, name)
            eng = Engine(p, W, H, 30, preview=True)
            it = (eng, t0, t1)
            self._items[key] = it
            while len(self._items) > self.max_items:
                _, old = self._items.popitem(last=False)
                try:
                    old[0].close()
                except Exception:
                    pass
        else:
            self._items.move_to_end(key)
        return it

    def duration(self, kind, name):
        p, t0, t1 = build(kind, name) if kind == "media" else (None, None, None)
        if p is not None:
            return t1 - t0
        key = next((k for k in self._items if k[0] == kind and k[1] == name), None)
        if key:
            _, t0, t1 = self._items[key]
            return t1 - t0
        p, t0, t1 = build(kind, name)
        return t1 - t0

    def frame(self, kind, name, W, H, frac) -> np.ndarray:
        if kind == "filter":
            # 濾鏡：金線從左掃到右，左邊是套用後、右邊是原圖，一眼看出差別
            eng, t0, t1 = self._get(kind, name, W, H)
            after = eng.frame(1.0)
            before = _plain(W, H)
            f = 0.5 - 0.42 * np.cos(frac * 2 * np.pi)
            x = int(W * f)
            out = before.copy()
            out[:, :x] = after[:, :x]
            cv2.line(out, (x, 0), (x, H), (232, 184, 74), max(1, W // 160), cv2.LINE_AA)
            return out
        eng, t0, t1 = self._get(kind, name, W, H)
        return eng.frame(t0 + (t1 - t0) * min(0.999, max(0.0, frac)))

    def close(self):
        for eng, _, _ in self._items.values():
            try:
                eng.close()
            except Exception:
                pass
        self._items.clear()


_plain_cache: dict = {}


def _plain(W, H):
    k = (W, H)
    if k not in _plain_cache:
        from .engine import load_picture
        from mvmaker.media import fit_cover
        img = load_picture(samples()[0], max(W, H) * 2)[:, :, :3]
        _plain_cache[k] = fit_cover(np.ascontiguousarray(img), W, H)
    return _plain_cache[k]
