"""專業範本（範本引擎 2.0）：照剪映 / Filmora 範本的做法，每個範本都是一份「分鏡劇本」。

每一段（slot）都寫好：
  長度（幾拍，踩在音樂節拍上）、鏡頭動作（關鍵影格：推近、衝擊推近、甩入、飄移、3D 推近…）、
  變速（影片：英雄時刻、子彈時間…）、進場轉場、節拍重擊（閃白、震動、故障、光速線、漏光…）、
  拼貼（一段放 2~3 張照片的照片快閃）、大字卡點文字。
整支片：調色（濾鏡 + LUT + 對比飽和色溫暗角顆粒）、疊加（漏光、灰塵、散景、黑邊）、片頭序列、片尾。

build_pro(p, name, media, music, title, beats, durations, music_dur) 會把時間軸重排成一整支影片。
"""
from __future__ import annotations

import os
import random

from .model import Clip, Project

# ---------------------------------------------------------------- 鏡頭動作（回傳關鍵影格；d = 這段長度）
E_IO, E_IN, E_OUT, E_LIN, E_BOUNCE = "慢進慢出", "慢進", "慢出", "線性", "彈跳"


def _kf(t, ease=E_IO, **kw):
    k = {"t": round(max(0.0, t), 3), "ease": ease}
    k.update({a: round(b, 4) for a, b in kw.items()})
    return k


def move_keys(name: str, d: float, rnd: random.Random) -> list:
    s = 1.0
    if name == "推近":
        return [_kf(0, scale=1.0), _kf(d, scale=1.16)]
    if name == "拉遠":
        return [_kf(0, scale=1.2), _kf(d, scale=1.02)]
    if name == "3D推近":
        return [_kf(0, E_IN, scale=1.0), _kf(d, scale=1.34)]
    if name == "衝擊推近":
        return [_kf(0, E_OUT, scale=1.32), _kf(min(0.3, d * 0.4), E_LIN, scale=1.06), _kf(d, scale=1.12)]
    if name == "衝擊拉遠":
        return [_kf(0, E_OUT, scale=0.86), _kf(min(0.3, d * 0.4), E_LIN, scale=1.04), _kf(d, scale=1.0)]
    if name == "左飄":
        return [_kf(0, E_LIN, scale=1.14, x=0.04), _kf(d, scale=1.14, x=-0.04)]
    if name == "右飄":
        return [_kf(0, E_LIN, scale=1.14, x=-0.04), _kf(d, scale=1.14, x=0.04)]
    if name == "上搖":
        return [_kf(0, E_LIN, scale=1.14, y=0.035), _kf(d, scale=1.14, y=-0.035)]
    if name == "下搖":
        return [_kf(0, E_LIN, scale=1.14, y=-0.035), _kf(d, scale=1.14, y=0.035)]
    if name == "旋轉推近":
        r = rnd.choice((-6, 6))
        return [_kf(0, E_OUT, scale=1.28, rotation=r), _kf(min(0.6, d * 0.6), scale=1.08, rotation=0), _kf(d, scale=1.12)]
    if name == "甩入左":
        return [_kf(0, E_OUT, x=0.35, rotation=5, scale=1.1), _kf(min(0.28, d * 0.4), x=0, rotation=0, scale=1.06),
                _kf(d, scale=1.1)]
    if name == "甩入右":
        return [_kf(0, E_OUT, x=-0.35, rotation=-5, scale=1.1), _kf(min(0.28, d * 0.4), x=0, rotation=0, scale=1.06),
                _kf(d, scale=1.1)]
    if name == "掉落":
        return [_kf(0, E_BOUNCE, y=-0.6, scale=1.05), _kf(min(0.5, d * 0.5), y=0, scale=1.05), _kf(d, scale=1.08)]
    if name == "彈出":
        return [_kf(0, E_BOUNCE, scale=0.7), _kf(min(0.45, d * 0.5), scale=1.04), _kf(d, scale=1.08)]
    if name == "呼吸":
        return [_kf(0, scale=1.04), _kf(d / 2, scale=1.1), _kf(d, scale=1.04)]
    if name == "慢推":
        return [_kf(0, E_LIN, scale=1.02), _kf(d, scale=1.09)]
    if name == "斜推":
        sx = rnd.choice((-1, 1))
        return [_kf(0, E_LIN, scale=1.08, x=0.03 * sx, y=0.02), _kf(d, scale=1.2, x=-0.03 * sx, y=-0.02)]
    return []


def shake_keys(base: list, amp=0.02, dur=0.35, rnd=None) -> list:
    """在開頭加上震動（疊在原本的動作上）。"""
    rnd = rnd or random.Random(1)
    s0 = base[0].get("scale", 1.08) if base else 1.08
    ks = []
    n = 7
    for i in range(n):
        t = dur * i / n
        a = amp * (1 - i / n)
        ks.append(_kf(t, E_LIN, x=rnd.uniform(-a, a), y=rnd.uniform(-a, a), scale=max(1.06, s0)))
    ks.append(_kf(dur, E_LIN, x=0, y=0, scale=max(1.06, s0)))
    rest = [k for k in base if k["t"] > dur]
    if base and not rest:
        rest = [dict(base[-1], t=max(dur + 0.05, base[-1]["t"]))]
    return ks + rest


# ---------------------------------------------------------------- 範本定義
def P(cat, desc, slots, moves, trans, hits=("無",), speeds=("",), grade=None, overlays=(), frame="",
      pre=(), title="大標題淡入", outro="謝謝觀看", words=None, word_style="綜藝大字", word_in="逐字從大落下",
      word_every=0, chapter="", bpm=100, collage=0, flash="#FFFFFF", title_over=True):
    return dict(cat=cat, desc=desc, slots=list(slots), moves=list(moves), trans=list(trans), hits=list(hits),
                speeds=list(speeds), grade=grade or {}, overlays=list(overlays), frame=frame, pre=list(pre),
                title=title, outro=outro, words=list(words or []), word_style=word_style, word_in=word_in,
                word_every=word_every, chapter=chapter, bpm=bpm, collage=collage, flash=flash, title_over=title_over)


