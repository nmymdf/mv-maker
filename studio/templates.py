"""範本：
1. 風格範本：一鍵把整支影片套上同一種風格（濾鏡、LUT、轉場、動態、特效、字卡片頭片尾、元素、文字動畫）。
2. 一鍵成片：選好照片影片（和音樂），自動排成一支完整的影片（片頭、分段、轉場、元素、片尾名單）。
"""
from __future__ import annotations

import os

from .model import Clip, Project
from .text import TEXT_STYLES


def T(desc, filter="無", lut="", lut_amount=0.0, trans=("淡入淡出",), motions=("慢慢放大",), effect="無",
      style="經典白字", text_in="淡入", text_loop="無", intro="大標題淡入", outro="謝謝觀看", elem="", elem_alpha=1.0,
      trans_dur=0.6, photo_dur=3.0, cat="生活"):
    return dict(desc=desc, filter=filter, lut=lut, lut_amount=lut_amount, trans=list(trans), motions=list(motions),
                effect=effect, style=style, text_in=text_in, text_loop=text_loop, intro=intro, outro=outro, elem=elem,
                elem_alpha=elem_alpha, trans_dur=trans_dur, photo_dur=photo_dur, cat=cat)


TEMPLATES = {
    # 家庭
    "溫馨家庭": T("暖色、慢慢放大、柔和、光斑", "暖陽", "柯達暖調", 0.6, ("淡入淡出", "模糊過渡", "光暈過渡"),
              ("慢慢放大", "左上放大", "右下放大"), style="金色質感", text_in="逐字淡入", intro="光線掃過金字",
              outro="特別感謝", elem="散景光斑暖", elem_alpha=0.5, trans_dur=0.8, cat="家庭"),
    "生日派對": T("繽紛、彩帶、衝擊標題", "鮮豔", "", 0, ("放大進入", "旋轉進入", "閃白", "愛心展開"), ("呼吸", "慢慢放大"),
              style="彩虹漸層", text_in="逐字彈出", text_loop="彈跳", intro="疊影衝擊標題", outro="謝謝觀看", elem="彩帶",
              cat="家庭"),
    "寶寶成長": T("粉彩、可愛、泡泡", "粉彩", "富士清新", 0.5, ("圓點轉場", "愛心展開", "淡入淡出"), ("呼吸", "慢慢放大"),
              style="可愛粉紅", text_in="逐字彈性", text_loop="果凍", intro="圓形徽章標題", outro="謝謝觀看", elem="泡泡",
              cat="家庭"),
    "阿公阿嬤": T("懷舊、溫暖、老照片", "懷舊褪色", "復古褐色", 0.5, ("淡入淡出", "黑場過渡"), ("慢慢放大", "慢慢縮小"),
              style="禪意淡墨", text_in="逐字淡入", intro="年代時間字卡", outro="特別感謝", elem="灰塵粒子", trans_dur=1.0,
              cat="家庭"),
    "婚禮浪漫": T("粉彩、柔光、愛心飄落", "粉彩", "富士清新", 0.5, ("淡入淡出", "愛心展開", "光暈過渡"), ("慢慢放大", "慢慢縮小"),
              effect="柔焦", style="可愛粉紅", text_in="逐字模糊聚焦", intro="模糊聚焦標題", outro="兩欄名單",
              elem="愛心飄落", elem_alpha=0.8, trans_dur=1.0, cat="家庭"),
    "畢業紀念": T("青春、明亮、拍立得", "日系清新", "", 0, ("翻頁", "向左推", "淡入淡出"), ("慢慢放大", "左移", "右移"),
              style="白底黑字", text_in="逐字升起", intro="手寫底線標題", outro="名單捲動", elem="拍立得", cat="家庭"),
    # 旅行
    "旅行 Vlog": T("鮮豔、快節奏、相機框", "鮮豔", "夏日", 0.5, ("向左推", "鏡頭甩動左", "縮放模糊", "向上推"),
                 ("左移", "右移", "慢慢放大"), style="綜藝大字", text_in="逐字甩入", intro="分割揭示標題",
                 outro="謝謝觀看", elem="相機取景框", photo_dur=2.5, cat="旅行"),
    "城市夜景": T("霓虹、冷色、光斑", "霓虹夜", "賽博霓虹", 0.4, ("RGB分離", "光速線", "故障過渡"), ("慢慢放大", "右移"),
              style="霓虹藍", text_in="逐字閃現", text_loop="霓虹閃動", intro="霓虹標題", outro="劇終",
              elem="散景光斑冷", elem_alpha=0.6, cat="旅行"),
    "海島度假": T("藍天、海洋、陽光", "海洋", "夏日", 0.5, ("水波", "向右推", "淡入淡出"), ("慢慢放大", "左移"),
              style="清新綠", text_in="逐字波浪進場", text_loop="波浪", intro="大標題淡入", outro="謝謝觀看",
              elem="漏光金色", elem_alpha=0.5, cat="旅行"),
    "日本風情": T("清新、櫻花、淡雅", "日系清新", "富士清新", 0.6, ("淡入淡出", "翻頁", "對角擦除"), ("慢慢放大", "右移"),
              style="白底黑字", text_in="逐字淡入", intro="手寫底線標題", outro="謝謝觀看", elem="櫻花瓣", cat="旅行"),
    "公路旅行": T("暖色、底片、漏光", "70年代", "柯達暖調", 0.5, ("漏光過渡", "鏡頭甩動左", "淡入淡出"), ("右移", "慢慢放大"),
              style="復古報紙", text_in="逐字打字機", intro="年代時間字卡", outro="未完待續", elem="漏光暖橘",
              elem_alpha=0.5, cat="旅行"),
    "冬日雪景": T("冷色、雪花、寧靜", "雪景", "冬日冷藍", 0.5, ("淡入淡出", "模糊過渡"), ("慢慢放大", "慢慢縮小"),
              style="經典白字", text_in="逐字掉落", intro="字距收縮標題", outro="謝謝觀看", elem="飄雪", trans_dur=1.0,
              cat="旅行"),
    # 電影
    "好萊塢電影": T("黑邊、青橙色、史詩", "動作片", "電影青橙", 0.6, ("黑場過渡", "淡入淡出", "推擠縮放"),
                ("慢慢放大", "慢慢縮小"), style="電影字幕", text_in="逐字模糊聚焦", intro="電影主標題",
                outro="片尾畫面縮小名單", elem="電影黑邊", trans_dur=0.8, photo_dur=3.5, cat="電影"),
    "史詩預告": T("暗、震撼、火花", "暗黑哥德", "電影青橙", 0.5, ("閃黑", "閃白", "光速線"), ("慢慢放大",),
              effect="慢慢推近", style="電影字幕", text_in="逐字從大落下", intro="史詩標題", outro="未完待續",
              elem="黑邊慢慢出現", photo_dur=2.0, cat="電影"),
    "懸疑推理": T("冷峻、故障、紅黑", "冷峻", "", 0, ("故障過渡", "RGB分離", "閃黑"), ("慢慢放大", "搖晃"),
              effect="訊號干擾", style="電影字幕", text_in="逐字閃現", text_loop="故障抖動", intro="懸疑故障標題",
              outro="劇終", elem="暗角", cat="電影"),
    "默片時代": T("黑白、老電影、字卡", "高對比黑白", "", 0, ("圓形收合", "黑場過渡"), ("搖晃",), effect="老電影",
              style="電影字幕", text_in="淡入", intro="默片字卡", outro="劇終", elem="暗角", cat="電影"),
    "文藝電影": T("淡雅、褪色、慢", "懷舊褪色", "褪色底片", 0.6, ("淡入淡出", "亮度溶解"), ("慢慢放大", "左移"),
              style="禪意淡墨", text_in="逐字淡入", intro="電影出品字卡", outro="名單捲動", elem="電影黑邊",
              trans_dur=1.2, photo_dur=4.0, cat="電影"),
    "紀錄片": T("真實、穩重、時間字卡", "電影感", "", 0, ("淡入淡出", "黑場過渡"), ("慢慢放大", "右移"),
             style="電影字幕", text_in="逐字淡入", intro="年代時間字卡", outro="名單捲動", photo_dur=4.0, cat="電影"),
    # 心靈
    "禪意": T("淡雅、慢、淡墨", "柔和", "褪色底片", 0.5, ("淡入淡出", "模糊過渡", "煙霧溶解"), ("慢慢放大", "慢慢縮小"),
            style="禪意淡墨", text_in="逐字淡入", text_loop="呼吸", intro="模糊聚焦標題", outro="謝謝觀看",
            elem="灰塵粒子", trans_dur=1.2, photo_dur=4.0, cat="心靈"),
    "心靈語錄": T("金句、溫柔、光斑", "柔和", "柯達暖調", 0.4, ("淡入淡出", "光暈過渡"), ("慢慢放大",), style="禪意淡墨",
              text_in="逐字模糊聚焦", intro="引號引言", outro="謝謝觀看", elem="散景光斑暖", elem_alpha=0.5,
              trans_dur=1.0, photo_dur=4.0, cat="心靈"),
    "書法水墨": T("黑白、書法、淡墨", "高調黑白", "", 0, ("墨水暈開", "煙霧溶解"), ("慢慢放大",), style="禪意淡墨",
              text_in="逐字淡入", intro="書法金句", outro="謝謝觀看", trans_dur=1.2, photo_dur=4.0, cat="心靈"),
    # 活力
    "活力運動": T("高對比、快速、速度線", "高對比", "電影青橙", 0.6, ("閃白", "故障過渡", "縮放模糊", "鏡頭甩動上"),
              ("呼吸", "慢慢放大"), effect="節拍縮放", style="黃字黑邊", text_in="逐字彈出", text_loop="心跳",
              intro="疊影衝擊標題", outro="謝謝觀看", elem="速度線", elem_alpha=0.5, photo_dur=1.5, cat="活力"),
    "節奏卡點": T("快切、閃光、震動", "鮮豔", "", 0, ("閃白", "閃黑", "RGB分離"), ("呼吸",), effect="節拍縮放",
              style="綜藝大字", text_in="逐字放大", text_loop="心跳", intro="疊影衝擊標題", outro="謝謝觀看",
              trans_dur=0.25, photo_dur=1.0, cat="活力"),
    "復古 80": T("霓虹、VHS、故障", "80年代", "賽博霓虹", 0.4, ("故障過渡", "RGB分離", "色彩扭曲"), ("慢慢放大",),
              effect="VHS 錄影帶", style="霓虹粉", text_in="逐字閃現", text_loop="霓虹閃動", intro="霓虹標題",
              outro="劇終", cat="活力"),
    "遊戲風": T("8 位元、像素、跳動", "鮮豔", "", 0, ("像素溶解", "方格擴散", "棋盤格"), ("呼吸",), effect="8位元遊戲",
             style="黃字黑邊", text_in="逐字打字機", text_loop="逐字跳動", intro="打字機標題", outro="謝謝觀看",
             photo_dur=2.0, cat="活力"),
    # 簡約
    "簡約白": T("乾淨、白場、簡單", "日系清新", "", 0, ("白場過渡", "淡入淡出"), ("無",), style="白底黑字",
             text_in="逐字升起", intro="雙線框標題", outro="謝謝觀看", cat="簡約"),
    "科技感": T("藍色、掃描、數位", "冷調", "冬日冷藍", 0.4, ("光速線", "RGB分離", "方格擴散"), ("慢慢放大",),
             style="霓虹藍", text_in="逐字閃現", intro="科技掃描標題", outro="謝謝觀看", elem="掃描網格",
             elem_alpha=0.5, cat="簡約"),
    "雜誌風": T("時尚、高對比、框線", "高對比", "", 0, ("頁面滑出", "向左推", "條狀滑入"), ("右移", "左移"),
             style="白底黑字", text_in="逐字左滑", intro="字距收縮標題", outro="謝謝觀看", elem="圓角白框", cat="簡約"),
    "新聞報導": T("新聞、章節、穩重", "無", "", 0, ("向左推", "淡入淡出"), ("無",), style="新聞標題", text_in="左滑入",
              intro="章節卡", outro="謝謝觀看", photo_dur=4.0, cat="簡約"),
    "美食日記": T("暖、鮮、食慾", "暖食", "柯達暖調", 0.4, ("向右推", "圓形展開", "淡入淡出"), ("慢慢放大", "右下放大"),
              style="可愛粉紅", text_in="逐字彈出", intro="圓形徽章標題", outro="謝謝觀看", cat="簡約"),
}

