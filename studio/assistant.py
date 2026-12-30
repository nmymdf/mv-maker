"""剪片助手（v6.2）：聽懂平常的話 → 挑影音工坊本來就有的功能 → 給人看、按「好」才做 → 一次復原。

‧ 先用程式聽（quick，馬上回答、不需要 AI），聽不出來才問本機 AI（brain）；AI 只能從 FNS 挑功能，不能自己改時間軸。
  （12/30 考試：讓模型直接寫時間軸指令，9B 6 題有 2 題把照片全刪了；挑功能 32 題對 29。）
‧ 要做什麼、會動到哪幾張，由程式照實說，不用 AI 編的句子。
‧ 做完核對：不是「拿掉」這一類的工作，照片影片少了就自動還原（Runner）。
加新功能時在 FNS 加一行；說法加在 finder.WORDS，quick 就聽得懂。"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from PySide6.QtCore import QTimer

from .guide import Facts


@dataclass
class Fn:
    name: str
    desc: str                       # 給 AI 看的一句話
    run: object                     # 主視窗方法名稱，或 fn(app, clips, n, t)
    on: str = "none"                # 對什麼做：pic 照片影片、photo、video、sound 有聲音的、text 字、none 整支
    mark: tuple = ()                # 做過的記號（片段屬性）；做過的不再按（那會變成拿掉）
    need: str = ""                  # music / sub / pics / one（一定要指定哪一張）/ voice
    auto: str = ""                  # 做過會有的自動片段名字
    takes: str = ""                 # n / t：需要數字、文字
    cuts: bool = False              # 會讓片段變少
    go: bool = False                # 只是打開那一頁
    sel: bool = False               # 這個功能沒選就不做 → 沒指定時先幫忙選全部


@dataclass
class Call:
    fn: Fn
    who: list = field(default_factory=list)     # 片段 id；空 = 沒指定
    n: float | None = None
    t: str = ""


# ================================================================ 直接做的小動作
def _seq(a):
    return [c for c in Facts(a).main]


def _arrange(a, order):
    s = _seq(a)
    if len(s) >= 2 and [c.id for c in s] != [c.id for c in order]:
        a._reorder(s, order)


def _to(where):
    def go(a, cs, n, t):
        s = _seq(a)
        ids = {c.id for c in cs}
        pick, rest = [c for c in s if c.id in ids], [c for c in s if c.id not in ids]
        k = 0 if where == "first" else len(rest) if where == "last" else max(0, min(len(rest), int(n or 1) - 1))
        _arrange(a, rest[:k] + pick + rest[k:])
        a.say("換好位置了", "ok")
    return go


def _swap(a, cs, n, t):
    s = _seq(a)
    i, j = (next(k for k, c in enumerate(s) if c.id == x.id) for x in cs[:2])
    s[i], s[j] = s[j], s[i]
    _arrange(a, s)
    a.say("兩張對調好了", "ok")


def _delete(a, cs, n, t):
    a.select([c.id for c in cs])
    a.delete_selected(True)


def _dur(a, cs, n, t):
    a.checkpoint()
    ids = {c.id for c in cs}
    k = sum(bool(a._set_dur_ripple(c, max(0.3, min(60.0, float(n or 3))), ids)) for c in sorted(cs, key=lambda c: -c.start))
    a.after_edit()
    a.say(f"{k} 段改成 {n:g} 秒，後面的自動接上", "ok")


def _dur_by(f):
    def go(a, cs, n, t):
        a.checkpoint()
        ids = {c.id for c in cs}
        k = sum(bool(a._set_dur_ripple(c, round(max(0.5, c.dur * f), 2), ids)) for c in sorted(cs, key=lambda c: -c.start))
        a.after_edit()
        a.say(f"{k} 段{'放久' if f > 1 else '縮短'}一點，後面的自動接上", "ok")
    return go


def _speed(a, cs, n, t):
    a.select([c.id for c in cs])
    a.set_speed(max(0.1, min(8.0, float(n or 1))))


def _step(key, d, lo, hi, word):
    def go(a, cs, n, t):
        a.checkpoint()
        for c in cs:
            setattr(c, key, round(max(lo, min(hi, getattr(c, key) + d)), 3))
        a.after_edit(audio=key == "volume")
        a.say(f"{len(cs)} 段{word}", "ok")
    return go


def _size(f, word):
    def go(a, cs, n, t):
        a.checkpoint()
        for c in cs:
            c.font_size = int(max(20, min(300, c.font_size * f)))
        a.after_edit(audio=False)
        a.say(f"{len(cs)} 段字{word}", "ok")
    return go


def _title(a, cs, n, t):
    a.set_playhead(cs[0].start if cs else 0.0)
    a.add_text(text=t or "在這裡輸入文字", dur=float(n or 4))


def _end_text(a, cs, n, t):
    d = float(n or 4)
    a.set_playhead(max(0.0, Facts(a).vis_end - d))
    a.add_text(text=t or "謝謝觀看", dur=d)


def _filter(a, cs, n, t):
    from . import fx
    nm = pick_name(t, [x for x in fx.FILTERS if x != "無"]) or "電影感"
    a.checkpoint()
    for c in cs:
        c.filter = nm
    a.after_edit(audio=False)
    a.say(f"{len(cs)} 段套了「{nm}」濾鏡", "ok")


def _no_filter(a, cs, n, t):
    a.checkpoint()
    for c in cs:
        c.filter = "無"
    a.after_edit(audio=False)
    a.say(f"{len(cs)} 段的濾鏡拿掉了", "ok")


def _music(a, cs, n, t):
    from . import musicgen
    f = Facts(a)
    st = pick_name(t, musicgen.NAMES) or ("輕快流行" if f.videos and not f.photos else "溫馨木吉他")
    a.make_music(style=st, secs=max(20.0, f.vis_end + 0.5))


def _mute(a, cs, n, t):
    a.checkpoint()
    for c in cs:
        c.mute = True
    a.after_edit()
    a.say(f"{len(cs)} 段關掉聲音了", "ok")


def _denoise(a, cs, n, t):
    a.checkpoint()
    for c in cs:
        c.denoise_ai = True
    a.after_edit()
    a.say(f"{len(cs)} 段去掉背景雜音了", "ok")


def _duck(a, cs, n, t):
    from .guide import _duck as d
    d(a)


def _ratio(r):
    return lambda a, cs, n, t: a.set_ratio(r)


def _photo3d(a, cs, n, t):
    def go():
        a.checkpoint()
        ways = ("3D推近", "3D左右", "3D環繞", "3D上下")
        for i, c in enumerate(cs):
            if a.p.clip(c.id):
                c = a.p.clip(c.id)
                c.photo3d, c.photo3d_amount = ways[i % 4], 1.4
        a.after_edit()
        a.say(f"{len(cs)} 張照片變立體了", "ok")
    a.ensure_model("midas", go, "AI 3D 照片")


def _place_all(a, cs, n, t):
    """素材都還在左邊：依拍攝時間排上時間軸。"""
    from .library import media_kind
    used = {c.path for c in a.p.clips}
    fs = [m for m in a.p.media if m not in used and media_kind(m) in ("photo", "video")]
    if not fs:
        return a.say("素材都已經在時間軸上了")
    a.append_media(fs)
    a.timeline.zoom_fit()
    a.say(f"{len(fs)} 個素材排上時間軸了", "ok")


def _page(*p):
    def go(a, cs, n, t):
        from .guide import _page as g
        g(*p)(a)
    return go


def _right(m):
    return lambda a, cs, n, t: a.show_right(m)


FNS = [
    # ---------------- 照片影片好不好看
    Fn("一鍵 AI 修圖", "好幾種毛病一起修（暗、偏黃、霧、雜點、糊、淡）", "ai_autofix_toggle", "pic", ("_wb", "_haze", "_light", "_pdn", "_sharp", "_vivid")),
    Fn("AI 補光", "臉或畫面太暗、逆光", "backlight_fix_toggle", "pic", ("_light",)),
    Fn("AI 白平衡", "顏色偏黃、偏藍、偏綠", "white_balance_toggle", "pic", ("_wb",)),
    Fn("AI 去霧", "灰灰白白、像有霧", "dehaze_toggle", "pic", ("_haze",)),
    Fn("AI 降噪", "晚上拍的顆粒雜點", "ai_denoise_toggle", "pic", ("_pdn",)),
    Fn("AI 清晰", "有點糊", "ai_sharpen_toggle", "pic", ("_sharp",)),
    Fn("AI 鮮豔", "顏色太淡", "vivid_toggle", "pic", ("_vivid",)),
    Fn("亮一點", "已經修過還想再亮", _step("brightness", 0.1, -1, 1, "調亮了"), "pic"),
    Fn("暗一點", "太亮、刺眼", _step("brightness", -0.1, -1, 1, "調暗了"), "pic"),
    Fn("自然美顏", "皮膚變好、年輕一點", "beauty_toggle", "pic", ("_beauty",)),
    Fn("AI 智慧濾鏡", "想要有風格、有味道，照內容自動配", "smart_filter_toggle", "pic", ("_sfilter",)),
    Fn("套濾鏡", "指定風格：黑白、復古、電影感、日系清新、底片…（t 寫風格）", _filter, "pic", takes="t"),
    Fn("拿掉濾鏡", "不要濾鏡", _no_filter, "pic"),
    Fn("色調統一", "每張顏色差很多，想要看起來一致", "color_unify", "pic", ("_unify",), sel=True),
    Fn("拍歪轉正", "斜斜的、海平面歪", "level_horizon_toggle", "pic", ("_level",)),
    Fn("裁掉黑邊", "檔案本身上下或左右有黑條", "black_bars_toggle", "pic", ("_bars",)),
    Fn("模糊背景", "直的照片放橫的影片，兩旁空空黑黑的", "blur_fill_toggle", "pic"),
    Fn("直式並排", "直的照片兩張放一起", "portrait_pair_toggle", "pic", ("_pair",)),
    Fn("對準人臉", "頭或臉被切到", "face_crop_toggle", "pic", ("_facecrop",)),
    Fn("人臉馬賽克", "遮住臉、不要被認出來", "face_mosaic_toggle", "pic", ("face_mosaic",), sel=True),
    Fn("防手震", "影片晃來晃去", "ai_stabilize", "video", sel=True),
    # ---------------- 動起來
    Fn("照片動起來", "照片死板不動，每張加慢慢的運鏡", "auto_motion_toggle", "photo", ("keyframes",), sel=True),
    Fn("AI 3D 照片", "照片變立體", _photo3d, "photo", ("photo3d",)),
    Fn("推近人臉", "慢慢靠近臉", "face_push_toggle", "photo", ("_facepush",)),
    Fn("AI 配轉場", "換照片太硬，每個接點配轉場", "smart_transitions", need="pics"),
    Fn("拿掉轉場", "不要轉場", "transition_clear", "pic", sel=True),
    Fn("精彩處慢動作", "影片最精彩那一下放慢", "slowmo_peak_toggle", "video", ("_ramp",)),
    Fn("變速", "快轉或慢動作（n 倍數，快兩倍 2，慢一半 0.5）", _speed, "video", takes="n"),
    # ---------------- 挑選、順序、長短
    Fn("挑連拍", "連拍好幾張差不多的，選起來只留最好的", "burst_best", need="pics"),
    Fn("找拍糊的", "把糊掉的照片找出來", "select_blurry", need="pics"),
    Fn("找重複的", "把一樣的照片找出來", "select_duplicates", need="pics"),
    Fn("分散相似照", "很像的照片連在一起", "spread_similar", need="pics"),
    Fn("照拍攝時間排", "順序亂了，依拍照時間排", "sort_by_time", "pic", sel=True),
    Fn("順序倒過來", "整個反過來排", "reverse_order", "pic", sel=True),
    Fn("移到最前面", "哪一張放到最前面（who）", _to("first"), "pic", need="one"),
    Fn("移到最後面", "哪一張放到最後面（who）", _to("last"), "pic", need="one"),
    Fn("移到第幾個", "哪一張放到第 n 個位置（who, n）", _to("n"), "pic", need="one", takes="n"),
    Fn("兩張對調", "兩張交換位置（who 兩張）", _swap, "pic", need="two"),
    Fn("拿掉這張", "不要哪一張，後面接上（who）", _delete, "pic", need="one", cuts=True),
    Fn("改成幾秒", "每張或某張放 n 秒", _dur, "pic", takes="n"),
    Fn("放久一點", "照片閃太快、來不及看", _dur_by(1.4), "pic"),
    Fn("縮短一點", "太長、太悶、拖太久", _dur_by(0.65), "pic"),
    Fn("智慧長度", "人多、細節多的看久一點", "smart_durations", "photo", ("_smartdur",)),
    Fn("剪出精華", "長影片只留最好看的幾秒", "highlight_trim_toggle", "video", ("_hl",)),
    Fn("無聊段落快轉", "影片裡沒動靜的地方加速", "dull_speed_toggle", "video", ("_dull",)),
    Fn("去晃動模糊", "剪掉影片裡晃動、糊掉的地方", "ai_cut_bad", "video"),
    Fn("剪掉沒聲音", "影片裡沒人說話的空檔剪掉", "ai_silence", "video", sel=True),
    # ---------------- 音樂和聲音
    Fn("產生配樂", "還沒有音樂，電腦做一首（t 可以寫風格：輕快、感人、電影、爵士…）", _music, need="pics", takes="t"),
    Fn("歌長配影片", "歌和影片不一樣長", "music_remix_toggle", ("none"), ("_remix",), need="music"),
    Fn("跟音樂快慢", "照片換的速度跟著歌，副歌快、前奏慢", "rhythm_durations", "none", ("_rhythm",), need="music"),
    Fn("剪接點對拍", "換照片的時候沒有在拍子上", "snap_cuts_to_beats", need="music"),
    Fn("卡點閃光", "副歌拍子加閃光", "flash_beats_toggle", auto="卡點閃光", need="music"),
    Fn("音樂小聲一點", "音樂太大聲", _step("volume", -0.25, 0, 3, "小聲了"), "music", need="music"),
    Fn("音樂大聲一點", "音樂太小聲", _step("volume", 0.25, 0, 3, "大聲了"), "music", need="music"),
    Fn("說話清楚", "有人說話時音樂自動變小", _duck, need="music"),
    Fn("音量統一", "有的大聲有的小聲", "loudness_match", "sound", sel=True),
    Fn("去除雜音", "風聲、車聲、背景很吵", _denoise, "sound", ("denoise_ai",)),
    Fn("關掉影片聲音", "影片原本的聲音不要", _mute, "video"),
    Fn("聲音淡入淡出", "音樂突然開始、突然斷掉", "audio_fade_toggle", "music", need="music", sel=True),
    Fn("開頭淡入、結尾淡出", "整支影片慢慢開始、慢慢結束", "bookend_fade", need="pics"),
    # ---------------- 字
    Fn("加標題", "片頭或某一張上面加字（t 字，who 哪一張，n 秒）", _title, takes="t"),
    Fn("片尾加字", "最後加字（t，例如謝謝觀看）", _end_text, takes="t", need="pics"),
    Fn("字大一點", "字太小看不清楚", _size(1.25, "變大了"), "text"),
    Fn("字小一點", "字太大", _size(0.8, "變小了"), "text"),
    Fn("語音轉字幕", "影片有人說話，聽了打成字幕", "ai_subtitles", need="voice"),
    Fn("歌詞對時間", "歌詞的字跟唱的對不上", "ai_lyrics", need="music"),
    Fn("改字幕錯字", "字幕有錯字、同音字", "ai_fix_subs", need="sub"),
    Fn("字幕翻英文", "字幕加英文翻譯", "ai_translate_subs", need="sub"),
    Fn("日期地點", "照片上寫哪一天、哪裡拍的", "date_place_toggle", auto="日期地點", need="pics"),
    Fn("旅行片頭章節", "自動加旅行片頭、第幾天、片尾", "travel_titles_toggle", auto="旅行字卡", need="pics"),
    Fn("直式字躲開按鈕", "抖音的按鈕擋到字", "safe_zone_toggle", "text", ("_safe",)),
    # ---------------- 整支
    Fn("排上時間軸", "素材還沒放進影片", _place_all),
    Fn("改成直式", "給抖音、手機看", _ratio("9:16")),
    Fn("改成橫式", "給 YouTube、電視看", _ratio("16:9")),
    Fn("改成方形", "正方形", _ratio("1:1")),
    Fn("影片精靈", "整支交給電腦自動做", "wizard_open", go=True),
    Fn("套範本", "想要現成的漂亮範本", _page("範本"), go=True),
    Fn("AI 健檢", "覺得怪怪的說不出來、想知道哪裡可以改", "ai_checkup", need="pics"),
    Fn("字幕表", "自己改字幕", "open_subs", go=True),
    Fn("做封面圖", "YouTube 封面", "make_cover", need="pics", go=True),
    Fn("匯出", "做好了，要存成影片檔、傳給人看", _right("export"), need="pics", go=True),
    Fn("回到上一步", "剛才那個不要、改回來", "undo"),
]
FN = {f.name: f for f in FNS}

LOOK = "AI 健檢"                 # 「幫我看看」「哪裡怪」這一類沒有說哪裡的話，都走這裡

# 做好以後順便問一句（那一步常常接著要做的）
NEXT = {"產生配樂": ("跟音樂快慢", "AI 配轉場"), "排上時間軸": ("一鍵 AI 修圖", "產生配樂"), "照拍攝時間排": ("AI 配轉場",),
        "語音轉字幕": ("改字幕錯字",), "AI 配轉場": ("開頭淡入、結尾淡出",), "一鍵 AI 修圖": ("照片動起來",), "改成直式": ("對準人臉", "直式字躲開按鈕")}


# ================================================================ 小工具
def _n(s):
    return re.sub(r"[\s、，,。！!？?「」『』（）()…~\-]+", "", s or "").lower()


def pick_name(t, names) -> str:
    """「爵士」→「爵士咖啡」。"""
    q = _n(re.sub(r"風格|濾鏡|感覺|音樂|一點|的", "", t or ""))
    if not q:
        return ""
    best = max(names, key=lambda x: (_n(x) == q, q in _n(x) or _n(x) in q, len(set(q) & set(_n(x))), -len(x)))
    return best if _n(best) == q or q in _n(best) or _n(best) in q or len(set(q) & set(_n(best))) >= 2 else ""


def pool(app, fn: Fn) -> list:
    f = Facts(app)
    lock = lambda c: getattr(app.p.track(c.track), "locked", False) if app.p.track(c.track) else False
    cs = {"pic": f.pics, "photo": f.photos, "video": f.videos, "music": f.music, "text": f.titles + f.subs,
          "sound": [c for c in f.videos if not c.mute] + f.voice}.get(fn.on, [])
    return [c for c in sorted(cs, key=lambda c: c.start) if not lock(c)]


def is_done(c, fn: Fn) -> bool:
    return any(getattr(c, m, None) not in (None, (), [], False, "", "無") for m in fn.mark)


def targets(app, call: Call) -> list:
    """真的要動的片段：指定的 → 沒指定就全部；做過的跳過（再按一次會變成拿掉）。"""
    cs = pool(app, call.fn)
    if call.who:
        cs = [c for c in cs if c.id in call.who]
    return [c for c in cs if not is_done(c, call.fn)] if call.fn.mark else cs


def blocked(app, call: Call) -> str:
    """現在不能做的原因（白話）；空字串 = 可以做。"""
    fn, f = call.fn, Facts(app)
    if fn.name == "回到上一步":
        return "" if app.hist.undo_stack else "已經沒有上一步了"
    if fn.name == "排上時間軸":
        return "" if app.p.media else "還沒有匯入照片或影片，先按左邊「媒體」的「匯入素材」"
    if fn.go and fn.name not in ("匯出", "做封面圖"):
        return ""
    if fn.name in ("改成直式", "改成橫式", "改成方形"):
        r = {"改成直式": "9:16", "改成橫式": "16:9", "改成方形": "1:1"}[fn.name]
        return "已經是這個比例了" if app.p.ratio == r else ""
    if not app.p.clips:
        return "時間軸上還沒有照片或影片"
    if fn.need == "music" and not f.music:
        return "還沒有音樂"
    if fn.need == "sub" and not f.subs:
        return "還沒有字幕（要五句以上才算一份字幕）"
    if fn.need == "voice" and not (f.voice or [c for c in f.videos if not c.mute]):
        return "找不到有聲音的影片或旁白"
    if fn.need == "one" and not call.who:
        return "要說是哪一張，例如「第 3 張」，或先在時間軸點它"
    if fn.need == "two" and len(call.who) != 2:
        return "要說是哪兩張，例如「第 2 張和第 5 張」"
    if fn.need == "pics" and not f.main:
        return "時間軸上還沒有照片或影片"
    if fn.auto and any(c.auto == fn.auto for c in app.p.clips):
        return "已經做過了"
    if fn.on != "none":
        what = {"pic": "照片或影片", "photo": "照片", "video": "影片", "music": "音樂", "text": "字", "sound": "有聲音的影片"}[fn.on]
        cs = pool(app, fn)
        if not cs:
            return f"找不到{what}"
        if not targets(app, call):
            return "已經做過了" if fn.mark else f"指定的那一段不是{what}"
    if fn.name == "拿掉這張" and len(targets(app, call)) >= len(f.main) and len(f.main) > 1:
        return "這樣會把全部都拿掉"
    if "_remix" in fn.mark and any(getattr(c, "_remix", None) for c in app.p.clips) or "_rhythm" in fn.mark and any(getattr(c, "_rhythm", None) for c in app.p.clips):
        return "已經做過了"
    return ""


def describe(app, call: Call) -> tuple:
    """(要做什麼, 會動到誰) —— 照實說，不是 AI 寫的。"""
    fn = call.fn
    name = fn.name
    if fn.name in ("改成幾秒",):
        name = f"改成 {call.n:g} 秒"
    elif fn.name == "變速":
        name = f"變速 {call.n:g} 倍（{'快' if call.n > 1 else '慢'}）"
    elif fn.name == "移到第幾個":
        name = f"移到第 {int(call.n)} 個"
    elif fn.name in ("加標題", "片尾加字"):
        name = f"{fn.name}「{call.t}」"
    elif call.t and fn.name in ("產生配樂", "套濾鏡"):
        from . import fx, musicgen
        hit = pick_name(call.t, musicgen.NAMES if fn.name == "產生配樂" else [x for x in fx.FILTERS if x != "無"])
        name += f"：{hit}" if hit else ""
    if fn.name == "加標題":
        c = app.p.clip(call.who[0]) if call.who else None
        return name, (f"放在{label(app, c)}上面" if c else "放在最前面") + (f"，{call.n:g} 秒" if call.n else "")
    if fn.on == "none":
        return name, "打開那一頁" if fn.go else ""
    cs, all_ = targets(app, call), pool(app, fn)
    unit = {"photo": "張照片", "video": "段影片", "text": "段字", "music": "段音樂", "sound": "段聲音"}.get(fn.on, "段照片影片")
    if len(cs) == len(all_) and len(cs) > 2:
        return name, f"全部 {len(cs)} {unit}" + ("，只修有需要的" if fn.mark and fn.name.startswith(("AI", "一鍵", "拍歪", "裁掉", "對準")) else "")
    names = "、".join(label(app, c) for c in cs[:3])
    return name, names + (f"…共 {len(cs)} {unit}" if len(cs) > 3 else "")


def label(app, c) -> str:
    if c is None:
        return ""
    s = [x.id for x in Facts(app).main]
    if c.id in s:
        nm = os.path.splitext(os.path.basename(c.path or c.name or ""))[0]
        return f"第 {s.index(c.id) + 1} 張" + (f"（{nm[:12]}）" if nm else "")
    if c.kind == "text":
        return f"「{c.text.strip().splitlines()[0][:10]}」" if c.text.strip() else "字"
    return os.path.splitext(os.path.basename(c.path or c.name or "聲音"))[0][:14]


def chain(app, calls: list) -> list:
    """缺東西就先補：說要對拍卻還沒有音樂 → 前面加「產生配樂」；素材還沒排上去 → 先排。"""
    out = []
    names = [c.fn.name for c in calls]
    if not app.p.clips and app.p.media and calls and not any(c.fn.go or c.fn.name in ("回到上一步", "排上時間軸") for c in calls):
        out.append(Call(FN["排上時間軸"]))
    if any(c.fn.need == "music" for c in calls) and "產生配樂" not in names and not Facts(app).music \
            and not all(c.fn.name in ("音樂小聲一點", "音樂大聲一點", "歌詞對時間", "說話清楚") for c in calls if c.fn.need == "music"):
        out.append(Call(FN["產生配樂"]))
    return out + calls


# ================================================================ 不用 AI 就聽得懂的
_CN = {c: i for i, c in enumerate("零一二三四五六七八九十")} | {"兩": 2, "半": 0.5}


def num(s) -> float | None:
    m = re.search(r"\d+(?:\.\d+)?", s)
    if m:
        return float(m[0])
    s = s.strip()
    if not s or any(c not in _CN for c in s):
        return None
    if "十" in s:
        a, b = s.split("十", 1)
        return (_CN[a] if a else 1) * 10 + (_CN[b] if b else 0)
    return float(_CN[s]) if len(s) == 1 else None


_NUM = r"(\d+(?:\.\d+)?|[零一二三四五六七八九十兩半]+)"
_Q = re.compile(r"[「『\"“](.+?)[」』\"”]")


_CC = None


def tw(s) -> str:
    """用講的輸入常常變成簡體字：先轉成台灣繁體再聽。"""
    global _CC
    if _CC is None:
        try:
            from opencc import OpenCC
            _CC = OpenCC("s2twp").convert
        except Exception:
            _CC = str
    return _CC(s)


def which(app, q) -> list:
    """話裡說的是哪幾張：第 3 張、第一張和第五張、最後一張、這張（=選到的）、檔名。"""
    s = [c.id for c in Facts(app).main]
    if not s:
        return []
    out = []
    m = re.search(rf"第\s*{_NUM}\s*(?:張|個|段|支)?\s*(?:到|至|~|-)\s*第?\s*{_NUM}\s*(?:張|個|段|支)", q)
    if m and (x := num(m[1])) and (y := num(m[2])):
        return s[int(x) - 1:int(y)]
    for m in re.finditer(rf"第\s*{_NUM}\s*(?:張|段|支)", q):
        k = num(m[1])
        if k and 1 <= k <= len(s):
            out.append(s[int(k) - 1])
    if re.search(r"最後(?:面)?(?:的)?(?:那|這)?一?(?:張|個|段)", q):
        out.append(s[-1])
    if not out and app.sel and re.search(r"這(一|幾|些|兩|三)?(張|段|支)|選到|選的|選起來", q):
        out = [i for i in app.sel if app.p.clip(i)]
    if not out:
        nm = {c.id: os.path.splitext(os.path.basename(c.path or ""))[0] for c in Facts(app).main}
        out = [i for i, x in nm.items() if len(x) >= 2 and re.search(r"[\u4e00-\u9fff]", x) and x in q]
        m = None if out else re.search(r"([\u4e00-\u9fff]{2,8}?)(?:的)?(?:那|這)(?:一)?(?:張|段|支)", re.sub("^(幫我|請|把|在|我覺得)+", "", q))
        if m:                                               # 「火鍋那張」：檔名裡有這兩個字，而且只有一張符合
            g = [m[1][k:k + 2] for k in range(len(m[1]) - 1)]
            hit = [i for i, x in nm.items() if any(y in x for y in g)]
            out = hit if len(hit) == 1 else []
    return list(dict.fromkeys(out))


_NOT = re.compile(r"不要(?:動|改|用|再)|別|為什麼|怎麼會|是什麼|嗎[？?]?$|如何|哪裡")
_AND = re.compile(r"然後|再(?!按)|接著|順便|還有|跟著.*然後|，.*，|、")


_OPEN = re.compile(r"(哪裡|哪些|什麼).{0,4}(可以|要|需要|能).{0,4}(改|更好|加強|調整|注意)|還(有|要|能|可以).{0,3}(什麼|哪裡|哪些).{0,6}(改|做|加強|更好)?|接下來(要|該|可以)?(做什麼|怎麼做|怎麼辦|呢)"
                   r"|幫我(看看|看一下|檢查)(?!.*(字幕|錯字))|(整支|整個|讓它|影片)?.{0,3}(弄|變|改|做)?.{0,2}(更好看|好看一點|完整一點|好一點)|給.{0,3}(意見|建議)")


def is_open(app, q) -> bool:
    """「幫我看看」「弄好看一點」：沒有說哪裡、也沒有說要什麼 → 先看完整支影片再說。"""
    q = tw(q)
    return len(_n(q)) <= 24 and bool(_OPEN.search(q)) and not which(app, q) and not _Q.search(q) \
        and not re.search(r"這張|那張|這段|那段|第|字|標題|音樂|歌|聲音|臉|顏色|暗|亮|黃|糊|歪|轉場|順序|溫馨|熱鬧|感覺|不要|不用|為什麼|怎麼(做|用|弄)的", q)


def quick(app, q) -> list | None:
    """很清楚的話馬上聽懂；沒把握回 None（交給 AI）。"""
    q = tw(q.strip())
    if is_open(app, q):
        return [Call(FN[LOOK])]
    t = _Q.search(q)
    who = which(app, q)
    bare = _Q.sub("", q)
    one = lambda name, **k: [Call(FN[name], **k)]
    if t and len(t[1]) <= 60 and re.search(r"加|寫|放|標題|片名|字|片頭|片尾|結尾|最後", bare):
        m = re.search(rf"{_NUM}\s*秒", bare)
        n = num(m[1]) if m else None
        if re.search(r"片尾|結尾|最後面|最後加|最後寫|結束", bare) and not who:
            return one("片尾加字", t=t[1], n=n)
        return one("加標題", t=t[1], n=n, who=who[:1])
    if t:
        return None
    if _AND.search(bare) and len(bare) > 9:
        return None                                         # 好幾件事一起說：交給 AI
    if who and not _NOT.search(bare):
        if len(who) == 2 and re.search(r"對調|交換|互換|換過來", bare):
            return one("兩張對調", who=who)
        if re.search(r"(刪|拿|去|丟)(掉|除)|不要", bare):
            return one("拿掉這張", who=who)
        if re.search(r"最前|第一個|開頭", bare) and re.search(r"放|移|搬|排|到", bare):
            return one("移到最前面", who=[i for i in who][:1] if not re.search("第一張", bare) else who[:1])
        if re.search(r"(放|移|搬|排)\S*(最後|結尾)", bare):
            return one("移到最後面", who=[i for i in who if not (i == who[-1] and len(who) > 1)])
    m = re.search(rf"(?:每張|全部|都|這張|張)?\S{{0,6}}?{_NUM}\s*秒", bare)
    if m and not _NOT.search(bare) and re.search(r"每|都|張|段|改|變|放", bare) and not re.search(r"字|音樂|歌|淡|前面|後面|開頭|結尾", bare) \
            and (v := num(m[1])):
        return one("改成幾秒", n=v, who=who)
    if _NOT.search(bare):
        return None
    if re.fullmatch(r"(.*(改回|復原|還原|上一步).*|(剛剛|剛才)?(那個)?(不好|不要|不喜歡|不好不要|不要那個)了?)", _n(bare)):
        return one("回到上一步")
    if re.search(r"抖音|直式|手機看|shorts|reels", bare, re.I) and re.search(r"改|變|做成|要|換", bare) and not re.search(r"字|擋", bare):
        return one("改成直式")
    if re.search(r"(那|這|第\S{1,3})(一)?(張|段)", bare) and not who:
        return None                                         # 說了是哪一張，但對不出來：不要猜成全部
    f = hear(bare)
    if f is None or f.takes.startswith("n") or f.need in ("one", "two") and not who:
        return None
    t = ""
    if f.takes == "t":
        from . import fx, musicgen
        names = musicgen.NAMES if f.name == "產生配樂" else [x for x in fx.FILTERS if x != "無"] if f.name == "套濾鏡" else []
        t = next((n for n in names if n in bare), "") or next((n for n in names if any(n[k:k + 2] in bare for k in range(len(n) - 1))), "")
        if f.name in ("加標題", "片尾加字") or f.name == "套濾鏡" and not t:
            return None
    return one(f.name, who=who if f.on != "none" else [], t=t)


def hear(q) -> Fn | None:
    """關鍵說法只對上一個功能（或明顯比別的多）才算聽懂。"""
    x = _n(q)
    if len(x) > 26:
        return None
    pts = []
    for f in FNS:
        ws = {_n(w) for w in WORDS.get(f.name, "").split() + [f.name]}
        got = [w for w in ws if len(w) >= 2 and w in x]
        got = [w for w in got if not any(w != v and w in v for v in got)]
        pts.append((sum(len(w) for w in got), f))
    pts.sort(key=lambda p: -p[0])
    return pts[0][1] if pts[0][0] >= 2 and pts[1][0] * 2 <= pts[0][0] else None


def guess(app, q, k=3) -> list:
    """沒有 AI 時：最像的幾個，讓人自己挑。"""
    from . import finder
    r = sorted(((finder.score(q, f.name, WORDS.get(f.name, "") + " " + finder.WORDS.get(f.name, ""), f.desc), -i, f)
                for i, f in enumerate(FNS)), reverse=True)
    who = which(app, q)
    return [Call(f, who if f.on != "none" else []) for s, _, f in r[:k] if s >= 18 and not f.takes.startswith("n") and not (f.need in ("one", "two") and not who)]


# 平常會怎麼說 → 功能（一個說法只放在一個功能下；拿不準的不要放，交給 AI）
WORDS = {
    "一鍵 AI 修圖": "修照片 修圖 照片變漂亮 全部修一修 照片不好看", "AI 補光": "黑摸摸 臉太暗 臉黑 臉很黑 太暗 逆光 背光 看不清楚臉 暗暗的 黑黑暗暗",
    "AI 白平衡": "偏黃 黃黃的 偏藍 藍藍的 偏綠 太黃 顏色怪怪", "AI 去霧": "霧霧的 起霧 一層白 白白的一層 灰濛濛 霧濛濛", "AI 降噪": "顆粒 雜點 沙沙的 點點 噪點",
    "AI 清晰": "有點糊 糊糊的 不夠清楚", "AI 鮮豔": "顏色太淡 顏色淡淡 不鮮豔 鮮豔一點", "亮一點": "再亮一點 亮一點 調亮", "暗一點": "太亮 刺眼 暗一點 調暗",
    "自然美顏": "皺紋 皮膚 美顏 磨皮 年輕一點", "AI 智慧濾鏡": "智慧濾鏡 自動濾鏡", "套濾鏡": "黑白 復古 電影感 日系 底片", "拿掉濾鏡": "不要濾鏡 濾鏡拿掉 不要這個濾鏡 濾鏡不要",
    "色調統一": "顏色都不一樣 顏色差很多 色調不一樣", "拍歪轉正": "歪歪的 歪掉 拍歪 斜斜的 斜掉", "裁掉黑邊": "上下黑邊 裁黑邊 裁掉黑邊", "模糊背景": "旁邊模糊 兩旁空空 旁邊兩條黑 兩邊黑黑",
    "直式並排": "並排 兩張一起放", "對準人臉": "頭被切 切到頭 臉被切 頭切到 頭不見", "人臉馬賽克": "馬賽克 遮住臉 遮臉 認出來 不要看到臉", "防手震": "手震 晃來晃去 搖來搖去 一直抖",
    "照片動起來": "不會動 死死的 死板 動起來 動一動", "AI 3D 照片": "立體 3d", "推近人臉": "靠近臉 推近臉", "AI 配轉場": "配轉場 加轉場 轉場效果 換照片太硬 太硬了", "拿掉轉場": "不要轉場 轉場拿掉 轉場太花 轉場太多",
    "精彩處慢動作": "慢慢的看 慢動作 放慢", "挑連拍": "連拍 同一個畫面拍了", "找拍糊的": "拍糊的找 找拍糊 失焦的", "找重複的": "重複的照片 一樣的照片", "分散相似照": "很像的照片",
    "照拍攝時間排": "照時間排 依時間排 時間排好 順序亂 順序不對", "順序倒過來": "倒過來 反過來排 倒著排", "放久一點": "來不及看 太快了 閃太快 放久一點 停久一點 換太快", "縮短一點": "太長了 太悶 拖太久 縮短一點 好悶",
    "剪出精華": "只留精彩 只留最好看 剪精華", "無聊段落快轉": "無聊的地方 沒動靜", "剪掉沒聲音": "沒人講話 沒人說話 沒聲音的地方", "去晃動模糊": "晃動的地方剪掉",
    "產生配樂": "沒有音樂 配樂 加音樂 要音樂 配個音樂 爵士樂 來點音樂", "歌長配影片": "歌太長 歌太短 音樂太長 音樂太短 歌都唱完 音樂還在放", "跟音樂快慢": "跟著音樂快慢 跟著歌換",
    "剪接點對拍": "對拍 拍子上 沒有在拍", "卡點閃光": "閃一下 閃光", "音樂小聲一點": "音樂太大聲 歌太大聲 音樂小聲 音樂太吵 音樂變小聲 歌小聲", "音樂大聲一點": "音樂太小聲 歌太小聲 音樂大聲一點",
    "說話清楚": "被音樂蓋 說話聽不清 講話聽不清", "音量統一": "忽大忽小 一樣大聲 有的大聲", "去除雜音": "風聲 雜音 車聲 背景很吵", "關掉影片聲音": "影片不要聲音 影片的聲音關 影片聲音關 原來的聲音關 原本的聲音關",
    "聲音淡入淡出": "一下子就斷 突然斷掉 音樂慢慢變小", "開頭淡入、結尾淡出": "結尾淡出 開頭淡入 慢慢變黑", "字大一點": "字太小 字看不到 字大一點 字放大", "字小一點": "字太大 字小一點",
    "語音轉字幕": "上字幕 打字幕 要字幕 說的話變成字 下面有字", "歌詞對時間": "歌詞對不 歌詞跟唱的", "改字幕錯字": "錯字 同音字", "字幕翻英文": "英文字幕 翻英文 翻成英文 加個英文 加英文",
    "日期地點": "哪一天拍 哪裡拍 哪天在哪", "旅行片頭章節": "第幾天的字 旅行片頭", "直式字躲開按鈕": "按鈕蓋到 按鈕擋 字被擋", "排上時間軸": "排上去 放上去 排進去",
    "改成直式": "改成直式 變直式 改直的 手機看的那種", "改成橫式": "改成橫式 改橫的", "改成方形": "正方形 方形的", "影片精靈": "全部幫我做 你幫我做就好 自動幫我做", "套範本": "範本 模板",
    "AI 健檢": "哪裡怪 哪裡可以更好 哪裡要改 有沒有問題", "做封面圖": "封面", "匯出": "存成影片 傳給 匯出 輸出影片 做好了要", "回到上一步": "改回來 復原 上一步"}


# ================================================================ 問本機 AI
SYSTEM = ("你是影片剪輯軟體「影音工坊」裡的助手。使用者用平常的話說想做什麼，你先看懂整支影片，再挑要用的功能。\n"
          "先分清楚他是哪一種（ask）：\n"
          "指定＝他說了要做什麼、或說了哪裡不好；請你看＝他沒說哪裡，要你看看、弄好一點、問接下來做什麼；問問題＝他想知道一件事；聊天＝道謝、稱讚、說好了不用改。\n"
          "規則：\n"
          "1. 只用清單裡的功能，照要做的順序，只做他這句話說的，通常一個就夠；他沒提到的不要順手加。他一次說好幾件事才填好幾個，最多四個。\n"
          "2. 請你看：do 給空的，程式會把整支影片量過再告訴他；no 照「現況」說一句。不要為了有事做而做。\n"
          "3. 問問題、聊天：do 給空的，no 用影片資料裡的事實回答一句。資料裡沒有就說不知道。\n"
          "4. 他說過不要的，除非他自己又說要，不要再提。\n"
          "5. who＝對哪幾張做，填影片清單的編號；說「太暗的那張、有人說話的那段、海邊那幾張」就從清單找出是哪幾張。說「全部」或沒說是哪一張就不要填。說「這張、這段」就填標了「選到」的。\n"
          "6. n＝數字，t＝要寫的字或風格，用得到才填。\n"
          "7. goal＝他這句話說了這支影片要做給誰、做什麼用、想要什麼感覺，才照他的話填；沒說不要填。\n"
          "8. 清單做不到的、跟剪影片無關的、要動到電腦檔案的（刪檔案、上傳、寄信），do 給空的，no 用一句話老實說做不到。\n功能：\n"
          + "\n".join(f"{f.name}：{f.desc}" for f in FNS)
          + "\n\n例子：\n阿公的臉黑黑的 → {\"ask\":\"指定\",\"do\":[{\"f\":\"AI 補光\"}]}\n每張停四秒就好 → {\"ask\":\"指定\",\"do\":[{\"f\":\"改成幾秒\",\"n\":4}]}\n"
            "第二張不好看拿掉 → {\"ask\":\"指定\",\"do\":[{\"f\":\"拿掉這張\",\"who\":[2]}]}\n"
            "片頭寫花蓮之旅，再配個音樂 → {\"ask\":\"指定\",\"do\":[{\"f\":\"加標題\",\"t\":\"花蓮之旅\"},{\"f\":\"產生配樂\"}]}\n"
            "（現況：沒有毛病）你看還要改什麼 → {\"ask\":\"請你看\",\"do\":[],\"no\":\"整支看過了，現在這樣很好，可以匯出了\"}\n"
            "這是要放給同學會看的 → {\"ask\":\"聊天\",\"do\":[],\"no\":\"好，我記住了\",\"goal\":\"放給同學會看\"}\n"
            "幫我訂高鐵票 → {\"ask\":\"指定\",\"do\":[],\"no\":\"訂票我做不到，我只會剪影片\"}")
SCHEMA = {"type": "object", "properties": {
    "ask": {"type": "string", "enum": ["指定", "請你看", "問問題", "聊天"]},
    "do": {"type": "array", "maxItems": 4, "items": {"type": "object", "properties": {
        "f": {"type": "string", "enum": [f.name for f in FNS]}, "who": {"type": "array", "maxItems": 12, "items": {"type": "integer"}},
        "n": {"type": "number"}, "t": {"type": "string", "maxLength": 60}}, "required": ["f"], "additionalProperties": False}},
    "no": {"type": "string", "maxLength": 60}, "goal": {"type": "string", "maxLength": 30}}, "required": ["ask", "do"], "additionalProperties": False}


def scene_text(app) -> str:
    """給 AI 看的影片現況（很短；不含完整路徑，也沒有照片本身）。"""
    f, p = Facts(app), app.p
    rows = []
    for i, c in enumerate(f.main[:40], 1):
        nm = os.path.splitext(os.path.basename(c.path or c.scene or c.name or c.text or ""))[0][:16]
        rows.append(f"{i} {nm} {'影片' if c.kind == 'video' else '照片' if c.kind == 'photo' else '字卡'}{c.dur:.0f}秒" + ("（選到）" if c.id in app.sel else ""))
    if len(f.main) > 40:
        rows.append(f"…共 {len(f.main)} 段")
    head = f"{p.ratio}，{p.duration():.0f} 秒，音樂{'有' if f.music else '沒有'}，字幕 {len(f.subs)} 句，標題 {len(f.titles)} 個，轉場 {len(f.trans)} 個"
    return "影片：" + head + ("\n" + "\n".join(rows) if rows else "，時間軸是空的" + (f"（左邊有 {len(p.media)} 個素材還沒放）" if p.media else ""))


def user_text(app, q, before="", view=None) -> str:
    """整支影片看過了就給完整的（影片放前面：同一支影片問第二句時，AI 不用重讀，比較快）。"""
    if view is not None:
        from .understand import text
        return text(app, view) + f"\n使用者說：{tw(q)}"
    return scene_text(app) + (f"\n剛才做了：{before}" if before else "") + f"\n使用者說：{tw(q)}"


def said(q, fn, n, t) -> bool:
    """AI 填的數字和字，話裡真的有嗎（多加的不算）。"""
    q = tw(q)
    if fn.name == "改成幾秒":                                # 「第一張」的一不是秒數
        return bool(re.search(rf"{_NUM}\s*秒|(每張|都|各|改成|改)\D{{0,3}}{_NUM}", q))
    if fn.takes == "n":
        return bool(re.search(rf"{_NUM}\s*(秒|倍|個|張|位)|第\s*{_NUM}|一半|加倍", q))
    if fn.name in ("加標題", "片尾加字"):
        a = [c for c in _n(t)]
        return bool(re.search(r"寫|加|打|字|標題|放|片頭|片尾|結尾|名", q)) and sum(c in _n(q) for c in a) >= len(a) * 0.6
    return True


def parse(app, out, q="") -> tuple:
    """AI 的回覆 → (要做的, 做不到的說明)。不合理的、話裡沒說的丟掉。"""
    import json
    try:
        j = json.loads(out)
    except ValueError:
        return [], ""
    s, calls = [c.id for c in Facts(app).main], []
    for d in j.get("do", [])[:4]:
        fn = FN.get(d.get("f"))
        if fn is None or any(c.fn is fn and not fn.need == "one" for c in calls):
            continue
        who = [s[k - 1] for k in d.get("who") or [] if 1 <= k <= len(s)]
        if len(who) == len(s) and fn.need != "one" or fn.on in ("none", "music", "text") and fn.name != "加標題":
            who = []
        n, t = d.get("n"), (d.get("t") or "").strip()
        if q and not said(q, fn, n, t):
            old = [c.dur for c in Facts(app).main if c.id in who]
            if fn.name != "改成幾秒" or n is None or not old or n == max(old):
                continue
            fn, n = FN["放久一點" if n > max(old) else "縮短一點"], None      # 他沒說幾秒，AI 自己編了一個：只取長一點、短一點的意思
        if fn.name == "變速" and n is not None and not 0.1 <= n <= 8:
            continue
        if not who and (fn.on in ("pic", "photo", "video") or fn.name == "加標題") and len(j["do"]) == 1:
            who = which(app, tw(q)) if q else []             # 話裡明明說了哪一張，AI 忘了填
        if not fn.takes or fn.takes == "n":
            t = ""
        if fn.takes != "n" and fn.name not in ("加標題", "片尾加字"):
            n = None
        if fn.takes == "n" and n is None or fn.takes == "t" and fn.name in ("加標題", "片尾加字") and not t:
            continue
        calls.append(Call(fn, who, float(n) if n is not None else None, t))
    return calls, "" if calls else (j.get("no") or "").strip()


_ASKS = re.compile(r"嗎|幾(張|秒|段|支|個|首|句|分)|多(少|長|久)|是不是|會不會|有沒有|[誰？?]")
_TOPIC = {"聲音": r"聲音|音樂|歌|配樂|大聲|小聲|吵|雜音|說話清楚|音量|對拍",
          "畫面": r"暗|亮|黑|糊|歪|斜|顏色|黃|藍|臉|照片修|修圖|補光|白平衡|去霧|降噪|清晰|鮮豔|濾鏡|美顏|黑邊|轉正|清楚|修",
          "換場": r"轉場|換照片|換畫面|換場", "標題": r"標題|寫|片名|片頭|片尾|加字|字(大|小)|字太", "字幕": r"字幕|打在|打成字|錯字|聽不懂|看不懂|字(大|小)|字太"}


def topics(s) -> set:
    return {k for k, r in _TOPIC.items() if re.search(r, s)}


def only_asked(q, calls) -> list:
    """他說的是一件清楚的事，AI 又順手多加別的 → 多加的拿掉（畫蛇添足）。整句都對不上就不動，交給他自己看。"""
    q = tw(q)
    want = topics(q)
    hit = [c for c in calls if topics(c.fn.name) & want]
    if len(calls) > 1 and not (_AND.search(q) or re.search(r"[，,、；]|又|另外|(跟|和).*都(要|加|弄|來)", q)):
        return (hit or calls)[:1]                            # 一句話只說一件事，就只做最貼切的那一件
    return hit if want and hit and len(hit) < len(calls) and not _AND.search(tw(q)) else calls


_FOR = (r"(?:要|是|想)?(?:要)?((?:放給|送給|做給|給)[^，。,.\s]{1,12}?)(?:看|用|的|$)", r"(?:這|影片|支)[^，。,.]{0,3}?是([^，。,.\s]{2,12}?)要(?:放|用|播|看)的")


def purpose(q) -> str:
    """「這是要給阿嬤八十歲生日看的」「這支是公司尾牙要放的」→ 這支影片要做給誰、做什麼用（AI 忘了記的時候用）。"""
    q = tw(q)
    if not re.search(r"^(這|要|我要|影片|整支)", q) or re.search(r"傳|寄|嗎|？", q):
        return ""
    return next((m[1] for r in _FOR if (m := re.search(r, q))), "")


def _fill_who(app, q, calls, view=None) -> list:
    """話裡明明說了哪一張，AI 忘了填（只有一件事的時候才補，免得補錯）。"""
    if len(calls) == 1 and not calls[0].who and (calls[0].fn.on in ("pic", "photo", "video") or calls[0].fn.name == "加標題"):
        who = which(app, tw(q))
        if not who and view is not None and re.search(r"(說話|講話|訪問)的?(那|這)一?(段|支|個)", tw(q)):
            who = [i for i, r in view.rows.items() if r.get("talk", 0) > 0.1]
        return [Call(calls[0].fn, who, calls[0].n, calls[0].t)]
    return calls


def reply(app, out, q="", view=None) -> tuple:
    """AI 的回覆，用整支影片的事實再核對一次：(要做的, 要說的話, 是不是請我們看看)。順便記住想做成什麼。"""
    import json
    calls, no = parse(app, out, q)
    try:
        j = json.loads(out)
    except ValueError:
        return calls, no, False
    ask, goal = j.get("ask", ""), (j.get("goal") or "").strip()
    g = set(_n(goal))
    if not goal:
        goal = purpose(q)
        g = set(_n(goal))
    if goal and len(g & set(_n(tw(q)))) >= len(g) * 0.6:       # 他真的有說的才記
        app.mind.goal = tw(goal)
    say = (j.get("no") or "").strip()
    page = [f for f in FNS if f.go and f"「{f.name}」" in say]
    if ask in ("聊天", "問問題") and not calls and len(page) == 1 and re.search(r"怎麼|哪裡|如何", tw(q)):
        return [Call(page[0])], say, False                   # 問「怎麼存」：直接帶他去那一頁
    if ask == "聊天":
        return [], no, False
    if ask == "指定" and calls and all(c.fn.name == LOOK for c in calls) and re.search(r"無法|做不到|沒有這|沒有此|不能", say):
        return [], say, False                                # 做不到就老實說，不要拿別的事來代替
    look = ask == "請你看" or bool(calls) and all(c.fn.name == LOOK for c in calls)
    if look and view is not None:
        from .understand import ideas
        ok = {i.fn: i for i in ideas(app, view)}
        no = no or (j.get("no") or "").strip()
        if not calls and no and _ASKS.search(tw(q)) and not is_open(app, q):
            return [], no, False                             # 他在問一件事：回答就好，不要順便塞工作給他
        calls = [Call(c.fn, list(ok[c.fn.name].who), c.n, c.t) for c in calls if c.fn.name in ok]      # 沒有根據的不要
        calls = only_asked(q, calls)
        want = topics(tw(q))
        if not calls and want and not is_open(app, q):       # 他問的是聲音（或畫面…），就只說那一方面的
            calls = [Call(FN[i.fn], list(i.who)) for i in ok.values() if topics(i.fn) & want]
        return calls, no, True
    if ask == "問問題" and (no or not calls):
        return [], no, False
    return _fill_who(app, q, only_asked(q, calls), view), no, look and not calls


def aim(app, calls, view) -> list:
    """沒說哪一張的修圖：直接指到真的有問題的那幾張（不用「全部，只修有需要的」這種說法）。"""
    if view is None:
        return calls
    from .understand import ideas
    ok = {i.fn: i.who for i in ideas(app, view)}
    return [Call(c.fn, list(ok[c.fn.name]), c.n, c.t) if not c.who and c.fn.on == "pic" and c.fn.mark and not c.fn.takes and ok.get(c.fn.name) else c for c in calls]


# ================================================================ 做
class Runner:
    """一件一件做（有的在背景算），合成一次復原；做完核對照片影片有沒有少。"""

    def __init__(self, app):
        self.app = app
        self.running = False

    def run(self, calls, done, step=lambda i: None):
        """done(做好的名字, 沒做的 [(名字, 原因)], 是否自動還原)"""
        a = self.app
        if self.running or not calls:
            return
        if calls[0].fn.name == "回到上一步":                  # 復原本身不能再包一層復原
            ok = bool(a.hist.undo_stack)
            if ok:
                a.undo()
            return done(["回到上一步"] if ok else [], [] if ok else [("回到上一步", "已經沒有上一步了")], False)
        self.running = True
        a.checkpoint()
        base = a.hist.undo_stack[-1]
        keep = {c.id for c in a.p.clips if c.kind in ("photo", "video", "audio")}
        st = {"i": 0, "fail": "", "cur": None, "wait": 0}
        good, bad = [], []

        def fin(ok, msg):
            if not ok:
                st["fail"] = msg or "沒有做完"
        a.jobs.finished.connect(fin)

        def close():
            a.jobs.finished.disconnect(fin)
            self.running = False
            us = a.hist.undo_stack
            if base in us:
                del us[us.index(base) + 1:]
            lost = keep - {c.id for c in a.p.clips}
            if lost and not any(c.fn.cuts or c.fn.name in ("去晃動模糊", "剪掉沒聲音", "語音轉字幕", "回到上一步") for c in calls):
                a.undo()
                a.say("做完核對時發現有片段不見了，已經自動還原", "warn")
                return done([], [("全部", "做完核對時發現有片段不見了，已經自動還原")], True)
            done(good, bad, False)

        def go():
            if a.jobs.busy():
                return QTimer.singleShot(100, go)
            c = st["cur"]
            if c is not None:
                why = st["fail"] or (a.status.text() if a.guide.last_kind in ("warn", "error") and st["same"] == a.p.to_json() else "")
                (bad.append((c.fn.name, why)) if why else good.append(c.fn.name))
                st["cur"], st["fail"] = None, ""
            if st["i"] >= len(calls):
                return close()
            c = calls[st["i"]]
            if c.fn.name == "剪接點對拍" and Facts(a).music and st["wait"] < 300 and len(a.timeline.beat_marks()) < 4:
                st["wait"] += 1                              # 剛放上去的音樂，拍子還在背景分析：等一下
                return QTimer.singleShot(100, go)
            step(st["i"])
            st["i"] += 1
            why = blocked(a, c)
            if why:
                bad.append((c.fn.name, why))
                return QTimer.singleShot(0, go)
            st["cur"], st["same"] = c, a.p.to_json()
            a.guide.last_kind = ""
            try:
                self.one(c)
            except Exception as ex:
                st["fail"] = str(ex) or type(ex).__name__
            QTimer.singleShot(60, go)
        go()

    def one(self, c: Call):
        a, fn = self.app, c.fn
        if fn.name == "回到上一步" or fn.go or fn.on == "none":
            old, a.sel = list(a.sel), []
            try:
                return getattr(a, fn.run)() if isinstance(fn.run, str) else fn.run(a, [a.p.clip(i) for i in c.who if a.p.clip(i)], c.n, c.t)
            finally:
                if not a.sel and not fn.go:
                    a.sel = [i for i in old if a.p.clip(i)]
                    a.refresh_props()
        cs = targets(a, c)
        old = list(a.sel)
        every = len(cs) == len(pool(a, fn))
        mine = [x.id for x in cs] if fn.sel or not every else []
        a.sel = list(mine)
        try:
            getattr(a, fn.run)() if isinstance(fn.run, str) else fn.run(a, cs, c.n, c.t)
        finally:
            if a.sel == mine:                               # 功能沒有自己選東西 → 選取回到原本的
                a.sel = [i for i in old if a.p.clip(i)]
            if a.right_mode == "props":
                a.refresh_props()
            a.timeline.viewport().update()
