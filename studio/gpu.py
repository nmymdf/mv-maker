"""顯示卡加速：找出電腦的顯示卡、AI 模型用 DirectML、語音辨識用 NVIDIA CUDA。
任何一步失敗都會自動退回用 CPU，不會讓功能壞掉。"""
from __future__ import annotations

import os
import sys
import threading
import urllib.request
import zlib
import struct

_LOCK = threading.Lock()
_STATE: dict = {}

# 語音辨識（ctranslate2 4.9.1）需要的 NVIDIA 檔案：cuDNN 版本必須跟 ctranslate2 內附的 cudnn64_9.dll 一樣（9.10.2.21）
CUDA_WHEELS = [
    ("https://files.pythonhosted.org/packages/45/a1/a17fade6567c57452cfc8f967a40d1035bb9301db52f27808167fbb2be2f/"
     "nvidia_cublas_cu12-12.9.1.4-py3-none-win_amd64.whl",
     ["cublas64_12.dll", "cublasLt64_12.dll"]),
    ("https://files.pythonhosted.org/packages/3d/90/0bd6e586701b3a890fd38aa71c387dab4883d619d6e5ad912ccbd05bfd67/"
     "nvidia_cudnn_cu12-9.10.2.21-py3-none-win_amd64.whl",
     ["cudnn64_9.dll", "cudnn_cnn64_9.dll", "cudnn_ops64_9.dll", "cudnn_graph64_9.dll", "cudnn_heuristic64_9.dll",
      "cudnn_engines_precompiled64_9.dll", "cudnn_engines_runtime_compiled64_9.dll"]),
]
CUDA_SIZE_MB = 1040
CUDA_VERSION = "cublas12.9.1.4+cudnn9.10.2.21"


def disabled() -> bool:
    return os.environ.get("AV_NO_GPU") == "1"


# ---------------------------------------------------------------- 找顯示卡（DXGI）
def adapters() -> list[dict]:
    """[{index, name, vram_mb, vendor}]，不含軟體模擬的顯示卡。只在 Windows 有。"""
    if "adapters" in _STATE:
        return _STATE["adapters"]
    out = []
    if sys.platform == "win32":
        try:
            out = _dxgi_adapters()
        except Exception as ex:
            _STATE["adapters_error"] = str(ex)
    _STATE["adapters"] = out
    return out


def _dxgi_adapters():
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]

    class LUID(ctypes.Structure):
        _fields_ = [("Low", wintypes.DWORD), ("High", ctypes.c_long)]

    class DESC1(ctypes.Structure):
        _fields_ = [("Description", ctypes.c_wchar * 128), ("VendorId", ctypes.c_uint), ("DeviceId", ctypes.c_uint),
                    ("SubSysId", ctypes.c_uint), ("Revision", ctypes.c_uint), ("DedicatedVideoMemory", ctypes.c_size_t),
                    ("DedicatedSystemMemory", ctypes.c_size_t), ("SharedSystemMemory", ctypes.c_size_t),
                    ("AdapterLuid", LUID), ("Flags", ctypes.c_uint)]

    iid = GUID(0x770AAE78, 0xF26F, 0x4DBA, (ctypes.c_ubyte * 8)(0xA8, 0x29, 0x25, 0x3C, 0x83, 0xD1, 0xB3, 0x87))
    dxgi = ctypes.WinDLL("dxgi")
    factory = ctypes.c_void_p()
    hr = dxgi.CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(factory))
    if hr != 0 or not factory:
        return []

    def method(obj, idx, restype, *argtypes):
        vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[idx])

    out = []
    try:
        i = 0
        while i < 16:
            ad = ctypes.c_void_p()
            hr = method(factory, 12, ctypes.c_long, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p))(factory, i,
                                                                                                    ctypes.byref(ad))
            if hr != 0 or not ad:
                break
            d = DESC1()
            method(ad, 10, ctypes.c_long, ctypes.POINTER(DESC1))(ad, ctypes.byref(d))
            method(ad, 2, ctypes.c_ulong)(ad)            # Release
            soft = bool(d.Flags & 2) or d.VendorId == 0x1414
            if not soft:
                vendor = {0x10DE: "NVIDIA", 0x1002: "AMD", 0x8086: "Intel"}.get(d.VendorId, "其他")
                out.append({"index": i, "name": d.Description.strip(), "vram_mb": int(d.DedicatedVideoMemory >> 20),
                            "vendor": vendor})
            i += 1
    finally:
        method(factory, 2, ctypes.c_ulong)(factory)
    return out


