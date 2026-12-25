"""歌詞 MV 一鍵完成（v5.7）：歌 + 歌詞 + 照片 → 像「見如來」那樣的 MV。

- 歌詞逐字對時間（lyricsync），字幕唱到哪個字就填金色（卡拉OK填色）；重複出現的句子（副歌）用大一號的金字。
- 照片依歌詞段落換：每段從某一句開始，長度差不多；照片太多就挑分數高的。
- 直的照片放進橫的畫面：依人臉裁切（臉留在畫面裡）；色調往中間值統一。
- 每張照片 AI 3D 動態（有人臉推近，風景左右/環繞輪流），柔光轉場，依畫面亮暗配光效，整支飄淡淡的光點。
- 片頭片名、片尾，金色斜體作者。
全部用影音工坊本身的功能（存成一般專案，每一段都還能改）。
"""
import os

from .model import Clip, Project

SOFT_TRANS = ["光暈過渡", "煙霧溶解", "漏光過渡", "亮度溶解", "疊影溶解", "散景光斑", "模糊過渡"]
SEG_MIN, SEG_GOAL = 6.0, 10.0          # 每張照片最少幾秒、照片很多時大約幾秒換一張


# v5.9：歌詞 MV 的風格。lyric / chorus / title 字的樣式，hl 唱到的顏色，light (亮的照片, 暗的照片兩種) 光效, link 換照片時的光, air 整支淡淡飄的
def _S(lyric, chorus, title, hl, trans, light, link, air, filt=("無", 0.0), frame="", title_in="逐字模糊聚焦", words=""):
    return dict(lyric=lyric, chorus=chorus, title=title, hl=hl, trans=trans, light=light, link=link, air=air, filter=filt,
                frame=frame, title_in=title_in, words=words.split())


STYLE_AUTO = "自動（看歌詞）"
MV_STYLES = {
    "禪意金光": _S("禪意淡墨", "金字宋體", "金字宋體", "#FFD27A", SOFT_TRANS,
               (("太陽光束", 0.4), ("散景光斑暖", 0.28), ("金粉", 0.3)), ("漏光金色", 0.45), ("灰塵粒子", 0.4),
               words="佛 禪 經 菩薩 如來 般若 慈悲 因果 修行 放下 念 菩提 蓮 眾生 空 覺 初心 當下 此刻 觀音 阿彌陀 功德"),
    "清新民謠": _S("經典白字", "薄荷漸層", "薄荷漸層", "#8CF0B4", ["疊影溶解", "亮度溶解", "淡入淡出", "模糊過渡", "雲朵穿越"],
               (("太陽光束", 0.35), ("泡泡", 0.3), ("羽毛飄落", 0.35)), ("漏光暖橘", 0.25), ("光圈呼吸", 0.0), ("日系清新", 0.35),
               words="風 山 海 雲 天空 陽光 草 田 旅行 路 走 微笑 自由 花 春 夏 藍天 森林 河 家鄉 故鄉 稻 小鳥"),
    "浪漫花瓣": _S("電影宋體", "夕陽漸層", "粉圓可愛", "#FF9CC2", ["花瓣飄過", "光暈過渡", "疊影溶解", "散景光斑", "愛心展開"],
               (("太陽光束", 0.3), ("散景光斑暖", 0.3), ("愛心上升", 0.3)), ("漏光粉紅", 0.4), ("櫻花瓣", 0.4), ("柔光人像", 0.35),
               words="愛 妳 吻 擁抱 戀 情人 想你 想妳 牽手 婚 心動 溫柔 浪漫 永遠 我們 甜 相遇 陪你 陪妳"),
    "復古底片": _S("電影字幕", "琴鍵金字", "復古報紙", "#FFC766", ["幻燈機換片", "疊影溶解", "漏光過渡", "亮度溶解"],
               (("漏光暖橘", 0.35), ("灰塵粒子", 0.45), ("散景光斑暖", 0.25)), ("漏光暖橘", 0.45), ("老電視", 0.0), ("底片", 0.55),
               words="回憶 從前 小時候 那年 老 舊 歲月 時光 媽媽 爸爸 阿嬤 阿公 童年 照片 當年 青春 江湖 往事 人生 兄弟"),
    "霓虹都市": _S("經典白字", "霓虹粉", "霓虹藍", "#FF6AD5", ["霓虹掃光", "光速線", "RGB分離", "模糊左滑", "閃白"],
               (("漏光冷藍", 0.35), ("散景光斑彩色", 0.35), ("音樂等化器", 0.35)), ("漏光彩虹", 0.4), ("幾何漂浮", 0.22), ("霓虹夜", 0.35),
               title_in="逐字閃現", words="夜 街 霓虹 舞 酒 城市 燈 音樂 節奏 搖 跳 狂 熱 派對 party dance night yeah 舞池 搖滾"),
    "電影黑邊": _S("銀幕字幕", "電影宋體", "黑金奢華", "#FFE7B0", ["亮度溶解", "黑場過渡", "疊影溶解", "煙霧溶解"],
               (("光線掃過", 0.25), ("煙霧", 0.25), ("灰塵粒子", 0.45)), ("鏡頭光暈藍", 0.3), ("灰塵粒子", 0.35), ("電影感", 0.5), frame="電影黑邊",
               words="戰 英雄 命運 遠方 孤單 淚 痛 離開 再見 黑暗 風雨 生死 天地 傳說 夢 等待"),
}


