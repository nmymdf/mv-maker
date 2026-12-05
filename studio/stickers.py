"""內建貼圖：用程式畫出來的透明 PNG（不用另外下載）。第一次用時存到 cache 資料夾。"""
from __future__ import annotations

import math
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

S = 512


def _canvas():
    return Image.new("RGBA", (S, S), (0, 0, 0, 0))


def _star_pts(cx, cy, r1, r2, n=5, rot=-90):
    pts = []
    for i in range(n * 2):
        r = r1 if i % 2 == 0 else r2
        a = math.radians(rot + i * 180 / n)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _heart(d, cx, cy, s, fill, outline=None, w=0):
    pts = []
    for i in range(200):
        t = i / 200 * 2 * math.pi
        x = 16 * math.sin(t) ** 3
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * s, cy + y * s))
    d.polygon(pts, fill=fill, outline=outline, width=w)


def _glow(im, color, radius=18):
    a = im.split()[3].filter(ImageFilter.GaussianBlur(radius))
    g = Image.new("RGBA", im.size, color + (0,))
    g.putalpha(a.point(lambda v: min(255, int(v * 1.4))))
    out = _canvas()
    out.alpha_composite(g)
    out.alpha_composite(im)
    return out


def _font(size):
    from .text import default_font
    try:
        from .fonts import truetype
        return truetype(default_font(True), size)
    except Exception:
        return ImageFont.load_default(size)


def _word(text, fill, stroke, bg=None, angle=0):
    im = _canvas()
    d = ImageDraw.Draw(im)
    f = _font(200 if len(text) <= 2 else 140 if len(text) <= 3 else 105)
    if bg:
        d.rounded_rectangle([40, 150, S - 40, S - 150], radius=60, fill=bg)
    bb = d.textbbox((0, 0), text, font=f, stroke_width=10)
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    d.text(((S - w) / 2 - bb[0], (S - h) / 2 - bb[1]), text, font=f, fill=fill, stroke_width=10, stroke_fill=stroke)
    if angle:
        im = im.rotate(angle, resample=Image.BICUBIC)
    return im


