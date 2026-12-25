"""說明視窗（v5.9）：左邊目錄、上面搜尋、右邊內容，可以捲動、可以放大縮小。只給人看，不輸入資料。

以前按 F1 是把九百多行字放進一個不能捲的小視窗，五十幾個螢幕高，下面的（顯示卡狀態）根本看不到。
內容：data/manual/manual.md（說明書，和雲端那份同一份內容）、快速鍵、每一版新功能、顯示卡狀態。"""
import html
import os
import re

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QGuiApplication, QTextCursor, QTextDocument
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextBrowser, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout)

from .model import APP_NAME, VERSION


def manual_dir() -> str:
    from .ai_local import data_file
    f = data_file(os.path.join("manual", "manual.md"))
    return os.path.dirname(f) if f else ""


def _inline(s: str) -> str:
    s = html.escape(s, quote=False)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)


def md_html(md: str, img_w: int, c: dict) -> str:
    """說明書用到的 Markdown（標題、段落、清單、表格、粗體、圖）→ QTextBrowser 看得懂的 HTML。"""
    out, lines, i = [], md.split("\n"), 0
    while i < len(lines):
        ln = lines[i].rstrip()
        m = re.match(r"(#{2,3}) (.+)", ln)
        im = re.match(r"!\[(.*?)\]\((.+?)\)", ln)
        if m:
            tag = "h2" if len(m.group(1)) == 2 else "h3"
            out.append(f'<{tag} style="color:{c["head"]}">{_inline(m.group(2))}</{tag}>')
        elif im:
            from PySide6.QtGui import QImageReader
            sz = QImageReader(os.path.join(manual_dir(), im.group(2))).size()
            w = min(img_w, sz.width()) if sz.isValid() else img_w
            out.append(f'<p align="center"><img src="{im.group(2)}" width="{w}"><br>'
                       f'<span style="color:{c["dim"]}">{html.escape(im.group(1))}</span></p>')
        elif ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([x.strip() for x in lines[i].strip().strip("|").split("|")])
                i += 1
            t = [f'<table width="100%" cellspacing="0" cellpadding="8" border="1" style="border-collapse:collapse; border-color:{c["line"]}">']
            for k, r in enumerate(x for x in rows if not all(set(y) <= set("-: ") and y for y in x)):
                tag = "th" if k == 0 else "td"
                bg = f' bgcolor="{c["th"]}"' if k == 0 else ""
                t.append("<tr>" + "".join(f'<{tag} align="left"{bg}>{_inline(x)}</{tag}>' for x in r) + "</tr>")
            out.append("".join(t) + "</table><p></p>")
            continue
        elif re.match(r"(\d+\.|-) ", ln):
            tag = "ol" if ln[0].isdigit() else "ul"
            out.append(f"<{tag}>")
            while i < len(lines) and re.match(r"(\d+\.|-) ", lines[i]):
                out.append('<li style="margin-bottom:6px">' + _inline(re.sub(r"^(\d+\.|-) ", "", lines[i].rstrip())) + "</li>")
                i += 1
            out.append(f"</{tag}>")
            continue
        elif ln:
            out.append(f"<p>{_inline(ln)}</p>")
        i += 1
    return "\n".join(out)


