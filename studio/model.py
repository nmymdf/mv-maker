"""影音工坊的專案資料：軌道、片段、各種屬性、復原重做。"""
from __future__ import annotations

import copy
import json
import os
import uuid
from dataclasses import dataclass, field, asdict, fields

VERSION = "6.2.0"
APP_NAME = "影音工坊"

RATIOS = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1), "4:3": (4, 3), "3:4": (3, 4), "21:9": (21, 9)}
RESOLUTIONS = {"480p": 480, "720p": 720, "1080p": 1080, "1440p": 1440, "4K": 2160}
FPS_CHOICES = [24, 25, 30, 50, 60]


def new_id() -> str:
    return uuid.uuid4().hex[:10]


def canvas_size(ratio: str, short_side: int) -> tuple[int, int]:
    a, b = RATIOS.get(ratio, (16, 9))
    if a >= b:
        h = short_side
        w = int(round(h * a / b / 2)) * 2
    else:
        w = short_side
        h = int(round(w * b / a / 2)) * 2
    return w, h


@dataclass
class Keyframe:
    t: float                  # 片段內的秒數
    x: float = 0.0
    y: float = 0.0
    scale: float = 1.0
    rotation: float = 0.0
    opacity: float = 1.0


@dataclass
class Clip:
    kind: str                         # video / photo / audio / text / color
    track: str
    start: float                      # 在時間軸上的開始秒數
    dur: float                        # 在時間軸上的長度
    path: str = ""
    id: str = field(default_factory=new_id)
    name: str = ""
    src_in: float = 0.0               # 從原始檔第幾秒開始
    src_len: float = 0.0              # 原始檔總長（0 = 不限，例如照片）
    # 速度
    speed: float = 1.0
    reverse: bool = False
    freeze: bool = False              # 定格畫面
    # 音訊
    volume: float = 1.0               # 0~3（1 = 原音量）
    mute: bool = False
    fade_in: float = 0.0
    fade_out: float = 0.0
    pitch: float = 0.0                # 半音
    denoise: bool = False
    voice: str = "原聲"               # 變聲
    eq: str = "無"                    # v5.2 等化器（audio.EQS）
    deflicker: bool = False           # v5.2 影片去閃爍
    matte: str = "無"                 # v5.2 軌道遮罩（engine.MATTES）
    # 畫面
    x: float = 0.0                    # 位移（畫面寬高的比例，0 = 置中）
    y: float = 0.0
    scale: float = 1.0
    rotation: float = 0.0
    opacity: float = 1.0
    flip_h: bool = False
    flip_v: bool = False
    fit: str = "填滿"                 # 填滿 / 完整顯示 / 原尺寸
    crop_l: float = 0.0
    crop_t: float = 0.0
    crop_r: float = 0.0
    crop_b: float = 0.0
    blend: str = "一般"
    keyframes: list = field(default_factory=list)
    motion: str = "無"                # 動態效果（慢慢放大…）
    motion_amount: float = 0.15
    # 調色與濾鏡
    filter: str = "無"
    filter_amount: float = 1.0
    brightness: float = 0.0           # -1~1
    contrast: float = 0.0
    saturation: float = 0.0
    temperature: float = 0.0
    tint: float = 0.0
    highlights: float = 0.0
    shadows: float = 0.0
    sharpen: float = 0.0              # 0~1
    pdenoise: float = 0.0             # 畫面降噪 0~1（v4.6 AI 降噪；聲音降噪是 denoise）
    blur: float = 0.0                 # 0~1
    vignette: float = 0.0             # 0~1
    grain: float = 0.0
    # 特效
    effect: str = "無"
    chroma: bool = False
    chroma_color: str = "#00FF00"
    chroma_tol: float = 0.35
    bg_remove: bool = False
    stabilized: str = ""              # 防手震後的檔案
    mosaic: bool = False
    face_mosaic: str = "無"           # AI 人臉馬賽克：無 / 馬賽克 / 模糊（臉的位置記在 face_track）
    face_track: list = field(default_factory=list)   # [[來源秒, [[左, 上, 寬, 高], …]], …]（0~1，整張畫面的比例）
    mask: str = "無"                  # 遮罩形狀
    mask_size: float = 0.8            # 遮罩大小（0~1.5）
    mask_feather: float = 0.15        # 邊緣羽化
    mask_invert: bool = False
    # 轉場（進場）
    trans: str = "無"
    trans_dur: float = 0.6
    trans_at: float = 0.0             # v5.6 轉場有多少比例在接縫前面：0＝下一段開頭（舊專案）、0.5＝正中間、1＝上一段結尾
    # 文字
    text: str = ""
    font: str = ""
    font_size: int = 72
    color: str = "#FFFFFF"
    stroke_color: str = "#000000"
    stroke_w: float = 0.06            # 字高的比例
    shadow: bool = True
    box: bool = False
    box_color: str = "#000000"
    box_opacity: float = 0.5
    bold: bool = False
    italic: bool = False
    align: str = "置中"
    line_space: float = 1.25
    letter_space: float = 0.0
    text_in: str = "淡入"
    text_out: str = "淡出"
    text_style: str = ""
    glow: str = ""                    # 光暈顏色（空白 = 沒有）
    # 色塊
    fill_color: str = "#000000"
    # 標記
    color_label: str = ""
    linked: str = ""                  # 分離音訊時，連結的片段 id
    group: str = ""                   # 群組編號（同一組一起選、一起移動）
    # ---- v0.3
    speed_curve: list = field(default_factory=list)   # [[位置0~1, 速度倍數], …]；空 = 固定速度
    curve_name: str = "無"
    vol_points: list = field(default_factory=list)    # 音量曲線 [[片段內秒數, 音量0~2], …]
    anim_in: str = "無"               # 影片 / 照片 / 貼圖的進場動畫
    anim_out: str = "無"
    curves: dict = field(default_factory=dict)        # 調色曲線 {"rgb":[[x,y],…], "r":…, "g":…, "b":…}（0~1）
    hsl: dict = field(default_factory=dict)           # {"紅":[色相,飽和,明度], …}（-1~1）
    wheels: dict = field(default_factory=dict)        # {"暗部":[x,y,亮度], "中間調":…, "亮部":…}
    lut: str = ""                     # LUT 名稱或 .cube 檔
    lut_amount: float = 1.0
    match: dict = field(default_factory=dict)         # 色彩比對參數
    beauty_smooth: float = 0.0        # 磨皮 0~1
    beauty_white: float = 0.0         # 美白 0~1
    sky: str = ""                     # 天空替換（圖片路徑或內建名稱）
    smooth_slow: bool = False         # 光流慢動作
    enhanced: str = ""                # AI 畫質增強後的檔案
    denoise_ai: bool = False          # AI 強力降噪
    words: list = field(default_factory=list)         # 逐字時間 [[片段內秒數, 第幾個字], …]
    hl_color: str = "#E8B84A"         # 卡拉OK / 逐字跳色的顏色
    text_loop: str = "無"             # 文字循環動畫
    elem: str = ""                    # 元素名稱（kind=element）
    card: str = ""                    # 字卡名稱（kind=card）
    accent: str = ""                  # 元素 / 字卡的主色（空白 = 預設）
    auto: str = ""                    # "範本" = 風格範本自動加上的片頭片尾/元素（換範本時會先拿掉）
    motion_blur: float = 0.0          # 動態模糊強度（0 = 關；關鍵影格動很快時拉出殘影）
    photo3d: str = "無"               # AI 3D 照片（3D推近 / 3D拉遠 / 3D左右 …）
    photo3d_amount: float = 1.0
    person_fx: str = "無"             # AI 人物特效（描邊 / 霓虹 / 背景黑白 …）
    person_color: str = "#FFFFFF"
    # ---- v3.0 招牌鏡頭（signature.py）
    sig: str = "無"                   # 字在人物後面 / 定格人物介紹 / 拍立得掉落 / 雜誌封面 / 手機畫面框 / 分屏卡點 / 人物分身 / 寬銀幕開場
    sig_text: str = ""                # 招牌鏡頭上的字（空白 = 預設字）
    sig_t: float = 0.45               # 定格的位置（片段長度的比例）
    sig_n: int = 3                    # 分屏卡點的分格數
    # ---- v3.2 爆款場景（scenes.py）：一個片段用好幾張素材排出整個畫面
    scene: str = "無"                 # 照片牆滾動 / 九宮格卡點 / 相機取景框 / 日記本 / VHS 錄影帶 / 今昔對比 …
    scene_media: list = field(default_factory=list)   # 場景用的素材（照片、影片）
    scene_text: str = ""              # 場景上的字（用 | 分段）
    scene_beat: float = 0.5           # 一拍幾秒（跟著音樂換張）
    scene_faces: list = field(default_factory=list)   # 每個素材的人臉位置 [x, y]（0~1，裁切時對準）
    # ---- v5.9 剪開後動作接續：兩半還接在一起時，動態、進出場、場景當成同一段繼續（joint_of 判斷）
    part: list = field(default_factory=list)          # [從原本那一段的第幾秒開始, 原本那一段多長]
    joint_in: str = ""                # 前半段的片段 id
    joint_out: str = ""               # 後半段的片段 id

    @property
    def end(self) -> float:
        return self.start + self.dur

    def src_span(self) -> float:
        """這段在原始檔裡用掉幾秒（考慮速度與速度曲線）"""
        if self.speed_curve:
            from .speed import curve_avg
            return self.dur * self.speed * curve_avg(self.speed_curve)
        return self.dur * self.speed

    def is_visual(self) -> bool:
        return self.kind in ("video", "photo", "text", "color", "adjust", "element", "card")

    def has_audio(self) -> bool:
        return self.kind in ("video", "audio")


