"""影片精靈（v4.13）：選一個資料夾 → 自動看素材、分段 → 一鍵做成影片專案（不用 Claude、不用網路）。

右邊面板（show_right("wizard")）：上面 Excel 式設定表 WizardForm，下面每一段的表 SegTable（可以取消勾選），
最下面「★ 做成影片」。做影片用 app_more._pro_film(wiz=...)，跟自動成片同一套（挑範本、跟節拍、副歌放精華、統一色調）。
"""
from __future__ import annotations

import datetime
import os
from collections import Counter

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QPushButton, QFileDialog, QScrollArea, QFrame

from mvmaker.core import IMAGE_EXT, VIDEO_EXT, AUDIO_EXT
from mvmaker.ui_table import ExcelTable, Col

PICK = "📁 選資料夾…"
KINDS = ["旅遊", "家庭聚會", "生日", "婚禮", "孩子成長", "歌詞 MV", "工作專案", "活動紀錄", "其他"]
SPLITS = ["依日期和地點", "依子資料夾", "依拍攝時間", "依照片內容（AI）", "不分段"]
TOPIC = "依照片內容（AI）"
LENGTHS = ["跟音樂一樣長", "約 30 秒", "約 1 分鐘", "約 3 分鐘", "約 5 分鐘"]
RATIOS = {"16:9 橫式": "16:9", "9:16 直式": "9:16", "1:1 方形": "1:1"}
MUSICS = ["自動", "資料夾裡的音樂", "下載資料夾最新的歌", "產生配樂", "不要音樂"]
YESNO = ["要", "不要"]
# 影片種類 → (分段方式, 風格, 配樂風格)
KIND_DEFAULTS = {
    "旅遊": ("依日期和地點", "旅行 Vlog", "輕快流行"),
    "家庭聚會": ("不分段", "回憶溫馨", "溫馨木吉他"),
    "生日": ("不分段", "花俏系", "可愛童趣"),
    "婚禮": ("不分段", "婚禮浪漫", "浪漫情歌"),
    "孩子成長": ("不分段", "回憶溫馨", "可愛童趣"),
    "工作專案": ("依子資料夾", "簡約質感", "輕快流行"),
    "活動紀錄": ("依拍攝時間", "節拍卡點", "熱血搖滾"),
    "歌詞 MV": ("不分段", "自動（看歌詞）", "溫馨木吉他"),     # 歌 + 歌詞（同名 .txt）+ 照片 → 逐字卡拉OK、AI 3D、柔光轉場
    "其他": ("不分段", "自動（依音樂挑）", "輕快流行"),
}
TIME_GAP = 2 * 3600          # 「依拍攝時間」：中間隔 2 小時以上就分一段
MAX_SEGS = 12


def blank_form() -> dict:
    split, style, _m = KIND_DEFAULTS["旅遊"]
    return {"folder": "", "kind": "旅遊", "split": split, "length": "約 3 分鐘", "ratio": "16:9 橫式", "style": style,
            "music": "自動", "title": "", "seg_title": "要", "fix": "要"}


# ---------------------------------------------------------------- 看資料夾（不用 AI，很快）
def scan_folder(folder: str) -> tuple[list[str], list[str]]:
    """資料夾（含子資料夾）裡的照片影片、音樂；照資料夾和檔名排。"""
    media, music = [], []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not d.endswith("_打包"))
        for f in sorted(files, key=str.lower):
            if f.startswith("."):
                continue
            e = os.path.splitext(f)[1].lower()
            p = os.path.join(root, f)
            if e in IMAGE_EXT or e in VIDEO_EXT:
                media.append(p)
            elif e in AUDIO_EXT and not f.startswith("配樂_"):
                music.append(p)
    return media, music


