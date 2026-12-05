"""v2.0 AI 特效：
‧ 3D 照片（剪映的「3D 推鏡」）：AI 估算照片每個地方的遠近（MiDaS），前景和背景分開移動，平面照片變立體。
‧ 人物特效：AI 把人分出來 → 人物描邊、霓虹外框、人物發光、背景黑白、背景模糊、人物放大跳出。
模型第一次用時下載（約 66MB），之後放在 %LOCALAPPDATA%\\影音工坊\\models。"""
from __future__ import annotations

import hashlib
import os
import threading
from collections import OrderedDict

import cv2

from . import accel as _acc
import numpy as np

PHOTO3D = ["無", "3D推近", "3D拉遠", "3D左右", "3D上下", "3D環繞", "3D推近旋轉"]
PERSON_FX = ["無", "人物描邊", "人物霓虹", "人物發光", "背景黑白", "背景模糊", "背景變暗", "人物放大跳出", "人物殘影"]

_lock = threading.Lock()
_sess = None
_depths: OrderedDict = OrderedDict()


def _session():
    global _sess
    if _sess is None:
        from .ai_local import _ort_session, model_path
        _sess = _ort_session(model_path("midas"))
    return _sess


LAST_ERROR = [""]


def has_depth_model() -> bool:
    from .ai_local import has_model
    return has_model("midas")


def _cache_file(key):
    from .proxy import cache_dir
    d = os.path.join(cache_dir(), "depth_v1")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, hashlib.md5(key.encode("utf-8")).hexdigest() + ".npy")


