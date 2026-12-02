"""合成引擎：依時間把所有軌道疊成一張畫面。預覽和輸出共用。"""
from __future__ import annotations

import math
import os
import subprocess
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageOps

from mvmaker.media import tool, popen, probe, video_frame
from . import fx
from .model import Clip, Project, interp_keyframes
from .text import render_text

try:
    import pillow_heif  # noqa
    pillow_heif.register_heif_opener()
except Exception:
    pass


# ---------------------------------------------------------------- 讀檔
@lru_cache(maxsize=48)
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


@lru_cache(maxsize=64)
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


def source_path(c: Clip) -> str:
    """防手震或倒轉處理過的檔案優先。"""
    from . import proxy
    if c.kind == "video":
        if c.reverse:
            rp = proxy.existing(proxy.reverse_key(c))
            if rp:
                return rp
        if c.stabilized and os.path.exists(c.stabilized):
            return c.stabilized
    return c.path


def reverse_ready(c: Clip) -> bool:
    from . import proxy
    return bool(proxy.existing(proxy.reverse_key(c)))


HWACCEL = os.name == "nt"        # 大影片（2K 以上）用顯示卡解碼；不支援時 ffmpeg 會自動改用 CPU


class VideoSource:
    """用 ffmpeg 依序讀影片畫面（已經套用速度）。"""

    def __init__(self, path, src_start, speed, fps, w, h, lt0):
        self.w, self.h, self.fps, self.lt0 = w, h, fps, lt0
        vf = f"setpts=(PTS-STARTPTS)/{max(0.01, speed):.4f},fps={fps},scale={w}:{h}:flags=bilinear"
        hw = ["-hwaccel", "auto"] if HWACCEL and probe(path)["width"] * probe(path)["height"] > 2_500_000 else []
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


