"""自動成片 3.0（不用 AI 金鑰）：電腦自己當導演。

1. 看音樂（music.analyze）：速度、能量、副歌 → 自動挑最合適的範本（也可以指定風格）。
2. 看素材（tpl2.smart_analyze）：清晰度、人臉、笑臉、拍攝時間、色調。
3. 依拍攝時間排、拿掉重複與太糊的；不同天的素材自動加「第幾天」章節卡。
4. 照範本排好以後：副歌放最好的畫面（笑臉、有人、清楚），前後畫面的亮度與冷暖調一致。
"""
from __future__ import annotations

import datetime
import os

STYLES = ["自動（依音樂挑）", "招牌鏡頭", "花俏系", "節拍卡點", "電影感", "旅行 Vlog", "回憶溫馨", "婚禮浪漫",
          "簡約質感", "歌詞 MV", "復古懷舊"]
LENGTHS = ["跟歌一樣長", "約 1 分鐘", "約 30 秒", "約 15 秒"]


_CNY = {2018: (2, 16), 2019: (2, 5), 2020: (1, 25), 2021: (2, 12), 2022: (2, 1), 2023: (1, 22), 2024: (2, 10),
        2025: (1, 29), 2026: (2, 17), 2027: (2, 6), 2028: (1, 26), 2029: (2, 13), 2030: (2, 3), 2031: (1, 23),
        2032: (2, 11)}


# 中秋（農曆 8/15）的國曆日期
_MOON = {2018: (9, 24), 2019: (9, 13), 2020: (10, 1), 2021: (9, 21), 2022: (9, 10), 2023: (9, 29), 2024: (9, 17),
         2025: (10, 6), 2026: (9, 25), 2027: (9, 15), 2028: (10, 3), 2029: (9, 22), 2030: (9, 12), 2031: (10, 1),
         2032: (9, 19)}


def _mothers_day(y):
    """五月第二個星期日。"""
    d = datetime.date(y, 5, 1)
    return d + datetime.timedelta(days=(6 - d.weekday()) % 7 + 7)


_SOLSTICE = {2020: 21, 2021: 21, 2022: 22, 2023: 22, 2024: 21, 2025: 21, 2026: 22, 2027: 22, 2028: 21, 2029: 21, 2030: 22}


def holiday_of(d) -> str:
    """一個日期是不是節日：聖誕（12/20~12/26）、跨年（12/30~1/2）、新春（農曆初一前 3 天到後 6 天）、
    情人節（2/13~2/15）、母親節（五月第二個星期日前 3 天到隔天）、父親節（8/7~8/9）、中秋（前 2 天到隔天）、教師節（9/27~9/29）、冬至（當天，比聖誕優先）。"""
    import datetime
    md = (d.month, d.day)
    if md == (12, _SOLSTICE.get(d.year, 22 if d.year % 4 in (2, 3) else 21)):   # 冬至當天（台灣時間）比聖誕優先
        return "冬至"
    if (12, 20) <= md <= (12, 26):
        return "聖誕"
    if md >= (12, 30) or md <= (1, 2):
        return "跨年"
    if md == (2, 14):                                  # 情人節當天比過年優先（2026 年 2/14 在過年前 3 天）
        return "情人節"
    c = _CNY.get(d.year)
    if c:
        diff = (d.date() - datetime.date(d.year, *c)).days
        if -3 <= diff <= 6:
            return "新春"
    dd = d.date() if hasattr(d, "date") else d
    if (2, 13) <= md <= (2, 15):
        return "情人節"
    if -3 <= (dd - _mothers_day(d.year)).days <= 1:
        return "母親節"
    if (8, 7) <= md <= (8, 9):
        return "父親節"
    m = _MOON.get(d.year)
    if m and -2 <= (dd - datetime.date(d.year, *m)).days <= 1:
        return "中秋"
    if (9, 27) <= md <= (9, 29):
        return "教師節"
    return ""


def detect_holiday(paths) -> str:
    """照片大多數（6 成以上、至少 3 張）在同一個節日拍的 → 回傳節日名稱。只看 EXIF。"""
    from .tpl2 import exif_time
    from collections import Counter
    hs = []
    for pth in list(paths)[:80]:
        if not str(pth).lower().endswith((".jpg", ".jpeg", ".heic", ".png", ".webp")):
            continue
        d = exif_time(pth)
        if d is not None:
            hs.append(holiday_of(d))
    if len(hs) < 3:
        return ""
    h, n = Counter(hs).most_common(1)[0]
    return h if h and n >= 3 and n >= 0.6 * len(hs) else ""


