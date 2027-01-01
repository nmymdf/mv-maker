"""本機 AI（v6.2）：跟這台電腦裡唯一的那一個模型說話。不上網，只連 127.0.0.1，每次開都換一把新鑰匙。

‧ 模型：和小管家共用同一個檔案（%LOCALAPPDATA%\\LocalButler\\models），影音工坊不另外放一份。
‧ 引擎：程式附的 llama.cpp（llama-server，MIT；Vulkan 版，NVIDIA／AMD／Intel 都能用，沒有顯示卡就用處理器）。
‧ 用到才開、10 分鐘沒用就關、匯出影片時馬上讓位；沒有模型時 ready() 是 False，其他功能完全不受影響。"""
from __future__ import annotations

import http.client
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time

from PySide6.QtCore import QObject, QThread, QTimer, Signal

# 檔名 → (顯示名稱, 位元組)。Archie 2027-01-01：三個程式都換成 Gemma 4 26B（Google 官方 QAT q4_0，Apache 2.0），整台電腦只用這一個
CATALOG = {"gemma-4-26B_q4_0-it.gguf": ("Gemma 4 26B", 14_439_363_584)}
SHA = {"gemma-4-26B_q4_0-it.gguf": "3eca3b8f6d7baf218a7dd6bba5fb59a56ee25fe2d567b6f5f589b4f697eca51d"}
URL = "https://huggingface.co/google/gemma-4-26B-A4B-it-qat-q4_0-gguf/resolve/main/{0}"
NEED = {"gemma-4-26B_q4_0-it.gguf": 13_300_000_000}         # 打開前至少要空著的記憶體（Archie 的 i7-8700 + GTX 1050 Ti 實測）
LOW_RAM = 1_500_000_000                                     # 剪片時只剩這麼少：AI 沒在想就先關掉，把記憶體還給剪片
IDLE_SECS = 600
OFF = "本機 AI 現在關著"


class AIError(RuntimeError):
    pass


class Stopped(AIError):
    pass


def shared_dir() -> str:
    """三個程式（小管家、紫微、影音工坊）共用的模型資料夾。"""
    base = os.environ.get("BUTLER_HOME") or os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "LocalButler")
    return os.path.join(base, "models")


def find_model(chosen="") -> str:
    env = os.environ.get("AV_LLM_MODEL")
    if env is not None:
        return env if os.path.exists(env) else ""
    if chosen and os.path.isfile(chosen):
        return chosen
    try:
        fs = [os.path.join(shared_dir(), f) for f in os.listdir(shared_dir())
              if f.lower().endswith(".gguf") and "mmproj" not in f.lower()]
    except OSError:
        return ""
    # 只自動用說好的那一個；資料夾裡別的模型（例如以前的千問）不碰，要用得自己選
    return next((f for f in fs if os.path.basename(f) in CATALOG and os.path.getsize(f) == CATALOG[os.path.basename(f)][1]), "")


def need_ram(path) -> int:
    """打開這個模型以前，電腦至少要空著多少記憶體。"""
    return int(os.environ.get("AV_LLM_NEED") or 0) or NEED.get(os.path.basename(path)) or int(os.path.getsize(path) * 1.05) + (1 << 30)


def is_model(path) -> bool:
    """選到的是不是能用的模型檔（看檔頭，不是只看副檔名）。"""
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"GGUF" and "mmproj" not in os.path.basename(path).lower()
    except OSError:
        return False


def model_name(path) -> str:
    b = os.path.basename(path or "")
    return CATALOG.get(b, (os.path.splitext(b)[0],))[0]


def find_engine() -> str:
    env = os.environ.get("AV_LLM_EXE")
    if env is not None:
        return env if os.path.exists(env) else ""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for d in (getattr(sys, "_MEIPASS", ""), here):
        for n in ("llama-server.exe", "llama-server"):
            p = os.path.join(d, "llm", n) if d else ""
            if p and os.path.isfile(p):
                return p
    return ""


def free_ram() -> int:
    """現在還空著的記憶體（位元組）。"""
    try:
        if os.name == "nt":
            import ctypes

            class M(ctypes.Structure):
                _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong), *[(x, ctypes.c_ulonglong) for x in "abcdefg"]]
            m = M()
            m.n = ctypes.sizeof(M)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return int(m.b)
        return next(int(x.split()[1]) << 10 for x in open("/proc/meminfo") if x.startswith("MemAvailable"))
    except Exception:
        return 1 << 40


_JOB = None


