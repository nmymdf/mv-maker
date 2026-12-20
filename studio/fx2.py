"""更多轉場、特效、濾鏡（v0.4）。fx.py 會先問這裡有沒有這個名稱。"""
from __future__ import annotations

import math
from functools import lru_cache

import cv2

from . import accel as _acc
import numpy as np


def _ease(p):
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)


@lru_cache(maxsize=16)
@lru_cache(maxsize=8)
def _grid(H, W):
    """0~1 的座標格（快取起來，每格不用重算；唯讀，免得被改到）"""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    xx, yy = xx / max(1, W - 1), yy / max(1, H - 1)
    xx.flags.writeable = False
    yy.flags.writeable = False
    return xx, yy


_NB: dict = {}


def noise_field(H, W, seed) -> np.ndarray:
    """快取的標準常態雜訊（顆粒感用）：同一張大雜訊每格換位置取，比每格重新產生快很多；同樣的 seed 結果一樣（多核心輸出一致）。"""
    bank = _NB.get((H, W))
    if bank is None:
        _NB.clear()
        bank = _NB[(H, W)] = np.random.default_rng(12345).standard_normal((H + 97, W + 89)).astype(np.float32)
    s = int(seed) * 2654435761 & 0xFFFFFFFF
    oy, ox = s % 97, (s >> 8) % 89
    return bank[oy:oy + H, ox:ox + W]