HOLIDAY_TPL = {"聖誕": ["聖誕燈串", "聖誕快樂", "溫暖壁爐", "掛滿聖誕樹", "甜蜜薑餅屋", "雪橇送禮物", "聖誕倒數月曆", "聖誕襪驚喜", "聖誕花圈", "立體賀卡"], "跨年": ["跨年倒數", "水晶球倒數", "照片拼字", "新年願望清單"], "新春": ["新春紅包", "新春窗花", "幸運刮刮樂", "圍爐火鍋", "麻將胡了", "老照相館", "福到了"], "情人節": ["情人節告白", "飛機畫愛心"],
               "冬至": ["冬至湯圓", "暖暖毛線"], "母親節": ["母親節花束"], "父親節": ["金牌老爸"], "中秋": ["中秋團圓"], "教師節": ["謝謝老師"]}


def pick_template(mus, has_lyrics: bool, style: str, info: dict, seed: int = 0) -> str:
    """依音樂和素材挑範本名稱。"""
    from .tpl2 import PRO
    import random
    rnd = random.Random(seed)
    if style and not style.startswith("自動"):
        names = [n for n, t in PRO.items() if t["cat"] == style]
        return rnd.choice(names) if names else next(iter(PRO))
    bpm = mus.bpm if mus is not None else 100
    energy = (sum(mus.energy) / len(mus.energy)) if (mus is not None and mus.energy) else 0.5
    people = sum(1 for d in info.values() if d.get("face"))
    ratio = people / max(1, len(info))
    hol = detect_holiday(info.keys()) if info else ""
    if hol and not has_lyrics and any(n in PRO for n in HOLIDAY_TPL[hol]):
        return rnd.choice([n for n in HOLIDAY_TPL[hol] if n in PRO])
    if has_lyrics:
        cands = ["歌詞閃耀", "歌詞MV 卡拉OK", "歌詞MV 抒情"] if bpm < 110 else ["歌詞MV 卡點", "歌詞閃耀"]
    elif bpm >= 122 and energy > 0.45:
        cands = ["電音節拍", "霓虹卡點", "分屏節奏", "光速轉場"] + (["分身舞者", "主角介紹"] if ratio > 0.3 else [])
    elif bpm >= 105:
        cands = ["招牌大秀", "旅行大片", "派對彩帶"] + (["主角介紹", "字在人後", "人物跳出"] if ratio > 0.3 else
                                                     ["穿越旅行", "撕紙手帳"])
    elif bpm >= 88:
        cands = ["拍立得回憶", "撕紙手帳", "穿越旅行", "3D 立體相簿"] + (["雜誌大片", "人物發光"] if ratio > 0.3 else [])
    else:
        cands = ["電影開場", "雪夜溫柔", "3D 立體相簿", "拍立得回憶"]
    cands = [c for c in cands if c in PRO] or list(PRO)
    return rnd.choice(cands)


def target_length(choice: str, music_dur: float) -> float:
    return {"約 5 分鐘": 300.0, "約 3 分鐘": 180.0, "約 1 分鐘": 60.0, "約 30 秒": 30.0,
            "約 15 秒": 15.0}.get(choice, music_dur or 0.0)


def trim_to(p, end: float):
    """把整支影片剪到 end 秒（片尾淡出）。"""
    if end <= 0:
        return
    keep = []
    for c in p.clips:
        if c.start >= end - 0.05:
            continue
        if c.start + c.dur > end:
            c.dur = round(end - c.start, 3)
            if c.kind == "audio":
                c.fade_out = min(2.0, c.dur / 3)
        keep.append(c)
    p.clips = keep