TEMPLATE_CATS = ["全部", "家庭", "旅行", "電影", "心靈", "活力", "簡約"]


def find_free_track_for(p: Project, kind: str, start: float, dur: float, top: bool = False):
    """找一條空的軌道：文字不放字幕軌；影片（貼圖、元素）不用主軌。"""
    sub = p.subtitle_track().id
    cand = [t for t in p.tracks if t.kind == kind and not t.locked]
    if kind == "text":
        cand = [t for t in cand if t.id != sub]
    if kind == "video":
        cand = cand[:-1] if len(cand) > 1 else []
    for t in cand:
        if p.free_at(t.id, start, dur):
            return t
    return p.add_track(kind)


def _style_clip(c: Clip, tp: dict):
    st = TEXT_STYLES.get(tp["style"], {})
    for k, v in st.items():
        if hasattr(c, k):
            setattr(c, k, v)
    c.text_style = tp["style"]


def _style_visual(c: Clip, tp: dict, i: int):
    c.filter = tp["filter"]
    c.filter_amount = 0.8
    c.lut = tp["lut"]
    c.lut_amount = tp["lut_amount"]
    c.trans = "無" if i == 0 else tp["trans"][i % len(tp["trans"])]
    c.trans_dur = round(min(tp["trans_dur"], max(0.2, c.dur / 3)), 2)
    if c.kind == "photo" or tp["cat"] in ("心靈", "家庭"):
        c.motion = tp["motions"][i % len(tp["motions"])]
    c.effect = tp["effect"]


