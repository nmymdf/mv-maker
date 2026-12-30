"""裝在電腦裡的 AI（免費、不用連網；模型第一次使用時自動下載）。

- 人聲 / 伴奏分離：UVR MDX-Net（onnx）
- 人像去背：U2-Net（onnx）
- 語音辨識、自動字幕、歌詞對時間：Whisper（faster-whisper）
- 節拍偵測、自動調色、人臉追蹤裁切、靜音偵測、場景切換：numpy / OpenCV / ffmpeg
- 文字轉語音：Edge 線上語音（需要網路），沒網路時用 Windows 內建語音
"""
from __future__ import annotations

from .proxy import imwrite_u as _imwrite_u

import difflib
import math
import os
import threading
import re
import subprocess
import sys
import tempfile
import urllib.request

import cv2
import numpy as np

from mvmaker.media import tool, run, popen, probe
from . import proxy
from .audio import load_pcm

MODELS = {
    "mdx": ("https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/UVR-MDX-NET-Inst_HQ_3.onnx",
            "UVR-MDX-NET-Inst_HQ_3.onnx", 66_000_000),
    "u2netp": ("https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx", "u2netp.onnx", 4_500_000),
    "rvm": ("https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.onnx",
            "rvm_mobilenetv3_fp32.onnx", 14_000_000),
    "midas": ("https://github.com/isl-org/MiDaS/releases/download/v2_1/model-small.onnx", "midas_v21_small.onnx",
              66_000_000),
    "clip": ("https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main/onnx/vision_model_quantized.onnx",
             "clip_b32_vision_q.onnx", 89_000_000),            # v5.9 AI 智慧濾鏡：看懂照片內容
    "u2net_human": ("https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net_human_seg.onnx",
                    "u2net_human_seg.onnx", 170_000_000),
}


def models_dir() -> str:
    d = os.path.join(os.path.dirname(proxy.cache_dir()), "models")
    os.makedirs(d, exist_ok=True)
    return d


def data_file(name: str) -> str:
    """App 附帶的 data 資料夾裡的檔案。"""
    from mvmaker.media import _app_dir
    for d in (os.path.join(_app_dir(), "data"), os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")):
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
    return ""


def has_model(name: str) -> bool:
    url, fn, approx = MODELS[name]
    for d in (os.environ.get("AV_MODELS", ""), models_dir()):
        p = os.path.join(d, fn) if d else ""
        if p and os.path.exists(p) and os.path.getsize(p) > approx * 0.5:
            return True
    return False


def model_path(name: str, progress=None) -> str:
    url, fn, approx = MODELS[name]
    # 打包時附帶的模型（或測試用）
    for d in (os.environ.get("AV_MODELS", ""), models_dir()):
        p = os.path.join(d, fn) if d else ""
        if p and os.path.exists(p) and os.path.getsize(p) > approx * 0.5:
            return p
    out = os.path.join(models_dir(), fn)
    tmp = out + ".part"
    from . import netgate
    netgate.check("model")
    req = urllib.request.Request(url, headers={"User-Agent": "AVStudio"})
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or approx)
        got = 0
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
            got += len(b)
            if progress:
                progress(min(0.99, got / total))
    os.replace(tmp, out)
    return out


LAST_DEVICE = {"onnx": "CPU", "whisper": "CPU"}


class _Session:
    """ONNX 推論：先用顯示卡（DirectML），執行時出錯就換成 CPU 再算一次。"""

    def __init__(self, path):
        from . import gpu
        self.path = path
        self._lock = threading.Lock()          # 顯示卡（DirectML）的模型不能兩個執行緒同時跑
        self.sess, self.device = gpu.ort_session(path)
        LAST_DEVICE["onnx"] = self.device

    def get_inputs(self):
        return self.sess.get_inputs()

    def get_providers(self):
        return self.sess.get_providers()

    def run(self, outs, feed):
        with self._lock:
            return self._run(outs, feed)

    def _run(self, outs, feed):
        try:
            return self.sess.run(outs, feed)
        except Exception as ex:
            if self.device == "CPU":
                raise
            from . import gpu
            gpu.mark_dml_failed(str(ex))
            self.sess, self.device = gpu.ort_session(self.path)
            LAST_DEVICE["onnx"] = self.device
            return self.sess.run(outs, feed)


def _ort_session(path):
    return _Session(path)


def device_note() -> str:
    return LAST_DEVICE["onnx"]


