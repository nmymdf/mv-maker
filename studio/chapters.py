"""v5.2 章節進度條（Filmora 15.6「Chapter Progress Bar」）：匯出時在畫面最下面畫一條分段的進度條，
每一段是一個章節（時間軸上的標記；沒有標記就用章節字卡），正在播的那一段上面寫章節名字。"""
from __future__ import annotations

import numpy as np
import cv2
from PIL import Image, ImageDraw


def chapter_list(p) -> list:
    """[(開始秒, 名字)]，照時間排，第一段一定從 0 開始。"""
    out = [(float(m.t), (m.label or "").strip()) for m in p.markers if m.t >= 0]
    if not out:
        for c in p.clips:
            if c.kind == "card" and ("章節" in (c.card or "") or "倒數" in (c.card or "") or c.auto == "旅行字卡"):
                out.append((c.start, (c.text or "").split("\n")[0].strip()))
    out = sorted({round(t, 2): n for t, n in out}.items())
    if not out or out[0][0] > 0.05:
        out.insert(0, (0.0, ""))
    return out


_FONT: dict = {}


def _font(px):
    if px not in _FONT:
        try:
            from .scenes import _font as sf
            _FONT[px] = sf("title", px)
        except Exception:
            from PIL import ImageFont
            _FONT[px] = ImageFont.load_default()
    return _FONT[px]


def draw(canvas: np.ndarray, t: float, total: float, chapters: list):
    """就地畫在畫布最下面。"""
    H, W = canvas.shape[:2]
    if total <= 0.1:
        return
    S = min(W, H)
    bh = max(4, int(S * 0.010))
    gap = max(2, int(S * 0.004))
    m = int(S * 0.03)
    y1 = H - int(S * 0.035)
    y0 = y1 - bh
    x0, x1 = m, W - m
    # 底下淡淡的暗帶，字和條在亮的畫面上也看得清楚
    band = canvas[max(0, y0 - int(S * 0.08)):H]
    band[:] = (band.astype(np.float32) * np.linspace(1.0, 0.62, band.shape[0])[:, None, None]).astype(np.uint8)
    ends = [c[0] for c in chapters[1:]] + [total]
    cur = 0
    for i, ((a, _n), b) in enumerate(zip(chapters, ends)):
        sx0 = int(x0 + (x1 - x0) * a / total) + (gap // 2 if i else 0)
        sx1 = int(x0 + (x1 - x0) * min(b, total) / total) - (gap // 2 if i < len(chapters) - 1 else 0)
        if sx1 <= sx0:
            continue
        cv2.rectangle(canvas, (sx0, y0), (sx1, y1), (110, 110, 110), -1)
        if t >= a:
            px = min(sx1, int(x0 + (x1 - x0) * min(t, b) / total))
            if px > sx0:
                cv2.rectangle(canvas, (sx0, y0), (px, y1), (255, 255, 255), -1)
        if a <= t < b:
            cur = i
    name = chapters[cur][1] if chapters else ""
    if name:
        fs = max(14, int(S * 0.034))
        f = _font(fs)
        im = Image.fromarray(canvas[y0 - int(fs * 1.7):y0 - 2, x0:x1])
        d = ImageDraw.Draw(im)
        d.text((2, 2), name, font=f, fill=(0, 0, 0))
        d.text((0, 0), name, font=f, fill=(255, 255, 255))
        canvas[y0 - int(fs * 1.7):y0 - 2, x0:x1] = np.asarray(im)