def _tie(proc):
    """Windows：影音工坊就算當掉，引擎也會跟著關（不會留在背景佔記憶體）。"""
    global _JOB
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes as W
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = W.HANDLE
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, W.LPCWSTR]
        k.SetInformationJobObject.argtypes = [W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD]
        k.AssignProcessToJobObject.argtypes = [W.HANDLE, W.HANDLE]
        if _JOB is None:
            class Basic(ctypes.Structure):
                _fields_ = [("t1", ctypes.c_int64), ("t2", ctypes.c_int64), ("flags", W.DWORD), ("mn", ctypes.c_size_t), ("mx", ctypes.c_size_t),
                            ("n", W.DWORD), ("aff", ctypes.c_size_t), ("pri", W.DWORD), ("sch", W.DWORD)]

            class Ext(ctypes.Structure):
                _fields_ = [("b", Basic), ("io", ctypes.c_uint64 * 6), ("m", ctypes.c_size_t * 4)]
            j = k.CreateJobObjectW(None, None)
            e = Ext()
            e.b.flags = 0x2000                               # KILL_ON_JOB_CLOSE
            k.SetInformationJobObject(j, 9, ctypes.byref(e), ctypes.sizeof(e))
            _JOB = j
        k.AssignProcessToJobObject(_JOB, int(proc._handle))
    except Exception:
        pass


class Engine:
    def __init__(self, exe, model):
        self.exe, self.model = exe, model
        self.proc, self.port, self.key, self.log = None, 0, "", []

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, stopped=lambda: False, wait=240):
        err = ""
        for extra in ([], ["--device", "none"]):             # 顯示卡開不起來就只用處理器再試一次
            if stopped():
                raise Stopped("停止了")
            s = socket.create_server(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
            s.close()
            self.key, self.log = secrets.token_hex(24), []
            env = {k: v for k, v in os.environ.items() if not k.upper().endswith("_PROXY") and not k.startswith(("HF_", "LLAMA_ARG"))}
            env["LLAMA_API_KEY"] = self.key                  # 不放在命令列，別的程式看不到
            cmd = [self.exe, "-m", self.model, "--host", "127.0.0.1", "--port", str(self.port), "-c", "6144", "--parallel", "1", "--jinja",
                   "--offline", "--no-webui", "--cache-ram", "0", "--fit-target", "900", *os.environ.get("AV_LLM_ARGS", "").split(), *extra]       # 顯示卡留 900MB 給預覽
            self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                                         creationflags=(0x08000000 | 0x00004000) if os.name == "nt" else 0)     # 不開黑視窗、優先順序低一級：預覽不卡
            _tie(self.proc)
            threading.Thread(target=self._drain, args=(self.proc,), daemon=True).start()
            end = time.time() + wait
            while time.time() < end and self.alive():
                if stopped():
                    self.close()
                    raise Stopped("停止了")
                if self._ping():
                    return
                time.sleep(0.3)
            err = "\n".join([x for x in self.log if "error" in x.lower() or "fail" in x.lower()][-3:] or self.log[-3:])
            self.close()
        raise AIError("本機 AI 開不起來：" + (err[-300:] or "沒有回應"))

    def _drain(self, p):
        for line in p.stdout:
            self.log.append(line.decode("utf-8", "replace").rstrip())
            del self.log[:-200]

    def _ping(self):
        try:
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
            c.request("GET", "/v1/models", headers={"Authorization": "Bearer " + self.key})
            ok = c.getresponse().status == 200
            c.close()
            return ok
        except OSError:
            return False

    def close(self):
        p, self.proc = self.proc, None
        if p is not None and p.poll() is None:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()

    def chat(self, system, user, schema=None, n=300, temp=0.0, stopped=lambda: False, on_text=None) -> str:
        body = {"model": "local", "stream": True, "temperature": temp, "top_p": 0.9, "max_tokens": n, "cache_prompt": True,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "chat_template_kwargs": {"enable_thinking": False}}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "r", "schema": schema}}
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2)
        out = ""
        try:
            c.request("POST", "/v1/chat/completions", json.dumps(body, ensure_ascii=False).encode(),
                      {"Content-Type": "application/json", "Authorization": "Bearer " + self.key})
            # 第一個字以前可能要讀很久的題目：用短逾時一直看有沒有按「停」
            sock, t0 = c.sock, time.time()
            sock.settimeout(None)
            import select
            while not select.select([sock], [], [], 0.2)[0]:
                if stopped():
                    raise Stopped("停止了")
                if time.time() - t0 > 600 or not self.alive():
                    raise AIError("本機 AI 沒有回應")
            r = c.getresponse()
            if r.status != 200:
                raise AIError(f"本機 AI 回報錯誤 {r.status}：{r.read(300).decode('utf-8', 'replace')}")
            while True:
                line = r.readline()
                if stopped():
                    raise Stopped("停止了")
                if not line:
                    break
                s = line.decode("utf-8", "replace").strip()
                if not s.startswith("data:"):
                    continue
                s = s[5:].strip()
                if s == "[DONE]":
                    break
                ch = json.loads(s).get("choices") or []
                if ch and (ch[0].get("delta") or {}).get("content"):
                    out += ch[0]["delta"]["content"]
                    if on_text:
                        on_text(out)
        except (OSError, http.client.HTTPException) as ex:
            raise AIError(f"跟本機 AI 斷線了（{type(ex).__name__}）") from ex
        finally:
            c.close()
        return out.strip()


