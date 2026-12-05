"""專業設計字型（隨程式附帶在 data/fonts，全部 OFL 開源可商用）。
路徑後面加「#粗細」代表可變字型的粗細，例如 NotoSansTC[wght].ttf#900 = 思源黑體 Black。"""
from __future__ import annotations

import os
from functools import lru_cache

# (顯示名稱, 檔名, 粗細)
BUNDLE = [
    ("思源黑體 特粗（標題）", "NotoSansTC[wght].ttf", 900),
    ("思源黑體 粗", "NotoSansTC[wght].ttf", 700),
    ("思源黑體", "NotoSansTC[wght].ttf", 400),
    ("思源宋體 特粗（電影感）", "NotoSerifTC[wght].ttf", 900),
    ("思源宋體 粗", "NotoSerifTC[wght].ttf", 700),
    ("思源宋體", "NotoSerifTC[wght].ttf", 400),
    ("霞鶩文楷 粗（文青手寫）", "LXGWWenKaiTC-Bold.ttf", None),
    ("霞鶩文楷（文青手寫）", "LXGWWenKaiTC-Regular.ttf", None),
    ("芫荽（圓體手寫）", "Iansui-Regular.ttf", None),
    ("粉圓（可愛）", "Huninn-Regular.ttf", None),
    ("霞鶩漫黑（麥克筆）", "LXGWMarkerGothic-Regular.ttf", None),
    ("Bebas Neue（英文窄體）", "BebasNeue-Regular.ttf", None),
    ("Anton（英文粗體）", "Anton-Regular.ttf", None),
    ("Cinzel（英文電影）", "Cinzel[wght].ttf", 700),
    ("Playfair（英文優雅）", "PlayfairDisplay[wght].ttf", 700),
    ("Great Vibes（英文草寫）", "GreatVibes-Regular.ttf", None),
    ("Pacifico（英文手寫）", "Pacifico-Regular.ttf", None),
    ("Montserrat（英文現代）", "Montserrat[wght].ttf", 800),
    ("Oswald（英文標題）", "Oswald[wght].ttf", 700),
]


@lru_cache(maxsize=1)
def fonts_dir() -> str:
    from .ai_local import data_file
    d = data_file("fonts")
    return d if d and os.path.isdir(d) else ""


def fp(fname: str, weight: int | None = None) -> str:
    """附帶字型的路徑（沒有就回傳空字串）。"""
    d = fonts_dir()
    if not d:
        return ""
    p = os.path.join(d, fname)
    if not os.path.exists(p):
        return ""
    return f"{p}#{weight}" if weight else p


def by_label(label: str) -> str:
    for n, f, w in BUNDLE:
        if n == label:
            return fp(f, w)
    return ""


@lru_cache(maxsize=1)
def bundled() -> list[tuple[str, str]]:
    out = []
    for n, f, w in BUNDLE:
        p = fp(f, w)
        if p:
            out.append((n, p))
    return out


def split(path: str):
    """'檔案#900' → ('檔案', 900)"""
    if path and "#" in path:
        p, w = path.rsplit("#", 1)
        try:
            return p, int(w)
        except ValueError:
            return path, None
    return path, None


def exists(path: str) -> bool:
    return bool(path) and os.path.exists(split(path)[0])


def truetype(path: str, size: int):
    """開字型（可變字型會設好粗細）。"""
    from PIL import ImageFont
    p, w = split(path)
    f = ImageFont.truetype(p, size)
    if w:
        try:
            f.set_variation_by_axes([w])
        except Exception:
            pass
    return f


# 範本、字卡常用的字型（找不到附帶字型時回傳空字串 → 用系統字型）
def TITLE():
    return fp("NotoSansTC[wght].ttf", 900)


def CINEMA():
    return fp("NotoSerifTC[wght].ttf", 900)


def SERIF():
    return fp("NotoSerifTC[wght].ttf", 600)


def HAND():
    return fp("LXGWWenKaiTC-Bold.ttf")


def ROUND():
    return fp("Iansui-Regular.ttf")


def CUTE():
    return fp("Huninn-Regular.ttf")


def MARKER():
    return fp("LXGWMarkerGothic-Regular.ttf")


def LATIN_CINEMA():
    return fp("Cinzel[wght].ttf", 700)


def LATIN_SCRIPT():
    return fp("GreatVibes-Regular.ttf")


def LATIN_DISPLAY():
    return fp("BebasNeue-Regular.ttf")
