"""硬體自動分工（v3.1）：開程式時量一次這台電腦，決定哪些工作交給顯示卡。

量的東西：
- CPU 核心數、記憶體大小 → 輸出時同時算幾段（每段約 0.7GB 記憶體）。
- 顯示卡（DXGI）型號、顯示記憶體。
- OpenCL（顯示卡做影像運算）：同樣的模糊 / 縮放 / 變形，用 CPU 和顯示卡各做一次比快慢；
  顯示卡快 1.25 倍以上才打開「畫面合成用顯示卡」。
- AI 模型：DirectML（顯示卡）和 CPU 各跑一次人像去背比快慢（模型有下載才量）。
- 影片編碼：NVENC / QSV / AMF 能不能開（export 原本就會測）。
結果存在 %LOCALAPPDATA%\\影音工坊\\hwplan.json；顯示卡或驅動換了會重量。

程式裡的影像運算呼叫這裡的 GaussianBlur / resize / warpAffine / remap（參數和 cv2 一樣）：
打開時自動用顯示卡（cv2.UMat），任何錯誤就退回 CPU 並關掉。
"""
from __future__ import annotations

import json
import os
import threading
import time

import cv2
import numpy as np

_STATE = {"ocl": False, "min_px": 640 * 360, "plan": None, "ops": None}
OPS = ("blur", "resize", "warp", "remap")      # v4.14：每一種運算分開量，哪一種顯示卡比較快就交給顯示卡
_LOCK = threading.Lock()


# ---------------------------------------------------------------- 影像運算（cv2 相容）
def _use(img, op: str = "") -> bool:
    if not (_STATE["ocl"] and isinstance(img, np.ndarray) and img.ndim >= 2 and img.shape[0] * img.shape[1] >= _STATE["min_px"]):
        return False
    ops = _STATE.get("ops")
    return ops is None or not op or bool(ops.get(op))


def _run(fn, img, *a, op: str = "", **k):
    if _use(img, op):
        try:
            r = fn(cv2.UMat(img), *a, **k)
            return r.get() if isinstance(r, cv2.UMat) else r
        except Exception:
            _STATE["ocl"] = False           # 顯示卡出錯：這次開程式之後都用 CPU
    return fn(img, *a, **k)


def GaussianBlur(img, *a, **k):
    return _run(cv2.GaussianBlur, img, *a, op="blur", **k)


def big_blur(img, sigma: float):
    """很大的高斯模糊：先縮小再模糊再放大（看起來一樣，快 5~20 倍）。sigma 小的時候直接模糊。"""
    if sigma < 6:
        return GaussianBlur(img, (0, 0), max(0.1, sigma))
    h, w = img.shape[:2]
    f = min(8.0, sigma / 3.0)
    sw, sh = max(2, int(w / f)), max(2, int(h / f))
    small = resize(img, (sw, sh), interpolation=cv2.INTER_AREA)
    small = GaussianBlur(small, (0, 0), sigma / f)
    return resize(small, (w, h), interpolation=cv2.INTER_LINEAR)


def resize(img, *a, **k):
    return _run(cv2.resize, img, *a, op="resize", **k)


def warpAffine(img, *a, **k):
    return _run(cv2.warpAffine, img, *a, op="warp", **k)


def warpPerspective(img, *a, **k):
    return _run(cv2.warpPerspective, img, *a, op="warp", **k)


def remap(img, mx, my, *a, **k):
    if _use(img, "remap"):
        try:
            return cv2.remap(cv2.UMat(img), cv2.UMat(mx), cv2.UMat(my), *a, **k).get()
        except Exception:
            _STATE["ocl"] = False
    return cv2.remap(img, mx, my, *a, **k)


# ---------------------------------------------------------------- 量測
def _plan_file():
    from . import proxy
    d = os.path.dirname(proxy.cache_dir())
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "hwplan.json")


def _ram_gb() -> float:
    try:
        if os.name == "nt":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.ullTotalPhys / 1024 ** 3
        for ln in open("/proc/meminfo"):
            if ln.startswith("MemTotal"):
                return int(ln.split()[1]) / 1024 ** 2
    except Exception:
        pass
    return 8.0


