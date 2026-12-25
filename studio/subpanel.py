"""右邊的「字幕表」：Excel 式字幕編輯（開始、結束、字幕），勾選後用工具列批次處理。"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFileDialog, QMenu, QLineEdit,
                               QGridLayout)

from mvmaker.core import parse_time
from mvmaker.ui_table import ExcelTable, Col

from . import subs


def fmt2(t: float) -> str:
    t = max(0.0, t)
    m = int(t // 60)
    s = t - m * 60
    if round(s, 2) >= 60:
        m, s = m + 1, 0.0
    return f"{m:02d}:{s:05.2f}"


def _btn(text, slot, obj="", tip=None):
    b = QPushButton(text)
    b.setObjectName(obj)
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    b.clicked.connect(slot)
    return b


class SubTable(ExcelTable):
    def __init__(self, panel):
        super().__init__([Col("chk", "✓", "check", 40), Col("start", "開始", "time", 86), Col("end", "結束", "time", 86),
                          Col("text", "字幕", "multiline", 200, stretch=True)], row_height=52, blank_row=True)
        self.panel = panel
        self.rows: list = []
        self.checked: set = set()
        self.setWordWrap(True)
        self.currentCellChanged.connect(self._cell_moved)

    def load(self, rows):
        self.rows = rows
        ids = {c.id for c in rows}
        self.checked &= ids
        self.refresh()

    def fit_times(self):
        """時間欄的寬度依現在的字體大小算（字放大以後不會被切成「00:00…」）。"""
        fm = self.fontMetrics()
        w = fm.horizontalAdvance("8" + fmt2(max([c.end for c in self.rows], default=0.0)).replace("1", "8")) + 30
        for i in (1, 2):
            if self.columnWidth(i) != w:
                self.setColumnWidth(i, w)

    def refresh(self, *a, **k):
        self.fit_times()
        return super().refresh(*a, **k)

    def row_count(self):
        return len(self.rows)

    def cell_text(self, r, key):
        c = self.rows[r]
        if key == "start":
            return fmt2(c.start)
        if key == "end":
            return fmt2(c.end)
        if key == "text":
            return c.text.replace("\n", "  ／  ")
        return ""

    def raw_text(self, r, ci):
        if r >= len(self.rows):
            return ""
        return self.rows[r].text if self.cols[ci].key == "text" else self.cell_text(r, self.cols[ci].key)

    def cell_check(self, r, key):
        return self.rows[r].id in self.checked

    def set_check(self, r, key, v):
        cid = self.rows[r].id
        (self.checked.add if v else self.checked.discard)(cid)
        self.panel.update_count()

    def editable(self, r, col):
        return col.kind in ("time", "multiline")

    def set_value(self, r, key, text):
        app = self.panel.app
        if r >= len(self.rows):
            # 空白輸入列：打字幕就新增一句（接在最後一句後面）
            if key != "text" or not text.strip():
                if key in ("start", "end") and text.strip():
                    return parse_time(text) is not None
                return True
            last = self.rows[-1] if self.rows else None
            st = last.end + 0.1 if last else app.playhead
            app.checkpoint()
            c = subs.new_sub(app.p, st, st + max(1.5, min(6.0, len(text) * 0.3)), text.strip(), last)
            app.p.clips.append(c)
            app.after_edit(audio=False, refresh_props=False)
            self.panel.reload()
            return True
        c = self.rows[r]
        if key == "text":
            t = text.strip()
            if not t:
                return False
            if t == c.text:
                return True
            app.checkpoint()
            c.text = t
            c.words = []
        else:
            v = parse_time(text)
            if v is None:
                return False
            if key == "start":
                if v >= c.end - 0.1:
                    return False
                prev = self.rows[r - 1] if r > 0 else None
                if prev and v < prev.end - 1e-3:
                    return False
                app.checkpoint()
                end = c.end
                c.start = round(v, 3)
                c.dur = round(end - v, 3)
            else:
                if v <= c.start + 0.1:
                    return False
                nxt = self.rows[r + 1] if r + 1 < len(self.rows) else None
                if nxt and v > nxt.start + 1e-3:
                    return False
                app.checkpoint()
                c.dur = round(v - c.start, 3)
        app.after_edit(audio=False, refresh_props=False)
        return True

    def decorate(self, r, items):
        items["text"].setToolTip(self.rows[r].text)

    def _cell_moved(self, r, ci, pr, pc):
        if 0 <= r < len(self.rows):
            c = self.rows[r]
            self.panel.app.set_playhead(c.start + 0.01)
            self.set_active_row(r)


class SubPanel(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        from .library import CardButton, HelperGrid
        self.cards = HelperGrid([                          # v5.4：小卡片，一行四張（窄就兩張）
            CardButton("字幕檔 ▾", "import", self.file_menu, "匯入或匯出 SRT、VTT、LRC、ASS、TXT"),
            CardButton("工具 ▾", "wand", self.tool_menu, "尋找取代、自動斷行、補滿空白、翻譯、語音轉字幕"),
            CardButton("樣式 ▾", "text", self.style_menu, "勾選的字幕換樣式、動畫、位置、大小（沒勾就是全部）"),
            CardButton("時間 ▾", "clock", self.shift_menu, "勾選的字幕整批提早或延後（沒勾就是全部）"),
            CardButton("全選", "list", self.check_all, "全部勾選 / 全部取消"),
            CardButton("合併", "layers", self.merge, "勾選的幾句合成一句"),
            CardButton("拆開", "split", self.split, "勾選的每一句從中間拆成兩句"),
            CardButton("刪除", "cut", self.delete, "刪除勾選的字幕")], maxcols=4)
        v.addWidget(self.cards)
        v.setSpacing(6)
        self.find_row = QWidget()
        fr = QHBoxLayout(self.find_row)
        fr.setContentsMargins(0, 0, 0, 0)
        self.e_find = QLineEdit()
        self.e_find.setPlaceholderText("要找的字")
        self.e_repl = QLineEdit()
        self.e_repl.setPlaceholderText("換成")
        fr.addWidget(self.e_find, 1)
        fr.addWidget(self.e_repl, 1)
        fr.addWidget(_btn("全部取代", self.do_replace))
        self.find_row.hide()
        v.addWidget(self.find_row)
        self.table = SubTable(self)
        self.table.setToolTip("點一句，預覽和時間軸會跳到那裡。字幕格裡 Shift+Enter 換第二行（放翻譯）。")
        v.addWidget(self.table, 1)

    # ---------------------------------------------------------------- 資料
    def reload(self):
        self.table.load(subs.items_of(self.app.p))
        self.update_count()

    def update_count(self):
        n = len(self.table.rows)
        k = len(self.table.checked)
        self.app.right_title.setText(f"字幕（{n} 句" + (f"，已勾 {k} 句）" if k else "）"))

    def targets(self):
        cs = [c for c in self.table.rows if c.id in self.table.checked]
        return cs

    def targets_or_all(self):
        return self.targets() or list(self.table.rows)

    def _done(self, msg=""):
        self.app.after_edit(audio=False, refresh_props=False)
        self.reload()
        if msg:
            self.app.say(msg, "ok")

    # ---------------------------------------------------------------- 工具
    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "選字幕檔", self.app._start_dir(), subs.FILE_FILTER)
        if not path:
            return
        replace = True
        if self.table.rows:
            replace = self.app.confirm(f"字幕軌上已經有 {len(self.table.rows)} 句。要「取代」原本的字幕嗎？\n（按取消會加在原本字幕的後面）")
        self.app.checkpoint()
        try:
            n = subs.import_file(self.app.p, path, replace)
        except Exception as ex:
            self.app.say(f"看不懂這個字幕檔：{ex}", "error")
            return
        self._done(f"匯入 {n} 句字幕")

    def export_file(self):
        if not self.table.rows:
            self.app.say("還沒有字幕", "warn")
            return
        base = os.path.splitext(self.app.p.path or os.path.join(self.app._start_dir("out_dir"), self.app.p.name or "字幕"))[0]
        path, flt = QFileDialog.getSaveFileName(self, "存字幕檔", base + ".srt",
                                                "SRT 字幕 (*.srt);;WebVTT (*.vtt);;LRC 歌詞 (*.lrc);;純文字 (*.txt)")
        if not path:
            return
        subs.write(path, subs.as_tuples(self.app.p))
        self.app.say(f"已存：{os.path.basename(path)}", "ok")

    def file_menu(self):
        m = QMenu(self)
        m.addAction("匯入字幕檔…", self.import_file)
        m.addAction("匯出字幕檔…", self.export_file)
        m.exec(self.cursor().pos())

    def tool_menu(self):
        m = QMenu(self)
        m.addAction("★ 一鍵整理（簡轉繁、去贅字、去標點、斷行、樣式統一）", self.tidy)
        m.addAction("去掉贅字（嗯、呃、啊、那個…）", self.fillers)
        m.addSeparator()
        m.addAction("尋找取代", self.toggle_find)
        m.addAction("自動斷行（太長分兩行）", self.auto_break)
        m.addAction("補滿空白（兩句中間不要閃一下）", self.fill_gaps)
        m.addAction("去掉句尾標點", self.strip_punct)
        m.addAction("簡體轉繁體", self.to_trad)
        tr = m.addMenu("翻譯（Claude）")
        for t in ("翻譯字幕成英文", "翻譯字幕成日文", "翻譯字幕成韓文", "只要英文字幕", "字幕改錯字、加標點"):
            tr.addAction(t, lambda t=t: self._translate(t))
        m.addSeparator()
        m.addAction("語音轉字幕（AI）", self.app.ai_subtitles)
        m.addAction("歌詞自動對時間（AI）", self.app.ai_lyrics)
        m.exec(self.cursor().pos())

    def tidy(self):
        if not self.table.rows:
            self.app.say("還沒有字幕", "warn")
            return
        self.app.checkpoint()
        r = subs.tidy_all(self.targets_or_all(), 16 if self.app.p.ratio in ("9:16", "3:4") else 22)
        self._done("整理好了：" + "、".join(f"{k} {v} 句" for k, v in r.items() if v) if any(r.values())
                   else "字幕已經很整齊，不用改")

    def fill_gaps(self):
        self.app.checkpoint()
        n = subs.fill_gaps(self.app.p, self.targets_or_all())
        self._done(f"{n} 句延長到下一句開始，中間不會閃一下" if n else "句子中間沒有短空白，不用補")

    def fillers(self):
        self.app.checkpoint()
        n = subs.remove_fillers(self.targets_or_all())
        self._done(f"{n} 句去掉贅字")

    def strip_punct(self):
        self.app.checkpoint()
        n = subs.strip_punct(self.targets_or_all())
        self._done(f"{n} 句去掉句尾標點")

    def to_trad(self):
        self.app.checkpoint()
        n = subs.to_traditional(self.targets_or_all())
        self._done(f"{n} 句轉成繁體")

    def toggle_find(self):
        self.find_row.setVisible(not self.find_row.isVisible())
        if self.find_row.isVisible():
            self.e_find.setFocus()

    def do_replace(self):
        f = self.e_find.text()
        if not f:
            return
        self.app.checkpoint()
        n = subs.find_replace(self.targets_or_all(), f, self.e_repl.text())
        self._done(f"取代了 {n} 處")

    def translate_menu(self):
        m = QMenu(self)
        for t in ("翻譯字幕成英文", "翻譯字幕成日文", "翻譯字幕成韓文", "只要英文字幕", "字幕改錯字、加標點"):
            m.addAction(t, lambda t=t: self._translate(t))
        m.exec(self.cursor().pos())

    def _translate(self, task):
        if not self.table.rows:
            self.app.say("還沒有字幕", "warn")
            return
        if self.app.cfg.api_key:
            self.app.claude_api(task, "")
        else:
            self.app.say("沒有 Claude API 金鑰：先存「AI 交換包」，傳給 claude.ai，再把回覆匯入。", "warn")
            self.app.claude_pack(task, "")

    def auto_break(self):
        self.app.checkpoint()
        n = subs.auto_break(self.targets_or_all(), 16 if self.app.p.ratio in ("9:16", "3:4") else 22)
        self._done(f"{n} 句自動斷成兩行")

    def check_all(self):
        if len(self.table.checked) == len(self.table.rows):
            self.table.checked.clear()
        else:
            self.table.checked = {c.id for c in self.table.rows}
        self.table.refresh()
        self.update_count()

    def style_menu(self):
        from .text import TEXT_STYLES
        m = QMenu(self)
        for name in TEXT_STYLES:
            m.addAction(name, lambda n=name: self._style(n))
        m.addSeparator()
        sub = m.addMenu("文字動畫")
        from .textanim import CHAR_IN, LOOP
        for n in ["淡入", "逐字跳色", "卡拉OK填色"] + list(CHAR_IN)[:12]:
            sub.addAction("進場：" + n, lambda n=n: self._set("text_in", n))
        sub.addSeparator()
        for n in list(LOOP)[:10]:
            sub.addAction("循環：" + n, lambda n=n: self._set("text_loop", n))
        sub.addAction("循環：無", lambda: self._set("text_loop", "無"))
        pos = m.addMenu("位置")
        for label, y in (("畫面下方", 0.38), ("畫面中間", 0.0), ("畫面上方", -0.38)):
            pos.addAction(label, lambda y=y: self._set("y", y))
        size = m.addMenu("字的大小")
        for label, s in (("小", 44), ("中", 60), ("大", 76), ("特大", 96)):
            size.addAction(label, lambda s=s: self._set("font_size", s))
        m.exec(self.cursor().pos())

    def _style(self, name):
        from .text import TEXT_STYLES
        cs = self.targets_or_all()
        if not cs:
            return
        self.app.checkpoint()
        for c in cs:
            for k, v in TEXT_STYLES[name].items():
                setattr(c, k, v)
            c.text_style = name
        self._done(f"{len(cs)} 句換成「{name}」")

    def _set(self, key, val):
        cs = self.targets_or_all()
        if not cs:
            return
        self.app.checkpoint()
        for c in cs:
            setattr(c, key, val)
        self._done(f"{len(cs)} 句已更新")

    def shift_menu(self):
        m = QMenu(self)
        for s in (-2.0, -1.0, -0.5, -0.2, -0.1, 0.1, 0.2, 0.5, 1.0, 2.0):
            m.addAction(f"{'提早' if s < 0 else '延後'} {abs(s):g} 秒", lambda s=s: self._shift(s))
        m.exec(self.cursor().pos())

    def _shift(self, s):
        cs = self.targets_or_all()
        if not cs:
            return
        self.app.checkpoint()
        subs.shift(cs, s)
        subs.fix_overlaps(self.app.p)
        self._done(f"{len(cs)} 句{'提早' if s < 0 else '延後'} {abs(s):g} 秒")

    def merge(self):
        cs = self.targets()
        if len(cs) < 2:
            self.app.say("先勾選要合併的幾句（兩句以上）", "warn")
            return
        self.app.checkpoint()
        subs.merge(self.app.p, cs)
        self.table.checked.clear()
        self._done("已合併成一句")

    def split(self):
        cs = self.targets()
        if not cs:
            self.app.say("先勾選要拆開的句子", "warn")
            return
        self.app.checkpoint()
        n = sum(1 for c in cs if subs.split_one(self.app.p, c))
        self.table.checked.clear()
        self._done(f"拆開了 {n} 句")

    def delete(self):
        cs = self.targets()
        if not cs:
            self.app.say("先勾選要刪除的字幕", "warn")
            return
        if not self.app.confirm(f"確定刪除勾選的 {len(cs)} 句字幕？"):
            return
        self.app.checkpoint()
        ids = {c.id for c in cs}
        self.app.p.clips = [c for c in self.app.p.clips if c.id not in ids]
        self.table.checked.clear()
        self._done(f"刪除了 {len(cs)} 句")
