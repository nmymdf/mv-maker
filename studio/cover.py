"""封面圖（YouTube 縮圖、LINE 分享圖）：自動挑最好看的一格（清楚、亮度剛好、有人臉加分），加上大標題。"""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

STYLES = ["黃字黑邊", "白字金邊", "電影感"]


def _score(rgb):
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    sharp = cv2.Laplacian(g, cv2.CV_64F).var()
    lum = g.mean()
    s = np.log1p(sharp) * (1.0 - abs(lum - 125) / 160)
    try:
        from mvmaker.autopick import detect_faces
        if detect_faces(rgb):
            s *= 1.6
    except Exception:
        pass
    return s


def best_time(p, n=24) -> float:
    from .engine import Engine
    D = p.duration()
    if D <= 0:
        return 0.0
    W, H = p.size(240)
    eng = Engine(p, W, H, 30, preview=True)
    best, bt = -1.0, 0.0
    try:
        for k in range(n):
            t = D * (0.06 + 0.88 * k / max(1, n - 1))
            s = _score(eng.frame(t))
            if s > best:
                best, bt = s, t
    finally:
        eng.close()
    return bt


def make_cover(p, out_path, t=None, title="", style="黃字黑邊", short=720) -> float:
    from .engine import Engine
    from .scenes import _font, _fit, _latin
    if t is None:
        t = best_time(p)
    W, H = p.size(short)
    eng = Engine(p, W, H, 30, preview=False)
    try:
        rgb = eng.frame(t)
    finally:
        eng.close()
    f = rgb.astype(np.float32)
    g = f.mean(axis=2, keepdims=True)
    f = np.clip((g + (f - g) * 1.25 - 128) * 1.08 + 132, 0, 255)       # 鮮豔一點、對比高一點（縮圖才搶眼）
    im = Image.fromarray(f.astype(np.uint8)).convert("RGBA")
    title = (title or "").strip()
    if title:
        # 下面漸暗，字比較清楚
        grad = Image.new("L", (1, 256))
        for y in range(256):
            grad.putpixel((0, y), int(max(0, (y - 110) / 146) * 200))
        shade = Image.new("RGBA", im.size, (0, 0, 0, 255))
        shade.putalpha(grad.resize(im.size))
        im.alpha_composite(shade)
        lines = [x for x in title.replace("|", "\n").split("\n") if x.strip()][:2]
        kind = "latin" if all(_latin(x) for x in lines) else "title"
        if style == "電影感":
            kind = "serif" if kind == "title" else "latin"
        size = min(_fit(x, kind, W * 0.9, H * (0.22 if len(lines) == 1 else 0.17)) for x in lines)
        fnt = _font(kind, size)
        fill, stroke = {"黃字黑邊": ((255, 214, 40), (0, 0, 0)), "白字金邊": ((255, 255, 255), (200, 150, 40)),
                        "電影感": ((245, 235, 215), (20, 20, 20))}.get(style, ((255, 214, 40), (0, 0, 0)))
        sw = max(2, size // 14)
        y = H - H * 0.07 - (len(lines) - 1) * size * 1.08
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ds = ImageDraw.Draw(sh)
        layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        for k, line in enumerate(lines):
            yy = y + k * size * 1.08
            ds.text((W * 0.05 + size * 0.06, yy + size * 0.08), line, font=fnt, fill=(0, 0, 0, 180), anchor="ls",
                    stroke_width=sw, stroke_fill=(0, 0, 0, 180))
            d.text((W * 0.05, yy), line, font=fnt, fill=fill + (255,), anchor="ls", stroke_width=sw,
                   stroke_fill=stroke + (255,))
        im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(max(2, size * 0.06))))
        im.alpha_composite(layer)
    im.convert("RGB").save(out_path, quality=92)
    return t
