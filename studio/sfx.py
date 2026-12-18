"""音效庫：全部用程式合成（沒有版權問題），第一次用時存成 wav。"""
from __future__ import annotations

import math
import os
import wave

import numpy as np

SR = 44100
CATS = ["轉場", "介面", "衝擊", "趣味", "生活", "自然"]
SFX: dict[str, tuple[str, object]] = {}


def _s(cat):
    def deco(fn):
        SFX[fn.__name__.lstrip("_")] = (cat, fn)
        return fn
    return deco


def names(cat=None):
    return [n for n, (c, _) in SFX.items() if cat in (None, "全部", c)]


def _t(d):
    return np.arange(int(SR * d), dtype=np.float32) / SR


def _env(n, a=0.01, r=0.2, total=None):
    t = np.arange(n, dtype=np.float32) / SR
    d = n / SR
    e = np.minimum(1.0, t / max(1e-4, a))
    e *= np.clip((d - t) / max(1e-4, r), 0, 1)
    return e


def _noise(d, seed=1):
    return np.random.default_rng(seed).normal(0, 1, int(SR * d)).astype(np.float32)


def _lp(x, cutoff):
    """一階低通（cutoff 可以是陣列）"""
    cutoff = np.broadcast_to(np.asarray(cutoff, np.float32), x.shape)
    a = 1 - np.exp(-2 * np.pi * cutoff / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):
        acc += a[i] * (x[i] - acc)
        y[i] = acc
    return y


def _lp_fast(x, cutoff):
    """固定截止頻率的低通（用 FFT，快）"""
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X *= 1 / np.sqrt(1 + (f / max(1.0, cutoff)) ** 4)
    return np.fft.irfft(X, len(x)).astype(np.float32)


def _bp_fast(x, lo, hi):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X *= ((f > lo) & (f < hi)).astype(np.float32)
    return np.fft.irfft(X, len(x)).astype(np.float32)


def _sweep_filter(x, f0, f1):
    """讓雜訊的頻率從 f0 掃到 f1（分段帶通）"""
    n = len(x)
    out = np.zeros_like(x)
    seg = 12
    win = np.hanning(n // seg * 2 + 2).astype(np.float32)
    for k in range(seg):
        a, b = k * n // seg, min(n, (k + 2) * n // seg)
        fc = f0 * (f1 / f0) ** (k / (seg - 1))
        part = _bp_fast(x[a:b], fc * 0.6, fc * 1.6)
        out[a:b] += part * win[:b - a]
    return out


def _tone(freq, d, shape="sine"):
    t = _t(d)
    if callable(freq):
        ph = np.cumsum(freq(t)) * 2 * np.pi / SR
    else:
        ph = 2 * np.pi * freq * t
    if shape == "sine":
        return np.sin(ph).astype(np.float32)
    if shape == "square":
        return np.sign(np.sin(ph)).astype(np.float32) * 0.6
    if shape == "saw":
        return (2 * ((ph / (2 * np.pi)) % 1) - 1).astype(np.float32) * 0.6
    if shape == "tri":
        return (2 * np.abs(2 * ((ph / (2 * np.pi)) % 1) - 1) - 1).astype(np.float32)
    return np.sin(ph).astype(np.float32)


def _norm(x, peak=0.85):
    m = float(np.max(np.abs(x)) or 1)
    return (x / m * peak).astype(np.float32)


def _stereo(x, pan=None):
    if pan is None:
        return np.stack([x, x], axis=1)
    l = x * np.cos((pan + 1) * np.pi / 4)
    r = x * np.sin((pan + 1) * np.pi / 4)
    return np.stack([l, r], axis=1)


def _exp_decay(n, tau):
    return np.exp(-np.arange(n, dtype=np.float32) / SR / tau)


# ================================================================ 轉場
def _whoosh(d, f0, f1, seed=1, pan_sweep=True):
    n = _noise(d, seed)
    x = _sweep_filter(n, f0, f1)
    t = _t(d)
    env = np.sin(np.pi * np.clip(t / d, 0, 1)) ** 1.5
    x = _norm(x * env)
    if pan_sweep:
        pan = np.linspace(-0.8, 0.8, len(x))
        return np.stack([x * np.cos((pan + 1) * np.pi / 4), x * np.sin((pan + 1) * np.pi / 4)], axis=1)
    return _stereo(x)


@_s("轉場")
def _咻短():
    return _whoosh(0.45, 400, 3000, 1)


@_s("轉場")
def _咻長():
    return _whoosh(1.1, 300, 4000, 2)


@_s("轉場")
def _咻低沉():
    return _whoosh(0.8, 120, 800, 3)


@_s("轉場")
def _咻高亮():
    return _whoosh(0.5, 1500, 8000, 4)


@_s("轉場")
def _甩動():
    a = _whoosh(0.25, 600, 4000, 5)
    b = _whoosh(0.25, 4000, 600, 6)
    return np.concatenate([a, b * 0.8])


@_s("轉場")
def _上升嗖():
    return _whoosh(0.9, 200, 6000, 7, False)


@_s("轉場")
def _下降嗖():
    return _whoosh(0.9, 6000, 200, 8, False)


@_s("轉場")
def _掃過():
    x = _whoosh(0.7, 800, 2500, 9)
    t = _t(0.7)
    shimmer = _tone(lambda t: 2000 + 3000 * t / 0.7, 0.7) * 0.15 * np.sin(np.pi * t / 0.7)
    return x + _stereo(shimmer)


# ================================================================ 介面
@_s("介面")
def _叮():
    d = 1.2
    x = sum(_tone(f, d) * a for f, a in ((1760, 1.0), (3520, 0.35), (5280, 0.12)))
    return _stereo(_norm(x * _exp_decay(len(x), 0.35)))


@_s("介面")
def _鈴聲():
    d = 1.6
    x = sum(_tone(f, d) * a for f, a in ((1318, 1.0), (2637, 0.5), (3950, 0.3), (5274, 0.15)))
    trem = 1 + 0.2 * np.sin(2 * np.pi * 6 * _t(d))
    return _stereo(_norm(x * trem * _exp_decay(len(x), 0.5)))


@_s("介面")
def _啵():
    d = 0.15
    x = _tone(lambda t: 900 * np.exp(-t * 25) + 250, d)
    return _stereo(_norm(x * _exp_decay(len(x), 0.03)))


@_s("介面")
def _點擊():
    d = 0.05
    x = _noise(d, 11) * _exp_decay(int(SR * d), 0.004) + _tone(2500, d) * _exp_decay(int(SR * d), 0.006) * 0.5
    return _stereo(_norm(x, 0.6))


@_s("介面")
def _通知音():
    a = _tone(880, 0.12) * _exp_decay(int(SR * 0.12), 0.06)
    b = _tone(1318, 0.3) * _exp_decay(int(SR * 0.3), 0.12)
    return _stereo(_norm(np.concatenate([a, b])))


@_s("介面")
def _成功():
    seq = [523, 659, 784, 1046]
    parts = [_tone(f, 0.12) * _exp_decay(int(SR * 0.12), 0.08) for f in seq[:-1]]
    parts.append(sum(_tone(f, 0.6) for f in (523, 659, 784, 1046)) * _exp_decay(int(SR * 0.6), 0.25) * 0.4)
    return _stereo(_norm(np.concatenate(parts)))


@_s("介面")
def _錯誤():
    x = (_tone(160, 0.35, "square") + _tone(167, 0.35, "square")) * _env(int(SR * 0.35), 0.005, 0.05)
    return _stereo(_norm(np.concatenate([x, np.zeros(int(SR * 0.06), np.float32), x]), 0.6))


@_s("介面")
def _金幣():
    a = _tone(988, 0.08, "square") * 0.6
    b = _tone(1318, 0.4, "square") * _exp_decay(int(SR * 0.4), 0.15) * 0.6
    return _stereo(_norm(np.concatenate([a, b]), 0.6))


@_s("介面")
def _打字聲():
    rng = np.random.default_rng(3)
    out = np.zeros(int(SR * 1.6), np.float32)
    t = 0.0
    while t < 1.5:
        n = int(SR * 0.03)
        k = _noise(0.03, int(t * 1000)) * _exp_decay(n, 0.005)
        k = _bp_fast(k, 1500, 6000)
        i = int(t * SR)
        out[i:i + n] += k * (0.6 + 0.4 * rng.random())
        t += 0.07 + rng.random() * 0.1
    return _stereo(_norm(out, 0.7))


@_s("介面")
def _倒數嗶():
    parts = []
    for f, d in ((880, 0.15), (880, 0.15), (880, 0.15), (1760, 0.5)):
        parts.append(_tone(f, d) * _env(int(SR * d), 0.005, 0.03))
        parts.append(np.zeros(int(SR * 0.85), np.float32))
    return _stereo(_norm(np.concatenate(parts[:-1]), 0.7))


@_s("介面")
def _開啟():
    x = _tone(lambda t: 400 + 1600 * t / 0.25, 0.25) * _env(int(SR * 0.25), 0.01, 0.08)
    return _stereo(_norm(x, 0.7))


@_s("介面")
def _關閉():
    x = _tone(lambda t: 2000 - 1600 * t / 0.25, 0.25) * _env(int(SR * 0.25), 0.01, 0.08)
    return _stereo(_norm(x, 0.7))


# ================================================================ 衝擊
@_s("衝擊")
def _重擊():
    d = 1.2
    body = _tone(lambda t: 120 * np.exp(-t * 3) + 35, d) * _exp_decay(int(SR * d), 0.35)
    click = _lp_fast(_noise(d, 21), 2500) * _exp_decay(int(SR * d), 0.02)
    return _stereo(_norm(body + click * 0.6))


@_s("衝擊")
def _爆炸():
    d = 2.5
    n = _noise(d, 22)
    x = _lp_fast(n, 600) * _exp_decay(len(n), 0.6) + _lp_fast(n, 3000) * _exp_decay(len(n), 0.08) * 0.5
    sub = _tone(lambda t: 60 * np.exp(-t) + 30, d) * _exp_decay(len(n), 0.5)
    return _stereo(_norm(x + sub * 0.8))


@_s("衝擊")
def _撞擊():
    d = 0.6
    n = _noise(d, 23)
    x = _bp_fast(n, 200, 4000) * _exp_decay(len(n), 0.08) + _tone(180, d) * _exp_decay(len(n), 0.12)
    return _stereo(_norm(x))


@_s("衝擊")
def _大鼓():
    d = 0.6
    x = _tone(lambda t: 150 * np.exp(-t * 20) + 50, d) * _exp_decay(int(SR * d), 0.18)
    return _stereo(_norm(x))


@_s("衝擊")
def _小鼓():
    d = 0.35
    n = _noise(d, 24)
    x = _bp_fast(n, 1500, 9000) * _exp_decay(len(n), 0.07) + _tone(190, d) * _exp_decay(len(n), 0.05) * 0.6
    return _stereo(_norm(x))


@_s("衝擊")
def _鈸():
    d = 2.0
    n = _noise(d, 25)
    x = _bp_fast(n, 5000, 16000) * _exp_decay(len(n), 0.6)
    return _stereo(_norm(x, 0.6))


@_s("衝擊")
def _低音下墜():
    d = 1.5
    x = _tone(lambda t: 120 * np.exp(-t * 1.8) + 25, d) * _env(int(SR * d), 0.01, 0.5)
    return _stereo(_norm(x))


@_s("衝擊")
def _張力上升():
    d = 3.0
    t = _t(d)
    n = _sweep_filter(_noise(d, 26), 200, 8000) * (t / d) ** 2
    tone = _tone(lambda t: 100 * 2 ** (t * 2), d, "saw") * (t / d) ** 2 * 0.3
    return _stereo(_norm(n + tone))


@_s("衝擊")
def _電影重低音():
    d = 2.5
    x = (_tone(45, d) + _tone(90, d) * 0.3) * _exp_decay(int(SR * d), 0.9)
    x += _lp_fast(_noise(d, 27), 400) * _exp_decay(int(SR * d), 0.3) * 0.5
    return _stereo(_norm(x))


@_s("衝擊")
def _玻璃碎():
    d = 1.2
    out = np.zeros(int(SR * d), np.float32)
    rng = np.random.default_rng(28)
    for i in range(40):
        st = int(rng.random() * 0.5 * SR)
        f = 3000 + rng.random() * 6000
        dd = 0.05 + rng.random() * 0.3
        tk = _tone(f, dd) * _exp_decay(int(SR * dd), dd / 4)
        out[st:st + len(tk)] += tk[:len(out) - st] * rng.random()
    out += _bp_fast(_noise(d, 29), 3000, 12000) * _exp_decay(len(out), 0.1)
    return _stereo(_norm(out))


# ================================================================ 趣味
@_s("趣味")
def _彈簧():
    d = 0.8
    x = _tone(lambda t: 300 + 200 * np.sin(2 * np.pi * 9 * t) * np.exp(-t * 3) + 150 * t, d) * _exp_decay(int(SR * d), 0.3)
    return _stereo(_norm(x))


@_s("趣味")
def _滑哨下降():
    d = 1.0
    x = _tone(lambda t: 2000 - 1600 * t / d + 30 * np.sin(2 * np.pi * 6 * t), d) * _env(int(SR * d), 0.02, 0.1)
    return _stereo(_norm(x, 0.7))


@_s("趣味")
def _滑哨上升():
    d = 1.0
    x = _tone(lambda t: 400 + 1600 * t / d + 30 * np.sin(2 * np.pi * 6 * t), d) * _env(int(SR * d), 0.02, 0.1)
    return _stereo(_norm(x, 0.7))


@_s("趣味")
def _搞笑喇叭():
    parts = []
    for f, d in ((392, 0.35), (370, 0.35), (349, 0.35), (330, 1.0)):
        x = _tone(lambda t, f=f: f * (1 - 0.03 * t) + (8 * np.sin(2 * np.pi * 5 * t) if d > 0.5 else 0), d, "saw")
        x = _lp_fast(x, 1500) * _env(int(SR * d), 0.02, 0.08)
        parts.append(x)
    return _stereo(_norm(np.concatenate(parts), 0.7))


@_s("趣味")
def _雷射():
    d = 0.3
    x = _tone(lambda t: 2500 * np.exp(-t * 10) + 200, d, "square") * _exp_decay(int(SR * d), 0.1)
    return _stereo(_norm(x, 0.6))


@_s("趣味")
def _魔法閃亮():
    d = 1.5
    out = np.zeros(int(SR * d), np.float32)
    rng = np.random.default_rng(31)
    for i in range(25):
        st = int((i / 25) * 1.0 * SR)
        f = 2000 + i * 120 + rng.random() * 400
        tk = _tone(f, 0.3) * _exp_decay(int(SR * 0.3), 0.08)
        out[st:st + len(tk)] += tk[:len(out) - st] * 0.5
    return _stereo(_norm(out, 0.7))


@_s("趣味")
def _卡通跳():
    d = 0.35
    x = _tone(lambda t: 300 + 900 * t / 0.35, d, "tri") * _env(int(SR * d), 0.01, 0.1)
    return _stereo(_norm(x, 0.7))


@_s("趣味")
def _咕咚落下():
    d = 0.5
    x = _tone(lambda t: 700 * np.exp(-t * 8) + 80, d) * _exp_decay(int(SR * d), 0.12)
    return _stereo(_norm(x))


@_s("趣味")
def _啾啾():
    parts = []
    for k in range(3):
        parts.append(_tone(lambda t: 3000 + 1500 * np.sin(np.pi * t / 0.08), 0.08) * _env(int(SR * 0.08), 0.005, 0.02))
        parts.append(np.zeros(int(SR * 0.05), np.float32))
    return _stereo(_norm(np.concatenate(parts), 0.6))


@_s("趣味")
def _歡樂號角():
    seq = [(523, 0.15), (659, 0.15), (784, 0.15), (1046, 0.6)]
    parts = [_lp_fast(_tone(f, d, "saw"), 3000) * _env(int(SR * d), 0.01, 0.05) for f, d in seq]
    return _stereo(_norm(np.concatenate(parts), 0.7))


# ================================================================ 生活
@_s("生活")
def _掌聲():
    d = 3.0
    out = np.zeros(int(SR * d), np.float32)
    rng = np.random.default_rng(41)
    for i in range(600):
        st = int(rng.random() * (d - 0.05) * SR)
        n = int(SR * 0.02)
        k = _noise(0.02, 1000 + i) * _exp_decay(n, 0.004)
        out[st:st + n] += k * rng.random()
    out = _bp_fast(out, 500, 8000)
    env = np.minimum(1, _t(d) / 0.3) * np.clip((d - _t(d)) / 0.8, 0, 1)
    return np.stack([_norm(out * env), _norm(np.roll(out, 300) * env)], axis=1)


@_s("生活")
def _拍手一聲():
    d = 0.2
    x = _bp_fast(_noise(d, 42), 800, 6000) * _exp_decay(int(SR * d), 0.02)
    return _stereo(_norm(x))


@_s("生活")
def _心跳():
    out = []
    for _ in range(3):
        for f, a in ((60, 1.0), (55, 0.7)):
            out.append(_tone(lambda t, f=f: f * np.exp(-t * 3) + 30, 0.15) * _exp_decay(int(SR * 0.15), 0.05) * a)
            out.append(np.zeros(int(SR * 0.12), np.float32))
        out.append(np.zeros(int(SR * 0.4), np.float32))
    return _stereo(_norm(np.concatenate(out)))


@_s("生活")
def _敲門():
    out = []
    for _ in range(3):
        d = 0.12
        k = _bp_fast(_noise(d, 43), 100, 1200) * _exp_decay(int(SR * d), 0.02) + _tone(140, d) * _exp_decay(int(SR * d), 0.03)
        out += [k, np.zeros(int(SR * 0.18), np.float32)]
    return _stereo(_norm(np.concatenate(out)))


@_s("生活")
def _相機快門():
    a = _bp_fast(_noise(0.04, 44), 2000, 9000) * _exp_decay(int(SR * 0.04), 0.006)
    b = _bp_fast(_noise(0.06, 45), 1000, 7000) * _exp_decay(int(SR * 0.06), 0.01)
    return _stereo(_norm(np.concatenate([a, np.zeros(int(SR * 0.07), np.float32), b])))


@_s("生活")
def _翻頁():
    d = 0.5
    t = _t(d)
    x = _bp_fast(_noise(d, 46), 1500, 7000) * np.sin(np.pi * t / d) ** 2 * (1 + 0.5 * np.sin(2 * np.pi * 30 * t))
    return _stereo(_norm(x, 0.6))


@_s("生活")
def _時鐘滴答():
    out = []
    for i in range(6):
        f = 3000 if i % 2 == 0 else 2400
        k = _tone(f, 0.03) * _exp_decay(int(SR * 0.03), 0.004) + _noise(0.03, 47 + i) * _exp_decay(int(SR * 0.03), 0.002) * 0.3
        out += [k, np.zeros(int(SR * 0.47), np.float32)]
    return _stereo(_norm(np.concatenate(out), 0.6))


@_s("生活")
def _門鈴():
    a = sum(_tone(f, 0.8) * w for f, w in ((659, 1.0), (1318, 0.3))) * _exp_decay(int(SR * 0.8), 0.4)
    b = sum(_tone(f, 1.2) * w for f, w in ((523, 1.0), (1046, 0.3))) * _exp_decay(int(SR * 1.2), 0.5)
    return _stereo(_norm(np.concatenate([a, b])))


@_s("生活")
def _電話鈴():
    out = []
    for _ in range(2):
        r = (_tone(440, 1.0) + _tone(480, 1.0)) * (0.5 + 0.5 * np.sign(np.sin(2 * np.pi * 20 * _t(1.0))))
        out += [r * 0.5, np.zeros(int(SR * 0.8), np.float32)]
    return _stereo(_norm(np.concatenate(out), 0.6))


# ================================================================ 自然
@_s("自然")
def _雨聲():
    d = 4.0
    n = _lp_fast(_noise(d, 51), 6000) * 0.4
    rng = np.random.default_rng(52)
    for i in range(400):
        st = int(rng.random() * (d - 0.02) * SR)
        k = _noise(0.01, 2000 + i) * _exp_decay(int(SR * 0.01), 0.002)
        n[st:st + len(k)] += k * rng.random() * 0.8
    return np.stack([_norm(n, 0.6), _norm(np.roll(n, 900), 0.6)], axis=1)


@_s("自然")
def _風聲():
    d = 4.0
    t = _t(d)
    n = _noise(d, 53)
    x = _sweep_filter(n, 300, 900) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.3 * t)) + _lp_fast(n, 400) * 0.5
    return _stereo(_norm(x, 0.6))


