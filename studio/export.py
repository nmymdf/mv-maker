"""輸出影片 / 音樂。畫面用多個 CPU 核心分段同時算，再接起來配上混音。"""
from __future__ import annotations

import concurrent.futures as cf
import multiprocessing as mp
import os
import shutil
import subprocess
import tempfile
import time

from mvmaker.media import tool, run, popen, probe
from . import audio
from .model import Project, RESOLUTIONS

VIDEO_FORMATS = {
    "MP4（H.264，最通用）": {"ext": ".mp4", "v": ["-c:v", "libx264", "-pix_fmt", "yuv420p"], "a": ["-c:a", "aac", "-b:a", "256k"]},
    "MP4（H.265，檔案較小）": {"ext": ".mp4", "v": ["-c:v", "libx265", "-pix_fmt", "yuv420p", "-tag:v", "hvc1"], "a": ["-c:a", "aac", "-b:a", "256k"]},
    "MOV": {"ext": ".mov", "v": ["-c:v", "libx264", "-pix_fmt", "yuv420p"], "a": ["-c:a", "aac", "-b:a", "256k"]},
    "WebM": {"ext": ".webm", "v": ["-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p", "-b:v", "0"], "a": ["-c:a", "libopus", "-b:a", "192k"]},
    "GIF 動圖": {"ext": ".gif", "v": [], "a": []},
}
QUALITY = {"最高": 16, "高": 19, "標準": 23, "較小檔案": 28}
HW = {"不使用": None, "NVIDIA 顯示卡": "h264_nvenc", "Intel 內顯": "h264_qsv", "AMD 顯示卡": "h264_amf"}


class Cancelled(Exception):
    pass


def hw_available(enc: str) -> bool:
    r = run([tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1", "-c:v", enc,
             "-f", "null", "-"], capture_output=True)
    return r.returncode == 0


# ---------------------------------------------------------------- 分段算畫面（子行程）
def _render_chunk(args):
    proj_json, W, H, fps, f0, f1, out, crf, encoder, q = args
    from .model import Project as P
    from .engine import Engine
    p = P.from_json(proj_json)
    eng = Engine(p, W, H, fps)
    venc = ["-c:v", encoder or "libx264"]
    if encoder:
        venc += ["-b:v", "0", "-cq", str(crf)] if "nvenc" in encoder else ["-global_quality", str(crf)]
    else:
        venc += ["-preset", "veryfast", "-crf", str(crf)]
    cmd = [tool("ffmpeg"), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(fps), "-i", "-"] + venc + ["-pix_fmt", "yuv420p", out]
    proc = popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for i in range(f0, f1):
            proc.stdin.write(eng.frame(i / fps).tobytes())
            if q is not None and (i - f0) % 10 == 9:
                q.put(10)
        proc.stdin.close()
        proc.wait()
    finally:
        eng.close()
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.read().decode("utf-8", "ignore")[-500:])
    return out


