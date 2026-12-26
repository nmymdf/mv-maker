"""爆款頁下面的「剪同款」：選好一款範本 → 素材放進格子（拖進來或自動放）→ ★ 做成影片。"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon, QPixmap, QColor, QPainter, QFont
from PySide6.QtWidgets import (QFrame, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QListWidget, QListWidgetItem,
                               QAbstractItemView, QSizePolicy)

MIME = "application/x-av-media"
TH = QSize(72, 40)


def _empty_icon(k):
    pm = QPixmap(TH)
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.setPen(QColor(200, 170, 90))
    p.drawRoundedRect(1, 1, TH.width() - 3, TH.height() - 3, 6, 6)
    f = QFont()
    f.setPointSize(11)
    f.setBold(True)
    p.setFont(f)
    p.drawText(pm.rect(), Qt.AlignCenter, f"＋ {k}")
    p.end()
    return QIcon(pm)


class SlotStrip(QListWidget):
    """一格一段素材；可以從「素材」清單拖進來，也可以在格子之間拖曳換順序。"""

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.setViewMode(QListWidget.IconMode)
        self.setFlow(QListWidget.LeftToRight)
        self.setWrapping(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setIconSize(TH)
        self.setGridSize(QSize(TH.width() + 6, TH.height() + 6))
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setFixedHeight(TH.height() + 6 + 22)
        self.setToolTip("把左邊「素材」裡的照片影片拖進格子（可以一次拖好幾個）；格子之間可以拖曳換順序；選一格按 Delete 清空")

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME) or e.mimeData().hasUrls() or e.source() is self:
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if e.mimeData().hasFormat(MIME) or e.mimeData().hasUrls() or e.source() is self:
            e.acceptProposedAction()
        else:
            e.ignore()

    def dropEvent(self, e):
        pos = e.position().toPoint() if hasattr(e, "position") else e.pos()
        it = self.itemAt(pos)
        at = self.row(it) if it else None
        if e.source() is self:
            src = self.currentRow()
            if src >= 0 and at is not None and at != src:
                self.panel.swap(src, at)
            e.acceptProposedAction()
            return
        if e.mimeData().hasFormat(MIME):
            paths = bytes(e.mimeData().data(MIME)).decode("utf-8").split("\n")
        else:       # 從檔案總管直接拖進來：順便加到素材
            paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
            app = self.panel.app
            new = [p for p in paths if p not in app.p.media]
            if new:
                app.p.media.extend(new)
                app.library.refresh_media()
        self.panel.drop(paths, at)
        e.acceptProposedAction()

    def contextMenuEvent(self, e):
        """右鍵：換成素材裡的另一張 / 往前 / 往後 / 清空這格。"""
        from PySide6.QtWidgets import QMenu
        it = self.itemAt(e.pos())
        if it is None:
            return
        k = self.row(it)
        p = self.panel
        m = QMenu(self)
        sub = m.addMenu("換成…")
        from mvmaker.core import IMAGE_EXT, VIDEO_EXT
        ms = [x for x in p.app.p.media if os.path.splitext(x)[1].lower() in (IMAGE_EXT | VIDEO_EXT)]
        for path in ms[:60]:
            sub.addAction(os.path.basename(path), lambda path=path: p.drop([path], k))
        if not ms:
            sub.setEnabled(False)
        m.addSeparator()
        a1 = m.addAction("◀ 往前移一格", lambda: p.swap(k, k - 1))
        a1.setEnabled(k > 0)
        a2 = m.addAction("往後移一格 ▶", lambda: p.swap(k, k + 1))
        a2.setEnabled(k < len(p.slots) - 1)
        m.addSeparator()
        m.addAction("清空這一格", lambda: p.clear_slot(k))
        m.exec(e.globalPos())

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.currentRow() >= 0:
            self.panel.clear_slot(self.currentRow())
            return
        super().keyPressEvent(e)


class HotPanel(QFrame):
    def __init__(self, app, btn, heading=None):
        super().__init__()
        self.app = app
        self.name = ""
        self.slots: list[str] = []
        self.setObjectName("card")
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 6, 8, 6)
        v.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.title = QLabel("剪同款")
        self.title.setObjectName("gold_note")
        top.addWidget(self.title)
        self.need = QLabel("點一下範本看示範，素材拖進格子")
        self.need.setObjectName("muted")
        self.need.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)      # 放不下就切掉，不要把示範畫面擠小（全文在提示裡）
        top.addStretch(1)
        top.addWidget(btn("⇣ 自動放", self.auto_fill, tip="照拍攝時間，把「素材」裡的照片影片放進格子（有選取就用選取的）"))
        top.addWidget(btn("清空", self.clear_all, tip="把格子清空（不會刪掉素材）"))
        self.b_prev = btn("▶ 預覽", self.preview_mine, tip="用格子裡的照片先看看效果（不會改到時間軸）")
        top.addWidget(self.b_prev)
        self.go = btn("★ 做成影片", self.make, "gold", tip="用格子裡的素材做成這一款（格子空著就用全部素材）")
        top.addWidget(self.go)
        v.addLayout(top)
        self.strip = SlotStrip(self)
        v.addWidget(self.strip)
        v.addWidget(self.need)
        self._thumbs = {}
        self.refresh()

    # ---- 範本
    def set_template(self, name):
        from . import hot
        if name not in hot.HOT:
            return
        keep = [s for s in self.slots if s]
        self.name = name
        n = max(2, min(30, hot.slot_count(name)))
        self.slots = (keep + [""] * n)[:max(n, len(keep))]
        self.title.setText("剪同款")               # 名字上面標題已經有了
        self.need.setText(hot.need_text(name).replace("（有音樂就跟著歌重複到結束）", "") + "　" + hot.need_hint(name))
        self.title.setToolTip(name)
        self.need.setToolTip(self.need.text() + "\n" + hot.HOT[name]["desc"] + "\n有音樂就跟著歌重複到結束")
        self.refresh()

    # ---- 格子
    def _icon(self, path, k=0):
        if (path, k) in self._thumbs:
            return self._thumbs[(path, k)]
        from .library import _media_thumb, media_kind
        ic = None
        try:
            img = _media_thumb(path, media_kind(path) or "photo")
            if img is not None:
                pm = QPixmap.fromImage(img).scaled(TH, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                pm = pm.copy(0, 0, TH.width(), TH.height())
                p = QPainter(pm)
                p.fillRect(0, 0, 22, 18, QColor(0, 0, 0, 170))
                f = QFont()
                f.setPointSize(10)
                f.setBold(True)
                p.setFont(f)
                p.setPen(QColor(245, 205, 90))
                p.drawText(0, 0, 22, 18, Qt.AlignCenter, str(k))
                p.end()
                ic = QIcon(pm)
        except Exception:
            ic = None
        self._thumbs[(path, k)] = ic
        return ic

    def refresh(self):
        self.strip.clear()
        for k, s in enumerate(self.slots, 1):
            it = QListWidgetItem("")
            ic = self._icon(s, k) if s else None
            it.setIcon(ic or _empty_icon(k))
            it.setToolTip(f"第 {k} 段：" + (os.path.basename(s) if s else "空的，把素材拖進來"))
            self.strip.addItem(it)
        filled = sum(1 for s in self.slots if s)
        self.go.setText(f"★ 做成影片 {filled}/{len(self.slots)}" if filled else "★ 做成影片")
        self.go.setEnabled(bool(self.name))

    def drop(self, paths, at=None):
        from .library import media_kind
        paths = [p for p in paths if p and media_kind(p) in ("photo", "video")]
        if not paths:
            return
        if not self.slots:
            self.slots = [""] * len(paths)
        i = at if at is not None else next((k for k, s in enumerate(self.slots) if not s), len(self.slots))
        for pth in paths:
            if i >= len(self.slots):
                self.slots.append("")
            self.slots[i] = pth
            i += 1
        self.refresh()

    def swap(self, a, b):
        self.slots[a], self.slots[b] = self.slots[b], self.slots[a]
        self.refresh()
        self.strip.setCurrentRow(b)

    def clear_slot(self, k):
        if 0 <= k < len(self.slots):
            self.slots[k] = ""
            self.refresh()

    def clear_all(self):
        self.slots = [""] * len(self.slots)
        self.refresh()

    def auto_fill(self):
        from mvmaker.core import IMAGE_EXT, VIDEO_EXT
        sel = self.app.library.selected_media() if hasattr(self.app.library, "selected_media") else []
        media = [m for m in (sel or self.app.p.media) if os.path.splitext(m)[1].lower() in (IMAGE_EXT | VIDEO_EXT)]
        if not media:
            self.app.say("先在左邊「素材」匯入照片或影片，再按「自動放」", "warn")
            return
        if not self.slots:
            self.slots = [""] * len(media)
        # 依拍攝時間排（沒有時間就照匯入順序）
        from .tpl2 import _shot_time
        media = sorted(media, key=lambda m: (_shot_time(m) or 0, media.index(m)))
        n = len(self.slots)
        self.slots = list(media) + [""] * max(0, n - len(media))
        self.refresh()

    def preview_mine(self):
        """用格子裡的照片在上面的示範畫面播一次（不動時間軸）。"""
        media = [s for s in self.slots if s]
        if not self.name:
            self.app.say("先點上面一款爆款範本", "warn")
            return
        if not media:
            self.app.say("格子還是空的：把素材拖進格子，或按「⇣ 自動放」", "warn")
            return
        from . import demo
        import zlib
        ratio = self.app.p.ratio
        key = f"{self.name}|{zlib.crc32(chr(10).join(media + [ratio]).encode('utf-8')) & 0xFFFFFF}"
        demo.MY_MEDIA[key] = media
        demo.MY_RATIO[key] = ratio
        dv = self.app.demo_view
        keep = self.name
        dv.show_demo("hotmy", key)
        dv.title.setText(f"用我的照片預覽：「{keep}」（{len(media)} 段素材，沒有聲音）")
        self.name = keep
        self.setVisible(True)

    def make(self):
        if not self.name:
            self.app.say("先點上面一款爆款範本", "warn")
            return
        media = [s for s in self.slots if s]
        self.app.hot_film(self.name, media or None)