def pick_style(lines) -> str:
    """看歌詞裡的字挑風格：每一種數有幾句提到它的字，最多的；都沒有就用禪意金光（最耐看）。"""
    best, n = "禪意金光", 0
    for name, st in MV_STYLES.items():
        k = sum(1 for l in lines for w in st["words"] if w in l.lower())
        k = k / max(8, len(st["words"])) ** 0.5
        if k > n + 1e-9:
            best, n = name, k
    return best


def _style(c, name):
    from .text import TEXT_STYLES
    for k, v in TEXT_STYLES.get(name, {}).items():
        if hasattr(c, k):
            setattr(c, k, v)
    c.text_style = name


def _wrap(txt, limit):
    """太長斷成兩行（在最中間的標點，沒有標點就從中間）。"""
    if len(txt) <= limit or "\n" in txt:
        return txt
    cuts = [j + 1 for j, ch in enumerate(txt) if ch in "，、？！；：,"]
    m = min(cuts, key=lambda c: abs(c - len(txt) / 2)) if cuts else len(txt) // 2
    return txt[:m] + "\n" + txt[m:]


def plan_segments(starts, total, n_photos):
    """照片在哪幾句換：回傳每張照片的 (開始秒, 結束秒)。換照片的時間對在某一句開始前 1.2 秒。"""
    known = sorted(t for t in starts if t is not None)
    n = max(1, min(n_photos, int(total // SEG_MIN)))
    # 照片不多：每張都用（每張長一點）；照片很多：大約每 10 秒換一張；至少 2 段（歌夠長的話）
    want = n if n_photos <= total / SEG_GOAL else int(round(total / SEG_GOAL))
    want = max(min(n, 2), min(want, n))
    bounds = [0.0]
    for k in range(1, want):
        goal = total * k / want
        cand = [t - 1.2 for t in known if t - 1.2 > bounds[-1] + SEG_MIN]
        t = min(cand, key=lambda x: abs(x - goal)) if cand else goal
        if t > bounds[-1] + SEG_MIN and t < total - SEG_MIN:
            bounds.append(round(t, 3))
    bounds.append(total)
    return list(zip(bounds, bounds[1:]))


def build(photos, song, lines, sync, total, ratio="16:9", title="", author="ArchieKUO", info=None,
          face_box=None, face_crop=None, log=None, style=STYLE_AUTO):
    """photos：照片路徑；sync：lyricsync 每句結果（None = 那句沒對上）；total：歌長；
    info：tpl2.smart_analyze 的結果（人臉、亮度、分數）；face_box/face_crop：app_edit 的人臉裁切工具。回傳新專案。"""
    from .engine import media_dims
    info = info or {}
    look = style if style in MV_STYLES else pick_style(lines)
    S = MV_STYLES[look]
    p = Project.new(ratio)
    p.name = title or os.path.splitext(os.path.basename(song))[0]
    p.made_by = "影音工坊 歌詞 MV"
    V1 = p.main_track().id
    others = [t.id for t in p.tracks if t.kind == "video" and t.id != V1]
    while len(others) < 2:
        others.append(p.add_track("video").id)
        V1 = p.main_track().id
        others = [t.id for t in p.tracks if t.kind == "video" and t.id != V1]
    V2, V3 = others[:2]
    TX = p.subtitle_track().id
    TX2 = p.add_track("text").id
    AU = next(t.id for t in p.tracks if t.kind == "audio")
    W, H = p.size(1080)
    ar_frame = W / H

    starts = [r["t0"] if r else None for r in sync]
    # 照片太多：挑分數高的，但保持原本順序
    segs = plan_segments(starts, total, len(photos))
    # 影片太短撐不住一段（放慢一半也不夠）的就不用
    seg_len = total / max(1, len(segs))
    photos = [m for m in photos if not _is_video(m) or video_len(m, info.get(m)) * 2 >= min(seg_len, SEG_GOAL)] or photos
    segs = plan_segments(starts, total, len(photos))
    use = list(photos)
    if len(use) > len(segs):
        ranked = sorted(use, key=lambda m: -info.get(m, {}).get("score", 0.5))[:len(segs)]
        use = [m for m in photos if m in ranked]
    # 照片不夠：輪流再用
    while len(use) < len(segs):
        use += photos[:len(segs) - len(use)]
    seg_k = 0
    for k, ((a, b), ph) in enumerate(zip(segs, use)):
        d = info.get(ph, {})
        last = k == len(segs) - 1
        need = b - a + (0 if last else 1.6)
        if _is_video(ph):
            c = _video_clip(ph, d, V1, a, need)
        else:
            c = Clip("photo", V1, round(a, 3), round(need, 3), path=ph)
        faces = d.get("faces", 0)
        wide = (d.get("aspect") or 1.5) >= 1.2
        if c.kind == "photo":
            c.photo3d = "3D推近" if faces else ("3D左右" if seg_k % 2 == 0 else "3D環繞")
            if not faces and not wide:
                c.photo3d = "3D上下"
            seg_k += 1
            c.photo3d_amount = 0.7
        c.vignette = 0.3
        if S["filter"][1] > 0:
            c.filter, c.filter_amount = S["filter"]
        # 直的（比例不合）照片：依人臉裁切
        if face_box and face_crop:
            try:
                dims = media_dims(ph)
                arp = dims[0] / max(1, dims[1])
                box = face_box(ph)
                if not box and arp < ar_frame * 0.8:
                    # 直的照片找不到人臉（佛像、背影、風景）：主體通常在上半部，別把頭切掉
                    box = (0.3, 0.12, 0.7, 0.42)
                if box and abs(arp - ar_frame) > 0.05:
                    cr = face_crop(box, arp, ar_frame)
                    if cr:
                        c.crop_l, c.crop_t, c.crop_r, c.crop_b = cr
            except Exception:
                pass
        if k:
            c.trans, c.trans_dur = S["trans"][(k - 1) % len(S["trans"])], 1.6
            if hasattr(c, "trans_at"):
                c.trans_at = 0.0
        p.clips.append(c)
        # 光效：亮的畫面配陽光光束，暗的配金粉/散景
        lum = d.get("lum", 0.4)
        fx, fxa = S["light"][0] if lum > 0.5 else S["light"][1 if k % 2 else 2]
        e = Clip("element", V3, round(a + 0.8, 3), round(max(2.0, b - a - 1.6), 3), elem=fx)
        e.blend, e.opacity = "濾色", fxa
        e.fade_in, e.fade_out = 1.2, 1.2
        p.clips.append(e)
        if k:
            lk = Clip("element", V2, round(a + 0.2, 3), 2.4, elem=S["link"][0])
            lk.blend, lk.opacity, lk.fade_in, lk.fade_out = "濾色", S["link"][1], 0.8, 1.0
            p.clips.append(lk)
    if S["air"][1] > 0:
        g = Clip("element", p.add_track("video").id, 0.0, round(total, 3), elem=S["air"][0])
        g.blend, g.opacity = "濾色", S["air"][1]
        p.clips.append(g)
    if S["frame"]:
        p.clips.append(Clip("element", p.add_track("video").id, 0.0, round(total, 3), elem=S["frame"]))

    # 字幕：逐字卡拉OK填色；重複的句子（副歌）大一號金字
    from collections import Counter
    cnt = Counter(l.strip() for l in lines)
    limit = 15 if W >= H else 9
    for i, (txt, r) in enumerate(zip(lines, sync)):
        if not r:
            continue
        nxt = next((x["t0"] for x in sync[i + 1:] if x), r["t1"] + 1.2)
        a = r["t0"] - 0.25
        b = min(r["t1"] + 0.9, nxt - 0.3)
        if b - a < 0.6:
            b = a + 0.6
        key = cnt[txt.strip()] > 1
        show = _wrap(txt, limit)
        c = Clip("text", TX, round(a, 3), round(b - a, 3), text=show, name="字幕")
        _style(c, S["chorus"] if key else S["lyric"])
        c.font_size = (104 if key else 88) if W >= H else (90 if key else 76)
        c.y = (0.30 if "\n" in show else 0.36) - (0.07 if S["frame"] and W >= H else 0.0)      # 有黑邊：字不要壓在黑邊上
        c.text_in, c.text_out, c.hl_color = "卡拉OK填色", "淡出", S["hl"]
        marks, k2 = [], 0
        for ch, (ca, cb) in zip(txt, r["chars"]):
            k2 += 1
            marks.append([round(max(0.0, ca - a), 3), k2])
        c.words = marks
        p.clips.append(c)

    # 片頭、片尾
    first = next((r["t0"] for r in sync if r), min(8.0, total * 0.1))
    last = max((r["t1"] for r in sync if r), default=total - 4)

    def titles(t0, t1, big, small):
        if t1 - t0 < 2.0:
            return
        c = Clip("text", TX2, round(t0, 3), round(t1 - t0, 3), text=big, name="片名")
        _style(c, S["title"])
        c.font_size, c.y, c.text_in, c.text_out = (150 if W >= H else 120), -0.08, S["title_in"], "淡出"
        p.clips.append(c)
        if small:
            s = Clip("text", p.find_free_track("text", t0 + 1.0, t1 - t0 - 1.5, TX2).id, round(t0 + 1.0, 3), round(t1 - t0 - 1.0, 3), text=small, name="副標")
            _style(s, S["lyric"])
            s.font_size, s.y, s.text_in, s.text_out = 50, 0.12, "淡入", "淡出"
            p.clips.append(s)
        if author:
            cr = Clip("text", p.find_free_track("text", t0 + 1.5, t1 - t0 - 1.5, TX2).id, round(t0 + 1.5, 3), round(t1 - t0 - 1.5, 3), text=f"作者：{author}", name="作者")
            _style(cr, "金色質感")
            cr.font_size, cr.italic, cr.text_in, cr.text_out = 38, True, "淡入", "淡出"
            cr.x, cr.y = (0.34, 0.42) if W >= H else (0.0, 0.42)
            p.clips.append(cr)

    name = title or p.name
    p.note = f"風格：{look}"
    titles(0.8, first - 0.6, name, "")
    titles(last + 0.4, total, name, lines[-1] if lines else "")

    au = Clip("audio", AU, 0.0, round(total, 3), path=song)
    au.fade_in, au.fade_out = 0.5, 2.5
    p.clips.append(au)
    p.media = [song] + list(dict.fromkeys(photos))
    if log:
        log(f"歌詞 MV（{look}）：{len(segs)} 段照片、{sum(1 for r in sync if r)} 句字幕")
    return p


VIDEO_EXT = (".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".webm", ".wmv")


def _is_video(path):
    return os.path.splitext(path)[1].lower() in VIDEO_EXT


def video_len(path, d=None):
    if d and d.get("dur"):
        return float(d["dur"])
    try:
        from mvmaker.media import probe
        return float(probe(path).get("duration") or 0)
    except Exception:
        return 0.0


def _video_clip(path, d, track, start, need):
    """影片段：挑最精彩、不晃、不跨換場景的那幾秒；不夠長就放慢（最慢 0.5 倍）。歌在唱，影片原音關掉。"""
    L = video_len(path, d)
    c = Clip("video", track, round(start, 3), round(need, 3), path=path)
    c.src_len = L
    c.mute = True
    if L >= need + 0.05:
        try:
            from .tpl2 import best_window
            bw = best_window(d or {}, need)
        except Exception:
            bw = None
        c.src_in = round(bw if bw is not None else max(0.0, (L - need) / 2), 3)
    else:
        c.speed = round(max(0.5, (L - 0.05) / max(0.1, need)), 3)
        c.src_in = 0.0
    return c


def usable_media(media, total, info=None):
    """照片 + 夠長的影片（至少 2.5 秒，放慢一半也撐得住一段）。"""
    out = []
    for m in media:
        if _is_video(m):
            if video_len(m, (info or {}).get(m)) >= 2.5:
                out.append(m)
        else:
            out.append(m)
    return out


def find_lyrics(song, folder=None):
    """找歌詞：歌旁邊同名的 .txt/.lrc/.srt，沒有就找資料夾裡唯一的 .txt。回傳 (檔案, 句子清單) 或 (None, None)。"""
    base = os.path.splitext(song)[0]
    for ext in (".txt", ".lrc", ".srt", ".vtt"):
        f = base + ext
        if os.path.exists(f):
            return f, read_lines(f)
    folder = folder or os.path.dirname(song)
    try:
        txts = [os.path.join(folder, x) for x in os.listdir(folder) if x.lower().endswith(".txt")]
    except Exception:
        txts = []
    if len(txts) == 1:
        return txts[0], read_lines(txts[0])
    return None, None


def read_lines(path):
    """歌詞檔 → 句子（LRC/SRT 的時間碼、[Verse] 這類標記、空行都拿掉）。"""
    import re
    try:
        text = open(path, encoding="utf-8-sig").read()
    except UnicodeDecodeError:
        text = open(path, encoding="cp950", errors="ignore").read()
    out = []
    for l in text.splitlines():
        l = re.sub(r"\[\d+:\d+(?:[.:]\d+)?\]", "", l).strip()
        if not l or re.fullmatch(r"\d+", l) or "-->" in l:
            continue
        if re.fullmatch(r"[\[(（【].*[\])）】]", l):        # [Verse]、(Chorus) 之類
            continue
        out.append(l)
    return out
