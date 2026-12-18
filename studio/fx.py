"""濾鏡、調色、特效、轉場、混合模式。全部用 numpy / OpenCV 做。

圖層格式：rgb (H,W,3) uint8 + alpha (H,W) uint8 或 None（不透明）。
"""
from __future__ import annotations

import math
from functools import lru_cache

import cv2

from . import accel as _acc
import numpy as np

# ---------------------------------------------------------------- 濾鏡預設
# 每個濾鏡 = 一組調色參數 + 可選的特殊處理
FILTERS: dict[str, dict] = {
    "無": {},
    "鮮豔": {"saturation": 0.35, "contrast": 0.12},
    "柔和": {"contrast": -0.15, "saturation": -0.1, "brightness": 0.04},
    "暖陽": {"temperature": 0.35, "saturation": 0.1, "brightness": 0.03},
    "冷調": {"temperature": -0.35, "saturation": -0.05},
    "電影感": {"special": "teal_orange", "contrast": 0.15, "saturation": -0.05},
    "日系清新": {"brightness": 0.08, "contrast": -0.12, "saturation": -0.15, "temperature": -0.1, "shadows": 0.25},
    "復古": {"special": "sepia", "contrast": 0.05},
    "懷舊褪色": {"special": "fade", "saturation": -0.3, "temperature": 0.15},
    "黑白": {"special": "gray"},
    "高對比黑白": {"special": "gray", "contrast": 0.45},
    "高對比": {"contrast": 0.35, "saturation": 0.1},
    "黃昏": {"temperature": 0.5, "tint": 0.12, "contrast": 0.1, "highlights": -0.1},
    "夜景": {"temperature": -0.25, "contrast": 0.2, "brightness": -0.06, "saturation": 0.15},
    "粉彩": {"tint": 0.2, "brightness": 0.06, "contrast": -0.2, "saturation": -0.15},
    "LOMO": {"saturation": 0.3, "contrast": 0.25, "vignette": 0.7},
    "森林": {"tint": -0.18, "saturation": 0.15, "contrast": 0.08},
    "美食": {"temperature": 0.18, "saturation": 0.3, "brightness": 0.04, "sharpen": 0.3},
    "人像美顏": {"special": "smooth", "brightness": 0.05, "temperature": 0.08},
    "底片": {"special": "film", "contrast": 0.08},
    "賽博龐克": {"special": "cyber", "contrast": 0.2, "saturation": 0.3},
}

from .fx2 import FILTERS2, FILTER_CATS, EFFECTS2, TRANSITIONS2, transition2, apply_effect2, special2  # noqa: E402

FILTERS.update(FILTERS2)

EFFECTS = ["無", "老電影", "故障", "VHS 錄影帶", "夢幻光暈", "素描", "卡通", "油畫", "霓虹邊緣", "負片",
           "像素化", "鏡像對稱", "震動", "閃白開場", "心跳縮放", "雪花", "下雨", "熱成像", "四宮格", "邊框模糊"] + EFFECTS2
from .fx3 import PULSES as _PULSES  # noqa: E402
EFFECTS = EFFECTS + [n for n in _PULSES if n not in EFFECTS]     # 「節拍縮放」兩邊都有，清單只列一次（效果不變）

TRANSITIONS = ["無", "淡入淡出", "黑場過渡", "白場過渡", "閃白", "左滑入", "右滑入", "上滑入", "下滑入",
               "向左推", "向右推", "向上推", "向下推", "左擦除", "右擦除", "圓形展開", "圓形收合", "菱形展開",
               "放大進入", "縮小進入", "旋轉進入", "模糊過渡", "百葉窗", "像素溶解", "顆粒溶解", "對角擦除",
               "水平開門", "垂直開門", "故障過渡", "縮放模糊"] + TRANSITIONS2 + ["撕紙", "穿越照片", "相機快門", "條帶分屏"]
from .fx4 import TRANSITIONS4, transition4  # noqa: E402
TRANSITIONS += TRANSITIONS4

BLENDS = ["一般", "濾色", "疊加", "正片疊底", "變亮", "變暗", "柔光", "加亮", "差異"]

MASKS = ["無", "圓形", "橢圓", "圓角矩形", "矩形", "愛心", "星形", "菱形", "上下漸層", "左右漸層", "電影寬螢幕"]

MOTIONS = ["無", "慢慢放大", "慢慢縮小", "左移", "右移", "上移", "下移", "左上放大", "右下放大", "搖晃", "呼吸"]

TEXT_ANIMS_IN = ["無", "淡入", "卡拉OK填色", "逐字跳色", "打字機", "彈出", "左滑入", "右滑入", "上滑入", "下滑入", "放大出現", "縮小出現",
                 "模糊淡入", "逐字出現", "旋轉進入"]
