"""字卡：片頭標題、電影片頭、電影片尾、人名條、地點日期、倒數章節、說明標註、社群提醒、引言。

每張字卡 = 多層動畫（形狀 + 文字 + 光效），依片段的時間畫出整個畫面大小的 RGBA。
文字內容來自片段的 text（一行一個欄位，例如第一行標題、第二行副標）。
"""
from __future__ import annotations

import math
import os
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .fx import hex_rgb

CATS = ["片頭標題", "電影片頭", "電影片尾", "人名條", "地點日期", "倒數章節", "說明標註", "社群提醒", "引言金句", "祝福賀卡", "圖表數據"]
CARDS: dict[str, dict] = {}            # 名稱 → {cat, sample, dur, accent, fn}


def card(cat, sample, dur=4.0, accent="#E8B84A"):
    def deco(fn):
        CARDS[fn.__name__.lstrip("_")] = {"cat": cat, "sample": sample, "dur": dur, "accent": accent, "fn": fn}
        return fn
    return deco


def names(cat=None):
    return [n for n, d in CARDS.items() if cat in (None, "全部", d["cat"])]


# ---------------------------------------------------------------- 字型
_FONT_FILES = {
    "sans": ["msjh.ttc", "NotoSansCJK-Regular.ttc", "NotoSansTC-VF.ttf", "msyh.ttc"],
    "bold": ["msjhbd.ttc", "NotoSansCJK-Bold.ttc", "NotoSansCJK-Black.ttc", "msyhbd.ttc", "msjh.ttc"],
    "serif": ["NotoSerifTC-VF.ttf", "NotoSerifCJK-Bold.ttc", "mingliub.ttc", "mingliu.ttc", "kaiu.ttf", "msjhbd.ttc"],
    "kai": ["kaiu.ttf", "NotoSerifCJK-Regular.ttc", "mingliu.ttc", "msjh.ttc"],
    "latin": ["georgiab.ttf", "timesbd.ttf", "DejaVuSerif-Bold.ttf", "NotoSerifCJK-Bold.ttc", "msjhbd.ttc"],
}
_DIRS = [r"C:\Windows\Fonts", os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Microsoft\Windows\Fonts"),
         "/usr/share/fonts/opentype/noto", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/truetype/noto"]


@lru_cache(maxsize=16)
def font_path(kind: str) -> str:
    # 先用附帶的專業字型
    from . import fonts as F
    pref = {"bold": F.TITLE, "serif": F.CINEMA, "kai": F.HAND, "latin": F.LATIN_CINEMA, "round": F.ROUND,
            "cute": F.CUTE, "marker": F.MARKER, "script": F.LATIN_SCRIPT, "display": F.LATIN_DISPLAY,
            "sans": lambda: F.fp("NotoSansTC[wght].ttf", 500)}.get(kind)
    if pref:
        p = pref()
        if p:
            return p
    for fn in _FONT_FILES.get(kind, _FONT_FILES["sans"]):
        for d in _DIRS:
            p = os.path.join(d, fn)
            if os.path.exists(p):
                return p
    from .text import default_font
    return default_font(kind == "bold")


@lru_cache(maxsize=128)
def _font(kind, size, custom=""):
    from .fonts import exists, truetype
    p = custom if custom and exists(custom) else font_path(kind)
    try:
        return truetype(p, max(6, int(size)))
    except Exception:
        return ImageFont.load_default()


@lru_cache(maxsize=512)
def text_img(text, kind, size, color, spacing=0.0, stroke=0, stroke_col=(0, 0, 0), shadow=0, custom=""):
    """一段文字畫成剛好大小的 RGBA（含陰影）"""
    f = _font(kind, size, custom)
    sw = int(stroke)
    if spacing:
        ws = [f.getlength(ch) for ch in text]
        tw = int(sum(ws) + spacing * size * max(0, len(text) - 1))
    else:
        tw = int(f.getlength(text))
    asc, desc = f.getmetrics()
    th = asc + desc
    pad = sw + 2 + int(shadow * 1.5)
    im = Image.new("RGBA", (max(1, tw + pad * 2), th + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    col = tuple(color) + (255,) if len(color) == 3 else tuple(color)
    scol = tuple(stroke_col) + (255,)

    def draw(dr, fill, ox=0, oy=0):
        if spacing:
            x = pad + ox
            for ch, w in zip(text, ws):
                dr.text((x, pad + oy), ch, font=f, fill=fill, stroke_width=sw, stroke_fill=scol if fill[3] == 255 else fill)
                x += w + spacing * size
        else:
            dr.text((pad + ox, pad + oy), text, font=f, fill=fill, stroke_width=sw, stroke_fill=scol if fill[3] == 255 else fill)

    if shadow:
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
        draw(ImageDraw.Draw(sh), (0, 0, 0, 170), int(shadow * 0.5), int(shadow * 0.7))
        sh = sh.filter(ImageFilter.GaussianBlur(shadow * 0.6))
        im = Image.alpha_composite(sh, im)
        d = ImageDraw.Draw(im)
    draw(d, col)
    return im


# ---------------------------------------------------------------- 畫布
def _ease(p):
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)


def _out_cubic(p):
    p = max(0.0, min(1.0, p))
    return 1 - (1 - p) ** 3


def _back(p):
    p = max(0.0, min(1.0, p))
    c = 1.70158
    return 1 + (c + 1) * (p - 1) ** 3 + c * (p - 1) ** 2


class K:
    def __init__(self, t, dur, W, H, lines, accent, color, custom_font=""):
        self.t, self.dur, self.W, self.H = t, max(0.3, dur), W, H
        self.u = min(W, H) / 1080.0
        self.lines = lines
        self.acc = accent
        self.col = color
        self.font = custom_font
        self.im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        self.wide = W >= H

    def line(self, i, default=""):
        return self.lines[i] if i < len(self.lines) and self.lines[i].strip() else default

    # 動畫進度
    def pin(self, t0=0.0, d=0.6, fn=_ease):
        return fn((self.t - t0) / max(1e-3, d))

    def pout(self, d=0.5):
        """快結束時從 1 降到 0"""
        return _ease((self.dur - self.t) / max(1e-3, d))

    # 圖形（全部是「小圖 + 疊上去」，透明度可以單獨控制）
    def paste(self, img, x, y, alpha=1.0, anchor="mm", scale=1.0, rot=0.0):
        if alpha <= 0.003 or img is None:
            return
        if abs(scale - 1) > 1e-3:
            w, h = max(1, int(img.width * scale)), max(1, int(img.height * scale))
            img = img.resize((w, h), Image.BILINEAR)
        if abs(rot) > 0.01:
            img = img.rotate(rot, Image.BICUBIC, expand=True)
        if alpha < 0.999:
            a = img.getchannel("A").point(lambda v: int(v * alpha))
            img = img.copy()
            img.putalpha(a)
        ax = {"l": 0, "m": 0.5, "r": 1}[anchor[0]]
        ay = {"t": 0, "m": 0.5, "b": 1}[anchor[1]]
        x0, y0 = int(round(x - img.width * ax)), int(round(y - img.height * ay))
        # 裁到畫面內
        cx0, cy0 = max(0, -x0), max(0, -y0)
        cx1, cy1 = min(img.width, self.W - x0), min(img.height, self.H - y0)
        if cx1 <= cx0 or cy1 <= cy0:
            return
        if (cx0, cy0, cx1, cy1) != (0, 0, img.width, img.height):
            img = img.crop((cx0, cy0, cx1, cy1))
        self.im.alpha_composite(img, (x0 + cx0, y0 + cy0))

    def text(self, s, x, y, size, color=None, kind="bold", anchor="mm", alpha=1.0, spacing=0.0, stroke=0,
             stroke_col=(0, 0, 0), shadow=0, scale=1.0, rot=0.0):
        if not s:
            return (0, 0)
        col = tuple(color or self.col)
        img = text_img(s, kind, int(size * self.u), col, round(spacing, 3), int(stroke * self.u), tuple(stroke_col),
                       int(shadow * self.u), self.font if kind in ("bold", "sans") else "")
        self.paste(img, x, y, alpha, anchor, scale, rot)
        return img.size

    def text_size(self, s, size, kind="bold", spacing=0.0):
        img = text_img(s, kind, int(size * self.u), (255, 255, 255), round(spacing, 3), 0, (0, 0, 0), 0,
                       self.font if kind in ("bold", "sans") else "")
        return img.size

    def chars(self, s, x, y, size, color=None, kind="bold", anchor="mm", fn=None, spacing=0.05, shadow=0,
              stroke=0, stroke_col=(0, 0, 0)):
        """逐字畫：fn(i, n) → (dx, dy, alpha, scale[, 顏色])"""
        if not s:
            return
        col = tuple(color or self.col)
        f = _font(kind, int(size * self.u), self.font if kind in ("bold", "sans") else "")
        ws = [f.getlength(ch) for ch in s]
        gap = spacing * size * self.u
        total = sum(ws) + gap * (len(s) - 1)
        ax = {"l": 0, "m": 0.5, "r": 1}[anchor[0]]
        cx = x - total * ax
        for i, (ch, w) in enumerate(zip(s, ws)):
            r_ = fn(i, len(s)) if fn else (0, 0, 1, 1)
            dx, dy, a, sc = r_[:4]
            if ch.strip():
                img = text_img(ch, kind, int(size * self.u), tuple(r_[4]) if len(r_) > 4 else col, 0.0, int(stroke * self.u), tuple(stroke_col),
                               int(shadow * self.u), self.font if kind in ("bold", "sans") else "")
                self.paste(img, cx + w / 2 + dx * self.u, y + dy * self.u, a, "m" + anchor[1], sc)
            cx += w + gap

    def shape(self, draw_fn, x0, y0, x1, y1, alpha=1.0, blur=0):
        """在一塊小圖上畫形狀再疊上去：draw_fn(ImageDraw, w, h)"""
        x0, y0, x1, y1 = int(x0), int(y0), int(math.ceil(x1)), int(math.ceil(y1))
        w, h = x1 - x0, y1 - y0
        if w < 1 or h < 1 or alpha <= 0.003:
            return
        pad = int(blur * 2)
        img = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
        dr = ImageDraw.Draw(img)
        draw_fn(dr, w, h, pad)
        if blur:
            img = img.filter(ImageFilter.GaussianBlur(blur))
        self.paste(img, x0 - pad, y0 - pad, alpha, "lt")

    def rect(self, x0, y0, x1, y1, color, alpha=1.0, radius=0, outline=None, width=0):
        col = tuple(color) + (255,)
        oc = tuple(outline) + (255,) if outline else None
        self.shape(lambda d, w, h, p: d.rounded_rectangle([p, p, p + w - 1, p + h - 1], radius=int(radius),
                                                          fill=col if outline is None or color else None,
                                                          outline=oc, width=int(width)),
                   min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1), alpha)

    def frame(self, x0, y0, x1, y1, color, width, alpha=1.0, radius=0):
        col = tuple(color) + (255,)
        self.shape(lambda d, w, h, p: d.rounded_rectangle([p, p, p + w - 1, p + h - 1], radius=int(radius),
                                                          outline=col, width=max(1, int(width))),
                   min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1), alpha)

    def hline(self, x0, x1, y, color, width, alpha=1.0):
        if x1 < x0:
            x0, x1 = x1, x0
        self.rect(x0, y - width / 2, x1, y + width / 2, color, alpha)

    def vline(self, x, y0, y1, color, width, alpha=1.0):
        if y1 < y0:
            y0, y1 = y1, y0
        self.rect(x - width / 2, y0, x + width / 2, y1, color, alpha)

    def circle(self, x, y, r, color, alpha=1.0, outline=None, width=0):
        col = tuple(color) + (255,) if color else None
        oc = tuple(outline) + (255,) if outline else None
        self.shape(lambda d, w, h, p: d.ellipse([p, p, p + w - 1, p + h - 1], fill=col, outline=oc, width=int(width)),
                   x - r, y - r, x + r, y + r, alpha)

    def poly(self, pts, color, alpha=1.0):
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        x0, y0 = min(xs), min(ys)
        col = tuple(color) + (255,)
        self.shape(lambda d, w, h, p: d.polygon([(px - x0 + p, py - y0 + p) for px, py in pts], fill=col),
                   x0, y0, max(xs) + 1, max(ys) + 1, alpha)

    def sweep(self, x0, y0, x1, y1, p, alpha=0.8):
        """光線掃過一塊區域（斜的亮帶）"""
        if p <= 0 or p >= 1:
            return
        w, h = int(x1 - x0), int(y1 - y0)
        if w < 2 or h < 2:
            return
        xx = np.linspace(0, 1, w, dtype=np.float32)[None, :]
        yy = np.linspace(0, 1, h, dtype=np.float32)[:, None]
        band = np.exp(-(((xx + yy * 0.35) - (p * 1.6 - 0.3)) / 0.06) ** 2)
        a = (band * 255 * alpha).astype(np.uint8)
        img = Image.fromarray(np.dstack([np.full((h, w, 3), 255, np.uint8), a]), "RGBA")
        # 只掃在已經有東西的地方
        base = np.array(self.im.crop((int(x0), int(y0), int(x0) + w, int(y0) + h)))[:, :, 3]
        a2 = np.minimum(a, base)
        img.putalpha(Image.fromarray(a2))
        self.paste(img, x0, y0, 1.0, "lt")

    def letterbox(self, k, ratio=0.12):
        b = int(self.H * ratio * k)
        if b > 0:
            self.rect(0, 0, self.W, b, (0, 0, 0))
            self.rect(0, self.H - b, self.W, self.H, (0, 0, 0))

    def fill(self, color, alpha=1.0):
        self.rect(0, 0, self.W, self.H, color, alpha)

    def gradient_bg(self, c1, c2, alpha=1.0):
        y = np.linspace(0, 1, self.H, dtype=np.float32)[:, None, None]
        g = np.array(c1, np.float32) * (1 - y) + np.array(c2, np.float32) * y
        g = np.repeat(g, self.W, axis=1)
        img = Image.fromarray(np.dstack([g.astype(np.uint8), np.full((self.H, self.W), int(255 * alpha), np.uint8)]), "RGBA")
        self.im.alpha_composite(img)

    def embers(self, n=40, color=(255, 170, 80), alpha=1.0, seed=3):
        rng = np.random.default_rng(seed)
        for i in range(n):
            x = rng.random() * self.W + math.sin(self.t + i) * 20 * self.u
            y = (rng.random() - self.t * (0.04 + rng.random() * 0.05)) % 1.0 * self.H
            k = 0.4 + 0.6 * abs(math.sin(self.t * 2 + i))
            self.circle(x, y, (2 + rng.random() * 3) * self.u, color, alpha * k)

    def out(self) -> np.ndarray:
        return np.asarray(self.im)


