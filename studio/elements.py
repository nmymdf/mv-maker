"""元素：會動的光效、粒子、邊框、箭頭標示、裝飾、動態背景。全部用程式即時畫（RGBA，整個畫面大小）。

render(name, t, dur, W, H, accent) → (H, W, 4) uint8
"""
from __future__ import annotations

import math
import zlib
from functools import lru_cache

import cv2
import numpy as np

from .fx import hex_rgb

CATS = ["光效", "粒子", "邊框", "箭頭標示", "裝飾", "背景"]
ELEMENTS: dict[str, tuple[str, str]] = {}          # 名稱 → (分類, 預設顏色)


def _reg(cat, color="#FFFFFF"):
    def deco(fn):
        ELEMENTS[fn.__name__.lstrip("_")] = (cat, color)
        _FN[fn.__name__.lstrip("_")] = fn
        return fn
    return deco


_FN: dict = {}


def render(name: str, t: float, dur: float, W: int, H: int, accent: str = "") -> np.ndarray:
    fn = _FN.get(name)
    if fn is None:
        return np.zeros((H, W, 4), np.uint8)
    if min(W, H) < 48 and W > 0 and H > 0:
        # 很小的縮圖：放大畫再縮小（有些元素的間距會變 0 算不出來）
        k = 48.0 / min(W, H)
        big = render(name, t, dur, max(48, int(round(W * k))), max(48, int(round(H * k))), accent)
        import cv2
        return cv2.resize(big, (W, H), interpolation=cv2.INTER_AREA)
    col = hex_rgb(accent or ELEMENTS[name][1])
    if getattr(fn, "static", False):
        return _static(name, W, H, col)
    ctx = _Ctx(name, t, dur, W, H, col)
    out = fn(ctx)
    return out if out is not None else ctx.out()


@lru_cache(maxsize=24)
def _static(name, W, H, col):
    ctx = _Ctx(name, 0.0, 1.0, W, H, col)
    out = _FN[name](ctx)
    return out if out is not None else ctx.out()


_SOFT_EXTRA = {"散景背景", "極光", "煙霧", "漸層旋轉", "漸層流動紫藍", "漸層流動夕陽", "漸層流動海洋", "漸層流動粉彩",
               "漸層流動森林", "暗角"}
_NOT_SOFT = {"光線掃過", "霓虹光環", "星芒閃耀", "閃光燈", "太陽光束"}


def is_soft(name: str) -> bool:
    """很柔、沒有銳利線條的元素：輸出時可以用一半解析度畫再放大。"""
    if name in _NOT_SOFT:
        return False
    return ELEMENTS.get(name, ("",))[0] == "光效" or name in _SOFT_EXTRA


def is_background(name: str) -> bool:
    return ELEMENTS.get(name, ("",))[0] == "背景"


