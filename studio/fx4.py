"""轉場再加（v3.10、v3.12、v3.17）：剪映、CapCut 最近流行的 6 種。

拉伸過渡、模糊上滑、模糊左滑、色塊掃過、霓虹掃光、縮小卡片。全部程式即時算（跟其他轉場一樣接在 fx.transition）。
"""
from __future__ import annotations

import math
from functools import lru_cache

import cv2
import numpy as np

from . import accel as _acc
from .fx2 import _ease, _grid, _mix, _over

TRANSITIONS4 = ["拉伸過渡", "模糊上滑", "模糊左滑", "色塊掃過", "霓虹掃光", "縮小卡片",
                "對焦切換", "快門開合", "新聞擦過", "卡片輪播",     # v3.12 +4
                "鐵捲門", "疊影溶解", "幻燈機換片", "放大鏡穿越",     # v3.17 +4
                "墨滴暈開", "漩渦攪拌",                               # v3.17 +2（墨滴暈開原本跟 fx2「墨水暈開」撞名，v3.46 改名）
                "刮開轉場",                                           # v3.46
                "雲朵穿越",                                           # v3.47
                "雪花紛飛",                                           # v3.56
                "電視關機",                                           # v3.61
                "拉鍊拉開",                                           # v3.67
                "花瓣飄過",                                           # v3.68
                "泡泡升起",                                           # v3.69
                "摺紙對摺",                                           # v3.70
                "熱氣蒸散",                                           # v3.78
                "融化滴落", "燈塔光掃",                               # v3.80、v3.83
                "彩紙噴發",                                           # v3.90
                "散景光斑",                                           # v4.9
                "流星劃過"]                                           # v4.11


def transition4(name, rgbA, aA, rgbB, aB, p, W, H):
    fn = _T.get(name)
    return None if fn is None else fn(rgbA, aA, rgbB, aB, max(0.0, min(1.0, p)), W, H)


_T = {}


def _t(name):
    def deco(fn):
        _T[name] = fn
        return fn
    return deco


def _affine(img, a, M, W, H, border=cv2.BORDER_REFLECT):
    return (_acc.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=border),
            _acc.warpAffine(a, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=border))


def _mblur(img, k, horiz):
    """方向模糊（盒狀，速度跟模糊多大無關）。"""
    k = int(k)
    if k < 3:
        return img
    return cv2.blur(img, (k, 1) if horiz else (1, k))


@_t("拉伸過渡")
def _stretch(A, aA, B, aB, p, W, H):
    """前一段往右邊拉長變糊，下一段從拉長的樣子彈回來。"""
    if p < 0.5:
        q = _ease(p / 0.5)
        s = 1 + 2.5 * q
        M = np.float32([[s, 0, (1 - s) * W * 0.5], [0, 1, 0]])
        rgb, al = _affine(A, aA, M, W, H)
        return _mblur(rgb, W * 0.08 * q, True), al
    q = _ease((p - 0.5) / 0.5)
    s = 1 + 2.5 * (1 - q)
    M = np.float32([[s, 0, (1 - s) * W * 0.5], [0, 1, 0]])
    rgb, al = _affine(B, aB, M, W, H)
    return _mblur(rgb, W * 0.08 * (1 - q), True), al


def _slide_blur(A, aA, B, aB, p, W, H, vertical):
    e = _ease(p)
    L = H if vertical else W
    d = e * L
    k = L * 0.12 * np.sin(np.pi * p)
    if vertical:
        Ma = np.float32([[1, 0, 0], [0, 1, -d]])
        Mb = np.float32([[1, 0, 0], [0, 1, L - d]])
    else:
        Ma = np.float32([[1, 0, -d], [0, 1, 0]])
        Mb = np.float32([[1, 0, L - d], [0, 1, 0]])
    ra, la = _affine(A, aA, Ma, W, H, cv2.BORDER_CONSTANT)
    rb, lb = _affine(B, aB, Mb, W, H, cv2.BORDER_CONSTANT)
    xx, yy = _grid(H, W)
    m = ((yy if vertical else xx) >= (1 - e) - 1e-6).astype(np.float32)
    rgb, al = _mix(ra, la, rb, lb, m)
    return _mblur(rgb, k, not vertical), al


@_t("模糊上滑")
def _up(A, aA, B, aB, p, W, H):
    return _slide_blur(A, aA, B, aB, p, W, H, True)


@_t("模糊左滑")
def _left(A, aA, B, aB, p, W, H):
    return _slide_blur(A, aA, B, aB, p, W, H, False)


_BARS = [(255, 214, 64), (255, 96, 120), (80, 170, 255)]


@_t("色塊掃過")
def _bars(A, aA, B, aB, p, W, H):
    """三條彩色斜色塊一條接一條掃過去，色塊後面換成下一段。"""
    xx, yy = _grid(H, W)
    pos = xx * 0.8 + yy * 0.2
    rgb, al = (A.copy(), aA.copy())
    last = None
    for k, col in enumerate(_BARS):
        q = _ease(min(1.0, max(0.0, (p - k * 0.12) / 0.64)))
        edge = q * 1.3 - 0.15
        cover = pos < edge
        last = edge
        layer = np.zeros_like(A)
        layer[:] = col
        rgb = np.where(cover[:, :, None], layer, rgb)
        al = np.where(cover, 255, al).astype(np.uint8)
    # 最後一條後面露出 B
    qb = _ease(min(1.0, max(0.0, (p - 0.36) / 0.64)))
    edgeb = qb * 1.3 - 0.15 - 0.02
    show = (pos < edgeb).astype(np.float32)
    return _mix(rgb, al, B, aB, show)


@_t("霓虹掃光")
def _neon(A, aA, B, aB, p, W, H):
    """一道發光的霓虹線斜斜掃過，線過去的地方變成下一段。"""
    xx, yy = _grid(H, W)
    pos = xx * 0.75 + (1 - yy) * 0.25
    e = _ease(p) * 1.2 - 0.1
    m = np.clip((e - pos) * 60, 0, 1)
    rgb, al = _mix(A, aA, B, aB, m)
    d = np.abs(pos - e)
    glow = np.exp(-(d / 0.012) ** 2) + 0.45 * np.exp(-(d / 0.05) ** 2)
    glow *= np.sin(np.pi * min(1.0, p * 1.05))
    col = np.array([120, 230, 255], np.float32) * (1 - xx[:, :, None]) + np.array([255, 90, 220], np.float32) * xx[:, :, None]
    out = rgb.astype(np.float32) + col * glow[:, :, None]
    return np.clip(out, 0, 255).astype(np.uint8), np.maximum(al, (np.clip(glow, 0, 1) * 255).astype(np.uint8))


@_t("縮小卡片")
def _card(A, aA, B, aB, p, W, H):
    """前一段縮成圓角卡片往上飛走，露出下一段（下一段同時從微微放大回正）。"""
    e = _ease(p)
    zb = 1.08 - 0.08 * e
    Mb = np.float32([[zb, 0, (1 - zb) * W / 2], [0, zb, (1 - zb) * H / 2]])
    rb, lb = _affine(B, aB, Mb, W, H)
    rb = (rb.astype(np.float32) * (0.55 + 0.45 * e)).astype(np.uint8)
    s = 1 - 0.35 * min(1.0, e * 1.6)
    up = max(0.0, (e - 0.35) / 0.65) ** 2 * H * 1.1
    Ma = np.float32([[s, 0, (1 - s) * W / 2], [0, s, (1 - s) * H / 2 - up]])
    ra, la = _affine(A, aA, Ma, W, H, cv2.BORDER_CONSTANT)
    # 圓角
    r = int(min(W, H) * 0.06 * min(1.0, e * 3))
    if r > 1:
        x0, y0 = (1 - s) * W / 2, (1 - s) * H / 2 - up
        x1, y1 = x0 + W * s, y0 + H * s
        mask = np.zeros((H, W), np.uint8)
        cv2.rectangle(mask, (int(x0 + r), int(y0)), (int(x1 - r), int(y1)), 255, -1)
        cv2.rectangle(mask, (int(x0), int(y0 + r)), (int(x1), int(y1 - r)), 255, -1)
        for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r), (x0 + r, y1 - r), (x1 - r, y1 - r)):
            cv2.circle(mask, (int(cx), int(cy)), r, 255, -1, cv2.LINE_AA)
        la = np.minimum(la, mask)
        # 陰影
        sh = _acc.GaussianBlur(mask, (0, 0), max(2, min(W, H) * 0.02))
        sh = np.roll(sh, int(min(W, H) * 0.02), axis=0)
        rb = (rb.astype(np.float32) * (1 - 0.45 * sh[:, :, None] / 255)).astype(np.uint8)
    return _over(ra, la, rb, lb)