@dataclass
class Track:
    kind: str                     # video / audio / text
    name: str
    id: str = field(default_factory=new_id)
    hidden: bool = False
    muted: bool = False
    locked: bool = False
    solo: bool = False
    duck: bool = False            # 有旁白/人聲時自動降低這軌的音量
    volume: float = 1.0
    pan: float = 0.0              # v5.5 混音台：-1 全左～1 全右
    height: int = 64


@dataclass
class Marker:
    t: float
    label: str = ""
    color: str = "#E8B84A"


@dataclass
class Project:
    name: str = "未命名專案"
    ratio: str = "16:9"
    resolution: str = "1080p"
    fps: int = 30
    bg_color: str = "#000000"
    tracks: list[Track] = field(default_factory=list)   # 上面的影片軌疊在下面的上面
    clips: list[Clip] = field(default_factory=list)
    markers: list[Marker] = field(default_factory=list)
    media: list[str] = field(default_factory=list)      # 素材庫
    mode: str = "video"           # video / audio（只剪音樂）
    master_volume: float = 1.0
    master_pan: float = 0.0       # v5.5 混音台：總音量的左右
    limiter: bool = True          # v5.5 總音量太大自動壓住，不破音
    note: str = ""                # 專案說明（Claude 做的專案會寫做法、用了哪些素材）
    goal: str = ""                # v6.3 這支影片想做成什麼（剪片助手聽到的；存在專案檔裡）
    made_by: str = ""             # "Claude" = Claude 在對話裡做的
    chapter_bar: bool = False     # v5.2 匯出時畫章節進度條（只在匯出用的複本打開）
    path: str = ""

    # ---------------------------------------------------------- 建立
    @staticmethod
    def new(ratio="16:9") -> "Project":
        p = Project(ratio=ratio)
        p.tracks = [Track("text", "字幕"), Track("video", "影片 2"), Track("video", "影片 1"),
                    Track("audio", "音樂"), Track("audio", "旁白")]
        p.tracks[3].duck = True
        return p

    def size(self, short_side: int | None = None) -> tuple[int, int]:
        return canvas_size(self.ratio, short_side or RESOLUTIONS.get(self.resolution, 1080))

    # ---------------------------------------------------------- 查詢
    def track(self, tid: str) -> Track | None:
        return next((t for t in self.tracks if t.id == tid), None)

    def clip(self, cid: str) -> Clip | None:
        return next((c for c in self.clips if c.id == cid), None)

    def track_clips(self, tid: str) -> list[Clip]:
        return sorted([c for c in self.clips if c.track == tid], key=lambda c: c.start)

    def duration(self) -> float:
        return max((c.end for c in self.clips), default=0.0)

    def track_index(self, tid: str) -> int:
        for i, t in enumerate(self.tracks):
            if t.id == tid:
                return i
        return -1

    def visual_order(self) -> list[Track]:
        """由下往上畫：清單最後面的影片軌最先畫，文字軌最後畫。"""
        vids = [t for t in self.tracks if t.kind == "video"]
        texts = [t for t in self.tracks if t.kind == "text"]
        return list(reversed(vids)) + list(reversed(texts))

    def prev_adjacent(self, c: Clip, gap: float = 0.08) -> Clip | None:
        best = None
        for o in self.clips:
            if o.track == c.track and o.id != c.id and abs(o.end - c.start) <= gap:
                best = o
        return best

    def trans_span(self, c: Clip) -> tuple[float, float] | None:
        """轉場從第幾秒到第幾秒（沒有轉場回 None）。前面沒有接著另一段時，一律從這一段開頭開始。"""
        if not c.trans or c.trans == "無":
            return None
        d = max(0.05, c.trans_dur)
        at = max(0.0, min(1.0, c.trans_at))
        if at > 0:
            prev = self.prev_adjacent(c)
            if prev is None:
                at = 0.0
            else:
                pre = min(at * d, prev.dur)
                return c.start - pre, c.start + (1 - at) * d
        return c.start, c.start + d

    def free_at(self, tid: str, start: float, dur: float, ignore: set | None = None) -> bool:
        ignore = ignore or set()
        for c in self.clips:
            if c.track == tid and c.id not in ignore and c.start < start + dur - 1e-6 and start < c.end - 1e-6:
                return False
        return True

    def first_track(self, kind: str) -> Track:
        for t in reversed(self.tracks) if kind == "video" else self.tracks:
            if t.kind == kind:
                return t
        t = Track(kind, {"video": "影片", "audio": "音訊", "text": "文字"}[kind] + " 1")
        self.tracks.append(t)
        return t

    def subtitle_track(self) -> Track:
        """字幕軌：名稱叫「字幕」的文字軌（沒有就用第一條文字軌）。"""
        for t in self.tracks:
            if t.kind == "text" and t.name == "字幕":
                return t
        return self.first_track("text")

    def add_track(self, kind: str) -> Track:
        n = sum(1 for t in self.tracks if t.kind == kind) + 1
        t = Track(kind, {"video": "影片", "audio": "音訊", "text": "文字"}[kind] + f" {n}")
        if kind == "text":
            self.tracks.insert(0, t)
        elif kind == "video":
            i = next((k for k, tt in enumerate(self.tracks) if tt.kind == "video"), len(self.tracks))
            self.tracks.insert(i, t)
        else:
            self.tracks.append(t)
        return t

    def main_track(self) -> Track:
        """主軌：最下面那條影片軌（磁吸主軌）。"""
        return self.first_track("video")

    def pack_track(self, tid: str, order_ids: list | None = None):
        """磁吸：把這一軌的片段從 0 秒開始一個接一個排好，中間沒有空隙。"""
        cs = self.track_clips(tid)
        if order_ids:
            pos = {cid: i for i, cid in enumerate(order_ids)}
            cs.sort(key=lambda c: pos.get(c.id, 1e9))
        t = 0.0
        moved = {}
        for c in cs:
            if abs(c.start - t) > 1e-4:
                moved[c.id] = t - c.start
            c.start = round(t, 3)
            t = c.end
        # 連結的音訊跟著移動
        for c in self.clips:
            if c.linked and c.linked in moved and c.track != tid:
                c.start = round(max(0.0, c.start + moved[c.linked]), 3)
        return moved

    def find_free_track(self, kind: str, start: float, dur: float, prefer: str | None = None) -> Track:
        cand = [t for t in self.tracks if t.kind == kind]
        if prefer:
            pt = self.track(prefer)
            if pt and pt.kind == kind:
                cand = [pt] + [t for t in cand if t.id != prefer]
        if kind == "video":
            cand = sorted(cand, key=lambda t: -self.track_index(t.id)) if not prefer else cand
        for t in cand:
            if not t.locked and self.free_at(t.id, start, dur):
                return t
        return self.add_track(kind)

    # ---------------------------------------------------------- 存檔
    def to_dict(self) -> dict:
        d = asdict(self)
        d["app"] = APP_NAME
        d["version"] = VERSION
        return d

    def to_json(self, base: str | None = None) -> str:
        """base = 專案檔所在資料夾：裡面的檔案存成 "./相對路徑"（資料夾搬家、換磁碟機都打得開）。"""
        d = self.to_dict()
        if base:
            d = _rel_paths(d, os.path.abspath(base))
            d.pop("path", None)
        return json.dumps(d, ensure_ascii=False, indent=1)

    @staticmethod
    def from_dict(d: dict) -> "Project":
        p = Project()
        for f in fields(Project):
            if f.name in d and f.name not in ("tracks", "clips", "markers"):
                setattr(p, f.name, d[f.name])
        p.tracks = [_load(Track, t) for t in d.get("tracks", [])]
        p.clips = [_load(Clip, c) for c in d.get("clips", [])]
        p.markers = [_load(Marker, m) for m in d.get("markers", [])]
        return p

    @staticmethod
    def from_json(text: str, base: str | None = None) -> "Project":
        d = json.loads(text)
        if base:
            d = _abs_paths(d, os.path.abspath(base))
        return Project.from_dict(d)

    def copy(self) -> "Project":
        return copy.deepcopy(self)


