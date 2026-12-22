"""會動的圖表字卡（v5.4，Filmora「圖表」那一類）：長條圖、排行榜、圓餅圖、折線圖、進度圓環、數字跳動。

文字欄位：第一行是標題，下面一行一筆「名稱 數字」，數字後面可以接單位（例如「3月 1,200 張」「存款 -300 元」）。
負數是紅字、長條往下 / 往左長。單一數列只用一個顏色（字卡的「重點色」），圓餅圖才用固定順序的分類色。
"""
from __future__ import annotations

import math
import re

from PIL import Image, ImageDraw

from .cards import card, _ease, _out_cubic

INK, INK2, GRID = (239, 239, 239), (170, 170, 174), (62, 62, 66)
NEG = (240, 90, 90)
SURF = (25, 25, 27)
# 分類色（深色底、色盲也分得出來的固定順序）；第 7 筆以後併成「其他」
CATCOL = [(51, 140, 237), (231, 102, 36), (0, 168, 136), (210, 142, 5), (226, 77, 139), (10, 172, 35)]
_NUM = re.compile(r"([-−－]?\s*[\d,，]*\.?\d+)\s*([^\d]*)$")


def parse_rows(lines, limit=12) -> list[tuple[str, float, str, int]]:
    """[(名稱, 數字, 單位, 小數位)]；看不懂的行跳過。"""
    out = []
    for ln in lines:
        s = ln.strip().replace("：", " ").replace(":", " ")
        m = _NUM.search(s)
        if not m:
            continue
        raw = re.sub(r"[\s,，]", "", m.group(1)).replace("−", "-").replace("－", "-")
        try:
            v = float(raw)
        except ValueError:
            continue
        name = s[:m.start()].strip()
        dec = len(raw.split(".")[1]) if "." in raw else 0
        out.append((name or f"第 {len(out) + 1} 項", v, m.group(2).strip(), min(dec, 2)))
    return out[:limit]


def fmt_num(v, unit="", dec=0) -> str:
    s = f"{v:,.{dec}f}"
    if float(s.replace(",", "")) == 0:
        s = s.lstrip("-")
    return s + (unit if unit in ("%", "％") or not unit else " " + unit)


def _panel(k, title=True):
    """深色底板＋標題；回傳畫圖的範圍 (x0, y0, x1, y1) 和透明度。"""
    a = k.pout(0.45)
    p = k.pin(0, 0.45, _out_cubic)
    if k.wide:
        w, h = min(k.W * 0.78, k.H * 1.5), k.H * 0.78
    else:
        w, h = k.W * 0.9, min(k.H * 0.62, k.W * 1.15)
    cx, cy = k.W / 2, k.H / 2 + (1 - p) * 40 * k.u
    x0, y0 = cx - w / 2, cy - h / 2
    k.rect(x0, y0, x0 + w, y0 + h, SURF, 0.9 * a * p, radius=28 * k.u)
    pad = 48 * k.u
    _fit(k, k.line(0, "圖表"), x0 + pad, y0 + pad + 24 * k.u, 58, (w - 2 * pad) * 0.78, INK, "lm", a * p, "bold")
    return x0 + pad, y0 + pad + 82 * k.u, x0 + w - pad, y0 + h - pad, a * p


def _fit(k, s, x, y, size, maxw, col, anchor, alpha, kind="sans"):
    """太長就縮小字（最小 60%），再長就「…」。"""
    w = k.text_size(s, size, kind)[0]
    if w > maxw > 0:
        size = max(size * 0.6, size * maxw / w)
        while len(s) > 2 and k.text_size(s, size, kind)[0] > maxw:
            s = s[:-2] + "…" if s.endswith("…") else s[:-1] + "…"
    k.text(s, x, y, size, col, kind=kind, anchor=anchor, alpha=alpha)


def _empty(k, x0, y0, x1, y1, a):
    k.text("一行一筆：名稱 數字", (x0 + x1) / 2, (y0 + y1) / 2, 40, INK2, kind="sans", alpha=a)


def _grow(k, i, n):
    """第 i 筆長出來的進度（一筆接一筆，全部在前 1.6 秒內長完）。"""
    return k.pin(0.45 + 0.7 * i / max(1, n), 0.7, _out_cubic)