@_s("自然")
def _海浪():
    d = 5.0
    t = _t(d)
    env = (0.3 + 0.7 * np.sin(np.pi * (t % 2.5) / 2.5) ** 2)
    x = _lp_fast(_noise(d, 54), 1500) * env
    return np.stack([_norm(x, 0.6), _norm(np.roll(x, 2000), 0.6)], axis=1)


@_s("自然")
def _雷聲():
    d = 3.5
    n = _noise(d, 55)
    x = _lp_fast(n, 300) * _exp_decay(len(n), 1.0) + _lp_fast(n, 2500) * _exp_decay(len(n), 0.08) * 0.6
    rumble = _lp_fast(_noise(d, 56), 80) * (1 + np.sin(2 * np.pi * 1.3 * _t(d))) * _exp_decay(len(n), 1.2)
    return _stereo(_norm(x + rumble * 2))


@_s("自然")
def _鳥叫():
    out = np.zeros(int(SR * 2.5), np.float32)
    rng = np.random.default_rng(57)
    for i in range(7):
        st = int(rng.random() * 2.2 * SR)
        d = 0.08 + rng.random() * 0.1
        f0 = 2500 + rng.random() * 2000
        ch = _tone(lambda t, f0=f0, d=d: f0 + 1500 * np.sin(np.pi * t / d), d) * np.sin(np.pi * _t(d) / d)
        out[st:st + len(ch)] += ch[:len(out) - st]
    return _stereo(_norm(out, 0.6))


@_s("自然")
def _營火劈啪():
    d = 4.0
    base = _lp_fast(_noise(d, 58), 800) * 0.3
    rng = np.random.default_rng(59)
    for i in range(80):
        st = int(rng.random() * (d - 0.02) * SR)
        k = _bp_fast(_noise(0.02, 3000 + i), 1000, 8000) * _exp_decay(int(SR * 0.02), 0.003)
        base[st:st + len(k)] += k * rng.random()
    return _stereo(_norm(base, 0.6))


@_s("自然")
def _溪流():
    d = 4.0
    n = _noise(d, 60)
    x = _bp_fast(n, 400, 3000) * 0.5
    t = _t(d)
    for k in range(6):
        x += _tone(lambda tt, k=k: 600 + 300 * np.sin(tt * (3 + k)) + k * 150, d) * 0.04 * (0.5 + 0.5 * np.sin(t * (2 + k)))
    return np.stack([_norm(x, 0.55), _norm(np.roll(x, 1500), 0.55)], axis=1)


# ---------------------------------------------------------------- v3.10 再加
@_s("轉場")
def _倒帶():
    d = 0.9
    t = _t(d)
    f = lambda tt: 300 + 2600 * (tt / d) ** 1.5 + 80 * np.sin(tt * 60)
    x = _tone(f, d, "saw") * 0.35 + _bp_fast(_noise(d, 71), 1500, 6000) * 0.25
    x *= np.minimum(1, t / 0.05) * np.clip((d - t) / 0.12, 0, 1)
    return _stereo(_norm(_lp_fast(x, 6000), 0.7))


@_s("介面")
def _按讚():
    out = np.zeros(int(SR * 0.5), np.float32)
    for k, (f0, at) in enumerate(((880, 0.0), (1320, 0.09))):
        d = 0.35
        t = _t(d)
        x = (np.sin(2 * np.pi * f0 * t) + 0.3 * np.sin(2 * np.pi * f0 * 2 * t)) * np.exp(-t * 9)
        i = int(at * SR)
        out[i:i + len(x)] += x[:len(out) - i]
    pop = _tone(lambda tt: 300 + 900 * np.exp(-tt * 40), 0.06) * np.exp(-_t(0.06) * 50)
    out[:len(pop)] += pop * 0.8
    return _stereo(_norm(out, 0.7))


@_s("介面")
def _訊息傳送():
    d = 0.28
    t = _t(d)
    x = _tone(lambda tt: 500 + 1800 * (tt / d), d) * np.sin(np.pi * t / d) ** 2
    w = _whoosh(0.25, 1500, 5000, 72)[:, 0] * 0.25
    x[:len(w)] += w
    return _stereo(_norm(x, 0.6), None)


@_s("衝擊")
def _定格重擊():
    d = 1.6
    t = _t(d)
    shut = _bp_fast(_noise(0.05, 73), 2000, 9000) * np.exp(-_t(0.05) * 80)
    boom = _tone(lambda tt: 40 + 70 * np.exp(-tt * 12), d) * np.exp(-t * 2.2)
    tail = _lp_fast(_noise(d, 74), 900) * np.exp(-t * 2.8) * 0.6
    x = boom + tail
    x[:len(shut)] += shut * 1.5
    rev = np.zeros_like(x)
    for dl, g in ((0.05, 0.4), (0.09, 0.3), (0.15, 0.2), (0.23, 0.12)):
        k = int(dl * SR)
        rev[k:] += x[:-k] * g
    return np.stack([_norm(x + rev, 0.9), _norm(x + np.roll(rev, 600), 0.9)], axis=1)


@_s("趣味")
def _八位元跳():
    d = 0.32
    t = _t(d)
    x = _tone(lambda tt: 220 * 2 ** (tt / d * 1.6), d, "square") * np.clip((d - t) / 0.08, 0, 1)
    return _stereo(_norm(x, 0.5))


@_s("趣味")
def _升級音():
    notes = [523, 659, 784, 1047, 1319, 1568]
    step = 0.075
    out = np.zeros(int(SR * (step * len(notes) + 0.5)), np.float32)
    for k, f in enumerate(notes):
        d = 0.5 if k == len(notes) - 1 else step * 1.2
        t = _t(d)
        x = _tone(f, d, "square") * np.exp(-t * (3 if k == len(notes) - 1 else 12))
        i = int(k * step * SR)
        out[i:i + len(x)] += x
    return _stereo(_norm(out, 0.5))


@_s("生活")
def _煙火():
    d = 3.0
    out = np.zeros(int(SR * d), np.float32)
    wd = 0.9                                              # 咻～往上
    wt = _t(wd)
    whistle = _tone(lambda tt: 900 + 1400 * tt / wd, wd) * 0.25 * np.minimum(1, wt / 0.1)
    out[:len(whistle)] += whistle + _bp_fast(_noise(wd, 75), 2000, 6000) * 0.08
    bd = d - wd                                           # 碰！＋劈哩啪啦
    bt = _t(bd)
    boom = _lp_fast(_noise(bd, 76), 400) * np.exp(-bt * 3) * 3 + _tone(lambda tt: 50 + 60 * np.exp(-tt * 10), bd) * np.exp(-bt * 4)
    rng = np.random.default_rng(77)
    crack = np.zeros(len(bt), np.float32)
    for _ in range(70):
        i = int(rng.uniform(0.15, bd - 0.1) * SR)
        c = rng.normal(0, 1, 300).astype(np.float32) * np.exp(-np.arange(300) / 40)
        crack[i:i + 300] += c * rng.uniform(0.2, 0.6) * math.exp(-(i / SR) * 0.8)
    i0 = int(wd * SR)
    out[i0:i0 + len(bt)] += boom + _bp_fast(crack, 1500, 9000) * 1.2
    return np.stack([_norm(out, 0.85), _norm(np.roll(out, 300), 0.85)], axis=1)


@_s("生活")
def _腳步聲():
    d = 2.4
    out = np.zeros(int(SR * d), np.float32)
    for k in range(5):
        i = int((0.1 + k * 0.45) * SR)
        sd = 0.12
        st = _t(sd)
        x = _lp_fast(_noise(sd, 80 + k), 700) * np.exp(-st * 35) * (1.0 if k % 2 == 0 else 0.8)
        x += _tone(90, sd) * np.exp(-st * 40) * 0.6
        out[i:i + len(x)] += x
    return np.stack([_norm(out, 0.7), _norm(out * 0.8, 0.6)], axis=1)


@_s("自然")
def _蟲鳴夜晚():
    d = 4.0
    t = _t(d)
    x = np.zeros(len(t), np.float32)
    for k, (f, r) in enumerate(((4300, 14), (4700, 17), (3900, 11))):
        chirp = np.sin(2 * np.pi * f * t) * (np.sin(2 * np.pi * r * t) > 0.3)
        gate = (np.sin(2 * np.pi * (0.6 + 0.2 * k) * t + k) > 0).astype(np.float32)
        x += chirp * gate * (0.25 - 0.05 * k)
    x = _lp_fast(x.astype(np.float32), 7000) + _lp_fast(_noise(d, 90), 300) * 0.05
    return np.stack([_norm(x, 0.45), _norm(np.roll(x, 2000), 0.45)], axis=1)



@_s("趣味")
def _可愛叮咚():
    out = np.zeros(int(SR * 0.9), np.float32)
    for f, at in ((1568, 0.0), (1175, 0.18)):
        d = 0.7
        t = _t(d)
        x = (np.sin(2 * np.pi * f * t) + 0.25 * np.sin(2 * np.pi * f * 3.9 * t) * np.exp(-t * 20)) * np.exp(-t * 5)
        i = int(at * SR)
        out[i:i + len(x)] += x[:len(out) - i]
    return _stereo(_norm(out, 0.6))


@_s("趣味")
def _泡泡破():
    d = 0.12
    t = _t(d)
    x = _tone(lambda tt: 600 + 2400 * (tt / d), d) * np.exp(-t * 40)
    x += _bp_fast(_noise(d, 91), 2000, 8000) * np.exp(-t * 90) * 0.4
    return _stereo(_norm(x, 0.6))


@_s("趣味")
def _玩具吱吱():
    out = np.zeros(int(SR * 0.7), np.float32)
    for k, at in enumerate((0.0, 0.32)):
        d = 0.25
        t = _t(d)
        f = lambda tt, k=k: 900 + 500 * np.sin(np.pi * tt / d) + 60 * np.sin(tt * 90)
        x = _tone(f, d, "saw") * np.sin(np.pi * t / d)
        x = _lp_fast(x, 4000)
        i = int(at * SR)
        out[i:i + len(x)] += x[:len(out) - i]
    return _stereo(_norm(out, 0.5))


@_s("生活")
def _音樂盒():
    mel = [76, 79, 84, 83, 79, 76, 74, 76, 79, 72]
    step = 0.28
    out = np.zeros(int(SR * (step * len(mel) + 1.2)), np.float32)
    for k, m in enumerate(mel):
        f = 440 * 2 ** ((m - 69) / 12)
        d = 1.2
        t = _t(d)
        x = (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * f * 2 * t) + 0.15 * np.sin(2 * np.pi * f * 4.2 * t)) \
            * np.exp(-t * 3.5) * np.minimum(1, t / 0.002)
        i = int(k * step * SR)
        out[i:i + len(x)] += x[:len(out) - i]
    rev = np.zeros_like(out)
    for dl, g in ((0.04, 0.3), (0.07, 0.2), (0.11, 0.12)):
        k = int(dl * SR)
        rev[k:] += out[:-k] * g
    return np.stack([_norm(out + rev, 0.55), _norm(out + np.roll(rev, 500), 0.55)], axis=1)



# ---------------------------------------------------------------- v3.12 再加（只能加在最後：檔名用索引）
@_s("介面")
def _視訊來電():
    """手機視訊來電的鈴聲：上行三音、停一下、再一次。"""
    notes = [72, 76, 79, 84]
    out = []
    for _ in range(2):
        for k, m in enumerate(notes):
            f = 440 * 2 ** ((m - 69) / 12)
            d = 0.16
            t = _t(d)
            x = (np.sin(2 * np.pi * f * t) + 0.25 * np.sin(2 * np.pi * f * 3 * t)) * np.exp(-t * 7) * np.minimum(1, t / 0.004)
            out.append(x.astype(np.float32))
        out.append(np.zeros(int(SR * 0.45), np.float32))
    return _stereo(_norm(np.concatenate(out), 0.6))


@_s("轉場")
def _新聞片頭():
    """電視新聞開場：銅管和弦重音＋定音鼓滾奏＋上揚掃頻。"""
    d = 1.8
    t = _t(d)
    roll = _lp_fast(_noise(0.7, 81), 300) * (0.4 + 0.6 * (np.abs(np.sin(2 * np.pi * 14 * _t(0.7)))))
    roll *= np.linspace(0.2, 1.0, len(roll))
    out = np.zeros(len(t), np.float32)
    out[:len(roll)] += roll * 0.8
    hit = int(0.7 * SR)
    hd = d - 0.7
    th = _t(hd)
    chord = sum(_tone(440 * 2 ** ((m - 69) / 12), hd, "saw") for m in (55, 62, 67, 71, 74)) / 5
    chord = _lp_fast(chord, 2600) * np.exp(-th * 1.6) * np.minimum(1, th / 0.01)
    boom = _tone(lambda tt: 55 + 60 * np.exp(-tt * 20), hd) * np.exp(-th * 4)
    out[hit:hit + len(chord)] += chord * 0.9 + boom * 0.8
    rise = _tone(lambda tt: 300 + 1500 * (tt / 0.7) ** 2, 0.7) * np.linspace(0, 0.25, int(0.7 * SR))
    out[:len(rise)] += rise
    return _stereo(_norm(out, 0.8))


@_s("趣味")
def _愛心彈出():
    """雙擊愛心：啵一聲＋閃亮上行。"""
    out = np.zeros(int(SR * 0.6), np.float32)
    pop = _tone(lambda tt: 250 + 1100 * np.exp(-tt * 35), 0.08) * np.exp(-_t(0.08) * 40)
    out[:len(pop)] += pop
    for k, m in enumerate((88, 91, 96)):
        f = 440 * 2 ** ((m - 69) / 12)
        d = 0.3
        t = _t(d)
        x = np.sin(2 * np.pi * f * t) * np.exp(-t * 12)
        i = int((0.05 + k * 0.05) * SR)
        out[i:i + len(x)] += x[:len(out) - i] * 0.5
    return _stereo(_norm(out, 0.65))


@_s("生活")
def _相機連拍():
    """快門連拍 5 張。"""
    out = []
    for k in range(5):
        a = _bp_fast(_noise(0.03, 90 + k), 2500, 9000) * _exp_decay(int(SR * 0.03), 0.005)
        b = _bp_fast(_noise(0.04, 95 + k), 1200, 7000) * _exp_decay(int(SR * 0.04), 0.008) * 0.7
        out += [a, np.zeros(int(SR * 0.03), np.float32), b, np.zeros(int(SR * 0.05), np.float32)]
    return _stereo(_norm(np.concatenate(out), 0.7))


@_s("介面")
def _金幣():
    """遊戲吃金幣：兩個音快速往上。"""
    out = []
    for f, d in ((988, 0.07), (1319, 0.35)):
        t = _t(d)
        x = _tone(f, d, "square") * 0.4 * np.exp(-t * (2 if d > 0.1 else 0)) * np.clip((d - t) / 0.05, 0, 1)
        out.append(x.astype(np.float32))
    return _stereo(_norm(_lp_fast(np.concatenate(out), 7000), 0.5))


@_s("介面")
def _完成打勾():
    """完成提示：柔和的三和弦叮。"""
    d = 1.0
    t = _t(d)
    x = np.zeros(len(t), np.float32)
    for k, m in enumerate((79, 83, 86)):
        f = 440 * 2 ** ((m - 69) / 12)
        i = int(k * 0.06 * SR)
        tt = t[:len(t) - i]
        x[i:] += (np.sin(2 * np.pi * f * tt) + 0.2 * np.sin(2 * np.pi * f * 2 * tt)) * np.exp(-tt * 4) * np.minimum(1, tt / 0.003)
    return _stereo(_norm(x, 0.55))


@_s("生活")
def _雪橇鈴鐺():
    """聖誕雪橇鈴：一串小鈴一起搖（高頻金屬泛音、每 0.12 秒搖一次）。"""
    d = 2.0
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    rng = np.random.default_rng(7)
    shakes = np.arange(0.0, d - 0.25, 0.125)
    for k, t0 in enumerate(shakes):
        for b in range(4):
            f = 2600 + rng.random() * 1400
            i = int((t0 + rng.random() * 0.02) * SR)
            L = min(n - i, int(SR * 0.25))
            tt = np.arange(L, dtype=np.float32) / SR
            v = (np.sin(2 * np.pi * f * tt) + 0.5 * np.sin(2 * np.pi * f * 2.76 * tt)
                 + 0.3 * np.sin(2 * np.pi * f * 5.4 * tt)) * np.exp(-tt * 22) * (0.6 + 0.4 * (k % 2))
            x[i:i + L] += v
    x *= _env(n, 0.02, 0.5)
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _鞭炮():
    """過年鞭炮：一連串劈哩啪啦（短促爆裂雜訊，越來越密再停）。"""
    d = 2.4
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    rng = np.random.default_rng(11)
    t0 = 0.02
    while t0 < d - 0.15:
        i = int(t0 * SR)
        L = min(n - i, int(SR * (0.04 + rng.random() * 0.05)))
        tt = np.arange(L, dtype=np.float32) / SR
        burst = rng.normal(0, 1, L).astype(np.float32) * np.exp(-tt * (60 + rng.random() * 50))
        x[i:i + L] += burst * (0.5 + rng.random() * 0.5)
        t0 += 0.03 + rng.random() * 0.07
    x = 0.7 * x + 0.3 * _lp_fast(x, 900)
    x *= _env(n, 0.005, 0.3)
    return _stereo(_norm(x, 0.7))


@_s("生活")
def _粉筆寫字():
    """粉筆在黑板上寫字：一筆一筆沙沙的摩擦聲（高頻雜訊，筆畫間短暫停）。"""
    d = 1.1
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    rng = np.random.default_rng(23)
    t0 = 0.02
    while t0 < d - 0.12:
        L = int(SR * (0.07 + rng.random() * 0.12))
        i = int(t0 * SR)
        L = min(L, n - i)
        tt = np.arange(L, dtype=np.float32) / SR
        nz = rng.normal(0, 1, L).astype(np.float32)
        hp = nz - _lp_fast(nz, 2500)
        grit = 0.6 + 0.4 * (rng.random(L) > 0.5)              # 顆粒感
        env = np.clip(np.sin(np.pi * tt / max(1e-3, tt[-1] if L > 1 else 1)), 0, 1) ** 0.6
        x[i:i + L] += hp * grit.astype(np.float32) * env * (0.6 + rng.random() * 0.4)
        t0 += L / SR + 0.03 + rng.random() * 0.06
    x *= _env(n, 0.005, 0.08)
    return _stereo(_norm(x, 0.45))


@_s("生活")
def _起跑槍():
    """運動會起跑槍：很短的爆裂聲＋低頻一拳＋操場回音。"""
    d = 1.4
    n = int(SR * d)
    t = _t(d)
    x = _noise(d, 77) * _exp_decay(n, 0.012)
    x += np.sin(2 * np.pi * 90 * t) * _exp_decay(n, 0.04) * 1.2
    x = 0.6 * x + 0.4 * _lp_fast(x, 3000)
    out = x.copy()
    for k, (dl, g) in enumerate(((0.11, 0.35), (0.23, 0.22), (0.41, 0.13), (0.62, 0.07))):
        i = int(dl * SR)
        out[i:] += _lp_fast(x[:n - i], 1800 - k * 300) * g
    out *= _env(n, 0.001, 0.3)
    return np.stack([_norm(out, 0.8), _norm(np.roll(out, 220), 0.8)], axis=1)


