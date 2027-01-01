"""下載 llama.cpp 官方 Windows 版引擎（只在打包時用）。固定版本寫在 engine_version.txt；空白＝抓最新並印出來。
Vulkan 版一份就能用 NVIDIA（含 GTX 10 系列）、AMD、Intel，沒有顯示卡時也能只用處理器。"""
import hashlib, io, json, os, shutil, sys, urllib.request, zipfile
from pathlib import Path
here = Path(__file__).parent; pin = (here / "engine_version.txt").read_text().strip() if (here / "engine_version.txt").exists() else ""
def get(u):
    h = {"User-Agent": "avstudio-build"}
    if "api.github.com" in u and os.environ.get("GH_TOKEN"): h["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    return urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=300).read()
base = "https://api.github.com/repos/ggml-org/llama.cpp/releases/"
rels = [json.loads(get(base + "tags/" + pin))] if pin else json.loads(get("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=15"))
for rel in rels:                  # 剛發布的版本檔案可能還沒傳完，往前找一個完整的
    a = next((x for x in rel["assets"] if "win" in x["name"] and "vulkan" in x["name"] and "x64" in x["name"] and x["name"].endswith(".zip")), None)
    if a: break
else: sys.exit("找不到 Windows Vulkan 版")
data = get(a["browser_download_url"]); sha = hashlib.sha256(data).hexdigest()
print("引擎", rel["tag_name"], a["name"], len(data), sha)
if a.get("digest"): assert a["digest"] == "sha256:" + sha, "檔案和官方指紋不同"
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(io.BytesIO(data)) as z:
    for i in z.infolist():
        n = os.path.basename(i.filename)
        if n.lower().endswith(".dll") or n.lower() == "llama-server.exe" or n.upper().startswith("LICENSE"):
            (out / n).write_bytes(z.read(i))
for f in sorted((here.parent / "data" / "licenses" / "llama.cpp").glob("LICENSE*")):   # 官方壓縮檔沒有附 llama.cpp 自己的授權文字，這裡補上
    shutil.copy(f, out / f.name)
assert (out / "llama-server.exe").exists() and (out / "LICENSE-llama.cpp.txt").exists(); (out / "版本.txt").write_text(f"{rel['tag_name']} {a['name']} {sha}", encoding="utf-8")
