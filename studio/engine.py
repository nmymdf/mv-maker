"""合成引擎：依時間把所有軌道疊成一張畫面。預覽和輸出共用。"""
from __future__ import annotations

import copy
import math
import os
import time
import subprocess
from functools import lru_cache

import cv2

from . import accel as _acc
import numpy as np
from PIL import Image, ImageOps

from mvmaker.media import tool, popen, probe, video_frame
from . import fx
from .memcache import ByteDict, byte_lru
from .model import Clip, Project, interp_keyframes
from .text import render_text, render_text_anim
from . import textanim

try:
    import pillow_heif  # noqa
    pillow_heif.register_heif_opener()
except Exception:
    pass


# ---------------------------------------------------------------- 讀檔
@byte_lru(0.30, 48)
def load_picture(path: str, max_side: int) -> np.ndarray:
    """照片（保留 PNG 透明）。回傳 RGB 或 RGBA。"""
    try:
        im = Image.open(path)
        im = ImageOps.exif_transpose(im)
        has_alpha = im.mode in ("RGBA", "LA", "P") and ("transparency" in im.info or im.mode != "P")
        im = im.convert("RGBA" if has_alpha else "RGB")
        if max(im.size) > max_side:
            im.thumbnail((max_side, max_side), Image.LANCZOS)
        arr = np.asarray(im)
        if arr.shape[2] == 4 and arr[:, :, 3].min() == 255:
            arr = arr[:, :, :3]
        return np.ascontiguousarray(arr)
    except Exception:
        return np.zeros((90, 160, 3), np.uint8)


@byte_lru(0.12, 64)
def frozen_frame(path: str, t: float, max_side: int):
    f = video_frame(path, t, max_side)
    return f if f is not None else np.zeros((90, 160, 3), np.uint8)


def media_dims(c: Clip) -> tuple[int, int]:
    if c.kind == "video":
        info = probe(source_path(c))
        return info["width"] or 1920, info["height"] or 1080
    if c.kind == "photo":
        try:
            with Image.open(c.path) as im:
                w, h = im.size
                try:
                    o = im.getexif().get(274, 1)
                    if o in (5, 6, 7, 8):
                        w, h = h, w
                except Exception:
                    pass
                return w, h
        except Exception:
            return 1920, 1080
    return 1920, 1080


USE_PROXY = True       # 預覽用代理檔（設定可關）


def source_path(c: Clip, preview: bool = False) -> str:
    """防手震、畫質增強、代理檔處理過的檔案優先（不含時間改變的檔案）。"""
    from . import proxy
    if c.kind == "video":
        if c.reverse:
            rp = proxy.existing(proxy.reverse_key(c))
            if rp:
                return rp
        if c.enhanced and os.path.exists(c.enhanced):
            return c.enhanced
        if c.stabilized and os.path.exists(c.stabilized):
            return c.stabilized
        if preview and USE_PROXY:
            pp = proxy.existing(proxy.preview_key(c.path))
            if pp:
                return pp
    if c.kind == "photo" and c.enhanced and os.path.exists(c.enhanced):
        return c.enhanced
    return c.path


def video_route(c: Clip, preview: bool = False):
    """回傳 (檔案, 起點秒數, 速度, 已經處理過時間?)"""
    from . import proxy
    if c.reverse:
        rp = proxy.existing(proxy.reverse_key(c))
        if rp:
            return rp, 0.0, c.speed, True
    if c.smooth_slow and c.speed < 0.99 and not c.speed_curve:
        sp = proxy.existing(proxy.slow_key(c))
        if sp:
            return sp, 0.0, 1.0, True
    return source_path(c, preview), c.src_in, c.speed, False


@lru_cache(maxsize=256)
def src_fps(path: str) -> float:
    from mvmaker.media import run
    r = run([tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate,r_frame_rate",
             "-of", "default=nw=1:nk=1", path], capture_output=True)
    for line in r.stdout.decode("ascii", "ignore").split():
        try:
            a, b = line.split("/")
            v = float(a) / float(b)
            if 1 < v < 240:
                return v
        except (ValueError, ZeroDivisionError):
            continue
    return 30.0


def reverse_ready(c: Clip) -> bool:
    from . import proxy
    return bool(proxy.existing(proxy.reverse_key(c)))


HWACCEL = os.name == "nt" and not os.environ.get("AV_NO_GPU")   # 影片用顯示卡解碼；不支援時 ffmpeg 會自動改用 CPU
HWDEC_MIN_PX = 1280 * 720        # v4.14：720p 以上就用顯示卡解碼（以前只有 2K 以上），CPU 留給算畫面


_KF_COLOR = ("brightness", "saturation", "blur", "filter_amount")