def render(name: str, t: float, dur: float, W: int, H: int, text: str = "", accent: str = "", color: str = "",
           font: str = "") -> np.ndarray:
    d = CARDS.get(name)
    if d is None:
        return np.zeros((H, W, 4), np.uint8)
    lines = (text or d["sample"]).split("\n")
    acc = hex_rgb(accent or d["accent"])
    col = hex_rgb(color) if color else (255, 255, 255)
    k = K(t, dur, W, H, lines, acc, col, font)
    d["fn"](k)
    return k.out()


def sample_text(name: str) -> str:
    return CARDS[name]["sample"]


def default_dur(name: str) -> float:
    return CARDS[name]["dur"]


def needs_canvas(name: str) -> bool:
    """這張字卡要先把下面的畫面縮小（例如電影片尾縮小名單）"""
    return CARDS.get(name, {}).get("shrink", False)


def shrink_rect(name, t, dur, W, H):
    """回傳下面畫面要縮到的位置 (x, y, w, h)；None 表示不縮"""
    d = CARDS.get(name)
    if not d or not d.get("shrink"):
        return None
    return d["shrink"](t, dur, W, H)


# ================================================================ 片頭標題
@card("片頭標題", "我們的故事\n2026 夏天")
def _大標題淡入(k):
    a = k.pin(0.2, 1.0) * k.pout(0.6)
    k.text(k.line(0), k.W / 2, k.H * 0.46 - 20 * k.u * (1 - k.pin(0.2, 1.0)), 120, alpha=a, shadow=10)
    k.text(k.line(1), k.W / 2, k.H * 0.58, 48, alpha=k.pin(0.8, 0.8) * k.pout(0.6), kind="sans", spacing=0.3, shadow=6)


@card("片頭標題", "金色年華\nGOLDEN DAYS", accent="#E8B84A")
def _光線掃過金字(k):
    a = k.pin(0, 0.6) * k.pout(0.6)
    gold = (232, 184, 74)
    sz = k.text(k.line(0), k.W / 2, k.H * 0.45, 130, gold, alpha=a, shadow=8, stroke=2, stroke_col=(90, 60, 10))
    k.sweep(k.W / 2 - sz[0] / 2, k.H * 0.45 - sz[1] / 2, k.W / 2 + sz[0] / 2, k.H * 0.45 + sz[1] / 2,
            (k.t - 0.6) / 1.4, 0.9)
    w = sz[0] * 0.5 * k.pin(0.5, 0.8)
    k.hline(k.W / 2 - w, k.W / 2 + w, k.H * 0.56, gold, 3 * k.u, a)
    k.text(k.line(1), k.W / 2, k.H * 0.61, 40, (240, 225, 190), kind="latin", spacing=0.4, alpha=k.pin(1.0, 0.8) * k.pout(0.6))


@card("片頭標題", "城市之光\n一部家庭旅行紀錄")
def _字距收縮標題(k):
    p = k.pin(0, 1.6, _out_cubic)
    a = k.pin(0, 0.8) * k.pout(0.6)
    k.text(k.line(0), k.W / 2, k.H * 0.47, 110, alpha=a, spacing=0.9 - 0.75 * p, shadow=8)
    k.text(k.line(1), k.W / 2, k.H * 0.58, 40, alpha=k.pin(1.0, 0.8) * k.pout(0.6), kind="sans", shadow=6)


@card("片頭標題", "回到此刻\n聽心如初")
def _模糊聚焦標題(k):
    p = k.pin(0, 1.2)
    a = p * k.pout(0.6)
    img = text_img(k.line(0), "serif", int(120 * k.u), tuple(k.col), 0.1, 0, (0, 0, 0), int(8 * k.u))
    bl = img.filter(ImageFilter.GaussianBlur(max(0.01, (1 - p) * 18 * k.u)))
    k.paste(bl, k.W / 2, k.H * 0.46, a, "mm", 1.0 + 0.08 * (1 - p))
    k.text(k.line(1), k.W / 2, k.H * 0.6, 46, kind="kai", alpha=k.pin(1.0, 0.8) * k.pout(0.6), shadow=6)


@card("片頭標題", "週末小旅行\nWEEKEND TRIP", accent="#FFFFFF")
def _雙線框標題(k):
    p = k.pin(0, 0.8)
    a = k.pout(0.6)
    tw, th = k.text_size(k.line(0), 100)
    bw, bh = tw / 2 + 60 * k.u, th / 2 + 70 * k.u
    cx, cy = k.W / 2, k.H / 2
    k.frame(cx - bw * p, cy - bh, cx + bw * p, cy + bh, k.acc, 4 * k.u, a)
    k.frame(cx - bw * p - 14 * k.u, cy - bh - 14 * k.u, cx + bw * p + 14 * k.u, cy + bh + 14 * k.u, k.acc, 1.5 * k.u, a * 0.7)
    k.text(k.line(0), cx, cy - 12 * k.u, 100, alpha=k.pin(0.5, 0.6) * a, shadow=6)
    k.text(k.line(1), cx, cy + bh * 0.62, 32, alpha=k.pin(0.8, 0.6) * a, kind="latin", spacing=0.5)


@card("片頭標題", "夜之城\nNEON NIGHTS", accent="#FF3FA4")
def _霓虹標題(k):
    flick = 1.0 if k.t > 1.0 else (0.3 if int(k.t * 14) % 3 == 0 else 1.0)
    a = k.pin(0, 0.3) * k.pout(0.5) * flick
    acc = k.acc
    glow = text_img(k.line(0), "bold", int(120 * k.u), acc, 0.05, 0, (0, 0, 0), 0)
    g = glow.filter(ImageFilter.GaussianBlur(14 * k.u))
    k.paste(g, k.W / 2, k.H * 0.46, a)
    k.paste(g, k.W / 2, k.H * 0.46, a * 0.8)
    k.text(k.line(0), k.W / 2, k.H * 0.46, 120, (255, 240, 250), alpha=a, spacing=0.05, stroke=3, stroke_col=acc)
    k.text(k.line(1), k.W / 2, k.H * 0.6, 44, (120, 230, 255), kind="latin", spacing=0.5, alpha=k.pin(0.8, 0.5) * k.pout(0.5))


@card("片頭標題", "從前從前…\n一個關於我們的故事")
def _打字機標題(k):
    s = k.line(0)
    n = int(len(s) * k.pin(0.2, max(0.6, len(s) * 0.12), lambda p: max(0, min(1, p))))
    shown = s[:n]
    a = k.pout(0.6)
    sz = k.text(shown, k.W / 2, k.H * 0.47, 96, alpha=a, kind="serif", shadow=6) if shown else (0, 0)
    if int(k.t * 2.5) % 2 == 0 and k.t < k.dur - 0.6:
        full = k.text_size(s, 96, "serif")
        x = k.W / 2 - full[0] / 2 + sz[0] if shown else k.W / 2 - full[0] / 2
        k.rect(x, k.H * 0.47 - 46 * k.u, x + 6 * k.u, k.H * 0.47 + 46 * k.u, k.col, a)
    k.text(k.line(1), k.W / 2, k.H * 0.6, 40, kind="sans", alpha=k.pin(len(s) * 0.12 + 0.4, 0.6) * a)


@card("片頭標題", "衝吧！\nLET'S GO", accent="#FF4D4D")
def _疊影衝擊標題(k):
    p = k.pin(0, 0.35, _back)
    a = k.pout(0.5)
    sc = 2.2 - 1.2 * p
    for dx, col, aa in ((-10, (255, 60, 60), 0.6), (10, (60, 200, 255), 0.6)):
        k.text(k.line(0), k.W / 2 + dx * k.u * (1 + (1 - p) * 4), k.H * 0.47, 150, col, alpha=aa * a * min(1, p * 2), scale=sc)
    k.text(k.line(0), k.W / 2, k.H * 0.47, 150, alpha=a * min(1, p * 2), scale=sc, stroke=4)
    k.text(k.line(1), k.W / 2, k.H * 0.63, 50, (255, 230, 90), kind="latin", spacing=0.3, alpha=k.pin(0.5, 0.4) * a)