# ---------------------------------------------------------------- v3.12
@_t("對焦切換")
def _focus(A, aA, B, aB, p, W, H):
    """前一段失焦變糊、下一段從糊慢慢對焦清楚（像相機換對焦）。"""
    from .accel import big_blur
    k = np.sin(np.pi * p)
    sig = max(0.1, min(W, H) * 0.03 * k)
    m = _ease((p - 0.35) / 0.3)
    src, al_ = _mix(A, aA, B, aB, np.full((H, W), m, np.float32))
    if sig > 0.6:
        src = big_blur(src, sig)
    z = 1 + 0.04 * k
    M = np.float32([[z, 0, (1 - z) * W / 2], [0, z, (1 - z) * H / 2]])
    return _affine(src, al_, M, W, H)


@_t("快門開合")
def _shutter(A, aA, B, aB, p, W, H):
    """相機快門：六角形光圈從外面關到中間（黑），再打開變成下一段。"""
    src, sa = (A, aA) if p < 0.5 else (B, aB)
    q = min(1.0, p / 0.5) ** 1.5 if p < 0.5 else min(1.0, (1 - p) / 0.5) ** 1.5
    R = np.hypot(W, H) * 0.55
    r = R * (1 - q)
    mask = np.zeros((H, W), np.uint8)
    if r > 1:
        rot = q * 1.2
        pts = np.array([[W / 2 + r * np.cos(rot + k * np.pi / 3), H / 2 + r * np.sin(rot + k * np.pi / 3)] for k in range(6)],
                       np.int32)
        cv2.fillConvexPoly(mask, pts, 255, cv2.LINE_AA)
    mf = mask.astype(np.float32) / 255
    blade = np.full_like(src, 18)
    rgb = (src.astype(np.float32) * mf[:, :, None] + blade.astype(np.float32) * (1 - mf[:, :, None])).astype(np.uint8)
    al = np.maximum(sa, (255 * (1 - mf)).astype(np.uint8))
    return rgb, al


@_t("新聞擦過")
def _news_wipe(A, aA, B, aB, p, W, H):
    """新聞台：紅色條、白色條一前一後橫掃過去，後面換成下一段。"""
    xx, yy = _grid(H, W)
    e1 = _ease(min(1.0, p / 0.7)) * 1.25 - 0.1
    e2 = _ease(max(0.0, (p - 0.12) / 0.7)) * 1.25 - 0.1
    e3 = _ease(max(0.0, (p - 0.24) / 0.76)) * 1.25 - 0.1
    pos = xx + (yy - 0.5) * 0.06
    rgb, al = _mix(A, aA, B, aB, (pos < e3).astype(np.float32))
    rgb = rgb.copy()
    al = al.copy()
    red = (pos < e1) & (pos >= e2)
    white = (pos < e2) & (pos >= e3)
    rgb[red] = (210, 24, 34)
    rgb[white] = (245, 245, 245)
    al[red | white] = 255
    return rgb, al


@_t("卡片輪播")
def _carousel(A, aA, B, aB, p, W, H):
    """像社群輪播：兩張縮小成卡片（有間隔）一起往左滑，再放大回全螢幕。"""
    e = _ease(p)
    s = 1 - 0.18 * np.sin(np.pi * p)
    gap = W * 0.04 * np.sin(np.pi * p)
    off = e * (W * s + gap)
    cx0 = W / 2 - off
    Ma = np.float32([[s, 0, cx0 - s * W / 2], [0, s, (1 - s) * H / 2]])
    Mb = np.float32([[s, 0, cx0 + W * s + gap - s * W / 2], [0, s, (1 - s) * H / 2]])
    ra, la = _affine(A, aA, Ma, W, H, cv2.BORDER_CONSTANT)
    rb, lb = _affine(B, aB, Mb, W, H, cv2.BORDER_CONSTANT)
    bg = np.full_like(A, 24)
    rgb, al = _over(ra, la, bg, np.full_like(aA, 255))
    return _over(rb, lb, rgb, al)


# ---------------------------------------------------------------- v3.17
@lru_cache(maxsize=4)
def _shutter_tex(W, H):
    """鐵捲門的鐵片（一條條橫的凹凸，最下面一條深色底條＋把手）。"""
    S = min(W, H)
    step = max(6, int(S * 0.03))
    yy = np.arange(H, dtype=np.float32)[:, None]
    ph = (yy % step) / step
    v = 150 + 40 * np.cos(ph * 2 * np.pi) - 30 * (ph > 0.85)
    img = np.repeat(np.repeat(v, W, 1)[:, :, None], 3, 2)
    img[..., 2] += 8
    img = np.clip(img, 0, 255).astype(np.uint8)
    img.flags.writeable = False
    return img, step