@_s("生活")
def _哨聲():
    """裁判哨子：約 2.9kHz 的尖音，裡面的小球讓聲音快速顫動（嗶——嗶）。"""
    d = 0.9
    t = _t(d)
    trill = 1 + 0.035 * np.sin(2 * np.pi * 34 * t)
    ph = 2 * np.pi * np.cumsum(2900 * trill) / SR
    x = np.sin(ph) + 0.25 * np.sin(2 * ph) + 0.08 * _noise(d, 5)
    am = 0.75 + 0.25 * np.sin(2 * np.pi * 34 * t)
    env = np.ones_like(t)
    env[t < 0.25] = 1
    env[(t >= 0.25) & (t < 0.33)] = 0.15                      # 嗶、嗶——
    x = x * am * env * _env(len(t), 0.01, 0.08)
    return _stereo(_norm(x.astype(np.float32), 0.5))


@_s("生活")
def _鐵捲門():
    """鐵捲門拉起來：一片片鐵片「喀啦喀啦」快速撞擊（越拉越快），最後「匡」一聲停住。"""
    d = 1.0
    n = int(SR * d)
    t = _t(d)
    x = np.zeros(n, np.float32)
    rng = np.random.default_rng(31)
    pos, gap = 0.0, 0.055
    while pos < 0.72:
        i = int(pos * SR)
        m = min(n - i, int(0.04 * SR))
        hit = _bp_fast(_noise(0.04, int(pos * 1000) + 3)[:m], 900, 5200) * _exp_decay(m, 0.008)
        x[i:i + m] += hit * (0.6 + 0.4 * rng.random())
        pos += gap
        gap = max(0.022, gap * 0.93)
    i = int(0.74 * SR)
    m = n - i
    tt = t[:m]
    clang = (np.sin(2 * np.pi * 420 * tt) + 0.6 * np.sin(2 * np.pi * 1130 * tt) + 0.3 * np.sin(2 * np.pi * 2380 * tt)) * _exp_decay(m, 0.08)
    x[i:] += clang * 0.7 + _noise(d, 8)[:m] * _exp_decay(m, 0.01) * 0.6
    x *= _env(n, 0.002, 0.15)
    return np.stack([_norm(x, 0.7), _norm(np.roll(x, 160), 0.7)], axis=1)


@_s("生活")
def _毛筆書寫():
    """毛筆在宣紙上寫字：柔和的「唰－」一筆一筆（中低頻擦紙聲，有起筆頓、收筆輕）。"""
    d = 1.2
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    rng = np.random.default_rng(41)
    t0 = 0.03
    while t0 < d - 0.2:
        L = min(int(SR * (0.12 + rng.random() * 0.16)), n - int(t0 * SR))
        i = int(t0 * SR)
        tt = np.arange(L, dtype=np.float32) / max(1, L)
        nz = rng.normal(0, 1, L).astype(np.float32)
        band = _bp_fast(nz, 500, 2600)
        env = (np.minimum(1.0, tt / 0.12) * np.clip((1 - tt) / 0.5, 0, 1)) ** 0.8
        env *= 1.0 + 0.6 * np.exp(-tt * 18)                 # 起筆頓一下比較重
        x[i:i + L] += band * env * (0.7 + rng.random() * 0.3)
        t0 += L / SR + 0.06 + rng.random() * 0.08
    x *= _env(n, 0.005, 0.1)
    return _stereo(_norm(x, 0.4))


@_s("生活")
def _倒咖啡():
    """倒咖啡／牛奶：細細的水流聲＋杯裡咕嚕小泡泡，音調慢慢升高（杯子變滿）。"""
    d = 1.3
    n = int(SR * d)
    t = _t(d)
    rng = np.random.default_rng(43)
    nz = _noise(d, 44)
    lo = 700 + 900 * t / d
    stream = _bp_fast(nz, 600, 3200) * 0.5
    x = stream * (0.6 + 0.4 * np.sin(2 * np.pi * 9 * t) ** 2)
    k = 0.03
    while k < d - 0.08:
        i = int(k * SR)
        m = min(n - i, int(0.05 * SR))
        f = float(lo[i]) * (0.9 + rng.random() * 0.4)
        tt = t[:m]
        x[i:i + m] += np.sin(2 * np.pi * (f * tt + 400 * tt * tt)) * _exp_decay(m, 0.012) * (0.25 + rng.random() * 0.3)
        k += 0.025 + rng.random() * 0.05
    x *= _env(n, 0.05, 0.25)
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _放映機():
    """老式放映機：膠卷「喀喀喀」快速轉動（每秒 24 下）＋馬達低鳴，慢慢起來、慢慢停。"""
    d = 1.6
    n = int(SR * d)
    t = _t(d)
    x = np.sin(2 * np.pi * 96 * t) * 0.12 + np.sin(2 * np.pi * 192 * t) * 0.05
    k = 0.0
    while k < d:
        i = int(k * SR)
        m = min(n - i, int(0.012 * SR))
        if m <= 0:
            break
        x[i:i + m] += _bp_fast(_noise(0.012, int(k * 997) + 5)[:m], 1500, 6000) * _exp_decay(m, 0.003) * 0.8
        k += 1 / 24
    x *= _env(n, 0.15, 0.3)
    return _stereo(_norm(x.astype(np.float32), 0.45))


@_s("可愛")
def _咕嚕氣泡():
    """水裡冒泡泡「咕嚕咕嚕」：一串往上滑的小水泡聲（音調越來越高），有遠有近。"""
    d = 1.4
    n = int(SR * d)
    t = _t(d)
    rng = np.random.default_rng(57)
    x = _bp_fast(_noise(d, 58), 150, 700) * 0.06
    k = 0.02
    while k < d - 0.1:
        i = int(k * SR)
        m = min(n - i, int(0.07 * SR))
        f = 300 + rng.random() * 500 + 400 * k / d
        tt = t[:m]
        x[i:i + m] += np.sin(2 * np.pi * (f * tt + 2600 * tt * tt)) * _exp_decay(m, 0.02) * (0.2 + rng.random() * 0.45)
        k += 0.04 + rng.random() * 0.09
    x *= _env(n, 0.03, 0.3)
    return _stereo(_norm(x.astype(np.float32), 0.5))


@_s("轉場")
def _方塊翻牌():
    """很多小方塊一塊一塊翻過去：「喀喀喀喀」一串木牌輕響由慢變快再停。"""
    d = 1.5
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    rng = np.random.default_rng(61)
    k, gap = 0.0, 0.07
    while k < d - 0.05:
        i = int(k * SR)
        m = min(n - i, int(0.02 * SR))
        f = 1800 + rng.random() * 1400
        x[i:i + m] += _bp_fast(_noise(0.02, int(k * 1000) + 9)[:m], f * 0.6, f * 1.6) * _exp_decay(m, 0.004) * (0.5 + rng.random() * 0.5)
        k += gap * (0.7 + rng.random() * 0.6)
        gap = max(0.022, gap * 0.9)
    return _stereo(_norm(x, 0.45))


@_s("自然")
def _熱氣球噴火():
    """熱氣球的燃燒器「呼——」：低沉的火焰噴氣聲（低頻雜訊＋一點嘶嘶），一下大起來再慢慢收。"""
    d = 1.6
    n = int(SR * d)
    t = _t(d)
    roar = _bp_fast(_noise(d, 71), 60, 420) * 0.9 + _bp_fast(_noise(d, 72), 1800, 5200) * 0.18
    flick = 1 + 0.25 * np.sin(2 * np.pi * 13 * t) * np.sin(2 * np.pi * 2.1 * t)
    x = roar * flick * _env(n, 0.08, 0.7)
    return _stereo(_norm(x.astype(np.float32), 0.55))


@_s("介面")
def _捷運到站():
    """捷運到站提示音：三個音「叮—咚—噹」往下走（像車站廣播前的鐘聲），柔和有回音。"""
    d = 2.2
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    for k, f in enumerate((1046.5, 880.0, 698.5)):
        i = int(k * 0.36 * SR)
        m = n - i
        tt = _t(m / SR)[:m]
        tone = np.sin(2 * np.pi * f * tt) + 0.35 * np.sin(2 * np.pi * f * 2 * tt) + 0.12 * np.sin(2 * np.pi * f * 3.01 * tt)
        x[i:] += (tone * _exp_decay(m, 0.45) * 0.5).astype(np.float32)
    # 簡單回音
    dl = int(0.11 * SR)
    x[dl:] += x[:-dl] * 0.25
    return _stereo(_norm(x, 0.5))


@_s("介面")
def _收據列印():
    """感熱收據機印出來：「嘰嘰嘰——」一串快速的小馬達步進聲，最後「喀」撕紙。"""
    d = 1.5
    n = int(SR * d)
    t = _t(d)
    x = np.zeros(n, np.float32)
    run = int(1.15 * SR)
    # 步進馬達：每秒 90 下的小脈衝＋中高頻嗡
    step = (np.sin(2 * np.pi * 90 * t[:run]) > 0.6).astype(np.float32)
    buzz = _bp_fast(_noise(1.15, 81)[:run], 1500, 4200) * step * 0.6 + np.sin(2 * np.pi * 540 * t[:run]) * 0.12
    x[:run] = buzz * _env(run, 0.03, 0.08)
    # 撕紙「喀」
    i = int(1.25 * SR)
    m = int(0.09 * SR)
    x[i:i + m] += _bp_fast(_noise(0.09, 82)[:m], 900, 6000) * _exp_decay(m, 0.03) * 0.9
    return _stereo(_norm(x, 0.45))


@_s("生活")
def _汽車駛過():
    """車子從左邊開過去右邊：引擎低鳴＋輪胎沙沙，音高由高變低（都卜勒），聲音左右移動。"""
    d = 2.4
    n = int(SR * d)
    t = _t(d)
    p = np.clip(t / d, 0, 1)
    f = 110 * (1.18 - 0.36 / (1 + np.exp(-(p - 0.5) * 12)))
    ph = 2 * np.pi * np.cumsum(f) / SR
    eng = np.sin(ph) + 0.5 * np.sin(2 * ph) + 0.25 * np.sin(3 * ph)
    tire = _bp_fast(_noise(d, 83), 250, 2500)
    near = np.exp(-((p - 0.5) / 0.2) ** 2)
    mono = (eng * 0.35 + tire * 0.9) * (0.15 + 0.85 * near) * _env(n, 0.2, 0.4)
    mono = _norm(mono.astype(np.float32), 0.6)
    pan = np.clip(p * 1.4 - 0.2, 0, 1)
    return np.stack([mono * np.sqrt(1 - pan), mono * np.sqrt(pan)], axis=1).astype(np.float32)


@_s("生活")
def _電梯到達():
    """電梯到了：「叮—咚」兩個柔和的鐘聲，接著門「唰」一聲滑開。"""
    d = 2.2
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    for st, f in ((0.0, 1046.5), (0.38, 784.0)):
        i = int(st * SR)
        m = n - i
        tt = np.arange(m, dtype=np.float32) / SR
        b = (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(2 * np.pi * f * 2.01 * tt) + 0.12 * np.sin(2 * np.pi * f * 3.0 * tt))
        x[i:] += b * np.exp(-tt / 0.55) * np.minimum(1, tt / 0.004) * 0.7
    i = int(1.0 * SR)
    m = int(0.9 * SR)
    sl = _bp_fast(_noise(0.9, 91), 300, 3000)[:m] * np.clip(np.sin(np.pi * np.linspace(0, 1, m, dtype=np.float32)), 0, 1) ** 1.5
    x[i:i + m] += sl * 0.25
    return _stereo(_norm(x, 0.6))


@_s("轉場")
def _鋼琴滑音():
    """鋼琴從低到高「嚕——」一串滑音（默片、揭曉、搞笑登場）。"""
    notes = [262 * 2 ** (k / 12) for k in (0, 2, 4, 5, 7, 9, 11, 12, 14, 16, 17, 19, 21, 23, 24, 26, 28, 29, 31)]
    step = 0.045
    d = step * len(notes) + 1.0
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    for k, f in enumerate(notes):
        i = int(k * step * SR)
        m = n - i
        tt = np.arange(m, dtype=np.float32) / SR
        tone = np.sin(2 * np.pi * f * tt) + 0.4 * np.sin(2 * np.pi * f * 2 * tt) + 0.15 * np.sin(2 * np.pi * f * 3 * tt)
        x[i:] += tone * np.exp(-tt / (0.35 if k < len(notes) - 1 else 0.8)) * np.minimum(1, tt / 0.003) * (0.5 + 0.5 * k / len(notes))
    return _stereo(_norm(x, 0.55))


@_s("生活")
def _扭蛋轉動():
    """扭蛋機：把手「喀啦喀啦」轉一圈，扭蛋「咚隆」掉下來，最後「啵」打開。"""
    d = 1.9
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    for k in range(8):                                       # 棘輪喀啦聲
        i = int((0.05 + k * 0.075) * SR)
        m = int(0.03 * SR)
        x[i:i + m] += _bp_fast(_noise(0.03, 100 + k)[:m], 1800, 6000) * _exp_decay(m, 0.006) * 0.8
    for k, (st, a) in enumerate(((0.75, 1.0), (0.98, 0.5), (1.1, 0.25))):   # 掉下來彈兩下
        i = int(st * SR)
        m = int(0.12 * SR)
        tt = np.arange(m, dtype=np.float32) / SR
        x[i:i + m] += (np.sin(2 * np.pi * 220 * tt) * 0.6 + _bp_fast(_noise(0.12, 120 + k)[:m], 300, 2500) * 0.5) \
            * np.exp(-tt / 0.03) * a
    i = int(1.45 * SR)
    m = int(0.1 * SR)
    tt = np.arange(m, dtype=np.float32) / SR
    x[i:i + m] += np.sin(2 * np.pi * (500 + 900 * tt / 0.1) * tt) * np.exp(-tt / 0.03) * 0.8
    return _stereo(_norm(x, 0.55))


@_s("生活")
def _球場歡呼():
    """球場觀眾歡呼：人聲雜訊一下子湧上來、「喔——」的低沉合聲，再慢慢退。"""
    d = 3.2
    n = int(SR * d)
    t = _t(d)
    crowd = _bp_fast(_noise(d, 131), 250, 3500)
    vow = sum(np.sin(2 * np.pi * f * t + ph) for f, ph in ((190, 0.0), (240, 1.0), (300, 2.0), (370, 0.5)))
    vow *= (1 + 0.3 * np.sin(2 * np.pi * 5.5 * t))
    env = np.minimum(1, t / 0.35) * np.exp(-np.maximum(0, t - 1.2) / 0.9)
    clap = np.zeros(n, np.float32)
    rnd = np.random.default_rng(132)
    for st in rnd.uniform(0.2, 2.6, 60):
        i = int(st * SR)
        m = int(0.02 * SR)
        if i + m < n:
            clap[i:i + m] += _bp_fast(_noise(0.02, int(st * 1000))[:m], 800, 5000) * _exp_decay(m, 0.004) * rnd.uniform(0.2, 0.6)
    mono = (crowd * 0.8 + vow * 0.08) * env + clap * env
    l = mono + np.roll(crowd, 977) * env * 0.3
    r = mono + np.roll(crowd, 2311) * env * 0.3
    return np.stack([_norm(l, 0.55), _norm(r, 0.55)], axis=1).astype(np.float32)


@_s("生活")
def _磁鐵吸附():
    """磁鐵貼到冰箱上：短促「喀」一聲（金屬碰撞）＋一點點回彈。"""
    d = 0.5
    n = int(SR * d)
    t = _t(d)
    x = np.zeros(n, np.float32)
    for k, (st, a) in enumerate(((0.02, 1.0), (0.085, 0.35))):
        i = int(st * SR)
        m = int(0.08 * SR)
        tt = np.arange(m, dtype=np.float32) / SR
        tone = sum(np.sin(2 * np.pi * f * tt) * w for f, w in ((1850, 0.5), (3100, 0.3), (5200, 0.2)))
        x[i:i + m] += (tone * 0.5 + _bp_fast(_noise(0.08, 140 + k)[:m], 1500, 8000) * 0.9) * np.exp(-tt / 0.012) * a
    x += _bp_fast(_noise(d, 142), 80, 400) * np.exp(-t / 0.03) * 0.3
    return _stereo(_norm(x, 0.6))


@_s("生活")
def _剪刀剪紙():
    """剪刀剪紙：三下「喀嚓」（刀片摩擦沙沙＋合起來的喀）。"""
    d = 1.1
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    for k, st in enumerate((0.03, 0.36, 0.69)):
        i = int(st * SR)
        m = int(0.22 * SR)
        tt = np.arange(m, dtype=np.float32) / SR
        swish = _bp_fast(_noise(0.22, 150 + k)[:m], 2500, 9000) * np.sin(np.pi * np.minimum(1, tt / 0.18)) ** 2 * 0.5
        j = int(0.17 * SR)
        mm = m - j
        tk = np.arange(mm, dtype=np.float32) / SR
        click = np.zeros(m, np.float32)
        click[j:] = (np.sin(2 * np.pi * 2600 * tk) * 0.6 + _bp_fast(_noise(0.22, 160 + k)[:mm], 2000, 7000)) * np.exp(-tk / 0.008)
        x[i:i + m] += swish + click
    return _stereo(_norm(x, 0.55))


@_s("生活")
def _轉盤轉動():
    """幸運轉盤：指針打在釘子上「喀喀喀」越來越慢，停下來「叮～」。"""
    d = 3.0
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    # 轉盤角度 = 1-(1-p)^3（和畫面一樣），每過一格喀一下
    T = 2.3
    pts = []
    total = 26
    for k in range(1, total):
        p = 1 - (1 - k / total) ** (1 / 3)
        pts.append(p * T)
    m = int(0.03 * SR)
    tt = np.arange(m, dtype=np.float32) / SR
    for k, st in enumerate(pts):
        i = int(st * SR)
        if i + m >= n:
            break
        click = (np.sin(2 * np.pi * 2300 * tt) * 0.5 + _bp_fast(_noise(0.03, 170 + k)[:m], 1800, 7000)) * np.exp(-tt / 0.006)
        x[i:i + m] += click * (0.7 + 0.3 * (k % 2))
    i = int((T + 0.08) * SR)
    md = n - i
    tk = np.arange(md, dtype=np.float32) / SR
    bell = sum(np.sin(2 * np.pi * f * tk) * w for f, w in ((1320, 0.55), (1980, 0.25), (2640, 0.15)))
    x[i:] += bell * np.exp(-tk / 0.35) * 0.8
    return _stereo(_norm(x, 0.55))


@_s("生活")
def _拉百葉窗():
    """拉百葉窗：葉片轉動「刷啦啦」一串細碎的塑膠碰撞＋拉繩。"""
    d = 1.0
    n = int(SR * d)
    t = _t(d)
    x = np.zeros(n, np.float32)
    rnd = np.random.default_rng(181)
    m = int(0.025 * SR)
    tt = np.arange(m, dtype=np.float32) / SR
    for k in range(22):
        st = 0.04 + k * 0.03 + rnd.uniform(-0.008, 0.008)
        i = int(st * SR)
        if i + m >= n:
            break
        f = rnd.uniform(2600, 4200)
        tick = (np.sin(2 * np.pi * f * tt) * 0.4 + _bp_fast(_noise(0.025, 190 + k)[:m], 2500, 9000)) * np.exp(-tt / 0.005)
        x[i:i + m] += tick * rnd.uniform(0.4, 0.9) * math.sin(math.pi * min(1.0, (k + 1) / 22))
    env = np.sin(np.pi * np.clip(t / 0.75, 0, 1)) ** 2
    x += _bp_fast(_noise(d, 199), 700, 3000) * env * 0.12
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _抽屜拉開():
    """抽屜拉開：木頭滑軌「嘶——」摩擦＋最後「叩」一聲停住。"""
    d = 0.75
    n = int(SR * d)
    t = _t(d)
    x = np.zeros(n, np.float32)
    env = np.clip(t / 0.06, 0, 1) * np.clip((0.5 - t) / 0.12, 0, 1)
    rub = _bp_fast(_noise(d, 211), 250, 1800) * (1 + 0.4 * np.sin(2 * np.pi * 23 * t))
    x += rub * env * 0.5
    i = int(0.5 * SR)
    m = n - i
    tk = np.arange(m, dtype=np.float32) / SR
    knock = (np.sin(2 * np.pi * 180 * tk) * 0.8 + np.sin(2 * np.pi * 410 * tk) * 0.35) * np.exp(-tk / 0.05)
    knock += _bp_fast(_noise(m / SR + 0.001, 212)[:m], 400, 3000) * np.exp(-tk / 0.012) * 0.6
    x[i:] += knock
    return _stereo(_norm(x, 0.55))