@card("片頭標題", "第一站\n台北")
def _分割揭示標題(k):
    p = k.pin(0, 0.9, _out_cubic)
    a = k.pout(0.6)
    cx, cy = k.W / 2, k.H * 0.48
    img = text_img(k.line(0), "bold", int(130 * k.u), tuple(k.col), 0.05, 0, (0, 0, 0), 6)
    w, h = img.size
    top, bot = img.crop((0, 0, w, h // 2)), img.crop((0, h // 2, w, h))
    off = (1 - p) * 120 * k.u
    k.paste(top, cx - off, cy, a, "mb")
    k.paste(bot, cx + off, cy, a, "mt")
    k.hline(cx - w / 2 * p, cx + w / 2 * p, cy, k.acc, 4 * k.u, a)
    k.text(k.line(1), cx, cy + h * 0.75, 50, kind="sans", spacing=0.4, alpha=k.pin(0.7, 0.6) * a)


@card("片頭標題", "家族旅行\n2026", accent="#E8B84A")
def _圓形徽章標題(k):
    p = k.pin(0, 0.7, _back)
    a = k.pout(0.6)
    cx, cy = k.W / 2, k.H / 2
    r = 230 * k.u * p
    if r > 2:
        k.circle(cx, cy, r, (20, 20, 24), 0.85 * a, outline=k.acc, width=6 * k.u)
        k.circle(cx, cy, r * 0.88, None, a, outline=k.acc, width=2 * k.u)
    k.text(k.line(0), cx, cy - 15 * k.u, 70, alpha=k.pin(0.5, 0.5) * a)
    k.text(k.line(1), cx, cy + 70 * k.u, 44, k.acc, kind="latin", spacing=0.3, alpha=k.pin(0.7, 0.5) * a)
    for i in range(12):
        u = i / 12 * 2 * math.pi + k.t * 0.3
        k.circle(cx + math.cos(u) * r * 1.12, cy + math.sin(u) * r * 1.12, 5 * k.u, k.acc, a * k.pin(0.6, 0.6))


@card("片頭標題", "慢慢走\n日子會開花", accent="#FFD400")
def _手寫底線標題(k):
    a = k.pin(0, 0.6) * k.pout(0.6)
    sz = k.text(k.line(0), k.W / 2, k.H * 0.45, 110, alpha=a, kind="kai", shadow=6)
    p = k.pin(0.6, 0.7)
    x0 = k.W / 2 - sz[0] / 2
    pts = [(x0 + sz[0] * q, k.H * 0.45 + sz[1] * 0.45 + math.sin(q * 9) * 6 * k.u) for q in np.linspace(0, p, 30)]
    for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
        k.shape(lambda d, w, h, pp, xa=xa, ya=ya, xb=xb, yb=yb: d.line([(pp, pp + (ya - min(ya, yb))), (pp + xb - xa, pp + (yb - min(ya, yb)))],
                                                                      fill=tuple(k.acc) + (255,), width=int(9 * k.u)),
                xa, min(ya, yb) - 5 * k.u, xb + 1, max(ya, yb) + 5 * k.u, a)
    k.text(k.line(1), k.W / 2, k.H * 0.62, 46, kind="kai", alpha=k.pin(1.0, 0.7) * k.pout(0.6))


@card("片頭標題", "精彩回顧\nHIGHLIGHTS", accent="#00D1FF")
def _科技掃描標題(k):
    a = k.pout(0.5)
    p = k.pin(0, 0.9)
    cx, cy = k.W / 2, k.H * 0.47
    img = text_img(k.line(0), "bold", int(120 * k.u), tuple(k.col), 0.1, 0, (0, 0, 0), 6)
    w, h = img.size
    cut = int(w * p)
    if cut > 0:
        k.paste(img.crop((0, 0, cut, h)), cx - w / 2, cy, a, "lm")
        k.vline(cx - w / 2 + cut, cy - h * 0.7, cy + h * 0.7, k.acc, 5 * k.u, a * (1 - k.pin(0.9, 0.3)))
    k.text(k.line(1), cx, cy + h * 0.8, 40, k.acc, kind="latin", spacing=0.6, alpha=k.pin(0.9, 0.5) * a)
    for i in range(4):
        y = cy - h + i * h * 0.66
        k.hline(cx - w * 0.7, cx - w * 0.7 + w * 1.4 * k.pin(0.1 * i, 0.8), y, k.acc, 1.5 * k.u, 0.35 * a)


# ================================================================ 電影片頭
@card("電影片頭", "ArchieKUO 出品\nA FAMILY PRODUCTION", dur=4.0)
def _電影出品字卡(k):
    k.fill((0, 0, 0), k.pin(0, 0.4) * k.pout(0.5))
    a = k.pin(0.5, 1.2) * k.pout(0.8)
    k.text(k.line(0), k.W / 2, k.H * 0.47, 64, (235, 230, 220), kind="serif", spacing=0.35, alpha=a)
    k.text(k.line(1), k.W / 2, k.H * 0.56, 28, (170, 165, 155), kind="latin", spacing=0.6, alpha=a * 0.9)


@card("電影片頭", "回到此刻\nBACK TO THE MOMENT\n2026 冬季 全家出演", dur=6.0, accent="#E8B84A")
def _電影主標題(k):
    k.letterbox(k.pin(0, 1.0), 0.13)
    a = k.pout(0.8)
    gold = tuple(k.acc)
    p = k.pin(0.6, 1.8, _out_cubic)
    sz = k.text(k.line(0), k.W / 2, k.H * 0.45, 150, gold, kind="serif", alpha=k.pin(0.6, 1.2) * a,
                spacing=0.45 - 0.3 * p, shadow=12, stroke=1, stroke_col=(80, 55, 10))
    k.sweep(k.W / 2 - sz[0] / 2, k.H * 0.45 - sz[1] / 2, k.W / 2 + sz[0] / 2, k.H * 0.45 + sz[1] / 2, (k.t - 1.6) / 1.6, 0.85)
    k.chars(k.line(1), k.W / 2, k.H * 0.58, 34, (230, 220, 200), kind="latin", spacing=0.5,
            fn=lambda i, n: (0, 0, k.pin(2.0 + i * 0.06, 0.4) * a, 1))
    k.text(k.line(2), k.W / 2, k.H * 0.8, 30, (200, 195, 185), kind="sans", spacing=0.3, alpha=k.pin(3.0, 0.8) * a)
    k.embers(30, (255, 190, 110), 0.7 * a * k.pin(0.5, 1))


@card("電影片頭", "主演\n郭爸爸\nArchie KUO", dur=4.0)
def _主演字卡(k):
    a = k.pout(0.6)
    side = k.W * 0.12
    k.text(k.line(0), side, k.H * 0.68, 34, (200, 190, 170), kind="serif", anchor="lm", spacing=0.6, alpha=k.pin(0.2, 0.6) * a)
    k.text(k.line(1), side + 40 * k.u * (1 - k.pin(0.4, 0.8)), k.H * 0.76, 78, kind="serif", anchor="lm",
           alpha=k.pin(0.4, 0.8) * a, shadow=8, spacing=0.15)
    k.text(k.line(2), side, k.H * 0.84, 30, (210, 205, 195), kind="latin", anchor="lm", spacing=0.4, alpha=k.pin(0.8, 0.6) * a)


@card("電影片頭", "導演\nArchieKUO", dur=3.5)
def _導演字卡(k):
    a = k.pin(0.2, 0.8) * k.pout(0.6)
    k.text(k.line(0), k.W / 2, k.H * 0.44, 36, (190, 185, 175), kind="serif", spacing=0.9, alpha=a)
    k.text(k.line(1), k.W / 2, k.H * 0.53, 72, kind="serif", spacing=0.2, alpha=a, shadow=8)


@card("電影片頭", "傳奇\nTHE LEGEND", dur=5.0, accent="#FF8A3D")
def _史詩標題(k):
    k.fill((0, 0, 0), 0.45 * k.pin(0, 0.6) * k.pout(0.6))
    a = k.pout(0.8)
    p = k.pin(0.3, 2.5, _out_cubic)
    k.text(k.line(0), k.W / 2, k.H * 0.47, 190, (240, 225, 200), kind="serif", alpha=k.pin(0.3, 1.5) * a,
           scale=1.15 - 0.15 * p, spacing=0.25, shadow=18, stroke=2, stroke_col=(60, 30, 10))
    k.text(k.line(1), k.W / 2, k.H * 0.62, 36, k.acc, kind="latin", spacing=0.9 - 0.4 * p, alpha=k.pin(1.5, 1.0) * a)
    k.embers(70, tuple(k.acc), a)


@card("電影片頭", "真相\n只有一個", dur=4.0, accent="#E02424")
def _懸疑故障標題(k):
    a = k.pout(0.5)
    glitch = (k.t < 1.2 and int(k.t * 20) % 4 == 0) or (2.4 < k.t < 2.55)
    off = 18 * k.u if glitch else 0
    k.text(k.line(0), k.W / 2 - off, k.H * 0.46, 140, tuple(k.acc), alpha=0.7 * a * k.pin(0, 0.2))
    k.text(k.line(0), k.W / 2 + off, k.H * 0.46, 140, (40, 200, 255), alpha=0.5 * a * k.pin(0, 0.2))
    k.text(k.line(0), k.W / 2, k.H * 0.46, 140, (245, 245, 245), alpha=a * k.pin(0, 0.2))
    k.chars(k.line(1), k.W / 2, k.H * 0.6, 44, (220, 220, 220), kind="sans", spacing=0.4,
            fn=lambda i, n: (0, 0, k.pin(0.8 + i * 0.12, 0.05) * a, 1))
    if glitch:
        rng = np.random.default_rng(int(k.t * 20))
        for _ in range(4):
            y = rng.random() * k.H
            k.rect(0, y, k.W, y + rng.random() * 10 * k.u, (255, 255, 255), 0.25)


@card("電影片頭", "多年以後…", dur=3.5)
def _默片字卡(k):
    k.fill((8, 8, 8), k.pin(0, 0.3) * k.pout(0.4))
    a = k.pin(0.3, 0.5) * k.pout(0.5)
    m = 90 * k.u
    k.frame(m, m, k.W - m, k.H - m, (220, 215, 200), 3 * k.u, a)
    k.frame(m + 14 * k.u, m + 14 * k.u, k.W - m - 14 * k.u, k.H - m - 14 * k.u, (220, 215, 200), 1.2 * k.u, a)
    k.text(k.line(0), k.W / 2, k.H / 2, 80, (235, 230, 215), kind="serif", spacing=0.15, alpha=a)


@card("電影片頭", "1998 年 夏天\n台北", dur=4.0)
def _年代時間字卡(k):
    a = k.pout(0.6)
    s = k.line(0)
    n = int(len(s) * k.pin(0.3, len(s) * 0.09, lambda p: max(0, min(1, p))))
    k.text(s[:n], k.W * 0.08, k.H * 0.82, 52, (240, 240, 235), kind="sans", anchor="lm", alpha=a, shadow=6)
    k.text(k.line(1), k.W * 0.08, k.H * 0.89, 34, (210, 210, 200), kind="sans", anchor="lm",
           alpha=k.pin(0.4 + len(s) * 0.09, 0.5) * a, shadow=5)


@card("電影片頭", "第一章\n相遇", dur=4.0, accent="#C9A45C")
def _電影章節卡(k):
    k.fill((10, 10, 12), k.pin(0, 0.4) * k.pout(0.5))
    a = k.pin(0.3, 0.8) * k.pout(0.6)
    k.text(k.line(0), k.W / 2, k.H * 0.43, 40, tuple(k.acc), kind="serif", spacing=0.8, alpha=a)
    w = 160 * k.u * k.pin(0.5, 0.8)
    k.hline(k.W / 2 - w, k.W / 2 + w, k.H * 0.49, k.acc, 2 * k.u, a)
    k.text(k.line(1), k.W / 2, k.H * 0.57, 96, kind="serif", spacing=0.3, alpha=k.pin(0.7, 0.8) * k.pout(0.6))


# ================================================================ 電影片尾
def _credit_lines(k, start=0):
    out = []
    for ln in k.lines[start:]:
        ln = ln.strip()
        if not ln:
            out.append(("", ""))
            continue
        for sep in ("：", ":", "\t", "  "):
            if sep in ln:
                a, b = ln.split(sep, 1)
                out.append((a.strip(), b.strip()))
                break
        else:
            out.append(("", ln))
    return out


CREDITS_SAMPLE = "演職員表\n導演：ArchieKUO\n剪輯：影音工坊\n攝影：全家人\n音樂：Suno\n\n主演\n爸爸：Archie\n媽媽：Lucy 的媽媽\n女兒：Lucy\n\n特別感謝\n所有陪我們走過的人\n\n謝謝觀看"


@card("電影片尾", CREDITS_SAMPLE, dur=12.0)
def _名單捲動(k):
    k.fill((0, 0, 0), k.pin(0, 0.6))
    rows = _credit_lines(k, 1)
    lh = 64 * k.u
    total = (len(rows) + 3) * lh + k.H
    y0 = k.H - (k.t / k.dur) * total + k.H * 0.1
    k.text(k.line(0), k.W / 2, y0, 64, kind="serif", spacing=0.3)
    y = y0 + lh * 2
    for role, name in rows:
        if 0 - lh < y < k.H + lh:
            if role and name:
                k.text(role, k.W / 2 - 24 * k.u, y, 34, (180, 175, 165), kind="serif", anchor="rm")
                k.text(name, k.W / 2 + 24 * k.u, y, 40, kind="serif", anchor="lm")
            elif name:
                big = name in ("主演", "特別感謝", "謝謝觀看", "THE END")
                k.text(name, k.W / 2, y, 50 if big else 38, (235, 210, 150) if big else (230, 230, 230), kind="serif",
                       spacing=0.2 if big else 0)
        y += lh


def _shrink_left(t, dur, W, H):
    p = _ease(t / 1.2) * _ease((dur - t) / 0.8)
    s = 1 - 0.45 * p
    return (int(W * 0.04 * p), int((H - H * s) / 2), int(W * s), int(H * s))


@card("電影片尾", CREDITS_SAMPLE, dur=12.0)
def _片尾畫面縮小名單(k):
    p = k.pin(0, 1.2) * k.pout(0.8)
    rows = _credit_lines(k, 1)
    lh = 58 * k.u
    total = (len(rows) + 3) * lh + k.H
    y = k.H - ((k.t - 0.6) / (k.dur - 0.6)) * total + k.H * 0.15
    cx = k.W * 0.78
    k.text(k.line(0), cx, y, 56, kind="serif", spacing=0.2, alpha=p)
    y += lh * 2
    for role, name in rows:
        if -lh < y < k.H + lh:
            if role and name:
                k.text(role, cx, y - 14 * k.u, 26, (175, 170, 160), kind="serif", alpha=p)
                k.text(name, cx, y + 18 * k.u, 36, kind="serif", alpha=p)
            elif name:
                k.text(name, cx, y, 42, (235, 210, 150), kind="serif", alpha=p)
        y += lh * 1.25


CARDS["片尾畫面縮小名單"]["shrink"] = _shrink_left


@card("電影片尾", "演職員表\n導演：ArchieKUO\n剪輯：影音工坊\n攝影：全家人\n音樂：Suno\n爸爸：Archie\n媽媽：媽媽\n女兒：Lucy\n孫子：小寶", dur=6.0)
def _兩欄名單(k):
    k.fill((5, 5, 8), k.pin(0, 0.5) * k.pout(0.5))
    a = k.pin(0.3, 0.8) * k.pout(0.6)
    rows = [r for r in _credit_lines(k, 1) if r[0] or r[1]]
    k.text(k.line(0), k.W / 2, k.H * 0.16, 56, kind="serif", spacing=0.3, alpha=a)
    half = (len(rows) + 1) // 2
    for col, part in enumerate((rows[:half], rows[half:])):
        cx = k.W * (0.3 if col == 0 else 0.7)
        for i, (role, name) in enumerate(part):
            y = k.H * 0.3 + i * 80 * k.u
            aa = k.pin(0.5 + i * 0.12, 0.5) * k.pout(0.6)
            k.text(role, cx, y, 26, (170, 165, 155), kind="serif", alpha=aa)
            k.text(name, cx, y + 34 * k.u, 38, kind="serif", alpha=aa)


@card("電影片尾", "THE END\n全劇終", dur=4.0)
def _劇終(k):
    k.fill((0, 0, 0), k.pin(0, 0.8))
    p = k.pin(0.6, 2.0, _out_cubic)
    a = k.pin(0.6, 1.2) * k.pout(0.6)
    k.text(k.line(0), k.W / 2, k.H * 0.46, 120, (240, 235, 225), kind="latin", spacing=0.5 - 0.2 * p, alpha=a, scale=1.05 - 0.05 * p)
    k.text(k.line(1), k.W / 2, k.H * 0.58, 40, (190, 185, 175), kind="serif", spacing=0.6, alpha=k.pin(1.4, 0.8) * k.pout(0.6))


@card("電影片尾", "謝謝觀看\nTHANKS FOR WATCHING", dur=4.0, accent="#E8B84A")
def _謝謝觀看(k):
    a = k.pout(0.6)
    k.letterbox(k.pin(0, 0.8), 0.12)
    k.chars(k.line(0), k.W / 2, k.H * 0.46, 110, kind="serif", spacing=0.25, shadow=8,
            fn=lambda i, n: (0, -30 * (1 - k.pin(0.2 + i * 0.12, 0.6)), k.pin(0.2 + i * 0.12, 0.6) * a, 1))
    k.text(k.line(1), k.W / 2, k.H * 0.59, 34, tuple(k.acc), kind="latin", spacing=0.5, alpha=k.pin(1.0, 0.6) * a)


@card("電影片尾", "特別感謝\n爸爸 媽媽\n所有的家人朋友", dur=5.0)
def _特別感謝(k):
    k.gradient_bg((12, 10, 20), (30, 22, 40), k.pin(0, 0.6) * k.pout(0.6))
    a = k.pout(0.6)
    k.text(k.line(0), k.W / 2, k.H * 0.36, 60, (235, 210, 150), kind="serif", spacing=0.4, alpha=k.pin(0.3, 0.8) * a)
    for i, ln in enumerate(k.lines[1:6]):
        k.text(ln, k.W / 2, k.H * (0.5 + i * 0.09), 44, kind="serif", alpha=k.pin(0.8 + i * 0.3, 0.7) * a)
    k.embers(25, (255, 220, 160), 0.6 * a, 9)


@card("電影片尾", "未完待續\nTO BE CONTINUED", dur=3.5, accent="#F2C94C")
def _未完待續(k):
    p = k.pin(0, 0.5, _out_cubic)
    a = k.pout(0.4)
    x = k.W * (1.2 - 0.6 * p)
    k.poly([(x - 330 * k.u, k.H * 0.78), (x + 300 * k.u, k.H * 0.78), (x + 360 * k.u, k.H * 0.85), (x + 300 * k.u, k.H * 0.92),
            (x - 330 * k.u, k.H * 0.92)], (60, 50, 30), a)
    k.text(k.line(1), x, k.H * 0.85, 42, tuple(k.acc), kind="latin", spacing=0.15, alpha=a)
    k.text(k.line(0), x, k.H * 0.72, 34, kind="serif", alpha=a * k.pin(0.4, 0.4))


# ================================================================ 人名條（下三分之一）
def _lt_pos(k):
    return (k.W * 0.07, k.H * 0.78)


@card("人名條", "郭爸爸\n攝影師 / 一家之主", accent="#E8B84A")
def _簡約線條(k):
    x, y = _lt_pos(k)
    p = k.pin(0, 0.6, _out_cubic)
    a = k.pout(0.5)
    w = k.text_size(k.line(0), 60)[0] + 40 * k.u
    k.vline(x, y - 50 * k.u, y + 50 * k.u, k.acc, 6 * k.u, a * p)
    k.text(k.line(0), x + 24 * k.u - 30 * k.u * (1 - p), y - 18 * k.u, 60, anchor="lm", alpha=p * a, shadow=6)
    k.text(k.line(1), x + 24 * k.u, y + 32 * k.u, 32, (225, 225, 225), kind="sans", anchor="lm", alpha=k.pin(0.3, 0.5) * a, shadow=4)
    k.hline(x + 24 * k.u, x + 24 * k.u + w * k.pin(0.2, 0.6), y + 6 * k.u, k.acc, 2 * k.u, a * 0.8)


@card("人名條", "Lucy\n台北 · 設計師", accent="#2D7FF9")
def _色塊滑入(k):
    x, y = _lt_pos(k)
    a = k.pout(0.5)
    w0 = k.text_size(k.line(0), 56)[0] + 70 * k.u
    w1 = k.text_size(k.line(1), 30, "sans")[0] + 50 * k.u
    p0, p1 = k.pin(0, 0.45, _out_cubic), k.pin(0.15, 0.45, _out_cubic)
    k.rect(x, y - 70 * k.u, x + w0 * p0, y + 2 * k.u, k.acc, a)
    k.rect(x, y + 2 * k.u, x + w1 * p1, y + 54 * k.u, (255, 255, 255), a)
    k.text(k.line(0), x + 30 * k.u, y - 34 * k.u, 56, anchor="lm", alpha=k.pin(0.3, 0.3) * a)
    k.text(k.line(1), x + 25 * k.u, y + 28 * k.u, 30, (30, 30, 30), kind="sans", anchor="lm", alpha=k.pin(0.4, 0.3) * a)


@card("人名條", "小寶\n家裡的開心果", accent="#FF6FA5")
def _圓角膠囊(k):
    x, y = _lt_pos(k)
    a = k.pout(0.5)
    p = k.pin(0, 0.5, _back)
    tw = max(k.text_size(k.line(0), 52)[0], k.text_size(k.line(1), 30, "sans")[0])
    w, h = tw + 140 * k.u, 130 * k.u
    k.rect(x, y - h / 2, x + w * p, y + h / 2, (255, 255, 255), a * 0.95, radius=h / 2)
    k.circle(x + h / 2, y, h * 0.38 * p, k.acc, a)
    k.text(k.line(0), x + h + 6 * k.u, y - 20 * k.u, 52, (30, 30, 30), anchor="lm", alpha=k.pin(0.3, 0.3) * a)
    k.text(k.line(1), x + h + 6 * k.u, y + 28 * k.u, 30, (110, 110, 110), kind="sans", anchor="lm", alpha=k.pin(0.4, 0.3) * a)


@card("人名條", "即時新聞\n影音工坊推出全新版本，功能大升級", accent="#D62828")
def _新聞跑馬燈(k):
    a = k.pin(0, 0.4) * k.pout(0.5)
    y = k.H * 0.86
    h = 70 * k.u
    k.rect(0, y - h / 2, k.W, y + h / 2, (20, 24, 40), a * 0.92)
    tag = k.text_size(k.line(0), 38)[0] + 60 * k.u
    k.rect(0, y - h / 2, tag, y + h / 2, k.acc, a)
    k.text(k.line(0), tag / 2, y, 38, alpha=a)
    msg = k.line(1)
    mw = k.text_size(msg, 36, "sans")[0]
    x = k.W - ((k.t * 220 * k.u) % (mw + k.W - tag))
    k.text(msg, x, y, 36, kind="sans", anchor="lm", alpha=a)
    k.rect(0, y - h / 2, tag, y + h / 2, k.acc, a)
    k.text(k.line(0), tag / 2, y, 38, alpha=a)


@card("人名條", "旅行達人\n@archie_travel", accent="#F7B500")
def _斜角色塊(k):
    x, y = _lt_pos(k)
    a = k.pout(0.5)
    p = k.pin(0, 0.5, _out_cubic)
    w = k.text_size(k.line(0), 54)[0] + 110 * k.u
    sk = 30 * k.u
    k.poly([(x, y - 70 * k.u), (x + w * p, y - 70 * k.u), (x + w * p - sk, y), (x - sk, y)], k.acc, a)
    k.poly([(x - sk, y + 4 * k.u), (x + w * 0.8 * k.pin(0.15, 0.5, _out_cubic) - sk, y + 4 * k.u),
            (x + w * 0.8 * k.pin(0.15, 0.5, _out_cubic) - 2 * sk, y + 56 * k.u), (x - 2 * sk, y + 56 * k.u)], (25, 25, 25), a)
    k.text(k.line(0), x + 25 * k.u, y - 35 * k.u, 54, (25, 25, 25), anchor="lm", alpha=k.pin(0.25, 0.3) * a)
    k.text(k.line(1), x + 5 * k.u, y + 30 * k.u, 30, kind="sans", anchor="lm", alpha=k.pin(0.35, 0.3) * a)


@card("人名條", "李老師\n國小美術老師", accent="#8E6CEF")
def _漸層條(k):
    x, y = _lt_pos(k)
    a = k.pout(0.5)
    p = k.pin(0, 0.6, _out_cubic)
    w = k.W * 0.42 * p
    if w > 2:
        g = np.linspace(1, 0, int(w), dtype=np.float32)[None, :, None]
        h = int(120 * k.u)
        arr = np.dstack([np.full((h, int(w), 3), k.acc, np.uint8), (np.repeat(g, h, axis=0)[..., 0] * 230 * a).astype(np.uint8)])
        k.paste(Image.fromarray(arr, "RGBA"), x - 30 * k.u, y, 1.0, "lm")
    k.text(k.line(0), x, y - 22 * k.u, 54, anchor="lm", alpha=k.pin(0.2, 0.4) * a, shadow=4)
    k.text(k.line(1), x, y + 30 * k.u, 30, (240, 240, 240), kind="sans", anchor="lm", alpha=k.pin(0.3, 0.4) * a)


@card("人名條", "王小明\n攝影 / 剪輯", accent="#FFFFFF")
def _透明玻璃(k):
    x, y = _lt_pos(k)
    a = k.pin(0, 0.4) * k.pout(0.5)
    tw = max(k.text_size(k.line(0), 54)[0], k.text_size(k.line(1), 30, "sans")[0])
    w, h = tw + 80 * k.u, 140 * k.u
    k.rect(x, y - h / 2, x + w, y + h / 2, (255, 255, 255), a * 0.18, radius=18 * k.u)
    k.frame(x, y - h / 2, x + w, y + h / 2, (255, 255, 255), 2 * k.u, a * 0.6, radius=18 * k.u)
    k.text(k.line(0), x + 40 * k.u, y - 22 * k.u, 54, anchor="lm", alpha=a, shadow=4)
    k.text(k.line(1), x + 40 * k.u, y + 32 * k.u, 30, (235, 235, 235), kind="sans", anchor="lm", alpha=a)


@card("人名條", "主持人\n阿公", accent="#FF7A00")
def _綜藝標籤(k):
    x, y = _lt_pos(k)
    a = k.pout(0.4)
    p = k.pin(0, 0.4, _back)
    k.rect(x, y - 95 * k.u, x + k.text_size(k.line(0), 34)[0] + 40 * k.u, y - 45 * k.u, (255, 255, 255), a, radius=10 * k.u)
    k.text(k.line(0), x + 20 * k.u, y - 70 * k.u, 34, k.acc, anchor="lm", alpha=a)
    k.text(k.line(1), x, y + 10 * k.u, 90, (255, 255, 255), anchor="lm", alpha=a * min(1, p * 1.5), scale=0.6 + 0.4 * p,
           stroke=8, stroke_col=k.acc, shadow=6)


@card("人名條", "Archie KUO\n@archiekuo", accent="#00C2FF")
def _社群帳號條(k):
    x, y = _lt_pos(k)
    a = k.pout(0.5)
    p = k.pin(0, 0.5, _out_cubic)
    w = k.text_size(k.line(1), 40, "sans")[0] + 170 * k.u
    k.rect(x, y - 45 * k.u, x + w * p, y + 45 * k.u, (255, 255, 255), a, radius=45 * k.u)
    k.circle(x + 45 * k.u, y, 34 * k.u, k.acc, a * p)
    k.text("@", x + 45 * k.u, y - 3 * k.u, 40, anchor="mm", alpha=a * p)
    k.text(k.line(1), x + 95 * k.u, y, 40, (30, 30, 30), kind="sans", anchor="lm", alpha=k.pin(0.3, 0.3) * a)
    k.text(k.line(0), x + 10 * k.u, y - 75 * k.u, 36, anchor="lm", alpha=k.pin(0.4, 0.4) * a, shadow=5)


@card("人名條", "郭爸爸\n退休工程師", accent="#E8B84A")
def _框線標籤(k):
    x, y = _lt_pos(k)
    a = k.pout(0.5)
    tw = max(k.text_size(k.line(0), 52)[0], k.text_size(k.line(1), 30, "sans")[0])
    w, h = tw + 70 * k.u, 140 * k.u
    p = k.pin(0, 0.8)
    k.frame(x, y - h / 2, x + w * min(1, p * 2), y + h / 2 * min(1, max(0.02, p * 2 - 0.0)), k.acc, 3 * k.u, a)
    k.text(k.line(0), x + 35 * k.u, y - 22 * k.u, 52, anchor="lm", alpha=k.pin(0.4, 0.4) * a, shadow=4)
    k.text(k.line(1), x + 35 * k.u, y + 32 * k.u, 30, tuple(k.acc), kind="sans", anchor="lm", alpha=k.pin(0.5, 0.4) * a)


@card("人名條", "第 1 位\n最會煮飯的媽媽", accent="#FF4D6D")
def _排名標籤(k):
    x, y = _lt_pos(k)
    a = k.pout(0.5)
    p = k.pin(0, 0.5, _back)
    k.circle(x + 60 * k.u, y, 60 * k.u * p, k.acc, a)
    k.text(k.line(0)[:4], x + 60 * k.u, y, 34, alpha=a * p)
    k.text(k.line(1), x + 140 * k.u, y, 48, anchor="lm", alpha=k.pin(0.3, 0.4) * a, shadow=5)


# ================================================================ 地點日期
@card("地點日期", "日本 · 京都\n清水寺", accent="#FF4B4B")
def _地圖釘地點(k):
    x, y = k.W * 0.08, k.H * 0.8
    a = k.pout(0.5)
    p = k.pin(0, 0.6, _back)
    py = y - 30 * k.u - (1 - p) * 80 * k.u
    r = 26 * k.u
    k.circle(x, py - r, r, k.acc, a * min(1, p * 2))
    k.poly([(x - r * 0.85, py - r * 0.6), (x + r * 0.85, py - r * 0.6), (x, py + r * 0.9)], k.acc, a * min(1, p * 2))
    k.circle(x, py - r, r * 0.4, (255, 255, 255), a * min(1, p * 2))
    k.text(k.line(0), x + 50 * k.u, y - 50 * k.u, 56, anchor="lm", alpha=k.pin(0.3, 0.4) * a, shadow=6)
    k.text(k.line(1), x + 50 * k.u, y + 6 * k.u, 34, (235, 235, 235), kind="sans", anchor="lm", alpha=k.pin(0.45, 0.4) * a, shadow=4)


@card("地點日期", "12\nDEC\n2026 星期五", accent="#E8B84A")
def _日期卡(k):
    a = k.pout(0.5)
    p = k.pin(0, 0.5, _back)
    x, y = k.W * 0.1, k.H * 0.72
    w, h = 190 * k.u, 230 * k.u
    k.rect(x, y - h / 2 * p, x + w, y + h / 2 * p, (255, 255, 255), a, radius=16 * k.u)
    k.rect(x, y - h / 2 * p, x + w, y - h / 2 * p + 60 * k.u * p, k.acc, a, radius=16 * k.u)
    k.text(k.line(1), x + w / 2, y - h / 2 * p + 30 * k.u, 32, alpha=a * p)
    k.text(k.line(0), x + w / 2, y + 30 * k.u, 100, (30, 30, 30), alpha=a * p)
    k.text(k.line(2), x + w + 30 * k.u, y, 40, anchor="lm", alpha=k.pin(0.4, 0.4) * a, shadow=5)


@card("地點日期", "2026.12.04\n下午 3:20")
def _時間戳記(k):
    a = k.pin(0, 0.3) * k.pout(0.4)
    k.text(k.line(0), k.W * 0.95, k.H * 0.88, 44, (255, 170, 60), kind="latin", anchor="rm", alpha=a, shadow=4)
    k.text(k.line(1), k.W * 0.95, k.H * 0.93, 30, (255, 170, 60), kind="sans", anchor="rm", alpha=a, shadow=4)


@card("地點日期", "台北\n京都", accent="#2EC4B6")
def _旅行路線(k):
    a = k.pout(0.5)
    y = k.H * 0.82
    x0, x1 = k.W * 0.25, k.W * 0.75
    p = k.pin(0.3, 1.5)
    k.circle(x0, y, 16 * k.u, k.acc, a)
    k.circle(x1, y, 16 * k.u, k.acc, a * k.pin(1.6, 0.3))
    n = 40
    for i in range(int(n * p)):
        q = i / n
        if i % 2 == 0:
            xa = x0 + (x1 - x0) * q
            ya = y - math.sin(q * math.pi) * 90 * k.u
            k.circle(xa, ya, 4 * k.u, (255, 255, 255), a)
    q = p
    px, py = x0 + (x1 - x0) * q, y - math.sin(q * math.pi) * 90 * k.u
    k.text("✈" if False else "▶", px, py, 40, tuple(k.acc), alpha=a * (1 - k.pin(1.6, 0.3)))
    k.text(k.line(0), x0, y + 50 * k.u, 44, alpha=a, shadow=5)
    k.text(k.line(1), x1, y + 50 * k.u, 44, alpha=a * k.pin(1.6, 0.4), shadow=5)


@card("地點日期", "晴 26°C\n新店", accent="#FFB703")
def _天氣卡(k):
    a = k.pout(0.5)
    p = k.pin(0, 0.5, _back)
    x, y = k.W * 0.86, k.H * 0.18
    r = 50 * k.u * p
    for i in range(10):
        u = i / 10 * 2 * math.pi + k.t * 0.5
        k.hline(x + math.cos(u) * r * 1.3, x + math.cos(u) * r * 1.6, y + math.sin(u) * r * 1.45, k.acc, 5 * k.u, a) if False else \
            k.circle(x + math.cos(u) * r * 1.45, y + math.sin(u) * r * 1.45, 6 * k.u, k.acc, a)
    k.circle(x, y, r, k.acc, a)
    k.text(k.line(0), x, y + 110 * k.u, 44, anchor="mm", alpha=k.pin(0.3, 0.4) * a, shadow=5)
    k.text(k.line(1), x, y + 160 * k.u, 30, kind="sans", alpha=k.pin(0.4, 0.4) * a, shadow=4)


# ================================================================ 倒數章節
@card("倒數章節", "3\n2\n1", dur=3.0, accent="#E8B84A")
def _倒數三二一(k):
    n = max(1, len([x for x in k.lines if x.strip()]))
    seg = k.dur / n
    i = min(n - 1, int(k.t / seg))
    lt = k.t - i * seg
    p = _ease(lt / seg)
    cx, cy = k.W / 2, k.H / 2
    r = 170 * k.u
    k.circle(cx, cy, r, (0, 0, 0), 0.55)
    k.circle(cx, cy, r, None, 1.0, outline=(255, 255, 255), width=4 * k.u)
    k.shape(lambda d, w, h, pp: d.pieslice([pp, pp, pp + w - 1, pp + h - 1], -90, -90 + 360 * p, fill=tuple(k.acc) + (110,)),
            cx - r, cy - r, cx + r, cy + r)
    k.hline(cx - r, cx + r, cy, (255, 255, 255), 2 * k.u, 0.6)
    k.vline(cx, cy - r, cy + r, (255, 255, 255), 2 * k.u, 0.6)
    k.text(k.lines[i].strip(), cx, cy, 200, alpha=1.0, scale=1.3 - 0.3 * min(1, lt / 0.25), shadow=8)


@card("倒數章節", "5\n4\n3\n2\n1", dur=5.0, accent="#FF3D3D")
def _倒數大字(k):
    n = max(1, len([x for x in k.lines if x.strip()]))
    seg = k.dur / n
    i = min(n - 1, int(k.t / seg))
    lt = (k.t - i * seg) / seg
    k.text(k.lines[i].strip(), k.W / 2, k.H / 2, 320, tuple(k.acc), alpha=1 - _ease(max(0, lt - 0.6) / 0.4),
           scale=1.6 - 0.6 * _out_cubic(lt / 0.3), stroke=6, stroke_col=(255, 255, 255), shadow=12)


@card("倒數章節", "CHAPTER 01\n出發", accent="#FFFFFF")
def _章節卡(k):
    a = k.pout(0.5)
    p = k.pin(0, 0.7, _out_cubic)
    x = k.W * 0.1
    k.text(k.line(0), x, k.H * 0.42, 38, tuple(k.acc), kind="latin", anchor="lm", spacing=0.4, alpha=p * a)
    k.hline(x, x + k.W * 0.25 * p, k.H * 0.47, k.acc, 3 * k.u, a)
    k.text(k.line(1), x - 40 * k.u * (1 - k.pin(0.3, 0.6)), k.H * 0.55, 110, anchor="lm", alpha=k.pin(0.3, 0.6) * a, shadow=8)


@card("倒數章節", "01\n第一天", accent="#E8B84A")
def _章節大編號(k):
    a = k.pout(0.5)
    k.text(k.line(0), k.W / 2, k.H * 0.43, 300, tuple(k.acc), kind="latin", alpha=0.35 * k.pin(0, 0.8) * a,
           scale=1.2 - 0.2 * k.pin(0, 1.0, _out_cubic))
    k.text(k.line(1), k.W / 2, k.H * 0.5, 100, alpha=k.pin(0.4, 0.6) * a, shadow=8)


@card("倒數章節", "旅程進度\n第 3 天 / 共 5 天\n60", accent="#2EC4B6")
def _進度條(k):
    a = k.pout(0.5)
    try:
        pct = max(0.0, min(100.0, float(k.line(2, "50")))) / 100
    except ValueError:
        pct = 0.5
    x0, x1, y = k.W * 0.15, k.W * 0.85, k.H * 0.86
    k.text(k.line(0), x0, y - 60 * k.u, 40, anchor="lm", alpha=k.pin(0, 0.4) * a, shadow=4)
    k.text(k.line(1), x1, y - 60 * k.u, 34, kind="sans", anchor="rm", alpha=k.pin(0.1, 0.4) * a, shadow=4)
    k.rect(x0, y - 12 * k.u, x1, y + 12 * k.u, (255, 255, 255), a * 0.3, radius=12 * k.u)
    w = (x1 - x0) * pct * k.pin(0.3, 1.0, _out_cubic)
    if w > 1:
        k.rect(x0, y - 12 * k.u, x0 + w, y + 12 * k.u, k.acc, a, radius=12 * k.u)


@card("倒數章節", "PART 2\n回家的路", accent="#FF6B6B")
def _分隔頁(k):
    a = k.pout(0.5)
    p = k.pin(0, 0.6, _out_cubic)
    k.rect(0, 0, k.W * p, k.H, k.acc, a)
    k.rect(k.W * (1 - p * 0.5), 0, k.W, k.H, (25, 25, 30), a * min(1, p * 1.5))
    k.text(k.line(0), k.W * 0.25, k.H * 0.5, 80, kind="latin", alpha=k.pin(0.4, 0.4) * a)
    k.text(k.line(1), k.W * 0.62, k.H * 0.5, 70, anchor="lm", alpha=k.pin(0.5, 0.4) * a)


# ================================================================ 說明標註
@card("說明標註", "這是我們的老家\n1980 年蓋的", accent="#FFD400")
def _指示線標註(k):
    a = k.pout(0.5)
    px, py = k.W * 0.38, k.H * 0.55
    k.circle(px, py, 12 * k.u * k.pin(0, 0.3, _back), k.acc, a)
    k.circle(px, py, 26 * k.u * (1 + 0.3 * math.sin(k.t * 4)), None, a * 0.6, outline=k.acc, width=3 * k.u)
    p1 = k.pin(0.3, 0.4)
    ex, ey = px + 140 * k.u * p1, py - 140 * k.u * p1
    k.shape(lambda d, w, h, pp: d.line([(pp, pp + h), (pp + w, pp)], fill=tuple(k.acc) + (255,), width=int(4 * k.u)),
            px, ey, ex + 1, py + 1, a)
    p2 = k.pin(0.7, 0.4)
    tw = max(k.text_size(k.line(0), 44)[0], k.text_size(k.line(1), 30, "sans")[0])
    k.hline(ex, ex + (tw + 40 * k.u) * p2, ey, k.acc, 4 * k.u, a)
    k.text(k.line(0), ex + 20 * k.u, ey - 34 * k.u, 44, anchor="lm", alpha=k.pin(0.9, 0.3) * a, shadow=5)
    k.text(k.line(1), ex + 20 * k.u, ey + 32 * k.u, 30, (235, 235, 235), kind="sans", anchor="lm", alpha=k.pin(1.0, 0.3) * a, shadow=4)


@card("說明標註", "1\n先把油倒進鍋子", accent="#FF6B35")
def _編號標註(k):
    a = k.pout(0.5)
    x, y = k.W * 0.1, k.H * 0.2
    p = k.pin(0, 0.5, _back)
    k.circle(x, y, 45 * k.u * p, k.acc, a)
    k.text(k.line(0), x, y, 56, alpha=a * p)
    tw = k.text_size(k.line(1), 44, "sans")[0]
    k.rect(x + 60 * k.u, y - 36 * k.u, x + 60 * k.u + (tw + 50 * k.u) * k.pin(0.2, 0.5, _out_cubic), y + 36 * k.u,
           (255, 255, 255), a * 0.95, radius=10 * k.u)
    k.text(k.line(1), x + 85 * k.u, y, 44, (30, 30, 30), kind="sans", anchor="lm", alpha=k.pin(0.5, 0.3) * a)


@card("說明標註", "重點！\n", accent="#FF2E2E")
def _重點框(k):
    a = k.pout(0.5)
    p = k.pin(0, 0.8)
    x0, y0, x1, y1 = k.W * 0.3, k.H * 0.3, k.W * 0.7, k.H * 0.7
    per = 2 * ((x1 - x0) + (y1 - y0))
    L = per * p
    segs = [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]
    for (ax, ay), (bx, by) in segs:
        ln = math.hypot(bx - ax, by - ay)
        q = max(0.0, min(1.0, L / ln))
        L -= ln
        if q <= 0:
            break
        ex, ey = ax + (bx - ax) * q, ay + (by - ay) * q
        if ay == ey:
            k.hline(ax, ex, ay, k.acc, 7 * k.u, a)
        else:
            k.vline(ax, ay, ey, k.acc, 7 * k.u, a)
    tw = k.text_size(k.line(0), 44)[0] + 40 * k.u
    k.rect(x0, y0 - 70 * k.u, x0 + tw, y0, k.acc, a * k.pin(0.6, 0.3))
    k.text(k.line(0), x0 + tw / 2, y0 - 35 * k.u, 44, alpha=a * k.pin(0.6, 0.3))


@card("說明標註", "記得帶傘\n下午會下雨", accent="#FFE45C")
def _便條紙(k):
    a = k.pout(0.5)
    p = k.pin(0, 0.5, _back)
    x, y = k.W * 0.78, k.H * 0.3
    w, h = 360 * k.u, 300 * k.u
    img = Image.new("RGBA", (int(w), int(h)), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    dr.rectangle([0, 0, w - 1, h - 1], fill=tuple(k.acc) + (255,))
    dr.polygon([(w - 50 * k.u, h - 1), (w - 1, h - 50 * k.u), (w - 1, h - 1)], fill=(220, 190, 40, 255))
    t1 = text_img(k.line(0), "bold", int(48 * k.u), (50, 40, 20))
    t2 = text_img(k.line(1), "sans", int(34 * k.u), (70, 60, 30))
    img.alpha_composite(t1, (int(30 * k.u), int(50 * k.u)))
    img.alpha_composite(t2, (int(30 * k.u), int(140 * k.u)))
    k.paste(img, x, y, a, "mm", p, -6 + 2 * math.sin(k.t * 1.5))
    k.rect(x - 60 * k.u, y - h / 2 * p - 20 * k.u, x + 60 * k.u, y - h / 2 * p + 20 * k.u, (240, 240, 230), a * 0.8 * p)


@card("說明標註", "小提醒\n影片裡的時間是當地時間", accent="#3A86FF")
def _提示框(k):
    a = k.pout(0.5)
    p = k.pin(0, 0.5, _out_cubic)
    x, y = k.W * 0.06, k.H * 0.12
    tw = max(k.text_size(k.line(0), 40)[0], k.text_size(k.line(1), 32, "sans")[0])
    w, h = tw + 150 * k.u, 140 * k.u
    k.rect(x, y, x + w * p, y + h, (255, 255, 255), a * 0.95, radius=16 * k.u)
    k.rect(x, y, x + 12 * k.u, y + h, k.acc, a)
    k.circle(x + 60 * k.u, y + h / 2, 30 * k.u, k.acc, a * p)
    k.text("i", x + 60 * k.u, y + h / 2, 40, kind="latin", alpha=a * p)
    k.text(k.line(0), x + 110 * k.u, y + h * 0.33, 40, k.acc, anchor="lm", alpha=k.pin(0.3, 0.3) * a)
    k.text(k.line(1), x + 110 * k.u, y + h * 0.68, 32, (50, 50, 50), kind="sans", anchor="lm", alpha=k.pin(0.4, 0.3) * a)


@card("說明標註", "注意\n前方路滑，請小心", accent="#FFB703")
def _警告框(k):
    a = k.pout(0.5)
    p = k.pin(0, 0.4, _back)
    x, y = k.W / 2, k.H * 0.2
    tw = max(k.text_size(k.line(0), 44)[0], k.text_size(k.line(1), 34, "sans")[0])
    w, h = tw + 200 * k.u, 150 * k.u
    k.rect(x - w / 2 * p, y - h / 2, x + w / 2 * p, y + h / 2, (30, 30, 30), a * 0.92, radius=14 * k.u)
    k.frame(x - w / 2 * p, y - h / 2, x + w / 2 * p, y + h / 2, k.acc, 4 * k.u, a, radius=14 * k.u)
    tx = x - w / 2 + 70 * k.u
    k.poly([(tx, y - 40 * k.u), (tx + 40 * k.u, y + 30 * k.u), (tx - 40 * k.u, y + 30 * k.u)], k.acc, a * p)
    k.text("!", tx, y + 2 * k.u, 44, (30, 30, 30), alpha=a * p)
    k.text(k.line(0), tx + 70 * k.u, y - 28 * k.u, 44, k.acc, anchor="lm", alpha=k.pin(0.3, 0.3) * a)
    k.text(k.line(1), tx + 70 * k.u, y + 28 * k.u, 34, kind="sans", anchor="lm", alpha=k.pin(0.4, 0.3) * a)


@card("說明標註", "看這裡！", accent="#FF3B3B")
def _箭頭說明(k):
    a = k.pout(0.5)
    b = abs(math.sin(k.t * 4)) * 25 * k.u
    x, y = k.W * 0.55 + b, k.H * 0.4
    L = 180 * k.u
    k.poly([(x, y), (x + 70 * k.u, y - 45 * k.u), (x + 70 * k.u, y - 18 * k.u), (x + L, y - 18 * k.u),
            (x + L, y + 18 * k.u), (x + 70 * k.u, y + 18 * k.u), (x + 70 * k.u, y + 45 * k.u)], k.acc, a * k.pin(0, 0.3))
    k.text(k.line(0), x + L + 30 * k.u, y, 60, anchor="lm", alpha=k.pin(0.2, 0.3) * a, stroke=5, stroke_col=k.acc)


@card("說明標註", "我好餓喔～", accent="#FFFFFF")
def _對話框文字(k):
    a = k.pout(0.4)
    p = k.pin(0, 0.4, _back)
    x, y = k.W * 0.62, k.H * 0.28
    tw, th = k.text_size(k.line(0), 54)
    w, h = tw + 90 * k.u, th + 70 * k.u
    k.rect(x - w / 2 * p, y - h / 2 * p, x + w / 2 * p, y + h / 2 * p, (255, 255, 255), a, radius=h / 2 * p)
    k.poly([(x - w * 0.25, y + h / 2 * p - 5), (x - w * 0.4, y + h / 2 * p + 50 * k.u * p), (x - w * 0.1, y + h / 2 * p - 5)],
           (255, 255, 255), a)
    k.text(k.line(0), x, y, 54, (30, 30, 30), alpha=a * k.pin(0.2, 0.2))


@card("說明標註", "思考中…", accent="#FFFFFF")
def _思考泡泡(k):
    a = k.pout(0.4)
    x, y = k.W * 0.65, k.H * 0.25
    for i, (dx, dy, r) in enumerate([(-170, 150, 14), (-130, 110, 22)]):
        k.circle(x + dx * k.u, y + dy * k.u, r * k.u, (255, 255, 255), a * k.pin(i * 0.15, 0.2))
    tw, th = k.text_size(k.line(0), 50)
    w, h = tw + 110 * k.u, th + 80 * k.u
    p = k.pin(0.3, 0.4, _back)
    k.shape(lambda d, ww, hh, pp: d.ellipse([pp, pp, pp + ww - 1, pp + hh - 1], fill=(255, 255, 255, 255)),
            x - w / 2 * p, y - h / 2 * p, x + w / 2 * p, y + h / 2 * p, a)
    k.text(k.line(0), x, y, 50, (40, 40, 40), alpha=a * k.pin(0.5, 0.2))


# ================================================================ 社群提醒（不用任何品牌圖示）
@card("社群提醒", "訂閱\n開啟小鈴鐺", dur=4.0, accent="#E62117")
def _訂閱提醒(k):
    a = k.pout(0.5)
    x, y = k.W * 0.5, k.H * 0.85
    p = k.pin(0, 0.5, _back)
    clicked = k.t > 1.6
    w, h = 260 * k.u, 90 * k.u
    k.rect(x - w / 2 * p, y - h / 2, x + w / 2 * p, y + h / 2, (130, 130, 130) if clicked else k.acc, a, radius=12 * k.u)
    k.text("已訂閱" if clicked else k.line(0), x, y, 44, alpha=a * p)
    bx = x + w / 2 + 70 * k.u
    sw = math.sin(k.t * 14) * 15 if 2.0 < k.t < 2.8 else 0
    bell = Image.new("RGBA", (int(80 * k.u), int(80 * k.u)), (0, 0, 0, 0))
    d = ImageDraw.Draw(bell)
    s = 80 * k.u
    d.pieslice([s * 0.15, s * 0.1, s * 0.85, s * 0.9], 180, 360, fill=(255, 255, 255, 255))
    d.rectangle([s * 0.15, s * 0.48, s * 0.85, s * 0.68], fill=(255, 255, 255, 255))
    d.ellipse([s * 0.4, s * 0.66, s * 0.6, s * 0.86], fill=(255, 255, 255, 255))
    k.paste(bell, bx, y, a * k.pin(0.3, 0.3), "mm", 1.0, sw)
    k.text(k.line(1), x, y - 90 * k.u, 34, kind="sans", alpha=k.pin(2.0, 0.3) * a, shadow=5)
    # 游標點擊
    cx = x + (1 - k.pin(0.8, 0.7, _out_cubic)) * 300 * k.u
    cy = y + (1 - k.pin(0.8, 0.7, _out_cubic)) * 150 * k.u
    if k.t < 2.4:
        k.poly([(cx, cy), (cx, cy + 50 * k.u), (cx + 14 * k.u, cy + 38 * k.u), (cx + 26 * k.u, cy + 60 * k.u),
                (cx + 34 * k.u, cy + 56 * k.u), (cx + 22 * k.u, cy + 34 * k.u), (cx + 38 * k.u, cy + 32 * k.u)], (255, 255, 255), a)


@card("社群提醒", "喜歡就按讚", dur=3.0, accent="#2D7FF9")
def _按讚提醒(k):
    a = k.pout(0.5)
    x, y = k.W * 0.85, k.H * 0.8
    p = k.pin(0, 0.4, _back)
    pop = 1 + 0.25 * math.exp(-max(0, k.t - 1.0) * 6) if k.t > 1.0 else 1
    k.circle(x, y, 70 * k.u * p * pop, k.acc, a)
    s = 40 * k.u * p * pop
    k.rect(x - s * 0.9, y - s * 0.1, x - s * 0.5, y + s * 0.8, (255, 255, 255), a)
    k.rect(x - s * 0.4, y - s * 0.2, x + s * 0.8, y + s * 0.8, (255, 255, 255), a, radius=s * 0.2)
    k.poly([(x - s * 0.4, y - s * 0.1), (x - s * 0.05, y - s * 0.95), (x + s * 0.25, y - s * 0.8), (x + s * 0.1, y - s * 0.1)],
           (255, 255, 255), a)
    k.text(k.line(0), x - 100 * k.u, y, 44, anchor="rm", alpha=k.pin(0.3, 0.3) * a, shadow=6)


@card("社群提醒", "追蹤我\n每週更新", dur=3.5, accent="#FF2E8A")
def _追蹤提醒(k):
    a = k.pout(0.5)
    p = k.pin(0, 0.5, _out_cubic)
    x, y = k.W * 0.08, k.H * 0.85
    w = k.text_size(k.line(0), 44)[0] + 140 * k.u
    k.rect(x, y - 45 * k.u, x + w * p, y + 45 * k.u, k.acc, a, radius=45 * k.u)
    k.text("+", x + 45 * k.u, y - 3 * k.u, 60, kind="latin", alpha=a * p)
    k.text(k.line(0), x + 90 * k.u, y, 44, anchor="lm", alpha=k.pin(0.3, 0.3) * a)
    k.text(k.line(1), x + 10 * k.u, y - 80 * k.u, 32, kind="sans", anchor="lm", alpha=k.pin(0.5, 0.3) * a, shadow=5)


@card("社群提醒", "留言告訴我們\n你最喜歡哪一段？", dur=3.5, accent="#00B894")
def _留言提醒(k):
    a = k.pout(0.5)
    p = k.pin(0, 0.5, _back)
    x, y = k.W * 0.5, k.H * 0.82
    tw = max(k.text_size(k.line(0), 44)[0], k.text_size(k.line(1), 32, "sans")[0])
    w, h = tw + 80 * k.u, 150 * k.u
    k.rect(x - w / 2 * p, y - h / 2, x + w / 2 * p, y + h / 2, k.acc, a, radius=20 * k.u)
    k.poly([(x - 40 * k.u, y + h / 2 - 2), (x - 70 * k.u, y + h / 2 + 40 * k.u), (x, y + h / 2 - 2)], k.acc, a * p)
    k.text(k.line(0), x, y - 26 * k.u, 44, alpha=k.pin(0.3, 0.3) * a)
    k.text(k.line(1), x, y + 30 * k.u, 32, kind="sans", alpha=k.pin(0.4, 0.3) * a)


@card("社群提醒", "分享給家人", dur=3.0, accent="#FFB703")
def _分享提醒(k):
    a = k.pout(0.5)
    x, y = k.W * 0.85, k.H * 0.8
    p = k.pin(0, 0.4, _back)
    k.circle(x, y, 70 * k.u * p, k.acc, a)
    s = 30 * k.u * p
    pts = [(x + s, y - s), (x - s, y), (x + s, y + s)]
    for (xa, ya), (xb, yb) in ((pts[0], pts[1]), (pts[1], pts[2])):
        k.shape(lambda d, w, h, pp, xa=xa, ya=ya, xb=xb, yb=yb: d.line([(pp + xa - min(xa, xb), pp + ya - min(ya, yb)),
                                                                       (pp + xb - min(xa, xb), pp + yb - min(ya, yb))],
                                                                      fill=(255, 255, 255, 255), width=int(5 * k.u)),
                min(xa, xb), min(ya, yb), max(xa, xb) + 1, max(ya, yb) + 1, a)
    for px, py in pts:
        k.circle(px, py, 10 * k.u * p, (255, 255, 255), a)
    k.text(k.line(0), x - 100 * k.u, y, 44, anchor="rm", alpha=k.pin(0.3, 0.3) * a, shadow=6)


# ================================================================ 引言金句
@card("引言金句", "平安就是福\n— 阿嬤", accent="#E8B84A")
def _引號引言(k):
    a = k.pout(0.6)
    k.text("“", k.W * 0.2, k.H * 0.33, 260, tuple(k.acc), kind="latin", alpha=k.pin(0, 0.5) * a * 0.8)
    k.chars(k.line(0), k.W / 2, k.H * 0.48, 90, kind="serif", spacing=0.12, shadow=8,
            fn=lambda i, n: (0, 20 * (1 - k.pin(0.3 + i * 0.08, 0.4)), k.pin(0.3 + i * 0.08, 0.4) * a, 1))
    k.text(k.line(1), k.W * 0.72, k.H * 0.62, 40, tuple(k.acc), kind="serif", anchor="rm", alpha=k.pin(1.2, 0.6) * a)


@card("引言金句", "一念初醒\n萬事皆好", accent="#B33A3A")
def _書法金句(k):
    a = k.pout(0.7)
    x = k.W * 0.62
    for i, ch in enumerate(k.line(0)):
        k.text(ch, x, k.H * 0.2 + i * 120 * k.u, 110, kind="kai", alpha=k.pin(0.2 + i * 0.25, 0.6) * a, shadow=6)
    x2 = k.W * 0.42
    for i, ch in enumerate(k.line(1)):
        k.text(ch, x2, k.H * 0.32 + i * 100 * k.u, 80, kind="kai", alpha=k.pin(1.2 + i * 0.25, 0.6) * a, shadow=6)
    p = k.pin(2.0, 0.3, _back)
    k.rect(x2 - 70 * k.u - 40 * k.u * p, k.H * 0.75, x2 - 70 * k.u + 40 * k.u * p, k.H * 0.75 + 80 * k.u * p, k.acc, a)


@card("引言金句", "人生\n就是一場旅行", accent="#FFD166")
def _大字金句(k):
    a = k.pout(0.6)
    k.chars(k.line(0), k.W / 2, k.H * 0.4, 180, tuple(k.acc), shadow=10,
            fn=lambda i, n: (0, 0, k.pin(i * 0.15, 0.3) * a, 1.4 - 0.4 * k.pin(i * 0.15, 0.3, _out_cubic)))
    k.text(k.line(1), k.W / 2, k.H * 0.6, 70, alpha=k.pin(0.8, 0.5) * a, shadow=8)


@card("引言金句", "活在當下\nLive in the moment", accent="#9AD0EC")
def _雙語引言(k):
    a = k.pout(0.6)
    k.text(k.line(0), k.W / 2, k.H * 0.45, 100, kind="serif", spacing=0.3, alpha=k.pin(0.2, 0.8) * a, shadow=8)
    w = 220 * k.u * k.pin(0.6, 0.6)
    k.hline(k.W / 2 - w, k.W / 2 + w, k.H * 0.53, k.acc, 2 * k.u, a)
    k.text(k.line(1), k.W / 2, k.H * 0.6, 40, tuple(k.acc), kind="latin", spacing=0.1, alpha=k.pin(0.8, 0.8) * a)


# ================================================================ 祝福賀卡（v3.11：生日、新年、母親節、畢業、結婚紀念、聖誕）
def _confetti(k, n=46, seed=5, alpha=1.0):
    """彩色紙片從上面飄下來（每片自己轉）"""
    rng = np.random.default_rng(seed)
    cols = [(255, 94, 98), (255, 209, 102), (6, 214, 160), (17, 138, 178), (239, 71, 111), (255, 255, 255)]
    for i in range(n):
        x = (rng.random() + math.sin(k.t * 1.3 + i) * 0.02) * k.W
        y = ((rng.random() * 1.2 - 0.2) + k.t * (0.10 + rng.random() * 0.08)) % 1.15 * k.H - 0.05 * k.H
        w, h = (10 + rng.random() * 10) * k.u, (5 + rng.random() * 6) * k.u
        sq = abs(math.cos(k.t * (2 + rng.random() * 3) + i))
        k.rect(x - w / 2, y - h * sq / 2, x + w / 2, y + h * sq / 2 + 1, cols[i % len(cols)], alpha)


def _bounce_chars(k, s, y, size, color=None, t0=0.0, kind="bold", stroke=0, stroke_col=(0, 0, 0), shadow=8):
    k.chars(s, k.W / 2, y, size, color, kind=kind, spacing=0.06, shadow=shadow, stroke=stroke, stroke_col=stroke_col,
            fn=lambda i, n: (0, -40 * k.u * (1 - k.pin(t0 + i * 0.09, 0.45, _back)) +
                             8 * k.u * math.sin(k.t * 4 + i * 0.8) * k.pin(t0 + 1.2, 0.5),
                             k.pin(t0 + i * 0.09, 0.3), 0.6 + 0.4 * k.pin(t0 + i * 0.09, 0.45, _back)))


def _heart(k, x, y, r, color, alpha=1.0):
    k.circle(x - r * 0.5, y - r * 0.25, r * 0.56, color, alpha)
    k.circle(x + r * 0.5, y - r * 0.25, r * 0.56, color, alpha)
    k.poly([(x - r * 1.03, y - r * 0.05), (x + r * 1.03, y - r * 0.05), (x, y + r * 1.05)], color, alpha)


def _big(k):
    """直式畫面字要比較小（以寬度為準），橫式照原本大小"""
    return 1.0 if k.wide else 0.95


@card("祝福賀卡", "生日快樂\n祝 阿嬤 福如東海", dur=5.0, accent="#FF5E62")
def _生日快樂(k):
    a = k.pout(0.6)
    _confetti(k, alpha=a * k.pin(0, 0.4))
    b = _big(k)
    _bounce_chars(k, k.line(0), k.H * 0.42, 150 * b, (255, 255, 255), 0.2, stroke=10, stroke_col=k.acc)
    k.text(k.line(1), k.W / 2, k.H * 0.42 + 125 * k.u * b, 54 * b, (255, 235, 150), kind="round",
           alpha=k.pin(1.2, 0.5) * a, shadow=6)


@card("祝福賀卡", "新年快樂\n萬事如意 闔家平安", dur=5.0, accent="#C8102E")
def _新年快樂(k):
    a = k.pout(0.6)
    b = _big(k)
    p = k.pin(0, 0.6, _out_cubic)
    bh = 300 * k.u * b
    k.rect(0, k.H / 2 - bh / 2 * p, k.W, k.H / 2 + bh / 2 * p, k.acc, a * 0.92)
    k.hline(0, k.W, k.H / 2 - bh / 2 * p + 10 * k.u, (240, 200, 90), 4 * k.u, a * p)
    k.hline(0, k.W, k.H / 2 + bh / 2 * p - 10 * k.u, (240, 200, 90), 4 * k.u, a * p)
    k.embers(30, (255, 214, 120), a * k.pin(0.5, 0.6), seed=8)
    k.chars(k.line(0), k.W / 2, k.H * 0.47, 130 * b, (255, 222, 130), kind="serif", spacing=0.18, shadow=8,
            fn=lambda i, n: (0, 0, k.pin(0.4 + i * 0.15, 0.4) * a, 1.5 - 0.5 * k.pin(0.4 + i * 0.15, 0.4, _out_cubic)))
    k.text(k.line(1), k.W / 2, k.H * 0.47 + 105 * k.u * b, 46 * b, (255, 240, 210), kind="serif", spacing=0.2,
           alpha=k.pin(1.4, 0.6) * a)


@card("祝福賀卡", "母親節快樂\n媽媽辛苦了 我愛您", dur=5.0, accent="#FF6F91")
def _母親節快樂(k):
    a = k.pout(0.6)
    b = _big(k)
    rng = np.random.default_rng(11)
    for i in range(18):
        x = rng.random() * k.W
        sp = 0.08 + rng.random() * 0.07
        y = (1.1 - ((rng.random() + k.t * sp) % 1.2)) * k.H
        _heart(k, x + math.sin(k.t * 2 + i) * 14 * k.u, y, (14 + rng.random() * 16) * k.u,
               (255, 120 + int(rng.random() * 80), 160), a * 0.75)
    p = k.pin(0.2, 0.6, _back)
    _heart(k, k.W / 2, k.H * 0.3, 70 * k.u * b * p * (1 + 0.06 * math.sin(k.t * 6)), k.acc, a)
    _bounce_chars(k, k.line(0), k.H * 0.5, 120 * b, (255, 255, 255), 0.5, kind="cute", stroke=8, stroke_col=k.acc)
    k.text(k.line(1), k.W / 2, k.H * 0.5 + 110 * k.u * b, 50 * b, (255, 230, 240), kind="round",
           alpha=k.pin(1.5, 0.5) * a, shadow=6)


@card("祝福賀卡", "恭喜畢業\n2026 鵬程萬里", dur=5.0, accent="#1F3A93")
def _恭喜畢業(k):
    a = k.pout(0.6)
    b = _big(k)
    _confetti(k, 30, seed=9, alpha=a * k.pin(0.8, 0.4))
    # 學士帽（從上面掉下來彈一下）
    p = k.pin(0, 0.7, _back)
    cx, cy = k.W / 2, k.H * 0.28 - (1 - p) * 300 * k.u
    s = 120 * k.u * b
    k.poly([(cx - s, cy), (cx, cy - s * 0.45), (cx + s, cy), (cx, cy + s * 0.45)], (30, 30, 40), a)
    k.poly([(cx - s * 0.55, cy + s * 0.2), (cx + s * 0.55, cy + s * 0.2), (cx + s * 0.5, cy + s * 0.65),
            (cx - s * 0.5, cy + s * 0.65)], (30, 30, 40), a)
    k.vline(cx + s * 0.8, cy + 2, cy + s * 0.75, (240, 190, 60), 5 * k.u, a)
    k.circle(cx + s * 0.8, cy + s * 0.8, 9 * k.u, (240, 190, 60), a)
    _bounce_chars(k, k.line(0), k.H * 0.55, 130 * b, (255, 255, 255), 0.5, stroke=9, stroke_col=k.acc)
    k.text(k.line(1), k.W / 2, k.H * 0.55 + 115 * k.u * b, 52 * b, (255, 220, 120), kind="bold",
           alpha=k.pin(1.4, 0.5) * a, shadow=6)


@card("祝福賀卡", "結婚紀念日快樂\n1986 — 2026", dur=5.0, accent="#E8B84A")
def _結婚紀念(k):
    a = k.pout(0.7)
    b = _big(k)
    p = k.pin(0, 0.9, _out_cubic)
    r = 80 * k.u * b
    cy = k.H * 0.3
    off = r * 0.62 * p + (1 - p) * 220 * k.u
    gold = tuple(k.acc)
    k.circle(k.W / 2 - off, cy, r, None, a, outline=gold, width=max(3, 11 * k.u))
    k.circle(k.W / 2 + off, cy, r, None, a, outline=(235, 235, 245), width=max(3, 11 * k.u))
    if p > 0.95:
        k.circle(k.W / 2 + off + r * 0.55, cy - r * 0.8, 9 * k.u, (255, 255, 255), a * abs(math.sin(k.t * 3)))
    k.chars(k.line(0), k.W / 2, k.H * 0.56, 96 * b, (255, 248, 235), kind="serif", spacing=0.12, shadow=8,
            fn=lambda i, n: (0, 16 * k.u * (1 - k.pin(0.6 + i * 0.07, 0.5)), k.pin(0.6 + i * 0.07, 0.5) * a, 1))
    w = 260 * k.u * b * k.pin(1.3, 0.6)
    k.hline(k.W / 2 - w, k.W / 2 + w, k.H * 0.56 + 70 * k.u * b, gold, 2 * k.u, a)
    k.text(k.line(1), k.W / 2, k.H * 0.56 + 120 * k.u * b, 48 * b, gold, kind="latin", spacing=0.12,
           alpha=k.pin(1.6, 0.6) * a, shadow=4)


@card("祝福賀卡", "聖誕快樂\nMerry Christmas", dur=5.0, accent="#1E8A4C")
def _聖誕快樂(k):
    a = k.pout(0.6)
    b = _big(k)
    rng = np.random.default_rng(4)
    for i in range(60):
        x = (rng.random() + math.sin(k.t + i) * 0.01) * k.W
        y = ((rng.random() + k.t * (0.05 + rng.random() * 0.05)) % 1.0) * k.H
        k.circle(x, y, (2 + rng.random() * 4) * k.u, (255, 255, 255), a * 0.85)
    cx, base = k.W / 2, k.H * 0.42
    s = 110 * k.u * b
    for j in range(3):                      # 三層樹
        p = k.pin(j * 0.2, 0.5, _back)
        w = s * (1.0 - j * 0.25) * p
        y0 = base - j * s * 0.55
        k.poly([(cx - w, y0), (cx + w, y0), (cx, y0 - s * 0.85 * p)], k.acc, a)
    k.rect(cx - s * 0.12, base, cx + s * 0.12, base + s * 0.25, (110, 70, 40), a)
    sp = k.pin(0.7, 0.4, _back)
    ty = base - 2 * s * 0.55 - s * 0.85
    k.circle(cx, ty, 18 * k.u * b * sp * (1 + 0.15 * math.sin(k.t * 6)), (255, 215, 80), a)
    for i, (dx, dy) in enumerate([(-0.5, -0.15), (0.4, -0.35), (-0.2, -0.75), (0.25, -1.05), (0.6, 0.0)]):
        k.circle(cx + dx * s, base + dy * s, 9 * k.u * b, [(230, 50, 60), (255, 215, 80), (80, 160, 255)][i % 3],
                 a * k.pin(0.9 + i * 0.1, 0.3))
    k.text(k.line(0), k.W / 2, base + s * 0.75, 110 * b, (255, 255, 255), kind="bold", alpha=k.pin(1.0, 0.5) * a,
           stroke=int(7 * b), stroke_col=(200, 30, 40), shadow=8)
    k.text(k.line(1), k.W / 2, base + s * 0.75 + 105 * k.u * b, 64 * b, (255, 232, 170), kind="script",
           alpha=k.pin(1.4, 0.5) * a, shadow=7)


# ---------------------------------------------------------------- v3.13 祝福賀卡再加 6 張
@card("祝福賀卡", "父親節快樂\n爸爸 您辛苦了", dur=5.0, accent="#2B6CB0")
def _父親節快樂(k):
    a = k.pout(0.6)
    b = _big(k)
    # 領帶（從上面掉下來晃一下）
    p = k.pin(0, 0.7, _back)
    cx, cy = k.W / 2, k.H * 0.12 - (1 - p) * 260 * k.u
    s = 120 * k.u * b
    sw = math.sin(k.t * 3) * 0.06 * k.pin(0.7, 0.4)
    knot = [(cx - s * 0.35, cy), (cx + s * 0.35, cy), (cx + s * 0.22, cy + s * 0.4), (cx - s * 0.22, cy + s * 0.4)]
    body = [(cx - s * 0.22 + sw * s, cy + s * 0.4), (cx + s * 0.22 + sw * s, cy + s * 0.4),
            (cx + s * 0.45 + sw * s * 2, cy + s * 1.7), (cx + sw * s * 2.4, cy + s * 2.05), (cx - s * 0.45 + sw * s * 2, cy + s * 1.7)]
    k.poly(knot, k.acc, a)
    k.poly(body, k.acc, a)
    for j in range(3):
        y = cy + s * (0.75 + j * 0.4)
        k.hline(cx - s * 0.3 + sw * s * 2, cx + s * 0.3 + sw * s * 2, y, (255, 215, 90), 5 * k.u, a * 0.9)
    _bounce_chars(k, k.line(0), k.H * 0.6, 120 * b, (255, 255, 255), 0.5, stroke=9, stroke_col=k.acc)
    k.text(k.line(1), k.W / 2, k.H * 0.6 + 112 * k.u * b, 52 * b, (200, 225, 255), kind="round",
           alpha=k.pin(1.4, 0.5) * a, shadow=6)


@card("祝福賀卡", "中秋節快樂\n月圓人團圓", dur=5.0, accent="#F2B33D")
def _中秋節快樂(k):
    a = k.pout(0.6)
    b = _big(k)
    p = k.pin(0, 0.9, _out_cubic)
    r = 120 * k.u * b
    mx, my = k.W / 2, k.H * 0.28 + (1 - p) * 120 * k.u
    k.circle(mx, my, r * 1.35, (255, 226, 140), a * 0.18 * p)
    k.circle(mx, my, r, (255, 232, 160), a * p)
    for dx, dy, rr in ((-0.3, -0.2, 0.16), (0.25, 0.15, 0.12), (-0.05, 0.35, 0.09)):
        k.circle(mx + dx * r, my + dy * r, rr * r, (240, 205, 120), a * p * 0.8)
    # 兩邊燈籠輕輕晃
    for side in (-1, 1):
        lx = k.W / 2 + side * (k.W * 0.33 if k.wide else k.W * 0.36)
        top = k.H * 0.05
        ang = math.sin(k.t * 2 + side) * 0.08
        ly = k.H * 0.3 * k.pin(0.3, 0.6, _back)
        cx = lx + math.sin(ang) * ly
        k.vline(lx, top, top + ly * 0.6, (120, 80, 40), 3 * k.u, a)
        lw, lh = 52 * k.u * b, 70 * k.u * b
        k.rect(cx - lw, top + ly * 0.6, cx + lw, top + ly * 0.6 + lh * 2, (220, 40, 40), a, radius=lw * 0.8)
        k.rect(cx - lw * 0.6, top + ly * 0.6 - 6 * k.u, cx + lw * 0.6, top + ly * 0.6 + 8 * k.u, (240, 190, 60), a)
        k.rect(cx - lw * 0.6, top + ly * 0.6 + lh * 2 - 8 * k.u, cx + lw * 0.6, top + ly * 0.6 + lh * 2 + 6 * k.u,
               (240, 190, 60), a)
        k.circle(cx, top + ly * 0.6 + lh, lw * 0.45, (255, 200, 90), a * (0.35 + 0.15 * math.sin(k.t * 5 + side)))
    k.chars(k.line(0), k.W / 2, k.H * 0.6, 118 * b, (255, 236, 170), kind="serif", spacing=0.12, shadow=8,
            fn=lambda i, n: (0, 18 * k.u * (1 - k.pin(0.6 + i * 0.12, 0.5)), k.pin(0.6 + i * 0.12, 0.5) * a, 1))
    k.text(k.line(1), k.W / 2, k.H * 0.6 + 108 * k.u * b, 54 * b, (255, 250, 230), kind="serif", spacing=0.2,
           alpha=k.pin(1.5, 0.6) * a, shadow=5)


@card("祝福賀卡", "早安\n平安喜樂 天天開心", dur=5.0, accent="#FF8A00")
def _早安(k):
    a = k.pout(0.6)
    b = _big(k)
    p = k.pin(0, 1.0, _out_cubic)
    sx, sy = k.W / 2, k.H * 0.3 + (1 - p) * 160 * k.u
    r = 80 * k.u * b
    for j in range(12):
        ang = j / 12 * 2 * math.pi + k.t * 0.5
        x0, y0 = sx + math.cos(ang) * r * 1.25, sy + math.sin(ang) * r * 1.25
        x1, y1 = sx + math.cos(ang) * r * 1.65, sy + math.sin(ang) * r * 1.65
        k.poly([(x0 - math.sin(ang) * 8 * k.u, y0 + math.cos(ang) * 8 * k.u),
                (x0 + math.sin(ang) * 8 * k.u, y0 - math.cos(ang) * 8 * k.u), (x1, y1)], (255, 190, 40), a * p)
    k.circle(sx, sy, r, (255, 200, 50), a * p)
    k.circle(sx - r * 0.32, sy - r * 0.1, r * 0.09, (120, 70, 20), a * p)
    k.circle(sx + r * 0.32, sy - r * 0.1, r * 0.09, (120, 70, 20), a * p)
    k.circle(sx, sy + r * 0.28, r * 0.22, (230, 90, 60), a * p)
    k.circle(sx, sy + r * 0.18, r * 0.22, (255, 200, 50), a * p)
    cols = [(255, 70, 70), (255, 150, 30), (60, 190, 80), (40, 150, 255), (170, 80, 230)]
    k.chars(k.line(0), k.W / 2, k.H * 0.58, 150 * b, None, kind="bold", spacing=0.08, shadow=8, stroke=10,
            stroke_col=(255, 255, 255),
            fn=lambda i, n: (0, -40 * k.u * (1 - k.pin(0.5 + i * 0.15, 0.45, _back)), k.pin(0.5 + i * 0.15, 0.3) * a,
                             0.6 + 0.4 * k.pin(0.5 + i * 0.15, 0.45, _back), cols[i % len(cols)]))
    k.text(k.line(1), k.W / 2, k.H * 0.58 + 130 * k.u * b, 58 * b, (220, 20, 30), kind="bold",
           alpha=k.pin(1.3, 0.5) * a, stroke=6, stroke_col=(255, 235, 90), shadow=4)


@card("祝福賀卡", "晚安\n好夢 明天見", dur=5.0, accent="#5B5FC7")
def _晚安(k):
    a = k.pout(0.6)
    b = _big(k)
    rng = np.random.default_rng(21)
    for i in range(40):
        x, y = rng.random() * k.W, rng.random() * k.H * 0.85
        tw = 0.4 + 0.6 * abs(math.sin(k.t * (1.5 + rng.random() * 2) + i))
        k.circle(x, y, (2 + rng.random() * 3) * k.u, (255, 250, 220), a * tw * k.pin(i * 0.02, 0.4))
    p = k.pin(0, 0.9, _out_cubic)
    r = 95 * k.u * b
    mx, my = k.W / 2 - r * 0.2, k.H * 0.3
    k.circle(mx, my, r * 1.4, (255, 240, 180), a * 0.12 * p)
    def moon(dr, w, h, pad):                     # 彎月：畫一個圓，再挖掉偏右上的一塊（透明）
        dr.ellipse([pad, pad, pad + 2 * r, pad + 2 * r], fill=(255, 238, 170, 255))
        ox, oy = pad + r * 0.45, pad - r * 0.25
        dr.ellipse([ox + r * 0.12, oy + r * 0.12, ox + r * 1.88, oy + r * 1.88], fill=(0, 0, 0, 0))
    k.shape(moon, mx - r, my - r, mx + r, my + r, a * p)
    k.chars(k.line(0), k.W / 2, k.H * 0.58, 130 * b, (255, 245, 210), kind="cute", spacing=0.15, shadow=10,
            fn=lambda i, n: (0, 10 * k.u * math.sin(k.t * 2 + i), k.pin(0.5 + i * 0.2, 0.6) * a, 1))
    k.text(k.line(1), k.W / 2, k.H * 0.58 + 115 * k.u * b, 52 * b, (200, 205, 255), kind="round",
           alpha=k.pin(1.4, 0.6) * a, shadow=6)


@card("祝福賀卡", "謝謝你\n一路有你 真好", dur=5.0, accent="#E0577B")
def _謝謝你(k):
    a = k.pout(0.6)
    b = _big(k)
    p = k.pin(0, 0.6, _back)
    hb = 1 + 0.08 * max(0.0, math.sin(k.t * 7)) * k.pin(0.6, 0.3)
    _heart(k, k.W / 2, k.H * 0.3, 80 * k.u * b * p * hb, k.acc, a)
    _heart(k, k.W / 2 - 150 * k.u * b, k.H * 0.34, 34 * k.u * b * k.pin(0.3, 0.5, _back), (255, 160, 190), a * 0.9)
    _heart(k, k.W / 2 + 150 * k.u * b, k.H * 0.34, 34 * k.u * b * k.pin(0.45, 0.5, _back), (255, 160, 190), a * 0.9)
    _bounce_chars(k, k.line(0), k.H * 0.56, 130 * b, (255, 255, 255), 0.5, kind="cute", stroke=9, stroke_col=k.acc)
    k.text(k.line(1), k.W / 2, k.H * 0.56 + 115 * k.u * b, 52 * b, (255, 225, 235), kind="round",
           alpha=k.pin(1.4, 0.5) * a, shadow=6)


@card("祝福賀卡", "囍\n新婚快樂 永浴愛河", dur=5.0, accent="#D4202C")
def _新婚快樂(k):
    a = k.pout(0.7)
    b = _big(k)
    p = k.pin(0, 0.7, _back)
    s = 150 * k.u * b * p
    cx, cy = k.W / 2, k.H * 0.36
    k.poly([(cx, cy - s * 1.15), (cx + s * 1.15, cy), (cx, cy + s * 1.15), (cx - s * 1.15, cy)], k.acc, a)  # 紅色菱形紙
    k.text(k.line(0), cx, cy, 170 * b * max(0.05, p), (255, 214, 90), kind="serif", alpha=a * k.pin(0.2, 0.4), shadow=4)
    _confetti(k, 26, seed=13, alpha=a * k.pin(0.8, 0.4))
    k.chars(k.line(1), k.W / 2, k.H * 0.36 + 230 * k.u * b, 70 * b, (255, 230, 170), kind="serif", spacing=0.2, shadow=6,
            fn=lambda i, n: (0, 12 * k.u * (1 - k.pin(0.8 + i * 0.08, 0.5)), k.pin(0.8 + i * 0.08, 0.5) * a, 1))


# ---------------------------------------------------------------- v3.14 情人節、元宵節
@card("祝福賀卡", "情人節快樂\nHappy Valentine's Day", dur=5.0, accent="#E8336D")
def _情人節快樂(k):
    a = k.pout(0.6)
    b = _big(k)
    rng = np.random.default_rng(21)
    for i in range(22):                                  # 愛心從下往上飄
        x = rng.random() * k.W
        sp = 0.07 + rng.random() * 0.08
        y = (1.1 - ((rng.random() + k.t * sp) % 1.2)) * k.H
        _heart(k, x + math.sin(k.t * 1.8 + i) * 16 * k.u, y, (10 + rng.random() * 18) * k.u,
               (255, 110 + int(rng.random() * 90), 150 + int(rng.random() * 60)), a * 0.7 * k.pin(0, 0.5))
    p = k.pin(0, 0.6, _back)
    hb = 1 + 0.07 * max(0.0, math.sin(k.t * 6.5)) * k.pin(0.7, 0.3)      # 心跳
    cy = k.H * 0.34
    _heart(k, k.W / 2, cy, 112 * k.u * b * p * hb, (255, 190, 210), a * 0.22)
    _heart(k, k.W / 2, cy, 92 * k.u * b * p * hb, k.acc, a)
    k.chars(k.line(0), k.W / 2, k.H * 0.6, 120 * b, (255, 255, 255), kind="round", spacing=0.08, shadow=8,
            stroke=8, stroke_col=k.acc,
            fn=lambda i, n: (0, -30 * k.u * (1 - k.pin(0.4 + i * 0.08, 0.45, _back)),
                             k.pin(0.4 + i * 0.08, 0.3) * a, 1))
    k.text(k.line(1), k.W / 2, k.H * 0.6 + 120 * k.u * b, 64 * b, (255, 220, 232), kind="script",
           alpha=k.pin(1.3, 0.6) * a, shadow=6)


@card("祝福賀卡", "元宵節快樂\n團團圓圓 花好月圓", dur=5.0, accent="#C8102E")
def _元宵節快樂(k):
    a = k.pout(0.6)
    b = _big(k)
    p = k.pin(0, 0.8, _out_cubic)
    # 滿月（發光）從下面升上來
    mr = 110 * k.u * b
    my = k.H * 0.3 + (1 - p) * k.H * 0.15
    k.circle(k.W / 2, my, mr * 1.6, (255, 236, 170), a * 0.12 * p)
    k.circle(k.W / 2, my, mr * 1.25, (255, 236, 170), a * 0.18 * p)
    k.circle(k.W / 2, my, mr, (255, 232, 160), a * p)
    # 兩邊垂下來的紅燈籠（搖一搖）
    for side in (-1, 1):
        for j in range(2 if k.wide else 1):
            lx = k.W / 2 + side * (k.W * (0.3 + 0.13 * j) if k.wide else k.W * 0.33)
            ly0 = -10 * k.u
            drop = k.pin(0.2 + j * 0.2, 0.7, _back)
            ly = k.H * (0.16 + 0.07 * j) * drop
            sw = math.sin(k.t * 1.7 + side + j) * 10 * k.u
            r = 58 * k.u * b * (1.0 if k.wide else 1.35)
            k.vline(lx, ly0, ly - r * 0.8, (120, 40, 20), 3 * k.u, a)
            k.rect(lx + sw - r * 0.45, ly - r * 0.95, lx + sw + r * 0.45, ly - r * 0.75, (230, 180, 70), a)
            k.circle(lx + sw, ly, r, k.acc, a)
            k.circle(lx + sw - r * 0.3, ly - r * 0.3, r * 0.35, (255, 120, 100), a * 0.5)
            k.rect(lx + sw - r * 0.45, ly + r * 0.75, lx + sw + r * 0.45, ly + r * 0.95, (230, 180, 70), a)
            k.vline(lx + sw, ly + r * 0.95, ly + r * 1.6, (240, 190, 80), 4 * k.u, a)
    k.embers(24, (255, 214, 120), a * k.pin(0.6, 0.6), seed=17)
    k.chars(k.line(0), k.W / 2, k.H * 0.6, 120 * b, (255, 222, 130), kind="serif", spacing=0.15, shadow=8,
            fn=lambda i, n: (0, 0, k.pin(0.5 + i * 0.14, 0.4) * a, 1.4 - 0.4 * k.pin(0.5 + i * 0.14, 0.4, _out_cubic)))
    k.text(k.line(1), k.W / 2, k.H * 0.6 + 110 * k.u * b, 52 * b, (255, 240, 210), kind="serif", spacing=0.2,
           alpha=k.pin(1.5, 0.6) * a, shadow=6)


# ---------------------------------------------------------------- v3.15 教師節
@card("祝福賀卡", "教師節快樂\n老師 謝謝您", dur=5.0, accent="#2F855A")
def _教師節快樂(k):
    a = k.pout(0.6)
    b = _big(k)
    cx, cy = k.W / 2, k.H * 0.34
    # 打開的書（從中間翻開）
    p = k.pin(0, 0.7, _back)
    bw, bh = 150 * k.u * b, 100 * k.u * b
    for side in (-1, 1):
        w = bw * p
        pts = [(cx, cy - bh * 0.55), (cx + side * w, cy - bh * 0.7), (cx + side * w, cy + bh * 0.45), (cx, cy + bh * 0.6)]
        k.poly(pts, (250, 248, 236), a)
        for j in range(4):                           # 書頁上的線
            y = cy - bh * 0.35 + j * bh * 0.2
            k.hline(min(cx, cx + side * w * 0.8), max(cx, cx + side * w * 0.8), y + (0 if side < 0 else 0),
                    (190, 200, 210), 3 * k.u, a * p)
    k.vline(cx, cy - bh * 0.55, cy + bh * 0.6, k.acc, 6 * k.u, a)
    # 蘋果掉到書上彈一下
    q = k.pin(0.5, 0.6, _back)
    ar = 40 * k.u * b
    ay = cy - bh * 0.6 - ar * 0.7 - (1 - q) * 220 * k.u
    k.circle(cx - ar * 0.42, ay, ar * 0.72, (220, 40, 50), a * k.pin(0.5, 0.2))
    k.circle(cx + ar * 0.42, ay, ar * 0.72, (220, 40, 50), a * k.pin(0.5, 0.2))
    k.circle(cx, ay + ar * 0.15, ar * 0.75, (205, 30, 45), a * k.pin(0.5, 0.2))
    k.circle(cx - ar * 0.45, ay - ar * 0.25, ar * 0.2, (255, 170, 170), a * 0.6 * k.pin(0.5, 0.2))
    k.vline(cx, ay - ar * 1.05, ay - ar * 0.55, (110, 70, 30), 5 * k.u, a * k.pin(0.5, 0.2))
    k.poly([(cx + 3 * k.u, ay - ar * 0.85), (cx + ar * 0.6, ay - ar * 1.15), (cx + ar * 0.2, ay - ar * 0.7)],
           (70, 160, 80), a * k.pin(0.5, 0.2))
    _bounce_chars(k, k.line(0), k.H * 0.62, 118 * b, (255, 255, 255), 0.9, stroke=9, stroke_col=k.acc)
    k.text(k.line(1), k.W / 2, k.H * 0.62 + 112 * k.u * b, 54 * b, (210, 245, 220), kind="round",
           alpha=k.pin(1.6, 0.5) * a, shadow=6)


# ---------------------------------------------------------------- v3.81 冬至
@card("祝福賀卡", "冬至快樂\n吃湯圓 好團圓", dur=5.0, accent="#D9485F")
def _冬至快樂(k):
    a = k.pout(0.6)
    b = _big(k)
    cx, cy = k.W / 2, k.H * 0.36
    bw = 170 * k.u * b * (1.0 if k.wide else 1.2)
    # 一碗紅豆湯（碗從下面彈上來）
    p = k.pin(0, 0.6, _back)
    oy = (1 - p) * 160 * k.u
    ba = a * k.pin(0, 0.25)
    k.shape(lambda dr, w, h, pad: dr.ellipse([pad, pad, pad + w, pad + h], fill=(255, 190, 150, 255)),
            cx - bw * 1.1, cy + oy - bw * 0.45, cx + bw * 1.1, cy + oy + bw * 0.95, ba * 0.22, blur=30 * k.u)   # 碗後面暖暖的光
    k.shape(lambda dr, w, h, pad: dr.pieslice([pad, pad - h, pad + w, pad + h], 0, 180, fill=(250, 246, 238, 255)),
            cx - bw, cy + oy, cx + bw, cy + oy + bw * 0.78, ba)                     # 碗身（下半圓）
    k.shape(lambda dr, w, h, pad: dr.pieslice([pad, pad - h, pad + w, pad + h], 0, 180, outline=(217, 72, 95, 255),
                                              width=max(2, int(8 * k.u))),
            cx - bw, cy + oy, cx + bw, cy + oy + bw * 0.78, ba)
    k.rect(cx - bw * 0.3, cy + oy + bw * 0.76, cx + bw * 0.3, cy + oy + bw * 0.86, (235, 228, 218), ba, radius=6 * k.u)
    k.shape(lambda dr, w, h, pad: dr.ellipse([pad, pad, pad + w, pad + h], fill=(150, 46, 52, 255)),
            cx - bw * 0.96, cy + oy - bw * 0.1, cx + bw * 0.96, cy + oy + bw * 0.1, ba)   # 湯面
    # 湯圓一顆一顆跳進碗裡
    balls = [(-0.45, (255, 255, 255)), (0.05, (255, 196, 206)), (0.5, (255, 255, 255)), (-0.18, (255, 196, 206)), (0.28, (255, 255, 255))]
    for j, (u, col) in enumerate(balls):
        q = k.pin(0.45 + j * 0.16, 0.5, _back)
        if q <= 0:
            continue
        r = 30 * k.u * b * (1.0 if k.wide else 1.15)
        bx = cx + u * bw
        by = cy + oy - r * 0.35 - (1 - q) * 260 * k.u
        if j >= 3:
            by -= r * 0.55
        k.circle(bx, by, r, col, a)
        k.circle(bx - r * 0.35, by - r * 0.35, r * 0.28, (255, 255, 255), a * 0.8)
    # 熱氣
    for j in range(3):
        st = k.pin(1.3 + j * 0.2, 0.6)
        if st <= 0:
            continue
        sx = cx + (j - 1) * bw * 0.35
        top = cy + oy - bw * 0.25
        pts = []
        for s in range(14):
            t = s / 13
            pts.append((sx + math.sin(t * 6 + k.t * 2.2 + j) * 16 * k.u, top - t * bw * 0.75))
        k.shape(lambda dr, w, h, pad, pts=pts, x0=sx - 40 * k.u, y0=top - bw * 0.8:
                dr.line([(px - x0 + pad, py - y0 + pad) for px, py in pts], fill=(255, 255, 255, 255), width=max(2, int(9 * k.u))),
                sx - 40 * k.u, top - bw * 0.8, sx + 40 * k.u, top + 4 * k.u, a * st * 0.55, blur=4 * k.u)
    _bounce_chars(k, k.line(0), k.H * 0.66, 118 * b, (255, 255, 255), 1.0, stroke=9, stroke_col=k.acc)
    k.text(k.line(1), k.W / 2, k.H * 0.66 + 112 * k.u * b, 54 * b, (255, 230, 225), kind="round",
           alpha=k.pin(1.7, 0.5) * a, shadow=6)


from . import charts as _charts  # noqa: E402,F401  （v5.4 圖表數據：放在最後才不會循環 import）
