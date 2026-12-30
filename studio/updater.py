"""一鍵更新（v3.3）：只下載有改過的檔案。

GitHub exe 分支有 latest.json（版本、zip 分段、每段大小）。zip 的目錄在檔案最後面，
用 HTTP Range 只讀目錄，再跟電腦裡的檔案比 CRC：一樣的不下載，不一樣的才抓那一段解壓。
下載好放在暫存資料夾，App 關掉後由一個小 PowerShell 腳本蓋過去，再重新打開。
"""
from __future__ import annotations

import json
import os
import struct
import sys
import urllib.request
import zlib

RAW = "https://raw.githubusercontent.com/nmymdf/mv-maker/exe/"
UA = {"User-Agent": "AVStudio-updater"}


def _get(url, rng=None, timeout=60) -> bytes:
    from . import netgate
    netgate.check("update")
    h = dict(UA)
    if rng:
        h["Range"] = f"bytes={rng[0]}-{rng[1]}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
        data = r.read()
        if rng and r.status == 200:          # 伺服器不支援分段：自己切
            data = data[rng[0]:rng[1] + 1]
        return data


def vtuple(v: str):
    out = []
    for x in (v or "0").split("."):
        try:
            out.append(int(x))
        except ValueError:
            out.append(0)
    return tuple(out + [0] * (3 - len(out)))


def latest() -> dict | None:
    """網路上最新版的資訊；連不上回傳 None。"""
    try:
        info = json.loads(_get(RAW + "latest.json", timeout=15).decode("utf-8"))
        if info.get("version") and info.get("parts"):
            return info
    except Exception:
        return None
    return None


def is_newer(info: dict | None, current: str) -> bool:
    return bool(info) and vtuple(info["version"]) > vtuple(current)


def install_dir() -> str | None:
    """打包版的安裝資料夾（AVStudio.exe 所在）；用原始碼跑時回傳 None。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.environ.get("AV_UPDATE_DIR") or None


class Remote:
    """把好幾段 .partNN 當成一個大檔來讀。"""

    def __init__(self, info):
        self.parts = []
        off = 0
        for name, size in info["parts"]:
            self.parts.append((off, int(size), RAW + name))
            off += int(size)
        self.size = off
        self.bytes_read = 0

    def read(self, off, n) -> bytes:
        out = b""
        end = off + n
        for p0, sz, url in self.parts:
            p1 = p0 + sz
            a, b = max(off, p0), min(end, p1)
            if a < b:
                out += _get(url, (a - p0, b - p0 - 1))
        self.bytes_read += len(out)
        return out


def central_dir(rem: Remote) -> list[dict]:
    tail_n = min(rem.size, 70000)
    tail = rem.read(rem.size - tail_n, tail_n)
    i = tail.rfind(b"PK\x05\x06")
    if i < 0:
        raise ValueError("找不到 zip 目錄")
    _, _, _, _, n_ent, cd_size, cd_off, _ = struct.unpack("<IHHHHIIH", tail[i:i + 22])
    cd = rem.read(cd_off, cd_size)
    ents, p = [], 0
    for _ in range(n_ent):
        if cd[p:p + 4] != b"PK\x01\x02":
            break
        (_, _, _, flags, method, _, _, crc, csize, usize, nlen, xlen, clen, _, _, _, lho) = \
            struct.unpack("<IHHHHHHIIIHHHHHII", cd[p:p + 46])
        name = cd[p + 46:p + 46 + nlen].decode("utf-8" if flags & 0x800 else "cp437")
        p += 46 + nlen + xlen + clen
        if name.endswith("/"):
            continue
        ents.append({"name": name.replace("\\", "/"), "crc": crc, "csize": csize, "usize": usize, "method": method,
                     "lho": lho})
    return ents


def _rel(name):
    """zip 裡的 "AVStudio/xxx" → 安裝資料夾裡的 "xxx"。"""
    parts = name.split("/", 1)
    return parts[1] if len(parts) == 2 and parts[0].lower() == "avstudio" else name


def _crc_file(path):
    c = 0
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                return c & 0xFFFFFFFF
            c = zlib.crc32(b, c)


def plan(ents, inst, progress=None, cancelled=lambda: False):
    """要更新的檔案（電腦裡沒有、大小不同、或 CRC 不同）。"""
    need = []
    for k, e in enumerate(ents):
        if cancelled():
            raise RuntimeError("已取消")
        lp = os.path.join(inst, _rel(e["name"]))
        try:
            if os.path.getsize(lp) == e["usize"] and _crc_file(lp) == e["crc"]:
                continue
        except OSError:
            pass
        need.append(e)
        if progress:
            progress(k / max(1, len(ents)))
    return need


def download(rem: Remote, need, staging, progress=None, cancelled=lambda: False, log=None):
    total = sum(e["csize"] for e in need) or 1
    done = 0
    for e in need:
        if cancelled():
            raise RuntimeError("已取消")
        hdr = rem.read(e["lho"], 30)
        nlen, xlen = struct.unpack("<HH", hdr[26:30])
        data = rem.read(e["lho"] + 30 + nlen + xlen, e["csize"])
        if e["method"] == 8:
            raw = zlib.decompress(data, -15)
        elif e["method"] == 0:
            raw = data
        else:
            raise ValueError(f"不支援的壓縮方式 {e['method']}")
        if (zlib.crc32(raw) & 0xFFFFFFFF) != e["crc"]:
            raise ValueError("下載的檔案檢查碼不對：" + e["name"])
        out = os.path.join(staging, _rel(e["name"]))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "wb") as f:
            f.write(raw)
        done += e["csize"]
        if progress:
            progress(done / total)
        if log:
            log(f"下載 {_rel(e['name'])}")


def apply_script(staging, inst, pid) -> str:
    """寫一個 PowerShell 腳本：等 App 關掉 → 新檔案蓋過去 → 重新打開。"""
    exe = os.path.join(inst, "AVStudio.exe")
    ps = f"""$ErrorActionPreference = 'SilentlyContinue'
$p = Get-Process -Id {int(pid)}
if ($p) {{ $p.WaitForExit(60000) | Out-Null }}
Start-Sleep -Milliseconds 800
$ok = $false
for ($i = 0; $i -lt 15 -and -not $ok; $i++) {{
  try {{
    Copy-Item -Path (Join-Path '{_ps(staging)}' '*') -Destination '{_ps(inst)}' -Recurse -Force -ErrorAction Stop
    $ok = $true
  }} catch {{ Start-Sleep -Seconds 1 }}
}}
if ($ok) {{ Remove-Item '{_ps(staging)}' -Recurse -Force }}
Start-Process -FilePath '{_ps(exe)}'
"""
    path = os.path.join(os.path.dirname(staging), "套用更新.ps1")
    with open(path, "w", encoding="utf-8-sig") as f:
        f.write(ps)
    return path


def _ps(s):
    return s.replace("'", "''")


def run_script(path):
    import subprocess
    flags = 0
    if os.name == "nt":
        flags = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File",
                      path], creationflags=flags, close_fds=True)


def staging_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "影音工坊", "更新暫存")
    return d
