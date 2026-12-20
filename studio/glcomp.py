"""v4.16（F149 第一階段）：用顯示卡（OpenGL）把照片影片「放到畫面上」並疊起來。

CPU 原本每一格都要：照片 warpAffine（縮放、移動、旋轉）→ 跟下面的畫面混合。這兩步最常見也最吃 CPU。
這裡改成：照片上傳成顯示卡的貼圖（照片只傳一次，之後每格只要畫一次），在顯示卡上算位置、透明度、疊合；
需要 CPU 的步驟（轉場、調整圖層、特效…）來的時候才把畫面拿回 CPU，做完再送回顯示卡。

- Windows 用一般的 OpenGL（顯示卡驅動）；Linux 測試用 EGL（Mesa llvmpipe 軟體 OpenGL 也能跑，用來驗證畫面一樣）。
- 開程式時 accel.plan 會用同一張測試畫面比 CPU 和顯示卡的結果（差很小才用）和速度。
- 任何錯誤：這個 Engine 就改回 CPU（engine 會接住），影片一定輸出得出來。
- AV_GL=0 或設定「算畫面用顯示卡：不使用」→ 不用。
"""
from __future__ import annotations

import os
import time

import numpy as np

_VS = """
#version 330
in vec2 pos;
void main() { gl_Position = vec4(pos, 0.0, 1.0); }
"""

# 每個畫布像素 (x, y)（左上角原點、整數是像素中心）→ 來源像素 = Minv * (x, y, 1)
_FS = """
#version 330
uniform sampler2D tex;
uniform vec2 src_size;
uniform mat3 minv;          // 畫布像素 → 來源像素
uniform float opacity;
uniform int clamp_edge;     // 1 = 邊緣延伸（蓋滿畫面時），0 = 外面透明
uniform int bmode;          // 0 一般、1 濾色/加亮（先乘透明度）、2 正片疊底
out vec4 color;
void main() {
    vec2 p = gl_FragCoord.xy - vec2(0.5);
    vec3 s = minv * vec3(p, 1.0);
    vec2 uv = (s.xy + vec2(0.5)) / src_size;
    float inside = 1.0;
    if (clamp_edge == 0) {
        // 跟 cv2.warpAffine(BORDER_CONSTANT) 一樣：邊緣半個像素內慢慢變透明
        vec2 d = min(s.xy + vec2(1.0), src_size - s.xy);
        inside = clamp(min(d.x, d.y), 0.0, 1.0);
        uv = clamp(uv, vec2(0.0), vec2(1.0));
    }
    vec4 c = texture(tex, uv);
    float a = c.a * inside * opacity;
    if (bmode == 1) color = vec4(c.rgb * a, a);
    else if (bmode == 2) color = vec4(vec3(1.0 - a) + a * c.rgb, a);
    else color = vec4(c.rgb, a);
}
"""


class GLLayer:
    """一層等著在顯示卡上畫的圖：來源 rgb（H×W×3 uint8）＋ alpha（或 None）＋ 2×3 矩陣（來源→畫布）。"""
    __slots__ = ("rgb", "alpha", "M", "opacity", "clamp", "key", "area", "mode")

    def __init__(self, rgb, alpha, M, opacity, clamp, key, area, mode="一般"):
        self.rgb, self.alpha, self.M, self.opacity, self.clamp, self.key, self.area = rgb, alpha, M, opacity, clamp, key, area
        self.mode = mode


# 顯示卡做得一模一樣的混合模式（跟 fx.composite 同樣的公式）：名稱 → (shader 模式, 來源係數, 目的係數)
_ONE, _ZERO, _SA, _OMSA, _SC, _OMSC = 1, 0, 0x0302, 0x0303, 0x0300, 0x0301
BLENDS = {"一般": (0, _SA, _OMSA), "濾色": (1, _ONE, _OMSC), "正片疊底": (2, _ZERO, _SC)}


