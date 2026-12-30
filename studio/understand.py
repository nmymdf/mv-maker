"""看懂整支影片（v6.3）：剪片助手動手以前，先知道全部的事，再決定幫哪裡、或不用幫。

Archie 12/30：「要全面的了解，不是片面的去處理；很多會本末倒置、畫蛇添足。」以前助手只看得到檔名和秒數。
‧ look_all（背景、只讀複本）：每張畫面的內容、人臉、毛病、日期地點；影片有沒有人說話；音樂的副歌；字幕、收尾。
‧ Mind：想做成什麼、做過什麼、他說過不要什麼（跟著專案走）。
‧ View.ideas：真的有根據的建議（理由是程式量到的，不是 AI 編的）；沒有根據就沒有建議。
‧ fine()：他說要做，但其實已經好了 → 照實說，不亂動。
‧ text()：把以上整理成一段給本機 AI 看。全部在這台電腦裡，不會送出去。"""
from __future__ import annotations

import os
import re
import threading
import time
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, QTimer, Signal

from . import checkup

MUST, NICE = 3, 2               # 建議的份量：真的有問題／做了會更好
TALK_MIN = 0.25                 # 影片裡有人說話的時間超過這個比例 = 說話的影片


@dataclass
class Idea:
    fn: str                     # assistant.FN 的名字
    why: str                    # 程式看到的事實
    who: list = field(default_factory=list)
    level: int = NICE


@dataclass
class View:
    sig: str = ""
    rows: dict = field(default_factory=dict)        # 片段 id → {"what","faces","date","place","talk","bad":[…]}
    finds: list = field(default_factory=list)       # checkup.Finding
    chorus: list = field(default_factory=list)      # 副歌在時間軸上的 (開始, 結束)
    beats: list = field(default_factory=list)       # 時間軸上的拍子
    kind: str = ""                                  # 看起來像哪一種影片（猜的）

    def find(self, key):
        return next((f for f in self.finds if f.key == key), None)


# ================================================================ 看（背景執行緒，只讀）
_MEMO: dict = {}


def _once(key, fn):
    if key not in _MEMO:
        while len(_MEMO) > 5000:
            _MEMO.pop(next(iter(_MEMO)))
        _MEMO[key] = fn()
    return _MEMO[key]


def talk_ratio(path, a, d) -> float:
    """這一段有多少時間有人說話（faster-whisper 附的小模型，不用下載、不用網路；最多聽 60 秒）。"""
    def go():
        try:
            from faster_whisper.vad import VadOptions, get_speech_timestamps
            from .audio import load_pcm
            n = min(60.0, max(0.5, d))
            y = load_pcm(path, 16000, True, a, n)
            if y is None or len(y) < 8000:
                return 0.0
            ts = get_speech_timestamps(y, VadOptions(min_silence_duration_ms=400))
            return min(1.0, sum(t["end"] - t["start"] for t in ts) / len(y))
        except Exception:
            return 0.0
    return _once(("talk", path, round(a, 1), round(d, 1)), go)


def about(path, kind="photo") -> dict:
    """一個檔案是什麼：內容大類（有「看照片」的模型才有）、幾張臉、哪一天、哪裡。"""
    def go():
        out = {"what": "", "faces": 0, "date": None, "place": ""}
        try:
            if kind == "photo":
                import numpy as np
                from PIL import Image, ImageOps
                from mvmaker.autopick import detect_faces
                from .places import place_of
                from .tpl2 import exif_time
                with Image.open(path) as im:
                    im = ImageOps.exif_transpose(im).convert("RGB")
                    im.thumbnail((640, 640))
                    out["faces"] = len(detect_faces(np.asarray(im)))
                out["date"], out["place"] = exif_time(path), place_of(path) or ""
            from . import smartfilter
            if smartfilter.has_model():
                t = smartfilter.topic(path)
                out["what"] = "" if t == "其他" else t
        except Exception:
            pass
        if not out["what"] and out["faces"]:
            out["what"] = "人物"
        return out
    from . import smartfilter
    try:
        m = os.path.getmtime(path)
    except OSError:
        return {"what": "", "faces": 0, "date": None, "place": ""}
    return _once(("about", path, m, smartfilter.has_model()), go)