def _load(cls, d: dict):
    names = {f.name for f in fields(cls)}
    obj = cls(**{k: v for k, v in d.items() if k in names})
    return obj


class History:
    """復原 / 重做：每次修改前存一份快照。"""

    def __init__(self, limit=200):
        self.undo_stack: list[str] = []
        self.redo_stack: list[str] = []
        self.limit = limit

    def push(self, project: Project):
        snap = project.to_json()
        if self.undo_stack and self.undo_stack[-1] == snap:
            return
        self.undo_stack.append(snap)
        if len(self.undo_stack) > self.limit:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def undo(self, project: Project) -> Project | None:
        now = project.to_json()
        while self.undo_stack and self.undo_stack[-1] == now:      # 跟現在一模一樣的復原點（按了但沒改到東西）跳過，不然按 Ctrl+Z 沒反應
            self.undo_stack.pop()
        if not self.undo_stack:
            return None
        self.redo_stack.append(now)
        return Project.from_json(self.undo_stack.pop())

    def redo(self, project: Project) -> Project | None:
        if not self.redo_stack:
            return None
        self.undo_stack.append(project.to_json())
        return Project.from_json(self.redo_stack.pop())


# ---------------------------------------------------------------- 編輯動作
def _line_at(pts, t):
    """折線（[[時間, 值], …] 已排序）在 t 的值。"""
    if t <= pts[0][0]:
        return pts[0][1]
    for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
        if t0 <= t <= t1:
            return v0 + (v1 - v0) * (t - t0) / max(1e-6, t1 - t0)
    return pts[-1][1]