# ================================================================ 人聲 / 伴奏分離
class _MDX:
    n_fft, hop, dim_f, dim_t = 6144, 1024, 3072, 256
    compensate = 1.022

    def __init__(self, path):
        self.sess = _ort_session(path)
        self.win = np.hanning(self.n_fft + 1)[:-1].astype(np.float32)   # periodic hann
        self.chunk = self.hop * (self.dim_t - 1)

    def _stft(self, x):       # x: (2, chunk)
        pad = self.n_fft // 2
        xp = np.pad(x, ((0, 0), (pad, pad)), mode="reflect")
        idx = np.arange(self.dim_t)[:, None] * self.hop + np.arange(self.n_fft)[None, :]
        frames = xp[:, idx] * self.win          # (2, T, n_fft)
        spec = np.fft.rfft(frames, axis=2)      # (2, T, F)
        spec = spec.transpose(0, 2, 1)[:, :self.dim_f, :]   # (2, F, T)
        out = np.empty((1, 4, self.dim_f, self.dim_t), np.float32)
        out[0, 0], out[0, 1] = spec[0].real, spec[0].imag
        out[0, 2], out[0, 3] = spec[1].real, spec[1].imag
        return out

    def _istft(self, s):      # s: (4, F, T)
        F = self.n_fft // 2 + 1
        spec = np.zeros((2, F, self.dim_t), np.complex64)
        spec[0, :self.dim_f] = s[0] + 1j * s[1]
        spec[1, :self.dim_f] = s[2] + 1j * s[3]
        frames = np.fft.irfft(spec.transpose(0, 2, 1), n=self.n_fft, axis=2) * self.win   # (2,T,n_fft)
        L = self.n_fft + self.hop * (self.dim_t - 1)
        y = np.zeros((2, L), np.float32)
        wsum = np.zeros(L, np.float32)
        for t in range(self.dim_t):
            y[:, t * self.hop:t * self.hop + self.n_fft] += frames[:, t]
            wsum[t * self.hop:t * self.hop + self.n_fft] += self.win ** 2
        y /= np.maximum(wsum, 1e-8)
        pad = self.n_fft // 2
        return y[:, pad:pad + self.chunk]

    def separate(self, mix: np.ndarray, progress=None, cancelled=lambda: False) -> np.ndarray:
        """mix: (2, N) 44.1kHz → 回傳伴奏 (2, N)"""
        trim = self.n_fft // 2
        gen = self.chunk - 2 * trim
        n = mix.shape[1]
        pad = gen - n % gen
        mp_ = np.concatenate([np.zeros((2, trim), np.float32), mix, np.zeros((2, pad + trim), np.float32)], axis=1)
        out = []
        steps = list(range(0, n + pad, gen))
        for k, i in enumerate(steps):
            if cancelled():
                raise RuntimeError("已取消")
            w = mp_[:, i:i + self.chunk]
            spec = self._stft(w)
            res = self.sess.run(None, {"input": spec})[0][0]
            wav = self._istft(res)
            out.append(wav[:, trim:-trim])
            if progress:
                progress((k + 1) / len(steps))
        inst = np.concatenate(out, axis=1)[:, :n] * self.compensate
        return inst


def separate_vocals(path: str, progress=None, cancelled=lambda: False, log=None) -> tuple[str, str]:
    """回傳 (人聲檔, 伴奏檔)。結果會暫存，同一首歌第二次很快。"""
    key = ("sep", path, os.path.getmtime(path))
    voc = proxy.key_path(key + ("voc",), ".wav")
    ins = proxy.key_path(key + ("ins",), ".wav")
    if os.path.exists(voc) and os.path.exists(ins):
        return voc, ins
    if log:
        log("準備人聲分離模型…")
    mpath = model_path("mdx", (lambda f: progress(f * 0.1)) if progress else None)
    model = _MDX(mpath)
    mix = load_pcm(path, 44100, mono=False).T.copy()      # (2, N)
    if mix.size == 0:
        raise RuntimeError("讀不到聲音")
    peak = max(1e-4, float(np.abs(mix).max()))
    mixn = mix / peak
    if log:
        log("正在分離人聲與伴奏…")
    inst = model.separate(mixn, (lambda f: progress(0.1 + f * 0.88)) if progress else None, cancelled) * peak
    vocals = mix - inst
    _write_wav(ins, inst.T)
    _write_wav(voc, vocals.T)
    if progress:
        progress(1.0)
    return voc, ins