_BAD = {"light": "太暗或逆光", "color": "顏色偏掉", "haze": "霧霧的", "noise": "顆粒多", "tilt": "拍歪", "bars": "有黑邊", "face": "頭被切到",
        "ratio": "方向不合被切掉很多", "blur": "拍糊", "expo": "全黑或全白", "dup": "跟前面重複"}
_KINDS = [("生日", "生日|慶生|大壽|歲快樂|壽星"), ("婚禮", "婚禮|結婚|新郎|新娘|喜宴"), ("孩子成長", "寶寶|成長|滿月|週歲|幼兒園|畢業"),
          ("家庭聚會", "團圓|聚餐|聚會|全家|圍爐|過年|除夕"), ("旅遊", "旅行|旅遊|之旅|日遊|出國|環島|自由行"), ("歌詞 MV", "MV|主唱|作詞|作曲"), ("工作專案", "工程|專案|簡報|公司|會議|工地")]


def look_all(p, skip=None, progress=lambda f: None, cancelled=lambda: False) -> View:
    """把專案複本從頭看到尾。改過的才重看，第二次很快。"""
    v = View()
    main = p.main_track()
    vis = [c for c in p.clips if c.kind in ("photo", "video") and c.path]
    for i, c in enumerate(vis):
        if cancelled():
            return v
        progress(0.4 * i / max(1, len(vis)))
        r = dict(about(c.path, c.kind))
        r["bad"] = []
        r["talk"] = talk_ratio(c.path, c.src_in, c.src_span()) if c.kind == "video" and not c.mute and c.volume > 0.05 and os.path.exists(c.path) else 0.0
        v.rows[c.id] = r
    v.finds = checkup.scan(p, skip, lambda f: progress(0.4 + 0.5 * f), cancelled)
    for f in v.finds:
        for k, ids in (f.data.get("by") or {f.key: f.ids}).items():
            for i in ids:
                if i in v.rows and k in _BAD:
                    v.rows[i]["bad"].append(_BAD[k])
    for c in checkup.music_clips(p):
        if cancelled():
            return v
        try:
            from .music import analyze
            m = analyze(c.path)
            at = lambda t: c.start + (t - c.src_in) / max(0.01, c.speed)
            v.beats += [round(at(b), 3) for b in m.beats if c.start <= at(b) <= c.end]
            for a, b, name, *_ in m.sections:
                x, y = max(c.start, at(a)), min(c.end, at(b))
                if name == "副歌" and y - x > 2:
                    v.chorus.append((round(x, 1), round(y, 1)))
        except Exception:
            pass
    mine = [c for c in vis if main and c.track == main.id]
    tot = sum(c.dur for c in mine) or 1.0
    words = " ".join([p.name if p.name != "未命名專案" else ""] + [c.text for c in p.clips if c.kind in ("text", "card") and c.text]
                     + [os.path.splitext(os.path.basename(c.path))[0] + " " + os.path.basename(os.path.dirname(c.path)) for c in vis])
    if sum(c.dur * v.rows[c.id]["talk"] for c in mine) / tot > TALK_MIN:
        v.kind = "有人說話的影片"
    else:
        v.kind = next((k for k, rx in _KINDS if re.search(rx, words)), "")
        if not v.kind and len({v.rows[c.id]["place"] for c in mine} - {""}) >= 2:
            v.kind = "旅遊"
    progress(1.0)
    return v