def is_discrete(a: dict) -> bool:
    """獨立顯示卡：自己的顯示記憶體 2GB 以上（Intel Arc、AMD RX、NVIDIA 都算）；
    內建顯示卡（Intel UHD/Iris、AMD Radeon Graphics）通常只標 128MB～1GB。"""
    name = (a.get("name") or "").lower()
    if "arc" in name and a.get("vendor") == "Intel":
        return True
    if a.get("vram_mb", 0) >= 2000:
        return True
    return a.get("vendor") == "NVIDIA" and a.get("vram_mb", 0) >= 900       # 舊的 1GB NVIDIA 獨顯


def best_adapter() -> dict | None:
    """最適合算圖的顯示卡：獨立顯示卡優先，再比顯示記憶體大小。"""
    ads = adapters()
    if not ads:
        return None
    return max(ads, key=lambda a: (is_discrete(a), a["vram_mb"]))


def kind_text(a: dict) -> str:
    return "獨立顯示卡" if is_discrete(a) else "內建顯示卡"


def prefer_high_performance() -> str:
    """筆電常有兩張顯示卡（內建 + 獨立），Windows 預設讓程式用省電的內建那張。
    在使用者自己的設定（HKCU\\Software\\Microsoft\\DirectX\\UserGpuPreferences）把 AVStudio.exe 設成「高效能」，
    跟在 Windows「設定 → 顯示 → 圖形」手動選一樣；下次開程式生效。只在有兩張以上（含獨顯）時設定。回傳說明文字。"""
    if disabled() or sys.platform != "win32" or not getattr(sys, "frozen", False):
        return ""
    ads = adapters()
    if len(ads) < 2 or not any(is_discrete(a) for a in ads):
        return ""
    try:
        import winreg
        exe = sys.executable
        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences")
        try:
            cur, _ = winreg.QueryValueEx(key, exe)
        except OSError:
            cur = ""
        if "GpuPreference=" in cur:
            winreg.CloseKey(key)
            return "已設定" if "GpuPreference=2" in cur else "使用者自己選了別的"
        winreg.SetValueEx(key, exe, 0, winreg.REG_SZ, "GpuPreference=2;")
        winreg.CloseKey(key)
        _STATE["hp_new"] = True
        return "剛設定（下次開程式生效）"
    except Exception as ex:
        return f"沒設定成（{type(ex).__name__}）"


def nvidia_vram() -> int:
    ad = next((a for a in sorted(adapters(), key=lambda a: -a["vram_mb"]) if a["vendor"] == "NVIDIA"), None)
    return ad["vram_mb"] if ad else 0


def whisper_size(want: str = "auto") -> str:
    """語音辨識模型大小：「auto」依這台電腦決定——
    NVIDIA 顯示卡能用（CUDA）且顯示記憶體 5GB 以上 → medium（最準）；
    顯示卡 2GB 以上或 CPU 記憶體 8GB 以上 → small；記憶體很小（不到 6GB）→ base（不會把電腦拖垮）。"""
    if want and want != "auto":
        return want
    try:
        from .accel import _ram_gb
        ram = _ram_gb()
    except Exception:
        ram = 8.0
    if whisper_device()[0] == "cuda" and nvidia_vram() >= 5000 and ram >= 8:
        return "medium"
    if ram < 6:
        return "base"
    return "small"


def encoder_order() -> list[str]:
    """硬體編碼器先試哪一家：跟著最好的那張顯示卡（AMD → AMF、Intel Arc → QSV、NVIDIA → NVENC），其他排後面。"""
    ad = best_adapter() or {}
    first = {"NVIDIA": "nvenc", "AMD": "amf", "Intel": "qsv"}.get(ad.get("vendor", ""), "nvenc")
    return [first] + [f for f in ("nvenc", "qsv", "amf") if f != first]