def quick_info(media: list[str], folder: str, progress=None, cancelled=lambda: False) -> list[dict]:
    """每個素材：拍攝時間（照片 EXIF，沒有用檔案時間）、GPS 城市、在哪個子資料夾。"""
    from .tpl2 import _shot_time
    from .places import place_of
    out = []
    for i, m in enumerate(media):
        if cancelled():
            break
        e = os.path.splitext(m)[1].lower()
        place = None
        if e in IMAGE_EXT:
            try:
                place = place_of(m)
            except Exception:
                place = None
        rel = os.path.relpath(os.path.dirname(m), folder) if folder else "."
        out.append({"path": m, "time": _shot_time(m) or 0.0, "place": place or "",
                    "sub": "" if rel in (".", "") else rel.replace("\\", "/"),
                    "kind": "video" if e in VIDEO_EXT else "photo"})
        if progress and i % 8 == 0:
            progress((i + 1) / max(1, len(media)))
    return out


def _places(items, n=2) -> str:
    c = Counter(x["place"] for x in items if x["place"])
    return "・".join(p for p, _ in c.most_common(n))


def _day(t) -> datetime.date | None:
    return datetime.date.fromtimestamp(t) if t and t > 0 else None


def _md(d) -> str:
    return f"{d.month}/{d.day}" if d else ""


def _part_of_day(t) -> str:
    h = datetime.datetime.fromtimestamp(t).hour
    return "早上" if h < 11 else "中午" if h < 14 else "下午" if h < 18 else "晚上"


def make_segments(items: list[dict], mode: str) -> list[dict]:
    """分段。每段 {label 段名, date 日期, where 地點或資料夾, items 素材路徑, n 張數, use 要不要}。"""
    if not items:
        return []
    zh = "一二三四五六七八九十"
    if mode == "依日期和地點":
        by = {}
        for x in items:
            by.setdefault(_day(x["time"]), []).append(x)
        keys = sorted((k for k in by if k), key=lambda d: d) + ([None] if None in by else [])
        if len([k for k in keys if k]) > MAX_SEGS:            # 天數太多（例如孩子成長好幾年）：改成依月份
            by2 = {}
            for x in items:
                d = _day(x["time"])
                by2.setdefault((d.year, d.month) if d else None, []).append(x)
            ks = sorted(k for k in by2 if k) + ([None] if None in by2 else [])
            segs = [{"label": f"{k[0]}/{k[1]:02d}" if k else "日期不明", "date": f"{k[1]} 月" if k else "",
                     "where": _places(by2[k]), "items": [x["path"] for x in sorted(by2[k], key=lambda x: x["time"])]}
                    for k in ks]
        else:
            segs = []
            for i, k in enumerate(keys):
                its = sorted(by[k], key=lambda x: x["time"])
                segs.append({"label": (f"第{zh[i] if i < 10 else i + 1}天" if k else "日期不明"), "date": _md(k),
                             "where": _places(its), "items": [x["path"] for x in its]})
    elif mode == "依子資料夾":
        by = {}
        for x in items:
            by.setdefault(x["sub"], []).append(x)
        segs = []
        for k in sorted(by, key=lambda s: (s != "", s.lower())):
            its = sorted(by[k], key=lambda x: x["time"])
            d = _day(its[0]["time"])
            segs.append({"label": os.path.basename(k) if k else "（最外層）", "date": _md(d), "where": _places(its),
                         "items": [x["path"] for x in its]})
    elif mode == TOPIC:                                       # 風景篇、美食篇、人物篇…（只有一張的併到其他）
        from .smartfilter import GROUPS
        by = {}
        for x in items:
            by.setdefault(x.get("topic") or "其他", []).append(x)
        for k in [k for k in by if k != "其他" and len(by[k]) < 2]:
            by.setdefault("其他", []).extend(by.pop(k))
        segs = []
        for k in [g for g in GROUPS if g in by]:
            its = sorted(by[k], key=lambda x: x["time"])
            segs.append({"label": k, "date": _md(_day(its[0]["time"])), "where": _places(its), "items": [x["path"] for x in its]})
    elif mode == "依拍攝時間":
        its = sorted(items, key=lambda x: x["time"])
        groups = [[its[0]]]
        for x in its[1:]:
            if x["time"] - groups[-1][-1]["time"] > TIME_GAP:
                groups.append([x])
            else:
                groups[-1].append(x)
        while len(groups) > MAX_SEGS:                          # 太多段：最近的兩段併起來
            gaps = [groups[i + 1][0]["time"] - groups[i][-1]["time"] for i in range(len(groups) - 1)]
            i = gaps.index(min(gaps))
            groups[i:i + 2] = [groups[i] + groups[i + 1]]
        segs = []
        for g in groups:
            t0 = g[0]["time"]
            segs.append({"label": f"{_md(_day(t0))} {_part_of_day(t0)}" if t0 > 0 else "時間不明", "date": _md(_day(t0)),
                         "where": _places(g), "items": [x["path"] for x in g]})
    else:
        its = sorted(items, key=lambda x: x["time"])
        d0, d1 = _day(its[0]["time"]), _day(its[-1]["time"])
        segs = [{"label": "全部", "date": _md(d0) + (f"~{_md(d1)}" if d1 and d1 != d0 else ""), "where": _places(its, 3),
                 "items": [x["path"] for x in its]}]
    for s in segs:
        s["n"] = len(s["items"])
        s["use"] = True
    return segs


