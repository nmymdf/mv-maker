"""範本：一鍵把整支影片套上同一種風格（濾鏡、LUT、轉場、動態、字幕樣式、片頭片尾、貼圖）。"""
from __future__ import annotations

from .model import Clip, Project
from .text import TEXT_STYLES

TEMPLATES = {
    "溫馨家庭": dict(desc="暖色、慢慢放大、柔和", filter="暖陽", lut="柯達暖調", lut_amount=0.6,
                 trans=["淡入淡出", "模糊過渡"], motions=["慢慢放大", "左上放大", "右下放大"],
                 style="金色質感", title_in="放大出現", sticker="三顆愛心", outro="謝謝收看"),
    "旅行 Vlog": dict(desc="鮮豔、快節奏、飛機貼圖", filter="鮮豔", lut="夏日", lut_amount=0.5,
                    trans=["向左推", "向上推", "縮放模糊", "右擦除"], motions=["左移", "右移", "慢慢放大"],
                    style="綜藝大字", title_in="彈出", sticker="飛機", outro="下一站見"),
    "禪意": dict(desc="淡雅、慢、淡墨字幕", filter="柔和", lut="褪色底片", lut_amount=0.5,
               trans=["淡入淡出", "模糊過渡"], motions=["慢慢放大", "慢慢縮小"],
               style="禪意淡墨", title_in="模糊淡入", sticker="", outro="回到此刻"),
    "復古懷舊": dict(desc="褪色、老電影、報紙字", filter="懷舊褪色", lut="復古褐色", lut_amount=0.7,
                 trans=["黑場過渡", "淡入淡出"], motions=["慢慢放大", "搖晃"], effect="老電影",
                 style="復古報紙", title_in="打字機", sticker="", outro="那些年"),
    "活力運動": dict(desc="高對比、快轉場、閃白", filter="高對比", lut="電影青橙", lut_amount=0.6,
                 trans=["閃白", "故障過渡", "縮放模糊", "向右推"], motions=["呼吸", "慢慢放大"],
                 style="黃字黑邊", title_in="彈出", sticker="閃亮", outro="GO!"),
    "婚禮浪漫": dict(desc="粉彩、柔光、愛心", filter="粉彩", lut="富士清新", lut_amount=0.5,
                 trans=["淡入淡出", "圓形展開", "模糊過渡"], motions=["慢慢放大", "慢慢縮小"],
                 effect="夢幻光暈", style="可愛粉紅", title_in="模糊淡入", sticker="愛心", outro="永浴愛河"),
    "生日派對": dict(desc="繽紛、彈出、蛋糕貼圖", filter="鮮豔", lut="", lut_amount=0,
                 trans=["放大進入", "旋轉進入", "閃白"], motions=["呼吸", "慢慢放大"],
                 style="彩虹漸層", title_in="彈出", sticker="生日蛋糕", outro="生日快樂"),
    "簡約白": dict(desc="乾淨、白場、簡單字", filter="日系清新", lut="", lut_amount=0,
                trans=["白場過渡", "淡入淡出"], motions=["無"], style="白底黑字", title_in="淡入", sticker="",
                outro="END"),
}


def find_free_track_for(p: Project, kind: str, start: float, dur: float, top: bool = False):
    """找一條空的軌道：文字不放字幕軌；影片（貼圖）從最上面找，不用主軌。"""
    sub = p.subtitle_track().id
    cand = [t for t in p.tracks if t.kind == kind and not t.locked]
    if kind == "text":
        cand = [t for t in cand if t.id != sub]
    if kind == "video":
        cand = cand[:-1] if len(cand) > 1 else []        # 最下面那條是主軌
    for t in cand:
        if p.free_at(t.id, start, dur):
            return t
    t = p.add_track(kind)
    return t


def apply_template(p: Project, name: str, title: str = "", overwrite_text=True) -> int:
    """套用到所有影片照片；加上片頭、片尾字幕。回傳改動的片段數。"""
    tp = TEMPLATES[name]
    vis = sorted([c for c in p.clips if c.kind in ("video", "photo")], key=lambda c: c.start)
    for i, c in enumerate(vis):
        c.filter = tp["filter"]
        c.filter_amount = 0.8
        c.lut = tp.get("lut", "")
        c.lut_amount = tp.get("lut_amount", 0)
        c.trans = "無" if i == 0 else tp["trans"][i % len(tp["trans"])]
        c.trans_dur = 0.8 if name in ("禪意", "溫馨家庭", "婚禮浪漫") else 0.5
        if c.kind == "photo" or name in ("禪意", "溫馨家庭"):
            c.motion = tp["motions"][i % len(tp["motions"])]
        c.effect = tp.get("effect", "無")
    st = TEXT_STYLES.get(tp["style"], {})
    if overwrite_text:
        for c in p.clips:
            if c.kind == "text":
                for k, v in st.items():
                    if hasattr(c, k):
                        setattr(c, k, v)
                c.text_style = tp["style"]
    end = max([c.end for c in p.clips] + [6.0])
    tr = p.subtitle_track()
    # 片頭 / 片尾（放在最上面一條可以放的文字軌）
    t1 = find_free_track_for(p, "text", 0, 3.5)
    if True:
        head = Clip("text", t1.id, 0.0, 3.5, text=title or name, font_size=110, y=0.0, text_in=tp["title_in"],
                    text_out="淡出")
        for k, v in st.items():
            if hasattr(head, k):
                setattr(head, k, v)
        head.font_size = 110
        head.text_style = tp["style"]
        p.clips.append(head)
    t2 = find_free_track_for(p, "text", max(0, end - 4), 4)
    tail = Clip("text", t2.id, round(max(0, end - 4), 2), 4.0, text=tp["outro"], font_size=96, y=0.0,
                text_in=tp["title_in"], text_out="淡出")
    for k, v in st.items():
        if hasattr(tail, k):
            setattr(tail, k, v)
    tail.font_size = 96
    tail.text_style = tp["style"]
    p.clips.append(tail)
    if tp.get("sticker"):
        from .stickers import sticker_path
        vt = find_free_track_for(p, "video", 0, 3.5, top=True)
        s = Clip("photo", vt.id, 0.2, 3.3, sticker_path(tp["sticker"]), name=tp["sticker"], x=0.32, y=-0.28,
                 scale=0.22, fit="完整顯示", anim_in="彈出", anim_out="淡出", motion="呼吸")
        p.clips.append(s)
    return len(vis)
