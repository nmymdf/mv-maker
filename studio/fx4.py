"""轉場再加（v3.10）：剪映、CapCut 最近流行的 6 種。

拉伸過渡、模糊上滑、模糊左滑、色塊掃過、霓虹掃光、縮小卡片。全部程式即時算（跟其他轉場一樣接在 fx.transition）。
"""
from __future__ import annotations

import cv2
import numpy as np

from . import accel as _acc
from .fx2 import _ease, _grid, _mix, _over

TRANSITIONS4 = ["拉伸過渡", "模糊上滑", "模糊左滑", "色塊掃過", "霓虹掃光", "縮小卡片"]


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
    k = int(k)
    if k < 3:
        return img
    ker = np.zeros((k, k), np.float32)
    if horiz:
        ker[k // 2, :] = 1.0 / k
    else:
        ker[:, k // 2] = 1.0 / k
    return cv2.filter2D(img, -1, ker)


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