# ================================================================ 記得這個人要什麼
class Mind:
    """這支影片的來龍去脈。goal 存在專案檔裡；其他的換專案就重新開始。"""

    def __init__(self, app):
        self.app, self.token = app, None
        self._new()

    def _new(self):
        self.token = self.app.proj_token
        self._goal = getattr(self.app.p, "goal", "") or ""
        self.no: dict = {}          # 功能 → 說過幾次不要、改回
        self.log: list = []         # 最近說的話和結果

    def here(self):
        if self.token != self.app.proj_token:
            self._new()
        return self

    @property
    def goal(self) -> str:
        self.here()
        if self._goal and self.app.p.goal != self._goal:
            self.app.p.goal = self._goal            # 復原影片時，想做成什麼不會跟著忘記
        return self._goal

    @goal.setter
    def goal(self, t):
        self.here()
        self._goal = self.app.p.goal = (t or "").strip()[:40]

    def note(self, q, what):
        self.here().log = (self.log + [(re.sub(r"\s+", " ", q or "")[:30], what)])[-4:]

    def refuse(self, names):
        for n in names:
            self.here().no[n] = self.no.get(n, 0) + 1

    def want(self, names):
        for n in names:
            self.here().no.pop(n, None)


# ================================================================ 判斷：哪裡真的需要幫忙
def _first(cs, k=3):
    return cs[:k]


def _show(app, ids) -> str:
    from .guide import Facts
    s = [c.id for c in Facts(app).main]
    n = [s.index(i) + 1 for i in ids if i in s]
    return ("第 " + "、".join(map(str, n[:6])) + (" 張等" if len(n) > 6 else " 張")) if n else f"{len(ids)} 段"


def off_beat(app, v: View) -> tuple:
    """(沒有對到拍子的接點數, 全部接點數)"""
    from .guide import Facts
    s = [c.start for c in Facts(app).seams]
    if len(v.beats) < 4 or not s:
        return 0, 0
    s = [t for t in s if v.beats[0] <= t <= v.beats[-1]]
    return sum(min(abs(t - b) for b in v.beats) > 0.12 for t in s), len(s)


def ideas(app, v: View) -> list:
    """有根據的建議，重要的在前面。已經做過、他說過不要、跟這種影片不合的都不列。"""
    from . import assistant as S
    from .guide import Facts
    f, m, out = Facts(app), app.mind.here(), []
    if not app.p.clips:
        return [Idea("排上時間軸", f"{len(app.p.media)} 個素材還沒放進影片", level=MUST)] if app.p.media else []
    add = lambda fn, why, who=(), level=NICE: out.append(Idea(fn, why, list(who), level))
    talk = v.kind == "有人說話的影片"
    lt = v.find("light")
    if lt:
        by = lt.data.get("by", {})
        if len(by) >= 2:
            add("一鍵 AI 修圖", "；".join(f"{_show(app, ids)}{_BAD[k]}" for k, ids in by.items()), lt.ids, MUST)
        else:
            k, ids = next(iter(by.items()))
            add({"light": "AI 補光", "color": "AI 白平衡", "haze": "AI 去霧", "noise": "AI 降噪"}[k], f"{_show(app, ids)}{_BAD[k]}", ids, MUST)
    for key, fn in (("face", "對準人臉"), ("ratio", "模糊背景"), ("tilt", "拍歪轉正"), ("bars", "裁掉黑邊")):
        if x := v.find(key):
            add(fn, f"{_show(app, x.ids)}{_BAD[key]}", x.ids, MUST)
    if x := v.find("silent"):
        add("產生配樂", "整支影片沒有聲音", level=MUST)
    elif not f.music and not talk and len(f.pics) >= 3:
        add("產生配樂", "還沒有音樂")
    if x := v.find("long"):
        add("歌長配影片", x.title, level=MUST)
    if v.find("duck"):
        add("說話清楚", "說話時音樂沒有變小聲", level=MUST)
    if x := v.find("loud"):
        add("音量統一", x.title, x.ids, MUST)
    if x := v.find("safe"):
        add("直式字躲開按鈕", x.title, x.ids, MUST)
    if x := v.find("dup"):
        add("找重複的", f"{_show(app, x.ids)}跟前面的幾乎一樣")
    if x := v.find("blur"):
        add("找拍糊的", f"{_show(app, x.ids)}拍糊了")
    if talk and not f.subs:
        add("語音轉字幕", "影片裡有人說話，還沒有字幕")
    if not f.made:                                          # 範本、自動做好的影片：不挑剔它的安排
        if len(f.still()) >= 3 and len(f.still()) >= len(f.photos) * 0.6:
            add("照片動起來", f"{len(f.still())} 張照片都不會動")
        if len(f.seams) >= 3 and not f.trans and not talk:
            add("AI 配轉場", f"{len(f.seams)} 個換畫面的地方都沒有轉場")
        ds = [v.rows.get(c.id, {}).get("date") for c in f.photos]
        ds = [d for d in ds if d]
        if len(ds) >= 4 and len(ds) == len(f.pics) and sum(a > b for a, b in zip(ds, ds[1:])) >= 1 and f.main and len(f.main) == len(f.pics):
            add("照拍攝時間排", "照片沒有照拍的時間排")
        bad, n = off_beat(app, v)
        if n >= 4 and bad / n > 0.6 and not talk and not f.voice:
            add("剪接點對拍", f"{n} 個換畫面的地方有 {bad} 個沒在拍子上")
        if any(c.dur > 15 and v.rows.get(c.id, {}).get("talk", 0) < 0.1 for c in f.videos):
            cs = [c.id for c in f.videos if c.dur > 15 and v.rows.get(c.id, {}).get("talk", 0) < 0.1]
            add("剪出精華", f"{_show(app, cs)}影片很長，又沒有人說話", cs)
    if v.find("end"):
        add("開頭淡入、結尾淡出", "結尾會突然停掉")
    good = []
    for x in sorted(out, key=lambda x: -x.level):
        if m.no.get(x.fn) or x.fn not in S.FN:
            continue
        if not S.blocked(app, S.Call(S.FN[x.fn], x.who)):
            good.append(x)
    return good


