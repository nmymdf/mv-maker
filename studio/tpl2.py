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
import math
import random

import numpy as np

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


# 運鏡 → AI 3D 照片
_P3D_MOVES = {"3D推近": "3D推近", "慢推": "3D推近", "推近": "3D推近", "拉遠": "3D拉遠", "左飄": "3D左右", "右飄": "3D左右",
              "上搖": "3D上下", "下搖": "3D上下", "斜推": "3D推近旋轉", "呼吸": "3D環繞"}

# ---------------------------------------------------------------- 範本定義
def P(cat, desc, slots, moves, trans, hits=("無",), speeds=("",), grade=None, overlays=(), frame="",
      pre=(), title="大標題淡入", outro="謝謝觀看", words=None, word_style="綜藝大字", word_in="逐字從大落下",
      word_every=0, chapter="", bpm=100, collage=0, flash="#FFFFFF", title_over=True,
      pulse=None, mblur=None, sub_style="", sub_anim="逐字跳色", lyric=False, person=None, p3d=None, sig=None,
      sig_open=""):
    """pulse=(節拍特效清單, 每幾拍一次)；mblur 動態模糊強度（None = 依範本節奏自動）；
    sub_style / sub_anim 自動字幕的樣式與動畫；lyric=True 歌詞大字置中（歌詞 MV）。"""
    fast = min([x if isinstance(x, (int, float)) else x[1] for x in slots]) <= 2
    if mblur is None:
        mblur = 0.8 if fast else 0.35
    return dict(cat=cat, desc=desc, slots=list(slots), moves=list(moves), trans=list(trans), hits=list(hits),
                speeds=list(speeds), grade=grade or {}, overlays=list(overlays), frame=frame, pre=list(pre),
                title=title, outro=outro, words=list(words or []), word_style=word_style, word_in=word_in,
                word_every=word_every, chapter=chapter, bpm=bpm, collage=collage, flash=flash, title_over=title_over,
                pulse=pulse, mblur=mblur, sub_style=sub_style, sub_anim=sub_anim, lyric=lyric,
                **({"person": person} if person else {}), **({"p3d": p3d} if p3d is not None else {}),
                sig=sig, sig_open=sig_open)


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


