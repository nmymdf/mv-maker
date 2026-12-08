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


def _shine(im, box, a, col=(255, 255, 255)):
    """半透明的圓（反光、腮紅）：疊上去，不是取代（PIL 直接畫會把底下挖成半透明的洞）。"""
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(lay).ellipse(box, fill=tuple(col) + (a,))
    im.alpha_composite(lay)


def _draw(name):
    im = _canvas()
    d = ImageDraw.Draw(im)
    c = S / 2
    if name == "愛心":
        _heart(d, c, c + 10, 13, (240, 70, 100, 255), (255, 255, 255, 255), 10)
        _shine(im, [c - 120, c - 110, c - 70, c - 70], 150, (255, 255, 255))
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
            _shine(im, [x - 45, y - 70, x - 15, y - 25], 140, (255, 255, 255))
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
    elif name == "小熊":
        br, dk = (196, 140, 90, 255), (120, 80, 50, 255)
        for ex in (120, 392):
            d.ellipse([ex - 70, 70, ex + 70, 210], fill=br, outline=dk, width=8)
            d.ellipse([ex - 38, 102, ex + 38, 178], fill=(240, 190, 170, 255))
        d.ellipse([70, 110, 442, 470], fill=br, outline=dk, width=8)
        d.ellipse([186, 300, 326, 420], fill=(245, 225, 200, 255))
        d.ellipse([180, 230, 214, 272], fill=(40, 30, 20, 255))
        d.ellipse([298, 230, 332, 272], fill=(40, 30, 20, 255))
        d.ellipse([236, 312, 276, 342], fill=(40, 30, 20, 255))
        d.arc([220, 330, 292, 390], 30, 150, fill=(40, 30, 20, 255), width=7)
        _shine(im, [120, 300, 170, 340], 200, (255, 150, 160))
        _shine(im, [342, 300, 392, 340], 200, (255, 150, 160))
    elif name == "小兔":
        wh, pk, ln = (255, 255, 255, 255), (255, 180, 200, 255), (200, 170, 180, 255)
        for ex, a in ((180, -8), (332, 8)):
            ear = Image.new("RGBA", (S, S), (0, 0, 0, 0))
            ed = ImageDraw.Draw(ear)
            ed.ellipse([ex - 50, 20, ex + 50, 260], fill=wh, outline=ln, width=7)
            ed.ellipse([ex - 24, 50, ex + 24, 230], fill=pk)
            im.alpha_composite(ear.rotate(a, center=(ex, 240), resample=Image.BICUBIC))
        d = ImageDraw.Draw(im)
        d.ellipse([80, 190, 432, 480], fill=wh, outline=ln, width=7)
        d.ellipse([180, 290, 212, 330], fill=(40, 30, 40, 255))
        d.ellipse([300, 290, 332, 330], fill=(40, 30, 40, 255))
        d.polygon([(240, 355), (272, 355), (256, 375)], fill=(255, 130, 160, 255))
        _shine(im, [125, 350, 175, 385], 200, (255, 170, 190))
        _shine(im, [337, 350, 387, 385], 200, (255, 170, 190))
    elif name == "小鴨":
        y = (255, 215, 60, 255)
        d.ellipse([60, 230, 420, 460], fill=y, outline=(220, 170, 30, 255), width=7)
        d.ellipse([180, 60, 400, 280], fill=y, outline=(220, 170, 30, 255), width=7)
        d.polygon([(390, 160), (480, 185), (390, 215)], fill=(250, 130, 40, 255))
        d.ellipse([315, 130, 345, 165], fill=(40, 30, 20, 255))
        d.arc([110, 270, 290, 400], 200, 340, fill=(220, 170, 30, 255), width=10)
    elif name == "恐龍":
        g, dg = (110, 200, 120, 255), (60, 140, 70, 255)
        d.polygon([(40, 400), (150, 330), (200, 380)], fill=g)
        d.ellipse([120, 250, 380, 450], fill=g, outline=dg, width=7)
        d.ellipse([290, 110, 470, 280], fill=g, outline=dg, width=7)
        for k in range(5):
            x0 = 170 + k * 45
            d.polygon([(x0, 262 - k * 10), (x0 + 22, 215 - k * 12), (x0 + 44, 262 - k * 10)], fill=(255, 170, 80, 255))
        d.ellipse([390, 160, 420, 195], fill=(40, 30, 20, 255))
        d.arc([360, 200, 450, 250], 20, 150, fill=dg, width=6)
        for lx in (170, 290):
            d.rounded_rectangle([lx, 420, lx + 50, 490], radius=14, fill=g, outline=dg, width=6)
    elif name == "棒棒糖":
        d.rounded_rectangle([243, 280, 269, 500], radius=10, fill=(245, 245, 245, 255), outline=(200, 200, 200, 255), width=3)
        cols = [(255, 90, 130, 255), (255, 255, 255, 255)]
        for k in range(12, 0, -1):
            r = 15 * k
            d.ellipse([256 - r, 200 - r, 256 + r, 200 + r], fill=cols[k % 2])
        d.ellipse([150, 100, 210, 135], fill=(255, 225, 235, 255))
    elif name == "獎牌":
        d.polygon([(170, 30), (250, 30), (300, 240), (220, 240)], fill=(70, 130, 230, 255))
        d.polygon([(342, 30), (262, 30), (212, 240), (292, 240)], fill=(235, 70, 80, 255))
        d.ellipse([116, 200, 396, 480], fill=(230, 180, 50, 255), outline=(180, 130, 20, 255), width=10)
        d.ellipse([166, 250, 346, 430], outline=(255, 225, 120, 255), width=8)
        d.polygon(_star_pts(256, 342, 70, 30), fill=(255, 235, 140, 255))
    elif name == "小腳印":
        for (fx, fy, a) in ((170, 300, -12), (340, 170, 12)):
            foot = Image.new("RGBA", (S, S), (0, 0, 0, 0))
            fd = ImageDraw.Draw(foot)
            fd.ellipse([fx - 60, fy - 40, fx + 60, fy + 140], fill=(255, 150, 170, 255))
            for k, (tx, tr) in enumerate(((-52, 22), (-22, 20), (8, 18), (34, 16), (56, 14))):
                fd.ellipse([fx + tx - tr, fy - 80 - tr + abs(k - 1) * 6, fx + tx + tr, fy - 80 + tr + abs(k - 1) * 6],
                           fill=(255, 150, 170, 255))
            im.alpha_composite(foot.rotate(a, center=(fx, fy), resample=Image.BICUBIC))
    elif name == "寶貝":
        im = _word("寶貝", (255, 140, 180, 255), (255, 255, 255, 255), angle=-5)
    elif name == "好可愛":
        im = _word("好可愛", (255, 255, 255, 255), (255, 110, 160, 255), angle=6)
    elif name == "長大了":
        im = _word("長大了", (255, 220, 70, 255), (90, 160, 230, 255))
    elif name == "聖誕樹":
        g1, g2 = (40, 150, 70, 255), (25, 110, 50, 255)
        d.rectangle([226, 420, 286, 495], fill=(130, 80, 40, 255))
        for k, (y0, w) in enumerate(((330, 200), (230, 160), (135, 115))):
            d.polygon([(256 - w, y0 + 110), (256, y0 - 40), (256 + w, y0 + 110)], fill=g1 if k % 2 == 0 else g2)
        for (x, y, c) in ((190, 400, (230, 50, 50)), (320, 395, (255, 200, 40)), (230, 300, (70, 140, 255)),
                          (300, 290, (230, 50, 50)), (256, 215, (255, 200, 40)), (215, 360, (255, 255, 255)),
                          (340, 340, (255, 120, 200))):
            d.ellipse([x - 16, y - 16, x + 16, y + 16], fill=c + (255,))
        d.polygon(_star_pts(256, 90, 62, 26), fill=(255, 215, 50, 255))
        im = _glow(im, (255, 230, 120), 10)
    elif name == "聖誕帽":
        d.polygon([(90, 360), (300, 80), (440, 200), (420, 360)], fill=(220, 40, 40, 255))
        d.polygon([(300, 80), (440, 200), (400, 250)], fill=(170, 25, 25, 255))
        d.rounded_rectangle([60, 340, 452, 440], radius=50, fill=(250, 250, 250, 255), outline=(220, 220, 225, 255), width=6)
        d.ellipse([395, 160, 495, 260], fill=(250, 250, 250, 255), outline=(220, 220, 225, 255), width=6)
    elif name == "雪人":
        wh, ln = (250, 252, 255, 255), (190, 205, 225, 255)
        d.ellipse([96, 250, 416, 500], fill=wh, outline=ln, width=7)
        d.ellipse([146, 80, 366, 290], fill=wh, outline=ln, width=7)
        d.ellipse([205, 150, 229, 176], fill=(40, 40, 50, 255))
        d.ellipse([283, 150, 307, 176], fill=(40, 40, 50, 255))
        d.polygon([(256, 190), (340, 210), (256, 222)], fill=(250, 140, 40, 255))
        d.rectangle([120, 265, 392, 300], fill=(220, 40, 40, 255))
        d.rectangle([300, 285, 345, 380], fill=(220, 40, 40, 255))
        d.rectangle([166, 30, 346, 95], fill=(40, 40, 50, 255))
        d.rectangle([136, 85, 376, 105], fill=(40, 40, 50, 255))
        for y in (340, 390, 440):
            d.ellipse([244, y - 12, 268, y + 12], fill=(40, 40, 50, 255))
    elif name == "鈴鐺":
        gd, dk = (250, 200, 50, 255), (200, 140, 20, 255)
        for cx, a in ((200, -14), (312, 14)):
            b = Image.new("RGBA", (S, S), (0, 0, 0, 0))
            bd = ImageDraw.Draw(b)
            bd.pieslice([cx - 95, 150, cx + 95, 440], 180, 360, fill=gd)
            bd.polygon([(cx - 95, 295), (cx - 120, 400), (cx + 120, 400), (cx + 95, 295)], fill=gd)
            bd.line([(cx - 120, 400), (cx + 120, 400)], fill=dk, width=10)
            bd.ellipse([cx - 28, 395, cx + 28, 450], fill=dk)
            im.alpha_composite(b.rotate(a, center=(cx, 150), resample=Image.BICUBIC))
        d = ImageDraw.Draw(im)
        d.polygon([(256, 110), (170, 60), (180, 140)], fill=(210, 30, 40, 255))
        d.polygon([(256, 110), (342, 60), (332, 140)], fill=(210, 30, 40, 255))
        d.ellipse([228, 85, 284, 140], fill=(180, 20, 30, 255))
    elif name == "紅包":
        d.rounded_rectangle([116, 40, 396, 480], radius=30, fill=(215, 35, 35, 255))
        d.polygon([(116, 70), (396, 70), (256, 200)], fill=(180, 20, 25, 255))
        d.ellipse([196, 150, 316, 270], fill=(250, 205, 70, 255))
        f = _font(130)
        bb = d.textbbox((0, 0), "福", font=f)
        d.text((256 - (bb[2] - bb[0]) / 2 - bb[0], 380 - (bb[3] - bb[1]) / 2 - bb[1]), "福", font=f, fill=(250, 205, 70, 255))
    elif name == "燈籠":
        d.line([(256, 0), (256, 70)], fill=(200, 160, 60, 255), width=8)
        d.rounded_rectangle([186, 60, 326, 100], radius=8, fill=(240, 190, 60, 255))
        d.ellipse([86, 90, 426, 400], fill=(220, 35, 35, 255))
        for w in (60, 120):
            d.arc([256 - w, 92, 256 + w, 398], 0, 360, fill=(160, 20, 20, 255), width=6)
        d.line([(256, 92), (256, 398)], fill=(160, 20, 20, 255), width=6)
        d.rounded_rectangle([186, 390, 326, 430], radius=8, fill=(240, 190, 60, 255))
        for k in range(9):
            x = 200 + k * 14
            d.line([(x, 430), (x, 468)], fill=(220, 40, 40, 255), width=6)
        im = _glow(im, (255, 120, 60), 16)
    elif name == "福":
        sq = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sq)
        sd.rectangle([96, 96, 416, 416], fill=(215, 30, 35, 255), outline=(250, 205, 70, 255), width=12)
        im.alpha_composite(sq.rotate(45, resample=Image.BICUBIC))
        d = ImageDraw.Draw(im)
        f = _font(230)
        bb = d.textbbox((0, 0), "福", font=f)
        d.text((256 - (bb[2] - bb[0]) / 2 - bb[0], 256 - (bb[3] - bb[1]) / 2 - bb[1]), "福", font=f, fill=(20, 15, 10, 255))
    elif name == "鞭炮":
        for k in range(6):
            cx = 200 + (k % 2) * 112
            y0 = 100 + k * 55
            d.rounded_rectangle([cx - 40, y0, cx + 40, y0 + 110], radius=10, fill=(220, 35, 35, 255),
                                outline=(160, 20, 20, 255), width=5)
            d.rectangle([cx - 40, y0 + 10, cx + 40, y0 + 24], fill=(250, 205, 70, 255))
        d.line([(256, 20), (256, 500)], fill=(120, 80, 40, 255), width=6)
        d.polygon(_star_pts(256, 60, 55, 20, 8), fill=(255, 210, 60, 255))
        im = _glow(im, (255, 200, 80), 10)
    elif name == "新年快樂":
        im = _word("新年快樂", (255, 215, 70, 255), (190, 20, 20, 255), angle=-4)
    elif name == "聖誕快樂":
        im = _word("聖誕快樂", (255, 255, 255, 255), (30, 140, 70, 255), bg=(210, 40, 40, 235))
    # ---- v3.14 情人節
    elif name == "玫瑰":
        da = ImageDraw.Draw(im, "RGBA")
        d.line([(256, 300), (246, 492)], fill=(60, 140, 60, 255), width=16)
        d.polygon([(250, 400), (140, 340), (112, 392), (200, 420)], fill=(70, 160, 70, 255))
        d.polygon([(252, 360), (366, 310), (396, 352), (300, 384)], fill=(70, 160, 70, 255))
        # 外面的花瓣一圈一圈往內，越裡面越深、越小，轉一點角度像螺旋
        for k in range(7):
            r = 150 - k * 19
            ang = k * 52
            ox, oy = 16 * math.cos(math.radians(ang)), 10 * math.sin(math.radians(ang))
            col = (215 - k * 8, 30 + (k % 2) * 25, 60 + (k % 2) * 20)
            da.ellipse([256 + ox - r, 200 + oy - r * 0.85, 256 + ox + r, 200 + oy + r * 0.85], fill=col + (255,),
                       outline=(150, 10, 35, 255), width=4)
        _shine(im, [256 - 105, 120, 256 - 55, 160], 110)
    elif name == "愛心氣球":
        d.line([(256, 392), (232, 440), (268, 470), (250, 506)], fill=(230, 230, 230, 255), width=5, joint="curve")
        _heart(d, 256, 168, 12.5, (240, 50, 90, 255), (255, 255, 255, 255), 8)
        d.polygon([(240, 392), (272, 392), (256, 372)], fill=(200, 30, 70, 255))
        _shine(im, [150, 90, 205, 135], 150)
    elif name == "情書":
        d.rounded_rectangle([46, 130, 466, 400], radius=16, fill=(255, 236, 240, 255), outline=(255, 255, 255, 255), width=8)
        d.polygon([(52, 136), (460, 136), (256, 290)], fill=(250, 210, 222, 255))
        d.line([(52, 394), (200, 260)], fill=(230, 180, 195, 255), width=6)
        d.line([(460, 394), (312, 260)], fill=(230, 180, 195, 255), width=6)
        d.ellipse([206, 240, 306, 330], fill=(190, 20, 50, 255))
        _heart(d, 256, 285, 2.6, (240, 80, 110, 255))
        im = _glow(im, (255, 150, 180), 10)
    elif name == "我愛你":
        im = _word("我愛你", (255, 255, 255, 255), (235, 50, 100, 255), angle=-5)
        d2 = ImageDraw.Draw(im)
        _heart(d2, 430, 120, 3.6, (240, 50, 90, 255), (255, 255, 255, 255), 5)
    return im


STICKERS = ["愛心", "三顆愛心", "星星", "閃亮", "太陽", "雲朵", "彩虹", "皇冠", "對話框", "箭頭", "圓圈標示", "打勾",
            "生日蛋糕", "禮物", "氣球", "音符", "花朵", "楓葉", "雪花", "笑臉", "讚", "相機", "飛機", "定位",
            "哈哈", "讚啦", "生日快樂", "感恩", "旅行", "LIVE",
            "小熊", "小兔", "小鴨", "恐龍", "棒棒糖", "獎牌", "小腳印", "寶貝", "好可愛", "長大了",
            "聖誕樹", "聖誕帽", "雪人", "鈴鐺", "紅包", "燈籠", "福", "鞭炮", "新年快樂", "聖誕快樂",
            "玫瑰", "愛心氣球", "情書", "我愛你"]


def sticker_path(name: str) -> str:
    from .proxy import cache_dir
    d = os.path.join(cache_dir(), "stickers_v3")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, f"{STICKERS.index(name):02d}.png")
    if not os.path.exists(p):
        _draw(name).save(p)
    return p
