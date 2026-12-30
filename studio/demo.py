"""示範動畫：左邊每一格縮圖、和點一下後中間播放的示範，都用真正的合成引擎算，
所以看到的效果就是輸出出來的效果。

render(kind, name, W, H, frac) → RGB 畫面（frac 0~1 是示範的進度）
kind：trans 轉場、filter 濾鏡、effect 特效、motion 動態、anim_in / anim_out 進出場、
      style 文字樣式、text_in / text_out / text_loop 文字動畫、sticker 貼圖、card 字卡、
      element 元素、template 風格範本、quick 一鍵成片
"""
from __future__ import annotations

from .proxy import imwrite_u as _imwrite_u

import os
import random
import threading
from collections import OrderedDict

import cv2
import numpy as np

from .model import Clip, Project

_lock = threading.Lock()
_SAMPLES: list[str] = []

KIND_NAMES = {"media": "素材", "pro": "專業範本", "photo3d": "AI 3D 照片", "pack": "素材包", "sig": "招牌鏡頭", "person": "AI 人物特效", "trans": "轉場", "filter": "濾鏡", "effect": "特效", "motion": "動態", "anim_in": "進場動畫",
              "anim_out": "出場動畫", "style": "文字樣式", "text_in": "文字進場", "text_out": "文字出場",
              "text_loop": "文字循環", "sticker": "貼圖", "card": "字卡", "element": "元素",
              "template": "風格範本", "quick": "一鍵成片", "hot": "爆款範本", "hotmy": "用我的照片預覽"}


# ---------------------------------------------------------------- 示範用照片（程式畫，不用外部檔案）
def _sky(h, w, top, bottom):
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    return np.repeat(np.array(top, np.float32) * (1 - y) + np.array(bottom, np.float32) * y, w, axis=1)


def _ridge(img, base, amp, color, seed, freq=3.0):
    h, w = img.shape[:2]
    rng = np.random.default_rng(seed)
    x = np.linspace(0, 1, w)
    y = base * h + amp * h * (np.sin(x * freq * np.pi + rng.uniform(0, 6)) * 0.6
                               + np.sin(x * freq * 2.7 * np.pi + rng.uniform(0, 6)) * 0.3
                               + np.sin(x * freq * 7.1 * np.pi + rng.uniform(0, 6)) * 0.1)
    yy = np.arange(h)[:, None]
    m = yy >= y[None, :]
    img[m] = color
    return img