# ---------------- v0.7：最新酷炫（節拍脈衝、分割畫面、四宮格、子母畫面、動態模糊、歌詞 MV）
PRO.update({
    "3D推鏡震撼": P("節拍卡點", "每一段都 3D 推近、節拍放射模糊、動態模糊", [2, 2, 2, 2, 4],
                ["3D推近", "衝擊推近", "3D推近", "旋轉推近"], [("縮放模糊", 0.4), ("推擠縮放", 0.4)],
                hits=("無", "閃白"), speeds=("閃進", "英雄時刻"), grade=G(filter="鮮豔", filter_amount=0.6, contrast=0.12),
                pulse=(["節拍放射模糊", "節拍閃光"], 1), mblur=1.0, title="疊影衝擊標題", bpm=118),
    "分割卡點": P("分割拼貼", "三格、兩格直條輪流滑進來，跟著節拍", [("S3", 4), 2, 2, ("S2", 4), 2],
              ["衝擊推近", "甩入左", "甩入右"], [("閃白", 0.2), ("條狀滑入", 0.3)], hits=("閃白", "無"),
              grade=G(filter="高對比", filter_amount=0.6), pulse=(["節拍縮放", "節拍色差"], 2), title="分割揭示標題",
              bpm=116),
    "四宮格快閃": P("分割拼貼", "四宮格一格格彈出、單張快切", [("G4", 4), 1, 1, 2, ("G4", 4), 2],
               ["衝擊推近", "彈出", "衝擊拉遠"], [("閃白", 0.2), ("方格擴散", 0.3)], hits=("閃白", "震動"),
               grade=G(filter="日系清新", filter_amount=0.6), pulse=(["節拍閃光"], 2),
               words=["好玩", "超讚", "回憶"], word_every=4, word_style="可愛粉紅", word_in="逐字彈跳落下",
               title="圓形徽章標題", bpm=120),
    "子母畫面回憶": P("分割拼貼", "照片卡片轉進來、後面模糊背景、溫柔節奏", [("PIP", 4), 4, ("PIP", 4), ("S2", 6)],
                 ["慢推", "左飄", "右飄"], [("淡入淡出", 0.6), ("翻頁", 0.6)],
                 grade=G(lut="柯達暖調", lut_amount=0.6), overlays=[("散景光斑暖", 0.3, "濾色")],
                 title="光線掃過金字", outro="特別感謝", bpm=88),
    "旅行拼貼牆": P("分割拼貼", "四宮格、三格、單張輪流，像旅行照片牆", [4, ("G4", 6), 2, 2, ("S3", 6)],
               ["右飄", "推近", "甩入左"], [("鏡頭甩動左", 0.4), ("向左推", 0.4)],
               grade=G(filter="藍天", filter_amount=0.6, saturation=0.1), chapter="地圖釘地點", pulse=(["節拍縮放"], 4),
               title="分割揭示標題", bpm=108),
    "殘影律動": P("節拍卡點", "每拍殘影 + 色差，畫面跟著音樂抖動", [2, 2, 1, 1, 2],
              ["衝擊推近", "左飄", "衝擊拉遠"], [("無", 0), ("RGB分離", 0.3)], hits=("無", "震動"),
              grade=G(filter="冷峻", filter_amount=0.6, contrast=0.15), pulse=(["節拍殘影", "節拍色差"], 1), mblur=0.9,
              title="懸疑故障標題", bpm=124),
    "黑白閃切": P("節拍卡點", "重拍時黑白、反相閃一下，超有節奏", [2, 1, 1, 2, 2],
              ["衝擊推近", "甩入右", "3D推近"], [("閃黑", 0.2), ("無", 0)], hits=("震動", "無"),
              grade=G(filter="高對比", filter_amount=0.6), pulse=(["節拍黑白閃", "節拍反相閃", "節拍閃光"], 1),
              title="疊影衝擊標題", bpm=126),
    "抖音熱門": P("節拍卡點", "快切、卡片轉入、縮放脈衝、大字（直式也好看）", [1, 1, 2, ("PIP", 4), 1, 1, 2],
              ["衝擊推近", "掉落", "彈出", "甩入左"], [("無", 0), ("閃白", 0.2)], hits=("閃白", "震動", "無"),
              grade=G(filter="鮮豔", filter_amount=0.7), pulse=(["節拍縮放", "節拍閃光"], 1),
              words=["哇", "太扯", "愛了", "絕了"], word_every=3, word_style="綜藝大字", title="疊影衝擊標題", bpm=128),
    "夜店派對": P("節慶派對", "彩色頻閃、每拍變色、震動", [1, 1, 1, 1, 2, ("S2", 4)],
              ["衝擊推近", "衝擊拉遠", "旋轉推近"], [("無", 0), ("閃白", 0.2)], hits=("震動", "無"),
              grade=G(filter="霓虹夜", filter_amount=0.7, contrast=0.15), pulse=(["節拍彩色閃", "節拍縮放"], 1),
              overlays=[("散景光斑彩色", 0.35, "濾色")], title="霓虹標題", bpm=128),
    "復古卡帶": P("復古懷舊", "VHS 雜訊、故障條、時間戳記", [4, 2, 2, ("S2", 4)],
              ["推近", "左飄", "衝擊推近"], [("故障過渡", 0.4), ("閃白", 0.2)], hits=("故障", "無"),
              grade=G(filter="80年代", filter_amount=0.7, grain=0.2), pulse=(["節拍故障條"], 2), frame="老電視",
              chapter="時間戳記", title="打字機標題", bpm=100),
    "慢動作英雄": P("電影感", "子彈時間變速、重拍放射模糊、黑邊", [4, 4, 2, 2, 8],
                ["3D推近", "慢推", "衝擊推近"], [("閃黑", 0.25), ("縮放模糊", 0.5)], hits=("無", "震動"),
                speeds=("子彈時間", "英雄時刻"), grade=G(lut="電影青橙", lut_amount=0.7, contrast=0.15, vignette=0.35),
                pulse=(["節拍放射模糊", "節拍暗角"], 4), frame="電影黑邊", title="史詩標題", outro="未完待續", bpm=92),
    "甩鏡旅拍": P("旅行 Vlog", "左右甩鏡轉場、動態模糊、明亮", [2, 2, 2, 2, 4],
              ["甩入左", "甩入右", "甩入左", "3D推近"], [("鏡頭甩動左", 0.4), ("鏡頭甩動上", 0.4)],
              grade=G(filter="藍天", filter_amount=0.6, saturation=0.12), pulse=(["節拍晃動模糊"], 2), mblur=1.0,
              chapter="地圖釘地點", title="分割揭示標題", bpm=112),
    "暗黑預告": P("電影感", "暗角脈衝、閃黑、低沉節奏、出品字卡", [4, 4, 2, 2, 4],
              ["慢推", "上搖", "3D推近"], [("閃黑", 0.3), ("黑場過渡", 0.6)], hits=("無", "震動", "故障"),
              grade=G(lut="冬日冷藍", lut_amount=0.6, contrast=0.2, saturation=-0.25, vignette=0.5),
              pulse=(["節拍暗角", "節拍晃動模糊"], 2), frame="電影黑邊", pre=["電影出品字卡"], title="懸疑故障標題",
              outro="未完待續", bpm=88),
    "愛情故事": P("婚禮浪漫", "兩格分割（兩個人）、柔焦、慢慢推近", [("S2", 8), 4, 4, ("PIP", 8)],
              ["慢推", "左飄", "右飄"], [("亮度溶解", 0.9), ("愛心展開", 0.8)],
              grade=G(filter="柔光人像", filter_amount=0.7), overlays=[("愛心飄落", 0.4, "一般")],
              title="手寫底線標題", outro="兩欄名單", bpm=80),
    "時尚分割": P("時尚潮流", "三格直條、閃白、拉伸脈衝、雜誌大字", [("S3", 4), 1, 1, 2, ("S2", 4)],
              ["衝擊推近", "斜推", "甩入右"], [("閃白", 0.2), ("條狀滑入", 0.3)], hits=("閃白", "無"),
              grade=G(filter="冷峻", filter_amount=0.7, contrast=0.2), pulse=(["節拍拉伸", "節拍閃光"], 2),
              words=["NEW", "STYLE", "2027"], word_every=3, word_style="經典白字", word_in="從中間展開",
              title="字距收縮標題", bpm=122),
    # ---------------- 歌詞 MV（有歌詞檔就用；沒有可以讓 AI 聽歌詞）
    "歌詞MV 抒情": P("歌詞 MV", "歌詞大字置中逐字浮現、慢慢飄移、柔焦", [8, 8, 8],
                 ["慢推", "左飄", "右飄", "上搖"], [("淡入淡出", 1.2)],
                 grade=G(lut="褪色底片", lut_amount=0.6, contrast=-0.05), overlays=[("散景光斑暖", 0.3, "濾色")],
                 sub_style="金色質感", sub_anim="逐字模糊聚焦", lyric=True, title="模糊聚焦標題", outro="謝謝觀看",
                 bpm=72),
    "歌詞MV 卡點": P("歌詞 MV", "歌詞一個字一個字砸下來、節拍縮放", [2, 2, 2, 2],
                 ["衝擊推近", "3D推近", "衝擊拉遠"], [("閃白", 0.2), ("縮放模糊", 0.3)], hits=("閃白", "無"),
                 grade=G(filter="高對比", filter_amount=0.6), pulse=(["節拍縮放", "節拍閃光"], 2),
                 sub_style="綜藝大字", sub_anim="逐字從大落下", lyric=True, title="疊影衝擊標題", bpm=116),
    "歌詞MV 卡拉OK": P("歌詞 MV", "下方卡拉OK字幕跟著歌聲變色", [4, 4, 4, 8],
                  ["慢推", "左飄", "右飄"], [("淡入淡出", 0.8), ("亮度溶解", 0.8)],
                  grade=G(lut="柯達暖調", lut_amount=0.5), sub_style="卡拉OK", sub_anim="逐字跳色",
                  title="光線掃過金字", outro="謝謝觀看", bpm=88),
    "歌詞MV 禪意": P("歌詞 MV", "淡墨字、煙霧、很慢", [8, 8],
                 ["慢推", "上搖"], [("淡入淡出", 1.5)], grade=G(filter="柔和", filter_amount=0.6, saturation=-0.2),
                 overlays=[("煙霧", 0.3, "濾色")], sub_style="禪意淡墨", sub_anim="逐字淡入", lyric=True,
                 title="大標題淡入", outro="引號引言", bpm=66),
})


