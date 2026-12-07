"""轉場再加（v3.10）：剪映、CapCut 最近流行的 6 種。

拉伸過渡、模糊上滑、模糊左滑、色塊掃過、霓虹掃光、縮小卡片。全部程式即時算（跟其他轉場一樣接在 fx.transition）。
"""
from __future__ import annotations

import cv2
import numpy as np

from . import accel as _acc
from .fx2 import _ease, _grid, _mix, _over

TRANSITIONS4 = ["拉伸過渡", "模糊上滑", "模糊左滑", "色塊掃過", "霓虹掃光", "縮小卡片",
                "對焦切換", "快門開合", "新聞擦過", "卡片輪播"]     # v3.12 +4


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