@_s("生活")
def _懷舊開機():
    """懷舊開機：柔和的四個和弦音慢慢疊起來＋亮亮的尾音。"""
    d = 2.2
    t = _t(d)
    x = np.zeros_like(t)
    for k, f in enumerate((261.63, 392.0, 523.25, 659.25)):
        st = k * 0.12
        tt = np.clip(t - st, 0, None)
        on = (t >= st).astype(np.float32)
        env = on * np.clip(tt / 0.08, 0, 1) * np.exp(-tt / 1.1)
        x += (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * f * 2 * t) + 0.12 * np.sin(2 * np.pi * f * 3.01 * t)) * env * 0.3
    tt = np.clip(t - 0.5, 0, None)
    x += np.sin(2 * np.pi * 1046.5 * t) * (t >= 0.5) * np.exp(-tt / 0.6) * 0.15
    return _stereo(_norm(x, 0.5))


@_s("趣味")
def _旋轉木馬():
    """旋轉木馬：遊樂園風琴（笛音＋鐘琴）三拍子小旋律，「碰─恰恰」伴奏。"""
    bpm = 150
    b = 60 / bpm
    mel = [(659.25, 1), (783.99, 1), (659.25, 1), (523.25, 2), (587.33, 1), (659.25, 1), (587.33, 1), (493.88, 2), (523.25, 1)]
    d = sum(k for _, k in mel) * b + 0.6
    t = _t(d)
    x = np.zeros_like(t)
    st = 0.0
    for f, k in mel:
        dur = k * b
        tt = np.clip(t - st, 0, None)
        on = ((t >= st) & (t < st + dur + 0.25)).astype(np.float32)
        env = on * np.clip(tt / 0.02, 0, 1) * np.exp(-tt / (dur * 0.9 + 0.1))
        vib = np.sin(2 * np.pi * 5.5 * tt) * 0.004
        x += (np.sin(2 * np.pi * f * t * (1 + vib)) + 0.45 * np.sin(2 * np.pi * f * 2 * t) + 0.2 * np.sin(2 * np.pi * f * 3 * t)) * env * 0.3
        x += np.sin(2 * np.pi * f * 2 * t) * on * np.exp(-tt / 0.25) * 0.15
        st += dur
    nb = int((d - 0.6) / b)
    for k in range(nb):
        tt = np.clip(t - k * b, 0, None)
        on = (t >= k * b).astype(np.float32)
        if k % 3 == 0:
            x += np.sin(2 * np.pi * 130.81 * t) * on * np.exp(-tt / 0.18) * 0.35
        else:
            for f in (329.63, 392.0):
                x += np.sin(2 * np.pi * f * t) * on * np.exp(-tt / 0.08) * 0.1
    return _stereo(_norm(x, 0.5))


@_s("趣味")
def _彩虹滑音():
    """彩虹滑音：一串亮亮的鐘琴音往上滑（叮叮叮叮↗）＋最後閃一下。"""
    d = 1.4
    t = _t(d)
    x = np.zeros_like(t)
    notes = [523.25, 587.33, 659.25, 783.99, 880.0, 1046.5, 1174.66, 1318.51]
    for k, f in enumerate(notes):
        st = k * 0.07
        tt = np.clip(t - st, 0, None)
        on = (t >= st).astype(np.float32)
        env = on * np.clip(tt / 0.004, 0, 1) * np.exp(-tt / 0.35)
        x += (np.sin(2 * np.pi * f * t) + 0.25 * np.sin(2 * np.pi * f * 2.76 * t)) * env * 0.25
    tt = np.clip(t - 0.6, 0, None)
    x += np.sin(2 * np.pi * 2093.0 * t) * (t >= 0.6) * np.exp(-tt / 0.4) * 0.12
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _望遠鏡對焦():
    """望遠鏡對焦：轉輪「喀喀喀」細細的齒輪聲＋最後清脆一聲到位。"""
    d = 0.7
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    for k, st in enumerate((0.0, 0.07, 0.13, 0.18, 0.22, 0.25)):
        i = int(st * SR)
        m = min(n - i, int(0.03 * SR))
        tk = np.arange(m, dtype=np.float32) / SR
        x[i:i + m] += (_bp_fast(_noise(0.031, 300 + k)[:m], 2500, 7000) * np.exp(-tk / 0.004) * 0.7
                       + np.sin(2 * np.pi * 3200 * tk) * np.exp(-tk / 0.006) * 0.3)
    i = int(0.34 * SR)
    m = n - i
    tk = np.arange(m, dtype=np.float32) / SR
    x[i:] += (np.sin(2 * np.pi * 1800 * tk) * 0.5 + np.sin(2 * np.pi * 2700 * tk) * 0.3) * np.exp(-tk / 0.05)
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _方向燈():
    """方向燈：車內「滴答、滴答」三下。"""
    d = 1.6
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    for k in range(6):
        i = int(k * 0.25 * SR)
        m = min(n - i, int(0.06 * SR))
        tk = np.arange(m, dtype=np.float32) / SR
        f = 1400 if k % 2 == 0 else 1050
        x[i:i + m] += (np.sin(2 * np.pi * f * tk) * 0.6 + _bp_fast(_noise(0.061, 400 + k)[:m], 1500, 5000) * 0.5) * np.exp(-tk / 0.008)
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _拉霸機():
    """拉霸機：拉桿「喀」、轉筒「噠噠噠」越來越慢、停下「叮叮叮」中獎鈴。"""
    d = 2.2
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    m = int(0.05 * SR)
    tk = np.arange(m, dtype=np.float32) / SR
    x[:m] += _bp_fast(_noise(0.051, 501)[:m], 600, 3000) * np.exp(-tk / 0.012) * 0.9
    t = 0.12
    gap = 0.035
    k = 0
    while t < 1.35:
        i = int(t * SR)
        mm = min(n - i, int(0.02 * SR))
        tt = np.arange(mm, dtype=np.float32) / SR
        x[i:i + mm] += _bp_fast(_noise(0.021, 520 + k)[:mm], 1500, 6000) * np.exp(-tt / 0.004) * 0.55
        t += gap
        gap *= 1.07
        k += 1
    for j, f in enumerate((1568, 1976, 2349, 3136)):
        i = int((1.4 + j * 0.11) * SR)
        mm = n - i
        tt = np.arange(mm, dtype=np.float32) / SR
        x[i:] += (np.sin(2 * np.pi * f * tt) * 0.4 + np.sin(2 * np.pi * f * 2 * tt) * 0.12) * np.exp(-tt / 0.18)
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _檯燈開關():
    """檯燈開關：按鈕「喀、嗒」兩聲。"""
    d = 0.35
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    for k, (st, f, v) in enumerate(((0.0, 2600, 0.9), (0.07, 1700, 0.6))):
        i = int(st * SR)
        m = min(n - i, int(0.04 * SR))
        tk = np.arange(m, dtype=np.float32) / SR
        x[i:i + m] += (_bp_fast(_noise(0.041, 610 + k)[:m], 1200, 7000) * 0.7
                       + np.sin(2 * np.pi * f * tk) * 0.3) * np.exp(-tk / 0.005) * v
    return _stereo(_norm(x, 0.45))


@_s("生活")
def _販賣機掉落():
    """自動販賣機：按鈕「嗶」、馬達「嗡」、罐子「咚隆」掉到取物口。"""
    d = 1.3
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    m = int(0.09 * SR)
    tk = np.arange(m, dtype=np.float32) / SR
    x[:m] += np.sin(2 * np.pi * 1900 * tk) * 0.35 * np.minimum(1, (0.09 - tk) / 0.01)
    i0, i1 = int(0.12 * SR), int(0.55 * SR)
    tk = np.arange(i1 - i0, dtype=np.float32) / SR
    hum = np.sin(2 * np.pi * 110 * tk) * 0.25 + np.sin(2 * np.pi * 220 * tk) * 0.1
    env = np.minimum(1, tk / 0.05) * np.minimum(1, (tk[-1] - tk) / 0.05 + 1e-3)
    x[i0:i1] += hum * env
    for k, (st, f, v) in enumerate(((0.6, 180, 0.9), (0.72, 260, 0.5), (0.8, 220, 0.3))):
        i = int(st * SR)
        mm = n - i
        tt = np.arange(mm, dtype=np.float32) / SR
        x[i:] += (np.sin(2 * np.pi * f * tt) * 0.6 + _bp_fast(_noise(1.0, 700 + k)[:mm], 300, 3000) * 0.5) * np.exp(-tt / 0.05) * v
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _轉台雜訊():
    """老電視轉台：旋鈕「喀」＋一小段雪花沙沙聲。"""
    d = 0.6
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    m = int(0.03 * SR)
    tk = np.arange(m, dtype=np.float32) / SR
    x[:m] += _bp_fast(_noise(0.031, 801)[:m], 1500, 6000) * np.exp(-tk / 0.004)
    i = int(0.03 * SR)
    tt = np.arange(n - i, dtype=np.float32) / SR
    env = np.minimum(1, tt / 0.02) * np.clip((0.55 - tt) / 0.15, 0, 1)
    x[i:] += _bp_fast(_noise(0.6, 802)[:n - i], 800, 9000) * env * 0.45
    return _stereo(_norm(x, 0.45))


@_s("生活")
def _洗衣機():
    """滾筒洗衣機：水嘩啦＋馬達轉動越來越慢，最後「叮」一聲。"""
    d = 2.0
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    swish = _bp_fast(_noise(d, 811)[:n], 300, 2500) * (0.5 + 0.5 * np.sin(2 * np.pi * 2.2 * t * (1.4 - t / d))) * 0.35
    env = np.clip((1.45 - t) / 0.3, 0, 1)
    f = 90 + 60 * np.clip(1 - t / 1.45, 0, 1)
    ph = np.cumsum(2 * np.pi * f / SR)
    hum = (np.sin(ph) * 0.25 + np.sin(ph * 2) * 0.08) * env
    x += swish * env + hum
    i = int(1.5 * SR)
    tt = t[i:] - t[i]
    x[i:] += (np.sin(2 * np.pi * 1320 * tt) * 0.5 + np.sin(2 * np.pi * 2640 * tt) * 0.15) * np.exp(-tt / 0.25)
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _打字機():
    """老打字機：一串「喀喀喀」打字聲，最後換行「叮」。"""
    d = 1.6
    n = int(SR * d)
    x = np.zeros(n, np.float32)
    rnd = np.random.default_rng(812)
    tk_n = int(0.025 * SR)
    tk = np.arange(tk_n, dtype=np.float32) / SR
    clk = _bp_fast(_noise(0.026, 813)[:tk_n], 1200, 7000)
    st = 0.0
    while st < 1.05:
        i = int(st * SR)
        v = rnd.uniform(0.6, 1.0)
        x[i:i + tk_n] += clk * np.exp(-tk / 0.006) * v + np.sin(2 * np.pi * 180 * tk) * np.exp(-tk / 0.01) * 0.3 * v
        st += rnd.uniform(0.07, 0.13)
    i = int(1.15 * SR)
    tt = np.arange(n - i, dtype=np.float32) / SR
    x[i:] += (np.sin(2 * np.pi * 2100 * tt) * 0.45 + np.sin(2 * np.pi * 5300 * tt) * 0.12) * np.exp(-tt / 0.18)
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _吐司彈出():
    """烤吐司機：計時器滴答 → 「叮」＋彈簧「啵」一聲吐司跳出來。"""
    d = 1.3
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    tk_n = int(0.02 * SR)
    tk = np.arange(tk_n, dtype=np.float32) / SR
    for k in range(6):
        i = int(k * 0.09 * SR)
        x[i:i + tk_n] += np.sin(2 * np.pi * 3200 * tk) * np.exp(-tk / 0.003) * 0.25
    i = int(0.6 * SR)
    tt = t[i:] - t[i]
    x[i:] += (np.sin(2 * np.pi * 1760 * tt) * 0.45 + np.sin(2 * np.pi * 3520 * tt) * 0.12) * np.exp(-tt / 0.3)
    f = 220 + 500 * np.exp(-tt / 0.05)
    x[i:] += np.sin(np.cumsum(2 * np.pi * f / SR)) * np.exp(-tt / 0.07) * 0.5
    x[i:i + int(0.03 * SR)] += _bp_fast(_noise(0.031, 821)[:int(0.03 * SR)], 500, 4000) * 0.4
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _魔術變身():
    """魔術帽：魔杖「咻」一聲 → 「噗」一團煙 → 往上閃閃的鈴聲。"""
    d = 1.6
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    m = int(0.25 * SR)
    sw = _bp_fast(_noise(0.26, 831)[:m], 1500, 6000) * np.sin(np.linspace(0, np.pi, m)).astype(np.float32) * 0.35
    x[:m] += sw
    i = int(0.25 * SR)
    pf = int(0.3 * SR)
    pt = np.arange(pf, dtype=np.float32) / SR
    x[i:i + pf] += _bp_fast(_noise(0.31, 832)[:pf], 120, 1200) * np.exp(-pt / 0.08) * 0.7
    notes = (1046.5, 1318.5, 1568.0, 2093.0, 2637.0, 3136.0)
    for k, fq in enumerate(notes):
        j = int((0.4 + k * 0.08) * SR)
        tt = t[j:] - t[j]
        x[j:] += np.sin(2 * np.pi * fq * tt) * np.exp(-tt / 0.35) * 0.22
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _窗燈亮起():
    """公寓窗燈：開關「喀」一聲 → 燈管輕輕嗡一下 → 暖暖的兩個音（像回家的門鈴）。"""
    d = 1.5
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    ck = int(0.015 * SR)
    x[:ck] += _bp_fast(_noise(0.016, 841)[:ck], 1500, 7000) * np.exp(-np.arange(ck, dtype=np.float32) / SR / 0.003) * 0.7
    hm = int(0.35 * SR)
    th = np.arange(hm, dtype=np.float32) / SR
    i = int(0.03 * SR)
    x[i:i + hm] += (np.sin(2 * np.pi * 120 * th) * 0.08 + np.sin(2 * np.pi * 240 * th) * 0.04) * np.sin(np.pi * th / 0.35)
    for k, fq in enumerate((659.25, 523.25)):
        j = int((0.2 + k * 0.28) * SR)
        tt = t[j:] - t[j]
        x[j:] += (np.sin(2 * np.pi * fq * tt) * 0.3 + np.sin(2 * np.pi * fq * 2 * tt) * 0.07) * np.exp(-tt / 0.45)
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _投籃進球():
    """投籃機：球丟出去「咚」→ 進網「唰」→ 計分「叮叮」兩聲。"""
    d = 1.3
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    th_ = int(0.12 * SR)
    tt = np.arange(th_, dtype=np.float32) / SR
    f = 90 + 80 * np.exp(-tt / 0.02)
    x[:th_] += np.sin(np.cumsum(2 * np.pi * f / SR)) * np.exp(-tt / 0.04) * 0.6
    i = int(0.5 * SR)
    sw = int(0.22 * SR)
    env = np.sin(np.linspace(0, np.pi, sw)).astype(np.float32) ** 0.7
    x[i:i + sw] += _bp_fast(_noise(0.23, 842)[:sw], 2500, 9000) * env * 0.55
    for k, fq in enumerate((1568.0, 2093.0)):
        j = int((0.78 + k * 0.12) * SR)
        tt2 = t[j:] - t[j]
        x[j:] += np.sign(np.sin(2 * np.pi * fq * tt2)) * np.exp(-tt2 / 0.09) * 0.12
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _鞦韆吱呀():
    """公園鞦韆：鐵鍊「吱—呀」兩聲（一來一回）＋一陣風。"""
    d = 1.8
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    x += _bp_fast(_noise(d, 851)[:n], 300, 1800) * np.sin(np.pi * t / d) ** 2 * 0.12
    for k, (st, f0, f1) in enumerate(((0.1, 620, 820), (0.95, 760, 560))):
        m = int(0.42 * SR)
        tt = np.arange(m, dtype=np.float32) / SR
        f = f0 + (f1 - f0) * (tt / 0.42)
        ph = np.cumsum(2 * np.pi * f / SR)
        buzz = np.sign(np.sin(ph)) * 0.5 + np.sin(ph * 2) * 0.3
        am = (0.6 + 0.4 * np.sin(2 * np.pi * 38 * tt)) * np.sin(np.pi * tt / 0.42) ** 0.8
        i = int(st * SR)
        x[i:i + m] += _bp_fast((buzz * am).astype(np.float32), 400, 3000) * 0.4
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _吹蒲公英():
    """蒲公英許願：輕輕吹一口氣「呼—」→ 細細的閃閃鈴聲往上飄。"""
    d = 1.7
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    m = int(0.7 * SR)
    tt = np.arange(m, dtype=np.float32) / SR
    env = np.sin(np.pi * np.clip(tt / 0.7, 0, 1)) ** 1.5
    x[:m] += _bp_fast(_noise(0.71, 852)[:m], 500, 4000) * env * 0.5
    notes = (2093.0, 2349.3, 2637.0, 3136.0, 3520.0)
    for k, fq in enumerate(notes):
        j = int((0.45 + k * 0.13) * SR)
        t2 = t[j:] - t[j]
        x[j:] += np.sin(2 * np.pi * fq * t2) * np.exp(-t2 / 0.3) * 0.12
    return _stereo(_norm(x, 0.45))


@_s("生活")
def _沙漏流沙():
    """時光沙漏：木頭沙漏翻過來「叩」一聲＋細沙沙沙流下來。"""
    d = 1.8
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    m = int(0.12 * SR)
    tt = t[:m]
    x[:m] += (np.sin(2 * np.pi * 180 * tt) * 0.6 + np.sin(2 * np.pi * 410 * tt) * 0.3) * np.exp(-tt / 0.03)
    x[:m] += _bp_fast(_noise(0.13, 861)[:m], 800, 3000) * np.exp(-tt / 0.01) * 0.4
    env = np.clip((t - 0.15) / 0.3, 0, 1) * np.clip((d - t) / 0.5, 0, 1)
    grains = _bp_fast(_noise(d + 0.01, 862)[:n], 3000, 9000) * (0.6 + 0.4 * np.sin(2 * np.pi * 7 * t) ** 2)
    x += grains * env * 0.35
    return _stereo(_norm(x, 0.45))


@_s("生活")
def _螢火蟲夜():
    """螢火蟲瓶：夏夜蟲鳴（唧唧唧）＋幾個輕輕的亮晶晶鈴聲。"""
    d = 2.0
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    chirp = np.sin(2 * np.pi * 4300 * t) * (np.sin(2 * np.pi * 28 * t) > 0.3) * (np.sin(2 * np.pi * 1.6 * t) > -0.2)
    x += chirp.astype(np.float32) * 0.08 * np.clip(t / 0.2, 0, 1) * np.clip((d - t) / 0.4, 0, 1)
    for k, fq in enumerate((1568.0, 2093.0, 2637.0, 3136.0)):
        j = int((0.2 + k * 0.32) * SR)
        t2 = t[j:] - t[j]
        x[j:] += (np.sin(2 * np.pi * fq * t2) + 0.3 * np.sin(2 * np.pi * fq * 2.01 * t2)) * np.exp(-t2 / 0.45) * 0.13
    return _stereo(_norm(x, 0.42))


