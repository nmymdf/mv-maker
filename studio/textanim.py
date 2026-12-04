"""文字動畫：逐字進場、逐字出場、循環動畫（一直動）。

每個動畫是一個函式 f(i, n, p, rnd) → (dx, dy, 縮放, 旋轉角度, 透明度, 寬度縮放)
  i = 第幾個字，n = 總字數，p = 這個字自己的進度（0~1，進場 0=還沒出現 1=到定位），
  rnd = 這個字固定的亂數（0~1）。dx、dy 以「字的大小」為單位。
循環動畫 f(i, n, t, rnd) 一樣回傳這 6 個值，t = 經過的秒數。
"""
from __future__ import annotations

import math

I = (0.0, 0.0, 1.0, 0.0, 1.0, 1.0)      # 不動


def _e(p):
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)


def _out(p):
    p = max(0.0, min(1.0, p))
    return 1 - (1 - p) ** 3


def _back(p):
    p = max(0.0, min(1.0, p))
    c = 2.2
    return 1 + (c + 1) * (p - 1) ** 3 + c * (p - 1) ** 2


def _bounce(p):
    p = max(0.0, min(1.0, p))
    n1, d1 = 7.5625, 2.75
    if p < 1 / d1:
        return n1 * p * p
    if p < 2 / d1:
        p -= 1.5 / d1
        return n1 * p * p + 0.75
    if p < 2.5 / d1:
        p -= 2.25 / d1
        return n1 * p * p + 0.9375
    p -= 2.625 / d1
    return n1 * p * p + 0.984375


def _elastic(p):
    p = max(0.0, min(1.0, p))
    if p in (0.0, 1.0):
        return p
    return 2 ** (-10 * p) * math.sin((p * 10 - 0.75) * (2 * math.pi) / 3) + 1


# ---------------------------------------------------------------- 逐字進場
CHAR_IN = {
    "逐字淡入": lambda i, n, p, r: (0, 0, 1, 0, _e(p), 1),
    "逐字彈出": lambda i, n, p, r: (0, 0, max(0.0, _back(p)), 0, min(1, p * 3), 1),
    "逐字掉落": lambda i, n, p, r: (0, -1.2 * (1 - _out(p)), 1, 0, min(1, p * 2), 1),
    "逐字升起": lambda i, n, p, r: (0, 1.0 * (1 - _out(p)), 1, 0, min(1, p * 2), 1),
    "逐字彈跳落下": lambda i, n, p, r: (0, -1.6 * (1 - _bounce(p)), 1, 0, min(1, p * 4), 1),
    "逐字放大": lambda i, n, p, r: (0, 0, 2.5 - 1.5 * _out(p), 0, _e(p), 1),
    "逐字縮小": lambda i, n, p, r: (0, 0, 0.2 + 0.8 * _out(p), 0, _e(p), 1),
    "逐字旋轉": lambda i, n, p, r: (0, 0, 0.3 + 0.7 * _out(p), 360 * (1 - _out(p)), _e(p), 1),
    "逐字翻轉": lambda i, n, p, r: (0, 0, 1, 0, min(1, p * 2), max(0.02, abs(math.cos((1 - _out(p)) * math.pi / 2)))),
    "逐字左滑": lambda i, n, p, r: (-1.5 * (1 - _out(p)), 0, 1, 0, _e(p), 1),
    "逐字右滑": lambda i, n, p, r: (1.5 * (1 - _out(p)), 0, 1, 0, _e(p), 1),
    "逐字甩入": lambda i, n, p, r: (2.0 * (1 - _out(p)), -0.6 * (1 - _out(p)), 1, -60 * (1 - _out(p)), _e(p), 1),
    "逐字飛入": lambda i, n, p, r: (math.cos(r * 6.28) * 4 * (1 - _out(p)), math.sin(r * 6.28) * 3 * (1 - _out(p)),
                                1 + (1 - _out(p)), 180 * (r - 0.5) * (1 - _out(p)), _e(p), 1),
    "逐字閃現": lambda i, n, p, r: (0, 0, 1, 0, 1.0 if p > 0.5 else (0.0 if p < 0.2 else (1.0 if int(p * 20) % 2 else 0.2)), 1),
    "逐字拉伸": lambda i, n, p, r: (0, 0, 0.3 + 0.7 * _elastic(p), 0, min(1, p * 3), 1.0 / max(0.4, 0.3 + 0.7 * _elastic(p))),
    "逐字彈性": lambda i, n, p, r: (0, 0, max(0.0, _elastic(p)), 0, min(1, p * 3), 1),
    "逐字震動進場": lambda i, n, p, r: ((math.sin(p * 60 + i) * 0.15 * (1 - p)), (math.cos(p * 50 + i) * 0.15 * (1 - p)), 1, 0,
                                     _e(p * 1.5), 1),
    "逐字扭轉": lambda i, n, p, r: (0, 0.5 * (1 - _out(p)), 1, (90 if i % 2 else -90) * (1 - _out(p)), _e(p), 1),
    "逐字波浪進場": lambda i, n, p, r: (0, math.sin(p * math.pi) * -0.6 + 0.8 * (1 - _out(p)), 1, 0, _e(p), 1),
    "逐字從大落下": lambda i, n, p, r: (0, -0.3 * (1 - _out(p)), 1 + 3 * (1 - _bounce(p)), 0, min(1, p * 3), 1),
    "隨機出現": lambda i, n, p, r: (0, 0, 1, 0, _e(p), 1),
    "從中間展開": lambda i, n, p, r: (0, 0, 0.5 + 0.5 * _out(p), 0, _e(p), 1),
    "逐字模糊聚焦": lambda i, n, p, r: (0, 0, 1.6 - 0.6 * _out(p), 0, _e(p) ** 2, 1),
    "逐字打字機": lambda i, n, p, r: (0, 0, 1, 0, 1.0 if p >= 0.5 else 0.0, 1),
    "逐字盪鞦韆": lambda i, n, p, r: (0, -0.3 * (1 - _out(p)), 1, 70 * math.sin((1 - p) * 9) * (1 - p), min(1, p * 3), 1),
    "逐行出現": lambda i, n, p, r: (0, 0.6 * (1 - _out(p)), 1, 0, _e(p), 1),
}
# 進場順序（預設由左到右）
ORDER = {"隨機出現": "random", "從中間展開": "center", "逐字飛入": "random", "逐行出現": "line"}