# ================================================================ v2.1 花俏系（對標剪映熱門款）
_FLASHY = {
    "霓虹卡點": P("花俏系", "人物霓虹外框 + 一拍一張 + 霓虹大字", [1, 1, 2, 1, 1, 2],
              ["衝擊推近", "甩入左", "衝擊拉遠", "甩入右"], [("無", 0), ("RGB分離", 0.25)],
              hits=("閃白", "RGB", "震動"), grade=G(lut="賽博霓虹", lut_amount=0.7, contrast=0.15, saturation=0.2),
              overlays=[("掃描網格", 0.25, "濾色")], title="霓虹標題", words=["NEON", "LET'S GO", "炸裂", "YEAH"],
              word_style="霓虹粉", word_every=4, pulse=(["節拍色差", "節拍光暈"], 2), person=(["人物霓虹"], 2, "#FF3EC8"),
              bpm=128),
    "大字震撼": P("花俏系", "滿版大字砸下來、震動閃白、高對比", [2, 1, 1, 2, 2],
              ["衝擊推近", "旋轉推近", "衝擊拉遠"], [("閃白", 0.2), ("無", 0)], hits=("震動", "閃白", "震動"),
              grade=G(filter="高對比", filter_amount=0.8, contrast=0.2, vignette=0.35),
              words=["燃", "BOOM", "就是現在", "衝"], word_style="標題特粗", word_in="逐字從大落下", word_every=3,
              title="疊影衝擊標題", pulse=(["節拍震動", "節拍縮放"], 2), bpm=120),
    "3D 立體相簿": P("花俏系", "每張照片都是 AI 立體推鏡，光斑慢慢飄", [4, 4, 4, 4],
               ["3D推近", "呼吸", "斜推", "3D推近"], [("亮度溶解", 0.8), ("漏光過渡", 0.8)],
               grade=G(lut="柯達暖調", lut_amount=0.5, vignette=0.25), overlays=[("散景光斑暖", 0.35, "濾色")],
               title="光線掃過金字", outro="謝謝觀看", p3d=1, bpm=84),
    "人物跳出": P("花俏系", "背景變暗、人物放大跳出畫面，搭配描邊", [2, 2, 2, 2],
              ["衝擊推近", "彈出", "3D推近"], [("縮放模糊", 0.35), ("閃白", 0.2)], hits=("閃白", "無"),
              grade=G(filter="鮮豔", filter_amount=0.6, contrast=0.12),
              person=(["人物放大跳出", "人物描邊", "背景變暗"], 1, "#FFFFFF"), title="分割揭示標題",
              words=["WOW", "主角登場"], word_style="綜藝大字", word_every=4, bpm=110),
    "故障炫光": P("花俏系", "故障條、色差、數位雨，賽博感", [2, 1, 1, 2],
              ["衝擊推近", "甩入右", "衝擊拉遠"], [("故障過渡", 0.3), ("色彩扭曲", 0.3)], hits=("故障", "RGB", "閃白"),
              grade=G(lut="賽博霓虹", lut_amount=0.6, contrast=0.2), overlays=[("數位雨", 0.25, "濾色")],
              title="懸疑故障標題", pulse=(["節拍故障條", "節拍色差"], 2), words=["ERROR", "SYSTEM ON"],
              word_style="霓虹藍", word_every=4, bpm=126),
    "光速轉場": P("花俏系", "每一次換畫面都是光速穿越、縮放模糊", [2, 2, 2, 2, 2],
              ["3D推近", "衝擊推近", "旋轉推近"], [("光速線", 0.4), ("縮放模糊", 0.4), ("推擠縮放", 0.4)],
              hits=("光速線", "閃白"), speeds=("閃進", "英雄時刻"), grade=G(filter="霓虹夜", filter_amount=0.6),
              overlays=[("光速隧道", 0.2, "濾色")], title="科技掃描標題", pulse=(["節拍放射模糊"], 4), bpm=124),
    "漫畫分格": P("花俏系", "畫面切成二格三格四格，一格一格跳出", [("S2", 4), ("S3", 4), ("G4", 4), 2],
              ["彈出", "衝擊推近", "掉落"], [("向左推", 0.3), ("閃白", 0.2)], hits=("閃白", "無"),
              grade=G(filter="鮮豔", filter_amount=0.7, saturation=0.2), title="圓形徽章標題",
              words=["哇", "太好玩", "下一格"], word_style="麥克筆", word_every=4, bpm=112),
    "歌詞閃耀": P("花俏系", "歌詞大字置中，金粉、光斑、AI 3D 照片", [6, 6, 6, 6],
              ["3D推近", "呼吸", "右飄"], [("光暈過渡", 0.8), ("亮度溶解", 0.8)],
              grade=G(lut="日落", lut_amount=0.5, vignette=0.3), overlays=[("金粉", 0.4, "濾色"), ("散景光斑暖", 0.3, "濾色")],
              title="光線掃過金字", lyric=True, sub_style="金字宋體", sub_anim="逐字模糊聚焦", p3d=1, bpm=80),
    "人物發光": P("花俏系", "人物周圍一圈光、背景模糊，像電影海報", [4, 4, 4],
              ["慢推", "3D推近", "呼吸"], [("光暈過渡", 0.6), ("漏光過渡", 0.6)],
              grade=G(lut="電影青橙", lut_amount=0.6, vignette=0.3), overlays=[("漏光金色", 0.25, "濾色")],
              person=(["人物發光", "背景模糊"], 1, "#FFE08A"), title="電影主標題", outro="劇終", bpm=90),
    "黑白焦點": P("花俏系", "背景變黑白、只有人物有顏色，重拍閃光", [2, 2, 4],
              ["衝擊推近", "慢推", "3D推近"], [("閃黑", 0.2), ("黑場過渡", 0.4)], hits=("閃白", "無"),
              grade=G(contrast=0.15, vignette=0.4), person=(["背景黑白"], 1), title="字距收縮標題",
              words=["FOCUS", "就是你"], word_style="英文電影", word_every=4, pulse=(["節拍閃光"], 4), bpm=100),
    "殘影舞步": P("花俏系", "人物殘影 + 節拍殘影，跳舞運動最合適", [1, 1, 2, 1, 1, 2],
              ["衝擊推近", "甩入左", "甩入右"], [("無", 0), ("縮放模糊", 0.3)], hits=("震動", "閃白"),
              speeds=("閃進", "子彈時間"), grade=G(filter="鮮豔", filter_amount=0.7, contrast=0.15),
              person=(["人物殘影"], 2), pulse=(["節拍殘影", "節拍縮放"], 2), title="疊影衝擊標題",
              words=["DANCE", "動起來"], word_style="綜藝大字", word_every=4, bpm=128),
    "復古港風": P("花俏系", "港風色調、底片框、手寫字，九十年代", [4, 4, 4, 4],
              ["慢推", "左飄", "右飄"], [("膠片燒毀", 0.6), ("淡入淡出", 0.6)],
              grade=G(filter="港風", filter_amount=0.8, vignette=0.3), overlays=[("灰塵粒子", 0.45, "濾色")],
              frame="底片框", title="年代時間字卡", words=["那年夏天", "我們"], word_style="文青手寫", word_every=4,
              p3d=2, bpm=88),
    "派對彩帶": P("花俏系", "彩帶、煙火、彩色閃，生日派對", [2, 2, ("C3", 4), 2],
              ["彈出", "衝擊推近", "掉落"], [("圓點轉場", 0.4), ("星形展開", 0.4)], hits=("閃白", "無"),
              grade=G(filter="鮮豔", filter_amount=0.7, saturation=0.2), overlays=[("彩帶", 0.6, "濾色"), ("煙火", 0.4, "濾色")],
              title="圓形徽章標題", words=["生日快樂", "PARTY", "乾杯"], word_style="粉圓可愛", word_every=3,
              pulse=(["節拍彩色閃"], 4), bpm=118),
    "旅行大片": P("花俏系", "英文大標、立體照片、光束，旅遊宣傳片", [4, 2, 2, 4, 4],
              ["3D推近", "甩入左", "甩入右", "斜推"], [("鏡頭甩動左", 0.35), ("漏光過渡", 0.6)],
              speeds=("英雄時刻",), grade=G(lut="夏日", lut_amount=0.6, contrast=0.1), overlays=[("太陽光束", 0.3, "濾色")],
              title="史詩標題", words=["EXPLORE", "TRAVEL", "WANDER"], word_style="英文窄體", word_every=4, p3d=2, bpm=108),
    "浪漫愛心": P("花俏系", "粉色柔光、愛心飄落、人物描邊白光", [4, 4, 4],
              ["慢推", "呼吸", "3D推近"], [("愛心展開", 0.6), ("亮度溶解", 0.6)],
              grade=G(filter="粉彩", filter_amount=0.7), overlays=[("愛心飄落", 0.5, "濾色"), ("漏光粉紅", 0.3, "濾色")],
              person=(["人物描邊"], 2, "#FFFFFF"), title="手寫底線標題", words=["LOVE", "永遠"], word_style="英文草寫",
              word_every=4, p3d=2, bpm=86),
    "電音節拍": P("花俏系", "一拍一閃、拉伸、放射模糊，電音舞曲", [1, 1, 1, 1, 2, 2],
              ["衝擊推近", "衝擊拉遠", "旋轉推近"], [("無", 0), ("閃白", 0.2)], hits=("閃白", "RGB", "震動", "光速線"),
              grade=G(lut="賽博霓虹", lut_amount=0.7, saturation=0.2), overlays=[("速度線", 0.3, "濾色")],
              pulse=(["節拍拉伸", "節拍放射模糊", "節拍彩色閃"], 1), title="霓虹標題", words=["DROP", "BASS"],
              word_style="霓虹藍", word_every=4, bpm=132),
    "雪夜溫柔": P("花俏系", "飄雪、冷藍、3D 照片，冬天回憶", [5, 5, 5],
              ["3D推近", "呼吸", "左飄"], [("亮度溶解", 0.8)], grade=G(lut="冬日冷藍", lut_amount=0.6, vignette=0.3),
              overlays=[("飄雪", 0.6, "濾色"), ("散景光斑冷", 0.3, "濾色")], title="模糊聚焦標題",
              words=["冬天", "想念"], word_style="電影宋體", word_every=4, p3d=1, bpm=76),
    "美食快剪": P("花俏系", "美食色調、快切、彈出，餐廳探店", [1, 1, 2, ("C2", 4), 2],
              ["衝擊推近", "彈出", "衝擊拉遠"], [("推擠縮放", 0.3), ("閃白", 0.2)], hits=("閃白", "震動"),
              grade=G(filter="美食", filter_amount=0.8, saturation=0.15), title="分割揭示標題",
              words=["好吃", "YUMMY", "必點"], word_style="可愛粉紅", word_every=3, pulse=(["節拍縮放"], 2), bpm=116),
    "金色典禮": P("花俏系", "金粉、金字、漏光，畢業典禮頒獎", [4, 4, 4, 4],
              ["慢推", "3D推近", "斜推"], [("光暈過渡", 0.6), ("漏光過渡", 0.6)],
              grade=G(lut="柯達暖調", lut_amount=0.6, contrast=0.1, vignette=0.3),
              overlays=[("金粉", 0.5, "濾色"), ("漏光金色", 0.3, "濾色")], title="光線掃過金字",
              words=["榮耀", "恭喜"], word_style="金字宋體", word_every=4, person=(["人物發光"], 3, "#FFD36A"),
              p3d=2, bpm=92),
    "運動熱血": P("花俏系", "子彈時間慢動作、震動、速度線", [2, 1, 1, 3, 1],
              ["衝擊推近", "甩入左", "甩入右", "3D推近"], [("鏡頭甩動左", 0.3), ("縮放模糊", 0.3)],
              hits=("震動", "閃白", "光速線"), speeds=("子彈時間", "英雄時刻", "閃進"),
              grade=G(filter="動作片", filter_amount=0.8, contrast=0.2), overlays=[("速度線", 0.35, "濾色")],
              person=(["人物描邊"], 3, "#FFB020"), title="疊影衝擊標題", words=["FIGHT", "全力以赴"],
              word_style="標題特粗", word_every=4, pulse=(["節拍晃動模糊"], 2), bpm=124),
}
_rest = {k: v for k, v in PRO.items() if k not in _FLASHY}
PRO.clear()
PRO.update(_FLASHY)          # 花俏系放最前面（分類「全部」時也先看到）
PRO.update(_rest)