TEXT_ANIMS_OUT = ["無", "淡出", "彈出", "左滑出", "右滑出", "上滑出", "下滑出", "放大消失", "縮小消失", "模糊淡出"]
# 影片、照片、貼圖的進出場動畫
CLIP_ANIMS_IN = ["無", "淡入", "放大出現", "縮小出現", "左滑入", "右滑入", "上滑入", "下滑入", "模糊淡入", "旋轉進入", "彈出"]
CLIP_ANIMS_OUT = ["無", "淡出", "放大消失", "縮小消失", "左滑出", "右滑出", "上滑出", "下滑出", "模糊淡出", "彈出"]


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = (h or "#000000").lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return 0, 0, 0


# ---------------------------------------------------------------- 調色
def clip_color_params(c) -> dict:
    """片段最後的調色參數 = 濾鏡預設 × 強度 + 手動調整"""
    pre = FILTERS.get(c.filter, {})
    a = max(0.0, min(1.5, c.filter_amount))
    out = {}
    for k in ("brightness", "contrast", "saturation", "temperature", "tint", "highlights", "shadows",
              "sharpen", "blur", "vignette", "grain"):
        out[k] = pre.get(k, 0.0) * a + getattr(c, k, 0.0)
    out["pdenoise"] = float(getattr(c, "pdenoise", 0.0) or 0.0)
    out["special"] = pre.get("special")
    out["special_amount"] = a
    return out


def needs_color(prm: dict) -> bool:
    return bool(prm.get("special")) or any(abs(prm[k]) > 1e-3 for k in prm if k not in ("special", "special_amount"))


@lru_cache(maxsize=256)
def _lut(brightness, contrast, highlights, shadows, temperature, tint):
    x = np.arange(256, dtype=np.float32) / 255.0
    # 亮部 / 暗部
    if shadows:
        x = x + shadows * 0.5 * (1 - x) ** 2 * x * 4 * 0.5
    if highlights:
        x = x + highlights * 0.5 * x ** 2 * (1 - x) * 4 * 0.5
    x = x + brightness * 0.4
    if contrast:
        k = math.tan((min(0.95, max(-0.95, contrast)) + 1) * math.pi / 4)
        x = (x - 0.5) * k + 0.5
    r = x + temperature * 0.12 + tint * 0.04
    g = x - tint * 0.10
    b = x - temperature * 0.12 + tint * 0.04
    lut = np.stack([r, g, b], axis=1)
    return np.clip(lut * 255.0, 0, 255).astype(np.uint8)


@lru_cache(maxsize=8)
def _vig06(h, w):
    return (_vignette_mask(h, w) ** 0.6).astype(np.float32)


@lru_cache(maxsize=16)
def _vignette_mask(h, w):
    y, x = np.ogrid[-1:1:complex(0, h), -1:1:complex(0, w)]
    d = np.sqrt(x * x + y * y) / math.sqrt(2)
    return np.clip(1 - d ** 2.2, 0, 1).astype(np.float32)


def apply_color(img: np.ndarray, prm: dict, t: float = 0.0) -> np.ndarray:
    if not needs_color(prm):
        return img
    sp = prm.get("special")
    out = img
    if prm.get("pdenoise", 0.0) > 0.01:              # 降噪要在調色、銳利之前（不然顆粒會被對比放大）
        out = denoise_img(out, prm["pdenoise"])
    if sp:
        out = _special(out, sp, prm.get("special_amount", 1.0))
    if any(abs(prm[k]) > 1e-3 for k in ("brightness", "contrast", "highlights", "shadows", "temperature", "tint")):
        lut = _lut(round(prm["brightness"], 3), round(prm["contrast"], 3), round(prm["highlights"], 3),
                   round(prm["shadows"], 3), round(prm["temperature"], 3), round(prm["tint"], 3))
        out = np.dstack([cv2.LUT(out[:, :, i], lut[:, i]) for i in range(3)])
    s = prm["saturation"]
    if abs(s) > 1e-3:
        gray = cv2.cvtColor(out, cv2.COLOR_RGB2GRAY)
        gray3 = cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB)
        out = cv2.addWeighted(out, 1 + s, gray3, -s, 0)
    if prm["blur"] > 0.01:
        k = prm["blur"] * max(out.shape[:2]) * 0.02
        out = _acc.GaussianBlur(out, (0, 0), max(0.5, k))
    if prm["sharpen"] > 0.01:
        bl = _acc.GaussianBlur(out, (0, 0), 1.6)
        out = cv2.addWeighted(out, 1 + prm["sharpen"] * 1.5, bl, -prm["sharpen"] * 1.5, 0)
    if prm["vignette"] > 0.01:
        m = _vignette_mask(*out.shape[:2])
        m = 1 - prm["vignette"] * (1 - m)
        out = (out.astype(np.float32) * m[:, :, None]).astype(np.uint8)
    if prm["grain"] > 0.01:
        noise = np.random.default_rng(int(t * 1000)).normal(0, 25 * prm["grain"], out.shape[:2]).astype(np.float32)
        out = np.clip(out.astype(np.float32) + noise[:, :, None], 0, 255).astype(np.uint8)
    return out


