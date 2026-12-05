"""招牌鏡頭（v3.0）：剪映熱門範本裡讓人「哇」的那一下。

每個片段可以設 Clip.sig（名稱）、Clip.sig_text（字）、Clip.sig_t（定格 / 出現的位置 0~1）、Clip.sig_n（分格數）。
引擎在片段放好位置以後呼叫 apply()，拿到整張畫布大小的 (rgb, alpha) 再加工。
需要人物遮罩的（字在人物後面、定格人物介紹、雜誌封面、人物分身）用 AI 人像去背；沒有模型時退回不分人物的版本。

另外加 4 個轉場：撕紙、穿越照片、相機快門、條帶分屏（接在 fx.transition 後面）。
"""
from __future__ import annotations

import math

import cv2

from . import accel as _acc
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

NAMES = ["無", "字在人物後面", "定格人物介紹", "拍立得掉落", "雜誌封面", "手機畫面框", "分屏卡點", "人物分身",
         "寬銀幕開場"]
NEEDS_PERSON = {"字在人物後面", "定格人物介紹", "雜誌封面", "人物分身"}
DEFAULT_TEXT = {"字在人物後面": "SUMMER", "定格人物介紹": "主角登場", "拍立得掉落": "美好的一天",
                "雜誌封面": "VOGUE", "手機畫面框": "今天的心情", "寬銀幕開場": "我們的故事"}
TRANSITIONS = ["撕紙", "穿越照片", "相機快門", "條帶分屏"]


def _e(p):            # 慢進慢出
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)


def _back(p, s=1.6):  # 超過一點再回來
    p = max(0.0, min(1.0, p)) - 1
    return p * p * ((s + 1) * p + s) + 1


def _font(size, kind="title"):
    from . import fonts
    f = {"title": fonts.TITLE, "latin": fonts.LATIN_DISPLAY, "hand": fonts.HAND, "serif": fonts.CINEMA}.get(kind,
                                                                                                         fonts.TITLE)
    try:
        return fonts.truetype(f(), size)
    except Exception:
        from .text import _font as tf, default_font
        return tf(default_font(True), size)


def _is_latin(s):
    return all(ord(ch) < 0x2E80 for ch in s)


def _fit_size(text, kind, max_w, max_h):
    """讓字剛好放進 max_w 寬、max_h 高的字級。"""
    f = _font(100, kind)
    im = Image.new("L", (10, 10))
    d = ImageDraw.Draw(im)
    l, t, r, b = d.textbbox((0, 0), text, font=f)
    w, h = max(1, r - l), max(1, b - t)
    return max(8, int(100 * min(max_w / w, max_h / h)))


def _text_layer(text, W, H, size, color=(255, 255, 255), kind=None, stroke=0, stroke_color=(0, 0, 0), y=0.5,
                spacing=0, fit_w=None):
    """整張畫布大小的 RGBA 文字層（置中）。fit_w = 最寬佔畫面寬度的比例。"""
    kind = kind or ("latin" if _is_latin(text) else "title")
    if fit_w:
        size = min(size, _fit_size(text, kind, W * fit_w, H * 0.6))
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = _font(max(8, int(size)), kind)
    if spacing:
        # 字距：一個字一個字畫
        ws = [d.textlength(ch, font=f) for ch in text]
        total = sum(ws) + spacing * (len(text) - 1)
        x = W / 2 - total / 2
        for ch, w in zip(text, ws):
            d.text((x, H * y), ch, font=f, fill=color + (255,), anchor="lm", stroke_width=stroke,
                   stroke_fill=stroke_color)
            x += w + spacing
    else:
        d.text((W / 2, H * y), text, font=f, fill=color + (255,), anchor="mm", stroke_width=stroke,
               stroke_fill=stroke_color)
    return np.asarray(im)


def _over(rgb, alpha, layer_rgba, k=1.0):
    a = layer_rgba[:, :, 3:4].astype(np.float32) / 255 * k
    out = (rgb.astype(np.float32) * (1 - a) + layer_rgba[:, :, :3].astype(np.float32) * a).astype(np.uint8)
    if alpha is not None:
        alpha = np.maximum(alpha, (a[:, :, 0] * 255).astype(np.uint8))
    return out, alpha