def _write_wav(path, data, sr=44100):
    data = np.clip(data, -1, 1)
    pcm = (data * 32767).astype("<i2")
    import wave
    with wave.open(path, "wb") as w:
        w.setnchannels(pcm.shape[1] if pcm.ndim == 2 else 1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


# ================================================================ 人像去背
class PersonSegmenter:
    def __init__(self):
        self.sess = _ort_session(model_path("u2netp"))
        self.inp = self.sess.get_inputs()[0].name
        self.mean = np.array([0.485, 0.456, 0.406], np.float32)
        self.std = np.array([0.229, 0.224, 0.225], np.float32)

    def mask(self, rgb: np.ndarray) -> np.ndarray:
        h, w = rgb.shape[:2]
        x = cv2.resize(rgb, (320, 320), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        x = (x - self.mean) / self.std
        x = x.transpose(2, 0, 1)[None]
        out = self.sess.run(None, {self.inp: x})[0][0, 0]
        mn, mx = out.min(), out.max()
        m = (out - mn) / max(1e-6, mx - mn)
        m = cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR)
        m = np.clip((m - 0.3) / 0.4, 0, 1)
        return (m * 255).astype(np.uint8)


class VideoMatter:
    """影片人像去背（RobustVideoMatting，記得前幾格，邊緣穩定不閃）。"""
    _sess = None

    def __init__(self):
        if VideoMatter._sess is None:
            VideoMatter._sess = _ort_session(model_path("rvm"))
        self.sess = VideoMatter._sess
        self.reset()

    def reset(self):
        z = np.zeros((1, 1, 1, 1), np.float32)
        self.rec = [z, z, z, z]
        self.last_t = None

    def mask(self, rgb: np.ndarray, t: float | None = None) -> np.ndarray:
        if t is not None and self.last_t is not None and (t < self.last_t or t - self.last_t > 0.6):
            self.reset()
        self.last_t = t
        h, w = rgb.shape[:2]
        sc = min(1.0, 720 / max(h, w))
        sw, sh = max(32, int(w * sc) // 2 * 2), max(32, int(h * sc) // 2 * 2)
        x = cv2.resize(rgb, (sw, sh), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        x = x.transpose(2, 0, 1)[None]
        ds = np.array([min(1.0, 384 / max(sw, sh)) if max(sw, sh) > 384 else 1.0], np.float32)
        outs = self.sess.run(None, {"src": x, "r1i": self.rec[0], "r2i": self.rec[1], "r3i": self.rec[2],
                                    "r4i": self.rec[3], "downsample_ratio": ds})
        pha = outs[1][0, 0]
        self.rec = list(outs[2:6])
        m = cv2.resize(pha, (w, h), interpolation=cv2.INTER_LINEAR)
        return (np.clip(m, 0, 1) * 255).astype(np.uint8)


# ================================================================ 畫質增強（Real-ESRGAN）
class Upscaler:
    _sess = None

    def __init__(self):
        if Upscaler._sess is None:
            p = data_file("realesr-general-x4v3.onnx")
            if not p:
                raise RuntimeError("找不到畫質增強模型")
            Upscaler._sess = _ort_session(p)
        self.sess = Upscaler._sess
        self.inp = self.sess.get_inputs()[0].name

    def run(self, rgb: np.ndarray, tile: int = 256, pad: int = 12) -> np.ndarray:
        """切成固定大小的方塊放大（每塊大小都一樣，顯示卡不用一直重新準備）。"""
        h, w = rgb.shape[:2]
        tile = min(tile, max(h, w))
        x = rgb.astype(np.float32) / 255.0
        big = tile + 2 * pad
        xp = np.pad(x, ((pad, pad + tile), (pad, pad + tile), (0, 0)), mode="reflect" if min(h, w) > pad + tile else "edge")
        out = np.zeros((h * 4, w * 4, 3), np.float32)
        for y0 in range(0, h, tile):
            for x0 in range(0, w, tile):
                y1, x1 = min(h, y0 + tile), min(w, x0 + tile)
                t = xp[y0:y0 + big, x0:x0 + big].transpose(2, 0, 1)[None]
                r = self.sess.run(None, {self.inp: np.ascontiguousarray(t)})[0][0].transpose(1, 2, 0)
                out[y0 * 4:y1 * 4, x0 * 4:x1 * 4] = r[pad * 4:pad * 4 + (y1 - y0) * 4, pad * 4:pad * 4 + (x1 - x0) * 4]
        return (np.clip(out, 0, 1) * 255).astype(np.uint8)

    def upscale(self, rgb, target_long=1920):
        """放大到長邊 target_long（模型放大 4 倍，再縮到目標大小）。"""
        h, w = rgb.shape[:2]
        if max(h, w) >= target_long:
            return rgb
        # 先縮到模型 4 倍後剛好比目標大一點
        pre = max(1, int(math.ceil(target_long / 4)))
        sc = pre / max(h, w)
        small = cv2.resize(rgb, (max(8, int(w * sc)), max(8, int(h * sc))), interpolation=cv2.INTER_AREA) if sc < 1 else rgb
        big = self.run(small)
        f = target_long / max(big.shape[:2])
        return cv2.resize(big, (int(big.shape[1] * f) // 2 * 2, int(big.shape[0] * f) // 2 * 2),
                          interpolation=cv2.INTER_AREA)


def enhance_photo(path: str, target_long=2560) -> str:
    from .engine import load_picture
    key = ("enh", path, os.path.getmtime(path), target_long)
    out = proxy.key_path(key, ".png")
    if os.path.exists(out):
        return out
    img = load_picture(path, 4000)
    rgb = img[:, :, :3]
    big = Upscaler().upscale(np.ascontiguousarray(rgb), target_long)
    if img.shape[2] == 4:
        a = cv2.resize(img[:, :, 3], (big.shape[1], big.shape[0]))
        _imwrite_u(out, cv2.cvtColor(np.dstack([big, a]), cv2.COLOR_RGBA2BGRA))
    else:
        _imwrite_u(out, cv2.cvtColor(big, cv2.COLOR_RGB2BGR))
    return out


def enhance_video(path: str, t0: float, dur: float, target_long=1920, progress=None, cancelled=lambda: False) -> str:
    """影片畫質增強：一格一格放大（很慢，只處理用到的那一段，保留原時間軸）。"""
    info = probe(path)
    key = ("enhv", path, os.path.getmtime(path), round(t0, 2), round(dur, 2), target_long)
    out = proxy.key_path(key, ".mp4")
    if proxy.existing(key):
        return out
    from .engine import src_fps
    fps = src_fps(path)
    w, h = info["width"], info["height"]
    up = Upscaler()
    sc = min(1.0, (target_long / 4) / max(w, h))
    iw, ih = max(8, int(w * sc) // 2 * 2), max(8, int(h * sc) // 2 * 2)
    f = target_long / (max(iw, ih) * 4)
    ow, oh = int(iw * 4 * f) // 2 * 2, int(ih * 4 * f) // 2 * 2
    # 輸出時從 0 開始，再把空白的前段補回去 → 簡化：輸出整段 [0, t0+dur]，前段用原畫面放大
    rd = popen([tool("ffmpeg"), "-v", "error", "-nostdin", "-i", path, "-t", f"{t0 + dur:.3f}", "-an",
                "-vf", f"scale={iw}:{ih}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    tmp = out + ".part.mp4"
    wr = popen([tool("ffmpeg"), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{ow}x{oh}",
                "-r", f"{fps:.5f}", "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                "-pix_fmt", "yuv420p", tmp], stdin=subprocess.PIPE)
    n = iw * ih * 3
    total = max(1, int((t0 + dur) * fps))
    i = 0
    try:
        while True:
            if cancelled():
                raise RuntimeError("已取消")
            buf = rd.stdout.read(n)
            if len(buf) < n:
                break
            fr = np.frombuffer(buf, np.uint8).reshape(ih, iw, 3)
            if i / fps >= t0 - 0.05:
                big = cv2.resize(up.run(fr), (ow, oh), interpolation=cv2.INTER_AREA)
            else:
                big = cv2.resize(fr, (ow, oh), interpolation=cv2.INTER_CUBIC)
            wr.stdin.write(big.tobytes())
            i += 1
            if progress:
                progress(min(0.99, i / total))
    finally:
        try:
            wr.stdin.close()
        except Exception:
            pass
        wr.wait()
        rd.kill()
    if wr.returncode != 0:
        raise RuntimeError("畫質增強失敗")
    os.replace(tmp, out)
    return out


# ================================================================ 動態追蹤
def motion_track(path: str, t0: float, dur: float, box: tuple, fps_s: float = 10.0, progress=None,
                 cancelled=lambda: False) -> list[tuple[float, float, float]]:
    """追蹤畫面上一個框框（0~1 座標 x,y,w,h）→ [(片段內秒數, 中心x, 中心y)]（0~1）。"""
    info = probe(path)
    W, H = info["width"], info["height"]
    sc = min(1.0, 640 / max(W, H))
    w, h = max(16, int(W * sc) // 2 * 2), max(16, int(H * sc) // 2 * 2)
    rd = popen([tool("ffmpeg"), "-v", "error", "-nostdin", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", path, "-an",
                "-vf", f"fps={fps_s},scale={w}:{h}", "-pix_fmt", "gray", "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    n = w * h
    bx, by, bw, bh = box
    tw, th = max(8, int(bw * w)), max(8, int(bh * h))
    cx, cy = bx * w + tw / 2, by * h + th / 2
    tmpl = None
    out = []
    i = 0
    total = max(1, int(dur * fps_s))
    try:
        while True:
            if cancelled():
                raise RuntimeError("已取消")
            buf = rd.stdout.read(n)
            if len(buf) < n:
                break
            g = np.frombuffer(buf, np.uint8).reshape(h, w)
            if tmpl is None:
                x0, y0 = int(cx - tw / 2), int(cy - th / 2)
                tmpl = g[max(0, y0):y0 + th, max(0, x0):x0 + tw].copy()
            else:
                rx, ry = int(max(tw, w * 0.15)), int(max(th, h * 0.15))
                x0, y0 = max(0, int(cx - tw / 2 - rx)), max(0, int(cy - th / 2 - ry))
                x1, y1 = min(w, int(cx + tw / 2 + rx)), min(h, int(cy + th / 2 + ry))
                area = g[y0:y1, x0:x1]
                if area.shape[0] > tmpl.shape[0] and area.shape[1] > tmpl.shape[1]:
                    r = cv2.matchTemplate(area, tmpl, cv2.TM_CCOEFF_NORMED)
                    _, mv, _, ml = cv2.minMaxLoc(r)
                    if mv > 0.35:
                        cx, cy = x0 + ml[0] + tmpl.shape[1] / 2, y0 + ml[1] + tmpl.shape[0] / 2
                        # 慢慢更新樣板（適應光線改變）
                        nt = g[int(cy - tmpl.shape[0] / 2):int(cy - tmpl.shape[0] / 2) + tmpl.shape[0],
                               int(cx - tmpl.shape[1] / 2):int(cx - tmpl.shape[1] / 2) + tmpl.shape[1]]
                        if nt.shape == tmpl.shape:
                            tmpl = cv2.addWeighted(tmpl, 0.85, nt, 0.15, 0)
            out.append((i / fps_s, cx / w, cy / h))
            i += 1
            if progress:
                progress(min(0.99, i / total))
    finally:
        rd.kill()
    return out


# ================================================================ 精華剪輯（長片變短片）
def highlight_reel(path: str, target: float, t0: float = 0.0, dur: float | None = None, progress=None,
                   cancelled=lambda: False) -> list[tuple[float, float]]:
    """從長影片挑出最精彩的段落，總長約 target 秒 → [(來源開始, 來源結束)]（依時間順序）。"""
    from mvmaker.autopick import analyze_video
    info = probe(path)
    total = dur or max(0.1, info["duration"] - t0)
    if total <= target + 0.5:
        return [(t0, t0 + total)]
    scored, cuts, _ = analyze_video(path, cancelled=cancelled, progress=(lambda f: progress(f * 0.8)) if progress else None)
    scenes = set(int(x) for x in cuts)
    try:
        pcm = load_pcm(path, 8000, True)
        sec = 8000
        loud = np.array([float(np.sqrt(np.mean(pcm[int(i * sec):int((i + 1) * sec)] ** 2) + 1e-9))
                         for i in range(int(len(pcm) / sec))])
        if loud.size:
            loud = loud / (loud.max() + 1e-9)
    except Exception:
        loud = np.zeros(0)
    samples = [{"t": t, "score": sc / 5.0} for t, sc in scored]
    seg = 3.0 if target < 60 else 5.0
    cands = []
    t = t0
    while t + seg <= t0 + total:
        sc = 0.0
        if samples:
            vals = [s["score"] for s in samples if t <= s["t"] < t + seg]
            sc += float(np.mean(vals)) if vals else 0.0
        if loud.size:
            sc += 0.6 * float(loud[int(t):int(t + seg)].mean()) if int(t + seg) <= loud.size else 0.0
        if any(int(t) <= x < int(t + seg) for x in scenes):
            sc += 0.15
        cands.append((sc, t))
        t += seg
    if not cands:
        return [(t0, t0 + min(total, target))]
    cands.sort(reverse=True)
    need = max(1, int(round(target / seg)))
    picked = []
    for sc, t in cands:
        if all(abs(t - p) >= seg for p in picked):
            picked.append(t)
        if len(picked) >= need:
            break
    picked.sort()
    # 首尾都要：開頭與結尾各保留一段
    return [(p, p + seg) for p in picked]


def cutout_photo(path: str) -> str:
    """把照片的人像去背，存成透明 PNG。"""
    from .engine import load_picture
    key = ("cut", path, os.path.getmtime(path))
    out = proxy.key_path(key, ".png")
    if os.path.exists(out):
        return out
    img = load_picture(path, 2000)[:, :, :3]
    m = PersonSegmenter().mask(img)
    rgba = np.dstack([img, m])
    _imwrite_u(out, cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))
    return out


# ================================================================ 語音辨識（Whisper）
WHISPER_MODELS = {"快速（base）": "base", "標準（small）": "small", "準確（medium）": "medium"}
_WHISPER = {}


def _whisper_here(size, root) -> bool:
    """這個大小的模型電腦裡已經有了嗎（有就完全不連網）。"""
    if os.path.isdir(size):
        return True
    try:
        from faster_whisper.utils import download_model
        download_model(size, cache_dir=root, local_files_only=True)
        return True
    except Exception:
        return False


def whisper_model(size="small", log=None):
    if size in _WHISPER:
        return _WHISPER[size]
    from faster_whisper import WhisperModel
    root = os.path.join(models_dir(), "whisper")
    os.makedirs(root, exist_ok=True)
    here = _whisper_here(size, root)
    if not here:
        from . import netgate
        netgate.check("whisper")
    if log:
        log(f"載入語音辨識模型（{size}）…" + ("" if here else "正在下載，請稍候"))
    from . import gpu
    dev, ct, note = gpu.whisper_device()
    m = None
    if dev == "cuda":
        try:
            m = WhisperModel(size, device="cuda", compute_type=ct, download_root=root, local_files_only=here)
            LAST_DEVICE["whisper"] = note
        except Exception as ex:
            gpu.set_cuda_failed(str(ex))
            m = None
    if m is None:
        m = WhisperModel(size, device="cpu", compute_type="int8", download_root=root, local_files_only=here,
                         cpu_threads=max(1, (os.cpu_count() or 2) - 1))
        LAST_DEVICE["whisper"] = "CPU"
    if log:
        log(f"語音辨識用{LAST_DEVICE['whisper']}")
    _WHISPER[size] = m
    return m


def to_traditional(text: str) -> str:
    try:
        import opencc
        conv = getattr(to_traditional, "_c", None)
        if conv is None:
            conv = opencc.OpenCC("s2twp") if hasattr(opencc, "OpenCC") else None
            to_traditional._c = conv
        return conv.convert(text) if conv else text
    except Exception:
        return text


def transcribe(path: str, language: str | None = "zh", size="small", prompt: str = "", words=True,
               progress=None, cancelled=lambda: False, log=None) -> list[dict]:
    """回傳 [{start, end, text, words:[{start,end,word}]}]。顯示卡出錯就自動改用 CPU 重來一次。"""
    try:
        return _transcribe(path, language, size, prompt, words, progress, cancelled, log)
    except Exception as ex:
        if LAST_DEVICE["whisper"] == "CPU" or "已取消" in str(ex):
            raise
        from . import gpu
        gpu.set_cuda_failed(str(ex))
        _WHISPER.pop(size, None)
        if log:
            log("顯示卡語音辨識出錯，改用 CPU 重新聽寫…")
        return _transcribe(path, language, size, prompt, words, progress, cancelled, log)


def _transcribe(path, language, size, prompt, words, progress, cancelled, log):
    m = whisper_model(size, log)
    dur = probe(path)["duration"] or 1
    if log:
        log("正在聽寫…")
    init = prompt or ("以下是繁體中文的句子。" if language in ("zh", None) else None)
    # 自己用 ffmpeg 解碼成 16kHz 單聲道（不依賴 PyAV，版本問題比較少）
    audio = load_pcm(path, 16000, True)
    if audio.size < 1600:
        return []
    segs, info = m.transcribe(audio, language=language, word_timestamps=words, vad_filter=True,
                              initial_prompt=init, beam_size=5, condition_on_previous_text=False)
    out = []
    for s in segs:
        if cancelled():
            raise RuntimeError("已取消")
        ws = [{"start": w.start, "end": w.end, "word": w.word} for w in (s.words or [])]
        text = s.text.strip()
        if language in ("zh", None) or (info and getattr(info, "language", "") == "zh"):
            text = to_traditional(text)
            for w in ws:
                w["word"] = to_traditional(w["word"])
        clean = _clean_hallucination(text)
        if clean != text:
            # 把多出來的字從 words 尾巴拿掉
            keep = len(_norm_chars(clean))
            acc, kept = 0, []
            for w in ws:
                n = len(_norm_chars(w["word"]))
                if acc >= keep:
                    break
                kept.append(w)
                acc += n
            ws, text = kept, clean
        if not text:
            continue
        out.append({"start": s.start, "end": s.end, "text": text, "words": ws})
        if progress:
            progress(min(0.99, s.end / dur))
    if progress:
        progress(1.0)
    return out


_HALLU = re.compile(r"(字幕(製作人?|由|提供|志願者)?|作詞|作曲|編曲|請不吝點贊|點贊|訂閱|打賞|感謝(您的)?(收看|觀看)|謝謝(大家|您)?(收看|觀看)|明鏡與點點)+[。！!，,\s]*$")


def _clean_hallucination(text: str) -> str:
    """Whisper 在沒聲音的地方常亂冒出「字幕製作」「作詞」之類的字，去掉。"""
    return _HALLU.sub("", text).strip()


_KEEP = re.compile(r"[\w]", re.UNICODE)


def _norm_chars(s: str) -> str:
    s = to_traditional(s)
    return "".join(ch.lower() for ch in s if _KEEP.match(ch) and ch != "_")


def align_lyrics(lines: list[str], segments: list[dict], song_len: float) -> list[float | None]:
    """把歌詞每一行對到語音辨識的時間。回傳每行開始秒數（對不到 = None，之後內插）。"""
    chars, times = [], []
    for s in segments:
        ws = s.get("words") or [{"start": s["start"], "end": s["end"], "word": s["text"]}]
        for w in ws:
            cs = _norm_chars(w["word"])
            if not cs:
                continue
            span = (w["end"] - w["start"]) / len(cs)
            for i, ch in enumerate(cs):
                chars.append(ch)
                times.append(w["start"] + i * span)
    hyp = "".join(chars)
    ref_lines = [_norm_chars(l) for l in lines]
    ref = "".join(ref_lines)
    if not hyp or not ref:
        return [None] * len(lines)
    sm = difflib.SequenceMatcher(None, ref, hyp, autojunk=False)
    ref2hyp = {}
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            ref2hyp[a + k] = b + k
    starts: list[float | None] = []
    pos = 0
    for rl in ref_lines:
        t = None
        hits = [ref2hyp[i] for i in range(pos, pos + len(rl)) if i in ref2hyp]
        # 需要對到這行至少 1/3 的字，取第一個對到的字（往回推算到行首）
        if rl and len(hits) >= max(1, len(rl) // 3):
            first_i = next(i for i in range(pos, pos + len(rl)) if i in ref2hyp)
            t = times[ref2hyp[first_i]]
            back = first_i - pos
            if back:
                t -= back * 0.25
        starts.append(t)
        pos += len(rl)
    # 修正倒退的時間
    last = -1.0
    for i, t in enumerate(starts):
        if t is not None:
            if t <= last:
                starts[i] = None
            else:
                last = t
    # 內插沒對到的行
    known = [(i, t) for i, t in enumerate(starts) if t is not None]
    if not known:
        return starts
    for i in range(len(starts)):
        if starts[i] is None:
            prev = max((k for k in known if k[0] < i), default=None, key=lambda k: k[0])
            nxt = min((k for k in known if k[0] > i), default=None, key=lambda k: k[0])
            if prev and nxt:
                starts[i] = prev[1] + (nxt[1] - prev[1]) * (i - prev[0]) / (nxt[0] - prev[0])
            elif prev:
                starts[i] = min(song_len - 1, prev[1] + 3.0 * (i - prev[0]))
            elif nxt:
                starts[i] = max(0.0, nxt[1] - 3.0 * (nxt[0] - i))
    return [round(t, 2) if t is not None else None for t in starts]


def lyric_ends(lines: list[str], segments: list[dict], starts: list[float | None],
               song_len: float) -> list[float | None]:
    """每一句唱完的時間（最後一個對到的字 + 0.6 秒）；對不到 = None。
    下一句很久才開始（間奏）時，字幕在唱完就收起來，不會整段間奏掛在畫面上。"""
    chars, times = [], []
    for s in segments:
        ws = s.get("words") or [{"start": s["start"], "end": s["end"], "word": s["text"]}]
        for w in ws:
            cs = _norm_chars(w["word"])
            if not cs:
                continue
            span = (w["end"] - w["start"]) / len(cs)
            for i, ch in enumerate(cs):
                chars.append(ch)
                times.append(w["start"] + (i + 1) * span)       # 這個字唱完的時間
    hyp = "".join(chars)
    ref_lines = [_norm_chars(l) for l in lines]
    ref = "".join(ref_lines)
    out: list[float | None] = [None] * len(lines)
    if not hyp or not ref:
        return out
    sm = difflib.SequenceMatcher(None, ref, hyp, autojunk=False)
    ref2hyp = {}
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            ref2hyp[a + k] = b + k
    pos = 0
    for li, rl in enumerate(ref_lines):
        idx = [i for i in range(pos, pos + len(rl)) if i in ref2hyp]
        if rl and len(idx) >= max(1, len(rl) // 3) and starts[li] is not None:
            last_i = idx[-1]
            e = times[ref2hyp[last_i]] + (pos + len(rl) - 1 - last_i) * 0.25 + 0.6
            if e > starts[li] + 0.5:
                out[li] = round(min(song_len, e), 2)
        pos += len(rl)
    return out


def snap_lyrics(starts: list[float | None], ends: list[float | None] | None, beats: list[float] | None,
                song_len: float, lead=0.12, win=0.14) -> tuple[list[float | None], list[float | None]]:
    """拍點校正：開頭離拍子很近（±0.14 秒）就對到拍子，再提早 0.12 秒出現（字比歌聲早一點點，看起來才剛好）。
    結尾不超過下一句開頭；唱完到下一句超過 3 秒（間奏、空白段）就在唱完時收起來。"""
    st = list(starts)
    en = list(ends) if ends else [None] * len(st)
    bs = sorted(beats or [])
    import bisect
    for i, t in enumerate(st):
        if t is None:
            continue
        if bs:
            j = bisect.bisect_left(bs, t)
            near = min((bs[k] for k in (j - 1, j) if 0 <= k < len(bs)), key=lambda b: abs(b - t))
            if abs(near - t) <= win:
                t = near
        st[i] = round(max(0.0, t - lead), 2)
    for i, t in enumerate(st):
        if t is None:
            continue
        nxt = next((x for x in st[i + 1:] if x is not None), None)
        lim = (nxt - 0.05) if nxt is not None else song_len
        e = en[i]
        if e is None:
            e = min(lim, t + 6.0)
        if nxt is not None and nxt - e <= 3.0:
            e = lim                                   # 接得很近：撐到下一句，畫面不閃
        e = min(e, lim, t + 9.0)
        en[i] = round(max(e, min(lim, t + 1.0)), 2)
    return st, en


LAST_SYNC = {}          # (歌, 歌詞) → lyricsync 每句逐字時間（字幕卡拉OK填色用）


def auto_lyrics(song: str, lines: list[str], size="small", use_vocals=True, progress=None,
                cancelled=lambda: False, log=None, spans=False, chars=False):
    """歌詞自動對時間。v5.7 先用 lyricsync（歌詞當提示、一段一段聽、拼音逐字對齊，準很多），
    對上的字太少才用舊方法（整首聽寫再對齊）。chars=True 另外回傳每句的逐字時間（對不到的句子是 None）。
    size="auto"：依這台電腦的顯示卡和記憶體挑模型。"""
    try:
        from .gpu import whisper_size
        size = whisper_size(size)
    except Exception:
        size = "small" if size == "auto" else size
    try:
        from . import lyricsync
        res, ratio = lyricsync.sync(song, lines, size, use_vocals, progress, cancelled, log)
        if ratio >= 0.4:
            LAST_SYNC[(song, tuple(lines))] = res
            starts = [r["t0"] if r else None for r in res]
            ends = [r["t1"] + 0.5 if r else None for r in res]
            if not spans and not chars:
                return starts
            if chars:
                return starts, ends, res
            return starts, ends
        if log:
            log("逐字對齊對上的字太少，改用整首聽寫的方法…")
    except Exception as ex:
        if "已取消" in str(ex):
            raise
        if log:
            log(f"逐字對齊沒成功，改用整首聽寫的方法（{ex}）")
    r = _auto_lyrics_old(song, lines, size, use_vocals, progress, cancelled, log, spans or chars)
    if chars:
        return r[0], r[1], [None] * len(lines)
    return r


def _auto_lyrics_old(song: str, lines: list[str], size="small", use_vocals=True, progress=None,
                     cancelled=lambda: False, log=None, spans=False):
    """舊方法：先分離人聲，再整首語音辨識，再對齊。"""
    src = song
    if use_vocals:
        try:
            voc, _ = separate_vocals(song, (lambda f: progress(f * 0.45)) if progress else None, cancelled, log)
            src = voc
        except Exception as ex:
            if log:
                log(f"人聲分離失敗，直接用原曲辨識（{ex}）")
    prompt = "，".join(lines)[:220]
    segs = transcribe(src, "zh", size, prompt=prompt, progress=(lambda f: progress(0.45 + f * 0.5)) if progress else None,
                      cancelled=cancelled, log=log)
    dur = probe(song)["duration"] or 0
    res = align_lyrics(lines, segs, dur)
    if not spans:
        if progress:
            progress(1.0)
        return res
    ends = lyric_ends(lines, segs, res, dur)
    try:
        beats = detect_beats(song)[1]
    except Exception:
        beats = []
    if progress:
        progress(1.0)
    return snap_lyrics(res, ends, beats, dur)


# ================================================================ 節拍
def detect_beats(path: str, start=0.0, dur=None) -> tuple[float, list[float]]:
    """回傳 (BPM, 節拍秒數清單)"""
    sr, hop = 22050, 512
    y = load_pcm(path, sr, True, start, dur)
    if y.size < sr:
        return 0.0, []
    n_fft = 2048
    nfr = 1 + (len(y) - n_fft) // hop
    idx = np.arange(nfr)[:, None] * hop + np.arange(n_fft)[None, :]
    win = np.hanning(n_fft).astype(np.float32)
    # 分批算以省記憶體
    flux = np.zeros(nfr, np.float32)
    prev = None
    for b in range(0, nfr, 2000):
        fr = y[idx[b:b + 2000]] * win
        mag = np.log1p(np.abs(np.fft.rfft(fr, axis=1))[:, :400] * 10)
        if prev is not None:
            mag_all = np.vstack([prev[None], mag])
        else:
            mag_all = np.vstack([mag[:1], mag])
        d = np.maximum(0, np.diff(mag_all, axis=0)).sum(axis=1)
        flux[b:b + len(d)] = d
        prev = mag[-1]
    flux = flux - np.convolve(flux, np.ones(16) / 16, mode="same")
    flux = np.maximum(flux, 0)
    flux /= max(1e-6, flux.max())
    fps = sr / hop
    # 速度：自相關找 70~180 BPM
    ac = np.correlate(flux, flux, mode="full")[len(flux) - 1:]
    lo, hi = int(fps * 60 / 180), int(fps * 60 / 70)
    lags = np.arange(lo, hi)
    weights = np.exp(-0.5 * (np.log2(60 * fps / lags / 120)) ** 2)     # 偏好 120 BPM 附近
    j = int(np.argmax(ac[lo:hi] * weights))
    period_f = float(lags[j])
    if 0 < j < len(lags) - 1:                     # 拋物線內插，求更精確的週期
        a_, b_, c_ = ac[lo + j - 1], ac[lo + j], ac[lo + j + 1]
        den = a_ - 2 * b_ + c_
        if abs(den) > 1e-9:
            period_f += 0.5 * (a_ - c_) / den
    period = int(round(period_f))
    # 相位：讓節拍點落在 onset 最強的地方
    best, best_ph = -1, 0
    for ph in range(period):
        s = flux[ph::period].sum()
        if s > best:
            best, best_ph = s, ph
    beats = []
    k = float(best_ph)
    while k < len(flux):
        ki = int(round(k))
        a, b = max(0, ki - period // 8), min(len(flux), ki + period // 8 + 1)
        kk = a + int(np.argmax(flux[a:b])) if b > a else ki
        beats.append(start + kk / fps + (n_fft / 2) / sr)   # 補回分析視窗造成的提早
        k += period_f
    if len(beats) > 4:
        bpm = 60.0 / float(np.median(np.diff(beats[1:-1]))) if len(beats) > 6 else 60 * fps / period_f
        bpm = 60 * fps / period_f if abs(bpm - 60 * fps / period_f) > 8 else (bpm + 60 * fps / period_f) / 2
    else:
        bpm = 60 * fps / period_f
    return round(float(bpm), 1), beats


# ================================================================ 自動調色
def auto_color(rgb_frames: list[np.ndarray]) -> dict:
    if not rgb_frames:
        return {}
    arr = np.concatenate([cv2.resize(f, (160, 90)).reshape(-1, 3) for f in rgb_frames]).astype(np.float32)
    lum = arr.mean(axis=1)
    lo, hi = np.percentile(lum, 2), np.percentile(lum, 98)
    mean = arr.mean(axis=0)
    gray = mean.mean()
    brightness = float(np.clip((118 - np.median(lum)) / 255 * 1.2, -0.3, 0.3))
    contrast = float(np.clip((200 - (hi - lo)) / 400, -0.2, 0.35))
    temperature = float(np.clip((mean[2] - mean[0]) / 255 * 2.2, -0.4, 0.4))
    tint = float(np.clip((mean[1] - gray) / 255 * -2.0, -0.3, 0.3))
    sat = arr.max(axis=1) - arr.min(axis=1)
    saturation = float(np.clip((60 - sat.mean()) / 200, -0.15, 0.3))
    return {"brightness": round(brightness, 2), "contrast": round(contrast, 2), "temperature": round(temperature, 2),
            "tint": round(tint, 2), "saturation": round(saturation, 2)}


def sample_frames(path: str, t0: float, dur: float, n: int = 5) -> list[np.ndarray]:
    from mvmaker.media import video_frame
    out = []
    for i in range(n):
        f = video_frame(path, t0 + (i + 0.5) / n * dur, 480)
        if f is not None:
            out.append(f)
    return out


# ================================================================ 人臉追蹤裁切
def face_track(path: str, t0: float, dur: float, fps_s: float = 2.0) -> list[tuple[float, float, float]]:
    """回傳 [(片段內秒數, 臉中心 x 0~1, 臉中心 y 0~1)]"""
    from mvmaker.autopick import faces as _faces, _face_detector
    det = _face_detector()
    info = probe(path)
    w, h = info["width"] or 16, info["height"] or 9
    aw = 480
    ah = max(2, int(aw * h / w) // 2 * 2)
    proc = popen([tool("ffmpeg"), "-v", "error", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", path, "-an",
                  "-vf", f"fps={fps_s},scale={aw}:{ah}", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    out = []
    k = 0
    n = aw * ah
    last = (0.5, 0.45)
    while True:
        b = proc.stdout.read(n)
        if len(b) < n:
            break
        g = np.frombuffer(b, np.uint8).reshape(ah, aw)
        cx, cy = last
        if det:
            fs = det.detectMultiScale(g, 1.15, 5, minSize=(20, 20))
            if len(fs):
                x, y, fw, fh = max(fs, key=lambda r: r[2] * r[3])
                cx, cy = (x + fw / 2) / aw, (y + fh / 2) / ah
        out.append((k / fps_s, cx, cy))
        last = (cx, cy)
        k += 1
    proc.wait()
    # 平滑
    if len(out) > 2:
        xs = np.array([o[1] for o in out])
        xs = np.convolve(np.pad(xs, 2, mode="edge"), np.ones(5) / 5, mode="valid")
        out = [(o[0], float(x), o[2]) for o, x in zip(out, xs)]
    return out


# ================================================================ 靜音偵測
def detect_silence(path: str, t0: float, dur: float, noise_db=-35, min_len=0.6) -> list[tuple[float, float]]:
    """回傳片段內安靜的區間（相對秒數）。"""
    r = run([tool("ffmpeg"), "-v", "info", "-nostdin", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", path, "-vn",
             "-af", f"silencedetect=noise={noise_db}dB:d={min_len}", "-f", "null", "-"], capture_output=True)
    txt = r.stderr.decode("utf-8", "ignore")
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", txt)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", txt)]
    out = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else dur
        out.append((max(0.0, s), min(dur, e)))
    return out


# ================================================================ 場景切換
def detect_scenes(path: str, t0: float, dur: float, threshold=0.35) -> list[float]:
    r = run([tool("ffmpeg"), "-v", "info", "-nostdin", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", path, "-an",
             "-vf", f"scale=320:-2,select='gt(scene,{threshold})',showinfo", "-f", "null", "-"], capture_output=True)
    txt = r.stderr.decode("utf-8", "ignore")
    return [float(x) for x in re.findall(r"pts_time:([\d.]+)", txt)]


# ================================================================ 文字轉語音
TTS_VOICES = {
    "曉臻（台灣女聲）": "zh-TW-HsiaoChenNeural",
    "曉雨（台灣女聲）": "zh-TW-HsiaoYuNeural",
    "雲哲（台灣男聲）": "zh-TW-YunJheNeural",
    "曉曉（大陸女聲）": "zh-CN-XiaoxiaoNeural",
    "雲希（大陸男聲）": "zh-CN-YunxiNeural",
    "曉佳（粵語女聲）": "zh-HK-HiuGaaiNeural",
    "Jenny（英文女聲）": "en-US-JennyNeural",
    "Guy（英文男聲）": "en-US-GuyNeural",
    "Windows 內建語音": "sapi",
}


def tts(text: str, voice: str, rate: int = 0, out_dir: str | None = None) -> str:
    """回傳語音檔路徑。rate：-50~+100（%）"""
    vid = TTS_VOICES.get(voice, voice)
    key = ("tts", text, vid, rate)
    out = proxy.key_path(key, ".mp3")
    if os.path.exists(out):
        return out
    if vid != "sapi":
        from . import netgate
        try:
            netgate.check("tts")                             # 會把這段文字送出去：先問
        except netgate.Refused:
            if os.name != "nt":
                raise
            vid = "sapi"                                     # 不要上網：改用 Windows 內建的聲音
    if vid != "sapi":
        try:
            import asyncio
            import edge_tts

            async def go():
                comm = edge_tts.Communicate(text, vid, rate=f"{rate:+d}%")
                await comm.save(out + ".part.mp3")

            asyncio.run(go())
            os.replace(out + ".part.mp3", out)
            return out
        except Exception as ex:
            if os.name != "nt":
                raise RuntimeError(f"線上語音失敗（需要網路）：{ex}")
    # Windows 內建
    wav = out[:-4] + ".wav"
    ps = (
        "Add-Type -AssemblyName System.Speech;"
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        "$v=$s.GetInstalledVoices()|Where-Object{$_.VoiceInfo.Culture.Name -like 'zh*'}|Select-Object -First 1;"
        "if($v){$s.SelectVoice($v.VoiceInfo.Name)};"
        f"$s.Rate={int(max(-10, min(10, rate / 10)))};"
        f"$s.SetOutputToWaveFile('{wav}');"
        "$s.Speak([Console]::In.ReadToEnd());$s.Dispose()"
    )
    r = run(["powershell", "-NoProfile", "-Command", ps], input=text.encode("utf-8"), capture_output=True)
    if r.returncode != 0 or not os.path.exists(wav):
        raise RuntimeError("Windows 語音失敗")
    return wav
