"""進階調色：曲線、HSL、色輪、LUT、色彩比對、美顏、天空替換。"""
from __future__ import annotations

import math
import os
from functools import lru_cache

import cv2

from . import accel as _acc
import numpy as np

HSL_COLORS = {"紅": 0, "橙": 30, "黃": 58, "綠": 120, "青": 180, "藍": 225, "紫": 275, "洋紅": 320}
HSL_SWATCH = {"紅": "#E74C3C", "橙": "#E67E22", "黃": "#F1C40F", "綠": "#2ECC71", "青": "#1ABC9C", "藍": "#3498DB",
              "紫": "#8E44AD", "洋紅": "#E84393"}
WHEELS = ["暗部", "中間調", "亮部"]


def has_grade(c) -> bool:
    return bool(_curves_active(c.curves) or any(any(abs(x) > 1e-3 for x in v) for v in c.hsl.values())
                or any(any(abs(x) > 1e-3 for x in v) for v in c.wheels.values()) or (c.lut and c.lut_amount > 0)
                or c.match or c.beauty_smooth > 0 or c.beauty_white > 0)


def apply_grade(img: np.ndarray, c, fine: bool = False) -> np.ndarray:
    out = img
    if c.lut and c.lut_amount > 0.01:
        out = apply_lut(out, c.lut, c.lut_amount, fine)
    if c.match:
        out = apply_match(out, c.match)
    if _curves_active(c.curves):
        out = apply_curves(out, c.curves)
    if c.wheels:
        out = apply_wheels(out, c.wheels)
    if any(any(abs(x) > 1e-3 for x in v) for v in c.hsl.values()):
        out = apply_hsl(out, c.hsl)
    if c.beauty_smooth > 0.01 or c.beauty_white > 0.01:
        out = apply_beauty(out, c.beauty_smooth, c.beauty_white)
    return out


# ---------------------------------------------------------------- 曲線
def _curves_active(curves) -> bool:
    for pts in (curves or {}).values():
        if any(abs(x - y) > 1e-3 for x, y in pts):
            return True
    return False


def _monotone_lut(pts) -> np.ndarray:
    pts = sorted((max(0.0, min(1.0, x)), max(0.0, min(1.0, y))) for x, y in pts)
    if pts[0][0] > 0:
        pts = [(0.0, pts[0][1])] + pts
    if pts[-1][0] < 1:
        pts = pts + [(1.0, pts[-1][1])]
    xs = np.array([p[0] for p in pts])
    ys = np.array([p[1] for p in pts])
    # Fritsch–Carlson 單調三次插值（曲線不會亂彎）
    n = len(xs)
    d = np.diff(ys) / np.maximum(1e-9, np.diff(xs))
    m = np.zeros(n)
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, n - 1):
        m[i] = 0 if d[i - 1] * d[i] <= 0 else 2 / (1 / d[i - 1] + 1 / d[i])
    x = np.linspace(0, 1, 256)
    out = np.empty(256)
    for k, xv in enumerate(x):
        i = min(n - 2, max(0, np.searchsorted(xs, xv) - 1))
        h = xs[i + 1] - xs[i]
        t = (xv - xs[i]) / max(1e-9, h)
        h00, h10, h01, h11 = 2 * t ** 3 - 3 * t ** 2 + 1, t ** 3 - 2 * t ** 2 + t, -2 * t ** 3 + 3 * t ** 2, t ** 3 - t ** 2
        out[k] = h00 * ys[i] + h10 * h * m[i] + h01 * ys[i + 1] + h11 * h * m[i + 1]
    return np.clip(out * 255, 0, 255).astype(np.uint8)


@lru_cache(maxsize=64)
def _curve_luts(key):
    curves = {k: [list(p) for p in v] for k, v in key}
    ident = np.arange(256, dtype=np.uint8)
    master = _monotone_lut(curves["rgb"]) if "rgb" in curves else ident
    out = []
    for ch in ("r", "g", "b"):
        lut = _monotone_lut(curves[ch]) if ch in curves else ident
        out.append(lut[master])
    return out


