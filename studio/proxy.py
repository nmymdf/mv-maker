"""暫存的處理檔：倒轉影片、防手震、分離人聲等。放在使用者資料夾的 cache 裡。"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys

from mvmaker.media import tool, run, probe


def imwrite_u(path: str, bgr, params=None) -> bool:
    """cv2.imwrite 在 Windows 遇到中文路徑（例如「影音工坊」資料夾）會失敗而且不報錯，改用 imencode 自己寫檔。"""
    import cv2
    ok, buf = cv2.imencode(os.path.splitext(path)[1] or ".png", bgr, params or [])
    if not ok:
        return False
    tmp = path + ".tmp"
    with open(tmp, "wb") as fp:
        fp.write(buf.tobytes())
    os.replace(tmp, path)
    return True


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
    return ("rev", c.path, m, round(c.src_in, 2), round(c.src_span(), 2), repr(c.speed_curve))


def make_reverse(c, cancelled=lambda: False) -> str:
    key = reverse_key(c)
    out = key_path(key, ".mp4")
    if existing(key):
        return out
    tmp = out + ".part.mp4"
    span = c.src_span()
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


# ---------------------------------------------------------------- 預覽代理檔（4K 等大檔，預覽順暢）
def needs_preview_proxy(path: str) -> bool:
    try:
        info = probe(path)
        return (info.get("width", 0) * info.get("height", 0)) > 2_600_000
    except Exception:
        return False


def preview_key(path: str) -> tuple:
    try:
        m = os.path.getmtime(path)
    except OSError:
        m = 0
    return ("prx", path, m)


def make_preview_proxy(path: str, progress=None, cancelled=lambda: False) -> str:
    key = preview_key(path)
    out = key_path(key, ".mp4")
    if existing(key):
        return out
    tmp = out + ".part.mp4"
    r = run([tool("ffmpeg"), "-y", "-v", "error", "-i", path, "-vf", "scale=-2:720", "-c:v", "libx264",
             "-preset", "ultrafast", "-crf", "23", "-g", "15", "-an", tmp], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("代理檔失敗")
    os.replace(tmp, out)
    return out


# ---------------------------------------------------------------- 光流慢動作（補影格）
def slow_key(c) -> tuple:
    try:
        m = os.path.getmtime(c.path)
    except OSError:
        m = 0
    return ("slow", c.path, m, round(c.src_in, 2), round(c.src_span(), 2), round(c.speed, 3))


def make_slow(c, fps: int = 30, progress=None, cancelled=lambda: False) -> str:
    """用 minterpolate 光流補出中間影格，做出平滑慢動作（已經是最後速度）。"""
    key = slow_key(c)
    out = key_path(key, ".mp4")
    if existing(key):
        return out
    tmp = out + ".part.mp4"
    span = c.src_span()
    vf = (f"setpts=PTS/{c.speed:.4f},minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1,"
          f"scale='min(1920,iw)':-2")
    r = run([tool("ffmpeg"), "-y", "-v", "error", "-ss", f"{c.src_in:.3f}", "-t", f"{span:.3f}", "-i", c.path,
             "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", tmp], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("平滑慢動作失敗：" + r.stderr.decode("utf-8", "ignore")[-300:])
    os.replace(tmp, out)
    return out