# ================================================================ v3.0 招牌鏡頭範本（每支都有讓人「哇」的設計瞬間）
_SIGNATURE = {
    "主角介紹": P("招牌鏡頭", "畫面突然定格、人物描邊放大、名字跳出來（每 3 段一次）", [2, 2, 3],
              ["衝擊推近", "甩入左", "慢推"], [("閃白", 0.2), ("相機快門", 0.4)], hits=("閃白", "震動", "無"),
              grade=G(filter="鮮豔", filter_amount=0.6, contrast=0.12), title="分割揭示標題",
              sig=[("定格人物介紹", 3, ["主角登場", "最佳笑容", "隊長", "今日之星"])], pulse=(["節拍縮放"], 4), bpm=112),
    "字在人後": P("招牌鏡頭", "大字放在人物後面，人擋住一部分字，雜誌感", [3, 2, 2, 3],
              ["慢推", "3D推近", "呼吸"], [("穿越照片", 0.5), ("亮度溶解", 0.6)],
              grade=G(lut="電影青橙", lut_amount=0.5, contrast=0.1, vignette=0.25),
              sig=[("字在人物後面", 2, ["SUMMER", "TRAVEL", "ME", "DREAM", "HAPPY"])], title="字距收縮標題", bpm=96),
    "拍立得回憶": P("招牌鏡頭", "一張張拍立得從上面掉下來，下面寫著手寫字", [3, 3, 3],
               ["慢推", "左飄", "右飄"], [("撕紙", 0.6), ("淡入淡出", 0.6)],
               grade=G(lut="柯達暖調", lut_amount=0.6, vignette=0.3), overlays=[("灰塵粒子", 0.35, "濾色")],
               sig=[("拍立得掉落", 2, ["那年夏天", "我們", "最美的一天", "還記得嗎"])], title="手寫底線標題", bpm=84),
    "雜誌大片": P("招牌鏡頭", "雜誌封面：刊名在人物後面、側邊標題、條碼，時尚感", [3, 2, 3],
              ["慢推", "衝擊推近", "3D推近"], [("閃白", 0.2), ("相機快門", 0.4)], hits=("閃白", "無"),
              grade=G(filter="柔光人像", filter_amount=0.6, contrast=0.12),
              sig=[("雜誌封面", 3, ["VOGUE", "STYLE", "ICON"])], title="雙線框標題", bpm=104),
    "社群貼文": P("招牌鏡頭", "畫面放進手機裡、愛心一直飄，像在滑社群", [3, 2, 2],
              ["慢推", "彈出", "衝擊推近"], [("條帶分屏", 0.5), ("推擠縮放", 0.4)],
              grade=G(filter="鮮豔", filter_amount=0.6), sig=[("手機畫面框", 3, ["今天的心情", "打卡", "必去景點"])],
              title="圓形徽章標題", words=["LIKE", "讚"], word_style="可愛粉紅", word_every=4, bpm=110),
    "分屏節奏": P("招牌鏡頭", "畫面切成直條一條條跳出，跟著節拍合成一張", [2, 2, 2, 2],
              ["衝擊推近", "衝擊拉遠", "3D推近"], [("條帶分屏", 0.4), ("閃白", 0.2)], hits=("閃白", "震動"),
              grade=G(filter="高對比", filter_amount=0.6, contrast=0.15), sig=[("分屏卡點", 2)],
              pulse=(["節拍閃光"], 4), title="疊影衝擊標題", bpm=120),
    "分身舞者": P("招牌鏡頭", "人物左右多出兩個分身，節拍殘影，適合跳舞運動", [2, 2, 2],
              ["衝擊推近", "甩入左", "甩入右"], [("縮放模糊", 0.3), ("閃白", 0.2)], hits=("震動", "閃白"),
              grade=G(lut="賽博霓虹", lut_amount=0.5, contrast=0.15), sig=[("人物分身", 2)],
              pulse=(["節拍殘影"], 2), title="霓虹標題", bpm=124),
    "電影開場": P("招牌鏡頭", "黑幕打開成寬銀幕、片名字距收攏，接著立體照片與漏光", [5, 4, 4, 4],
              ["3D推近", "慢推", "斜推"], [("相機快門", 0.5), ("漏光過渡", 0.8)],
              grade=G(lut="電影青橙", lut_amount=0.7, contrast=0.12, vignette=0.35),
              overlays=[("漏光金色", 0.25, "濾色")], frame="電影黑邊", sig_open="寬銀幕開場", title="", p3d=2,
              outro="片尾畫面縮小名單", bpm=80),
    "撕紙手帳": P("招牌鏡頭", "撕紙轉場、拍立得、手寫字，像在翻旅行手帳", [3, 3, 3, 3],
              ["左飄", "慢推", "右飄"], [("撕紙", 0.6)], grade=G(filter="日系清新", filter_amount=0.7),
              sig=[("拍立得掉落", 3, ["Day 1", "Day 2", "Day 3"])], title="手寫底線標題",
              words=["出發", "好好玩"], word_style="文青手寫", word_every=4, bpm=92),
    "穿越旅行": P("招牌鏡頭", "鏡頭一張一張穿越照片進到下一個地方，立體推鏡", [3, 3, 3],
              ["3D推近", "3D推近", "斜推"], [("穿越照片", 0.7)], speeds=("英雄時刻",),
              grade=G(lut="夏日", lut_amount=0.6), overlays=[("太陽光束", 0.25, "濾色")], p3d=1,
              sig_open="寬銀幕開場", title="", words=["EXPLORE", "GO"], word_style="英文窄體", word_every=4, bpm=100),
    "快門瞬間": P("招牌鏡頭", "相機快門轉場、閃光、定格，像在拍照", [2, 2, 3],
              ["衝擊推近", "慢推"], [("相機快門", 0.4)], hits=("閃白", "無"), grade=G(filter="鮮豔", filter_amount=0.5),
              sig=[("定格人物介紹", 3, ["咔嚓", "這一刻", "笑一個"])], title="字距收縮標題", bpm=108),
    "招牌大秀": P("招牌鏡頭", "所有招牌鏡頭輪流出場：字在人後、定格、拍立得、分屏、分身", [3, 2, 3, 2],
              ["慢推", "衝擊推近", "3D推近", "甩入右"], [("穿越照片", 0.5), ("撕紙", 0.5), ("條帶分屏", 0.4),
                                                    ("相機快門", 0.4)], hits=("閃白", "震動", "無"),
              grade=G(filter="鮮豔", filter_amount=0.6, contrast=0.12),
              sig=[("字在人物後面", 5, ["WOW"]), ("定格人物介紹", 5, ["主角"]), ("拍立得掉落", 5, ["回憶"]),
                   ("分屏卡點", 5), ("人物分身", 5)],
              pulse=(["節拍縮放", "節拍色差"], 4), title="疊影衝擊標題", bpm=116),
}
_rest2 = {k: v for k, v in PRO.items() if k not in _SIGNATURE}
PRO.clear()
PRO.update(_SIGNATURE)       # 招牌鏡頭放最前面
PRO.update(_rest2)