@_s("生活")
def _壁爐柴火():
    """溫暖壁爐：柴火劈啪聲（隨機小爆裂）＋低低的火焰呼呼聲。"""
    d = 2.0
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = _bp_fast(_noise(d + 0.01, 871)[:n], 80, 600) * 0.25 * np.clip(t / 0.2, 0, 1) * np.clip((d - t) / 0.4, 0, 1)
    rnd = np.random.default_rng(872)
    for k in range(26):
        j = int(rnd.uniform(0.05, d - 0.1) * SR)
        m = int(rnd.uniform(0.004, 0.02) * SR)
        tt = np.arange(m, dtype=np.float32) / SR
        x[j:j + m] += _bp_fast(_noise(0.03, 873 + k)[:m], 1500, 7000) * np.exp(-tt / 0.004) * rnd.uniform(0.4, 1.0)
    return _stereo(_norm(x, 0.45))


@_s("生活")
def _雪球啪():
    """堆雪人：雪球飛過來「咻」→ 打中「啪」一聲（軟軟的雪）。"""
    d = 0.9
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    m = int(0.42 * SR)
    tt = t[:m]
    x[:m] += _bp_fast(_noise(0.43, 881)[:m], 1500, 6000) * (tt / 0.42) ** 2 * 0.25
    j = int(0.45 * SR)
    t2 = t[j:] - t[j]
    x[j:] += _bp_fast(_noise(d, 882)[:n - j], 200, 3000) * np.exp(-t2 / 0.06) * 0.9
    x[j:] += np.sin(2 * np.pi * 110 * t2) * np.exp(-t2 / 0.05) * 0.4
    return _stereo(_norm(x, 0.5))



@_s("生活")
def _吊飾叮噹():
    """聖誕樹吊飾：玻璃球掛上樹「叮～」一聲（幾個不整數倍的高音泛音、慢慢消失）＋小小的鈴鐺碎響。"""
    d = 1.4
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    for f, a, tau in ((1568, 0.5, 0.5), (2349, 0.3, 0.35), (3951, 0.18, 0.22), (5274, 0.1, 0.12)):
        x += np.sin(2 * np.pi * f * t) * np.exp(-t / tau) * a
    rnd = np.random.default_rng(891)
    for k in range(5):
        j = int(SR * (0.05 + 0.06 * k))
        tt = t[:n - j]
        f = 4200 + rnd.uniform(-600, 600)
        x[j:] += np.sin(2 * np.pi * f * tt) * np.exp(-tt / 0.05) * 0.12
    x *= np.minimum(1.0, t / 0.003)
    return _stereo(_norm(x, 0.42))


@_s("生活")
def _窗簾拉開():
    """薑餅屋：窗簾「唰～」拉開（布料摩擦的沙沙聲，先大後小）＋窗簾環碰到桿子的小小叮。"""
    d = 0.8
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    env = np.minimum(1.0, t / 0.05) * np.exp(-np.maximum(0.0, t - 0.1) / 0.22)
    x = _bp_fast(_noise(d, 901)[:n], 1200, 6500) * env * 0.7
    x += _bp_fast(_noise(d, 902)[:n], 300, 1200) * env * 0.25
    j = int(0.5 * SR)
    tt = t[:n - j]
    x[j:] += np.sin(2 * np.pi * 2600 * tt) * np.exp(-tt / 0.06) * 0.12
    return _stereo(_norm(x, 0.42))


@_s("生活")
def _禮物打開():
    """雪橇送禮：禮物盒落地「咚」→ 打開「啵」＋閃亮亮上升的鈴聲。"""
    d = 1.3
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    x += np.sin(2 * np.pi * 90 * t) * np.exp(-t / 0.07) * 0.7
    x += _bp_fast(_noise(d, 911)[:n], 150, 1500) * np.exp(-t / 0.03) * 0.5
    j = int(0.08 * SR)
    tt = t[:n - j]
    x[j:] += np.sin(2 * np.pi * (500 + 900 * np.minimum(tt, 0.06) / 0.06) * tt) * np.exp(-tt / 0.05) * 0.4
    for k, f in enumerate((1568, 1976, 2349, 3136, 3951)):
        j = int(SR * (0.15 + 0.07 * k))
        tt = t[:n - j]
        x[j:] += np.sin(2 * np.pi * f * tt) * np.exp(-tt / 0.25) * 0.16
    x *= np.minimum(1.0, t / 0.002)
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _跨年歡呼():
    """跨年水晶球落地：「碰」一聲低音煙火＋一大群人「耶～」歡呼（很多段濾過的雜訊疊起來）＋口哨。"""
    d = 2.6
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.sin(2 * np.pi * 55 * t) * np.exp(-t / 0.25) * 0.8
    x += _bp_fast(_noise(d, 921)[:n], 60, 600) * np.exp(-t / 0.2) * 0.6
    env = np.minimum(1.0, np.maximum(0.0, t - 0.05) / 0.35) * np.exp(-np.maximum(0.0, t - 0.9) / 0.9)
    for k, (lo, hi) in enumerate(((300, 900), (500, 1500), (800, 2400), (1200, 3500))):
        wob = 1 + 0.35 * np.sin(2 * np.pi * (3 + k * 1.3) * t + k)
        x += _bp_fast(_noise(d, 922 + k)[:n], lo, hi) * env * wob * 0.32
    for k, (t0, f0) in enumerate(((0.4, 1800), (0.9, 2200))):
        j = int(t0 * SR)
        m = int(0.45 * SR)
        tt = t[:m]
        f = f0 + 900 * np.minimum(1.0, tt / 0.3)
        x[j:j + m] += np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * tt / 0.45) * 0.1
    x *= np.minimum(1.0, t / 0.003)
    return _stereo(_norm(x, 0.55))


@_s("生活")
def _湯圓下鍋():
    """湯圓掉進甜湯：「咚」一聲（往下滑的低音）＋水花（短短的濾過雜訊）＋兩三個小氣泡「啵」。"""
    d = 0.9
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    f = 420 * np.exp(-t / 0.05) + 140
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.09) * 0.8
    x += _bp_fast(_noise(d, 951)[:n], 900, 5000) * np.exp(-np.maximum(0.0, t - 0.01) / 0.06) * (t > 0.01) * 0.35
    for k, (t0, f0) in enumerate(((0.18, 900), (0.31, 1300), (0.47, 1100))):
        j = int(t0 * SR)
        m = int(0.06 * SR)
        tt = t[:m]
        x[j:j + m] += np.sin(2 * np.pi * np.cumsum(f0 + 2500 * tt / 0.06) / SR) * np.exp(-tt / 0.02) * (0.22 - k * 0.04)
    x *= np.minimum(1.0, t / 0.002)
    return _stereo(_norm(x, 0.55))


@_s("生活")
def _織毛線():
    """棒針互相碰「喀、喀」的木頭輕響（一直重複、有快有慢）＋毛線摩擦的沙沙聲。"""
    d = 2.0
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = _bp_fast(_noise(d, 961)[:n], 1500, 6000) * (0.04 + 0.03 * np.sin(2 * np.pi * 3.1 * t) ** 2)
    rnd = np.random.default_rng(962)
    tc = 0.05
    while tc < d - 0.1:
        j = int(tc * SR)
        m = int(0.04 * SR)
        tt = t[:m]
        f0 = rnd.uniform(1900, 2600)
        click = (np.sin(2 * np.pi * f0 * tt) + 0.5 * np.sin(2 * np.pi * f0 * 2.7 * tt)) * np.exp(-tt / 0.006)
        x[j:j + m] += click[:max(0, min(m, n - j))] * rnd.uniform(0.35, 0.6)
        tc += rnd.uniform(0.16, 0.3)
    x *= np.minimum(1.0, t / 0.01) * np.minimum(1.0, (d - t) / 0.15)
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _丟石子():
    """小石頭拋出去「咻」一聲，落在水泥地上「喀、喀、喀」彈三下（一下比一下小、越來越快）。"""
    d = 1.2
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    w = _bp_fast(_noise(0.35, 971)[:int(SR * 0.35)], 900, 4200)
    tw = np.arange(len(w), dtype=np.float32) / SR
    w *= np.sin(np.pi * tw / 0.35) ** 2 * 0.18
    x[:len(w)] += w
    tc, amp = 0.36, 0.9
    rnd = np.random.default_rng(972)
    for k in range(4):
        j = int(tc * SR)
        m = int(0.06 * SR)
        tt = t[:m]
        f0 = rnd.uniform(2600, 3400)
        click = (np.sin(2 * np.pi * f0 * tt) * 0.6 + np.sin(2 * np.pi * f0 * 1.9 * tt) * 0.3) * np.exp(-tt / 0.009)
        click += _bp_fast(_noise(0.06, 973 + k)[:m], 1500, 7000) * np.exp(-tt / 0.006) * 0.8
        thud = np.sin(2 * np.pi * 180 * tt) * np.exp(-tt / 0.02) * 0.4
        seg = (click + thud) * amp
        x[j:j + m] += seg[:max(0, min(m, n - j))]
        tc += 0.16 * (0.62 ** k)
        amp *= 0.5
    x *= np.minimum(1.0, (d - t) / 0.1)
    return _stereo(_norm(x, 0.6))


@_s("生活")
def _冰刀滑行():
    """冰刀在冰上滑一大圈：「唰——」的刮冰聲（高頻沙沙、忽大忽小跟著推一步一步），最後一下急停噴冰屑。"""
    d = 1.8
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    base = _bp_fast(_noise(d, 981)[:n], 2500, 9000)
    push = 0.35 + 0.65 * np.sin(np.pi * ((t * 2.2) % 1.0)) ** 2          # 一步一步推
    env = np.minimum(1.0, t / 0.08) * np.where(t < 1.35, 1.0, np.maximum(0.0, 1 - (t - 1.35) / 0.12))
    x = base * push * env * 0.35
    ring = np.sin(2 * np.pi * 5200 * t) * 0.03 * env                    # 刀片一點金屬聲
    x += ring
    j = int(1.36 * SR)                                                   # 急停：一團比較大的刮冰聲
    m = int(0.4 * SR)
    st = _bp_fast(_noise(0.4, 982)[:m], 1200, 8000) * np.exp(-np.arange(m) / SR / 0.12) * 0.9
    x[j:j + m] += st[:max(0, min(m, n - j))]
    x *= np.minimum(1.0, (d - t) / 0.05)
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _踩雪():
    """踩在雪上「嘎吱、嘎吱」走六步：每一步是一團很密的小碎裂聲（壓雪），左右腳輕重不同。"""
    d = 2.6
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    rnd = np.random.default_rng(991)
    for k in range(6):
        t0 = 0.08 + k * 0.42 + rnd.uniform(-0.02, 0.02)
        j = int(t0 * SR)
        m = int(0.26 * SR)
        tt = np.arange(m, dtype=np.float32) / SR
        crack = np.zeros(m, np.float32)
        for _ in range(90):                                       # 很多很短的小碎裂
            c0 = int(rnd.beta(1.6, 3.0) * m * 0.9)
            ln = int(SR * rnd.uniform(0.0008, 0.003))
            crack[c0:c0 + ln] += rnd.normal(0, 1, len(crack[c0:c0 + ln])) * rnd.uniform(0.3, 1.0)
        crack = _bp_fast(crack, 700, 7000)
        body = _lp_fast(_noise(0.26, 992 + k)[:m], 600) * 0.5           # 悶悶的壓雪聲
        env = np.minimum(1.0, tt / 0.015) * np.exp(-tt / 0.09)
        seg = (crack + body) * env * (1.0 if k % 2 == 0 else 0.8)
        x[j:j + m] += seg[:max(0, min(m, n - j))]
    x *= np.minimum(1.0, (d - t) / 0.1)
    return _stereo(_norm(x, 0.55))

@_s("自然")
def _極光閃爍():
    """極光亮起來：一片空靈的長音慢慢湧上來（五度和聲，有一點點忽高忽低），上面撒一串細細的高音鈴聲，慢慢散掉。"""
    d = 3.0
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    for f, a in ((220.0, 0.5), (330.0, 0.35), (440.0, 0.25), (659.3, 0.12)):
        vib = 1 + 0.003 * np.sin(2 * np.pi * 0.35 * t + f)
        ph = np.cumsum(f * vib) * 2 * np.pi / SR
        x += np.sin(ph).astype(np.float32) * a
    air = _bp_fast(_noise(d, 1201)[:n], 3000, 9000) * 0.08
    env = np.minimum(1.0, t / 0.9) ** 2 * np.where(t < 1.6, 1.0, np.maximum(0.0, 1 - (t - 1.6) / 1.4))
    x = (x * 0.35 + air) * env
    rnd = np.random.default_rng(1202)
    for k in range(14):                                   # 一串細細的高音鈴
        t0 = 0.35 + k * 0.11 + rnd.uniform(-0.02, 0.02)
        j = int(t0 * SR)
        m = int(0.9 * SR)
        tt = np.arange(m, dtype=np.float32) / SR
        f = 1760 * 2 ** (rnd.choice([0, 2, 4, 7, 9, 12]) / 12)
        b = (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(2 * np.pi * f * 2.76 * tt)) * np.exp(-tt / 0.28) * 0.12 * (1 - k / 18)
        x[j:j + m] += b[:max(0, min(m, n - j))]
    x *= np.minimum(1.0, (d - t) / 0.1)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _硬幣許願():
    """許願池：硬幣拋起來「叮～」（金屬泛音、轉圈的顫音）→「咚」掉進水裡＋水花＋幾個小氣泡。"""
    d = 1.9
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    m = int(0.9 * SR)
    tt = t[:m]
    wob = 1 + 0.4 * np.sin(2 * np.pi * 14 * tt)                      # 硬幣轉圈的顫動
    for f, a in ((2637.0, 0.5), (3951.0, 0.3), (6272.0, 0.18), (8370.0, 0.08)):
        x[:m] += np.sin(2 * np.pi * f * tt) * a * np.exp(-tt / 0.35) * wob
    j = int(0.62 * SR)                                              # 落水
    tt = t[:n - j]
    pf = 380 + 900 * np.exp(-tt / 0.03)
    plop = np.sin(np.cumsum(pf) * 2 * np.pi / SR) * np.exp(-tt / 0.06) * 0.9
    spl = _bp_fast(_noise(d, 1301)[:n - j], 800, 6000) * np.exp(-tt / 0.08) * 0.5
    x[j:] += plop + spl
    rnd = np.random.default_rng(1302)
    for k in range(5):                                              # 小氣泡往上冒
        jj = j + int(SR * (0.12 + k * 0.1 + rnd.uniform(0, 0.04)))
        mm = int(0.06 * SR)
        t2 = np.arange(mm, dtype=np.float32) / SR
        f0 = rnd.uniform(900, 1500)
        b = np.sin(2 * np.pi * np.cumsum(f0 * (1 + t2 * 8)) / SR) * np.exp(-t2 / 0.02) * 0.22 * (1 - k / 7)
        x[jj:jj + mm] += b[:max(0, min(mm, n - jj))]
    x *= np.minimum(1.0, t / 0.002) * np.minimum(1.0, (d - t) / 0.1)
    return _stereo(_norm(x, 0.5))


@_s("生活")
def _襪子驚喜():
    """聖誕襪：襪子抖一抖（布料沙沙兩下）→ 照片跳出來「啵～」＋一小串鈴鐺。"""
    d = 1.5
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    for k in range(3):                                               # 沙沙
        j = int(SR * k * 0.09)
        m = int(0.08 * SR)
        tt = np.arange(m, dtype=np.float32) / SR
        x[j:j + m] += _bp_fast(_noise(0.1, 1311 + k)[:m], 1500, 6000) * np.sin(np.pi * tt / 0.08) * 0.35
    j = int(0.3 * SR)
    tt = t[:n - j]
    x[j:] += np.sin(2 * np.pi * np.cumsum(300 + 1100 * np.minimum(tt, 0.07) / 0.07) / SR) * np.exp(-tt / 0.06) * 0.6
    for k, f in enumerate((2093, 2637, 3136, 2637, 3520)):            # 鈴鐺
        jj = int(SR * (0.36 + 0.06 * k))
        t2 = t[:n - jj]
        x[jj:] += (np.sin(2 * np.pi * f * t2) + 0.4 * np.sin(2 * np.pi * f * 2.4 * t2)) * np.exp(-t2 / 0.22) * 0.13
    x *= np.minimum(1.0, t / 0.002) * np.minimum(1.0, (d - t) / 0.08)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _條碼嗶():
    """超市結帳：輸送帶轉動的低低嗡嗡聲 →「嗶」一聲掃到（方波、一點點迴響）→ 輕輕「咻」照片跳起來。"""
    d = 1.4
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = _lp_fast(_noise(d, 1321)[:n], 300) * 0.25 * np.minimum(1.0, t / 0.05) * np.maximum(0.0, 1 - t / 0.6)
    x += np.sin(2 * np.pi * 110 * t) * 0.05 * np.maximum(0.0, 1 - t / 0.6)
    j = int(0.62 * SR)
    m = int(0.16 * SR)
    tt = np.arange(m, dtype=np.float32) / SR
    sq = np.sign(np.sin(2 * np.pi * 2700 * tt)).astype(np.float32) * 0.6 + np.sin(2 * np.pi * 2700 * tt) * 0.4
    beep = sq * np.minimum(1.0, tt / 0.004) * np.minimum(1.0, (0.16 - tt) / 0.01) * 0.35
    x[j:j + m] += beep
    for k, g_ in ((0.09, 0.25), (0.18, 0.1)):                          # 迴響
        jj = j + int(k * SR)
        x[jj:jj + m] += beep[:max(0, min(m, n - jj))] * g_
    j = int(0.85 * SR)
    tt = t[:n - j]
    x[j:] += _bp_fast(_noise(d, 1322)[:n - j], 1200, 5000) * np.sin(np.pi * np.minimum(tt, 0.25) / 0.25) * 0.25
    x *= np.minimum(1.0, (d - t) / 0.08)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _郵戳蓋章():
    """郵筒寄信：明信片「咻」飛進來 →「咚」蓋郵戳（低沉木頭聲＋紙張啪）。"""
    d = 1.0
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    m = int(0.32 * SR)
    tt = t[:m]
    x = np.zeros(n, np.float32)
    x[:m] += _bp_fast(_noise(0.35, 1331)[:m], 700, 4200) * np.sin(np.pi * tt / 0.32) ** 2 * 0.35
    j = int(0.5 * SR)
    t2 = t[:n - j]
    x[j:] += np.sin(2 * np.pi * (95 + 60 * np.exp(-t2 / 0.02)) * t2) * np.exp(-t2 / 0.07) * 0.8
    x[j:] += np.sin(2 * np.pi * 420 * t2) * np.exp(-t2 / 0.025) * 0.25
    k = int(0.03 * SR)
    x[j:j + k] += _bp_fast(_noise(0.04, 1332)[:k], 1500, 7000) * np.exp(-t2[:k] / 0.008) * 0.6
    x *= np.minimum(1.0, (d - t) / 0.08)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _照片輕放():
    """野餐時光：照片從上面飄下來（輕輕的紙張風聲）→ 落在布上「噗」一聲＋遠遠兩聲鳥叫。"""
    d = 1.3
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    m = int(0.45 * SR)
    tt = t[:m]
    x = np.zeros(n, np.float32)
    x[:m] += _bp_fast(_noise(0.5, 1341)[:m], 400, 2500) * np.sin(np.pi * tt / 0.45) * (0.7 + 0.3 * np.sin(2 * np.pi * 9 * tt)) * 0.3
    j = int(0.45 * SR)
    t2 = t[:n - j]
    x[j:] += _lp_fast(_noise(d, 1342)[:n - j], 500) * np.exp(-t2 / 0.04) * 0.7
    x[j:] += np.sin(2 * np.pi * 140 * t2) * np.exp(-t2 / 0.05) * 0.25
    for k, st in enumerate((0.7, 0.9)):                               # 鳥叫（往上滑的短音）
        jj = int(st * SR)
        L = int(0.09 * SR)
        t3 = np.arange(L, dtype=np.float32) / SR
        f = 3200 + 1600 * t3 / 0.09 + k * 300
        x[jj:jj + L] += np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t3 / 0.09) * 0.12
    x *= np.minimum(1.0, t / 0.01) * np.minimum(1.0, (d - t) / 0.08)
    return _stereo(_norm(x, 0.45))