def _card(p, name, start, dur, text=None, title=""):
    from . import cards
    txt = text if text is not None else cards.sample_text(name)
    if title:
        lines = txt.split("\n")
        lines[0] = title
        txt = "\n".join(lines)
    tr = find_free_track_for(p, "text", start, dur)
    c = Clip("card", tr.id, round(start, 2), round(dur, 2), card=name, text=txt, name=name)
    p.clips.append(c)
    return c


def _drop_auto(p: Project):
    """換範本前，拿掉上一個範本加的片頭片尾和元素（使用者改過文字的片頭保留文字給新片頭）。"""
    old_title = ""
    keep = []
    for c in p.clips:
        if c.auto == "範本":
            if c.kind == "card" and c.start < 0.01 and not old_title:
                old_title = (c.text or "").split("\n")[0]
            continue
        keep.append(c)
    p.clips = keep
    return old_title


def apply_template(p: Project, name: str, title: str = "", overwrite_text=True) -> int:
    """套用到所有影片照片；加上字卡片頭、片尾、元素。回傳改動的片段數。"""
    from . import cards
    tp = TEMPLATES[name]
    _drop_auto(p)
    vis = sorted([c for c in p.clips if c.kind in ("video", "photo")], key=lambda c: c.start)
    for i, c in enumerate(vis):
        _style_visual(c, tp, i)
    if overwrite_text:
        for c in p.clips:
            if c.kind == "text":
                _style_clip(c, tp)
                c.text_in = tp["text_in"]
                c.text_loop = tp["text_loop"]
    end = max([c.end for c in vis] + [6.0])
    if tp["intro"]:
        c = _card(p, tp["intro"], 0.0, min(cards.default_dur(tp["intro"]), max(3.0, end * 0.5)), title=title)
        c.auto = "範本"
    if tp["outro"]:
        d = min(cards.default_dur(tp["outro"]), max(3.0, end * 0.5))
        c = _card(p, tp["outro"], max(0.0, end - d), d)
        c.auto = "範本"
    if tp["elem"]:
        tr = find_free_track_for(p, "video", 0, end)
        p.clips.append(Clip("element", tr.id, 0.0, round(end, 2), elem=tp["elem"], name=tp["elem"],
                            opacity=tp["elem_alpha"], auto="範本"))
    return len(vis)


