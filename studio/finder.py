"""最上面的「想做什麼」（v5.9）：用平常的話找功能，例如「臉太暗」→ AI 補光。

打字就列出來，↑↓ 選、Enter 執行、Esc 關掉；清單是主視窗裡的一塊，不是跳出來的視窗。
WORDS：功能 → 大家平常會怎麼說（空白分開）。加新功能時順便加一行，才找得到。"""
from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

WORDS = {
    "剪片助手": "助手 幫忙 不會 AI 問 聊",
    "改字幕錯字": "錯字 同音字 聽錯", "字幕翻英文": "英文 翻譯 英文字幕",
    "AI 健檢": "檢查 有沒有問題 哪裡不好 怪怪的 不知道 幫我看",
    "一鍵 AI 修圖": "照片不好看 修照片 修圖 變漂亮 太暗 偏黃 霧霧的 全部修",
    "AI 補光": "臉太暗 臉黑 臉黑黑的 太暗 逆光 背光 看不清楚臉 亮一點 變亮 天空太亮",
    "AI 白平衡": "偏黃 偏藍 偏綠 顏色怪 黃黃的 顏色不對",
    "AI 清晰": "糊糊的 模糊 不清楚 銳利 清楚一點",
    "AI 去霧": "霧霧的 灰灰的 起霧 白白的",
    "AI 降噪": "顆粒 雜點 夜景 噪點",
    "AI 智慧濾鏡": "濾鏡 美食 夜景 自動濾鏡 換顏色",
    "AI 鮮豔": "淡淡的 顏色太淡 鮮豔 飽和",
    "自然美顏": "皮膚 皺紋 美顏 磨皮 漂亮 年輕",
    "拍歪轉正": "歪歪的 歪掉 斜的 拍歪 轉正 地平線",
    "裁掉黑邊": "黑邊 上下黑 左右黑 黑色",
    "臉部對齊": "小孩長大 孩子長大 同一個位置 眼睛",
    "對準人臉": "頭被切掉 頭切到 臉不見 切到頭",
    "推近人臉": "靠近臉 放大臉 慢慢靠近",
    "人臉馬賽克": "遮住臉 打馬賽克 隱私 不要看到臉",
    "直式並排": "直的照片 兩張一起 並排",
    "挑連拍": "連拍 重複 好幾張一樣",
    "找拍糊的": "拍糊 失焦 手震照片",
    "找曝光壞的": "全黑 全白 曝光",
    "分散相似照": "很像 一樣的照片 重複",
    "智慧長度": "照片多久 每張幾秒",
    "卡點閃光": "閃光 卡點 閃白 節奏",
    "剪接點對拍": "拍子 節奏 對拍 卡點",
    "歌長配影片": "音樂太長 音樂太短 歌太長 歌太短 音樂長度",
    "跟音樂快慢": "節奏 照片太久 照片太快 跟著音樂 卡點",
    "文字對齊拍子": "字 拍子 節奏",
    "精彩處慢動作": "慢動作 放慢 慢一點",
    "聲音對齊": "聲音不同步 對不上 嘴型 兩台相機",
    "影片精靈": "做影片 自動做 照片做影片 資料夾 旅遊 生日 婚禮 懶人",
    "一鍵做 MV": "歌 MV 音樂影片",
    "歌詞 MV": "歌詞 唱歌 卡拉OK KTV MV 跟著唱",
    "歌詞對時間": "歌詞 對不上 字幕對歌 卡拉OK KTV",
    "語音轉字幕": "字幕 聽打 說話 自動字幕 上字幕",
    "精華短片": "太長 縮短 剪短 精華 重點 短一點 變短",
    "智慧挑片段": "挑影片 好片段",
    "降噪": "雜音 聲音吵 風聲 噪音 去除雜音",
    "AI 人聲降噪": "雜音 風聲 說話不清楚 背景吵 去除雜音",
    "人聲伴奏分離": "去人聲 伴奏 卡拉OK 只要音樂 只要人聲",
    "剪掉沒聲音": "空白 沒聲音 安靜 停頓",
    "防手震": "晃 晃動 抖 手震 不穩",
    "去晃動模糊": "晃 晃動 模糊 剪掉",
    "人像去背": "去背 換背景 去掉背景",
    "天空替換": "天空 藍天 天氣不好 陰天",
    "畫質增強": "畫質差 小張 模糊 放大 舊照片",
    "動態追蹤": "跟著動 跟著走",
    "場景切段": "自動切開 分段",
    "分割": "剪開 切開 剪斷 切斷 剪影片",
    "刪除並接上": "刪掉 去掉 不要 接起來 空白",
    "變速": "快轉 慢動作 快一點 慢一點 加速",
    "倒轉": "倒著 反過來 倒帶",
    "定格": "停住 暫停畫面 停一下",
    "分離音訊": "只要聲音 聲音分開 去掉聲音",
    "靜音": "不要聲音 沒聲音 關聲音",
    "裁切": "切掉 裁掉 放大畫面",
    "模糊背景": "兩邊黑黑的 直的照片 旁邊黑 模糊背景",
    "加標題": "打字 加字 文字 標題 寫字",
    "字幕表": "字幕 改字 錯字 很多字",
    "混音台": "音量 聲音大小 太大聲 太小聲 音樂太大聲",
    "音量統一": "忽大忽小 一樣大聲 聲音大小",
    "聲音淡入淡出": "聲音突然 慢慢變小聲 淡出",
    "開頭淡入、結尾淡出": "收尾 結尾 黑畫面 慢慢變暗 淡出 結束",
    "產生配樂": "沒有音樂 要音樂 背景音樂 配樂 做音樂",
    "錄旁白": "錄音 說話 配音 旁白",
    "AI 配轉場": "轉場 換照片 換場 銜接",
    "照拍攝時間排": "順序 排序 時間 先後",
    "日期地點": "日期 地點 幾號 哪裡拍的",
    "旅行片頭章節": "旅行 旅遊 第幾天 片頭",
    "直式字躲開按鈕": "抖音 擋住 字被擋 shorts",
    "AI 3D 照片": "立體 3D 照片會動",
    "招牌鏡頭": "字在人後面 片頭 特別 酷",
    "匯出": "輸出 存檔 完成 傳給別人 做好 MP4 YouTube LINE 抖音 上傳",
    "做封面圖": "封面 縮圖 YouTube",
    "錄螢幕": "錄畫面 教學 螢幕",
    "設定": "字太小 字太大 字體 深色 淺色",
    "使用說明書": "怎麼用 不會用 教學 說明",
    "快速鍵": "鍵盤 按鍵",
    "全部技巧": "技巧 教我 學 方法",
    "使用指引 開／關": "關掉提醒 提醒 指引 不要提醒 太吵",
    "檢查新版本": "更新 新版",
    "打包專案": "換電腦 搬到 備份",
    "找回不見的素材": "找不到 不見 照片不見",
}