# AI 3D 照片：這些類別每 2 張照片用一次立體推鏡（電影、旅行、回憶、婚禮、簡約、歌詞）
for _n, _t in PRO.items():
    _t.setdefault("p3d", 2 if _t["cat"] in ("電影感", "旅行 Vlog", "回憶溫馨", "婚禮浪漫", "簡約質感", "歌詞 MV",
                                          "復古懷舊") else 0)

# 舊範本也加上節拍脈衝（照類別）
_PULSE_BY_CAT = {"節拍卡點": (["節拍放射模糊", "節拍色差", "節拍閃光"], 1), "時尚潮流": (["節拍閃光", "節拍拉伸"], 2),
                 "運動活力": (["節拍震動", "節拍放射模糊"], 2), "科技未來": (["節拍故障條", "節拍色差"], 2),
                 "節慶派對": (["節拍彩色閃", "節拍縮放"], 2)}
for _n, _t in PRO.items():
    if not _t["pulse"] and _t["cat"] in _PULSE_BY_CAT:
        _t["pulse"] = _PULSE_BY_CAT[_t["cat"]]
PRO["動作大片"]["pulse"] = (["節拍震動", "節拍晃動模糊"], 2)
PRO["好萊塢預告"]["pulse"] = (["節拍暗角"], 4)