# ================================================================ 一鍵成片
def Q(desc, style, per, intro, outro, pre=(), chapter="", beat=False):
    return dict(desc=desc, style=style, per=per, intro=intro, outro=outro, pre=list(pre), chapter=chapter, beat=beat)


QUICK = {
    "電影預告片": Q("出品字卡、片名、快切、片尾畫面縮小名單", "好萊塢電影", 2.2, "電影主標題", "片尾畫面縮小名單",
               pre=["電影出品字卡"]),
    "家庭回憶錄": Q("溫暖、章節、特別感謝", "溫馨家庭", 3.5, "光線掃過金字", "特別感謝", chapter="電影章節卡"),
    "旅遊精華": Q("地點標籤、快節奏", "旅行 Vlog", 2.5, "分割揭示標題", "謝謝觀看", chapter="地圖釘地點"),
    "生日驚喜": Q("倒數、彩帶、衝擊標題", "生日派對", 2.5, "疊影衝擊標題", "謝謝觀看", pre=["倒數三二一"]),
    "婚禮紀念": Q("浪漫、愛心、兩欄名單", "婚禮浪漫", 4.0, "模糊聚焦標題", "兩欄名單"),
    "寶寶日記": Q("可愛、泡泡、章節編號", "寶寶成長", 3.0, "圓形徽章標題", "謝謝觀看", chapter="章節大編號"),
    "年度回顧": Q("章節、雜誌風、名單", "雜誌風", 2.5, "字距收縮標題", "名單捲動", chapter="章節卡"),
    "懷舊老照片": Q("泛黃、默片字卡", "阿公阿嬤", 4.0, "年代時間字卡", "特別感謝", pre=["默片字卡"]),
    "節奏快剪": Q("跟著節拍切換、閃光", "節奏卡點", 1.0, "疊影衝擊標題", "謝謝觀看", beat=True),
    "心靈小品": Q("慢、淡、金句", "禪意", 4.5, "引號引言", "謝謝觀看"),
    "城市漫遊": Q("霓虹、夜景、冷色", "城市夜景", 2.5, "霓虹標題", "劇終"),
    "史詩紀錄": Q("史詩、火花、未完待續", "史詩預告", 2.0, "史詩標題", "未完待續", pre=["電影出品字卡"]),
    "簡約作品集": Q("白、乾淨、框線", "簡約白", 3.0, "雙線框標題", "謝謝觀看"),
    "美食探店": Q("暖色、編號標註", "美食日記", 2.5, "圓形徽章標題", "謝謝觀看", chapter="編號標註"),
    "運動精華": Q("高對比、速度線", "活力運動", 1.5, "疊影衝擊標題", "謝謝觀看", beat=True),
}