def _scene(i, W=1280, H=720):
    if i == 0:      # 夕陽山景 + 湖面
        img = _sky(H, W, (60, 70, 140), (250, 160, 90))
        cv2.circle(img, (int(W * 0.68), int(H * 0.46)), int(H * 0.09), (255, 225, 160), -1, cv2.LINE_AA)
        glow = np.zeros_like(img)
        cv2.circle(glow, (int(W * 0.68), int(H * 0.46)), int(H * 0.22), (255, 170, 90), -1, cv2.LINE_AA)
        img = np.clip(img + cv2.GaussianBlur(glow, (0, 0), H * 0.08) * 0.45, 0, 255)
        img = _ridge(img, 0.50, 0.08, (110, 80, 120), 1)
        img = _ridge(img, 0.56, 0.06, (70, 50, 90), 2, 4)
        lake = img[:int(H * 0.62)][::-1][:H - int(H * 0.62)] * 0.6 + np.array((20, 30, 60)) * 0.4
        img[int(H * 0.62):] = lake[:H - int(H * 0.62)]
        for k in range(14):
            y = int(H * 0.64 + k * H * 0.025)
            cv2.line(img, (int(W * 0.6), y), (int(W * 0.76), y), (255, 200, 140), 1, cv2.LINE_AA)
    elif i == 1:    # 藍天海邊
        img = _sky(H, W, (70, 140, 230), (190, 225, 250))
        rng = np.random.default_rng(5)
        for _ in range(6):
            cx, cy = rng.integers(0, W), rng.integers(int(H * 0.05), int(H * 0.35))
            for k in range(5):
                cv2.ellipse(img, (int(cx + k * 38), int(cy + rng.integers(-12, 12))), (60, 26), 0, 0, 360,
                            (250, 250, 252), -1, cv2.LINE_AA)
        img[int(H * 0.52):] = _sky(H - int(H * 0.52), W, (30, 120, 170), (40, 160, 190))
        img[int(H * 0.74):] = _sky(H - int(H * 0.74), W, (235, 210, 160), (220, 190, 140))
        for k in range(5):
            y = int(H * (0.56 + k * 0.035))
            cv2.line(img, (0, y), (W, y + 6), (200, 235, 245), 2, cv2.LINE_AA)
        cv2.circle(img, (int(W * 0.15), int(H * 0.16)), int(H * 0.06), (255, 250, 220), -1, cv2.LINE_AA)
    elif i == 3:    # 森林小路 + 光束
        img = _sky(H, W, (150, 200, 170), (60, 110, 70))
        rng = np.random.default_rng(3)
        for layer, col in enumerate([(70, 120, 80), (45, 90, 55), (25, 60, 35)]):
            for _ in range(18):
                x = int(rng.integers(0, W))
                hh = int(H * (0.5 + 0.15 * layer + rng.random() * 0.2))
                pts = np.array([[x, H - hh], [x - 60 - layer * 20, H], [x + 60 + layer * 20, H]], np.int32)
                cv2.fillPoly(img, [pts], col, cv2.LINE_AA)
        beam = np.zeros_like(img)
        cv2.fillPoly(beam, [np.array([[int(W * 0.55), 0], [int(W * 0.7), 0], [int(W * 0.45), H], [int(W * 0.2), H]],
                                     np.int32)], (255, 240, 190))
        img = img + cv2.GaussianBlur(beam, (0, 0), 40) * 0.25
        cv2.fillPoly(img, [np.array([[int(W * 0.45), int(H * 0.7)], [int(W * 0.55), int(H * 0.7)],
                                     [int(W * 0.75), H], [int(W * 0.25), H]], np.int32)], (150, 120, 85), cv2.LINE_AA)
    elif i == 4:    # 花田 + 藍天
        img = _sky(H, W, (110, 170, 240), (220, 235, 250))
        img = _ridge(img, 0.48, 0.05, (120, 150, 190), 11)
        img[int(H * 0.55):] = _sky(H - int(H * 0.55), W, (90, 150, 70), (60, 120, 40))
        rng = np.random.default_rng(4)
        for _ in range(900):
            y = int(rng.uniform(H * 0.56, H))
            r = int(2 + (y - H * 0.55) / H * 14)
            col = [(250, 120, 160), (250, 220, 90), (255, 255, 255), (200, 120, 230)][int(rng.integers(0, 4))]
            cv2.circle(img, (int(rng.integers(0, W)), y), r, col, -1, cv2.LINE_AA)
    elif i == 5:    # 雪山
        img = _sky(H, W, (40, 90, 170), (170, 200, 235))
        img = _ridge(img, 0.42, 0.18, (235, 240, 250), 21, 2.2)
        img = _ridge(img, 0.6, 0.08, (120, 140, 170), 22, 3)
        img = _ridge(img, 0.75, 0.05, (60, 75, 95), 23, 5)
    elif i == 6:    # 沙漠夕陽
        img = _sky(H, W, (250, 150, 80), (250, 210, 140))
        cv2.circle(img, (int(W * 0.3), int(H * 0.42)), int(H * 0.12), (255, 240, 200), -1, cv2.LINE_AA)
        img = _ridge(img, 0.58, 0.07, (210, 130, 70), 31, 1.5)
        img = _ridge(img, 0.7, 0.06, (180, 100, 55), 32, 2)
        img = _ridge(img, 0.84, 0.05, (140, 75, 40), 33, 2.5)
    elif i == 7:    # 極光夜空
        img = _sky(H, W, (5, 10, 30), (20, 40, 60))
        rng = np.random.default_rng(7)
        for _ in range(220):
            cv2.circle(img, (int(rng.integers(0, W)), int(rng.integers(0, H * 0.6))), 1, (240, 240, 255), -1)
        au = np.zeros_like(img)
        xs = np.arange(W)
        for k, col in enumerate([(60, 255, 150), (80, 200, 255), (180, 90, 255)]):
            ys = (H * (0.25 + 0.08 * k) + np.sin(xs / W * 6 + k) * H * 0.07).astype(int)
            for x in range(0, W, 3):
                cv2.line(au, (x, ys[x]), (x, ys[x] + int(H * 0.18)), col, 3)
        img = img + cv2.GaussianBlur(au, (0, 0), 18) * 0.55
        img = _ridge(img, 0.78, 0.05, (10, 15, 20), 41, 3)
    else:           # 夜晚城市
        img = _sky(H, W, (12, 16, 45), (60, 40, 90))
        rng = np.random.default_rng(9)
        for _ in range(140):
            cv2.circle(img, (int(rng.integers(0, W)), int(rng.integers(0, H * 0.5))), 1, (230, 230, 255), -1)
        x = 0
        while x < W:
            bw, bh = int(rng.integers(50, 120)), int(rng.integers(int(H * 0.25), int(H * 0.7)))
            col = (int(rng.integers(25, 45)), int(rng.integers(25, 45)), int(rng.integers(50, 75)))
            cv2.rectangle(img, (x, H - bh), (x + bw, H), col, -1)
            for wy in range(H - bh + 10, H - 10, 18):
                for wx in range(x + 8, x + bw - 8, 16):
                    if rng.random() < 0.45:
                        cv2.rectangle(img, (wx, wy), (wx + 7, wy + 9), (255, 210, 120), -1)
            x += bw + int(rng.integers(2, 10))
        cv2.circle(img, (int(W * 0.82), int(H * 0.18)), int(H * 0.07), (250, 245, 210), -1, cv2.LINE_AA)
    return np.clip(img, 0, 255).astype(np.uint8)


