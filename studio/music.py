"""音樂分析（v3.0）：節拍、強拍（每小節第一拍）、每一拍的力度、能量曲線、段落（前奏 / 主歌 / 副歌 / 尾奏）、爆點。

範本與自動成片用它決定：重擊放在強拍、副歌放最精彩的畫面、能量高時剪得快、爆點前留一拍空。
結果記在硬碟快取（同一首歌只算一次）。
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, asdict

import numpy as np


@dataclass
class Music:
    bpm: float = 0.0
    beats: list = field(default_factory=list)        # 每一拍的秒數
    strength: list = field(default_factory=list)     # 每一拍的力度 0~1
    downbeats: list = field(default_factory=list)    # 強拍（每小節第一拍）的秒數
    energy: list = field(default_factory=list)       # 每小節能量 0~1（和 bars 對應）
    bars: list = field(default_factory=list)         # 每小節開始秒數
    sections: list = field(default_factory=list)     # [[開始, 結束, "前奏/主歌/副歌/橋段/尾奏", 能量], …]
    drops: list = field(default_factory=list)        # 爆點（能量突然升高）的秒數
    duration: float = 0.0

    # ---- 查詢
    def section_at(self, t: float) -> str:
        for a, b, lab, _e in self.sections:
            if a <= t < b:
                return lab
        return "主歌"

    def energy_at(self, t: float) -> float:
        if not self.bars:
            return 0.5
        i = int(np.searchsorted(self.bars, t, side="right")) - 1
        return float(self.energy[max(0, min(i, len(self.energy) - 1))])

    def is_downbeat(self, t: float, tol: float = 0.08) -> bool:
        if not self.downbeats:
            return False
        i = int(np.searchsorted(self.downbeats, t))
        return any(abs(self.downbeats[j] - t) <= tol for j in (i - 1, i) if 0 <= j < len(self.downbeats))

    def chorus_ranges(self):
        return [(a, b) for a, b, lab, _ in self.sections if lab == "副歌"]


def _cache_file(path: str) -> str:
    from .proxy import key_path
    return key_path(("music_v3", path, os.path.getmtime(path) if os.path.exists(path) else 0), ".json")


def analyze(path: str, use_cache: bool = True) -> Music:
    f = _cache_file(path)
    if use_cache and os.path.exists(f):
        try:
            return Music(**json.load(open(f, encoding="utf-8")))
        except Exception:
            pass
    m = _analyze(path)
    try:
        json.dump(asdict(m), open(f, "w", encoding="utf-8"))
    except Exception:
        pass
    return m


def _analyze(path: str) -> Music:
    from .ai_local import detect_beats, load_pcm
    bpm, beats = detect_beats(path)
    sr, hop, n_fft = 11025, 256, 1024
    y = load_pcm(path, sr, True)
    dur = len(y) / sr if y.size else 0.0
    m = Music(bpm=bpm, beats=[round(b, 3) for b in beats], duration=round(dur, 3))
    if y.size < sr * 2 or len(beats) < 8:
        m.sections = [[0.0, dur, "主歌", 0.5]]
        return m
    # 低頻（大鼓）與整體能量，每個分析格
    nfr = 1 + (len(y) - n_fft) // hop
    win = np.hanning(n_fft).astype(np.float32)
    low = np.zeros(nfr, np.float32)
    rms = np.zeros(nfr, np.float32)
    fps = sr / hop
    lo_bin = max(2, int(150 * n_fft / sr))
    for b in range(0, nfr, 4000):
        idx = (np.arange(b, min(nfr, b + 4000))[:, None] * hop + np.arange(n_fft)[None, :])
        fr = y[idx] * win
        mag = np.abs(np.fft.rfft(fr, axis=1))
        low[b:b + len(fr)] = mag[:, 1:lo_bin].sum(axis=1)
        rms[b:b + len(fr)] = np.sqrt((fr ** 2).mean(axis=1))
    lowd = np.maximum(0, np.diff(np.concatenate([[low[0]], low])))

    def at(arr, t, w=0.06):
        i = int(t * fps)
        a, b = max(0, i - int(w * fps)), min(len(arr), i + int(w * fps) + 1)
        return float(arr[a:b].max()) if b > a else 0.0

    st = np.array([at(lowd, t) + 0.5 * at(rms, t) * lowd.max() / max(1e-6, rms.max()) for t in beats])
    st = st / max(1e-6, np.percentile(st, 95))
    m.strength = [round(float(min(1.0, x)), 3) for x in st]
    # 強拍：4 個相位中，大鼓最重的那一組
    ph = int(np.argmax([st[p::4].sum() for p in range(4)]))
    m.downbeats = [beats[i] for i in range(ph, len(beats), 4)]
    # 每小節能量
    bars = [0.0] + m.downbeats if m.downbeats and m.downbeats[0] > 0.5 else list(m.downbeats)
    bars = [b for b in bars if b < dur - 0.5]
    en = []
    for i, b0 in enumerate(bars):
        b1 = bars[i + 1] if i + 1 < len(bars) else dur
        a, b = int(b0 * fps), max(int(b0 * fps) + 1, int(b1 * fps))
        en.append(float(np.sqrt((rms[a:b] ** 2).mean())) if b > a else 0.0)
    en = np.array(en)
    if en.size:
        # 平滑一點（以 2 小節為單位），再標準化
        k = np.array([0.25, 0.5, 0.25])
        es = np.convolve(np.pad(en, 1, mode="edge"), k, mode="valid")
        lo, hi = np.percentile(es, 5), np.percentile(es, 97)
        es = np.clip((es - lo) / max(1e-6, hi - lo), 0, 1)
    else:
        es = en
    m.bars = [round(b, 3) for b in bars]
    m.energy = [round(float(e), 3) for e in es]
    m.sections = _sections(m.bars, es, dur)
    # 爆點：能量比前兩小節高很多
    drops = []
    for i in range(2, len(es)):
        if es[i] > 0.6 and es[i] - max(es[i - 1], es[i - 2]) > 0.28:
            if not drops or bars[i] - drops[-1] > 8:
                drops.append(round(bars[i], 3))
    m.drops = drops
    return m


def _sections(bars, es, dur):
    if not len(bars):
        return [[0.0, dur, "主歌", 0.5]]
    hi_th = max(0.62, float(np.percentile(es, 65)))
    lo_th = 0.32
    labels = []
    for i, e in enumerate(es):
        labels.append("副歌" if e >= hi_th else ("安靜" if e < lo_th else "主歌"))
    # 開頭安靜的 = 前奏；結尾安靜的 = 尾奏；中間安靜的 = 橋段
    i = 0
    while i < len(labels) and labels[i] == "安靜":
        labels[i] = "前奏"
        i += 1
    j = len(labels) - 1
    while j >= 0 and labels[j] == "安靜":
        labels[j] = "尾奏"
        j -= 1
    labels = ["橋段" if lab == "安靜" else lab for lab in labels]
    # 合併、去掉太短（少於 2 小節）的段落
    segs = []
    for i, lab in enumerate(labels):
        a = bars[i]
        b = bars[i + 1] if i + 1 < len(bars) else dur
        if segs and segs[-1][2] == lab:
            segs[-1][1] = b
            segs[-1][4].append(es[i])
        else:
            segs.append([a, b, lab, 0, [es[i]]])
    if bars[0] > 0.3:
        segs.insert(0, [0.0, bars[0], "前奏", 0, [0.2]])
    out = []
    for s in segs:
        if out and (s[1] - s[0]) < 2 * (60.0 / 100) * 4 * 0.9 and s[2] not in ("前奏", "尾奏"):
            out[-1][1] = s[1]
            out[-1][4] += s[4]
            continue
        out.append(s)
    return [[round(a, 3), round(b, 3), lab, round(float(np.mean(e)), 3)] for a, b, lab, _x, e in out]