class VideoSource:
    """用 ffmpeg 依序讀影片畫面（已經套用速度）。"""

    def __init__(self, path, src_start, speed, fps, w, h, lt0, deflicker=False):
        self.w, self.h, self.fps, self.lt0 = w, h, fps, lt0
        vf = f"setpts=(PTS-STARTPTS)/{max(0.01, speed):.4f},fps={fps},scale={w}:{h}:flags=bilinear"
        if deflicker:                          # v5.2 去閃爍（日光燈、縮時攝影一亮一暗）
            vf += ",deflicker=size=7:mode=pm"
        hw = ["-hwaccel", "auto"] if HWACCEL and probe(path)["width"] * probe(path)["height"] >= HWDEC_MIN_PX else []
        self.proc = popen([tool("ffmpeg"), "-v", "error", "-nostdin"] + hw + ["-ss", f"{max(0.0, src_start):.3f}",
                           "-i", path, "-an", "-sn", "-vf", vf, "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=w * h * 3 * 4)
        self.idx = -1
        self.last = np.zeros((h, w, 3), np.uint8)
        self.n = w * h * 3
        self.eof = False

    def pos(self):
        return self.lt0 + max(0, self.idx) / self.fps

    def get(self, lt):
        want = int(round((lt - self.lt0) * self.fps))
        while self.idx < want and not self.eof:
            buf = self.proc.stdout.read(self.n)
            if len(buf) < self.n:
                self.eof = True
                break
            self.last = np.frombuffer(buf, np.uint8).reshape(self.h, self.w, 3)
            self.idx += 1
        return self.last

    def close(self):
        try:
            self.proc.stdout.close()
            self.proc.kill()
            self.proc.wait(timeout=2)
        except Exception:
            pass


class CurveSource:
    """速度曲線：依原始影格一張張讀，照曲線挑要顯示的那一張。"""

    def __init__(self, c: Clip, path, w, h, lt0, fps):
        from .speed import src_offset
        self.c, self.w, self.h = c, w, h
        self.sfps = src_fps(path)
        self.base = c.src_in + src_offset(c, lt0)
        self.lt0 = lt0
        self.proc = popen([tool("ffmpeg"), "-v", "error", "-nostdin", "-ss", f"{max(0.0, self.base):.3f}", "-i", path,
                           "-an", "-sn", "-vf", f"scale={w}:{h}:flags=bilinear", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=w * h * 3 * 4)
        self.idx = -1
        self.last = np.zeros((h, w, 3), np.uint8)
        self.n = w * h * 3
        self.eof = False
        self._pos = lt0

    def pos(self):
        return self._pos

    def get(self, lt):
        from .speed import src_offset
        want = self.c.src_in + src_offset(self.c, lt) - self.base
        while (self.idx + 0.5) / self.sfps < want and not self.eof:
            buf = self.proc.stdout.read(self.n)
            if len(buf) < self.n:
                self.eof = True
                break
            self.last = np.frombuffer(buf, np.uint8).reshape(self.h, self.w, 3)
            self.idx += 1
        self._pos = lt
        return self.last

    def close(self):
        try:
            self.proc.stdout.close()
            self.proc.kill()
            self.proc.wait(timeout=2)
        except Exception:
            pass


MATTES = ["無", "上一軌的形狀", "上一軌的亮度", "上一軌的形狀（反過來）", "上一軌的亮度（反過來）"]


def _find_mattes(p, t):
    """v5.2 軌道遮罩（Filmora「Track Matte」）：片段設了遮罩，就用正上方那一軌同時間的片段當遮罩，
    那個片段本身不畫。回傳 ({片段 id: 遮罩片段}, {不畫的片段 id})。"""
    mattes, consumed = {}, set()
    order = [tr for tr in p.visual_order() if not tr.hidden]
    for i, tr in enumerate(order):
        for c in p.track_clips(tr.id):
            if getattr(c, "matte", "無") in ("", "無") or not (c.start <= t < c.end) or i + 1 >= len(order):
                continue
            above = [m for m in p.track_clips(order[i + 1].id)
                     if m.start <= t < m.end and m.kind != "adjust" and m.id not in consumed]
            if above:
                mattes[c.id] = above[0]
                consumed.add(above[0].id)
    return mattes, consumed


def matte_alpha(lay, ml, mode, H, W):
    """片段的透明度 × 遮罩（上一軌的形狀＝透明度，亮度＝黑白）。"""
    base = lay[1].astype(np.float32) if lay[1] is not None else np.full((H, W), 255, np.float32)
    if ml is None:
        m = np.zeros((H, W), np.float32)
    elif "亮度" in mode:
        g = cv2.cvtColor(ml[0], cv2.COLOR_RGB2GRAY).astype(np.float32)
        m = g * (ml[1].astype(np.float32) / 255 if ml[1] is not None else 1.0)
    else:
        m = ml[1].astype(np.float32) if ml[1] is not None else np.full((H, W), 255, np.float32)
    if "反過來" in mode:
        m = 255 - m
    return (base * m / 255).clip(0, 255).astype(np.uint8)


_GL_BLENDS = ("一般", "濾色", "正片疊底", "變亮", "變暗", "加亮", "差異", "疊加", "柔光")    # 跟 glcomp.ALL_BLENDS 一樣（v4.19 全部）


def _gl_trans():
    """v4.18：顯示卡做得一樣的轉場名稱（glcomp.TRANS）"""
    from .glcomp import TRANS
    return TRANS
_ID23 = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])      # 顯示卡畫整張（已經在畫布位置的圖）用

# ---------------------------------------------------------------- 引擎
def face_boxes_at(c: Clip, lt: float) -> list:
    """人臉馬賽克：片段第 lt 秒要蓋住的臉（0~1 的 [左, 上, 寬, 高]）。影片用來源時間找前後 0.2 秒內的紀錄合起來
    （臉在動、偵測偶爾漏掉也蓋得住）；照片只有一筆。"""
    tr = c.face_track
    if not tr:
        return []
    if c.kind == "photo" or len(tr) == 1:
        return list(tr[0][1])
    from .speed import src_offset
    from .signature import freeze_time
    if c.freeze:
        ts = c.src_in
    else:
        off = src_offset(c, freeze_time(c, lt))
        ts = c.src_in + (c.src_span() - off if c.reverse else off)
    import bisect
    keys = [e[0] for e in tr]
    i = bisect.bisect_left(keys, ts)
    out = []
    for j in range(max(0, i - 2), min(len(tr), i + 2)):
        if abs(tr[j][0] - ts) <= 0.2:
            out += tr[j][1]
    return out


def apply_face_mosaic(src: np.ndarray, boxes: list, mode: str = "馬賽克") -> np.ndarray:
    """把臉蓋起來（回傳新的圖，不改原本的）。框放大 30%；馬賽克 = 一臉大約 9 格；模糊 = 很大的高斯模糊、橢圓羽化。"""
    h, w = src.shape[:2]
    out = src.copy()
    for (bx, by, bw, bh) in boxes:
        cx, cy = (bx + bw / 2) * w, (by + bh / 2) * h
        hw, hh = bw * w * 0.65, bh * h * 0.68
        x0, y0 = max(0, int(cx - hw)), max(0, int(cy - hh))
        x1, y1 = min(w, int(cx + hw + 1)), min(h, int(cy + hh + 1))
        if x1 - x0 < 3 or y1 - y0 < 3:
            continue
        reg = out[y0:y1, x0:x1, :3]
        if mode == "模糊":
            k = max(3, int(max(x1 - x0, y1 - y0) * 0.18))
            bl = cv2.GaussianBlur(reg, (0, 0), k)
            m = np.zeros((y1 - y0, x1 - x0), np.float32)
            cv2.ellipse(m, ((x1 - x0) // 2, (y1 - y0) // 2), (max(1, int((x1 - x0) * 0.46)), max(1, int((y1 - y0) * 0.46))), 0, 0, 360, 1.0, -1)
            m = cv2.GaussianBlur(m, (0, 0), max(1, (x1 - x0) * 0.06))[..., None]
            out[y0:y1, x0:x1, :3] = (bl * m + reg * (1 - m)).astype(np.uint8)
        else:
            cells = max(2, int(round(9 * (x1 - x0) / max(1.0, bw * w * 1.3))))
            sw = max(1, cells)
            sh = max(1, int(round(sw * (y1 - y0) / max(1, x1 - x0))))
            small = cv2.resize(reg, (sw, sh), interpolation=cv2.INTER_AREA)
            out[y0:y1, x0:x1, :3] = cv2.resize(small, (x1 - x0, y1 - y0), interpolation=cv2.INTER_NEAREST)
    return out


def prof_label(c: Clip) -> str:
    """輸出速度報告裡的名字（同一種東西合在一起算）。"""
    if getattr(c, "scene", "") and c.scene not in ("", "無"):
        return f"爆款場景「{c.scene}」"
    if c.kind == "element":
        return f"元素「{c.elem}」"
    if c.kind == "card":
        return f"字卡「{c.card}」"
    if c.kind == "text":
        return "文字字幕"
    if c.kind == "adjust":
        return "調整圖層"
    if c.kind in ("photo", "video"):
        base = "照片" if c.kind == "photo" else "影片"
        extra = [x for x in (c.effect if c.effect not in ("", "無") else "",
                             c.sig if getattr(c, "sig", "") not in ("", "無") else "",
                             getattr(c, "person_fx", "") if getattr(c, "person_fx", "") not in ("", "無") else "",
                             getattr(c, "photo3d", "") if getattr(c, "photo3d", "") not in ("", "無") else "") if x]
        return base + (f"（{'、'.join(extra)}）" if extra else "")
    return c.kind


_SEG_NO = [0.0]


class Engine:
    def __init__(self, project: Project, W: int, H: int, fps: int = 30, preview: bool = False):
        self.p, self.W, self.H, self.fps, self.preview = project, W, H, fps, preview
        self.short = min(W, H)
        self.sources: dict[str, tuple] = {}     # clip id -> (簽名, 來源)
        self.used: set[str] = set()
        self.bg = fx.hex_rgb(project.bg_color)
        self.segmenter = None
        self.may_ask = True                    # 縮圖、示範畫面設 False：缺去背模型就畫沒去背的，不要跳出來問上網
        self._grade_cache = ByteDict(0.20)     # 調好色的照片：只留最近用的（以前一直累積，照片多的影片匯出會吃光記憶體）
        self.prof: dict | None = None          # v4.15：輸出速度報告 {項目: 秒}（None = 不量）
        self.gl = None                         # v4.16：顯示卡算畫面（glcomp.GLCompositor），enable_gl() 打開
        self.gl_failed = False
        self.gl_used = False

    def _prof_add(self, label: str, dt: float):
        if self.prof is not None:
            self.prof[label] = self.prof.get(label, 0.0) + dt

    # ---------------------------------------------------- 顯示卡算畫面（v4.16，只有輸出用）
    def enable_gl(self, allow_preview: bool = False, checked: bool = False) -> bool:
        """輸出時：這台電腦量過顯示卡比較快（或 AV_GL=1）就用 OpenGL 放照片影片、疊畫面。失敗就照舊用 CPU。
        v4.22：預覽也可以用（allow_preview=True，由預覽執行緒自己打開、自己關）。"""
        if (self.preview and not allow_preview) or self.gl is not None or self.gl_failed:
            return self.gl is not None
        try:
            from . import glcomp
            if glcomp.disabled() or not glcomp.available():
                return False
            if os.environ.get("AV_GL") != "1" and not checked:
                from .accel import gl_ok
                if not gl_ok():
                    return False
            self.gl = glcomp.GLCompositor(self.W, self.H)
            self.gl_used = True
        except Exception:
            self.gl = None
        return self.gl is not None

    def _gl_off(self):
        try:
            self.gl.release()
        except Exception:
            pass
        self.gl = None
        self.gl_failed = True

    # ---------------------------------------------------- 畫面
    def frame(self, t: float) -> np.ndarray:
        if self.gl is not None:
            try:
                return self._frame(t, self.gl)
            except Exception:
                import traceback
                traceback.print_exc()
                self._gl_off()                     # 顯示卡出錯：這支影片剩下的都用 CPU
        return self._frame(t, None)

    def frame_yuv(self, t: float) -> bytes:
        """v4.22（F149 第三階段）：輸出用，直接給編碼器 YUV 4:2:0。畫面最後在顯示卡上就在顯示卡上轉格式
        （只拿回一半資料），在 CPU 上就用同一個公式轉。任何錯誤都改回 CPU。"""
        from .glcomp import rgb_to_i420
        if self.gl is not None:
            try:
                r = self._frame(t, self.gl, yuv=True)
                if not isinstance(r, bytes):        # 這格最後在 CPU（例如爆款場景）：送上去轉，比 CPU 轉快
                    self.gl.to_gpu(r)
                    r = self.gl.read_yuv()
                self.gl_yuv = getattr(self, "gl_yuv", 0) + 1
                return r
            except Exception:
                import traceback
                traceback.print_exc()
                self._gl_off()
        return rgb_to_i420(self._frame(t, None))

    def _frame(self, t: float, gl, yuv: bool = False):
        W, H = self.W, self.H
        canvas = np.empty((H, W, 3), np.uint8)
        canvas[:] = self.bg
        self.used = set()
        p = self.p
        st = {"fresh": True}           # 畫布還是只有背景色（上傳顯示卡時用清除就好）

        def on_cpu():
            if gl is not None and gl.where == "gpu":
                gl.to_cpu(canvas)

        def on_gpu():
            if gl.where != "gpu":
                if st["fresh"]:
                    gl.clear(self.bg)
                else:
                    gl.to_gpu(canvas)

        def put(rgb, al, blend):
            from .glcomp import GLLayer
            if gl is not None and gl.where == "gpu" and blend in _GL_BLENDS and rgb.shape[:2] == (H, W):
                gl.draw(GLLayer(rgb, al, _ID23, 1.0, False, None, False, blend))
            else:
                on_cpu()
                fx.composite(canvas, rgb, al, blend, 1.0)
            st["fresh"] = False

        mattes, consumed = _find_mattes(p, t)     # v5.2 軌道遮罩
        for tr in p.visual_order():
            if tr.hidden:
                continue
            tcs = p.track_clips(tr.id)
            early = [n for n in tcs if n.trans_at > 0 and n.trans not in ("", "無") and n.start > t]  # v5.6
            for c in tcs:
                if not (c.start <= t < c.end):
                    continue
                if c.id in consumed:
                    continue                      # 當遮罩用的片段本身不畫
                _t0 = time.perf_counter() if self.prof is not None else 0.0
                if c.kind == "adjust":
                    if gl is not None:
                        # v4.19：只有調色（沒有特效、遮罩、特殊濾鏡）的調整圖層在顯示卡上做
                        ga = self._adjust_gl(c, t)
                        if ga is not None:
                            on_gpu()
                            gl.adjust(ga[0], ga[1])
                            st["fresh"] = False
                            if self.prof is not None:
                                self._prof_add(prof_label(c), time.perf_counter() - _t0)
                            continue
                    try:
                        on_cpu()
                        self._adjust(canvas, c, t)
                        st["fresh"] = False
                    except Exception:
                        import traceback
                        traceback.print_exc()
                    continue
                if c.kind == "card":
                    from . import cards
                    rect = cards.shrink_rect(c.card, t - c.start, c.dur, W, H)
                    if rect:
                        on_cpu()
                        x, y, w, h = rect
                        small = _acc.resize(canvas, (max(2, w), max(2, h)), interpolation=cv2.INTER_AREA)
                        canvas[:] = 0
                        canvas[y:y + small.shape[0], x:x + small.shape[1]] = small[:H - y, :W - x]
                        st["fresh"] = False
                try:
                    lt = t - c.start
                    if c.id in mattes:
                        lay = self.clip_layer(c, t)
                        if lay is not None:
                            ml = self.clip_layer(mattes[c.id], t)
                            put(lay[0], matte_alpha(lay, ml, c.matte, H, W), c.blend)
                        if self.prof is not None:
                            self._prof_add(prof_label(c), time.perf_counter() - _t0)
                        continue
                    # v5.6：轉場可以跨在接縫前面（trans_at）→ 還在播前一段時就開始換成下一段
                    ta, tb, tp = None, c, 0.0          # 前一段、後一段、進度 0~1
                    sp = p.trans_span(c)
                    in_trans = bool(sp and t < sp[1])
                    if in_trans:
                        ta, tp = p.prev_adjacent(c), (t - sp[0]) / max(0.05, sp[1] - sp[0])
                    else:
                        for n in early:
                            s2 = p.trans_span(n)
                            if s2 and s2[0] <= t and n.id not in consumed and p.prev_adjacent(n) is c:
                                in_trans, ta, tb, tp = True, c, n, (t - s2[0]) / max(0.05, s2[1] - s2[0])
                                break
                    sig = any(o is not None and o.sig and o.sig != "無" for o in ((ta, tb) if tb is not c else (c,)))
                    # v4.18：常用轉場也在顯示卡上做（兩段各畫成透明圖層、混合、疊上去）
                    if gl is not None and in_trans and not sig and tb.blend in _GL_BLENDS and tb.trans in _gl_trans():
                        _t1 = time.perf_counter() if self.prof is not None else 0.0
                        lay = self.clip_layer(tb, t, gl=True)
                        if lay is None:
                            continue
                        A = self.clip_layer(ta, t, gl=True) if ta else None
                        on_gpu()
                        gl.transition(tb.trans, A, lay, tp, tb.blend)
                        st["fresh"] = False
                        if self.prof is not None:
                            dt_ = time.perf_counter() - _t1
                            self._prof_add(f"轉場「{tb.trans}」", dt_)
                            _t0 += dt_
                        if self.prof is not None:
                            self._prof_add(prof_label(c), time.perf_counter() - _t0)
                        continue
                    use_gl = gl is not None and not in_trans and not sig and c.blend in _GL_BLENDS
                    lay = self.clip_layer(tb if in_trans else c, t, gl=use_gl)
                    if lay is None:
                        continue
                    if use_gl and not isinstance(lay, tuple):       # GLLayer：顯示卡直接畫
                        on_gpu()
                        gl.draw(lay)
                        st["fresh"] = False
                    else:
                        if sig:
                            from .signature import apply as _sig
                            if tb.sig and tb.sig != "無":
                                lay = _sig(self, tb, max(t, tb.start), lay)
                        if in_trans:
                            _t1 = time.perf_counter() if self.prof is not None else 0.0
                            A = self.clip_layer(ta, t) if ta else None
                            if A and tb is not c and c.sig and c.sig != "無":
                                from .signature import apply as _sig2
                                A = _sig2(self, c, t, A)
                            A = A[:2] if A else None
                            rgb, al = fx.transition(tb.trans, A, lay[:2], tp, W, H)
                            put(rgb, al, tb.blend)
                            if self.prof is not None:
                                dt_ = time.perf_counter() - _t1
                                self._prof_add(f"轉場「{tb.trans}」", dt_)
                                _t0 += dt_                    # 轉場的時間不要再算到片段
                        else:
                            put(lay[0], lay[1], c.blend)
                except Exception:
                    if gl is not None:
                        raise                     # 顯示卡模式出錯：整格改用 CPU 重算
                    import traceback
                    traceback.print_exc()
                if self.prof is not None:
                    self._prof_add(prof_label(c), time.perf_counter() - _t0)
        if getattr(p, "chapter_bar", False):      # v5.2 章節進度條（匯出才有）
            try:
                from . import chapters as _chp
                if getattr(self, "_chap", None) is None:
                    self._chap = (_chp.chapter_list(p), p.duration())
                on_cpu()
                _chp.draw(canvas, t, self._chap[1], self._chap[0])
            except Exception:
                import traceback
                traceback.print_exc()
        out = canvas
        if yuv and gl is not None and gl.where == "gpu":
            out = gl.read_yuv()                    # v4.22：在顯示卡上轉好格式再拿回來
            gl.where = "cpu"                       # 下一格重新開始（畫布用不到了）
        else:
            on_cpu()
        # 關掉沒用到的影片來源
        for cid in list(self.sources):
            if cid not in self.used:
                self.sources.pop(cid)[1].close()
        return out

    def _adjust_gl(self, c: Clip, t: float):
        """v4.19：調整圖層能不能在顯示卡上做 → (grade, 透明度) 或 None"""
        if (c.effect and c.effect != "無") or (c.mask and c.mask != "無"):
            return None
        from .glcomp import grade_of
        lt = t - c.start
        tf = interp_keyframes(c, min(lt, c.dur))
        cc = c
        if c.keyframes:
            import dataclasses
            cc = dataclasses.replace(c, brightness=tf["brightness"], saturation=tf["saturation"], blur=tf["blur"],
                                     filter_amount=tf["filter_amount"])
        g = grade_of(fx.clip_color_params(cc), c, fine=not self.preview)
        if g is None:
            return None
        a = tf["opacity"]
        _, op, _, _ = self._anim(c, lt, dict(tf), 1.0, c.anim_in, c.anim_out)
        return g, a * op

    def _adjust(self, canvas, c: Clip, t: float):
        """調整圖層：把下面所有畫面一起調色 / 套特效。"""
        from . import color
        lt = t - c.start
        tf = interp_keyframes(c, min(lt, c.dur))
        cc = c
        if c.keyframes:
            import dataclasses
            cc = dataclasses.replace(c, brightness=tf["brightness"], saturation=tf["saturation"], blur=tf["blur"],
                                     filter_amount=tf["filter_amount"])
        out = fx.apply_color(canvas.copy(), fx.clip_color_params(cc), t)
        if color.has_grade(c):
            out = color.apply_grade(out, c, fine=not self.preview)
        if c.effect and c.effect != "無":
            out = fx.apply_effect(out, c.effect, lt, c.dur)
        a = tf["opacity"]
        _, op, _, _ = self._anim(c, lt, dict(tf), 1.0, c.anim_in, c.anim_out)
        a *= op
        if c.mask and c.mask != "無":
            m = fx.mask_alpha(canvas.shape[0], canvas.shape[1], c.mask, c.mask_size, c.mask_feather, c.mask_invert)
            fx.composite(canvas, out, (m.astype(np.float32) * a).astype(np.uint8), "一般", 1.0)
        else:
            fx.composite(canvas, out, None, "一般", a)

    def _joint_view(self, c: Clip, lt: float):
        """剪開來的片段、兩半還接在一起：回傳（用原本那一段長度的副本, 在原本那一段的第幾秒）。"""
        from .model import joint_of
        a, b = joint_of(self.p, c)
        if not a and not b:
            return c, lt
        off, full = c.part
        v = copy.copy(c)
        v._full = max(full, off + c.dur)
        v.dur = v._full if b else off + c.dur       # 後半不在了：在自己的結尾做出場
        if v.words and off:
            v.words = [[w[0] + off, *w[1:]] for w in v.words]
        return v, lt + off

    # ---------------------------------------------------- 單一片段
    def clip_layer(self, c: Clip, t: float, gl: bool = False):
        """回傳 (rgb, alpha) 已放到畫布位置；alpha=None 表示整張不透明。
        gl=True：可以的話回傳 glcomp.GLLayer（還沒放到畫布，交給顯示卡放）。"""
        W, H = self.W, self.H
        lt = raw = t - c.start
        if lt < 0:                    # v5.6：轉場跨在接縫前面，這一段還沒正式開始
            lt = 0.0
            raw = max(raw, -self._head_room(c))
        tf = interp_keyframes(c, min(lt, c.dur))
        c0, vt = c, lt                # vt / c.dur：剪開來的片段用「原本那一段」的時間算動態、進出場、場景
        if c.part and (c.joint_in or c.joint_out):
            c, vt = self._joint_view(c, lt)
        opacity = tf["opacity"]
        chars = None
        extra_blur = 0.0
        gl_grade = None

        # ---- 來源圖
        if c.kind == "element":
            from . import elements
            if elements.is_soft(c.elem) and min(W, H) >= 700:
                # 柔和的光效（漏光、散景、極光…）用一半解析度畫再放大：看不出差別，快約 3 倍
                src = elements.render(c.elem, vt, c.dur, W // 2, H // 2, c.accent)
                base = W / max(1, W // 2)
            else:
                src = elements.render(c.elem, vt, c.dur, W, H, c.accent)
                base = 1.0
            if c.anim_in != "無" or c.anim_out != "無":
                tf, opacity, _, extra_blur = self._anim(c, vt, tf, opacity, c.anim_in, c.anim_out)
        elif c.kind == "card":
            from . import cards
            src = cards.render(c.card, vt, c.dur, W, H, c.text, c.accent, "", c.font)
            base = 1.0
        elif c.kind == "text" and textanim.is_char(c.text_in, c.text_out, c.text_loop):
            tf, opacity, _, extra_blur = self._text_anim(c, vt, tf, opacity)
            src = render_text_anim(c, self.short, vt, c.dur)
            base = 1.0
        elif c.kind == "text":
            tf, opacity, chars, extra_blur = self._text_anim(c, vt, tf, opacity)
            if c.text_in == "逐字跳色":
                src = render_text(c, self.short, None, hl=self._word_progress(c, vt))
            else:
                src = render_text(c, self.short, chars)
            if c.text_in == "卡拉OK填色":
                import dataclasses
                hi_col = c.hl_color if c.hl_color.upper() != c.color.upper() else "#FFFFFF"
                hi = render_text(dataclasses.replace(c, color=hi_col, glow=c.glow), self.short)
                if hi.shape == src.shape:
                    src = self._karaoke_fill(c, vt, src, hi)
            base = 1.0
        elif c.kind in ("photo", "video") and c.scene and c.scene != "無":
            from . import scenes
            src = scenes.render(self, c, vt)
            base = 1.0
        elif c.kind == "color":
            src = np.empty((32, 32, 3), np.uint8)
            src[:] = fx.hex_rgb(c.fill_color)
            base = max(W, H) / 32
        else:
            from .signature import freeze_time
            src, base = self._picture(c0, raw if raw < 0 else freeze_time(c0, lt))
        if src is None:
            return None
        if c.kind in ("video", "photo") and c.face_mosaic not in ("", "無") and c.face_track:
            bx = face_boxes_at(c0, lt)
            if bx:
                src = apply_face_mosaic(src, bx, c.face_mosaic)
        if c.kind in ("video", "photo", "color") and (c.anim_in != "無" or c.anim_out != "無"):
            tf, opacity, _, b2 = self._anim(c, vt, tf, opacity, c.anim_in, c.anim_out)
            extra_blur = max(extra_blur, b2)

        # ---- 裁切 / 翻轉
        if c.kind in ("video", "photo") and (c.crop_l or c.crop_t or c.crop_r or c.crop_b):
            h, w = src.shape[:2]
            x0, x1 = int(w * c.crop_l), int(w * (1 - c.crop_r))
            y0, y1 = int(h * c.crop_t), int(h * (1 - c.crop_b))
            if x1 - x0 > 4 and y1 - y0 > 4:
                src = src[y0:y1, x0:x1]
        if c.flip_h:
            src = src[:, ::-1]
        if c.flip_v:
            src = src[::-1]

        # ---- 透明
        alpha = None
        if src.shape[2] == 4:
            alpha = np.ascontiguousarray(src[:, :, 3])
            rgb = np.ascontiguousarray(src[:, :, :3])
        else:
            rgb = np.ascontiguousarray(src)

        # ---- 調色 / 特效 / 去背（文字不調色）
        if c.kind in ("video", "photo", "color"):
            cc = c
            if c.keyframes:
                import dataclasses
                cc = dataclasses.replace(c, brightness=tf["brightness"], saturation=tf["saturation"], blur=tf["blur"],
                                         filter_amount=tf["filter_amount"])
            prm = fx.clip_color_params(cc)
            from . import color as _color
            # 照片（畫面不會變）：調色結果算一次就記住，不用每一格重算
            ckey = None
            # 關鍵影格只動位置/大小/旋轉/透明（範本的運鏡）也可以記住；有調亮度、飽和、模糊、濾鏡強度才每格重算
            if c.kind == "photo" and not c.grain and c.scene in ("", "無") and \
                    not any(k_ in kf for kf in c.keyframes for k_ in _KF_COLOR):
                ckey = (c.id, rgb.shape, repr(prm), c.sky, repr(c.curves), repr(c.hsl), repr(c.wheels), c.lut,
                        round(c.lut_amount, 3), repr(c.match), round(c.beauty_smooth, 3), round(c.beauty_white, 3),
                        source_path(c), self.preview, c.flip_h, c.flip_v, c.crop_l, c.crop_t, c.crop_r, c.crop_b,
                        c.face_mosaic, len(c.face_track))
                hit = self._grade_cache.get(c.id)
                if hit and hit[0] == ckey:
                    rgb = hit[1]
                    ckey = "hit"
            if ckey != "hit" and gl and self.gl is not None and c.kind == "video" and not c.sky \
                    and not (c.person_fx and c.person_fx != "無") \
                    and not (c.effect and c.effect != "無") and not c.chroma and not c.bg_remove and not c.mosaic \
                    and extra_blur <= 0.3 and (fx.needs_color(prm) or _color.has_grade(c)):
                from .glcomp import grade_of
                gl_grade = grade_of(prm, c, not self.preview)              # v4.18：影片每格的調色交給顯示卡（做不到的回傳 None）
                if gl_grade is not None:
                    ckey = "hit"
            if ckey != "hit":
                rgb = fx.apply_color(rgb, prm, t)
                if c.sky:
                    rgb = _color.apply_sky(rgb, c.sky, lt if c.kind == "video" else 0.0)
                if _color.has_grade(c):
                    rgb = _color.apply_grade(rgb, c, fine=not self.preview)
                if ckey is not None:
                    self._grade_cache[c.id] = (ckey, rgb)
            # ---- AI 3D 照片（遠近分開移動）
            if c.kind == "photo" and c.photo3d and c.photo3d != "無":
                try:
                    from .ai3d import depth_for, photo3d
                    dep = depth_for(source_path(c), rgb)
                    if dep is not None:
                        rgb = photo3d(rgb, dep, c.photo3d, vt / max(0.05, getattr(c, "_full", c.dur)), c.photo3d_amount)
                except Exception as ex:
                    from . import ai3d as _a3
                    _a3.LAST_ERROR[0] = f"photo3d: {type(ex).__name__}: {ex}"[:300]
            # ---- AI 人物特效
            if c.person_fx and c.person_fx != "無" and c.kind in ("video", "photo"):
                try:
                    from .ai3d import person_fx
                    pm = None
                    if c.kind == "photo" and (c.photo3d in ("", "無")):
                        hit = getattr(self, "_pcache", {}).get(c.id)
                        if hit and hit[0] == rgb.shape:
                            pm = hit[1]
                    if pm is None:
                        pm = self._segment(rgb, c if c.kind == "video" else None, lt)
                        if c.kind == "photo" and pm is not None:
                            if not hasattr(self, "_pcache"):
                                self._pcache = ByteDict(0.05)
                            self._pcache[c.id] = (rgb.shape, pm)
                    if pm is not None:
                        rgb = person_fx(rgb, pm, c.person_fx, lt, c.person_color)
                except Exception:
                    pass
            if c.effect and c.effect != "無":
                rgb = fx.apply_effect(rgb, c.effect, vt, c.dur)
            if c.chroma:
                a2 = fx.chroma_alpha(rgb, c.chroma_color, c.chroma_tol)
                alpha = a2 if alpha is None else np.minimum(alpha, a2)
            if c.bg_remove:
                a2 = self._segment(rgb, c if c.kind == "video" else None, lt)
                if a2 is not None:
                    alpha = a2 if alpha is None else np.minimum(alpha, a2)
            if c.mask and c.mask != "無":
                h0, w0 = rgb.shape[:2]
                mk = fx.mask_alpha(h0, w0, c.mask, c.mask_size, c.mask_feather, c.mask_invert)
                alpha = mk if alpha is None else np.minimum(alpha, mk)
            if c.mosaic:
                h, w = rgb.shape[:2]
                k = max(6, w // 40)
                rgb = _acc.resize(_acc.resize(rgb, (max(1, w // k), max(1, h // k)), interpolation=cv2.INTER_AREA),
                                 (w, h), interpolation=cv2.INTER_NEAREST)
        if extra_blur > 0.3:
            rgb = _acc.GaussianBlur(rgb, (0, 0), extra_blur)
            if alpha is not None:
                alpha = _acc.GaussianBlur(alpha, (0, 0), extra_blur)

        # ---- 位置、大小、旋轉、動態
        scale, rot, x, y = tf["scale"], tf["rotation"], tf["x"], tf["y"]
        mz, mx, my, mr = self._motion(c, vt)
        scale *= mz
        x += mx
        y += my
        rot += mr
        h, w = rgb.shape[:2]
        s = base * scale
        cx, cy = W / 2 + x * W, H / 2 + y * H
        M = cv2.getRotationMatrix2D((w / 2, h / 2), -rot, s)
        M[0, 2] += cx - w / 2
        M[1, 2] += cy - h / 2

        opaque = alpha is None
        identity = (abs(M[0, 0] - 1) < 1e-4 and abs(M[1, 1] - 1) < 1e-4 and abs(M[0, 1]) < 1e-6
                    and abs(M[0, 2]) < 0.5 and abs(M[1, 2]) < 0.5 and (w, h) == (W, H))
        # 不透明、沒旋轉、而且蓋滿整個畫面：邊緣用延伸，不要產生半透明的暗邊
        covers = False
        if opaque and abs(rot % 360) < 1e-6:
            x0, y0 = M[0, 2], M[1, 2]
            x1, y1 = x0 + w * M[0, 0], y0 + h * M[1, 1]
            covers = x0 <= 1.5 and y0 <= 1.5 and x1 >= W - 1.5 and y1 >= H - 1.5
        # 動態模糊要不要做（動得很快才做）：先算好，顯示卡模式遇到要做的格子就交回 CPU
        mb = None
        if c.kind in ("video", "photo") and c.keyframes and c.motion_blur and lt > 0.0:
            pv = interp_keyframes(c, max(0.0, min(lt, c.dur) - 1.0 / 30))
            dx, dy = (x - pv["x"]) * W, (y - pv["y"]) * H
            dz = tf["scale"] / max(1e-3, pv["scale"]) - 1
            if abs(dz) > 0.006 or dx * dx + dy * dy > 4:
                mb = (dx, dy, dz)
        bfill = c.fit == "模糊背景" and c.kind in ("video", "photo") and c.scene in ("", "無") and not (covers or identity)
        # v4.19：模糊背景也可以在顯示卡上疊（底圖 CPU 算一次、照片記住；不透明、一般混合、沒有顯示卡調色才做）
        bf_ok = not bfill or (opacity >= 0.999 and c.blend == "一般" and gl_grade is None)
        if gl and (not identity or gl_grade is not None) and self.gl is not None and max(h, w) <= self.gl.max_tex \
                and mb is None and bf_ok:
            from .glcomp import GLLayer
            L = GLLayer(rgb, alpha, M, opacity, covers or identity, c.id, s < 0.6, c.blend, gl_grade)
            if bfill:
                L.under = GLLayer(self._blur_fill(c, rgb, copy=False), None, _ID23, 1.0, True, c.id + "|bf", False)
            return L
        if gl_grade is not None:                     # 最後還是 CPU 畫：調色也在 CPU 做
            rgb = fx.apply_color(rgb, prm, t)
            if _color.has_grade(c):
                rgb = _color.apply_grade(rgb, c, fine=not self.preview)
        if identity:
            out_rgb = rgb
            out_a = alpha
        elif covers:
            interp = cv2.INTER_AREA if s < 0.6 else cv2.INTER_LINEAR
            out_rgb = _acc.warpAffine(rgb, M, (W, H), flags=interp, borderMode=cv2.BORDER_REPLICATE)
            out_a = None
        else:
            interp = cv2.INTER_AREA if s < 0.6 else cv2.INTER_LINEAR
            out_rgb = _acc.warpAffine(rgb, M, (W, H), flags=interp, borderMode=cv2.BORDER_CONSTANT)
            src_a = alpha if alpha is not None else np.full((h, w), 255, np.uint8)
            out_a = _acc.warpAffine(src_a, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                                   borderValue=0)
            # 完全蓋滿畫面又不透明：不用 alpha
            if opaque and rot % 360 == 0 and out_a.min() == 255:
                out_a = None
        # ---- 動態模糊：關鍵影格動得很快時（甩入、衝擊推近），畫面跟著拉出殘影，比較有專業感
        if mb is not None:
            from .fx3 import dir_blur, zoom_blur
            dx, dy, dz = mb
            k = 0.9 * c.motion_blur
            if abs(dz) > 0.006:
                out_rgb = zoom_blur(out_rgb, min(0.25, abs(dz) * 2.2 * k), cx, cy, 4 if self.preview else 6)
            if dx * dx + dy * dy > 4:
                out_rgb = dir_blur(out_rgb, dx * 1.6 * k, dy * 1.6 * k, 4 if self.preview else None)
                if out_a is not None:
                    out_a = dir_blur(out_a, dx * 1.6 * k, dy * 1.6 * k, 4)
        # ---- 模糊背景：直式照片放在橫式畫面（或反過來）時，空白的地方用同一張放大模糊填滿（剪映「背景模糊」）
        if c.fit == "模糊背景" and c.kind in ("video", "photo") and out_a is not None and c.scene in ("", "無"):
            bg = self._blur_fill(c, rgb)
            fx.composite(bg, out_rgb, out_a, "一般", 1.0)
            out_rgb, out_a = bg, None
        if opacity < 0.999:
            if out_a is None:
                out_a = np.full((H, W), int(255 * max(0, opacity)), np.uint8)
            else:
                out_a = (out_a.astype(np.float32) * max(0.0, opacity)).astype(np.uint8)
        return out_rgb, out_a, opacity

    def _blur_fill(self, c: Clip, rgb, copy: bool = True):
        """模糊背景用的底圖：放大蓋滿整個畫面、很大的模糊、稍微變暗。照片算一次記住（回傳複本，可直接畫上去）。"""
        W, H = self.W, self.H
        cache = getattr(self, "_bfill", None)
        if cache is None:
            cache = self._bfill = ByteDict(0.08)
        key = (rgb.shape, W, H, id(rgb) if c.kind == "video" else 0)
        hit = cache.get(c.id)
        if c.kind == "photo" and hit and hit[0] == key:
            return hit[1].copy() if copy else hit[1]
        h, w = rgb.shape[:2]
        k = max(W / max(1, w), H / max(1, h)) * 1.08
        sw, sh = max(W, int(w * k + 0.5)), max(H, int(h * k + 0.5))
        small = _acc.resize(rgb, (max(2, sw // 6), max(2, sh // 6)), interpolation=cv2.INTER_AREA)
        small = _acc.GaussianBlur(small, (0, 0), max(1.5, min(W, H) / 6 * 0.05))
        big = _acc.resize(small, (sw, sh), interpolation=cv2.INTER_LINEAR)
        x0, y0 = (sw - W) // 2, (sh - H) // 2
        bg = np.ascontiguousarray(big[y0:y0 + H, x0:x0 + W])
        bg = cv2.convertScaleAbs(bg, alpha=0.72, beta=6)
        if c.kind == "photo":
            cache[c.id] = (key, bg)
            return bg.copy() if copy else bg
        return bg

    def _head_room(self, c: Clip) -> float:
        """影片在這一段開頭以前還有幾秒可以用（剪掉的前面）；轉場先開始時就會動，不會停住。"""
        if c.kind != "video" or c.freeze or c.reverse or c.speed_curve or (c.scene and c.scene != "無"):
            return 0.0
        path, start, speed, pretimed = video_route(c, self.preview)
        return 0.0 if pretimed else max(0.0, start / max(0.01, speed))

    def _picture(self, c: Clip, lt: float):
        W, H = self.W, self.H
        vw, vh = media_dims(c)
        if c.fit in ("完整顯示", "模糊背景"):
            base_fit = min(W / vw, H / vh)
        elif c.fit == "原尺寸":
            base_fit = self.short / 1080          # 以 1080p 為基準的原始像素大小
        else:
            base_fit = max(W / vw, H / vh)
        zmax = max([c.scale] + [k.get("scale", 1) for k in c.keyframes] + [1.0])
        if c.motion and c.motion != "無":
            zmax *= 1 + c.motion_amount
        zmax = min(2.0, max(1.0, zmax))
        dw = max(2, int(vw * base_fit * zmax) // 2 * 2)
        dh = max(2, int(vh * base_fit * zmax) // 2 * 2)
        if self.preview:
            dw, dh = min(dw, W * 2), min(dh, H * 2)
        if c.kind == "photo":
            img = load_picture(source_path(c), max(dw, dh))
            ih, iw = img.shape[:2]
            return img, (vw * base_fit) / iw
        # 影片
        if c.freeze:
            img = frozen_frame(source_path(c), round(c.src_in, 2), max(dw, dh))
            ih, iw = img.shape[:2]
            return img, (vw * base_fit) / iw
        path, start, speed, pretimed = video_route(c, self.preview)
        curve = bool(c.speed_curve) and not pretimed
        sig = (path, round(start, 3), round(speed, 4), dw, dh, repr(c.speed_curve) if curve else "",
               bool(getattr(c, "deflicker", False)))
        ent = self.sources.get(c.id)
        src = None
        if ent and ent[0] == sig:
            src = ent[1]
            if lt < src.pos() - 0.06 or lt > src.pos() + 2.0:
                src.close()
                src = None
        elif ent:
            ent[1].close()
        if src is None:
            lt0 = lt if lt < 0 else max(0.0, lt)      # 小於 0：轉場先開始（_head_room 保證前面有畫面）
            if curve:
                src = CurveSource(c, path, dw, dh, lt0, self.fps)
            else:
                src = VideoSource(path, start + lt0 * speed, speed, self.fps, dw, dh, lt0,
                                  deflicker=bool(getattr(c, "deflicker", False)))
            self.sources[c.id] = (sig, src)
        self.used.add(c.id)
        return src.get(lt), (vw * base_fit) / dw

    def _motion(self, c: Clip, lt: float):
        m = c.motion
        if not m or m == "無":
            return 1.0, 0.0, 0.0, 0.0
        a = c.motion_amount
        p = max(0.0, min(1.0, lt / max(0.1, getattr(c, "_full", c.dur))))
        p = p * p * (3 - 2 * p) * 0.5 + p * 0.5
        if m == "慢慢放大":
            return 1 + a * p, 0, 0, 0
        if m == "慢慢縮小":
            return 1 + a * (1 - p), 0, 0, 0
        if m in ("左移", "右移"):
            d = (0.5 - p) * a * (1 if m == "左移" else -1)
            return 1 + a, d, 0, 0
        if m in ("上移", "下移"):
            d = (0.5 - p) * a * (1 if m == "上移" else -1)
            return 1 + a, 0, d, 0
        if m == "左上放大":
            return 1 + a * p, a * p * 0.3, a * p * 0.3, 0
        if m == "右下放大":
            return 1 + a * p, -a * p * 0.3, -a * p * 0.3, 0
        if m == "搖晃":
            return 1 + a * 0.5, 0, 0, math.sin(lt * 2.2) * a * 20
        if m == "呼吸":
            return 1 + a * 0.3 * (1 + math.sin(lt * 2.5)) / 2, 0, 0, 0
        return 1.0, 0.0, 0.0, 0.0

    @staticmethod
    def _karaoke_chars(c: Clip, lt: float, n: int) -> float:
        """卡拉OK填色：現在唱到第幾個字（含小數，字裡面也會一點一點填）。有逐字時間就照唱的時間走。"""
        marks = sorted((float(t), int(k)) for t, k in (c.words or []))
        if not marks:
            return n * max(0.0, min(1.0, lt / max(0.3, c.dur * 0.92)))
        prev_k = 0
        for i, (t0, k) in enumerate(marks):
            t1 = marks[i + 1][0] if i + 1 < len(marks) else min(c.dur, t0 + 0.8)
            if lt < t0:
                return float(prev_k)
            if lt < t1:
                span = max(0.08, min(t1 - t0, 1.2))      # 一個字最多填 1.2 秒（後面是換氣）
                return prev_k + (k - prev_k) * min(1.0, (lt - t0) / span)
            prev_k = k
        return float(prev_k)

    def _karaoke_fill(self, c: Clip, lt: float, src, hi):
        """照每一行、每個字的位置往右填色（多行時一行唱完換下一行）。"""
        from .text import char_layout
        try:
            Wt, Ht, size, chars = char_layout(c, self.short)
        except Exception:
            chars = []
        out = src.copy()
        if not chars or (Ht, Wt) != src.shape[:2]:
            prog = max(0.0, min(1.0, lt / max(0.3, c.dur * 0.92)))
            cut = int(src.shape[1] * prog)
            out[:, :cut] = hi[:, :cut]
            return out
        prog = self._karaoke_chars(c, lt, len(chars))
        H_, W_ = src.shape[:2]
        lines = sorted({li for _, _, _, li in chars})
        cys = {li: next(cy for _, _, cy, l2 in chars if l2 == li) for li in lines}
        for idx, li in enumerate(lines):
            y0 = 0 if idx == 0 else int((cys[lines[idx - 1]] + cys[li]) / 2)
            y1 = H_ if idx == len(lines) - 1 else int((cys[li] + cys[lines[idx + 1]]) / 2)
            js = [j for j, ch in enumerate(chars) if ch[3] == li]
            cut = 0.0
            for j in js:
                f_ = max(0.0, min(1.0, prog - j))
                if f_ <= 0:
                    break
                cx = chars[j][1]
                nxt = chars[j + 1][1] if j + 1 < len(chars) and chars[j + 1][3] == li else None
                w_ = (nxt - cx) if nxt is not None else size * 0.95
                left = cx - w_ / 2
                cut = left + w_ * f_ if f_ < 1 else (cx + w_ / 2 if nxt is None else (cx + nxt) / 2)
                if f_ >= 1 and nxt is None:
                    cut = W_
            ci = int(max(0, min(W_, cut)))
            if ci > 0:
                out[y0:y1, :ci] = hi[y0:y1, :ci]
        return out

    def _word_progress(self, c: Clip, lt: float) -> int:
        """逐字跳色：現在唱到第幾個字。"""
        n = len(c.text.replace("\n", ""))
        if c.words:
            k = 0
            for t0, idx in c.words:
                if lt >= t0:
                    k = idx
            return k
        return int(n * min(1.0, lt / max(0.3, c.dur * 0.9))) + (1 if lt > 0.05 else 0)

    def _anim(self, c, lt, tf, opacity, a_in, a_out):
        """影片、照片、貼圖的進出場動畫（和文字共用效果）。"""
        tf = dict(tf)
        blur = 0.0
        d_in = min(0.6, c.dur / 3)
        d_out = min(0.5, c.dur / 3)
        if a_in and a_in != "無" and lt < d_in:
            e = fx.ease(lt / d_in)
            opacity *= e
            tf = _apply_text_move(tf, a_in, 1 - e)
            if a_in == "模糊淡入":
                blur = (1 - e) * 12
        out_t = c.dur - lt
        if a_out and a_out != "無" and out_t < d_out:
            e = fx.ease(out_t / d_out)
            opacity *= e
            tf = _apply_text_move(tf, a_out.replace("出", "入").replace("消失", "出現"), 1 - e, out=True)
            if a_out == "模糊淡出":
                blur = (1 - e) * 12
        return tf, opacity, None, blur

    def _text_anim(self, c: Clip, lt: float, tf: dict, opacity: float):
        tf = dict(tf)
        chars = None
        blur = 0.0
        d_in = min(0.6, c.dur / 3)
        d_out = min(0.5, c.dur / 3)
        if c.text_in in ("卡拉OK填色", "逐字跳色"):
            if lt < 0.25:
                opacity *= lt / 0.25
        elif c.text_in in ("打字機", "逐字出現"):
            span = min(max(0.6, len(c.text) * 0.08), c.dur * 0.6)
            if lt < span:
                chars = max(0, int(len(c.text) * lt / span))
        elif c.text_in != "無" and c.text_in not in textanim.CHAR_IN and lt < d_in:
            e = fx.ease(lt / d_in)
            opacity *= e
            tf = _apply_text_move(tf, c.text_in, 1 - e)
            if c.text_in in ("模糊淡入", "拉近"):
                blur = (1 - e) * 12
        out_t = c.dur - lt
        if c.text_out != "無" and c.text_out not in textanim.CHAR_OUT and out_t < d_out:
            e = fx.ease(out_t / d_out)
            opacity *= e
            tf = _apply_text_move(tf, c.text_out.replace("出", "入").replace("消失", "出現"), 1 - e, out=True)
            if c.text_out == "模糊淡出":
                blur = (1 - e) * 12
        return tf, opacity, chars, blur

    def _segment(self, rgb, clip=None, lt=0.0):
        if clip is not None:
            try:
                from .ai_local import VideoMatter, has_model
                if has_model("rvm"):
                    if not hasattr(self, "_matters"):
                        self._matters = {}
                    vm = self._matters.get(clip.id)
                    if vm is None:
                        vm = self._matters[clip.id] = VideoMatter()
                    return vm.mask(rgb, lt)
            except Exception:
                pass
        if self.segmenter is None:
            from . import netgate
            from .ai_local import PersonSegmenter, has_model
            if not has_model("u2netp") and (not self.may_ask or time.time() < _SEG_NO[0]):
                return None
            try:
                self.segmenter = PersonSegmenter()
            except netgate.Busy:
                return None
            except netgate.Refused:
                _SEG_NO[0] = time.time() + 600         # 說了不要：十分鐘內畫面重畫不再問
                return None
            except Exception:
                self.segmenter = False
        if not self.segmenter:
            return None
        try:
            return self.segmenter.mask(rgb)
        except Exception:
            return None

    def close(self):
        if self.gl is not None:
            self._gl_off()
            self.gl_failed = False
        for _, s in self.sources.values():
            s.close()
        self.sources.clear()


def _apply_text_move(tf, name, k, out=False):
    """k = 1 時在最遠的位置，0 時在原位。"""
    tf = dict(tf)
    if name in ("左滑入",):
        tf["x"] -= 0.35 * k
    elif name == "右滑入":
        tf["x"] += 0.35 * k
    elif name == "上滑入":
        tf["y"] -= 0.25 * k
    elif name == "下滑入":
        tf["y"] += 0.25 * k
    elif name == "彈出":
        tf["scale"] *= (0.3 + 0.7 * (1 - k)) if not out else (1 - 0.7 * k)
        if not out and k < 0.3:
            tf["scale"] *= 1 + 0.12 * math.sin((0.3 - k) / 0.3 * math.pi)
    elif name == "放大出現":
        tf["scale"] *= 0.5 + 0.5 * (1 - k)
    elif name == "縮小出現":
        tf["scale"] *= 1 + 0.8 * k
    elif name == "旋轉進入":
        tf["rotation"] += 180 * k
        tf["scale"] *= 0.4 + 0.6 * (1 - k)
    elif name == "甩入":
        tf["x"] += 0.45 * k
        tf["rotation"] -= 35 * k
    elif name == "彈跳落下":
        p = 1 - k
        n1, d1 = 7.5625, 2.75
        if p < 1 / d1:
            b = n1 * p * p
        elif p < 2 / d1:
            q = p - 1.5 / d1
            b = n1 * q * q + 0.75
        elif p < 2.5 / d1:
            q = p - 2.25 / d1
            b = n1 * q * q + 0.9375
        else:
            q = p - 2.625 / d1
            b = n1 * q * q + 0.984375
        tf["y"] -= 0.45 * (1 - b)
    elif name == "拉近":
        tf["scale"] *= 1 + 2.0 * k
    elif name == "滾入":
        tf["x"] -= 0.5 * k
        tf["rotation"] -= 360 * k
    return tf


def _unused():
    pass


def thumbnail_strip(c: Clip, w: int, h: int, n: int) -> list[np.ndarray]:
    """時間軸上的縮圖。"""
    out = []
    if c.kind == "photo":
        img = load_picture(c.path, 400)
        from mvmaker.media import fit_cover
        out = [fit_cover(img[:, :, :3], w, h)] * n
    elif c.kind == "video":
        from mvmaker.media import fit_cover
        for i in range(n):
            t = c.src_in + (i + 0.5) / n * c.src_span()
            f = video_frame(source_path(c) if not c.reverse else c.path, t, 320)
            out.append(fit_cover(f, w, h) if f is not None else np.zeros((h, w, 3), np.uint8))
    return out


def clip_geometry(eng: "Engine", c: Clip, t: float):
    """片段在畫布上的位置：(中心x, 中心y, 寬, 高, 旋轉角度)，單位是畫布像素。給預覽畫面的拖曳框用。"""
    W, H = eng.W, eng.H
    lt = max(0.0, min(t - c.start, c.dur))
    tf = interp_keyframes(c, lt)
    if c.kind == "text":
        tf, _, _, _ = eng._text_anim(c, lt, tf, 1.0)
        a = render_text(c, eng.short)
        w, h = a.shape[1], a.shape[0]
        base = 1.0
    elif c.kind in ("element", "card"):
        w, h = W, H
        base = 1.0
    elif c.kind == "color":
        w = h = 32
        base = max(W, H) / 32
    elif c.kind == "adjust":
        return (W / 2, H / 2, W, H, 0.0)
    else:
        vw, vh = media_dims(c)
        if c.fit in ("完整顯示", "模糊背景"):
            base = min(W / vw, H / vh)
        elif c.fit == "原尺寸":
            base = eng.short / 1080
        else:
            base = max(W / vw, H / vh)
        w = vw * (1 - c.crop_l - c.crop_r)
        h = vh * (1 - c.crop_t - c.crop_b)
    mz, mx, my, mr = eng._motion(c, lt)
    s = base * tf["scale"] * mz
    return (W / 2 + (tf["x"] + mx) * W, H / 2 + (tf["y"] + my) * H, w * s, h * s, tf["rotation"] + mr)