_REAL_ORDER = ["p_woman_smile", "l_moraine", "c_seoul_neon", "p_man_sunset", "l_lake_sunrise", "f_pizza",
               "p_woman_forest", "l_palm_sunset", "p_woman_curly", "l_alpine", "c_prague_night", "p_hiker_sunrise",
               "p_woman_park", "l_tropical", "f_dish", "l_blossom_lake"]


# 示範照片裡人臉的位置（寬、高的比例）：讓範本對準人臉、人物類招牌鏡頭只用在有人的照片
_FACES = {
    "p_bride_1": (0.56, 0.23), "p_family_2": (0.8, 0.54), "p_fashion_1": (0.45, 0.29), "p_fashion_10": (0.44, 0.48),
    "p_fashion_11": (0.57, 0.28), "p_fashion_2": (0.39, 0.22), "p_fashion_3": (0.53, 0.22), "p_fashion_4": (0.48, 0.28),
    "p_fashion_5": (0.49, 0.2), "p_fashion_6": (0.41, 0.28), "p_fashion_7": (0.49, 0.47), "p_fashion_8": (0.52, 0.28),
    "p_fashion_9": (0.47, 0.39), "p_graduation_1": (0.47, 0.48), "p_graduation_2": (0.49, 0.4), "p_graduation_3": (0.47, 0.25),
    "p_kids_1": (0.57, 0.48), "p_kids_2": (0.67, 0.4), "p_man_1": (0.44, 0.29), "p_man_2": (0.52, 0.34),
    "p_man_3": (0.48, 0.36), "p_man_4": (0.48, 0.44), "p_man_sunset": (0.46, 0.3), "p_selfie_1": (0.55, 0.39),
    "p_selfie_2": (0.51, 0.29), "p_selfie_3": (0.54, 0.35), "p_selfie_4": (0.53, 0.35), "p_selfie_5": (0.61, 0.33),
    "p_woman_curly": (0.51, 0.43), "p_woman_park": (0.5, 0.39), "p_woman_smile": (0.54, 0.25),
    "p_woman_forest": (0.5, 0.3), "p_hiker_sunrise": (0.6, 0.45)}


def _demo_smart(media):
    out = {}
    for m in media:
        n = os.path.splitext(os.path.basename(m))[0]
        info = {}
        try:
            from PIL import Image
            with Image.open(m) as im:
                info["aspect"] = im.width / im.height
        except Exception:
            pass
        if n in _FACES:
            info["face"] = _FACES[n]
        out[m] = info
    return out


# 主題 → 示範照片檔名裡的關鍵字（h_主題_編號.jpg 是 WordPress 免費照片庫 CC0；p_/l_/c_/f_ 是 Pexels）
_TAGS = {
    "人物": ["p_selfie", "p_man", "p_fashion", "p_woman", "p_hiker", "p_two"], "自拍": ["p_selfie", "p_woman"],
    "時尚": ["p_fashion", "p_selfie"],
    "旅行": ["n_hotairballoon", "n_venice", "n_japantemple", "n_castle", "w_travel", "l_", "w_beach", "w_mountain", "w_temple"], "風景": ["n_snowmountain", "n_waterfall", "n_lavenderfield", "n_autumnroad", "n_tropicalisland", "n_lighthouse", "l_", "w_mountain", "w_autumn", "w_snow"],
    "海邊": ["n_sunsetbeach", "n_tropicalisland", "n_coralreef", "w_beach", "l_tropical", "l_palm"], "山": ["n_snowmountain", "n_horse", "w_mountain", "l_alpine", "l_moraine"], "夕陽": ["n_sunsetbeach", "n_hotairballoon_2", "n_citysunset", "sunset", "sunrise"],
    "城市": ["n_skyline", "n_venice", "n_bridgenight", "c_", "w_city", "w_night"], "夜景": ["n_bridgenight", "n_neonlights", "n_milkyway", "n_northernlights", "w_night", "c_", "w_concert"], "汽車": ["n_sportscar", "n_autumnroad", "w_vintage"],
    "朋友": ["p_two", "p_kids", "w_concert", "p_graduation"], "派對": ["w_newyear", "w_concert", "w_birthday"],
    "煙火": ["w_newyear", "w_night"], "家庭": ["p_family", "p_kids", "w_couple"], "孩子": ["p_kids", "p_family"],
    "baby": ["p_kids", "p_family"], "回憶": ["w_vintage", "p_family"], "爺爺奶奶": ["p_family"],
    "情侶": ["w_couple", "w_wedding", "l_palm"], "couple": ["w_couple", "w_wedding"], "婚禮": ["p_bride", "w_wedding", "w_couple", "w_flowers"],
    "美食": ["f_", "w_food", "w_dessert"], "甜點": ["w_dessert", "w_birthday"], "咖啡": ["w_cafe", "w_dessert"],
    "生活": ["w_cafe", "w_flowers", "w_market", "w_city"], "居家": ["p_family", "w_cafe"],
    "四季": ["n_tulips", "n_cherryblossom", "n_autumnroad", "n_sunflower", "n_snowmountain", "w_autumn", "w_snow", "w_flowers", "l_blossom"],
    "運動": ["p_hiker", "w_beach", "w_mountain"], "跳舞": ["n_dancer", "w_concert", "p_fashion"], "寵物": ["w_dog", "w_cat", "h_dog"],
    "狗": ["w_dog", "h_dog"], "貓": ["w_cat"], "聖誕": ["w_xmas", "w_snow"], "生日": ["w_birthday", "w_dessert"],
    "蛋糕": ["w_birthday", "w_dessert"], "畢業": ["p_graduation", "w_graduation"],
}