# 有自己字卡大字的範本，只給對的影片種類用（例如「美食探店」的「好吃、必點」不能出現在工程紀錄裡）
KIND_FAVORITE = {"生日": ["派對彩帶"], "婚禮": ["浪漫告白", "婚禮電影"], "孩子成長": ["寶寶成長"],
                 "旅遊": ["旅行大片", "旅行日記", "穿越旅行"], "家庭聚會": ["家庭紀錄片", "溫馨回憶"]}


def pick_template_for(kind: str, style: str, seed: int = 0) -> str | None:
    """影片精靈挑範本：風格（類別）裡面挑；有固定大字的範本只有對的種類才用。風格是「自動」回 None（照音樂挑）。"""
    import random
    from .tpl2 import PRO
    if not style or style.startswith("自動"):
        return None
    fav = KIND_FAVORITE.get(kind, [])
    names = [n for n, t in PRO.items() if t.get("cat") == style]
    ok = [n for n in names if n in fav] or [n for n in names if not PRO[n].get("words")]
    return random.Random(seed).choice(ok) if ok else None


def pick_music(choice: str, folder_music: list[str]) -> str | None:
    """音樂：資料夾裡的 → 下載資料夾最新的歌；「產生配樂」「不要音樂」回 None（產生配樂另外做）。"""
    if choice in ("產生配樂", "不要音樂"):
        return None
    if choice in ("自動", "資料夾裡的音樂") and folder_music:
        return folder_music[0]
    if choice in ("自動", "下載資料夾最新的歌"):
        try:
            from .songwriter import recent_audio
            r = recent_audio()
            if r:
                return r[0]
        except Exception:
            pass
    return None


def seg_chapters(p, seg_of: dict, info: dict | None = None) -> int:
    """每一段第一個畫面加章節字卡（「依子資料夾」「依拍攝時間」用；依日期用 autodirector.day_chapters）。
    seg_of = {素材路徑: (第幾段, 段名, 小字)}。開頭 1 秒內的第一段不加（已經有片頭標題）。"""
    from .templates import _card
    main = p.main_track().id
    clips = sorted([c for c in p.clips if c.track == main and c.kind in ("photo", "video") and c.path in seg_of],
                   key=lambda c: c.start)
    n, seen = 0, set()
    for c in clips:
        k, label, sub = seg_of[c.path]
        if k in seen:              # 每段只加一次（素材不夠、輪流再用到歌結束時不要再加）
            continue
        seen.add(k)
        if c.start < 1.0:
            continue
        cc = _card(p, "章節大編號", c.start, round(min(3.0, max(1.6, c.dur)), 2),
                   f"{k + 1:02d}\n{label}" + (f"　{sub}" if sub and sub != label else ""))
        cc.auto = "專業範本"
        n += 1
    return n