# ---------------------------------------------------------------- 逐字出場（p = 1 還在、0 完全消失）
CHAR_OUT = {
    "逐字淡出": lambda i, n, p, r: (0, 0, 1, 0, _e(p), 1),
    "逐字掉落消失": lambda i, n, p, r: (0, 1.8 * (1 - p) ** 2, 1, 30 * (r - 0.5) * (1 - p), _e(p * 1.5), 1),
    "逐字上升消失": lambda i, n, p, r: (0, -1.0 * (1 - _e(p)), 1, 0, _e(p), 1),
    "逐字飛散": lambda i, n, p, r: (math.cos(r * 6.28) * 4 * (1 - p), math.sin(r * 6.28) * 3 * (1 - p), 1, 270 * (r - 0.5) * (1 - p),
                                _e(p), 1),
    "逐字縮小消失": lambda i, n, p, r: (0, 0, _e(p), 0, _e(p), 1),
    "逐字放大消失": lambda i, n, p, r: (0, 0, 1 + 1.5 * (1 - p), 0, _e(p), 1),
    "逐字旋轉消失": lambda i, n, p, r: (0, 0, _e(p), -360 * (1 - p), _e(p), 1),
    "逐字左滑出": lambda i, n, p, r: (-1.5 * (1 - _e(p)), 0, 1, 0, _e(p), 1),
    "逐字右滑出": lambda i, n, p, r: (1.5 * (1 - _e(p)), 0, 1, 0, _e(p), 1),
    "逐字翻轉消失": lambda i, n, p, r: (0, 0, 1, 0, min(1, p * 2), max(0.02, abs(math.cos((1 - p) * math.pi / 2)))),
    "逐字爆開": lambda i, n, p, r: (math.cos(r * 6.28) * 6 * (1 - p), math.sin(r * 6.28) * 5 * (1 - p), 1 + 2 * (1 - p), 0, _e(p), 1),
    "隨機消失": lambda i, n, p, r: (0, 0, 1, 0, _e(p), 1),
    "逐字溶解": lambda i, n, p, r: (0, 0, 1, 0, 1.0 if p > r else 0.0, 1),
    "逐字下沉": lambda i, n, p, r: (0, 0.8 * (1 - _e(p)), 1, 0, _e(p), 1),
    "逐字擠扁": lambda i, n, p, r: (0, 0, max(0.02, _e(p)), 0, min(1, p * 2), 1 / max(0.3, _e(p))),
    "逐字閃爍消失": lambda i, n, p, r: (0, 0, 1, 0, 0.0 if p < 0.3 else (1.0 if int(p * 20) % 2 else 0.2) if p < 0.8 else 1.0, 1),
    "向兩邊散開": lambda i, n, p, r: ((-2 if i < n / 2 else 2) * (1 - _e(p)), 0, 1, 0, _e(p), 1),
    "逐字墜落彈跳": lambda i, n, p, r: (0, 2.5 * (1 - p) ** 1.5, 1, 90 * (r - 0.5) * (1 - p), min(1, p * 2.5), 1),
}