@card("圖表數據", "每月存款\n1月 3,200 元\n2月 4,100 元\n3月 3,800 元\n4月 5,600 元\n5月 6,300 元", dur=5.0, accent="#338CED")
def _長條圖(k):
    x0, y0, x1, y1, a = _panel(k)
    rows = parse_rows(k.lines[1:], 10)
    if not rows:
        return _empty(k, x0, y0, x1, y1, a)
    n = len(rows)
    hi, lo = max(0.0, max(r[1] for r in rows)), min(0.0, min(r[1] for r in rows))
    span = (hi - lo) or 1.0
    top, bot = y0 + 52 * k.u, y1 - 54 * k.u
    if lo < 0:
        bot -= 36 * k.u
    base = top + (bot - top) * hi / span
    k.hline(x0, x1, base, GRID, max(1, 2 * k.u), a)
    sw = (x1 - x0) / n
    bw = min(sw * 0.62, 110 * k.u)
    for i, (nm, v, un, dec) in enumerate(rows):
        g = _grow(k, i, n)
        cx = x0 + sw * (i + 0.5)
        hgt = (bot - top) * abs(v) / span * g
        r = min(8 * k.u, bw / 4)
        if hgt >= 1:
            if v >= 0:
                k.rect(cx - bw / 2, base - hgt, cx + bw / 2, base, k.acc, a, radius=min(r, hgt / 2))
            else:
                k.rect(cx - bw / 2, base, cx + bw / 2, base + hgt, NEG, a, radius=min(r, hgt / 2))
        yv = base - hgt - 28 * k.u if v >= 0 else base + hgt + 28 * k.u
        _fit(k, fmt_num(v * g, "", dec), cx, yv, 42, sw * 0.96, INK if v >= 0 else NEG, "mm", a * min(1, g * 2), "bold")
        _fit(k, nm, cx, y1 - 14 * k.u, 38, sw * 0.94, INK2, "mm", a)
    un = rows[0][2]
    if un:
        k.text(f"單位：{un}", x1, y0 - 60 * k.u, 34, INK2, kind="sans", anchor="rm", alpha=a)


@card("圖表數據", "最想去的地方\n日本 42 票\n冰島 31 票\n瑞士 27 票\n紐西蘭 18 票\n花蓮 12 票", dur=5.0, accent="#00A888")
def _排行榜(k):
    x0, y0, x1, y1, a = _panel(k)
    rows = parse_rows(k.lines[1:], 8)
    if not rows:
        return _empty(k, x0, y0, x1, y1, a)
    rows = sorted(rows, key=lambda r: -r[1])
    n = len(rows)
    mx = max(abs(r[1]) for r in rows) or 1.0
    size = min(46, (y1 - y0) / n / k.u * 0.5)
    nw = min((x1 - x0) * 0.3, max(k.text_size(f"{i + 1}  {r[0]}", size, "sans")[0] for i, r in enumerate(rows)) + 14 * k.u)
    vw = max(k.text_size(fmt_num(r[1], r[2], r[3]), size, "bold")[0] for r in rows) + 18 * k.u
    bx = x0 + nw + 14 * k.u
    full = max(10.0, x1 - vw - bx)
    sh = (y1 - y0) / n
    bh = min(sh * 0.5, 46 * k.u)
    for i, (nm, v, un, dec) in enumerate(rows):
        g = _grow(k, i, n)
        cy = y0 + sh * (i + 0.5)
        _fit(k, f"{i + 1}  {nm}", bx - 14 * k.u, cy, size, nw, INK if i == 0 else INK2, "rm", a * min(1, g * 3))
        w = full * abs(v) / mx * g
        if w >= 1:
            k.rect(bx, cy - bh / 2, bx + w, cy + bh / 2, k.acc if v >= 0 else NEG, a * (1.0 if i == 0 else 0.72),
                   radius=min(8 * k.u, bh / 3, w / 2))
        k.text(fmt_num(v * g, un, dec), bx + w + 12 * k.u, cy, size, INK if v >= 0 else NEG, anchor="lm", alpha=a * min(1, g * 3))


