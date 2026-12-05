"""v0.7 酷炫效果：節拍脈衝（跟著音樂一拍一拍閃、放射模糊、色差、光暈、震動、縮放…）與動態模糊。
節拍脈衝通常放在「調整圖層」（很短，0.15~0.4 秒），會作用在下面所有畫面上，強度從 1 慢慢退到 0。"""
from __future__ import annotations

import cv2

from . import accel as _acc
import numpy as np

PULSES = ["節拍閃光", "節拍放射模糊", "節拍色差", "節拍光暈", "節拍震動", "節拍縮放", "節拍黑白閃", "節拍反相閃",
          "節拍殘影", "節拍故障條", "節拍彩色閃", "節拍暗角", "節拍晃動模糊", "節拍拉伸"]


def _env(lt, dur):
    f = max(0.0, min(1.0, lt / max(0.05, dur)))
    return (1 - f) ** 2


def zoom_blur(img, amount, cx=None, cy=None, n=6):
    """放射（縮放）模糊：amount 0~0.3。"""
    if amount < 0.004:
        return img
    h, w = img.shape[:2]
    cx = w / 2 if cx is None else cx
    cy = h / 2 if cy is None else cy
    acc = img.astype(np.float32)
    for k in range(1, n):
        s = 1 + amount * k / (n - 1)
        M = np.float32([[s, 0, cx - s * cx], [0, s, cy - s * cy]])
        acc += _acc.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return np.clip(acc / n, 0, 255).astype(np.uint8)


def dir_blur(img, dx, dy, n=None):
    """方向模糊：沿 (dx, dy) 像素拉開。"""
    d = (dx * dx + dy * dy) ** 0.5
    if d < 1.5:
        return img
    n = n or int(min(9, 2 + d / 4))
    h, w = img.shape[:2]
    acc = np.zeros(img.shape, np.float32)
    for k in range(n):
        f = (k / (n - 1) - 0.5) if n > 1 else 0
        M = np.float32([[1, 0, dx * f], [0, 1, dy * f]])
        acc += _acc.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return np.clip(acc / n, 0, 255).astype(np.uint8)


def apply_effect3(img, name, lt, dur):
    if name not in PULSES:
        return None
    e = _env(lt, dur)
    if e < 0.01:
        return img
    h, w = img.shape[:2]
    if name == "節拍閃光":
        out = img.astype(np.float32) * (1 + 0.55 * e) + 45 * e
        return np.clip(out, 0, 255).astype(np.uint8)
    if name == "節拍放射模糊":
        return zoom_blur(img, 0.16 * e)
    if name == "節拍色差":
        k = max(1, int(w * 0.012 * e))
        out = img.copy()
        out[:, k:, 0] = img[:, :-k, 0]
        out[:, :-k, 2] = img[:, k:, 2]
        return out
    if name == "節拍光暈":
        f = img.astype(np.float32)
        br = np.clip(f - 150, 0, 255)
        bl = _acc.GaussianBlur(br, (0, 0), max(2, w / 60))
        return np.clip(f + bl * 1.6 * e, 0, 255).astype(np.uint8)
    if name == "節拍震動":
        rng = np.random.default_rng(int(lt * 60) + 3)
        dx, dy = rng.uniform(-1, 1) * w * 0.025 * e, rng.uniform(-1, 1) * h * 0.025 * e
        s = 1 + 0.05 * e
        M = np.float32([[s, 0, w / 2 - s * w / 2 + dx], [0, s, h / 2 - s * h / 2 + dy]])
        out = _acc.warpAffine(img, M, (w, h), borderMode=cv2.BORDER_REPLICATE)
        return dir_blur(out, dx * 0.6, dy * 0.6, 4)
    if name == "節拍縮放":
        s = 1 + 0.09 * e
        M = np.float32([[s, 0, w / 2 - s * w / 2], [0, s, h / 2 - s * h / 2]])
        return _acc.warpAffine(img, M, (w, h), borderMode=cv2.BORDER_REPLICATE)
    if name == "節拍黑白閃":
        if e > 0.45:
            g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
            g = cv2.convertScaleAbs(g, alpha=1.25, beta=-20)
            return cv2.cvtColor(g, cv2.COLOR_GRAY2RGB)
        return img
    if name == "節拍反相閃":
        return (255 - img) if e > 0.55 else img
    if name == "節拍殘影":
        k = int(w * 0.03 * e)
        if k < 1:
            return img
        a = np.roll(img, k, axis=1).astype(np.float32)
        b = np.roll(img, -k, axis=1).astype(np.float32)
        return np.clip(img * 0.5 + a * 0.25 + b * 0.25, 0, 255).astype(np.uint8)
    if name == "節拍故障條":
        rng = np.random.default_rng(int(lt * 30) + 11)
        out = img.copy()
        for _ in range(int(3 + 8 * e)):
            y0 = int(rng.integers(0, h))
            hh = int(rng.integers(2, max(3, h // 18)))
            sh = int(rng.uniform(-1, 1) * w * 0.08 * e)
            out[y0:y0 + hh] = np.roll(out[y0:y0 + hh], sh, axis=1)
        k = max(1, int(w * 0.006 * e))
        out[:, k:, 0] = out[:, :-k, 0]
        return out
    if name == "節拍彩色閃":
        hue = int(lt * 400) % 180
        col = cv2.cvtColor(np.uint8([[[hue, 200, 255]]]), cv2.COLOR_HSV2RGB)[0, 0].astype(np.float32)
        out = img.astype(np.float32) * (1 - 0.35 * e) + col * 0.35 * e + 20 * e
        return np.clip(out, 0, 255).astype(np.uint8)
    if name == "節拍暗角":
        yy, xx = np.ogrid[:h, :w]
        r = ((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2
        m = np.clip(1 - r * 0.6 * e, 0.2, 1).astype(np.float32)
        return (img * m[..., None]).astype(np.uint8)
    if name == "節拍晃動模糊":
        rng = np.random.default_rng(int(lt * 50) + 5)
        ang = rng.uniform(0, np.pi)
        d = w * 0.03 * e
        return dir_blur(img, np.cos(ang) * d, np.sin(ang) * d)
    if name == "節拍拉伸":
        sx = 1 + 0.12 * e
        M = np.float32([[sx, 0, w / 2 - sx * w / 2], [0, 1, 0]])
        return _acc.warpAffine(img, M, (w, h), borderMode=cv2.BORDER_REPLICATE)
    return img
