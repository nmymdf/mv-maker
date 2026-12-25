"""速度曲線：一段影片裡忽快忽慢。曲線點 = [位置 0~1, 速度倍數]，再乘上片段本身的速度。"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

PRESETS = {
    "無": [],
    "蒙太奇": [[0, 1.0], [0.35, 1.0], [0.45, 0.3], [0.58, 0.3], [0.68, 2.2], [1, 2.2]],
    "英雄時刻": [[0, 2.0], [0.38, 2.0], [0.5, 0.2], [0.62, 2.0], [1, 2.0]],
    "子彈時間": [[0, 1.0], [0.3, 1.0], [0.5, 0.1], [0.7, 1.0], [1, 1.0]],
    "跳接": [[0, 0.6], [0.4, 0.6], [0.46, 4.0], [0.54, 4.0], [0.6, 0.6], [1, 0.6]],
    "閃進": [[0, 3.0], [0.4, 3.0], [0.6, 1.0], [1, 1.0]],
    "閃出": [[0, 1.0], [0.4, 1.0], [0.6, 3.0], [1, 3.0]],
    "慢慢加速": [[0, 0.3], [1, 2.5]],
    "慢慢減速": [[0, 2.5], [1, 0.3]],
}

N = 400


def _key(points):
    return tuple((round(float(u), 4), round(float(v), 4)) for u, v in points)


@lru_cache(maxsize=128)
def _table(key):
    """回傳 (u 取樣, 速度, 累積面積)"""
    pts = sorted(key)
    us = np.linspace(0, 1, N + 1)
    sp = np.empty_like(us)
    for i, u in enumerate(us):
        if u <= pts[0][0]:
            sp[i] = pts[0][1]
            continue
        if u >= pts[-1][0]:
            sp[i] = pts[-1][1]
            continue
        for (u0, v0), (u1, v1) in zip(pts, pts[1:]):
            if u0 <= u <= u1:
                f = (u - u0) / max(1e-9, u1 - u0)
                f = (1 - math.cos(f * math.pi)) / 2      # 平滑轉換
                # 在對數空間內插：0.2 到 2 的變化看起來比較均勻
                sp[i] = math.exp(math.log(max(0.02, v0)) * (1 - f) + math.log(max(0.02, v1)) * f)
                break
    cum = np.concatenate([[0.0], np.cumsum((sp[1:] + sp[:-1]) / 2 / N)])
    return us, sp, cum


def curve_avg(points) -> float:
    if not points:
        return 1.0
    return float(_table(_key(points))[2][-1])


def speed_at(points, u: float) -> float:
    if not points:
        return 1.0
    us, sp, _ = _table(_key(points))
    return float(np.interp(u, us, sp))


def src_offset(c, lt: float) -> float:
    """片段內第 lt 秒，對應原始檔從 src_in 往後幾秒。"""
    if not c.speed_curve:
        return lt * c.speed
    us, sp, cum = _table(_key(c.speed_curve))
    u = max(0.0, min(1.0, lt / max(1e-6, c.dur)))
    return float(np.interp(u, us, cum)) * c.dur * c.speed


def split_curve(points, a: float):
    """在位置 a（0~1）把曲線分成左右兩段，各自重新縮放到 0~1。"""
    if not points:
        return [], []
    a = max(0.01, min(0.99, a))
    # 剪開的那一小段多取幾點，兩半的速度變化才會跟原本一樣
    lo = max([u for u, _ in points if u < a], default=0.0)
    hi = min([u for u, _ in points if u > a], default=1.0)
    mids = [lo + (a - lo) * k / 6 for k in range(1, 6)] + [a] + [a + (hi - a) * k / 6 for k in range(1, 6)]
    pts = sorted([[u, v] for u, v in points if abs(u - a) > 1e-6] + [[u, speed_at(points, u)] for u in mids])
    left = [[round(u / a, 5), round(v, 5)] for u, v in pts if u <= a + 1e-9]
    right = [[round((u - a) / (1 - a), 5), round(v, 5)] for u, v in pts if u >= a - 1e-9]
    return left, right


def apply_preset(c, name: str):
    """套用速度曲線：原始內容不變，長度跟著變。"""
    span = c.src_span()
    pts = [list(p) for p in PRESETS.get(name, [])]
    c.speed_curve = pts
    c.curve_name = name
    avg = curve_avg(pts)
    c.dur = round(span / max(0.01, c.speed * avg), 3)
