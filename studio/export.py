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
    "MKV": {"ext": ".mkv", "v": ["-c:v", "libx264", "-pix_fmt", "yuv420p"], "a": ["-c:a", "aac", "-b:a", "256k"]},
    "WebM": {"ext": ".webm", "v": ["-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p", "-b:v", "0"], "a": ["-c:a", "libopus", "-b:a", "192k"]},
    "GIF 動圖": {"ext": ".gif", "v": [], "a": []},
}
QUALITY = {"最高": 16, "高": 19, "標準": 23, "較小檔案": 28}
BITRATES = {"自動（依畫質）": None, "4 Mbps（小）": 4, "8 Mbps": 8, "12 Mbps": 12, "16 Mbps（1080p 高）": 16,
            "25 Mbps": 25, "40 Mbps（4K）": 40, "60 Mbps（4K 高）": 60}
AUDIO_BITRATES = {"128 kbps": "128k", "192 kbps": "192k", "256 kbps": "256k", "320 kbps（最好）": "320k"}
# 只要聲音（在影片模式也可以直接輸出 MP3 等）
AUDIO_ONLY = {"MP3（只要聲音）": "MP3", "WAV（只要聲音，無損）": "WAV（無損）", "M4A（只要聲音）": "M4A（AAC）",
              "FLAC（只要聲音，無損壓縮）": "FLAC（無損壓縮）"}
# 一鍵預設：選了就把下面的格式、解析度…都設好
PRESETS = {
    "自訂": {},
    "YouTube 1080p": {"fmt": "MP4（H.264，最通用）", "resolution": "1080p", "fps": "30", "quality": "高",
                      "bitrate": "16 Mbps（1080p 高）", "abitrate": "320 kbps（最好）"},
    "YouTube 4K": {"fmt": "MP4（H.265，檔案較小）", "resolution": "4K", "fps": "30", "quality": "高",
                   "bitrate": "40 Mbps（4K）", "abitrate": "320 kbps（最好）"},
    "手機 / LINE 分享（小檔案）": {"fmt": "MP4（H.264，最通用）", "resolution": "720p", "fps": "30", "quality": "標準",
                            "bitrate": "4 Mbps（小）", "abitrate": "128 kbps"},
    "抖音 / Shorts / Reels（直式）": {"fmt": "MP4（H.264，最通用）", "resolution": "1080p", "fps": "30", "quality": "高",
                                 "bitrate": "8 Mbps", "abitrate": "256 kbps", "_ratio": "9:16"},
    "Facebook / IG": {"fmt": "MP4（H.264，最通用）", "resolution": "1080p", "fps": "30", "quality": "高",
                      "bitrate": "8 Mbps", "abitrate": "256 kbps"},
    "高畫質保存": {"fmt": "MP4（H.265，檔案較小）", "resolution": "1080p", "fps": "30", "quality": "最高",
                   "bitrate": "自動（依畫質）", "abitrate": "320 kbps（最好）"},
    "電視播放（60 格）": {"fmt": "MP4（H.264，最通用）", "resolution": "1080p", "fps": "60", "quality": "高",
                       "bitrate": "25 Mbps", "abitrate": "320 kbps（最好）"},
}
HW = {"自動（有顯示卡就用）": "auto", "不使用": None, "NVIDIA 顯示卡": "nvenc", "Intel 內顯": "qsv", "AMD 顯示卡": "amf"}
HW_DEFAULT = "自動（有顯示卡就用）"
_HW_OK: dict = {}


def hw_encoder(hw: str, hevc: bool = False) -> str | None:
    """選單上的選擇 → 實際可用的 ffmpeg 編碼器（不能用就回傳 None）"""
    fam = HW.get(hw, HW.get(HW_DEFAULT))
    if not fam or os.environ.get("AV_NO_GPU") == "1":
        return None
    if fam == "auto":
        try:
            from .gpu import encoder_order
            fams = encoder_order()
        except Exception:
            fams = ["nvenc", "qsv", "amf"]
    else:
        fams = [fam]
    for f in fams:
        enc = f"{'hevc' if hevc else 'h264'}_{f}"
        if enc not in _HW_OK:
            _HW_OK[enc] = hw_available(enc)
        if _HW_OK[enc]:
            return enc
    return None