def apply_curves(img, curves):
    key = tuple(sorted((k, tuple(tuple(round(x, 4) for x in p) for p in v)) for k, v in curves.items()))
    luts = _curve_luts(key)
    return np.dstack([cv2.LUT(img[:, :, i], luts[i]) for i in range(3)])


# ---------------------------------------------------------------- 色輪（暗部 / 中間調 / 亮部）
def _wheel_rgb(x, y):
    """色輪上的點 → RGB 偏移（-1~1）"""
    m = min(1.0, math.hypot(x, y))
    if m < 1e-4:
        return np.zeros(3)
    hue = (math.degrees(math.atan2(-y, x)) + 360) % 360
    c = np.array(cv2.cvtColor(np.uint8([[[int(hue / 2), 255, 255]]]), cv2.COLOR_HSV2RGB)[0, 0], np.float64) / 255
    return (c - c.mean()) * m


@lru_cache(maxsize=64)
def _wheel_luts(key):
    w = {k: v for k, v in key}
    x = np.linspace(0, 1, 256)
    sh = _wheel_rgb(*w.get("暗部", (0, 0, 0))[:2]) * 0.35 + w.get("暗部", (0, 0, 0))[2] * 0.25
    mid = _wheel_rgb(*w.get("中間調", (0, 0, 0))[:2]) * 0.6 + w.get("中間調", (0, 0, 0))[2] * 0.5
    hi = _wheel_rgb(*w.get("亮部", (0, 0, 0))[:2]) * 0.45 + w.get("亮部", (0, 0, 0))[2] * 0.35
    luts = []
    for ch in range(3):
        lift, gamma, gain = sh[ch] if np.ndim(sh) else sh, mid[ch] if np.ndim(mid) else mid, hi[ch] if np.ndim(hi) else hi
        v = x + lift * (1 - x) ** 2
        v = np.clip(v, 0, 1) ** (1 / max(0.2, 1 + gamma))
        v = v * (1 + gain * x)
        luts.append(np.clip(v * 255, 0, 255).astype(np.uint8))
    return luts


def apply_wheels(img, wheels):
    if not any(any(abs(a) > 1e-3 for a in v) for v in wheels.values()):
        return img
    key = tuple(sorted((k, tuple(round(a, 4) for a in v)) for k, v in wheels.items()))
    luts = _wheel_luts(key)
    return np.dstack([cv2.LUT(img[:, :, i], luts[i]) for i in range(3)])


# ---------------------------------------------------------------- HSL
def apply_hsl(img, hsl):
    hsv = cv2.cvtColor(img.astype(np.float32) / 255.0, cv2.COLOR_RGB2HSV)     # H 0~360
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    dh = np.zeros_like(h)
    ds = np.zeros_like(h)
    dv = np.zeros_like(h)
    for name, (hh, ss, ll) in hsl.items():
        if name not in HSL_COLORS or (abs(hh) < 1e-3 and abs(ss) < 1e-3 and abs(ll) < 1e-3):
            continue
        center = HSL_COLORS[name]
        d = np.abs(((h - center + 180) % 360) - 180)
        wgt = np.clip(1 - d / 38.0, 0, 1) * np.clip(s * 3, 0, 1)
        dh += wgt * hh * 30
        ds += wgt * ss
        dv += wgt * ll * 0.35
    hsv[:, :, 0] = (h + dh) % 360
    hsv[:, :, 1] = np.clip(s * (1 + ds), 0, 1)
    hsv[:, :, 2] = np.clip(v + dv * v, 0, 1)
    return (cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB) * 255).clip(0, 255).astype(np.uint8)


# ---------------------------------------------------------------- LUT
def _grid(n=33):
    g = np.linspace(0, 1, n, dtype=np.float32)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")       # 索引 [b][g][r]
    return np.stack([r, gg, b], axis=-1)                 # (n,n,n,3) 依 cube 檔順序 r 變化最快


