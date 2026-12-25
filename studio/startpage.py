"""開始畫面（v5.9）：打開 App 先問想做什麼，下面列出最近做的影片。沒有輸入欄位，只有大按鈕。"""
from __future__ import annotations

import json
import os
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

WAYS = [("★ 用照片做影片", "選一個資料夾，自動分段、配樂、加轉場", "photos"),
        ("幫一首歌做 MV", "選歌、歌詞和照片，字幕跟著唱", "mv"),
        ("自己剪影片", "匯入照片影片，自己排順序", "edit"),
        ("套流行範本", "看到喜歡的，放進照片就完成", "template")]


def when_text(ts: float) -> str:
    t, n = time.localtime(ts), time.localtime()
    if t[:3] == n[:3]:
        return time.strftime("今天 %H:%M", t)
    return time.strftime("%m/%d" if t[0] == n[0] else "%Y/%m/%d", t).lstrip("0").replace("/0", "/")


def long_text(d: float) -> str:
    m, s = divmod(int(round(d)), 60)
    return (f"{m} 分 {s} 秒" if s else f"{m} 分") if m else f"{s} 秒"


def recent_list(qs, n=3) -> list:
    """最近的專案 [(名稱, 時間・長度, 路徑)]；檔案不在了、讀不懂的跳過。"""
    out = []
    for p in json.loads(qs.value("recent", "[]") or "[]"):
        try:
            d = json.loads(open(p, encoding="utf-8").read())
            dur = max((c["start"] + c["dur"] for c in d.get("clips", [])), default=0)
            name = d.get("name") or ""
            if name in ("", "未命名專案"):
                name = os.path.splitext(os.path.basename(p))[0]
            out.append((name, f"{when_text(os.path.getmtime(p))}・{long_text(dur)}", p))
        except Exception:
            continue
        if len(out) >= n:
            break
    return out


class BigCard(QPushButton):
    def __init__(self, title, sub, fn, gold=False, small=False):
        super().__init__()
        self.setObjectName("startgold" if gold else "startcard")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        v = QVBoxLayout(self)
        m = 14 if small else 26
        v.setContentsMargins(m, 10, m, 10)
        v.setSpacing(4)
        v.addStretch(1)
        self.t = QLabel(title)
        self.t.setObjectName("startname" if small else "starttitlegold" if gold else "starttitle")
        v.addWidget(self.t)
        self.s = None
        if sub:
            self.s = QLabel(sub)
            self.s.setObjectName("muted")
            self.s.setWordWrap(True)
            v.addWidget(self.s)
        else:
            self.t.setAlignment(Qt.AlignCenter)
        v.addStretch(1)
        for l in (self.t, self.s):
            if l is not None:
                l.setAttribute(Qt.WA_TransparentForMouseEvents)
                l.setMinimumWidth(0)
                l.setStyleSheet("background: transparent;")
        self.full = title
        self.clicked.connect(lambda _=False: fn())
        if small:
            self.setMaximumHeight(int(self.fontMetrics().height() * 6))

    def sizeHint(self):
        return self.layout().sizeHint()

    def minimumSizeHint(self):
        s = self.layout().minimumSize()
        s.setWidth(80)
        return s

    def resizeEvent(self, e):
        super().resizeEvent(e)
        m = self.layout().contentsMargins()
        self.t.setText(self.t.fontMetrics().elidedText(self.full, Qt.ElideRight, max(40, self.width() - m.left() - m.right())))


class StartPage(QFrame):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setObjectName("panel")
        o = QVBoxLayout(self)
        o.setContentsMargins(4, 4, 4, 4)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        o.addWidget(sc)
        w = QWidget()
        sc.setWidget(w)
        h = QHBoxLayout(w)
        h.setContentsMargins(20, 0, 20, 0)
        h.addStretch(1)
        mid = QWidget()
        mid.setMaximumWidth(1500)
        h.addWidget(mid, 30)
        h.addStretch(1)
        v = QVBoxLayout(mid)
        v.setContentsMargins(0, 24, 0, 24)
        v.setSpacing(16)
        head = QLabel("今天想做什麼影片？")
        head.setObjectName("startask")
        head.setAlignment(Qt.AlignCenter)
        v.addWidget(head)
        g = QGridLayout()
        g.setSpacing(18)
        self.ways = {}
        for i, (t, s, k) in enumerate(WAYS):
            b = self.ways[k] = BigCard(t, s, lambda k=k: app.start_way(k), gold=i == 0)
            g.addWidget(b, i // 2, i % 2)
        for i in (0, 1):
            g.setColumnStretch(i, 1)
            g.setRowStretch(i, 1)
        v.addLayout(g, 5)
        self.lab = QLabel("繼續上次的")
        self.lab.setObjectName("h1")
        v.addWidget(self.lab)
        self.row = QHBoxLayout()
        self.row.setSpacing(16)
        v.addLayout(self.row, 2)
        self.recents = []

    def load(self):
        while self.row.count():
            x = self.row.takeAt(0).widget()
            if x:
                x.hide()
                x.deleteLater()
        a = self.app
        self.recents = []
        cur = a.p.path
        if a.p.clips:                                        # 現在開著的（自動存檔裡的）放第一個
            nm = a.p.name if a.p.name not in ("", "未命名專案") else "剛才的影片"
            try:
                ts = os.path.getmtime(a.autosave_path())
            except OSError:
                ts = time.time()
            self.recents.append((nm, f"{when_text(ts)}・{long_text(a.p.duration())}", None))
        same = os.path.normcase(os.path.abspath(cur)) if cur and self.recents else ""
        self.recents += [r for r in recent_list(a.qs, 4) if os.path.normcase(os.path.abspath(r[2])) != same]
        self.recents = self.recents[:3]
        self.lab.setText("繼續上次的" if self.recents else "以前的專案")
        for n, s, p in self.recents:
            self.row.addWidget(BigCard(n, s, lambda p=p: a.start_continue(p), small=True), 1)
        self.row.addWidget(BigCard("開啟其他專案…", "", lambda: a.start_continue("?"), small=True), 1)
        for _ in range(3 - len(self.recents)):
            sp = QWidget()
            sp.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            self.row.addWidget(sp, 1)