def _bench_ocl() -> tuple[float, float]:
    """回傳 (CPU 毫秒, 顯示卡毫秒)；沒有 OpenCL 回傳 (x, 0)。"""
    img = (np.random.default_rng(1).random((1080, 1920, 3)) * 255).astype(np.uint8)
    M = cv2.getRotationMatrix2D((960, 540), 7, 1.15)

    def work(x):
        a = cv2.GaussianBlur(x, (0, 0), 9)
        b = cv2.warpAffine(a, M, (1920, 1080))
        c = cv2.resize(b, (1280, 720))
        return cv2.resize(c, (1920, 1080))

    t = time.perf_counter()
    for _ in range(3):
        work(img)
    cpu = (time.perf_counter() - t) / 3 * 1000
    if not cv2.ocl.haveOpenCL():
        return cpu, 0.0
    try:
        cv2.ocl.setUseOpenCL(True)

        def g(fn, x, *a):                      # 和實際用法一樣：每一步都上傳、算完拿回來
            return fn(cv2.UMat(x), *a).get()

        def work_gpu(x):
            a = g(cv2.GaussianBlur, x, (0, 0), 9)
            b = g(cv2.warpAffine, a, M, (1920, 1080))
            c = g(cv2.resize, b, (1280, 720))
            return g(cv2.resize, c, (1920, 1080))

        work_gpu(img)                          # 第一次會編譯，不算
        t = time.perf_counter()
        for _ in range(3):
            work_gpu(img)
        gpu = (time.perf_counter() - t) / 3 * 1000
        return cpu, gpu
    except Exception:
        return cpu, 0.0


def _bench_ops() -> dict:
    """每一種運算（1080p，跟實際用法一樣每次上傳、拿回來）CPU 和顯示卡各量一次：{運算: [CPU 毫秒, 顯示卡毫秒]}。"""
    out = {}
    if not cv2.ocl.haveOpenCL():
        return out
    img = (np.random.default_rng(3).random((1080, 1920, 3)) * 255).astype(np.uint8)
    M = cv2.getRotationMatrix2D((960, 540), 7, 1.15)
    yy, xx = np.mgrid[0:1080, 0:1920].astype(np.float32)
    mx, my = xx + 3 * np.sin(yy / 40), yy + 3 * np.cos(xx / 50)
    jobs = {"blur": lambda x: cv2.GaussianBlur(x, (0, 0), 7),
            "resize": lambda x: cv2.resize(x, (2560, 1440), interpolation=cv2.INTER_LINEAR),
            "warp": lambda x: cv2.warpAffine(x, M, (1920, 1080)),
            "remap": None}
    try:
        cv2.ocl.setUseOpenCL(True)
        for op, fn in jobs.items():
            if op == "remap":
                cpu_f = lambda: cv2.remap(img, mx, my, cv2.INTER_LINEAR)
                umx, umy = cv2.UMat(mx), cv2.UMat(my)
                gpu_f = lambda: cv2.remap(cv2.UMat(img), umx, umy, cv2.INTER_LINEAR).get()
            else:
                cpu_f = lambda fn=fn: fn(img)
                gpu_f = lambda fn=fn: (lambda r_: r_.get() if isinstance(r_, cv2.UMat) else r_)(fn(cv2.UMat(img)))
            gpu_f()                                    # 第一次會編譯，不算
            t = time.perf_counter()
            for _ in range(3):
                cpu_f()
            c = (time.perf_counter() - t) / 3 * 1000
            t = time.perf_counter()
            for _ in range(3):
                gpu_f()
            g = (time.perf_counter() - t) / 3 * 1000
            out[op] = [round(c, 2), round(g, 2)]
    except Exception:
        pass
    return out


def _bench_ai():
    """人像去背模型：CPU 和顯示卡各跑幾次比快慢（模型沒下載就不量）。"""
    try:
        from .ai_local import has_model, model_path
        if not has_model("u2netp"):
            return None
        import onnxruntime as ort
        path = model_path("u2netp")
        x = np.random.default_rng(2).random((1, 3, 320, 320)).astype(np.float32)
        res = {}
        for name, prov in (("cpu", ["CPUExecutionProvider"]), ("gpu", ["DmlExecutionProvider", "CPUExecutionProvider"])):
            if name == "gpu" and "DmlExecutionProvider" not in ort.get_available_providers():
                continue
            try:
                s = ort.InferenceSession(path, providers=prov)
                inp = s.get_inputs()[0].name
                s.run(None, {inp: x})
                t = time.perf_counter()
                for _ in range(5):
                    s.run(None, {inp: x})
                res[name] = (time.perf_counter() - t) / 5 * 1000
            except Exception:
                pass
        return res or None
    except Exception:
        return None


def _hw_key():
    try:
        from .gpu import adapters
        ads = adapters()
    except Exception:
        ads = []
    return "|".join(f"{a.get('name')}:{a.get('vram_mb')}" for a in ads) + f"|cpu{os.cpu_count()}|cv{cv2.__version__}"


