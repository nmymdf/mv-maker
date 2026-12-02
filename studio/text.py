"""文字（標題、字幕、花字）畫成透明圖層。"""
from __future__ import annotations

import os
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .fx import hex_rgb

# 花字樣式：套用時覆蓋片段的文字屬性
TEXT_STYLES: dict[str, dict] = {
    "經典白字": {"color": "#FFFFFF", "stroke_color": "#000000", "stroke_w": 0.06, "shadow": True, "box": False},
    "黃字黑邊": {"color": "#FFE14D", "stroke_color": "#000000", "stroke_w": 0.08, "shadow": True, "box": False, "bold": True},
    "電影字幕": {"color": "#F2F2F2", "stroke_color": "#000000", "stroke_w": 0.03, "shadow": True, "box": False},
    "新聞標題": {"color": "#FFFFFF", "stroke_w": 0.0, "shadow": False, "box": True, "box_color": "#C0392B", "box_opacity": 0.92, "bold": True},
    "黑底白字": {"color": "#FFFFFF", "stroke_w": 0.0, "shadow": False, "box": True, "box_color": "#000000", "box_opacity": 0.6},
    "白底黑字": {"color": "#111111", "stroke_w": 0.0, "shadow": False, "box": True, "box_color": "#FFFFFF", "box_opacity": 0.9},
    "金色質感": {"color": "grad:#FFF3B0:#C8901C", "stroke_color": "#4A3000", "stroke_w": 0.05, "shadow": True, "bold": True},
    "霓虹粉": {"color": "#FFFFFF", "stroke_color": "#FF3FA4", "stroke_w": 0.05, "shadow": False, "glow": "#FF3FA4"},
    "霓虹藍": {"color": "#FFFFFF", "stroke_color": "#29C5FF", "stroke_w": 0.05, "shadow": False, "glow": "#29C5FF"},
    "綜藝大字": {"color": "#FFFFFF", "stroke_color": "#FF7A00", "stroke_w": 0.12, "shadow": True, "bold": True},
    "可愛粉紅": {"color": "#FF77A8", "stroke_color": "#FFFFFF", "stroke_w": 0.1, "shadow": True, "bold": True},
    "清新綠": {"color": "#2FBF71", "stroke_color": "#FFFFFF", "stroke_w": 0.09, "shadow": False, "bold": True},
    "彩虹漸層": {"color": "grad:#FF5E62:#4FACFE", "stroke_color": "#FFFFFF", "stroke_w": 0.06, "shadow": True, "bold": True},
    "復古報紙": {"color": "#3B2F1E", "stroke_w": 0.0, "shadow": False, "box": True, "box_color": "#E9DFC8", "box_opacity": 0.95},
    "卡拉OK": {"color": "#FFFFFF", "stroke_color": "#1E3A8A", "stroke_w": 0.08, "shadow": True, "bold": True},
    "禪意淡墨": {"color": "#F5F1E8", "stroke_color": "#2B2B2B", "stroke_w": 0.025, "shadow": True},
}

FONT_CANDIDATES = [
    ("微軟正黑體 粗", "msjhbd.ttc"), ("微軟正黑體", "msjh.ttc"), ("標楷體", "kaiu.ttf"), ("新細明體", "mingliu.ttc"),
    ("微軟雅黑", "msyh.ttc"), ("思源黑體", "NotoSansTC-VF.ttf"), ("思源宋體", "NotoSerifTC-VF.ttf"),
    ("Arial", "arial.ttf"), ("Arial 粗", "arialbd.ttf"), ("Impact", "impact.ttf"), ("Georgia", "georgia.ttf"),
    ("Segoe UI", "segoeui.ttf"), ("Comic Sans", "comic.ttf"), ("Times New Roman", "times.ttf"),
]
FONT_DIRS = [r"C:\Windows\Fonts", os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Microsoft\Windows\Fonts"),
             "/usr/share/fonts/opentype/noto", "/usr/share/fonts/truetype/dejavu"]


@lru_cache(maxsize=1)
def available_fonts() -> list[tuple[str, str]]:
    out = []
    for name, fn in FONT_CANDIDATES:
        for d in FONT_DIRS:
            p = os.path.join(d, fn)
            if os.path.exists(p):
                out.append((name, p))
                break
    if not any("CJK" in p or "msjh" in p for _, p in out):
        for d in FONT_DIRS:
            if os.path.isdir(d):
                for fn in sorted(os.listdir(d)):
                    if "CJK" in fn and fn.endswith((".ttc", ".otf")):
                        out.append((fn.split(".")[0].replace("NotoSansCJK-", "思源黑體 "), os.path.join(d, fn)))
    return out


def default_font(bold=False) -> str:
    fonts = dict(available_fonts())
    for k in (["微軟正黑體 粗", "微軟正黑體"] if bold else ["微軟正黑體", "微軟正黑體 粗"]):
        if k in fonts:
            return fonts[k]
    for n, p in available_fonts():
        if "Bold" in p and bold:
            return p
    return available_fonts()[0][1] if available_fonts() else ""


def font_label(path: str) -> str:
    for n, p in available_fonts():
        if os.path.normcase(p) == os.path.normcase(path or ""):
            return n
    return os.path.splitext(os.path.basename(path))[0] if path else "預設字型"


@lru_cache(maxsize=64)
def _font(path: str, size: int):
    try:
        return ImageFont.truetype(path, size) if path else ImageFont.load_default(size)
    except Exception:
        return ImageFont.load_default(size)