@_s("生活")
def _纜車進站():
    """空中纜車：鋼索滑輪轉動的嗡嗡＋喀噠喀噠（越來越慢）→ 停下來「喀」一聲，車廂輕輕晃（吱）。"""
    d = 1.6
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    env = np.clip(1 - t / 1.0, 0, 1)
    x = _lp_fast(_noise(d, 1351)[:n], 260) * 0.35 * env * np.minimum(1.0, t / 0.08)
    x += np.sin(2 * np.pi * (70 + 30 * env) * t) * 0.06 * env
    tk = 0.0
    k = 0
    while tk < 0.95:                                                 # 喀噠聲越來越慢
        j = int(tk * SR)
        m = int(0.02 * SR)
        x[j:j + m] += _bp_fast(_noise(0.03, 1360 + k)[:m], 1200, 5000) * np.exp(-np.arange(m) / SR / 0.004) * 0.35
        tk += 0.09 + 0.18 * tk
        k += 1
    j = int(1.0 * SR)
    t2 = t[:n - j]
    x[j:] += np.sin(2 * np.pi * 180 * t2) * np.exp(-t2 / 0.05) * 0.45
    x[j:j + int(0.02 * SR)] += _bp_fast(_noise(0.03, 1352)[:int(0.02 * SR)], 800, 6000) * 0.5
    jj = int(1.15 * SR)
    L = int(0.3 * SR)
    t3 = np.arange(L, dtype=np.float32) / SR
    x[jj:jj + L] += np.sin(2 * np.pi * np.cumsum(900 + 300 * np.sin(t3 * 20)) / SR) * np.sin(np.pi * t3 / 0.3) * 0.05
    x *= np.minimum(1.0, (d - t) / 0.08)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _刮刮樂():
    """刮刮樂：金幣刮銀漆「沙沙沙」一行一行 →「叮叮叮～」中獎。"""
    d = 2.4
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    for k in range(5):                                                # 五行刮痕
        j = int((0.05 + k * 0.3) * SR)
        m = int(0.26 * SR)
        tt = np.arange(m, dtype=np.float32) / SR
        g = np.sin(np.pi * tt / 0.26) * (0.6 + 0.4 * np.sin(2 * np.pi * 23 * tt) ** 2)
        x[j:j + m] += _bp_fast(_noise(0.3, 1371 + k)[:m], 2500, 9000) * g * 0.4
    for k, f in enumerate((1568, 1976, 2349, 3136)):                  # 中獎叮叮叮
        jj = int(SR * (1.65 + 0.08 * k))
        t2 = t[:n - jj]
        x[jj:] += (np.sin(2 * np.pi * f * t2) + 0.35 * np.sin(2 * np.pi * f * 2.76 * t2)) * np.exp(-t2 / 0.3) * 0.18
    x *= np.minimum(1.0, t / 0.005) * np.minimum(1.0, (d - t) / 0.1)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _拍立得出片():
    """拍立得：「喀嚓」快門＋閃光燈充電的高音 → 馬達「滋——」把照片吐出來。"""
    d = 1.3
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    m = int(0.025 * SR)
    x[:m] += _bp_fast(_noise(0.03, 1381)[:m], 1500, 8000) * np.exp(-t[:m] / 0.006) * 0.9          # 喀
    j = int(0.07 * SR)
    x[j:j + m] += _bp_fast(_noise(0.03, 1382)[:m], 900, 6000) * np.exp(-t[:m] / 0.008) * 0.7      # 嚓
    L = int(0.35 * SR)
    t2 = t[:L]
    x[:L] += np.sin(2 * np.pi * np.cumsum(3000 + 2500 * t2 / 0.35) / SR) * np.exp(-t2 / 0.15) * 0.04   # 閃光燈充電
    j = int(0.18 * SR)
    L = int(0.75 * SR)
    t3 = np.arange(L, dtype=np.float32) / SR
    mot = (np.sign(np.sin(2 * np.pi * 180 * t3)) * 0.3 + _bp_fast(_noise(0.8, 1383)[:L], 300, 2500) * 0.6)
    x[j:j + L] += mot * np.sin(np.pi * np.minimum(1.0, t3 / 0.75)) ** 0.5 * 0.35
    x *= np.minimum(1.0, (d - t) / 0.08)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _便當開蓋():
    """便當開蓋：蓋子吸住「啵」一聲拔開 → 放到桌上「叩」→ 香噴噴「叮～」。"""
    d = 1.4
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    L = int(0.08 * SR)
    t1 = t[:L]
    x[:L] += np.sin(2 * np.pi * np.cumsum(220 + 900 * t1 / 0.08) / SR) * np.exp(-t1 / 0.03) * 0.8      # 啵
    x[:L] += _bp_fast(_noise(0.1, 1391)[:L], 400, 3000) * np.exp(-t1 / 0.012) * 0.3
    j = int(0.42 * SR)
    m = int(0.06 * SR)
    t2 = t[:m]
    x[j:j + m] += (np.sin(2 * np.pi * 320 * t2) * 0.5 + _bp_fast(_noise(0.1, 1392)[:m], 600, 4000) * 0.5) * np.exp(-t2 / 0.015) * 0.7
    for k, f in enumerate((1318.5, 1975.5)):                                                        # 叮～
        jj = int(SR * (0.62 + 0.09 * k))
        t3 = t[:n - jj]
        x[jj:] += (np.sin(2 * np.pi * f * t3) + 0.3 * np.sin(2 * np.pi * f * 2.0 * t3)) * np.exp(-t3 / 0.35) * 0.2
    x *= np.minimum(1.0, t / 0.003) * np.minimum(1.0, (d - t) / 0.1)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _螺旋槳飛機():
    """小飛機：螺旋槳「嗡——」由遠而近再遠去（音高下降、左到右）。"""
    d = 2.6
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    u = t / d
    f = 92 * (1.12 - 0.24 * np.clip((u - 0.3) / 0.4, 0, 1))                 # 都卜勒：經過時音高往下
    ph = 2 * np.pi * np.cumsum(f) / SR
    eng = np.sign(np.sin(ph)) * 0.35 + np.sin(ph * 2) * 0.3 + np.sin(ph * 3) * 0.15
    eng = _lp_fast(eng.astype(np.float32), 1400)
    eng += _bp_fast(_noise(d, 1401)[:n], 300, 2400) * 0.25 * (0.6 + 0.4 * np.sin(ph * 0.5) ** 2)
    env = np.exp(-((u - 0.45) / 0.22) ** 2)
    x = eng * env
    pan = np.clip(u * 1.4 - 0.2, 0, 1)
    l, r = x * (1 - pan * 0.7), x * (0.3 + pan * 0.7)
    out = np.stack([l, r], 1)
    out *= np.minimum(1.0, (d - t) / 0.2)[:, None] * np.minimum(1.0, t / 0.05)[:, None]
    m = np.abs(out).max()
    return (out / max(1e-6, m) * 0.5).astype(np.float32)

@_s("生活")
def _火鍋滾滾():
    """火鍋：湯滾「咕嘟咕嘟」冒泡＋盤子放上桌「叩」。"""
    d = 1.8
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = _lp_fast(_noise(d, 1411)[:n], 500) * 0.12 * np.minimum(1.0, t / 0.2)       # 底下小火的沙沙
    rnd = np.random.default_rng(1412)
    tk = 0.05
    while tk < d - 0.15:                                               # 一顆一顆泡泡破掉
        j = int(tk * SR)
        L = int(0.05 * SR)
        tt = np.arange(L, dtype=np.float32) / SR
        f0 = rnd.uniform(380, 900)
        x[j:j + L] += np.sin(2 * np.pi * np.cumsum(f0 * (1 + tt * 14)) / SR) * np.exp(-tt / 0.012) * rnd.uniform(0.25, 0.5)
        tk += rnd.uniform(0.05, 0.16)
    j = int(0.1 * SR)
    m = int(0.05 * SR)
    t2 = t[:m]
    x[j:j + m] += (np.sin(2 * np.pi * 520 * t2) * 0.6 + _bp_fast(_noise(0.1, 1413)[:m], 800, 5000) * 0.4) * np.exp(-t2 / 0.012) * 0.8
    x *= np.minimum(1.0, (d - t) / 0.2)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _音樂盒旋律():
    """音樂盒旋律：發條「喀喀」轉兩下＋金屬簧片「叮叮咚咚」一小段旋律（高音、有點走音的可愛感）。"""
    d = 2.6
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    rnd = np.random.default_rng(1421)
    for k in range(4):                                                 # 發條喀喀
        j = int((0.02 + k * 0.07) * SR)
        m = int(0.012 * SR)
        x[j:j + m] += rnd.standard_normal(m).astype(np.float32) * np.exp(-np.arange(m, dtype=np.float32) / SR / 0.003) * 0.35
    mel = [(0.35, 79), (0.55, 84), (0.75, 88), (0.95, 86), (1.15, 84), (1.35, 79), (1.55, 81), (1.75, 84), (2.0, 76)]
    for tk, mi in mel:
        f = 440.0 * 2 ** ((mi - 69) / 12) * (1 + rnd.uniform(-0.003, 0.003))
        j = int(tk * SR)
        L = min(n - j, int(1.1 * SR))
        tt = np.arange(L, dtype=np.float32) / SR
        env = np.exp(-tt / 0.32)
        tone = (np.sin(2 * np.pi * f * tt) + 0.35 * np.sin(2 * np.pi * f * 2.76 * tt) * np.exp(-tt / 0.05)
                + 0.15 * np.sin(2 * np.pi * f * 5.4 * tt) * np.exp(-tt / 0.02))
        x[j:j + L] += (tone * env * 0.5).astype(np.float32)
    x *= np.minimum(1.0, (d - t) / 0.3)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _壽司轉盤():
    """迴轉壽司：輸送帶「喀啦喀啦」轉一下（低沉馬達＋一節一節的喀）→ 盤子停下「叮」。"""
    d = 1.5
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    run = np.clip(1.0 - (t - 0.85) / 0.15, 0, 1) * np.minimum(1.0, t / 0.08)
    x += (np.sin(2 * np.pi * 95 * t) * 0.25 + _bp_fast(_noise(d, 1501)[:n], 80, 400) * 0.35) * run
    for k in range(9):                                                   # 一節一節「喀」
        j = int((0.04 + k * 0.095) * SR)
        m = int(0.02 * SR)
        if j + m < n:
            tt = t[:m]
            x[j:j + m] += _bp_fast(_noise(0.03, 1510 + k)[:m], 1500, 5000) * np.exp(-tt / 0.004) * 0.35
    for k, f in enumerate((1760.0, 2637.0)):                             # 停下「叮」
        jj = int(SR * (0.95 + 0.07 * k))
        t3 = t[:n - jj]
        x[jj:] += (np.sin(2 * np.pi * f * t3) + 0.25 * np.sin(2 * np.pi * f * 2.7 * t3)) * np.exp(-t3 / 0.25) * 0.22
    x *= np.minimum(1.0, (d - t) / 0.1)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _釣魚上鉤():
    """湖邊釣魚：浮標「咚」沉下去 → 捲線器「喀喀喀」快速收線 → 照片出水「嘩啦」水花。"""
    d = 1.8
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    m = int(0.25 * SR)                                                   # 「咚」：往下滑的低音
    tt = t[:m]
    x[:m] += np.sin(2 * np.pi * (260 * tt - 300 * tt * tt)) * np.exp(-tt / 0.07) * 0.5
    for k in range(14):                                                  # 捲線器
        j = int((0.35 + k * 0.045) * SR)
        mm = int(0.015 * SR)
        if j + mm < n:
            x[j:j + mm] += _bp_fast(_noise(0.02, 1601 + k)[:mm], 2500, 7000) * np.exp(-t[:mm] / 0.003) * 0.3
    j = int(1.0 * SR)                                                    # 「嘩啦」水花
    sp = _bp_fast(_noise(0.8, 1620)[:n - j], 500, 6000)
    tt = t[:n - j]
    x[j:] += sp * np.minimum(1.0, tt / 0.02) * np.exp(-tt / 0.22) * 0.6
    x *= np.minimum(1.0, (d - t) / 0.1)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _抽獎機():
    """尾牙抽獎：木頭抽獎機「喀啦喀啦」先快後慢轉幾圈 → 金球掉出來「叮～」滾進盤子。"""
    d = 2.2
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    tc, k = 0.0, 0
    while tc < 1.2:                                                     # 木頭喀啦聲，間隔越來越大
        j = int(tc * SR)
        mm = int(0.03 * SR)
        if j + mm < n:
            x[j:j + mm] += _bp_fast(_noise(0.04, 1700 + k)[:mm], 900 + (k % 3) * 300, 3500) * np.exp(-t[:mm] / 0.006) * 0.45
            x[j:j + mm] += np.sin(2 * np.pi * (420 + (k % 4) * 40) * t[:mm]) * np.exp(-t[:mm] / 0.01) * 0.2
        tc += 0.045 + 0.11 * (tc / 1.2) ** 2
        k += 1
    j = int(1.45 * SR)                                                  # 叮～（金球）
    tt = t[:n - j]
    env = np.exp(-tt / 0.45) * np.minimum(1.0, tt / 0.004)
    x[j:] += (np.sin(2 * np.pi * 1568 * tt) * 0.5 + np.sin(2 * np.pi * 2349 * tt) * 0.25 + np.sin(2 * np.pi * 3136 * tt) * 0.12) * env * 0.6
    for b, a in ((1.62, 0.25), (1.74, 0.15), (1.82, 0.08)):             # 在盤子裡彈幾下
        jj = int(b * SR)
        mm = int(0.05 * SR)
        x[jj:jj + mm] += np.sin(2 * np.pi * 1200 * t[:mm]) * np.exp(-t[:mm] / 0.012) * a
    x *= np.minimum(1.0, (d - t) / 0.12)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _神社參拜():
    """神社參拜：搖鈴「鈴鈴鈴」（很多小鈴鐺）→ 拍手兩下「啪、啪」。"""
    d = 2.0
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    rnd = np.random.default_rng(1750)
    for k in range(26):                                                  # 鈴鐺：亂數時間的高音小鈴
        j = int((0.02 + k * 0.034 + rnd.uniform(0, 0.02)) * SR)
        f = rnd.uniform(2600, 4200)
        mm = min(n - j, int(0.35 * SR))
        tt = t[:mm]
        a = 0.22 * (1 - k / 32)
        x[j:j + mm] += (np.sin(2 * np.pi * f * tt) + 0.4 * np.sin(2 * np.pi * f * 2.76 * tt)) * np.exp(-tt / 0.09) * a
    for b in (1.25, 1.55):                                               # 拍手
        j = int(b * SR)
        mm = int(0.12 * SR)
        x[j:j + mm] += _bp_fast(_noise(0.12, int(b * 100))[:mm], 700, 4500) * np.exp(-t[:mm] / 0.018) * 0.8
    x *= np.minimum(1.0, (d - t) / 0.1)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _保齡球全倒():
    """保齡球：球在木頭球道上「轟隆隆」滾（越來越近、越來越大聲）→ 撞倒球瓶「匡啷啦啦」一大片木頭碰撞聲。"""
    d = 2.6
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    roll = int(1.35 * SR)
    rn = _bp_fast(_noise(1.4, 4401)[:roll], 60, 420)                    # 低沉滾動
    rr = t[:roll]
    x[:roll] += rn * (0.25 + 0.75 * (rr / 1.35) ** 1.5) * (0.85 + 0.15 * np.sin(2 * np.pi * 9 * rr)) * 0.9
    rnd = np.random.default_rng(4402)
    for k in range(22):                                                  # 球瓶互撞：很多短短的木頭「叩」
        b = 1.35 + rnd.exponential(0.12) + k * 0.012
        j = int(b * SR)
        if j >= n - 10:
            continue
        mm = min(n - j, int(0.09 * SR))
        tt = t[:mm]
        f = rnd.uniform(380, 900)
        a = 0.5 * (1 - k / 28)
        x[j:j + mm] += (np.sin(2 * np.pi * f * tt) + 0.5 * np.sin(2 * np.pi * f * 2.3 * tt)) * np.exp(-tt / 0.018) * a
        x[j:j + mm] += _bp_fast(_noise(0.09, 4410 + k)[:mm], 900, 5000) * np.exp(-tt / 0.01) * a * 0.6
    j = roll
    mm = int(0.5 * SR)                                                   # 撞下去那一下的低音
    x[j:j + mm] += np.sin(2 * np.pi * 70 * t[:mm]) * np.exp(-t[:mm] / 0.08) * 0.6
    x *= np.minimum(1.0, (d - t) / 0.15)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _溫泉水聲():
    """溫泉：輕輕的「嘩啦」水聲（照片浮上來）→ 細細的流水聲＋幾個「咕嘟」小氣泡。"""
    d = 2.4
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    sw = _bp_fast(_noise(d, 4501)[:n], 500, 3500)                       # 嘩啦：前面大、慢慢變小
    x += sw * (np.exp(-np.maximum(0, t - 0.15) / 0.35) * np.minimum(1.0, t / 0.08)) * 0.7
    x += _bp_fast(_noise(d, 4502)[:n], 1500, 6000) * 0.08 * (0.8 + 0.2 * np.sin(2 * np.pi * 3 * t))   # 流水
    rnd = np.random.default_rng(4503)
    for k in range(7):                                                   # 氣泡：音高往上滑
        b = 0.5 + k * 0.25 + rnd.uniform(0, 0.12)
        j = int(b * SR)
        mm = min(n - j, int(0.07 * SR))
        if mm <= 0:
            continue
        tt = t[:mm]
        f0 = rnd.uniform(350, 650)
        ph = 2 * np.pi * np.cumsum(f0 * (1 + tt * 14)) / SR
        x[j:j + mm] += np.sin(ph) * np.exp(-tt / 0.02) * 0.35
    x *= np.minimum(1.0, (d - t) / 0.3)
    return _stereo(_norm(x, 0.45))

@_s("生活")
def _飛鏢命中():
    """飛鏢：「咻～」劃過空氣（由高往低的風切聲）→「咚」插進靶（木頭悶響＋一點點顫動）。"""
    d = 1.3
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    fl = int(0.42 * SR)
    tt = t[:fl]
    nz = _noise(0.45, 4601)[:fl]
    x[:fl] += _bp_fast(nz, 1800, 7000) * np.sin(np.pi * tt / 0.42) ** 2 * 0.45
    ph = 2 * np.pi * np.cumsum(2400 - 1500 * tt / 0.42) / SR                # 咻：音高往下
    x[:fl] += np.sin(ph) * np.sin(np.pi * tt / 0.42) ** 2 * 0.12
    j = fl
    mm = n - j
    tk = t[:mm]
    x[j:] += np.sin(2 * np.pi * 180 * tk) * np.exp(-tk / 0.05) * 0.8         # 咚
    x[j:] += _bp_fast(_noise(1.0, 4602)[:mm], 300, 2500) * np.exp(-tk / 0.012) * 0.6
    x[j:] += np.sin(2 * np.pi * 95 * tk) * np.exp(-tk / 0.25) * np.sin(2 * np.pi * 22 * tk) * 0.15   # 鏢尾顫動
    x *= np.minimum(1.0, (d - t) / 0.1)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _新幹線進站():
    """新幹線：月台「叮～咚～」提示音 → 列車「咻——」由遠而近滑進站（風切聲＋低沉軌道聲，由右到左）。"""
    d = 3.0
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    for b, f in ((0.0, 1046.5), (0.45, 784.0)):                         # 叮～咚～
        j = int(b * SR)
        mm = int(0.9 * SR)
        tt = t[:mm]
        x[j:j + mm] += (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(2 * np.pi * f * 2 * tt)) * np.exp(-tt / 0.35) * 0.32
    j = int(0.9 * SR)
    mm = n - j
    tt = t[:mm]
    env = np.exp(-((tt - 1.1) / 0.55) ** 2)                               # 由遠而近再慢下來
    x[j:] += _bp_fast(_noise(d, 4701)[:mm], 400, 5000) * env * 0.55
    x[j:] += np.sin(2 * np.pi * np.cumsum(90 - 30 * tt / mm * SR) / SR) * env * 0.25
    x *= np.minimum(1.0, (d - t) / 0.2)
    x = _norm(x, 0.5)
    pan = np.clip(0.5 + 0.5 * np.cos(np.pi * np.clip((t - 0.9) / 1.8, 0, 1)), 0, 1)   # 右 → 左
    return np.stack([x * (1 - pan * 0.6), x * (0.4 + pan * 0.6)], 1).astype(np.float32)