def _split_keyframes(c: Clip, at: float):
    """關鍵影格在 at 秒分成左右兩邊：剪開的地方各補一個影格，動作才會接得起來（以前剪開畫面會跳一下）。"""
    kfs = sorted(c.keyframes, key=lambda k: k["t"])
    left = [k for k in kfs if k["t"] <= at + 1e-3]
    right = [dict(k, t=round(k["t"] - at, 3)) for k in kfs if k["t"] > at + 1e-3]
    if not right or not left:                 # 剪在所有影格的後面 / 前面：那一邊不會動
        return left, right
    if at - left[-1]["t"] < 2e-3:
        return left, [dict(left[-1], t=0.0)] + right
    mid = {k: round(v, 5) for k, v in interp_keyframes(c, at).items()}
    a = left[-1]
    # 一段動作切成兩段：各記住自己是原本快慢曲線的哪一段（part），速度完全接得上
    nx = next(k["t"] for k in kfs if k["t"] > at + 1e-3)
    u0, u1 = a.get("part") or (0.0, 1.0)
    um = u0 + (u1 - u0) * (at - a["t"]) / max(1e-6, nx - a["t"])
    cut = dict(a, **mid, t=round(at, 3))
    cut.pop("part", None)
    left = left[:-1] + [dict(a, part=[u0, round(um, 5)]), cut]
    return left, [dict(cut, t=0.0, part=[round(um, 5), u1])] + right