def _person(eng, rgb, c, lt):
    """人物遮罩 0~255（畫布大小）；沒有模型或失敗回傳 None。"""
    try:
        from .ai_local import has_model
        if not has_model("u2netp"):
            return None
        m = eng._segment(rgb, c if c.kind == "video" else None, lt)
        if m is None:
            return None
        if m.shape[:2] != rgb.shape[:2]:
            m = _acc.resize(m, (rgb.shape[1], rgb.shape[0]))
        return m if m.max() > 40 else None
    except Exception:
        return None


def freeze_time(c, lt):
    """定格人物介紹：過了定格點，影片停在那一格。"""
    if getattr(c, "sig", "無") == "定格人物介紹" and c.kind == "video":
        return min(lt, c.dur * max(0.1, min(0.9, c.sig_t)))
    return lt


# ---------------------------------------------------------------- 主入口
def apply(eng, c, t, lay):
    name = getattr(c, "sig", "無")
    if not name or name == "無":
        return lay
    rgb, alpha = lay[0], lay[1]
    W, H = eng.W, eng.H
    lt = t - c.start
    u = lt / max(0.05, c.dur)
    text = (c.sig_text or DEFAULT_TEXT.get(name, "")).strip()
    fn = _FX.get(name)
    if fn is None:
        return lay
    try:
        out = fn(eng, c, rgb.copy(), alpha, lt, u, W, H, text)
    except Exception:
        import traceback
        traceback.print_exc()
        return lay
    return (out[0], out[1]) + tuple(lay[2:])


_FX = {}


def _fx(name):
    def deco(f):
        _FX[name] = f
        return f
    return deco


@_fx("字在人物後面")
def _text_behind(eng, c, rgb, alpha, lt, u, W, H, text):
    """大字在人和背景之間：字從大到剛好、再慢慢放大；人物蓋在字上面。"""
    pm = _person(eng, rgb, c, lt)
    pin = _e(min(1.0, lt / 0.6))
    base = _fit_size(text, "latin" if _is_latin(text) else "title", W * 0.88, H * 0.42)
    size = base * (1.0 + 0.6 * (1 - pin) + 0.06 * u)
    y = 0.36
    layer = _text_layer(text, W, H, size, (255, 255, 255), y=y)
    # 字稍微帶一點陰影
    sh = _acc.GaussianBlur(layer[:, :, 3], (0, 0), H * 0.01)
    rgb = (rgb.astype(np.float32) * (1 - (sh[:, :, None] / 255.0) * 0.35)).astype(np.uint8)
    out, alpha = _over(rgb, alpha, layer, pin)
    if pm is not None:
        a = (pm.astype(np.float32) / 255)[:, :, None]
        out = (out.astype(np.float32) * (1 - a) + rgb.astype(np.float32) * a).astype(np.uint8)
    return out, alpha