def export_video(p: Project, out_path: str, fmt: str = "MP4（H.264，最通用）", resolution: str | None = None,
                 fps: int | None = None, quality: str = "高", hw: str = "不使用", start: float = 0.0,
                 end: float | None = None, workers: int | None = None, progress=None, cancelled=lambda: False,
                 log=None) -> str:
    resolution = resolution or p.resolution
    fps = fps or p.fps
    W, H = p.size(RESOLUTIONS.get(resolution, 1080))
    end = end if end is not None else p.duration()
    if end - start <= 0.05:
        raise ValueError("時間軸上沒有內容")
    n = int(round((end - start) * fps))
    crf = QUALITY.get(quality, 19)
    spec = VIDEO_FORMATS.get(fmt, VIDEO_FORMATS["MP4（H.264，最通用）"])
    encoder = HW.get(hw)
    if encoder and not hw_available(encoder):
        if log:
            log("這台電腦不能用顯示卡加速，改用一般方式")
        encoder = None

    # 子專案：只取要輸出的範圍，時間平移到 0
    sub = p.copy()
    if start > 0:
        for c in sub.clips:
            c.start -= start
    proj_json = sub.to_json()

    tmp = tempfile.mkdtemp(prefix="avstudio_")
    try:
        k = workers or max(1, min(8, (os.cpu_count() or 2) - 1))
        k = max(1, min(k, n // 30 or 1))
        bounds = [round(n * i / k) for i in range(k + 1)]
        parts = [os.path.join(tmp, f"part{i:02d}.mp4") for i in range(k)]
        t0 = time.time()
        done = 0

        if k == 1:
            q = None
            ctx_q = _ListQueue()
            fut_res = None
            # 同一個行程直接算（方便除錯，也避免小片段開行程的負擔）
            _render_one_inline(proj_json, W, H, fps, 0, n, parts[0], crf, encoder, progress, cancelled, n)
        else:
            mgr = mp.Manager()
            q = mgr.Queue()
            with cf.ProcessPoolExecutor(max_workers=k, mp_context=mp.get_context("spawn")) as ex:
                futs = [ex.submit(_render_chunk, (proj_json, W, H, fps, bounds[i], bounds[i + 1], parts[i], crf,
                                                  encoder, q)) for i in range(k)]
                while True:
                    while not q.empty():
                        done += q.get()
                    if progress:
                        progress(min(0.97, done / n))
                    if cancelled():
                        for f in futs:
                            f.cancel()
                        ex.shutdown(wait=False, cancel_futures=True)
                        _kill_children()
                        raise Cancelled()
                    if all(f.done() for f in futs):
                        break
                    time.sleep(0.25)
                for f in futs:
                    f.result()
            mgr.shutdown()
        if log:
            log(f"畫面完成（{time.time() - t0:.0f} 秒），正在混音與合併…")

        # 接起來
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w", encoding="utf-8") as f:
            for pp in parts:
                f.write(f"file '{pp.replace(chr(92), '/')}'\n")
        joined = os.path.join(tmp, "joined.mp4")
        r = run([tool("ffmpeg"), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", joined],
                capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode("utf-8", "ignore")[-400:])

        if spec["ext"] == ".gif":
            pal = os.path.join(tmp, "pal.png")
            gw = min(W, 720)
            run([tool("ffmpeg"), "-y", "-v", "error", "-i", joined, "-vf",
                 f"fps=15,scale={gw}:-2:flags=lanczos,palettegen", pal], capture_output=True)
            r = run([tool("ffmpeg"), "-y", "-v", "error", "-i", joined, "-i", pal, "-lavfi",
                     f"fps=15,scale={gw}:-2:flags=lanczos[x];[x][1:v]paletteuse", out_path], capture_output=True)
        else:
            inputs, fc, lab = audio.build_graph(sub, 1, end - start, 0.0, end - start)
            same_codec = spec["v"][:2] == ["-c:v", "libx264"] and not encoder
            vcodec = ["-c:v", "copy"] if same_codec else spec["v"] + (["-crf", str(crf)] if "libx26" in str(spec["v"]) or "vp9" in str(spec["v"]) else [])
            cmd = [tool("ffmpeg"), "-y", "-v", "error", "-nostdin", "-i", joined] + inputs + \
                  ["-filter_complex", fc, "-map", "0:v", "-map", f"[{lab}]"] + vcodec + spec["a"] + \
                  ["-t", f"{end - start:.3f}"]
            if spec["ext"] in (".mp4", ".mov"):
                cmd += ["-movflags", "+faststart"]
            cmd.append(out_path)
            proc = popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            while proc.poll() is None:
                if cancelled():
                    proc.kill()
                    raise Cancelled()
                time.sleep(0.2)
            if proc.returncode != 0:
                raise RuntimeError(proc.stderr.read().decode("utf-8", "ignore")[-600:])
            r = None
        if r is not None and r.returncode != 0:
            raise RuntimeError(r.stderr.decode("utf-8", "ignore")[-400:])
        if progress:
            progress(1.0)
        return out_path
    except Exception:
        if os.path.exists(out_path):
            try:
                os.remove(out_path)
            except OSError:
                pass
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


class _ListQueue:
    def put(self, x):
        pass


def _render_one_inline(proj_json, W, H, fps, f0, f1, out, crf, encoder, progress, cancelled, n):
    from .engine import Engine
    p = Project.from_json(proj_json)
    eng = Engine(p, W, H, fps)
    venc = ["-c:v", encoder or "libx264"]
    venc += ["-preset", "veryfast", "-crf", str(crf)] if not encoder else (["-b:v", "0", "-cq", str(crf)] if "nvenc" in encoder else ["-global_quality", str(crf)])
    errf = tempfile.TemporaryFile()
    proc = popen([tool("ffmpeg"), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                  "-r", str(fps), "-i", "-"] + venc + ["-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE, stderr=errf)
    try:
        for i in range(f0, f1):
            if cancelled():
                raise Cancelled()
            proc.stdin.write(eng.frame(i / fps).tobytes())
            if progress and i % 10 == 0:
                progress(min(0.97, (i - f0) / max(1, n)))
        proc.stdin.close()
        proc.wait()
    except Exception:
        proc.kill()
        proc.wait()
        raise
    finally:
        eng.close()
    if proc.returncode != 0:
        errf.seek(0)
        raise RuntimeError(errf.read().decode("utf-8", "ignore")[-500:])


def _kill_children():
    try:
        for ch in mp.active_children():
            ch.kill()
    except Exception:
        pass


def export_audio(p: Project, out_path: str, fmt: str = "MP3", start=0.0, end=None, progress=None,
                 cancelled=lambda: False) -> str:
    ext, codec = audio.AUDIO_FORMATS.get(fmt, audio.AUDIO_FORMATS["MP3"])
    if progress:
        progress(0.1)
    audio.render_audio(p, out_path, codec, start, end, cancelled)
    if progress:
        progress(1.0)
    return out_path


def snapshot(p: Project, t: float, out_path: str, resolution: str | None = None) -> str:
    from .engine import Engine
    import cv2
    W, H = p.size(RESOLUTIONS.get(resolution or p.resolution, 1080))
    eng = Engine(p, W, H, p.fps)
    try:
        f = eng.frame(t)
    finally:
        eng.close()
    ok, buf = cv2.imencode(os.path.splitext(out_path)[1] or ".png", cv2.cvtColor(f, cv2.COLOR_RGB2BGR))
    with open(out_path, "wb") as fh:
        fh.write(buf.tobytes())
    return out_path