JOINT_SAME = ("kind", "path", "track", "motion", "photo3d", "text", "scene", "card", "elem", "effect")


def joint_of(p: Project, c: Clip):
    """這一段是剪開來的、而且前半／後半還接在旁邊 → (前面接著, 後面接著)。內容被改成不一樣就算各自獨立。"""
    def ok(o, end):
        return o is not None and end and all(getattr(o, k) == getattr(c, k) for k in JOINT_SAME)
    a = p.clip(c.joint_in) if c.joint_in else None
    b = p.clip(c.joint_out) if c.joint_out else None
    return (ok(a, a is not None and abs(a.end - c.start) < 0.02),
            ok(b, b is not None and abs(b.start - c.end) < 0.02))


def partner_of(p: Project, c: Clip) -> Clip | None:
    """分離出去的聲音（或它的影片）：還跟這一段對齊（同時開始、一樣長）才算。"""
    o = p.clip(c.linked) if c.linked else None
    return o if o and o.track != c.track and abs(o.start - c.start) < 0.01 and abs(o.dur - c.dur) < 0.01 else None


def starts_of(p: Project) -> dict:
    return {c.id: c.start for c in p.clips}


def follow_links(p: Project, before: dict):
    """影片被移動之後，分離出去的聲音跟著移一樣多（自己已經移動過的不再動）。before = 移動前的 starts_of(p)。"""
    for a in p.clips:
        v = p.clip(a.linked) if a.linked and a.kind == "audio" else None
        if v is None or v.kind != "video" or v.id not in before or a.id not in before:
            continue
        dv, da = v.start - before[v.id], a.start - before[a.id]
        if abs(dv) > 1e-6 and abs(da) < 1e-6:
            a.start = round(max(0.0, a.start + dv), 3)


