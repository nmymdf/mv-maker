"""配樂產生器（v3.4）：程式即時合成背景音樂，沒有版權問題（自己產生的）。

風格：輕快流行、感人鋼琴、電子卡點、電影史詩、復古 Lo-fi、溫馨木吉他、熱血搖滾、可愛童趣、東方古風…（v3.17 懷舊華爾茲是三拍子）。
做法：和弦進行 + 鼓（大鼓/小鼓/鈸，全部用聲音合成）+ 貝斯 + 鋪底 + 旋律琶音；
有前奏、主歌、副歌、尾奏，長度跟著影片。同一個種子每次產生的都一樣。
"""
from __future__ import annotations

import os
import random

import numpy as np

SR = 44100

STYLES = {
    #  名稱: (bpm, 調, 和弦進行, 鼓型, 音色, 說明)
    "輕快流行": (118, 0, ["I", "V", "vi", "IV"], "pop", "pluck", "明亮、有朝氣，旅行、日常 Vlog"),
    "感人鋼琴": (72, 5, ["I", "vi", "IV", "V"], "none", "piano", "溫柔鋼琴，回憶、家人、婚禮"),
    "電子卡點": (128, 9, ["vi", "IV", "I", "V"], "edm", "saw", "重拍明顯，卡點、速度、派對"),
    "電影史詩": (90, 2, ["vi", "IV", "I", "V"], "epic", "pad", "大氣磅礡，電影開場、旅行大片"),
    "復古 Lo-fi": (82, 7, ["ii", "V", "I", "vi"], "lofi", "epiano", "慵懶放鬆，咖啡、日記、雨天"),
    "溫馨木吉他": (96, 4, ["I", "IV", "vi", "V"], "soft", "guitar", "溫暖輕鬆，生日、寵物、生活"),
    "熱血搖滾": (138, 4, ["vi", "IV", "I", "V"], "rock", "dist", "破音吉他、大鼓重擊，運動、比賽、熱血"),
    "可愛童趣": (112, 0, ["I", "IV", "V", "I"], "bouncy", "bell", "鐘琴叮叮噹噹，孩子、寶寶、萌寵"),
    "東方古風": (76, 2, ["vi", "IV", "V", "I"], "soft", "zheng", "古箏五聲音階，新年、古風、山水旅行"),
    "爵士咖啡": (104, 5, ["ii", "V", "I", "vi"], "jazz", "epiano", "搖擺爵士：電鋼琴七和弦、刷子鼓、行走貝斯，咖啡廳、下午茶、KTV"),
    "夏日海灘": (100, 7, ["I", "V", "vi", "IV"], "tropical", "marimba", "木琴＋反拍節奏，海邊、度假、夏天"),
    "聖誕鈴聲": (126, 0, ["I", "IV", "ii", "V"], "sleigh", "bell", "雪橇鈴一直搖＋鐘琴，聖誕節、冬天、交換禮物"),
    "新春喜氣": (120, 2, ["I", "V", "vi", "IV"], "festive", "zheng", "古箏＋鑼鼓，過年、拜年、團圓、紅包"),
    "新年倒數": (128, 5, ["vi", "IV", "I", "V"], "countdown", "saw", "越來越快的鼓聲衝到副歌、大鈸爆開，跨年倒數、煙火、派對"),
    "浪漫情歌": (76, 3, ["I", "iii", "vi", "IV"], "ballad", "epiano", "電鋼琴慢情歌、彈指聲、溫柔貝斯，情人節、告白、紀念日"),
    "懷舊華爾茲": (138, 7, ["I", "IV", "V", "I"], "waltz", "accordion", "手風琴三拍子圓舞曲（蹦－恰－恰），老照片、爺爺奶奶、懷舊老歌、跳舞"),
    "古典弦樂": (80, 2, ["I", "V", "vi", "iii", "IV", "I", "IV", "V"], "none", "strings",
             "弦樂四重奏：撥弦分解和弦、小提琴拉主旋律（揉弦）、大提琴長音，畫展、藝術、優雅的回憶"),
    "嘻哈節奏": (90, 9, ["vi", "IV", "vi", "V"], "boombap", "epiano",
             "Boom-bap 嘻哈鼓（重大鼓、乾脆小鼓、搖擺的 hi-hat）＋電鋼琴，街舞、滑板、球場、朋友、潮流"),
    "巴薩諾瓦": (122, 2, ["ii", "V", "I", "vi"], "bossa", "guitar",
             "Bossa Nova：尼龍吉他七和弦、鼓邊敲擊的節奏、沙鈴、低音一拍半，野餐、咖啡、午後、度假"),
    "迪斯可派對": (120, 7, ["vi", "ii", "V", "I"], "disco", "epiano",
              "Disco：大鼓每拍、反拍開鈸「嚓」、拍手 2、4 拍、八度跳躍的貝斯，霓虹燈、保齡球、溜冰、派對、跳舞"),
    "日本和風": (88, 0, ["vi", "ii", "IV", "iii"], "taiko", "zheng",
             "琴的都節音階旋律＋太鼓「咚、咚咚」和鼓邊「咔」，日本旅行、神社、溫泉、新幹線、祭典"),
    "藍調搖擺": (100, 4, ["I", "I", "I", "I", "IV", "IV", "I", "I", "V", "IV", "I", "V"], "shuffle", "guitar",
             "Blues Shuffle：十二小節藍調、三連音搖擺節奏（噠—搭噠—搭）、吉他七和弦短刷、Boogie 走路低音、藍調音階主旋律，"
             "老爸、老朋友、喝茶聊天、公路旅行、懷舊酒館"),
    "搖籃曲": (66, 5, ["I", "vi", "IV", "V"], "lullaby", "bell",
            "音樂盒般的鐘琴三拍子分解和弦、輕輕的低音、沒有鼓，寶寶睡覺、滿月、週歲、成長紀錄、溫柔的回憶"),
    "雷鬼假期": (78, 7, ["I", "IV", "I", "V"], "reggae", "organ",
             "Reggae：吉他在 2、4 拍「恰、恰」短刷、風琴反拍、口風琴主旋律、圓圓的低音，主歌 One Drop 鼓（第 3 拍才重擊）、副歌每拍大鼓，海島、度假、悠閒、衝浪"),
}
NAMES = list(STYLES)