# 不好看的（糊、太空、太暗、直式裁成橫式只剩一片天）：示範不用
_PLAIN_ONES = {"w_beach_2", "w_beach_3", "w_beach_4", "w_beach_5", "w_cafe_2", "w_city_2", "w_concert_1", "w_dessert_2", "w_dessert_3",
               "w_dog_3", "w_dog_6", "w_food_1", "w_food_2", "w_snow_1", "w_newyear_1", "w_xmas_2", "w_night_1", "w_birthday_5",
               "w_mountain_3", "p_fashion_5", "w_graduation_2", "w_travel_4"}

# v5.3 素材區縮圖用的漂亮橫式照片（顏色一張一張錯開，相鄰的格子看起來都不一樣）
_SHOW = """n_hotairballoon_5 n_sunflower_6 n_northernlights_1 n_tropicalisland_4 p_selfie_1 n_tulips_5 n_japantemple_4 n_coralreef_2 p_man_2
n_snowmountain_3 n_neonlights_5 n_lavenderfield_2 p_kids_3 n_sportscar_4 l_moraine n_dancer_4 n_sunflower_5 n_venice_3 p_graduation_2
n_sunsetbeach_5 n_coralreef_5 n_autumnroad_3 n_bridgenight_4 l_alpine n_lanterns_4 p_selfie_5 n_milkyway_3 n_waterfall_1 n_peacock_2
n_japantemple_1 p_man_4 n_hotairballoon_4 n_neonlights_2 n_butterfly_1 n_coralreef_4 f_pizza n_northernlights_3 n_lighthouse_3 p_kids_1
n_skyline_1 n_fruits_3 n_snowmountain_5 n_hotairballoon_2 n_tulips_4 n_bicycle_5 n_neonlights_4 p_family_1 n_sportscar_5
n_cherryblossom_4 n_bridgenight_6 n_desertdunes_4 n_coralreef_1 w_market_1 n_autumnroad_1 n_sunsetbeach_4 n_japantemple_3 p_fashion_11
n_venice_5 n_lanterns_6 n_skyline_3 w_newyear_2 n_tulips_1 n_castle_6 p_hiker_sunrise n_horse_6 w_wedding_3 n_waterfall_3 n_hotairballoon_3
n_citysunset_2 w_travel_2 n_lighthouse_6 n_northernlights_2 n_train_6 n_sunsetbeach_1 n_milkyway_1""".split()
_SHOW_PEOPLE = "p_selfie_1 p_man_2 p_graduation_2 p_selfie_5 p_man_4 p_kids_1 p_fashion_11 p_family_1 p_graduation_3 p_kids_3".split()

_ORDER: dict = {}


def _order_of(kind, name) -> int:
    """這個東西在它那一頁排第幾個 → 決定用哪一張照片（同一頁相鄰的都不同，而且每次都一樣）。"""
    import zlib
    if kind not in _ORDER:
        names = []
        try:
            from . import fx, textanim, cards, elements
            from .text import TEXT_STYLES
            from .stickers import STICKERS
            from .signature import NAMES
            names = {"trans": fx.TRANSITIONS, "filter": fx.FILTERS, "effect": fx.EFFECTS, "motion": fx.MOTIONS,
                     "anim_in": fx.CLIP_ANIMS_IN, "anim_out": fx.CLIP_ANIMS_OUT, "style": TEXT_STYLES,
                     "text_in": textanim.ALL_IN, "text_out": textanim.ALL_OUT, "text_loop": textanim.ALL_LOOP,
                     "sticker": STICKERS, "sig": NAMES, "card": cards.names() if kind == "card" else [],
                     "element": elements.names() if kind == "element" else []}.get(kind, [])
        except Exception:
            names = []
        _ORDER[kind] = {n: i for i, n in enumerate(n for n in names if n != "無")}
    o = _ORDER[kind].get(name)
    return o if o is not None else zlib.crc32(f"{kind}{name}".encode("utf-8")) % 997


def show_photo(kind, name, k=0, people=False) -> str:
    """縮圖 / 示範用的照片：每一格不同、都是挑過的。k=1 是轉場的第二張。"""
    have = {os.path.splitext(os.path.basename(p))[0]: p for p in _show_files()}
    pool = [n for n in (_SHOW_PEOPLE if people else _SHOW) if n in have]
    if not pool:
        sa = samples_all()
        return sa[(_order_of(kind, name) + k) % len(sa)]
    off = {"trans": 0, "filter": 7, "effect": 19, "motion": 31, "anim_in": 43, "anim_out": 50, "card": 25, "element": 37}.get(kind, 0)
    return have[pool[(_order_of(kind, name) + off + k * 3) % len(pool)]]