@_fx("定格人物介紹")
def _freeze_intro(eng, c, rgb, alpha, lt, u, W, H, text):
    """影片停住的那一刻：背景變暗變灰、人物白色描邊並放大、名字滑進來、閃一下。"""
    t0 = c.dur * max(0.1, min(0.9, c.sig_t))
    if lt < t0:
        return rgb, alpha
    k = _e(min(1.0, (lt - t0) / 0.35))
    pm = _person(eng, rgb, c, lt)
    gray = cv2.cvtColor(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), cv2.COLOR_GRAY2RGB)
    bg = (gray.astype(np.float32) * (1 - 0.45 * k) * 0.9 + rgb.astype(np.float32) * 0.1).astype(np.uint8)
    out = (rgb.astype(np.float32) * (1 - k) + bg.astype(np.float32) * k).astype(np.uint8)
    if pm is not None:
        z = 1.0 + 0.12 * k
        M = cv2.getRotationMatrix2D((W * 0.5, H * 0.6), 0, z)
        prgb = _acc.warpAffine(rgb, M, (W, H), borderMode=cv2.BORDER_REPLICATE)
        pa = _acc.warpAffine(pm, M, (W, H))
        ring = cv2.dilate(pa, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(3, H // 90),) * 2))
        ring_a = (ring.astype(np.float32) / 255)[:, :, None] * k
        out = (out.astype(np.float32) * (1 - ring_a) + 255 * ring_a).astype(np.uint8)
        a = (pa.astype(np.float32) / 255)[:, :, None]
        out = (out.astype(np.float32) * (1 - a) + prgb.astype(np.float32) * a).astype(np.uint8)
    # 閃白
    fl = max(0.0, 1 - (lt - t0) / 0.18)
    if fl > 0:
        out = (out.astype(np.float32) * (1 - fl * 0.8) + 255 * fl * 0.8).astype(np.uint8)
    # 名字：黃底斜條 + 黑字，從左邊滑進來
    if text:
        s = _back(min(1.0, (lt - t0 - 0.1) / 0.45))
        im = Image.fromarray(out)
        d = ImageDraw.Draw(im)
        f = _font(int(H * 0.085), "latin" if _is_latin(text) else "title")
        tw = d.textlength(text, font=f)
        bx = int(-tw - 80 + (W * 0.08 + tw + 80) * s)
        by = int(H * 0.72)
        bh = int(H * 0.12)
        d.polygon([(bx - 20, by), (bx + tw + 60, by), (bx + tw + 30, by + bh), (bx - 50, by + bh)], fill=(255, 210, 40))
        d.text((bx + 10, by + bh // 2), text, font=f, fill=(20, 20, 20), anchor="lm")
        out = np.asarray(im)
    return out, alpha


@_fx("拍立得掉落")
def _polaroid(eng, c, rgb, alpha, lt, u, W, H, text):
    """照片變成拍立得：白框、從上面轉著掉下來彈一下；背景是同一張照片模糊變暗。"""
    bg = _acc.GaussianBlur(_acc.resize(rgb, (W // 4, H // 4)), (0, 0), 6)
    bg = (_acc.resize(bg, (W, H)).astype(np.float32) * 0.55).astype(np.uint8)
    ph = int(H * 0.62)
    pw = int(ph * 0.92)
    border = int(ph * 0.05)
    cap = int(ph * 0.2)
    card = Image.new("RGB", (pw + border * 2, ph + border + cap), (248, 246, 240))
    src = rgb[int(H * 0.1):int(H * 0.9), :]
    h0, w0 = src.shape[:2]
    sc = max(pw / w0, ph / h0)
    rs = _acc.resize(src, (int(w0 * sc) + 1, int(h0 * sc) + 1))
    y0, x0 = (rs.shape[0] - ph) // 2, (rs.shape[1] - pw) // 2
    card.paste(Image.fromarray(rs[y0:y0 + ph, x0:x0 + pw]), (border, border))
    if text:
        d = ImageDraw.Draw(card)
        d.text((card.width // 2, ph + border + cap // 2), text, font=_font(int(cap * 0.42), "hand"),
               fill=(60, 50, 40), anchor="mm")
    k = min(1.0, lt / 0.7)
    drop = 1 - _back(k, 1.2)
    ang = -8 + 14 * (1 - _e(k)) + 1.5 * math.sin(lt * 1.3)
    card = card.rotate(ang, expand=True, resample=Image.BICUBIC, fillcolor=(0, 0, 0, 0)) if False else \
        card.convert("RGBA").rotate(ang, expand=True, resample=Image.BICUBIC)
    sh = Image.new("RGBA", card.size, (0, 0, 0, 0))
    sh.paste((0, 0, 0, 120), mask=card.split()[3])
    sh = sh.filter(ImageFilter.GaussianBlur(H * 0.015))
    canvas = Image.fromarray(bg).convert("RGBA")
    cx = W // 2 - card.width // 2
    cy = H // 2 - card.height // 2 - int(drop * H * 0.9)
    canvas.alpha_composite(sh, (cx + int(H * 0.015), cy + int(H * 0.02)))
    canvas.alpha_composite(card, (cx, cy))
    return np.asarray(canvas.convert("RGB")), None


@_fx("雜誌封面")
def _magazine(eng, c, rgb, alpha, lt, u, W, H, text):
    """雜誌封面：大刊名在人物後面、側邊小標題、條碼；整張慢慢推近。"""
    pm = _person(eng, rgb, c, lt)
    title = text or "VOGUE"
    k = _e(min(1.0, lt / 0.5))
    tt = title.upper() if _is_latin(title) else title
    kind = "latin" if _is_latin(tt) else "title"
    layer = _text_layer(tt, W, H, H * 0.3, (255, 255, 255), kind=kind, y=0.13, fit_w=0.9)
    base = rgb.copy()
    sh = _acc.GaussianBlur(layer[:, :, 3], (0, 0), H * 0.012).astype(np.float32)[:, :, None] / 255
    shaded = (base.astype(np.float32) * (1 - 0.45 * sh)).astype(np.uint8)
    out, alpha = _over(shaded, alpha, layer, k)
    if pm is not None:
        a = (pm.astype(np.float32) / 255)[:, :, None]
        a[: int(H * 0.06)] = 0
        out = (out.astype(np.float32) * (1 - a * 0.92) + base.astype(np.float32) * a * 0.92).astype(np.uint8)
    im = Image.fromarray(out)
    d = ImageDraw.Draw(im)
    small = _font(int(H * 0.04), "title")
    lines = ["獨家專訪", "這一年最美的風景", "夏日旅行特輯"]
    for i, ln in enumerate(lines):
        s = _e(min(1.0, (lt - 0.3 - i * 0.15) / 0.4))
        if s <= 0:
            continue
        x = int(W * 0.05 - (1 - s) * W * 0.2)
        y = int(H * (0.5 + i * 0.08))
        d.text((x, y), ln, font=small, fill=(255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0))
    # 條碼
    bx, by, bw, bh = int(W * 0.84), int(H * 0.82), int(W * 0.11), int(H * 0.1)
    d.rectangle([bx, by, bx + bw, by + bh], fill=(255, 255, 255))
    rnd = np.random.default_rng(7)
    x = bx + 4
    while x < bx + bw - 4:
        w_ = int(rnd.integers(1, 4))
        d.rectangle([x, by + max(1, bh // 12), x + w_ - 1, max(by + bh // 12 + 1, by + bh - max(3, bh // 4))],
                    fill=(0, 0, 0))
        x += w_ + int(rnd.integers(1, 3))
    d.text((bx + bw // 2, by + bh - 7), "2026  12", font=_font(int(H * 0.018), "latin"), fill=(0, 0, 0), anchor="mm")
    return np.asarray(im), alpha


@_fx("手機畫面框")
def _phone(eng, c, rgb, alpha, lt, u, W, H, text):
    """影片放進手機畫面裡（社群貼文的樣子），背景模糊；愛心一顆顆往上飄。"""
    bg = _acc.GaussianBlur(_acc.resize(rgb, (W // 6, H // 6)), (0, 0), 4)
    bg = (_acc.resize(bg, (W, H)).astype(np.float32) * 0.5).astype(np.uint8)
    ph = int(H * 0.9)
    pw = int(ph * 9 / 19.5)
    k = _back(min(1.0, lt / 0.55), 1.0)
    canvas = Image.fromarray(bg).convert("RGBA")
    body = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    d = ImageDraw.Draw(body)
    r = int(pw * 0.12)
    d.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=r, fill=(18, 18, 20, 255))
    sx, sy, sw, sh_ = int(pw * 0.04), int(pw * 0.04), pw - int(pw * 0.08), ph - int(pw * 0.08)
    h0, w0 = rgb.shape[:2]
    sc = max(sw / w0, sh_ / h0)
    rs = _acc.resize(rgb, (int(w0 * sc) + 1, int(h0 * sc) + 1))
    y0, x0 = (rs.shape[0] - sh_) // 2, (rs.shape[1] - sw) // 2
    scr = Image.fromarray(rs[y0:y0 + sh_, x0:x0 + sw]).convert("RGBA")
    mask = Image.new("L", (sw, sh_), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, sw - 1, sh_ - 1], radius=int(r * 0.8), fill=255)
    body.paste(scr, (sx, sy), mask)
    d.rounded_rectangle([pw // 2 - pw // 8, sy + 8, pw // 2 + pw // 8, sy + 8 + pw // 22], radius=pw // 44,
                        fill=(0, 0, 0, 255))
    # 社群介面：名字、文字、愛心數
    f1 = _font(int(pw * 0.055), "title")
    d.text((sx + 20, sy + sh_ - int(pw * 0.25)), "@我的旅行", font=f1, fill=(255, 255, 255, 255))
    if text:
        d.text((sx + 20, sy + sh_ - int(pw * 0.16)), text, font=f1, fill=(255, 255, 255, 230))
    hx = sx + sw - int(pw * 0.12)
    for i in range(6):
        hy = sy + sh_ - int(pw * 0.2) - ((lt * 160 + i * 70) % (sh_ * 0.6))
        sz = int(pw * 0.05)
        col = [(255, 70, 110), (255, 150, 60), (255, 220, 90)][i % 3]
        xx = hx + int(math.sin(lt * 3 + i) * pw * 0.03)
        d.ellipse([xx - sz, hy - sz, xx, hy], fill=col + (220,))
        d.ellipse([xx, hy - sz, xx + sz, hy], fill=col + (220,))
        d.polygon([(xx - sz, hy - sz // 2), (xx + sz, hy - sz // 2), (xx, hy + sz)], fill=col + (220,))
    y = int((H - ph) / 2 + (1 - k) * H)
    canvas.alpha_composite(body, ((W - pw) // 2, y))
    return np.asarray(canvas.convert("RGB")), None


@_fx("分屏卡點")
def _split_beats(eng, c, rgb, alpha, lt, u, W, H, text):
    """畫面切成直條，一條一條跳出來（每條錯開），最後合成一整張。"""
    n = max(2, min(6, int(getattr(c, "sig_n", 3) or 3)))
    out = np.zeros_like(rgb)
    gap = max(2, W // 160)
    step = min(0.25, c.dur / (n + 1)) if c.dur > 0 else 0.2
    for i in range(n):
        a0 = i * step
        k = _e((lt - a0) / 0.22)
        if k <= 0:
            continue
        x0, x1 = W * i // n, W * (i + 1) // n
        dy = int((1 - k) * H * (0.5 if i % 2 else -0.5))
        strip = rgb[:, x0:x1]
        if dy:
            strip = np.roll(strip, dy, axis=0)
            if dy > 0:
                strip[:dy] = 0
            else:
                strip[dy:] = 0
        out[:, x0:x1] = strip
        if i and lt < n * step + 0.2:
            out[:, x0:x0 + gap] = 255
    return out, alpha


@_fx("人物分身")
def _clones(eng, c, rgb, alpha, lt, u, W, H, text):
    """人物左右各多一個半透明分身，慢慢分開（節奏感、舞蹈很適合）。"""
    pm = _person(eng, rgb, c, lt)
    if pm is None:
        return rgb, alpha
    out = rgb.astype(np.float32)
    sep = _e(min(1.0, lt / 0.6)) * W * 0.22
    for sgn, op in ((-1, 0.55), (1, 0.55)):
        M = np.float32([[1, 0, sgn * sep], [0, 1, 0]])
        pr = _acc.warpAffine(rgb, M, (W, H))
        pa = _acc.warpAffine(pm, M, (W, H)).astype(np.float32)[:, :, None] / 255 * op
        tint = pr.astype(np.float32) * np.array([0.8, 0.9, 1.25], np.float32)
        out = out * (1 - pa) + np.clip(tint, 0, 255) * pa
    a = pm.astype(np.float32)[:, :, None] / 255
    out = out * (1 - a) + rgb.astype(np.float32) * a
    return out.astype(np.uint8), alpha


@_fx("寬銀幕開場")
def _cinema_open(eng, c, rgb, alpha, lt, u, W, H, text):
    """黑幕從中間往上下打開成寬銀幕，片名字距慢慢收攏。"""
    k = _e(min(1.0, lt / 1.2))
    bar = int(H * (0.5 - 0.38 * k))
    bar = max(bar, int(H * 0.12))
    out = rgb.copy()
    out[:bar] = 0
    out[H - bar:] = 0
    if text and lt > 0.5:
        s = _e(min(1.0, (lt - 0.5) / 1.4))
        sp = int(H * (0.06 - 0.045 * s))
        layer = _text_layer(text, W, H, H * 0.1, (240, 230, 210), kind="serif", y=0.5, spacing=sp, fit_w=0.8)
        out, alpha = _over(out, alpha, layer, s)
    return out, alpha


# ---------------------------------------------------------------- 轉場
def transition(name, rgbA, aA, rgbB, aB, p, W, H):
    if name not in TRANSITIONS:
        return None
    e = _e(p)
    if name == "撕紙":
        # 鋸齒狀的撕紙邊從左往右，撕口有白色紙邊與陰影
        ys = np.arange(H)
        rnd = np.random.default_rng(3)
        jag = np.cumsum(rnd.normal(0, 1, H // 8 + 2))
        jag = np.interp(ys, np.linspace(0, H, len(jag)), jag)
        jag = (jag - jag.mean()) / max(1e-6, np.abs(jag).max()) * W * 0.05
        edge = (-0.1 + 1.25 * e) * W + jag
        xx = np.arange(W)[None, :]
        m = (xx < edge[:, None]).astype(np.float32)
        paper = ((xx >= edge[:, None]) & (xx < edge[:, None] + W * 0.012)).astype(np.float32)
        shadow = np.clip(1 - (xx - edge[:, None] - W * 0.012) / (W * 0.03), 0, 1) * (xx >= edge[:, None])
        rgb = rgbA.astype(np.float32) * (1 - m[:, :, None]) + rgbB.astype(np.float32) * m[:, :, None]
        rgb = rgb * (1 - 0.35 * shadow[:, :, None] * (1 - paper[:, :, None]))
        rgb = rgb * (1 - paper[:, :, None]) + 245 * paper[:, :, None]
        al = np.maximum(aA, aB)
        return np.clip(rgb, 0, 255).astype(np.uint8), al
    if name == "穿越照片":
        # 鏡頭衝進前一張的中心，裡面出現下一張（從小變大）
        z = 1 + 4 * e ** 2
        M = cv2.getRotationMatrix2D((W / 2, H / 2), 0, z)
        A = _acc.warpAffine(rgbA, M, (W, H), borderMode=cv2.BORDER_REPLICATE)
        zb = 0.25 + 0.75 * _e(min(1.0, p * 1.4))
        MB = cv2.getRotationMatrix2D((W / 2, H / 2), 0, zb)
        B = _acc.warpAffine(rgbB, MB, (W, H), borderMode=cv2.BORDER_CONSTANT)
        mb = _acc.warpAffine(np.full((H, W), 255, np.uint8), MB, (W, H)).astype(np.float32)[:, :, None] / 255
        fade = min(1.0, p * 2.2)
        mb = mb * fade
        rgb = A.astype(np.float32) * (1 - mb) + B.astype(np.float32) * mb
        from .fx3 import zoom_blur
        out = zoom_blur(rgb.astype(np.uint8), 0.12 * math.sin(math.pi * p), W / 2, H / 2, 5)
        return out, np.maximum(aA, aB)
    if name == "相機快門":
        # 上下黑幕合起來（像快門）再打開，中間閃白
        k = 1 - abs(p * 2 - 1)
        h = int(H / 2 * _e(k))
        src = rgbA if p < 0.5 else rgbB
        out = src.copy()
        out[:h] = 0
        out[H - h:] = 0
        if 0.42 < p < 0.6:
            fl = 1 - abs(p - 0.51) / 0.09
            out = (out.astype(np.float32) * (1 - fl) + 255 * fl).astype(np.uint8)
        return out, np.maximum(aA, aB)
    if name == "條帶分屏":
        # 下一張切成 5 條，交錯從上下滑進來
        n = 5
        out = rgbA.copy()
        for i in range(n):
            k = _e((p - i * 0.08) / 0.6)
            if k <= 0:
                continue
            x0, x1 = W * i // n, W * (i + 1) // n
            off = int((1 - k) * H) * (1 if i % 2 else -1)
            strip = np.roll(rgbB[:, x0:x1], off, axis=0)
            if off > 0:
                ys = slice(off, H)
            elif off < 0:
                ys = slice(0, H + off)
            else:
                ys = slice(0, H)
            out[ys, x0:x1] = strip[ys]
        return out, np.maximum(aA, aB)
    return None


# 示範用的照片（人物類用人像，並往上移讓臉在畫面裡）
DEMO = {"字在人物後面": ("p_woman_smile", 0.28), "定格人物介紹": ("p_man_sunset", 0.2), "拍立得掉落": ("l_moraine", 0),
        "雜誌封面": ("p_woman_park", 0.22), "手機畫面框": ("c_seoul_neon", 0), "分屏卡點": ("l_lake_sunrise", 0),
        "人物分身": ("p_woman_forest", 0.1), "寬銀幕開場": ("l_palm_sunset", 0)}
