"""影音工坊的專案資料：軌道、片段、各種屬性、復原重做。"""
from __future__ import annotations

import copy
import json
import uuid
from dataclasses import dataclass, field, asdict, fields

VERSION = "0.2.0"
APP_NAME = "影音工坊"

RATIOS = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1), "4:3": (4, 3), "3:4": (3, 4), "21:9": (21, 9)}
RESOLUTIONS = {"720p": 720, "1080p": 1080, "1440p": 1440, "4K": 2160}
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
    mask: str = "無"                  # 遮罩形狀
    mask_size: float = 0.8            # 遮罩大小（0~1.5）
    mask_feather: float = 0.15        # 邊緣羽化
    mask_invert: bool = False
    # 轉場（進場）
    trans: str = "無"
    trans_dur: float = 0.6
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

    @property
    def end(self) -> float:
        return self.start + self.dur

    def src_span(self) -> float:
        """這段在原始檔裡用掉幾秒（考慮速度）"""
        return self.dur * self.speed

    def is_visual(self) -> bool:
        return self.kind in ("video", "photo", "text", "color")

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

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=1)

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
    def from_json(text: str) -> "Project":
        return Project.from_dict(json.loads(text))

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
        if not self.undo_stack:
            return None
        self.redo_stack.append(project.to_json())
        return Project.from_json(self.undo_stack.pop())

    def redo(self, project: Project) -> Project | None:
        if not self.redo_stack:
            return None
        self.undo_stack.append(project.to_json())
        return Project.from_json(self.redo_stack.pop())


# ---------------------------------------------------------------- 編輯動作
def split_clip(p: Project, c: Clip, t: float) -> Clip | None:
    """在時間 t 把片段剪成兩段，回傳右邊那段。"""
    if not (c.start + 0.05 < t < c.end - 0.05):
        return None
    right = copy.deepcopy(c)
    right.id = new_id()
    left_dur = t - c.start
    right.start = t
    right.dur = c.end - t
    if c.kind in ("video", "audio") and not c.freeze:
        if c.reverse:
            right.src_in = c.src_in
            c.src_in = c.src_in + right.dur * c.speed
        else:
            right.src_in = c.src_in + left_dur * c.speed
    c.dur = left_dur
    right.trans = "無"
    right.fade_in = 0.0
    c.fade_out = 0.0
    # 關鍵影格分到兩邊
    if c.keyframes:
        kl = [k for k in c.keyframes if k["t"] <= left_dur]
        kr = [dict(k, t=k["t"] - left_dur) for k in c.keyframes if k["t"] > left_dur]
        c.keyframes, right.keyframes = kl, kr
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
    """刪除並把後面的片段往前補。"""
    for tid in {c.track for c in p.clips if c.id in ids}:
        removed = sorted([c for c in p.clips if c.id in ids and c.track == tid], key=lambda c: c.start)
        for r in reversed(removed):
            for c in p.clips:
                if c.track == tid and c.id not in ids and c.start >= r.end - 1e-6:
                    c.start -= r.dur
    p.clips = [c for c in p.clips if c.id not in ids]


def interp_keyframes(c: Clip, lt: float) -> dict:
    """關鍵影格：線性內插（沒有就用片段本身的值）"""
    base = {"x": c.x, "y": c.y, "scale": c.scale, "rotation": c.rotation, "opacity": c.opacity}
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
            f = f * f * (3 - 2 * f)        # 柔和
            return {k: a.get(k, base[k]) + (b.get(k, base[k]) - a.get(k, base[k])) * f for k in base}
    return base