def plan(force: bool = False) -> dict:
    """量測（或讀上次的結果）並決定分工。"""
    with _LOCK:
        if _STATE["plan"] is not None and not force:
            return _STATE["plan"]
        key = _hw_key()
        p = None
        if not force:
            try:
                p = json.load(open(_plan_file(), encoding="utf-8"))
                if p.get("key") != key or p.get("v") != 7:
                    p = None
            except Exception:
                p = None
        if p is None:
            cpu_ms, gpu_ms = _bench_ocl()
            ai = _bench_ai()
            try:
                from .gpu import best_adapter
                ad = best_adapter() or {}
            except Exception:
                ad = {}
            cores = os.cpu_count() or 2
            ram = _ram_gb()
            no_gpu = bool(os.environ.get("AV_NO_GPU"))
            bench = {} if no_gpu else _bench_ops()
            # 每一種運算：顯示卡快 1.1 倍以上就交給顯示卡（盡量讓顯示卡幫忙，但不會讓輸出變慢）
            ops = {op: bool(v and v[1] > 0 and v[0] / max(0.05, v[1]) >= 1.1) for op, v in bench.items()}
            ocl = (bool(gpu_ms) and cpu_ms / max(0.1, gpu_ms) >= 1.1 or any(ops.values())) and not no_gpu
            gl = {"ok": False, "why": "設定不使用"}
            if not no_gpu:
                try:
                    from .glcomp import bench_and_check
                    gl = bench_and_check(1920, 1080)
                except Exception as ex:
                    gl = {"ok": False, "why": f"{type(ex).__name__}"}
            vram = ad.get("vram_mb", 0)
            w_cpu = int(max(1, min(8, cores - 1, (ram - 2.5) / 0.7)))
            # 顯示卡也在算畫面時：每一段自己開一份顯示卡畫布和貼圖，約 0.9GB 顯示記憶體一段（小顯示卡少開幾段）
            w_gpu = int(max(1, vram // 900)) if gl.get("ok") and vram else w_cpu
            p = {"v": 7, "key": key, "discrete": bool(ad) and _is_discrete(ad), "gl": gl, "ops": ops, "ops_ms": bench, "when": time.strftime("%Y-%m-%d %H:%M"),
                 "cores": cores, "ram_gb": round(ram, 1),
                 "gpu": ad.get("name", ""), "vram_mb": ad.get("vram_mb", 0),
                 "ocl_cpu_ms": round(cpu_ms, 1), "ocl_gpu_ms": round(gpu_ms, 1), "ocl": ocl,
                 "ai_ms": ai,
                 # 輸出同時算幾段：CPU 核心少一個；每段約 0.7GB 記憶體；顯示卡合成時多留一點給驅動
                 "workers": min(w_cpu, w_gpu), "workers_cpu": w_cpu,
                 }
            try:
                json.dump(p, open(_plan_file(), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            except Exception:
                pass
        _STATE["plan"] = p
        apply(p)
        return p


def apply(p: dict):
    _STATE["ocl"] = bool(p.get("ocl")) and cv2.ocl.haveOpenCL()
    _STATE["ops"] = p.get("ops") if isinstance(p.get("ops"), dict) and p.get("ops") else None
    try:
        cv2.ocl.setUseOpenCL(_STATE["ocl"])
    except Exception:
        pass


def _is_discrete(ad):
    try:
        from .gpu import is_discrete
        return is_discrete(ad)
    except Exception:
        return False


def start_background():
    """開程式時在背景量（第一次約 2～5 秒，之後直接讀結果）。筆電有兩張顯示卡時，順便把程式設成用高效能那張。"""
    def run():
        try:
            from .gpu import prefer_high_performance
            _STATE["hp"] = prefer_high_performance()
        except Exception:
            pass
        plan()
    threading.Thread(target=run, daemon=True).start()


def export_workers() -> int:
    p = _STATE["plan"] or plan()
    return int(p.get("workers") or 1)


def gl_ok() -> bool:
    """v4.16：輸出時放照片影片、疊畫面用顯示卡（OpenGL）嗎？量過：畫面一樣、比 CPU 快才用。"""
    try:
        p = _STATE["plan"] or plan()
        return bool((p.get("gl") or {}).get("ok"))
    except Exception:
        return False


def gl_ok_now():
    """v4.22：預覽用，不等量測：量好了回 True/False，還在量回 None。"""
    p = _STATE["plan"]
    if p is None:
        return None
    return bool((p.get("gl") or {}).get("ok"))


def gl_yuv_ok() -> bool:
    """v4.22：量過顯示卡轉 YUV 跟 CPU 一樣（舊的量測結果沒有這項：當作可以，engine 出錯會自己改回 CPU）"""
    try:
        p = _STATE["plan"] or plan()
        g = p.get("gl") or {}
        return bool(g.get("ok")) and bool(g.get("yuv", True))
    except Exception:
        return False


def summary_lines() -> list[str]:
    p = _STATE["plan"] or plan()
    w = p['workers']
    why = "（顯示記憶體限制）" if w < p.get("workers_cpu", w) else ""
    out = [f"CPU {p['cores']} 核心、記憶體 {p['ram_gb']}GB → 輸出時同時算 {w} 段{why}"]
    if p.get("gpu"):
        out.append(f"顯示卡：{p['gpu']}（{'獨立顯示卡' if p.get('discrete') else '內建顯示卡'}，"
                   f"{p['vram_mb'] // 1024 if p['vram_mb'] >= 1024 else p['vram_mb']}"
                   f"{'GB' if p['vram_mb'] >= 1024 else 'MB'}）")
        try:
            from .gpu import adapters
            if len(adapters()) > 1:
                out.append("　這台有好幾張顯示卡：AI、OpenGL、影片編碼都用上面這張"
                           + (f"；Windows 高效能設定：{_STATE['hp']}" if _STATE.get("hp") else ""))
        except Exception:
            pass
    else:
        out.append("顯示卡：沒有偵測到（全部用 CPU）")
    if p.get("ocl_gpu_ms"):
        sp = p["ocl_cpu_ms"] / max(0.1, p["ocl_gpu_ms"])
        out.append(f"畫面合成（模糊、縮放、變形）：{'顯示卡' if p['ocl'] else 'CPU'}"
                   f"（顯示卡 {p['ocl_gpu_ms']:.0f}ms、CPU {p['ocl_cpu_ms']:.0f}ms，{sp:.1f} 倍）")
    else:
        out.append(f"畫面合成：CPU（這台顯示卡不支援 OpenCL；CPU {p['ocl_cpu_ms']:.0f}ms）")
    names = {"blur": "模糊", "resize": "縮放", "warp": "移動旋轉", "remap": "扭曲"}
    oms = p.get("ops_ms") or {}
    if oms:
        out.append("　各項：" + "、".join(
            f"{names.get(k, k)} {'顯示卡' if (p.get('ops') or {}).get(k) else 'CPU'}"
            f"（{v[0] / max(0.05, v[1]):.1f} 倍）" for k, v in oms.items()))
    g = p.get("gl") or {}
    if g.get("gpu_ms"):
        out.append(f"放照片影片、疊畫面、調色、常用轉場（OpenGL）：{'顯示卡' if g.get('ok') else 'CPU'}"
                   f"（顯示卡 {g['gpu_ms']:.0f}ms、CPU {g.get('cpu_ms', 0):.0f}ms"
                   + ("，這台是軟體模擬不算" if g.get("soft") else "")
                   + (f"，畫面差 {g.get('diff')}" if g.get("diff", 0) >= 2 else "") + "）")
        if g.get("ok") and "yuv" in g:
            out.append(f"　畫面直接在顯示卡上轉成影片格式再交給編碼器：{'是' if g.get('yuv') else '否（轉出來不一樣）'}"
                       + (f"（{g['yuv_ms']:.0f}ms）" if g.get("yuv_ms") else ""))
    else:
        out.append(f"放照片影片、疊畫面（OpenGL）：CPU（{g.get('why', '沒量')}）")
    ai = p.get("ai_ms") or {}
    if "gpu" in ai and "cpu" in ai:
        out.append(f"AI 去背 / 3D：{'顯示卡' if ai['gpu'] < ai['cpu'] else 'CPU'}"
                   f"（顯示卡 {ai['gpu']:.0f}ms、CPU {ai['cpu']:.0f}ms）")
    elif ai:
        out.append(f"AI 去背 / 3D：CPU（{ai.get('cpu', 0):.0f}ms）")
    else:
        out.append("AI 去背 / 3D：第一次用到 AI 時再量")
    try:
        from .gpu import whisper_device, whisper_size, encoder_order, adapters
        from .glcomp import tex_budget_mb
        dev = whisper_device()
        out.append(f"語音辨識 / 歌詞對時間：{dev[2]}，模型 {whisper_size('auto')}"
                   + ("（NVIDIA 顯示卡：第一次用語音辨識時可以下載顯示卡元件，會快很多）"
                      if dev[0] == "cpu" and any(a["vendor"] == "NVIDIA" for a in adapters()) else ""))
        names = {"nvenc": "NVIDIA NVENC", "qsv": "Intel QSV", "amf": "AMD AMF"}
        out.append("影片編碼：先試 " + " → ".join(names[x] for x in encoder_order()) + "，都不能用就用 CPU")
        if (p.get("gl") or {}).get("ok"):
            out.append(f"顯示卡貼圖快取最多 {tex_budget_mb()}MB（顯示記憶體的 1/3）")
    except Exception:
        pass
    out.append(f"量測時間：{p.get('when', '')}")
    return out