# ---------------------------------------------------------------- 右邊面板
ROWS = [("folder", "資料夾", "combo"), ("kind", "影片種類", "combo"), ("split", "分段方式", "combo"),
        ("length", "影片長度", "combo"), ("ratio", "畫面比例", "combo"), ("style", "風格", "combo"),
        ("music", "音樂", "combo"), ("title", "片名", "text"), ("seg_title", "每段標題", "combo"),
        ("fix", "AI 修圖", "combo")]


class WizardForm(ExcelTable):
    def __init__(self, panel):
        super().__init__([Col("label", "項目", "label", 96), Col("value", "內容", "text", stretch=True)], row_height=34)
        self.panel = panel
        self.form = blank_form()
        self.horizontalHeader().setVisible(False)
        self._cols = {}
        self.refresh()
        self.setFixedHeight(34 * len(ROWS) + 4)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def row_count(self):
        return len(ROWS)

    def col_at(self, r, ci):
        if ci == 0 or r >= len(ROWS):
            return self.cols[ci]
        k = ROWS[r][2]
        if k not in self._cols:
            self._cols[k] = Col("value", "內容", k, stretch=True)
        return self._cols[k]

    def editable(self, r, col):
        return col.key == "value"

    def options_for(self, r, col):
        k = ROWS[r][0]
        if k == "folder":
            return [d for d in self.panel.recent_dirs() if d] + [PICK]
        if k == "style":
            if self.form.get("kind") == "歌詞 MV":          # 歌詞 MV 有自己的一組風格
                from .lyricmv import MV_STYLES, STYLE_AUTO
                return [STYLE_AUTO] + list(MV_STYLES)
            from .autodirector import STYLES
            return list(STYLES)
        return {"kind": KINDS, "split": SPLITS, "length": LENGTHS, "ratio": list(RATIOS), "music": MUSICS,
                "seg_title": YESNO, "fix": YESNO}.get(k, [])

    def cell_text(self, r, key):
        k = ROWS[r][0]
        if key == "label":
            return ROWS[r][1]
        v = self.form.get(k, "")
        if k == "folder":
            return os.path.basename(v.rstrip("/\\")) or v if v else "（點這裡選資料夾）"
        if k == "title" and not v:
            return "（用資料夾名稱）"
        return v

    def raw_text(self, r, ci):
        return self.form.get(ROWS[r][0], "")

    def set_value(self, r, key, text):
        k = ROWS[r][0]
        text = (text or "").strip()
        if k == "folder":
            if text == PICK:
                QTimer.singleShot(0, self.panel.choose_folder)
                return True
            if text and os.path.isdir(text):
                QTimer.singleShot(0, lambda t=text: self.panel.set_folder(t))
                return True
            return not text
        if k == "title":
            if len(text) > 40:
                return False
            self.form[k] = text
            return True
        if text not in self.options_for(r, self.col_at(r, 1)):
            return False
        old = self.form.get(k)
        self.form[k] = text
        if k == "kind" and text != old:                # 換種類：帶出適合的分段方式和風格（之後還可以自己改）
            split, style, _m = KIND_DEFAULTS.get(text, KIND_DEFAULTS["其他"])
            self.form["split"], self.form["style"] = split, style
            QTimer.singleShot(0, self.panel.resegment)
        elif k == "split" and text != old:
            QTimer.singleShot(0, self.panel.resegment)
        return True


class SegTable(ExcelTable):
    """每一段：段名、日期、地點（或資料夾）、張數、要不要（勾選）。"""

    def __init__(self):
        super().__init__([Col("label", "段", "label", 76), Col("date", "日期", "label", 66),
                          Col("where", "地點", "label", stretch=True), Col("n", "張數", "int", 50),
                          Col("use", "用", "check", 38)], row_height=32)
        self.segs: list[dict] = []
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.setColumnHidden(1, e.size().width() < 290)      # 面板太窄：先不顯示日期欄（段名裡多半已經有）

    def row_count(self):
        return len(self.segs)

    def editable(self, r, col):
        return False

    def cell_text(self, r, key):
        s = self.segs[r]
        if key == "n":
            return f"{s['n']:,}"
        return str(s.get(key, ""))

    def cell_check(self, r, key):
        return bool(self.segs[r]["use"]) if key == "use" else None

    def set_check(self, r, key, v):
        if key == "use":
            self.segs[r]["use"] = v