_SHOW_FILES: list = []


def _show_files() -> list[str]:
    if not _SHOW_FILES:
        _SHOW_FILES.extend(_photo_files())
    return _SHOW_FILES


def _photo_files() -> list[str]:
    try:
        from .ai_local import data_file
        d = data_file("demo_photos")
    except Exception:
        return []
    if not d or not os.path.isdir(d):
        return []
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith(".jpg"))


def all_photos() -> list[str]:
    """範本示範可以用的照片（不好看的不用）。"""
    return [p for p in _photo_files() if os.path.splitext(os.path.basename(p))[0] not in _PLAIN_ONES]


def themed(tags, key: str, n: int) -> list[str]:
    """照主題挑示範照片；每個範本名稱打亂的順序都不同，所以每一款示範素材都不一樣。"""
    import zlib
    allp = all_photos()
    if len(allp) < 4:
        sa = samples_all()
        return [sa[i % len(sa)] for i in range(n)]
    rnd = random.Random(zlib.crc32(key.encode("utf-8")))
    pick = []
    for tg in tags or []:
        kws = _TAGS.get(tg, ["_" + tg])
        m = [p for p in allp if any(k in os.path.basename(p) for k in kws)]
        rnd.shuffle(m)
        pick += [p for p in m if p not in pick]
    rest = [p for p in allp if p not in pick]
    rnd.shuffle(rest)
    pick += rest
    # 主題照片放前面，但每一款的開頭不一樣
    head = pick[:max(4, min(len(pick), n))]
    out = head + [p for p in pick if p not in head]
    return [out[i % len(out)] for i in range(n)]


def real_photos() -> list[str]:
    """內附的真實示範照片（data/demo_photos，Pexels 免費授權）；沒有就回傳空清單。"""
    try:
        from .ai_local import data_file
        d = data_file("demo_photos")
    except Exception:
        return []
    out = [os.path.join(d, n + ".jpg") for n in _REAL_ORDER]
    return [p for p in out if os.path.exists(p)]


def samples_all() -> list[str]:
    """八張示範照片（專業範本示範用）。有真實照片就用真實照片。"""
    real = real_photos()
    if len(real) >= 8:
        return real[:8]
    s = samples()
    from .proxy import cache_dir
    d = os.path.join(cache_dir(), "demo_v1")
    out = list(s)
    with _lock:
        for i in range(3, 8):
            p = os.path.join(d, f"scene{i}.jpg")
            if not os.path.exists(p):
                _imwrite_u(p, cv2.cvtColor(_scene(i), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 90])
            out.append(p)
    return out


def samples() -> list[str]:
    """三張示範照片（第一次用時畫好存起來）。"""
    global _SAMPLES
    real = real_photos()
    if len(real) >= 3:
        return real[:3]
    with _lock:
        if _SAMPLES and all(os.path.exists(p) for p in _SAMPLES):
            return _SAMPLES
        from .proxy import cache_dir
        d = os.path.join(cache_dir(), "demo_v1")
        os.makedirs(d, exist_ok=True)
        out = []
        for i in range(3):
            p = os.path.join(d, f"scene{i}.jpg")
            if not os.path.exists(p):
                img = _scene(i)
                _imwrite_u(p, cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 90])
            out.append(p)
        _SAMPLES = out
        return out


# ---------------------------------------------------------------- 每一種示範的小專案
def _proj():
    p = Project.new("16:9")
    p.name = "示範"
    return p


def _track(p, kind, name=None):
    for t in p.tracks:
        if t.kind == kind and (name is None or t.name == name):
            return t
    return p.add_track(kind)


def _photo(p, path, start, dur, **kw):
    v = p.main_track()
    c = Clip("photo", v.id, start, dur, path, name=os.path.basename(path), **kw)
    p.clips.append(c)
    return c


def _dark(p, dur):
    """文字、貼圖的示範底色：深色（像 Filmora，看得清楚字和圖的樣子）。"""
    p.clips.append(Clip("color", p.main_track().id, 0, dur, "", fill_color="#23262E"))


def _demo_lyrics():
    rows = []
    for i, t in enumerate(["回到此刻", "聽心如初", "風輕輕吹過", "我們的歌"]):
        a = 2.5 + i * 3.2
        rows.append({"start": a, "end": a + 2.9, "text": t,
                     "words": [{"start": a + k * 0.35, "end": a + k * 0.35 + 0.3, "word": ch}
                               for k, ch in enumerate(t)]})
    return rows