@_t("鐵捲門")
def _rolling_door(A, aA, B, aB, p, W, H):
    """鐵捲門拉下來蓋住前一段，再拉上去露出下一段（台灣夜市、店面開張）。"""
    tex, step = _shutter_tex(W, H)
    src, sa = (A, aA) if p < 0.5 else (B, aB)
    q = _ease(p / 0.5) if p < 0.5 else 1 - _ease((p - 0.5) / 0.5)
    h = int(H * q)
    if h <= 0:
        return src, sa
    rgb = src.copy()
    al = sa.copy()
    rgb[:h] = tex[H - h:]
    bar = max(3, int(step * 0.9))
    y0 = max(0, h - bar)
    rgb[y0:h] = (88, 92, 102)
    hx = W // 2
    hw = max(4, W // 30)
    rgb[max(0, h - bar * 2 // 3):max(0, h - bar // 4), hx - hw:hx + hw] = (50, 52, 60)
    sh = min(H - h, max(2, int(H * 0.03)))
    if sh > 0:
        g = np.linspace(0.55, 1.0, sh, dtype=np.float32)[:, None, None]
        rgb[h:h + sh] = (rgb[h:h + sh].astype(np.float32) * g).astype(np.uint8)
    al[:h] = 255
    return rgb, al


@_t("疊影溶解")
def _double_dissolve(A, aA, B, aB, p, W, H):
    """兩段像底片雙重曝光一樣「濾色」疊在一起，亮的地方先透出來，再慢慢只剩下一段。"""
    a = A.astype(np.float32) / 255
    b = B.astype(np.float32) / 255
    ka, kb = min(1.0, 2 * (1 - p)), min(1.0, 2 * p)
    scr = 1 - (1 - a * ka) * (1 - b * kb)
    al = np.maximum((aA.astype(np.float32) * ka), (aB.astype(np.float32) * kb)).astype(np.uint8)
    return np.clip(scr * 255, 0, 255).astype(np.uint8), al


@_t("幻燈機換片")
def _slide_projector(A, aA, B, aB, p, W, H):
    """老幻燈機：前一張往右「喀」滑出去，中間閃一下黑和燈光，下一張從左邊滑進來，燈光閃爍一下才穩定。"""
    if p < 0.45:
        q = _ease(p / 0.45)
        src, sa, dx = A, aA, q * W
        k = 1 - 0.35 * q
    elif p < 0.55:
        bg = np.full_like(A, 10)
        g = np.sin((p - 0.45) / 0.1 * np.pi)
        bg[:] = (int(40 + 60 * g), int(36 + 54 * g), int(24 + 40 * g))
        return bg, np.full_like(aA, 255)
    else:
        q = _ease((p - 0.55) / 0.45)
        src, sa, dx = B, aB, -(1 - q) * W
        k = 0.65 + 0.35 * q + 0.12 * np.sin(q * 40) * (1 - q)
    M = np.float32([[1, 0, dx], [0, 1, 0]])
    rgb, al = _affine(src, sa, M, W, H, cv2.BORDER_CONSTANT)
    bg = np.full_like(A, 12)
    rgb, al = _over(rgb, al, bg, np.full_like(aA, 255))
    tint = 1 - (1 - np.array([1.0, 0.97, 0.88], np.float32)) * (1 - q if p >= 0.55 else q)
    warm = tint * k
    return np.clip(rgb.astype(np.float32) * warm, 0, 255).astype(np.uint8), al


@_t("放大鏡穿越")
def _magnifier(A, aA, B, aB, p, W, H):
    """一個放大鏡從左邊移到中間，鏡片裡看到的是下一段（放大），然後鏡片越變越大蓋滿畫面。"""
    S = min(W, H)
    move = _ease(min(1.0, p / 0.55))
    grow = _ease(max(0.0, (p - 0.5) / 0.5))
    cx = W * (-0.1 + 0.6 * move)
    cy = H * (0.6 - 0.1 * move)
    r0 = S * 0.22
    r = r0 + (np.hypot(W, H) * 0.75 - r0) * grow
    z = 1.35 - 0.35 * grow
    M = np.float32([[z, 0, cx - z * cx], [0, z, cy - z * cy]])
    rb, lb = _affine(B, aB, M, W, H)
    mask = np.zeros((H, W), np.uint8)
    cv2.circle(mask, (int(cx), int(cy)), int(r), 255, -1, cv2.LINE_AA)
    m = mask.astype(np.float32) / 255
    rgb, al = _mix(A, aA, rb, lb, m)
    if grow < 0.4:
        rgb = rgb.copy()
        rim = max(3, int(S * 0.018 * (1 - grow)))
        cv2.circle(rgb, (int(cx), int(cy)), int(r), (40, 34, 30), rim, cv2.LINE_AA)
        cv2.circle(rgb, (int(cx), int(cy)), int(r - rim * 0.6), (200, 170, 90), max(1, rim // 3), cv2.LINE_AA)
        hl = (int(cx - r * 0.45), int(cy - r * 0.45))
        if grow < 0.05:
            ov = rgb.copy()
            cv2.ellipse(ov, hl, (max(1, int(r * 0.2)), max(1, int(r * 0.08))), -40, 0, 360, (255, 255, 255), -1, cv2.LINE_AA)
            rgb = cv2.addWeighted(ov, 0.55, rgb, 0.45, 0)
        a_ = 1 - grow / 0.4
        ang = np.radians(45)
        x1, y1 = cx + np.cos(ang) * r, cy + np.sin(ang) * r
        x2, y2 = cx + np.cos(ang) * (r + S * 0.28), cy + np.sin(ang) * (r + S * 0.28)
        if a_ > 0.05:
            cv2.line(rgb, (int(x1), int(y1)), (int(x2), int(y2)), (70, 44, 30), max(3, int(S * 0.045 * a_)), cv2.LINE_AA)
        al = al.copy()
        al[mask > 0] = np.maximum(al[mask > 0], lb[mask > 0])
    return rgb, al


@lru_cache(maxsize=6)
def _ink_field(W, H):
    """墨水暈開的場（中心小、邊緣大，加低頻雜訊讓邊緣不規則）。"""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    S = min(W, H)
    r = np.hypot((xx - W / 2) / S, (yy - H / 2) / S)
    r = r / max(1e-6, float(r.max()))
    rng = np.random.default_rng(11)
    nz = cv2.resize(rng.random((max(2, H // 40), max(2, W // 40))).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC)
    nz2 = cv2.resize(rng.random((max(2, H // 10), max(2, W // 10))).astype(np.float32), (W, H))
    f = r * 0.78 + (nz - 0.5) * 0.3 + (nz2 - 0.5) * 0.07
    f.setflags(write=False)
    return f


@_t("墨滴暈開")
def _ink_bloom(A, aA, B, aB, p, W, H):
    """像一滴墨滴進水裡：下一段從中間暈開（邊緣不規則、有一圈深色墨邊），慢慢蓋滿畫面。"""
    f = _ink_field(W, H)
    thr = -0.15 + 1.35 * _ease(p)
    m = np.clip((thr - f) / 0.06, 0, 1)
    edge = np.clip(1 - np.abs(thr - 0.03 - f) / 0.05, 0, 1) * (1 - p) * 0.75
    rgb, al = _mix(A, aA, B, aB, m)
    rgb = (rgb.astype(np.float32) * (1 - edge[:, :, None]) + np.array((22, 20, 26), np.float32) * edge[:, :, None])
    return np.clip(rgb, 0, 255).astype(np.uint8), al


@lru_cache(maxsize=4)
def _polar(W, H):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dx, dy = xx - W / 2, yy - H / 2
    r = np.hypot(dx, dy)
    a = np.arctan2(dy, dx)
    R = float(np.hypot(W, H) / 2)
    for x_ in (r, a):
        x_.setflags(write=False)
    return r, a, R


def _swirl_img(img, al, amt, W, H):
    r, a, R = _polar(W, H)
    k = amt * np.clip(1 - r / R, 0, 1) ** 2
    mx = (W / 2 + np.cos(a + k) * r).astype(np.float32)
    my = (H / 2 + np.sin(a + k) * r).astype(np.float32)
    return (cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT),
            cv2.remap(al, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT))


@_t("漩渦攪拌")
def _swirl_mix(A, aA, B, aB, p, W, H):
    """像湯匙攪咖啡：前一段越轉越快捲進中間，換成下一段再慢慢轉回來停住。"""
    q = _ease(p)
    ra, la = _swirl_img(A, aA, 7.0 * q, W, H)
    rb, lb = _swirl_img(B, aB, -7.0 * (1 - q), W, H)
    m = np.full((H, W), np.clip((p - 0.35) / 0.3, 0, 1), np.float32)
    return _mix(ra, la, rb, lb, m)


@lru_cache(maxsize=4)
def _scratch_field(W, H):
    """刮開的順序場（0~1）：一行一行之字形（每行邊緣波浪狀、加細刮痕雜訊）。"""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    rows = 5
    v = yy / max(1, H) * rows
    wav = 0.18 * np.sin(xx / max(1, W) * 9.0 + np.floor(v) * 1.7)
    k = np.clip(np.floor(v + wav), 0, rows - 1)
    u = xx / max(1, W)
    u = np.where(k % 2 == 0, u, 1 - u)
    rng = np.random.default_rng(17)
    nz = cv2.resize(rng.random((max(2, H // 3), max(2, W // 60))).astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
    f = (k + u * 0.92 + (nz - 0.5) * 0.12) / rows
    f.setflags(write=False)
    return f


@_t("刮開轉場")
def _scratch(A, aA, B, aB, p, W, H):
    """像刮刮樂：前一段被一行一行之字形刮掉，下一段從刮痕裡露出來（刮痕邊緣有一點銀色亮邊）。"""
    f = _scratch_field(W, H)
    thr = -0.04 + 1.1 * p
    m = np.clip((thr - f) / 0.03, 0, 1)
    edge = np.clip(1 - np.abs(thr - 0.015 - f) / 0.015, 0, 1) * (1 - p) * 0.6
    rgb, al = _mix(A, aA, B, aB, m)
    rgb = rgb.astype(np.float32) * (1 - edge[:, :, None]) + np.float32(205) * edge[:, :, None]
    return np.clip(rgb, 0, 255).astype(np.uint8), al


@lru_cache(maxsize=4)
def _cloud_field(W, H):
    """柔和的雲（0~1）：幾層不同大小的雜訊疊起來，中間稍微多一點（從中間先起霧）。"""
    rng = np.random.default_rng(23)
    f = np.zeros((H, W), np.float32)
    amp = 1.0
    for cell in (6, 12, 24, 48):
        g = rng.random((cell * H // max(1, max(W, H)) + 2, cell * W // max(1, max(W, H)) + 2)).astype(np.float32)
        f += cv2.resize(g, (W, H), interpolation=cv2.INTER_CUBIC) * amp
        amp *= 0.5
    f = (f - f.min()) / max(1e-6, f.max() - f.min())
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx / max(1, W) - 0.5) * 1.4) ** 2 + (yy / max(1, H) - 0.5) ** 2)
    f = np.clip(f * 0.8 + (0.5 - r) * 0.4 + 0.1, 0, 1)
    f.setflags(write=False)
    return f


def _zoom(img, a, k, W, H):
    if abs(k - 1) < 1e-3:
        return img, a
    M = np.float32([[k, 0, W / 2 * (1 - k)], [0, k, H / 2 * (1 - k)]])
    return _affine(img, a, M, W, H)


@_t("雲朵穿越")
def _cloud_through(A, aA, B, aB, p, W, H):
    """像飛機穿過雲層：前一段往前推、白雲從中間湧上來蓋滿，再散開露出下一段（下一段從稍微放大慢慢回正）。"""
    f = _cloud_field(W, H)
    d = np.sin(np.pi * p) ** 3 * 1.25                                  # 雲有多厚（中間最厚）
    cov = np.clip((d - (1 - f)) / 0.3, 0, 1) ** 0.8
    ra, la = _zoom(A, aA, 1 + 0.12 * _ease(p), W, H)
    rb, lb = _zoom(B, aB, 1.12 - 0.12 * _ease(p), W, H)
    m = np.full((H, W), _ease((p - 0.42) / 0.16), np.float32)
    rgb, al = _mix(ra, la, rb, lb, m)
    shade = (0.8 + 0.2 * np.clip(f * 1.3 - 0.15, 0, 1))[:, :, None]
    cloud = np.float32((248, 250, 255)) * shade
    c3 = cov[:, :, None]
    out = rgb.astype(np.float32) * (1 - c3) + cloud * c3
    al = np.maximum(al.astype(np.float32), cov * 255)
    return np.clip(out, 0, 255).astype(np.uint8), al.astype(np.uint8)


@lru_cache(maxsize=4)
def _snow_flakes(W, H):
    """雪花轉場用的雪片：(x, 起點 y, 半徑, 速度, 左右晃的相位)，大的在前面（快取、唯讀）。"""
    S = min(W, H)
    rng = np.random.default_rng(W * 31 + H)
    n = int(np.clip(W * H / 900, 120, 1400))
    x = rng.uniform(0, W, n)
    y0 = rng.uniform(-H * 1.2, 0, n)
    r = S * (0.004 + rng.power(3, n) * 0.022)
    sp = 0.9 + r / max(1.0, S * 0.026) * 1.4                             # 大雪片（近的）掉得快
    ph = rng.uniform(0, 6.28, n)
    order = np.argsort(r)
    out = np.stack([x, y0, r, sp, ph], 1)[order]
    out.setflags(write=False)
    return out


@_t("雪花紛飛")
def _snow_fall(A, aA, B, aB, p, W, H):
    """大雪從上面飄下來越下越密，整個畫面白茫茫一片時換成下一段，雪再往下飄走變稀。"""
    S = min(W, H)
    fl = _snow_flakes(W, H)
    m = np.full((H, W), _ease((p - 0.4) / 0.2), np.float32)
    rgb, al = _mix(A, aA, B, aB, m)
    veil = np.sin(np.pi * p) ** 4 * 0.88                                 # 中間白茫茫
    out = rgb.astype(np.float32)
    if veil > 0.002:
        yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
        tint = np.float32((236, 242, 252)) * (0.94 + 0.06 * yy)
        out = out * (1 - veil) + tint * veil
    mask = np.zeros((H, W), np.uint8)
    dens = np.sin(np.pi * p) ** 0.7
    n = len(fl)
    show = int(n * dens)
    for k in range(n - show, n):
        x, y0, r, sp, ph = fl[k]
        y = (y0 + p * H * 1.6 * sp) % (H * 1.3) - H * 0.15
        if y - r > H or y + r < 0:
            continue
        xx = x + np.sin(ph + p * 9) * S * 0.02
        cv2.circle(mask, (int(xx), int(y)), max(1, int(r)), 255, -1, cv2.LINE_AA)
    k_ = max(3, int(S * 0.006) | 1)
    mask = cv2.GaussianBlur(mask, (k_, k_), 0).astype(np.float32)[:, :, None] / 255.0
    out = out * (1 - mask) + 255.0 * mask
    al = np.maximum(al, (mask[:, :, 0] * 255).astype(np.uint8))
    return np.clip(out, 0, 255).astype(np.uint8), al


def _crt_squash(img, al, sy, sx, glow, W, H):
    """把畫面壓扁到中間（垂直 sy、水平 sx 倍），越扁越亮，外面是黑色。"""
    h_ = max(1, int(round(H * sy)))
    w_ = max(1, int(round(W * sx)))
    small = cv2.resize(img, (w_, h_), interpolation=cv2.INTER_AREA if h_ < H else cv2.INTER_LINEAR).astype(np.float32)
    small = np.clip(small * (1 + glow) + 255 * glow * 0.6, 0, 255)
    out = np.zeros((H, W, 3), np.float32)
    y0, x0 = (H - h_) // 2, (W - w_) // 2
    out[y0:y0 + h_, x0:x0 + w_] = small
    if glow > 0.05:                                                      # 亮線的光暈
        k = max(3, int(min(W, H) * 0.02) | 1)
        out = np.clip(out + cv2.GaussianBlur(out, (k, k), 0) * glow * 0.8, 0, 255)
    a = np.zeros((H, W), np.uint8)
    a[:] = 255
    return out.astype(np.uint8), a


@_t("電視關機")
def _crt_off(A, aA, B, aB, p, W, H):
    """老電視關機：前一段上下壓扁成一條亮線、再縮成一個亮點熄掉；下一段從亮點拉成線再打開。"""
    if p < 0.5:
        q = p / 0.5
        img, al = A, aA
    else:
        q = (1 - p) / 0.5
        img, al = B, aB
    if q < 0.6:
        f = _ease(q / 0.6)
        sy, sx = max(1.5 / H, 1 - f * (1 - 1.5 / H)), 1.0
        glow = f * 0.8
    else:
        f = _ease((q - 0.6) / 0.4)
        sy, sx = 1.5 / H, max(1.5 / W, 1 - f * (1 - 1.5 / W))
        glow = 0.8 + f * 0.6
    if q > 0.97:
        return np.zeros((H, W, 3), np.uint8), np.full((H, W), 255, np.uint8)
    return _crt_squash(img, al, sy, sx, glow, W, H)



@_t("拉鍊拉開")
def _zipper(A, aA, B, aB, p, W, H):
    """拉鍊從上面拉到下面：前一段從中間裂成 V 字往左右分開（邊上一排金屬齒），露出下一段；拉到底再整個打開。"""
    S = max(1, min(W, H))
    k = 0.45                                                             # V 字開口斜率
    ys = -0.08 * H + _ease(min(1.0, p / 0.72)) * 1.16 * H                 # 拉頭的位置
    wide = _ease(max(0.0, (p - 0.62) / 0.38)) * (W / 2 + S * 0.05)         # 最後整個打開
    y = np.arange(H, dtype=np.float32)
    g = np.maximum(0.0, ys - y) * k + wide                               # 每一列的半寬
    g = np.minimum(g, W / 2 + S * 0.05)
    xx = np.arange(W, dtype=np.float32)[None, :]
    c = W / 2.0
    gg = g[:, None]
    left = xx < c
    mx = np.where(left, xx + gg, xx - gg)
    gap = np.abs(xx + 0.5 - c) < gg
    my = np.broadcast_to(y[:, None], (H, W))
    mx = np.ascontiguousarray(np.clip(mx, 0, W - 1).astype(np.float32))
    my = np.ascontiguousarray(my.astype(np.float32))
    ra = cv2.remap(A, mx, my, cv2.INTER_LINEAR)
    la = cv2.remap(aA, mx, my, cv2.INTER_NEAREST)
    show = gap.astype(np.float32)
    rgb, al = _mix(ra, la, B, aB, show)
    rgb = np.ascontiguousarray(rgb)
    # 金屬齒（裂開的兩邊各一排，一上一下交錯）
    if S >= 24 and p < 0.98:
        st = max(3, int(S * 0.02))
        tw, th = max(2, int(S * 0.016)), max(1, int(st * 0.45))
        yend = int(min(H, ys))
        for j, yy in enumerate(range(0, max(0, yend), st)):
            gx = float(g[min(H - 1, yy)])
            for side in (-1, 1):
                ex = c + side * gx
                if ex < -tw or ex > W + tw:
                    continue
                off = (0 if (j + (side > 0)) % 2 else th)
                x0 = int(ex - tw) if side < 0 else int(ex)
                cv2.rectangle(rgb, (x0, yy + off), (x0 + tw, yy + off + th), (196, 178, 120), -1)
                cv2.rectangle(rgb, (x0, yy + off), (x0 + tw, yy + off + max(1, th // 3)), (240, 228, 180), -1)
        # 拉頭（還沒拉出畫面時）
        if -S * 0.1 < ys < H + S * 0.1 and wide < S * 0.02:
            sw, sh = max(4, int(S * 0.05)), max(6, int(S * 0.08))
            cx, cy = int(c), int(ys)
            cv2.rectangle(rgb, (cx - sw // 2, cy - sh // 2), (cx + sw // 2, cy + sh // 2), (150, 140, 120), -1)
            cv2.rectangle(rgb, (cx - sw // 2 + 2, cy - sh // 2 + 2), (cx - sw // 6, cy + sh // 2 - 2), (220, 214, 196), -1)
            tl = max(3, int(S * 0.04))
            cv2.rectangle(rgb, (cx - sw // 4, cy + sh // 2), (cx + sw // 4, cy + sh // 2 + tl), (170, 160, 140), -1)
            cv2.circle(rgb, (cx, cy + sh // 2 + tl), max(2, sw // 3), (120, 112, 98), max(1, sw // 10))
            al = al.copy()
            al[max(0, cy - sh // 2):max(0, cy + sh // 2 + tl + sw // 3), max(0, cx - sw):max(0, cx + sw)] = 255
    return rgb, al


@lru_cache(maxsize=4)
def _petal_cloud(W, H):
    """花瓣轉場用的花瓣：(離風的前緣多遠（往左）, y, 長半徑, 角度, 轉速, 顏色編號)，唯讀快取。"""
    S = min(W, H)
    rng = np.random.default_rng(W * 17 + H * 3)
    n = int(np.clip(W * H / 1400, 80, 1000))
    off = np.minimum(rng.exponential(0.09, n), 0.5) * W - W * 0.07       # 大部分集中在前緣附近，一些跑在前面
    y = rng.uniform(-0.05, 1.05, n) * H
    r = S * (0.012 + rng.power(2, n) * 0.026)
    an = rng.uniform(0, 180, n)
    sp = rng.uniform(-1, 1, n) * 540
    col = rng.integers(0, 4, n)
    out = np.stack([off, y, r, an, sp, col], 1)
    out.setflags(write=False)
    return out


_PETAL_COLS = ((236, 160, 190), (250, 200, 216), (255, 226, 234), (226, 120, 160))   # BGR 也差不多是粉紅


@_t("花瓣飄過")
def _petal_blow(A, aA, B, aB, p, W, H):
    """一陣風把粉紅花瓣從左邊吹到右邊，花瓣最密的地方換成下一段（前緣有一點波浪），花瓣邊轉邊飄走。"""
    S = max(1, min(W, H))
    front = -0.25 * W + _ease(p) * 1.5 * W                               # 風的前緣
    yy = np.arange(H, dtype=np.float32)[:, None]
    xx = np.arange(W, dtype=np.float32)[None, :]
    edge = front + np.sin(yy / max(1, H) * 7.0 + p * 6) * S * 0.05
    soft = max(2.0, S * 0.06)
    m = np.clip((edge - xx) / soft + 0.5, 0, 1).astype(np.float32)
    rgb, al = _mix(A, aA, B, aB, m)
    rgb = np.ascontiguousarray(rgb)
    if S < 16 or p <= 0.0 or p >= 1.0:
        return rgb, al
    band = np.exp(-((xx - edge) / max(2.0, S * 0.09)) ** 2) * np.sin(np.pi * p) * 0.35   # 前緣淡淡的粉紅霧
    rgb = np.clip(rgb.astype(np.float32) * (1 - band[:, :, None]) + np.float32((248, 214, 226)) * band[:, :, None], 0, 255).astype(np.uint8)
    pc = _petal_cloud(W, H)
    fade = min(1.0, p / 0.08, (1 - p) / 0.15)
    shown = 0
    for off, y0, r, an, sp, ci in pc:
        x = front - off + np.sin(y0 * 0.02 + p * 8) * S * 0.02
        y = y0 + np.sin(off * 0.01 + p * 5) * S * 0.04 - p * S * 0.08
        if x < -r or x > W + r or y < -r or y > H + r:
            continue
        ax = (max(1, int(r)), max(1, int(r * 0.55)))
        col = _PETAL_COLS[int(ci)]
        cv2.ellipse(rgb, (int(x), int(y)), ax, float(an + sp * p), 0, 360, col, -1, cv2.LINE_AA)
        cv2.ellipse(rgb, (int(x - r * 0.2), int(y - r * 0.1)), (max(1, ax[0] // 2), max(1, ax[1] // 2)),
                    float(an + sp * p), 0, 360, (255, 238, 244), -1, cv2.LINE_AA)
        shown += 1
    if fade < 1.0 and shown:
        base, _ = _mix(A, aA, B, aB, m)
        rgb = cv2.addWeighted(rgb, fade, base, 1 - fade, 0)
    al = al.copy()
    return rgb, al



@lru_cache(maxsize=4)
def _bubble_set(W, H):
    """泡泡轉場的泡泡：(x, 出發時間 0~0.5, 最大半徑, 上升速度倍率, 左右晃的相位, 停下來的 y)，唯讀快取。"""
    S = min(W, H)
    rng = np.random.default_rng(W * 7 + H * 13)
    n = int(np.clip(W * H / (S * S) * 10, 10, 40))
    x = (np.arange(n) + rng.uniform(0.1, 0.9, n)) / n * W
    rng.shuffle(x)
    t0 = rng.uniform(0, 0.42, n)
    r = S * (0.12 + rng.power(1.5, n) * 0.16)
    sp = rng.uniform(0.8, 1.25, n)
    ph = rng.uniform(0, 6.28, n)
    yf = rng.uniform(0.02, 0.98, n) * H                                  # 停下來的高度（整個畫面都有）
    out = np.stack([x, t0, r, sp, ph, yf], 1)
    out.setflags(write=False)
    return out


@_t("泡泡升起")
def _bubble_rise(A, aA, B, aB, p, W, H):
    """一顆顆泡泡從下面冒上來、邊升邊變大，泡泡裡面是下一段，最後泡泡連成一片換過去；泡泡有亮亮的邊和反光點。"""
    S = max(1, min(W, H))
    m = np.zeros((H, W), np.float32)
    bb = _bubble_set(W, H)
    q = p
    circ = []
    for x0, t0, r, sp, ph, yf in bb:
        u = (q - t0) / 0.4                                              # 這顆泡泡走了多少
        if u <= 0:
            continue
        uu = min(1.0, u * sp)
        y = H + r - (H + r - yf) * (1 - (1 - uu) ** 2)                   # 浮上來、慢慢停在 yf
        grow = 1 + max(0.0, q - 0.62) * 6.0                              # 後半段泡泡越來越大、連在一起
        rr = r * (0.3 + 0.7 * min(1.0, u)) * grow
        x = x0 + np.sin(ph + u * 5) * S * 0.03
        circ.append((int(x), int(y), max(1, int(rr)), grow))
        cv2.circle(m, (int(x), int(y)), max(1, int(rr)), 1.0, -1, cv2.LINE_AA)
    if p > 0.85:
        m = np.maximum(m, np.float32((p - 0.85) / 0.15))
    rgb, al = _mix(A, aA, B, aB, m)
    rgb = np.ascontiguousarray(rgb)
    if S < 16 or p <= 0.0 or p >= 1.0:
        return rgb, al
    a_ = max(0.0, min(1.0, (0.72 - p) / 0.1 + 0.0, 1.0)) if p > 0.62 else 1.0
    if a_ <= 0:
        return rgb, al
    ov = rgb.copy()
    for x, y, rr, grow in circ:
        if rr < 3 or grow > 1.6:                                         # 太大（已經連成一片）就不畫邊
            continue
        cv2.circle(ov, (x, y), rr, (235, 245, 255), max(1, int(S * 0.006)), cv2.LINE_AA)
        cv2.ellipse(ov, (x, y), (int(rr * 0.78), int(rr * 0.78)), 0, 200, 250, (255, 255, 255), max(1, int(rr * 0.07)), cv2.LINE_AA)
        cv2.circle(ov, (int(x + rr * 0.4), int(y - rr * 0.45)), max(1, int(rr * 0.08)), (255, 255, 255), -1, cv2.LINE_AA)
    rgb = cv2.addWeighted(ov, 0.75 * a_, rgb, 1 - 0.75 * a_, 0)
    return rgb, al



@lru_cache(maxsize=4)
def _fold_back(w, H):
    """紙的背面：米白色、上面亮下面暗一點、淡淡的紙紋（唯讀快取）。"""
    rng = np.random.default_rng(w * 3 + H)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    base = np.float32((236, 232, 224)) * (1.04 - 0.1 * yy)
    tex = rng.normal(0, 3.0, (H, w, 1)).astype(np.float32)
    out = np.clip(base + tex, 0, 255).astype(np.uint8)
    out.setflags(write=False)
    return out


@_t("摺紙對摺")
def _paper_fold(A, aA, B, aB, p, W, H):
    """前一段像一張紙：右半邊往左摺過來（越摺越扁、越暗，翻過去看到米白紙背），後面墊著變暗的下一段；
    下一段從摺起來的樣子把右半邊攤開。"""
    if p < 0.5:
        X, aX, q = A, aA, _ease(p / 0.5)
    else:
        X, aX, q = B, aB, 1 - _ease((p - 0.5) / 0.5)
    if q <= 0.0:
        return X, aX
    hw = W // 2
    rw = W - hw
    k_ = 0.4 + 0.6 * _ease(p)                                           # 後面墊著變暗的下一段（越來越亮）
    rgb = np.clip(B.astype(np.float32) * k_, 0, 255).astype(np.uint8)
    al = aB.copy()
    rgb[:, :hw] = X[:, :hw]
    al[:, :hw] = aX[:, :hw]
    c = float(np.cos(np.pi * q))
    w = int(round(abs(c) * rw))
    if w >= 1:
        if c > 0:
            sq = cv2.resize(np.ascontiguousarray(X[:, hw:]), (w, H), interpolation=cv2.INTER_AREA)
            sa = cv2.resize(np.ascontiguousarray(aX[:, hw:]), (w, H), interpolation=cv2.INTER_AREA)
            sh = np.linspace(0.55 + 0.45 * c, 0.75 + 0.25 * c, w, dtype=np.float32)[None, :, None]
            rgb[:, hw:hw + w] = np.clip(sq.astype(np.float32) * sh, 0, 255).astype(np.uint8)
            al[:, hw:hw + w] = sa
        else:
            bk = _fold_back(w, H)
            sh = np.linspace(0.72 + 0.28 * abs(c), 0.6 + 0.4 * abs(c), w, dtype=np.float32)[None, :, None]
            rgb[:, hw - w:hw] = np.clip(bk.astype(np.float32) * sh, 0, 255).astype(np.uint8)
            al[:, hw - w:hw] = 255
    if hw >= 8:                                                          # 摺線上淡淡的陰影
        k = max(2, int(min(W, H) * 0.02))
        d = np.linspace(0.8, 1.0, k, dtype=np.float32)[None, :, None]
        x0 = max(0, hw - k)
        seg = rgb[:, x0:hw].astype(np.float32)
        rgb[:, x0:hw] = np.clip(seg * d[:, -seg.shape[1]:], 0, 255).astype(np.uint8)
    return rgb, al


@lru_cache(maxsize=4)
def _steam_field(W, H):
    """熱氣轉場用：直的長條霧（0~1，往上拉長的雜訊），高度兩倍好往上捲（快取、唯讀）。"""
    rng = np.random.default_rng(78)
    H2 = H * 2
    f = np.zeros((H2, W), np.float32)
    amp = 1.0
    for cx, cy in ((5, 3), (10, 5), (20, 9), (40, 16)):
        g = rng.random((cy + 2, cx + 2)).astype(np.float32)
        f += cv2.resize(g, (W, H2), interpolation=cv2.INTER_CUBIC) * amp
        amp *= 0.5
    f = (f - f.min()) / max(1e-6, f.max() - f.min())
    f.setflags(write=False)
    return f


@_t("熱氣蒸散")
def _steam_rise(A, aA, B, aB, p, W, H):
    """像熱可可的熱氣：畫面先像熱空氣一樣波動扭曲，暖白色的蒸氣從下面往上冒、蓋住中間，散開時露出下一段（下一段的波動慢慢停）。"""
    s = float(np.sin(np.pi * p))
    S = max(1, min(W, H))
    gx, gy = _grid(H, W)
    amp = S * 0.018 * s
    dx = np.sin(gy * 26 + p * 14) * amp + np.sin(gy * 9 - p * 6) * amp * 0.5
    dy = np.sin(gx * 18 + p * 10) * amp * 0.35
    mx = (gx * max(1, W - 1) + dx).astype(np.float32)
    my = (gy * max(1, H - 1) + dy).astype(np.float32)
    m = np.full((H, W), _ease((p - 0.4) / 0.2), np.float32)
    rgb, al = _mix(A, aA, B, aB, m)
    r = cv2.remap(rgb, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    ra = cv2.remap(al, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    f = _steam_field(W, H)
    off = int(min(1.0, p) * H)                                           # 蒸氣往上捲
    fv = f[H - off: 2 * H - off]
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    rise = np.clip((yy - (1 - p * 1.6)) / 0.5, 0, 1)                     # 從下面冒上來
    cov = np.clip((s * 1.15 * (0.5 + 0.5 * rise) - (1 - fv)) / 0.65, 0, 1) * 0.88
    k = int(S * 0.03 * s) | 1                                           # 霧裡面的畫面也變朦朧
    if k >= 3:
        r = cv2.blur(r, (k, k))
    c3 = cov[:, :, None]
    out = r.astype(np.float32) * (1 - c3) + np.float32((255, 246, 234)) * c3
    al2 = np.maximum(ra.astype(np.float32), cov * 255)
    return np.clip(out, 0, 255).astype(np.uint8), al2.astype(np.uint8)


@lru_cache(maxsize=8)
def _drip_front(W, H):
    """每一欄往下滴的落後量（0~1，越小滴越快）：幾條細細的長滴＋波浪邊，固定亂數，快取。"""
    rng = np.random.default_rng(380)
    xx = np.linspace(0, 1, max(1, W), dtype=np.float32)
    base = 0.55 + 0.12 * np.sin(xx * 9.0 + 1.3) + 0.08 * np.sin(xx * 23.0 + 0.4)
    asp = max(1.0, W / max(1, H))
    red = np.zeros_like(xx)
    for _ in range(int(8 * asp) + 3):                                    # 一條一條滴下來的奶油（直直的、尾端圓圓的）
        c = rng.uniform(0, 1)
        w = rng.uniform(0.012, 0.026) / asp
        dep = rng.uniform(0.22, 0.45)
        u = np.clip((xx - c) / w, -1, 1)
        tip = w * W / max(1.0, 0.75 * H)                                 # 圓頭的高度（跟寬度一樣，畫出來是半圓）
        r_ = np.where(np.abs(xx - c) < w, dep - tip * (1 - np.sqrt(1 - u * u)), 0)
        r_ = np.maximum(r_, dep * 0.35 * np.exp(-((xx - c) / (w * 2.5)) ** 2))   # 兩邊肩膀
        red = np.maximum(red, r_)
    return np.clip(base - red, 0, 1).astype(np.float32)


@_t("融化滴落")
def _melt_drip(A, aA, B, aB, p, W, H):
    """像冰淇淋融化：下一段從上面一條一條往下滴、流下來蓋住畫面，邊緣有一圈亮亮的奶油光澤、前一段也跟著往下滑一點。"""
    S = max(1, min(W, H))
    q = _ease(p)
    lag = _drip_front(W, H)
    front = (q * 1.75 - lag * 0.75) * H                                  # 每一欄滴到哪裡（像素）
    yy = np.arange(H, dtype=np.float32)[:, None]
    soft = max(1.0, S * 0.006)
    m = np.clip((front[None, :] - yy) / soft + 0.5, 0, 1).astype(np.float32)
    if q >= 1:
        m[:] = 1
    sh = int(H * 0.06 * q)                                               # 前一段往下滑一點
    if sh > 0:
        A = np.concatenate([np.repeat(A[:1], sh, axis=0), A[:H - sh]], axis=0) if sh < H else A
        aA = np.concatenate([np.repeat(aA[:1], sh, axis=0), aA[:H - sh]], axis=0) if sh < H else aA
    rgb, al = _mix(A, aA, B, aB, m)
    band = np.clip(1 - np.abs(front[None, :] - yy - S * 0.012) / max(1.0, S * 0.014), 0, 1) * (1 - q) ** 0.5
    if band.max() > 0:
        out = rgb.astype(np.float32) + band[:, :, None] * 70
        rgb = np.clip(out, 0, 255).astype(np.uint8)
    return rgb, al


@lru_cache(maxsize=8)
def _beam_angle(W, H):
    """每個像素對「畫面左邊外面的燈」的角度，換成 0（最上面）~1（最下面），快取。"""
    px, py = -0.18 * W, 0.42 * H
    yy, xx = np.mgrid[0:max(1, H), 0:max(1, W)].astype(np.float32)
    th = np.arctan2(yy - py, xx - px)
    lo, hi = float(th.min()), float(th.max())
    return ((th - lo) / max(1e-6, hi - lo)).astype(np.float32)


@_t("燈塔光掃")
def _beam_sweep(A, aA, B, aB, p, W, H):
    """像燈塔的光：一道暖黃色的光從左邊外面的燈射出來、由上往下掃過去，光掃過的地方變成下一段，光的中間最亮。"""
    q = _ease(p)
    th = _beam_angle(W, H)
    a = -0.15 + q * 1.3                                                  # 光的中心角度
    m = np.clip((a - th) / 0.06 + 0.5, 0, 1).astype(np.float32)
    if q >= 1:
        m[:] = 1
    rgb, al = _mix(A, aA, B, aB, m)
    xx = np.linspace(0, 1, max(1, W), dtype=np.float32)[None, :]
    glow = np.exp(-((th - a) / 0.09) ** 2) * (0.55 + 0.45 * (1 - xx)) * math.sin(math.pi * min(1.0, max(0.0, p)))
    if glow.max() > 0.01:
        out = rgb.astype(np.float32) + glow[:, :, None] * np.float32((150, 120, 60))
        rgb = np.clip(out, 0, 255).astype(np.uint8)
    return rgb, al


_CONF_COLS = np.float32([(255, 80, 110), (255, 200, 60), (80, 200, 255), (120, 230, 140), (200, 120, 255), (255, 255, 255),
                         (255, 150, 60), (255, 120, 200)])


@lru_cache(maxsize=4)
def _confetti_set(W, H):
    """彩紙：(哪一邊 ±1, 出發時間, vx, vy, 大小, 轉速, 翻面速度, 相位, 顏色編號)，兩邊下角各一半，唯讀快取。"""
    S = min(W, H)
    rng = np.random.default_rng(W * 11 + H * 5)
    n = int(np.clip(W * H / (S * S) * 260, 200, 700))
    side = np.where(np.arange(n) % 2 == 0, -1.0, 1.0)
    t0 = rng.uniform(0.0, 0.22, n)
    vx = rng.uniform(0.4, 3.4, n) * W                   # 飛到 10%~85% 寬的地方
    vy = -rng.uniform(3.3, 6.2, n) * H                  # 最高到畫面一半～最上面
    sz = S * rng.uniform(0.018, 0.04, n)
    rot = rng.uniform(-14, 14, n)
    flip = rng.uniform(6, 16, n)
    ph = rng.uniform(0, 6.28, n)
    col = rng.integers(0, len(_CONF_COLS), n).astype(np.float64)
    out = np.stack([side, t0, vx, vy, sz, rot, flip, ph, col], 1)
    out.setflags(write=False)
    return out


@_t("彩紙噴發")
def _confetti_burst(A, aA, B, aB, p, W, H):
    """兩邊下角的彩紙砲「砰」一聲噴出滿滿的彩紙（會翻面、轉圈、受重力和空氣阻力慢慢飄下來），
    彩紙最多的時候換成下一段，再一片片落下去露出畫面。"""
    m = _ease(max(0.0, min(1.0, (p - 0.38) / 0.24)))
    rgb, al = _mix(A, aA, B, aB, np.full((H, W), m, np.float32))
    rgb = np.ascontiguousarray(rgb)
    S = min(W, H)
    if S < 16 or p <= 0.0 or p >= 1.0:
        return rgb, al
    k, g = 4.0, 3.6 * H                                  # 空氣阻力、重力（往下）
    shrink = 1 - _ease(max(0.0, min(1.0, (p - 0.72) / 0.28)))    # 最後一段彩紙變小消失
    for side, t0, vx, vy, sz, rot, flip, ph, ci in _confetti_set(W, H):
        tau = (p - t0) * 1.5
        if tau <= 0:
            continue
        e = (1 - math.exp(-k * tau)) / k
        x = (0.0 if side < 0 else W) - side * vx * e
        y = H + (g / k) * tau + (vy - g / k) * e
        sz = sz * shrink
        if sz < 1:
            continue
        if y > H + sz * 2 or x < -sz * 2 or x > W + sz * 2:
            continue
        x += math.sin(ph + tau * 7) * sz * 1.5 * min(1.0, tau * 3)
        a = ph + rot * tau
        fw = abs(math.cos(ph * 2 + flip * tau))                    # 翻面時看起來變窄
        hw, hh = sz * 0.5 * max(0.12, fw), sz * 0.28
        ca, sa = math.cos(a), math.sin(a)
        pts = np.array([[x + ca * dx - sa * dy, y + sa * dx + ca * dy] for dx, dy in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))],
                       np.int32)
        c = _CONF_COLS[int(ci)] * (0.7 + 0.3 * fw)
        cv2.fillConvexPoly(rgb, pts, tuple(float(v) for v in c), cv2.LINE_AA)
    return rgb, al



_BOKEH_COLS = np.float32([(255, 214, 150), (255, 190, 120), (255, 240, 210), (255, 170, 190), (200, 220, 255), (255, 226, 120)])


@lru_cache(maxsize=4)
def _bokeh_set(W, H):
    """散景光斑：(x, y, 半徑, 出現時間, 顏色編號, 飄的方向)，位置是 0~1 比例，唯讀快取。"""
    S = min(W, H)
    rng = np.random.default_rng(W * 7 + H * 13)
    n = int(np.clip(W * H / (S * S) * 34, 30, 90))
    out = np.stack([rng.uniform(-0.05, 1.05, n), rng.uniform(-0.05, 1.05, n), rng.uniform(0.04, 0.13, n) * S,
                    rng.uniform(0.0, 0.3, n), rng.integers(0, len(_BOKEH_COLS), n).astype(np.float64),
                    rng.uniform(-1, 1, n)], 1)
    out.setflags(write=False)
    return out


@_t("散景光斑")
def _bokeh_bloom(A, aA, B, aB, p, W, H):
    """像相機失焦的夜景光點：一顆顆圓圓的暖色光斑（邊緣亮一圈）慢慢浮出來、越來越多越亮，
    畫面同時變糊，最亮的時候換成下一段，光斑再一顆顆淡掉、畫面對焦回來。"""
    p = max(0.0, min(1.0, p))
    m = _ease(max(0.0, min(1.0, (p - 0.4) / 0.2)))
    rgb, al = _mix(A, aA, B, aB, np.full((H, W), m, np.float32))
    S = min(W, H)
    if S < 16 or p <= 0.0 or p >= 1.0:
        return rgb, al
    env = math.sin(math.pi * p)                                       # 中間最亮、最糊
    sig = S * 0.012 * env
    if sig >= 0.6:
        rgb = _acc.GaussianBlur(rgb, (0, 0), sig)
    k = 4 if S >= 200 else 2                                          # 光斑在小畫面上畫，再放大（很快）
    w2, h2 = max(4, W // k), max(4, H // k)
    lay = np.zeros((h2, w2, 3), np.float32)
    for x, y, r, t0, ci, dr in _bokeh_set(W, H):
        u = (p - t0) / 0.45 if p < 0.5 else (1 - p - t0 * 0.6) / 0.45     # 出現、消失時間每顆不一樣
        u = max(0.0, min(1.0, u))
        if u <= 0.04:
            continue
        a = 0.35 + 0.6 * _ease(u)
        cx = (x + dr * 0.04 * p) * w2
        cy = (y - 0.05 * p) * h2
        rr = max(1, int(r / k * (0.7 + 0.3 * _ease(u))))
        col = tuple(float(v) * a for v in _BOKEH_COLS[int(ci)])
        cv2.circle(lay, (int(cx), int(cy)), rr, (col[0] * 0.7, col[1] * 0.7, col[2] * 0.7), -1, cv2.LINE_AA)
        cv2.circle(lay, (int(cx), int(cy)), rr, col, max(1, rr // 7), cv2.LINE_AA)        # 邊緣亮一圈
    lay = cv2.GaussianBlur(lay, (0, 0), max(0.6, S * 0.0025 / k))
    lay = cv2.resize(lay, (W, H), interpolation=cv2.INTER_LINEAR) * (env / 255.0)
    out = 255.0 - (255.0 - rgb.astype(np.float32)) * (1.0 - lay)       # 濾色：亮的地方不會整片白掉
    return np.clip(out, 0, 255).astype(np.uint8), al


@lru_cache(maxsize=4)
def _meteor_field(W, H):
    """流星劃過：小畫面（1/4）上的對角座標 d（0~1，左上到右下）與閃爍星點，唯讀快取。"""
    k = 4 if min(W, H) >= 200 else 1
    w2, h2 = max(4, W // k), max(4, H // k)
    yy, xx = np.mgrid[0:h2, 0:w2].astype(np.float32)
    d = (xx / max(1, w2 - 1) + yy / max(1, h2 - 1)) * 0.5
    rng = np.random.default_rng(W * 11 + H * 5)
    n = 40
    st = np.stack([rng.uniform(0, 1, n), rng.uniform(-0.06, 0.06, n), rng.uniform(0.4, 1.0, n), rng.uniform(0, 6.28, n)], 1)
    d.setflags(write=False)
    st.setflags(write=False)
    return k, d, st


@_t("流星劃過")
def _meteor_sweep(A, aA, B, aB, p, W, H):
    """一顆流星從左上角劃到右下角：亮亮的星頭拖著長尾巴、旁邊撒小星光，
    流星劃過的地方（斜斜一條柔和的光邊）後面就變成下一段。"""
    p = max(0.0, min(1.0, p))
    f = -0.12 + 1.24 * _ease(p)                                         # 光邊位置（對角座標）
    S = min(W, H)
    if S < 16:
        return _mix(A, aA, B, aB, np.full((H, W), 1.0 if p >= 0.5 else 0.0, np.float32))
    k, d, stars = _meteor_field(W, H)
    h2, w2 = d.shape
    m2 = np.clip((f - d) / 0.06 + 0.5, 0, 1)                          # 光邊後面 = 下一段
    m = cv2.resize(m2, (W, H), interpolation=cv2.INTER_LINEAR)
    rgb, al = _mix(A, aA, B, aB, m)
    env = math.sin(math.pi * p)
    if env < 0.01:
        return rgb, al
    lay = np.zeros((h2, w2, 3), np.float32)
    band = np.exp(-((d - f) / 0.018) ** 2) * 0.55 * env                 # 斜斜的光邊
    lay += band[:, :, None] * np.float32([255, 236, 200])
    hx, hy = f * (w2 - 1), f * (h2 - 1)                                 # 星頭在對角線上
    L = 0.28                                                            # 尾巴長度
    for i in range(12, 0, -1):
        u = i / 12
        tx, ty = (f - L * u) * (w2 - 1), (f - L * u) * (h2 - 1)
        a = (1 - u) ** 1.5 * env
        cv2.line(lay, (int(hx), int(hy)), (int(tx), int(ty)), (255 * a, 240 * a, 215 * a),
                 max(1, int(S / k * 0.02 * (1 - u * 0.8))), cv2.LINE_AA)
    r = max(2, int(S / k * 0.03))
    cv2.circle(lay, (int(hx), int(hy)), r * 3, (90 * env, 80 * env, 60 * env), -1, cv2.LINE_AA)
    cv2.circle(lay, (int(hx), int(hy)), r, (255 * env, 252 * env, 240 * env), -1, cv2.LINE_AA)
    for sd, off, sz, ph in stars:                                       # 尾巴旁邊的小星光，一閃一閃
        if not (f - L * 1.3) < sd < f:
            continue
        tw = 0.5 + 0.5 * math.sin(ph + p * 40)
        a = env * tw * (1 - (f - sd) / (L * 1.3))
        sx, sy = (sd + off) * (w2 - 1), (sd - off) * (h2 - 1)
        rr = max(1, int(S / k * 0.008 * sz))
        c = (255 * a, 235 * a, 190 * a)
        cv2.line(lay, (int(sx - rr * 2), int(sy)), (int(sx + rr * 2), int(sy)), c, 1, cv2.LINE_AA)
        cv2.line(lay, (int(sx), int(sy - rr * 2)), (int(sx), int(sy + rr * 2)), c, 1, cv2.LINE_AA)
        cv2.circle(lay, (int(sx), int(sy)), rr, c, -1, cv2.LINE_AA)
    lay = cv2.GaussianBlur(lay, (0, 0), max(0.6, S * 0.003 / k))
    lay = np.clip(cv2.resize(lay, (W, H), interpolation=cv2.INTER_LINEAR) / 255.0, 0, 1)
    out = 255.0 - (255.0 - rgb.astype(np.float32)) * (1.0 - lay)       # 濾色疊上
    return np.clip(out, 0, 255).astype(np.uint8), al
