"""右邊的屬性面板：依選取的東西（片段 / 軌道 / 專案）列出可調整的項目，用 Excel 式表格輸入。"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPixmap, QIcon, QBrush, QFont
from PySide6.QtWidgets import QColorDialog

from mvmaker.core import parse_time
from mvmaker.ui_table import ExcelTable, Col

from . import fx, theme
from .audio import VOICES, EQS
from .model import RATIOS, RESOLUTIONS, FPS_CHOICES
from .text import TEXT_STYLES, available_fonts, font_label
from . import speed as SPEED
from . import color as COLOR
from .model import EASES
from . import textanim as TA
from . import elements as ELEM
from . import cards as CARDS
from .app_trans import POS as _POS

TRANS_POS = list(_POS)          # 上一段的結尾 / 正中間 / 下一段的開頭

COLORS = {"白色": "#FFFFFF", "黑色": "#000000", "金色": "#E8B84A", "紅色": "#E53935", "黃色": "#FFE14D",
          "橘色": "#FF8A00", "綠色": "#2FBF71", "藍色": "#2F80ED", "淡藍": "#9ED8FF", "紫色": "#8E44AD",
          "粉紅": "#FF77A8", "咖啡": "#7B5134", "灰色": "#888888", "綠幕綠": "#00FF00", "藍幕藍": "#0047BB"}
CUSTOM = "自訂顏色…"
FITS = ["填滿", "完整顯示", "模糊背景", "原尺寸"]
ALIGNS = ["置中", "靠左", "靠右"]


_MATTES = ["無", "上一軌的形狀", "上一軌的亮度", "上一軌的形狀（反過來）", "上一軌的亮度（反過來）"]


def N(lo, hi, dec=2, scale=1.0, unit=""):
    return {"lo": lo, "hi": hi, "dec": dec, "scale": scale, "unit": unit}


# (key, 名稱, 種類, 規格)
R_BASIC = [("§", "基本"), ("name", "名稱", "text"), ("start", "開始時間", "time"), ("dur", "長度", "time")]
LUT_IMPORT = "匯入 LUT 檔（.cube）…"
SKY_IMPORT = "用自己的天空照片…"
R_SPEED = [("§", "速度"), ("speed", "速度（倍）", "number", N(0.1, 10, 2)), ("curve_name", "速度曲線", "combo", list(SPEED.PRESETS)),
           ("smooth_slow", "平滑慢動作（AI 補影格）", "bool"), ("reverse", "倒轉播放", "bool"),
           ("freeze", "定格畫面", "bool"), ("src_in", "從原始檔第幾秒", "time")]
R_AUDIO = [("§", "聲音"), ("volume", "音量", "number", N(0, 300, 0, 100, "%")), ("mute", "靜音", "bool"),
           ("fade_in", "淡入（秒）", "number", N(0, 30, 1)), ("fade_out", "淡出（秒）", "number", N(0, 30, 1)),
           ("pitch", "變調（半音）", "number", N(-12, 12, 1)), ("voice", "變聲", "combo", list(VOICES)),
           ("eq", "等化器", "combo", list(EQS)),
           ("denoise", "降噪", "bool"), ("denoise_ai", "AI 人聲降噪", "bool")]
R_TRANSFORM = [("§", "畫面位置"), ("x", "左右位置", "number", N(-200, 200, 1, 100, "%")),
               ("y", "上下位置", "number", N(-200, 200, 1, 100, "%")),
               ("scale", "大小", "number", N(1, 1000, 0, 100, "%")), ("rotation", "旋轉 °", "number", N(-3600, 3600, 1)),
               ("opacity", "不透明度", "number", N(0, 100, 0, 100, "%")), ("fit", "畫面填法", "combo", FITS),
               ("flip_h", "左右翻轉", "bool"), ("flip_v", "上下翻轉", "bool"),
               ("crop_l", "裁切左", "number", N(0, 90, 0, 100, "%")), ("crop_r", "裁切右", "number", N(0, 90, 0, 100, "%")),
               ("crop_t", "裁切上", "number", N(0, 90, 0, 100, "%")), ("crop_b", "裁切下", "number", N(0, 90, 0, 100, "%")),
               ("blend", "混合模式", "combo", fx.BLENDS), ("matte", "軌道遮罩（用正上方那一軌）", "combo", _MATTES)]
R_MOTION = [("§", "動態與轉場"), ("motion", "動態效果", "combo", fx.MOTIONS),
            ("motion_amount", "動態幅度", "number", N(0, 100, 0, 100, "%")),
            ("trans", "進場轉場", "combo", fx.TRANSITIONS), ("trans_dur", "轉場長度（秒）", "number", N(0.1, 5, 1)),
            ("trans_at", "轉場放在", "combo", TRANS_POS)]
R_COLOR = [("§", "濾鏡與調色"), ("filter", "濾鏡", "combo", list(fx.FILTERS)),
           ("filter_amount", "濾鏡強度", "number", N(0, 150, 0, 100, "%")),
           ("brightness", "亮度", "number", N(-100, 100, 0, 100)), ("contrast", "對比", "number", N(-100, 100, 0, 100)),
           ("saturation", "飽和度", "number", N(-100, 100, 0, 100)), ("temperature", "色溫", "number", N(-100, 100, 0, 100)),
           ("tint", "色調", "number", N(-100, 100, 0, 100)), ("highlights", "亮部", "number", N(-100, 100, 0, 100)),
           ("shadows", "暗部", "number", N(-100, 100, 0, 100)), ("sharpen", "銳利", "number", N(0, 100, 0, 100)),
           ("pdenoise", "畫面降噪", "number", N(0, 100, 0, 100)),
           ("blur", "模糊", "number", N(0, 100, 0, 100)), ("vignette", "暗角", "number", N(0, 100, 0, 100)),
           ("grain", "顆粒", "number", N(0, 100, 0, 100))]
from .ai3d import PHOTO3D as _P3D, PERSON_FX as _PFX
from .signature import NAMES as _SIG
from .scenes import NAMES as _SCN
R_SCENE = [("§", "爆款場景"), ("scene", "場景（一段用好幾張素材）", "combo", _SCN),
           ("scene_text", "場景的字（用 | 分段）", "text")]
R_EFFECT = [("§", "招牌鏡頭"), ("sig", "招牌鏡頭", "combo", _SIG), ("sig_text", "上面的字", "text"),
            ("sig_t", "定格位置", "number", N(10, 90, 0, 100, "%")), ("sig_n", "分屏格數", "number", N(2, 6, 0, 1)),
            ("§", "AI 特效"), ("photo3d", "3D 照片（照片才有）", "combo", _P3D),
            ("photo3d_amount", "3D 強度", "number", N(0, 200, 0, 100, "%")),
            ("person_fx", "人物特效", "combo", _PFX), ("person_color", "描邊顏色", "color"),
            ("§", "特效與去背"), ("effect", "特效", "combo", fx.EFFECTS), ("chroma", "綠幕去背", "bool"),
            ("chroma_color", "去背顏色", "color"), ("chroma_tol", "去背容許度", "number", N(0, 100, 0, 100)),
            ("bg_remove", "人像去背（AI）", "bool"), ("mosaic", "馬賽克", "bool"), ("deflicker", "去閃爍（影片）", "bool"),
            ("§", "遮罩"), ("mask", "遮罩形狀", "combo", fx.MASKS), ("mask_size", "遮罩大小", "number", N(5, 150, 0, 100, "%")),
            ("mask_feather", "邊緣羽化", "number", N(0, 100, 0, 100)), ("mask_invert", "反轉遮罩", "bool")]
R_TEXT = [("§", "文字"), ("text", "文字內容", "multiline"), ("text_style", "花字樣式", "combo", ["（不套用）"] + list(TEXT_STYLES)),
          ("font", "字型", "font"), ("font_size", "字大小", "number", N(8, 400, 0)), ("color", "文字顏色", "color"),
          ("stroke_color", "外框顏色", "color"), ("stroke_w", "外框粗細", "number", N(0, 30, 0, 100)),
          ("shadow", "陰影", "bool"), ("glow", "光暈顏色", "color"), ("box", "底框", "bool"), ("box_color", "底框顏色", "color"),
          ("box_opacity", "底框不透明", "number", N(0, 100, 0, 100, "%")), ("bold", "粗體", "bool"), ("italic", "斜體", "bool"),
          ("align", "對齊", "combo", ALIGNS), ("line_space", "行距", "number", N(0.8, 3, 2)),
          ("letter_space", "字距", "number", N(-20, 100, 0, 100)),
          ("§", "文字動畫（逐字、循環）"), ("text_in", "進場動畫", "combo", TA.ALL_IN),
          ("text_out", "出場動畫", "combo", TA.ALL_OUT), ("text_loop", "循環動畫（一直動）", "combo", TA.ALL_LOOP),
          ("hl_color", "跳色顏色", "color")]
R_ANIM = [("§", "進出場動畫"), ("anim_in", "進場動畫", "combo", fx.CLIP_ANIMS_IN),
          ("anim_out", "出場動畫", "combo", fx.CLIP_ANIMS_OUT), ("kf_ease", "關鍵影格緩動", "combo", EASES),
          ("motion_blur", "動態模糊（快速移動時）", "number", N(0, 100, 0, 100))]
R_GRADE = [("§", "進階調色（曲線、HSL、色輪在「調色」分頁）"),
           ("lut", "LUT 色彩風格", "combo", ["無"] + COLOR.BUILTIN_LUTS + [LUT_IMPORT]),
           ("lut_amount", "LUT 強度", "number", N(0, 100, 0, 100, "%")),
           ("beauty_smooth", "美顏磨皮", "number", N(0, 100, 0, 100)),
           ("beauty_white", "美顏美白", "number", N(0, 100, 0, 100)),
           ("sky", "天空替換", "combo", ["無"] + COLOR.SKIES + [SKY_IMPORT])]
R_COLORCLIP = [("§", "色塊"), ("fill_color", "顏色", "color")]
R_PROJECT = [("§", "專案"), ("name", "專案名稱", "text"), ("ratio", "畫面比例", "combo", list(RATIOS)),
             ("resolution", "解析度", "combo", list(RESOLUTIONS)), ("fps", "每秒張數", "combo", [str(f) for f in FPS_CHOICES]),
             ("bg_color", "背景顏色", "color"), ("master_volume", "總音量", "number", N(0, 300, 0, 100, "%"))]
R_TRACK = [("§", "軌道"), ("name", "軌道名稱", "text"), ("hidden", "隱藏", "bool"), ("muted", "靜音", "bool"),
           ("locked", "鎖定", "bool"), ("solo", "只聽這軌", "bool"), ("volume", "軌道音量", "number", N(0, 300, 0, 100, "%")),
           ("duck", "有人聲時自動降低音量", "bool")]

def _export_rows():
    from .export import VIDEO_FORMATS, QUALITY, HW, PRESETS, BITRATES, AUDIO_BITRATES, AUDIO_ONLY
    from .audio import AUDIO_FORMATS
    return ([("§", "存檔"), ("filename", "檔名", "text"), ("folder", "保存至", "combo", []),
             ("§", "一鍵預設"), ("preset", "用途", "combo", list(PRESETS)),
             ("§", "影片"), ("fmt", "格式", "combo", list(VIDEO_FORMATS) + list(AUDIO_ONLY)),
             ("resolution", "解析度", "combo", list(RESOLUTIONS)),
             ("fps", "每秒張數", "combo", [str(f) for f in FPS_CHOICES]), ("quality", "畫質", "combo", list(QUALITY)),
             ("bitrate", "位元率", "combo", list(BITRATES)),
             ("§", "聲音"), ("abitrate", "聲音品質", "combo", list(AUDIO_BITRATES)),
             ("§", "其他"), ("hw", "顯示卡加速", "combo", list(HW)),
             ("gl", "算畫面用顯示卡", "combo", ["自動（比較快才用）", "不使用"]),
             ("chapter_bar", "章節進度條", "combo", ["不要", "加在畫面最下面"]),
             ("range", "輸出範圍", "combo", ["全部", "選取範圍（入點到出點）"]),
             ("also", "同時輸出其他比例", "combo", ["不要", "加一支直式 9:16（抖音）", "加一支方形 1:1（IG）", "直式＋方形都要",
                                              "加一支橫式 16:9（YouTube）"])],
            [("§", "存檔"), ("filename", "檔名", "text"), ("folder", "保存至", "combo", []),
             ("§", "輸出音樂"), ("afmt", "格式", "combo", list(AUDIO_FORMATS)),
             ("range", "輸出範圍", "combo", ["全部", "選取範圍（入點到出點）"])])


def _settings_rows():
    from .ai_local import WHISPER_MODELS
    return [("§", "外觀"), ("theme", "主題", "combo", ["深色", "淺色"]), ("font_size", "字體大小", "combo", ["最小", "較小", "小", "標準", "大", "特大"]),
            ("ui_zoom", "介面縮放", "combo", ["自動（依螢幕）", "跟 Windows 一樣", "70%", "80%", "90%", "110%", "125%", "150%", "175%", "200%"]),
            ("ui_scale", "時間軸高度", "combo", ["小", "標準", "大", "特大"]),
            ("preview_q", "預覽畫質", "combo", ["流暢", "標準", "清晰"]),
            ("§", "AI"), ("whisper", "語音辨識", "combo", list(WHISPER_MODELS)),
            ("net", "上網", "combo", ["每次先問我", "可以自動看有沒有新版", "全部不要上網"]),
            ("api_key", "Claude 金鑰", "text"), ("model", "Claude 模型", "text"),
            ("§", "其他"), ("autosave", "自動存檔", "bool"), ("guide", "使用指引（提醒和技巧）", "bool")]


AUDIO_KEYS = {"eq", "volume", "mute", "fade_in", "fade_out", "pitch", "voice", "denoise", "denoise_ai", "speed", "curve_name",
              "reverse", "start", "dur",
              "src_in", "freeze", "muted", "solo", "duck", "master_volume"}


def rows_for(kind: str) -> list:
    if kind == "video":
        return R_BASIC + R_SPEED + R_AUDIO + R_TRANSFORM + R_MOTION + R_ANIM + R_COLOR + R_GRADE + R_SCENE + R_EFFECT
    if kind == "photo":
        return R_BASIC + R_TRANSFORM + R_MOTION + R_ANIM + R_COLOR + R_GRADE + R_SCENE + R_EFFECT
    if kind == "adjust":
        return (R_BASIC + [("§", "調整圖層（下面所有畫面一起套用）"), ("opacity", "強度", "number", N(0, 100, 0, 100, "%")),
                           ("anim_in", "進場動畫", "combo", ["無", "淡入"]), ("anim_out", "出場動畫", "combo", ["無", "淡出"])]
                + R_COLOR + R_GRADE[:5] + [R_EFFECT[0], R_EFFECT[1]] + R_EFFECT[7:])
    if kind == "audio":
        return R_BASIC + [r for r in R_SPEED if r[0] != "freeze"] + R_AUDIO
    if kind == "text":
        return R_BASIC + R_TEXT + R_TRANSFORM[:6] + [R_MOTION[0], R_MOTION[3], R_MOTION[4], R_ANIM[0], R_ANIM[3]]
    if kind == "element":
        return (R_BASIC + [("§", "元素"), ("elem", "元素", "combo", ELEM.names()), ("accent", "顏色（空白＝預設）", "color")]
                + R_TRANSFORM[:6] + R_ANIM[:3])
    if kind == "card":
        return (R_BASIC + [("§", "字卡（片頭、片尾、人名條…）"), ("card", "字卡樣式", "combo", CARDS.names()),
                           ("text", "文字內容（一行一個欄位）", "multiline"), ("accent", "主色（空白＝預設）", "color"),
                           ("font", "字型", "font")] + R_TRANSFORM[:6])
    if kind == "color":
        return R_BASIC + R_COLORCLIP + R_TRANSFORM + R_MOTION + R_ANIM + R_EFFECT[:2] + R_EFFECT[-5:]
    if kind == "project":
        return R_PROJECT
    if kind == "track_audio":
        return R_TRACK
    if kind == "track":
        return [r for r in R_TRACK if r[0] not in ("duck", "solo", "volume", "muted")]
    if kind == "export":
        return _export_rows()[0]
    if kind == "export_audio":
        return _export_rows()[1]
    if kind == "settings":
        return _settings_rows()
    if kind == "transition":          # v4.17：點時間軸上的轉場小方塊
        return [("§", "轉場"), ("trans", "種類", "combo", fx.TRANSITIONS),
                ("trans_dur", "長度（秒）", "number", N(0.1, 5, 1)),
                ("trans_at", "放在", "combo", TRANS_POS)]
    return []


NO_HISTORY = {"export", "export_audio", "settings"}


def color_name(h: str) -> str:
    for n, v in COLORS.items():
        if v.lower() == (h or "").lower():
            return n
    if str(h).startswith("grad:"):
        return "漸層"
    return h or "（沒有）"


SCENE_PICK = "📁 選其他檔案…"


class PropTable(ExcelTable):
    def __init__(self, app):
        super().__init__([Col("label", "項目", "label", 118), Col("value", "設定", "text", stretch=True)], row_height=42)
        self.app = app
        self.kind = ""
        self.targets: list = []
        self.rows: list = []
        self.horizontalHeader().setVisible(False)
        self.setShowGrid(False)
        self._cols_cache = {}

    def set_targets(self, kind: str, targets: list):
        self.kind, self.targets = kind, targets
        self.rows = rows_for(kind)
        self._scene_rows()
        self.errors.clear()
        self.clearSpans()
        self.refresh()
        for i, r in enumerate(self.rows):
            if r[0] == "§":
                self.setSpan(i, 0, 1, 2)
        self.scrollToTop()

    def refresh(self):
        super().refresh()
        cb = getattr(self.app, "_props_refreshed", None)       # v4.18：分區畫面跟著更新
        if cb is not None:
            cb()

    def _scene_rows(self):
        """爆款場景：字的欄位顯示範例；用到的每張素材一列（選素材裡的檔案就換掉）。"""
        t = self.targets[0] if len(self.targets) == 1 else None
        if t is None or getattr(t, "scene", "無") in ("", "無"):
            return
        from .scenes import SCENES
        try:
            i = next(k for k, r in enumerate(self.rows) if r[0] == "scene_text")
        except StopIteration:
            return
        ex = SCENES.get(t.scene, (0, "", ""))[1]
        self.rows[i] = ("scene_text", f"場景的字（例：{ex}）" if ex else "場景的字（用 | 分段）", "text")
        media = list(t.scene_media or ([t.path] if t.path else []))
        extra = [(f"scene_m:{k}", f"　素材 {k + 1}", "combo", None) for k in range(len(media))]
        extra.append(("scene_m:new", "　＋ 加一張素材", "combo", None))
        self.rows[i + 1:i + 1] = extra

    def _scene_choices(self):
        from mvmaker.core import IMAGE_EXT, VIDEO_EXT
        ms = [m for m in self.app.p.media if os.path.splitext(m)[1].lower() in (IMAGE_EXT | VIDEO_EXT)]
        return ms

    # ---- 表格介面
    def focus_key(self, key):
        """選到某一列（例如裁切），讓使用者直接輸入。"""
        for i, r in enumerate(self.rows):
            if r and r[0] == key:
                self.setCurrentCell(i, 1)
                self.scrollToItem(self.item(i, 1)) if self.item(i, 1) else None
                self.setFocus()
                return True
        return False

    def row_count(self):
        return len(self.rows)

    def col_at(self, r, ci):
        if ci == 0 or r >= len(self.rows):
            return self.cols[ci]
        row = self.rows[r]
        if row[0] == "§":
            return self.cols[0]
        kind = row[2]
        key = (kind, r)
        if key not in self._cols_cache:
            k = {"number": "number", "combo": "combo", "bool": "bool", "color": "combo", "font": "combo",
                 "text": "text", "multiline": "multiline", "time": "time"}[kind]
            self._cols_cache[key] = Col("value", "設定", k, stretch=True)
        return self._cols_cache[key]

    def editable(self, r, col):
        if r >= len(self.rows) or col.key == "label":
            return False
        row = self.rows[r]
        return row[0] != "§" and row[2] not in ("bool",)

    def options_for(self, r, col):
        row = self.rows[r]
        if row[0] == "folder" and self.kind in ("export", "export_audio"):
            return self.app.export_folders()
        if str(row[0]).startswith("scene_m:"):
            names = [os.path.basename(m) for m in self._scene_choices()]
            return names + [SCENE_PICK] + (["（拿掉這張）"] if row[0] != "scene_m:new" else [])
        if row[2] == "color":
            return (["預設"] if row[0] == "accent" else []) + list(COLORS) + [CUSTOM]
        if row[2] == "font":
            return [n for n, _ in available_fonts()]
        return list(row[3]) if len(row) > 3 else []

    def _get(self, key):
        t = self.targets[0] if self.targets else None
        if t is None:
            return None
        if str(key).startswith("scene_m:"):
            if key == "scene_m:new":
                return "（點一下選）"
            media = list(t.scene_media or ([t.path] if t.path else []))
            k = int(key.split(":")[1])
            return os.path.basename(media[k]) if k < len(media) else ""
        if key == "kf_ease":
            kfs = getattr(t, "keyframes", None) or []
            return kfs[-1].get("ease", "慢進慢出") if kfs else "慢進慢出"
        if key == "lut":
            v = getattr(t, "lut", "")
            return (v if v in COLOR.BUILTIN_LUTS else "📄 " + v.replace("\\", "/").split("/")[-1]) if v else "無"
        if key == "sky":
            v = getattr(t, "sky", "")
            return (v if v in COLOR.SKIES else v.replace("\\", "/").split("/")[-1]) if v else "無"
        return getattr(t, key, None)

    def raw_text(self, r, ci):
        return str(self._get(self.rows[r][0]) or "")

    def cell_text(self, r, key):
        row = self.rows[r]
        if key == "label":
            return row[1]
        if row[0] == "§":
            return ""
        v = self._get(row[0])
        kind = row[2]
        if kind == "time":
            from mvmaker.core import fmt_time
            return fmt_time(v or 0)
        if kind == "number":
            spec = row[3]
            dv = (v or 0) * spec["scale"]
            s = f"{dv:,.{spec['dec']}f}"
            return s + spec["unit"]
        if kind == "color":
            if row[0] == "accent" and not v:
                return "預設"
            return color_name(v)
        if kind == "font":
            return font_label(v)
        if kind == "multiline":
            return (v or "").replace("\n", " / ")
        if row[0] == "api_key" and v:
            return v[:7] + "…" + v[-4:] if len(v) > 14 else "已填"
        if row[0] == "trans_at":
            from .app_trans import pos_name
            return pos_name(v or 0.0)
        if row[0] == "text_style" and not v:
            return "（不套用）"
        return "" if v is None else str(v)

    def cell_check(self, r, key):
        row = self.rows[r]
        if key == "value" and row[0] != "§" and row[2] == "bool":
            return bool(self._get(row[0]))
        return None

    def set_check(self, r, key, v):
        row = self.rows[r]
        if self.kind in NO_HISTORY:
            for t in self.targets:
                setattr(t, row[0], bool(v))
            self.app.settings_changed(row[0])
            return
        self.app.checkpoint()
        for t in self.targets:
            if hasattr(t, row[0]):
                setattr(t, row[0], bool(v))
        self.app.after_edit(audio=row[0] in AUDIO_KEYS, refresh_props=False)

    def decorate(self, r, items):
        row = self.rows[r]
        if row[0] == "§":
            it = items["label"]
            f = it.font()
            f.setBold(True)
            it.setFont(f)
            it.setForeground(QBrush(QColor(theme.C["gold"])))
            it.setBackground(QBrush(QColor(theme.C["panel3"])))
            return
        items["label"].setForeground(QBrush(QColor(theme.C["text2"])))
        if row[2] == "color":
            v = self._get(row[0]) or ""
            pm = QPixmap(18, 18)
            pm.fill(QColor(v if v.startswith("#") else "#000000"))
            items["value"].setIcon(QIcon(pm))

    def set_value(self, r, key, text):
        row = self.rows[r]
        k, kind = row[0], row[2]
        if str(k).startswith("scene_m:"):
            return self._set_scene_media(k, text)
        if k in ("fmt", "resolution", "fps", "quality", "bitrate", "abitrate") and self.kind == "export":
            # 自己改了就變成「自訂」
            for t in self.targets:
                t.preset = "自訂"
        if kind == "time":
            v = parse_time(text)
            if v is None or v < 0:
                return False
            if k == "dur" and v < 0.05:
                return False
        elif kind == "number":
            spec = row[3]
            try:
                dv = float(text.replace(spec["unit"], "").replace(",", "").strip())
            except ValueError:
                return False
            if not spec["lo"] <= dv <= spec["hi"]:
                return False
            v = dv / spec["scale"]
        elif kind == "color" and k == "accent" and text == "預設":
            v = ""
        elif kind == "color":
            if text == CUSTOM:
                QTimer.singleShot(0, lambda: self._pick_color(k))
                return True
            v = COLORS.get(text, text if text.startswith("#") else None)
            if v is None:
                return False
        elif kind == "font":
            v = dict(available_fonts()).get(text)
            if not v:
                return False
        elif k == "preset" and self.kind == "export":
            from .export import PRESETS
            if text not in PRESETS:
                return False
            for t in self.targets:
                t.preset = text
                for kk, vv in PRESETS[text].items():
                    if kk.startswith("_"):
                        continue
                    setattr(t, kk, int(vv) if kk == "fps" else vv)
            want = PRESETS[text].get("_ratio")
            if want and self.app.p.ratio != want:
                QTimer.singleShot(0, lambda: self.app.say(f"這個平台用直式 {want}：上面比例按「{want}」改成直式"
                                                          "（照片影片會自動重新排），再輸出", "warn"))
            QTimer.singleShot(0, lambda: self.app.settings_changed("preset"))
            return True
        elif k == "card":
            if text not in CARDS.CARDS:
                return False
            self.app.checkpoint()
            for t in self.targets:
                old = t.card
                if not t.text.strip() or (old in CARDS.CARDS and t.text == CARDS.sample_text(old)):
                    t.text = CARDS.sample_text(text)
                t.card = text
                t.name = text
            QTimer.singleShot(0, lambda: self.app.after_edit(audio=False, refresh_props=True))
            return True
        elif k == "elem":
            if text not in ELEM.ELEMENTS:
                return False
            self.app.checkpoint()
            for t in self.targets:
                t.elem = text
                t.name = text
            QTimer.singleShot(0, lambda: self.app.after_edit(audio=False, refresh_props=True))
            return True
        elif k == "curve_name":
            if text not in SPEED.PRESETS:
                return False
            self.app.checkpoint()
            for t in self.targets:
                if getattr(t, "kind", "") in ("video", "audio"):
                    SPEED.apply_preset(t, text)
            QTimer.singleShot(0, lambda: self.app.after_edit(audio=True, refresh_props=True))
            return True
        elif k == "kf_ease":
            if text not in EASES:
                return False
            self.app.checkpoint()
            for t in self.targets:
                for kf in getattr(t, "keyframes", []) or []:
                    kf["ease"] = text
                    kf.pop("part", None)
            QTimer.singleShot(0, lambda: self.app.after_edit())
            return True
        elif k in ("lut", "sky"):
            if text in (LUT_IMPORT, SKY_IMPORT):
                QTimer.singleShot(0, lambda: self._pick_file(k))
                return True
            v = "" if text == "無" else text
            if v and v not in COLOR.BUILTIN_LUTS + COLOR.SKIES:
                return False
            self.app.checkpoint()
            for t in self.targets:
                setattr(t, k, v)
                if k == "lut" and v and t.lut_amount <= 0:
                    t.lut_amount = 1.0
            QTimer.singleShot(0, lambda: self.app.after_edit(refresh_props=True))
            return True
        elif k == "text_style":
            self.app.checkpoint()
            st = TEXT_STYLES.get(text)
            for t in self.targets:
                if st:
                    for kk, vv in st.items():
                        if hasattr(t, kk):
                            setattr(t, kk, vv)
                    if "glow" not in st:
                        t.glow = ""
                    t.text_style = text
                else:
                    t.text_style = ""
            QTimer.singleShot(0, lambda: self.app.after_edit(refresh_props=True))
            return True
        elif k == "trans_at":
            if text not in _POS:
                return False
            v = _POS[text]
        elif k in ("fps",):
            v = int(text)
        else:
            v = text
        if k == "folder" and self.kind in ("export", "export_audio"):
            from .exportpage import FOLDER_PICK
            if text == FOLDER_PICK:
                QTimer.singleShot(0, self.app.export_pick_folder)
                return True
            if not os.path.isdir(text):
                return False                      # 資料夾不存在：標紅不存
        if k == "filename" and self.kind in ("export", "export_audio"):
            from .exportpage import BAD_CHARS
            if not text.strip() or BAD_CHARS.search(text):
                return False                      # 空的或有不能用的字：標紅不存
            v = text.strip()
        if self.kind in NO_HISTORY:
            for t in self.targets:
                setattr(t, k, v)
            QTimer.singleShot(0, lambda: self.app.settings_changed(k))
            return True
        if self.kind == "transition" and k == "trans_dur":
            from .app_trans import max_trans
            if any(v > max_trans(self.app.p, t) + 1e-6 for t in self.targets):
                return False                  # 比前後兩段長：標紅不存
        self.app.checkpoint()
        for t in self.targets:
            if not hasattr(t, k):
                continue
            cur = getattr(t, k)
            if k == "dur" and getattr(t, "kind", "") in ("video", "audio") and t.src_len and not t.freeze:
                v = min(v, (t.src_len - t.src_in) / max(0.01, t.speed))
            if k == "speed" and getattr(t, "kind", "") in ("video", "audio"):
                # 改速度：長度跟著變（原始片段長度不變），後面緊接的片段跟著移，不會疊在一起
                from .model import partner_of, retime_clip
                o = partner_of(self.app.p, t)
                nd = t.dur * t.speed / max(0.01, v)
                if o is not None:
                    o.speed = float(v)
                retime_clip(self.app.p, t, nd, scale=True)
            if k == "dur" and hasattr(t, "track"):
                from .model import retime_clip
                retime_clip(self.app.p, t, float(v))
                continue
            if k == "trans" and v not in ("", "無") and cur in ("", "無", None):
                self.app.new_trans(t, v)
                continue
            try:
                setattr(t, k, type(cur)(v) if cur is not None and not isinstance(cur, bool) else v)
            except (TypeError, ValueError):
                setattr(t, k, v)
            if k == "trans_at":
                self.app.set_trans_dur(t, t.trans_dur)
        QTimer.singleShot(0, lambda: self.app.after_edit(audio=k in AUDIO_KEYS, refresh_props=k in ("speed", "fit", "dur", "scene")
                                                     or self.kind == "transition"))
        return True

    def _set_scene_media(self, k, text):
        t = self.targets[0] if self.targets else None
        if t is None:
            return False
        if text == SCENE_PICK:
            QTimer.singleShot(0, lambda: self._pick_scene_file(k))
            return True
        media = list(t.scene_media or ([t.path] if t.path else []))
        if text == "（拿掉這張）":
            if k == "scene_m:new" or len(media) <= 1:
                return False
            path = None
        else:
            path = next((m for m in self._scene_choices() if os.path.basename(m) == text), None)
            if not path:
                return False
        self._apply_scene_media(k, path, media)
        return True

    def _apply_scene_media(self, k, path, media):
        t = self.targets[0]
        self.app.checkpoint()
        faces = list(t.scene_faces or [])
        if k == "scene_m:new":
            media.append(path)
        else:
            i = int(k.split(":")[1])
            if path is None:
                media.pop(i)
                if i < len(faces):
                    faces.pop(i)
            else:
                media[i] = path
                if i < len(faces):
                    faces[i] = []
        t.scene_media = media
        t.scene_faces = faces
        if media and not t.path:
            t.path = media[0]
        QTimer.singleShot(0, lambda: self.app.after_edit(audio=False, refresh_props=True))

    def _pick_scene_file(self, k):
        from PySide6.QtWidgets import QFileDialog
        fn, _ = QFileDialog.getOpenFileName(self, "選擇照片或影片", "",
                                            "照片影片 (*.jpg *.jpeg *.png *.webp *.heic *.mp4 *.mov *.mkv *.avi *.m4v)")
        if not fn:
            return
        t = self.targets[0]
        if fn not in self.app.p.media:
            self.app.p.media.append(fn)
            try:
                self.app.library.refresh_media()
            except Exception:
                pass
        self._apply_scene_media(k, fn, list(t.scene_media or ([t.path] if t.path else [])))

    def _pick_file(self, key):
        from PySide6.QtWidgets import QFileDialog
        if key == "lut":
            fn, _ = QFileDialog.getOpenFileName(self, "選擇 LUT 檔", "", "LUT 檔 (*.cube)")
            if fn:
                try:
                    COLOR.parse_cube(fn)
                except Exception:
                    self.app.say("看不懂這個 LUT 檔", "error")
                    return
        else:
            fn, _ = QFileDialog.getOpenFileName(self, "選擇天空照片", "", "照片 (*.jpg *.jpeg *.png *.webp *.heic)")
        if not fn:
            return
        self.app.checkpoint()
        for t in self.targets:
            setattr(t, key, fn)
            if key == "lut" and t.lut_amount <= 0:
                t.lut_amount = 1.0
        self.app.after_edit(refresh_props=True)

    def _pick_color(self, key):
        cur = self._get(key) or "#FFFFFF"
        col = QColorDialog.getColor(QColor(cur if cur.startswith("#") else "#FFFFFF"), self, "選擇顏色")
        if col.isValid():
            self.app.checkpoint()
            for t in self.targets:
                if hasattr(t, key):
                    setattr(t, key, col.name().upper())
            self.app.after_edit()
        self.refresh()