class GLCompositor:
    def __init__(self, W: int, H: int):
        import moderngl
        if os.name == "nt":
            self.ctx = moderngl.create_standalone_context()
        else:
            try:
                self.ctx = moderngl.create_standalone_context(backend="egl")
            except Exception:
                self.ctx = moderngl.create_standalone_context()
        self._BLEND = moderngl.BLEND
        self.W, self.H = W, H
        ctx = self.ctx
        self.canvas_tex = ctx.texture((W, H), 3, dtype="f1")
        self.fbo = ctx.framebuffer(color_attachments=[self.canvas_tex])
        self.prog = ctx.program(vertex_shader=_VS, fragment_shader=_FS)
        quad = np.array([-1, -1, 1, -1, -1, 1, 1, 1], np.float32)
        self.vbo = ctx.buffer(quad.tobytes())
        self.vao = ctx.vertex_array(self.prog, [(self.vbo, "2f", "pos")])
        self.texcache: dict = {}            # key → (來源陣列參考, alpha 參考, 貼圖)
        self.where = "cpu"                  # 畫面現在在哪：cpu / gpu
        self.stats = {"draw": 0, "upload": 0, "sync": 0}
        try:
            self.max_tex = int(ctx.info.get("GL_MAX_TEXTURE_SIZE", 8192))
        except Exception:
            self.max_tex = 8192

    # ---- 畫面在 CPU 和顯示卡之間搬
    def to_gpu(self, canvas: np.ndarray):
        self.canvas_tex.write(np.ascontiguousarray(canvas).tobytes(), alignment=1)
        self.where = "gpu"
        self.stats["sync"] += 1

    def clear(self, rgb):
        """畫布只有背景色：直接用顏色清除（不用上傳整張）。"""
        self.fbo.use()
        self.fbo.clear(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0, 1.0)
        self.where = "gpu"

    def to_cpu(self, canvas: np.ndarray):
        data = self.fbo.read(components=3, alignment=1)
        canvas[:] = np.frombuffer(data, np.uint8).reshape(self.H, self.W, 3)
        self.where = "cpu"
        self.stats["sync"] += 1

    # ---- 畫一層
    def _texture(self, L: GLLayer):
        hit = self.texcache.get(L.key) if L.key is not None else None
        if hit is not None and hit[0] is L.rgb and hit[1] is L.alpha:
            return hit[2]
        h, w = L.rgb.shape[:2]
        rgba = np.empty((h, w, 4), np.uint8)
        rgba[..., :3] = L.rgb
        rgba[..., 3] = 255 if L.alpha is None else L.alpha
        old = self.texcache.get(L.key) if L.key is not None else None
        if old is not None and old[2].size == (w, h):     # 同一個片段（影片每格）：同一張貼圖改內容就好
            tex = old[2]
            tex.write(rgba.tobytes(), alignment=1)
            self.texcache[L.key] = (L.rgb, L.alpha, tex)
            if L.area:
                tex.build_mipmaps()
                tex.filter = (0x2703, 0x2601)
            else:
                tex.filter = (0x2601, 0x2601)
            self.stats["upload"] += 1
            return tex
        tex = self.ctx.texture((w, h), 4, rgba.tobytes(), alignment=1)
        if L.area:                          # 縮小很多（像 INTER_AREA）：用 mipmap
            tex.build_mipmaps()
            tex.filter = (0x2703, 0x2601)   # LINEAR_MIPMAP_LINEAR, LINEAR
        else:
            tex.filter = (0x2601, 0x2601)   # LINEAR
        tex.repeat_x = tex.repeat_y = False
        self.stats["upload"] += 1
        if L.key is not None:
            old = self.texcache.pop(L.key, None)
            if old is not None:
                old[2].release()
            self.texcache[L.key] = (L.rgb, L.alpha, tex)
            if len(self.texcache) > 48:      # 太多張：最舊的先放掉
                k0 = next(iter(self.texcache))
                self.texcache.pop(k0)[2].release()
        return tex

    def draw(self, L: GLLayer):
        tex = self._texture(L)
        M = np.vstack([np.asarray(L.M, np.float64), [0, 0, 1]])
        Minv = np.linalg.inv(M)
        h, w = L.rgb.shape[:2]
        self.prog["src_size"].value = (float(w), float(h))
        self.prog["minv"].write(Minv.T.astype(np.float32).tobytes())      # GLSL 是直行優先
        self.prog["opacity"].value = float(max(0.0, min(1.0, L.opacity)))
        self.prog["clamp_edge"].value = 1 if L.clamp else 0
        bm, bs, bd = BLENDS.get(L.mode, BLENDS["一般"])
        self.prog["bmode"].value = bm
        self.fbo.use()
        self.ctx.viewport = (0, 0, self.W, self.H)
        self.ctx.enable(self._BLEND)        # moderngl 的旗標（不是 GL 的數字）
        self.ctx.blend_func = (bs, bd, 0, 1)            # 畫布 alpha 不變
        tex.use(0)
        self.prog["tex"].value = 0
        self.vao.render(mode=0x0005)        # TRIANGLE_STRIP
        if L.key is None:
            tex.release()
        self.stats["draw"] += 1

    def release(self):
        try:
            for v in self.texcache.values():
                v[2].release()
            self.texcache.clear()
            self.vao.release()
            self.vbo.release()
            self.prog.release()
            self.fbo.release()
            self.canvas_tex.release()
            self.ctx.release()
        except Exception:
            pass