def denoise_img(img: np.ndarray, a: float) -> np.ndarray:
    """畫面降噪（v4.6）：夜景、暗處高感光拍出來的顆粒。a = 0~1 強度。
    顏色雜訊（紅紅綠綠的斑點）：色彩通道縮成一半再模糊放大（人眼對顏色細節不敏感，幾乎看不出變軟）；
    亮度雜訊：雙邊濾波（只平均顏色接近的鄰居，邊緣、文字不糊）。1080p 約 70ms，比 NL-means 快 20 倍、效果更好。"""
    a = max(0.0, min(1.0, float(a)))
    h, w = img.shape[:2]
    if a < 0.01 or min(h, w) < 8:
        return img
    y = cv2.cvtColor(np.ascontiguousarray(img[:, :, :3]), cv2.COLOR_RGB2YCrCb)
    c = cv2.resize(y[:, :, 1:], (max(2, w // 2), max(2, h // 2)), interpolation=cv2.INTER_AREA)
    c = cv2.GaussianBlur(c, (0, 0), 1.0 + 1.5 * a)
    c = cv2.resize(c, (w, h), interpolation=cv2.INTER_LINEAR)
    k = max(h, w) / 1920.0                               # 預覽是小畫面：空間範圍跟著縮，看起來才一樣
    l = cv2.bilateralFilter(y[:, :, 0], 0, 12.0 + 16.0 * a, max(0.6, (1.2 + 1.3 * a) * k))
    return cv2.cvtColor(np.dstack([l, c]), cv2.COLOR_YCrCb2RGB)


def _special(img, sp, a):
    r = special2(img, sp, a)
    if r is not None:
        return r
    if sp == "gray":
        g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
        g3 = cv2.cvtColor(g, cv2.COLOR_GRAY2RGB)
        return cv2.addWeighted(g3, min(1, a), img, 1 - min(1, a), 0)
    if sp == "sepia":
        k = np.array([[0.393, 0.769, 0.189], [0.349, 0.686, 0.168], [0.272, 0.534, 0.131]], np.float32)
        s = np.clip(img.astype(np.float32) @ k.T, 0, 255).astype(np.uint8)
        return cv2.addWeighted(s, min(1, a), img, 1 - min(1, a), 0)
    if sp == "fade":
        f = img.astype(np.float32) * 0.82 + 30
        return np.clip(f, 0, 255).astype(np.uint8)
    if sp == "teal_orange":
        f = img.astype(np.float32)
        lum = f.mean(axis=2, keepdims=True) / 255.0
        teal = np.array([0, 25, 35], np.float32)
        orange = np.array([35, 12, -15], np.float32)
        f = f + (teal * (1 - lum) + orange * lum) * a
        return np.clip(f, 0, 255).astype(np.uint8)
    if sp == "smooth":
        sm = cv2.bilateralFilter(img, 9, 40, 9)
        return cv2.addWeighted(sm, 0.7 * min(1, a), img, 1 - 0.7 * min(1, a), 0)
    if sp == "film":
        f = img.astype(np.float32)
        f[:, :, 1] *= 1.02
        f[:, :, 2] = f[:, :, 2] * 0.92 + 14
        f = f * 0.9 + 12
        return np.clip(f, 0, 255).astype(np.uint8)
    if sp == "cyber":
        f = img.astype(np.float32)
        lum = f.mean(axis=2) / 255.0
        f[:, :, 0] += 40 * lum * a
        f[:, :, 2] += 60 * (1 - lum) * a
        f[:, :, 1] *= 0.85
        return np.clip(f, 0, 255).astype(np.uint8)
    return img


# ---------------------------------------------------------------- 特效
def apply_effect(img: np.ndarray, name: str, lt: float, dur: float) -> np.ndarray:
    if not name or name == "無":
        return img
    if min(img.shape[:2]) < 16:
        # 很小的畫面（縮圖、縮到很小的子母畫面）：有些特效會算不出來，出錯就照原樣
        try:
            out = _apply_effect(img, name, lt, dur)
            return out if out.shape == img.shape else img
        except Exception:
            return img
    return _apply_effect(img, name, lt, dur)


def _apply_effect(img: np.ndarray, name: str, lt: float, dur: float) -> np.ndarray:
    r2 = apply_effect2(img, name, lt, dur)
    if r2 is not None:
        return r2
    from .fx3 import apply_effect3
    r3 = apply_effect3(img, name, lt, dur)
    if r3 is not None:
        return r3
    h, w = img.shape[:2]
    rng = np.random.default_rng(int(lt * 30) + 7)
    if name == "老電影":
        from .fx2 import noise_field
        g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)
        g *= (0.92 + 0.08 * rng.random())
        g += noise_field(h, w, int(lt * 30) + 7) * 14
        for _ in range(rng.integers(0, 3)):
            x = int(rng.integers(0, w))
            g[:, x:x + max(1, w // 500)] = 220 / 1.07
        g *= _vig06(h, w)
        out = np.empty((h, w, 3), np.uint8)
        for ch, k in enumerate((1.07, 0.95, 0.78)):
            out[..., ch] = np.clip(g * k, 0, 255)
        return out
    if name == "故障":
        out = img.copy()
        sh = int(w * 0.012 * (1 + math.sin(lt * 23)))
        out[:, :, 0] = np.roll(img[:, :, 0], sh, axis=1)
        out[:, :, 2] = np.roll(img[:, :, 2], -sh, axis=1)
        if rng.random() < 0.5:
            for _ in range(3):
                y = int(rng.integers(0, h))
                hh = int(rng.integers(2, max(3, h // 20)))
                out[y:y + hh] = np.roll(out[y:y + hh], int(rng.integers(-w // 15, w // 15)), axis=1)
        return out
    if name == "VHS 錄影帶":
        from .fx2 import noise_field
        out = img.astype(np.float32)
        out[:, :, 0] = np.roll(out[:, :, 0], max(1, w // 300), axis=1)
        out[::2] *= 0.85
        out += noise_field(h, w, int(lt * 30) + 7)[..., None] * 8
        y = int((lt * 0.3 % 1) * h)
        out[y:y + h // 40] += 30
        out[:, :, 2] *= 1.05
        return np.clip(out, 0, 255).astype(np.uint8)
    if name == "夢幻光暈":
        bl = _acc.big_blur(img, max(2, w / 80))
        return cv2.addWeighted(img, 0.75, cv2.max(img, bl), 0.45, 0)
    if name == "素描":
        g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
        inv = 255 - g
        bl = _acc.GaussianBlur(inv, (0, 0), max(2, w / 160))
        sk = cv2.divide(g, 255 - bl, scale=256)
        return cv2.cvtColor(sk, cv2.COLOR_GRAY2RGB)
    if name == "卡通":
        k = 2 if w <= 960 else 3                 # 大畫面在小一點的圖上磨平顏色（色塊本來就平，看不出差別）
        small = _acc.resize(img, (w // k, h // k), interpolation=cv2.INTER_AREA)
        for _ in range(2):
            small = cv2.bilateralFilter(small, 9 if k == 2 else 7, 60, 9 if k == 2 else 6)
        col = _acc.resize(small, (w, h))
        g = cv2.medianBlur(cv2.cvtColor(img, cv2.COLOR_RGB2GRAY), 5)
        edge = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 9, 4)
        col = (col // 32) * 32 + 16
        return cv2.bitwise_and(col, col, mask=edge)
    if name == "油畫":
        small = _acc.resize(img, (w // 3, h // 3))
        st = cv2.edgePreservingFilter(small, flags=1, sigma_s=50, sigma_r=0.45)
        return _acc.resize(st, (w, h), interpolation=cv2.INTER_LINEAR)
    if name == "霓虹邊緣":
        g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
        e = cv2.Canny(g, 60, 140)
        e = cv2.dilate(e, None)
        glow = _acc.GaussianBlur(e, (0, 0), 3)
        hue = int(lt * 40) % 180
        col = cv2.cvtColor(np.uint8([[[hue, 255, 255]]]), cv2.COLOR_HSV2RGB)[0, 0]
        out = (img.astype(np.float32) * 0.25)
        out += (np.maximum(e, glow)[:, :, None].astype(np.float32) / 255.0) * col
        return np.clip(out, 0, 255).astype(np.uint8)
    if name == "負片":
        return 255 - img
    if name == "像素化":
        k = max(4, w // 60)
        sm = _acc.resize(img, (max(1, w // k), max(1, h // k)), interpolation=cv2.INTER_AREA)
        return _acc.resize(sm, (w, h), interpolation=cv2.INTER_NEAREST)
    if name == "鏡像對稱":
        out = img.copy()
        rw = w - w // 2
        out[:, w // 2:] = img[:, :rw][:, ::-1]
        return out
    if name == "震動":
        dx, dy = int(math.sin(lt * 47) * w * 0.012), int(math.cos(lt * 39) * h * 0.012)
        M = np.float32([[1.03, 0, dx - w * 0.015], [0, 1.03, dy - h * 0.015]])
        return _acc.warpAffine(img, M, (w, h), borderMode=cv2.BORDER_REFLECT)
    if name == "閃白開場":
        if lt < 0.4:
            a = 1 - lt / 0.4
            return cv2.addWeighted(img, 1 - a, np.full_like(img, 255), a, 0)
        return img
    if name == "心跳縮放":
        p = (lt % 0.8) / 0.8
        z = 1 + 0.06 * math.exp(-p * 6)
        M = cv2.getRotationMatrix2D((w / 2, h / 2), 0, z)
        return _acc.warpAffine(img, M, (w, h), borderMode=cv2.BORDER_REFLECT)
    if name in ("雪花", "下雨"):
        out = img.copy()
        r2 = np.random.default_rng(3)
        n = 220 if name == "雪花" else 320
        xs = r2.random(n) * w
        ys0 = r2.random(n) * h
        sp = (0.15 + r2.random(n) * 0.25) * (1 if name == "雪花" else 4)
        ys = (ys0 + lt * sp * h) % h
        if name == "雪花":
            xs = (xs + np.sin(lt * 2 + ys0) * w * 0.01) % w
            for x, y, s in zip(xs, ys, sp):
                cv2.circle(out, (int(x), int(y)), max(1, int(w / 500 * (1 + s * 4))), (255, 255, 255), -1, cv2.LINE_AA)
        else:
            ln = h / 30
            for x, y in zip(xs, ys):
                cv2.line(out, (int(x), int(y)), (int(x - ln * 0.2), int(y + ln)), (200, 210, 230), 1, cv2.LINE_AA)
            out = cv2.addWeighted(out, 0.9, img, 0.1, -8)
        return out
    if name == "熱成像":
        g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
        return cv2.cvtColor(cv2.applyColorMap(g, cv2.COLORMAP_JET), cv2.COLOR_BGR2RGB)
    if name == "四宮格":
        sm = _acc.resize(img, (w // 2, h // 2))
        out = np.empty_like(img)
        out[:h // 2, :w // 2] = sm
        out[:h // 2, w // 2:w // 2 * 2] = sm
        out[h // 2:h // 2 * 2, :w // 2] = sm
        out[h // 2:h // 2 * 2, w // 2:w // 2 * 2] = sm
        return out
    if name == "邊框模糊":
        bl = _acc.GaussianBlur(_acc.resize(img, (w // 8, h // 8)), (0, 0), 3)
        bl = _acc.resize(bl, (w, h))
        sm = _acc.resize(img, (int(w * 0.8), int(h * 0.8)))
        y, x = (h - sm.shape[0]) // 2, (w - sm.shape[1]) // 2
        bl[y:y + sm.shape[0], x:x + sm.shape[1]] = sm
        return bl
    return img


# ---------------------------------------------------------------- 去背
def chroma_alpha(img: np.ndarray, color_hex: str, tol: float) -> np.ndarray:
    r, g, b = hex_rgb(color_hex)
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
    key = cv2.cvtColor(np.uint8([[[r, g, b]]]), cv2.COLOR_RGB2HSV)[0, 0].astype(int)
    dh = int(10 + tol * 40)
    lo = np.array([max(0, key[0] - dh), int(40 + (1 - tol) * 60), 40])
    hi = np.array([min(179, key[0] + dh), 255, 255])
    mask = cv2.inRange(hsv, lo, hi)
    mask = _acc.GaussianBlur(mask, (0, 0), 1.2)
    return 255 - mask


# ---------------------------------------------------------------- 混合
def composite(canvas: np.ndarray, rgb: np.ndarray, alpha: np.ndarray | None, mode: str = "一般",
              opacity: float = 1.0):
    """把圖層疊到畫布上（就地修改 canvas）。常用的混合直接用 8 位元算（cv2.blendLinear，比浮點數快約 3 倍）。"""
    if opacity <= 0.001:
        return
    if mode == "一般" and alpha is None and opacity >= 0.999:
        canvas[:] = rgb
        return
    # 只算有內容的範圍
    if alpha is not None:
        if alpha.dtype != np.uint8:
            alpha = np.clip(alpha, 0, 255).astype(np.uint8)
        x, y, w, h = cv2.boundingRect(np.ascontiguousarray(alpha))
        if w == 0 or h == 0:
            return
        sl = (slice(y, y + h), slice(x, x + w))
        w2 = alpha[sl].astype(np.float32) * (opacity / 255.0)
    else:
        sl = (slice(None), slice(None))
        w2 = np.full(canvas.shape[:2], opacity, np.float32)
    base = np.ascontiguousarray(canvas[sl])
    top = np.ascontiguousarray(rgb[sl])
    if top.dtype != np.uint8:
        top = np.clip(top, 0, 255).astype(np.uint8)
    if mode != "一般":
        top = _blend8(base, top, mode)
    canvas[sl] = cv2.blendLinear(base, top, 1.0 - w2, w2)


def _blend8(b, t, mode):
    """8 位元的混合模式（b、t 都是 uint8）"""
    if mode == "濾色":
        return cv2.bitwise_not(cv2.multiply(cv2.bitwise_not(b), cv2.bitwise_not(t), scale=1 / 255))
    if mode == "正片疊底":
        return cv2.multiply(b, t, scale=1 / 255)
    if mode == "變亮":
        return cv2.max(b, t)
    if mode == "變暗":
        return cv2.min(b, t)
    if mode == "加亮":
        return cv2.add(b, t)
    if mode == "差異":
        return cv2.absdiff(b, t)
    if mode in ("疊加", "柔光"):
        return np.clip(_blend(b.astype(np.float32), t.astype(np.float32), mode), 0, 255).astype(np.uint8)
    return t


def _blend(b, t, mode):
    if mode == "濾色":
        return 255 - cv2.multiply(255 - b, 255 - t, scale=1 / 255)
    if mode == "正片疊底":
        return cv2.multiply(b, t, scale=1 / 255)
    if mode == "疊加":
        return np.where(b < 128, 2 * b * t / 255, 255 - 2 * (255 - b) * (255 - t) / 255)
    if mode == "柔光":
        bb, tt = b / 255, t / 255
        return 255 * ((1 - 2 * tt) * bb * bb + 2 * tt * bb)
    if mode == "變亮":
        return cv2.max(b, t)
    if mode == "變暗":
        return cv2.min(b, t)
    if mode == "加亮":
        return np.minimum(255, b + t)
    if mode == "差異":
        return cv2.absdiff(b, t)
    return t


def ease(p: float) -> float:
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)


def transition(name: str, A, B, p: float, W: int, H: int):
    """A = 前一段（rgb, alpha）或 None；B = 這一段。回傳合成後的 (rgb, alpha)。"""
    if min(W, H) < 16:
        # 很小的畫面：有些轉場算不出來，出錯就改成淡入淡出
        try:
            return _transition(name, A, B, p, W, H)
        except Exception:
            return _transition("淡入淡出", A, B, p, W, H)
    return _transition(name, A, B, p, W, H)


def _transition(name: str, A, B, p: float, W: int, H: int):
    rgbB, aB = B
    aB = aB if aB is not None else np.full((H, W), 255, np.uint8)
    if A is None:
        rgbA = np.zeros((H, W, 3), np.uint8)
        aA = np.zeros((H, W), np.uint8)
    else:
        rgbA, aA = A
        aA = aA if aA is not None else np.full((H, W), 255, np.uint8)
    r2 = transition2(name, rgbA, aA, rgbB, aB, p, W, H)
    if r2 is not None:
        return r2
    r4 = transition4(name, rgbA, aA, rgbB, aB, p, W, H)
    if r4 is not None:
        return r4
    from .signature import transition as _sig_tr
    r3 = _sig_tr(name, rgbA, aA, rgbB, aB, p, W, H)
    if r3 is not None:
        return r3
    e = ease(p)

    def mix(m):          # m: (H,W) float 0~1，B 的比例
        m3 = m[:, :, None]
        rgb = (rgbA.astype(np.float32) * (1 - m3) + rgbB.astype(np.float32) * m3).astype(np.uint8)
        al = (aA.astype(np.float32) * (1 - m) + aB.astype(np.float32) * m).astype(np.uint8)
        return rgb, al

    def shift(rgb, al, dx, dy):
        M = np.float32([[1, 0, dx], [0, 1, dy]])
        return (_acc.warpAffine(rgb, M, (W, H)), _acc.warpAffine(al, M, (W, H)))

    def over(top, bottom):
        (rt, at), (rb, ab) = top, bottom
        a = at.astype(np.float32)[:, :, None] / 255
        rgb = (rb.astype(np.float32) * (1 - a) + rt.astype(np.float32) * a).astype(np.uint8)
        al = np.maximum(at, ab)
        return rgb, al

    if name in ("淡入淡出", "無"):
        return mix(np.full((H, W), e, np.float32))
    if name in ("黑場過渡", "白場過渡"):
        col = 0 if name == "黑場過渡" else 255
        if p < 0.5:
            k = ease(p * 2)
            rgb = cv2.addWeighted(rgbA, 1 - k, np.full_like(rgbA, col), k, 0)
            return rgb, np.maximum(aA, (aB * k).astype(np.uint8)) if A is not None else (np.full((H, W), int(255 * k), np.uint8))
        k = ease((p - 0.5) * 2)
        rgb = cv2.addWeighted(np.full_like(rgbB, col), 1 - k, rgbB, k, 0)
        return rgb, np.full((H, W), 255, np.uint8) if A is not None else aB
    if name == "閃白":
        r, al = mix(np.full((H, W), e, np.float32))
        flash = max(0.0, 1 - abs(p - 0.5) * 4)
        r = cv2.addWeighted(r, 1 - flash, np.full_like(r, 255), flash, 0)
        return r, al
    if name in ("左滑入", "右滑入", "上滑入", "下滑入"):
        d = {"左滑入": (-W, 0), "右滑入": (W, 0), "上滑入": (0, -H), "下滑入": (0, H)}[name]
        b = shift(rgbB, aB, d[0] * (1 - e), d[1] * (1 - e))
        return over(b, (rgbA, aA))
    if name in ("向左推", "向右推", "向上推", "向下推"):
        d = {"向左推": (-W, 0), "向右推": (W, 0), "向上推": (0, -H), "向下推": (0, H)}[name]
        a = shift(rgbA, aA, d[0] * e, d[1] * e)
        b = shift(rgbB, aB, -d[0] * (1 - e), -d[1] * (1 - e))
        return over(b, a)
    if name in ("左擦除", "右擦除", "對角擦除"):
        xx = np.linspace(0, 1, W, dtype=np.float32)[None, :]
        yy = np.linspace(0, 1, H, dtype=np.float32)[:, None]
        if name == "左擦除":
            f = 1 - xx + 0 * yy
        elif name == "右擦除":
            f = xx + 0 * yy
        else:
            f = (xx + yy) / 2
        soft = 0.06
        m = np.clip((e * (1 + soft) - f) / soft, 0, 1)
        return mix(m)
    if name in ("圓形展開", "圓形收合", "菱形展開"):
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        cx, cy = W / 2, H / 2
        if name == "菱形展開":
            d = (np.abs(xx - cx) / W + np.abs(yy - cy) / H)
            maxd = 1.0
        else:
            d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
            maxd = math.hypot(cx, cy)
        r = (e if name != "圓形收合" else 1 - e) * maxd * 1.02
        edge = maxd * 0.03
        m = np.clip((r - d) / edge, 0, 1)
        if name == "圓形收合":
            m = 1 - m
        return mix(m)
    if name in ("放大進入", "縮小進入", "旋轉進入"):
        if name == "放大進入":
            z, ang = 0.3 + 0.7 * e, 0
        elif name == "縮小進入":
            z, ang = 1.8 - 0.8 * e, 0
        else:
            z, ang = 0.2 + 0.8 * e, (1 - e) * 180
        M = cv2.getRotationMatrix2D((W / 2, H / 2), ang, z)
        rb = _acc.warpAffine(rgbB, M, (W, H))
        ab = (_acc.warpAffine(aB, M, (W, H)).astype(np.float32) * e).astype(np.uint8)
        return over((rb, ab), (rgbA, aA))
    if name in ("模糊過渡", "縮放模糊"):
        k = max(0.1, (1 - abs(p - 0.5) * 2) * W / 40)
        r, al = mix(np.full((H, W), e, np.float32))
        if name == "縮放模糊":
            z = 1 + (1 - abs(p - 0.5) * 2) * 0.15
            M = cv2.getRotationMatrix2D((W / 2, H / 2), 0, z)
            r = _acc.warpAffine(r, M, (W, H), borderMode=cv2.BORDER_REFLECT)
        return _acc.big_blur(r, k), al
    if name == "百葉窗":
        n = 10
        yy = (np.arange(H, dtype=np.float32) % (H / n)) / (H / n)
        m = np.clip((e * 1.05 - yy) / 0.05, 0, 1)[:, None] * np.ones((1, W), np.float32)
        return mix(m)
    if name == "水平開門":
        xx = np.abs(np.linspace(-1, 1, W, dtype=np.float32))[None, :] * np.ones((H, 1), np.float32)
        return mix(np.clip((e * 1.05 - xx) / 0.05, 0, 1))
    if name == "垂直開門":
        yy = np.abs(np.linspace(-1, 1, H, dtype=np.float32))[:, None] * np.ones((1, W), np.float32)
        return mix(np.clip((e * 1.05 - yy) / 0.05, 0, 1))
    if name in ("像素溶解", "顆粒溶解"):
        if name == "像素溶解":
            bs = max(4, W // 48)
            small = np.random.default_rng(11).random((H // bs + 1, W // bs + 1)).astype(np.float32)
            noise = _acc.resize(small, (W, H), interpolation=cv2.INTER_NEAREST)
        else:
            noise = np.random.default_rng(12).random((H, W)).astype(np.float32)
        return mix((noise < e).astype(np.float32))
    if name == "故障過渡":
        r, al = mix(np.full((H, W), float(p > 0.5), np.float32))
        amt = 1 - abs(p - 0.5) * 2
        if amt > 0:
            out = r.copy()
            sh = int(W * 0.05 * amt)
            out[:, :, 0] = np.roll(r[:, :, 0], sh, axis=1)
            out[:, :, 2] = np.roll(r[:, :, 2], -sh, axis=1)
            rng = np.random.default_rng(int(p * 50))
            for _ in range(int(6 * amt)):
                y = int(rng.integers(0, H))
                hh = int(rng.integers(2, max(3, H // 15)))
                out[y:y + hh] = np.roll(out[y:y + hh], int(rng.integers(-W // 8, W // 8)), axis=1)
            r = out
        return r, al
    return mix(np.full((H, W), e, np.float32))


# ---------------------------------------------------------------- 遮罩
def mask_alpha(h: int, w: int, shape: str, size: float, feather: float, invert: bool) -> np.ndarray:
    return _mask_cached(h, w, shape, round(size, 3), round(feather, 3), invert)


@lru_cache(maxsize=32)
def _mask_cached(h, w, shape, size, feather, invert):
    m = np.zeros((h, w), np.uint8)
    cx, cy = w / 2, h / 2
    r = min(w, h) / 2 * size
    if shape == "圓形":
        cv2.circle(m, (int(cx), int(cy)), int(r), 255, -1, cv2.LINE_AA)
    elif shape == "橢圓":
        cv2.ellipse(m, (int(cx), int(cy)), (int(w / 2 * size), int(h / 2 * size)), 0, 0, 360, 255, -1, cv2.LINE_AA)
    elif shape in ("矩形", "圓角矩形"):
        x0, y0 = int(cx - w / 2 * size), int(cy - h / 2 * size)
        x1, y1 = int(cx + w / 2 * size), int(cy + h / 2 * size)
        if shape == "矩形":
            cv2.rectangle(m, (x0, y0), (x1, y1), 255, -1)
        else:
            rr = int(min(w, h) * 0.08)
            cv2.rectangle(m, (x0 + rr, y0), (x1 - rr, y1), 255, -1)
            cv2.rectangle(m, (x0, y0 + rr), (x1, y1 - rr), 255, -1)
            for (px, py) in ((x0 + rr, y0 + rr), (x1 - rr, y0 + rr), (x0 + rr, y1 - rr), (x1 - rr, y1 - rr)):
                cv2.circle(m, (px, py), rr, 255, -1, cv2.LINE_AA)
    elif shape == "愛心":
        t = np.linspace(0, 2 * np.pi, 200)
        x = 16 * np.sin(t) ** 3
        y = -(13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t))
        k = r / 17
        pts = np.stack([cx + x * k, cy + y * k + r * 0.1], 1).astype(np.int32)
        cv2.fillPoly(m, [pts], 255, cv2.LINE_AA)
    elif shape == "星形":
        pts = []
        for i in range(10):
            a = -np.pi / 2 + i * np.pi / 5
            rr = r if i % 2 == 0 else r * 0.45
            pts.append((cx + rr * np.cos(a), cy + rr * np.sin(a)))
        cv2.fillPoly(m, [np.array(pts, np.int32)], 255, cv2.LINE_AA)
    elif shape == "菱形":
        pts = np.array([(cx, cy - h / 2 * size), (cx + w / 2 * size, cy), (cx, cy + h / 2 * size), (cx - w / 2 * size, cy)],
                       np.int32)
        cv2.fillPoly(m, [pts], 255, cv2.LINE_AA)
    elif shape == "上下漸層":
        g = np.clip((np.linspace(0, 1, h) - (1 - size)) / max(0.05, feather + 0.05), 0, 1)
        m = np.repeat((g * 255).astype(np.uint8)[:, None], w, axis=1)
        return 255 - m if invert else m
    elif shape == "左右漸層":
        g = np.clip((np.linspace(0, 1, w) - (1 - size)) / max(0.05, feather + 0.05), 0, 1)
        m = np.repeat((g * 255).astype(np.uint8)[None, :], h, axis=0)
        return 255 - m if invert else m
    elif shape == "電影寬螢幕":
        bar = int(h * (1 - min(1.0, size)) / 2)
        m[:] = 255
        m[:bar] = 0
        m[h - bar:] = 0
        return 255 - m if invert else m
    else:
        m[:] = 255
    if feather > 0.005:
        k = max(1.0, feather * min(w, h) * 0.25)
        m = _acc.GaussianBlur(m, (0, 0), k)
    return 255 - m if invert else m