G = dict  # 調色


PRO = {
    # ---------------- 節拍卡點
    "卡點變速": P("節拍卡點", "跟著節拍快慢變速、衝擊推近、閃白", [2, 1, 1, 2, 1, 1, 2],
              ["衝擊推近", "甩入左", "衝擊推近", "甩入右", "3D推近"], [("無", 0), ("閃白", 0.25), ("縮放模糊", 0.4)],
              hits=("閃白", "震動", "無", "光速線"), speeds=("英雄時刻", "閃進", "子彈時間"),
              grade=G(filter="高對比", filter_amount=0.7, contrast=0.15, saturation=0.1, vignette=0.3),
              overlays=[("灰塵粒子", 0.5, "濾色")], title="疊影衝擊標題", outro="謝謝觀看", bpm=120),
    "節奏快閃": P("節拍卡點", "一拍一張，閃白加震動，大字卡點", [1, 1, 1, 1, 2],
              ["衝擊推近", "衝擊拉遠", "旋轉推近", "衝擊推近"], [("無", 0)],
              hits=("閃白", "震動", "RGB", "閃白"), grade=G(filter="鮮豔", filter_amount=0.7, contrast=0.12),
              words=["GO", "WOW", "YES", "COOL", "FUN"], word_every=4, title="疊影衝擊標題", bpm=128),
    "重拍衝擊": P("節拍卡點", "重拍時畫面衝擊放大、黑白閃爍", [2, 2, 1, 1, 2],
              ["衝擊推近", "3D推近", "衝擊拉遠"], [("閃黑", 0.2), ("無", 0), ("故障過渡", 0.3)],
              hits=("震動", "故障", "閃白"), speeds=("閃進", "英雄時刻"),
              grade=G(filter="高對比黑白", filter_amount=0.5, contrast=0.2), overlays=[("灰塵粒子", 0.6, "濾色")],
              title="懸疑故障標題", outro="劇終", bpm=110),
    "光速穿越": P("節拍卡點", "光速線、縮放穿越轉場、霓虹色", [2, 2, 2, 1, 1],
              ["3D推近", "衝擊推近", "3D推近"], [("光速線", 0.4), ("推擠縮放", 0.4), ("縮放模糊", 0.4)],
              hits=("光速線", "閃白"), speeds=("閃進",), grade=G(lut="賽博霓虹", lut_amount=0.6, saturation=0.15),
              overlays=[("光速隧道", 0.18, "濾色")], title="科技掃描標題", bpm=124),
    "照片快閃": P("節拍卡點", "照片拼貼一張張跳出來，搭配大字", [2, ("C3", 4), 2, 2, ("C2", 4)],
              ["彈出", "衝擊推近", "掉落"], [("無", 0), ("閃白", 0.2)], hits=("閃白", "無"),
              grade=G(filter="日系清新", filter_amount=0.6), words=["美好", "日常", "開心", "紀念"], word_every=3,
              word_style="可愛粉紅", word_in="逐字彈跳落下", title="圓形徽章標題", bpm=112, collage=1),
    "動感拼貼": P("節拍卡點", "大量拼貼、彈跳、彩色", [("C3", 4), 2, ("C2", 4), 1, 1],
              ["彈出", "掉落", "衝擊推近"], [("無", 0), ("方格擴散", 0.3)], hits=("閃白", "震動"),
              grade=G(filter="鮮豔", filter_amount=0.6, saturation=0.1), overlays=[("彩帶", 0.7, "一般")],
              title="分割揭示標題", bpm=118, collage=1),
    # ---------------- 電影感
    "好萊塢預告": P("電影感", "出品字卡、黑邊、青橙調色、慢推、重擊黑場", [4, 4, 2, 2, 4, 8],
               ["慢推", "斜推", "3D推近", "左飄"], [("閃黑", 0.3), ("黑場過渡", 0.6), ("膠片燒毀", 0.6)],
               hits=("無", "閃白", "無", "震動"), speeds=("子彈時間", "慢慢減速"),
               grade=G(lut="電影青橙", lut_amount=0.8, contrast=0.12, vignette=0.35),
               overlays=[("灰塵粒子", 0.35, "濾色"), ("漏光暖橘", 0.18, "濾色")], frame="電影黑邊",
               pre=["電影出品字卡"], title="電影主標題", outro="片尾畫面縮小名單", bpm=90),
    "史詩鉅作": P("電影感", "史詩標題、火花、慢動作、重低音衝擊", [8, 4, 4, 2, 2, 8],
              ["3D推近", "慢推", "斜推"], [("黑場過渡", 0.8), ("光暈過渡", 0.6), ("閃白", 0.25)],
              hits=("無", "震動", "閃白"), speeds=("子彈時間", "英雄時刻"),
              grade=G(lut="電影青橙", lut_amount=0.7, contrast=0.18, saturation=-0.1, vignette=0.4),
              overlays=[("金粉", 0.5, "濾色")], frame="電影黑邊", pre=["電影出品字卡", "主演字卡"],
              title="史詩標題", outro="未完待續", bpm=80),
    "懸疑驚悚": P("電影感", "冷色、故障、閃黑、黑邊", [4, 2, 2, 4, 1, 1, 4],
              ["慢推", "上搖", "3D推近"], [("閃黑", 0.25), ("故障過渡", 0.35), ("RGB分離", 0.3)],
              hits=("故障", "無", "閃白"), grade=G(lut="冬日冷藍", lut_amount=0.7, contrast=0.2, saturation=-0.3, vignette=0.5),
              overlays=[("灰塵粒子", 0.5, "濾色")], frame="電影黑邊", title="懸疑故障標題", outro="未完待續", bpm=96),
    "文藝電影": P("電影感", "柔和底片、慢慢飄移、溶接", [8, 8, 4, 8],
              ["左飄", "右飄", "慢推", "上搖"], [("淡入淡出", 1.0), ("亮度溶解", 1.0)],
              grade=G(lut="褪色底片", lut_amount=0.7, contrast=-0.05, grain=0.25, vignette=0.3),
              overlays=[("散景光斑暖", 0.25, "濾色")], frame="電影黑邊", title="模糊聚焦標題", outro="劇終", bpm=80),
    "黑白經典": P("電影感", "黑白、默片字卡、老電影刮痕", [4, 4, 4, 8],
              ["慢推", "左飄", "右飄"], [("黑場過渡", 0.8), ("淡入淡出", 0.8)],
              grade=G(lut="黑白經典", lut_amount=1.0, contrast=0.15, grain=0.35, vignette=0.45),
              overlays=[("灰塵粒子", 0.7, "濾色")], pre=["默片字卡"], title="大標題淡入", outro="劇終", bpm=84),
    "動作大片": P("電影感", "快切、甩鏡、震動、變速", [2, 2, 1, 1, 2, 4],
              ["甩入左", "甩入右", "衝擊推近", "3D推近"], [("鏡頭甩動左", 0.4), ("鏡頭甩動上", 0.4), ("閃白", 0.2)],
              hits=("震動", "閃白", "震動", "光速線"), speeds=("英雄時刻", "閃進", "子彈時間"),
              grade=G(filter="動作片", filter_amount=0.8, contrast=0.2, vignette=0.3), frame="電影黑邊",
              title="疊影衝擊標題", outro="未完待續", bpm=128),
    # ---------------- 旅行 Vlog
    "旅行日記": P("旅行 Vlog", "地點標籤、甩鏡轉場、明亮調色", [4, 2, 2, 4, 2, 2],
              ["右飄", "甩入左", "推近", "斜推"], [("鏡頭甩動左", 0.4), ("向左推", 0.4), ("縮放模糊", 0.4)],
              hits=("無", "閃白"), speeds=("閃進",), grade=G(filter="藍天", filter_amount=0.6, saturation=0.12),
              overlays=[("漏光暖橘", 0.2, "濾色")], chapter="地圖釘地點", title="分割揭示標題", outro="謝謝觀看", bpm=110),
    "公路電影": P("旅行 Vlog", "日落暖調、寬銀幕、慢慢飄移", [4, 4, 8, 4],
              ["左飄", "右飄", "3D推近"], [("漏光過渡", 0.8), ("淡入淡出", 0.8)],
              grade=G(lut="日落", lut_amount=0.7, contrast=0.08, vignette=0.3), overlays=[("漏光金色", 0.3, "濾色")],
              frame="電影黑邊", chapter="旅行路線", title="字距收縮標題", outro="謝謝觀看", bpm=92),
    "城市夜遊": P("旅行 Vlog", "霓虹、冷色、光斑、快切", [2, 2, 2, 1, 1, 4],
              ["推近", "甩入右", "3D推近"], [("光暈過渡", 0.4), ("RGB分離", 0.3), ("閃白", 0.2)],
              hits=("無", "光速線"), grade=G(lut="賽博霓虹", lut_amount=0.6, contrast=0.15),
              overlays=[("散景光斑冷", 0.35, "濾色")], title="霓虹標題", outro="劇終", bpm=118),
    "海島假期": P("旅行 Vlog", "夏日清新、泡泡、彈跳", [4, 2, 2, ("C2", 4), 4],
              ["右飄", "彈出", "推近"], [("水波", 0.6), ("向右推", 0.4)], hits=("無", "閃白"),
              grade=G(lut="夏日", lut_amount=0.7, saturation=0.12), overlays=[("泡泡", 0.5, "一般")],
              chapter="天氣卡", title="手寫底線標題", bpm=106, collage=1),
    "山林探險": P("旅行 Vlog", "森林綠、3D 推近、光束", [4, 4, 2, 2, 8],
              ["3D推近", "上搖", "左飄"], [("縮放模糊", 0.5), ("淡入淡出", 0.6)],
              grade=G(filter="森林", filter_amount=0.7, contrast=0.1), overlays=[("太陽光束", 0.35, "濾色")],
              chapter="地圖釘地點", title="史詩標題", outro="未完待續", bpm=96),
    # ---------------- 回憶溫馨
    "溫馨回憶": P("回憶溫馨", "暖色、漏光、慢慢推近、章節", [4, 4, 4, 8],
              ["慢推", "左飄", "右飄", "上搖"], [("漏光過渡", 0.9), ("淡入淡出", 0.9)],
              grade=G(lut="柯達暖調", lut_amount=0.7, vignette=0.25), overlays=[("漏光暖橘", 0.25, "濾色")],
              chapter="電影章節卡", title="光線掃過金字", outro="特別感謝", bpm=84),
    "時光相簿": P("回憶溫馨", "拼貼相簿、拍立得、溫暖", [4, ("C3", 6), 4, ("C2", 6)],
              ["慢推", "彈出", "左飄"], [("翻頁", 0.8), ("淡入淡出", 0.8)],
              grade=G(lut="褪色底片", lut_amount=0.5, grain=0.15), overlays=[("散景光斑暖", 0.3, "濾色")],
              title="圓形徽章標題", outro="特別感謝", bpm=88, collage=1),
    "家庭紀錄片": P("回憶溫馨", "紀錄片風格、日期卡、穩重", [8, 4, 4, 8],
               ["慢推", "斜推", "上搖"], [("淡入淡出", 1.0), ("黑場過渡", 0.8)],
               grade=G(lut="柯達暖調", lut_amount=0.5, contrast=0.05), frame="電影黑邊", chapter="日期卡",
               pre=["電影出品字卡"], title="電影主標題", outro="名單捲動", bpm=80),
    "阿公阿嬤": P("回憶溫馨", "泛黃老照片、慢、默片字卡", [8, 8, 8],
              ["慢推", "左飄", "右飄"], [("淡入淡出", 1.2)],
              grade=G(lut="復古褐色", lut_amount=0.8, grain=0.3, vignette=0.45), overlays=[("灰塵粒子", 0.6, "濾色")],
              pre=["默片字卡"], title="年代時間字卡", outro="特別感謝", bpm=72),
    "寶寶成長": P("回憶溫馨", "粉彩、泡泡、彈跳、可愛大字", [4, 2, 2, ("C2", 4), 4],
              ["彈出", "掉落", "呼吸"], [("圓點轉場", 0.6), ("愛心展開", 0.6)], hits=("無",),
              grade=G(filter="粉彩", filter_amount=0.7), overlays=[("泡泡", 0.45, "一般")],
              words=["好可愛", "長大了", "第一次", "笑一個"], word_every=3, word_style="可愛粉紅",
              word_in="逐字彈跳落下", chapter="章節大編號", title="圓形徽章標題", bpm=100, collage=1),
    # ---------------- 婚禮浪漫
    "婚禮電影": P("婚禮浪漫", "柔焦、散景、慢動作、金字", [8, 4, 4, 8],
              ["慢推", "左飄", "右飄", "3D推近"], [("亮度溶解", 1.0), ("光暈過渡", 0.8)],
              speeds=("子彈時間", "慢慢減速"), grade=G(filter="柔光人像", filter_amount=0.7, contrast=-0.05),
              overlays=[("散景光斑暖", 0.35, "濾色"), ("金粉", 0.35, "濾色")], frame="電影黑邊",
              title="光線掃過金字", outro="兩欄名單", bpm=76),
    "浪漫告白": P("婚禮浪漫", "粉紅、愛心飄落、金句", [4, 4, 4, 4],
              ["慢推", "呼吸", "右飄"], [("愛心展開", 0.8), ("淡入淡出", 0.8)],
              grade=G(lut="日落", lut_amount=0.5, saturation=0.05), overlays=[("愛心飄落", 0.6, "一般")],
              words=["愛你", "一輩子", "謝謝你"], word_every=3, word_style="霓虹粉", word_in="逐字模糊聚焦",
              title="手寫底線標題", outro="引號引言", bpm=84),
    "週年紀念": P("婚禮浪漫", "金色、拼貼、溫柔推近", [4, ("C2", 6), 4, 8],
              ["慢推", "彈出", "左飄"], [("光暈過渡", 0.8), ("翻頁", 0.8)],
              grade=G(lut="柯達暖調", lut_amount=0.6), overlays=[("金粉", 0.4, "濾色")],
              title="雙線框標題", outro="特別感謝", bpm=80, collage=1),
    # ---------------- 生日派對 / 節慶
    "生日派對": P("節慶派對", "倒數、彩帶、彈跳、大字", [2, 2, ("C3", 4), 2, 2],
              ["彈出", "掉落", "衝擊推近"], [("閃白", 0.25), ("星形展開", 0.5)], hits=("閃白", "震動", "無"),
              grade=G(filter="鮮豔", filter_amount=0.7), overlays=[("彩帶", 0.8, "一般")],
              words=["生日快樂", "HAPPY", "乾杯", "許願"], word_every=3, pre=["倒數三二一"],
              title="疊影衝擊標題", outro="謝謝觀看", bpm=120, collage=1),
    "新年快樂": P("節慶派對", "煙火、金色、衝擊", [2, 2, 4, 2, 2],
              ["衝擊推近", "3D推近", "彈出"], [("閃白", 0.3), ("光暈過渡", 0.5)], hits=("閃白", "無"),
              grade=G(lut="柯達暖調", lut_amount=0.5, saturation=0.1), overlays=[("煙火", 0.8, "濾色"), ("金粉", 0.4, "濾色")],
              words=["新年快樂", "恭喜發財", "2027"], word_every=3, word_style="金色質感", pre=["倒數大字"],
              title="史詩標題", outro="謝謝觀看", bpm=116),
    "聖誕節": P("節慶派對", "飄雪、暖光、散景", [4, 2, 2, 4],
             ["慢推", "彈出", "左飄"], [("淡入淡出", 0.6), ("星形展開", 0.5)],
             grade=G(filter="暖陽", filter_amount=0.6), overlays=[("飄雪", 0.8, "一般"), ("散景光斑暖", 0.3, "濾色")],
             words=["Merry", "Christmas"], word_every=4, word_style="金色質感", title="光線掃過金字", bpm=100),
    # ---------------- 時尚潮流
    "時尚大片": P("時尚潮流", "高對比、快切、閃白、雜誌字", [2, 1, 1, 2, 1, 1, 4],
              ["衝擊推近", "斜推", "甩入左", "衝擊拉遠"], [("閃白", 0.2), ("無", 0), ("條狀滑入", 0.3)],
              hits=("閃白", "無", "RGB"), speeds=("閃進", "英雄時刻"), grade=G(filter="冷峻", filter_amount=0.7, contrast=0.2),
              words=["STYLE", "VOGUE", "LOOK"], word_every=3, word_style="經典白字", word_in="從中間展開",
              title="字距收縮標題", outro="謝謝觀看", bpm=122),
    "雜誌封面": P("時尚潮流", "白色、簡潔、框線、拼貼", [4, ("C2", 4), 4, ("C3", 4)],
              ["慢推", "彈出", "右飄"], [("向上推", 0.4), ("斜線條擦除", 0.4)],
              grade=G(filter="白皙", filter_amount=0.6), frame="",
              title="雙線框標題", outro="謝謝觀看", bpm=104, collage=1),
    "街頭潮流": P("時尚潮流", "VHS、故障、塗鴉大字", [2, 2, 1, 1, 2],
              ["甩入左", "衝擊推近", "甩入右"], [("故障過渡", 0.3), ("RGB分離", 0.3)], hits=("故障", "震動", "RGB"),
              grade=G(filter="80年代", filter_amount=0.7), overlays=[("灰塵粒子", 0.4, "濾色")],
              words=["YO", "STREET", "VIBE"], word_every=3, word_style="霓虹藍", title="懸疑故障標題", bpm=126),
    # ---------------- 復古懷舊
    "港風復古": P("復古懷舊", "港風色調、柔焦、慢推", [4, 4, 4, 8],
              ["慢推", "右飄", "左飄"], [("亮度溶解", 0.8), ("漏光過渡", 0.8)],
              grade=G(filter="港風", filter_amount=0.8, grain=0.2), overlays=[("漏光粉紅", 0.25, "濾色")],
              title="霓虹標題", outro="劇終", bpm=88),
    "VHS 錄影帶": P("復古懷舊", "錄影帶雜訊、時間戳記、晃動", [4, 2, 2, 4],
                 ["推近", "左飄", "衝擊推近"], [("故障過渡", 0.4), ("閃白", 0.2)],
                 hits=("故障", "無"), grade=G(filter="80年代", filter_amount=0.6),
                 overlays=[("灰塵粒子", 0.3, "濾色")], frame="老電視", chapter="時間戳記", title="打字機標題", bpm=100),
    "底片相機": P("復古懷舊", "底片顆粒、漏光、拍立得", [4, ("C2", 4), 4, 4],
              ["慢推", "彈出", "右飄"], [("漏光過渡", 0.8), ("膠片燒毀", 0.7)],
              grade=G(lut="褪色底片", lut_amount=0.8, grain=0.35), overlays=[("漏光暖橘", 0.3, "濾色")],
              frame="底片框", title="手寫底線標題", outro="謝謝觀看", bpm=92, collage=1),
    # ---------------- 運動活力
    "運動精華": P("運動活力", "高對比、速度線、變速、震動", [2, 1, 1, 2, 2],
              ["衝擊推近", "甩入左", "3D推近", "甩入右"], [("鏡頭甩動左", 0.3), ("縮放模糊", 0.3), ("閃白", 0.2)],
              hits=("震動", "光速線", "閃白"), speeds=("英雄時刻", "子彈時間", "閃進"),
              grade=G(filter="動作片", filter_amount=0.8, contrast=0.2), overlays=[("速度線", 0.25, "濾色")],
              words=["GO!", "FAST", "WIN"], word_every=4, title="疊影衝擊標題", outro="謝謝觀看", bpm=130),
    "健身燃脂": P("運動活力", "重拍衝擊、紅色、倒數", [2, 2, 1, 1, 2],
              ["衝擊推近", "衝擊拉遠", "3D推近"], [("閃黑", 0.2), ("閃白", 0.2)], hits=("震動", "閃白"),
              speeds=("閃進",), grade=G(filter="高對比", filter_amount=0.7, contrast=0.25),
              words=["加油", "再一下", "燃燒"], word_every=3, pre=["倒數大字"], title="疊影衝擊標題", bpm=128),
    # ---------------- 科技未來
    "科技發表": P("科技未來", "掃描線、霓虹、3D 推近", [4, 2, 2, 4],
              ["3D推近", "推近", "斜推"], [("光速線", 0.4), ("方格擴散", 0.4), ("RGB分離", 0.3)],
              hits=("光速線", "故障"), grade=G(filter="午夜藍", filter_amount=0.7, contrast=0.12),
              overlays=[("掃描網格", 0.25, "濾色")], title="科技掃描標題", outro="謝謝觀看", bpm=110),
    "賽博龐克": P("科技未來", "賽博霓虹、故障、光斑", [2, 2, 1, 1, 4],
              ["衝擊推近", "甩入右", "3D推近"], [("故障過渡", 0.3), ("色彩扭曲", 0.4)], hits=("故障", "RGB", "閃白"),
              grade=G(lut="賽博霓虹", lut_amount=0.8, contrast=0.15), overlays=[("數位雨", 0.2, "濾色")],
              title="霓虹標題", outro="未完待續", bpm=124),
    # ---------------- 簡約質感 / 療癒
    "簡約質感": P("簡約質感", "乾淨、慢推、細框、留白", [4, 4, 4, 4],
              ["慢推", "左飄", "右飄"], [("淡入淡出", 0.6), ("向左推", 0.5)],
              grade=G(filter="柔和", filter_amount=0.5), title="雙線框標題", outro="謝謝觀看", bpm=96),
    "日系清新": P("簡約質感", "明亮、柔和、手寫字", [4, 4, ("C2", 4), 4],
              ["右飄", "慢推", "彈出"], [("淡入淡出", 0.7), ("亮度溶解", 0.7)],
              grade=G(lut="富士清新", lut_amount=0.7), overlays=[("散景光斑暖", 0.2, "濾色")],
              title="手寫底線標題", outro="謝謝觀看", bpm=96, collage=1),
    "禪意療癒": P("簡約質感", "很慢、淡墨、金句", [8, 8, 8],
              ["慢推", "上搖", "左飄"], [("淡入淡出", 1.5)],
              grade=G(filter="柔和", filter_amount=0.6, saturation=-0.15), overlays=[("煙霧", 0.25, "濾色")],
              title="大標題淡入", outro="引號引言", bpm=66),
    "自然紀錄": P("簡約質感", "大自然、3D 推近、光束、紀錄片字", [8, 4, 4, 8],
              ["3D推近", "左飄", "上搖"], [("淡入淡出", 0.9), ("縮放模糊", 0.6)],
              grade=G(filter="綠意", filter_amount=0.6, contrast=0.08), overlays=[("太陽光束", 0.3, "濾色")],
              frame="電影黑邊", title="字距收縮標題", outro="謝謝觀看", bpm=80),
    "美食探店": P("簡約質感", "暖色、推近、編號標註、彈出", [2, 2, ("C2", 4), 2, 2],
              ["衝擊推近", "彈出", "推近"], [("向左推", 0.3), ("閃白", 0.2)], hits=("無", "閃白"),
              grade=G(filter="美食", filter_amount=0.8, saturation=0.1), chapter="編號標註",
              words=["好吃", "必點", "讚"], word_every=4, word_style="綜藝大字", title="圓形徽章標題", bpm=112, collage=1),
}

