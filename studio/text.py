"""文字（標題、字幕、花字）畫成透明圖層。"""
from __future__ import annotations

import math
import os
from functools import lru_cache

from .memcache import byte_lru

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
    # v2.0：專業字型樣式
    "電影宋體": {"color": "#F4EBD9", "stroke_w": 0.0, "shadow": True, "glow": "", "letter_space": 0.12},
    "金字宋體": {"color": "grad:#FFF6CC:#B98A2E", "stroke_color": "#3A2600", "stroke_w": 0.02, "shadow": True},
    "標題特粗": {"color": "#FFFFFF", "stroke_color": "#000000", "stroke_w": 0.04, "shadow": True},
    "文青手寫": {"color": "#FFFDF5", "stroke_color": "#3B2F25", "stroke_w": 0.03, "shadow": True},
    "圓體手寫": {"color": "#FFFFFF", "stroke_color": "#5A7DFF", "stroke_w": 0.08, "shadow": True},
    "粉圓可愛": {"color": "#FFE066", "stroke_color": "#FF5C8A", "stroke_w": 0.12, "shadow": True},
    "麥克筆": {"color": "#FFFFFF", "stroke_color": "#111111", "stroke_w": 0.1, "shadow": False},
    "英文電影": {"color": "#F2E6C9", "stroke_w": 0.0, "shadow": True, "letter_space": 0.25},
    "英文草寫": {"color": "#FFFFFF", "stroke_w": 0.0, "shadow": True, "glow": "#FFD1E8"},
    "英文窄體": {"color": "#FFFFFF", "stroke_w": 0.0, "shadow": True, "letter_space": 0.08},
    # v3.10：KTV 字幕（唱過的字變 hl_color）
    "KTV 藍邊": {"color": "#FFFFFF", "stroke_color": "#1E4FD8", "stroke_w": 0.11, "shadow": True, "bold": True,
                "hl_color": "#FFE14D"},
    "KTV 紅邊": {"color": "#FFFFFF", "stroke_color": "#D81E3C", "stroke_w": 0.11, "shadow": True, "bold": True,
                "hl_color": "#FFE14D"},
    "KTV 霓虹": {"color": "#FFFFFF", "stroke_color": "#7B2CFF", "stroke_w": 0.08, "shadow": False, "glow": "#B07BFF",
                "hl_color": "#FF6EC7"},
    # v3.11：花字再加（漸層、發光、色塊字卡）
    "爆款黃字": {"color": "grad:#FFF95B:#FF9F1C", "stroke_color": "#000000", "stroke_w": 0.1, "shadow": True, "bold": True},
    "抖音霓虹": {"color": "#FFFFFF", "stroke_color": "#25F4EE", "stroke_w": 0.06, "shadow": False, "glow": "#FE2C55"},
    "糖果漸層": {"color": "grad:#FF9A9E:#F6416C", "stroke_color": "#FFFFFF", "stroke_w": 0.1, "shadow": True, "bold": True},
    "薄荷漸層": {"color": "grad:#D4FC79:#38D39F", "stroke_color": "#14532D", "stroke_w": 0.08, "shadow": True, "bold": True},
    "夕陽漸層": {"color": "grad:#FFE27A:#FF6A00", "stroke_color": "#5A1A00", "stroke_w": 0.07, "shadow": True, "bold": True},
    "海洋漸層": {"color": "grad:#E0F7FF:#1E90C8", "stroke_color": "#FFFFFF", "stroke_w": 0.08, "shadow": True, "bold": True},
    "紫色夢幻": {"color": "grad:#F3E7FF:#9B6BFF", "stroke_color": "#3B1D78", "stroke_w": 0.06, "shadow": False,
             "glow": "#C9A7FF"},
    "冰雪藍白": {"color": "#FFFFFF", "stroke_color": "#4FB3FF", "stroke_w": 0.08, "shadow": False, "glow": "#BFE9FF"},
    "火焰橘紅": {"color": "grad:#FFE259:#FF4E00", "stroke_color": "#3A0A00", "stroke_w": 0.07, "shadow": False,
             "glow": "#FF7A00", "bold": True},
    "黑金奢華": {"color": "grad:#FFF1C1:#C9961E", "stroke_w": 0.0, "shadow": False, "box": True, "box_color": "#0B0B0B",
             "box_opacity": 0.82, "letter_space": 0.08},
    "漫畫爆炸": {"color": "#FFFFFF", "stroke_color": "#E00000", "stroke_w": 0.15, "shadow": True, "bold": True},
    "復古霓虹黃": {"color": "#FFF7C2", "stroke_color": "#FFB300", "stroke_w": 0.04, "shadow": False, "glow": "#FFB300"},
    "粉筆字": {"color": "#F4F4EE", "stroke_color": "#2E3B33", "stroke_w": 0.03, "shadow": True, "letter_space": 0.04},
    "綠底字卡": {"color": "#FFFFFF", "stroke_w": 0.0, "shadow": False, "box": True, "box_color": "#17A34A", "box_opacity": 0.95,
             "bold": True},
    "藍底字卡": {"color": "#FFFFFF", "stroke_w": 0.0, "shadow": False, "box": True, "box_color": "#2D6BFF", "box_opacity": 0.95,
             "bold": True},
    "黃底黑字": {"color": "#111111", "stroke_w": 0.0, "shadow": False, "box": True, "box_color": "#FFD60A", "box_opacity": 0.96,
             "bold": True},
    "粉底白字": {"color": "#FFFFFF", "stroke_w": 0.0, "shadow": False, "box": True, "box_color": "#FF5C8A", "box_opacity": 0.95,
             "bold": True},
    "長輩大字": {"color": "#FFFFFF", "stroke_color": "#000000", "stroke_w": 0.12, "shadow": True, "bold": True,
             "box": True, "box_color": "#000000", "box_opacity": 0.35},
    "書法墨字": {"color": "#1A1614", "stroke_color": "#F4EEE0", "stroke_w": 0.08, "shadow": False, "letter_space": 0.06},
    "咖啡手寫": {"color": "#5A3218", "stroke_color": "#F6E7CF", "stroke_w": 0.08, "shadow": True},
    "銀幕字幕": {"color": "#FFFFFF", "stroke_color": "#000000", "stroke_w": 0.09, "shadow": False, "letter_space": 0.03},
    "琴鍵金字": {"color": "grad:#FFE9A8:#D09A2E", "stroke_w": 0.0, "shadow": True, "box": True, "box_color": "#121014",
             "box_opacity": 0.85, "letter_space": 0.1},
}