def build(kind: str, name: str):
    """回傳 (專案, 示範開始秒, 示範結束秒)。"""
    s = samples()
    p = _proj()
    if kind == "media":
        from mvmaker.media import probe
        ext = os.path.splitext(name)[1].lower()
        from mvmaker.core import VIDEO_EXT
        if ext in VIDEO_EXT:
            d = probe(name)["duration"] or 5.0
            span = min(d, 8.0)
            p.clips.append(Clip("video", p.main_track().id, 0, span, name, name=os.path.basename(name), src_len=d))
            return p, 0.0, span
        _photo(p, name, 0, 3.0)
        return p, 0.0, 3.0
    if kind == "sig":
        from .signature import DEMO
        ph, y = DEMO.get(name, ("p_woman_smile", 0.2))
        real = [x for x in real_photos() if ph in x]
        path = real[0] if real else samples_all()[3]
        _photo(p, path, 0, 3.2, sig=name, y=y if real else 0.0)
        return p, 0.0, 3.2
    if kind == "pack":
        from . import packs
        path = packs.by_label(name)
        _photo(p, s[1], 0, 4.0)
        if path:
            tr = p.add_track("video")
            p.clips.extend(packs.overlay_clips(tr.id, path, 0, 4.0))
        return p, 0.0, 4.0
    if kind == "photo3d":
        _photo(p, show_photo(kind, name, people=True), 0, 3.0, photo3d=name, photo3d_amount=1.4)
        return p, 0.0, 3.0
    if kind == "trans":
        _photo(p, show_photo(kind, name), 0, 2.4)
        _photo(p, show_photo(kind, name, 1), 2.4, 2.4, trans=name, trans_dur=1.2)
        return p, 1.6, 4.4
    if kind == "filter":
        _photo(p, show_photo(kind, name), 0, 3.0, filter=name, filter_amount=1.0)
        return p, 0.0, 3.0
    if kind == "effect":
        _photo(p, show_photo(kind, name), 0, 3.0, effect=name)
        return p, 0.0, 3.0
    if kind == "motion":
        _photo(p, show_photo(kind, name), 0, 3.0, motion=name)
        return p, 0.0, 3.0
    if kind in ("anim_in", "anim_out"):
        _dark(p, 3.0)
        v2 = p.add_track("video")
        c = Clip("photo", v2.id, 0.3, 2.4, show_photo(kind, name), scale=0.7, **{kind: name})
        p.clips.append(c)
        return p, 0.0, 3.0
    if kind in ("style", "text_in", "text_out", "text_loop"):
        from .text import TEXT_STYLES
        _dark(p, 3.4)
        tx = _track(p, "text")
        c = Clip("text", tx.id, 0.2, 3.0, text="影音工坊" if kind != "style" else "標題文字", font_size=370)
        st = TEXT_STYLES.get(name if kind == "style" else "金色質感", {})
        for k, v in st.items():
            if hasattr(c, k):
                setattr(c, k, v)
        if kind == "style":
            c.text_in = "淡入"
        else:
            setattr(c, kind, name)
            if kind == "text_out":
                c.text_in = "無"
        p.clips.append(c)
        return p, 0.0, 3.4
    if kind == "sticker":
        from .stickers import sticker_path
        _dark(p, 3.0)
        v2 = p.add_track("video")
        p.clips.append(Clip("photo", v2.id, 0.1, 2.8, sticker_path(name), scale=0.8, fit="完整顯示",
                            anim_in="彈出", anim_out="淡出"))
        return p, 0.0, 3.0
    if kind == "card":
        from . import cards
        d = cards.default_dur(name)
        _photo(p, show_photo(kind, name), 0, d)
        tx = _track(p, "text")
        p.clips.append(Clip("card", tx.id, 0, d, card=name, text=cards.sample_text(name), name=name))
        return p, 0.0, d
    if kind == "element":
        from . import elements
        bg = elements.is_background(name)
        if not bg:
            _photo(p, show_photo(kind, name), 0, 3.0)
            v2 = p.add_track("video")
            p.clips.append(Clip("element", v2.id, 0, 3.0, elem=name, name=name))
        else:
            p.clips.append(Clip("element", p.main_track().id, 0, 3.0, elem=name, name=name))
        return p, 0.0, 3.0
    if kind == "template":
        from .templates import apply_template
        for i in range(3):
            _photo(p, themed(["旅行", "人物"], name, 3)[i], i * 2.6, 2.6)
        tx = _track(p, "text")
        p.clips.append(Clip("text", tx.id, 3.0, 2.2, text="我們的故事", font_size=90))
        apply_template(p, name, "我們的故事")
        end = max(c.end for c in p.clips)
        outro = [c.start for c in p.clips if c.auto == "範本" and c.kind == "card" and c.start > 0.5]
        # 示範重點放在風格本身：片尾名單只看開頭一點
        return p, 0.0, min(end, (min(outro) + 2.0) if outro else end)
    if kind == "hotmy":
        # 剪同款：用爸爸放進格子的照片預覽（name = "範本名|編號"，素材在 MY_MEDIA）
        from .tpl2 import build_pro
        tname = name.split("|")[0]
        media = list(MY_MEDIA.get(name) or [])
        p.ratio = MY_RATIO.get(name, "16:9")
        if not media:
            return build("hot", tname)
        smart = None
        try:
            from .tpl2 import smart_analyze
            smart = smart_analyze(media)
        except Exception:
            smart = None
        build_pro(p, tname, media, None, MY_TITLE or "我們的故事", smart=smart, beats=None)
        D = p.duration()
        return p, 0.0, min(D, 20.0)
    if kind == "hot":
        from . import hot as _hot
        from .tpl2 import build_pro, PRO
        t = PRO[name]
        need = max(6, min(24, _hot.slot_count(name)))
        media = themed(t.get("theme"), name, need)
        rows = None
        if t.get("lyric"):
            rows = _demo_lyrics()
        build_pro(p, name, media, None, "ARCHIE" if "名字" in name else "我們的故事", subs=rows,
                  smart=_demo_smart(media), beats=None)
        D = p.duration()
        return p, 0.0, min(D, 18.0)
    if kind == "pro":
        from .tpl2 import build_pro
        from .tpl2 import PRO
        _CAT_THEME = {"婚禮浪漫": ["婚禮", "情侶"], "旅行 Vlog": ["旅行", "海邊"], "美食": ["美食"], "回憶溫馨": ["家庭", "回憶"],
                      "運動活力": ["運動"], "節慶派對": ["派對", "生日"], "時尚潮流": ["時尚", "人物"],
                      "科技未來": ["城市", "夜景"], "電影感": ["風景", "城市"]}
        media = themed(_CAT_THEME.get(PRO[name]["cat"], ["人物", "旅行"]), name, 12)
        rows = _demo_lyrics() if PRO[name]["cat"] == "歌詞 MV" else None
        build_pro(p, name, media, None, "我們的故事", subs=rows, smart=_demo_smart(media))
        D = p.duration()
        return p, 0.0, min(D, 16.0)
    if kind == "quick":
        from .templates import build_quick
        build_quick(p, name, list(s) + list(s[:2]), None, "我們的故事",
                    beats=[i * 0.5 for i in range(200)], durations={})
        return p, 0.0, p.duration()
    raise KeyError(kind)