class HelpWindow(QDialog):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.setWindowTitle("使用說明書")
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        scr = QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(1180, int(scr.width() * 0.9)), min(860, int(scr.height() * 0.88)))
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(10)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setObjectName("libsearch")
        self.search.setPlaceholderText("搜尋說明，例如：字幕、慢動作、YouTube")
        self.search.setMinimumHeight(40)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._next)
        top.addWidget(self.search, 1)
        self.b_copy = QPushButton("複製這一頁")
        self.b_copy.setMinimumHeight(40)
        self.b_copy.clicked.connect(self._copy)
        top.addWidget(self.b_copy)
        author = QLabel(f"作者：ArchieKUO　v{VERSION}")
        author.setObjectName("author")
        top.addWidget(author)
        v.addLayout(top)
        h = QHBoxLayout()
        h.setSpacing(10)
        self.toc = QTreeWidget()
        self.toc.setObjectName("libcats")
        self.toc.setHeaderHidden(True)
        self.toc.setFixedWidth(max(230, self.fontMetrics().horizontalAdvance("五分鐘做出第一支影片") + 70))
        self.toc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.toc.currentItemChanged.connect(lambda it, _old: it and self._show(it))
        h.addWidget(self.toc)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        self.view.setObjectName("helpview")
        h.addWidget(self.view, 1)
        v.addLayout(h, 1)
        self.pages = []                    # (目錄名稱, 組, 內容種類, 內容)
        self._build()

    # ------------------------------------------------------------ 內容
    def _build(self):
        d = manual_dir()
        md = open(os.path.join(d, "manual.md"), encoding="utf-8").read() if d else ""
        for part in re.split(r"(?m)^(?=## )", md):
            if part.strip():
                self.pages.append((part.split("\n")[0][3:].strip(), "說明書", "md", part))
        self.pages.append(("全部快速鍵", "快速鍵", "keys", ""))
        text = self.app.help_text()
        for part in re.split(r"(?m)^(?=【v[\d.]+ 新功能】)", text):
            m = re.match(r"【(v[\d.]+) 新功能】", part)
            if m:
                self.pages.append((m.group(1), "新功能", "text", part[m.end():].strip()))
        self.pages.append(("顯示卡狀態", "顯示卡", "gpu", ""))
        groups = {}
        for i, (name, grp, _k, _b) in enumerate(self.pages):
            if grp not in groups:
                g = groups[grp] = QTreeWidgetItem([grp])
                f = g.font(0)
                f.setBold(True)
                g.setFont(0, f)
                g.setFlags(Qt.ItemIsEnabled)
                self.toc.addTopLevelItem(g)
            it = QTreeWidgetItem([name])
            it.setData(0, Qt.UserRole, i)
            groups[grp].addChild(it)
        self.groups = groups
        for g, it in groups.items():
            it.setExpanded(g != "新功能")

    def _colors(self):
        dark = self.app.cfg.theme == "深色"
        return dict(head="#E8B84A" if dark else "#9A6A00", dim="#A7ABB5" if dark else "#666666",
                    line="#3A3F4B" if dark else "#CCCCCC", th="#2A2F3A" if dark else "#EEF1F6")

    def _html(self, i):
        name, _grp, kind, body = self.pages[i]
        c = self._colors()
        if kind == "md":
            return md_html(body, max(320, self.view.viewport().width() - 60), c)
        if kind == "keys":
            rows, cat = [], ""
            for a, b in self.app.key_rows():
                cat = a or cat
                for x in b.split("　"):
                    if x.strip():
                        k, _, t = self._split_key(x.strip())
                        rows.append(f"| {cat} | **{k}** | {t} |")
            return md_html("## 全部快速鍵\n\n| 分類 | 按鍵 | 作用 |\n|---|---|---|\n" + "\n".join(rows), 400, c)
        if kind == "gpu":
            return (f'<h2 style="color:{c["head"]}">顯示卡狀態</h2><p>有顯示卡就自動使用，不能用時自動改回 CPU。'
                    '要傳給 Claude 看，按上面的「複製這一頁」，再到對話貼上。</p>'
                    + "".join(f"<p>{html.escape(x)}</p>" for x in self.app.gpu_info_text().split("\n") if x.strip()))
        items, cur = [], ""
        for ln in body.split("\n"):
            if ln.startswith("‧") or not cur:
                if cur:
                    items.append(cur)
                cur = ln.lstrip("‧ ")
            else:
                cur += ln.strip()
        items.append(cur)
        return f'<h2 style="color:{c["head"]}">{name} 新功能</h2><ul>' + "".join(
            f'<li style="margin-bottom:10px">{html.escape(x)}</li>' for x in items if x) + "</ul>"

    @staticmethod
    def _split_key(x):
        """「Ctrl+Alt+F 說明…」→ (按鍵, "", 說明)；按鍵裡可以有「 / 」和 ↑↓←→。"""
        tok = r"(?:[A-Za-z0-9+=\-\[\],./~↑↓←→]*滾輪|空白鍵|[A-Za-z0-9+=\-\[\],./~↑↓←→]+)"
        m = re.match(rf"({tok}(?:(?: / | 或 ){tok})*)\s+(.*)", x)
        if not m and " = " in x:
            return tuple(x.partition(" = "))
        return (m.group(1), "", m.group(2)) if m else ("", "", x)

    # ------------------------------------------------------------ 動作
    def open_page(self, page):
        g = self.groups.get(page) or self.groups["說明書"]
        self.search.clear()
        self.show()
        self.raise_()
        self.activateWindow()
        g.setExpanded(True)
        self.toc.setCurrentItem(g.child(0))
        self._show(g.child(0))

    def open_at(self, name):
        g = self.groups["說明書"]
        for k in range(g.childCount()):
            it = g.child(k)
            t, _g, _k, body = self.pages[it.data(0, Qt.UserRole)]
            if t == name or f"### {name}" in body:
                self.toc.setCurrentItem(it)
                self._show(it)
                if t != name and self.view.find(name):
                    self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().value() + self.view.cursorRect().top() - 20)
                return

    def _show(self, it):
        i = it.data(0, Qt.UserRole)
        if i is None:
            return
        self.cur = i
        self.view.document().setBaseUrl(QUrl.fromLocalFile(manual_dir() + "/"))
        self.view.setHtml(self._html(i))
        self.view.document().setDocumentMargin(16)
        self.view.moveCursor(QTextCursor.Start)
        if self.search.text().strip():
            self._next()

    def _plain(self, i):
        d = QTextDocument()
        d.setHtml(self._html(i))
        return d.toPlainText()

    def _filter(self, s):
        """打字搜尋：目錄只留有這個字的頁，自動翻到第一頁並標出來。"""
        s = s.strip().lower()
        first = None
        for g, top in self.groups.items():
            n = 0
            for k in range(top.childCount()):
                it = top.child(k)
                i = it.data(0, Qt.UserRole)
                name, _g, kind, body = self.pages[i]
                hit = not s or s in name.lower() or s in (body if kind in ("md", "text") else self._plain(i)).lower()
                it.setHidden(not hit)
                n += hit
                if hit and s and first is None:
                    first = it
            top.setHidden(not n)
            top.setExpanded(bool(s) or g != "新功能")
        if first is not None:
            if self.toc.currentItem() is first:
                self._show(first)
            else:
                self.toc.setCurrentItem(first)

    def _next(self):
        s = self.search.text().strip()
        if s and not self.view.find(s):
            self.view.moveCursor(QTextCursor.Start)
            self.view.find(s)

    def _copy(self):
        QGuiApplication.clipboard().setText(self._plain(self.cur))
        self.app.say("已複製這一頁的說明，可以貼到對話或文件裡", "ok")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if getattr(self, "cur", None) is not None and self.pages[self.cur][2] == "md":
            y = self.view.verticalScrollBar().value()
            self.view.setHtml(self._html(self.cur))
            self.view.document().setDocumentMargin(16)
            self.view.verticalScrollBar().setValue(y)
