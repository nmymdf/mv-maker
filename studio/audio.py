"""混音：把所有軌道的聲音組成 ffmpeg 濾鏡圖。預覽、輸出影片、輸出音樂都用這個。"""
from __future__ import annotations

import os
import subprocess

import numpy as np

from mvmaker.media import tool, run, popen, probe
from . import proxy
from .model import Clip, Project

SR = 48000

# v5.2：等化器（Filmora「音訊等化器」）：名字 → ffmpeg 濾鏡
EQS = {
    "無": "",
    "人聲清晰": "highpass=f=90,equalizer=f=250:t=q:w=1.2:g=-3,equalizer=f=3200:t=q:w=1.0:g=4",
    "低音加強": "bass=g=6:f=100",
    "高音明亮": "treble=g=5:f=6000",
    "溫暖厚實": "bass=g=3:f=150,treble=g=-2:f=6000",
    "去掉低頻嗡嗡聲": "highpass=f=120",
    "去掉高頻嘶嘶聲": "lowpass=f=9000",
    "收音機": "highpass=f=300,lowpass=f=4500",
    "演唱會現場": "aecho=0.8:0.7:40|70:0.22|0.15,bass=g=2",
    "音量平衡（壓縮）": "acompressor=threshold=-20dB:ratio=3:attack=10:release=200:makeup=2",
}

VOICES = {
    "原聲": "",
    "男聲": "pitch:-4",
    "女聲": "pitch:4",
    "小孩": "pitch:7",
    "老人": "pitch:-2|vibrato=f=5:d=0.25",
    "怪獸": "pitch:-8",
    "外星人": "pitch:3|vibrato=f=9:d=0.6",
    "機器人": "afftfilt=real='hypot(re,im)*sin(0)':imag='hypot(re,im)*cos(0)':win_size=512:overlap=0.75",
    "回音": "aecho=0.8:0.88:60:0.4",
    "山谷回音": "aecho=0.8:0.9:500|1000:0.3|0.25",
    "大廳": "aecho=0.8:0.7:40|80|120:0.3|0.2|0.12",
    "電話": "highpass=f=300,lowpass=f=3400",
    "收音機": "highpass=f=500,lowpass=f=3000,acompressor=threshold=0.1:ratio=6",
    "合唱": "chorus=0.5:0.9:50|60:0.4|0.32:0.25|0.4:2|2.3",
    "水底": "lowpass=f=600,aecho=0.8:0.6:30:0.3",
    "卡拉OK去人聲": "pan=stereo|c0=c0-c1|c1=c1-c0",
    "人聲清晰": "highpass=f=90,equalizer=f=3000:t=q:w=1:g=4,equalizer=f=250:t=q:w=1:g=-3",
    "低音加強": "bass=g=8:f=110",
    "高音明亮": "treble=g=5:f=6000",
    "音樂廳": "aecho=0.8:0.85:60|120|180:0.25|0.18|0.12,bass=g=2",
    "立體環繞": "extrastereo=m=2.0",
}


def atempo_chain(f: float) -> list[str]:
    out = []
    f = max(0.05, min(100.0, f))
    while f > 2.0:
        out.append("atempo=2.0")
        f /= 2.0
    while f < 0.5:
        out.append("atempo=0.5")
        f /= 0.5
    if abs(f - 1.0) > 1e-3:
        out.append(f"atempo={f:.5f}")
    return out


def audible_clips(p: Project) -> list[Clip]:
    solo = {t.id for t in p.tracks if t.solo}
    out = []
    for c in p.clips:
        if not c.has_audio() or c.mute or c.volume <= 0.001 or c.freeze:
            continue
        tr = p.track(c.track)
        if tr is None or tr.muted or (solo and tr.id not in solo):
            continue
        if c.kind == "video" and not probe(c.path)["has_audio"]:
            continue
        out.append(c)
    return out


def _rnnoise_model() -> str:
    try:
        from .ai_local import data_file
        p = data_file("sh.rnnn")
    except Exception:
        return ""
    if not p:
        return ""
    return p.replace("\\", "/").replace(":", "\\:")


def envelope_value(points, t: float) -> float:
    pts = sorted(points)
    if not pts:
        return 1.0
    if t <= pts[0][0]:
        return pts[0][1]
    for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
        if t <= t1:
            k = (t - t0) / max(1e-6, t1 - t0)
            return v0 + (v1 - v0) * k
    return pts[-1][1]