# ---------------------------------------------------------------- 引擎
class Engine:
    def __init__(self, project: Project, W: int, H: int, fps: int = 30, preview: bool = False):
        self.p, self.W, self.H, self.fps, self.preview = project, W, H, fps, preview
        self.short = min(W, H)
        self.sources: dict[str, tuple] = {}     # clip id -> (簽名, 來源)
        self.used: set[str] = set()
        self.bg = fx.hex_rgb(project.bg_color)
        self.segmenter = None

    # ---------------------------------------------------- 畫面
    def frame(self, t: float) -> np.ndarray:
        W, H = self.W, self.H
        canvas = np.empty((H, W, 3), np.uint8)
        canvas[:] = self.bg
        self.used = set()
        p = self.p
        for tr in p.visual_order():
            if tr.hidden:
                continue
            for c in p.track_clips(tr.id):
                if not (c.start <= t < c.end):
                    continue
                try:
                    lay = self.clip_layer(c, t)
                    if lay is None:
                        continue
                    lt = t - c.start
                    if c.trans and c.trans != "無" and lt < c.trans_dur:
                        prev = p.prev_adjacent(c)
                        A = self.clip_layer(prev, t) if prev else None
                        A = A[:2] if A else None
                        rgb, al = fx.transition(c.trans, A, lay[:2], lt / max(0.05, c.trans_dur), W, H)
                        fx.composite(canvas, rgb, al, c.blend, 1.0)
                    else:
                        fx.composite(canvas, lay[0], lay[1], c.blend, 1.0)
                except Exception:
                    import traceback
                    traceback.print_exc()
        # 關掉沒用到的影片來源
        for cid in list(self.sources):
            if cid not in self.used:
                self.sources.pop(cid)[1].close()
        return canvas

    # ---------------------------------------------------- 單一片段
    def clip_layer(self, c: Clip, t: float):
        """回傳 (rgb, alpha) 已放到畫布位置；alpha=None 表示整張不透明。"""
        W, H = self.W, self.H
        lt = t - c.start
        tf = interp_keyframes(c, min(lt, c.dur))
        opacity = tf["opacity"]
        chars = None
        extra_blur = 0.0

        # ---- 來源圖
        if c.kind == "text":
            tf, opacity, chars, extra_blur = self._text_anim(c, lt, tf, opacity)
            src = render_text(c, self.short, chars)
            if c.text_in == "卡拉OK填色":
                import dataclasses
                hi_col = "#FFFFFF" if c.color.upper() in ("#E8B84A", "#FFE14D") else "#E8B84A"
                hi = render_text(dataclasses.replace(c, color=hi_col, glow=c.glow), self.short)
                if hi.shape == src.shape:
                    prog = max(0.0, min(1.0, lt / max(0.3, c.dur * 0.92)))
                    cut = int(src.shape[1] * prog)
                    src = src.copy()
                    src[:, :cut] = hi[:, :cut]
            base = 1.0
        elif c.kind == "color":
            src = np.empty((32, 32, 3), np.uint8)
            src[:] = fx.hex_rgb(c.fill_color)
            base = max(W, H) / 32
        else:
            src, base = self._picture(c, lt)
        if src is None:
            return None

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
            prm = fx.clip_color_params(c)
            rgb = fx.apply_color(rgb, prm, t)
            if c.effect and c.effect != "無":
                rgb = fx.apply_effect(rgb, c.effect, lt, c.dur)
            if c.chroma:
                a2 = fx.chroma_alpha(rgb, c.chroma_color, c.chroma_tol)
                alpha = a2 if alpha is None else np.minimum(alpha, a2)
            if c.bg_remove:
                a2 = self._segment(rgb)
                if a2 is not None:
                    alpha = a2 if alpha is None else np.minimum(alpha, a2)
            if c.mask and c.mask != "無":
                h0, w0 = rgb.shape[:2]
                mk = fx.mask_alpha(h0, w0, c.mask, c.mask_size, c.mask_feather, c.mask_invert)
                alpha = mk if alpha is None else np.minimum(alpha, mk)
            if c.mosaic:
                h, w = rgb.shape[:2]
                k = max(6, w // 40)
                rgb = cv2.resize(cv2.resize(rgb, (max(1, w // k), max(1, h // k)), interpolation=cv2.INTER_AREA),
                                 (w, h), interpolation=cv2.INTER_NEAREST)
        if extra_blur > 0.3:
            rgb = cv2.GaussianBlur(rgb, (0, 0), extra_blur)
            if alpha is not None:
                alpha = cv2.GaussianBlur(alpha, (0, 0), extra_blur)

        # ---- 位置、大小、旋轉、動態
        scale, rot, x, y = tf["scale"], tf["rotation"], tf["x"], tf["y"]
        mz, mx, my, mr = self._motion(c, lt)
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
        if identity:
            out_rgb = rgb
            out_a = alpha
        elif covers:
            interp = cv2.INTER_AREA if s < 0.6 else cv2.INTER_LINEAR
            out_rgb = cv2.warpAffine(rgb, M, (W, H), flags=interp, borderMode=cv2.BORDER_REPLICATE)
            out_a = None
        else:
            interp = cv2.INTER_AREA if s < 0.6 else cv2.INTER_LINEAR
            out_rgb = cv2.warpAffine(rgb, M, (W, H), flags=interp, borderMode=cv2.BORDER_CONSTANT)
            src_a = alpha if alpha is not None else np.full((h, w), 255, np.uint8)
            out_a = cv2.warpAffine(src_a, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                                   borderValue=0)
            # 完全蓋滿畫面又不透明：不用 alpha
            if opaque and rot % 360 == 0 and out_a.min() == 255:
                out_a = None
        if opacity < 0.999:
            if out_a is None:
                out_a = np.full((H, W), int(255 * max(0, opacity)), np.uint8)
            else:
                out_a = (out_a.astype(np.float32) * max(0.0, opacity)).astype(np.uint8)
        return out_rgb, out_a, opacity

    def _picture(self, c: Clip, lt: float):
        W, H = self.W, self.H
        vw, vh = media_dims(c)
        if c.fit == "完整顯示":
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
            img = load_picture(c.path, max(dw, dh))
            ih, iw = img.shape[:2]
            return img, (vw * base_fit) / iw
        # 影片
        if c.freeze:
            img = frozen_frame(source_path(c), round(c.src_in, 2), max(dw, dh))
            ih, iw = img.shape[:2]
            return img, (vw * base_fit) / iw
        path = source_path(c)
        if c.reverse and path != c.path:
            # 倒轉檔是整段反過來的：從尾巴往前
            start = 0.0
        else:
            start = c.src_in
        sig = (path, round(start, 3), round(c.speed, 4), dw, dh)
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
            lt0 = max(0.0, lt)
            src = VideoSource(path, start + lt0 * c.speed, c.speed, self.fps, dw, dh, lt0)
            self.sources[c.id] = (sig, src)
        self.used.add(c.id)
        return src.get(lt), (vw * base_fit) / dw

    def _motion(self, c: Clip, lt: float):
        m = c.motion
        if not m or m == "無":
            return 1.0, 0.0, 0.0, 0.0
        a = c.motion_amount
        p = max(0.0, min(1.0, lt / max(0.1, c.dur)))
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

    def _text_anim(self, c: Clip, lt: float, tf: dict, opacity: float):
        tf = dict(tf)
        chars = None
        blur = 0.0
        d_in = min(0.6, c.dur / 3)
        d_out = min(0.5, c.dur / 3)
        if c.text_in == "卡拉OK填色":
            if lt < 0.25:
                opacity *= lt / 0.25
        elif c.text_in in ("打字機", "逐字出現"):
            span = min(max(0.6, len(c.text) * 0.08), c.dur * 0.6)
            if lt < span:
                chars = max(0, int(len(c.text) * lt / span))
        elif c.text_in != "無" and lt < d_in:
            e = fx.ease(lt / d_in)
            opacity *= e
            tf = _apply_text_move(tf, c.text_in, 1 - e)
            if c.text_in == "模糊淡入":
                blur = (1 - e) * 12
        out_t = c.dur - lt
        if c.text_out != "無" and out_t < d_out:
            e = fx.ease(out_t / d_out)
            opacity *= e
            tf = _apply_text_move(tf, c.text_out.replace("出", "入").replace("消失", "出現"), 1 - e, out=True)
            if c.text_out == "模糊淡出":
                blur = (1 - e) * 12
        return tf, opacity, chars, blur

    def _segment(self, rgb):
        if self.segmenter is None:
            try:
                from .ai_local import PersonSegmenter
                self.segmenter = PersonSegmenter()
            except Exception:
                self.segmenter = False
        if not self.segmenter:
            return None
        try:
            return self.segmenter.mask(rgb)
        except Exception:
            return None

    def close(self):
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
    return tf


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
            t = c.src_in + (i + 0.5) / n * c.dur * c.speed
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
    elif c.kind == "color":
        w = h = 32
        base = max(W, H) / 32
    else:
        vw, vh = media_dims(c)
        if c.fit == "完整顯示":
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