_DEG = {"I": (0, "maj"), "ii": (2, "min"), "iii": (4, "min"), "IV": (5, "maj"), "V": (7, "maj"), "vi": (9, "min")}


def _hz(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


def _chord(root_midi, q):
    return [root_midi, root_midi + (4 if q == "maj" else 3), root_midi + 7]


def _env(n, a, d_, s, r):
    """ADSR（秒）"""
    t = np.arange(n, dtype=np.float32) / SR
    total = n / SR
    e = np.ones(n, np.float32) * s
    e[t < a] = t[t < a] / max(a, 1e-4)
    m = (t >= a) & (t < a + d_)
    e[m] = 1 - (1 - s) * (t[m] - a) / max(d_, 1e-4)
    rel = t > total - r
    e[rel] *= np.clip((total - t[rel]) / max(r, 1e-4), 0, 1)
    return e


def _osc(freq, n, kind, rnd):
    t = np.arange(n, dtype=np.float32) / SR
    ph = 2 * np.pi * freq * t + rnd.uniform(0, 6.28)
    if kind == "sine":
        return np.sin(ph)
    if kind == "saw":
        x = (freq * t + rnd.random()) % 1.0
        return (2 * x - 1).astype(np.float32)
    if kind == "square":
        return np.sign(np.sin(ph)).astype(np.float32) * 0.6
    if kind == "tri":
        x = (freq * t) % 1.0
        return (4 * np.abs(x - 0.5) - 1).astype(np.float32)
    return np.sin(ph)


def _lp(x, cutoff):
    a = 1 - np.exp(-2 * np.pi * cutoff / SR)
    y = np.empty_like(x)
    acc = 0.0
    # 一階低通（用 lfilter 等效的向量化：分段累積太慢，這裡用 FFT）
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X = np.fft.rfft(x)
    X *= 1 / np.sqrt(1 + (f / max(20.0, cutoff)) ** 4)
    y = np.fft.irfft(X, len(x)).astype(np.float32)
    return y


def _note(freq, dur, timbre, rnd, vel=1.0):
    n = max(1, int(dur * SR))
    if timbre == "piano":
        x = sum(_osc(freq * h, n, "sine", rnd) * (0.6 / h ** 1.3) for h in (1, 2, 3, 4, 5))
        t = np.arange(n, dtype=np.float32) / SR
        x = x * np.exp(-t * 2.2) * _env(n, 0.004, 0.1, 1.0, 0.08)
    elif timbre == "epiano":
        t = np.arange(n, dtype=np.float32) / SR
        mod = np.sin(2 * np.pi * freq * 2 * t) * 1.2 * np.exp(-t * 3)
        x = np.sin(2 * np.pi * freq * t + mod) * np.exp(-t * 1.6) * _env(n, 0.005, 0.1, 1.0, 0.1)
    elif timbre == "pluck":
        t = np.arange(n, dtype=np.float32) / SR
        x = (_osc(freq, n, "saw", rnd) * 0.5 + _osc(freq * 2, n, "tri", rnd) * 0.3)
        x = _lp(x, 2500) * np.exp(-t * 6) * _env(n, 0.003, 0.05, 1.0, 0.05)
    elif timbre == "guitar":
        t = np.arange(n, dtype=np.float32) / SR
        x = sum(_osc(freq * h, n, "sine", rnd) * (0.5 / h) for h in (1, 2, 3, 4, 6))
        x = x * np.exp(-t * 3.2) * _env(n, 0.002, 0.05, 1.0, 0.06)
    elif timbre == "dist":            # 破音吉他（強力和弦：根音＋五度，過載）
        t = np.arange(n, dtype=np.float32) / SR
        x = (_osc(freq, n, "saw", rnd) + _osc(freq * 1.4983, n, "saw", rnd) * 0.8 + _osc(freq * 0.5, n, "saw", rnd) * 0.6)
        x = np.tanh(_lp(x, 2600) * 3.5) * 0.45 * _env(n, 0.003, 0.08, 0.75, 0.04)
    elif timbre == "bell":            # 鐘琴（FM）
        t = np.arange(n, dtype=np.float32) / SR
        mod = 2.2 * np.exp(-t * 5) * np.sin(2 * np.pi * freq * 3.5 * t)
        x = np.sin(2 * np.pi * freq * t + mod) * np.exp(-t * 3.0) * _env(n, 0.002, 0.05, 1.0, 0.05) * 0.8
    elif timbre == "zheng":           # 古箏（撥弦、起音滑音、尾巴顫音）
        t = np.arange(n, dtype=np.float32) / SR
        f = freq * (1 + 0.012 * np.exp(-t * 25) + 0.004 * np.sin(2 * np.pi * 5.5 * t) * (1 - np.exp(-t * 3)))
        ph = 2 * np.pi * np.cumsum(f) / SR
        x = sum(np.sin(ph * h) * (0.55 / h ** 1.1) * np.exp(-t * (2.6 + h * 0.8)) for h in (1, 2, 3, 4))
        x = x * _env(n, 0.002, 0.03, 1.0, 0.06)
    elif timbre == "marimba":         # 木琴（敲擊、很快衰減、帶 4 倍泛音）
        t = np.arange(n, dtype=np.float32) / SR
        x = (np.sin(2 * np.pi * freq * t) + 0.35 * np.sin(2 * np.pi * freq * 3.93 * t) * np.exp(-t * 18)) \
            * np.exp(-t * 5.5) * _env(n, 0.002, 0.03, 1.0, 0.04) * 0.9
    elif timbre == "accordion":       # 手風琴（兩組簧片微微走音互相拍動、慢慢起音、風箱顫音）
        t = np.arange(n, dtype=np.float32) / SR
        trem = 1 + 0.12 * np.sin(2 * np.pi * 5.2 * t)
        x = (_osc(freq, n, "square", rnd) * 0.5 + _osc(freq * 1.004, n, "saw", rnd) * 0.35
             + _osc(freq * 2.002, n, "square", rnd) * 0.18)
        x = _lp(x, 2200) * trem * _env(n, 0.03, 0.08, 0.85, 0.06) * 0.6
    elif timbre == "strings":         # 弦樂（拉弓：慢慢起音、揉弦、柔和的鋸齒波）
        t = np.arange(n, dtype=np.float32) / SR
        vib = 1 + 0.005 * np.sin(2 * np.pi * 5.4 * t) * np.clip(t / 0.35, 0, 1)
        ph = 2 * np.pi * np.cumsum(freq * vib) / SR
        x = sum(np.sin(ph * h) * (0.5 / h) for h in (1, 2, 3, 4, 5, 6))
        x = _lp(x.astype(np.float32), 3000) * _env(n, min(0.18, dur * 0.3), 0.1, 0.85, min(0.25, dur * 0.3)) * 0.7
    elif timbre == "pizz":            # 撥弦（短、圓、很快消失）
        t = np.arange(n, dtype=np.float32) / SR
        x = (np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(4 * np.pi * freq * t)) * np.exp(-t * 7) * _env(n, 0.002, 0.03, 1.0, 0.03)
    elif timbre == "organ":           # 風琴（幾個整數倍泛音的正弦波＋起音一點點喀聲）
        t = np.arange(n, dtype=np.float32) / SR
        x = sum(np.sin(2 * np.pi * freq * h * t) * a for h, a in ((0.5, 0.35), (1, 0.6), (2, 0.4), (3, 0.22), (4, 0.15)))
        x = x * (1 + 0.06 * np.sin(2 * np.pi * 6.5 * t)) * _env(n, 0.004, 0.04, 0.9, 0.03) * 0.55
        k = min(n, int(0.003 * SR))
        x[:k] += np.linspace(0.25, 0, k, dtype=np.float32)
    elif timbre == "saw":
        x = _osc(freq, n, "saw", rnd) + _osc(freq * 1.005, n, "saw", rnd)
        x = _lp(x * 0.4, 3200) * _env(n, 0.005, 0.1, 0.7, 0.05)
    else:   # pad
        x = sum(_osc(freq * dt, n, "saw", rnd) for dt in (0.995, 1.0, 1.006)) * 0.25
        x = _lp(x, 1400) * _env(n, min(0.6, dur * 0.3), 0.3, 0.8, min(0.6, dur * 0.3))
    return (x * vel).astype(np.float32)


def _kick(n_dur=0.35, punch=1.0):
    n = int(n_dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    f = 50 + 120 * np.exp(-t * 35)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9) * punch
    return x.astype(np.float32)


def _snare(rng, dur=0.22, soft=False):
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    noise = rng.normal(0, 1, n).astype(np.float32)
    noise = noise - _lp(noise, 1500) * 0.8
    body = np.sin(2 * np.pi * 190 * t) * np.exp(-t * 25)
    x = (noise * np.exp(-t * (18 if not soft else 28)) * 0.55 + body * 0.5)
    return (x * (0.5 if soft else 1.0)).astype(np.float32)


def _hat(rng, dur=0.06, open_=False):
    n = int((0.25 if open_ else dur) * SR)
    t = np.arange(n, dtype=np.float32) / SR
    noise = rng.normal(0, 1, n).astype(np.float32)
    noise = noise - _lp(noise, 7000)
    return (noise * np.exp(-t * (12 if open_ else 60)) * 0.25).astype(np.float32)


def _crash(rng, dur=1.6, amp=0.5):
    """大鈸：高頻噪音＋金屬泛音，慢慢消失。"""
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    noise = rng.normal(0, 1, n).astype(np.float32)
    noise = noise - _lp(noise, 5000)
    ring = sum(np.sin(2 * np.pi * f * t) for f in (3150.0, 4720.0, 6380.0)) * 0.15
    return ((noise + ring) * np.exp(-t * 2.6) * amp).astype(np.float32)


def _jingle(rng, amp=0.3):
    """雪橇鈴：幾個高頻金屬泛音一起響。"""
    n = int(0.18 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    x = np.zeros(n, np.float32)
    for _ in range(3):
        f = 2600 + rng.random() * 1500
        x += np.sin(2 * np.pi * f * t) + 0.4 * np.sin(2 * np.pi * f * 2.76 * t)
    return (x * np.exp(-t * 26) * amp / 3).astype(np.float32)


def _gong(dur=1.6, amp=0.5):
    """鑼：低頻、慢慢衰減、頻率稍微往下滑。"""
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    f = 160 * (1 - 0.06 * (1 - np.exp(-t * 3)))
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sin(ph) + 0.6 * np.sin(ph * 2.4) + 0.35 * np.sin(ph * 3.9)
    return (x * np.exp(-t * 2.2) * np.minimum(1, t / 0.01) * amp).astype(np.float32)


def _snap(rng, dur=0.07):
    """彈指：很短的高頻噪音＋一點點共鳴。"""
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    x = rng.standard_normal(n).astype(np.float32)
    x = x - np.concatenate([[0], x[:-1]]) * 0.6
    x = x * np.exp(-t * 70) * 0.5 + np.sin(2 * np.pi * 1800 * t) * np.exp(-t * 90) * 0.25
    return x.astype(np.float32)


def _add(buf, x, at):
    i = int(at * SR)
    if i >= len(buf):
        return
    j = min(len(buf), i + len(x))
    buf[i:j] += x[:j - i]


def generate(style: str, seconds: float, seed: int = 1) -> np.ndarray:
    """回傳 (n, 2) float32 立體聲。"""
    bpm, key, prog, drums, timbre, _ = STYLES.get(style, STYLES["輕快流行"])
    rnd = random.Random(seed)
    rng = np.random.default_rng(seed)
    beat = 60.0 / bpm
    bpb = 3 if drums in ("waltz", "lullaby") else 4      # 每小節幾拍（華爾茲、搖籃曲三拍）
    bar = beat * bpb
    n_bars = max(4, int(round(seconds / bar)))
    total = n_bars * bar + 2.0
    N = int(total * SR)
    L = np.zeros(N, np.float32)          # 鼓 + 貝斯（置中）
    M = np.zeros(N, np.float32)          # 和弦 / 旋律
    root = 48 + key                     # C3 + 調
    # 段落：前奏 2 小節、主歌、副歌（後半首）、尾奏 2 小節
    intro, outro = 2, 2
    chorus_from = intro + max(2, (n_bars - intro - outro) // 2)
    # 主旋律：用五聲音階做一個 2 小節的小動機，副歌重複（有記憶點），每 4 小節變化一次
    scale = [0, 2, 4, 7, 9]
    if drums == "taiko":                    # 日本都節音階（從 vi 起：A Bb D E F），配 vi、ii、IV、iii 和弦
        scale = [9, 10, 14, 16, 17]
    if drums == "shuffle":                  # 藍調：小調五聲（1 b3 4 5 b7）
        scale = [0, 3, 5, 7, 10]
    rhythms = [[0, 1, 1.5, 2, 3], [0, 0.5, 1, 2, 2.5, 3], [0, 1.5, 2, 3, 3.5], [0, 1, 2, 2.5, 3.5]]
    motifs = []
    for _ in range(2):
        rh = rnd.choice(rhythms)
        deg_ = rnd.randint(2, 6)
        notes = []
        for k_, pos in enumerate(rh):
            deg_ = max(0, min(9, deg_ + rnd.choice([-2, -1, -1, 1, 1, 2, 0])))
            if pos < bpb:
                notes.append((pos, deg_))
        motifs.append(notes)
    lead_timbre = {"piano": "piano", "epiano": "epiano", "guitar": "guitar", "saw": "saw", "pad": "piano",
                   "dist": "saw", "bell": "bell", "zheng": "zheng",
                   "marimba": "marimba", "accordion": "accordion", "strings": "strings",
                   "organ": "accordion"}.get(timbre, "pluck")
    for b in range(n_bars):
        t0 = b * bar
        deg = prog[b % len(prog)]
        off, q = _DEG[deg]
        ch = _chord(root + off, q)
        if drums in ("jazz", "bossa"):
            ch = ch + [root + off + (10 if q == "min" or deg == "V" else 11)]      # 七和弦
        if drums == "shuffle":
            ch = ch + [root + off + 10]                                          # 藍調：全部屬七和弦
        sec = "intro" if b < intro else ("outro" if b >= n_bars - outro else ("chorus" if b >= chorus_from else "verse"))
        energy = {"intro": 0.5, "verse": 0.75, "chorus": 1.0, "outro": 0.45}[sec]
        # ---- 和弦鋪底
        if timbre in ("pad", "piano", "epiano", "strings") or sec in ("chorus", "intro"):
            for m in ch:
                M_note = _note(_hz(m + (0 if timbre == "strings" else 12)), bar * 0.98,
                               timbre if timbre in ("piano", "epiano", "strings") else "pad", rnd,
                               (0.11 if timbre == "strings" else 0.16) * energy)
                _add(M, M_note, t0)
        # ---- 分解和弦 / 刷弦（每半拍或每拍）
        step = beat / 2 if bpm < 110 else beat / 4 if drums == "edm" else beat / 2
        k = 0
        tt = 0.0
        pattern = [0, 1, 2, 1, 2, 1, 0, 2]
        if drums == "waltz":                                  # 華爾茲：第 2、3 拍手風琴和弦「恰、恰」
            for i_ in (1, 2):
                if sec == "intro" and i_ == 2 and b == 0:
                    continue
                for m in ch:
                    _add(M, _note(_hz(m + 12), beat * 0.55, timbre, rnd, 0.13 * energy), t0 + i_ * beat)
            tt = bar
        if drums == "reggae":                                 # 雷鬼：2、4 拍吉他短刷「恰」，每拍後半風琴「啵」
            for i_ in (1, 3):
                if sec == "intro" and b == 0 and i_ == 1:
                    continue
                for m in ch:
                    _add(M, _note(_hz(m + 12), beat * 0.2, "guitar", rnd, 0.15 * energy), t0 + i_ * beat)
            if sec != "intro":
                for i_ in range(4):
                    for m in ch[1:]:
                        _add(M, _note(_hz(m), beat * 0.3, "organ", rnd, 0.07 * energy), t0 + (i_ + 0.5) * beat)
            tt = bar
        if drums == "shuffle":                                # 藍調：每拍「噠—搭」三連音搖擺短刷（第 1 拍長一點）
            for i_ in range(4):
                if sec == "intro" and b == 0 and i_ < 2:
                    continue
                for pos_, ln_, g_ in ((0.0, 0.45 if i_ else 0.6, 0.12), (2 / 3, 0.22, 0.09)):
                    for m in ch[1:]:
                        _add(M, _note(_hz(m + 12), beat * ln_, "guitar", rnd, g_ * energy), t0 + (i_ + pos_) * beat)
            tt = bar
        while timbre == "dist" and tt < bar - 1e-6:          # 搖滾：八分音符悶音刷強力和弦
            if sec != "intro" or k % 4 == 0:
                _add(M, _note(_hz(root + off), step * (0.55 if sec != "chorus" else 0.9), "dist", rnd,
                              0.5 * energy * (1.0 if k % 2 == 0 else 0.8)), t0 + tt)
            tt += step
            k += 1
        while tt < bar - 1e-6:
            m = ch[pattern[k % len(pattern)]] + 12 + (12 if (k // 4) % 2 and sec == "chorus" else 0)
            if timbre != "pad" or k % 2 == 0:
                _add(M, _note(_hz(m), step * 1.8, {"pad": "pluck", "strings": "pizz"}.get(timbre, timbre), rnd,
                              0.22 * energy * (1.0 if k % 2 == 0 else 0.75)), t0 + tt)
            tt += step
            k += 1
        # ---- 主旋律（副歌，尾奏不放）
        if sec == "chorus" or (sec == "verse" and timbre in ("piano", "epiano", "guitar") and b % 2 == 1):
            mot = motifs[(b // 2) % 2] if sec == "chorus" else motifs[1]
            shift = 0 if (b // 4) % 2 == 0 else 1
            for pos, dg in mot:
                if drums == "shuffle" and pos % 1 == 0.5:     # 搖擺：後半拍移到三連音的第三個
                    pos = int(pos) + 2 / 3
                octv, idx = divmod(dg + shift, 5)
                m = root + 24 + 12 * octv + scale[idx] + 0
                # 對齊和弦：落在強拍時選最近的和弦音
                if pos in (0, 2):
                    m = min([c_ + 24 + 12 * octv for c_ in ch], key=lambda c_: abs(c_ - m))
                _add(M, _note(_hz(m), beat * 0.9, lead_timbre, rnd, 0.3 * energy), t0 + pos * beat)
        # ---- 貝斯
        if drums == "jazz" and sec != "intro":                # 行走貝斯：一拍一個音（根音、三音、五音、經過音）
            nxt = _DEG[prog[(b + 1) % len(prog)]][0]
            walk = [ch[0], ch[1], ch[2], root + nxt + (1 if rnd.random() < 0.5 else -1)]
            for i_, wm in enumerate(walk):
                tb = np.arange(int(beat * 0.95 * SR), dtype=np.float32) / SR
                bn = (np.sin(2 * np.pi * _hz(wm - 12) * tb) * np.exp(-tb * 4) * 0.5 * energy).astype(np.float32)
                _add(L, bn, t0 + i_ * beat)
        elif drums == "bossa" and sec != "intro":             # 巴薩低音：1 拍根音、2 拍半五音、3 拍根音、4 拍半五音
            for pos, iv in ((0, 0), (1.5, 7), (2, 0), (3.5, 7)):
                tb = np.arange(int(beat * 1.2 * SR), dtype=np.float32) / SR
                bn = (np.sin(2 * np.pi * _hz(root + off - 12 + iv - (12 if iv else 0)) * tb) * np.exp(-tb * 3.2)
                      * 0.45 * energy).astype(np.float32)
                _add(L, bn, t0 + pos * beat)
        elif drums == "disco" and sec != "intro":             # 迪斯可貝斯：八分音符低高八度跳（蹦－蹦－蹦－蹦）
            for k8 in range(8):
                bm = root + off - 12 + (12 if k8 % 2 else 0)
                tb = np.arange(int(beat * 0.45 * SR), dtype=np.float32) / SR
                bn = (np.sin(2 * np.pi * _hz(bm) * tb) * np.exp(-tb * 6) * (0.46 if k8 % 2 == 0 else 0.34) * energy).astype(np.float32)
                _add(L, bn, t0 + k8 * beat / 2)
        elif drums == "shuffle" and sec != "intro":           # Boogie 低音：根、三、五、六、降七、六、五、三，搖擺
            for k8, iv in enumerate((0, 4, 7, 9, 10, 9, 7, 4)):
                pos = k8 // 2 + (2 / 3 if k8 % 2 else 0.0)
                tb = np.arange(int(beat * (0.6 if k8 % 2 == 0 else 0.3) * SR), dtype=np.float32) / SR
                bn = (np.sin(2 * np.pi * _hz(root + off - 12 + iv) * tb) * np.minimum(1, tb / 0.006) * np.exp(-tb * 4)
                      * (0.5 if k8 % 2 == 0 else 0.36) * energy).astype(np.float32)
                _add(L, bn, t0 + pos * beat)
        elif drums == "reggae" and sec != "intro":            # 雷鬼低音：1 拍根音長、2 拍半五音、3 拍半根音高八度、4 拍三音
            for pos, iv, ln in ((0, 0, 1.3), (1.5, 7, 0.5), (2.5, 12, 0.4), (3, 4 if _DEG[deg][1] == "maj" else 3, 0.8)):
                tb = np.arange(int(beat * ln * SR), dtype=np.float32) / SR
                bn = (np.sin(2 * np.pi * _hz(root + off - 12 + iv - 12) * tb) * np.minimum(1, tb / 0.01) * np.exp(-tb * 2.2)
                      * 0.55 * energy).astype(np.float32)
                _add(L, bn, t0 + pos * beat)
        elif drums == "lullaby":                              # 搖籃曲：第 1 拍輕輕的長低音
            if sec != "intro":
                tb = np.arange(int(bar * 0.95 * SR), dtype=np.float32) / SR
                bn = (np.sin(2 * np.pi * _hz(root + off - 12) * tb) * np.minimum(1, tb / 0.05) * np.exp(-tb * 1.6)
                      * 0.28 * energy).astype(np.float32)
                _add(L, bn, t0)
        elif drums == "waltz":                                # 第 1 拍低音「蹦」（根音、五音輪流）
            bm = root + off - 12 + (7 if b % 2 else 0)
            tb = np.arange(int(beat * 0.9 * SR), dtype=np.float32) / SR
            bn = (np.sin(2 * np.pi * _hz(bm) * tb) * np.exp(-tb * 3.5) * 0.5 * energy).astype(np.float32)
            _add(L, bn, t0)
        elif drums == "taiko":                                # 和風：低音只在第 1 拍長長的根音
            if sec != "intro":
                tb = np.arange(int(bar * 0.9 * SR), dtype=np.float32) / SR
                bn = (np.sin(2 * np.pi * _hz(root + off - 12) * tb) * np.exp(-tb * 1.2) * 0.35 * energy).astype(np.float32)
                _add(L, bn, t0)
        elif sec != "intro" or drums in ("edm", "countdown"):
            for i_ in range(4 if drums in ("pop", "edm", "tropical", "sleigh", "festive", "countdown") else 2):
                bt = t0 + i_ * (bar / (4 if drums in ("pop", "edm", "tropical", "sleigh", "festive", "countdown") else 2))
                bn = _note(_hz(root + off - 12), beat * 0.9, "pluck", rnd, 0.0)
                tb = np.arange(len(bn), dtype=np.float32) / SR
                bn = (np.sin(2 * np.pi * _hz(root + off - 12) * tb) * np.exp(-tb * 3) * 0.45 * energy).astype(np.float32)
                _add(L, bn, bt)
        # ---- 新年倒數：副歌前一小節小鼓越打越密＋白噪音往上衝，副歌第一拍大鈸＋重低音
        if drums == "countdown":
            if b == chorus_from - 1:
                hits_ = [0, 1, 2, 3, 3.5] + [2 + k_ * 0.25 for k_ in range(8)] + [3 + k_ * 0.125 for k_ in range(8)]
                for k_, pos in enumerate(sorted(set(hits_))):
                    _add(L, _snare(rng, 0.12) * (0.25 + 0.5 * pos / 4), t0 + pos * beat)
                nr = int(bar * SR)
                tr = np.linspace(0, 1, nr, dtype=np.float32)
                noise = rng.standard_normal(nr).astype(np.float32)
                noise = noise - np.concatenate([[0], noise[:-1]]) * (0.95 - 0.6 * tr)   # 越來越亮
                _add(M, noise * tr ** 2 * 0.12, t0)
            if b == chorus_from or (sec == "chorus" and (b - chorus_from) % 8 == 0):
                _add(L, _crash(rng, 1.6, 0.5), t0)
                _add(L, _kick(0.8, 1.5), t0)
        # ---- 鼓
        if drums in ("none", "lullaby") or (sec == "intro" and drums not in ("edm", "countdown")):
            continue
        for i_ in range(bpb):
            bt = t0 + i_ * beat
            if drums == "waltz":                                # 第 1 拍輕大鼓、2、3 拍刷子沙沙
                if i_ == 0:
                    _add(L, _kick(0.22, 0.45 * energy), bt)
                else:
                    _add(L, _hat(rng, 0.07) * 0.35, bt)
                    if sec == "chorus" and i_ == 2:
                        _add(L, _snare(rng, 0.12, soft=True) * 0.22, bt)
                continue
            if drums == "countdown":
                if sec == "intro":                              # 前奏：只有心跳般的大鼓（每 2 拍）
                    if i_ % 2 == 0:
                        _add(L, _kick(0.3, 0.6), bt)
                    continue
                if b == chorus_from - 1:                        # 衝刺小節：大鼓每拍
                    _add(L, _kick(0.25, 0.8), bt)
                    continue
                _add(L, _kick(0.35, 1.05 * energy), bt)
                _add(L, _hat(rng, open_=sec == "chorus") * 0.8, bt + beat / 2)
                if i_ in (1, 3):
                    _add(L, _snare(rng) * 0.6 * energy, bt)
                continue
            if drums == "edm":
                _add(L, _kick(0.35, 1.0 * energy), bt)
                _add(L, _hat(rng, open_=True) * 0.8, bt + beat / 2)
                if i_ in (1, 3) and sec != "outro":
                    _add(L, _snare(rng) * 0.6, bt)
            elif drums == "disco":                              # 迪斯可：大鼓每拍、反拍開鈸、2、4 拍小鼓＋拍手
                if sec != "intro" or b >= intro - 1:
                    _add(L, _kick(0.3, 0.95 * energy), bt)
                if i_ in (1, 3) and sec != "intro":
                    _add(L, _snare(rng, 0.18) * 0.5 * energy, bt)
                    _add(L, _snap(rng) * 0.45, bt)
                _add(L, _hat(rng, 0.03) * 0.3, bt)
                _add(L, _hat(rng, open_=True) * 0.45 * energy, bt + beat / 2)
            elif drums == "taiko":                              # 太鼓：1、3 拍大「咚」，4 拍後半「咚咚」，2、4 拍鼓邊「咔」
                if i_ in (0, 2) and (sec != "intro" or i_ == 0):
                    _add(L, _kick(0.6, 1.05 * energy), bt)
                if i_ == 3 and sec != "intro":
                    _add(L, _kick(0.35, 0.7 * energy), bt + beat * 0.5)
                    if sec == "chorus":
                        _add(L, _kick(0.3, 0.6 * energy), bt + beat * 0.75)
                if i_ in (1, 3):
                    _add(L, _snare(rng, 0.04, soft=True) * 0.42, bt)
                if sec == "chorus" and i_ == 0 and b % 4 == 0:
                    _add(L, _gong(1.2, 0.25), bt)
            elif drums == "pop":
                if i_ in (0, 2):
                    _add(L, _kick(0.3, 0.9 * energy), bt)
                if i_ in (1, 3):
                    _add(L, _snare(rng) * 0.55 * energy, bt)
                _add(L, _hat(rng) * 0.9, bt)
                _add(L, _hat(rng) * 0.6, bt + beat / 2)
            elif drums == "epic":
                if i_ == 0 or (sec == "chorus" and i_ == 2):
                    _add(L, _kick(0.6, 1.2 * energy), bt)
                if sec == "chorus" and i_ == 3:
                    _add(L, _snare(rng, 0.4) * 0.7, bt)
            elif drums == "lofi":
                swing = beat * 0.08
                if i_ in (0, 2):
                    _add(L, _kick(0.25, 0.7), bt)
                if i_ in (1, 3):
                    _add(L, _snare(rng, soft=True) * 0.6, bt)
                _add(L, _hat(rng) * 0.5, bt + beat / 2 + swing)
            elif drums == "rock":
                if i_ in (0, 2) or (sec == "chorus" and i_ == 2):
                    _add(L, _kick(0.32, 1.1 * energy), bt)
                if sec == "chorus" and i_ == 1:
                    _add(L, _kick(0.25, 0.8 * energy), bt + beat / 2)
                if i_ in (1, 3):
                    _add(L, _snare(rng, 0.28) * 0.75 * energy, bt)
                _add(L, _hat(rng) * 0.5, bt)
                _add(L, _hat(rng) * 0.35, bt + beat / 2)
                if i_ == 0 and sec == "chorus" and b % 4 == 0:
                    _add(L, _hat(rng, open_=True) * 1.6, bt)       # 鈸
            elif drums == "bouncy":
                if i_ in (0, 2):
                    _add(L, _kick(0.22, 0.7), bt)
                if i_ in (1, 3):
                    _add(L, _snare(rng, 0.15, soft=True) * 0.7, bt)
                _add(L, _hat(rng) * 0.45, bt + beat / 2)
                if sec == "chorus":
                    _add(L, _hat(rng, 0.03) * 0.35, bt + beat * 0.75)
            elif drums == "jazz":                               # 搖擺：疊鈸「叮—叮嗒叮」、刷子小鼓 2、4 拍
                sw = beat * 2 / 3
                _add(L, _hat(rng, 0.12) * 0.45, bt)
                if i_ in (1, 3):
                    _add(L, _hat(rng, 0.05) * 0.35, bt + sw)
                    _add(L, _snare(rng, 0.18, soft=True) * 0.4, bt)
                if i_ == 0:
                    _add(L, _kick(0.2, 0.35), bt)
            elif drums == "shuffle":                            # 搖擺鼓：大鼓 1、3 拍、小鼓 2、4 拍，hi-hat 三連音「噠—搭」
                sw = beat * 2 / 3
                _add(L, _hat(rng, 0.06) * 0.5, bt)
                _add(L, _hat(rng, 0.04) * 0.32, bt + sw)
                if i_ in (0, 2):
                    _add(L, _kick(0.28, 0.85 * energy), bt)
                    if sec == "chorus" and i_ == 2:
                        _add(L, _kick(0.2, 0.5 * energy), bt + sw)
                else:
                    _add(L, _snare(rng, 0.16) * 0.55 * energy, bt)
            elif drums == "tropical":                           # 海灘：大鼓每拍、反拍沙鈴、3 拍＋鼓邊
                _add(L, _kick(0.22, 0.7 * energy), bt)
                _add(L, _hat(rng, 0.05) * 0.7, bt + beat / 2)
                if i_ == 2:
                    _add(L, _snare(rng, 0.12, soft=True) * 0.5, bt)
                if sec == "chorus" and i_ % 2 == 1:
                    _add(L, _hat(rng, 0.03) * 0.4, bt + beat * 0.75)
            elif drums == "sleigh":                             # 聖誕：流行鼓＋雪橇鈴每半拍
                if i_ in (0, 2):
                    _add(L, _kick(0.28, 0.8 * energy), bt)
                if i_ in (1, 3):
                    _add(L, _snare(rng, 0.18) * 0.45 * energy, bt)
                _add(L, _jingle(rng, 0.32), bt)
                _add(L, _jingle(rng, 0.2), bt + beat / 2)
            elif drums == "festive":                            # 新春：大鼓、小鼓、木魚般的短敲，副歌每 4 小節一聲鑼
                if i_ in (0, 2) or (sec == "chorus" and i_ == 3):
                    _add(L, _kick(0.3, 0.95 * energy), bt)
                if i_ in (1, 3):
                    _add(L, _snare(rng, 0.2) * 0.55 * energy, bt)
                _add(L, _hat(rng, 0.03) * 0.8, bt + beat / 2)
                if i_ == 0 and sec == "chorus" and b % 4 == 0:
                    _add(L, _gong(1.6, 0.45), bt)
            elif drums == "ballad":                             # 慢情歌：大鼓 1、2.5 拍，2、4 拍彈指，副歌加輕輕的小鼓
                if i_ == 0 or (i_ == 2 and sec == "chorus"):
                    _add(L, _kick(0.3, 0.6 * energy), bt)
                if i_ == 1:
                    _add(L, _kick(0.22, 0.4 * energy), bt + beat / 2)
                if i_ in (1, 3):
                    _add(L, _snap(rng) * 0.55, bt)
                    if sec == "chorus":
                        _add(L, _snare(rng, 0.2, soft=True) * 0.3, bt)
                _add(L, _hat(rng, 0.04) * 0.25, bt + beat / 2)
            elif drums == "boombap":                            # 嘻哈：大鼓 1、2 拍後半、3 拍後四分之一；小鼓 2、4 拍；搖擺 hi-hat
                sw = beat * 0.58
                if i_ == 0:
                    _add(L, _kick(0.38, 1.15 * energy), bt)
                if i_ == 1:
                    _add(L, _kick(0.3, 0.8 * energy), bt + beat / 2)
                if i_ == 2:
                    _add(L, _kick(0.3, 0.9 * energy), bt + beat * 0.75 if sec == "chorus" else bt)
                if i_ in (1, 3):
                    _add(L, _snare(rng, 0.2) * 0.8 * energy, bt)
                _add(L, _hat(rng, 0.04) * 0.55, bt)
                _add(L, _hat(rng, 0.03) * 0.35, bt + sw)
                if i_ == 3 and b % 2 == 1:
                    _add(L, _hat(rng, open_=True) * 0.5, bt + sw)
            elif drums == "reggae":                             # 雷鬼：主歌 One Drop（第 3 拍大鼓＋鼓邊），副歌每拍大鼓；hi-hat 八分音符稍微搖擺
                if i_ == 2 or sec == "chorus":
                    _add(L, _kick(0.3, (0.95 if i_ == 2 else 0.7) * energy), bt)
                if i_ == 2:
                    _add(L, _snare(rng, 0.06, soft=True) * 0.5, bt)
                _add(L, _hat(rng, 0.04) * 0.35, bt)
                _add(L, _hat(rng, 0.03) * 0.25, bt + beat * 0.58)
                if sec == "chorus" and i_ == 3 and b % 4 == 3:
                    _add(L, _snare(rng, 0.12) * 0.4, bt + beat / 2)
            elif drums == "bossa":                              # 巴薩：鼓邊打兩小節一組的節奏、沙鈴每半拍、大鼓輕輕跟著低音
                clave = (0, 1.5, 3) if b % 2 == 0 else (1, 2.5)
                for cp in clave:
                    if i_ <= cp < i_ + 1:
                        _add(L, _snare(rng, 0.05, soft=True) * 0.38, t0 + cp * beat)
                _add(L, _hat(rng, 0.03) * 0.32, bt)
                _add(L, _hat(rng, 0.03) * 0.22, bt + beat / 2)
                if i_ in (0, 2):
                    _add(L, _kick(0.2, 0.4 * energy), bt)
            elif drums == "soft":
                if i_ == 0:
                    _add(L, _kick(0.25, 0.55), bt)
                if i_ == 2:
                    _add(L, _snare(rng, soft=True) * 0.45, bt)
                _add(L, _hat(rng) * 0.35, bt + beat / 2)
    # ---- 混音：旋律稍微左右分開、加一點殘響
    rev = np.zeros_like(M)
    for dly, g in ((0.031, 0.35), (0.047, 0.28), (0.071, 0.2), (0.113, 0.14)):
        d = int(dly * SR)
        rev[d:] += M[:-d] * g
    left = L + M * 0.9 + rev * 0.8
    right = L + M * 0.8 + np.roll(rev, int(0.013 * SR)) * 0.8
    st = np.stack([left, right], 1)
    # 頭尾淡入淡出、音量標準化
    fade = int(min(2.0, total / 6) * SR)
    st[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)[:, None]
    st[:int(0.02 * SR)] *= np.linspace(0, 1, int(0.02 * SR), dtype=np.float32)[:, None]
    peak = float(np.abs(st).max()) or 1.0
    st = np.tanh(st / peak * 1.3) * 0.85
    return st[:int(min(total, seconds + 2.0) * SR)].astype(np.float32)


def write(style: str, seconds: float, out_path: str, seed: int = 1) -> str:
    import wave
    st = generate(style, seconds, seed)
    data = (np.clip(st, -1, 1) * 32767).astype("<i2")
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with wave.open(out_path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())
    return out_path