def _builtin(name):
    G = _grid(33)
    r, g, b = G[..., 0], G[..., 1], G[..., 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    if name == "電影青橙":
        t = np.stack([r + 0.12 * lum - 0.06 * (1 - lum), g + 0.02 * (1 - lum), b - 0.1 * lum + 0.1 * (1 - lum)], -1)
        t = (t - 0.5) * 1.12 + 0.5
    elif name == "柯達暖調":
        t = np.stack([r * 1.06 + 0.03, g * 1.0 + 0.01, b * 0.88], -1)
        t = t ** 0.95
    elif name == "富士清新":
        t = np.stack([r * 0.96 + 0.02, g * 1.04 + 0.02, b * 1.03 + 0.03], -1)
        t = (t - 0.5) * 0.92 + 0.53
    elif name == "黑白經典":
        l2 = np.clip((lum - 0.5) * 1.25 + 0.5, 0, 1)
        t = np.stack([l2, l2, l2], -1)
    elif name == "褪色底片":
        t = np.stack([r, g, b], -1) * 0.8 + 0.12
        t[..., 2] += 0.03
    elif name == "夏日":
        s = 1.25
        t = np.stack([lum + (r - lum) * s + 0.04, lum + (g - lum) * s + 0.02, lum + (b - lum) * s - 0.02], -1)
    elif name == "冬日冷藍":
        t = np.stack([r * 0.9, g * 0.98 + 0.02, b * 1.08 + 0.05], -1)
        t = lum[..., None] * 0.25 + t * 0.75
    elif name == "日落":
        t = np.stack([r * 1.1 + 0.06, g * 0.95 + 0.02, b * 0.8 + 0.06 * (1 - lum)], -1)
    elif name == "賽博霓虹":
        t = np.stack([r + 0.15 * lum, g * 0.85, b + 0.2 * (1 - lum)], -1)
        t = (t - 0.5) * 1.2 + 0.5
    elif name == "復古褐色":
        t = np.stack([lum * 1.07 + 0.05, lum * 0.95 + 0.02, lum * 0.75], -1)
        t = t * 0.9 + 0.06
    else:
        t = G
    return np.clip(t, 0, 1).astype(np.float32)


BUILTIN_LUTS = ["電影青橙", "柯達暖調", "富士清新", "黑白經典", "褪色底片", "夏日", "冬日冷藍", "日落", "賽博霓虹", "復古褐色"]


def parse_cube(path) -> np.ndarray:
    size = 0
    data = []
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.upper().startswith("LUT_3D_SIZE"):
                size = int(line.split()[-1])
                continue
            parts = line.split()
            if len(parts) == 3:
                try:
                    data.append([float(x) for x in parts])
                except ValueError:
                    pass
    if not size or len(data) < size ** 3:
        raise ValueError("看不懂這個 LUT 檔")
    return np.array(data[:size ** 3], np.float32).reshape(size, size, size, 3)   # [b][g][r]


@lru_cache(maxsize=16)
def _lut64(name):
    """轉成 64³ 的 uint8 查表（快速）與原始表（精細）"""
    if name in BUILTIN_LUTS:
        t = _builtin(name)
    else:
        t = parse_cube(name)
    n = t.shape[0]
    # 重新取樣到 64 格（三線性）
    g = np.linspace(0, n - 1, 64, dtype=np.float32)
    bb, gg, rr = np.meshgrid(g, g, g, indexing="ij")
    t64 = _trilinear(t, rr, gg, bb)
    return (np.clip(t64, 0, 1) * 255).astype(np.uint8).reshape(-1, 3), t


def _trilinear(t, r, g, b):
    n = t.shape[0]
    r0, g0, b0 = np.floor(r).astype(int), np.floor(g).astype(int), np.floor(b).astype(int)
    r1, g1, b1 = np.minimum(r0 + 1, n - 1), np.minimum(g0 + 1, n - 1), np.minimum(b0 + 1, n - 1)
    fr, fg, fb = (r - r0)[..., None], (g - g0)[..., None], (b - b0)[..., None]
    c000, c001 = t[b0, g0, r0], t[b0, g0, r1]
    c010, c011 = t[b0, g1, r0], t[b0, g1, r1]
    c100, c101 = t[b1, g0, r0], t[b1, g0, r1]
    c110, c111 = t[b1, g1, r0], t[b1, g1, r1]
    c00 = c000 * (1 - fr) + c001 * fr
    c01 = c010 * (1 - fr) + c011 * fr
    c10 = c100 * (1 - fr) + c101 * fr
    c11 = c110 * (1 - fr) + c111 * fr
    c0 = c00 * (1 - fg) + c01 * fg
    c1 = c10 * (1 - fg) + c11 * fg
    return c0 * (1 - fb) + c1 * fb


@lru_cache(maxsize=4)
def _lut128(name):
    _, raw = _lut64(name)
    n = raw.shape[0]
    g = np.linspace(0, n - 1, 128, dtype=np.float32)
    bb, gg, rr = np.meshgrid(g, g, g, indexing="ij")
    return (np.clip(_trilinear(raw, rr, gg, bb), 0, 1) * 255).astype(np.uint8).reshape(-1, 3)


@lru_cache(maxsize=6)
def _packed(name, fine):
    t = _lut128(name) if fine else _lut64(name)[0]
    t4 = np.zeros((t.shape[0], 4), np.uint8)
    t4[:, :3] = t
    return t4.view(np.uint32).ravel()


def apply_lut(img, name, amount=1.0, fine=False):
    try:
        t64, raw = _lut64(name)
    except Exception:
        return img
    # 表格打包成 32 位元一格（RGBX），一次取一個數字比一次取三個 byte 快約 3 倍
    sh = 1 if fine else 2
    tb = _packed(name, fine)
    q = cv2.split(np.ascontiguousarray(img[..., :3]) >> sh)
    bits = 8 - sh
    idx = cv2.add(cv2.add(cv2.multiply(q[2], 1 << (2 * bits), dtype=cv2.CV_32S),
                          cv2.multiply(q[1], 1 << bits, dtype=cv2.CV_32S)), q[0], dtype=cv2.CV_32S)
    out = cv2.cvtColor(np.take(tb, idx).view(np.uint8).reshape(img.shape[0], img.shape[1], 4), cv2.COLOR_RGBA2RGB)
    if amount < 0.999:
        out = cv2.addWeighted(out, amount, img, 1 - amount, 0)
    return out


def lut_preview(name, img):
    return apply_lut(img, name, 1.0, False)


# ---------------------------------------------------------------- 色彩比對
def lab_stats(img):
    lab = cv2.cvtColor(img, cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float32)
    return [lab.mean(0).tolist(), (lab.std(0) + 1e-3).tolist()]


def make_match(src_frames, ref_frames) -> dict:
    s = lab_stats(np.concatenate([_acc.resize(f, (160, 90)) for f in src_frames]))
    r = lab_stats(np.concatenate([_acc.resize(f, (160, 90)) for f in ref_frames]))
    return {"src": s, "ref": r, "amount": 0.85}


def apply_match(img, m):
    lab = cv2.cvtColor(img, cv2.COLOR_RGB2LAB).astype(np.float32)
    sm, ss = np.array(m["src"][0]), np.array(m["src"][1])
    rm, rs = np.array(m["ref"][0]), np.array(m["ref"][1])
    a = m.get("amount", 0.85)
    out = (lab - sm) / ss * rs + rm
    out = lab * (1 - a) + out * a
    return cv2.cvtColor(np.clip(out, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB)


# ---------------------------------------------------------------- 美顏
def skin_mask(img):
    ycc = cv2.cvtColor(img, cv2.COLOR_RGB2YCrCb)
    m = cv2.inRange(ycc, (40, 135, 85), (255, 180, 135))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return _acc.GaussianBlur(m, (0, 0), max(2, img.shape[1] / 200)).astype(np.float32) / 255


def apply_beauty(img, smooth, white):
    h, w = img.shape[:2]
    m = skin_mask(img)
    out = img.astype(np.float32)
    if smooth > 0.01:
        small = _acc.resize(img, (max(2, w // 2), max(2, h // 2)))
        sm = cv2.bilateralFilter(small, 9, 30 + 50 * smooth, 7)
        sm = _acc.resize(sm, (w, h)).astype(np.float32)
        k = (m * min(1.0, smooth))[..., None]
        out = out * (1 - k) + sm * k
    if white > 0.01:
        out = out + (m * white * 35)[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- 天空替換
SKIES = ["藍天白雲", "夕陽晚霞", "星空", "粉紅彩霞", "陰天轉晴"]


@lru_cache(maxsize=8)
def sky_image(name, w=1280, h=720):
    if os.path.exists(name):
        from .engine import load_picture
        from mvmaker.media import fit_cover
        return fit_cover(load_picture(name, 2000)[:, :, :3], w, h)
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    pal = {"藍天白雲": ((40, 110, 210), (170, 210, 245)), "夕陽晚霞": ((60, 40, 110), (255, 150, 70)),
           "星空": ((5, 8, 25), (25, 30, 70)), "粉紅彩霞": ((120, 90, 190), (255, 170, 190)),
           "陰天轉晴": ((90, 120, 160), (220, 225, 230))}
    top, bot = pal.get(name, pal["藍天白雲"])
    img = np.array(top, np.float32) * (1 - y) + np.array(bot, np.float32) * y
    img = np.repeat(img, w, axis=1)
    rng = np.random.default_rng(7)
    if name in ("藍天白雲", "粉紅彩霞", "陰天轉晴"):
        noise = np.zeros((h, w), np.float32)
        for scale, amp in ((64, 1.0), (32, 0.5), (16, 0.25), (8, 0.12)):
            sm = rng.random((h // scale + 2, w // scale + 2)).astype(np.float32)
            noise += _acc.resize(sm, (w, h), interpolation=cv2.INTER_CUBIC)[:h, :w] * amp
        noise = (noise - noise.min()) / (noise.max() - noise.min())
        cloud = np.clip((noise - 0.52) * 3.2, 0, 1) * (1 - y[:, :, 0] * 0.6)
        img = img * (1 - cloud[..., None]) + 250 * cloud[..., None]
    if name == "夕陽晚霞":
        cv2.circle(img, (int(w * 0.7), int(h * 0.78)), int(h * 0.08), (255, 220, 150), -1, cv2.LINE_AA)
        img = _acc.GaussianBlur(img, (0, 0), 2)
    if name == "星空":
        for _ in range(500):
            x, yy = int(rng.random() * w), int(rng.random() * h * 0.9)
            b = 150 + int(rng.random() * 105)
            cv2.circle(img, (x, yy), 1 if rng.random() < 0.9 else 2, (b, b, b), -1, cv2.LINE_AA)
    return np.clip(img, 0, 255).astype(np.uint8)


def sky_mask(img) -> np.ndarray:
    """找出天空（從畫面上緣連過來、顏色像天空、紋理平滑的區域）。"""
    h, w = img.shape[:2]
    sw = 320
    sh = max(2, int(h * sw / w))
    small = _acc.resize(img, (sw, sh), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)
    hh, ss, vv = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    blue = (hh >= 85) & (hh <= 130) & (ss > 25) & (vv > 90)
    white = (ss < 45) & (vv > 165)
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    tex = cv2.Laplacian(gray, cv2.CV_32F)
    smooth = _acc.GaussianBlur(np.abs(tex), (0, 0), 2) < 10
    cand = ((blue | white) & smooth).astype(np.uint8)
    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    # 只保留跟上緣相連的區域
    n, lab = cv2.connectedComponents(cand)
    top = set(np.unique(lab[0, :])) - {0}
    m = np.isin(lab, list(top)).astype(np.float32) if top else np.zeros_like(cand, np.float32)
    m = _acc.GaussianBlur(m, (0, 0), 2.5)
    return _acc.resize(m, (w, h), interpolation=cv2.INTER_LINEAR)


def apply_sky(img, name, t=0.0):
    m = sky_mask(img)
    if m.max() < 0.05:
        return img
    h, w = img.shape[:2]
    sky = sky_image(name)
    from mvmaker.media import fit_cover
    # 雲慢慢飄
    shift = int((t * 8) % sky.shape[1])
    sky = np.roll(sky, -shift, axis=1)
    sk = fit_cover(sky, w, h).astype(np.float32)
    mm = m[..., None]
    # 前景稍微配合天空色調（色調係數只有 3 個數字，很快）
    tone = (sk.reshape(-1, 3)[::97].mean(0) / max(1.0, float(sk.reshape(-1, 3)[::97].mean()))).astype(np.float32)
    fg = img.astype(np.float32) * (0.88 + 0.12 * tone)
    out = fg + (sk - fg) * mm
    return np.clip(out, 0, 255).astype(np.uint8)