# ---------------------------------------------------------------- 循環動畫（一直動）
LOOP = {
    "波浪": lambda i, n, t, r: (0, math.sin(t * 4 - i * 0.6) * 0.18, 1, 0, 1, 1),
    "彈跳": lambda i, n, t, r: (0, -abs(math.sin(t * 4 - i * 0.5)) * 0.25, 1, 0, 1, 1),
    "逐字跳動": lambda i, n, t, r: (0, -0.35 * max(0.0, math.sin((t * 6 - i * 0.9) % (n * 0.9 + 4)) if (t * 6 - i * 0.9) % (n * 0.9 + 4) < math.pi else 0), 1, 0, 1, 1),
    "抖動": lambda i, n, t, r: (math.sin(t * 47 + i * 3) * 0.04, math.cos(t * 53 + i * 5) * 0.04, 1, 0, 1, 1),
    "搖擺": lambda i, n, t, r: (0, 0, 1, math.sin(t * 3 + i * 0.4) * 12, 1, 1),
    "呼吸": lambda i, n, t, r: (0, 0, 1 + 0.08 * math.sin(t * 2.5), 0, 1, 1),
    "心跳": lambda i, n, t, r: (0, 0, 1 + 0.15 * math.exp(-((t % 1.0) * 6)), 0, 1, 1),
    "閃爍": lambda i, n, t, r: (0, 0, 1, 0, 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 6)), 1),
    "霓虹閃動": lambda i, n, t, r: (0, 0, 1, 0, 0.25 if (math.sin(t * 13 + r * 40) > 0.92 or math.sin(t * 7 + r * 20) > 0.97) else 1.0, 1),
    "漂浮": lambda i, n, t, r: (math.sin(t * 1.2 + r * 6) * 0.06, math.sin(t * 1.6 + i * 0.7) * 0.12, 1, math.sin(t + i) * 4, 1, 1),
    "果凍": lambda i, n, t, r: (0, 0, 1 + 0.1 * math.sin(t * 8 - i * 0.5), 0, 1, 1 - 0.18 * math.sin(t * 8 - i * 0.5)),
    "輪流放大": lambda i, n, t, r: (0, 0, 1 + 0.35 * max(0.0, math.cos((t * 3 - i * 0.6) % (n * 0.6 + 2)) if (t * 3 - i * 0.6) % (n * 0.6 + 2) < math.pi / 2 else 0), 0, 1, 1),
    "故障抖動": lambda i, n, t, r: ((math.sin(t * 90 + i * 7) * 0.12 if math.sin(t * 5 + r * 9) > 0.85 else 0), 0, 1, 0, 1, 1),
    "擺鐘": lambda i, n, t, r: (math.sin(t * 2.5) * 0.15, abs(math.sin(t * 2.5)) * 0.05, 1, math.sin(t * 2.5) * 6, 1, 1),
    "旋轉擺動": lambda i, n, t, r: (0, 0, 1, math.sin(t * 5 + i) * 20, 1, 1),
    "上下交錯": lambda i, n, t, r: (0, (0.12 if i % 2 else -0.12) * math.sin(t * 4), 1, 0, 1, 1),
    "逐字閃光": lambda i, n, t, r: (0, 0, 1 + 0.12 * max(0.0, math.sin(t * 5 - i * 0.7)) ** 8, 0,
                                0.55 + 0.45 * max(0.0, math.sin(t * 5 - i * 0.7)) ** 2, 1),
    "心電圖": lambda i, n, t, r: (0, -0.5 * math.exp(-(((t * 4 - i * 0.5) % (n * 0.5 + 3)) - 0.5) ** 2 * 12), 1, 0, 1, 1),
    "彈簧": lambda i, n, t, r: (0, 0, 1, 0, 1, 1 + 0.25 * math.sin(t * 9) * math.exp(-((t % 1.5) * 3))),
    "跑馬燈": lambda i, n, t, r: (0, 0, 1, 0, 0.4 + 0.6 * (1.0 if int(t * 8 - i) % 3 == 0 else 0.3), 1),
    "雨滴落下": lambda i, n, t, r: (0, ((t * 0.8 + r) % 1.0) * 0.4 - 0.2, 1, 0, 1 - ((t * 0.8 + r) % 1.0) * 0.5, 1),
    "漸漸放大": lambda i, n, t, r: (0, 0, 1 + 0.02 * t, 0, 1, 1),
}