class LocalAI(QObject):
    """主視窗用的：ask() 排一件事到背景，好了回主執行緒。同時只做一件；新的會等。"""
    changed = Signal()                          # 狀態變了
    _back = Signal(object, object)              # (fn, 值)：回主執行緒

    def __init__(self, parent=None, chosen=lambda: "", want=lambda: True):
        super().__init__(parent)
        self.chosen = chosen
        self.want = want                        # 設定裡的開關（平常關著）
        self.once = False                       # 只為這一次打開：做完自動關
        self.engine: Engine | None = None
        self.state = "休息"                     # 休息 / 準備 / 想 / 讓位
        self.held = 0                           # >0：匯出中，AI 先讓位
        self.queue: list = []
        self.cur = None
        self.last = 0.0
        self.boot_secs = 0.0
        self._cv = threading.Condition()
        self._quit = False
        self._thread = None
        self._back.connect(lambda fn, v: fn(v))
        self.idle = QTimer(self, interval=20000, timeout=self._idle)
        self.idle.start()

    # ---- 查得到嗎
    def problem(self) -> str:
        """不能用的原因；空字串 = 可以用。"""
        if not find_engine():
            return "這個版本沒有附本機 AI 引擎"
        if not find_model(self.chosen()):
            return f"找不到你選的 AI 模型檔：{self.chosen()}" if self.chosen() else "還沒有 AI 模型"
        return "" if self.on() else OFF

    def on(self) -> bool:
        return bool(self.once or self.want())

    def switch(self, on, once=False):
        """開：用到才載入。關：正在做的停下來，引擎馬上關掉，記憶體和顯示卡都還出來。"""
        self.once = bool(on and once)
        if not self.on():
            self.cancel()
            self._kill()
            self.state = "讓位" if self.held else "休息"
        self.changed.emit()

    def _once_end(self):
        """只開這一次：接著還有下一批（翻譯一次翻幾句）就等它，都沒有了才關。"""
        if self.once:
            QTimer.singleShot(1500, lambda: self.switch(False) if self.once and not self.busy() else None)

    def ready(self) -> bool:
        return not self.problem()

    def _set(self, s):
        if s != self.state:
            self.state = s
            self._back.emit(lambda _v: self.changed.emit(), None)

    # ---- 用
    def ask(self, system, user, done, fail=None, schema=None, n=300, temp=0.0, on_text=None):
        """回傳工作代號（cancel 用）。done(文字)、fail(訊息)、on_text(到目前的文字) 都在主執行緒呼叫。"""
        j = {"a": (system, user, schema, n, temp), "done": done, "fail": fail or (lambda m: None), "text": on_text, "stop": False}
        if not self.on():
            j["fail"](OFF)
            return None
        if self.held:
            j["fail"]("正在匯出影片，AI 先讓出電腦；匯出好了再問我")
            return None
        p = self.problem()
        if p:
            j["fail"](p)
            return None
        with self._cv:
            self.queue.append(j)
            if self._thread is None:
                self._thread = threading.Thread(target=self._loop, daemon=True)
                self._thread.start()
            self._cv.notify()
        return j

    def warm(self):
        """打開助手時先把模型載好，第一句就不用等。"""
        if self.ready() and not self.held and not (self.engine and self.engine.alive()) and not self.queue and self.cur is None:
            self.ask("", "", lambda v: None, n=0)

    def cancel(self, j=None):
        with self._cv:
            for x in ([j] if j else self.queue + [self.cur]):
                if x:
                    x["stop"] = True
            self.queue = [x for x in self.queue if not x["stop"]]

    def busy(self) -> bool:
        return self.cur is not None or bool(self.queue)

    def _loop(self):
        while True:
            with self._cv:
                while not self.queue and not self._quit:
                    self._cv.wait()
                if self._quit:
                    return
                j = self.cur = self.queue.pop(0)
            stopped = lambda: j["stop"] or self._quit or self.held > 0 or not self.on()
            try:
                exe, m = find_engine(), find_model(self.chosen())
                if self.engine is None or not self.engine.alive() or self.engine.model != m:
                    if self.engine:
                        self.engine.close()
                    need, free = need_ram(m), free_ram()
                    if free < need:
                        raise AIError(f"電腦的記憶體不夠：本機 AI 要空出 {need / 1e9:.1f} GB，現在只剩 {free / 1e9:.1f} GB。先關掉一些程式再問我")
                    self._set("準備")
                    t = time.time()
                    self.engine = Engine(exe, m)
                    self.engine.start(stopped)
                    self.boot_secs = time.time() - t
                self._set("想")
                system, user, schema, n, temp = j["a"]
                out = ""
                if n:
                    cb = (lambda s: self._back.emit(j["text"], s)) if j["text"] else None
                    out = self.engine.chat(system, user, schema, n, temp, stopped, cb)
                self._back.emit(j["done"], out)
            except Stopped:
                if self.held:
                    self._back.emit(j["fail"], "正在匯出影片，AI 先讓出電腦；匯出好了再問我")
                else:
                    self._back.emit(j["fail"], "停止了")
            except Exception as ex:
                self._back.emit(j["fail"], "正在匯出影片，AI 先讓出電腦；匯出好了再問我" if self.held else "停止了" if stopped() else str(ex) or type(ex).__name__)
            finally:
                self.last = time.time()
                with self._cv:
                    self.cur = None
                if (self.held or not self.on()) and self.engine:
                    self.engine.close()
                self._back.emit(lambda _v: self._once_end(), None)
                self._set("讓位" if self.held else "可以" if self.engine and self.engine.alive() else "休息")

    def _idle(self):
        if self.engine and self.engine.alive() and not self.busy() and time.time() - self.last > IDLE_SECS:
            self.engine.close()
            self._set("休息")
        elif free_ram() < LOW_RAM:
            self.rest()

    # ---- 讓位、關閉
    def hold(self):
        """匯出開始：馬上關掉引擎，記憶體和顯示卡都還給匯出。"""
        self.held += 1
        self._kill()
        self._set("讓位")

    def _kill(self):
        """馬上關掉引擎，正在想也一樣（作業系統會一次收回它的記憶體和顯示卡）。"""
        if self.engine:
            threading.Thread(target=self.engine.close, daemon=True).start()

    def rest(self):
        """別的工作要用很多記憶體或顯示卡（聽歌詞、去背…）：AI 沒在想就先關掉，下次問再開。"""
        if self.engine and self.engine.alive() and not self.busy():
            self._kill()
            self._set("休息")

    def release(self):
        self.held = max(0, self.held - 1)
        if not self.held:
            self._set("休息")

    def stop(self):
        self._quit = True
        self.idle.stop()
        with self._cv:
            self._cv.notify_all()
        if self.engine:
            self.engine.close()