def unstack_audio(p: Project) -> int:
    """跟著影片移動的聲音如果疊到同一軌別的聲音，換到空的音訊軌（不然兩段重疊、下面那段點不到）。回傳換了幾段。"""
    n = 0
    for t in [t for t in p.tracks if t.kind == "audio" and not t.locked]:
        cs = p.track_clips(t.id)
        end, last = -1.0, None
        for c in cs:
            if last is not None and c.start < end - 0.02:
                mv = c if (c.linked or hasattr(c, "_remix_of")) else (last if last.linked or hasattr(last, "_remix_of") else None)
                if mv is not None:
                    mv.track = ""
                    mv.track = p.find_free_track("audio", mv.start, mv.dur).id
                    n += 1
                    if mv is c:
                        continue
            end, last = max(end, c.end), c
    return n


def retime_clip(p: Project, c: Clip, nd: float, scale=False):
    """片段長度改成 nd 秒：後面本來緊接著的片段跟著移（有空白就先用空白），不會疊在一起；分離的聲音一起。
    scale=True（改速度）：關鍵影格、音量線的時間照比例縮放。"""
    before, part = starts_of(p), partner_of(p, c)
    old_end, old_dur = c.end, max(1e-6, c.dur)
    nd = round(max(0.04, nd), 3)
    for x in [c] + ([part] if part else []):
        x.dur = nd
        if scale:
            k = nd / old_dur
            x.keyframes = [dict(q, t=round(q["t"] * k, 3)) for q in x.keyframes]
            x.vol_points = [[round(q[0] * k, 3), q[1]] for q in x.vol_points]
            x.part = [round(v * k, 4) for v in x.part]
    later = [x for x in p.track_clips(c.track) if x.id != c.id and x.start >= old_end - 0.02]
    if later:
        gap, delta = later[0].start - old_end, nd - old_dur
        shift = delta if gap < 0.02 else max(0.0, delta - gap)
        for x in later:
            x.start = round(max(0.0, x.start + shift), 3)
        follow_links(p, before)