def envelope_expr(points, dur: float) -> str:
    """音量線 → ffmpeg 的 volume 運算式（逐段直線）。"""
    pts = sorted((max(0.0, min(dur, a)), max(0.0, min(4.0, b))) for a, b in points)
    if not pts:
        return "1"
    expr = f"{pts[-1][1]:.4f}"
    for (t0, v0), (t1, v1) in reversed(list(zip(pts, pts[1:]))):
        if t1 - t0 < 1e-4:
            continue
        seg = f"({v0:.4f}+({v1 - v0:.4f})*(t-{t0:.4f})/{t1 - t0:.4f})"
        expr = f"if(lt(t,{t1:.4f}),{seg},{expr})"
    expr = f"if(lt(t,{pts[0][0]:.4f}),{pts[0][1]:.4f},{expr})"
    return expr


DECLICK = 0.012       # 剪在聲音中間的接點自動加這麼短的淡入淡出（聽不出來，但不會「啪」一聲）


def _joined(a: Clip, b: Clip) -> bool:
    """a 的結尾和 b 的開頭是不是同一段聲音連續切開（同軌、同檔、時間和來源都接得上）→ 這裡不用去爆音。"""
    if a.track != b.track or a.path != b.path or a.reverse or b.reverse:
        return False
    if abs(a.speed - 1) > 1e-3 or abs(b.speed - 1) > 1e-3 or a.speed_curve or b.speed_curve:
        return False
    if abs(a.start + a.dur - b.start) > 0.02:
        return False
    return abs(a.src_in + a.src_span() - b.src_in) < 0.03


def declick_edges(clips: list[Clip]) -> dict:
    """每個片段 → (頭要不要淡入, 尾要不要淡出)。頭：從來源中間開始（src_in>0.02）才加；尾：都加
    （聲音結尾本來就很小聲，加了也聽不出來）；和前一段／後一段連續切開的接點不加；片段太短或自己有淡入淡出也不加。
    環境變數 AV_NODECLICK=1 可關掉比較。"""
    if os.environ.get("AV_NODECLICK"):
        return {}
    out = {}
    groups: dict = {}
    for c in clips:                                          # 只有同軌、同檔案的才可能接得上（大專案不會變慢）
        groups.setdefault((c.track, c.path), []).append(c)
    for c in clips:
        if c.dur < 0.12:
            continue
        head = c.fade_in <= 0.01 and (c.src_in > 0.02 or c.reverse)
        tail = c.fade_out <= 0.01
        for o in groups.get((c.track, c.path), ()):
            if o is c:
                continue
            if head and _joined(o, c):
                head = False
            if tail and _joined(c, o):
                tail = False
        if head or tail:
            out[c.id] = (head, tail)
    return out


def _clip_chain(c: Clip, track_vol: float, declick: tuple = (False, False)) -> tuple[list[str], list[str]]:
    """回傳 (輸入參數, 濾鏡清單)。declick = (頭, 尾) 要不要加極短淡入淡出去爆音。"""
    span = c.src_span()
    src = c.path
    if c.reverse:
        rp = proxy.existing(proxy.reverse_key(c))
        if rp:
            args = ["-i", rp]
        else:
            args = ["-ss", f"{c.src_in:.3f}", "-t", f"{span + 0.2:.3f}", "-i", src]
    else:
        args = ["-ss", f"{c.src_in:.3f}", "-t", f"{span + 0.2:.3f}", "-i", src]
    f = [f"aresample={SR}", "aformat=sample_fmts=fltp:channel_layouts=stereo"]
    if c.reverse and not proxy.existing(proxy.reverse_key(c)):
        f.append("areverse")
    tempo = c.speed
    if c.speed_curve:
        # 速度曲線：聲音用平均速度（長度剛好對齊）
        tempo = max(0.1, span / max(0.05, c.dur))
    pitch = c.pitch
    voice = VOICES.get(c.voice, "")
    extra = []
    for part in voice.split("|") if voice else []:
        if part.startswith("pitch:"):
            pitch += float(part[6:])
        elif part:
            extra.append(part)
    if abs(pitch) > 0.01:
        r = 2 ** (pitch / 12)
        f += [f"asetrate={int(SR * r)}", f"aresample={SR}"]
        tempo /= r
    f += atempo_chain(tempo)
    if c.denoise_ai:
        rn = _rnnoise_model()
        if rn:
            f.append(f"arnndn=m='{rn}'")
        else:
            f.append("afftdn=nf=-30")
    elif c.denoise:
        f.append("afftdn=nf=-25")
    f += extra
    eq = EQS.get(getattr(c, "eq", "無"), "")
    if eq:
        f += eq.split(",")
    f.append(f"atrim=0:{c.dur:.3f}")
    f.append("asetpts=PTS-STARTPTS")
    vol = c.volume * track_vol
    if abs(vol - 1) > 1e-3:
        f.append(f"volume={vol:.3f}")
    if c.vol_points:
        f.append(f"volume='{envelope_expr(c.vol_points, c.dur)}':eval=frame")
    if c.fade_in > 0.01:
        f.append(f"afade=t=in:st=0:d={min(c.fade_in, c.dur):.3f}")
    if c.fade_out > 0.01:
        fo = min(c.fade_out, c.dur)
        f.append(f"afade=t=out:st={max(0, c.dur - fo):.3f}:d={fo:.3f}")
    if declick[0]:
        f.append(f"afade=t=in:st=0:d={DECLICK:.3f}:curve=hsin")
    if declick[1]:
        f.append(f"afade=t=out:st={max(0, c.dur - DECLICK):.3f}:d={DECLICK:.3f}:curve=hsin")
    ms = int(round(c.start * 1000))
    if ms > 0:
        f.append(f"adelay={ms}:all=1")
    return args, f


