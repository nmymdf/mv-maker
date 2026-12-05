"""範本頁最上面的「自動成片」卡：選風格、長度、標題（Excel 式），按一下電腦自己當導演。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QVBoxLayout, QGridLayout, QLabel

from mvmaker.ui_table import ExcelTable, Col
from . import autodirector as AD

ROWS = [("style", "風格", "combo", AD.STYLES), ("length", "長度", "combo", AD.LENGTHS), ("title", "標題", "text", None)]


class AutoForm(ExcelTable):
    def __init__(self):
        super().__init__([Col("label", "項目", "label", 64), Col("value", "內容", "text", stretch=True)], row_height=38)
        self.form = {"style": AD.STYLES[0], "length": AD.LENGTHS[0], "title": ""}
        self.horizontalHeader().setVisible(False)
        self._cols = {}
        self.refresh()
        self.setFixedHeight(38 * len(ROWS) + 4)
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
        return list(ROWS[r][3] or [])

    def cell_text(self, r, key):
        if key == "label":
            return ROWS[r][1]
        v = self.form.get(ROWS[r][0], "")
        return v if v or ROWS[r][0] != "title" else "（用專案名稱）"

    def raw_text(self, r, ci):
        return self.form.get(ROWS[r][0], "")

    def set_value(self, r, key, text):
        k, _, kind, opts = ROWS[r]
        text = (text or "").strip()
        if kind == "combo" and text not in opts:
            return False
        if k == "title" and len(text) > 40:
            return False
        self.form[k] = text
        return True


def build(app, btn, heading):
    box = QFrame()
    box.setObjectName("card")
    v = QVBoxLayout(box)
    v.setContentsMargins(8, 8, 8, 8)
    v.setSpacing(5)
    v.addWidget(heading("★ 自動成片（電腦當導演）"))
    tip = QLabel("用「素材」裡的照片、影片和音樂：電腦自己看音樂挑範本、副歌放最好的畫面、統一色調、跨天加章節。"
                 "不用 AI 金鑰。")
    tip.setObjectName("muted")
    tip.setWordWrap(True)
    v.addWidget(tip)
    form = AutoForm()
    v.addWidget(form)
    g = QGridLayout()
    g.setSpacing(4)
    g.addWidget(btn("★ 開始自動成片", lambda: app.auto_film(form.form["style"], form.form["length"],
                                                          form.form["title"]), "gold"), 0, 0)
    g.addWidget(btn("📁 選素材資料夾", app.import_folder, tip="把一整個資料夾的照片、影片、音樂加進素材"), 1, 0)
    v.addLayout(g)
    box.form = form
    return box