def split_clip(p: Project, c: Clip, t: float) -> Clip | None:
    """在時間 t 把片段剪成兩段，回傳右邊那段。"""
    if not (c.start + 0.05 < t < c.end - 0.05):
        return None
    right = copy.deepcopy(c)
    right.id = new_id()
    left_dur = t - c.start
    right.start = t
    right.dur = c.end - t
    total = c.dur
    if c.kind in ("video", "audio") and not c.freeze:
        if c.speed_curve:
            from .speed import src_offset, split_curve
            off = src_offset(c, left_dur)
            if c.reverse:
                right.src_in = c.src_in
                c.src_in = c.src_in + (c.src_span() - off)
            else:
                right.src_in = c.src_in + off
            c.speed_curve, right.speed_curve = split_curve(c.speed_curve, left_dur / total)
        elif c.reverse:
            right.src_in = c.src_in
            c.src_in = c.src_in + right.dur * c.speed
        else:
            right.src_in = c.src_in + left_dur * c.speed
    if c.vol_points:                         # 剪開的地方補一個點，音量才會接得起來
        vp = sorted([list(q) for q in c.vol_points])
        vc = round(_line_at(vp, left_dur), 4)
        c.vol_points = [q for q in vp if q[0] < left_dur - 1e-3] + [[round(left_dur, 3), vc]]
        right.vol_points = [[0.0, vc]] + [[round(q[0] - left_dur, 3), q[1]] for q in vp if q[0] > left_dur + 1e-3]
    if c.words:                              # 逐字時間：右半段前面的字算已經唱過（時間是負的），接著唱下去
        right.words = [[round(w[0] - left_dur, 3), *w[1:]] for w in c.words]
    # 兩半接在一起時當成同一段（動態、進出場、場景不會從頭再來）；其中一半刪掉、移走就各自獨立
    off, full = c.part if c.part else (0.0, total)
    c.part, right.part = [round(off, 4), round(full, 4)], [round(off + left_dur, 4), round(full, 4)]
    nxt = p.clip(c.joint_out) if c.joint_out else None
    if nxt is not None and nxt.joint_in == c.id:
        nxt.joint_in = right.id
    c.joint_out, right.joint_in = right.id, c.id
    c.dur = left_dur
    right.trans, right.trans_at = "無", 0.0
    right.fade_in = 0.0
    c.fade_out = 0.0
    # 關鍵影格分到兩邊
    if c.keyframes:
        mid = interp_keyframes(c, left_dur)
        c.keyframes, right.keyframes = _split_keyframes(c, left_dur)
        for x in (c, right):                      # 那一邊沒有影格了：停在剪開那一刻的樣子（不然會跳回沒加影格的位置）
            if not x.keyframes:
                for k, v in mid.items():
                    setattr(x, k, v)
    p.clips.append(right)
    if c.linked:
        partner = p.clip(c.linked)
        if partner and abs(partner.start - c.start) < 0.01 and abs(partner.dur - (left_dur + right.dur)) < 0.01:
            r2 = split_clip(p, partner, t)
            if r2:
                right.linked = r2.id
                r2.linked = right.id
    return right


def ripple_delete(p: Project, ids: set[str]):
    """刪除並把後面的片段往前補（分離出去、還對齊著的聲音一起刪、一起往前）。"""
    ids = set(ids)
    ids |= {o.id for c in p.clips if c.id in ids and c.kind == "video" and (o := partner_of(p, c))}
    before = starts_of(p)
    for tid in {c.track for c in p.clips if c.id in ids}:
        removed = sorted([c for c in p.clips if c.id in ids and c.track == tid], key=lambda c: c.start)
        for r in reversed(removed):
            for c in p.clips:
                if c.track == tid and c.id not in ids and c.start >= r.end - 0.02:
                    c.start = round(max(0.0, c.start - r.dur), 4)
    follow_links(p, before)
    p.clips = [c for c in p.clips if c.id not in ids]


KF_KEYS = ("x", "y", "scale", "rotation", "opacity", "blur", "brightness", "saturation", "filter_amount")
EASES = ["慢進慢出", "線性", "慢進", "慢出", "彈跳", "衝過頭再回來", "慢慢停下"]


