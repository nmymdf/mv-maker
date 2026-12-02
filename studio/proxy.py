"""暫存的處理檔：倒轉影片、防手震、分離人聲等。放在使用者資料夾的 cache 裡。"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys

from mvmaker.media import tool, run, probe


def cache_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    d = os.path.join(base, "影音工坊", "cache")
    os.makedirs(d, exist_ok=True)
    return d


def key_path(key: tuple, ext: str) -> str:
    h = hashlib.sha1(repr(key).encode("utf-8")).hexdigest()[:20]
    return os.path.join(cache_dir(), f"{key[0]}_{h}{ext}")


def existing(key: tuple, ext: str = ".mp4") -> str | None:
    p = key_path(key, ext)
    return p if os.path.exists(p) and os.path.getsize(p) > 1000 else None


# ---------------------------------------------------------------- 倒轉
def reverse_key(c) -> tuple:
    try:
        m = os.path.getmtime(c.path)
    except OSError:
        m = 0
    return ("rev", c.path, m, round(c.src_in, 2), round(c.dur * c.speed, 2))


def make_reverse(c, cancelled=lambda: False) -> str:
    key = reverse_key(c)
    out = key_path(key, ".mp4")
    if existing(key):
        return out
    tmp = out + ".part.mp4"
    span = c.dur * c.speed
    r = run([tool("ffmpeg"), "-y", "-v", "error", "-ss", f"{c.src_in:.3f}", "-t", f"{span:.3f}", "-i", c.path,
             "-vf", "reverse", "-af", "areverse", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
             "-c:a", "aac", tmp], capture_output=True)
    if r.returncode != 0 or not os.path.exists(tmp):
        # 沒有聲音的影片：去掉 -af 再試一次
        r = run([tool("ffmpeg"), "-y", "-v", "error", "-ss", f"{c.src_in:.3f}", "-t", f"{span:.3f}", "-i", c.path,
                 "-vf", "reverse", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", tmp],
                capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("倒轉失敗：" + r.stderr.decode("utf-8", "ignore")[-300:])
    os.replace(tmp, out)
    return out


# ---------------------------------------------------------------- 防手震
def stabilize(path: str, strength: int = 10, progress=None, cancelled=lambda: False) -> str:
    key = ("stab", path, os.path.getmtime(path), strength)
    out = key_path(key, ".mp4")
    if existing(key):
        return out
    trf = key_path(key, ".trf")
    # 第一步：分析晃動（trf 路徑要用正斜線，冒號要跳脫）
    trf_arg = trf.replace("\\", "/").replace(":", "\\:")
    r1 = run([tool("ffmpeg"), "-y", "-v", "error", "-i", path, "-vf",
              f"vidstabdetect=shakiness=8:accuracy=12:result='{trf_arg}'", "-f", "null", "-"], capture_output=True)
    if r1.returncode != 0 or not os.path.exists(trf):
        # 沒有 vidstab：改用 deshake
        r = run([tool("ffmpeg"), "-y", "-v", "error", "-i", path, "-vf", "deshake",
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "copy", out + ".part.mp4"],
                capture_output=True)
        if r.returncode != 0:
            raise RuntimeError("防手震失敗")
        os.replace(out + ".part.mp4", out)
        return out
    r2 = run([tool("ffmpeg"), "-y", "-v", "error", "-i", path, "-vf",
              f"vidstabtransform=input='{trf_arg}':smoothing={strength * 3}:zoom=2,unsharp=5:5:0.6:3:3:0.4",
              "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "copy", out + ".part.mp4"],
             capture_output=True)
    if r2.returncode != 0:
        raise RuntimeError("防手震失敗：" + r2.stderr.decode("utf-8", "ignore")[-300:])
    os.replace(out + ".part.mp4", out)
    return out


# ---------------------------------------------------------------- 聲音處理
def audio_process(path: str, kind: str, af: str, ext=".wav") -> str:
    """用 ffmpeg 濾鏡處理聲音檔（降噪、人聲移除…），回傳新檔。"""
    key = (kind, path, os.path.getmtime(path), af)
    out = key_path(key, ext)
    if existing(key, ext):
        return out
    r = run([tool("ffmpeg"), "-y", "-v", "error", "-i", path, "-vn", "-af", af, out + ".part" + ext],
            capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "ignore")[-300:])
    os.replace(out + ".part" + ext, out)
    return out


def extract_audio(path: str) -> str:
    """把影片的聲音抽成 wav（分離音訊、語音辨識用）。"""
    return audio_process(path, "wav", "aresample=44100", ".wav")


def frame_png(path: str, t: float) -> str:
    """擷取一張畫面存成 png（定格、截圖用）。"""
    key = ("frame", path, os.path.getmtime(path), round(t, 3))
    out = key_path(key, ".png")
    if os.path.exists(out):
        return out
    run([tool("ffmpeg"), "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", path, "-frames:v", "1", out],
        capture_output=True)
    return out