# ---------------------------------------------------------------- 算畫面
MY_RATIO: dict = {}      # 剪同款預覽的比例（直式專案就看到直式）
MY_MEDIA: dict = {}      # 剪同款預覽用：key → 素材清單
MY_TITLE = ""


class Renderer:
    """每個執行緒自己用一個（Engine 不能共用）。"""

    def __init__(self, max_items=12):
        self._items: OrderedDict = OrderedDict()   # (kind,name,W,H) -> (engine, t0, t1)
        self.max_items = max_items

    def _get(self, kind, name, W, H):
        from .engine import Engine
        key = (kind, name, W, H)
        it = self._items.get(key)
        if it is None:
            p, t0, t1 = build(kind, name)
            eng = Engine(p, W, H, 30, preview=True)
            eng.may_ask = False
            it = (eng, t0, t1)
            self._items[key] = it
            while len(self._items) > self.max_items:
                _, old = self._items.popitem(last=False)
                try:
                    old[0].close()
                except Exception:
                    pass
        else:
            self._items.move_to_end(key)
        return it

    def duration(self, kind, name):
        p, t0, t1 = build(kind, name) if kind == "media" else (None, None, None)
        if p is not None:
            return t1 - t0
        key = next((k for k in self._items if k[0] == kind and k[1] == name), None)
        if key:
            _, t0, t1 = self._items[key]
            return t1 - t0
        p, t0, t1 = build(kind, name)
        return t1 - t0

    def frame(self, kind, name, W, H, frac) -> np.ndarray:
        if kind == "person":
            from .ai3d import person_fx
            img, a = _person_sample(W, H)
            return person_fx(img, a, name, frac * 3.0)
        if kind == "filter":
            # 濾鏡：金線從左掃到右，左邊是套用後、右邊是原圖，一眼看出差別
            eng, t0, t1 = self._get(kind, name, W, H)
            after = eng.frame(1.0)
            before = _plain(W, H, show_photo(kind, name))
            f = 0.5 - 0.42 * np.cos(frac * 2 * np.pi)
            x = int(W * f)
            out = before.copy()
            out[:, :x] = after[:, :x]
            cv2.line(out, (x, 0), (x, H), (232, 184, 74), max(1, W // 160), cv2.LINE_AA)
            return out
        eng, t0, t1 = self._get(kind, name, W, H)
        out = eng.frame(t0 + (t1 - t0) * min(0.999, max(0.0, frac)))
        if kind == "photo3d":
            from .ai3d import has_depth_model
            if not has_depth_model():
                out = out.copy()
                cv2.rectangle(out, (0, H - max(14, H // 6)), (W, H), (0, 0, 0), -1)
                from .text import _font
                from PIL import Image, ImageDraw
                im = Image.fromarray(out)
                dr = ImageDraw.Draw(im)
                f = _font(__import__("studio.text", fromlist=["default_font"]).default_font(True), max(9, H // 9))
                dr.text((W // 2, H - max(7, H // 12)), "雙擊後下載 AI 模型就看得到", font=f, fill=(232, 184, 74), anchor="mm")
                out = np.asarray(im)
        return out

    def still(self, kind, name, W, H) -> np.ndarray:
        """格子平常顯示的一張：轉場＝兩張照片正在換、濾鏡＝套用後、文字＝字都出現了、範本＝最漂亮的一格。"""
        if kind == "filter":
            eng, _, _ = self._get(kind, name, W, H)
            return eng.frame(1.0)
        fr = {"trans": (0.44, 0.52, 0.36, 0.6), "anim_in": (0.17, 0.21, 0.27), "anim_out": (0.84, 0.8, 0.74),
              "text_in": (0.17, 0.22, 0.3), "text_out": (0.84, 0.78, 0.7), "sig": (0.62, 0.45), "style": (0.5,),
              "sticker": (0.5,), "text_loop": (0.4,), "card": (0.45, 0.6, 0.3),
              "hot": (0.22, 0.45, 0.68), "pro": (0.25, 0.5, 0.72), "template": (0.3, 0.5, 0.7)}.get(kind, (0.5,))
        best, score = None, -1.0
        for f in fr:
            im = self.frame(kind, name, W, H, f)
            q = _liveliness(im)
            if q > score:
                best, score = im.copy(), q
            if kind in ("trans", "anim_in", "anim_out", "text_in", "text_out", "card", "sig") and q > 26:
                break                       # 這幾種照順序挑第一張看得清楚的（整片黑、整片白就換下一個時間）
        return best

    def close(self):
        for eng, _, _ in self._items.values():
            try:
                eng.close()
            except Exception:
                pass
        self._items.clear()


def _liveliness(im) -> float:
    """畫面豐富程度：明暗變化＋顏色鮮豔。"""
    a = im.astype(np.float32)
    return float(a.mean(axis=2).std() + 0.35 * (a.max(axis=2) - a.min(axis=2)).mean())


_plain_cache: dict = {}


def _plain(W, H, path):
    k = (W, H, path)
    if k not in _plain_cache:
        from .engine import load_picture
        from mvmaker.media import fit_cover
        while len(_plain_cache) > 12:
            _plain_cache.pop(next(iter(_plain_cache)))
        img = load_picture(path, max(W, H) * 2)[:, :, :3]
        _plain_cache[k] = fit_cover(np.ascontiguousarray(img), W, H)
    return _plain_cache[k]


_person_cache: dict = {}


def _person_sample(W, H):
    """示範用：有真實人像照片和 AI 去背模型時用真人；否則風景 + 畫出來的剪影。"""
    k = (W, H)
    if k in _person_cache:
        return _person_cache[k]
    real = [p for p in real_photos() if "p_woman_curly" in p]
    try:
        from .ai_local import has_model, PersonSegmenter
        if real and has_model("u2netp"):
            from .engine import load_picture
            from mvmaker.media import fit_cover
            img = fit_cover(np.ascontiguousarray(load_picture(real[0], max(W, H) * 2)[:, :, :3]), W, H).copy()
            a = PersonSegmenter().mask(img)
            if a is not None and a.max() > 40:
                if a.shape[:2] != img.shape[:2]:
                    a = cv2.resize(a, (W, H))
                _person_cache[k] = (img, a)
                return img, a
    except Exception:
        pass
    from .engine import load_picture
    from mvmaker.media import fit_cover
    bg = fit_cover(np.ascontiguousarray(load_picture(samples_all()[4], max(W, H) * 2)[:, :, :3]), W, H).copy()
    a = np.zeros((H, W), np.uint8)
    cx = W // 2
    u = H / 100
    cv2.ellipse(a, (cx, int(38 * u)), (int(9 * u), int(11 * u)), 0, 0, 360, 255, -1, cv2.LINE_AA)       # 頭
    cv2.rectangle(a, (cx - int(4 * u), int(47 * u)), (cx + int(4 * u), int(53 * u)), 255, -1)           # 脖子
    pts = np.array([[cx - int(22 * u), H], [cx - int(19 * u), int(60 * u)], [cx - int(10 * u), int(52 * u)],
                    [cx + int(10 * u), int(52 * u)], [cx + int(19 * u), int(60 * u)], [cx + int(22 * u), H]], np.int32)
    cv2.fillPoly(a, [pts], 255, cv2.LINE_AA)
    a = cv2.GaussianBlur(a, (0, 0), 1.2)
    person = np.zeros((H, W, 3), np.uint8)
    yy = np.linspace(0, 1, H)[:, None]
    person[:] = 0
    person[..., 0] = (70 + 60 * yy).astype(np.uint8)
    person[..., 1] = (50 + 40 * yy).astype(np.uint8)
    person[..., 2] = (90 + 80 * yy).astype(np.uint8)
    cv2.ellipse(person, (cx, int(38 * u)), (int(9 * u), int(11 * u)), 0, 0, 360, (235, 200, 170), -1, cv2.LINE_AA)
    cv2.ellipse(person, (cx, int(33 * u)), (int(10 * u), int(7 * u)), 0, 180, 360, (40, 30, 25), -1, cv2.LINE_AA)
    af = a.astype(np.float32)[..., None] / 255
    img = (bg * (1 - af) + person * af).astype(np.uint8)
    _person_cache[k] = (img, a)
    return img, a