@lru_cache(maxsize=16)
def _noise(H, W, scale, seed):
    r = np.random.default_rng(seed)
    sm = r.random((max(2, H // scale), max(2, W // scale))).astype(np.float32)
    n = _acc.resize(sm, (W, H), interpolation=cv2.INTER_CUBIC)
    return (n - n.min()) / (n.max() - n.min() + 1e-6)


# ================================================================ 轉場
TRANSITIONS2 = ["3D方塊左轉", "3D方塊右轉", "3D方塊上翻", "翻牌", "翻頁", "萬花筒", "光暈過渡", "漏光過渡", "碎片飛散",
                "直向百葉窗", "棋盤格", "愛心展開", "星形展開", "時鐘擦除", "水波", "漩渦", "推擠縮放", "鏡頭甩動左",
                "鏡頭甩動上", "拉遠拉近", "光速線", "色彩扭曲", "RGB分離", "墨水暈開", "煙霧溶解", "條狀滑入",
                "方格擴散", "圓點轉場", "斜線條擦除", "四塊分割", "十字展開", "膠片燒毀", "亮度溶解", "窗簾拉開",
                "旋轉縮放", "晃動過渡", "閃黑", "模糊推移", "頁面滑出", "對角分割", "波浪擦除", "三角擦除"]


def transition2(name, rgbA, aA, rgbB, aB, p, W, H):
    """回傳 (rgb, alpha) 或 None（不是這裡的轉場）"""
    if name not in _T:
        return None
    return _T[name](rgbA, aA, rgbB, aB, p, W, H)


_T = {}


def _t(name):
    def deco(fn):
        _T[name] = fn
        return fn
    return deco


_MIXCAP = __import__("threading").local()     # v4.19：顯示卡轉場要「只拿遮罩」時打開（glcomp.mask_of）


def _mix(rgbA, aA, rgbB, aB, m):
    if getattr(_MIXCAP, "on", False):
        _MIXCAP.m = m
        return None
    m3 = m[:, :, None] if m.ndim == 2 else m
    rgb = (rgbA.astype(np.float32) * (1 - m3) + rgbB.astype(np.float32) * m3).astype(np.uint8)
    mm = m if m.ndim == 2 else m[:, :, 0]
    al = (aA.astype(np.float32) * (1 - mm) + aB.astype(np.float32) * mm).astype(np.uint8)
    return rgb, al


def _over(top_rgb, top_a, bot_rgb, bot_a):
    a = top_a.astype(np.float32)[:, :, None] / 255
    rgb = (bot_rgb.astype(np.float32) * (1 - a) + top_rgb.astype(np.float32) * a).astype(np.uint8)
    return rgb, np.maximum(top_a, bot_a)


def _persp(img, a, src_pts, W, H):
    dst = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    M = cv2.getPerspectiveTransform(dst, np.float32(src_pts))
    return (_acc.warpPerspective(img, M, (W, H), flags=cv2.INTER_LINEAR),
            _acc.warpPerspective(a, M, (W, H), flags=cv2.INTER_LINEAR))


def _shade(rgb, k):
    return (rgb.astype(np.float32) * k).astype(np.uint8)


def _cube(rgbA, aA, rgbB, aB, p, W, H, direction):
    e = _ease(p)
    ang = e * math.pi / 2
    if direction in ("left", "right"):
        sgn = 1 if direction == "left" else -1
        wa = W * math.cos(ang)
        wb = W * math.sin(ang)
        d = 0.12 * H * math.sin(ang * 2)
        if sgn > 0:
            pa = [[0, 0], [wa, d], [wa, H - d], [0, H]]
            pb = [[wa, d], [W, 0], [W, H], [wa, H - d]]
        else:
            pa = [[W - wa, d], [W, 0], [W, H], [W - wa, H - d]]
            pb = [[0, 0], [W - wa, d], [W - wa, H - d], [0, H]]
            pa, pb = pa, pb
    else:
        ha = H * math.cos(ang)
        d = 0.12 * W * math.sin(ang * 2)
        pa = [[0, 0], [W, 0], [W - d, ha], [d, ha]]
        pb = [[d, ha], [W - d, ha], [W, H], [0, H]]
        pa, pb = [[x, H - y] for x, y in [[0, H], [W, H], [W - d, H - ha], [d, H - ha]]], \
                 [[d, H - ha], [W - d, H - ha], [W, 0], [0, 0]]
        pa = [[0, H - ha + 0 * d], [W, H - ha], [W, H], [0, H]] if False else pa
    ra, a1 = _persp(rgbA, aA, pa if direction != "up" else [[d, 0], [W - d, 0], [W, H - ha] if False else [W, H], [0, H]], W, H) \
        if False else _persp(rgbA, aA, pa, W, H)
    rb, b1 = _persp(rgbB, aB, pb, W, H)
    ra = _shade(ra, 1 - 0.5 * e)
    rb = _shade(rb, 0.5 + 0.5 * e)
    bg = np.zeros_like(rgbA)
    rgb, al = _over(ra, a1, bg, np.zeros_like(aA))
    rgb, al = _over(rb, b1, rgb, al)
    return rgb, np.maximum(al, (np.maximum(aA, aB) * 0).astype(np.uint8))


@_t("3D方塊左轉")
def _cl(A, aA, B, aB, p, W, H):
    return _cube(A, aA, B, aB, p, W, H, "left")


@_t("3D方塊右轉")
def _cr(A, aA, B, aB, p, W, H):
    return _cube(A, aA, B, aB, p, W, H, "right")


@_t("3D方塊上翻")
def _cu(A, aA, B, aB, p, W, H):
    e = _ease(p)
    ang = e * math.pi / 2
    hb = H * math.sin(ang)
    d = 0.12 * W * math.sin(ang * 2)
    pa = [[d, hb], [W - d, hb], [W, H], [0, H]]
    pb = [[0, 0], [W, 0], [W - d, hb], [d, hb]]
    ra, a1 = _persp(A, aA, pa, W, H)
    rb, b1 = _persp(B, aB, pb, W, H)
    rgb, al = _over(_shade(ra, 1 - 0.5 * e), a1, np.zeros_like(A), np.zeros_like(aA))
    return _over(_shade(rb, 0.5 + 0.5 * e), b1, rgb, al)


@_t("翻牌")
def _flip(A, aA, B, aB, p, W, H):
    e = _ease(p)
    if e < 0.5:
        k = 1 - e * 2
        img, a = A, aA
    else:
        k = (e - 0.5) * 2
        img, a = B, aB
    w = max(1, int(W * k))
    d = 0.08 * H * (1 - k)
    pts = [[(W - w) / 2, d], [(W + w) / 2, -d * 0], [(W + w) / 2, H], [(W - w) / 2, H - d]]
    r, al = _persp(img, a, pts, W, H)
    return r, al


@_t("翻頁")
def _page(A, aA, B, aB, p, W, H):
    e = _ease(p)
    x = W * (1 - e)
    pts = [[0, 0], [x, 0 + 0.05 * H * e], [x, H - 0.05 * H * e], [0, H]]
    ra, a1 = _persp(A, aA, pts, W, H)
    xx, _ = _grid(H, W)
    sh = np.clip(1 - np.abs(xx * W - x) / (W * 0.08), 0, 1) * 0.5
    base = (B.astype(np.float32) * (1 - sh[..., None])).astype(np.uint8)
    return _over(_shade(ra, 1 - 0.3 * e), a1, base, aB)


@_t("萬花筒")
def _kal(A, aA, B, aB, p, W, H):
    k = 1 - abs(p - 0.5) * 2
    rgb, al = _mix(A, aA, B, aB, np.full((H, W), _ease(p), np.float32))
    if k <= 0.02:
        return rgb, al
    xx, yy = _grid(H, W)
    cx, cy = xx - 0.5, (yy - 0.5) * H / W
    r = np.hypot(cx, cy)
    th = np.arctan2(cy, cx) + k * 2.0
    seg = math.pi / 3
    th = np.abs((th % (2 * seg)) - seg)
    mx = (0.5 + r * np.cos(th)) * (W - 1)
    my = (0.5 + r * np.sin(th) * W / H) * (H - 1)
    kal = _acc.remap(rgb, mx.astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return cv2.addWeighted(kal, k, rgb, 1 - k, 0), al


@_t("光暈過渡")
def _bloom(A, aA, B, aB, p, W, H):
    rgb, al = _mix(A, aA, B, aB, np.full((H, W), _ease(p), np.float32))
    k = 1 - abs(p - 0.5) * 2
    if k > 0.02:
        bl = _acc.big_blur(rgb, max(1, W / 30 * k))
        rgb = cv2.addWeighted(rgb, 1, bl, 1.2 * k, 30 * k)
    return rgb, al


@_t("漏光過渡")
def _leakt(A, aA, B, aB, p, W, H):
    rgb, al = _mix(A, aA, B, aB, np.full((H, W), _ease(p), np.float32))
    k = 1 - abs(p - 0.5) * 2
    xx, yy = _grid(H, W)
    cx = -0.3 + 1.6 * p
    g = np.exp(-(((xx - cx) * 1.2) ** 2 + ((yy - 0.4) * 1.6) ** 2) / 0.15) * k
    leak = np.dstack([255 * g, 150 * g, 50 * g])
    return np.clip(rgb.astype(np.float32) + leak * 1.4, 0, 255).astype(np.uint8), al


@_t("碎片飛散")
def _shatter(A, aA, B, aB, p, W, H):
    e = _ease(p)
    out = B.copy()
    al = aB.copy()
    n = 8
    bw, bh = W // n + 1, H // (n * H // W + 1) + 1
    rng = np.random.default_rng(5)
    rows = (H + bh - 1) // bh
    for j in range(rows):
        for i in range(n):
            x0, y0 = i * bw, j * bh
            if x0 >= W or y0 >= H:
                continue
            blk = A[y0:y0 + bh, x0:x0 + bw]
            ba = aA[y0:y0 + bh, x0:x0 + bw]
            vx, vy = (rng.random() - 0.5) * 2, 0.5 + rng.random()
            dx, dy = int(vx * W * 0.6 * e ** 1.5), int(vy * H * e ** 2)
            alpha = max(0.0, 1 - e * 1.3)
            if alpha <= 0:
                continue
            X, Y = x0 + dx, y0 + dy
            if X >= W or Y >= H or X + blk.shape[1] <= 0 or Y + blk.shape[0] <= 0:
                continue
            sx0, sy0 = max(0, -X), max(0, -Y)
            ex, ey = min(blk.shape[1], W - X), min(blk.shape[0], H - Y)
            sub = blk[sy0:ey, sx0:ex].astype(np.float32)
            sa = (ba[sy0:ey, sx0:ex].astype(np.float32) / 255 * alpha)[..., None]
            dst = out[Y + sy0:Y + ey, X + sx0:X + ex].astype(np.float32)
            out[Y + sy0:Y + ey, X + sx0:X + ex] = (dst * (1 - sa) + sub * sa).astype(np.uint8)
            al[Y + sy0:Y + ey, X + sx0:X + ex] = np.maximum(al[Y + sy0:Y + ey, X + sx0:X + ex], (sa[..., 0] * 255).astype(np.uint8))
    return out, al


@_t("直向百葉窗")
def _vblind(A, aA, B, aB, p, W, H):
    n = 10
    xx = (np.arange(W, dtype=np.float32) % (W / n)) / (W / n)
    m = np.clip((_ease(p) * 1.05 - xx) / 0.05, 0, 1)[None, :] * np.ones((H, 1), np.float32)
    return _mix(A, aA, B, aB, m)


@_t("棋盤格")
def _checker(A, aA, B, aB, p, W, H):
    n = 8
    s = W / n
    xx, yy = np.meshgrid(np.arange(W), np.arange(H))
    cell = ((xx // s).astype(int) + (yy // s).astype(int)) % 2
    e = _ease(p)
    m = np.where(cell == 0, np.clip(e * 2, 0, 1), np.clip(e * 2 - 1, 0, 1)).astype(np.float32)
    return _mix(A, aA, B, aB, m)


def _shape_mask(kind, H, W, r):
    m = np.zeros((H, W), np.uint8)
    cx, cy = W / 2, H / 2
    R = r * math.hypot(cx, cy) * 1.5
    if R < 1:
        return m.astype(np.float32)
    if kind == "heart":
        pts = []
        for k in range(80):
            u = k / 80 * 2 * math.pi
            x = 16 * math.sin(u) ** 3
            y = -(13 * math.cos(u) - 5 * math.cos(2 * u) - 2 * math.cos(3 * u) - math.cos(4 * u))
            pts.append((cx + x * R / 16, cy + y * R / 16))
    else:
        pts = [(cx + math.cos(-math.pi / 2 + k * math.pi / 5) * (R if k % 2 == 0 else R * 0.45),
                cy + math.sin(-math.pi / 2 + k * math.pi / 5) * (R if k % 2 == 0 else R * 0.45)) for k in range(10)]
    cv2.fillPoly(m, [np.array(pts, np.int32)], 255, cv2.LINE_AA)
    return _acc.GaussianBlur(m, (0, 0), 2).astype(np.float32) / 255


@_t("愛心展開")
def _heartt(A, aA, B, aB, p, W, H):
    return _mix(A, aA, B, aB, _shape_mask("heart", H, W, _ease(p)))


@_t("星形展開")
def _start(A, aA, B, aB, p, W, H):
    return _mix(A, aA, B, aB, _shape_mask("star", H, W, _ease(p) * 1.2))


@_t("時鐘擦除")
def _clock(A, aA, B, aB, p, W, H):
    xx, yy = _grid(H, W)
    ang = (np.arctan2((yy - 0.5) * H, (xx - 0.5) * W) + math.pi / 2) % (2 * math.pi) / (2 * math.pi)
    m = np.clip((_ease(p) * 1.02 - ang) / 0.02, 0, 1)
    return _mix(A, aA, B, aB, m)


@_t("水波")
def _ripple(A, aA, B, aB, p, W, H):
    rgb, al = _mix(A, aA, B, aB, np.full((H, W), _ease(p), np.float32))
    k = 1 - abs(p - 0.5) * 2
    xx, yy = _grid(H, W)
    r = np.hypot((xx - 0.5) * W, (yy - 0.5) * H)
    off = np.sin(r / (W * 0.02) - p * 30) * W * 0.012 * k
    mx = (xx * (W - 1) + off * (xx - 0.5)).astype(np.float32)
    my = (yy * (H - 1) + off * (yy - 0.5)).astype(np.float32)
    return _acc.remap(rgb, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT), al


@_t("漩渦")
def _swirl(A, aA, B, aB, p, W, H):
    rgb, al = _mix(A, aA, B, aB, np.full((H, W), _ease(p), np.float32))
    k = 1 - abs(p - 0.5) * 2
    xx, yy = _grid(H, W)
    cx, cy = (xx - 0.5) * W, (yy - 0.5) * H
    r = np.hypot(cx, cy)
    R = math.hypot(W, H) / 2
    th = np.arctan2(cy, cx) + k * 4 * np.clip(1 - r / R, 0, 1) ** 2
    mx = (W / 2 + r * np.cos(th)).astype(np.float32)
    my = (H / 2 + r * np.sin(th)).astype(np.float32)
    return _acc.remap(rgb, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT), al


def _zoom(img, a, z, W, H, ang=0.0, dx=0.0, dy=0.0):
    M = cv2.getRotationMatrix2D((W / 2, H / 2), ang, z)
    M[0, 2] += dx
    M[1, 2] += dy
    return (_acc.warpAffine(img, M, (W, H), borderMode=cv2.BORDER_REFLECT),
            _acc.warpAffine(a, M, (W, H), borderMode=cv2.BORDER_REFLECT))


@_t("推擠縮放")
def _pushzoom(A, aA, B, aB, p, W, H):
    e = _ease(p)
    ra, a1 = _zoom(A, aA, 1 + 0.6 * e, W, H)
    rb, b1 = _zoom(B, aB, 0.4 + 0.6 * e, W, H)
    return _mix(ra, a1, rb, b1, np.full((H, W), e, np.float32))


def _whip(A, aA, B, aB, p, W, H, vertical):
    e = _ease(p)
    rgb, al = (A, aA) if e < 0.5 else (B, aB)
    shift = (e if e < 0.5 else e - 1) * (H if vertical else W) * 0.6
    M = np.float32([[1, 0, 0 if vertical else -shift], [0, 1, -shift if vertical else 0]])
    r = _acc.warpAffine(rgb, M, (W, H), borderMode=cv2.BORDER_REFLECT)
    k = int(max(1, (1 - abs(p - 0.5) * 2) * (W if not vertical else H) * 0.08))
    ker = np.zeros((1, k), np.float32) if not vertical else np.zeros((k, 1), np.float32)
    ker[:] = 1.0 / k
    return cv2.filter2D(r, -1, ker), al


@_t("鏡頭甩動左")
def _whl(A, aA, B, aB, p, W, H):
    return _whip(A, aA, B, aB, p, W, H, False)


@_t("鏡頭甩動上")
def _whu(A, aA, B, aB, p, W, H):
    return _whip(A, aA, B, aB, p, W, H, True)


@_t("拉遠拉近")
def _zoomoutin(A, aA, B, aB, p, W, H):
    e = _ease(p)
    if e < 0.5:
        r, a = _zoom(A, aA, 1 - 0.5 * e * 2 * 0.6, W, H)
    else:
        r, a = _zoom(B, aB, 0.7 + 0.3 * (e - 0.5) * 2, W, H)
    return r, a


@_t("光速線")
def _rays(A, aA, B, aB, p, W, H):
    e = _ease(p)
    rgb, al = _mix(A, aA, B, aB, np.full((H, W), e, np.float32))
    k = 1 - abs(p - 0.5) * 2
    if k < 0.05:
        return rgb, al
    out = rgb.astype(np.float32)
    acc = np.zeros_like(out)
    for i in range(1, 7):
        z = 1 + 0.03 * i * k
        r, _ = _zoom(rgb, al, z, W, H)
        acc += r
    out = out * (1 - k) + acc / 6 * k
    return np.clip(out + 40 * k, 0, 255).astype(np.uint8), al


@_t("色彩扭曲")
def _hue(A, aA, B, aB, p, W, H):
    rgb, al = _mix(A, aA, B, aB, np.full((H, W), _ease(p), np.float32))
    k = 1 - abs(p - 0.5) * 2
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    hsv[:, :, 0] = ((hsv[:, :, 0].astype(int) + int(90 * k)) % 180).astype(np.uint8)
    hsv[:, :, 1] = np.clip(hsv[:, :, 1].astype(np.float32) * (1 + k), 0, 255).astype(np.uint8)
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB), al


@_t("RGB分離")
def _rgbsplit(A, aA, B, aB, p, W, H):
    rgb, al = _mix(A, aA, B, aB, np.full((H, W), float(p > 0.5), np.float32))
    k = 1 - abs(p - 0.5) * 2
    sh = int(W * 0.04 * k)
    out = rgb.copy()
    out[:, :, 0] = np.roll(rgb[:, :, 0], sh, axis=1)
    out[:, :, 2] = np.roll(rgb[:, :, 2], -sh, axis=1)
    out[:, :, 1] = np.roll(rgb[:, :, 1], sh // 2, axis=0)
    return out, al


@_t("墨水暈開")
def _ink(A, aA, B, aB, p, W, H):
    n = _noise(H, W, 24, 31) * 0.6 + _noise(H, W, 6, 32) * 0.4
    xx, yy = _grid(H, W)
    d = np.hypot(xx - 0.5, (yy - 0.5) * H / W) * 1.3
    f = d * 0.6 + n * 0.4
    e = _ease(p)
    return _mix(A, aA, B, aB, np.clip((e * 1.1 - f) / 0.05, 0, 1))


@_t("煙霧溶解")
def _smoke(A, aA, B, aB, p, W, H):
    n = _noise(H, W, 40, 41) * 0.7 + _noise(H, W, 10, 42) * 0.3
    e = _ease(p)
    return _mix(A, aA, B, aB, np.clip((e * 1.2 - n) / 0.2, 0, 1))


@_t("條狀滑入")
def _stripes(A, aA, B, aB, p, W, H):
    n = 8
    out, al = A.copy(), aA.copy()
    bh = H // n + 1
    for i in range(n):
        y0, y1 = i * bh, min(H, (i + 1) * bh)
        e = _ease(p * 1.4 - i * 0.05)
        dx = int((1 - e) * W * (1 if i % 2 else -1))
        rb = np.roll(B[y0:y1], dx, axis=1)
        ab = np.roll(aB[y0:y1], dx, axis=1)
        if dx > 0:
            ab[:, :dx] = 0
        elif dx < 0:
            ab[:, dx:] = 0
        r, a = _over(rb, ab, out[y0:y1], al[y0:y1])
        out[y0:y1], al[y0:y1] = r, a
    return out, al


@_t("方格擴散")
def _squares(A, aA, B, aB, p, W, H):
    n = 10
    s = W / n
    xx, yy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    cx = (np.floor(xx / s) + 0.5) * s
    cy = (np.floor(yy / s) + 0.5) * s
    d = np.hypot(cx / W - 0.5, cy / H - 0.5) / 0.71
    e = _ease(p)
    local = np.clip(e * 1.6 - d * 0.6, 0, 1)
    m = ((np.abs(xx - cx) < local * s / 2) & (np.abs(yy - cy) < local * s / 2)).astype(np.float32)
    return _mix(A, aA, B, aB, m)


@_t("圓點轉場")
def _dots(A, aA, B, aB, p, W, H):
    s = W / 14
    xx, yy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    cx = (np.floor(xx / s) + 0.5) * s
    cy = (np.floor(yy / s) + 0.5) * s
    e = _ease(p)
    r = np.hypot(xx - cx, yy - cy)
    m = np.clip((e * s * 0.75 - r) / 2, 0, 1)
    return _mix(A, aA, B, aB, m)


@_t("斜線條擦除")
def _diagstripes(A, aA, B, aB, p, W, H):
    xx, yy = _grid(H, W)
    band = ((xx * W + yy * H) / (W * 0.08)) % 1.0
    f = (xx + yy) / 2 * 0.7 + band * 0.3
    return _mix(A, aA, B, aB, np.clip((_ease(p) * 1.05 - f) / 0.04, 0, 1))


@_t("四塊分割")
def _quad(A, aA, B, aB, p, W, H):
    e = _ease(p)
    out, al = B.copy(), aB.copy()
    h2, w2 = H // 2, W // 2
    for (y0, y1, x0, x1, dx, dy) in ((0, h2, 0, w2, -1, -1), (0, h2, w2, W, 1, -1), (h2, H, 0, w2, -1, 1), (h2, H, w2, W, 1, 1)):
        blk, ba = A[y0:y1, x0:x1], aA[y0:y1, x0:x1]
        M = np.float32([[1, 0, x0 + dx * e * w2], [0, 1, y0 + dy * e * h2]])
        r = _acc.warpAffine(blk, M, (W, H))
        a = _acc.warpAffine(ba, M, (W, H))
        out, al = _over(r, a, out, al)
    return out, al


@_t("十字展開")
def _cross(A, aA, B, aB, p, W, H):
    xx, yy = _grid(H, W)
    e = _ease(p)
    m = np.maximum(np.clip((e * 0.6 - np.abs(xx - 0.5)) / 0.02, 0, 1), np.clip((e * 0.6 - np.abs(yy - 0.5)) / 0.02, 0, 1))
    m = np.maximum(m, float(e > 0.98))
    return _mix(A, aA, B, aB, m)


@_t("膠片燒毀")
def _burn(A, aA, B, aB, p, W, H):
    n = _noise(H, W, 30, 51) * 0.7 + _noise(H, W, 8, 52) * 0.3
    e = _ease(p)
    m = np.clip((e * 1.2 - n) / 0.03, 0, 1)
    edge = np.clip(1 - np.abs(e * 1.2 - n - 0.04) / 0.05, 0, 1)
    rgb, al = _mix(A, aA, B, aB, m)
    glow = np.dstack([255 * edge, 120 * edge, 20 * edge])
    return np.clip(rgb.astype(np.float32) + glow * 1.5, 0, 255).astype(np.uint8), al


@_t("亮度溶解")
def _luma(A, aA, B, aB, p, W, H):
    lum = cv2.cvtColor(A, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    return _mix(A, aA, B, aB, np.clip((_ease(p) * 1.2 - lum) / 0.2, 0, 1))


@_t("窗簾拉開")
def _curtain(A, aA, B, aB, p, W, H):
    e = _ease(p)
    w = int(W / 2 * (1 - e))
    out, al = B.copy(), aB.copy()
    if w > 0:
        left = _acc.resize(A[:, :W // 2], (w, H))
        right = _acc.resize(A[:, W // 2:], (w, H))
        xx = np.linspace(0, 1, w, dtype=np.float32)[None, :, None]
        fold = 0.75 + 0.25 * np.cos(xx * math.pi * 8)
        out[:, :w] = (left * fold).astype(np.uint8)
        out[:, W - w:] = (right * fold).astype(np.uint8)
        al[:, :w] = 255
        al[:, W - w:] = 255
    return out, al


@_t("旋轉縮放")
def _spin(A, aA, B, aB, p, W, H):
    e = _ease(p)
    if e < 0.5:
        r, a = _zoom(A, aA, 1 + e * 1.5, W, H, e * 180)
    else:
        r, a = _zoom(B, aB, 1 + (1 - e) * 1.5, W, H, -(1 - e) * 180)
    k = 1 - abs(p - 0.5) * 2
    return _acc.GaussianBlur(r, (0, 0), max(0.1, k * W / 60)), a


@_t("晃動過渡")
def _shake(A, aA, B, aB, p, W, H):
    rgb, al = _mix(A, aA, B, aB, np.full((H, W), _ease(p), np.float32))
    k = 1 - abs(p - 0.5) * 2
    dx, dy = math.sin(p * 80) * W * 0.03 * k, math.cos(p * 70) * H * 0.03 * k
    r, a = _zoom(rgb, al, 1 + 0.06 * k, W, H, 0, dx, dy)
    return r, a


@_t("閃黑")
def _flashblack(A, aA, B, aB, p, W, H):
    rgb, al = _mix(A, aA, B, aB, np.full((H, W), float(p > 0.5), np.float32))
    k = max(0.0, 1 - abs(p - 0.5) * 5)
    return (rgb.astype(np.float32) * (1 - k)).astype(np.uint8), al


@_t("模糊推移")
def _blurpush(A, aA, B, aB, p, W, H):
    e = _ease(p)
    MA = np.float32([[1, 0, -W * e], [0, 1, 0]])
    MB = np.float32([[1, 0, W * (1 - e)], [0, 1, 0]])
    ra, a1 = _acc.warpAffine(A, MA, (W, H)), _acc.warpAffine(aA, MA, (W, H))
    rb, b1 = _acc.warpAffine(B, MB, (W, H)), _acc.warpAffine(aB, MB, (W, H))
    rgb, al = _over(rb, b1, ra, a1)
    k = int(max(1, (1 - abs(p - 0.5) * 2) * W * 0.06))
    ker = np.full((1, k), 1.0 / k, np.float32)
    return cv2.filter2D(rgb, -1, ker), al


@_t("頁面滑出")
def _slideout(A, aA, B, aB, p, W, H):
    e = _ease(p)
    M = np.float32([[1, 0, -W * e], [0, 1, 0]])
    ra, a1 = _acc.warpAffine(A, M, (W, H)), _acc.warpAffine(aA, M, (W, H))
    return _over(ra, a1, B, aB)


@_t("對角分割")
def _diagsplit(A, aA, B, aB, p, W, H):
    e = _ease(p)
    out, al = B.copy(), aB.copy()
    xx, yy = _grid(H, W)
    upper = (yy < 1 - xx)
    for sel, sgn in ((upper, -1), (~upper, 1)):
        m = np.where(sel, aA, 0).astype(np.uint8)
        M = np.float32([[1, 0, sgn * e * W * 0.7], [0, 1, sgn * e * H * 0.7]])
        r, a = _acc.warpAffine(A, M, (W, H)), _acc.warpAffine(m, M, (W, H))
        out, al = _over(r, a, out, al)
    return out, al


@_t("波浪擦除")
def _wavewipe(A, aA, B, aB, p, W, H):
    xx, yy = _grid(H, W)
    f = xx + 0.05 * np.sin(yy * 20 + p * 10)
    return _mix(A, aA, B, aB, np.clip((_ease(p) * 1.15 - f) / 0.03, 0, 1))


@_t("三角擦除")
def _triwipe(A, aA, B, aB, p, W, H):
    xx, yy = _grid(H, W)
    f = xx * 0.8 + np.abs(yy - 0.5) * 0.4
    return _mix(A, aA, B, aB, np.clip((_ease(p) * 1.25 - f) / 0.03, 0, 1))


# ================================================================ 特效
EFFECTS2 = ["鏡頭搖晃", "節拍縮放", "RGB分離", "鏡像四方", "萬花筒", "雙重曝光", "雨滴玻璃", "色彩循環", "動態模糊",
            "魚眼", "波浪扭曲", "漩渦扭曲", "半色調網點", "浮雕", "彩色鉛筆", "水彩", "夜視鏡", "X光", "紅外線",
            "雙色調", "復古相機", "8位元遊戲", "CRT掃描線", "訊號干擾", "頻閃", "慢慢推近", "漸漸變黑白", "移軸微縮",
            "柔焦", "星芒光", "光暈綻放", "三分割畫面", "左右鏡像", "上下鏡像", "老照片", "馬賽克大", "負片閃動"]


def apply_effect2(img, name, lt, dur):
    fn = _E.get(name)
    return None if fn is None else fn(img, lt, dur)


_E = {}


def _e(name):
    def deco(fn):
        _E[name] = fn
        return fn
    return deco


def _warp(img, M):
    h, w = img.shape[:2]
    return _acc.warpAffine(img, M, (w, h), borderMode=cv2.BORDER_REFLECT)


@_e("鏡頭搖晃")
def _handheld(img, lt, dur):
    h, w = img.shape[:2]
    dx = (math.sin(lt * 1.7) + 0.5 * math.sin(lt * 4.3)) * w * 0.008
    dy = (math.cos(lt * 1.3) + 0.5 * math.sin(lt * 3.7)) * h * 0.008
    ang = math.sin(lt * 1.1) * 0.6
    M = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.04)
    M[0, 2] += dx
    M[1, 2] += dy
    return _warp(img, M)


@_e("節拍縮放")
def _beatzoom(img, lt, dur):
    h, w = img.shape[:2]
    ph = (lt % 0.5) / 0.5
    z = 1 + 0.08 * math.exp(-ph * 7)
    return _warp(img, cv2.getRotationMatrix2D((w / 2, h / 2), 0, z))


@_e("RGB分離")
def _rgbs(img, lt, dur):
    w = img.shape[1]
    sh = max(1, int(w * 0.006 * (1.5 + math.sin(lt * 3))))
    out = img.copy()
    out[:, :, 0] = np.roll(img[:, :, 0], sh, axis=1)
    out[:, :, 2] = np.roll(img[:, :, 2], -sh, axis=1)
    return out


@_e("鏡像四方")
def _mirror4(img, lt, dur):
    h, w = img.shape[:2]
    q = _acc.resize(img[:h // 2 * 2, :w // 2 * 2], (w // 2, h // 2))
    top = np.hstack([q, q[:, ::-1]])
    full = np.vstack([top, top[::-1]])
    return _acc.resize(full, (w, h))


@_e("萬花筒")
def _kalei(img, lt, dur):
    h, w = img.shape[:2]
    xx, yy = _grid(h, w)
    cx, cy = xx - 0.5, (yy - 0.5) * h / w
    r = np.hypot(cx, cy)
    th = np.arctan2(cy, cx) + lt * 0.3
    seg = math.pi / 4
    th = np.abs((th % (2 * seg)) - seg)
    mx = ((0.5 + r * np.cos(th)) * (w - 1)).astype(np.float32)
    my = ((0.5 + r * np.sin(th) * w / h) * (h - 1)).astype(np.float32)
    return _acc.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


@_e("雙重曝光")
def _double(img, lt, dur):
    h, w = img.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), 0, 1.25)
    M[0, 2] += w * 0.08 * math.sin(lt * 0.5)
    sec = _acc.GaussianBlur(_warp(img, M), (0, 0), 2)
    return cv2.max(img, (sec.astype(np.float32) * 0.65).astype(np.uint8))


@_e("雨滴玻璃")
def _raindrop(img, lt, dur):
    h, w = img.shape[:2]
    rng = np.random.default_rng(7)
    dx = np.zeros((h, w), np.float32)
    dy = np.zeros((h, w), np.float32)
    for i in range(45):
        x = rng.random() * w
        y = (rng.random() + lt * 0.05 * rng.random()) % 1.0 * h
        r = (6 + rng.random() * 20) * w / 1280
        cv2.circle(dx, (int(x), int(y)), int(r), float(r * 0.8), -1)
        cv2.circle(dy, (int(x), int(y)), int(r), float(r * 0.8), -1)
    dx = _acc.GaussianBlur(dx, (0, 0), 3)
    dy = _acc.GaussianBlur(dy, (0, 0), 3)
    gx = cv2.Sobel(dx, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(dy, cv2.CV_32F, 0, 1)
    xx, yy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    bl = _acc.GaussianBlur(img, (0, 0), max(1, w / 300))
    return _acc.remap(bl, xx + gx * 2, yy + gy * 2, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


@_e("色彩循環")
def _huecycle(img, lt, dur):
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
    hsv[:, :, 0] = ((hsv[:, :, 0].astype(int) + int(lt * 40)) % 180).astype(np.uint8)
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)


@_e("動態模糊")
def _motionblur(img, lt, dur):
    w = img.shape[1]
    k = max(3, int(w / 60))
    ker = np.full((1, k), 1.0 / k, np.float32)
    return cv2.filter2D(img, -1, ker)


@_e("魚眼")
def _fisheye(img, lt, dur):
    h, w = img.shape[:2]
    xx, yy = _grid(h, w)
    cx, cy = (xx - 0.5) * 2, (yy - 0.5) * 2
    r = np.hypot(cx, cy)
    k = 0.35
    f = 1 / (1 + k * r * r) * (1 + k)
    mx = ((cx * f / 2 + 0.5) * (w - 1)).astype(np.float32)
    my = ((cy * f / 2 + 0.5) * (h - 1)).astype(np.float32)
    return _acc.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)


@_e("波浪扭曲")
def _wavy(img, lt, dur):
    h, w = img.shape[:2]
    xx, yy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    mx = xx + np.sin(yy / h * 12 + lt * 3) * w * 0.01
    my = yy + np.cos(xx / w * 10 + lt * 2) * h * 0.01
    return _acc.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


@_e("漩渦扭曲")
def _swirle(img, lt, dur):
    h, w = img.shape[:2]
    xx, yy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    cx, cy = xx - w / 2, yy - h / 2
    r = np.hypot(cx, cy)
    R = min(w, h) / 2
    th = np.arctan2(cy, cx) + 1.5 * math.sin(lt * 0.8) * np.clip(1 - r / R, 0, 1) ** 2
    return _acc.remap(img, (w / 2 + r * np.cos(th)).astype(np.float32), (h / 2 + r * np.sin(th)).astype(np.float32),
                     cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


@_e("半色調網點")
def _halftone(img, lt, dur):
    """每一格一個圓點（暗的地方點大），整張一次算完（不用一個一個畫圓）。"""
    h, w = img.shape[:2]
    s = max(5, w // 110)
    gw, gh = max(1, w // s), max(1, h // s)
    sm = _acc.resize(img, (gw, gh), interpolation=cv2.INTER_AREA)
    g = cv2.cvtColor(sm, cv2.COLOR_RGB2GRAY).astype(np.float32)
    r = (1.15 - g / 255.0) * s * 0.62
    r[r <= 0.6] = 0
    r = np.round(r)
    big_r = cv2.resize(r, (gw * s, gh * s), interpolation=cv2.INTER_NEAREST)
    col = cv2.resize((sm.astype(np.float32) * 0.85), (gw * s, gh * s), interpolation=cv2.INTER_NEAREST)
    d = _ht_dist(s, gh, gw)
    a = np.clip(big_r + 0.5 - d, 0, 1)[..., None]
    out = np.full((h, w, 3), 250, np.uint8)
    out[:gh * s, :gw * s] = (250 * (1 - a) + col * a).astype(np.uint8)
    return out


@lru_cache(maxsize=4)
def _ht_dist(s, gh, gw):
    """每個像素到自己那一格中心的距離"""
    c = (np.arange(s, dtype=np.float32) + 0.5) - s / 2
    cell = np.hypot(c[None, :], c[:, None]).astype(np.float32)
    return np.tile(cell, (gh, gw))


@_e("浮雕")
def _emboss(img, lt, dur):
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)
    k = np.array([[-2, -1, 0], [-1, 1, 1], [0, 1, 2]], np.float32)
    e = np.clip(cv2.filter2D(g, -1, k) + 128, 0, 255).astype(np.uint8)
    return cv2.cvtColor(e, cv2.COLOR_GRAY2RGB)


@_e("彩色鉛筆")
def _colorpencil(img, lt, dur):
    h, w = img.shape[:2]
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    bl = _acc.GaussianBlur(255 - g, (0, 0), max(2, w / 200))
    sk = cv2.divide(g, 255 - bl, scale=256).astype(np.float32) / 255
    edge = cv2.Canny(_acc.GaussianBlur(g, (0, 0), 1.2), 40, 110)
    sk = np.minimum(sk, 1 - _acc.GaussianBlur(edge, (0, 0), 0.8).astype(np.float32) / 255 * 0.7)
    light = img.astype(np.float32) * 0.55 + 115
    paper = _noise(h, w, 2, 91)[..., None] * 18
    return np.clip(light * sk[..., None] - paper * 0.5 + 8, 0, 255).astype(np.uint8)


@_e("水彩")
def _watercolor(img, lt, dur):
    h, w = img.shape[:2]
    k = 2 if w <= 960 else 3                     # 大畫面在小一點的圖上算（水彩本來就糊，看不出差別）
    small = _acc.resize(img, (w // k, h // k), interpolation=cv2.INTER_AREA)
    st = cv2.stylization(cv2.cvtColor(small, cv2.COLOR_RGB2BGR), sigma_s=60, sigma_r=0.45)
    return _acc.resize(cv2.cvtColor(st, cv2.COLOR_BGR2RGB), (w, h))


@_e("夜視鏡")
def _nightvision(img, lt, dur):
    h, w = img.shape[:2]
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)
    g = np.clip(g * 1.6 + noise_field(h, w, int(lt * 30)) * 18, 0, 255) * _nv_mask(h, w)
    out = np.empty((h, w, 3), np.uint8)
    out[..., 0] = g * 0.2
    out[..., 1] = g
    out[..., 2] = g * 0.25
    return out


@lru_cache(maxsize=4)
def _nv_mask(h, w):
    xx, yy = _grid(h, w)
    return np.clip(1.3 - np.hypot((xx - 0.5) * 1.8, (yy - 0.5) * 1.8 * h / w * 1.3), 0, 1).astype(np.float32)


@_e("X光")
def _xray(img, lt, dur):
    g = 255 - cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    return cv2.cvtColor(cv2.applyColorMap(g, cv2.COLORMAP_BONE), cv2.COLOR_BGR2RGB)


@_e("紅外線")
def _infrared(img, lt, dur):
    f = img.astype(np.float32)
    r = np.clip(f[:, :, 1] * 1.3, 0, 255)
    g = f[:, :, 0] * 0.6
    b = f[:, :, 2] * 0.9
    return np.dstack([r, g, b]).astype(np.uint8)


@_e("雙色調")
def _duotone(img, lt, dur):
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)[..., None] / 255
    c1, c2 = np.array((30, 20, 90), np.float32), np.array((255, 120, 150), np.float32)
    return (c1 * (1 - g) + c2 * g).astype(np.uint8)


@_e("復古相機")
def _retrocam(img, lt, dur):
    h, w = img.shape[:2]
    f = img.astype(np.float32) * 0.88 + 22
    f[:, :, 2] *= 0.85
    f += noise_field(h, w, int(lt * 24))[..., None] * 9
    v = _rc_vig(h, w)
    # 漏光在小圖上算再放大（很柔，看不出差別）
    sh, sw = max(2, h // 8), max(2, w // 8)
    xs, ys = _grid(sh, sw)
    leak = np.exp(-(((xs - 0.05 - 0.1 * math.sin(lt)) * 2) ** 2 + ((ys - 0.2) * 2) ** 2) / 0.3).astype(np.float32)
    leak = _acc.resize(leak, (w, h))
    f *= v[..., None]
    f += leak[..., None] * np.array((90, 40, 10), np.float32)
    return np.clip(f, 0, 255).astype(np.uint8)


@lru_cache(maxsize=4)
def _rc_vig(h, w):
    xx, yy = _grid(h, w)
    return np.clip(1.25 - np.hypot(xx - 0.5, yy - 0.5) * 1.3, 0.3, 1).astype(np.float32)


@_e("8位元遊戲")
def _8bit(img, lt, dur):
    h, w = img.shape[:2]
    s = max(4, w // 160)
    sm = _acc.resize(img, (w // s, h // s), interpolation=cv2.INTER_AREA)
    sm = (sm // 64) * 64 + 32
    return _acc.resize(sm, (w, h), interpolation=cv2.INTER_NEAREST)


@_e("CRT掃描線")
def _crt(img, lt, dur):
    h, w = img.shape[:2]
    f = img.astype(np.float32)
    lines = (np.arange(h) % 3 == 0)
    f[lines] *= 0.55
    f[:, :, 0] = np.roll(f[:, :, 0], 1, axis=1)
    xx, yy = _grid(h, w)
    v = np.clip(1.15 - np.hypot(xx - 0.5, yy - 0.5) * 0.9, 0.4, 1)
    roll = int((lt * 40) % h)
    f[roll:roll + max(2, h // 60)] += 25
    return np.clip(f * v[..., None], 0, 255).astype(np.uint8)


@_e("訊號干擾")
def _interf(img, lt, dur):
    h, w = img.shape[:2]
    rng = np.random.default_rng(int(lt * 20))
    out = img.copy()
    if rng.random() < 0.6:
        for _ in range(6):
            y = int(rng.integers(0, h))
            hh = int(rng.integers(2, max(3, h // 12)))
            out[y:y + hh] = np.roll(out[y:y + hh], int(rng.integers(-w // 10, w // 10)), axis=1)
    noise = rng.integers(0, 50, (h, w, 1), dtype=np.int16)
    return np.clip(out.astype(np.int16) + noise - 25, 0, 255).astype(np.uint8)


@_e("頻閃")
def _strobe(img, lt, dur):
    return img if int(lt * 8) % 2 == 0 else (img.astype(np.float32) * 0.35).astype(np.uint8)


@_e("慢慢推近")
def _slowzoom(img, lt, dur):
    h, w = img.shape[:2]
    z = 1 + 0.15 * min(1.0, lt / max(0.5, dur))
    return _warp(img, cv2.getRotationMatrix2D((w / 2, h / 2), 0, z))


@_e("漸漸變黑白")
def _togray(img, lt, dur):
    k = min(1.0, lt / max(0.5, dur * 0.8))
    g = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_RGB2GRAY), cv2.COLOR_GRAY2RGB)
    return cv2.addWeighted(img, 1 - k, g, k, 0)


@_e("移軸微縮")
def _tiltshift(img, lt, dur):
    h, w = img.shape[:2]
    bl = _acc.GaussianBlur(img, (0, 0), max(2, w / 200))
    yy = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    m = np.clip(np.abs(yy - 0.55) * 3.2 - 0.3, 0, 1)
    f = img.astype(np.float32) * (1 - m) + bl.astype(np.float32) * m
    hsv = cv2.cvtColor(f.astype(np.uint8), cv2.COLOR_RGB2HSV)
    hsv[:, :, 1] = np.clip(hsv[:, :, 1].astype(np.float32) * 1.35, 0, 255).astype(np.uint8)
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)


@_e("柔焦")
def _softfocus(img, lt, dur):
    bl = _acc.GaussianBlur(img, (0, 0), max(2, img.shape[1] / 150))
    return cv2.addWeighted(img, 0.6, cv2.max(img, bl), 0.5, 0)


@_e("星芒光")
def _starglow(img, lt, dur):
    h, w = img.shape[:2]
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    thr = max(235.0, float(np.percentile(g[::4, ::4], 99.3)))
    _, hi = cv2.threshold(g, min(254.0, thr), 255, cv2.THRESH_BINARY)
    hi = _acc.resize(hi, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    # 只留小亮點（大片白色不算）
    big = cv2.morphologyEx(hi, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    hi = cv2.subtract(hi, big).astype(np.float32)
    L = max(3, w // 60)
    acc = np.zeros_like(hi)
    for ang in (0, 45, 90, 135):
        k = np.zeros((L * 2 + 1, L * 2 + 1), np.float32)
        c = L
        dx, dy = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        for i in range(-L, L + 1):
            k[int(round(c + dy * i)), int(round(c + dx * i))] = 1 - abs(i) / (L + 1)
        acc += cv2.filter2D(hi, -1, k / k.sum() * 3)
    acc = _acc.resize(np.clip(acc, 0, 255), (w, h))
    return np.clip(img.astype(np.float32) + acc[..., None], 0, 255).astype(np.uint8)


@_e("光暈綻放")
def _bloomfx(img, lt, dur):
    h, w = img.shape[:2]
    lum = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)
    thr = max(200.0, float(np.percentile(lum[::4, ::4], 92)))
    hi = img.astype(np.float32) * (np.clip((lum - thr) / max(1.0, 255 - thr), 0, 1)[..., None])
    sm = _acc.resize(hi, (w // 4, h // 4))
    bl = _acc.resize(_acc.GaussianBlur(sm, (0, 0), max(2, w / 160)), (w, h))
    return np.clip(img.astype(np.float32) + bl * 0.9, 0, 255).astype(np.uint8)


@_e("三分割畫面")
def _three(img, lt, dur):
    h, w = img.shape[:2]
    if w >= h:
        cw = w // 3
        crop = img[:, (w - cw) // 2:(w - cw) // 2 + cw]
        out = np.hstack([crop, crop, crop])
        return _acc.resize(out, (w, h))
    ch = h // 3
    crop = img[(h - ch) // 2:(h - ch) // 2 + ch]
    return _acc.resize(np.vstack([crop, crop, crop]), (w, h))


@_e("左右鏡像")
def _mirrorlr(img, lt, dur):
    return img[:, ::-1].copy()


@_e("上下鏡像")
def _mirrorud(img, lt, dur):
    h = img.shape[0]
    out = img.copy()
    out[h // 2:] = img[:h - h // 2][::-1]
    return out


@_e("老照片")
def _oldphoto(img, lt, dur):
    h, w = img.shape[:2]
    k = np.array([[0.393, 0.769, 0.189], [0.349, 0.686, 0.168], [0.272, 0.534, 0.131]], np.float32)
    s = np.clip(img.astype(np.float32) @ k.T, 0, 255)
    n = _noise(h, w, 6, 77)[..., None]
    s = s * (0.85 + 0.15 * n)
    xx, yy = _grid(h, w)
    v = np.clip(1.3 - np.hypot(xx - 0.5, yy - 0.5) * 1.5, 0.35, 1)
    return np.clip(s * v[..., None], 0, 255).astype(np.uint8)


@_e("馬賽克大")
def _bigmosaic(img, lt, dur):
    h, w = img.shape[:2]
    k = max(8, w // 25)
    sm = _acc.resize(img, (max(1, w // k), max(1, h // k)), interpolation=cv2.INTER_AREA)
    return _acc.resize(sm, (w, h), interpolation=cv2.INTER_NEAREST)


@_e("負片閃動")
def _negflash(img, lt, dur):
    return 255 - img if (lt % 1.0) < 0.12 else img


# ================================================================ 濾鏡（分類）
FILTERS2 = {
    # 人像
    "白皙": {"brightness": 0.08, "saturation": -0.12, "temperature": -0.05, "highlights": 0.1, "special": "smooth", "special_amount": 0.5},
    "紅潤": {"tint": 0.12, "saturation": 0.1, "temperature": 0.1, "brightness": 0.03},
    "奶油肌": {"brightness": 0.06, "contrast": -0.12, "temperature": 0.12, "special": "smooth", "special_amount": 0.7},
    "柔光人像": {"contrast": -0.18, "brightness": 0.05, "special": "glow"},
    # 風景
    "藍天": {"temperature": -0.15, "saturation": 0.25, "contrast": 0.1, "highlights": -0.15},
    "綠意": {"tint": -0.2, "saturation": 0.3, "brightness": 0.03},
    "金秋": {"temperature": 0.4, "tint": 0.08, "saturation": 0.25, "contrast": 0.1},
    "雪景": {"brightness": 0.12, "temperature": -0.25, "saturation": -0.2, "contrast": 0.05},
    "海洋": {"temperature": -0.3, "tint": -0.05, "saturation": 0.2, "special": "teal"},
    "日出": {"temperature": 0.3, "tint": 0.15, "brightness": 0.05, "highlights": -0.1},
    # 美食
    "暖食": {"temperature": 0.25, "saturation": 0.35, "contrast": 0.1, "sharpen": 0.3},
    "甜點": {"tint": 0.15, "brightness": 0.08, "saturation": 0.15, "contrast": -0.05},
    "咖啡": {"temperature": 0.2, "contrast": 0.2, "saturation": -0.1, "shadows": -0.1, "vignette": 0.4},
    # 電影
    "冷峻": {"temperature": -0.3, "saturation": -0.3, "contrast": 0.25},
    "暗黑哥德": {"saturation": -0.5, "contrast": 0.35, "brightness": -0.1, "vignette": 0.8},
    "黃金時刻": {"temperature": 0.45, "highlights": -0.15, "saturation": 0.15, "special": "glow"},
    "銀鹽": {"special": "bleach", "contrast": 0.2},
    "寶萊塢": {"saturation": 0.6, "contrast": 0.2, "temperature": 0.1},
    "漂白效果": {"special": "bleach", "contrast": 0.3, "saturation": -0.2},
    "動作片": {"special": "teal_orange", "contrast": 0.3, "saturation": 0.1, "sharpen": 0.3},
    "科幻綠": {"tint": -0.3, "temperature": -0.1, "contrast": 0.25, "saturation": -0.15},
    # 復古
    "70年代": {"temperature": 0.3, "saturation": -0.1, "special": "fade", "grain": 0.3},
    "80年代": {"tint": 0.2, "saturation": 0.2, "special": "fade", "contrast": 0.1},
    "寶麗來": {"special": "fade", "temperature": 0.15, "tint": 0.08, "vignette": 0.4},
    "泛黃舊照": {"special": "sepia", "special_amount": 0.7, "grain": 0.25, "vignette": 0.6},
    "港風": {"temperature": 0.2, "tint": -0.1, "saturation": 0.15, "contrast": 0.15, "special": "fade"},
    # 黑白
    "高調黑白": {"special": "gray", "brightness": 0.15, "contrast": -0.1},
    "低調黑白": {"special": "gray", "brightness": -0.12, "contrast": 0.35, "vignette": 0.6},
    "藍調單色": {"special": "cyanotype"},
    "紅調單色": {"special": "redtone"},
    # 夜景
    "霓虹夜": {"special": "cyber", "saturation": 0.4, "contrast": 0.25},
    "午夜藍": {"temperature": -0.45, "brightness": -0.08, "contrast": 0.15, "saturation": 0.1},
}

FILTER_CATS = {
    "基本": ["無", "鮮豔", "柔和", "暖陽", "冷調", "高對比", "日系清新"],
    "人像": ["人像美顏", "白皙", "紅潤", "奶油肌", "柔光人像", "粉彩"],
    "風景": ["森林", "藍天", "綠意", "金秋", "雪景", "海洋", "日出", "黃昏"],
    "美食": ["美食", "暖食", "甜點", "咖啡"],
    "電影": ["電影感", "冷峻", "暗黑哥德", "黃金時刻", "銀鹽", "寶萊塢", "漂白效果", "動作片", "科幻綠"],
    "復古": ["復古", "懷舊褪色", "底片", "LOMO", "70年代", "80年代", "寶麗來", "泛黃舊照", "港風"],
    "黑白": ["黑白", "高對比黑白", "高調黑白", "低調黑白", "藍調單色", "紅調單色"],
    "夜景": ["夜景", "賽博龐克", "霓虹夜", "午夜藍"],
}


def special2(img, sp, a):
    """新的特殊調色；不是這裡的回傳 None"""
    if sp == "glow":
        bl = _acc.GaussianBlur(img, (0, 0), max(2, img.shape[1] / 120))
        return cv2.addWeighted(img, 1 - 0.35 * a, cv2.max(img, bl), 0.35 * a, 0)
    if sp == "teal":
        f = img.astype(np.float32)
        f[:, :, 1] += 10 * a
        f[:, :, 2] += 18 * a
        return np.clip(f, 0, 255).astype(np.uint8)
    if sp == "bleach":
        g = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_RGB2GRAY), cv2.COLOR_GRAY2RGB).astype(np.float32) / 255
        f = img.astype(np.float32) / 255
        ov = np.where(g < 0.5, 2 * f * g, 1 - 2 * (1 - f) * (1 - g))
        out = f * (1 - 0.6 * a) + ov * 0.6 * a
        return np.clip(out * 255, 0, 255).astype(np.uint8)
    if sp == "cyanotype":
        g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)[..., None] / 255
        c1, c2 = np.array((10, 30, 70), np.float32), np.array((200, 230, 255), np.float32)
        return (c1 * (1 - g) + c2 * g).astype(np.uint8)
    if sp == "redtone":
        g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)[..., None] / 255
        c1, c2 = np.array((40, 5, 10), np.float32), np.array((255, 210, 200), np.float32)
        return (c1 * (1 - g) + c2 * g).astype(np.uint8)
    return None