CHECK = {"AI 補光", "AI 白平衡", "AI 去霧", "AI 降噪", "拍歪轉正", "裁掉黑邊", "對準人臉", "模糊背景", "找重複的", "找拍糊的", "AI 配轉場", "產生配樂", "歌長配影片",
         "剪接點對拍", "說話清楚", "音量統一", "開頭淡入、結尾淡出", "語音轉字幕"}      # 做以前要先看過整支影片，才知道需不需要的
_ALT = {"AI 補光": "亮一點"}


def fine(app, call, v: View) -> tuple:
    """他要做的事其實已經好了：(照實說的話, 換一個可以做的功能名稱或空)；真的需要做就回 ("", "")。
    他指定了哪一張、或指定數字和字，就照他說的做，不囉嗦。"""
    from .guide import Facts
    n, f = call.fn.name, Facts(app)
    if call.who or not f.main:
        return "", ""
    lt = (v.find("light").data.get("by", {}) if v.find("light") else {})
    k = {"AI 補光": "light", "AI 白平衡": "color", "AI 去霧": "haze", "AI 降噪": "noise"}.get(n)
    word = {"light": "太暗或逆光的", "color": "顏色偏掉的", "haze": "霧霧的", "noise": "顆粒多的"}
    seen = f"{len(f.pics)} 段畫面都看過了"
    if k and f.pics and not lt.get(k):
        return f"{seen}，沒有找到{word[k]}", _ALT.get(n, "")
    k = {"拍歪轉正": "tilt", "裁掉黑邊": "bars", "對準人臉": "face", "模糊背景": "ratio", "找重複的": "dup", "找拍糊的": "blur"}.get(n)
    if k and f.pics and not v.find(k) and not (n == "模糊背景" and f.wrong_way()):
        return f"{seen}，沒有{ {'tilt': '拍歪的', 'bars': '有黑邊的', 'face': '頭被切到的', 'ratio': '方向不合的', 'dup': '重複的', 'blur': '拍糊的'}[k]}", ""
    if n == "AI 配轉場" and f.seams and len(f.trans) == len(f.seams):
        return f"{len(f.seams)} 個換畫面的地方都已經有轉場了，重配會把現在的換掉", ""
    if n == "產生配樂" and f.music:
        nm = os.path.splitext(os.path.basename(f.music[0].path or ""))[0][:16]
        return f"已經有音樂「{nm}」了，再做一首只會放在左邊的清單", ""
    if n == "歌長配影片" and f.music and not v.find("long"):
        return "音樂和影片已經一起結束了", ""
    if n == "剪接點對拍" and v.beats:
        bad, k = off_beat(app, v)
        if k and bad == 0:
            return f"{k} 個換畫面的地方都已經在拍子上了", ""
    if n == "說話清楚" and not v.find("duck"):
        if not f.voice and not any(r["talk"] > 0.1 for r in v.rows.values()):
            return "沒有聽到有人說話，音樂不用讓開", "音樂小聲一點"
    if n == "音量統一" and not v.find("loud"):
        return "每一段聲音差不多大，沒有忽大忽小", ""
    if n == "開頭淡入、結尾淡出" and f.main[0].anim_in == "淡入" and f.main[-1].anim_out == "淡出":
        return "開頭和結尾已經會慢慢出現、慢慢結束了", ""
    if n == "語音轉字幕" and f.subs:
        return f"已經有 {len(f.subs)} 句字幕了", ""
    return "", ""