PRO_CATS = list(dict.fromkeys(t["cat"] for t in PRO.values()))
for _c in ("花俏系", "招牌鏡頭"):
    PRO_CATS.remove(_c)
    PRO_CATS.insert(0, _c)          # 最新、最花俏的放最前面（招牌鏡頭第一）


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
                    from mvmaker.autopick import detect_faces
                    fs = detect_faces(img)
                    if True:
                        if len(fs):
                            x, y, fw, fh = fs[0]
                            x, y = max(0, x), max(0, y)
                            d["face"] = ((x + fw / 2) / g.shape[1], (y + fh / 2) / g.shape[0])
                            d["faces"] = int(len(fs))
                            # 笑臉：臉的下半部找笑容
                            from mvmaker.autopick import smile_detector
                            sd = smile_detector()
                            if sd is not None:
                                roi = g[y + fh // 2:y + fh, x:x + fw]
                                if roi.size and len(sd.detectMultiScale(roi, 1.7, 20, minSize=(fw // 4, fh // 8))):
                                    d["smile"] = True
                    d["aspect"] = g.shape[1] / g.shape[0]
                    # 色調（統一色調用）：亮度、暖冷
                    sm = cv2.resize(img, (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)
                    d["lum"] = float(sm.mean() / 255)
                    d["warm"] = float((sm[..., 0].mean() - sm[..., 2].mean()) / 255)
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
_SFX_SETS = {
    # 類別 → (轉場短, 轉場長, 重擊, 大字, 片頭, 爆點)
    "default": ("咻短", "咻長", "重擊", "啵", "電影重低音", "電影重低音"),
    "電影感": ("咻低沉", "咻長", "大鼓", "鈸", "電影重低音", "電影重低音"),
    "搞笑趣味": ("卡通跳", "滑哨上升", "咕咚落下", "啵", "歡樂號角", "搞笑喇叭"),
    "可愛童趣": ("啾啾", "魔法閃亮", "啵", "叮", "魔法閃亮", "歡樂號角"),
    "回憶溫馨": ("掃過", "咻長", "小鼓", "叮", "魔法閃亮", "鈸"),
    "婚禮浪漫": ("掃過", "魔法閃亮", "小鼓", "叮", "魔法閃亮", "鈸"),
}
_SFX_VOL = {"咻短": 0.45, "咻長": 0.45, "咻低沉": 0.5, "重擊": 0.55, "大鼓": 0.55, "啵": 0.5, "電影重低音": 0.65,
            "掃過": 0.35, "小鼓": 0.4, "叮": 0.4, "魔法閃亮": 0.4, "鈸": 0.4}


def _add_sfx(p, tp, trans_at, hits_at, drops, start_media, end, words, has_title):
    from .sfx import sfx_path
    st = _SFX_SETS.get(tp["cat"], _SFX_SETS["default"])
    tr_s, tr_l, hit_s, word_s, title_s, drop_s = st
    at = p.add_track("audio")
    at.name = "音效"
    ev = []
    if has_title:
        ev.append((start_media, title_s))
    for a, tr in trans_at:
        ev.append((a - 0.12, tr_l if tr in ("光速線", "縮放模糊", "推擠縮放", "鏡頭甩動左", "鏡頭甩動上") else tr_s))
    for a, h in hits_at:
        if h in ("閃白", "震動", "閃黑"):
            ev.append((a, hit_s))
    for w in words:
        ev.append((w.start, word_s))
    for d in drops:
        ev.append((d, drop_s))
    # 招牌鏡頭的音效：定格「咔嚓」、拍立得「咻」、手機「叮」、分屏「啵」、字在人後「重擊」
    for c in p.clips:
        sg = getattr(c, "sig", "無")
        if sg == "定格人物介紹":
            ev.append((c.start + c.dur * c.sig_t, "相機快門"))
        elif sg == "拍立得掉落":
            ev.append((c.start, "咻長"))
        elif sg == "手機畫面框":
            ev.append((c.start + 0.3, "通知音"))
        elif sg == "分屏卡點":
            ev.append((c.start, "啵"))
        elif sg in ("字在人物後面", "雜誌封面"):
            ev.append((c.start + 0.05, "重擊"))
        elif sg == "寬銀幕開場":
            ev.append((c.start + 0.2, "電影重低音"))
    ev.sort()
    last = -9.0
    n = 0
    for t, name in ev:
        if t < 0 or t > end - 0.2 or t - last < 0.45:     # 太密就跳過，不要吵
            continue
        try:
            path = sfx_path(name)
        except Exception:
            continue
        from mvmaker.media import probe
        try:
            d = float(probe(path)["duration"] or 0.6)
        except Exception:
            d = 0.6
        c = Clip("audio", at.id, round(max(0.0, t), 3), round(min(d, 3.0), 3), path, name=f"音效：{name}", src_len=d,
                 volume=_SFX_VOL.get(name, 0.45))
        c.auto = "專業範本"
        p.clips.append(c)
        last = t
        n += 1
    return n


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


def _dims(path):
    try:
        from mvmaker.core import VIDEO_EXT
        if os.path.splitext(path)[1].lower() in VIDEO_EXT:
            from mvmaker.media import probe
            i = probe(path)
            return (i["width"] or 16), (i["height"] or 9)
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
            try:
                o = im.getexif().get(274, 1)
                if o in (5, 6, 7, 8):
                    w, h = h, w
            except Exception:
                pass
            return w, h
    except Exception:
        return 16, 9


def _cover_crop(path, W, H, wf, hf):
    """裁切成：用「填滿」放大後，剛好占畫面 wf×hf 的大小。"""
    vw, vh = _dims(path)
    base = max(W / vw, H / vh)
    dw, dh = vw * base, vh * base
    cw = min(1.0, wf * W / dw)
    ch = min(1.0, hf * H / dh)
    return (1 - cw) / 2, (1 - ch) / 2


def _layout_slot(p, layout, items, a, d, tp, track, durations, slot_i, tr_name, tr_beats):
    """分割畫面 S2/S3、四宮格 G4、子母畫面 PIP。回傳 (用了幾個素材, 第一個片段)。"""
    from mvmaker.core import IMAGE_EXT
    W, H = p.size(720)
    main = track("video", 0)

    def mk(path, tr, st, du, **kw):
        kind = "photo" if os.path.splitext(path)[1].lower() in IMAGE_EXT else "video"
        c = _add(p, kind, tr, st, du, path=path, name=os.path.basename(path), **kw)
        if kind == "video":
            c.src_len = float(durations.get(path) or 0)
            c.src_in = round(max(0.0, (c.src_len - du) / 2), 3) if c.src_len > du else 0.0
        _grade(c, tp["grade"])
        return c

    if layout in ("S2", "S3"):
        n = int(layout[1])
        # 底下黑底，n 條直條依序滑進來
        bg = _add(p, "color", main, a, d, fill_color="#000000", name="分割底")
        if slot_i and tr_name != "無":
            bg.trans, bg.trans_dur = tr_name, round(min(d / 3, tr_beats * 60 / tp["bpm"] * 2), 2)
        first = bg
        for k in range(n):
            path = items[k]
            cl, ct = _cover_crop(path, W, H, 1.0 / n * 0.985, 1.0)
            st = a + d * 0.12 * k
            c = mk(path, track("video", k + 1), st, a + d - st, crop_l=cl, crop_r=cl, crop_t=ct, crop_b=ct,
                   x=(k - (n - 1) / 2) / n)
            sy = -1.0 if k % 2 == 0 else 1.0
            c.keyframes = [_kf(0, E_OUT, y=sy * 1.0, x=c.x, scale=1.0), _kf(min(0.4, c.dur * 0.4), y=0, x=c.x),
                           _kf(c.dur, E_LIN, y=0, x=c.x, scale=1.04)]
            c.motion_blur = tp["mblur"]
        return n, first
    if layout == "G4":
        bg = _add(p, "color", main, a, d, fill_color="#000000", name="四宮格底")
        if slot_i and tr_name != "無":
            bg.trans, bg.trans_dur = tr_name, round(min(d / 3, tr_beats * 60 / tp["bpm"] * 2), 2)
        pos = [(-0.25, -0.25), (0.25, -0.25), (-0.25, 0.25), (0.25, 0.25)]
        for k in range(4):
            path = items[k]
            cl, ct = _cover_crop(path, W, H, 1.0, 1.0)
            st = a + d * 0.1 * k
            c = mk(path, track("video", k + 1), st, a + d - st, crop_l=cl, crop_r=cl, crop_t=ct, crop_b=ct,
                   x=pos[k][0], y=pos[k][1], scale=0.49)
            c.keyframes = [_kf(0, E_BOUNCE, x=pos[k][0], y=pos[k][1], scale=0.2),
                           _kf(min(0.4, c.dur * 0.4), x=pos[k][0], y=pos[k][1], scale=0.49),
                           _kf(c.dur, E_LIN, x=pos[k][0], y=pos[k][1], scale=0.5)]
        return 4, bg
    # PIP：模糊放大的同一張當背景，中間一張卡片轉進來
    path = items[0]
    bg = mk(path, main, a, d, blur=0.7, brightness=-0.3, scale=1.2)
    bg.blur, bg.brightness = 0.7, -0.3
    if slot_i and tr_name != "無":
        bg.trans, bg.trans_dur = tr_name, round(min(d / 3, tr_beats * 60 / tp["bpm"] * 2), 2)
    cl, ct = _cover_crop(path, W, H, 1.0, 1.0)
    c = mk(path, track("video", 1), a, d, crop_l=cl, crop_r=cl, crop_t=ct, crop_b=ct, scale=0.66)
    r = 6 if slot_i % 2 else -6
    c.keyframes = [_kf(0, E_OUT, scale=0.3, rotation=r * 3, y=0.2), _kf(min(0.5, d * 0.45), scale=0.66, rotation=r * 0.3, y=0),
                   _kf(d, E_LIN, scale=0.7, rotation=0, y=0)]
    c.motion_blur = tp["mblur"]
    return 1, bg


def add_subtitles(p: Project, rows: list, tp: dict):
    """自動字幕：rows = [{start, end, text, words?}]。歌詞 MV 範本用大字置中。"""
    from .text import TEXT_STYLES
    from . import textanim as TA
    tr = p.subtitle_track()
    p.clips = [c for c in p.clips if not (c.track == tr.id and c.kind == "text")]
    style = tp.get("sub_style") or ("綜藝大字" if tp.get("lyric") else "電影字幕")
    for r in rows:
        txt = (r.get("text") or "").strip()
        if not txt:
            continue
        a, b = float(r["start"]), float(r["end"])
        c = Clip("text", tr.id, round(a, 3), round(max(0.4, b - a), 3), text=txt, name="字幕")
        for k, v in TEXT_STYLES.get(style, {}).items():
            if hasattr(c, k):
                setattr(c, k, v)
        c.text_style = style
        if tp.get("lyric"):
            c.font_size = 120
            c.y = 0.0
            c.text_in = tp.get("sub_anim") if tp.get("sub_anim") in TA.ALL_IN else "逐字彈跳落下"
            c.text_out = "淡出"
            c.text_loop = "呼吸" if "呼吸" in TA.ALL_LOOP else "無"
        else:
            c.font_size = 78
            c.y = 0.36
            c.text_in = tp.get("sub_anim") if tp.get("sub_anim") in TA.ALL_IN else "淡入"
            c.text_out = "淡出"
        if r.get("words"):
            from .app_ai import _word_marks
            c.words = _word_marks({"start": a, "words": r["words"]}, txt)
            if c.text_in == "逐字跳色":
                c.hl_color = "#FFD84A"
        c.auto = "專業範本"
        p.clips.append(c)
    try:
        from .subs import fix_overlaps
        fix_overlaps(p)
    except Exception:
        pass


def build_pro(p: Project, name: str, media: list[str], music: str | None = None, title: str = "",
              beats: list[float] | None = None, durations: dict | None = None, music_dur: float = 0.0,
              seed: int = 7, smart: dict | None = None, subs: list | None = None, mus=None,
              sfx: bool = True) -> int:
    """照分鏡劇本排出一整支影片（會清掉原本的時間軸）。回傳用到的素材數。
    mus = music.Music（強拍、段落）：副歌剪快、前奏剪慢、重擊只放在強拍、爆點大爆發。sfx = 自動配音效。"""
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
    hits_at, trans_at = [], []
    max_slots = 400
    while mi < len(vis) and slot_i < max_slots:
        spec = tp["slots"][slot_i % len(tp["slots"])]
        collage_n = 0
        layout = ""
        if isinstance(spec, tuple):
            tok, nb = spec
            if tok.startswith("C"):
                collage_n = int(tok[1:])
                if not tp["collage"] or len(vis) - mi < collage_n:
                    collage_n = 0
            else:
                need_n = {"S2": 2, "S3": 3, "G4": 4, "PIP": 1}.get(tok, 1)
                if len(vis) - mi >= need_n:
                    layout = tok
        else:
            nb = spec
        # ---- 招牌鏡頭：sig=[(名稱, 每幾段, [字…]), …]；第一段可以用 sig_open（寬銀幕開場…）
        slot_sig, slot_sig_text = "", ""
        if not (collage_n or layout):
            if slot_i == 0 and tp.get("sig_open"):
                slot_sig, slot_sig_text = tp["sig_open"], title or ""
            for sg in (tp.get("sig") or []):
                nm_, every_, words_ = sg[0], sg[1], (sg[2] if len(sg) > 2 else [])
                if slot_i % every_ == every_ - 1 and not slot_sig:
                    from .signature import NEEDS_PERSON
                    if nm_ in NEEDS_PERSON and smart:
                        def _has_person(pth):
                            return bool(smart.get(pth, {}).get("face")) or os.path.splitext(pth)[1].lower() in VIDEO_EXT
                        if not _has_person(vis[mi]):
                            # 往後找最近一張有人的，換到這一段來
                            j_ = next((j for j in range(mi + 1, min(len(vis), mi + 8)) if _has_person(vis[j])), None)
                            if j_ is None:
                                continue        # 附近都沒有人：不用人物類的招牌鏡頭
                            vis = list(vis)
                            vis[mi], vis[j_] = vis[j_], vis[mi]
                    slot_sig = nm_
                    k_ = slot_i // every_
                    slot_sig_text = words_[k_ % len(words_)] if words_ else ""
            if slot_sig:
                nb = max(nb, int(math.ceil(2.6 / (60.0 / tp["bpm"]))))    # 招牌鏡頭至少 2.6 秒
        if mus is not None and gi < len(grid):
            e_ = mus.energy_at(grid[gi])
            sec_ = mus.section_at(grid[gi])
            if sec_ in ("前奏", "尾奏") or e_ < 0.3:
                nb = int(round(nb * 1.6)) if not (collage_n or layout) else nb
            elif sec_ == "副歌" and e_ > 0.7 and not (collage_n or layout):
                nb = max(1, int(round(nb * 0.6)))
        a = grid[gi] if gi < len(grid) else t
        b = grid[min(gi + nb, len(grid) - 1)]
        if b <= a + 0.2:
            b = a + nb * 60.0 / tp["bpm"]
        d = b - a
        gi += nb
        move = tp["moves"][slot_i % len(tp["moves"])]
        hit = tp["hits"][slot_i % len(tp["hits"])]
        tr_name, tr_beats = tp["trans"][slot_i % len(tp["trans"])]
        if layout:
            n_used, first = _layout_slot(p, layout, vis[mi:], a, d, tp, track, durations, slot_i, tr_name, tr_beats)
            mi += n_used
            used += n_used
            slots_made.append((a, d, first))
        elif collage_n:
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
            if slot_sig:
                c.sig, c.sig_text = slot_sig, slot_sig_text
                if slot_sig in ("拍立得掉落", "手機畫面框", "分屏卡點", "雜誌封面", "字在人物後面"):
                    ox = ks[0].get("x", 0.0) if ks else 0.0           # 保留對準人臉的位移
                    oy = ks[0].get("y", 0.0) if ks else 0.0
                    ks = [_kf(0, scale=1.0, x=ox, y=oy), _kf(d, scale=1.06, x=ox, y=oy)]   # 招牌鏡頭本身就有動作，運鏡放輕
            c.keyframes = ks
            c.motion_blur = tp["mblur"]
            # AI 3D 照片：慢的運鏡改成真的立體推鏡（每隔幾張一次；沒有模型就只是一般運鏡）
            if c.kind == "photo" and tp.get("p3d") and move in _P3D_MOVES and (slot_i % tp["p3d"] == 0):
                c.photo3d = _P3D_MOVES[move]
                c.photo3d_amount = 1.2
            # AI 人物特效：person=(效果清單, 每幾張一次, 顏色)
            if tp.get("person") and c.kind in ("photo", "video") and slot_i % tp["person"][1] == tp["person"][1] - 1:
                fxs = tp["person"][0]
                c.person_fx = fxs[(slot_i // tp["person"][1]) % len(fxs)]
                if len(tp["person"]) > 2:
                    c.person_color = tp["person"][2]
            if slot_i and tr_name != "無":
                c.trans = tr_name
                c.trans_dur = round(min(d / 2.5, max(0.15, tr_beats * 60.0 / tp["bpm"] * 2)), 2)
            mi += 1
            used += 1
            slots_made.append((a, d, c))
        # ---- 節拍重擊（有音樂分析時：只放在強拍或副歌；前奏不放）
        if mus is not None and hit not in ("無",):
            if mus.section_at(a) in ("前奏", "尾奏") or not (mus.is_downbeat(a, 0.12) or mus.section_at(a) == "副歌"):
                hit = "無"
        if hit != "無":
            hits_at.append((a, hit))
        if slot_i and tr_name != "無":
            trans_at.append((a, tr_name))
        if slot_i and hit not in ("無", "震動"):
            ov = track("video", 6)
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
    # ---- 片頭標題（疊在第一段上；有字幕時要在第一句歌詞之前播完）
    first_sub = min([float(r["start"]) for r in (subs or []) if (r.get("text") or "").strip()], default=None)
    if tp["title"] and first_sub is not None and first_sub - start_media < 1.5:
        tp = dict(tp, title="")
    if tp["title"]:
        d = min(cards.default_dur(tp["title"]), max(2.5, end - start_media))
        if first_sub is not None:
            d = min(d, first_sub - start_media - 0.1)
        c = _card(p, tp["title"], start_media, d, title=title)
        c.auto = "專業範本"
        # 片頭一開始閃一下
        fc = _add(p, "color", track("video", 6), start_media, 0.25, fill_color="#FFFFFF", name="閃白")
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
    from . import packs
    for el, op, blend in tp["overlays"]:
        real = packs.match(el, seed + k)
        if real:
            # 素材包裡有真實的光效影片：用真的（比程式畫的自然）
            for c in packs.overlay_clips(track("video", 6 + k).id, real, start_media, end - start_media,
                                         min(1.0, op * 1.6), "濾色"):
                c.auto = "專業範本"
                p.clips.append(c)
        else:
            _add(p, "element", track("video", 6 + k), start_media, end - start_media, elem=el, name=el,
                 opacity=op, blend=blend)
        k += 1
    if tp["frame"]:
        _add(p, "element", track("video", 12), start_media, end - start_media, elem=tp["frame"], name=tp["frame"])
    # ---- 節拍脈衝（每 N 拍一次：閃光、放射模糊、色差…，用很短的調整圖層）
    if tp["pulse"]:
        effs, every = tp["pulse"]
        pt = track("video", 5)
        beats_in = [g for g in grid if start_media + 0.3 <= g < end - 0.2]
        if len(beats_in) > 1:
            iv = max(0.15, (beats_in[-1] - beats_in[0]) / (len(beats_in) - 1))
        else:
            iv = 0.5
        pd = round(min(0.35, iv * 0.8), 3)
        k = 0
        for j, g in enumerate(beats_in):
            ev = every
            if mus is not None:
                sec_ = mus.section_at(g)
                if sec_ in ("前奏", "尾奏", "橋段"):
                    continue
                if sec_ == "副歌":
                    ev = max(1, every // 2)
            if j % ev:
                continue
            if g + pd > end:
                break
            ad = _add(p, "adjust", pt, g, pd, name="節拍特效", effect=effs[k % len(effs)])
            k += 1
    # ---- 爆點（能量突然升高）：閃白 + 放射模糊 + 重低音
    drops = [d_ for d_ in (mus.drops if mus is not None else []) if start_media + 1 < d_ < end - 1]
    for d_ in drops:
        fc = _add(p, "color", track("video", 6), d_, 0.3, fill_color="#FFFFFF", name="爆點閃白")
        fc.keyframes = [_kf(0, E_OUT, opacity=1.0), _kf(0.3, opacity=0.0)]
        _add(p, "adjust", track("video", 5), d_, 0.45, name="爆點", effect="節拍放射模糊")
    # ---- 自動音效：轉場「咻」、重擊「碰」、大字「啵」、片頭重低音、爆點
    if sfx:
        _add_sfx(p, tp, trans_at, hits_at, drops, start_media, end,
                 [c for c in p.clips if c.name == "大字"], bool(tp["title"]))
    # ---- 自動字幕（歌詞 / 語音）
    if subs:
        add_subtitles(p, subs, tp)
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