class _Ctx:
    def __init__(self, name, t, dur, W, H, col):
        self.name, self.t, self.dur, self.W, self.H, self.col = name, t, dur, W, H, col
        self.s = min(W, H) / 720.0                   # 線條、粒子大小的比例
        self.rgb = np.zeros((H, W, 3), np.uint8)
        self.a = np.zeros((H, W), np.uint8)
        self.seed = zlib.crc32(name.encode("utf-8"))

    def rng(self, k=0):
        return np.random.default_rng(self.seed + k)

    def out(self):
        return cv2.merge([self.rgb[..., 0], self.rgb[..., 1], self.rgb[..., 2], self.a])

    # 畫在 rgb 與 alpha 上
    def circle(self, x, y, r, col=None, alpha=255, thick=-1):
        col = col or self.col
        c = (int(x), int(y))
        r = max(1, int(r))
        cv2.circle(self.rgb, c, r, tuple(int(v) for v in col), thick, cv2.LINE_AA)
        cv2.circle(self.a, c, r, int(alpha), thick, cv2.LINE_AA)

    def line(self, p1, p2, col=None, alpha=255, thick=2):
        col = col or self.col
        p1 = (int(p1[0]), int(p1[1]))
        p2 = (int(p2[0]), int(p2[1]))
        cv2.line(self.rgb, p1, p2, tuple(int(v) for v in col), max(1, int(thick)), cv2.LINE_AA)
        cv2.line(self.a, p1, p2, int(alpha), max(1, int(thick)), cv2.LINE_AA)

    def poly(self, pts, col=None, alpha=255, fill=True, thick=2):
        col = col or self.col
        p = np.array(pts, np.int32).reshape(-1, 1, 2)
        if fill:
            cv2.fillPoly(self.rgb, [p], tuple(int(v) for v in col), cv2.LINE_AA)
            cv2.fillPoly(self.a, [p], int(alpha), cv2.LINE_AA)
        else:
            cv2.polylines(self.rgb, [p], True, tuple(int(v) for v in col), max(1, int(thick)), cv2.LINE_AA)
            cv2.polylines(self.a, [p], True, int(alpha), max(1, int(thick)), cv2.LINE_AA)

    def rect(self, x0, y0, x1, y1, col=None, alpha=255, thick=-1):
        col = col or self.col
        cv2.rectangle(self.rgb, (int(x0), int(y0)), (int(x1), int(y1)), tuple(int(v) for v in col), int(thick))
        cv2.rectangle(self.a, (int(x0), int(y0)), (int(x1), int(y1)), int(alpha), int(thick))

    def glow(self, sigma=6, gain=1.6):
        """讓已經畫的東西發光（縮小算模糊再放大，快很多；光暈保留原本的顏色）"""
        k = max(1.0, sigma * self.s)
        f = 4 if k > 6 else 2 if k > 1.5 else 1
        h, w = max(2, self.H // f), max(2, self.W // f)
        a_f = self.a.astype(np.float32)
        a_s = cv2.resize(a_f, (w, h), interpolation=cv2.INTER_AREA)
        prem = cv2.resize(cv2.multiply(self.rgb.astype(np.float32), cv2.merge([a_f * (1 / 255)] * 3)), (w, h),
                          interpolation=cv2.INTER_AREA)
        ga = cv2.GaussianBlur(a_s, (0, 0), k / f)
        gp = cv2.GaussianBlur(prem, (0, 0), k / f)
        col = cv2.divide(gp, cv2.merge([cv2.max(ga * (1 / 255), 1e-3)] * 3))
        ga = cv2.resize(cv2.min(ga * gain, 255.0), (self.W, self.H), interpolation=cv2.INTER_LINEAR)
        col = cv2.resize(np.minimum(col, 255.0), (self.W, self.H), interpolation=cv2.INTER_LINEAR)
        na = cv2.max(a_f, ga)
        k0 = cv2.divide(a_f, cv2.max(na, 1.0))
        # rgb*k0 + col*(1-k0) = col + (rgb-col)*k0
        out = cv2.add(col, cv2.multiply(cv2.subtract(self.rgb.astype(np.float32), col), cv2.merge([k0] * 3)))
        self.rgb = np.clip(out, 0, 255).astype(np.uint8)
        self.a = na.astype(np.uint8)

    def field(self, f, col=None):
        """用 0~1 的強度圖畫一片顏色（低解析算再放大）"""
        col = np.array(col or self.col, np.float32)
        f = np.clip(np.asarray(f, np.float32), 0, 1)
        if f.shape != (self.H, self.W):
            f = cv2.resize(f, (self.W, self.H), interpolation=cv2.INTER_LINEAR)
        k = f[..., None]
        self.rgb = np.clip(self.rgb.astype(np.float32) * (1 - k) + col * k, 0, 255).astype(np.uint8)
        self.a = np.maximum(self.a, (f * 255).astype(np.uint8))

    def grid(self, scale=4):
        """低解析座標網格（0~1）"""
        h, w = max(2, self.H // scale), max(2, self.W // scale)
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        return x / w, y / h


def _ease(p):
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)


def _hsv(h, s=1.0, v=1.0):
    c = cv2.cvtColor(np.uint8([[[int(h % 180), int(s * 255), int(v * 255)]]]), cv2.COLOR_HSV2RGB)[0, 0]
    return tuple(int(x) for x in c)


def _mix(c1, c2, k):
    return tuple(int(a * (1 - k) + b * k) for a, b in zip(c1, c2))


# ================================================================ 光效
def _leak(ctx, cols, speed=0.25):
    x, y = ctx.grid(8)
    f = np.zeros_like(x)
    rgb = np.zeros(x.shape + (3,), np.float32)
    for i, c in enumerate(cols):
        ph = ctx.t * speed + i * 1.7
        cx = 0.5 + 0.6 * math.sin(ph * 1.3 + i)
        cy = 0.5 + 0.5 * math.cos(ph * 0.9 + i * 2)
        r = 0.35 + 0.1 * math.sin(ph * 2)
        g = np.exp(-(((x - cx) * 1.0) ** 2 + ((y - cy) * 1.5) ** 2) / (r * r))
        rgb += g[..., None] * np.array(c, np.float32)
        f = np.maximum(f, g)
    rgb = rgb / np.maximum(1e-3, f[..., None] * 1.0 + 1e-3)
    big = cv2.resize(np.clip(rgb, 0, 255).astype(np.uint8), (ctx.W, ctx.H), interpolation=cv2.INTER_LINEAR)
    a = cv2.resize((np.clip(f * 0.75, 0, 1) * 255).astype(np.uint8), (ctx.W, ctx.H), interpolation=cv2.INTER_LINEAR)
    ctx.rgb, ctx.a = big, a


@_reg("光效", "#FFA040")
def _漏光暖橘(ctx):
    _leak(ctx, [(255, 140, 40), (255, 80, 30), (255, 200, 90)])


@_reg("光效", "#7FB2FF")
def _漏光冷藍(ctx):
    _leak(ctx, [(90, 150, 255), (120, 220, 255), (160, 120, 255)])


@_reg("光效", "#FF8FC0")
def _漏光粉紅(ctx):
    _leak(ctx, [(255, 120, 180), (255, 170, 120), (255, 90, 140)])


@_reg("光效", "#FFD878")
def _漏光金色(ctx):
    _leak(ctx, [(255, 210, 110), (255, 170, 60), (255, 240, 180)])


@_reg("光效", "#FFFFFF")
def _漏光彩虹(ctx):
    _leak(ctx, [_hsv(ctx.t * 20 + k * 30) for k in range(4)], 0.35)


def _flare(ctx, col):
    W, H, t = ctx.W, ctx.H, ctx.t
    cx = W * (0.15 + 0.7 * ((t * 0.08) % 1))
    cy = H * 0.25
    ctx.circle(cx, cy, 70 * ctx.s, col, 255)
    ctx.circle(cx, cy, 35 * ctx.s, (255, 255, 245), 255)
    vx, vy = W / 2 - cx, H / 2 - cy
    for k, (d, r, a) in enumerate([(0.5, 25, 70), (0.9, 45, 50), (1.3, 15, 90), (1.7, 70, 35), (2.1, 30, 60)]):
        ctx.circle(cx + vx * d, cy + vy * d, r * ctx.s, _mix(col, (120, 200, 255), k / 5), a)
    ctx.line((cx - 420 * ctx.s, cy), (cx + 420 * ctx.s, cy), col, 200, 4 * ctx.s)
    ctx.glow(30, 2.4)


@_reg("光效", "#FFD27A")
def _鏡頭光暈金(ctx):
    _flare(ctx, ctx.col)


@_reg("光效", "#8CC8FF")
def _鏡頭光暈藍(ctx):
    _flare(ctx, ctx.col)


def _bokeh(ctx, cols):
    r = ctx.rng()
    n = 26
    for i in range(n):
        x = (r.random() + ctx.t * (0.01 + r.random() * 0.02)) % 1.2 - 0.1
        y = (r.random() + math.sin(ctx.t * 0.5 + i) * 0.02)
        rad = (20 + r.random() * 60) * ctx.s
        a = 40 + 60 * (0.5 + 0.5 * math.sin(ctx.t * (0.5 + r.random()) + i))
        ctx.circle(x * ctx.W, y * ctx.H, rad, cols[i % len(cols)], a)
    ctx.a = cv2.GaussianBlur(ctx.a, (0, 0), 2 * ctx.s + 0.5)


@_reg("光效", "#FFC070")
def _散景光斑暖(ctx):
    _bokeh(ctx, [(255, 200, 120), (255, 160, 80), (255, 230, 170)])


@_reg("光效", "#90C0FF")
def _散景光斑冷(ctx):
    _bokeh(ctx, [(140, 190, 255), (180, 160, 255), (120, 230, 255)])


@_reg("光效", "#FFFFFF")
def _散景光斑彩色(ctx):
    _bokeh(ctx, [_hsv(k * 25 + ctx.t * 10, 0.6) for k in range(7)])


@_reg("光效", "#FFFFFF")
def _閃光燈(ctx):
    p = (ctx.t % 1.2)
    k = max(0.0, 1 - p / 0.25) if p < 0.25 else 0.0
    ctx.rgb[:] = 255
    ctx.a[:] = int(255 * k)


@_reg("光效", "#FFFFFF")
def _光線掃過(ctx):
    x, y = ctx.grid(4)
    p = (ctx.t / max(0.6, min(2.0, ctx.dur))) % 1.0 * 1.8 - 0.4
    d = (x + y * 0.4) - p
    f = np.exp(-(d / 0.06) ** 2) * 0.8
    ctx.field(f)


@_reg("光效", "#FFE6A0")
def _太陽光束(ctx):
    x, y = ctx.grid(4)
    ang = np.arctan2(y + 0.2, x - 0.85)
    rays = (0.5 + 0.5 * np.sin(ang * 22 + ctx.t * 0.8)) ** 6
    fall = np.clip(1.2 - np.hypot(x - 0.85, y + 0.2), 0, 1)
    ctx.field(rays * fall * 0.7)


@_reg("光效", "#40E0FF")
def _霓虹光環(ctx):
    r = min(ctx.W, ctx.H) * 0.33 * (1 + 0.03 * math.sin(ctx.t * 4))
    ctx.circle(ctx.W / 2, ctx.H / 2, r, _hsv(ctx.t * 30 + 90) if ctx.col == (64, 224, 255) else ctx.col, 255,
               int(8 * ctx.s))
    ctx.glow(14, 2.2)


@_reg("光效", "#FFFFFF")
def _星芒閃耀(ctx):
    r = ctx.rng()
    for i in range(7):
        x, y = r.random() * ctx.W, r.random() * ctx.H
        k = max(0.0, math.sin(ctx.t * 2.5 + i * 1.3))
        L = (60 + 90 * r.random()) * ctx.s * k
        if L < 2:
            continue
        ctx.line((x - L, y), (x + L, y), None, 255 * k, 3 * ctx.s)
        ctx.line((x, y - L), (x, y + L), None, 255 * k, 3 * ctx.s)
        ctx.circle(x, y, 7 * ctx.s, None, 255 * k)
    ctx.glow(8, 2.0)


# ================================================================ 粒子
def _fall(ctx, n, size, speed, drift, draw, k=0, up=False, wind=0.0):
    r = ctx.rng(k)
    xs, ys = r.random(n), r.random(n)
    sz, sp, ph = 0.5 + r.random(n), 0.6 + r.random(n) * 0.8, r.random(n) * 6.28
    for i in range(n):
        y = (ys[i] + ctx.t * speed * sp[i]) % 1.1 - 0.05
        if up:
            y = 1.05 - y
        x = (xs[i] + math.sin(ctx.t * 1.2 + ph[i]) * drift + ctx.t * wind * sp[i]) % 1.0
        draw(ctx, x * ctx.W, y * ctx.H, size * sz[i] * ctx.s, ph[i] + ctx.t * 2 * sp[i], i)


def _dot(ctx, x, y, s, a, i):
    ctx.circle(x, y, s, None, 235)


@_reg("粒子", "#FFFFFF")
def _飄雪(ctx):
    _fall(ctx, 90, 4, 0.12, 0.02, _dot)


@_reg("粒子", "#FFFFFF")
def _大雪紛飛(ctx):
    _fall(ctx, 200, 6, 0.2, 0.03, _dot, 1, wind=0.05)
    ctx.a = cv2.GaussianBlur(ctx.a, (0, 0), 0.8)


@_reg("粒子", "#C8D8F0")
def _下雨(ctx):
    def d(ctx, x, y, s, a, i):
        ctx.line((x, y), (x - 6 * ctx.s, y + 40 * ctx.s), None, 170, 1.5 * ctx.s)
    _fall(ctx, 160, 1, 1.2, 0.0, d)


@_reg("粒子", "#FFFFFF")
def _雷雨閃電(ctx):
    _下雨(ctx)
    p = ctx.t % 3.0
    if p < 0.15 or 0.3 < p < 0.38:
        ctx.a = np.maximum(ctx.a, 140).astype(np.uint8)
        ctx.rgb[ctx.a == 140] = (230, 235, 255)


def _confetti(ctx, x, y, s, a, i):
    col = _hsv(i * 37)
    w, h = 10 * s / 4, 5 * s / 4 * abs(math.cos(a))
    ca, sa = math.cos(a), math.sin(a)
    pts = [(x + dx * ca - dy * sa, y + dx * sa + dy * ca) for dx, dy in ((-w, -h), (w, -h), (w, h), (-w, h))]
    ctx.poly(pts, col, 255)


@_reg("粒子", "#FFFFFF")
def _彩帶(ctx):
    _fall(ctx, 110, 4, 0.25, 0.04, _confetti)


@_reg("粒子", "#FFD36A")
def _金色紙片(ctx):
    def d(ctx, x, y, s, a, i):
        col = _mix((255, 220, 120), (200, 150, 40), (i % 5) / 5)
        _confetti.__wrapped__(ctx, x, y, s, a, i, col) if False else None
        w, h = 9 * s / 4, 5 * s / 4 * abs(math.cos(a))
        ca, sa = math.cos(a), math.sin(a)
        pts = [(x + dx * ca - dy * sa, y + dx * sa + dy * ca) for dx, dy in ((-w, -h), (w, -h), (w, h), (-w, h))]
        ctx.poly(pts, col, 255)
    _fall(ctx, 120, 4, 0.22, 0.04, d)


def _heart_pts(x, y, s, rot=0.0):
    pts = []
    for k in range(40):
        u = k / 40 * 2 * math.pi
        hx = 16 * math.sin(u) ** 3
        hy = -(13 * math.cos(u) - 5 * math.cos(2 * u) - 2 * math.cos(3 * u) - math.cos(4 * u))
        cr, sr = math.cos(rot), math.sin(rot)
        pts.append((x + (hx * cr - hy * sr) * s / 16, y + (hx * sr + hy * cr) * s / 16))
    return pts


@_reg("粒子", "#FF5C8A")
def _愛心飄落(ctx):
    def d(ctx, x, y, s, a, i):
        ctx.poly(_heart_pts(x, y, s * 3, math.sin(a) * 0.4), _mix(ctx.col, (255, 180, 200), (i % 4) / 4), 230)
    _fall(ctx, 40, 6, 0.12, 0.03, d)


@_reg("粒子", "#FF5C8A")
def _愛心上升(ctx):
    def d(ctx, x, y, s, a, i):
        ctx.poly(_heart_pts(x, y, s * 3, math.sin(a) * 0.3), _mix(ctx.col, (255, 200, 220), (i % 3) / 3), 220)
    _fall(ctx, 35, 6, 0.15, 0.03, d, up=True)


@_reg("粒子", "#E8FF8A")
def _螢火蟲(ctx):
    r = ctx.rng()
    for i in range(40):
        x = (r.random() + 0.05 * math.sin(ctx.t * 0.7 + i)) * ctx.W
        y = (r.random() + 0.05 * math.cos(ctx.t * 0.5 + i * 2)) * ctx.H
        k = 0.5 + 0.5 * math.sin(ctx.t * (1 + r.random() * 2) + i)
        ctx.circle(x, y, 5 * ctx.s, None, 255 * k)
    ctx.glow(10, 2.2)


@_reg("粒子", "#BFE8FF")
def _泡泡(ctx):
    def d(ctx, x, y, s, a, i):
        ctx.circle(x, y, s * 4, None, 160, max(1, int(2 * ctx.s)))
        ctx.circle(x - s * 1.5, y - s * 1.5, s * 0.8, (255, 255, 255), 220)
    _fall(ctx, 30, 6, 0.1, 0.03, d, up=True)


@_reg("粒子", "#FFB7D0")
def _櫻花瓣(ctx):
    def d(ctx, x, y, s, a, i):
        ca, sa = math.cos(a), math.sin(a)
        pts = []
        for k in range(16):
            u = k / 16 * 2 * math.pi
            px, py = math.cos(u) * s * 2.2, math.sin(u) * s * 1.2 * (1 - 0.3 * math.cos(u))
            pts.append((x + px * ca - py * sa, y + px * sa + py * ca))
        ctx.poly(pts, _mix(ctx.col, (255, 235, 240), (i % 3) / 3), 235)
    _fall(ctx, 50, 5, 0.12, 0.05, d, wind=0.03)


@_reg("粒子", "#E0702A")
def _楓葉飄落(ctx):
    def d(ctx, x, y, s, a, i):
        pts = []
        for k in range(10):
            u = k / 10 * 2 * math.pi + a
            rr = s * (3.2 if k % 2 == 0 else 1.4)
            pts.append((x + math.cos(u) * rr, y + math.sin(u) * rr))
        ctx.poly(pts, _mix(ctx.col, (200, 60, 30), (i % 4) / 4), 240)
    _fall(ctx, 30, 6, 0.1, 0.05, d, wind=0.02)


@_reg("粒子", "#FFFFFF")
def _星光閃爍(ctx):
    r = ctx.rng()
    for i in range(60):
        x, y = r.random() * ctx.W, r.random() * ctx.H
        k = max(0.0, math.sin(ctx.t * (1.5 + r.random() * 2) + i * 1.7)) ** 3
        L = (10 + 16 * r.random()) * ctx.s * (0.3 + k)
        ctx.line((x - L, y), (x + L, y), None, 255 * k, max(1.5, ctx.s * 2.5))
        ctx.line((x, y - L), (x, y + L), None, 255 * k, max(1.5, ctx.s * 2.5))
        ctx.circle(x, y, 3 * ctx.s * (0.5 + k), None, 255 * k)
    ctx.glow(3, 1.4)


@_reg("粒子", "#FFD36A")
def _金粉(ctx):
    def d(ctx, x, y, s, a, i):
        k = 0.4 + 0.6 * abs(math.sin(a * 2))
        ctx.circle(x, y, s, None, 255 * k)
    _fall(ctx, 220, 3, 0.06, 0.02, d)
    ctx.glow(4, 1.5)


@_reg("粒子", "#FFFFFF")
def _煙火(ctx):
    r = ctx.rng()
    for b in range(4):
        period = 2.2
        tb = (ctx.t + b * 0.55) % period
        bx, by = (0.2 + 0.6 * r.random()) * ctx.W, (0.2 + 0.35 * r.random()) * ctx.H
        col = _hsv(r.random() * 180)
        if tb < 0.5:
            yy = ctx.H - (ctx.H - by) * (tb / 0.5)
            ctx.circle(bx, yy, 3 * ctx.s, (255, 230, 180), 255)
            continue
        p = (tb - 0.5) / (period - 0.5)
        R = min(ctx.W, ctx.H) * 0.22 * (1 - (1 - p) ** 3)
        fade = max(0.0, 1 - p) ** 1.2
        for k in range(36):
            u = k / 36 * 2 * math.pi
            x, y = bx + math.cos(u) * R, by + math.sin(u) * R + p * p * 60 * ctx.s
            ctx.circle(x, y, 4 * ctx.s, col, 255 * fade)
            ctx.line((x, y), (bx + math.cos(u) * R * 0.8, by + math.sin(u) * R * 0.8 + p * p * 50 * ctx.s), col, 160 * fade, 2 * ctx.s)
    ctx.glow(5, 1.6)


@_reg("粒子", "#FFFFFF")
def _氣球上升(ctx):
    def d(ctx, x, y, s, a, i):
        col = _hsv(i * 47, 0.75)
        rx, ry = s * 5, s * 6
        cv2.ellipse(ctx.rgb, (int(x), int(y)), (int(rx), int(ry)), 0, 0, 360, col, -1, cv2.LINE_AA)
        cv2.ellipse(ctx.a, (int(x), int(y)), (int(rx), int(ry)), 0, 0, 360, 245, -1, cv2.LINE_AA)
        ctx.line((x, y + ry), (x + math.sin(a) * 6 * ctx.s, y + ry + 50 * ctx.s), (230, 230, 230), 200, 1.5 * ctx.s)
        ctx.circle(x - rx * 0.4, y - ry * 0.4, rx * 0.25, (255, 255, 255), 150)
    _fall(ctx, 14, 10, 0.12, 0.02, d, up=True)


@_reg("粒子", "#F0E6D0")
def _灰塵粒子(ctx):
    def d(ctx, x, y, s, a, i):
        ctx.circle(x, y, s, None, 120 + 100 * abs(math.sin(a)))
    _fall(ctx, 120, 1.5, 0.02, 0.05, d)


@_reg("粒子", "#FFFFFF")
def _流星(ctx):
    r = ctx.rng()
    for i in range(5):
        per = 2.5 + r.random() * 2
        p = ((ctx.t + r.random() * per) % per) / 0.8
        if p > 1:
            continue
        x0, y0 = (0.3 + r.random() * 0.8) * ctx.W, r.random() * ctx.H * 0.4
        x, y = x0 - p * ctx.W * 0.4, y0 + p * ctx.H * 0.3
        for k in range(12):
            q = k / 12
            ctx.line((x + q * 120 * ctx.s, y - q * 90 * ctx.s), (x + (q + 0.09) * 120 * ctx.s, y - (q + 0.09) * 90 * ctx.s),
                     None, 255 * (1 - q) * (1 - p * 0.5), 3 * ctx.s * (1 - q))
    ctx.glow(4, 1.5)


@_reg("粒子", "#FFFFFF")
def _音符飄(ctx):
    def d(ctx, x, y, s, a, i):
        ctx.circle(x, y, s * 2.2, None, 230)
        ctx.line((x + s * 2, y), (x + s * 2, y - s * 9), None, 230, max(2, s * 0.8))
        ctx.line((x + s * 2, y - s * 9), (x + s * 5, y - s * 7), None, 230, max(2, s * 0.8))
    _fall(ctx, 18, 5, 0.1, 0.04, d, up=True)


@_reg("粒子", "#FFFFFF")
def _大片雪花(ctx):
    def d(ctx, x, y, s, a, i):
        for k in range(6):
            u = a * 0.3 + k * math.pi / 3
            ctx.line((x, y), (x + math.cos(u) * s * 4, y + math.sin(u) * s * 4), None, 230, max(1.5, s * 0.6))
    _fall(ctx, 30, 5, 0.08, 0.03, d)


@_reg("粒子", "#FFFFFF")
def _羽毛飄落(ctx):
    def d(ctx, x, y, s, a, i):
        rot = math.sin(a) * 0.8
        ca, sa = math.cos(rot), math.sin(rot)
        pts = []
        for k in range(20):
            u = k / 20 * 2 * math.pi
            px, py = math.cos(u) * s * 1.3, math.sin(u) * s * 5
            pts.append((x + px * ca - py * sa, y + px * sa + py * ca))
        ctx.poly(pts, None, 200)
    _fall(ctx, 16, 6, 0.07, 0.06, d)


@_reg("粒子", "#FFFFFF")
def _肥皂泡彩虹(ctx):
    def d(ctx, x, y, s, a, i):
        ctx.circle(x, y, s * 6, _hsv(a * 20 + i * 30, 0.5), 170, max(1, int(3 * ctx.s)))
    _fall(ctx, 22, 6, 0.08, 0.04, d, up=True)


# ================================================================ 邊框（不會動的部分算一次就好）
def _static_reg(cat, color="#FFFFFF"):
    def deco(fn):
        fn.static = True
        return _reg(cat, color)(fn)
    return deco


def _frame_rect(ctx, m, col, a=255):
    W, H = ctx.W, ctx.H
    ctx.rect(0, 0, W, m, col, a)
    ctx.rect(0, H - m, W, H, col, a)
    ctx.rect(0, 0, m, H, col, a)
    ctx.rect(W - m, 0, W, H, col, a)


@_static_reg("邊框", "#111111")
def _底片框(ctx):
    W, H = ctx.W, ctx.H
    b = int(H * 0.1)
    ctx.rect(0, 0, W, b, (15, 15, 15))
    ctx.rect(0, H - b, W, H, (15, 15, 15))
    hw, hh = int(b * 0.35), int(b * 0.45)
    for x in range(int(hw * 0.6), W, int(hw * 2.2)):
        for y0 in (int((b - hh) / 2), H - b + int((b - hh) / 2)):
            cv2.rectangle(ctx.rgb, (x, y0), (x + hw, y0 + hh), (235, 230, 220), -1)
            cv2.rectangle(ctx.a, (x, y0), (x + hw, y0 + hh), 255, -1)


@_static_reg("邊框", "#FFFFFF")
def _拍立得(ctx):
    W, H = ctx.W, ctx.H
    m = int(min(W, H) * 0.05)
    _frame_rect(ctx, m, (250, 250, 247))
    ctx.rect(0, H - int(H * 0.16), W, H, (250, 250, 247))


@_reg("邊框", "#FFFFFF")
def _相機取景框(ctx):
    W, H, s = ctx.W, ctx.H, ctx.s
    m, L, th = 40 * s, 70 * s, max(2, 4 * s)
    for (x, y, dx, dy) in ((m, m, 1, 1), (W - m, m, -1, 1), (m, H - m, 1, -1), (W - m, H - m, -1, -1)):
        ctx.line((x, y), (x + dx * L, y), None, 240, th)
        ctx.line((x, y), (x, y + dy * L), None, 240, th)
    if int(ctx.t * 2) % 2 == 0:
        ctx.circle(m + 30 * s, m + 45 * s, 10 * s, (230, 40, 40), 255)
    cv2.putText(ctx.rgb, "REC", (int(m + 50 * s), int(m + 55 * s)), cv2.FONT_HERSHEY_SIMPLEX, 0.9 * s, (255, 255, 255),
                max(1, int(2 * s)), cv2.LINE_AA)
    cv2.putText(ctx.a, "REC", (int(m + 50 * s), int(m + 55 * s)), cv2.FONT_HERSHEY_SIMPLEX, 0.9 * s, 255,
                max(1, int(2 * s)), cv2.LINE_AA)
    tc = f"{int(ctx.t // 60):02d}:{int(ctx.t % 60):02d}:{int((ctx.t * 30) % 30):02d}"
    cv2.putText(ctx.rgb, tc, (int(W - m - 200 * s), int(H - m - 15 * s)), cv2.FONT_HERSHEY_SIMPLEX, 0.9 * s,
                (255, 255, 255), max(1, int(2 * s)), cv2.LINE_AA)
    cv2.putText(ctx.a, tc, (int(W - m - 200 * s), int(H - m - 15 * s)), cv2.FONT_HERSHEY_SIMPLEX, 0.9 * s, 255,
                max(1, int(2 * s)), cv2.LINE_AA)
    cx, cy = W / 2, H / 2
    ctx.line((cx - 20 * s, cy), (cx + 20 * s, cy), None, 200, 2 * s)
    ctx.line((cx, cy - 20 * s), (cx, cy + 20 * s), None, 200, 2 * s)


@_static_reg("邊框", "#000000")
def _電影黑邊(ctx):
    b = int(ctx.H * 0.12)
    ctx.rect(0, 0, ctx.W, b, (0, 0, 0))
    ctx.rect(0, ctx.H - b, ctx.W, ctx.H, (0, 0, 0))


@_reg("邊框", "#000000")
def _黑邊慢慢出現(ctx):
    b = int(ctx.H * 0.12 * _ease(ctx.t / 1.2))
    if b > 0:
        ctx.rect(0, 0, ctx.W, b, (0, 0, 0))
        ctx.rect(0, ctx.H - b, ctx.W, ctx.H, (0, 0, 0))


@_static_reg("邊框", "#FFFFFF")
def _圓角白框(ctx):
    W, H = ctx.W, ctx.H
    m = int(min(W, H) * 0.04)
    ctx.rgb[:] = (255, 255, 255)
    ctx.a[:] = 255
    r = int(min(W, H) * 0.05)
    inner = np.zeros((H, W), np.uint8)
    cv2.rectangle(inner, (m + r, m), (W - m - r, H - m), 255, -1)
    cv2.rectangle(inner, (m, m + r), (W - m, H - m - r), 255, -1)
    for x, y in ((m + r, m + r), (W - m - r, m + r), (m + r, H - m - r), (W - m - r, H - m - r)):
        cv2.circle(inner, (x, y), r, 255, -1, cv2.LINE_AA)
    ctx.a = 255 - inner


@_static_reg("邊框", "#D4AF37")
def _金色相框(ctx):
    W, H = ctx.W, ctx.H
    m = int(min(W, H) * 0.045)
    for i in range(m):
        k = i / m
        col = _mix((120, 85, 20), (250, 220, 120), 0.5 + 0.5 * math.sin(k * math.pi * 3))
        cv2.rectangle(ctx.rgb, (i, i), (W - 1 - i, H - 1 - i), col, 1)
        cv2.rectangle(ctx.a, (i, i), (W - 1 - i, H - 1 - i), 255, 1)


@_static_reg("邊框", "#5A3A1E")
def _木頭相框(ctx):
    W, H = ctx.W, ctx.H
    m = int(min(W, H) * 0.06)
    r = ctx.rng()
    tex = cv2.resize(r.random((8, 200)).astype(np.float32), (W, H))
    col = np.dstack([90 + 60 * tex, 58 + 40 * tex, 30 + 20 * tex]).astype(np.uint8)
    ctx.rgb = col
    ctx.a[:] = 255
    ctx.a[m:H - m, m:W - m] = 0


@_static_reg("邊框", "#000000")
def _暗角(ctx):
    x, y = ctx.grid(4)
    d = np.hypot((x - 0.5) * 1.6, (y - 0.5) * 1.6)
    ctx.field(np.clip((d - 0.45) * 1.4, 0, 0.9), (0, 0, 0))


@_static_reg("邊框", "#222222")
def _老電視(ctx):
    W, H = ctx.W, ctx.H
    ctx.rgb[:] = (40, 36, 32)
    ctx.a[:] = 255
    inner = np.zeros((H, W), np.uint8)
    cv2.ellipse(inner, (W // 2, H // 2), (int(W * 0.47), int(H * 0.45)), 0, 0, 360, 255, -1, cv2.LINE_AA)
    rect = np.zeros((H, W), np.uint8)
    cv2.rectangle(rect, (int(W * 0.06), int(H * 0.07)), (int(W * 0.94), int(H * 0.93)), 255, -1)
    ctx.a = 255 - np.minimum(inner.astype(np.int32) + rect.astype(np.int32) * 0, 255).astype(np.uint8)
    ctx.a = 255 - cv2.bitwise_and(inner, rect)


@_reg("邊框", "#FF2E9A")
def _霓虹邊框(ctx):
    W, H = ctx.W, ctx.H
    m = int(min(W, H) * 0.05)
    col = _hsv(ctx.t * 40 + 150)
    ctx.rect(m, m, W - m, H - m, col, 255, max(2, int(6 * ctx.s)))
    ctx.glow(12, 2.0)


@_reg("邊框", "#FFFFFF")
def _虛線框(ctx):
    W, H = ctx.W, ctx.H
    m = int(min(W, H) * 0.05)
    seg = 30 * ctx.s
    off = (ctx.t * 60 * ctx.s) % (seg * 2)
    per = 2 * ((W - 2 * m) + (H - 2 * m))
    pos = -off
    while pos < per:
        a0, a1 = max(0, pos), min(per, pos + seg)
        if a1 > a0:
            p0, p1 = _perim(a0, W, H, m), _perim(a1, W, H, m)
            ctx.line(p0, p1, None, 240, 4 * ctx.s)
        pos += seg * 2


def _perim(d, W, H, m):
    w, h = W - 2 * m, H - 2 * m
    if d < w:
        return (m + d, m)
    d -= w
    if d < h:
        return (W - m, m + d)
    d -= h
    if d < w:
        return (W - m - d, H - m)
    d -= w
    return (m, H - m - d)


@_static_reg("邊框", "#FFFFFF")
def _漫畫框(ctx):
    W, H = ctx.W, ctx.H
    m = int(min(W, H) * 0.03)
    _frame_rect(ctx, m, (255, 255, 255))
    ctx.rect(m, m, W - m, H - m, (0, 0, 0), 255, max(3, int(8 * ctx.s)))


@_static_reg("邊框", "#F2C6D8")
def _花邊框(ctx):
    W, H, s = ctx.W, ctx.H, ctx.s
    step = int(50 * s)
    for x in list(range(0, W, step)):
        for y in (int(22 * s), H - int(22 * s)):
            _flower(ctx, x + step / 2, y, 18 * s)
    for y in range(step, H - step, step):
        for x in (int(22 * s), W - int(22 * s)):
            _flower(ctx, x, y + step / 2, 18 * s)


def _flower(ctx, x, y, r):
    for k in range(5):
        u = k / 5 * 2 * math.pi
        ctx.circle(x + math.cos(u) * r * 0.6, y + math.sin(u) * r * 0.6, r * 0.5, ctx.col, 255)
    ctx.circle(x, y, r * 0.35, (255, 220, 90), 255)


@_static_reg("邊框", "#000000")
def _手機直式框(ctx):
    W, H = ctx.W, ctx.H
    pw = int(H * 0.5)
    x0 = (W - pw) // 2
    ctx.rgb[:] = (18, 18, 20)
    ctx.a[:] = 255
    inner = np.zeros((H, W), np.uint8)
    cv2.rectangle(inner, (x0 + 10, int(H * 0.03)), (x0 + pw - 10, int(H * 0.97)), 255, -1)
    ctx.a = 255 - inner
    ctx.rect(x0, 0, x0 + pw, H, (70, 70, 75), 255, max(2, int(6 * ctx.s)))


# ================================================================ 箭頭標示
def _arrow(ctx, x, y, ang, L, col=None, a=255):
    ca, sa = math.cos(ang), math.sin(ang)
    w = L * 0.22
    pts = [(0, -w * 0.45), (L * 0.6, -w * 0.45), (L * 0.6, -w), (L, 0), (L * 0.6, w), (L * 0.6, w * 0.45), (0, w * 0.45)]
    ctx.poly([(x + px * ca - py * sa, y + px * sa + py * ca) for px, py in pts], col, a)


@_reg("箭頭標示", "#FF4B4B")
def _彈跳箭頭下(ctx):
    b = abs(math.sin(ctx.t * 5)) * 30 * ctx.s
    _arrow(ctx, ctx.W / 2, ctx.H * 0.25 - b, math.pi / 2, 150 * ctx.s)


@_reg("箭頭標示", "#FF4B4B")
def _彈跳箭頭左(ctx):
    b = abs(math.sin(ctx.t * 5)) * 30 * ctx.s
    _arrow(ctx, ctx.W * 0.75 + b, ctx.H / 2, math.pi, 150 * ctx.s)


@_reg("箭頭標示", "#FF4B4B")
def _彈跳箭頭右(ctx):
    b = abs(math.sin(ctx.t * 5)) * 30 * ctx.s
    _arrow(ctx, ctx.W * 0.25 - b, ctx.H / 2, 0, 150 * ctx.s)


@_reg("箭頭標示", "#FF3B3B")
def _畫圈標示(ctx):
    p = _ease(ctx.t / 0.8)
    cv2.ellipse(ctx.rgb, (ctx.W // 2, ctx.H // 2), (int(ctx.W * 0.2), int(ctx.H * 0.18)), -10, -90, -90 + 360 * p,
                ctx.col, max(3, int(10 * ctx.s)), cv2.LINE_AA)
    cv2.ellipse(ctx.a, (ctx.W // 2, ctx.H // 2), (int(ctx.W * 0.2), int(ctx.H * 0.18)), -10, -90, -90 + 360 * p,
                255, max(3, int(10 * ctx.s)), cv2.LINE_AA)


@_reg("箭頭標示", "#2ECC71")
def _打勾動畫(ctx):
    p = _ease(ctx.t / 0.6)
    s, cx, cy = ctx.s, ctx.W / 2, ctx.H / 2
    ctx.circle(cx, cy, 110 * s * min(1, ctx.t / 0.3), None, 255)
    pts = [(cx - 55 * s, cy), (cx - 15 * s, cy + 40 * s), (cx + 60 * s, cy - 45 * s)]
    if p > 0:
        k1 = min(1, p * 2)
        ctx.line(pts[0], (pts[0][0] + (pts[1][0] - pts[0][0]) * k1, pts[0][1] + (pts[1][1] - pts[0][1]) * k1),
                 (255, 255, 255), 255, 18 * s)
        if p > 0.5:
            k2 = (p - 0.5) * 2
            ctx.line(pts[1], (pts[1][0] + (pts[2][0] - pts[1][0]) * k2, pts[1][1] + (pts[2][1] - pts[1][1]) * k2),
                     (255, 255, 255), 255, 18 * s)


@_reg("箭頭標示", "#E74C3C")
def _打叉動畫(ctx):
    p = _ease(ctx.t / 0.5)
    s, cx, cy = ctx.s, ctx.W / 2, ctx.H / 2
    ctx.circle(cx, cy, 110 * s * min(1, ctx.t / 0.3), None, 255)
    L = 50 * s * p
    ctx.line((cx - L, cy - L), (cx + L, cy + L), (255, 255, 255), 255, 18 * s)
    ctx.line((cx + L, cy - L), (cx - L, cy + L), (255, 255, 255), 255, 18 * s)


@_reg("箭頭標示", "#FFD400")
def _底線劃過(ctx):
    p = _ease(ctx.t / 0.6)
    y = ctx.H * 0.62
    x0 = ctx.W * 0.25
    ctx.line((x0, y), (x0 + ctx.W * 0.5 * p, y + math.sin(p * 3) * 4 * ctx.s), None, 255, 12 * ctx.s)


@_reg("箭頭標示", "#FFF04A")
def _螢光筆劃過(ctx):
    p = _ease(ctx.t / 0.7)
    y = ctx.H * 0.5
    ctx.rect(ctx.W * 0.22, y - 30 * ctx.s, ctx.W * 0.22 + ctx.W * 0.56 * p, y + 30 * ctx.s, None, 120)


@_reg("箭頭標示", "#000000")
def _聚光燈(ctx):
    x, y = ctx.grid(4)
    cx = 0.5 + 0.18 * math.sin(ctx.t * 0.8)
    cy = 0.5 + 0.1 * math.cos(ctx.t * 0.6)
    d = np.hypot((x - cx) * ctx.W / ctx.H, y - cy)
    ctx.field(np.clip((d - 0.2) / 0.06, 0, 0.85), (0, 0, 0))


@_reg("箭頭標示", "#FFFFFF")
def _放大鏡圈(ctx):
    s = ctx.s
    cx = ctx.W * (0.4 + 0.1 * math.sin(ctx.t))
    cy = ctx.H * 0.45
    ctx.circle(cx, cy, 120 * s, None, 255, int(10 * s))
    ctx.line((cx + 85 * s, cy + 85 * s), (cx + 190 * s, cy + 190 * s), None, 255, 22 * s)


@_reg("箭頭標示", "#FFC300")
def _驚嘆號(ctx):
    sc = 1 + 0.15 * abs(math.sin(ctx.t * 6))
    s, cx, cy = ctx.s * sc, ctx.W * 0.5, ctx.H * 0.45
    ctx.poly([(cx - 22 * s, cy - 110 * s), (cx + 22 * s, cy - 110 * s), (cx + 12 * s, cy + 30 * s), (cx - 12 * s, cy + 30 * s)])
    ctx.circle(cx, cy + 70 * s, 18 * s)


@_reg("箭頭標示", "#4FC3F7")
def _問號(ctx):
    s = ctx.s * (1 + 0.1 * math.sin(ctx.t * 4))
    cx, cy = ctx.W / 2, ctx.H * 0.42
    cv2.ellipse(ctx.rgb, (int(cx), int(cy - 40 * s)), (int(55 * s), int(55 * s)), 0, 180, 405, ctx.col, int(24 * s), cv2.LINE_AA)
    cv2.ellipse(ctx.a, (int(cx), int(cy - 40 * s)), (int(55 * s), int(55 * s)), 0, 180, 405, 255, int(24 * s), cv2.LINE_AA)
    ctx.line((cx + 5 * s, cy + 10 * s), (cx, cy + 50 * s), None, 255, 24 * s)
    ctx.circle(cx, cy + 95 * s, 16 * s)


@_reg("箭頭標示", "#FFFFFF")
def _點擊波紋(ctx):
    cx, cy = ctx.W / 2, ctx.H / 2
    for k in range(3):
        p = ((ctx.t + k * 0.33) % 1.0)
        ctx.circle(cx, cy, (20 + 120 * p) * ctx.s, None, 255 * (1 - p), int(5 * ctx.s))
    ctx.circle(cx, cy, 16 * ctx.s, None, 230)


@_reg("箭頭標示", "#FFFFFF")
def _計時圓圈(ctx):
    p = (ctx.t / max(0.5, ctx.dur)) % 1.0
    cx, cy, r = ctx.W / 2, ctx.H / 2, 100 * ctx.s
    ctx.circle(cx, cy, r, (60, 60, 60), 160, int(14 * ctx.s))
    cv2.ellipse(ctx.rgb, (int(cx), int(cy)), (int(r), int(r)), -90, 0, 360 * p, ctx.col, int(14 * ctx.s), cv2.LINE_AA)
    cv2.ellipse(ctx.a, (int(cx), int(cy)), (int(r), int(r)), -90, 0, 360 * p, 255, int(14 * ctx.s), cv2.LINE_AA)


@_reg("箭頭標示", "#FFD400")
def _星星爆發(ctx):
    p = (ctx.t % 1.2) / 1.2
    cx, cy = ctx.W / 2, ctx.H / 2
    for k in range(12):
        u = k / 12 * 2 * math.pi
        r0, r1 = 40 * ctx.s + p * 160 * ctx.s, 70 * ctx.s + p * 200 * ctx.s
        ctx.line((cx + math.cos(u) * r0, cy + math.sin(u) * r0), (cx + math.cos(u) * r1, cy + math.sin(u) * r1),
                 None, 255 * (1 - p), 8 * ctx.s)


@_reg("箭頭標示", "#FF4B4B")
def _曲線箭頭(ctx):
    p = _ease(ctx.t / 0.8)
    s = ctx.s
    pts = []
    for k in range(int(30 * p) + 1):
        u = k / 30
        pts.append((ctx.W * 0.3 + u * ctx.W * 0.35, ctx.H * 0.65 - math.sin(u * math.pi) * 140 * s))
    for a, b in zip(pts, pts[1:]):
        ctx.line(a, b, None, 255, 12 * s)
    if p > 0.95:
        _arrow(ctx, pts[-1][0] - 40 * s, pts[-1][1] - 10 * s, 0.5, 70 * s)


# ================================================================ 裝飾
@_reg("裝飾", "#FFD36A")
def _旋轉光環(ctx):
    cx, cy = ctx.W / 2, ctx.H / 2
    for k in range(3):
        r = (120 + 50 * k) * ctx.s
        a0 = ctx.t * (60 + k * 30) * (1 if k % 2 == 0 else -1)
        cv2.ellipse(ctx.rgb, (int(cx), int(cy)), (int(r), int(r)), a0, 0, 250, ctx.col, int(5 * ctx.s), cv2.LINE_AA)
        cv2.ellipse(ctx.a, (int(cx), int(cy)), (int(r), int(r)), a0, 0, 250, 230, int(5 * ctx.s), cv2.LINE_AA)
    ctx.glow(6, 1.5)


@_reg("裝飾", "#FFFFFF")
def _波紋擴散(ctx):
    cx, cy = ctx.W / 2, ctx.H / 2
    R = math.hypot(cx, cy)
    for k in range(4):
        p = ((ctx.t * 0.4 + k / 4) % 1.0)
        ctx.circle(cx, cy, R * p, None, 160 * (1 - p), int(4 * ctx.s))


@_reg("裝飾", "#FFFFFF")
def _幾何漂浮(ctx):
    r = ctx.rng()
    for i in range(16):
        x = (r.random() + 0.03 * math.sin(ctx.t * 0.6 + i)) * ctx.W
        y = (r.random() + 0.04 * math.cos(ctx.t * 0.5 + i)) * ctx.H
        sz = (20 + r.random() * 40) * ctx.s
        ang = ctx.t * (0.5 + r.random()) + i
        n = 3 + i % 3
        pts = [(x + math.cos(ang + k * 2 * math.pi / n) * sz, y + math.sin(ang + k * 2 * math.pi / n) * sz) for k in range(n)]
        ctx.poly(pts, _hsv(i * 23, 0.5), 200, fill=False, thick=3 * ctx.s)


@_reg("裝飾", "#FFFFFF")
def _圓點漂浮(ctx):
    r = ctx.rng()
    for i in range(40):
        x = (r.random() + ctx.t * 0.02 * (r.random() - 0.5)) % 1.0 * ctx.W
        y = (r.random() - ctx.t * 0.03 * r.random()) % 1.0 * ctx.H
        ctx.circle(x, y, (4 + r.random() * 12) * ctx.s, _hsv(i * 17, 0.45), 190)


@_reg("裝飾", "#FFFFFF")
def _線條掃過(ctx):
    for k in range(5):
        p = ((ctx.t * 0.6 + k * 0.2) % 1.4) - 0.2
        y = ctx.H * (0.15 + k * 0.17)
        x0 = p * ctx.W * 1.4 - ctx.W * 0.3
        ctx.line((x0, y), (x0 + ctx.W * 0.3, y), _hsv(k * 30 + 100, 0.5), 200, 4 * ctx.s)


@_reg("裝飾", "#FF5C8A")
def _愛心跳動(ctx):
    p = (ctx.t % 0.9) / 0.9
    sc = 1 + 0.18 * math.exp(-p * 6)
    ctx.poly(_heart_pts(ctx.W / 2, ctx.H / 2, 120 * ctx.s * sc), None, 255)
    ctx.glow(10, 1.4)


@_reg("裝飾", "#FFD400")
def _星星旋轉(ctx):
    cx, cy = ctx.W / 2, ctx.H / 2
    R, r = 130 * ctx.s, 55 * ctx.s
    a0 = ctx.t * 1.5
    pts = [(cx + math.cos(a0 + k * math.pi / 5) * (R if k % 2 == 0 else r),
            cy + math.sin(a0 + k * math.pi / 5) * (R if k % 2 == 0 else r)) for k in range(10)]
    ctx.poly(pts)
    ctx.glow(8, 1.3)


@_reg("裝飾", "#DDDDDD")
def _煙霧(ctx):
    x, y = ctx.grid(8)
    f = np.zeros_like(x)
    for k, (fx, fy, sp) in enumerate([(3, 2, 0.2), (5, 4, -0.3), (9, 7, 0.4)]):
        f += np.sin(x * fx + ctx.t * sp + k) * np.cos(y * fy - ctx.t * sp * 0.7) / (k + 1)
    f = (f - f.min()) / (f.max() - f.min() + 1e-6)
    ctx.field(f * 0.55 * np.clip(y * 1.3, 0, 1))


@_reg("裝飾", "#FFFFFF")
def _速度線(ctx):
    r = ctx.rng(int(ctx.t * 12))
    cx, cy = ctx.W / 2, ctx.H / 2
    R = math.hypot(cx, cy)
    for i in range(70):
        u = r.random() * 2 * math.pi
        r0 = R * (0.45 + r.random() * 0.25)
        ctx.line((cx + math.cos(u) * r0, cy + math.sin(u) * r0), (cx + math.cos(u) * R, cy + math.sin(u) * R),
                 None, 220, (1 + r.random() * 4) * ctx.s)


@_reg("裝飾", "#000000")
def _漫畫集中線(ctx):
    r = ctx.rng(int(ctx.t * 8))
    cx, cy = ctx.W / 2, ctx.H / 2
    R = math.hypot(cx, cy)
    for i in range(120):
        u = r.random() * 2 * math.pi
        w = (0.005 + r.random() * 0.012)
        r0 = R * (0.55 + r.random() * 0.2)
        pts = [(cx + math.cos(u - w) * R, cy + math.sin(u - w) * R), (cx + math.cos(u + w) * R, cy + math.sin(u + w) * R),
               (cx + math.cos(u) * r0, cy + math.sin(u) * r0)]
        ctx.poly(pts, None, 255)


@_reg("裝飾", "#7FE0FF")
def _光速隧道(ctx):
    r = ctx.rng()
    cx, cy = ctx.W / 2, ctx.H / 2
    R = math.hypot(cx, cy)
    for i in range(90):
        u = r.random() * 2 * math.pi
        p = (r.random() + ctx.t * (0.6 + r.random())) % 1.0
        r0, r1 = R * p ** 2, R * min(1.0, (p + 0.08) ** 2)
        ctx.line((cx + math.cos(u) * r0, cy + math.sin(u) * r0), (cx + math.cos(u) * r1, cy + math.sin(u) * r1),
                 _mix(ctx.col, (255, 255, 255), r.random()), 255 * p, 2 * ctx.s)


@_reg("裝飾", "#FF3030")
def _雷射掃描線(ctx):
    y = (math.sin(ctx.t * 1.5) * 0.5 + 0.5) * ctx.H
    ctx.line((0, y), (ctx.W, y), None, 255, 3 * ctx.s)
    ctx.glow(10, 2.0)


@_reg("裝飾", "#3CFF6E")
def _數位雨(ctx):
    r = ctx.rng()
    cols = int(ctx.W / (22 * ctx.s))
    for i in range(cols):
        sp = 0.2 + r.random() * 0.5
        head = (r.random() + ctx.t * sp) % 1.3
        x = i * 22 * ctx.s + 6 * ctx.s
        for k in range(14):
            y = (head - k * 0.03) * ctx.H
            if 0 <= y <= ctx.H:
                ch = "01"[(i + k + int(ctx.t * 8)) % 2]
                a = 255 * (1 - k / 14)
                col = (220, 255, 220) if k == 0 else ctx.col
                cv2.putText(ctx.rgb, ch, (int(x), int(y)), cv2.FONT_HERSHEY_SIMPLEX, 0.55 * ctx.s, col, 1, cv2.LINE_AA)
                cv2.putText(ctx.a, ch, (int(x), int(y)), cv2.FONT_HERSHEY_SIMPLEX, 0.55 * ctx.s, int(a), 1, cv2.LINE_AA)


@_reg("裝飾", "#FFFFFF")
def _掃描網格(ctx):
    step = 60 * ctx.s
    off = (ctx.t * 30 * ctx.s) % step
    y = off
    while y < ctx.H:
        ctx.line((0, y), (ctx.W, y), None, 50, 1)
        y += step
    x = 0.0
    while x < ctx.W:
        ctx.line((x, 0), (x, ctx.H), None, 50, 1)
        x += step


@_reg("裝飾", "#FFFFFF")
def _對話氣泡(ctx):
    p = min(1.0, ctx.t / 0.35)
    sc = 1.1 - 0.1 * p if p < 1 else 1.0
    sc *= _ease(p)
    s = ctx.s * sc
    cx, cy = ctx.W * 0.6, ctx.H * 0.35
    if s < 0.01:
        return
    cv2.ellipse(ctx.rgb, (int(cx), int(cy)), (int(200 * s), int(110 * s)), 0, 0, 360, ctx.col, -1, cv2.LINE_AA)
    cv2.ellipse(ctx.a, (int(cx), int(cy)), (int(200 * s), int(110 * s)), 0, 0, 360, 245, -1, cv2.LINE_AA)
    ctx.poly([(cx - 90 * s, cy + 80 * s), (cx - 160 * s, cy + 170 * s), (cx - 30 * s, cy + 100 * s)], None, 245)


@_reg("裝飾", "#FFFFFF")
def _載入圈圈(ctx):
    cx, cy = ctx.W / 2, ctx.H / 2
    for k in range(10):
        u = k / 10 * 2 * math.pi + ctx.t * 4
        a = 255 * ((k / 10) ** 1.5)
        ctx.circle(cx + math.cos(u) * 60 * ctx.s, cy + math.sin(u) * 60 * ctx.s, 9 * ctx.s, None, a)


# ================================================================ 動態背景（不透明，整個畫面）
def _bg(ctx, f_rgb):
    ctx.rgb = f_rgb
    ctx.a[:] = 255


def _flow(ctx, cols, speed=0.15):
    x, y = ctx.grid(8)
    k = np.zeros_like(x)
    k += np.sin(x * 3 + ctx.t * speed * 4) * 0.5 + np.cos(y * 2.5 - ctx.t * speed * 3) * 0.5
    k = (k - k.min()) / (k.max() - k.min() + 1e-6)
    cols = [np.array(c, np.float32) for c in cols]
    seg = k * (len(cols) - 1)
    i0 = np.clip(seg.astype(int), 0, len(cols) - 2)
    fr = (seg - i0)[..., None]
    c0 = np.stack(cols)[i0]
    c1 = np.stack(cols)[i0 + 1]
    img = c0 * (1 - fr) + c1 * fr
    _bg(ctx, cv2.resize(img.astype(np.uint8), (ctx.W, ctx.H), interpolation=cv2.INTER_CUBIC))


@_reg("背景", "#6A5ACD")
def _漸層流動紫藍(ctx):
    _flow(ctx, [(40, 30, 110), (90, 60, 200), (40, 140, 230), (20, 40, 100)])


@_reg("背景", "#FF8A65")
def _漸層流動夕陽(ctx):
    _flow(ctx, [(60, 20, 70), (200, 60, 90), (255, 140, 70), (255, 210, 120)])


@_reg("背景", "#80DEEA")
def _漸層流動海洋(ctx):
    _flow(ctx, [(5, 40, 80), (10, 100, 150), (60, 190, 210), (180, 240, 240)])


@_reg("背景", "#F8BBD0")
def _漸層流動粉彩(ctx):
    _flow(ctx, [(255, 200, 220), (220, 200, 255), (200, 235, 255), (255, 240, 200)])


@_reg("背景", "#A5D6A7")
def _漸層流動森林(ctx):
    _flow(ctx, [(10, 50, 30), (30, 110, 60), (120, 180, 90), (200, 230, 150)])


@_reg("背景", "#000000")
def _星空移動(ctx):
    img = np.zeros((ctx.H, ctx.W, 3), np.uint8)
    img[:] = (6, 8, 24)
    r = ctx.rng()
    n = 400
    xs, ys, sp = r.random(n), r.random(n), r.random(n)
    for i in range(n):
        x = (xs[i] - ctx.t * 0.01 * (0.3 + sp[i])) % 1.0 * ctx.W
        y = ys[i] * ctx.H
        b = int(120 + 135 * sp[i] * (0.7 + 0.3 * math.sin(ctx.t * 3 + i)))
        cv2.circle(img, (int(x), int(y)), 1 if sp[i] < 0.85 else 2, (b, b, min(255, b + 20)), -1, cv2.LINE_AA)
    _bg(ctx, img)


@_reg("背景", "#00E5FF")
def _霓虹網格(ctx):
    img = np.zeros((ctx.H, ctx.W, 3), np.uint8)
    img[:] = (10, 5, 30)
    hor = ctx.H * 0.45
    col = (255, 60, 200)
    for k in range(1, 18):
        z = ((k + (ctx.t * 1.5) % 1) / 18)
        y = hor + (ctx.H - hor) * z ** 2
        cv2.line(img, (0, int(y)), (ctx.W, int(y)), col, max(1, int(2 * ctx.s)), cv2.LINE_AA)
    for k in range(-12, 13):
        x_far = ctx.W / 2 + k * ctx.W * 0.03
        x_near = ctx.W / 2 + k * ctx.W * 0.25
        cv2.line(img, (int(x_far), int(hor)), (int(x_near), ctx.H), (0, 220, 255), max(1, int(2 * ctx.s)), cv2.LINE_AA)
    cv2.circle(img, (ctx.W // 2, int(hor - ctx.H * 0.1)), int(ctx.H * 0.18), (255, 120, 60), -1, cv2.LINE_AA)
    img[:int(hor)] = np.where(img[:int(hor)].sum(axis=2, keepdims=True) > 0, img[:int(hor)], (10, 5, 30))
    glow = cv2.GaussianBlur(img, (0, 0), 6 * ctx.s + 1)
    _bg(ctx, cv2.add(img, (glow * 0.8).astype(np.uint8)))


@_reg("背景", "#00C9A7")
def _極光(ctx):
    x, y = ctx.grid(6)
    base = np.zeros(x.shape + (3,), np.float32)
    base[:] = (5, 10, 30)
    for k, col in enumerate([(40, 255, 160), (80, 160, 255), (180, 80, 255)]):
        yy = 0.3 + 0.1 * k + 0.08 * np.sin(x * (4 + k) + ctx.t * (0.5 + 0.2 * k))
        band = np.exp(-((y - yy) / (0.06 + 0.02 * k)) ** 2) * (0.6 + 0.4 * np.sin(x * 9 + ctx.t + k))
        base += band[..., None] * np.array(col, np.float32) * 0.8
    _bg(ctx, cv2.resize(np.clip(base, 0, 255).astype(np.uint8), (ctx.W, ctx.H), interpolation=cv2.INTER_CUBIC))


@_reg("背景", "#FFE0B2")
def _散景背景(ctx):
    img = np.zeros((ctx.H, ctx.W, 3), np.uint8)
    img[:] = (30, 20, 30)
    sub = _Ctx("散景光斑暖", ctx.t, ctx.dur, ctx.W, ctx.H, (255, 200, 120))
    _bokeh(sub, [(255, 200, 120), (255, 150, 90), (255, 230, 170), (200, 120, 255)])
    a = sub.a.astype(np.float32)[..., None] / 255
    _bg(ctx, (img * (1 - a) + sub.rgb * a).astype(np.uint8))


@_reg("背景", "#FFFFFF")
def _幾何背景(ctx):
    img = np.full((ctx.H, ctx.W, 3), (245, 244, 240), np.uint8)
    sub = _Ctx("幾何漂浮", ctx.t, ctx.dur, ctx.W, ctx.H, (255, 255, 255))
    _幾何漂浮(sub)
    a = sub.a.astype(np.float32)[..., None] / 255
    _bg(ctx, (img * (1 - a) + sub.rgb.astype(np.float32) * 0.7 * a).astype(np.uint8))


@_reg("背景", "#4FC3F7")
def _波浪背景(ctx):
    img = np.zeros((ctx.H, ctx.W, 3), np.float32)
    y = np.arange(ctx.H, dtype=np.float32)[:, None] / ctx.H
    img[:] = np.array((230, 245, 255), np.float32)
    x = np.arange(ctx.W, dtype=np.float32)[None, :] / ctx.W
    for k, col in enumerate([(120, 200, 245), (60, 150, 230), (30, 100, 200)]):
        h = 0.55 + k * 0.12 + 0.04 * np.sin(x * 6 + ctx.t * (1 + k * 0.4) + k)
        m = (y > h).astype(np.float32)
        img = img * (1 - m[..., None]) + np.array(col, np.float32) * m[..., None]
    _bg(ctx, img.astype(np.uint8))


@_reg("背景", "#F5F0E6")
def _紙張紋理(ctx):
    r = ctx.rng()
    n = cv2.resize(r.random((ctx.H // 4 + 1, ctx.W // 4 + 1)).astype(np.float32), (ctx.W, ctx.H))
    img = np.dstack([238 + 12 * n, 230 + 12 * n, 214 + 12 * n])
    _bg(ctx, np.clip(img, 0, 255).astype(np.uint8))


@_reg("背景", "#2E4A3A")
def _黑板(ctx):
    r = ctx.rng()
    n = cv2.resize(r.random((ctx.H // 8 + 1, ctx.W // 8 + 1)).astype(np.float32), (ctx.W, ctx.H))
    img = np.dstack([40 + 14 * n, 62 + 14 * n, 50 + 14 * n]).astype(np.uint8)
    m = int(min(ctx.W, ctx.H) * 0.04)
    cv2.rectangle(img, (0, 0), (ctx.W, ctx.H), (110, 75, 40), m * 2)
    _bg(ctx, img)


@_reg("背景", "#FFFFFF")
def _條紋移動(ctx):
    x, y = np.meshgrid(np.arange(ctx.W, dtype=np.float32), np.arange(ctx.H, dtype=np.float32))
    k = ((x + y + ctx.t * 80 * ctx.s) // (40 * ctx.s)) % 2
    c0, c1 = np.array((255, 210, 80), np.float32), np.array((255, 235, 150), np.float32)
    _bg(ctx, (c0 * k[..., None] + c1 * (1 - k[..., None])).astype(np.uint8))


@_reg("背景", "#FFD54F")
def _放射光(ctx):
    x, y = ctx.grid(4)
    ang = np.arctan2(y - 0.5, (x - 0.5) * ctx.W / ctx.H)
    k = (np.sin(ang * 12 + ctx.t * 1.0) > 0).astype(np.float32)
    c0, c1 = np.array((255, 190, 40), np.float32), np.array((255, 225, 110), np.float32)
    img = c0 * k[..., None] + c1 * (1 - k[..., None])
    _bg(ctx, cv2.resize(img.astype(np.uint8), (ctx.W, ctx.H), interpolation=cv2.INTER_NEAREST))


@_reg("背景", "#81D4FA")
def _水波紋背景(ctx):
    x, y = ctx.grid(4)
    k = np.sin(np.hypot(x - 0.5, (y - 0.5) * ctx.H / ctx.W) * 60 - ctx.t * 3) * 0.5 + 0.5
    img = np.dstack([40 + 60 * k, 120 + 70 * k, 190 + 50 * k])
    _bg(ctx, cv2.resize(img.astype(np.uint8), (ctx.W, ctx.H), interpolation=cv2.INTER_LINEAR))


@_reg("背景", "#FFFFFF")
def _漸層旋轉(ctx):
    x, y = ctx.grid(4)
    ang = np.arctan2(y - 0.5, x - 0.5) + ctx.t * 0.5
    h = ((ang / (2 * math.pi)) % 1.0 * 180).astype(np.uint8)
    hsv = np.dstack([h, np.full_like(h, 120), np.full_like(h, 240)])
    img = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
    _bg(ctx, cv2.resize(img, (ctx.W, ctx.H), interpolation=cv2.INTER_LINEAR))


@_reg("背景", "#1A1A2E")
def _光點背景深色(ctx):
    img = np.zeros((ctx.H, ctx.W, 3), np.uint8)
    img[:] = (20, 20, 40)
    sub = _Ctx("螢火蟲", ctx.t, ctx.dur, ctx.W, ctx.H, (140, 200, 255))
    _螢火蟲(sub)
    a = sub.a.astype(np.float32)[..., None] / 255
    _bg(ctx, (img * (1 - a) + sub.rgb * a).astype(np.uint8))


@_reg("背景", "#000000")
def _純黑(ctx):
    _bg(ctx, np.zeros((ctx.H, ctx.W, 3), np.uint8))


@_reg("背景", "#FFFFFF")
def _純白(ctx):
    _bg(ctx, np.full((ctx.H, ctx.W, 3), 255, np.uint8))


@_reg("背景", "#C8A96A")
def _電影質感暗金(ctx):
    x, y = ctx.grid(4)
    d = np.hypot(x - 0.5, (y - 0.5) * 1.2)
    k = np.clip(1 - d * 1.5, 0, 1) * (0.9 + 0.1 * math.sin(ctx.t))
    img = np.dstack([20 + 90 * k, 16 + 70 * k, 10 + 35 * k])
    _bg(ctx, cv2.resize(img.astype(np.uint8), (ctx.W, ctx.H), interpolation=cv2.INTER_LINEAR))


# ================================================================ v3.13 新增（節慶、可愛、音樂）
def _soft_spot(ctx, cx, cy, rx, ry, col, k=1.0, scale=4):
    x, y = ctx.grid(scale)
    f = np.exp(-(((x - cx) / max(rx, 1e-3)) ** 2 + ((y - cy) / max(ry, 1e-3)) ** 2)) * k
    ctx.field(f, col)


@_reg("光效", "#FFE2A8")
def _光圈呼吸(ctx):
    k = 0.6 + 0.4 * math.sin(ctx.t * 2.2)
    asp = ctx.H / ctx.W
    _soft_spot(ctx, 0.5, 0.5, 0.42 * (1 + 0.1 * k) * min(1.0, asp * 1.6), 0.42 * (1 + 0.1 * k) * min(1.0, 1.6 / asp),
               ctx.col, 0.85 * k)


@_reg("光效", "#FFFFFF")
def _稜鏡彩虹(ctx):
    x, y = ctx.grid(4)
    p = (ctx.t * 0.32 + 0.35) % 1.6 - 0.2
    d = (x * 0.75 + y * 0.45) - p                 # 斜斜的一道
    band = np.exp(-(d / 0.1) ** 2) * 0.58
    h = np.clip((d + 0.09) / 0.18, 0, 1)
    hsv = np.dstack([(h * 150).astype(np.uint8), np.full_like(h, 150, np.uint8), np.full_like(h, 255, np.uint8)])
    rgb = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
    ctx.rgb = cv2.resize(rgb, (ctx.W, ctx.H), interpolation=cv2.INTER_LINEAR)
    ctx.a = (cv2.resize(band.astype(np.float32), (ctx.W, ctx.H), interpolation=cv2.INTER_LINEAR) * 255).astype(np.uint8)


@_reg("光效", "#E8F0FF")
def _舞台光束(ctx):
    x, y = ctx.grid(4)
    xs = x * ctx.W / ctx.H                       # 換成跟高一樣的比例，直式橫式光束一樣粗
    tot = np.zeros_like(x)
    n = 4 if ctx.W >= ctx.H else 3
    for i in range(n):
        ox = (i + 0.5) / n * ctx.W / ctx.H
        ang = math.sin(ctx.t * 0.9 + i * 1.7) * 0.45
        # 光束中心線：從頂端 (ox, 0) 往下、往 ang 方向斜
        dx = xs - (ox + np.tan(ang) * y)
        width = 0.03 + 0.16 * y
        tot += np.exp(-(dx / width) ** 2) * (1 - 0.55 * y)
    ctx.field(np.clip(tot * 0.55, 0, 0.8), ctx.col)


def _rot_pts(x, y, pts, a):
    ca, sa = math.cos(a), math.sin(a)
    return [(x + px * ca - py * sa, y + px * sa + py * ca) for px, py in pts]


@_reg("粒子", "#D7261E")
def _紅包飄落(ctx):
    def d(ctx, x, y, s, a, i):
        w, h = s * 2.6, s * 3.6
        ang = math.sin(a) * 0.5
        ctx.poly(_rot_pts(x, y, [(-w, -h), (w, -h), (w, h), (-w, h)], ang), ctx.col, 250)
        ctx.poly(_rot_pts(x, y, [(-w, -h), (w, -h), (0, -h * 0.35)], ang), _mix(ctx.col, (0, 0, 0), 0.25), 250)
        cx, cy = _rot_pts(x, y, [(0, -h * 0.3)], ang)[0]
        ctx.circle(cx, cy, s * 0.9, (255, 205, 70), 255)
    _fall(ctx, 24, 9, 0.09, 0.04, d, wind=0.01)


@_reg("粒子", "#FFC83A")
def _金幣灑落(ctx):
    def d(ctx, x, y, s, a, i):
        r = s * 2.4
        wx = max(0.12, abs(math.cos(a * 1.6)))
        dark = _mix(ctx.col, (120, 70, 0), 0.45)
        cv2.ellipse(ctx.rgb, (int(x), int(y)), (max(1, int(r * wx)), int(r)), 0, 0, 360, dark, -1, cv2.LINE_AA)
        cv2.ellipse(ctx.a, (int(x), int(y)), (max(1, int(r * wx)), int(r)), 0, 0, 360, 255, -1, cv2.LINE_AA)
        cv2.ellipse(ctx.rgb, (int(x), int(y)), (max(1, int(r * wx * 0.78)), int(r * 0.78)), 0, 0, 360,
                    tuple(int(v) for v in ctx.col), -1, cv2.LINE_AA)
        if wx > 0.5:
            ctx.circle(x - r * wx * 0.3, y - r * 0.35, s * 0.5, (255, 250, 220), 255)
    _fall(ctx, 40, 6, 0.16, 0.02, d)
    ctx.glow(3, 1.2)


@_reg("粒子", "#E8F6FF")
def _雪花冰晶(ctx):
    def d(ctx, x, y, s, a, i):
        L = s * 3.2
        th = max(1.2, s * 0.35)
        for k in range(6):
            u = a * 0.4 + k * math.pi / 3
            ex, ey = x + math.cos(u) * L, y + math.sin(u) * L
            ctx.line((x, y), (ex, ey), None, 240, th)
            for f in (0.45, 0.7):
                bx, by = x + math.cos(u) * L * f, y + math.sin(u) * L * f
                for sg in (-1, 1):
                    v = u + sg * 0.75
                    ctx.line((bx, by), (bx + math.cos(v) * L * 0.3, by + math.sin(v) * L * 0.3), None, 230, th)
    _fall(ctx, 34, 5, 0.06, 0.05, d)
    ctx.glow(3, 1.3)


@_reg("粒子", "#F2C230")
def _銀杏葉(ctx):
    def d(ctx, x, y, s, a, i):
        R = s * 3.0
        pts = [(0, R * 0.9)]
        for k in range(13):
            u = math.pi * (1.15 + 0.7 * k / 12)
            rr = R * (1.0 - (0.18 if k == 6 else 0))
            pts.append((math.cos(u) * rr, math.sin(u) * rr + R * 0.25))
        col = _mix(ctx.col, (230, 150, 20), (i % 3) / 3)
        ctx.poly(_rot_pts(x, y, pts, math.sin(a) * 1.2 + i), col, 245)
        sx, sy = _rot_pts(x, y, [(0, R * 0.9), (0, R * 1.5)], math.sin(a) * 1.2 + i)
        ctx.line(sx, sy, col, 245, max(1.2, s * 0.35))
    _fall(ctx, 30, 5, 0.09, 0.05, d, wind=0.02)


@_reg("粒子", "#8FD3FF")
def _蝴蝶飛舞(ctx):
    r = ctx.rng()
    for i in range(9):
        px, py = r.random(), r.random()
        sp = 0.04 + r.random() * 0.05
        x = ((px + ctx.t * sp + 0.06 * math.sin(ctx.t * 0.8 + i)) % 1.1 - 0.05) * ctx.W
        y = ((py - ctx.t * sp * 0.6 + 0.08 * math.sin(ctx.t * 1.3 + i * 2)) % 1.1 - 0.05) * ctx.H
        s = (26 + r.random() * 16) * ctx.s
        flap = 0.25 + 0.75 * abs(math.sin(ctx.t * 9 + i))
        col = _mix(ctx.col, _hsv(i * 47 % 360, 0.55), 0.55)
        for sg in (-1, 1):
            cv2.ellipse(ctx.rgb, (int(x + sg * s * 0.55 * flap), int(y - s * 0.35)),
                        (max(1, int(s * 0.6 * flap)), max(1, int(s * 0.75))), sg * 25, 0, 360, col, -1, cv2.LINE_AA)
            cv2.ellipse(ctx.a, (int(x + sg * s * 0.55 * flap), int(y - s * 0.35)),
                        (max(1, int(s * 0.6 * flap)), max(1, int(s * 0.75))), sg * 25, 0, 360, 235, -1, cv2.LINE_AA)
            cv2.ellipse(ctx.rgb, (int(x + sg * s * 0.4 * flap), int(y + s * 0.35)),
                        (max(1, int(s * 0.42 * flap)), max(1, int(s * 0.5))), -sg * 20, 0, 360, col, -1, cv2.LINE_AA)
            cv2.ellipse(ctx.a, (int(x + sg * s * 0.4 * flap), int(y + s * 0.35)),
                        (max(1, int(s * 0.42 * flap)), max(1, int(s * 0.5))), -sg * 20, 0, 360, 235, -1, cv2.LINE_AA)
        ctx.line((x, y - s * 0.7), (x, y + s * 0.7), (60, 45, 40), 255, max(1.5, s * 0.16))


@_reg("粒子", "#FFE066")
def _星星飄落(ctx):
    def d(ctx, x, y, s, a, i):
        R, r_ = s * 2.6, s * 1.05
        pts = [(math.cos(a + k * math.pi / 5 - math.pi / 2) * (R if k % 2 == 0 else r_),
                math.sin(a + k * math.pi / 5 - math.pi / 2) * (R if k % 2 == 0 else r_)) for k in range(10)]
        ctx.poly([(x + px, y + py) for px, py in pts], _mix(ctx.col, (255, 255, 255), (i % 3) * 0.2), 245)
    _fall(ctx, 36, 5, 0.08, 0.03, d)
    ctx.glow(4, 1.3)


_BULBS = [(255, 70, 70), (255, 200, 40), (60, 200, 90), (70, 150, 255), (255, 120, 220)]


@_reg("邊框", "#FFFFFF")
def _聖誕燈串(ctx):
    W, H, s = ctx.W, ctx.H, ctx.s
    sw = 3 if W >= H else 2
    n_each = 7
    idx = 0
    for b in range(sw):
        x0, x1 = W * b / sw, W * (b + 1) / sw
        sag = H * 0.07
        pts = [(x0 + (x1 - x0) * k / 30, 6 * s + sag * math.sin(math.pi * k / 30)) for k in range(31)]
        for p1, p2 in zip(pts, pts[1:]):
            ctx.line(p1, p2, (40, 70, 40), 255, max(1.5, 3 * s))
        for k in range(n_each):
            u = (k + 0.5) / n_each
            bx = x0 + (x1 - x0) * u
            by = 6 * s + sag * math.sin(math.pi * u)
            col = _BULBS[idx % len(_BULBS)]
            on = 0.35 + 0.65 * (math.sin(ctx.t * 3 + idx * 2.1) > -0.2)
            ctx.rect(bx - 4 * s, by, bx + 4 * s, by + 8 * s, (90, 90, 90), 255)
            cv2.ellipse(ctx.rgb, (int(bx), int(by + 20 * s)), (max(2, int(8 * s)), max(3, int(13 * s))), 0, 0, 360,
                        tuple(int(v * on + 40 * (1 - on)) for v in col), -1, cv2.LINE_AA)
            cv2.ellipse(ctx.a, (int(bx), int(by + 20 * s)), (max(2, int(8 * s)), max(3, int(13 * s))), 0, 0, 360,
                        255, -1, cv2.LINE_AA)
            idx += 1
    ctx.glow(9, 1.5)


@_reg("邊框", "#FFD54F")
def _跑馬燈框(ctx):
    W, H, s = ctx.W, ctx.H, ctx.s
    m = 18 * s
    step = 34 * s
    per = 2 * ((W - 2 * m) + (H - 2 * m))
    n = max(8, int(per / step))
    ctx.rect(0, 0, W, int(m * 2), (40, 10, 30), 255)
    ctx.rect(0, H - int(m * 2), W, H, (40, 10, 30), 255)
    ctx.rect(0, 0, int(m * 2), H, (40, 10, 30), 255)
    ctx.rect(W - int(m * 2), 0, W, H, (40, 10, 30), 255)
    w_, h_ = W - 2 * m, H - 2 * m
    for k in range(n):
        d = k / n * per
        if d < w_:
            x, y = m + d, m
        elif d < w_ + h_:
            x, y = W - m, m + d - w_
        elif d < 2 * w_ + h_:
            x, y = W - m - (d - w_ - h_), H - m
        else:
            x, y = m, H - m - (d - 2 * w_ - h_)
        on = (k + int(ctx.t * 8)) % 3 == 0
        ctx.circle(x, y, 7 * s, ctx.col if on else _mix(ctx.col, (60, 30, 0), 0.6), 255)
    ctx.glow(5, 1.3)


@_reg("裝飾", "#D7261E")
def _燈籠搖擺(ctx):
    W, H, s = ctx.W, ctx.H, ctx.s
    for i, fx in enumerate((0.14, 0.86)):
        ax, ay = W * fx, 0
        ang = math.sin(ctx.t * 1.6 + i * 1.3) * 0.12
        L = H * 0.16
        cx, cy = ax + math.sin(ang) * L, ay + math.cos(ang) * L
        ctx.line((ax, ay), (cx, cy), (200, 160, 60), 255, max(1.5, 3 * s))
        R = 70 * s
        cy2 = cy + R * 0.9
        ctx.rect(cx - R * 0.45, cy, cx + R * 0.45, cy + R * 0.22, (230, 180, 60), 255)
        cv2.ellipse(ctx.rgb, (int(cx), int(cy2)), (int(R), int(R * 0.78)), math.degrees(ang), 0, 360,
                    tuple(int(v) for v in ctx.col), -1, cv2.LINE_AA)
        cv2.ellipse(ctx.a, (int(cx), int(cy2)), (int(R), int(R * 0.78)), math.degrees(ang), 0, 360, 255, -1, cv2.LINE_AA)
        for k in (-0.55, 0, 0.55):          # 燈籠的直條紋
            cv2.ellipse(ctx.rgb, (int(cx), int(cy2)), (max(1, int(R * abs(k) + 1)), int(R * 0.76)),
                        math.degrees(ang), 0, 360, (150, 20, 20), max(1, int(2 * s)), cv2.LINE_AA)
        ctx.circle(cx - R * 0.35, cy2 - R * 0.3, R * 0.16, (255, 120, 100), 200)
        by = cy2 + R * 0.78
        ctx.rect(cx - R * 0.45, by - R * 0.05, cx + R * 0.45, by + R * 0.18, (230, 180, 60), 255)
        for k in range(7):                   # 流蘇
            tx = cx - R * 0.3 + k * R * 0.1
            sw = math.sin(ctx.t * 2.2 + k * 0.6) * 4 * s
            ctx.line((tx, by + R * 0.18), (tx + sw, by + R * 0.75), (230, 50, 40), 255, max(1.5, 3 * s))
    ctx.glow(10, 1.25)


@_reg("裝飾", "#C62828")
def _聖誕彩球(ctx):
    W, H, s = ctx.W, ctx.H, ctx.s
    cols = [ctx.col, (255, 196, 40), (30, 120, 70), (60, 110, 220), (210, 210, 220)]
    n = 5 if W >= H else 3
    for i in range(n):
        ax = W * (i + 0.5) / n
        L = H * (0.10 + 0.08 * ((i * 7) % 3))
        ang = math.sin(ctx.t * 1.4 + i * 1.1) * 0.08
        cx, cy = ax + math.sin(ang) * L, math.cos(ang) * L
        ctx.line((ax, 0), (cx, cy), (220, 200, 140), 255, max(1.2, 2 * s))
        R = (38 + 10 * (i % 2)) * s
        ctx.rect(cx - R * 0.25, cy, cx + R * 0.25, cy + R * 0.3, (215, 185, 90), 255)
        col = cols[i % len(cols)]
        ctx.circle(cx, cy + R * 1.2, R, col, 255)
        ctx.line((cx - R * 0.92, cy + R * 1.2), (cx + R * 0.92, cy + R * 1.2), _mix(col, (255, 255, 255), 0.5),
                 255, max(1.5, R * 0.12))
        ctx.circle(cx - R * 0.35, cy + R * 0.85, R * 0.22, (255, 255, 255), 210)
    ctx.glow(5, 1.15)


@_reg("裝飾", "#7CF5FF")
def _音樂等化器(ctx):
    W, H, s = ctx.W, ctx.H, ctx.s
    n = 24 if W >= H else 14
    bw = W * 0.8 / n
    x0 = W * 0.1
    base = H * 0.92
    for i in range(n):
        v = (0.35 + 0.3 * math.sin(ctx.t * 7.1 + i * 0.9) + 0.25 * math.sin(ctx.t * 11.3 + i * 2.3)
             + 0.2 * math.sin(ctx.t * 3.7 - i * 0.5))
        h = max(0.05, min(1.0, v)) * H * 0.28
        col = _mix(ctx.col, (255, 80, 200), i / max(1, n - 1))
        ctx.rect(x0 + i * bw + bw * 0.15, base - h, x0 + (i + 1) * bw - bw * 0.15, base, col, 240)
        ctx.rect(x0 + i * bw + bw * 0.15, base - h - 8 * s, x0 + (i + 1) * bw - bw * 0.15, base - h - 4 * s,
                 (255, 255, 255), 230)
    ctx.glow(6, 1.3)


@_reg("箭頭標示", "#FF4D4D")
def _定位點脈衝(ctx):
    cx, cy = ctx.W / 2, ctx.H / 2
    s = ctx.s
    for k in range(3):
        p = ((ctx.t * 0.8 + k / 3) % 1.0)
        cv2.ellipse(ctx.rgb, (int(cx), int(cy)), (max(1, int(110 * s * p)), max(1, int(36 * s * p))), 0, 0, 360,
                    tuple(int(v) for v in ctx.col), max(2, int(6 * s)), cv2.LINE_AA)
        cv2.ellipse(ctx.a, (int(cx), int(cy)), (max(1, int(110 * s * p)), max(1, int(36 * s * p))), 0, 0, 360,
                    int(255 * (1 - p)), max(2, int(6 * s)), cv2.LINE_AA)
    hop = abs(math.sin(ctx.t * 3.0)) * 18 * s
    R = 46 * s
    py = cy - R * 2.1 - hop
    ctx.poly([(cx - R * 0.82, py + R * 0.55), (cx, cy - hop * 0.2), (cx + R * 0.82, py + R * 0.55)], None, 255)
    ctx.circle(cx, py, R, None, 255)
    ctx.circle(cx, py, R * 0.42, (255, 255, 255), 255)


@_reg("箭頭標示", "#FFFFFF")
def _對焦框(ctx):
    W, H, s = ctx.W, ctx.H, ctx.s
    p = _ease(min(1.0, ctx.t / 0.6))
    hw = min(W, H) * (0.45 - 0.17 * p)
    hh = hw * 0.75
    cx, cy = W / 2, H / 2
    L = hw * 0.32
    th = max(2, 5 * s)
    a = 255 if ctx.t < 0.6 or (ctx.t * 4) % 2 < 1.4 else 140
    col = ctx.col if ctx.t < 0.6 else (120, 255, 140)
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = cx + sx * hw, cy + sy * hh
            ctx.line((x, y), (x - sx * L, y), col, a, th)
            ctx.line((x, y), (x, y - sy * L), col, a, th)
    ctx.line((cx - 14 * s, cy), (cx + 14 * s, cy), col, a, max(1.5, 3 * s))
    ctx.line((cx, cy - 14 * s), (cx, cy + 14 * s), col, a, max(1.5, 3 * s))


@_reg("背景", "#FFC94D")
def _漸層流動金色(ctx):
    _flow(ctx, [(60, 35, 5), (160, 105, 20), (240, 190, 70), (255, 235, 160)])


@_reg("背景", "#FFB3C6")
def _波點背景(ctx):
    W, H, s = ctx.W, ctx.H, ctx.s
    img = np.empty((H, W, 3), np.uint8)
    img[:] = _mix(ctx.col, (255, 255, 255), 0.7)
    g = int(90 * s)
    off = int(ctx.t * 30 * s) % (2 * g)
    for yy in range(-2 * g, H + 2 * g, g):
        row = (yy // g) % 2
        for xx in range(-2 * g, W + 2 * g, 2 * g):
            x = xx + row * g + off
            y = yy + off // 2
            cv2.circle(img, (int(x), int(y)), int(g * 0.26), (255, 255, 255), -1, cv2.LINE_AA)
    _bg(ctx, img)


# ---------------------------------------------------------------- v3.17
@_reg("裝飾", "#FFFFFF")
def _紙飛機(ctx):
    """三架紙飛機從左下往右上飛過，後面拖著虛線。"""
    W, H, s = ctx.W, ctx.H, ctx.s
    for k in range(3):
        per = 4.5 + k * 1.3
        u = ((ctx.t + k * 1.7) % per) / per * 1.4 - 0.2
        y0 = H * (0.75 - 0.22 * k)
        pts = []
        for j in range(40):
            v = u - j * 0.012
            if v < -0.2:
                break
            pts.append((W * v, y0 - H * 0.25 * v + math.sin(v * 9 + k) * H * 0.04))
        for j in range(0, len(pts) - 1, 3):
            ctx.line(pts[j], pts[j + 1], (255, 255, 255), int(200 * (1 - j / 40)), max(1.5, 2.5 * s))
        if len(pts) > 1:
            (x, y), (x2, y2) = pts[0], pts[1]
            ang = math.atan2(y - y2, x - x2)
            L = 34 * s * (1 + 0.25 * (k == 0))
            ca, sa = math.cos(ang), math.sin(ang)
            nose = (x + ca * L, y + sa * L)
            tail_l = (x - sa * L * 0.45, y + ca * L * 0.45)
            tail_r = (x + sa * L * 0.45, y - ca * L * 0.45)
            mid = (x + ca * L * 0.15, y + sa * L * 0.15)
            ctx.poly([nose, tail_l, mid], _mix(ctx.col, (180, 190, 210), 0.15), 250)
            ctx.poly([nose, mid, tail_r], ctx.col, 250)
            ctx.line(nose, mid, (170, 180, 200), 250, max(1, 1.5 * s))


@_reg("裝飾", "#FF7043")
def _熱氣球(ctx):
    """幾顆彩色熱氣球慢慢往上飄、左右輕輕晃（旅行、生日、祝福）。"""
    W, H, s = ctx.W, ctx.H, ctx.s
    r = ctx.rng(3)
    cols = [ctx.col, (255, 202, 40), (66, 165, 245), (102, 187, 106), (236, 64, 122)]
    n = 5
    xs, sp, sz = r.random(n), 0.5 + r.random(n) * 0.5, 0.6 + r.random(n) * 0.6
    for k in range(n):
        R = 46 * s * sz[k]
        y = H + R * 2 - ((ctx.t * 0.05 * sp[k] + k / n) % 1.0) * (H + R * 5)
        x = W * (0.08 + 0.84 * xs[k]) + math.sin(ctx.t * 0.8 + k) * 14 * s
        col = cols[k % len(cols)]
        cv2.ellipse(ctx.rgb, (int(x), int(y)), (int(R), int(R * 1.15)), 0, 0, 360, tuple(int(v) for v in col), -1, cv2.LINE_AA)
        cv2.ellipse(ctx.a, (int(x), int(y)), (int(R), int(R * 1.15)), 0, 0, 360, 250, -1, cv2.LINE_AA)
        ctx.poly([(x - R * 0.8, y + R * 0.6), (x + R * 0.8, y + R * 0.6), (x + R * 0.3, y + R * 1.45), (x - R * 0.3, y + R * 1.45)], col, 250)
        light = _mix(col, (255, 255, 255), 0.45)
        cv2.ellipse(ctx.rgb, (int(x), int(y)), (max(1, int(R * 0.35)), int(R * 1.1)), 0, 0, 360, tuple(int(v) for v in light), -1, cv2.LINE_AA)
        for sx in (-1, 1):
            ctx.line((x + sx * R * 0.28, y + R * 1.45), (x + sx * R * 0.2, y + R * 1.9), (90, 70, 50), 250, max(1, 1.5 * s))
        ctx.rect(x - R * 0.25, y + R * 1.9, x + R * 0.25, y + R * 2.2, (140, 96, 60), 250)


@_reg("邊框", "#FFE082")
def _夜市燈泡串(ctx):
    """上面一串彩色圓燈泡（夜市、派對），一顆一顆輪流亮。"""
    W, H, s = ctx.W, ctx.H, ctx.s
    sag = H * 0.05
    pts = [(W * k / 40, 8 * s + sag * math.sin(math.pi * k / 40)) for k in range(41)]
    for p1, p2 in zip(pts, pts[1:]):
        ctx.line(p1, p2, (40, 34, 30), 255, max(1.5, 2.5 * s))
    n = 18 if W >= H else 11
    for k in range(n):
        u = (k + 0.5) / n
        bx, by = W * u, 8 * s + sag * math.sin(math.pi * u)
        col = _BULBS[k % len(_BULBS)] if k % 3 else ctx.col
        on = 0.45 + 0.55 * (((k + int(ctx.t * 4)) % 4) != 0)
        ctx.rect(bx - 3 * s, by, bx + 3 * s, by + 7 * s, (80, 80, 80), 255)
        ctx.circle(bx, by + 20 * s, 14 * s, tuple(int(v * on + 30 * (1 - on)) for v in col), 255)
    ctx.glow(10, 1.6)



@_reg("粒子", "#DDEEFF")
def _玻璃雨滴(ctx):
    """隔著窗戶看：玻璃上大大小小的雨滴，有的停著、有的拖著水痕滑下來（下雨天、想念、文青）。"""
    W, H, s = ctx.W, ctx.H, ctx.s
    r = ctx.rng(5)
    n = int(70 * (W * H) / (1280 * 720)) + 30
    xs, ys, rs, mv = r.random(n), r.random(n), r.random(n), r.random(n)
    sp = 0.04 + r.random(n) * 0.12
    for k in range(n):
        R = (5 + rs[k] ** 2 * 16) * s
        y = ys[k] * H
        if mv[k] > 0.6:                                     # 會滑的：拖一條水痕
            y = ((ys[k] + ctx.t * sp[k]) % 1.1 - 0.05) * H
            ctx.line((xs[k] * W, y - 70 * s * (0.5 + rs[k])), (xs[k] * W, y), (235, 245, 255), 60, max(1, R * 0.45))
        x = xs[k] * W
        cv2.ellipse(ctx.rgb, (int(x), int(y)), (int(R), int(R * 1.15)), 0, 0, 360, (190, 205, 220), -1, cv2.LINE_AA)
        cv2.ellipse(ctx.a, (int(x), int(y)), (int(R), int(R * 1.15)), 0, 0, 360, 70, -1, cv2.LINE_AA)
        cv2.ellipse(ctx.rgb, (int(x), int(y)), (int(R), int(R * 1.15)), 0, 0, 360, (60, 70, 84), max(1, int(R * 0.18)), cv2.LINE_AA)
        cv2.ellipse(ctx.a, (int(x), int(y)), (int(R), int(R * 1.15)), 0, 0, 360, 120, max(1, int(R * 0.18)), cv2.LINE_AA)
        ctx.circle(x - R * 0.35, y - R * 0.4, max(1, R * 0.28), (255, 255, 255), 230)


@_reg("粒子", "#F08AA0")
def _梅花飄落(ctx):
    """粉紅梅花瓣（五瓣小花和單片花瓣）慢慢轉著飄落（古風、新年、書法、長輩祝福）。"""
    W, H, s = ctx.W, ctx.H, ctx.s
    r = ctx.rng(7)
    n = int(26 * (W * H) / (1280 * 720)) + 12
    xs, ph, sz, sp, kind = r.random(n), r.random(n), r.random(n), 0.05 + r.random(n) * 0.06, r.random(n)
    col = ctx.col
    for k in range(n):
        y = ((ph[k] + ctx.t * sp[k]) % 1.1 - 0.05) * H
        x = (xs[k] * W + np.sin(ctx.t * 0.9 + k) * 40 * s) % W
        R = (10 + sz[k] * 12) * s
        rot = ctx.t * (0.6 + sz[k]) + k
        if kind[k] < 0.4:                                   # 整朵五瓣花
            for j in range(5):
                a = rot + j * 2 * np.pi / 5
                ctx.circle(x + np.cos(a) * R * 0.75, y + np.sin(a) * R * 0.75, R * 0.55, col, 235)
            ctx.circle(x, y, R * 0.32, (250, 220, 120), 255)
        else:                                               # 單片花瓣（橢圓，轉的時候變窄）
            ax = max(1, int(R * 0.8))
            ay = max(1, int(R * 0.45 * (0.35 + 0.65 * abs(np.cos(rot * 1.3)))))
            ang = int(np.degrees(rot)) % 360
            cv2.ellipse(ctx.rgb, (int(x), int(y)), (ax, ay), ang, 0, 360, tuple(int(v) for v in col), -1, cv2.LINE_AA)
            cv2.ellipse(ctx.a, (int(x), int(y)), (ax, ay), ang, 0, 360, 220, -1, cv2.LINE_AA)


@_reg("裝飾", "#FFD98A")
def _音符飄浮(ctx):
    """金色音符（八分、十六分音符）一邊左右搖一邊往上飄、慢慢淡掉，會發光（音樂、唱歌、鋼琴、KTV）。"""
    W, H, s = ctx.W, ctx.H, ctx.s
    r = ctx.rng(9)
    n = int(14 * (W * H) / (1280 * 720)) + 8
    xs, ph, sz, sp, kind = r.random(n), r.random(n), r.random(n), 0.06 + r.random(n) * 0.05, r.random(n)
    col = ctx.col
    for k in range(n):
        u = (ph[k] + ctx.t * sp[k]) % 1.0
        y = H * (1.05 - u * 1.15)
        x = xs[k] * W + np.sin(ctx.t * 1.4 + k * 1.7) * 30 * s
        R = (9 + sz[k] * 10) * s
        al = int(255 * min(1.0, u * 5) * min(1.0, (1 - u) * 3))
        if al <= 4:
            continue
        cv2.ellipse(ctx.rgb, (int(x), int(y)), (int(R * 1.25), int(R * 0.9)), -20, 0, 360, tuple(int(v) for v in col), -1, cv2.LINE_AA)
        cv2.ellipse(ctx.a, (int(x), int(y)), (int(R * 1.25), int(R * 0.9)), -20, 0, 360, al, -1, cv2.LINE_AA)
        sx = x + R * 1.05
        ctx.line((sx, y), (sx, y - R * 3.6), col, al, max(2, R * 0.28))
        if kind[k] < 0.5:                                   # 八分音符：一條旗
            ctx.line((sx, y - R * 3.6), (sx + R * 1.4, y - R * 2.4), col, al, max(2, R * 0.35))
        else:                                               # 十六分音符：兩條旗
            for j in (0, 1):
                ctx.line((sx, y - R * (3.6 - j * 1.0)), (sx + R * 1.4, y - R * (2.4 - j * 1.0)), col, al, max(2, R * 0.32))
    ctx.glow(6, 1.4)


# ---------------------------------------------------------------- v3.18
@_reg("裝飾", "#FFA726")
def _小魚游過(ctx):
    """幾條彩色小魚在畫面下方和兩邊慢慢游過、尾巴擺動，偶爾吐一顆小泡泡（海邊、水族館、孩子）。"""
    W, H, s = ctx.W, ctx.H, ctx.s
    r = ctx.rng(4)
    cols = [ctx.col, (255, 213, 79), (79, 195, 247), (240, 98, 146), (255, 255, 255)]
    n = 6
    ys, ph, sz, sp = r.random(n), r.random(n), r.random(n), 0.04 + r.random(n) * 0.04
    for k in range(n):
        face = 1 if k % 2 == 0 else -1
        L = (38 + sz[k] * 26) * s
        u = (ph[k] + ctx.t * sp[k]) % 1.0
        x = -L * 2 + u * (W + L * 4)
        if face < 0:
            x = W - x
        band = (0.72 + 0.22 * ys[k]) if k % 3 else (0.08 + 0.14 * ys[k])
        y = H * band + math.sin(ctx.t * 1.6 + k) * 8 * s
        col = cols[k % len(cols)]
        h = L * 0.5
        cv2.ellipse(ctx.rgb, (int(x), int(y)), (int(L / 2), int(h / 2)), 0, 0, 360, tuple(int(v) for v in col), -1, cv2.LINE_AA)
        cv2.ellipse(ctx.a, (int(x), int(y)), (int(L / 2), int(h / 2)), 0, 0, 360, 240, -1, cv2.LINE_AA)
        sw = math.sin(ctx.t * 9 + k) * h * 0.25
        tx = x - face * L * 0.45
        ctx.poly([(tx, y), (tx - face * L * 0.38, y - h * 0.5 + sw), (tx - face * L * 0.38, y + h * 0.5 + sw)], col, 240)
        ctx.circle(x + face * L * 0.28, y - h * 0.12, max(1.5, L * 0.06), (20, 20, 30), 250)
        bu = (ctx.t * 0.7 + k * 0.37) % 1.0
        if bu < 0.6:
            ctx.circle(x + face * L * 0.55, y - h * 0.4 - bu * 60 * s, max(2, 4 * s), (230, 250, 255), int(200 * (1 - bu / 0.6)), max(1, int(1.5 * s)))


# ---------------------------------------------------------------- v3.99
@_reg("粒子", "#FF5A7A")
def _彩紙砲(ctx):
    """兩邊下角的彩紙砲「砰」一聲噴出滿滿的彩紙（會翻面、轉圈、慢慢飄下來），每 3 秒噴一次（生日、畢業、過年、得獎）。"""
    from .fx4 import _confetti_set, _CONF_COLS
    W, H = ctx.W, ctx.H
    cyc = 3.0
    p = (ctx.t % cyc) / 2.4
    if p >= 1.0:
        return None
    k, g = 4.0, 3.6 * H
    shrink = 1 - max(0.0, min(1.0, (p - 0.72) / 0.28)) ** 2
    cols = [tuple(float(v) for v in c) for c in _CONF_COLS]
    cols[0] = tuple(float(v) for v in ctx.col)
    for side, t0, vx, vy, sz, rot, flip, ph, ci in _confetti_set(W, H)[::2]:
        tau = (p - t0) * 1.5
        if tau <= 0:
            continue
        e = (1 - math.exp(-k * tau)) / k
        x = (0.0 if side < 0 else W) - side * vx * e
        y = H + (g / k) * tau + (vy - g / k) * e
        sz = sz * shrink
        if sz < 1 or y > H + sz * 2:
            continue
        x += math.sin(ph + tau * 7) * sz * 1.5 * min(1.0, tau * 3)
        a = ph + rot * tau
        fw = abs(math.cos(ph * 2 + flip * tau))
        hw, hh = sz * 0.5 * max(0.12, fw), sz * 0.28
        ca, sa = math.cos(a), math.sin(a)
        pts = [(x + ca * dx - sa * dy, y + sa * dx + ca * dy) for dx, dy in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))]
        c = cols[int(ci)]
        ctx.poly(pts, tuple(v * (0.7 + 0.3 * fw) for v in c), 245)


def names(cat: str | None = None) -> list[str]:
    return [n for n, (c, _) in ELEMENTS.items() if cat in (None, "全部", c)]