def disabled() -> bool:
    return os.environ.get("AV_GL", "") == "0" or os.environ.get("AV_NO_GPU") == "1"


def available() -> bool:
    try:
        import moderngl  # noqa: F401
        return True
    except Exception:
        return False


def bench_and_check(W: int = 1920, H: int = 1080) -> dict:
    """同一張測試畫面：CPU（warpAffine＋疊合）和顯示卡各做幾次，比快慢、比畫面差多少。
    回傳 {"ok": 能不能用, "cpu_ms", "gpu_ms", "diff", "renderer"}。"""
    out = {"ok": False}
    if disabled() or not available():
        out["why"] = "沒有 OpenGL" if not available() else "設定不使用"
        return out
    import cv2
    from . import fx
    rng = np.random.default_rng(5)
    src = cv2.resize((rng.random((54, 96, 3)) * 255).astype(np.uint8), (3000, 2000), interpolation=cv2.INTER_CUBIC)
    base = np.full((H, W, 3), 30, np.uint8)
    Ms = []
    for k in range(4):
        s = 0.62 + 0.05 * k
        M = cv2.getRotationMatrix2D((1500, 1000), 3.0 * k, s)
        M[0, 2] += W / 2 - 1500
        M[1, 2] += H / 2 - 1000
        Ms.append(M)

    def cpu():
        cv_ = base.copy()
        for M in Ms:
            rgb = cv2.warpAffine(src, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
            a = cv2.warpAffine(np.full(src.shape[:2], 255, np.uint8), M, (W, H), flags=cv2.INTER_LINEAR,
                               borderMode=cv2.BORDER_CONSTANT)
            fx.composite(cv_, rgb, (a * 0.8).astype(np.uint8), "一般", 1.0)
        return cv_
    try:
        gc = GLCompositor(W, H)
    except Exception as ex:
        out["why"] = f"開不起 OpenGL：{type(ex).__name__}"
        return out
    try:
        out["renderer"] = gc.ctx.info.get("GL_RENDERER", "")

        def gpu():
            cv_ = base.copy()
            gc.to_gpu(cv_)
            for M in Ms:
                gc.draw(GLLayer(src, None, M, 0.8, False, "bench", False))
            gc.to_cpu(cv_)
            return cv_
        g0 = gpu()
        c0 = cpu()
        t = time.perf_counter()
        for _ in range(3):
            cpu()
        out["cpu_ms"] = round((time.perf_counter() - t) / 3 * 1000, 1)
        t = time.perf_counter()
        for _ in range(3):
            gpu()
        out["gpu_ms"] = round((time.perf_counter() - t) / 3 * 1000, 1)
        out["diff"] = round(float(np.abs(g0.astype(np.int16) - c0.astype(np.int16)).mean()), 2)
        soft = any(k in out["renderer"].lower() for k in ("llvmpipe", "softpipe", "swrast", "microsoft basic", "gdi generic"))
        out["soft"] = soft
        out["ok"] = out["diff"] < 2.0 and not soft and out["gpu_ms"] < out["cpu_ms"]
    except Exception as ex:
        out["why"] = f"{type(ex).__name__}: {ex}"[:120]
    finally:
        gc.release()
    return out
