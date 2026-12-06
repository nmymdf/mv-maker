"""CI 用：在 exe 分支寫 latest.json（App 的「更新到新版」看這個檔）。"""
import json
import os
import sys

z, out = sys.argv[1], sys.argv[2]
parts = sorted(f for f in os.listdir(out) if f.startswith(z))
sha = open(os.path.join(out, "SHA256.txt")).read().split()[0]
def _notes(ver):
    """從說明文字抓這一版的「新功能」（App 更新前會顯示）。"""
    import re
    mm = ".".join(ver.split(".")[:2])
    try:
        src = open(os.path.join(os.path.dirname(__file__), "..", "studio", "app_actions.py"), encoding="utf-8").read()
    except OSError:
        return []
    m = re.search(r'"【v' + re.escape(mm) + r' 新功能】",(.*?)"【v', src, re.S)
    if not m:
        return []
    out = []
    for line in re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(1)):
        line = line.strip()
        if line:
            out.append(line)
    return out[:14]


info = {"version": os.environ.get("VER", ""), "notes": _notes(os.environ.get("VER", "")), "zip": z, "sha256": sha, "size": os.path.getsize(z),
        "parts": [[f, os.path.getsize(os.path.join(out, f))] for f in parts]}
with open(os.path.join(out, "latest.json"), "w") as f:
    json.dump(info, f, indent=1)
print(json.dumps(info, indent=1))