PRO_CATS = list(dict.fromkeys(t["cat"] for t in PRO.values()))


def _word_anim(name):
    from . import textanim as TA
    return name if name in TA.ALL_IN else "逐字從大落下"


# ---------------------------------------------------------------- 一鍵完成的「聰明」準備
def _shot_time(path):
    """拍攝時間：照片讀 EXIF，沒有就用檔案時間。"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            ex = im.getexif()
            v = ex.get(36867) or ex.get(306) or (ex.get_ifd(0x8769).get(36867) if hasattr(ex, "get_ifd") else None)
            if v:
                import datetime
                return datetime.datetime.strptime(str(v)[:19], "%Y:%m:%d %H:%M:%S").timestamp()
    except Exception:
        pass
    try:
        return os.path.getmtime(path)
    except Exception:
        return 0.0


def smart_analyze(media: list[str], progress=None, cancelled=lambda: False, log=None) -> dict:
    """幫一鍵完成先看過每個素材：影片找最精彩（清楚、不晃、有人臉）的段落，
    照片打分數、找人臉位置、找重複，讀拍攝時間。回傳 {路徑: 資訊}。"""
    from mvmaker.autopick import analyze_video, photo_score, faces, _face_detector
    from mvmaker.core import IMAGE_EXT, VIDEO_EXT
    info = {}
    det = None
    for i, m in enumerate(media):
        if cancelled():
            break
        ext = os.path.splitext(m)[1].lower()
        d = {"time": _shot_time(m)}
        try:
            if ext in VIDEO_EXT:
                if log:
                    log(f"看影片找精彩片段：{os.path.basename(m)}")
                scored, cuts, dur = analyze_video(m, cancelled)
                d.update(kind="video", scored=scored, cuts=cuts, dur=dur,
                         score=max([s for _, s in scored], default=0.0))
            elif ext in IMAGE_EXT:
                sc, h = photo_score(m)
                d.update(kind="photo", score=sc, hash=h)
                # 人臉中心（直式裁切時對準臉）
                try:
                    import cv2
                    from .engine import load_picture
                    img = load_picture(m, 640)[:, :, :3]
                    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
                    if det is None:
                        det = _face_detector() or False
                    if det:
                        fs = det.detectMultiScale(g, 1.15, 5, minSize=(24, 24))
                        if len(fs):
                            x, y, fw, fh = max(fs, key=lambda r: r[2] * r[3])
                            d["face"] = ((x + fw / 2) / g.shape[1], (y + fh / 2) / g.shape[0])
                    d["aspect"] = g.shape[1] / g.shape[0]
                except Exception:
                    pass
        except Exception:
            pass
        info[m] = d
        if progress:
            progress((i + 1) / max(1, len(media)))
    return info


def smart_order(media: list[str], info: dict, by_time=True, drop_bad=True) -> list[str]:
    """依拍攝時間排、拿掉幾乎一樣的照片和太糊太暗的照片（素材多的時候）。"""
    out = list(media)
    if by_time and info:
        out.sort(key=lambda m: info.get(m, {}).get("time", 0.0))
    if drop_bad and len(out) > 6:
        keep, hashes = [], []
        for m in out:
            d = info.get(m, {})
            if d.get("kind") == "photo":
                if d.get("score", 9) < 0.7:
                    continue
                h = d.get("hash")
                if h is not None and any(bin(h ^ x).count("1") <= 4 for x in hashes):
                    continue
                if h is not None:
                    hashes.append(h)
            keep.append(m)
        if len(keep) >= max(4, len(out) // 2):
            out = keep
    return out


def best_window(d: dict, need: float) -> float | None:
    """影片裡分數最高、不跨換場景的 need 秒，回傳開始秒數。"""
    scored, cuts, dur = d.get("scored"), d.get("cuts", []), d.get("dur", 0)
    if not scored or not dur or need >= dur - 0.05:
        return None
    from mvmaker.autopick import pick_segments
    r = pick_segments(scored, cuts, dur, need, 1)
    return r[0][0] if r else None


# ---------------------------------------------------------------- 排片
def _beat_grid(beats, start, bpm):
    """回傳節拍時間（從 start 開始）。沒有音樂就用 bpm 產生。"""
    if beats and len(beats) > 4:
        bt = sorted(b for b in beats if b >= start - 0.05)
        if len(bt) > 4:
            return bt
    step = 60.0 / bpm
    return [start + i * step for i in range(4000)]


def _grade(c: Clip, g: dict):
    for k, v in g.items():
        if hasattr(c, k):
            setattr(c, k, v)
    c.motion = "無"


def _add(p, kind, track, start, dur, **kw):
    c = Clip(kind, track.id, round(start, 3), round(max(0.05, dur), 3), kw.pop("path", ""), **kw)
    c.auto = "專業範本"
    p.clips.append(c)
    return c


def _avg_speed(curve):
    if not curve:
        return 1.0
    from .speed import curve_avg
    return curve_avg(curve)


def build_pro(p: Project, name: str, media: list[str], music: str | None = None, title: str = "",
              beats: list[float] | None = None, durations: dict | None = None, music_dur: float = 0.0,
              seed: int = 7, smart: dict | None = None) -> int:
    """照分鏡劇本排出一整支影片（會清掉原本的時間軸）。回傳用到的素材數。"""
    from . import cards
    from .speed import PRESETS as SPEEDS
    from .templates import _card, prune_empty_tracks
    from mvmaker.core import IMAGE_EXT, VIDEO_EXT
    tp = PRO[name]
    rnd = random.Random(seed)
    durations = durations or {}
    p.clips = []
    for t_ in list(p.tracks):
        pass
    main = p.main_track()

    def track(kind, idx):
        """第 idx 條該種軌道（不夠就加）。"""
        ts = [t for t in p.tracks if t.kind == kind]
        if kind == "video":
            # main 是最下面那條；其他往上
            ts = [main] + [t for t in ts if t.id != main.id]
        while len(ts) <= idx:
            ts.append(p.add_track(kind))
        return ts[idx]

    vis = [m for m in media if os.path.splitext(m)[1].lower() in IMAGE_EXT | VIDEO_EXT]
    if not vis:
        return 0
    t = 0.0
    # ---- 片頭前（黑底字卡）
    for cn in tp["pre"]:
        d = cards.default_dur(cn)
        _add(p, "color", main, t, d, fill_color="#000000", name="黑底")
        c = _card(p, cn, t, d)
        c.auto = "專業範本"
        t += d
    start_media = t
    grid = _beat_grid(beats, t, tp["bpm"])
    gi = 0
    mi = 0
    slot_i = 0
    used = 0
    slots_made = []
    max_slots = 400
    while mi < len(vis) and slot_i < max_slots:
        spec = tp["slots"][slot_i % len(tp["slots"])]
        collage_n = 0
        if isinstance(spec, tuple):
            collage_n = int(spec[0][1:])
            nb = spec[1]
            if not tp["collage"] or len(vis) - mi < collage_n:
                collage_n = 0
        else:
            nb = spec
        a = grid[gi] if gi < len(grid) else t
        b = grid[min(gi + nb, len(grid) - 1)]
        if b <= a + 0.2:
            b = a + nb * 60.0 / tp["bpm"]
        d = b - a
        gi += nb
        move = tp["moves"][slot_i % len(tp["moves"])]
        hit = tp["hits"][slot_i % len(tp["hits"])]
        tr_name, tr_beats = tp["trans"][slot_i % len(tp["trans"])]
        if collage_n:
            # ---- 拼貼：背景模糊放大 + 2~3 張照片依拍跳出
            bgp = vis[mi]
            bg = _add(p, "photo" if os.path.splitext(bgp)[1].lower() in IMAGE_EXT else "video", main, a, d,
                      path=bgp, name=os.path.basename(bgp), blur=0.6, brightness=-0.25, scale=1.15)
            if bg.kind == "video":
                bg.src_len = float(durations.get(bgp) or 0)
                bg.src_in = max(0.0, (bg.src_len - d) / 2) if bg.src_len > d else 0.0
            _grade(bg, tp["grade"])
            bg.blur, bg.brightness = 0.6, -0.25
            if slot_i and tr_name != "無":
                bg.trans, bg.trans_dur = tr_name, round(min(d / 3, tr_beats * 60 / tp["bpm"] * 2), 2)
            pos = [(-0.26, -0.02, -6), (0.0, 0.03, 3), (0.26, -0.03, 7)] if collage_n == 3 else \
                [(-0.2, 0.0, -5), (0.2, 0.02, 5)]
            sc = 0.44 if collage_n == 3 else 0.5
            step = d / (collage_n + 1)
            for k in range(collage_n):
                path = vis[mi + k]
                st = a + step * k * 0.6
                kind = "photo" if os.path.splitext(path)[1].lower() in IMAGE_EXT else "video"
                c = _add(p, kind, track("video", k + 1), st, b - st, path=path, name=os.path.basename(path),
                         scale=sc, x=pos[k][0], y=pos[k][1], rotation=pos[k][2])
                if kind == "video":
                    c.src_len = float(durations.get(path) or 0)
                _grade(c, tp["grade"])
                c.keyframes = [_kf(0, E_BOUNCE, scale=sc * 0.6, rotation=pos[k][2] * 2),
                               _kf(min(0.45, c.dur * 0.5), scale=sc, rotation=pos[k][2]),
                               _kf(c.dur, E_LIN, scale=sc * 1.05, rotation=pos[k][2])]
                c.anim_out = "淡出" if k == collage_n - 1 else "無"
            mi += collage_n
            used += collage_n
            slots_made.append((a, d, bg))
        else:
            path = vis[mi]
            ext = os.path.splitext(path)[1].lower()
            if ext in VIDEO_EXT:
                total = float(durations.get(path) or 0)
                sp_name = tp["speeds"][slot_i % len(tp["speeds"])] if tp["speeds"] else ""
                curve = [list(x) for x in SPEEDS.get(sp_name, [])] if sp_name else []
                need = d * _avg_speed(curve)
                if total and need > total:
                    curve = []
                    need = d
                    if d > total:
                        d = total
                        b = a + d
                si = round(max(0.0, (total - need) / 2), 3) if total > need else 0.0
                bw = best_window((smart or {}).get(path, {}), need) if smart else None
                if bw is not None:
                    si = round(bw, 3)
                c = _add(p, "video", main, a, d, path=path, name=os.path.basename(path), src_len=total, src_in=si)
                c.speed_curve = curve
            else:
                c = _add(p, "photo", main, a, d, path=path, name=os.path.basename(path))
            _grade(c, tp["grade"])
            ks = move_keys(move, d, rnd)
            if hit == "震動":
                ks = shake_keys(ks, 0.025, min(0.35, d * 0.4), rnd)
            # 對準人臉（照片比畫面寬或高時，往臉的方向移）
            fi = (smart or {}).get(path, {})
            if fi.get("face") and fi.get("aspect"):
                cw, ch = p.size(720)
                ca = cw / ch
                fx, fy = fi["face"]
                ia = fi["aspect"]
                dx = dy = 0.0
                if ia > ca * 1.05:          # 照片比較寬：左右移
                    disp = ia / ca          # 照片寬度 / 畫面寬度
                    dx = max(-(disp - 1) / 2, min((disp - 1) / 2, (0.5 - fx) * disp))
                elif ia < ca / 1.05:        # 照片比較高：上下移
                    disp = ca / ia
                    dy = max(-(disp - 1) / 2, min((disp - 1) / 2, (0.5 - fy) * disp)) * 0.8
                if dx or dy:
                    ks = ks or [_kf(0, scale=1.0), _kf(d, scale=1.0)]
                    for k_ in ks:
                        k_["x"] = round(k_.get("x", 0.0) + dx, 4)
                        k_["y"] = round(k_.get("y", 0.0) + dy, 4)
            c.keyframes = ks
            if slot_i and tr_name != "無":
                c.trans = tr_name
                c.trans_dur = round(min(d / 2.5, max(0.15, tr_beats * 60.0 / tp["bpm"] * 2)), 2)
            mi += 1
            used += 1
            slots_made.append((a, d, c))
        # ---- 節拍重擊
        if slot_i and hit not in ("無", "震動"):
            ov = track("video", 4)
            if hit in ("閃白", "閃黑"):
                fc = _add(p, "color", ov, a, min(0.22, d * 0.5), fill_color=tp["flash"] if hit == "閃白" else "#000000",
                          name=hit)
                fc.keyframes = [_kf(0, E_OUT, opacity=0.95), _kf(fc.dur, opacity=0.0)]
            elif hit in ("故障", "RGB"):
                ad = _add(p, "adjust", ov, a, min(0.28, d * 0.5), name=hit,
                          effect="故障" if hit == "故障" else "RGB分離")
            elif hit == "光速線":
                el = _add(p, "element", ov, a, min(0.5, d * 0.7), elem="速度線", name="速度線", blend="濾色")
                el.anim_out = "淡出"
            elif hit == "漏光":
                el = _add(p, "element", ov, a, min(0.9, d), elem="漏光暖橘", name="漏光", blend="濾色", opacity=0.8)
        slot_i += 1
    end = max(c.end for c in p.clips if c.track == main.id) if p.clips else t
    # ---- 大字卡點（片頭標題播完以後才出現）
    title_end = start_media + (min(cards.default_dur(tp["title"]), max(2.5, end - start_media)) if tp["title"] else 0)
    if tp["words"] and tp["word_every"]:
        from .text import TEXT_STYLES
        tx = track("text", 0)
        wi = 0
        for k, (a, d, c) in enumerate(slots_made):
            if k == 0 or k % tp["word_every"] or a < title_end - 0.05:
                continue
            w = _add(p, "text", tx, a, d, text=tp["words"][wi % len(tp["words"])], font_size=220,
                     name="大字")
            for kk, vv in TEXT_STYLES.get(tp["word_style"], {}).items():
                if hasattr(w, kk):
                    setattr(w, kk, vv)
            w.text_style = tp["word_style"]
            w.text_in = _word_anim(tp["word_in"])
            w.text_out = "淡出"
            wi += 1
    # ---- 章節 / 標籤字卡
    if tp["chapter"] and len(slots_made) >= 5:
        from .templates import _chapter_text
        n = 2
        for k in range(4, len(slots_made), 4):
            a, d, c = slots_made[k]
            cc = _card(p, tp["chapter"], a, round(min(3.0, max(1.5, d)), 2), _chapter_text(tp["chapter"], n))
            cc.auto = "專業範本"
            n += 1
    # ---- 片頭標題（疊在第一段上）
    if tp["title"]:
        d = min(cards.default_dur(tp["title"]), max(2.5, end - start_media))
        c = _card(p, tp["title"], start_media, d, title=title)
        c.auto = "專業範本"
        # 片頭一開始閃一下
        fc = _add(p, "color", track("video", 4), start_media, 0.25, fill_color="#FFFFFF", name="閃白")
        fc.keyframes = [_kf(0, E_OUT, opacity=0.9), _kf(0.25, opacity=0.0)]
    # ---- 片尾
    if tp["outro"]:
        d = cards.default_dur(tp["outro"])
        cat = cards.CARDS[tp["outro"]]["cat"]
        if cat == "電影片尾":
            last = slots_made[-1][2] if slots_made else None
            if cards.needs_canvas(tp["outro"]) and last is not None and last.kind in ("photo", "video"):
                ext_c = _add(p, last.kind, main, end, d, path=last.path, name=last.name, src_in=last.src_in,
                             src_len=last.src_len, freeze=last.kind == "video")
                _grade(ext_c, tp["grade"])
            else:
                _add(p, "color", main, end, d, fill_color="#000000", name="黑底")
            c = _card(p, tp["outro"], end, d)
            end += d
        else:
            c = _card(p, tp["outro"], max(start_media, end - d), d)
        c.auto = "專業範本"
    # ---- 整支疊加（漏光、灰塵、散景…）與畫框
    k = 2
    for el, op, blend in tp["overlays"]:
        _add(p, "element", track("video", 5 + k), start_media, end - start_media, elem=el, name=el,
             opacity=op, blend=blend)
        k += 1
    if tp["frame"]:
        _add(p, "element", track("video", 9), start_media, end - start_media, elem=tp["frame"], name=tp["frame"])
    # ---- 音樂
    if music:
        at = next((t_ for t_ in p.tracks if t_.kind == "audio"), None) or p.add_track("audio")
        if not music_dur:
            try:
                from mvmaker.media import probe
                music_dur = probe(music)["duration"] or 0.0
            except Exception:
                music_dur = 0.0
        md = min(end, music_dur) if music_dur else end
        mc = Clip("audio", at.id, 0.0, round(md, 3), music, name=os.path.basename(music), src_len=music_dur or md,
                  fade_out=min(2.0, md / 4))
        p.clips.append(mc)
    prune_empty_tracks(p)
    return used