def _draw(name):
    im = _canvas()
    d = ImageDraw.Draw(im)
    c = S / 2
    if name == "愛心":
        _heart(d, c, c + 10, 13, (240, 70, 100, 255), (255, 255, 255, 255), 10)
        d.ellipse([c - 120, c - 110, c - 70, c - 70], fill=(255, 255, 255, 150))
    elif name == "三顆愛心":
        for x, y, s, col in ((c - 110, c + 40, 7, (255, 120, 150, 255)), (c + 20, c - 40, 10, (235, 60, 95, 255)),
                             (c + 140, c + 70, 6, (255, 170, 190, 255))):
            _heart(d, x, y, s, col, (255, 255, 255, 255), 6)
    elif name == "星星":
        d.polygon(_star_pts(c, c + 15, 230, 100), fill=(255, 210, 60, 255), outline=(255, 255, 255, 255), width=10)
        im = _glow(im, (255, 220, 100))
    elif name == "閃亮":
        for x, y, r in ((c, c, 200), (c + 150, c - 140, 70), (c - 150, c + 140, 55)):
            d.polygon(_star_pts(x, y, r, r * 0.18, 4, 0), fill=(255, 250, 220, 255))
        im = _glow(im, (255, 230, 150), 14)
    elif name == "太陽":
        for i in range(12):
            a = math.radians(i * 30)
            d.polygon([(c + 150 * math.cos(a - 0.15), c + 150 * math.sin(a - 0.15)),
                       (c + 240 * math.cos(a), c + 240 * math.sin(a)),
                       (c + 150 * math.cos(a + 0.15), c + 150 * math.sin(a + 0.15))], fill=(255, 170, 40, 255))
        d.ellipse([c - 140, c - 140, c + 140, c + 140], fill=(255, 200, 50, 255), outline=(255, 255, 255, 255), width=8)
        d.arc([c - 70, c - 40, c + 70, c + 80], 20, 160, fill=(150, 80, 20, 255), width=14)
        d.ellipse([c - 60, c - 50, c - 30, c - 20], fill=(150, 80, 20, 255))
        d.ellipse([c + 30, c - 50, c + 60, c - 20], fill=(150, 80, 20, 255))
    elif name == "雲朵":
        for x, y, r in ((c - 110, c + 30, 95), (c, c - 30, 130), (c + 120, c + 30, 95), (c, c + 60, 110)):
            d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 255))
        im = _glow(im, (150, 190, 255), 10)
    elif name == "彩虹":
        cols = [(235, 70, 70), (250, 150, 50), (250, 220, 60), (80, 200, 100), (70, 150, 240), (140, 90, 220)]
        for i, col in enumerate(cols):
            r = 230 - i * 26
            d.arc([c - r, c - r + 80, c + r, c + r + 80], 180, 360, fill=col + (255,), width=26)
    elif name == "皇冠":
        pts = [(80, 380), (60, 170), (170, 270), (256, 120), (342, 270), (452, 170), (432, 380)]
        d.polygon(pts, fill=(245, 195, 60, 255), outline=(255, 245, 200, 255), width=8)
        d.rectangle([80, 380, 432, 430], fill=(220, 160, 40, 255))
        for x in (150, 256, 362):
            d.ellipse([x - 22, 395 - 22 + 10, x + 22, 395 + 22 + 10], fill=(220, 50, 80, 255))
    elif name == "對話框":
        d.rounded_rectangle([40, 90, 472, 370], radius=70, fill=(255, 255, 255, 255), outline=(40, 40, 40, 255), width=10)
        d.polygon([(140, 360), (110, 460), (230, 365)], fill=(255, 255, 255, 255), outline=(40, 40, 40, 255))
        d.line([(140, 362), (230, 362)], fill=(255, 255, 255, 255), width=14)
    elif name == "箭頭":
        d.polygon([(60, 210), (300, 210), (300, 110), (460, 256), (300, 402), (300, 302), (60, 302)],
                  fill=(255, 80, 60, 255), outline=(255, 255, 255, 255), width=10)
    elif name == "圓圈標示":
        d.ellipse([40, 90, 472, 420], outline=(255, 60, 60, 255), width=22)
    elif name == "打勾":
        d.ellipse([40, 40, 472, 472], fill=(46, 190, 110, 255), outline=(255, 255, 255, 255), width=10)
        d.line([(140, 260), (220, 340), (380, 170)], fill=(255, 255, 255, 255), width=44, joint="curve")
    elif name == "生日蛋糕":
        d.rounded_rectangle([90, 270, 422, 450], radius=24, fill=(255, 190, 210, 255), outline=(255, 255, 255, 255), width=6)
        d.rounded_rectangle([130, 180, 382, 280], radius=20, fill=(255, 230, 240, 255), outline=(255, 255, 255, 255), width=6)
        for x in (190, 256, 322):
            d.rectangle([x - 9, 110, x + 9, 185], fill=(120, 190, 250, 255))
            d.ellipse([x - 16, 70, x + 16, 115], fill=(255, 190, 60, 255))
        for x in range(110, 420, 50):
            d.ellipse([x, 320, x + 24, 344], fill=(230, 80, 120, 255))
    elif name == "禮物":
        d.rectangle([100, 220, 412, 450], fill=(220, 60, 80, 255))
        d.rectangle([80, 170, 432, 230], fill=(240, 80, 100, 255))
        d.rectangle([236, 170, 276, 450], fill=(255, 215, 80, 255))
        d.ellipse([150, 90, 256, 180], outline=(255, 215, 80, 255), width=20)
        d.ellipse([256, 90, 362, 180], outline=(255, 215, 80, 255), width=20)
    elif name == "氣球":
        for x, y, col in ((c - 90, c - 70, (240, 80, 110)), (c + 80, c - 110, (80, 160, 240)), (c + 10, c - 10, (255, 200, 60))):
            d.line([(x, y + 110), (c, 490)], fill=(220, 220, 220, 255), width=4)
            d.ellipse([x - 80, y - 100, x + 80, y + 110], fill=col + (255,))
            d.ellipse([x - 45, y - 70, x - 15, y - 25], fill=(255, 255, 255, 140))
    elif name == "音符":
        d.ellipse([90, 330, 210, 430], fill=(60, 60, 70, 255))
        d.ellipse([290, 290, 410, 390], fill=(60, 60, 70, 255))
        d.rectangle([180, 120, 210, 380], fill=(60, 60, 70, 255))
        d.rectangle([380, 80, 410, 340], fill=(60, 60, 70, 255))
        d.polygon([(180, 120), (410, 80), (410, 150), (180, 190)], fill=(60, 60, 70, 255))
        im = _glow(im, (255, 255, 255), 8)
    elif name == "花朵":
        for i in range(6):
            a = math.radians(i * 60)
            x, y = c + 120 * math.cos(a), c + 120 * math.sin(a)
            d.ellipse([x - 85, y - 85, x + 85, y + 85], fill=(255, 150, 190, 255), outline=(255, 255, 255, 255), width=5)
        d.ellipse([c - 80, c - 80, c + 80, c + 80], fill=(255, 210, 70, 255))
    elif name == "楓葉":
        pts = [(256, 40), (290, 150), (390, 110), (350, 220), (470, 230), (370, 310), (400, 400), (290, 350),
               (270, 470), (242, 470), (222, 350), (112, 400), (142, 310), (42, 230), (162, 220), (122, 110), (222, 150)]
        d.polygon(pts, fill=(225, 90, 40, 255), outline=(255, 200, 120, 255), width=6)
    elif name == "雪花":
        for i in range(6):
            a = math.radians(i * 60)
            x2, y2 = c + 220 * math.cos(a), c + 220 * math.sin(a)
            d.line([(c, c), (x2, y2)], fill=(220, 240, 255, 255), width=18)
            for k in (0.5, 0.75):
                bx, by = c + 220 * k * math.cos(a), c + 220 * k * math.sin(a)
                for s in (-1, 1):
                    b2 = a + s * math.radians(40)
                    d.line([(bx, by), (bx + 60 * math.cos(b2), by + 60 * math.sin(b2))], fill=(220, 240, 255, 255), width=12)
        im = _glow(im, (150, 200, 255), 10)
    elif name == "笑臉":
        d.ellipse([40, 40, 472, 472], fill=(255, 210, 60, 255), outline=(240, 160, 30, 255), width=10)
        d.ellipse([160, 160, 210, 240], fill=(80, 50, 20, 255))
        d.ellipse([302, 160, 352, 240], fill=(80, 50, 20, 255))
        d.arc([140, 200, 372, 390], 20, 160, fill=(80, 50, 20, 255), width=20)
    elif name == "讚":
        d.rounded_rectangle([70, 230, 160, 450], radius=20, fill=(70, 130, 230, 255))
        d.rounded_rectangle([170, 230, 430, 450], radius=40, fill=(255, 205, 130, 255))
        d.polygon([(180, 240), (240, 80), (300, 90), (290, 240)], fill=(255, 205, 130, 255))
    elif name == "相機":
        d.rounded_rectangle([60, 160, 452, 420], radius=40, fill=(60, 64, 72, 255))
        d.rectangle([180, 120, 320, 170], fill=(60, 64, 72, 255))
        d.ellipse([170, 200, 342, 372], fill=(30, 30, 36, 255), outline=(200, 200, 210, 255), width=12)
        d.ellipse([220, 250, 292, 322], fill=(90, 140, 220, 255))
        d.rectangle([380, 190, 420, 215], fill=(255, 200, 60, 255))
    elif name == "飛機":
        d.polygon([(60, 260), (450, 120), (300, 450), (250, 300)], fill=(255, 255, 255, 255), outline=(70, 130, 230, 255), width=10)
        d.line([(250, 300), (450, 120)], fill=(70, 130, 230, 255), width=10)
    elif name == "定位":
        d.ellipse([110, 40, 402, 332], fill=(235, 70, 70, 255))
        d.polygon([(130, 240), (256, 480), (382, 240)], fill=(235, 70, 70, 255))
        d.ellipse([196, 126, 316, 246], fill=(255, 255, 255, 255))
    elif name == "哈哈":
        im = _word("哈哈", (255, 220, 60, 255), (200, 60, 40, 255), angle=8)
    elif name == "讚啦":
        im = _word("讚啦", (255, 255, 255, 255), (235, 70, 70, 255), angle=-6)
    elif name == "生日快樂":
        im = _word("生日快樂", (255, 120, 160, 255), (255, 255, 255, 255))
    elif name == "感恩":
        im = _word("感恩", (255, 215, 90, 255), (150, 70, 20, 255))
    elif name == "旅行":
        im = _word("旅行中", (255, 255, 255, 255), (40, 130, 220, 255), bg=(40, 130, 220, 230))
    elif name == "LIVE":
        im = _word("LIVE", (255, 255, 255, 255), (230, 40, 40, 255), bg=(230, 40, 40, 255))
    return im


STICKERS = ["愛心", "三顆愛心", "星星", "閃亮", "太陽", "雲朵", "彩虹", "皇冠", "對話框", "箭頭", "圓圈標示", "打勾",
            "生日蛋糕", "禮物", "氣球", "音符", "花朵", "楓葉", "雪花", "笑臉", "讚", "相機", "飛機", "定位",
            "哈哈", "讚啦", "生日快樂", "感恩", "旅行", "LIVE"]


def sticker_path(name: str) -> str:
    from .proxy import cache_dir
    d = os.path.join(cache_dir(), "stickers_v2")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, f"{STICKERS.index(name):02d}.png")
    if not os.path.exists(p):
        _draw(name).save(p)
    return p