def _norm(s: str) -> str:
    return re.sub(r"[\s、，,。！？!?／/（）()「」『』:：・…~\-]+", "", s).lower().replace("臺", "台")


_FILL = re.compile(r"(想要|我想|可以|怎麼|如何|幫我|請|有點|一點|的|了|把|要|太|很|會|讓|變|我|點|嗎|呢)")


_WEAK = {"去掉", "不要", "刪掉", "切掉", "照片", "影片", "聲音", "時間"}      # 太常見，單獨對上不算


def score(q: str, name: str, words: str, note: str) -> float:
    """越高越像；0 = 不像。"""
    q0, n = _norm(q), _norm(name)
    if not q0:
        return 0.0
    ws = [_norm(w) for w in words.split()]
    if q0 == n:
        return 100
    s = 0.0
    if n.startswith(q0):
        s = 80
    elif q0 in n:
        s = 70
    if any(q0 == w for w in ws):
        s = max(s, 90)
    else:
        for w in ws:
            if q0 in w:
                s = max(s, 62)
            elif len(w) >= 2 and w in q0 and w not in _WEAK:
                s = max(s, 35 + 25 * len(w) / len(q0))
    if s:
        return s
    # 拆開比：拿掉口語的虛字以後，兩個字兩個字看有幾個對得上
    k = _FILL.sub("", q0) or q0
    text = n + "|" + "|".join(ws)
    if len(k) >= 2:
        g = [k[i:i + 2] for i in range(len(k) - 1)]
        r = sum(x in text for x in g) / len(g)
        if r >= 0.34:
            return 20 + 30 * r
    elif k in text and k != q0:
        return 22
    if len(q0) >= 2 and q0 in _norm(note):
        return 15
    return 0.0