def unify_color(p, info: dict, strength: float = 0.7):
    """每段的亮度、冷暖往全部素材的中間值靠一點（不同相機、不同時間拍的看起來才一致）。"""
    lums = [d["lum"] for d in info.values() if "lum" in d]
    warms = [d["warm"] for d in info.values() if "warm" in d]
    if len(lums) < 3:
        return 0
    lums.sort()
    warms.sort()
    tl, tw = lums[len(lums) // 2], warms[len(warms) // 2]
    n = 0
    for c in p.clips:
        if c.kind not in ("photo", "video") or c.path not in info:
            continue
        d = info[c.path]
        if "lum" not in d:
            continue
        db = max(-0.15, min(0.15, (tl - d["lum"]) * strength))
        dt = max(-0.2, min(0.2, (tw - d["warm"]) * strength * 2.0))
        if abs(db) > 0.01 or abs(dt) > 0.01:
            c.brightness = round(c.brightness + db, 3)
            c.temperature = round(c.temperature + dt, 3)
            n += 1
    return n


def _score(d: dict) -> float:
    s = float(d.get("score", 1.0) or 0)
    if d.get("face"):
        s += 0.6
    if d.get("smile"):
        s += 0.8
    s += 0.1 * min(3, d.get("faces", 0))
    return s


def chorus_best(p, info: dict, mus, max_dist: int = 6):
    """副歌裡的照片，和附近（前後 6 段內）副歌外更好的照片交換：副歌一到就是最精彩的畫面。"""
    if mus is None or not mus.chorus_ranges():
        return 0
    main = p.main_track().id
    photos = sorted([c for c in p.clips if c.track == main and c.kind == "photo" and c.path in info
                     and c.sig in ("", "無")], key=lambda c: c.start)
    inch = [i for i, c in enumerate(photos) if mus.section_at(c.start + c.dur / 2) == "副歌"]
    outch = [i for i in range(len(photos)) if i not in inch]
    swaps = 0
    used = set()
    for i in sorted(inch, key=lambda i: _score(info[photos[i].path])):
        ci = photos[i]
        best, bj = _score(info[ci.path]), None
        for j in outch:
            if j in used or abs(j - i) > max_dist:
                continue
            sj = _score(info[photos[j].path])
            if sj > best + 0.3:
                best, bj = sj, j
        if bj is not None:
            cj = photos[bj]
            ci.path, cj.path = cj.path, ci.path
            ci.name, cj.name = os.path.basename(ci.path), os.path.basename(cj.path)
            # 對準人臉的位移跟著照片走（運鏡的縮放留在原來的位置）
            for a_, b_ in ((ci, cj),):
                oa = [(k.get("x", 0.0), k.get("y", 0.0)) for k in a_.keyframes]
                ob = [(k.get("x", 0.0), k.get("y", 0.0)) for k in b_.keyframes]
                ma = oa[0] if oa else (0.0, 0.0)
                mb = ob[0] if ob else (0.0, 0.0)
                for k in a_.keyframes:
                    k["x"], k["y"] = round(k.get("x", 0.0) - ma[0] + mb[0], 4), round(k.get("y", 0.0) - ma[1] + mb[1], 4)
                for k in b_.keyframes:
                    k["x"], k["y"] = round(k.get("x", 0.0) - mb[0] + ma[0], 4), round(k.get("y", 0.0) - mb[1] + ma[1], 4)
                if not a_.keyframes and mb != (0.0, 0.0):
                    a_.keyframes = [{"t": 0.0, "x": mb[0], "y": mb[1]}, {"t": a_.dur, "x": mb[0], "y": mb[1]}]
                if not b_.keyframes and ma != (0.0, 0.0):
                    b_.keyframes = [{"t": 0.0, "x": ma[0], "y": ma[1]}, {"t": b_.dur, "x": ma[0], "y": ma[1]}]
            ci.photo3d, cj.photo3d = cj.photo3d, ci.photo3d
            used.add(bj)
            swaps += 1
    return swaps


def day_chapters(p, info: dict, start_media: float = 0.0):
    """素材跨好幾天：每一天第一段加「章節大編號」字卡（01 第一天…）。"""
    from .templates import _card
    main = p.main_track().id
    clips = sorted([c for c in p.clips if c.track == main and c.kind in ("photo", "video") and c.path in info],
                   key=lambda c: c.start)
    days = []
    for c in clips:
        t = info[c.path].get("time")
        if not t:
            continue
        day = datetime.date.fromtimestamp(t)
        if not days or day != days[-1][0]:
            days.append((day, c))
    if len(days) < 2 or len(days) > 12:
        return 0
    zh = "一二三四五六七八九十"
    n = 0
    for k, (day, c) in enumerate(days):
        if c.start < start_media + 1.0 and k == 0:
            continue            # 第一天的開頭通常已經有片頭標題
        label = f"第{zh[k] if k < 10 else k + 1}天"
        place = ""
        try:
            from .places import place_of
            place = place_of(c.path) or ""
        except Exception:
            pass
        cc = _card(p, "章節大編號", c.start, round(min(3.0, max(1.6, c.dur)), 2),
                   f"{k + 1:02d}\n{label}　{place or f'{day.month}/{day.day}'}")
        cc.auto = "專業範本"
        n += 1
    return n
