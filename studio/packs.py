"""素材包：爸爸自己下載的真實光效影片（漏光、灰塵、散景、粒子…）。

放在一個資料夾裡（預設 %LOCALAPPDATA%\\影音工坊\\素材包，可以在左邊「元素」頁換資料夾）。
- 元素頁「我的素材包」會列出來，點一下看示範、雙擊疊到畫面上（濾色混合，黑色變透明）。
- 專業範本要用程式畫的光效時，資料夾裡有名字相符的真實影片就改用真實影片。
免費來源：Pexels、Mixkit、Pixabay（搜尋 light leak / dust / bokeh / particles）。
"""
from __future__ import annotations

import os

from mvmaker.core import VIDEO_EXT

# 範本裡的程式光效 → 檔名關鍵字（檔名含任一個就算）
KEYWORDS = {
    "漏光": ("漏光", "leak", "light leak", "lightleak", "flare", "光"),
    "灰塵": ("灰塵", "dust", "grain", "film", "scratch", "刮痕", "底片"),
    "散景": ("散景", "bokeh", "光斑"),
    "粒子": ("粒子", "particle", "sparkle", "glitter", "金粉", "星"),
    "光束": ("光束", "sunbeam", "ray", "god ray"),
    "煙霧": ("煙", "smoke", "fog", "霧"),
    "雪": ("雪", "snow"),
    "雨": ("雨", "rain"),
    "火": ("火", "fire", "spark", "ember"),
}

_cfg = {"dir": None}


def default_dir() -> str:
    from . import proxy
    return os.path.join(os.path.dirname(proxy.cache_dir()), "素材包")


def pack_dir() -> str:
    d = _cfg["dir"] or os.environ.get("AV_PACK_DIR") or default_dir()
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


def set_dir(d: str):
    _cfg["dir"] = d or None


def files() -> list[str]:
    """資料夾裡（含子資料夾）的影片，完整路徑，依名稱排序。"""
    out = []
    d = pack_dir()
    for root, _dirs, fs in os.walk(d):
        for f in fs:
            if os.path.splitext(f)[1].lower() in VIDEO_EXT:
                out.append(os.path.join(root, f))
    return sorted(out, key=lambda p: os.path.relpath(p, d).lower())


def label(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0]


def by_label(name: str) -> str | None:
    for p in files():
        if label(p) == name or p == name:
            return p
    return None


def match(element_name: str, seed: int = 0) -> str | None:
    """程式光效名稱（例如「漏光暖橘」）→ 資料夾裡相符的真實影片；沒有就 None。"""
    fs = files()
    if not fs:
        return None
    for key, words in KEYWORDS.items():
        if key in element_name:
            hits = [p for p in fs if any(w.lower() in os.path.relpath(p, pack_dir()).lower() for w in words)]
            if hits:
                return hits[seed % len(hits)]
    return None


_dur_cache: dict = {}


def duration(path: str) -> float:
    if path not in _dur_cache:
        from mvmaker.media import probe
        try:
            _dur_cache[path] = float(probe(path)["duration"] or 0)
        except Exception:
            _dur_cache[path] = 0.0
    return _dur_cache[path]


def overlay_clips(track_id: str, path: str, start: float, dur: float, opacity=1.0, blend="濾色"):
    """把一段素材包影片鋪滿 start~start+dur（影片太短就一段接一段重複）。回傳 Clip 清單。"""
    from .model import Clip
    d = duration(path) or dur
    out = []
    t = start
    end = start + dur
    while t < end - 0.05:
        seg = min(d, end - t)
        c = Clip("video", track_id, round(t, 3), round(seg, 3), path, name=label(path), src_len=d,
                 opacity=opacity, blend=blend, mute=True, volume=0.0)
        out.append(c)
        t += seg
        if len(out) > 400:
            break
    return out


# 推薦下載（都是免費素材網站的搜尋頁；下載後檔名保留英文關鍵字，範本才找得到）
RECOMMEND = [
    ("漏光 light leak", "https://mixkit.co/free-stock-video/light-leak/", "https://www.pexels.com/search/videos/light%20leak/"),
    ("灰塵底片 film dust", "https://mixkit.co/free-stock-video/film/", "https://www.pexels.com/search/videos/film%20dust/"),
    ("光斑 bokeh", "https://mixkit.co/free-stock-video/bokeh/", "https://www.pexels.com/search/videos/bokeh/"),
    ("金粉粒子 particles", "https://mixkit.co/free-stock-video/particles/", "https://www.pexels.com/search/videos/gold%20particles/"),
    ("燒片轉場 film burn", "https://mixkit.co/free-stock-video/film-burn/", "https://www.pexels.com/search/videos/film%20burn/"),
    ("煙霧 smoke", "https://mixkit.co/free-stock-video/smoke/", "https://www.pexels.com/search/videos/smoke%20black%20background/"),
    ("下雪 snow", "https://mixkit.co/free-stock-video/snow/", "https://www.pexels.com/search/videos/snow%20overlay/"),
    ("火花 sparks", "https://mixkit.co/free-stock-video/sparks/", "https://www.pexels.com/search/videos/sparks%20black%20background/"),
]