def build_index(app) -> list:
    """[(名稱, 灰色說明, 平常說法, 動作)]"""
    from .library import HELPERS
    from .guide import TRICKS, _page
    g = app.guide
    out, names = [], set()

    def add(name, note, fn):
        if name not in names:
            names.add(name)
            out.append((name, note, WORDS.get(name, ""), fn))
    add("剪片助手", "用說的，我來做", app.open_assistant)
    add("AI 健檢", "找出整支影片的問題", app.ai_checkup)
    add("影片精靈", "選資料夾，自動做成影片", app.wizard_open)
    add("歌詞 MV", "選歌、歌詞、照片，字幕跟著唱", app.lyric_mv_open)
    for _t, items in HELPERS:
        for name, key, meth, tip in items:
            add(name, re.split(r"[，（；。]", tip)[0], getattr(app, meth))
    for name, note, fn in [
            ("分割", "從紅線切開（S）", app.split_at_playhead), ("刪除並接上", "後面自動往前（Shift+Delete）", lambda: app.delete_selected(True)),
            ("變速", "快轉、慢動作", app._speed_menu), ("倒轉", "倒著播放", app.toggle_reverse), ("定格", "畫面停 2 秒", app.freeze_frame),
            ("裁切", "裁掉上下左右", app.focus_crop), ("分離音訊", "影片的聲音分開成一段", app.detach_audio),
            ("靜音", "選到的片段關掉聲音", app.mute_selected), ("模糊背景", "照片完整顯示，旁邊模糊", app.blur_fill_toggle),
            ("加標題", "在紅線的位置加字", app.add_text), ("字幕表", "像 Excel 一次改全部", app.open_subs),
            ("改字幕錯字", "列出來，打勾才改", app.ai_fix_subs), ("字幕翻英文", "變成中英兩行", app.ai_translate_subs),
            ("語音轉字幕", "聽說話自動打字", app.ai_subtitles), ("歌詞對時間", "歌詞自動對準歌聲", app.ai_lyrics),
            ("產生配樂", "選風格，電腦自己做音樂", app.make_music), ("錄旁白", "用麥克風錄音", app.toggle_record),
            ("混音台", "每一軌的音量", lambda: app.show_right("mixer")), ("音量統一", "先選兩段以上有聲音的", app.loudness_match),
            ("聲音淡入淡出", "先選有聲音的片段", app.audio_fade_toggle), ("開頭淡入、結尾淡出", "整支影片收尾", app.bookend_fade),
            ("AI 人聲降噪", "說話的影片去掉背景噪音", lambda: app.set_on_selected("denoise_ai", True)),
            ("降噪", "去除沙沙聲", lambda: app.set_on_selected("denoise", True)),
            ("人聲伴奏分離", "把歌分成人聲和伴奏", app.ai_separate), ("剪掉沒聲音", "自動剪掉安靜的地方", app.ai_silence),
            ("防手震", "先選影片", app.ai_stabilize), ("去晃動模糊", "剪掉晃動、模糊的段落", app.ai_cut_bad),
            ("精華短片", "長影片剪成幾十秒", app.ai_highlight_reel), ("智慧挑片段", "從長影片挑好片段", app.ai_highlights),
            ("人像去背", "只留下人", lambda: app.set_on_selected("bg_remove", True)),
            ("天空替換", "換成藍天白雲", lambda: app.set_on_selected("sky", "藍天白雲")),
            ("畫質增強", "小張、模糊的變清楚", app.ai_enhance), ("動態追蹤", "字跟著東西移動", app.ai_motion_track),
            ("場景切段", "換場景的地方剪開", app.ai_scenes), ("一鍵做 MV", "選歌和照片自動排好", app.ai_mv),
            ("AI 配轉場", "看前後畫面挑轉場", app.smart_transitions), ("照拍攝時間排", "先點一張照片", app.sort_by_time),
            ("日期地點", "照片上加日期和城市", app.date_place_toggle), ("旅行片頭章節", "自動加片頭、第幾天、片尾", app.travel_titles_toggle),
            ("直式字躲開按鈕", "抖音、Shorts 用", app.safe_zone_toggle),
            ("AI 3D 照片", "照片變立體會動", lambda: _page("效果", "AI 3D 照片")(app)),
            ("招牌鏡頭", "字在人後面、定格介紹", lambda: _page("效果", "招牌鏡頭")(app)),
            ("匯出", "做成影片檔（Ctrl+E）", lambda: app.show_right("export")), ("做封面圖", "YouTube 縮圖", app.make_cover),
            ("錄螢幕", "錄下電腦畫面", app.toggle_screen_record), ("設定", "字體大小、主題", lambda: app.show_right("settings")),
            ("打包專案", "帶到別台電腦", app.pack_project), ("找回不見的素材", "照片搬家了用這個", app.relink_media),
            ("使用說明書", "有圖的教學（F1）", app.show_help), ("快速鍵", "全部按鍵", app.show_keys),
            ("全部技巧", "一步一步教", g.show_all), ("使用指引 開／關", "一次關閉或打開全部提醒", lambda: g.set_on(not g.on)),
            ("檢查新版本", "更新影音工坊", app.check_update)]:
        add(name, note, fn)
    for tp in app.library.tab_pages:
        add(tp.name if tp.name != "AI" else "AI 分頁", "打開左邊這一頁", lambda n=tp.name: _page(n)(app))
    for t in TRICKS:
        add("技巧：" + t.title, "教我怎麼做", lambda t=t: (g._card().show_trick(t), g._open()))
        out[-1] = out[-1][:2] + (t.line + " " + " ".join(s.title for s in t.steps),) + out[-1][3:]
    from .helpview import manual_dir
    import os
    try:
        md = open(os.path.join(manual_dir(), "manual.md"), encoding="utf-8").read()
        for h in re.findall(r"(?m)^#{2,3} (.+)$", md):
            add("說明書：" + h, "看教學", lambda h=h: app.open_help_at(h))
    except Exception:
        pass
    return out


