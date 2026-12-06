"""CI 用：在 exe 分支寫 latest.json（App 的「更新到新版」看這個檔）。"""
import json
import os
import sys

z, out = sys.argv[1], sys.argv[2]
parts = sorted(f for f in os.listdir(out) if f.startswith(z))
sha = open(os.path.join(out, "SHA256.txt")).read().split()[0]
info = {"version": os.environ.get("VER", ""), "zip": z, "sha256": sha, "size": os.path.getsize(z),
        "parts": [[f, os.path.getsize(os.path.join(out, f))] for f in parts]}
with open(os.path.join(out, "latest.json"), "w") as f:
    json.dump(info, f, indent=1)
print(json.dumps(info, indent=1))