class Download(QThread):
    """下載模型到共用資料夾：斷了可以接著下載，好了核對官方指紋才算數。不佔用工作列，匯出、剪片照常。"""
    progress = Signal(int)
    ended = Signal(str)                         # 空字串 = 成功

    def __init__(self, name, parent=None):
        super().__init__(parent)
        self.name, self.percent, self._stop = name, 0, False

    def stop(self):
        self._stop = True

    def run(self):
        import hashlib
        import shutil
        import urllib.request
        from . import netgate
        size = CATALOG[self.name][1]
        out = os.path.join(shared_dir(), self.name)
        part = out + ".part"
        try:
            netgate.check("brain", f"{size / 1e9:.1f} GB")
            os.makedirs(shared_dir(), exist_ok=True)
            have = os.path.getsize(part) if os.path.exists(part) else 0
            if have > size:
                os.remove(part)
                have = 0
            if shutil.disk_usage(shared_dir()).free < size - have + (3 << 30):
                raise OSError(f"硬碟空間不夠：還要 {(size - have) / 1e9:.1f} GB，另外留 3 GB 給 Windows 用")
            tries = 0
            while have < size:
                try:
                    req = urllib.request.Request(URL.format(self.name), headers={"User-Agent": "AVStudio", "Range": f"bytes={have}-"})
                    with urllib.request.urlopen(req, timeout=60) as r, open(part, "ab" if r.status == 206 else "wb") as f:
                        if r.status != 206:
                            have = 0
                        while b := r.read(1 << 20):
                            f.write(b)
                            have += len(b)
                            tries = 0
                            if self._stop:
                                return self.ended.emit("下載先暫停。下次會從這裡接著下載，不用重來。")
                            p = min(99, have * 100 // size)
                            if p != self.percent:
                                self.percent = p
                                self.progress.emit(p)
                except OSError:
                    tries += 1
                    have = os.path.getsize(part) if os.path.exists(part) else 0
                    if tries >= 6 or self._stop:
                        raise
                    time.sleep(5 * tries)
            h = hashlib.sha256()
            with open(part, "rb") as f:
                while b := f.read(8 << 20):
                    h.update(b)
            if h.hexdigest() != SHA[self.name]:
                os.remove(part)
                return self.ended.emit("下載的檔案和官方的不一樣，已經丟掉。請再下載一次。")
            os.replace(part, out)
            self.ended.emit("")
        except Exception as ex:
            self.ended.emit(f"沒有下載完：{ex}。按「繼續下載」會從斷掉的地方接著下載。")