# 每個樣式搭配的專業字型（附帶字型找不到就不設定 → 用系統字型）
_STYLE_FONTS = {
    "經典白字": "TITLE", "黃字黑邊": "TITLE", "電影字幕": "SANS", "新聞標題": "TITLE", "金色質感": "CINEMA",
    "綜藝大字": "MARKER", "可愛粉紅": "CUTE", "清新綠": "ROUND", "彩虹漸層": "MARKER", "復古報紙": "SERIF",
    "卡拉OK": "TITLE", "禪意淡墨": "HAND", "霓虹粉": "ROUND", "霓虹藍": "ROUND",
    "電影宋體": "CINEMA", "金字宋體": "CINEMA", "標題特粗": "TITLE", "文青手寫": "HAND", "圓體手寫": "ROUND",
    "粉圓可愛": "CUTE", "麥克筆": "MARKER", "英文電影": "LATIN_CINEMA", "英文草寫": "LATIN_SCRIPT",
    "英文窄體": "LATIN_DISPLAY", "KTV 藍邊": "TITLE", "KTV 紅邊": "TITLE", "KTV 霓虹": "ROUND",
    "爆款黃字": "MARKER", "抖音霓虹": "TITLE", "糖果漸層": "CUTE", "薄荷漸層": "ROUND", "夕陽漸層": "TITLE",
    "海洋漸層": "ROUND", "紫色夢幻": "ROUND", "冰雪藍白": "ROUND", "火焰橘紅": "TITLE", "黑金奢華": "CINEMA",
    "漫畫爆炸": "MARKER", "復古霓虹黃": "ROUND", "粉筆字": "HAND", "綠底字卡": "TITLE", "藍底字卡": "TITLE",
    "黃底黑字": "TITLE", "粉底白字": "CUTE", "長輩大字": "TITLE",
    "書法墨字": "HAND", "咖啡手寫": "HAND", "銀幕字幕": "TITLE", "琴鍵金字": "CINEMA",
}


def _attach_fonts():
    try:
        from . import fonts as F
        F.SANS = lambda: F.fp("NotoSansTC[wght].ttf", 500)
        for k, fn in _STYLE_FONTS.items():
            p = getattr(F, fn)()
            if p and k in TEXT_STYLES:
                TEXT_STYLES[k]["font"] = p
    except Exception:
        pass


_attach_fonts()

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
    from .fonts import bundled
    out = list(bundled())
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
    for k in (["思源黑體 粗", "微軟正黑體 粗", "微軟正黑體"] if bold else ["思源黑體", "微軟正黑體", "微軟正黑體 粗"]):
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
    return os.path.splitext(os.path.basename(path.split("#")[0]))[0] if path else "預設字型"


@lru_cache(maxsize=64)
def _font(path: str, size: int):
    from .fonts import truetype
    try:
        return truetype(path, size) if path else ImageFont.load_default(size)
    except Exception:
        try:
            return truetype(default_font(), size)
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


@byte_lru(0.10, 300)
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