def venc_args(encoder: str | None, crf, hevc: bool = False) -> list:
    if isinstance(crf, str) and crf.startswith("b:"):
        # 固定位元率模式
        mb = float(crf[2:])
        br, mx, buf = f"{mb:g}M", f"{mb * 1.5:g}M", f"{mb * 2:g}M"
        if not encoder:
            return ["-c:v", "libx265" if hevc else "libx264", "-preset", "fast" if hevc else "veryfast",
                    "-b:v", br, "-maxrate", mx, "-bufsize", buf] + (["-x265-params", "log-level=error"] if hevc else [])
        if "nvenc" in encoder:
            return ["-c:v", encoder, "-preset", "p5", "-rc", "vbr", "-b:v", br, "-maxrate", mx, "-bufsize", buf]
        return ["-c:v", encoder, "-b:v", br, "-maxrate", mx]
    if not encoder:
        if hevc:
            return ["-c:v", "libx265", "-preset", "fast", "-crf", str(crf + 2), "-x265-params", "log-level=error"]
        return ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf)]
    if "nvenc" in encoder:
        return ["-c:v", encoder, "-preset", "p5", "-rc", "vbr", "-cq", str(crf), "-b:v", "0"]
    if "qsv" in encoder:
        return ["-c:v", encoder, "-global_quality", str(crf)]
    return ["-c:v", encoder, "-rc", "cqp", "-qp_i", str(crf), "-qp_p", str(crf + 2)]


class Cancelled(Exception):
    pass


HW_REASON: dict = {}      # 編碼器開不起來的原因（ffmpeg 說的話，給狀態列看）


def hw_available(enc: str) -> bool:
    r = run([tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1", "-c:v", enc,
             "-f", "null", "-"], capture_output=True)
    if r.returncode != 0:
        HW_REASON[enc] = hw_reason_text((r.stderr or b"").decode("utf-8", "replace"))
    return r.returncode == 0


def hw_reason_text(err: str) -> str:
    """ffmpeg 的英文錯誤 → 簡單的中文原因。"""
    import re
    m = re.search(r"minimum required Nvidia driver for nvenc is ([0-9.]+)", err)
    if m:
        return f"NVIDIA 顯示卡驅動程式要 {m.group(1).split('.')[0]} 版以上"
    if "No capable devices found" in err or "Cannot load nvcuda" in err or "Cannot load" in err:
        return "沒有找到支援的顯示卡"
    if "Unknown encoder" in err:
        return "這個 ffmpeg 沒有這種編碼器"
    line = next((ln.strip() for ln in err.splitlines() if ln.strip()), "")
    return re.sub(r"^\[[^\]]*\]\s*", "", line)[:80]


# ---------------------------------------------------------------- 分段算畫面（子行程）
class _Encoder:
    """把畫面送給 ffmpeg。顯示卡編碼器開不起來（例如同時太多段）就自動改用 CPU 編碼，重送已經送出的畫面。"""

    def __init__(self, W, H, fps, out, encoder, crf, hevc, in_fmt="rgb24"):
        self.W, self.H, self.fps, self.out, self.crf, self.hevc = W, H, fps, out, crf, hevc
        self.in_fmt = in_fmt            # v4.22：顯示卡轉好格式時是 yuv420p
        self.buf = []
        self.checked = encoder is None
        self.errf = tempfile.TemporaryFile()
        self._open(encoder)

    def _open(self, encoder):
        self.encoder = encoder
        cmd = [tool("ffmpeg"), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", self.in_fmt, "-s", f"{self.W}x{self.H}",
               "-r", str(self.fps), "-i", "-"] + venc_args(encoder, self.crf, self.hevc) + ["-pix_fmt", "yuv420p", self.out]
        self.errf.seek(0)
        self.errf.truncate()
        self.proc = popen(cmd, stdin=subprocess.PIPE, stderr=self.errf)

    def write(self, frame: bytes):
        if self.checked:
            self.proc.stdin.write(frame)
            return
        self.buf.append(frame)
        try:
            self.proc.stdin.write(frame)
        except (BrokenPipeError, OSError):
            self._fallback()
            return
        if len(self.buf) >= 4:
            for _ in range(20):
                if self.proc.poll() is not None:
                    break
                time.sleep(0.05)
            if self.proc.poll() is not None:
                self._fallback()
                return
            self.checked = True
            self.buf = []

    def _fallback(self):
        try:
            self.proc.kill()
        except Exception:
            pass
        self.proc.wait()
        self._open(None)
        self.checked = True
        for b in self.buf:
            self.proc.stdin.write(b)
        self.buf = []

    def close(self):
        if not self.checked and self.encoder:
            # 片段太短，還沒確認過：確認一次
            try:
                self.proc.stdin.close()
            except Exception:
                pass
            self.proc.wait()
            if self.proc.returncode != 0:
                self._open(None)
                for b in self.buf:
                    self.proc.stdin.write(b)
            else:
                return 0
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        self.proc.wait()
        return self.proc.returncode

    def error(self) -> str:
        self.errf.seek(0)
        return self.errf.read().decode("utf-8", "ignore")[-500:]

    def kill(self):
        try:
            self.proc.kill()
            self.proc.wait()
        except Exception:
            pass


