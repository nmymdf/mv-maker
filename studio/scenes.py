"""爆款場景（v3.2）：剪映、抖音、Filmora 最紅的「格式型」畫面。

一個場景 = 一個片段同時用好幾張素材排出整個畫面（照片牆、九宮格、取景框、日記本、VHS、今昔對比、倒數…）。
片段欄位：Clip.scene（名稱）、Clip.scene_media（素材清單）、Clip.scene_text（字，用「|」分段）、Clip.scene_beat（一拍幾秒）。
引擎遇到 scene 不是「無」的片段，就呼叫 render() 拿一整張畫面，後面的調色、濾鏡、轉場照常。
全部程式即時畫，沒有外部圖檔。
"""
from __future__ import annotations

import math
import os
import random
import zlib
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import accel as _acc

# 名稱: (需要幾張素材, 預設字, 說明)
SCENES = {
    "照片牆滾動": (12, "", "斜斜的 3D 照片牆往上滾，最後拉平"),
    "九宮格卡點": (9, "", "九宮格一拍亮一格，最後中間那張放大全螢幕"),
    "照片牆拉近": (12, "", "整面照片牆，鏡頭一路推進其中一張"),
    "雜誌拼貼": (5, "OUR STORY", "白框照片一拍掉一張，最後大標題"),
    "拍立得相簿": (5, "美好的一天|那天的我們|一起去冒險", "拍立得一張一張疊上去，手寫字"),
    "相機取景框": (6, "", "相機觀景窗：REC、對焦框、快門閃一下換下一張"),
    "日記本": (3, "今天天氣很好|我們一起出去走走|想把這一刻記下來", "筆記本紙張、膠帶貼照片、手寫日記"),
    "VHS 錄影帶": (5, "", "老錄影帶：掃描線、色偏、PLAY ▶、日期"),
    "停格動畫": (8, "", "一秒 6 格的停格動畫，畫面微微抖動"),
    "照片翻書": (6, "", "一拍翻一頁，像翻相簿"),
    "今昔對比": (2, "2016|2026", "左邊以前（泛黃）、右邊現在，分隔線滑過"),
    "變身對比": (2, "BEFORE|AFTER", "前後對比：黑白暗 → 閃光 → 彩色閃亮"),
    "年度進度條": (6, "2026|已經過去一半|50", "大大的年份＋進度條跑到 50%"),
    "倒數計時": (5, "5|新年快樂", "大數字一拍一個倒數，最後一句祝福"),
    "十二個月": (12, "2026", "1 月到 12 月，一個月一張"),
    "文字快閃": (4, "這就是|我們的|夏天", "一拍一個大字，背景照片 / 黑 / 金輪流"),
    "多重宇宙": (1, "MULTIVERSE", "同一張照片九種平行世界的顏色，再衝進其中一個"),
    "名字速度": (2, "NAME", "一拍一個字母，照片在字裡面"),
    "底片膠卷": (8, "", "底片膠卷橫向捲過，有齒孔"),
    "手機相簿": (5, "", "手機畫面一張一張滑過去"),
    "三格分屏": (3, "", "三條直條輪流滑進來，最後合成一張"),
    "雙重曝光": (2, "", "人像和風景疊在一起（雙重曝光）"),
    "照片散落": (6, "", "照片一張張轉著飛到桌上"),
    "回憶倒帶": (6, "那一年", "錄影帶倒帶：畫面往回跑，最後停在那一年"),
    "心形拼貼": (12, "LOVE", "小照片一格一格拼成愛心"),
    "年份翻牌": (2, "2026|2027", "翻牌時鐘，年份翻到下一年"),
    "時光軸": (6, "", "時間線上的照片一張張滑過，標上日期"),
    "照片放射": (6, "", "照片從中心一圈一圈放射出去"),
    "漫畫分格": (4, "哇！|這就是我們|超開心", "漫畫格子一格一格出現，網點、對話框"),
    "報紙頭條": (2, "號外|我們的大新聞", "報紙頭版：大標題、照片、日期，轉著飛進來"),
    "音樂播放器": (4, "我們的歌|ArchieKUO", "音樂播放器畫面：照片當封面、進度條跟著走、歌名"),
    "聊天對話": (3, "今天去哪裡玩？|海邊！|好啊 走吧", "聊天畫面：對話一句一句跳出來，最後跳出照片"),
    "旅行路線": (4, "台北|首爾|釜山|東京", "地圖上的飛行路線：飛機沿虛線飛，每到一站跳出那站的照片"),
    "拼圖": (1, "", "照片切成拼圖，一塊一塊飛進來拼好"),
    "月曆翻頁": (4, "", "桌曆一頁一頁往上翻，每頁一張照片和日期"),
    "放大鏡": (1, "就是你！", "放大鏡在照片上移動，最後停在主角身上放大"),
    "電影票根": (3, "我們的電影|{year}.12.24|第 7 廳 · 5 排 12 號", "電影票撕開，票上是照片、片名、日期座位"),
    "霓虹招牌": (2, "OPEN|我們的夜晚", "夜晚牆上的霓虹燈字一閃一閃亮起來"),
    "照片堆疊": (6, "", "一疊照片，最上面那張一拍抽走一張，露出下一張"),
    "明信片": (2, "來自遠方的問候|寄給最愛的家人", "明信片翻面：正面照片，背面手寫字、郵票、郵戳"),
    "蛋糕蠟燭": (1, "生日快樂", "蛋糕上的蠟燭火光閃動，吹熄（變暗）再亮起來，跳出照片和生日快樂"),
    "星空許願": (3, "願望成真", "夜空星星閃爍、流星劃過，照片像星座一樣浮現"),
    "護照蓋章": (4, "台北|東京|首爾|曼谷", "護照內頁一個一個蓋上入境章，旁邊貼上當地照片"),
    "電影海報": (1, "{title}|COMING SOON", "電影海報：照片大圖、片名大字、演職員名單、上映日期"),
    "黑膠唱片": (2, "我們的歌|那年夏天", "黑膠唱片轉呀轉，照片是唱片中間的標籤，唱臂放下來"),
    "電視牆": (9, "", "一整面老電視一拍開一台，最後拼成一張大照片"),
    "郵票": (6, "郵政|紀念", "照片變成一張張郵票（齒孔、面額），最後蓋上今天的郵戳"),
    "便利貼牆": (6, "記得|開心|一起|最棒", "軟木板上一張照片一張便利貼，圖釘釘上去"),
    "拍貼機": (8, "{year}|好朋友", "拍貼機一拍閃一下拍一格，兩條四格拍貼從下面吐出來"),
    "遊戲升級": (4, "LEVEL UP!", "照片變成電玩關卡：像素化變清楚、分數生命、經驗值滿了 LEVEL UP"),
    "相框牆": (5, "", "牆上一個個相框掛上去（對稱排好），最後鏡頭推近"),
    "手寫信": (1, "親愛的你|謝謝這一路的陪伴|有你真好", "信紙上一個字一個字寫出來，照片用紙膠帶貼在角落（字用 | 分行）"),
    "晾衣繩": (4, "曬曬我們的幸福", "一條繩子上，拍立得一拍夾上一張，用木夾子夾著輕輕晃"),
    "場記板": (4, "我們的故事|{year}", "電影場記板「啪」一聲打下去，接著播那一段（每段都有 SCENE 編號）"),
    "收藏卡": (3, "爸爸|媽媽|寶貝", "照片變成閃亮收藏卡：翻面登場、彩虹反光、名字、星等"),
    "火車窗景": (4, "台北|台中|台南|高雄", "火車車窗外風景一張張往後跑，上面跑馬燈「下一站」"),
    "泡泡": (5, "快樂長大", "彩色肥皂泡泡一顆顆飄上來，每顆泡泡裡一張照片"),
    "蠟筆塗鴉": (3, "我的寶貝|最可愛|天天開心", "照片外面一圈蠟筆畫的框，太陽、星星、愛心一筆一筆畫出來"),
    "身高尺": (4, "1 歲|2 歲|3 歲|4 歲|5 歲|6 歲", "牆上的身高尺，每一張照片箭頭往上長高一格，標上年紀"),
    "獎狀": (1, "獎狀|最可愛獎|特頒此狀 以資鼓勵", "金邊獎狀：照片、獎項名稱，最後蓋上金色印章"),
    "生日派對": (3, "生日快樂", "彩旗掛起來、氣球飄上來、彩紙落下，中間一張張照片"),
    "玩具積木": (2, "寶貝", "照片變成一塊塊積木從上面掉下來疊好，下面字母積木一個個跳出來"),
    "登機證": (3, "台北|東京|大阪|首爾", "登機證一張張滑進來：出發地 → 目的地、班機、座位、條碼，旁邊是那裡的照片"),
    "行李箱貼紙": (6, "東京|首爾|曼谷|巴黎|紐約|雪梨", "行李箱上一拍貼一張旅行貼紙，每張貼紙裡是一張照片和地名"),
    "火車票": (3, "台北|台中|台南|高雄", "每張照片配一張火車票：起站 → 到站、日期、車廂座位，最後「喀」剪票打洞"),
    "底片樣張": (6, "", "攝影師的底片樣張：一排排底片，紅筆圈出最好的一張，鏡頭推進去"),
    "視訊通話": (3, "阿公 阿嬤|好想你們", "手機視訊：先響鈴撥號，接通後看到家人、右上角是自己，愛心一顆顆飄上來"),
    "雜誌封面": (3, "{title}|特別企劃|最美的瞬間|獨家專訪", "照片變成雜誌封面：大標題、期數、標語一行行滑進來、條碼，一期換一張"),
    "社群貼文": (4, "我們的日常|被你們的愛包圍 ♥", "社群貼文：照片左右滑、雙擊跳出大愛心、按讚數一直往上跳（字用 | 分兩行說明）"),
    "新聞快報": (3, "快報|{title}全家出遊 現場直擊|天氣晴朗 心情超好 歡迎收看", "電視新聞：LIVE、標題條滑進來、下面跑馬燈（字：標籤|標題|跑馬燈）"),
    "早安圖": (3, "早安|平安喜樂 天天開心|身體健康 萬事如意", "長輩最愛的早安圖：花朵、閃亮星星、彩色大字「早安」一字一字跳出來，每張照片換一句紅字祝福"),
    "KTV 畫面": (3, "{title}|演唱：ArchieKUO|想把最美的時光|唱成一首歌|有你在身旁|每天都是晴天", "老 KTV 伴唱帶：照片慢慢移動、歌名演唱者、兩行歌詞一個字一個字變藍（字：歌名|演唱|歌詞…）"),
    "天氣預報": (4, "台北|東京|首爾|曼谷", "電視旅遊氣象：每個地方一張照片、天氣圖示和溫度卡片滑進來，下面一排全部地方（字填地名）"),
}
NAMES = ["無"] + list(SCENES)
# 只在第一輪出現的場景（歌比較長、範本重複時改成一般卡點）
ONCE = {"家族樹", "倒數計時", "年份翻牌", "年度進度條", "名字速度", "回憶倒帶", "十二個月", "旅行路線"}


# ---------------------------------------------------------------- 小工具
def _e(p):
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)


def _back(p, s=1.7):
    p = max(0.0, min(1.0, p)) - 1
    return p * p * ((s + 1) * p + s) + 1


def _out(p):
    p = max(0.0, min(1.0, p))
    return 1 - (1 - p) ** 3


@lru_cache(maxsize=24)
def _font(kind, size):
    from . import fonts
    f = {"title": fonts.TITLE, "latin": fonts.LATIN_DISPLAY, "hand": fonts.HAND, "serif": fonts.CINEMA,
         "marker": fonts.MARKER, "script": fonts.LATIN_SCRIPT, "round": fonts.ROUND}.get(kind, fonts.TITLE)
    try:
        return fonts.truetype(f(), max(6, int(size)))
    except Exception:
        from .text import _font as tf, default_font
        return tf(default_font(True), max(6, int(size)))


def _latin(s):
    # 0x2000 以上的符號（♥ ★ ▶ ♪ ●）英文字型沒有，會變成方框 → 改用中文字型（思源黑體有這些符號）
    return all(ord(ch) < 0x2000 for ch in s)


def _k(text, cjk="title"):
    return "latin" if _latin(text) else cjk


def _parts(text, default, n=None):
    t = (text or "").strip() or default
    ps = [x.strip() for x in t.split("|")]
    ps = [x for x in ps if x] or [default]
    if n and len(ps) < n:
        ps = (ps * n)[:n]
    return ps


@lru_cache(maxsize=160)
def _raw(path, max_side):
    from mvmaker.core import VIDEO_EXT
    if os.path.splitext(path)[1].lower() in VIDEO_EXT:
        from .engine import frozen_frame
        try:
            from mvmaker.media import probe
            d = probe(path)["duration"] or 2.0
        except Exception:
            d = 2.0
        img = frozen_frame(path, round(min(d * 0.4, 3.0), 2), max_side)
    else:
        from .engine import load_picture
        img = load_picture(path, max_side)
    if img.ndim == 3 and img.shape[2] == 4:
        img = img[:, :, :3]
    return np.ascontiguousarray(img)


def cover(path, w, h, fx=0.5, fy=0.4):
    """把素材裁成剛好 w×h（填滿，往人臉的方向對齊）。
    大小一直在變（縮放動畫）時：先取 16 的倍數那張（有快取），再從裡面裁出要的大小，不用每格重算縮圖。"""
    w, h = max(2, int(w)), max(2, int(h))
    fx, fy = round(fx, 2), round(fy, 2)
    qw, qh = -(-w // 16) * 16, -(-h // 16) * 16
    if (qw, qh) == (w, h) or w < 16 or h < 16:
        return _cover(path, w, h, fx, fy)
    base = _cover(path, qw, qh, fx, fy)
    x0 = int(round((qw - w) * fx))
    y0 = int(round((qh - h) * fy))
    return np.ascontiguousarray(base[y0:y0 + h, x0:x0 + w])


def _cover_arr(src, w, h, fx=0.5, fy=0.4):
    w, h = max(2, int(w)), max(2, int(h))
    ih, iw = src.shape[:2]
    s = max(w / iw, h / ih)
    nw, nh = max(w, int(round(iw * s))), max(h, int(round(ih * s)))
    rs = _acc.resize(src, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    x0 = int(max(0, min(nw - w, nw * fx - w / 2)))
    y0 = int(max(0, min(nh - h, nh * fy - h / 2)))
    return np.ascontiguousarray(rs[y0:y0 + h, x0:x0 + w])


@lru_cache(maxsize=256)
def _cover(path, w, h, fx, fy):
    src = _raw(path, max(320, min(1600, int(max(w, h) * 1.15))))
    ih, iw = src.shape[:2]
    s = max(w / iw, h / ih)
    nw, nh = max(w, int(round(iw * s))), max(h, int(round(ih * s)))
    rs = _acc.resize(src, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    x0 = int(max(0, min(nw - w, nw * fx - w / 2)))
    y0 = int(max(0, min(nh - h, nh * fy - h / 2)))
    return np.ascontiguousarray(rs[y0:y0 + h, x0:x0 + w])


def _blur_bg(path, W, H, dark=0.45, k=18):
    small = cover(path, max(2, W // 6), max(2, H // 6))
    b = _acc.GaussianBlur(small, (0, 0), max(1.0, k / 6))
    b = _acc.resize(b, (W, H), interpolation=cv2.INTER_LINEAR)
    return (b.astype(np.float32) * dark).astype(np.uint8)


def _paste(canvas, img, x, y):
    """把 img 貼到 canvas 的 (x, y)（左上角），超出邊界的裁掉。"""
    H, W = canvas.shape[:2]
    h, w = img.shape[:2]
    x, y = int(x), int(y)
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    canvas[y0:y1, x0:x1] = img[y0 - y:y1 - y, x0 - x:x1 - x]


def _blend_paste(canvas, img, x, y, a):
    H, W = canvas.shape[:2]
    h, w = img.shape[:2]
    x, y = int(x), int(y)
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0 or a <= 0:
        return
    sub = canvas[y0:y1, x0:x1].astype(np.float32)
    src = img[y0 - y:y1 - y, x0 - x:x1 - x].astype(np.float32)
    canvas[y0:y1, x0:x1] = (sub * (1 - a) + src * a).astype(np.uint8)


def _dr(im):
    """在整張畫面（不透明 RGBA）上畫：半透明的顏色要真的「疊上去」。
    PIL 在 RGBA 圖上預設是直接取代（半透明的黑框會變全黑），所以畫面不透明時改用混合模式。"""
    if im.mode != "RGBA":
        return ImageDraw.Draw(im)
    d = ImageDraw.Draw(im, "RGBA")
    if _BLEND and _opaque(im):
        d.draw = Image.core.draw(im.im, 1)
    return d


def _opaque(im):
    """整張圖是不是不透明。檢查過是不透明就記在圖上（同一張畫面一格裡會畫很多次，每次都掃整張 alpha 很慢）；
    之後只再看四個角落（之後被 putalpha 挖成圓角／圓形的話角落會透明，就重新掃）。"""
    w, h = im.size
    if getattr(im, "_av_opq", None) == (w, h, id(im.im)):
        try:
            if all(im.getpixel(p)[3] == 255 for p in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))):
                return True
        except Exception:
            pass
    ok = im.getchannel("A").getextrema()[0] == 255
    if ok:
        try:
            im._av_opq = (w, h, id(im.im))
        except Exception:
            pass
    return ok


_BLEND = os.environ.get("AV_SCENE_NOBLEND") != "1"


def _pil(a):
    return Image.fromarray(a).convert("RGBA")


def _np(im):
    return np.asarray(im.convert("RGB"))


def _text(im, xy, text, size, fill=(255, 255, 255), kind=None, anchor="mm", stroke=0, stroke_fill=(0, 0, 0),
          shadow=True, alpha=255):
    """在 PIL RGBA 圖上寫字（含柔和陰影）。只在字的範圍內畫（比整張畫面快很多）。"""
    if not text or alpha <= 0:
        return
    kind = kind or _k(text)
    f = _font(kind, size)
    probe = ImageDraw.Draw(Image.new("L", (4, 4)))
    l, t, r, b = probe.textbbox(xy, text, font=f, anchor=anchor, stroke_width=stroke)
    m = int(size * 0.25) + stroke + 4
    x0, y0 = int(l) - m, int(t) - m
    w, h = int(r - l) + m * 2, int(b - t) + m * 2
    if w <= 2 or h <= 2:
        return
    oxy = (xy[0] - x0, xy[1] - y0)
    if shadow:
        sh = Image.new("L", (w, h), 0)
        ImageDraw.Draw(sh).text((oxy[0] + size * 0.04, oxy[1] + size * 0.06), text, font=f, fill=int(alpha * 0.55),
                                anchor=anchor, stroke_width=stroke, stroke_fill=int(alpha * 0.55))
        sh = sh.filter(ImageFilter.GaussianBlur(max(1, size * 0.05)))
        shl = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        shl.putalpha(sh)
        im.alpha_composite(shl, (x0, y0)) if x0 >= 0 and y0 >= 0 else _ac(im, shl, x0, y0)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text(oxy, text, font=f, fill=tuple(fill[:3]) + (alpha,), anchor=anchor, stroke_width=stroke,
                               stroke_fill=tuple(stroke_fill[:3]) + (alpha,))
    im.alpha_composite(layer, (x0, y0)) if x0 >= 0 and y0 >= 0 else _ac(im, layer, x0, y0)


def _ac(im, layer, x, y):
    """alpha_composite 但允許貼在畫面外（負的座標）。"""
    sx, sy = max(0, -x), max(0, -y)
    if sx >= layer.width or sy >= layer.height:
        return
    im.alpha_composite(layer.crop((sx, sy, layer.width, layer.height)), (max(0, x), max(0, y)))


def _fit(text, kind, max_w, max_h):
    f = _font(kind, 100)
    l, t, r, b = ImageDraw.Draw(Image.new("L", (4, 4))).textbbox((0, 0), text, font=f)
    return max(8, int(100 * min(max_w / max(1, r - l), max_h / max(1, b - t))))


def _card_img(img, border, bottom=0, color=(250, 248, 242)):
    h, w = img.shape[:2]
    card = Image.new("RGBA", (w + border * 2, h + border + max(border, bottom)), color + (255,))
    card.paste(Image.fromarray(img), (border, border))
    return card


_DROP_CACHE: dict = {}


def _drop(canvas_im, card, cx, cy, ang, shadow=0.5, sh_off=None):
    """把卡片（RGBA）轉角度、加陰影，貼到中心 (cx, cy)。同一張卡片同一個角度會記住（停住以後就不用重算）。"""
    H = canvas_im.size[1]
    key = (zlib.crc32(card.tobytes()), card.size, round(ang, 1), round(shadow, 2), H)
    hit = _DROP_CACHE.get(key)
    if hit is None:
        r = card.rotate(ang, expand=True, resample=Image.BILINEAR)
        sh = None
        if shadow:
            # 陰影在小圖上模糊再放大（快很多，看起來一樣）
            q = 4
            small = r.split()[3].resize((max(1, r.width // q), max(1, r.height // q)), Image.BILINEAR)
            pad = max(2, int(H * 0.012 / q) * 3)
            canvas_s = Image.new("L", (small.width + pad * 2, small.height + pad * 2), 0)
            canvas_s.paste(small, (pad, pad))
            canvas_s = canvas_s.filter(ImageFilter.GaussianBlur(max(1, H * 0.012 / q)))
            canvas_s = canvas_s.point(lambda v: int(v * shadow))
            big = canvas_s.resize((canvas_s.width * q, canvas_s.height * q), Image.BILINEAR)
            sh = Image.new("RGBA", big.size, (0, 0, 0, 0))
            sh.putalpha(big)
            sh = (sh, pad * q)
        hit = (r, sh)
        if len(_DROP_CACHE) > 80:
            _DROP_CACHE.clear()
        _DROP_CACHE[key] = hit
    r, sh = hit
    if sh is not None:
        img, pad = sh
        o = sh_off or (int(H * 0.01), int(H * 0.016))
        _ac(canvas_im, img, int(cx - r.width / 2 + o[0] - pad), int(cy - r.height / 2 + o[1] - pad))
    _ac(canvas_im, r, int(cx - r.width / 2), int(cy - r.height / 2))


def _paper(W, H, color=(244, 238, 226), seed=1, noise=7):
    out = _paper_c(W, H, tuple(color), seed, noise)
    return out.copy()


@lru_cache(maxsize=12)
def _paper_c(W, H, color, seed, noise):
    rng = np.random.default_rng(seed)
    base = np.empty((H, W, 3), np.float32)
    base[:] = color
    n = rng.normal(0, noise, (H // 4 + 1, W // 4 + 1, 1)).astype(np.float32)
    n = _acc.resize(n, (W, H), interpolation=cv2.INTER_LINEAR)
    if n.ndim == 2:
        n = n[:, :, None]
    base += n
    # 四角稍暗
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    v = 1 - 0.18 * (((xx / W - 0.5) ** 2 + (yy / H - 0.5) ** 2) * 2)
    return np.clip(base * v[:, :, None], 0, 255).astype(np.uint8)


def _wood(W, H, seed=3):
    return _wood_c(W, H, seed).copy()


@lru_cache(maxsize=8)
def _wood_c(W, H, seed):
    rng = np.random.default_rng(seed)
    y = np.arange(H, dtype=np.float32)[:, None]
    x = np.arange(W, dtype=np.float32)[None, :]
    g = np.sin(y / H * 40 + np.sin(x / W * 6) * 2.0) * 0.5 + 0.5
    g = g + rng.normal(0, 0.06, (H, W)).astype(np.float32)
    c1, c2 = np.array([92, 60, 38], np.float32), np.array([128, 86, 54], np.float32)
    out = c1 + (c2 - c1) * g[:, :, None]
    return np.clip(out, 0, 255).astype(np.uint8)


def _grade(img, kind):
    f = img.astype(np.float32)
    if kind == "黑白":
        g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)
        f = np.repeat(g[:, :, None], 3, 2)
    elif kind == "泛黃":
        g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)[:, :, None]
        f = g * np.array([1.08, 0.92, 0.70], np.float32) + np.array([18, 10, 0], np.float32)
    elif kind == "暖":
        f = f * np.array([1.12, 1.0, 0.82], np.float32)
    elif kind == "冷":
        f = f * np.array([0.82, 0.98, 1.18], np.float32)
    elif kind == "霓虹":
        f = f * np.array([1.25, 0.7, 1.35], np.float32) + 10
    elif kind == "粉":
        f = f * 0.8 + np.array([60, 25, 45], np.float32)
    elif kind == "綠":
        f = f * np.array([0.8, 1.2, 0.85], np.float32)
    elif kind == "反轉":
        f = 255 - f
    elif kind == "高對比":
        f = (f - 128) * 1.5 + 128
    elif kind == "鮮豔":
        g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)[:, :, None]
        f = g + (f - g) * 1.6
    elif kind == "暗":
        g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)[:, :, None]
        f = (g + (f - g) * 0.3) * 0.55
    return np.clip(f, 0, 255).astype(np.uint8)


def _flash(img, a):
    if a <= 0:
        return img
    return np.clip(img.astype(np.float32) * (1 - a) + 255 * a, 0, 255).astype(np.uint8)


def _vignette(img, k=0.35):
    H, W = img.shape[:2]
    yy, xx = np.ogrid[0:H, 0:W]
    v = 1 - k * (((xx / W - 0.5) ** 2) * 2.2 + ((yy / H - 0.5) ** 2) * 2.2)
    return np.clip(img.astype(np.float32) * np.clip(v, 0, 1)[:, :, None].astype(np.float32), 0, 255).astype(np.uint8)


def _grain(img, amt=10, seed=0):
    rng = np.random.default_rng(seed)
    H, W = img.shape[:2]
    n = rng.normal(0, amt, (H // 2 + 1, W // 2 + 1)).astype(np.float32)
    n = _acc.resize(n, (W, H), interpolation=cv2.INTER_NEAREST)
    return np.clip(img.astype(np.float32) + n[:, :, None], 0, 255).astype(np.uint8)


def _zoom(img, s, cx=0.5, cy=0.5):
    """畫面放大 s 倍（以 cx, cy 為中心）。"""
    if abs(s - 1) < 1e-3:
        return img
    H, W = img.shape[:2]
    M = np.float32([[s, 0, (1 - s) * W * cx], [0, s, (1 - s) * H * cy]])
    return _acc.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


# ---------------------------------------------------------------- 場景本體
_MAX_LIVE = 6      # 一個場景最多幾段影片同時播放（其他用靜止畫面，免得電腦太累）


def _is_video(path):
    from mvmaker.core import VIDEO_EXT
    return os.path.splitext(path)[1].lower() in VIDEO_EXT


def _live_frame(eng, c, path, lt):
    """場景裡的影片：照時間播放（每段影片一個讀取器，放在引擎的來源表裡，片段結束會自動關掉）。"""
    from .engine import VideoSource
    from mvmaker.media import probe
    try:
        info = probe(path)
        d = float(info.get("duration") or 0)
        vw, vh = int(info.get("width") or 0), int(info.get("height") or 0)
    except Exception:
        return None
    if d <= 0.3 or vw <= 0 or vh <= 0:
        return None
    side = 480 if eng.preview else 960
    s = min(1.0, side / max(vw, vh))
    w, h = max(2, int(vw * s) // 2 * 2), max(2, int(vh * s) // 2 * 2)
    key = f"{c.id}|scene|{path}"
    start0 = min(d * 0.25, max(0.0, d - 1.0))          # 從前面四分之一開始（片頭常常是黑的）
    loop = max(0.5, d - start0 - 0.1)
    k_loop = int(lt // loop)
    llt = lt - k_loop * loop
    sig = (path, w, h, k_loop)
    ent = eng.sources.get(key)
    if ent and (ent[0] != sig or llt < ent[1].pos() - 0.25):
        eng.sources.pop(key)[1].close()
        ent = None
    if not ent:
        src = VideoSource(path, start0 + llt, 1.0, eng.fps, w, h, llt)
        eng.sources[key] = (sig, src)
        ent = eng.sources[key]
    eng.used.add(key)
    return ent[1].get(llt)


class Ctx:
    eng = None
    clip = None

    def __init__(self, media, W, H, lt, dur, beat, text, seed, faces=None):
        self.media = media or []
        self.W, self.H = W, H
        self.lt, self.dur = lt, max(0.05, dur)
        self.u = max(0.0, min(1.0, lt / self.dur))
        self.beat = max(0.12, beat or 0.5)
        self.text = text or ""
        self.seed = seed
        self.faces = faces or {}

    def m(self, i):
        return self.media[i % len(self.media)]

    def img(self, i, w, h):
        p = self.m(i)
        fx, fy = self.faces.get(p, (0.5, 0.4))
        if self.eng is not None and _is_video(p) and p in self._live:
            fr = _live_frame(self.eng, self.clip, p, self.lt)
            if fr is not None:
                return _cover_arr(fr, int(w), int(h), fx, fy)
        return cover(p, w, h, fx, fy)

    @property
    def _live(self):
        if not hasattr(self, "_live_set"):
            vids = []
            for m in self.media:
                if _is_video(m) and m not in vids:
                    vids.append(m)
            self._live_set = set(vids[:_MAX_LIVE])
        return self._live_set

    @property
    def nb(self):
        """現在是第幾拍"""
        return int(self.lt / self.beat)

    def bp(self):
        """這一拍走了多少（0~1）"""
        return (self.lt % self.beat) / self.beat


_FX = {}


def _sc(name):
    def deco(f):
        _FX[name] = f
        return f
    return deco


def _faces(media, lst):
    out = {}
    for m, f in zip(media, lst or []):
        if f and len(f) == 2:
            out[m] = (float(f[0]), float(f[1]))
    return out


def render(eng, c, lt):
    """回傳 H×W×3 的 RGB。"""
    W, H = eng.W, eng.H
    media = [m for m in (getattr(c, "scene_media", None) or []) if m] or ([c.path] if c.path else [])
    name = c.scene
    fn = _FX.get(name)
    if fn is None or not media:
        out = np.zeros((H, W, 3), np.uint8)
        return out
    import zlib
    seed = zlib.crc32((c.id or "x").encode()) & 0xFFFF
    if 0 < min(W, H) < 72:
        # 很小的畫面（縮圖）：放大畫再縮小，有些場景的線條、間距太小會算不出來
        k = 72.0 / min(W, H)
        W, H = int(round(W * k)), int(round(H * k))
    ctx = Ctx(media, W, H, lt, c.dur, getattr(c, "scene_beat", 0.5), getattr(c, "scene_text", "")
              or SCENES[name][1], seed, _faces(media, getattr(c, "scene_faces", None)))
    ctx.eng, ctx.clip = eng, c
    if "{places:" in ctx.text:
        from .tpl2 import fill_places
        ctx.text = fill_places(ctx.text, media)
    if "{dates}" in ctx.text:
        from .tpl2 import date_labels
        ctx.text = ctx.text.replace("{dates}", date_labels(media))
    if "{" in ctx.text:
        import datetime as _dt
        y_ = _dt.date.today().year
        ctx.text = (ctx.text.replace("{year}", str(y_)).replace("{next}", str(y_ + 1)).replace("{prev}", str(y_ - 1))
                    .replace("{then}", str(y_ - 10)).replace("{title}", "我們的故事"))
    try:
        out = fn(ctx)
    except Exception:
        import traceback
        traceback.print_exc()
        out = np.zeros((H, W, 3), np.uint8)
    W, H = eng.W, eng.H
    if out.shape[:2] != (H, W):
        out = _acc.resize(out, (W, H))
    return np.ascontiguousarray(out[:, :, :3])


# -------- 1 照片牆滾動
@_sc("照片牆滾動")
def _wall_scroll(x: Ctx):
    W, H = x.W, x.H
    cols = 4
    cw = int(W * 1.25 / cols)
    ch = int(cw * 0.66)
    gap = max(4, W // 160)
    rows = 6
    wall_w = cols * cw + (cols + 1) * gap
    wall_h = rows * ch + (rows + 1) * gap
    wall = np.full((wall_h, wall_w, 3), 14, np.uint8)
    k = 0
    for r in range(rows):
        off = (r % 2) * cw // 2
        for cc in range(-1, cols + 1):
            xx = gap + cc * (cw + gap) + off
            yy = gap + r * (ch + gap)
            _paste(wall, x.img(k, cw, ch), xx, yy)
            k += 1
    # 往上滾
    u = x.u
    flat = _e((u - 0.72) / 0.28)
    scroll = (wall_h - H * 1.0) * _e(min(1.0, u / 0.85))
    win_h = int(min(wall_h, H * 1.1))
    y0 = int(max(0, min(wall_h - win_h, scroll)))
    win = wall[y0:y0 + win_h]
    win = _acc.resize(win, (W, H), interpolation=cv2.INTER_AREA)
    # 透視：上窄下寬、整片斜斜的
    tilt = (1 - flat)
    inset = W * 0.22 * tilt
    skew = W * 0.06 * tilt
    src = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    dst = np.float32([[inset + skew, H * 0.04 * tilt], [W - inset + skew, -H * 0.02 * tilt],
                      [W + W * 0.12 * tilt, H], [-W * 0.12 * tilt, H]])
    M = cv2.getPerspectiveTransform(src, dst)
    bg = np.zeros((H, W, 3), np.uint8)
    bg[:] = (10, 10, 16)
    out = _acc.warpPerspective(win, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                               borderValue=(10, 10, 16))
    # 遠處漸暗
    grad = np.linspace(0.45 + 0.55 * flat, 1.0, H, dtype=np.float32)[:, None, None]
    out = (out.astype(np.float32) * grad).astype(np.uint8)
    if flat > 0:
        out = _zoom(out, 1 + 0.15 * flat)
    return out


# -------- 2 九宮格卡點
@_sc("九宮格卡點")
def _grid9(x: Ctx):
    W, H = x.W, x.H
    out = np.zeros((H, W, 3), np.uint8)
    out[:] = (12, 12, 12)
    gap = max(4, W // 150)
    cw, ch = (W - gap * 4) // 3, (H - gap * 4) // 3
    order = [4, 0, 8, 2, 6, 1, 7, 3, 5]
    step = min(x.beat, x.dur * 0.72 / 9)
    big_t = step * 9 + step * 0.5
    for j, cell in enumerate(order):
        t0 = j * step
        if x.lt < t0:
            continue
        r_, c_ = divmod(cell, 3)
        p = min(1.0, (x.lt - t0) / max(0.08, step * 0.8))
        s = 0.55 + 0.45 * _back(p, 2.2)
        w, h = max(2, int(cw * s)), max(2, int(ch * s))
        im = x.img(cell, cw, ch)
        im = _acc.resize(im, (w, h), interpolation=cv2.INTER_AREA)
        cx = gap + c_ * (cw + gap) + cw // 2
        cy = gap + r_ * (ch + gap) + ch // 2
        _paste(out, _flash(im, max(0.0, 0.7 - p * 1.4)), cx - w // 2, cy - h // 2)
    if x.lt > big_t:
        p = _out((x.lt - big_t) / max(0.2, (x.dur - big_t) * 0.6))
        # 中間那張放大到全螢幕
        x0 = int((gap + cw + gap) * (1 - p))
        y0 = int((gap + ch + gap) * (1 - p))
        w = int(cw + (W - cw) * p)
        h = int(ch + (H - ch) * p)
        _paste(out, x.img(4, max(2, w), max(2, h)), x0, y0)
    return out


# -------- 3 照片牆拉近
@_sc("照片牆拉近")
def _wall_zoom(x: Ctx):
    W, H = x.W, x.H
    cols, rows = 5, 4
    S = 2
    gap = max(3, W // 220) * S
    cw, ch = W * S // cols, H * S // rows
    wall = np.full((rows * ch, cols * cw, 3), 245, np.uint8)
    k = 0
    for r in range(rows):
        for cc in range(cols):
            _paste(wall, x.img(k, cw - gap, ch - gap), cc * cw + gap // 2, r * ch + gap // 2)
            k += 1
    tr, tc = 2, 2
    tgt = (tc * cw, tr * ch, cw, ch)
    p = _e((x.u - 0.12) / 0.7)
    wx = tgt[0] * p
    wy = tgt[1] * p
    ww = wall.shape[1] + (tgt[2] - wall.shape[1]) * p
    wh = wall.shape[0] + (tgt[3] - wall.shape[0]) * p
    crop = wall[int(wy):int(wy + wh), int(wx):int(wx + ww)]
    out = _acc.resize(crop, (W, H), interpolation=cv2.INTER_AREA)
    if p > 0.8:   # 最後換成那張的高畫質
        a = (p - 0.8) / 0.2
        _blend_paste(out, x.img(tr * cols + tc, W, H), 0, 0, a)
    return out


# -------- 4 雜誌拼貼
@_sc("雜誌拼貼")
def _collage(x: Ctx):
    W, H = x.W, x.H
    bg = _paper(W, H, (236, 229, 216), x.seed)
    im = _pil(bg)
    rnd = random.Random(x.seed)
    n = min(5, max(3, len(x.media)))
    spots = [(0.24, 0.36, -8), (0.73, 0.33, 6), (0.5, 0.58, -2), (0.2, 0.72, 5), (0.8, 0.72, -6)][:n]
    if H > W:          # 直式：上下排
        spots = [(0.32, 0.3, -8), (0.7, 0.42, 6), (0.36, 0.56, -3), (0.68, 0.7, 5), (0.4, 0.84, -6)][:n]
    S = min(W, H)
    step = min(x.beat, x.dur * 0.6 / n)
    for j, (sx, sy, ang) in enumerate(spots):
        t0 = j * step
        if x.lt < t0:
            continue
        p = min(1.0, (x.lt - t0) / 0.35)
        ph = int(S * (0.42 if j != 2 else 0.5))
        pw = int(ph * (1.35 if j % 2 == 0 else 0.85))
        card = _card_img(x.img(j, pw, ph), max(4, H // 70))
        s = 1.6 - 0.6 * _back(p, 1.4)
        card = card.resize((max(4, int(card.width * s)), max(4, int(card.height * s))), Image.BILINEAR)
        _drop(im, card, sx * W, sy * H, ang + (1 - p) * 12 * (1 if j % 2 else -1), 0.45 * p)
    title = _parts(x.text, "OUR STORY")[0]
    t_t = step * n
    if x.lt > t_t:
        p = _out((x.lt - t_t) / 0.4)
        size = _fit(title, _k(title), W * 0.8, H * 0.2)
        _text(im, (W / 2, H * 0.12 + (1 - p) * H * 0.05), title, size, (25, 25, 25), alpha=int(255 * p), shadow=False)
        # 小字＋紅線
        d = _dr(im)
        d.rectangle([W * 0.42, H * 0.215, W * 0.42 + W * 0.16 * p, H * 0.222], fill=(200, 40, 40, 255))
    return _np(im)


# -------- 5 拍立得相簿
@_sc("拍立得相簿")
def _polaroid_stack(x: Ctx):
    W, H = x.W, x.H
    im = _pil(_wood(W, H, x.seed))
    rnd = random.Random(x.seed)
    caps = _parts(x.text, "美好的一天")
    n = min(6, max(3, len(x.media)))
    step = min(x.beat * 2, x.dur * 0.7 / n)
    for j in range(n):
        t0 = j * step
        if x.lt < t0:
            continue
        p = min(1.0, (x.lt - t0) / 0.5)
        ph = int(min(H * 0.52, W * 0.62))
        pw = int(ph * 0.95)
        b = int(ph * 0.05)
        card = _card_img(x.img(j, pw, ph), b, int(ph * 0.2))
        d = ImageDraw.Draw(card)
        cap = caps[j % len(caps)]
        f = _font("hand", int(ph * 0.085))
        d.text((card.width / 2, ph + b + ph * 0.1), cap, font=f, fill=(50, 45, 40), anchor="mm")
        ang = rnd.uniform(-14, 14)
        tx = W / 2 + rnd.uniform(-0.18, 0.18) * W
        ty = H / 2 + rnd.uniform(-0.06, 0.08) * H
        cy = ty + (1 - _out(p)) * H * 0.9
        _drop(im, card, tx, cy, ang + (1 - p) * 20, 0.5)
    return _np(im)


# -------- 6 相機取景框
@_sc("相機取景框")
def _viewfinder(x: Ctx):
    W, H = x.W, x.H
    per = x.beat * 2
    i = int(x.lt / per)
    lp = (x.lt % per)
    img = x.img(i, W, H).copy()
    # 對焦：剛換時微微模糊
    if lp < 0.18:
        img = _acc.GaussianBlur(img, (0, 0), 3 * (1 - lp / 0.18) + 0.1)
    im = _pil(img)
    d = _dr(im)
    lw = max(2, H // 240)
    m = int(H * 0.06)
    L = int(H * 0.08)
    wh = (255, 255, 255, 230)
    for (cx, cy, sx, sy) in [(m, m, 1, 1), (W - m, m, -1, 1), (m, H - m, 1, -1), (W - m, H - m, -1, -1)]:
        d.line([(cx, cy), (cx + L * sx, cy)], fill=wh, width=lw)
        d.line([(cx, cy), (cx, cy + L * sy)], fill=wh, width=lw)
    # 對焦框：縮小 → 變綠
    fs = int(H * (0.22 - 0.06 * _out(min(1, lp / 0.25))))
    col = (90, 255, 120, 255) if lp > 0.25 else (255, 255, 255, 220)
    cx, cy = W // 2, int(H * 0.45)
    q = fs // 3
    for sx in (-1, 1):
        for sy in (-1, 1):
            px, py = cx + sx * fs // 2, cy + sy * fs // 2
            d.line([(px, py), (px - sx * q, py)], fill=col, width=lw)
            d.line([(px, py), (px, py - sy * q)], fill=col, width=lw)
    f = _font("latin", int(H * 0.042))
    if int(x.lt * 2) % 2 == 0:
        d.ellipse([m, m + L + H * 0.02, m + H * 0.03, m + L + H * 0.05], fill=(235, 40, 40, 255))
    d.text((m + H * 0.045, m + L + H * 0.035), "REC", font=f, fill=wh, anchor="lm")
    secs = x.lt + 12
    tc = f"00:{int(secs // 60):02d}:{int(secs % 60):02d}:{int((secs % 1) * 30):02d}"
    d.text((W - m, m + L + H * 0.035), tc, font=f, fill=wh, anchor="rm")
    # 電池
    bx, by = W - m - H * 0.09, H - m - L - H * 0.06
    d.rectangle([bx, by, bx + H * 0.07, by + H * 0.035], outline=wh, width=lw)
    d.rectangle([bx + H * 0.07, by + H * 0.01, bx + H * 0.078, by + H * 0.025], fill=wh)
    if H * 0.035 > lw * 5:
        d.rectangle([bx + lw * 2, by + lw * 2, bx + H * 0.05, by + H * 0.035 - lw * 2], fill=wh)
    d.text((W / 2, H - m - H * 0.02), "ISO 400   1/125   F2.8   +0.3", font=f, fill=wh, anchor="mm")
    d.text((m, H - m - L - H * 0.04), "4K 30P", font=f, fill=wh, anchor="lm")
    out = _np(im)
    # 快門：換張的瞬間黑一下、白一下
    if i > 0 and lp < 0.12:
        k = 1 - lp / 0.12
        out = (out.astype(np.float32) * (1 - 0.9 * k)).astype(np.uint8)
    elif i > 0 and lp < 0.2:
        out = _flash(out, 0.5 * (1 - (lp - 0.12) / 0.08))
    return out


# -------- 7 日記本
@_sc("日記本")
def _diary(x: Ctx):
    W, H = x.W, x.H
    lines = _parts(x.text, "今天天氣很好")
    n = max(1, min(len(x.media), 4))
    per = x.dur / n
    i = min(n - 1, int(x.lt / per))
    lp = x.lt - i * per
    paper = _paper(W, H, (247, 242, 228), x.seed + i, 5)
    im = _pil(paper)
    d = _dr(im)
    gap = int(H * 0.07)
    for yy in range(int(H * 0.16), H, gap):
        d.line([(0, yy), (W, yy)], fill=(150, 180, 220, 160), width=max(1, H // 500))
    d.line([(W * 0.1, 0), (W * 0.1, H)], fill=(220, 120, 120, 200), width=max(1, H // 400))
    # 照片＋膠帶
    port = W < H
    ph = int(H * (0.56 if not port else 0.36))
    pw = int(ph * 1.33)
    card = _card_img(x.img(i, pw, ph), max(3, H // 90), color=(255, 255, 255))
    pa = _out(min(1.0, lp / 0.45))
    pcx = W * (0.6 if not port else 0.5)
    pcy = H * (0.42 if not port else 0.3) - (1 - pa) * H * 0.05
    _drop(im, card, pcx, pcy, -3 + i * 2.5, 0.35 * pa)
    tape = Image.new("RGBA", (int(pw * 0.32), int(ph * 0.11)), (240, 225, 150, 190))
    _drop(im, tape, pcx - pw * 0.42, pcy - ph * 0.5, 35, 0)
    _drop(im, tape, pcx + pw * 0.42, pcy - ph * 0.5, -35, 0)
    # 日期
    import datetime
    dt = datetime.date.today() - datetime.timedelta(days=(n - 1 - i) * 3)
    _text(im, (W * 0.13, H * 0.1), f"{dt.month}月{dt.day}日  晴", int(H * 0.05), (60, 60, 90), "hand", anchor="lm",
          shadow=False)
    # 手寫字（一個字一個字出現）
    txt = lines[i % len(lines)]
    k = max(0, int((lp - 0.4) / 0.09))
    y_txt = H * (0.86 if not port else 0.66)
    x_txt = W * 0.14
    _text(im, (x_txt, y_txt), txt[:k], int(min(H * 0.085, W * 0.8 / max(4, len(txt)))), (40, 40, 70), "hand",
          anchor="lm", shadow=False)
    out = _np(im)
    if i > 0 and lp < 0.3:      # 翻頁：從右邊滑進來
        prev = (lp / 0.3)
        sh = int(W * 0.25 * (1 - _out(prev)))
        out = np.roll(out, sh, axis=1)
        out = (out.astype(np.float32) * (0.55 + 0.45 * _out(prev))).astype(np.uint8)
    return out


# -------- 8 VHS 錄影帶
def _vhs_fx(img, lt, seed, strength=1.0, rewind=False):
    H, W = img.shape[:2]
    f = img.astype(np.float32)
    g = f.mean(axis=2, keepdims=True)
    f = g + (f - g) * 0.75
    f = f * np.array([1.06, 1.0, 0.9], np.float32) + np.array([10, 4, 0], np.float32)
    s = max(1, int(W / 300 * strength))
    out = f.copy()
    out[:, s:, 0] = f[:, :-s, 0]
    out[:, :-s, 2] = f[:, s:, 2]
    out = _acc.GaussianBlur(np.clip(out, 0, 255).astype(np.uint8), (0, 0), 0.8).astype(np.float32)
    out[::2] *= 0.86
    rng = np.random.default_rng(int(lt * 30) + seed)
    n = rng.normal(0, 9 * strength, (H // 3 + 1, W // 3 + 1, 1)).astype(np.float32)
    n = _acc.resize(n, (W, H), interpolation=cv2.INTER_NEAREST)
    out += n[:, :, None] if n.ndim == 2 else n
    # 追蹤條紋
    band_y = int((lt * 0.35 % 1.2 - 0.1) * H) if not rewind else int((lt * 3.0 % 1.0) * H)
    bh = max(6, H // (24 if not rewind else 8))
    y0, y1 = max(0, band_y), min(H, band_y + bh)
    if y1 > y0:
        sh = int(W * 0.02 * strength * (3 if rewind else 1))
        out[y0:y1] = np.roll(out[y0:y1], sh, axis=1) * 1.1 + 18
    if rewind:
        for k in range(3):
            yy = int(rng.uniform(0, H))
            out[yy:yy + max(2, H // 90)] = 230
    return np.clip(out, 0, 255).astype(np.uint8)


@_sc("VHS 錄影帶")
def _vhs(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    i = int(x.lt / (x.beat * 2))
    out = _vhs_fx(x.img(i, W, H), x.lt, x.seed)
    im = _pil(out)
    fs = int(S * 0.06)
    f = _font("latin", fs)
    d = _dr(im)
    m = S * 0.07
    wc = (240, 240, 240, 255)
    d.text((m, m), "PLAY", font=f, fill=wc, anchor="lt")
    if int(x.lt * 1.5) % 2 == 0 or x.lt > 2:          # ▶（英文字型沒有這個符號，用畫的）
        tx = m + d.textlength("PLAY ", font=f)
        d.polygon([(tx, m + fs * 0.08), (tx, m + fs * 0.84), (tx + fs * 0.66, m + fs * 0.46)], fill=wc)
    d.text((W - m, m), "SP", font=f, fill=wc, anchor="rt")
    import datetime
    dt = datetime.date.today()
    mon = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"][dt.month - 1]
    secs = 10 * 3600 + 24 * 60 + x.lt
    clock = f"AM {int(secs // 3600):02d}:{int(secs % 3600 // 60):02d}:{int(secs % 60):02d}"
    date = f"{mon}. {dt.day:02d} {dt.year}"
    if W >= H:
        d.text((m, H - m), date, font=f, fill=wc, anchor="lb")
        d.text((W - m, H - m), clock, font=f, fill=wc, anchor="rb")
    else:                                              # 直式：日期、時間上下兩行（不然會疊在一起）
        d.text((m, H - m - fs * 1.25), clock, font=f, fill=wc, anchor="lb")
        d.text((m, H - m), date, font=f, fill=wc, anchor="lb")
    return _vignette(_np(im), 0.25)


# -------- 9 停格動畫
@_sc("停格動畫")
def _stopmotion(x: Ctx):
    W, H = x.W, x.H
    fi = int(x.lt * 6)
    rnd = random.Random(fi * 31 + x.seed)
    i = fi // 2
    bg = _paper(W, H, (238, 232, 220), x.seed, 4)
    im = _pil(bg)
    ph, pw = int(H * 0.82), int(W * 0.84)
    card = _card_img(x.img(i, pw, ph), max(4, H // 60), color=(252, 252, 250))
    _drop(im, card, W / 2 + rnd.uniform(-1, 1) * W * 0.008, H / 2 + rnd.uniform(-1, 1) * H * 0.01,
          rnd.uniform(-1.6, 1.6), 0.35)
    out = _np(im)
    out = _grain(out, 7, fi)
    # 一點點閃爍
    out = (out.astype(np.float32) * rnd.uniform(0.94, 1.03)).clip(0, 255).astype(np.uint8)
    return out


# -------- 10 照片翻書
@_sc("照片翻書")
def _flipbook(x: Ctx):
    W, H = x.W, x.H
    per = x.beat
    i = int(x.lt / per)
    p = _e(min(1.0, (x.lt % per) / (per * 0.7)))
    under = x.img(i + 1, W, H)
    page = x.img(i, W, H)
    out = under.copy()
    # 右半邊翻到左邊：右頁寬度 cos 縮
    half = W // 2
    out[:, :half] = page[:, :half]
    ang = p * math.pi
    wv = int(abs(math.cos(ang)) * half)
    if p < 0.5:
        # 右頁（舊照片右半）往中間摺
        seg = page[:, half:]
        if wv > 2:
            sq = _acc.resize(seg, (wv, H), interpolation=cv2.INTER_AREA)
            shade = 1 - 0.5 * p
            out[:, half:half + wv] = (sq.astype(np.float32) * shade).astype(np.uint8)
        out[:, half + wv:] = under[:, half + wv:]
    else:
        # 翻過去：新照片左半貼在左邊翻開
        seg = under[:, :half]
        out[:, :half] = page[:, :half]
        if wv > 2:
            sq = _acc.resize(seg, (wv, H), interpolation=cv2.INTER_AREA)
            shade = 0.5 + 0.5 * p
            out[:, half - wv:half] = (sq.astype(np.float32) * shade).astype(np.uint8)
        if p > 0.98:
            out = under.copy()
    # 書脊陰影
    sp = np.ones(W, np.float32)
    xs = np.arange(W)
    sp -= 0.25 * np.exp(-((xs - half) / (W * 0.02)) ** 2)
    return (out.astype(np.float32) * sp[None, :, None]).astype(np.uint8)


# -------- 11 今昔對比
@_sc("今昔對比")
def _then_now(x: Ctx):
    W, H = x.W, x.H
    labs = _parts(x.text, "2016|2026", 2)
    A = _grain(_grade(x.img(0, W, H), "泛黃"), 9, int(x.lt * 12))
    B = _grade(x.img(1, W, H), "鮮豔")
    u = x.u
    if u < 0.25:
        pos = 1.0
    elif u < 0.5:
        pos = 1 - 0.5 * _e((u - 0.25) / 0.25)
    else:
        pos = 0.5 + 0.06 * math.sin((u - 0.5) * 6.0)
    cut = int(W * pos)
    out = B.copy()
    out[:, :cut] = A[:, :cut]
    im = _pil(out)
    d = _dr(im)
    d.rectangle([cut - max(2, W // 400), 0, cut + max(2, W // 400), H], fill=(255, 255, 255, 255))
    if pos < 0.999:
        r = int(H * 0.035)
        d.ellipse([cut - r, H / 2 - r, cut + r, H / 2 + r], fill=(255, 255, 255, 255))
        a_ = r * 0.42                                  # ◀▶ 用畫的（英文字型沒有這兩個符號）
        for sx_ in (-1, 1):
            d.polygon([(cut + sx_ * r * 0.12, H / 2 - a_), (cut + sx_ * r * 0.12, H / 2 + a_),
                       (cut + sx_ * (r * 0.12 + a_ * 1.2), H / 2)][::sx_ if sx_ > 0 else 1], fill=(30, 30, 30, 255))
    size = _fit(labs[0], _k(labs[0]), W * 0.3, H * 0.13)
    _text(im, (min(cut, W) / 2 if pos < 0.99 else W / 2, H * 0.12), labs[0], size, (255, 236, 200))
    if pos < 0.99:
        a = int(255 * _e((u - 0.3) / 0.2))
        _text(im, ((cut + W) / 2, H * 0.12), labs[1], size, (255, 255, 255), alpha=a)
    return _np(im)


# -------- 12 變身對比
@_sc("變身對比")
def _glowup(x: Ctx):
    W, H = x.W, x.H
    labs = _parts(x.text, "BEFORE|AFTER", 2)
    mid = 0.45
    if x.u < mid:
        img = _grade(x.img(0, W, H), "暗")
        img = _zoom(img, 1 + 0.05 * x.u)
        im = _pil(img)
        size = _fit(labs[0], _k(labs[0]), W * 0.45, H * 0.14)
        _text(im, (W / 2, H * 0.85), labs[0], size, (200, 200, 200))
        out = _np(im)
        if x.u > mid - 0.06:
            out = _flash(out, (x.u - (mid - 0.06)) / 0.06)
        return out
    k = (x.u - mid) / (1 - mid)
    img = _grade(x.img(1, W, H), "鮮豔")
    img = _zoom(img, 1.25 - 0.2 * _out(min(1, k * 3)))
    im = _pil(img)
    # 閃亮星星
    rnd = random.Random(x.seed)
    d = _dr(im)
    for j in range(16):
        sx, sy = rnd.uniform(0.05, 0.95) * W, rnd.uniform(0.05, 0.75) * H
        tw = 0.5 + 0.5 * math.sin(x.lt * 7 + j * 1.7)
        r = H * 0.022 * tw
        if r > 1:
            col = (255, 240, 180, int(230 * tw))
            d.polygon([(sx, sy - r * 2), (sx + r * 0.4, sy - r * 0.4), (sx + r * 2, sy), (sx + r * 0.4, sy + r * 0.4),
                       (sx, sy + r * 2), (sx - r * 0.4, sy + r * 0.4), (sx - r * 2, sy), (sx - r * 0.4, sy - r * 0.4)],
                      fill=col)
    size = _fit(labs[1], _k(labs[1]), W * 0.5, H * 0.15)
    _text(im, (W / 2, H * 0.85), labs[1], size, (245, 205, 90), stroke=max(1, size // 30), stroke_fill=(90, 60, 0))
    out = _np(im)
    if k < 0.15:
        out = _flash(out, 1 - k / 0.15)
    return out


# -------- 13 年度進度條
@_sc("年度進度條")
def _year_progress(x: Ctx):
    W, H = x.W, x.H
    ps = _parts(x.text, "2026|已經過去一半|50", 3)
    try:
        pct = float(ps[2])
    except ValueError:
        pct = 50.0
    i = int(x.lt / (x.beat * 2))
    bg = x.img(i, W, H)
    bg = (_acc.GaussianBlur(bg, (0, 0), max(1, W / 300)).astype(np.float32) * 0.5).astype(np.uint8)
    im = _pil(bg)
    big = _fit(ps[0], _k(ps[0]), W * 0.6, H * 0.3)
    _text(im, (W / 2, H * 0.34), ps[0], big, (255, 255, 255), stroke=max(1, big // 40), stroke_fill=(40, 40, 40))
    k = _e(min(1.0, x.u / 0.65))
    cur = pct * k
    bw, bh = W * 0.62, H * 0.05
    bx, by = (W - bw) / 2, H * 0.56
    d = _dr(im)
    d.rounded_rectangle([bx, by, bx + bw, by + bh], radius=bh / 2, outline=(255, 255, 255, 255),
                        width=max(2, H // 300), fill=(0, 0, 0, 120))
    pad = max(1.0, bh * 0.18)
    if cur > 0.5 and bh > pad * 3:
        d.rounded_rectangle([bx + pad, by + pad, bx + pad + max(bh - 2 * pad, (bw - 2 * pad) * cur / 100),
                             by + bh - pad], radius=(bh - 2 * pad) / 2, fill=(245, 200, 80, 255))
    _text(im, (W / 2, by + bh + H * 0.08), f"{ps[1]}  {cur:.0f}%", _fit(ps[1] + "  100%", "title", W * 0.7, H * 0.08),
          (255, 255, 255))
    return _np(im)


# -------- 14 倒數計時
@_sc("倒數計時")
def _countdown(x: Ctx):
    W, H = x.W, x.H
    ps = _parts(x.text, "5|新年快樂", 2)
    try:
        N = max(1, min(10, int(ps[0])))
    except ValueError:
        N = 5
    step = min(x.beat * 2, x.dur * 0.7 / N)
    j = int(x.lt / step)
    if j < N:
        num = str(N - j)
        p = (x.lt % step) / step
        bg = _grade(x.img(j, W, H), "暗")
        im = _pil(bg)
        s = 1.5 - 0.5 * _out(min(1, p * 3))
        size = int(_fit("8", "latin", W * 0.5, H * 0.62) * s)
        _text(im, (W / 2, H / 2), num, size, (255, 255, 255), "latin", stroke=max(2, size // 30),
              stroke_fill=(245, 190, 60), alpha=int(255 * min(1, 1.6 - p)))
        out = _np(im)
        if p < 0.08:
            out = _flash(out, 0.6 * (1 - p / 0.08))
        return out
    k = (x.lt - N * step) / max(0.2, x.dur - N * step)
    img = _grade(x.img(N, W, H), "鮮豔")
    img = _zoom(img, 1.15 - 0.1 * _out(k))
    im = _pil(img)
    rnd = random.Random(x.seed)
    d = _dr(im)
    # 彩帶
    for q in range(60):
        cx = rnd.uniform(0, W)
        cy = (rnd.uniform(-0.3, 0.2) + k * rnd.uniform(0.8, 1.5)) * H
        col = rnd.choice([(245, 200, 80), (240, 80, 110), (80, 200, 240), (255, 255, 255), (150, 230, 120)])
        r = H * 0.012
        a = x.lt * 4 + q
        d.polygon([(cx + math.cos(a) * r * 2, cy + math.sin(a) * r), (cx - math.cos(a) * r * 2, cy - math.sin(a) * r),
                   (cx - math.cos(a) * r * 2 + r * 0.6, cy - math.sin(a) * r + r * 0.6)], fill=col + (255,))
    msg = ps[1]
    size = _fit(msg, _k(msg), W * 0.8, H * 0.2)
    _text(im, (W / 2, H * 0.5), msg, int(size * (0.8 + 0.2 * _back(min(1, k * 3)))), (255, 230, 150),
          stroke=max(2, size // 25), stroke_fill=(120, 60, 0))
    out = _np(im)
    if k < 0.1:
        out = _flash(out, 1 - k / 0.1)
    return out


# -------- 15 十二個月
@_sc("十二個月")
def _months(x: Ctx):
    W, H = x.W, x.H
    year = _parts(x.text, "2026")[0]
    per = x.dur / 12
    i = min(11, int(x.lt / per))
    lp = (x.lt - i * per) / per
    img = _zoom(x.img(i, W, H), 1.12 - 0.08 * lp)
    im = _pil(img)
    d = _dr(im)
    a = _out(min(1, lp * 4))
    # 左下角大月份
    lab = f"{i + 1}月"
    eng = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"][i]
    size = int(H * 0.2)
    xx = W * 0.07 - (1 - a) * W * 0.1
    _text(im, (xx, H * 0.78), lab, size, (255, 255, 255), "title", anchor="ls", alpha=int(255 * a))
    _text(im, (xx + size * 0.05, H * 0.86), f"{eng}  {year}", int(size * 0.32), (245, 205, 90), "latin", anchor="ls",
          alpha=int(255 * a))
    # 上方 12 格進度
    bw = W * 0.86 / 12
    for k in range(12):
        x0 = W * 0.07 + k * bw
        col = (245, 205, 90, 255) if k < i else ((255, 255, 255, 255) if k == i else (255, 255, 255, 90))
        x1 = x0 + bw * 0.85 * (lp if k == i else 1)
        d.rectangle([x0, H * 0.05, x0 + bw * 0.85, H * 0.05 + max(3, H // 140)], fill=(255, 255, 255, 70))
        if k <= i:
            d.rectangle([x0, H * 0.05, x1, H * 0.05 + max(3, H // 140)], fill=col)
    out = _np(im)
    if lp < 0.06 and i > 0:
        out = _flash(out, 0.6 * (1 - lp / 0.06))
    return out


# -------- 16 文字快閃
@_sc("文字快閃")
def _kinetic(x: Ctx):
    W, H = x.W, x.H
    words = _parts(x.text, "這就是|我們的|夏天")
    j = x.nb
    w = words[j % len(words)]
    p = x.bp()
    mode = j % 3
    if mode == 0:
        out = _grade(x.img(j, W, H), "暗")
        col, sc = (255, 255, 255), None
    elif mode == 1:
        out = np.zeros((H, W, 3), np.uint8)
        col, sc = (245, 205, 90), None
    else:
        out = np.zeros((H, W, 3), np.uint8)
        out[:] = (245, 200, 70)
        col, sc = (20, 20, 20), None
    im = _pil(out)
    kind = _k(w, "title" if j % 2 == 0 else "marker")
    size = _fit(w, kind, W * 0.66, H * 0.36)
    s = 1.35 - 0.35 * _out(min(1, p * 4))
    _text(im, (W / 2, H / 2), w, int(size * s), col, kind, shadow=mode == 0)
    out = _np(im)
    if mode == 0 and p < 0.15:   # 字背後的照片一閃
        out = _flash(out, 0.4 * (1 - p / 0.15))
    return out


# -------- 17 多重宇宙
@_sc("多重宇宙")
def _multiverse(x: Ctx):
    W, H = x.W, x.H
    looks = ["暖", "冷", "霓虹", "泛黃", None, "粉", "綠", "黑白", "高對比"]
    gap = max(3, W // 200)
    cw, ch = (W - gap * 4) // 3, (H - gap * 4) // 3
    u = x.u
    out = np.zeros((H, W, 3), np.uint8)
    base = x.img(0, cw, ch)
    for k in range(9):
        r, c = divmod(k, 3)
        im = base if looks[k] is None else _grade(base, looks[k])
        # 輪流閃
        if (x.nb % 9) == k and u > 0.25:
            im = _flash(im, 0.35 * (1 - x.bp()))
        _paste(out, im, gap + c * (cw + gap), gap + r * (ch + gap))
    if u < 0.25:       # 開頭：全畫面縮小進九宮格
        p = _e(u / 0.25)
        full = x.img(0, W, H)
        w, h = int(W + (cw - W) * p), int(H + (ch - H) * p)
        x0, y0 = int((gap + cw + gap) * p), int((gap + ch + gap) * p)
        _paste(out, _acc.resize(full, (max(2, w), max(2, h))), x0, y0)
    elif u > 0.72:     # 最後：衝進「霓虹」那個宇宙
        p = _e((u - 0.72) / 0.28)
        k = 2
        r, c = divmod(k, 3)
        x0, y0 = (gap + c * (cw + gap)) * (1 - p), (gap + r * (ch + gap)) * (1 - p)
        w, h = cw + (W - cw) * p, ch + (H - ch) * p
        tgt = _grade(x.img(0, max(2, int(w)), max(2, int(h))), looks[k])
        _paste(out, tgt, x0, y0)
    lab = _parts(x.text, "MULTIVERSE")[0]
    if 0.25 < u < 0.72:
        im = _pil(out)
        size = _fit(lab, _k(lab), W * 0.7, H * 0.16)
        _text(im, (W / 2, H / 2), lab, size, (255, 255, 255), stroke=max(2, size // 25), stroke_fill=(0, 0, 0),
              alpha=int(255 * min(1, (u - 0.25) * 8)))
        out = _np(im)
    return out


# -------- 18 名字速度
@_sc("名字速度")
def _name_velocity(x: Ctx):
    W, H = x.W, x.H
    name = _parts(x.text, "NAME")[0]
    n = len(name)
    step = min(x.beat, x.dur * 0.6 / max(1, n))
    k = min(n, int(x.lt / step) + 1)
    p = (x.lt % step) / step if k <= n and x.lt < n * step else 1.0
    a0, a1 = x.img(0, W, H), x.img(1, W, H)
    if a1.mean() > a0.mean() * 1.25:      # 字裡面放比較亮的那張
        a0, a1 = a1, a0
    bg = _grade(a1, "暗")
    bg = _acc.GaussianBlur(bg, (0, 0), max(1, W / 250))
    photo = _zoom(a0, 1.15 - 0.1 * x.u)
    if photo.mean() < 110:
        photo = np.clip(photo.astype(np.float32) * (125.0 / max(20.0, photo.mean())), 0, 255).astype(np.uint8)
    photo = _grade(photo, "鮮豔")
    kind = _k(name, "title")
    size = _fit(name, kind, W * 0.9, H * 0.6)
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    f = _font(kind, size)
    shown = name[:k]
    total = d.textlength(name, font=f)
    xs = W / 2 - total / 2
    d.text((xs, H / 2), shown, font=f, fill=255, anchor="lm")
    m = np.asarray(mask).astype(np.float32)[:, :, None] / 255
    out = bg.astype(np.float32) * (1 - m) + photo.astype(np.float32) * m
    out = np.clip(out, 0, 255).astype(np.uint8)
    # 外框
    im = _pil(out)
    _dr(im).text((xs, H / 2), shown, font=f, fill=(0, 0, 0, 0), anchor="lm",
                            stroke_width=max(2, size // 50), stroke_fill=(255, 255, 255, 230))
    out = _np(im)
    if p < 0.25 and x.lt < n * step:
        from .fx3 import zoom_blur
        out = zoom_blur(out, 0.12 * (1 - p / 0.25), W / 2, H / 2, 5)
    if x.lt > n * step:
        q = (x.lt - n * step) / max(0.2, x.dur - n * step)
        if q > 0.6:   # 最後整張照片
            a = _e((q - 0.6) / 0.4)
            out = (out.astype(np.float32) * (1 - a) + a0.astype(np.float32) * a).astype(np.uint8)
    return out


# -------- 19 底片膠卷
@_sc("底片膠卷")
def _filmstrip(x: Ctx):
    W, H = x.W, x.H
    bg = _blur_bg(x.m(0), W, H, 0.35)
    sh = int(H * 0.56)
    fh = int(sh * 0.72)
    fw = int(fh * 1.4)
    gap = int(fh * 0.12)
    n = max(4, len(x.media))
    strip_w = n * (fw + gap) + W
    strip = np.full((sh, strip_w, 3), 18, np.uint8)
    hole_w, hole_h = int(fh * 0.07), int(sh * 0.07)
    for xx in range(0, strip_w, hole_w * 2):
        strip[int(sh * 0.04):int(sh * 0.04) + hole_h, xx:xx + hole_w] = (225, 215, 200)
        strip[sh - int(sh * 0.04) - hole_h:sh - int(sh * 0.04), xx:xx + hole_w] = (225, 215, 200)
    y0 = (sh - fh) // 2
    for k in range((strip_w // (fw + gap)) + 1):
        img = _grade(x.img(k, fw, fh), "暖")
        _paste(strip, img, k * (fw + gap) + gap, y0)
    off = int((strip_w - W) * x.u * 0.9)
    view = strip[:, off:off + W]
    if view.shape[1] < W:
        view = np.pad(view, ((0, 0), (0, W - view.shape[1]), (0, 0)))
    out = bg.copy()
    # 斜一點
    M = cv2.getRotationMatrix2D((W / 2, sh / 2), -4, 1.08)
    M[1, 2] += (H - sh) / 2
    lay = _acc.warpAffine(view, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    msk = _acc.warpAffine(np.full((sh, W), 255, np.uint8), M, (W, H), flags=cv2.INTER_LINEAR)
    a = msk.astype(np.float32)[:, :, None] / 255
    out = (out.astype(np.float32) * (1 - a) + lay.astype(np.float32) * a).astype(np.uint8)
    return _grain(out, 6, int(x.lt * 12))


# -------- 20 手機相簿
@_sc("手機相簿")
def _phone_swipe(x: Ctx):
    W, H = x.W, x.H
    per = x.beat * 2
    i = int(x.lt / per)
    p = _e(min(1.0, (x.lt % per) / 0.35)) if i > 0 else 1.0
    bg = _blur_bg(x.m(i), W, H, 0.5)
    im = _pil(bg)
    ph = int(H * 0.88)
    pw = int(ph * 0.48)
    if pw > W * 0.9:
        pw = int(W * 0.9)
        ph = int(pw / 0.48)
    sx, sy = (W - pw) // 2, (H - ph) // 2
    bez = max(6, pw // 22)
    sw_, sh_ = pw - bez * 2, ph - bez * 2
    cur = x.img(i, sw_, sh_)
    prev = x.img(i - 1, sw_, sh_) if i > 0 else cur
    screen = np.zeros((sh_, sw_, 3), np.uint8)
    off = int(sw_ * (1 - p))
    _paste(screen, prev, off - sw_, 0)
    _paste(screen, cur, off, 0)
    # 圓角手機
    body = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    db = ImageDraw.Draw(body)
    db.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=pw // 7, fill=(18, 18, 20, 255))
    scr = Image.fromarray(screen).convert("RGBA")
    m = Image.new("L", (sw_, sh_), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, sw_ - 1, sh_ - 1], radius=pw // 9, fill=255)
    body.paste(scr, (bez, bez), m)
    db.rounded_rectangle([pw * 0.38, bez + ph * 0.012, pw * 0.62, bez + ph * 0.035], radius=ph // 60,
                         fill=(0, 0, 0, 255))
    f = _font("latin", int(ph * 0.022))
    db.text((bez + pw * 0.07, bez + ph * 0.024), "9:41", font=f, fill=(255, 255, 255, 255), anchor="lm")
    # 下面的小點
    n = min(8, len(x.media))
    for k in range(n):
        cxp = pw / 2 + (k - (n - 1) / 2) * ph * 0.018
        r = ph * 0.005
        db.ellipse([cxp - r, ph - bez - ph * 0.03 - r, cxp + r, ph - bez - ph * 0.03 + r],
                   fill=(255, 255, 255, 255 if k == i % n else 110))
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([sx + 10, sy + 18, sx + pw + 10, sy + ph + 18], radius=pw // 7,
                                         fill=(0, 0, 0, 140))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(H * 0.02)))
    im.alpha_composite(body, (sx, sy))
    return _np(im)


# -------- 21 三格分屏
@_sc("三格分屏")
def _triptych(x: Ctx):
    W, H = x.W, x.H
    out = np.zeros((H, W, 3), np.uint8)
    port = H > W
    n = 3
    step = min(x.beat, x.dur * 0.5 / n)
    merge = x.u > 0.72
    for k in range(n):
        t0 = k * step
        if x.lt < t0:
            continue
        p = _out(min(1.0, (x.lt - t0) / max(0.1, step * 0.9)))
        if not port:
            sw, sh = W // n, H
            img = x.img(k, sw, sh)
            dy = int((1 - p) * H * (1 if k % 2 == 0 else -1))
            _paste(out, img, k * sw, dy)
        else:
            sw, sh = W, H // n
            img = x.img(k, sw, sh)
            dx = int((1 - p) * W * (1 if k % 2 == 0 else -1))
            _paste(out, img, dx, k * sh)
    # 分隔白線
    lw = max(2, W // 300)
    for k in range(1, n):
        if not port:
            out[:, k * W // n - lw // 2:k * W // n + lw // 2] = 255
        else:
            out[k * H // n - lw // 2:k * H // n + lw // 2] = 255
    if merge:
        p = _e((x.u - 0.72) / 0.28)
        full = x.img(1, W, H)
        if not port:
            w = int(W / n + (W - W / n) * p)
            _paste(out, _acc.resize(full, (max(2, w), H)), (W - w) // 2, 0)
        else:
            h = int(H / n + (H - H / n) * p)
            _paste(out, _acc.resize(full, (W, max(2, h))), 0, (H - h) // 2)
    return out


# -------- 22 雙重曝光
@_sc("雙重曝光")
def _double_exposure(x: Ctx):
    W, H = x.W, x.H
    A = x.img(0, W, H).astype(np.float32)
    B = _zoom(x.img(1, W, H), 1.2 - 0.15 * x.u, 0.5 + 0.1 * math.sin(x.lt * 0.5), 0.5).astype(np.float32)
    a_, b_ = A * 0.85, B * 0.9
    mix = 255 - (255 - a_) * (255 - b_) / 255
    g = mix.mean(axis=2, keepdims=True)
    mix = g + (mix - g) * 1.15
    k = _e(min(1.0, x.u / 0.3))
    out = A * (1 - k) + mix * k
    return _vignette(np.clip(out, 0, 255).astype(np.uint8), 0.3)


# -------- 23 照片散落
@_sc("照片散落")
def _scatter(x: Ctx):
    W, H = x.W, x.H
    im = _pil(_wood(W, H, x.seed + 9))
    rnd = random.Random(x.seed + 5)
    n = min(7, max(4, len(x.media)))
    step = min(x.beat, x.dur * 0.65 / n)
    for j in range(n):
        tx, ty = rnd.uniform(0.2, 0.8) * W, rnd.uniform(0.25, 0.75) * H
        ang = rnd.uniform(-25, 25)
        side = rnd.choice([(-0.6, rnd.uniform(0, 1)), (1.6, rnd.uniform(0, 1)), (rnd.uniform(0, 1), -0.6),
                           (rnd.uniform(0, 1), 1.6)])
        t0 = j * step
        if x.lt < t0:
            continue
        p = _out(min(1.0, (x.lt - t0) / 0.4))
        ph = int(min(H, W) * 0.38)
        pw = int(ph * (1.4 if j % 2 else 0.8))
        card = _card_img(x.img(j, pw, ph), max(3, H // 80))
        cx = side[0] * W + (tx - side[0] * W) * p
        cy = side[1] * H + (ty - side[1] * H) * p
        _drop(im, card, cx, cy, ang + (1 - p) * 180, 0.5)
    out = _np(im)
    return _zoom(out, 1.08 - 0.08 * x.u)


# -------- 24 回憶倒帶
@_sc("回憶倒帶")
def _rewind(x: Ctx):
    W, H = x.W, x.H
    n = max(2, len(x.media))
    stop = 0.7
    if x.u < stop:
        q = x.u / stop
        # 越倒越快
        idx = int((q ** 1.6) * n * 2.5)
        i = (n - 1 - idx) % n
        out = _vhs_fx(x.img(i, W, H), x.lt, x.seed, 1.6, rewind=True)
        im = _pil(out)
        S_ = min(W, H)
        fs_ = int(S_ * 0.07)
        f = _font("latin", fs_)
        d_ = _dr(im)
        m_ = S_ * 0.07
        for k_ in range(2):                            # ◀◀ 用畫的（英文字型沒有這個符號）
            x0_ = m_ + k_ * fs_ * 0.5
            d_.polygon([(x0_ + fs_ * 0.55, m_ + fs_ * 0.1), (x0_ + fs_ * 0.55, m_ + fs_ * 0.85), (x0_, m_ + fs_ * 0.47)],
                       fill=(240, 240, 240, 255))
        d_.text((m_ + fs_ * 1.35, m_), "REWIND", font=f, fill=(240, 240, 240, 255), anchor="lt")
        return _np(im)
    k = (x.u - stop) / (1 - stop)
    img = _grade(x.img(0, W, H), "泛黃")
    img = _zoom(img, 1.0 + 0.05 * k)
    im = _pil(_grain(img, 8, int(x.lt * 12)))
    lab = _parts(x.text, "那一年")[0]
    size = _fit(lab, _k(lab, "serif"), W * 0.6, H * 0.16)
    _text(im, (W / 2, H * 0.82), lab, size, (255, 240, 210), _k(lab, "serif"), alpha=int(255 * _e(k * 2)))
    out = _np(im)
    if k < 0.08:
        out = _flash(out, 1 - k / 0.08)
    return out


# -------- 25 心形拼貼
def _heart_cells(cols, rows):
    out = []
    for r in range(rows):
        for c in range(cols):
            x = (c + 0.5) / cols * 2.6 - 1.3
            y = 1.3 - (r + 0.5) / rows * 2.6
            if (x * x + y * y - 1) ** 3 - x * x * y ** 3 <= 0:
                out.append((r, c))
    return out


@_sc("心形拼貼")
def _heart(x: Ctx):
    W, H = x.W, x.H
    out = np.zeros((H, W, 3), np.uint8)
    out[:] = (250, 236, 238)
    side = int(min(W, H) * 0.92)
    cols = rows = 11
    cs = side // cols
    ox, oy = (W - cs * cols) // 2, (H - cs * rows) // 2
    cells = _heart_cells(cols, rows)
    rnd = random.Random(x.seed)
    order = list(range(len(cells)))
    rnd.shuffle(order)
    t_all = x.dur * 0.65
    for k, idx in enumerate(order):
        t0 = t_all * k / len(order)
        if x.lt < t0:
            continue
        p = min(1.0, (x.lt - t0) / 0.25)
        r, c = cells[idx]
        s = max(2, int((cs - 2) * _back(p, 1.6)))
        img = x.img(idx, s, s)
        _paste(out, img, ox + c * cs + (cs - s) // 2, oy + r * cs + (cs - s) // 2)
    lab = _parts(x.text, "LOVE")[0]
    if x.lt > t_all:
        p = _out((x.lt - t_all) / 0.5)
        im = _pil(out)
        kind = "script" if _latin(lab) else "title"
        size = _fit(lab, kind, min(W, H) * 0.62, H * 0.16)
        _text(im, (W / 2, H / 2), lab, int(size * (0.8 + 0.2 * p)), (255, 255, 255), kind,
              stroke=max(2, size // 20), stroke_fill=(220, 60, 100), alpha=int(255 * p))
        out = _np(im)
    return out


# -------- 26 年份翻牌
@_sc("年份翻牌")
def _flip_year(x: Ctx):
    W, H = x.W, x.H
    ps = _parts(x.text, "2026|2027", 2)
    a, b = ps[0], ps[1]
    n = max(len(a), len(b))
    a, b = a.rjust(n), b.rjust(n)
    bg = _grade(x.img(0 if x.u < 0.5 else 1, W, H), "暗")
    im = _pil(bg)
    d = _dr(im)
    cw = min(W * 0.8 / n, H * 0.45 * 0.7)
    chh = cw / 0.7
    x0 = W / 2 - cw * n / 2
    y0 = H / 2 - chh / 2
    f = _font("latin", int(chh * 0.8))
    for k in range(n):
        t_flip = 0.4 + 0.08 * k
        p = _e((x.u - t_flip) / 0.08)
        ch_ = b[k] if p >= 0.5 else a[k]
        changed = a[k] != b[k]
        cx = x0 + k * cw + cw / 2
        sq = abs(math.cos(p * math.pi)) if changed else 1.0
        hh = chh * 0.96 * max(0.04, sq)
        d.rounded_rectangle([cx - cw * 0.45, H / 2 - hh / 2, cx + cw * 0.45, H / 2 + hh / 2], radius=cw * 0.08,
                            fill=(28, 28, 32, 255))
        if sq > 0.2:
            card = Image.new("RGBA", (int(cw * 0.9), int(chh * 0.96)), (0, 0, 0, 0))
            ImageDraw.Draw(card).text((card.width / 2, card.height / 2), ch_, font=f, fill=(245, 245, 240, 255),
                                      anchor="mm")
            card = card.resize((card.width, max(2, int(hh))), Image.BILINEAR)
            im.alpha_composite(card, (int(cx - card.width / 2), int(H / 2 - hh / 2)))
        d.line([(cx - cw * 0.45, H / 2), (cx + cw * 0.45, H / 2)], fill=(0, 0, 0, 255), width=max(2, H // 300))
    if x.u > 0.75:
        k = _e((x.u - 0.75) / 0.25)
        msg = "HAPPY NEW YEAR" if _latin(b) else "新年快樂"
        if len(ps) > 2:
            msg = ps[2]
        _text(im, (W / 2, y0 + chh + H * 0.1), msg, _fit(msg, _k(msg), W * 0.7, H * 0.09), (245, 205, 90),
              alpha=int(255 * k))
    return _np(im)


# -------- 27 時光軸
@_sc("時光軸")
def _timeline(x: Ctx):
    W, H = x.W, x.H
    bg = np.zeros((H, W, 3), np.uint8)
    bg[:] = (16, 18, 26)
    im = _pil(bg)
    d = _dr(im)
    labels = _parts(x.text, "", 0) if x.text.strip() else []
    n = max(4, len(x.media))
    ph = int(H * 0.42)
    pw = int(ph * 1.25)
    gapx = pw * 1.25
    if W < H:                                              # 直式：照片照寬度算，不要疊在一起
        pw = int(W * 0.6)
        ph = int(pw / 1.25)
        gapx = pw * 1.2
    total = n * gapx
    off = (total - W * 0.4) * _e(x.u) - W * 0.3
    ly = H * 0.72
    d.line([(0, ly), (W, ly)], fill=(245, 205, 90, 255), width=max(2, H // 200))
    import datetime
    base = datetime.date.today()
    for k in range(n):
        cx = W * 0.2 + k * gapx - off
        if cx < -pw or cx > W + pw:
            continue
        dist = abs(cx - W / 2) / (W / 2)
        s = 1.15 - 0.35 * min(1, dist)
        card = _card_img(x.img(k, int(pw * s), int(ph * s)), max(3, H // 120), color=(255, 255, 255))
        _drop(im, card, cx, ly - H * 0.08 - card.height / 2, 0, 0.5)
        r = H * 0.014 * s
        d.ellipse([cx - r, ly - r, cx + r, ly + r], fill=(245, 205, 90, 255))
        if labels:
            lab = labels[k % len(labels)]
        else:
            dt = base - datetime.timedelta(days=(n - 1 - k) * 30)
            lab = f"{dt.year}.{dt.month:02d}"
        f = _font(_k(lab), int(H * 0.045 * s))
        d.text((cx, ly + H * 0.06), lab, font=f, fill=(255, 255, 255, int(255 * (1.2 - dist))), anchor="mm")
    return _np(im)


# -------- 28 照片放射
@_sc("照片放射")
def _burst(x: Ctx):
    W, H = x.W, x.H
    out = _blur_bg(x.m(0), W, H, 0.3)
    im = _pil(out)
    n = min(10, max(5, len(x.media)))
    rnd = random.Random(x.seed + 2)
    step = min(x.beat * 0.5, x.dur * 0.5 / n)
    for j in range(n):
        t0 = j * step
        if x.lt < t0:
            continue
        p = _out(min(1.0, (x.lt - t0) / 0.6))
        ang = j / n * math.tau + 0.3
        rad = (0.1 + 0.32 * p) * min(W, H) * (1.2 if W > H else 1.0)
        cx, cy = W / 2 + math.cos(ang) * rad * (W / H if W > H else 1), H / 2 + math.sin(ang) * rad
        ph = int(min(H, W) * (0.18 + 0.1 * p))
        pw = int(ph * 1.3)
        card = _card_img(x.img(j + 1, pw, ph), max(2, H // 140))
        _drop(im, card, cx, cy, math.degrees(ang) * 0.1 + rnd.uniform(-8, 8), 0.4)
    # 中間那張最大
    ph = int(min(H, W) * (0.4 + 0.08 * _out(x.u)))
    card = _card_img(x.img(0, int(ph * 1.33), ph), max(3, H // 90))
    _drop(im, card, W / 2, H / 2, 0, 0.6)
    return _np(im)


# -------- 29 漫畫分格
def _halftone(img, cell=6):
    H, W = img.shape[:2]
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    small = cv2.resize(g, (max(1, W // cell), max(1, H // cell)), interpolation=cv2.INTER_AREA)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    cx = (xx % cell) - cell / 2
    cy = (yy % cell) - cell / 2
    r = (1 - cv2.resize(small, (W, H), interpolation=cv2.INTER_NEAREST)) * cell * 0.62
    dots = (cx * cx + cy * cy) < r * r
    out = img.astype(np.float32) * 1.15 + 20
    out[dots] *= 0.35
    return np.clip(out, 0, 255).astype(np.uint8)


@_sc("漫畫分格")
def _comic(x: Ctx):
    W, H = x.W, x.H
    im = Image.new("RGBA", (W, H), (250, 248, 240, 255))
    d = _dr(im)
    g = max(6, int(min(W, H) * 0.025))
    lines = _parts(x.text, "哇！|這就是我們|超開心")
    if W >= H:
        panels = [(g, g, W * 0.55 - g / 2, H * 0.5 - g / 2), (W * 0.55 + g / 2, g, W - g, H * 0.5 - g / 2),
                  (g, H * 0.5 + g / 2, W * 0.4 - g / 2, H - g), (W * 0.4 + g / 2, H * 0.5 + g / 2, W - g, H - g)]
    else:
        panels = [(g, g, W - g, H * 0.32 - g / 2), (g, H * 0.32 + g / 2, W * 0.5 - g / 2, H * 0.62 - g / 2),
                  (W * 0.5 + g / 2, H * 0.32 + g / 2, W - g, H * 0.62 - g / 2), (g, H * 0.62 + g / 2, W - g, H - g)]
    step = min(x.beat * 2, x.dur * 0.7 / 4)
    for k, (x0, y0, x1, y1) in enumerate(panels):
        t0 = k * step
        if x.lt < t0:
            continue
        p = _out(min(1.0, (x.lt - t0) / 0.3))
        w, h = int(x1 - x0), int(y1 - y0)
        pic = _halftone(x.img(k, w, h), max(4, int(min(W, H) / 110)))
        s = 0.85 + 0.15 * _back(p)
        pw, ph = max(2, int(w * s)), max(2, int(h * s))
        pic = Image.fromarray(cv2.resize(pic, (pw, ph))).convert("RGBA")
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        _ac(im, pic, int(cx - pw / 2), int(cy - ph / 2))
        d.rectangle([cx - pw / 2, cy - ph / 2, cx + pw / 2, cy + ph / 2], outline=(20, 20, 20, 255), width=max(3, g // 2))
        if k < len(lines) and p > 0.6:
            txt = lines[k]
            f = _font(_k(txt, "marker"), int(min(w, h) * 0.13))
            tb = d.textbbox((0, 0), txt, font=f)
            bw, bh = tb[2] - tb[0] + min(w, h) * 0.12, tb[3] - tb[1] + min(w, h) * 0.1
            bx, by = x0 + w * 0.06, y0 + h * 0.06
            d.ellipse([bx, by, bx + bw, by + bh], fill=(255, 255, 255, 255), outline=(20, 20, 20, 255), width=3)
            d.polygon([(bx + bw * 0.3, by + bh * 0.85), (bx + bw * 0.42, by + bh * 0.9), (bx + bw * 0.25, by + bh * 1.3)],
                      fill=(255, 255, 255, 255), outline=(20, 20, 20, 255))
            d.text((bx + bw / 2, by + bh / 2), txt, font=f, fill=(20, 20, 20, 255), anchor="mm")
    return _np(im)


# -------- 30 報紙頭條
@_sc("報紙頭條")
def _newspaper(x: Ctx):
    W, H = x.W, x.H
    bg = _grade(_blur_bg(x.m(1), W, H, 0.6), "暗")
    im = _pil(bg)
    ps = _parts(x.text, "號外|我們的大新聞", 2)
    S = min(W, H)
    if W > H:
        pw, ph = int(S * 0.94), int(S * 0.95)
    else:       # 直式：報紙放大，幾乎佔滿寬
        pw = int(W * 0.88)
        ph = int(min(H * 0.78, pw * 1.3))
    paper = Image.fromarray(_paper(pw, ph, (236, 230, 214), x.seed, 5)).convert("RGBA")
    d = ImageDraw.Draw(paper)
    m = int(pw * 0.05)
    _text(paper, (pw / 2, m + ph * 0.06), "影音日報", int(ph * 0.08), (20, 20, 20), "serif", shadow=False)
    d.line([(m, m + ph * 0.12), (pw - m, m + ph * 0.12)], fill=(20, 20, 20, 255), width=max(2, ph // 200))
    import datetime
    dt = datetime.date.today()
    _text(paper, (pw / 2, m + ph * 0.145), f"{dt.year} 年 {dt.month} 月 {dt.day} 日　第 1 版", int(ph * 0.025), (60, 60, 60),
          "title", shadow=False)
    head = ps[1]
    size = _fit(head, _k(head), pw - m * 2, ph * 0.11)
    _text(paper, (pw / 2, m + ph * 0.25), head, size, (15, 15, 15), shadow=False)
    pic = _grade(x.img(0, pw - m * 2, int(ph * 0.45)), "黑白")
    paper.paste(Image.fromarray(pic), (m, int(m + ph * 0.33)))
    for k in range(5):
        yy = m + ph * 0.82 + k * ph * 0.028
        d.line([(m, yy), (pw - m - (k == 4) * pw * 0.3, yy)], fill=(120, 120, 120, 255), width=max(1, ph // 300))
    # 轉著飛進來
    p = _out(min(1.0, x.lt / 0.9))
    s = 0.15 + 0.85 * p
    ang = (1 - p) * 720 + 4
    card = paper.resize((max(2, int(pw * s)), max(2, int(ph * s))), Image.BILINEAR)
    _drop(im, card, W / 2, H / 2, ang, 0.5)
    if x.lt > 1.0:      # 「號外」紅章
        k = _out(min(1.0, (x.lt - 1.0) / 0.25))
        tag = ps[0]
        _text(im, (W / 2 + pw * 0.3, H / 2 - ph * 0.38), tag, int(S * 0.09 * (1.6 - 0.6 * k)), (210, 30, 30),
              _k(tag), stroke=max(2, S // 150), stroke_fill=(255, 255, 255), alpha=int(255 * k))
    return _np(im)


# -------- 31 音樂播放器
@_sc("音樂播放器")
def _player(x: Ctx):
    W, H = x.W, x.H
    per = x.dur / max(1, min(4, len(x.media)))
    i = int(x.lt / per)
    bg = _blur_bg(x.m(i), W, H, 0.45)
    im = _pil(bg)
    d = _dr(im)
    ps = _parts(x.text, "我們的歌|ArchieKUO", 2)
    S = min(W, H)
    cw = int(S * 0.62)
    port = H > W
    cx = W / 2 if port else W * 0.33
    cy = H * 0.36 if port else H / 2
    art = x.img(i, cw, cw)
    mask = Image.new("L", (cw, cw), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, cw - 1, cw - 1], radius=cw // 14, fill=255)
    art_im = Image.fromarray(art).convert("RGBA")
    art_im.putalpha(mask)
    s = 1.0 + 0.015 * math.sin(x.lt * math.tau / x.beat / 2)        # 跟著拍子輕輕跳
    art_im = art_im.resize((int(cw * s), int(cw * s)), Image.BILINEAR)
    _drop(im, art_im, cx, cy, 0, 0.45)
    tx = W / 2 if port else W * 0.62
    ty = cy + cw * 0.62 if port else H * 0.38
    anc = "mm" if port else "lm"
    _text(im, (tx, ty), ps[0], int(S * 0.075), (255, 255, 255), anchor=anc)
    _text(im, (tx, ty + S * 0.075), ps[1], int(S * 0.045), (210, 210, 210), anchor=anc)
    bw = cw * (1.0 if port else 1.1)
    if not port:
        bw = min(bw, W * 0.94 - tx)
    bx = tx - bw / 2 if port else tx
    by = ty + S * 0.16
    d.rounded_rectangle([bx, by, bx + bw, by + S * 0.012], radius=S * 0.006, fill=(255, 255, 255, 90))
    prog = x.u
    d.rounded_rectangle([bx, by, bx + bw * prog, by + S * 0.012], radius=S * 0.006, fill=(255, 255, 255, 255))
    d.ellipse([bx + bw * prog - S * 0.015, by - S * 0.009, bx + bw * prog + S * 0.015, by + S * 0.021],
              fill=(255, 255, 255, 255))
    fsm = _font("latin", int(S * 0.035))
    cur = int(x.lt + 32)
    d.text((bx, by + S * 0.05), f"{cur // 60}:{cur % 60:02d}", font=fsm, fill=(220, 220, 220, 255), anchor="lm")
    d.text((bx + bw, by + S * 0.05), "3:45", font=fsm, fill=(220, 220, 220, 255), anchor="rm")
    # 播放鍵列
    yb = by + S * 0.14
    mid = bx + bw / 2
    r = S * 0.05
    d.ellipse([mid - r, yb - r, mid + r, yb + r], fill=(255, 255, 255, 255))
    q = r * 0.35
    d.rectangle([mid - q, yb - q * 1.2, mid - q * 0.3, yb + q * 1.2], fill=(30, 30, 30, 255))
    d.rectangle([mid + q * 0.3, yb - q * 1.2, mid + q, yb + q * 1.2], fill=(30, 30, 30, 255))
    for sgn in (-1, 1):
        ox = mid + sgn * bw * 0.3
        d.polygon([(ox - sgn * q, yb - q), (ox + sgn * q * 0.6, yb), (ox - sgn * q, yb + q)], fill=(255, 255, 255, 230))
        d.polygon([(ox + sgn * q * 0.2, yb - q), (ox + sgn * q * 1.8, yb), (ox + sgn * q * 0.2, yb + q)],
                  fill=(255, 255, 255, 230))
    return _np(im)


# -------- 32 聊天對話
@_sc("聊天對話")
def _chat(x: Ctx):
    W, H = x.W, x.H
    im = Image.new("RGBA", (W, H), (236, 229, 221, 255))
    d = _dr(im)
    S = min(W, H)
    lines = _parts(x.text, "今天去哪裡玩？|海邊！|好啊 走吧")
    top = int(H * 0.11)
    d.rectangle([0, 0, W, top], fill=(40, 46, 56, 255))
    _text(im, (W / 2, top / 2), "家人群組（4）", int(top * 0.36), (255, 255, 255), "title", shadow=False)
    f = _font("title", int(S * 0.068))
    step = min(x.beat * 2, x.dur * 0.55 / max(1, len(lines) + 1))
    y = top + S * 0.06
    maxw = W * (0.62 if W > H else 0.72)
    for k, txt in enumerate(lines):
        t0 = 0.3 + k * step
        if x.lt < t0:
            break
        p = _back(min(1.0, (x.lt - t0) / 0.25))
        right = k % 2 == 1
        tb = d.textbbox((0, 0), txt, font=f)
        bw = min(maxw, tb[2] - tb[0] + S * 0.06)
        bh = tb[3] - tb[1] + S * 0.05
        bx = W - S * 0.05 - bw if right else S * 0.05 + S * 0.09
        col = (149, 236, 105, 255) if right else (255, 255, 255, 255)
        sc = max(0.05, p)
        box = Image.new("RGBA", (int(bw), int(bh)), (0, 0, 0, 0))
        bd = ImageDraw.Draw(box)
        bd.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=bh * 0.35, fill=col)
        bd.text((bw / 2, bh / 2), txt, font=f, fill=(25, 25, 25, 255), anchor="mm")
        box = box.resize((max(2, int(bw * sc)), max(2, int(bh * sc))), Image.BILINEAR)
        ox = bx + (bw - box.width if right else 0)
        _ac(im, box, int(ox), int(y + (bh - box.height) / 2))
        if not right:
            r = S * 0.04
            d.ellipse([S * 0.05, y, S * 0.05 + r * 2, y + r * 2], fill=(120, 160, 220, 255))
        y += bh + S * 0.04
    # 最後傳一張照片
    t_ph = 0.3 + len(lines) * step
    if x.lt > t_ph:
        p = _out(min(1.0, (x.lt - t_ph) / 0.35))
        pw = int(min(maxw, S * 0.7))
        ph = int(pw * 0.75)
        if y + ph > H - S * 0.03:
            ph = int(max(S * 0.2, H - S * 0.03 - y))
            pw = int(ph / 0.75)
        pic = Image.fromarray(x.img(0, pw, ph)).convert("RGBA")
        m = Image.new("L", (pw, ph), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, pw - 1, ph - 1], radius=S * 0.03, fill=255)
        pic.putalpha(m)
        pic = pic.resize((max(2, int(pw * p)), max(2, int(ph * p))), Image.BILINEAR)
        _ac(im, pic, int(W - S * 0.05 - pic.width), int(y))
    return _np(im)


# -------- 33 旅行路線
@_sc("旅行路線")
def _route(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    base = np.empty((H, W, 3), np.float32)
    base[:] = (24, 44, 70)
    rng = np.random.default_rng(x.seed)
    # 程式畫的「地圖」：柔和的陸地斑塊
    land = np.zeros((H // 8 + 1, W // 8 + 1), np.float32)
    for _ in range(6):
        cx_, cy_ = rng.uniform(0, land.shape[1]), rng.uniform(0, land.shape[0])
        r_ = rng.uniform(0.06, 0.16) * max(land.shape)
        yy, xx = np.ogrid[0:land.shape[0], 0:land.shape[1]]
        land += np.exp(-(((xx - cx_) ** 2 + (yy - cy_) ** 2) / (2 * r_ * r_)))
    land = cv2.resize(land, (W, H)) > 0.6
    base[land] = (58, 92, 78)
    im = _pil(np.clip(base, 0, 255).astype(np.uint8))
    d = _dr(im)
    names = _parts(x.text, "台北|首爾|釜山|東京")
    n = max(2, len(names))
    rnd = random.Random(x.seed)
    pts = []
    for k in range(n):
        fx = 0.12 + 0.76 * k / (n - 1)
        fy = 0.5 + rnd.uniform(-0.28, 0.28)
        pts.append((W * fx, H * fy) if W >= H else (W * (0.5 + rnd.uniform(-0.3, 0.3)), H * (0.12 + 0.76 * k / (n - 1))))
    leg = x.dur * 0.8 / (n - 1)
    seg = min(n - 2, int(x.lt / leg))
    q = min(1.0, (x.lt - seg * leg) / (leg * 0.6))
    # 走過的路線（虛線）
    def path_pt(a, b, u):
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - S * 0.12
        return ((1 - u) ** 2 * a[0] + 2 * (1 - u) * u * mx + u * u * b[0],
                (1 - u) ** 2 * a[1] + 2 * (1 - u) * u * my + u * u * b[1])
    lw = max(2, S // 160)
    for k in range(seg + 1):
        upto = 1.0 if k < seg else _e(q)
        steps = 40
        for j in range(int(steps * upto)):
            if j % 2:
                continue
            p1 = path_pt(pts[k], pts[k + 1], j / steps)
            p2 = path_pt(pts[k], pts[k + 1], min(upto, (j + 1) / steps))
            d.line([p1, p2], fill=(255, 220, 120, 255), width=lw)
    # 站點與名字
    for k, (px, py) in enumerate(pts):
        reached = k <= seg or (k == seg + 1 and q >= 1.0)
        r = S * (0.018 if reached else 0.012)
        d.ellipse([px - r, py - r, px + r, py + r], fill=(255, 90, 90, 255) if reached else (220, 220, 220, 180),
                  outline=(255, 255, 255, 255), width=2)
        _text(im, (px, py + S * 0.06), names[k % len(names)], int(S * 0.05), (255, 255, 255))
    # 飛機
    a, b = pts[seg], pts[seg + 1]
    ppos = path_pt(a, b, _e(q))
    nxt = path_pt(a, b, min(1.0, _e(q) + 0.02))
    ang = math.degrees(math.atan2(nxt[1] - ppos[1], nxt[0] - ppos[0]))
    plane = Image.new("RGBA", (int(S * 0.1), int(S * 0.1)), (0, 0, 0, 0))
    pd = ImageDraw.Draw(plane)
    w_ = plane.width
    pd.polygon([(w_ * 0.95, w_ * 0.5), (w_ * 0.1, w_ * 0.4), (w_ * 0.1, w_ * 0.6)], fill=(255, 255, 255, 255))
    pd.polygon([(w_ * 0.55, w_ * 0.5), (w_ * 0.35, w_ * 0.05), (w_ * 0.25, w_ * 0.05), (w_ * 0.35, w_ * 0.5)],
               fill=(255, 255, 255, 255))
    pd.polygon([(w_ * 0.55, w_ * 0.5), (w_ * 0.35, w_ * 0.95), (w_ * 0.25, w_ * 0.95), (w_ * 0.35, w_ * 0.5)],
               fill=(255, 255, 255, 255))
    _drop(im, plane, ppos[0], ppos[1], -ang, 0.4)
    # 到站：那一站的照片跳出來
    if q >= 1.0:
        k = seg + 1
        t_arr = seg * leg + leg * 0.6
        pp = _back(min(1.0, (x.lt - t_arr) / 0.3))
        ph = int(S * 0.34 * max(0.05, pp))
        pw = int(ph * 1.3)
        card = _card_img(x.img(k, max(2, pw), max(2, ph)), max(3, S // 120))
        px, py = pts[k]
        cy_ = py - S * 0.25 if py > H * 0.35 else py + S * 0.28
        cx_ = px - pw * 0.55 if px > W * 0.5 else px + pw * 0.55
        cx_ = min(max(cx_, pw * 0.6), W - pw * 0.6)
        cy_ = min(max(cy_, ph * 0.62), H - ph * 0.62)
        _drop(im, card, cx_, cy_, -3, 0.5)
    return _np(im)


# -------- 34 拼圖
@_sc("拼圖")
def _puzzle(x: Ctx):
    W, H = x.W, x.H
    cols, rows = (4, 3) if W >= H else (3, 4)
    cw, ch = W / cols, H / rows
    full = x.img(0, W, H)
    out = (full.astype(np.float32) * 0.18).astype(np.uint8)
    im = _pil(out)
    rnd = random.Random(x.seed)
    order = list(range(cols * rows))
    rnd.shuffle(order)
    step = min(x.beat * 0.5, x.dur * 0.6 / len(order))
    for k, idx in enumerate(order):
        t0 = k * step
        if x.lt < t0:
            continue
        p = _out(min(1.0, (x.lt - t0) / 0.45))
        r, c = divmod(idx, cols)
        x0, y0 = int(c * cw), int(r * ch)
        x1, y1 = int((c + 1) * cw), int((r + 1) * ch)
        piece = Image.fromarray(full[y0:y1, x0:x1]).convert("RGBA")
        dd = ImageDraw.Draw(piece)
        dd.rectangle([0, 0, piece.width - 1, piece.height - 1], outline=(255, 255, 255, 120), width=max(1, W // 600))
        sx, sy = rnd.uniform(-0.5, 1.5) * W, rnd.choice([-0.4, 1.4]) * H
        tx, ty = (x0 + x1) / 2, (y0 + y1) / 2
        cx_, cy_ = sx + (tx - sx) * p, sy + (ty - sy) * p
        ang = (1 - p) * rnd.uniform(-90, 90)
        _drop(im, piece, cx_, cy_, ang, 0.35 * (1 - p) + 0.05)
    out = _np(im)
    t_done = len(order) * step + 0.45
    if x.lt > t_done:      # 拼好：閃一下，整張變清楚
        k = (x.lt - t_done) / 0.3
        if k < 1:
            out = _flash(out, 0.5 * (1 - k))
        else:
            out = full.copy()
    return out


# -------- 35 月曆翻頁
@_sc("月曆翻頁")
def _calendar(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    im = _pil(_wood(W, H, x.seed + 4))
    n = max(2, min(6, len(x.media)))
    per = x.dur / n
    i = min(n - 1, int(x.lt / per))
    lp = (x.lt - i * per) / per
    cw, chh = int(S * (1.05 if W > H else 0.85)), int(S * 0.9)
    import datetime
    base = datetime.date.today()

    def page(k):
        pg = Image.new("RGBA", (cw, chh), (250, 248, 242, 255))
        d = ImageDraw.Draw(pg)
        dt = base - datetime.timedelta(days=(n - 1 - k) * 29)
        d.rectangle([0, 0, cw, int(chh * 0.16)], fill=(200, 50, 50, 255))
        f = _font("title", int(chh * 0.09))
        d.text((cw / 2, chh * 0.08), f"{dt.year} 年 {dt.month} 月", font=f, fill=(255, 255, 255, 255), anchor="mm")
        pic = x.img(k, int(cw * 0.9), int(chh * 0.56))
        pg.paste(Image.fromarray(pic), (int(cw * 0.05), int(chh * 0.2)))
        fb = _font("latin", int(chh * 0.16))
        d.text((cw * 0.08, chh * 0.92), f"{dt.day:02d}", font=fb, fill=(40, 40, 40, 255), anchor="ls")
        wk = "一二三四五六日"[dt.weekday()]
        d.text((cw * 0.92, chh * 0.9), f"星期{wk}", font=_font("title", int(chh * 0.06)), fill=(90, 90, 90, 255),
               anchor="rs")
        # 上面的線圈
        for k2 in range(8):
            cx_ = cw * (0.12 + 0.76 * k2 / 7)
            d.ellipse([cx_ - chh * 0.015, chh * 0.01, cx_ + chh * 0.015, chh * 0.04], fill=(60, 60, 60, 255))
        return pg

    cur = page(min(n - 1, i + 1)) if lp > 0.7 and i < n - 1 else page(i)
    _drop(im, cur, W / 2, H / 2, 0, 0.5)
    if i < n - 1 and lp > 0.7:       # 這一頁往上翻走
        q = _e((lp - 0.7) / 0.3)
        top = page(i)
        hh = max(2, int(chh * (1 - q)))
        sq = top.resize((cw, hh), Image.BILINEAR)
        shade = Image.new("RGBA", sq.size, (0, 0, 0, int(120 * q)))
        sq.alpha_composite(shade)
        _ac(im, sq, int(W / 2 - cw / 2), int(H / 2 - chh / 2))
    return _np(im)


# -------- 36 放大鏡
@_sc("放大鏡")
def _magnifier(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    fx, fy = x.faces.get(x.m(0), (0.55, 0.4))
    img = x.img(0, W, H)
    dim = _grade(img, "暗")
    # 路徑：從左下繞一圈，最後停在人臉
    u = x.u
    pts = [(0.2, 0.75), (0.75, 0.7), (0.3, 0.3), (fx, fy)]
    seg = min(2, int(u * 3 / 0.85)) if u < 0.85 else 3
    if u >= 0.85:
        cx_, cy_ = fx, fy
    else:
        k = u * 3 / 0.85 - seg
        a, b = pts[seg], pts[seg + 1]
        cx_, cy_ = a[0] + (b[0] - a[0]) * _e(k), a[1] + (b[1] - a[1]) * _e(k)
    r = int(S * (0.2 + 0.08 * _e((u - 0.85) / 0.15)))
    zoom = 2.0
    px, py = int(cx_ * W), int(cy_ * H)
    big = _zoom(img, zoom, cx_, cy_)
    mask = np.zeros((H, W), np.uint8)
    cv2.circle(mask, (px, py), r, 255, -1, cv2.LINE_AA)
    m = mask.astype(np.float32)[:, :, None] / 255
    out = (dim.astype(np.float32) * (1 - m) + big.astype(np.float32) * m).astype(np.uint8)
    im = _pil(out)
    d = _dr(im)
    lw = max(4, S // 45)
    d.ellipse([px - r, py - r, px + r, py + r], outline=(40, 40, 40, 255), width=lw)
    d.ellipse([px - r + lw, py - r + lw, px + r - lw, py + r - lw], outline=(200, 200, 200, 255), width=max(1, lw // 3))
    ang = math.radians(45)
    hx0, hy0 = px + math.cos(ang) * r, py + math.sin(ang) * r
    hx1, hy1 = px + math.cos(ang) * r * 1.9, py + math.sin(ang) * r * 1.9
    d.line([(hx0, hy0), (hx1, hy1)], fill=(80, 50, 30, 255), width=lw * 2)
    if u > 0.88:
        lab = _parts(x.text, "就是你！")[0]
        a_ = int(255 * _e((u - 0.88) / 0.08))
        ty = py - r - S * 0.08 if py > H * 0.3 else py + r + S * 0.1
        _text(im, (min(max(px, W * 0.2), W * 0.8), ty), lab, int(S * 0.09), (255, 230, 120), stroke=max(2, S // 150),
              stroke_fill=(0, 0, 0), alpha=a_)
    return _np(im)


# -------- 37 電影票根
@_sc("電影票根")
def _ticket(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    im = _pil(_grade(_blur_bg(x.m(1), W, H, 0.7), "暗"))
    ps = _parts(x.text, "我們的電影|2026.12.24|第 7 廳 · 5 排 12 號", 3)
    tw = int(min(W * 0.9, S * 1.5)) if W > H else int(W * 0.9)
    th = int(tw * 0.42)
    stub_w = int(tw * 0.26)
    tk = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    d = ImageDraw.Draw(tk)
    d.rounded_rectangle([0, 0, tw - 1, th - 1], radius=th // 12, fill=(244, 214, 120, 255))
    pic = x.img(0, int(tw * 0.34), int(th * 0.82))
    tk.paste(Image.fromarray(pic), (int(th * 0.09), int(th * 0.09)))
    tx = int(th * 0.09) + int(tw * 0.34) + int(tw * 0.03)
    _text(tk, (tx, th * 0.3), ps[0], _fit(ps[0], _k(ps[0], "serif"), tw - stub_w - tx - tw * 0.03, th * 0.18), (60, 30, 10),
          _k(ps[0], "serif"), anchor="lm", shadow=False)
    _text(tk, (tx, th * 0.55), ps[1], int(th * 0.1), (90, 50, 20), anchor="lm", shadow=False)
    _text(tk, (tx, th * 0.72), ps[2], int(th * 0.08), (90, 50, 20), anchor="lm", shadow=False)
    sx = tw - stub_w
    for yy in range(int(th * 0.06), th, max(6, th // 16)):
        d.line([(sx, yy), (sx, yy + max(3, th // 32))], fill=(120, 80, 30, 255), width=2)
    _text(tk, (sx + stub_w / 2, th * 0.3), "ADMIT", int(th * 0.1), (120, 60, 20), "latin", shadow=False)
    _text(tk, (sx + stub_w / 2, th * 0.45), "ONE", int(th * 0.14), (120, 60, 20), "latin", shadow=False)
    no = f"No.{(x.seed % 9000) + 1000}"
    _text(tk, (sx + stub_w / 2, th * 0.75), no, int(th * 0.07), (120, 60, 20), "latin", shadow=False)
    # 進場 → 撕開
    u = x.u
    p_in = _out(min(1.0, x.lt / 0.6))
    cx_, cy_ = W / 2, H / 2 + (1 - p_in) * H * 0.7
    tear = _e((u - 0.6) / 0.25)
    main = tk.crop((0, 0, sx, th))
    stub = tk.crop((sx, 0, tw, th))
    _drop(im, main, cx_ - tw / 2 + sx / 2 - tear * S * 0.03, cy_, -4 * p_in - 3 * tear, 0.5)
    _drop(im, stub, cx_ - tw / 2 + sx + stub_w / 2 + tear * S * 0.12, cy_ + tear * S * 0.08, -4 * p_in + 18 * tear, 0.5)
    return _np(im)


# -------- 38 霓虹招牌
@_sc("霓虹招牌")
def _neon(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    bg = (_paper(W, H, (40, 34, 44), x.seed, 10).astype(np.float32) * 0.8).astype(np.uint8)
    # 磚牆紋
    for yy in range(0, H, max(8, S // 16)):
        bg[yy:yy + 2] = (bg[yy:yy + 2].astype(np.float32) * 0.6).astype(np.uint8)
    ps = _parts(x.text, "OPEN|我們的夜晚", 2)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    cols = [(255, 60, 160), (60, 220, 255), (255, 200, 60)]
    lines = [(ps[0], H * 0.36, int(S * 0.22)), (ps[1], H * 0.62, int(S * 0.12))]
    on_total = 0
    for k, (txt, y, size) in enumerate(lines):
        kind = _k(txt, "round")
        size = min(size, _fit(txt, kind, W * 0.86, S * 0.3))
        f = _font(kind, size)
        # 開機閃爍：先亂閃再穩定
        t0 = 0.3 + k * 0.6
        if x.lt < t0:
            continue
        fl = x.lt - t0
        on = fl > 0.5 or int(fl * 18) % 3 != 0
        if on:
            on_total += 1
            col = cols[k % len(cols)]
            d.text((W / 2, y), txt, font=f, fill=col + (255,), anchor="mm")
    # 光暈在小圖上模糊再放大（快很多）
    q4 = 4
    small = lay.resize((max(1, W // q4), max(1, H // q4)), Image.BILINEAR)
    glow = small.filter(ImageFilter.GaussianBlur(S * 0.03 / q4)).resize((W, H), Image.BILINEAR)
    glow2 = small.filter(ImageFilter.GaussianBlur(S * 0.009 / q4)).resize((W, H), Image.BILINEAR)
    base = _pil(bg)
    # 牆面照片（像貼在牆上的海報，霓虹打亮）
    pw = int(S * 0.36)
    ph = int(pw * 1.3)
    if x.u > 0.45:
        q = _out((x.u - 0.45) / 0.2)
        card = _card_img(x.img(0, pw, ph), max(3, S // 120))
        _drop(base, card, W * (0.84 if W > H else 0.5), H * (0.5 if W > H else 0.84) + (1 - q) * H * 0.4, 6, 0.5)
    for _ in range(3):
        base.alpha_composite(glow)
    base.alpha_composite(glow2)
    base.alpha_composite(glow2)
    # 字心白一點（燈管感）
    core = lay.copy()
    core_px = np.asarray(core).copy()
    core_px[:, :, :3] = np.minimum(255, core_px[:, :, :3].astype(np.int32) + 120).astype(np.uint8)
    base.alpha_composite(Image.fromarray(core_px))
    return _np(base)


# -------- 39 照片堆疊
@_sc("照片堆疊")
def _stack(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    im = _pil(_wood(W, H, x.seed + 7))
    n = max(2, min(8, len(x.media)))
    step = min(x.beat * 2, x.dur * 0.85 / n)
    top = min(n - 1, int(x.lt / step))
    lp = (x.lt - top * step) / step
    rnd = random.Random(x.seed)
    angs = [rnd.uniform(-8, 8) for _ in range(n)]
    ph = int(S * 0.7)
    pw = int(ph * (1.3 if W > H else 0.8))
    for k in range(n - 1, top - 1, -1):        # 下面的先畫
        card = _card_img(x.img(k, pw, ph), max(4, S // 70))
        cx_, cy_ = W / 2, H / 2
        ang = angs[k]
        if k == top and top < n - 1 and lp > 0.65:   # 抽走
            q = _e((lp - 0.65) / 0.35)
            cx_ += q * W * 0.9 * (1 if top % 2 == 0 else -1)
            cy_ -= q * H * 0.15
            ang += q * 25 * (1 if top % 2 == 0 else -1)
        _drop(im, card, cx_, cy_, ang, 0.45)
    return _np(im)


# -------- 40 明信片
@_sc("明信片")
def _postcard(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    im = _pil(_grade(_blur_bg(x.m(1), W, H, 0.65), "暖"))
    ps = _parts(x.text, "來自遠方的問候|寄給最愛的家人", 2)
    cw = int(min(W * 0.86, S * 1.45)) if W > H else int(W * 0.88)
    chh = int(cw * 0.66)
    front = _card_img(x.img(0, cw - 16, chh - 16), 8, color=(255, 255, 255))
    back = Image.new("RGBA", front.size, (250, 245, 232, 255))
    d = ImageDraw.Draw(back)
    bw, bh = back.size
    d.line([(bw * 0.55, bh * 0.1), (bw * 0.55, bh * 0.9)], fill=(160, 150, 130, 255), width=2)
    _text(back, (bw * 0.06, bh * 0.25), ps[0], int(bh * 0.08), (40, 50, 110), "hand", anchor="lm", shadow=False)
    _text(back, (bw * 0.06, bh * 0.45), ps[1], int(bh * 0.07), (40, 50, 110), "hand", anchor="lm", shadow=False)
    _text(back, (bw * 0.06, bh * 0.82), "— ArchieKUO", int(bh * 0.06), (40, 50, 110), "hand", anchor="lm", shadow=False)
    for k in range(3):
        yy = bh * (0.5 + k * 0.13)
        d.line([(bw * 0.6, yy), (bw * 0.94, yy)], fill=(160, 150, 130, 255), width=2)
    # 郵票（用第二張照片）＋郵戳
    sw = int(bw * 0.17)
    stamp = Image.fromarray(x.img(1, sw, int(sw * 1.2))).convert("RGBA")
    sd = ImageDraw.Draw(stamp)
    sd.rectangle([0, 0, stamp.width - 1, stamp.height - 1], outline=(255, 255, 255, 255), width=max(3, sw // 14))
    back.alpha_composite(stamp, (int(bw * 0.78), int(bh * 0.08)))
    d.ellipse([bw * 0.66, bh * 0.1, bw * 0.84, bh * 0.36], outline=(150, 40, 40, 200), width=3)
    import datetime
    dt = datetime.date.today()
    _text(back, (bw * 0.75, bh * 0.23), f"{dt.year}.{dt.month:02d}.{dt.day:02d}", int(bh * 0.04), (150, 40, 40), "latin",
          shadow=False)
    # 翻面動畫
    u = x.u
    p_in = _out(min(1.0, x.lt / 0.5))
    flip = _e((u - 0.45) / 0.2)
    showing = front if flip < 0.5 else back
    sq = abs(math.cos(flip * math.pi))
    card = showing.resize((max(2, int(bw * max(0.02, sq))), bh), Image.BILINEAR)
    _drop(im, card, W / 2, H / 2 + (1 - p_in) * H * 0.6, -3 + 6 * flip, 0.5)
    return _np(im)


# -------- 41 蛋糕蠟燭
@_sc("蛋糕蠟燭")
def _cake(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    u = x.u
    out_t = 0.45                 # 吹熄
    dark = _e((u - out_t) / 0.06) * (1 - _e((u - 0.6) / 0.08))
    bg = np.zeros((H, W, 3), np.float32)
    bg[:] = (40, 26, 30)
    im = _pil(np.clip(bg, 0, 255).astype(np.uint8))
    d = _dr(im)
    cx, base_y = W / 2, H * 0.78
    cw, chh = S * 0.62, S * 0.26
    # 蛋糕三層
    for k, (w_, h_, col) in enumerate([(1.0, 0.5, (250, 220, 230)), (0.78, 0.35, (255, 240, 245)), (0.56, 0.28, (250, 205, 220))]):
        ww, hh = cw * w_, chh * h_
        y1 = base_y - sum(chh * hh_ for _, hh_, _ in [(1, 0.5, 0), (0.78, 0.35, 0), (0.56, 0.28, 0)][:k])
        d.rounded_rectangle([cx - ww / 2, y1 - hh, cx + ww / 2, y1], radius=hh * 0.2, fill=col + (255,))
        for j in range(9):
            dx = cx - ww / 2 + ww * (j + 0.5) / 9
            d.ellipse([dx - hh * 0.12, y1 - hh - hh * 0.06, dx + hh * 0.12, y1 - hh + hh * 0.18], fill=(255, 255, 255, 255))
    top_y = base_y - chh * (0.5 + 0.35 + 0.28)
    # 蠟燭與火
    n = 5
    rnd = random.Random(int(x.lt * 20))
    for j in range(n):
        dx = cx - cw * 0.2 + cw * 0.4 * j / (n - 1)
        d.rectangle([dx - S * 0.008, top_y - S * 0.09, dx + S * 0.008, top_y], fill=(120, 190, 255, 255))
        if dark < 0.5:
            fl = 1 + rnd.uniform(-0.15, 0.15)
            fh = S * 0.04 * fl
            d.ellipse([dx - S * 0.012, top_y - S * 0.09 - fh, dx + S * 0.012, top_y - S * 0.088], fill=(255, 200, 80, 255))
            d.ellipse([dx - S * 0.006, top_y - S * 0.09 - fh * 0.6, dx + S * 0.006, top_y - S * 0.09], fill=(255, 250, 220, 255))
    # 燭光暈
    glow = np.zeros((H, W), np.float32)
    if dark < 0.5:
        yy, xx = np.ogrid[0:H, 0:W]
        glow = np.exp(-(((xx - cx) / (S * 0.45)) ** 2 + ((yy - top_y) / (S * 0.35)) ** 2)).astype(np.float32)
    arr = np.asarray(im.convert("RGB")).astype(np.float32)
    arr = arr * (0.55 + 0.6 * glow[:, :, None]) + glow[:, :, None] * np.array([90, 50, 10], np.float32)
    arr *= (1 - 0.85 * dark)
    out = np.clip(arr, 0, 255).astype(np.uint8)
    if u > 0.6:        # 燈亮：照片＋字
        k = _out((u - 0.6) / 0.15)
        im2 = _pil(out)
        ph = int(S * 0.36 * k) + 2
        pw = int(ph * 1.3)
        card = _card_img(x.img(0, pw, ph), max(3, S // 120))
        _drop(im2, card, W / 2, H * 0.28, -3, 0.5)
        lab = _parts(x.text, "生日快樂")[0]
        size = _fit(lab, _k(lab), W * 0.8, S * 0.14)
        _text(im2, (W / 2, H * 0.92), lab, size, (255, 220, 120), stroke=max(2, size // 25), stroke_fill=(120, 40, 60),
              alpha=int(255 * k))
        out = _np(im2)
    return out


# -------- 42 星空許願
@_sc("星空許願")
def _stars(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    sky = (np.array([8, 10, 30], np.float32) * (1 - yy) + np.array([40, 30, 80], np.float32) * yy)
    sky = np.broadcast_to(sky, (H, W, 3)).copy()
    im = _pil(np.clip(sky, 0, 255).astype(np.uint8))
    d = _dr(im)
    rnd = random.Random(x.seed)
    for j in range(140):
        sx, sy = rnd.uniform(0, W), rnd.uniform(0, H * 0.9)
        tw = 0.5 + 0.5 * math.sin(x.lt * rnd.uniform(1, 4) + j)
        r = rnd.uniform(0.6, 1.8) * S / 500 * (0.6 + 0.6 * tw)
        a = int(120 + 135 * tw)
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 255, 240, a))
    # 流星
    per = 2.2
    k = (x.lt % per) / per
    if k < 0.35:
        q = k / 0.35
        sx0 = W * (0.9 - 0.2 * ((x.lt // per) % 3))
        sy0 = H * 0.1
        hx, hy = sx0 - q * W * 0.5, sy0 + q * H * 0.3
        for t_ in range(12):
            f = t_ / 12
            d.line([(hx + f * W * 0.08, hy - f * H * 0.05), (hx + (f + 0.08) * W * 0.08, hy - (f + 0.08) * H * 0.05)],
                   fill=(255, 255, 255, int(255 * (1 - f))), width=max(1, int(S / 300 * (1 - f)) + 1))
    # 照片像星座浮現
    n = max(1, min(3, len(x.media)))
    spots = [(0.25, 0.42), (0.5, 0.3), (0.75, 0.45)] if W >= H else [(0.5, 0.25), (0.3, 0.5), (0.7, 0.68)]
    for j in range(n):
        t0 = x.dur * (0.15 + 0.2 * j)
        if x.lt < t0:
            continue
        a = _e((x.lt - t0) / 0.8)
        ph = int(S * 0.34)
        pw = int(ph * 1.25)
        pic = Image.fromarray(x.img(j, pw, ph)).convert("RGBA")
        m = Image.new("L", (pw, ph), 0)
        ImageDraw.Draw(m).ellipse([0, 0, pw - 1, ph - 1], fill=int(255 * a))
        m = m.filter(ImageFilter.GaussianBlur(ph * 0.08))
        pic.putalpha(m)
        _ac(im, pic, int(W * spots[j][0] - pw / 2), int(H * spots[j][1] - ph / 2))
    if n > 1 and x.lt > x.dur * 0.6:
        for j in range(n - 1):
            d.line([(W * spots[j][0], H * spots[j][1]), (W * spots[j + 1][0], H * spots[j + 1][1])],
                   fill=(255, 255, 220, 120), width=max(1, S // 400))
    if x.u > 0.7:
        lab = _parts(x.text, "願望成真")[0]
        _text(im, (W / 2, H * 0.88), lab, _fit(lab, _k(lab, "serif"), W * 0.7, S * 0.12), (255, 240, 200), _k(lab, "serif"),
              alpha=int(255 * _e((x.u - 0.7) / 0.15)))
    return _np(im)


# -------- 43 護照蓋章
@_sc("護照蓋章")
def _passport(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    im = _pil(_paper(W, H, (226, 232, 220), x.seed + 3, 6))
    d = _dr(im)
    # 底紋細線
    for yy in range(0, H, max(6, S // 60)):
        d.line([(0, yy), (W, yy + S * 0.02)], fill=(200, 210, 200, 120), width=1)
    _text(im, (W / 2, H * 0.06), "VISAS · 簽證", int(S * 0.04), (90, 110, 100), "latin", shadow=False)
    names = _parts(x.text, "台北|東京|首爾|曼谷")
    n = min(4, max(2, len(names)))
    step = min(x.beat * 2, x.dur * 0.8 / n)
    cols = [(180, 40, 60), (40, 70, 160), (30, 120, 70), (140, 60, 150)]
    rnd = random.Random(x.seed)
    grid = [(0.27, 0.32), (0.73, 0.32), (0.27, 0.72), (0.73, 0.72)] if W >= H else [(0.5, 0.17), (0.5, 0.4), (0.5, 0.63), (0.5, 0.86)]
    import datetime
    base = datetime.date.today()
    for k in range(n):
        t0 = k * step
        if x.lt < t0:
            continue
        p = min(1.0, (x.lt - t0) / 0.18)
        cx, cy = W * grid[k][0], H * grid[k][1]
        col = cols[k % len(cols)]
        # 照片在章旁邊
        ph = int(S * (0.3 if W >= H else 0.17))
        pw = int(ph * 1.3)
        card = _card_img(x.img(k, pw, ph), max(2, S // 160))
        side = -1 if (k % 2 == 0 and W >= H) else 1
        _drop(im, card, cx + side * pw * 0.45, cy + S * 0.01, rnd.uniform(-6, 6), 0.35)
        # 章：從大縮小「砰」蓋下去
        sc = 1.8 - 0.8 * _out(p)
        r = S * 0.11 * sc
        st = Image.new("RGBA", (int(r * 2 + 8), int(r * 2 + 8)), (0, 0, 0, 0))
        sd = ImageDraw.Draw(st)
        c0 = r + 4
        a = int(220 * min(1, p * 1.5))
        sd.ellipse([4, 4, r * 2 + 4, r * 2 + 4], outline=col + (a,), width=max(2, int(r * 0.07)))
        sd.ellipse([r * 0.18 + 4, r * 0.18 + 4, r * 1.82 + 4, r * 1.82 + 4], outline=col + (a,), width=max(1, int(r * 0.03)))
        fnm = _font(_k(names[k % len(names)]), int(r * 0.42))
        sd.text((c0, c0 - r * 0.12), names[k % len(names)], font=fnm, fill=col + (a,), anchor="mm")
        dt = base - datetime.timedelta(days=(n - k) * 40)
        sd.text((c0, c0 + r * 0.42), f"{dt.year}.{dt.month:02d}.{dt.day:02d}", font=_font("latin", int(r * 0.2)),
                fill=col + (a,), anchor="mm")
        _drop(im, st, cx - side * pw * 0.35, cy, rnd.uniform(-18, 18), 0)
        if p < 1.0 and p > 0.6:      # 蓋下去那一下震一下
            pass
    return _np(im)


# -------- 44 電影海報
@_sc("電影海報")
def _poster(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, "我們的故事|COMING SOON", 2)
    if W >= H:       # 橫式：左邊海報、右邊模糊背景
        bg = _grade(_blur_bg(x.m(0), W, H, 0.5), "暗")
        im = _pil(bg)
        ph = int(H * 0.9)
        pw = int(ph * 0.68)
    else:
        im = _pil(np.zeros((H, W, 3), np.uint8))
        pw, ph = W, H
    poster = Image.fromarray(_grade(x.img(0, pw, ph), "高對比")).convert("RGBA")
    # 下方漸黑
    g = Image.new("L", (1, 256))
    for yy in range(256):
        g.putpixel((0, yy), int(max(0, (yy - 120) / 136) * 235))
    shade = Image.new("RGBA", poster.size, (0, 0, 0, 255))
    shade.putalpha(g.resize(poster.size))
    poster.alpha_composite(shade)
    t = ps[0]
    kind = _k(t, "serif")
    size = _fit(t, kind, pw * 0.86, ph * 0.12)
    p_in = _out(min(1.0, x.lt / 0.8))
    _text(poster, (pw / 2, ph * 0.74), t, size, (245, 235, 210), kind, alpha=int(255 * p_in))
    _text(poster, (pw / 2, ph * 0.83), ps[1], int(ph * 0.035), (220, 180, 90), "latin", alpha=int(255 * p_in))
    credits = "導演 ArchieKUO　攝影 全家人　音樂 影音工坊"
    _text(poster, (pw / 2, ph * 0.9), credits, max(8, int(min(ph * 0.022, pw * 0.85 / max(1, len(credits))))), (180, 180, 180),
          "title", shadow=False, alpha=int(255 * p_in))
    import datetime
    dt = datetime.date.today()
    _text(poster, (pw / 2, ph * 0.95), f"{dt.month} 月 {dt.day} 日　溫馨上映", int(ph * 0.026), (230, 230, 230), "title",
          shadow=False, alpha=int(255 * p_in))
    s = 1.06 - 0.06 * _out(x.u)
    poster = poster.resize((int(pw * s), int(ph * s)), Image.BILINEAR)
    _drop(im, poster, W / 2 if W < H else W * 0.32, H / 2, 0, 0.5 if W >= H else 0)
    if W >= H:
        _text(im, (W * 0.72, H * 0.45), t, _fit(t, kind, W * 0.44, H * 0.14), (245, 235, 210), kind, alpha=int(255 * p_in))
        _text(im, (W * 0.72, H * 0.6), ps[1], int(H * 0.05), (220, 180, 90), "latin", alpha=int(255 * p_in))
    return _np(im)


# -------- 45 黑膠唱片
@_sc("黑膠唱片")
def _vinyl(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    n = max(1, min(len(x.media), 8))
    i = min(n - 1, int(x.lt / max(0.3, x.beat * 4)))      # 每 4 拍換一張唱片
    bg = _blur_bg(x.m(i), W, H, 0.35)
    im = _pil(bg)
    R = int(S * (0.36 if W < H else 0.4))
    cx = W * (0.46 if W < H else 0.63)
    cy = H * (0.44 if W < H else 0.5)
    # 唱片：黑色同心圓溝紋 + 中間照片標籤（轉動）
    disc = Image.new("RGBA", (2 * R, 2 * R), (0, 0, 0, 0))
    d = ImageDraw.Draw(disc)
    d.ellipse([0, 0, 2 * R - 1, 2 * R - 1], fill=(18, 18, 20, 255))
    for k in range(8, R, max(2, R // 45)):
        c = 30 + (k * 7) % 18
        d.ellipse([R - k, R - k, R + k, R + k], outline=(c, c, c + 2, 255), width=1)
    lr = int(R * 0.42)
    lab = Image.fromarray(x.img(i, 2 * lr, 2 * lr)).convert("RGBA")
    m = Image.new("L", (2 * lr, 2 * lr), 0)
    ImageDraw.Draw(m).ellipse([0, 0, 2 * lr - 1, 2 * lr - 1], fill=255)
    lab.putalpha(m)
    disc.alpha_composite(lab, (R - lr, R - lr))
    d.ellipse([R - R * 0.03, R - R * 0.03, R + R * 0.03, R + R * 0.03], fill=(230, 230, 230, 255))
    ang = -(x.lt * 200) % 360                              # 33 轉
    disc = disc.rotate(ang, Image.BILINEAR)
    # 光澤
    sh = Image.new("RGBA", disc.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).pieslice([0, 0, 2 * R - 1, 2 * R - 1], 200, 250, fill=(255, 255, 255, 28))
    disc.alpha_composite(sh)
    # 換唱片時從右邊滑進來
    seg = max(0.3, x.beat * 4)
    p = min(1.0, (x.lt - i * seg) / 0.5) if i > 0 or x.lt < 0.5 else 1.0
    if p < 1:                                              # 新唱片放大淡入（接得上，不會突然空掉）
        k = _out(p)
        sz = max(2, int(2 * R * (0.75 + 0.25 * k)))
        disc = disc.resize((sz, sz), Image.BILINEAR)
        disc.putalpha(disc.getchannel("A").point(lambda v, a=0.35 + 0.65 * k: int(v * a)))
        _ac(im, disc, int(cx - sz / 2), int(cy - sz / 2))
    else:
        _ac(im, disc, int(cx - R), int(cy - R))
    # 唱臂
    d2 = _dr(im)
    px, py = cx + R * 1.05, cy - R * 0.95
    arm = 0.35 + 0.1 * _out(p)
    ex, ey = px - R * 0.95 * math.sin(arm), py + R * 1.25 * math.cos(arm)
    d2.line([px, py, ex, ey], fill=(200, 200, 205, 255), width=max(3, S // 90))
    d2.ellipse([px - S * 0.03, py - S * 0.03, px + S * 0.03, py + S * 0.03], fill=(150, 150, 155, 255))
    d2.rectangle([ex - S * 0.015, ey - S * 0.01, ex + S * 0.015, ey + S * 0.03], fill=(60, 60, 60, 255))
    ps = _parts(x.text, "我們的歌")
    t = ps[i % len(ps)]
    if W >= H:
        _text(im, (W * 0.2, H * 0.5), t, _fit(t, _k(t), W * 0.3, H * 0.12), (255, 235, 200))
    else:
        _text(im, (W / 2, H * 0.86), t, _fit(t, _k(t), W * 0.85, H * 0.08), (255, 235, 200))
    return _np(im)


# -------- 46 電視牆
@_sc("電視牆")
def _tv_wall(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    cols, rows = (3, 3) if W >= H else (2, 4)
    out = np.zeros((H, W, 3), np.uint8)
    out[:] = (22, 20, 26)
    im = _pil(out)
    d = _dr(im)
    gw, gh = W * 0.9 / cols, H * 0.86 / rows
    x0, y0 = W * 0.05, H * 0.07
    nb = x.nb
    rnd = random.Random(x.seed)
    order = list(range(cols * rows))
    rnd.shuffle(order)
    on = min(len(order), nb + 1)                           # 一拍開一台
    full = x.u > 0.8                                       # 最後全部變成同一張大圖
    big = x.img(0, W, H) if full else None
    for k in range(cols * rows):
        r, c = divmod(k, cols)
        bx, by = x0 + c * gw, y0 + r * gh
        pad = S * 0.012
        d.rounded_rectangle([bx + pad, by + pad, bx + gw - pad, by + gh - pad], radius=S * 0.02, fill=(55, 50, 45, 255))
        sx0, sy0 = int(bx + pad * 2.2), int(by + pad * 2.2)
        sw, sh_ = int(gw - pad * 6), int(gh - pad * 5.5)
        if sw < 4 or sh_ < 4:
            continue
        idx = order.index(k)
        if full:
            scr = big[max(0, sy0):max(0, sy0) + sh_, max(0, sx0):max(0, sx0) + sw]
            if scr.shape[0] != sh_ or scr.shape[1] != sw:
                scr = _acc.resize(np.ascontiguousarray(scr), (sw, sh_)) if scr.size else np.zeros((sh_, sw, 3), np.uint8)
        elif idx < on:
            scr = x.img(idx, sw, sh_)
            if idx == on - 1 and x.bp() < 0.25:            # 剛開機：雜訊閃一下
                nz = np.random.default_rng(k + nb).integers(0, 255, (sh_, sw, 1), dtype=np.uint8)
                scr = (scr * 0.3 + nz * 0.7).astype(np.uint8)
        else:
            scr = np.full((sh_, sw, 3), 12, np.uint8)
        scr = scr.astype(np.float32)
        scr[::3] *= 0.82                                   # 掃描線
        im.paste(Image.fromarray(np.clip(scr, 0, 255).astype(np.uint8)), (sx0, sy0))
        d.ellipse([bx + gw - pad * 3.4, by + gh - pad * 3.1, bx + gw - pad * 2.4, by + gh - pad * 2.1],
                  fill=(255, 60, 60, 255) if idx < on else (80, 30, 30, 255))
    t = _parts(x.text, "")[0]
    if t and full:
        _text(im, (W / 2, H / 2), t, _fit(t, _k(t), W * 0.8, S * 0.16), (255, 255, 255), stroke=max(2, S // 140))
    return _vignette(_np(im), 0.3)


# -------- 47 郵票
@_sc("郵票")
def _stamps(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    im = _pil(_paper(W, H, (236, 228, 212), 7))
    n = max(1, min(len(x.media), 6))
    cols = 3 if W >= H else 2
    rows = (n + cols - 1) // cols
    cw = min(W * 0.8 / cols, H * 0.75 / rows * 0.8)
    ch = cw * 1.22
    gx = (W - cols * cw * 1.12) / 2
    gy = (H - rows * ch * 1.12) / 2
    ps = _parts(x.text, "郵政|紀念")
    for i in range(n):
        t0 = i * x.beat
        if x.lt < t0:
            break
        p = _out(min(1.0, (x.lt - t0) / 0.35))
        r, c = divmod(i, cols)
        cx = gx + (c + 0.5) * cw * 1.12
        cy = gy + (r + 0.5) * ch * 1.12
        st = Image.new("RGBA", (int(cw), int(ch)), (0, 0, 0, 0))
        sd = ImageDraw.Draw(st)
        sd.rectangle([0, 0, cw - 1, ch - 1], fill=(250, 248, 240, 255))
        # 齒孔
        hr = max(2, int(cw / 26))
        for k in range(0, int(cw) + hr, hr * 3):
            sd.ellipse([k - hr, -hr, k + hr, hr], fill=(0, 0, 0, 0))
            sd.ellipse([k - hr, ch - hr, k + hr, ch + hr], fill=(0, 0, 0, 0))
        for k in range(0, int(ch) + hr, hr * 3):
            sd.ellipse([-hr, k - hr, hr, k + hr], fill=(0, 0, 0, 0))
            sd.ellipse([cw - hr, k - hr, cw + hr, k + hr], fill=(0, 0, 0, 0))
        m = int(cw * 0.1)
        phw, phh = int(cw - 2 * m), int(ch * 0.72)
        st.paste(Image.fromarray(_grade(x.img(i, phw, phh), "暖")), (m, m))
        val = f"{(i + 1) * 5}"
        _text(st, (cw - m * 1.6, m * 1.8), val, int(cw * 0.13), (255, 255, 255), "latin", stroke=2, stroke_fill=(120, 30, 30))
        lab = ps[i % len(ps)]
        _text(st, (cw / 2, ch - (ch - phh - m) / 2), lab, _fit(lab, _k(lab), cw * 0.8, ch * 0.13), (120, 40, 40), shadow=False)
        s = 1.6 - 0.6 * p
        st = st.resize((max(2, int(cw * s)), max(2, int(ch * s))), Image.BILINEAR)
        st.putalpha(st.getchannel("A").point(lambda v, a=p: int(v * a)))
        rnd = random.Random(x.seed + i)
        _drop(im, st, cx, cy, rnd.uniform(-6, 6), 0.35)
    # 最後蓋郵戳
    if x.u > 0.75:
        k = _out((x.u - 0.75) / 0.1)
        lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        r0 = S * 0.16
        cx, cy = W * 0.7, H * 0.4
        a = int(170 * k)
        ld.ellipse([cx - r0, cy - r0, cx + r0, cy + r0], outline=(40, 40, 120, a), width=max(2, S // 120))
        for j in range(4):
            yy = cy - r0 * 0.5 + j * r0 * 0.33
            ld.line([cx + r0 * 1.1, yy, cx + r0 * 2.6, yy], fill=(40, 40, 120, a), width=max(2, S // 160))
        import datetime
        dt = datetime.date.today()
        _text(lay, (cx, cy), f"{dt.year}.{dt.month:02d}.{dt.day:02d}", int(r0 * 0.3), (40, 40, 120), "latin",
              shadow=False, alpha=a)
        im.alpha_composite(lay.rotate(-12, center=(cx, cy)))
    return _np(im)


# -------- 48 便利貼牆
@_sc("便利貼牆")
def _sticky(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    im = _pil(_wood(W, H))
    d = _dr(im)
    # 軟木板
    bx0, by0, bx1, by1 = W * 0.04, H * 0.06, W * 0.96, H * 0.94
    d.rectangle([bx0, by0, bx1, by1], fill=(196, 160, 112, 255), outline=(120, 85, 50, 255), width=max(3, S // 80))
    rnd0 = random.Random(x.seed)
    for _ in range(int(W * H / 900)):
        px, py = rnd0.uniform(bx0, bx1), rnd0.uniform(by0, by1)
        d.point((px, py), fill=(170, 135, 90, 255))
    n = max(1, min(len(x.media), 8))
    ps = _parts(x.text, "記得|開心|一起|最棒")
    colors = [(255, 240, 120), (255, 190, 200), (170, 230, 255), (190, 245, 170)]
    cols = 4 if W >= H else 2
    rows = (n + cols - 1) // cols
    cw = min((bx1 - bx0) / cols * 0.82, (by1 - by0) / max(1, rows) * 0.72)
    for i in range(n):
        t0 = i * x.beat
        if x.lt < t0:
            break
        p = _out(min(1.0, (x.lt - t0) / 0.3))
        r, c = divmod(i, cols)
        rnd = random.Random(x.seed * 7 + i)
        cx = bx0 + (bx1 - bx0) * (c + 0.5) / cols + rnd.uniform(-cw * 0.08, cw * 0.08)
        cy = by0 + (by1 - by0) * (r + 0.5) / max(1, rows) + rnd.uniform(-cw * 0.06, cw * 0.06)
        if i % 2 == 0:                                     # 照片
            card = _card_img(x.img(i, int(cw * 0.9), int(cw * 0.7)), max(3, int(cw * 0.04)), int(cw * 0.12))
        else:                                              # 便利貼 + 手寫字
            card = Image.new("RGBA", (int(cw * 0.85), int(cw * 0.85)), colors[i % 4] + (255,))
            cd = ImageDraw.Draw(card)
            cd.rectangle([0, 0, cw, cw * 0.12], fill=tuple(int(v * 0.92) for v in colors[i % 4]) + (255,))
            lab = ps[(i // 2) % len(ps)]
            _text(card, (cw * 0.425, cw * 0.47), lab, _fit(lab, "hand" if not _latin(lab) else "latin", cw * 0.7, cw * 0.4),
                  (60, 50, 60), "hand", shadow=False)
        s = 1.35 - 0.35 * p
        card = card.resize((max(2, int(card.width * s)), max(2, int(card.height * s))), Image.BILINEAR)
        ang = rnd.uniform(-8, 8)
        _drop(im, card, cx, cy - (1 - p) * S * 0.05, ang, 0.45)
        # 圖釘
        pr = max(3, int(S * 0.014))
        pcol = [(220, 40, 40), (40, 120, 220), (30, 170, 80), (240, 180, 20)][i % 4]
        pyy = cy - card.height / 2 * 0.86
        d2 = _dr(im)
        d2.ellipse([cx - pr, pyy - pr, cx + pr, pyy + pr], fill=pcol + (255,))
        d2.ellipse([cx - pr * 0.4, pyy - pr * 0.6, cx, pyy - pr * 0.2], fill=(255, 255, 255, 180))
    return _np(im)


# -------- 49 拍貼機
@_sc("拍貼機")
def _photobooth(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    im = _pil(_blur_bg(x.m(0), W, H, 0.5))
    n = 4
    strips = 2 if W >= H else 1
    sw = S * (0.3 if W >= H else 0.62)
    fh = sw * 0.72
    sh_ = fh * n + sw * 0.08 * (n + 1) + sw * 0.25
    sc = min(1.0, H * 0.94 / sh_)
    sw, fh, sh_ = sw * sc, fh * sc, sh_ * sc
    m = sw * 0.08
    ps = _parts(x.text, "{year}|好朋友")
    for s in range(strips):
        cx = W / 2 + (s - (strips - 1) / 2) * sw * 1.25
        # 一格一拍閃光拍下；整條從下面吐出來
        st = Image.new("RGBA", (int(sw), int(sh_)), (252, 252, 250, 255))
        for k in range(n):
            idx = s * n + k
            t0 = idx * x.beat
            if x.lt < t0:
                break
            ph = x.img(idx, int(sw - 2 * m), int(fh))
            ph = _grade(ph, "黑白" if (s + k) % 3 == 2 else "暖")
            st.paste(Image.fromarray(ph), (int(m), int(m + k * (fh + m))))
        lab = ps[s % len(ps)]
        _text(st, (sw / 2, sh_ - sw * 0.14), lab, _fit(lab, _k(lab), sw * 0.8, sw * 0.13), (60, 60, 70), shadow=False)
        rise = _out(min(1.0, x.lt / (x.beat * 2))) if s == 0 else _out(min(1.0, max(0, x.lt - x.beat * n) / (x.beat * 2)))
        ang = (-4 if s == 0 else 5) if W >= H else -2
        _drop(im, st, cx, H / 2 + (1 - rise) * H, ang, 0.5)
    # 拍照閃光
    if x.lt < x.beat * n * strips and x.bp() < 0.12:
        a = (0.12 - x.bp()) / 0.12 * 0.6
        im = _pil(_flash(_np(im), a))
    return _np(im)


# -------- 50 遊戲升級
@_sc("遊戲升級")
def _game_level(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    n = max(1, min(len(x.media), 6))
    seg = x.dur / n
    i = min(n - 1, int(x.lt / seg))
    lt = x.lt - i * seg
    base = x.img(i, W, H)
    # 像素化：剛換關時格子大，慢慢變清楚
    k = max(1, int(S / 18 * (1 - _out(min(1.0, lt / 0.6)))))
    if k > 1:
        sm = cv2.resize(base, (max(1, W // k), max(1, H // k)), interpolation=cv2.INTER_AREA)
        base = cv2.resize(sm, (W, H), interpolation=cv2.INTER_NEAREST)
    im = _pil(base)
    d = _dr(im)
    fs = int(S * 0.045)
    # 上方 HUD：關卡、分數、生命
    d.rectangle([0, 0, W, fs * 1.9], fill=(0, 0, 0, 150))
    _text(im, (W * 0.03, fs), f"LEVEL {i + 1}", fs, (255, 230, 80), "latin", anchor="lm", shadow=False)
    score = int((i * seg + lt) * 1234) % 1000000
    _text(im, (W * 0.5, fs), f"SCORE {score:06d}", fs, (255, 255, 255), "latin", shadow=False)
    hx = W * 0.97
    for h in range(3):
        cx = hx - h * fs * 1.2
        c = (255, 60, 80) if h < 3 - (i % 2) else (90, 90, 90)
        d.polygon([(cx, fs * 1.45), (cx - fs * 0.5, fs * 0.9), (cx - fs * 0.25, fs * 0.55), (cx, fs * 0.8),
                   (cx + fs * 0.25, fs * 0.55), (cx + fs * 0.5, fs * 0.9)], fill=c + (255,))
    # 下方經驗值條
    bw, bh = W * 0.6, S * 0.03
    bx, by = (W - bw) / 2, H - bh * 2.6
    d.rectangle([bx - 3, by - 3, bx + bw + 3, by + bh + 3], fill=(255, 255, 255, 255))
    d.rectangle([bx, by, bx + bw, by + bh], fill=(30, 30, 40, 255))
    d.rectangle([bx, by, bx + bw * min(1.0, lt / max(0.1, seg * 0.85)), by + bh], fill=(80, 220, 120, 255))
    _text(im, (bx - fs * 0.4, by + bh / 2), "EXP", int(fs * 0.7), (255, 255, 255), "latin", anchor="rm", shadow=False)
    # 關卡結尾 LEVEL UP!
    ps = _parts(x.text, "LEVEL UP!")
    if lt > seg * 0.62:
        q = _out((lt - seg * 0.62) / 0.25)
        t = ps[i % len(ps)]
        sz = int(_fit(t, _k(t), W * 0.8, S * 0.18) * (0.6 + 0.4 * q))
        _text(im, (W / 2, H * 0.46), t, sz, (255, 220, 40), stroke=max(3, S // 90), stroke_fill=(120, 40, 0))
        for j in range(10):                                # 星星
            a = j * 36 + lt * 120
            r = S * 0.3 * q
            sx, sy = W / 2 + r * math.cos(math.radians(a)), H * 0.46 + r * 0.6 * math.sin(math.radians(a))
            d.regular_polygon((sx, sy, S * 0.018), 4, rotation=45, fill=(255, 255, 160, 255))
    out = _np(im).astype(np.float32)
    out[::3] *= 0.9                                        # 掃描線
    return out.astype(np.uint8)


# -------- 51 相框牆
@_sc("相框牆")
def _frame_wall(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    wall = np.zeros((H, W, 3), np.float32)
    yy = np.linspace(0, 1, H)[:, None, None]
    wall[:] = np.array([214, 200, 182], np.float32) * (1 - 0.15 * yy)
    wall[:, ::max(4, W // 60)] *= 0.97                      # 壁紙直紋
    im = _pil(np.clip(wall, 0, 255).astype(np.uint8))
    # 相框位置（中心 x, y 比例、寬比例、高寬比）——左右對稱、不重疊
    land = [(0.5, 0.47, 0.3, 0.75), (0.18, 0.3, 0.16, 0.75), (0.82, 0.3, 0.16, 0.75),
            (0.18, 0.7, 0.16, 0.75), (0.82, 0.7, 0.16, 0.75)]
    port = [(0.5, 0.29, 0.6, 0.75), (0.27, 0.62, 0.36, 0.75), (0.73, 0.62, 0.36, 0.75),
            (0.27, 0.85, 0.36, 0.75), (0.73, 0.85, 0.36, 0.75)]
    lay = land if W >= H else port
    n = max(1, min(len(x.media), len(lay)))
    frames = [(110, 75, 40), (30, 30, 30), (200, 170, 90), (245, 245, 240)]
    zoom = 1 + 0.18 * _out(max(0, x.u - 0.7) / 0.3)        # 最後鏡頭慢慢推近中間大框
    zx, zy = W * lay[0][0], H * lay[0][1]
    for i in range(n):
        t0 = i * x.beat
        if x.lt < t0:
            break
        fx_, fy_, fw, ar = lay[i]
        p = _out(min(1.0, (x.lt - t0) / 0.3))
        pw = int(W * fw * 0.82)
        ph = int(pw * ar)
        b = max(4, pw // 16)
        mat = max(3, pw // 14)
        fr = Image.new("RGBA", (pw + 2 * (b + mat), ph + 2 * (b + mat)), frames[i % 4] + (255,))
        ImageDraw.Draw(fr).rectangle([b, b, fr.width - b - 1, fr.height - b - 1], fill=(250, 248, 242, 255))
        fr.paste(Image.fromarray(x.img(i, pw, ph)), (b + mat, b + mat))
        fr.putalpha(fr.getchannel("A").point(lambda v, a=p: int(v * a)))
        cx, cy = W * fx_, H * fy_ - (1 - p) * S * 0.04
        cx, cy = zx + (cx - zx) * zoom, zy + (cy - zy) * zoom
        if zoom > 1:
            fr = fr.resize((int(fr.width * zoom), int(fr.height * zoom)), Image.BILINEAR)
        _drop(im, fr, cx, cy, random.Random(x.seed + i).uniform(-1.5, 1.5), 0.4, sh_off=(S * 0.008, S * 0.014))
    t = _parts(x.text, "")[0]
    if t:
        _text(im, (W / 2, H * 0.08 if W >= H else H * 0.06), t, _fit(t, _k(t), W * 0.6, S * 0.07), (90, 70, 50),
              shadow=False)
    return _vignette(_np(im), 0.25)


# -------- 52 手寫信
@_sc("手寫信")
def _letter(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    im = _pil(_wood(W, H))
    pw, ph = (S * 0.95, S * 0.82) if W >= H else (W * 0.88, H * 0.7)
    paper = _pil(_paper(int(pw), int(ph), (248, 242, 226), 3))
    pd = ImageDraw.Draw(paper)
    lines = _parts(x.text, "親愛的你|謝謝這一路的陪伴|有你真好")
    lh = ph * 0.11
    for j in range(8):                                     # 信紙橫線
        y = ph * 0.2 + j * lh
        pd.line([pw * 0.08, y, pw * 0.92, y], fill=(200, 190, 220, 255), width=1)
    # 照片用紙膠帶貼在右上
    photo = _card_img(x.img(0, int(pw * 0.32), int(pw * 0.24)), max(3, int(pw * 0.012)))
    photo = photo.rotate(6, Image.BICUBIC, expand=True)
    paper.alpha_composite(photo, (int(pw * 0.62), int(ph * 0.05)))
    td = ImageDraw.Draw(paper)
    tx, ty = pw * 0.66, ph * 0.04
    td.polygon([(tx, ty), (tx + pw * 0.12, ty - ph * 0.02), (tx + pw * 0.13, ty + ph * 0.03), (tx + pw * 0.01, ty + ph * 0.05)],
               fill=(240, 200, 120, 190))
    # 太長的行自動換行（照片旁邊的行比較窄）
    fs0 = int(min(lh * 0.8, pw * 0.078))
    fnt = _font("hand", fs0)
    wrapped = []
    for l in lines:
        cur = ""
        for ch in l:
            y = ph * 0.2 + (len(wrapped) + 1) * lh - lh * 0.15
            maxw = pw * (0.5 if y - lh * 0.9 < ph * 0.05 + photo.height else 0.8)
            if cur and fnt.getlength(cur + ch) > maxw:
                wrapped.append(cur)
                cur = ""
            cur += ch
        wrapped.append(cur)
    lines = wrapped
    # 字一個一個寫出來
    total = sum(len(l) for l in lines)
    shown = int(total * min(1.0, x.u / 0.8))
    fs = int(min(lh * 0.8, pw * 0.078))
    c = 0
    for j, l in enumerate(lines[:7]):
        k = max(0, min(len(l), shown - c))
        c += len(l)
        if k:
            y = ph * 0.2 + (j + 1) * lh - lh * 0.15
            _text(paper, (pw * 0.1, y), l[:k], fs0, (40, 50, 110), "hand", anchor="ls", shadow=False)
    if x.u > 0.85:                                         # 署名愛心
        a = _out((x.u - 0.85) / 0.1)
        hx, hy, r = pw * 0.8, ph * 0.88, pw * 0.03 * a
        td.ellipse([hx - r * 2, hy - r * 1.6, hx, hy + r * 0.4], fill=(220, 60, 80, 255))
        td.ellipse([hx, hy - r * 1.6, hx + r * 2, hy + r * 0.4], fill=(220, 60, 80, 255))
        td.polygon([(hx - r * 1.95, hy - r * 0.4), (hx + r * 1.95, hy - r * 0.4), (hx, hy + r * 2.2)], fill=(220, 60, 80, 255))
    p = _out(min(1.0, x.lt / 0.6))
    _drop(im, paper, W / 2, H / 2 + (1 - p) * H * 0.3, -1.5, 0.5)
    return _np(im)


# -------- 53 晾衣繩
@_sc("晾衣繩")
def _clothesline(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    bg = np.zeros((H, W, 3), np.float32)
    yy = np.linspace(0, 1, H)[:, None, None]
    bg[:] = np.array([236, 228, 214], np.float32) * (1 - yy) + np.array([214, 200, 182], np.float32) * yy
    im = _pil(bg.astype(np.uint8))
    d = _dr(im)
    n = max(1, min(len(x.media), 4))
    ropes = [0.16] if W >= H else [0.08, 0.47]
    per = n if W >= H else 2
    cw = (W * 0.86 / per) * (0.9 if W >= H else 0.8)
    ph = min(cw * 1.2, H * (0.52 if W >= H else 0.26))
    rw = max(2, S // 220)

    def rope_y(r, px):
        sag = H * 0.05
        return H * r + sag * (1 - (2 * px / W - 1) ** 2)
    for r in ropes:
        pts = [(px, rope_y(r, px)) for px in np.linspace(-10, W + 10, 40)]
        d.line(pts, fill=(150, 120, 90, 255), width=rw)
    for i in range(n):
        t0 = i * x.beat
        if x.lt < t0:
            break
        row = 0 if W >= H else i // 2
        col = i if W >= H else i % 2
        cnt = per if W >= H else min(2, n - row * 2)
        px = W / 2 + (col - (cnt - 1) / 2) * (W * 0.86 / per)
        py = rope_y(ropes[row], px)
        lt = x.lt - t0
        drop = _back(min(1.0, lt / 0.35))
        py_ = py - (1 - drop) * H * 0.25
        ang = (random.Random(x.seed + i).uniform(-4, 4) + 9 * math.exp(-2.5 * lt) * math.sin(lt * 7)
               + 1.2 * math.sin(x.lt * 1.3 + i))
        card = _card_img(x.img(i, int(cw), int(ph)), max(4, int(cw * 0.05)), int(cw * 0.2))
        a = math.radians(ang)
        ch = card.height
        _drop(im, card, px + math.sin(a) * ch / 2, py_ + math.cos(a) * ch / 2 + S * 0.006, ang, 0.45)
        # 木夾子
        pw_, phh = S * 0.022, S * 0.07
        d = _dr(im)
        d.rounded_rectangle([px - pw_ / 2, py_ - phh * 0.35, px + pw_ / 2, py_ + phh * 0.65], radius=pw_ * 0.3,
                            fill=(196, 150, 96, 255), outline=(150, 108, 64, 255), width=max(1, rw // 2))
        d.line([px, py_ - phh * 0.3, px, py_ + phh * 0.6], fill=(150, 108, 64, 255), width=max(1, rw // 2))
    t = _parts(x.text, "曬曬我們的幸福")[0]
    if t and x.lt > x.beat * 0.5:
        a = int(255 * _out(min(1.0, (x.lt - x.beat * 0.5) / 0.5)))
        _text(im, (W / 2, H * (0.84 if W >= H else 0.91)), t, _fit(t, _k(t, "hand"), W * 0.7, S * 0.1),
              (90, 64, 44), _k(t, "hand"), shadow=False, alpha=a)
    return _np(im)


def _slate(w, title, date, scene, open_ang):
    """場記板（RGBA）。open_ang：拍板打開幾度（0 = 合上）。"""
    bh = int(w * 0.62)
    ah = int(w * 0.13)
    top = int(w * 0.32)                                   # 上面留給打開的拍板
    im = Image.new("RGBA", (w, bh + ah + top), (0, 0, 0, 0))
    d = _dr(im)
    y0 = top + ah
    d.rounded_rectangle([0, y0, w - 1, y0 + bh - 1], radius=max(3, w // 60), fill=(24, 24, 28, 255))
    lw = max(2, w // 180)
    rows = [0.0, 0.34, 0.58, 0.82]
    for r in rows[1:]:
        d.line([w * 0.04, y0 + bh * r, w * 0.96, y0 + bh * r], fill=(235, 235, 235, 255), width=lw)
    d.line([w * 0.5, y0 + bh * 0.34, w * 0.5, y0 + bh * 0.82], fill=(235, 235, 235, 255), width=lw)
    fs = int(bh * 0.07)
    lab = (200, 200, 200)
    _text(im, (w * 0.06, y0 + bh * 0.06), "PROD.", fs, lab, "latin", anchor="lt", shadow=False)
    _text(im, (w * 0.5, y0 + bh * 0.2), title, _fit(title, _k(title), w * 0.8, bh * 0.16), (255, 255, 255),
          shadow=False)
    _text(im, (w * 0.06, y0 + bh * 0.37), "SCENE", fs, lab, "latin", anchor="lt", shadow=False)
    _text(im, (w * 0.28, y0 + bh * 0.49), f"{scene:02d}", int(bh * 0.13), (255, 255, 255), "latin", shadow=False)
    _text(im, (w * 0.56, y0 + bh * 0.37), "TAKE", fs, lab, "latin", anchor="lt", shadow=False)
    _text(im, (w * 0.75, y0 + bh * 0.49), "1", int(bh * 0.13), (255, 255, 255), "latin", shadow=False)
    _text(im, (w * 0.06, y0 + bh * 0.61), "DATE", fs, lab, "latin", anchor="lt", shadow=False)
    _text(im, (w * 0.28, y0 + bh * 0.72), date, _fit(date, _k(date), w * 0.36, bh * 0.1), (255, 255, 255),
          shadow=False)
    _text(im, (w * 0.56, y0 + bh * 0.61), "CAMERA", fs, lab, "latin", anchor="lt", shadow=False)
    _text(im, (w * 0.75, y0 + bh * 0.72), "A", int(bh * 0.1), (255, 255, 255), "latin", shadow=False)
    _text(im, (w * 0.5, y0 + bh * 0.91), "ArchieKUO FILMS", int(bh * 0.06), (160, 160, 160), "latin", shadow=False)

    def stripes(ox, oy, ang):
        a = math.radians(-ang)
        ca, sa = math.cos(a), math.sin(a)

        def P(px, py):                                     # 以 (ox, oy) 為軸轉
            return (ox + px * ca - py * sa, oy + px * sa + py * ca)
        d.polygon([P(0, -ah), P(w, -ah), P(w, 0), P(0, 0)], fill=(24, 24, 28, 255))
        sw = w / 7
        for k in range(8):
            xa = k * sw - ah * 0.6
            d.polygon([P(max(0, xa), -ah), P(min(w, xa + sw * 0.5), -ah),
                       P(min(w, xa + sw * 0.5 + ah * 0.6), 0), P(max(0, xa + ah * 0.6), 0)],
                      fill=(240, 240, 240, 255))
    stripes(0, y0, 0)                                      # 下面固定的那條
    stripes(0, y0 - ah * 0.08, open_ang)                   # 上面會動的拍板
    return im


# -------- 54 場記板
@_sc("場記板")
def _clapper(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    n = max(1, min(len(x.media), 6))
    seg = x.dur / n
    i = min(n - 1, int(x.lt / seg))
    lt = x.lt - i * seg
    ps = _parts(x.text, "我們的故事|{year}")
    title, date = ps[0], (ps[1] if len(ps) > 1 else "")
    clap = min(0.45, seg * 0.35)                           # 第幾秒「啪」
    out_t = min(seg * 0.6, clap + 0.35)
    base = x.img(i, W, H)
    if lt < out_t:
        k = 1 - 0.55 * (1 - _out(max(0, lt - clap) / 0.25)) if lt > clap else 0.45
        img = (_acc.GaussianBlur(base, (0, 0), S / 90).astype(np.float32) * k).astype(np.uint8) if lt < clap \
            else (base.astype(np.float32) * k).astype(np.uint8)
    else:
        img = _zoom(base, 1 + 0.06 * (lt - out_t) / max(0.1, seg - out_t))
    im = _pil(img)
    if lt < out_t + 0.35:
        ang = 32 * (1 - _e(lt / clap)) if lt < clap else 0
        bw = int(S * (0.78 if W >= H else 0.82))
        sl = _slate(bw, title, date, i + 1, ang)
        p_in = _out(min(1.0, lt / 0.22))
        p_out = _e(max(0.0, lt - out_t) / 0.35)
        cy = H / 2 + (1 - p_in) * H * 0.6 + p_out * H * 1.1
        shake = S * 0.012 * math.sin(lt * 90) * math.exp(-25 * (lt - clap)) if lt > clap else 0
        _drop(im, sl, W / 2 + shake, cy, -3 if i % 2 else 3, 0.55)
    out = _np(im)
    if clap <= lt < clap + 0.12:
        out = _flash(out, (clap + 0.12 - lt) / 0.12 * 0.7)
    if lt >= out_t:                                        # 角落小字 SCENE 01
        im = _pil(out)
        q = int(255 * _out(min(1.0, (lt - out_t) / 0.3)))
        _text(im, (W * 0.04, H * 0.94), f"SCENE {i + 1:02d} · TAKE 1", int(S * 0.035), (255, 255, 255), "latin",
              anchor="ls", alpha=q)
        out = _np(im)
    return out


def _holo(w, h, shift):
    """收藏卡的彩虹反光（RGBA，斜的一條）。"""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = (xx / w + yy / h * 0.6) - shift
    band = np.exp(-((t - 0.5) ** 2) / 0.012)
    hue = ((xx / w + yy / h) * 180 + shift * 200) % 180
    hsv = np.stack([hue, np.full_like(hue, 160), np.full_like(hue, 255)], 2).astype(np.uint8)
    rgb = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
    a = (band * 120).clip(0, 255).astype(np.uint8)
    return Image.fromarray(np.dstack([rgb, a]), "RGBA")


# -------- 55 收藏卡
@_sc("收藏卡")
def _trading_card(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    n = max(1, min(len(x.media), 6))
    seg = x.dur / n
    i = min(n - 1, int(x.lt / seg))
    lt = x.lt - i * seg
    bg = _blur_bg(x.m(i), W, H, 0.35, 30)
    im = _pil(bg)
    d = _dr(im)
    rng = random.Random(x.seed + 7)
    for k in range(40):                                    # 閃閃星光
        sx, sy = rng.uniform(0, W), rng.uniform(0, H)
        tw = 0.5 + 0.5 * math.sin(x.lt * rng.uniform(2, 5) + k)
        r = S * 0.006 * tw + 1
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 245, 200, int(200 * tw)))
    ch = int(H * 0.84) if W >= H else int(min(H * 0.7, W * 0.8 * 1.4))
    cw = int(ch / 1.4)
    golds = [(214, 170, 60), (180, 190, 205), (90, 150, 230), (200, 90, 140)]
    col = golds[i % len(golds)]
    card = Image.new("RGBA", (cw, ch), col + (255,))
    cd = ImageDraw.Draw(card)
    b = int(cw * 0.05)
    cd.rounded_rectangle([b // 2, b // 2, cw - b // 2, ch - b // 2], radius=b, outline=(255, 255, 255, 180),
                         width=max(2, b // 5))
    pw_, phh = cw - 2 * b, int(ch * 0.66)
    card.paste(Image.fromarray(x.img(i, pw_, phh)), (b, int(b * 2.2)))
    ps = _parts(x.text, "爸爸|媽媽|寶貝")
    name = ps[i % len(ps)]
    cd.rectangle([b, b * 2.2 + phh, cw - b, ch - b], fill=(25, 25, 35, 255))
    _text(card, (cw / 2, b * 2.2 + phh + (ch - b - b * 2.2 - phh) * 0.38), name,
          _fit(name, _k(name), cw * 0.8, ch * 0.09), (255, 255, 255), shadow=False)
    stars = "★" * (5 - i % 2)
    _text(card, (cw / 2, ch - b - ch * 0.05), stars, int(ch * 0.045), (255, 215, 80), "title", shadow=False)
    _text(card, (b * 1.3, b * 1.1), f"No.{i + 1:02d}", int(b * 0.95), (40, 30, 10), "latin", anchor="lm", shadow=False)
    _text(card, (cw - b * 1.3, b * 1.1), "SSR" if i % 2 == 0 else "SR", int(b * 0.95), (40, 30, 10), "latin",
          anchor="rm", shadow=False)
    # 彩虹反光掃過
    shift = (lt / max(0.6, seg * 0.7)) * 1.6 - 0.3
    card.alpha_composite(_holo(cw, ch, shift))
    # 翻面登場：先看到背面，翻過來
    fp = min(1.0, lt / 0.55)
    th = math.pi * (1 - _e(fp))
    sx = abs(math.cos(th))
    if th > math.pi / 2:                                   # 背面
        card = Image.new("RGBA", (cw, ch), (30, 40, 90, 255))
        bd = ImageDraw.Draw(card)
        for k in range(0, cw + ch, max(6, cw // 14)):
            bd.line([k, 0, k - ch, ch], fill=(60, 80, 160, 255), width=max(2, cw // 60))
        bd.rounded_rectangle([b, b, cw - b, ch - b], radius=b, outline=col + (255,), width=max(3, b // 2))
        _text(card, (cw / 2, ch / 2), "★", int(cw * 0.4), col, "title", shadow=False)
    vw = max(2, int(cw * sx))
    card = card.resize((vw, ch), Image.BILINEAR)
    bob = S * 0.01 * math.sin(x.lt * 2.2)
    sc = 0.9 + 0.1 * _out(fp)
    if sc < 0.999:
        card = card.resize((max(2, int(card.width * sc)), int(ch * sc)), Image.BILINEAR)
    _drop(im, card, W / 2, H / 2 + bob, 0, 0.6, sh_off=(0, int(S * 0.025)))
    return _np(im)


@lru_cache(maxsize=4)
def _train_parts(W, H):
    """火車車廂（RGB）＋車窗遮罩（0~1）。"""
    S = min(W, H)
    yy = np.linspace(0, 1, H)[:, None, None]
    wall = np.zeros((H, W, 3), np.float32)
    wall[:] = np.array([70, 92, 96], np.float32) * (1.05 - 0.3 * yy)
    m = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(m)
    if W >= H:
        wins = [(W * 0.06, H * 0.22, W * 0.47, H * 0.8), (W * 0.53, H * 0.22, W * 0.94, H * 0.8)]
    else:
        wins = [(W * 0.08, H * 0.2, W * 0.92, H * 0.74)]
    r = int(S * 0.06)
    for w_ in wins:
        md.rounded_rectangle(w_, radius=r, fill=255)
    mask = np.asarray(m, np.float32) / 255
    # 窗框：外面一圈亮邊
    fr = Image.new("L", (W, H), 0)
    fd = ImageDraw.Draw(fr)
    for (a, b, c, d) in wins:
        e = S * 0.018
        fd.rounded_rectangle((a - e, b - e, c + e, d + e), radius=int(r + e), fill=255)
    frame = np.asarray(fr, np.float32) / 255 - mask
    wall = wall * (1 - frame[:, :, None]) + np.array([196, 200, 196], np.float32) * frame[:, :, None]
    # 窗下的小桌
    ty = (wins[0][3] + S * 0.06)
    wall[int(ty):int(ty + S * 0.03)] = (150, 120, 88)
    wall[int(ty + S * 0.03):int(ty + S * 0.05)] *= 0.6
    return np.clip(wall, 0, 255).astype(np.uint8), mask, wins


# -------- 56 火車窗景
@_sc("火車窗景")
def _train(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    wall, mask, wins = _train_parts(W, H)
    n = max(1, min(len(x.media), 8))
    top = int(min(w[1] for w in wins))
    bot = int(max(w[3] for w in wins))
    vh = bot - top
    pw = int(W * (0.62 if W >= H else 0.95))
    per = x.dur / n                                         # 一張照片經過車窗的時間
    off = x.lt / per * pw - W * 0.15
    sway = S * 0.006 * math.sin(x.lt * 9) + S * 0.003 * math.sin(x.lt * 23)
    scen = np.zeros((H, W, 3), np.uint8)
    i0 = int(off // pw)
    for k in range(i0 - W // pw - 2, i0 + 2):
        px = int(W - (off - k * pw) - pw)                  # 往左跑（窗外往後退）
        ph_img = x.img(k % n, pw, int(vh * 1.06))
        _paste(scen, ph_img, px, top - int(vh * 0.03) + int(sway))
    # 經過的電線桿（模糊的暗條）
    pole_p = (x.lt * 1.7) % 1.0
    px = int(W * (1.2 - pole_p * 1.6))
    if 0 <= px < W:
        pwid = max(4, int(S * 0.03))
        scen[:, max(0, px):min(W, px + pwid)] = (scen[:, max(0, px):min(W, px + pwid)] * 0.25).astype(np.uint8)
    scen = scen.astype(np.float32)
    # 玻璃反光
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    refl = np.clip(1 - np.abs((xx / W + yy / H * 0.5) - 0.55) * 9, 0, 1) * 0.12
    scen = scen * (1 - refl[:, :, None]) + 255 * refl[:, :, None]
    m = mask[:, :, None]
    out = wall.astype(np.float32) * (1 - m) + scen * m
    im = _pil(np.clip(out, 0, 255).astype(np.uint8))
    # 上方跑馬燈：下一站
    ps = _parts(x.text, "台北|台中|台南|高雄")
    st = ps[min(len(ps) - 1, int(x.u * len(ps)))] if ps else ""
    lw_, lh_ = W * (0.5 if W >= H else 0.84), S * 0.11
    lx, ly = (W - lw_) / 2, top * 0.32
    _dr(im).rounded_rectangle([lx, ly, lx + lw_, ly + lh_], radius=int(lh_ * 0.2), fill=(14, 14, 14, 255),
                                         outline=(90, 90, 90, 255), width=max(2, S // 300))
    msg = f"下一站  {st}"
    fs = _fit(msg, "title", lw_ * 0.86, lh_ * 0.66)
    _text(im, (W / 2, ly + lh_ / 2), msg, fs, (255, 150, 30), "title", shadow=False)
    return _np(im)


# -------- 57 泡泡
@_sc("泡泡")
def _bubbles(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    yy = np.linspace(0, 1, H)[:, None, None]
    bg = np.array([150, 205, 250], np.float32) * (1 - yy) + np.array([255, 205, 225], np.float32) * yy
    im = _pil(np.broadcast_to(bg, (H, W, 3)).astype(np.uint8))
    d = _dr(im)
    rng = random.Random(x.seed)
    for k in range(26):                                    # 背景小泡泡
        bx = rng.uniform(0, W)
        sp = rng.uniform(0.05, 0.12)
        by = (rng.uniform(0, 1) - x.lt * sp) % 1.15 * H - H * 0.05
        r = S * rng.uniform(0.008, 0.025)
        d.ellipse([bx - r, by - r, bx + r, by + r], outline=(255, 255, 255, 150), width=max(1, S // 400))
    n = max(1, min(len(x.media), 5))
    land = [(0.5, 0.44, 0.36), (0.19, 0.33, 0.2), (0.81, 0.33, 0.2), (0.27, 0.76, 0.15), (0.73, 0.76, 0.15)]
    port = [(0.5, 0.44, 0.38), (0.27, 0.73, 0.21), (0.73, 0.73, 0.21), (0.26, 0.15, 0.15), (0.74, 0.15, 0.15)]
    lay = land if W >= H else port
    order = sorted(range(n), key=lambda i: -lay[i][2])     # 小的先畫，大的在上面
    for i in reversed(order):
        t0 = i * x.beat
        if x.lt < t0:
            continue
        lt = x.lt - t0
        fx_, fy_, fr = lay[i]
        p = _back(min(1.0, lt / 0.45))
        r = S * fr * (0.3 + 0.7 * p) * (1 + 0.025 * math.sin(lt * 3 + i))
        cx = W * fx_ + S * 0.015 * math.sin(lt * 1.4 + i * 2)
        cy = H * fy_ + (1 - min(1.0, lt / 0.45)) * H * 0.25 + S * 0.012 * math.cos(lt * 1.1 + i)
        D = max(4, int(r * 2))
        ph = Image.fromarray(x.img(i, D, D)).convert("RGBA")
        w_ = max(2, D // 40)
        m = Image.new("L", (D * 2, D * 2), 0)              # 兩倍大畫再縮小：邊緣平滑
        ImageDraw.Draw(m).ellipse([w_ * 2, w_ * 2, D * 2 - w_ * 2 - 1, D * 2 - w_ * 2 - 1], fill=255)
        ph.putalpha(m.resize((D, D), Image.LANCZOS))
        # 泡泡彩虹邊＋亮點
        rim = Image.new("RGBA", (D, D), (0, 0, 0, 0))
        rd = ImageDraw.Draw(rim)
        rd.ellipse([w_ * 0.5, w_ * 0.5, D - w_ * 0.5, D - w_ * 0.5], outline=(255, 255, 255, 150), width=w_ * 2)
        cols = [(255, 120, 200), (255, 230, 120), (120, 240, 200), (120, 180, 255)]
        for k, c in enumerate(cols):
            rd.arc([w_, w_, D - w_, D - w_], k * 90 + lt * 40, k * 90 + 90 + lt * 40, fill=c + (230,), width=w_ * 2)
        rd.ellipse([D * 0.18, D * 0.14, D * 0.38, D * 0.28], fill=(255, 255, 255, 170))
        rd.ellipse([D * 0.68, D * 0.7, D * 0.76, D * 0.76], fill=(255, 255, 255, 120))
        ph.alpha_composite(rim)
        _ac(im, ph, int(cx - D / 2), int(cy - D / 2))
    t = _parts(x.text, "快樂長大")[0]
    if t and x.lt > x.beat:
        a = int(255 * _out(min(1.0, (x.lt - x.beat) / 0.5)))
        ty = H * (0.92 if W >= H else 0.88)
        _text(im, (W / 2, ty), t, _fit(t, _k(t, "round"), W * 0.7, S * 0.1), (255, 255, 255), _k(t, "round"),
              stroke=max(2, S // 160), stroke_fill=(240, 110, 160), alpha=a)
    return _np(im)


def _wobble_rect(x0, y0, x1, y1, seed, step=14):
    """手畫感的歪歪框（點的清單）"""
    rng = random.Random(seed)
    pts = []
    for (ax, ay, bx, by) in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
        L = math.hypot(bx - ax, by - ay)
        k = max(2, int(L / step))
        for j in range(k):
            u = j / k
            pts.append((ax + (bx - ax) * u + rng.uniform(-2, 2), ay + (by - ay) * u + rng.uniform(-2, 2)))
    pts.append(pts[0])
    return pts


def _partial(pts, u):
    n = max(2, int(len(pts) * max(0.0, min(1.0, u))))
    return pts[:n]


# -------- 58 蠟筆塗鴉
@_sc("蠟筆塗鴉")
def _crayon(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    im = _pil(_paper(W, H, (252, 249, 240), 5))
    n = max(1, min(len(x.media), 6))
    seg = x.dur / n
    i = min(n - 1, int(x.lt / seg))
    lt = x.lt - i * seg
    u = min(1.0, lt / max(0.4, seg * 0.6))
    pw, ph = (S * 1.05, S * 0.72) if W >= H else (W * 0.78, W * 0.98)
    cx, cy = W / 2, H * (0.46 if W >= H else 0.44)
    pop = 0.7 + 0.3 * _back(min(1.0, lt / 0.3))
    photo = Image.fromarray(x.img(i, int(pw), int(ph))).convert("RGBA")
    if pop < 0.999:
        photo = photo.resize((max(2, int(pw * pop)), max(2, int(ph * pop))), Image.BILINEAR)
    _drop(im, photo, cx, cy, -1.5 if i % 2 else 1.5, 0.3)
    d = _dr(im)
    cols = [(240, 80, 90), (60, 150, 240), (250, 180, 40), (90, 190, 90), (180, 100, 220)]
    lw = max(3, S // 120)
    for k in range(2):                                     # 兩圈蠟筆框
        e = S * (0.025 + 0.02 * k)
        pts = _wobble_rect(cx - pw / 2 - e, cy - ph / 2 - e, cx + pw / 2 + e, cy + ph / 2 + e, x.seed + i * 7 + k,
                           max(8, S // 60))
        d.line(_partial(pts, u * 1.2 - k * 0.2), fill=cols[(i + k) % 5] + (235,), width=lw, joint="curve")
    # 塗鴉：太陽、星星、愛心、雲
    def sun(px, py, r, q):
        d.ellipse([px - r, py - r, px + r, py + r], outline=(250, 170, 30, 255), width=lw)
        for a in range(int(8 * q)):
            ang = a * math.pi / 4
            d.line([px + r * 1.3 * math.cos(ang), py + r * 1.3 * math.sin(ang), px + r * 1.8 * math.cos(ang),
                    py + r * 1.8 * math.sin(ang)], fill=(250, 170, 30, 255), width=lw)

    def star(px, py, r, col, q):
        pts = []
        for a in range(11):
            rr = r if a % 2 == 0 else r * 0.45
            ang = -math.pi / 2 + a * math.pi / 5
            pts.append((px + rr * math.cos(ang), py + rr * math.sin(ang)))
        d.line(_partial(pts, q), fill=col + (255,), width=lw, joint="curve")

    def heart(px, py, r, q):
        pts = [(px + r * 16 * math.sin(t) ** 3 / 16, py - r * (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t)
                - math.cos(4 * t)) / 16) for t in np.linspace(0, 2 * math.pi, 40)]
        d.line(_partial(pts, q), fill=(240, 80, 120, 255), width=lw, joint="curve")
    if W >= H:
        spots = [("sun", W * 0.1, H * 0.16), ("star", W * 0.9, H * 0.16), ("heart", W * 0.1, H * 0.8),
                 ("star2", W * 0.9, H * 0.78)]
    else:
        spots = [("sun", W * 0.16, H * 0.08), ("star", W * 0.84, H * 0.08), ("heart", W * 0.16, H * 0.8),
                 ("star2", W * 0.84, H * 0.8)]
    for k, (kind, px, py) in enumerate(spots):
        q = max(0.0, min(1.0, (u - 0.15 * k) / 0.4))
        if q <= 0:
            continue
        r = S * 0.05
        if kind == "sun":
            sun(px, py, r * 0.8, q)
        elif kind == "heart":
            heart(px, py, r, q)
        else:
            star(px, py, r, (60, 150, 240) if kind == "star" else (180, 100, 220), q)
    ps = _parts(x.text, "我的寶貝|最可愛|天天開心")
    t = ps[i % len(ps)]
    if lt > 0.25:
        a = int(255 * _out(min(1.0, (lt - 0.25) / 0.4)))
        ty = cy + ph / 2 + (H - cy - ph / 2) * 0.55
        _text(im, (W / 2, ty), t, _fit(t, _k(t, "marker"), W * 0.7, (H - cy - ph / 2) * 0.6), cols[i % 5],
              _k(t, "marker"), shadow=False, alpha=a)
    return _np(im)


# -------- 59 身高尺
@_sc("身高尺")
def _height(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    wall = np.zeros((H, W, 3), np.float32)
    wall[:] = (236, 230, 214)
    wall[:, ::max(6, W // 40)] *= 0.98
    im = _pil(wall.astype(np.uint8))
    d = _dr(im)
    n = max(1, min(len(x.media), 6))
    seg = x.dur / n
    i = min(n - 1, int(x.lt / seg))
    lt = x.lt - i * seg
    # 尺：左邊直條
    rx = W * (0.08 if W >= H else 0.06)
    rw = S * 0.12
    top, bot = H * 0.06, H * 0.95
    d.rectangle([rx, top, rx + rw, bot], fill=(250, 214, 90, 255), outline=(200, 160, 50, 255), width=2)
    marks = 20
    for k in range(marks + 1):
        y = bot - (bot - top) * k / marks
        L = rw * (0.6 if k % 5 == 0 else 0.3)
        d.line([rx, y, rx + L, y], fill=(90, 70, 30, 255), width=max(1, S // 300))
        if k % 5 == 0 and 0 < k < marks:
            _text(im, (rx + rw * 0.8, y), str(k * 5 + 50), int(rw * 0.28), (90, 70, 30), "latin", shadow=False)
    # 箭頭往上長
    h0 = (i) / n
    h1 = (i + 1) / n
    hh = h0 + (h1 - h0) * _back(min(1.0, lt / 0.5))
    ay = bot - (bot - top) * (0.25 + 0.65 * hh)
    for k in range(i):                                     # 以前的高度留一條線
        py = bot - (bot - top) * (0.25 + 0.65 * (k + 1) / n)
        d.line([rx + rw, py, rx + rw + S * 0.08, py], fill=(240, 100, 100, 160), width=max(2, S // 200))
    d.polygon([(rx + rw + 2, ay), (rx + rw + S * 0.05, ay - S * 0.025), (rx + rw + S * 0.05, ay + S * 0.025)],
              fill=(230, 60, 70, 255))
    # 照片：右邊，拍立得
    if W >= H:
        pw, ph = W * 0.44, H * 0.66
        cx, cy = W * 0.64, H * 0.47
    else:
        pw, ph = W * 0.56, H * 0.44
        cx, cy = W * 0.64, H * 0.5
    p = _out(min(1.0, lt / 0.35))
    card = _card_img(x.img(i, int(pw), int(ph)), max(6, int(pw * 0.04)), int(pw * 0.14))
    _drop(im, card, cx, cy + (1 - p) * H * 0.2, (-3 if i % 2 else 3) * p, 0.45)
    d = _dr(im)
    ps = _parts(x.text, "1 歲|2 歲|3 歲|4 歲|5 歲|6 歲")
    lab = ps[i] if i < len(ps) else ""
    if lab:
        fs = int(S * 0.075)
        kind = "round" if not _latin(lab) else "latin"
        tw = _font(kind, fs).getlength(lab)
        lx = rx + rw + S * 0.065
        d.rounded_rectangle([lx - fs * 0.3, ay - fs * 0.7, lx + tw + fs * 0.3, ay + fs * 0.7], radius=int(fs * 0.5),
                            fill=(240, 90, 110, 255))
        _text(im, (lx, ay), lab, fs, (255, 255, 255), kind, anchor="lm", shadow=False)
    return _np(im)


# -------- 60 獎狀
@_sc("獎狀")
def _award(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    im = _pil(_wood(W, H, 5))
    if W >= H:
        cw, ch = S * 1.25, S * 0.88
    else:
        cw, ch = W * 0.9, H * 0.66
    cert = _pil(_paper(int(cw), int(ch), (250, 244, 225), 9))
    cd = ImageDraw.Draw(cert)
    g = (196, 152, 50)
    b = int(min(cw, ch) * 0.035)
    cd.rectangle([b, b, cw - b, ch - b], outline=g + (255,), width=max(3, b // 2))
    cd.rectangle([b * 1.8, b * 1.8, cw - b * 1.8, ch - b * 1.8], outline=g + (255,), width=max(1, b // 6))
    for (px, py) in ((b * 1.8, b * 1.8), (cw - b * 1.8, b * 1.8), (b * 1.8, ch - b * 1.8), (cw - b * 1.8, ch - b * 1.8)):
        cd.regular_polygon((px, py, b * 0.9), 4, rotation=45, fill=g + (255,))
    ps = _parts(x.text, "獎狀|最可愛獎|特頒此狀 以資鼓勵", 3)
    land = cw > ch * 1.2
    _text(cert, (cw / 2, ch * 0.15), ps[0], _fit(ps[0], _k(ps[0], "serif"), cw * 0.4, ch * 0.15), (170, 40, 40),
          _k(ps[0], "serif"), shadow=False)
    # 照片（橢圓）
    if land:
        ow, oh = cw * 0.33, ch * 0.58
        ox, oy = cw * 0.28, ch * 0.57
        tx = cw * 0.66
    else:
        ow, oh = cw * 0.5, ch * 0.36
        ox, oy = cw * 0.5, ch * 0.45
        tx = cw * 0.5
    phi = Image.fromarray(x.img(0, int(ow), int(oh))).convert("RGBA")
    m = Image.new("L", phi.size, 0)
    ImageDraw.Draw(m).ellipse([0, 0, phi.width - 1, phi.height - 1], fill=255)
    phi.putalpha(m)
    cert.alpha_composite(phi, (int(ox - ow / 2), int(oy - oh / 2)))
    cd.ellipse([ox - ow / 2 - 3, oy - oh / 2 - 3, ox + ow / 2 + 3, oy + oh / 2 + 3], outline=g + (255,),
               width=max(3, b // 3))
    a1 = int(255 * _out(max(0, x.u - 0.12) / 0.15))
    a2 = int(255 * _out(max(0, x.u - 0.3) / 0.15))
    if land:
        _text(cert, (tx, ch * 0.48), ps[1], _fit(ps[1], _k(ps[1]), cw * 0.5, ch * 0.14), (60, 40, 20), shadow=False,
              alpha=a1)
        _text(cert, (tx, ch * 0.66), ps[2], _fit(ps[2], _k(ps[2], "serif"), cw * 0.5, ch * 0.07), (90, 70, 40),
              _k(ps[2], "serif"), shadow=False, alpha=a2)
    else:
        _text(cert, (tx, ch * 0.73), ps[1], _fit(ps[1], _k(ps[1]), cw * 0.7, ch * 0.09), (60, 40, 20), shadow=False,
              alpha=a1)
        _text(cert, (tx, ch * 0.84), ps[2], _fit(ps[2], _k(ps[2], "serif"), cw * 0.75, ch * 0.05), (90, 70, 40),
              _k(ps[2], "serif"), shadow=False, alpha=a2)
    # 金色印章最後蓋上去
    if x.u > 0.55:
        q = min(1.0, (x.u - 0.55) / 0.12)
        sc = 1 + 1.2 * (1 - _out(q))
        R = min(cw, ch) * (0.09 if land else 0.085) * sc
        sx, sy = (cw * 0.87, ch * 0.82) if land else (cw * 0.85, ch * 0.6)
        seal = Image.new("RGBA", (int(R * 2.6), int(R * 2.6)), (0, 0, 0, 0))
        sd = ImageDraw.Draw(seal)
        c0 = R * 1.3
        sd.regular_polygon((c0, c0, R * 1.2), 16, fill=(212, 170, 60, int(255 * q)))
        sd.ellipse([c0 - R, c0 - R, c0 + R, c0 + R], fill=(230, 190, 80, int(255 * q)),
                   outline=(170, 120, 30, int(255 * q)), width=max(2, int(R * 0.06)))
        _text(seal, (c0, c0), "★", int(R * 1.1), (170, 110, 20), "title", shadow=False, alpha=int(255 * q))
        cert.alpha_composite(seal, (int(sx - c0), int(sy - c0)))
    p = _out(min(1.0, x.lt / 0.5))
    _drop(im, cert, W / 2, H / 2 + (1 - p) * H * 0.3, 0, 0.5)
    if 0.55 < x.u < 0.6:
        im = _pil(_flash(_np(im), 0.25))
    return _np(im)


# -------- 61 生日派對
@_sc("生日派對")
def _party(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    yy = np.linspace(0, 1, H)[:, None, None]
    bg = np.array([255, 236, 200], np.float32) * (1 - yy) + np.array([255, 200, 215], np.float32) * yy
    im = _pil(np.broadcast_to(bg, (H, W, 3)).astype(np.uint8))
    d = _dr(im)
    cols = [(240, 80, 100), (255, 190, 50), (80, 180, 240), (120, 200, 110), (190, 110, 230)]
    rng = random.Random(x.seed)
    # 彩紙往下飄
    for k in range(70):
        sx = rng.uniform(0, W) + S * 0.02 * math.sin(x.lt * rng.uniform(1, 3) + k)
        sp = rng.uniform(0.1, 0.25)
        sy = ((rng.uniform(0, 1) + x.lt * sp) % 1.1) * H - H * 0.05
        w_, h_ = S * 0.012, S * 0.006
        a = x.lt * rng.uniform(2, 6) + k
        pts = [(sx + math.cos(a) * w_ - math.sin(a) * h_, sy + math.sin(a) * w_ + math.cos(a) * h_),
               (sx - math.cos(a) * w_ - math.sin(a) * h_, sy - math.sin(a) * w_ + math.cos(a) * h_),
               (sx - math.cos(a) * w_ + math.sin(a) * h_, sy - math.sin(a) * w_ - math.cos(a) * h_),
               (sx + math.cos(a) * w_ + math.sin(a) * h_, sy + math.sin(a) * w_ - math.cos(a) * h_)]
        d.polygon(pts, fill=cols[k % 5] + (230,))
    # 氣球從下面飄上來（左右兩邊）
    for k in range(6):
        side = -1 if k % 2 == 0 else 1
        bx = W / 2 + side * W * (0.36 + 0.06 * (k // 2)) if W >= H else W / 2 + side * W * (0.3 + 0.08 * (k // 2))
        rise = _out(min(1.0, max(0.0, x.lt - k * 0.15) / 1.2))
        by = H * (1.25 - 0.85 * rise) + S * 0.08 * (k // 2) + S * 0.01 * math.sin(x.lt * 2 + k)
        r = S * 0.065
        d.line([(bx, by + r * 1.2), (bx + S * 0.01 * math.sin(x.lt * 3 + k), by + r * 4)], fill=(120, 120, 120, 255),
               width=max(1, S // 400))
        d.ellipse([bx - r, by - r * 1.2, bx + r, by + r * 1.2], fill=cols[k % 5] + (255,))
        d.polygon([(bx, by + r * 1.15), (bx - r * 0.15, by + r * 1.35), (bx + r * 0.15, by + r * 1.35)], fill=cols[k % 5] + (255,))
        d.ellipse([bx - r * 0.55, by - r * 0.8, bx - r * 0.25, by - r * 0.35], fill=(255, 255, 255, 150))
    # 照片（換張時彈一下）
    n = max(1, min(len(x.media), 6))
    seg = x.dur / n
    i = min(n - 1, int(x.lt / seg))
    lt = x.lt - i * seg
    pw, ph = (S * 1.12, S * 0.68) if W >= H else (W * 0.72, W * 0.86)
    sc = 0.75 + 0.25 * _back(min(1.0, lt / 0.35))
    card = _card_img(x.img(i, int(pw * sc), int(ph * sc)), max(5, int(pw * 0.025)))
    _drop(im, card, W / 2, H * (0.5 if W >= H else 0.47), (-2 if i % 2 else 2), 0.4)
    # 彩旗（上方兩串）
    d = _dr(im)
    for row in range(2):
        y0 = H * (0.03 + 0.05 * row)
        nflag = 11 if W >= H else 7
        drop_ = _out(min(1.0, max(0.0, x.lt - row * 0.2) / 0.6))
        pts = []
        for k in range(nflag + 1):
            px = W * (-0.02 + 1.04 * k / nflag)
            py = y0 + H * 0.05 * math.sin(math.pi * k / nflag) - (1 - drop_) * H * 0.2
            pts.append((px, py))
        d.line(pts, fill=(150, 110, 80, 255), width=max(2, S // 300))
        for k in range(nflag):
            (ax, ay), (bx, by) = pts[k], pts[k + 1]
            mx, my = (ax + bx) / 2, (ay + by) / 2
            fl = S * 0.07
            d.polygon([(ax + (bx - ax) * 0.1, ay + (by - ay) * 0.1), (ax + (bx - ax) * 0.9, ay + (by - ay) * 0.9),
                       (mx, my + fl)], fill=cols[(k + row * 2) % 5] + (255,))
    t = _parts(x.text, "生日快樂")[0]
    if t:
        a = int(255 * _out(min(1.0, max(0, x.lt - 0.4) / 0.5)))
        _text(im, (W / 2, H * (0.91 if W >= H else 0.86)), t, _fit(t, _k(t, "round"), W * 0.7, S * 0.11),
              (255, 255, 255), _k(t, "round"), stroke=max(3, S // 120), stroke_fill=(235, 90, 120), alpha=a)
    return _np(im)


def _brick(w, h, col, studs=True):
    """一塊積木（RGBA）：上面有圓凸點、邊緣有亮暗。"""
    b = Image.new("RGBA", (max(2, int(w)), max(2, int(h))), col + (255,))
    d = ImageDraw.Draw(b)
    e = max(1, int(min(w, h) * 0.06))
    d.rectangle([0, 0, w - 1, e], fill=tuple(min(255, c + 40) for c in col) + (255,))
    d.rectangle([0, h - e - 1, w - 1, h - 1], fill=tuple(max(0, c - 50) for c in col) + (255,))
    return b


# -------- 62 玩具積木
@_sc("玩具積木")
def _blocks(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    yy = np.linspace(0, 1, H)[:, None, None]
    mat = np.array([200, 232, 250], np.float32) * (1 - yy) + np.array([170, 214, 240], np.float32) * yy
    mat = np.broadcast_to(mat, (H, W, 3)).copy()
    g = max(8, S // 12)
    mat[::g] *= 0.94
    mat[:, ::g] *= 0.94
    im = _pil(mat.astype(np.uint8))
    d = _dr(im)
    n = max(1, min(len(x.media), 4))
    seg = x.dur / n
    i = min(n - 1, int(x.lt / seg))
    lt = x.lt - i * seg
    cols_n, rows_n = (6, 4) if W >= H else (4, 6)
    pw, ph = (S * 1.0, S * 0.62) if W >= H else (W * 0.84, H * 0.56)
    x0, y0 = (W - pw) / 2, H * (0.05 if W >= H else 0.08)
    bw, bh = pw / cols_n, ph / rows_n
    photo = x.img(i, int(pw), int(ph))
    order = list(range(cols_n * rows_n))
    random.Random(x.seed + i).shuffle(order)
    order.sort(key=lambda k: -(k // cols_n))              # 下面的先掉、上面的後掉
    fall_t = min(seg * 0.55, 1.6)
    for rank, k in enumerate(order):
        r, c = divmod(k, cols_n)
        t0 = rank / len(order) * fall_t
        if lt < t0:
            continue
        q = min(1.0, (lt - t0) / 0.28)
        yb = y0 + r * bh - (1 - q * q) * H * 0.9
        if q >= 1:                                         # 落地小彈跳
            yb -= max(0.0, math.sin(min(1.0, (lt - t0 - 0.28) / 0.15) * math.pi)) * bh * 0.08
        tile = photo[int(r * bh):int((r + 1) * bh), int(c * bw):int((c + 1) * bw)]
        if tile.size == 0:
            continue
        tl = Image.fromarray(tile).convert("RGBA")
        td = ImageDraw.Draw(tl)
        tw, th = tl.size
        e = max(1, int(min(tw, th) * 0.05))
        td.rectangle([0, 0, tw - 1, th - 1], outline=(0, 0, 0, 70), width=e)
        td.line([(0, 0), (tw, 0)], fill=(255, 255, 255, 90), width=e)
        im.alpha_composite(tl, (int(x0 + c * bw), max(-th + 1, int(yb)))) if yb >= 0 else _ac(im, tl, int(x0 + c * bw), int(yb))
        # 凸點（只在整排最上面那層）
        sr = min(bw, bh) * 0.13
        for sx in (0.3, 0.7):
            cx_, cy_ = x0 + c * bw + bw * sx, yb - sr * 0.25
            if r == 0 or True:
                d = _dr(im)
                avg = tuple(int(v) for v in tile.reshape(-1, 3).mean(0))
                d.ellipse([cx_ - sr, cy_ - sr * 0.55, cx_ + sr, cy_ + sr * 0.55], fill=tuple(min(255, v + 30) for v in avg) + (255,),
                          outline=tuple(max(0, v - 40) for v in avg) + (255,))
    # 下面字母積木一個一個跳出來
    t = _parts(x.text, "寶貝")[0]
    chars = list(t)[:8]
    if chars:
        cs = min(S * 0.26, (H - y0 - ph) * 0.8, (W * 0.9) / max(1, len(chars)) * 0.9)
        cols = [(240, 80, 90), (60, 150, 240), (250, 190, 40), (90, 190, 90), (180, 100, 220)]
        total_w = cs * len(chars) * 1.08
        by = y0 + ph + (H - y0 - ph) * 0.5
        for k, ch in enumerate(chars):
            t0 = 0.3 + k * min(0.25, x.beat * 0.5)
            if x.lt < t0:
                continue
            q = _back(min(1.0, (x.lt - t0) / 0.35))
            bx = W / 2 - total_w / 2 + k * cs * 1.08 + cs / 2
            blk = _brick(cs, cs, cols[k % 5])
            _text(blk, (cs / 2, cs / 2), ch, _fit(ch, _k(ch, "round"), cs * 0.7, cs * 0.7), (255, 255, 255),
                  _k(ch, "round"), shadow=False)
            if q < 0.999:
                blk = blk.resize((max(2, int(cs * q)), max(2, int(cs * q))), Image.BILINEAR)
            _drop(im, blk, bx, by + math.sin(x.lt * 3 + k) * S * 0.006, (k % 3 - 1) * 4, 0.45)
    return _np(im)


def _plane(d, cx, cy, r, col):
    """小飛機（往右飛）。"""
    pts = [(1.0, 0), (0.55, 0.12), (0.1, 0.75), (-0.1, 0.75), (0.15, 0.12), (-0.55, 0.12), (-0.75, 0.4), (-0.9, 0.4),
           (-0.8, 0), (-0.9, -0.4), (-0.75, -0.4), (-0.55, -0.12), (0.15, -0.12), (-0.1, -0.75), (0.1, -0.75),
           (0.55, -0.12)]
    d.polygon([(cx + px * r, cy + py * r) for px, py in pts], fill=col)


def _barcode(d, x0, y0, w, h, seed):
    rng = random.Random(seed)
    x = x0
    while x < x0 + w:
        bw = rng.choice((1, 1, 2, 3)) * max(1, w / 160)
        if rng.random() < 0.6:
            d.rectangle([x, y0, min(x0 + w, x + bw), y0 + h], fill=(30, 30, 30, 255))
        x += bw * 1.6


# -------- 63 登機證
@_sc("登機證")
def _boarding(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    yy = np.linspace(0, 1, H)[:, None, None]
    bg = np.array([40, 110, 190], np.float32) * (1 - yy) + np.array([120, 190, 240], np.float32) * yy
    im = _pil(np.broadcast_to(bg, (H, W, 3)).astype(np.uint8))
    d = _dr(im)
    rng = random.Random(x.seed)
    for k in range(5):                                     # 雲
        cx_ = (rng.uniform(0, 1) * W - x.lt * S * 0.05 * (1 + k % 2)) % (W * 1.3) - W * 0.15
        cy_ = rng.uniform(0.05, 0.95) * H
        r = S * rng.uniform(0.05, 0.09)
        for dx, dy, rr in ((0, 0, 1), (0.9, 0.15, 0.75), (-0.9, 0.2, 0.7)):
            d.ellipse([cx_ + dx * r - r * rr, cy_ + dy * r - r * rr * 0.7, cx_ + dx * r + r * rr, cy_ + dy * r + r * rr * 0.7],
                      fill=(255, 255, 255, 70))
    ps = _parts(x.text, "台北|東京|大阪|首爾")
    n = max(1, min(len(x.media), 6))
    seg = x.dur / n
    i = min(n - 1, int(x.lt / seg))
    lt = x.lt - i * seg
    fr, to = ps[i % len(ps)], ps[(i + 1) % len(ps)]
    land = W >= H
    bw, bh = (S * 1.3, S * 0.6) if land else (W * 0.9, H * 0.58)
    card = Image.new("RGBA", (int(bw), int(bh)), (252, 252, 250, 255))
    cd = ImageDraw.Draw(card)
    top = bh * (0.16 if land else 0.1)
    cd.rectangle([0, 0, bw, top], fill=(235, 90, 60, 255))
    _text(card, (bw * 0.04, top / 2), "BOARDING PASS", int(top * 0.45), (255, 255, 255), "latin", anchor="lm", shadow=False)
    _plane(cd, bw * 0.95, top / 2, top * 0.32, (255, 255, 255, 255))
    if land:
        stub = bw * 0.74
        ph_box = (bw * 0.03, top + bh * 0.06, bw * 0.3, bh * 0.94)
        info_x = bw * 0.34
    else:
        stub = None
        ph_box = (bw * 0.05, top + bh * 0.04, bw * 0.95, bh * 0.5)
        info_x = bw * 0.06
    pw_, ph_ = int(ph_box[2] - ph_box[0]), int(ph_box[3] - ph_box[1])
    card.paste(Image.fromarray(x.img(i, pw_, ph_)), (int(ph_box[0]), int(ph_box[1])))
    gy = top + bh * 0.08 if land else bh * 0.54
    lab = (130, 130, 140)
    _text(card, (info_x, gy), "FROM", int(bh * 0.04), lab, "latin", anchor="lt", shadow=False)
    mid = (stub if land else bw) * 0.5 + (info_x * 0.5 if land else 0)
    tx2 = (stub - bw * 0.05) if land else bw * 0.94
    _text(card, (tx2, gy), "TO", int(bh * 0.04), lab, "latin", anchor="rt", shadow=False)
    big = bh * (0.15 if land else 0.09)
    wmax = ((stub if land else bw) - info_x) * 0.4
    _text(card, (info_x, gy + bh * 0.07), fr, _fit(fr, _k(fr), wmax, big), (30, 40, 60), anchor="lt", shadow=False)
    _text(card, (tx2, gy + bh * 0.07), to, _fit(to, _k(to), wmax, big), (30, 40, 60), anchor="rt", shadow=False)
    # 中間小飛機沿虛線飛
    ly = gy + bh * 0.07 + big * 0.55
    lx0, lx1 = info_x + wmax + bh * 0.03, tx2 - wmax - bh * 0.03
    if lx1 > lx0:
        for k in range(int((lx1 - lx0) / (bh * 0.03))):
            xx = lx0 + k * bh * 0.03
            cd.line([xx, ly, xx + bh * 0.015, ly], fill=(180, 180, 190, 255), width=max(1, int(bh * 0.006)))
        px = lx0 + (lx1 - lx0) * _e(min(1.0, lt / max(0.4, seg * 0.6)))
        _plane(cd, px, ly, bh * 0.035, (235, 90, 60, 255))
    fy = gy + bh * (0.33 if land else 0.2)
    fields = [("FLIGHT", f"AK {2026 + i:04d}"[-6:]), ("GATE", f"{12 + i * 3}"), ("SEAT", f"{7 + i}A"),
              ("BOARDING", f"{9 + i}:30")]
    fw_ = ((stub if land else bw) - info_x - bw * 0.04) / 4
    for k, (a, b) in enumerate(fields):
        fx = info_x + k * fw_
        _text(card, (fx, fy), a, int(bh * 0.035), lab, "latin", anchor="lt", shadow=False)
        _text(card, (fx, fy + bh * 0.05), b, int(bh * 0.065), (30, 40, 60), "latin", anchor="lt", shadow=False)
    if land:
        for yy_ in range(int(top), int(bh), max(6, int(bh * 0.03))):        # 撕線
            cd.line([stub, yy_, stub, yy_ + bh * 0.012], fill=(170, 170, 170, 255), width=2)
        _barcode(cd, stub + bw * 0.03, top + bh * 0.12, bw * 0.2, bh * 0.5, x.seed + i)
        _text(card, (stub + bw * 0.13, bh * 0.82), f"{fr} → {to}", _fit(f"{fr} → {to}", "title", bw * 0.2, bh * 0.08),
              (30, 40, 60), "title", shadow=False)
    else:
        _barcode(cd, bw * 0.08, bh * 0.86, bw * 0.84, bh * 0.1, x.seed + i)
    p_in = _out(min(1.0, lt / 0.35))
    p_out = _e(max(0.0, (lt - (seg - 0.3)) / 0.3)) if i < n - 1 else 0.0
    cx = W / 2 + (1 - p_in) * W * 0.8 - p_out * W * 1.0
    _drop(im, card, cx, H / 2, (-2 if i % 2 else 2), 0.5)
    return _np(im)


# -------- 64 行李箱貼紙
@_sc("行李箱貼紙")
def _suitcase(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    im = _pil(_wood(W, H, 11))
    land = W >= H
    sw, sh = (S * 1.25, S * 0.82) if land else (W * 0.86, H * 0.66)
    cx, cy = W / 2, H * (0.53 if land else 0.54)
    case = Image.new("RGBA", (int(sw), int(sh + S * 0.12)), (0, 0, 0, 0))
    cd = ImageDraw.Draw(case)
    hy = S * 0.12
    cd.rounded_rectangle([sw * 0.38, 0, sw * 0.62, hy * 1.2], radius=int(hy * 0.4), outline=(60, 60, 70, 255),
                         width=max(4, int(S * 0.018)))
    cd.rounded_rectangle([0, hy, sw, hy + sh], radius=int(S * 0.06), fill=(46, 120, 150, 255), outline=(30, 80, 100, 255),
                         width=max(3, int(S * 0.008)))
    for k in range(1, 6):                                   # 箱子的直條紋
        xx = sw * k / 6
        cd.line([xx, hy + sh * 0.04, xx, hy + sh * 0.96], fill=(38, 104, 132, 255), width=max(2, int(S * 0.006)))
    for xx in (sw * 0.12, sw * 0.88):                       # 皮帶
        cd.rectangle([xx - S * 0.02, hy, xx + S * 0.02, hy + sh], fill=(120, 80, 50, 255))
    _drop(im, case, cx, cy - hy / 2, 0, 0.5)
    ps = _parts(x.text, "東京|首爾|曼谷|巴黎|紐約|雪梨")
    n = max(1, min(len(x.media), 8))
    rng = random.Random(x.seed)
    cols = [(240, 200, 60), (235, 90, 80), (90, 180, 120), (250, 250, 245), (180, 120, 220), (80, 160, 240)]
    gc, gr = (4, 2) if land else (2, 4)
    if n <= 6:
        gc, gr = (3, 2) if land else (2, 3)
    cw_, ch_ = sw / gc, sh / gr
    for i in range(n):
        t0 = i * x.beat
        if x.lt < t0:
            break
        q = min(1.0, (x.lt - t0) / 0.22)
        sc = 1.6 - 0.6 * _out(q)
        c_, r_ = i % gc, (i // gc) % gr
        px = cx - sw / 2 + cw_ * (c_ + 0.5) + rng.uniform(-0.08, 0.08) * cw_
        py = cy - sh / 2 + ch_ * (r_ + 0.5) + rng.uniform(-0.08, 0.08) * ch_
        size = min(cw_, ch_) * 0.86
        shape = i % 3
        st = Image.new("RGBA", (int(size), int(size)), (0, 0, 0, 0))
        sd = ImageDraw.Draw(st)
        col = cols[i % len(cols)]
        e = size * 0.06
        inner = int(size - 2 * e)
        ph = Image.fromarray(x.img(i, inner, int(inner * (0.72 if shape != 0 else 1.0)))).convert("RGBA")
        if shape == 0:                                     # 圓形貼紙
            sd.ellipse([0, 0, size - 1, size - 1], fill=col + (255,))
            m = Image.new("L", ph.size, 0)
            ImageDraw.Draw(m).ellipse([0, 0, ph.width - 1, ph.height - 1], fill=255)
            ph.putalpha(m)
            st.alpha_composite(ph, (int(e), int(e)))
            lab_y = size * 0.82
        else:                                              # 方形 / 圓角
            sd.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(size * (0.04 if shape == 1 else 0.16)),
                                 fill=col + (255,))
            st.alpha_composite(ph, (int(e), int(e)))
            lab_y = e + ph.height + (size - e - ph.height) / 2
        t = ps[i % len(ps)]
        bg_dark = sum(col) < 450
        _text(st, (size / 2, lab_y), t, _fit(t, _k(t), size * 0.8, size * 0.16), (255, 255, 255) if bg_dark or shape == 0
              else (40, 40, 50), stroke=max(2, int(size * 0.02)) if shape == 0 else 0, stroke_fill=(40, 40, 50),
              shadow=False)
        if sc > 1.001:
            st = st.resize((int(st.width * sc), int(st.height * sc)), Image.BILINEAR)
        _drop(im, st, px, py, rng.uniform(-12, 12), 0.35, sh_off=(S * 0.004, S * 0.006))
    return _np(im)


# -------- 65 火車票
@_sc("火車票")
def _train_ticket(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    n = max(1, min(len(x.media), 6))
    seg = x.dur / n
    i = min(n - 1, int(x.lt / seg))
    lt = x.lt - i * seg
    base = _zoom(x.img(i, W, H), 1.0 + 0.06 * lt / max(0.5, seg))
    im = _pil(base)
    ps = _parts(x.text, "台北|台中|台南|高雄")
    fr, to = ps[i % len(ps)], ps[(i + 1) % len(ps)]
    tw, th = (S * 0.62, S * 0.3) if W >= H else (W * 0.82, W * 0.4)
    tk = Image.new("RGBA", (int(tw), int(th)), (250, 232, 196, 255))
    td = ImageDraw.Draw(tk)
    for yy in range(0, int(th), max(3, int(th / 40))):        # 底紋
        td.line([0, yy, tw, yy], fill=(242, 218, 176, 255), width=1)
    td.rectangle([0, 0, tw, th * 0.2], fill=(214, 120, 60, 255))
    _text(tk, (tw * 0.05, th * 0.1), "幸福列車", int(th * 0.12), (255, 255, 255), "title", anchor="lm", shadow=False)
    _text(tk, (tw * 0.95, th * 0.1), f"No.{(x.seed + i * 37) % 9000 + 1000}", int(th * 0.09), (255, 240, 220), "latin",
          anchor="rm", shadow=False)
    big = th * 0.26
    _text(tk, (tw * 0.27, th * 0.45), fr, _fit(fr, _k(fr), tw * 0.36, big), (60, 40, 30), shadow=False)
    _text(tk, (tw * 0.73, th * 0.45), to, _fit(to, _k(to), tw * 0.36, big), (60, 40, 30), shadow=False)
    td.polygon([(tw * 0.46, th * 0.41), (tw * 0.52, th * 0.41), (tw * 0.52, th * 0.37), (tw * 0.56, th * 0.45),
                (tw * 0.52, th * 0.53), (tw * 0.52, th * 0.49), (tw * 0.46, th * 0.49)], fill=(214, 120, 60, 255))
    import datetime as _dt
    dd = _dt.date.today()
    info = f"{dd.year}.{dd.month:02d}.{min(28, dd.day + i):02d}   {8 + i * 2:02d}:15 開   {3 + i} 車 {12 + i * 3} 號"
    _text(tk, (tw / 2, th * 0.72), info, _fit(info, "title", tw * 0.9, th * 0.11), (90, 70, 50), "title", shadow=False)
    td.line([tw * 0.05, th * 0.86, tw * 0.95, th * 0.86], fill=(200, 170, 130, 255), width=max(1, int(th * 0.01)))
    _text(tk, (tw / 2, th * 0.93), "全票  NT$ 375", int(th * 0.08), (120, 90, 60), "title", shadow=False)
    # 剪票：喀一聲打一個洞
    punch_t = min(seg * 0.6, 0.9)
    if lt >= punch_t:
        r = th * 0.07
        hx, hy = tw * 0.05, th * 0.45
        tk_a = tk.split()[3]
        ImageDraw.Draw(tk_a).ellipse([hx - r, hy - r * 0.7, hx + r, hy + r * 0.7], fill=0)
        tk.putalpha(tk_a)
    p_in = _out(min(1.0, lt / 0.4))
    cx = W - tw * 0.55 - S * 0.04 + (1 - p_in) * tw * 1.2
    cy = H - th * 0.62 - S * 0.04
    if W < H:
        cx, cy = W / 2 + (1 - p_in) * W, H * 0.8
    shake = S * 0.008 * math.sin((lt - punch_t) * 80) * math.exp(-20 * (lt - punch_t)) if lt >= punch_t else 0
    _drop(im, tk, cx, cy + shake, 4 if i % 2 else -3, 0.5)
    return _np(im)


# -------- 66 底片樣張
@_sc("底片樣張")
def _contact(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    paper = np.full((H, W, 3), 244, np.uint8)
    n = max(1, min(len(x.media), 12))
    cols, rows = (4, 3) if W >= H else (2, 5)
    while cols * rows - cols >= n and rows > 1:
        rows -= 1
    fw = W * 0.9 / cols
    fh = fw * 0.68
    strip_h = fh * 1.32
    tot_h = strip_h * rows + S * 0.02 * (rows - 1)
    if tot_h > H * 0.9:
        k = H * 0.9 / tot_h
        fw, fh, strip_h, tot_h = fw * k, fh * k, strip_h * k, tot_h * k
    x0 = (W - fw * cols) / 2
    y0 = (H - tot_h) / 2
    im = _pil(paper)
    d = _dr(im)
    best = 0
    for r in range(rows):
        sy = y0 + r * (strip_h + S * 0.02)
        d.rectangle([x0 - fw * 0.05, sy, x0 + fw * cols + fw * 0.05, sy + strip_h], fill=(26, 22, 20, 255))
        for k in range(int(cols * 6)):                    # 齒孔
            hx = x0 + k * fw / 6 + fw * 0.04
            for hy in (sy + strip_h * 0.05, sy + strip_h * 0.89):
                d.rounded_rectangle([hx, hy, hx + fw * 0.07, hy + strip_h * 0.06], radius=2, fill=(240, 236, 228, 255))
        for c in range(cols):
            i = r * cols + c
            if i >= n:
                continue
            px, py = x0 + c * fw + fw * 0.04, sy + (strip_h - fh) / 2
            ph = Image.fromarray(x.img(i, int(fw * 0.92), int(fh))).convert("RGBA")
            im.alpha_composite(ph, (int(px), int(py)))
            _text(im, (px + fw * 0.08, sy + strip_h * 0.965), f"{i + 1}A", max(8, int(strip_h * 0.05)),
                  (230, 170, 60), "latin", shadow=False)
    # 紅筆圈出最好的那張（第一張有臉的，沒有就第一張），最後推進去
    if n > 1 and x.faces:
        best = next((k for k in range(n) if x.m(k) in x.faces), 0)
    r_, c_ = divmod(best, cols)
    bx = x0 + c_ * fw + fw * 0.5
    by = y0 + r_ * (strip_h + S * 0.02) + strip_h / 2
    q = max(0.0, min(1.0, (x.u - 0.25) / 0.25))
    if q > 0:
        pts = []
        for k in range(int(48 * q) + 1):
            a = -math.pi * 0.6 + k / 48 * math.pi * 2.15
            pts.append((bx + math.cos(a) * fw * 0.6, by + math.sin(a) * fh * 0.68))
        if len(pts) > 1:
            d = _dr(im)
            d.line(pts, fill=(220, 30, 40, 255), width=max(3, int(S * 0.008)), joint="curve")
    out = _np(im)
    zf = min(W / (fw * 0.92), H / fh) * 0.98
    e = _e(max(0.0, (x.u - 0.62) / 0.33))
    z = 1 + 0.06 * x.u + (zf - 1) * e                     # 一開始就慢慢推近一點點
    if z > 1.001:                                          # 推進去，同時把那一格移到畫面正中間
        tx, ty = bx + (W / 2 - bx) * e, by + (H / 2 - by) * e
        M = np.float32([[z, 0, tx - z * bx], [0, z, ty - z * by]])
        out = _acc.warpAffine(out, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return out


# ================================================================ v3.12 新場景
def _heart_poly(cx, cy, s, n=40):
    """愛心外框點（中心 cx, cy，寬約 2s）。"""
    pts = []
    for k in range(n):
        t = k / n * 2 * math.pi
        hx = 16 * math.sin(t) ** 3
        hy = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((cx + hx / 16 * s, cy - hy / 16 * s))
    return pts


def _round_img(img, radius):
    h, w = img.shape[:2]
    pic = Image.fromarray(img).convert("RGBA")
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], radius=int(radius), fill=255)
    pic.putalpha(m)
    return pic


def _circle_img(img):
    h, w = img.shape[:2]
    pic = Image.fromarray(img).convert("RGBA")
    m = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(m).ellipse([0, 0, w * 2 - 1, h * 2 - 1], fill=255)
    pic.putalpha(m.resize((w, h), Image.LANCZOS))
    return pic


def _seg(x: Ctx, n):
    """把整段平均分給 n 張素材：回傳 (第幾張, 這張走了多少 0~1)。"""
    n = max(1, n)
    step = x.dur / n
    i = min(n - 1, int(x.lt / step))
    return i, (x.lt - i * step) / step


# -------- 67 視訊通話
@_sc("視訊通話")
def _video_call(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, "阿公 阿嬤|好想你們", 2)
    n = max(1, len(x.media))
    ring = min(1.6, x.dur * 0.22)
    if x.lt < ring:                                       # 撥號中：模糊背景、頭像一圈一圈波紋
        im = _pil(_blur_bg(x.m(0), W, H, 0.5, 24))
        d = _dr(im)
        r = S * 0.13
        cx, cy = W / 2, H * 0.4
        for k in range(3):
            q = ((x.lt / 1.2) + k / 3) % 1.0
            rr = r * (1 + q * 0.9)
            d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=(255, 255, 255, int(160 * (1 - q))),
                      width=max(2, int(S * 0.006)))
        av = _circle_img(x.img(0, int(r * 2), int(r * 2)))
        im.alpha_composite(av, (int(cx - r), int(cy - r)))
        _text(im, (cx, cy + r * 1.55), ps[0], _fit(ps[0], "title", W * 0.8, S * 0.075), (255, 255, 255), "title")
        dots = "．" * (1 + int(x.lt * 3) % 3)
        _text(im, (cx, cy + r * 2.15), "視訊通話中" + dots, int(S * 0.04), (225, 225, 225), "title", shadow=False)
        _call_buttons(im, W, H, S, hang=True)
        return _np(im)
    lt = x.lt - ring
    span = max(0.1, x.dur - ring)
    n = min(n, 4)
    nr = max(1, n - 1)                                    # 最後一張是「自己」，其他輪流當家人畫面
    main_i = min(nr - 1, int(lt / (span / nr)))
    q = lt / span
    z = 1.04 + 0.05 * q
    base = x.img(main_i, int(W * z), int(H * z))
    oy, ox = (base.shape[0] - H) // 2, (base.shape[1] - W) // 2
    frame = np.ascontiguousarray(base[oy:oy + H, ox:ox + W])
    conn = _out(min(1.0, lt / 0.35))
    if conn < 1:                                          # 接通：從模糊變清楚
        bl = _blur_bg(x.m(0), W, H, 1.0, 24)
        frame = (frame.astype(np.float32) * conn + bl.astype(np.float32) * (1 - conn)).astype(np.uint8)
    im = _pil(frame)
    d = _dr(im)
    # 上方：名字＋通話時間（漸層暗條讓字清楚）
    bar = Image.new("RGBA", (W, int(S * 0.2)), (0, 0, 0, 0))
    g = Image.linear_gradient("L").resize((W, bar.height)).transpose(Image.FLIP_TOP_BOTTOM)
    bar.putalpha(g.point(lambda v: int(v * 0.55)))
    im.alpha_composite(bar, (0, 0))
    secs = int(lt) + 3
    _text(im, (W / 2, S * 0.06), ps[0], _fit(ps[0], "title", W * 0.6, S * 0.055), (255, 255, 255), "title")
    _text(im, (W / 2, S * 0.115), f"{secs // 60:02d}:{secs % 60:02d}", int(S * 0.034), (235, 235, 235), "latin")
    # 自己的小畫面（右上角，圓角）
    self_i = n - 1 if n > 1 else 0
    sw = int(S * (0.2 if W >= H else 0.26))
    sh = int(sw * 4 / 3)
    sp = _back(min(1.0, lt / 0.45))
    if sp > 0.02:
        pic = _round_img(x.img(self_i, sw, sh), sw * 0.12)
        brd = Image.new("RGBA", (sw + 6, sh + 6), (0, 0, 0, 0))
        ImageDraw.Draw(brd).rounded_rectangle([0, 0, sw + 5, sh + 5], radius=sw * 0.13, fill=(255, 255, 255, 230))
        brd.alpha_composite(pic, (3, 3))
        k = max(0.05, sp)
        brd = brd.resize((max(2, int(brd.width * k)), max(2, int(brd.height * k))), Image.BILINEAR)
        mx = S * 0.04
        _ac(im, brd, int(W - mx - brd.width), int(S * 0.17))
    # 想念的話（下方泡泡），愛心一顆顆往上飄
    t_msg = min(span * 0.35, 1.2)
    if lt > t_msg:
        a = _out(min(1.0, (lt - t_msg) / 0.4))
        fs = _fit(ps[1], "title", W * 0.7, S * 0.07)
        f = _font("title", fs)
        tb = d.textbbox((0, 0), ps[1], font=f)
        bw, bh = tb[2] - tb[0] + fs * 1.2, fs * 1.7
        by = H - S * 0.3 - bh - (1 - a) * S * 0.05
        d.rounded_rectangle([W / 2 - bw / 2, by, W / 2 + bw / 2, by + bh], radius=bh / 2, fill=(0, 0, 0, int(120 * a)))
        _text(im, (W / 2, by + bh / 2), ps[1], fs, (255, 255, 255), "title", shadow=False, alpha=int(255 * a))
        rnd = random.Random(x.seed + 9)
        for k in range(10):
            t0 = t_msg + k * 0.35
            if lt < t0:
                break
            p = (lt - t0) / 2.2
            if p > 1:
                continue
            hx = W * 0.5 + (rnd.random() - 0.5) * W * 0.5 + math.sin(p * 6 + k) * S * 0.03
            hy = by - p * H * 0.45
            hs = S * (0.025 + rnd.random() * 0.02)
            col = [(255, 80, 110), (255, 140, 170), (255, 200, 80)][k % 3]
            d.polygon(_heart_poly(hx, hy, hs), fill=col + (int(235 * (1 - p)),))
    _call_buttons(im, W, H, S, hang=False)
    return _np(im)


def _call_buttons(im, W, H, S, hang):
    d = _dr(im)
    r = S * 0.055
    y = H - S * 0.13
    gap = S * 0.2
    xs = [W / 2 - gap, W / 2, W / 2 + gap]
    cols = [(70, 70, 75, 190), (235, 64, 52, 255), (70, 70, 75, 190)]
    for cx, col in zip(xs, cols):
        d.ellipse([cx - r, y - r, cx + r, y + r], fill=col)
    lw = max(2, int(r * 0.12))
    # 左：麥克風
    cx = xs[0]
    d.rounded_rectangle([cx - r * 0.18, y - r * 0.5, cx + r * 0.18, y + r * 0.1], radius=r * 0.18, fill=(255, 255, 255, 255))
    d.arc([cx - r * 0.35, y - r * 0.3, cx + r * 0.35, y + r * 0.3], 20, 160, fill=(255, 255, 255, 255), width=lw)
    d.line([(cx, y + r * 0.3), (cx, y + r * 0.48)], fill=(255, 255, 255, 255), width=lw)
    # 中：掛斷（橫的話筒）
    cx = xs[1]
    d.rounded_rectangle([cx - r * 0.55, y - r * 0.12, cx + r * 0.55, y + r * 0.16], radius=r * 0.14, fill=(255, 255, 255, 255))
    d.rounded_rectangle([cx - r * 0.6, y - r * 0.02, cx - r * 0.3, y + r * 0.3], radius=r * 0.08, fill=(255, 255, 255, 255))
    d.rounded_rectangle([cx + r * 0.3, y - r * 0.02, cx + r * 0.6, y + r * 0.3], radius=r * 0.08, fill=(255, 255, 255, 255))
    # 右：鏡頭
    cx = xs[2]
    d.rounded_rectangle([cx - r * 0.5, y - r * 0.3, cx + r * 0.2, y + r * 0.3], radius=r * 0.1, fill=(255, 255, 255, 255))
    d.polygon([(cx + r * 0.22, y), (cx + r * 0.55, y - r * 0.28), (cx + r * 0.55, y + r * 0.28)], fill=(255, 255, 255, 255))


# -------- 68 雜誌封面
_MAG_CACHE: dict = {}


@_sc("雜誌封面")
def _magazine(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, "{title}|特別企劃|最美的瞬間|獨家專訪", 4)
    n = max(1, min(4, len(x.media)))
    i, q = _seg(x, n)
    ph = int(min(H * 0.92, W * 0.92 / 0.75))
    pw = int(ph * 0.75)
    bg = _grade(_blur_bg(x.m(i), W, H, 0.55), "暗")
    im = _pil(bg)

    def page(k, qq):
        lines = ps[1:]
        done = all(qq * 4 - 0.4 - j * 0.35 >= 1 for j in range(len(lines)))
        key = (x.m(k), pw, ph, tuple(ps), x.seed + k)
        if done and key in _MAG_CACHE and not _is_video(x.m(k)):
            return _MAG_CACHE[key]
        pg = base(k, key).copy()
        for j, ln in enumerate(lines):           # 封面標語一行一行滑進來（左邊）
            a = _out(max(0.0, min(1.0, (qq * 4 - 0.4 - j * 0.35))))
            if a <= 0:
                continue
            yy = ph * (0.62 + j * 0.085)
            big = j == 1
            fs = _fit(ln, "title", pw * (0.62 if big else 0.5), ph * (0.07 if big else 0.045))
            col = (255, 215, 90) if big else (255, 255, 255)
            _text(pg, (pw * 0.06 - (1 - a) * pw * 0.2, yy), ln, fs, col, "title", anchor="lm", alpha=int(255 * a))
        if done and not _is_video(x.m(k)):
            if len(_MAG_CACHE) > 12:
                _MAG_CACHE.clear()
            _MAG_CACHE[key] = pg
        return pg

    def base(k, key):
        if ("base",) + key in _MAG_CACHE and not _is_video(x.m(k)):
            return _MAG_CACHE[("base",) + key]
        pg = Image.fromarray(x.img(k, pw, ph)).convert("RGBA")
        # 上下加一點暗，字比較清楚
        sh = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
        g = Image.new("L", (1, 256))
        for yy in range(256):
            v = max(0.0, 1 - yy / 70) * 0.5 + max(0.0, (yy - 170) / 86) * 0.6
            g.putpixel((0, yy), int(min(1.0, v) * 255))
        sh = Image.new("RGBA", (pw, ph), (0, 0, 0, 255))
        sh.putalpha(g.resize((pw, ph)))
        pg.alpha_composite(sh)
        t = ps[0]
        kind = _k(t, "serif")
        _text(pg, (pw / 2, ph * 0.1), t, _fit(t, kind, pw * 0.9, ph * 0.13), (255, 255, 255), kind, shadow=True)
        import datetime
        dt = datetime.date.today()
        _text(pg, (pw * 0.06, ph * 0.195), f"No.{dt.month:02d}  {dt.year}", int(ph * 0.022), (255, 225, 120), "latin",
              anchor="lm", shadow=False)
        # 條碼＋價錢
        d = ImageDraw.Draw(pg)
        bx, by, bw_, bh_ = pw * 0.76, ph * 0.86, pw * 0.18, ph * 0.08
        d.rectangle([bx, by, bx + bw_, by + bh_], fill=(255, 255, 255, 255))
        _barcode(d, bx + bw_ * 0.08, by + bh_ * 0.1, bw_ * 0.84, bh_ * 0.62, x.seed + k)
        _text(pg, (bx + bw_ / 2, by + bh_ * 0.86), "NT$ 199", max(7, int(bh_ * 0.16)), (20, 20, 20), "latin", shadow=False)
        if not _is_video(x.m(k)):
            _MAG_CACHE[("base",) + key] = pg
        return pg

    cur = page(i, q)
    # 慢慢推近；換下一期時新的從右邊轉著滑進來，舊的在下面
    s = 1.0 + 0.03 * q
    if i > 0 and q < 0.22:
        old = page(i - 1, 1.0)
        _drop(im, old, W / 2, H / 2, 0, 0.5)
        e = _out(q / 0.22)
        cx = W / 2 + (1 - e) * (W * 0.5 + pw * 0.6)
        ang = (1 - e) * -8
    else:
        cx, ang = W / 2, 0.0
        if i == 0:
            e = _out(min(1.0, x.lt / 0.45))
            s *= 0.9 + 0.1 * e
    cur = cur.resize((max(2, int(pw * s)), max(2, int(ph * s))), Image.BILINEAR)
    _drop(im, cur, cx, H / 2, ang, 0.5)
    return _np(im)


# -------- 69 社群貼文
@_sc("社群貼文")
def _social_post(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, "我們的日常|被你們的愛包圍 ♥", 2)
    n = max(1, min(6, len(x.media)))
    cw = int(min(W * 0.9, H * 0.94 / 1.42))
    head = int(cw * 0.14)
    foot = int(cw * 0.28)
    chh = head + cw + foot
    im = _pil(_grade(_blur_bg(x.m(0), W, H, 0.6), "暖"))
    card = Image.new("RGBA", (cw, chh), (255, 255, 255, 255))
    d = ImageDraw.Draw(card, "RGBA")
    # 頭像＋名字
    ar = int(head * 0.62)
    ring = Image.new("RGBA", (ar + 6, ar + 6), (0, 0, 0, 0))
    ImageDraw.Draw(ring).ellipse([0, 0, ar + 5, ar + 5], fill=(240, 120, 60, 255))
    ring.alpha_composite(_circle_img(x.img(n - 1, ar, ar)), (3, 3))
    card.alpha_composite(ring, (int(cw * 0.04), int((head - ar - 6) / 2)))
    _text(card, (cw * 0.04 + ar + head * 0.3, head * 0.42), "archiekuo", int(head * 0.3), (20, 20, 20), "latin",
          anchor="lm", shadow=False)
    _text(card, (cw * 0.04 + ar + head * 0.3, head * 0.74), "影音工坊", int(head * 0.2), (120, 120, 120), "title",
          anchor="lm", shadow=False)
    for k in range(3):
        d.ellipse([cw * 0.92 - 3 + k * cw * 0.025, head / 2 - 3, cw * 0.92 + 3 + k * cw * 0.025, head / 2 + 3],
                  fill=(40, 40, 40, 255))
    # 照片輪播：一張一張往左滑
    step = x.dur / n
    i = min(n - 1, int(x.lt / step))
    q = (x.lt - i * step) / step
    sl = _e(max(0.0, (q - 0.86) / 0.14)) if i < n - 1 else 0.0
    photo = Image.new("RGBA", (cw, cw), (0, 0, 0, 255))
    photo.alpha_composite(Image.fromarray(x.img(i, cw, cw)).convert("RGBA"), (0, 0)) if sl == 0 else None
    if sl > 0:
        a = Image.fromarray(x.img(i, cw, cw)).convert("RGBA")
        b = Image.fromarray(x.img(i + 1, cw, cw)).convert("RGBA")
        off = int(sl * cw)
        _ac(photo, a, -off, 0)
        _ac(photo, b, cw - off, 0)
    # 雙擊愛心（每張照片中間跳一次）
    hq = (q - 0.35) / 0.3
    if 0 <= hq <= 1:
        pd = ImageDraw.Draw(photo, "RGBA")
        sc = _back(min(1.0, hq / 0.4)) * (1 - max(0.0, (hq - 0.7) / 0.3) * 0.3)
        al = int(240 * (1 - max(0.0, (hq - 0.7) / 0.3)))
        pd.polygon(_heart_poly(cw / 2, cw / 2, cw * 0.17 * sc), fill=(255, 255, 255, al))
    card.alpha_composite(photo, (0, head))
    # 下方：愛心、留言、分享、輪播點點、按讚數、說明文字
    y0 = head + cw
    ic = foot * 0.16
    liked = x.lt > step * 0.4
    hx, hy = cw * 0.06, y0 + foot * 0.2
    pop = 1.0
    if liked:
        pop = 1 + 0.35 * max(0.0, 1 - (x.lt - step * 0.4) / 0.25)
    if liked:
        d.polygon(_heart_poly(hx + ic * 0.5, hy, ic * 0.55 * pop), fill=(237, 73, 86, 255))
    else:
        d.line(_heart_poly(hx + ic * 0.5, hy, ic * 0.55) + [_heart_poly(hx + ic * 0.5, hy, ic * 0.55)[0]],
               fill=(30, 30, 30, 255), width=max(2, int(ic * 0.12)))
    bx = hx + ic * 1.6
    d.ellipse([bx, hy - ic * 0.5, bx + ic, hy + ic * 0.5], outline=(30, 30, 30, 255), width=max(2, int(ic * 0.12)))
    d.polygon([(bx + ic * 0.15, hy + ic * 0.3), (bx + ic * 0.05, hy + ic * 0.6), (bx + ic * 0.4, hy + ic * 0.45)],
              fill=(30, 30, 30, 255))
    sx = bx + ic * 1.6
    d.polygon([(sx, hy - ic * 0.45), (sx + ic * 1.05, hy - ic * 0.45), (sx + ic * 0.45, hy + ic * 0.55),
               (sx + ic * 0.38, hy + ic * 0.02)], outline=(30, 30, 30, 255), width=max(2, int(ic * 0.12)))
    if n > 1:
        dr = foot * 0.025
        tot = n * dr * 3.2
        for k in range(n):
            cx = cw / 2 - tot / 2 + k * dr * 3.2 + dr
            d.ellipse([cx - dr, hy - dr, cx + dr, hy + dr], fill=(56, 151, 240, 255) if k == i else (200, 200, 200, 255))
    likes = int(128 + 2400 * _out(x.u) + (37 if liked else 0))
    _text(card, (cw * 0.05, y0 + foot * 0.46), f"{likes:,} 個讚", int(foot * 0.13), (20, 20, 20), "title", anchor="lm",
          shadow=False)
    fs = _fit(ps[0], "title", cw * 0.88, foot * 0.13)
    _text(card, (cw * 0.05, y0 + foot * 0.66), ps[0], fs, (20, 20, 20), "title", anchor="lm", shadow=False)
    if len(ps) > 1:
        fs2 = _fit(ps[1], "title", cw * 0.88, foot * 0.11)
        _text(card, (cw * 0.05, y0 + foot * 0.84), ps[1], fs2, (90, 90, 90), "title", anchor="lm", shadow=False)
    # 卡片登場：從下面滑上來
    e = _out(min(1.0, x.lt / 0.5))
    m = Image.new("L", card.size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, cw - 1, chh - 1], radius=int(cw * 0.03), fill=255)
    card.putalpha(m)
    _drop(im, card, W / 2, H / 2 + (1 - e) * H * 0.7, 0, 0.45)
    return _np(im)


# -------- 70 新聞快報
@_sc("新聞快報")
def _news(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, "快報|{title}全家出遊 現場直擊|天氣晴朗 心情超好 歡迎收看 ── 影音工坊新聞台", 3)
    n = max(1, min(4, len(x.media)))
    i, q = _seg(x, n)
    z = 1.03 + 0.06 * q
    base = x.img(i, int(W * z), int(H * z))
    oy, ox = (base.shape[0] - H) // 2, (base.shape[1] - W) // 2
    frame = np.ascontiguousarray(base[oy:oy + H, ox:ox + W])
    if i > 0 and q < 0.08:                                   # 換畫面：橫向擦過
        prev = x.img(i - 1, W, H)
        cut = int(W * _e(q / 0.08))
        frame = frame.copy()
        frame[:, cut:] = prev[:, cut:]
    im = _pil(frame)
    d = _dr(im)
    m = S * 0.04
    # 左上 LIVE＋時間
    fs = int(S * 0.036)
    blink = 0.55 + 0.45 * (math.sin(x.lt * 6) > 0)
    d.rounded_rectangle([m, m, m + fs * 3.6, m + fs * 1.6], radius=fs * 0.2, fill=(215, 25, 32, 240))
    d.ellipse([m + fs * 0.35, m + fs * 0.6, m + fs * 0.75, m + fs * 1.0], fill=(255, 255, 255, int(255 * blink)))
    _text(im, (m + fs * 2.2, m + fs * 0.8), "LIVE", fs, (255, 255, 255), "latin", shadow=False)
    import datetime
    now = datetime.datetime.now()
    _text(im, (m + fs * 4.1, m + fs * 0.8), f"{now.hour:02d}:{now.minute:02d}", fs, (255, 255, 255), "latin", anchor="lm")
    # 右上台標
    _text(im, (W - m, m + fs * 0.8), "影音工坊新聞台", int(fs * 0.9), (255, 255, 255), "title", anchor="rm")
    # 下方標題條（直式往上放，避開手機下方按鈕）
    bh = S * 0.12
    by = H * (0.74 if W >= H else 0.66)
    e = _out(min(1.0, x.lt / 0.5))
    lab = ps[0]
    lw = _font("title", int(bh * 0.5)).getlength(lab) + bh * 0.6
    bw = W * 0.92
    x0 = W * 0.04 - (1 - e) * W
    d.rectangle([x0, by, x0 + bw, by + bh], fill=(250, 250, 250, 245))
    d.rectangle([x0, by, x0 + lw, by + bh], fill=(205, 22, 30, 255))
    _text(im, (x0 + lw / 2, by + bh / 2), lab, int(bh * 0.5), (255, 255, 255), "title", shadow=False)
    head = ps[1]
    hf = _fit(head, "title", bw - lw - bh * 0.6, bh * 0.52)
    _text(im, (x0 + lw + bh * 0.3, by + bh / 2), head, hf, (20, 20, 30), "title", anchor="lm", shadow=False)
    # 跑馬燈
    th = bh * 0.55
    ty = by + bh
    d.rectangle([x0, ty, x0 + bw, ty + th], fill=(18, 40, 110, 240))
    tick = (ps[2] if len(ps) > 2 else head) + "　　●　　"
    tf = int(th * 0.6)
    tl = max(1.0, _font("title", tf).getlength(tick))
    strip = Image.new("RGBA", (int(bw), int(th)), (0, 0, 0, 0))
    off = (x.lt * S * 0.25) % tl
    k = 0
    while -off + k * tl < bw:
        _text(strip, (-off + k * tl, th / 2), tick, tf, (255, 255, 255), "title", anchor="lm", shadow=False)
        k += 1
    _ac(im, strip, int(x0), int(ty))
    return _np(im)


def _star5(cx, cy, r1, r2, rot=-90):
    pts = []
    for i in range(10):
        r = r1 if i % 2 == 0 else r2
        a = math.radians(rot + i * 36)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _flower(d, cx, cy, r, col, center=(255, 220, 80, 255)):
    for k in range(5):
        a = k / 5 * 2 * math.pi - math.pi / 2
        px, py = cx + math.cos(a) * r * 0.62, cy + math.sin(a) * r * 0.62
        d.ellipse([px - r * 0.5, py - r * 0.5, px + r * 0.5, py + r * 0.5], fill=col)
    d.ellipse([cx - r * 0.36, cy - r * 0.36, cx + r * 0.36, cy + r * 0.36], fill=center)


_RAINBOW = [(255, 70, 70), (255, 150, 30), (250, 210, 0), (60, 190, 80), (40, 150, 255), (170, 80, 230)]


# -------- 71 早安圖
@_sc("早安圖")
def _morning(x: Ctx):
    """長輩最愛的早安圖：照片、花朵、閃亮星星、彩色大字「早安」跳出來、紅字祝福語。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, "早安|平安喜樂 天天開心|身體健康 萬事如意", 2)
    n = max(1, min(4, len(x.media)))
    i, q = _seg(x, n)
    z = 1.03 + 0.07 * q
    base = x.img(i, int(W * z), int(H * z))
    oy, ox = (base.shape[0] - H) // 2, (base.shape[1] - W) // 2
    frame = np.ascontiguousarray(base[oy:oy + H, ox:ox + W])
    if i > 0 and q < 0.1:
        prev = x.img(i - 1, W, H)
        a = _e(q / 0.1)
        frame = (frame.astype(np.float32) * a + prev.astype(np.float32) * (1 - a)).astype(np.uint8)
    im = _pil(frame)
    d = _dr(im)
    # 四個角的花
    rnd = random.Random(x.seed)
    cols = [(255, 120, 160, 235), (255, 90, 90, 235), (255, 180, 60, 235), (200, 120, 255, 235)]
    for k, (fx_, fy_) in enumerate(((0.05, 0.08), (0.95, 0.08), (0.05, 0.92), (0.95, 0.92))):
        for j in range(3):
            r = S * (0.05 + 0.02 * ((j + k) % 2))
            sway = math.sin(x.lt * 2 + k + j) * S * 0.006
            cx = W * fx_ + (j - 1) * S * 0.07 * (1 if fx_ < 0.5 else -1) + sway
            cy = H * fy_ + (j % 2) * S * 0.05 * (1 if fy_ < 0.5 else -1)
            _flower(d, cx, cy, r, cols[(k + j) % 4])
    # 閃亮星星
    for k in range(14):
        sx, sy = rnd.random() * W, rnd.random() * H * 0.9
        tw = 0.5 + 0.5 * math.sin(x.lt * 5 + k * 1.7)
        r = S * 0.018 * (0.4 + tw)
        d.polygon(_star5(sx, sy, r, r * 0.4), fill=(255, 250, 200, int(230 * tw)))
    # 大字「早安」：一個字一個字彈出來，每個字不同顏色、白色粗邊
    g = ps[0]
    gs = _fit(g, "title", W * 0.8, S * 0.26)
    f = _font("title", gs)
    total = sum(f.getlength(ch) for ch in g) + gs * 0.08 * (len(g) - 1)
    gx = W / 2 - total / 2
    gy = H * (0.3 if W >= H else 0.26)
    for k, ch in enumerate(g):
        t0 = 0.15 + k * 0.18
        p = _back(min(1.0, max(0.0, (x.lt - t0) / 0.35)), 2.2)
        cw = f.getlength(ch)
        if p > 0.02:
            bob = math.sin(x.lt * 3 + k) * S * 0.008
            sz = max(6, int(gs * p))
            _text(im, (gx + cw / 2, gy + bob), ch, sz, _RAINBOW[k % len(_RAINBOW)], "title",
                  stroke=max(2, int(sz * 0.09)), stroke_fill=(255, 255, 255))
        gx += cw + gs * 0.08
    # 祝福語（每張照片換一句），紅字黃邊，下方
    bl = ps[1:] if len(ps) > 1 else ["平安喜樂"]
    line = bl[i % len(bl)]
    a = _out(min(1.0, max(0.0, (q * x.dur / n - (0.6 if i == 0 else 0.15)) / 0.4)))
    if a > 0:
        ls = _fit(line, "title", W * 0.86, S * 0.11)
        _text(im, (W / 2, H * (0.8 if W >= H else 0.72) + (1 - a) * S * 0.05), line, ls, (220, 20, 30), "title",
              stroke=max(2, int(ls * 0.1)), stroke_fill=(255, 235, 90), alpha=int(255 * a))
    return _np(im)


# -------- 72 KTV 畫面
@_sc("KTV 畫面")
def _ktv_screen(x: Ctx):
    """老 KTV 伴唱帶畫面：照片慢慢移動，左上歌名演唱者，下面兩行歌詞一個字一個字變藍。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, "{title}|演唱：ArchieKUO|想把最美的時光|唱成一首歌|有你在身旁|每天都是晴天", 3)
    n = max(1, min(4, len(x.media)))
    i, q = _seg(x, n)
    z = 1.12
    base = x.img(i, int(W * z), int(H * z))
    pan = (q - 0.5) * (base.shape[1] - W) * 0.9
    ox = int((base.shape[1] - W) / 2 + pan)
    oy = (base.shape[0] - H) // 2
    frame = np.ascontiguousarray(base[oy:oy + H, ox:ox + W])
    if i > 0 and q < 0.12:
        prev = x.img(i - 1, W, H)
        a = _e(q / 0.12)
        frame = (frame.astype(np.float32) * a + prev.astype(np.float32) * (1 - a)).astype(np.uint8)
    frame = _grade(frame, "暖")
    im = _pil(frame)
    d = _dr(im)
    m = S * 0.05
    # 開頭：歌名大字（前 1.6 秒），之後縮到左上角
    title, singer = ps[0], ps[1] if len(ps) > 1 else ""
    e = _e(min(1.0, max(0.0, (x.lt - 1.4) / 0.4)))
    if e < 1:
        a = 1 - e
        ts = _fit(title, _k(title, "title"), W * 0.8, S * 0.13)
        _text(im, (W / 2, H * 0.42), title, ts, (255, 255, 255), _k(title, "title"), stroke=max(2, ts // 14),
              stroke_fill=(30, 60, 170), alpha=int(255 * a))
        _text(im, (W / 2, H * 0.42 + ts * 1.1), singer, int(ts * 0.42), (255, 240, 160), "title",
              stroke=max(1, ts // 30), stroke_fill=(30, 60, 170), alpha=int(255 * a))
    if e > 0:
        ts = int(S * 0.045)
        _text(im, (m, m), "♪ " + title, ts, (255, 255, 255), "title", anchor="lt", stroke=2, stroke_fill=(30, 60, 170),
              alpha=int(255 * e))
        _text(im, (m, m + ts * 1.4), singer, int(ts * 0.75), (255, 240, 160), "title", anchor="lt", stroke=2,
              stroke_fill=(30, 60, 170), alpha=int(255 * e))
    # 右上：伴唱
    bs = int(S * 0.034)
    d.rounded_rectangle([W - m - bs * 3.4, m, W - m, m + bs * 1.5], radius=bs * 0.3, fill=(200, 30, 60, 220))
    _text(im, (W - m - bs * 1.7, m + bs * 0.75), "伴唱", bs, (255, 255, 255), "title", shadow=False)
    # 歌詞：兩行，上行靠左、下行靠右，唱到哪裡就變藍（KTV 填色）
    lyr = ps[2:] or ["啦啦啦"]
    t_start = 1.8
    if x.lt > t_start - 0.3:
        per = max(1.2, (x.dur - t_start) / max(1, len(lyr)))
        k = min(len(lyr) - 1, max(0, int((x.lt - t_start) / per)))
        fs = int(S * 0.075)
        for row in (0, 1):
            j = k - (k % 2) + row
            if j >= len(lyr):
                continue
            txt = lyr[j]
            fs_ = min(fs, _fit(txt, "title", W * 0.8, S * 0.09))
            f = _font("title", fs_)
            tw = f.getlength(txt)
            yy = H * (0.8 if W >= H else 0.74) + row * fs * 1.45
            xx = W * 0.08 if row == 0 else W * 0.92 - tw
            prog = max(0.0, min(1.0, (x.lt - t_start - j * per) / (per * 0.85)))
            sw = max(2, fs_ // 12)
            layer = Image.new("RGBA", (int(tw + sw * 4), int(fs_ * 1.6)), (0, 0, 0, 0))
            ld = ImageDraw.Draw(layer)
            ld.text((sw * 2, fs_ * 0.8), txt, font=f, fill=(255, 255, 255, 255), anchor="lm", stroke_width=sw,
                    stroke_fill=(20, 20, 20, 255))
            if prog > 0:
                hl = Image.new("RGBA", layer.size, (0, 0, 0, 0))
                ImageDraw.Draw(hl).text((sw * 2, fs_ * 0.8), txt, font=f, fill=(60, 150, 255, 255), anchor="lm",
                                        stroke_width=sw, stroke_fill=(255, 255, 255, 255))
                cut = int(sw * 2 + tw * prog)
                layer.paste(hl.crop((0, 0, cut, hl.height)), (0, 0))
            _ac(im, layer, int(xx - sw * 2), int(yy - fs_ * 0.8))
    return _np(im)


def _weather_icon(d, cx, cy, r, kind, t):
    if kind in ("晴", "晴時多雲"):
        sx = cx - (r * 0.25 if kind != "晴" else 0)
        sy = cy - (r * 0.2 if kind != "晴" else 0)
        for k in range(12):
            a = k / 12 * 2 * math.pi + t * 0.6
            d.line([(sx + math.cos(a) * r * 0.62, sy + math.sin(a) * r * 0.62),
                    (sx + math.cos(a) * r * 0.85, sy + math.sin(a) * r * 0.85)], fill=(255, 190, 30, 255),
                   width=max(2, int(r * 0.08)))
        d.ellipse([sx - r * 0.48, sy - r * 0.48, sx + r * 0.48, sy + r * 0.48], fill=(255, 205, 40, 255))
    if kind in ("晴時多雲", "多雲", "雨"):
        col = (245, 247, 250, 255) if kind != "雨" else (190, 200, 215, 255)
        bx, by = cx + (r * 0.1 if kind == "晴時多雲" else 0), cy + (r * 0.15 if kind == "晴時多雲" else 0)
        for ox, oy, rr in ((-0.35, 0.1, 0.32), (0.0, -0.1, 0.42), (0.38, 0.12, 0.3)):
            d.ellipse([bx + (ox - rr) * r, by + (oy - rr) * r, bx + (ox + rr) * r, by + (oy + rr) * r], fill=col)
        d.rounded_rectangle([bx - r * 0.65, by + r * 0.05, bx + r * 0.66, by + r * 0.42], radius=r * 0.18, fill=col)
    if kind == "雨":
        for k in range(5):
            ph = (t * 1.6 + k * 0.37) % 1.0
            x0 = cx - r * 0.45 + k * r * 0.22
            y0 = cy + r * 0.5 + ph * r * 0.5
            d.line([(x0, y0), (x0 - r * 0.06, y0 + r * 0.18)], fill=(80, 150, 255, int(255 * (1 - ph))),
                   width=max(2, int(r * 0.07)))


# -------- 73 天氣預報
@_sc("天氣預報")
def _weather(x: Ctx):
    """電視氣象報告：每個地方一張照片當背景，大卡片寫地名、天氣圖示、溫度；下面一排是全部地方。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, "台北|東京|首爾|曼谷", 2)
    n = max(1, min(6, len(ps)))
    ps = ps[:n]
    i, q = _seg(x, n)
    kinds = ["晴", "晴時多雲", "多雲", "晴", "雨", "晴時多雲"]
    temps = []
    for k, nm in enumerate(ps):
        h = zlib.crc32(nm.encode("utf-8"))
        temps.append((kinds[h % len(kinds)], 16 + h % 15))
    z = 1.04 + 0.05 * q
    base = x.img(i, int(W * z), int(H * z))
    oy, ox = (base.shape[0] - H) // 2, (base.shape[1] - W) // 2
    frame = np.ascontiguousarray(base[oy:oy + H, ox:ox + W])
    if i > 0 and q < 0.1:
        prev = x.img(i - 1, W, H)
        a = _e(q / 0.1)
        frame = (frame.astype(np.float32) * a + prev.astype(np.float32) * (1 - a)).astype(np.uint8)
    im = _pil(frame)
    d = _dr(im)
    m = S * 0.045
    # 上方標題列
    hs = int(S * 0.05)
    d.rounded_rectangle([m, m, m + hs * 6.2, m + hs * 1.6], radius=hs * 0.35, fill=(20, 110, 200, 230))
    _text(im, (m + hs * 3.1, m + hs * 0.8), "旅遊氣象", hs, (255, 255, 255), "title", shadow=False)
    import datetime
    dt = datetime.date.today()
    _text(im, (W - m, m + hs * 0.8), f"{dt.month}/{dt.day}", hs, (255, 255, 255), "latin", anchor="rm")
    # 大卡片：從右邊滑進來
    kind, tc = temps[i]
    cw = int(min(W * 0.6, S * 0.9)) if W >= H else int(W * 0.84)
    chh = int(cw * 0.5)
    e = _back(min(1.0, (q * x.dur / n) / 0.45))
    cx = W / 2 + (1 - e) * W
    cy = H * (0.47 if W >= H else 0.44)
    card = Image.new("RGBA", (cw, chh), (0, 0, 0, 0))
    cd = ImageDraw.Draw(card, "RGBA")
    cd.rounded_rectangle([0, 0, cw - 1, chh - 1], radius=chh * 0.14, fill=(255, 255, 255, 225))
    cd.rounded_rectangle([0, 0, cw - 1, int(chh * 0.3)], radius=chh * 0.14, fill=(20, 110, 200, 240))
    cd.rectangle([0, int(chh * 0.16), cw - 1, int(chh * 0.3)], fill=(20, 110, 200, 240))
    nm = ps[i]
    _text(card, (cw / 2, chh * 0.15), nm, _fit(nm, "title", cw * 0.8, chh * 0.2), (255, 255, 255), "title", shadow=False)
    _weather_icon(cd, cw * 0.27, chh * 0.64, chh * 0.3, kind, x.lt)
    _text(card, (cw * 0.68, chh * 0.58), f"{tc}°", int(chh * 0.36), (230, 80, 40), "latin", shadow=False)
    _text(card, (cw * 0.68, chh * 0.85), kind, int(chh * 0.11), (60, 70, 90), "title", shadow=False)
    _drop(im, card, cx, cy, 0, 0.4)
    # 下方一排全部地方（現在這個亮起來）
    if n > 1:
        bw = min(W * 0.92, S * 0.32 * n)
        cell = bw / n
        by = H - m - cell * 0.62
        x0 = W / 2 - bw / 2
        for k in range(n):
            cur = k == i
            bx = x0 + k * cell
            d.rounded_rectangle([bx + cell * 0.04, by, bx + cell * 0.96, by + cell * 0.6], radius=cell * 0.08,
                                fill=(20, 110, 200, 235) if cur else (0, 0, 0, 140))
            fs = _fit(ps[k], "title", cell * 0.5, cell * 0.16)
            _text(im, (bx + cell * 0.5, by + cell * 0.14), ps[k], fs, (255, 255, 255), "title", shadow=False)
            _weather_icon(d, bx + cell * 0.32, by + cell * 0.38, cell * 0.12, temps[k][0], x.lt)
            _text(im, (bx + cell * 0.68, by + cell * 0.38), f"{temps[k][1]}°", int(cell * 0.14), (255, 255, 255),
                  "latin", shadow=False)
    return _np(im)


# ---------------------------------------------------------------- v3.13 節慶場景
SCENES.update({
    "聖誕卡片": (4, "Merry Christmas|聖誕快樂|願你平安喜樂|新的一年 一切美好",
              "雪花飄的夜裡，一張聖誕卡片打開：一邊是照片（一張張換），一邊是手寫祝福（字：英文標題|祝福一句一句）"),
    "紅包袋開封": (3, "恭喜發財|新年快樂|萬事如意|紅包拿來",
               "紅包袋滑進來、封口打開，照片像紅包一樣抽出來放大，金色祝福字＋金幣灑下，一張照片一個紅包"),
})
NAMES[:] = ["無"] + list(SCENES)


@lru_cache(maxsize=6)
def _night_bg(W, H, top, bot):
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    a, b = np.array(top, np.float32), np.array(bot, np.float32)
    g = a + (b - a) * y
    yy, xx = np.ogrid[0:H, 0:W]
    v = 1 - 0.35 * (((xx / W - 0.5) ** 2) * 2 + ((yy / H - 0.5) ** 2) * 2)
    return np.clip(np.broadcast_to(g, (H, W, 3)) * np.clip(v, 0, 1)[:, :, None], 0, 255).astype(np.uint8)


def _snowfall(d, W, H, t, seed, n=70, scale=1.0):
    rnd = random.Random(seed)
    S = min(W, H)
    for k in range(n):
        x0, sp, ph, r = rnd.random(), 0.05 + rnd.random() * 0.09, rnd.random(), S * (0.003 + rnd.random() * 0.007) * scale
        y = ((ph + t * sp) % 1.08 - 0.04) * H
        x = x0 * W + math.sin(t * 1.3 + k) * S * 0.02
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, int(140 + 110 * (r / (S * 0.01 * scale)) / 1.0) if r else 0))


def _xmas_tree(d, cx, top, h, t):
    """程式畫的聖誕樹：三層三角形、金星、會閃的彩球。"""
    w = h * 0.72
    for k, (y0, y1, ww) in enumerate(((0.12, 0.45, 0.5), (0.3, 0.7, 0.75), (0.5, 0.92, 1.0))):
        d.polygon([(cx, top + h * y0), (cx - w * ww / 2, top + h * y1), (cx + w * ww / 2, top + h * y1)],
                  fill=(30 + k * 8, 120 + k * 10, 60, 255))
    d.rectangle([cx - h * 0.05, top + h * 0.92, cx + h * 0.05, top + h], fill=(110, 70, 40, 255))
    sr = h * 0.09
    d.polygon(_star5(cx, top + h * 0.1, sr, sr * 0.42), fill=(255, 215, 80, 255))
    cols = [(230, 40, 50), (255, 210, 60), (80, 160, 255), (255, 255, 255)]
    for k, (fx_, fy_) in enumerate(((-0.08, 0.36), (0.1, 0.42), (-0.2, 0.6), (0.18, 0.64), (0.02, 0.56),
                                    (-0.3, 0.84), (0.28, 0.86), (-0.06, 0.8), (0.12, 0.76))):
        tw = 0.6 + 0.4 * math.sin(t * 4 + k * 1.9)
        r = h * 0.03
        c = cols[k % 4]
        d.ellipse([cx + fx_ * h - r, top + fy_ * h - r, cx + fx_ * h + r, top + fy_ * h + r],
                  fill=tuple(int(v * tw) for v in c) + (255,))


@lru_cache(maxsize=8)
def _xmas_cover(w, h, title):
    im = Image.new("RGBA", (w, h), (20, 90, 55, 255))
    d = _dr(im)
    b = max(2, int(min(w, h) * 0.04))
    d.rectangle([b, b, w - b - 1, h - b - 1], outline=(225, 185, 90, 255), width=max(2, b // 3))
    rnd = random.Random(7)
    for _ in range(26):
        x, y, r = rnd.random() * w, rnd.random() * h, min(w, h) * (0.004 + rnd.random() * 0.008)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 170))
    th = h * (0.5 if h > w * 0.9 else 0.55)
    _xmas_tree(d, w / 2, h * 0.12, th, 0.0)
    fs = _fit(title, ("script" if _latin(title) else "hand"), w * 0.82, h * 0.16)
    _text(im, (w / 2, h * 0.82), title, fs, (240, 200, 100), ("script" if _latin(title) else "hand"), shadow=False)
    return im


@lru_cache(maxsize=8)
def _cream_page(w, h, seed):
    pg = Image.fromarray(_paper(w, h, (250, 244, 230), seed, 4)).convert("RGBA")
    d = ImageDraw.Draw(pg, "RGBA")
    b = max(2, int(min(w, h) * 0.035))
    d.rectangle([b, b, w - b - 1, h - b - 1], outline=(200, 40, 50, 255), width=max(1, b // 4))
    # 角落冬青葉＋紅果
    for (cx, cy, sx, sy) in ((b * 2.2, b * 2.2, 1, 1), (w - b * 2.2, h - b * 2.2, -1, -1)):
        L = min(w, h) * 0.07
        for a in (0.2, 0.9):
            ex, ey = cx + sx * math.cos(a) * L, cy + sy * math.sin(a) * L
            d.polygon([(cx, cy), ((cx + ex) / 2 - sy * L * 0.18, (cy + ey) / 2 + sx * L * 0.18), (ex, ey),
                       ((cx + ex) / 2 + sy * L * 0.18, (cy + ey) / 2 - sx * L * 0.18)], fill=(40, 130, 70, 255))
        r = L * 0.16
        for k in range(3):
            ox, oy = cx + sx * (k - 1) * r * 1.4 + sx * r, cy + sy * ((k % 2) * r * 1.2) + sy * r
            d.ellipse([ox - r, oy - r, ox + r, oy + r], fill=(210, 30, 40, 255))
    return pg


# -------- 74 聖誕卡片
@_sc("聖誕卡片")
def _xmas_card(x: Ctx):
    """雪夜裡一張聖誕卡片打開：照片頁（照片一張張換）＋手寫祝福頁。直式是上下翻開。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, "Merry Christmas|聖誕快樂|願你平安喜樂|新的一年 一切美好", 2)
    land = W >= H
    bg = _night_bg(W, H, (14, 30, 60), (60, 15, 25)).copy()
    im = _pil(bg)
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov, "RGBA")
    # 背景散景光點
    rnd = random.Random(x.seed + 3)
    for k in range(10):
        bx, by, br = rnd.random() * W, rnd.random() * H, S * (0.03 + rnd.random() * 0.05)
        c = [(255, 200, 90), (230, 60, 60), (90, 200, 120)][k % 3]
        tw = 0.5 + 0.5 * math.sin(x.lt * 1.5 + k)
        d.ellipse([bx - br, by - br, bx + br, by + br], fill=c + (int(30 + 25 * tw),))
    # 卡片一頁大小
    if land:
        pw = int(min(W * 0.4, H * 0.86 * 0.8))
        ph = int(pw * 1.25)
    else:
        ph = int(min(H * 0.4, W * 0.86 * 0.8))
        pw = int(ph * 1.25)
    po = _e(min(1.0, max(0.0, (x.lt - 0.5) / 0.9)))          # 打開進度
    intro = _back(min(1.0, x.lt / 0.5), 1.3)
    cxm, cym = W / 2, H / 2 + (1 - intro) * H * 0.7
    # 書背位置：關起來時封面在正中間，打開後書背在正中間
    if land:
        sx, sy = cxm - pw / 2 * (1 - po), cym
    else:
        sx, sy = cxm, cym - ph / 2 * (1 - po)
    # 照片頁（左／上）與文字頁（右／下）
    photo_pg = _cream_page(pw, ph, 5).copy()
    n = max(1, min(6, len(x.media)))
    t_open = 1.4
    if x.lt < t_open:
        i, q = 0, 0.0
    else:
        span = max(0.1, (x.dur - t_open) / n)
        i = min(n - 1, int((x.lt - t_open) / span))
        q = (x.lt - t_open - i * span) / span
    m_ = int(min(pw, ph) * 0.09)
    iw, ih = pw - m_ * 2, ph - m_ * 2 - int(ph * 0.08)
    pic = x.img(i, iw, ih)
    if i > 0 and q < 0.15:
        a = _e(q / 0.15)
        pic = (pic.astype(np.float32) * a + x.img(i - 1, iw, ih).astype(np.float32) * (1 - a)).astype(np.uint8)
    photo_pg.paste(Image.fromarray(pic), (m_, m_))
    pd = ImageDraw.Draw(photo_pg, "RGBA")
    pd.rectangle([m_ - 3, m_ - 3, m_ + iw + 2, m_ + ih + 2], outline=(215, 175, 80, 255), width=3)
    _text(photo_pg, (pw / 2, m_ + ih + (ph - m_ - ih) / 2), str(i + 1) + " / " + str(n), int(ph * 0.04),
          (170, 50, 50), "latin", shadow=False)
    text_pg = _cream_page(pw, ph, 9).copy()
    head = ps[0]
    hs = _fit(head, ("script" if _latin(head) else "hand"), pw * 0.8, ph * 0.13)
    _text(text_pg, (pw / 2, ph * 0.2), head, hs, (190, 30, 40), ("script" if _latin(head) else "hand"), shadow=False)
    lines = ps[1:] or ["聖誕快樂"]
    t_w = t_open - 0.2
    per = min(1.3, max(0.5, (x.dur - t_w) / max(1, len(lines)) * 0.7))
    ls = min(int(ph * 0.085), min(_fit(L, "hand", pw * 0.8, ph * 0.08) for L in lines))
    for k, L in enumerate(lines):
        p = (x.lt - t_w - k * per) / max(0.3, per * 0.8)
        if p <= 0:
            break
        cut = max(1, int(round(len(L) * min(1.0, p))))
        yk = ph * 0.38 + k * ls * 1.55
        if yk > ph * 0.86:
            break
        _text(text_pg, (pw / 2, yk), L[:cut], ls, (60, 40, 30), "hand", shadow=False)
    # 小聖誕樹在文字頁底部
    _xmas_tree(ImageDraw.Draw(text_pg, "RGBA"), pw / 2, ph * 0.76 if len(lines) < 3 else ph * 0.8, ph * 0.16, x.lt)
    cover = _xmas_cover(pw, ph, head)

    def put(pg, cx, cy, sc_, shade=0.0):
        """把一頁（RGBA）以 cx,cy 為中心貼上；sc_ 是翻頁方向上的縮放（0~1）。"""
        if sc_ <= 0.01:
            return
        if land:
            pg2 = pg.resize((max(1, int(pw * sc_)), ph), Image.BILINEAR)
        else:
            pg2 = pg.resize((pw, max(1, int(ph * sc_))), Image.BILINEAR)
        if shade > 0:
            dk = Image.new("RGBA", pg2.size, (0, 0, 0, int(160 * shade)))
            pg2 = Image.alpha_composite(pg2, dk)
        _ac(im, pg2, int(cx - pg2.width / 2), int(cy - pg2.height / 2))

    # 陰影（只在看得到的頁面下面）
    c0 = math.cos(math.pi * po)
    ext = max(0.0, -c0)
    sh_w = pw * (1 + ext) if land else pw
    sh_h = ph if land else ph * (1 + ext)
    shx = sx - (pw * ext if land else pw / 2) + S * 0.012
    shy = sy - (ph / 2 if land else ph * ext) + S * 0.02
    d.rounded_rectangle([shx, shy, shx + sh_w, shy + sh_h], radius=S * 0.01, fill=(0, 0, 0, 90))
    im.alpha_composite(ov)
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov, "RGBA")
    # 文字頁（固定在右／下）
    if land:
        put(text_pg, sx + pw / 2, sy, 1.0)
    else:
        put(text_pg, sx, sy + ph / 2, 1.0)
    # 封面翻開：前半段是封面越來越窄（往書背收），後半段是照片頁從書背展開
    c_ = math.cos(math.pi * po)
    if c_ > 0:
        if land:
            put(cover, sx + pw * c_ / 2, sy, c_, (1 - c_) * 0.5)
        else:
            put(cover, sx, sy + ph * c_ / 2, c_, (1 - c_) * 0.5)
    else:
        a_ = -c_
        if land:
            put(photo_pg, sx - pw * a_ / 2, sy, a_, (1 - a_) * 0.4)
        else:
            put(photo_pg, sx, sy - ph * a_ / 2, a_, (1 - a_) * 0.4)
    if po > 0.02:
        # 書背的摺線
        if land:
            d.line([sx, sy - ph / 2, sx, sy + ph / 2], fill=(150, 120, 90, 160), width=2)
        else:
            d.line([sx - pw / 2, sy, sx + pw / 2, sy], fill=(150, 120, 90, 160), width=2)
        im.alpha_composite(ov)
        ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov, "RGBA")
    _snowfall(d, W, H, x.lt, x.seed, 80)
    # 打開瞬間金色亮粉
    if 0.4 < po < 1.0 or (x.lt - 0.5) < 1.6:
        g = max(0.0, 1 - abs(x.lt - 1.2) / 0.8)
        for k in range(24):
            a = k / 24 * 2 * math.pi + x.seed
            rr = S * (0.1 + 0.35 * (x.lt - 0.6)) * (0.6 + 0.4 * ((k * 37) % 10) / 10)
            px, py = W / 2 + math.cos(a) * rr, H / 2 + math.sin(a) * rr
            r = S * 0.008
            if g > 0:
                d.polygon(_star5(px, py, r * 1.6, r * 0.6), fill=(255, 220, 120, int(230 * g)))
    im.alpha_composite(ov)
    return _np(im)


@lru_cache(maxsize=4)
def _red_bg(W, H):
    bg = _night_bg(W, H, (150, 15, 20), (90, 5, 10)).astype(np.float32)
    # 淡淡的金色回紋
    im = Image.new("L", (W, H), 0)
    d = _dr(im)
    S = min(W, H)
    st = max(16, int(S * 0.09))
    for yy in range(0, H + st, st):
        for xx in range((yy // st % 2) * st // 2, W + st, st):
            r = st * 0.28
            d.ellipse([xx - r, yy - r, xx + r, yy + r], outline=60, width=max(1, st // 24))
            d.ellipse([xx - r * 0.45, yy - r * 0.45, xx + r * 0.45, yy + r * 0.45], outline=45, width=max(1, st // 30))
    m = np.asarray(im, np.float32)[:, :, None] / 255.0
    out = bg * (1 - m) + np.array([240, 190, 90], np.float32) * m
    return np.clip(out, 0, 255).astype(np.uint8)


@lru_cache(maxsize=6)
def _envelope(ew, eh, label):
    """紅包袋：回傳 (後片, 前面口袋, 封口正面, 封口背面)。"""
    gold = (238, 196, 92, 255)
    back = Image.new("RGBA", (ew, eh), (150, 18, 26, 255))
    front = Image.new("RGBA", (ew, eh), (0, 0, 0, 0))
    fd = ImageDraw.Draw(front, "RGBA")
    rr = max(2, int(ew * 0.05))
    fd.rounded_rectangle([0, 0, ew - 1, eh - 1], radius=rr, fill=(205, 28, 36, 255))
    # 微微漸層
    g = Image.linear_gradient("L").resize((ew, eh)).point(lambda v: int(v * 0.25))
    dk = Image.new("RGBA", (ew, eh), (60, 0, 0, 0))
    dk.putalpha(Image.composite(g, Image.new("L", (ew, eh), 0), front.split()[3]))
    front = Image.alpha_composite(front, dk)
    fd = ImageDraw.Draw(front, "RGBA")
    b = int(ew * 0.06)
    fd.rounded_rectangle([b, b, ew - b - 1, eh - b - 1], radius=rr, outline=gold, width=max(2, ew // 90))
    cr = ew * 0.24
    ccx, ccy = ew / 2, eh * 0.52
    fd.ellipse([ccx - cr, ccy - cr, ccx + cr, ccy + cr], fill=(240, 200, 100, 255))
    fd.ellipse([ccx - cr * 0.86, ccy - cr * 0.86, ccx + cr * 0.86, ccy + cr * 0.86], outline=(190, 30, 36, 255),
               width=max(2, ew // 120))
    _text(front, (ccx, ccy), "福", int(cr * 1.25), (200, 25, 30), "title", shadow=False)
    lab = label[:4]
    _text(front, (ew / 2, eh * 0.84), lab, _fit(lab, "title", ew * 0.66, eh * 0.08), gold[:3], "title", shadow=False)
    fh = int(eh * 0.34)
    flap_f = Image.new("RGBA", (ew, fh), (0, 0, 0, 0))
    ImageDraw.Draw(flap_f, "RGBA").polygon([(0, 0), (ew - 1, 0), (ew / 2, fh - 1)], fill=(185, 22, 30, 255),
                                           outline=gold, width=max(2, ew // 120))
    flap_b = Image.new("RGBA", (ew, fh), (0, 0, 0, 0))
    ImageDraw.Draw(flap_b, "RGBA").polygon([(0, fh - 1), (ew - 1, fh - 1), (ew / 2, 0)], fill=(165, 20, 28, 255),
                                           outline=gold, width=max(2, ew // 120))
    return back, front, flap_f, flap_b


def _coins(d, W, H, t, seed, n=22, a=1.0):
    rnd = random.Random(seed)
    S = min(W, H)
    for k in range(n):
        x0, sp, ph = rnd.random(), 0.25 + rnd.random() * 0.3, rnd.random()
        y = ((ph + t * sp) % 1.15 - 0.1) * H
        x = x0 * W + math.sin(t * 2 + k) * S * 0.015
        r = S * (0.012 + rnd.random() * 0.01)
        sq = abs(math.cos(t * 4 + k))
        rx = max(1.0, r * sq)
        d.ellipse([x - rx, y - r, x + rx, y + r], fill=(245, 200, 80, int(235 * a)), outline=(190, 140, 40, int(255 * a)))
        if rx > r * 0.5:
            d.rectangle([x - rx * 0.25, y - r * 0.25, x + rx * 0.25, y + r * 0.25], outline=(190, 140, 40, int(255 * a)))


# -------- 75 紅包袋開封
@_sc("紅包袋開封")
def _red_envelope(x: Ctx):
    """一張照片一個紅包：紅包袋滑進來、封口打開、照片抽出來放大，金色祝福字、金幣灑下。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, "恭喜發財|新年快樂|萬事如意|紅包拿來", 1)
    n = max(1, min(5, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg                                         # 這個紅包走了幾秒
    im = _pil(_red_bg(W, H).copy())
    d = _dr(im)
    ew = int(S * 0.42)
    eh = int(ew * 1.45)
    back, front, flap_f, flap_b = _envelope(ew, eh, ps[0])
    # 時間點（秒，短的段落按比例縮）
    k_ = min(1.0, seg / 2.6)
    t_in, t_flap, t_up, t_big = 0.35 * k_, 0.75 * k_, 1.25 * k_, 1.75 * k_
    p_in = _back(min(1.0, lt / max(0.05, t_in)), 1.2)
    p_flap = _e((lt - t_in) / max(0.05, t_flap - t_in))
    p_up = _e((lt - t_flap) / max(0.05, t_up - t_flap))
    p_big = _e((lt - t_up) / max(0.05, t_big - t_up))
    # 上一張照片飛走
    if i > 0 and lt < t_in + 0.1:
        pw0, ph0 = int(min(W * 0.82, H * 0.7 * 4 / 3)), int(min(W * 0.82, H * 0.7 * 4 / 3) * 0.75)
        if not (W >= H):
            pw0, ph0 = int(W * 0.84), int(W * 0.84 * 1.25)
        a = 1 - _e(lt / max(0.05, t_in + 0.1))
        card = _card_img(x.img(i - 1, pw0, ph0), max(4, int(S * 0.012)), color=(250, 230, 170))
        _drop(im, card, W / 2 + (1 - a) * W * 0.8, H * 0.46 - (1 - a) * H * 0.2, -(1 - a) * 25, 0.4)
    ecx = W / 2
    ecy = H * (0.6 if W >= H else 0.58) + (1 - p_in) * H * 0.9 + p_big * H * 0.8
    ex0, ey0 = int(ecx - ew / 2), int(ecy - eh / 2)
    # 照片卡大小：先是紅包裡的小卡，最後放大
    cw_s = int(ew * 0.82)
    ch_s = int(cw_s * 0.75)
    if W >= H:
        cw_b = int(min(W * 0.62, H * 0.7 * 4 / 3))
        ch_b = int(cw_b * 0.75)
    else:
        cw_b = int(W * 0.84)
        ch_b = int(cw_b * 1.25)
    cw = int(cw_s + (cw_b - cw_s) * p_big)
    ch = int(ch_s + (ch_b - ch_s) * p_big)
    rise = p_up * (ch_s * 0.95 + eh * 0.1)
    ccx = ecx + (W / 2 - ecx) * p_big
    big_cy = H * (0.44 if W >= H else 0.42)
    ccy0 = ey0 + ch_s / 2 + eh * 0.06 - rise
    ccy = ccy0 + (big_cy - ccy0) * p_big
    # 後片
    if p_big < 1:
        _ac(im, back, ex0, ey0)
        # 封口背面（打開後在上面）
        if p_flap > 0.5:
            fs_ = (p_flap - 0.5) * 2
            fb = flap_b.resize((ew, max(1, int(flap_b.height * fs_))), Image.BILINEAR)
            _ac(im, fb, ex0, ey0 - fb.height)
    # 照片卡
    border = max(4, int(S * 0.012))
    pic = x.img(i, max(4, cw - border * 2), max(4, ch - border * 2))
    card = _card_img(pic, border, color=(250, 230, 170))
    ang = (1 - p_big) * 0 + math.sin(lt * 2) * 1.2 * p_big
    if p_big < 0.02:
        # 還在紅包裡：只畫露出紅包上緣的部分
        vis = int(ey0 - (ccy - card.height / 2))
        if vis > 0:
            part = card.crop((0, 0, card.width, min(card.height, vis)))
            _ac(im, part, int(ccx - card.width / 2), int(ccy - card.height / 2))
    else:
        _drop(im, card, ccx, ccy, ang, 0.45 * p_big)
    # 前面口袋＋封口
    if p_big < 1:
        fa = 1 - p_big
        fr = front if fa >= 0.99 else _fade(front, fa)
        _ac(im, fr, ex0, ey0)
        if p_flap <= 0.5:
            fs_ = 1 - p_flap * 2
            ff = flap_f.resize((ew, max(1, int(flap_f.height * fs_))), Image.BILINEAR)
            _ac(im, ff if fa >= 0.99 else _fade(ff, fa), ex0, ey0)
    # 金幣與金字
    if lt > t_up:
        ca = min(1.0, (lt - t_up) / 0.4)
        _coins(d, W, H, lt - t_up, x.seed + i, 22, ca)
    if lt > t_big - 0.15:
        a = _out((lt - t_big + 0.15) / 0.45)
        line = ps[i % len(ps)]
        fs = _fit(line, "title", W * 0.84, S * 0.13)
        ty = big_cy + ch_b / 2 + (H - (big_cy + ch_b / 2)) * 0.48
        ty = min(ty, H - fs * 0.8)
        _text(im, (W / 2, ty + (1 - a) * S * 0.04), line, int(fs * (0.8 + 0.2 * _back(a, 2.0))), (255, 222, 110),
              "title", stroke=max(2, fs // 12), stroke_fill=(140, 10, 15), alpha=int(255 * a))
    return _np(im)


def _fade(img, a):
    r = img.copy()
    al = r.split()[3].point(lambda v: int(v * max(0.0, min(1.0, a))))
    r.putalpha(al)
    return r


SCENES.update({
    "新春春聯": (4, "天增歲月人增壽|春滿乾坤福滿門|萬事如意",
             "紅色春聯從上往下展開、金字一個一個亮起來，上面橫批，中間照片一張張換（字：上聯|下聯|橫批）"),
})
NAMES[:] = ["無"] + list(SCENES)


@lru_cache(maxsize=8)
def _scroll_img(w, h, text, vertical):
    """一條春聯（紅紙、金邊、灑金點、金色大字），回傳 RGBA 和每個字的中心位置。"""
    im = Image.new("RGBA", (w, h), (198, 22, 30, 255))
    d = ImageDraw.Draw(im, "RGBA")
    rnd = random.Random(len(text) * 31 + w)
    for _ in range(int(w * h / 900) + 10):
        x, y, r = rnd.random() * w, rnd.random() * h, max(1.0, min(w, h) * 0.012 * rnd.random())
        d.ellipse([x - r, y - r, x + r, y + r], fill=(235, 180, 80, 255))
    b = max(2, int(min(w, h) * 0.06))
    d.rectangle([b, b, w - b - 1, h - b - 1], outline=(235, 190, 90, 255), width=max(1, b // 3))
    n = max(1, len(text))
    pos = []
    if vertical:
        step = (h - b * 4) / n
        for k in range(n):
            pos.append((w / 2, b * 2 + step * (k + 0.5)))
        fs = int(min(w * 0.72, step * 0.86))
    else:
        step = (w - b * 4) / n
        for k in range(n):
            pos.append((b * 2 + step * (k + 0.5), h / 2))
        fs = int(min(h * 0.72, step * 0.86))
    return im, tuple(pos), fs


# -------- 76 新春春聯
@_sc("新春春聯")
def _couplets(x: Ctx):
    """過年春聯：左右兩條紅紙從上往下展開，金字一個一個亮；上面橫批；中間照片一張張換。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, "天增歲月人增壽|春滿乾坤福滿門|萬事如意", 3)
    up, down, top = ps[0][:9], ps[1][:9], ps[2][:6]
    im = _pil(_red_bg(W, H).copy())
    land = W >= H
    # 版面：春聯寬度、高度
    sw = int(S * (0.13 if land else 0.135))
    tb_h = int(S * 0.14)
    tb_w = int(min(W * 0.5, tb_h * 0.9 * max(4, len(top)) + tb_h * 0.6))
    m = int(S * 0.04)
    top_y = m + tb_h + int(S * 0.04)
    sh = int(H - top_y - m * 1.5)
    gap = int(S * (0.05 if land else 0.025))
    # 春聯放在照片兩邊（橫式靠近照片，不要黏在螢幕邊）
    if land:
        pw = int(min(W - (sw + gap) * 2 - m * 4, sh * 4 / 3))
        ph = int(min(sh * 0.92, pw * 0.75))
    else:
        pw = int(W - (sw + gap) * 2 - m * 2)
        ph = int(min(sh * 0.9, pw * 1.55))
    lx = W / 2 - pw / 2 - gap - sw
    rx = W / 2 + pw / 2 + gap
    # 展開進度
    pu = _e(min(1.0, max(0.0, (x.lt - 0.1) / 0.9)))
    pt = _e(min(1.0, max(0.0, (x.lt - 0.6) / 0.6)))
    # 中間照片
    n = max(1, min(6, len(x.media)))
    t0 = 0.8
    if x.lt < t0:
        i, q = 0, 0.0
    else:
        span = max(0.1, (x.dur - t0) / n)
        i = min(n - 1, int((x.lt - t0) / span))
        q = (x.lt - t0 - i * span) / span
    pa = _e(min(1.0, max(0.0, (x.lt - 0.5) / 0.6)))
    if pa > 0:
        z = 1.0 + 0.05 * q
        bw_ = max(4, int(S * 0.012))
        pic = x.img(i, int((pw - bw_ * 2) * z), int((ph - bw_ * 2) * z))
        oy, ox = (pic.shape[0] - (ph - bw_ * 2)) // 2, (pic.shape[1] - (pw - bw_ * 2)) // 2
        pic = np.ascontiguousarray(pic[oy:oy + ph - bw_ * 2, ox:ox + pw - bw_ * 2])
        if i > 0 and q < 0.12:
            prev = x.img(i - 1, pw - bw_ * 2, ph - bw_ * 2)
            a = _e(q / 0.12)
            pic = (pic.astype(np.float32) * a + prev.astype(np.float32) * (1 - a)).astype(np.uint8)
        card = _card_img(pic, bw_, color=(238, 196, 92))
        if pa < 1:
            card = _fade(card, pa)
        cy = top_y + sh / 2 + (1 - pa) * S * 0.04
        _drop(im, card, W / 2, cy, 0, 0.5 * pa)
    # 左右春聯（右邊上聯、左邊下聯：傳統由右往左讀）
    for k, (sx, txt) in enumerate(((rx, up), (lx, down))):
        img, pos, fs = _scroll_img(sw, sh, txt, True)
        vis = max(1, int(sh * pu))
        part = img.crop((0, 0, sw, vis)).copy()
        _drop(im, part, sx + sw / 2, top_y + vis / 2, 0, 0.45)
        # 下面的捲軸桿
        dr = _dr(im)
        ry = top_y + vis
        dr.rounded_rectangle([sx - sw * 0.12, ry - sw * 0.07, sx + sw * 1.12, ry + sw * 0.07], radius=sw * 0.07,
                             fill=(120, 70, 30, 255))
        # 金字一個一個亮（展開到才出現）
        for j, ch in enumerate(txt):
            cx_, cy_ = pos[j]
            ta = (x.lt - 0.5 - k * 0.15 - j * 0.12) / 0.3
            if cy_ + fs / 2 > vis or ta <= 0:
                continue
            a = min(1.0, ta)
            glow = max(0.0, 1 - abs(ta - 0.8) / 0.8)
            _text(im, (sx + cx_, top_y + cy_), ch, int(fs * (1 + 0.15 * glow)), (255, 222 + int(30 * glow), 120),
                  "serif", stroke=max(1, fs // 22), stroke_fill=(120, 60, 10), alpha=int(255 * a), shadow=False)
    # 橫批：從中間往兩邊展開
    if pt > 0:
        img, pos, fs = _scroll_img(tb_w, tb_h, top, False)
        vw = max(2, int(tb_w * pt))
        x0 = (tb_w - vw) // 2
        part = img.crop((x0, 0, x0 + vw, tb_h))
        _drop(im, part, W / 2, m + tb_h / 2, 0, 0.45)
        for j, ch in enumerate(top):
            cx_, cy_ = pos[j]
            ta = (x.lt - 1.0 - j * 0.12) / 0.3
            if abs(cx_ - tb_w / 2) > vw / 2 - fs * 0.3 or ta <= 0:
                continue
            _text(im, (W / 2 - tb_w / 2 + cx_, m + cy_), ch, fs, (255, 225, 120), "serif",
                  stroke=max(1, fs // 22), stroke_fill=(120, 60, 10), alpha=int(255 * min(1.0, ta)), shadow=False)
    # 金粉閃閃
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov, "RGBA")
    rnd = random.Random(x.seed + 11)
    for k in range(18):
        px, py = rnd.random() * W, rnd.random() * H
        tw = max(0.0, math.sin(x.lt * 3 + k * 1.3))
        r = S * 0.01 * tw
        if r > 0.5:
            d.polygon(_star5(px, py, r * 1.6, r * 0.5), fill=(255, 230, 150, int(220 * tw)))
    im.alpha_composite(ov)
    return _np(im)


SCENES.update({
    "禮物開箱": (3, "送給你|生日快樂|聖誕快樂|謝謝你",
             "包著緞帶的禮物盒抖一抖、蓋子彈開，照片從盒子裡升起來放大，彩紙噴出來（一張照片一個禮物，字：一個禮物一句）"),
})
NAMES[:] = ["無"] + list(SCENES)

_GIFT_COLS = [((60, 150, 220), (255, 215, 90)), ((220, 50, 70), (255, 235, 150)), ((40, 160, 100), (240, 60, 60)),
              ((160, 90, 210), (255, 220, 120))]


@lru_cache(maxsize=12)
def _gift_parts(bw, bh, k):
    """禮物盒：回傳 (盒身, 蓋子)。"""
    col, rib = _GIFT_COLS[k % len(_GIFT_COLS)]
    body = Image.new("RGBA", (bw, bh), col + (255,))
    d = ImageDraw.Draw(body, "RGBA")
    # 直條紋
    for j in range(0, bw, max(4, bw // 8)):
        d.rectangle([j, 0, j + max(2, bw // 16), bh], fill=tuple(min(255, v + 25) for v in col) + (255,))
    rw = max(4, int(bw * 0.14))
    d.rectangle([bw / 2 - rw / 2, 0, bw / 2 + rw / 2, bh], fill=rib + (255,))
    g = Image.linear_gradient("L").resize((bw, bh)).point(lambda v: int(v * 0.3))
    dk = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    dk.putalpha(g)
    body = Image.alpha_composite(body, dk)
    lw, lh = int(bw * 1.1), int(bh * 0.28)
    lid = Image.new("RGBA", (lw, lh + int(bh * 0.3)), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lid, "RGBA")
    top = int(bh * 0.3)
    ld.rectangle([0, top, lw - 1, top + lh - 1], fill=tuple(int(v * 0.9) for v in col) + (255,))
    ld.rectangle([lw / 2 - rw / 2, top, lw / 2 + rw / 2, top + lh], fill=rib + (255,))
    # 蝴蝶結
    bx, by, r = lw / 2, top, bh * 0.16
    ow = tuple(int(v * 0.8) for v in rib) + (255,)
    for s_ in (-1, 1):
        x0_, x1_ = (bx - r * 2.0, bx + r * 0.1) if s_ < 0 else (bx - r * 0.1, bx + r * 2.0)
        ld.ellipse([x0_, by - r * 1.25, x1_, by + r * 0.05], fill=rib + (255,), outline=ow, width=max(1, int(r * 0.14)))
    for s_ in (-1, 1):                                   # 兩條垂下來的緞帶尾巴
        ld.polygon([(bx, by), (bx + s_ * r * 0.9, by + r * 0.95), (bx + s_ * r * 0.5, by + r * 1.0)], fill=ow)
    ld.ellipse([bx - r * 0.42, by - r * 0.8, bx + r * 0.42, by + r * 0.05], fill=tuple(int(v * 0.92) for v in rib) + (255,),
               outline=ow, width=max(1, int(r * 0.12)))
    return body, lid


def _confetti(d, W, H, t, seed, ox, oy, a=1.0, n=46):
    """從 (ox, oy) 往上噴出來再落下的彩紙。"""
    rnd = random.Random(seed)
    S = min(W, H)
    cols = [(255, 90, 90), (255, 210, 60), (80, 190, 255), (120, 220, 120), (230, 120, 255), (255, 255, 255)]
    for k in range(n):
        ang = math.radians(-90 + (rnd.random() - 0.5) * 120)
        v = S * (1.0 + rnd.random() * 0.9)
        px = ox + math.cos(ang) * v * t * 0.7
        py = oy + math.sin(ang) * v * t + S * 1.6 * t * t
        if py > H + 10:
            continue
        r = S * (0.011 + rnd.random() * 0.012)
        rot = t * 8 + k
        c = cols[k % len(cols)]
        dx, dy = math.cos(rot) * r, math.sin(rot) * r * 0.5
        d.polygon([(px - dx, py - dy - r * 0.4), (px + dx, py + dy - r * 0.4), (px + dx, py + dy + r * 0.4),
                   (px - dx, py - dy + r * 0.4)], fill=c + (int(240 * a),))


# -------- 77 禮物開箱
@_sc("禮物開箱")
def _gift(x: Ctx):
    """一張照片一個禮物：盒子掉下來彈一下、抖一抖、蓋子彈飛，照片升起來放大，彩紙噴出來。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, "送給你|生日快樂|聖誕快樂|謝謝你", 1)
    n = max(1, min(5, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    land = W >= H
    bg = _night_bg(W, H, (255, 236, 214), (250, 200, 200)) if i % 2 == 0 else _night_bg(W, H, (220, 236, 255), (200, 210, 250))
    im = _pil(bg.copy())
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov, "RGBA")
    # 背景淡淡的圓點
    rnd = random.Random(x.seed + i)
    for k in range(16):
        bx, by, br = rnd.random() * W, rnd.random() * H, S * (0.02 + rnd.random() * 0.05)
        d.ellipse([bx - br, by - br, bx + br, by + br], fill=(255, 255, 255, 90))
    im.alpha_composite(ov)
    k_ = min(1.0, seg / 2.6)
    t_drop, t_shake, t_pop, t_big = 0.35 * k_, 0.8 * k_, 1.0 * k_, 1.6 * k_
    bw = int(S * 0.42)
    bh = int(bw * 0.78)
    body, lid = _gift_parts(bw, bh, i)
    gx = W / 2
    floor = H * (0.78 if land else 0.72)
    pd = _out(min(1.0, lt / max(0.05, t_drop)))
    bounce = abs(math.sin(min(1.0, max(0.0, (lt - t_drop) / 0.25)) * math.pi)) * S * 0.04 if lt > t_drop else 0
    gy = floor - bh - (1 - pd) * H - bounce
    shake = math.sin(lt * 50) * S * 0.008 if t_drop + 0.25 < lt < t_pop else 0
    p_pop = _e((lt - t_pop) / 0.35)
    p_big = _e((lt - t_pop - 0.12) / max(0.1, t_big - t_pop))
    # 照片：從盒子裡升起來 → 放大到中間
    if lt > t_pop:
        if land:
            cw_b = int(min(W * 0.58, H * 0.66 * 4 / 3))
            ch_b = int(cw_b * 0.75)
        else:
            cw_b = int(W * 0.8)
            ch_b = int(cw_b * 1.2)
        cw_s = int(bw * 0.7)
        ch_s = int(cw_s * ch_b / cw_b)
        cw = int(cw_s + (cw_b - cw_s) * p_big)
        ch = int(ch_s + (ch_b - ch_s) * p_big)
        big_cy = H * (0.42 if land else 0.4)
        cy0 = gy + bh - ch_s * 0.52 - ch_s * 0.9 * min(1.0, p_pop * 1.5)
        cy = cy0 + (big_cy - cy0) * p_big
        bd = max(4, int(S * 0.012))
        card = _card_img(x.img(i, max(4, cw - bd * 2), max(4, ch - bd * 2)), bd)
        ang = (1 - p_big) * 4 * math.sin(lt * 6) + p_big * math.sin(lt * 2) * 1.2
        # 盒身在照片前面（還沒放大完時）
        if p_big < 0.6:
            _drop(im, card, gx, cy, ang, 0.35)
            a = 1 - p_big / 0.6
            _ac(im, body if a >= 0.99 else _fade(body, a), int(gx - bw / 2 + shake), int(gy + p_big * H * 0.9))
        else:
            _drop(im, card, gx, cy, ang, 0.4)
        # 蓋子彈飛（往右上轉著飛出去）
        if p_pop < 1:
            lr = lid.rotate(-p_pop * 50, expand=True, resample=Image.BILINEAR)
            lx_ = gx + p_pop * W * 0.45 - lr.width / 2
            ly_ = gy - lid.height * 0.75 - p_pop * H * 0.5 - lr.height / 2 + lid.height / 2
            _ac(im, lr, int(lx_), int(ly_))
        ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
        _confetti(ImageDraw.Draw(ov, "RGBA"), W, H, lt - t_pop, x.seed + i * 7, gx, gy, max(0.0, 1 - (lt - t_pop) / 2.2))
        im.alpha_composite(ov)
        if lt > t_big - 0.1:
            a = _out((lt - t_big + 0.1) / 0.4)
            line = ps[i % len(ps)]
            fs = _fit(line, _k(line, "round"), W * 0.8, S * 0.12)
            ty = min(H - fs * 0.8, big_cy + ch_b / 2 + (H - big_cy - ch_b / 2) * 0.5)
            _text(im, (W / 2, ty + (1 - a) * S * 0.04), line, int(fs * (0.85 + 0.15 * _back(a, 2.0))), (255, 90, 120),
                  _k(line, "round"), stroke=max(2, fs // 10), stroke_fill=(255, 255, 255), alpha=int(255 * a))
    else:
        # 盒子掉下來、抖一抖
        sh_a = pd
        ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ImageDraw.Draw(ov, "RGBA").ellipse([gx - bw * 0.6, floor - S * 0.02, gx + bw * 0.6, floor + S * 0.025],
                                           fill=(0, 0, 0, int(60 * sh_a)))
        im.alpha_composite(ov)
        _ac(im, body, int(gx - bw / 2 + shake), int(gy))
        _ac(im, lid, int(gx - lid.width / 2 + shake), int(gy - lid.height + bh * 0.06 - (abs(shake) * 1.5)))
    return _np(im)


SCENES.update({
    "天燈祈福": (4, "平安喜樂|身體健康|心想事成|闔家幸福",
             "夜空裡一盞一盞天燈帶著照片和願望慢慢升上去，遠處滿天天燈、山的剪影（一張照片一盞燈，字：一盞燈一個願望）"),
    "元宵燈會": (4, "元宵節快樂|團團圓圓|花好月圓|燈火闌珊",
             "滿月夜，上面一串紅燈籠搖晃，中間大紅燈籠的圓窗裡放照片，燈籠轉一圈換下一張，下面垂著紅紙金字（字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


@lru_cache(maxsize=16)
def _glow_sprite(r, col):
    """柔和圓形光暈（RGBA），中間亮、往外淡。"""
    r = max(2, int(r))
    yy, xx = np.ogrid[-r:r + 1, -r:r + 1]
    d = np.sqrt(xx * xx + yy * yy) / r
    a = np.clip(1 - d, 0, 1) ** 2.2
    out = np.zeros((2 * r + 1, 2 * r + 1, 4), np.uint8)
    out[..., :3] = col
    out[..., 3] = (a * 255).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


@lru_cache(maxsize=4)
def _lantern_sky(W, H):
    """平溪夜空：深藍到橘紅的天、星星、兩層山的剪影。"""
    bg = _night_bg(W, H, (14, 18, 48), (120, 58, 52)).astype(np.float32)
    im = Image.fromarray(bg.astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    rnd = random.Random(W * 7 + H)
    S = min(W, H)
    for _ in range(int(W * H / 6000) + 20):
        sx, sy = rnd.random() * W, rnd.random() * H * 0.6
        r = S * 0.0022 * (0.5 + rnd.random())
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 255, 240, int(90 + 120 * rnd.random())))
    for layer, (col, base, amp) in enumerate((((40, 30, 52), 0.80, 0.07), ((18, 14, 26), 0.88, 0.05))):
        pts = [(0, H)]
        ph = rnd.random() * 6
        for k in range(41):
            px = W * k / 40
            py = H * base - H * amp * (0.6 * math.sin(k * 0.45 + ph) + 0.4 * math.sin(k * 1.3 + ph * 2))
            pts.append((px, py))
        pts.append((W, H))
        d.polygon(pts, fill=col + (255,))
    # 山谷裡的小燈火
    for _ in range(26):
        sx, sy = rnd.random() * W, H * (0.9 + rnd.random() * 0.09)
        r = S * 0.004
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 200, 120, 200))
    return im


def _small_lantern(d, cx, cy, s, a=1.0):
    """遠方的小天燈（梯形＋亮亮的底）。"""
    tw, bw, h = s, s * 0.8, s * 1.15
    d.polygon([(cx - tw / 2, cy - h / 2), (cx + tw / 2, cy - h / 2), (cx + bw / 2, cy + h / 2), (cx - bw / 2, cy + h / 2)],
              fill=(255, 168, 70, int(230 * a)))
    d.polygon([(cx - bw * 0.42, cy), (cx + bw * 0.42, cy), (cx + bw / 2, cy + h / 2), (cx - bw / 2, cy + h / 2)],
              fill=(255, 225, 140, int(230 * a)))


def _sky_lantern_img(lw, lh, pic, wish):
    """一盞大天燈：上寬下窄的紙燈、裡面的火讓紙發亮、正面印照片、紅字寫願望。"""
    pad = int(lw * 0.1)
    im = Image.new("RGBA", (lw + pad * 2, lh + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im, "RGBA")
    bw = lw * 0.8
    x0 = pad
    top, bot = pad, pad + lh
    cx = pad + lw / 2
    poly = [(x0 + lw * 0.04, top), (x0 + lw * 0.96, top), (x0 + lw, top + lh * 0.06),
            (cx + bw / 2, bot), (cx - bw / 2, bot), (x0, top + lh * 0.06)]
    # 紙：上面暗黃、下面被火照得很亮
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    g = np.linspace(0, 1, im.size[1], dtype=np.float32)[:, None]
    paper = np.zeros((im.size[1], im.size[0], 4), np.uint8)
    c0, c1 = np.array((236, 150, 70), np.float32), np.array((255, 236, 170), np.float32)
    paper[..., :3] = np.broadcast_to((c0 + (c1 - c0) * g ** 1.4)[:, None, :], (im.size[1], im.size[0], 3)).astype(np.uint8)
    paper[..., 3] = np.asarray(mask)
    im = Image.alpha_composite(im, Image.fromarray(paper, "RGBA"))
    d = ImageDraw.Draw(im, "RGBA")
    # 竹骨（兩邊與中間淡淡的線）
    rib = (150, 80, 30, 120)
    for f in (0.33, 0.67):
        d.line([(x0 + lw * f, top + 2), (cx - bw / 2 + bw * f, bot - 2)], fill=rib, width=max(1, lw // 120))
    d.line(poly + [poly[0]], fill=(170, 90, 30, 200), width=max(1, lw // 90))
    # 照片（暖色、像印在紙上）
    pw = int(lw * 0.62)
    ph = int(min(lh * 0.5, pw * 0.82))
    if pic is not None:
        p = pic.astype(np.float32)
        p = p * np.array((1.0, 0.9, 0.74), np.float32) + np.array((26, 12, 0), np.float32)
        p = np.clip(p, 0, 255).astype(np.uint8)
        pim = Image.fromarray(np.ascontiguousarray(p[:ph, :pw])).convert("RGBA")
        pim.putalpha(236)
        py = int(top + lh * 0.12)
        im.alpha_composite(pim, (int(cx - pw / 2), py))
        d.rectangle([cx - pw / 2, py, cx + pw / 2, py + ph], outline=(170, 70, 30, 180), width=max(1, lw // 140))
    else:
        py = int(top + lh * 0.12)
    # 願望（紅色毛筆字，自動縮到放得下）
    if wish:
        fs = _fit(wish, "hand", lw * 0.7, lh * 0.2)
        _text(im, (cx, py + ph + (bot - py - ph) * 0.45), wish, fs, (190, 25, 25), "hand", shadow=False)
    # 底部開口與火
    d.ellipse([cx - bw * 0.4, bot - lh * 0.03, cx + bw * 0.4, bot + lh * 0.03], fill=(150, 70, 25, 200))
    d.ellipse([cx - bw * 0.3, bot - lh * 0.018, cx + bw * 0.3, bot + lh * 0.018], fill=(255, 210, 120, 220))
    return im, pad, ph


# -------- 78 天燈祈福
@_sc("天燈祈福")
def _sky_lanterns(x: Ctx):
    """一張照片一盞天燈：從山谷升起、左右輕飄，換下一盞時前一盞越飄越高越小，滿天遠處天燈。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, "平安喜樂|身體健康|心想事成|闔家幸福", 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    im = _lantern_sky(W, H).copy()
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov, "RGBA")
    # 遠處一直往上飄的小天燈（有光暈）
    rnd = random.Random(x.seed + 3)
    glow_l = Image.new("RGBA", im.size, (0, 0, 0, 0))
    for k in range(34):
        sp = 0.025 + rnd.random() * 0.05
        yy = ((rnd.random() - x.lt * sp) % 1.15) - 0.1
        px = rnd.random() * W + math.sin(x.lt * 0.6 + k) * S * 0.01
        py = H * (0.92 - yy * 0.95)
        s = S * (0.012 + 0.03 * (1 - yy) ** 1.5 * rnd.random() + 0.006)
        a = min(1.0, max(0.0, (0.95 - yy) * 2.5)) * min(1.0, max(0.0, (py - H * 0.02) / (H * 0.1)))
        if a <= 0.02:
            continue
        gs = _glow_sprite(int(s * 1.6), (255, 150, 60))
        _ac(glow_l, _fade(gs, a * 0.55), int(px - gs.width / 2), int(py - gs.height / 2))
        _small_lantern(d, px, py, s, a)
    im.alpha_composite(glow_l)
    im.alpha_composite(ov)
    # 已經放走的天燈：越來越高、越來越小
    lw0 = int(S * (0.42 if land else 0.6))
    lh0 = int(lw0 * 1.3)
    for j in range(max(0, i - 3), i + 1):
        t_rel = x.lt - j * seg                         # 這盞燈點起來多久了
        e_in = _out(min(1.0, t_rel / max(0.3, seg * 0.35)))
        gone = max(0.0, t_rel - seg * 0.82) / max(0.5, seg)
        scale = (0.88 + 0.12 * e_in) * (1 / (1 + gone * 2.6))
        lw, lh = max(8, int(lw0 * scale)), max(10, int(lh0 * scale))
        cy = H * 1.15 - (H * 1.15 - H * (0.47 if land else 0.45)) * e_in - gone * H * 0.55 - (t_rel * S * 0.012)
        cx = W / 2 + math.sin(t_rel * 0.9 + j) * S * 0.025 + (j - i) * 0 + gone * S * 0.35 * (1 if j % 2 else -1)
        if cy + lh < -H * 0.05:
            continue
        a = 1.0 if j == i else max(0.0, 1 - gone * 0.7)
        if j == i or gone < 1.4:
            pic = x.img(j, int(lw * 0.62), int(min(lh * 0.5, lw * 0.62 * 0.82))) if lw > 40 else None
            lim, pad, _ = _sky_lantern_img(lw, lh, pic, ps[j % len(ps)] if lw > 60 else "")
            # 燈的光暈（火光照亮周圍）
            gs = _glow_sprite(int(lw * 0.95), (255, 160, 70))
            flick = 0.85 + 0.15 * math.sin(x.lt * 9 + j * 2)
            _ac(im, _fade(gs, 0.55 * flick * a), int(cx - gs.width / 2), int(cy - gs.height / 2 + lh * 0.1))
            ang = math.sin(t_rel * 1.1 + j) * 2.5
            lr = lim.rotate(ang, expand=True, resample=Image.BILINEAR)
            if a < 0.99:
                lr = _fade(lr, a)
            _ac(im, lr, int(cx - lr.width / 2), int(cy - lr.height / 2))
            # 底下的火
            for fr_, fc_ in ((0.22, (255, 170, 60)), (0.1, (255, 245, 200))):
                fl = _glow_sprite(max(3, int(lw * fr_)), fc_)
                _ac(im, _fade(fl, flick * a), int(cx - fl.width / 2 - math.sin(math.radians(ang)) * lh * 0.5),
                    int(cy + lh / 2 - fl.height / 2 - lh * 0.01))
    # 一開始（第一盞）上方寫「放天燈」
    if x.lt < 2.2:
        a = min(1.0, x.lt / 0.5) * min(1.0, (2.2 - x.lt) / 0.5)
        line = "祈 福"
        fs = int(S * 0.11)
        _text(im, (W / 2, H * 0.085), line, fs, (255, 226, 160), "serif", stroke=max(1, fs // 24),
              stroke_fill=(120, 50, 10), alpha=int(255 * a))
    return _np(im)


def _round_lantern_img(R, pic, phase):
    """大紅燈籠：圓胖的燈身、金色上下蓋、圓窗照片、金色流蘇。phase 0~1 用來畫左右轉（窗戶跟著變窄）。"""
    w, h = int(R * 2.3), int(R * 3.3)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im, "RGBA")
    cx, cy = w / 2, R * 1.35
    # 燈身：橫向漸層讓它看起來是圓的
    body = np.zeros((int(R * 2), int(R * 2.2), 4), np.uint8)
    xx = np.linspace(-1, 1, body.shape[1], dtype=np.float32)
    shade = 0.55 + 0.45 * np.sqrt(np.clip(1 - xx ** 2, 0, 1))
    col = np.array((215, 30, 30), np.float32)
    body[..., :3] = np.broadcast_to((col[None, :] * shade[:, None])[None], (body.shape[0], body.shape[1], 3)).astype(np.uint8)
    m = Image.new("L", (body.shape[1], body.shape[0]), 0)
    ImageDraw.Draw(m).ellipse([0, 0, body.shape[1] - 1, body.shape[0] - 1], fill=255)
    body[..., 3] = np.asarray(m)
    bim = Image.fromarray(body, "RGBA")
    bd = ImageDraw.Draw(bim, "RGBA")
    # 燈籠的骨架線（隨轉動移動）
    bw_, bh_ = bim.size
    for k in range(-3, 4):
        f = math.sin((k / 3.5) * math.pi / 2 + phase * math.pi * 2 / 7)
        lx = bw_ / 2 + f * bw_ / 2 * 0.97
        bd.arc([bw_ / 2 - abs(lx - bw_ / 2), 0, bw_ / 2 + abs(lx - bw_ / 2), bh_ - 1], 0, 360, fill=(140, 10, 10, 120),
               width=max(1, int(R * 0.015)))
    im.alpha_composite(bim, (int(cx - bw_ / 2), int(cy - bh_ / 2)))
    d = ImageDraw.Draw(im, "RGBA")
    # 圓窗照片
    if pic is not None:
        pr = int(R * 0.72)
        pim = Image.fromarray(np.ascontiguousarray(pic[:pr * 2, :pr * 2])).convert("RGBA")
        mk = Image.new("L", pim.size, 0)
        ImageDraw.Draw(mk).ellipse([0, 0, pim.width - 1, pim.height - 1], fill=255)
        pim.putalpha(mk)
        im.alpha_composite(pim, (int(cx - pim.width / 2), int(cy - pim.height / 2)))
        d.ellipse([cx - pr, cy - pr, cx + pr, cy + pr], outline=(250, 205, 90, 255), width=max(2, int(R * 0.05)))
        d.ellipse([cx - pr * 1.07, cy - pr * 1.07, cx + pr * 1.07, cy + pr * 1.07], outline=(170, 110, 30, 255),
                  width=max(1, int(R * 0.015)))
    # 上下金蓋
    gold, dk = (236, 186, 70, 255), (150, 100, 30, 255)
    for yy, hh in ((cy - R * 1.02, R * 0.2), (cy + R * 0.86, R * 0.2)):
        d.rounded_rectangle([cx - R * 0.55, yy, cx + R * 0.55, yy + hh], radius=R * 0.05, fill=gold, outline=dk,
                            width=max(1, int(R * 0.02)))
    d.line([(cx, 0), (cx, cy - R * 1.02)], fill=dk, width=max(2, int(R * 0.03)))
    # 流蘇
    ty = cy + R * 1.06
    d.ellipse([cx - R * 0.12, ty - R * 0.02, cx + R * 0.12, ty + R * 0.2], fill=gold)
    for k in range(13):
        fx = cx - R * 0.22 + R * 0.44 * k / 12
        d.line([(cx + (fx - cx) * 0.3, ty + R * 0.15), (fx, h - 2)], fill=(200, 20, 30, 255), width=max(1, int(R * 0.025)))
    return im, cy


# -------- 79 元宵燈會
@_sc("元宵燈會")
def _lantern_fest(x: Ctx):
    """滿月夜：上面一串紅燈籠搖晃；中間大燈籠圓窗放照片，轉半圈換下一張；下面垂著紅紙金字。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, "元宵節快樂|團團圓圓|花好月圓|燈火闌珊", 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = Image.fromarray(_night_bg(W, H, (16, 14, 44), (70, 22, 40))).convert("RGBA")
    # 滿月
    mr = S * (0.1 if land else 0.065)
    mx, my = (W * 0.85, H * 0.36) if land else (W * 0.88, H * 0.19)
    g = _glow_sprite(int(mr * 2.4), (255, 230, 170))
    _ac(im, _fade(g, 0.5), int(mx - g.width / 2), int(my - g.height / 2))
    d = ImageDraw.Draw(im, "RGBA")
    d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=(255, 240, 200, 255))
    d.ellipse([mx - mr * 0.5, my - mr * 0.2, mx - mr * 0.15, my + mr * 0.15], fill=(240, 222, 180, 255))
    d.ellipse([mx + mr * 0.2, my + mr * 0.25, mx + mr * 0.5, my + mr * 0.55], fill=(242, 225, 185, 255))
    # 遠方散景燈火
    rnd = random.Random(x.seed + 5)
    bk = Image.new("RGBA", im.size, (0, 0, 0, 0))
    for k in range(26):
        bx, by = rnd.random() * W, H * (0.55 + rnd.random() * 0.45)
        br = S * (0.02 + rnd.random() * 0.035)
        tw = 0.6 + 0.4 * math.sin(x.lt * 1.5 + k)
        gs = _glow_sprite(int(br), (255, 120 + int(rnd.random() * 80), 60))
        _ac(bk, _fade(gs, 0.45 * tw), int(bx - gs.width / 2), int(by - gs.height / 2))
    im.alpha_composite(bk)
    # 上面一串燈籠（繩子是下垂的弧線）
    d = ImageDraw.Draw(im, "RGBA")
    nL = 7 if land else 5
    sag = H * 0.05
    rope = [(W * k / 40, H * 0.05 + sag * math.sin(math.pi * k / 40)) for k in range(41)]
    d.line(rope, fill=(60, 30, 20, 255), width=max(2, int(S * 0.006)))
    for k in range(nL):
        fx = (k + 0.5) / nL
        if abs(fx - 0.5) < 0.08:                     # 中間讓給大燈籠
            continue
        rx_, ry_ = W * fx, H * 0.05 + sag * math.sin(math.pi * fx)
        r = S * 0.035
        sw = math.sin(x.lt * 2.0 + k * 0.9) * 0.18
        lx, ly = rx_ + math.sin(sw) * r * 2.2, ry_ + math.cos(sw) * r * 2.2
        gs = _glow_sprite(int(r * 2.6), (255, 90, 40))
        _ac(im, _fade(gs, 0.5), int(lx - gs.width / 2), int(ly - gs.height / 2))
        d = ImageDraw.Draw(im, "RGBA")
        d.line([(rx_, ry_), (lx, ly - r * 0.9)], fill=(60, 30, 20, 255), width=max(1, int(S * 0.003)))
        d.ellipse([lx - r * 1.15, ly - r * 0.9, lx + r * 1.15, ly + r * 0.9], fill=(225, 35, 30, 255))
        d.ellipse([lx - r * 0.55, ly - r * 0.9, lx + r * 0.55, ly + r * 0.9], outline=(160, 15, 15, 255),
                  width=max(1, int(r * 0.08)))
        d.rectangle([lx - r * 0.45, ly - r * 1.05, lx + r * 0.45, ly - r * 0.8], fill=(230, 180, 60, 255))
        d.rectangle([lx - r * 0.45, ly + r * 0.8, lx + r * 0.45, ly + r * 1.05], fill=(230, 180, 60, 255))
        d.line([(lx, ly + r * 1.05), (lx, ly + r * 1.7)], fill=(220, 30, 30, 255), width=max(1, int(r * 0.15)))
    # 中間大燈籠：每張照片前後半秒轉半圈換照片
    R = S * (0.22 if land else 0.3)
    turn = min(0.5, seg * 0.18)
    ph = 1.0
    if i > 0 and lt < turn:
        ph = lt / turn
        k_img = i if ph >= 0.5 else i - 1
    else:
        k_img = i
    sq = abs(math.cos(ph * math.pi)) if ph < 1 else 1.0
    pr = int(R * 0.72)
    pic = x.img(k_img, pr * 2, pr * 2)
    lim, lcy = _round_lantern_img(int(R), pic, x.lt * 0.15)
    if sq < 0.999:
        lim = lim.resize((max(2, int(lim.width * max(0.08, sq))), lim.height), Image.BILINEAR)
    sway = math.sin(x.lt * 1.4) * 2.2
    top_y = H * (0.12 if land else 0.2)
    e_in = _back(min(1.0, x.lt / 0.7), 1.4)
    cy0 = top_y - (1 - e_in) * H * 0.6
    gl = _glow_sprite(int(R * 1.9), (255, 110, 50))
    _ac(im, _fade(gl, 0.55), int(W / 2 - gl.width / 2), int(cy0 + lcy - gl.height / 2))
    lr = lim.rotate(sway, expand=True, resample=Image.BILINEAR, center=(lim.width / 2, 0))
    _ac(im, lr, int(W / 2 - lr.width / 2), int(cy0 - (lr.height - lim.height) / 2))
    # 下面紅紙金字（每張照片換一句，從上往下垂下來）
    line = ps[k_img % len(ps)]
    a = _out(min(1.0, max(0.0, (lt - turn * (1 if i else 0) - 0.2) / 0.45))) if i or x.lt > 0.6 else 0.0
    if a > 0:
        if land:
            # 紅紙橫幅放在燈籠下面
            fs = _fit(line, "serif", W * 0.6, S * 0.1)
            bw_ = int(fs * len(line) * 1.0 + fs * 1.2)
            bh_ = int(fs * 1.6)
            by_ = cy0 + lim.height + S * 0.02 - (1 - a) * S * 0.05
            by_ = min(by_, H - bh_ - S * 0.03)
        else:
            fs = _fit(line, "serif", W * 0.8, S * 0.12)
            bw_ = int(min(W * 0.9, fs * len(line) * 1.0 + fs * 1.2))
            bh_ = int(fs * 1.6)
            by_ = min(H - bh_ - S * 0.12, cy0 + lim.height + S * 0.05) - (1 - a) * S * 0.05
        ban = Image.new("RGBA", (bw_, bh_), (196, 24, 30, 255))
        bdr = ImageDraw.Draw(ban, "RGBA")
        bdr.rectangle([3, 3, bw_ - 4, bh_ - 4], outline=(236, 190, 90, 255), width=max(1, bh_ // 22))
        ban = _fade(ban, a)
        _drop(im, ban, W / 2, by_ + bh_ / 2, 0, 0.4 * a)
        _text(im, (W / 2, by_ + bh_ / 2), line, fs, (255, 222, 120), "serif", stroke=max(1, fs // 22),
              stroke_fill=(120, 50, 10), alpha=int(255 * a), shadow=False)
    return _np(im)


# ================================================================ v3.14 情人節信封、夾娃娃機
SCENES.update({
    "愛心信封": (4, "給最愛的你|我愛你|謝謝你一直在|永遠在一起",
             "粉紅色信封飄進來，愛心封蠟啵一聲彈開、信封打開，照片從裡面抽出來放大，愛心飄上去（情人節、告白、紀念日；字：一封信一句）"),
    "夾娃娃機": (4, "抓到你了！|今天的戰利品|超幸運|再來一次",
             "可愛夾娃娃機：爪子移過去、往下抓起一顆扭蛋、丟進出口，扭蛋打開照片彈出來放大（一張照片抓一次；字：一次一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _env_parts(w, h, col, inner):
    """信封：背面（內襯）、前面口袋（左右下三片）、蓋子（三角形，關著／打開兩種）。"""
    back = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    db = ImageDraw.Draw(back, "RGBA")
    db.rounded_rectangle([0, 0, w - 1, h - 1], radius=max(2, w // 60), fill=inner + (255,))
    front = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    df = ImageDraw.Draw(front, "RGBA")
    dk = tuple(max(0, v - 18) for v in col)
    df.polygon([(0, 0), (w * 0.52, h * 0.58), (0, h)], fill=dk + (255,))
    df.polygon([(w, 0), (w * 0.48, h * 0.58), (w, h)], fill=dk + (255,))
    df.polygon([(0, h), (w / 2, h * 0.46), (w, h)], fill=col + (255,))
    df.line([(0, h - 1), (w / 2, h * 0.46), (w, h - 1)], fill=tuple(max(0, v - 40) for v in col) + (120,),
            width=max(1, w // 160))
    return back, front


def _env_flap(w, h, col, open_):
    """蓋子：open_=0 蓋著（尖端往下），1 完全打開（尖端往上）。中間時壓扁。"""
    k = math.cos(open_ * math.pi)            # 1 → -1
    tip = h * 0.56 * k
    hh = int(abs(tip)) + 2
    im = Image.new("RGBA", (w, max(3, hh)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im, "RGBA")
    shade = tuple(max(0, v - (10 if k > 0 else 30)) for v in col)
    if k >= 0:
        d.polygon([(0, 0), (w, 0), (w / 2, hh - 1)], fill=shade + (255,))
        d.line([(0, 0), (w / 2, hh - 1), (w, 0)], fill=tuple(max(0, v - 45) for v in col) + (110,), width=max(1, w // 160))
        return im, 0
    d.polygon([(0, hh - 1), (w, hh - 1), (w / 2, 0)], fill=shade + (255,))
    return im, -(hh - 1)


@_sc("愛心信封")
def _love_letter(x: Ctx):
    """一張照片一封信：信封飄進來、愛心封蠟彈開、蓋子翻開、照片抽出來放大，愛心飄上去。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["愛心信封"][1], 1)
    n = max(1, min(5, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    k_ = min(1.0, seg * 0.62 / 2.2)          # 動作最多用 6 成時間，照片要停久一點
    t_in, t_seal, t_open, t_pull, t_big = 0.45 * k_, 0.75 * k_, 1.15 * k_, 1.6 * k_, 2.2 * k_
    bg = _night_bg(W, H, (255, 222, 230), (246, 170, 190)) if i % 2 == 0 else _night_bg(W, H, (255, 236, 222), (240, 180, 196))
    im = _pil(bg)
    # 背景飄的淡淡愛心（一直往上）
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov, "RGBA")
    rnd = random.Random(x.seed)
    for kk in range(22):
        hs = S * (0.012 + rnd.random() * 0.03)
        hx = rnd.random() * W + math.sin(x.lt * 0.8 + kk) * S * 0.02
        hy = (rnd.random() * (H + hs * 4) - x.lt * S * (0.04 + rnd.random() * 0.05)) % (H + hs * 4) - hs * 2
        d.polygon(_heart_poly(hx, hy, hs), fill=(255, 255, 255, int(70 + rnd.random() * 70)))
    im.alpha_composite(ov)
    ew = int(min(W * 0.62, S * 0.9) if land else W * 0.82)
    eh = int(ew * 0.64)
    col = [(250, 196, 208), (255, 214, 196), (246, 206, 226)][i % 3]
    inner = (196, 58, 92)
    back, front = _env_parts(ew, eh, col, inner)
    cx = W / 2
    cy_env = H * (0.6 if land else 0.6)
    pin = _out(min(1.0, lt / max(0.05, t_in)))
    ex = cx - (1 - pin) * W * 0.8
    ey = cy_env + math.sin(lt * 3) * S * 0.006
    ang_env = (1 - pin) * 14
    p_open = _e((lt - t_open) / 0.4)
    p_pull = _e((lt - t_pull) / max(0.1, t_big - t_pull))
    p_big = _e((lt - t_big + 0.15) / 0.55)
    env_a = 1 - _e((lt - t_big) / 0.4)
    # 照片卡片大小（放大前 / 放大後）
    if land:
        cw_b = int(min(W * 0.58, H * 0.68 * 4 / 3))
        ch_b = int(cw_b * 0.75)
    else:
        cw_b = int(W * 0.8)
        ch_b = int(cw_b * 1.2)
    cw_s = int(ew * 0.84)
    ch_s = int(cw_s * ch_b / cw_b)
    if ch_s > eh * 0.86:                   # 卡片要塞得進信封
        ch_s = int(eh * 0.86)
        cw_s = int(ch_s * cw_b / ch_b)
    cw = int(cw_s + (cw_b - cw_s) * p_big)
    ch = int(ch_s + (ch_b - ch_s) * p_big)
    big_cy = H * (0.42 if land else 0.4)
    top = ey - eh / 2
    cy_in = top + ch_s / 2 + eh * 0.08
    cy_out = top - ch_s * 0.18
    cy_card = cy_in + (cy_out - cy_in) * p_pull
    cy_card = cy_card + (big_cy - cy_card) * p_big
    layer = Image.new("RGBA", (ew + 2, int(eh * 2.4)), (0, 0, 0, 0))
    oy = int(eh * 1.2)                      # 信封上緣在 layer 的位置
    show_env = env_a > 0.01
    if show_env:
        layer.alpha_composite(back, (1, oy))
        if p_open > 0.5:
            fl, fo = _env_flap(ew, eh, col, p_open)
            layer.alpha_composite(fl, (1, oy + fo))
    card = None
    if lt > t_open:
        bd = max(4, int(S * 0.012))
        card = _card_img(x.img(i, max(4, cw - bd * 2), max(4, ch - bd * 2)), bd, color=(255, 252, 248))
    if card is not None and p_big < 0.02:
        # 卡片還在信封裡：畫在信封圖層上（夾在背面和前面口袋之間）
        ry = int(oy + (cy_card - top) - card.height / 2)
        vis = oy + eh - 2 - ry                  # 信封下緣以下看不到
        if vis > 0:
            _ac(layer, card.crop((0, 0, card.width, min(card.height, vis))), int(1 + ew / 2 - card.width / 2), ry)
    if show_env:
        layer.alpha_composite(front, (1, oy))
        if p_open <= 0.5:
            fl, fo = _env_flap(ew, eh, col, p_open)
            layer.alpha_composite(fl, (1, oy + fo))
        # 愛心封蠟：蓋子打開前在尖端，啵一下放大淡掉
        p_seal = _e((lt - t_seal) / 0.3)
        if p_seal < 1:
            sr = ew * 0.075 * (1 + p_seal * 0.8)
            sx, sy = 1 + ew / 2, oy + eh * 0.56
            sl = Image.new("RGBA", layer.size, (0, 0, 0, 0))
            sd = ImageDraw.Draw(sl, "RGBA")
            al = int(255 * (1 - p_seal))
            sd.ellipse([sx - sr * 1.25, sy - sr * 1.15, sx + sr * 1.25, sy + sr * 1.25], fill=(170, 22, 52, al))
            sd.polygon(_heart_poly(sx, sy + sr * 0.05, sr * 0.75), fill=(232, 70, 98, al))
            layer.alpha_composite(sl)
        if env_a < 0.99:
            layer = _fade(layer, env_a)
        if ang_env:
            layer = layer.rotate(ang_env, expand=False, resample=Image.BILINEAR)
        # 影子
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh, "RGBA").ellipse([ex - ew * 0.5, ey + eh * 0.46, ex + ew * 0.5, ey + eh * 0.62],
                                           fill=(120, 30, 60, int(50 * env_a)))
        im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(S * 0.012)))
        _ac(im, layer, int(ex - layer.width / 2), int(ey - eh / 2 - oy))
    if card is not None and p_big >= 0.02:
        ang = (1 - p_big) * -3 + p_big * math.sin(lt * 1.6) * 1.2
        _drop(im, card, cx, cy_card, ang, 0.4)
    # 愛心從信封噴出來往上飄
    if lt > t_seal:
        ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov, "RGBA")
        rr = random.Random(x.seed + i * 13)
        tt = lt - t_seal
        for kk in range(14):
            sp = 0.6 + rr.random() * 0.8
            hx = cx + (rr.random() - 0.5) * ew * 0.8 + math.sin(tt * 2 + kk) * S * 0.03
            hy = ey - tt * S * 0.22 * sp - rr.random() * S * 0.05
            a = max(0.0, 1 - tt / 2.4)
            hs = S * (0.018 + rr.random() * 0.025)
            c_ = [(255, 70, 110), (255, 130, 160), (255, 255, 255)][kk % 3]
            if a > 0:
                d.polygon(_heart_poly(hx, hy, hs), fill=c_ + (int(230 * a),))
        im.alpha_composite(ov)
    # 一句話（草寫感的圓體，白邊）
    if lt > t_big - 0.1:
        a = _out((lt - t_big + 0.1) / 0.45)
        line = ps[i % len(ps)]
        fs = _fit(line, _k(line, "round"), W * 0.82, S * 0.11)
        ty = min(H - fs * 0.8, big_cy + ch_b / 2 + (H - big_cy - ch_b / 2) * 0.5)
        _text(im, (W / 2, ty + (1 - a) * S * 0.04), line, fs, (214, 40, 86), _k(line, "round"),
              stroke=max(2, fs // 10), stroke_fill=(255, 255, 255), alpha=int(255 * a))
    return _np(im)


@lru_cache(maxsize=4)
def _claw_machine(W, H, mw, mh, seed):
    """夾娃娃機本體（不會動的部分）：外框、玻璃、燈、扭蛋堆、出口。回傳 (底圖, 前景玻璃反光, 扭蛋位置, 出口)。"""
    rnd = random.Random(seed)
    base = Image.fromarray(_night_bg(W, H, (60, 40, 110), (230, 120, 170))).convert("RGBA")
    d = ImageDraw.Draw(base, "RGBA")
    S = min(W, H)
    # 背景小燈點
    for _ in range(40):
        bx, by = rnd.random() * W, rnd.random() * H
        r = S * (0.004 + rnd.random() * 0.006)
        d.ellipse([bx - r, by - r, bx + r, by + r], fill=(255, 230, 250, int(60 + rnd.random() * 90)))
    x0, y0 = (W - mw) / 2, (H - mh) / 2
    fr = mw * 0.06
    # 機台外框（粉紅）＋招牌
    d.rounded_rectangle([x0, y0, x0 + mw, y0 + mh], radius=mw * 0.06, fill=(255, 120, 170, 255))
    d.rounded_rectangle([x0 + fr * 0.35, y0 + fr * 0.35, x0 + mw - fr * 0.35, y0 + mh - fr * 0.35],
                        radius=mw * 0.05, outline=(255, 200, 225, 255), width=max(2, int(fr * 0.12)))
    sign_h = mh * 0.12
    d.rounded_rectangle([x0 + fr, y0 + fr * 0.6, x0 + mw - fr, y0 + fr * 0.6 + sign_h], radius=sign_h * 0.3,
                        fill=(255, 236, 120, 255))
    # 招牌邊的燈泡
    nb = 12
    for k in range(nb):
        bx = x0 + fr + (mw - fr * 2) * (k + 0.5) / nb
        for by in (y0 + fr * 0.6 + sign_h * 0.12, y0 + fr * 0.6 + sign_h * 0.88):
            r = sign_h * 0.06
            d.ellipse([bx - r, by - r, bx + r, by + r], fill=(255, 255, 255, 255))
    # 玻璃區
    gx0, gy0 = x0 + fr, y0 + fr * 0.6 + sign_h + fr * 0.4
    gx1, gy1 = x0 + mw - fr, y0 + mh * 0.78
    g = _night_bg(int(gx1 - gx0), int(gy1 - gy0), (150, 220, 255), (90, 150, 230))
    base.paste(Image.fromarray(g).convert("RGBA"), (int(gx0), int(gy0)))
    # 扭蛋堆（底下三層）
    caps = []
    gw = gx1 - gx0
    r0 = gw * 0.075
    cols = [(255, 90, 120), (255, 200, 60), (90, 200, 140), (110, 150, 255), (200, 120, 255), (255, 150, 60)]
    for row in range(3):
        y = gy1 - r0 * (0.9 + row * 1.45)
        nx = int(gw / (r0 * 2.05)) - row
        for k in range(max(1, nx)):
            cxp = gx0 + gw * 0.3 + (gw * 0.68) * (k + 0.5 + row * 0.3) / max(1, nx) + (rnd.random() - 0.5) * r0 * 0.5
            if cxp > gx1 - r0 * 0.9:
                continue
            caps.append((cxp, y + (rnd.random() - 0.5) * r0 * 0.4, r0 * (0.9 + rnd.random() * 0.15),
                         cols[rnd.randrange(len(cols))]))
    caps.sort(key=lambda c: c[1])
    for (cxp, cyp, r, c) in caps:
        _capsule(d, cxp, cyp, r, c)
    # 出口（左下）：方形洞＋擋板
    ox0, ox1 = gx0 + gw * 0.03, gx0 + gw * 0.26
    oy0 = gy1 - gw * 0.2
    d.rectangle([ox0, oy0, ox1, gy1], fill=(70, 40, 90, 255))
    d.rectangle([ox0 - gw * 0.01, oy0 - gw * 0.015, ox1 + gw * 0.01, oy0 + gw * 0.012], fill=(255, 236, 120, 255))
    # 下面控制台：搖桿、按鈕、投幣孔
    py0 = gy1 + fr * 0.4
    d.rounded_rectangle([x0 + fr * 0.6, py0, x0 + mw - fr * 0.6, y0 + mh - fr * 0.6], radius=mw * 0.03,
                        fill=(255, 170, 205, 255))
    ph = y0 + mh - fr * 0.6 - py0
    jx, jy = x0 + mw * 0.3, py0 + ph * 0.5
    d.line([(jx, jy), (jx, jy - ph * 0.35)], fill=(60, 60, 70, 255), width=max(2, int(ph * 0.07)))
    d.ellipse([jx - ph * 0.14, jy - ph * 0.5, jx + ph * 0.14, jy - ph * 0.22], fill=(240, 50, 80, 255))
    d.ellipse([jx - ph * 0.22, jy - ph * 0.06, jx + ph * 0.22, jy + ph * 0.1], fill=(70, 60, 80, 255))
    for k, c in enumerate(((60, 200, 120), (255, 200, 40))):
        bx = x0 + mw * (0.56 + k * 0.16)
        d.ellipse([bx - ph * 0.15, jy - ph * 0.15, bx + ph * 0.15, jy + ph * 0.15], fill=c + (255,))
        d.ellipse([bx - ph * 0.1, jy - ph * 0.14, bx + ph * 0.1, jy + ph * 0.04], fill=(255, 255, 255, 90))
    # 玻璃反光（前景）
    gl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gl, "RGBA")
    gd.polygon([(gx0 + gw * 0.62, gy0), (gx0 + gw * 0.74, gy0), (gx0 + gw * 0.42, gy1), (gx0 + gw * 0.3, gy1)],
               fill=(255, 255, 255, 40))
    gd.polygon([(gx0 + gw * 0.8, gy0), (gx0 + gw * 0.84, gy0), (gx0 + gw * 0.52, gy1), (gx0 + gw * 0.48, gy1)],
               fill=(255, 255, 255, 30))
    gd.rectangle([gx0, gy0, gx1, gy1], outline=(255, 255, 255, 120), width=max(2, int(fr * 0.1)))
    return base, gl, (gx0, gy0, gx1, gy1), (ox0, ox1, oy0), caps, r0, (x0 + mw / 2, y0 + fr * 0.6 + sign_h / 2, sign_h)


def _capsule(d, cx, cy, r, col, a=255, open_=0.0):
    """扭蛋：上半透明、下半彩色，中間一條線。open_ 時上下分開。"""
    gap = r * 0.9 * open_
    d.pieslice([cx - r, cy - r + gap * 0, cx + r, cy + r], 0, 180, fill=col + (a,))
    d.pieslice([cx - r, cy - r - gap, cx + r, cy + r - gap], 180, 360, fill=(255, 255, 255, int(a * 0.55)))
    d.arc([cx - r, cy - r - gap, cx + r, cy + r - gap], 180, 360, fill=(255, 255, 255, a), width=max(1, int(r * 0.08)))
    d.line([(cx - r, cy), (cx + r, cy)], fill=tuple(max(0, v - 50) for v in col) + (a,), width=max(1, int(r * 0.1)))
    d.ellipse([cx - r * 0.55, cy - r * 0.8 - gap, cx - r * 0.15, cy - r * 0.45 - gap], fill=(255, 255, 255, int(a * 0.8)))


def _claw(d, cx, top, y, w, close):
    """爪子：吊線＋頭＋三根爪（close 0 打開，1 合起來）。"""
    lw = max(2, int(w * 0.06))
    d.line([(cx, top), (cx, y)], fill=(90, 90, 100, 255), width=lw)
    d.rounded_rectangle([cx - w * 0.28, y - w * 0.12, cx + w * 0.28, y + w * 0.16], radius=w * 0.08,
                        fill=(200, 205, 215, 255), outline=(120, 120, 135, 255), width=max(1, lw // 2))
    spread = w * (0.55 - 0.33 * close)
    for sgn in (-1, 1):
        x1 = cx + sgn * w * 0.22
        mx, my = cx + sgn * spread, y + w * 0.5
        ex, ey = cx + sgn * spread * (0.55 + 0.1 * (1 - close)), y + w * 0.82
        d.line([(x1, y + w * 0.12), (mx, my), (ex, ey)], fill=(170, 175, 190, 255), width=lw, joint="curve")
    d.line([(cx, y + w * 0.16), (cx, y + w * 0.7)], fill=(170, 175, 190, 255), width=lw)


@_sc("夾娃娃機")
def _claw_game(x: Ctx):
    """一張照片抓一次：爪子移過去 → 往下 → 抓起扭蛋 → 移到出口放開 → 扭蛋打開，照片彈出來放大。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["夾娃娃機"][1], 1)
    n = max(1, min(5, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    if land:
        mh = int(H * 0.94)
        mw = int(min(W * 0.62, mh * 0.78))
    else:
        mw = int(W * 0.9)
        mh = int(min(H * 0.78, mw * 1.45))
    base, glass, (gx0, gy0, gx1, gy1), (ox0, ox1, oy0), caps, r0, (snx, sny, snh) = \
        _claw_machine(W, H, mw, mh, x.seed % 7)
    im = base.copy()
    d = _dr(im)
    # 招牌字（一閃一閃）
    title = "夾娃娃"
    blink = 0.75 + 0.25 * (math.sin(x.lt * 6) > 0)
    _text(im, (snx, sny), title, int(snh * 0.7), (255, 80, 140), "round", stroke=max(2, int(snh * 0.06)),
          stroke_fill=(255, 255, 255), alpha=int(255 * blink), shadow=False)
    # 時間分配
    k_ = min(1.0, seg * 0.62 / 2.55)
    t_move, t_down, t_grab, t_up, t_carry, t_drop, t_pop = (0.5 * k_, 0.95 * k_, 1.15 * k_, 1.6 * k_, 2.05 * k_,
                                                           2.35 * k_, 2.55 * k_)
    # 要抓的扭蛋放在扭蛋堆最上面（每次位置不同）
    top_y = min((c[1] for c in caps), default=gy1 - r0)
    rr_ = random.Random(x.seed + i * 31)
    tx = gx0 + (gx1 - gx0) * (0.42 + rr_.random() * 0.45)
    tr = r0 * 1.05
    ty = top_y - r0 * 1.1
    tc = [(255, 90, 120), (255, 200, 60), (90, 200, 140), (110, 150, 255), (200, 120, 255)][i % 5]
    home_x = (gx0 + gx1) / 2 + (gx1 - gx0) * 0.2
    chute_x = (ox0 + ox1) / 2
    cw_ = (gx1 - gx0) * 0.24
    rail = gy0 + cw_ * 0.1
    hi = gy0 + (gy1 - gy0) * 0.12
    low = ty - cw_ * 0.72
    if lt < t_move:
        cx = home_x + (tx - home_x) * _e(lt / t_move); cy = hi; close = 0; carry = False
    elif lt < t_down:
        cx = tx; cy = hi + (low - hi) * _e((lt - t_move) / (t_down - t_move)); close = 0; carry = False
    elif lt < t_grab:
        cx = tx; cy = low; close = _e((lt - t_down) / (t_grab - t_down)); carry = False
    elif lt < t_up:
        cx = tx; cy = low + (hi - low) * _e((lt - t_grab) / (t_up - t_grab)); close = 1; carry = True
    elif lt < t_carry:
        cx = tx + (chute_x - tx) * _e((lt - t_up) / (t_carry - t_up)); cy = hi; close = 1; carry = True
    else:
        cx = chute_x; cy = hi; close = 1 - _e((lt - t_carry) / 0.15); carry = False
    cx += math.sin(lt * 9) * cw_ * 0.02 * (1 if carry else 0)
    # 爪子上方滑軌
    d.rectangle([gx0, rail - cw_ * 0.05, gx1, rail + cw_ * 0.05], fill=(150, 150, 165, 255))
    d.rounded_rectangle([cx - cw_ * 0.3, rail - cw_ * 0.1, cx + cw_ * 0.3, rail + cw_ * 0.1], radius=cw_ * 0.05,
                        fill=(110, 110, 125, 255))
    cr = tr * 1.05
    if carry:
        _capsule(d, cx, cy + cw_ * 0.72, cr, tc)
    elif lt >= t_carry:
        # 掉進出口
        pf = _e((lt - t_carry) / max(0.1, t_drop - t_carry))
        yy = cy + cw_ * 0.72 + (oy0 + cr * 0.6 - cy - cw_ * 0.72) * pf
        if lt < t_drop + 0.05:
            _capsule(d, chute_x, yy, cr, tc)
    elif lt < t_grab:
        _capsule(d, tx, ty, tr, tc)
    _claw(d, cx, rail, cy, cw_, close)
    im.alpha_composite(glass)
    # 扭蛋從出口彈出來打開 → 照片放大
    if lt >= t_drop:
        pp = _e((lt - t_drop) / 0.35)
        bx = chute_x + (W / 2 - chute_x) * pp
        by = oy0 + (H * 0.5 - oy0) * pp - math.sin(pp * math.pi) * S * 0.12
        po = _e((lt - t_pop) / 0.25)
        big_r = cr * (1 + 1.6 * pp)
        ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(ov, "RGBA")
        if po < 1:
            _capsule(od, bx, by, big_r, tc, a=int(255 * (1 - po * 0.9)), open_=po)
        im.alpha_composite(ov)
        if lt >= t_pop:
            pb = _back(min(1.0, (lt - t_pop) / 0.45), 1.5)
            if land:
                cwb = int(min(W * 0.56, H * 0.66 * 4 / 3)); chb = int(cwb * 0.75)
            else:
                cwb = int(W * 0.8); chb = int(cwb * 1.2)
            cw = max(8, int(cwb * max(0.05, pb)))
            ch = max(8, int(chb * max(0.05, pb)))
            bd = max(3, int(S * 0.012))
            card = _card_img(x.img(i, max(4, cw - bd * 2), max(4, ch - bd * 2)), bd)
            big_cy = H * (0.44 if land else 0.42)
            ccy = by + (big_cy - by) * min(1.0, pb)
            _drop(im, card, W / 2, ccy, math.sin(lt * 2) * 1.5 * min(1.0, pb), 0.45)
            ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
            _confetti(ImageDraw.Draw(ov, "RGBA"), W, H, lt - t_pop, x.seed + i * 7, W / 2, ccy,
                      max(0.0, 1 - (lt - t_pop) / 2.0))
            im.alpha_composite(ov)
            a = _out((lt - t_pop - 0.25) / 0.4)
            if a > 0:
                line = ps[i % len(ps)]
                fs = _fit(line, _k(line, "round"), W * 0.82, S * 0.11)
                ty_ = min(H - fs * 0.8, big_cy + chb / 2 + fs * 0.8)
                _text(im, (W / 2, ty_ + (1 - a) * S * 0.04), line, fs, (255, 70, 130), _k(line, "round"),
                      stroke=max(2, fs // 10), stroke_fill=(255, 255, 255), alpha=int(255 * a))
    return _np(im)


# ================================================================ v3.14 煙火夜空
SCENES.update({
    "煙火夜空": (4, "新年快樂|{next}|願望都實現|一起跨年",
             "跨年夜城市天際線，一發煙火衝上去在空中炸開，照片在煙火中間亮起來、金字浮出，下一發換下一張（跨年、慶祝、生日；字：一發一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


@lru_cache(maxsize=4)
def _skyline(W, H, seed):
    """夜空＋城市天際線剪影（窗戶小燈），回傳 RGBA。"""
    bg = _night_bg(W, H, (6, 8, 30), (40, 26, 70))
    im = Image.fromarray(bg).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    rnd = random.Random(seed)
    S = min(W, H)
    for _ in range(int(W * H / 5000) + 30):
        sx, sy = rnd.random() * W, rnd.random() * H * 0.7
        r = S * 0.0018 * (0.5 + rnd.random())
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 255, 255, int(60 + rnd.random() * 120)))
    base = H * (0.84 if W >= H else 0.88)
    for layer, (col, hmin, hmax, wmin, wmax) in enumerate((((26, 22, 52), 0.08, 0.22, 0.04, 0.09),
                                                           ((12, 10, 26), 0.05, 0.16, 0.05, 0.11))):
        x = -rnd.random() * S * 0.05
        while x < W:
            bw = S * (wmin + rnd.random() * (wmax - wmin))
            bh = S * (hmin + rnd.random() * (hmax - hmin))
            top = base - bh + layer * S * 0.03
            d.rectangle([x, top, x + bw, H], fill=col + (255,))
            if rnd.random() < 0.25:
                d.polygon([(x + bw * 0.2, top), (x + bw * 0.5, top - bh * 0.25), (x + bw * 0.8, top)], fill=col + (255,))
            if layer == 1:
                for wy in np.arange(top + S * 0.015, H - S * 0.01, S * 0.022):
                    for wx in np.arange(x + bw * 0.15, x + bw * 0.85, S * 0.018):
                        if rnd.random() < 0.16:
                            d.rectangle([wx, wy, wx + S * 0.007, wy + S * 0.009],
                                        fill=(255, 214, 140, int(70 + rnd.random() * 110)))
            x += bw + S * rnd.random() * 0.01
    # 中間一棟最高的塔（一節一節往上）
    tx = W * 0.5
    seg_h = S * 0.06
    for k in range(6):
        w_ = S * (0.07 - k * 0.009)
        y1 = base - k * seg_h
        d.polygon([(tx - w_ / 2, y1), (tx + w_ / 2, y1), (tx + w_ * 0.42, y1 - seg_h), (tx - w_ * 0.42, y1 - seg_h)],
                  fill=(18, 16, 36, 255))
    d.rectangle([tx - S * 0.003, base - 6 * seg_h - S * 0.07, tx + S * 0.003, base - 6 * seg_h], fill=(18, 16, 36, 255))
    d.rectangle([tx - S * 0.03, base, tx + S * 0.03, H], fill=(18, 16, 36, 255))
    return im


_FW_COLS = [(255, 210, 90), (255, 90, 130), (120, 200, 255), (170, 255, 150), (220, 140, 255), (255, 150, 60)]


@_sc("煙火夜空")
def _fireworks(x: Ctx):
    """一張照片一發煙火：火箭衝上去 → 炸開（照片在中間亮起來）→ 字浮出。背景一直有小煙火。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["煙火夜空"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _skyline(W, H, x.seed % 5).copy()
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov, "RGBA")
    # 背景遠方的小煙火（一直放）
    for kk in range(5):
        per = 1.7 + kk * 0.37
        tt = (x.lt + kk * 0.9) % per
        rr = random.Random(int((x.lt + kk * 0.9) // per) * 17 + kk + x.seed)
        bx, by = W * (0.1 + rr.random() * 0.8), H * (0.15 + rr.random() * 0.35)
        if tt < 1.3:
            pp = _out(tt / 1.3)
            a = 1 - tt / 1.3
            col = _FW_COLS[rr.randrange(len(_FW_COLS))]
            R = S * 0.09 * pp
            for k in range(18):
                ang = k / 18 * 2 * math.pi
                px, py = bx + math.cos(ang) * R, by + math.sin(ang) * R + tt * tt * S * 0.03
                r = S * 0.004
                d.ellipse([px - r, py - r, px + r, py + r], fill=col + (int(200 * a),))
    k_ = min(1.0, seg / 2.8)
    t_up, t_boom = 0.55 * k_, 0.55 * k_
    cx = W / 2 + (-1 if i % 2 else 1) * (W * 0.12 if land else 0)
    cy = H * (0.4 if land else 0.38)
    col = _FW_COLS[i % len(_FW_COLS)]
    if lt < t_up:                                    # 火箭往上衝，尾巴火花
        p = _out(lt / t_up)
        ry = H * 0.92 + (cy - H * 0.92) * p
        for k in range(10):
            ty_ = ry + k * S * 0.012
            r = S * 0.006 * (1 - k / 10)
            d.ellipse([cx - r, ty_ - r, cx + r, ty_ + r], fill=(255, 230, 170, int(240 * (1 - k / 10))))
    im.alpha_composite(ov)
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))          # 主煙火畫在照片上面
    d = ImageDraw.Draw(ov, "RGBA")
    if lt >= t_up:
        tb = lt - t_boom
        pb = _out(min(1.0, tb / 0.9))
        a = max(0.0, 1 - tb / 2.4)
        R = S * (0.62 if land else 0.6) * pb
        rr = random.Random(x.seed + i * 29)
        # 兩層火花：外圈長尾、內圈小點，慢慢往下掉
        for ring, (cnt, rk, sz) in enumerate(((48, 1.0, 0.007), (30, 0.62, 0.005))):
            for k in range(cnt):
                ang = k / cnt * 2 * math.pi + ring * 0.1
                rk2 = rk * (0.92 + rr.random() * 0.16)
                fall = tb * tb * S * 0.025
                px, py = cx + math.cos(ang) * R * rk2, cy + math.sin(ang) * R * rk2 + fall
                qx, qy = cx + math.cos(ang) * R * rk2 * 0.8, cy + math.sin(ang) * R * rk2 * 0.8 + fall * 0.8
                c_ = col if ring == 0 else (255, 245, 220)
                tw = 0.6 + 0.4 * math.sin(x.lt * 30 + k)
                d.line([(qx, qy), (px, py)], fill=c_ + (int(160 * a * tw),), width=max(1, int(S * 0.003)))
                r = S * sz
                d.ellipse([px - r, py - r, px + r, py + r], fill=c_ + (int(255 * a * tw),))
        # 炸開那一下的閃光
        if tb < 0.25:
            fl = _glow_sprite(int(S * 0.25), (255, 240, 210))
            _ac(ov, _fade(fl, 1 - tb / 0.25), int(cx - fl.width / 2), int(cy - fl.height / 2))
    # 照片：炸開後在中間亮起來（圓角卡片，外圈發光）
    if lt >= t_boom + 0.2:
        tb = lt - t_boom - 0.2
        pa = _out(min(1.0, tb / 0.5))
        if land:
            pw = int(min(W * 0.44, H * 0.56 * 4 / 3)); ph_ = int(pw * 0.75)
        else:
            pw = int(W * 0.7); ph_ = int(pw * 1.2)
        sc_ = 0.6 + 0.4 * _back(pa, 1.3)
        pw_, ph2 = max(8, int(pw * sc_)), max(8, int(ph_ * sc_))
        gl = _glow_sprite(int(max(pw_, ph2) * 0.75), col)
        _ac(im, _fade(gl, 0.5 * pa), int(cx - gl.width / 2), int(cy - gl.height / 2))
        card = _round_img(x.img(i, pw_, ph2), S * 0.02)
        bd = Image.new("RGBA", (pw_ + 6, ph2 + 6), (0, 0, 0, 0))
        ImageDraw.Draw(bd).rounded_rectangle([0, 0, pw_ + 5, ph2 + 5], radius=S * 0.022, fill=(255, 236, 190, 255))
        bd.alpha_composite(card, (3, 3))
        if pa < 0.99:
            bd = _fade(bd, pa)
        _drop(im, bd, cx, cy, 0, 0.0)
        a = _out((tb - 0.35) / 0.45)
        if a > 0:
            line = ps[i % len(ps)]
            fs = _fit(line, _k(line, "serif"), W * 0.8, S * 0.11)
            ty = min(H * 0.86 - fs * 0.6, cy + ph_ / 2 + fs * 0.9)
            _text(im, (W / 2, ty + (1 - a) * S * 0.03), line, fs, (255, 222, 130), _k(line, "serif"),
                  stroke=max(1, fs // 16), stroke_fill=(120, 60, 10), alpha=int(255 * a))
    im.alpha_composite(ov)
    return _np(im)


# ================================================================ v3.14 畢業紀念冊
SCENES.update({
    "畢業紀念冊": (5, "畢業快樂|友誼長存|前程似錦|不要忘了我|{year} 畢業",
              "木桌上的畢業紀念冊：左頁四格小照片貼著膠帶，右頁大照片一張張換，旁邊用麥克筆一筆一筆寫上留言、畫星星（畢業、同學會、班遊；字：一張一句留言）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _doodle_star(d, cx, cy, r, col, w, u=1.0):
    """手畫星星（五角星一筆畫，u = 畫到多少 0~1）。"""
    pts = [(cx + r * math.sin(k * 4 * math.pi / 5), cy - r * math.cos(k * 4 * math.pi / 5)) for k in range(6)]
    seg = _partial(pts, u)
    if len(seg) > 1:
        d.line(seg, fill=col, width=w, joint="curve")


@_sc("畢業紀念冊")
def _yearbook(x: Ctx):
    """一張照片一頁留言：書本攤開，左頁小照片牆、右頁大照片，麥克筆留言一筆一筆寫出來。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["畢業紀念冊"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = Image.fromarray(_wood(W, H, 5)).convert("RGBA")
    # 書（攤開）：橫式左右兩頁、直式上下兩頁
    if land:
        bw, bh = int(W * 0.9), int(H * 0.86)
    else:
        bw, bh = int(W * 0.9), int(H * 0.86)
    bx, by = (W - bw) // 2, (H - bh) // 2
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rectangle([bx + S * 0.01, by + S * 0.02, bx + bw + S * 0.01, by + bh + S * 0.02], fill=(0, 0, 0, 110))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(S * 0.015)))
    d = ImageDraw.Draw(im, "RGBA")
    d.rounded_rectangle([bx - S * 0.012, by - S * 0.012, bx + bw + S * 0.012, by + bh + S * 0.012], radius=S * 0.012,
                        fill=(26, 52, 98, 255))                   # 深藍封面邊
    paper = Image.fromarray(_paper(bw, bh, (248, 244, 232), 9, 5)).convert("RGBA")
    pd_ = _dr(paper)
    # 中間書溝陰影
    if land:
        for k in range(18):
            a = int(60 * (1 - k / 18))
            pd_.line([(bw / 2 - k, 0), (bw / 2 - k, bh)], fill=(90, 70, 40, a))
            pd_.line([(bw / 2 + k, 0), (bw / 2 + k, bh)], fill=(90, 70, 40, a))
    else:
        for k in range(18):
            a = int(60 * (1 - k / 18))
            pd_.line([(0, bh / 2 - k), (bw, bh / 2 - k)], fill=(90, 70, 40, a))
            pd_.line([(0, bh / 2 + k), (bw, bh / 2 + k)], fill=(90, 70, 40, a))
    im.alpha_composite(paper, (bx, by))
    # 頁面區域
    if land:
        pa = (bx + bw * 0.04, by + bh * 0.06, bx + bw * 0.46, by + bh * 0.94)       # 小照片牆
        pb = (bx + bw * 0.54, by + bh * 0.06, bx + bw * 0.96, by + bh * 0.94)       # 大照片＋留言
    else:
        pb = (bx + bw * 0.06, by + bh * 0.03, bx + bw * 0.94, by + bh * 0.47)
        pa = (bx + bw * 0.06, by + bh * 0.53, bx + bw * 0.94, by + bh * 0.97)
    # 頁首「Class of 年」
    ttl = "Class of " + str(__import__("datetime").date.today().year)
    if land:
        fs = int(S * 0.045)
        _text(im, ((pa[0] + pa[2]) / 2, pa[1] + fs * 0.6), ttl, fs, (26, 52, 98), "script", shadow=False)
        gy0 = pa[1] + fs * 1.5
    else:
        fs = int(S * 0.06)
        _text(im, ((pa[0] + pa[2]) / 2, pa[1] + fs * 0.55), ttl, fs, (26, 52, 98), "script", shadow=False)
        gy0 = pa[1] + fs * 1.3
    # 左頁（直式下半）：2×2 小照片，名字標籤用手寫
    gw, gh = pa[2] - pa[0], pa[3] - gy0
    cols, rows = 2, 2
    cw_ = gw / cols
    ch_ = gh / rows
    for k in range(4):
        r_, c_ = divmod(k, cols)
        idx = (i + 1 + k) % len(x.media)
        tw = int(min(cw_ * 0.78, ch_ * 0.7 * 4 / 3))
        th = int(tw * 0.75)
        ccx = pa[0] + cw_ * (c_ + 0.5)
        ccy = gy0 + ch_ * (r_ + 0.42)
        bd = max(2, int(S * 0.006))
        card = _card_img(x.img(idx, tw, th), bd)
        ang = ((k * 37 + x.seed) % 7 - 3) * 0.8
        _drop(im, card, ccx, ccy, ang, 0.3)
        tape = Image.new("RGBA", (int(tw * 0.3), int(th * 0.13)), (240, 225, 150, 190))
        _drop(im, tape, ccx, ccy - th / 2 - bd, ang + 3, 0)
    # 右頁（直式上半）：大照片
    big_w = int(min((pb[2] - pb[0]) * 0.86, (pb[3] - pb[1]) * 0.66 * 4 / 3))
    big_h = int(big_w * 0.75)
    bcx = (pb[0] + pb[2]) / 2
    bcy = pb[1] + (pb[3] - pb[1]) * 0.4
    pin = _back(min(1.0, lt / 0.45), 1.3)
    bd = max(3, int(S * 0.01))
    card = _card_img(x.img(i, big_w, big_h), bd)
    if pin < 0.999:
        sc = max(0.05, 0.7 + 0.3 * pin)
        card = card.resize((max(2, int(card.width * sc)), max(2, int(card.height * sc))), Image.BILINEAR)
        card = _fade(card, min(1.0, lt / 0.25))
    _drop(im, card, bcx, bcy, -1.5, 0.35)
    # 麥克筆留言：一個字一個字寫出來＋手畫星星、愛心
    line = ps[i % len(ps)]
    k_ = min(1.0, seg * 0.6 / 1.6)
    t_w = 0.35 * k_
    u = max(0.0, min(1.0, (lt - t_w) / (1.0 * k_)))
    nch = int(round(len(line) * u))
    ink = [(214, 40, 60), (30, 90, 200), (20, 140, 90), (150, 60, 190)][i % 4]
    if nch > 0:
        shown = line[:nch]
        fs = _fit(line, _k(line, "marker"), (pb[2] - pb[0]) * 0.86, (pb[3] - pb[1]) * 0.14)
        ty = bcy + big_h / 2 + (pb[3] - bcy - big_h / 2) * 0.5
        # 寫一半時文字靠左對齊到最後的位置（不要跳來跳去）：先量整句寬度
        f = _font(_k(line, "marker"), fs)
        full_w = ImageDraw.Draw(Image.new("L", (4, 4))).textlength(line, font=f)
        lay = Image.new("RGBA", (int(full_w + fs), int(fs * 1.8)), (0, 0, 0, 0))
        _text(lay, (fs / 2, lay.height / 2), shown, fs, ink, _k(line, "marker"), anchor="lm", shadow=False)
        lay = lay.rotate(-3, expand=True, resample=Image.BILINEAR)
        _ac(im, lay, int(bcx - lay.width / 2), int(ty - lay.height / 2))
    us = max(0.0, min(1.0, (lt - t_w - 1.0 * k_) / 0.4))
    if us > 0:
        d = ImageDraw.Draw(im, "RGBA")
        r = S * 0.03
        sx, sy = bcx + big_w / 2 - r * 0.2, bcy - big_h / 2 - r * 0.1
        _doodle_star(d, sx, sy, r, ink + (255,), max(2, int(S * 0.005)), us)
        if us >= 1:
            hp = _heart_poly(bcx - big_w / 2 + r * 0.3, bcy + big_h / 2 - r * 0.2, r * 0.7)
            d.line(hp + [hp[0]], fill=ink + (255,), width=max(2, int(S * 0.005)))
    return _np(im)


# ================================================================ v3.15 母親節康乃馨、金牌老爸
SCENES.update({
    "康乃馨花束": (5, "媽媽我愛您|謝謝您的愛|母親節快樂|永遠是您的寶貝|{year} 母親節",
              "粉紅色的母親節：愛心相框裡照片一張張換，兩邊康乃馨花束輕輕搖，花瓣飄下來，手寫祝福一句一句出現（母親節、感謝媽媽、阿嬤；字：一張一句）"),
    "金牌老爸": (5, "全世界最棒的爸爸|謝謝您 爸爸|父親節快樂|您是我的英雄|{year} 父親節",
             "金色光芒裡一面大金牌擺盪進來，照片在金牌中間，彩帶飄、星星閃，下面緞帶寫著祝福（父親節、最棒的老師、得獎、表揚；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


@lru_cache(maxsize=12)
def _carnation(r, hue):
    """一朵康乃馨（RGBA）：皺皺的花瓣一圈一圈往內，越裡面越深。hue 0 粉紅、1 紅、2 淡粉。"""
    r = max(6, int(r))
    base = [((255, 150, 180), (235, 80, 125)), ((235, 60, 80), (170, 20, 45)), ((255, 200, 215), (240, 130, 165))][hue % 3]
    q = 3                                       # 先畫大再縮小（邊緣平滑）
    R = r * q
    im = Image.new("RGBA", (R * 2 + 4, R * 2 + 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = R + 2
    rnd = random.Random(r * 7 + hue)
    for L in range(4):
        rr = R * (1.0 - L * 0.22)
        k = L / 3
        col = tuple(int(base[0][j] * (1 - k) + base[1][j] * k) for j in range(3))
        n = 14 - L * 2
        for m in range(n):
            a = m / n * 2 * math.pi + L * 0.4
            pr = rr * (0.34 + rnd.random() * 0.08)
            px, py = c + math.cos(a) * (rr - pr), c + math.sin(a) * (rr - pr)
            # 花瓣邊緣鋸齒（康乃馨的皺邊）
            pts = []
            for s in range(18):
                b = s / 18 * 2 * math.pi
                j = pr * (1 + (0.16 if s % 2 else -0.04))
                pts.append((px + math.cos(b) * j, py + math.sin(b) * j))
            d.polygon(pts, fill=col + (255,))
            d.line(pts + [pts[0]], fill=tuple(max(0, v - 35) for v in col) + (120,), width=max(1, q))
    im = im.resize((r * 2 + 2, r * 2 + 2), Image.LANCZOS)
    return im


@lru_cache(maxsize=6)
def _bouquet(S, flip):
    """康乃馨花束（RGBA）：牛皮紙包裝、綠葉、緞帶蝴蝶結。flip=True 左右相反。"""
    w, h = int(S * 0.42), int(S * 0.56)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = w * 0.5
    # 葉子
    for a, L in ((-1.1, 0.62), (-0.6, 0.7), (-0.2, 0.74), (0.25, 0.72), (0.65, 0.7), (1.1, 0.6)):
        bx, by = cx, h * 0.55
        tx, ty = bx + math.sin(a) * h * L * 0.75, by - math.cos(a) * h * L * 0.75
        nx, ny = (ty - by) * 0.18, -(tx - bx) * 0.18
        mx, my = (bx + tx) / 2, (by + ty) / 2
        d.polygon([(bx, by), (mx + nx, my + ny), (tx, ty), (mx - nx, my - ny)], fill=(70, 140, 70, 255))
        d.line([(bx, by), (tx, ty)], fill=(45, 100, 50, 255), width=max(1, int(S * 0.003)))
    # 花
    # 滿天星（白色小花點）
    rnd = random.Random(int(S) + 11)
    for _ in range(60):
        a = (rnd.random() - 0.5) * 2.4
        L = h * (0.2 + rnd.random() * 0.33)
        sx, sy = cx + math.sin(a) * L, h * 0.52 - math.cos(a) * L
        rr = S * (0.004 + rnd.random() * 0.004)
        d.ellipse([sx - rr, sy - rr, sx + rr, sy + rr], fill=(255, 255, 255, 235))
    spots = [(0.5, 0.15, 0.085, 0), (0.29, 0.22, 0.08, 1), (0.71, 0.21, 0.08, 2), (0.4, 0.32, 0.085, 2),
             (0.62, 0.31, 0.08, 0), (0.18, 0.37, 0.07, 0), (0.83, 0.36, 0.07, 1), (0.5, 0.43, 0.08, 1),
             (0.3, 0.44, 0.07, 1), (0.7, 0.44, 0.07, 2)]
    for fx_, fy_, fr, hue in spots:
        fl = _carnation(int(S * fr), hue)
        im.alpha_composite(fl, (int(w * fx_ - fl.width / 2), int(h * fy_ - fl.height / 2)))
    # 包裝紙（牛皮紙三角錐）
    d = ImageDraw.Draw(im)
    top = h * 0.46
    d.polygon([(w * 0.08, top), (w * 0.92, top), (cx + w * 0.07, h * 0.98), (cx - w * 0.07, h * 0.98)], fill=(214, 176, 128, 255))
    d.polygon([(w * 0.08, top), (cx, top + h * 0.06), (cx - w * 0.07, h * 0.98)], fill=(196, 156, 108, 255))
    d.polygon([(w * 0.92, top), (cx, top + h * 0.06), (cx + w * 0.07, h * 0.98)], fill=(226, 190, 144, 255))
    # 緞帶蝴蝶結
    by_ = h * 0.72
    rb = S * 0.05
    rcol = (230, 70, 110, 255)
    d.polygon([(cx, by_), (cx - rb * 1.4, by_ - rb * 0.7), (cx - rb * 1.4, by_ + rb * 0.7)], fill=rcol)
    d.polygon([(cx, by_), (cx + rb * 1.4, by_ - rb * 0.7), (cx + rb * 1.4, by_ + rb * 0.7)], fill=rcol)
    d.polygon([(cx - rb * 0.2, by_), (cx - rb * 0.7, by_ + rb * 1.6), (cx - rb * 0.2, by_ + rb * 1.4)], fill=(200, 50, 90, 255))
    d.polygon([(cx + rb * 0.2, by_), (cx + rb * 0.7, by_ + rb * 1.6), (cx + rb * 0.2, by_ + rb * 1.4)], fill=(200, 50, 90, 255))
    d.ellipse([cx - rb * 0.35, by_ - rb * 0.35, cx + rb * 0.35, by_ + rb * 0.35], fill=(250, 110, 150, 255))
    if flip:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    return im


@lru_cache(maxsize=4)
def _pink_bg(W, H):
    """粉紅漸層＋散景小光點（固定，快取）。"""
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    top = np.array([255, 228, 236], np.float32)
    bot = np.array([250, 196, 214], np.float32)
    a = (top * (1 - yy) + bot * yy) * np.ones((1, W, 1), np.float32)
    im = Image.fromarray(a.astype(np.uint8)).convert("RGBA")
    S = min(W, H)
    rnd = random.Random(5)
    for _ in range(26):
        g = _glow_sprite(S * (0.03 + rnd.random() * 0.06), (255, 255, 255))
        g = _fade(g, 0.35 + rnd.random() * 0.4)
        im.alpha_composite(g, (int(rnd.random() * W - g.width / 2) % max(1, W - g.width), int(rnd.random() * H * 0.9) % max(1, H - g.height)))
    return im


def _heart_img(img, border):
    """照片裁成愛心（白邊）。"""
    h, w = img.shape[:2]
    q = 2
    m = Image.new("L", (w * q, h * q), 0)
    pts = _heart_poly(w * q / 2, h * q * 0.47, w * q * 0.5, 80)
    ImageDraw.Draw(m).polygon(pts, fill=255)
    m = m.resize((w, h), Image.LANCZOS)
    pic = Image.fromarray(img).convert("RGBA")
    pic.putalpha(m)
    out = Image.new("RGBA", (w + border * 2, h + border * 2), (0, 0, 0, 0))
    big = m.resize((w + border * 2, h + border * 2), Image.LANCZOS)
    wh = Image.new("RGBA", out.size, (255, 255, 255, 255))
    wh.putalpha(big)
    out.alpha_composite(wh)
    out.alpha_composite(pic, (border, border))
    return out


@_sc("康乃馨花束")
def _carnations(x: Ctx):
    """一張照片一句話：愛心相框跳進來、照片慢慢推近，兩邊花束搖，花瓣往下飄，手寫字一句一句淡入。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["康乃馨花束"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _pink_bg(W, H).copy()
    # 愛心相框
    hs = int(S * (0.68 if land else 0.8))
    hcx, hcy = W / 2, H * (0.44 if land else 0.4)
    pop = _back(min(1.0, lt / 0.5), 1.4) if i == 0 else 1.0
    beat = 1 + 0.015 * math.sin(x.lt * 2 * math.pi / max(0.3, x.beat * 2))
    sz = max(8, int(hs * max(0.05, pop) * beat))
    z = 1.04 + 0.06 * q
    pic = x.img(i, int(sz * z), int(sz * z))
    o = (pic.shape[0] - sz) // 2
    pic = np.ascontiguousarray(pic[o:o + sz, o:o + sz])
    if i > 0 and lt < 0.4:                      # 換照片：舊的淡出
        prev = x.img(i - 1, sz, sz)
        a = _e(lt / 0.4)
        pic = (pic.astype(np.float32) * a + prev.astype(np.float32) * (1 - a)).astype(np.uint8)
    bd = max(3, int(S * 0.014))
    hm = _heart_img(pic, bd)
    _drop(im, hm, hcx, hcy, 0, 0.35)
    # 花束（左右下角，輕輕搖）
    for side in (0, 1):
        b = _bouquet(int(S * (0.95 if land else 0.82)), bool(side))
        ang = math.sin(x.lt * 1.6 + side * 1.3) * 2.2
        r = b.rotate(ang, expand=True, resample=Image.BILINEAR)
        bx_ = W * (0.12 if land else 0.14) if side == 0 else W * (0.88 if land else 0.86)
        by_ = H - r.height * 0.42
        _ac(im, r, int(bx_ - r.width / 2), int(by_ - r.height / 2))
    # 飄落花瓣
    d = _dr(im)
    rnd = random.Random(x.seed)
    for k in range(22):
        sp = 0.08 + rnd.random() * 0.1
        px = (rnd.random() * W + math.sin(x.lt * 1.3 + k) * S * 0.04)
        py = ((rnd.random() + x.lt * sp) % 1.15 - 0.08) * H
        pr = S * (0.007 + rnd.random() * 0.008)
        rot = x.lt * 2 + k
        dx, dy = math.cos(rot) * pr, math.sin(rot) * pr * 0.55
        col = [(240, 90, 130), (255, 160, 190), (225, 50, 80)][k % 3]
        d.ellipse([px - abs(dx) - pr * 0.4, py - abs(dy) - pr * 0.3, px + abs(dx) + pr * 0.4, py + abs(dy) + pr * 0.3],
                  fill=col + (210,))
    # 手寫祝福
    line = ps[i % len(ps)]
    a = min(1.0, max(0.0, (lt - 0.35) / 0.5))
    if a > 0:
        maxw = W * (0.56 if land else 0.66)
        ty = H * (0.9 if land else 0.715)
        fs = _fit(line, _k(line, "hand"), maxw, S * (0.1 if land else 0.095))
        dy = (1 - _out(a)) * S * 0.03
        _text(im, (W / 2, ty + dy), line, fs, (205, 40, 95), _k(line, "hand"), stroke=max(2, fs // 12),
              stroke_fill=(255, 255, 255), shadow=True, alpha=int(255 * a))
    return _np(im)


@lru_cache(maxsize=4)
def _medal_parts(R):
    """金牌（RGBA，直徑 2R）：外圈齒輪狀金邊、內圈凹槽、上面一圈星星。照片另外貼在中間。"""
    q = 2
    RR = R * q
    sz = RR * 2 + 4
    im = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = sz / 2
    # 外圈鋸齒（勳章邊）
    pts = []
    for k in range(72):
        a = k / 72 * 2 * math.pi
        rr = RR * (1.0 if k % 2 == 0 else 0.94)
        pts.append((c + math.cos(a) * rr, c + math.sin(a) * rr))
    d.polygon(pts, fill=(196, 140, 30, 255))
    # 金色漸層圓（亮的在左上）
    yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32)
    g = np.clip(((xx - c * 0.6) * -0.5 + (yy - c * 0.6) * -0.7) / RR * 0.5 + 0.6, 0, 1)
    gold = np.stack([200 + 55 * g, 150 + 70 * g, 30 + 60 * g, np.zeros_like(g)], -1)
    dist = np.sqrt((xx - c) ** 2 + (yy - c) ** 2)
    gold[..., 3] = np.where(dist < RR * 0.9, 255, 0)
    im.alpha_composite(Image.fromarray(gold.astype(np.uint8), "RGBA"))
    d = ImageDraw.Draw(im)
    d.ellipse([c - RR * 0.9, c - RR * 0.9, c + RR * 0.9, c + RR * 0.9], outline=(150, 100, 20, 255), width=int(RR * 0.02))
    d.ellipse([c - RR * 0.7, c - RR * 0.7, c + RR * 0.7, c + RR * 0.7], fill=(150, 100, 20, 255))   # 照片底
    # 一圈小星星
    for k in range(12):
        a = k / 12 * 2 * math.pi - math.pi / 2
        sx, sy = c + math.cos(a) * RR * 0.8, c + math.sin(a) * RR * 0.8
        sp = _star5(sx, sy, RR * 0.055, RR * 0.023)
        d.polygon(sp, fill=(255, 240, 170, 255))
    return im.resize((R * 2 + 2, R * 2 + 2), Image.LANCZOS)


@lru_cache(maxsize=4)
def _medal_theta(W, H, cx, cy):
    """每個像素對 (cx, cy) 的角度（度，float32，快取）。"""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    return (np.degrees(np.arctan2(yy - cy, xx - cx)) % 360.0).astype(np.float32)


@_sc("金牌老爸")
def _medal_dad(x: Ctx):
    """金牌擺盪進來、照片在中間，光芒慢慢轉，彩帶飄，下面緞帶寫字（一張照片一句）。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["金牌老爸"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    # 背景：深藍漸層＋轉動光芒
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    bg = (np.array([24, 44, 96], np.float32) * (1 - yy) + np.array([10, 20, 52], np.float32) * yy) * np.ones((1, W, 1), np.float32)
    R = int(S * (0.3 if land else 0.36))
    mcx, mcy = W / 2, H * (0.47 if land else 0.43)
    # 放射光：直接用角度算（以前轉一張比畫面大很多的圖，很慢）
    ph_ = (_medal_theta(W, H, round(mcx, 1), round(mcy, 1)) + x.lt * 6) % 15.0
    a_ = np.clip((3.75 - np.abs(ph_ - 3.75)) / 0.35 + 0.5, 0, 1) * (70 / 255)
    a_ = a_[..., None]
    bg = bg * (1 - a_) + np.array((70, 120, 220), np.float32) * a_
    im = Image.fromarray(bg.astype(np.uint8)).convert("RGBA")
    g = _glow_sprite(R * 1.6, (255, 220, 120))
    _ac(im, _fade(g, 0.55), int(mcx - g.width / 2), int(mcy - g.height / 2))
    # 掛帶（從上面兩條紅藍緞帶接到金牌）
    d = _dr(im)
    swing = math.sin(x.lt * 2.2) * (6.0 * math.exp(-lt * 1.2) + 1.2)          # 每張剛換的時候擺比較大
    drop = 1.0 if i > 0 else _out(min(1.0, lt / 0.6))
    top_y = -S * 0.05
    my = top_y + (mcy - top_y) * drop
    ang = math.radians(swing)
    px = mcx + math.sin(ang) * (my - top_y) * 0.15
    rw = R * 0.32
    for sgn, col in ((-1, (200, 40, 50, 255)), (1, (30, 80, 190, 255))):
        x0 = mcx + sgn * R * 0.9
        d.polygon([(x0 - rw / 2, top_y), (x0 + rw / 2, top_y), (px + sgn * rw * 0.1 + rw / 2, my - R * 0.85),
                   (px + sgn * rw * 0.1 - rw / 2, my - R * 0.85)], fill=col)
    # 金牌＋照片
    med = _medal_parts(R).copy()
    pr = int(R * 0.68)
    pic = x.img(i, pr * 2, pr * 2)
    if i > 0 and lt < 0.35:
        prev = x.img(i - 1, pr * 2, pr * 2)
        a = _e(lt / 0.35)
        pic = (pic.astype(np.float32) * a + prev.astype(np.float32) * (1 - a)).astype(np.uint8)
    ci = _circle_img(pic)
    med.alpha_composite(ci, (med.width // 2 - pr, med.height // 2 - pr))
    # 亮光一閃（每張照片剛出現時從左上掃到右下）
    sw = (lt - 0.3) / 0.6
    if 0 < sw < 1:
        sh = Image.new("L", med.size, 0)
        sd = ImageDraw.Draw(sh)
        k = -med.width + sw * med.width * 2.4
        sd.polygon([(k, 0), (k + med.width * 0.18, 0), (k + med.width * 0.18 + med.height * 0.6, med.height),
                    (k + med.height * 0.6, med.height)], fill=150)
        sh = Image.fromarray(np.minimum(np.asarray(sh), np.asarray(med.split()[3])))
        wl = Image.new("RGBA", med.size, (255, 255, 240, 0))
        wl.putalpha(sh)
        med.alpha_composite(wl)
    _drop(im, med, px, my, -swing, 0.45)
    # 閃爍星星
    d = _dr(im)
    rnd = random.Random(x.seed + 3)
    for k in range(16):
        sx, sy = rnd.random() * W, rnd.random() * H * 0.95
        tw = 0.5 + 0.5 * math.sin(x.lt * (2 + rnd.random() * 3) + k)
        rs = S * (0.008 + rnd.random() * 0.012) * tw
        if rs > 1:
            d.polygon(_star5(sx, sy, rs, rs * 0.42), fill=(255, 235, 160, int(220 * tw)))
    # 飄的彩帶
    for k in range(18):
        px_ = (rnd.random() * W + math.sin(x.lt + k) * S * 0.03)
        py_ = ((rnd.random() + x.lt * (0.07 + rnd.random() * 0.06)) % 1.1 - 0.05) * H
        r_ = S * 0.012
        rot = x.lt * 4 + k
        dx, dy = math.cos(rot) * r_, math.sin(rot) * r_ * 0.4
        c = [(255, 210, 60), (240, 80, 80), (90, 160, 255), (255, 255, 255)][k % 4]
        d.polygon([(px_ - dx, py_ - dy - r_ * 0.3), (px_ + dx, py_ + dy - r_ * 0.3), (px_ + dx, py_ + dy + r_ * 0.3),
                   (px_ - dx, py_ - dy + r_ * 0.3)], fill=c + (220,))
    # 下面的緞帶橫幅＋字
    line = ps[i % len(ps)]
    a = min(1.0, max(0.0, (lt - 0.25) / 0.45))
    if a > 0:
        bw = W * (0.66 if land else 0.72)
        bh = S * (0.12 if land else 0.13)
        by_ = H * (0.88 if land else 0.76)
        sc = 0.6 + 0.4 * _back(a, 1.5)
        bw2, bh2 = bw * sc, bh * sc
        bx0 = W / 2 - bw2 / 2
        ban = Image.new("RGBA", (int(bw2 + bh2 * 1.6), int(bh2 * 1.5)), (0, 0, 0, 0))
        bd_ = ImageDraw.Draw(ban)
        off = bh2 * 0.8
        tail = (160, 25, 35, int(255 * a))
        bd_.polygon([(0, bh2 * 0.35), (off + bh2 * 0.2, bh2 * 0.35), (off + bh2 * 0.2, bh2 * 1.35), (0, bh2 * 1.35),
                     (bh2 * 0.35, bh2 * 0.85)], fill=tail)
        e = ban.width
        bd_.polygon([(e, bh2 * 0.35), (e - off - bh2 * 0.2, bh2 * 0.35), (e - off - bh2 * 0.2, bh2 * 1.35), (e, bh2 * 1.35),
                     (e - bh2 * 0.35, bh2 * 0.85)], fill=tail)
        bd_.rectangle([off, 0, e - off, bh2], fill=(210, 40, 50, int(255 * a)))
        bd_.line([(off, bh2 * 0.1), (e - off, bh2 * 0.1)], fill=(255, 210, 90, int(255 * a)), width=max(1, int(bh2 * 0.04)))
        bd_.line([(off, bh2 * 0.9), (e - off, bh2 * 0.9)], fill=(255, 210, 90, int(255 * a)), width=max(1, int(bh2 * 0.04)))
        _ac(im, ban, int(bx0 - off), int(by_ - bh2 / 2))
        fs = _fit(line, _k(line), bw2 * 0.84, bh2 * 0.62)
        _text(im, (W / 2, by_), line, fs, (255, 236, 170), _k(line), stroke=max(1, fs // 16), stroke_fill=(120, 20, 20),
              shadow=False, alpha=int(255 * a))
    return _np(im)


# ================================================================ v3.15 中秋賞月
SCENES.update({
    "中秋賞月": (5, "中秋節快樂|月圓人團圓|花好月圓|但願人長久|{year} 中秋",
             "中秋夜空：大大的滿月裡照片一張張浮現，雲慢慢飄過月亮，桂花枝、盤子上的月餅，金色字一句一句亮起來（中秋、團圓、家庭聚會；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


@lru_cache(maxsize=4)
def _moon_sky(W, H):
    """中秋夜空：深藍漸層、星星（快取）。"""
    im = Image.fromarray(_night_bg(W, H, (10, 16, 46), (34, 40, 86))).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    rnd = random.Random(W * 3 + H)
    S = min(W, H)
    for _ in range(int(W * H / 5000) + 30):
        sx, sy = rnd.random() * W, rnd.random() * H * 0.8
        r = S * 0.002 * (0.5 + rnd.random())
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 255, 235, int(80 + 140 * rnd.random())))
    return im


@lru_cache(maxsize=4)
def _moon_disk(R):
    """滿月（RGBA，半徑 R）：淡黃、柔和的坑洞。"""
    sz = R * 2 + 2
    yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32)
    c = sz / 2
    dist = np.sqrt((xx - c) ** 2 + (yy - c) ** 2) / R
    shade = 1 - 0.18 * np.clip(dist, 0, 1) ** 2
    rnd = np.random.RandomState(7)
    tex = np.zeros((sz, sz), np.float32)
    for _ in range(14):
        cx_, cy_ = rnd.uniform(0.25, 0.75) * sz, rnd.uniform(0.25, 0.75) * sz
        r_ = rnd.uniform(0.06, 0.22) * R
        tex += np.exp(-(((xx - cx_) ** 2 + (yy - cy_) ** 2) / (2 * r_ * r_))) * rnd.uniform(0.04, 0.12)
    col = np.stack([255 * (shade - tex * 0.9), 240 * (shade - tex), 190 * (shade - tex * 1.2)], -1)
    a = np.clip((1 - dist) * R, 0, 1) * 255
    out = np.dstack([np.clip(col, 0, 255), a]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


@lru_cache(maxsize=6)
def _cloud_img(w, seed):
    """一朵扁扁的雲（RGBA，白藍色半透明）。"""
    h = int(w * 0.5)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    rnd = random.Random(seed)
    base = h * 0.66
    for k in range(6):
        cx = w * (0.22 + 0.56 * k / 5)
        r = h * (0.17 + rnd.random() * 0.06) * (1.45 if 2 <= k <= 3 else 1.0)
        d.ellipse([cx - r * 1.2, base - r * 1.6, cx + r * 1.2, base + r * 0.4], fill=(200, 210, 240, 255))
    d.rounded_rectangle([w * 0.12, base - h * 0.12, w * 0.88, base + h * 0.06], radius=h * 0.09, fill=(200, 210, 240, 255))
    im = im.filter(ImageFilter.GaussianBlur(max(1, h * 0.06)))
    return _fade(im, 0.55)


@lru_cache(maxsize=6)
def _mooncake_plate(S):
    """盤子上的三個月餅（RGBA）。"""
    w, h = int(S * 0.5), int(S * 0.3)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([w * 0.02, h * 0.55, w * 0.98, h * 0.98], fill=(235, 235, 240, 255))           # 盤子
    d.ellipse([w * 0.08, h * 0.6, w * 0.92, h * 0.93], fill=(250, 250, 252, 255))
    d.ellipse([w * 0.06, h * 0.58, w * 0.94, h * 0.95], outline=(70, 110, 190, 255), width=max(1, int(S * 0.004)))
    for cx, cy, r in ((0.3, 0.6, 0.17), (0.7, 0.6, 0.17), (0.5, 0.45, 0.2)):
        cx, cy, r = w * cx, h * cy, w * r
        # 側面（厚度）
        d.ellipse([cx - r, cy - r * 0.42 + r * 0.22, cx + r, cy + r * 0.42 + r * 0.22], fill=(170, 100, 40, 255))
        d.rectangle([cx - r, cy, cx + r, cy + r * 0.22], fill=(170, 100, 40, 255))
        # 上面（花邊）
        pts = []
        for k in range(48):
            a = k / 48 * 2 * math.pi
            rr = r * (1.0 if k % 4 < 2 else 0.93)
            pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr * 0.42))
        d.polygon(pts, fill=(214, 146, 64, 255))
        d.ellipse([cx - r * 0.68, cy - r * 0.29, cx + r * 0.68, cy + r * 0.29], outline=(160, 92, 30, 255), width=max(1, int(r * 0.05)))
        d.ellipse([cx - r * 0.5, cy - r * 0.2, cx + r * 0.5, cy + r * 0.2], fill=(226, 160, 78, 255))
        d.line([(cx - r * 0.3, cy), (cx + r * 0.3, cy)], fill=(160, 92, 30, 255), width=max(1, int(r * 0.05)))
        d.line([(cx, cy - r * 0.13), (cx, cy + r * 0.13)], fill=(160, 92, 30, 255), width=max(1, int(r * 0.05)))
    return im


@lru_cache(maxsize=6)
def _osmanthus(S, flip):
    """桂花枝（RGBA）：深色枝條、綠葉、一簇簇小黃花。"""
    w, h = int(S * 0.5), int(S * 0.42)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    rnd = random.Random(int(S) + 3)
    main = [(0, h * 0.05), (w * 0.3, h * 0.18), (w * 0.62, h * 0.34), (w * 0.95, h * 0.42)]
    d.line(main, fill=(60, 40, 30, 255), width=max(2, int(S * 0.008)), joint="curve")
    for k in range(1, 4):
        bx, by = main[k]
        tx, ty = bx + w * 0.08, by + h * (0.3 + rnd.random() * 0.2)
        d.line([(bx, by), (tx, ty)], fill=(60, 40, 30, 255), width=max(1, int(S * 0.005)))
        for m in range(4):                                   # 葉子
            u = (m + 1) / 5
            lx, ly = bx + (tx - bx) * u, by + (ty - by) * u
            sgn = 1 if m % 2 else -1
            L = S * 0.045
            ex, ey = lx + sgn * L, ly - L * 0.2
            nx, ny = -(ey - ly) * 0.3, (ex - lx) * 0.3
            mx, my = (lx + ex) / 2, (ly + ey) / 2
            d.polygon([(lx, ly), (mx + nx, my + ny), (ex, ey), (mx - nx, my - ny)], fill=(46, 110, 60, 255))
        for _ in range(16):                                  # 小黃花
            u = rnd.random()
            fx_, fy_ = bx + (tx - bx) * u + (rnd.random() - 0.5) * S * 0.04, by + (ty - by) * u + (rnd.random() - 0.5) * S * 0.04
            r = S * 0.006
            d.ellipse([fx_ - r, fy_ - r, fx_ + r, fy_ + r], fill=(255, 196, 60, 255))
    if flip:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    return im


@_sc("中秋賞月")
def _moon_festival(x: Ctx):
    """一張照片一句：照片在滿月裡浮現（月亮花紋慢慢淡掉），雲飄過，桂花枝和月餅，金字淡入。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["中秋賞月"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _moon_sky(W, H).copy()
    R = int(S * (0.33 if land else 0.38))
    rise = _out(min(1.0, x.lt / 1.2))
    mcx, mcy = W / 2, H * (0.43 if land else 0.4) + (1 - rise) * S * 0.15
    # 月暈
    g = _glow_sprite(R * 1.9, (255, 225, 150))
    _ac(im, g, int(mcx - g.width / 2), int(mcy - g.height / 2))
    moon = _moon_disk(R).copy()
    # 照片在月亮裡：月亮花紋淡掉、照片浮出來（邊緣保留一圈月光）
    pr = int(R * 0.93)
    pic = x.img(i, pr * 2, pr * 2)
    if i > 0 and lt < 0.5:
        prev = x.img(i - 1, pr * 2, pr * 2)
        a = _e(lt / 0.5)
        pic = (pic.astype(np.float32) * a + prev.astype(np.float32) * (1 - a)).astype(np.uint8)
    show = _e(min(1.0, x.lt / 1.4))
    warm = (pic.astype(np.float32) * np.array([1.04, 1.0, 0.9], np.float32)).clip(0, 255).astype(np.uint8)
    ci = _circle_img(warm)
    yy, xx = np.ogrid[0:pr * 2, 0:pr * 2]
    dd = np.sqrt((xx - pr + 0.5) ** 2 + (yy - pr + 0.5) ** 2) / pr
    edge = np.clip((1 - dd) / 0.18, 0, 1)                    # 邊緣羽化成月光
    al = (np.asarray(ci.split()[3]).astype(np.float32) * edge * show).astype(np.uint8)
    ci.putalpha(Image.fromarray(al))
    moon.alpha_composite(ci, (moon.width // 2 - pr, moon.height // 2 - pr))
    _ac(im, moon, int(mcx - moon.width / 2), int(mcy - moon.height / 2))
    # 雲（兩朵，慢慢飄過月亮下緣）
    for k, (yy_, sp, wk) in enumerate(((0.62, 0.035, 0.9), (0.2, -0.025, 0.7))):
        cw = int(R * 2 * wk)
        cl = _cloud_img(cw, k + 1)
        cx_ = (((x.lt * sp + k * 0.5) % 1.4) - 0.2) * W
        cy_ = mcy - R + R * 2 * yy_
        _ac(im, cl, int(cx_ - cl.width / 2), int(cy_ - cl.height / 2))
    # 桂花枝（左上）、月餅（右下）
    br = _osmanthus(int(S * (1.35 if land else 1.2)), False)
    sway = math.sin(x.lt * 1.1) * 1.5
    brr = br.rotate(sway, expand=True, resample=Image.BILINEAR)
    _ac(im, brr, int(-S * 0.02), int(-S * 0.02))
    mc = _mooncake_plate(int(S * (1.15 if land else 1.2)))
    if land:
        _ac(im, mc, int(W - mc.width - S * 0.03), int(H - mc.height - S * 0.01))
    else:
        _ac(im, mc, int(W - mc.width - S * 0.02), int(H - mc.height - S * 0.03))
    # 飄落桂花
    d = _dr(im)
    rnd = random.Random(x.seed + 9)
    for k in range(18):
        px = rnd.random() * W + math.sin(x.lt + k) * S * 0.03
        py = ((rnd.random() + x.lt * (0.05 + rnd.random() * 0.05)) % 1.1 - 0.05) * H
        r = S * (0.004 + rnd.random() * 0.004)
        d.ellipse([px - r, py - r, px + r, py + r], fill=(255, 200, 80, 220))
    # 金字
    line = ps[i % len(ps)]
    a = min(1.0, max(0.0, (lt - 0.45) / 0.6))
    if a > 0:
        if land:
            ty, maxw, mh = H * 0.89, W * 0.5, S * 0.1
        else:
            ty, maxw, mh = H * 0.71, W * 0.8, S * 0.11
        fs = _fit(line, _k(line, "serif"), maxw, mh)
        _text(im, (W / 2, ty), line, fs, (255, 214, 120), _k(line, "serif"), stroke=max(1, fs // 18),
              stroke_fill=(90, 50, 10), shadow=True, alpha=int(255 * a))
    return _np(im)


# ================================================================ v3.15 教師節黑板
SCENES.update({
    "教室黑板": (4, "老師您辛苦了|謝謝老師|教師節快樂|一日為師 終身感謝",
             "教室的綠色黑板：照片用磁鐵吸在黑板上，粉筆一個字一個字寫出謝詞、畫星星和蘋果，粉筆灰飄（教師節、畢業、開學、補習班；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


@lru_cache(maxsize=4)
def _chalkboard(W, H):
    """黑板（不透明 RGBA，快取）：木框、深綠板面、擦過的粉筆痕、粉筆槽。"""
    S = min(W, H)
    im = Image.fromarray(_paper(W, H, (150, 104, 62), 4, 6)).convert("RGBA")      # 木頭牆框
    fw = int(S * 0.04)
    board = _paper_c(W - fw * 2, H - fw * 2, (38, 72, 56), 8, 5).astype(np.float32)
    rng = np.random.default_rng(3)                          # 擦過的白色痕跡（大片淡淡的）
    smear = np.zeros(board.shape[:2], np.float32)
    for _ in range(9):
        cx, cy = rng.uniform(0, board.shape[1]), rng.uniform(0, board.shape[0])
        rx, ry = rng.uniform(0.1, 0.3) * board.shape[1], rng.uniform(0.04, 0.1) * board.shape[0]
        yy, xx = np.ogrid[0:board.shape[0], 0:board.shape[1]]
        smear += np.exp(-(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2)) * rng.uniform(6, 14)
    board += smear[:, :, None]
    im.paste(Image.fromarray(np.clip(board, 0, 255).astype(np.uint8)), (fw, fw))
    d = ImageDraw.Draw(im)
    d.rectangle([fw - 2, fw - 2, W - fw + 1, H - fw + 1], outline=(100, 66, 36), width=max(2, int(S * 0.006)))
    # 粉筆槽＋粉筆＋板擦
    ty = H - fw - int(S * 0.012)
    d.rectangle([fw, ty, W - fw, H - fw + int(S * 0.012)], fill=(120, 80, 44))
    cw = S * 0.08
    for k, col in enumerate(((250, 250, 245), (250, 220, 90), (240, 120, 140))):
        x0 = W * 0.62 + k * cw * 1.3
        d.rounded_rectangle([x0, ty - S * 0.014, x0 + cw, ty], radius=S * 0.006, fill=col)
    ex = W * 0.2
    d.rectangle([ex, ty - S * 0.03, ex + S * 0.16, ty], fill=(60, 60, 70))
    d.rectangle([ex, ty - S * 0.03, ex + S * 0.16, ty - S * 0.018], fill=(200, 170, 110))
    return im


def _chalk_text(im, xy, text, size, col, alpha=255):
    """粉筆字：字有一點粗糙（用雜訊挖掉一些點）。"""
    f = _font("hand", size)
    probe = ImageDraw.Draw(Image.new("L", (4, 4)))
    l, t, r, b = probe.textbbox((0, 0), text, font=f, anchor="lm")
    w, h = int(r - l) + 8, int(b - t) + 8
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).text((4 - l, 4 - t), text, font=f, fill=255, anchor="lm")
    rng = np.random.default_rng(len(text) * 13 + size)
    a = np.asarray(m).astype(np.float32) * (0.72 + 0.28 * (rng.random((h, w)) > 0.3))
    lay = Image.new("RGBA", (w, h), col + (0,))
    lay.putalpha(Image.fromarray((a * alpha / 255).astype(np.uint8)))
    _ac(im, lay, int(xy[0] + l - 4), int(xy[1] + t - 4))
    return w


@_sc("教室黑板")
def _chalk_board(x: Ctx):
    """一張照片一句：照片被磁鐵吸上黑板（彈一下），粉筆一字一字寫，寫完畫星星、蘋果。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["教室黑板"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _chalkboard(W, H).copy()
    # 照片（白邊）＋兩個磁鐵
    if land:
        pw = int(W * 0.42)
        pcx, pcy = W * 0.3, H * 0.46
    else:
        pw = int(W * 0.72)
        pcx, pcy = W / 2, H * 0.36
    ph = int(pw * 0.75)
    pin = _back(min(1.0, lt / 0.45), 1.6)
    bd = max(3, int(S * 0.01))
    card = _card_img(x.img(i, pw, ph), bd)
    if pin < 0.999:
        sc = max(0.05, 0.6 + 0.4 * pin)
        card = card.resize((max(2, int(card.width * sc)), max(2, int(card.height * sc))), Image.BILINEAR)
        card = _fade(card, min(1.0, lt / 0.2))
    ang = [-2.5, 2, -1.5, 3, -2, 1.5][i % 6]
    _drop(im, card, pcx, pcy, ang, 0.45)
    d = _dr(im)
    mr = S * 0.022
    for k, col in enumerate(((220, 50, 50), (40, 110, 220))):
        mx = pcx + (-0.34 if k == 0 else 0.34) * pw * pin
        my = pcy - ph / 2 * pin - bd
        d.ellipse([mx - mr, my - mr + S * 0.004, mx + mr, my + mr + S * 0.004], fill=(0, 0, 0, 90))
        d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=col + (255,))
        d.ellipse([mx - mr * 0.5, my - mr * 0.6, mx - mr * 0.05, my - mr * 0.2], fill=(255, 255, 255, 120))
    # 粉筆字：橫式寫在右邊（可以兩行）、直式寫在下面
    line = ps[i % len(ps)]
    k_ = min(1.0, seg * 0.62 / 1.8)
    u = max(0.0, min(1.0, (lt - 0.4 * k_) / (1.2 * k_)))
    nch = int(round(len(line) * u))
    rows = line.split(" ") if " " in line else [line]
    if land:
        area = (W * 0.56, H * 0.18, W * 0.93, H * 0.72)
    else:
        area = (W * 0.14, H * 0.58, W * 0.86, H * 0.86)
    aw, ah = area[2] - area[0], area[3] - area[1]
    fs = min(_fit(r_, "hand", aw, ah / max(1, len(rows)) * 0.8) for r_ in rows)
    fs = min(fs, int(S * (0.13 if land else 0.11)))
    lh = fs * 1.35
    y0 = (area[1] + area[3]) / 2 - lh * (len(rows) - 1) / 2
    left = nch
    f = _font("hand", fs)
    probe = ImageDraw.Draw(Image.new("L", (4, 4)))
    for r_i, r_ in enumerate(rows):
        if left <= 0:
            break
        shown = r_[:left]
        left -= len(r_) + (1 if len(rows) > 1 else 0)
        full_w = probe.textlength(r_, font=f)
        cx0 = (area[0] + area[2]) / 2 - full_w / 2             # 先量整句寬度：寫一半時不會跳
        col = (250, 250, 240) if r_i == 0 else (250, 225, 110)
        _chalk_text(im, (cx0, y0 + r_i * lh), shown, fs, col)
        tip = (cx0 + probe.textlength(shown, font=f), y0 + r_i * lh)
    # 寫完：粉筆畫星星、蘋果、底線
    us = max(0.0, min(1.0, (lt - 0.4 * k_ - 1.2 * k_) / 0.5))
    if us > 0:
        d = ImageDraw.Draw(im, "RGBA")
        lw = max(2, int(S * 0.005))
        wmax = max(probe.textlength(r_, font=f) for r_ in rows)
        ux0, ux1 = (area[0] + area[2]) / 2 - wmax / 2, (area[0] + area[2]) / 2 + wmax / 2
        uy = y0 + (len(rows) - 1) * lh + fs * 0.7
        d.line([(ux0, uy), (ux0 + (ux1 - ux0) * us, uy + S * 0.006)], fill=(250, 225, 110, 230), width=lw)
        r = S * 0.035
        _doodle_star(d, min(ux1 + r * 0.6, W - S * 0.06 - r), y0 - fs * 0.55, r, (250, 250, 240, 230), lw, us)
        if us >= 1:
            ax, ay = max(ux0 - r * 0.9, S * 0.06 + r), y0 - fs * 0.5
            d.ellipse([ax - r * 0.7, ay - r * 0.6, ax + r * 0.7, ay + r * 0.7], outline=(240, 110, 120, 235), width=lw)
            d.line([(ax, ay - r * 0.6), (ax + r * 0.15, ay - r * 1.0)], fill=(160, 120, 80, 235), width=lw)
            d.ellipse([ax + r * 0.1, ay - r * 1.05, ax + r * 0.55, ay - r * 0.8], outline=(120, 200, 120, 235), width=lw)
    # 粉筆灰（寫字的時候在筆尖附近）
    if 0 < u < 1:
        d = _dr(im)
        rnd = random.Random(int(x.lt * 30))
        tipx, tipy = locals().get("tip", ((area[0] + area[2]) / 2, y0))
        tipy += fs * 0.3
        for _ in range(6):
            px, py = tipx + (rnd.random() - 0.5) * fs * 0.6, tipy + rnd.random() * fs * 0.8
            r = S * 0.002 * (1 + rnd.random())
            d.ellipse([px - r, py - r, px + r, py + r], fill=(255, 255, 255, 150))
    return _np(im)


# ================================================================ v3.16 囍帖喜宴、毛孩日記
SCENES.update({
    "囍帖喜宴": (5, "百年好合|永結同心|執子之手 與子偕老|{year} 我們結婚了|謝謝大家的祝福",
             "大紅喜帖：金色雙囍的兩扇門往兩邊打開，裡面是金框照片一張張換，金字祝福一句一句浮出來，金粉和花瓣飄（婚禮、結婚紀念、金婚；字：一張一句）"),
    "毛孩日記": (5, "我家的寶貝|今天也很乖|散步時間到|最愛你了|{year} 毛孩日記",
             "暖暖的米黃底：腳印一步一步走過畫面，照片用白邊相框彈進來，下面骨頭名牌寫一句話，小愛心冒出來（狗狗、貓咪、寵物；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


@lru_cache(maxsize=4)
def _wedding_bg(W, H):
    """喜帖底：深紅放射漸層＋淡淡的金色雙囍花紋＋金邊框（不透明 RGBA，快取）。"""
    S = min(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx - W / 2) / (W * 0.62)) ** 2 + ((yy - H * 0.45) / (H * 0.62)) ** 2)
    k = np.clip(r, 0, 1.2)[:, :, None]
    c0, c1 = np.array([176, 26, 36], np.float32), np.array([96, 8, 18], np.float32)
    bg = c0 * (1 - k / 1.2) + c1 * (k / 1.2)
    im = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8)).convert("RGBA")
    # 淡淡的小囍字花紋（交錯排）
    pat = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pd = ImageDraw.Draw(pat)
    f = _font("serif", max(8, int(S * 0.06)))
    step = S * 0.16
    row = 0
    y = step * 0.4
    while y < H + step:
        x0 = step * 0.4 + (step / 2 if row % 2 else 0)
        while x0 < W + step:
            pd.text((x0, y), "囍", font=f, fill=(255, 200, 120, 22), anchor="mm")
            x0 += step
        y += step * 0.8
        row += 1
    im.alpha_composite(pat)
    d = ImageDraw.Draw(im)
    m = S * 0.03
    lw = max(2, int(S * 0.006))
    d.rectangle([m, m, W - m, H - m], outline=(226, 184, 96), width=lw)
    d.rectangle([m + lw * 2.5, m + lw * 2.5, W - m - lw * 2.5, H - m - lw * 2.5], outline=(226, 184, 96), width=max(1, lw // 2))
    # 四角金色回紋角花
    c = S * 0.07
    for sx, sy in ((m, m), (W - m, m), (m, H - m), (W - m, H - m)):
        dx, dy = (1 if sx < W / 2 else -1), (1 if sy < H / 2 else -1)
        pts = [(sx, sy + dy * c), (sx + dx * c * 0.55, sy + dy * c), (sx + dx * c * 0.55, sy + dy * c * 0.55),
               (sx + dx * c * 0.25, sy + dy * c * 0.55), (sx + dx * c * 0.25, sy + dy * c * 0.25),
               (sx + dx * c, sy + dy * c * 0.25), (sx + dx * c, sy)]
        d.line(pts, fill=(236, 196, 110), width=lw, joint="curve")
    return im


@lru_cache(maxsize=4)
def _xi_cover(w, h):
    """喜帖封面（兩扇門合起來的樣子，RGBA）：紅底金邊、中間金色大囍字在圓形裡。"""
    q = 2
    W, H = w * q, h * q
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    S = min(W, H)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    grad = np.array([198, 30, 40], np.float32) * (1 - yy) + np.array([150, 14, 26], np.float32) * yy
    body = Image.fromarray(np.broadcast_to(grad, (H, W, 3)).astype(np.uint8)).convert("RGBA")
    im.alpha_composite(body)
    lw = max(2, int(S * 0.012))
    d.rectangle([lw, lw, W - lw - 1, H - lw - 1], outline=(236, 196, 110), width=lw)
    d.rectangle([lw * 3, lw * 3, W - lw * 3 - 1, H - lw * 3 - 1], outline=(236, 196, 110), width=max(1, lw // 2))
    R = S * 0.3
    cx, cy = W / 2, H / 2
    d.ellipse([cx - R, cy - R, cx + R, cy + R], fill=(236, 196, 110))
    d.ellipse([cx - R * 0.92, cy - R * 0.92, cx + R * 0.92, cy + R * 0.92], fill=(176, 20, 32))
    f = _font("serif", int(R * 1.25))
    d.text((cx, cy), "囍", font=f, fill=(246, 208, 120), anchor="mm")
    # 上下金色雲紋（簡單的弧線）
    for sy in (H * 0.12, H * 0.88):
        for k in (-1, 1):
            bx = cx + k * W * 0.2
            d.arc([bx - S * 0.1, sy - S * 0.05, bx + S * 0.1, sy + S * 0.05], 180 if sy < cy else 0,
                  360 if sy < cy else 180, fill=(236, 196, 110), width=lw)
    d.line([(W / 2, lw * 3), (W / 2, H - lw * 3)], fill=(110, 6, 16), width=max(1, lw // 2))   # 兩扇門的縫
    return im.resize((w, h), Image.LANCZOS)


@_sc("囍帖喜宴")
def _xi_invite(x: Ctx):
    """第一段：喜帖兩扇門往兩邊打開；裡面金框照片一張張換（慢慢推近），金字一句一句浮出來。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["囍帖喜宴"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _wedding_bg(W, H).copy()
    # 金色光點慢慢往上飄
    rnd = random.Random(x.seed + 5)
    for k in range(16):
        r0 = S * (0.03 + rnd.random() * 0.05)
        sp = _glow_sprite(r0, (255, 210, 130))
        px = rnd.random() * W
        py = (rnd.random() * H - x.lt * S * (0.03 + rnd.random() * 0.05)) % (H + r0 * 2) - r0
        _ac(im, _fade(sp, 0.25 + 0.25 * math.sin(x.lt * 2 + k)), int(px - r0), int(py - r0))
    # 照片大小與位置
    if land:
        ph = int(H * 0.6)
        pw = int(ph * 4 / 3)
        pcy = H * 0.43
    else:
        pw = int(W * 0.74)
        ph = int(pw * 4 / 3)
        pcy = H * 0.42
    pcx = W / 2
    bd = max(4, int(S * 0.014))
    zoom = 1.0 + 0.06 * q
    big = x.img(i, int(pw * zoom), int(ph * zoom))
    oy, ox = (big.shape[0] - ph) // 2, (big.shape[1] - pw) // 2
    pic = big[oy:oy + ph, ox:ox + pw]
    if i > 0 and lt < 0.45:
        pb = x.img(i - 1, int(pw * 1.06), int(ph * 1.06))
        oy2, ox2 = (pb.shape[0] - ph) // 2, (pb.shape[1] - pw) // 2
        prev = pb[oy2:oy2 + ph, ox2:ox2 + pw]
        a = _e(lt / 0.45)
        pic = (pic.astype(np.float32) * a + prev.astype(np.float32) * (1 - a)).astype(np.uint8)
    card = _card_img(pic, bd, color=(232, 190, 100))
    dd = ImageDraw.Draw(card)
    dd.rectangle([bd // 2, bd // 2, card.width - bd // 2 - 1, card.height - bd // 2 - 1], outline=(255, 232, 170), width=max(1, bd // 4))
    _drop(im, card, pcx, pcy, 0, 0.5)
    # 兩扇門（只有第一張：先合著，大囍字發亮一下，再往兩邊打開）
    k_ = min(1.0, seg * 0.55 / 1.6)
    op = 1.0 if i > 0 else _e((lt - 0.45 * k_) / (1.1 * k_)) if k_ > 0 else 1.0
    if op < 1:
        cw, ch = card.width, card.height
        cov = _xi_cover(cw, ch)
        if lt < 0.45 * k_:                                 # 合著時囍字微微發光
            g = _glow_sprite(min(cw, ch) * 0.45, (255, 220, 140))
            _ac(im, _fade(g, 0.4 + 0.3 * math.sin(lt * 9)), int(pcx - g.width / 2), int(pcy - g.height / 2))
        half = cw // 2
        x_left = int(pcx - cw / 2)
        y_top = int(pcy - ch / 2)
        for side in (0, 1):
            door = cov.crop((0, 0, half, ch)) if side == 0 else cov.crop((half, 0, cw, ch))
            ww = max(1, int(half * math.cos(op * math.pi * 0.5)))
            door = door.resize((ww, ch), Image.BILINEAR)
            if op > 0:                                     # 越打開越暗（轉到側面）
                dk = Image.new("RGBA", door.size, (40, 0, 6, int(110 * op)))
                dk.putalpha(Image.fromarray(np.minimum(np.asarray(door.split()[3]), int(110 * op)).astype(np.uint8)))
                door.alpha_composite(dk)
            dx = x_left if side == 0 else x_left + cw - ww
            _ac(im, door, dx, y_top)
    # 金字（門開了以後才出現）
    line = ps[i % len(ps)]
    t0 = 0.3 if i > 0 else 1.6 * k_
    a = max(0.0, min(1.0, (lt - t0) / 0.5))
    if a > 0:
        rows = [line.replace(" ", "　")] if land else (line.split(" ") if " " in line else [line])
        maxw = W * (0.78 if land else 0.84)
        area_h = (H - (pcy + ph / 2 + bd)) * 0.62
        fs = min(_fit(r_, _k(r_, "serif"), maxw, area_h / len(rows) * 0.85) for r_ in rows)
        fs = min(fs, int(S * (0.1 if land else 0.11)))
        base_y = (pcy + ph / 2 + bd + H - S * 0.04) / 2
        lh = fs * 1.2
        dy = (1 - _out(a)) * S * 0.025
        for r_i, r_ in enumerate(rows):
            ty = base_y + (r_i - (len(rows) - 1) / 2) * lh + dy
            _text(im, (W / 2, ty), r_, fs, (250, 214, 130), _k(r_, "serif"), stroke=max(1, fs // 16),
                  stroke_fill=(110, 20, 10), shadow=True, alpha=int(255 * a))
    # 花瓣（紅、粉、金）從上面飄落
    d = _dr(im)
    rnd = random.Random(x.seed + 9)
    for k in range(18):
        sp = 0.05 + rnd.random() * 0.07
        px = rnd.random() * W + math.sin(x.lt * 1.3 + k) * S * 0.03
        py = (rnd.random() * H + x.lt * S * sp * 2) % (H + S * 0.05) - S * 0.025
        r = S * (0.008 + rnd.random() * 0.008)
        col = [(255, 120, 140, 220), (255, 200, 210, 220), (246, 206, 120, 230)][k % 3]
        ang = x.lt * (1.5 + rnd.random()) + k
        pts = [(px + math.cos(ang + b) * r * (1.6 if b in (0, math.pi) else 0.8), py + math.sin(ang + b) * r * (1.6 if b in (0, math.pi) else 0.8))
               for b in (0, math.pi / 2, math.pi, math.pi * 1.5)]
        d.polygon(pts, fill=col)
    return _np(im)


@lru_cache(maxsize=4)
def _pet_bg(W, H):
    """米黃底＋淡淡的點點（不透明 RGBA，快取）。"""
    S = min(W, H)
    im = Image.fromarray(_paper_c(W, H, (250, 236, 206), 7, 4)).convert("RGBA")
    d = ImageDraw.Draw(im)
    step = S * 0.09
    r = S * 0.006
    row = 0
    y = step / 2
    while y < H:
        x0 = step / 2 + (step / 2 if row % 2 else 0)
        while x0 < W:
            d.ellipse([x0 - r, y - r, x0 + r, y + r], fill=(240, 214, 170))
            x0 += step
        y += step * 0.7
        row += 1
    return im


@lru_cache(maxsize=8)
def _paw_img(r, col):
    """一個腳印（RGBA）：大肉球＋四個小趾頭。"""
    q = 3
    R = int(r * q)
    sz = R * 3
    im = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = sz / 2
    d.ellipse([c - R * 0.62, c - R * 0.2, c + R * 0.62, c + R * 0.72], fill=col)
    for ang, dist, rr in ((-58, 0.92, 0.25), (-20, 1.05, 0.27), (20, 1.05, 0.27), (58, 0.92, 0.25)):
        a = math.radians(ang - 90)
        tx, ty = c + math.cos(a) * R * dist, c + 0.1 * R + math.sin(a) * R * dist
        d.ellipse([tx - R * rr, ty - R * rr * 1.2, tx + R * rr, ty + R * rr * 1.2], fill=col)
    return im.resize((max(2, sz // q), max(2, sz // q)), Image.LANCZOS)


@lru_cache(maxsize=4)
def _bone_img(w, h):
    """骨頭名牌（RGBA）：淡奶油色、咖啡色邊。"""
    q = 2
    W, H = w * q, h * q
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    m = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(m)
    r = H * 0.3
    md.rounded_rectangle([r * 1.2, H * 0.22, W - r * 1.2, H * 0.78], radius=H * 0.18, fill=255)
    for cx in (r * 1.15, W - r * 1.15):
        for cy in (H * 0.3, H * 0.7):
            md.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    edge = m.filter(ImageFilter.MaxFilter(max(3, int(H * 0.06) // 2 * 2 + 1)))
    im.paste((126, 82, 48, 255), (0, 0), edge)
    fill = Image.new("RGBA", (W, H), (255, 246, 226, 255))
    im.paste(fill, (0, 0), m)
    return im.resize((w, h), Image.LANCZOS)


@_sc("毛孩日記")
def _pet_diary(x: Ctx):
    """腳印一步一步走過畫面；照片白邊相框彈進來（微微傾斜）；骨頭名牌寫一句；愛心從角落冒出來。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["毛孩日記"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _pet_bg(W, H).copy()
    # 腳印：每一張照片從一邊走到另一邊（橫式走在下面、直式走在最下面），一步一步出現再慢慢淡掉
    steps = 12
    pr = S * 0.03
    paw = _paw_img(pr, (190, 140, 96, 255))
    flip = i % 2 == 1
    x_a, x_b = (W * 0.05, W * 0.62) if land else (W * 0.08, W * 0.92)
    y_line = H * (0.9 if land else 0.925)
    p_r = paw.rotate(-90 if not flip else 90, expand=True, resample=Image.BILINEAR)
    for s_ in range(steps):
        ts = s_ / steps * seg * 0.7
        if lt < ts:
            break
        u = (s_ + 0.5) / steps
        px = x_a + (x_b - x_a) * (1 - u if flip else u)
        py = y_line + (1 if s_ % 2 else -1) * pr * 0.8
        age = lt - ts
        a = min(1.0, age / 0.12) * max(0.3, 1 - age / (seg * 1.5))
        _ac(im, _fade(p_r, a * 0.7), int(px - p_r.width / 2), int(py - p_r.height / 2))
    # 照片（白邊、圓角、微微傾斜，彈進來）
    if land:
        ph = int(H * 0.62)
        pw = int(ph * 4 / 3)
        pcx, pcy = W * 0.42, H * 0.45
    else:
        pw = int(W * 0.78)
        ph = int(pw * 1.05)
        pcx, pcy = W / 2, H * 0.42
    bd = max(5, int(S * 0.018))
    pin = _back(min(1.0, lt / 0.5), 1.8)
    pic = x.img(i, pw, ph)
    card = _round_img(np.asarray(_card_img(pic, bd).convert("RGB")), bd * 1.6)
    sc = max(0.05, 0.3 + 0.7 * pin)
    if sc < 0.999:
        card = card.resize((max(2, int(card.width * sc)), max(2, int(card.height * sc))), Image.BILINEAR)
    ang = [-3, 2.5, -2, 3, -2.5, 2][i % 6] + math.sin(x.lt * 1.6) * 0.6
    _drop(im, _fade(card, min(1.0, lt / 0.15)), pcx, pcy, ang, 0.4)
    # 骨頭名牌（橫式在右下、直式在照片下面），輕輕晃
    line = ps[i % len(ps)]
    if land:
        bw, bh = int(W * 0.28), int(H * 0.17)
        bcx, bcy = W * 0.815, H * 0.6
    else:
        bw, bh = int(W * 0.78), int(H * 0.11)
        bcx, bcy = W / 2, H * 0.78
    ta = _out(max(0.0, min(1.0, (lt - 0.3) / 0.4)))
    if ta > 0:
        bone = _bone_img(bw, bh).copy()
        fs = min(_fit(line, _k(line, "round"), bw * 0.62, bh * 0.42), int(S * 0.08))
        _text(bone, (bw / 2, bh / 2), line, fs, (110, 66, 34), _k(line, "round"), shadow=False)
        bang = math.sin(x.lt * 2.4) * 3 * (1 - 0.6 * min(1.0, lt / 2))
        bone = bone.rotate(bang, expand=True, resample=Image.BILINEAR)
        yo = (1 - ta) * S * 0.12
        _drop(im, _fade(bone, ta), bcx, bcy + yo, 0, 0.3)
    # 愛心：照片右上角一顆一顆冒出來往上飄
    d = _dr(im)
    hx0 = pcx + pw / 2 * 0.85
    hy0 = pcy - ph / 2 * 0.9
    for k in range(4):
        t = lt - 0.5 - k * 0.35
        if t <= 0:
            continue
        t = t % 1.6
        hs = S * (0.026 + 0.008 * (k % 2)) * _back(min(1.0, t / 0.3))
        hx = hx0 + math.sin(t * 3 + k) * S * 0.015 + (k - 1.5) * S * 0.035 + t * S * 0.02
        hy = hy0 - t * S * 0.1 - (k % 2) * S * 0.03
        a = max(0.0, 1 - t / 1.6)
        col = [(240, 90, 110), (255, 140, 160)][k % 2]
        d.polygon(_heart_poly(hx, hy, hs, 28), fill=col + (int(230 * a),))
    return _np(im)


# ================================================================ v3.16 家族樹
SCENES.update({
    "家族樹": (7, "我們這一家",
            "一棵大樹慢慢長出來，家人的照片一張一張掛在樹枝上（圓框、輕輕搖），下面緞帶寫標題（全家福、三代同堂、家族聚會；字：標題|第 1 張的名字|第 2 張的名字…，名字可以不填）"),
})
NAMES[:] = ["無"] + list(SCENES)

_TREE_POS = {
    True: [(0.5, 0.2), (0.3, 0.29), (0.7, 0.29), (0.15, 0.5), (0.85, 0.5), (0.33, 0.6), (0.67, 0.6)],
    False: [(0.5, 0.2), (0.24, 0.31), (0.76, 0.31), (0.2, 0.5), (0.8, 0.5), (0.33, 0.66), (0.67, 0.66)],
}


def _tree_slots(n, land):
    pos = _TREE_POS[land]
    order = {1: [0], 2: [1, 2], 3: [0, 1, 2], 4: [1, 2, 3, 4], 5: [0, 1, 2, 3, 4], 6: [1, 2, 3, 4, 5, 6]}.get(n, list(range(7)))
    return [pos[k] for k in order]


@lru_cache(maxsize=6)
def _tree_img(W, H, n):
    """樹（RGBA，透明底）：樹幹、往每個照片位置的樹枝、樹葉。"""
    land = W >= H
    S = min(W, H)
    q = 2
    im = Image.new("RGBA", (W * q, H * q), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    tx, ty = W / 2 * q, H * (0.56 if land else 0.64) * q
    bx, by = W / 2 * q, H * 1.02 * q
    tw = S * (0.07 if land else 0.09) * q
    bark = (120, 82, 50, 255)
    d.polygon([(bx - tw * 1.2, by), (tx - tw * 0.45, ty), (tx + tw * 0.45, ty), (bx + tw * 1.2, by)], fill=bark)
    # 樹根
    for sgn in (-1, 1):
        d.polygon([(bx + sgn * tw * 0.8, by - tw * 0.6), (bx + sgn * tw * 2.4, by), (bx + sgn * tw * 0.4, by)], fill=bark)
    slots = _tree_slots(n, land)
    rnd = random.Random(n * 31 + W)
    leaf_cols = [(96, 160, 80), (120, 182, 92), (78, 140, 70), (140, 196, 104)]
    # 樹葉（先畫，樹枝在上面一點點）
    blobs = []
    for (px, py) in slots + [(0.5, 0.3), (0.4, 0.42), (0.6, 0.42)]:
        for _ in range(9):
            r = S * rnd.uniform(0.05, 0.09) * q
            ox, oy = rnd.uniform(-1, 1) * S * 0.09 * q, rnd.uniform(-1, 0.6) * S * 0.08 * q
            blobs.append((px * W * q + ox, py * H * q + oy, r, rnd.choice(leaf_cols)))
    for cx, cy, r, col in blobs:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col + (235,))
    for cx, cy, r, col in blobs[::3]:                         # 亮面
        d.ellipse([cx - r * 0.55, cy - r * 0.7, cx + r * 0.25, cy - r * 0.05], fill=(190, 226, 140, 90))
    for (px, py) in slots:
        ex, ey = px * W * q, py * H * q
        mx, my = tx + (ex - tx) * 0.4, min(ty, ey) - S * 0.06 * q        # 控制點往上：樹枝先往上再彎出去
        pts = [(tx + 2 * (1 - u) * u * (mx - tx) + u * u * (ex - tx),
                ty + 2 * (1 - u) * u * (my - ty) + u * u * (ey - ty)) for u in [k / 16 for k in range(17)]]
        for k in range(16):
            wdt = tw * 0.42 * (1 - k / 16) + q * 2
            d.line([pts[k], pts[k + 1]], fill=bark, width=max(2, int(wdt)))
    return im.resize((W, H), Image.LANCZOS)


@_sc("家族樹")
def _family_tree(x: Ctx):
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["家族樹"][1])
    title = ps[0]
    names = ps[1:]
    n = max(1, min(7, len(x.media)))
    # 背景：淡淡的天空到草地
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    sky = np.array([214, 236, 246], np.float32) * (1 - yy) + np.array([246, 240, 214], np.float32) * yy
    bg = np.broadcast_to(sky, (H, W, 3)).astype(np.uint8)
    im = Image.fromarray(bg).convert("RGBA")
    d = _dr(im)
    d.ellipse([-W * 0.3, H * 0.86, W * 1.3, H * 1.4], fill=(150, 196, 110, 255))      # 草地
    g = _glow_sprite(S * 0.35, (255, 246, 200))
    _ac(im, _fade(g, 0.7), int(W * 0.85 - g.width / 2), int(H * 0.1 - g.height / 2))
    # 樹長出來（前 0.8 秒從下面往上露出＋淡入）
    grow = _out(min(1.0, x.lt / 0.8))
    tree = _tree_img(W, H, n)
    if grow < 1:                                               # 從樹根往上長大
        sc0 = 0.25 + 0.75 * grow
        tw2, th2 = max(2, int(W * sc0)), max(2, int(H * sc0))
        small = _fade(tree.resize((tw2, th2), Image.BILINEAR), grow)
        tree = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        tree.alpha_composite(small, ((W - tw2) // 2, H - th2))
    im.alpha_composite(tree)
    # 照片一張一張掛上去
    slots = _tree_slots(n, land)
    r = S * (0.105 if land else 0.13) * (1.0 if n <= 5 else 0.9)
    step = min(0.9, max(0.25, (x.dur * 0.55 - 0.8) / n))
    fsn = int(r * 0.42)
    for k, (px, py) in enumerate(slots):
        t = x.lt - 0.6 - k * step
        if t <= 0:
            continue
        sc = _back(min(1.0, t / 0.45), 2.0)
        rr = max(2, int(r * sc))
        sw = math.sin(x.lt * 1.4 + k * 1.7) * 2.5
        cx, cy = px * W, py * H + math.sin(x.lt * 1.4 + k * 1.7) * S * 0.004
        pic = x.img(k, rr * 2, rr * 2)
        ci = _circle_img(pic)
        ring = max(3, int(rr * 0.09))
        fr = Image.new("RGBA", (rr * 2 + ring * 2, rr * 2 + ring * 2), (0, 0, 0, 0))
        fd = ImageDraw.Draw(fr)
        fd.ellipse([0, 0, fr.width - 1, fr.height - 1], fill=(255, 250, 238, 255))
        fd.ellipse([ring * 0.4, ring * 0.4, fr.width - 1 - ring * 0.4, fr.height - 1 - ring * 0.4], outline=(214, 170, 90, 255),
                   width=max(1, ring // 3))
        fr.alpha_composite(ci, (ring, ring))
        _drop(im, fr, cx, cy, sw, 0.35)
        if k < len(names) and names[k] and sc > 0.9:
            nm = names[k]
            fs = min(fsn, _fit(nm, _k(nm, "round"), r * 2.2, r * 0.5))
            _text(im, (cx, cy + rr + ring + fs * 0.7), nm, fs, (90, 60, 30), _k(nm, "round"), stroke=max(2, fs // 7),
                  stroke_fill=(255, 252, 240), shadow=False, alpha=int(255 * min(1.0, (sc - 0.9) * 10)))
    # 標題緞帶（照片都掛上去以後才出現）
    t_t = x.lt - 0.6 - n * step + 0.2
    a = max(0.0, min(1.0, t_t / 0.5))
    if a > 0:
        maxw = W * (0.5 if land else 0.78)
        fs = min(_fit(title, _k(title, "title"), maxw, S * (0.085 if land else 0.1)), int(S * (0.09 if land else 0.11)))
        f = _font(_k(title, "title"), fs)
        tw_ = ImageDraw.Draw(Image.new("L", (4, 4))).textlength(title, font=f)
        rw, rh = tw_ + fs * 1.6, fs * 1.55
        ry = H * (0.88 if land else 0.885) + (1 - _out(a)) * S * 0.04
        rib = Image.new("RGBA", (int(rw + rh * 1.2), int(rh * 1.3)), (0, 0, 0, 0))
        rd = ImageDraw.Draw(rib)
        o = rh * 0.6
        for sgn in (0, 1):                                    # 兩邊燕尾
            x0 = 0 if sgn == 0 else rib.width - o * 1.4
            yv = rh * 0.3
            if sgn == 0:
                rd.polygon([(x0, yv), (x0 + o * 1.4, yv), (x0 + o * 1.4, yv + rh * 0.9), (x0, yv + rh * 0.9), (x0 + o * 0.5, yv + rh * 0.45)], fill=(150, 30, 40, 255))
            else:
                rd.polygon([(x0, yv), (x0 + o * 1.4, yv), (x0 + o * 0.9, yv + rh * 0.45), (x0 + o * 1.4, yv + rh * 0.9), (x0, yv + rh * 0.9)], fill=(150, 30, 40, 255))
        rd.rectangle([o, 0, rib.width - o, rh], fill=(200, 44, 54, 255))
        rd.line([(o, rh * 0.12), (rib.width - o, rh * 0.12)], fill=(240, 200, 120, 255), width=max(1, int(rh * 0.04)))
        rd.line([(o, rh * 0.88), (rib.width - o, rh * 0.88)], fill=(240, 200, 120, 255), width=max(1, int(rh * 0.04)))
        _text(rib, (rib.width / 2, rh * 0.5), title, fs, (255, 244, 220), _k(title, "title"), shadow=False)
        _drop(im, _fade(rib, a), W / 2, ry, 0, 0.35)
    # 落葉（幾片小葉子慢慢飄）
    d = _dr(im)
    rnd = random.Random(x.seed + 21)
    for k in range(7):
        px = (rnd.random() * W + x.lt * S * 0.03 * (1 + rnd.random())) % W
        py = (rnd.random() * H * 0.6 + x.lt * S * 0.05 * (0.6 + rnd.random())) % (H * 0.85)
        lr = S * 0.01
        ang = x.lt * 2 + k
        pts = [(px + math.cos(ang) * lr * 1.6, py + math.sin(ang) * lr * 1.6), (px + math.cos(ang + 1.57) * lr * 0.6, py + math.sin(ang + 1.57) * lr * 0.6),
               (px - math.cos(ang) * lr * 1.6, py - math.sin(ang) * lr * 1.6), (px - math.cos(ang + 1.57) * lr * 0.6, py - math.sin(ang + 1.57) * lr * 0.6)]
        d.polygon(pts, fill=(120, 176, 84, 200))
    return _np(im)


# ================================================================ v3.17 露營營火、沙灘寫字、櫻花樹下
SCENES.update({
    "露營營火": (5, "今晚的星星好多|圍著營火聊天|一起露營去|好想再來一次|{year} 露營日記",
             "夜晚營地：星空、樹林剪影、帳篷透出暖光，上面一串小燈泡閃，營火跳動、火星往上飄，照片像拍立得被火光照亮，手寫字一句一句出來（露營、烤肉、夜遊；字：一張一句）"),
    "沙灘寫字": (5, "我們的夏天|海邊的約定|一起看海|浪花帶走煩惱|{year} 夏天",
             "從上往下看的沙灘：拍立得照片放在沙上，手指在沙上一字一字寫，海浪打上來把字沖掉，退下去換下一張（海邊、度假、夏天；字：一張一句）"),
    "櫻花樹下": (5, "櫻花盛開的季節|和你一起賞花|春天來了|花開的時候想起你|{year} 春天",
             "粉藍天空、兩邊櫻花樹枝開滿花，花瓣一直飄，照片用白色圓角相框慢慢換，粉紅字一句一句浮出來（賞花、春天、日本旅行、浪漫；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


@lru_cache(maxsize=48)
def _gsp(r, col):
    """快取的柔和光點（同樣大小顏色不用每格重畫）。"""
    return _glow_sprite(int(r), tuple(col))


@lru_cache(maxsize=4)
def _camp_bg(W, H):
    """營地夜空：深藍漸層、星星、銀河淡光、遠山、樹林剪影、地面（不透明 RGBA，快取）。"""
    S = min(W, H)
    land = W >= H
    im = Image.fromarray(_night_bg(W, H, (8, 12, 34), (44, 30, 52)).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    rnd = random.Random(W * 3 + H)
    hor = H * (0.7 if land else 0.74)
    for _ in range(int(W * H / 5000) + 30):
        sx, sy = rnd.random() * W, rnd.random() * hor * 0.95
        r = S * (0.0012 + rnd.random() * 0.0026)
        a = int(110 + rnd.random() * 145)
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 250, 235, a))
    # 銀河：一條斜斜的淡光
    band = Image.new("L", (W // 4 + 1, H // 4 + 1), 0)
    bd = ImageDraw.Draw(band)
    bd.line([(0, band.height * 0.55), (band.width, band.height * 0.05)], fill=70, width=max(2, int(band.height * 0.18)))
    band = band.filter(ImageFilter.GaussianBlur(max(2, band.height * 0.08))).resize((W, H), Image.BILINEAR)
    glow = Image.new("RGBA", (W, H), (190, 170, 230, 0))
    glow.putalpha(band)
    im.alpha_composite(glow)
    d = ImageDraw.Draw(im, "RGBA")
    # 遠山
    pts = [(0, H)]
    for k in range(13):
        px = W * k / 12
        pts.append((px, hor - S * (0.06 + 0.07 * abs(math.sin(k * 1.7 + 0.3)))))
    pts.append((W, H))
    d.polygon(pts, fill=(26, 26, 50, 255))
    # 樹林剪影（尖尖的松樹）
    x0 = -S * 0.02
    while x0 < W + S * 0.05:
        th = S * (0.08 + rnd.random() * 0.1)
        tw = th * 0.42
        base = hor + S * 0.02
        for lv in range(3):
            yb = base - th * lv * 0.28
            d.polygon([(x0 - tw * (1 - lv * 0.22), yb), (x0 + tw * (1 - lv * 0.22), yb), (x0, yb - th * 0.55)], fill=(10, 12, 20, 255))
        x0 += tw * (0.9 + rnd.random() * 0.8)
    d.rectangle([0, hor + S * 0.02, W, H], fill=(18, 14, 16, 255))
    # 草地上的小草
    for _ in range(int(W / S * 60)):
        gx = rnd.random() * W
        gy = hor + S * 0.02 + rnd.random() * (H - hor)
        gh = S * (0.008 + rnd.random() * 0.012)
        d.line([(gx, gy), (gx + gh * 0.3, gy - gh)], fill=(34, 30, 28, 255), width=max(1, int(S * 0.002)))
    return im


@lru_cache(maxsize=4)
def _tent_img(w):
    """帳篷（RGBA）：深色三角形，門口透出暖暖的燈光。"""
    q = 2
    W_, H_ = int(w * q), int(w * 0.78 * q)
    im = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    top = (W_ * 0.5, H_ * 0.04)
    d.polygon([top, (W_ * 0.98, H_), (W_ * 0.02, H_)], fill=(52, 40, 52, 255))
    d.polygon([top, (W_ * 0.98, H_), (W_ * 0.62, H_)], fill=(38, 30, 40, 255))
    d.polygon([(W_ * 0.5, H_ * 0.3), (W_ * 0.66, H_), (W_ * 0.34, H_)], fill=(255, 184, 96, 255))
    d.polygon([(W_ * 0.5, H_ * 0.3), (W_ * 0.66, H_), (W_ * 0.56, H_)], fill=(232, 140, 70, 255))
    d.line([top, (W_ * 0.5, -H_ * 0.05)], fill=(60, 50, 50, 255), width=max(2, int(W_ * 0.012)))
    return im.resize((max(2, W_ // q), max(2, H_ // q)), Image.LANCZOS)


def _flame(w, h, t, seed):
    """營火火焰（RGBA，小圖）：好幾條火舌一起跳，外紅內黃。"""
    W_, H_ = max(8, int(w)), max(8, int(h))
    im = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, base = W_ / 2, H_ * 0.98
    for layer, (col, sc) in enumerate((((232, 70, 30, 235), 1.0), ((255, 140, 40, 240), 0.74), ((255, 220, 120, 250), 0.45))):
        for k in range(5):
            ox = (k - 2) * W_ * 0.14 * sc
            fh = H_ * sc * (0.55 + 0.45 * (1 - abs(k - 2) / 2.5)) * (0.86 + 0.14 * math.sin(t * (9 + k) + seed + k * 1.7 + layer))
            bw = W_ * 0.3 * sc
            left, right = [], []
            for j in range(9):
                s = j / 8
                hw = bw / 2 * (1 - s) ** 0.85 * (1 + 0.35 * math.sin(math.pi * s))
                sw = math.sin(t * 7 + s * 3.2 + k * 1.3 + seed) * bw * 0.22 * s
                y = base - s * fh
                left.append((cx + ox - hw + sw, y))
                right.append((cx + ox + hw + sw, y))
            d.polygon(left + right[::-1], fill=col)
    return im.filter(ImageFilter.GaussianBlur(max(1, W_ * 0.012)))


@lru_cache(maxsize=4)
def _logs_img(w):
    q = 2
    W_, H_ = int(w * q), int(w * 0.34 * q)
    im = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
    lw = H_ * 0.34
    for ang, col in ((14, (96, 60, 38, 255)), (-14, (112, 72, 44, 255))):
        lg = Image.new("RGBA", (int(W_ * 0.9), int(lw)), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lg)
        ld.rounded_rectangle([0, 0, lg.width - 1, lg.height - 1], radius=lw / 2, fill=col)
        ld.line([(lw, lw * 0.35), (lg.width - lw, lw * 0.35)], fill=(70, 44, 28, 255), width=max(1, int(lw * 0.08)))
        ld.ellipse([lg.width - lw, 0, lg.width - 1, lg.height - 1], fill=(200, 150, 100, 255))
        ld.ellipse([lg.width - lw * 0.72, lw * 0.28, lg.width - lw * 0.28, lw * 0.72], outline=(150, 100, 60, 255), width=max(1, int(lw * 0.06)))
        lg = lg.rotate(ang, expand=True, resample=Image.BICUBIC)
        im.alpha_composite(lg, (int((W_ - lg.width) / 2), int(H_ - lg.height)))
    # 底下一圈石頭
    d = ImageDraw.Draw(im)
    for k in range(7):
        sx = W_ * (0.08 + 0.84 * k / 6)
        r = H_ * 0.16
        d.ellipse([sx - r * 1.3, H_ - r * 1.6, sx + r * 1.3, H_], fill=(84, 80, 86, 255) if k % 2 else (104, 98, 100, 255))
    return im.resize((max(2, W_ // q), max(2, H_ // q)), Image.LANCZOS)


@_sc("露營營火")
def _campfire(x: Ctx):
    """星空營地；營火跳動、火星往上飄；拍立得照片被火光照得暖暖的（一閃一閃）；上面一串小燈泡；手寫字。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["露營營火"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _camp_bg(W, H).copy()
    flick = 0.5 + 0.5 * math.sin(x.lt * 11) * math.sin(x.lt * 7.3 + 1)
    # 營火位置
    fcx, fcy = (W * 0.8, H * 0.86) if land else (W * 0.66, H * 0.875)
    fw = S * 0.24
    # 地上的火光（大片暖光，跟著閃）
    g = _gsp(S * 0.5, (255, 120, 50))
    _ac(im, _fade(g, 0.32 + 0.1 * flick), int(fcx - g.width / 2), int(fcy - g.height / 2))
    # 帳篷
    tent = _tent_img(int(S * (0.3 if land else 0.34)))
    tx, ty = (W * 0.1, H * 0.9) if land else (W * 0.2, H * 0.9)
    tg = _gsp(S * 0.12, (255, 170, 90))
    _ac(im, _fade(tg, 0.4 + 0.15 * flick), int(tx - tg.width / 2), int(ty - tent.height * 0.3 - tg.height / 2))
    _ac(im, tent, int(tx - tent.width / 2), int(ty - tent.height))
    # 一串小燈泡（垂一點點，輪流閃）
    d = _dr(im)
    y_a, sag = H * 0.05, H * (0.06 if land else 0.035)
    pts = [(W * k / 30, y_a + sag * 4 * (k / 30) * (1 - k / 30)) for k in range(31)]
    d.line(pts, fill=(30, 26, 24, 255), width=max(1, int(S * 0.003)))
    nb = 11 if land else 7
    for k in range(nb):
        u = (k + 0.5) / nb
        bx, by = W * u, y_a + sag * 4 * u * (1 - u) + S * 0.014
        tw = 0.6 + 0.4 * math.sin(x.lt * 2.2 + k * 1.9)
        col = [(255, 214, 120), (255, 170, 110), (255, 236, 170)][k % 3]
        gl = _gsp(S * 0.04, col)
        _ac(im, _fade(gl, 0.55 * tw), int(bx - gl.width / 2), int(by - gl.height / 2))
        r = S * 0.008
        d.ellipse([bx - r, by - r * 1.3, bx + r, by + r * 1.3], fill=col + (255,))
    # 照片（拍立得，被火光照亮）
    if land:
        ph = int(H * 0.5)
        pw = int(ph * 4 / 3)
        pcx, pcy = W * 0.4, H * 0.45
    else:
        pw = int(W * 0.74)
        ph = int(pw * 0.96)
        pcx, pcy = W / 2, H * 0.43
    bd = max(4, int(S * 0.014))

    def warm(a):
        k_ = 0.94 + 0.08 * flick
        f = np.array([1.06 * k_, 0.98 * k_, 0.84 * k_], np.float32)
        return np.clip(a.astype(np.float32) * f, 0, 255).astype(np.uint8)
    pic = warm(x.img(i, pw, ph))
    card = _card_img(pic, bd, bottom=bd * 4)
    ang = [-3, 2.5, -2, 3, -2.5, 2][i % 6]
    a_in = _out(min(1.0, lt / 0.5))
    if i > 0 and lt < 0.5:
        prev = _card_img(warm(x.img(i - 1, pw, ph)), bd, bottom=bd * 4)
        _drop(im, _fade(prev, 1 - a_in), pcx, pcy, [-3, 2.5, -2, 3, -2.5, 2][(i - 1) % 6], 0.5)
    _drop(im, _fade(card, a_in), pcx, pcy - (1 - a_in) * S * 0.04, ang, 0.5)
    # 照片上一層暖光（跟著火閃）
    gl = _gsp(S * 0.42, (255, 150, 70))
    _ac(im, _fade(gl, 0.1 + 0.06 * flick), int(pcx - gl.width / 2), int(pcy - gl.height / 2))
    # 木頭、火焰、火星
    logs = _logs_img(int(fw))
    _ac(im, logs, int(fcx - logs.width / 2), int(fcy - logs.height * 0.7))
    fl = _flame(fw * 0.9, S * 0.3, x.lt, x.seed % 7)
    _ac(im, fl, int(fcx - fl.width / 2), int(fcy - logs.height * 0.35 - fl.height))
    core = _gsp(S * 0.1, (255, 220, 140))
    _ac(im, _fade(core, 0.55 + 0.2 * flick), int(fcx - core.width / 2), int(fcy - logs.height * 0.4 - S * 0.08 - core.height / 2))
    d = _dr(im)
    rnd = random.Random(x.seed + 3)
    for k in range(22):
        per = 1.3 + rnd.random() * 1.2
        ph0 = rnd.random() * per
        age = (x.lt + ph0) % per / per
        sx = fcx + (rnd.random() - 0.5) * fw * 0.5 + math.sin(x.lt * 3 + k) * S * 0.02 * age
        sy = fcy - logs.height * 0.4 - S * 0.1 - age * S * (0.3 + rnd.random() * 0.25)
        r = S * 0.0035 * (1 - age * 0.6)
        a = int(255 * (1 - age) ** 1.3)
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 190 + int(50 * rnd.random()), 90, a))
    # 手寫字（一張一句）
    line = ps[i % len(ps)]
    a = max(0.0, min(1.0, (lt - 0.35) / 0.5))
    if a > 0:
        if land:
            rows = line.split(" ") if " " in line else [line]
            if len(rows) == 1 and _fit(line, _k(line, "hand"), W * 0.3, H * 0.13) < S * 0.055 and len(line) > 4:
                h_ = (len(line) + 1) // 2
                rows = [line[:h_], line[h_:]]
            maxw, maxh = W * 0.3, H * 0.13
            cx_, cy_ = W * 0.8, H * 0.38
        else:
            rows = [line]
            maxw, maxh = W * 0.86, H * 0.07
            cx_, cy_ = W / 2, H * 0.13
        fs = min(_fit(r_, _k(r_, "hand"), maxw, maxh) for r_ in rows)
        fs = min(fs, int(S * 0.1))
        lh = fs * 1.25
        for r_i, r_ in enumerate(rows):
            ty = cy_ + (r_i - (len(rows) - 1) / 2) * lh + (1 - _out(a)) * S * 0.02
            _text(im, (cx_, ty), r_, fs, (255, 228, 170), _k(r_, "hand"), shadow=True, alpha=int(255 * a))
    return _np(im)


# -------- 沙灘寫字
@lru_cache(maxsize=4)
def _beach_bg(W, H):
    """從上往下看的沙灘：沙子顆粒、幾個貝殼和海星（不透明 RGBA，快取）。"""
    S = min(W, H)
    land = W >= H
    base = _paper_c(W, H, (234, 212, 172), 11, 9).copy()
    im = Image.fromarray(base).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    rnd = random.Random(W + H * 5)
    for _ in range(int(W * H / 900)):
        sx, sy = rnd.random() * W, rnd.random() * H
        r = S * 0.0015 * (0.6 + rnd.random())
        c = (200, 176, 136, 140) if rnd.random() < 0.6 else (252, 240, 214, 150)
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=c)
    # 沙紋（淡淡的波浪線）
    for k in range(9):
        yb = H * (0.05 + k * 0.1)
        pts = [(W * j / 24, yb + math.sin(j * 0.8 + k) * S * 0.006) for j in range(25)]
        d.line(pts, fill=(214, 190, 150, 90), width=max(1, int(S * 0.004)))
    deco = [((0.07, 0.12), "star"), ((0.93, 0.1), "shell"), ((0.9, 0.5), "shell2"), ((0.08, 0.56), "shell")] if land else \
        [((0.1, 0.06), "star"), ((0.9, 0.07), "shell"), ((0.08, 0.6), "shell2"), ((0.92, 0.62), "star")]
    for (u, v), kind in deco:
        cx, cy = W * u, H * v
        r = S * 0.045
        sh = [(cx + S * 0.006, cy + S * 0.008)]
        if kind == "star":
            for off, col in ((sh[0], (180, 150, 110, 120)), ((cx, cy), (236, 124, 76, 255))):
                d.polygon(_star5(off[0], off[1], r, r * 0.45, -90 + 12), fill=col)
            for k in range(5):
                a_ = math.radians(-90 + 12 + k * 72)
                for j in (0.35, 0.6):
                    px, py = cx + math.cos(a_) * r * j, cy + math.sin(a_) * r * j
                    d.ellipse([px - r * 0.05, py - r * 0.05, px + r * 0.05, py + r * 0.05], fill=(255, 200, 160, 255))
        else:
            rr = r * (0.8 if kind == "shell" else 0.65)
            col = (250, 226, 214, 255) if kind == "shell" else (246, 200, 170, 255)
            d.pieslice([sh[0][0] - rr, sh[0][1] - rr, sh[0][0] + rr, sh[0][1] + rr], 200, 340, fill=(180, 150, 110, 110))
            d.pieslice([cx - rr, cy - rr, cx + rr, cy + rr], 200, 340, fill=col)
            for k in range(6):
                a_ = math.radians(205 + k * 26)
                d.line([(cx, cy), (cx + math.cos(a_) * rr * 0.95, cy + math.sin(a_) * rr * 0.95)], fill=(214, 170, 150, 255), width=max(1, int(rr * 0.06)))
            d.ellipse([cx - rr * 0.18, cy - rr * 0.1, cx + rr * 0.18, cy + rr * 0.2], fill=col)
    return im


@lru_cache(maxsize=4)
def _yy(W, H):
    return np.arange(H, dtype=np.float32)[:, None]


@_sc("沙灘寫字")
def _beach_write(x: Ctx):
    """拍立得照片放在沙上；手指在沙上一字一字寫；海浪打上來把字沖掉、退下去換下一張。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["沙灘寫字"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _beach_bg(W, H).copy()
    # 版面
    if land:
        ph = int(H * 0.44)
        pw = int(ph * 4 / 3)
        pcx, pcy = W / 2, H * 0.31
        ty, rest, reach = H * 0.7, H * 0.87, H * 0.6
    else:
        pw = int(W * 0.72)
        ph = int(pw * 1.05)
        pcx, pcy = W / 2, H * 0.34
        ty, rest, reach = H * 0.69, H * 0.85, H * 0.6
    # 照片（拍立得躺在沙上）
    bd = max(4, int(S * 0.014))
    ang = [-4, 3, -2.5, 4, -3, 2.5][i % 6]
    a_in = _out(min(1.0, lt / 0.45))
    if i > 0 and lt < 0.45:
        prev = _card_img(x.img(i - 1, pw, ph), bd, bottom=bd * 4)
        _drop(im, _fade(prev, 1 - min(1.0, lt / 0.2)), pcx, pcy, [-4, 3, -2.5, 4, -3, 2.5][(i - 1) % 6], 0.45)
    card = _card_img(x.img(i, pw, ph), bd, bottom=bd * 4)
    sc = 1.12 - 0.12 * a_in
    if sc > 1.001:
        card = card.resize((int(card.width * sc), int(card.height * sc)), Image.BILINEAR)
    _drop(im, _fade(card, a_in), pcx, pcy, ang, 0.45 + 0.15 * (1 - a_in))
    # 浪：每張快結束時打上來，下一張開始時退下去
    T_IN, T_OUT = 0.8, 0.16
    if q >= T_IN:
        wv = _e((q - T_IN) / (1 - T_IN))
    elif i > 0 and q < T_OUT:
        wv = 1 - _e(q / T_OUT)
    else:
        wv = 0.0
    idle = 0.5 + 0.5 * math.sin(x.lt * 1.4)
    # 沙上的字（刻出來：亮邊＋暗字），一字一字寫，浪來了就被沖掉
    line = ps[i % len(ps)]
    w0, w1 = 0.12 if i > 0 else 0.05, 0.6
    nch = len(line)
    shown = int(round(nch * max(0.0, min(1.0, (q - w0) / (w1 - w0)))))
    ta = 1.0 - (_e((q - T_IN) / 0.12) if q >= T_IN else 0.0)
    if shown > 0 and ta > 0:
        sub = line[:shown]
        kind = _k(line, "hand")
        fs = min(_fit(line, kind, W * (0.7 if land else 0.86), H * (0.11 if land else 0.075)), int(S * 0.12))
        f = _font(kind, fs)
        full_w = ImageDraw.Draw(Image.new("L", (4, 4))).textlength(line, font=f)
        x0 = W / 2 - full_w / 2
        o = max(1, fs * 0.05)
        _text(im, (x0 + o, ty + o), sub, fs, (252, 238, 210), kind, anchor="lm", shadow=False, alpha=int(230 * ta))
        _text(im, (x0, ty), sub, fs, (150, 116, 78), kind, anchor="lm", shadow=False, alpha=int(255 * ta))
        # 指尖（寫字中才有）：一個小小的圓影子
        if q < w1 and shown < nch:
            tip_x = x0 + ImageDraw.Draw(Image.new("L", (4, 4))).textlength(sub, font=f)
            g = _gsp(fs * 0.35, (120, 90, 60))
            _ac(im, _fade(g, 0.5), int(tip_x - g.width / 2 + fs * 0.1), int(ty - g.height / 2 + fs * 0.2))
    out = np.asarray(im.convert("RGB")).astype(np.float32)
    # 濕沙：浪剛退的地方比較暗
    xs = np.arange(W, dtype=np.float32)
    ripple = (np.sin(xs / W * 9.0 + x.lt * 1.7) * 0.5 + np.sin(xs / W * 23.0 - x.lt * 2.3) * 0.25) * S * 0.012
    if i > 0 and q < 0.45:
        wet_edge = reach + ripple * 1.4
        y0 = int(max(0, wet_edge.min()))
        sub_ = out[y0:]
        yy = _yy(W, H)[y0:]
        m = np.clip((yy - wet_edge[None, :]) / (S * 0.06), 0, 1) * (0.2 * (1 - q / 0.45))
        sub_ *= (1 - m)[:, :, None]
    # 海水
    top = rest - (rest - reach) * wv - S * 0.02 * idle
    edge = top + ripple
    y0 = int(max(0, edge.min() - S * 0.03))
    yy = _yy(W, H)[y0:]
    dpt = (yy - edge[None, :])
    water = np.clip((yy - edge[None, :] * 0.5 - rest * 0.5) / (H * 0.2), 0, 1) * np.clip(dpt / (S * 0.1), 0, 1)
    inside = (dpt > 0).astype(np.float32)
    a_w = inside * (0.34 + 0.46 * water)
    c_sh, c_dp = np.array([150, 222, 214], np.float32), np.array([24, 126, 156], np.float32)
    col = c_sh + (c_dp - c_sh) * water[:, :, None]
    sub_ = out[y0:]
    sub_[:] = sub_ * (1 - a_w[:, :, None]) + col * a_w[:, :, None]
    # 白色浪花（邊緣一條＋後面幾條細的）
    fw = S * 0.018
    foam = np.clip(1 - np.abs(dpt - fw * 0.6) / fw, 0, 1) ** 1.5
    foam2 = np.clip(1 - np.abs(dpt - S * 0.06 - np.sin(xs / W * 15 + x.lt * 2)[None, :] * S * 0.008) / (fw * 0.4), 0, 1) * 0.5
    fa = np.clip(foam * 0.92 + foam2 * inside, 0, 1)
    sub_[:] = sub_ * (1 - fa[:, :, None]) + 250 * fa[:, :, None]
    return np.clip(out, 0, 255).astype(np.uint8)


# -------- 櫻花樹下
def _petal_pts(cx, cy, r, ang):
    """一片櫻花花瓣（尖端有個小缺口）。"""
    pts = []
    for k in range(12):
        t = k / 12 * math.pi * 2
        px, py = math.cos(t) * r * 1.0, math.sin(t) * r * 0.62
        if abs(math.cos(t) - 1) < 0.05:                 # 缺口
            px *= 0.78
        pts.append((cx + px * math.cos(ang) - py * math.sin(ang), cy + px * math.sin(ang) + py * math.cos(ang)))
    return pts


@lru_cache(maxsize=4)
def _sakura_bg(W, H):
    """粉藍天空、遠山、左右上角的櫻花樹枝開滿花（不透明 RGBA，快取）。"""
    S = min(W, H)
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    g = np.array([176, 214, 244], np.float32) * (1 - y) + np.array([252, 230, 238], np.float32) * y
    im = Image.fromarray(np.broadcast_to(g, (H, W, 3)).astype(np.uint8)).convert("RGBA")
    # 遠處粉色山丘（先畫遮罩再模糊，邊不會變黑）
    for k_, (col, base, amp) in enumerate((((244, 204, 220), 0.8, 0.06), ((238, 186, 206), 0.88, 0.04))):
        m = Image.new("L", (W // 4 + 1, H // 4 + 1), 0)
        w4, h4 = m.size
        pts = [(0, h4)] + [(w4 * j / 40, h4 * (base - amp * (0.6 * math.sin(j / 40 * 5.5 + k_ * 2) + 0.4 * math.sin(j / 40 * 13 + k_))))
                           for j in range(41)] + [(w4, h4)]
        ImageDraw.Draw(m).polygon(pts, fill=200)
        m = m.filter(ImageFilter.GaussianBlur(max(1, w4 * 0.006))).resize((W, H), Image.BILINEAR)
        hl = Image.new("RGBA", (W, H), col + (0,))
        hl.putalpha(m)
        im.alpha_composite(hl)
    # 樹枝＋花（畫在 2 倍大再縮小，邊比較平滑）
    q = 2
    lay = Image.new("RGBA", (W * q, H * q), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    rnd = random.Random(W * 11 + H)
    tips = []

    def branch(x0, y0, ang, ln, wd, depth):
        x1, y1 = x0 + math.cos(ang) * ln, y0 + math.sin(ang) * ln
        d.line([(x0, y0), (x1, y1)], fill=(78, 48, 48, 255), width=max(1, int(wd)))
        d.ellipse([x1 - wd / 2, y1 - wd / 2, x1 + wd / 2, y1 + wd / 2], fill=(78, 48, 48, 255))
        if depth <= 0 or ln < S * q * 0.02:
            tips.append((x1, y1))
            return
        tips.append(((x0 + x1) / 2, (y0 + y1) / 2))
        for da in (-0.45 - rnd.random() * 0.3, 0.3 + rnd.random() * 0.3):
            branch(x1, y1, ang + da, ln * (0.62 + rnd.random() * 0.12), wd * 0.62, depth - 1)
    land = W >= H
    L = S * q * (0.24 if land else 0.2)
    branch(-S * q * 0.02, H * q * 0.02, 0.35, L, S * q * 0.03, 4)
    branch(W * q + S * q * 0.02, H * q * 0.06, math.pi - 0.3, L * 0.85, S * q * 0.026, 4)
    pinks = [(255, 192, 208), (255, 214, 226), (248, 170, 192), (255, 236, 242)]
    for (tx, ty) in tips:
        for _ in range(5):
            fx, fy = tx + (rnd.random() - 0.5) * S * q * 0.06, ty + (rnd.random() - 0.5) * S * q * 0.05
            r = S * q * (0.008 + rnd.random() * 0.007)
            col = pinks[rnd.randrange(4)]
            for k in range(5):
                a = k / 5 * math.pi * 2 + rnd.random()
                px, py = fx + math.cos(a) * r * 0.9, fy + math.sin(a) * r * 0.9
                d.ellipse([px - r * 0.7, py - r * 0.7, px + r * 0.7, py + r * 0.7], fill=col + (255,))
            d.ellipse([fx - r * 0.3, fy - r * 0.3, fx + r * 0.3, fy + r * 0.3], fill=(236, 110, 140, 255))
    lay = lay.resize((W, H), Image.LANCZOS)
    im.alpha_composite(lay)
    return im


@_sc("櫻花樹下")
def _sakura(x: Ctx):
    """櫻花樹枝開滿花、花瓣一直飄；白色圓角相框照片慢慢推近、一張張淡入；粉紅字浮出來。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["櫻花樹下"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _sakura_bg(W, H).copy()
    # 柔和光點（散景）
    rnd = random.Random(x.seed + 4)
    for k in range(7):
        r0 = S * (0.04 + rnd.random() * 0.05)
        g = _gsp(r0, (255, 255, 255))
        px = (rnd.random() * W + x.lt * S * 0.01 * (1 + k % 3)) % (W + r0 * 2) - r0
        py = rnd.random() * H * 0.8
        _ac(im, _fade(g, 0.25 + 0.15 * math.sin(x.lt * 1.2 + k)), int(px - r0), int(py - r0))
    # 照片（白色圓角相框，慢慢推近，淡入換張）
    if land:
        ph = int(H * 0.56)
        pw = int(ph * 4 / 3)
        pcx, pcy = W / 2, H * 0.44
        ty = H * 0.86
    else:
        pw = int(W * 0.78)
        ph = int(pw * 1.1)
        pcx, pcy = W / 2, H * 0.45
        ty = H * 0.8
    bd = max(5, int(S * 0.016))

    def pic_of(k, qq):
        z = 1.0 + 0.07 * qq
        big = x.img(k, int(pw * z), int(ph * z))
        oy, ox = (big.shape[0] - ph) // 2, (big.shape[1] - pw) // 2
        return big[oy:oy + ph, ox:ox + pw]
    pic = pic_of(i, q)
    if i > 0 and lt < 0.6:
        a = _e(lt / 0.6)
        pic = (pic.astype(np.float32) * a + pic_of(i - 1, 1.0).astype(np.float32) * (1 - a)).astype(np.uint8)
    card = _round_img(np.asarray(_card_img(pic, bd).convert("RGB")), bd * 1.8)
    _drop(im, card, pcx, pcy, 0, 0.35)
    # 字（粉紅、白邊）
    line = ps[i % len(ps)]
    a = max(0.0, min(1.0, (lt - 0.4) / 0.6))
    if a > 0:
        kind = _k(line, "serif")
        fs = min(_fit(line, kind, W * (0.72 if land else 0.86), H * (0.1 if land else 0.065)), int(S * 0.1))
        _text(im, (W / 2, ty + (1 - _out(a)) * S * 0.02), line, fs, (214, 78, 118), kind, stroke=max(2, fs // 10),
              stroke_fill=(255, 255, 255), shadow=True, alpha=int(255 * a))
    # 花瓣飄（前面也有，會飄過照片）
    d = _dr(im)
    rnd = random.Random(x.seed + 8)
    cols = [(255, 190, 206, 235), (255, 214, 226, 235), (248, 168, 190, 235)]
    for k in range(30):
        sp = 0.06 + rnd.random() * 0.08
        r = S * (0.008 + rnd.random() * 0.008)
        px = (rnd.random() * W * 1.2 + x.lt * S * sp * 0.8 + math.sin(x.lt * 1.4 + k) * S * 0.03) % (W + r * 4) - r * 2
        py = (rnd.random() * H + x.lt * S * sp * 1.6) % (H + r * 4) - r * 2
        ang = x.lt * (1 + rnd.random() * 1.5) + k
        d.polygon(_petal_pts(px, py, r * (0.7 + 0.3 * abs(math.sin(x.lt * 2 + k))), ang), fill=cols[k % 3])
    return _np(im)


# ================================================================ v3.17 雪花水晶球
SCENES.update({
    "雪花水晶球": (5, "冬天的回憶|聖誕快樂|一起過冬天|願你溫暖|{year} 冬天",
              "深藍冬夜：照片在水晶球裡，每換一張球搖一下、雪花在球裡轉起來再慢慢落下，木頭底座金牌寫一句話，外面也飄雪（冬天、聖誕、下雪；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


@lru_cache(maxsize=4)
def _globe_bg(W, H):
    """冬夜：深藍漸層、暖色散景、下面木頭桌面（不透明 RGBA，快取）。"""
    S = min(W, H)
    land = W >= H
    im = Image.fromarray(_night_bg(W, H, (14, 26, 58), (34, 48, 88)).astype(np.uint8)).convert("RGBA")
    rnd = random.Random(W * 5 + H * 3)
    for k in range(14):
        r0 = S * (0.03 + rnd.random() * 0.05)
        col = [(255, 200, 120), (255, 170, 110), (200, 220, 255)][k % 3]
        g = _gsp(r0, col)
        _ac(im, _fade(g, 0.35 + rnd.random() * 0.3), int(rnd.random() * W - r0), int(rnd.random() * H * 0.7 - r0))
    ty = H * (0.86 if land else 0.8)
    y = np.linspace(0, 1, max(2, int(H - ty)), dtype=np.float32)[:, None, None]
    wood = np.array([96, 62, 40], np.float32) * (1 - y) + np.array([60, 36, 24], np.float32) * y
    tb = Image.fromarray(np.broadcast_to(wood, (int(H - ty), W, 3)).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(tb)
    for k in range(6):
        yy = tb.height * (0.15 + k * 0.16)
        d.line([(0, yy), (W, yy + S * 0.01 * math.sin(k))], fill=(70, 44, 28, 255), width=max(1, int(S * 0.003)))
    im.alpha_composite(tb, (0, int(ty)))
    return im


@lru_cache(maxsize=4)
def _globe_base(w, h):
    """水晶球的木頭底座＋金色名牌（RGBA）。"""
    q = 2
    W_, H_ = int(w * q), int(h * q)
    im = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([W_ * 0.12, 0, W_ * 0.88, H_ * 0.22], fill=(150, 100, 60, 255))
    d.polygon([(W_ * 0.12, H_ * 0.11), (W_ * 0.88, H_ * 0.11), (W_ * 0.98, H_ * 0.9), (W_ * 0.02, H_ * 0.9)], fill=(120, 74, 44, 255))
    d.ellipse([W_ * 0.02, H_ * 0.8, W_ * 0.98, H_], fill=(96, 58, 34, 255))
    d.polygon([(W_ * 0.02, H_ * 0.9), (W_ * 0.98, H_ * 0.9), (W_ * 0.98, H_ * 0.9), (W_ * 0.02, H_ * 0.9)], fill=(96, 58, 34, 255))
    # 亮面
    d.polygon([(W_ * 0.2, H_ * 0.16), (W_ * 0.3, H_ * 0.16), (W_ * 0.22, H_ * 0.86), (W_ * 0.1, H_ * 0.86)], fill=(170, 116, 72, 160))
    # 金牌
    d.rounded_rectangle([W_ * 0.2, H_ * 0.3, W_ * 0.8, H_ * 0.72], radius=H_ * 0.06, fill=(222, 182, 96, 255), outline=(255, 226, 150, 255), width=max(2, int(H_ * 0.025)))
    return im.resize((max(2, W_ // q), max(2, H_ // q)), Image.LANCZOS)


@lru_cache(maxsize=4)
def _globe_glass(R):
    """玻璃球的反光與邊（RGBA，蓋在照片上）。"""
    q = 2
    D = int(R * 2 * q)
    im = Image.new("RGBA", (D, D), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([0, 0, D - 1, D - 1], outline=(220, 236, 255, 200), width=max(2, int(D * 0.012)))
    # 邊緣淡藍（玻璃厚度）
    ring = Image.new("L", (D, D), 0)
    rd = ImageDraw.Draw(ring)
    rd.ellipse([0, 0, D - 1, D - 1], fill=90)
    rd.ellipse([D * 0.06, D * 0.06, D * 0.94, D * 0.94], fill=0)
    ring = ring.filter(ImageFilter.GaussianBlur(D * 0.02))
    blue = Image.new("RGBA", (D, D), (200, 226, 255, 0))
    blue.putalpha(ring)
    im.alpha_composite(blue)
    # 左上大反光弧、右下小反光
    hl = Image.new("L", (D, D), 0)
    hd = ImageDraw.Draw(hl)
    hd.arc([D * 0.1, D * 0.1, D * 0.9, D * 0.9], 200, 250, fill=200, width=int(D * 0.04))
    hd.ellipse([D * 0.7, D * 0.66, D * 0.76, D * 0.72], fill=150)
    hl = hl.filter(ImageFilter.GaussianBlur(D * 0.008))
    wh = Image.new("RGBA", (D, D), (255, 255, 255, 0))
    wh.putalpha(hl)
    im.alpha_composite(wh)
    return im.resize((int(R * 2), int(R * 2)), Image.LANCZOS)


@_sc("雪花水晶球")
def _snow_globe(x: Ctx):
    """照片在水晶球裡；換張時球搖一下、雪在球裡轉起來再慢慢落下；底座金牌寫一句；外面也飄雪。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["雪花水晶球"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _globe_bg(W, H).copy()
    R = int(S * (0.34 if land else 0.46))
    cx, cy = W / 2, H * (0.4 if land else 0.45)
    shake = math.sin(lt * 26) * S * 0.012 * max(0.0, 1 - lt / 0.6)
    gx = cx + shake
    # 底座（在球下面）
    bw, bh = int(R * 1.7), int(R * 0.62)
    by = cy + R * 0.78
    base = _globe_base(bw, bh).copy()
    line = ps[i % len(ps)]
    ta = max(0.0, min(1.0, (lt - 0.3) / 0.5))
    fs = min(_fit(line, _k(line, "serif"), bw * 0.54, bh * 0.28), int(S * 0.07))
    _text(base, (bw / 2, bh * 0.51), line, fs, (110, 52, 20), _k(line, "serif"), shadow=False, alpha=int(255 * ta))
    sh = _gsp(R * 0.9, (0, 0, 0))
    _ac(im, _fade(sh, 0.5), int(cx - sh.width / 2), int(by + bh * 0.8 - sh.height / 2))
    _ac(im, base, int(gx - bw / 2), int(by))
    # 球裡的照片（圓形，微微推近；換張淡入）
    D = R * 2
    z = 1.0 + 0.06 * q
    big = x.img(i, int(D * z), int(D * z))
    o = (big.shape[0] - D) // 2
    pic = big[o:o + D, o:o + D]
    if i > 0 and lt < 0.5:
        pb = x.img(i - 1, int(D * 1.06), int(D * 1.06))
        o2 = (pb.shape[0] - D) // 2
        a = _e(lt / 0.5)
        pic = (pic.astype(np.float32) * a + pb[o2:o2 + D, o2:o2 + D].astype(np.float32) * (1 - a)).astype(np.uint8)
    inner = _circle_img(np.ascontiguousarray(pic))
    _ac(im, inner, int(gx - R), int(cy - R))
    # 球裡的雪：換張時轉起來（速度慢慢變小），一直往下落，只在球裡
    d = _dr(im)
    rnd = random.Random(x.seed + 13)
    spin = 2.2 * max(0.0, 1 - lt / (seg * 0.7)) if (i > 0 or x.lt > 0.2) else 0.0
    for k in range(60):
        r0 = rnd.random() ** 0.5 * R * 0.9
        a0 = rnd.random() * math.pi * 2 + spin * lt * (0.6 + rnd.random())
        fall = (lt * R * (0.06 + rnd.random() * 0.08)) % (R * 1.8)
        px = gx + math.cos(a0) * r0
        py = cy + math.sin(a0) * r0 * 0.9 + fall - R * 0.2
        if (px - gx) ** 2 + (py - cy) ** 2 > (R * 0.93) ** 2:
            py = py - R * 1.8 * (1 if py > cy else 0)
            if (px - gx) ** 2 + (py - cy) ** 2 > (R * 0.93) ** 2:
                continue
        rr = S * (0.003 + rnd.random() * 0.004)
        d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(255, 255, 255, 220))
    glass = _globe_glass(R)
    _ac(im, glass, int(gx - R), int(cy - R))
    # 外面飄雪
    d = _dr(im)
    rnd = random.Random(x.seed + 17)
    for k in range(40):
        sp = 0.04 + rnd.random() * 0.06
        px = (rnd.random() * W + math.sin(x.lt * 0.9 + k) * S * 0.02) % W
        py = (rnd.random() * H + x.lt * S * sp * 1.5) % H
        rr = S * (0.002 + rnd.random() * 0.004)
        d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(255, 255, 255, 170))
    return _np(im)


# ================================================================ v3.17 終點衝線
SCENES.update({
    "終點衝線": (5, "衝過終點！|第一名|全力以赴|勇往直前|{year} 運動會",
             "運動會跑道正面：照片像選手從遠方衝過來、越跑越快（速度線、背號），撞斷終點彩帶、彩紙噴出、計時板停在成績，"
             "觀眾席閃光燈（運動會、比賽、畢業、加油；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _trk(W, H):
    """跑道的幾何：地平線、消失點、終點線位置、跑道半寬（隨 y 變）。"""
    land = W >= H
    yh = H * (0.36 if land else 0.3)
    yf = H * (0.84 if land else 0.8)
    TW = W * (0.62 if land else 0.95)                    # 畫面最下面的跑道半寬

    def hw(y):
        return TW * max(0.0, (y - yh) / (H - yh))

    return yh, yf, hw


@lru_cache(maxsize=4)
def _stadium_bg(W, H):
    """運動場（正面看跑道）：看台人群、廣告牆、草地、紅跑道 8 道、終點格子線（不透明 RGBA，快取）。"""
    S = min(W, H)
    yh, yf, hw = _trk(W, H)
    cx = W / 2
    im = Image.fromarray(_night_bg(W, H, (18, 26, 52), (44, 54, 84)).astype(np.uint8)).convert("RGBA")
    # 看台人群：一排排彩色小點（模糊）
    crowd = Image.new("RGBA", (W, int(yh)), (0, 0, 0, 0))
    cd = ImageDraw.Draw(crowd)
    rnd = random.Random(W * 7 + H)
    cols = [(230, 80, 70), (250, 200, 70), (90, 160, 240), (240, 240, 240), (120, 200, 120), (250, 140, 60), (200, 110, 220)]
    rows = 9
    for r in range(rows):
        y = yh * (0.3 + 0.62 * r / rows)
        rr = S * (0.006 + 0.006 * r / rows)
        x = -rr
        while x < W + rr:
            c = cols[rnd.randrange(len(cols))]
            k = 0.55 + 0.3 * r / rows
            cd.ellipse([x - rr, y - rr * 1.2, x + rr, y + rr * 1.2], fill=tuple(int(v * k) for v in c) + (255,))
            x += rr * (2.2 + rnd.random() * 0.8)
    crowd = crowd.filter(ImageFilter.GaussianBlur(max(1, S * 0.002)))
    im.alpha_composite(crowd)
    d = ImageDraw.Draw(im, "RGBA")
    # 看台上方兩盞大燈
    for lx in (W * 0.12, W * 0.88):
        g = _gsp(S * 0.12, (255, 246, 220))
        _ac(im, _fade(g, 0.8), int(lx - g.width / 2), int(-g.height * 0.35))
    # 廣告牆
    wy0, wy1 = yh - S * 0.05, yh
    d.rectangle([0, wy0, W, wy1], fill=(24, 82, 170, 255))
    d.line([(0, wy0), (W, wy0)], fill=(250, 220, 90, 255), width=max(1, int(S * 0.004)))
    fs = int(S * 0.03)
    lab = "   ".join(["FINISH ★ SPORTS DAY ★"] * max(4, int(W / (fs * 8))))
    _text(im, (W / 2, (wy0 + wy1) / 2), lab, fs, (235, 240, 255), "title", shadow=False)
    # 草地
    d.rectangle([0, yh, W, H], fill=(58, 140, 70, 255))
    gr = np.array(im).astype(np.float32)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    dy = np.maximum(0.0, np.arange(H, dtype=np.float32)[:, None] - yh)
    stripe = (np.sin(dy ** 0.7 * 0.9) > 0) * 8              # 草地割草紋（越近越寬）
    m = (np.arange(H)[:, None] >= yh)
    gr[:, :, 1] += (stripe * m).astype(np.float32)
    gr[:, :, :3] *= (0.85 + 0.15 * yy)[:, :, None]
    im = Image.fromarray(np.clip(gr, 0, 255).astype(np.uint8), "RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    # 紅跑道（梯形）、白邊
    pts = [(cx - hw(yh + 1), yh + 1), (cx + hw(yh + 1), yh + 1), (cx + hw(H), H), (cx - hw(H), H)]
    d.polygon(pts, fill=(184, 72, 54, 255))
    # 遠的地方暗一點
    tr = np.array(im).astype(np.float32)
    k = np.clip((np.arange(H, dtype=np.float32) - yh) / (H - yh), 0, 1)[:, None]
    red = (np.abs(tr[:, :, 0] - 184) < 2) & (np.abs(tr[:, :, 1] - 72) < 2)
    shade = (0.72 + 0.28 * k)
    for c in range(3):
        tr[:, :, c] = np.where(red, tr[:, :, c] * shade, tr[:, :, c])
    rng = np.random.default_rng(5)
    grain = rng.normal(0, 6, (H, W)).astype(np.float32)
    for c in range(3):
        tr[:, :, c] = np.where(red, tr[:, :, c] + grain, tr[:, :, c])
    im = Image.fromarray(np.clip(tr, 0, 255).astype(np.uint8), "RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    lw_ = max(1, int(S * 0.004))
    for kk in range(9):
        u = kk / 8 - 0.5
        d.line([(cx + u * 2 * hw(yh + 1), yh + 1), (cx + u * 2 * hw(H), H)], fill=(245, 245, 245, 230), width=lw_)
    # 終點格子線
    bh = (H - yh) * 0.05
    for r in range(2):
        y0 = yf + r * bh / 2
        y1 = y0 + bh / 2
        N = 24
        for j in range(N):
            if (j + r) % 2:
                continue
            u0, u1 = j / N - 0.5, (j + 1) / N - 0.5
            d.polygon([(cx + u0 * 2 * hw(y0), y0), (cx + u1 * 2 * hw(y0), y0), (cx + u1 * 2 * hw(y1), y1), (cx + u0 * 2 * hw(y1), y1)],
                      fill=(250, 250, 250, 255))
        for j in range(N):
            if not (j + r) % 2:
                continue
            u0, u1 = j / N - 0.5, (j + 1) / N - 0.5
            d.polygon([(cx + u0 * 2 * hw(y0), y0), (cx + u1 * 2 * hw(y0), y0), (cx + u1 * 2 * hw(y1), y1), (cx + u0 * 2 * hw(y1), y1)],
                      fill=(30, 30, 30, 255))
    return im


@lru_cache(maxsize=8)
def _bib_card(w, h, num):
    """白邊照片卡的背號（紅條、大號碼）RGBA。"""
    q = 2
    bw, bh = int(w * q), int(h * q)
    im = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=bh * 0.1, fill=(252, 252, 248, 255), outline=(200, 200, 200, 255), width=max(1, bh // 40))
    d.rectangle([bh * 0.06, bh * 0.08, bw - bh * 0.06, bh * 0.26], fill=(220, 40, 40, 255))
    for px in (bh * 0.14, bw - bh * 0.14):
        d.ellipse([px - bh * 0.035, bh * 0.36 - bh * 0.035, px + bh * 0.035, bh * 0.36 + bh * 0.035], fill=(160, 160, 160, 255))
    f = _font("latin", int(bh * 0.6))
    d.text((bw / 2, bh * 0.66), str(num), font=f, fill=(25, 25, 30, 255), anchor="mm")
    return im.resize((max(2, int(w)), max(2, int(h))), Image.LANCZOS)


def _tape(d, x0, y0, x1, y1, th, t, col=(230, 30, 40)):
    """一段飄動的彩帶（從 (x0,y0) 到 (x1,y1)，中間微微下垂、波動）。"""
    n = 18
    top, bot = [], []
    L = math.hypot(x1 - x0, y1 - y0) or 1
    nx, ny = -(y1 - y0) / L, (x1 - x0) / L
    for k in range(n + 1):
        u = k / n
        sag = math.sin(u * math.pi) * L * 0.02 + math.sin(u * 7 + t * 9) * th * 0.5 * u
        px, py = x0 + (x1 - x0) * u + nx * sag, y0 + (y1 - y0) * u + ny * sag
        top.append((px - nx * th / 2, py - ny * th / 2))
        bot.append((px + nx * th / 2, py + ny * th / 2))
    d.polygon(top + bot[::-1], fill=col + (255,))
    d.line(top, fill=(255, 120, 120, 255), width=max(1, int(th * 0.2)))


@_sc("終點衝線")
def _finish_line(x: Ctx):
    """照片像選手從遠方衝過來（越跑越快、速度線、背號），撞斷終點彩帶、彩紙噴出、計時板停住、字跳出來。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    yh, yf, hw = _trk(W, H)
    cx = W / 2
    ps = _parts(x.text, SCENES["終點衝線"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    T = max(0.5, min(1.5, seg * 0.38))                  # 跑到終點的時間
    p = min(1.0, lt / T)
    hit = lt >= T
    im = _stadium_bg(W, H).copy()
    d = _dr(im)
    # 觀眾席閃光燈
    rnd = random.Random(x.seed + i * 31 + int(x.lt * 8))
    for k in range(5):
        if rnd.random() < 0.5:
            g = _gsp(S * (0.012 + rnd.random() * 0.012), (255, 255, 255))
            _ac(im, g, int(rnd.random() * W), int(yh * (0.3 + rnd.random() * 0.55)))
    # 速度線（從消失點往外）
    if not hit:
        rr = random.Random(x.seed + 7)
        for k in range(26):
            a0 = math.radians(10 + rr.random() * 160)       # 只往下（看台上不畫）
            sp = (rr.random() + lt * (1.2 + p * 2.5)) % 1.0
            r0 = S * (0.1 + sp * 0.9)
            r1 = r0 + S * (0.05 + 0.18 * p)
            al = int(150 * p * (1 - sp * 0.6))
            d.line([(cx + math.cos(a0) * r0, yh + math.sin(a0) * r0 * 0.7), (cx + math.cos(a0) * r1, yh + math.sin(a0) * r1 * 0.7)],
                   fill=(255, 255, 255, al), width=max(1, int(S * 0.003)))
    # 照片卡（越來越近：大小 = 1/(距離)）
    if land:
        cw, ch = int(W * 0.34), int(H * 0.5)
    else:
        cw, ch = int(W * 0.74), int(H * 0.44)
    cy_f = H * (0.55 if land else 0.56)
    sc = 1.0 / (1 + 9 * (1 - p))
    out = max(0.0, (lt - (seg - 0.32)) / 0.32) if i < n - 1 else 0.0   # 最後衝出畫面（換下一位）
    if hit:
        bt = lt - T
        sc = 1 + 0.06 * math.sin(bt * 14) * math.exp(-bt * 5) + 0.035 * min(1.0, bt / max(0.1, seg - T))
    sc *= 1 + _e(out) * 0.6
    ccy = yh + (cy_f - yh) * ((1.0 / (1 + 9 * (1 - p)) - 0.1) / 0.9) + _e(out) * H * 0.9   # 衝出畫面下方
    b = max(2, int(S * 0.016))
    pic = x.img(i, cw - b * 2, ch - b * 2)
    card = _card_img(pic, b)
    bw_ = int(cw * 0.3)
    bib = _bib_card(bw_, int(bw_ * 0.62), i + 1)
    card.alpha_composite(bib.rotate(-6, expand=True, resample=Image.BILINEAR), (int(cw - bw_ * 1.12), int(ch - bw_ * 0.78)))
    w2, h2 = max(4, int(cw * sc)), max(4, int(ch * sc))
    cimg = card.resize((w2, h2), Image.BILINEAR)
    ang = 0.0 if hit else round(math.sin(lt * 16) * 4 * p, 0)
    # 地上的影子
    sh = _gsp(max(4, w2 * 0.45), (0, 0, 0))
    sh = sh.resize((sh.width, max(2, sh.height // 4)))
    _ac(im, _fade(sh, 0.45), int(cx - sh.width / 2), int(ccy + h2 * 0.5 - sh.height / 2))
    _drop(im, cimg, cx, ccy, ang, shadow=0.45)
    d = _dr(im)
    # 終點柱子＋彩帶
    ty = yf - (H - yh) * 0.16
    px0, px1 = cx - hw(yf) * 1.03, cx + hw(yf) * 1.03
    pw = max(3, int(S * 0.012))
    for px in (px0, px1):
        d.rectangle([px - pw, ty - S * 0.04, px + pw, yf], fill=(240, 240, 240, 255))
        d.rectangle([px - pw, ty - S * 0.04, px + pw, ty - S * 0.02], fill=(220, 40, 40, 255))
    th = max(3, S * 0.016)
    if not hit:
        _tape(d, px0, ty, px1, ty, th, x.lt)
    else:
        bt = lt - T
        L = (px1 - px0) / 2
        fall = min(1.0, bt / 0.7)
        for sgn, ox in ((1, px0), (-1, px1)):
            a = math.radians(70 * _out(fall) + math.sin(bt * 10) * 10 * (1 - fall))
            ex = ox + sgn * math.cos(a) * L * 0.95
            ey = ty + math.sin(a) * L * 0.95
            _tape(d, ox, ty, ex, ey, th, x.lt + sgn)
        if bt < 1.6:
            _confetti(d, W, H, bt, x.seed + i, cx - W * 0.25, yf, a=max(0.0, 1 - bt / 1.6))
            _confetti(d, W, H, bt, x.seed + i + 50, cx + W * 0.25, yf, a=max(0.0, 1 - bt / 1.6))
        if bt < 0.12:                                   # 撞線閃一下
            fl = Image.new("RGBA", (W, H), (255, 255, 255, int(150 * (1 - bt / 0.12))))
            im.alpha_composite(fl)
    # 計時板（上方）
    bw2, bh2 = (W * 0.4, H * 0.22) if land else (W * 0.84, H * 0.15)
    bx, by = cx - bw2 / 2, S * 0.03
    d = _dr(im)
    d.rounded_rectangle([bx, by, bx + bw2, by + bh2], radius=bh2 * 0.12, fill=(16, 18, 24, 235),
                        outline=(250, 200, 60, 255), width=max(2, int(S * 0.005)))
    tsec = 9.2 + (i * 0.37) % 1.5 + 2.4 * p
    tstr = f"00:{tsec:05.2f}"
    tcol = (255, 170, 40) if not hit else (255, 220, 60)
    blink = hit and int((lt - T) * 6) % 2 == 0 and lt - T < 0.9
    if not blink:
        fs = min(_fit(tstr, "latin", bw2 * 0.6, bh2 * 0.38), int(S * 0.08))
        _text(im, (cx, by + bh2 * 0.3), tstr, fs, tcol, "latin", shadow=False)
    line = ps[i % len(ps)]
    if hit:
        a = _back(min(1.0, (lt - T) / 0.4))
        fs = min(_fit(line, _k(line), bw2 * 0.86, bh2 * 0.34), int(S * 0.075))
        _text(im, (cx, by + bh2 * 0.72), line, max(6, int(fs * (0.6 + 0.4 * a))), (255, 255, 255), _k(line),
              stroke=max(1, fs // 14), stroke_fill=(180, 30, 30), alpha=int(255 * min(1.0, (lt - T) / 0.2)))
    else:
        fs = min(_fit("GO!", "latin", bw2 * 0.3, bh2 * 0.3), int(S * 0.06))
        _text(im, (cx, by + bh2 * 0.72), f"LANE {i + 1}", fs, (140, 200, 255), "latin", shadow=False)
    return _np(im)


# ================================================================ v3.17 頒獎台
SCENES.update({
    "頒獎台": (3, "冠軍就是你|最佳表現獎|全家都是第一名|{year} 年度最佳",
            "聚光燈下的頒獎台：第三名、第二名、第一名照片依序彈上台（銅、銀、金框），冠軍戴上金牌、光芒轉動、彩紙落下（三張一組；字：一組一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


@lru_cache(maxsize=4)
def _award_bg(W, H):
    """頒獎舞台：深紫藍漸層、背板星光、三道聚光燈、地板反光、頒獎台（不透明 RGBA，快取）。"""
    S = min(W, H)
    land = W >= H
    im = Image.fromarray(_night_bg(W, H, (20, 16, 48), (52, 30, 70)).astype(np.uint8)).convert("RGBA")
    rnd = random.Random(W + H * 11)
    for k in range(30):
        g = _gsp(S * (0.004 + rnd.random() * 0.01), (255, 236, 200))
        _ac(im, _fade(g, 0.4 + rnd.random() * 0.5), int(rnd.random() * W), int(rnd.random() * H * 0.55))
    fy = H * (0.84 if land else 0.78)
    fl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(fl).rectangle([0, fy, W, H], fill=(30, 22, 44, 255))
    im.alpha_composite(fl)
    # 聚光燈（光錐）
    cone = Image.new("L", (W, H), 0)
    cd = ImageDraw.Draw(cone)
    geo = _podium_geo(W, H)
    for (bx, top, bw_) in geo:
        cd.polygon([(bx - S * 0.04, 0), (bx + S * 0.04, 0), (bx + bw_ * 0.75, fy + S * 0.02), (bx - bw_ * 0.75, fy + S * 0.02)], fill=46)
        cd.ellipse([bx - bw_ * 0.8, fy - S * 0.01, bx + bw_ * 0.8, fy + S * 0.05], fill=70)
    cone = cone.filter(ImageFilter.GaussianBlur(S * 0.02))
    lay = Image.new("RGBA", (W, H), (255, 244, 210, 0))
    lay.putalpha(cone)
    im.alpha_composite(lay)
    # 頒獎台三塊
    d = ImageDraw.Draw(im)
    cols = {0: (236, 236, 244), 1: (220, 222, 232), 2: (210, 212, 224)}
    for k, (bx, top, bw_) in enumerate(geo):
        c = cols[k]
        d.rectangle([bx - bw_ / 2, top, bx + bw_ / 2, fy + S * 0.01], fill=c + (255,))
        d.rectangle([bx - bw_ / 2, top, bx + bw_ / 2, top + S * 0.018], fill=(40, 90, 190, 255))
        d.line([(bx + bw_ / 2 - 1, top), (bx + bw_ / 2 - 1, fy)], fill=(170, 172, 186, 255), width=max(1, int(S * 0.004)))
        num = str([1, 2, 3][k])
        fs = int(min(bw_ * 0.5, (fy - top) * 0.6))
        _text(im, (bx, (top + fy) / 2 + S * 0.01), num, fs, (40, 90, 190), "latin", shadow=False)
    # 地板倒影
    hh = int(min(H - fy, fy) )
    if hh > 4:
        ref = im.crop((0, int(fy - hh), W, int(fy))).transpose(Image.FLIP_TOP_BOTTOM)
        g = np.linspace(0.28, 0, hh, dtype=np.float32)[:, None] * np.ones((1, W), np.float32)
        ref.putalpha(Image.fromarray((g * 255).astype(np.uint8)))
        im.alpha_composite(ref, (0, int(fy)))
    return im


def _podium_geo(W, H):
    """回傳 [(中心 x, 台面 y, 寬)]：順序 第一名、第二名、第三名。"""
    S = min(W, H)
    land = W >= H
    fy = H * (0.84 if land else 0.78)
    bw_ = W * (0.24 if land else 0.32)
    cx = W / 2
    hs = (S * 0.2, S * 0.13, S * 0.08) if land else (S * 0.42, S * 0.3, S * 0.2)
    return [(cx, fy - hs[0], bw_), (cx - bw_, fy - hs[1], bw_), (cx + bw_, fy - hs[2], bw_)]


@_sc("頒獎台")
def _award(x: Ctx):
    """第三名、第二名、第一名照片依序彈上頒獎台，冠軍掛金牌、光芒、彩紙；上方紅緞帶寫字。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["頒獎台"][1], 1)
    m = max(1, len(x.media))
    groups = max(1, min(2, (m + 2) // 3))
    gi, q = _seg(x, groups)
    seg = x.dur / groups
    lt = q * seg
    im = _award_bg(W, H).copy()
    geo = _podium_geo(W, H)
    st = min(0.55, seg * 0.14)                          # 每一名上台間隔
    order = [2, 1, 0]                                   # 第三名先上
    frames = [(232, 190, 70), (205, 208, 220), (196, 128, 70)]
    t1 = st * 2 + 0.35                                  # 冠軍落定時間
    # 冠軍光芒（在照片後面）
    if lt > t1:
        bx, top, bw_ = geo[0]
        R = S * 0.5
        a = min(1.0, (lt - t1) / 0.5)
        ray = Image.new("RGBA", (int(R * 2), int(R * 2)), (0, 0, 0, 0))
        rd = ImageDraw.Draw(ray)
        for k in range(16):
            an = math.radians(k * 22.5 + (lt - t1) * 25)
            rd.polygon([(R, R), (R + math.cos(an - 0.07) * R, R + math.sin(an - 0.07) * R),
                        (R + math.cos(an + 0.07) * R, R + math.sin(an + 0.07) * R)], fill=(255, 220, 120, int(70 * a)))
        ray = ray.filter(ImageFilter.GaussianBlur(S * 0.006))
        ch0 = bw_ * 0.9 * (1.0 if land else 1.25)
        _ac(im, ray, int(bx - R), int(top - ch0 * 0.5 - R))
    for j, k in enumerate(order):
        tk = lt - j * st
        if tk <= 0:
            continue
        bx, top, bw_ = geo[k]
        cw = int(bw_ * (0.9 if k == 0 else 0.8))
        ch_ = int(cw * (1.0 if land else 1.25))
        b = max(2, int(S * 0.012))
        pic = x.img(gi * 3 + k, cw - b * 2, ch_ - b * 2)
        card = _card_img(pic, b, color=frames[k])
        p = min(1.0, tk / 0.35)
        yy = top - ch_ / 2 - S * 0.01 - (1 - _out(p)) * H * 0.6
        if p >= 1:
            yy += -abs(math.sin((tk - 0.35) * 10)) * S * 0.03 * math.exp(-(tk - 0.35) * 6)
        ang = (k - 0.5) * 3 if k else 0
        _drop(im, card, bx, yy, ang, shadow=0.5)
        # 名次牌
        tag = ["1st", "2nd", "3rd"][k]
        fs = int(S * (0.04 if k == 0 else 0.032))
        _text(im, (bx, yy + ch_ / 2 - fs * 0.2), tag, fs, frames[k], "latin", stroke=max(1, fs // 10), stroke_fill=(40, 30, 20),
              alpha=int(255 * p))
        # 冠軍金牌
        if k == 0 and lt > t1:
            md = min(1.0, (lt - t1) / 0.4)
            mx, my = bx + cw * 0.3, yy + ch_ * 0.12 - (1 - _out(md)) * S * 0.2
            r = S * 0.05
            d = _dr(im)
            d.polygon([(mx - r * 0.5, my - r * 2.2), (mx - r * 0.1, my - r * 2.2), (mx + r * 0.25, my - r * 0.8), (mx - r * 0.15, my - r * 0.8)],
                      fill=(210, 40, 40, int(255 * md)))
            d.polygon([(mx + r * 0.5, my - r * 2.2), (mx + r * 0.1, my - r * 2.2), (mx - r * 0.25, my - r * 0.8), (mx + r * 0.15, my - r * 0.8)],
                      fill=(40, 80, 200, int(255 * md)))
            d.ellipse([mx - r, my - r, mx + r, my + r], fill=(236, 186, 60, int(255 * md)), outline=(255, 232, 150, int(255 * md)),
                      width=max(1, int(r * 0.12)))
            _text(im, (mx, my), "1", int(r * 1.1), (150, 96, 20), "latin", shadow=False, alpha=int(255 * md))
            sh = (lt * 0.8) % 1.4
            if sh < 1:
                g = _gsp(r * 0.5, (255, 255, 255))
                _ac(im, _fade(g, 0.9 * (1 - abs(sh - 0.5) * 2)), int(mx - r + sh * r * 2 - g.width / 2), int(my - r * 0.4 - g.height / 2))
    if lt > t1:
        bt = lt - t1
        d = _dr(im)
        fy_ = H * (0.84 if land else 0.78)
        if bt < 1.8:
            for sx_ in (0.12, 0.88):
                _confetti(d, W, H, bt, x.seed + gi * 9 + int(sx_ * 10), W * sx_, fy_, a=max(0.0, 1 - bt / 1.8), n=34)
    # 上方紅緞帶標題
    line = ps[gi % len(ps)]
    a = min(1.0, max(0.0, (lt - 0.1) / 0.4))
    rw, rh = (W * 0.56, H * 0.13) if land else (W * 0.74, H * 0.075)
    rx, ry = W / 2, S * 0.1 if land else H * 0.11
    d = _dr(im)
    sc_ = 0.6 + 0.4 * _back(a)
    hw_, hh_ = rw / 2 * sc_, rh / 2 * sc_
    tail = rh * 0.6
    al = int(255 * a)
    for sgn in (-1, 1):
        ex = rx + sgn * hw_
        d.polygon([(ex - sgn * tail * 0.3, ry - hh_ * 0.7 + rh * 0.18), (ex + sgn * tail, ry - hh_ * 0.7 + rh * 0.18),
                   (ex + sgn * tail * 0.6, ry + rh * 0.18), (ex + sgn * tail, ry + hh_ * 0.7 + rh * 0.18),
                   (ex - sgn * tail * 0.3, ry + hh_ * 0.7 + rh * 0.18)], fill=(150, 20, 30, al))
    d.rectangle([rx - hw_, ry - hh_, rx + hw_, ry + hh_], fill=(205, 34, 44, al))
    d.line([(rx - hw_, ry - hh_ * 0.78), (rx + hw_, ry - hh_ * 0.78)], fill=(250, 210, 100, al), width=max(1, int(S * 0.003)))
    d.line([(rx - hw_, ry + hh_ * 0.78), (rx + hw_, ry + hh_ * 0.78)], fill=(250, 210, 100, al), width=max(1, int(S * 0.003)))
    fs = min(_fit(line, _k(line), hw_ * 1.7, hh_ * 1.2), int(S * 0.08))
    _text(im, (rx, ry), line, fs, (255, 236, 170), _k(line), alpha=al)
    return _np(im)


# ================================================================ v3.17 新居入厝
SCENES.update({
    "新居入厝": (4, "喬遷之喜|歡迎來我家|新家新開始|{year} 入厝",
             "白天的新房子：木門兩扇往裡打開、暖光照出來、門裡是照片（換張時光閃一下），門上木匾金字、兩邊紅對聯「入厝大吉」「闔家平安」、"
             "紅燈籠輕晃、彩紙飄（搬家、入厝、新家；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _house_geo(W, H):
    """門的位置大小：(門左, 門上, 門寬, 門高, 地面 y)。"""
    land = W >= H
    dw = W * (0.3 if land else 0.6)
    dh = H * (0.58 if land else 0.42)
    gy = H * (0.9 if land else 0.82)
    return W / 2 - dw / 2, gy - dh, dw, dh, gy


@lru_cache(maxsize=4)
def _house_bg(W, H):
    """藍天白雲、屋頂、米白牆、窗戶、台階、盆栽、對聯（門的地方留空，不透明 RGBA，快取）。"""
    S = min(W, H)
    land = W >= H
    dx, dy, dw, dh, gy = _house_geo(W, H)
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    sky = np.array([110, 170, 230], np.float32) * (1 - y) + np.array([210, 232, 250], np.float32) * y
    im = Image.fromarray(np.broadcast_to(sky, (H, W, 3)).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    rnd = random.Random(W * 3 + H)
    for k in range(4):                                   # 白雲
        cx_, cy_ = rnd.random() * W, H * (0.06 + rnd.random() * 0.14)
        r = S * (0.04 + rnd.random() * 0.03)
        for j in range(5):
            d.ellipse([cx_ + (j - 2) * r * 0.8 - r, cy_ - r * (0.6 + 0.4 * (j % 2)), cx_ + (j - 2) * r * 0.8 + r, cy_ + r * 0.5],
                      fill=(255, 255, 255, 230))
    # 房子牆
    hw_ = dw * (2.6 if land else 1.45)
    top = dy - dh * (0.32 if land else 0.3)
    wx0, wx1 = W / 2 - hw_ / 2, W / 2 + hw_ / 2
    d.rectangle([wx0, top, wx1, gy], fill=(246, 236, 214, 255))
    for k in range(int((gy - top) / (S * 0.03)) + 1):     # 牆面淡淡的橫紋
        yy = top + k * S * 0.03
        d.line([(wx0, yy), (wx1, yy)], fill=(232, 220, 196, 255), width=1)
    # 屋頂
    rh = S * (0.2 if land else 0.16)
    d.polygon([(wx0 - S * 0.04, top + 2), (W / 2, top - rh), (wx1 + S * 0.04, top + 2)], fill=(170, 64, 48, 255))
    for k in range(1, 6):
        f = k / 6
        d.line([(wx0 - S * 0.04 + (W / 2 - wx0 + S * 0.04) * f, top + 2 - rh * f), (wx1 + S * 0.04 - (wx1 + S * 0.04 - W / 2) * f, top + 2 - rh * f)],
               fill=(140, 48, 36, 255), width=max(1, int(S * 0.004)))
    d.rectangle([wx0 - S * 0.04, top, wx1 + S * 0.04, top + S * 0.018], fill=(120, 40, 30, 255))
    # 窗戶（橫式兩邊各一個）
    if land:
        for sx in (-1, 1):
            wx = W / 2 + sx * (dw / 2 + (hw_ / 2 - dw / 2) / 2)
            ww, wh = dw * 0.5, dh * 0.42
            wy = dy + dh * 0.12
            d.rectangle([wx - ww / 2 - S * 0.01, wy - S * 0.01, wx + ww / 2 + S * 0.01, wy + wh + S * 0.01], fill=(255, 255, 255, 255))
            d.rectangle([wx - ww / 2, wy, wx + ww / 2, wy + wh], fill=(150, 196, 230, 255))
            d.line([(wx, wy), (wx, wy + wh)], fill=(255, 255, 255, 255), width=max(2, int(S * 0.008)))
            d.line([(wx - ww / 2, wy + wh / 2), (wx + ww / 2, wy + wh / 2)], fill=(255, 255, 255, 255), width=max(2, int(S * 0.008)))
            d.polygon([(wx - ww / 2, wy + wh * 0.1), (wx - ww * 0.1, wy), (wx - ww * 0.0, wy), (wx - ww / 2, wy + wh * 0.3)], fill=(255, 255, 255, 90))
            d.rectangle([wx - ww / 2 - S * 0.02, wy + wh + S * 0.01, wx + ww / 2 + S * 0.02, wy + wh + S * 0.03], fill=(150, 110, 70, 255))
            for j in range(5):                           # 窗台花
                fx_ = wx - ww / 2 + ww * (j + 0.5) / 5
                d.ellipse([fx_ - S * 0.014, wy + wh - S * 0.004, fx_ + S * 0.014, wy + wh + S * 0.022],
                          fill=[(240, 90, 110), (255, 200, 70), (250, 140, 170)][j % 3] + (255,))
    # 地面、台階
    d.rectangle([0, gy, W, H], fill=(120, 170, 90, 255))
    d.rectangle([wx0 - S * 0.04, gy - S * 0.004, wx1 + S * 0.04, gy + S * 0.02], fill=(190, 186, 178, 255))
    d.rectangle([dx - S * 0.05, gy, dx + dw + S * 0.05, gy + S * 0.035], fill=(206, 200, 190, 255))
    d.rectangle([dx - S * 0.08, gy + S * 0.035, dx + dw + S * 0.08, gy + S * 0.07], fill=(186, 180, 170, 255))
    # 門框
    fr = S * 0.022
    d.rectangle([dx - fr, dy - fr, dx + dw + fr, gy], fill=(110, 70, 40, 255))
    d.rectangle([dx, dy, dx + dw, gy], fill=(40, 26, 18, 255))
    # 對聯
    cw, chh = S * 0.075, dh * 0.82
    for sx, txt in ((-1, "入厝大吉"), (1, "闔家平安")):
        cx_ = W / 2 + sx * (dw / 2 + fr + cw * 0.75)
        d.rectangle([cx_ - cw / 2, dy, cx_ + cw / 2, dy + chh], fill=(200, 30, 36, 255))
        fs = int(min(cw * 0.72, chh / 4 * 0.86))
        for j, ch in enumerate(txt):
            _text(im, (cx_, dy + chh * (j + 0.5) / 4), ch, fs, (250, 214, 110), "title", shadow=False)
    # 盆栽
    for sx in (-1, 1):
        px = W / 2 + sx * (dw / 2 + fr + cw * 1.9 + S * 0.03)
        if not land:
            px = W / 2 + sx * (dw / 2 + S * 0.09)
        pw = S * 0.06
        d.polygon([(px - pw / 2, gy - pw * 0.8), (px + pw / 2, gy - pw * 0.8), (px + pw * 0.38, gy), (px - pw * 0.38, gy)], fill=(180, 96, 60, 255))
        for j in range(7):
            a = math.radians(-90 + (j - 3) * 26)
            d.ellipse([px + math.cos(a) * pw * 0.7 - pw * 0.28, gy - pw * 0.8 + math.sin(a) * pw * 0.9 - pw * 0.28,
                       px + math.cos(a) * pw * 0.7 + pw * 0.28, gy - pw * 0.8 + math.sin(a) * pw * 0.9 + pw * 0.28], fill=(60, 140, 70, 255))
    return im


@lru_cache(maxsize=8)
def _door_leaf(w, h, sgn):
    """一扇木門（RGBA）：直木紋、兩塊凹板、金色門把（sgn=-1 左扇、1 右扇）。"""
    w, h = max(4, int(w)), max(4, int(h))
    im = Image.new("RGBA", (w, h), (150, 92, 52, 255))
    d = ImageDraw.Draw(im)
    rnd = random.Random(w * 7 + sgn)
    for k in range(int(w / 3)):
        x = rnd.random() * w
        d.line([(x, 0), (x + rnd.random() * 4 - 2, h)], fill=(132, 80, 44, 255), width=1)
    m = w * 0.16
    for (y0, y1) in ((h * 0.07, h * 0.45), (h * 0.53, h * 0.93)):
        d.rectangle([m, y0, w - m, y1], outline=(112, 66, 34, 255), width=max(2, int(w * 0.035)))
        d.rectangle([m + w * 0.05, y0 + w * 0.05, w - m - w * 0.05, y1 - w * 0.05], outline=(176, 116, 70, 255), width=max(1, int(w * 0.015)))
    kx = w * (0.86 if sgn < 0 else 0.14)
    d.ellipse([kx - w * 0.05, h * 0.5 - w * 0.05, kx + w * 0.05, h * 0.5 + w * 0.05], fill=(236, 190, 80, 255), outline=(170, 120, 40, 255))
    d.line([(0 if sgn > 0 else w - 1, 0), (0 if sgn > 0 else w - 1, h)], fill=(90, 54, 28, 255), width=max(1, int(w * 0.03)))
    return im


@_sc("新居入厝")
def _new_home(x: Ctx):
    """木門往裡打開、暖光照出來、門裡是照片；木匾金字（一張一句）、紅燈籠輕晃、彩紙飄。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["新居入厝"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    dx, dy, dw, dh, gy = _house_geo(W, H)
    im = _house_bg(W, H).copy()
    # 門裡的照片（微微推近）
    z = 1.0 + 0.05 * q
    pw_, ph_ = int(dw), int(gy - dy)
    big = x.img(i, int(pw_ * z), int(ph_ * z))
    oy, ox = (big.shape[0] - ph_) // 2, (big.shape[1] - pw_) // 2
    pic = big[oy:oy + ph_, ox:ox + pw_]
    if i > 0 and lt < 0.4:
        pb = x.img(i - 1, int(pw_ * 1.05), int(ph_ * 1.05))
        o2y, o2x = (pb.shape[0] - ph_) // 2, (pb.shape[1] - pw_) // 2
        a = _e(lt / 0.4)
        pic = (pic.astype(np.float32) * a + pb[o2y:o2y + ph_, o2x:o2x + pw_].astype(np.float32) * (1 - a)).astype(np.uint8)
    im.alpha_composite(Image.fromarray(np.ascontiguousarray(pic)).convert("RGBA"), (int(dx), int(dy)))
    # 門：第一張時從關著慢慢打開（往裡開＝門板變窄、變暗）
    op = _e(min(1.0, x.lt / 1.1)) if x.lt < 1.1 else 1.0
    hw_ = dw / 2
    for sgn in (-1, 1):
        lw = max(2, int(hw_ * (1 - op * 0.82)))
        leaf = _door_leaf(hw_, gy - dy, sgn).resize((lw, int(gy - dy)), Image.BILINEAR)
        if op > 0:
            dk = Image.new("RGBA", leaf.size, (0, 0, 0, int(110 * op)))
            leaf = Image.alpha_composite(leaf, dk)
        lx = int(dx) if sgn < 0 else int(dx + dw - lw)
        im.alpha_composite(leaf, (lx, int(dy)))
    # 暖光從門裡照出來（地上）
    if op > 0.2:
        g = Image.new("L", (W, H), 0)
        gd = ImageDraw.Draw(g)
        a = int(90 * min(1.0, (op - 0.2) / 0.6))
        ly_ = min(H, gy + S * 0.16)
        gd.polygon([(dx, gy), (dx + dw, gy), (dx + dw + dw * 0.35, ly_), (dx - dw * 0.35, ly_)], fill=a)
        g = g.filter(ImageFilter.GaussianBlur(S * 0.02))
        lay = Image.new("RGBA", (W, H), (255, 214, 140, 0))
        lay.putalpha(g)
        im.alpha_composite(lay)
    if i > 0 and lt < 0.35:                              # 換張閃一下暖光
        fl = Image.new("RGBA", (int(dw), int(gy - dy)), (255, 236, 190, int(170 * (1 - lt / 0.35))))
        im.alpha_composite(fl, (int(dx), int(dy)))
    # 木匾
    line = ps[i % len(ps)]
    bw_, bh_ = dw * (1.25 if W >= H else 1.0), S * 0.1
    bx, by = W / 2, dy - S * 0.022 - bh_ * 0.62
    d = _dr(im)
    d.rounded_rectangle([bx - bw_ / 2, by - bh_ / 2, bx + bw_ / 2, by + bh_ / 2], radius=bh_ * 0.15, fill=(96, 50, 26, 255),
                        outline=(220, 170, 70, 255), width=max(2, int(S * 0.006)))
    ta = min(1.0, max(0.0, (lt - 0.15) / 0.35)) if (i > 0 or x.lt > 0.6) else 0.0
    fs = min(_fit(line, _k(line), bw_ * 0.86, bh_ * 0.62), int(S * 0.07))
    _text(im, (bx, by), line, fs, (252, 212, 110), _k(line), shadow=False, alpha=int(255 * ta))
    # 紅燈籠（門兩邊上方，輕晃）
    for sgn in (-1, 1):
        lx = W / 2 + sgn * (bw_ / 2 + S * 0.06)
        ly0 = by - bh_ * 0.4
        sw = math.sin(x.lt * 2.2 + sgn) * 0.12
        L = S * 0.06
        cx_, cy_ = lx + math.sin(sw) * L, ly0 + math.cos(sw) * L
        d = _dr(im)
        d.line([(lx, ly0), (cx_, cy_)], fill=(60, 40, 30, 255), width=max(1, int(S * 0.003)))
        r = S * 0.045
        g = _gsp(r * 1.6, (255, 120, 80))
        _ac(im, _fade(g, 0.5), int(cx_ - g.width / 2), int(cy_ + r - g.height / 2))
        d = _dr(im)
        d.ellipse([cx_ - r, cy_, cx_ + r, cy_ + r * 1.7], fill=(214, 36, 40, 255))
        for k in (-0.5, 0, 0.5):
            d.arc([cx_ - r * abs(k) * 1.6 - 1, cy_, cx_ + r * abs(k) * 1.6 + 1, cy_ + r * 1.7], 270, 90 if k >= 0 else 270,
                  fill=(160, 20, 24, 255), width=1)
        d.rectangle([cx_ - r * 0.45, cy_ - r * 0.1, cx_ + r * 0.45, cy_ + r * 0.12], fill=(230, 180, 70, 255))
        d.rectangle([cx_ - r * 0.45, cy_ + r * 1.6, cx_ + r * 0.45, cy_ + r * 1.8], fill=(230, 180, 70, 255))
        d.line([(cx_, cy_ + r * 1.8), (cx_, cy_ + r * 2.4)], fill=(230, 180, 70, 255), width=max(1, int(S * 0.006)))
        _text(im, (cx_, cy_ + r * 0.85), "福", int(r * 0.95), (250, 214, 110), "title", shadow=False)
    # 開門那一刻彩紙
    if 0.9 < x.lt < 3.0:
        d = _dr(im)
        t_ = x.lt - 0.9
        _confetti(d, W, H, t_, x.seed + 3, W / 2 - dw * 0.6, gy, a=max(0.0, 1 - t_ / 2.1), n=26)
        _confetti(d, W, H, t_, x.seed + 4, W / 2 + dw * 0.6, gy, a=max(0.0, 1 - t_ / 2.1), n=26)
    return _np(im)


# ================================================================ v3.17 登山攻頂
SCENES.update({
    "登山攻頂": (4, "出發囉|一步一步往上爬|風景越來越美|我們攻頂了",
             "清晨的山：步道虛線從山腳彎彎曲曲爬到山頂，小人一路往上走，每到一站跳出一張拍立得（下面手寫字），"
             "走過的路變橘色、插上小紅旗，最後山頂插上大旗子、彩紙（登山、健行、爬山；字：一站一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _hike_geo(W, H):
    """(主山多邊形, 步道控制點, 拍立得中心, 照片寬, 照片高)，座標都是像素。"""
    S = min(W, H)
    if W >= H:
        mt = [(-0.05, 1.0), (0.2, 0.85), (0.4, 0.68), (0.55, 0.48), (0.65, 0.36), (0.7, 0.3), (0.76, 0.36),
              (0.86, 0.5), (1.0, 0.6), (1.05, 1.0)]
        tr = [(0.06, 0.97), (0.3, 0.92), (0.5, 0.86), (0.4, 0.76), (0.6, 0.68), (0.53, 0.57), (0.66, 0.46), (0.7, 0.3)]
        cx, cy, pw, ph = 0.29 * W, 0.43 * H, S * 0.6, S * 0.45
    else:
        mt = [(-0.05, 1.0), (0.0, 0.82), (0.25, 0.7), (0.45, 0.58), (0.6, 0.5), (0.75, 0.58), (1.0, 0.66), (1.05, 1.0)]
        tr = [(0.1, 0.98), (0.62, 0.95), (0.3, 0.87), (0.7, 0.8), (0.4, 0.72), (0.63, 0.64), (0.52, 0.58), (0.6, 0.5)]
        cx, cy, pw, ph = 0.5 * W, 0.25 * H, S * 0.76, S * 0.56
    mt = [(a * W, b * H) for a, b in mt]
    tr = [(a * W, b * H) for a, b in tr]
    return mt, tr, cx, cy, pw, ph


@lru_cache(maxsize=4)
def _hike_path(W, H):
    """步道：控制點用 Catmull-Rom 變平滑，回傳 (點, 累積長度比例 0~1)。"""
    _, tr, *_ = _hike_geo(W, H)
    pts = []
    P = [tr[0]] + tr + [tr[-1]]
    for k in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[k - 1], P[k], P[k + 1], P[k + 2]
        for j in range(16):
            t = j / 16
            t2, t3 = t * t, t * t * t
            pts.append(tuple(0.5 * ((2 * p1[c]) + (-p0[c] + p2[c]) * t + (2 * p0[c] - 5 * p1[c] + 4 * p2[c] - p3[c]) * t2
                                    + (-p0[c] + 3 * p1[c] - 3 * p2[c] + p3[c]) * t3) for c in (0, 1)))
    pts.append(tr[-1])
    L = [0.0]
    for a, b in zip(pts, pts[1:]):
        L.append(L[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    tot = L[-1] or 1.0
    return pts, [v / tot for v in L]


def _hike_at(W, H, f):
    """步道上走了 f（0~1）的位置。"""
    pts, L = _hike_path(W, H)
    f = max(0.0, min(1.0, f))
    for k in range(1, len(L)):
        if L[k] >= f:
            a = (f - L[k - 1]) / max(1e-9, L[k] - L[k - 1])
            return pts[k - 1][0] + (pts[k][0] - pts[k - 1][0]) * a, pts[k - 1][1] + (pts[k][1] - pts[k - 1][1]) * a
    return pts[-1]


@lru_cache(maxsize=4)
def _hike_bg(W, H):
    """清晨天空（藍到橘粉）、太陽光暈、兩層遠山、主山（山頂積雪）、整條步道虛線（不透明 RGBA，快取）。"""
    S = min(W, H)
    land = W >= H
    mt, tr, *_ = _hike_geo(W, H)
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    sky = np.array([74, 116, 190], np.float32) * (1 - y) ** 1.2 + np.array([252, 196, 160], np.float32) * (1 - (1 - y) ** 1.2)
    im = Image.fromarray(np.broadcast_to(sky, (H, W, 3)).astype(np.uint8)).convert("RGBA")
    sx, sy = (0.88 * W, 0.42 * H) if land else (0.22 * W, 0.47 * H)
    g = _glow_sprite(S * 0.3, (255, 226, 170))
    im.alpha_composite(g, (int(sx - g.width / 2), int(sy - g.height / 2)))
    d = ImageDraw.Draw(im, "RGBA")
    d.ellipse([sx - S * 0.05, sy - S * 0.05, sx + S * 0.05, sy + S * 0.05], fill=(255, 240, 200, 255))
    rnd = random.Random(W * 5 + H)
    for layer, (base, amp, col) in enumerate((((0.5 if land else 0.56), 0.1, (150, 140, 186)), ((0.6 if land else 0.63), 0.08, (110, 120, 160)))):
        ph = [rnd.random() * 6.28 for _ in range(3)]
        poly = [(0, H)]
        for k in range(0, W + 9, 8):
            u = k / W
            v = base + amp * (0.5 * math.sin(u * 5 + ph[0]) + 0.3 * math.sin(u * 11 + ph[1]) + 0.2 * math.sin(u * 23 + ph[2]))
            poly.append((k, v * H))
        poly.append((W, H))
        d.polygon(poly, fill=col + (255,))
    d.polygon(mt, fill=(62, 112, 82, 255))
    # 主山陰影面（山頂右邊暗一點）、山頂積雪
    pk = max(mt, key=lambda p: -p[1])
    k_ = mt.index(pk)
    d.polygon([pk] + mt[k_ + 1:] + [(pk[0], H)], fill=(48, 92, 68, 255))
    sn = S * 0.07
    d.polygon([(pk[0] - sn * 0.95, pk[1] + sn * 0.9), pk, (pk[0] + sn * 0.9, pk[1] + sn * 0.85),
               (pk[0] + sn * 0.35, pk[1] + sn * 0.6), (pk[0] - sn * 0.1, pk[1] + sn * 0.95), (pk[0] - sn * 0.5, pk[1] + sn * 0.7)],
              fill=(246, 248, 252, 255))
    # 小樹
    for _ in range(int(W / 18)):
        tx, ty = rnd.random() * W, H * (0.72 + rnd.random() * 0.28)
        if not d.im.getpixel((int(min(W - 1, tx)), int(min(H - 1, ty))))[1] < 130:
            continue
        r = S * (0.012 + rnd.random() * 0.012)
        d.polygon([(tx, ty - r * 2.2), (tx - r, ty), (tx + r, ty)], fill=(34, 74, 52, 255))
    # 步道虛線
    pts, L = _hike_path(W, H)
    w = max(2, int(S * 0.008))
    for k in range(0, len(pts) - 1):
        if (k // 2) % 2 == 0:
            d.line([pts[k], pts[k + 1]], fill=(250, 240, 214, 230), width=w)
    return im


def _hiker(im, x0, y0, s, t, face=1):
    """走路的小人（背包、登山杖），腳一前一後擺。"""
    d = _dr(im)
    sw = math.sin(t * 9) * 0.5
    hip = (x0, y0 - s * 0.9)
    for sg in (-1, 1):
        a = sw * sg
        d.line([hip, (x0 + math.sin(a) * s * 0.55, y0 - s * 0.05)], fill=(60, 50, 70, 255), width=max(2, int(s * 0.16)))
    nk = (x0 + face * s * 0.08, y0 - s * 1.65)
    d.rounded_rectangle([x0 - face * s * 0.5 - s * 0.22, y0 - s * 1.7, x0 - face * s * 0.5 + s * 0.22, y0 - s * 1.05],
                        radius=s * 0.1, fill=(230, 120, 40, 255))                       # 背包
    d.line([hip, nk], fill=(220, 60, 60, 255), width=max(3, int(s * 0.3)))
    d.line([(nk[0], nk[1] + s * 0.25), (x0 + face * s * 0.6, y0 - s * 0.05)], fill=(120, 90, 60, 255), width=max(1, int(s * 0.08)))
    r = s * 0.22
    d.ellipse([nk[0] - r, nk[1] - r * 2.1, nk[0] + r, nk[1] - r * 0.1], fill=(250, 214, 180, 255))
    d.chord([nk[0] - r * 1.05, nk[1] - r * 2.3, nk[0] + r * 1.05, nk[1] - r * 0.5], 180, 360, fill=(250, 200, 60, 255))


def _flag(d, x0, y0, h, col, wave=0.0, big=False):
    d.line([(x0, y0), (x0, y0 - h)], fill=(90, 70, 50, 255), width=max(2, int(h * (0.05 if big else 0.08))))
    fw, fh = h * 0.6, h * 0.36
    pts = []
    for k in range(9):
        u = k / 8
        pts.append((x0 + fw * u, y0 - h + math.sin(u * 3 + wave) * fh * 0.12 * u))
    for k in range(8, -1, -1):
        u = k / 8
        pts.append((x0 + fw * u * (0.92 if not big else 1.0), y0 - h + fh + math.sin(u * 3 + wave) * fh * 0.12 * u))
    d.polygon(pts, fill=col + (255,))


@lru_cache(maxsize=8)
def _hike_cloud(r):
    """扁扁的一團雲（幾顆柔和白點疊起來、壓扁）。"""
    im = Image.new("RGBA", (r * 6, r * 2), (0, 0, 0, 0))
    for k, (fx, fy, fr) in enumerate(((0.2, 0.6, 0.5), (0.38, 0.45, 0.75), (0.58, 0.5, 0.7), (0.78, 0.62, 0.5))):
        g = _glow_sprite(r * fr * 1.6, (255, 255, 255))
        g = g.resize((int(g.width * 1.8), g.height), Image.BILINEAR)
        _ac(im, g, int(im.width * fx - g.width / 2), int(im.height * fy - g.height / 2))
    return _fade(im, 0.6)


@_sc("登山攻頂")
def _hike(x: Ctx):
    """小人沿著步道往上走，每到一站跳出一張拍立得（手寫字），最後山頂插大旗、彩紙。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["登山攻頂"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    mt, tr, cx, cy, pw, ph = _hike_geo(W, H)
    im = _hike_bg(W, H).copy()
    st = [(k + 1) / n for k in range(n)]                      # 每一站在步道上的位置
    walk = min(1.0, lt / max(0.3, min(1.4, seg * 0.35)))
    f = (st[i - 1] if i > 0 else 0.0) + (st[i] - (st[i - 1] if i > 0 else 0.0)) * _e(walk)
    # 走過的路（橘色實線）
    pts, L = _hike_path(W, H)
    d = _dr(im)
    w = max(3, int(S * 0.011))
    done = [p for p, l in zip(pts, L) if l <= f] + [_hike_at(W, H, f)]
    if len(done) > 1:
        d.line(done, fill=(255, 140, 50, 255), width=w, joint="curve")
    # 雲海（左右飄）
    for k in range(4):
        g = _hike_cloud(int(S * (0.1 + 0.03 * (k % 2))))
        yy = H * ((0.6 if W >= H else 0.64) + 0.06 * (k % 2))
        xx = ((k * 0.33 + x.lt * 0.012 * (1 + k % 2)) % 1.4 - 0.2) * W
        _ac(im, g, int(xx - g.width / 2), int(yy - g.height / 2))
    # 每一站的小旗子（到過的紅色，還沒到的白色）
    d = _dr(im)
    for k in range(n - 1):
        px, py = _hike_at(W, H, st[k])
        _flag(d, px, py, S * 0.05, (230, 50, 50) if f >= st[k] - 1e-6 else (250, 250, 250), x.lt * 3 + k)
    # 山頂大旗（最後一站到了才插上去）
    pk = tr[-1]
    if i == n - 1 and walk >= 1.0:
        up = _back(min(1.0, (lt - max(0.3, min(1.4, seg * 0.35))) / 0.5))
        _flag(d, pk[0] + S * 0.004, pk[1] - S * 0.01, S * 0.16 * up, (230, 40, 40), x.lt * 4, big=True)
    # 小人
    hx, hy = _hike_at(W, H, f)
    fx2, _ = _hike_at(W, H, min(1.0, f + 0.01))
    _hiker(im, hx, hy, S * 0.042, x.lt if walk < 1.0 else 0.0, 1 if fx2 >= hx else -1)
    # 拍立得：從那一站彈到中間；換站時前一張縮回小旗子
    def card(k, a, frm):
        img = x.img(k, pw, ph)
        bd = int(S * 0.016)
        c = _card_img(img, bd, int(S * 0.08))
        line = ps[k % len(ps)].replace("{year}", "")
        cd = ImageDraw.Draw(c)
        fs = min(_fit(line, "hand", pw * 0.9, S * 0.055), int(S * 0.055))
        _text(c, (c.width / 2, ph + bd + S * 0.04), line, fs, (60, 50, 44), "hand", shadow=False)
        # 角落小紅旗貼紙
        _flag(cd, c.width - bd * 2.5, bd * 5.5, bd * 4.5, (230, 50, 50))
        sc = max(0.05, a)
        c2 = c.resize((max(4, int(c.width * sc)), max(4, int(c.height * sc))), Image.BILINEAR)
        px, py = frm
        ccx, ccy = px + (cx - px) * a, py + (cy - py) * a
        ang = (-3 + (k % 3) * 3) * a
        _drop(im, c2, ccx, ccy, ang, 0.45)
    t_in = max(0.3, min(1.4, seg * 0.35))
    if lt >= t_in:
        a = _back(min(1.0, (lt - t_in) / 0.45))
        card(i, min(1.0, a) if a < 1 else 1.0, _hike_at(W, H, st[i]))
    elif i > 0:
        a = 1 - _e(lt / (t_in * 0.7))
        if a > 0.02:
            card(i - 1, a, _hike_at(W, H, st[i - 1]))
    # 右上角「第 2 站 / 4」，最後一站「登頂！」
    lab = "登頂！" if (i == n - 1 and walk >= 1.0) else f"第 {i + 1} 站 / {n}"
    fs = int(S * 0.045)
    bw_ = fs * (len(lab) * 0.75 + 1.4)
    bx, by = W - S * 0.04 - bw_ / 2, S * 0.07
    d = _dr(im)
    d.rounded_rectangle([bx - bw_ / 2, by - fs * 0.85, bx + bw_ / 2, by + fs * 0.85], radius=fs * 0.85, fill=(255, 255, 255, 215))
    _text(im, (bx, by), lab, fs, (230, 90, 30), "title", shadow=False)
    if i == n - 1 and 0 < lt - t_in < 2.4:
        d = _dr(im)
        t_ = lt - t_in
        _confetti(d, W, H, t_, x.seed + 5, pk[0], pk[1], a=max(0.0, 1 - t_ / 2.4), n=40)
    return _np(im)


# ================================================================ v3.17 夜市
SCENES.update({
    "夜市": (4, "逛夜市囉|好吃又好玩|今晚吃飽飽|{year} 夜市之旅",
           "熱鬧夜市攤位：上面亮燈泡招牌寫字（一張一句，燈泡一閃一閃）、紅白條紋遮雨棚、紅燈籠輕晃，"
           "攤位窗口的鐵捲門「刷」一聲拉上去露出照片，台子上熱湯冒煙，後面是夜市燈光（夜市、小吃、逛街；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _market_geo(W, H):
    """(攤位左, 攤位右, 招牌上, 招牌下, 棚下, 窗上, 窗下, 檯面下)。"""
    if W >= H:
        x0, x1 = W * 0.2, W * 0.8
        return x0, x1, H * 0.04, H * 0.19, H * 0.29, H * 0.31, H * 0.79, H * 0.93
    x0, x1 = W * 0.06, W * 0.94
    return x0, x1, H * 0.13, H * 0.23, H * 0.295, H * 0.31, H * 0.74, H * 0.84


@lru_cache(maxsize=4)
def _market_bg(W, H):
    """夜空、遠處攤位燈光散景、兩邊別的攤位、地面倒影；中間攤位的柱子、遮雨棚、檯面、碗（不透明 RGBA，快取）。"""
    S = min(W, H)
    x0, x1, s0, s1, a1, w0, w1, c1 = _market_geo(W, H)
    im = Image.fromarray(_night_bg(W, H, (16, 14, 40), (50, 26, 44))).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    rnd = random.Random(W * 11 + H)
    cols = [(255, 190, 90), (255, 120, 80), (255, 230, 160), (120, 200, 255), (255, 110, 160)]
    for _ in range(46):                                   # 遠處燈光散景
        g = _glow_sprite(S * (0.02 + rnd.random() * 0.04), rnd.choice(cols))
        gx, gy = rnd.random() * W, H * (0.2 + rnd.random() * 0.55)
        im.alpha_composite(_fade(g, 0.35 + rnd.random() * 0.35), (int(gx - g.width / 2), int(max(0, gy - g.height / 2))))
    d = ImageDraw.Draw(im, "RGBA")
    # 兩邊別的攤位（橫式才看得到）
    if W >= H:
        for sg, col in ((-1, (40, 120, 200)), (1, (40, 160, 90))):
            ex = x0 - W * 0.03 if sg < 0 else x1 + W * 0.03
            ox = ex - W * 0.25 if sg < 0 else ex
            d.rectangle([ox, a1 - H * 0.04, ox + W * 0.25, c1], fill=(60, 40, 40, 255))
            d.rectangle([ox, w0 + H * 0.04, ox + W * 0.25, w1], fill=(255, 200, 120, 255))
            for k in range(8):
                xx = ox + W * 0.25 * k / 8
                d.rectangle([xx, a1 - H * 0.1, xx + W * 0.25 / 16, a1 - H * 0.04], fill=col + (255,))
                d.rectangle([xx + W * 0.25 / 16, a1 - H * 0.1, xx + W * 0.25 / 8, a1 - H * 0.04], fill=(245, 245, 245, 255))
            for k in range(4):
                bx = ox + W * 0.25 * (k + 0.5) / 4
                d.ellipse([bx - S * 0.03, w0 + H * 0.1, bx + S * 0.03, w0 + H * 0.16], fill=(200, 140, 70, 255))
            d.rectangle([ox, w1, ox + W * 0.25, c1], fill=(120, 80, 50, 255))
            _dr(im).rectangle([ox, a1 - H * 0.1, ox + W * 0.25, c1], fill=(10, 8, 20, 110))     # 旁邊的攤位暗一點
    else:                                                 # 直式：上面一串小燈泡
        pts_ = [(k / 20 * W, H * 0.045 + math.sin(k / 20 * math.pi) * H * 0.03) for k in range(21)]
        d.line(pts_, fill=(30, 24, 30, 255), width=max(1, int(S * 0.004)))
        for k, (bx, by) in enumerate(pts_[1:-1]):
            g = _glow_sprite(S * 0.03, cols[k % len(cols)])
            im.alpha_composite(g, (int(bx - g.width / 2), int(by + S * 0.012 - g.height / 2)))
            d = ImageDraw.Draw(im, "RGBA")
            d.ellipse([bx - S * 0.009, by + S * 0.004, bx + S * 0.009, by + S * 0.022], fill=cols[k % len(cols)] + (255,))
    # 地面
    d.rectangle([0, c1, W, H], fill=(36, 28, 36, 255))
    for k in range(10):
        gx = rnd.random() * W
        g = _glow_sprite(S * 0.05, rnd.choice(cols))
        im.alpha_composite(_fade(g, 0.25), (int(gx - g.width / 2), int(min(H - g.height, c1 + (H - c1) * 0.2))))
    d = ImageDraw.Draw(im, "RGBA")
    # 攤位柱子與後牆
    pw_ = S * 0.025
    d.rectangle([x0, s1, x1, c1], fill=(70, 34, 30, 255))
    for xx in (x0, x1 - pw_):
        d.rectangle([xx, s1, xx + pw_, c1], fill=(150, 30, 30, 255))
    # 遮雨棚（紅白條紋，下緣波浪）
    nst = 12 if W >= H else 9
    sw_ = (x1 - x0 + S * 0.06) / nst
    ax0 = x0 - S * 0.03
    for k in range(nst):
        col = (214, 36, 40, 255) if k % 2 == 0 else (250, 246, 240, 255)
        xa = ax0 + k * sw_
        d.polygon([(xa + sw_ * 0.1, s1), (xa + sw_ * 0.9, s1), (xa + sw_, a1), (xa, a1)], fill=col)
        d.pieslice([xa, a1 - sw_ * 0.5, xa + sw_, a1 + sw_ * 0.5], 0, 180, fill=col)
    # 檯面（木頭）＋三碗湯
    d.rectangle([x0 - S * 0.02, w1, x1 + S * 0.02, w1 + S * 0.03], fill=(160, 110, 66, 255))
    d.rectangle([x0, w1 + S * 0.03, x1, c1], fill=(120, 76, 44, 255))
    for k in range(int((c1 - w1) / (S * 0.02))):
        yy = w1 + S * 0.03 + k * S * 0.02
        d.line([(x0, yy), (x1, yy)], fill=(104, 64, 36, 255), width=1)
    return im


def _bowls(W, H):
    x0, x1, s0, s1, a1, w0, w1, c1 = _market_geo(W, H)
    S = min(W, H)
    return [(x0 + (x1 - x0) * f, w1 - S * 0.004, S * 0.075) for f in (0.22, 0.5, 0.78)]


@_sc("夜市")
def _night_market(x: Ctx):
    """攤位招牌燈泡閃、鐵捲門拉上去露出照片、紅燈籠搖、熱湯冒煙。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["夜市"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    x0, x1, s0, s1, a1, w0, w1, c1 = _market_geo(W, H)
    im = _market_bg(W, H).copy()
    # 窗口照片
    m_ = S * 0.03
    wx0, wx1 = int(x0 + m_), int(x1 - m_)
    wy0, wy1 = int(w0), int(w1)
    pw_, ph_ = wx1 - wx0, wy1 - wy0
    z = 1.0 + 0.04 * q
    big = x.img(i, int(pw_ * z), int(ph_ * z))
    oy, ox = (big.shape[0] - ph_) // 2, (big.shape[1] - pw_) // 2
    im.alpha_composite(Image.fromarray(np.ascontiguousarray(big[oy:oy + ph_, ox:ox + pw_])).convert("RGBA"), (wx0, wy0))
    # 暖色燈光從上面照（窗口上緣亮）
    g = Image.new("RGBA", (pw_, max(2, ph_ // 3)), (255, 200, 120, 0))
    al = np.linspace(70, 0, g.height, dtype=np.float32)[:, None].repeat(pw_, 1).astype(np.uint8)
    g.putalpha(Image.fromarray(al))
    im.alpha_composite(g, (wx0, wy0))
    # 鐵捲門：一開始拉上去（0.55 秒），最後 0.35 秒拉下來（最後一張不拉下）
    t_up, t_dn = 0.55, 0.35
    if lt < t_up and (i > 0 or True):
        cov = 1 - _out(lt / t_up)
    elif i < n - 1 and seg - lt < t_dn:
        cov = _e(1 - (seg - lt) / t_dn)
    else:
        cov = 0.0
    if cov > 0.01:
        sh = int(ph_ * cov)
        sl = Image.new("RGBA", (pw_, max(1, sh)), (150, 156, 164, 255))
        sd = ImageDraw.Draw(sl)
        step = max(4, int(S * 0.022))
        for yy in range(sh - 1, -step, -step):
            sd.line([(0, yy), (pw_, yy)], fill=(110, 116, 126, 255), width=max(1, step // 4))
            sd.line([(0, yy - step // 2), (pw_, yy - step // 2)], fill=(185, 190, 198, 255), width=1)
        sd.rectangle([0, max(0, sh - step), pw_, sh], fill=(96, 100, 110, 255))
        sd.rectangle([pw_ * 0.45, max(0, sh - step * 0.8), pw_ * 0.55, max(0, sh - step * 0.3)], fill=(60, 62, 70, 255))
        im.alpha_composite(sl, (wx0, wy0))
    # 招牌（黃底紅字、燈泡一閃一閃）
    d = _dr(im)
    sx0, sx1 = x0 + (x1 - x0) * 0.04, x1 - (x1 - x0) * 0.04
    d.rounded_rectangle([sx0, s0, sx1, s1 - S * 0.008], radius=S * 0.02, fill=(255, 214, 60, 255), outline=(200, 40, 40, 255),
                        width=max(3, int(S * 0.01)))
    line = ps[i % len(ps)]
    ta = min(1.0, max(0.0, (lt - 0.1) / 0.3))
    fs = min(_fit(line, _k(line), (sx1 - sx0) * 0.84, (s1 - s0) * 0.62), int(S * 0.09))
    _text(im, ((sx0 + sx1) / 2, (s0 + s1) / 2 - S * 0.004), line, fs, (200, 30, 36), _k(line), shadow=False,
          stroke=max(1, int(fs * 0.06)), stroke_fill=(255, 250, 230), alpha=int(255 * ta))
    nb_ = max(8, int((sx1 - sx0) / (S * 0.045)))
    r = S * 0.009
    blink = x.nb % 2
    d = _dr(im)
    for k in range(nb_ + 1):
        bx = sx0 + (sx1 - sx0) * k / nb_
        for by in (s0 + S * 0.002, s1 - S * 0.01):
            on = (k + blink) % 2 == 0
            if on:
                gl = _gsp(r * 3, (255, 240, 180))
                _ac(im, gl, int(bx - gl.width / 2), int(by - gl.height / 2))
            d = _dr(im)
            d.ellipse([bx - r, by - r, bx + r, by + r], fill=(255, 250, 220, 255) if on else (180, 120, 60, 255))
    # 紅燈籠（遮雨棚下兩邊，輕晃）
    for sg in (-1, 1):
        lx = (x0 - S * 0.07) if (sg < 0 and W >= H) else (x1 + S * 0.07) if W >= H else (x0 + S * 0.09) if sg < 0 else (x1 - S * 0.09)
        ly0 = a1 + S * 0.02
        sw = math.sin(x.lt * 2.0 + sg * 1.3) * 0.1
        Lr = S * 0.05
        cx_, cy_ = lx + math.sin(sw) * Lr, ly0 + math.cos(sw) * Lr
        rr = S * 0.055
        gl = _gsp(rr * 2.2, (255, 110, 70))
        _ac(im, _fade(gl, 0.6), int(cx_ - gl.width / 2), int(cy_ + rr * 0.9 - gl.height / 2))
        d = _dr(im)
        d.line([(lx, ly0 - S * 0.02), (cx_, cy_)], fill=(40, 30, 30, 255), width=max(1, int(S * 0.003)))
        d.ellipse([cx_ - rr, cy_, cx_ + rr, cy_ + rr * 1.75], fill=(220, 34, 38, 255))
        d.rectangle([cx_ - rr * 0.45, cy_ - rr * 0.08, cx_ + rr * 0.45, cy_ + rr * 0.12], fill=(240, 190, 70, 255))
        d.rectangle([cx_ - rr * 0.45, cy_ + rr * 1.65, cx_ + rr * 0.45, cy_ + rr * 1.85], fill=(240, 190, 70, 255))
        d.line([(cx_, cy_ + rr * 1.85), (cx_, cy_ + rr * 2.4)], fill=(240, 190, 70, 255), width=max(1, int(S * 0.006)))
        _text(im, (cx_, cy_ + rr * 0.88), "吃", int(rr * 0.9), (255, 220, 120), "title", shadow=False)
    # 碗＋熱氣
    for k, (bx, by, br) in enumerate(_bowls(W, H)):
        d = _dr(im)
        d.chord([bx - br, by - br * 0.75, bx + br, by + br * 0.75], 0, 180, fill=(245, 245, 240, 255))
        d.arc([bx - br, by - br * 0.75, bx + br, by + br * 0.75], 0, 180, fill=(40, 100, 180, 255), width=max(1, int(S * 0.004)))
        d.ellipse([bx - br, by - br * 0.18, bx + br, by + br * 0.18], fill=(214, 140, 70, 255), outline=(245, 245, 240, 255),
                  width=max(1, int(S * 0.004)))
        for j in range(4):
            ph = ((x.lt * 0.6 + j / 4 + k * 0.13) % 1.0)
            sx_ = bx + math.sin(ph * 6 + j * 2 + k) * br * 0.35 + (j - 1.5) * br * 0.25
            sy_ = by - br * 0.2 - ph * S * 0.16
            gl = _gsp(br * (0.35 + ph * 0.5), (255, 255, 255))
            _ac(im, _fade(gl, 0.75 * (1 - ph) * min(1.0, ph * 5)), int(sx_ - gl.width / 2), int(sy_ - gl.height / 2))
    return _np(im)


# ================================================================ v3.17 暗房沖洗
SCENES.update({
    "暗房沖洗": (4, "暗房裡的回憶|慢慢顯影|最珍貴的瞬間|{year} 我們的照片",
             "攝影暗房：紅色安全燈下，相紙泡在顯影盤裡，水波一圈圈、照片慢慢浮現；開燈「喀」一聲照片拿起來變彩色、白邊下寫一句話，"
             "再夾到上面的晾片繩（老照片、回憶、攝影；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _dark_geo(W, H):
    """(盤左, 盤上, 盤右, 盤下, 晾片繩 y)。"""
    if W >= H:
        return W * 0.27, H * 0.43, W * 0.73, H * 0.93, H * 0.13
    return W * 0.08, H * 0.52, W * 0.92, H * 0.86, H * 0.12


@lru_cache(maxsize=4)
def _dark_room(W, H):
    """暗房（一般顏色畫，之後整張再染紅）：深色牆、層架瓶罐剪影、工作檯、顯影盤（不透明 RGBA，快取）。"""
    S = min(W, H)
    tx0, ty0, tx1, ty1, ly = _dark_geo(W, H)
    im = Image.fromarray(_night_bg(W, H, (58, 54, 52), (30, 28, 28))).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    # 工作檯
    top_y = ty0 - S * 0.06
    d.rectangle([0, top_y, W, H], fill=(46, 42, 40, 255))
    d.rectangle([0, top_y, W, top_y + S * 0.012], fill=(84, 78, 72, 255))
    # 層架＋瓶罐（橫式兩邊、直式下面兩邊小一點）
    rnd = random.Random(W * 3 + H)
    shelves = [(W * 0.03, W * 0.21, H * 0.36), (W * 0.79, W * 0.97, H * 0.36)] if W >= H else \
        [(W * 0.04, W * 0.44, H * 0.355), (W * 0.56, W * 0.96, H * 0.355)]
    for sx0, sx1, sy in shelves:
        d.rectangle([sx0, sy, sx1, sy + S * 0.012], fill=(90, 80, 70, 255))
        xx = sx0 + S * 0.01
        while xx < sx1 - S * 0.04:
            bw = S * (0.03 + rnd.random() * 0.03)
            bh = S * (0.06 + rnd.random() * 0.07)
            col = rnd.choice([(70, 60, 50), (40, 60, 70), (90, 80, 60), (60, 50, 60)])
            d.rounded_rectangle([xx, sy - bh, xx + bw, sy], radius=bw * 0.2, fill=col + (255,))
            d.rectangle([xx + bw * 0.3, sy - bh - S * 0.015, xx + bw * 0.7, sy - bh + 1], fill=(30, 30, 30, 255))
            d.rectangle([xx + bw * 0.12, sy - bh * 0.65, xx + bw * 0.88, sy - bh * 0.35], fill=(200, 196, 184, 255))
            xx += bw + S * 0.012
    # 顯影盤（外框、內緣、藥水）
    r = S * 0.025
    d.rounded_rectangle([tx0, ty0, tx1, ty1], radius=r, fill=(214, 214, 210, 255))
    m = S * 0.018
    d.rounded_rectangle([tx0 + m, ty0 + m, tx1 - m, ty1 - m], radius=r * 0.6, fill=(150, 150, 146, 255))
    d.rounded_rectangle([tx0 + m * 1.6, ty0 + m * 1.6, tx1 - m * 1.6, ty1 - m * 1.6], radius=r * 0.5, fill=(92, 88, 80, 255))
    # 夾子（不鏽鋼夾）放在盤子旁邊
    cx_ = tx1 + S * 0.05 if W >= H else tx1 - S * 0.12
    cy_ = ty1 - S * 0.02 if W >= H else ty1 + S * 0.06
    d.line([(cx_, cy_), (cx_ + S * 0.09, cy_ - S * 0.16)], fill=(190, 190, 196, 255), width=max(2, int(S * 0.01)))
    d.line([(cx_ + S * 0.02, cy_), (cx_ + S * 0.1, cy_ - S * 0.15)], fill=(160, 160, 166, 255), width=max(2, int(S * 0.01)))
    # 晾片繩
    d.line([(0, ly), (W, ly + S * 0.01)], fill=(150, 140, 120, 255), width=max(2, int(S * 0.005)))
    return im


def _darkroom_slot(W, H, k, n):
    """第 k 張晾在繩子上的位置與大小 (中心 x, 夾子 y, 寬)。"""
    tx0, ty0, tx1, ty1, ly = _dark_geo(W, H)
    S = min(W, H)
    n = max(1, n)
    span = W * (0.84 if W >= H else 0.9)
    w = min(span / n * 0.78, S * (0.2 if W >= H else 0.26))
    cx = W / 2 + (k - (n - 1) / 2) * span / n
    return cx, ly + S * 0.005 + (cx / W) * S * 0.01, w


def _safelight(arr, red):
    """暗房紅燈：整張變成紅色單色（red 0~1，0 = 白燈）。"""
    if red <= 0.001:
        return arr
    f = arr.astype(np.float32)
    g = f[:, :, 0] * 0.3 + f[:, :, 1] * 0.59 + f[:, :, 2] * 0.11
    tint = np.stack([g * 0.9 + 12, g * 0.2, g * 0.15], 2)
    out = f * (1 - red) + tint * red
    return np.clip(out, 0, 255).astype(np.uint8)


@_sc("暗房沖洗")
def _darkroom(x: Ctx):
    """紅燈下相紙在顯影盤裡慢慢浮現 → 開燈照片拿起來變彩色、寫字 → 夾到晾片繩上。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["暗房沖洗"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    last = i == n - 1
    tx0, ty0, tx1, ty1, ly = _dark_geo(W, H)
    im = _dark_room(W, H).copy()
    # 晾好的照片（前面幾張，夾子夾著輕晃）
    for k in range(i):
        cx, py, w = _darkroom_slot(W, H, k, n)
        card = _card_img(x.img(k, int(w), int(w * 0.95)), max(2, int(w * 0.05)), int(w * 0.2))
        ang = math.sin(x.lt * 1.4 + k * 1.7) * 2.0
        a = math.radians(ang)
        _drop(im, card, cx + math.sin(a) * card.height / 2, py + math.cos(a) * card.height / 2, ang, 0.4)
        d = _dr(im)
        pw_, phh = S * 0.016, S * 0.05
        d.rounded_rectangle([cx - pw_ / 2, py - phh * 0.4, cx + pw_ / 2, py + phh * 0.6], radius=pw_ * 0.3,
                            fill=(196, 150, 96, 255))
    # 時間點
    t_on, t_big, t_off = 0.58, 0.70, 0.86
    if last:
        t_off = 2.0
    # 盤裡的相紙（顯影）
    m = S * 0.018 * 1.6
    pad = S * 0.05
    px0, py0, px1, py1 = tx0 + m + pad, ty0 + m + pad, tx1 - m - pad, ty1 - m - pad
    pw, ph = int(px1 - px0), int(py1 - py0)
    pic = x.img(i, pw, ph)
    if q < t_on:
        dev = _e((q - 0.04) / 0.46)
        g = pic.astype(np.float32) * dev + 248 * (1 - dev)
        paper = Image.fromarray(np.clip(g, 0, 255).astype(np.uint8)).convert("RGBA")
        bw = max(2, int(S * 0.012))
        card = Image.new("RGBA", (pw + bw * 2, ph + bw * 2), (248, 248, 246, 255))
        card.paste(paper, (bw, bw))
        wob = math.sin(x.lt * 1.8) * 0.6
        _drop(im, card, (px0 + px1) / 2, (py0 + py1) / 2, wob, 0.0)
        # 藥水一層（盤裡半透明暗色＋水波一圈圈）
        lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        ld.rounded_rectangle([tx0 + m, ty0 + m, tx1 - m, ty1 - m], radius=S * 0.015, fill=(60, 50, 30, 46))
        ccx, ccy = (tx0 + tx1) / 2 + (tx1 - tx0) * 0.18, (ty0 + ty1) / 2 - (ty1 - ty0) * 0.1
        for j in range(4):
            ph_ = (x.lt * 0.55 + j / 4) % 1.0
            rr = S * 0.02 + ph_ * S * 0.32
            al = int(90 * (1 - ph_))
            ld.ellipse([ccx - rr, ccy - rr * 0.55, ccx + rr, ccy + rr * 0.55], outline=(255, 255, 255, al),
                       width=max(1, int(S * 0.004)))
        lay = lay.crop((int(tx0 + m), int(ty0 + m), int(tx1 - m), int(ty1 - m)))
        im.alpha_composite(lay, (int(tx0 + m), int(ty0 + m)))
    # 開燈的程度（紅 → 白）
    if q < t_on:
        red = 1.0
    elif q < t_on + 0.04:
        red = 1 - _e((q - t_on) / 0.04)
    elif q < t_off:
        red = 0.0
    else:
        red = _e((q - t_off) / 0.06)
    # 照片拿起來（從盤子飛到中間變大，最後夾到繩子上）
    if q >= t_on:
        bw_ = H * 0.5 if land else W * 0.78
        bx, by = W / 2, (H * 0.6 if land else H * 0.59)
        if q < t_big:
            p = _out((q - t_on) / (t_big - t_on))
            sx, sy, sw = (px0 + px1) / 2, (py0 + py1) / 2, (px1 - px0)
            cx, cy, cw = sx + (bx - sx) * p, sy + (by - sy) * p, sw + (bw_ - sw) * p
            ang = -6 * p
        elif q < t_off:
            p = 1.0
            cx, cy, cw, ang = bx, by, bw_, -6 + 2 * math.sin(x.lt * 1.2)
        else:
            p = _e((q - t_off) / (1 - t_off))
            sx, sy, sw = _darkroom_slot(W, H, i, n)
            sy = sy + sw * 0.6
            cx, cy, cw = bx + (sx - bx) * p, by + (sy - by) * p, bw_ + (sw - bw_) * p
            ang = -6 * (1 - p)
        cw = max(8, cw)
        ih = int(cw * 0.95)
        z = 1.0 + 0.03 * max(0.0, (q - t_big))
        img = x.img(i, int(cw * z), int(ih * z))
        oy, ox = (img.shape[0] - ih) // 2, (img.shape[1] - int(cw)) // 2
        img = np.ascontiguousarray(img[oy:oy + ih, ox:ox + int(cw)])
        border = max(3, int(cw * 0.04))
        card = _card_img(img, border, int(cw * 0.2), (250, 248, 242))
        line = ps[i % len(ps)]
        ta = min(1.0, max(0.0, (q - t_big) / 0.05)) if q >= t_big else 0.0
        if ta > 0 and cw > S * 0.15:
            fs = min(_fit(line, _k(line, "hand"), cw * 0.86, cw * 0.13), int(S * 0.08))
            _text(card, (card.width / 2, border + ih + cw * 0.1), line, fs, (60, 50, 44), _k(line, "hand"),
                  shadow=False, alpha=int(255 * ta))
        _drop(im, card, cx, cy, ang, 0.5)
    out = _safelight(_np(im), red)
    # 安全燈（上面角落的紅燈罩與光暈）＋開燈一下白閃
    im2 = Image.fromarray(out).convert("RGBA")
    lx, lyy = (W * 0.86, H * 0.05) if land else (W * 0.82, H * 0.045)
    g = _gsp(S * 0.22, (255, 60, 40))
    _ac(im2, _fade(g, 0.5 * red + 0.08), int(lx - g.width / 2), int(lyy + S * 0.03 - g.height / 2))
    d = _dr(im2)
    d.rectangle([lx - S * 0.05, lyy - S * 0.015, lx + S * 0.05, lyy + S * 0.03], fill=(40, 36, 36, 255))
    d.rectangle([lx - S * 0.04, lyy + S * 0.03, lx + S * 0.04, lyy + S * 0.05],
                fill=(int(120 + 120 * red), int(30 + 20 * red), 30, 255))
    flash = 0.0
    if t_on <= q < t_on + 0.05:
        flash = 0.35 * (1 - (q - t_on) / 0.05)
    arr = _np(im2)
    return _flash(arr, flash) if flash > 0 else arr


# ================================================================ v3.17 雨天窗邊
SCENES.update({
    "雨天窗邊": (4, "下雨的日子|也想念你|雨停了就出發|{year} 雨天日記",
             "下雨天的窗邊：玻璃起霧、雨滴一顆顆滑下來，手指擦出一塊乾淨的地方看到窗外的照片，"
             "下面在霧上一字一字寫出一句話，窗台上熱可可冒煙、窗簾兩邊（下雨、想念、居家、慢活；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _win_geo(W, H):
    """窗戶玻璃範圍 (左, 上, 右, 下)。"""
    if W >= H:
        return int(W * 0.21), int(H * 0.08), int(W * 0.79), int(H * 0.78)
    return int(W * 0.1), int(H * 0.1), int(W * 0.9), int(H * 0.74)


@lru_cache(maxsize=4)
def _rain_room(W, H):
    """室內：暖色牆、窗框、窗台、窗簾、熱可可杯（RGBA，玻璃那塊挖空，快取）。"""
    S = min(W, H)
    gx0, gy0, gx1, gy1 = _win_geo(W, H)
    im = Image.fromarray(_night_bg(W, H, (96, 76, 62), (52, 40, 34))).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    fw = S * 0.035
    # 窗框
    d.rectangle([gx0 - fw, gy0 - fw, gx1 + fw, gy1 + fw], fill=(236, 230, 220, 255))
    d.rectangle([gx0 - fw * 0.35, gy0 - fw * 0.35, gx1 + fw * 0.35, gy1 + fw * 0.35], fill=(200, 192, 180, 255))
    # 窗台
    sy = gy1 + fw
    d.rectangle([gx0 - fw * 2.2, sy, gx1 + fw * 2.2, sy + S * 0.035], fill=(222, 214, 202, 255))
    d.rectangle([gx0 - fw * 2.2, sy + S * 0.035, gx1 + fw * 2.2, sy + S * 0.045], fill=(150, 136, 120, 255))
    # 窗簾（兩邊，亞麻色，柔和皺褶）
    cw = int((gx0 - fw) * 0.92 if W >= H else W * 0.11)
    top, bot = int(max(0, gy0 - fw * 2.5)), int(sy + S * 0.12 if W >= H else H * 0.9)
    if W < H:                                             # 直式：下面木地板
        d.rectangle([0, H * 0.9, W, H], fill=(92, 62, 40, 255))
        for k in range(6):
            d.line([(0, H * 0.9 + k * H * 0.018), (W, H * 0.9 + k * H * 0.018)], fill=(74, 50, 32, 255), width=1)
    if cw > 4:
        xs = np.arange(cw, dtype=np.float32)
        v = 0.78 + 0.16 * np.sin(xs / max(1.0, cw / 3.6) * 2 * np.pi) + 0.06 * np.sin(xs / max(1.0, cw / 9.0) * 2 * np.pi + 1)
        col = np.array([226, 210, 188], np.float32)
        band = (v[:, None] * col[None, :]).clip(0, 255).astype(np.uint8)
        blk = np.repeat(band[None, :, :], bot - top, 0)
        a_ = np.array(im)
        for x0 in (0, W - cw):
            sub = blk if x0 == 0 else blk[:, ::-1]
            a_[top:bot, x0:x0 + cw, :3] = sub
            a_[top:bot, x0:x0 + cw, 3] = 255
        im = Image.fromarray(a_, "RGBA")
        d = ImageDraw.Draw(im, "RGBA")
        for x0 in (0, W - cw):
            by = top + (bot - top) * 0.62
            d.rounded_rectangle([x0 + cw * 0.04, by, x0 + cw * 0.96, by + S * 0.022], radius=S * 0.011, fill=(190, 150, 96, 255))
        d.rectangle([0, top - S * 0.016, W, top + S * 0.004], fill=(110, 84, 60, 255))
    # 玻璃挖空（杯子、盆栽畫在挖空之後，才不會被挖掉）
    a_ = np.array(im)
    a_[gy0:gy1, gx0:gx1, 3] = 0
    im = Image.fromarray(a_, "RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    # 窗台上的杯子＋小盆栽
    mx = gx1 - (gx1 - gx0) * 0.18
    mr = S * 0.05
    d.rounded_rectangle([mx - mr, sy - mr * 1.7, mx + mr, sy + 1], radius=mr * 0.25, fill=(240, 236, 228, 255))
    d.ellipse([mx - mr, sy - mr * 1.85, mx + mr, sy - mr * 1.55], fill=(110, 70, 46, 255), outline=(240, 236, 228, 255),
              width=max(1, int(S * 0.004)))
    d.arc([mx + mr * 0.6, sy - mr * 1.35, mx + mr * 1.5, sy - mr * 0.45], -90, 90, fill=(240, 236, 228, 255),
          width=max(2, int(S * 0.008)))
    d.ellipse([mx - mr * 0.35, sy - mr * 1.15, mx + mr * 0.35, sy - mr * 0.55], fill=(214, 90, 90, 255))   # 杯上小愛心
    px = gx0 + (gx1 - gx0) * 0.16
    pr = S * 0.04
    d.polygon([(px - pr, sy - pr * 1.3), (px + pr, sy - pr * 1.3), (px + pr * 0.75, sy), (px - pr * 0.75, sy)],
              fill=(196, 110, 70, 255))
    for k in range(5):
        a = math.radians(-150 + k * 30)
        d.ellipse([px + math.cos(a) * pr * 1.1 - pr * 0.45, sy - pr * 1.3 + math.sin(a) * pr * 1.3 - pr * 0.3,
                   px + math.cos(a) * pr * 1.1 + pr * 0.45, sy - pr * 1.3 + math.sin(a) * pr * 1.3 + pr * 0.3],
                  fill=(70, 140, 80, 255))
    return im


@lru_cache(maxsize=6)
def _rain_drops(W, H, seed):
    """玻璃上的雨滴（RGBA 小圖、位置、速度）。"""
    rnd = random.Random(seed)
    gx0, gy0, gx1, gy1 = _win_geo(W, H)
    S = min(W, H)
    out = []
    for k in range(int(26 + (gx1 - gx0) * (gy1 - gy0) / (S * S) * 60)):
        r = S * (0.006 + rnd.random() ** 2 * 0.016)
        sp = 0.0 if rnd.random() < 0.55 else 0.05 + rnd.random() * 0.16
        out.append((rnd.random(), rnd.random(), r, sp, rnd.random()))
    return out


def _drop_sprite(r):
    r = max(2, int(r))
    s = Image.new("RGBA", (r * 2 + 2, int(r * 2.4) + 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(s)
    d.ellipse([1, int(r * 0.4), r * 2, int(r * 2.4)], fill=(30, 40, 50, 70), outline=(20, 26, 34, 120))
    d.ellipse([int(r * 0.6), int(r * 0.9), int(r * 1.1), int(r * 1.4)], fill=(255, 255, 255, 200))
    d.ellipse([int(r * 0.3), int(r * 1.2), int(r * 1.7), int(r * 2.3)], outline=(255, 255, 255, 60))
    return s


_DROP_SPR: dict = {}


@_sc("雨天窗邊")
def _rain_window(x: Ctx):
    """起霧的玻璃、雨滴滑下、擦出一塊看到窗外照片、霧上寫字。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["雨天窗邊"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    gx0, gy0, gx1, gy1 = _win_geo(W, H)
    gw, gh = gx1 - gx0, gy1 - gy0
    z = 1.0 + 0.05 * q
    big = x.img(i, int(gw * z), int(gh * z))
    oy, ox = (big.shape[0] - gh) // 2, (big.shape[1] - gw) // 2
    sharp = np.ascontiguousarray(big[oy:oy + gh, ox:ox + gw]).astype(np.float32)
    sharp = sharp * np.array([0.9, 0.96, 1.06], np.float32)           # 雨天偏冷
    # 窗外雨絲
    rl = Image.new("L", (gw, gh), 0)
    rd = ImageDraw.Draw(rl)
    rnd = random.Random(x.seed + 7)
    for k in range(int(gw * gh / (S * S) * 160) + 30):
        rx = rnd.random() * (gw + gh * 0.2)
        ry = ((rnd.random() + x.lt * (1.1 + rnd.random() * 0.6)) % 1.2 - 0.1) * gh
        ln = S * (0.03 + rnd.random() * 0.05)
        rd.line([(rx, ry), (rx - ln * 0.18, ry + ln)], fill=90 + int(rnd.random() * 80), width=1)
    ra = np.asarray(rl, np.float32)[:, :, None] / 255.0
    sharp = sharp * (1 - ra * 0.6) + 235 * ra * 0.6
    # 霧玻璃 = 模糊＋變白
    small = _acc.resize(np.clip(sharp, 0, 255).astype(np.uint8), (max(2, gw // 8), max(2, gh // 8)), interpolation=cv2.INTER_AREA)
    small = _acc.GaussianBlur(small, (0, 0), 2.2)
    fog = _acc.resize(small, (gw, gh), interpolation=cv2.INTER_LINEAR).astype(np.float32)
    fog = fog * 0.55 + np.array([200, 206, 212], np.float32) * 0.45
    # 擦乾淨的那一塊（橢圓，慢慢擦大；最後又起霧）
    mask = Image.new("L", (gw, gh), 0)
    md = ImageDraw.Draw(mask)
    wipe = _out((q - 0.06) / 0.3)
    refog = _e((q - 0.86) / 0.14) if i < n - 1 else 0.0
    cx, cy = gw / 2, gh * 0.37
    if wipe > 0:
        rx, ry = gw * 0.42 * wipe, gh * 0.3 * wipe
        # 手指擦的痕跡：好幾個圓沿著來回的路徑（只在上面，下面留霧寫字）
        steps = max(1, int(24 * wipe))
        for k in range(steps):
            u = k / 24
            px_ = cx + math.sin(u * math.pi * 5) * rx * 0.7
            py_ = cy - ry * 0.6 + u * ry * 1.2
            rr = ry * 0.5
            md.ellipse([px_ - rr, py_ - rr * 0.8, px_ + rr, py_ + rr * 0.8], fill=255)
        md.ellipse([cx - rx * 0.8, cy - ry * 0.8, cx + rx * 0.8, cy + ry * 0.8], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(max(2, S * 0.012)))
    # 霧上寫字（字的筆畫也是擦乾淨的）
    line = ps[i % len(ps)]
    t_w = (q - 0.34) / 0.36
    tmask = None
    if t_w > 0:
        nch = len(line)
        shown = line[:max(0, min(nch, int(math.ceil(t_w * nch))))]
        if shown:
            fs = min(_fit(line, _k(line, "hand"), gw * 0.62, gh * 0.15), int(S * 0.1))
            f = _font(_k(line, "hand"), fs)
            tl = Image.new("L", (gw, gh), 0)
            # 用完整一句定位置（字一個一個出現時不會跑）
            l_, t_, r_, b_ = ImageDraw.Draw(tl).textbbox((gw / 2, gh * 0.84), line, font=f, anchor="mm")
            ImageDraw.Draw(tl).text((l_, gh * 0.84), shown, font=f, fill=255, anchor="lm",
                                    stroke_width=max(1, int(fs * 0.05)), stroke_fill=255)
            tmask = np.asarray(tl.filter(ImageFilter.GaussianBlur(max(1, fs * 0.03))), np.float32)[:, :, None] / 255.0
    ma = np.asarray(mask, np.float32)[:, :, None] / 255.0 * (1 - refog)
    glass = fog * (1 - ma) + sharp * ma
    if tmask is not None:
        tm = tmask * (1 - refog)
        glass = glass * (1 - tm) + sharp * 0.55 * tm           # 手指寫過的地方：透明、看出去比較暗
    im = _rain_room(W, H).copy()
    base = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    base.paste(Image.fromarray(np.clip(glass, 0, 255).astype(np.uint8)).convert("RGBA"), (gx0, gy0))
    # 玻璃上的雨滴（有的停著、有的滑下來）
    gl = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
    for (fx, fy, r, sp, ph) in _rain_drops(W, H, x.seed):
        yy = ((fy + x.lt * sp) % 1.05) * gh
        xx = fx * gw
        key = int(r)
        spr = _DROP_SPR.get(key)
        if spr is None:
            spr = _DROP_SPR[key] = _drop_sprite(r)
        if sp > 0:
            ImageDraw.Draw(gl).line([(xx + r, yy - S * 0.08 * min(1.0, sp * 8)), (xx + r, yy + r)],
                                    fill=(255, 255, 255, 40), width=max(1, int(r * 0.5)))
        _ac(gl, spr, int(xx), int(yy))
    base.alpha_composite(gl, (gx0, gy0))
    base.alpha_composite(im)
    # 熱可可的熱氣
    sy = gy1 + S * 0.035
    mx = gx1 - gw * 0.18
    mr = S * 0.05
    for j in range(4):
        ph_ = (x.lt * 0.5 + j / 4) % 1.0
        sx_ = mx + math.sin(ph_ * 7 + j * 2) * mr * 0.35
        sy_ = sy - mr * 1.9 - ph_ * S * 0.14
        g = _gsp(mr * (0.3 + ph_ * 0.5), (255, 255, 255))
        _ac(base, _fade(g, 0.55 * (1 - ph_) * min(1.0, ph_ * 5)), int(sx_ - g.width / 2), int(sy_ - g.height / 2))
    return _np(base)


# ================================================================ v3.17 摩天輪
SCENES.update({
    "摩天輪": (4, "一起坐摩天輪|轉到最高點|看見整座城市|{year} 最美的夜晚",
            "黃昏轉夜晚的遊樂園：大摩天輪慢慢轉、輪框燈泡一閃一閃，每個車廂窗戶裡一張照片；"
            "輪到的車廂發光，照片從車廂飛出來變大放在旁邊、下面寫一句話（約會、遊樂園、全家出遊；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _wheel_geo(W, H):
    """(輪心 x, 輪心 y, 半徑, 大照片中心 x, 大照片中心 y, 大照片寬, 大照片高, 字 y)。"""
    if W >= H:
        R = H * 0.32
        return W * 0.27, H * 0.45, R, W * 0.71, H * 0.43, W * 0.34, H * 0.5, H * 0.83
    R = W * 0.32
    return W * 0.5, H * 0.66, R, W * 0.5, H * 0.235, W * 0.8, H * 0.26, H * 0.42


@lru_cache(maxsize=4)
def _wheel_bg(W, H):
    """黃昏天空（上紫下橘）、星星、城市剪影、摩天輪支架（不透明 RGBA，快取）。"""
    S = min(W, H)
    cx, cy, R, *_ = _wheel_geo(W, H)
    im = Image.fromarray(_night_bg(W, H, (34, 26, 78), (236, 128, 96))).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    rnd = random.Random(W * 5 + H)
    for _ in range(int(W * H / 9000) + 20):
        sx, sy = rnd.random() * W, rnd.random() * H * 0.45
        r = S * 0.002 * (0.5 + rnd.random())
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 255, 255, int(60 + 140 * (1 - sy / (H * 0.45)))))
    # 城市剪影
    base = H * 0.9
    x = 0.0
    while x < W:
        bw = S * (0.05 + rnd.random() * 0.07)
        bh = S * (0.06 + rnd.random() * 0.14)
        d.rectangle([x, base - bh, x + bw, H], fill=(46, 30, 62, 255))
        for wy in np.arange(base - bh + S * 0.015, base - S * 0.01, S * 0.024):
            for wx in np.arange(x + bw * 0.15, x + bw * 0.85, S * 0.02):
                if rnd.random() < 0.22:
                    d.rectangle([wx, wy, wx + S * 0.008, wy + S * 0.01], fill=(255, 214, 140, int(90 + rnd.random() * 120)))
        x += bw + S * 0.004
    d.rectangle([0, base, W, H], fill=(30, 20, 40, 255))
    # 支架（A 字形）
    lw = max(3, int(S * 0.014))
    for sg in (-1, 1):
        d.line([(cx, cy), (cx + sg * R * 0.62, base + S * 0.01)], fill=(230, 230, 240, 255), width=lw)
        d.line([(cx, cy), (cx + sg * R * 0.42, base + S * 0.01)], fill=(200, 200, 214, 255), width=max(2, lw // 2))
    d.rectangle([cx - R * 0.75, base - S * 0.004, cx + R * 0.75, base + S * 0.02], fill=(90, 70, 110, 255))
    return im


_WHEEL_N = 8


@_sc("摩天輪")
def _ferris(x: Ctx):
    """摩天輪轉、燈泡閃，輪到的車廂發光、照片飛出來放大＋寫字。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["摩天輪"][1], 1)
    n = max(1, min(_WHEEL_N, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    cx, cy, R, bx, by, bw, bh, ty = _wheel_geo(W, H)
    im = _wheel_bg(W, H).copy()
    d = _dr(im)
    rot = x.lt * 0.16                                     # 慢慢轉（弧度 / 秒）
    lw = max(2, int(S * 0.008))
    # 輪框、輻條
    d.ellipse([cx - R, cy - R, cx + R, cy + R], outline=(240, 240, 250, 255), width=lw)
    d.ellipse([cx - R * 0.93, cy - R * 0.93, cx + R * 0.93, cy + R * 0.93], outline=(210, 210, 226, 255), width=max(1, lw // 2))
    for k in range(_WHEEL_N * 2):
        a = rot + k * math.pi / _WHEEL_N
        d.line([(cx, cy), (cx + math.cos(a) * R, cy + math.sin(a) * R)], fill=(220, 220, 236, 255), width=max(1, lw // 2))
    d.ellipse([cx - S * 0.03, cy - S * 0.03, cx + S * 0.03, cy + S * 0.03], fill=(250, 220, 120, 255))
    # 燈泡（輪框上一圈，輪流亮）
    nb = 32
    cols = [(255, 120, 160), (255, 220, 110), (120, 220, 255)]
    for k in range(nb):
        a = rot + k * 2 * math.pi / nb
        lx, ly = cx + math.cos(a) * R, cy + math.sin(a) * R
        on = (k + int(x.lt * 3)) % 3
        col = cols[on]
        g = _gsp(S * 0.022, col)
        _ac(im, g, int(lx - g.width / 2), int(ly - g.height / 2))
    d = _dr(im)
    # 車廂（照片在圓窗裡；吊在輪框上，永遠朝下）
    cr = R * 0.2
    act = i % _WHEEL_N
    pop = None
    for k in range(_WHEEL_N):
        a = rot + k * 2 * math.pi / _WHEEL_N
        hx, hy = cx + math.cos(a) * R, cy + math.sin(a) * R
        sway = math.sin(x.lt * 1.5 + k) * cr * 0.06
        ccx, ccy = hx + sway, hy + cr * 1.15
        col = [(236, 72, 98), (255, 180, 50), (70, 170, 240), (120, 200, 110)][k % 4]
        if k == act:
            g = _gsp(cr * 2.6, (255, 240, 170))
            _ac(im, _fade(g, 0.55 + 0.25 * math.sin(x.lt * 6)), int(ccx - g.width / 2), int(ccy - g.height / 2))
            d = _dr(im)
        d.line([(hx, hy), (ccx, ccy - cr * 0.95)], fill=(230, 230, 240, 255), width=max(1, lw // 2))
        d.rounded_rectangle([ccx - cr, ccy - cr * 0.95, ccx + cr, ccy + cr * 0.95], radius=cr * 0.45, fill=col + (255,),
                            outline=(255, 255, 255, 255), width=max(1, lw // 2))
        wr = int(cr * 0.72)
        if wr > 3:
            pic = _circle_img(x.img(k % len(x.media), wr * 2, wr * 2))
            _ac(im, pic, int(ccx - wr), int(ccy - wr))
            d = _dr(im)
            d.ellipse([ccx - wr, ccy - wr, ccx + wr, ccy + wr], outline=(255, 255, 255, 255), width=max(1, lw // 2))
        if k == act:
            pop = (ccx, ccy, wr * 2)
    # 輪到的照片：從車廂飛出來變大
    t_in = min(0.7, seg * 0.25)
    p = _out(lt / t_in) if t_in > 0 else 1.0
    if i < n - 1 and seg - lt < 0.3:
        p_out = _e((0.3 - (seg - lt)) / 0.3)
    else:
        p_out = 0.0
    sx, sy, sw = pop if pop else (cx, cy, S * 0.1)
    w_ = sw + (bw - sw) * p
    h_ = sw + (bh - sw) * p
    pcx, pcy = sx + (bx - sx) * p, sy + (by - sy) * p
    a_ = 1 - p_out
    if a_ > 0.02 and w_ > 4 and h_ > 4:
        z = 1.0 + 0.04 * q
        big = x.img(i, int(w_ * z), int(h_ * z))
        oy, ox = (big.shape[0] - int(h_)) // 2, (big.shape[1] - int(w_)) // 2
        big = np.ascontiguousarray(big[oy:oy + int(h_), ox:ox + int(w_)])
        bd = max(3, int(S * 0.012))
        card = Image.new("RGBA", (big.shape[1] + bd * 2, big.shape[0] + bd * 2), (0, 0, 0, 0))
        ImageDraw.Draw(card).rounded_rectangle([0, 0, card.width - 1, card.height - 1], radius=bd * 3, fill=(255, 255, 255, 255))
        card.alpha_composite(_round_img(big, bd * 2), (bd, bd))
        if a_ < 1:
            card = _fade(card, a_)
        _drop(im, card, pcx, pcy, 0.0, 0.45 * a_)
    # 字
    line = ps[i % len(ps)]
    ta = max(0.0, min(1.0, (lt - t_in * 0.8) / 0.4)) * (1 - p_out)
    if ta > 0:
        fs = min(_fit(line, _k(line), bw * 1.05, S * 0.08), int(S * 0.08))
        _text(im, (bx, ty), line, fs, (255, 246, 220), _k(line), stroke=max(1, int(fs * 0.06)),
              stroke_fill=(120, 50, 80), alpha=int(255 * ta))
    return _np(im)


# ================================================================ v3.17 書法卷軸
SCENES.update({
    "書法卷軸": (4, "家和萬事興|歲月靜好 平安喜樂|花開富貴|{year} 墨香記憶",
             "淡墨山水底、梅花枝：卷軸從中間往兩邊（直式往下）打開，宣紙上照片像墨滴進水裡一樣暈開出現，"
             "毛筆一字一字寫出直排書法（空白分兩行），寫完蓋紅色印章（家人、長輩、古風、新年；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _ink_geo(W, H):
    """卷軸紙的範圍 (x0, y0, x1, y1) 與照片範圍、字的範圍。"""
    if W >= H:
        px0, py0, px1, py1 = W * 0.12, H * 0.13, W * 0.88, H * 0.87
        mg = (py1 - py0) * 0.08
        pic = (px0 + mg * 1.4, py0 + mg, px0 + (px1 - px0) * 0.6, py1 - mg)
        txt = (pic[2] + mg * 0.8, py0 + mg, px1 - mg * 1.2, py1 - mg * 1.6)
    else:
        px0, py0, px1, py1 = W * 0.08, H * 0.09, W * 0.92, H * 0.9
        mg = (px1 - px0) * 0.07
        pic = (px0 + mg, py0 + mg * 1.4, px1 - mg, py0 + (py1 - py0) * 0.58)
        txt = (px0 + mg, pic[3] + mg * 0.8, px1 - mg, py1 - mg * 1.4)
    return (px0, py0, px1, py1), pic, txt


@lru_cache(maxsize=4)
def _ink_bg(W, H):
    """米灰底＋淡墨遠山（兩層，模糊）＋左下梅花枝（不透明 RGBA，快取）。"""
    S = min(W, H)
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    top, bot = np.array((236, 230, 216), np.float32), np.array((206, 198, 182), np.float32)
    base = np.broadcast_to(top + (bot - top) * y, (H, W, 3)).copy()
    xs = np.arange(W, dtype=np.float32)
    for k, (lvl, amp, a) in enumerate(((0.62, 0.12, 0.16), (0.74, 0.1, 0.26))):
        ridge = H * lvl - H * amp * (0.55 * np.sin(xs / W * 6.1 + k * 2) + 0.3 * np.sin(xs / W * 13.7 + k)
                                     + 0.15 * np.sin(xs / W * 31 + k * 5))
        m = (np.arange(H, dtype=np.float32)[:, None] > ridge[None, :]).astype(np.float32)
        # 山頂濃、往下淡（水墨的樣子）
        depth = np.clip((np.arange(H, dtype=np.float32)[:, None] - ridge[None, :]) / (H * 0.25), 0, 1)
        m *= a * (1 - 0.7 * depth)
        m = cv2.GaussianBlur(m, (0, 0), max(1.0, S * 0.006))
        base = base * (1 - m[:, :, None]) + np.array((60, 62, 66), np.float32) * m[:, :, None]
    im = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)).convert("RGBA")
    d = _dr(im)
    # 梅花枝（左下往右上），墨色枝＋粉紅五瓣花
    rnd = random.Random(W * 3 + H)
    pts = [(-S * 0.02, H * 1.0), (S * 0.12, H - S * 0.2), (S * 0.2, H - S * 0.27), (S * 0.34, H - S * 0.33)]
    lw = max(2, int(S * 0.016))
    for a_, b_ in zip(pts, pts[1:]):
        d.line([a_, b_], fill=(48, 38, 34, 255), width=lw)
        lw = max(1, int(lw * 0.75))
    d.line([pts[1], (S * 0.06, H - S * 0.36)], fill=(48, 38, 34, 255), width=max(1, int(S * 0.008)))
    d.line([pts[2], (S * 0.3, H - S * 0.18)], fill=(48, 38, 34, 255), width=max(1, int(S * 0.006)))
    for (bx, by) in [pts[1], pts[2], pts[3], (S * 0.06, H - S * 0.36), (S * 0.3, H - S * 0.18), (S * 0.09, H - S * 0.28),
                     (S * 0.25, H - S * 0.3)]:
        r = S * (0.018 + rnd.random() * 0.01)
        for p in range(5):
            a = p * 2 * math.pi / 5 + rnd.random()
            cx_, cy_ = bx + math.cos(a) * r * 0.75, by + math.sin(a) * r * 0.75
            d.ellipse([cx_ - r * 0.6, cy_ - r * 0.6, cx_ + r * 0.6, cy_ + r * 0.6], fill=(232, 120, 140, 235))
        d.ellipse([bx - r * 0.3, by - r * 0.3, bx + r * 0.3, by + r * 0.3], fill=(250, 220, 120, 255))
    return im


@lru_cache(maxsize=4)
def _ink_paper(w, h):
    """裱好的卷軸：外圈淡青灰綾布、裡面宣紙（纖維紋），RGBA。"""
    w, h = max(4, int(w)), max(4, int(h))
    silk = np.zeros((h, w, 3), np.float32) + np.array((176, 188, 182), np.float32)
    rng = np.random.default_rng(7)
    silk += rng.normal(0, 3, (h, w, 1)).astype(np.float32)
    im = Image.fromarray(np.clip(silk, 0, 255).astype(np.uint8)).convert("RGBA")
    m = int(min(w, h) * 0.035)
    pw, ph = max(2, w - m * 2), max(2, h - m * 2)
    paper = np.zeros((ph, pw, 3), np.float32) + np.array((246, 240, 224), np.float32)
    fib = rng.normal(0, 1, (ph // 3 + 1, pw // 3 + 1)).astype(np.float32)
    fib = cv2.resize(cv2.GaussianBlur(fib, (0, 0), 1.2), (pw, ph))
    paper += fib[:, :, None] * 5
    im.paste(Image.fromarray(np.clip(paper, 0, 255).astype(np.uint8)), (m, m))
    d = ImageDraw.Draw(im)
    d.rectangle([m - 2, m - 2, m + pw + 1, m + ph + 1], outline=(150, 132, 92), width=2)
    return im


@lru_cache(maxsize=8)
def _ink_field(w, h, seed):
    """照片暈開用的場：中心 0、邊緣 1，加一點低頻雜訊（墨在水裡散開、邊緣不規則）。"""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx = np.abs(xx / max(1, w - 1) * 2 - 1)
    dy = np.abs(yy / max(1, h - 1) * 2 - 1)
    r = (dx ** 4 + dy ** 4) ** 0.25
    rng = np.random.default_rng(seed)
    nz = rng.random((h // 12 + 2, w // 12 + 2)).astype(np.float32)
    nz = cv2.resize(cv2.GaussianBlur(nz, (0, 0), 1.0), (w, h), interpolation=cv2.INTER_CUBIC)
    nz2 = cv2.resize(rng.random((h // 4 + 2, w // 4 + 2)).astype(np.float32), (w, h))
    return r * 0.8 + (nz - 0.5) * 0.35 + (nz2 - 0.5) * 0.06


def _ink_photo(x: Ctx, i, w, h, p):
    """照片（帶宣紙質感），alpha 依暈開程度 p（0~1，1 = 邊緣仍是不規則的墨邊）。"""
    img = x.img(i, w, h).astype(np.float32)
    g = img.mean(axis=2, keepdims=True)
    img = img * 0.82 + g * 0.18                                     # 稍微淡一點像印在紙上
    img = img * 0.9 + np.array((246, 240, 224), np.float32) * 0.1
    f = _ink_field(w, h, i * 7 + 3)
    thr = 0.05 + 0.82 * _out(p)
    a = np.clip((thr - f) / 0.07, 0, 1)
    out = np.dstack([np.clip(img, 0, 255), a * 255]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


@lru_cache(maxsize=96)
def _brush_char(ch, fs):
    """毛筆字的遮罩（楷書，L）。"""
    f = _font("hand", fs)
    s = int(fs * 1.5)
    m = Image.new("L", (s, s), 0)
    ImageDraw.Draw(m).text((s / 2, s / 2), ch, font=f, fill=255, anchor="mm")
    return m


def _brush_put(im, ch, cx, cy, fs, p, age):
    """寫一個字：從上往下出現（p 0~1），剛寫好的字有一點墨暈（age 秒數越大越淡）。"""
    if p <= 0:
        return
    m = _brush_char(ch, fs)
    s = m.width
    if p < 1:
        ramp = np.clip((p * 1.25 * s - np.arange(s, dtype=np.float32)) / (s * 0.12), 0, 1)[:, None]
        a = (np.asarray(m, np.float32) * ramp).astype(np.uint8)
        m = Image.fromarray(a)
    x0, y0 = int(cx - s / 2), int(cy - s / 2)
    if age < 0.8:
        bleed = m.filter(ImageFilter.GaussianBlur(max(1, fs * 0.04)))
        bl = Image.new("RGBA", (s, s), (40, 34, 30, 0))
        bl.putalpha(bleed.point(lambda v: int(v * 0.35 * (1 - age / 0.8))))
        _ac(im, bl, x0, y0)
    lay = Image.new("RGBA", (s, s), (26, 22, 20, 0))
    lay.putalpha(m)
    _ac(im, lay, x0, y0)


@lru_cache(maxsize=8)
def _seal_img(sz, ch):
    """紅色印章（白字，邊緣有一點斑駁）。"""
    sz = max(8, int(sz))
    im = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, sz - 1, sz - 1], radius=sz * 0.08, fill=(186, 34, 30, 255))
    f = _font("hand", sz * 0.72)
    d.text((sz / 2, sz / 2), ch, font=f, fill=(0, 0, 0, 0), anchor="mm")
    rng = np.random.default_rng(sz)
    a = np.asarray(im.split()[3], np.float32) * (0.75 + 0.25 * (rng.random((sz, sz)) > 0.18))
    im.putalpha(Image.fromarray(a.astype(np.uint8)))
    return im


def _brush_layout(line, txt, land, S):
    """每個字的位置 [(字, x, y)] 與字大小。橫式直排（右到左），直式橫排（上到下）。"""
    rows = [r for r in line.split(" ") if r] or [line]
    x0, y0, x1, y1 = txt
    aw, ah = x1 - x0, y1 - y0
    out = []
    if land:
        ml = max(len(r) for r in rows)
        fs = int(min(ah / max(1, ml) * 0.86, aw / len(rows) * 0.62, S * 0.16))
        colw = fs * 1.35
        cx0 = (x0 + x1) / 2 + colw * (len(rows) - 1) / 2
        for ci, r in enumerate(rows):
            cx = cx0 - ci * colw
            top = y0 + (ah - ml * fs * 1.08) / 2 + fs * 0.54
            for k, ch in enumerate(r):
                out.append((ch, cx, top + k * fs * 1.08))
    else:
        ml = max(len(r) for r in rows)
        fs = int(min(aw / max(1, ml) * 0.92, ah / len(rows) * 0.62, S * 0.14))
        rowh = fs * 1.3
        cy0 = (y0 + y1) / 2 - rowh * (len(rows) - 1) / 2
        for ri, r in enumerate(rows):
            lx = (x0 + x1) / 2 - fs * 1.04 * (len(r) - 1) / 2
            for k, ch in enumerate(r):
                out.append((ch, lx + k * fs * 1.04, cy0 + ri * rowh))
    return out, fs


@_sc("書法卷軸")
def _calligraphy(x: Ctx):
    """卷軸打開、照片墨暈出現、毛筆一字一字寫、蓋印章；換張時新照片從舊照片上暈開。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["書法卷軸"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    (px0, py0, px1, py1), pic, txt = _ink_geo(W, H)
    im = _ink_bg(W, H).copy()
    # 卷軸打開（只有開頭）
    t_open = min(0.9, x.dur * 0.15)
    op = _out(x.lt / t_open) if t_open > 0 else 1.0
    paper = _ink_paper(px1 - px0, py1 - py0)
    if land:
        cx = (px0 + px1) / 2
        half = (px1 - px0) / 2 * op
        vis = (int(cx - half), int(py0), int(cx + half), int(py1))
    else:
        bot = py0 + (py1 - py0) * op
        vis = (int(px0), int(py0), int(px1), int(bot))
    # 紙的陰影
    d = _dr(im)
    so = S * 0.012
    d.rectangle([vis[0] + so, vis[1] + so, vis[2] + so, vis[3] + so], fill=(0, 0, 0, 50))
    sheet = paper.copy()
    if op > 0.35:
        sd = ImageDraw.Draw(sheet)
        # 照片：新的從舊的上面暈開
        pw, ph = int(pic[2] - pic[0]), int(pic[3] - pic[1])
        t_in = min(1.4, seg * 0.4)
        p_new = max(0.0, (lt - (t_open * 0.6 if i == 0 else 0.0)) / t_in)
        ox, oy = int(pic[0] - px0), int(pic[1] - py0)
        if i > 0 and p_new < 1:
            sheet.alpha_composite(_ink_photo(x, i - 1, pw, ph, 1.0), (ox, oy))
        if p_new > 0:
            sheet.alpha_composite(_ink_photo(x, i, pw, ph, min(1.0, p_new)), (ox, oy))
        del sd
        # 字：舊的字淡掉，新的字一字一字寫
        def _write(line, u_chars, fade, seal_p, now_age):
            chars, fs = _brush_layout(line, (txt[0] - px0, txt[1] - py0, txt[2] - px0, txt[3] - py0), land, S)
            lay = Image.new("RGBA", sheet.size, (0, 0, 0, 0))
            for k, (ch, cx_, cy_) in enumerate(chars):
                pk = u_chars - k
                if pk <= 0:
                    break
                _brush_put(lay, ch, cx_, cy_, fs, min(1.0, pk), now_age(k))
            if seal_p > 0 and chars:
                ch, lx, ly = chars[-1]
                sz = fs * 0.62
                if land:
                    sx_, sy_ = lx, ly + fs * 0.62 + sz * 0.6
                    sy_ = min(sy_, txt[3] - py0 + sz * 0.5)
                else:
                    sx_, sy_ = lx + fs * 0.62 + sz * 0.62, ly + fs * 0.1
                    sx_ = min(sx_, txt[2] - px0 + sz * 0.3)
                sc = 1.0 + 0.5 * (1 - _out(seal_p))
                sl = _seal_img(int(sz * sc), "福")
                _ac(lay, _fade(sl, min(1.0, seal_p * 1.6)), int(sx_ - sl.width / 2), int(sy_ - sl.height / 2))
            if fade < 1:
                lay = _fade(lay, fade)
            sheet.alpha_composite(lay)
        line = ps[i % len(ps)]
        n_ch = len(line.replace(" ", ""))
        t_w0 = t_in * 0.55 + (t_open * 0.6 if i == 0 else 0.0)
        t_w = max(0.6, min(seg * 0.45, 0.32 * n_ch))
        per = t_w / max(1, n_ch)
        u_chars = max(0.0, (lt - t_w0) / per)
        t_seal = t_w0 + t_w + 0.15
        seal_p = max(0.0, min(1.0, (lt - t_seal) / 0.22))
        if i > 0 and lt < 0.35:
            old = ps[(i - 1) % len(ps)]
            _write(old, 99, 1 - lt / 0.35, 1.0, lambda k: 9.0)
        _write(line, u_chars, 1.0, seal_p, lambda k: max(0.0, lt - (t_w0 + per * (k + 1))))
    sheet = sheet.crop((vis[0] - int(px0), vis[1] - int(py0), vis[2] - int(px0), vis[3] - int(py0)))
    if sheet.width > 1 and sheet.height > 1:
        im.alpha_composite(sheet, (max(0, vis[0]), max(0, vis[1])))
    # 卷軸木軸（深色木頭＋金色軸頭）
    d = _dr(im)
    rr = S * 0.022
    if land:
        for xx in (vis[0], vis[2]):
            d.rounded_rectangle([xx - rr, py0 - S * 0.03, xx + rr, py1 + S * 0.03], radius=rr, fill=(92, 52, 30, 255))
            d.rectangle([xx - rr * 0.35, py0 - S * 0.03, xx - rr * 0.1, py1 + S * 0.03], fill=(140, 90, 56, 255))
            for yy in (py0 - S * 0.03, py1 + S * 0.03):
                d.ellipse([xx - rr * 1.2, yy - rr * 0.7, xx + rr * 1.2, yy + rr * 0.7], fill=(210, 170, 80, 255))
    else:
        for yy in (vis[1], vis[3]):
            d.rounded_rectangle([px0 - S * 0.03, yy - rr, px1 + S * 0.03, yy + rr], radius=rr, fill=(92, 52, 30, 255))
            d.rectangle([px0 - S * 0.03, yy - rr * 0.35, px1 + S * 0.03, yy - rr * 0.1], fill=(140, 90, 56, 255))
            for xx in (px0 - S * 0.03, px1 + S * 0.03):
                d.ellipse([xx - rr * 0.7, yy - rr * 1.2, xx + rr * 0.7, yy + rr * 1.2], fill=(210, 170, 80, 255))
        # 掛繩
        d.line([(px0 + (px1 - px0) * 0.3, vis[1] - rr), (W / 2, max(2, vis[1] - S * 0.07)),
                (px0 + (px1 - px0) * 0.7, vis[1] - rr)], fill=(150, 40, 36, 255), width=max(1, int(S * 0.005)))
    # 梅花瓣飄落（前景）
    rnd = random.Random(x.seed)
    for k in range(9):
        sp = 0.06 + rnd.random() * 0.05
        ph_ = rnd.random()
        yy = ((x.lt * sp + ph_) % 1.0) * (H * 1.1) - H * 0.05
        xx = (rnd.random() * W + math.sin(x.lt * 1.2 + k) * S * 0.04) % W
        r = S * (0.006 + rnd.random() * 0.006)
        d.ellipse([xx - r, yy - r * 0.7, xx + r, yy + r * 0.7], fill=(236, 130, 150, 200))
    return _np(im)


# ================================================================ v3.17 咖啡拉花
SCENES.update({
    "咖啡拉花": (4, "來杯咖啡吧|慢慢享受|今天也辛苦了|{year} 咖啡時光",
             "俯看木頭咖啡桌：拿鐵杯冒熱氣，奶泡先拉出一顆愛心，照片像拉花一樣浮現在奶泡上（咖啡色調），"
             "旁邊牛皮紙小卡手寫一句；換張時湯匙一攪、奶泡轉一圈再換（咖啡廳、下午茶、約會；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _cafe_geo(W, H):
    """(杯心 x, 杯心 y, 杯半徑, 小卡中心 x, 小卡中心 y, 小卡寬, 小卡高, 小卡角度)。"""
    if W >= H:
        R = H * 0.3
        return W * 0.36, H * 0.5, R, W * 0.76, H * 0.52, W * 0.3, H * 0.34, -4.0
    R = W * 0.3
    return W * 0.5, H * 0.38, R, W * 0.5, H * 0.76, W * 0.78, H * 0.16, 2.5


@lru_cache(maxsize=4)
def _cafe_bg(W, H):
    """木頭桌面、杯盤、湯匙、咖啡豆、餅乾（不透明 RGBA，快取）；杯子裡面留給奶泡。"""
    S = min(W, H)
    cx, cy, R, *_ = _cafe_geo(W, H)
    im = Image.fromarray(_wood(W, H, 5)).convert("RGBA")
    d = _dr(im)
    # 柔和暗角
    sh = Image.new("L", (W, H), 0)
    ImageDraw.Draw(sh).ellipse([cx - R * 1.55, cy - R * 1.4, cx + R * 1.75, cy + R * 1.75], fill=110)
    sh = sh.filter(ImageFilter.GaussianBlur(S * 0.03))
    sl = Image.new("RGBA", (W, H), (30, 16, 6, 0))
    sl.putalpha(sh)
    im.alpha_composite(sl)
    d = _dr(im)
    # 盤子
    pr = R * 1.42
    d.ellipse([cx - pr, cy - pr, cx + pr, cy + pr], fill=(246, 244, 240, 255))
    d.ellipse([cx - pr * 0.86, cy - pr * 0.86, cx + pr * 0.86, cy + pr * 0.86], outline=(226, 222, 214, 255),
              width=max(1, int(S * 0.004)))
    # 湯匙（盤子右下）
    a = math.radians(38)
    sx, sy = cx + math.cos(a) * pr * 0.78, cy + math.sin(a) * pr * 0.78
    ex, ey = cx + math.cos(a) * pr * 1.45, cy + math.sin(a) * pr * 1.45
    d.line([(sx, sy), (ex, ey)], fill=(196, 198, 204, 255), width=max(2, int(S * 0.014)))
    d.ellipse([sx - R * 0.13, sy - R * 0.09, sx + R * 0.13, sy + R * 0.09], fill=(206, 208, 214, 255))
    # 杯子把手（右上）
    hx, hy = cx + R * 0.98, cy - R * 0.5
    d.rounded_rectangle([hx - R * 0.08, hy - R * 0.14, hx + R * 0.34, hy + R * 0.14], radius=R * 0.12,
                        fill=(250, 250, 248, 255), outline=(226, 224, 220, 255), width=max(1, int(S * 0.003)))
    # 杯身（俯看：外圈白、內緣一圈陰影）
    d.ellipse([cx - R * 1.04, cy - R * 1.02, cx + R * 1.08, cy + R * 1.08], fill=(0, 0, 0, 40))
    d.ellipse([cx - R, cy - R, cx + R, cy + R], fill=(252, 252, 250, 255))
    # 咖啡豆、餅乾
    rnd = random.Random(W + H * 7)
    land = W >= H
    spots = ([(cx - R * 1.75, cy - R * 0.9), (cx - R * 1.55, cy + R * 1.1), (cx + R * 1.5, cy + R * 1.35)] if land else
             [(cx - R * 1.25, cy + R * 1.45), (cx + R * 1.2, cy - R * 1.25), (cx - R * 1.2, cy - R * 1.3)])
    for bx, by in spots:
        for _ in range(4):
            px_, py_ = bx + (rnd.random() - 0.5) * R * 0.4, by + (rnd.random() - 0.5) * R * 0.4
            ang = rnd.random() * 180
            bw_, bh_ = S * 0.026, S * 0.018
            bean = Image.new("RGBA", (int(bw_ * 2 + 4), int(bh_ * 2 + 4)), (0, 0, 0, 0))
            bd_ = ImageDraw.Draw(bean)
            bd_.ellipse([2, 2, bean.width - 3, bean.height - 3], fill=(86, 48, 26, 255))
            bd_.arc([bean.width * 0.25, 2, bean.width * 0.75, bean.height - 3], 280, 80, fill=(40, 20, 10, 255),
                    width=max(1, int(S * 0.003)))
            bean = bean.rotate(ang, expand=True, resample=Image.BILINEAR)
            _ac(im, bean, int(px_ - bean.width / 2), int(py_ - bean.height / 2))
    kx, ky = (cx - R * 1.6, cy + R * 0.25) if land else (cx + R * 1.05, cy + R * 1.4)
    kr = S * 0.065
    d = _dr(im)
    d.ellipse([kx - kr + S * 0.005, ky - kr + S * 0.008, kx + kr + S * 0.005, ky + kr + S * 0.008], fill=(0, 0, 0, 60))
    d.ellipse([kx - kr, ky - kr, kx + kr, ky + kr], fill=(214, 160, 92, 255))
    for _ in range(7):
        a_ = rnd.random() * math.tau
        rr = rnd.random() * kr * 0.7
        cr = kr * 0.12
        d.ellipse([kx + math.cos(a_) * rr - cr, ky + math.sin(a_) * rr - cr, kx + math.cos(a_) * rr + cr,
                   ky + math.sin(a_) * rr + cr], fill=(70, 38, 20, 255))
    return im


@lru_cache(maxsize=4)
def _foam(D):
    """拿鐵表面（咖啡色＋邊緣深一圈＋小泡泡），D×D float32。"""
    yy, xx = np.mgrid[0:D, 0:D].astype(np.float32)
    r = np.sqrt((xx - D / 2) ** 2 + (yy - D / 2) ** 2) / (D / 2)
    base = np.array((176, 116, 66), np.float32)
    rim = np.array((112, 62, 30), np.float32)
    k = np.clip((r - 0.72) / 0.28, 0, 1)[:, :, None]
    img = base * (1 - k) + rim * k
    rng = np.random.default_rng(D)
    nz = cv2.resize(rng.random((D // 6 + 2, D // 6 + 2)).astype(np.float32), (D, D))
    img = img + (nz[:, :, None] - 0.5) * 14
    return img


@lru_cache(maxsize=4)
def _heart_mask(D):
    """拉花愛心（軟邊），D×D float32 0~1。"""
    m = Image.new("L", (D * 2, D * 2), 0)
    d = ImageDraw.Draw(m)
    s = D * 2
    pts = []
    for k in range(120):
        t = k / 120 * math.tau
        hx = 16 * math.sin(t) ** 3
        hy = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((s / 2 + hx / 17 * s * 0.4, s / 2 + hy / 17 * s * 0.4 + s * 0.03))
    d.polygon(pts, fill=255)
    m = m.resize((D, D), Image.LANCZOS).filter(ImageFilter.GaussianBlur(max(1, D * 0.012)))
    return np.asarray(m, np.float32) / 255


def _latte(img):
    """照片 → 拿鐵拉花色（深咖啡到奶白），保留一點原本顏色。"""
    f = img.astype(np.float32)
    g = (f[..., 0] * 0.3 + f[..., 1] * 0.59 + f[..., 2] * 0.11) / 255
    g = np.clip((g - 0.12) / 0.8, 0, 1) ** 0.9
    dark, light = np.array((104, 60, 30), np.float32), np.array((250, 238, 214), np.float32)
    lat = dark + (light - dark) * g[:, :, None]
    return lat * 0.8 + f * 0.2


def _swirl(img, amt):
    """奶泡被湯匙攪：越靠中心轉越多。"""
    D = img.shape[0]
    yy, xx = np.mgrid[0:D, 0:D].astype(np.float32)
    dx, dy = xx - D / 2, yy - D / 2
    r = np.sqrt(dx * dx + dy * dy) / (D / 2)
    a = np.arctan2(dy, dx) + amt * np.clip(1 - r, 0, 1) ** 1.5
    rr = r * (D / 2)
    mx = (D / 2 + np.cos(a) * rr).astype(np.float32)
    my = (D / 2 + np.sin(a) * rr).astype(np.float32)
    return cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


@_sc("咖啡拉花")
def _latte_art(x: Ctx):
    """拉愛心 → 照片浮現在奶泡上 → 小卡手寫一句；換張時湯匙一攪。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["咖啡拉花"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    cx, cy, R, kx, ky, kw, kh, kang = _cafe_geo(W, H)
    im = _cafe_bg(W, H).copy()
    rin = R * 0.86
    D = max(8, int(rin * 2))
    foam = _foam(D).copy()
    t_sw = min(0.7, seg * 0.2) if i > 0 else 0.0           # 攪拌
    t_heart = t_sw + min(0.8, seg * 0.2)                    # 拉愛心
    t_pic = t_heart + min(0.9, seg * 0.22)                  # 照片浮現
    hm = _heart_mask(D)
    milk = np.array((250, 242, 226), np.float32)

    def _pic(k):
        return _latte(x.img(k, D, D))

    if i > 0 and lt < t_sw:
        # 舊照片被攪散、變回奶泡
        u = lt / t_sw
        old = foam * u + _pic(i - 1) * (1 - u)
        foam = _swirl(old, 5.0 * _e(u))
    else:
        hp = max(0.0, min(1.0, (lt - t_sw) / max(0.05, t_heart - t_sw)))
        pp = max(0.0, min(1.0, (lt - t_heart) / max(0.05, t_pic - t_heart)))
        if hp > 0:
            # 愛心從中間長大（拉花）
            sc = 0.25 + 0.75 * _out(hp)
            hmk = cv2.resize(hm, None, fx=sc, fy=sc)
            o = (D - hmk.shape[0]) // 2
            m = np.zeros_like(hm)
            m[o:o + hmk.shape[0], o:o + hmk.shape[1]] = hmk
            a = (m * (1 - pp * 0.85))[:, :, None]
            foam = foam * (1 - a) + milk * a
        if pp > 0:
            yy, xx = np.ogrid[0:D, 0:D]
            r = np.sqrt((xx - D / 2) ** 2 + (yy - D / 2) ** 2) / (D / 2)
            edge = np.clip((0.97 - r) / 0.1, 0, 1)
            grow = np.clip((pp * 1.25 - r) / 0.25, 0, 1)
            a = (edge * grow)[:, :, None]
            foam = foam * (1 - a) + _pic(i) * a
        if hp < 1 and lt > t_sw:
            # 牛奶從上面倒下來（細白線）
            d0 = _dr(im)
            wl = max(2, int(S * 0.01 * (1 - hp)))
            d0.line([(cx, 0), (cx, cy)], fill=(250, 244, 232, 220), width=wl)
    # 杯裡的內容（圓形），慢慢晃一點點
    if lt > t_pic:
        M = cv2.getRotationMatrix2D((D / 2, D / 2), math.sin(x.lt * 0.6) * 1.5, 1.0)
        foam = cv2.warpAffine(foam, M, (D, D), borderMode=cv2.BORDER_REFLECT)
    cup = Image.fromarray(np.clip(foam, 0, 255).astype(np.uint8)).convert("RGBA")
    mk = Image.new("L", (D * 2, D * 2), 0)
    ImageDraw.Draw(mk).ellipse([0, 0, D * 2 - 1, D * 2 - 1], fill=255)
    cup.putalpha(mk.resize((D, D), Image.LANCZOS))
    _ac(im, cup, int(cx - D / 2), int(cy - D / 2))
    d = _dr(im)
    d.ellipse([cx - rin, cy - rin, cx + rin, cy + rin], outline=(214, 206, 196, 255), width=max(1, int(S * 0.006)))
    # 杯緣亮光
    d.arc([cx - R * 0.95, cy - R * 0.95, cx + R * 0.95, cy + R * 0.95], 200, 250, fill=(255, 255, 255, 200),
          width=max(1, int(S * 0.006)))
    # 湯匙攪拌（換張時）
    if i > 0 and lt < t_sw:
        u = lt / t_sw
        a_ = u * math.tau * 1.5
        tx_, ty_ = cx + math.cos(a_) * rin * 0.45, cy + math.sin(a_) * rin * 0.45
        d.line([(tx_, ty_), (tx_ + R * 0.9, ty_ - R * 1.1)], fill=(200, 202, 208, 255), width=max(2, int(S * 0.014)))
        d.ellipse([tx_ - R * 0.1, ty_ - R * 0.07, tx_ + R * 0.1, ty_ + R * 0.07], fill=(210, 212, 218, 255))
    # 熱氣（幾條半透明彎線往上飄）
    for k in range(3):
        ph = (x.lt * 0.35 + k / 3) % 1.0
        a = int(70 * math.sin(math.pi * ph))
        if a <= 2:
            continue
        bx = cx + (k - 1) * R * 0.35
        by = cy - R * 0.2 - ph * R * 1.1
        pts = [(bx + math.sin(j * 0.7 + x.lt * 2 + k) * R * 0.07, by - j * R * 0.06) for j in range(10)]
        d.line(pts, fill=(255, 255, 255, a), width=max(2, int(S * 0.012)), joint="curve")
    # 牛皮紙小卡＋手寫字
    line = ps[i % len(ps)]
    ka = max(0.0, min(1.0, (lt - t_heart) / 0.35))
    keep_old = i > 0 and lt < t_heart                       # 攪拌、拉愛心時小卡還是上一句
    if keep_old:
        line, ka = ps[(i - 1) % len(ps)], 1.0
    if ka > 0:
        card = Image.new("RGBA", (int(kw), int(kh)), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        cd.rounded_rectangle([0, 0, card.width - 1, card.height - 1], radius=kh * 0.06, fill=(206, 172, 124, 255))
        rr = np.random.default_rng(int(kw)).normal(0, 6, (card.height, card.width, 1))
        arr = np.asarray(card, np.float32).copy()
        arr[..., :3] = np.clip(arr[..., :3] + rr, 0, 255)
        card = Image.fromarray(arr.astype(np.uint8), "RGBA")
        cd = ImageDraw.Draw(card)
        cd.ellipse([kw / 2 - kh * 0.04, kh * 0.08, kw / 2 + kh * 0.04, kh * 0.16], fill=(120, 80, 50, 255))
        n_ch = len(line)
        t_w = max(0.6, min(seg * 0.4, 0.22 * n_ch))
        u = 1.0 if keep_old else max(0.0, min(1.0, (lt - t_heart - 0.2) / t_w))
        shown = line[:int(round(n_ch * u))]
        fs = min(_fit(line, _k(line, "hand"), kw * 0.84, kh * 0.42), int(S * 0.1))
        f = _font(_k(line, "hand"), fs)
        full_w = ImageDraw.Draw(Image.new("L", (4, 4))).textlength(line, font=f)
        if shown:
            cd.text((kw / 2 - full_w / 2, kh * 0.56), shown, font=f, fill=(70, 38, 20, 255), anchor="lm")
        if u >= 1:
            hr = fs * 0.22
            hx_, hy_ = kw / 2 + full_w / 2 + hr * 1.6, kh * 0.56 - fs * 0.3
            if hx_ + hr < kw:
                cd.polygon([(hx_, hy_ + hr * 1.2), (hx_ - hr, hy_), (hx_ - hr * 0.5, hy_ - hr * 0.6), (hx_, hy_ - hr * 0.2),
                            (hx_ + hr * 0.5, hy_ - hr * 0.6), (hx_ + hr, hy_)], fill=(210, 60, 70, 255))
        if ka < 1:
            card = _fade(card, ka)
        _drop(im, card, kx, ky + (1 - _out(ka)) * S * 0.03, kang, 0.4 * ka)
    return _np(im)


# ================================================================ v3.17 畫布油畫
SCENES.update({
    "畫布油畫": (4, "人生如畫|每一天都是作品|色彩繽紛的日子|{year} 我的畫展",
             "畫室裡的木頭畫架：畫筆一筆一筆把照片畫成油畫（筆觸、畫布紋），新的一張直接畫在舊的上面，"
             "畫完下面銅牌浮出一句話，旁邊調色盤（藝術、畫展、回憶、旅行風景；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _easel_geo(W, H):
    """(畫布中心 x, y, 寬, 高, 銅牌中心 x, y, 寬, 高)。"""
    if W >= H:
        ch = H * 0.6
        cw = ch * 4 / 3
        cx, cy = W * 0.44, H * 0.4
        return cx, cy, cw, ch, cx, cy + ch / 2 + H * 0.1, cw * 0.72, H * 0.1
    cw = W * 0.8
    ch = cw * 4 / 3
    cx, cy = W * 0.5, H * 0.38
    return cx, cy, cw, ch, cx, cy + ch / 2 + H * 0.075, cw * 0.86, H * 0.07


@lru_cache(maxsize=4)
def _studio_bg(W, H):
    """畫室：暖灰牆＋聚光、木地板、畫架腳、調色盤（不透明 RGBA，快取）。"""
    S = min(W, H)
    land = W >= H
    cx, cy, cw, ch, bx, by, bw, bh = _easel_geo(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    spot = np.exp(-(((xx - cx) / (W * 0.55)) ** 2 + ((yy - cy) / (H * 0.6)) ** 2))
    wall = np.array((96, 86, 78), np.float32) + np.array((110, 96, 80), np.float32) * spot[:, :, None]
    floor_y = int(H * (0.86 if land else 0.9))
    im = Image.fromarray(np.clip(wall, 0, 255).astype(np.uint8)).convert("RGBA")
    fl = Image.fromarray(_wood(W, H - floor_y, 9)).convert("RGBA")
    im.alpha_composite(fl, (0, floor_y))
    d = _dr(im)
    d.rectangle([0, floor_y, W, floor_y + max(2, int(S * 0.008))], fill=(60, 40, 28, 255))
    # 畫架（三支腳＋橫木）
    wood = (130, 86, 50, 255)
    lw = max(3, int(S * 0.018))
    top = cy - ch / 2 - S * 0.06
    d.line([(cx, top), (cx, floor_y + S * 0.02)], fill=(110, 72, 42, 255), width=lw)
    d.line([(cx - cw * 0.08, top + S * 0.02), (cx - cw * 0.42, floor_y + S * 0.03)], fill=wood, width=lw)
    d.line([(cx + cw * 0.08, top + S * 0.02), (cx + cw * 0.42, floor_y + S * 0.03)], fill=wood, width=lw)
    ly = cy + ch / 2 + S * 0.01
    d.rectangle([cx - cw * 0.56, ly, cx + cw * 0.56, ly + S * 0.025], fill=(150, 100, 60, 255))
    # 調色盤
    if land:
        px, py, pr = W * 0.86, H * 0.74, S * 0.13
    else:
        px, py, pr = W * 0.24, H * 0.9, S * 0.13
    d.ellipse([px - pr + S * 0.006, py - pr * 0.7 + S * 0.01, px + pr + S * 0.006, py + pr * 0.7 + S * 0.01], fill=(0, 0, 0, 70))
    d.ellipse([px - pr, py - pr * 0.7, px + pr, py + pr * 0.7], fill=(210, 168, 116, 255))
    d.ellipse([px + pr * 0.3, py + pr * 0.05, px + pr * 0.58, py + pr * 0.3], fill=(150, 112, 70, 255))
    for k, col in enumerate(((220, 40, 40), (250, 200, 40), (40, 120, 220), (60, 170, 80), (250, 250, 250), (150, 60, 160))):
        a = math.pi * (0.95 + k * 0.2)
        bx_, by_ = px + math.cos(a) * pr * 0.62, py + math.sin(a) * pr * 0.44
        r = pr * 0.13
        d.ellipse([bx_ - r, by_ - r * 0.8, bx_ + r, by_ + r * 0.8], fill=col + (255,))
    return im


@lru_cache(maxsize=6)
def _stroke_field(w, h, seed):
    """筆觸順序場（0~1，越小越早畫到）＋每一筆的位置（給畫筆用）。"""
    rnd = random.Random(seed)
    N = 90
    strokes = []
    # 先大筆刷底（大範圍、橫向），再小筆描細節（中間多一點）
    for k in range(N):
        big = k < N * 0.45
        L = (0.45 if big else 0.22) * w * (0.7 + rnd.random() * 0.6)
        wd = (0.16 if big else 0.07) * min(w, h) * (0.7 + rnd.random() * 0.6)
        if big:
            sx, sy = rnd.random() * w, rnd.random() * h
        else:
            sx, sy = w * (0.5 + (rnd.random() - 0.5) * 0.8), h * (0.5 + (rnd.random() - 0.5) * 0.8)
        ang = (rnd.random() - 0.5) * 1.0 + (0.0 if rnd.random() < 0.6 else math.pi / 2)
        strokes.append((sx, sy, L, wd, ang))
    f = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(f)
    for k in range(N - 1, -1, -1):                       # 早畫的蓋在上面（值比較小）
        sx, sy, L, wd, ang = strokes[k]
        dx, dy = math.cos(ang) * L / 2, math.sin(ang) * L / 2
        d.line([(sx - dx, sy - dy), (sx + dx, sy + dy)], fill=int(k / N * 230), width=max(2, int(wd)))
        d.ellipse([sx + dx - wd / 2, sy + dy - wd / 2, sx + dx + wd / 2, sy + dy + wd / 2], fill=int(k / N * 230))
    arr = np.asarray(f, np.float32) / 255
    arr = cv2.GaussianBlur(arr, (0, 0), max(1.0, min(w, h) * 0.008))
    # 鬃毛紋（拉長的雜訊）＋依面積排名：每一刻畫上去的面積差不多（不會最後剩一堆白洞）
    rng = np.random.default_rng(seed)
    st = cv2.resize(rng.random((max(2, h // 3), max(2, w // 40))).astype(np.float32), (w, h))
    arr = arr + (st - 0.5) * 0.06
    order = np.argsort(arr, axis=None, kind="stable")
    rank = np.empty(order.size, np.float32)
    rank[order] = np.linspace(0, 1, order.size, dtype=np.float32)
    return rank.reshape(h, w), strokes


@lru_cache(maxsize=4)
def _canvas_tex(w, h):
    """畫布的布紋（乘上去用），h×w×1 float32 約 0.9~1.05。"""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    k = max(2.0, min(w, h) / 160)
    t = 0.97 + 0.03 * np.sin(xx / k * math.pi) * np.sin(yy / k * math.pi) + 0.015 * np.sin(yy / k * 2.1)
    return t[:, :, None]


def _oil(img):
    """照片 → 油畫感（縮小中值模糊、加飽和、放大）。"""
    h, w = img.shape[:2]
    s = cv2.resize(img, (max(8, w // 3), max(8, h // 3)), interpolation=cv2.INTER_AREA)
    s = cv2.medianBlur(s, 3)
    hsv = cv2.cvtColor(s, cv2.COLOR_RGB2HSV).astype(np.float32)
    hsv[..., 1] = np.clip(hsv[..., 1] * 1.25, 0, 255)
    s = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2RGB)
    up = cv2.resize(s, (w, h), interpolation=cv2.INTER_CUBIC)
    return cv2.addWeighted(up, 0.85, img, 0.15, 0).astype(np.float32)


@_sc("畫布油畫")
def _oil_canvas(x: Ctx):
    """畫筆一筆一筆把照片畫上畫布（新的畫在舊的上面），畫完銅牌浮出一句話。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["畫布油畫"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    cx, cy, cw, ch, bx, by, bw, bh = _easel_geo(W, H)
    im = _studio_bg(W, H).copy()
    w_, h_ = max(8, int(cw)), max(8, int(ch))
    t_paint = max(0.6, min(seg * 0.55, 2.6))
    p = max(0.0, min(1.0, lt / t_paint))
    tex = _canvas_tex(w_, h_)
    under = np.full((h_, w_, 3), 246.0, np.float32) if i == 0 else _oil(x.img(i - 1, w_, h_))
    if p >= 1:
        art = _oil(x.img(i, w_, h_))
    else:
        field, strokes = _stroke_field(w_, h_, 17 + i * 31)
        a = np.clip((p * 1.06 - field) / 0.06, 0, 1)[:, :, None]
        art = under * (1 - a) + _oil(x.img(i, w_, h_)) * a
    art = np.clip(art * tex, 0, 255).astype(np.uint8)
    # 畫布（白邊＋陰影）
    d = _dr(im)
    so = S * 0.012
    d.rectangle([cx - cw / 2 + so, cy - ch / 2 + so, cx + cw / 2 + so, cy + ch / 2 + so], fill=(0, 0, 0, 80))
    d.rectangle([cx - cw / 2 - S * 0.006, cy - ch / 2 - S * 0.006, cx + cw / 2 + S * 0.006, cy + ch / 2 + S * 0.006],
                fill=(236, 230, 218, 255))
    im.alpha_composite(Image.fromarray(art).convert("RGBA"), (int(cx - cw / 2), int(cy - ch / 2)))
    # 畫架上方夾子
    d = _dr(im)
    d.rectangle([cx - S * 0.03, cy - ch / 2 - S * 0.03, cx + S * 0.03, cy - ch / 2 + S * 0.012], fill=(110, 72, 42, 255))
    # 畫筆（跟著現在這一筆走）
    if 0 < p < 1:
        field, strokes = _stroke_field(w_, h_, 17 + i * 31)
        sub = field[::6, ::6]
        j = int(np.argmin(np.abs(sub - p)))                 # 畫筆在「現在剛畫到」的地方
        sy, sx = (j // sub.shape[1]) * 6, (j % sub.shape[1]) * 6
        tx_, ty_ = cx - cw / 2 + sx, cy - ch / 2 + sy
        hx, hy = tx_ + S * 0.2, ty_ + S * 0.22
        d.line([(tx_ + S * 0.03, ty_ + S * 0.033), (hx, hy)], fill=(176, 40, 40, 255), width=max(3, int(S * 0.016)))
        d.line([(tx_ + S * 0.012, ty_ + S * 0.013), (tx_ + S * 0.034, ty_ + S * 0.037)], fill=(200, 200, 208, 255),
               width=max(3, int(S * 0.018)))
        col = tuple(int(v) for v in art[int(min(h_ - 1, max(0, sy))), int(min(w_ - 1, max(0, sx)))])
        d.ellipse([tx_ - S * 0.012, ty_ - S * 0.012, tx_ + S * 0.016, ty_ + S * 0.016], fill=col + (255,))
    # 銅牌＋字
    line = ps[i % len(ps)]
    ta = max(0.0, min(1.0, (lt - t_paint) / 0.4))
    if i > 0 and lt < t_paint:
        line, ta = ps[(i - 1) % len(ps)], max(0.0, 1 - lt / 0.3)
    pl = Image.new("RGBA", (int(bw), int(bh)), (0, 0, 0, 0))
    pd = ImageDraw.Draw(pl)
    pd.rounded_rectangle([0, 0, pl.width - 1, pl.height - 1], radius=bh * 0.12, fill=(170, 130, 60, 255),
                         outline=(230, 196, 120, 255), width=max(1, int(bh * 0.05)))
    pd.rectangle([pl.width * 0.03, pl.height * 0.12, pl.width * 0.97, pl.height * 0.2], fill=(214, 178, 104, 255))
    for sx_ in (bh * 0.25, pl.width - bh * 0.25):
        pd.ellipse([sx_ - bh * 0.07, bh * 0.5 - bh * 0.07, sx_ + bh * 0.07, bh * 0.5 + bh * 0.07], fill=(110, 80, 36, 255))
    if ta > 0:
        fs = min(_fit(line, _k(line, "serif"), bw * 0.8, bh * 0.56), int(S * 0.08))
        _text(pl, (pl.width / 2, pl.height * 0.55), line, fs, (60, 36, 12), _k(line, "serif"), shadow=False,
              alpha=int(255 * ta))
    _drop(im, pl, bx, by, 0.0, 0.35)
    return _np(im)


# ================================================================ v3.17 鋼琴琴譜
SCENES.update({
    "鋼琴琴譜": (4, "為你彈一首歌|回憶的旋律|愛的協奏曲|{year} 我們的歌",
             "暖光房間裡的黑色鋼琴：譜架上兩邊是五線譜，中間照片像琴譜一樣翻頁換張；琴鍵一個一個按下發金光、"
             "音符從琴鍵飄上去；鍵盤下面金字寫一句話（音樂、鋼琴、才藝、回憶；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _piano_geo(W, H):
    """(照片中心 x, y, 寬, 高, 譜架 y, 金字 y, 鍵盤上緣, 鍵盤下緣, 白鍵數)。"""
    if W >= H:
        ph = H * 0.44
        return W / 2, H * 0.3, ph * 4 / 3, ph, H * 0.54, H * 0.6, H * 0.68, H * 0.9, 24
    pw = W * 0.7
    return W / 2, H * 0.33, pw, pw * 4 / 3, H * 0.6, H * 0.645, H * 0.69, H * 0.82, 12


@lru_cache(maxsize=4)
def _piano_bg(W, H):
    """暖色牆＋燈光、黑色鋼琴身、譜架、兩邊五線譜、鍵盤（白鍵黑鍵）；不透明 RGBA，快取。"""
    S = min(W, H)
    cx, cy, pw, ph, sy, ty, k0, k1, nk = _piano_geo(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    lamp = np.exp(-(((xx - W * 0.5) / (W * 0.6)) ** 2 + ((yy - H * 0.1) / (H * 0.55)) ** 2))
    wall = np.array((52, 34, 30), np.float32) + np.array((120, 82, 50), np.float32) * lamp[:, :, None]
    im = Image.fromarray(np.clip(wall, 0, 255).astype(np.uint8)).convert("RGBA")
    rnd0 = random.Random(W * 11 + H)
    for _ in range(14):                                   # 牆上暖色散景光點
        g = _gsp(S * (0.04 + rnd0.random() * 0.06), (255, 200 + rnd0.randint(0, 40), 140))
        _ac(im, _fade(g, 0.25 + rnd0.random() * 0.3), int(rnd0.random() * W - g.width / 2),
            int(rnd0.random() * sy * 0.9 - g.height / 2))
    d = _dr(im)
    # 鋼琴身（黑色亮面，上緣一條反光）
    top = sy - S * 0.02
    d.rectangle([0, top, W, H], fill=(16, 14, 16, 255))
    d.rectangle([0, top, W, top + S * 0.006], fill=(90, 84, 90, 255))
    d.rectangle([0, k1, W, H], fill=(22, 20, 22, 255))
    d.rectangle([0, k1, W, k1 + S * 0.01], fill=(70, 66, 72, 255))
    # 兩邊琴譜（五線譜＋音符）
    sw = pw * (0.62 if W >= H else 0.0)
    for side in ((-1, 1) if W >= H else ()):
        x0 = cx + side * (pw / 2 + S * 0.02) - (sw if side < 0 else 0)
        y0, y1 = cy - ph / 2 + S * 0.02, cy + ph / 2
        d.rectangle([x0, y0, x0 + sw, y1], fill=(246, 240, 226, 255))
        rnd = random.Random(int(x0))
        for r in range(5):
            ly0 = y0 + (y1 - y0) * (0.14 + r * 0.18)
            for l_ in range(5):
                yy_ = ly0 + l_ * S * 0.011
                d.line([(x0 + sw * 0.06, yy_), (x0 + sw * 0.94, yy_)], fill=(90, 80, 70, 255), width=1)
            for k in range(6):
                nx = x0 + sw * (0.14 + k * 0.14)
                ny = ly0 + S * 0.011 * rnd.randint(0, 8) / 2
                nr = S * 0.007
                d.ellipse([nx - nr * 1.3, ny - nr, nx + nr * 1.3, ny + nr], fill=(40, 34, 30, 255))
                d.line([(nx + nr * 1.2, ny), (nx + nr * 1.2, ny - S * 0.035)], fill=(40, 34, 30, 255), width=max(1, int(S * 0.002)))
    # 譜架橫木
    d.rectangle([cx - pw / 2 - sw - S * 0.05, sy - S * 0.012, cx + pw / 2 + sw + S * 0.05, sy + S * 0.01], fill=(40, 30, 28, 255))
    # 鍵盤
    kw = W / nk
    for k in range(nk):
        x0 = k * kw
        d.rectangle([x0 + 1, k0, x0 + kw - 1, k1], fill=(248, 246, 240, 255))
        d.rectangle([x0 + 1, k1 - S * 0.008, x0 + kw - 1, k1], fill=(214, 210, 200, 255))
    for k in range(nk):
        if k % 7 in (0, 1, 3, 4, 5):
            bx = (k + 1) * kw
            d.rectangle([bx - kw * 0.3, k0, bx + kw * 0.3, k0 + (k1 - k0) * 0.6], fill=(20, 18, 20, 255))
    d.rectangle([0, k0 - S * 0.012, W, k0], fill=(120, 20, 24, 255))      # 紅色絨布條
    return im


def _note_sprite(S, col):
    sz = max(8, int(S * 0.085))
    im = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = sz * 0.17
    d.ellipse([sz * 0.15, sz * 0.66, sz * 0.15 + r * 2.4, sz * 0.66 + r * 1.8], fill=col)
    d.line([(sz * 0.15 + r * 2.3, sz * 0.75), (sz * 0.15 + r * 2.3, sz * 0.12)], fill=col, width=max(1, int(sz * 0.07)))
    d.line([(sz * 0.15 + r * 2.3, sz * 0.12), (sz * 0.85, sz * 0.3)], fill=col, width=max(1, int(sz * 0.09)))
    return im


@_sc("鋼琴琴譜")
def _piano_sheet(x: Ctx):
    """照片像琴譜翻頁換張、琴鍵一個個按下發光、音符飄上去、琴身金字。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["鋼琴琴譜"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    cx, cy, pw, ph, sy, ty, k0, k1, nk = _piano_geo(W, H)
    im = _piano_bg(W, H).copy()
    # 照片（白邊琴譜紙），換張時像翻頁：舊的往中間壓扁、新的展開
    t_turn = min(0.5, seg * 0.18)
    if i > 0 and lt < t_turn:
        u = lt / t_turn
        k_, sxs = (i - 1, 1 - _e(u * 2)) if u < 0.5 else (i, _e(u * 2 - 1))
    else:
        k_, sxs = i, 1.0
    bd = max(3, int(S * 0.012))
    if sxs > 0.02:
        z = 1.0 + 0.04 * q
        big = x.img(k_, int(pw * z), int(ph * z))
        oy, ox = (big.shape[0] - int(ph)) // 2, (big.shape[1] - int(pw)) // 2
        big = np.ascontiguousarray(big[oy:oy + int(ph), ox:ox + int(pw)])
        card = _card_img(big, bd, color=(250, 246, 236))
        if sxs < 0.999:
            card = card.resize((max(2, int(card.width * sxs)), card.height), Image.BILINEAR)
        _drop(im, card, cx, cy, 0.0, 0.5)
    # 琴鍵：依旋律一個一個按（一拍一個）
    kw = W / nk
    d = _dr(im)
    mel = [0, 2, 4, 5, 7, 9, 7, 4, 2, 4, 0, 7]
    bt = x.beat
    cur = int(x.lt / bt)
    for back in range(3):
        j = cur - back
        if j < 0:
            continue
        key = (nk // 2 - 4 + mel[j % len(mel)] + (j // len(mel)) % 2 * 2) % nk
        age = x.lt - j * bt
        a = max(0.0, 1 - age / (bt * 1.6))
        if a <= 0:
            continue
        x0 = key * kw
        if back == 0:                                       # 按下去（黑鍵下面那一段變暗＋金色）
            d.rectangle([x0 + 1, k0 + (k1 - k0) * 0.6 + 1, x0 + kw - 1, k1], fill=(232, 206, 140, 255))
        g = _gsp(kw * 1.8, (255, 214, 120))
        _ac(im, _fade(g, a * 0.8), int(x0 + kw / 2 - g.width / 2), int(k0 - g.height / 2 + S * 0.02))
        d = _dr(im)
        # 音符往上飄
        nt = _note_sprite(S, (255, 226, 150, 255))
        gl = _gsp(S * 0.05, (255, 200, 110))
        ny = k0 - age * S * 0.22 - S * 0.04
        nx = x0 + kw / 2 + math.sin(age * 3 + j) * S * 0.03
        if ny > 0:
            _ac(im, _fade(gl, a * 0.7), int(nx - gl.width / 2), int(ny - gl.height / 2))
            _ac(im, _fade(nt, a), int(nx - nt.width / 2), int(ny - nt.height / 2))
            d = _dr(im)
    # 琴身金字
    line = ps[i % len(ps)]
    ta = max(0.0, min(1.0, (lt - t_turn) / 0.4))
    if i > 0 and lt < t_turn:
        line, ta = ps[(i - 1) % len(ps)], 1 - lt / t_turn
    if ta > 0:
        fs = min(_fit(line, _k(line, "serif"), W * 0.7, (H - k1) * 0.55), int(S * 0.08))
        _text(im, (W / 2, (k1 + S * 0.01 + H) / 2), line, fs, (236, 196, 110), _k(line, "serif"),
              shadow=False, alpha=int(255 * ta))
    return _np(im)


# ================================================================ v3.17 露天電影院
SCENES.update({
    "露天電影院": (4, "今晚的電影是我們|主演：全家人|最難忘的一幕|{year} 全劇終",
              "星空下的露天電影院：開頭膠卷倒數 3、2、1，後面放映機的光束打到大銀幕（光裡有灰塵飄），照片在銀幕上微微閃爍，"
              "下面白色電影字幕一句一句，前面一排車子剪影（家庭、約會、電影、回憶；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _drivein_geo(W, H):
    """銀幕 (中心 x, 中心 y, 寬, 高)、放映機位置 (x, y)。"""
    if W >= H:
        sw = W * 0.58
        return W / 2, H * 0.36, sw, sw * 9 / 16, W / 2, H * 1.02
    sw = W * 0.8
    return W / 2, H * 0.37, sw, sw * 5 / 4, W / 2, H * 1.02


@lru_cache(maxsize=4)
def _drivein_bg(W, H):
    """夜空、星星、遠山、草地、銀幕架、車子剪影（不透明 RGBA，快取）。"""
    S = min(W, H)
    cx, cy, sw, sh, px, py = _drivein_geo(W, H)
    im = Image.fromarray(_night_bg(W, H, (10, 14, 40), (40, 32, 70))).convert("RGBA")
    d = _dr(im)
    rnd = random.Random(W * 7 + H * 3)
    for _ in range(int(W * H / 6000) + 30):
        sx, sy = rnd.random() * W, rnd.random() * H * 0.7
        r = S * 0.0018 * (0.5 + rnd.random() * 1.2)
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 255, 240, int(80 + rnd.random() * 170)))
    gy = H * (0.72 if W >= H else 0.74)
    xs = np.linspace(0, W, 40)
    hill = [(float(xx_), gy - S * (0.05 + 0.04 * math.sin(xx_ / W * 5 + 1) + 0.02 * math.sin(xx_ / W * 13))) for xx_ in xs]
    d.polygon(hill + [(W, H), (0, H)], fill=(18, 20, 38, 255))
    d.rectangle([0, gy, W, H], fill=(14, 22, 20, 255))
    # 銀幕架（兩支柱子）＋銀幕外框
    pw_ = max(3, int(S * 0.014))
    for sx_ in (cx - sw * 0.42, cx + sw * 0.42):
        if gy + S * 0.02 > cy + sh / 2:                 # 很寬的畫面（21:9）銀幕會比地面低，就不畫柱子
            d.rectangle([sx_ - pw_, cy + sh / 2, sx_ + pw_, gy + S * 0.02], fill=(30, 30, 40, 255))
    d.rectangle([cx - sw / 2 - S * 0.012, cy - sh / 2 - S * 0.012, cx + sw / 2 + S * 0.012, cy + sh / 2 + S * 0.012],
                fill=(36, 36, 46, 255))
    # 車子剪影（前景，一排）
    n = 5 if W >= H else 3
    base = H * 0.97
    for k in range(n):
        ccx = W * (k + 0.5) / n + (rnd.random() - 0.5) * W * 0.04
        cw_ = W / n * 0.82
        ch_ = S * 0.09
        body = [ccx - cw_ / 2, base - ch_ * 0.55, ccx + cw_ / 2, base]
        d.rounded_rectangle(body, radius=ch_ * 0.25, fill=(6, 8, 14, 255))
        d.rounded_rectangle([ccx - cw_ * 0.3, base - ch_ * 1.05, ccx + cw_ * 0.26, base - ch_ * 0.4], radius=ch_ * 0.3,
                            fill=(6, 8, 14, 255))
        for side in (-1, 1):
            lx = ccx + side * cw_ * 0.42
            d.ellipse([lx - S * 0.008, base - ch_ * 0.4, lx + S * 0.008, base - ch_ * 0.28], fill=(200, 30, 30, 255))
    return im


@lru_cache(maxsize=4)
def _beam(W, H):
    """放映機光束（梯形，往銀幕越來越淡、邊緣柔和），RGBA。"""
    S = min(W, H)
    cx, cy, sw, sh, px, py = _drivein_geo(W, H)
    m = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(m)
    d.polygon([(px - S * 0.01, py), (px + S * 0.01, py), (cx + sw * 0.46, cy + sh * 0.46), (cx - sw * 0.46, cy - sh * 0.46 + sh * 0.92)],
              fill=255)
    d.polygon([(px - S * 0.01, py), (px + S * 0.01, py), (cx + sw * 0.46, cy - sh * 0.46), (cx - sw * 0.46, cy - sh * 0.46)],
              fill=255)
    m = m.filter(ImageFilter.GaussianBlur(S * 0.02))
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    a = np.asarray(m, np.float32) * (0.1 + 0.18 * yy)
    out = Image.new("RGBA", (W, H), (210, 220, 255, 0))
    out.putalpha(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)))
    return out


def _leader(w, h, lt, S):
    """膠卷倒數（3、2、1）：灰底、十字線、圓圈、指針掃過。"""
    num = 3 - int(lt / 0.45)
    u = (lt % 0.45) / 0.45
    im = Image.new("RGBA", (w, h), (150, 146, 136, 255))
    d = ImageDraw.Draw(im, "RGBA")
    cx, cy = w / 2, h / 2
    r = min(w, h) * 0.38
    d.line([(0, cy), (w, cy)], fill=(40, 40, 40, 255), width=max(1, int(S * 0.003)))
    d.line([(cx, 0), (cx, h)], fill=(40, 40, 40, 255), width=max(1, int(S * 0.003)))
    d.pieslice([cx - r * 1.6, cy - r * 1.6, cx + r * 1.6, cy + r * 1.6], -90, -90 + 360 * u, fill=(90, 88, 82, 255))
    for rr in (r, r * 0.86):
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=(245, 245, 240, 255), width=max(2, int(S * 0.006)))
    _text(im, (cx, cy), str(max(1, num)), int(r * 1.3), (20, 20, 20), "latin", shadow=False)
    return im


@_sc("露天電影院")
def _drive_in(x: Ctx):
    """開頭膠卷倒數，之後銀幕放照片（閃爍、暗角）＋白色字幕，光束裡灰塵飄。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["露天電影院"][1], 1)
    cx, cy, sw, sh, px, py = _drivein_geo(W, H)
    im = _drivein_bg(W, H).copy()
    t_lead = min(1.35, x.dur * 0.18)
    w_, h_ = max(8, int(sw)), max(8, int(sh))
    flick = 0.93 + 0.07 * math.sin(x.lt * 37) * math.sin(x.lt * 23 + 1)
    if x.lt < t_lead:
        scr = _leader(w_, h_, x.lt / t_lead * 1.35, S)
        line, ta = "", 0.0
    else:
        n = max(1, min(6, len(x.media)))
        lt2 = x.lt - t_lead
        seg = (x.dur - t_lead) / n
        i = min(n - 1, int(lt2 / seg))
        lt = lt2 - i * seg
        z = 1.0 + 0.05 * (lt / seg)
        big = x.img(i, int(w_ * z), int(h_ * z))
        oy, ox = (big.shape[0] - h_) // 2, (big.shape[1] - w_) // 2
        arr = big[oy:oy + h_, ox:ox + w_].astype(np.float32)
        # 換張：很快的白閃（燈打亮）
        fl = max(0.0, 1 - lt / 0.18) if i > 0 else 0.0
        yy, xx = np.ogrid[0:h_, 0:w_]
        vig = 1 - 0.35 * (((xx / w_ - 0.5) ** 2) * 2.2 + ((yy / h_ - 0.5) ** 2) * 2.2)
        arr = arr * (vig[:, :, None] * flick) + 255 * fl
        scr = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")
        line = ps[i % len(ps)]
        ta = max(0.0, min(1.0, (lt - 0.25) / 0.3)) * max(0.0, min(1.0, (seg - lt) / 0.2 + (1 if i == n - 1 else 0)))
    im.alpha_composite(scr, (int(cx - sw / 2), int(cy - sh / 2)))
    # 光束＋灰塵
    im.alpha_composite(_fade(_beam(W, H), flick))
    d = _dr(im)
    rnd = random.Random(x.seed)
    for k in range(26):
        u = (rnd.random() + x.lt * (0.02 + rnd.random() * 0.03)) % 1.0
        bx = px + (cx + (rnd.random() - 0.5) * sw * 0.8 - px) * u
        by = py + (cy + (rnd.random() - 0.5) * sh * 0.8 - py) * u + math.sin(x.lt + k) * S * 0.01
        r = S * 0.0025 * (0.6 + rnd.random())
        d.ellipse([bx - r, by - r, bx + r, by + r], fill=(255, 255, 255, int(60 + 80 * rnd.random())))
    # 電影字幕（白字黑邊，銀幕下面）
    if ta > 0 and line:
        fs = min(_fit(line, _k(line), sw * 0.8, sh * 0.11), int(S * 0.06))
        _text(im, (cx, cy + sh / 2 - fs * 0.9), line, fs, (255, 255, 255), _k(line), stroke=max(1, int(fs * 0.08)),
              stroke_fill=(0, 0, 0), alpha=int(255 * ta))
    return _np(im)


# ================================================================ v3.17 手機鎖定畫面
SCENES.update({
    "手機鎖定畫面": (4, "媽媽：今天有吃飯嗎？|爸爸：週末回家吃飯|妹妹：照片傳給你了|家人群組：我愛你們",
               "手機鎖定畫面：照片當桌布（換張時淡入、慢慢推近），大大的時間和日期，通知卡片一則一則從上面滑下來堆疊"
               "（直式整個畫面就是手機，橫式是手機放中間、後面模糊照片；字：一張一則通知，「名字：內容」）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _lock_icon(sz, col):
    sz = max(6, int(sz))
    im = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    lw = max(1, sz // 9)
    d.arc([sz * 0.25, sz * 0.05, sz * 0.75, sz * 0.6], 180, 360, fill=col, width=lw)
    d.line([(sz * 0.25, sz * 0.33), (sz * 0.25, sz * 0.48)], fill=col, width=lw)
    d.line([(sz * 0.75, sz * 0.33), (sz * 0.75, sz * 0.48)], fill=col, width=lw)
    d.rounded_rectangle([sz * 0.14, sz * 0.45, sz * 0.86, sz * 0.98], radius=sz * 0.12, fill=col)
    return im


_APP_COLS = [((52, 199, 89), "訊息"), ((0, 160, 255), "聊天"), ((255, 149, 0), "相簿"), ((255, 59, 92), "提醒事項")]


def _notif_card(w, h, line, k, S):
    """一則通知（毛玻璃白色圓角卡片、App 圖示、名字、內容）。"""
    card = Image.new("RGBA", (int(w), int(h)), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle([0, 0, card.width - 1, card.height - 1], radius=h * 0.22, fill=(246, 246, 250, 225))
    col, app = _APP_COLS[k % len(_APP_COLS)]
    isz = h * 0.56
    ix, iy = h * 0.2, (h - isz) / 2
    d.rounded_rectangle([ix, iy, ix + isz, iy + isz], radius=isz * 0.24, fill=col + (255,))
    d.ellipse([ix + isz * 0.24, iy + isz * 0.26, ix + isz * 0.76, iy + isz * 0.7], fill=(255, 255, 255, 255))
    if "：" in line:
        who, msg = line.split("：", 1)
    elif ":" in line:
        who, msg = line.split(":", 1)
    else:
        who, msg = app, line
    tx = ix + isz + h * 0.2
    tw = w - tx - h * 0.2
    fs1 = max(8, int(h * 0.24))
    f1 = _font(_k(who), fs1)
    d.text((tx, h * 0.33), who, font=f1, fill=(20, 20, 24, 255), anchor="lm")
    fsm = max(8, int(h * 0.18))
    d.text((w - h * 0.22, h * 0.33), "現在", font=_font("title", fsm), fill=(120, 120, 128, 255), anchor="rm")
    fs2 = min(max(8, int(h * 0.24)), _fit(msg.strip(), _k(msg), tw, h * 0.3))
    d.text((tx, h * 0.68), msg.strip(), font=_font(_k(msg), fs2), fill=(40, 40, 46, 255), anchor="lm")
    return card


@_sc("手機鎖定畫面")
def _lock_screen(x: Ctx):
    """照片桌布＋大時鐘＋通知一則一則滑下來堆疊。"""
    import datetime as _dt
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["手機鎖定畫面"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    land = W >= H
    # 螢幕大小（直式 = 整個畫面；橫式 = 中間一支手機）
    if land:
        ph = int(H * 0.92)
        pw = int(ph * 0.48)
        bez = max(5, pw // 24)
        sw_, sh_ = pw - bez * 2, ph - bez * 2
        im = _pil(_blur_bg(x.m(i), W, H, 0.45))
    else:
        sw_, sh_ = W, H
        im = None
    Sx = min(sw_, sh_ * 0.56)
    # 桌布：新的淡入（推近一點點）
    z = 1.0 + 0.06 * q
    cur = x.img(i, int(sw_ * z), int(sh_ * z))
    oy, ox = (cur.shape[0] - sh_) // 2, (cur.shape[1] - sw_) // 2
    wall = cur[oy:oy + sh_, ox:ox + sw_].astype(np.float32)
    if i > 0 and lt < 0.5:
        prev = x.img(i - 1, int(sw_ * 1.06), int(sh_ * 1.06))
        py_, px_ = (prev.shape[0] - sh_) // 2, (prev.shape[1] - sw_) // 2
        k = _e(lt / 0.5)
        wall = prev[py_:py_ + sh_, px_:px_ + sw_].astype(np.float32) * (1 - k) + wall * k
    # 上面稍微暗一點（字比較清楚）
    g = np.linspace(0.72, 1.0, sh_, dtype=np.float32)[:, None, None]
    g = np.minimum(g, 1.0) * np.where(np.arange(sh_)[:, None, None] > sh_ * 0.75, 0.86, 1.0)
    scr = Image.fromarray(np.clip(wall * g, 0, 255).astype(np.uint8)).convert("RGBA")
    # 狀態列、鎖頭、日期、時間
    d = ImageDraw.Draw(scr, "RGBA")
    fsb = max(8, int(Sx * 0.045))
    d.text((sw_ * 0.08, sh_ * 0.028), "5G", font=_font("title", fsb), fill=(255, 255, 255, 240), anchor="lm")
    for k_ in range(4):                                  # 訊號格
        hx_ = sw_ * 0.08 + fsb * (1.5 + k_ * 0.42)
        d.rectangle([hx_, sh_ * 0.028 + fsb * (0.35 - 0.15 * k_), hx_ + fsb * 0.26, sh_ * 0.028 + fsb * 0.4],
                    fill=(255, 255, 255, 240))
    bx, by = sw_ * 0.9, sh_ * 0.028
    d.rounded_rectangle([bx - fsb * 1.2, by - fsb * 0.42, bx + fsb * 0.2, by + fsb * 0.42], radius=fsb * 0.15,
                        outline=(255, 255, 255, 230), width=max(1, fsb // 10))
    d.rectangle([bx - fsb * 1.05, by - fsb * 0.28, bx - fsb * 0.1, by + fsb * 0.28], fill=(255, 255, 255, 230))
    li = _lock_icon(Sx * 0.06, (255, 255, 255, 235))
    scr.alpha_composite(li, (int(sw_ / 2 - li.width / 2), int(sh_ * 0.065)))
    today = _dt.date.today()
    wk = "一二三四五六日"[today.weekday()]
    date_s = f"{today.month}月{today.day}日 星期{wk}"
    _text(scr, (sw_ / 2, sh_ * 0.15), date_s, int(Sx * 0.06), (255, 255, 255), "title", shadow=True)
    mins = 41 + i
    clock = f"9:{mins:02d}"
    _text(scr, (sw_ / 2, sh_ * 0.24), clock, int(Sx * 0.27), (255, 255, 255), "latin", shadow=True)
    # 通知：一則一則從上面滑下來，新的在最上面（最多 3 則）
    cw, chh = sw_ * 0.9, Sx * 0.2
    top = sh_ * 0.42 if not land else sh_ * 0.4
    t0 = min(0.6, seg * 0.25)
    a_in = _back(min(1.0, max(0.0, (lt - t0) / 0.35)), 1.4) if lt >= t0 else 0.0
    step = chh * 1.12
    for j in range(max(0, i - 3), i + 1):
        if j == i and lt < t0:
            continue
        if j == i:
            y = top - (1 - a_in) * chh * 1.2
            al_ = min(1.0, max(0.0, a_in))
        else:
            slot = (i - j - 1) + min(1.0, max(0.0, a_in))     # 新的一則滑下來時，舊的往下推
            if slot > 2.6:
                continue
            y = top + slot * step
            al_ = max(0.0, min(1.0, 1.0 - 0.18 * slot - max(0.0, slot - 2.0)))
        line = ps[j % len(ps)]
        card = _notif_card(cw, chh, line, j, Sx)
        if al_ < 1:
            card = _fade(card, al_)
        _ac(scr, card, int((sw_ - cw) / 2), int(y))
    # 下面的手電筒、相機、橫條
    d = ImageDraw.Draw(scr, "RGBA")
    br = Sx * 0.075
    for cx_ in (sw_ * 0.16, sw_ * 0.84):
        d.ellipse([cx_ - br, sh_ * 0.91 - br, cx_ + br, sh_ * 0.91 + br], fill=(40, 40, 44, 150))
    d.rounded_rectangle([sw_ * 0.16 - br * 0.25, sh_ * 0.91 - br * 0.45, sw_ * 0.16 + br * 0.25, sh_ * 0.91 + br * 0.45],
                        radius=br * 0.1, fill=(255, 255, 255, 230))
    d.rounded_rectangle([sw_ * 0.84 - br * 0.45, sh_ * 0.91 - br * 0.3, sw_ * 0.84 + br * 0.45, sh_ * 0.91 + br * 0.33],
                        radius=br * 0.1, fill=(255, 255, 255, 230))
    d.ellipse([sw_ * 0.84 - br * 0.18, sh_ * 0.91 - br * 0.16, sw_ * 0.84 + br * 0.18, sh_ * 0.91 + br * 0.2],
              fill=(40, 40, 44, 255))
    d.rounded_rectangle([sw_ * 0.33, sh_ * 0.975, sw_ * 0.67, sh_ * 0.975 + max(3, Sx * 0.012)], radius=4,
                        fill=(255, 255, 255, 235))
    if not land:
        return _np(scr)
    body = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    db = ImageDraw.Draw(body)
    db.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=pw // 7, fill=(18, 18, 20, 255))
    m = Image.new("L", (sw_, sh_), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, sw_ - 1, sh_ - 1], radius=pw // 9, fill=255)
    body.paste(scr, (bez, bez), m)
    db.rounded_rectangle([pw * 0.38, bez + ph * 0.012, pw * 0.62, bez + ph * 0.035], radius=ph // 60, fill=(0, 0, 0, 255))
    sx, sy = int(W * 0.34 - pw / 2), (H - ph) // 2
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([sx + 10, sy + 18, sx + pw + 10, sy + ph + 18], radius=pw // 7, fill=(0, 0, 0, 140))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(H * 0.02)))
    im.alpha_composite(body, (sx, sy))
    # 橫式：右邊把這則通知寫成大字（名字小、內容大）
    if lt >= t0:
        line = ps[i % len(ps)]
        who, msg = (line.split("：", 1) if "：" in line else ("", line))
        ta = min(1.0, (lt - t0) / 0.4)
        rx = W * 0.75
        aw = W * 0.4
        fs = min(_fit(msg, _k(msg), aw, H * 0.16), int(H * 0.11))
        if who:
            _text(im, (rx, H * 0.4), who, int(fs * 0.55), (200, 230, 255), _k(who), alpha=int(255 * ta))
        _text(im, (rx, H * 0.52 + (1 - ta) * H * 0.03), msg, fs, (255, 255, 255), _k(msg),
              stroke=max(1, int(fs * 0.05)), stroke_fill=(20, 30, 50), alpha=int(255 * ta))
    return _np(im)


# ================================================================ v3.17 飛機窗景
SCENES.update({
    "飛機窗景": (4, "出發去旅行|飛越雲端|下一站 是哪裡|{year} 旅行日記",
             "坐在飛機靠窗位：圓角機窗外是照片的風景，雲一層層飄過、機翼在下面；每換一張，遮光板拉下來再推上去，"
             "旁邊大字寫這一站（旅行、出國、度假；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


def _plane_geo(W, H):
    """(窗中心 x, y, 窗寬, 窗高, 字中心 x, y, 字寬)。"""
    if W >= H:
        wh = H * 0.72
        return W * 0.33, H * 0.5, wh * 0.72, wh, W * 0.73, H * 0.5, W * 0.42
    ww = W * 0.62
    return W * 0.5, H * 0.4, ww, ww / 0.72, W * 0.5, H * 0.82, W * 0.86


@lru_cache(maxsize=4)
def _cabin(W, H):
    """機艙牆（淺灰塑膠、弧形陰影）＋窗框（兩層圓角），窗裡挖空（RGBA，窗內 alpha=0），快取。"""
    S = min(W, H)
    cx, cy, ww, wh, *_ = _plane_geo(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    shade = 1 - 0.18 * ((xx - cx) / W) ** 2 - 0.25 * ((yy - cy) / H) ** 2
    wall = np.array((214, 214, 218), np.float32) * shade[:, :, None]
    im = Image.fromarray(np.clip(wall, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    # 外框（凹進去的面板）
    fw, fh = ww * 1.42, wh * 1.28
    d.rounded_rectangle([cx - fw / 2, cy - fh / 2, cx + fw / 2, cy + fh / 2], radius=fw * 0.42, fill=(196, 196, 202, 255))
    d.rounded_rectangle([cx - fw / 2 + S * 0.006, cy - fh / 2 + S * 0.006, cx + fw / 2, cy + fh / 2], radius=fw * 0.42,
                        outline=(240, 240, 244, 255), width=max(1, int(S * 0.006)))
    d.rounded_rectangle([cx - ww / 2 - S * 0.02, cy - wh / 2 - S * 0.02, cx + ww / 2 + S * 0.02, cy + wh / 2 + S * 0.02],
                        radius=ww * 0.46, fill=(150, 152, 160, 255))
    m = Image.new("L", (W, H), 255)
    ImageDraw.Draw(m).rounded_rectangle([cx - ww / 2, cy - wh / 2, cx + ww / 2, cy + wh / 2], radius=ww * 0.45, fill=0)
    a = np.minimum(np.asarray(im.split()[3]), np.asarray(m))
    im.putalpha(Image.fromarray(a))
    return im


@lru_cache(maxsize=8)
def _cloud_layer(w, h, seed):
    """一層雲（白、軟邊），寬度是畫面兩倍方便捲動，RGBA。"""
    rnd = random.Random(seed)
    W2 = w * 2
    im = Image.new("RGBA", (W2, h), (255, 255, 255, 0))
    m = Image.new("L", (W2, h), 0)
    d = ImageDraw.Draw(m)
    for _ in range(9):
        cx_, cy_ = rnd.random() * W2, h * (0.55 + rnd.random() * 0.45)
        for _ in range(6):
            r = h * (0.12 + rnd.random() * 0.2)
            ox_, oy_ = (rnd.random() - 0.5) * r * 3, (rnd.random() - 0.5) * r * 0.8
            d.ellipse([cx_ + ox_ - r * 1.3, cy_ + oy_ - r, cx_ + ox_ + r * 1.3, cy_ + oy_ + r], fill=210)
    m = m.filter(ImageFilter.GaussianBlur(h * 0.04))
    im.putalpha(m)
    return im


@_sc("飛機窗景")
def _plane_window(x: Ctx):
    """機窗外照片＋雲飄過＋機翼；換張遮光板拉下再推上；旁邊大字。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["飛機窗景"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    cx, cy, ww, wh, tx, ty, tw = _plane_geo(W, H)
    vw, vh = int(ww * 1.3), int(wh * 1.1)
    im = Image.new("RGBA", (W, H), (120, 160, 210, 255))
    # 窗外：照片（慢慢往左飄，像飛機在前進）
    z = 1.12
    big = x.img(i, int(vw * z), int(vh * z))
    off = int((big.shape[1] - vw) * (0.15 + 0.7 * q))
    oy = (big.shape[0] - vh) // 2
    view = Image.fromarray(np.ascontiguousarray(big[oy:oy + vh, off:off + vw])).convert("RGBA")
    # 雲（兩層，不同速度）
    for k, (sp, hh, al) in enumerate(((0.06, 0.3, 0.6), (0.12, 0.22, 0.8))):
        cl = _cloud_layer(vw, int(vh * hh), 21 + k * 7)
        sx = int((x.lt * sp * vw) % vw)
        layer = cl.crop((sx, 0, sx + vw, cl.height))
        view.alpha_composite(_fade(layer, al), (0, vh - cl.height + int(vh * 0.06 * k)))
    # 機翼（右下斜出去）
    vd = ImageDraw.Draw(view, "RGBA")
    vd.polygon([(vw * 0.25, vh), (vw * 1.05, vh * 0.62), (vw * 1.05, vh * 0.7), (vw * 0.5, vh)], fill=(200, 204, 214, 255))
    vd.polygon([(vw * 0.25, vh), (vw * 1.05, vh * 0.62), (vw * 1.05, vh * 0.635), (vw * 0.3, vh)], fill=(236, 238, 244, 255))
    im.alpha_composite(view, (int(cx - vw / 2), int(cy - vh / 2)))
    # 遮光板：開頭推上去，最後拉下來（最後一張不拉）
    t_o = min(0.6, seg * 0.2)
    cover = 0.0
    if lt < t_o:
        cover = 1 - _e(lt / t_o) if (i > 0 or x.lt < t_o) else 0.0
    elif i < n - 1 and seg - lt < t_o * 0.7:
        cover = _e((t_o * 0.7 - (seg - lt)) / (t_o * 0.7))
    if cover > 0.01:
        d = ImageDraw.Draw(im, "RGBA")
        bot = cy - wh / 2 + wh * cover
        d.rectangle([cx - ww / 2, cy - wh / 2, cx + ww / 2, bot], fill=(232, 232, 236, 255))
        d.rectangle([cx - ww / 2, bot - S * 0.018, cx + ww / 2, bot], fill=(205, 205, 212, 255))
        d.rounded_rectangle([cx - ww * 0.12, bot - S * 0.03, cx + ww * 0.12, bot - S * 0.012], radius=S * 0.008,
                            fill=(170, 170, 178, 255))
    # 玻璃反光
    gl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(gl).polygon([(cx - ww * 0.3, cy - wh / 2), (cx - ww * 0.1, cy - wh / 2), (cx - ww * 0.5, cy + wh * 0.1),
                                (cx - ww * 0.5, cy - wh * 0.18)], fill=(255, 255, 255, 34))
    im.alpha_composite(gl)
    im.alpha_composite(_cabin(W, H))
    # 字
    line = ps[i % len(ps)]
    ta = max(0.0, min(1.0, (lt - t_o) / 0.4))
    if i < n - 1:
        ta *= max(0.0, min(1.0, (seg - lt) / 0.25))
    if ta > 0:
        fs = min(_fit(line, _k(line), tw, S * 0.14), int(S * 0.12))
        _text(im, (tx, ty), line, fs, (40, 60, 100), _k(line), shadow=False, alpha=int(255 * ta))
        d = ImageDraw.Draw(im, "RGBA")
        lw = max(2, int(S * 0.005))
        yl = ty + fs * 0.85
        d.line([(tx - tw * 0.3 * ta, yl), (tx + tw * 0.3 * ta, yl)], fill=(230, 150, 60, int(255 * ta)), width=lw)
        # 小飛機沿著線飛
        px_ = tx - tw * 0.3 + tw * 0.6 * min(1.0, ta)
        pr = S * 0.018
        d.polygon([(px_ + pr * 1.6, yl), (px_ - pr, yl - pr * 0.45), (px_ - pr * 0.6, yl), (px_ - pr, yl + pr * 0.45)],
                  fill=(230, 150, 60, int(255 * ta)))
    return _np(im)


# ================================================================ v3.17 瓶中信
SCENES.update({
    "瓶中信": (4, "寫給未來的你|海浪帶來的思念|願你一切都好|{year} 瓶中信",
            "黃昏的海：玻璃瓶在海浪上漂，軟木塞「啵」一聲打開，泛黃的信紙捲著飛出來、在中間攤開，"
            "上面是照片和手寫的一句話（思念、遠方的家人、紀念日；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


@lru_cache(maxsize=4)
def _dusk_sea(W, H):
    """黃昏天空（橘到紫）、太陽、海面（不透明 RGBA，快取）；海浪亮紋每格另外畫。"""
    S = min(W, H)
    hz = H * 0.5
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    sky = np.array((70, 50, 110), np.float32) * (1 - y * 2).clip(0, 1) + np.array((250, 150, 90), np.float32) * (y * 2).clip(0, 1)
    sea_k = ((y * H - hz) / (H - hz)).clip(0, 1)
    sea = np.array((90, 70, 110), np.float32) * (1 - sea_k) + np.array((20, 30, 60), np.float32) * sea_k
    img = np.where(y * H < hz, sky, sea)
    img = np.broadcast_to(img, (H, W, 3)).copy()
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    g = _gsp(S * 0.3, (255, 200, 120))
    _ac(im, _fade(g, 0.8), int(W * 0.5 - g.width / 2), int(hz - g.height / 2))
    # 太陽在海面上的倒影（一條直的光）
    refl = Image.new("L", (W, H), 0)
    ImageDraw.Draw(refl).polygon([(W * 0.5 - S * 0.05, hz), (W * 0.5 + S * 0.05, hz), (W * 0.5 + S * 0.16, H),
                                  (W * 0.5 - S * 0.16, H)], fill=90)
    refl = refl.filter(ImageFilter.GaussianBlur(S * 0.04))
    rl = Image.new("RGBA", (W, H), (255, 170, 110, 0))
    rl.putalpha(refl)
    im.alpha_composite(rl)
    d = _dr(im)
    r = S * 0.07
    d.pieslice([W * 0.5 - r, hz - r, W * 0.5 + r, hz + r], 180, 360, fill=(255, 226, 150, 255))
    return im


def _bottle_img(sz, open_):
    """玻璃瓶（橫躺），半透明綠、亮邊、軟木塞（open_ 時沒有塞子）。"""
    w, h = int(sz * 1.6), int(sz * 0.62)
    im = Image.new("RGBA", (w + 4, h + 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([2, 2, w * 0.78, h], radius=h * 0.45, fill=(120, 200, 170, 150), outline=(220, 255, 240, 220),
                        width=max(1, int(sz * 0.03)))
    d.rectangle([w * 0.74, h * 0.34, w * 0.94, h * 0.68], fill=(120, 200, 170, 150))
    d.line([(w * 0.1, h * 0.25), (w * 0.62, h * 0.25)], fill=(255, 255, 255, 170), width=max(1, int(sz * 0.04)))
    d.rounded_rectangle([w * 0.2, h * 0.38, w * 0.66, h * 0.72], radius=h * 0.12, fill=(236, 214, 170, 230))   # 裡面的信
    if not open_:
        d.rectangle([w * 0.92, h * 0.36, w, h * 0.66], fill=(170, 120, 70, 255))
    return im


@lru_cache(maxsize=8)
def _parchment(w, h):
    """泛黃信紙（邊緣焦黃、紙纖維），RGBA。"""
    w, h = max(8, int(w)), max(8, int(h))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    e = np.minimum(np.minimum(xx, w - 1 - xx) / (w * 0.12), np.minimum(yy, h - 1 - yy) / (h * 0.12)).clip(0, 1)
    rng = np.random.default_rng(w + h)
    nz = cv2.resize(rng.random((h // 8 + 2, w // 8 + 2)).astype(np.float32), (w, h))
    base = np.array((240, 224, 186), np.float32)
    burn = np.array((170, 120, 60), np.float32)
    k = (1 - e * (0.8 + 0.2 * nz))[:, :, None] ** 2
    img = base * (1 - k) + burn * k + (nz[:, :, None] - 0.5) * 12
    a = np.full((h, w), 255, np.float32)
    return Image.fromarray(np.dstack([np.clip(img, 0, 255), a]).astype(np.uint8), "RGBA")


@_sc("瓶中信")
def _message_bottle(x: Ctx):
    """瓶子在海浪上漂，塞子打開，信紙飛出來攤開（照片＋手寫字）。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["瓶中信"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _dusk_sea(W, H).copy()
    hz = H * 0.5
    d = _dr(im)
    # 海面亮紋（往左右流動）
    rnd = random.Random(7)
    for k in range(40):
        yy_ = hz + (H - hz) * (rnd.random() ** 1.6)
        L = S * (0.03 + rnd.random() * 0.08) * (0.5 + (yy_ - hz) / (H - hz))
        xx_ = (rnd.random() * W + x.lt * S * 0.03 * (1 if k % 2 else -1)) % W
        near = abs(xx_ - W / 2) < W * 0.25
        col = (255, 200, 140) if near else (170, 150, 190)
        d.line([(xx_ - L / 2, yy_), (xx_ + L / 2, yy_)], fill=col + (int(90 + 100 * rnd.random()),), width=max(1, int(S * 0.004)))
    # 瓶子（右下，跟著浪起伏）
    bsz = S * 0.22
    bx = W * (0.76 if land else 0.62)
    by = H * (0.8 if land else 0.86) + math.sin(x.lt * 1.8) * S * 0.015
    t_pop = min(0.45, seg * 0.15)
    opened = lt >= t_pop
    bottle = _bottle_img(bsz, opened).rotate(-12 + math.sin(x.lt * 1.8 + 0.6) * 8, expand=True, resample=Image.BILINEAR)
    _ac(im, bottle, int(bx - bottle.width / 2), int(by - bottle.height / 2))
    mouth = (bx + bsz * 0.75, by - bsz * 0.12)
    d = _dr(im)
    # 塞子彈飛
    if opened and lt - t_pop < 0.6:
        u = (lt - t_pop) / 0.6
        cxp, cyp = mouth[0] + u * S * 0.12, mouth[1] - S * 0.25 * math.sin(u * math.pi * 0.9)
        cr = bsz * 0.09
        d.rectangle([cxp - cr, cyp - cr * 0.8, cxp + cr, cyp + cr * 0.8], fill=(170, 120, 70, 255))
    # 信紙：從瓶口捲著飛到中間攤開
    if land:
        cw, chh, ccx, ccy = W * 0.44, H * 0.74, W * 0.42, H * 0.46
    else:
        cw, chh, ccx, ccy = W * 0.82, H * 0.56, W * 0.5, H * 0.4
    t_fly = min(0.7, seg * 0.25)
    if opened:
        u = min(1.0, (lt - t_pop) / t_fly)
        uo = _out(u)
        unroll = _e(max(0.0, (lt - t_pop - t_fly * 0.6) / 0.5))
        px_ = mouth[0] + (ccx - mouth[0]) * uo
        py_ = mouth[1] + (ccy - mouth[1]) * uo - math.sin(u * math.pi) * S * 0.08
        scl = 0.15 + 0.85 * uo
        paper = _parchment(cw, chh).copy()
        pd = ImageDraw.Draw(paper)
        mg = cw * 0.08
        pw_, ph_ = int(cw - mg * 2), int(chh * 0.62)
        pic = x.img(i, pw_, ph_).astype(np.float32)
        pic = pic * 0.88 + np.array((240, 224, 186), np.float32) * 0.12
        paper.alpha_composite(Image.fromarray(pic.astype(np.uint8)).convert("RGBA"), (int(mg), int(mg)))
        pd.rectangle([mg, mg, mg + pw_, mg + ph_], outline=(150, 110, 60, 255), width=max(1, int(S * 0.003)))
        line = ps[i % len(ps)]
        tu = max(0.0, min(1.0, (lt - t_pop - t_fly - 0.3) / max(0.5, min(seg * 0.35, 0.18 * len(line)))))
        shown = line[:int(round(len(line) * tu))]
        fs = min(_fit(line, _k(line, "hand"), cw * 0.84, chh * 0.2), int(S * 0.09))
        f = _font(_k(line, "hand"), fs)
        full_w = pd.textlength(line, font=f)
        if shown:
            pd.text((cw / 2 - full_w / 2, mg + ph_ + (chh - mg - ph_) / 2), shown, font=f, fill=(80, 46, 20, 255), anchor="lm")
        # 捲起來的樣子：只顯示中間一條，兩端是捲筒
        vis_h = max(4, int(chh * (0.08 + 0.92 * unroll)))
        top_ = int((chh - vis_h) / 2)
        card = paper.crop((0, top_, int(cw), top_ + vis_h))
        if unroll < 0.999:
            cd = ImageDraw.Draw(card)
            rr = max(2, int(chh * 0.04))
            for yy_ in (0, card.height - rr):
                cd.rounded_rectangle([0, yy_, card.width - 1, yy_ + rr], radius=rr // 2, fill=(200, 170, 120, 255))
        card = card.resize((max(2, int(card.width * scl)), max(2, int(card.height * scl))), Image.BILINEAR)
        # 換張前：信紙往上飄走變淡
        if i < n - 1 and seg - lt < 0.35:
            a_ = (seg - lt) / 0.35
            card = _fade(card, a_)
            py_ -= (1 - a_) * S * 0.1
        _drop(im, card, px_, py_, -2.0 + 4.0 * (1 - uo), 0.45)
    return _np(im)


# ================================================================ v3.18 萬花筒、馬賽克翻牌、海底泡泡
SCENES.update({
    "萬花筒": (4, "繽紛的每一天|轉出好心情|美好正在發生|{year} 精彩回憶",
            "整個畫面變成會轉的萬花筒（用照片自己的顏色鏡射出花樣），轉著轉著從中間一圈打開變回清楚的照片，"
            "下面浮出一句話；換張時再轉回萬花筒（派對、旅行、花、色彩繽紛；字：一張一句）"),
    "馬賽克翻牌": (4, "一片一片拼出回憶|每一塊都是你|拼成最美的畫面|{year} 我們的故事",
              "整個畫面切成很多小方塊，像翻牌一樣一塊一塊翻過來（從一個角落掃過去），翻完方塊的縫合起來變成完整的照片，"
              "下面一條字幕；換張時縫再打開翻下一張（家人、活動、旅行；字：一張一句）"),
    "海底泡泡": (4, "一起去海底探險|咕嚕咕嚕 好開心|和小魚一起游泳|{year} 海洋日記",
             "藍色海底：陽光從水面照下來、海草搖、小魚游過，照片包在大泡泡裡從下面浮上來、輕輕晃，"
             "下面泡泡字；換張時泡泡「啵」一聲破掉變小泡泡（孩子、水族館、海邊、游泳；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


@lru_cache(maxsize=4)
def _polar_grid(W, H):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dx, dy = xx - W / 2.0, yy - H / 2.0
    return np.sqrt(dx * dx + dy * dy), np.arctan2(dy, dx)


@_sc("萬花筒")
def _kaleido_scene(x: Ctx):
    """照片鏡射成 8 瓣萬花筒旋轉 → 中間一圈打開變回照片 → 字；換張前轉回萬花筒。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["萬花筒"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    pic = x.img(i, W, H)
    r, th = _polar_grid(W, H)
    nf = 8
    wedge = math.pi / nf * 2
    rot = x.lt * 0.7
    a = (th + rot) % wedge
    a = np.where(a > wedge / 2, wedge - a, a) + i * 0.7          # 鏡射到一瓣裡（每張取不同角度的花樣）
    z = 0.62 + 0.12 * math.sin(x.lt * 0.9)
    sx = (W / 2 + r * z * np.cos(a)).astype(np.float32)
    sy = (H / 2 + r * z * np.sin(a) * 0.9).astype(np.float32)
    kal = cv2.remap(pic, sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
    # 時間軸：0~40% 萬花筒、40~65% 從中間一圈打開、之後是照片；最後 15% 再收回萬花筒（最後一張不收）
    t_open0, t_open1 = seg * 0.38, seg * 0.62
    k_open = _e((lt - t_open0) / max(0.05, t_open1 - t_open0))
    if i < n - 1:
        k_open *= 1 - _e((lt - seg * 0.86) / max(0.05, seg * 0.14))
    R = math.hypot(W, H) / 2
    edge = S * 0.08
    m = np.clip((k_open * (R + edge) - r) / edge, 0, 1)[:, :, None]
    out = kal.astype(np.float32) * (1 - m) + pic.astype(np.float32) * m
    # 萬花筒時邊緣加一圈暗角（像從鏡筒裡看）
    vig = np.clip(r / (R * 0.98), 0, 1) ** 2.4
    out *= (1 - vig * 0.55 * (1 - m[:, :, 0]))[:, :, None]
    # 剛開始：從上一張的照片淡到新的萬花筒
    if i > 0 and lt < 0.3:
        prev = x.img(i - 1, W, H).astype(np.float32)
        u = _e(lt / 0.3)
        out = prev * (1 - u) + out * u
    im = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).convert("RGBA")
    # 萬花筒中間的閃光（剛要打開時最亮）
    gk = max(0.0, 1 - abs(lt - t_open0) / 0.4)
    if gk > 0:
        g = _gsp(S * 0.22, (255, 250, 230))
        _ac(im, _fade(g, gk * 0.9), int(W / 2 - g.width / 2), int(H / 2 - g.height / 2))
    # 字：照片打開後出現
    line = ps[i % len(ps)]
    ta = _e((lt - t_open1 + 0.1) / 0.45) * (1 - (_e((lt - seg * 0.86) / 0.2) if i < n - 1 else 0.0))
    if ta > 0.02 and line:
        fs = min(_fit(line, _k(line), W * 0.86, H * 0.11), int(S * 0.11))
        ty = H * (0.86 if W >= H else 0.78)
        _text(im, (W / 2, ty + (1 - ta) * S * 0.03), line, fs, kind=_k(line), stroke=max(2, fs // 12),
              stroke_fill=(60, 20, 90), alpha=int(255 * ta))
    return _np(im)


@lru_cache(maxsize=4)
def _mosaic_grid(W, H):
    """方塊格子：短邊約 7 格（正方形），回傳 (cols, rows, 格寬, 格高)。"""
    S = min(W, H)
    cell = S / 7.0
    cols, rows = max(2, int(round(W / cell))), max(2, int(round(H / cell)))
    return cols, rows, W / cols, H / rows


@_sc("馬賽克翻牌")
def _mosaic_flip(x: Ctx):
    """畫面切成方塊，一塊一塊翻牌換照片（斜斜掃過去），翻完縫合起來；換張時縫打開。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["馬賽克翻牌"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    cols, rows, cw, ch = _mosaic_grid(W, H)
    new = x.img(i, W, H)
    if i > 0:
        old = x.img(i - 1, W, H)
    else:                                                   # 第一張：從暗暗的模糊版翻成清楚的
        old = (cv2.blur(new, (max(3, S // 30),) * 2).astype(np.float32) * 0.35).astype(np.uint8)
    t_flip = min(seg * 0.55, 2.2)
    each = min(0.45, t_flip * 0.4)
    # 縫：翻牌時打開，翻完收起來
    gap_k = 1.0 - _e((lt - t_flip) / 0.4)
    if i == 0 and lt < 0.25:
        gap_k = 1.0
    gap = S * 0.012 * gap_k
    out = np.full((H, W, 3), (24, 22, 30), np.uint8) if gap_k > 0.01 else new.copy()
    if gap_k > 0.01:
        rnd = random.Random(zlib.crc32(f"{x.seed}|{i}".encode()))
        corner = rnd.randrange(4)
        for gy in range(rows):
            for gx in range(cols):
                fx_ = gx / max(1, cols - 1)
                fy_ = gy / max(1, rows - 1)
                if corner & 1:
                    fx_ = 1 - fx_
                if corner & 2:
                    fy_ = 1 - fy_
                d = (fx_ + fy_) / 2 * 0.85 + rnd.random() * 0.15
                p = (lt - d * (t_flip - each)) / each
                p = max(0.0, min(1.0, p))
                x0, y0 = int(round(gx * cw)), int(round(gy * ch))
                x1, y1 = int(round((gx + 1) * cw)), int(round((gy + 1) * ch))
                g2 = int(round(gap / 2))
                bx0, by0, bx1, by1 = x0 + g2, y0 + g2, x1 - g2, y1 - g2
                if bx1 - bx0 < 2 or by1 - by0 < 2:
                    continue
                src = new if p >= 0.5 else old
                wk = abs(math.cos(p * math.pi))
                tw = max(1, int((bx1 - bx0) * wk))
                if src is None or tw < 2:
                    continue
                tile = src[by0:by1, bx0:bx1]
                if tw != tile.shape[1]:
                    tile = cv2.resize(tile, (tw, tile.shape[0]), interpolation=cv2.INTER_AREA)
                    shade = 0.55 + 0.45 * wk
                    tile = (tile.astype(np.float32) * shade).astype(np.uint8)
                ox = bx0 + ((bx1 - bx0) - tw) // 2
                out[by0:by1, ox:ox + tw] = tile
    im = Image.fromarray(out).convert("RGBA")
    # 翻完一閃
    fk = max(0.0, 1 - abs(lt - t_flip - 0.2) / 0.25)
    if fk > 0:
        fl = Image.new("RGBA", (W, H), (255, 255, 255, int(70 * fk)))
        im.alpha_composite(fl)
    line = ps[i % len(ps)]
    ta = _e((lt - t_flip - 0.25) / 0.4)
    if i < n - 1:
        ta *= 1 - _e((lt - seg + 0.3) / 0.25)
    if ta > 0.02 and line:
        fs = min(_fit(line, _k(line), W * 0.8, H * 0.09), int(S * 0.09))
        bh = fs * 1.7
        by = H * (0.84 if W >= H else 0.8)
        bw = min(W * 0.92, ImageDraw.Draw(im).textlength(line, font=_font(_k(line), fs)) + fs * 1.6) * (0.4 + 0.6 * ta)
        _dr(im).rounded_rectangle([W / 2 - bw / 2, by - bh / 2, W / 2 + bw / 2, by + bh / 2], radius=bh * 0.2,
                                  fill=(20, 20, 30, int(170 * ta)))
        _dr(im).rectangle([W / 2 - bw / 2, by + bh / 2 - max(2, S * 0.006), W / 2 + bw / 2, by + bh / 2],
                          fill=(255, 196, 60, int(255 * ta)))
        _text(im, (W / 2, by), line, fs, kind=_k(line), alpha=int(255 * ta))
    return _np(im)


@lru_cache(maxsize=4)
def _sea_bg(W, H):
    """海底背景：上亮下深的藍、光柱、沙地、遠處岩石（不透明 RGBA，快取）。"""
    S = min(W, H)
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    top, bot = np.array((70, 190, 230), np.float32), np.array((8, 50, 110), np.float32)
    img = np.broadcast_to(top * (1 - y) + bot * y, (H, W, 3)).copy()
    im = Image.fromarray(img.astype(np.uint8)).convert("RGBA")
    rays = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(rays)
    rnd = random.Random(11)
    for k in range(7):
        cx = W * (0.05 + 0.9 * rnd.random())
        wd = S * (0.04 + 0.06 * rnd.random())
        d.polygon([(cx - wd, 0), (cx + wd, 0), (cx + wd * 3 + H * 0.25, H), (cx + wd + H * 0.25, H)], fill=int(40 + 40 * rnd.random()))
    rays = rays.filter(ImageFilter.GaussianBlur(S * 0.03))
    rl = Image.new("RGBA", (W, H), (220, 250, 255, 0))
    rl.putalpha(rays)
    im.alpha_composite(rl)
    d = _dr(im)
    # 遠處岩石
    for k in range(5):
        cx = W * (k / 4.0) + rnd.uniform(-S * 0.1, S * 0.1)
        rr = S * rnd.uniform(0.12, 0.22)
        d.ellipse([cx - rr * 1.4, H * 0.86 - rr * 0.7, cx + rr * 1.4, H * 0.86 + rr * 0.7], fill=(20, 70, 110, 255))
    # 沙地
    sand = H * 0.88
    d.rectangle([0, sand, W, H], fill=(214, 190, 140, 255))
    pts = [(0, sand)] + [(W * k / 12, sand - math.sin(k * 1.3) * S * 0.012) for k in range(13)] + [(W, sand + S * 0.02), (0, sand + S * 0.02)]
    d.polygon(pts, fill=(214, 190, 140, 255))
    for k in range(int(W * 0.15)):
        px, py = rnd.random() * W, sand + rnd.random() * (H - sand)
        d.point((px, py), fill=(180, 150, 100, 255))
    # 小貝殼、海星
    for k in range(3):
        cx, cy = W * rnd.uniform(0.1, 0.9), sand + (H - sand) * rnd.uniform(0.35, 0.75)
        rr = S * 0.018
        star = [(cx + math.cos(a_ * math.pi / 5 - math.pi / 2) * rr * (1 if a_ % 2 == 0 else 0.45),
                 cy + math.sin(a_ * math.pi / 5 - math.pi / 2) * rr * (1 if a_ % 2 == 0 else 0.45)) for a_ in range(10)]
        d.polygon(star, fill=(255, 130, 90, 255))
    return im


def _fish(d, cx, cy, L, col, face, phase):
    """一條小魚（橢圓身體＋擺動的尾巴＋眼睛）。face=1 往右、-1 往左。"""
    h = L * 0.5
    d.ellipse([cx - L / 2, cy - h / 2, cx + L / 2, cy + h / 2], fill=col)
    sw = math.sin(phase) * h * 0.25
    tx = cx - face * L * 0.45
    d.polygon([(tx, cy), (tx - face * L * 0.38, cy - h * 0.5 + sw), (tx - face * L * 0.38, cy + h * 0.5 + sw)], fill=col)
    lc = tuple(min(255, int(v * 1.25 + 30)) for v in col[:3]) + (col[3],)
    d.ellipse([cx - L * 0.15, cy - h * 0.38, cx + L * 0.15, cy + h * 0.38], fill=lc)
    ex = cx + face * L * 0.28
    er = max(1.0, L * 0.06)
    d.ellipse([ex - er, cy - h * 0.12 - er, ex + er, cy - h * 0.12 + er], fill=(20, 20, 30, col[3]))


@_sc("海底泡泡")
def _sea_bubble(x: Ctx):
    """海底：照片包在大泡泡裡浮上來、輕輕晃；換張時泡泡破掉變小泡泡。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["海底泡泡"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _sea_bg(W, H).copy()
    d = _dr(im)
    # 海草（左右兩叢，搖擺）
    sand = H * 0.88
    for base_x, cnt, col in ((W * 0.06, 4, (40, 150, 90, 255)), (W * 0.93, 4, (60, 170, 80, 255)), (W * 0.5, 2, (30, 130, 100, 255))):
        for k in range(cnt):
            bx = base_x + (k - cnt / 2) * S * 0.03
            hgt = S * (0.28 + 0.08 * ((k * 7) % 3))
            pts = []
            for j in range(9):
                v = j / 8
                pts.append((bx + math.sin(x.lt * 1.4 + k + v * 2.5) * S * 0.035 * v, sand - hgt * v))
            for j in range(len(pts) - 1):
                d.line([pts[j], pts[j + 1]], fill=col, width=max(2, int(S * 0.016 * (1 - j / 10))))
    # 後面的小魚（一群往左、一條往右）
    rnd = random.Random(5)
    fish_cols = [(255, 160, 40), (255, 220, 60), (240, 90, 120), (90, 200, 255), (255, 255, 255)]
    for k in range(6):
        face = 1 if k % 3 == 0 else -1
        sp = S * (0.06 + 0.05 * rnd.random())
        span = W + S * 0.4
        px = (rnd.random() * span + face * x.lt * sp) % span - S * 0.2
        py = H * (0.15 + 0.6 * rnd.random()) + math.sin(x.lt * 1.2 + k) * S * 0.015
        L = S * (0.08 + 0.05 * rnd.random())
        _fish(d, px, py, L, fish_cols[k % len(fish_cols)] + (230,), face, x.lt * 9 + k)
    # 小氣泡往上冒
    for k in range(26):
        rr = S * (0.004 + 0.01 * rnd.random())
        sp = S * (0.08 + 0.1 * rnd.random())
        bx_ = W * rnd.random() + math.sin(x.lt * 2 + k) * S * 0.01
        by_ = sand - ((x.lt * sp + rnd.random() * H) % (H * 1.05))
        d.ellipse([bx_ - rr, by_ - rr, bx_ + rr, by_ + rr], outline=(230, 250, 255, 200), width=max(1, int(rr * 0.3)))
    # 大泡泡（照片）
    R = S * (0.34 if land else 0.4)
    cx0 = W * 0.5
    cy_end = H * (0.43 if land else 0.42)
    rise = min(1.0, seg * 0.3)
    u = _out(lt / rise)
    cy = (H + R) * (1 - u) + cy_end * u + math.sin(x.lt * 1.6) * S * 0.012
    cx = cx0 + math.sin(x.lt * 1.1 + i) * S * 0.015
    pop0 = seg - 0.3
    popping = i < n - 1 and lt >= pop0
    if not popping:
        dia = int(R * 2)
        pic = x.img(i, dia, dia)
        bub = Image.fromarray(pic).convert("RGBA")
        mask = Image.new("L", (dia, dia), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, dia - 1, dia - 1], fill=255)
        bub.putalpha(mask)
        # 泡泡邊緣彩虹光、反光
        rim = Image.new("RGBA", (dia, dia), (0, 0, 0, 0))
        rd = ImageDraw.Draw(rim)
        wd = max(2, int(R * 0.06))
        for k_, c_ in enumerate(((180, 230, 255), (230, 200, 255), (200, 255, 230))):
            rd.arc([k_ * wd / 2, k_ * wd / 2, dia - 1 - k_ * wd / 2, dia - 1 - k_ * wd / 2], 200 + k_ * 40, 200 + k_ * 40 + 220,
                   fill=c_ + (170,), width=wd)
        rd.ellipse([0, 0, dia - 1, dia - 1], outline=(240, 255, 255, 230), width=max(2, int(R * 0.025)))
        rd.arc([dia * 0.1, dia * 0.1, dia * 0.9, dia * 0.9], 200, 245, fill=(255, 255, 255, 170), width=max(2, int(R * 0.05)))
        rd.ellipse([dia * 0.17, dia * 0.33, dia * 0.21, dia * 0.37], fill=(255, 255, 255, 140))
        bub.alpha_composite(rim)
        sq = 1 + math.sin(x.lt * 3.2) * 0.02
        if abs(sq - 1) > 0.002:
            bub = bub.resize((int(dia * sq), int(dia / sq)), Image.BILINEAR)
        _ac(im, bub, int(cx - bub.width / 2), int(cy - bub.height / 2))
    else:
        v = (lt - pop0) / 0.3
        d = _dr(im)
        rr2 = R * (1 + 0.25 * v)
        d.ellipse([cx - rr2, cy - rr2, cx + rr2, cy + rr2], outline=(240, 255, 255, int(220 * (1 - v))), width=max(2, int(R * 0.03)))
        rp = random.Random(i)
        for k in range(18):
            ang = rp.random() * math.tau
            dist = R * (0.5 + 0.9 * v) * (0.6 + 0.4 * rp.random())
            br = S * (0.01 + 0.02 * rp.random()) * (1 - v * 0.5)
            px, py = cx + math.cos(ang) * dist, cy + math.sin(ang) * dist
            d.ellipse([px - br, py - br, px + br, py + br], outline=(240, 255, 255, int(230 * (1 - v))), width=max(1, int(br * 0.3)))
    # 字（泡泡下面，圓體白字藍邊）
    line = ps[i % len(ps)]
    ta = _e((lt - rise * 0.8) / 0.4) * (0.0 if popping else 1.0)
    if ta > 0.02 and line:
        fs = min(_fit(line, _k(line, "round"), W * 0.84, H * 0.09), int(S * 0.095))
        ty = min(cy_end + R + fs * 0.95, H * 0.93)
        _text(im, (W / 2, ty), line, fs, kind=_k(line, "round"), stroke=max(2, fs // 9), stroke_fill=(20, 90, 170),
              alpha=int(255 * ta))
    return _np(im)


# ================================================================ v3.19 熱氣球、捷運站牌、寶寶誕生卡
SCENES.update({
    "熱氣球": (4, "乘著風去旅行|飛得更高 看得更遠|天空是我們的|{year} 旅行回憶",
            "清晨的天空、遠山和慢慢飄的雲，彩色熱氣球從下面升上來，籃子下面掛著照片輕輕晃，燃燒器偶爾噴火；"
            "換張時熱氣球往上飛走、下一顆升上來，旁邊大字（旅行、出遊、風景；字：一張一句）"),
    "捷運站牌": (4, "台北車站|淡水|動物園|{year} 下一站 幸福",
             "照片滿版慢慢推近，上面一條捷運路線圖（亮點走到這一站），下面滑出站名牌（站名大字、英文小字、路線色條）；"
             "換張時像列車進站往左滑（城市、旅行、一日遊；字：一張一個站名）"),
    "寶寶誕生卡": (4, "歡迎來到這個世界|第一次笑|第一次站起來|{year} 平安長大",
              "粉嫩的出生卡：上面草寫 Welcome Baby、圓角照片框、星星月亮雲朵小腳印裝飾，下面一句話和今天日期；"
              "換張時卡片翻一下（新生兒、滿月、週歲；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


@lru_cache(maxsize=4)
def _balloon_sky(W, H):
    """清晨天空（上藍下粉橘）、太陽光暈、遠山兩層（不透明 RGBA，快取）。"""
    S = min(W, H)
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    top, mid, bot = (np.array(c, np.float32) for c in ((96, 156, 222), (186, 196, 226), (252, 206, 170)))
    img = np.where(y < 0.55, top + (mid - top) * (y / 0.55), mid + (bot - mid) * ((y - 0.55) / 0.45))
    img = np.broadcast_to(img, (H, W, 3)).copy()
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    sx, sy = W * 0.78, H * 0.74
    g = np.exp(-((xx - sx) ** 2 + (yy - sy) ** 2) / (2 * (S * 0.22) ** 2))[..., None]
    img = img * (1 - g * 0.5) + np.array((255, 236, 200), np.float32) * g * 0.5
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    d = _dr(im)
    rnd = random.Random(19)
    for layer, (col, base, amp) in enumerate((((150, 150, 190, 255), 0.8, 0.09), ((104, 112, 158, 255), 0.88, 0.07))):
        pts = [(0, H)]
        k, xk = 0, 0.0
        ph = rnd.random() * 6
        while xk <= W + 10:
            yk = H * base - S * amp * (0.6 + 0.4 * math.sin(xk / S * 3.1 + ph) * math.sin(xk / S * 1.3 + ph * 2))
            pts.append((xk, yk))
            xk += max(4, W / 60)
        pts.append((W, H))
        d.polygon(pts, fill=col)
    return im


@lru_cache(maxsize=12)
def _balloon_img(R, pal):
    """熱氣球氣囊＋籃子（RGBA）。R = 氣囊半徑；pal = 配色編號。回傳 (圖, 籃子底部中心 y)。"""
    pals = [((235, 70, 70), (255, 205, 70)), ((70, 140, 235), (255, 255, 255)), ((250, 140, 40), (120, 70, 190)),
            ((60, 180, 130), (255, 230, 90)), ((240, 110, 170), (255, 245, 245))]
    c1, c2 = pals[pal % len(pals)]
    w, h = int(R * 2.1), int(R * 3.1)
    cx = w / 2
    # 氣囊形狀（上半圓＋往下收到開口）
    shape = Image.new("L", (w, h), 0)
    sd = ImageDraw.Draw(shape)
    top = R * 0.05
    sd.ellipse([cx - R, top, cx + R, top + R * 2], fill=255)
    mouth_y, mw = top + R * 2.3, R * 0.28
    pts = []
    for k in range(21):
        a = math.pi * k / 20
        pts.append((cx - math.cos(a) * R, top + R + math.sin(a) * R * 0.15))
    poly = [(cx - R, top + R), (cx - R * 0.78, top + R * 1.62), (cx - mw, mouth_y), (cx + mw, mouth_y),
            (cx + R * 0.78, top + R * 1.62), (cx + R, top + R)]
    sd.polygon(poly, fill=255)
    # 直條紋（依 x 角度分色），加左右暗、右上亮
    xs = (np.arange(w, dtype=np.float32) - cx) / R
    ang = np.arcsin(np.clip(xs, -0.999, 0.999))
    stripe = (np.floor((ang / math.pi + 0.5) * 8) % 2)[None, :, None]
    col = np.where(stripe > 0, np.array(c1, np.float32), np.array(c2, np.float32))
    shade = (0.62 + 0.38 * np.cos(ang * 0.95))[None, :, None]
    yv = (np.arange(h, dtype=np.float32)[:, None, None] - top) / (R * 2.3)
    shade = shade * (1.06 - 0.22 * np.clip(yv, 0, 1))
    body = np.clip(np.broadcast_to(col, (h, w, 3)) * shade, 0, 255).astype(np.uint8)
    im = Image.fromarray(body).convert("RGBA")
    im.putalpha(shape)
    d = ImageDraw.Draw(im)
    # 亮光
    hl = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(hl).ellipse([cx - R * 0.55, top + R * 0.25, cx - R * 0.15, top + R * 0.95], fill=(255, 255, 255, 70))
    hl = hl.filter(ImageFilter.GaussianBlur(R * 0.12))
    im.alpha_composite(hl)
    im.putalpha(Image.fromarray(np.minimum(np.asarray(im.getchannel("A")), np.asarray(shape))))
    d = ImageDraw.Draw(im)
    # 開口環、繩子、籃子
    d.ellipse([cx - mw, mouth_y - R * 0.04, cx + mw, mouth_y + R * 0.04], fill=(90, 60, 40, 255))
    bt, bw, bh = mouth_y + R * 0.38, R * 0.34, R * 0.26
    lw = max(1, int(R * 0.018))
    for sx in (-1, -0.35, 0.35, 1):
        d.line([(cx + sx * mw, mouth_y), (cx + sx * bw * 0.85, bt)], fill=(80, 60, 45, 255), width=lw)
    d.rounded_rectangle([cx - bw, bt, cx + bw, bt + bh], radius=R * 0.04, fill=(150, 100, 55, 255))
    for k in range(1, 4):
        yk = bt + bh * k / 4
        d.line([(cx - bw, yk), (cx + bw, yk)], fill=(115, 75, 40, 255), width=lw)
    for k in range(1, 6):
        xk = cx - bw + bw * 2 * k / 6
        d.line([(xk, bt), (xk, bt + bh)], fill=(125, 82, 45, 255), width=lw)
    d.rectangle([cx - bw * 1.05, bt - R * 0.03, cx + bw * 1.05, bt + R * 0.02], fill=(110, 70, 35, 255))
    return im, bt + bh, mouth_y


def _burner_flame(R, k):
    """燃燒器火焰（RGBA，小）。k = 0~1 大小。"""
    w, h = max(4, int(R * 0.3)), max(6, int(R * 0.55))
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    fh = h * (0.4 + 0.6 * k)
    d.ellipse([w * 0.1, h - fh, w * 0.9, h], fill=(255, 150, 40, 220))
    d.ellipse([w * 0.3, h - fh * 0.7, w * 0.7, h], fill=(255, 240, 150, 240))
    return im.filter(ImageFilter.GaussianBlur(max(1, R * 0.02)))


@_sc("熱氣球")
def _hot_air_balloon(x: Ctx):
    """照片掛在熱氣球籃子下面升上來、輕輕晃；換張時往上飛走、下一顆升上來。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["熱氣球"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _balloon_sky(W, H).copy()
    # 雲慢慢飄
    for k in range(4):
        cw = int(S * (0.32 + 0.1 * (k % 2)))
        span = W + cw
        cxk = (k * span / 4 + x.lt * S * (0.02 + 0.01 * k)) % span - cw
        _ac(im, _cloud_img(cw, 40 + k), int(cxk), int(H * (0.08 + 0.13 * k) - cw * 0.25))
    # 遠處小熱氣球
    for k in range(3):
        rr = max(4, int(S * (0.025 + 0.01 * k)))
        bimg, _, _ = _balloon_img(rr, k + 2)
        bx = W * (0.1 + 0.32 * k) + math.sin(x.lt * 0.3 + k) * S * 0.03
        by = H * (0.55 - 0.15 * k) - (x.lt * S * 0.01) % (H * 0.1)
        _ac(im, _fade(bimg, 0.75), int(bx - bimg.width / 2), int(by))
    # 主角：氣球＋照片
    R = int(S * (0.11 if land else 0.15))
    bimg, b_bot, mouth = _balloon_img(R, i)
    pw = int(S * (0.62 if land else 0.8))
    ph = int(pw * 0.75)
    cx = W * (0.36 if land else 0.5)
    rig_h = b_bot + S * 0.05 + ph + S * 0.02
    rest = (H - rig_h) / 2 if land else max(H * 0.04, (H * 0.82 - rig_h) / 2)
    rise_in = min(1.2, seg * 0.35)
    u_in = _out(lt / rise_in)
    y_top = rest + (H + S * 0.1 - rest) * (1 - u_in)
    leave = i < n - 1 and lt > seg - 0.55
    if leave:
        v = (lt - (seg - 0.55)) / 0.55
        y_top -= (rest + rig_h + S * 0.1) * v * v
    y_top += math.sin(x.lt * 1.3) * S * 0.01
    sway = math.sin(x.lt * 1.1 + i) * S * 0.012
    bx0 = int(cx + sway - bimg.width / 2)
    _ac(im, bimg, bx0, int(y_top))
    fl = (x.lt * 0.7 + i * 0.3) % 2.0
    if fl < 0.45:
        f = _burner_flame(R, math.sin(fl / 0.45 * math.pi))
        _ac(im, f, int(cx + sway - f.width / 2), int(y_top + mouth - f.height * 0.2))
    # 照片卡（兩條繩子掛在籃子下）
    card_y = y_top + b_bot + S * 0.05
    pcx = cx + sway * 1.6
    d = _dr(im)
    lw = max(1, int(S * 0.004))
    for sx in (-0.18, 0.18):
        d.line([(cx + sway + sx * R, y_top + b_bot), (pcx + sx * pw * 1.7, card_y + 2)], fill=(90, 70, 55, 255), width=lw)
    bd = max(3, int(S * 0.012))
    card = _card_img(x.img(i, pw, ph), bd, color=(255, 252, 245))
    ang = math.sin(x.lt * 1.1 + i) * 2.0
    _drop(im, card, pcx, card_y + card.height / 2, ang, shadow=0.35)
    # 字
    line = ps[i % len(ps)]
    ta = _e((lt - rise_in * 0.7) / 0.4) * (1 - _e((lt - (seg - 0.5)) / 0.3) if i < n - 1 else 1)
    if ta > 0.02 and line:
        kd = _k(line, "title")
        if land:
            fs = min(_fit(line, kd, W * 0.34, H * 0.12), int(S * 0.1))
            _text(im, (W * 0.78, H * 0.45), line, fs, kind=kd, stroke=max(2, fs // 12), stroke_fill=(70, 80, 140), alpha=int(255 * ta))
        else:
            fs = min(_fit(line, kd, W * 0.86, H * 0.07), int(S * 0.1))
            _text(im, (W / 2, H * 0.86), line, fs, kind=kd, stroke=max(2, fs // 12), stroke_fill=(70, 80, 140), alpha=int(255 * ta))
    return _np(im)


_MRT_COLS = [(0, 140, 210), (226, 52, 60), (0, 158, 96), (247, 180, 0), (140, 90, 170), (200, 120, 60)]
_MRT_EN = {"台北車站": "Taipei Main Station", "淡水": "Tamsui", "動物園": "Taipei Zoo", "西門": "Ximen",
           "台北101": "Taipei 101", "北投": "Beitou", "中正紀念堂": "Chiang Kai-Shek Memorial Hall", "板橋": "Banqiao",
           "高雄": "Kaohsiung", "台中": "Taichung", "美麗島": "Formosa Boulevard", "士林": "Shilin", "大安": "Daan"}


@_sc("捷運站牌")
def _mrt_sign(x: Ctx):
    """照片滿版推近、上面捷運路線圖亮點走到這一站、下面站名牌滑出來；換張時像列車進站往左滑。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    n = max(1, min(6, len(x.media)))
    ps = _parts(x.text, SCENES["捷運站牌"][1], n)
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    col = _MRT_COLS[x.seed % len(_MRT_COLS)]
    # 照片：慢慢推近；換張時往左滑（新的從右邊進來）
    z = 1.04 + 0.06 * q
    pic = x.img(i, int(W * z), int(H * z))
    ox, oy = int((pic.shape[1] - W) / 2), int((pic.shape[0] - H) / 2)
    frame = pic[oy:oy + H, ox:ox + W].copy()
    sl = min(0.45, seg * 0.2)
    if i > 0 and lt < sl:
        v = _e(lt / sl)
        prev = x.img(i - 1, W, H)
        dx = int(W * v)
        out_ = np.empty_like(frame)
        out_[:, :W - dx] = prev[:, dx:]
        out_[:, W - dx:] = frame[:, :dx]
        frame = out_
    im = Image.fromarray(frame).convert("RGBA")
    # 上面：路線圖條
    bh = int(S * 0.13)
    bar = Image.new("RGBA", (W, bh), (20, 24, 32, 200))
    im.alpha_composite(bar, (0, 0))
    d = _dr(im)
    x0, x1 = W * 0.08, W * 0.92
    ly = bh * 0.42
    lw = max(3, int(S * 0.012))
    d.line([(x0, ly), (x1, ly)], fill=col + (255,), width=lw)
    sx = [x0 + (x1 - x0) * k / max(1, n - 1) for k in range(n)] if n > 1 else [W / 2]
    r0 = S * 0.016
    fs_s = max(8, int(S * (0.03 if land else 0.028)))
    for k, xk in enumerate(sx):
        done = k <= i
        fill = (255, 255, 255, 255) if done else (110, 115, 125, 255)
        d.ellipse([xk - r0, ly - r0, xk + r0, ly + r0], fill=fill, outline=col + (255,), width=max(2, int(r0 * 0.4)))
        if land or n <= 4 or k == i:
            nm = ps[k % len(ps)]
            kd = _k(nm)
            lim = min((x1 - x0) / max(1, n - 1) * 0.9, W * 0.3) if n > 1 else W * 0.8
            fsk = min(fs_s, _fit(nm, kd, lim, fs_s * 1.3))
            tw = _font(kd, fsk).getlength(nm)
            tx = min(max(xk, tw / 2 + W * 0.02), W - tw / 2 - W * 0.02)
            _text(im, (tx, ly + r0 + fs_s * 0.9), nm, fsk, fill=(255, 255, 255) if k == i else (180, 185, 195),
                  kind=kd, shadow=False)
    # 目前站的亮點（呼吸）
    pulse = 0.5 + 0.5 * math.sin(x.lt * 5)
    rr = r0 * (1.6 + 0.6 * pulse)
    glow = Image.new("RGBA", (int(rr * 4), int(rr * 4)), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([rr, rr, rr * 3, rr * 3], fill=col + (int(120 + 100 * pulse),))
    glow = glow.filter(ImageFilter.GaussianBlur(max(1, rr * 0.4)))
    _ac(im, glow, int(sx[i] - rr * 2), int(ly - rr * 2))
    d = _dr(im)
    d.ellipse([sx[i] - r0, ly - r0, sx[i] + r0, ly + r0], fill=(255, 255, 255, 255), outline=col + (255,), width=max(2, int(r0 * 0.5)))
    # 下面：站名牌滑出來
    name = ps[i % len(ps)]
    en = _MRT_EN.get(name.replace(" ", ""), "")
    if not en and _latin(name):
        en, name = name, name
    sw = int(W * (0.62 if land else 0.88))
    sh = int(S * (0.2 if land else 0.24))
    a_in = _out((lt - sl * 0.6) / 0.45)
    a_out = 1 - _e((lt - (seg - 0.3)) / 0.3) if i < n - 1 else 1.0
    a = a_in * a_out
    if a > 0.02:
        k_n0 = _k(name, "title")
        need = sh * 0.22 + sh * 0.2 * 3.3 + max(_font(k_n0, int(sh * 0.36)).getlength(name),
                                                 _font("latin", int(sh * 0.15)).getlength(en) if en else 0) + sh * 0.35
        sw = int(min(sw, max(need, W * 0.36 if land else W * 0.6)))
        sign = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sign)
        rad = int(sh * 0.12)
        sd.rounded_rectangle([0, 0, sw - 1, sh - 1], radius=rad, fill=(250, 250, 248, 245))
        sd.rounded_rectangle([0, 0, int(sh * 0.22), sh - 1], radius=rad, fill=col + (255,))
        sd.rectangle([int(sh * 0.12), 0, int(sh * 0.22), sh - 1], fill=col + (255,))
        # 站號圓圈
        cr = sh * 0.2
        ccx, ccy = sh * 0.22 + cr * 1.6, sh / 2
        sd.ellipse([ccx - cr, ccy - cr, ccx + cr, ccy + cr], fill=(255, 255, 255, 255), outline=col + (255,), width=max(2, int(cr * 0.22)))
        num = f"{(x.seed % 5) + 1:d}{i + 1:02d}"
        tx0 = ccx + cr * 1.7
        fs_n = int(sh * 0.36)
        k_n = _k(name, "title")
        fs_n = min(fs_n, _fit(name, k_n, sw - tx0 - sh * 0.2, sh * 0.38))
        _text(sign, (tx0, sh * (0.4 if en else 0.5)), name, fs_n, fill=(25, 28, 35), kind=k_n, anchor="lm", shadow=False)
        _text(sign, (ccx, ccy), num, int(cr * 0.75), fill=col, kind="latin", shadow=False)
        if en:
            fs_e = min(int(sh * 0.15), _fit(en, "latin", sw - tx0 - sh * 0.2, sh * 0.16))
            _text(sign, (tx0, sh * 0.74), en, fs_e, fill=(110, 115, 125), kind="latin", anchor="lm", shadow=False)
        sign = _fade(sign, a) if a < 0.99 else sign
        sx0 = int((W - sw) / 2 - W * 0.15 * (1 - a_in))
        sy0 = int(H - sh - S * (0.07 if land else 0.12))
        sh_l = Image.new("RGBA", (sw + 40, sh + 40), (0, 0, 0, 0))
        ImageDraw.Draw(sh_l).rounded_rectangle([20, 26, sw + 20, sh + 26], radius=rad, fill=(0, 0, 0, int(90 * a)))
        sh_l = sh_l.filter(ImageFilter.GaussianBlur(8))
        _ac(im, sh_l, sx0 - 20, sy0 - 20)
        _ac(im, sign, sx0, sy0)
    return _np(im)


@lru_cache(maxsize=4)
def _baby_bg(W, H):
    """寶寶卡片背景：粉藍粉紅漸層、小星星、雲朵（不透明 RGBA，快取）。"""
    S = min(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    t = (xx / W * 0.6 + yy / H * 0.4)[..., None]
    a, b = np.array((206, 228, 250), np.float32), np.array((252, 214, 228), np.float32)
    img = a * (1 - t) + b * t
    im = Image.fromarray(img.astype(np.uint8)).convert("RGBA")
    d = _dr(im)
    rnd = random.Random(23)
    for k in range(int(30 * W * H / (S * S) / 1.6)):
        cx, cy = rnd.random() * W, rnd.random() * H
        r = S * (0.006 + 0.012 * rnd.random())
        pts = [(cx + math.cos(a_ * math.pi / 5 - math.pi / 2) * r * (1 if a_ % 2 == 0 else 0.45),
                cy + math.sin(a_ * math.pi / 5 - math.pi / 2) * r * (1 if a_ % 2 == 0 else 0.45)) for a_ in range(10)]
        d.polygon(pts, fill=(255, 255, 255, int(150 + 90 * rnd.random())))
    return im


@lru_cache(maxsize=6)
def _baby_card(cw, ch):
    """白色出生卡（圓角、虛線縫邊、月亮、腳印）RGBA。"""
    im = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = int(min(cw, ch) * 0.06)
    d.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=r, fill=(255, 253, 250, 255))
    m = min(cw, ch) * 0.035
    # 虛線縫邊
    dash = max(3, int(min(cw, ch) * 0.02))
    col = (240, 170, 190, 255)
    lw = max(1, int(min(cw, ch) * 0.006))
    for (xa, ya, xb, yb) in ((m, m, cw - m, m), (m, ch - m, cw - m, ch - m), (m, m, m, ch - m), (cw - m, m, cw - m, ch - m)):
        L = math.hypot(xb - xa, yb - ya)
        k = 0.0
        while k < L:
            e = min(L, k + dash)
            d.line([(xa + (xb - xa) * k / L, ya + (yb - ya) * k / L), (xa + (xb - xa) * e / L, ya + (yb - ya) * e / L)], fill=col, width=lw)
            k += dash * 2
    # 小腳印（右下）
    S = min(cw, ch)
    for j, (fx, fy, ang) in enumerate(((0.86, 0.9, -15), (0.93, 0.83, 15))):
        px, py = cw * fx, ch * fy
        fw = S * 0.028
        d.ellipse([px - fw * 0.6, py - fw, px + fw * 0.6, py + fw], fill=(250, 190, 205, 255))
        for t in range(5):
            tx = px - fw * 0.55 + fw * 0.28 * t
            ty = py - fw * 1.25 - (abs(t - 1.5)) * fw * -0.08
            tr = fw * (0.2 - 0.02 * t)
            d.ellipse([tx - tr, ty - tr, tx + tr, ty + tr], fill=(250, 190, 205, 255))
    # 月亮（左上）
    mx, my, mr = cw * 0.1, ch * 0.1, S * 0.04
    d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=(255, 214, 110, 255))
    d.ellipse([mx - mr * 0.45, my - mr * 1.1, mx + mr * 1.45, my + mr * 0.8], fill=(255, 253, 250, 255))
    return im


@_sc("寶寶誕生卡")
def _baby_card_scene(x: Ctx):
    """粉嫩出生卡：Welcome Baby、圓角照片、一句話、日期；換張時卡片翻一下。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["寶寶誕生卡"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _baby_bg(W, H).copy()
    # 飄的小雲
    for k in range(3):
        cw = int(S * 0.26)
        span = W + cw
        cxk = (k * span / 3 + x.lt * S * 0.025) % span - cw
        _ac(im, _cloud_img(cw, 60 + k), int(cxk), int(H * (0.06 + 0.3 * k)))
    if land:
        ch = int(H * 0.88)
        cw = int(min(W * 0.62, ch * 1.25))
    else:
        cw = int(W * 0.88)
        ch = int(min(H * 0.8, cw * 1.45))
    card = _baby_card(cw, ch).copy()
    # 標題
    tt = "Welcome Baby"
    fs_t = min(_fit(tt, "script", cw * 0.6, ch * 0.09), int(S * 0.11))
    _text(card, (cw / 2, ch * 0.105), tt, fs_t, fill=(236, 120, 150), kind="script", shadow=False)
    # 照片（圓角）
    if land:
        ph_h = int(ch * 0.52)
        ph_w = int(min(cw * 0.8, ph_h * 1.45))
    else:
        ph_w = int(cw * 0.8)
        ph_h = int(min(ch * 0.55, ph_w * 1.1))
    py0 = int(ch * 0.19)
    fr = max(3, int(S * 0.012))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle([(cw - ph_w) / 2 - fr, py0 - fr, (cw + ph_w) / 2 + fr, py0 + ph_h + fr], radius=int(ph_w * 0.08) + fr,
                        fill=(250, 200, 215, 255))
    zoom = 1.0 + 0.05 * q
    pic = x.img(i, int(ph_w * zoom), int(ph_h * zoom))
    oy, ox = (pic.shape[0] - ph_h) // 2, (pic.shape[1] - ph_w) // 2
    rp = _round_img(np.ascontiguousarray(pic[oy:oy + ph_h, ox:ox + ph_w]), ph_w * 0.08)
    card.alpha_composite(rp, ((cw - ph_w) // 2, py0))
    # 一句話＋日期
    line = ps[i % len(ps)]
    k_l = _k(line, "round")
    rem = ch * 0.94 - (py0 + ph_h + fr)
    fs_l = min(_fit(line, k_l, cw * 0.82, min(ch * 0.09, rem * 0.42)), int(S * 0.085))
    ly = py0 + ph_h + fr + rem * 0.36
    _text(card, (cw / 2, ly), line, fs_l, fill=(90, 120, 170), kind=k_l, shadow=False)
    import datetime
    dt = datetime.date.today()
    ds = f"{dt.year} . {dt.month:02d} . {dt.day:02d}"
    _text(card, (cw / 2, py0 + ph_h + fr + rem * 0.78), ds, int(min(fs_l * 0.55, rem * 0.2)), fill=(200, 150, 170), kind="latin", shadow=False)
    # 翻牌（換張時橫向壓扁再打開）＋進場彈一下
    fl = 0.32
    sxk = 1.0
    if i > 0 and lt < fl:
        sxk = abs(math.cos(math.pi * (0.5 + 0.5 * lt / fl)))
    if i < n - 1 and lt > seg - fl:
        sxk = abs(math.cos(math.pi * 0.5 * (lt - (seg - fl)) / fl))
    sc = 1.0
    if i == 0:
        sc = 0.6 + 0.4 * _back(lt / 0.6)
    cxp, cyp = W / 2, H / 2 + math.sin(x.lt * 1.5) * S * 0.006
    wk, hk = max(2, int(cw * sxk * sc)), max(2, int(ch * sc))
    if (wk, hk) != (cw, ch):
        card = card.resize((wk, hk), Image.BILINEAR)
    _drop(im, card, cxp, cyp, 0.0, shadow=0.3)
    return _np(im)


# ================================================================ v3.20 公路看板、老爺鐘、回憶收據
SCENES.update({
    "公路看板": (4, "出發吧|一路向前|風景都在路上|{year} 公路旅行",
             "黃昏公路一直往前開，路邊的大看板從遠處越來越近，看板上是照片和一句話；開過去以後下一塊看板再出現"
             "（自駕、旅行、出遊；字：一張一句）"),
    "老爺鐘": (4, "那一年|時間走得好快|每一刻都珍貴|{year} 現在",
            "木頭牆上的老爺鐘，鐘面就是照片，下面鐘擺左右擺；換張時指針快轉好幾圈、照片跟著換，旁邊銅牌寫一句話"
            "（成長、今昔、回憶、家人；字：一張一句）"),
    "回憶收據": (4, "一起吃的早餐|說不完的話|陪伴|{year} 謝謝你",
             "收據機「嘰嘰嘰」印出一張收據：店名、照片、品項（你的一句話）、合計「無價」、日期和條碼；"
             "印好撕下來飛走，再印下一張（生活、情侶、家人、朋友；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 公路看板
def _road_geo(W, H):
    land = W >= H
    if land:
        return dict(yh=H * 0.5, vpx=W * 0.36, f=H * 0.5, bw=3.0, bh=1.7, bx=1.75, bot=0.85, dh=1.75)
    return dict(yh=H * 0.6, vpx=W * 0.5, f=H * 0.4, bw=2.25, bh=1.6, bx=0.0, bot=1.05, dh=1.7)


@lru_cache(maxsize=4)
def _road_bg(W, H):
    """黃昏天空、太陽、遠山、路兩邊的草地和柏油路（不透明 RGBA，快取）。"""
    g = _road_geo(W, H)
    yh, vpx, f = g["yh"], g["vpx"], g["f"]
    S = min(W, H)
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None] * (H / max(1.0, yh))
    top, mid, bot = (np.array(c, np.float32) for c in ((48, 62, 128), (196, 112, 132), (255, 178, 104)))
    sky = np.where(y < 0.6, top + (mid - top) * (y / 0.6), mid + (bot - mid) * np.clip((y - 0.6) / 0.4, 0, 1))
    img = np.broadcast_to(sky, (H, W, 3)).copy()
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dd = np.sqrt((xx - vpx) ** 2 + (yy - yh) ** 2) / S
    img += (np.exp(-(dd / 0.22) ** 2) * 70)[..., None] * np.array([1.0, 0.75, 0.4], np.float32)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    sr = S * 0.07
    d.ellipse([vpx - sr, yh - sr * 1.25, vpx + sr, yh + sr * 0.75], fill=(255, 226, 160, 255))
    # 遠山兩層
    rnd = random.Random(7)
    for layer, (col, amp) in enumerate((((150, 92, 128), 0.12), ((104, 66, 104), 0.07))):
        pts = [(0, yh)]
        xk = 0.0
        while xk < W + 40:
            pts.append((xk, yh - S * amp * (0.35 + 0.65 * rnd.random())))
            xk += S * (0.08 + 0.1 * rnd.random())
        pts += [(W, yh), (W, yh + 2), (0, yh + 2)]
        d.polygon(pts, fill=col + (255,))
    # 地面：草地漸層
    gy = np.linspace(0, 1, max(1, int(H - yh)), dtype=np.float32)[:, None, None]
    gnd = np.array((86, 82, 58), np.float32) + (np.array((52, 70, 40), np.float32) - np.array((86, 82, 58), np.float32)) * gy
    gnd = np.broadcast_to(gnd, (len(gy), W, 3))
    im.paste(Image.fromarray(gnd.astype(np.uint8)).convert("RGBA"), (0, int(yh)))
    d = ImageDraw.Draw(im)
    # 柏油路（梯形到消失點）
    xl, xr = vpx + (-1.0) * f, vpx + 1.0 * f
    d.polygon([(vpx - 1, yh), (vpx + 1, yh), (xr + (xr - vpx) * 0.6, H * 1.3), (xl - (vpx - xl) * 0.6, H * 1.3)], fill=(58, 56, 64, 255))
    # 路邊白線
    for s in (-1, 1):
        x1 = vpx + s * 0.95 * f * (H * 1.3 - yh) / f
        d.line([(vpx + s * 0.5, yh), (x1, H * 1.3)], fill=(230, 226, 214, 255), width=max(1, int(S * 0.006)))
    return im


def _proj(g, X, h, dz):
    """世界座標（左右 X、高度 h、距離 dz）→ 畫面座標。地面在相機下面 1 單位。"""
    dz = max(0.05, dz)
    return g["vpx"] + X * g["f"] / dz, g["yh"] + g["f"] * (1 - h) / dz


@lru_cache(maxsize=16)
def _bill_chrome(bw, bh, line, S):
    """看板的外框和下面黃色字條（不含照片；RGBA，快取）。"""
    im = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    fr = max(3, int(bw * 0.025))
    d.rectangle([0, 0, bw - 1, bh - 1], fill=(36, 36, 42, 255))
    sh = int(bh * 0.2)
    d.rectangle([fr, bh - fr - sh, bw - fr - 1, bh - fr - 1], fill=(250, 206, 64, 255))
    k_ = _k(line)
    fs = _fit(line, k_, bw * 0.86, sh * 0.72)
    _text(im, (bw / 2, bh - fr - sh / 2), line, fs, fill=(40, 34, 30), kind=k_, shadow=False)
    # 上面三盞小燈
    for k in range(3):
        lx = bw * (0.2 + 0.3 * k)
        d.rectangle([lx - fr, 0, lx + fr, fr * 1.2], fill=(70, 70, 80, 255))
    return im, fr, sh


@_sc("公路看板")
def _road_board(x: Ctx):
    """黃昏公路往前開，路邊看板從遠處越來越近（照片＋一句話），開過去換下一塊。"""
    W, H = x.W, x.H
    S = min(W, H)
    g = _road_geo(W, H)
    ps = _parts(x.text, SCENES["公路看板"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _road_bg(W, H).copy()
    d = ImageDraw.Draw(im)
    speed = 6.0
    # 中線虛線往前流
    period = 1.6
    off = (x.lt * speed) % period
    k = 0
    while True:
        z1 = 0.6 + k * period - off
        z2 = z1 + period * 0.45
        k += 1
        if z1 > 40:
            break
        if z2 < 0.6:
            continue
        a, b = max(0.6, z1), z2
        xa1, ya1 = _proj(g, -0.03, 0, a)
        xa2, _ = _proj(g, 0.03, 0, a)
        xb1, yb1 = _proj(g, -0.03, 0, b)
        xb2, _ = _proj(g, 0.03, 0, b)
        d.polygon([(xa1, ya1), (xa2, ya1), (xb2, yb1), (xb1, yb1)], fill=(250, 214, 96, 255))
    # 左邊電線桿往後退
    pp = 5.0
    off2 = (x.lt * speed) % pp
    for k in range(9):
        z = 1.0 + k * pp - off2
        if z <= 0.35:
            continue
        x0, y0 = _proj(g, -2.6, 0, z)
        _, y1 = _proj(g, -2.6, 2.9, z)
        wpx = max(1, int(g["f"] * 0.07 / z))
        d.rectangle([x0 - wpx / 2, y1, x0 + wpx / 2, y0], fill=(40, 30, 40, 255))
        d.rectangle([x0 - wpx * 3, y1 + wpx, x0 + wpx * 3, y1 + wpx * 1.8], fill=(40, 30, 40, 255))
    # 看板：遠 → 停在前面 → 開過去
    t_in, t_out = min(1.2, seg * 0.35), min(0.55, seg * 0.18)
    near = g["dh"]
    if lt < t_in:
        z = near + (14 - near) * (1 - _out(lt / t_in))
    elif lt > seg - t_out and i < n - 1:
        z = near - (near - 0.35) * _e((lt - (seg - t_out)) / t_out)
    else:
        z = near - 0.12 * (lt - t_in) / max(0.1, seg - t_in)
    bx, bw_w, bh_w, bot = g["bx"], g["bw"], g["bh"], g["bot"]
    xl, yt = _proj(g, bx - bw_w / 2, bot + bh_w, z)
    xr, yb = _proj(g, bx + bw_w / 2, bot, z)
    bwp, bhp = int(xr - xl), int(yb - yt)
    if bwp > 8 and bhp > 8 and xl < W and xr > 0:
        # 兩根柱子
        for sx_ in (-0.3, 0.3):
            px, py0 = _proj(g, bx + sx_ * bw_w, 0, z)
            _, py1 = _proj(g, bx + sx_ * bw_w, bot, z)
            pw = max(2, int(g["f"] * 0.08 / z))
            d.rectangle([px - pw / 2, py1, px + pw / 2, py0], fill=(54, 50, 58, 255))
        line = ps[i % len(ps)]
        ref = 640 if bwp > 640 else (320 if bwp > 320 else 160)
        chrome, fr, sh = _bill_chrome(ref, int(ref * bh_w / bw_w), line, S)
        ch = chrome.height
        pic = x.img(i, ref - fr * 2, ch - fr * 2 - sh - fr)
        board = chrome.copy()
        board.paste(Image.fromarray(pic), (fr, fr))
        # 夕陽打在看板上（暖色漸層）
        board = board.resize((bwp, bhp), Image.BILINEAR) if (bwp, bhp) != board.size else board
        _ac(im, board, int(xl), int(yt))
    # 車子在晃（整個畫面一點點上下）
    out = _np(im)
    bob = int(round(math.sin(x.lt * 9.0) * S * 0.002))
    if bob:
        out = np.roll(out, bob, axis=0)
    return out


# -------- 老爺鐘
@lru_cache(maxsize=4)
def _clock_wall(W, H):
    """暖色木頭牆（直條木板＋暗角，不透明 RGBA，快取）。"""
    rnd = np.random.default_rng(11)
    pw = max(8, int(min(W, H) * 0.12))
    cols = np.zeros((W, 3), np.float32)
    for x0 in range(0, W, pw):
        base = np.array((118, 74, 44), np.float32) * (0.85 + 0.25 * rnd.random())
        cols[x0:x0 + pw] = base
        cols[x0:x0 + 2] *= 0.55
    grain = (np.sin(np.linspace(0, 60, H, dtype=np.float32))[:, None] * 6 + rnd.normal(0, 5, (H, W)).astype(np.float32))
    img = cols[None, :, :] + grain[..., None]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dd = np.sqrt(((xx - W / 2) / W) ** 2 + ((yy - H * 0.4) / H) ** 2)
    img *= np.clip(1.15 - dd * 1.2, 0.35, 1.1)[..., None]
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")


@lru_cache(maxsize=6)
def _clock_ring(R):
    """鐘的外框：深色木頭圓框、金色圈、米白色刻度圈與羅馬數字（中間挖空放照片；RGBA，快取）。"""
    s = R * 2 + 4
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = s / 2
    def circ(r, col):
        d.ellipse([c - r, c - r, c + r, c + r], fill=col)
    circ(R, (62, 34, 20, 255))
    circ(R * 0.93, (206, 160, 72, 255))
    circ(R * 0.9, (246, 236, 214, 255))
    romans = ["XII", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI"]
    for k in range(60):
        a = math.radians(k * 6 - 90)
        r1 = R * 0.875
        r0 = R * (0.83 if k % 5 == 0 else 0.855)
        w_ = max(1, int(R * (0.012 if k % 5 == 0 else 0.006)))
        d.line([(c + r0 * math.cos(a), c + r0 * math.sin(a)), (c + r1 * math.cos(a), c + r1 * math.sin(a))], fill=(60, 44, 30, 255), width=w_)
    fs = max(8, int(R * 0.075))
    for k, rn in enumerate(romans):
        a = math.radians(k * 30 - 90)
        rr = R * 0.775
        _text(im, (c + rr * math.cos(a), c + rr * math.sin(a)), rn, fs, fill=(60, 44, 30), kind="serif", shadow=False)
    # 挖空中間（照片）
    m = Image.new("L", (s, s), 0)
    ImageDraw.Draw(m).ellipse([c - R * 0.7, c - R * 0.7, c + R * 0.7, c + R * 0.7], fill=255)
    a = np.asarray(im.split()[3]).astype(np.int16) - np.asarray(m).astype(np.int16)
    im.putalpha(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)))
    d = ImageDraw.Draw(im)
    d.ellipse([c - R * 0.71, c - R * 0.71, c + R * 0.71, c + R * 0.71], outline=(206, 160, 72, 255), width=max(2, int(R * 0.02)))
    # 玻璃反光（左上一道弧）
    gl = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(gl).arc([c - R * 0.66, c - R * 0.66, c + R * 0.66, c + R * 0.66], 200, 250, fill=(255, 255, 255, 70), width=max(2, int(R * 0.05)))
    im.alpha_composite(gl.filter(ImageFilter.GaussianBlur(max(1, R * 0.015))))
    return im


def _hand(d, c, ang, ln, wd, col=(30, 22, 18), tail=0.18):
    a = math.radians(ang - 90)
    ca, sa = math.cos(a), math.sin(a)
    px, py = -sa, ca
    tip = (c[0] + ca * ln, c[1] + sa * ln)
    bk = (c[0] - ca * ln * tail, c[1] - sa * ln * tail)
    pts = [tip, (c[0] + px * wd, c[1] + py * wd), bk, (c[0] - px * wd, c[1] - py * wd)]
    d.polygon(pts, fill=col + (255,))


@_sc("老爺鐘")
def _grandfather_clock(x: Ctx):
    """木頭牆上的老爺鐘：鐘面是照片、鐘擺左右擺；換張時指針快轉、照片換；旁邊銅牌寫字。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["老爺鐘"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _clock_wall(W, H).copy()
    if land:
        R = int(H * 0.28)
        cx, cy = W * 0.32, H * 0.34
    else:
        R = int(W * 0.4)
        cx, cy = W * 0.5, H * 0.3
    # 鐘身（木頭箱，鐘擺窗）
    d = ImageDraw.Draw(im)
    bw_ = R * 1.25
    by0, by1 = cy + R * 0.55, cy + R * (2.15 if land else 2.05)
    d.rounded_rectangle([cx - bw_ / 2 - R * 0.06, by0, cx + bw_ / 2 + R * 0.06, by1 + R * 0.06], radius=R * 0.08, fill=(52, 28, 16, 255))
    d.rounded_rectangle([cx - bw_ / 2, by0, cx + bw_ / 2, by1], radius=R * 0.06, fill=(84, 46, 26, 255))
    win = [cx - bw_ * 0.32, cy + R * 1.02, cx + bw_ * 0.32, by1 - R * 0.12]
    d.rounded_rectangle(win, radius=R * 0.05, fill=(34, 20, 14, 255))
    # 鐘擺（左右擺，1 秒一次）
    sw = math.sin(x.lt * math.pi) * 16
    piv = (cx, win[1] + R * 0.02)
    ln = (win[3] - win[1]) * 0.78
    a = math.radians(sw)
    bob = (piv[0] + math.sin(a) * ln, piv[1] + math.cos(a) * ln)
    d.line([piv, bob], fill=(206, 160, 72, 255), width=max(2, int(R * 0.03)))
    br = R * 0.13
    d.ellipse([bob[0] - br, bob[1] - br, bob[0] + br, bob[1] + br], fill=(214, 168, 76, 255), outline=(150, 108, 40, 255), width=max(1, int(R * 0.015)))
    d.ellipse([bob[0] - br * 0.5, bob[1] - br * 0.6, bob[0] - br * 0.1, bob[1] - br * 0.2], fill=(250, 226, 160, 255))
    # 照片（圓）＋換張：指針快轉時交叉淡化＋一閃
    pr = int(R * 0.7)
    spin = min(1.1, seg * 0.35)
    pic = _circle_img(x.img(i, pr * 2, pr * 2))
    if i > 0 and lt < spin:
        old = _circle_img(x.img(i - 1, pr * 2, pr * 2))
        k = _e(lt / spin)
        pic = Image.blend(old, pic, k)
    _ac(im, pic, int(cx - pr), int(cy - pr))
    ring = _clock_ring(R)
    _ac(im, ring, int(cx - ring.width / 2), int(cy - ring.height / 2))
    # 指針：平常照著時間走（秒針一秒一跳），換張時快轉 3 圈
    base_m = 10 * 6 + x.lt * 0.6
    if lt < spin and i > 0:
        base_m += 1080 * _e(lt / spin)
    base_m += 1080 * i
    mang = base_m
    hang = base_m / 12 + 300
    d = ImageDraw.Draw(im)
    c = (cx, cy)
    _hand(d, c, hang, R * 0.42, R * 0.035, (36, 26, 20))
    _hand(d, c, mang, R * 0.62, R * 0.025, (36, 26, 20))
    sang = int(x.lt) * 6
    _hand(d, c, sang, R * 0.66, R * 0.008, (170, 40, 30), tail=0.25)
    d.ellipse([cx - R * 0.045, cy - R * 0.045, cx + R * 0.045, cy + R * 0.045], fill=(206, 160, 72, 255), outline=(36, 26, 20, 255))
    if i > 0 and lt < spin:
        fl = max(0.0, 1 - abs(lt - spin * 0.9) / (spin * 0.25))
        if fl > 0:
            glow = Image.new("RGBA", (pr * 2, pr * 2), (255, 245, 220, int(150 * fl)))
            m_ = Image.new("L", (pr * 2, pr * 2), 0)
            ImageDraw.Draw(m_).ellipse([0, 0, pr * 2 - 1, pr * 2 - 1], fill=int(150 * fl))
            glow.putalpha(m_)
            _ac(im, glow, int(cx - pr), int(cy - pr))
    # 銅牌＋字
    line = ps[i % len(ps)]
    if land:
        tw, th = W * 0.36, H * 0.2
        tx, ty = W * 0.75, H * 0.5
    else:
        tw, th = W * 0.86, H * 0.095
        tx, ty = W * 0.5, H * 0.87
    app = _out(min(1.0, max(0.0, (lt - (spin * 0.8 if i > 0 else 0.1)) / 0.45)))
    if app > 0:
        pl = Image.new("RGBA", (int(tw), int(th)), (0, 0, 0, 0))
        dp = ImageDraw.Draw(pl)
        g_ = np.linspace(0, 1, int(th), dtype=np.float32)[:, None]
        brass = (np.array((236, 196, 110), np.float32) * (1 - g_[..., None] * 0.35)
                 + np.sin(g_[..., None] * 9) * 10)
        brass = np.broadcast_to(brass, (int(th), int(tw), 3))
        bimg = Image.fromarray(np.clip(brass, 0, 255).astype(np.uint8)).convert("RGBA")
        mk = Image.new("L", pl.size, 0)
        ImageDraw.Draw(mk).rounded_rectangle([0, 0, pl.width - 1, pl.height - 1], radius=th * 0.18, fill=255)
        pl.paste(bimg, (0, 0), mk)
        dp.rounded_rectangle([th * 0.08, th * 0.08, pl.width - 1 - th * 0.08, pl.height - 1 - th * 0.08], radius=th * 0.12,
                             outline=(140, 96, 36, 255), width=max(1, int(th * 0.03)))
        for sxp in (th * 0.18, pl.width - th * 0.18):
            dp.ellipse([sxp - th * 0.04, th / 2 - th * 0.04, sxp + th * 0.04, th / 2 + th * 0.04], fill=(140, 96, 36, 255))
        k_ = _k(line, "serif")
        fs = min(_fit(line, k_, tw * 0.78, th * 0.55), int(S * 0.1))
        _text(pl, (tw / 2, th / 2), line, fs, fill=(70, 44, 18), kind=k_, shadow=False)
        _drop(im, _fade(pl, app) if app < 1 else pl, tx, ty + (1 - app) * S * 0.04, 0.0, shadow=0.35)
    return _np(im)


# -------- 回憶收據
@lru_cache(maxsize=12)
def _receipt_img(rw, rh, line, total, shop, date_s):
    """一張收據（RGBA，上下鋸齒邊，中間留照片的位置）；回傳 (圖, 照片框 (x, y, w, h))。"""
    im = Image.new("RGBA", (rw, rh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    zz = max(4, int(rw * 0.03))
    pts = [(0, zz)]
    for k in range(0, rw + zz, zz):
        pts.append((k, 0 if (k // zz) % 2 else zz))
    pts.append((rw, zz))
    bot = []
    for k in range(rw, -zz, -zz):
        bot.append((k, rh if (k // zz) % 2 else rh - zz))
    d.polygon(pts + [(rw, rh - zz)] + bot + [(0, rh - zz)], fill=(252, 250, 244, 255))
    ink = (52, 50, 58)
    y = zz + rh * 0.025
    fs_h = _fit(shop, "title", rw * 0.8, rh * 0.05)
    _text(im, (rw / 2, y + fs_h * 0.6), shop, fs_h, fill=ink, kind="title", shadow=False)
    y += fs_h * 1.25
    sub = "MEMORY STORE  No.0001"
    _text(im, (rw / 2, y + rh * 0.012), sub, int(fs_h * 0.42), fill=(120, 118, 126), kind="latin", shadow=False)
    y += rh * 0.035

    def dash(yy):
        for k in range(int(rw * 0.06), int(rw * 0.94), max(4, int(rw * 0.03))):
            d.line([(k, yy), (k + rw * 0.015, yy)], fill=(150, 148, 156, 255), width=max(1, int(rh * 0.002)))
    dash(y)
    y += rh * 0.02
    pw = int(rw * 0.86)
    ph = int(min(rh * 0.46, pw * 0.85))
    box = (int((rw - pw) / 2), int(y), pw, ph)
    y += ph + rh * 0.025
    dash(y)
    y += rh * 0.018
    fs = max(8, int(rh * 0.032))
    k_ = _k(line, "title")
    fs_l = min(fs, _fit(line, k_, rw * 0.5, fs * 1.2))
    d.text((rw * 0.07, y + fs * 0.6), line, font=_font(k_, fs_l), fill=ink + (255,), anchor="lm")
    d.text((rw * 0.93, y + fs * 0.6), "x1   $ 0", font=_font("latin", fs), fill=ink + (255,), anchor="rm")
    y += fs * 1.5
    d.text((rw * 0.07, y + fs * 0.6), "笑容", font=_font("title", int(fs * 0.85)), fill=(110, 108, 116, 255), anchor="lm")
    d.text((rw * 0.93, y + fs * 0.6), "FREE", font=_font("latin", int(fs * 0.85)), fill=(110, 108, 116, 255), anchor="rm")
    y += fs * 1.5
    dash(y)
    y += rh * 0.012
    fs_t = int(fs * 1.25)
    d.text((rw * 0.07, y + fs_t * 0.65), "合計", font=_font("title", fs_t), fill=ink + (255,), anchor="lm")
    d.text((rw * 0.93, y + fs_t * 0.65), total, font=_font("title", fs_t), fill=(200, 60, 70, 255), anchor="rm")
    y += fs_t * 1.6
    d.text((rw / 2, y + fs * 0.5), date_s, font=_font("latin", int(fs * 0.85)), fill=(110, 108, 116, 255), anchor="mm")
    y += fs * 1.3
    d.text((rw / 2, y + fs * 0.5), "謝謝光臨  歡迎再來", font=_font("title", int(fs * 0.85)), fill=ink + (255,), anchor="mm")
    y += fs * 1.4
    # 條碼
    rnd = random.Random(len(line) * 7 + 3)
    bx = rw * 0.18
    bh_ = min(rh * 0.06, rh - zz - y - rh * 0.02)
    while bx < rw * 0.82 and bh_ > 4:
        wd = rnd.choice((1, 1, 2, 3)) * max(1, rw // 260)
        x0_ = int(round(bx))
        d.rectangle([x0_, int(y), x0_ + max(0, wd - 1), int(y + bh_)], fill=ink + (255,))
        bx += wd + rnd.choice((1, 2, 2, 3)) * max(1, rw // 260)
    return im, box


@lru_cache(maxsize=4)
def _counter_bg(W, H):
    """淡色木頭桌面＋柔光（不透明 RGBA，快取）。"""
    rnd = np.random.default_rng(5)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    S = min(W, H)
    base = np.array((214, 190, 160), np.float32)
    grain = np.sin(yy / S * 40 + np.sin(xx / S * 3) * 2) * 6 + rnd.normal(0, 3, (H, W)).astype(np.float32)
    img = base + grain[..., None]
    dd = np.sqrt(((xx - W * 0.45) / W) ** 2 + ((yy - H * 0.35) / H) ** 2)
    img *= np.clip(1.12 - dd * 0.7, 0.6, 1.1)[..., None]
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")


@_sc("回憶收據")
def _memory_receipt(x: Ctx):
    """收據機從下面印出收據（店名、照片、品項＝一句話、合計無價、日期條碼），印好撕下飛走再印下一張。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["回憶收據"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _counter_bg(W, H).copy()
    if land:
        rh = int(H * 0.86)
        rw = int(rh * 0.56)
        cx = W * 0.36
    else:
        rw = int(W * 0.72)
        rh = int(min(H * 0.8, rw * 1.85))
        cx = W * 0.5
    slot_y = H * (0.95 if land else 0.92)
    line = ps[i % len(ps)]
    import datetime
    dt = datetime.date.today()
    rec, box = _receipt_img(rw, rh, line, "無價", "♥ 回憶商店 ♥", f"{dt.year}/{dt.month:02d}/{dt.day:02d}  12:{(i * 7 + 21) % 60:02d}")
    rec = rec.copy()
    bx_, by_, bw_, bh_ = box
    pic = x.img(i, bw_, bh_).astype(np.float32)
    gray = pic.mean(axis=2, keepdims=True)
    pic = pic * 0.75 + gray * 0.25
    pic = pic * np.array((1.02, 0.99, 0.93), np.float32) + 6
    rec.paste(Image.fromarray(np.clip(pic, 0, 255).astype(np.uint8)), (bx_, by_))
    # 印出來（往上長）→ 停 → 撕下飛走
    t_pr = min(1.5, seg * 0.45)
    t_out = min(0.5, seg * 0.16)
    shown = _e(lt / t_pr) if lt < t_pr else 1.0
    top = slot_y - rh * shown
    ang, alpha, dx = 0.0, 1.0, 0.0
    if lt > seg - t_out and i < n - 1:
        k = _e((lt - (seg - t_out)) / t_out)
        top -= k * H * 0.9
        ang = 18 * k
        dx = k * S * 0.25
    vis = int(min(rh, slot_y - top))
    if vis > 2:
        part = rec.crop((0, 0, rw, vis)) if vis < rh else rec
        if ang == 0:
            # 陰影
            sh = Image.new("RGBA", (part.width, part.height), (0, 0, 0, 60))
            sh.putalpha(part.split()[3].point(lambda v: v * 60 // 255))
            _ac(im, sh.filter(ImageFilter.GaussianBlur(max(1, S * 0.01))), int(cx - rw / 2 + S * 0.012), int(top + S * 0.016))
            _ac(im, part, int(cx - rw / 2), int(top))
        else:
            _drop(im, part, cx + dx, top + part.height / 2, ang, shadow=0.3)
    # 收據機（在最下面，蓋住出紙口）
    d = ImageDraw.Draw(im)
    pw_ = rw * 1.3
    d.rounded_rectangle([cx - pw_ / 2, slot_y - S * 0.015, cx + pw_ / 2, H + S * 0.2], radius=S * 0.03, fill=(58, 60, 68, 255))
    d.rounded_rectangle([cx - pw_ / 2 + S * 0.01, slot_y - S * 0.008, cx + pw_ / 2 - S * 0.01, slot_y + S * 0.006], radius=S * 0.004, fill=(20, 20, 24, 255))
    led_on = lt < t_pr and int(x.lt * 6) % 2 == 0
    lr = S * 0.008
    d.ellipse([cx + pw_ * 0.38 - lr, slot_y + S * 0.022 - lr, cx + pw_ * 0.38 + lr, slot_y + S * 0.022 + lr],
              fill=(90, 230, 120, 255) if led_on else (60, 120, 70, 255))
    # 旁邊大字（橫式）
    if land:
        app = _out(min(1.0, max(0.0, (lt - t_pr * 0.6) / 0.5)))
        if app > 0:
            k_ = _k(line, "hand")
            fs = min(_fit(line, k_, W * 0.36, H * 0.16), int(S * 0.13))
            _text(im, (W * 0.76, H * 0.46 + (1 - app) * S * 0.05), line, fs, fill=(70, 46, 30), kind=k_, shadow=False,
                  alpha=int(255 * app))
            yy_ = H * 0.46 + fs * 0.85
            d = ImageDraw.Draw(im)
            d.line([(W * 0.76 - W * 0.12 * app, yy_), (W * 0.76 + W * 0.12 * app, yy_)], fill=(200, 60, 70, int(255 * app)), width=max(2, int(S * 0.006)))
    return _np(im)


# ================================================================ v3.21 美術館展覽、默片字卡、電梯開門
SCENES.update({
    "美術館展覽": (4, "第一號作品 笑容|午後的光|我們|{year} 珍藏",
              "美術館白牆，照片裱在金色畫框裡、上面打著聚光燈，旁邊小卡寫作品名；換張像走到下一幅畫"
              "（家人、旅行、作品集、回憶展；字：一張一句）"),
    "默片字卡": (4, "很久很久以前|她笑了|那一天|{year} 劇終",
             "老式默片：先出一張黑底白框的字卡，再用圓形光圈打開照片，泛黃黑白、閃爍、刮痕、顆粒"
             "（懷舊、搞笑、爺爺奶奶、復古；字：一張一句）"),
    "電梯開門": (4, "一樓 出發|二樓 長大一點|三樓 越來越好|{year} 頂樓 一起往上",
             "大廳裡的不鏽鋼電梯，上面樓層燈一層一層往上跳、「叮」一聲門打開，裡面是照片，旁邊字牌一句話；"
             "門關上再到下一層（成長、步步高升、年度回顧；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 美術館展覽
def _gallery_geo(W, H):
    land = W >= H
    if land:
        fh = int(H * 0.6)
        fw = int(fh * 1.3)
        return dict(land=True, fw=fw, fh=fh, cx=W * 0.42, cy=H * 0.42, sp=W * 0.95, floor=H * 0.8)
    fw = int(W * 0.78)
    fh = int(fw * 1.2)
    return dict(land=False, fw=fw, fh=fh, cx=W * 0.5, cy=H * 0.4, sp=W * 1.1, floor=H * 0.82)


@lru_cache(maxsize=4)
def _gallery_wall(W, H):
    """暖白牆（上暗下亮）＋踢腳板（不透明 RGB numpy，快取）；地板另外畫（會跟著走）。"""
    g = _gallery_geo(W, H)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    wall = np.array((214, 208, 198), np.float32) * (0.7 + 0.24 * yy)
    img = np.broadcast_to(wall, (H, W, 3)).copy()
    fl = int(g["floor"])
    S = min(W, H)
    img[fl - int(S * 0.025):fl] = (236, 232, 224)
    return np.clip(img, 0, 255).astype(np.uint8)


@lru_cache(maxsize=4)
def _gallery_floor(W, H, ph):
    """木地板一條（寬 W*2，可以水平捲動；ph = 地板高）。"""
    rnd = np.random.default_rng(21)
    w2 = W * 2
    S = min(W, H)
    pw = max(8, int(S * 0.16))
    cols = np.zeros((w2, 3), np.float32)
    for x0 in range(0, w2, pw):
        cols[x0:x0 + pw] = np.array((150, 104, 66), np.float32) * (0.85 + 0.22 * rnd.random())
        cols[x0:x0 + max(1, pw // 40)] *= 0.6
    yy = np.linspace(0, 1, ph, dtype=np.float32)[:, None, None]
    img = cols[None] * (0.7 + 0.45 * yy)
    img += rnd.normal(0, 4, (ph, w2, 1)).astype(np.float32)
    # 牆的倒影（上緣亮一點）
    img[:max(1, ph // 6)] *= 1.12
    return np.clip(img, 0, 255).astype(np.uint8)


@lru_cache(maxsize=6)
def _gold_frame(fw, fh):
    """金色畫框＋白卡紙（RGBA，中間挖空）；回傳 (圖, 照片框 (x, y, w, h))。"""
    im = Image.new("RGBA", (fw, fh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    b = max(6, int(min(fw, fh) * 0.075))
    steps = [(0.0, (120, 84, 30)), (0.12, (196, 150, 64)), (0.3, (238, 204, 120)), (0.48, (176, 130, 50)),
             (0.62, (226, 188, 98)), (0.8, (150, 108, 40)), (0.92, (90, 62, 24))]
    for k, (f, col) in enumerate(steps):
        o = int(b * f)
        d.rectangle([o, o, fw - 1 - o, fh - 1 - o], fill=col + (255,))
    # 卡紙
    mat = int(min(fw, fh) * 0.07)
    d.rectangle([b, b, fw - 1 - b, fh - 1 - b], fill=(246, 243, 236, 255))
    # 卡紙斜邊（內圈淡灰線）
    px0, py0 = b + mat, b + mat
    pw, ph = fw - 2 * (b + mat), fh - 2 * (b + mat)
    d.rectangle([px0 - 3, py0 - 3, px0 + pw + 2, py0 + ph + 2], fill=(214, 208, 196, 255))
    d.rectangle([px0, py0, px0 + pw - 1, py0 + ph - 1], fill=(0, 0, 0, 0))
    # 四角小雕花（金色圓點）
    r = b * 0.28
    for (cx, cy) in ((b * 0.5, b * 0.5), (fw - b * 0.5, b * 0.5), (b * 0.5, fh - b * 0.5), (fw - b * 0.5, fh - b * 0.5)):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(250, 222, 140, 255), outline=(120, 84, 30, 255))
    return im, (px0, py0, pw, ph)


@lru_cache(maxsize=4)
def _spot_layer(W, H, fw, fh):
    """一個畫框上的聚光燈光暈（RGBA 白光，寬 W、高 H，中心對齊畫框中心）。"""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    cx, cy = W / 2, H * 0.42
    # 從上面往下打的錐形光：越下面越寬
    spread = fw * 0.42 + (yy / H) * fw * 0.45
    a = np.exp(-((xx - cx) / spread) ** 2 * 1.6) * np.clip(1.15 - np.abs(yy - cy) / (fh * 0.95), 0, 1)
    al = np.clip(a * 120, 0, 255).astype(np.uint8)
    lay = np.zeros((H, W, 4), np.uint8)
    lay[..., :3] = (255, 244, 220)
    lay[..., 3] = al
    return Image.fromarray(lay, "RGBA")


@lru_cache(maxsize=12)
def _placard(pw, ph, no, line, year):
    im = Image.new("RGBA", (pw, ph), (252, 251, 248, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, pw - 1, ph - 1], outline=(200, 196, 188, 255), width=max(1, ph // 60))
    _text(im, (pw * 0.1, ph * 0.22), f"No.{no:02d}", int(ph * 0.17), fill=(150, 120, 60), kind="latin", anchor="lm", shadow=False)
    k_ = _k(line, "title")
    fs = min(_fit(line, k_, pw * 0.82, ph * 0.3), int(ph * 0.3))
    _text(im, (pw * 0.1, ph * 0.52), line, fs, fill=(40, 38, 42), kind=k_, anchor="lm", shadow=False)
    _text(im, (pw * 0.1, ph * 0.82), year, int(ph * 0.15), fill=(120, 118, 126), kind=_k(year, "serif"), anchor="lm", shadow=False)
    return im


@_sc("美術館展覽")
def _gallery(x: Ctx):
    """美術館：照片裱在金框、聚光燈，旁邊作品小卡；換張時整面牆往左走到下一幅。"""
    W, H = x.W, x.H
    S = min(W, H)
    g = _gallery_geo(W, H)
    ps = _parts(x.text, SCENES["美術館展覽"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    t_mv = min(1.0, seg * 0.28)
    off = 0.0
    if i > 0 and lt < t_mv:
        off = (1 - _e(lt / t_mv)) * g["sp"]
    # 慢慢往前走一點（推近感）：整體位移很小
    drift = -q * S * 0.02
    base = _gallery_wall(W, H).copy()
    fl = int(g["floor"])
    floor = _gallery_floor(W, H, H - fl)
    scroll = int((i * g["sp"] - off - drift * 3) % W)
    base[fl:] = floor[:, scroll:scroll + W]
    im = Image.fromarray(base).convert("RGBA")
    fw, fh = g["fw"], g["fh"]
    frame, (bx, by, bw, bh) = _gold_frame(fw, fh)
    spot = _spot_layer(min(W, int(fw * 2.2)), H, fw, fh)
    import datetime
    yr = str(datetime.date.today().year)
    for k in (i - 1, i, i + 1):
        if k < 0 or k >= n:
            continue
        cx = g["cx"] + (k - i) * g["sp"] + off + drift
        if cx + fw < -W * 0.1 or cx - fw > W * 1.1:
            continue
        _ac(im, spot, int(cx - spot.width / 2), 0)
        f = frame.copy()
        f.paste(Image.fromarray(x.img(k, bw, bh)), (bx, by))
        _drop(im, f, cx, g["cy"], 0.0, shadow=0.45)
        line = ps[k % len(ps)].replace("{year}", yr)
        if g["land"]:
            pw_, ph_ = int(W * 0.2), int(H * 0.15)
            px_, py_ = cx + fw / 2 + W * 0.04, g["cy"] + fh * 0.12
        else:
            pw_, ph_ = int(W * 0.56), int(H * 0.085)
            px_, py_ = cx - pw_ / 2, g["cy"] + fh / 2 + H * 0.04
        _drop(im, _placard(pw_, ph_, k + 1, line, yr), px_ + pw_ / 2, py_ + ph_ / 2, 0.0, shadow=0.25)
    # 前面的紅絨繩欄杆（固定在畫面前方）
    d = _dr(im)
    ry = H * (0.86 if g["land"] else 0.9)
    pr = S * 0.018
    posts = (W * 0.08, W * 0.92) if g["land"] else (W * 0.1, W * 0.9)
    for px in posts:
        d.rectangle([px - pr * 0.45, ry, px + pr * 0.45, H], fill=(196, 160, 72, 255))
        d.ellipse([px - pr, ry - pr, px + pr, ry + pr], fill=(230, 196, 100, 255), outline=(140, 104, 40, 255))
    pts = []
    for k in range(25):
        t = k / 24
        xx = posts[0] + (posts[1] - posts[0]) * t
        yy = ry + math.sin(t * math.pi) * S * 0.06
        pts.append((xx, yy))
    d.line(pts, fill=(150, 26, 36, 255), width=max(3, int(S * 0.016)), joint="curve")
    d.line([(px_, py_ + 1) for (px_, py_) in pts], fill=(196, 60, 70, 255), width=max(1, int(S * 0.005)))
    return _np(im)


# -------- 默片字卡
@lru_cache(maxsize=3)
def _film_grain(W, H, k):
    rnd = np.random.default_rng(100 + k)
    g = rnd.normal(0, 14, (H // 2 + 1, W // 2 + 1)).astype(np.float32)
    g = cv2.resize(g, (W, H), interpolation=cv2.INTER_LINEAR)
    return g


@lru_cache(maxsize=2)
def _sf_vignette(W, H, k=1.0):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
    return np.clip(1.15 - d * d * 0.55 * k, 0.25, 1.0).astype(np.float32)


@lru_cache(maxsize=12)
def _intertitle(W, H, line):
    """默片字卡：黑底、白色雙線框、四角花飾、置中白字（RGB numpy）。"""
    im = Image.new("RGBA", (W, H), (14, 13, 12, 255))
    d = ImageDraw.Draw(im)
    S = min(W, H)
    m = S * 0.07
    col = (226, 220, 204, 255)
    d.rectangle([m, m, W - m, H - m], outline=col, width=max(2, int(S * 0.008)))
    m2 = m + S * 0.022
    d.rectangle([m2, m2, W - m2, H - m2], outline=col, width=max(1, int(S * 0.003)))
    r = S * 0.035
    for (cx, cy) in ((m2, m2), (W - m2, m2), (m2, H - m2), (W - m2, H - m2)):
        d.ellipse([cx - r * 0.35, cy - r * 0.35, cx + r * 0.35, cy + r * 0.35], fill=col)
        d.arc([cx - r, cy - r, cx + r, cy + r], 0, 360, fill=col, width=max(1, int(S * 0.003)))
    # 上下小花飾線
    for yy in (H * 0.3, H * 0.7):
        d.line([(W * 0.38, yy), (W * 0.62, yy)], fill=col, width=max(1, int(S * 0.003)))
        d.ellipse([W / 2 - S * 0.008, yy - S * 0.008, W / 2 + S * 0.008, yy + S * 0.008], fill=col)
    k_ = _k(line, "serif")
    fs = min(_fit(line, k_, W - 2 * m2 - S * 0.12, H * 0.26), int(S * 0.16))
    _text(im, (W / 2, H / 2), line, fs, fill=col[:3], kind=k_, shadow=False)
    return np.asarray(im.convert("RGB")).astype(np.float32).mean(axis=2)


@_sc("默片字卡")
def _silent_film(x: Ctx):
    """老式默片：每張先出字卡，再光圈打開照片；泛黃黑白、閃爍、刮痕、顆粒、晃動。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["默片字卡"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    fno = int(x.lt * 16)                                   # 16 格的老片感
    rnd = random.Random(fno * 7919 + x.seed)
    t_card = min(1.6, seg * 0.32)
    t_iris = min(0.6, seg * 0.14)
    line = ps[i % len(ps)]
    jx, jy = rnd.randint(-1, 1) * max(1, S // 240), rnd.randint(-2, 2) * max(1, S // 240)
    if lt < t_card:
        g = _intertitle(W, H, line)
        if lt < 0.18:                                      # 字卡淡入
            g = g * (lt / 0.18)
    else:
        pic = x.img(i, W + S // 20, H + S // 20).astype(np.float32)
        # 慢慢推近
        z = 1 + 0.04 * min(1.0, (lt - t_card) / max(0.1, seg - t_card))
        hh, ww = pic.shape[:2]
        cw, ch = int(W / z), int(H / z)
        x0 = (ww - cw) // 2 + jx
        y0 = (hh - ch) // 2 + jy
        x0 = max(0, min(ww - cw, x0))
        y0 = max(0, min(hh - ch, y0))
        crop = pic[y0:y0 + ch, x0:x0 + cw]
        crop = cv2.resize(crop, (W, H), interpolation=cv2.INTER_LINEAR)
        g = crop[..., 0] * 0.3 + crop[..., 1] * 0.59 + crop[..., 2] * 0.11
        g = (g - 128) * 1.18 + 128                          # 對比高一點
        # 光圈（iris）打開；最後一張最後關上
        r_full = math.hypot(W, H) / 2
        ki = _out((lt - t_card) / t_iris) if lt - t_card < t_iris else 1.0
        if i == n - 1 and x.dur - x.lt < t_iris:
            ki = min(ki, _e((x.dur - x.lt) / t_iris))
        if ki < 1:
            yy, xx = np.ogrid[0:H, 0:W]
            dist = np.sqrt((xx - W / 2) ** 2 + (yy - H / 2) ** 2).astype(np.float32)
            rr = ki * r_full
            m = np.clip((rr - dist) / max(2.0, S * 0.01), 0, 1)
            g = g * m
    # 閃爍、顆粒、暗角、刮痕
    flick = 0.9 + 0.12 * rnd.random()
    g = g * flick * _sf_vignette(W, H) + _film_grain(W, H, fno % 3)
    for _ in range(rnd.randint(0, 2)):                     # 刮痕：細的亮/暗直線
        sx = rnd.randint(0, W - 1)
        sw = max(1, S // 400)
        g[:, sx:sx + sw] += rnd.choice((60, -50))
    if rnd.random() < 0.3:                                 # 灰塵點
        cx, cy, r = rnd.randint(0, W - 1), rnd.randint(0, H - 1), max(1, S // rnd.randint(150, 300))
        cv2.circle(g, (cx, cy), r, 10.0 if rnd.random() < 0.5 else 240.0, -1)
    g = np.clip(g, 0, 255)
    sep = np.stack([g * 1.0 + 6, g * 0.9 + 4, g * 0.72], axis=2)
    return np.clip(sep, 0, 255).astype(np.uint8)


# -------- 電梯開門
def _lift_geo(W, H):
    land = W >= H
    if land:
        dh = int(H * 0.66)
        dw = int(dh * 0.78)
        return dict(land=True, dw=dw, dh=dh, x0=int(W * 0.36 - dw / 2), y0=int(H * 0.25))
    dw = int(W * 0.7)
    dh = int(min(H * 0.56, dw * 1.45))
    return dict(land=False, dw=dw, dh=dh, x0=int(W / 2 - dw / 2), y0=int(H * 0.17))


@lru_cache(maxsize=4)
def _lift_bg(W, H):
    """大廳：米色石材牆（淡紋路）、深色亮面地板、電梯門外框（RGBA，門的位置挖空）。"""
    g = _lift_geo(W, H)
    rnd = np.random.default_rng(31)
    S = min(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    base = np.array((222, 212, 194), np.float32)
    vein = np.sin(xx / S * 9 + np.sin(yy / S * 5) * 1.8) * 5 + rnd.normal(0, 2.5, (H, W)).astype(np.float32)
    img = base + vein[..., None]
    # 石材分塊線
    bw_ = max(8, int(S * 0.34))
    img[:, ::bw_] *= 0.9
    fl = int(g["y0"] + g["dh"])
    img[fl:] = np.array((70, 62, 58), np.float32) * (0.75 + 0.5 * ((yy[fl:] - fl) / max(1, H - fl)))[..., None]
    lit = np.exp(-((xx - (g["x0"] + g["dw"] / 2)) / (W * 0.4)) ** 2) * 0.18
    img *= (0.88 + lit)[..., None]
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    x0, y0, dw, dh = g["x0"], g["y0"], g["dw"], g["dh"]
    t = max(4, int(S * 0.03))
    d.rectangle([x0 - t, y0 - t, x0 + dw + t, y0 + dh], fill=(170, 172, 178, 255))
    d.rectangle([x0 - t * 0.4, y0 - t * 0.4, x0 + dw + t * 0.4, y0 + dh], fill=(120, 122, 130, 255))
    # 門的位置挖空
    a = np.asarray(im).copy()
    a[y0:y0 + dh, x0:x0 + dw, 3] = 0
    return Image.fromarray(a, "RGBA")


@lru_cache(maxsize=4)
def _steel_door(w, h):
    """一扇不鏽鋼門（直向髮絲紋＋中間一條亮光，RGB numpy）。"""
    rnd = np.random.default_rng(41)
    col = rnd.normal(0, 7, (1, w)).astype(np.float32)
    col = cv2.GaussianBlur(col, (0, 0), 0.8)
    streak = col + rnd.normal(0, 3, (h, w)).astype(np.float32)
    xx = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    yy = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    shine = np.exp(-((xx - 0.35) / 0.18) ** 2) * 30 + (1 - yy) * 12
    g = 150 + streak + shine
    rgb = np.stack([g * 0.98, g * 1.0, g * 1.04], axis=2)
    rgb[:, :2] *= 0.7
    rgb[:, -2:] *= 0.75
    return np.clip(rgb, 0, 255).astype(np.uint8)


@_sc("電梯開門")
def _elevator(x: Ctx):
    """電梯：樓層燈往上跳、叮一聲門打開，裡面是照片；字牌一句話；門關上再到下一層。"""
    W, H = x.W, x.H
    S = min(W, H)
    g = _lift_geo(W, H)
    ps = _parts(x.text, SCENES["電梯開門"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    x0, y0, dw, dh = g["x0"], g["y0"], g["dw"], g["dh"]
    t_wait = min(0.7, seg * 0.18)
    t_open = min(0.7, seg * 0.16)
    t_close = min(0.6, seg * 0.14)
    op = _e((lt - t_wait) / t_open) if lt > t_wait else 0.0
    if i < n - 1 and lt > seg - t_close:
        op = min(op, 1 - _e((lt - (seg - t_close)) / t_close))
    canvas = np.zeros((H, W, 3), np.uint8)
    # 裡面的照片（門開時慢慢推近）
    zk = 1 + 0.05 * q
    pw_, ph_ = int(dw * zk), int(dh * zk)
    pic = x.img(i, pw_, ph_)
    ox, oy = (pw_ - dw) // 2, (ph_ - dh) // 2
    inner = pic[oy:oy + dh, ox:ox + dw].astype(np.float32)
    inner *= 0.55 + 0.45 * op                                # 門縫的光
    canvas[y0:y0 + dh, x0:x0 + dw] = np.clip(inner, 0, 255).astype(np.uint8)
    half = dw // 2
    door = _steel_door(half, dh)
    sh = int(op * half * 0.96)
    lw = half - sh
    if lw > 0:
        canvas[y0:y0 + dh, x0:x0 + lw] = door[:, sh:]
        canvas[y0:y0 + dh, x0 + dw - lw:x0 + dw] = door[:, :lw][:, ::-1]
        if op < 0.02:                                        # 中間門縫
            canvas[y0:y0 + dh, x0 + half - 1:x0 + half + 1] = (60, 60, 66)
    im = Image.fromarray(canvas).convert("RGBA")
    im.alpha_composite(_lift_bg(W, H))
    d = _dr(im)
    # 樓層顯示（門上方）：黑底、紅橘數字、往上的箭頭
    floor_n = i + 1
    if lt < t_wait and i > 0:
        floor_n = i + (1 if int(lt / max(0.1, t_wait) * 3) >= 2 else 0)
    iw, ih = dw * 0.44, S * 0.075
    ix, iy = x0 + dw / 2 - iw / 2, y0 - S * 0.03 - ih - S * 0.02
    d.rounded_rectangle([ix, iy, ix + iw, iy + ih], radius=ih * 0.2, fill=(24, 22, 24, 255), outline=(150, 150, 156, 255),
                        width=max(1, int(S * 0.004)))
    on = op < 0.98 or int(x.lt * 3) % 2 == 0
    ac = (255, 140, 60) if on else (110, 60, 30)
    ax, ay, ar = ix + iw * 0.25, iy + ih / 2, ih * 0.28
    d.polygon([(ax, ay - ar), (ax - ar, ay + ar * 0.6), (ax + ar, ay + ar * 0.6)], fill=ac + (255,))
    _text(im, (ix + iw * 0.64, iy + ih / 2), f"{floor_n}F", int(ih * 0.78), fill=(255, 140, 60), kind="latin", shadow=False)
    # 叮：門剛要開時顯示的亮燈（按鈕旁）
    d = _dr(im)
    bx_ = x0 + dw + S * 0.06
    if bx_ + S * 0.05 < W:
        by_ = y0 + dh * 0.5
        d.rounded_rectangle([bx_ - S * 0.025, by_ - S * 0.06, bx_ + S * 0.025, by_ + S * 0.06], radius=S * 0.01,
                            fill=(176, 178, 184, 255))
        lit = t_wait * 0.6 < lt < t_wait + t_open
        for k, yy in enumerate((by_ - S * 0.03, by_ + S * 0.03)):
            col = (255, 200, 90, 255) if (lit and k == 0) else (226, 228, 232, 255)
            d.ellipse([bx_ - S * 0.014, yy - S * 0.014, bx_ + S * 0.014, yy + S * 0.014], fill=col, outline=(110, 112, 120, 255))
    # 字牌
    line = ps[i % len(ps)]
    app = _out((op - 0.5) / 0.5) if op > 0.5 else 0.0
    if app > 0:
        if g["land"]:
            tw, th = W * 0.34, H * 0.2
            tx, ty = W * 0.79, H * 0.5
        else:
            tw, th = W * 0.86, H * 0.1
            tx, ty = W * 0.5, H * 0.86
        pl = Image.new("RGBA", (int(tw), int(th)), (0, 0, 0, 0))
        ImageDraw.Draw(pl).rounded_rectangle([0, 0, pl.width - 1, pl.height - 1], radius=th * 0.16, fill=(36, 38, 46, 235),
                                             outline=(206, 170, 90, 255), width=max(2, int(th * 0.04)))
        k_ = _k(line, "title")
        fs = min(_fit(line, k_, tw * 0.84, th * 0.5), int(S * 0.1))
        _text(pl, (tw / 2, th / 2), line, fs, fill=(250, 232, 180), kind=k_, shadow=False)
        _drop(im, _fade(pl, app) if app < 1 else pl, tx, ty + (1 - app) * S * 0.04, 0.0, shadow=0.35)
    return _np(im)


# ================================================================ v3.22 扭蛋機、球場大螢幕、風箏
SCENES.update({
    "扭蛋機": (4, "今天的驚喜|轉到你了|超級大獎|{year} 好運連連",
            "可愛的扭蛋機，轉一下把手「喀啦喀啦」，扭蛋滾出來、打開，照片從蛋裡跳出來變成大卡片，下面一句話"
            "（孩子、朋友、驚喜、抽獎；字：一張一句）"),
    "球場大螢幕": (4, "今日最佳球迷|全場為你歡呼|我們是冠軍|{year} 精彩時刻",
              "晚上的球場，觀眾席揮著手機燈，大螢幕 LIVE 播你的照片（LED 點點），下面跑馬燈一句話、燈光跟著節拍閃"
              "（運動、比賽、演唱會、朋友；字：一張一句）"),
    "風箏": (4, "飛得好高|一起去郊遊|風好舒服|{year} 春天",
           "藍天白雲綠草地，風箏的面就是照片，長長的彩帶尾巴隨風擺；換張舊風箏飛遠、新風箏升上來"
           "（孩子、郊遊、春天、家人；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 扭蛋機
def _gacha_geo(W, H):
    S = min(W, H)
    if W >= H:
        R = H * 0.2
        g = dict(land=True, R=R, cx=W * 0.25, dcy=H * 0.3, bot=H * 0.95,
                 card=(W * 0.66, H * 0.47, W * 0.46, H * 0.8))
    else:
        R = W * 0.2
        g = dict(land=False, R=R, cx=W * 0.5, dcy=H * 0.16, bot=H * 0.43,
                 card=(W * 0.5, H * 0.71, W * 0.84, H * 0.48))
    g["btop"] = g["dcy"] + R * 0.82
    bh = g["bot"] - g["btop"]
    g["knob"] = (g["cx"], g["btop"] + bh * 0.32)
    g["chute"] = (g["cx"], g["btop"] + bh * 0.72)
    g["S"] = S
    return g


@lru_cache(maxsize=4)
def _gacha_bg(W, H):
    """粉黃漸層＋圓點背景（不透明 RGBA，快取）。"""
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    top = np.array((255, 214, 226), np.float32)
    bot = np.array((255, 238, 196), np.float32)
    img = np.broadcast_to(top * (1 - yy) + bot * yy, (H, W, 3)).copy()
    im = Image.fromarray(img.astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    S = min(W, H)
    sp = max(12, int(S * 0.09))
    r = S * 0.012
    for j, y in enumerate(range(0, H + sp, sp)):
        for x in range(0 if j % 2 else sp // 2, W + sp, sp):
            d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 255))
    return im


_CAPS = [(240, 90, 110), (80, 170, 240), (250, 200, 60), (120, 210, 130), (190, 120, 230), (255, 150, 80)]


@lru_cache(maxsize=4)
def _gacha_machine(W, H):
    """扭蛋機本體（RGBA，整張畫面大小）：玻璃球（裡面一堆扭蛋）、紅色機身、出口。不含把手。"""
    g = _gacha_geo(W, H)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    R, cx, dcy = g["R"], g["cx"], g["dcy"]
    # 機身
    bw = R * 1.15
    d.rounded_rectangle([cx - bw, g["btop"] - R * 0.08, cx + bw, g["bot"]], radius=R * 0.18, fill=(214, 48, 62, 255))
    d.rounded_rectangle([cx - bw + R * 0.06, g["btop"], cx + bw - R * 0.06, g["bot"] - R * 0.06], radius=R * 0.14,
                        fill=(236, 66, 80, 255))
    # 標籤
    lw = bw * 0.9
    ly = g["btop"] + (g["bot"] - g["btop"]) * 0.06
    d.rounded_rectangle([cx - lw / 2, ly, cx + lw / 2, ly + R * 0.2], radius=R * 0.08, fill=(255, 246, 220, 255))
    _text(im, (cx, ly + R * 0.1), "GACHA ♥ 扭蛋", int(R * 0.13), fill=(214, 48, 62), kind="round", shadow=False)
    # 出口
    chx, chy = g["chute"]
    d.rounded_rectangle([chx - R * 0.42, chy - R * 0.2, chx + R * 0.42, chy + R * 0.22], radius=R * 0.12,
                        fill=(110, 20, 30, 255))
    d.rounded_rectangle([chx - R * 0.36, chy - R * 0.1, chx + R * 0.36, chy + R * 0.16], radius=R * 0.1,
                        fill=(40, 8, 14, 255))
    # 投幣口
    d.rounded_rectangle([cx + bw * 0.55, g["knob"][1] - R * 0.16, cx + bw * 0.65, g["knob"][1] + R * 0.16],
                        radius=R * 0.03, fill=(150, 150, 160, 255))
    # 底座
    d.rounded_rectangle([cx - bw * 1.05, g["bot"] - R * 0.08, cx + bw * 1.05, g["bot"] + R * 0.08], radius=R * 0.06,
                        fill=(150, 30, 42, 255))
    # 玻璃球＋扭蛋
    s = int(R * 2) + 2
    dome = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dome)
    dd.ellipse([0, 0, s - 1, s - 1], fill=(220, 240, 255, 110))
    rnd = random.Random(7)
    cr = R * 0.2
    pos = []
    for k in range(400):
        px, py = rnd.uniform(cr, s - cr), rnd.uniform(s * 0.32, s - cr)
        if math.hypot(px - s / 2, py - s / 2) > R - cr * 1.05:
            continue
        if any(math.hypot(px - a, py - b) < cr * 1.7 for a, b in pos):
            continue
        pos.append((px, py))
    pos.sort(key=lambda p: p[1])
    for k, (px, py) in enumerate(pos):
        col = _CAPS[k % len(_CAPS)]
        dd.pieslice([px - cr, py - cr, px + cr, py + cr], 180, 360, fill=col + (255,))
        dd.pieslice([px - cr, py - cr, px + cr, py + cr], 0, 180, fill=(250, 250, 252, 255))
        dd.line([(px - cr, py), (px + cr, py)], fill=(170, 170, 180, 255), width=max(1, int(cr * 0.08)))
        dd.ellipse([px - cr * 0.55, py - cr * 0.7, px - cr * 0.2, py - cr * 0.35], fill=(255, 255, 255, 170))
    m = Image.new("L", (s, s), 0)
    ImageDraw.Draw(m).ellipse([0, 0, s - 1, s - 1], fill=255)
    a = np.minimum(np.asarray(dome.split()[3]), np.asarray(m))
    dome.putalpha(Image.fromarray(a))
    gl = ImageDraw.Draw(dome)
    gl.ellipse([s * 0.04, s * 0.04, s * 0.96, s * 0.96], outline=(255, 255, 255, 200), width=max(2, int(R * 0.03)))
    gl.arc([s * 0.14, s * 0.12, s * 0.6, s * 0.58], 190, 260, fill=(255, 255, 255, 220), width=max(2, int(R * 0.07)))
    im.alpha_composite(dome, (int(cx - s / 2), int(dcy - s / 2)))
    # 蓋子
    d = ImageDraw.Draw(im)
    d.ellipse([cx - R * 0.22, dcy - R * 1.08, cx + R * 0.22, dcy - R * 0.9], fill=(214, 48, 62, 255))
    return im


def _gacha_capsule(r, col, open_k=0.0):
    """一顆扭蛋（RGBA），open_k 0~1：上半顆往上掀開。回傳圖（大小 4r×4r，中心是蛋的中心）。"""
    s = int(r * 4)
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = s / 2
    d.pieslice([c - r, c - r, c + r, c + r], 0, 180, fill=(250, 250, 252, 255), outline=(180, 180, 190, 255))
    top = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(top).pieslice([c - r, c - r, c + r, c + r], 180, 360, fill=col + (255,))
    ImageDraw.Draw(top).ellipse([c - r * 0.55, c - r * 0.75, c - r * 0.15, c - r * 0.4], fill=(255, 255, 255, 150))
    if open_k > 0:
        top = top.rotate(open_k * 50, center=(c + r, c), resample=Image.BILINEAR)
        t2 = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        t2.paste(top, (0, -int(open_k * r * 0.5)))
        top = t2
    im.alpha_composite(top)
    return im


@lru_cache(maxsize=12)
def _gacha_card(cw, ch, line):
    """白色圓角卡片，上面留照片，下面一句話（RGBA）；回傳 (卡, 照片框)。"""
    im = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, cw - 1, ch - 1], radius=min(cw, ch) * 0.06, fill=(255, 255, 255, 255))
    pad = int(min(cw, ch) * 0.05)
    th = int(ch * 0.17)
    box = (pad, pad, cw - pad * 2, ch - pad * 2 - th)
    k_ = _k(line, "round")
    fs = min(_fit(line, k_, cw * 0.84, th * 0.62), int(th * 0.62))
    _text(im, (cw / 2, ch - pad - th / 2), line, fs, fill=(214, 48, 62), kind=k_, shadow=False)
    return im, box


@_sc("扭蛋機")
def _gacha(x: Ctx):
    """扭蛋機：轉把手 → 扭蛋滾出來彈一下 → 打開 → 照片卡跳出來變大；換張舊卡飛走。"""
    W, H = x.W, x.H
    g = _gacha_geo(W, H)
    S, R = g["S"], g["R"]
    ps = _parts(x.text, SCENES["扭蛋機"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    t1 = min(0.7, seg * 0.17)
    t2 = t1 + min(0.5, seg * 0.12)
    t3 = t2 + min(0.3, seg * 0.08)
    t4 = t3 + min(0.6, seg * 0.15)
    im = _gacha_bg(W, H).copy()
    ccx, ccy, cw, ch = g["card"]
    cw, ch = int(cw), int(ch)
    # 舊卡片飛走
    if i > 0 and lt < t2:
        line0 = ps[(i - 1) % len(ps)]
        card0, (bx, by, bw, bh) = _gacha_card(cw, ch, line0)
        card0 = card0.copy()
        card0.paste(Image.fromarray(x.img(i - 1, bw, bh)), (bx, by))
        k = _e(lt / t2)
        _drop(im, _fade(card0, 1 - k), ccx + k * S * 0.6, ccy - k * S * 0.5, -3 + k * 25, shadow=0.35)
    # 機器（玻璃球轉把手時抖一下）
    mach = _gacha_machine(W, H)
    shake = int(math.sin(lt * 40) * S * 0.004) if lt < t1 else 0
    _ac(im, mach, shake, 0)
    # 把手（白色圓盤＋握把，轉一圈）
    d = _dr(im)
    kx, ky = g["knob"]
    kr = R * 0.34
    d.ellipse([kx - kr, ky - kr, kx + kr, ky + kr], fill=(250, 250, 252, 255), outline=(170, 170, 180, 255), width=max(1, int(R * 0.02)))
    ang = math.radians(-90 + 360 * _e(lt / t1) if lt < t1 else -90)
    hx, hy = math.cos(ang), math.sin(ang)
    px_, py_ = -hy, hx
    wd = kr * 0.22
    pts = [(kx + hx * kr * 0.85 + px_ * wd, ky + hy * kr * 0.85 + py_ * wd), (kx - hx * kr * 0.85 + px_ * wd, ky - hy * kr * 0.85 + py_ * wd),
           (kx - hx * kr * 0.85 - px_ * wd, ky - hy * kr * 0.85 - py_ * wd), (kx + hx * kr * 0.85 - px_ * wd, ky + hy * kr * 0.85 - py_ * wd)]
    d.polygon(pts, fill=(214, 214, 222, 255), outline=(150, 150, 160, 255))
    d.ellipse([kx - kr * 0.2, ky - kr * 0.2, kx + kr * 0.2, ky + kr * 0.2], fill=(236, 66, 80, 255))
    # 扭蛋：從出口滾出來、彈一下、打開
    chx, chy = g["chute"]
    cr = R * 0.38
    col = _CAPS[(i * 2 + x.seed) % len(_CAPS)]
    if g["land"]:
        gx, gy = chx + R * 1.75, g["bot"] - cr
    else:
        gx, gy = chx + R * 1.75, g["bot"] - cr
    if t1 <= lt < t4:
        if lt < t2:
            k = (lt - t1) / (t2 - t1)
            ex = chx + (gx - chx) * _out(k)
            ey = chy + (gy - chy) * k - math.sin(k * math.pi) * R * 0.4 * (1 - k * 0.5) + abs(math.sin(k * math.pi * 2)) * 0
            ok = 0.0
            rot = k * 360
        else:
            ex, ey, rot = gx, gy, 0
            ok = _out((lt - t2) / (t3 - t2)) if lt < t3 else 1.0
        cap = _gacha_capsule(cr, col, ok)
        if rot:
            cap = cap.rotate(-rot, resample=Image.BILINEAR)
        _ac(im, cap, int(ex - cap.width / 2), int(ey - cap.height / 2))
    # 照片卡從蛋裡跳出來
    if lt >= t3:
        line = ps[i % len(ps)]
        card, (bx, by, bw, bh) = _gacha_card(cw, ch, line)
        card = card.copy()
        card.paste(Image.fromarray(x.img(i, bw, bh)), (bx, by))
        k = (lt - t3) / max(0.05, t4 - t3)
        if k < 1:
            sc_ = 0.08 + 0.92 * _back(k, 1.4)
            cx_ = gx + (ccx - gx) * _out(k)
            cy_ = gy + (ccy - gy) * _out(k)
            wk, hk = max(4, int(cw * sc_)), max(4, int(ch * sc_))
            c2 = card.resize((wk, hk), Image.BILINEAR)
            _drop(im, c2, cx_, cy_, -3 * min(1, k), shadow=0.35)
        else:
            bob = math.sin((lt - t4) * 2.2) * S * 0.006
            _drop(im, card, ccx, ccy + bob, -3, shadow=0.35)
            # 小星星閃一下
            if lt - t4 < 0.6:
                d = _dr(im)
                a_ = 1 - (lt - t4) / 0.6
                for kk in range(6):
                    an = kk * math.pi / 3 + 0.3
                    rr = max(cw, ch) * (0.55 + 0.15 * (1 - a_))
                    sx, sy = ccx + math.cos(an) * rr * 0.9, ccy + math.sin(an) * rr * 0.6
                    ss = S * 0.02 * a_
                    d.polygon([(sx, sy - ss * 2), (sx + ss * 0.5, sy), (sx, sy + ss * 2), (sx - ss * 0.5, sy)],
                              fill=(255, 210, 60, int(255 * a_)))
                    d.polygon([(sx - ss * 2, sy), (sx, sy - ss * 0.5), (sx + ss * 2, sy), (sx, sy + ss * 0.5)],
                              fill=(255, 210, 60, int(255 * a_)))
    return _np(im)


# -------- 球場大螢幕
def _jumbo_geo(W, H):
    if W >= H:
        sw = int(W * 0.5)
        sh = int(sw * 9 / 16)
        return dict(land=True, sw=sw, sh=sh, x0=int(W / 2 - sw / 2), y0=int(H * 0.07), tk=int(H * 0.075))
    sw = int(W * 0.9)
    sh = int(sw * 1.0)
    return dict(land=False, sw=sw, sh=sh, x0=int(W / 2 - sw / 2), y0=int(H * 0.15), tk=int(H * 0.055))


@lru_cache(maxsize=4)
def _jumbo_bg(W, H):
    """夜晚球場：深藍天空、四角大燈、大螢幕外框與支架（不透明 RGBA，快取）。觀眾另外畫（會動）。"""
    g = _jumbo_geo(W, H)
    S = min(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    top = np.array((8, 12, 34), np.float32)
    bot = np.array((30, 44, 90), np.float32)
    k = (yy / H)[..., None]
    img = top * (1 - k) + bot * k
    for lx in (W * 0.06, W * 0.94):                        # 燈塔光暈
        ly = H * 0.08
        dd = np.sqrt((xx - lx) ** 2 + (yy - ly) ** 2) / S
        img += (np.exp(-dd * 6) * 160)[..., None] * np.array((1.0, 0.98, 0.9), np.float32)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    for lx in (W * 0.06, W * 0.94):
        bw_, bh_ = S * 0.12, S * 0.07
        d.rectangle([lx - bw_ / 2, H * 0.08 - bh_ / 2, lx + bw_ / 2, H * 0.08 + bh_ / 2], fill=(60, 64, 80, 255))
        for r_ in range(2):
            for c_ in range(4):
                cx_ = lx - bw_ / 2 + bw_ * (c_ + 0.5) / 4
                cy_ = H * 0.08 - bh_ / 2 + bh_ * (r_ + 0.5) / 2
                rr = bh_ * 0.18
                d.ellipse([cx_ - rr, cy_ - rr, cx_ + rr, cy_ + rr], fill=(255, 252, 230, 255))
    x0, y0, sw, sh = g["x0"], g["y0"], g["sw"], g["sh"]
    t = max(4, int(S * 0.02))
    tk = g["tk"]
    # 支架
    for px in (x0 + sw * 0.2, x0 + sw * 0.8):
        d.rectangle([px - t * 0.6, y0 + sh, px + t * 0.6, H], fill=(36, 40, 54, 255))
    d.rectangle([x0 - t, y0 - t, x0 + sw + t, y0 + sh + tk + t * 2], fill=(26, 28, 36, 255))
    d.rectangle([x0 - t * 0.4, y0 - t * 0.4, x0 + sw + t * 0.4, y0 + sh + tk + t * 1.4], fill=(52, 56, 70, 255))
    return im


@lru_cache(maxsize=4)
def _led_mask(w, h, p):
    yy, xx = np.mgrid[0:h, 0:w]
    m = np.where(((xx % p) < p - 1) & ((yy % p) < p - 1), 1.0, 0.72).astype(np.float32)
    return m[..., None]


@lru_cache(maxsize=4)
def _crowd(W, H, n_rows=3):
    """觀眾剪影一排一排（RGBA）＋每個人頭的位置（給手機燈）。"""
    S = min(W, H)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    rnd = random.Random(12)
    heads = []
    for r in range(n_rows):
        base = H * (0.8 + r * 0.075)
        hr = S * (0.035 + r * 0.008)
        col = (14 + r * 6, 16 + r * 6, 28 + r * 8, 255)
        x = -hr + rnd.uniform(0, hr)
        while x < W + hr:
            hy = base - hr * rnd.uniform(0.6, 1.1)
            d.ellipse([x - hr, hy - hr, x + hr, hy + hr], fill=col)
            d.rounded_rectangle([x - hr * 1.5, hy + hr * 0.6, x + hr * 1.5, H], radius=hr, fill=col)
            heads.append((x, hy, hr, r))
            x += hr * rnd.uniform(2.3, 3.0)
    return im, tuple(heads)


@lru_cache(maxsize=12)
def _ticker_img(line, h):
    f = _font(_k(line, "title"), int(h * 0.7))
    txt = f"★ {line} ★   "
    l, t, r, b = ImageDraw.Draw(Image.new("L", (4, 4))).textbbox((0, 0), txt, font=f)
    im = Image.new("RGBA", (int(r - l) + 4, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((2 - l, h / 2), txt, font=f, fill=(255, 170, 40, 255), anchor="lm")
    return im


@_sc("球場大螢幕")
def _jumbotron(x: Ctx):
    """球場大螢幕：LED 點點播照片、LIVE 紅點、跑馬燈一句話；觀眾手機燈、跟著拍子揮手跳。"""
    W, H = x.W, x.H
    S = min(W, H)
    g = _jumbo_geo(W, H)
    ps = _parts(x.text, SCENES["球場大螢幕"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _jumbo_bg(W, H).copy()
    x0, y0, sw, sh, tk = g["x0"], g["y0"], g["sw"], g["sh"], g["tk"]
    # 螢幕：照片慢慢推近＋LED 點點
    z = 1 + 0.06 * q
    pw_, ph_ = int(sw * z), int(sh * z)
    pic = x.img(i, pw_, ph_)
    ox, oy = (pw_ - sw) // 2, (ph_ - sh) // 2
    scr = pic[oy:oy + sh, ox:ox + sw].astype(np.float32) * 1.08 + 8
    p = max(3, S // 170)
    scr *= _led_mask(sw, sh, p)
    t_sw = min(0.35, seg * 0.1)
    if i > 0 and lt < t_sw:                                # 換張：白色掃過去
        k = lt / t_sw
        cut = int(sw * k)
        old = x.img(i - 1, sw, sh).astype(np.float32) * _led_mask(sw, sh, p)
        scr[:, cut:] = old[:, cut:]
        b0, b1 = max(0, cut - max(4, sw // 30)), min(sw, cut + max(4, sw // 30))
        scr[:, b0:b1] = 245
    arr = np.asarray(im).copy()
    arr[y0:y0 + sh, x0:x0 + sw, :3] = np.clip(scr, 0, 255).astype(np.uint8)
    # 跑馬燈底
    ty0 = y0 + sh + max(2, S // 200)
    arr[ty0:ty0 + tk, x0:x0 + sw, :3] = (12, 10, 8)
    im = Image.fromarray(arr, "RGBA")
    tick = _ticker_img(ps[i % len(ps)], tk)
    off = int((x.lt * S * 0.18) % tick.width)
    strip = Image.new("RGBA", (sw, tk), (0, 0, 0, 0))
    xx_ = -off
    while xx_ < sw:
        strip.alpha_composite(tick, (max(0, xx_), 0), (max(0, -xx_), 0)) if xx_ < 0 else strip.alpha_composite(tick, (xx_, 0))
        xx_ += tick.width
    im.alpha_composite(strip, (x0, ty0))
    # LIVE 紅點
    d = _dr(im)
    lr = S * 0.012
    lx, ly = x0 + S * 0.03, y0 + S * 0.035
    d.rounded_rectangle([lx - lr * 1.4, ly - lr * 1.6, lx + lr * 7.5, ly + lr * 1.6], radius=lr, fill=(0, 0, 0, 150))
    if int(x.lt * 2) % 2 == 0:
        d.ellipse([lx - lr, ly - lr, lx + lr, ly + lr], fill=(240, 40, 40, 255))
    _text(im, (lx + lr * 1.8, ly), "LIVE", int(lr * 2.4), fill=(255, 255, 255), kind="latin", anchor="lm", shadow=False)
    # 拍子閃光（四角燈光閃一下）
    bp = x.bp()
    fl = max(0.0, 1 - bp / 0.35) * (0.5 if x.nb % 2 else 0.9)
    if fl > 0.02:
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        for cx_ in (W * 0.06, W * 0.94):
            gd.polygon([(cx_, H * 0.08), (W * 0.5 + (cx_ - W / 2) * 0.1, H), (W * 0.5 + (cx_ - W / 2) * 0.7, H)],
                       fill=(255, 246, 200, int(40 * fl)))
        im.alpha_composite(glow)
    # 觀眾（跟著拍子跳）＋手機燈
    crowd, heads = _crowd(W, H)
    jump = int(abs(math.sin(x.bp() * math.pi)) * S * 0.008)
    _ac(im, crowd, 0, -jump)
    d = _dr(im)
    for k, (hx, hy, hr, r) in enumerate(heads):
        if (k * 7 + r) % 3:
            continue
        sway = math.sin(x.lt * 3 + k) * hr * 0.9
        px, py = hx + sway, hy - hr * 2.2 - jump
        tw = hr * 0.5
        d.ellipse([px - tw * 1.3, py - tw * 1.5, px + tw * 1.3, py + tw * 1.5], fill=(255, 250, 200, 70))
        d.rounded_rectangle([px - tw / 2, py - tw * 0.9, px + tw / 2, py + tw * 0.9], radius=tw * 0.2, fill=(255, 255, 250, 255))
    return _np(im)


# -------- 風箏
@lru_cache(maxsize=4)
def _kite_sky(W, H):
    """藍天、太陽、白雲、綠色山坡（不透明 RGBA，快取）。"""
    S = min(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    k = (yy / H)[..., None]
    img = np.array((70, 150, 235), np.float32) * (1 - k) + np.array((185, 225, 250), np.float32) * k
    sx, sy = W * 0.86, H * 0.12
    dd = np.sqrt((xx - sx) ** 2 + (yy - sy) ** 2) / S
    img += (np.exp(-dd * 5) * 120)[..., None] * np.array((1, 0.95, 0.75), np.float32)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    r = S * 0.06
    d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 248, 210, 255))
    cl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cl)
    rnd = random.Random(4)
    for _ in range(6):
        cx, cy = rnd.uniform(0, W), rnd.uniform(H * 0.08, H * 0.5)
        cw = S * rnd.uniform(0.18, 0.3)
        for kk in range(5):
            ex = cx + (kk - 2) * cw * 0.22
            er = cw * (0.22 if kk in (0, 4) else 0.32)
            cd.ellipse([ex - er, cy - er * 0.8, ex + er, cy + er * 0.5], fill=(255, 255, 255, 220))
    im.alpha_composite(cl.filter(ImageFilter.GaussianBlur(max(1, S * 0.006))))
    hill = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hill)
    for k_, (col, base, amp) in enumerate((((120, 196, 110), 0.84, 0.05), ((86, 168, 84), 0.9, 0.04))):
        pts = [(0, H)]
        for xi in range(0, W + 20, 20):
            pts.append((xi, H * base - math.sin(xi / W * math.pi * (1.3 + k_) + k_) * H * amp))
        pts.append((W, H))
        hd.polygon(pts, fill=col + (255,))
    im.alpha_composite(hill)
    return im


_KITE_COLS = [(236, 70, 90), (250, 170, 40), (60, 150, 240), (150, 90, 220), (40, 180, 140), (250, 110, 170)]


def _kite_img(pic, kw, kh, col):
    """菱形風箏（RGBA）：照片放在菱形裡、彩色邊、十字骨架。"""
    im = Image.new("RGBA", (kw, kh), (0, 0, 0, 0))
    top_y = kh * 0.34                                       # 橫骨的位置（上短下長）
    poly = [(kw / 2, 0), (kw, top_y), (kw / 2, kh), (0, top_y)]
    m = Image.new("L", (kw, kh), 0)
    ImageDraw.Draw(m).polygon(poly, fill=255)
    im.paste(Image.fromarray(pic), (0, 0), m)
    d = ImageDraw.Draw(im)
    bw = max(2, int(kw * 0.035))
    d.line(poly + [poly[0]], fill=col + (255,), width=bw, joint="curve")
    d.line([(kw / 2, 0), (kw / 2, kh)], fill=(250, 240, 220, 200), width=max(1, bw // 2))
    d.line([(0, top_y), (kw, top_y)], fill=(250, 240, 220, 200), width=max(1, bw // 2))
    return im


@_sc("風箏")
def _kite(x: Ctx):
    """藍天草地，風箏面是照片、彩帶尾巴擺動、線拉到畫面下面；換張舊風箏飛遠、新的升上來。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["風箏"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _kite_sky(W, H).copy()
    if land:
        kw, kh = int(H * 0.5), int(H * 0.66)
        home = (W * 0.34, H * 0.42)
        anchor = (W * 0.5, H * 1.05)
    else:
        kw, kh = int(W * 0.66), int(W * 0.88)
        home = (W * 0.5, H * 0.36)
        anchor = (W * 0.62, H * 1.03)
    t_in = min(1.1, seg * 0.3)

    def draw_kite(k, cx, cy, alpha, scale):
        col = _KITE_COLS[(k + x.seed) % len(_KITE_COLS)]
        w_, h_ = max(8, int(kw * scale)), max(8, int(kh * scale))
        kite = _kite_img(x.img(k, w_, h_), w_, h_, col)
        ang = math.sin(x.lt * 1.7 + k) * 7
        # 尾巴：從下尖端往下垂、隨風擺
        d = _dr(im)
        ta = math.radians(ang)
        bx = cx - math.sin(ta) * h_ * 0.5
        by = cy + math.cos(ta) * h_ * 0.5
        pts = []
        L = h_ * 1.1
        for j in range(24):
            t = j / 23
            pts.append((bx + math.sin(x.lt * 4 - t * 6 + k) * S * 0.035 * t - t * S * 0.06, by + t * L))
        d.line(pts, fill=col + (int(255 * alpha),), width=max(2, int(S * 0.009)))
        for j in range(3, 24, 5):
            px, py = pts[j]
            bs = S * 0.032 * scale
            c2 = _KITE_COLS[(k + j) % len(_KITE_COLS)]
            d.polygon([(px, py), (px - bs, py - bs * 0.6), (px - bs, py + bs * 0.6)], fill=c2 + (int(255 * alpha),))
            d.polygon([(px, py), (px + bs, py - bs * 0.6), (px + bs, py + bs * 0.6)], fill=c2 + (int(255 * alpha),))
        # 線
        tx, ty = cx, cy + h_ * 0.1
        seg_pts = []
        for j in range(20):
            t = j / 19
            sx = tx + (anchor[0] - tx) * t
            sy = ty + (anchor[1] - ty) * t + math.sin(t * math.pi) * S * 0.05
            seg_pts.append((sx, sy))
        d.line(seg_pts, fill=(255, 255, 255, int(200 * alpha)), width=max(1, int(S * 0.003)))
        kr = kite.rotate(ang, expand=True, resample=Image.BILINEAR)
        if alpha < 1:
            kr = _fade(kr, alpha)
        sh = Image.new("RGBA", kr.size, (0, 0, 0, 0))
        sh.putalpha(kr.split()[3].point(lambda v: v * 50 // 255))
        _ac(im, sh, int(cx - kr.width / 2 + S * 0.02), int(cy - kr.height / 2 + S * 0.03))
        _ac(im, kr, int(cx - kr.width / 2), int(cy - kr.height / 2))

    bob = (math.sin(x.lt * 1.3) * S * 0.02, math.cos(x.lt * 1.1) * S * 0.015)
    if i > 0 and lt < t_in:
        k = _e(lt / t_in)
        draw_kite(i - 1, home[0] - k * W * 0.35 + bob[0], home[1] - k * H * 0.45 + bob[1], 1 - k, 1 - 0.5 * k)
    if i > 0 and lt < t_in:
        k = _out(lt / t_in)
        cx, cy = home[0] + (1 - k) * W * 0.3, home[1] + (1 - k) * H * 0.6
    elif i == 0 and lt < t_in:
        k = _out(lt / t_in)
        cx, cy = home[0] + (1 - k) * W * 0.2, home[1] + (1 - k) * H * 0.5
    else:
        cx, cy = home
    draw_kite(i, cx + bob[0], cy + bob[1], 1.0, 1.0)
    # 字
    line = ps[i % len(ps)]
    app = _out((lt - t_in * 0.7) / 0.5) if lt > t_in * 0.7 else 0.0
    if app > 0:
        k_ = _k(line, "hand")
        if land:
            fs = min(_fit(line, k_, W * 0.34, H * 0.16), int(S * 0.13))
            _text(im, (W * 0.76, H * 0.5 + (1 - app) * S * 0.04), line, fs, fill=(255, 255, 255), kind=k_,
                  stroke=max(2, fs // 14), stroke_fill=(40, 110, 190), alpha=int(255 * app))
        else:
            fs = min(_fit(line, k_, W * 0.86, H * 0.08), int(S * 0.14))
            _text(im, (W * 0.5, H * 0.86 + (1 - app) * S * 0.04), line, fs, fill=(255, 255, 255), kind=k_,
                  stroke=max(2, fs // 14), stroke_fill=(40, 120, 60), alpha=int(255 * app))
    return _np(im)


# ================================================================ v3.23 冰箱門、剪紙窗花、書架翻書
SCENES.update({
    "冰箱門": (4, "今天也很棒|全家的寶貝|記得吃飯喔|{year} 我們的冰箱",
            "家裡的冰箱門，照片一張張用彩色磁鐵貼上去、舊的貼到旁邊，黃色便利貼手寫一句話，上面字母磁鐵 HOME"
            "（家人、孩子、日常；字：一張一句）"),
    "剪紙窗花": (4, "花開富貴|吉祥如意|闔家團圓|{year} 新春大吉",
             "木頭窗格上貼著紅色剪紙窗花，窗花轉開、中間圓圈是照片，旁邊紅布條金色直排字"
             "（過年、家人、傳統；字：一張一句）"),
    "書架翻書": (4, "從前從前|我們一起長大|最美的一頁|{year} 未完待續",
             "溫暖的木頭書架，一本書飛出來打開，右頁是照片、左頁手寫一句話；看完闔上換下一本"
             "（回憶、成長、故事、畢業；字：一頁一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 冰箱門
@lru_cache(maxsize=4)
def _fridge_bg(W, H):
    """粉綠冰箱門：上面冷凍庫接縫、左邊鍍鉻把手、一條反光（不透明 RGBA，快取）。"""
    S = min(W, H)
    xx = np.linspace(0, 1, W, dtype=np.float32)[None, :, None]
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    base = np.array((182, 226, 212), np.float32) * (1 - yy * 0.12) + np.array((12, 8, 4), np.float32) * yy
    shine = np.exp(-((xx - 0.72) / 0.09) ** 2) * 26 + np.exp(-((xx - 0.8) / 0.02) ** 2) * 14
    img = base + shine
    rnd = np.random.default_rng(23)
    img += rnd.normal(0, 1.6, (H, W, 1)).astype(np.float32)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    sy = H * 0.1
    d.rectangle([0, sy - S * 0.004, W, sy + S * 0.004], fill=(120, 160, 150, 255))
    d.rectangle([0, sy + S * 0.004, W, sy + S * 0.007], fill=(220, 245, 236, 255))
    hx, hw = W * 0.045, S * 0.032
    for (y0, y1) in ((H * 0.02, sy - S * 0.02), (sy + S * 0.04, H * 0.62)):
        if y1 - y0 < hw * 2 or hw < 3:
            continue
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle([hx - hw / 2 + S * 0.01, y0 + S * 0.012, hx + hw / 2 + S * 0.01, y1 + S * 0.012],
                                              radius=hw / 2, fill=(0, 0, 0, 70))
        im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(max(1, S * 0.008))))
        bar = np.zeros((int(y1 - y0), int(hw), 4), np.uint8)
        gx = np.linspace(-1, 1, int(hw), dtype=np.float32)
        v = 150 + 95 * np.exp(-((gx + 0.3) / 0.35) ** 2) - 40 * np.abs(gx) ** 3
        bar[..., :3] = np.clip(v, 0, 255)[None, :, None].astype(np.uint8)
        bar[..., 3] = 255
        bi = Image.fromarray(bar, "RGBA")
        m = Image.new("L", bi.size, 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, bi.width - 1, bi.height - 1], radius=bi.width // 2, fill=255)
        bi.putalpha(m)
        im.alpha_composite(bi, (int(hx - hw / 2), int(y0)))
    return im


_MAG_COLS = [(230, 60, 70), (250, 190, 40), (60, 140, 230), (70, 185, 110), (240, 110, 170), (150, 100, 220)]


def _magnet(im, cx, cy, r, col, a=1.0):
    """圓形磁鐵（有陰影和亮點）。"""
    if r < 2 or a <= 0:
        return
    sz = int(r * 3)
    lay = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    c = sz / 2
    d.ellipse([c - r + r * 0.15, c - r + r * 0.3, c + r + r * 0.15, c + r + r * 0.3], fill=(0, 0, 0, 90))
    lay = lay.filter(ImageFilter.GaussianBlur(max(1, r * 0.15)))
    d = ImageDraw.Draw(lay)
    dark = tuple(int(v * 0.72) for v in col)
    d.ellipse([c - r, c - r, c + r, c + r], fill=dark + (255,))
    d.ellipse([c - r * 0.9, c - r * 0.95, c + r * 0.9, c + r * 0.8], fill=col + (255,))
    d.ellipse([c - r * 0.55, c - r * 0.7, c - r * 0.05, c - r * 0.3], fill=(255, 255, 255, 150))
    if a < 1:
        lay = _fade(lay, a)
    _ac(im, lay, int(cx - c), int(cy - c))


def _fridge_card(pic, border):
    h, w = pic.shape[:2]
    card = Image.new("RGBA", (w + border * 2, h + border * 2), (252, 250, 244, 255))
    card.paste(Image.fromarray(pic), (border, border))
    return card


@_sc("冰箱門")
def _fridge(x: Ctx):
    """冰箱門：照片用磁鐵一張張貼上，前一張縮小貼到旁邊，便利貼寫一句話，上面字母磁鐵。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["冰箱門"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _fridge_bg(W, H).copy()
    # 字母磁鐵 HOME
    word = "HOME"
    if land:
        lcx, ly, ls = W * 0.84, H * 0.22, H * 0.13
    else:
        lcx, ly, ls = W * 0.5, H * 0.165, W * 0.13
    lx0 = lcx - (len(word) - 1) / 2 * ls * 0.72
    for k, ch in enumerate(word):
        col = _MAG_COLS[k % len(_MAG_COLS)]
        _text(im, (lx0 + k * ls * 0.72, ly + math.sin(k * 2.1) * ls * 0.08), ch, int(ls),
              fill=col, kind="latin", stroke=max(1, int(ls * 0.05)), stroke_fill=tuple(int(v * 0.65) for v in col))
    if land:
        ph = int(H * 0.6)
        pw = int(ph * 4 / 3)
        main = (W * 0.45, H * 0.54)
        olds = [(W * 0.145, H * 0.3, -7.0), (W * 0.155, H * 0.76, 6.0)]
        osc = 0.4
        memo = (W * 0.84, H * 0.6, H * 0.38)
    else:
        pw = int(W * 0.74)
        ph = int(pw * 3 / 4)
        main = (W * 0.5, H * 0.415)
        olds = [(W * 0.19, H * 0.64, -8.0), (W * 0.81, H * 0.645, 7.0)]
        osc = 0.36
        memo = (W * 0.5, H * 0.81, W * 0.5)
    bd = max(3, int(S * 0.018))
    mr = S * 0.03
    t_in = min(0.9, seg * 0.25)

    def card_at(k, cx, cy, sc, ang, a=1.0, mag=1.0):
        w_, h_ = max(8, int(pw * sc)), max(8, int(ph * sc))
        cd = _fridge_card(x.img(k, w_, h_), max(2, int(bd * sc)))
        if a < 1:
            cd = _fade(cd, a)
        _drop(im, cd, cx, cy, ang, shadow=0.45)
        if mag > 0:
            rr = math.radians(ang)
            top = cy - (h_ / 2 + bd * sc) * 0.86
            mx = cx + math.sin(rr) * (cy - top) * -1
            my = cy - math.cos(rr) * (cy - top)
            _magnet(im, mx, my, mr * max(0.6, sc) * mag, _MAG_COLS[(k + x.seed) % len(_MAG_COLS)], a)

    # 舊照片：第 i-2、i-3 張貼在旁邊
    for back in (3, 2):
        k = i - back
        if k >= 0:
            ox, oy, oa = olds[k % 2]
            card_at(k, ox, oy, osc, oa)
    # 前一張：從中間縮小貼到旁邊
    if i > 0:
        k = i - 1
        ox, oy, oa = olds[k % 2]
        p = _e(lt / t_in) if lt < t_in else 1.0
        card_at(k, main[0] + (ox - main[0]) * p, main[1] + (oy - main[1]) * p, 1 + (osc - 1) * p, -2 + (oa + 2) * p)
    # 這一張：從下面滑上來、磁鐵「啪」貼上
    p = _out(lt / (t_in * 0.75)) if lt < t_in * 0.75 else 1.0
    ang = -2.0 + (1 - p) * 8
    cy = main[1] + (1 - p) * H * 0.55
    sc = 1.0 + (1 - p) * 0.12
    mp = (lt - t_in * 0.7) / 0.25
    mag = 0.0 if mp <= 0 else (1.35 - 0.35 * _out(min(1.0, mp)) if mp < 1 else 1.0)
    card_at(i, main[0], cy, sc, ang, 1.0, mag)
    # 便利貼
    line = ps[i % len(ps)]
    mx, my, msz = memo
    app = _out((lt - t_in * 0.8) / 0.45) if lt > t_in * 0.8 else 0.0
    if app > 0:
        sz = int(msz)
        note = Image.new("RGBA", (sz, int(sz * (0.82 if land else 0.56))), (255, 236, 120, 255))
        nd = ImageDraw.Draw(note)
        nd.rectangle([0, 0, note.width, int(note.height * 0.14)], fill=(250, 222, 90, 255))
        for yl in range(int(note.height * 0.32), note.height, max(6, int(note.height * 0.17))):
            nd.line([(sz * 0.08, yl), (sz * 0.92, yl)], fill=(235, 205, 95, 255), width=max(1, sz // 200))
        k_ = _k(line, "hand")
        fs = min(_fit(line, k_, sz * 0.84, note.height * 0.4), int(S * 0.1))
        _text(note, (sz / 2, note.height * 0.58), line, fs, fill=(60, 50, 40), kind=k_, shadow=False)
        _drop(im, _fade(note, app) if app < 1 else note, mx, my + (1 - app) * S * 0.05, 3.0, shadow=0.35)
        _magnet(im, mx, my - note.height * 0.42 + (1 - app) * S * 0.05, mr * 0.85, _MAG_COLS[(i + 3) % len(_MAG_COLS)], app)
    return _np(im)


# -------- 剪紙窗花
@lru_cache(maxsize=4)
def _lattice_bg(W, H):
    """木頭窗格＋窗外暖光（不透明 RGBA，快取）。"""
    S = min(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    k = (yy / H)[..., None]
    img = np.array((255, 214, 150), np.float32) * (1 - k) + np.array((236, 160, 110), np.float32) * k
    dd = np.sqrt((xx - W * 0.5) ** 2 + (yy - H * 0.42) ** 2) / S
    img += (np.exp(-dd * 2.2) * 40)[..., None]
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    # 窗外模糊光點
    bk = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bk)
    rnd = random.Random(11)
    for _ in range(22):
        cx, cy, r = rnd.uniform(0, W), rnd.uniform(0, H), S * rnd.uniform(0.02, 0.06)
        bd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 245, 210, rnd.randint(40, 90)))
    im.alpha_composite(bk.filter(ImageFilter.GaussianBlur(max(1, S * 0.01))))
    d = ImageDraw.Draw(im)
    wood, dark = (122, 62, 34, 255), (80, 38, 20, 255)
    cell = S * 0.2
    lw = max(2, int(S * 0.012))
    nx = max(2, int(round(W / cell)))
    ny = max(2, int(round(H / cell)))
    for a in range(1, nx):
        xv = W * a / nx
        d.rectangle([xv - lw / 2, 0, xv + lw / 2, H], fill=wood)
    for b in range(1, ny):
        yv = H * b / ny
        d.rectangle([0, yv - lw / 2, W, yv + lw / 2], fill=wood)
    # 交叉點小方塊（窗櫺花樣）
    for a in range(1, nx):
        for b in range(1, ny):
            xv, yv = W * a / nx, H * b / ny
            r = lw * 1.6
            d.rectangle([xv - r, yv - r, xv + r, yv + r], fill=dark)
            d.rectangle([xv - r * 0.5, yv - r * 0.5, xv + r * 0.5, yv + r * 0.5], fill=wood)
    fw = max(4, int(S * 0.035))
    d.rectangle([0, 0, W, fw], fill=dark)
    d.rectangle([0, H - fw, W, H], fill=dark)
    d.rectangle([0, 0, fw, H], fill=dark)
    d.rectangle([W - fw, 0, W, H], fill=dark)
    d.rectangle([fw, fw, W - fw, fw + lw], fill=wood)
    d.rectangle([fw, H - fw - lw, W - fw, H - fw], fill=wood)
    return im


@lru_cache(maxsize=6)
def _papercut(D, var):
    """紅色剪紙窗花（RGBA，D×D）：花瓣、圓點、虛線圈、波浪外緣；中間圓圈挖空（放照片）。var 0/1 兩種花樣。"""
    s = 2
    N = D * s
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
    c = N / 2
    dx, dy = xx - c, yy - c
    r = np.sqrt(dx * dx + dy * dy) / c
    th = np.arctan2(dy, dx)
    npet = 12 if var == 0 else 8
    outer = 0.95 + 0.04 * np.cos(th * npet * 2)
    inner = 0.6 * (1 + 0.025 * np.cos(th * npet * 2 + math.pi))
    paper = (r <= outer) & (r >= inner)
    # 花瓣
    step = 2 * math.pi / npet
    d = (th + math.pi + step / 2) % step - step / 2
    pr = 0.785
    pet = ((r - pr) / 0.105) ** 2 + (d * r / (0.05 if var == 0 else 0.07)) ** 2 < 1
    paper &= ~pet
    # 花瓣中間的紅線（葉脈）
    vein = (np.abs(d * r) < 0.006) & (np.abs(r - pr) < 0.085)
    paper |= vein & (r >= inner)
    # 外圈圓點
    d2 = (th + math.pi) % step - step / 2
    dot = ((r - 0.9) / 0.022) ** 2 + (d2 * r / 0.022) ** 2 < 1
    paper &= ~dot
    # 內圈虛線
    ring = (np.abs(r - 0.655) < 0.009) & (np.cos(th * npet * 4) > -0.2)
    paper &= ~ring
    # 花瓣之間的小菱形
    dia = (np.abs(r - 0.7) / 0.03 + np.abs(d2 * r) / 0.02) < 1
    paper &= ~dia
    a = paper.astype(np.uint8) * 255
    shade = np.clip(1.0 - (r - 0.6) * 0.35, 0.8, 1.0)
    rnd = np.random.default_rng(31 + var)
    tex = rnd.normal(0, 6, (N, N)).astype(np.float32)
    rgb = np.stack([(212 + tex) * shade, (30 + tex * 0.4) * shade, (38 + tex * 0.4) * shade], -1)
    arr = np.dstack([np.clip(rgb, 0, 255).astype(np.uint8), a])
    return Image.fromarray(arr, "RGBA").resize((D, D), Image.LANCZOS)


def _vert_text(im, cx, cy, text, box_h, box_w, fill, alpha=255):
    """直排字（一個字一格，由上往下），置中在 (cx, cy)。"""
    chars = [ch for ch in text if ch.strip()]
    if not chars:
        return
    fs = int(min(box_w * 0.82, box_h / max(1, len(chars)) * 0.86))
    tot = fs * 1.12 * len(chars)
    y0 = cy - tot / 2 + fs * 0.56
    for k, ch in enumerate(chars):
        _text(im, (cx, y0 + k * fs * 1.12), ch, fs, fill=fill, kind="serif" if not _latin(ch) else "latin",
              stroke=max(1, fs // 24), stroke_fill=(150, 90, 20), alpha=alpha)


@_sc("剪紙窗花")
def _papercut_window(x: Ctx):
    """木窗格上的紅色剪紙窗花，中間圓圈是照片；換張時窗花轉一下、照片換；旁邊紅布條金色直排字。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["剪紙窗花"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _lattice_bg(W, H).copy()
    if land:
        cx, cy, R = W * 0.4, H * 0.5, H * 0.44
    else:
        cx, cy, R = W * 0.5, H * 0.4, W * 0.46
    D = int(R * 2) // 2 * 2
    # 進場：第一張展開（從小轉大）；換張：窗花轉 1/12 圈、照片交叉淡入
    t_in = min(1.0, seg * 0.28)
    if i == 0 and lt < t_in:
        p = _back(lt / t_in, 1.2)
        scale = max(0.02, p)
        spin = (1 - _out(lt / t_in)) * -120
    else:
        scale = 1.0
        spin = 0.0
    var = i % 2
    turn = 0.0
    if i > 0 and lt < t_in:
        k = lt / t_in
        turn = (1 - _e(k)) * 45
        scale = 1 - 0.12 * math.sin(math.pi * k)
        if k < 0.5:
            var = 1 - var                                   # 前半還是上一種花樣，縮到最小時換
    ang = spin + turn + math.sin(x.lt * 0.8) * 2.5
    Dd = max(8, int(D * scale) // 2 * 2)
    # 照片圓
    pr = int(Dd * 0.6 / 2 * 1.04)
    if pr > 4:
        disc = Image.new("RGBA", (pr * 2, pr * 2), (0, 0, 0, 0))
        m = Image.new("L", (pr * 2, pr * 2), 0)
        ImageDraw.Draw(m).ellipse([0, 0, pr * 2 - 1, pr * 2 - 1], fill=255)
        cur = Image.fromarray(x.img(i, pr * 2, pr * 2)).convert("RGBA")
        if i > 0 and lt < t_in:
            prev = Image.fromarray(x.img(i - 1, pr * 2, pr * 2)).convert("RGBA")
            cur = Image.blend(prev, cur, _e(lt / t_in))
        disc.paste(cur, (0, 0), m)
        _ac(im, disc, int(cx - pr), int(cy - pr))
    # 窗花（陰影＋本體）
    pc = _papercut(D, var)
    if Dd != D:
        pc = pc.resize((Dd, Dd), Image.BILINEAR)
    rot = pc.rotate(ang, resample=Image.BILINEAR)
    sh = Image.new("RGBA", rot.size, (0, 0, 0, 0))
    sh.putalpha(rot.split()[3].point(lambda v: v * 70 // 255).filter(ImageFilter.GaussianBlur(max(1, S * 0.006))))
    _ac(im, sh, int(cx - Dd / 2 + S * 0.008), int(cy - Dd / 2 + S * 0.012))
    _ac(im, rot, int(cx - Dd / 2), int(cy - Dd / 2))
    # 紅布條＋金字
    line = ps[i % len(ps)]
    app = _out((lt - t_in * 0.6) / 0.5) if lt > t_in * 0.6 else 0.0
    gold = (255, 214, 110)
    if land:
        bw, bh = H * 0.2, H * 0.8
        bx, by = W * 0.8, H * 0.5
    else:
        bw, bh = W * 0.84, H * 0.12
        bx, by = W * 0.5, H * 0.83
    ban = Image.new("RGBA", (max(12, int(bw)), max(12, int(bh))), (196, 28, 36, 255))
    bdd = ImageDraw.Draw(ban)
    e = max(1, int(S * 0.008))
    bdd.rectangle([e, e, ban.width - e - 1, ban.height - e - 1], outline=gold + (255,), width=max(1, e // 2))
    if min(ban.size) > e * 6:
        bdd.rectangle([e * 2.4, e * 2.4, ban.width - e * 2.4 - 1, ban.height - e * 2.4 - 1], outline=gold + (160,), width=1)
    if app > 0:
        if land:
            _vert_text(ban, ban.width / 2, ban.height / 2, line, ban.height * 0.86, ban.width * 0.8, gold, int(255 * app))
        else:
            k_ = _k(line, "serif")
            fs = min(_fit(line, k_, ban.width * 0.84, ban.height * 0.6), int(S * 0.12))
            _text(ban, (ban.width / 2, ban.height / 2), line, fs, fill=gold, kind=k_, stroke=max(1, fs // 24),
                  stroke_fill=(150, 90, 20), alpha=int(255 * app))
    sway = math.sin(x.lt * 1.1) * (1.2 if land else 0.6)
    _drop(im, ban, bx, by, sway, shadow=0.4)
    return _np(im)


# -------- 書架翻書
@lru_cache(maxsize=4)
def _shelf_bg(W, H):
    """木頭書架：背板、層板、一排排彩色書背（不透明 RGBA，快取）。回傳 (圖, 書的位置清單)。"""
    S = min(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    grain = np.sin(xx / max(1, S * 0.006) + np.sin(yy / max(1, S * 0.05)) * 2.5) * 6
    img = np.array((88, 52, 30), np.float32) + grain[..., None] * np.array((1, 0.7, 0.4), np.float32)
    dd = np.sqrt((xx - W * 0.5) ** 2 + (yy - H * 0.45) ** 2) / max(W, H)
    img *= (1.1 - dd * 0.7)[..., None]
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    rows = 3 if W >= H else 5
    gap = H / rows
    th = max(4, int(S * 0.028))
    rnd = random.Random(7)
    cols = [(150, 40, 40), (40, 70, 120), (50, 100, 70), (190, 150, 70), (110, 60, 110), (200, 110, 60),
            (60, 60, 70), (160, 130, 100), (30, 110, 120), (180, 70, 90)]
    books = []
    for rr in range(rows):
        base = gap * (rr + 1) - th
        xv = S * 0.03
        while xv < W - S * 0.04:
            bw = S * rnd.uniform(0.028, 0.055)
            bh = (gap - th) * rnd.uniform(0.68, 0.9)
            if rnd.random() < 0.08:
                xv += S * rnd.uniform(0.03, 0.08)
                continue
            col = rnd.choice(cols)
            x0, y0, x1, y1 = xv, base - bh, min(W - S * 0.03, xv + bw), base
            if x1 - x0 < max(3, bw * 0.5):
                break
            bw = x1 - x0
            d.rectangle([x0, y0, x1, y1], fill=col + (255,))
            d.rectangle([x0, y0, x0 + max(1, bw * 0.12), y1], fill=tuple(min(255, v + 30) for v in col) + (255,))
            d.rectangle([x1 - max(1, bw * 0.1), y0, x1, y1], fill=tuple(int(v * 0.7) for v in col) + (255,))
            gc = (225, 190, 110, 255)
            for fy in (0.1, 0.86):
                d.rectangle([x0 + bw * 0.15, y0 + bh * fy, x1 - bw * 0.15, y0 + bh * fy + max(1, S * 0.004)], fill=gc)
            books.append((x0, y0, x1, y1, col))
            xv = x1 + max(1, S * 0.002)
        d.rectangle([0, base, W, base + th], fill=(140, 90, 50, 255))
        d.rectangle([0, base + th * 0.75, W, base + th], fill=(90, 55, 30, 255))
    return im, tuple(books)


_BOOK_COLS = [(120, 30, 40), (30, 60, 110), (40, 90, 60), (110, 70, 30), (80, 40, 100), (30, 90, 100)]


def _book_page(w, h, left):
    """書頁（RGBA）：米白、靠書背那邊有陰影。"""
    xx = np.linspace(0, 1, w, dtype=np.float32)
    if left:
        xx = xx[::-1]
    v = 1.0 - np.exp(-xx / 0.08) * 0.28 - (1 - xx) * 0.04
    rgb = np.array((250, 244, 228), np.float32)[None, None, :] * v[None, :, None]
    rgb = np.repeat(rgb, h, 0)
    a = np.full((h, w, 1), 255, np.float32)
    return Image.fromarray(np.dstack([rgb, a]).clip(0, 255).astype(np.uint8), "RGBA")


@_sc("書架翻書")
def _bookshelf(x: Ctx):
    """書架上一本書飛出來、打開：右頁照片、左頁手寫一句話；看完往下收、下一本飛出來。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["書架翻書"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    bg, books = _shelf_bg(W, H)
    im = bg.copy()
    if land:
        Wp = int(W * 0.36)
        BH = int(min(H * 0.8, Wp * 1.25))
        Cx, Cy = W * 0.5, H * 0.5
    else:
        Wp = int(W * 0.46)
        BH = int(min(H * 0.62, Wp * 1.5))
        Cx, Cy = W * 0.5, H * 0.48
    t_fly = min(0.8, seg * 0.2)
    t_open = min(0.9, seg * 0.22)
    t_out = min(0.55, seg * 0.14) if i < n - 1 else 0.0
    b = books[(i * 7 + x.seed * 3) % len(books)] if books else (Cx, Cy, Cx + 10, Cy + 10, (120, 30, 40))
    sx, sy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    d = _dr(im)
    d.rectangle([b[0], b[1], b[2], b[3]], fill=(30, 16, 8, 255))           # 抽出來的空位
    dim = min(1.0, lt / max(0.05, t_fly)) * 0.6
    if t_out and lt > seg - t_out:
        dim *= 1 - _e((lt - (seg - t_out)) / t_out) * 0.6
    if dim > 0:
        ov = Image.new("RGBA", (W, H), (10, 5, 0, int(255 * dim)))
        im.alpha_composite(ov)
    col = _BOOK_COLS[(i + x.seed) % len(_BOOK_COLS)]
    # 飛出來
    pf = _out(lt / t_fly) if lt < t_fly else 1.0
    # 打開角度 0~180
    po = _e((lt - t_fly) / t_open) if lt > t_fly else 0.0
    th = po * math.pi
    of = po
    sc = 0.12 + 0.88 * pf
    hinge = Cx - Wp / 2 * (1 - of)
    cxb = (hinge + Wp / 2) * pf + sx * (1 - pf) if of == 0 else hinge + Wp / 2
    cyb = Cy * pf + sy * (1 - pf)
    dy_out = 0.0
    fade = 1.0
    if t_out and lt > seg - t_out:
        k = _e((lt - (seg - t_out)) / t_out)
        dy_out = k * H * 0.75
    if pf < 1:
        # 還在飛：只畫闔上的書（封面），從書架位置變大
        w_, h_ = max(4, int(Wp * sc)), max(4, int(BH * sc))
        cov = Image.new("RGBA", (w_, h_), col + (255,))
        cd = ImageDraw.Draw(cov)
        e = max(1, int(w_ * 0.05))
        cd.rectangle([e, e, w_ - e - 1, h_ - e - 1], outline=(225, 190, 110, 255), width=max(1, e // 3))
        _drop(im, cov, cxb, cyb, (1 - pf) * -25, shadow=0.5)
        return _np(im)
    hg = hinge
    top = Cy - BH / 2 + dy_out
    pad = max(2, int(S * 0.012))
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lay)
    # 封底（右邊）一直在
    ld.rounded_rectangle([hg - pad * 0.5, top - pad, hg + Wp + pad, top + BH + pad], radius=pad, fill=col + (255,))
    # 右頁：照片
    rp = _book_page(Wp, BH, False)
    pw_ = int(Wp * 0.78)
    ph_ = int(min(BH * 0.62, pw_ * 1.0))
    pic = Image.fromarray(x.img(i, pw_, ph_)).convert("RGBA")
    rpd = ImageDraw.Draw(rp)
    px0, py0 = int((Wp - pw_) / 2 + Wp * 0.02), int(BH * 0.16)
    rpd.rectangle([px0 - 3, py0 - 3, px0 + pw_ + 2, py0 + ph_ + 2], fill=(220, 210, 190, 255))
    rp.alpha_composite(pic, (px0, py0))
    num = f"— {i * 2 + 2} —"
    _text(rp, (Wp / 2, BH * 0.92), num, max(8, int(BH * 0.035)), fill=(150, 130, 110), kind="serif", shadow=False)
    lay.alpha_composite(rp, (int(hg), int(top)))
    # 左頁：手寫一句話
    line = ps[i % len(ps)]
    if th > math.pi / 2:
        wl = max(2, int(Wp * -math.cos(th)))
        ld.rounded_rectangle([hg - wl - pad, top - pad, hg + pad * 0.5, top + BH + pad], radius=pad, fill=col + (255,))
        lp = _book_page(Wp, BH, True)
        k_ = _k(line, "hand")
        fs = min(_fit(line, k_, Wp * 0.8, BH * 0.14), int(S * 0.09))
        _text(lp, (Wp / 2, BH * 0.46), line, fs, fill=(70, 50, 40), kind=k_, shadow=False)
        lpd = ImageDraw.Draw(lp)
        lpd.line([(Wp * 0.3, BH * 0.46 + fs * 0.9), (Wp * 0.7, BH * 0.46 + fs * 0.9)], fill=(190, 160, 120, 255),
                 width=max(1, int(S * 0.003)))
        _text(lp, (Wp / 2, BH * 0.92), f"— {i * 2 + 1} —", max(8, int(BH * 0.035)), fill=(150, 130, 110), kind="serif",
              shadow=False)
        if wl != Wp:
            lp = lp.resize((wl, BH), Image.BILINEAR)
        lay.alpha_composite(lp, (int(hg - wl), int(top)))
    else:
        # 封面還蓋在右頁上（往左翻、變窄）
        wc = max(2, int(Wp * math.cos(th)))
        cov = Image.new("RGBA", (Wp + pad, BH + pad * 2), col + (255,))
        cd = ImageDraw.Draw(cov)
        e = max(2, int(Wp * 0.05))
        cd.rectangle([e, e, cov.width - e - 1, cov.height - e - 1], outline=(225, 190, 110, 255), width=max(1, e // 3))
        t_ = f"第 {i + 1} 章"
        fs = min(_fit(t_, "serif", Wp * 0.6, BH * 0.12), int(S * 0.08))
        _text(cov, (cov.width / 2, cov.height * 0.42), t_, fs, fill=(235, 200, 120), kind="serif", shadow=False)
        sh = 1 - 0.35 * (th / (math.pi / 2))
        cov = cov.resize((wc, cov.height), Image.BILINEAR)
        if sh < 1:
            cov.alpha_composite(Image.new("RGBA", cov.size, (0, 0, 0, int(255 * (1 - sh)))))
        lay.alpha_composite(cov, (int(hg), int(top - pad)))
    # 書背陰影
    gw = max(2, int(S * 0.02))
    g = np.zeros((BH, gw * 2, 4), np.uint8)
    g[..., 3] = (np.exp(-np.abs(np.linspace(-1, 1, gw * 2)) * 4) * 90).astype(np.uint8)[None, :]
    lay.alpha_composite(Image.fromarray(g, "RGBA"), (int(hg - gw), int(top)))
    if fade < 1:
        lay = _fade(lay, fade)
    # 整本書的陰影
    shd = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    l0 = hg - (Wp if th > math.pi / 2 else 0) - pad
    ImageDraw.Draw(shd).rectangle([l0 + S * 0.015, top + S * 0.02, hg + Wp + pad + S * 0.015, top + BH + pad + S * 0.02],
                                   fill=(0, 0, 0, int(110 * fade)))
    shd = shd.resize((max(1, W // 4), max(1, H // 4)), Image.BILINEAR).filter(ImageFilter.GaussianBlur(max(1, S * 0.006)))
    im.alpha_composite(shd.resize((W, H), Image.BILINEAR))
    im.alpha_composite(lay)
    return _np(im)


# ================================================================ v3.24 幸運轉盤、百葉窗、地球儀
SCENES.update({
    "幸運轉盤": (4, "今天的幸運兒|抽中大獎啦|好運連連|{year} 幸運滿滿",
             "彩色幸運轉盤一圈圈轉、越轉越慢停在一格，燈泡閃閃，照片卡從轉盤彈出來，下面彩帶寫一句話"
             "（家人、朋友、抽獎、尾牙、生日；字：一張一句）"),
    "百葉窗": (4, "早安，今天天氣真好|窗外的風景|陽光灑進來|{year} 我們的日子",
            "溫暖的房間牆上一扇窗，百葉窗葉片轉開、窗外就是照片，陽光一條條照在牆上；換張葉片關上再打開"
            "（日常、家、早晨、旅行；字：一張一句）"),
    "地球儀": (4, "{places:台北|東京|首爾|巴黎}",
            "夜空裡一顆會轉的地球儀（金色支架），轉到一個地方停下、紅色圖釘插下去，照片從圖釘彈出來寫地名"
            "（旅行、出國、環島；字：一張一個地名，照片有 GPS 會自動換成拍攝的城市）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 幸運轉盤
_WHEEL_COLS = [(235, 70, 80), (250, 190, 50), (60, 170, 230), (120, 200, 90), (245, 130, 50), (170, 100, 220),
               (240, 100, 170), (40, 190, 170)]


@lru_cache(maxsize=4)
def _lucky_bg(W, H, cx, cy):
    """放射光芒背景（橘黃、從轉盤中心放射；快取，不透明 RGBA）。"""
    S = min(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    ang = np.arctan2(yy - cy, xx - cx)
    rr = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / max(W, H)
    ray = (np.sin(ang * 12) > 0).astype(np.float32)
    c1 = np.array((255, 176, 60), np.float32)
    c2 = np.array((255, 205, 90), np.float32)
    img = c1 * (1 - ray[..., None]) + c2 * ray[..., None]
    img *= (1.12 - rr * 0.75)[..., None]
    img = np.clip(img, 0, 255)
    im = Image.fromarray(img.astype(np.uint8)).convert("RGBA")
    # 小彩紙點點
    d = ImageDraw.Draw(im)
    rnd = random.Random(31)
    for _ in range(int(60 * max(W, H) / 1280) + 10):
        px, py = rnd.uniform(0, W), rnd.uniform(0, H)
        r = S * rnd.uniform(0.004, 0.009)
        col = _WHEEL_COLS[rnd.randrange(len(_WHEEL_COLS))]
        d.ellipse([px - r, py - r, px + r, py + r], fill=col + (230,))
    return im


@lru_cache(maxsize=4)
def _wheel_disk(D):
    """轉盤本體（RGBA，D×D）：8 格彩色扇形、白色分隔線、星星和數字、中間金色軸。不含外框燈泡。"""
    q = 2
    Dq = D * q
    im = Image.new("RGBA", (Dq, Dq), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = Dq / 2
    R = Dq / 2 - 1
    for k in range(8):
        a0 = -90 - 22.5 + k * 45
        d.pieslice([c - R, c - R, c + R, c + R], a0, a0 + 45, fill=_WHEEL_COLS[k] + (255,))
    for k in range(8):
        a = math.radians(-90 - 22.5 + k * 45)
        d.line([(c, c), (c + math.cos(a) * R, c + math.sin(a) * R)], fill=(255, 255, 255, 255), width=max(2, int(Dq * 0.008)))
    im = im.resize((D, D), Image.LANCZOS)
    labels = ["★", "1", "♥", "2", "★", "3", "♥", "4"]
    for k, lb in enumerate(labels):
        a = math.radians(-90 + k * 45)
        tx, ty = D / 2 + math.cos(a) * D * 0.33, D / 2 + math.sin(a) * D * 0.33
        lay = Image.new("RGBA", (int(D * 0.2), int(D * 0.2)), (0, 0, 0, 0))
        _text(lay, (lay.width / 2, lay.height / 2), lb, int(D * 0.09), fill=(255, 255, 255), kind="title",
              stroke=max(1, int(D * 0.006)), stroke_fill=(120, 60, 40), shadow=False)
        lay = lay.rotate(-math.degrees(a) - 90, resample=Image.BILINEAR)
        im.alpha_composite(lay, (int(tx - lay.width / 2), int(ty - lay.height / 2)))
    d = ImageDraw.Draw(im)
    h = D * 0.075
    d.ellipse([D / 2 - h * 1.25, D / 2 - h * 1.25, D / 2 + h * 1.25, D / 2 + h * 1.25], fill=(170, 120, 40, 255))
    d.ellipse([D / 2 - h, D / 2 - h, D / 2 + h, D / 2 + h], fill=(250, 210, 90, 255))
    d.ellipse([D / 2 - h * 0.5, D / 2 - h * 0.7, D / 2 - h * 0.05, D / 2 - h * 0.25], fill=(255, 245, 200, 200))
    return im


@lru_cache(maxsize=4)
def _wheel_rim(D):
    """轉盤外框（RGBA，(D*1.16)²）：紅色粗圈＋金邊。燈泡另外畫（會閃）。"""
    E = int(D * 1.16)
    im = Image.new("RGBA", (E * 2, E * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = E
    Ro, Ri = E - 2, D
    d.ellipse([c - Ro, c - Ro, c + Ro, c + Ro], fill=(200, 40, 50, 255))
    d.ellipse([c - Ro, c - Ro, c + Ro, c + Ro], outline=(250, 200, 80, 255), width=max(2, int(E * 0.025)))
    d.ellipse([c - Ri - 4, c - Ri - 4, c + Ri + 4, c + Ri + 4], fill=(250, 200, 80, 255))
    d.ellipse([c - Ri, c - Ri, c + Ri, c + Ri], fill=(0, 0, 0, 0))
    return im.resize((E, E), Image.LANCZOS)


def _pointer_img(sz):
    """轉盤上面的指針（往下的紅色水滴＋金邊）。"""
    im = Image.new("RGBA", (sz, int(sz * 1.3)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w = sz
    d.polygon([(w * 0.12, w * 0.42), (w * 0.88, w * 0.42), (w * 0.5, w * 1.25)], fill=(250, 200, 80, 255))
    d.ellipse([w * 0.06, w * 0.02, w * 0.94, w * 0.9], fill=(250, 200, 80, 255))
    d.polygon([(w * 0.2, w * 0.45), (w * 0.8, w * 0.45), (w * 0.5, w * 1.12)], fill=(215, 45, 55, 255))
    d.ellipse([w * 0.14, w * 0.1, w * 0.86, w * 0.82], fill=(215, 45, 55, 255))
    d.ellipse([w * 0.34, w * 0.28, w * 0.58, w * 0.52], fill=(255, 230, 230, 220))
    return im


@_sc("幸運轉盤")
def _lucky_wheel(x: Ctx):
    """幸運轉盤：轉盤轉很多圈越來越慢停下，指的那格亮一下，照片卡彈出來＋彩帶字；換張再轉。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["幸運轉盤"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    if land:
        D = int(H * 0.68)
        wc = (W * 0.29, H * 0.55)
        cc = (W * 0.725, H * 0.44)
        pw = int(min(W * 0.41, H * 0.64 * 4 / 3))
        ph = int(pw * 3 / 4)
    else:
        D = int(W * 0.66)
        wc = (W * 0.5, H * 0.75)
        cc = (W * 0.5, H * 0.25)
        pw = int(W * 0.72)
        ph = int(pw * 3 / 4)
    im = _lucky_bg(W, H, int(wc[0]), int(wc[1])).copy()
    t_spin = min(2.3, seg * 0.5)
    ps_ = lt / t_spin if t_spin > 0 else 1.0
    target = ((i * 3 + x.seed) % 8) * 45.0
    turns = 3 * 360.0
    p = 1 - (1 - min(1.0, ps_)) ** 3
    ang = (turns + target) * p                     # 轉盤往順時針轉
    # 外框與燈泡
    rim = _wheel_rim(D)
    _ac(im, rim, int(wc[0] - rim.width / 2), int(wc[1] - rim.height / 2))
    disk = _wheel_disk(D).rotate(-ang, resample=Image.BILINEAR)
    _ac(im, disk, int(wc[0] - D / 2), int(wc[1] - D / 2))
    d = _dr(im)
    Rb = D * 0.54
    nb = 16
    on = x.nb % 2 if ps_ >= 1 else int(lt * 8) % 2
    br = max(2, D * 0.022)
    for k in range(nb):
        a = math.radians(k * 360 / nb)
        bx, by = wc[0] + math.cos(a) * Rb, wc[1] + math.sin(a) * Rb
        lit = (k % 2) == on
        if lit:
            d.ellipse([bx - br * 1.9, by - br * 1.9, bx + br * 1.9, by + br * 1.9], fill=(255, 240, 150, 90))
        d.ellipse([bx - br, by - br, bx + br, by + br], fill=(255, 250, 210, 255) if lit else (200, 150, 80, 255))
    # 停下來：指到的那格閃亮
    stop = lt - t_spin
    if 0 <= stop < 0.6:
        g = (1 - stop / 0.6)
        hl = Image.new("RGBA", (D, D), (0, 0, 0, 0))
        ImageDraw.Draw(hl).pieslice([0, 0, D - 1, D - 1], -90 - 22.5, -90 + 22.5, fill=(255, 255, 255, int(150 * g)))
        _ac(im, hl, int(wc[0] - D / 2), int(wc[1] - D / 2))
    # 指針（轉的時候被釘子撥一下）
    psz = max(8, int(D * 0.16))
    pt = _pointer_img(psz)
    wob = 0.0
    if ps_ < 1:
        sp = (1 - min(1.0, ps_)) ** 2
        wob = math.sin(ang / 45 * math.pi * 2) * 14 * sp
    pt = pt.rotate(wob, resample=Image.BILINEAR, center=(pt.width / 2, pt.width * 0.45))
    _ac(im, pt, int(wc[0] - pt.width / 2), int(wc[1] - D / 2 - D * 0.1 - pt.width * 0.45))
    # 照片卡：停下後從轉盤彈到旁邊
    if stop > 0:
        a = min(1.0, stop / 0.55)
        sc = 0.15 + 0.85 * _back(a)
        cx = wc[0] + (cc[0] - wc[0]) * _out(a)
        cy = wc[1] + (cc[1] - wc[1]) * _out(a)
        t_out = min(0.4, seg * 0.1) if i < n - 1 else 0.0
        fade = 1.0
        if t_out and lt > seg - t_out:
            k = _e((lt - (seg - t_out)) / t_out)
            sc *= 1 - k * 0.6
            fade = 1 - k
        w_, h_ = max(6, int(pw * sc)), max(6, int(ph * sc))
        bd = max(2, int(S * 0.016 * sc))
        card = _card_img(x.img(i, w_, h_), bd, color=(255, 252, 240))
        if fade < 1:
            card = _fade(card, fade)
        if fade > 0.02:
            _drop(im, card, cx, cy, (math.sin(i * 1.7) * 4) * _out(a), shadow=0.5)
        # 彩帶字
        line = ps[i % len(ps)]
        ta = _out((stop - 0.35) / 0.4) * fade if stop > 0.35 else 0.0
        if ta > 0:
            bw = pw * 1.02
            bh = max(10, int(S * 0.1))
            by = cc[1] + ph / 2 + bd + bh * 0.75
            rib = Image.new("RGBA", (int(bw + bh), bh), (0, 0, 0, 0))
            rd = ImageDraw.Draw(rib)
            rd.polygon([(0, 0), (bh * 0.5, bh / 2), (0, bh), (bh * 0.9, bh), (bh * 0.9, 0)], fill=(170, 30, 40, 255))
            rd.polygon([(rib.width, 0), (rib.width - bh * 0.5, bh / 2), (rib.width, bh), (rib.width - bh * 0.9, bh),
                        (rib.width - bh * 0.9, 0)], fill=(170, 30, 40, 255))
            rd.rectangle([bh * 0.5, bh * 0.06, rib.width - bh * 0.5, bh * 0.94], fill=(225, 50, 60, 255))
            k_ = _k(line)
            fs = min(_fit(line, k_, bw * 0.84, bh * 0.62), int(S * 0.08))
            _text(rib, (rib.width / 2, bh / 2), line, fs, fill=(255, 235, 150), kind=k_, shadow=False)
            rs = 0.6 + 0.4 * ta
            rib = rib.resize((max(2, int(rib.width * rs)), max(2, int(rib.height * rs))), Image.BILINEAR)
            if ta < 1:
                rib = _fade(rib, ta)
            _ac(im, rib, int(cc[0] - rib.width / 2), int(by - rib.height / 2))
    return _np(im)


# -------- 百葉窗
@lru_cache(maxsize=4)
def _blinds_room(W, H, land):
    """米色牆＋白色窗框（窗戶挖空）＋窗台小盆栽（RGBA，快取）。回傳 (圖, 窗戶內框 (x0,y0,x1,y1))。"""
    S = min(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    base = np.array((236, 222, 200), np.float32)
    img = base * (1.05 - 0.12 * (yy / H))[..., None]
    img += (np.sin(yy / max(1, S * 0.004)) * 1.2)[..., None]
    img = np.clip(img, 0, 255)
    im = Image.fromarray(img.astype(np.uint8)).convert("RGBA")
    if land:
        wx0, wx1 = W * 0.1, W * 0.58
        wy0, wy1 = H * 0.1, H * 0.78
    else:
        wx0, wx1 = W * 0.08, W * 0.92
        wy0, wy1 = H * 0.07, H * 0.62
    fr = S * 0.035
    d = ImageDraw.Draw(im)
    # 窗框陰影
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rectangle([wx0 - fr + S * 0.012, wy0 - fr + S * 0.016, wx1 + fr + S * 0.012, wy1 + fr * 2.4 + S * 0.016],
                                 fill=(60, 40, 20, 90))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(max(1, S * 0.012))))
    d = ImageDraw.Draw(im)
    d.rectangle([wx0 - fr, wy0 - fr, wx1 + fr, wy1 + fr], fill=(250, 248, 244, 255))
    d.rectangle([wx0 - fr, wy0 - fr, wx1 + fr, wy0 - fr * 0.6], fill=(255, 255, 255, 255))
    # 窗台
    d.rectangle([wx0 - fr * 1.6, wy1 + fr * 0.6, wx1 + fr * 1.6, wy1 + fr * 1.6], fill=(245, 240, 232, 255))
    d.rectangle([wx0 - fr * 1.6, wy1 + fr * 1.45, wx1 + fr * 1.6, wy1 + fr * 1.8], fill=(205, 195, 180, 255))
    # 窗戶挖空（透明）
    hole = Image.new("L", (W, H), 255)
    ImageDraw.Draw(hole).rectangle([wx0, wy0, wx1, wy1], fill=0)
    a = np.minimum(np.asarray(im.getchannel("A")), np.asarray(hole))
    im.putalpha(Image.fromarray(a))
    return im, (int(wx0), int(wy0), int(wx1), int(wy1))


@lru_cache(maxsize=4)
def _pot_plant(sz):
    """窗台上的小盆栽（RGBA，sz×sz，底部中間是盆底）。"""
    q = 2
    Z = sz * q
    im = Image.new("RGBA", (Z, Z), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = Z / 2
    pot_t, pot_b = Z * 0.66, Z * 0.99
    leaves = [(-0.2, 0.42, 0.13, -30), (0.18, 0.38, 0.14, 25), (0.0, 0.26, 0.15, 0), (-0.28, 0.58, 0.11, -55),
              (0.27, 0.55, 0.11, 55), (-0.1, 0.5, 0.12, -10), (0.1, 0.5, 0.12, 12)]
    for k, (ox, oy, r, a) in enumerate(leaves):
        lay = Image.new("RGBA", (int(Z * r * 2.2), int(Z * r * 2.2)), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        w_, h_ = lay.size
        g = (60 + k * 10, 140 + (k % 3) * 18, 70 + k * 4)
        ld.ellipse([w_ * 0.28, 0, w_ * 0.72, h_], fill=g + (255,))
        ld.line([(w_ / 2, h_ * 0.1), (w_ / 2, h_ * 0.95)], fill=(40, 100, 50, 255), width=max(1, Z // 120))
        lay = lay.rotate(-a, resample=Image.BICUBIC, expand=True)
        im.alpha_composite(lay, (int(cx + ox * Z - lay.width / 2), int(oy * Z - lay.height / 2)))
    d = ImageDraw.Draw(im)
    d.polygon([(cx - Z * 0.2, pot_t), (cx + Z * 0.2, pot_t), (cx + Z * 0.15, pot_b), (cx - Z * 0.15, pot_b)], fill=(205, 110, 70, 255))
    d.rectangle([cx - Z * 0.23, pot_t - Z * 0.02, cx + Z * 0.23, pot_t + Z * 0.06], fill=(225, 130, 85, 255))
    d.polygon([(cx - Z * 0.2, pot_t + Z * 0.06), (cx - Z * 0.12, pot_t + Z * 0.06), (cx - Z * 0.09, pot_b), (cx - Z * 0.15, pot_b)],
              fill=(185, 95, 60, 255))
    return im.resize((sz, sz), Image.LANCZOS)


@_sc("百葉窗")
def _blinds(x: Ctx):
    """百葉窗：葉片轉開看到窗外的照片、陽光條紋照在牆上；換張時葉片轉回關上再打開。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["百葉窗"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    room, (x0, y0, x1, y1) = _blinds_room(W, H, land)
    ww, wh = x1 - x0, y1 - y0
    t_open = min(0.9, seg * 0.25)
    t_close = min(0.5, seg * 0.14) if i < n - 1 else 0.0
    if lt < t_open:
        op = _e(lt / t_open) if (i > 0 or lt > 0) else 0.0
    elif t_close and lt > seg - t_close:
        op = 1 - _e((lt - (seg - t_close)) / t_close)
    else:
        op = 1.0
    # 窗外：照片（慢慢推近）
    zoom = 1.0 + 0.06 * q
    pw_, ph_ = int(ww * zoom), int(wh * zoom)
    pic = x.img(i, pw_, ph_)
    ox, oy = (pw_ - ww) // 2, (ph_ - wh) // 2
    canvas = np.zeros((H, W, 3), np.uint8)
    canvas[y0:y1, x0:x1] = pic[oy:oy + wh, ox:ox + ww]
    im = Image.fromarray(canvas).convert("RGBA")
    # 陽光條紋照在牆上（照片外面）：斜的亮條
    im.alpha_composite(room)
    if op > 0.05:
        yy, xx = np.mgrid[0:H:2, 0:W:2].astype(np.float32)
        sl = S * 0.05
        u = ((yy - (xx - x0) * 0.45) / sl) % 1.0
        band = (u < 0.55).astype(np.float32)
        if land:
            reg = np.clip((xx - x1) / (S * 0.1), 0, 1) * np.clip((W - xx) / (S * 0.3), 0, 1) * np.clip((yy - y0) / (S * 0.3), 0, 1)
        else:
            reg = np.clip((yy - y1) / (S * 0.1), 0, 1) * np.clip((H - yy) / (S * 0.5), 0, 1)
        al = band * reg * 55 * op
        lay = np.zeros(al.shape + (4,), np.uint8)
        lay[..., 0], lay[..., 1], lay[..., 2] = 255, 236, 180
        lay[..., 3] = al.astype(np.uint8)
        L = Image.fromarray(lay, "RGBA").resize((W, H), Image.BILINEAR).filter(ImageFilter.GaussianBlur(max(1, S * 0.004)))
        im.alpha_composite(L)
    # 葉片
    d = _dr(im)
    nsl = max(6, int(wh / max(8, S * 0.045)))
    sh_ = wh / nsl
    vis = sh_ * (0.12 + 0.88 * (1 - op))            # 葉片看得到的高度（打開時變薄）
    for k in range(nsl):
        cy = y0 + sh_ * (k + 0.5)
        top, bot = cy - vis / 2, cy + vis / 2
        shade = int(240 - 30 * op)
        d.rectangle([x0, top, x1, bot], fill=(shade, shade - 4, shade - 12, 255))
        d.rectangle([x0, bot - max(1, vis * 0.18), x1, bot], fill=(shade - 40, shade - 44, shade - 52, 255))
    # 拉繩與上面的盒子
    d.rectangle([x0 - S * 0.01, y0 - S * 0.012, x1 + S * 0.01, y0 + S * 0.025], fill=(248, 246, 240, 255))
    d.rectangle([x0 - S * 0.01, y0 + S * 0.02, x1 + S * 0.01, y0 + S * 0.026], fill=(210, 205, 195, 255))
    for cxr in (x0 + ww * 0.25, x0 + ww * 0.75):
        d.line([(cxr, y0), (cxr, y1)], fill=(225, 220, 210, 160), width=max(1, int(S * 0.003)))
    cx_ = x1 - ww * 0.06
    cl = wh * 0.75 + math.sin(lt * 2.5) * S * 0.004
    d.line([(cx_, y0 + S * 0.02), (cx_, y0 + cl)], fill=(200, 195, 185, 255), width=max(1, int(S * 0.004)))
    tr = S * 0.012
    d.ellipse([cx_ - tr, y0 + cl - tr * 0.4, cx_ + tr, y0 + cl + tr * 1.8], fill=(240, 236, 228, 255),
              outline=(190, 185, 175, 255))
    # 窗台上的小盆栽（在葉片前面）
    pz = max(8, int(S * 0.17))
    pl = _pot_plant(pz)
    fr = S * 0.035
    _ac(im, pl, int(x0 + ww * 0.1 - pz / 2), int(y1 + fr * 1.0 - pz))
    # 一句話
    line = ps[i % len(ps)]
    ta = _out((lt - t_open * 0.7) / 0.5) if lt > t_open * 0.7 else 0.0
    if t_close and lt > seg - t_close:
        ta *= op
    if ta > 0:
        k_ = _k(line, "hand")
        if land:
            fs = min(_fit(line, k_, W * 0.3, H * 0.12), int(S * 0.1))
            # 太長就分兩行
            if fs < S * 0.06 and len(line) > 6:
                h_ = len(line) // 2
                for sep in ("，", ",", " ", "、"):
                    if sep in line.strip(sep):
                        h_ = line.index(sep) + 1
                        break
                for j, sub in enumerate((line[:h_].strip(" ，,、"), line[h_:].strip())):
                    fs2 = min(_fit(sub, k_, W * 0.3, H * 0.12), int(S * 0.1))
                    _text(im, (W * 0.79, H * 0.4 + j * fs2 * 1.3 + (1 - ta) * S * 0.03), sub, fs2, fill=(90, 60, 40),
                          kind=k_, alpha=int(255 * ta))
            else:
                _text(im, (W * 0.79, H * 0.45 + (1 - ta) * S * 0.03), line, fs, fill=(90, 60, 40), kind=k_, alpha=int(255 * ta))
            d = _dr(im)
            d.line([(W * 0.69, H * 0.58), (W * 0.89, H * 0.58)], fill=(190, 150, 110, int(200 * ta)), width=max(1, int(S * 0.004)))
        else:
            fs = min(_fit(line, k_, W * 0.84, H * 0.07), int(S * 0.11))
            _text(im, (W * 0.5, H * 0.79 + (1 - ta) * S * 0.03), line, fs, fill=(90, 60, 40), kind=k_, alpha=int(255 * ta))
    return _np(im)


# -------- 地球儀
@lru_cache(maxsize=2)
def _globe_tex(Th=256):
    """地球貼圖（equirect，Th×2Th，RGB）：程式算的大陸（週期函數，左右接得起來）、海洋、極地冰帽。"""
    Tw = Th * 2
    lat = np.linspace(math.pi / 2, -math.pi / 2, Th, dtype=np.float32)[:, None]
    lon = np.linspace(0, 2 * math.pi, Tw, endpoint=False, dtype=np.float32)[None, :]
    rnd = np.random.default_rng(77)
    f = np.zeros((Th, Tw), np.float32)
    for k in range(14):
        a = rnd.integers(1, 5)
        b = rnd.uniform(1, 4.5)
        ph1, ph2 = rnd.uniform(0, 6.28, 2)
        f += np.sin(a * lon + ph1 + np.sin(b * lat + ph2) * 1.3) * np.cos(b * lat + ph2) / (1 + 0.25 * k)
    f = f / np.abs(f).max()
    for k in range(10):                                  # 細一點的海岸線
        a = int(rnd.integers(5, 14))
        b = rnd.uniform(5, 12)
        ph1, ph2 = rnd.uniform(0, 6.28, 2)
        f += np.sin(a * lon + ph1) * np.sin(b * lat + ph2) * 0.06
    land = f > 0.12
    ocean = np.array((40, 110, 190), np.float32) * (0.85 + 0.15 * np.cos(lat * 2))[..., None]
    deep = np.clip((0.12 - f) * 1.6, 0, 1)[..., None]
    ocean = ocean * (1 - deep * 0.35)
    g = np.clip((f - 0.12) * 2.5, 0, 1)[..., None]
    lc = np.array((95, 160, 85), np.float32) * (1 - g) + np.array((170, 150, 95), np.float32) * g
    img = np.where(land[..., None], lc, ocean)
    ice = np.clip((np.abs(lat) - 1.18) / 0.12, 0, 1)
    img = img * (1 - ice[..., None]) + np.array((240, 245, 250), np.float32) * ice[..., None]
    # 經緯線
    for la in range(-60, 61, 30):
        r = int((90 - la) / 180 * (Th - 1))
        img[r, :] = img[r, :] * 0.7 + 255 * 0.3
    for lo in range(0, 360, 30):
        c = int(lo / 360 * Tw)
        img[:, c] = img[:, c] * 0.7 + 255 * 0.3
    return np.clip(img, 0, 255).astype(np.uint8)


@lru_cache(maxsize=4)
def _globe_maps(D, Th=256):
    """地球儀正射投影：每個像素對到貼圖的 (經度像素, 緯度像素)、亮暗（左上打光）、圓形遮罩。地軸傾斜 18°。"""
    Tw = Th * 2
    yy, xx = np.mgrid[0:D, 0:D].astype(np.float32)
    nx = (xx + 0.5 - D / 2) / (D / 2)
    ny = (yy + 0.5 - D / 2) / (D / 2)
    rr = nx * nx + ny * ny
    inside = rr <= 1.0
    nz = np.sqrt(np.clip(1 - rr, 0, 1))
    tl = math.radians(18)
    # 把畫面座標轉回地球座標（繞 z 軸轉傾斜）
    X = nx * math.cos(tl) + ny * math.sin(tl)
    Y = -nx * math.sin(tl) + ny * math.cos(tl)
    lat = np.arcsin(np.clip(-Y, -1, 1))
    lon = np.arctan2(X, nz)
    mx = ((lon / (2 * math.pi)) % 1.0) * Tw
    my = (0.5 - lat / math.pi) * (Th - 1)
    L = np.array((-0.45, -0.5, 0.74), np.float32)
    L /= np.linalg.norm(L)
    lam = np.clip(nx * L[0] + ny * L[1] + nz * L[2], 0, 1)
    shade = (0.35 + 0.75 * lam)
    spec = np.clip(lam, 0, 1) ** 60 * 40
    edge = np.clip((1 - np.sqrt(rr)) * D * 0.5, 0, 1)            # 邊緣反鋸齒
    alpha = (edge * inside * 255).astype(np.uint8)
    return mx.astype(np.float32), my.astype(np.float32), shade.astype(np.float32), spec.astype(np.float32), alpha


@lru_cache(maxsize=4)
def _globe_night(W, H):
    """深藍夜空＋星星（不透明 RGBA，快取）。"""
    S = min(W, H)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    img = np.array((14, 22, 52), np.float32) * (1 - yy) + np.array((40, 30, 70), np.float32) * yy
    img = np.repeat(img, W, 1)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    rnd = random.Random(5)
    for _ in range(int(140 * W * H / (1280 * 720)) + 20):
        px, py = rnd.uniform(0, W), rnd.uniform(0, H)
        r = S * rnd.uniform(0.0008, 0.0025)
        v = rnd.randint(150, 255)
        d.ellipse([px - r, py - r, px + r, py + r], fill=(v, v, min(255, v + 20), 255))
    return im


def _globe_img(D, rot):
    """轉到 rot（0~1 圈）的地球儀圓球（RGBA，D×D）。"""
    tex = _globe_tex()
    mx, my, shade, spec, alpha = _globe_maps(D)
    Tw = tex.shape[1]
    mxr = (mx + rot * Tw) % Tw
    img = cv2.remap(tex, mxr, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
    img = np.clip(img.astype(np.float32) * shade[..., None] + spec[..., None], 0, 255).astype(np.uint8)
    return Image.fromarray(np.dstack([img, alpha]), "RGBA")


@_sc("地球儀")
def _globe(x: Ctx):
    """地球儀：轉到一個地方停下、紅色圖釘插下去，照片卡從圖釘彈出來＋地名。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["地球儀"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _globe_night(W, H).copy()
    if land:
        D = int(H * 0.7)
        gc = (W * 0.32, H * 0.5)
        cc = (W * 0.7, H * 0.42)
        pw = int(min(W * 0.4, H * 0.58 * 4 / 3))
    else:
        D = int(W * 0.72)
        gc = (W * 0.5, H * 0.7)
        cc = (W * 0.5, H * 0.235)
        pw = int(W * 0.76)
    ph = int(pw * 3 / 4)
    # 光暈
    glow = _glow_sprite(int(D * 0.75), (90, 140, 255))
    _ac(im, glow, int(gc[0] - glow.width / 2), int(gc[1] - glow.height / 2))
    # 轉動：每張停在不同地方
    t_spin = min(1.6, seg * 0.38)
    stops = [((k * 0.37 + x.seed * 0.013) % 1.0) for k in range(n + 1)]
    r0 = stops[i - 1] - 1 if i > 0 else stops[0] - 0.6
    r1 = stops[i]
    while r1 < r0 + 0.25:
        r1 += 1
    sp = _e(lt / t_spin) if lt < t_spin else 1.0
    rot = r0 + (r1 - r0) * sp
    # 支架：後面的金色半圈
    ring = Image.new("RGBA", (int(D * 1.3), int(D * 1.3)), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    rc = ring.width / 2
    rw = max(2, int(D * 0.03))
    rd.arc([rc - D * 0.58, rc - D * 0.58, rc + D * 0.58, rc + D * 0.58], 0, 360, fill=(200, 160, 70, 255), width=rw)
    rd.arc([rc - D * 0.58 + rw * 0.3, rc - D * 0.58 + rw * 0.3, rc + D * 0.58 - rw * 0.3, rc + D * 0.58 - rw * 0.3],
           200, 300, fill=(255, 225, 140, 255), width=max(1, rw // 3))
    ring = ring.rotate(-18, resample=Image.BILINEAR)
    # 底座
    d = _dr(im)
    by = gc[1] + D * 0.6
    d.rectangle([gc[0] - D * 0.025, gc[1] + D * 0.5, gc[0] + D * 0.025, by], fill=(170, 130, 60, 255))
    d.ellipse([gc[0] - D * 0.26, by - D * 0.045, gc[0] + D * 0.26, by + D * 0.06], fill=(120, 80, 40, 255))
    d.ellipse([gc[0] - D * 0.26, by - D * 0.07, gc[0] + D * 0.26, by + D * 0.035], fill=(190, 145, 70, 255))
    ball = _globe_img(D, rot)
    _ac(im, ball, int(gc[0] - D / 2), int(gc[1] - D / 2))
    _ac(im, ring, int(gc[0] - ring.width / 2), int(gc[1] - ring.height / 2))
    # 圖釘（插在正面偏左上）
    pin_x, pin_y = gc[0] - D * 0.08, gc[1] - D * 0.1
    stop = lt - t_spin
    t_out = min(0.45, seg * 0.12) if i < n - 1 else 0.0
    fade = 1.0
    if t_out and lt > seg - t_out:
        fade = 1 - _e((lt - (seg - t_out)) / t_out)
    if stop > 0:
        a = min(1.0, stop / 0.35)
        drop = (1 - _out(a)) * S * 0.25
        pr = max(3, D * 0.035)
        d = _dr(im)
        # 插下去的小陰影與波紋
        if a >= 1:
            rp = min(1.0, (stop - 0.35) / 0.5)
            if rp < 1:
                rr_ = pr * (1 + rp * 3)
                d.ellipse([pin_x - rr_, pin_y - rr_ * 0.5, pin_x + rr_, pin_y + rr_ * 0.5], outline=(255, 240, 200, int(200 * (1 - rp))),
                          width=max(1, int(pr * 0.3)))
        al = int(255 * fade)
        hx, hy = pin_x + pr * 0.6, pin_y - pr * 2.4 - drop
        d.line([(pin_x, pin_y - drop), (hx, hy)], fill=(220, 220, 225, al), width=max(1, int(pr * 0.3)))
        d.ellipse([hx - pr, hy - pr, hx + pr, hy + pr], fill=(220, 40, 50, al))
        d.ellipse([hx - pr * 0.55, hy - pr * 0.6, hx - pr * 0.05, hy - pr * 0.15], fill=(255, 190, 190, al))
        # 照片卡彈出來
        if stop > 0.3:
            b = min(1.0, (stop - 0.3) / 0.5)
            sc = 0.1 + 0.9 * _back(b)
            cx = hx + (cc[0] - hx) * _out(b)
            cy = hy + (cc[1] - hy) * _out(b)
            # 虛線連到圖釘
            if b > 0.3 and fade > 0.05:
                d = _dr(im)
                steps = 24
                mxp, myp = (hx + cx) / 2, min(hy, cy) - S * 0.08
                for k in range(0, steps, 2):
                    t0, t1 = k / steps, (k + 1) / steps
                    pts = []
                    for tq in (t0, t1):
                        qx = (1 - tq) ** 2 * hx + 2 * (1 - tq) * tq * mxp + tq ** 2 * cx
                        qy = (1 - tq) ** 2 * hy + 2 * (1 - tq) * tq * myp + tq ** 2 * cy
                        pts.append((qx, qy))
                    d.line(pts, fill=(255, 230, 150, int(200 * fade)), width=max(1, int(S * 0.004)))
            w_, h_ = max(6, int(pw * sc)), max(6, int(ph * sc))
            bd = max(2, int(S * 0.014 * sc))
            card = _card_img(x.img(i, w_, h_), bd, bottom=int(bd * 6.5), color=(255, 253, 246))
            line = ps[i % len(ps)]
            if sc > 0.5:
                k_ = _k(line, "hand")
                fs = min(_fit(line, k_, card.width * 0.86, bd * 4.8), int(S * 0.09))
                _text(card, (card.width / 2, h_ + bd + bd * 3.25), line, fs, fill=(60, 50, 45), kind=k_, shadow=False)
            if fade < 1:
                card = _fade(card, fade)
            if fade > 0.02:
                _drop(im, card, cx, cy, math.sin(i * 2.3) * 4 * _out(b), shadow=0.5)
    return _np(im)


# ================================================================ v3.25 氣球照片、時光膠囊
SCENES.update({
    "氣球照片": (4, "生日快樂|一起長大|願望都實現|{year} 飛呀飛",
             "藍天白雲，一串彩色氣球綁著照片慢慢飛上來、輕輕搖擺，到中間停一下再飛走，下面一句話"
             "（生日、孩子、畢業、祝福；字：一張一句）"),
    "時光膠囊": (4, "封存於 {year}|那年的我們|好久不見|未來的自己 你好",
             "草地上挖出一個鐵盒時光膠囊，蓋子打開冒出金光，照片一張張飛出來，鐵盒上貼著標籤"
             "（回憶、年度回顧、畢業、成長；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 氣球照片
@lru_cache(maxsize=4)
def _bal2_sky(W, H):
    """淺藍天空＋幾朵白雲（不透明 RGBA，快取）。"""
    S = min(W, H)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    img = np.array((110, 175, 240), np.float32) * (1 - yy) + np.array((205, 230, 250), np.float32) * yy
    im = Image.fromarray(np.clip(np.repeat(img, W, 1), 0, 255).astype(np.uint8)).convert("RGBA")
    rnd = random.Random(12)
    cl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(cl)
    for _ in range(5 if W >= H else 4):
        cx, cy = rnd.uniform(0, W), rnd.uniform(H * 0.05, H * 0.9)
        r = S * rnd.uniform(0.06, 0.1)
        for k in range(5):
            ox, oy = (k - 2) * r * 0.75, -math.sin(k / 4 * math.pi) * r * 0.5
            rr = r * (0.7 + 0.3 * math.sin(k / 4 * math.pi))
            d.ellipse([cx + ox - rr, cy + oy - rr, cx + ox + rr, cy + oy + rr * 0.8], fill=(255, 255, 255, 200))
    im.alpha_composite(cl.filter(ImageFilter.GaussianBlur(max(1, S * 0.006))))
    return im


_BAL2_COLS = [(240, 80, 90), (255, 190, 60), (80, 170, 240), (130, 210, 110), (200, 120, 230), (255, 140, 180)]


@lru_cache(maxsize=24)
def _bal2_img(r, col):
    """一顆氣球（RGBA，寬 2r、高 2.6r）：有亮點和綁口。"""
    w, h = int(r * 2), int(r * 2.6)
    q = 2
    im = Image.new("RGBA", (w * q, h * q), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    R = r * q
    dark = tuple(int(v * 0.78) for v in col)
    d.ellipse([0, 0, R * 2, R * 2.3], fill=dark + (255,))
    d.ellipse([R * 0.08, R * 0.04, R * 1.88, R * 2.18], fill=col + (255,))
    d.ellipse([R * 0.4, R * 0.3, R * 0.85, R * 0.95], fill=(255, 255, 255, 120))
    d.polygon([(R * 0.85, R * 2.28), (R * 1.15, R * 2.28), (R * 1.0, R * 2.15)], fill=dark + (255,))
    d.polygon([(R * 0.88, R * 2.42), (R * 1.12, R * 2.42), (R * 1.0, R * 2.26)], fill=dark + (255,))
    return im.resize((w, h), Image.LANCZOS)


@_sc("氣球照片")
def _balloon_photo(x: Ctx):
    """一串氣球綁著照片從下面飛上來、搖擺，停在中間一下，再往上飛走；下一張接著上來。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["氣球照片"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _bal2_sky(W, H).copy()
    if land:
        pw = int(min(W * 0.36, H * 0.42 * 4 / 3))
        cx0 = W * 0.42
        tx, ty = W * 0.8, H * 0.6
    else:
        pw = int(W * 0.66)
        cx0 = W * 0.5
        tx, ty = W * 0.5, H * 0.86
    ph = int(pw * 3 / 4)
    rB = S * 0.065
    t_in = min(1.2, seg * 0.3)
    t_out = min(1.0, seg * 0.25) if i < n - 1 else 0.0
    rest_y = H * 0.66 if land else H * 0.52

    def bunch(k, cy, sway, a=1.0):
        """第 k 張的氣球串：照片卡中心 (cx, cy)。"""
        cx = cx0 + math.sin(x.lt * 1.3 + k) * S * 0.015
        top = cy - ph / 2 - S * 0.012
        knot = (cx, top - S * 0.1)
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        offs = [(-1.6, -0.25), (0.0, -0.55), (1.6, -0.2), (-0.8, 0.35), (0.85, 0.3)]
        bals = []
        for j, (ox, oy) in enumerate(offs):
            bx = knot[0] + ox * rB * 1.15 + math.sin(x.lt * 1.7 + j * 1.3) * rB * 0.12 + sway * rB * 0.3
            by = knot[1] - rB * 2.3 + oy * rB * 1.6
            bals.append((bx, by, _BAL2_COLS[(j + k * 2 + x.seed) % len(_BAL2_COLS)]))
        for bx, by, col in bals:
            ld.line([(bx, by + rB * 1.3), knot], fill=(250, 250, 250, 230), width=max(1, int(S * 0.0025)))
        for lx in (cx - pw * 0.3, cx + pw * 0.3):
            ld.line([knot, (lx, top)], fill=(250, 250, 250, 230), width=max(1, int(S * 0.003)))
        for bx, by, col in sorted(bals, key=lambda b: b[1]):
            bi = _bal2_img(int(rB), col)
            _ac(lay, bi, int(bx - bi.width / 2), int(by - rB * 1.15))
        ld.ellipse([knot[0] - S * 0.006, knot[1] - S * 0.006, knot[0] + S * 0.006, knot[1] + S * 0.006], fill=(250, 90, 110, 255))
        if a < 1:
            lay = _fade(lay, a)
        im.alpha_composite(lay)
        bd = max(2, int(S * 0.014))
        card = _card_img(x.img(k, pw, ph), bd, color=(255, 253, 246))
        if a < 1:
            card = _fade(card, a)
        _drop(im, card, cx, cy, sway * 3, shadow=0.35)

    # 上一張還在往上飛走（這張剛上來時）
    if i > 0 and lt < t_in * 0.8:
        p0 = lt / (t_in * 0.8)
        bunch(i - 1, rest_y - _e(p0) * H * 1.2 - (H * 0.08 if t_out else 0), math.sin(x.lt * 1.1 + i), 1.0)
    # 這一張
    if lt < t_in:
        cy = rest_y + (1 - _out(lt / t_in)) * H * 1.05
    elif t_out and lt > seg - t_out:
        cy = rest_y - _e((lt - (seg - t_out)) / t_out) * H * 0.08
    else:
        cy = rest_y + math.sin((lt - t_in) * 1.6) * S * 0.01
    bunch(i, cy, math.sin(x.lt * 1.1 + i + 1), 1.0)
    # 一句話
    line = ps[i % len(ps)]
    ta = _out((lt - t_in * 0.8) / 0.5) if lt > t_in * 0.8 else 0.0
    if t_out and lt > seg - t_out:
        ta *= 1 - _e((lt - (seg - t_out)) / t_out)
    if ta > 0:
        k_ = _k(line, "round")
        if land:
            fs = min(_fit(line, k_, W * 0.32, H * 0.14), int(S * 0.11))
        else:
            fs = min(_fit(line, k_, W * 0.86, H * 0.07), int(S * 0.12))
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 255, 255), kind=k_,
              stroke=max(2, fs // 12), stroke_fill=(230, 90, 120), alpha=int(255 * ta))
    return _np(im)


# -------- 時光膠囊
@lru_cache(maxsize=4)
def _tcap_bg(W, H, land):
    """傍晚天空＋草地＋挖開的土坑（不透明 RGBA，快取）。回傳 (圖, 鐵盒中心, 鐵盒寬)。"""
    S = min(W, H)
    gy = H * (0.6 if land else 0.66)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    sky = np.array((250, 200, 150), np.float32) * (1 - yy) + np.array((255, 230, 190), np.float32) * yy
    img = np.repeat(sky, W, 1)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    # 遠山
    pts = [(0, gy)]
    for k in range(13):
        pts.append((W * k / 12, gy - S * (0.08 + 0.05 * math.sin(k * 1.7))))
    pts.append((W, gy))
    d.polygon(pts, fill=(170, 160, 150, 255))
    # 草地
    g = np.linspace(0, 1, int(H - gy) + 1, dtype=np.float32)[:, None, None]
    grass = np.array((120, 170, 80), np.float32) * (1 - g) + np.array((80, 130, 55), np.float32) * g
    gr = Image.fromarray(np.clip(np.repeat(grass, W, 1), 0, 255).astype(np.uint8)).convert("RGBA")
    im.alpha_composite(gr, (0, int(gy)))
    d = ImageDraw.Draw(im)
    rnd = random.Random(3)
    for _ in range(int(W * 0.25)):
        bx = rnd.uniform(0, W)
        by = rnd.uniform(gy, H)
        L = S * rnd.uniform(0.008, 0.02)
        d.line([(bx, by), (bx + rnd.uniform(-0.3, 0.3) * L, by - L)], fill=(70, 130, 50, 255), width=max(1, int(S * 0.002)))
    bw = S * (0.48 if land else 0.48)
    bc = (W * (0.27 if land else 0.5), H * (0.8 if land else 0.86))
    # 土坑
    d.ellipse([bc[0] - bw * 0.75, bc[1] - bw * 0.22, bc[0] + bw * 0.75, bc[1] + bw * 0.3], fill=(110, 75, 45, 255))
    d.ellipse([bc[0] - bw * 0.62, bc[1] - bw * 0.15, bc[0] + bw * 0.62, bc[1] + bw * 0.22], fill=(80, 52, 32, 255))
    # 鏟子插在旁邊
    sx = bc[0] + bw * 0.95 if land else bc[0] - bw * 0.85
    d.line([(sx, bc[1] - bw * 0.85), (sx, bc[1] - bw * 0.05)], fill=(140, 100, 60, 255), width=max(2, int(S * 0.012)))
    d.rectangle([sx - S * 0.03, bc[1] - bw * 0.9, sx + S * 0.03, bc[1] - bw * 0.85], fill=(120, 85, 50, 255))
    d.polygon([(sx - S * 0.035, bc[1] - bw * 0.07), (sx + S * 0.035, bc[1] - bw * 0.07), (sx + S * 0.03, bc[1] + bw * 0.1),
               (sx, bc[1] + bw * 0.16), (sx - S * 0.03, bc[1] + bw * 0.1)], fill=(170, 175, 185, 255))
    return im, bc, bw


def _tin_box(bw, label, open_):
    """鐵盒（RGBA）：盒身＋標籤；open_ 0~1 蓋子往上掀。回傳 (圖, 盒口中心 y 在圖裡的位置)。"""
    w = int(bw)
    h = int(bw * 0.62)
    lid_h = int(bw * 0.16)
    L = int(bw * 0.6) + lid_h
    W_, H_ = int(w * 1.3), h + L
    im = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ox = (W_ - w) // 2
    by0 = H_ - h
    # 打開的蓋子：鉸鏈在後面，從正面看是一片立在盒口後面的蓋子內面（越開越高）
    if open_ > 0:
        pnl = int(bw * 0.34 * min(1.15, open_))
        x0_, x1_ = ox - w * 0.03, ox + w * 1.03
        d.rounded_rectangle([x0_, by0 - pnl - lid_h * 0.5, x1_, by0 + 2], radius=max(2, lid_h // 3), fill=(205, 140, 70, 255))
        d.rectangle([x0_ + w * 0.05, by0 - pnl - lid_h * 0.5 + lid_h * 0.45, x1_ - w * 0.05, by0], fill=(150, 95, 50, 255))
        d.rectangle([x0_ + w * 0.05, by0 - pnl - lid_h * 0.5 + lid_h * 0.45, x1_ - w * 0.05, by0 - pnl * 0.7],
                    fill=(170, 110, 60, 255))
    # 盒身（金屬漸層）
    body = np.zeros((h, w, 4), np.uint8)
    gx = np.linspace(-1, 1, w, dtype=np.float32)
    v = 150 + 70 * np.exp(-((gx + 0.35) / 0.3) ** 2) - 40 * gx ** 2
    body[..., 0] = np.clip(v * 0.95, 0, 255)[None, :]
    body[..., 1] = np.clip(v * 0.6, 0, 255)[None, :]
    body[..., 2] = np.clip(v * 0.35, 0, 255)[None, :]
    body[..., 3] = 255
    bi = Image.fromarray(body, "RGBA")
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], radius=max(2, w // 18), fill=255)
    bi.putalpha(m)
    im.alpha_composite(bi, (ox, by0))
    # 盒口裡面暗、發光
    if open_ > 0:
        d.rectangle([ox + w * 0.03, by0 - max(1, int(bw * 0.02)), ox + w * 0.97, by0 + max(2, int(bw * 0.04))], fill=(60, 35, 20, 255))
    # 標籤
    lw, lh = w * 0.62, h * 0.42
    lx, ly = ox + (w - lw) / 2, by0 + h * 0.3
    d.rectangle([lx, ly, lx + lw, ly + lh], fill=(250, 240, 215, 255))
    d.rectangle([lx + lw * 0.04, ly + lh * 0.08, lx + lw * 0.96, ly + lh * 0.92], outline=(190, 150, 100, 255), width=max(1, int(bw * 0.006)))
    k_ = _k(label, "hand")
    fs = min(_fit(label, k_, lw * 0.86, lh * 0.6), int(bw * 0.12))
    _text(im, (lx + lw / 2, ly + lh / 2), label, fs, fill=(90, 60, 40), kind=k_, shadow=False)
    # 關著的蓋子
    if open_ <= 0:
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([ox - w * 0.03, by0 - lid_h, ox + w * 1.03, by0 + lid_h * 0.3], radius=max(2, lid_h // 3),
                            fill=(205, 140, 70, 255))
        d.rectangle([ox + w * 0.02, by0 - lid_h * 0.8, ox + w * 0.98, by0 - lid_h * 0.62], fill=(240, 190, 120, 255))
    return im, by0


@_sc("時光膠囊")
def _time_capsule(x: Ctx):
    """草地上的鐵盒時光膠囊：一開始蓋子掀開冒金光，照片一張張從盒子裡飛出來變大，看完飛到旁邊排好。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["時光膠囊"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    bg, bc, bw = _tcap_bg(W, H, land)
    im = bg.copy()
    t_open = min(1.2, x.dur * 0.1)
    op = _back(min(1.0, x.lt / t_open), 1.2) if x.lt < t_open else 1.0
    label = "TIME CAPSULE"
    box, mouth = _tin_box(bw, label, max(0.0, op))
    bx0 = int(bc[0] - box.width / 2)
    by0 = int(bc[1] + bw * 0.12 - box.height)
    _ac(im, box, bx0, by0)
    mouth_y = by0 + mouth
    # 光芒（盒子打開後）
    if op > 0.2:
        g = min(1.0, (op - 0.2) / 0.5)
        pulse = 0.85 + 0.15 * math.sin(x.lt * 3)
        gl = _glow_sprite(int(bw * 0.9 * pulse), (255, 220, 120))
        gl = _fade(gl, g * 0.9)
        _ac(im, gl, int(bc[0] - gl.width / 2), int(mouth_y - gl.height / 2))
        # 光束
        rays = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        rd = ImageDraw.Draw(rays)
        oy = mouth_y
        for k in range(7):
            a = math.radians(-90 + (k - 3) * 14 + math.sin(x.lt * 0.8 + k) * 3)
            L = S * 0.9
            ww = math.radians(3.5)
            rd.polygon([(bc[0], oy), (bc[0] + math.cos(a - ww) * L, oy + math.sin(a - ww) * L),
                        (bc[0] + math.cos(a + ww) * L, oy + math.sin(a + ww) * L)], fill=(255, 235, 160, int(50 * g)))
        im.alpha_composite(rays.filter(ImageFilter.GaussianBlur(max(1, S * 0.01))))
    # 已經看過的照片：小小的排在旁邊（最多 3 張）
    if land:
        pw = int(min(W * 0.4, H * 0.56 * 4 / 3))
        cc = (W * 0.68, H * 0.42)
        slots = [(W * 0.08 + k * W * 0.11, H * 0.16, (k - 1) * 6.0) for k in range(3)]
        tx, ty = W * 0.68, H * 0.86
    else:
        pw = int(W * 0.74)
        cc = (W * 0.5, H * 0.3)
        slots = [(W * 0.2 + k * W * 0.3, H * 0.08, (k - 1) * 6.0) for k in range(3)]
        tx, ty = W * 0.5, H * 0.54
    ph = int(pw * 3 / 4)
    osc = 0.3
    bd = max(2, int(S * 0.014))
    for j, k in enumerate(range(max(0, i - 3), i)):
        sx_, sy_, sa_ = slots[k % 3]
        if k == i - 1 and lt < 0.6:
            p_ = _e(lt / 0.6)
            cx_ = cc[0] + (sx_ - cc[0]) * p_
            cy_ = cc[1] + (sy_ - cc[1]) * p_
            s_ = 1 + (osc - 1) * p_
            a_ = sa_ * p_
        else:
            cx_, cy_, s_, a_ = sx_, sy_, osc, sa_
        w_, h_ = max(6, int(pw * s_)), max(6, int(ph * s_))
        _drop(im, _card_img(x.img(k, w_, h_), max(2, int(bd * s_)), color=(255, 250, 238)), cx_, cy_, a_, shadow=0.4)
    # 這一張：從盒子裡飛出來
    start = t_open * 0.7 if i == 0 else 0.15
    if lt > start:
        a = min(1.0, (lt - start) / 0.7)
        sc = 0.12 + 0.88 * _out(a)
        cx = bc[0] + (cc[0] - bc[0]) * _out(a)
        cy = mouth_y + (cc[1] - mouth_y) * _out(a) - math.sin(a * math.pi) * S * 0.08
        w_, h_ = max(6, int(pw * sc)), max(6, int(ph * sc))
        card = _card_img(x.img(i, w_, h_), max(2, int(bd * sc)), color=(255, 250, 238))
        _drop(im, card, cx, cy, (1 - a) * 25 + math.sin(i * 1.9) * 3, shadow=0.45)
        line = ps[i % len(ps)]
        ta = _out((lt - start - 0.5) / 0.45) if lt > start + 0.5 else 0.0
        if ta > 0:
            k_ = _k(line, "hand")
            fs = min(_fit(line, k_, (W * 0.5 if land else W * 0.86), H * (0.1 if land else 0.06)), int(S * 0.1))
            _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 255, 255), kind=k_,
                  stroke=max(2, fs // 12), stroke_fill=(120, 70, 30), alpha=int(255 * ta))
    return _np(im)


# ================================================================ v3.26 電腦桌面、檔案抽屜
SCENES.update({
    "電腦桌面": (4, "我的照片|那年夏天|最好的朋友|{year} 存檔完成",
             "懷舊電腦桌面：滑鼠游標移過去點兩下，一個個視窗跳出來打開照片，標題列寫檔名、下面狀態列一句話，"
             "下方工作列有開始鈕和年份（懷舊、搞笑、年度回顧；字：一張一句）"),
    "檔案抽屜": (4, "{year} 春|{year} 夏|{year} 秋|{year} 冬",
             "木頭檔案櫃的抽屜一格格拉開，照片從檔案夾裡抽出來變大、迴紋針夾著，看完收回去關上抽屜，抽屜標籤寫一句話"
             "（年度回顧、成長、整理回憶；字：一張一句，也是抽屜標籤）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 電腦桌面
_PC_GRAY = (198, 198, 198)


def _pc_bevel(d, box, raised=True, w=2):
    """懷舊立體框：左上亮、右下暗。"""
    x0, y0, x1, y1 = [int(v) for v in box]
    hi, lo = ((255, 255, 255, 255), (90, 90, 90, 255)) if raised else ((90, 90, 90, 255), (255, 255, 255, 255))
    for k in range(w):
        d.line([(x0 + k, y1 - k), (x0 + k, y0 + k), (x1 - k, y0 + k)], fill=hi)
        d.line([(x0 + k, y1 - k), (x1 - k, y1 - k), (x1 - k, y0 + k)], fill=lo)


@lru_cache(maxsize=4)
def _pc_desk(W, H, year_txt):
    """藍綠色桌面＋左邊圖示＋下面工作列（不透明 RGBA，快取）。回傳 (圖, 工作列高)。"""
    S = min(W, H)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    xx = np.linspace(0, 1, W, dtype=np.float32)[None, :, None]
    base = np.array((0, 128, 128), np.float32) * (1 - 0.25 * yy) + np.array((10, 90, 110), np.float32) * (0.25 * yy)
    glow = np.exp(-(((xx - 0.55) / 0.6) ** 2 + ((yy - 0.4) / 0.6) ** 2))
    img = base + glow * np.array((20, 30, 30), np.float32)
    im = Image.fromarray(np.clip(np.broadcast_to(img, (H, W, 3)), 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    tb = max(12, int(S * 0.07))
    # 圖示
    isz = S * 0.075
    labels = ["我的照片", "回憶", year_txt or "相簿", "資源回收筒"]
    n_ic = 4 if H > W * 0.9 or W >= H else 3
    for k in range(n_ic):
        ix, iy = S * 0.05, S * 0.05 + k * isz * 2.0
        if k < 3:                                         # 黃色資料夾
            d.rectangle([ix, iy + isz * 0.12, ix + isz * 0.45, iy + isz * 0.3], fill=(230, 180, 60, 255))
            d.rectangle([ix, iy + isz * 0.25, ix + isz, iy + isz * 0.85], fill=(250, 210, 90, 255),
                        outline=(150, 110, 30, 255), width=max(1, int(S * 0.003)))
            d.rectangle([ix + isz * 0.08, iy + isz * 0.34, ix + isz * 0.92, iy + isz * 0.4], fill=(255, 235, 160, 255))
        else:                                             # 回收筒
            d.polygon([(ix + isz * 0.18, iy + isz * 0.25), (ix + isz * 0.82, iy + isz * 0.25),
                       (ix + isz * 0.72, iy + isz * 0.88), (ix + isz * 0.28, iy + isz * 0.88)],
                      fill=(225, 225, 225, 255), outline=(90, 90, 90, 255))
            for j in range(3):
                xj = ix + isz * (0.36 + j * 0.14)
                d.line([(xj, iy + isz * 0.33), (xj, iy + isz * 0.8)], fill=(120, 120, 120, 255), width=max(1, int(S * 0.003)))
        _text(im, (ix + isz / 2, iy + isz * 1.15), labels[k], max(8, int(S * 0.026)), fill=(255, 255, 255),
              kind="title", shadow=True)
    # 工作列
    d.rectangle([0, H - tb, W, H], fill=_PC_GRAY + (255,))
    d.line([(0, H - tb), (W, H - tb)], fill=(255, 255, 255, 255), width=max(1, int(S * 0.003)))
    bw = tb * 2.6
    bx0, by0, bx1, by1 = tb * 0.15, H - tb + tb * 0.15, tb * 0.15 + bw, H - tb * 0.15
    d.rectangle([bx0, by0, bx1, by1], fill=_PC_GRAY + (255,))
    _pc_bevel(d, (bx0, by0, bx1, by1), True, max(1, int(tb * 0.06)))
    # 開始鈕：小星星＋「開始」
    _text(im, (bx0 + tb * 0.55, (by0 + by1) / 2), "★", int(tb * 0.5), fill=(230, 140, 30), kind="title", shadow=False)
    _text(im, (bx0 + tb * 1.55, (by0 + by1) / 2), "開始", int(tb * 0.42), fill=(20, 20, 20), kind="title", shadow=False)
    # 右邊時間區
    tw = tb * 2.4
    d.rectangle([W - tw - tb * 0.15, by0, W - tb * 0.15, by1], fill=_PC_GRAY + (255,))
    _pc_bevel(d, (W - tw - tb * 0.15, by0, W - tb * 0.15, by1), False, max(1, int(tb * 0.05)))
    _text(im, (W - tw / 2 - tb * 0.15, (by0 + by1) / 2), year_txt or "12:00", int(tb * 0.4), fill=(20, 20, 20),
          kind=_k(year_txt or "12:00"), shadow=False)
    return im, tb


def _pc_window(photo, title, status, S, active=True):
    """懷舊視窗（RGBA）：標題列＋_□×、照片、狀態列。"""
    ph, pw = photo.shape[:2]
    bd = max(3, int(S * 0.008))
    th = max(10, int(S * 0.05))
    sh = max(10, int(S * 0.055))
    w, h = pw + bd * 2, ph + th + sh + bd * 3
    im = Image.new("RGBA", (w, h), _PC_GRAY + (255,))
    d = ImageDraw.Draw(im)
    _pc_bevel(d, (0, 0, w - 1, h - 1), True, max(1, bd // 2))
    # 標題列（漸層）
    c0, c1 = ((0, 0, 128), (20, 130, 210)) if active else ((128, 128, 128), (180, 180, 180))
    g = np.linspace(0, 1, w - bd * 2, dtype=np.float32)[None, :, None]
    bar = np.array(c0, np.float32) * (1 - g) + np.array(c1, np.float32) * g
    bar = np.clip(np.repeat(bar, th, 0), 0, 255).astype(np.uint8)
    im.paste(Image.fromarray(bar), (bd, bd))
    fs = max(7, int(th * 0.6))
    _text(im, (bd + th * 0.3, bd + th / 2), title, fs, fill=(255, 255, 255), kind=_k(title), anchor="lm", shadow=False)
    bs = th * 0.78
    for j, sym in enumerate(("×", "□", "_")):
        x1 = w - bd - th * 0.12 - j * (bs + th * 0.08)
        bx = (x1 - bs, bd + (th - bs) / 2, x1, bd + (th + bs) / 2)
        d.rectangle(bx, fill=_PC_GRAY + (255,))
        _pc_bevel(d, bx, True, 1)
        cx_, cy_ = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2
        q = bs * 0.22
        lw = max(1, int(bs * 0.1))
        if sym == "×":
            d.line([(cx_ - q, cy_ - q), (cx_ + q, cy_ + q)], fill=(0, 0, 0, 255), width=lw)
            d.line([(cx_ - q, cy_ + q), (cx_ + q, cy_ - q)], fill=(0, 0, 0, 255), width=lw)
        elif sym == "□":
            d.rectangle([cx_ - q, cy_ - q, cx_ + q, cy_ + q], outline=(0, 0, 0, 255), width=lw)
        else:
            d.line([(cx_ - q, cy_ + q), (cx_ + q, cy_ + q)], fill=(0, 0, 0, 255), width=lw + 1)
    # 照片（凹下去的框）
    py = bd * 2 + th
    im.paste(Image.fromarray(photo), (bd, py))
    _pc_bevel(d, (bd - 1, py - 1, bd + pw, py + ph), False, 1)
    # 狀態列
    sy0 = py + ph + bd // 2
    d.rectangle([bd, sy0, w - bd, sy0 + sh], fill=_PC_GRAY + (255,))
    _pc_bevel(d, (bd, sy0, w - bd - 1, sy0 + sh), False, 1)
    if status:
        k_ = _k(status)
        fs2 = min(_fit(status, k_, pw * 0.9, sh * 0.72), int(sh * 0.72))
        _text(im, (bd + sh * 0.3, sy0 + sh / 2), status, fs2, fill=(20, 20, 20), kind=k_, anchor="lm", shadow=False)
    return im


def _pc_cursor(im, x, y, S, press=0.0):
    sz = S * 0.045
    pts = [(0, 0), (0, 1.0), (0.27, 0.76), (0.45, 1.12), (0.58, 1.06), (0.41, 0.7), (0.72, 0.7)]
    pp = [(x + px * sz, y + py * sz) for px, py in pts]
    d = ImageDraw.Draw(im)
    if press > 0:
        r = S * (0.02 + 0.05 * press)
        a = int(200 * (1 - press))
        d.ellipse([x - r, y - r, x + r, y + r], outline=(255, 255, 255, a), width=max(1, int(S * 0.005)))
    d.polygon(pp, fill=(255, 255, 255, 255), outline=(0, 0, 0, 255))
    d.line(pp + [pp[0]], fill=(0, 0, 0, 255), width=max(1, int(S * 0.003)))


@_sc("電腦桌面")
def _pc_desktop(x: Ctx):
    """游標移過去點兩下 → 視窗跳出來；舊視窗留在後面（變灰）。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["電腦桌面"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    yt = next((p for p in ps if p[:4].isdigit()), "")[:4]
    bg, tb = _pc_desk(W, H, yt)
    im = bg.copy()
    if land:
        pw = int(min(W * 0.5, (H - tb) * 0.62 * 4 / 3))
        base = (W * 0.56, (H - tb) * 0.47)
    else:
        pw = int(W * 0.74)
        base = (W * 0.5, (H - tb) * 0.5)
    ph = int(pw * 3 / 4) if land else int(pw * 1.1)
    step = S * 0.06

    def pos(k):
        o = (k % 3) - 1
        return base[0] + o * step, base[1] + o * step * 0.8

    t_move = min(0.55, seg * 0.18)
    t_pop = min(0.3, seg * 0.1)
    # 後面的舊視窗
    for k in range(max(0, i - 2), i):
        wx, wy = pos(k)
        win = _pc_window(x.img(k, pw, ph), f"回憶_{k + 1:02d}.jpg", ps[k % len(ps)], S, active=False)
        _ac(im, win, int(wx - win.width / 2), int(wy - win.height / 2))
    wx, wy = pos(i)
    p_from = pos(i - 1) if i > 0 else (S * 0.09, S * 0.09)
    t_appear = t_move + 0.12
    if lt >= t_appear:
        a = min(1.0, (lt - t_appear) / t_pop)
        sc = 0.6 + 0.4 * _back(a, 1.2)
        win = _pc_window(x.img(i, pw, ph), f"回憶_{i + 1:02d}.jpg", ps[i % len(ps)], S, active=True)
        if sc != 1:
            win = win.resize((max(4, int(win.width * sc)), max(4, int(win.height * sc))), Image.BILINEAR)
        if a < 1:
            win = _fade(win, min(1.0, a * 2))
        sh = Image.new("RGBA", win.size, (0, 0, 0, 0))
        sh.putalpha(win.split()[3].point(lambda v: v // 3))
        _ac(im, sh, int(wx - win.width / 2 + S * 0.012), int(wy - win.height / 2 + S * 0.014))
        _ac(im, win, int(wx - win.width / 2), int(wy - win.height / 2))
    # 游標：移到新視窗的位置（點兩下），之後慢慢晃到右下
    tgt = (wx + pw * 0.18, wy + ph * 0.12)
    if lt < t_move:
        u = _e(lt / t_move)
        cx = p_from[0] + pw * 0.18 + (tgt[0] - p_from[0] - pw * 0.18) * u if i > 0 else p_from[0] + (tgt[0] - p_from[0]) * u
        cy = p_from[1] + ph * 0.12 + (tgt[1] - p_from[1] - ph * 0.12) * u if i > 0 else p_from[1] + (tgt[1] - p_from[1]) * u
        press = 0.0
    else:
        dt = lt - t_move
        cx = tgt[0] + math.sin(dt * 0.9) * S * 0.01
        cy = tgt[1] + dt * S * 0.006
        press = (dt % 0.14) / 0.14 if dt < 0.28 else 0.0
    _pc_cursor(im, cx, cy, S, press)
    return _np(im)


# -------- 檔案抽屜
@lru_cache(maxsize=4)
def _drw_room(W, H, land):
    """米色牆＋木地板（不透明 RGBA，快取）。"""
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    xx = np.linspace(0, 1, W, dtype=np.float32)[None, :, None]
    wall = np.array((236, 226, 206), np.float32) * (1 - 0.15 * yy)
    lamp = np.exp(-(((xx - (0.62 if land else 0.5)) / 0.55) ** 2 + ((yy - 0.25) / 0.55) ** 2))
    img = np.broadcast_to(wall, (H, W, 3)) + lamp * np.array((22, 18, 6), np.float32)
    fy = int(H * (0.86 if land else 0.92))
    fl = np.zeros((H - fy, W, 3), np.float32) + np.array((150, 105, 65), np.float32)
    rnd = np.random.default_rng(5)
    plank = max(4, int(min(W, H) * 0.12))
    for x0 in range(0, W, plank):
        fl[:, x0:x0 + plank] *= rnd.uniform(0.88, 1.06)
        fl[:, x0:x0 + 1] *= 0.6
    img = np.array(img)
    img[fy:] = fl
    img[fy:fy + max(2, int(H * 0.012))] = (240, 235, 225)
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")


@lru_cache(maxsize=8)
def _drw_front(w, h, label, lw):
    """抽屜面板（RGBA）：木紋、標籤框、把手。"""
    q = 2
    W2, H2 = int(w * q), int(h * q)
    yy = np.linspace(0, 1, H2, dtype=np.float32)[:, None]
    xx = np.linspace(0, 1, W2, dtype=np.float32)[None, :]
    grain = 0.06 * np.sin(xx * 40 + np.sin(yy * 9) * 2.5) + 0.03 * np.sin(xx * 150 + yy * 7)
    col = np.array((170, 112, 62), np.float32)[None, None, :] * (1 + grain[:, :, None] - 0.12 * yy[:, :, None])
    im = Image.fromarray(np.clip(col, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    e = max(2, int(H2 * 0.05))
    d.rectangle([0, 0, W2 - 1, H2 - 1], outline=(95, 60, 30, 255), width=e)
    d.line([(e, e), (W2 - e, e)], fill=(205, 150, 95, 255), width=max(1, e // 2))
    # 標籤框（銅框白卡）
    lw2, lh2 = W2 * 0.36, H2 * 0.3
    lx, ly = W2 / 2 - lw2 / 2, H2 * 0.16
    d.rounded_rectangle([lx - e, ly - e, lx + lw2 + e, ly + lh2 + e], radius=e, fill=(190, 150, 80, 255),
                        outline=(120, 90, 40, 255), width=max(1, e // 2))
    d.rectangle([lx, ly, lx + lw2, ly + lh2], fill=(250, 246, 232, 255))
    if label:
        k_ = _k(label, "hand")
        fs = min(_fit(label, k_, lw2 * 0.9, lh2 * 0.8), int(lh2 * 0.8))
        _text(im, (W2 / 2, ly + lh2 / 2), label, fs, fill=(60, 40, 25), kind=k_, shadow=False)
    # 把手
    hw, hh = W2 * 0.28, H2 * 0.14
    hy = H2 * 0.64
    d.rounded_rectangle([W2 / 2 - hw / 2, hy, W2 / 2 + hw / 2, hy + hh], radius=int(hh / 2), fill=(210, 190, 140, 255),
                        outline=(110, 85, 40, 255), width=max(1, e // 2))
    d.line([(W2 / 2 - hw * 0.4, hy + hh * 0.3), (W2 / 2 + hw * 0.4, hy + hh * 0.3)], fill=(250, 240, 200, 255),
           width=max(1, int(hh * 0.18)))
    return im.resize((max(2, int(w)), max(2, int(h))), Image.LANCZOS)


_DRW_TABS = [(250, 215, 120), (240, 140, 120), (130, 190, 240), (150, 210, 140), (220, 170, 230)]


@_sc("檔案抽屜")
def _drawer_files(x: Ctx):
    """三格抽屜輪流拉開 → 照片從檔案夾抽出來變大（迴紋針），看完收回、抽屜關上。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["檔案抽屜"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _drw_room(W, H, land).copy()
    d = ImageDraw.Draw(im)
    if land:
        cw, ch = min(W * 0.3, H * 0.5), H * 0.66
        ccx, cy0 = W * 0.27, H * 0.2
        pw = int(min(W * 0.42, H * 0.56 * 4 / 3))
        pc = (W * 0.68, H * 0.42)
        tpos = (W * 0.68, H * 0.42 + pw * 3 / 8 + S * 0.1)
    else:
        cw, ch = W * 0.62, H * 0.35
        ccx, cy0 = W * 0.5, H * 0.56
        pw = int(W * 0.76)
        pc = (W * 0.5, H * 0.22)
        tpos = (W * 0.5, H * 0.22 + pw * 3 / 8 + S * 0.09)
    ph = int(pw * 3 / 4)
    # 櫃子本體
    m = cw * 0.06
    d.rectangle([ccx - cw / 2, cy0, ccx + cw / 2, cy0 + ch], fill=(120, 76, 40, 255))
    d.rectangle([ccx - cw / 2 - m * 0.4, cy0 - m * 0.6, ccx + cw / 2 + m * 0.4, cy0], fill=(140, 92, 50, 255))
    d.rectangle([ccx - cw / 2 + m * 0.3, cy0 + ch, ccx - cw / 2 + m * 1.2, cy0 + ch + m * 0.6], fill=(80, 50, 25, 255))
    d.rectangle([ccx + cw / 2 - m * 1.2, cy0 + ch, ccx + cw / 2 - m * 0.3, cy0 + ch + m * 0.6], fill=(80, 50, 25, 255))
    # 小盆栽 / 檯燈：櫃子上面一盆小綠葉
    pot_w = cw * 0.18
    px0, py1 = (ccx + cw * 0.25 if land else ccx - cw * 0.36), cy0 - m * 0.6
    d.polygon([(px0 - pot_w / 2, py1 - pot_w * 0.7), (px0 + pot_w / 2, py1 - pot_w * 0.7),
               (px0 + pot_w * 0.38, py1), (px0 - pot_w * 0.38, py1)], fill=(200, 110, 70, 255))
    for j in range(5):
        a_ = -math.pi / 2 + (j - 2) * 0.45
        lx_, ly_ = px0 + math.cos(a_) * pot_w * 0.75, py1 - pot_w * 0.7 + math.sin(a_) * pot_w * 0.75
        d.ellipse([lx_ - pot_w * 0.2, ly_ - pot_w * 0.2, lx_ + pot_w * 0.2, ly_ + pot_w * 0.2], fill=(90, 160, 80, 255))
    nd = 3
    gap = m * 0.5
    dh = (ch - gap * (nd + 1)) / nd
    dw = cw - gap * 2
    di = i % nd
    base_k = (i // nd) * nd
    t_open = min(0.6, seg * 0.18)
    t_close = min(0.5, seg * 0.15) if i < n - 1 else 0.0
    if lt < t_open:
        o = _out(lt / t_open)
    elif t_close and lt > seg - t_close:
        o = 1 - _e((lt - (seg - t_close)) / t_close)
    else:
        o = 1.0
    # 抽屜：先畫關著的，最後畫拉開的那格（在前面）
    fronts = []
    for k in range(nd):
        y = cy0 + gap + k * (dh + gap)
        lab = ps[(base_k + k) % len(ps)]
        fronts.append((k, y, lab))
        d.rectangle([ccx - dw / 2, y, ccx + dw / 2, y + dh], fill=(55, 35, 18, 255))
    for k, y, lab in fronts:
        if k == di:
            continue
        f = _drw_front(int(dw), int(dh), lab, 0)
        _ac(im, f, int(ccx - dw / 2), int(y))
    k, y, lab = fronts[di]
    # 拉開：抽屜面板往前（往下＋變大），上面露出抽屜裡面＋檔案夾
    sc = 1 + 0.1 * o
    fw, fh = dw * sc, dh * sc
    fy = y + o * dh * 0.38
    inner_top = y + dh * 0.05
    if o > 0.02:
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        ld.polygon([(ccx - dw / 2, inner_top), (ccx + dw / 2, inner_top), (ccx + fw / 2, fy), (ccx - fw / 2, fy)],
                   fill=(150, 100, 55, 255))
        ld.polygon([(ccx - dw / 2 + gap, inner_top + 2), (ccx + dw / 2 - gap, inner_top + 2),
                    (ccx + fw / 2 - gap, fy), (ccx - fw / 2 + gap, fy)], fill=(70, 45, 22, 255))
        nt = 5
        for j in range(nt):
            tt = (j + 1) / (nt + 1)
            yy_ = inner_top + (fy - inner_top) * tt
            ww_ = dw + (fw - dw) * tt - gap * 3
            col = _DRW_TABS[(j + i) % len(_DRW_TABS)]
            ld.rectangle([ccx - ww_ / 2, yy_ - (fy - inner_top) * 0.1, ccx + ww_ / 2, yy_ + 2], fill=col + (255,),
                         outline=(90, 70, 40, 255))
            tx_ = ccx - ww_ / 2 + ww_ * (0.12 + 0.2 * ((j + i) % 4))
            tw_ = ww_ * 0.18
            th_ = max(3, (fy - inner_top) * 0.08)
            ld.rectangle([tx_, yy_ - (fy - inner_top) * 0.1 - th_, tx_ + tw_, yy_ - (fy - inner_top) * 0.1],
                         fill=col + (255,), outline=(90, 70, 40, 255))
        im.alpha_composite(lay)
    f = _drw_front(int(fw), int(fh), lab, 0)
    if o > 0.02:
        sh = Image.new("RGBA", (int(fw), int(fh * 0.25)), (0, 0, 0, 90))
        _ac(im, sh.filter(ImageFilter.GaussianBlur(max(1, S * 0.008))), int(ccx - fw / 2), int(fy + fh * 0.9))
    _ac(im, f, int(ccx - fw / 2), int(fy))
    # 照片從抽屜裡抽出來
    t_up = t_open * 0.7
    t_dn = (seg - t_close) if t_close else seg + 1
    if lt > t_up:
        a = min(1.0, (lt - t_up) / 0.7)
        if lt > t_dn:
            a = max(0.0, 1 - (lt - t_dn) / (t_close * 0.9))
        u = _out(a)
        sx, sy = ccx, (inner_top + fy) / 2
        cx = sx + (pc[0] - sx) * u
        cyy = sy + (pc[1] - sy) * u - math.sin(a * math.pi) * S * 0.05
        s_ = 0.2 + 0.8 * u
        w_, h_ = max(6, int(pw * s_)), max(6, int(ph * s_))
        bd = max(2, int(S * 0.012 * s_))
        card = _card_img(x.img(i, w_, h_), bd, color=(255, 252, 244))
        cd = ImageDraw.Draw(card)
        # 迴紋針（左上角）
        cl = card.width * 0.08
        cxp, cyp = card.width * 0.12, 0
        lw = max(1, int(S * 0.004 * s_))
        cd.rounded_rectangle([cxp, cyp - cl * 0.2, cxp + cl * 0.42, cyp + cl * 1.1], radius=int(cl * 0.2),
                             outline=(150, 155, 165, 255), width=lw)
        cd.rounded_rectangle([cxp + cl * 0.1, cyp, cxp + cl * 0.32, cyp + cl * 0.8], radius=int(cl * 0.11),
                             outline=(190, 195, 205, 255), width=lw)
        if u > 0.02:
            _drop(im, card, cx, cyy, (1 - u) * 12 + math.sin(i * 2.1) * 2.5, shadow=0.45)
        ta = _out((lt - t_up - 0.5) / 0.4) if lt > t_up + 0.5 else 0.0
        if lt > t_dn:
            ta = 0.0
        line = ps[i % len(ps)]
        if ta > 0:
            k_ = _k(line, "hand")
            fs = min(_fit(line, k_, (W * 0.4 if land else W * 0.86), H * (0.1 if land else 0.055)), int(S * 0.1))
            _text(im, (tpos[0], tpos[1] + (1 - ta) * S * 0.03), line, fs, fill=(90, 55, 30), kind=k_,
                  stroke=max(2, fs // 14), stroke_fill=(255, 250, 238), alpha=int(255 * ta))
    return _np(im)


# ================================================================ v3.27 旋轉木馬、彩虹橋
SCENES.update({
    "旋轉木馬": (4, "童年的旋轉木馬|轉呀轉|一起長大|{year} 快樂時光",
             "傍晚遊樂園的旋轉木馬，紅白條紋頂棚、金色柱子和燈泡，照片掛在柱子上轉一圈，轉到前面停下來變亮，旁邊一句話"
             "（孩子、成長、遊樂園、家庭出遊；字：一張一句）"),
    "彩虹橋": (4, "雨過天晴|有你真好|每天都是好天氣|{year} 彩虹日",
            "藍天白雲下一道大彩虹，照片從左邊的雲朵沿著彩虹滑上來、停在中間，再從右邊滑下去，後面拖著小星星"
            "（孩子、祝福、旅行、開心；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 旋轉木馬
@lru_cache(maxsize=4)
def _carou_bg(W, H):
    """傍晚遊樂園：紫到橘的天空、遠處燈串、地面（不透明 RGBA，快取）。"""
    S = min(W, H)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    sky = np.array((70, 50, 120), np.float32) * (1 - yy) + np.array((250, 160, 120), np.float32) * yy
    im = Image.fromarray(np.clip(np.repeat(sky, W, 1), 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    gy = H * 0.84
    d.rectangle([0, gy, W, H], fill=(70, 45, 60, 255))
    d.rectangle([0, gy, W, gy + max(1, S * 0.004)], fill=(110, 70, 80, 255))
    rnd = random.Random(27)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    # 兩條垂下來的燈串
    for row in range(2):
        y0 = H * (0.08 + row * 0.1)
        sag = H * 0.06
        nb = 14 if W >= H else 9
        for k in range(nb + 1):
            u = k / nb
            bx = u * W
            by = y0 + sag * 4 * u * (1 - u)
            col = [(255, 220, 120), (255, 150, 170), (150, 220, 255)][(k + row) % 3]
            r = S * 0.012
            gd.ellipse([bx - r * 3, by - r * 3, bx + r * 3, by + r * 3], fill=col + (60,))
            gd.ellipse([bx - r, by - r, bx + r, by + r], fill=col + (255,))
        pts = [(u / 40 * W, y0 + sag * 4 * (u / 40) * (1 - u / 40)) for u in range(41)]
        d.line(pts, fill=(40, 30, 50, 255), width=max(1, int(S * 0.003)))
    # 遠處散景光點
    for _ in range(30):
        bx, by = rnd.uniform(0, W), rnd.uniform(H * 0.45, gy)
        r = S * rnd.uniform(0.008, 0.02)
        col = rnd.choice([(255, 210, 140), (255, 160, 190), (180, 210, 255)])
        gd.ellipse([bx - r, by - r, bx + r, by + r], fill=col + (90,))
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(max(1, S * 0.004))))
    return im


@lru_cache(maxsize=4)
def _carou_parts(W, H, land):
    """頂棚、底座圖（RGBA）和幾何：回傳 (頂棚圖, 頂棚左上, 底座圖, 底座左上, 幾何 dict)。"""
    S = min(W, H)
    cx = W * 0.4 if land else W * 0.5
    rx = min(W * 0.29, H * 0.56) if land else W * 0.42
    ry = rx * 0.17
    top_y = H * 0.1 if land else H * 0.12        # 頂棚尖端
    eave = H * 0.3 if land else H * 0.25         # 屋簷（柱子從這裡開始）
    base = H * 0.8 if land else H * 0.64         # 底座中心
    q = 2
    # ---- 頂棚：條紋圓錐＋波浪邊＋燈泡
    cw, chh = int(rx * 2.3), int(eave - top_y + ry * 2.2 + S * 0.08)
    can = Image.new("RGBA", (cw * q, chh * q), (0, 0, 0, 0))
    d = ImageDraw.Draw(can)
    ox, oy = cw / 2, S * 0.05                     # 尖端在頂棚圖裡的位置
    ey = oy + (eave - top_y)
    R = rx * 1.12
    nst = 12
    for k in range(nst):
        a0, a1 = math.pi * k / nst, math.pi * (k + 1) / nst
        pts = [(ox * q, oy * q)]
        for j in range(5):
            a = a0 + (a1 - a0) * j / 4
            pts.append(((ox - R * math.cos(a)) * q, (ey + ry * 1.12 * math.sin(a)) * q))
        d.polygon(pts, fill=((220, 50, 60, 255) if k % 2 == 0 else (250, 244, 232, 255)))
    # 波浪邊（半圓垂片）
    nsc = 16
    for k in range(nsc):
        a = math.pi * (k + 0.5) / nsc
        sx, sy = ox - R * math.cos(a), ey + ry * 1.12 * math.sin(a)
        rr = R * math.pi / nsc * 0.55
        col = (220, 50, 60, 255) if k % 2 == 0 else (250, 244, 232, 255)
        d.pieslice([(sx - rr) * q, (sy - rr) * q, (sx + rr) * q, (sy + rr) * q], 0, 180, fill=col)
        d.arc([(sx - rr) * q, (sy - rr) * q, (sx + rr) * q, (sy + rr) * q], 0, 180, fill=(210, 170, 70, 255),
              width=max(1, int(S * 0.004 * q)))
    # 金色邊條＋燈泡
    d.arc([(ox - R) * q, (ey - ry * 1.12) * q, (ox + R) * q, (ey + ry * 1.12) * q], 0, 180, fill=(225, 185, 80, 255),
          width=max(2, int(S * 0.008 * q)))
    for k in range(13):
        a = math.pi * (k + 0.5) / 13
        bx, by = ox - R * math.cos(a), ey + ry * 1.12 * math.sin(a)
        r = S * 0.007
        d.ellipse([(bx - r) * q, (by - r) * q, (bx + r) * q, (by + r) * q], fill=(255, 240, 170, 255))
    # 尖端金球＋小旗
    r = S * 0.018
    d.line([(ox * q, oy * q), (ox * q, (oy - S * 0.045) * q)], fill=(200, 160, 60, 255), width=max(2, int(S * 0.005 * q)))
    d.polygon([(ox * q, (oy - S * 0.045) * q), ((ox + S * 0.05) * q, (oy - S * 0.035) * q), (ox * q, (oy - S * 0.025) * q)],
              fill=(240, 80, 100, 255))
    d.ellipse([(ox - r) * q, (oy - r) * q, (ox + r) * q, (oy + r) * q], fill=(235, 195, 90, 255))
    can = can.resize((cw, chh), Image.LANCZOS)
    can_xy = (int(cx - ox), int(top_y - oy))
    # ---- 底座：兩層圓盤
    bw, bh = int(rx * 2.4), int(ry * 4.2)
    bs = Image.new("RGBA", (bw * q, bh * q), (0, 0, 0, 0))
    d = ImageDraw.Draw(bs)
    bx0, by0 = bw / 2, ry * 1.3
    Rb = rx * 1.15
    d.ellipse([(bx0 - Rb) * q, (by0 + ry * 0.5) * q, (bx0 + Rb) * q, (by0 + ry * 2.9) * q], fill=(120, 40, 50, 255))
    d.rectangle([(bx0 - Rb) * q, (by0 + ry * 0.5 + ry * 1.2 - ry * 1.2) * q, (bx0 + Rb) * q, (by0 + ry * 1.7) * q], fill=(120, 40, 50, 255))
    d.ellipse([(bx0 - Rb) * q, (by0 - ry * 1.2 + ry * 0.5) * q, (bx0 + Rb) * q, (by0 + ry * 1.7) * q], fill=(235, 220, 200, 255),
              outline=(220, 180, 80, 255), width=max(2, int(S * 0.008 * q)))
    for k in range(18):
        a = math.pi * (k + 0.5) / 18
        lx, ly = bx0 - Rb * math.cos(a), by0 + ry * 1.7 + ry * 1.2 * math.sin(a) - ry * 0.05
        r = S * 0.006
        d.ellipse([(lx - r) * q, (ly - r) * q, (lx + r) * q, (ly + r) * q], fill=(255, 235, 160, 255))
    bs = bs.resize((bw, bh), Image.LANCZOS)
    bs_xy = (int(cx - bx0), int(base - by0 - ry * 0.55))
    geo = dict(cx=cx, rx=rx, ry=ry, eave=eave, base=base, top=top_y)
    return can, can_xy, bs, bs_xy, geo


@_sc("旋轉木馬")
def _carousel(x: Ctx):
    """照片掛在旋轉木馬的柱子上轉，轉到正前面停住、上下輕輕起伏、變亮；下一張接著轉過來。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["旋轉木馬"][1], 1)
    n = max(1, min(6, len(x.media)))
    N = max(4, n)
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    im = _carou_bg(W, H).copy()
    can, can_xy, bs, bs_xy, g = _carou_parts(W, H, land)
    cx, rx, ry = g["cx"], g["rx"], g["ry"]
    step = 2 * math.pi / N
    t_rot = min(1.6, seg * 0.4)
    # 轉的角度：每張轉 step，最前面那張 = 第 i 張；剛開始先多轉一點進來
    prev = -(i - 1) * step if i > 0 else step * 1.4
    p_r = _e(lt / t_rot) if t_rot > 0 else 1.0
    rot = prev + (-(i) * step - prev) * p_r
    hold = 1.0 - abs(1 - p_r)                     # 停住了沒（0 轉動中 ~ 1 停住）
    mid_y = (g["eave"] + g["base"]) / 2 - ry * 0.2
    pw0 = rx * 0.72
    ph0 = pw0 * 0.75
    cards = []
    for k in range(N):
        a = k * step + rot
        z = math.cos(a)
        px = cx + rx * math.sin(a)
        bob = math.sin(x.lt * 2.2 + k * 1.7) * S * 0.018
        sc = 0.5 + 0.5 * (z + 1) / 2
        front = k == i % N and z > 0.9
        if front:
            sc *= 1.0 + 0.3 * _e((lt - t_rot) / 0.4) if lt > t_rot else 1.0
        py = mid_y + ry * z * 0.9 + bob
        cards.append((z, k, px, py, sc, front))
    gold = (225, 185, 80, 255)
    lw = max(2, int(S * 0.008))

    def pole(px, z):
        d_ = ImageDraw.Draw(im)
        y0 = g["eave"] + ry * z * 1.0
        y1 = g["base"] + ry * z * 0.9
        c_ = tuple(int(v * (0.65 + 0.35 * (z + 1) / 2)) for v in gold[:3]) + (255,)
        d_.line([(px, y0), (px, y1)], fill=c_, width=lw)

    def card(k, px, py, sc, z, front):
        w_, h_ = max(8, int(pw0 * sc)), max(6, int(ph0 * sc))
        ph_ = x.img(k % max(1, len(x.media)), w_, h_).astype(np.float32)
        lum = 0.55 + 0.45 * (z + 1) / 2
        if front:
            lum = min(1.0, lum + 0.1 * hold)
        ph_ = np.clip(ph_ * lum, 0, 255).astype(np.uint8)
        bd = max(2, int(S * 0.012 * sc))
        cd_ = _card_img(ph_, bd, color=(235, 195, 95))
        dd = ImageDraw.Draw(cd_)
        dd.rectangle([bd * 0.4, bd * 0.4, cd_.width - bd * 0.4, cd_.height - bd * 0.4], outline=(255, 240, 180, 255),
                     width=max(1, bd // 3))
        _ac(im, cd_, int(px - cd_.width / 2), int(py - cd_.height / 2))

    back = sorted([c_ for c_ in cards if c_[0] < 0], key=lambda c_: c_[0])
    fr = sorted([c_ for c_ in cards if c_[0] >= 0], key=lambda c_: c_[0])
    _ac(im, bs, *bs_xy)
    for z, k, px, py, sc, f in back:
        pole(px, z)
        card(k, px, py, sc, z, f)
    # 中間金色柱子（有鏡子面板）
    d = ImageDraw.Draw(im)
    cw_ = rx * 0.14
    d.rectangle([cx - cw_, g["eave"], cx + cw_, g["base"]], fill=(190, 60, 70, 255))
    d.rectangle([cx - cw_ * 0.6, g["eave"] + ry * 0.8, cx + cw_ * 0.6, g["base"] - ry * 0.8], fill=(250, 225, 190, 255),
                outline=gold, width=max(1, lw // 2))
    for z, k, px, py, sc, f in fr:
        pole(px, z)
        card(k, px, py, sc, z, f)
    _ac(im, can, *can_xy)
    # 一句話
    line = ps[i % len(ps)]
    ta = _out((lt - t_rot * 0.9) / 0.5) if lt > t_rot * 0.9 else 0.0
    if i < n - 1 and lt > seg - 0.3:
        ta *= max(0.0, (seg - lt) / 0.3)
    if ta > 0:
        k_ = _k(line, "round")
        if land:
            tx, ty = W * 0.83, H * 0.5
            fs = min(_fit(line, k_, W * 0.28, H * 0.13), int(S * 0.11))
        else:
            tx, ty = W * 0.5, H * 0.79
            fs = min(_fit(line, k_, W * 0.86, H * 0.065), int(S * 0.12))
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 245, 220), kind=k_,
              stroke=max(2, fs // 12), stroke_fill=(200, 60, 80), alpha=int(255 * ta))
    return _np(im)


# -------- 彩虹橋
_RB7 = [(235, 70, 70), (250, 150, 60), (250, 220, 80), (110, 200, 100), (80, 170, 235), (90, 110, 210), (160, 100, 200)]


@lru_cache(maxsize=4)
def _rainbow_bg(W, H, land):
    """藍天白雲＋大彩虹＋兩邊雲朵＋草地（不透明 RGBA，快取）。回傳 (圖, 圓心, 半徑)。"""
    S = min(W, H)
    im = _bal2_sky(W, H).copy()
    if land:
        cx, cy, R = W * 0.5, H * 0.98, min(W * 0.44, H * 0.86)
    else:
        cx, cy, R = W * 0.5, H * 0.6, W * 0.46
    q = 2
    lay = Image.new("RGBA", (W * q, H * q), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    bw = R * 0.055
    for j, col in enumerate(_RB7):
        r = R - j * bw
        d.arc([(cx - r) * q, (cy - r) * q, (cx + r) * q, (cy + r) * q], 180, 360, fill=col + (215,), width=int(bw * q) + 2)
    lay = lay.resize((W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(max(1, S * 0.003)))
    im.alpha_composite(lay)
    # 草地（直式在彩虹腳下）
    d = ImageDraw.Draw(im)
    gy = cy - R * 0.02 if not land else H * 0.9
    pts = [(0, gy)] + [(u / 20 * W, gy - math.sin(u / 20 * math.pi) * S * 0.04) for u in range(21)] + [(W, H), (0, H)]
    d.polygon(pts, fill=(120, 195, 110, 255))
    d.line(pts[:22], fill=(150, 215, 130, 255), width=max(1, int(S * 0.006)))
    rnd = random.Random(31)
    for _ in range(40 if not land else 24):                 # 草地上的小花
        fx_, fy_ = rnd.uniform(0, W), rnd.uniform(gy + S * 0.02, H)
        r = S * rnd.uniform(0.006, 0.012) * (0.6 + 0.6 * (fy_ - gy) / max(1, H - gy))
        col = rnd.choice([(255, 255, 255), (255, 220, 90), (255, 160, 190), (200, 170, 255)])
        for k in range(5):
            a = k * math.pi * 2 / 5
            d.ellipse([fx_ + math.cos(a) * r - r * 0.7, fy_ + math.sin(a) * r - r * 0.7,
                       fx_ + math.cos(a) * r + r * 0.7, fy_ + math.sin(a) * r + r * 0.7], fill=col + (255,))
        d.ellipse([fx_ - r * 0.5, fy_ - r * 0.5, fx_ + r * 0.5, fy_ + r * 0.5], fill=(250, 190, 60, 255))
    # 兩邊雲朵蓋住彩虹腳
    cl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cl)
    for sx in (cx - R + bw * 3.5, cx + R - bw * 3.5):
        base_y = min(cy, gy) - S * 0.02
        r = R * 0.16
        for k, (ox, oy, rr) in enumerate(((-1.1, 0.1, 0.75), (-0.4, -0.35, 0.95), (0.45, -0.25, 0.9), (1.1, 0.12, 0.7), (0, 0.2, 1.0))):
            cd.ellipse([sx + ox * r - rr * r, base_y + oy * r - rr * r, sx + ox * r + rr * r, base_y + oy * r + rr * r * 0.85],
                       fill=(255, 255, 255, 255))
    im.alpha_composite(cl.filter(ImageFilter.GaussianBlur(max(1, S * 0.002))))
    return im, (cx, cy), R


def _rb_star(cx, cy, r):
    pts = []
    for k in range(10):
        a = -math.pi / 2 + k * math.pi / 5
        rr = r if k % 2 == 0 else r * 0.45
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


@_sc("彩虹橋")
def _rainbow_bridge(x: Ctx):
    """照片從左邊雲朵沿著彩虹滑上來、停在中間（輕輕晃），再從右邊滑下去，後面拖著小星星。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["彩虹橋"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    bg, (cx, cy), R = _rainbow_bg(W, H, land)
    im = bg.copy()
    if land:
        pw = int(min(W * 0.36, H * 0.5 * 4 / 3))
        rp = R * 0.5
    else:
        pw = int(W * 0.62)
        rp = R * 0.42
    ph = int(pw * 3 / 4)
    t_in = min(1.3, seg * 0.32)
    t_out = min(1.0, seg * 0.24) if i < n - 1 else 0.0
    if lt < t_in:
        u = _out(lt / t_in)
        ang = math.pi * (1 - 0.5 * u)
        sc = 0.35 + 0.65 * u
    elif t_out and lt > seg - t_out:
        u = _e((lt - (seg - t_out)) / t_out)
        ang = math.pi * 0.5 * (1 - u)
        sc = 1 - 0.65 * u
    else:
        ang, sc, u = math.pi / 2, 1.0, 0.0
    moving = lt < t_in or (t_out and lt > seg - t_out)
    px = cx + rp * math.cos(ang)
    py = cy - rp * math.sin(ang) - (ph * 0.15 if land else 0)
    if not moving:
        py += math.sin((lt - t_in) * 1.8) * S * 0.008
    # 星星尾巴
    if moving:
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        for k in range(8):
            a2 = ang + (0.05 + k * 0.045)              # 尾巴在左邊（滑來的方向）
            sx, sy = cx + rp * math.cos(a2), cy - rp * math.sin(a2) - (ph * 0.15 if land else 0)
            r = S * 0.022 * (1 - k / 9) * (0.7 + 0.3 * math.sin(x.lt * 9 + k))
            col = _RB7[(k + i) % len(_RB7)]
            d.polygon(_rb_star(sx, sy + (k % 2 - 0.5) * S * 0.03, r), fill=(255, 250, 220, int(230 * (1 - k / 9))))
            d.ellipse([sx - r * 0.3, sy - r * 0.3, sx + r * 0.3, sy + r * 0.3], fill=col + (200,))
        im.alpha_composite(lay)
    bd = max(2, int(S * 0.014 * sc))
    w_, h_ = max(8, int(pw * sc)), max(6, int(ph * sc))
    card = _card_img(x.img(i, w_, h_), bd, color=(255, 253, 246))
    tilt = (ang - math.pi / 2) * 18 if moving else math.sin((lt - t_in) * 1.3 + i) * 1.5
    _drop(im, card, px, py, tilt, shadow=0.35)
    # 一句話
    line = ps[i % len(ps)]
    ta = _out((lt - t_in * 0.85) / 0.5) if lt > t_in * 0.85 else 0.0
    if t_out and lt > seg - t_out:
        ta *= 1 - _e((lt - (seg - t_out)) / (t_out * 0.6))
    if ta > 0:
        k_ = _k(line, "round")
        if land:
            tx, ty = W * 0.5, H * 0.89
            fs = min(_fit(line, k_, W * 0.6, H * 0.1), int(S * 0.1))
        else:
            tx, ty = W * 0.5, H * 0.8
            fs = min(_fit(line, k_, W * 0.86, H * 0.065), int(S * 0.12))
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 255, 255), kind=k_,
              stroke=max(2, fs // 12), stroke_fill=(90, 140, 220), alpha=int(255 * ta))
    return _np(im)


# ================================================================ v3.28 望遠鏡、後照鏡
SCENES.update({
    "望遠鏡": (4, "看見你了|遠遠就認出你|最想看的風景|{year} 望遠鏡裡的你",
            "從雙筒望遠鏡看出去：兩個圓形鏡頭，畫面甩過來先模糊、轉一下對焦變清楚，下面一句話"
            "（旅行、找到你、搞笑、風景；字：一張一句）"),
    "後照鏡": (4, "一路走來|後照鏡裡的回憶|謝謝有你同行|{year} 下一站",
            "開車中，車窗外的路一直往後跑，車內後照鏡裡一張張照片滑過去，鏡子上有反光，路上一句話"
            "（公路旅行、回憶、家庭出遊；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 望遠鏡
def _bino_geo(W, H):
    """兩個圓的圓心與半徑、鏡頭範圍（整數）。"""
    if W >= H:
        r = min(H * 0.38, W * 0.235)
        cy = H * 0.44
        dx = r * 0.8
    else:
        r = W * 0.29
        cy = H * 0.42
        dx = r * 0.78
    c1, c2 = (W / 2 - dx, cy), (W / 2 + dx, cy)
    box = (int(c1[0] - r), int(cy - r), int(c2[0] + r), int(cy + r))
    return c1, c2, r, box


@lru_cache(maxsize=4)
def _bino_mask(W, H):
    """鏡頭遮罩（0~1，邊緣柔和）和鏡頭內暗角，回傳 (alpha HxWx1, 亮度 HxWx1)。"""
    c1, c2, r, _ = _bino_geo(W, H)
    S = min(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d1 = np.sqrt((xx - c1[0]) ** 2 + (yy - c1[1]) ** 2)
    d2 = np.sqrt((xx - c2[0]) ** 2 + (yy - c2[1]) ** 2)
    d = np.minimum(d1, d2)
    soft = max(1.5, S * 0.006)
    a = np.clip((r - d) / soft, 0, 1)
    vig = 1.0 - 0.55 * np.clip((d / r - 0.62) / 0.38, 0, 1) ** 2
    return a[..., None], vig[..., None].astype(np.float32)


@lru_cache(maxsize=4)
def _bino_reticle(W, H):
    """鏡頭裡的細刻度（RGBA，快取）。"""
    c1, c2, r, _ = _bino_geo(W, H)
    S = min(W, H)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    lw = max(1, int(S * 0.002))
    col = (235, 240, 235, 120)
    cx, cy = W / 2, c1[1]
    # 中間十字＋水平刻度
    d.line([(cx - r * 0.5, cy), (cx + r * 0.5, cy)], fill=col, width=lw)
    d.line([(cx, cy - r * 0.18), (cx, cy + r * 0.18)], fill=col, width=lw)
    for k in range(-5, 6):
        if k == 0:
            continue
        hh = r * (0.05 if k % 5 else 0.09)
        x_ = cx + k * r * 0.09
        d.line([(x_, cy - hh), (x_, cy + hh)], fill=col, width=lw)
    return lay


@_sc("望遠鏡")
def _binoculars(x: Ctx):
    """雙筒望遠鏡：畫面甩過來（動態模糊）→ 轉一下對焦變清楚 → 輕輕晃，下面一句話。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["望遠鏡"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    c1, c2, r, (bx0, by0, bx1, by1) = _bino_geo(W, H)
    bw, bh = max(8, bx1 - bx0), max(8, by1 - by0)
    pad = int(S * 0.04)
    vw, vh = bw + pad * 2, bh + pad * 2
    t_pan = min(0.75, seg * 0.22)
    t_foc = min(0.7, seg * 0.2)
    view = np.zeros((H, W, 3), np.float32)
    shx = math.sin(x.lt * 1.7) * S * 0.006 + math.sin(x.lt * 4.3) * S * 0.002
    shy = math.cos(x.lt * 1.3) * S * 0.005
    cur = x.img(i, vw, vh)
    if i == 0:
        t_pan = 0.0
    if lt < t_pan:
        u = _e(lt / t_pan)
        off = int((1 - u) * vw * 0.9)
        strip = np.zeros((vh, vw * 2, 3), np.uint8)
        prev = x.img(i - 1, vw, vh) if i > 0 else np.full((vh, vw, 3), 30, np.uint8)
        strip[:, :vw] = prev
        strip[:, vw:] = cur
        sx0 = vw - off
        frame = strip[:, sx0:sx0 + vw]
        k = max(1, int(abs(math.sin(u * math.pi)) * S * 0.08))
        frame = cv2.blur(frame, (k * 2 + 1, 1)) if k > 1 else frame
    else:
        frame = cur
    # 對焦：剛停下來模糊，轉一下變清楚（中間稍微過頭一點再回來）
    if lt < t_pan + t_foc:
        f = max(0.0, (lt - t_pan) / t_foc) if lt >= t_pan else 0.0
        sig = S * 0.012 * (1 - _e(f)) + (S * 0.003 * math.sin(f * math.pi) if f > 0 else 0)
        if sig > 0.4:
            frame = _acc.big_blur(frame, sig) if hasattr(_acc, "big_blur") else cv2.GaussianBlur(frame, (0, 0), sig)
    ox, oy = int(bx0 - pad + shx), int(by0 - pad + shy)
    xs0, ys0 = max(0, ox), max(0, oy)
    xs1, ys1 = min(W, ox + vw), min(H, oy + vh)
    if xs1 > xs0 and ys1 > ys0:
        view[ys0:ys1, xs0:xs1] = frame[ys0 - oy:ys1 - oy, xs0 - ox:xs1 - ox]
    a, vig = _bino_mask(W, H)
    bg = np.array((14, 14, 17), np.float32)
    out = view * vig * a + bg * (1 - a)
    im = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).convert("RGBA")
    ret = _bino_reticle(W, H)
    im.alpha_composite(ret)
    # 對焦中：右上角小字「FOCUS」閃一下
    if t_pan <= lt < t_pan + t_foc:
        fa = int(200 * math.sin((lt - t_pan) / t_foc * math.pi))
        _text(im, (c2[0] + r * 0.45, c2[1] - r * 0.62), "FOCUS", max(8, int(S * 0.03)), fill=(150, 255, 170), kind="latin",
              shadow=False, alpha=fa)
    # 一句話
    line = ps[i % len(ps)]
    ta = _out((lt - (t_pan + t_foc * 0.6)) / 0.5) if lt > t_pan + t_foc * 0.6 else 0.0
    if i < n - 1 and lt > seg - 0.3:
        ta *= max(0.0, (seg - lt) / 0.3)
    if ta > 0:
        k_ = _k(line, "round")
        if land:
            ty, mw, mh = (by1 + H) / 2, W * 0.8, (H - by1) * 0.62
        else:
            ty, mw, mh = by1 + (H - by1) * 0.32, W * 0.88, H * 0.07
        fs = min(_fit(line, k_, mw, mh), int(S * 0.11))
        _text(im, (W / 2, ty + (1 - ta) * S * 0.025), line, fs, fill=(255, 250, 235), kind=k_,
              stroke=max(2, fs // 14), stroke_fill=(40, 40, 50), alpha=int(255 * ta))
    return _np(im)


# -------- 後照鏡
def _mirror_geo(W, H):
    if W >= H:
        mw, mh = W * 0.46, H * 0.27
        cx, cy = W * 0.5, H * 0.23
    else:
        mw, mh = W * 0.86, W * 0.32
        cx, cy = W * 0.5, H * 0.2
    return cx, cy, mw, mh


@lru_cache(maxsize=4)
def _car_bg(W, H):
    """車內看出去：天空、遠山、道路（不畫車道線），車頂、A 柱、儀表板（回傳 (背景, 前景車內 RGBA, 地平線 y)）。"""
    S = min(W, H)
    land = W >= H
    hz = H * (0.5 if land else 0.52)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    sky = np.array((95, 150, 215), np.float32) * (1 - yy) + np.array((250, 205, 160), np.float32) * np.clip(yy * 1.6, 0, 1)
    im = Image.fromarray(np.clip(np.repeat(sky, W, 1), 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    rnd = random.Random(28)
    # 遠山兩層
    for layer, (col, amp, base) in enumerate((((150, 160, 190), 0.09, 0.0), ((105, 125, 150), 0.06, 0.01))):
        pts = [(0, hz)]
        ph = rnd.uniform(0, 6)
        for k in range(41):
            u = k / 40
            y_ = hz - H * base - H * amp * (0.5 + 0.5 * math.sin(u * 7 + ph) * math.sin(u * 3.1 + ph * 0.7))
            pts.append((u * W, y_))
        pts += [(W, hz), (0, hz)]
        d.polygon(pts, fill=col + (255,))
    # 地面＋道路
    d.rectangle([0, hz, W, H], fill=(110, 140, 90, 255))
    vx = W / 2
    d.polygon([(vx - S * 0.01, hz), (vx + S * 0.01, hz), (W * 1.05, H), (-W * 0.05, H)], fill=(70, 72, 78, 255))
    lw = max(2, int(S * 0.008))
    d.line([(vx - S * 0.012, hz), (-W * 0.02, H)], fill=(235, 235, 225, 255), width=lw)
    d.line([(vx + S * 0.012, hz), (W * 1.02, H)], fill=(235, 235, 225, 255), width=lw)
    # 車內前景：車頂、A 柱、儀表板
    fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    q = 2
    big = Image.new("RGBA", (W * q, H * q), (0, 0, 0, 0))
    g = ImageDraw.Draw(big)
    dark = (28, 28, 32, 255)
    g.rectangle([0, 0, W * q, H * 0.05 * q], fill=dark)
    g.pieslice([-W * 0.3 * q, -H * 0.1 * q, W * 1.3 * q, H * 0.16 * q], 0, 180, fill=dark)
    g.polygon([(0, 0), (W * (0.1 if land else 0.06) * q, 0), (W * (0.03 if land else 0.0) * q, H * 0.82 * q), (0, H * 0.82 * q)], fill=dark)
    g.polygon([(W * q, 0), (W * (0.9 if land else 0.94) * q, 0), (W * (0.97 if land else 1.0) * q, H * 0.82 * q), (W * q, H * 0.82 * q)], fill=dark)
    dy = H * (0.8 if land else 0.82)
    g.pieslice([-W * 0.4 * q, dy * q, W * 1.4 * q, (dy + H * 0.5) * q], 180, 360, fill=(38, 36, 40, 255))
    if dy + H * 0.25 < H:
        g.rectangle([0, (dy + H * 0.25) * q, W * q, H * q], fill=(38, 36, 40, 255))
    g.arc([-W * 0.4 * q, dy * q, W * 1.4 * q, (dy + H * 0.5) * q], 180, 360, fill=(80, 78, 84, 255), width=max(2, int(S * 0.006 * q)))
    fg = big.resize((W, H), Image.LANCZOS)
    return im, fg, hz


@_sc("後照鏡")
def _rear_mirror(x: Ctx):
    """開車：路一直往後跑，後照鏡裡照片一張張從右邊滑進來停住（鏡子反光），路上一句話。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["後照鏡"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    bg, fg, hz = _car_bg(W, H)
    im = bg.copy()
    d = ImageDraw.Draw(im)
    # 中間的虛線往下跑（越近越大）
    vx = W / 2
    for k in range(8):
        u0 = ((k + (x.lt * 1.6) % 1) / 8)
        u1 = u0 + 0.045
        y0 = hz + (H - hz) * u0 ** 2
        y1 = hz + (H - hz) * min(1.0, u1) ** 2
        w0, w1 = S * 0.004 + S * 0.02 * u0 ** 2, S * 0.004 + S * 0.02 * min(1.0, u1) ** 2
        d.polygon([(vx - w0, y0), (vx + w0, y0), (vx + w1, y1), (vx - w1, y1)], fill=(250, 215, 90, 255))
    # 路邊的柱子往兩邊後面跑
    for k in range(5):
        u = ((k + (x.lt * 0.9) % 1) / 5) ** 2
        for side in (-1, 1):
            px = vx + side * (S * 0.02 + W * 0.62 * u)
            ph_ = S * 0.02 + H * 0.35 * u
            pw_ = max(1, S * 0.002 + S * 0.012 * u)
            yb = hz + (H - hz) * u * 0.9
            d.rectangle([px - pw_, yb - ph_, px + pw_, yb], fill=(235, 235, 235, 255))
            d.rectangle([px - pw_, yb - ph_, px + pw_, yb - ph_ * 0.85], fill=(220, 60, 60, 255))
    im.alpha_composite(fg)
    # 後照鏡
    cx, cy, mw, mh = _mirror_geo(W, H)
    vib = math.sin(x.lt * 23) * S * 0.0015
    fr = max(3, int(S * 0.016))
    rad = int(mh * 0.28)
    mwi, mhi = int(mw), int(mh)
    # 鏡座
    d = ImageDraw.Draw(im)
    d.rectangle([cx - S * 0.012, 0, cx + S * 0.012, cy - mh / 2 + fr], fill=(45, 45, 50, 255))
    t_in = min(0.8, seg * 0.22)
    cur = x.img(i, mwi, mhi)
    if lt < t_in and i > 0:
        u = _e(lt / t_in)
        prev = x.img(i - 1, mwi, mhi)
        off = int((1 - u) * mwi)
        pic = np.concatenate([prev, cur], 1)[:, mwi - off:mwi - off + mwi]
        k = max(1, int(math.sin(u * math.pi) * S * 0.05))
        if k > 1:
            pic = cv2.blur(pic, (k * 2 + 1, 1))
    else:
        pic = cur
    a_in = _out(lt / 0.4) if i == 0 else 1.0
    pic = np.ascontiguousarray(pic)
    pim = Image.fromarray(pic).convert("RGBA")
    # 鏡面反光（斜的亮帶）
    gl = Image.new("L", (mwi, mhi), 0)
    gd = ImageDraw.Draw(gl)
    sx = mwi * (0.15 + 0.08 * math.sin(x.lt * 0.7))
    gd.polygon([(sx, 0), (sx + mwi * 0.12, 0), (sx - mwi * 0.05, mhi), (sx - mwi * 0.17, mhi)], fill=60)
    gd.polygon([(sx + mwi * 0.17, 0), (sx + mwi * 0.2, 0), (sx + mwi * 0.03, mhi), (sx, mhi)], fill=40)
    white = Image.new("RGBA", (mwi, mhi), (255, 255, 255, 0))
    white.putalpha(gl)
    pim.alpha_composite(white)
    mk = Image.new("L", (mwi, mhi), 0)
    ImageDraw.Draw(mk).rounded_rectangle([0, 0, mwi - 1, mhi - 1], rad, fill=int(255 * a_in))
    frame_im = Image.new("RGBA", (mwi + fr * 2, mhi + fr * 2), (0, 0, 0, 0))
    ImageDraw.Draw(frame_im).rounded_rectangle([0, 0, mwi + fr * 2 - 1, mhi + fr * 2 - 1], rad + fr, fill=(30, 30, 34, 255))
    ImageDraw.Draw(frame_im).rounded_rectangle([fr * 0.4, fr * 0.4, mwi + fr * 1.6, mhi + fr * 1.6], rad + fr // 2,
                                               outline=(85, 85, 92, 255), width=max(1, fr // 4))
    pim.putalpha(mk)
    frame_im.alpha_composite(pim, (fr, fr))
    # 鏡子上的小字
    tag = "鏡中的回憶 比看起來更近"
    _text(frame_im, (fr + mwi * 0.97, fr + mhi * 0.9), tag, max(8, int(mh * 0.07)), fill=(255, 255, 255), kind="title",
          anchor="rm", shadow=True, alpha=170)
    _drop(im, frame_im, cx, cy + vib, 0.0, shadow=0.4)
    # 一句話（擋風玻璃下半，路上面）
    line = ps[i % len(ps)]
    ta = _out((lt - t_in * 0.8) / 0.5) if (lt > t_in * 0.8 or i == 0) else 0.0
    if i < n - 1 and lt > seg - 0.3:
        ta *= max(0.0, (seg - lt) / 0.3)
    if ta > 0:
        k_ = _k(line, "round")
        if land:
            ty, mw2, mh2 = H * 0.62, W * 0.7, H * 0.11
        else:
            ty, mw2, mh2 = H * 0.6, W * 0.86, H * 0.065
        fs = min(_fit(line, k_, mw2, mh2), int(S * 0.11))
        _text(im, (W / 2, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 252, 240), kind=k_,
              stroke=max(2, fs // 12), stroke_fill=(60, 70, 100), alpha=int(255 * ta))
    return _np(im)


# ================================================================ v3.29 拉霸機、書桌檯燈
SCENES.update({
    "拉霸機": (4, "好運連連|中大獎了|今天手氣超好|{year} 頭獎就是你",
            "幸運拉霸機：把手一拉，窗口裡的照片轉起來（上下動態模糊），慢慢停下、彈一下，燈泡全部閃、金光星星，"
            "下面金牌寫一句話（搞笑、驚喜、生日、尾牙抽獎；字：一張一句）"),
    "書桌檯燈": (4, "夜深了|翻到這張照片|想起那時候|{year} 晚安",
             "從上面看夜晚的木頭書桌：檯燈「喀」一聲亮起，暖光照在照片上，照片一張張滑進來疊在桌上，"
             "旁邊有咖啡、鉛筆、便條紙，便條紙上手寫一句話（回憶、深夜、想念、日記；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 拉霸機
def _slot_geo(W, H):
    """機身、窗口、金牌、把手的位置（float）。"""
    land = W >= H
    if land:
        bh = H * 0.9
        bw = bh * 0.74
        cx = W * 0.5
    else:
        bw = W * 0.8
        bh = min(H * 0.74, bw * 1.45)
        cx = W * 0.46
    cy = H * 0.5
    bx0, by0 = cx - bw / 2, cy - bh / 2
    ww = bw * 0.78
    wh = bh * (0.44 if land else 0.46)
    wx0, wy0 = cx - ww / 2, by0 + bh * 0.22
    plate = (cx - bw * 0.4, wy0 + wh + bh * 0.05, cx + bw * 0.4, by0 + bh * 0.9)
    return dict(bx0=bx0, by0=by0, bw=bw, bh=bh, cx=cx, wx0=wx0, wy0=wy0, ww=ww, wh=wh, plate=plate,
                lx=bx0 + bw + min(W, H) * 0.035, ly=by0 + bh * 0.5, ll=bh * 0.26)


def _slot_bulbs(g):
    """燈泡位置：上面招牌一圈。"""
    pts = []
    x0, x1 = g["bx0"] + g["bw"] * 0.06, g["bx0"] + g["bw"] * 0.94
    y0, y1 = g["by0"] + g["bh"] * 0.03, g["by0"] + g["bh"] * 0.17
    nx = 9
    for k in range(nx):
        pts.append((x0 + (x1 - x0) * k / (nx - 1), y0))
    for k in range(1, 3):
        pts.append((x1, y0 + (y1 - y0) * k / 3))
    for k in range(nx - 1, -1, -1):
        pts.append((x0 + (x1 - x0) * k / (nx - 1), y1))
    for k in range(2, 0, -1):
        pts.append((x0, y0 + (y1 - y0) * k / 3))
    return pts


@lru_cache(maxsize=4)
def _slot_casino_bg(W, H):
    """紫紅色賭場背景＋散景光點。"""
    S = min(W, H)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    bg = np.array((70, 12, 60), np.float32) * (1 - yy) + np.array((20, 6, 34), np.float32) * yy
    im = Image.fromarray(np.repeat(bg, W, 1).astype(np.uint8)).convert("RGBA")
    rnd = random.Random(W * 13 + H)
    for _ in range(28):
        r = int(S * rnd.uniform(0.02, 0.07))
        col = rnd.choice(((255, 190, 60), (255, 80, 140), (120, 160, 255), (255, 230, 150)))
        sp = _glow_sprite(r, col)
        a = sp.getchannel("A").point(lambda v: int(v * 0.55))
        sp.putalpha(a)
        _ac(im, sp, int(rnd.uniform(0, W) - r), int(rnd.uniform(0, H) - r))
    return im


@lru_cache(maxsize=4)
def _slot_body(W, H):
    """機身（RGBA，窗口是透明的洞），2 倍超取樣畫。"""
    g = _slot_geo(W, H)
    S = min(W, H)
    q = 2
    big = Image.new("RGBA", (W * q, H * q), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    Q = lambda *v: [a * q for a in v]
    rad = g["bw"] * 0.08
    bx0, by0, bw, bh = g["bx0"], g["by0"], g["bw"], g["bh"]
    # 機身：金邊＋紅色
    d.rounded_rectangle(Q(bx0, by0, bx0 + bw, by0 + bh), radius=rad * q, fill=(205, 160, 60, 255))
    e = S * 0.012
    d.rounded_rectangle(Q(bx0 + e, by0 + e, bx0 + bw - e, by0 + bh - e), radius=(rad - e) * q, fill=(196, 28, 40, 255))
    # 側面暗一點的立體感
    d.rounded_rectangle(Q(bx0 + bw * 0.86, by0 + e, bx0 + bw - e, by0 + bh - e), radius=(rad - e) * q, fill=(160, 20, 32, 255))
    d.rectangle(Q(bx0 + bw * 0.86, by0 + e, bx0 + bw * 0.9, by0 + bh - e), fill=(160, 20, 32, 255))
    # 招牌
    d.rounded_rectangle(Q(bx0 + bw * 0.04, by0 + bh * 0.015, bx0 + bw * 0.96, by0 + bh * 0.185), radius=rad * 0.6 * q,
                        fill=(30, 10, 40, 255), outline=(240, 200, 90, 255), width=max(2, int(S * 0.006 * q)))
    # 窗口外框
    wx0, wy0, ww, wh = g["wx0"], g["wy0"], g["ww"], g["wh"]
    f = S * 0.018
    d.rounded_rectangle(Q(wx0 - f, wy0 - f, wx0 + ww + f, wy0 + wh + f), radius=f * 1.4 * q, fill=(240, 200, 90, 255))
    d.rounded_rectangle(Q(wx0 - f * 0.45, wy0 - f * 0.45, wx0 + ww + f * 0.45, wy0 + wh + f * 0.45), radius=f * q,
                        fill=(120, 80, 20, 255))
    d.rectangle(Q(wx0, wy0, wx0 + ww, wy0 + wh), fill=(0, 0, 0, 0))
    # 金牌（寫字）
    p0, p1, p2, p3 = g["plate"]
    d.rounded_rectangle(Q(p0, p1, p2, p3), radius=(p3 - p1) * 0.3 * q, fill=(250, 214, 100, 255),
                        outline=(170, 110, 30, 255), width=max(2, int(S * 0.004 * q)))
    # 底座
    d.rounded_rectangle(Q(bx0 - bw * 0.03, by0 + bh * 0.93, bx0 + bw * 1.03, by0 + bh), radius=bh * 0.02 * q,
                        fill=(120, 16, 26, 255))
    # 把手的座
    lx, ly = g["lx"], g["ly"]
    d.rounded_rectangle(Q(bx0 + bw - e, ly - S * 0.035, lx + S * 0.012, ly + S * 0.035), radius=S * 0.01 * q,
                        fill=(170, 170, 178, 255))
    out = big.resize((W, H), Image.LANCZOS)
    # 窗口玻璃反光（另外一層）
    gl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gl)
    gd.rectangle([wx0, wy0, wx0 + ww, wy0 + wh * 0.12], fill=(255, 255, 255, 34))
    gd.polygon([(wx0 + ww * 0.08, wy0), (wx0 + ww * 0.18, wy0), (wx0 + ww * 0.06, wy0 + wh), (wx0 - ww * 0.04, wy0 + wh)],
               fill=(255, 255, 255, 22))
    # 窗口上下的陰影（像轉筒的弧度）
    sh = np.zeros((H, W, 4), np.uint8)
    y0i, y1i = int(wy0), int(wy0 + wh)
    x0i, x1i = int(wx0), int(wx0 + ww)
    if y1i > y0i and x1i > x0i:
        v = np.linspace(-1, 1, y1i - y0i, dtype=np.float32)
        a = (np.clip(np.abs(v) - 0.55, 0, 1) / 0.45) ** 1.5 * 170
        sh[y0i:y1i, x0i:x1i, 3] = a[:, None].astype(np.uint8)
    gl.alpha_composite(Image.fromarray(sh, "RGBA"))
    return out, gl


@_sc("拉霸機")
def _slot_machine(x: Ctx):
    """拉霸機：把手拉下 → 照片轉筒轉起來（上下模糊）→ 慢慢停、彈一下 → 燈全亮閃、星星，金牌一句話。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["拉霸機"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _slot_geo(W, H)
    im = _slot_casino_bg(W, H).copy()
    ww, wh = max(4, int(g["ww"])), max(4, int(g["wh"]))
    wx0, wy0 = int(g["wx0"]), int(g["wy0"])
    t_pull = min(0.35, seg * 0.1)
    t_spin = min(1.5, seg * 0.42)
    t_stop = t_pull + t_spin
    # 轉筒：從上一張轉到這一張，中間經過其他素材
    K = 5
    if lt < t_pull:
        pos = 0.0
        vel = 0.0
    elif lt < t_stop:
        u = (lt - t_pull) / t_spin
        pos = K * _back(u, 1.1)
        vel = abs(K * (_back(min(1, u + 0.02), 1.1) - _back(u, 1.1)) / 0.02) / t_spin
    else:
        pos, vel = float(K), 0.0
    rnd = random.Random(x.seed * 31 + i)
    seq = [(i - 1) % len(x.media) if i > 0 else rnd.randrange(len(x.media))]
    seq += [rnd.randrange(len(x.media)) for _ in range(K - 1)]
    seq += [i, i]
    k0 = int(math.floor(pos))
    fr = pos - k0
    a_img = x.img(seq[max(0, min(len(seq) - 1, k0))], ww, wh)
    b_img = x.img(seq[max(0, min(len(seq) - 1, k0 + 1))], ww, wh)
    off = int(fr * wh)
    # 照片從上往下掉（下一張在上面）
    strip = np.concatenate([b_img, a_img], 0)
    win = strip[wh - off:wh - off + wh]
    if win.shape[0] != wh:
        win = a_img
    blur = int(min(S * 0.06, vel * wh * 0.012))
    if blur > 1:
        win = cv2.blur(win, (1, blur * 2 + 1))
    if i == 0 and lt < t_pull:
        win = (win.astype(np.float32) * 0.35).astype(np.uint8)
    pim = Image.fromarray(np.ascontiguousarray(win)).convert("RGBA")
    im.alpha_composite(pim, (wx0, wy0)) if wx0 >= 0 and wy0 >= 0 else _ac(im, pim, wx0, wy0)
    body, glass = _slot_body(W, H)
    im.alpha_composite(glass)
    im.alpha_composite(body)
    d = _dr(im)
    # 招牌字
    _text(im, (g["cx"] - g["bw"] * 0.03, g["by0"] + g["bh"] * 0.1), "JACKPOT", max(8, int(g["bh"] * 0.075)),
          fill=(255, 220, 90), kind="latin", stroke=max(1, int(S * 0.003)), stroke_fill=(140, 40, 20))
    # 燈泡：平常輪流亮，停下來後全部一起閃
    won = lt >= t_stop
    br = max(2, S * 0.009)
    for k, (bx, by) in enumerate(_slot_bulbs(g)):
        if won:
            on = int((lt - t_stop) * 8) % 2 == 0
        else:
            on = (k + int(x.lt * 10)) % 3 == 0
        col = (255, 236, 140, 255) if on else (120, 90, 50, 255)
        if on:
            sp = _glow_sprite(br * 2.6, (255, 220, 120))
            _ac(im, sp, int(bx - sp.width / 2), int(by - sp.height / 2))
        d.ellipse([bx - br, by - br, bx + br, by + br], fill=col)
    # 把手：拉下去再彈回來
    if lt < t_pull:
        ang = 70 * _e(lt / t_pull)
    elif lt < t_pull + 0.35:
        ang = 70 * (1 - _out((lt - t_pull) / 0.35))
    else:
        ang = 0.0
    lx, ly, ll = g["lx"], g["ly"], g["ll"]
    a_ = math.radians(-90 + ang * 1.6)
    ex, ey = lx + math.cos(a_) * ll * 0.25, ly + math.sin(a_) * ll
    lw = max(2, int(S * 0.014))
    d.line([(lx, ly), (ex, ey)], fill=(200, 200, 210, 255), width=lw)
    d.line([(lx - lw * 0.25, ly), (ex - lw * 0.25, ey)], fill=(245, 245, 250, 255), width=max(1, lw // 3))
    rb = S * 0.035
    d.ellipse([ex - rb, ey - rb, ex + rb, ey + rb], fill=(220, 30, 40, 255))
    d.ellipse([ex - rb * 0.5, ey - rb * 0.65, ex - rb * 0.05, ey - rb * 0.2], fill=(255, 150, 150, 255))
    # 停下來：窗口白光閃一下＋星星
    if won and lt - t_stop < 0.9:
        u = (lt - t_stop) / 0.9
        fl = int(150 * max(0.0, 1 - u * 3))
        if fl > 0:
            ov = Image.new("RGBA", (ww, wh), (255, 250, 220, fl))
            _ac(im, ov, wx0, wy0)
        sr = random.Random(x.seed + i * 7)
        for k in range(10):
            ang2 = sr.uniform(0, 2 * math.pi)
            dist = (0.15 + 0.85 * _out(u)) * g["ww"] * sr.uniform(0.5, 0.75)
            sx = g["cx"] + math.cos(ang2) * dist
            sy = g["wy0"] + g["wh"] / 2 + math.sin(ang2) * dist * 0.8
            rr = S * sr.uniform(0.012, 0.024) * (1 - u * 0.6)
            d.polygon(_star5(sx, sy, rr, rr * 0.45, -90 + u * 90), fill=(255, 224, 90, int(255 * (1 - u))))
    # 金牌上的字
    line = ps[i % len(ps)]
    p0, p1, p2, p3 = g["plate"]
    ta = _out((lt - t_stop + 0.1) / 0.4) if lt > t_stop - 0.1 else 0.0
    if i < n - 1 and lt > seg - 0.25:
        ta *= max(0.0, (seg - lt) / 0.25)
    if ta > 0:
        k_ = _k(line, "round")
        fs = _fit(line, k_, (p2 - p0) * 0.86, (p3 - p1) * 0.62)
        sc_ = 0.7 + 0.3 * _back(ta, 2.2)
        _text(im, ((p0 + p2) / 2, (p1 + p3) / 2), line, max(8, int(fs * sc_)), fill=(150, 20, 30), kind=k_,
              shadow=False, alpha=int(255 * ta))
    return _np(im)


# -------- 書桌檯燈（從上面看）
def _desk_geo(W, H):
    land = W >= H
    S = min(W, H)
    if land:
        pc = (W * 0.43, H * 0.5)
        ph = H * 0.58
        lamp = (W * 0.08, H * 0.14)
        mug = (W * 0.86, H * 0.22)
        note = (W * 0.86, H * 0.72)
        nw, nh = W * 0.22, H * 0.3
    else:
        pc = (W * 0.5, H * 0.42)
        ph = H * 0.4
        lamp = (W * 0.16, H * 0.08)
        mug = (W * 0.84, H * 0.1)
        note = (W * 0.5, H * 0.8)
        nw, nh = W * 0.78, H * 0.13
    return dict(pc=pc, ph=ph, lamp=lamp, mug=mug, note=note, nw=nw, nh=nh, lr=S * 0.13)


@lru_cache(maxsize=4)
def _desk_top_bg(W, H):
    """木頭桌面＋咖啡杯＋鉛筆＋檯燈燈罩（上視）。回傳 (桌面 RGBA, 燈罩 RGBA, 光照圖 HxW)。"""
    g = _desk_geo(W, H)
    S = min(W, H)
    land = W >= H
    wood = _wood(W, H, 7) if land else np.ascontiguousarray(np.rot90(_wood(H, W, 7)))
    im = Image.fromarray(wood).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    # 咖啡杯（上面看：白杯、咖啡、把手）
    mx, my = g["mug"]
    r = S * 0.075
    d.ellipse([mx - r * 1.05 + S * 0.01, my - r * 1.05 + S * 0.015, mx + r * 1.05 + S * 0.01, my + r * 1.05 + S * 0.015],
              fill=(0, 0, 0, 70))
    d.rounded_rectangle([mx + r * 0.8, my - r * 0.22, mx + r * 1.45, my + r * 0.22], radius=r * 0.2, fill=(240, 236, 228, 255))
    d.ellipse([mx - r, my - r, mx + r, my + r], fill=(246, 243, 236, 255))
    d.ellipse([mx - r * 0.8, my - r * 0.8, mx + r * 0.8, my + r * 0.8], fill=(92, 56, 32, 255))
    d.ellipse([mx - r * 0.45, my - r * 0.5, mx + r * 0.2, my - r * 0.1], fill=(150, 104, 66, 120))
    # 鉛筆
    if land:
        p0, p1 = (W * 0.78, H * 0.48), (W * 0.95, H * 0.42)
    else:
        p0, p1 = (W * 0.08, H * 0.66), (W * 0.36, H * 0.69)
    ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
    nx_, ny_ = -math.sin(ang), math.cos(ang)
    pw = S * 0.011
    body = [(p0[0] + nx_ * pw, p0[1] + ny_ * pw), (p1[0] + nx_ * pw, p1[1] + ny_ * pw),
            (p1[0] - nx_ * pw, p1[1] - ny_ * pw), (p0[0] - nx_ * pw, p0[1] - ny_ * pw)]
    d.polygon([(a + S * 0.006, b + S * 0.01) for a, b in body], fill=(0, 0, 0, 60))
    d.polygon(body, fill=(245, 190, 40, 255))
    tip = (p0[0] - math.cos(ang) * S * 0.04, p0[1] - math.sin(ang) * S * 0.04)
    d.polygon([body[0], tip, body[3]], fill=(232, 200, 150, 255))
    d.polygon([((body[0][0] + tip[0] * 2) / 3, (body[0][1] + tip[1] * 2) / 3), tip,
               ((body[3][0] + tip[0] * 2) / 3, (body[3][1] + tip[1] * 2) / 3)], fill=(50, 50, 55, 255))
    er = [(p1[0] + nx_ * pw, p1[1] + ny_ * pw), (p1[0] + math.cos(ang) * S * 0.02 + nx_ * pw, p1[1] + math.sin(ang) * S * 0.02 + ny_ * pw),
          (p1[0] + math.cos(ang) * S * 0.02 - nx_ * pw, p1[1] + math.sin(ang) * S * 0.02 - ny_ * pw), (p1[0] - nx_ * pw, p1[1] - ny_ * pw)]
    d.polygon(er, fill=(235, 130, 140, 255))
    # 便條紙
    nx0, ny0 = g["note"][0] - g["nw"] / 2, g["note"][1] - g["nh"] / 2
    card = Image.new("RGBA", (max(4, int(g["nw"])), max(4, int(g["nh"]))), (255, 236, 140, 255))
    cd = ImageDraw.Draw(card)
    for k in range(1, 4):
        yk = card.height * (0.25 + k * 0.2)
        cd.line([(card.width * 0.06, yk), (card.width * 0.94, yk)], fill=(220, 190, 90, 255), width=max(1, int(S * 0.002)))
    _drop(im, card, g["note"][0], g["note"][1], -4 if land else 2, shadow=0.35)
    # 檯燈燈罩（上面看：深綠圓罩＋金色頂）
    lamp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lamp, "RGBA")
    lx, ly = g["lamp"]
    lr = g["lr"]
    ld.ellipse([lx - lr * 1.05 + S * 0.015, ly - lr * 1.05 + S * 0.02, lx + lr * 1.05 + S * 0.015, ly + lr * 1.05 + S * 0.02],
               fill=(0, 0, 0, 90))
    ld.ellipse([lx - lr, ly - lr, lx + lr, ly + lr], fill=(24, 80, 56, 255))
    ld.ellipse([lx - lr * 0.86, ly - lr * 0.86, lx + lr * 0.86, ly + lr * 0.86], fill=(34, 104, 72, 255))
    ld.ellipse([lx - lr * 0.6, ly - lr * 0.75, lx + lr * 0.1, ly - lr * 0.2], fill=(90, 160, 120, 90))
    ld.ellipse([lx - lr * 0.22, ly - lr * 0.22, lx + lr * 0.22, ly + lr * 0.22], fill=(210, 170, 70, 255))
    # 光照：從燈往照片的方向打亮
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    cx_, cy_ = g["pc"]
    cx_ = cx_ * 0.8 + lx * 0.2
    cy_ = cy_ * 0.8 + ly * 0.2
    dd = np.sqrt(((xx - cx_) / W) ** 2 + ((yy - cy_) / H) ** 2) / 0.62
    light = np.clip(1 - dd, 0, 1) ** 1.4
    return im, lamp, light.astype(np.float32)


@lru_cache(maxsize=6)
def _desk_warm(W, H, on):
    """暖色光照倍率（HxWx3 float32，快取；on = 檯燈亮度 0~1）。"""
    light = _desk_top_bg(W, H)[2]
    amb = 0.36
    lit = amb + (1 - amb) * light * on
    return np.ascontiguousarray(np.stack([lit * 1.06, lit * 0.98, lit * 0.82], -1).astype(np.float32))


@_sc("書桌檯燈")
def _desk_lamp(x: Ctx):
    """深夜書桌：檯燈亮起、暖光，照片一張張滑進來疊上去，便條紙手寫一句話。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["書桌檯燈"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _desk_geo(W, H)
    desk, lamp, light = _desk_top_bg(W, H)
    im = desk.copy()
    rnd = random.Random(x.seed)
    angs = [rnd.uniform(-7, 7) for _ in range(n)]
    offs = [(rnd.uniform(-0.03, 0.03) * W, rnd.uniform(-0.03, 0.03) * H) for _ in range(n)]
    ph = g["ph"]
    t_in = min(0.9, seg * 0.28)

    def card_of(k):
        img = x.img(k, max(4, int(ph * (1.25 if land else 0.82))), max(4, int(ph)))
        return _card_img(img, max(2, int(S * 0.014)), max(2, int(S * 0.05)))

    pcx, pcy = g["pc"]
    # 底下壓著的舊照片（最多兩張）
    for k in range(max(0, i - 2), i):
        ox, oy = offs[k]
        _drop(im, card_of(k), pcx + ox, pcy + oy, angs[k], shadow=0.45)
    ox, oy = offs[i]
    if lt < t_in and i > 0:
        u = _out(lt / t_in)
        sx = pcx + ox + (1 - u) * W * 0.75
        sy = pcy + oy + (1 - u) * H * 0.08
        a = angs[i] + (1 - u) * 18
    else:
        sx, sy, a = pcx + ox, pcy + oy, angs[i]
    if i == 0:
        u0 = _out(lt / max(0.05, t_in))
        sy = pcy + oy - (1 - u0) * H * 0.05
    _drop(im, card_of(i), sx, sy, a, shadow=0.5)
    im.alpha_composite(lamp)
    # 光：第一張一開始燈是關的，「喀」一聲亮（閃一下）
    t_on = min(0.5, x.dur * 0.08)
    if x.lt < t_on * 0.6:
        on = 0.0
    elif x.lt < t_on:
        on = 0.6 + 0.4 * (1 if int(x.lt * 30) % 2 else 0.3)
    else:
        on = 1.0
    arr = np.asarray(im.convert("RGB"))
    out = Image.fromarray(cv2.multiply(arr, _desk_warm(W, H, round(on, 2)), dtype=cv2.CV_8U)).convert("RGBA")
    # 咖啡冒煙（很淡）
    mx, my = g["mug"]
    sd = _dr(out)
    for k in range(3):
        ph_ = (x.lt * 0.5 + k / 3) % 1
        rr = S * (0.02 + 0.05 * ph_)
        yy_ = my - S * 0.02 - ph_ * S * 0.12
        xx_ = mx + math.sin(ph_ * 6 + k) * S * 0.02
        sd.ellipse([xx_ - rr, yy_ - rr, xx_ + rr, yy_ + rr], fill=(255, 255, 255, int(40 * (1 - ph_) * on)))
    # 便條紙上手寫一句話（一筆一筆寫出來：從左到右露出）
    line = ps[i % len(ps)]
    t_w0 = t_in * 0.8 if i > 0 else t_on
    ta = max(0.0, min(1.0, (lt - t_w0) / 0.9))
    if i < n - 1 and lt > seg - 0.25:
        fade = max(0.0, (seg - lt) / 0.25)
    else:
        fade = 1.0
    if ta > 0 and fade > 0:
        k_ = "hand" if not _latin(line) else "script"
        nw, nh = g["nw"], g["nh"]
        fs = min(_fit(line, k_, nw * 0.88, nh * 0.46), int(S * 0.09))
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        _text(lay, (g["note"][0], g["note"][1] + nh * 0.04), line, fs, fill=(40, 50, 110), kind=k_, shadow=False,
              alpha=int(235 * fade))
        bb = ImageDraw.Draw(Image.new("L", (4, 4))).textbbox((0, 0), line, font=_font(k_, fs))
        tw = bb[2] - bb[0]
        x_cut = int(g["note"][0] - tw / 2 - fs * 0.3 + (tw + fs * 0.6) * ta)
        if x_cut < W:
            a_ = np.asarray(lay.getchannel("A")).copy()
            a_[:, max(0, x_cut):] = 0
            lay.putalpha(Image.fromarray(a_))
        out.alpha_composite(lay)
    return _np(out)


# ================================================================ v3.30 自動販賣機、老電視轉台
SCENES.update({
    "自動販賣機": (4, "今天想喝什麼|來一份快樂|開心加量不加價|{year} 限定口味",
              "夜晚街角發光的自動販賣機：玻璃櫃裡排著一格格照片「商品」，選到的那格閃燈、掉下去，"
              "照片卡從取物口彈出來變大到畫面中間，下面一句話（搞笑、生活、美食、朋友；字：一張一句）"),
    "老電視轉台": (4, "現在收看的是|我們家的頻道|重播好時光|{year} 全家看電視",
              "懷舊客廳裡的映像管電視：照片在螢幕上（掃描線、圓角、暗角），轉台時雪花雜訊＋滾動黑條，"
              "右上角綠色頻道號碼，下面像老字幕一句話（懷舊、家人、回憶；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 自動販賣機
def _vend_geo(W, H):
    land = W >= H
    S = min(W, H)
    if land:
        mh = H * 0.9
        mw = mh * 0.62
        mx = W * 0.3 - mw / 2
    else:
        mw = W * 0.78
        mh = min(H * 0.8, mw * 1.62)
        mx = W * 0.5 - mw / 2
    my = H * 0.5 - mh / 2 + H * 0.02
    gx0, gy0 = mx + mw * 0.08, my + mh * 0.13
    gw, gh = mw * 0.84, mh * 0.56
    slot = (mx + mw * 0.2, my + mh * 0.78, mx + mw * 0.8, my + mh * 0.88)
    return dict(mx=mx, my=my, mw=mw, mh=mh, gx0=gx0, gy0=gy0, gw=gw, gh=gh, slot=slot, S=S)


def _vend_cell(g, k):
    """3×3 商品格第 k 格的方框（x0, y0, w, h）。"""
    r, c = divmod(k % 9, 3)
    cw, ch = g["gw"] / 3, g["gh"] / 3
    return (g["gx0"] + c * cw + cw * 0.12, g["gy0"] + r * ch + ch * 0.08, cw * 0.76, ch * 0.62)


@lru_cache(maxsize=4)
def _vend_bg(W, H):
    """夜晚街角＋販賣機外殼（RGBA 背景，玻璃櫃位置是暗的）。"""
    g = _vend_geo(W, H)
    S = g["S"]
    im = Image.fromarray(_night_bg(W, H, (16, 20, 44), (40, 34, 60))).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    # 地面＋牆
    d.rectangle([0, H * 0.82, W, H], fill=(36, 34, 42, 255))
    rnd = random.Random(W + H * 3)
    for _ in range(14):
        r = int(S * rnd.uniform(0.02, 0.05))
        sp = _glow_sprite(r, rnd.choice(((255, 200, 120), (120, 170, 255), (255, 120, 160))))
        sp.putalpha(sp.getchannel("A").point(lambda v: int(v * 0.5)))
        _ac(im, sp, int(rnd.uniform(0, W) - r), int(rnd.uniform(0, H * 0.7) - r))
    mx, my, mw, mh = g["mx"], g["my"], g["mw"], g["mh"]
    # 機器發光的地面反光
    glow = _glow_sprite(int(mw * 0.9), (170, 220, 255))
    glow.putalpha(glow.getchannel("A").point(lambda v: int(v * 0.45)))
    _ac(im, glow, int(mx + mw / 2 - glow.width / 2), int(my + mh - glow.height / 2))
    q = 2
    big = Image.new("RGBA", (W * q, H * q), (0, 0, 0, 0))
    b = ImageDraw.Draw(big)
    Q = lambda *v: [a * q for a in v]
    rad = mw * 0.05
    b.rounded_rectangle(Q(mx, my, mx + mw, my + mh), radius=rad * q, fill=(225, 40, 50, 255))
    b.rounded_rectangle(Q(mx + mw * 0.04, my + mh * 0.02, mx + mw * 0.96, my + mh * 0.1), radius=rad * 0.5 * q,
                        fill=(255, 255, 255, 255))
    b.rounded_rectangle(Q(g["gx0"] - mw * 0.02, g["gy0"] - mw * 0.02, g["gx0"] + g["gw"] + mw * 0.02, g["gy0"] + g["gh"] + mw * 0.02),
                        radius=rad * 0.5 * q, fill=(200, 205, 215, 255))
    b.rectangle(Q(g["gx0"], g["gy0"], g["gx0"] + g["gw"], g["gy0"] + g["gh"]), fill=(225, 238, 250, 255))
    # 層板
    for r in range(3):
        y_ = g["gy0"] + g["gh"] * (r + 1) / 3 - g["gh"] * 0.06
        b.rectangle(Q(g["gx0"], y_, g["gx0"] + g["gw"], y_ + g["gh"] * 0.025), fill=(160, 170, 185, 255))
    # 按鈕列＋投幣口
    by_ = g["gy0"] + g["gh"] + mh * 0.035
    for k in range(6):
        bx_ = mx + mw * (0.12 + k * 0.1)
        b.rounded_rectangle(Q(bx_, by_, bx_ + mw * 0.07, by_ + mh * 0.03), radius=mh * 0.008 * q, fill=(250, 250, 250, 255))
    b.rounded_rectangle(Q(mx + mw * 0.78, by_, mx + mw * 0.9, by_ + mh * 0.07), radius=mh * 0.01 * q, fill=(60, 60, 70, 255))
    b.rectangle(Q(mx + mw * 0.835, by_ + mh * 0.012, mx + mw * 0.845, by_ + mh * 0.055), fill=(15, 15, 20, 255))
    s0, s1, s2, s3 = g["slot"]
    b.rounded_rectangle(Q(s0, s1, s2, s3), radius=(s3 - s1) * 0.25 * q, fill=(40, 40, 48, 255))
    b.rounded_rectangle(Q(s0 + mw * 0.02, s1 + (s3 - s1) * 0.2, s2 - mw * 0.02, s3 - (s3 - s1) * 0.15),
                        radius=(s3 - s1) * 0.15 * q, fill=(12, 12, 16, 255))
    im.alpha_composite(big.resize((W, H), Image.LANCZOS))
    _text(im, (mx + mw / 2, my + mh * 0.06), "DRINK ♥ MEMORY", max(8, int(mh * 0.045)), fill=(220, 40, 50),
          kind="title", shadow=False)
    return im


@_sc("自動販賣機")
def _vending(x: Ctx):
    """販賣機：選到的商品格閃燈 → 掉下去 → 照片卡從取物口彈出變大到中間，一句話。"""
    W, H = x.W, x.H
    S = min(W, H)
    land = W >= H
    ps = _parts(x.text, SCENES["自動販賣機"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _vend_geo(W, H)
    im = _vend_bg(W, H).copy()
    d = _dr(im)
    order = [4, 0, 8, 2, 6, 1, 7, 3, 5]
    cell_of = {k: order[k % 9] for k in range(n)}
    t_sel = min(0.6, seg * 0.18)
    t_fall = min(0.4, seg * 0.12)
    t_pop = min(0.6, seg * 0.18)
    tf0, tp0 = t_sel, t_sel + t_fall
    # 商品：9 格（前面的素材依序放，選過的格子空了）
    for k in range(9):
        cx0, cy0, cw, ch = _vend_cell(g, k)
        src = None
        for j in range(n):
            if cell_of[j] == k:
                src = j
        real = src is not None
        if not real:
            src = (k + 3) % max(1, len(x.media))
            gone = False
        else:
            gone = src < i or (src == i and lt >= tf0)
        if not gone:
            th = x.img(src, max(2, int(cw)), max(2, int(ch)))
            _ac(im, Image.fromarray(th).convert("RGBA"), int(cx0), int(cy0))
        if real and src == i and lt < tf0 and int(lt * 10) % 2 == 0:
            d.rectangle([cx0 - S * 0.006, cy0 - S * 0.006, cx0 + cw + S * 0.006, cy0 + ch + S * 0.006],
                        outline=(255, 210, 60, 255), width=max(2, int(S * 0.006)))
        # 價格小牌
        py_ = cy0 + ch + (g["gh"] / 3) * 0.05
        d.rounded_rectangle([cx0 + cw * 0.2, py_, cx0 + cw * 0.8, py_ + (g["gh"] / 3) * 0.12], radius=S * 0.004,
                            fill=(40, 40, 50, 255))
        _text(im, (cx0 + cw / 2, py_ + (g["gh"] / 3) * 0.06), "$" + str(10 + k * 5), max(6, int(g["gh"] * 0.03)),
              fill=(120, 255, 140), kind="latin", shadow=False)
    # 掉下去
    if tf0 <= lt < tp0:
        cx0, cy0, cw, ch = _vend_cell(g, cell_of[i])
        u = (lt - tf0) / t_fall
        yy_ = cy0 + (g["gy0"] + g["gh"] - ch - cy0) * u * u
        th = x.img(i, max(2, int(cw)), max(2, int(ch)))
        _ac(im, Image.fromarray(th).convert("RGBA"), int(cx0), int(yy_))
    # 玻璃反光
    gl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gl)
    gx0, gy0, gw, gh = g["gx0"], g["gy0"], g["gw"], g["gh"]
    gd.polygon([(gx0 + gw * 0.55, gy0), (gx0 + gw * 0.7, gy0), (gx0 + gw * 0.3, gy0 + gh), (gx0 + gw * 0.15, gy0 + gh)],
               fill=(255, 255, 255, 40))
    im.alpha_composite(gl)
    # 照片卡從取物口彈出來變大
    if lt >= tp0 or (i > 0 and lt < t_sel):
        k_i = i if lt >= tp0 else i - 1
        u = _back(min(1.0, (lt - tp0) / t_pop), 1.4) if lt >= tp0 else 1.0
        out_a = 1.0
        if lt < t_sel:                              # 上一張縮回去淡掉
            out_a = 1 - lt / t_sel
        s0, s1, s2, s3 = g["slot"]
        cw_ = S * (0.62 if land else 0.66)
        ch_ = cw_ * (0.78 if land else 1.0)
        tx_, ty_ = (W * 0.68, H * 0.42) if land else (W / 2, H * 0.42)
        cx_ = (s0 + s2) / 2 + (tx_ - (s0 + s2) / 2) * u
        cy_ = (s1 + s3) / 2 + (ty_ - (s1 + s3) / 2) * u
        sc_ = 0.15 + 0.85 * max(0.0, u)
        if out_a > 0 and sc_ > 0.05:
            # 背景變暗
            if not land:
                dim = Image.new("RGBA", (W, H), (0, 0, 0, int(120 * min(1.0, max(0.0, u)) * out_a)))
                im.alpha_composite(dim)
            pw, ph_ = max(4, int(cw_ * sc_)), max(4, int(ch_ * sc_))
            card = _card_img(x.img(k_i, pw, ph_), max(2, int(S * 0.012 * sc_)), max(2, int(S * 0.012 * sc_)))
            if out_a < 1:
                card.putalpha(card.getchannel("A").point(lambda v: int(v * out_a)))
            _drop(im, card, cx_, cy_, (1 - min(1.0, u)) * -8 + (2 if k_i % 2 else -2), shadow=0.5)
            if lt >= tp0:
                line = ps[i % len(ps)]
                ta = _out((lt - tp0 - t_pop * 0.6) / 0.4) if lt > tp0 + t_pop * 0.6 else 0.0
                if i < n - 1 and lt > seg - 0.25:
                    ta *= max(0.0, (seg - lt) / 0.25)
                if ta > 0:
                    k_ = _k(line, "round")
                    ty2 = ty_ + ch_ / 2 + S * 0.03 + (H - (ty_ + ch_ / 2)) * 0.32
                    fs = min(_fit(line, k_, W * (0.5 if land else 0.84), (H - (ty_ + ch_ / 2)) * 0.5), int(S * 0.1))
                    _text(im, (tx_, ty2 + (1 - ta) * S * 0.03), line, fs, fill=(255, 255, 255), kind=k_,
                          stroke=max(2, fs // 12), stroke_fill=(220, 40, 50), alpha=int(255 * ta))
    return _np(im)


# -------- 老電視轉台
def _crt_geo(W, H):
    land = W >= H
    if land:
        tw = H * 1.02
        th = tw * 0.74
        cx, cy = W * 0.5, H * 0.46
    else:
        tw = W * 0.9
        th = tw * 0.82
        cx, cy = W * 0.5, H * 0.5
    sx0, sy0 = cx - tw * 0.43, cy - th * 0.4
    sw, sh = tw * 0.66, th * 0.78
    return dict(tw=tw, th=th, cx=cx, cy=cy, x0=cx - tw / 2, y0=cy - th / 2, sx0=sx0, sy0=sy0, sw=sw, sh=sh)


@lru_cache(maxsize=4)
def _crt_room(W, H):
    """懷舊客廳：花紋壁紙、木頭電視櫃、映像管電視外殼（螢幕是透明洞），回傳 (背景, 外殼 RGBA)。"""
    g = _crt_geo(W, H)
    S = min(W, H)
    wall = np.zeros((H, W, 3), np.float32) + np.array((196, 170, 128), np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    pat = (np.sin(xx / S * 60) * np.sin(yy / S * 60) > 0.6).astype(np.float32)
    wall -= pat[..., None] * 14
    stripe = ((xx / S * 9) % 1 < 0.08).astype(np.float32)
    wall -= stripe[..., None] * 10
    im = Image.fromarray(np.clip(wall, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    # 電視櫃
    cab_y = g["y0"] + g["th"] + S * 0.01
    wood = Image.fromarray(np.ascontiguousarray(_wood(W, H, 5)[int(cab_y):])).convert("RGBA")
    im.alpha_composite(wood, (0, int(cab_y)))
    # 小擺設：左邊花瓶，右邊時鐘
    vx = g["x0"] - S * 0.1 if W >= H else W * 0.1
    if vx > S * 0.04:
        d.rounded_rectangle([vx - S * 0.035, cab_y - S * 0.12, vx + S * 0.035, cab_y], radius=S * 0.02, fill=(60, 110, 150, 255))
        for k in range(3):
            a = -0.5 + k * 0.5
            fx_, fy_ = vx + math.sin(a) * S * 0.06, cab_y - S * 0.16 - math.cos(a) * S * 0.04
            d.line([(vx, cab_y - S * 0.11), (fx_, fy_)], fill=(70, 120, 60, 255), width=max(1, int(S * 0.005)))
            d.ellipse([fx_ - S * 0.022, fy_ - S * 0.022, fx_ + S * 0.022, fy_ + S * 0.022], fill=(230, 90, 90, 255))
    # 電視外殼（2 倍超取樣）
    q = 2
    big = Image.new("RGBA", (W * q, H * q), (0, 0, 0, 0))
    b = ImageDraw.Draw(big)
    Q = lambda *v: [a * q for a in v]
    x0, y0, tw, th = g["x0"], g["y0"], g["tw"], g["th"]
    # 天線
    ax, ay = g["cx"], y0
    for a in (-0.6, 0.5):
        b.line(Q(ax, ay, ax + math.sin(a) * th * 0.55, ay - math.cos(a) * th * 0.55), fill=(170, 170, 175, 255), width=max(2, int(S * 0.005 * q)))
    b.ellipse(Q(ax - S * 0.04, ay - S * 0.03, ax + S * 0.04, ay + S * 0.01), fill=(50, 50, 55, 255))
    # 腳
    for fx_ in (x0 + tw * 0.12, x0 + tw * 0.85):
        b.rectangle(Q(fx_, y0 + th - 1, fx_ + tw * 0.03, y0 + th + S * 0.012), fill=(40, 28, 20, 255))
    b.rounded_rectangle(Q(x0, y0, x0 + tw, y0 + th), radius=tw * 0.05 * q, fill=(120, 78, 44, 255))
    b.rounded_rectangle(Q(x0 + tw * 0.015, y0 + th * 0.02, x0 + tw * 0.985, y0 + th * 0.98), radius=tw * 0.045 * q,
                        fill=(150, 100, 58, 255))
    sx0, sy0, sw, sh = g["sx0"], g["sy0"], g["sw"], g["sh"]
    e = S * 0.02
    b.rounded_rectangle(Q(sx0 - e, sy0 - e, sx0 + sw + e, sy0 + sh + e), radius=sw * 0.1 * q, fill=(30, 30, 32, 255))
    b.rounded_rectangle(Q(sx0, sy0, sx0 + sw, sy0 + sh), radius=sw * 0.09 * q, fill=(0, 0, 0, 0))
    # 右邊控制面板
    px0 = sx0 + sw + e * 2.2
    px1 = x0 + tw * 0.96
    b.rounded_rectangle(Q(px0, sy0 - e, px1, sy0 + sh + e), radius=S * 0.01 * q, fill=(205, 195, 175, 255))
    for k in range(6):
        yk = sy0 + sh * (0.55 + k * 0.075)
        b.line(Q(px0 + (px1 - px0) * 0.15, yk, px1 - (px1 - px0) * 0.15, yk), fill=(120, 110, 100, 255), width=max(1, int(S * 0.004 * q)))
    shell = big.resize((W, H), Image.LANCZOS)
    # 螢幕洞（玻璃反光另外畫）
    return im, shell, (px0, px1)


@lru_cache(maxsize=4)
def _crt_mask(W, H):
    """螢幕：圓角遮罩、暗角、掃描線（float32）。"""
    g = _crt_geo(W, H)
    sw, sh = max(4, int(g["sw"])), max(4, int(g["sh"]))
    m = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, sw - 1, sh - 1], radius=int(sw * 0.09), fill=255)
    a = np.asarray(m, np.float32)[..., None] / 255
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    v = 1 - 0.55 * np.clip((((xx / sw - 0.5) * 2) ** 2 + ((yy / sh - 0.5) * 2) ** 2 - 0.35) / 1.65, 0, 1)
    scan = 1 - 0.18 * ((yy.astype(np.int32) // max(1, sh // 160)) % 2)
    return a, (v * scan)[..., None].astype(np.float32)


@_sc("老電視轉台")
def _old_tv(x: Ctx):
    """映像管電視：照片在螢幕上，轉台雪花＋滾動黑條，旋鈕轉一格，綠色頻道號碼，老字幕一句話。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["老電視轉台"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _crt_geo(W, H)
    room, shell, (px0, px1) = _crt_room(W, H)
    im = room.copy()
    sw, sh = max(4, int(g["sw"])), max(4, int(g["sh"]))
    sx0, sy0 = int(g["sx0"]), int(g["sy0"])
    t_sw = min(0.45, seg * 0.14) if i > 0 else min(0.35, seg * 0.1)
    rnd = np.random.default_rng(int(x.lt * 30) + x.seed)
    pic = x.img(i, sw, sh).astype(np.float32)
    if lt < t_sw:
        u = lt / t_sw
        snow = rnd.integers(0, 255, (sh // 2 + 1, sw // 2 + 1), dtype=np.uint8)
        snow = cv2.resize(snow, (sw, sh), interpolation=cv2.INTER_NEAREST).astype(np.float32)[..., None]
        mix = math.sin(u * math.pi) if i > 0 else 1 - u
        scr = pic * (1 - mix) + snow * mix
        # 滾動黑條
        by = int((u * 1.6 % 1) * sh)
        bh = max(2, int(sh * 0.12))
        scr[max(0, by - bh):by] *= 0.35
    else:
        scr = pic
        # 偶爾一條細亮線往下跑
        ly = int((x.lt * 0.35 % 1) * sh)
        scr[ly:ly + max(1, sh // 120)] *= 1.18
    a, vig = _crt_mask(W, H)
    scr = np.clip(scr * vig * 1.05 + 6, 0, 255)
    scr_im = Image.fromarray(np.clip(scr, 0, 255).astype(np.uint8)).convert("RGBA")
    scr_im.putalpha(Image.fromarray((a[..., 0] * 255).astype(np.uint8)))
    # 頻道號碼＋老字幕（畫在螢幕上）
    ch = f"CH {i + 3:02d}"
    if lt < t_sw + 1.6:
        _text(scr_im, (sw * 0.86, sh * 0.12), ch, max(8, int(sh * 0.09)), fill=(90, 255, 120), kind="latin",
              stroke=max(1, int(sh * 0.006)), stroke_fill=(0, 60, 0), shadow=False)
    line = ps[i % len(ps)]
    ta = _out((lt - t_sw) / 0.35) if lt > t_sw else 0.0
    if i < n - 1 and lt > seg - 0.25:
        ta *= max(0.0, (seg - lt) / 0.25)
    if ta > 0:
        k_ = _k(line, "title")
        fs = min(_fit(line, k_, sw * 0.84, sh * 0.13), int(S * 0.08))
        _text(scr_im, (sw / 2, sh * 0.86), line, fs, fill=(255, 255, 255), kind=k_, stroke=max(2, fs // 10),
              stroke_fill=(0, 0, 0), shadow=False, alpha=int(255 * ta))
    im.alpha_composite(scr_im, (sx0, sy0))
    # 螢幕玻璃反光
    gl = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    ImageDraw.Draw(gl).ellipse([-sw * 0.2, -sh * 0.5, sw * 0.7, sh * 0.35], fill=(255, 255, 255, 22))
    gl.putalpha(Image.fromarray(np.minimum(np.asarray(gl.getchannel("A")), (a[..., 0] * 255).astype(np.uint8))))
    im.alpha_composite(gl, (sx0, sy0))
    im.alpha_composite(shell)
    # 旋鈕：轉台時轉一格
    d = ImageDraw.Draw(im, "RGBA")
    kr = min((px1 - px0) * 0.33, g["sh"] * 0.12)
    kx = (px0 + px1) / 2
    for kk, ky in enumerate((g["sy0"] + g["sh"] * 0.14, g["sy0"] + g["sh"] * 0.38)):
        d.ellipse([kx - kr, ky - kr, kx + kr, ky + kr], fill=(60, 50, 45, 255))
        d.ellipse([kx - kr * 0.8, ky - kr * 0.8, kx + kr * 0.8, ky + kr * 0.8], fill=(95, 82, 72, 255))
        base = i * 30 if kk == 0 else 40
        ang = math.radians(base + (30 * _e(lt / t_sw) - 30 if (kk == 0 and lt < t_sw and i > 0) else 0) - 90)
        d.line([(kx, ky), (kx + math.cos(ang) * kr * 0.75, ky + math.sin(ang) * kr * 0.75)], fill=(240, 235, 220, 255),
               width=max(2, int(kr * 0.18)))
    return _np(im)


# ================================================================ v3.32 滾筒洗衣機、復古打字機
SCENES.update({
    "滾筒洗衣機": (4, "把煩惱丟進去|洗一洗|全部變乾淨|{year} 清爽出發",
              "洗衣店裡的滾筒洗衣機：照片在圓形玻璃門裡轉啊轉（泡泡、水波），慢慢停下來轉正，"
              "面板顯示 DONE，旁邊一句話（搞笑、生活、日常、朋友；字：一張一句）"),
    "復古打字機": (4, "親愛的你|這是我們的故事|每一個字都是想念|{year} 未完待續",
              "書桌上的老打字機：紙捲上來露出照片，下面一個字一個字打出來（紙跟著往左移），"
              "打完「叮」一聲回到中間，換下一張紙（回憶、家人、旅行、情書；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 滾筒洗衣機
def _wash_geo(W, H):
    land = W >= H
    if land:
        bh = H * 0.86
        bw = bh * 0.78
        cx = W * 0.34
    else:
        bw = W * 0.8
        bh = min(H * 0.62, bw * 1.2)
        cx = W * 0.5
    y0 = H * 0.08 if land else max(H * 0.06, H * 0.42 - bh / 2)
    x0 = cx - bw / 2
    pnl = bh * 0.17
    dr = min(bw * 0.36, (bh - pnl) * 0.36)
    dcx, dcy = cx, y0 + pnl + (bh - pnl) * 0.48
    return dict(land=land, x0=x0, y0=y0, bw=bw, bh=bh, cx=cx, pnl=pnl, dr=dr, dcx=dcx, dcy=dcy)


@lru_cache(maxsize=4)
def _wash_room(W, H):
    """洗衣店：薄荷綠磁磚牆、地板、旁邊一台洗衣機的邊、白色洗衣機機身（門是透明洞）。回傳 (背景, 機身 RGBA)。"""
    g = _wash_geo(W, H)
    S = min(W, H)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    wall = np.zeros((H, W, 3), np.float32) + np.array((176, 222, 210), np.float32)
    t_ = S * 0.09
    grout = (((xx % t_) < max(1.0, S * 0.004)) | ((yy % t_) < max(1.0, S * 0.004))).astype(np.float32)
    wall -= grout[..., None] * 26
    wall *= (1 - 0.22 * ((xx / W - 0.5) ** 2 + (yy / H - 0.4) ** 2))[..., None]
    floor_y = g["y0"] + g["bh"] - S * 0.01
    fl = yy >= floor_y
    chk = (((xx // (S * 0.08)) + ((yy - floor_y) // (S * 0.05))) % 2).astype(np.float32)
    fade = np.clip((yy[fl] - floor_y) / max(1.0, H - floor_y), 0, 1)[:, None]
    wall[fl] = (np.array((222, 220, 212), np.float32) - chk[fl][:, None] * 22) * (1 - 0.25 * fade)
    im = Image.fromarray(np.clip(wall, 0, 255).astype(np.uint8)).convert("RGBA")
    # 機身（2 倍超取樣）
    q = 2
    big = Image.new("RGBA", (W * q, H * q), (0, 0, 0, 0))
    b = ImageDraw.Draw(big)
    Q = lambda *v: [a * q for a in v]
    x0, y0, bw, bh, pnl = g["x0"], g["y0"], g["bw"], g["bh"], g["pnl"]
    # 旁邊另一台（只露一半，畫面寬才畫）
    for sx in ((x0 - bw * 1.04,) if g["land"] else ()) + ((x0 + bw * 1.04,) if g["land"] and x0 + bw * 2.04 < W * 0.62 else ()):
        b.rounded_rectangle(Q(sx, y0, sx + bw, y0 + bh), radius=bw * 0.05 * q, fill=(222, 226, 230, 255))
        b.ellipse(Q(sx + bw / 2 - g["dr"], g["dcy"] - g["dr"], sx + bw / 2 + g["dr"], g["dcy"] + g["dr"]), fill=(150, 160, 170, 255))
    b.rounded_rectangle(Q(x0 + bw * 0.02, y0 + bh * 0.02, x0 + bw * 1.02, y0 + bh + S * 0.012), radius=bw * 0.05 * q,
                        fill=(0, 0, 0, 60))
    b.rounded_rectangle(Q(x0, y0, x0 + bw, y0 + bh), radius=bw * 0.05 * q, fill=(246, 247, 249, 255))
    b.rounded_rectangle(Q(x0, y0, x0 + bw, y0 + pnl), radius=bw * 0.05 * q, fill=(232, 235, 240, 255))
    b.rectangle(Q(x0, y0 + pnl - bh * 0.01, x0 + bw, y0 + pnl), fill=(210, 214, 220, 255))
    # 洗衣精抽屜、旋鈕
    b.rounded_rectangle(Q(x0 + bw * 0.06, y0 + pnl * 0.25, x0 + bw * 0.3, y0 + pnl * 0.75), radius=pnl * 0.08 * q,
                        fill=(215, 220, 226, 255), outline=(190, 196, 204, 255), width=max(1, int(q * S * 0.002)))
    kx, ky, kr = x0 + bw * 0.84, y0 + pnl * 0.5, pnl * 0.3
    b.ellipse(Q(kx - kr, ky - kr, kx + kr, ky + kr), fill=(200, 205, 212, 255))
    b.ellipse(Q(kx - kr * 0.78, ky - kr * 0.78, kx + kr * 0.78, ky + kr * 0.78), fill=(238, 240, 244, 255))
    b.line(Q(kx, ky, kx, ky - kr * 0.7), fill=(90, 100, 110, 255), width=max(2, int(kr * 0.15 * q)))
    # 門：鉻圈＋洞
    dcx, dcy, dr = g["dcx"], g["dcy"], g["dr"]
    R1 = dr * 1.2
    b.ellipse(Q(dcx - R1, dcy - R1, dcx + R1, dcy + R1), fill=(150, 156, 166, 255))
    b.ellipse(Q(dcx - R1 * 0.95, dcy - R1 * 0.95, dcx + R1 * 0.95, dcy + R1 * 0.95), fill=(214, 219, 226, 255))
    b.ellipse(Q(dcx - dr * 1.04, dcy - dr * 1.04, dcx + dr * 1.04, dcy + dr * 1.04), fill=(60, 66, 76, 255))
    b.ellipse(Q(dcx - dr, dcy - dr, dcx + dr, dcy + dr), fill=(0, 0, 0, 0))
    # 門把
    b.rounded_rectangle(Q(dcx + R1 * 0.82, dcy - dr * 0.28, dcx + R1 * 1.02, dcy + dr * 0.28), radius=dr * 0.06 * q,
                        fill=(170, 176, 186, 255))
    shell = big.resize((W, H), Image.LANCZOS)
    return im, shell


@lru_cache(maxsize=4)
def _wash_mask(W, H):
    g = _wash_geo(W, H)
    D = max(4, int(g["dr"] * 2))
    yy, xx = np.mgrid[0:D, 0:D].astype(np.float32)
    rr = np.sqrt((xx - D / 2 + 0.5) ** 2 + (yy - D / 2 + 0.5) ** 2) / (D / 2)
    a = np.clip((1 - rr) * D * 0.5, 0, 1)
    shade = 1 - 0.45 * np.clip((rr - 0.55) / 0.45, 0, 1) ** 1.5
    return a.astype(np.float32), shade[..., None].astype(np.float32)


@_sc("滾筒洗衣機")
def _washer(x: Ctx):
    """照片在洗衣機門裡轉（越轉越慢、停下轉正），泡泡＋水波，面板倒數 → DONE，一句話。"""
    W, H = x.W, x.H
    S = min(W, H)
    ps = _parts(x.text, SCENES["滾筒洗衣機"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _wash_geo(W, H)
    room, shell = _wash_room(W, H)
    im = room.copy()
    D = max(4, int(g["dr"] * 2))
    a, shade = _wash_mask(W, H)
    t_spin = max(0.3, seg * 0.55)
    u = min(1.0, lt / t_spin)
    turns = 3
    ang = 360 * turns * _out(u)
    spd = turns * 3 * (1 - u) ** 2 / t_spin            # 每秒幾圈（大概）
    pic = x.img(i, D, D).astype(np.float32)
    c_ = (D / 2 - 0.5, D / 2 - 0.5)
    if spd > 0.25:
        acc = np.zeros_like(pic)
        k_n = 4
        sw_ = min(40.0, spd * 24)
        for k in range(k_n):
            M = cv2.getRotationMatrix2D(c_, ang + sw_ * (k / (k_n - 1) - 0.5), 1.0)
            acc += cv2.warpAffine(pic, M, (D, D), borderMode=cv2.BORDER_REFLECT)
        rot = acc / k_n
    else:
        M = cv2.getRotationMatrix2D(c_, ang, 1.0)
        rot = cv2.warpAffine(pic, M, (D, D), borderMode=cv2.BORDER_REFLECT)
    # 水：下半部偏藍，水面波浪（轉的時候才有）
    wet = max(0.0, 1 - u * 1.25)
    if wet > 0:
        yy = np.arange(D, dtype=np.float32)[:, None]
        xx = np.arange(D, dtype=np.float32)[None, :]
        lvl = D * (0.62 + 0.05 * np.sin(xx / D * 9 + x.lt * 7))
        wm = np.clip((yy - lvl) / max(2.0, D * 0.02), 0, 1) * wet
        rot = rot * (1 - wm[..., None] * 0.45) + np.array((90, 170, 220), np.float32) * (wm[..., None] * 0.45)
    rot = rot * shade
    disk = Image.fromarray(np.clip(rot, 0, 255).astype(np.uint8)).convert("RGBA")
    # 泡泡
    if wet > 0:
        dd = _dr(disk)
        rnd = random.Random(i * 31 + x.seed)
        for k in range(26):
            bx = rnd.uniform(0.1, 0.9) * D
            by = D * rnd.uniform(0.58, 0.95) + math.sin(x.lt * 5 + k) * D * 0.015
            br = D * rnd.uniform(0.02, 0.06)
            al = int(200 * wet)
            dd.ellipse([bx - br, by - br, bx + br, by + br], fill=(255, 255, 255, al // 2), outline=(255, 255, 255, al),
                       width=max(1, int(br * 0.15)))
    disk.putalpha(Image.fromarray((a * 255).astype(np.uint8)))
    ox, oy = int(g["dcx"] - D / 2), int(g["dcy"] - D / 2)
    # 機身晃動
    jig = math.sin(x.lt * 60) * S * 0.003 * min(1.0, spd / 2)
    im.alpha_composite(disk, (ox + int(jig), oy))
    # 玻璃反光
    gl = Image.new("RGBA", (D, D), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gl)
    gd.ellipse([D * 0.12, D * 0.08, D * 0.62, D * 0.42], fill=(255, 255, 255, 34))
    gd.arc([D * 0.06, D * 0.06, D * 0.94, D * 0.94], 200, 250, fill=(255, 255, 255, 120), width=max(2, int(D * 0.02)))
    gl.putalpha(Image.fromarray(np.minimum(np.asarray(gl.getchannel("A")), (a * 255).astype(np.uint8))))
    im.alpha_composite(gl, (ox + int(jig), oy))
    _ac(im, shell, int(jig), 0)
    # 面板顯示：轉的時候倒數，停了 DONE（綠）
    x0, y0, bw, pnl = g["x0"], g["y0"], g["bw"], g["pnl"]
    d = _dr(im)
    lx0, ly0, lx1, ly1 = x0 + bw * 0.38, y0 + pnl * 0.28, x0 + bw * 0.7, y0 + pnl * 0.72
    d.rounded_rectangle([lx0, ly0, lx1, ly1], radius=pnl * 0.08, fill=(24, 30, 36, 255))
    if u < 1:
        txt, col = f"0:{max(0, int((1 - u) * 59)):02d}", (255, 170, 60)
    else:
        txt, col = "DONE", (110, 255, 140)
    _text(im, ((lx0 + lx1) / 2, (ly0 + ly1) / 2), txt, max(7, int((ly1 - ly0) * 0.62)), fill=col, kind="latin", shadow=False)
    # 停下來「叮」：門外一圈光
    if u >= 1 and lt - t_spin < 0.4:
        p_ = (lt - t_spin) / 0.4
        rr_ = g["dr"] * (1.25 + 0.3 * p_)
        d.ellipse([g["dcx"] - rr_, g["dcy"] - rr_, g["dcx"] + rr_, g["dcy"] + rr_], outline=(255, 255, 255, int(200 * (1 - p_))),
                  width=max(2, int(S * 0.008)))
    # 一句話
    line = ps[i % len(ps)]
    ta = _out((lt - t_spin * 0.85) / 0.4) if lt > t_spin * 0.85 else 0.0
    if i < n - 1 and lt > seg - 0.25:
        ta *= max(0.0, (seg - lt) / 0.25)
    if ta > 0:
        k_ = _k(line, "round")
        if g["land"]:
            tx0 = g["x0"] + g["bw"] + S * 0.06
            bx_w = W - tx0 - S * 0.05
            fs = min(_fit(line, k_, bx_w, H * 0.16), int(S * 0.12))
            cx_, cy_ = tx0 + bx_w / 2, H * 0.45
        else:
            top = g["y0"] + g["bh"] + S * 0.02
            fs = min(_fit(line, k_, W * 0.86, (H - top) * 0.4), int(S * 0.12))
            cx_, cy_ = W / 2, top + (H - top) * 0.5
        _text(im, (cx_, cy_ + (1 - ta) * S * 0.03), line, fs, fill=(26, 92, 124), kind=k_, stroke=max(2, fs // 9),
              stroke_fill=(255, 255, 255), alpha=int(255 * ta))
    return _np(im)


# -------- 復古打字機
def _tw_geo(W, H):
    land = W >= H
    S = min(W, H)
    if land:
        pw = S * 0.74
        py = H * 0.74
    else:
        pw = W * 0.8
        py = H * 0.64
    phw = pw * 0.84
    phh = phw * (0.66 if land else 0.86)
    mt = pw * 0.07
    lh = pw * 0.15
    bm = lh * 0.75                                   # 字下面的紙（藏在滾筒後面）
    full = mt + phh + pw * 0.04 + lh + bm
    return dict(land=land, S=S, pw=pw, py=py, phw=phw, phh=phh, mt=mt, lh=lh, bm=bm, full=full, cx=W / 2)


@lru_cache(maxsize=4)
def _tw_desk(W, H):
    """木頭書桌＋檯燈暖光（背景）。"""
    S = min(W, H)
    wood = _wood(W, H, 9).astype(np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    lamp = 0.55 + 0.6 * np.exp(-(((xx - W * 0.82) / (S * 0.7)) ** 2 + ((yy - H * 0.1) / (S * 0.7)) ** 2))
    wood = wood * lamp[..., None] * np.array((1.08, 1.0, 0.88), np.float32)
    im = Image.fromarray(np.clip(wood, 0, 255).astype(np.uint8)).convert("RGBA")
    g = _tw_geo(W, H)
    side = (W - g["pw"] * 1.42) / 2
    if side > S * 0.3:
        # 左邊：一疊打好字的信紙＋鋼筆；右邊：咖啡杯
        for k, ang in enumerate((-12, -4, 6)):
            sw_, sh_ = int(S * 0.3), int(S * 0.4)
            sheet = Image.fromarray(_paper(sw_, sh_, (240, 234, 220), 20 + k, 5)).convert("RGBA")
            sd = ImageDraw.Draw(sheet)
            for j in range(9):
                yj = sh_ * (0.12 + j * 0.085)
                sd.line([(sw_ * 0.12, yj), (sw_ * (0.88 - (j % 3) * 0.12), yj)], fill=(120, 110, 100), width=max(1, S // 300))
            _drop(im, sheet, side * 0.5 + k * S * 0.02, H * 0.4 + k * S * 0.03, ang, shadow=0.45)
        d = ImageDraw.Draw(im, "RGBA")
        px_, py_ = side * 0.5, H * 0.78
        d.line([(px_ - S * 0.14, py_ + S * 0.05), (px_ + S * 0.12, py_ - S * 0.04)], fill=(20, 20, 24, 255), width=max(3, int(S * 0.022)))
        d.line([(px_ + S * 0.08, py_ - S * 0.027), (px_ + S * 0.12, py_ - S * 0.04)], fill=(210, 180, 90, 255), width=max(3, int(S * 0.022)))
        mx_, my_, r_ = W - side * 0.5, H * 0.45, S * 0.11
        d.ellipse([mx_ - r_ * 1.05 + S * 0.01, my_ - r_ * 1.05 + S * 0.015, mx_ + r_ * 1.05 + S * 0.01, my_ + r_ * 1.05 + S * 0.015],
                  fill=(0, 0, 0, 70))
        d.ellipse([mx_ + r_ * 0.8, my_ - r_ * 0.3, mx_ + r_ * 1.45, my_ + r_ * 0.3], outline=(235, 232, 225, 255), width=max(3, int(r_ * 0.16)))
        d.ellipse([mx_ - r_, my_ - r_, mx_ + r_, my_ + r_], fill=(238, 235, 228, 255))
        d.ellipse([mx_ - r_ * 0.8, my_ - r_ * 0.8, mx_ + r_ * 0.8, my_ + r_ * 0.8], fill=(92, 56, 30, 255))
        d.ellipse([mx_ - r_ * 0.3, my_ - r_ * 0.45, mx_ + r_ * 0.1, my_ - r_ * 0.25], fill=(170, 120, 80, 160))
    return im


@lru_cache(maxsize=4)
def _tw_body(W, H):
    """打字機（墨綠機身、鉻色滾筒、兩邊旋鈕、一排排圓鍵），RGBA，畫在紙的前面。"""
    g = _tw_geo(W, H)
    S, pw, py, cx = g["S"], g["pw"], g["py"], g["cx"]
    q = 2
    big = Image.new("RGBA", (W * q, H * q), (0, 0, 0, 0))
    b = ImageDraw.Draw(big)
    Q = lambda *v: [a * q for a in v]
    bw = min(pw * 1.42, W * 0.94)
    top = py + pw * 0.02
    b.rounded_rectangle(Q(cx - bw / 2 - S * 0.01, top + S * 0.02, cx + bw / 2 + S * 0.01, H + S * 0.2), radius=S * 0.05 * q,
                        fill=(0, 0, 0, 90))
    b.polygon(Q(cx - bw * 0.42, top, cx + bw * 0.42, top, cx + bw * 0.52, H + 5, cx - bw * 0.52, H + 5), fill=(34, 66, 60, 255))
    b.rounded_rectangle(Q(cx - bw * 0.45, top, cx + bw * 0.45, top + pw * 0.16), radius=S * 0.03 * q, fill=(44, 82, 74, 255))
    # 品牌小牌
    b.rounded_rectangle(Q(cx - pw * 0.14, top + pw * 0.05, cx + pw * 0.14, top + pw * 0.11), radius=S * 0.008 * q,
                        fill=(200, 170, 90, 255))
    # 鍵盤：一排排圓鍵（下面超出畫面也沒關係）
    ky = top + pw * 0.22
    rows = 0
    while ky < H + pw * 0.05 and rows < 4:
        nk = 10 - rows % 2
        span = bw * (0.74 + rows * 0.04)
        kr = span / nk * 0.34
        for k in range(nk):
            kx = cx - span / 2 + span * (k + 0.5) / nk
            b.ellipse(Q(kx - kr * 1.1, ky - kr * 1.1 + kr * 0.25, kx + kr * 1.1, ky + kr * 1.1 + kr * 0.25), fill=(18, 22, 22, 255))
            b.ellipse(Q(kx - kr, ky - kr, kx + kr, ky + kr), fill=(28, 30, 30, 255), outline=(190, 190, 180, 255),
                      width=max(1, int(kr * 0.16 * q)))
            b.ellipse(Q(kx - kr * 0.62, ky - kr * 0.62, kx + kr * 0.62, ky + kr * 0.62), fill=(236, 230, 214, 255))
        ky += kr * 2.7
        rows += 1
    # 滾筒（鉻色圓柱）＋兩邊旋鈕
    rl = pw * 1.3
    rh = pw * 0.07
    shell = big.resize((W, H), Image.LANCZOS)
    yy = np.linspace(-1, 1, max(2, int(rh)), dtype=np.float32)
    shade = (0.35 + 0.65 * np.sqrt(np.clip(1 - yy ** 2, 0, 1))) ** 0.8
    hl = np.exp(-((yy + 0.45) / 0.18) ** 2) * 0.6
    col = np.clip((np.array((150, 150, 150), np.float32)[None, :] * shade[:, None] + 255 * hl[:, None]), 0, 255)
    roller = np.repeat(col[:, None, :], max(2, int(rl)), axis=1).astype(np.uint8)
    rim = Image.fromarray(roller).convert("RGBA")
    _ac(shell, rim, int(cx - rl / 2), int(py - rh * 0.5))
    d = ImageDraw.Draw(shell, "RGBA")
    for sgn in (-1, 1):
        kx = cx + sgn * (rl / 2 + rh * 0.4)
        d.ellipse([kx - rh * 0.6, py - rh * 0.75, kx + rh * 0.6, py + rh * 0.75], fill=(30, 30, 30, 255),
                  outline=(120, 120, 120, 255), width=max(1, int(rh * 0.08)))
    # 紙壓桿
    d.rectangle([cx - rl * 0.45, py - rh * 1.05, cx + rl * 0.45, py - rh * 0.8], fill=(200, 200, 205, 230))
    return shell


def _tw_paper(x: Ctx, k, typed, g, line, kind, fs):
    """一張紙（RGBA）：上面照片、下面打好的字（typed 個字）。"""
    pw, full = int(g["pw"]), int(g["full"])
    pap = Image.fromarray(_paper(pw, full, (246, 241, 228), 5 + k, 6)).convert("RGBA")
    phw, phh = int(g["phw"]), int(g["phh"])
    pic = x.img(k, phw, phh)
    pap.alpha_composite(Image.fromarray(pic).convert("RGBA"), (int((pw - phw) / 2), int(g["mt"])))
    d = ImageDraw.Draw(pap)
    d.rectangle([(pw - phw) / 2 - 1, g["mt"] - 1, (pw + phw) / 2, g["mt"] + phh], outline=(120, 110, 95), width=1)
    if typed > 0:
        f = _font(kind, fs)
        tw_ = d.textlength(line, font=f)
        x0 = pw / 2 - tw_ / 2
        d.text((x0, full - g["bm"] - g["lh"] * 0.5), line[:typed], font=f, fill=(34, 30, 28), anchor="lm")
    return pap


@_sc("復古打字機")
def _typewriter(x: Ctx):
    """紙捲上來露出照片 → 一個字一個字打（紙往左移）→「叮」回到中間 → 下一張紙把舊的推上去。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["復古打字機"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _tw_geo(W, H)
    S, pw, py, cx, full = g["S"], g["pw"], g["py"], g["cx"], g["full"]
    im = _tw_desk(W, H).copy()
    line = ps[i % len(ps)]
    kind = _k(line, "serif")
    fs = min(_fit(line, kind, pw * 0.86, g["lh"] * 0.62), int(S * 0.07))
    f = _font(kind, fs)
    tw_ = ImageDraw.Draw(Image.new("L", (4, 4))).textlength(line, font=f)
    t_in = min(0.8, seg * 0.22)
    t_type = min(max(0.6, len(line) * 0.12), seg * 0.5)
    t_ret = min(0.35, seg * 0.1)
    u_in = _e(lt / t_in)
    nch = len(line)
    typed = 0 if lt < t_in else min(nch, int((lt - t_in) / t_type * nch) + 1)
    if lt >= t_in + t_type:
        typed = nch
    # 紙往左移：打的位置永遠在中間；打完彈回中間
    f_w = (ImageDraw.Draw(Image.new("L", (4, 4))).textlength(line[:typed], font=f) if typed else 0)
    dx = tw_ / 2 - f_w
    if lt >= t_in + t_type:
        dx = -tw_ / 2 * (1 - _back(min(1.0, (lt - t_in - t_type) / t_ret), 1.2))
    vis = full * u_in
    # 上一張紙被推上去
    if i > 0 and lt < t_in:
        old = _tw_paper(x, i - 1, len(ps[(i - 1) % len(ps)]), g, ps[(i - 1) % len(ps)], _k(ps[(i - 1) % len(ps)], "serif"),
                        min(_fit(ps[(i - 1) % len(ps)], _k(ps[(i - 1) % len(ps)], "serif"), pw * 0.86, g["lh"] * 0.62), int(S * 0.07)))
        oy = py - full - vis
        _ac(im, old, int(cx - pw / 2), int(oy))
    if vis > 1:
        pap = _tw_paper(x, i, typed, g, line, kind, fs)
        crop = pap.crop((0, 0, pap.width, max(1, int(vis))))
        # 紙的陰影
        sh = Image.new("RGBA", crop.size, (0, 0, 0, 70))
        _ac(im, sh, int(cx - pw / 2 + dx + S * 0.01), int(py - vis + S * 0.01))
        _ac(im, crop, int(cx - pw / 2 + dx), int(py - vis))
    # 打字中：字錘打到的地方一個小閃
    im.alpha_composite(_tw_body(W, H))
    if t_in <= lt < t_in + t_type:
        ph = ((lt - t_in) / t_type * nch) % 1
        if ph < 0.35:
            d = ImageDraw.Draw(im, "RGBA")
            r_ = S * 0.012
            yk = py - g["bm"] - g["lh"] * 0.5
            d.ellipse([cx - r_, yk + g["lh"] * 0.2, cx + r_, yk + g["lh"] * 0.2 + r_ * 2], fill=(255, 240, 200, 110))
    # 打完「叮」：右上角小鈴鐺字
    if t_in + t_type <= lt < t_in + t_type + 0.6:
        p_ = (lt - t_in - t_type) / 0.6
        _text(im, (min(cx + pw * 0.7, W - S * 0.09), py - pw * 0.3 - p_ * S * 0.06), "叮！", max(8, int(S * 0.075)), fill=(255, 220, 120),
              kind="round", stroke=max(1, int(S * 0.004)), stroke_fill=(90, 60, 20), alpha=int(255 * (1 - p_)))
    return _np(im)


SCENES.update({
    "烤吐司機": (4, "早安|今天也要元氣滿滿|熱騰騰的好心情|{year} 美好的每一天",
             "早餐廚房的鉻色烤吐司機：壓下把手、槽口發出橘光，「叮」一聲照片吐司跳出來（吐司邊框），"
             "冒著熱氣，旁邊一句話（早安、生活、美食、家人；字：一張一句）"),
    "魔術帽": (4, "見證奇蹟的時刻|變！|最珍貴的回憶|{year} 魔法般的一年",
            "舞台聚光燈下的魔術帽：魔杖點一下、冒出一團煙，照片從帽子裡升起變大（金框、星星閃閃），"
            "旁邊一句金色的話（孩子、驚喜、生日、表演；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 烤吐司機
def _tst_geo(W, H):
    land = W >= H
    S = min(W, H)
    if land:
        cx = W * 0.34
        base = H * 0.93
        bw = S * 0.86
        bh = S * 0.24
        cw = S * 0.66
    else:
        cx = W * 0.5
        base = H * 0.5 + W * 0.62
        bw = W * 0.78
        bh = W * 0.24
        cw = W * 0.66
    ch = cw * 0.98
    top = base - bh
    slot_y = top + bh * 0.06
    return dict(land=land, S=S, cx=cx, base=base, bw=bw, bh=bh, top=top, cw=cw, ch=ch, slot_y=slot_y)


@lru_cache(maxsize=4)
def _tst_kitchen(W, H):
    """廚房：白色小磁磚牆（暖光）、木頭檯面、遠處果醬罐與馬克杯（不透明 RGBA）。"""
    g = _tst_geo(W, H)
    S = g["S"]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    wall = np.zeros((H, W, 3), np.float32) + np.array((242, 236, 226), np.float32)
    tw_, th_ = S * 0.12, S * 0.06
    row = (yy // th_)
    off = (row % 2) * tw_ * 0.5
    gl = max(1.0, S * 0.004)
    grout = ((((xx + off) % tw_) < gl) | ((yy % th_) < gl)).astype(np.float32)
    wall -= grout[..., None] * np.array((34, 36, 38), np.float32)
    sun = np.exp(-(((xx - W * 0.85) / (S * 0.9)) ** 2 + ((yy - H * 0.05) / (S * 0.8)) ** 2))
    wall = wall * (0.8 + 0.28 * sun)[..., None] * np.array((1.04, 1.0, 0.94), np.float32)
    ct = g["base"] - S * 0.035
    if ct < H:
        wd = _wood(W, max(2, int(H - ct) + 2), 11).astype(np.float32)
        wd = wd[: H - int(ct)]
        wall[int(ct):] = wd * 1.15
        wall[int(ct):int(ct) + max(2, int(S * 0.012))] = np.array((170, 122, 80), np.float32)
    im = Image.fromarray(np.clip(wall, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    # 遠處小東西（畫面夠寬才放）：果醬罐、馬克杯
    if g["land"]:
        jx, jy, jr = g["cx"] + g["bw"] * 0.62, ct, S * 0.06
        if jx + jr < W * 0.56:
            d.rounded_rectangle([jx - jr, jy - jr * 2.2, jx + jr, jy], radius=jr * 0.3, fill=(190, 40, 60, 235))
            d.rectangle([jx - jr * 1.05, jy - jr * 2.6, jx + jr * 1.05, jy - jr * 2.15], fill=(240, 240, 235, 255))
            d.rectangle([jx - jr * 0.6, jy - jr * 1.6, jx + jr * 0.6, jy - jr * 0.8], fill=(250, 245, 230, 255))
        mx = g["cx"] - g["bw"] * 0.62
        mr = S * 0.065
        if mx - mr * 1.6 > 0:
            d.ellipse([mx + mr * 0.6, ct - mr * 1.7, mx + mr * 1.5, ct - mr * 0.7], outline=(70, 130, 170, 255), width=max(2, int(mr * 0.2)))
            d.rounded_rectangle([mx - mr, ct - mr * 2.1, mx + mr, ct], radius=mr * 0.25, fill=(90, 150, 190, 255))
    # 檯面上的影子
    d.ellipse([g["cx"] - g["bw"] * 0.56, g["base"] - S * 0.03, g["cx"] + g["bw"] * 0.56, g["base"] + S * 0.04], fill=(0, 0, 0, 60))
    # 吐司機上面（槽口）：畫在照片後面
    cx, bw, top, bh = g["cx"], g["bw"], g["top"], g["bh"]
    d.rounded_rectangle([cx - bw * 0.48, top - bh * 0.06, cx + bw * 0.48, top + bh * 0.2], radius=bh * 0.12, fill=(196, 200, 206, 255))
    sw = g["cw"] * 1.08
    d.rounded_rectangle([cx - sw / 2, g["slot_y"] - bh * 0.04, cx + sw / 2, g["slot_y"] + bh * 0.07], radius=bh * 0.04,
                        fill=(24, 22, 22, 255))
    return im


@lru_cache(maxsize=4)
def _tst_body(W, H):
    """鉻色吐司機前面（RGBA）：直的金屬反光、黑色底座、旋鈕。把手另外畫（會動）。"""
    g = _tst_geo(W, H)
    cx, bw, bh, top, base, S = g["cx"], g["bw"], g["bh"], g["top"], g["base"], g["S"]
    x0, x1 = int(cx - bw / 2), int(cx + bw / 2)
    y0 = int(g["slot_y"] + bh * 0.07)
    hh, ww = max(2, int(base - y0)), max(2, x1 - x0)
    u = np.linspace(0, 1, ww, dtype=np.float32)[None, :]
    v = np.linspace(0, 1, hh, dtype=np.float32)[:, None]
    m = 150 + 70 * np.clip(np.sin(u * math.pi), 0, 1) ** 0.6 - 60 * (np.abs(u - 0.5) * 2) ** 3
    m = m + 70 * np.exp(-((u - 0.28) / 0.05) ** 2) + 40 * np.exp(-((u - 0.72) / 0.09) ** 2)
    m = m - 30 * v
    rgb = np.stack([m * 0.98, m * 1.0, m * 1.04], -1)
    rgb[int(hh * 0.86):] = np.array((34, 34, 36), np.float32)
    rgb = np.clip(rgb, 0, 255).astype(np.uint8)
    q = 2
    mk = Image.new("L", (ww * q, hh * q), 0)
    ImageDraw.Draw(mk).rounded_rectangle([0, -hh * q * 0.2, ww * q - 1, hh * q - 1], radius=int(bh * 0.18 * q), fill=255)
    mk = mk.resize((ww, hh), Image.LANCZOS)
    body = Image.fromarray(rgb).convert("RGBA")
    body.putalpha(mk)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    lay.alpha_composite(body, (x0, y0)) if x0 >= 0 else _ac(lay, body, x0, y0)
    d = ImageDraw.Draw(lay, "RGBA")
    # 旋鈕＋刻度
    kx, ky, kr = cx - bw * 0.3, y0 + hh * 0.55, bh * 0.11
    d.ellipse([kx - kr, ky - kr, kx + kr, ky + kr], fill=(40, 40, 44, 255), outline=(220, 220, 225, 255), width=max(1, int(kr * 0.15)))
    d.line([kx, ky, kx + kr * 0.6, ky - kr * 0.6], fill=(240, 240, 240, 255), width=max(1, int(kr * 0.2)))
    for k in range(5):
        a = math.radians(-150 + k * 30)
        d.ellipse([kx + math.cos(a) * kr * 1.6 - 1.5, ky + math.sin(a) * kr * 1.6 - 1.5,
                   kx + math.cos(a) * kr * 1.6 + 1.5, ky + math.sin(a) * kr * 1.6 + 1.5], fill=(60, 60, 64, 220))
    # 把手的直溝
    lx = cx + bw * 0.5 + max(2, S * 0.004)
    d.rounded_rectangle([lx - S * 0.006, y0 + hh * 0.12, lx + S * 0.006, y0 + hh * 0.78], radius=S * 0.004, fill=(60, 60, 64, 255))
    return lay


def _tst_slice_mask(w, h):
    """吐司片的形狀（L）：上面兩個圓弧、下面方的。"""
    q = 2
    m = Image.new("L", (w * q, h * q), 0)
    d = ImageDraw.Draw(m)
    W_, H_ = w * q, h * q
    r = W_ * 0.29
    d.ellipse([W_ * 0.02, H_ * 0.02, W_ * 0.02 + 2 * r, H_ * 0.02 + 2 * r * 0.9], fill=255)
    d.ellipse([W_ * 0.98 - 2 * r, H_ * 0.02, W_ * 0.98, H_ * 0.02 + 2 * r * 0.9], fill=255)
    d.rectangle([W_ * 0.3, H_ * 0.02, W_ * 0.7, H_ * 0.3], fill=255)
    d.rounded_rectangle([W_ * 0.07, H_ * 0.26, W_ * 0.93, H_ - 1], radius=int(W_ * 0.06), fill=255)
    return m.resize((w, h), Image.LANCZOS)


@lru_cache(maxsize=6)
def _tst_slice_shape(w, h):
    outer = _tst_slice_mask(w, h)
    k = max(3, int(w * 0.06)) | 1
    inner = Image.fromarray(cv2.erode(np.asarray(outer), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))))
    return outer, inner


_TST_CACHE = {}


def _tst_slice(x: Ctx, i, w, h):
    """一片照片吐司（RGBA）：外面一圈烤得金黃的吐司邊，裡面是照片（邊緣微微烤色）。照片的吐司會記住（不用每格重算）。"""
    w, h = max(8, int(w)), max(8, int(h))
    m = x.m(i)
    key = None if _is_video(m) else (m, w, h, x.faces.get(m))
    if key is not None and key in _TST_CACHE:
        return _TST_CACHE[key]
    im = _tst_slice_make(x, i, w, h)
    if key is not None:
        if len(_TST_CACHE) > 12:
            _TST_CACHE.clear()
        _TST_CACHE[key] = im
    return im


def _tst_slice_make(x: Ctx, i, w, h):
    outer, inner = _tst_slice_shape(w, h)
    crust = np.zeros((h, w, 3), np.float32) + np.array((176, 112, 52), np.float32)
    yy = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    crust = crust * (0.85 + 0.25 * (1 - yy))
    pic = x.img(i, w, h).astype(np.float32)
    ia = np.asarray(inner, np.float32)[..., None] / 255
    blur = cv2.GaussianBlur(ia, (0, 0), max(1.0, w * 0.04))
    if blur.ndim == 2:
        blur = blur[..., None]
    toast = np.clip(1 - blur, 0, 1) * 0.55
    pic = pic * (1 - toast) + np.array((150, 96, 40), np.float32) * toast
    rgb = crust * (1 - ia) + pic * ia
    im = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).convert("RGBA")
    im.putalpha(outer)
    return im


@_sc("烤吐司機")
def _toaster(x: Ctx):
    """壓下把手 → 槽口橘光、機身微抖 →「叮」照片吐司跳出來（彈一下）→ 冒熱氣、一句話 → 吐司往下收、下一張。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["烤吐司機"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _tst_geo(W, H)
    S, cx, bw, bh, cw, ch, sy = g["S"], g["cx"], g["bw"], g["bh"], g["cw"], g["ch"], g["slot_y"]
    im = _tst_kitchen(W, H).copy()
    t_pop = min(0.9, seg * 0.3)
    t_up = min(0.45, seg * 0.14)
    t_dn = min(0.3, seg * 0.1)
    # 吐司高度：0 = 藏在槽裡，1 = 跳出來
    if lt < t_pop:
        h_ = 0.0
    elif lt < t_pop + t_up:
        h_ = _back((lt - t_pop) / t_up, 2.2)
    else:
        h_ = 1.0
    if i < n - 1 and lt > seg - t_dn:
        h_ *= max(0.0, (seg - lt) / t_dn)
    # 烤的時候槽口橘光
    heat = 0.0
    if lt < t_pop:
        heat = _e(lt / max(0.05, t_pop * 0.5)) * (0.75 + 0.25 * math.sin(lt * 30))
    if heat > 0.02:
        gs = _gsp(int(cw * 0.42), (255, 120, 30))
        gl = gs.copy()
        gl.putalpha(Image.fromarray((np.asarray(gs.getchannel("A"), np.float32) * heat * 0.8).astype(np.uint8)))
        _ac(im, gl, int(cx - gs.width / 2), int(sy - gs.height / 2))
    jig = math.sin(lt * 70) * S * 0.0025 if 0 < heat else 0.0
    if h_ > 0.001:
        rise = ch * 0.92 * h_
        sl = _tst_slice(x, i, cw, ch)
        top_y = sy + bh * 0.02 - rise
        vis = int(min(ch, max(1, sy + bh * 0.06 - top_y)))
        crop = sl.crop((0, 0, sl.width, vis))
        _ac(im, crop, int(cx - cw / 2), int(top_y))
    im.alpha_composite(_tst_body(W, H)) if not jig else _ac(im, _tst_body(W, H), int(jig), 0)
    # 把手：烤的時候壓在下面，跳出來時回到上面
    d = ImageDraw.Draw(im, "RGBA")
    y_top, y_bot = g["top"] + bh * 0.3, g["base"] - bh * 0.3
    if lt < t_pop:
        lv = _e(lt / max(0.05, t_pop * 0.25))
    else:
        lv = 1 - _out((lt - t_pop) / 0.12)
    ly = y_top + (y_bot - y_top) * lv
    lx = cx + bw * 0.5
    d.rounded_rectangle([lx - S * 0.004, ly - bh * 0.07, lx + bw * 0.13, ly + bh * 0.07], radius=bh * 0.06, fill=(30, 30, 32, 255))
    d.rounded_rectangle([lx + bw * 0.01, ly - bh * 0.05, lx + bw * 0.12, ly - bh * 0.01], radius=bh * 0.03, fill=(90, 90, 96, 255))
    # 熱氣（跳出來之後）
    if h_ > 0.6:
        tp = lt - t_pop - t_up * 0.6
        top_y = sy + bh * 0.02 - ch * 0.92 * h_
        for k in range(3):
            ph = (tp * 0.7 + k / 3) % 1
            al = math.sin(ph * math.pi) * 0.55 * min(1.0, tp / 0.4) * min(1.0, h_)
            if al <= 0.02:
                continue
            bx = cx + (k - 1) * cw * 0.28 + math.sin(tp * 2.5 + k * 2) * cw * 0.05
            by = top_y - ph * ch * 0.45
            sp = _gsp(int(cw * 0.12 * (0.8 + ph)), (255, 255, 255))
            spa = sp.copy()
            spa.putalpha(Image.fromarray((np.asarray(sp.getchannel("A"), np.float32) * al).astype(np.uint8)))
            _ac(im, spa, int(bx - sp.width / 2), int(by - sp.height / 2))
    # 一句話
    line = ps[i % len(ps)]
    ta = _out((lt - t_pop - t_up * 0.5) / 0.4) if lt > t_pop + t_up * 0.5 else 0.0
    if i < n - 1 and lt > seg - t_dn - 0.15:
        ta *= max(0.0, (seg - lt) / (t_dn + 0.15))
    if ta > 0:
        k_ = _k(line, "round")
        if g["land"]:
            x0 = cx + bw * 0.5 + bw * 0.18
            bx_w = W - x0 - S * 0.05
            fs = min(_fit(line, k_, bx_w, H * 0.15), int(S * 0.12))
            cx_, cy_ = x0 + bx_w / 2, H * 0.42
        else:
            top = sy - ch * 0.92
            fs = min(_fit(line, k_, W * 0.86, top * 0.4), int(S * 0.12))
            cx_, cy_ = W / 2, top * 0.5
        _text(im, (cx_, cy_ + (1 - ta) * S * 0.03), line, fs, fill=(196, 96, 30), kind=k_, stroke=max(2, fs // 9),
              stroke_fill=(255, 250, 238), alpha=int(255 * ta))
    # 「叮！」
    if t_pop <= lt < t_pop + 0.55:
        p_ = (lt - t_pop) / 0.55
        _text(im, (min(cx + bw * 0.55, W - S * 0.08), g["top"] - bh * 0.2 - p_ * S * 0.06), "叮！", max(8, int(S * 0.07)),
              fill=(255, 214, 90), kind="round", stroke=max(1, int(S * 0.005)), stroke_fill=(110, 60, 20), alpha=int(255 * (1 - p_)))
    return _np(im)


# -------- 魔術帽
def _mh_geo(W, H):
    land = W >= H
    S = min(W, H)
    if land:
        cx = W * 0.36
        hr = S * 0.17                   # 帽口半徑（橫）
        hat_y = H * 0.95 - hr * 1.15    # 帽口（橢圓中心）
        cw = S * 0.62
    else:
        cx = W * 0.5
        hr = W * 0.2
        hat_y = H * 0.5 + W * 0.42
        cw = W * 0.7
    ch = cw * 0.78
    return dict(land=land, S=S, cx=cx, hat_y=hat_y, hr=hr, cw=cw, ch=ch)


@lru_cache(maxsize=4)
def _mh_stage(W, H):
    """舞台：深紅布幕（兩邊垂下來、上面一排垂簾）、木頭地板、聚光燈；帽口裡面（黑）。不透明 RGBA。"""
    g = _mh_geo(W, H)
    S = g["S"]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    back = np.zeros((H, W, 3), np.float32) + np.array((50, 12, 22), np.float32)
    fold = 0.6 + 0.4 * np.sin(xx / (S * 0.05)) ** 2
    back = back * fold[..., None]
    floor_y = g["hat_y"] + g["hr"] * 1.12
    fl = yy >= floor_y
    if fl.any():
        plank = 0.75 + 0.25 * ((xx // (S * 0.18) + (yy // (S * 0.04)) * 0.37) % 1.0)
        wood = np.array((120, 74, 40), np.float32) * plank[..., None]
        back[fl] = wood[fl] * np.clip(1 - (yy[fl] - floor_y) / max(1.0, H - floor_y) * 0.4, 0.5, 1)[:, None]
    # 聚光燈（從上面打到帽子）
    spot = np.exp(-(((xx - g["cx"]) / (S * 0.42)) ** 2 + ((yy - g["hat_y"] * 0.62) / (S * 0.75)) ** 2))
    back = back * (0.45 + 1.1 * spot[..., None]) + np.array((60, 50, 30), np.float32) * spot[..., None] * 0.5
    # 兩邊布幕
    side = S * 0.16
    for sgn in (-1, 1):
        edge = (xx if sgn < 0 else (W - 1 - xx))
        curl = side * (1 + 0.6 * np.clip((yy - H * 0.55) / (H * 0.45), 0, 1))
        msk = edge < curl
        f2 = 0.55 + 0.45 * np.sin(edge / (S * 0.03)) ** 2
        cur = np.array((170, 24, 40), np.float32) * f2[..., None]
        back[msk] = cur[msk]
    # 上面垂簾（波浪下緣、金邊）
    val_h = S * 0.1 + np.sin(xx / (S * 0.12) * math.pi) ** 2 * S * 0.03
    vm = yy < val_h
    vf = 0.65 + 0.35 * np.sin(xx / (S * 0.04)) ** 2
    back[vm] = (np.array((160, 20, 36), np.float32) * vf[..., None])[vm]
    gold = (yy >= val_h) & (yy < val_h + max(2.0, S * 0.012))
    back[gold] = np.array((230, 186, 80), np.float32)
    im = Image.fromarray(np.clip(back, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    cx, hy, hr = g["cx"], g["hat_y"], g["hr"]
    d.ellipse([cx - hr * 1.3, floor_y - hr * 0.12, cx + hr * 1.3, floor_y + hr * 0.16], fill=(0, 0, 0, 110))
    # 帽沿（整圈，後半在照片後面）＋帽口裡面
    d.ellipse([cx - hr * 1.5, hy - hr * 0.4, cx + hr * 1.5, hy + hr * 0.4], fill=(30, 28, 36, 255))
    d.ellipse([cx - hr * 1.46, hy - hr * 0.37, cx + hr * 1.46, hy + hr * 0.37], outline=(80, 76, 92, 255), width=max(1, int(hr * 0.03)))
    d.ellipse([cx - hr, hy - hr * 0.26, cx + hr, hy + hr * 0.26], fill=(10, 8, 12, 255))
    return im


@lru_cache(maxsize=4)
def _mh_hat(W, H):
    """帽子前面（RGBA）：黑色帽身（往下稍寬）、紅色緞帶、帽沿；帽口前半圈的邊。照片畫在它後面。"""
    g = _mh_geo(W, H)
    cx, hy, hr, S = g["cx"], g["hat_y"], g["hr"], g["S"]
    q = 2
    big = Image.new("RGBA", (W * q, H * q), (0, 0, 0, 0))
    b = ImageDraw.Draw(big)
    Q = lambda *v: [a * q for a in v]
    # 帽子倒放（開口朝上）：帽身往下到帽頂，帽沿在上面一圈
    body_h = hr * 1.0
    top_w, bot_w = hr * 0.98, hr * 0.86
    b.polygon(Q(cx - top_w, hy, cx + top_w, hy, cx + bot_w, hy + body_h, cx - bot_w, hy + body_h), fill=(24, 22, 28, 255))
    b.ellipse(Q(cx - bot_w, hy + body_h - hr * 0.12, cx + bot_w, hy + body_h + hr * 0.12), fill=(24, 22, 28, 255))
    # 帽身反光（不透明的亮一點顏色；在 RGBA 圖上半透明會變成挖洞）
    b.polygon(Q(cx - hr * 0.66, hy + hr * 0.1, cx - hr * 0.5, hy + hr * 0.1, cx - hr * 0.44, hy + body_h, cx - hr * 0.58, hy + body_h),
              fill=(46, 44, 54, 255))
    # 緞帶（靠近帽沿）
    rb_y = hy + hr * 0.44
    b.polygon(Q(cx - top_w * 0.995, rb_y, cx + top_w * 0.995, rb_y, cx + top_w * 0.97, rb_y + hr * 0.22, cx - top_w * 0.97, rb_y + hr * 0.22),
              fill=(178, 28, 40, 255))
    # 帽沿前半圈（蓋住照片下緣）
    b.chord(Q(cx - hr * 1.5, hy - hr * 0.4, cx + hr * 1.5, hy + hr * 0.4), 0, 180, fill=(34, 32, 40, 255))
    b.arc(Q(cx - hr * 1.5, hy - hr * 0.4, cx + hr * 1.5, hy + hr * 0.4), 10, 170, fill=(96, 92, 110, 255), width=max(2, int(hr * 0.04 * q)))
    b.chord(Q(cx - hr, hy - hr * 0.26, cx + hr, hy + hr * 0.26), 0, 180, fill=(10, 8, 12, 255))
    b.arc(Q(cx - hr, hy - hr * 0.26, cx + hr, hy + hr * 0.26), 0, 180, fill=(70, 66, 80, 255), width=max(2, int(hr * 0.04 * q)))
    hat = big.resize((W, H), Image.LANCZOS)
    return hat


def _mh_card(x: Ctx, i, w, h):
    w, h = max(8, int(w)), max(8, int(h))
    bd = max(2, int(min(w, h) * 0.05))
    card = Image.new("RGBA", (w, h), (226, 182, 80, 255))
    d = ImageDraw.Draw(card)
    d.rectangle([bd * 0.35, bd * 0.35, w - 1 - bd * 0.35, h - 1 - bd * 0.35], outline=(255, 232, 150, 255), width=max(1, bd // 4))
    pic = x.img(i, w - bd * 2, h - bd * 2)
    card.alpha_composite(Image.fromarray(pic).convert("RGBA"), (bd, bd))
    return card


@_sc("魔術帽")
def _magic_hat(x: Ctx):
    """魔杖點帽子 → 一團煙 → 照片從帽子裡升起變大（彈一下、星星繞）→ 金色字 → 照片往上飛走、下一張。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["魔術帽"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _mh_geo(W, H)
    S, cx, hy, hr, cw, ch = g["S"], g["cx"], g["hat_y"], g["hr"], g["cw"], g["ch"]
    im = _mh_stage(W, H).copy()
    t_tap = min(0.6, seg * 0.18)
    t_up = min(0.8, seg * 0.24)
    t_out = min(0.35, seg * 0.1)
    # 照片：從帽子裡升起（小 → 大），最後往上飛走
    if lt < t_tap:
        p = 0.0
    else:
        p = _back((lt - t_tap) / t_up, 1.4)
    fly = 0.0
    if i < n - 1 and lt > seg - t_out:
        fly = _e((lt - (seg - t_out)) / t_out)
    if p > 0.001:
        sc = 0.3 + 0.7 * min(1.15, p)
        w_, h_ = cw * sc, ch * sc
        cy_end = hy - hr * 0.3 - ch / 2 - S * 0.03
        cy_ = hy + h_ * 0.5 + (cy_end - hy - h_ * 0.5) * min(1.1, p)
        cy_ -= fly * (cy_ + ch)
        wob = math.sin(lt * 2.2) * 2.0 * min(1.0, p)
        card = _mh_card(x, i, w_, h_)
        if abs(wob) > 0.2:
            card = card.rotate(wob, resample=Image.BICUBIC, expand=True)
        # 帽口以下的部分要藏在帽子裡（升起時）
        top0 = cy_ - card.height / 2
        cut = int(hy - top0)
        if cut > 0:
            if cut < card.height:
                card = card.crop((0, 0, card.width, cut))
            sh = Image.new("RGBA", card.size, (0, 0, 0, 0))
            sh.putalpha(Image.fromarray((np.asarray(card.getchannel("A"), np.float32) * 0.35).astype(np.uint8)))
            _ac(im, sh, int(cx - card.width / 2 + S * 0.012), int(top0 + S * 0.016))
            _ac(im, card, int(cx - card.width / 2), int(top0))
    im.alpha_composite(_mh_hat(W, H))
    # 魔杖（右上斜放，點一下帽沿）
    d = ImageDraw.Draw(im, "RGBA")
    tap = math.sin(min(1.0, lt / max(0.05, t_tap)) * math.pi) if lt < t_tap else 0.0
    ang = math.radians(-38 + 16 * tap)
    L = hr * 1.2
    tx, ty = cx + hr * 1.35, hy - hr * 0.1
    bx, by = tx + math.cos(ang) * L, ty + math.sin(ang) * L
    wd = max(3, int(S * 0.014))
    d.line([(tx, ty), (bx, by)], fill=(16, 16, 18, 255), width=wd)
    d.line([(tx, ty), (tx + math.cos(ang) * L * 0.16, ty + math.sin(ang) * L * 0.16)], fill=(245, 245, 245, 255), width=wd)
    d.line([(bx, by), (bx - math.cos(ang) * L * 0.12, by - math.sin(ang) * L * 0.12)], fill=(245, 245, 245, 255), width=wd)
    # 煙（點完帽子那一下冒出來）
    sm = (lt - t_tap * 0.7) / 0.7
    if 0 < sm < 1:
        rnd = random.Random(i * 13 + x.seed)
        for k in range(9):
            a = rnd.uniform(0, math.pi * 2)
            r0 = hr * (0.2 + 0.9 * _out(sm)) * rnd.uniform(0.6, 1.1)
            px, py = cx + math.cos(a) * r0 * 1.2, hy - hr * 0.2 + math.sin(a) * r0 * 0.5 - sm * hr * 0.4
            sp = _gsp(int(hr * rnd.uniform(0.35, 0.55)), (245, 240, 250))
            spa = sp.copy()
            spa.putalpha(Image.fromarray((np.asarray(sp.getchannel("A"), np.float32) * (1 - sm) * 0.85).astype(np.uint8)))
            _ac(im, spa, int(px - sp.width / 2), int(py - sp.height / 2))
    # 星星繞著照片
    if p > 0.3 and fly < 0.9:
        cy_c = hy - hr * 0.3 - ch / 2 - S * 0.03 - fly * (hy + ch)
        for k in range(7):
            a = lt * 1.6 + k * math.pi * 2 / 7
            rx, ry = cw * 0.62, ch * 0.62
            sx_, sy_ = cx + math.cos(a) * rx, cy_c + math.sin(a) * ry
            tw = 0.5 + 0.5 * math.sin(lt * 7 + k * 1.7)
            r1 = S * (0.012 + 0.012 * tw)
            gl = _gsp(int(r1 * 3), (255, 230, 150))
            _ac(im, gl, int(sx_ - gl.width / 2), int(sy_ - gl.height / 2))
            d.polygon(_star5(sx_, sy_, r1 * 1.4, r1 * 0.55, -90 + lt * 60), fill=(255, 236, 160, 255))
    # 一句話（金色）
    line = ps[i % len(ps)]
    ta = _out((lt - t_tap - t_up * 0.6) / 0.4) if lt > t_tap + t_up * 0.6 else 0.0
    if fly > 0:
        ta *= 1 - fly
    if ta > 0:
        k_ = _k(line, "title")
        if g["land"]:
            x0 = cx + cw * 0.62 + S * 0.08
            bx_w = W - S * 0.2 - x0
            fs = min(_fit(line, k_, bx_w, H * 0.15), int(S * 0.12))
            cx_, cy_t = x0 + bx_w / 2, H * 0.48
        else:
            top = hy - hr * 0.3 - ch - S * 0.03 - S * 0.12
            fs = min(_fit(line, k_, W * 0.7, max(10, top) * 0.5), int(S * 0.12))
            cx_, cy_t = W / 2, max(S * 0.2, top * 0.55 + S * 0.08)
        _text(im, (cx_, cy_t + (1 - ta) * S * 0.03), line, fs, fill=(255, 214, 110), kind=k_, stroke=max(2, fs // 10),
              stroke_fill=(90, 30, 20), alpha=int(255 * ta))
    return _np(im)


SCENES.update({
    "公寓窗燈": (6, "晚安|每一扇窗都有一個故事|有你在的地方就是家|{year} 一起回家",
             "夜晚的公寓大樓：窗戶一扇一扇亮起暖黃的燈，亮起來的窗裡是照片，再放大到旁邊的大窗（窗簾、暖光），"
             "一句暖暖的話；看過的窗會一直亮著（家人、晚安、回家、城市；字：一張一句）"),
    "投籃機": (5, "第一球|手感正熱|連進三球|{year} 全壘打的一年",
            "電玩場的投籃機：籃球從前面飛起來「唰」一聲進籃，分數加一、籃板上的螢幕換成照片（閃一下），"
            "一圈燈泡跑馬燈，旁邊一句話（朋友、孩子、運動、遊樂場；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 公寓窗燈
def _apt_geo(W, H):
    land = W >= H
    S = min(W, H)
    if land:
        cols, rows = 3, 4
        bx0, bx1 = W * 0.05, W * 0.05 + min(W * 0.4, S * 0.78)
        by0, by1 = H * 0.15, H * 1.0
        bw_ = S * 0.62
        big = (W * 0.5 + (bx1 - W * 0.05) * 0.5 + bw_ * 0.0, H * 0.43)
        big = ((bx1 + W) / 2, H * 0.42)
        bw_ = min(S * 0.68, (W - bx1) * 0.82)
        bh_ = bw_ * 0.75
        text = (big[0], min(H * 0.9, big[1] + bh_ / 2 + S * 0.12))
        text_w = W - bx1 - S * 0.06
    else:
        cols, rows = 4, 2
        bx0, bx1 = W * 0.06, W * 0.94
        by0, by1 = H * 0.64, H * 1.0
        bw_ = W * 0.8
        bh_ = bw_ * 0.75
        big = (W / 2, H * 0.31)
        text = (W / 2, (big[1] + bh_ / 2 + by0) / 2)
        text_w = W * 0.86
    return dict(land=land, S=S, cols=cols, rows=rows, bx0=bx0, bx1=bx1, by0=by0, by1=by1, big=big, bw=bw_, bh=bh_,
                text=text, text_w=text_w)


def _apt_win(g, k):
    """第 k 扇窗（由上到下、由左到右）的位置 (x0, y0, x1, y1)。"""
    cols, rows = g["cols"], g["rows"]
    r, c = divmod(k % (cols * rows), cols)
    cw = (g["bx1"] - g["bx0"]) / cols
    top = g["by0"] + g["S"] * 0.06
    chh = (g["by1"] - top) / rows
    ww, wh = cw * 0.6, chh * 0.6
    x0 = g["bx0"] + c * cw + (cw - ww) / 2
    y0 = top + r * chh + (chh - wh) * 0.42
    return (x0, y0, x0 + ww, y0 + wh)


@lru_cache(maxsize=4)
def _apt_city(W, H):
    """夜景：深藍天空、星星、月亮、遠方大樓剪影（小窗點點），前面公寓（磚牆、每層樓的窗台、暗的窗）。不透明 RGBA。"""
    g = _apt_geo(W, H)
    S = g["S"]
    im = Image.fromarray(_night_bg(W, H, (10, 16, 44), (54, 46, 86)).astype(np.uint8)).convert("RGBA")
    d = _dr(im)
    rnd = random.Random(W * 7 + H * 3)
    for _ in range(int(W * H / 6000) + 25):
        sx, sy = rnd.random() * W, rnd.random() * H * 0.55
        r = S * (0.001 + rnd.random() * 0.0022)
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 255, 240, int(90 + rnd.random() * 140)))
    # 月亮（有光暈）
    mx, my, mr = (W * 0.93, H * 0.1, S * 0.045) if g["land"] else (W * 0.84, H * 0.07, S * 0.06)
    gl = _gsp(int(mr * 3.2), (255, 240, 200))
    _ac(im, gl, int(mx - gl.width / 2), int(my - gl.height / 2))
    d = _dr(im)
    d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=(255, 246, 214, 255))
    d.ellipse([mx - mr * 0.45, my - mr * 0.3, mx - mr * 0.15, my], fill=(236, 226, 196, 255))
    # 遠方大樓剪影
    x = -S * 0.02
    while x < W:
        bw = S * rnd.uniform(0.07, 0.16)
        bh = H * rnd.uniform(0.18, 0.42) if g["land"] else H * rnd.uniform(0.12, 0.3)
        top = H - bh - (0 if g["land"] else H * 0.2)
        d.rectangle([x, top, x + bw, H], fill=(26, 28, 52, 255))
        sp = max(4.0, S * 0.022)
        yy = top + sp
        while yy < H - sp:
            xx = x + sp * 0.6
            while xx < x + bw - sp * 0.6:
                if rnd.random() < 0.22:
                    d.rectangle([xx, yy, xx + sp * 0.4, yy + sp * 0.5], fill=(255, 214, 130, int(80 + rnd.random() * 120)))
                xx += sp
            yy += sp * 1.2
        x += bw + S * rnd.uniform(0.005, 0.02)
    # 前面的公寓
    bx0, bx1, by0, by1 = g["bx0"], g["bx1"], g["by0"], g["by1"]
    yy_, xx_ = np.mgrid[0:max(2, int(by1 - by0) + 1), 0:max(2, int(bx1 - bx0) + 1)].astype(np.float32)
    bh_, bw_ = max(3.0, S * 0.024), max(6.0, S * 0.05)
    row = yy_ // bh_
    brick = 0.88 + 0.12 * np.sin((row * 12.9898 + ((xx_ + (row % 2) * bw_ / 2) // bw_) * 78.233)) ** 2
    mort = (((xx_ + (row % 2) * bw_ / 2) % bw_) < 1.2) | ((yy_ % bh_) < 1.2)
    wall = np.array((92, 58, 54), np.float32) * brick[..., None]
    wall[mort] = (62, 44, 46)
    shade = 0.55 + 0.45 * (xx_ / max(1.0, xx_.max()))[..., None]   # 月光從右邊來
    wall = wall * shade
    bl = Image.fromarray(np.clip(wall, 0, 255).astype(np.uint8)).convert("RGBA")
    _ac(im, bl, int(bx0), int(by0))
    d = _dr(im)
    # 屋頂矮牆＋水塔
    d.rectangle([bx0 - S * 0.01, by0 - S * 0.012, bx1 + S * 0.01, by0 + S * 0.012], fill=(120, 104, 100, 255))
    tx = bx0 + (bx1 - bx0) * 0.72
    tw, th = S * 0.07, S * 0.06
    d.rectangle([tx - tw * 0.4, by0 - th * 0.5, tx - tw * 0.3, by0], fill=(50, 50, 70, 255))
    d.rectangle([tx + tw * 0.3, by0 - th * 0.5, tx + tw * 0.4, by0], fill=(50, 50, 70, 255))
    d.rounded_rectangle([tx - tw / 2, by0 - th * 1.3, tx + tw / 2, by0 - th * 0.45], radius=tw * 0.15, fill=(70, 72, 96, 255))
    # 每層樓的窗台與暗窗
    n = g["cols"] * g["rows"]
    for k in range(n):
        x0, y0, x1, y1 = _apt_win(g, k)
        fw = max(2, int((x1 - x0) * 0.06))
        d.rectangle([x0 - fw, y0 - fw, x1 + fw, y1 + fw], fill=(170, 160, 150, 255))
        d.rectangle([x0, y0, x1, y1], fill=(22, 26, 46, 255))
        d.polygon([(x0, y0), (x0 + (x1 - x0) * 0.35, y0), (x0, y0 + (y1 - y0) * 0.6)], fill=(44, 50, 80, 255))
        d.rectangle([x0 - fw * 2, y1 + fw, x1 + fw * 2, y1 + fw * 2.6], fill=(190, 180, 170, 255))
    return im


@lru_cache(maxsize=4)
def _apt_neighbors(W, H, seed):
    """沒有照片的窗戶裡，有幾戶本來就開著燈（固定）。回傳窗戶編號的順序（前面放照片）與開燈的鄰居。"""
    g = _apt_geo(W, H)
    n = g["cols"] * g["rows"]
    rnd = random.Random(seed * 31 + 7)
    order = list(range(n))
    rnd.shuffle(order)
    return tuple(order), frozenset(k for k in order[6:] if rnd.random() < 0.35)


def _apt_pane(d, rect, col, a):
    x0, y0, x1, y1 = rect
    d.rectangle([x0, y0, x1, y1], fill=col + (int(255 * a),))


def _apt_mullion(d, rect, fw):
    x0, y0, x1, y1 = rect
    mx = (x0 + x1) / 2
    d.rectangle([mx - fw / 2, y0, mx + fw / 2, y1], fill=(200, 188, 170, 255))
    d.rectangle([x0, y0 + (y1 - y0) * 0.38 - fw / 2, x1, y0 + (y1 - y0) * 0.38 + fw / 2], fill=(200, 188, 170, 255))


def _apt_big(x: Ctx, i, w, h):
    """大窗（RGBA）：木頭窗框、照片、兩邊綁起來的窗簾、上面一條窗簾桿。"""
    w, h = max(12, int(w)), max(10, int(h))
    fr = max(3, int(min(w, h) * 0.045))
    card = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rectangle([0, 0, w - 1, h - 1], fill=(150, 98, 58, 255))
    d.rectangle([fr * 0.35, fr * 0.35, w - 1 - fr * 0.35, h - 1 - fr * 0.35], outline=(196, 140, 88, 255), width=max(1, fr // 4))
    pw, ph = w - fr * 2, h - fr * 2
    pic = x.img(i, pw, ph).astype(np.float32)
    pic = pic * np.array((1.06, 1.0, 0.9), np.float32) + 6
    card.paste(Image.fromarray(np.clip(pic, 0, 255).astype(np.uint8)), (fr, fr))
    d = ImageDraw.Draw(card, "RGBA")
    # 窗簾（兩邊）：上面寬、中間綁起來、下面散開
    cw = pw * 0.15
    for sgn in (-1, 1):
        ex = fr if sgn < 0 else w - fr
        pts = [(ex, fr), (ex - sgn * cw, fr), (ex - sgn * cw * 0.35, fr + ph * 0.55),
               (ex - sgn * cw * 0.7, h - fr), (ex, h - fr)]
        d.polygon(pts, fill=(214, 92, 84, 255))
        for k in range(1, 4):
            t = k / 4
            d.line([(ex - sgn * cw * t, fr), (ex - sgn * cw * 0.35 * t, fr + ph * 0.55), (ex - sgn * cw * 0.7 * t, h - fr)],
                   fill=(176, 66, 64, 255), width=max(1, int(cw * 0.05)))
        ty = fr + ph * 0.55
        d.rounded_rectangle([ex - sgn * cw * 0.42 - cw * 0.12, ty - cw * 0.08, ex - sgn * cw * 0.42 + cw * 0.12, ty + cw * 0.08],
                            radius=cw * 0.05, fill=(246, 206, 120, 255))
    d.rectangle([0, fr * 0.3, w - 1, fr * 0.9], fill=(96, 62, 36, 255))
    return card


@_sc("公寓窗燈")
def _apartment_lights(x: Ctx):
    """一扇窗亮燈（閃兩下）→ 照片從那扇窗放大到大窗（彈一下）→ 一句話 → 縮回窗裡（之後一直亮著）、下一張。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["公寓窗燈"][1], 1)
    g = _apt_geo(W, H)
    nwin = g["cols"] * g["rows"]
    n = max(1, min(6, len(x.media), nwin))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    S = g["S"]
    order, neigh = _apt_neighbors(W, H, x.seed)
    im = _apt_city(W, H).copy()
    d = _dr(im)
    t_on = min(0.5, seg * 0.16)
    t_grow = min(0.6, seg * 0.2)
    t_back = min(0.4, seg * 0.12)
    # 鄰居的燈（暖黃、淡淡的窗簾影子）
    for k in neigh:
        r = _apt_win(g, k)
        _apt_pane(d, r, (255, 206, 120), 0.86)
        d.rectangle([r[0], r[1], r[0] + (r[2] - r[0]) * 0.22, r[3]], fill=(214, 150, 90, 230))
    # 已經看過的照片窗：一直亮著（小照片、暖色）；現在這扇：亮燈中
    glow = _gsp(int(min(W, H) * 0.09), (255, 190, 100))
    for j in range(i + 1):
        r = _apt_win(g, order[j])
        a = 1.0
        if j == i:
            if lt < t_on:
                p = lt / t_on
                a = _e(p) * (0.4 if 0.3 < p < 0.45 else 1.0)
            if a < 0.02:
                continue
        ww, wh = int(r[2] - r[0]), int(r[3] - r[1])
        if ww < 4 or wh < 4:
            continue
        gx, gy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
        if a > 0.3:
            gl2 = glow if a > 0.98 else Image.fromarray((np.asarray(glow, np.float32) * [1, 1, 1, a]).astype(np.uint8), "RGBA")
            _ac(im, gl2, int(gx - glow.width / 2), int(gy - glow.height / 2))
        pic = x.img(j, ww, wh).astype(np.float32)
        warm = pic * np.array((1.1, 0.98, 0.78), np.float32) + 18
        dark = np.array((22, 26, 46), np.float32)
        px = dark + (warm - dark) * a
        _ac(im, Image.fromarray(np.clip(px, 0, 255).astype(np.uint8)).convert("RGBA"), int(r[0]), int(r[1]))
    d = _dr(im)
    for j in range(i + 1):
        if j == i and lt < t_on * 0.15:
            continue
        r = _apt_win(g, order[j])
        _apt_mullion(d, r, max(1.0, (r[2] - r[0]) * 0.05))
    # 大窗：從小窗飛出來、放大
    grow = _back((lt - t_on) / t_grow, 1.4) if lt > t_on else 0.0
    if i < n - 1 and lt > seg - t_back:
        grow = min(grow, 1 - _e((lt - (seg - t_back)) / t_back))
    if grow > 0.01:
        r = _apt_win(g, order[i])
        sx, sy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
        sw, sh = r[2] - r[0], r[3] - r[1]
        bx, by = g["big"]
        gw, gh = g["bw"], g["bh"]
        k = grow
        cx_ = sx + (bx - sx) * k
        cy_ = sy + (by - sy) * k
        w_ = max(12, sw + (gw - sw) * k)
        h_ = max(10, sh + (gh - sh) * k)
        if k > 0.5:
            bg = _gsp(int(max(w_, h_) * 0.75), (255, 180, 90))
            a2 = min(1.0, (k - 0.5) * 2) * 0.55
            bg2 = Image.fromarray((np.asarray(bg, np.float32) * [1, 1, 1, a2]).astype(np.uint8), "RGBA")
            _ac(im, bg2, int(cx_ - bg.width / 2), int(cy_ - bg.height / 2))
        card = _apt_big(x, i, w_, h_)
        sh_ = Image.new("RGBA", card.size, (0, 0, 0, 0))
        sh_.putalpha(Image.fromarray((np.asarray(card.getchannel("A"), np.float32) * 0.45).astype(np.uint8)))
        _ac(im, sh_, int(cx_ - w_ / 2 + S * 0.012), int(cy_ - h_ / 2 + S * 0.016))
        _ac(im, card, int(cx_ - w_ / 2), int(cy_ - h_ / 2))
    # 一句話
    line = ps[i % len(ps)]
    ta = _out((lt - t_on - t_grow * 0.7) / 0.4) if lt > t_on + t_grow * 0.7 else 0.0
    if i < n - 1 and lt > seg - t_back - 0.15:
        ta *= max(0.0, (seg - lt - t_back * 0.3) / (t_back + 0.15))
    if ta > 0:
        k_ = _k(line, "round")
        fs = min(_fit(line, k_, g["text_w"], S * 0.11), int(S * 0.1))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 226, 150), kind=k_, stroke=max(2, fs // 10),
              stroke_fill=(40, 26, 50), alpha=int(255 * ta))
    return _np(im)


# -------- 投籃機
def _hoop_geo(W, H):
    land = W >= H
    S = min(W, H)
    if land:
        mx = W * 0.36
        y0 = H * 0.03
        text = (mx + S * 0.5 + (W - (mx + S * 0.5)) / 2, H * 0.46)
        text_w = W - (mx + S * 0.5) - S * 0.06
    else:
        mx = W / 2
        y0 = H * 0.5 - S * 0.42
        text = (W / 2, max(S * 0.09, y0 * 0.52))
        text_w = W * 0.86
    hdh = S * 0.1                      # 分數看板高
    bbw, bbh = S * 0.62, S * 0.42      # 籃板（螢幕）
    bb_y0 = y0 + hdh + S * 0.025
    hoop_y = bb_y0 + bbh + S * 0.015
    return dict(land=land, S=S, mx=mx, y0=y0, hdh=hdh, bbw=bbw, bbh=bbh, bb_y0=bb_y0, hoop_y=hoop_y,
                rx=S * 0.1, ry=S * 0.026, net_h=S * 0.1, text=text, text_w=text_w)


@lru_cache(maxsize=4)
def _hoop_room(W, H):
    """電玩場：深紫牆＋霓虹燈條、機台外框（兩邊紅藍霓虹柱）、往前的球道（透視木地板）、前面排隊的籃球。不透明 RGBA。"""
    g = _hoop_geo(W, H)
    S, mx = g["S"], g["mx"]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    bg = np.zeros((H, W, 3), np.float32) + np.array((26, 14, 46), np.float32)
    bg *= (0.7 + 0.5 * np.exp(-(((xx - mx) / (S * 0.8)) ** 2 + ((yy - g["bb_y0"]) / (S * 0.7)) ** 2)))[..., None]
    # 地毯點點（電玩場的花地毯）
    fl_y = g["hoop_y"] + g["net_h"] + S * 0.06
    m = yy > fl_y
    dots = ((np.sin(xx * 0.09) * np.sin(yy * 0.11)) > 0.75).astype(np.float32)
    carpet = np.array((34, 20, 60), np.float32) + dots[..., None] * np.array((60, 30, 90), np.float32)
    bg[m] = carpet[m]
    im = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8)).convert("RGBA")
    d = _dr(im)
    # 機台外框
    half = S * 0.45
    top = g["y0"] - S * 0.02
    d.rectangle([mx - half, top, mx + half, H], fill=(18, 18, 30, 255))
    # 網子（後面）：斜格子
    nx0, nx1 = mx - half * 0.92, mx + half * 0.92
    ny0, ny1 = g["bb_y0"] - S * 0.01, fl_y
    step = max(6.0, S * 0.035)
    k = -int((ny1 - ny0) / step) - 2
    while nx0 + k * step < nx1:
        xa = nx0 + k * step
        d.line([(xa, ny0), (xa + (ny1 - ny0), ny1)], fill=(60, 56, 84, 255), width=1)
        d.line([(xa + (ny1 - ny0), ny0), (xa, ny1)], fill=(60, 56, 84, 255), width=1)
        k += 1
    # 球道：往前變寬的木地板
    lane_t, lane_b = fl_y, H
    wt, wb = half * 0.9, half * 1.0
    pts = [(mx - wt, lane_t), (mx + wt, lane_t), (mx + wb, lane_b), (mx - wb, lane_b)]
    d.polygon(pts, fill=(176, 120, 70, 255))
    for j in range(1, 8):
        t = j / 8
        xa, xb = mx - wt + 2 * wt * t, mx - wb + 2 * wb * t
        d.line([(xa, lane_t), (xb, lane_b)], fill=(140, 92, 52, 255), width=max(1, int(S * 0.004)))
    d.rectangle([mx - wt, lane_t, mx + wt, lane_t + S * 0.012], fill=(220, 220, 230, 255))
    # 兩邊霓虹柱（紅、藍）
    for sgn, col in ((-1, (255, 60, 110)), (1, (60, 190, 255))):
        px = mx + sgn * half
        gl = _gsp(int(S * 0.05), col)
        for yv in np.arange(top, H, gl.height * 0.45):
            _ac(im, gl, int(px - gl.width / 2), int(yv - gl.height / 2))
        d = _dr(im)
        d.rectangle([px - S * 0.008, top, px + S * 0.008, H], fill=col + (255,))
        d.rectangle([px - S * 0.003, top, px + S * 0.003, H], fill=(255, 255, 255, 255))
    # 前面排隊的球（只露出上半）
    br = S * 0.085
    for j, ox in enumerate((-1.6, -0.55, 0.55, 1.6)):
        bx, by = mx + ox * br * 1.25, H + br * 0.35
        if abs(bx - mx) + br > wb:
            continue
        _ac(im, _hoop_ball(int(br), 15 * j), int(bx - br), int(by - br))
    # 分數看板外框
    hw = g["bbw"] * 0.62
    d = _dr(im)
    d.rounded_rectangle([mx - hw / 2, g["y0"], mx + hw / 2, g["y0"] + g["hdh"]], radius=S * 0.015, fill=(8, 8, 12, 255),
                        outline=(255, 200, 60, 255), width=max(2, int(S * 0.006)))
    # 籃板外框（白邊）
    bx0, by0 = mx - g["bbw"] / 2, g["bb_y0"]
    d.rounded_rectangle([bx0 - S * 0.014, by0 - S * 0.014, bx0 + g["bbw"] + S * 0.014, by0 + g["bbh"] + S * 0.014],
                        radius=S * 0.012, fill=(235, 235, 240, 255))
    d.rectangle([bx0, by0, bx0 + g["bbw"], by0 + g["bbh"]], fill=(10, 10, 16, 255))
    return im


@lru_cache(maxsize=16)
def _hoop_ball(r, rot):
    """籃球（RGBA）：橘色、立體打光、黑色球縫。rot = 轉的角度（每 15 度一張快取）。"""
    r = max(3, int(r))
    q = 2
    R = r * q
    yy, xx = np.ogrid[-R:R + 1, -R:R + 1]
    dist = np.sqrt(xx * xx + yy * yy) / R
    lit = np.clip(1.15 - np.sqrt(((xx + R * 0.35) ** 2 + (yy + R * 0.4) ** 2)) / (R * 1.9), 0.35, 1.1)
    rgb = np.zeros((2 * R + 1, 2 * R + 1, 4), np.float32)
    rgb[..., 0] = 236 * lit
    rgb[..., 1] = 116 * lit
    rgb[..., 2] = 40 * lit
    rgb[..., 3] = np.clip((1 - dist) * R * 1.5, 0, 1) * 255
    im = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGBA")
    d = ImageDraw.Draw(im)
    lw = max(2, int(R * 0.06))
    c = (30, 16, 10, 255)
    d.line([(R, 1), (R, 2 * R - 1)], fill=c, width=lw)
    d.line([(1, R), (2 * R - 1, R)], fill=c, width=lw)
    d.arc([-R * 0.55, R * 0.1, R * 0.95, R * 1.9], -60, 60, fill=c, width=lw)
    d.arc([R * 1.05, R * 0.1, R * 2.55, R * 1.9], 120, 240, fill=c, width=lw)
    a = np.asarray(im.getchannel("A")).copy()
    im = im.rotate(rot, resample=Image.BICUBIC)
    im.putalpha(Image.fromarray(a))
    return im.resize((2 * r + 1, 2 * r + 1), Image.LANCZOS)


def _hoop_ring(d, g, wig):
    """籃框：後半圈、網子（往下收窄，進球時晃動）、前半圈。回傳 (畫後面, 畫前面) 兩個函式。"""
    mx, hy, rx, ry, nh, S = g["mx"], g["hoop_y"], g["rx"], g["ry"], g["net_h"], g["S"]
    lw = max(2, int(S * 0.008))

    def back():
        d.arc([mx - rx, hy - ry, mx + rx, hy + ry], 180, 360, fill=(200, 60, 20, 255), width=lw)

    def front():
        nb = rx * (0.55 + 0.12 * wig)
        for k in range(9):
            t = k / 8
            a = math.pi * t
            xt = mx - math.cos(a) * rx
            yt = hy + math.sin(a) * ry
            xb = mx - math.cos(a) * nb + wig * S * 0.006 * math.sin(k)
            d.line([(xt, yt), (xb, hy + nh)], fill=(245, 245, 245, 230), width=max(1, lw // 2))
        for j in (0.35, 0.7):
            w_ = rx + (nb - rx) * j
            d.arc([mx - w_, hy + nh * j - ry * 0.8, mx + w_, hy + nh * j + ry * 0.8], 0, 180, fill=(245, 245, 245, 210),
                  width=max(1, lw // 2))
        d.arc([mx - rx, hy - ry, mx + rx, hy + ry], 0, 180, fill=(236, 80, 30, 255), width=lw)
        d.rectangle([mx - S * 0.02, hy - ry * 0.4 - S * 0.03, mx + S * 0.02, hy - ry * 0.4], fill=(200, 200, 210, 255))
    return back, front


@_sc("投籃機")
def _hoop_shot(x: Ctx):
    """球從前面飛起來 → 落進籃框（網子晃）→ 分數加一、籃板螢幕閃一下換成照片 → 一句話；燈泡跑馬燈一直轉。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["投籃機"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _hoop_geo(W, H)
    S, mx = g["S"], g["mx"]
    im = _hoop_room(W, H).copy()
    t_shot = min(0.7, seg * 0.25)
    scored = lt >= t_shot
    score = i + (1 if scored else 0)
    # 籃板螢幕：進球前 = 上一張照片（第一張是 READY），進球後 = 這一張（白光閃一下）
    bx0, by0, bbw, bbh = mx - g["bbw"] / 2, g["bb_y0"], g["bbw"], g["bbh"]
    show = i if scored else i - 1
    sw_, sh_ = max(4, int(bbw)), max(4, int(bbh))
    if show >= 0:
        pic = x.img(show, sw_, sh_).astype(np.float32)
        if scored:
            fl = max(0.0, 1 - (lt - t_shot) / 0.35)
            pic = pic + (255 - pic) * fl * 0.85
        im.alpha_composite(Image.fromarray(np.clip(pic, 0, 255).astype(np.uint8)).convert("RGBA"), (int(bx0), int(by0)))
    else:
        _text(im, (mx, by0 + bbh / 2), "READY?", int(S * 0.09), fill=(120, 255, 140), kind="latin",
              alpha=int(255 * (0.55 + 0.45 * math.sin(lt * 9))), shadow=False)
    d = _dr(im)
    # 籃板的白框線＋玻璃反光
    d.rectangle([mx - bbw * 0.17, by0 + bbh * 0.58, mx + bbw * 0.17, by0 + bbh - 2], outline=(255, 255, 255, 200),
                width=max(2, int(S * 0.005)))
    d.polygon([(bx0 + bbw * 0.06, by0), (bx0 + bbw * 0.2, by0), (bx0 + bbw * 0.06, by0 + bbh * 0.45)], fill=(255, 255, 255, 34))
    # 籃板外一圈燈泡（跑馬燈；進球後快速閃）
    nb_ = 22
    per = 2 * (bbw + bbh)
    spd = 14 if scored and lt - t_shot < 0.8 else 5
    for k in range(nb_):
        s = per * k / nb_
        if s < bbw:
            px, py = bx0 + s, by0 - S * 0.03
        elif s < bbw + bbh:
            px, py = bx0 + bbw + S * 0.03, by0 + (s - bbw)
        elif s < 2 * bbw + bbh:
            px, py = bx0 + bbw - (s - bbw - bbh), by0 + bbh + S * 0.03
        else:
            px, py = bx0 - S * 0.03, by0 + bbh - (s - 2 * bbw - bbh)
        on = (int(lt * spd) + k) % 3 == 0
        r = S * 0.009
        col = (255, 220, 90) if on else (110, 80, 40)
        d.ellipse([px - r, py - r, px + r, py + r], fill=col + (255,))
    # 分數看板
    sc_fs = int(g["hdh"] * 0.62)
    pop = 1.0 + (0.25 * max(0.0, 1 - (lt - t_shot) / 0.3) if scored else 0.0)
    _text(im, (mx - g["bbw"] * 0.15, g["y0"] + g["hdh"] / 2), "SCORE", int(g["hdh"] * 0.38), fill=(255, 200, 60),
          kind="latin", shadow=False)
    _text(im, (mx + g["bbw"] * 0.17, g["y0"] + g["hdh"] / 2), f"{score:02d}", int(sc_fs * pop), fill=(255, 70, 60),
          kind="latin", stroke=max(1, int(S * 0.003)), stroke_fill=(90, 10, 10), shadow=False)
    # 籃框＋球
    wig = math.sin((lt - t_shot) * 26) * max(0.0, 1 - (lt - t_shot) / 0.6) if scored else 0.0
    back, front = _hoop_ring(d, g, wig)
    back()
    hy = g["hoop_y"]
    ball = None
    if lt < t_shot:
        u = lt / t_shot
        side = 1 if i % 2 == 0 else -1
        x0b, y0b = mx + side * S * 0.18, H + S * 0.12
        xb = x0b + (mx - x0b) * u
        peak = min(hy - S * 0.28, g["bb_y0"] + g["bbh"] * 0.4)
        yb = (1 - u) ** 2 * y0b + 2 * (1 - u) * u * (peak - (hy - peak) * 0.9) + u * u * (hy - S * 0.01)
        rb = S * (0.11 - 0.06 * u)
        ball = (xb, yb, rb, int(u * 360) // 15 * 15, u > 0.82)
    elif lt < t_shot + 0.35:
        u = (lt - t_shot) / 0.35
        rb = S * 0.05
        ball = (mx, hy - S * 0.01 + u * (g["net_h"] + S * 0.06), rb, 0, True)
    if ball and ball[4]:
        bi = _hoop_ball(int(ball[2]), ball[3])
        _ac(im, bi, int(ball[0] - bi.width / 2), int(ball[1] - bi.height / 2))
        d = _dr(im)
        back, front = _hoop_ring(d, g, wig)
    front()
    if ball and not ball[4]:
        bi = _hoop_ball(int(ball[2]), ball[3])
        _ac(im, bi, int(ball[0] - bi.width / 2), int(ball[1] - bi.height / 2))
    # 「唰！」＋ +1
    if scored and lt - t_shot < 0.7:
        p_ = (lt - t_shot) / 0.7
        _text(im, (mx + g["rx"] * 2.1, hy + g["net_h"] * 0.6 - p_ * S * 0.06), "+1", int(S * 0.08), fill=(255, 230, 80), kind="latin",
              stroke=max(2, int(S * 0.006)), stroke_fill=(120, 40, 10), alpha=int(255 * (1 - p_)))
        _text(im, (mx - g["rx"] * 2.1, hy + g["net_h"] * 0.6 - p_ * S * 0.05), "唰！", int(S * 0.07), fill=(255, 255, 255), kind="round",
              stroke=max(2, int(S * 0.005)), stroke_fill=(220, 60, 120), alpha=int(255 * (1 - p_)))
    # 一句話
    line = ps[i % len(ps)]
    ta = _out((lt - t_shot - 0.15) / 0.4) if lt > t_shot + 0.15 else 0.0
    if i < n - 1 and lt > seg - 0.3:
        ta *= max(0.0, (seg - lt) / 0.3)
    if ta > 0:
        k_ = _k(line, "title")
        fs = min(_fit(line, k_, g["text_w"], S * 0.13), int(S * 0.11))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 255, 255), kind=k_, stroke=max(2, fs // 9),
              stroke_fill=(220, 50, 120), alpha=int(255 * ta))
    return _np(im)


SCENES.update({
    "公園鞦韆": (5, "盪高一點|風吹過來的味道|童年的笑聲|{year} 一起長大",
             "陽光下的公園鞦韆：照片掛在鞦韆上盪來盪去（越盪越慢、停下來看清楚），盪到最高換下一張，"
             "地上影子跟著動、一句話（孩子、童年、公園、家人；字：一張一句）"),
    "蒲公英許願": (5, "許個願吧|輕輕一吹|願望飛到遠方|{year} 願望都實現",
              "黃昏草地上的蒲公英：毛球裡是一張圓形照片，絨毛一根根長出來，輕輕一吹整顆散成種子飛走，換下一張，"
              "一句話（許願、孩子、回憶、浪漫；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 公園鞦韆
def _swg_geo(W, H):
    land = W >= H
    S = min(W, H)
    if land:
        cx = W * 0.36
        bar = H * 0.1
        L = H * 0.5
        cw = S * 0.46
        text = (cx + S * 0.62 + (W - cx - S * 0.62) / 2, H * 0.4)
        text_w = W - cx - S * 0.68
    else:
        cx = W * 0.5
        bar = H * 0.2
        L = H * 0.36
        cw = W * 0.6
        text = (W / 2, H * 0.85)
        text_w = W * 0.86
    ch = cw * 0.78
    ground = bar + L + ch * 0.5 + S * 0.16
    return dict(land=land, S=S, cx=cx, bar=bar, L=L, cw=cw, ch=ch, ground=min(H * 0.97, ground), text=text, text_w=text_w)


@lru_cache(maxsize=4)
def _swg_park(W, H):
    """公園：藍天白雲、遠方圓圓的樹、草地、紅色鞦韆架（A 字形）。不透明 RGBA。"""
    g = _swg_geo(W, H)
    S, gy = g["S"], g["ground"]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    sky = np.array((120, 186, 240), np.float32) + (yy / max(1, gy))[..., None] * np.array((100, 50, 10), np.float32)
    sun = np.exp(-(((xx - W * 0.9) / (S * 0.5)) ** 2 + ((yy - H * 0.05) / (S * 0.5)) ** 2))
    sky = sky + sun[..., None] * np.array((60, 50, 20), np.float32)
    grass = np.array((110, 176, 70), np.float32) * (0.9 + 0.15 * ((yy - gy) / max(1.0, H - gy)))[..., None]
    gn = (np.sin(xx * 0.7 + np.sin(yy * 0.3) * 3) * np.sin(yy * 0.9)) > 0.6
    grass[gn] *= 0.9
    img = np.where((yy < gy - S * 0.1)[..., None], sky, grass)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    d = _dr(im)
    rnd = random.Random(W + H * 5)
    # 白雲
    for k in range(3 if g["land"] else 2):
        ccx, ccy = W * (0.55 + 0.25 * k) % W, H * (0.08 + 0.06 * k)
        for j in range(5):
            r = S * rnd.uniform(0.04, 0.07)
            ox = (j - 2) * r * 0.9
            d.ellipse([ccx + ox - r, ccy - r * (0.7 + 0.3 * (j % 2)), ccx + ox + r, ccy + r * 0.6], fill=(255, 255, 255, 230))
    # 遠方的樹（草地上方一排）
    ty = gy - S * 0.1
    x = -S * 0.05
    while x < W + S * 0.1:
        r = S * rnd.uniform(0.06, 0.11)
        d.rectangle([x - r * 0.12, ty - r * 0.6, x + r * 0.12, ty + S * 0.01], fill=(110, 80, 50, 255))
        col = rnd.choice([(70, 140, 70), (60, 126, 66), (88, 156, 76)])
        d.ellipse([x - r, ty - r * 2.1, x + r, ty - r * 0.3], fill=col + (255,))
        d.ellipse([x - r * 0.6, ty - r * 2.0, x + r * 0.2, ty - r * 1.3], fill=tuple(min(255, c + 30) for c in col) + (255,))
        x += r * rnd.uniform(1.4, 2.2)
    d.rectangle([0, ty, W, ty + S * 0.012], fill=(96, 160, 64, 255))
    # 小花
    for _ in range(int(W * H / 9000) + 10):
        fx, fy = rnd.random() * W, gy - S * 0.05 + rnd.random() * (H - gy + S * 0.05)
        r = S * 0.006
        d.ellipse([fx - r, fy - r, fx + r, fy + r], fill=rnd.choice([(255, 255, 255, 255), (255, 220, 80, 255), (255, 150, 180, 255)]))
    # 鞦韆架
    cx, bar = g["cx"], g["bar"]
    half = g["cw"] * 0.95 if g["land"] else W * 0.36
    lw = max(4, int(S * 0.018))
    for sgn in (-1, 1):
        px = cx + sgn * half
        d.line([(px, bar), (px + sgn * S * 0.14, gy + S * 0.02)], fill=(200, 50, 50, 255), width=lw)
        d.line([(px, bar), (px - sgn * S * 0.06, gy + S * 0.02)], fill=(176, 40, 40, 255), width=lw)
    d.rounded_rectangle([cx - half - lw, bar - lw, cx + half + lw, bar + lw], radius=lw, fill=(220, 64, 60, 255))
    d.line([(cx - half - lw, bar - lw * 0.4), (cx + half + lw, bar - lw * 0.4)], fill=(255, 140, 130, 255), width=max(1, lw // 3))
    return im


def _swg_card(x: Ctx, i, w, h):
    w, h = max(10, int(w)), max(10, int(h))
    bd = max(3, int(w * 0.04))
    seat = max(4, int(h * 0.1))
    card = Image.new("RGBA", (w, h + seat), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=bd, fill=(255, 252, 244, 255))
    card.paste(Image.fromarray(x.img(i, w - bd * 2, h - bd * 2)), (bd, bd))
    d.rounded_rectangle([-bd, h - seat * 0.2, w + bd - 1, h + seat - 1], radius=seat * 0.3, fill=(170, 110, 60, 255))
    d.line([(0, h + seat * 0.35), (w, h + seat * 0.35)], fill=(140, 86, 44, 255), width=max(1, seat // 6))
    return card


@_sc("公園鞦韆")
def _park_swing(x: Ctx):
    """一開始從最高點盪下來 → 越盪越慢、在中間停住看照片＋一句話 → 再越盪越高，盪到最高（照片在畫面外側）換下一張。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["公園鞦韆"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _swg_geo(W, H)
    S, cx, bar, L, cw, ch = g["S"], g["cx"], g["bar"], g["L"], g["cw"], g["ch"]
    im = _swg_park(W, H).copy()
    k = max(2, int(round(seg / 1.5)))
    amp = 7 + 38 * (1 - 2 * q) ** 2
    if i == 0:
        amp = 7 + 38 * max(0.0, 1 - 2 * q) ** 2 * 0.6 if q < 0.5 else amp
    if i == n - 1 and q > 0.5:
        amp = 7 * (1 - (q - 0.5) * 1.2)
    th = amp * math.cos(2 * math.pi * k * q)
    tr = math.radians(th)
    px, py = cx + math.sin(tr) * L, bar + math.cos(tr) * L
    # 地上影子
    d = _dr(im)
    sw = cw * 0.55 * (1 - 0.3 * abs(math.sin(tr)))
    sx = cx + math.sin(tr) * L * 0.8
    d.ellipse([sx - sw, g["ground"] - S * 0.02, sx + sw, g["ground"] + S * 0.025], fill=(40, 80, 30, 80))
    # 繩子：從橫桿到照片上面兩個角
    card = _swg_card(x, i, cw, ch)
    hc = card.height
    ctr = (px, py)
    lw = max(2, int(S * 0.006))
    for sgn in (-1, 1):
        lx, ly = sgn * cw * 0.42, -hc / 2
        rx = ctr[0] + lx * math.cos(tr) + ly * math.sin(tr)
        ry = ctr[1] - lx * math.sin(tr) + ly * math.cos(tr)
        d.line([(cx, bar), (rx, ry)], fill=(120, 96, 70, 255), width=lw)
    d.ellipse([cx - lw * 2.2, bar - lw * 2.2, cx + lw * 2.2, bar + lw * 2.2], fill=(80, 80, 90, 255))
    rc = card.rotate(th, resample=Image.BICUBIC, expand=True) if abs(th) > 0.05 else card
    shd = Image.new("RGBA", rc.size, (0, 0, 0, 0))
    shd.putalpha(Image.fromarray((np.asarray(rc.getchannel("A"), np.float32) * 0.3).astype(np.uint8)))
    _ac(im, shd, int(px - rc.width / 2 + S * 0.012), int(py - rc.height / 2 + S * 0.016))
    _ac(im, rc, int(px - rc.width / 2), int(py - rc.height / 2))
    # 一句話（盪得小的時候）
    line = ps[i % len(ps)]
    ta = max(0.0, min(1.0, (0.36 - abs(q - 0.5)) / 0.1)) if not (i == n - 1 and q > 0.5) else 1.0
    if ta > 0:
        k_ = _k(line, "round")
        fs = min(_fit(line, k_, g["text_w"], S * 0.12), int(S * 0.1))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 255, 255), kind=k_, stroke=max(2, fs // 9),
              stroke_fill=(60, 120, 200), alpha=int(255 * ta))
    return _np(im)


# -------- 蒲公英許願
def _dnd_geo(W, H):
    land = W >= H
    S = min(W, H)
    if land:
        cx, cy, R = W * 0.36, H * 0.44, S * 0.34
        text = (cx + R * 1.2 + (W - cx - R * 1.2) / 2, H * 0.44)
        text_w = W - cx - R * 1.35
    else:
        cx, cy, R = W * 0.5, H * 0.42, W * 0.4
        text = (W / 2, H * 0.12)
        text_w = W * 0.86
    return dict(land=land, S=S, cx=cx, cy=cy, R=R, text=text, text_w=text_w)


@lru_cache(maxsize=4)
def _dnd_meadow(W, H):
    """黃昏草地：橘粉色天空、柔和光點、前景高高的草（剪影）。不透明 RGBA。"""
    g = _dnd_geo(W, H)
    S = g["S"]
    bg = _night_bg(W, H, (250, 176, 120), (120, 80, 96)).astype(np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    sun = np.exp(-(((xx - W * 0.82) / (S * 0.45)) ** 2 + ((yy - H * 0.55) / (S * 0.35)) ** 2))
    bg = bg + sun[..., None] * np.array((80, 60, 20), np.float32)
    hor = H * 0.78
    gk = np.clip((yy - (hor - H * 0.06)) / (H * 0.12), 0, 1)[..., None]
    field = np.array((96, 84, 58), np.float32) * (1 - 0.35 * np.clip((yy - hor) / (H - hor + 1), 0, 1))[..., None]
    bg = bg * (1 - gk) + field * gk
    im = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8)).convert("RGBA")
    rnd = random.Random(W * 11 + H)
    for _ in range(14):
        r = int(S * rnd.uniform(0.02, 0.06))
        gl = _gsp(r, (255, 230, 180))
        _ac(im, gl, int(rnd.random() * W - r), int(rnd.random() * H * 0.8 - r))
    d = _dr(im)
    for _ in range(int(W / max(2.0, S * 0.008))):
        bx = rnd.random() * W
        hh = S * rnd.uniform(0.08, 0.3)
        lean = S * rnd.uniform(-0.05, 0.05)
        d.line([(bx, H), (bx + lean, H - hh - (H - hor) * 0.6)], fill=rnd.choice([(60, 54, 40, 255), (84, 80, 50, 255), (110, 96, 60, 255)]),
               width=max(1, int(S * 0.004)))
    # 蒲公英的莖
    cx, cy, R = g["cx"], g["cy"], g["R"]
    pts = [(cx + math.sin(t * 1.4) * S * 0.03, cy + R * 0.2 + (H - cy) * t) for t in np.linspace(0, 1, 16)]
    d.line(pts, fill=(96, 120, 60, 255), width=max(3, int(S * 0.012)))
    lf = [(cx, H - S * 0.02), (cx - S * 0.2, H - S * 0.18), (cx - S * 0.05, H - S * 0.07)]
    d.polygon(lf, fill=(84, 108, 54, 255))
    return im


@lru_cache(maxsize=6)
def _dnd_fluff(R):
    """一圈絨毛（RGBA）：從中心放射的白色細線，尾端一朵小毛球。"""
    R = max(8, int(R))
    q = 2
    sz = (2 * R + 1) * q
    im = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    rnd = random.Random(R)
    c = sz / 2
    for k in range(110):
        a = k / 110 * 2 * math.pi + rnd.uniform(-0.02, 0.02)
        r1 = R * q * rnd.uniform(0.86, 0.98)
        ex, ey = c + math.cos(a) * r1, c + math.sin(a) * r1
        d.line([(c + math.cos(a) * R * q * 0.6, c + math.sin(a) * R * q * 0.6), (ex, ey)], fill=(255, 255, 250, 150), width=q)
        for j in range(5):
            b = a + (j - 2) * 0.22
            d.line([(ex, ey), (ex + math.cos(b) * R * q * 0.08, ey + math.sin(b) * R * q * 0.08)], fill=(255, 255, 255, 190), width=1)
    return im.resize((2 * R + 1, 2 * R + 1), Image.LANCZOS)


@lru_cache(maxsize=4)
def _dnd_seed(r):
    """一顆飛走的種子（RGBA）：小傘狀絨毛＋下面一根短細線。"""
    r = max(3, int(r))
    im = Image.new("RGBA", (2 * r + 1, 3 * r + 1), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for j in range(7):
        b = math.pi + j / 6 * math.pi
        d.line([(r, r), (r + math.cos(b) * r, r + math.sin(b) * r)], fill=(255, 255, 255, 220), width=1)
    d.line([(r, r), (r, r * 2.6)], fill=(240, 236, 220, 220), width=1)
    d.ellipse([r - 1, r * 2.6 - 1, r + 1, r * 2.6 + 1], fill=(150, 120, 80, 255))
    return im


@_sc("蒲公英許願")
def _dandelion(x: Ctx):
    """圓形照片慢慢出現、絨毛一根根長出來 → 一句話 → 一陣風：照片淡掉、種子往右上飛走 → 下一張。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["蒲公英許願"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _dnd_geo(W, H)
    S, cx, cy, R = g["S"], g["cx"], g["cy"], g["R"]
    im = _dnd_meadow(W, H).copy()
    t_in = min(0.7, seg * 0.22)
    t_blow = min(0.9, seg * 0.28) if i < n - 1 else 0.0
    grow = _out(lt / t_in)
    blow = _e((lt - (seg - t_blow)) / t_blow) if t_blow > 0 and lt > seg - t_blow else 0.0
    sway = math.sin(lt * 1.3) * S * 0.006
    hx, hy = cx + sway, cy
    d = _dr(im)
    br = max(2.0, S * 0.022)
    d.ellipse([hx - br, hy + R * 0.2 - br * 1.6, hx + br, hy + R * 0.2 + br * 0.4], fill=(150, 130, 70, 255))
    # 絨毛（長出來；吹走時變淡）
    fa = grow * (1 - blow)
    if fa > 0.02:
        fl = _dnd_fluff(int(R))
        if fa < 0.99:
            fl = Image.fromarray((np.asarray(fl, np.float32) * [1, 1, 1, fa]).astype(np.uint8), "RGBA")
        _ac(im, fl, int(hx - fl.width / 2), int(hy - fl.height / 2))
    # 圓形照片
    pr = int(R * 0.62 * (0.6 + 0.4 * grow))
    pa = grow * (1 - blow)
    if pa > 0.02 and pr > 4:
        pic = Image.fromarray(x.img(i, 2 * pr, 2 * pr)).convert("RGBA")
        mk = Image.new("L", (2 * pr * 2, 2 * pr * 2), 0)
        ImageDraw.Draw(mk).ellipse([0, 0, 4 * pr - 1, 4 * pr - 1], fill=255)
        mk = mk.resize((2 * pr, 2 * pr), Image.LANCZOS)
        mk = Image.fromarray((np.asarray(mk, np.float32) * pa).astype(np.uint8))
        pic.putalpha(mk)
        gl = _gsp(int(pr * 1.25), (255, 246, 220))
        if pa < 0.99:
            gl = Image.fromarray((np.asarray(gl, np.float32) * [1, 1, 1, pa * 0.7]).astype(np.uint8), "RGBA")
        _ac(im, gl, int(hx - gl.width / 2), int(hy - gl.height / 2))
        _ac(im, pic, int(hx - pr), int(hy - pr))
        d = _dr(im)
        d.ellipse([hx - pr, hy - pr, hx + pr, hy + pr], outline=(255, 255, 250, int(200 * pa)), width=max(1, int(S * 0.005)))
    # 吹走的種子
    if blow > 0:
        rnd = random.Random(i * 97 + x.seed)
        sd = _dnd_seed(int(S * 0.026))
        for k in range(40):
            a = rnd.uniform(0, 2 * math.pi)
            r0 = R * rnd.uniform(0.3, 0.95)
            sp = rnd.uniform(0.6, 1.4)
            bm = blow ** 1.7
            bx = hx + math.cos(a) * r0 * (1 + bm) + bm * sp * W * 0.6
            by = hy + math.sin(a) * r0 * (1 + bm) - bm * sp * H * 0.3 + math.sin(blow * 6 + k) * S * 0.03
            al = 1 - max(0.0, blow - 0.6) / 0.4
            s2 = sd if al > 0.98 else Image.fromarray((np.asarray(sd, np.float32) * [1, 1, 1, al]).astype(np.uint8), "RGBA")
            _ac(im, s2, int(bx - sd.width / 2), int(by - sd.height / 3))
    # 一句話
    line = ps[i % len(ps)]
    ta = _out((lt - t_in * 0.8) / 0.4) if lt > t_in * 0.8 else 0.0
    ta *= 1 - blow
    if ta > 0:
        k_ = _k(line, "hand")
        fs = min(_fit(line, k_, g["text_w"], S * 0.12), int(S * 0.1))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 250, 236), kind=k_, stroke=max(2, fs // 10),
              stroke_fill=(150, 80, 70), alpha=int(255 * ta))
    return _np(im)


SCENES.update({
    "時光沙漏": (5, "時間過得好快|一點一滴|都是珍貴的回憶|{year} 珍惜每一刻",
             "木桌上的老沙漏：細沙從上面流下來，下面堆起來的沙慢慢變成一張照片，沙流完沙漏翻過來換下一張，"
             "一句話（年度回顧、時間、回憶、長輩、成長；字：一張一句）"),
    "螢火蟲瓶": (5, "收集每一道光|夏夜的約定|閃閃發亮的日子|{year} 你是我的光",
             "夏夜森林裡的玻璃罐：螢火蟲從四面八方飛進罐子，罐子裡的照片被照亮，飛走後換下一張，"
             "手寫字一句話（夏天、回憶、孩子、浪漫；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 時光沙漏
def _hgl_geo(W, H):
    land = W >= H
    S = min(W, H)
    if land:
        HH = H * 0.86
        cx, cy = W * 0.33, H * 0.5
    else:
        HH = min(H * 0.64, W * 1.45)
        cx, cy = W * 0.5, H * 0.42
    BW = HH * 0.56
    if land:
        x0 = cx + BW / 2 + S * 0.04
        text, text_w = ((x0 + W) / 2, H * 0.5), W - x0 - S * 0.08
    else:
        text, text_w = (W / 2, (cy + HH / 2 + H) / 2), W * 0.86
    return dict(land=land, S=S, cx=cx, cy=cy, HH=HH, BW=BW, B=BW * 0.4, cap=HH * 0.06, text=text, text_w=text_w)


@lru_cache(maxsize=4)
def _hgl_bg(W, H):
    """暖色書房：深咖啡牆、右上檯燈暖光、散景光點、木桌面、沙漏影子。不透明 RGBA。"""
    g = _hgl_geo(W, H)
    S = g["S"]
    bg = _night_bg(W, H, (76, 52, 38), (34, 22, 18)).astype(np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    lamp = np.exp(-(((xx - W * 0.86) / (S * 0.6)) ** 2 + ((yy - H * 0.1) / (S * 0.5)) ** 2))
    bg += lamp[..., None] * np.array((110, 76, 30), np.float32)
    ty = g["cy"] + g["HH"] / 2 - g["cap"] * 0.4
    wood = np.array((110, 70, 40), np.float32) * (1 + 0.12 * np.sin(xx * 0.03 + np.sin(yy * 0.05) * 2))[..., None]
    wood *= (1 - 0.3 * np.clip((yy - ty) / max(1.0, H - ty), 0, 1))[..., None]
    bg = np.where((yy >= ty)[..., None], wood, bg)
    im = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8)).convert("RGBA")
    rnd = random.Random(W * 7 + H)
    for _ in range(12):
        r = int(S * rnd.uniform(0.02, 0.05))
        _ac(im, _gsp(r, (255, 200, 120)), int(rnd.random() * W - r), int(rnd.random() * ty * 0.9 - r))
    d = _dr(im)
    d.line([(0, ty), (W, ty)], fill=(150, 100, 60, 255), width=max(1, int(S * 0.006)))
    cx, bw = g["cx"], g["BW"]
    sh = Image.new("L", (int(bw * 1.6), int(S * 0.08)), 0)
    ImageDraw.Draw(sh).ellipse([0, 0, sh.width - 1, sh.height - 1], fill=120)
    sh = sh.filter(ImageFilter.GaussianBlur(max(1, S * 0.012)))
    shl = Image.new("RGBA", sh.size, (20, 10, 4, 255))
    shl.putalpha(sh)
    _ac(im, shl, int(cx - sh.width / 2 + S * 0.03), int(ty - sh.height * 0.45))
    return im


@lru_cache(maxsize=4)
def _hgl_parts(W, H):
    """沙漏小圖座標、上下兩個玻璃泡的遮罩、沙的紋理、前景（玻璃反光＋木頭上下蓋＋柱子）。"""
    g = _hgl_geo(W, H)
    sw, sh = int(g["BW"]) + 4, int(g["HH"]) + 4
    B, cap = g["B"], g["cap"]
    gh = g["HH"] / 2 - cap
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    rx, ry = xx - sw / 2, yy - sh / 2
    v = np.abs(ry) / max(1.0, gh)
    nk = B * 0.08
    hw = nk + (B - nk) * np.sin(np.clip(v / 0.55, 0, 1) * np.pi / 2) ** 1.2
    hw = hw * (1 - np.clip((v - 0.8) / 0.2, 0, 1) ** 2 * 0.25)
    inside = (np.abs(rx) <= hw) & (v <= 1)
    low = inside & (ry >= 0)
    up = inside & (ry < 0)
    rnd = np.random.default_rng(sw * 3 + sh)
    sand = np.array((222, 184, 124), np.float32) * (0.9 + 0.2 * rnd.random((sh, sw, 1), dtype=np.float32))
    # 前景
    fr = np.zeros((sh, sw, 4), np.float32)
    fr[inside] = (255, 255, 255, 26)
    edge = inside & ~(np.roll(inside, 2, 1) & np.roll(inside, -2, 1) & np.roll(inside, 2, 0) & np.roll(inside, -2, 0))
    fr[edge] = (255, 250, 236, 150)
    hl = inside & (np.abs(rx + hw * 0.6) < np.maximum(1.0, hw * 0.07)) & (v > 0.15) & (v < 0.85)
    fr[hl] = (255, 255, 255, 90)
    front = Image.fromarray(fr.astype(np.uint8), "RGBA")
    d = ImageDraw.Draw(front)
    S = g["S"]
    pw = max(3, int(g["BW"] * 0.05))
    for sgn in (-1, 1):
        px = sw / 2 + sgn * (g["BW"] / 2 - pw * 1.4)
        d.rounded_rectangle([px - pw / 2, sh / 2 - gh - 1, px + pw / 2, sh / 2 + gh + 1], radius=pw // 2, fill=(132, 84, 46, 255))
        d.line([(px - pw * 0.2, sh / 2 - gh), (px - pw * 0.2, sh / 2 + gh)], fill=(176, 120, 72, 255), width=max(1, pw // 4))
    for top in (True, False):
        y0 = 2 if top else sh - 2 - cap
        d.rounded_rectangle([2, y0, sw - 3, y0 + cap], radius=max(2, int(cap * 0.3)), fill=(118, 72, 40, 255))
        d.line([(6, y0 + cap * 0.25), (sw - 7, y0 + cap * 0.25)], fill=(170, 116, 70, 255), width=max(1, int(cap * 0.12)))
        d.line([(6, y0 + cap * 0.8), (sw - 7, y0 + cap * 0.8)], fill=(84, 50, 26, 255), width=max(1, int(cap * 0.08)))
    return dict(sw=sw, sh=sh, rx=rx, ry=ry, v=v, hw=hw, low=low, up=up, sand=sand, front=front, gh=gh, nk=nk)


@_sc("時光沙漏")
def _hourglass(x: Ctx):
    """上面的沙流下來、下面堆起來的沙變成照片（沙的高度＝照片露出多少）→ 一句話 → 照片變回沙、沙漏翻過來 → 下一張。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["時光沙漏"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _hgl_geo(W, H)
    P = _hgl_parts(W, H)
    S, B = g["S"], g["B"]
    last = i == n - 1
    t_flip = 0.0 if last else min(0.55, seg * 0.16)
    t_sandify = 0.0 if last else min(0.35, seg * 0.1)
    t_fill = max(0.3, seg - t_flip - t_sandify - min(0.6, seg * 0.15))
    p = _e(lt / t_fill) * 0.97 + 0.03 if lt < t_fill else 1.0
    sandify = _e((lt - (seg - t_flip - t_sandify)) / max(0.01, t_sandify)) if not last else 0.0
    flip = _e((lt - (seg - t_flip)) / t_flip) if t_flip > 0 and lt > seg - t_flip else 0.0
    rx, v, up, low = P["rx"], P["v"], P["up"], P["low"]
    bend = 1 - np.clip((rx / B) ** 2, 0, 1)
    # 上面的沙（中間凹下去）
    lev = (1 - p) ** 0.75 * 0.94
    upper = up & (v <= lev - 0.08 * lev * bend)
    # 下面：堆起來的高度（中間凸起）；沙堆裡面是照片，最上面一層是沙
    ve = 1 - p * 0.92 - 0.07 * p * bend
    band = max(0.02, 0.04 * (1 - p) + 0.015)
    pile = low & (v >= ve)
    top_band = pile & (v < ve + band)
    gh, sw, sh = P["gh"], P["sw"], P["sh"]
    pic = np.zeros((sh, sw, 3), np.float32)
    ph = x.img(i, int(2 * B), max(4, int(gh))).astype(np.float32)
    y0 = sh // 2
    x0 = int(sw / 2 - B)
    hh, ww = min(ph.shape[0], sh - y0), min(ph.shape[1], sw - x0)
    pic[y0:y0 + hh, x0:x0 + ww] = ph[:hh, :ww]
    sand = P["sand"]
    out = np.zeros((sh, sw, 4), np.float32)
    photo_px = pile & ~top_band
    if sandify > 0:
        pic = pic * (1 - sandify) + sand * sandify
    out[..., :3] = np.where(photo_px[..., None], pic, sand)
    alpha = (upper | pile).astype(np.float32)
    # 流下來的沙（細細一條）
    if 0.03 < p < 0.999:
        stream = (np.abs(rx) < max(1.0, P["nk"] * 0.45)) & ((up & (v < lev)) | (low & (v < ve)))
        alpha = np.maximum(alpha, stream.astype(np.float32))
    out[..., 3] = alpha * 255
    spr = Image.fromarray(out.astype(np.uint8), "RGBA")
    spr.alpha_composite(P["front"])
    im = _hgl_bg(W, H).copy()
    cx, cy = g["cx"], g["cy"]
    if flip > 0:
        lift = math.sin(math.pi * flip)
        sc = 1 - 0.32 * lift
        spr = spr.resize((max(4, int(sw * sc)), max(4, int(sh * sc))), Image.BILINEAR)
        spr = spr.rotate(-180 * flip, resample=Image.BICUBIC, expand=True)
        cy = cy - lift * S * 0.05
    _ac(im, spr, int(cx - spr.width / 2), int(cy - spr.height / 2))
    # 一句話（照片露出一半以後出現，翻轉前收）
    line = ps[i % len(ps)]
    ta = _out((p - 0.45) / 0.3) * (1 - sandify) if p > 0.45 else 0.0
    if ta > 0:
        k_ = _k(line, "serif")
        fs = min(_fit(line, k_, g["text_w"], S * 0.12), int(S * 0.1))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 236, 200), kind=k_, stroke=max(2, fs // 10),
              stroke_fill=(90, 56, 30), alpha=int(255 * ta))
    return _np(im)


# -------- 螢火蟲瓶
def _ffj_geo(W, H):
    land = W >= H
    S = min(W, H)
    if land:
        JH = H * 0.8
        JW = JH * 0.68
        cx, cy = W * 0.34, H * 0.52
        x0 = cx + JW / 2 + S * 0.05
        text, text_w = ((x0 + W) / 2, H * 0.48), W - x0 - S * 0.08
    else:
        JW = min(W * 0.72, H * 0.42)
        JH = JW / 0.68
        cx, cy = W * 0.5, H * 0.44
        text, text_w = (W / 2, (cy + JH / 2 + H) / 2), W * 0.86
    return dict(land=land, S=S, JW=JW, JH=JH, cx=cx, cy=cy, text=text, text_w=text_w)


@lru_cache(maxsize=4)
def _ffj_bg(W, H):
    """夏夜森林：深藍綠漸層、星星、月光、樹的剪影、草地、罐子放在青苔石頭上。不透明 RGBA。"""
    g = _ffj_geo(W, H)
    S = g["S"]
    im = Image.fromarray(_night_bg(W, H, (10, 20, 46), (14, 34, 30))).convert("RGBA")
    rnd = random.Random(W * 5 + H * 3)
    d = _dr(im)
    for _ in range(int(W * H / 5000) + 20):
        sx, sy = rnd.random() * W, rnd.random() * H * 0.55
        r = rnd.choice((0.6, 0.8, 1.2)) * max(1.0, S * 0.002)
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 255, 240, rnd.randint(90, 220)))
    mx, my = W * 0.84, H * 0.14
    _ac(im, _gsp(int(S * 0.18), (150, 180, 220)), int(mx - S * 0.18), int(my - S * 0.18))
    d = _dr(im)
    mr = S * 0.05
    d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=(246, 242, 220, 255))
    hor = H * 0.62
    x = -S * 0.1
    while x < W + S * 0.1:
        r = S * rnd.uniform(0.08, 0.16)
        col = rnd.choice([(12, 30, 28, 255), (16, 38, 32, 255), (10, 26, 24, 255)])
        top = hor - r * rnd.uniform(2.2, 3.4)
        d.polygon([(x - r, hor + S * 0.02), (x, top), (x + r, hor + S * 0.02)], fill=col)
        d.polygon([(x - r * 0.8, hor - r * 0.6), (x, top - r * 0.2), (x + r * 0.8, hor - r * 0.6)], fill=col)
        x += r * rnd.uniform(0.9, 1.5)
    yy = np.linspace(0, 1, H - int(hor), dtype=np.float32)[:, None, None]
    ground = (np.array((18, 46, 30), np.float32) * (1 - 0.4 * yy)).astype(np.uint8)
    im.paste(Image.fromarray(np.broadcast_to(ground, (H - int(hor), W, 3)).copy()).convert("RGBA"), (0, int(hor)))
    d = _dr(im)
    by = g["cy"] + g["JH"] / 2
    d.ellipse([g["cx"] - g["JW"] * 0.75, by - S * 0.035, g["cx"] + g["JW"] * 0.75, by + S * 0.06], fill=(40, 62, 44, 255))
    d.ellipse([g["cx"] - g["JW"] * 0.6, by - S * 0.03, g["cx"] + g["JW"] * 0.5, by + S * 0.01], fill=(64, 92, 56, 255))
    for _ in range(int(W / max(2.0, S * 0.007))):
        bx = rnd.random() * W
        hh = S * rnd.uniform(0.05, 0.2)
        d.line([(bx, H), (bx + S * rnd.uniform(-0.04, 0.04), H - hh)], fill=rnd.choice([(20, 52, 34, 255), (28, 66, 40, 255)]),
               width=max(1, int(S * 0.004)))
    return im


@lru_cache(maxsize=4)
def _ffj_jar(JW, JH):
    """玻璃罐（RGBA 前景）：金屬蓋、麻繩、玻璃反光。回傳 (前景, 照片框 (x0, y0, x1, y1), 圓角)。"""
    JW, JH = max(20, int(JW)), max(20, int(JH))
    q = 2
    im = Image.new("RGBA", (JW * q, JH * q), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w, h = JW * q, JH * q
    body = [w * 0.02, h * 0.16, w * 0.98, h * 0.995]
    rad = w * 0.16
    d.rounded_rectangle(body, radius=rad, fill=(200, 230, 240, 34), outline=(220, 240, 250, 150), width=max(2, int(w * 0.012)))
    d.rounded_rectangle([w * 0.12, h * 0.08, w * 0.88, h * 0.18], radius=w * 0.03, fill=(200, 230, 240, 40),
                        outline=(220, 240, 250, 150), width=max(2, int(w * 0.01)))
    d.rounded_rectangle([w * 0.1, 0, w * 0.9, h * 0.095], radius=w * 0.03, fill=(150, 140, 120, 255))
    for k in range(6):
        yk = h * (0.012 + k * 0.014)
        d.line([(w * 0.11, yk), (w * 0.89, yk)], fill=(190, 180, 150, 255) if k % 2 else (120, 110, 92, 255), width=max(1, q))
    for k in range(3):
        yk = h * (0.115 + k * 0.022)
        d.line([(w * 0.1, yk), (w * 0.9, yk + h * 0.006)], fill=(186, 150, 96, 255), width=max(2, int(h * 0.01)))
    d.line([(w * 0.86, h * 0.14), (w * 0.95, h * 0.24), (w * 0.9, h * 0.27)], fill=(186, 150, 96, 255), width=max(2, int(h * 0.009)))
    d.rounded_rectangle([w * 0.1, h * 0.24, w * 0.16, h * 0.86], radius=w * 0.03, fill=(255, 255, 255, 70))
    d.rounded_rectangle([w * 0.82, h * 0.3, w * 0.85, h * 0.6], radius=w * 0.015, fill=(255, 255, 255, 50))
    im = im.resize((JW, JH), Image.LANCZOS)
    box = (int(JW * 0.17), int(JH * 0.27), int(JW * 0.83), int(JH * 0.9))
    return im, box, max(2, int(JW * 0.06))


@_sc("螢火蟲瓶")
def _firefly_jar(x: Ctx):
    """螢火蟲從畫面各處飛進罐子 → 照片被照亮＋一句話 → 螢火蟲飛走、照片變暗 → 下一張。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["螢火蟲瓶"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _ffj_geo(W, H)
    S, cx, cy, JW, JH = g["S"], g["cx"], g["cy"], g["JW"], g["JH"]
    im = _ffj_bg(W, H).copy()
    t_in = min(1.2, seg * 0.35)
    t_out = 0.0 if i == n - 1 else min(0.8, seg * 0.22)
    gin = _out(lt / t_in)
    gout = _e((lt - (seg - t_out)) / t_out) if t_out > 0 and lt > seg - t_out else 0.0
    gl = gin * (1 - gout)
    jar, box, rad = _ffj_jar(int(JW), int(JH))
    jx, jy = int(cx - jar.width / 2), int(cy - jar.height / 2)
    bx0, by0, bx1, by1 = box
    # 罐子裡的光
    if gl > 0.02:
        glow = _gsp(int(JW * 0.55), (255, 214, 110))
        if gl < 0.99:
            glow = Image.fromarray((np.asarray(glow, np.float32) * [1, 1, 1, gl]).astype(np.uint8), "RGBA")
        _ac(im, glow, int(cx - glow.width / 2), int(jy + (by0 + by1) / 2 - glow.height / 2))
    # 照片（亮度跟著螢火蟲）
    pw, ph = bx1 - bx0, by1 - by0
    pa = min(1.0, gin * 1.6) * (1 - gout)
    if pa > 0.02 and pw > 4 and ph > 4:
        arr = x.img(i, pw, ph).astype(np.float32)
        warm = np.array((1.0, 0.92, 0.72), np.float32)
        b = 0.28 + 0.72 * gl
        arr = np.clip(arr * (b * (warm + (1 - warm) * gl)), 0, 255).astype(np.uint8)
        pic = Image.fromarray(arr).convert("RGBA")
        mk = Image.new("L", (pw, ph), 0)
        ImageDraw.Draw(mk).rounded_rectangle([0, 0, pw - 1, ph - 1], radius=rad, fill=int(255 * pa))
        pic.putalpha(mk)
        _ac(im, pic, jx + bx0, jy + by0)
    _ac(im, jar, jx, jy)
    # 螢火蟲
    rnd = random.Random(x.seed * 31 + i)
    for k in range(26):
        ox, oy = rnd.random() * W, rnd.random() * H * 0.85
        ix = jx + bx0 + rnd.random() * pw
        iy = jy + by0 + rnd.random() * ph
        off = rnd.random()
        sp = rnd.uniform(0.8, 1.6)
        ph_ = rnd.random() * 6.28
        gk = max(0.0, min(1.0, gin * 1.5 - off * 0.5))
        ok = max(0.0, min(1.0, gout * 1.4 - off * 0.4))
        k_in = _e(gk) * (1 - _e(ok))
        wx = ox + math.sin(lt * sp + ph_) * S * 0.04
        wy = oy + math.cos(lt * sp * 0.8 + ph_) * S * 0.03
        if ok > 0:                                   # 飛走：往上散開
            wx = ix + (ox - ix) * 0.6 + math.sin(ph_) * S * 0.2 * ok
            wy = iy - ok * H * 0.4 - S * 0.05
        jxk = ix + math.sin(lt * 2.2 * sp + ph_) * pw * 0.06
        jyk = iy + math.cos(lt * 1.8 * sp + ph_) * ph * 0.05
        fx = wx + (jxk - wx) * k_in
        fy = wy + (jyk - wy) * k_in
        fl = 0.55 + 0.45 * math.sin(lt * 5 * sp + ph_ * 3)
        r = max(2, int(S * 0.022 * (0.6 + 0.6 * fl)))
        spr = _gsp(r, (255, 236, 120))
        _ac(im, spr, int(fx - spr.width / 2), int(fy - spr.height / 2))
        d = _dr(im)
        cr = max(1.0, S * 0.0045)
        d.ellipse([fx - cr, fy - cr, fx + cr, fy + cr], fill=(255, 255, 210, int(150 + 100 * fl)))
    # 一句話
    line = ps[i % len(ps)]
    ta = _out((lt - t_in * 0.7) / 0.45) * (1 - gout) if lt > t_in * 0.7 else 0.0
    if ta > 0:
        k_ = _k(line, "hand")
        fs = min(_fit(line, k_, g["text_w"], S * 0.12), int(S * 0.1))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 244, 190), kind=k_, stroke=max(2, fs // 10),
              stroke_fill=(70, 60, 20), alpha=int(255 * ta))
    return _np(im)


SCENES.update({
    "溫暖壁爐": (5, "最溫暖的地方|圍著爐火聊天|家的味道|{year} 平安喜樂",
             "冬夜客廳的磚砌壁爐：爐火一閃一閃、掛著聖誕襪和燈串，壁爐上的金色相框換照片（火光一亮就換），"
             "一句話（冬天、聖誕、家人、團圓；字：一張一句）"),
    "堆雪人": (5, "下雪囉|一起堆雪人|冬天的笑容|{year} 雪白的回憶",
            "下雪的傍晚：戴帽子圍圍巾的雪人，肚子是一張圓形照片，雪球「啪」一下打過來就換下一張，"
            "一句話（冬天、孩子、聖誕、旅行；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 溫暖壁爐
def _frp_geo(W, H):
    land = W >= H
    S = min(W, H)
    if land:
        cx = W * 0.36
        fw = H * 0.86                     # 壁爐寬
        mantel = H * 0.5                  # 壁爐檯面
        fb = H * 0.94                     # 地板線
        ph = H * 0.36
        pw = ph * 1.3
        pc = (cx, mantel - ph / 2 - S * 0.04)
        x0 = cx + fw / 2 + S * 0.04
        text, text_w = ((x0 + W) / 2, H * 0.46), W - x0 - S * 0.08
    else:
        cx = W * 0.5
        fw = W * 0.9
        mantel = H * 0.46
        fb = H * 0.8
        pw = W * 0.74
        ph = pw * 0.78
        pc = (cx, mantel - ph / 2 - S * 0.06)
        text, text_w = (W / 2, (fb + H) / 2), W * 0.86
    return dict(land=land, S=S, cx=cx, fw=fw, mantel=mantel, fb=fb, pw=pw, ph=ph, pc=pc, text=text, text_w=text_w)


@lru_cache(maxsize=4)
def _frp_room(W, H):
    """客廳：暖色條紋壁紙、木地板、磚砌壁爐（中間黑洞）、木頭檯面、聖誕襪、綠色花圈（燈泡另外畫）。不透明 RGBA。"""
    g = _frp_geo(W, H)
    S, cx, fw, mt, fb = g["S"], g["cx"], g["fw"], g["mantel"], g["fb"]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    stripe = (np.sin(xx / max(4.0, S * 0.035) * np.pi) > 0.4).astype(np.float32)[..., None]
    wall = np.array((120, 46, 42), np.float32) * (1 - 0.08 * stripe)
    floor = np.array((96, 62, 38), np.float32) * (1 + 0.1 * np.sin(xx * 0.05 + yy * 0.01))[..., None]
    img = np.where((yy < fb)[..., None], wall, floor)
    v = 1 - 0.45 * (((xx / W - 0.5) ** 2) * 2 + ((yy / H - 0.5) ** 2) * 2)
    im = Image.fromarray(np.clip(img * np.clip(v, 0.3, 1)[..., None], 0, 255).astype(np.uint8)).convert("RGBA")
    d = _dr(im)
    x0, x1 = cx - fw / 2, cx + fw / 2
    top = mt + S * 0.03
    d.rectangle([x0, top, x1, fb], fill=(150, 70, 52, 255))
    bh, bw = max(4.0, S * 0.03), max(8.0, S * 0.07)
    r = 0
    y = top
    while y < fb:
        off = (bw / 2) if r % 2 else 0
        xb = x0 - off
        while xb < x1:
            c = 140 + (int(xb * 7 + y * 3) % 30)
            rx0, rx1, ry1 = max(x0, xb + 1), min(x1, xb + bw - 1), min(fb, y + bh - 1)
            if rx1 > rx0 and ry1 > y + 1:
                d.rectangle([rx0, y + 1, rx1, ry1], fill=(c + 20, c // 2, c // 3, 255))
            xb += bw
        y += bh
        r += 1
    ow, oh = fw * 0.56, (fb - top) * 0.66
    ox0, oy0 = cx - ow / 2, fb - oh
    d.rounded_rectangle([ox0 - S * 0.015, oy0 - S * 0.015, ox0 + ow + S * 0.015, fb], radius=int(ow * 0.2), fill=(70, 40, 34, 255))
    d.rounded_rectangle([ox0, oy0, ox0 + ow, fb], radius=int(ow * 0.18), fill=(22, 12, 10, 255))
    d.rectangle([ox0, fb - S * 0.035, ox0 + ow, fb], fill=(30, 18, 14, 255))
    # 木頭
    for k in range(3):
        lx = cx + (k - 1) * ow * 0.26
        d.rounded_rectangle([lx - ow * 0.18, fb - S * 0.06, lx + ow * 0.18, fb - S * 0.025], radius=int(S * 0.02), fill=(96, 60, 34, 255))
    # 檯面
    d.rounded_rectangle([x0 - S * 0.03, mt, x1 + S * 0.03, top + S * 0.01], radius=int(S * 0.01), fill=(84, 52, 30, 255))
    d.line([(x0 - S * 0.03, mt + S * 0.006), (x1 + S * 0.03, mt + S * 0.006)], fill=(140, 96, 60, 255), width=max(1, int(S * 0.006)))
    # 花圈（檯面下緣一條綠色葉子）
    rnd = random.Random(W + H * 13)
    for k in range(int(fw / max(2.0, S * 0.012))):
        gx = x0 + k * S * 0.012
        gy = top + S * 0.012 + math.sin(k * 0.35) * S * 0.012
        rr = S * rnd.uniform(0.014, 0.022)
        d.ellipse([gx - rr, gy - rr, gx + rr, gy + rr], fill=rnd.choice([(30, 96, 46, 255), (40, 120, 56, 255), (24, 80, 40, 255)]))
    # 聖誕襪
    for k, col in enumerate(((200, 36, 40), (30, 120, 60), (200, 36, 40))):
        sx = cx + (k - 1) * fw * 0.3
        sy = top + S * 0.03
        sw, sh = S * 0.06, S * 0.13
        d.line([(sx, top), (sx, sy)], fill=(230, 210, 160, 255), width=max(1, int(S * 0.004)))
        d.polygon([(sx - sw / 2, sy), (sx + sw / 2, sy), (sx + sw / 2, sy + sh * 0.75), (sx + sw * 1.2, sy + sh * 0.82),
                   (sx + sw * 1.2, sy + sh), (sx - sw / 2, sy + sh)], fill=col + (255,))
        d.ellipse([sx + sw * 0.5, sy + sh * 0.75, sx + sw * 1.4, sy + sh * 1.02], fill=col + (255,))
        d.rounded_rectangle([sx - sw * 0.62, sy - sh * 0.06, sx + sw * 0.62, sy + sh * 0.2], radius=int(sw * 0.15), fill=(250, 248, 240, 255))
    return im


def _frp_fire(im, g, t):
    """爐火：幾層橘黃色火舌（sin 擺動）＋火光。"""
    S, cx, fb = g["S"], g["cx"], g["fb"]
    ow = g["fw"] * 0.56
    base = fb - S * 0.05
    d = _dr(im)
    for layer, (col, hk, wk) in enumerate((((220, 70, 20, 230), 1.0, 1.0), ((255, 150, 40, 235), 0.72, 0.7), ((255, 230, 120, 240), 0.42, 0.4))):
        for k in range(5):
            fx = cx + (k - 2) * ow * 0.15 * wk + math.sin(t * 3 + k) * S * 0.006
            fh = S * (0.16 + 0.05 * math.sin(t * 5.3 + k * 1.7) + 0.03 * math.sin(t * 9.1 + k)) * hk
            fw_ = ow * 0.11 * (1 + 0.3 * wk)
            tip = (fx + math.sin(t * 4 + k * 2) * S * 0.02, base - fh)
            d.polygon([(fx - fw_, base), tip, (fx + fw_, base)], fill=col)
            d.ellipse([fx - fw_, base - fh * 0.35, fx + fw_, base + fw_ * 0.3], fill=col)


@_sc("溫暖壁爐")
def _fireplace(x: Ctx):
    """爐火一直燒；壁爐上的金框照片：火光一亮（暖白閃一下）就換下一張，慢慢推近；燈串一閃一閃；一句話。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["溫暖壁爐"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _frp_geo(W, H)
    S = g["S"]
    im = _frp_room(W, H).copy()
    t = x.lt
    flick = 0.75 + 0.15 * math.sin(t * 7.3) + 0.1 * math.sin(t * 13.1)
    glow = _gsp(int(g["fw"] * 0.55), (255, 150, 60))
    glow = Image.fromarray((np.asarray(glow, np.float32) * [1, 1, 1, 0.55 * flick]).astype(np.uint8), "RGBA")
    _frp_fire(im, g, t)
    _ac(im, glow, int(g["cx"] - glow.width / 2), int(g["fb"] - S * 0.1 - glow.height / 2))
    # 相框
    pw, ph = max(40, int(g["pw"])), max(32, int(g["ph"]))
    fr, (px0, py0, pww, phh) = _gold_frame(pw, ph)
    zoom = 1.0 + 0.06 * q
    a = x.img(i, int(pww * zoom), int(phh * zoom))
    oy, ox = (a.shape[0] - phh) // 2, (a.shape[1] - pww) // 2
    a = a[oy:oy + phh, ox:ox + pww]
    a = (a.astype(np.float32) * np.array((1.0, 0.95, 0.86), np.float32) * (0.92 + 0.08 * flick)).clip(0, 255).astype(np.uint8)
    frame = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    frame.paste(Image.fromarray(a).convert("RGBA"), (px0, py0))
    frame.alpha_composite(fr)
    cxp, cyp = g["pc"]
    sh = Image.new("RGBA", frame.size, (20, 6, 4, 0))
    sh.putalpha(Image.fromarray((np.asarray(frame.getchannel("A"), np.float32) * 0.45).astype(np.uint8)))
    _ac(im, sh, int(cxp - pw / 2 + S * 0.012), int(cyp - ph / 2 + S * 0.016))
    _ac(im, frame, int(cxp - pw / 2), int(cyp - ph / 2))
    # 換照片時火光一亮
    fl = max(0.0, 1 - lt / 0.35) if i > 0 else 0.0
    if fl > 0:
        ov = Image.new("RGBA", (W, H), (255, 220, 170, int(70 * fl)))
        im.alpha_composite(ov)
    # 燈串（檯面下緣）
    d = _dr(im)
    x0 = g["cx"] - g["fw"] / 2
    top = g["mantel"] + S * 0.03
    for k in range(14):
        bx = x0 + (k + 0.5) / 14 * g["fw"]
        by = top + S * 0.02 + math.sin(k * 0.35 * 1.4) * S * 0.01
        on = 0.5 + 0.5 * math.sin(t * 3 + k * 1.3)
        col = ((255, 80, 80), (255, 210, 80), (120, 200, 255), (140, 255, 140))[k % 4]
        _ac(im, _gsp(int(S * 0.025), col), int(bx - S * 0.025), int(by - S * 0.025)) if on > 0.5 else None
        d = _dr(im)
        r = S * 0.008
        d.ellipse([bx - r, by - r, bx + r, by + r], fill=tuple(int(c * (0.5 + 0.5 * on)) for c in col) + (255,))
    line = ps[i % len(ps)]
    ta = _out((lt - 0.3) / 0.45) if lt > 0.3 else 0.0
    if ta > 0:
        k_ = _k(line, "serif")
        fs = min(_fit(line, k_, g["text_w"], S * 0.12), int(S * 0.1))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 238, 200), kind=k_, stroke=max(2, fs // 10),
              stroke_fill=(110, 30, 20), alpha=int(255 * ta))
    return _np(im)


# -------- 堆雪人
def _snm_geo(W, H):
    land = W >= H
    S = min(W, H)
    if land:
        cx = W * 0.34
        Rb = H * 0.25
        base = H * 0.95
        text, text_w = ((cx + Rb * 1.5 + W) / 2, H * 0.44), W - cx - Rb * 1.5 - S * 0.08
    else:
        cx = W * 0.5
        Rb = min(W * 0.36, H * 0.19)
        base = H * 0.8
        text, text_w = (W / 2, (base + H) / 2 + S * 0.02), W * 0.86
    Rh = Rb * 0.56
    bc = (cx, base - Rb)
    hc = (cx, base - 2 * Rb - Rh * 0.85)
    return dict(land=land, S=S, cx=cx, Rb=Rb, Rh=Rh, base=base, bc=bc, hc=hc, text=text, text_w=text_w)


@lru_cache(maxsize=4)
def _snm_bg(W, H):
    """下雪的傍晚：藍紫色天空、遠山與雪松剪影、雪地、雪人的頭（帽子、圍巾、眼睛、紅蘿蔔鼻子、樹枝手）。不透明 RGBA。"""
    g = _snm_geo(W, H)
    S = g["S"]
    im = Image.fromarray(_night_bg(W, H, (64, 84, 140), (170, 150, 190))).convert("RGBA")
    d = _dr(im)
    rnd = random.Random(W * 17 + H)
    hor = g["base"] - g["Rb"] * 0.45
    for k in range(9):
        px = W * k / 8
        d.polygon([(px - S * 0.3, hor), (px, hor - S * rnd.uniform(0.12, 0.25)), (px + S * 0.3, hor)], fill=(110, 120, 170, 255))
    x = -S * 0.05
    while x < W + S * 0.05:
        h = S * rnd.uniform(0.1, 0.2)
        d.polygon([(x - h * 0.3, hor + 2), (x, hor - h), (x + h * 0.3, hor + 2)], fill=(52, 70, 96, 255))
        d.polygon([(x - h * 0.2, hor - h * 0.45), (x, hor - h * 1.02), (x + h * 0.2, hor - h * 0.45)], fill=(230, 236, 248, 255))
        x += h * rnd.uniform(0.35, 0.8)
    yy = np.linspace(0, 1, H - int(hor), dtype=np.float32)[:, None, None]
    snow = (np.array((230, 236, 250), np.float32) - np.array((30, 26, 10), np.float32) * yy).astype(np.uint8)
    im.paste(Image.fromarray(np.broadcast_to(snow, (H - int(hor), W, 3)).copy()).convert("RGBA"), (0, int(hor)))
    d = _dr(im)
    cx, Rb, Rh = g["cx"], g["Rb"], g["Rh"]
    bx, by = g["bc"]
    hx, hy = g["hc"]
    d.ellipse([cx - Rb * 1.3, g["base"] - Rb * 0.12, cx + Rb * 1.3, g["base"] + Rb * 0.12], fill=(170, 180, 215, 255))
    lw = max(2, int(S * 0.012))
    for sgn in (-1, 1):                               # 樹枝手
        sx, sy = bx + sgn * Rb * 0.85, by - Rb * 0.45
        reach = max(1.1, min(1.6, (min(cx, W - cx) - S * 0.03) / max(1.0, Rb)))
        ex, ey = bx + sgn * Rb * reach, by - Rb * (0.45 + 0.6 * reach / 1.6)
        d.line([(sx, sy), (ex, ey)], fill=(90, 60, 36, 255), width=lw)
        d.line([(sx + (ex - sx) * 0.7, sy + (ey - sy) * 0.7), (ex + sgn * Rb * 0.05, ey + Rb * 0.15)], fill=(90, 60, 36, 255), width=max(1, lw - 1))
    d.ellipse([cx - Rb, by - Rb, cx + Rb, by + Rb], fill=(246, 248, 255, 255))
    d.ellipse([cx - Rb * 0.95, by - Rb * 0.1, cx + Rb * 0.9, by + Rb], fill=(222, 228, 246, 255))
    d.ellipse([cx - Rb * 0.95, by - Rb * 0.98, cx + Rb * 0.95, by + Rb * 0.6], fill=(246, 248, 255, 255))
    d.ellipse([hx - Rh, hy - Rh, hx + Rh, hy + Rh], fill=(248, 250, 255, 255))
    d.ellipse([hx - Rh * 0.9, hy + Rh * 0.1, hx + Rh * 0.95, hy + Rh], fill=(226, 232, 248, 255))
    d.ellipse([hx - Rh * 0.95, hy - Rh * 0.98, hx + Rh * 0.95, hy + Rh * 0.6], fill=(248, 250, 255, 255))
    er = Rh * 0.09
    for sgn in (-1, 1):
        d.ellipse([hx + sgn * Rh * 0.35 - er, hy - Rh * 0.2 - er, hx + sgn * Rh * 0.35 + er, hy - Rh * 0.2 + er], fill=(30, 30, 40, 255))
    d.polygon([(hx, hy - Rh * 0.02), (hx + Rh * 0.75, hy + Rh * 0.12), (hx, hy + Rh * 0.16)], fill=(240, 120, 30, 255))
    for k in range(5):
        a = math.pi * (0.25 + 0.5 * k / 4)
        mx, my = hx + math.cos(a) * Rh * 0.48, hy + math.sin(a) * Rh * 0.42 + Rh * 0.08
        d.ellipse([mx - er * 0.6, my - er * 0.6, mx + er * 0.6, my + er * 0.6], fill=(40, 40, 50, 255))
    # 帽子
    d.rounded_rectangle([hx - Rh * 0.95, hy - Rh * 0.92, hx + Rh * 0.95, hy - Rh * 0.74], radius=int(Rh * 0.06), fill=(36, 30, 40, 255))
    d.rectangle([hx - Rh * 0.6, hy - Rh * 1.7, hx + Rh * 0.6, hy - Rh * 0.8], fill=(40, 34, 46, 255))
    d.rectangle([hx - Rh * 0.6, hy - Rh * 1.05, hx + Rh * 0.6, hy - Rh * 0.88], fill=(200, 40, 50, 255))
    # 圍巾
    sy = hy + Rh * 0.92
    d.rounded_rectangle([hx - Rh * 0.95, sy - Rh * 0.16, hx + Rh * 0.95, sy + Rh * 0.16], radius=int(Rh * 0.12), fill=(210, 40, 50, 255))
    d.rounded_rectangle([hx + Rh * 0.35, sy, hx + Rh * 0.68, sy + Rh * 0.95], radius=int(Rh * 0.1), fill=(190, 32, 44, 255))
    for k in range(4):
        sxk = hx - Rh * 0.8 + k * Rh * 0.5
        d.line([(sxk, sy - Rh * 0.14), (sxk, sy + Rh * 0.14)], fill=(250, 240, 240, 255), width=max(1, int(Rh * 0.06)))
    return im


@_sc("堆雪人")
def _snowman(x: Ctx):
    """雪人肚子上的圓形照片；雪球從畫面外飛過來打中肚子「啪」一下 → 雪花炸開、照片換下一張（圓形放大出現）；下雪；一句話。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["堆雪人"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _snm_geo(W, H)
    S, Rb = g["S"], g["Rb"]
    bx, by = g["bc"]
    im = _snm_bg(W, H).copy()
    t_hit = 0.45
    pr = int(Rb * 0.8)
    pop = _back(lt / 0.5) if i > 0 else _out(lt / 0.6)
    rr = max(2, int(pr * min(1.0, max(0.05, pop))))
    if i > 0 and lt < 0.5:                            # 上一張還在下面
        prv = Image.fromarray(x.img(i - 1, 2 * pr, 2 * pr)).convert("RGBA")
        mk = Image.new("L", (4 * pr, 4 * pr), 0)
        ImageDraw.Draw(mk).ellipse([0, 0, 4 * pr - 1, 4 * pr - 1], fill=255)
        prv.putalpha(mk.resize((2 * pr, 2 * pr), Image.LANCZOS))
        _ac(im, prv, int(bx - pr), int(by - pr))
    pic = Image.fromarray(x.img(i, 2 * rr, 2 * rr)).convert("RGBA")
    mk = Image.new("L", (4 * rr, 4 * rr), 0)
    ImageDraw.Draw(mk).ellipse([0, 0, 4 * rr - 1, 4 * rr - 1], fill=255)
    pic.putalpha(mk.resize((2 * rr, 2 * rr), Image.LANCZOS))
    _ac(im, pic, int(bx - rr), int(by - rr))
    d = _dr(im)
    d.ellipse([bx - pr - S * 0.008, by - pr - S * 0.008, bx + pr + S * 0.008, by + pr + S * 0.008], outline=(255, 255, 255, 255),
              width=max(2, int(S * 0.012)))
    # 下一張的雪球飛過來
    if i < n - 1:
        tf = 0.5
        st = seg - tf
        if lt > st:
            p = (lt - st) / tf
            sx0, sy0 = (W + S * 0.1, by - S * 0.4) if g["land"] else (W + S * 0.1, by - S * 0.5)
            fx = sx0 + (bx - sx0) * p
            fy = sy0 + (by - sy0) * p - math.sin(math.pi * p) * S * 0.2
            r = S * 0.04
            d.ellipse([fx - r, fy - r, fx + r, fy + r], fill=(250, 252, 255, 255), outline=(200, 210, 235, 255), width=max(1, int(S * 0.004)))
    # 打中時雪花炸開
    if i > 0 and lt < t_hit + 0.3:
        p = lt / (t_hit + 0.3)
        rnd = random.Random(i * 7 + x.seed)
        for k in range(30):
            a = rnd.uniform(0, 2 * math.pi)
            dist = S * rnd.uniform(0.05, 0.25) * _out(p)
            r = S * rnd.uniform(0.006, 0.016) * (1 - p * 0.5)
            ex, ey = bx + math.cos(a) * dist, by + math.sin(a) * dist + p * p * S * 0.1
            d.ellipse([ex - r, ey - r, ex + r, ey + r], fill=(255, 255, 255, int(255 * (1 - p))))
    _snowfall(d, W, H, x.lt, 5 + x.seed, n=60)
    line = ps[i % len(ps)]
    ta = _out((lt - 0.4) / 0.45) if lt > 0.4 else 0.0
    if i < n - 1:
        ta *= max(0.0, min(1.0, (seg - 0.5 - lt) / 0.25 + 1))
    if ta > 0:
        k_ = _k(line, "round")
        fs = min(_fit(line, k_, g["text_w"], S * 0.12), int(S * 0.1))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 255, 255), kind=k_, stroke=max(2, fs // 9),
              stroke_fill=(60, 80, 160), alpha=int(255 * ta))
    return _np(im)


SCENES.update({
    "聖誕樹吊飾": (5, "掛上聖誕樹|最亮的那一顆|一起過聖誕|{year} Merry Christmas",
              "聖誕夜的窗前：大大的圓形吊飾照片從上面垂下來輕輕晃，看完縮小飛到聖誕樹上掛好，"
              "樹上越掛越多、燈串一閃一閃、星星發光，一句話（聖誕、冬天、家人、孩子；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 聖誕樹吊飾
_XTR_SLOTS = [(0.34, -0.28), (0.44, 0.36), (0.58, -0.5), (0.66, 0.16), (0.8, -0.18), (0.84, 0.56)]
_XTR_COLS = [(214, 40, 52), (232, 186, 60), (60, 120, 210), (190, 60, 170), (40, 160, 110), (240, 120, 40)]


def _xtr_geo(W, H):
    land = W >= H
    S = min(W, H)
    if land:
        tcx, ttop, tbot = W * 0.26, H * 0.12, H * 0.88
        half = min(W * 0.21, (tbot - ttop) * 0.42)
        tr_ = tcx + half + S * 0.03
        R = min(H * 0.29, (W - tr_) * 0.4)
        bc = ((tr_ + W) / 2, H * 0.44)
        text, text_w = (bc[0], H * 0.89), (W - tr_) * 0.92
    else:
        tcx, ttop, tbot = W * 0.5, H * 0.6, H * 0.94
        half = min(W * 0.38, (tbot - ttop) * 0.45)
        bc, R = (W * 0.5, H * 0.29), min(W * 0.34, H * 0.18)
        text, text_w = (W * 0.5, (bc[1] + R + ttop - S * 0.08) / 2 + S * 0.02), W * 0.86
    rs = max(3.0, half * 0.15)
    slots = []
    for v, u in _XTR_SLOTS:
        y = ttop + (tbot - ttop) * (0.12 + 0.8 * v)
        hw = half * (0.12 + 0.8 * v)
        slots.append((tcx + u * hw, y))
    return dict(land=land, S=S, tcx=tcx, ttop=ttop, tbot=tbot, half=half, bc=bc, R=R, rs=rs, slots=slots,
                text=text, text_w=text_w)


@lru_cache(maxsize=4)
def _xtr_bg(W, H):
    """聖誕夜：深藍窗外下雪的夜空、暖色木地板、三層聖誕樹（深淺綠）、樹幹、禮物盒。回傳 (不透明 RGBA, 燈串點)。"""
    g = _xtr_geo(W, H)
    S = g["S"]
    im = Image.fromarray(_night_bg(W, H, (20, 30, 66), (60, 54, 96))).convert("RGBA")
    d = _dr(im)
    rnd = random.Random(W * 31 + H)
    for k in range(60):                                  # 窗外星點
        sx, sy, r = rnd.uniform(0, W), rnd.uniform(0, H * 0.7), S * rnd.uniform(0.001, 0.003)
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 250, 230, rnd.randint(90, 200)))
    fl = g["tbot"] - S * 0.02
    yy = np.linspace(0, 1, max(1, H - int(fl)), dtype=np.float32)[:, None, None]
    wood = (np.array((120, 76, 48), np.float32) - np.array((50, 32, 20), np.float32) * yy).astype(np.uint8)
    im.paste(Image.fromarray(np.broadcast_to(wood, (H - int(fl), W, 3)).copy()).convert("RGBA"), (0, int(fl)))
    d = _dr(im)
    for k in range(1, 6):
        yk = fl + (H - fl) * (k / 6) ** 1.3
        d.line([(0, yk), (W, yk)], fill=(80, 50, 30, 120), width=max(1, int(S * 0.002)))
    tcx, ttop, tbot, half = g["tcx"], g["ttop"], g["tbot"], g["half"]
    hgt = tbot - ttop
    tw = half * 0.16
    d.rectangle([tcx - tw, tbot - hgt * 0.1, tcx + tw, tbot + S * 0.005], fill=(96, 60, 34, 255))
    tiers = [(0.0, 0.42, 0.55), (0.22, 0.7, 0.8), (0.45, 0.92, 1.0)]
    for a, b, wd in tiers:
        y0, y1 = ttop + hgt * a, ttop + hgt * b
        hw = half * wd
        d.polygon([(tcx, y0), (tcx - hw, y1), (tcx + hw, y1)], fill=(24, 92, 56, 255))
        d.polygon([(tcx, y0), (tcx - hw * 0.25, y1 - hgt * 0.02), (tcx + hw * 0.55, y1 - hgt * 0.02)], fill=(34, 116, 70, 255))
        for k in range(9):                               # 下緣鋸齒葉
            ux = tcx - hw + hw * 2 * (k + 0.5) / 9
            d.polygon([(ux - hw / 9, y1 - hgt * 0.01), (ux, y1 + hgt * 0.025), (ux + hw / 9, y1 - hgt * 0.01)], fill=(22, 84, 50, 255))
    # 禮物盒
    gifts = [(-1.25, 0.34, (200, 40, 50), (250, 220, 120)), (1.15, 0.28, (60, 110, 200), (250, 250, 255)),
             (0.55, 0.22, (240, 200, 70), (200, 40, 50))]
    for u, sz, col, rib in gifts:
        gw = half * sz
        gx = tcx + u * half * 0.75
        if gx - gw / 2 < 2 or gx + gw / 2 > W - 2:
            continue
        gy1 = tbot + S * 0.01
        d.rectangle([gx - gw / 2, gy1 - gw * 0.8, gx + gw / 2, gy1], fill=col + (255,))
        d.rectangle([gx - gw * 0.07, gy1 - gw * 0.8, gx + gw * 0.07, gy1], fill=rib + (255,))
        d.rectangle([gx - gw / 2, gy1 - gw * 0.5, gx + gw / 2, gy1 - gw * 0.38], fill=rib + (255,))
        d.ellipse([gx - gw * 0.22, gy1 - gw * 0.95, gx, gy1 - gw * 0.78], outline=rib + (255,), width=max(2, int(gw * 0.05)))
        d.ellipse([gx, gy1 - gw * 0.95, gx + gw * 0.22, gy1 - gw * 0.78], outline=rib + (255,), width=max(2, int(gw * 0.05)))
    # 燈串：三條斜斜的弧線上的點
    lights = []
    for k, (a, b) in enumerate(((0.2, 0.36), (0.42, 0.62), (0.66, 0.86))):
        for j in range(12):
            f = j / 11
            v = a + (b - a) * f
            hw = half * (0.1 + 0.85 * v)
            u = -0.9 + 1.8 * f
            lights.append((tcx + u * hw, ttop + hgt * v + math.sin(f * math.pi) * hgt * 0.03, k * 12 + j))
    return im, tuple(lights)


def _xtr_ball(pic, r, col, S):
    """圓形照片吊飾（RGBA）：外圈金色、上面金色蓋子＋掛環、左上反光。pic 是 2r×2r 的 RGB。"""
    r = max(3, int(r))
    pad = max(2, int(r * 0.32))
    sz = 2 * r + 2 * pad
    im = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    cx = cy = sz // 2
    d = ImageDraw.Draw(im, "RGBA")
    rim = max(2, int(r * 0.07))
    d.ellipse([cx - r - rim, cy - r - rim, cx + r + rim, cy + r + rim], fill=col + (255,))
    p = Image.fromarray(pic).convert("RGBA")
    mk = Image.new("L", (4 * r, 4 * r), 0)
    ImageDraw.Draw(mk).ellipse([0, 0, 4 * r - 1, 4 * r - 1], fill=255)
    p.putalpha(mk.resize((2 * r, 2 * r), Image.LANCZOS))
    im.alpha_composite(p, (cx - r, cy - r))
    gl = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    ImageDraw.Draw(gl).ellipse([cx - r * 0.7, cy - r * 0.82, cx - r * 0.05, cy - r * 0.38], fill=(255, 255, 255, 70))
    im.alpha_composite(gl)
    cw, ch = r * 0.36, r * 0.2
    d = ImageDraw.Draw(im, "RGBA")
    d.rectangle([cx - cw / 2, cy - r - rim - ch, cx + cw / 2, cy - r - rim + 2], fill=(226, 180, 70, 255),
                outline=(150, 110, 30, 255), width=max(1, int(r * 0.02)))
    hr = r * 0.09
    d.ellipse([cx - hr, cy - r - rim - ch - hr * 1.8, cx + hr, cy - r - rim - ch + hr * 0.2], outline=(200, 160, 60, 255),
              width=max(1, int(r * 0.03)))
    return im


@_sc("聖誕樹吊飾")
def _xtr_scene(x: Ctx):
    """每張照片是一顆大吊飾：從上面垂下來彈一下 → 輕輕晃 → 縮小飛到聖誕樹上的位置掛好；掛過的一直在樹上。燈串閃、星星發光、下雪、一句話。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["聖誕樹吊飾"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _xtr_geo(W, H)
    S, R, rs = g["S"], g["R"], g["rs"]
    bg, lights = _xtr_bg(W, H)
    im = bg.copy()
    d = _dr(im)
    for lx, ly, k in lights:                              # 燈串一閃一閃
        on = 0.55 + 0.45 * math.sin(x.lt * 3.2 + k * 1.7)
        col = _XTR_COLS[k % len(_XTR_COLS)]
        r = S * 0.007
        d.ellipse([lx - r * 2.2, ly - r * 2.2, lx + r * 2.2, ly + r * 2.2], fill=col + (int(70 * on),))
        d.ellipse([lx - r, ly - r, lx + r, ly + r], fill=tuple(min(255, c + 60) for c in col) + (int(150 + 105 * on),))
    # 樹頂星星
    sx, sy = g["tcx"], g["ttop"]
    sr = g["half"] * 0.16
    gl = _glow_sprite(sr * (2.4 + 0.3 * math.sin(x.lt * 2)), (255, 226, 120))
    _ac(im, gl, int(sx - gl.width / 2), int(sy - gl.height / 2))
    d = _dr(im)
    d.polygon([(sx + math.cos(-math.pi / 2 + k * math.pi / 5) * (sr if k % 2 == 0 else sr * 0.45),
                sy + math.sin(-math.pi / 2 + k * math.pi / 5) * (sr if k % 2 == 0 else sr * 0.45)) for k in range(10)],
              fill=(255, 214, 80, 255), outline=(200, 150, 30, 255))
    # 已經掛上去的
    for j in range(i):
        px, py = g["slots"][j % len(g["slots"])]
        b = _xtr_ball(x.img(j, 2 * int(rs), 2 * int(rs)), rs, _XTR_COLS[j % len(_XTR_COLS)], S)
        sw = math.sin(x.lt * 2.2 + j) * rs * 0.06
        _ac(im, b, int(px - b.width / 2 + sw), int(py - b.height / 2))
    # 現在這張：垂下來 → 晃 → 飛到樹上（最後一張不飛）
    fly = min(0.8, seg * 0.25) if i < n - 1 else 0.0
    drop = min(0.7, seg * 0.25)
    bx, by = g["bc"]
    cx, cy, rr = bx, by, R
    a_rib = 1.0
    if lt < drop:
        p = _back(lt / drop, 1.3)
        cy = -R * 1.4 + (by + R * 1.4) * p
    elif fly and lt > seg - fly:
        p = (lt - (seg - fly)) / fly
        e = p * p * (3 - 2 * p)
        tx, ty = g["slots"][i % len(g["slots"])]
        cx = bx + (tx - bx) * e
        cy = by + (ty - by) * e - math.sin(math.pi * e) * S * 0.12
        rr = R + (rs - R) * e
        a_rib = max(0.0, 1 - p * 2.5)
    sw = math.sin((lt - drop) * 2.4) * S * 0.012 if lt > drop else 0.0
    cx += sw * a_rib
    if a_rib > 0:
        d = _dr(im)
        d.line([(bx, 0), (cx, cy - rr * 1.3)], fill=(214, 40, 52, int(255 * a_rib)), width=max(2, int(S * 0.008)))
    ir = max(3, int(rr))
    big = _xtr_ball(x.img(i, 2 * ir, 2 * ir), ir, _XTR_COLS[i % len(_XTR_COLS)], S)
    _ac(im, big, int(cx - big.width / 2), int(cy - big.height / 2))
    d = _dr(im)
    _snowfall(d, W, H, x.lt, 11 + x.seed, n=40, scale=0.8)
    line = ps[i % len(ps)]
    ta = _out((lt - drop * 0.8) / 0.45) if lt > drop * 0.8 else 0.0
    if fly:
        ta *= max(0.0, min(1.0, (seg - fly - lt) / 0.25 + 1))
    if ta > 0:
        k_ = _k(line, "round")
        fs = min(_fit(line, k_, g["text_w"], S * 0.11), int(S * 0.09))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 244, 200), kind=k_, stroke=max(2, fs // 9),
              stroke_fill=(140, 24, 34), alpha=int(255 * ta))
    return _np(im)


SCENES.update({
    "薑餅屋": (5, "甜甜的家|窗裡的笑容|一起過冬天|{year} 甜蜜聖誕",
            "下雪的夜晚：糖霜屋頂的薑餅屋，窗簾拉開窗裡是照片，屋頂軟糖燈一閃一閃、煙囪冒煙，"
            "看完窗簾拉上換下一張，一句話（聖誕、冬天、家人、孩子；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 薑餅屋
_GBH_GUM = [(232, 52, 64), (250, 200, 60), (70, 190, 110), (80, 150, 240), (240, 120, 200)]


def _gbh_geo(W, H):
    land = W >= H * 1.15
    S = min(W, H)
    if land:
        bw = min(W * 0.56, H * 1.05)
        cx = W * 0.07 + bw / 2 if W * 0.07 + bw < W * 0.66 else W * 0.36
        ground = H * 0.92
        by0 = H * 0.36
        peak = H * 0.05
        text, text_w = ((cx + bw / 2 + W) / 2 + S * 0.01, H * 0.48), (W - (cx + bw / 2)) * 0.86
        text_h = S * 0.13
    else:
        bw = W * 0.86
        cx = W * 0.5
        ground = H * 0.94
        by0 = H * (0.44 if H > W * 1.4 else 0.4)
        peak = by0 - min(bw * 0.4, H * 0.2)
        text, text_w = (W * 0.5, peak * 0.45 + S * 0.02), W * 0.88
        text_h = min(S * 0.16, max(S * 0.06, peak * 0.4))
    bh = ground - by0
    ww, wh = bw * 0.7, bh * 0.66
    wx0, wy0 = cx - ww / 2, by0 + bh * 0.12
    return dict(land=land, S=S, cx=cx, bw=bw, ground=ground, by0=by0, bh=bh, peak=peak,
                win=(int(wx0), int(wy0), int(ww), int(wh)), text=text, text_w=text_w, text_h=text_h)


def _gbh_icing(d, pts, w, S):
    """糖霜：白色粗線＋圓角（一串點連起來）。"""
    d.line(pts, fill=(255, 255, 255, 255), width=max(2, int(w)), joint="curve")
    r = w / 2
    for px, py in (pts[0], pts[-1]):
        d.ellipse([px - r, py - r, px + r, py + r], fill=(255, 255, 255, 255))


def _gbh_peppermint(d, cx, cy, r):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, 255))
    for k in range(6):
        a0 = k * 60
        d.pieslice([cx - r, cy - r, cx + r, cy + r], a0, a0 + 30, fill=(220, 40, 50, 255))
    d.ellipse([cx - r * 0.22, cy - r * 0.22, cx + r * 0.22, cy + r * 0.22], fill=(255, 255, 255, 255))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(200, 200, 210, 255), width=max(1, int(r * 0.08)))


def _gbh_cane(d, x, y0, y1, w, flip):
    """拐杖糖：直的一段＋上面彎鉤，紅白斜條紋（用一段一段的粗線畫）。"""
    hook = w * 2.2
    pts = [(x, y1 - t * (y1 - y0)) for t in np.linspace(0, 1, 24)]
    for k in range(1, 15):
        a = math.pi * k / 14
        pts.append((x + (hook / 2) * (1 - math.cos(a)) * (1 if not flip else -1), y0 - math.sin(a) * hook / 2))
    for k in range(len(pts) - 1):
        col = (255, 255, 255, 255) if (k // 2) % 2 == 0 else (214, 36, 48, 255)
        d.line([pts[k], pts[k + 1]], fill=col, width=max(2, int(w)))
    r = w / 2
    for px, py in (pts[0], pts[-1]):
        d.ellipse([px - r, py - r, px + r, py + r], fill=(255, 255, 255, 255))


@lru_cache(maxsize=4)
def _gbh_bg(W, H):
    """薑餅屋背景（不透明 RGBA）：下雪夜空、雪地、薑餅屋身＋糖霜屋頂、裝飾。回傳 (圖, 軟糖燈位置, 煙囪口)。窗戶位置留給照片。"""
    g = _gbh_geo(W, H)
    S, cx, bw, by0, ground, peak = g["S"], g["cx"], g["bw"], g["by0"], g["ground"], g["peak"]
    im = Image.fromarray(_night_bg(W, H, (18, 28, 70), (70, 80, 130))).convert("RGBA")
    d = _dr(im)
    rnd = random.Random(W * 17 + H * 3)
    for k in range(70):
        sx, sy, r = rnd.uniform(0, W), rnd.uniform(0, H * 0.6), S * rnd.uniform(0.001, 0.0032)
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 250, 230, rnd.randint(90, 210)))
    mr = S * 0.06                                        # 月亮
    mx, my = (W * 0.93, H * 0.12) if g["land"] else (W * 0.86, H * 0.06)
    gl = _glow_sprite(mr * 2.6, (255, 240, 200))
    _ac(im, gl, int(mx - gl.width / 2), int(my - gl.height / 2))
    d = _dr(im)
    d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=(255, 248, 220, 255))
    # 遠方雪丘
    for k, (hy, col) in enumerate(((ground - S * 0.1, (190, 205, 235)), (ground - S * 0.04, (220, 230, 248)))):
        pts = [(0, H)]
        for j in range(0, 41):
            u = j / 40
            pts.append((u * W, hy + math.sin(u * 7 + k * 2) * S * 0.03 + math.sin(u * 17 + k) * S * 0.01))
        pts.append((W, H))
        d.polygon(pts, fill=col + (255,))
    d.rectangle([0, ground, W, H], fill=(240, 246, 255, 255))
    # 屋身（薑餅色＋烤過的邊）
    x0, x1 = cx - bw / 2, cx + bw / 2
    d.rectangle([x0, by0, x1, ground], fill=(176, 104, 54, 255))
    d.rectangle([x0, by0, x0 + bw * 0.03, ground], fill=(150, 86, 42, 255))
    d.rectangle([x1 - bw * 0.03, by0, x1, ground], fill=(150, 86, 42, 255))
    for k in range(60):                                  # 餅乾上的小洞
        px, py = rnd.uniform(x0 + bw * 0.05, x1 - bw * 0.05), rnd.uniform(by0 + S * 0.02, ground - S * 0.02)
        r = S * 0.003
        d.ellipse([px - r, py - r, px + r, py + r], fill=(140, 78, 36, 255))
    iw = max(3, S * 0.014)
    # 下緣糖霜波浪
    pts = [(x0 + bw * t, by0 + S * 0.03 + math.sin(t * 40) * S * 0.008) for t in np.linspace(0, 1, 60)]
    _gbh_icing(d, pts, iw * 0.8, S)
    # 煙囪
    chx = cx + bw * 0.26
    chw = bw * 0.1
    roof_y_at = lambda xx: peak + (by0 - peak) * abs(xx - cx) / (bw / 2 + bw * 0.08)
    ch_top = peak + (by0 - peak) * 0.08
    d.rectangle([chx - chw / 2, ch_top, chx + chw / 2, roof_y_at(chx + chw / 2) + S * 0.02], fill=(170, 60, 50, 255))
    for j in range(5):                                   # 磚縫
        yy = ch_top + (roof_y_at(chx) - ch_top) * (j + 0.5) / 5
        d.line([(chx - chw / 2, yy), (chx + chw / 2, yy)], fill=(130, 40, 36, 255), width=max(1, int(S * 0.003)))
    d.rounded_rectangle([chx - chw * 0.62, ch_top - S * 0.025, chx + chw * 0.62, ch_top + S * 0.008], radius=S * 0.012,
                        fill=(255, 255, 255, 255))
    # 屋頂：兩片巧克力餅乾＋厚雪
    ov = bw * 0.08
    rl, rr, rb = x0 - ov, x1 + ov, by0 + S * 0.035
    d.polygon([(cx, peak), (rl, rb), (rr, rb)], fill=(110, 62, 34, 255))
    for j in range(1, 6):                                # 屋瓦（巧克力格線）
        f = j / 6
        yy = peak + (rb - peak) * f
        hw = (rr - rl) / 2 * f
        d.line([(cx - hw, yy), (cx + hw, yy)], fill=(86, 46, 24, 255), width=max(1, int(S * 0.004)))
    sn = S * 0.035
    d.polygon([(cx, peak - sn * 0.6), (rl - sn * 0.2, rb), (rl + sn * 0.9, rb), (cx, peak + sn * 0.9),
               (rr - sn * 0.9, rb), (rr + sn * 0.2, rb)], fill=(255, 255, 255, 255))
    # 屋簷糖霜滴下來
    drips = []
    for t in np.linspace(0.03, 0.97, 22):
        px = rl + (rr - rl) * t
        r = S * rnd.uniform(0.008, 0.014)
        dl = S * rnd.uniform(0.01, 0.04)
        d.rounded_rectangle([px - r, rb - r, px + r, rb + dl], radius=r, fill=(255, 255, 255, 255))
        drips.append(px)
    d.rectangle([rl, rb - S * 0.012, rr, rb + S * 0.006], fill=(255, 255, 255, 255))
    # 屋頂斜邊上的軟糖燈位置
    gums = []
    for j in range(1, 10):
        f = j / 10
        for side in (-1, 1):
            gx = cx + side * (rr - rl) / 2 * f
            gy = peak + (rb - peak) * f - S * 0.01
            gums.append((gx, gy, len(gums)))
    # 窗戶：糖霜窗框（窗內之後放照片）
    wx, wy, ww, wh = g["win"]
    fr = max(3, int(S * 0.02))
    d.rounded_rectangle([wx - fr, wy - fr, wx + ww + fr, wy + wh + fr], radius=fr, fill=(255, 255, 255, 255))
    d.rectangle([wx - fr * 1.6, wy + wh + fr * 0.4, wx + ww + fr * 1.6, wy + wh + fr * 1.6], fill=(250, 250, 255, 255))
    # 窗台下的軟糖
    for j in range(7):
        gx = wx + ww * (j + 0.5) / 7
        gy = wy + wh + fr * 2.4
        r = S * 0.014
        col = _GBH_GUM[j % len(_GBH_GUM)]
        d.pieslice([gx - r, gy - r, gx + r, gy + r], 180, 360, fill=col + (255,))
        d.rectangle([gx - r, gy, gx + r, gy + r * 0.25], fill=col + (255,))
    # 窗戶兩邊拐杖糖、角落薄荷糖
    cw = max(3, S * 0.016)
    if wx - fr * 3 - cw > x0:
        _gbh_cane(d, wx - fr * 2.6, wy + wh * 0.05, ground - S * 0.01, cw, True)
        _gbh_cane(d, wx + ww + fr * 2.6, wy + wh * 0.05, ground - S * 0.01, cw, False)
    pr = S * 0.03
    if wy + wh + fr * 4 + pr * 2 < ground:
        for px in (x0 + bw * 0.12, x1 - bw * 0.12):
            _gbh_peppermint(d, px, ground - pr * 1.4, pr)
    # 地上的雪堆
    for k in range(9):
        px = rnd.uniform(0, W)
        r = S * rnd.uniform(0.03, 0.06)
        d.ellipse([px - r * 1.6, ground - r * 0.5, px + r * 1.6, ground + r * 0.6], fill=(250, 252, 255, 255))
    d.rectangle([0, ground + S * 0.01, W, H], fill=(244, 248, 255, 255))
    return im, tuple(gums), (chx, ch_top - S * 0.025)


def _gbh_curtain(w, h, S):
    """一片紅色窗簾（RGBA），直條皺褶＋綁帶下緣。"""
    w, h = max(2, int(w)), max(2, int(h))
    xx = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    sh = 0.78 + 0.22 * np.cos(xx * math.pi * 2 * max(1, w / max(8, S * 0.05)))
    col = np.array((196, 34, 46), np.float32)
    arr = np.zeros((h, w, 4), np.uint8)
    arr[..., :3] = np.clip(col[None, None, :] * sh[..., None], 0, 255).astype(np.uint8)
    arr[..., 3] = 255
    im = Image.fromarray(arr, "RGBA")
    d = ImageDraw.Draw(im, "RGBA")
    d.rectangle([0, h - max(2, h * 0.04), w, h], fill=(250, 220, 120, 255))
    return im


@_sc("薑餅屋")
def _gbh_scene(x: Ctx):
    """每張照片在薑餅屋的窗戶裡：窗簾拉開 → 看照片（輕輕推近）→ 窗簾拉上換下一張（最後一張不拉上）。
    屋頂軟糖燈一閃一閃、煙囪冒煙、下雪、一句話。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["薑餅屋"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _gbh_geo(W, H)
    S = g["S"]
    bg, gums, chim = _gbh_bg(W, H)
    im = bg.copy()
    wx, wy, ww, wh = g["win"]
    # 窗戶裡：照片（慢慢推近）
    z = 1.0 + 0.06 * q
    pw, ph = max(2, int(ww * z)), max(2, int(wh * z))
    pic = Image.fromarray(x.img(i, pw, ph)).convert("RGBA")
    pic = pic.crop(((pw - ww) // 2, (ph - wh) // 2, (pw - ww) // 2 + ww, (ph - wh) // 2 + wh))
    im.alpha_composite(pic, (wx, wy))
    # 暖色光從窗戶下緣往上淡淡的
    # 窗簾：開頭拉開、結尾拉上（最後一張不拉上）
    op = min(0.6, seg * 0.2)
    cl = min(0.45, seg * 0.15) if i < n - 1 else 0.0
    if lt < op:
        o = _out(lt / op)
    elif cl and lt > seg - cl:
        o = 1 - _e((lt - (seg - cl)) / cl)
    else:
        o = 1.0
    if i == 0 and lt < op and x.lt < 0.05:
        o = 0.0
    half = ww / 2
    cwid = half * (1 - o) + half * 0.16 * o           # 拉開後兩邊留一點點
    cur = _gbh_curtain(cwid, wh, S)
    _ac(im, cur, wx, wy)
    _ac(im, cur.transpose(Image.FLIP_LEFT_RIGHT), int(wx + ww - cwid), wy)
    d = _dr(im)
    vr = max(2, int(S * 0.012))                       # 窗簾桿
    d.rounded_rectangle([wx - vr, wy - vr * 0.4, wx + ww + vr, wy + vr * 0.8], radius=vr // 2, fill=(240, 200, 90, 255))
    # 軟糖燈閃
    for gx, gy, k in gums:
        on = 0.5 + 0.5 * math.sin(x.lt * 3.4 + k * 1.3)
        col = _GBH_GUM[k % len(_GBH_GUM)]
        r = S * 0.016
        d.ellipse([gx - r * 1.9, gy - r * 1.9, gx + r * 1.9, gy + r * 1.9], fill=col + (int(80 * on),))
        d.pieslice([gx - r, gy - r * 0.9, gx + r, gy + r * 1.1], 180, 360, fill=tuple(min(255, c + int(50 * on)) for c in col) + (255,))
        d.ellipse([gx - r * 0.4, gy - r * 0.6, gx - r * 0.05, gy - r * 0.25], fill=(255, 255, 255, int(120 + 100 * on)))
    # 煙囪的煙（一團一團往上飄、變大變淡）
    chx, chy = chim
    for k in range(6):
        f = (x.lt * 0.35 + k / 6) % 1.0
        r = S * (0.018 + 0.05 * f)
        sx = chx + math.sin(f * 5 + k) * S * 0.02 + f * S * 0.06
        sy = chy - f * S * 0.3
        if sy + r < 0:
            continue
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(235, 238, 250, int(150 * (1 - f))))
    _snowfall(d, W, H, x.lt, 23 + x.seed, n=55, scale=0.9)
    line = ps[i % len(ps)]
    ta = _out((lt - op * 0.7) / 0.45) if lt > op * 0.7 else 0.0
    if cl:
        ta *= max(0.0, min(1.0, (seg - cl - lt) / 0.25 + 1))
    if ta > 0:
        k_ = _k(line, "round")
        fs = min(_fit(line, k_, g["text_w"], g["text_h"]), int(S * 0.14))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 246, 220), kind=k_, stroke=max(2, fs // 9),
              stroke_fill=(120, 60, 30), alpha=int(255 * ta))
    return _np(im)


SCENES.update({
    "雪橇送禮": (5, "禮物從天而降|收到最好的禮物|今年的驚喜|{year} 聖誕快樂",
             "聖誕夜的大月亮前面，雪橇和麋鹿的剪影飛過天空丟下一個禮物盒，落地「砰」一聲打開變成照片卡，"
             "上一張被擠走，一句話（聖誕、冬天、孩子、驚喜；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 雪橇送禮
_SLG_BOX = [((214, 40, 52), (250, 214, 90)), ((40, 140, 90), (250, 240, 240)), ((60, 110, 210), (250, 214, 90)),
            ((240, 200, 70), (214, 40, 52)), ((170, 60, 170), (250, 250, 255))]


def _slg_geo(W, H):
    land = W >= H * 1.15
    S = min(W, H)
    if land:
        ch = H * 0.58
        cw = min(ch * 4 / 3, W * 0.6)
        card_c = (W * 0.5, H * 0.47)
        text, text_w, text_h = (W * 0.5, H * 0.87), W * 0.8, H * 0.11
        moon = (W * 0.5, H * 0.38, H * 0.3)
        fly_y = H * 0.2
    else:
        cw = W * 0.8
        ch = min(cw * 1.1, H * 0.5)
        card_c = (W * 0.5, H * 0.48)
        text, text_w, text_h = (W * 0.5, card_c[1] + ch / 2 + (H - card_c[1] - ch / 2) * 0.42), W * 0.86, S * 0.13
        moon = (W * 0.5, H * 0.3, W * 0.4)
        fly_y = H * 0.2
    return dict(land=land, S=S, cw=int(cw), ch=int(ch), card=card_c, text=text, text_w=text_w, text_h=text_h,
                moon=moon, fly_y=fly_y)


@lru_cache(maxsize=4)
def _slg_bg(W, H):
    """聖誕夜：深藍天、星星、大月亮（光暈）、下面一排小鎮屋頂剪影（屋頂有雪、窗戶亮燈）。"""
    g = _slg_geo(W, H)
    S = g["S"]
    im = Image.fromarray(_night_bg(W, H, (10, 18, 52), (44, 50, 100))).convert("RGBA")
    d = _dr(im)
    rnd = random.Random(W * 13 + H * 7)
    for k in range(90):
        sx, sy, r = rnd.uniform(0, W), rnd.uniform(0, H * 0.75), S * rnd.uniform(0.001, 0.003)
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 250, 230, rnd.randint(80, 220)))
    mx, my, mr = g["moon"]
    gl = _glow_sprite(mr * 1.7, (255, 236, 190))
    _ac(im, gl, int(mx - gl.width / 2), int(my - gl.height / 2))
    d = _dr(im)
    d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=(255, 246, 214, 255))
    for k in range(7):                                   # 月亮上的淡淡坑
        a, rr = rnd.uniform(0, 6.28), rnd.uniform(0.1, 0.7)
        cr = mr * rnd.uniform(0.06, 0.16)
        px, py = mx + math.cos(a) * mr * rr, my + math.sin(a) * mr * rr
        d.ellipse([px - cr, py - cr, px + cr, py + cr], fill=(236, 222, 186, 120))
    # 小鎮屋頂剪影
    base = H * 0.86
    xx = -S * 0.05
    while xx < W:
        bw = S * rnd.uniform(0.12, 0.22)
        bh = S * rnd.uniform(0.08, 0.2)
        top = base - bh
        col = (22, 26, 52, 255)
        d.rectangle([xx, top, xx + bw, H], fill=col)
        d.polygon([(xx - bw * 0.06, top), (xx + bw / 2, top - bw * 0.42), (xx + bw * 1.06, top)], fill=col)
        d.polygon([(xx - bw * 0.06, top), (xx + bw / 2, top - bw * 0.42), (xx + bw * 1.06, top),
                   (xx + bw * 0.96, top + S * 0.008), (xx + bw / 2, top - bw * 0.42 + S * 0.014), (xx + bw * 0.04, top + S * 0.008)],
                  fill=(236, 242, 255, 255))
        for j in range(rnd.randint(1, 3)):
            wx = xx + bw * rnd.uniform(0.15, 0.7)
            wy = top + bh * rnd.uniform(0.2, 0.6)
            ws = S * 0.022
            d.rectangle([wx, wy, wx + ws, wy + ws * 1.2], fill=(255, 210, 110, 255))
        xx += bw + S * rnd.uniform(0.0, 0.03)
    d.rectangle([0, H * 0.95, W, H], fill=(236, 242, 255, 255))
    return im


def _slg_sleigh(d, x, y, s, t):
    """雪橇＋兩隻麋鹿剪影（往右飛）：x,y 是雪橇中心，s 是大小。"""
    col = (16, 18, 36, 255)
    lw = max(1, int(s * 0.06))
    d.polygon([(x - s * 0.55, y - s * 0.25), (x + s * 0.35, y - s * 0.12), (x + s * 0.45, y + s * 0.15),
               (x - s * 0.45, y + s * 0.15), (x - s * 0.62, y - s * 0.05)], fill=col)
    d.line([(x - s * 0.55, y + s * 0.32), (x + s * 0.5, y + s * 0.32)], fill=col, width=lw)
    d.arc([x + s * 0.35, y + s * 0.1, x + s * 0.65, y + s * 0.34], 270, 90, fill=col, width=lw)
    for k in (-0.3, 0.25):
        d.line([(x + s * k, y + s * 0.15), (x + s * k, y + s * 0.32)], fill=col, width=lw)
    d.ellipse([x - s * 0.62, y - s * 0.55, x - s * 0.28, y - s * 0.15], fill=col)        # 禮物袋
    d.ellipse([x - s * 0.12, y - s * 0.5, x + s * 0.12, y - s * 0.22], fill=col)          # 人
    d.ellipse([x - s * 0.09, y - s * 0.68, x + s * 0.09, y - s * 0.5], fill=col)
    for k in range(2):                                   # 麋鹿
        rx = x + s * (1.05 + 0.85 * k)
        ry = y - s * 0.08 + math.sin(t * 9 + k) * s * 0.04
        d.ellipse([rx - s * 0.32, ry - s * 0.12, rx + s * 0.28, ry + s * 0.12], fill=col)
        d.line([(rx + s * 0.2, ry - s * 0.05), (rx + s * 0.36, ry - s * 0.3)], fill=col, width=max(1, int(s * 0.1)))
        d.ellipse([rx + s * 0.3, ry - s * 0.4, rx + s * 0.48, ry - s * 0.26], fill=col)
        d.line([(rx + s * 0.36, ry - s * 0.38), (rx + s * 0.3, ry - s * 0.56), (rx + s * 0.22, ry - s * 0.6)], fill=col, width=lw)
        d.line([(rx + s * 0.42, ry - s * 0.38), (rx + s * 0.48, ry - s * 0.58), (rx + s * 0.56, ry - s * 0.62)], fill=col, width=lw)
        sw = math.sin(t * 12 + k * 2) * s * 0.12
        for lx in (-0.22, 0.18):
            d.line([(rx + s * lx, ry + s * 0.08), (rx + s * lx + sw, ry + s * 0.34)], fill=col, width=lw)
        if k == 0:
            d.line([(x + s * 0.4, y - s * 0.05), (rx - s * 0.3, ry)], fill=col, width=max(1, lw // 2))
        else:
            d.line([(rx - s * 0.32, ry), (rx - s * 0.6, ry)], fill=col, width=max(1, lw // 2))


@lru_cache(maxsize=16)
def _slg_box(sz, ci):
    """禮物盒（RGBA）：盒身＋十字緞帶＋蝴蝶結。"""
    sz = max(6, int(sz))
    box, rib = _SLG_BOX[ci % len(_SLG_BOX)]
    im = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    d = ImageDraw.Draw(im, "RGBA")
    m = sz * 0.1
    d.rectangle([m, sz * 0.3, sz - m, sz - 1], fill=box + (255,))
    d.rectangle([m * 0.6, sz * 0.22, sz - m * 0.6, sz * 0.38], fill=tuple(min(255, c + 25) for c in box) + (255,))
    rw = sz * 0.09
    d.rectangle([sz / 2 - rw, sz * 0.22, sz / 2 + rw, sz - 1], fill=rib + (255,))
    d.rectangle([m, sz * 0.55, sz - m, sz * 0.55 + rw * 1.6], fill=rib + (255,))
    lw = max(1, int(sz * 0.05))
    d.ellipse([sz * 0.24, sz * 0.04, sz * 0.5, sz * 0.24], outline=rib + (255,), width=lw)
    d.ellipse([sz * 0.5, sz * 0.04, sz * 0.76, sz * 0.24], outline=rib + (255,), width=lw)
    return im


@_sc("雪橇送禮")
def _slg_scene(x: Ctx):
    """每張：雪橇從左飛到右丟下禮物盒 → 禮物掉下來轉圈 → 落地打開（盒子彈開、閃光）變成照片卡 → 停著看；
    下一張落地時把上一張擠出畫面。月亮、小鎮、下雪、一句話。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["雪橇送禮"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _slg_geo(W, H)
    S, cw, ch = g["S"], g["cw"], g["ch"]
    ccx, ccy = g["card"]
    im = _slg_bg(W, H).copy()
    d = _dr(im)
    fly = min(1.6, seg * 0.42)
    land = fly * 0.78
    rel = fly * 0.3
    pop = min(0.45, seg * 0.15)
    # 雪橇
    sl = S * 0.12
    if lt < fly:
        f = lt / fly
        sx = -sl * 3 + (W + sl * 5) * f
        sy = g["fly_y"] + math.sin(f * math.pi) * -S * 0.04 + S * 0.05 * f
        for k in range(14):                              # 星星尾巴
            ff = f - k * 0.012
            if ff < 0:
                break
            tx = -sl * 3 + (W + sl * 5) * ff - sl * 0.6
            ty = g["fly_y"] + math.sin(ff * math.pi) * -S * 0.04 + S * 0.05 * ff + sl * 0.3
            r = S * 0.006 * (1 - k / 14)
            d.ellipse([tx - r, ty - r, tx + r, ty + r], fill=(255, 230, 150, int(230 * (1 - k / 14))))
        _slg_sleigh(d, sx, sy, sl, x.lt)
    # 上一張：新禮物落地時被擠走（往下掉、轉）
    card = None
    if i > 0 and lt < land + 0.5:
        pc = _card_img(x.img(i - 1, cw, ch), max(3, int(S * 0.018)))
        p = max(0.0, (lt - land) / 0.5)
        _drop(im, pc, ccx + p * W * 0.1, ccy + p * p * H * 1.1, -3 + p * -25, shadow=0.45)
    # 禮物掉下來
    if rel <= lt < land:
        f = (lt - rel) / (land - rel)
        f0 = rel / fly
        sx0 = -sl * 3 + (W + sl * 5) * f0
        sy0 = g["fly_y"] + math.sin(f0 * math.pi) * -S * 0.04 + S * 0.05 * f0
        bx = sx0 + (ccx - sx0) * f
        by = sy0 + (ccy - sy0) * f * f
        bs = S * (0.06 + 0.16 * f)
        b = _slg_box(int(bs), i).rotate(f * 330, expand=True, resample=Image.BILINEAR)
        _ac(im, b, int(bx - b.width / 2), int(by - b.height / 2))
    if lt >= land:
        p = min(1.0, (lt - land) / pop)
        sc = 0.25 + 0.75 * _back(p, 1.6)
        card = _card_img(x.img(i, cw, ch), max(3, int(S * 0.018)))
        if sc < 0.999:
            card = card.resize((max(2, int(card.width * sc)), max(2, int(card.height * sc))), Image.BILINEAR)
        ang = 3 * (1 if i % 2 == 0 else -1) * min(1.0, p)
        _drop(im, card, ccx, ccy, ang, shadow=0.5)
        d = _dr(im)
        if p < 1:                                        # 打開的閃光＋盒子碎片往外飛
            fl = _glow_sprite(S * (0.15 + 0.35 * p), (255, 240, 200))
            fl.putalpha(fl.getchannel("A").point(lambda v: int(v * (1 - p))))
            _ac(im, fl, int(ccx - fl.width / 2), int(ccy - fl.height / 2))
            d = _dr(im)
            box, rib = _SLG_BOX[i % len(_SLG_BOX)]
            for k in range(10):
                a = k / 10 * 6.283 + 0.3
                rr = S * (0.06 + 0.4 * p)
                px, py = ccx + math.cos(a) * rr, ccy + math.sin(a) * rr + p * p * S * 0.2
                r = S * 0.018 * (1 - p * 0.6)
                d.rectangle([px - r, py - r, px + r, py + r], fill=(box if k % 2 else rib) + (int(255 * (1 - p)),))
        # 卡片上方的蝴蝶結
        if p >= 1:
            br = S * 0.035
            tx, ty = ccx, ccy - card.height / 2 + S * 0.005
            box, rib = _SLG_BOX[i % len(_SLG_BOX)]
            lw = max(2, int(br * 0.35))
            d.ellipse([tx - br * 2, ty - br, tx, ty + br * 0.6], outline=box + (255,), width=lw)
            d.ellipse([tx, ty - br, tx + br * 2, ty + br * 0.6], outline=box + (255,), width=lw)
            d.ellipse([tx - br * 0.4, ty - br * 0.4, tx + br * 0.4, ty + br * 0.4], fill=box + (255,))
    d = _dr(im)
    _snowfall(d, W, H, x.lt, 31 + x.seed, n=50, scale=0.85)
    line = ps[i % len(ps)]
    ta = _out((lt - land - pop * 0.6) / 0.4) if lt > land + pop * 0.6 else 0.0
    if ta > 0:
        k_ = _k(line, "round")
        fs = min(_fit(line, k_, g["text_w"], g["text_h"]), int(S * 0.12))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 244, 210), kind=k_, stroke=max(2, fs // 9),
              stroke_fill=(150, 30, 40), alpha=int(255 * ta))
    return _np(im)


SCENES.update({
    "跨年水晶球": (5, "再見了今年|謝謝一路陪伴|一起倒數|{year} 新年快樂",
              "跨年夜的城市：大樓頂上的水晶球一閃一閃慢慢降下來，看板倒數 5、4、3、2、1，照片放在金色相框一張張跳出來，"
              "最後一張時水晶球落地、滿天煙火和彩紙（跨年、新年、回顧、家人；字：一張一句，最後一句放年份）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 跨年水晶球
def _nyb_geo(W, H):
    land = W >= H * 1.15
    S = min(W, H)
    if land:
        ch = H * 0.6
        cw = min(ch * 4 / 3, W * 0.6)
        card = (W * 0.6, H * 0.44)
        px = min(W * 0.16, card[0] - cw / 2 - S * 0.14)
        pole = (px, H * 0.1, H * 0.56)
        ball_r = S * 0.065
        sign = (px, H * 0.72, S * 0.16)
        text, text_w, text_h = (card[0], H * 0.87), cw * 1.1, H * 0.1
    else:
        cw = W * 0.8
        ch = min(cw, H * 0.46)
        card = (W * 0.5, H * 0.52)
        top = card[1] - ch / 2
        ball_r = min(S * 0.06, top * 0.18)
        pole = (W * 0.5, top * 0.18, top - ball_r * 1.6)
        sign = (W * 0.84, top * 0.5, min(S * 0.14, top * 0.6))
        text, text_w, text_h = (W * 0.5, card[1] + ch / 2 + (H * 0.88 - card[1] - ch / 2) * 0.5), W * 0.86, S * 0.12
    return dict(land=land, S=S, cw=int(cw), ch=int(ch), card=card, pole=pole, ball_r=ball_r, sign=sign,
                text=text, text_w=text_w, text_h=text_h)


@lru_cache(maxsize=4)
def _nyb_bg(W, H):
    """跨年夜背景：城市天際線（_skyline）＋放水晶球的大樓與旗桿（橫式在左邊；直式只有旗桿在上面）。"""
    g = _nyb_geo(W, H)
    S = g["S"]
    im = _skyline(W, H, 7).copy()
    d = _dr(im)
    px, p0, p1 = g["pole"]
    col = (20, 18, 40, 255)
    if g["land"]:
        bw = S * 0.2
        d.polygon([(px - bw / 2, H), (px - bw / 2, p1 + S * 0.03), (px - bw * 0.38, p1), (px + bw * 0.38, p1),
                   (px + bw / 2, p1 + S * 0.03), (px + bw / 2, H)], fill=col)
        rnd = random.Random(W + H)
        for wy in np.arange(p1 + S * 0.06, H, S * 0.03):
            for wx in np.arange(px - bw * 0.4, px + bw * 0.4, S * 0.025):
                if rnd.random() < 0.3:
                    d.rectangle([wx, wy, wx + S * 0.01, wy + S * 0.012], fill=(255, 214, 140, rnd.randint(80, 200)))
        sx, sy, ss = g["sign"]                          # 倒數看板外框
        d.rounded_rectangle([sx - ss * 0.62, sy - ss * 0.55, sx + ss * 0.62, sy + ss * 0.55], radius=ss * 0.08,
                            fill=(8, 8, 16, 255), outline=(90, 90, 120, 255), width=max(2, int(S * 0.006)))
    pw = max(2, S * 0.008)
    d.rectangle([px - pw, p0, px + pw, p1], fill=(150, 150, 170, 255))
    d.rectangle([px - pw * 4, p1 - pw, px + pw * 4, p1 + pw], fill=(150, 150, 170, 255))
    return im


@lru_cache(maxsize=8)
def _nyb_ball(r):
    """水晶球（RGBA）：很多小三角形切面，藍白紫金交錯，邊緣暗、左上亮。"""
    r = max(3, int(r))
    sz = 2 * r + 2
    arr = np.zeros((sz, sz, 4), np.uint8)
    yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32)
    dx, dy = (xx - r - 0.5) / r, (yy - r - 0.5) / r
    rr = np.sqrt(dx * dx + dy * dy)
    inside = rr <= 1
    lat = np.arcsin(np.clip(dy, -1, 1))
    lon = np.arcsin(np.clip(dx / np.maximum(1e-3, np.sqrt(np.maximum(1e-6, 1 - dy * dy))), -1, 1))
    cell = (np.floor(lat * 4.5).astype(int) * 7 + np.floor(lon * 4.5 + (np.floor(lat * 4.5) % 2) * 0.5).astype(int) * 3)
    pal = np.array([(210, 230, 255), (150, 190, 255), (230, 200, 255), (255, 230, 160), (190, 240, 255), (255, 255, 255)],
                   np.float32)
    col = pal[cell % len(pal)]
    shade = np.clip(1.05 - 0.55 * rr - 0.25 * (dx + dy), 0.3, 1.3)[..., None]
    arr[..., :3] = np.clip(col * shade, 0, 255).astype(np.uint8)
    arr[..., 3] = np.where(inside, 255, 0).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


@_sc("跨年水晶球")
def _nyb_scene(x: Ctx):
    """水晶球從整段開頭慢慢降到最後一張的一半；看板倒數（還剩幾張）；照片放金色相框一張一張彈出；
    最後一張球落地：閃光、煙火、彩紙。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["跨年水晶球"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _nyb_geo(W, H)
    S, cw, ch = g["S"], g["cw"], g["ch"]
    ccx, ccy = g["card"]
    im = _nyb_bg(W, H).copy()
    d = _dr(im)
    t_land = max(0.1, x.dur - seg * 0.5)
    px, p0, p1 = g["pole"]
    br = g["ball_r"]
    fb = min(1.0, x.lt / t_land)
    by = p0 + br + (p1 - br * 1.2 - p0 - br) * fb
    landed = x.lt >= t_land
    tb = x.lt - t_land
    # 光暈＋球（落地時閃一下）
    glow_k = 1.0 + (1.6 * max(0.0, 1 - tb / 0.8) if landed else 0.25 * math.sin(x.lt * 5))
    gl = _glow_sprite(br * 2.6 * glow_k, (200, 220, 255))
    _ac(im, gl, int(px - gl.width / 2), int(by - gl.height / 2))
    b = _nyb_ball(br)
    _ac(im, b, int(px - b.width / 2), int(by - b.height / 2))
    d = _dr(im)
    rnd = random.Random(int(x.lt * 8))                  # 切面一閃一閃
    for k in range(7):
        a, rr = rnd.uniform(0, 6.283), rnd.uniform(0, 0.85)
        sx_, sy_ = px + math.cos(a) * br * rr, by + math.sin(a) * br * rr
        s_ = br * 0.12
        d.polygon([(sx_, sy_ - s_ * 2), (sx_ + s_ * 0.4, sy_), (sx_, sy_ + s_ * 2), (sx_ - s_ * 0.4, sy_)], fill=(255, 255, 255, 230))
        d.polygon([(sx_ - s_ * 2, sy_), (sx_, sy_ + s_ * 0.4), (sx_ + s_ * 2, sy_), (sx_, sy_ - s_ * 0.4)], fill=(255, 255, 255, 230))
    # 倒數看板：還剩幾張（最後一張落地後變成 ★）
    sx, sy, ss = g["sign"]
    num = "★" if landed else str(n - i)
    pulse = 1 - 0.25 * min(1.0, lt / 0.4)
    fs = int(ss * 0.9 * (1 + 0.25 * (1 - min(1.0, lt / 0.25))))
    _text(im, (sx, sy), num, fs, fill=(255, 220, 90), kind="latin" if num.isdigit() else "title", stroke=max(2, fs // 12),
          stroke_fill=(200, 60, 40), alpha=int(255 * (0.75 + 0.25 * pulse)))
    # 照片卡（金色相框），每張開頭彈出
    pop = min(0.45, seg * 0.18)
    p = min(1.0, lt / pop)
    sc = 0.6 + 0.4 * _back(p, 1.6)
    if i > 0 and lt < pop:                              # 上一張縮小淡出
        pc = _card_img(x.img(i - 1, cw, ch), max(3, int(S * 0.016)), color=(226, 184, 80))
        k_ = 1 - p
        pc = pc.resize((max(2, int(pc.width * (0.9 + 0.1 * k_))), max(2, int(pc.height * (0.9 + 0.1 * k_)))), Image.BILINEAR)
        pc.putalpha(pc.getchannel("A").point(lambda v: int(v * k_)))
        _ac(im, pc, int(ccx - pc.width / 2), int(ccy - pc.height / 2))
    card = _card_img(x.img(i, cw, ch), max(3, int(S * 0.016)), color=(226, 184, 80))
    if sc < 0.999 or sc > 1.001:
        card = card.resize((max(2, int(card.width * sc)), max(2, int(card.height * sc))), Image.BILINEAR)
    if p < 1:
        card.putalpha(card.getchannel("A").point(lambda v: int(v * min(1.0, p * 2.5))))
    _drop(im, card, ccx, ccy, 0, shadow=0.55)
    # 落地：煙火＋彩紙
    if landed:
        d = _dr(im)
        for kk in range(6):
            t0 = kk * 0.3
            tt = tb - t0
            if tt < 0 or tt > 1.8:
                continue
            rr_ = random.Random(kk * 31 + x.seed)
            side = kk % 2
            bx = W * ((0.06 + 0.3 * rr_.random()) if side == 0 else (0.64 + 0.3 * rr_.random()))
            by_ = H * (0.1 + 0.22 * rr_.random())
            col = _FW_COLS[kk % len(_FW_COLS)]
            a = max(0.0, 1 - tt / 1.8)
            if tt < 0.5:
                fl = _glow_sprite(S * 0.08 * (1 - tt / 0.5) + 2, col)
                _ac(im, fl, int(bx - fl.width / 2), int(by_ - fl.height / 2))
                d = _dr(im)
            for ring, (cnt, rk) in enumerate(((32, 1.0), (20, 0.6))):
                R = S * 0.22 * rk * _out(tt / 0.9)
                for k in range(cnt):
                    ang = k / cnt * 6.283 + ring * 0.15
                    fall = tt * tt * S * 0.05
                    qx, qy = bx + math.cos(ang) * R, by_ + math.sin(ang) * R + fall
                    tx_, ty_ = bx + math.cos(ang) * R * 0.75, by_ + math.sin(ang) * R * 0.75 + fall * 0.8
                    d.line([(tx_, ty_), (qx, qy)], fill=col + (int(150 * a),), width=max(1, int(S * 0.004)))
                    r = S * (0.007 if ring == 0 else 0.005)
                    d.ellipse([qx - r, qy - r, qx + r, qy + r], fill=tuple(min(255, c + 40) for c in col) + (int(250 * a),))
        if tb < 2.5:
            _confetti(d, W, H, tb, 77 + x.seed, W * 0.3, H * 1.02, a=max(0.0, 1 - tb / 2.5), n=40)
            _confetti(d, W, H, tb, 78 + x.seed, W * 0.7, H * 1.02, a=max(0.0, 1 - tb / 2.5), n=40)
    line = ps[-1] if (i == n - 1 and len(ps) < n) else ps[i % len(ps)]
    ta = _out((lt - pop * 0.8) / 0.4) if lt > pop * 0.8 else 0.0
    if ta > 0:
        k_ = _k(line, "title")
        fs = min(_fit(line, k_, g["text_w"], g["text_h"]), int(S * 0.12))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 236, 170), kind=k_, stroke=max(2, fs // 9),
              stroke_fill=(110, 40, 120), alpha=int(255 * ta))
    return _np(im)


SCENES.update({
    "冬至湯圓": (5, "冬至吃湯圓|一家人團團圓圓|暖暖的一碗|添一歲 平平安安|冬至快樂",
             "冬天的餐桌上一碗熱騰騰的甜湯，紅白湯圓浮浮沉沉、熱氣往上飄，照片變成圓滾滾的湯圓從碗裡冒出來，"
             "換下一張時「咚」一聲掉回碗裡（冬至、元宵、家人團圓、吃飯聚會；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 冬至湯圓
def _tgy_geo(W, H):
    land = W >= H * 1.15
    S = min(W, H)
    if land:
        D = H * 0.56
        cx = W * 0.32
        cy = H * 0.06 + D / 2
        bw = min(W * 0.42, H * 0.9)
        yb = min(H * 0.74, H * 0.98 - bw * 0.32)
        text, text_w, text_h = (W * 0.75, H * 0.44), W * 0.4, H * 0.14
    else:
        D = min(W * 0.8, H * 0.5)
        cx = W * 0.5
        cy = H * 0.08 + D / 2
        bw = min(W * 0.9, H * 0.6)
        yb = min(H * 0.76, H * 0.96 - bw * 0.32)
        top = cy + D / 2
        text, text_w, text_h = (W * 0.5, top + (yb - bw * 0.1 - top) * 0.5), W * 0.86, max(S * 0.06, (yb - bw * 0.1 - top) * 0.6)
        text_h = min(text_h, S * 0.12)
    return dict(land=land, S=S, D=int(D), c=(cx, cy), bw=bw, yb=yb, text=text, text_w=text_w, text_h=text_h)


@lru_cache(maxsize=4)
def _tgy_bg(W, H):
    """冬天的餐桌：暖紅色的牆（柔和燈光光點）、木頭桌面、一個青花白瓷碗（碗口橢圓、甜湯）。回傳 RGBA。"""
    g = _tgy_geo(W, H)
    S = g["S"]
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    top, bot = np.array([110, 34, 30], np.float32), np.array([58, 20, 18], np.float32)
    arr = np.repeat(top + (bot - top) * yy, W, axis=1)
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")
    rnd = random.Random(W * 7 + H)
    for _ in range(14):                                  # 牆上的暖色光點（散景）
        r = S * rnd.uniform(0.03, 0.08)
        gl = _glow_sprite(r, (255, rnd.randint(170, 210), 120))
        gl.putalpha(gl.getchannel("A").point(lambda v: int(v * 0.45)))
        _ac(im, gl, int(rnd.uniform(0, W) - r), int(rnd.uniform(0, H * 0.55) - r))
    ty = int(g["yb"] - g["bw"] * 0.16)                  # 桌面從碗口稍上方開始
    ty = max(0, min(H - 2, ty))
    wd = _wood(W, H - ty, 11)
    tab = Image.fromarray(wd).convert("RGBA")
    im.alpha_composite(tab, (0, ty))
    d = _dr(im)
    d.rectangle([0, ty, W, ty + max(1, int(S * 0.006))], fill=(40, 22, 14, 200))
    cx, _ = g["c"]
    bw, yb = g["bw"], g["yb"]
    rx, ry = bw / 2, bw * 0.11
    depth = bw * 0.32
    d.ellipse([int(cx - rx * 0.95), int(yb + depth - ry * 0.5), int(cx + rx * 0.95), int(yb + depth + ry * 0.7)],
              fill=(20, 10, 6, 110))                    # 碗下面的影子
    # 碗身：下半橢圓（白瓷，左亮右暗）
    body = Image.new("L", (W, H), 0)
    ImageDraw.Draw(body).chord([int(cx - rx), int(yb - depth), int(cx + rx), int(yb + depth)], 0, 180, fill=255)
    rel = (np.arange(W, dtype=np.float32)[None, :] - cx) / max(1.0, rx)
    shade = np.clip(1.0 - 0.28 * (rel + 0.35) ** 2, 0.55, 1.0)
    col = np.zeros((H, W, 4), np.uint8)
    base = np.array([246, 244, 238], np.float32)
    col[..., :3] = np.clip(base[None, None, :] * shade[..., None], 0, 255).astype(np.uint8)
    col[..., 3] = np.asarray(body)
    im.alpha_composite(Image.fromarray(col, "RGBA"))
    d = _dr(im)
    # 青花：碗身兩條藍線＋一排小圓點
    for k, f in enumerate((0.28, 0.62)):
        yy_ = yb + depth * f
        half = rx * math.sqrt(max(0.0, 1 - f * f)) * 0.98
        d.arc([int(cx - half), int(yy_ - ry * 0.6), int(cx + half), int(yy_ + ry * 0.6)], 0, 180, fill=(40, 70, 150, 230),
              width=max(1, int(S * (0.006 if k == 0 else 0.004))))
    f = 0.45
    half = rx * math.sqrt(1 - f * f) * 0.9
    for j in range(13):
        a = math.pi * (j + 0.5) / 13
        px_ = cx + math.cos(a) * half
        py_ = yb + depth * f + math.sin(a) * ry * 0.6
        rr = S * 0.008
        d.ellipse([int(px_ - rr), int(py_ - rr), int(px_ + rr), int(py_ + rr)], fill=(50, 80, 165, 220))
    # 碗口＋甜湯
    d.ellipse([int(cx - rx), int(yb - ry), int(cx + rx), int(yb + ry)], fill=(240, 238, 232, 255),
              outline=(200, 196, 188, 255), width=max(1, int(S * 0.004)))
    k = 0.9
    d.ellipse([int(cx - rx * k), int(yb - ry * k), int(cx + rx * k), int(yb + ry * k)], fill=(196, 120, 70, 255))
    d.ellipse([int(cx - rx * 0.7), int(yb - ry * 0.75), int(cx + rx * 0.2), int(yb - ry * 0.1)], fill=(226, 160, 100, 120))
    return im


@lru_cache(maxsize=16)
def _tgy_ball(r, red):
    """一顆湯圓（RGBA）：白或粉紅，左上亮點、下緣暗一點。"""
    r = max(2, int(r))
    sz = 2 * r + 2
    yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32)
    dx, dy = (xx - r - 0.5) / r, (yy - r - 0.5) / r
    rr = np.sqrt(dx * dx + dy * dy)
    base = np.array((236, 110, 120) if red else (250, 248, 242), np.float32)
    shade = np.clip(1.05 - 0.25 * (dy + 0.4) - 0.15 * rr, 0.6, 1.1)[..., None]
    hl = np.clip(1 - np.sqrt((dx + 0.35) ** 2 + (dy + 0.4) ** 2) / 0.35, 0, 1)[..., None] * 90
    arr = np.zeros((sz, sz, 4), np.uint8)
    arr[..., :3] = np.clip(base * shade + hl, 0, 255).astype(np.uint8)
    arr[..., 3] = (np.clip((1 - rr) * r, 0, 1) * 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


@lru_cache(maxsize=8)
def _tgy_rim(D, seed):
    """照片湯圓的外框（RGBA，中間挖空）：白白軟軟的糯米邊＋左上亮光。"""
    D = max(8, int(D))
    m = max(3, int(D * 0.06))
    sz = D + m * 2
    yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32)
    c = sz / 2
    rr = np.sqrt((xx - c) ** 2 + (yy - c) ** 2)
    R_in, R_out = D / 2 - 1, sz / 2 - 1
    ring = np.clip(R_out - rr, 0, 1) * np.clip(rr - R_in + 1, 0, 1)
    t = np.clip((rr - R_in) / max(1.0, R_out - R_in), 0, 1)
    pink = (seed % 2 == 1)
    base = np.array((248, 196, 204) if pink else (252, 250, 245), np.float32)
    sh = (1.08 - 0.3 * np.abs(t - 0.45) - 0.12 * ((yy - c) / c))[..., None]
    arr = np.zeros((sz, sz, 4), np.uint8)
    arr[..., :3] = np.clip(base * sh, 0, 255).astype(np.uint8)
    arr[..., 3] = (ring * 255).astype(np.uint8)
    im = Image.fromarray(arr, "RGBA")
    ImageDraw.Draw(im).arc([int(m * 0.6), int(m * 0.6), int(sz - m * 0.6), int(sz - m * 0.6)], 200, 250,
                           fill=(255, 255, 255, 230), width=max(1, m // 2))
    return im


def _tgy_photo(x, i, D):
    pic = _circle_img(x.img(i, D, D))
    rim = _tgy_rim(D, i)
    out = rim.copy()
    m = (rim.width - pic.width) // 2
    out.alpha_composite(pic, (m, m))
    out.alpha_composite(rim)
    return out


@_sc("冬至湯圓")
def _tgy_scene(x: Ctx):
    """照片是圓滾滾的湯圓：從碗裡冒上來（彈一下）停在上面；換下一張時上一張縮小掉回碗裡、湯面一圈漣漪。
    碗裡紅白小湯圓上下浮動，熱氣一直往上飄。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["冬至湯圓"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _tgy_geo(W, H)
    S, D = g["S"], g["D"]
    cx, cy = g["c"]
    bw, yb = g["bw"], g["yb"]
    rx, ry = bw / 2, bw * 0.11
    im = _tgy_bg(W, H).copy()
    # 碗裡的小湯圓（上下浮）
    for j in range(7):
        rj = random.Random(j * 13 + 5)
        fx_ = (j + 0.5) / 7 * 1.5 - 0.75 + rj.uniform(-0.05, 0.05)
        fy_ = rj.uniform(-0.45, 0.35)
        if fx_ * fx_ + fy_ * fy_ * 1.2 > 0.62:
            fy_ *= 0.5
        r_ = bw * rj.uniform(0.045, 0.06)
        bob = math.sin(x.lt * 2.2 + j * 1.7) * ry * 0.06
        b = _tgy_ball(r_, j % 3 == 1)
        _ac(im, b, int(cx + fx_ * rx * 0.8 - b.width / 2), int(yb + fy_ * ry * 0.8 - b.height * 0.62 + bob))
    # 換張時湯面漣漪
    if i > 0 and lt < 0.9:
        d = _dr(im)
        for k in range(2):
            pr = (lt - k * 0.15) / 0.75
            if 0 < pr < 1:
                a_ = int(200 * (1 - pr))
                d.ellipse([int(cx - rx * 0.85 * pr), int(yb - ry * 0.85 * pr), int(cx + rx * 0.85 * pr), int(yb + ry * 0.85 * pr)],
                          outline=(255, 230, 200, a_), width=max(1, int(S * 0.005)))
    # 熱氣：在 1/4 大小畫幾條彎彎的白線再模糊放大
    q4 = 4
    sw, shh = max(4, W // q4), max(4, H // q4)
    st = Image.new("L", (sw, shh), 0)
    sd = ImageDraw.Draw(st)
    top_y = max(0.0, cy - D * 0.3)
    for k in range(5):
        x0_ = (cx + (k - 2) * rx * 0.3) / q4
        ph = x.lt * 0.9 + k * 0.37
        pts = []
        for s in range(14):
            v = s / 13
            yv = (yb - ry * 0.4) - (yb - ry * 0.4 - top_y) * v
            xv = x0_ * q4 + math.sin(v * 5.5 + ph * 2.4 + k) * S * 0.03 * (0.4 + v)
            pts.append((xv / q4, yv / q4))
        a_ = int(100 + 45 * math.sin(x.lt * 1.3 + k * 2))
        sd.line(pts, fill=a_, width=max(1, int(S * 0.035 / q4)))
    st = st.filter(ImageFilter.GaussianBlur(max(1, S * 0.02 / q4))).resize((W, H), Image.BILINEAR)
    # 熱氣往上越淡
    fade = np.clip((np.arange(H, dtype=np.float32) - top_y) / max(1.0, yb - top_y), 0, 1)[:, None]
    sa = np.clip(np.asarray(st, np.float32) * fade * 1.1, 0, 255).astype(np.uint8)
    lay = np.zeros((H, W, 4), np.uint8)
    lay[..., :3] = 255
    lay[..., 3] = sa
    im.alpha_composite(Image.fromarray(lay, "RGBA"))
    # 照片湯圓：從碗口冒上來
    pop = min(0.6, seg * 0.22)
    p = min(1.0, lt / pop)
    if i > 0 and lt < pop:                              # 上一張縮小掉回碗裡
        k_ = _e(lt / pop)
        pc = _tgy_photo(x, i - 1, D)
        s_ = max(0.12, 1 - 0.85 * k_)
        pc = pc.resize((max(2, int(pc.width * s_)), max(2, int(pc.height * s_))), Image.BILINEAR)
        pc.putalpha(pc.getchannel("A").point(lambda v: int(v * (1 - k_ * 0.7))))
        yy_ = cy + (yb - cy) * k_
        _ac(im, pc, int(cx - pc.width / 2), int(yy_ - pc.height / 2))
    card = _tgy_photo(x, i, D)
    sc = 0.25 + 0.75 * _back(p, 1.4)
    bob = math.sin(max(0.0, lt - pop) * 2.0) * S * 0.008
    if abs(sc - 1) > 0.001:
        card = card.resize((max(2, int(card.width * sc)), max(2, int(card.height * sc))), Image.BILINEAR)
    if p < 1:
        card.putalpha(card.getchannel("A").point(lambda v: int(v * min(1.0, p * 3))))
    yy_ = yb + (cy - yb) * _out(p) + bob
    _drop(im, card, cx, yy_, 0, shadow=0.45)
    line = ps[-1] if (i == n - 1 and len(ps) < n) else ps[i % len(ps)]
    ta = _out((lt - pop * 0.7) / 0.4) if lt > pop * 0.7 else 0.0
    if ta > 0:
        k_ = _k(line, "title")
        fs = min(_fit(line, k_, g["text_w"], g["text_h"]), int(S * 0.13))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 240, 214), kind=k_, stroke=max(2, fs // 9),
              stroke_fill=(150, 36, 30), alpha=int(255 * ta))
    return _np(im)


SCENES.update({
    "毛線編織": (5, "一針一線|織進回憶裡|暖暖的冬天|最溫暖的是你們",
             "暖暖的毛線織出照片：一排一排由下往上織、兩根棒針跟著跑、毛線球滾著放線，織好以後變回清楚的照片；"
             "下一張直接織在上一張上面（冬天、手作、阿嬤的愛、家人；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 毛線編織
def _knt_geo(W, H):
    land = W >= H * 1.15
    S = min(W, H)
    if land:
        ch = H * 0.64
        cw = min(ch * 4 / 3, W * 0.66)
        c = (W * 0.5, H * 0.43)
        text, text_w, text_h = (W * 0.5, H * 0.885), cw, H * 0.11
    else:
        cw = W * 0.84
        ch = min(cw * 4 / 3, H * 0.58)
        c = (W * 0.5, H * 0.08 + S * 0.04 + ch / 2)
        bot = c[1] + ch / 2 + S * 0.04
        text, text_w, text_h = (W * 0.5, bot + (H * 0.95 - bot) * 0.45), W * 0.86, min(S * 0.12, (H * 0.95 - bot) * 0.5)
    cell = max(4, int(S * 0.022))
    return dict(land=land, S=S, cw=int(cw), ch=int(ch), c=c, cell=cell, text=text, text_w=text_w, text_h=text_h)


@lru_cache(maxsize=8)
def _knt_tile(cell):
    """一針的明暗（cell 寬 × cell 高）：左右兩片斜斜的橢圓（V 字），中間和縫隙暗。"""
    cw, chh = cell, cell
    yy, xx = np.mgrid[0:chh, 0:cw].astype(np.float32)
    u, v = (xx + 0.5) / cw, (yy + 0.5) / chh
    out = np.full((chh, cw), 0.5, np.float32)
    for side in (-1, 1):
        cx_ = 0.5 + side * 0.22
        du = (u - cx_ - side * (v - 0.5) * 0.28)
        dv = (v - 0.5)
        r = np.sqrt((du / 0.24) ** 2 + (dv / 0.56) ** 2)
        lobe = np.clip(1 - r, 0, 1) ** 0.6
        light = 0.75 + 0.45 * (0.5 - v) - side * 0.08 * du
        out = np.maximum(out, 0.5 + lobe * light)
    return np.clip(out, 0.4, 1.25)


def _knit_arr(arr, cell):
    """照片 → 毛線織出來的樣子（每格一針，顏色取那一格的平均）。"""
    h, w = arr.shape[:2]
    gw, gh = max(1, w // cell), max(1, h // cell)
    small = cv2.resize(arr, (gw, gh), interpolation=cv2.INTER_AREA).astype(np.float32)
    small = small * 0.9 + small.mean(axis=(0, 1)) * 0.1          # 毛線顏色稍微柔一點
    big = np.repeat(np.repeat(small, cell, 0), cell, 1)
    t = np.tile(_knt_tile(cell), (gh, gw))
    out = np.zeros_like(arr)
    hh, ww = min(h, big.shape[0]), min(w, big.shape[1])
    out[:hh, :ww] = np.clip(big[:hh, :ww] * t[:hh, :ww, None], 0, 255).astype(np.uint8)
    if hh < h:
        out[hh:] = out[hh - 1:hh]
    if ww < w:
        out[:, ww:] = out[:, ww - 1:ww]
    return out


_KNT_CACHE: dict = {}


def _knt_knit(x, i, w, h, cell):
    key = (x.m(i), w, h, cell)
    hit = _KNT_CACHE.get(key)
    if hit is None or _is_video(x.m(i)):
        a = x.img(i, w, h)
        hit = (a, _knit_arr(a, cell))
        if len(_KNT_CACHE) > 24:
            _KNT_CACHE.clear()
        _KNT_CACHE[key] = hit
    return hit


@lru_cache(maxsize=4)
def _knt_bg(W, H):
    """米白色毛毯（整片針織紋路）＋四周稍暗；照片框外圈是酒紅色的羅紋邊。"""
    g = _knt_geo(W, H)
    S, cell = g["S"], g["cell"]
    c2 = max(4, int(cell * 1.4))
    gw, gh = W // c2 + 2, H // c2 + 2
    rng = np.random.default_rng(5)
    base = np.array([226, 212, 190], np.float32) + rng.normal(0, 4, (gh, gw, 1)).astype(np.float32)
    big = np.repeat(np.repeat(base, c2, 0), c2, 1)[:H, :W]
    t = np.tile(_knt_tile(c2), (gh, gw))[:H, :W]
    arr = big * t[..., None]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    vig = 1 - 0.35 * (((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / 2
    arr = np.clip(arr * vig[..., None], 0, 255).astype(np.uint8)
    im = Image.fromarray(arr).convert("RGBA")
    cx, cy = g["c"]
    cw, ch = g["cw"], g["ch"]
    bd = max(4, int(S * 0.03))
    rw, rh = cw + bd * 2, ch + bd * 2
    rib = np.full((rh, rw, 3), (150, 34, 44), np.float32)
    rt = np.tile(_knt_tile(max(4, int(cell * 0.9))), (rh // max(4, int(cell * 0.9)) + 2, rw // max(4, int(cell * 0.9)) + 2))[:rh, :rw]
    rib = np.clip(rib * rt[..., None], 0, 255).astype(np.uint8)
    ri = Image.fromarray(rib).convert("RGBA")
    _drop(im, ri, cx, cy, 0, shadow=0.45)
    return im


@lru_cache(maxsize=8)
def _knt_ball(r):
    """毛線球（RGBA）：酒紅色圓球上一圈一圈的線。"""
    r = max(4, int(r))
    sz = 2 * r + 2
    im = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([1, 1, sz - 2, sz - 2], fill=(176, 44, 56, 255))
    for rot, cnt in ((35, 9), (-50, 8)):              # 兩組交叉纏繞的線
        lay = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        for k in range(cnt):
            hh = r * (0.25 + 0.75 * (k + 0.5) / cnt)
            ld.ellipse([1, int(r - hh), sz - 2, int(r + hh)], outline=(218, 92, 102, 255), width=max(1, r // 14))
        lay = lay.rotate(rot, resample=Image.BILINEAR)
        m = Image.new("L", (sz, sz), 0)
        ImageDraw.Draw(m).ellipse([1, 1, sz - 2, sz - 2], fill=255)
        lay.putalpha(Image.fromarray(np.minimum(np.asarray(lay.getchannel("A")), np.asarray(m))))
        im.alpha_composite(lay)
    arr = np.asarray(im).astype(np.float32)
    yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32)
    dx, dy = (xx - r) / r, (yy - r) / r
    sh = np.clip(1.15 - 0.35 * (dx + dy) - 0.25 * np.sqrt(dx * dx + dy * dy), 0.5, 1.3)
    arr[..., :3] = np.clip(arr[..., :3] * sh[..., None], 0, 255)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


@_sc("毛線編織")
def _knit_scene(x: Ctx):
    """每張：先由下往上一排一排織出毛線版（棒針在正在織的那一排左右跑、毛線球滾著放線），
    織完 0.5 秒變回清楚的照片。下一張直接織在上一張上面。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["毛線編織"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _knt_geo(W, H)
    S, cw, ch, cell = g["S"], g["cw"], g["ch"], g["cell"]
    cx, cy = g["c"]
    x0, y0 = int(cx - cw / 2), int(cy - ch / 2)
    im = _knt_bg(W, H).copy()
    t_knit = min(2.2, seg * 0.55)
    t_fade = min(0.5, seg * 0.15)
    rows = max(1, ch // cell)
    prog = min(1.0, lt / t_knit)
    # 底下：上一張（清楚的）；第一張底下是空白毛毯色
    if i > 0:
        under = _knt_knit(x, i - 1, cw, ch, cell)[0]
    else:
        under = np.full((ch, cw, 3), (236, 226, 208), np.uint8)
    photo, knit = _knt_knit(x, i, cw, ch, cell)
    if prog < 1:
        done = int(rows * prog)
        frac = rows * prog - done
        cut = ch - done * cell                       # cut 以下已經織好
        pic = under.copy()
        if done > 0:
            pic[max(0, cut):] = knit[max(0, cut):]
        # 正在織的那一排：從左到右
        ry0 = max(0, cut - cell)
        if done < rows and frac > 0:
            xe = int(cw * frac)
            pic[ry0:cut, :xe] = knit[ry0:cut, :xe]
        needle_y = y0 + cut - cell * 0.5
        needle_x = x0 + cw * frac
    else:
        k = min(1.0, (lt - t_knit) / max(0.05, t_fade))
        k = _e(k)
        pic = (knit.astype(np.float32) * (1 - k) + photo.astype(np.float32) * k).astype(np.uint8)
        needle_y = None
    im.paste(Image.fromarray(pic), (x0, y0))
    d = _dr(im)
    # 毛線球（右下角）＋拉到棒針的線
    br = S * 0.07
    bx = cx + cw / 2 + (S * 0.02 if g["land"] else -br * 0.7)
    by = cy + ch / 2 + (-br * 0.5 if g["land"] else br * 0.3)
    if g["land"]:
        bx = min(W - br * 1.1, cx + cw / 2 + br * 1.2)
    ball = _knt_ball(br)
    ang = -(x.lt * 120) % 360 if needle_y is not None else 0
    rb = ball.rotate(ang, resample=Image.BILINEAR)
    if needle_y is not None:
        sx_, sy_ = bx - br * 0.6, by - br * 0.4
        mx_, my_ = (sx_ + needle_x) / 2, max(sy_, needle_y) + S * 0.05
        pts = [(sx_ + (mx_ - sx_) * u * 2 if u < 0.5 else mx_ + (needle_x - mx_) * (u - 0.5) * 2,
                (sy_ * (1 - u) ** 2 + 2 * my_ * u * (1 - u) + needle_y * u * u)) for u in np.linspace(0, 1, 16)]
        d.line(pts, fill=(196, 64, 76, 255), width=max(2, int(S * 0.005)))
    _ac(im, rb, int(bx - rb.width / 2), int(by - rb.height / 2))
    if needle_y is not None:
        d = _dr(im)
        nl = S * 0.24
        wob = math.sin(x.lt * 18) * 0.12
        for side, a0 in ((-1, 0.55 + wob), (1, 0.55 - wob)):
            ex = needle_x + side * math.cos(a0) * nl
            ey = needle_y - math.sin(a0) * nl
            d.line([(needle_x - side * S * 0.01, needle_y + S * 0.01), (ex, ey)], fill=(120, 84, 50, 255), width=max(2, int(S * 0.011)))
            d.line([(needle_x - side * S * 0.01, needle_y + S * 0.01), (ex, ey)], fill=(200, 160, 110, 255), width=max(1, int(S * 0.005)))
            rr = S * 0.014
            d.ellipse([int(ex - rr), int(ey - rr), int(ex + rr), int(ey + rr)], fill=(230, 190, 70, 255))
    line = ps[-1] if (i == n - 1 and len(ps) < n) else ps[i % len(ps)]
    ta = _out((lt - t_knit * 0.5) / 0.5) if lt > t_knit * 0.5 else 0.0
    if ta > 0:
        k_ = _k(line, "title")
        fs = min(_fit(line, k_, g["text_w"], g["text_h"]), int(S * 0.12))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(150, 34, 44), kind=k_, stroke=max(2, fs // 10),
              stroke_fill=(255, 246, 230), alpha=int(255 * ta))
    return _np(im)


SCENES.update({
    "跳格子": (5, "跳過來|一格一格長大|單腳站穩囉|跳到天堂格",
            "水泥地上的粉筆跳房子：小石頭丟進格子裡「咚」，照片從那一格跳出來變大，看完縮回去貼在格子上，"
            "格子越貼越多張（孩子、童年、成長、公園；字：一張一句，粉筆字）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 跳格子
def _hop_geo(W, H):
    """跳房子格子的位置。橫式：由左往右；直式／方形：由下往上。
    回傳每一格 (中心 x, 中心 y, 寬, 高, 字) 與天堂格（半圓）的位置、照片卡、字的位置。"""
    land = W >= H * 1.15
    S = min(W, H)
    if land:
        u = min(W * 0.88 / 6.8, H * 0.21)
        a0 = (W - u * 6.8) / 2
        mid = H * 0.5
    else:
        u = min(H * 0.86 / 6.8, W * 0.36)
        a0 = (H - u * 6.8) / 2
        mid = W * 0.5
    # 一欄一欄：(第幾欄, 上下/左右哪一邊 -1 0 1)
    order = [(0, 0), (1, 0), (2, 0), (3, -1), (3, 1), (4, 0), (5, -1), (5, 1)]
    cells = []
    for k, (col, side) in enumerate(order):
        a = a0 + u * (col + 0.5)
        b = side * u * 0.5
        if land:
            cells.append((a, mid + b, u, u, str(k + 1)))
        else:
            cells.append((mid + b, H - a, u, u, str(k + 1)))
    ea = a0 + u * 6.0
    if land:
        heaven = (ea, mid, u)                         # 半圓的直徑邊在 x = ea，往右凸
        card_c = (W * 0.5, H * 0.45)
        chh = H * 0.6
        cw = min(chh * 4 / 3, W * 0.56)
        text, tw, th = (W * 0.5, H * 0.9), W * 0.7, H * 0.1
    else:
        heaven = (mid, H - ea, u)                     # 往上凸
        cw = W * 0.74
        chh = min(cw * 4 / 3, H * 0.5)
        card_c = (W * 0.5, H * 0.42)
        text, tw, th = (W * 0.5, card_c[1] + chh / 2 + S * 0.13), W * 0.86, S * 0.12
    return dict(land=land, S=S, u=u, cells=cells, heaven=heaven, card_c=card_c, cw=int(cw), ch=int(chh),
                text=text, text_w=tw, text_h=th)


def _hop_chalk_layer(W, H, lines, width, col, seed):
    """粉筆線（RGBA）：每條線畫兩三次稍微偏一點，再用雜訊挖掉一些點，看起來粗粗的。"""
    rng = np.random.default_rng(seed)
    lay = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(lay)
    for pts in lines:
        for _ in range(2):
            j = [(float(px + rng.normal(0, width * 0.25)), float(py + rng.normal(0, width * 0.25))) for px, py in pts]
            d.line(j, fill=200, width=max(1, int(width)), joint="curve")
    a = np.asarray(lay).astype(np.float32)
    a *= 0.55 + 0.45 * (rng.random((H, W)) > 0.35)
    out = Image.new("RGBA", (W, H), col + (0,))
    out.putalpha(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)))
    return out


@lru_cache(maxsize=4)
def _hop_bg(W, H):
    """水泥地（灰色顆粒＋裂縫＋四周稍暗）＋白色粉筆格子、數字、天堂格；旁邊粉筆畫的太陽、星星、小花。"""
    g = _hop_geo(W, H)
    S, u = g["S"], g["u"]
    rng = np.random.default_rng(71)
    arr = np.empty((H, W, 3), np.float32)
    arr[:] = (122, 122, 126)
    sm = rng.normal(0, 1, (H // 6 + 2, W // 6 + 2)).astype(np.float32)
    sm = cv2.resize(cv2.GaussianBlur(sm, (0, 0), 2), (W, H))[:H, :W]
    arr += sm[..., None] * 7
    arr += rng.normal(0, 9, (H, W, 1)).astype(np.float32)
    spk = rng.random((H, W)) > 0.995
    arr[spk] = (190, 190, 192)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    vig = 1 - 0.32 * (((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / 2
    arr = np.clip(arr * vig[..., None], 0, 255).astype(np.uint8)
    im = Image.fromarray(arr).convert("RGBA")
    # 一條地磚縫
    d = ImageDraw.Draw(im)
    lw = max(1, int(S * 0.004))
    if g["land"]:
        d.line([(int(W * 0.03), int(H * 0.14)), (int(W * 0.97), int(H * 0.16))], fill=(92, 92, 96, 255), width=lw)
    else:
        d.line([(int(W * 0.12), int(H * 0.04)), (int(W * 0.14), int(H * 0.97))], fill=(92, 92, 96, 255), width=lw)
    # 格子
    lines = []
    for (cx, cy, cw_, ch_, _) in g["cells"]:
        x0, y0, x1, y1 = cx - cw_ / 2, cy - ch_ / 2, cx + cw_ / 2, cy + ch_ / 2
        lines.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)])
    hx, hy, hu = g["heaven"]
    arc = []
    for t in np.linspace(-math.pi / 2, math.pi / 2, 40):
        if g["land"]:
            arc.append((hx + math.cos(t) * hu * 0.95, hy + math.sin(t) * hu))
        else:
            arc.append((hx + math.sin(t) * hu, hy - math.cos(t) * hu * 0.95))
    lines.append(arc)
    # 太陽、星星（角落）
    sr = S * 0.06
    sx, sy = (W * 0.08, H * 0.13) if g["land"] else (W * 0.84, H * 0.06)
    sun = [(sx + math.cos(t) * sr, sy + math.sin(t) * sr) for t in np.linspace(0, 2 * math.pi, 30)]
    lines.append(sun)
    for k in range(8):
        a = k * math.pi / 4
        lines.append([(sx + math.cos(a) * sr * 1.3, sy + math.sin(a) * sr * 1.3),
                      (sx + math.cos(a) * sr * 1.75, sy + math.sin(a) * sr * 1.75)])
    stx, sty = (W * 0.92, H * 0.85) if g["land"] else (W * 0.14, H * 0.95)
    star = []
    for k in range(11):
        r = sr * (0.9 if k % 2 == 0 else 0.4)
        a = -math.pi / 2 + k * math.pi / 5
        star.append((stx + math.cos(a) * r, sty + math.sin(a) * r))
    im.alpha_composite(_hop_chalk_layer(W, H, lines, max(2, S * 0.008), (246, 246, 240), 72))
    col_sun = _hop_chalk_layer(W, H, [star], max(2, S * 0.008), (255, 214, 92), 73)
    im.alpha_composite(col_sun)
    # 數字（粉筆字）
    for (cx, cy, cw_, ch_, lab) in g["cells"]:
        fs = int(u * 0.42)
        _chalk_text(im, (cx - fs * 0.16, cy), lab, fs, (250, 250, 244), alpha=190)
    fs = int(u * 0.34)
    tx_ = hx + (hu * 0.45 if g["land"] else 0)
    ty_ = hy - (0 if g["land"] else hu * 0.45)
    _chalk_text(im, (tx_ - fs * 0.5, ty_), "天", fs, (255, 226, 120), alpha=210)
    return im


@lru_cache(maxsize=8)
def _hop_stone(r):
    """小石頭（RGBA，扁扁的灰色鵝卵石，有一點亮面）。"""
    r = max(3, int(r))
    w, h = int(r * 2.4), int(r * 1.8)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = (xx - w / 2) / (w / 2 - 1), (yy - h / 2) / (h / 2 - 1)
    rr = dx * dx + dy * dy
    a = np.clip((1 - rr) * 6, 0, 1)
    sh = np.clip(1.15 - 0.45 * (dx * 0.6 + dy) - 0.2 * rr, 0.45, 1.35)
    base = np.array([150, 140, 128], np.float32)
    rgb = np.clip(base[None, None] * sh[..., None], 0, 255)
    out = np.dstack([rgb, a * 255]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


_HOP_THUMB: dict = {}


def _hop_thumb(x, i, s, ang):
    """貼在格子裡的小照片（白邊、斜一點）。"""
    key = (x.m(i), int(s), round(ang, 1))
    hit = _HOP_THUMB.get(key)
    if hit is None or _is_video(x.m(i)):
        b = max(2, int(s * 0.06))
        card = _card_img(x.img(i, int(s) - 2 * b, int(s) - 2 * b), b)
        hit = card.rotate(ang, expand=True, resample=Image.BILINEAR)
        if len(_HOP_THUMB) > 40:
            _HOP_THUMB.clear()
        _HOP_THUMB[key] = hit
    return hit


def _hop_targets(n):
    if n <= 1:
        return [0]
    return [int(round(k * 7 / (n - 1))) for k in range(n)]


@_sc("跳格子")
def _hop_scene(x: Ctx):
    """每張：小石頭拋過來落在第幾格（彈一下），照片從那一格跳出來變大（白邊相片），看一陣子，
    最後縮回那一格貼好；格子裡越貼越多張。字是粉筆字。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["跳格子"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _hop_geo(W, H)
    S, u = g["S"], g["u"]
    tg = _hop_targets(n)
    im = _hop_bg(W, H).copy()
    # 已經跳過的格子：貼小照片
    for k in range(i):
        cx, cy, _, _, _ = g["cells"][tg[k]]
        ang = ((zlib.crc32(f"{k}".encode()) % 13) - 6) * 1.0
        th = _hop_thumb(x, k, u * 0.8, ang)
        _ac(im, th, int(cx - th.width / 2), int(cy - th.height / 2))
    cx, cy, _, _, _ = g["cells"][tg[i]]
    t_fly, t_pop = min(0.6, seg * 0.18), min(0.45, seg * 0.14)
    t_back = min(0.4, seg * 0.12) if i < n - 1 else 0.0
    # 小石頭：從畫面外拋過來（拋物線，越高越大），落地彈一下，之後留在格子角落
    sr = S * 0.022
    stone = _hop_stone(sr)
    if g["land"]:
        sx0, sy0 = W * 0.5, H * 1.08
    else:
        sx0, sy0 = W * 1.08, H * 0.75
    ex, ey = cx + u * 0.28, cy + u * 0.3
    if lt < t_fly:
        p = lt / t_fly
        px = sx0 + (ex - sx0) * p
        py = sy0 + (ey - sy0) * p - math.sin(math.pi * p) * S * 0.35
        sc_ = 1 + 0.8 * math.sin(math.pi * p)
        st = stone.resize((max(2, int(stone.width * sc_)), max(2, int(stone.height * sc_))), Image.BILINEAR)
        # 影子在地上（直線）
        shx, shy = sx0 + (ex - sx0) * p, sy0 + (ey - sy0) * p
        d = _dr(im)
        rr = sr * (1.1 - 0.4 * math.sin(math.pi * p))
        d.ellipse([int(shx - rr), int(shy - rr * 0.5 + sr * 0.6), int(shx + rr), int(shy + rr * 0.5 + sr * 0.6)],
                  fill=(40, 40, 44, 90))
        _ac(im, st, int(px - st.width / 2), int(py - st.height / 2))
    else:
        bounce = abs(math.sin((lt - t_fly) * 14)) * max(0.0, 1 - (lt - t_fly) / 0.35) * S * 0.02
        d = _dr(im)
        d.ellipse([int(ex - sr * 1.1), int(ey + sr * 0.3), int(ex + sr * 1.1), int(ey + sr * 0.95)], fill=(40, 40, 44, 90))
        _ac(im, stone, int(ex - stone.width / 2), int(ey - stone.height / 2 - bounce))
    # 粉筆字（先畫，照片縮回去的時候會蓋在字上面）
    line = ps[-1] if (i == n - 1 and len(ps) < n) else ps[i % len(ps)]
    ta = _out((lt - t_fly - t_pop) / 0.5) if lt > t_fly + t_pop else 0.0
    if t_back and lt > seg - t_back:
        ta *= max(0.0, 1 - (lt - (seg - t_back)) / t_back)
    if ta > 0:
        k_ = "hand"
        fs = min(_fit(line, k_, g["text_w"], g["text_h"]), int(S * 0.11))
        tx, ty = g["text"]
        f = _font(k_, fs)
        l_, t_, r_, b_ = ImageDraw.Draw(Image.new("L", (4, 4))).textbbox((0, 0), line, font=f, anchor="lm")
        # 字底下一塊深色，粉筆字才看得清楚
        pad = fs * 0.35
        bw, bh = (r_ - l_) + pad * 2, (b_ - t_) + pad
        d = _dr(im)
        d.rounded_rectangle([int(tx - bw / 2), int(ty - bh / 2), int(tx + bw / 2), int(ty + bh / 2)],
                            radius=int(bh * 0.3), fill=(40, 40, 46, int(150 * ta)))
        _chalk_text(im, (tx - (r_ - l_) / 2 - l_, ty), line, fs, (255, 252, 236), alpha=int(255 * ta))
    # 照片：從格子跳出來 → 中間 → 最後縮回格子
    if lt >= t_fly:
        ccx, ccy = g["card_c"]
        cw, ch = g["cw"], g["ch"]
        ang = -3.0 if i % 2 == 0 else 3.0
        if lt < t_fly + t_pop:
            p = (lt - t_fly) / t_pop
            k = _back(p, 1.4)
        elif t_back and lt > seg - t_back:
            p = (lt - (seg - t_back)) / t_back
            k = 1 - _e(p)
        else:
            k = 1.0
        small = u * 0.8 / max(cw, ch)
        s = small + (1 - small) * max(0.0, k)
        px = cx + (ccx - cx) * min(1.0, k)
        py = cy + (ccy - cy) * min(1.0, k)
        b = max(3, int(S * 0.016))
        if k >= 0.999:
            card = _card_img(x.img(i, cw - 2 * b, ch - 2 * b), b)
            _drop(im, card, px, py + math.sin(x.lt * 1.6) * S * 0.004, ang, shadow=0.55)
        else:
            w_, h_ = max(8, int(cw * s)), max(8, int(ch * s))
            bb = max(2, int(b * s))
            card = _card_img(x.img(i, max(2, w_ - 2 * bb), max(2, h_ - 2 * bb)), bb)
            rc = card.rotate(ang * min(1.0, k), expand=True, resample=Image.BILINEAR)
            shd = Image.new("RGBA", rc.size, (0, 0, 0, 0))
            shd.putalpha(rc.getchannel("A").point(lambda v: v * 0.35))
            off = int(S * 0.025 * max(0.0, k))
            _ac(im, shd, int(px - rc.width / 2 + off * 0.4), int(py - rc.height / 2 + off))
            _ac(im, rc, int(px - rc.width / 2), int(py - rc.height / 2))
    return _np(im)


SCENES.update({
    "溜冰場": (5, "滑進冬天|一圈又一圈|冰上的笑聲|寒冷也很溫暖",
            "俯看溜冰場：冰刀在冰上畫出一圈圓、愛心、圓角框，冰屑跟著噴，畫完框裡結霜的照片慢慢變清楚，"
            "看完又結霜換下一張；冰上留下一道道刻痕（冬天、旅行、孩子、約會；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 溜冰場
def _ice_geo(W, H):
    land = W >= H * 1.15
    S = min(W, H)
    if land:
        ph = H * 0.6
        pw = min(ph * 4 / 3, W * 0.6)
        c = (W * 0.5, H * 0.44)
        text, tw, th = (W * 0.5, H * 0.875), W * 0.7, H * 0.1
    else:
        pw = W * 0.8
        ph = min(pw * 1.1, H * 0.5)
        c = (W * 0.5, H * 0.42)
        text, tw, th = (W * 0.5, c[1] + ph / 2 + S * 0.15), W * 0.86, S * 0.12
    return dict(land=land, S=S, pw=int(pw), ph=int(ph), c=c, text=text, text_w=tw, text_h=th)


def _ice_path(kind, pw, ph, n=180):
    """冰刀走的路（以照片框中心為 0,0）：0 圓角框、1 愛心、2 橢圓。從下面中間開始順時針。"""
    pts = []
    if kind == 1:
        s = min(pw / 2.2, ph * 0.5)                  # 愛心寬 ≈ 2.16s、高 ≈ 1.87s
        for k in range(n + 1):
            u = math.pi + k / n * 2 * math.pi
            hx = 16 * math.sin(u) ** 3
            hy = -(13 * math.cos(u) - 5 * math.cos(2 * u) - 2 * math.cos(3 * u) - math.cos(4 * u))
            pts.append((hx * s / 16 * 1.08, (hy - 2.5) * s / 15.5))
    elif kind == 2:
        for k in range(n + 1):
            u = math.pi / 2 + k / n * 2 * math.pi
            pts.append((math.cos(u) * pw * 0.5, math.sin(u) * ph * 0.5))
    else:
        r = min(pw, ph) * 0.16
        hw, hh = pw / 2 - r, ph / 2 - r
        # 圓角矩形：分 4 邊 4 角，依長度平均取點
        segs = []
        for (ax, ay, bx, by, cx_, cy_, a0) in ((0, hh + r, -hw, hh + r, -hw, hh, math.pi / 2),
                                              (-hw - r, hh, -hw - r, -hh, -hw, -hh, math.pi),
                                              (-hw, -hh - r, hw, -hh - r, hw, -hh, 1.5 * math.pi),
                                              (hw + r, -hh, hw + r, hh, hw, hh, 0.0),
                                              (hw, hh + r, 0, hh + r, None, None, None)):
            segs.append(("l", ax, ay, bx, by))
            if cx_ is not None:
                segs.append(("a", cx_, cy_, a0))
        raw = []
        for sg in segs:
            if sg[0] == "l":
                _, ax, ay, bx, by = sg
                for t in np.linspace(0, 1, 30, endpoint=False):
                    raw.append((ax + (bx - ax) * t, ay + (by - ay) * t))
            else:
                _, cx_, cy_, a0 = sg
                for t in np.linspace(0, math.pi / 2, 12, endpoint=False):
                    raw.append((cx_ + math.cos(a0 + t) * r, cy_ + math.sin(a0 + t) * r))
        raw.append(raw[0])
        a = np.array(raw, np.float32)
        d = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(a, axis=0).T))])
        tt = np.linspace(0, d[-1], n + 1)
        pts = list(zip(np.interp(tt, d, a[:, 0]), np.interp(tt, d, a[:, 1])))
    return pts


@lru_cache(maxsize=12)
def _ice_mask(kind, pw, ph):
    """照片框形狀的遮罩（L，pw×ph），邊緣稍微柔一點。"""
    m = Image.new("L", (pw, ph), 0)
    pts = [(x + pw / 2, y + ph / 2) for x, y in _ice_path(kind, pw, ph, 120)]
    ImageDraw.Draw(m).polygon(pts, fill=255)
    return m.filter(ImageFilter.GaussianBlur(max(1, min(pw, ph) * 0.004)))


@lru_cache(maxsize=4)
def _ice_bg(W, H):
    """冰面：淡藍白、很多細細的冰刀刮痕、中線紅色和兩個圓（淡淡的在冰下）、四周深藍色的圍板。"""
    g = _ice_geo(W, H)
    S = g["S"]
    rng = np.random.default_rng(81)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    arr = np.empty((H, W, 3), np.float32)
    arr[:] = (226, 238, 246)
    sm = rng.normal(0, 1, (H // 8 + 2, W // 8 + 2)).astype(np.float32)
    sm = cv2.resize(cv2.GaussianBlur(sm, (0, 0), 2.5), (W, H))[:H, :W]
    arr += sm[..., None] * np.array([6, 4, 2], np.float32)
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    # 冰下的線（紅中線＋藍線＋中圈），很淡
    lw = max(2, int(S * 0.012))
    if g["land"]:
        d.line([(W // 2, 0), (W // 2, H)], fill=(214, 70, 76, 70), width=lw)
        for xb in (int(W * 0.2), int(W * 0.8)):
            d.line([(xb, 0), (xb, H)], fill=(60, 110, 200, 55), width=lw)
    else:
        d.line([(0, H // 2), (W, H // 2)], fill=(214, 70, 76, 70), width=lw)
        for yb in (int(H * 0.2), int(H * 0.8)):
            d.line([(0, yb), (W, yb)], fill=(60, 110, 200, 55), width=lw)
    cr = int(S * 0.36)
    d.ellipse([W // 2 - cr, H // 2 - cr, W // 2 + cr, H // 2 + cr], outline=(60, 110, 200, 50), width=max(1, lw // 2))
    lay = lay.filter(ImageFilter.GaussianBlur(max(1, S * 0.003)))
    im.alpha_composite(lay)
    # 刮痕：很多淡淡的弧線
    sc = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(sc)
    for _ in range(140):
        cx_, cy_ = rng.uniform(-0.2, 1.2) * W, rng.uniform(-0.2, 1.2) * H
        rr = rng.uniform(0.2, 0.9) * S
        a0 = rng.uniform(0, 360)
        box = [int(cx_ - rr), int(cy_ - rr), int(cx_ + rr), int(cy_ + rr)]
        col = (255, 255, 255, int(rng.uniform(40, 110))) if rng.random() < 0.6 else (150, 170, 190, int(rng.uniform(25, 60)))
        d.arc(box, a0, a0 + rng.uniform(15, 70), fill=col, width=1)
    im.alpha_composite(sc)
    # 圍板（四周深藍色，裡面一條白線＋一點陰影）
    bd = max(6, int(S * 0.035))
    rr = int(S * 0.12)
    frame = Image.new("L", (W, H), 255)
    ImageDraw.Draw(frame).rounded_rectangle([bd, bd, W - 1 - bd, H - 1 - bd], radius=rr, fill=0)
    sh = frame.filter(ImageFilter.GaussianBlur(max(2, S * 0.02))).point(lambda v: int(v * 0.35))
    shl = Image.new("RGBA", (W, H), (30, 50, 80, 0))
    shl.putalpha(sh)
    im.alpha_composite(shl)
    board = Image.new("RGBA", (W, H), (28, 62, 128, 0))
    board.putalpha(frame)
    im.alpha_composite(board)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([bd, bd, W - 1 - bd, H - 1 - bd], radius=rr, outline=(250, 214, 80, 255), width=max(2, int(S * 0.006)))
    return im


_ICE_CACHE: dict = {}


def _ice_photo(x, i, pw, ph):
    """(清楚的照片, 結霜的照片)。結霜 = 模糊＋偏藍白。"""
    key = (x.m(i), pw, ph)
    hit = _ICE_CACHE.get(key)
    if hit is None or _is_video(x.m(i)):
        a = x.img(i, pw, ph)
        sm = cv2.resize(a, (max(2, pw // 8), max(2, ph // 8)), interpolation=cv2.INTER_AREA)
        bl = cv2.resize(cv2.GaussianBlur(sm, (0, 0), 1.6), (pw, ph), interpolation=cv2.INTER_LINEAR).astype(np.float32)
        fr = np.clip(bl * 0.45 + np.array([222, 236, 246], np.float32) * 0.55, 0, 255).astype(np.uint8)
        hit = (a, fr)
        if len(_ICE_CACHE) > 24:
            _ICE_CACHE.clear()
        _ICE_CACHE[key] = hit
    return hit


def _ice_trail(d, pts, w, alpha=1.0):
    """冰刀刻痕：外面一條白、中間一條細的藍灰（刻下去的溝）。"""
    if len(pts) < 2:
        return
    o = max(1, int(w * 0.35))
    d.line([(px + o * 0.5, py + o) for px, py in pts], fill=(70, 100, 140, int(110 * alpha)), width=max(2, int(w * 1.2)), joint="curve")
    d.line(pts, fill=(255, 255, 255, int(245 * alpha)), width=max(2, int(w)), joint="curve")
    d.line(pts, fill=(104, 136, 176, int(235 * alpha)), width=max(1, int(w * 0.4)), joint="curve")


@_sc("溜冰場")
def _ice_scene(x: Ctx):
    """每張：冰刀從框的下面中間出發繞一圈（圓角框／愛心／橢圓輪流）畫出刻痕、冰屑噴出來，
    框裡結霜的照片在畫完時慢慢變清楚；最後 0.4 秒又結霜。之前畫過的刻痕淡淡留在冰上。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["溜冰場"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _ice_geo(W, H)
    S, pw, ph = g["S"], g["pw"], g["ph"]
    cx, cy = g["c"]
    im = _ice_bg(W, H).copy()
    kinds = (0, 1, 2)
    kind = kinds[i % 3]
    t_draw = min(1.6, seg * 0.42)
    t_clear = min(0.6, seg * 0.16)
    t_frost = min(0.4, seg * 0.12) if i < n - 1 else 0.0
    tw = max(2, S * 0.009)
    d = _dr(im)
    # 以前的刻痕（淡淡的，位置稍微錯開）
    for k in range(max(0, i - 3), i):
        ok = kinds[k % 3]
        off = ((k * 37) % 9 - 4) * S * 0.006
        pp = [(cx + px * 1.04 + off, cy + py * 1.04 - off) for px, py in _ice_path(ok, pw, ph, 90)]
        _ice_trail(d, pp, tw * 0.8, 0.35)
    # 照片（形狀遮罩）：結霜 → 清楚 → 結霜
    photo, frost = _ice_photo(x, i, pw, ph)
    if lt < t_draw:
        k_clear, a_in = 0.0, _e(lt / t_draw)
    elif t_frost and lt > seg - t_frost:
        p = (lt - (seg - t_frost)) / t_frost
        k_clear, a_in = 1 - _e(p * 1.6), 1 - _e(max(0.0, p * 1.6 - 0.6) / 1.0)
    else:
        k_clear, a_in = _e((lt - t_draw) / t_clear), 1.0
    if a_in > 0.01:
        pic = frost if k_clear <= 0 else (photo if k_clear >= 1 else
                                          (frost.astype(np.float32) * (1 - k_clear) + photo.astype(np.float32) * k_clear).astype(np.uint8))
        lay = Image.fromarray(pic).convert("RGBA")
        m = _ice_mask(kind, pw, ph)
        if a_in < 0.999:
            m = m.point(lambda v: int(v * a_in))
        lay.putalpha(m)
        # 冰面反光：一條斜斜的淡白光
        _ac(im, lay, int(cx - pw / 2), int(cy - ph / 2))
    d = _dr(im)
    path = [(cx + px, cy + py) for px, py in _ice_path(kind, pw, ph)]
    if lt < t_draw:
        p = _e(lt / t_draw) if lt > 0 else 0.0
        m_ = max(2, int(len(path) * p))
        _ice_trail(d, path[:m_], tw)
        hx, hy = path[m_ - 1]
        px0, py0 = path[max(0, m_ - 4)]
        ang = math.atan2(hy - py0, hx - px0)
        # 冰屑：往後面兩側噴出去的小白點
        rng = np.random.default_rng(int(lt * 60) + i * 997)
        for _ in range(26):
            back = rng.uniform(0.2, 1.0) * S * 0.06
            side = rng.normal(0, 1) * S * 0.022
            sx = hx - math.cos(ang) * back - math.sin(ang) * side
            sy = hy - math.sin(ang) * back + math.cos(ang) * side
            rr = rng.uniform(0.6, 1.8) * S * 0.003
            d.ellipse([int(sx - rr), int(sy - rr), int(sx + rr) + 1, int(sy + rr) + 1], fill=(255, 255, 255, int(rng.uniform(140, 240))))
        # 冰刀（小小的銀色刀片＋亮光）
        gl = _glow_sprite(S * 0.06, (255, 255, 255))
        _ac(im, gl, int(hx - gl.width / 2), int(hy - gl.height / 2))
        bl = S * 0.07
        d = _dr(im)
        d.line([(hx - math.cos(ang) * bl * 0.3, hy - math.sin(ang) * bl * 0.3), (hx + math.cos(ang) * bl * 0.7, hy + math.sin(ang) * bl * 0.7)],
               fill=(70, 80, 96, 255), width=max(2, int(S * 0.01)))
        d.line([(hx - math.cos(ang) * bl * 0.3, hy - math.sin(ang) * bl * 0.3), (hx + math.cos(ang) * bl * 0.7, hy + math.sin(ang) * bl * 0.7)],
               fill=(230, 236, 244, 255), width=max(1, int(S * 0.003)))
    else:
        fa = 1.0 if not (t_frost and lt > seg - t_frost) else 1 - 0.65 * _e((lt - (seg - t_frost)) / t_frost)
        _ice_trail(d, path, tw, fa)
        # 畫完一圈時一圈亮光閃過
        if lt < t_draw + 0.5:
            fl = 1 - (lt - t_draw) / 0.5
            _ice_trail(d, path, tw * 2.4, 0.35 * fl)
    # 字（白字藍邊，像刻在冰上）
    line = ps[-1] if (i == n - 1 and len(ps) < n) else ps[i % len(ps)]
    ta = _out((lt - t_draw) / 0.5) if lt > t_draw else 0.0
    if t_frost and lt > seg - t_frost:
        ta *= max(0.0, 1 - (lt - (seg - t_frost)) / t_frost)
    if ta > 0:
        k_ = _k(line, "title")
        fs = min(_fit(line, k_, g["text_w"], g["text_h"]), int(S * 0.11))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(255, 255, 255), kind=k_, stroke=max(2, fs // 9),
              stroke_fill=(36, 82, 150), alpha=int(255 * ta))
    return _np(im)


SCENES.update({
    "雪地足跡": (5, "踩著雪來看你|一步一個腳印|冬天的足跡|走過的路都是回憶",
             "下雪的雪地，一串腳印一步一步走過來，走到的地方雪被撥開露出照片，看完又下雪蓋起來，"
             "下一串腳印從另一邊走來（冬天、旅行、散步、回憶；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 雪地足跡
def _snw_geo(W, H):
    land = W >= H * 1.15
    S = min(W, H)
    if land:
        ch = H * 0.56
        cw = min(ch * 4 / 3, W * 0.52)
        c = (W * 0.56, H * 0.4)
        text, tw, th = (W * 0.56, H * 0.86), W * 0.6, H * 0.1
    else:
        cw = W * 0.76
        ch = min(cw * 1.2, H * 0.46)
        c = (W * 0.5, H * 0.36)
        text, tw, th = (W * 0.5, c[1] + ch / 2 + S * 0.12), W * 0.86, S * 0.11
    return dict(land=land, S=S, cw=int(cw), ch=int(ch), c=c, text=text, text_w=tw, text_h=th)


@lru_cache(maxsize=4)
def _snw_bg(W, H):
    """雪地：白裡帶一點藍的起伏（大塊柔和明暗）、細細的亮晶晶、遠處一排淡淡的樹影。"""
    S = min(W, H)
    rng = np.random.default_rng(91)
    sm = rng.normal(0, 1, (H // 24 + 3, W // 24 + 3)).astype(np.float32)
    sm = cv2.resize(cv2.GaussianBlur(sm, (0, 0), 1.6), (W, H), interpolation=cv2.INTER_CUBIC)[:H, :W]
    gy, gx = np.gradient(sm)
    light = np.clip(0.5 + (-gx - gy) * 6, 0, 1)                   # 左上來的光
    arr = np.empty((H, W, 3), np.float32)
    lo, hi = np.array([196, 212, 236], np.float32), np.array([252, 253, 255], np.float32)
    arr[:] = lo + (hi - lo) * (0.55 + 0.45 * light[..., None])
    yy = np.arange(H, dtype=np.float32)[:, None, None] / H
    arr *= (0.94 + 0.06 * yy)
    spk = rng.random((H, W)) > 0.9975
    arr[spk] = (255, 255, 255)
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")
    # 細小亮點（十字光）
    d = ImageDraw.Draw(im)
    for _ in range(int(W * H / 9000)):
        x0, y0 = rng.uniform(0, W), rng.uniform(0, H)
        r = rng.uniform(1, 2.5) * S / 720
        d.line([(x0 - r * 2, y0), (x0 + r * 2, y0)], fill=(255, 255, 255, 255), width=1)
        d.line([(x0, y0 - r * 2), (x0, y0 + r * 2)], fill=(255, 255, 255, 255), width=1)
    return im


@lru_cache(maxsize=64)
def _snw_print(L, ang10, left):
    """一個靴子腳印（RGBA）：前掌橢圓＋後跟，裡面淡藍灰、邊緣深一點（被踩下去的雪），轉到走的方向。"""
    L = max(6, int(L))
    w = int(L * 0.42)
    m = Image.new("L", (w * 2, L * 2), 0)
    d = ImageDraw.Draw(m)
    ox, oy = w // 2, L // 2
    d.ellipse([ox, oy, ox + w, oy + int(L * 0.62)], fill=255)
    d.ellipse([ox + int(w * 0.1), oy + int(L * 0.66), ox + int(w * 0.9), oy + L], fill=255)
    m = m.filter(ImageFilter.GaussianBlur(max(1, L * 0.04)))
    a = np.asarray(m).astype(np.float32) / 255
    edge = np.clip(a * (1 - a) * 4, 0, 1)
    rgb = np.zeros(a.shape + (3,), np.float32)
    rgb[:] = (150, 170, 204)
    rgb = rgb * (1 - edge[..., None] * 0.35)
    out = np.dstack([rgb, np.clip(a * 170 + edge * 60, 0, 255)]).astype(np.uint8)
    im = Image.fromarray(out, "RGBA")
    if left:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    return im.rotate(-ang10 * 10 - 90, expand=True, resample=Image.BILINEAR)


def _snw_path(g, W, H, i):
    """第 i 串腳印走的路（起點在畫面邊、終點在照片下面），中間彎一下。回傳 20 個點。"""
    cx, cy = g["c"]
    end = (cx + (-1 if i % 2 == 0 else 1) * g["cw"] * 0.12, cy + g["ch"] / 2 + g["S"] * 0.06)
    if g["land"]:
        start = (-W * 0.05, H * (0.95 if i % 2 == 0 else 0.25))
        if i % 2:
            start = (W * 1.05, H * 0.95)
    else:
        start = (W * (0.15 if i % 2 == 0 else 0.85), H * 1.04)
    pts = []
    for k in range(20):
        t = k / 19
        x = start[0] + (end[0] - start[0]) * t + math.sin(t * math.pi * 1.5 + i) * g["S"] * 0.08 * (1 - t)
        y = start[1] + (end[1] - start[1]) * (t ** 0.85)
        pts.append((x, y))
    return pts


def _snw_steps(g, W, H, i):
    """沿著路每隔一步放一個腳印（左右交錯）：[(x, y, 角度×10, 是不是左腳)]。"""
    pts = _snw_path(g, W, H, i)
    a = np.array(pts, np.float32)
    dd = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(a, axis=0).T))])
    step = g["S"] * 0.09
    out = []
    s_ = step * 0.5
    k = 0
    while s_ < dd[-1]:
        x = float(np.interp(s_, dd, a[:, 0]))
        y = float(np.interp(s_, dd, a[:, 1]))
        x2 = float(np.interp(min(dd[-1], s_ + 2), dd, a[:, 0]))
        y2 = float(np.interp(min(dd[-1], s_ + 2), dd, a[:, 1]))
        ang = math.atan2(y2 - y, x2 - x)
        side = -1 if k % 2 == 0 else 1
        off = g["S"] * 0.026 * side
        out.append((x - math.sin(ang) * off, y + math.cos(ang) * off, int(round(math.degrees(ang) / 10)), side < 0))
        s_ += step
        k += 1
    return out


@_sc("雪地足跡")
def _snw_scene(x: Ctx):
    """每張：一串腳印一步一步走到照片下面 → 照片上的雪被撥開（雪花往上飛）→ 看照片 → 最後又下雪蓋起來。
    以前的腳印淡淡留著；整段一直飄小雪。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["雪地足跡"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _snw_geo(W, H)
    S, cw, ch = g["S"], g["cw"], g["ch"]
    cx, cy = g["c"]
    im = _snw_bg(W, H).copy()
    L = S * 0.075
    # 以前的腳印（越舊越淡）
    for k in range(max(0, i - 2), i):
        fade = 0.25 if k < i - 1 else 0.45
        for (sx, sy, a10, left) in _snw_steps(g, W, H, k):
            pr = _snw_print(L, a10, left)
            if fade < 1:
                pr = pr.copy()
                pr.putalpha(pr.getchannel("A").point(lambda v, f=fade: int(v * f)))
            _ac(im, pr, int(sx - pr.width / 2), int(sy - pr.height / 2))
    t_walk = min(1.8, seg * 0.45)
    t_open = min(0.6, seg * 0.16)
    t_cover = min(0.45, seg * 0.13) if i < n - 1 else 0.0
    steps = _snw_steps(g, W, H, i)
    shown = len(steps) if lt >= t_walk else int(len(steps) * lt / t_walk) + (1 if lt > 0 else 0)
    for (sx, sy, a10, left) in steps[:shown]:
        pr = _snw_print(L, a10, left)
        _ac(im, pr, int(sx - pr.width / 2), int(sy - pr.height / 2))
    # 照片：雪下面若隱若現 → 撥開 → 再蓋起來
    if lt < t_walk:
        snow = 1.0 - 0.15 * _e(lt / t_walk)
    elif t_cover and lt > seg - t_cover:
        snow = _e((lt - (seg - t_cover)) / t_cover)
    else:
        snow = 1 - _e((lt - t_walk) / t_open) * 1.0
    b = max(3, int(S * 0.014))
    card = _card_img(x.img(i, cw - 2 * b, ch - 2 * b), b)
    if snow > 0.001:
        arr = np.asarray(card).astype(np.float32)
        hh, ww = arr.shape[:2]
        rng = np.random.default_rng(i * 31 + 5)
        nz = rng.random((max(2, hh // 24), max(2, ww // 24))).astype(np.float32)
        nz = cv2.GaussianBlur(cv2.resize(nz, (ww, hh), interpolation=cv2.INTER_CUBIC), (0, 0), max(1, S * 0.01))
        # 雪從中間往邊緣撥開：邊緣的雪最後才不見；全蓋住時照片還隱約看得到
        yy, xx = np.mgrid[0:hh, 0:ww].astype(np.float32)
        rad = np.maximum(abs(xx / ww - 0.5), abs(yy / hh - 0.5)) * 2
        cov = np.clip((snow * 1.6 - (1 - rad) * 0.6 - nz * 0.4) * 2.2, 0, 1) * 0.88
        sm = cv2.resize(arr[..., :3], (max(2, ww // 10), max(2, hh // 10)), interpolation=cv2.INTER_AREA)
        bl = cv2.resize(cv2.GaussianBlur(sm, (0, 0), 1.5), (ww, hh), interpolation=cv2.INTER_LINEAR)
        tex = (nz[..., None] - 0.5) * 18
        snowc = np.array([238, 244, 254], np.float32) * 0.72 + bl * 0.28 + tex
        arr[..., :3] = arr[..., :3] * (1 - cov[..., None]) + snowc * cov[..., None]
        card = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
    ang = -2.0 if i % 2 == 0 else 2.0
    _drop(im, card, cx, cy, ang, shadow=0.3 * (1 - snow * 0.8))
    d = _dr(im)
    # 撥開的時候雪花往上飛
    if t_walk <= lt < t_walk + t_open + 0.3:
        p = (lt - t_walk) / (t_open + 0.3)
        rng = np.random.default_rng(i * 7 + 1)
        for _ in range(40):
            px = cx + rng.uniform(-0.5, 0.5) * cw
            py = cy + rng.uniform(-0.5, 0.5) * ch - p * rng.uniform(0.1, 0.35) * S
            px += rng.normal(0, 1) * p * S * 0.05
            rr = rng.uniform(1.5, 4) * S / 720
            d.ellipse([int(px - rr), int(py - rr), int(px + rr) + 1, int(py + rr) + 1], fill=(255, 255, 255, int(230 * (1 - p))))
    # 一直飄的小雪
    rng = np.random.default_rng(97)
    for _ in range(int(60 * max(W, H) / 1280)):
        x0, y0 = rng.uniform(0, W), rng.uniform(0, H)
        sp = rng.uniform(0.04, 0.1) * H
        rr = rng.uniform(1.2, 3.2) * S / 720
        px = (x0 + math.sin(x.lt * 1.3 + x0) * S * 0.02) % W
        py = (y0 + x.lt * sp) % H
        d.ellipse([int(px - rr), int(py - rr), int(px + rr) + 1, int(py + rr) + 1], fill=(255, 255, 255, 210))
    # 字（深藍字白邊）
    line = ps[-1] if (i == n - 1 and len(ps) < n) else ps[i % len(ps)]
    ta = _out((lt - t_walk) / 0.5) if lt > t_walk else 0.0
    if t_cover and lt > seg - t_cover:
        ta *= max(0.0, 1 - (lt - (seg - t_cover)) / t_cover)
    if ta > 0:
        k_ = _k(line, "title")
        fs = min(_fit(line, k_, g["text_w"], g["text_h"]), int(S * 0.11))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.03), line, fs, fill=(40, 70, 128), kind=k_, stroke=max(2, fs // 10),
              stroke_fill=(255, 255, 255), alpha=int(255 * ta))
    return _np(im)


SCENES.update({
    "極光之夜": (5, "抬頭看見極光|願望都會實現|最美的夜空|和你一起看過的光",
             "雪山湖邊的夜空，綠色紫色的極光像布簾一樣飄動，照片在極光裡慢慢亮起來，湖面倒映著極光和照片，"
             "偶爾有流星劃過（冬天、旅行、星空、許願、想念；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 極光之夜
def _aur_geo(W, H):
    land = W >= H * 1.15
    S = min(W, H)
    if land:
        hz = int(H * 0.74)
        ch = H * 0.48
        cw = min(ch * 4 / 3, W * 0.5)
        c = (W * 0.5, H * 0.37)
        text, tw, th = (W * 0.5, H * 0.875), W * 0.62, H * 0.1
    else:
        hz = int(H * 0.7)
        cw = W * 0.66
        ch = min(cw * 1.1, H * 0.34)
        c = (W * 0.5, H * 0.4)
        text, tw, th = (W * 0.5, H * 0.84), W * 0.86, S * 0.11
    return dict(land=land, S=S, hz=hz, cw=int(cw), ch=int(ch), c=c, text=text, text_w=tw, text_h=th)


@lru_cache(maxsize=4)
def _aur_bg(W, H):
    """夜空（深藍→地平線藍綠）、星星、兩層雪山剪影（山頂有雪）、湖邊松樹。只畫地平線以上（湖面用倒影）。"""
    g = _aur_geo(W, H)
    S, hz = g["S"], g["hz"]
    rng = np.random.default_rng(611)
    yy = np.linspace(0, 1, hz, dtype=np.float32)[:, None]
    top, mid, low = np.array([6, 10, 30], np.float32), np.array([12, 28, 64], np.float32), np.array([28, 70, 96], np.float32)
    k1 = np.clip(yy / 0.6, 0, 1)[..., None]
    k2 = np.clip((yy - 0.6) / 0.4, 0, 1)[..., None]
    sky = top * (1 - k1) + mid * k1
    sky = sky * (1 - k2) + low * k2
    arr = np.repeat(sky, W, axis=1)
    # 星星
    n = int(W * hz / 1400)
    sx, sy = rng.integers(0, W, n), (rng.random(n) ** 1.4 * hz * 0.85).astype(int)
    br = rng.uniform(90, 255, n)
    arr[sy, sx] = np.maximum(arr[sy, sx], br[:, None])
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    for _ in range(max(4, int(W * hz / 60000))):                     # 幾顆比較亮的星
        x0, y0 = rng.uniform(0, W), rng.uniform(0, hz * 0.6)
        r = rng.uniform(1.0, 1.8) * S / 720
        d.ellipse([int(x0 - r), int(y0 - r), int(x0 + r) + 1, int(y0 + r) + 1], fill=(255, 255, 240, 255))
    # 遠山（淡）和近山（深），山頂有雪
    for layer, (amp, base, col, snowc) in enumerate((
            (0.2, 0.16, (34, 52, 84), (150, 175, 210)), (0.13, 0.07, (14, 24, 44), (110, 135, 175)))):
        xs = np.arange(W, dtype=np.float32)
        ph = rng.uniform(0, 6.28, 3)
        prof = (np.sin(xs / W * 7.0 + ph[0]) * 0.5 + np.sin(xs / W * 13.0 + ph[1]) * 0.3
                + np.sin(xs / W * 29.0 + ph[2]) * 0.12)
        prof = np.abs(prof) ** 0.8                                    # 山峰尖一點
        top_y = hz - (base + amp * prof / max(1e-3, prof.max())) * H
        m = Image.new("L", (W, hz), 0)
        md = ImageDraw.Draw(m)
        md.polygon([(0, hz)] + [(int(i), float(top_y[i])) for i in range(0, W, max(1, W // 200))] + [(W - 1, float(top_y[-1])), (W - 1, hz)], fill=255)
        mt = np.asarray(m)
        layer_im = Image.new("RGBA", (W, hz), col + (255,))
        # 山頂的雪：離山稜線近的地方塗白
        rows = np.arange(hz, dtype=np.float32)[:, None]
        depth = (rows - top_y[None, :]) / max(1.0, amp * H)
        sn = np.clip((0.22 - depth) / 0.08, 0, 1) * (mt > 0) * np.clip(1 - (top_y[None, :] - (hz - (base + amp) * H)) / (amp * H * 0.75), 0, 1)
        la = np.asarray(layer_im).astype(np.float32)
        la[..., :3] = la[..., :3] * (1 - sn[..., None] * 0.85) + np.array(snowc, np.float32) * sn[..., None] * 0.85
        la[..., 3] = mt
        im.alpha_composite(Image.fromarray(la.astype(np.uint8), "RGBA"))
    # 湖邊松樹剪影
    d = ImageDraw.Draw(im)
    for _ in range(int(W / S * 9)):
        tx = rng.uniform(0, W)
        if abs(tx - W / 2) < W * 0.2:
            continue
        th = rng.uniform(0.05, 0.11) * H
        tw = th * 0.34
        for k in range(4):
            y1 = hz - th * k / 4.6
            w_ = tw * (1 - k / 5)
            d.polygon([(tx - w_ / 2, y1), (tx + w_ / 2, y1), (tx, y1 - th * 0.42)], fill=(6, 12, 22, 255))
    return im


def _aur_layer(W, hz, t, boost):
    """極光（只畫地平線以上，四分之一解析度算再放大）：三條像布簾的光帶，下緣亮綠、往上變淡帶紫，直條紋一直飄動。"""
    w, h = max(8, W // 4), max(8, hz // 4)
    xs = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    ys = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    acc = np.zeros((h, w, 3), np.float32)
    for k, (yb, amp, fr, sp, ph, gain) in enumerate(((0.42, 0.09, 1.6, 0.18, 0.0, 1.0), (0.3, 0.07, 2.3, -0.13, 2.1, 0.75),
                                                       (0.55, 0.05, 3.1, 0.22, 4.2, 0.55))):
        cy = yb + amp * np.sin(xs * fr * 6.283 + t * sp * 6.283 + ph) + 0.03 * np.sin(xs * 17 + t * 1.3 + k)
        dy = ys - cy                                                   # 正 = 在光帶下面
        below = np.exp(-np.maximum(dy, 0) ** 2 / (2 * 0.018 ** 2))      # 下緣很利
        above = np.exp(-np.maximum(-dy, 0) / 0.2)                      # 往上慢慢淡
        curtain = np.where(dy > 0, below, above)
        rays = 0.55 + 0.45 * np.sin(xs * 90 + np.sin(xs * 7 + t * 0.6 + k) * 4 + t * 0.9) ** 2
        side = np.clip(np.sin(xs * 3.14159 * (0.8 + 0.2 * k) + 0.3 * k + t * 0.05), 0, 1) ** 0.6
        inten = curtain * rays * side * gain
        up = np.clip(-dy / 0.25, 0, 1)                                 # 越上面越紫
        green = np.array([60, 255, 150], np.float32)
        purple = np.array([170, 70, 220], np.float32)
        col = green * (1 - up[..., None]) + purple * up[..., None]
        acc += inten[..., None] * col
    acc *= 0.55 * boost
    acc = cv2.GaussianBlur(acc, (0, 0), 0.8)
    return cv2.resize(acc, (W, hz), interpolation=cv2.INTER_LINEAR)


@_sc("極光之夜")
def _aur_scene(x: Ctx):
    """每張：照片從極光裡慢慢亮起來（帶綠色光暈）→ 停著看 → 淡掉換下一張；換張時極光亮一下。
    整段極光一直飄、湖面倒影輕輕晃；每張中段一顆流星劃過。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["極光之夜"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _aur_geo(W, H)
    S, hz, cw, ch = g["S"], g["hz"], g["cw"], g["ch"]
    cx, cy = g["c"]
    t_in = min(0.9, seg * 0.25)
    t_out = min(0.45, seg * 0.13) if i < n - 1 else 0.0
    a_in = _e(lt / t_in)
    a_out = 1.0 - (_e((lt - (seg - t_out)) / t_out) if t_out and lt > seg - t_out else 0.0)
    vis = a_in * a_out
    boost = 1.0 + 0.45 * math.exp(-((lt - t_in * 0.5) / 0.5) ** 2)
    sky = _aur_bg(W, H).copy()
    aur = _aur_layer(W, hz, x.lt, boost)
    arr = np.asarray(sky).astype(np.float32)
    arr[..., :3] = 255 - (255 - arr[..., :3]) * (1 - np.clip(aur, 0, 255) / 255)    # 濾色（screen）
    sky = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
    # 流星
    if 0.35 < q < 0.75:
        p = (q - 0.35) / 0.4
        rng = np.random.default_rng(i * 13 + 3)
        x0, y0 = rng.uniform(0.15, 0.85) * W, rng.uniform(0.05, 0.2) * hz
        dx, dy = (-1 if i % 2 else 1) * S * 0.45, S * 0.18
        hx, hy = x0 + dx * p, y0 + dy * p
        d = _dr(sky)
        for k in range(12):
            f = k / 12
            a_ = int(220 * (1 - f) * math.sin(p * math.pi))
            d.line([(hx - dx * 0.05 * f * 3, hy - dy * 0.05 * f * 3), (hx - dx * 0.05 * (f + 1 / 12) * 3, hy - dy * 0.05 * (f + 1 / 12) * 3)],
                   fill=(255, 255, 255, a_), width=max(1, int(S * 0.004 * (1 - f))))
    # 照片：細白框＋綠色光暈，慢慢浮起來
    if vis > 0.01:
        b = max(2, int(S * 0.008))
        card = _card_img(x.img(i, cw - 2 * b, ch - 2 * b), b, color=(235, 250, 245))
        sc_ = 0.94 + 0.06 * a_in
        if abs(sc_ - 1) > 1e-3:
            card = card.resize((max(4, int(card.width * sc_)), max(4, int(card.height * sc_))), Image.BILINEAR)
        fy = cy + (1 - a_in) * S * 0.03 + math.sin(x.lt * 1.1) * S * 0.004
        gl = _aur_glow(card.width, card.height, max(4, int(S * 0.04)))
        ga = gl.copy()
        ga.putalpha(gl.getchannel("A").point(lambda v, f=vis: int(v * f)))
        _ac(sky, ga, int(cx - ga.width / 2), int(fy - ga.height / 2))
        if vis < 0.999:
            card = card.copy()
            card.putalpha(card.getchannel("A").point(lambda v, f=vis: int(v * f)))
        _ac(sky, card, int(cx - card.width / 2), int(fy - card.height / 2))
    # 湖面：上半部倒過來、變暗偏藍、橫向輕輕晃
    top = np.asarray(sky.convert("RGB"))[:hz]
    lake_h = H - hz
    ref = top[::-1][:lake_h].astype(np.float32)
    if ref.shape[0] < lake_h:
        ref = np.concatenate([ref, np.repeat(ref[-1:], lake_h - ref.shape[0], axis=0)], axis=0)
    rows = np.arange(lake_h, dtype=np.float32)
    shift = np.sin(rows / max(1, S * 0.012) + x.lt * 2.2) * (1 + rows / max(1, lake_h) * 2.5) * S * 0.002
    mx = (np.arange(W, dtype=np.float32)[None, :] + shift[:, None]).astype(np.float32)
    my = np.repeat(rows[:, None], W, axis=1).astype(np.float32)
    ref = cv2.remap(ref, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    kb = max(1, int(S * 0.012))
    ref = cv2.blur(ref, (max(1, kb // 2), kb * 2 + 1))                   # 水面倒影比較糊
    dark = (0.58 - 0.4 * np.sqrt(rows / max(1, lake_h)))[:, None, None]
    ref = ref * dark + np.array([4, 10, 20], np.float32) * (1 - dark)
    out = np.empty((H, W, 3), np.uint8)
    out[:hz] = top
    out[hz:] = np.clip(ref, 0, 255).astype(np.uint8)
    # 湖岸一條細細的亮線
    out[hz:hz + max(1, S // 360)] = np.clip(out[hz:hz + max(1, S // 360)].astype(np.int16) + 26, 0, 255).astype(np.uint8)
    im = Image.fromarray(out).convert("RGBA")
    # 字（白字＋藍綠光邊）
    line = ps[-1] if (i == n - 1 and len(ps) < n) else ps[i % len(ps)]
    ta = _out((lt - t_in * 0.7) / 0.5) * a_out if lt > t_in * 0.7 else 0.0
    if ta > 0:
        k_ = _k(line, "title")
        fs = min(_fit(line, k_, g["text_w"], g["text_h"]), int(S * 0.1))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.02), line, fs, fill=(240, 255, 250), kind=k_, stroke=max(2, fs // 9),
              stroke_fill=(8, 46, 52), alpha=int(255 * ta))
    return _np(im)


@lru_cache(maxsize=16)
def _aur_glow(w, h, r):
    """照片後面的綠色柔光（RGBA，比照片大一圈）。"""
    m = Image.new("L", (w + r * 4, h + r * 4), 0)
    ImageDraw.Draw(m).rectangle([r * 2, r * 2, r * 2 + w - 1, r * 2 + h - 1], fill=255)
    m = m.filter(ImageFilter.GaussianBlur(r))
    g = Image.new("RGBA", m.size, (90, 255, 180, 0))
    g.putalpha(m.point(lambda v: int(v * 0.75)))
    return g


SCENES.update({
    "聖誕倒數月曆": (5, "每天打開一個驚喜|倒數聖誕|今天的小禮物|聖誕快樂",
               "聖誕倒數月曆（24 個小門）：每張照片打開一扇門，金粉噴出來，照片從門裡跳出來變大，看完縮回門裡，"
               "打開的門越來越多，最後一張是 24 號（聖誕節、冬天、孩子、家人；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 聖誕倒數月曆
_ADV_ORDER = [7, 19, 2, 14, 22, 9, 16, 4, 11, 24, 1, 18, 13, 6, 21, 10, 3, 15, 23, 8, 17, 12, 20, 5]   # 門上的號碼（打亂排）
_ADV_THUMB: dict = {}


def _adv_geo(W, H):
    land = W >= H * 1.15
    S = min(W, H)
    if land:
        cols, rows = 6, 4
        bx0, by0, bx1, by1 = W * 0.06, H * 0.06, W * 0.94, H * 0.79
        ch = H * 0.56
        cw = min(ch * 4 / 3, W * 0.5)
        card_c = (W * 0.5, H * 0.42)
        text, tw, th = (W * 0.5, H * 0.895), W * 0.7, H * 0.1
    else:
        cols, rows = 4, 6
        bx0, by0, bx1, by1 = W * 0.05, H * 0.07, W * 0.95, H * 0.75
        cw = W * 0.8
        ch = min(cw * 1.1, H * 0.42)
        card_c = (W * 0.5, H * 0.4)
        text, tw, th = (W * 0.5, H * 0.85), W * 0.88, S * 0.11
    gap = S * 0.018
    cs = min((bx1 - bx0 - gap * (cols + 1)) / cols, (by1 - by0 - gap * (rows + 1)) / rows)
    gw, gh = cols * cs + (cols - 1) * gap, rows * cs + (rows - 1) * gap
    ox, oy = (bx0 + bx1) / 2 - gw / 2, (by0 + by1) / 2 - gh / 2
    cells = {}
    for k in range(cols * rows):
        r_, c_ = divmod(k, cols)
        x0 = ox + c_ * (cs + gap)
        y0 = oy + r_ * (cs + gap)
        cells[_ADV_ORDER[k]] = (int(round(x0)), int(round(y0)), int(round(cs)))
    pad = gap * 1.6                                            # 板子貼著門排的大小（不留一大塊空的）
    bx0, by0, bx1, by1 = ox - pad, oy - pad, ox + gw + pad, oy + gh + pad
    return dict(land=land, S=S, cells=cells, board=(int(bx0), int(by0), int(bx1), int(by1)), cw=int(cw), ch=int(ch),
                card_c=card_c, text=text, text_w=tw, text_h=th, cs=int(round(cs)))


def _adv_doors(n):
    """n 張照片各開哪一號門：平均分在 1~24，最後一張一定是 24 號。"""
    if n <= 1:
        return [24]
    return [int(round(1 + k * 23 / (n - 1))) for k in range(n)]


@lru_cache(maxsize=64)
def _adv_door_img(cs, num):
    """一扇關著的小門（RGBA）：奶油色紙門、金色細框、紅色或綠色號碼、角落一點雪花。"""
    cs = max(6, int(cs))
    im = Image.new("RGBA", (cs, cs), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    alt = num % 3
    base = [(250, 240, 220), (236, 246, 236), (252, 232, 228)][alt]
    d.rounded_rectangle([0, 0, cs - 1, cs - 1], radius=max(1, cs // 12), fill=base + (255,), outline=(205, 160, 70, 255),
                        width=max(1, cs // 28))
    d.rounded_rectangle([cs * 0.08, cs * 0.08, cs * 0.92 - 1, cs * 0.92 - 1], radius=max(1, cs // 16),
                        outline=(220, 185, 110, 255), width=max(1, cs // 40))
    col = [(186, 30, 40), (30, 110, 60), (186, 30, 40)][alt]
    fs = max(6, int(cs * 0.46))
    _text(im, (cs / 2, cs * 0.52), str(num), fs, fill=col, kind="latin", shadow=False)
    # 小把手
    r = max(1, cs // 22)
    d.ellipse([int(cs * 0.84 - r), int(cs * 0.5 - r), int(cs * 0.84 + r), int(cs * 0.5 + r)], fill=(200, 150, 60, 255))
    return im


@lru_cache(maxsize=4)
def _adv_bg(W, H):
    """紅色牆（淡淡雪花圖案）＋深綠絨布板、金框、四角冬青；所有門關著。"""
    g = _adv_geo(W, H)
    S = g["S"]
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    arr = np.array([150, 22, 34], np.float32) * (1 - yy * 0.35) + np.array([60, 6, 14], np.float32) * yy * 0.35
    arr = np.repeat(arr, W, axis=1)
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")
    d = _dr(im)
    rng = np.random.default_rng(1224)
    for _ in range(int(W * H / 26000)):                       # 淡淡的雪花圖案
        x0, y0 = rng.uniform(0, W), rng.uniform(0, H)
        r = rng.uniform(0.008, 0.018) * S
        for a in range(3):
            an = math.pi / 3 * a
            dx, dy = math.cos(an) * r, math.sin(an) * r
            d.line([(x0 - dx, y0 - dy), (x0 + dx, y0 + dy)], fill=(255, 220, 220, 40), width=max(1, int(S / 500)))
    bx0, by0, bx1, by1 = g["board"]
    fw = max(3, int(S * 0.014))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([bx0 + fw, by0 + fw * 2, bx1 + fw, by1 + fw * 2], radius=fw * 2, fill=(0, 0, 0, 120))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(fw * 1.5)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([bx0, by0, bx1, by1], radius=fw * 2, fill=(204, 160, 64, 255))
    d.rounded_rectangle([bx0 + fw, by0 + fw, bx1 - fw, by1 - fw], radius=fw, fill=(20, 70, 44, 255))
    # 絨布質感
    a = np.asarray(im).astype(np.float32)
    nz = rng.normal(0, 1, (H, W)).astype(np.float32)
    ins = np.zeros((H, W), np.float32)
    ins[by0 + fw:by1 - fw, bx0 + fw:bx1 - fw] = 1
    a[..., :3] += (nz * 5 * ins)[..., None]
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA")
    d = ImageDraw.Draw(im)
    # 四角冬青（兩片葉子＋三顆紅果）
    for (cx, cy) in ((bx0, by0), (bx1, by0), (bx0, by1), (bx1, by1)):
        L = S * 0.035
        for sgn in (-1, 1):
            pts = [(cx, cy), (cx + sgn * L * 0.9, cy - L * 0.35), (cx + sgn * L * 1.5, cy), (cx + sgn * L * 0.9, cy + L * 0.35)]
            d.polygon(pts, fill=(34, 120, 60, 255), outline=(16, 70, 34, 255))
        for k, (ox, oy) in enumerate(((0, -0.25), (-0.22, 0.12), (0.22, 0.12))):
            r = L * 0.22
            d.ellipse([cx + ox * L - r, cy + oy * L - r, cx + ox * L + r, cy + oy * L + r], fill=(214, 30, 40, 255))
    for num, (x0, y0, cs) in g["cells"].items():
        _ac(im, _adv_door_img(cs, num), x0, y0)
    return im


def _adv_thumb(x, i, cs):
    key = (x.m(i), int(cs))
    hit = _ADV_THUMB.get(key)
    if hit is None or _is_video(x.m(i)):
        hit = Image.fromarray(x.img(i, int(cs), int(cs))).convert("RGBA")
        if len(_ADV_THUMB) > 40:
            _ADV_THUMB.clear()
        _ADV_THUMB[key] = hit
    return hit


def _adv_open(im, x0, y0, cs, num, ang, thumb):
    """畫一扇打開到 ang 度（0=關、110=全開）的門：門洞（裡面放小照片＋內陰影）＋門片（左邊是鉸鍊）。"""
    d = _dr(im)
    d.rectangle([x0, y0, x0 + cs - 1, y0 + cs - 1], fill=(40, 20, 12, 255))
    if thumb is not None:
        _ac(im, thumb, x0, y0)
    d = _dr(im)
    sw = max(2, cs // 10)
    d.rectangle([x0, y0, x0 + cs - 1, y0 + sw], fill=(0, 0, 0, 70))
    d.rectangle([x0, y0, x0 + sw, y0 + cs - 1], fill=(0, 0, 0, 50))
    c = math.cos(math.radians(ang))
    s_ = math.sin(math.radians(ang))
    w = cs * abs(c)
    lift = cs * 0.07 * s_                                     # 外側邊比較近，看起來高一點
    if c >= 0.02:
        door = _adv_door_img(cs, num).resize((max(1, int(w)), cs), Image.BILINEAR)
        # 越打開越暗
        if ang > 1:
            door = Image.fromarray((np.asarray(door).astype(np.float32) * [1 - 0.3 * s_, 1 - 0.3 * s_, 1 - 0.3 * s_, 1]).astype(np.uint8), "RGBA")
        _ac(im, door, x0, y0)
    elif c <= -0.02:
        pts = [(x0, y0), (x0 - w, y0 - lift), (x0 - w, y0 + cs + lift), (x0, y0 + cs)]
        d.polygon(pts, fill=(226, 212, 186, 255), outline=(190, 150, 70, 255))
        d.line([(x0, y0), (x0, y0 + cs)], fill=(150, 110, 50, 255), width=max(1, cs // 30))


@_sc("聖誕倒數月曆")
def _adv_scene(x: Ctx):
    """每張：一扇門打開（金粉噴出）→ 照片從門裡跳出來變大 → 看照片 → 縮回門裡。開過的門保持打開、裡面看得到小照片。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["聖誕倒數月曆"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _adv_geo(W, H)
    S, cs = g["S"], g["cs"]
    doors = _adv_doors(n)
    im = _adv_bg(W, H).copy()
    for k in range(i):
        x0, y0, _ = g["cells"][doors[k]]
        _adv_open(im, x0, y0, cs, doors[k], 115, _adv_thumb(x, k, cs))
    t_open = min(0.55, seg * 0.17)
    t_pop = min(0.45, seg * 0.14)
    t_back = min(0.4, seg * 0.12) if i < n - 1 else 0.0
    x0, y0, _ = g["cells"][doors[i]]
    dcx, dcy = x0 + cs / 2, y0 + cs / 2
    ang = 115 * _out(lt / t_open) if lt < t_open else 115
    # 門一開始先抖兩下
    if lt < t_open * 0.35:
        ang = 6 * abs(math.sin(lt * 40))
    else:
        ang = 115 * _out((lt - t_open * 0.35) / (t_open * 0.65))
    _adv_open(im, x0, y0, cs, doors[i], ang, None)            # 照片跳出來了，門洞先空著（縮回去後下一段才貼小照片）
    # 金粉
    if t_open * 0.35 < lt < t_open + 0.9:
        p = (lt - t_open * 0.35) / (t_open * 0.65 + 0.9)
        rng = np.random.default_rng(i * 17 + 5)
        d = _dr(im)
        for _ in range(36):
            an = rng.uniform(0, 2 * math.pi)
            sp = rng.uniform(0.08, 0.22) * S
            px = dcx + math.cos(an) * sp * p
            py = dcy + math.sin(an) * sp * p + p * p * S * 0.08
            rr = rng.uniform(1.2, 3.2) * S / 720 * (1 - p * 0.5)
            col = (255, 214, 90) if rng.random() < 0.7 else (255, 255, 230)
            d.ellipse([int(px - rr), int(py - rr), int(px + rr) + 1, int(py + rr) + 1], fill=col + (int(255 * (1 - p)),))
    # 字（金字深紅邊，放在下面）
    line = ps[-1] if (i == n - 1 and len(ps) < n) else ps[i % len(ps)]
    ta = _out((lt - t_open - t_pop) / 0.5) if lt > t_open + t_pop else 0.0
    if t_back and lt > seg - t_back:
        ta *= max(0.0, 1 - (lt - (seg - t_back)) / t_back)
    if ta > 0:
        k_ = _k(line, "title")
        fs = min(_fit(line, k_, g["text_w"], g["text_h"]), int(S * 0.1))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.02), line, fs, fill=(255, 226, 140), kind=k_, stroke=max(2, fs // 10),
              stroke_fill=(90, 8, 16), alpha=int(255 * ta))
    # 照片：從門裡跳出來 → 中間 → 最後縮回門裡
    if lt >= t_open * 0.7:
        ccx, ccy = g["card_c"]
        cw, ch = g["cw"], g["ch"]
        t0 = t_open * 0.7
        if lt < t0 + t_pop:
            k = _back((lt - t0) / t_pop, 1.4)
        elif t_back and lt > seg - t_back:
            k = 1 - _e((lt - (seg - t_back)) / t_back)
        else:
            k = 1.0
        small = cs / max(cw, ch)
        s = small + (1 - small) * max(0.0, k)
        px = dcx + (ccx - dcx) * min(1.0, k)
        py = dcy + (ccy - dcy) * min(1.0, k)
        b = max(3, int(S * 0.016))
        tilt = -2.0 if i % 2 == 0 else 2.0
        if k >= 0.999:
            card = _card_img(x.img(i, cw - 2 * b, ch - 2 * b), b, color=(255, 250, 238))
            _drop(im, card, px, py + math.sin(x.lt * 1.6) * S * 0.004, tilt, shadow=0.6)
        else:
            w_, h_ = max(8, int(cw * s)), max(8, int(ch * s))
            bb = max(2, int(b * s))
            card = _card_img(x.img(i, max(4, w_ - 2 * bb), max(4, h_ - 2 * bb)), bb, color=(255, 250, 238))
            _drop(im, card, px, py, tilt * min(1.0, max(0.0, k)), shadow=0.5 * min(1.0, max(0.0, k)))
    return _np(im)


SCENES.update({
    "聖誕襪": (5, "聖誕老公公來過了|襪子裡的驚喜|最棒的禮物是你|聖誕快樂",
             "壁爐架上掛著一排聖誕襪：每張照片時一隻襪子抖一抖，照片從襪子裡跳出來變大，看完縮回襪口，"
             "打開過的襪子口露出小照片（聖誕節、孩子、家人、禮物；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 聖誕襪
_STK_COLS = [((192, 30, 42), (250, 250, 246)), ((30, 112, 64), (214, 38, 48)),
             ((240, 234, 222), (196, 32, 44)), ((200, 44, 52), (34, 116, 68))]


def _stk_geo(W, H):
    land = W >= H * 1.15
    S = min(W, H)
    if land:
        mant, mh = H * 0.11, H * 0.05
        smax = H * 0.33
        ch = H * 0.47
        cw = min(ch * 4 / 3, W * 0.5)
        c = (W * 0.5, H * 0.555)
        text, tw, th = (W * 0.5, H * 0.9), W * 0.7, H * 0.1
        x0, x1 = W * 0.1, W * 0.9
        floor = H * 0.8
    else:
        mant, mh = H * 0.07, H * 0.028
        smax = H * 0.2
        cw = W * 0.8
        ch = min(cw * 1.1, H * 0.42)
        c = (W * 0.5, H * 0.52)
        text, tw, th = (W * 0.5, H * 0.855), W * 0.88, S * 0.11
        x0, x1 = W * 0.06, W * 0.94
        floor = H * 0.78
    return dict(land=land, S=S, mant=mant, mh=mh, smax=smax, cw=int(cw), ch=int(ch), c=c, text=text, text_w=tw,
                text_h=th, x0=x0, x1=x1, floor=floor)


def _stk_slots(g, n):
    """幾隻襪子（至少 3、最多 6）、每隻的中心 x、襪子寬高、照片 k 掛在第幾隻。"""
    m = max(3, min(6, n))
    span = g["x1"] - g["x0"]
    sw = int(min(g["smax"] * 0.6, span / m * (0.9 if g["land"] else 1.0)))
    sh = int(sw / 0.6)
    xs = [g["x0"] + (k + 0.5) * span / m for k in range(m)]
    off = (m - min(n, m)) // 2
    return m, xs, max(8, sw), max(12, sh), off


@lru_cache(maxsize=48)
def _stk_sock(sw, sh, ci, flip):
    """一隻聖誕襪（RGBA，兩倍大畫再縮小）：毛毛白襪口、襪身花樣（雪點／條紋／愛心點）、腳跟腳尖換色、左右立體明暗。"""
    q = 2
    w, h = sw * q, sh * q
    col, acc = _STK_COLS[ci % len(_STK_COLS)]
    m = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(m)
    d.rectangle([int(0.07 * w), int(0.12 * h), int(0.63 * w), int(0.74 * h)], fill=255)
    d.rounded_rectangle([int(0.07 * w), int(0.56 * h), w - 1, h - 1], radius=max(2, int(0.2 * h)), fill=255)
    d.ellipse([int(0.03 * w), int(0.5 * h), int(0.5 * w), h - 1], fill=255)
    body = np.empty((h, w, 3), np.float32)
    body[:] = col
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    kind = ci % 4
    if kind == 0:                                               # 雪花點點
        rng = np.random.default_rng(71)
        pd = ImageDraw.Draw(pat := Image.new("L", (w, h), 0))
        for _ in range(26):
            px, py = rng.uniform(0.1, 0.95) * w, rng.uniform(0.25, 0.95) * h
            r = rng.uniform(0.018, 0.034) * w
            pd.ellipse([int(px - r), int(py - r), int(px + r), int(py + r)], fill=255)
        a = np.asarray(pat, np.float32)[..., None] / 255
        body = body * (1 - a) + np.array(acc, np.float32) * a
    elif kind == 1:                                             # 橫條紋
        band = ((yy / h * 9.0) % 1.0 < 0.42) & (yy > 0.24 * h)
        body[band] = acc
    elif kind == 2:                                             # 米白底、紅色鋸齒帶
        zz = np.abs(((xx / w * 8) % 2) - 1) * 0.05 * h
        band = (np.abs(yy - 0.42 * h - zz) < 0.035 * h) | (np.abs(yy - 0.32 * h + zz) < 0.02 * h)
        body[band] = acc
    else:                                                       # 紅底、綠色愛心點
        pat = Image.new("L", (w, h), 0)
        pd = ImageDraw.Draw(pat)
        for r_ in range(4):
            for c_ in range(4):
                px, py = (0.15 + c_ * 0.2 + (r_ % 2) * 0.1) * w, (0.3 + r_ * 0.16) * h
                r = 0.03 * w
                pd.ellipse([int(px - r * 2), int(py - r), int(px), int(py + r)], fill=255)
                pd.ellipse([int(px), int(py - r), int(px + r * 2), int(py + r)], fill=255)
                pd.polygon([(int(px - r * 2), int(py + r * 0.2)), (int(px + r * 2), int(py + r * 0.2)), (int(px), int(py + r * 2.4))], fill=255)
        a = np.asarray(pat, np.float32)[..., None] / 255
        body = body * (1 - a) + np.array(acc, np.float32) * a
    # 腳跟、腳尖換色
    pm = Image.new("L", (w, h), 0)
    pd = ImageDraw.Draw(pm)
    pd.ellipse([int(0.72 * w), int(0.55 * h), int(1.08 * w), int(1.04 * h)], fill=255)
    pd.ellipse([int(-0.02 * w), int(0.66 * h), int(0.3 * w), int(1.05 * h)], fill=255)
    a = np.asarray(pm, np.float32)[..., None] / 255
    patch = acc if kind != 2 else (34, 116, 68)
    body = body * (1 - a) + np.array(patch, np.float32) * a
    # 明暗：左邊亮、右邊和下面暗，有一點毛線紋
    shade = 0.8 + 0.28 * np.cos((xx / w - 0.3) * 2.4) - 0.12 * (yy / h) ** 2
    knit = 1 + 0.05 * np.sin(xx / max(1, w) * 90) * np.sin(yy / max(1, h) * 60)
    body *= (shade * knit)[..., None]
    alpha = np.asarray(m, np.float32)
    # 毛毛襪口
    cm = Image.new("L", (w, h), 0)
    cd = ImageDraw.Draw(cm)
    cd.rounded_rectangle([0, 0, int(0.7 * w), int(0.21 * h)], radius=max(2, int(0.06 * h)), fill=255)
    rng = np.random.default_rng(72)
    for _ in range(40):                                         # 毛毛邊
        px = rng.uniform(0, 0.7) * w
        py = rng.choice([0.0, 0.21]) * h + rng.normal(0, 0.006 * h)
        r = rng.uniform(0.02, 0.035) * w
        cd.ellipse([int(px - r), int(py - r), int(px + r), int(py + r)], fill=255)
    ca = np.asarray(cm, np.float32) / 255
    fur = np.empty((h, w, 3), np.float32)
    fur[:] = (247, 246, 240)
    fur += rng.normal(0, 7, (h, w, 1)).astype(np.float32)
    fur *= (0.86 + 0.16 * np.cos((xx / w - 0.3) * 3.0) - 0.1 * (yy / (0.21 * h + 1)).clip(0, 1) ** 2)[..., None]
    rgb = body * (1 - ca[..., None]) + fur * ca[..., None]
    alpha = np.maximum(alpha, ca * 255)
    # 細細的深色外框
    a8 = alpha.astype(np.uint8)
    edge = cv2.dilate(a8, np.ones((3, 3), np.uint8)).astype(np.float32) - alpha
    out = np.dstack([np.clip(rgb, 0, 255), np.clip(alpha + edge * 0.5, 0, 255)]).astype(np.uint8)
    out[..., :3][edge > 40] = (60, 20, 20)
    im = Image.fromarray(out, "RGBA").resize((sw, sh), Image.LANCZOS)
    if flip:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    return im


@lru_cache(maxsize=4)
def _stk_bg(W, H):
    """暖色客廳：酒紅直條紋壁紙＋暗角、遠處暖色散景燈、木頭壁爐架（上面松枝花圈＋掛勾）、木地板、下面一點爐火暖光（不透明 RGBA，快取）。"""
    g = _stk_geo(W, H)
    S = min(W, H)
    xx = np.arange(W, dtype=np.float32)[None, :]
    yy = np.arange(H, dtype=np.float32)[:, None]
    stripe = (np.sin(xx / max(1, S * 0.045) * math.pi) > 0.55).astype(np.float32)
    wall = np.empty((H, W, 3), np.float32)
    wall[:] = (112, 26, 34)
    wall += stripe[..., None] * np.array([12, 4, 4], np.float32)
    v = 1 - 0.45 * (((xx / W - 0.5) ** 2) * 1.6 + ((yy / H - 0.45) ** 2) * 1.8)
    wall *= v[..., None]
    fl = int(g["floor"])
    wd = _wood(W, max(1, H - fl), seed=17).astype(np.float32) * 0.78
    wall[fl:] = wd
    wall[fl:fl + max(1, S // 200)] *= 0.5
    # 下面一點爐火暖光
    glow = np.exp(-(((xx / W - 0.5) / 0.45) ** 2 + ((yy / H - 1.05) / 0.35) ** 2))
    wall += glow[..., None] * np.array([90, 46, 10], np.float32)
    im = Image.fromarray(np.clip(wall, 0, 255).astype(np.uint8)).convert("RGBA")
    # 散景燈
    rnd = random.Random(W * 7 + H)
    for _ in range(14):
        bx, by = rnd.uniform(0, W), rnd.uniform(g["mant"] + g["mh"] * 2, g["floor"] * 0.95)
        r = S * rnd.uniform(0.02, 0.05)
        col = rnd.choice([(255, 200, 110), (255, 170, 90), (255, 230, 170)])
        sp = _gsp(r, col)
        sp2 = sp.copy()
        sp2.putalpha(sp.getchannel("A").point(lambda v_: int(v_ * 0.35)))
        _ac(im, sp2, int(bx - sp.width / 2), int(by - sp.height / 2))
    d = _dr(im)
    mt, mh = int(g["mant"]), max(4, int(g["mh"]))
    # 壁爐架陰影＋木板
    d.rectangle([0, mt + mh, W - 1, mt + mh + max(2, mh // 2)], fill=(0, 0, 0, 70))
    plank = _wood(W, mh, seed=29).astype(np.float32) * 1.05
    plank[: max(1, mh // 5)] += 30
    plank[-max(1, mh // 6):] *= 0.6
    im.alpha_composite(Image.fromarray(np.clip(plank, 0, 255).astype(np.uint8)).convert("RGBA"), (0, mt))
    # 松枝花圈（壁爐架上）
    d = _dr(im)
    rng = np.random.default_rng(73)
    for _ in range(int(W / S * 260)):
        px = rng.uniform(-0.02, 1.02) * W
        py = mt - rng.uniform(-0.3, 1.0) * mh * 0.8 + math.sin(px / W * math.pi * 4) * mh * 0.25
        ln = rng.uniform(0.6, 1.4) * mh * 0.45
        an = rng.uniform(0, math.pi)
        cg = int(rng.uniform(60, 120))
        d.line([(px, py), (px + math.cos(an) * ln, py - math.sin(an) * ln)], fill=(18, cg, 40, 255), width=max(1, int(S * 0.004)))
    for k in range(int(W / S * 6)):                                  # 松果、紅果子
        px = (k + 0.5) / int(W / S * 6) * W + rng.uniform(-1, 1) * S * 0.02
        py = mt - mh * 0.2
        r = S * 0.009
        d.ellipse([int(px - r), int(py - r), int(px + r), int(py + r)], fill=(200, 24, 36, 255))
        d.ellipse([int(px + r * 0.6), int(py - r * 1.6), int(px + r * 2.4), int(py + r * 0.2)], fill=(190, 20, 30, 255))
    return im


def _stk_thumb(x, k, sw):
    """打開過的襪子口露出來的小照片（白邊小卡片）。"""
    tw = max(6, int(sw * 0.62))
    th = max(6, int(tw * 0.8))
    b = max(1, tw // 14)
    return _card_img(x.img(k, max(2, tw - 2 * b), max(2, th - 2 * b)), b)


@_sc("聖誕襪")
def _stk_scene(x: Ctx):
    """每張：一隻襪子抖一抖 → 照片從襪口跳出來變大（金粉）→ 看照片 → 縮回襪口；打開過的襪子口露出小照片。花圈小燈一直閃。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["聖誕襪"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _stk_geo(W, H)
    S = g["S"]
    m, xs, sw, sh, off = _stk_slots(g, n)
    im = _stk_bg(W, H).copy()
    hook_y = g["mant"] + g["mh"] * 0.6
    top_y = g["mant"] + g["mh"] + S * 0.03
    t_shake = min(0.5, seg * 0.15)
    t_pop = min(0.45, seg * 0.14)
    t_back = min(0.4, seg * 0.12) if i < n - 1 else 0.0
    cur = off + i
    d = _dr(im)
    for s in range(m):
        flip = s % 2 == 1
        cuff_cx = xs[s] - sw / 2 + sw * (0.66 if flip else 0.34)
        # 掛繩
        d.line([(xs[s] - sw / 2 + sw * (0.66 if flip else 0.34), hook_y), (cuff_cx, top_y + sh * 0.02)], fill=(200, 170, 90, 255),
               width=max(1, int(S * 0.003)))
        d.ellipse([int(cuff_cx - S * 0.006), int(hook_y - S * 0.006), int(cuff_cx + S * 0.006), int(hook_y + S * 0.006)],
                  fill=(214, 176, 80, 255))
    for s in range(m):
        flip = s % 2 == 1
        cuff_cx = xs[s] - sw / 2 + sw * (0.66 if flip else 0.34)
        k = s - off
        if 0 <= k < i:                                            # 打開過的：襪口露出小照片
            th_ = _stk_thumb(x, k, sw).rotate(-6 if flip else 6, expand=True, resample=Image.BILINEAR)
            _ac(im, th_, int(cuff_cx - th_.width / 2), int(top_y - th_.height * 0.62))
        sock = _stk_sock(sw, sh, s, flip)
        ang = 0.0
        if s == cur and lt < t_shake + t_pop * 0.5:
            ang = 9 * math.sin(lt * 34) * max(0.0, 1 - lt / (t_shake + t_pop * 0.5))
        if abs(ang) > 0.05:
            pad = Image.new("RGBA", (sw * 2, sh * 2), (0, 0, 0, 0))
            hx = int(sw - (sw * (0.66 if flip else 0.34)))
            pad.paste(sock, (hx, 0))
            pad = pad.rotate(ang, center=(sw, 0), resample=Image.BILINEAR)
            _ac(im, pad, int(cuff_cx - sw), int(top_y))
        else:
            _ac(im, sock, int(xs[s] - sw / 2), int(top_y))
    # 花圈上的小燈一直閃
    d = _dr(im)
    nb = int(W / S * 9)
    for k in range(nb):
        px = (k + 0.25) / nb * W
        py = g["mant"] - g["mh"] * 0.1 + math.sin(px / W * math.pi * 4) * g["mh"] * 0.25
        on = 0.5 + 0.5 * math.sin(x.lt * 3.2 + k * 1.7)
        col = [(255, 210, 90), (255, 90, 90), (120, 200, 255), (140, 255, 140)][k % 4]
        r = S * 0.007
        sp = _gsp(r * 4, col)
        sp2 = sp.copy()
        sp2.putalpha(sp.getchannel("A").point(lambda v_, f=0.25 + 0.6 * on: int(v_ * f)))
        _ac(im, sp2, int(px - sp.width / 2), int(py - sp.height / 2))
        d = _dr(im)
        d.ellipse([int(px - r), int(py - r), int(px + r), int(py + r)], fill=tuple(int(c_ * (0.6 + 0.4 * on)) for c_ in col) + (255,))
    flip = cur % 2 == 1
    ccx0 = xs[cur] - sw / 2 + sw * (0.66 if flip else 0.34)
    ccy0 = top_y + sh * 0.08
    # 金粉
    t0 = t_shake * 0.8
    if t0 < lt < t0 + t_pop + 0.9:
        p = (lt - t0) / (t_pop + 0.9)
        rng = np.random.default_rng(i * 19 + 7)
        d = _dr(im)
        for _ in range(34):
            an = rng.uniform(math.pi * 1.05, math.pi * 1.95)
            sp_ = rng.uniform(0.08, 0.22) * S
            px = ccx0 + math.cos(an) * sp_ * p
            py = ccy0 + math.sin(an) * sp_ * p + p * p * S * 0.12
            rr = rng.uniform(1.2, 3.2) * S / 720 * (1 - p * 0.5)
            col = (255, 214, 90) if rng.random() < 0.7 else (255, 255, 230)
            d.ellipse([int(px - rr), int(py - rr), int(px + rr) + 1, int(py + rr) + 1], fill=col + (int(255 * (1 - p)),))
    # 字（金字深紅邊）
    line = ps[-1] if (i == n - 1 and len(ps) < n) else ps[i % len(ps)]
    ta = _out((lt - t0 - t_pop) / 0.5) if lt > t0 + t_pop else 0.0
    if t_back and lt > seg - t_back:
        ta *= max(0.0, 1 - (lt - (seg - t_back)) / t_back)
    if ta > 0:
        k_ = _k(line, "title")
        fs = min(_fit(line, k_, g["text_w"], g["text_h"]), int(S * 0.1))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.02), line, fs, fill=(255, 226, 140), kind=k_, stroke=max(2, fs // 10),
              stroke_fill=(80, 6, 14), alpha=int(255 * ta))
    # 照片：從襪口跳出來 → 中間 → 縮回襪口
    if lt >= t0:
        ccx, ccy = g["c"]
        cw, ch = g["cw"], g["ch"]
        if lt < t0 + t_pop:
            kk = _back((lt - t0) / t_pop, 1.4)
        elif t_back and lt > seg - t_back:
            kk = 1 - _e((lt - (seg - t_back)) / t_back)
        else:
            kk = 1.0
        small = sw * 0.6 / max(cw, ch)
        s_ = small + (1 - small) * max(0.0, kk)
        px = ccx0 + (ccx - ccx0) * min(1.0, kk)
        py = ccy0 + (ccy - ccy0) * min(1.0, kk)
        b = max(3, int(S * 0.016))
        tilt = -2.5 if i % 2 == 0 else 2.5
        if kk >= 0.999:
            card = _card_img(x.img(i, cw - 2 * b, ch - 2 * b), b, color=(255, 250, 238))
            _drop(im, card, px, py + math.sin(x.lt * 1.6) * S * 0.004, tilt, shadow=0.6)
        else:
            w_, h_ = max(8, int(cw * s_)), max(8, int(ch * s_))
            bb = max(2, int(b * s_))
            card = _card_img(x.img(i, max(4, w_ - 2 * bb), max(4, h_ - 2 * bb)), bb, color=(255, 250, 238))
            _drop(im, card, px, py, tilt * min(1.0, max(0.0, kk)), shadow=0.5 * min(1.0, max(0.0, kk)))
    return _np(im)


SCENES.update({
    "許願池": (5, "投一枚硬幣許個願|願你一直快樂|心想事成|願望都會實現",
            "從上面看的石砌許願池：每張丟一枚硬幣進水裡，「咚」一聲漣漪一圈圈散開，照片在水裡慢慢浮現、水光粼粼，"
            "池底的硬幣越來越多（許願、旅行、生日、祝福；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 許願池
def _wsh_geo(W, H):
    land = W >= H * 1.15
    S = min(W, H)
    if land:
        pool = (W * 0.07, H * 0.06, W * 0.93, H * 0.79)
        ch = H * 0.5
        cw = min(ch * 4 / 3, W * 0.48)
        c = (W * 0.5, H * 0.425)
        text, tw, th = (W * 0.5, H * 0.9), W * 0.7, H * 0.1
    else:
        pool = (W * 0.07, H * 0.07, W * 0.93, H * 0.72)
        cw = W * 0.74
        ch = min(cw * 1.1, H * 0.4)
        c = (W * 0.5, H * 0.395)
        text, tw, th = (W * 0.5, H * 0.845), W * 0.88, S * 0.11
    rim = S * 0.065
    pool = tuple(int(round(v)) for v in pool)
    rad = int(min(pool[2] - pool[0], pool[3] - pool[1]) * 0.3)
    return dict(land=land, S=S, pool=pool, rim=int(rim), rad=rad, cw=int(cw), ch=int(ch), c=c, text=text, text_w=tw, text_h=th)


def _wsh_stones(W, H, cell, seed, lo, hi, warm):
    """石頭鋪面（Voronoi）：每塊顏色不同、縫隙深色、中間微微凸起的明暗。回傳 float32 RGB。"""
    rng = np.random.default_rng(seed)
    n = max(8, int(W * H / (cell * cell)))
    seeds = np.full((H, W), 255, np.uint8)
    px = rng.integers(0, W, n)
    py = rng.integers(0, H, n)
    seeds[py, px] = 0
    dist, lab = cv2.distanceTransformWithLabels(seeds, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    base = rng.uniform(lo, hi, lab.max() + 1).astype(np.float32)
    v = base[lab]
    lab_f = lab.astype(np.float32)
    edge = (cv2.morphologyEx(lab_f, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0).astype(np.float32)
    edge = cv2.GaussianBlur(edge, (0, 0), max(0.8, cell * 0.04))
    bump = np.clip(1 - dist / max(1.0, cell * 0.55), 0, 1) ** 0.5
    v = v * (0.82 + 0.18 * (1 - bump)) * (1 - edge * 0.55)
    v += rng.normal(0, 5, (H, W)).astype(np.float32)
    out = np.dstack([v * warm[0], v * warm[1], v * warm[2]])
    return out


@lru_cache(maxsize=4)
def _wsh_bg(W, H):
    """(石頭地面＋池邊石塊（池子挖空的 RGBA）, 池水底圖 RGB（只有池子範圍）, 池子遮罩 L)。快取。"""
    g = _wsh_geo(W, H)
    S, (x0, y0, x1, y1), rim, rad = g["S"], g["pool"], g["rim"], g["rad"]
    ground = _wsh_stones(W, H, S * 0.11, 801, 150, 196, (1.0, 0.96, 0.88))
    # 池邊：比較深的大石塊
    edge = _wsh_stones(W, H, S * 0.07, 802, 110, 160, (0.95, 0.96, 1.0))
    outer = Image.new("L", (W, H), 0)
    ImageDraw.Draw(outer).rounded_rectangle([x0 - rim, y0 - rim, x1 + rim, y1 + rim], radius=rad + rim, fill=255)
    pm = Image.new("L", (W, H), 0)
    ImageDraw.Draw(pm).rounded_rectangle([x0, y0, x1, y1], radius=rad, fill=255)
    oa = np.asarray(outer, np.float32)[..., None] / 255
    # 池邊石頭的陰影投在地上
    sh = cv2.GaussianBlur(np.asarray(outer, np.float32), (0, 0), S * 0.02) / 255
    sh = np.roll(np.roll(sh, int(S * 0.012), 0), int(S * 0.008), 1)
    ground *= (1 - 0.35 * sh)[..., None]
    # 池邊頂面亮一點、往外暗一點
    dm = cv2.distanceTransform(np.asarray(outer), cv2.DIST_L2, 5)
    lip = np.clip(dm / max(1, rim), 0, 1)
    edge *= (0.8 + 0.3 * np.sin(lip * math.pi))[..., None]
    rgb = ground * (1 - oa) + edge * oa
    a = 255 - np.asarray(pm)
    top = Image.fromarray(np.dstack([np.clip(rgb, 0, 255).astype(np.uint8), a]), "RGBA")
    # 池水：中間深、邊緣淺；池底馬賽克磚；靠邊有池邊投下的影子
    pw, ph = x1 - x0, y1 - y0
    yy, xx = np.mgrid[0:ph, 0:pw].astype(np.float32)
    pa = np.asarray(pm)[y0:y1, x0:x1]
    din = cv2.distanceTransform(pa, cv2.DIST_L2, 5)
    deep = np.clip(din / (S * 0.22), 0, 1)
    shallow, deepc = np.array([70, 170, 175], np.float32), np.array([18, 92, 118], np.float32)
    water = shallow * (1 - deep[..., None]) + deepc * deep[..., None]
    tile = S * 0.035
    grid = ((np.abs(((xx / tile) % 1) - 0.5) > 0.45) | (np.abs(((yy / tile) % 1) - 0.5) > 0.45)).astype(np.float32)
    rng = np.random.default_rng(803)
    tv = rng.uniform(-10, 10, (int(ph / tile) + 2, int(pw / tile) + 2)).astype(np.float32)
    tvar = tv[(yy / tile).astype(int), (xx / tile).astype(int)]
    water += (tvar[..., None] - grid[..., None] * 14) * np.array([0.6, 0.9, 1.0], np.float32)
    rimsh = np.exp(-din / max(1.0, S * 0.03))
    water *= (1 - 0.45 * rimsh)[..., None]
    return top, np.clip(water, 0, 255).astype(np.uint8), pa.copy()


def _wsh_coin(r, spin, seed):
    """一枚金幣（RGBA）：spin 0~1 = 翻面（橢圓扁度），有亮邊和反光。"""
    r = max(2, int(r))
    hh = max(1, int(r * max(0.12, abs(math.cos(spin * math.pi * 2)))))
    im = Image.new("RGBA", (r * 2 + 2, r * 2 + 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, cy = r + 1, r + 1
    d.ellipse([cx - r, cy - hh, cx + r, cy + hh], fill=(186, 140, 40, 255))
    d.ellipse([cx - int(r * 0.82), cy - int(hh * 0.82), cx + int(r * 0.82), cy + int(hh * 0.82)], fill=(236, 192, 72, 255))
    d.ellipse([cx - int(r * 0.5), cy - int(hh * 0.6), cx + int(r * 0.1), cy - int(hh * 0.1)], fill=(255, 238, 160, 255))
    return im


def _wsh_rest(g, k):
    """第 k 枚硬幣：落水的地方（照片附近）和最後躺在池底的地方（照片外圍）。"""
    rng = np.random.default_rng(k * 41 + 9)
    cx, cy = g["c"]
    hit = (cx + rng.uniform(-0.28, 0.28) * g["cw"], cy + rng.uniform(-0.25, 0.25) * g["ch"])
    an = rng.uniform(0, 2 * math.pi)
    x0, y0, x1, y1 = g["pool"]
    rx = min(g["cw"] * 0.5 + g["S"] * 0.05, (x1 - x0) * 0.46)
    ry = min(g["ch"] * 0.5 + g["S"] * 0.05, (y1 - y0) * 0.46)
    rest = (cx + math.cos(an) * rx * rng.uniform(1.0, 1.15), cy + math.sin(an) * ry * rng.uniform(1.0, 1.15))
    rest = (min(x1 - g["S"] * 0.04, max(x0 + g["S"] * 0.04, rest[0])), min(y1 - g["S"] * 0.04, max(y0 + g["S"] * 0.04, rest[1])))
    return hit, rest, float(rng.uniform(0, 1))


@_sc("許願池")
def _wsh_scene(x: Ctx):
    """每張：一枚硬幣從下面拋進池子（翻轉、先變大再變小）→「咚」水花＋一圈圈漣漪 → 照片在漣漪裡浮現、水光粼粼 →
    看照片 → 慢慢沉下去變暗。池底的硬幣越來越多。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["許願池"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _wsh_geo(W, H)
    S, (x0, y0, x1, y1) = g["S"], g["pool"]
    top, water, pa = _wsh_bg(W, H)
    pw, ph = x1 - x0, y1 - y0
    t_toss = min(0.7, seg * 0.2)
    t_out = min(0.45, seg * 0.13) if i < n - 1 else 0.0
    hit, rest, sd = _wsh_rest(g, i)
    tau = lt - t_toss                                              # 落水後幾秒
    reg = Image.fromarray(water).convert("RGBA")
    # 池底的硬幣：以前的 ＋ 很早就在的幾枚
    rng = np.random.default_rng(805)
    cr = S * 0.018
    old = [(rng.uniform(0.08, 0.92) * pw + x0, rng.uniform(0.08, 0.92) * ph + y0, rng.uniform(0, 1)) for _ in range(5)]
    for k in range(i + (1 if tau > 0.6 else 0)):
        _, r_, s_ = _wsh_rest(g, k)
        old.append((r_[0], r_[1], s_))
    for (cx_, cy_, s_) in old:
        cn = _wsh_coin(cr, 0.08 + s_ * 0.08, 0)
        _ac(reg, cn, int(cx_ - x0 - cn.width / 2), int(cy_ - y0 - cn.height / 2))
    # 照片：落水後在水裡浮現（有點偏水色），最後沉下去變暗
    vis = _e((tau - 0.05) / 0.6) if tau > 0.05 else 0.0
    if t_out and lt > seg - t_out:
        sink = _e((lt - (seg - t_out)) / t_out)
    else:
        sink = 0.0
    if vis > 0.01:
        cw, ch = g["cw"], g["ch"]
        sc_ = 0.95 + 0.05 * vis - 0.06 * sink
        w_, h_ = max(8, int(cw * sc_)), max(8, int(ch * sc_))
        ph_ = x.img(i, w_, h_).astype(np.float32)
        tint = np.array([40, 140, 160], np.float32)
        ph_ = ph_ * 0.84 + tint * 0.16
        ph_ *= (1 - 0.45 * sink)
        card = Image.fromarray(np.clip(ph_, 0, 255).astype(np.uint8)).convert("RGBA")
        cm = Image.new("L", card.size, 0)
        ImageDraw.Draw(cm).rounded_rectangle([0, 0, w_ - 1, h_ - 1], radius=max(2, int(S * 0.02)), fill=int(255 * vis * (1 - sink * 0.7)))
        card.putalpha(cm)
        cx, cy = g["c"]
        _ac(reg, card, int(cx - w_ / 2 - x0), int(cy - h_ / 2 - y0))
    arr = np.asarray(reg.convert("RGB"))
    # 水波：落水的漣漪（一圈一圈往外）＋一直有的輕輕晃動；位移在半解析度算再放大
    hw, hh = max(4, pw // 2), max(4, ph // 2)
    ys = np.linspace(0, ph, hh, dtype=np.float32)[:, None]
    xs = np.linspace(0, pw, hw, dtype=np.float32)[None, :]
    a0 = S * 0.0022
    dx = a0 * np.sin(ys / (S * 0.05) + x.lt * 1.7) + 0 * xs
    dy = a0 * np.sin(xs / (S * 0.06) + x.lt * 1.3) + 0 * ys
    bright = np.zeros((hh, hw), np.float32)
    if tau > 0:
        lam = S * 0.035
        v = S * 0.22
        hx, hy = hit[0] - x0, hit[1] - y0
        rr = np.sqrt((xs - hx) ** 2 + (ys - hy) ** 2) + 1e-3
        dd = rr - v * tau
        amp = S * 0.012 * math.exp(-tau / 1.1)
        wv = np.sin(dd / lam * 2 * math.pi) * np.exp(-(dd / (lam * 1.3)) ** 2) * (dd < lam * 1.5)
        dx += amp * wv * (xs - hx) / rr
        dy += amp * wv * (ys - hy) / rr
        bright = wv * min(1.0, amp / (S * 0.004)) * 16
    mx = cv2.resize(dx, (pw, ph), interpolation=cv2.INTER_LINEAR) + np.arange(pw, dtype=np.float32)[None, :]
    my = cv2.resize(dy, (pw, ph), interpolation=cv2.INTER_LINEAR) + np.arange(ph, dtype=np.float32)[:, None]
    arr = cv2.remap(arr, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    # 水光粼粼（四分之一解析度）＋漣漪亮邊
    qw, qh = max(4, pw // 4), max(4, ph // 4)
    qy = np.linspace(0, ph, qh, dtype=np.float32)[:, None] / S
    qx = np.linspace(0, pw, qw, dtype=np.float32)[None, :] / S
    ca = (np.sin(qx * 29 + x.lt * 1.1 + np.sin(qy * 21 + x.lt * 0.7) * 1.8) + np.sin(qy * 33 - x.lt * 0.9 + np.sin(qx * 17 - x.lt * 0.8) * 1.6))
    ca = np.clip(1 - np.abs(ca) / 0.28, 0, 1) ** 2 * 26
    ca = cv2.resize(ca.astype(np.float32), (pw, ph), interpolation=cv2.INTER_LINEAR)
    br = cv2.resize(bright.astype(np.float32), (pw, ph), interpolation=cv2.INTER_LINEAR)
    arr = np.clip(arr.astype(np.float32) + (ca + br)[..., None] * np.array([0.9, 1.0, 1.0], np.float32), 0, 255).astype(np.uint8)
    out = np.empty((H, W, 3), np.uint8)
    out[:] = 0
    out[y0:y1, x0:x1] = arr
    im = Image.fromarray(out).convert("RGBA")
    im.alpha_composite(top)
    d = _dr(im)
    # 落水的水花
    if 0 <= tau < 0.55:
        p = tau / 0.55
        rng = np.random.default_rng(i * 23 + 1)
        for _ in range(22):
            an = rng.uniform(0, 2 * math.pi)
            sp = rng.uniform(0.03, 0.09) * S
            px = hit[0] + math.cos(an) * sp * p
            py = hit[1] + math.sin(an) * sp * p * 0.8 - math.sin(p * math.pi) * S * 0.03
            rr_ = rng.uniform(1.5, 3.5) * S / 720 * (1 - p * 0.6)
            d.ellipse([int(px - rr_), int(py - rr_), int(px + rr_) + 1, int(py + rr_) + 1], fill=(235, 250, 255, int(230 * (1 - p))))
        rw = S * (0.01 + 0.05 * p)
        d.ellipse([int(hit[0] - rw), int(hit[1] - rw * 0.8), int(hit[0] + rw), int(hit[1] + rw * 0.8)],
                  outline=(240, 252, 255, int(200 * (1 - p))), width=max(1, int(S * 0.004)))
    # 拋過來的硬幣（從畫面下面，先變大再變小，一直翻）
    if lt < t_toss:
        p = lt / t_toss
        sx_, sy_ = W * (0.5 + (0.12 if i % 2 else -0.12)), H * 1.06
        px = sx_ + (hit[0] - sx_) * p
        py = sy_ + (hit[1] - sy_) * (1 - (1 - p) ** 1.6)
        sc_ = 1.6 + 1.6 * math.sin(p * math.pi) * 0.8 - 0.8 * p
        cn = _wsh_coin(cr * sc_, p * 3.2 + sd, 0)
        _ac(im, cn, int(px - cn.width / 2), int(py - cn.height / 2))
        if p > 0.15:
            sp = _gsp(cr * sc_ * 1.6, (255, 230, 150))
            sp2 = sp.copy()
            sp2.putalpha(sp.getchannel("A").point(lambda v_: int(v_ * 0.35)))
            _ac(im, sp2, int(px - sp.width / 2), int(py - sp.height / 2))
    # 字（白字深藍邊）
    line = ps[-1] if (i == n - 1 and len(ps) < n) else ps[i % len(ps)]
    ta = _out((tau - 0.5) / 0.5) if tau > 0.5 else 0.0
    if t_out and lt > seg - t_out:
        ta *= max(0.0, 1 - (lt - (seg - t_out)) / t_out)
    if ta > 0:
        k_ = _k(line, "title")
        fs = min(_fit(line, k_, g["text_w"], g["text_h"]), int(S * 0.1))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.02), line, fs, fill=(255, 255, 255), kind=k_, stroke=max(2, fs // 9),
              stroke_fill=(14, 60, 84), alpha=int(255 * ta))
    return _np(im)


SCENES.update({
    "超市結帳": (5, "今天的收穫|生活的小確幸|每一刻都值得|謝謝光臨",
             "超市收銀台：每張照片像商品一樣在輸送帶上滑過來，掃描器紅光一掃「嗶」一聲亮綠燈，照片跳起來變大給你看，"
             "看完滑進購物袋，價格螢幕跳號（購物、生活 Vlog、美食、日常；字：一張一句）"),
})
NAMES[:] = ["無"] + list(SCENES)


# -------- 超市結帳
def _chk_geo(W, H):
    land = W >= H * 1.15
    S = min(W, H)
    if land:
        top = H * 0.7
        belt = H * 0.08
        ch = H * 0.5
        cw = min(ch * 4 / 3, W * 0.48)
        c = (W * 0.45, H * 0.37)
        pch = H * 0.22
        scan_x = W * 0.6
        text, tw, th = (W * 0.5, H * 0.905), W * 0.7, H * 0.1
        led = (W * 0.79, H * 0.1, W * 0.96, H * 0.24)
    else:
        top = H * 0.64
        belt = H * 0.055
        cw = W * 0.78
        ch = min(cw * 1.1, H * 0.38)
        c = (W * 0.5, H * 0.36)
        pch = H * 0.14
        scan_x = W * 0.66
        text, tw, th = (W * 0.5, H * 0.84), W * 0.88, S * 0.11
        led = (W * 0.56, H * 0.035, W * 0.95, H * 0.11)
    pcw = pch * 4 / 3
    return dict(land=land, S=S, top=int(top), belt=max(4, int(belt)), cw=int(cw), ch=int(ch), c=c, pcw=int(pcw), pch=int(pch),
                scan_x=scan_x, text=text, text_w=tw, text_h=th, led=tuple(int(v) for v in led))


def _chk_rect(d, box, fill):
    """畫矩形（座標先轉整數、確定右下 ≥ 左上：很小的畫面也不會出錯）。"""
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    d.rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], fill=fill)


@lru_cache(maxsize=4)
def _chk_bg(W, H):
    """超市背景：模糊的貨架（一排排彩色商品）、天花板燈、收銀台（不鏽鋼檯面、輸送帶槽、深色前板、掃描玻璃、價格螢幕的桿子）。不透明 RGBA。"""
    g = _chk_geo(W, H)
    S, top, belt = g["S"], g["top"], g["belt"]
    w4, h4 = max(8, W // 4), max(8, top // 4)
    rng = np.random.default_rng(901)
    a = np.empty((h4, w4, 3), np.float32)
    a[:] = (236, 232, 222)
    rows = 5
    for r in range(rows):                                         # 貨架上的商品
        y0 = int(h4 * (0.18 + r * 0.16))
        y1 = int(y0 + h4 * 0.11)
        x = 0
        while x < w4:
            bw = int(rng.uniform(0.012, 0.03) * w4) + 1
            col = rng.choice(np.array([[220, 60, 50], [60, 140, 220], [250, 200, 60], [80, 170, 90], [240, 140, 50],
                                       [200, 200, 210], [150, 80, 160]], np.float32))
            hh = int((y1 - y0) * rng.uniform(0.6, 1.0))
            a[y1 - hh:y1, x:x + bw] = col * rng.uniform(0.8, 1.05)
            x += bw + 1
        a[y1:y1 + max(1, h4 // 60)] = (160, 160, 165)              # 層板
    a[: int(h4 * 0.1)] = (250, 250, 248)                          # 天花板
    a = cv2.GaussianBlur(a, (0, 0), max(1.0, S / 4 * 0.02))
    gray = a.mean(axis=2, keepdims=True)
    a = a * 0.65 + gray * 0.35                                      # 遠處貨架淡一點，不要搶照片
    a = cv2.resize(a, (W, top), interpolation=cv2.INTER_LINEAR)
    yy = np.linspace(0, 1, top, dtype=np.float32)[:, None, None]
    a = a * (0.78 + 0.22 * (1 - yy)) * 0.95
    full = np.empty((H, W, 3), np.float32)
    full[:top] = a
    full[top:] = (52, 56, 62)                                      # 前板
    xx = np.arange(W, dtype=np.float32)[None, :]
    full[top:] *= (0.85 + 0.15 * np.cos((xx / W - 0.5) * 2))[..., None]
    im = Image.fromarray(np.clip(full, 0, 255).astype(np.uint8)).convert("RGBA")
    d = _dr(im)
    for k in range(4):                                             # 天花板燈（柔光）
        cx = (k + 0.5) / 4 * W
        sp = _gsp(S * 0.06, (255, 250, 235))
        _ac(im, sp, int(cx - sp.width / 2), int(top * 0.05 - sp.height / 2))
    d = _dr(im)
    lip = max(2, int(S * 0.012))
    _chk_rect(d, [0, top - lip, W - 1, top], fill=(200, 204, 210, 255))             # 不鏽鋼檯面邊
    _chk_rect(d, [0, top - lip, W - 1, top - lip + max(1, lip // 3)], fill=(240, 242, 246, 255))
    _chk_rect(d, [0, top, W - 1, top + belt], fill=(28, 28, 30, 255))                # 輸送帶
    _chk_rect(d, [0, top + belt, W - 1, top + belt + max(2, lip)], fill=(170, 174, 180, 255))
    st = top + belt + max(2, lip) + max(2, int(S * 0.025))           # 前板上的紅色裝飾條
    _chk_rect(d, [0, st, W - 1, st + max(2, int(S * 0.012))], fill=(196, 36, 44, 255))
    _chk_rect(d, [0, st + max(2, int(S * 0.012)) + max(1, int(S * 0.005)), W - 1,
                 st + max(2, int(S * 0.012)) + max(1, int(S * 0.005)) + max(1, int(S * 0.004))], fill=(230, 200, 80, 255))
    # 掃描玻璃（在輸送帶右邊）
    sx = int(g["scan_x"])
    gw = int(g["pcw"] * 0.7)
    _chk_rect(d, [sx - gw // 2, top + 1, sx + gw // 2, top + belt - 1], fill=(40, 30, 34, 255))
    _chk_rect(d, [sx - gw // 2 + 2, top + 3, sx + gw // 2 - 2, top + belt - 3], fill=(90, 20, 26, 255))
    # 價格螢幕的桿子＋外框
    x0, y0, x1, y1 = g["led"]
    pole = max(3, int(S * 0.012))
    px = (x0 + x1) // 2
    _chk_rect(d, [px - pole // 2, y1, px + pole // 2, top - lip], fill=(70, 72, 78, 255))
    d.rounded_rectangle([x0 - pole, y0 - pole, x1 + pole, y1 + pole], radius=pole * 2, fill=(60, 62, 68, 255))
    _chk_rect(d, [x0, y0, x1, y1], fill=(8, 14, 10, 255))
    return im


@lru_cache(maxsize=16)
def _chk_belt(W, bh, ph):
    """輸送帶的橫紋（ph = 0~1 的相位，量化成 24 格快取）。"""
    xs = np.arange(W, dtype=np.float32)
    per = max(6.0, bh * 0.9)
    v = ((xs / per + ph) % 1.0 < 0.1).astype(np.float32)
    row = 28 + v * 26
    arr = np.repeat(np.repeat(row[None, :, None], bh, 0), 3, 2)
    yy = np.linspace(0, 1, bh, dtype=np.float32)[:, None, None]
    arr = arr * (0.75 + 0.5 * np.sin(yy * math.pi))
    return np.clip(arr, 0, 255).astype(np.uint8)


def _chk_card(x, i, w, h, S):
    """商品卡：白邊照片＋右下角條碼貼紙。"""
    b = max(2, int(min(w, h) * 0.04))
    card = _card_img(x.img(i, max(4, w - 2 * b), max(4, h - 2 * b)), b)
    d = ImageDraw.Draw(card)
    lw, lh = max(10, int(w * 0.26)), max(6, int(h * 0.14))
    x0, y0 = card.width - b - lw - max(1, b // 2), card.height - b - lh - max(1, b // 2)
    _chk_rect(d, [x0, y0, x0 + lw, y0 + lh], fill=(255, 255, 255, 255))
    rng = random.Random(i * 7 + 3)
    xx = x0 + max(1, lw // 12)
    while xx < x0 + lw - max(1, lw // 12):
        bw = max(1, int(round(rng.choice((1, 1, 2, 3)) * lw / 70)))
        if rng.random() < 0.6:
            _chk_rect(d, [int(xx), y0 + max(1, lh // 8), int(xx) + bw - 1, y0 + lh - max(2, lh // 4)], fill=(20, 20, 20, 255))
        xx += bw + max(1, int(round(lw / 70)))
    return card


@_sc("超市結帳")
def _chk_scene(x: Ctx):
    """每張：照片（商品卡）在輸送帶上滑到掃描器 → 紅光一掃「嗶」亮綠燈、螢幕跳號 → 照片跳起來變大 → 看完縮小滑到右邊（進購物袋）。"""
    W, H = x.W, x.H
    ps = _parts(x.text, SCENES["超市結帳"][1], 1)
    n = max(1, min(6, len(x.media)))
    i, q = _seg(x, n)
    seg = x.dur / n
    lt = q * seg
    g = _chk_geo(W, H)
    S, top, belt = g["S"], g["top"], g["belt"]
    im = _chk_bg(W, H).copy()
    t_in = min(0.8, seg * 0.24)
    t_scan = min(0.35, seg * 0.1)
    t_up = min(0.45, seg * 0.13)
    t_out = min(0.45, seg * 0.13) if i < n - 1 else 0.0
    moving = lt < t_in or (t_out and lt > seg - t_out)
    # 輸送帶（在動的時候紋路往右跑）
    ph = round(((x.lt * 1.2) % 1.0) * 24) / 24 if moving else round(((min(lt, t_in) + i * seg) * 1.2 % 1.0) * 24) / 24
    gw = int(g["pcw"] * 0.7)
    sx = int(g["scan_x"])
    arr = np.asarray(im).copy()
    bl = _chk_belt(W, max(2, belt - 2), ph)
    rgb = arr[top + 1:top + 1 + bl.shape[0], :, :3]
    keep = rgb[:, max(0, sx - gw // 2):sx + gw // 2 + 1].copy()
    rgb[:] = bl[:rgb.shape[0]]
    rgb[:, max(0, sx - gw // 2):sx + gw // 2 + 1] = keep
    im = Image.fromarray(arr, "RGBA")
    d = _dr(im)
    # 價格螢幕：第幾件（掃到以後跳號）
    scanned = i + (1 if lt >= t_in + t_scan * 0.5 else 0)
    x0, y0, x1, y1 = g["led"]
    led = f"{scanned:02d} 件" if g["land"] or (x1 - x0) > S * 0.2 else f"{scanned:02d}"
    fs = max(8, int((y1 - y0) * 0.62))
    fs = min(fs, _fit(led, "title", (x1 - x0) * 0.86, (y1 - y0) * 0.7))
    _text(im, ((x0 + x1) / 2, (y0 + y1) / 2), led, fs, fill=(90, 255, 120), kind="title")
    # 商品卡的位置
    pcw, pch = g["pcw"], g["pch"]
    by = top - pch * 0.5 + max(1, belt * 0.15)
    ccx, ccy = g["c"]
    if lt < t_in:
        k_up, bx = 0.0, -pcw * 0.7 + (sx + pcw * 0.7) * _out(lt / t_in)
    elif lt < t_in + t_scan:
        k_up, bx = 0.0, sx
    else:
        k_up = _back((lt - t_in - t_scan) / t_up, 1.3) if lt < t_in + t_scan + t_up else 1.0
        bx = sx
    if t_out and lt > seg - t_out:
        p = _e((lt - (seg - t_out)) / t_out)
        k_up = 1 - p
        bx = sx + (W + pcw - sx) * p
    # 掃描紅光（從掃描器往上扇形掃）＋嗶的綠光
    if t_in * 0.8 < lt < t_in + t_scan:
        p = (lt - t_in * 0.8) / (t_in * 0.2 + t_scan)
        ly = top - pch * (0.15 + 0.85 * abs(math.sin(p * math.pi * 2)))
        for k in range(3):
            d.line([(sx - gw * 0.4, top + belt * 0.4), (sx - pcw * 0.55 + k * pcw * 0.55, ly)], fill=(255, 30, 30, 150), width=max(1, int(S * 0.003)))
    if t_in + t_scan * 0.4 < lt < t_in + t_scan + 0.5:
        p = (lt - t_in - t_scan * 0.4) / (t_scan * 0.6 + 0.5)
        sp = _gsp(S * 0.05, (80, 255, 120))
        sp2 = sp.copy()
        sp2.putalpha(sp.getchannel("A").point(lambda v_, f=1 - p: int(v_ * f)))
        _ac(im, sp2, int(x1 - sp.width / 2), int(y0 - sp.height / 2))
        _ac(im, sp2, int(sx - sp.width / 2), int(top + belt / 2 - sp.height / 2))
    # 商品卡：輸送帶上（小）→ 跳起來（大）
    ku = max(0.0, k_up)
    cwk = int(pcw + (g["cw"] - pcw) * ku)
    chk = int(pch + (g["ch"] - pch) * ku)
    px = bx + (ccx - bx) * min(1.0, ku) if not (t_out and lt > seg - t_out) else bx + (ccx - sx) * min(1.0, ku)
    py = by + (ccy - by) * min(1.0, ku)
    card = _chk_card(x, i, max(8, cwk), max(8, chk), S)
    tilt = (-2.0 if i % 2 == 0 else 2.0) * min(1.0, ku)
    _drop(im, card, px, py, tilt, shadow=0.35 + 0.25 * min(1.0, ku))
    # 字（白字，在深色前板上）
    line = ps[-1] if (i == n - 1 and len(ps) < n) else ps[i % len(ps)]
    ta = _out((lt - t_in - t_scan - t_up * 0.6) / 0.5) if lt > t_in + t_scan + t_up * 0.6 else 0.0
    if t_out and lt > seg - t_out:
        ta *= max(0.0, 1 - (lt - (seg - t_out)) / t_out)
    if ta > 0:
        k_ = _k(line, "title")
        fs = min(_fit(line, k_, g["text_w"], g["text_h"]), int(S * 0.1))
        tx, ty = g["text"]
        _text(im, (tx, ty + (1 - ta) * S * 0.02), line, fs, fill=(255, 255, 255), kind=k_, stroke=max(2, fs // 10),
              stroke_fill=(200, 30, 40), alpha=int(255 * ta))
    return _np(im)