# ---------------------------------------------------------------- 逐字動畫
def char_layout(c, canvas_short: int):
    """跟 render_text 一樣的排法，回傳 (W, H, size, [(字, 中心x, 中心y, 第幾行)])，空白不算。"""
    size = max(8, int(c.font_size * canvas_short / 1080))
    path = c.font or default_font(c.bold)
    f = _font(path, size)
    lines = (c.text or " ").split("\n")
    sw = int(round(c.stroke_w * size)) if c.stroke_w > 0 else 0
    ls = c.letter_space * size

    def line_w(l):
        if not ls:
            return f.getlength(l)
        return sum(f.getlength(ch) for ch in l) + ls * max(0, len(l) - 1)

    asc, desc = f.getmetrics()
    lh = int((asc + desc) * c.line_space)
    widths = [line_w(l) for l in lines]
    pad = sw + int(size * 0.35) + (int(size * 0.3) if c.box else 0)
    W = int(max(widths + [1])) + pad * 2
    H = lh * (len(lines) - 1) + asc + desc + pad * 2
    out = []
    for li, l in enumerate(lines):
        if c.align == "靠左":
            x = pad
        elif c.align == "靠右":
            x = W - pad - widths[li]
        else:
            x = (W - widths[li]) / 2
        cy = pad + li * lh + (asc + desc) / 2
        for ch in l:
            w = f.getlength(ch)
            if ch.strip():
                out.append((ch, x + w / 2, cy, li))
            x += w + ls
    return W, H, size, out


def render_text_anim(c, canvas_short: int, lt: float, dur: float) -> np.ndarray:
    """逐字動畫：每個字分開畫，依動畫移動、縮放、旋轉、透明。"""
    import dataclasses
    from .textanim import char_transforms
    W, H, size, chars = char_layout(c, canvas_short)
    m = int(size * 2.2)
    canvas = np.zeros((H + 2 * m, W + 2 * m, 4), np.float32)
    tfs = char_transforms(len(chars), lt, dur, c.text_in, c.text_out, getattr(c, "text_loop", "無"),
                          [ch[3] for ch in chars])
    if c.box:
        avg = sum(t[4] for t in tfs) / max(1, len(tfs))
        r, g, b = hex_rgb(c.box_color)
        bx = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        pad = int(size * 0.3)
        ImageDraw.Draw(bx).rounded_rectangle([pad // 3, pad // 3, W - pad // 3, H - pad // 3], radius=int(size * 0.25),
                                             fill=(r, g, b, int(255 * c.box_opacity * min(1.0, avg * 1.5))))
        canvas[m:m + H, m:m + W] = np.asarray(bx, np.float32)
    base = dataclasses.replace(c, box=False)
    for (ch, cx, cy, li), (dx, dy, sc, rot, a, xs) in zip(chars, tfs):
        if a <= 0.01 or sc <= 0.01:
            continue
        g = render_text(dataclasses.replace(base, text=ch), canvas_short)
        gh, gw = g.shape[:2]
        if abs(sc - 1) > 1e-3 or abs(rot) > 0.1 or abs(xs - 1) > 1e-3:
            ang = math.radians(rot)
            ca, sa = math.cos(ang), math.sin(ang)
            sx, sy = sc * xs, sc
            ow = int(abs(gw * sx * ca) + abs(gh * sy * sa)) + 2
            oh = int(abs(gw * sx * sa) + abs(gh * sy * ca)) + 2
            M = np.float32([[sx * ca, -sy * sa, 0], [sx * sa, sy * ca, 0]])
            M[0, 2] = ow / 2 - (M[0, 0] * gw / 2 + M[0, 1] * gh / 2)
            M[1, 2] = oh / 2 - (M[1, 0] * gw / 2 + M[1, 1] * gh / 2)
            g = cv2.warpAffine(g, M, (max(1, ow), max(1, oh)), flags=cv2.INTER_LINEAR)
            gh, gw = g.shape[:2]
        x0 = int(round(m + cx + dx * size - gw / 2))
        y0 = int(round(m + cy + dy * size - gh / 2))
        # 裁到畫布內
        sx0, sy0 = max(0, -x0), max(0, -y0)
        ex, ey = min(gw, canvas.shape[1] - x0), min(gh, canvas.shape[0] - y0)
        if ex <= sx0 or ey <= sy0:
            continue
        src = g[sy0:ey, sx0:ex].astype(np.float32)
        sa_ = src[:, :, 3:4] / 255.0 * a
        dst = canvas[y0 + sy0:y0 + ey, x0 + sx0:x0 + ex]
        da = dst[:, :, 3:4] / 255.0
        oa = sa_ + da * (1 - sa_)
        rgb = (src[:, :, :3] * sa_ + dst[:, :, :3] * da * (1 - sa_)) / np.maximum(oa, 1e-6)
        dst[:, :, :3] = rgb
        dst[:, :, 3:4] = oa * 255
    return np.clip(canvas, 0, 255).astype(np.uint8)