def render_text(c, canvas_short: int, chars: int | None = None, hl: int | None = None) -> np.ndarray:
    """回傳 RGBA 陣列（畫布像素大小）。chars = 只畫前幾個字（打字機效果）；hl = 前幾個字換成跳色。"""
    text = c.text if chars is None else c.text[:chars]
    key = (text, c.font, c.font_size, c.color, c.stroke_color, round(c.stroke_w, 3), c.shadow, c.box,
           c.box_color, round(c.box_opacity, 2), c.bold, c.italic, c.align, round(c.line_space, 2),
           round(c.letter_space, 2), canvas_short, c.glow or None,
           (hl, getattr(c, "hl_color", "#E8B84A")) if hl is not None else None)
    return _render_cached(key)


@lru_cache(maxsize=300)
def _render_cached(key) -> np.ndarray:
    (text, font, font_size, color, stroke_color, stroke_w, shadow, box, box_color, box_opacity, bold,
     italic, align, line_space, letter_space, canvas_short, glow, hlk) = key
    size = max(8, int(font_size * canvas_short / 1080))
    path = font or default_font(bold)
    f = _font(path, size)
    lines = (text or " ").split("\n")
    sw = int(round(stroke_w * size)) if stroke_w > 0 else 0
    if bold and sw == 0:
        sw_fake = max(1, size // 30)
    else:
        sw_fake = 0
    ls = letter_space * size

    def line_w(l):
        if not ls:
            return f.getlength(l)
        return sum(f.getlength(ch) for ch in l) + ls * max(0, len(l) - 1)

    asc, desc = f.getmetrics()
    lh = int((asc + desc) * line_space)
    widths = [line_w(l) for l in lines]
    pad = sw + int(size * 0.35) + (int(size * 0.3) if box else 0)
    W = int(max(widths + [1])) + pad * 2
    H = lh * (len(lines) - 1) + asc + desc + pad * 2
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    # 底框
    if box:
        r, g, b = hex_rgb(box_color)
        bx = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(bx).rounded_rectangle([pad // 3, pad // 3, W - pad // 3, H - pad // 3], radius=int(size * 0.25),
                                             fill=(r, g, b, int(255 * box_opacity)))
        im.alpha_composite(bx)

    grad = None
    if str(color).startswith("grad:"):
        _, c1, c2 = color.split(":")
        grad = (hex_rgb(c1), hex_rgb(c2))
        fill = (255, 255, 255)
    else:
        fill = hex_rgb(color)

    hl_n, hl_rgb = (hlk[0], hex_rgb(hlk[1])) if hlk else (None, None)

    def draw_lines(dr, fill_rgba, stroke_rgba, stroke, ox=0, oy=0, per_char=False):
        k = 0
        for i, l in enumerate(lines):
            if align == "靠左":
                x = pad
            elif align == "靠右":
                x = W - pad - widths[i]
            else:
                x = (W - widths[i]) / 2
            y = pad + i * lh
            if per_char:
                xx = x
                for ch in l:
                    col = (hl_rgb + (255,)) if k < hl_n else fill_rgba
                    dr.text((xx + ox, y + oy), ch, font=f, fill=col, stroke_width=stroke, stroke_fill=col)
                    xx += f.getlength(ch) + ls
                    k += 1
                continue
            if not ls:
                dr.text((x + ox, y + oy), l, font=f, fill=fill_rgba, stroke_width=stroke, stroke_fill=stroke_rgba)
            else:
                xx = x
                for ch in l:
                    dr.text((xx + ox, y + oy), ch, font=f, fill=fill_rgba, stroke_width=stroke, stroke_fill=stroke_rgba)
                    xx += f.getlength(ch) + ls

    # 光暈
    if glow:
        gl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gr, gg, gb = hex_rgb(glow)
        draw_lines(ImageDraw.Draw(gl), (gr, gg, gb, 255), (gr, gg, gb, 255), sw + max(2, size // 10))
        gl = gl.filter(ImageFilter.GaussianBlur(max(2, size // 8)))
        im.alpha_composite(gl)
        im.alpha_composite(gl)
    # 陰影
    if shadow:
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        off = max(2, size // 22)
        draw_lines(ImageDraw.Draw(sh), (0, 0, 0, 150), (0, 0, 0, 150), sw, off, off)
        sh = sh.filter(ImageFilter.GaussianBlur(max(1, size // 30)))
        im.alpha_composite(sh)
    # 本體
    body = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sr, sg, sb = hex_rgb(stroke_color)
    dr = ImageDraw.Draw(body)
    if sw:
        draw_lines(dr, (sr, sg, sb, 255), (sr, sg, sb, 255), sw)
    fillimg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw_lines(ImageDraw.Draw(fillimg), fill + (255,), fill + (255,), sw_fake, per_char=hl_n is not None)
    if grad and hl_n is None:
        g = np.linspace(0, 1, H, dtype=np.float32)[:, None]
        c1, c2 = np.array(grad[0], np.float32), np.array(grad[1], np.float32)
        col = (c1 * (1 - g[:, :, None]) + c2 * g[:, :, None]) * np.ones((1, W, 1), np.float32)
        arr = np.asarray(fillimg).copy()
        arr[:, :, :3] = col.astype(np.uint8)
        fillimg = Image.fromarray(arr, "RGBA")
    body.alpha_composite(fillimg)
    im.alpha_composite(body)
    arr = np.asarray(im)
    if italic:
        h, w = arr.shape[:2]
        k = 0.2
        M = np.float32([[1, -k, k * h], [0, 1, 0]])
        arr = cv2.warpAffine(arr, M, (w + int(k * h), h))
    return np.ascontiguousarray(arr)


def text_box_size(c, canvas_short: int) -> tuple[int, int]:
    a = render_text(c, canvas_short)
    return a.shape[1], a.shape[0]