# ---------------------------------------------------------------- ONNX：DirectML
def ort_providers() -> tuple[list, str]:
    """回傳 (providers, 說明文字)"""
    import onnxruntime as ort
    if not disabled() and "DmlExecutionProvider" in ort.get_available_providers() and not _STATE.get("dml_failed"):
        ad = best_adapter()
        try:
            from .accel import _STATE as _acc_state
            ai = ((_acc_state.get("plan") or {}).get("ai_ms") or {})
            if "gpu" in ai and "cpu" in ai and ai["gpu"] > ai["cpu"] * 1.1:
                return ["CPUExecutionProvider"], "CPU（實測比顯示卡快）"
        except Exception:
            pass
        if ad and ad["vram_mb"] >= 512:
            return ([("DmlExecutionProvider", {"device_id": ad["index"]}), "CPUExecutionProvider"],
                    f"顯示卡（{ad['name']}）")
    return ["CPUExecutionProvider"], "CPU"


def ort_session(path):
    """建立 ONNX 推論：先試顯示卡，失敗就用 CPU。回傳 (session, 用哪個)"""
    import onnxruntime as ort
    provs, label = ort_providers()
    so = ort.SessionOptions()
    so.intra_op_num_threads = max(1, (os.cpu_count() or 2) - 1)
    if label != "CPU":
        so.enable_mem_pattern = False
        so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        try:
            s = ort.InferenceSession(path, so, providers=provs)
            if "DmlExecutionProvider" in s.get_providers():
                return s, label
        except Exception as ex:
            _STATE["dml_failed"] = str(ex)
        so = ort.SessionOptions()
        so.intra_op_num_threads = max(1, (os.cpu_count() or 2) - 1)
    return ort.InferenceSession(path, so, providers=["CPUExecutionProvider"]), "CPU"


def mark_dml_failed(err: str):
    _STATE["dml_failed"] = err


# ---------------------------------------------------------------- 語音辨識：CUDA
def cuda_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "影音工坊", "cuda")


def nvidia_count() -> int:
    if disabled() or sys.platform != "win32":
        return 0
    if "nv" in _STATE:
        return _STATE["nv"]
    n = 0
    try:
        if any(a["vendor"] == "NVIDIA" for a in adapters()):
            import ctranslate2
            n = ctranslate2.get_cuda_device_count()
    except Exception:
        n = 0
    _STATE["nv"] = n
    return n


def cuda_ready() -> bool:
    d = cuda_dir()
    ok = os.path.join(d, "OK.txt")
    if not os.path.exists(ok):
        return False
    try:
        return open(ok, encoding="utf-8").read().strip() == CUDA_VERSION
    except OSError:
        return False


def cuda_failed() -> str:
    p = os.path.join(cuda_dir(), "FAILED.txt")
    try:
        return open(p, encoding="utf-8").read() if os.path.exists(p) else ""
    except OSError:
        return ""


def set_cuda_failed(msg: str):
    os.makedirs(cuda_dir(), exist_ok=True)
    with open(os.path.join(cuda_dir(), "FAILED.txt"), "w", encoding="utf-8") as f:
        f.write(msg[-2000:])


def load_cuda_dlls():
    if _STATE.get("cuda_loaded") or not cuda_ready():
        return
    d = cuda_dir()
    try:
        os.add_dll_directory(d)
    except (AttributeError, OSError):
        pass
    os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
    _STATE["cuda_loaded"] = True


def whisper_device() -> tuple[str, str, str]:
    """回傳 (device, compute_type, 說明)"""
    if nvidia_count() > 0 and cuda_ready() and not cuda_failed():
        load_cuda_dlls()
        try:
            import ctranslate2
            types = ctranslate2.get_supported_compute_types("cuda")
            # 新的顯示卡（RTX 20 以後）支援半精度：int8_float16 又快又省記憶體；舊的（像 GTX 10 系列）用 int8_float32
            ct = next((t for t in ("int8_float16", "int8_float32", "float16", "float32") if t in types), "")
            if ct:
                ad = next((a for a in adapters() if a["vendor"] == "NVIDIA"), None)
                return "cuda", ct, f"顯示卡（{ad['name'] if ad else 'NVIDIA'}）"
        except Exception as ex:
            set_cuda_failed(str(ex))
    return "cpu", "int8", "CPU"