def stage(app, v: View) -> str:
    from .guide import Facts
    f = Facts(app)
    if not app.p.media and not app.p.clips:
        return "還沒有素材"
    if not app.p.clips:
        return "素材還沒排進影片"
    have = [n for n, ok in (("音樂", f.music), ("標題", f.titles or f.cards), ("轉場", f.trans), ("照片會動", f.photos and len(f.still()) < len(f.photos) * 0.4),
                            ("字幕", f.subs), ("收尾", not v.find("end"))) if ok]
    lack = [n for n, no in (("音樂", not f.music), ("標題", not f.titles and not f.cards), ("轉場", len(f.seams) >= 2 and not f.trans), ("收尾", v.find("end"))) if no]
    w = "自動做好的" if f.made else "剛排好" if len(have) <= 1 else "差不多完成" if not lack else "剪到一半"
    return w + (f"；有：{'、'.join(have)}" if have else "") + (f"；沒有：{'、'.join(lack)}" if lack else "")


def text(app, v: View) -> str:
    """給本機 AI 看的「整支影片」。長影片只列重點，不超過大約 1,200 個字。"""
    from .checkup import mmss
    from .guide import Facts
    f, p, m = Facts(app), app.p, app.mind.here()
    L = [f"影片：{p.ratio}，{p.duration():.0f} 秒，照片 {len(f.photos)}、影片 {len(f.videos)}",
         "想做成：" + (m.goal or (f"他沒說，看起來是{v.kind}" if v.kind else "他還沒說")), "進度：" + stage(app, v)]
    if f.music:
        c = f.music[0]
        L.append(f"音樂：{os.path.splitext(os.path.basename(c.path or c.name))[0][:16]} {mmss(c.start)}到{mmss(f.mus_end)}"
                 + ("，副歌 " + "、".join(f"{mmss(a)}到{mmss(b)}" for a, b in v.chorus[:3]) if v.chorus else ""))
    if f.titles:
        L.append("標題：" + "／".join(c.text.strip().replace("\n", " ")[:14] for c in f.titles[:3]))
    if f.subs:
        L.append(f"字幕 {len(f.subs)} 句：" + "／".join(c.text.strip().replace("\n", " ")[:12] for c in f.subs[:5]))
    if f.seams:
        L.append(f"轉場：{len(f.seams)} 個接點有 {len(f.trans)} 個")
    if m.no:
        L.append("他說過不要：" + "、".join(m.no))
    if m.log:
        L.append("剛才：" + "；".join(f"他說「{q}」，{w}" for q, w in m.log))
    big = len(f.main) > 24
    for i, c in enumerate(f.main[:60], 1):
        r = v.rows.get(c.id, {})
        nm = os.path.splitext(os.path.basename(c.path or c.scene or c.name or c.text or ""))[0][:12]
        d = r.get("date")
        bits = [r.get("what", ""), f"{r['faces']} 張臉" if r.get("faces") else "", f"{d.month}/{d.day}" if d else "", r.get("place", ""),
                "有人說話" if r.get("talk", 0) > 0.1 else "", "、".join(r.get("bad", []))]
        if big and not r.get("bad") and c.id not in app.sel and i > 12:
            continue
        L.append(f"{i} {nm} {'影片' if c.kind == 'video' else '照片' if c.kind == 'photo' else '字卡'}{c.dur:.0f}秒"
                 + "".join("，" + b for b in bits if b) + ("（選到）" if c.id in app.sel else ""))
    if big:
        L.append(f"（共 {len(f.main)} 段，其他的沒有問題，沒有列出來）")
    x = ideas(app, v)
    # 只給事實、不給功能名稱：把建議的功能列給它看，它會不管人家說什麼都順手加上去（12/30 考過）
    L.append("現況：" + ("；".join(i.why for i in x[:8]) if x else "沒有毛病，現在這樣很好" + ("（他說過不要的不算）" if m.no else "")))
    return "\n".join(L)