class WizardPanel(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.items: list[dict] = []
        self.music: list[str] = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)
        # 設定表 + 說明 + 每段表放在可以捲動的區域（小螢幕往下捲），「★ 做成影片」固定在最下面一定看得到
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 4, 0)
        v.setSpacing(6)
        self.scroll.setWidget(inner)
        outer.addWidget(self.scroll, 1)
        self.form = WizardForm(self)
        v.addWidget(self.form)
        self.info = QLabel("")
        self.info.setObjectName("muted")
        self.info.setWordWrap(True)
        v.addWidget(self.info)
        self._update_info()
        self.segs = SegTable()
        self.segs.checked_changed.connect(self._update_info)
        self.segs.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        v.addWidget(self.segs)
        v.addStretch(1)
        self._fit_segs()
        self.b_make = QPushButton("★ 做成影片")
        self.b_make.setObjectName("gold")
        self.b_make.setMinimumHeight(46)
        self.b_make.setCursor(Qt.PointingHandCursor)
        self.b_make.clicked.connect(lambda: app.wizard_make())
        outer.addWidget(self.b_make)

    def _fit_segs(self):
        """每段表照段數長高（不在表裡面再捲一次；整個精靈一起捲）。"""
        n = max(1, len(self.segs.segs))
        self.segs.setFixedHeight(self.segs.horizontalHeader().sizeHint().height() + 32 * n + 4)

    # ---- 資料夾
    def recent_dirs(self) -> list[str]:
        try:
            v = self.app.qs.value("wizard_dirs", [])
            v = [v] if isinstance(v, str) else list(v or [])
        except Exception:
            v = []
        cur = self.form.form.get("folder", "")
        out = ([cur] if cur else []) + [d for d in v if d != cur and os.path.isdir(d)]
        return out[:6]

    def choose_folder(self):
        start = self.form.form.get("folder") or self.app._start_dir()
        d = QFileDialog.getExistingDirectory(self, "選影片素材的資料夾", start)
        if d:
            self.set_folder(d)

    def set_folder(self, d: str):
        self.form.form["folder"] = d
        if not self.form.form.get("title"):
            pass                                        # 片名空白 = 用資料夾名稱（做的時候才帶）
        try:
            old = self.recent_dirs()
            self.app.qs.setValue("wizard_dirs", [d] + [x for x in old if x != d][:5])
        except Exception:
            pass
        self.form.refresh()
        self.app.wizard_scan(d)

    def set_scan(self, items: list[dict], music: list[str]):
        self.items, self.music = items, music
        self.resegment()

    def resegment(self):
        self.form.refresh()
        if self.form.form["split"] == TOPIC and any("topic" not in x for x in self.items):
            self.app.wizard_topics()              # AI 先看每張照片是什麼（做完會再回來分段）
        self.segs.segs = make_segments(self.items, self.form.form["split"])
        self.segs.refresh()
        self._fit_segs()
        if self.items:
            QTimer.singleShot(0, lambda: self.scroll.ensureWidgetVisible(self.segs, 0, 10))
        self._update_info()

    def _update_info(self):
        if not self.items:
            self.info.setText("先在「資料夾」選一個資料夾（子資料夾裡的照片影片也會一起用）。一格一格選好，"
                              "按「★ 做成影片」：照分段排好、跟著音樂節拍、剪成要的長度，放到時間軸上可以再改。")
            return
        nph = sum(1 for x in self.items if x["kind"] == "photo")
        nvd = len(self.items) - nph
        used = [s for s in self.segs.segs if s["use"]]
        use = sum(s["n"] for s in used)
        mus = f"、音樂 {len(self.music)}" if self.music else ""
        self.info.setText(f"照片 {nph:,}、影片 {nvd:,}{mus}；勾選 {len(used)} 段共 {use:,} 個。"
                          "拍糊、重複的照片做影片時會自動不放。")

    def used_segments(self) -> list[dict]:
        return [s for s in self.segs.segs if s["use"] and s["items"]]