def download_cuda(progress=None, cancelled=lambda: False, log=None):
    """只從 NVIDIA 官方套件（PyPI）抓需要的幾個檔案，不用下載整包。"""
    d = cuda_dir()
    os.makedirs(d, exist_ok=True)
    jobs = []
    for url, names in CUDA_WHEELS:
        members = _remote_zip_members(url)
        for n in names:
            m = next((x for x in members if x["name"].endswith("/" + n)), None)
            if not m:
                raise RuntimeError(f"找不到 {n}")
            jobs.append((url, n, m))
    total = sum(m["csize"] for _, _, m in jobs)
    done = 0
    for url, n, m in jobs:
        out = os.path.join(d, n)
        if os.path.exists(out) and os.path.getsize(out) == m["size"]:
            done += m["csize"]
            continue
        if log:
            log(f"下載顯示卡加速檔：{n}（{m['size'] >> 20} MB）")
        base = done

        def prog(got, base=base):
            if progress:
                progress(min(0.99, (base + got) / total))
        _extract_member(url, m, out, prog, cancelled)
        done += m["csize"]
    with open(os.path.join(d, "OK.txt"), "w", encoding="utf-8") as f:
        f.write(CUDA_VERSION)
    try:
        os.remove(os.path.join(d, "FAILED.txt"))
    except OSError:
        pass
    _STATE.pop("nv", None)


def _get(url, start=None, end=None):
    from . import netgate
    netgate.check("cuda")
    h = {"User-Agent": "AVStudio"}
    if start is not None:
        h["Range"] = f"bytes={start}-{end}"
    return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60)


def _remote_zip_members(url):
    with _get(url, 0, 0) as r:
        cr = r.headers.get("Content-Range", "")
        size = int(cr.split("/")[-1]) if "/" in cr else int(r.headers["Content-Length"])
    tail = 1 << 16
    with _get(url, size - tail, size - 1) as r:
        data = r.read()
    i = data.rfind(b"PK\x05\x06")
    if i < 0:
        raise RuntimeError("壓縮檔格式不對")
    n_ent, cd_size, cd_off = struct.unpack("<HII", data[i + 10:i + 20])
    if cd_off >= size - tail:
        cd = data[cd_off - (size - tail):cd_off - (size - tail) + cd_size]
    else:
        with _get(url, cd_off, cd_off + cd_size - 1) as r:
            cd = r.read()
    out = []
    p = 0
    while p + 46 <= len(cd) and cd[p:p + 4] == b"PK\x01\x02":
        (method, crc, csize, usize, nlen, xlen, clen, off) = (struct.unpack("<H", cd[p + 10:p + 12])[0],
                                                              *struct.unpack("<III", cd[p + 16:p + 28]),
                                                              *struct.unpack("<HHH", cd[p + 28:p + 34]),
                                                              struct.unpack("<I", cd[p + 42:p + 46])[0])
        name = cd[p + 46:p + 46 + nlen].decode("utf-8", "ignore")
        out.append({"name": name, "method": method, "crc": crc, "csize": csize, "size": usize, "off": off})
        p += 46 + nlen + xlen + clen
    return out


def _extract_member(url, m, out, prog, cancelled):
    with _get(url, m["off"], m["off"] + 29) as r:
        h = r.read()
    nlen, xlen = struct.unpack("<HH", h[26:30])
    start = m["off"] + 30 + nlen + xlen
    tmp = out + ".part"
    dec = zlib.decompressobj(-15) if m["method"] == 8 else None
    crc = 0
    got = 0
    with _get(url, start, start + m["csize"] - 1) as r, open(tmp, "wb") as f:
        while True:
            if cancelled():
                raise RuntimeError("已取消")
            b = r.read(1 << 20)
            if not b:
                break
            got += len(b)
            x = dec.decompress(b) if dec else b
            crc = zlib.crc32(x, crc)
            f.write(x)
            prog(got)
        if dec:
            x = dec.flush()
            crc = zlib.crc32(x, crc)
            f.write(x)
    if crc & 0xFFFFFFFF != m["crc"] or os.path.getsize(tmp) != m["size"]:
        os.remove(tmp)
        raise RuntimeError("下載的檔案不完整，請再試一次")
    os.replace(tmp, out)


def summary() -> str:
    ads = adapters()
    if not ads:
        return "沒有偵測到顯示卡（全部用 CPU）"
    names = "、".join(f"{a['name']}（{kind_text(a)}，{a['vram_mb'] // 1024 if a['vram_mb'] >= 1024 else a['vram_mb']}"
                     f"{'GB' if a['vram_mb'] >= 1024 else 'MB'}）" for a in ads)
    return names