# ================================================================ 背景看片
class Watcher(QObject):
    """影片改過、手停下來以後，在背景把整支看一遍；播放、匯出、忙的時候不看。"""
    _done = Signal(object)
    _step = Signal(int)

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.view: View | None = None
        self.busy = False
        self.percent = 0
        self._stop = False
        self.wait: list = []
        self._done.connect(self._end)
        self._step.connect(lambda n: setattr(self, "percent", n))
        self.sig0, self.t0 = "", time.time()
        self.timer = QTimer(self, interval=3000, timeout=self._tick)
        if not os.environ.get("AV_SMOKE"):
            self.timer.start()

    def sig(self) -> str:
        a = self.app
        return f"{a.proj_token}|{id(a.p)}|{a.p_rev}|{len(a.p.clips)}|{a.p.ratio}"

    def fresh(self) -> View | None:
        return self.view if self.view is not None and self.view.sig == self.sig() else None

    def need(self, fn):
        """看完整支影片後呼叫 fn(View)；已經看過就馬上呼叫。"""
        v = self.fresh()
        if v is not None:
            return fn(v)
        self.wait.append(fn)
        self.start()

    def forget(self):
        self.wait.clear()

    def start(self):
        if self.busy:
            return
        a = self.app
        cs = a.p.clips
        skip = {"fixed": {c.id for c in cs if any(getattr(c, m, None) not in (None, ()) for m, _, _ in a.AUTOFIX_STEPS)},
                "level": {c.id for c in cs if getattr(c, "_level", None)}, "safe": {c.id for c in cs if getattr(c, "_safe", None)}}
        snap, sig = a.p.copy(), self.sig()
        self.busy, self.percent, self._stop = True, 0, False

        def run():
            try:
                v = look_all(snap, skip, lambda f: self._step.emit(int(f * 100)), lambda: self._stop)
            except Exception as ex:
                print("看整支影片", type(ex).__name__, ex)
                v = View()
            v.sig = "" if self._stop else sig
            try:
                self._done.emit(v)
            except RuntimeError:                              # 程式關掉了
                pass
        threading.Thread(target=run, daemon=True).start()

    def _end(self, v):
        self.busy = False
        if v.sig and v.sig == self.sig():
            self.view = v
            fs, self.wait = self.wait, []
            for fn in fs:
                fn(v)
        elif self.wait:                                       # 看的時候又改過：再看一次（看過的有記住，很快）
            QTimer.singleShot(50, self.start)

    def _tick(self):
        a = self.app
        if a.jobs.busy() or a.playing or a.export_page_open():
            if self.busy and not self.wait:
                self._stop = True
            return
        s = self.sig()
        if s != self.sig0:
            self.sig0, self.t0 = s, time.time()
        want = a.right_mode == "assistant" or a.guide.on
        if want and a.p.clips and not self.busy and time.time() - self.t0 > (3 if a.right_mode == "assistant" else 15) and self.fresh() is None:
            self.start()

    def stop(self):
        self._stop = True
        self.timer.stop()
