"""音樂頁的兩個新區塊：Suno 新歌（下載資料夾）與請 Claude 寫歌。"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QAbstractItemView)

from mvmaker.ui_table import ExcelTable, Col
from . import songwriter as SW

FORM_ROWS = [("topic", "主題", "text", None), ("style", "曲風", "combo", SW.STYLES), ("lang", "語言", "combo", SW.LANGS),
             ("singer", "人聲", "combo", SW.SINGERS), ("length", "長度", "combo", SW.LENGTHS),
             ("extra", "其他要求", "text", None)]


class SongForm(ExcelTable):
    """寫歌的條件：Excel 式，一列一個項目。"""

    def __init__(self):
        super().__init__([Col("label", "項目", "label", 92), Col("value", "內容", "text", stretch=True)], row_height=40)
        self.form = SW.blank_form()
        self.horizontalHeader().setVisible(False)
        self._cols = {}
        self.refresh()
        self.setFixedHeight(40 * len(FORM_ROWS) + 4)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def row_count(self):
        return len(FORM_ROWS)

    def col_at(self, r, ci):
        if ci == 0 or r >= len(FORM_ROWS):
            return self.cols[ci]
        kind = FORM_ROWS[r][2]
        if kind not in self._cols:
            self._cols[kind] = Col("value", "內容", kind, stretch=True)
        return self._cols[kind]

    def editable(self, r, col):
        return col.key == "value" and r < len(FORM_ROWS)

    def options_for(self, r, col):
        return list(FORM_ROWS[r][3] or [])

    def cell_text(self, r, key):
        k, label = FORM_ROWS[r][0], FORM_ROWS[r][1]
        if key == "label":
            return label
        return self.form.get(k, "")

    def raw_text(self, r, ci):
        return self.form.get(FORM_ROWS[r][0], "")

    def set_value(self, r, key, text):
        k, _, kind, opts = FORM_ROWS[r]
        text = (text or "").strip()
        if kind == "combo" and text not in opts:
            return False
        if k == "topic" and len(text) > 200:
            return False
        self.form[k] = text
        return True


class SongPanel(QWidget):
    def __init__(self, app, btn, heading):
        super().__init__()
        self.app = app
        self.song = None
        self._known = set()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)

        # ---- 一、Suno 新歌
        v.addWidget(heading("Suno 新歌（下載資料夾）"))
        tip = QLabel("在 Suno 網站按「下載」存下來，新歌會自動出現在這裡。寫過的歌詞會自動配上。")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        v.addWidget(tip)
        self.new_list = QListWidget()
        self.new_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.new_list.setFixedHeight(150)
        self.new_list.itemDoubleClicked.connect(lambda it: self.add_selected([it]))
        v.addWidget(self.new_list)
        g = QGridLayout()
        g.setSpacing(4)
        g.addWidget(btn("＋ 加入素材", lambda: self.add_selected(), "gold", "把選取的歌加進素材（可以多選）"), 0, 0, 1, 2)
        g.addWidget(btn("⟳ 重新看", self.scan, tip="重新看一次下載資料夾"), 1, 0)
        g.addWidget(btn("開資料夾", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.folder())),
                        tip="在檔案總管打開下載資料夾"), 1, 1)
        v.addLayout(g)

        # ---- 二、請 Claude 寫歌
        v.addSpacing(6)
        v.addWidget(heading("請 Claude 寫歌"))
        tip2 = QLabel("填好主題（點一下格子開始輸入，Enter 確定）→ 按 ① 複製請求，貼到 Claude 對話（用 Pro，不另外付錢）"
                      "→ 把 Claude 寫好的整段歌複製 → 按 ② 貼上。")
        tip2.setObjectName("muted")
        tip2.setWordWrap(True)
        v.addWidget(tip2)
        self.form = SongForm()
        v.addWidget(self.form)
        g2 = QGridLayout()
        g2.setSpacing(4)
        g2.addWidget(btn("① 複製給 Claude 的請求", self.copy_request, "gold", "貼到 Claude 對話，請 Claude 寫歌"), 0, 0, 1, 2)
        g2.addWidget(btn("② 貼上 Claude 寫好的歌", self.paste_song, "gold", "在 Claude 對話裡複製整段歌，再按這裡"), 1, 0, 1, 2)
        self.b_write = btn("✎ 用 API 直接寫（付費）", self.write, None, "設定裡有填 Claude API 金鑰才會出現")
        g2.addWidget(self.b_write, 2, 0, 1, 2)
        self.b_write.setVisible(bool(getattr(self.app.cfg, "api_key", "")))
        g2.addWidget(btn("複製歌詞", lambda: self.copy("lyrics"), tip="貼到 Suno 的 Lyrics 欄"), 3, 0)
        g2.addWidget(btn("複製風格", lambda: self.copy("style"), tip="貼到 Suno 的 Style of Music 欄"), 3, 1)
        g2.addWidget(btn("複製歌名", lambda: self.copy("title"), tip="貼到 Suno 的 Title 欄"), 4, 0)
        g2.addWidget(btn("開 Suno", lambda: QDesktopServices.openUrl(QUrl(SW.SUNO_URL)), tip="打開 Suno 網站的產生頁"), 4, 1)
        v.addLayout(g2)
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setPlaceholderText("寫好的歌會出現在這裡")
        self.out.setFixedHeight(220)
        self.out.wheelEvent = lambda e: QPlainTextEdit.wheelEvent(self.out, e)
        v.addWidget(self.out)
        songs = SW.load_songs()
        if songs:
            self.show_song(songs[0])

        self.timer = QTimer(self)
        self.timer.setInterval(5000)
        self.timer.timeout.connect(self.scan)
        self.timer.start()
        QTimer.singleShot(800, lambda: self.scan(first=True))

    # ------------------------------------------------------------ 下載資料夾
    def folder(self):
        return os.environ.get("AV_DOWNLOADS") or SW.downloads_dir()

    def scan(self, first=False):
        files = SW.recent_audio(self.folder())
        songs = SW.load_songs()
        names = [self.new_list.item(i).data(Qt.UserRole) for i in range(self.new_list.count())]
        if files != names:
            self.new_list.clear()
            for p in files:
                s = SW.match_song(p, songs)
                inlib = p in self.app.p.media
                txt = os.path.splitext(os.path.basename(p))[0]
                tag = "　✓ 已加入" if inlib else ("　♪ 有歌詞" if s or os.path.exists(os.path.splitext(p)[0] + ".txt") else "")
                it = QListWidgetItem(txt + tag)
                it.setData(Qt.UserRole, p)
                it.setToolTip(p)
                self.new_list.addItem(it)
        fresh = [p for p in files if p not in self._known]
        if fresh and not first and self._known is not None:
            nm = os.path.splitext(os.path.basename(fresh[0]))[0]
            self.app.say(f"下載資料夾有新歌「{nm}」：到左邊「音樂」頁按「＋ 加入素材」。")
            for i in range(self.new_list.count()):
                if self.new_list.item(i).data(Qt.UserRole) == fresh[0]:
                    self.new_list.setCurrentRow(i)
        self._known |= set(files)

    def add_selected(self, items=None):
        items = items or self.new_list.selectedItems()
        if not items and self.new_list.count():
            items = [self.new_list.item(0)]
        if not items:
            self.app.say("下載資料夾裡最近 7 天沒有歌。先到 Suno 下載。", "warn")
            return
        songs = SW.load_songs()
        add, matched = [], []
        for it in items:
            p = it.data(Qt.UserRole)
            add.append(p)
            s = SW.match_song(p, songs)
            txt = os.path.splitext(p)[0] + ".txt"
            if s and not os.path.exists(txt):
                SW.write_lyrics_txt(p, s)
            if os.path.exists(txt):
                matched.append(os.path.basename(p))
        self.app.add_to_library(add)
        self.new_list.clear()
        self.scan()
        msg = f"已加入 {len(add)} 首歌"
        if matched:
            msg += "，歌詞也配上了（一鍵成片時會用 AI 對準時間）"
        self.app.say(msg + "。接著到「範本」頁選一個範本，雙擊就做成影片。")

    # ------------------------------------------------------------ 寫歌
    def write(self):
        form = dict(self.form.form)
        if not form.get("topic"):
            self.app.say("先在「主題」那一格寫這首歌要講什麼（例如：家人一起去桂林旅行）。", "warn")
            self.form.setCurrentCell(0, 1)
            self.form.setFocus()
            return
        key, model = self.app.cfg.api_key, self.app.cfg.model

        def job(progress, cancelled, log):
            progress(0.2)
            s = SW.write_song(form, key, model, log)
            progress(1.0)
            return s

        self.app.jobs.run("Claude 寫歌", job, on_done=self.show_song)

    def copy_request(self):
        form = dict(self.form.form)
        if not form.get("topic"):
            self.app.say("先在「主題」那一格寫這首歌要講什麼（例如：家人一起去桂林旅行）。", "warn")
            self.form.setCurrentCell(0, 1)
            self.form.setFocus()
            return
        QGuiApplication.clipboard().setText(SW.request_text(form))
        self.app.say("已複製請求：到 Claude 對話貼上（Ctrl+V）送出。寫好後複製整段歌，回來按 ② 貼上。")

    def paste_song(self):
        try:
            s = SW.parse_any(QGuiApplication.clipboard().text())
        except Exception as ex:
            self.app.say(str(ex), "warn")
            return
        s["form"] = dict(self.form.form)
        SW.save_song(s)
        self.show_song(s)
        self.app.say(f"已收到「{s['title']}」。按「複製歌詞」「複製風格」貼到 Suno；下載後會自動配上歌詞。")

    def show_song(self, s):
        if not s:
            return
        self.song = s
        self.out.setPlainText(f"歌名：{s.get('title', '')}\n\n風格：{s.get('style', '')}\n\n{s.get('lyrics', '')}")

    def copy(self, key):
        if not self.song:
            self.app.say("還沒有寫好的歌，先按「寫歌詞」。", "warn")
            return
        QGuiApplication.clipboard().setText(self.song.get(key, ""))
        name = {"lyrics": "歌詞", "style": "風格", "title": "歌名"}[key]
        self.app.say(f"已複製{name}，到 Suno 網站貼上（Ctrl+V）。")