def _chapter_text(cn, n):
    if cn == "章節卡":
        return f"CHAPTER {n:02d}\n第 {n} 段"
    if cn == "章節大編號":
        return f"{n:02d}\n第 {n} 段"
    if cn == "電影章節卡":
        return f"第{'一二三四五六七八九十'[min(n - 1, 9)]}章\n時光"
    if cn == "編號標註":
        return f"{n}\n下一站"
    if cn == "地圖釘地點":
        return f"第 {n} 站\n"
    from . import cards
    return cards.sample_text(cn)


def prune_empty_tracks(p: Project):
    """拿掉沒有片段的多餘軌道（每一種至少留一條）。"""
    used = {c.track for c in p.clips}
    keep = []
    for t in p.tracks:
        if t.id in used:
            keep.append(t)
    for kind in ("text", "video", "audio"):
        if not any(t.kind == kind for t in keep):
            first = next((t for t in p.tracks if t.kind == kind), None)
            if first:
                keep.append(first)
    order = {t.id: i for i, t in enumerate(p.tracks)}
    p.tracks = sorted(keep, key=lambda t: order[t.id])
    # 預設名稱重新編號（影片 1 在最下面）
    import re
    for kind, base in (("video", "影片"), ("text", "文字"), ("audio", "音訊")):
        ts = [t for t in p.tracks if t.kind == kind and re.fullmatch(base + r" \d+", t.name)]
        if kind in ("video", "text"):
            ts = list(reversed(ts))
        for i, t in enumerate(ts, 1):
            t.name = f"{base} {i}"