def pan_filter(pan: float) -> str:
    """左右平衡：偏左＝右邊變小聲（另一邊不變大，不會破音）。"""
    if abs(pan) < 0.005:
        return ""
    return f"pan=stereo|c0={min(1.0, 1.0 - pan):.3f}*c0|c1={min(1.0, 1.0 + pan):.3f}*c1"


def build_graph(p: Project, first_input: int, total: float | None = None,
                start: float = 0.0, end: float | None = None) -> tuple[list[str], str, str]:
    """回傳 (輸入參數, filter_complex, 輸出標籤)。start/end 只輸出一段。"""
    total = total if total is not None else p.duration()
    clips = audible_clips(p)
    inputs: list[str] = []
    filters: list[str] = []
    main, duck = [], []
    idx = first_input
    dk = declick_edges(clips)
    for c in clips:
        tr = p.track(c.track)
        a, f = _clip_chain(c, tr.volume if tr else 1.0, dk.get(c.id, (False, False)))
        pf = pan_filter(tr.pan if tr else 0.0)
        if pf:
            f.append(pf)
        inputs += a
        lab = f"c{idx}"
        filters.append(f"[{idx}:a]" + ",".join(f) + f"[{lab}]")
        (duck if tr and tr.duck else main).append(lab)
        idx += 1

    def mix(labels, out):
        if len(labels) == 1:
            filters.append(f"[{labels[0]}]anull[{out}]")
        else:
            filters.append("".join(f"[{l}]" for l in labels) +
                           f"amix=inputs={len(labels)}:normalize=0:duration=longest:dropout_transition=0[{out}]")

    if not clips:
        filters.append(f"anullsrc=r={SR}:cl=stereo,atrim=0:{max(0.1, total):.3f}[mixed]")
    elif duck and main:
        mix(main, "mainbus")
        mix(duck, "duckbus")
        filters.append("[mainbus]asplit=2[mainA][mainSC]")
        filters.append("[duckbus][mainSC]sidechaincompress=threshold=0.015:ratio=12:attack=20:release=500:makeup=1[ducked]")
        filters.append("[mainA][ducked]amix=inputs=2:normalize=0:duration=longest[mixed]")
    else:
        mix(main or duck, "mixed")
    end = end if end is not None else total
    filters.append(f"[mixed]apad,atrim={start:.3f}:{end:.3f},asetpts=PTS-STARTPTS,"
                   + (pan_filter(p.master_pan) + "," if pan_filter(p.master_pan) else "")
                   + f"volume={p.master_volume:.3f}" + (",alimiter=limit=0.97:level=false" if p.limiter else "") + "[aout]")
    return inputs, ";".join(filters), "aout"