def search(index, q, n=6) -> list:
    r = [(score(q, *it[:3][:1], it[2], it[1]) - (18 if it[0].startswith("技巧：") else 20 if it[0].startswith("說明書：") else 0), -i, it)
         for i, it in enumerate(index)]
    r = [x for x in r if x[0] > 0]
    r.sort(key=lambda x: (-x[0], -x[1]))
    if not r:
        return []
    top = r[0][0]
    return [x[2] for x in r if x[0] >= top * 0.4][:n]


COMMON = ["AI 健檢", "影片精靈", "一鍵 AI 修圖", "語音轉字幕", "加標題", "匯出"]


class Finder(QLineEdit):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setObjectName("findbox")
        self.setPlaceholderText("想做什麼？例如：臉太暗")
        self.setClearButtonEnabled(True)
        self.setMinimumWidth(150)
        self.setMaximumWidth(520)
        self.index = None
        self.pop = None
        self.hits = []
        self.textChanged.connect(lambda _t: self.refresh())
        self.setFocusPolicy(Qt.ClickFocus)              # 開程式時不要自己搶走鍵盤（S、空白鍵是剪輯用的）

    def _outside(self, obj) -> bool:
        return isinstance(obj, QWidget) and obj is not self and not self.isAncestorOf(obj) \
            and not (self.pop is not None and (obj is self.pop or self.pop.isAncestorOf(obj)))

    def eventFilter(self, obj, e):
        # 點到別的地方（時間軸、預覽…）就放開鍵盤，不然按 S 會打進這一格
        if e.type() == QEvent.MouseButtonPress and self._outside(obj):
            self.close_pop()
            self.clearFocus()
        return super().eventFilter(obj, e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        full = "想做什麼？例如：臉太暗"
        self.setPlaceholderText(full if self.width() > self.fontMetrics().horizontalAdvance(full) + 34 else "想做什麼？")

    def _pop(self):
        if self.pop is None:
            f = self.pop = QFrame(self.window())
            f.setObjectName("findpop")
            v = QVBoxLayout(f)
            v.setContentsMargins(4, 4, 4, 4)
            self.list = QListWidget()
            self.list.setObjectName("findlist")
            self.list.setFocusPolicy(Qt.NoFocus)
            self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.list.itemClicked.connect(lambda it: self.run(self.list.row(it)))
            v.addWidget(self.list)
        return self.pop

    def refresh(self):
        if not self.hasFocus() and not self.text():
            return self.close_pop()
        if self.index is None:
            self.index = build_index(self.app)
        q = self.text().strip()
        if q:
            self.hits = search(self.index, q)
        else:
            by = {it[0]: it for it in self.index}
            self.hits = [by[n] for n in COMMON]
        f = self._pop()
        self.list.clear()
        rh = int(self.fontMetrics().height() * 1.9)
        if q:                                               # 最後一列：整句交給助手（找不到時按 Enter 就是它）
            me = [("問剪片助手", f"「{q if len(q) <= 14 else q[:13] + '…'}」", "", lambda q=q: self.app.open_assistant(q))]
            from . import assistant as S
            c = S.quick(self.app, q)
            top = bool(c) and c[0].fn.name not in [h[0] for h in self.hits]      # 助手聽得懂、清單裡卻沒有那個功能 → 助手排第一
            self.hits = me + self.hits[:5] if top else self.hits[:5] + me
        rows = self.hits
        for name, note, _w, fn in rows:
            it = QListWidgetItem()
            it.setSizeHint(QSize(10, rh))
            if fn is None:
                it.setFlags(Qt.NoItemFlags)
            self.list.addItem(it)
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(12, 0, 12, 0)
            h.setSpacing(12)
            a, b = QLabel(name), QLabel(note)
            a.setObjectName("findname")
            b.setObjectName("muted")
            for l in (a, b):
                l.setAttribute(Qt.WA_TransparentForMouseEvents)
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            h.addWidget(a)
            h.addStretch(1)
            h.addWidget(b)
            self.list.setItemWidget(it, w)
        if self.hits:
            self.list.setCurrentRow(0)
        win = self.window()
        W = min(max(self.width(), int(self.fontMetrics().height() * 24)), win.width() - 20)
        pos = self.mapTo(win, QPoint(0, self.height() + 4))
        f.setGeometry(min(pos.x(), win.width() - W - 10), pos.y(), W, rh * len(rows) + 14)
        f.show()
        f.raise_()

    def close_pop(self):
        if self.pop is not None:
            self.pop.hide()

    def run(self, i):
        if not 0 <= i < len(self.hits):
            return
        name, _n, _w, fn = self.hits[i]
        self.close_pop()
        self.blockSignals(True)
        self.clear()
        self.blockSignals(False)
        self.clearFocus()
        a = self.app
        if name not in ("使用說明書", "快速鍵", "檢查新版本", "使用指引 開／關") and not name.startswith("說明書："):
            a.close_start_page()
            if name != "匯出" and a.export_page_open():
                a.close_export_page()
        fn()

    def event(self, e):
        # 打字時，單一按鍵（S、Q、Delete、↑↓…）是給這一格的，不要變成剪輯快速鍵
        if e.type() == QEvent.ShortcutOverride and not (e.modifiers() & (Qt.ControlModifier | Qt.AltModifier)):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        k = e.key()
        on = self.pop is not None and self.pop.isVisible()
        if k in (Qt.Key_Down, Qt.Key_Up) and on and self.hits:
            self.list.setCurrentRow((self.list.currentRow() + (1 if k == Qt.Key_Down else -1)) % len(self.hits))
            return
        if k in (Qt.Key_Return, Qt.Key_Enter):
            if on:
                self.run(self.list.currentRow())
            return
        if k == Qt.Key_Escape:
            self.clear()
            self.close_pop()
            self.clearFocus()
            return
        super().keyPressEvent(e)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        QApplication.instance().installEventFilter(self)
        if e.reason() in (Qt.MouseFocusReason, Qt.TabFocusReason, Qt.ShortcutFocusReason):
            QTimer.singleShot(0, self.refresh)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        QApplication.instance().removeEventFilter(self)
        QTimer.singleShot(150, lambda: None if self.hasFocus() else self.close_pop())