def use_yuv(eng, W: int, H: int) -> bool:
    """v4.22：顯示卡有開、畫面寬高是雙數 → 畫面在顯示卡上轉成 YUV 再交給編碼器（AV_GL_YUV=0 關掉）。"""
    if eng.gl is None or W % 2 or H % 2 or os.environ.get("AV_GL_YUV") == "0":
        return False
    if os.environ.get("AV_GL") == "1":
        return True
    try:
        from .accel import gl_yuv_ok
        return gl_yuv_ok()
    except Exception:
        return False


def _render_chunk(args):
    try:
        from .accel import plan as _plan
        _plan()                 # 子行程也照同一份分工（讀上次量好的結果）
    except Exception:
        pass
    proj_json, W, H, fps, f0, f1, out, crf, encoder, q, hevc = args
    from .model import Project as P
    from .engine import Engine
    p = P.from_json(proj_json)
    eng = Engine(p, W, H, fps)
    eng.prof = {}
    eng.enable_gl()           # v4.16：量過顯示卡比較快才會打開
    yuv = use_yuv(eng, W, H)  # v4.22：顯示卡直接轉好 YUV 給編碼器
    enc = _Encoder(W, H, fps, out, encoder, crf, hevc, "yuv420p" if yuv else "rgb24")
    try:
        for i in range(f0, f1):
            fr = eng.frame_yuv(i / fps) if yuv else eng.frame(i / fps).tobytes()
            t_ = time.perf_counter()
            enc.write(fr)
            eng._prof_add("壓縮影片（送給編碼器）", time.perf_counter() - t_)
            if q is not None and (i - f0) % 10 == 9:
                q.put(10)
        rc = enc.close()
    except Exception:
        enc.kill()
        raise
    finally:
        eng.close()
    if rc != 0:
        raise RuntimeError(enc.error())
    if eng.prof is not None:
        eng.prof["__gl__"] = 2.0 if eng.gl_used else 0.0
        eng.prof["__yuv__"] = float(getattr(eng, "gl_yuv", 0))
    return eng.prof


LAST_REPORT: list = []      # 最近一次輸出的速度報告 [(項目, 秒, 百分比)]
LAST_GL = False             # v4.16：最近一次輸出有沒有用顯示卡（OpenGL）放照片影片


def speed_report(profs: list, wall: float) -> list:
    """各段子行程量的時間合起來 → 最花時間的前幾名 [(項目, 秒, 百分比)]。"""
    tot: dict = {}
    for pr in profs:
        for k, v in (pr or {}).items():
            if k.startswith("__"):
                continue
            tot[k] = tot.get(k, 0.0) + v
    s = sum(tot.values()) or 1.0
    rows = sorted(tot.items(), key=lambda kv: -kv[1])
    return [(k, round(v, 1), round(100 * v / s)) for k, v in rows]


def speed_text(rows: list, top: int = 4) -> str:
    rows = [r for r in rows if r[2] >= 3][:top]
    return "、".join(f"{k} {p}%" for k, _v, p in rows)