@_s("生活")
def _搖籤筒():
    """求籤：竹籤在木筒裡「喀啦喀啦」搖 → 掉出一支「喀」落在木台上 → 紙打開「沙」。"""
    d = 2.2
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    rnd = np.random.default_rng(4801)
    for k in range(40):                                                  # 搖：很多短短的竹子碰撞
        b = rnd.uniform(0.0, 0.95) + 0.04 * np.sin(k)
        j = int(max(0.0, b) * SR)
        mm = min(n - j, int(0.03 * SR))
        tt = t[:mm]
        f = rnd.uniform(900, 2200)
        x[j:j + mm] += np.sin(2 * np.pi * f * tt) * np.exp(-tt / 0.006) * rnd.uniform(0.15, 0.35)
    shake = 0.6 + 0.4 * np.sin(2 * np.pi * 4.1 * t)                      # 一下一下的搖
    x[:int(SR)] *= shake[:int(SR)]
    j = int(1.25 * SR)                                                   # 掉出來「喀」
    mm = int(0.12 * SR)
    x[j:j + mm] += np.sin(2 * np.pi * 620 * t[:mm]) * np.exp(-t[:mm] / 0.02) * 0.7
    x[j:j + mm] += _bp_fast(_noise(0.12, 4802)[:mm], 800, 4000) * np.exp(-t[:mm] / 0.01) * 0.5
    j = int(1.6 * SR)                                                    # 紙打開「沙」
    mm = int(0.35 * SR)
    x[j:j + mm] += _bp_fast(_noise(0.35, 4803)[:mm], 2000, 8000) * np.sin(np.pi * t[:mm] / 0.35) * 0.18
    x *= np.minimum(1.0, (d - t) / 0.15)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _麻將胡牌():
    """麻將：牌在桌上「喀啦喀啦」碰撞 → 一張牌「啪」用力放下（胡了）。"""
    d = 1.8
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    rnd = np.random.default_rng(4901)
    for k in range(34):                                                  # 洗牌碰撞：塑膠牌的高音「喀」
        b = rnd.uniform(0.0, 0.85)
        j = int(b * SR)
        mm = min(n - j, int(0.04 * SR))
        tt = t[:mm]
        f = rnd.uniform(1800, 3600)
        x[j:j + mm] += (np.sin(2 * np.pi * f * tt) + 0.6 * np.sin(2 * np.pi * f * 1.7 * tt)) * np.exp(-tt / 0.005) * rnd.uniform(0.12, 0.3)
    j = int(1.05 * SR)                                                   # 啪！
    mm = int(0.25 * SR)
    tt = t[:mm]
    x[j:j + mm] += (np.sin(2 * np.pi * 1400 * tt) * 0.7 + np.sin(2 * np.pi * 240 * tt)) * np.exp(-tt / 0.025) * 0.8
    x[j:j + mm] += _bp_fast(_noise(0.25, 4902)[:mm], 1000, 6000) * np.exp(-tt / 0.008) * 0.6
    x *= np.minimum(1.0, (d - t) / 0.15)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _行李轉盤():
    """機場行李轉盤：「嗶嗶」提示 → 輸送帶低低的運轉聲「轟～」＋行李箱「咚」一聲停下、扣環「喀」打開。"""
    d = 2.4
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    for b in (0.0, 0.22):                                                # 嗶嗶
        j = int(b * SR)
        mm = int(0.14 * SR)
        x[j:j + mm] += np.sin(2 * np.pi * 1320 * t[:mm]) * np.minimum(1, (0.14 - t[:mm]) / 0.02) * 0.25
    hum = _bp_fast(_noise(d, 5001)[:n], 60, 300) * 0.35 + np.sin(2 * np.pi * 50 * t) * 0.08
    x += hum * np.clip((t - 0.3) / 0.3, 0, 1) * np.clip((2.2 - t) / 0.3, 0, 1)
    for k in range(8):                                                   # 輸送帶板子一格一格「喀噠」
        j = int((0.45 + k * 0.12) * SR)
        mm = int(0.02 * SR)
        x[j:j + mm] += _bp_fast(_noise(0.02, 5010 + k)[:mm], 800, 3000) * np.exp(-t[:mm] / 0.004) * 0.25
    j = int(1.45 * SR)                                                   # 咚（停下）
    mm = int(0.3 * SR)
    x[j:j + mm] += np.sin(2 * np.pi * 110 * t[:mm]) * np.exp(-t[:mm] / 0.06) * 0.7
    j = int(1.8 * SR)                                                    # 喀（扣環打開）
    mm = int(0.05 * SR)
    x[j:j + mm] += (np.sin(2 * np.pi * 2600 * t[:mm]) + _bp_fast(_noise(0.05, 5020)[:mm], 2000, 7000)) * np.exp(-t[:mm] / 0.006) * 0.5
    x *= np.minimum(1.0, (d - t) / 0.15)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _吸麵條():
    """吃拉麵：碗筷「叮」一聲 → 「嘶溜～」吸麵（氣音由低到高、一陣一陣）→ 滿足的熱湯「咕嘟」。"""
    d = 2.0
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    mm = int(0.4 * SR)                                                   # 叮（瓷碗）
    x[:mm] += (np.sin(2 * np.pi * 2350 * t[:mm]) + 0.5 * np.sin(2 * np.pi * 3720 * t[:mm])) * np.exp(-t[:mm] / 0.09) * 0.3
    j = int(0.35 * SR)
    mm = int(0.9 * SR)
    tt = t[:mm]
    env = np.sin(np.pi * tt / 0.9) ** 0.7 * (0.65 + 0.35 * np.sin(2 * np.pi * 7 * tt) ** 2)
    sl = _bp_fast(_noise(0.9, 5101)[:mm], 1500, 6500) * env * 0.6
    x[j:j + mm] += sl
    j = int(1.4 * SR)
    mm = int(0.25 * SR)
    ph = 2 * np.pi * np.cumsum(220 + 400 * t[:mm]) / SR                  # 咕嘟
    x[j:j + mm] += np.sin(ph) * np.exp(-t[:mm] / 0.05) * 0.4
    x *= np.minimum(1.0, (d - t) / 0.12)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _鎂光燈():
    """老照相館：快門「喀」→ 鎂光粉「噗！」一閃（低沉爆氣＋亮的嘶聲）→ 煙散開的「嘶～」慢慢消失。"""
    d = 1.6
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    mm = int(0.04 * SR)                                                  # 喀（快門）
    x[:mm] += (np.sin(2 * np.pi * 1800 * t[:mm]) * 0.5 + _bp_fast(_noise(0.04, 5201)[:mm], 1500, 6000)) * np.exp(-t[:mm] / 0.006) * 0.5
    j = int(0.12 * SR)
    mm = int(0.5 * SR)
    tt = t[:mm]
    boom = _bp_fast(_noise(0.5, 5202)[:mm], 60, 700) * np.exp(-tt / 0.07) * 1.0    # 噗
    boom += np.sin(2 * np.pi * (70 + 60 * np.exp(-tt / 0.05)) * tt) * np.exp(-tt / 0.09) * 0.6
    x[j:j + mm] += boom
    j2 = int(0.14 * SR)
    mm2 = n - j2
    tt2 = t[:mm2]
    hiss = _bp_fast(_noise(d, 5203)[:mm2], 2500, 9000) * (np.exp(-tt2 / 0.05) * 0.5 + np.exp(-tt2 / 0.45) * 0.18)
    x[j2:] += hiss
    x *= np.minimum(1.0, (d - t) / 0.15)
    return _stereo(_norm(x, 0.55))

@_s("生活")
def _珍奶戳吸管():
    """手搖飲：杯子放到桌上「叩」→ 吸管戳破封膜「啵！」→ 吸一口「咻嚕嚕」（珍珠滑上來）。"""
    d = 1.8
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    mm = int(0.12 * SR)                                                  # 叩（杯子放下）
    x[:mm] += (np.sin(2 * np.pi * 180 * t[:mm]) + _bp_fast(_noise(0.12, 5301)[:mm], 300, 2000) * 0.5) * np.exp(-t[:mm] / 0.02) * 0.6
    j = int(0.55 * SR)                                                   # 啵（戳破封膜）
    mm = int(0.15 * SR)
    ph = 2 * np.pi * np.cumsum(900 - 500 * np.minimum(1.0, t[:mm] / 0.03)) / SR
    x[j:j + mm] += (np.sin(ph) * 0.8 + _bp_fast(_noise(0.15, 5302)[:mm], 1000, 6000) * 0.5) * np.exp(-t[:mm] / 0.018)
    j = int(0.85 * SR)                                                   # 咻嚕嚕（吸）
    mm = int(0.8 * SR)
    tt = t[:mm]
    env = np.sin(np.pi * tt / 0.8) ** 0.8
    sip = _bp_fast(_noise(0.8, 5303)[:mm], 800, 4000) * env * 0.35
    for k in range(5):                                                   # 珍珠「嚕」一顆顆
        jj = int((0.1 + k * 0.13) * SR)
        m2 = int(0.06 * SR)
        if jj + m2 <= mm:
            sip[jj:jj + m2] += np.sin(2 * np.pi * (260 + 40 * k) * t[:m2]) * np.exp(-t[:m2] / 0.015) * 0.35
    x[j:j + mm] += sip
    x *= np.minimum(1.0, (d - t) / 0.12)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _爆米花():
    """電影院爆米花：一開始「砰！」一大聲，接著「啪啪啪」越來越密再變稀，每顆高低不同，左右散開。"""
    d = 1.6
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    xl = np.zeros(n, np.float32)
    xr = np.zeros(n, np.float32)
    rng = np.random.default_rng(5401)
    mm = int(0.2 * SR)                                                   # 砰（第一顆大的）
    big = _bp_fast(_noise(0.2, 5402)[:mm], 200, 3000) * np.exp(-t[:mm] / 0.025)
    big += np.sin(2 * np.pi * 150 * t[:mm]) * np.exp(-t[:mm] / 0.04) * 0.5
    xl[:mm] += big
    xr[:mm] += big
    pops = np.sort(np.concatenate([rng.normal(0.45, 0.22, 34)]))
    pops = pops[(pops > 0.05) & (pops < d - 0.1)]
    m2 = int(0.035 * SR)
    for k, tp in enumerate(pops):
        j = int(tp * SR)
        f0 = rng.uniform(900, 2600)
        p_ = (np.sin(2 * np.pi * f0 * t[:m2]) * 0.4 + _bp_fast(_noise(0.035, 5410 + k)[:m2], 800, 7000)) * np.exp(-t[:m2] / 0.006)
        p_ *= rng.uniform(0.35, 0.8)
        pan = rng.uniform(0.2, 0.8)
        xl[j:j + m2] += p_[:n - j] * (1 - pan)
        xr[j:j + m2] += p_[:n - j] * pan
    fade = np.minimum(1.0, (d - t) / 0.12)
    out = np.stack([xl * fade, xr * fade], 1)
    return (out / max(1e-6, float(np.abs(out).max())) * 0.55).astype(np.float32)

@_s("生活")
def _發芽開花():
    """種子開花：小芽「咻～」往上長（滑音越來越高，有一點顫音），開花時一串「叮鈴鈴」鈴聲往上跳，最後一點閃亮。"""
    d = 2.4
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    mm = int(1.0 * SR)                                                   # 咻～（往上長）
    tt = t[:mm]
    f = 300 * (4.0 ** (tt / 1.0)) * (1 + 0.012 * np.sin(2 * np.pi * 6 * tt))
    ph = 2 * np.pi * np.cumsum(f) / SR
    env = np.minimum(1.0, tt / 0.15) * np.exp(-np.maximum(0, tt - 0.7) / 0.12)
    x[:mm] += (np.sin(ph) * 0.5 + np.sin(ph * 2) * 0.12) * env * 0.5
    notes = [1047, 1319, 1568, 2093, 2637]                               # 叮鈴鈴（C 大調往上）
    m2 = int(0.9 * SR)
    for k, fq in enumerate(notes):
        j = int((0.95 + k * 0.09) * SR)
        mmk = min(m2, n - j)
        tk = t[:mmk]
        b = (np.sin(2 * np.pi * fq * tk) + 0.35 * np.sin(2 * np.pi * fq * 2.76 * tk) * np.exp(-tk / 0.05)) * np.exp(-tk / 0.35)
        x[j:j + mmk] += b * 0.32
    j = int(1.55 * SR)                                                   # 閃亮（高頻沙沙）
    m3 = int(0.6 * SR)
    x[j:j + m3] += _bp_fast(_noise(0.6, 5501)[:m3], 6000, 12000) * np.sin(np.pi * t[:m3] / 0.6) * 0.12
    x *= np.minimum(1.0, (d - t) / 0.2)
    return _stereo(_norm(x, 0.5))

@_s("趣味")
def _玩具火車():
    """玩具小火車：「喀噠喀噠」越開越快的車輪聲，接著兩聲「嘟～嘟～」汽笛（兩個音一起響、有一點顫音）。"""
    d = 2.6
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    nz = _noise(d, 6907)
    tt = 0.0
    k = 0
    while tt < 1.15:                                                     # 喀噠喀噠（越來越快）
        j = int(tt * SR)
        m = min(int(0.06 * SR), n - j)
        b = _bp_fast(nz[j:j + m], 900, 3500) * np.exp(-t[:m] / 0.012) * (0.55 if k % 2 else 0.35)
        x[j:j + m] += b
        tt += max(0.075, 0.2 - k * 0.012)
        k += 1
    for (a, b_) in ((1.15, 1.55), (1.75, 2.45)):                         # 嘟～嘟～
        j0, j1 = int(a * SR), int(b_ * SR)
        tk = t[:j1 - j0]
        vib = 1 + 0.006 * np.sin(2 * np.pi * 5.5 * tk)
        env = np.minimum(1.0, tk / 0.04) * np.minimum(1.0, (b_ - a - tk) / 0.08)
        s_ = np.zeros_like(tk)
        for f, g in ((523, 0.5), (659, 0.42), (784, 0.25)):
            ph = 2 * np.pi * np.cumsum(f * vib) / SR
            s_ += (np.sin(ph) + 0.3 * np.sin(ph * 2) + 0.12 * np.sin(ph * 3)) * g
        nz2 = _bp_fast(_noise(b_ - a + 0.01, 6911), 1500, 5000)[:len(tk)]
        s_[:len(nz2)] += nz2 * 0.08                                          # 一點氣聲
        x[j0:j1] += s_ * env * 0.45
    x *= np.minimum(1.0, (d - t) / 0.1)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _紙鶴展翅():
    """千紙鶴：紙翅膀「啪啦啪啦」拍幾下（越來越近、左右移動），攤開紙「唰～」一聲，翻過來「叮～」一聲清亮的鈴。"""
    d = 2.6
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    xl = np.zeros(n, np.float32)
    xr = np.zeros(n, np.float32)
    nz = _noise(d, 7031)
    for k in range(9):                                                   # 啪啦啪啦（紙翅膀）
        tp = 0.04 + k * 0.105
        j = int(tp * SR)
        m = min(int(0.07 * SR), n - j)
        b = _bp_fast(nz[j:j + m], 1500, 7000) * np.exp(-t[:m] / 0.018) * (0.25 + 0.06 * k)
        pan = 0.15 + 0.7 * (k / 8)
        xl[j:j + m] += b * (1 - pan)
        xr[j:j + m] += b * pan
    j0, j1 = int(1.05 * SR), int(1.5 * SR)                               # 唰～（攤開紙）
    tk = t[:j1 - j0]
    sw = _bp_fast(_noise(0.46, 7033)[:j1 - j0], 1200, 6000) * np.sin(np.pi * tk / 0.45) ** 1.5 * 0.35
    xl[j0:j1] += sw
    xr[j0:j1] += sw
    j = int(1.62 * SR)                                                   # 叮～
    mm = n - j
    tk = t[:mm]
    bell = (np.sin(2 * np.pi * 1568 * tk) + 0.4 * np.sin(2 * np.pi * 2349 * tk) * np.exp(-tk / 0.3)
            + 0.2 * np.sin(2 * np.pi * 1568 * 2.76 * tk) * np.exp(-tk / 0.06)) * np.exp(-tk / 0.45) * 0.4
    xl[j:] += bell
    xr[j:] += bell
    fade = np.minimum(1.0, (d - t) / 0.15)
    out = np.stack([xl * fade, xr * fade], 1)
    return (out / max(1e-6, float(np.abs(out).max())) * 0.55).astype(np.float32)

@_s("生活")
def _筆打勾():
    """願望清單：筆尖在紙上「唰、唰～」打一個勾（短一筆、長一筆），螢光筆「嘶～」畫過去，最後「啵」蓋上筆蓋。"""
    d = 1.6
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    for a, L, g in ((0.05, 0.08, 0.5), (0.16, 0.2, 0.6)):               # 打勾兩筆
        j, m = int(a * SR), int(L * SR)
        tk = t[:m]
        env = np.sin(np.pi * tk / L) ** 0.7
        x[j:j + m] += _bp_fast(_noise(L + 0.01, 7101 + j)[:m], 2500, 9000) * env * g
    j, m = int(0.55 * SR), int(0.55 * SR)                                # 螢光筆
    tk = t[:m]
    env = np.minimum(1.0, tk / 0.05) * np.minimum(1.0, (0.55 - tk) / 0.08)
    x[j:j + m] += _bp_fast(_noise(0.56, 7111)[:m], 1200, 5000) * env * 0.3
    j, m = int(1.25 * SR), int(0.08 * SR)                                # 啵（筆蓋）
    tk = t[:m]
    x[j:j + m] += (np.sin(2 * np.pi * 900 * tk) * 0.6 + _bp_fast(_noise(0.09, 7121)[:m], 1500, 6000) * 0.4) * np.exp(-tk / 0.012)
    x *= np.minimum(1.0, (d - t) / 0.1)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _賀卡打開():
    """立體賀卡：厚紙卡「沙～」翻開，立體紙片「啪」一聲立起來，接著像音樂賀卡一樣「叮鈴鈴」一小段旋律（鐘琴）。"""
    d = 2.8
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    m = int(0.5 * SR)                                                    # 沙～（翻開）
    tk = t[:m]
    x[:m] += _bp_fast(_noise(0.5, 7201)[:m], 800, 5000) * np.sin(np.pi * tk / 0.5) ** 1.3 * 0.35
    j, m2 = int(0.5 * SR), int(0.05 * SR)                                # 啪（立起來）
    x[j:j + m2] += _bp_fast(_noise(0.06, 7203)[:m2], 600, 4000) * np.exp(-t[:m2] / 0.01) * 0.8
    notes = [(0.7, 1568), (0.88, 1319), (1.06, 1175), (1.24, 1047), (1.5, 1175), (1.68, 1568), (1.9, 2093)]
    for tp, fq in notes:                                                 # 叮鈴鈴（音樂卡片的旋律）
        j = int(tp * SR)
        mk = n - j
        tk = t[:mk]
        b = (np.sin(2 * np.pi * fq * tk) + 0.3 * np.sin(2 * np.pi * fq * 3 * tk) * np.exp(-tk / 0.08)) * np.exp(-tk / 0.4)
        x[j:] += b * 0.28
    x *= np.minimum(1.0, (d - t) / 0.2)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _烤餅乾():
    """烤餅乾：餅乾模壓進麵團「咚」一聲悶響，拿起來「啵」，接著烤箱計時器「叮～」（兩個泛音、慢慢消失）。"""
    d = 2.2
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    m = int(0.15 * SR)                                                   # 咚（壓下去，悶悶的）
    tk = t[:m]
    x[:m] += (np.sin(2 * np.pi * 110 * tk) * 0.8 + _bp_fast(_noise(0.15, 7301)[:m], 150, 900) * 0.6) * np.exp(-tk / 0.035)
    j, m2 = int(0.4 * SR), int(0.06 * SR)                                # 啵（拿起來）
    tk = t[:m2]
    f = 500 + 900 * tk / 0.06
    x[j:j + m2] += np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tk / 0.02) * 0.5
    j = int(0.9 * SR)                                                    # 叮～（烤箱）
    tk = t[:n - j]
    x[j:] += (np.sin(2 * np.pi * 2637 * tk) + 0.5 * np.sin(2 * np.pi * 3951 * tk) * np.exp(-tk / 0.25)) * np.exp(-tk / 0.5) * 0.35
    x *= np.minimum(1.0, (d - t) / 0.15)
    return _stereo(_norm(x, 0.5))

