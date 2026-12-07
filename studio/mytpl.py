"""我的範本（v3.7.1）：把做好的影片存成範本，下次換一批照片影片，一模一樣的節奏、轉場、特效、字。

存法：專案裡用到的照片影片，照出現順序換成「slot:編號」，其他（轉場、特效、字卡、音效、音樂、關鍵影格…）原封不動。
套用：選取的素材（沒選就用全部）照順序填進去，不夠就輪流用；照片換影片、影片換照片會自動改種類。
存在 %LOCALAPPDATA%\\影音工坊\\我的範本\\名稱.json。
"""
from __future__ import annotations

import json
import os

from mvmaker.core import IMAGE_EXT, VIDEO_EXT


def folder() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "影音工坊", "我的範本")
    os.makedirs(d, exist_ok=True)
    return d


def names() -> list[str]:
    try:
        fs = [f for f in os.listdir(folder()) if f.endswith(".json")]
    except OSError:
        return []
    fs.sort(key=lambda f: -os.path.getmtime(os.path.join(folder(), f)))
    return [f[:-5] for f in fs]


def _is_vis(p):
    return isinstance(p, str) and os.path.splitext(p)[1].lower() in (IMAGE_EXT | VIDEO_EXT)


def save(project, name: str) -> tuple[str, int]:
    """回傳 (檔案路徑, 有幾格素材)。"""
    d = project.to_dict()
    order: list[str] = []
    main_id = project.main_track().id
    clips = sorted(d["clips"], key=lambda c: (c.get("track") != main_id, c.get("start", 0)))

    def slot(p):
        if p not in order:
            order.append(p)
        return f"slot:{order.index(p)}"

    for c in clips:
        if c.get("kind") in ("photo", "video") and _is_vis(c.get("path")):
            c["path"] = slot(c["path"])
        if c.get("scene_media"):
            c["scene_media"] = [slot(m) if _is_vis(m) else m for m in c["scene_media"]]
    d["clips"] = clips
    d["media"] = [m for m in d.get("media", []) if not _is_vis(m)]
    d.pop("path", None)
    d["_mytpl"] = {"slots": len(order), "kinds": ["video" if os.path.splitext(p)[1].lower() in VIDEO_EXT else "photo"
                                                 for p in order]}
    safe = "".join(ch for ch in name if ch not in '\\/:*?"<>|').strip() or "我的範本"
    path = os.path.join(folder(), safe + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    return path, len(order)


def info(name: str) -> dict:
    with open(os.path.join(folder(), name + ".json"), encoding="utf-8") as f:
        d = json.load(f)
    return d.get("_mytpl", {"slots": 0})


def apply(name: str, media: list[str]):
    """回傳新的 Project（素材填好）。"""
    from .model import Project
    from mvmaker.media import probe
    with open(os.path.join(folder(), name + ".json"), encoding="utf-8") as f:
        d = json.load(f)
    vis = [m for m in media if _is_vis(m)]
    if not vis:
        raise ValueError("沒有照片或影片")
    durs = {}

    def fill(s):
        if isinstance(s, str) and s.startswith("slot:"):
            return vis[int(s[5:]) % len(vis)]
        return s

    for c in d["clips"]:
        if c.get("kind") in ("photo", "video") and isinstance(c.get("path"), str) and c["path"].startswith("slot:"):
            newp = fill(c["path"])
            is_vid = os.path.splitext(newp)[1].lower() in VIDEO_EXT
            c["path"] = newp
            c["name"] = os.path.basename(newp)
            if is_vid:
                if newp not in durs:
                    try:
                        durs[newp] = probe(newp)["duration"] or 0
                    except Exception:
                        durs[newp] = 0
                L = durs[newp]
                c["kind"] = "video"
                c["src_len"] = L
                need = c.get("dur", 1) * c.get("speed", 1.0)
                if L and c.get("src_in", 0) + need > L:
                    c["src_in"] = max(0.0, (L - need) * 0.4)
            else:
                c["kind"] = "photo"
                c["src_in"] = 0.0
                c["src_len"] = 0.0
        if c.get("scene_media"):
            c["scene_media"] = [fill(m) for m in c["scene_media"]]
            c["scene_faces"] = []
    d.pop("_mytpl", None)
    d["media"] = list(dict.fromkeys(list(d.get("media", [])) + vis))
    return Project.from_dict(d)


def delete(name: str):
    try:
        os.remove(os.path.join(folder(), name + ".json"))
    except OSError:
        pass