def export_video_safe(*a, progress=None, cancelled=lambda: False, log=None, **kw) -> str:
    """輸出影片；失敗（不是按取消）會自動再試一次：改用 CPU 編碼、少一點核心（記憶體不夠、顯示卡驅動出錯時常常就好了）。
    參數和 export_video 一樣（hw 是第 7 個位置參數或 hw=）。"""
    try:
        return export_video(*a, progress=progress, cancelled=cancelled, log=log, **kw)
    except Cancelled:
        raise
    except Exception as ex:
        if cancelled():
            raise
        if log:
            log(f"輸出出了問題（{str(ex)[:80]}），自動改用比較穩的方式再試一次…")
        a2 = list(a)
        kw2 = dict(kw, workers=max(1, min(2, (os.cpu_count() or 2) // 2)))
        if len(a2) >= 7:
            a2[6] = "不使用"
        else:
            kw2["hw"] = "不使用"
        out = a2[1] if len(a2) > 1 else kw2.get("out_path", "")
        try:
            if out and os.path.exists(out):
                os.remove(out)
        except Exception:
            pass
        return export_video(*a2, progress=progress, cancelled=cancelled, log=log, **kw2)


def export_video(p: Project, out_path: str, fmt: str = "MP4（H.264，最通用）", resolution: str | None = None,
                 fps: int | None = None, quality: str = "高", hw: str = HW_DEFAULT, start: float = 0.0,
                 end: float | None = None, workers: int | None = None, progress=None, cancelled=lambda: False,
                 log=None, bitrate=None, abitrate: str = "256k") -> str:
    resolution = resolution or p.resolution
    fps = fps or p.fps
    W, H = p.size(RESOLUTIONS.get(resolution, 1080))
    end = end if end is not None else p.duration()
    if end - start <= 0.05:
        raise ValueError("時間軸上沒有內容")
    n = int(round((end - start) * fps))
    crf = QUALITY.get(quality, 19)
    spec = dict(VIDEO_FORMATS.get(fmt, VIDEO_FORMATS["MP4（H.264，最通用）"]))
    if spec["a"] and spec["a"][1] == "aac":
        spec["a"] = ["-c:a", "aac", "-b:a", abitrate or "256k"]
    # 中間檔：H.264 / H.265 直接用分段結果（不再重新編碼）；WebM、GIF 先做高畫質中間檔再轉
    hevc = "libx265" in spec["v"]
    direct = spec["v"][1] in ("libx264", "libx265")
    encoder = hw_encoder(hw, hevc and direct)
    if not direct:
        crf = min(crf, 14)
    elif bitrate:
        crf = f"b:{bitrate}"
    if log:
        if encoder:
            log(f"用顯示卡編碼（{encoder}）")
        elif HW.get(hw):
            why = next((v for v in HW_REASON.values() if v and "沒有這種編碼器" not in v), "")   # 第一個（NVIDIA 優先）
            log("編碼用 CPU（" + (f"顯示卡編碼器開不起來：{why}" if why else "沒有可用的顯示卡編碼器") + "）")

    # 子專案：只取要輸出的範圍，時間平移到 0
    sub = p.copy()
    if start > 0:
        for c in sub.clips:
            c.start -= start
    proj_json = sub.to_json()

    tmp = tempfile.mkdtemp(prefix="avstudio_")
    try:
        try:
            from .accel import export_workers
            k = workers or export_workers()          # 依這台電腦的核心數和記憶體自動決定
        except Exception:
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
            profs = [_render_one_inline(proj_json, W, H, fps, 0, n, parts[0], crf, encoder, progress, cancelled, n,
                                        hevc and direct)]
        else:
            mgr = mp.Manager()
            q = mgr.Queue()
            with cf.ProcessPoolExecutor(max_workers=k, mp_context=mp.get_context("spawn")) as ex:
                futs = [ex.submit(_render_chunk, (proj_json, W, H, fps, bounds[i], bounds[i + 1], parts[i], crf,
                                                  encoder, q, hevc and direct)) for i in range(k)]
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
                profs = [f.result() for f in futs]
            mgr.shutdown()
        global LAST_REPORT, LAST_GL
        LAST_REPORT = speed_report(profs, time.time() - t0)
        LAST_GL = any((pr or {}).get("__gl__") for pr in profs)
        if log:
            st = speed_text(LAST_REPORT)
            log(f"畫面完成（{time.time() - t0:.0f} 秒{'，放照片影片用顯示卡' if LAST_GL else ''}），正在混音與合併…"
                + (f"　最花時間：{st}" if st else ""))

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
            if direct:
                vcodec = ["-c:v", "copy"] + (["-tag:v", "hvc1"] if hevc else [])
            else:
                vcodec = spec["v"] + ["-crf", str(QUALITY.get(quality, 19) + 12)]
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


def _render_one_inline(proj_json, W, H, fps, f0, f1, out, crf, encoder, progress, cancelled, n, hevc=False):
    from .engine import Engine
    p = Project.from_json(proj_json)
    eng = Engine(p, W, H, fps)
    eng.prof = {}
    eng.enable_gl()           # v4.16：量過顯示卡比較快才會打開
    yuv = use_yuv(eng, W, H)  # v4.22：顯示卡直接轉好 YUV 給編碼器
    enc = _Encoder(W, H, fps, out, encoder, crf, hevc, "yuv420p" if yuv else "rgb24")
    try:
        for i in range(f0, f1):
            if cancelled():
                raise Cancelled()
            fr = eng.frame_yuv(i / fps) if yuv else eng.frame(i / fps).tobytes()
            t_ = time.perf_counter()
            enc.write(fr)
            eng._prof_add("壓縮影片（送給編碼器）", time.perf_counter() - t_)
            if progress and i % 10 == 0:
                progress(min(0.97, (i - f0) / max(1, n)))
        rc = enc.close()
    except Exception:
        enc.kill()
        raise
    finally:
        eng.close()
    if rc != 0:
        raise RuntimeError(enc.error())
    if eng.prof is not None:
        eng.prof["__gl__"] = 2.0 if eng.gl_used else 0.0
        eng.prof["__yuv__"] = float(getattr(eng, "gl_yuv", 0))
    return eng.prof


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