def depth_of(rgb: np.ndarray) -> np.ndarray:
    """回傳 0~1 的遠近圖（1 = 最近），大小跟 rgb 一樣。"""
    sess = _session()
    inp = sess.get_inputs()[0]
    h, w = rgb.shape[:2]
    size = 256
    x = _acc.resize(rgb, (size, size), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
    x = x.transpose(2, 0, 1)[None]
    with _lock:
        out = sess.run(None, {inp.name: x})[0]
    d = np.squeeze(out).astype(np.float32)
    lo, hi = np.percentile(d, 2), np.percentile(d, 98)
    d = np.clip((d - lo) / max(1e-6, hi - lo), 0, 1)
    d = _acc.resize(d, (w, h), interpolation=cv2.INTER_CUBIC)
    # 平滑一點（邊緣才不會撕裂），但保留前景輪廓
    d = cv2.bilateralFilter(d, 9, 0.1, 9)
    return np.clip(d, 0, 1)


def depth_for(path: str, rgb: np.ndarray) -> np.ndarray | None:
    """照片的遠近圖（記在記憶體與硬碟，同一張只算一次）。模型還沒下載就回傳 None。"""
    if not has_depth_model():
        return None
    key = f"{path}|{os.path.getmtime(path) if os.path.exists(path) else 0}"
    k2 = (key, rgb.shape[:2])
    if k2 in _depths:
        _depths.move_to_end(k2)
        return _depths[k2]
    f = _cache_file(key)
    d = None
    if os.path.exists(f):
        try:
            d = np.load(f)
        except Exception:
            d = None
    if d is None:
        try:
            d = depth_of(rgb)
        except Exception as ex:
            LAST_ERROR[0] = f"depth: {type(ex).__name__}: {ex}"[:300]
            return None
        try:
            np.save(f, _acc.resize(d, (min(1024, d.shape[1]), int(min(1024, d.shape[1]) * d.shape[0] / d.shape[1]))))
        except Exception as ex:
            LAST_ERROR[0] = f"depth save: {ex}"[:300]
    if d.shape[:2] != rgb.shape[:2]:
        d = _acc.resize(d, (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_LINEAR)
    _depths[k2] = d
    while len(_depths) > 12:
        _depths.popitem(last=False)
    return d


def photo3d(rgb: np.ndarray, depth: np.ndarray, mode: str, u: float, amount: float = 1.0) -> np.ndarray:
    """3D 照片：u = 0~1 進度。近的地方動得多、遠的動得少（視差）。"""
    h, w = rgb.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w / 2, h / 2
    dn = depth.astype(np.float32)
    a = amount
    u = float(np.clip(u, 0, 1))
    e = u * u * (3 - 2 * u)              # 慢進慢出
    zoom = np.ones_like(dn)
    dx = np.zeros_like(dn)
    dy = np.zeros_like(dn)
    base = 1.04                           # 先稍微放大，邊緣才不會露出
    if mode in ("3D推近", "3D推近旋轉"):
        zoom = base + a * e * (0.05 + 0.22 * dn)
    elif mode == "3D拉遠":
        zoom = base + a * (1 - e) * (0.05 + 0.22 * dn)
    elif mode == "3D左右":
        dx = a * (e - 0.5) * w * 0.07 * (dn - 0.35)
        zoom = base + 0.06 * a * np.ones_like(dn)
    elif mode == "3D上下":
        dy = a * (e - 0.5) * h * 0.07 * (dn - 0.35)
        zoom = base + 0.06 * a * np.ones_like(dn)
    elif mode == "3D環繞":
        ang = e * np.pi * 2
        dx = a * np.cos(ang) * w * 0.035 * (dn - 0.35)
        dy = a * np.sin(ang) * h * 0.035 * (dn - 0.35)
        zoom = base + 0.08 * a + 0.05 * a * dn
    mx = cx + (xx - cx) / zoom - dx
    my = cy + (yy - cy) / zoom - dy
    if mode == "3D推近旋轉":
        r = np.deg2rad(a * 3.0 * (e - 0.5))
        c, s = np.cos(r), np.sin(r)
        mx, my = cx + (mx - cx) * c - (my - cy) * s, cy + (mx - cx) * s + (my - cy) * c
    return _acc.remap(rgb, mx.astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR,
                     borderMode=cv2.BORDER_REFLECT)


# ---------------------------------------------------------------- 人物特效
def person_fx(rgb: np.ndarray, alpha: np.ndarray, mode: str, lt: float, color: str = "#FFFFFF") -> np.ndarray:
    """alpha：0~255 的人物遮罩（AI 分出來的）。"""
    if alpha is None or mode == "無":
        return rgb
    h, w = rgb.shape[:2]
    a = alpha.astype(np.float32) / 255.0
    k = max(2, int(min(h, w) * 0.012))
    out = rgb.astype(np.float32)
    if mode in ("人物描邊", "人物霓虹", "人物發光"):
        bin_ = (alpha > 127).astype(np.uint8)
        dil = cv2.dilate(bin_, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1, 2 * k + 1)))
        ring = (dil.astype(np.float32) - bin_.astype(np.float32)).clip(0, 1)
        ring = _acc.GaussianBlur(ring, (0, 0), max(1, k * 0.3))
        if mode == "人物描邊":
            col = np.array(_rgb(color), np.float32)
            out = out * (1 - ring[..., None]) + col * ring[..., None]
        elif mode == "人物霓虹":
            hue = int((lt * 60) % 180)
            col = cv2.cvtColor(np.uint8([[[hue, 255, 255]]]), cv2.COLOR_HSV2RGB)[0, 0].astype(np.float32)
            glow = _acc.GaussianBlur(ring, (0, 0), k * 2.2)
            pulse = 0.75 + 0.25 * np.sin(lt * 6)
            out = out + col * (glow[..., None] * 1.8 * pulse)
            out = out * (1 - ring[..., None]) + np.minimum(255, col * 0.6 + 120) * ring[..., None]
        else:
            col = np.array(_rgb(color if color.upper() != "#FFFFFF" else "#FFE9A8"), np.float32)
            glow = _acc.GaussianBlur(dil.astype(np.float32), (0, 0), k * 4)
            out = out + col * (glow[..., None] * (1 - a[..., None]) * 0.9)
        return np.clip(out, 0, 255).astype(np.uint8)
    if mode == "背景黑白":
        g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        gray = cv2.cvtColor(g, cv2.COLOR_GRAY2RGB).astype(np.float32)
        return (out * a[..., None] + gray * (1 - a[..., None])).astype(np.uint8)
    if mode == "背景模糊":
        bl = _acc.GaussianBlur(rgb, (0, 0), max(4, w / 90)).astype(np.float32)
        return (out * a[..., None] + bl * (1 - a[..., None])).astype(np.uint8)
    if mode == "背景變暗":
        return (out * (a[..., None] + (1 - a[..., None]) * 0.35)).astype(np.uint8)
    if mode == "人物放大跳出":
        s = 1.0 + 0.1 * min(1.0, lt / 0.4)
        M = np.float32([[s, 0, w / 2 - s * w / 2], [0, s, h - s * h]])     # 從底部中間放大
        big = _acc.warpAffine(rgb, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        ba = _acc.warpAffine(alpha, M, (w, h)).astype(np.float32) / 255.0
        bg = out * 0.55
        sh = _acc.GaussianBlur(ba, (0, 0), k * 3)[..., None]
        bg = bg * (1 - sh * 0.5)
        return np.clip(big * ba[..., None] + bg * (1 - ba[..., None]), 0, 255).astype(np.uint8)
    if mode == "人物殘影":
        acc = out * (1 - a[..., None])
        res = out.copy()
        for i, off in enumerate((-0.03, 0.03)):
            M = np.float32([[1, 0, w * off * (0.6 + 0.4 * np.sin(lt * 5))], [0, 1, 0]])
            sh = _acc.warpAffine(rgb, M, (w, h)).astype(np.float32)
            sa = _acc.warpAffine(alpha, M, (w, h)).astype(np.float32)[..., None] / 255.0 * 0.4
            res = res * (1 - sa) + sh * sa
        return np.clip(res * (1 - a[..., None]) + out * a[..., None], 0, 255).astype(np.uint8)
    return rgb


def _rgb(hexs):
    hexs = (hexs or "#FFFFFF").lstrip("#")
    try:
        return tuple(int(hexs[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return (255, 255, 255)