def _arc_img(R, r, a0, a1, col):
    """一段圓環（2 倍超取樣）；角度從 12 點鐘順時針，單位＝圈。"""
    S = 2
    D = int(2 * R * S) + 4
    im = Image.new("L", (D, D), 0)
    d = ImageDraw.Draw(im)
    c = D / 2
    if a1 - a0 >= 0.9999:
        d.ellipse([c - R * S, c - R * S, c + R * S, c + R * S], fill=255)
    elif a1 > a0:
        d.pieslice([c - R * S, c - R * S, c + R * S, c + R * S], a0 * 360 - 90, a1 * 360 - 90, fill=255)
    d.ellipse([c - r * S, c - r * S, c + r * S, c + r * S], fill=0)
    im = im.resize((D // S, D // S), Image.LANCZOS)
    out = Image.new("RGBA", im.size, tuple(col) + (0,))
    out.putalpha(im)
    return out


@card("圖表數據", "旅費花在哪裡\n機票 45\n住宿 28\n吃吃喝喝 17\n門票 10", dur=5.0, accent="#338CED")
def _圓餅圖(k):
    x0, y0, x1, y1, a = _panel(k)
    rows = [r for r in parse_rows(k.lines[1:], 12) if r[1] > 0]
    if not rows:
        return _empty(k, x0, y0, x1, y1, a)
    if len(rows) > 6:                              # 太多就把後面的併成「其他」
        rows = sorted(rows, key=lambda r: -r[1])
        rest = sum(r[1] for r in rows[5:])
        rows = rows[:5] + [("其他", rest, rows[0][2], rows[0][3])]
    tot = sum(r[1] for r in rows)
    wide = (x1 - x0) > (y1 - y0) * 1.15
    if wide:
        R = min((y1 - y0) / 2, (x1 - x0) * 0.24) * 0.95
        cx, cy = x0 + R + 10 * k.u, (y0 + y1) / 2
        lx, ly0, ly1, lw = cx + R + 60 * k.u, y0, y1, x1 - (cx + R + 60 * k.u)
    else:
        R = min((y1 - y0) * 0.29, (x1 - x0) / 2)
        cx, cy = (x0 + x1) / 2, y0 + R
        lx, ly0, ly1, lw = x0, y0 + 2 * R + 20 * k.u, y1, x1 - x0
    shown = k.pin(0.4, 1.1, _ease)
    gap = 2.5 * k.u / (2 * math.pi * R) if len(rows) > 1 else 0.0
    ang = 0.0
    for i, (nm, v, un, dec) in enumerate(rows):
        e = ang + v / tot
        s_, e_ = ang + gap, min(e - gap, shown)
        if e_ > s_:
            k.paste(_arc_img(R, R * 0.56, s_ if gap else 0.0, e_ if gap else shown, CATCOL[i]), cx, cy, a)
        ang = e
    sh = min((ly1 - ly0) / len(rows), 84 * k.u)
    yy = (ly0 + ly1) / 2 - sh * len(rows) / 2
    size = min(46, sh / k.u * 0.54)
    for i, (nm, v, un, dec) in enumerate(rows):
        q = k.pin(0.6 + i * 0.12, 0.4) * a
        cyy = yy + sh * (i + 0.5)
        k.rect(lx, cyy - 12 * k.u, lx + 24 * k.u, cyy + 12 * k.u, CATCOL[i], q, radius=5 * k.u)
        pct = f"{v / tot * 100:.0f}%"
        pw = k.text_size(pct, size, "bold")[0]
        _fit(k, nm, lx + 40 * k.u, cyy, size, lw - 60 * k.u - pw, INK, "lm", q)
        k.text(pct, lx + lw, cyy, size, INK, anchor="rm", alpha=q)


@card("圖表數據", "孩子的身高\n1歲 75 公分\n2歲 87 公分\n3歲 96 公分\n4歲 103 公分\n5歲 110 公分", dur=5.0, accent="#E76624")
def _折線圖(k):
    x0, y0, x1, y1, a = _panel(k)
    rows = parse_rows(k.lines[1:], 12)
    if not rows:
        return _empty(k, x0, y0, x1, y1, a)
    n = len(rows)
    vs = [r[1] for r in rows]
    hi, lo = max(vs), min(vs)
    rng = (hi - lo) or abs(hi) or 1.0
    lo, hi = lo - rng * 0.12, hi + rng * 0.05
    top, bot = y0 + 50 * k.u, y1 - 62 * k.u
    for g in range(4):
        k.hline(x0, x1, top + (bot - top) * g / 3, GRID, max(1, 1.5 * k.u), a * 0.8)
    sw = (x1 - x0) / n
    P = [(x0 + sw * (i + 0.5), bot - (bot - top) * (v - lo) / ((hi - lo) or 1)) for i, v in enumerate(vs)]
    q = k.pin(0.45, 1.3, _ease) * (n - 1)          # 線畫到第幾個點
    pts = [P[0]]
    for i in range(n - 1):
        if q <= i:
            break
        f = min(1.0, q - i)
        pts.append((P[i][0] + (P[i + 1][0] - P[i][0]) * f, P[i][1] + (P[i + 1][1] - P[i][1]) * f))
    if len(pts) > 1:
        lw = max(2, int(5 * k.u))
        bx0, by0 = min(p[0] for p in pts) - lw, min(p[1] for p in pts) - lw
        k.shape(lambda d, w, h, pp: d.line([(px - int(bx0) + pp, py - int(by0) + pp) for px, py in pts], fill=tuple(k.acc) + (255,),
                                           width=lw, joint="curve"),
                bx0, by0, max(p[0] for p in pts) + lw, max(p[1] for p in pts) + lw, a)
    every = 1 if n <= 7 else 2
    for i, (nm, v, un, dec) in enumerate(rows):
        _fit(k, nm, P[i][0], y1 - 16 * k.u, 38, sw * 0.96, INK2, "mm", a)
        on = max(0.0, min(1.0, (q - i) * 5 + 1)) if n > 1 else 1.0
        if on <= 0:
            continue
        k.circle(P[i][0], P[i][1], 13 * k.u, SURF, a * on)
        k.circle(P[i][0], P[i][1], 9 * k.u, k.acc, a * on)
        if i % every == 0 or i == n - 1:
            _fit(k, fmt_num(v, "", dec), P[i][0], P[i][1] - 40 * k.u, 42, sw * 0.98, INK if v >= 0 else NEG, "mm", a * on, "bold")
    if rows[0][2]:
        k.text(f"單位：{rows[0][2]}", x1, y0 - 60 * k.u, 34, INK2, kind="sans", anchor="rm", alpha=a)


@card("圖表數據", "旅行存錢進度\n已經存了 72%", dur=4.0, accent="#00A888")
def _進度圓環(k):
    x0, y0, x1, y1, a = _panel(k)
    rows = parse_rows(k.lines[1:], 1)
    if not rows:
        return _empty(k, x0, y0, x1, y1, a)
    nm, v, un, dec = rows[0]
    g = k.pin(0.45, 1.3, _out_cubic)
    R = min((y1 - y0) / 2, (x1 - x0) / 2) * 0.86
    cx, cy = (x0 + x1) / 2, y0 + (y1 - y0) / 2 - 24 * k.u
    k.paste(_arc_img(R, R * 0.8, 0, 1, GRID), cx, cy, a)
    f = max(0.0, min(1.0, v / 100.0)) * g
    if f > 0.001:
        k.paste(_arc_img(R, R * 0.8, 0, f, k.acc), cx, cy, a)
    k.text(fmt_num(v * g, "%", dec), cx, cy, 110, INK if v >= 0 else NEG, alpha=a)
    _fit(k, nm, cx, y1 - 4 * k.u, 44, x1 - x0, INK2, "mm", a)


@card("圖表數據", "這一年我們\n走了 128,500 步\n拍了 3,642 張\n去了 12 個地方", dur=5.0, accent="#E8B84A")
def _數字跳動(k):
    x0, y0, x1, y1, a = _panel(k)
    rows = parse_rows(k.lines[1:], 4)
    if not rows:
        return _empty(k, x0, y0, x1, y1, a)
    n = len(rows)
    horiz = (x1 - x0) > (y1 - y0) * 1.3 and n <= 3
    cw, ch = ((x1 - x0) / n, y1 - y0) if horiz else (x1 - x0, (y1 - y0) / n)
    for i, (nm, v, un, dec) in enumerate(rows):
        g = k.pin(0.4 + i * 0.3, 1.1, _out_cubic)
        q = k.pin(0.4 + i * 0.3, 0.3) * a
        cx = x0 + cw * (i + 0.5) if horiz else (x0 + x1) / 2
        cy = (y0 + y1) / 2 if horiz else y0 + ch * (i + 0.5)
        big = min(104, ch / k.u * 0.42)
        final = k.text_size(fmt_num(v, "", dec), big, "bold")[0]          # 用最後的寬度算大小，跳的時候不會忽大忽小
        if final > cw * 0.88:
            big *= cw * 0.88 / final
        k.text(fmt_num(v * g, "", dec), cx, cy - big * 0.32 * k.u, big, INK if v >= 0 else NEG, alpha=q)
        _fit(k, f"{nm}（{un}）" if un else nm, cx, cy + big * 0.66 * k.u, min(44, big * 0.44), cw * 0.94, INK2, "mm", q)
        if horiz and i:
            k.vline(x0 + cw * i, cy - 90 * k.u, cy + 90 * k.u, GRID, max(1, 2 * k.u), q)