def render_audio(p: Project, out_path: str, codec_args: list[str] | None = None, start=0.0, end=None,
                 cancelled=lambda: False) -> str:
    total = p.duration()
    inputs, fc, lab = build_graph(p, 0, total, start, end)
    if not inputs:
        inputs = []
    cmd = [tool("ffmpeg"), "-y", "-v", "error", "-nostdin"] + inputs + ["-filter_complex", fc, "-map", f"[{lab}]"]
    cmd += codec_args or ["-c:a", "pcm_s16le"]
    cmd.append(out_path)
    proc = popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    while proc.poll() is None:
        if cancelled():
            proc.kill()
            proc.wait()
            raise RuntimeError("已取消")
        try:
            proc.wait(timeout=0.3)
        except subprocess.TimeoutExpired:
            pass
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.read().decode("utf-8", "ignore")[-600:])
    return out_path


AUDIO_FORMATS = {
    "MP3": (".mp3", ["-c:a", "libmp3lame", "-b:a", "256k"]),
    "WAV（無損）": (".wav", ["-c:a", "pcm_s16le"]),
    "M4A（AAC）": (".m4a", ["-c:a", "aac", "-b:a", "256k"]),
    "FLAC（無損壓縮）": (".flac", ["-c:a", "flac"]),
    "OGG": (".ogg", ["-c:a", "libvorbis", "-q:a", "6"]),
}


# ---------------------------------------------------------------- 波形
_PEAKS: dict = {}
PEAK_RATE = 100      # 每秒幾個點


def peaks(path: str) -> np.ndarray:
    """整個檔案的音量包絡（每秒 100 點，0~1）。"""
    try:
        key = (path, os.path.getmtime(path))
    except OSError:
        return np.zeros(1, np.float32)
    if key in _PEAKS:
        return _PEAKS[key]
    cp = proxy.key_path(("peaks",) + key, ".npy")
    if os.path.exists(cp):
        try:
            arr = np.load(cp)
            _PEAKS[key] = arr
            return arr
        except Exception:
            pass
    sr = 4000
    r = run([tool("ffmpeg"), "-v", "error", "-nostdin", "-i", path, "-vn", "-ac", "1", "-ar", str(sr),
             "-f", "f32le", "-"], capture_output=True)
    data = np.frombuffer(r.stdout, np.float32)
    step = sr // PEAK_RATE
    n = len(data) // step
    if n == 0:
        arr = np.zeros(1, np.float32)
    else:
        arr = np.abs(data[:n * step]).reshape(n, step).max(axis=1)
        top = np.percentile(arr, 99.5) if n > 10 else arr.max()
        arr = np.clip(arr / max(1e-4, top), 0, 1).astype(np.float32)
    _PEAKS[key] = arr
    try:
        np.save(cp, arr)
    except OSError:
        pass
    return arr


def load_pcm(path: str, sr: int = 22050, mono: bool = True, start=0.0, dur=None) -> np.ndarray:
    args = [tool("ffmpeg"), "-v", "error", "-nostdin"]
    if start:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", path]
    if dur:
        args += ["-t", f"{dur:.3f}"]
    args += ["-vn", "-ac", "1" if mono else "2", "-ar", str(sr), "-f", "f32le", "-"]
    r = run(args, capture_output=True)
    a = np.frombuffer(r.stdout, np.float32)
    return a if mono else a.reshape(-1, 2)


_LOUD_CACHE: dict = {}


def loudness_db(path: str, start: float = 0.0, dur: float | None = None) -> float | None:
    """一段聲音「聽起來多大聲」（dB）：每 0.4 秒算一次 RMS，去掉安靜的部分，取比較大聲那 60% 的平均能量。
    沒聲音（或讀不到）回傳 None。最多讀 60 秒（取中間）。"""
    if dur is not None and dur > 60:
        start, dur = start + (dur - 60) / 2, 60.0
    key = (path, round(start, 2), round(dur or -1, 2))
    if key in _LOUD_CACHE:
        return _LOUD_CACHE[key]
    try:
        a = load_pcm(path, 16000, True, start, dur if dur else 60)
    except Exception:
        a = np.zeros(0, np.float32)
    out = None
    w = 6400
    if a.size >= w:
        k = a.size // w
        rms = np.sqrt(np.mean(a[:k * w].reshape(k, w).astype(np.float64) ** 2, axis=1) + 1e-12)
        db = 20 * np.log10(rms)
        db = db[db > -50]
        if db.size:
            db = np.sort(db)[int(db.size * 0.4):]
            out = float(10 * np.log10(np.mean(10 ** (db / 10))))
    if len(_LOUD_CACHE) > 200:
        _LOUD_CACHE.clear()
    _LOUD_CACHE[key] = out
    return out