@_s("轉場")
def _方塊翻轉():
    """方塊翻轉：「咻～」一聲風切（濾波噪音、音高往上再往下），轉到定位「咯」一聲木頭小敲擊＋一點點回彈。"""
    d = 1.0
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    m = int(0.6 * SR)
    tk = t[:m]
    env = np.sin(np.pi * np.clip(tk / 0.6, 0, 1)) ** 1.5
    x[:m] += (_bp_fast(_noise(0.6, 7501)[:m], 700, 3200) * env * 0.7).astype(np.float32)
    for j0, a0 in ((0.6, 0.8), (0.72, 0.3)):                            # 咯（定位）＋小回彈
        j, m2 = int(j0 * SR), int(0.08 * SR)
        tk = t[:m2]
        x[j:j + m2] += ((np.sin(2 * np.pi * 820 * tk) + 0.6 * np.sin(2 * np.pi * 1730 * tk)) * np.exp(-tk / 0.012) * a0).astype(np.float32)
    x *= np.minimum(1.0, (d - t) / 0.1)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _福到了():
    """福到了：紙張翻面「啪」一聲，接著一串往上的金色鈴聲（五聲音階）和小鑼「鏘～」。"""
    d = 2.0
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    m = int(0.12 * SR)                                                   # 啪（紙翻面）
    x[:m] += (_bp_fast(_noise(0.12, 7601)[:m], 900, 5000) * np.exp(-t[:m] / 0.03) * 0.9).astype(np.float32)
    for k, f in enumerate((1047, 1175, 1319, 1568, 1760, 2093)):         # 叮叮叮（五聲音階往上）
        j = int((0.12 + k * 0.07) * SR)
        tk = t[:n - j]
        x[j:] += (np.sin(2 * np.pi * f * tk) * np.exp(-tk / 0.35) * 0.18).astype(np.float32)
    j = int(0.6 * SR)                                                    # 鏘（小鑼：幾個不整數倍的泛音）
    tk = t[:n - j]
    gong = sum(np.sin(2 * np.pi * f * tk + ph) * a for f, a, ph in ((620, 0.5, 0), (933, 0.35, 1), (1411, 0.25, 2), (2140, 0.15, 3)))
    x[j:] += (gong * np.exp(-tk / 0.45) * (1 + 0.15 * np.sin(2 * np.pi * 5 * tk)) * 0.5).astype(np.float32)
    x *= np.minimum(1.0, (d - t) / 0.15)
    return _stereo(_norm(x, 0.5))

@_s("自然")
def _衝浪板():
    """衝浪板：海浪「唰～」湧上來又退下（低通噪音慢慢起伏），中間板子插進沙裡「噗」一聲悶響＋沙子沙沙。"""
    d = 2.4
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    wave = _lp_fast(_noise(d, 7701), 1400) * (np.sin(np.pi * np.clip(t / 2.2, 0, 1)) ** 2) * 0.8
    x = wave.astype(np.float32)
    j, m = int(0.55 * SR), int(0.2 * SR)                                 # 噗（插進沙裡）
    tk = t[:m]
    x[j:j + m] += ((np.sin(2 * np.pi * 75 * tk) * 0.9 + _bp_fast(_noise(0.2, 7702)[:m], 200, 1200) * 0.5) * np.exp(-tk / 0.05)).astype(np.float32)
    j2, m2 = int(0.6 * SR), int(0.5 * SR)                                # 沙沙
    tk = t[:m2]
    x[j2:j2 + m2] += (_bp_fast(_noise(0.5, 7703)[:m2], 2500, 7000) * np.exp(-tk / 0.15) * 0.25).astype(np.float32)
    x *= np.minimum(1.0, (d - t) / 0.2)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _熱可可():
    """熱可可：棉花糖「咚」掉進杯子（低沉水聲＋小水花），接著湯匙輕敲杯緣「叮叮」。"""
    d = 1.6
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    m = int(0.25 * SR)
    tk = t[:m]
    f = 180 + 420 * np.exp(-tk / 0.03)                   # 咚（往上滑的水泡聲）
    x[:m] += (np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tk / 0.07) * 0.8).astype(np.float32)
    x[:m] += (_bp_fast(_noise(0.25, 8801)[:m], 800, 4000) * np.exp(-tk / 0.04) * 0.3).astype(np.float32)
    for k, st in enumerate((0.55, 0.8)):                 # 叮叮
        j = int(st * SR)
        mm = min(n - j, int(0.7 * SR))
        tk = t[:mm]
        x[j:j + mm] += ((np.sin(2 * np.pi * 2350 * tk) + 0.4 * np.sin(2 * np.pi * 5870 * tk)) * np.exp(-tk / 0.18) * (0.35 - k * 0.08)).astype(np.float32)
    x *= np.minimum(1.0, (d - t) / 0.2)
    return _stereo(_norm(x, 0.5))

@_s("自然")
def _撐傘():
    """撐傘：傘布「咻～啪」打開，接著雨點滴滴答答打在傘面上。"""
    d = 2.2
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    m = int(0.25 * SR)                                   # 咻（布滑開）
    tk = t[:m]
    x[:m] += (_bp_fast(_noise(0.25, 9901)[:m], 1500, 6000) * np.sin(np.pi * tk / 0.25) * 0.35).astype(np.float32)
    j = int(0.24 * SR)                                   # 啪
    mm = int(0.12 * SR)
    tk = t[:mm]
    x[j:j + mm] += ((_bp_fast(_noise(0.12, 9902)[:mm], 300, 3000) * 0.9 + np.sin(2 * np.pi * 110 * tk) * 0.6) * np.exp(-tk / 0.025)).astype(np.float32)
    rng = np.random.default_rng(9903)                    # 滴滴答答
    for st in np.sort(rng.uniform(0.45, 2.0, 26)):
        k = int(st * SR)
        ml = min(n - k, int(0.04 * SR))
        tk = t[:ml]
        f = rng.uniform(1800, 3400)
        x[k:k + ml] += (np.sin(2 * np.pi * f * tk) * np.exp(-tk / 0.008) * rng.uniform(0.08, 0.2)).astype(np.float32)
    x[int(0.4 * SR):] += (_lp_fast(_noise(d - 0.4, 9904), 3000)[: n - int(0.4 * SR)] * 0.05).astype(np.float32)
    x *= np.minimum(1.0, (d - t) / 0.3)
    return _stereo(_norm(x, 0.5))

@_s("生活")
def _冰淇淋():
    """冰淇淋：一球冰淇淋「啵～咚」軟軟地掉在甜筒上（往下滑的低音＋悶悶的噪音），接著糖粒灑下來「沙啦啦」＋小鈴聲。"""
    d = 1.5
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    m = int(0.3 * SR)
    tk = t[:m]
    f = 120 + 260 * np.exp(-tk / 0.04)                   # 啵～咚（往下滑、軟軟的）
    x[:m] += (np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tk / 0.08) * 0.85).astype(np.float32)
    x[:m] += (_lp_fast(_noise(0.3, 8811), 900)[:m] * np.exp(-tk / 0.05) * 0.4).astype(np.float32)
    rng = np.random.default_rng(8812)                    # 糖粒沙啦啦
    for st in np.sort(rng.uniform(0.18, 0.9, 30)):
        k = int(st * SR)
        ml = min(n - k, int(0.02 * SR))
        tk = t[:ml]
        x[k:k + ml] += (np.sin(2 * np.pi * rng.uniform(3500, 6500) * tk) * np.exp(-tk / 0.004) * rng.uniform(0.05, 0.14)).astype(np.float32)
    for k, (st, fr) in enumerate(((0.25, 1568.0), (0.38, 2093.0), (0.5, 2637.0))):   # 叮叮叮（往上）
        j = int(st * SR)
        mm = min(n - j, int(0.8 * SR))
        tk = t[:mm]
        x[j:j + mm] += ((np.sin(2 * np.pi * fr * tk) + 0.3 * np.sin(2 * np.pi * fr * 2.76 * tk)) * np.exp(-tk / 0.2) * 0.22).astype(np.float32)
    x *= np.minimum(1.0, (d - t) / 0.2)
    return _stereo(_norm(x, 0.5))

@_s("自然")
def _冰塊碎裂():
    """冰塊碎裂：「喀啦」冰裂開（高頻劈啪）、「嘩啦」碎冰掉下來叮叮噹噹，最後一點冷冷的風聲。"""
    d = 1.8
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    rng = np.random.default_rng(8821)
    for st in np.sort(rng.uniform(0.0, 0.3, 14)):         # 喀啦（一串劈啪）
        k = int(st * SR)
        ml = min(n - k, int(0.03 * SR))
        x[k:k + ml] += (_bp_fast(_noise(0.03, int(st * 1e4) + 1)[:ml], 2000, 9000) * np.exp(-t[:ml] / 0.004) * rng.uniform(0.4, 0.9)).astype(np.float32)
    j = int(0.32 * SR)                                     # 嘩啦
    mm = min(n - j, int(0.5 * SR))
    tk = t[:mm]
    x[j:j + mm] += (_bp_fast(_noise(0.5, 8822)[:mm], 1500, 7000) * np.exp(-tk / 0.12) * 0.5).astype(np.float32)
    for st in np.sort(rng.uniform(0.35, 1.3, 22)):        # 碎冰叮叮噹噹
        k = int(st * SR)
        ml = min(n - k, int(0.15 * SR))
        tk = t[:ml]
        f = rng.uniform(2500, 6000)
        x[k:k + ml] += ((np.sin(2 * np.pi * f * tk) + 0.4 * np.sin(2 * np.pi * f * 1.51 * tk)) * np.exp(-tk / 0.03) * rng.uniform(0.06, 0.18)).astype(np.float32)
    x += (_lp_fast(_noise(d, 8823), 1200)[:n] * 0.04 * np.minimum(1.0, t / 0.6)).astype(np.float32)   # 冷風
    x *= np.minimum(1.0, (d - t) / 0.3)
    return _stereo(_norm(x, 0.5))

@_s("自然")
def _燈塔霧笛():
    """燈塔霧笛：遠遠的低沉「嗚——」（兩個音疊在一起、慢慢起來慢慢收），底下是海浪沙沙。"""
    d = 2.6
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    env = np.clip(t / 0.35, 0, 1) * np.clip((1.9 - t) / 0.6, 0, 1)
    x = np.zeros(n, np.float32)
    for f, a in ((110.0, 1.0), (165.0, 0.55), (220.0, 0.3), (330.0, 0.12)):
        x += (np.sin(2 * np.pi * f * t + 0.3 * np.sin(2 * np.pi * 0.7 * t)) * a).astype(np.float32)
    x = np.tanh(x * 1.4) * env * 0.6
    wave = _lp_fast(_noise(d, 9311), 900)[:n] * (0.12 + 0.1 * np.sin(2 * np.pi * 0.4 * t) ** 2)
    x = (x + wave).astype(np.float32)
    x *= np.minimum(1.0, (d - t) / 0.4)
    return _stereo(_norm(x, 0.5))

@_s("自然")
def _紙船漂流():
    """紙船漂流：小河潺潺的水聲（濾過的雜訊、慢慢起伏）＋幾聲水滴「噗」，最後紙張輕輕沙沙。"""
    d = 2.4
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = _lp_fast(_noise(d, 9417), 1400)[:n] * (0.25 + 0.15 * np.sin(2 * np.pi * 0.9 * t) ** 2)
    for k, t0 in enumerate((0.25, 0.7, 1.15, 1.6)):
        m = t >= t0
        tt = t[m] - t0
        f = 900 + 600 * (k % 2) + 1800 * tt
        x[m] += (np.sin(2 * np.pi * f * tt) * np.exp(-tt * 28) * 0.45).astype(np.float32)
    rs = (t > 1.85) & (t < 2.2)
    x[rs] += _noise(d, 9418)[:n][rs] * 0.12 * np.sin(np.pi * (t[rs] - 1.85) / 0.35)
    x *= np.minimum(1.0, t / 0.2) * np.minimum(1.0, (d - t) / 0.4)
    return _stereo(_norm(x.astype(np.float32), 0.5))

@_s("生活")
def _單車鈴鐺():
    """單車鈴鐺：拇指撥鈴「叮鈴、叮鈴」兩下（金屬鈴不是整數倍泛音、兩個很近的頻率拍出顫音），後面飛輪「答答答」慢下來。"""
    d = 2.0
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    for t0 in (0.05, 0.3, 0.75, 1.0):
        m = t >= t0
        tt = t[m] - t0
        y = np.zeros(len(tt), np.float32)
        for f, a, dk in ((2350.0, 1.0, 2.2), (2362.0, 0.8, 2.2), (6480.0, 0.45, 5.0), (12700.0, 0.18, 9.0)):
            y += (np.sin(2 * np.pi * f * tt) * a * np.exp(-tt * dk)).astype(np.float32)
        y *= np.minimum(1.0, tt / 0.002)
        x[m] += y * (1.0 if t0 in (0.05, 0.75) else 0.75)
    tick = 1.25
    k = 0
    while tick < d - 0.05:                                   # 飛輪
        i0 = int(tick * SR)
        ln = min(n - i0, int(SR * 0.006))
        if ln > 0:
            x[i0:i0 + ln] += (_noise(0.006, 9500 + k)[:ln] * np.exp(-np.arange(ln) / (SR * 0.0015)) * 0.25).astype(np.float32)
        tick += 0.035 + 0.012 * k
        k += 1
    x *= np.minimum(1.0, (d - t) / 0.3)
    return _stereo(_norm(x.astype(np.float32), 0.6))

@_s("介面")
def _按讚愛心():
    """按讚愛心：輕輕「啵」一聲（往下滑的音高）＋兩個亮亮的小鈴「叮叮」往上。"""
    d = 0.9
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = (np.sin(2 * np.pi * (520 * t - 900 * t * t)) * np.exp(-t * 30)).astype(np.float32) * 0.9
    for t0, f in ((0.09, 1568.0), (0.18, 2093.0)):
        m = t >= t0
        tt = t[m] - t0
        x[m] += (np.sin(2 * np.pi * f * tt) * 0.5 + np.sin(2 * np.pi * f * 2.01 * tt) * 0.18).astype(np.float32) * np.exp(-tt * 9).astype(np.float32)
    x *= np.minimum(1.0, (d - t) / 0.2)
    return _stereo(_norm(x.astype(np.float32), 0.55))

@_s("生活")
def _翻牌看板():
    """機場翻牌看板：一連串很快的「喀啦喀啦喀啦」塑膠片翻動聲（越來越稀、最後停住），加一聲提示「叮咚」。"""
    d = 1.8
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    rnd = np.random.default_rng(9611)
    tt_ = 0.02
    k = 0
    while tt_ < 1.15:
        i0 = int(tt_ * SR)
        ln = min(n - i0, int(SR * 0.012))
        if ln > 0:
            env = np.exp(-np.arange(ln) / (SR * 0.0022)).astype(np.float32)
            f = 2200 + 900 * rnd.random()
            click = (rnd.standard_normal(ln).astype(np.float32) * 0.6 + np.sin(2 * np.pi * f * np.arange(ln) / SR).astype(np.float32) * 0.4)
            x[i0:i0 + ln] += click * env * (0.5 + 0.5 * rnd.random())
        tt_ += 0.022 + 0.05 * (tt_ / 1.15) ** 2 + 0.008 * rnd.random()
        k += 1
    for t0, f in ((1.25, 659.0), (1.45, 523.0)):                 # 叮咚
        m = t >= t0
        tm = t[m] - t0
        x[m] += (np.sin(2 * np.pi * f * tm) * 0.35 + np.sin(2 * np.pi * f * 2 * tm) * 0.08).astype(np.float32) * np.exp(-tm * 4).astype(np.float32)
    x *= np.minimum(1.0, (d - t) / 0.2)
    return _stereo(_norm(x.astype(np.float32), 0.55))

@_s("生活")
def _幻燈機():
    """老式幻燈機換片：「喀－嚓」兩段機械聲（推片的金屬滑動＋卡進去的悶響），後面風扇低低的嗡嗡聲。"""
    d = 1.2
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    rnd = np.random.default_rng(9707)
    m = (t > 0.02) & (t < 0.16)                                  # 推片：濾過的雜訊「唰」
    x[m] += _lp_fast(rnd.standard_normal(n).astype(np.float32), 2500)[m] * 0.5 * np.sin(np.pi * (t[m] - 0.02) / 0.14)
    for t0, f, a in ((0.02, 1800.0, 0.6), (0.17, 420.0, 1.0), (0.19, 2600.0, 0.45)):   # 喀、嚓（悶響＋金屬）
        mm = t >= t0
        tt = t[mm] - t0
        x[mm] += (np.sin(2 * np.pi * f * tt) * np.exp(-tt * (90 if f > 1000 else 45)) * a).astype(np.float32)
        x[mm] += (rnd.standard_normal(int(mm.sum())).astype(np.float32) * np.exp(-tt * 160) * a * 0.5)
    fan = (np.sin(2 * np.pi * 110 * t) * 0.06 + np.sin(2 * np.pi * 220 * t) * 0.03).astype(np.float32)
    x += fan * np.minimum(1.0, t / 0.3)
    x *= np.minimum(1.0, (d - t) / 0.3)
    return _stereo(_norm(x.astype(np.float32), 0.55))

@_s("自然")
def _夏日風鈴():
    """玻璃風鈴：一陣風吹來「叮—鈴—」三四下，高音玻璃泛音（不整數倍）慢慢消失，後面一點點風聲。"""
    d = 2.6
    n = int(SR * d)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    rnd = np.random.default_rng(4545)
    for t0, f, a in ((0.05, 2350.0, 1.0), (0.42, 2620.0, 0.7), (0.78, 2350.0, 0.55), (1.25, 2480.0, 0.35)):
        m = t >= t0
        tt = t[m] - t0
        tone = (np.sin(2 * np.pi * f * tt) + 0.45 * np.sin(2 * np.pi * f * 2.76 * tt) * np.exp(-tt * 3)
                + 0.25 * np.sin(2 * np.pi * f * 5.4 * tt) * np.exp(-tt * 6))
        x[m] += (tone * np.exp(-tt * 1.6) * a).astype(np.float32)
    wind = _lp_fast(rnd.standard_normal(n).astype(np.float32), 500) * 0.25
    x += wind * np.sin(np.pi * t / d) ** 2
    x *= np.minimum(1.0, (d - t) / 0.3)
    return _stereo(_norm(x.astype(np.float32), 0.5))

# ---------------------------------------------------------------- 存檔
# 修正過的音效：檔名加 _r 版本，舊的快取檔（壞的）就不會再被用到
_REV = {"電梯到達": 2}


def sfx_path(name: str) -> str:
    from .proxy import cache_dir
    d = os.path.join(cache_dir(), "sfx_v1")
    os.makedirs(d, exist_ok=True)
    rev = _REV.get(name)
    p = os.path.join(d, f"{list(SFX).index(name):02d}_{name}" + (f"_r{rev}" if rev else "") + ".wav")
    if not os.path.exists(p):
        x = SFX[name][1]()
        if x.ndim == 1:
            x = _stereo(x)
        x = np.clip(x, -1, 1)
        pcm = (x * 32767).astype("<i2")
        tmp = p + ".part"
        with wave.open(tmp, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(pcm.tobytes())
        os.replace(tmp, p)
    return p