def build_quick(p: Project, name: str, media: list[str], music: str | None = None, title: str = "",
                beats: list[float] | None = None, durations: dict | None = None, music_dur: float = 0.0) -> int:
    """把素材排成一支完整影片（會清掉原本的時間軸）。durations：影片檔 → 長度（秒）。回傳用到的素材數。"""
    from . import cards
    from mvmaker.core import IMAGE_EXT, VIDEO_EXT
    q = QUICK[name]
    tp = TEMPLATES[q["style"]]
    durations = durations or {}
    p.clips = []
    main = p.main_track()
    t = 0.0
    # 片頭前的字卡（出品、倒數…）放在黑底上
    for cn in q["pre"]:
        d = cards.default_dur(cn)
        p.clips.append(Clip("color", main.id, round(t, 3), d, fill_color="#000000", name="黑底"))
        _card(p, cn, t, d)
        t += d
    start_media = t
    # 每段長度：有節拍就對齊節拍
    cuts = []
    if beats:
        bt = [b for b in sorted(beats) if b > t + 0.3]
        if len(bt) > 2:
            gap = max(0.2, (bt[-1] - bt[0]) / (len(bt) - 1))
            step = max(1, int(round(q["per"] / gap)))
            prev = t
            for b in bt[::step]:
                if b - prev >= 0.5:
                    cuts.append(b - prev)
                    prev = b
    clips = []
    for path in media:
        ext = os.path.splitext(path)[1].lower()
        d = cuts[len(clips)] if len(clips) < len(cuts) else q["per"]
        if ext in VIDEO_EXT:
            total = float(durations.get(path) or 0)
            if not cuts:
                d = max(q["per"], min(6.0, total or q["per"]))
            if total:
                d = min(d, total)
            src_in = max(0.0, (total - d) / 2) if total > d else 0.0
            c = Clip("video", main.id, round(t, 3), round(d, 3), path, name=os.path.basename(path), src_in=round(src_in, 3),
                     src_len=total)
        elif ext in IMAGE_EXT:
            c = Clip("photo", main.id, round(t, 3), round(d, 3), path, name=os.path.basename(path))
        else:
            continue
        _style_visual(c, tp, len(clips))
        p.clips.append(c)
        clips.append(c)
        t += d
    end = t
    # 章節卡（每 4 段一張）
    if q["chapter"] and len(clips) >= 6:
        for n, ci in enumerate(range(4, len(clips), 4)):
            c = clips[ci]
            d = round(min(3.0, max(1.5, c.dur * 1.2)), 2)
            _card(p, q["chapter"], c.start, d, _chapter_text(q["chapter"], n + 2))
    # 片頭
    if q["intro"] and clips:
        d = min(cards.default_dur(q["intro"]), max(3.0, end - start_media))
        _card(p, q["intro"], start_media, d, title=title)
    # 片尾
    if q["outro"]:
        d = cards.default_dur(q["outro"])
        if cards.CARDS[q["outro"]]["cat"] == "電影片尾":
            # 名單另外接在後面：縮小名單用最後一張畫面延長，其他用黑底
            if cards.needs_canvas(q["outro"]) and clips:
                last = clips[-1]
                ext_c = Clip(last.kind, main.id, round(end, 3), d, last.path, name=last.name, src_in=last.src_in,
                             src_len=last.src_len, freeze=last.kind == "video")
                _style_visual(ext_c, tp, 1)
                ext_c.trans, ext_c.motion = "無", "無"
                p.clips.append(ext_c)
            else:
                p.clips.append(Clip("color", main.id, round(end, 3), d, fill_color="#000000", name="黑底"))
            _card(p, q["outro"], end, d)
            end += d
        else:
            _card(p, q["outro"], max(start_media, end - d), d)
    # 元素
    if tp["elem"] and end > start_media:
        tr = find_free_track_for(p, "video", start_media, end - start_media)
        p.clips.append(Clip("element", tr.id, round(start_media, 2), round(end - start_media, 2), elem=tp["elem"],
                            name=tp["elem"], opacity=tp["elem_alpha"]))
    # 音樂
    if music:
        at = next((t_ for t_ in p.tracks if t_.kind == "audio"), None) or p.add_track("audio")
        if not music_dur:
            try:
                from mvmaker.media import probe
                music_dur = probe(music)["duration"] or 0.0
            except Exception:
                music_dur = 0.0
        md = min(end, music_dur) if music_dur else end
        p.clips.append(Clip("audio", at.id, 0.0, round(md, 3), music, name=os.path.basename(music), fade_in=0.5,
                            fade_out=min(2.5, md / 3), src_len=music_dur))
    prune_empty_tracks(p)
    return len(clips)
