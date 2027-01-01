"""使用指引（v5.9）：邊做影片邊學技巧。

三種東西，一個開關（右下角「使用指引」／說明選單／設定）全部一起關：
  提醒 HINTS：選到、打開某樣東西時，最下面一行字說怎麼用，同一句看過 SEEN_MAX 次就不再出現。
  技巧 TRICKS：看目前時間軸的內容，挑適合的方法提醒；按「教我怎麼做」在素材區打開步驟卡。
  步驟卡 GuideCard：做這步（直接做在影片上）／帶我去（打開那一頁）／全部一起做（合成一次復原）。

加新技巧：TRICKS 加一個 Trick。Step.act 是主視窗的方法名稱或函式；**會「再按一次改回」的功能一定要給 done**，
不然已經做過的再按會變成拿掉。"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
                               QStackedWidget, QVBoxLayout, QWidget)

from . import theme

SEEN_MAX = 3            # 同一句提醒看過幾次就不再出現
HINT_SECS = 15          # 提醒顯示多久以後換成技巧
HOLD = {"": 5, "ok": 8, "warn": 10, "error": 20}     # 一般訊息留在下面幾秒，才換回指引


# ================================================================ 目前影片的狀況（都用算的，不讀檔案內容，很快）
_ORIENT: dict = {}


def _portrait(path: str):
    """照片是不是直的（只讀檔頭；看不出來回 None）。"""
    if path not in _ORIENT:
        try:
            from PySide6.QtGui import QImageIOHandler, QImageReader
            r = QImageReader(path)
            s = r.size()
            w, h = s.width(), s.height()
            if r.transformation() & QImageIOHandler.TransformationRotate90:
                w, h = h, w
            _ORIENT[path] = (h > w * 1.1) if w > 0 and h > 0 else None
        except Exception:
            _ORIENT[path] = None
    return _ORIENT[path]


class Facts:
    def __init__(self, app):
        from .checkup import music_clips
        self.app = app
        p = self.p = app.p
        mt = p.main_track()
        self.main = sorted(p.track_clips(mt.id), key=lambda c: c.start) if mt else []
        self.photos = [c for c in self.main if c.kind == "photo" and c.scene in ("", "無")]
        self.videos = [c for c in self.main if c.kind == "video" and c.scene in ("", "無")]
        self.pics = self.photos + self.videos
        self.texts = [c for c in p.clips if c.kind == "text" and c.text.strip()]
        self.titles = [c for c in self.texts if not self._is_sub(c)]
        self.subs = [c for c in self.texts if self._is_sub(c)]
        self.cards = [c for c in p.clips if c.kind == "card"]
        self.music = music_clips(p)
        self.voice = [c for c in p.clips if c.kind == "audio" and not c.mute and self._tn(c) in ("旁白", "配音")]
        self.dur = p.duration()
        self.vis_end = max((c.end for c in p.clips if c.is_visual()), default=0.0)
        self.mus_end = max((c.end for c in self.music), default=0.0)
        self.seams = [b for a, b in zip(self.main, self.main[1:]) if abs(b.start - a.end) < 0.06
                      and a.kind in ("photo", "video") and b.kind in ("photo", "video")]
        self.trans = [c.trans for c in self.seams if c.trans != "無"]
        self.made = bool(p.made_by) or any(c.auto in ("專業範本", "範本") for c in p.clips)      # 自動做的影片：不挑剔它的安排

    def _tn(self, c):
        t = self.p.track(c.track)
        return t.name if t else ""

    def _is_sub(self, c):
        return self._tn(c) == "字幕" and len([x for x in self.p.track_clips(c.track)]) >= 5

    def same_len(self):
        ds = [c.dur for c in self.photos]
        return len(ds) >= 5 and max(ds) - min(ds) < 0.15

    def still(self):
        return [c for c in self.photos if not c.keyframes and c.motion in ("無", "") and c.photo3d in ("無", "")]

    def wrong_way(self):
        """跟畫面比例相反的照片（直的放橫式影片、橫的放直式影片）。"""
        W, H = self.p.size(360)
        if W == H:
            return []
        out = []
        for c in self.photos:
            if (c.fit or "填滿") == "填滿" and not getattr(c, "_pair", None) and c.path:
                o = _portrait(c.path)
                if o is not None and o != (H > W):
                    out.append(c)
        return out


def _mark(*names):
    """片段上有這些記號 = 這一步做過了。"""
    return lambda a: any(getattr(c, n, None) not in (None, (), False) for c in a.p.clips for n in names)


def _auto(name):
    return lambda a: any(c.auto == name for c in a.p.clips)


# ================================================================ 技巧
@dataclass
class Step:
    title: str
    why: str
    act: object = None            # 主視窗的方法名稱，或 fn(app)
    sel: str = "none"             # 做之前選什麼：none 不選（=全部）、main 主軌、keep 照目前選的、audible 有聲音的
    done: object = None           # fn(app) → 已經做好了
    go: bool = False              # True = 只是打開那一頁（按鈕寫「帶我去」，「全部一起做」不包含）


@dataclass
class Trick:
    key: str
    cat: str
    title: str
    line: str                     # 下面那一行
    intro: str
    when: object                  # fn(Facts) → bool
    steps: list = field(default_factory=list)
    level: int = 1                # 1 先學、2 常用、3 進階


def _page(tab, label=None, cat=None):
    """打開素材區的某一頁。"""
    def go(a):
        lib = a.library
        for ti, tp in enumerate(lib.tab_pages):
            if tp.name == tab:
                lib._switch(ti)
                ei = next((k for k, e in enumerate(tp.entries) if e["label"] == label), 0)
                tp.select(ei, cat)
                return
    return go


def _right(mode):
    return lambda a: a.show_right(mode)


def _duck(a):
    a.checkpoint()
    for t in {c.track for c in Facts(a).music}:
        if a.p.track(t):
            a.p.track(t).duck = True
    a.after_edit()
    a.say("有人說話時，音樂會自動變小聲", "ok")


def _duck_done(a):
    ts = {c.track for c in Facts(a).music}
    return bool(ts) and all(a.p.track(t) and a.p.track(t).duck for t in ts)


def _title_at_start(a):
    a.set_playhead(0)
    a.add_text()


def _go_end(a):
    f = Facts(a)
    a.set_playhead(max(0.0, f.vis_end - 4.0))
    a.add_text(text="謝謝觀看")


def _trans_done(a):
    f = Facts(a)
    return bool(f.seams) and len(f.trans) == len(f.seams)


def _way_done(a):
    """兩種做法選一種：做了其中一種就算好（兩種都做會互相打架）。"""
    return any(c.fit == "模糊背景" or getattr(c, "_pair", None) for c in a.p.clips)


def _end_done(a):
    m = Facts(a).main
    return bool(m) and (m[0].anim_in == "淡入" or m[-1].anim_out == "淡出")


def _voice_clean(a):
    a.checkpoint()
    for c in Facts(a).voice:
        c.denoise_ai = True
    a.after_edit()
    a.say("旁白的背景噪音去掉了", "ok")


def _len_done(a):
    f = Facts(a)
    return bool(f.music) and abs(f.mus_end - f.vis_end) < 1.6


S, T = Step, Trick
TRICKS = [
    # ------------------------------------------------ 照片配音樂
    T("rhythm", "照片配音樂", "讓照片跟著音樂走", "照片都一樣長，可以讓它跟著音樂快慢",
      "每張照片一樣長，看久了會平。照順序做：", lambda f: f.music and f.same_len() and not f.made,
      [S("照片跟著音樂快慢", "副歌換得快、前奏換得慢，換照片剛好在拍子上", "rhythm_durations", done=_mark("_rhythm")),
       S("AI 配轉場", "很像的兩張慢慢溶過去，亮暗差很多的用閃白", "smart_transitions", done=_trans_done),
       S("副歌加一點閃光", "只加在最強的拍子上，太多反而累", "flash_beats_toggle", done=_auto("卡點閃光"))]),
    T("nomusic", "照片配音樂", "先有音樂，再排照片", "還沒有音樂，先放音樂會比較好剪",
      "音樂決定快慢，先放音樂，後面都省力。", lambda f: len(f.pics) >= 3 and not f.music and not f.voice,
      [S("放一首自己的歌", "左邊「音訊」雙擊歌曲，就放到時間軸", _page("音訊", "音樂"), go=True),
       S("沒有歌就做一首", "選一種風格，電腦自己做，沒有版權問題", "make_music", done=lambda a: bool(Facts(a).music)),
       S("照片配到歌的長度", "照片平均拉長或縮短，跟歌一起結束", "fit_to_music", sel="main", done=_len_done)]),
    T("ending", "照片配音樂", "音樂和影片一起結束", "音樂和影片長度不一樣，可以讓它們一起結束",
      "音樂唱到一半突然停，會像沒做完。", lambda f: f.music and f.dur > 10 and abs(f.mus_end - f.vis_end) > 2.0,
      [S("歌自動配影片長度", "太長就從中間拿掉一段，太短就多唱幾次副歌", "music_remix_toggle",
         done=lambda a: _mark("_remix")(a) or _len_done(a)),
       S("開頭慢慢亮、結尾慢慢暗", "音樂也一起變小聲，看起來有收尾", "bookend_fade", done=_end_done)]),
    T("cuts", "照片配音樂", "剪接點對準拍子", "影片換畫面的地方，可以對準拍子",
      "換畫面剛好在拍子上，看起來會順很多。", lambda f: f.music and len(f.videos) >= 2 and len(f.seams) >= 2 and not f.made,
      [S("對準拍子", "每個換畫面的地方移到最近的拍子，只移一點點", "snap_cuts_to_beats"),
       S("自己微調", "時間軸上面的金色小點就是拍子，拖片段會自動貼上去")], 2),
    # ------------------------------------------------ 挑照片
    T("pick", "挑照片", "先挑照片，影片才好看", "照片很多，先挑過會更好看",
      "少而精比全部放好看，大約每分鐘 12 到 20 張。", lambda f: len(f.photos) >= 12 and not f.made,
      [S("連拍只留最好的", "找出差不多的照片，沒選上的會選起來", "burst_best"),
       S("找出拍糊的", "選起來給你看，不會自己刪掉", "select_blurry"),
       S("刪掉選起來的", "看過以後按 Shift+Delete，後面會自動接上"),
       S("很像的不要排一起", "同一個地方的照片分開放，看起來比較豐富", "spread_similar", sel="main")]),
    T("order", "挑照片", "照拍照的時間排", "照片可以照拍照時間排，像在說故事",
      "旅行、聚會照時間走，看的人最容易懂。", lambda f: len(f.photos) >= 8 and not f.made,
      [S("照拍攝時間排好", "讀照片裡記的時間，早的在前面", "sort_by_time", sel="main"),
       S("加上日期和地點", "照片上面出現小字，例如「12 月 10 日 · 花蓮」", "date_place_toggle", done=_auto("日期地點")),
       S("每天一個小標題", "自動加片頭、第幾天和片尾", "travel_titles_toggle", done=_auto("旅行字卡"))], 2),
    # ------------------------------------------------ 畫面
    T("motion", "讓畫面更好看", "讓照片動起來", "照片都不動，加一點慢慢的運鏡會更好看",
      "照片不動會像投影片，慢慢動就有電影感。", lambda f: len(f.still()) >= 3 and len(f.still()) >= len(f.photos) * 0.6,
      [S("慢慢推近人臉", "有人臉的推近臉，風景就慢慢放大", "face_push_toggle", done=_mark("_facepush")),
       S("挑兩三張做成立體", "人和背景分開動，用在最重要的照片就好", _page("效果", "AI 3D 照片"), go=True)]),
    T("trans", "讓畫面更好看", "轉場不用多，要對", "換照片的地方還沒有轉場",
      "轉場要看前後兩張來挑，不是每個都要花俏。", lambda f: len(f.seams) >= 3 and not f.trans and not f.music,
      [S("AI 配轉場", "換一天用黑場、很像的用溶解，不會亂配", "smart_transitions", done=_trans_done),
       S("配上「咻」的聲音", "聲音比畫面更有感覺，放在自己的一軌", "trans_sfx_toggle", done=_auto("轉場音效"))]),
    T("transmany", "讓畫面更好看", "轉場種類少一點", "轉場種類很多，統一一點會更高級",
      "專業的影片，整支大多只用兩三種轉場。", lambda f: len(set(f.trans)) >= 6 and not f.made,
      [S("重新配成一組", "照前後畫面挑，柔和的為主", "smart_transitions"),
       S("只想用一種", "點喜歡的那個轉場，右邊按「套用到全部接縫」")], 2),
    T("wrongway", "讓畫面更好看", "直的照片不要被切掉", "有些照片和畫面方向不一樣，會被切掉很多",
      "兩種做法選一種就好：", lambda f: len(f.wrong_way()) >= 2,
      [S("兩張放在一起", "橫的影片裡，兩張直的照片左右並排", "portrait_pair_toggle", done=_way_done),
       S("旁邊放模糊背景", "照片完整看得到，兩邊用同一張模糊填滿", "blur_fill_toggle", done=_way_done)]),
    T("fixphoto", "讓畫面更好看", "照片先修好，再套濾鏡", "照片可以先一次修好，再套濾鏡",
      "先把亮度和顏色修正，濾鏡才會漂亮。", lambda f: len(f.pics) >= 3,
      [S("一鍵 AI 修圖", "太暗、偏黃、霧霧的才會動，好的照片不改", "ai_autofix_toggle",
         done=_mark("_wb", "_haze", "_light", "_pdn", "_sharp", "_vivid")),
       S("顏色調成一致", "不同手機拍的，看起來像同一台拍的", "color_unify", sel="main", done=_mark("_unify")),
       S("換一個整體感覺", "濾鏡雙擊就套上，強度一半左右最自然", _page("濾鏡", "濾鏡"), go=True)], 2),
    T("frame", "讓畫面更好看", "頭不要被切到、地平線要平", "檢查一下頭有沒有被切到、照片有沒有歪",
      "這兩樣最容易被看出來。", lambda f: len(f.photos) >= 5,
      [S("對準人臉", "照片填滿畫面時，不會切到頭", "face_crop_toggle", done=_mark("_facecrop")),
       S("歪的轉正", "找海平面、屋頂這種長線，自動轉平", "level_horizon_toggle", done=_mark("_level"))], 2),
    T("onelook", "讓畫面更好看", "一層調整整支影片的顏色", "想讓整支影片同一種感覺？用調整圖層",
      "放一層在最上面，下面的畫面全部一起變，不用一張一張調。", lambda f: len(f.pics) >= 8 and not any(c.kind == "adjust" for c in f.p.clips),
      [S("加入調整圖層", "會出現在上面的軌道，把它拉到跟影片一樣長", "add_adjustment_layer",
         done=lambda a: any(c.kind == "adjust" for c in a.p.clips)),
       S("在它上面套濾鏡", "選著調整圖層，雙擊喜歡的濾鏡", _page("濾鏡", "濾鏡"), go=True)], 3),
    T("reveal", "讓畫面更好看", "把字放到人的後面", "有人物的照片，可以讓大字躲在人後面",
      "很多片頭都用這一招，一支影片用一次最亮眼。", lambda f: len(f.photos) >= 4 and not any(c.sig != "無" for c in f.p.clips),
      [S("選一張人物清楚的照片", "人在中間、背景單純的最好看"),
       S("用「字在人物後面」", "在「招牌鏡頭」裡雙擊，右邊可以改字", _page("效果", "招牌鏡頭"), go=True)], 3),
    # ------------------------------------------------ 影片
    T("longvideo", "剪影片", "長影片只留最精彩的", "有比較長的影片，只留精彩的會更好看",
      "一段 4 到 6 秒最剛好，看的人才不會想快轉。", lambda f: any(c.dur > 12 for c in f.videos) and not f.voice and not f.subs,
      [S("只留最精彩的 6 秒", "AI 找清楚、不晃、有動作的那一段", "highlight_trim_toggle", done=_mark("_hl")),
       S("精彩那一刻放慢", "快到最精彩時慢下來，再恢復正常", "slowmo_peak_toggle", done=_mark("_ramp"))]),
    T("trimbad", "剪影片", "把晃的、無聊的拿掉", "影片裡晃動、沒在動的地方可以拿掉",
      "手機拍的影片，開頭和結尾最容易晃。", lambda f: any(c.dur > 6 for c in f.videos),
      [S("剪掉晃動和模糊", "自動找出來剪掉，後面會接上", "ai_cut_bad"),
       S("無聊的地方快轉", "沒動作又安靜的地方變 3 倍快", "dull_speed_toggle", done=_mark("_dull"))], 2),
    T("keys3", "剪影片", "三個按鍵剪很快", "剪影片最快的方法：S、Q、W 三個鍵",
      "一邊播放，一邊按，不用找按鈕。", lambda f: len(f.videos) >= 2,
      [S("按 S：從紅線切開", "空白鍵播放、再按一次停，停在哪裡就切哪裡"),
       S("按 Q：紅線左邊不要", "前面拍壞的，一按就刪掉，後面自動接上"),
       S("按 W：紅線右邊不要", "後面多拍的，一按就刪掉")], 1),
    T("broll", "剪影片", "說話時換別的畫面", "有人說話的影片，中間可以插照片蓋過去",
      "聲音繼續說，畫面換成他說的東西，新聞和紀錄片都這樣做。",
      lambda f: any(c.dur > 10 and not c.mute for c in f.videos) and (f.subs or f.voice),
      [S("先聽他說到什麼", "紅線停在說到那件事的地方"),
       S("把照片拖到上面一軌", "放在「影片 2」，聲音不會斷，畫面換成照片"),
       S("前後各留兩秒看到臉", "整段都蓋住，會忘記是誰在說話")], 3),
    T("freeze", "剪影片", "定格介紹人物", "可以讓畫面停一下，介紹這個人是誰",
      "電影介紹角色常用：畫面停住，名字跳出來。", lambda f: any(c.dur > 4 for c in f.videos),
      [S("紅線放在表情最好的地方", "用 , 和 . 一格一格找"),
       S("定格 2 秒", "畫面停住，後面的影片往後移", "freeze_frame", sel="keep"),
       S("加上人名條", "在「字卡」選人名條，打上名字", _page("標題", "字卡", "人名條"), go=True)], 3),
    # ------------------------------------------------ 聲音
    T("duck", "聲音", "說話時音樂變小聲", "有旁白又有音樂，說話時可以讓音樂小聲",
      "聽得清楚說話，比什麼都重要。", lambda f: f.voice and f.music,
      [S("音樂自動讓開", "有人說話時變小聲，說完再回來", _duck, done=_duck_done),
       S("旁白去掉雜音", "只留人聲，冷氣聲、風聲變小", _voice_clean,
         done=lambda a: all(c.denoise_ai for c in Facts(a).voice))]),
    T("fadeaudio", "聲音", "聲音不要突然出現", "影片的聲音可以慢慢進來、慢慢離開",
      "每段影片的聲音突然開始，聽起來會一跳一跳。",
      lambda f: len([c for c in f.videos if not c.mute]) >= 2 and all(c.fade_in < 0.05 for c in f.videos),
      [S("每段聲音淡入淡出", "頭尾各一秒，接起來就順了", "audio_fade_toggle", sel="audible",
         done=lambda a: all(c.fade_in > 0.05 for c in Facts(a).videos if not c.mute)),
       S("每一段一樣大聲", "不同地方拍的，音量常常差很多", "loudness_match", sel="audible")], 2),
    # ------------------------------------------------ 文字
    T("title", "文字", "好標題的三個重點", "還沒有標題，加一個會更完整",
      "字少、字大、停久一點。", lambda f: len(f.pics) >= 3 and not f.texts and not f.cards,
      [S("開頭加一個標題", "6 個字左右最剛好，例如「花蓮的早晨」", _title_at_start, done=lambda a: bool(Facts(a).texts)),
       S("換一個好看的樣子", "「文字樣式」裡雙擊，選著標題時會直接換", _page("標題", "文字樣式"), go=True),
       S("最後說聲謝謝", "結尾留一句話，影片才有收尾", _go_end,
         done=lambda a: any("謝謝" in c.text for c in Facts(a).texts))]),
    T("textbeat", "文字", "字跟著拍子出現", "標題可以跟著音樂的拍子出現",
      "字剛好在拍子上跳出來，會很有精神。", lambda f: f.music and f.titles,
      [S("對準拍子", "只移一點點，不會跑到別的地方", "text_beat_toggle", done=_mark("_tbeat")),
       S("選一種進場動畫", "同一支影片用同一種，比較整齊", _page("標題", "文字進場"), go=True)], 2),
    T("longtext", "文字", "字太多，看不完", "有些字太多、停太短，會來不及看",
      "一秒大約看 4 個字，一個畫面最多兩行。",
      lambda f: any(len(c.text.replace("\n", "")) > 8 and c.dur < len(c.text.replace("\n", "")) / 5 for c in f.texts),
      [S("把字刪短", "點那段字，右邊只留最重要的幾個字"),
       S("或讓它停久一點", "拉文字右邊的邊緣，拉長一些"),
       S("字幕很多就用字幕表", "像 Excel 一樣，一次看完全部", "open_subs", go=True)]),
    T("safe", "文字", "直式影片的字要躲開按鈕", "直式影片的字，會被抖音的按鈕擋住",
      "抖音、Shorts 下面和右邊有按鈕，字放在那裡會看不到。", lambda f: f.p.ratio == "9:16" and f.texts,
      [S("字自動移開", "移到不會被擋住的地方", "safe_zone_toggle", done=_mark("_safe")),
       S("打開格線看一看", "預覽下面的「格線」可以看到安全範圍")]),
    T("talk", "文字", "說話的影片加字幕", "影片裡有人說話嗎？可以自動加字幕",
      "很多人看影片不開聲音，有字幕才看得懂。", lambda f: any(c.dur > 8 and not c.mute for c in f.videos) and not f.subs,
      [S("把說話變成字幕", "電腦聽完自己打字，第一次要下載", "ai_subtitles", sel="keep", done=lambda a: bool(Facts(a).subs)),
       S("看一遍改錯字", "人名、地名最容易聽錯", "open_subs", go=True)], 2),
    T("lyrics", "文字", "讓歌詞跟著唱", "有歌也有照片，可以加上會跟著唱的歌詞",
      "唱到哪個字，哪個字就變色。", lambda f: f.music and f.mus_end > 60 and not f.subs and len(f.photos) >= 5 and not f.made,
      [S("放進歌詞並對好時間", "選歌詞文字檔，電腦聽歌自己對", "ai_lyrics", done=lambda a: bool(Facts(a).subs)),
       S("檢查第一句和副歌", "這兩個地方對了，其他大多也對")], 2),
    # ------------------------------------------------ 收尾
    T("check", "完成和分享", "匯出前，先做健檢", "快完成了，匯出前先讓 AI 檢查一遍",
      "整支影片看一遍，找出太暗、歪掉、黑畫面、聲音問題。", lambda f: f.dur > 20 and len(f.pics) >= 5 and f.music and f.texts,
      [S("AI 健檢", "列出問題，同意了才會修", "ai_checkup"),
       S("自己從頭看一遍", "按 F11 全螢幕看，最容易發現問題"),
       S("匯出", "選要放到哪裡，其他自動設定好", _right("export"), go=True)], 2),
    T("youtube", "完成和分享", "放上 YouTube 之前", "要放 YouTube？前五秒和封面最重要",
      "大家用幾秒決定要不要看下去。", lambda f: f.dur > 45 and f.p.ratio == "16:9" and len(f.pics) >= 5,
      [S("最好看的放最前面", "把最漂亮的一張移到第一個，先吸引人"),
       S("做一張封面", "AI 挑最好看的一格，加上大字", "make_cover"),
       S("加章節", "在換主題的地方按 M 加標記，匯出時可以加章節進度條")], 3),
    T("both", "完成和分享", "一次做橫的和直的", "同一支影片，可以一次輸出橫式和直式",
      "橫的放 YouTube，直的放抖音和 Shorts。", lambda f: 10 < f.dur < 180 and len(f.pics) >= 5 and f.p.ratio in ("16:9", "9:16"),
      [S("先讓人臉不被切掉", "換成直的時候，臉還在畫面裡", "face_crop_toggle", done=_mark("_facecrop")),
       S("匯出時選「同時輸出其他比例」", "一次做好兩支，不用重剪", _right("export"), go=True)], 3),
    # ------------------------------------------------ 省時間
    T("copyfx", "省時間", "調好一張，其他照抄", "調好一張以後，其他的可以直接照抄",
      "不用每一張重新調。", lambda f: 0 < len([c for c in f.pics if c.filter != "無" or c.lut or abs(c.brightness) > 0.02]) < len(f.pics) * 0.5
      and len(f.pics) >= 4,
      [S("點調好的那一張，按 Ctrl+Alt+C", "把顏色、濾鏡、特效記起來"),
       S("選其他張，按 Ctrl+Alt+V", "按住 Ctrl 可以一次點好幾張，Ctrl+A 是全部")], 2),
    T("mytpl", "省時間", "把喜歡的做法存起來", "這支影片的做法可以存起來，下次換照片就好",
      "轉場、文字、節奏都留著，下次只要換照片。", lambda f: f.dur > 30 and len(f.pics) >= 8 and f.trans and f.texts,
      [S("存成我的範本", "取一個好記的名字", "save_my_template"),
       S("下次從「檔案」選單套用", "選「用我的範本做新影片」，放進新照片")], 3),
]
TRICK = {t.key: t for t in TRICKS}
CATS = list(dict.fromkeys(t.cat for t in TRICKS))


# ================================================================ 簡單提醒（key, 一句話）
HINTS = {
    "start": "想做哪一種就按哪一格，會帶您一步一步開始；上次做到一半的在下面",
    "empty": "先按「匯入素材」放進照片影片，再雙擊它，就會排到下面的時間軸",
    "drop": "雙擊素材就放到時間軸，也可以用滑鼠直接拖下去",
    "photo": "拖左右邊緣可以改長短，拖中間可以換位置，按 Delete 刪掉",
    "video": "紅線移到要剪的地方按 S 切開；拖左右邊緣可以修掉頭尾",
    "audio": "太大聲可以在右邊調音量；拖左右邊緣可以改長短",
    "text": "在右邊改字；預覽畫面上可以直接拖著它換位置",
    "card": "右邊一行填一個欄位，改完按 Enter 就換好",
    "adjust": "這一層會影響下面所有畫面，拉長一點，管的範圍就變大",
    "element": "拖預覽畫面上的角落可以放大縮小，右邊可以改混合方式",
    "scene": "這一段用了好幾張照片，右邊可以換照片、換順序、改字",
    "multi": "選了好幾段，現在改右邊的數字，全部會一起改",
    "gap": "這裡是空白，按 Delete 把後面的接上來",
    "trans": "拖旁邊可以改長短；在左邊「轉場」雙擊別的，就換一種",
    "tab轉場": "滑鼠移上去先看效果，再拖到兩段中間的接縫上",
    "tab濾鏡": "先在時間軸點一張照片，再雙擊濾鏡；右邊可以調強弱",
    "tab效果": "先在時間軸點一段，再雙擊效果；不喜歡按 Ctrl+Z",
    "tab標題": "紅線先移到要出現字的地方，再雙擊樣式",
    "tab音訊": "雙擊歌曲就放到音樂軌；音效會放在紅線的位置",
    "tab貼圖": "雙擊就放到畫面上，再用滑鼠拖到想要的位置",
    "tab範本": "點一下看示範，把照片放進格子，再按「★ 做成影片」",
    "tabAI": "不知道按哪個，就在最上面「想做什麼」打字找",
    "subs": "點格子直接打字，按 Enter 跳下一句；最下面空白列可以加新的一句",
    "mixer": "直的拉桿是音量，拉到最下面就是沒聲音",
    "wizard": "由上往下一格一格選，最後按「★ 做成影片」",
    "assistant": "用平常的話說就可以；按「好，做」才會動手，不喜歡按「改回」",
    "settings": "點那一格就可以改，改完馬上生效",
    "export": "放 YouTube 選橫的，放抖音選直的；選好按右下角「匯出」",
    "audiomode": "在波形上拖出一段範圍，再按下面的按鈕剪掉或留下",
}


# ================================================================ 小元件
class Switch(QAbstractButton):
    """開關（右邊亮 = 開）。"""

    def __init__(self):
        super().__init__()
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)

    def sizeHint(self):
        h = max(22, int(self.fontMetrics().height() * 1.15))
        return QSize(int(h * 1.85), h)

    minimumSizeHint = sizeHint

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.sizeHint()
        r = QRectF(0, (self.height() - s.height()) / 2, s.width(), s.height())
        p.setPen(Qt.NoPen)
        if not self.isEnabled():                             # 不能按：整顆變淡，跟平常的「關」分得出來
            p.setOpacity(0.35)
        p.setBrush(QColor("#20B8A0") if self.isChecked() else QColor(theme.C["text3"]))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 6
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(r.right() - d - 3 if self.isChecked() else r.left() + 3, r.top() + 3, d, d))


class LineLabel(QLabel):
    """放不下就在最後面用「…」，不會把視窗撐寬。"""

    def __init__(self):
        super().__init__()
        self.full = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def set_full(self, s):
        self.full = s
        self.setToolTip(s)
        self.setMaximumWidth(self.fontMetrics().horizontalAdvance(s) + 12)      # 按鈕緊接在字後面
        self._fit()

    def _fit(self):
        super().setText(self.fontMetrics().elidedText(self.full, Qt.ElideRight, max(20, self.width() - 4)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()


def _btn(text, fn, gold=False, tip=""):
    b = QPushButton(text)
    b.setObjectName("guidegold" if gold else "guidebtn")
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    b.clicked.connect(lambda _=False: fn())
    if tip:
        b.setToolTip(tip)
    return b


class GuideCard(QFrame):
    """步驟卡／全部技巧（暫時放在素材區，不擋預覽和時間軸）。"""

    def __init__(self, guide):
        super().__init__()
        self.g = guide
        self.setObjectName("guidecard")
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 10, 10, 10)
        v.setSpacing(6)
        h = QHBoxLayout()
        self.title = QLabel()
        self.title.setObjectName("guidetitle")
        self.title.setWordWrap(True)
        h.addWidget(self.title, 1)
        self.b_close = _btn("✕", guide.close_card, tip="回到素材區")
        h.addWidget(self.b_close, 0, Qt.AlignTop)
        v.addLayout(h)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        v.addWidget(self.scroll, 1)
        self.foot = QHBoxLayout()
        self.foot.setSpacing(8)
        v.addLayout(self.foot)
        self.key = None
        self.step_btns = []

    def _body(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(0)
        return w, v

    def _clear_foot(self):
        while self.foot.count():
            it = self.foot.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()

    @staticmethod
    def _line():
        ln = QFrame()
        ln.setObjectName("guideline")
        ln.setFixedHeight(1)
        return ln

    def show_trick(self, t: Trick):
        app = self.g.app
        y = self.scroll.verticalScrollBar().value() if self.key == t.key else 0
        self.key = t.key
        self.title.setText("技巧：" + t.title)
        w, v = self._body()
        intro = QLabel(t.intro)
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        v.addWidget(intro)
        v.addSpacing(6)
        self.step_btns = []
        left = 0
        busy = self.g.running
        for i, s in enumerate(t.steps):
            v.addWidget(self._line())
            row = QHBoxLayout()
            row.setContentsMargins(0, 7, 0, 7)
            row.setSpacing(10)
            num = QLabel(str(i + 1))
            num.setObjectName("guidenum")
            num.setAlignment(Qt.AlignCenter)
            d = int(self.fontMetrics().height() * 1.35)
            num.setFixedSize(d, d)
            num.setStyleSheet(f"border-radius: {d // 2}px;")
            row.addWidget(num, 0, Qt.AlignVCenter)
            col = QVBoxLayout()
            col.setSpacing(1)
            a, b = QLabel(s.title), QLabel(s.why)
            a.setObjectName("guidestep")
            b.setObjectName("muted")
            for l in (a, b):
                l.setWordWrap(True)
                col.addWidget(l)
            row.addLayout(col, 1)
            if s.act is not None:
                dn = self.g.step_done(s)
                bt = _btn("✓ 不用改" if self.g._fine_key(s) in self.g.fine else "✓ 做好了" if dn else "帶我去" if s.go else "做這步", lambda s=s: self.g.do_step(s))
                bt.setEnabled(not dn and not busy)
                left += (not dn and s.done is not None and not s.go)
                bt.setMinimumWidth(self.fontMetrics().horizontalAdvance("✓ 做好了") + 28)
                self.step_btns.append(bt)
                row.addWidget(bt, 0, Qt.AlignVCenter)
            v.addLayout(row)
        v.addWidget(self._line())
        v.addStretch(1)
        self.scroll.setWidget(w)
        self.scroll.verticalScrollBar().setValue(y)
        self._clear_foot()
        # 「一起做」只給每一步都能自己做完、而且看得出做完沒有的（二選一的不給）
        n = len([s for s in t.steps if s.act is not None and not s.go and s.done is not None])
        self.b_all = None
        if n >= 2 and n == len(t.steps) and t.key != "wrongway":
            self.b_all = _btn(f"{'零一兩三四五'[n] if n < 6 else n}步一起做", lambda: self.g.do_all(t), gold=True)
            self.b_all.setEnabled(left > 0 and not busy)
            self.foot.addWidget(self.b_all, 1)
        self.foot.addWidget(_btn("換一個技巧", self.g.next_card), 1)
        self.foot.addWidget(_btn("這個不用再教", lambda: self.g.learned(t.key)), 1)
        app.library.updateGeometry()

    def show_list(self):
        self.key = ""
        self.title.setText("全部技巧")
        w, v = self._body()
        fits = {t.key for t in self.g.fitting(all_=True)}
        known = self.g.state["learned"]
        self.step_btns = []
        for c in CATS:
            lab = QLabel(c)
            lab.setObjectName("h3")
            v.addWidget(lab)
            for t in [t for t in TRICKS if t.cat == c]:
                b = _btn(t.title + ("　（現在適合）" if t.key in fits else "") + ("　✓ 學會了" if t.key in known else ""),
                         lambda t=t: self.show_trick(t), tip=t.line)
                b.setObjectName("guiderow")
                self.step_btns.append(b)
                v.addWidget(b)
            v.addSpacing(6)
        v.addStretch(1)
        self.scroll.setWidget(w)
        self._clear_foot()
        self.foot.addWidget(_btn("現在適合的技巧", self.g.show_now), 1)
        self.foot.addWidget(_btn("全部重新教", self.g.reset, tip="提醒和學會的技巧都重新開始"), 1)


# ================================================================ 主控
class Guide(QObject):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        try:
            st = json.loads(app.qs.value("guide_state", "{}") or "{}")
        except Exception:
            st = {}
        self.state = {"seen": dict(st.get("seen", {})), "learned": list(st.get("learned", []))}
        self.until = 0.0             # 一般訊息顯示到什麼時候
        self.sig = None
        self.ctx = {}                # 哪一種情況最近才變（選取、分頁、右邊、畫面）
        self.hint = ""
        self.hint_t0 = 0.0
        self.cur = ""                # 下面那一行正在講的技巧
        self.running = False
        self.fine = set()            # 看過了、不用改的步驟（例如照片都很正）
        self.last_kind = ""
        self.card = None
        self.timer = QTimer(self, interval=700, timeout=self.tick)
        self.timer.start()

    # ------------------------------------------------ 介面（下面一行）
    def build_bar(self, status) -> tuple:
        """回傳 (左邊：訊息和指引輪流, 右邊：開關)。"""
        self.stack = QStackedWidget()
        self.stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.stack.addWidget(status)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        self.tag = QLabel("技巧")
        self.tag.setObjectName("gold_note")
        self.text = LineLabel()
        self.b_teach = _btn("教我怎麼做", self.teach, gold=True)
        self.b_next = _btn("下一個", self.next_line)
        h.addWidget(self.tag)
        h.addWidget(self.text, 100)
        h.addWidget(self.b_teach)
        h.addWidget(self.b_next)
        h.addStretch(1)
        self.stack.addWidget(row)
        sw = QWidget()
        s = QHBoxLayout(sw)
        s.setContentsMargins(6, 0, 0, 0)
        s.setSpacing(8)
        s.addWidget(QLabel("使用指引"))
        self.switch = Switch()
        self.switch.setToolTip("一次關閉或打開全部指引（提醒、技巧、步驟卡）")
        self.switch.setChecked(self.on)
        self.switch.clicked.connect(lambda v: self.set_on(v))
        self.sw_text = QLabel("開" if self.on else "關")
        s.addWidget(self.switch)
        s.addWidget(self.sw_text)
        return self.stack, sw

    @property
    def on(self) -> bool:
        return bool(getattr(self.app.cfg, "guide", True))

    def set_on(self, on: bool):
        """全部指引的總開關（右下角、說明選單、設定都走這裡），下次開還記得。"""
        self.app.cfg.guide = bool(on)
        self.app.qs.setValue("settings", self.app.settings_json())
        self.sync()
        if not on:
            self.close_card()
            self.app.say("使用指引全部關閉了。想再看，按右下角的開關，或「說明」選單")
        else:
            self.until = 0.0
        self.tick(force=True)
        self.app.props.refresh()

    def sync(self):
        self.switch.setChecked(self.on)
        self.sw_text.setText("開" if self.on else "關")

    def save(self):
        self.app.qs.setValue("guide_state", json.dumps(self.state, ensure_ascii=False))

    def said(self, kind):
        """主視窗說了一句話：先顯示它，過幾秒才換回指引。"""
        self.until = time.time() + HOLD.get(kind, 5)
        self.last_kind = kind
        if getattr(self, "stack", None) is not None:
            self.stack.setCurrentIndex(0)

    # ------------------------------------------------ 挑要說什麼
    def _signature(self):
        a = self.app
        start = a.start_page_open()
        tab = a.library.tab_pages[a.library.stack.currentIndex()].name if a.library.stack.currentIndex() < len(
            a.library.tab_pages) else ""
        return {"sel": (tuple(a.sel), a.sel_trans if hasattr(a, "sel_trans") else "", a.sel_gap), "tab": tab,
                "right": a.right_mode, "view": (a.p.mode, a.export_page_open(), start), "rev": a.p_rev}

    def _hint_for(self, what) -> str:
        a = self.app
        if what == "view":
            if a.start_page_open():
                return "start"
            if a.export_page_open():
                return "export"
            return "audiomode" if a.p.mode == "audio" else ""
        if what == "tab":
            k = "tab" + self.sig["tab"]
            return k if k in HINTS else ("drop" if a.p.media and not a.p.clips else "")
        if what == "right":
            return a.right_mode if a.right_mode in ("subs", "mixer", "wizard", "settings", "assistant") else ""
        if what == "sel":
            if getattr(a, "sel_trans", ""):
                return "trans"
            if a.sel_gap:
                return "gap"
            cs = [c for c in (a.p.clip(i) for i in a.sel) if c]
            if len(cs) > 1:
                return "multi"
            if cs:
                c = cs[0]
                return "scene" if c.scene not in ("", "無") else c.kind if c.kind in HINTS else ""
        return ""

    def fitting(self, all_=False) -> list:
        """現在適合的技巧（簡單的在前面；學會的不列）。"""
        if self.app.p.mode != "video":
            return []
        f = Facts(self.app)
        out = []
        for t in TRICKS:
            if not all_ and t.key in self.state["learned"]:
                continue
            try:
                if not t.when(f):
                    continue
                todo = [s for s in t.steps if s.done is not None]
                if todo and len(todo) == len([s for s in t.steps if s.act is not None and not s.go]) \
                        and all(self.step_done(s) for s in todo):
                    continue                             # 能做的都做好了，不用再提
            except Exception:
                continue
            out.append(t)
        return sorted(out, key=lambda t: t.level)

    def tick(self, force=False):
        a = self.app
        if getattr(self, "stack", None) is None:
            return
        now = time.time()
        if not self.on:
            self.stack.setCurrentIndex(0)
            return
        s = self._signature()
        changed = [k for k in s if self.sig is None or s[k] != self.sig[k]]
        first = self.sig is None
        self.sig = s
        if changed or force:
            if not self.running and self.card is not None and self.card.key and "rev" in changed and self.card_open():
                self.card.show_trick(TRICK[self.card.key])        # 自己做好的那一步也會打勾
            hint = ""
            for k in ("view", "right", "sel", "tab"):
                if k in changed or (first and k == "view"):
                    hint = self._hint_for(k)
                    if hint:
                        break
            if not hint and not a.p.clips and a.p.mode == "video":
                hint = self._hint_for("view") or ("drop" if a.p.media else "empty")
            moved = [k for k in changed if k != "rev"]
            if hint and hint != self.hint and self.state["seen"].get(hint, 0) < SEEN_MAX:
                self.hint, self.hint_t0 = hint, 0.0
            elif moved and not hint:
                self.hint = ""
        if a.jobs.busy() or now < self.until:
            self.stack.setCurrentIndex(0)
            return
        if self.hint:
            if not self.hint_t0:
                self.hint_t0 = now
                self.state["seen"][self.hint] = self.state["seen"].get(self.hint, 0) + 1
                self.save()
            if now - self.hint_t0 < HINT_SECS or not a.p.clips:
                return self._put("提醒", HINTS[self.hint])
            self.hint = ""
        fit = [] if a.export_page_open() or a.start_page_open() else self._fit_cached()
        if not fit:
            self.cur = ""
            self.stack.setCurrentIndex(0)
            return
        if self.cur not in [t.key for t in fit]:
            self.cur = fit[0].key
        self._put("技巧", TRICK[self.cur].line, True, len(fit) > 1)

    def _fit_cached(self):
        """內容沒變就不用重算。"""
        k = (self.app.p_rev, id(self.app.p), len(self.state["learned"]))
        if getattr(self, "_fk", None) != k:
            self._fk, self._fv = k, self.fitting()
        return self._fv

    def _put(self, tag, text, teach=False, more=False):
        self.b_teach.ensurePolished()
        self.stack.setMinimumHeight(max(self.stack.minimumHeight(), self.b_teach.sizeHint().height()))     # 高度固定，畫面不會跳
        self.tag.setText(tag)
        if self.text.full != text:
            self.text.set_full(text)
        self.b_teach.setVisible(teach)
        self.b_next.setVisible(more)
        self.stack.setCurrentIndex(1)

    def next_line(self):
        self.hint = ""
        ks = [t.key for t in self.fitting()]
        if ks:
            self.cur = ks[(ks.index(self.cur) + 1) % len(ks)] if self.cur in ks else ks[0]
        self.until = 0.0
        self.tick()

    # ------------------------------------------------ 步驟卡
    def _card(self) -> GuideCard:
        if self.card is None:
            self.card = GuideCard(self)
            self.app.library.stack.addWidget(self.card)
        return self.card

    def card_open(self) -> bool:
        return self.card is not None and self.app.library.stack.currentWidget() is self.card

    def _open(self):
        a = self.app
        a.close_start_page()
        if a.export_page_open():
            a.close_export_page()
        if a.right_mode in ("subs", "wizard"):
            a.show_right("props")
        a.library.show()
        a.library.stack.setCurrentWidget(self._card())

    def teach(self):
        fit = self.fitting()
        t = TRICK.get(self.cur) or (fit[0] if fit else None)
        if t is None:
            return self.show_all()
        self._card().show_trick(t)
        self._open()

    def show_now(self):
        """說明選單「現在適合的技巧」（指引關著也能看）。"""
        fit = self.fitting() or self.fitting(all_=True)
        if not fit:
            self.app.say("放進照片影片以後，這裡會教你適合的技巧", "")
            return self.show_all()
        self.cur = fit[0].key
        self.teach()

    def show_all(self):
        self._card().show_list()
        self._open()

    def next_card(self):
        fit = self.fitting() or TRICKS
        ks = [t.key for t in fit]
        k = self.card.key
        self.cur = ks[(ks.index(k) + 1) % len(ks)] if k in ks else ks[0]
        self.card.show_trick(TRICK[self.cur])

    def learned(self, key):
        if key not in self.state["learned"]:
            self.state["learned"].append(key)
            self.save()
        fit = self.fitting()
        if fit:
            self.cur = fit[0].key
            self.card.show_trick(fit[0])
        else:
            self.close_card()
        self.app.say("好，這個技巧不再提醒。想複習：「說明」選單 → 全部技巧", "ok")

    def reset(self):
        self.state = {"seen": {}, "learned": []}
        self.save()
        self._fk = None
        self.card.show_list()
        self.app.say("提醒和技巧都重新開始", "ok")

    def close_card(self):
        if self.card_open():
            lib = self.app.library
            lib.stack.setCurrentIndex(max(0, lib.group.checkedId()))

    # ------------------------------------------------ 做
    def _fine_key(self, s):
        return (self.app.proj_token, len(self.app.p.clips), s.title)

    def step_done(self, s: Step) -> bool:
        if self._fine_key(s) in self.fine:
            return True
        try:
            return bool(s.done and s.done(self.app))
        except Exception:
            return False

    def _run(self, s: Step):
        a = self.app
        old = list(a.sel)
        if s.sel != "keep":
            f = Facts(a)
            a.sel = {"main": [c.id for c in f.main if c.kind in ("photo", "video")][:1],
                     "audible": [c.id for c in f.videos if not c.mute] + [c.id for c in f.voice]}.get(s.sel, [])
        before = list(a.sel)
        try:
            getattr(a, s.act)() if isinstance(s.act, str) else s.act(a)
        finally:
            if a.sel == before and s.sel != "keep":      # 功能沒有自己選東西 → 選取回到原本的
                a.sel = [i for i in old if a.p.clip(i)]
                if a.right_mode == "props":
                    a.refresh_props()
            a.timeline.viewport().update()

    def do_step(self, s: Step):
        if self.running or self.step_done(s):
            return
        was = (self.app.p.to_json(), list(self.app.sel))
        self.last_kind = ""
        self._run(s)
        self._after(s, was)

    def _after(self, s=None, was=None):
        """做完（可能在背景做）→ 重新打勾；檢查過沒東西要改的也打勾。"""
        if self.app.jobs.busy():
            QTimer.singleShot(150, lambda: self._after(s, was))
            return
        if s is not None and not s.go and self.last_kind == "ok" and s.act not in ("make_cover", "save_my_template") \
                and was == (self.app.p.to_json(), list(self.app.sel)):
            self.fine.add(self._fine_key(s))
        if self.card is not None and self.card.key:
            self.card.show_trick(TRICK[self.card.key])

    def do_all(self, t: Trick):
        """一步一步做完（有的在背景算），合成一次復原。"""
        if self.running:
            return
        a = self.app
        todo = [s for s in t.steps if s.act is not None and not s.go]
        st = {"i": 0, "bad": False}
        a.checkpoint()
        base = a.hist.undo_stack[-1]                     # 做之前的樣子：最後只留這一個復原點
        self.running = True

        def fin(ok, _msg):
            st["bad"] = st["bad"] or not ok
        a.jobs.finished.connect(fin)

        def go():
            if a.jobs.busy():
                return QTimer.singleShot(120, go)
            if st["bad"] or st["i"] >= len(todo):
                a.jobs.finished.disconnect(fin)
                self.running = False
                us = a.hist.undo_stack
                if base in us:
                    del us[us.index(base) + 1:]
                ok = [s.title for s in todo if self.step_done(s)]
                if not st["bad"] and ok:
                    a.say(f"做好了：{'、'.join(ok)}（不喜歡按 Ctrl+Z，一次全部改回）", "ok")
                self._after()
                return
            s = todo[st["i"]]
            st["i"] += 1
            if not self.step_done(s):
                try:
                    self._run(s)
                except Exception as ex:
                    a.say(f"{s.title}：{ex}", "error")
                    st["bad"] = True
            QTimer.singleShot(0, go)
        self.card.show_trick(t)
        go()