def _ease(f, kind):
    if kind == "線性":
        return f
    if kind == "慢進":
        return f * f
    if kind == "慢出":
        return 1 - (1 - f) * (1 - f)
    if kind == "彈跳":
        import math
        return 1 - math.cos(f * math.pi * 2.5) * math.exp(-f * 5) if f < 1 else 1.0
    if kind == "衝過頭再回來":          # back-out：先超過一點再回到定位
        s = 1.70158
        g = f - 1
        return g * g * ((s + 1) * g + s) + 1
    if kind == "慢慢停下":              # 一開始快、最後很慢地停住
        return 1 - (1 - f) ** 4
    return f * f * (3 - 2 * f)


def interp_keyframes(c: Clip, lt: float) -> dict:
    """關鍵影格：依緩動方式內插（沒有就用片段本身的值）"""
    base = {k: getattr(c, k) for k in KF_KEYS}
    kfs = sorted(c.keyframes, key=lambda k: k["t"]) if c.keyframes else []
    if not kfs:
        return base
    if lt <= kfs[0]["t"]:
        return {k: kfs[0].get(k, base[k]) for k in base}
    if lt >= kfs[-1]["t"]:
        return {k: kfs[-1].get(k, base[k]) for k in base}
    for a, b in zip(kfs, kfs[1:]):
        if a["t"] <= lt <= b["t"]:
            f = (lt - a["t"]) / max(1e-6, b["t"] - a["t"])
            ez, pt = a.get("ease", "慢進慢出"), a.get("part")
            if pt:                                       # 剪開來的動作：只走原本曲線的其中一段
                e0, e1 = _ease(pt[0], ez), _ease(pt[1], ez)
                f = (_ease(pt[0] + (pt[1] - pt[0]) * f, ez) - e0) / (e1 - e0) if abs(e1 - e0) > 1e-4 else f
            else:
                f = _ease(f, ez)
            return {k: a.get(k, base[k]) + (b.get(k, base[k]) - a.get(k, base[k])) * f for k in base}
    return base


def _sym_path(o):
    """App 自己的檔案（內附字型、音效）存成名稱：換一台電腦、裝在別的地方也找得到。
    "data:fonts/x.ttf#700"、"sfx:咻短"。"""
    import re
    p = o.replace("\\", "/")
    m = re.search(r"/sfx_v\d+/\d+_(.+)\.wav$", p)
    if m:
        return "sfx:" + m.group(1)
    m = re.search(r"/data/((?:fonts|demo_photos|luts?)/.+)$", p)
    if m:
        return "data:" + m.group(1)
    return None


def _resolve_sym(o):
    if o.startswith("sfx:"):
        try:
            from .sfx import sfx_path
            return sfx_path(o[4:])
        except Exception:
            return o
    if o.startswith("data:"):
        rel, _, w = o[5:].partition("#")
        try:
            from .ai_local import data_file
            parts = rel.split("/")
            d = data_file(parts[0])
            if d:
                return os.path.join(d, *parts[1:]) + (("#" + w) if w else "")
        except Exception:
            pass
    return o


def _rel_paths(o, base):
    """把 base 底下的絕對路徑換成 "./a/b.jpg"；App 內附的檔案換成名稱。"""
    if isinstance(o, dict):
        return {k: _rel_paths(v, base) for k, v in o.items()}
    if isinstance(o, list):
        return [_rel_paths(v, base) for v in o]
    if isinstance(o, str) and len(o) > 3 and os.path.isabs(o.split("#")[0]):
        sym = _sym_path(o)
        if sym:
            return sym
        try:
            r = os.path.relpath(o, base)
        except ValueError:          # Windows 不同磁碟機
            return o
        if not r.startswith(".."):
            return "./" + r.replace("\\", "/")
    return o


def _abs_paths(o, base):
    if isinstance(o, dict):
        return {k: _abs_paths(v, base) for k, v in o.items()}
    if isinstance(o, list):
        return [_abs_paths(v, base) for v in o]
    if isinstance(o, str) and (o.startswith("./") or o.startswith(".\\")):
        return os.path.normpath(os.path.join(base, o[2:]))
    if isinstance(o, str) and (o.startswith("sfx:") or o.startswith("data:")):
        return _resolve_sym(o)
    return o