# 整句的進出場（舊的，不是逐字）也列在同一個選單裡
WHOLE_IN = ["淡入", "卡拉OK填色", "逐字跳色", "打字機", "彈出", "左滑入", "右滑入", "上滑入", "下滑入", "放大出現", "縮小出現",
            "模糊淡入", "逐字出現", "旋轉進入", "甩入", "彈跳落下", "拉近", "滾入"]
WHOLE_OUT = ["淡出", "彈出", "左滑出", "右滑出", "上滑出", "下滑出", "放大消失", "縮小消失", "模糊淡出", "甩出", "滾出"]

ALL_IN = ["無"] + WHOLE_IN + list(CHAR_IN)
ALL_OUT = ["無"] + WHOLE_OUT + list(CHAR_OUT)
ALL_LOOP = ["無"] + list(LOOP)


def is_char(name_in, name_out, loop) -> bool:
    return name_in in CHAR_IN or name_out in CHAR_OUT or loop in LOOP


def char_transforms(n: int, lt: float, dur: float, a_in: str, a_out: str, loop: str, line_of=None):
    """每個字在這個時間點的 (dx, dy, 縮放, 旋轉, 透明度, 寬度縮放)。"""
    import random
    rnd = [random.Random(i * 7919 + 13).random() for i in range(n)]
    out = [list(I) for _ in range(n)]
    if n == 0:
        return out
    # 進場
    span_in = min(max(0.5, 0.12 * n + 0.4), max(0.4, dur * 0.45))
    char_d = min(0.5, span_in * 0.6)
    if a_in in CHAR_IN:
        order = _order(n, ORDER.get(a_in), rnd, line_of)
        if a_in == "逐字打字機":
            char_d = 0.02
        stag = (span_in - char_d) / max(1, max(order) if order else 1)
        for i in range(n):
            p = (lt - order[i] * stag) / char_d
            if p < 1:
                v = CHAR_IN[a_in](i, n, max(0.0, p), rnd[i])
                out[i] = _combine(out[i], v)
    # 出場
    span_out = min(max(0.4, 0.08 * n + 0.3), max(0.3, dur * 0.35))
    od = min(0.4, span_out * 0.6)
    if a_out in CHAR_OUT:
        order = _order(n, "random" if a_out in ("隨機消失", "逐字溶解") else ("center_out" if a_out == "向兩邊散開" else None),
                       rnd, line_of)
        stag = (span_out - od) / max(1, max(order) if order else 1)
        rem = dur - lt
        for i in range(n):
            # 最後一個字最先開始消失 → 由左到右消失
            start = span_out - order[i] * stag
            p = (rem - (start - od)) / od
            if p < 1:
                v = CHAR_OUT[a_out](i, n, max(0.0, min(1.0, p)), rnd[i])
                out[i] = _combine(out[i], v)
    # 循環
    if loop in LOOP:
        for i in range(n):
            out[i] = _combine(out[i], LOOP[loop](i, n, lt, rnd[i]))
    return out


def _order(n, kind, rnd, line_of):
    if kind == "random":
        idx = sorted(range(n), key=lambda i: rnd[i])
        o = [0] * n
        for k, i in enumerate(idx):
            o[i] = k
        return o
    if kind == "center":
        c = (n - 1) / 2
        return [abs(i - c) for i in range(n)]
    if kind == "center_out":
        c = (n - 1) / 2
        return [c - abs(i - c) for i in range(n)]
    if kind == "line" and line_of:
        return [line_of[i] * 3 for i in range(n)]
    return list(range(n))


def _combine(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] * b[2], a[3] + b[3], a[4] * b[4], a[5] * b[5]]
