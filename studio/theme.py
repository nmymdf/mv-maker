"""深色金色主題（也有淺色）。"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QColor, QPalette, QPixmap, QPainter, QPen

GOLD = "#E8B84A"

DARK = dict(bg="#131417", panel="#1A1C21", panel2="#22252C", panel3="#2A2E36", border="#2E323B",
            text="#EDEDED", text2="#A9ACB4", text3="#7C8089", accent="#3B82F6", gold=GOLD,
            track="#17191D", track_alt="#1B1E23", ruler="#1F2228")
LIGHT = dict(bg="#ECEDF0", panel="#F7F7F9", panel2="#FFFFFF", panel3="#E6E8EC", border="#D2D5DB",
             text="#1A1B1E", text2="#555A63", text3="#7E838C", accent="#2563EB", gold="#B8860B",
             track="#F2F3F5", track_alt="#E9EBEE", ruler="#E2E4E8")

CLIP_COLORS = {"video": "#2F5F9E", "photo": "#8A6A3D", "audio": "#1F6B4F", "text": "#6B46A8", "color": "#55606E",
               "adjust": "#8C3B5A", "element": "#2E7D7A", "card": "#9C5A1E"}

C = dict(DARK)


def set_mode(dark: bool):
    C.clear()
    C.update(DARK if dark else LIGHT)


def _check_images(d: str, dark: bool):
    out = []
    for checked in (False, True):
        path = os.path.join(d, f"av_chk_{'d' if dark else 'l'}_{int(checked)}.png").replace("\\", "/")
        pm = QPixmap(48, 48)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        if checked:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(C["accent"]))
            p.drawRoundedRect(3, 3, 42, 42, 9, 9)
            pen = QPen(QColor("white"), 6)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.drawPolyline([QPoint(13, 25), QPoint(21, 33), QPoint(36, 15)])
        else:
            p.setPen(QPen(QColor(C["text3"]), 4))
            p.setBrush(QColor(C["panel2"]))
            p.drawRoundedRect(4, 4, 40, 40, 8, 8)
        p.end()
        pm.save(path)
        out.append(path)
    return out


def palette() -> QPalette:
    pal = QPalette()
    m = {QPalette.Window: C["bg"], QPalette.Base: C["panel2"], QPalette.AlternateBase: C["panel3"],
         QPalette.WindowText: C["text"], QPalette.Text: C["text"], QPalette.ButtonText: C["text"],
         QPalette.Button: C["panel3"], QPalette.Mid: C["border"], QPalette.PlaceholderText: C["text3"],
         QPalette.ToolTipBase: C["panel3"], QPalette.ToolTipText: C["text"], QPalette.Highlight: C["accent"],
         QPalette.HighlightedText: "#FFFFFF", QPalette.BrightText: "#FFFFFF", QPalette.Link: C["accent"]}
    for r, col in m.items():
        pal.setColor(r, QColor(col))
    for r in (QPalette.ButtonText, QPalette.Text, QPalette.WindowText):
        pal.setColor(QPalette.Disabled, r, QColor(C["text3"]))
    return pal


def stylesheet(tmpdir: str, dark: bool, scale: float = 1.0) -> str:
    return _scale_pt(_stylesheet(tmpdir, dark), scale)


def _scale_pt(css: str, scale: float) -> str:
    import re
    if abs(scale - 1.0) < 1e-3:
        return css
    css = re.sub(r"(\d+)pt", lambda m: f"{max(9, round(int(m.group(1)) * scale))}pt", css)
    # 留白也跟著縮放（比較緊湊 → 工作區比較大）；細線（3px 以下）不變
    return re.sub(r"(?<![\w.])(\d+)px", lambda m: f"{m.group(1) if int(m.group(1)) <= 3 else max(2, round(int(m.group(1)) * scale))}px", css)


def _stylesheet(tmpdir: str, dark: bool) -> str:
    unchk, chk = _check_images(tmpdir, dark)
    c = C
    return f"""
    QWidget {{ font-size: 13pt; color: {c['text']}; }}
    QMainWindow, QWidget#root {{ background: {c['bg']}; }}
    QFrame#topbar {{ background: {c['panel']}; border-bottom: 1px solid {c['border']}; }}
    QFrame#panel {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 10px; }}
    QFrame#card {{ background: transparent; border: 1px solid {c['gold']}; border-radius: 8px; }}
    QScrollArea#railscroll {{ background: transparent; border: none; }}
    QScrollArea#railscroll > QWidget > QWidget {{ background: transparent; }}
    QFrame#rail {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 10px; }}
    QFrame#tlbar {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 10px; }}
    QFrame#guidecard {{ margin-top: 5px; background: {c['panel2']}; border: 2px solid {c['gold']}; border-radius: 10px; }}
    QLabel#guidetitle {{ font-size: 16pt; font-weight: bold; color: {c['gold']}; }}
    QLabel#guidestep {{ font-weight: bold; }}
    QLabel#guidenum {{ background: #20B8A0; color: #06231F; font-weight: bold; }}
    QFrame#guideline {{ background: {c['border']}; border: none; }}
    QPushButton#guidebtn, QPushButton#guidegold {{ padding: 2px 14px; min-height: 28px; border-radius: 7px; }}
    QPushButton#guidegold {{ background: {c['gold']}; color: #2A1D00; border: none; font-weight: bold; }}
    QPushButton#guidegold:hover {{ background: #F3C862; }}
    QPushButton#guidegold:disabled {{ background: {c['panel3']}; color: {c['text3']}; }}
    QPushButton#guiderow {{ text-align: left; padding: 4px 12px; min-height: 30px; border: none; border-radius: 6px; background: transparent; }}
    QPushButton#guiderow:hover {{ background: {c['panel3']}; }}
    QLineEdit#findbox {{ padding: 4px 12px; min-height: 28px; border-radius: 8px; background: {c['panel2']}; border: 1px solid {c['border']}; }}
    QLineEdit#findbox:focus {{ border: 2px solid #20C9B4; }}
    QFrame#findpop {{ background: {c['panel2']}; border: 1px solid #20C9B4; border-radius: 8px; }}
    QListWidget#findlist::item {{ border-radius: 6px; padding: 0; }}
    QListWidget#findlist::item:selected {{ background: {c['panel3']}; border: none; }}
    QLabel#findname {{ font-weight: bold; background: transparent; }}
    QFrame#aicard {{ background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: 10px; }}
    QFrame#aiswitch {{ background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: 10px; }}
    QFrame#aiswitch[on="true"] {{ border: 1px solid #20B8A0; }}
    QFrame#aiswitch[on="bad"] {{ border: 1px dashed {c['border']}; }}
    QFrame#aiswitch QLabel {{ background: transparent; }}
    QFrame#aiswitch QLabel:disabled {{ color: {c['text3']}; }}
    QLabel#aiwarn {{ color: {c['gold']}; }}
    QFrame#askme {{ background: #1C4E45; border: none; border-radius: 10px; margin-left: 36px; }}
    QFrame#askme QLabel {{ color: white; }}
    QLabel#aistep {{ font-weight: bold; }}
    QFrame#aicard QCheckBox {{ spacing: 10px; }}
    QFrame#helptip {{ background: {c['panel2']}; border: 2px solid {c['gold']}; border-radius: 12px; }}
    QFrame#homepage {{ background: {c['bg']}; border: none; }}
    QFrame#homeside {{ background: {c['panel']}; border: none; border-right: 1px solid {c['border']}; }}
    QPushButton#homenew {{ background: {c['gold']}; color: #1B1508; border: none; border-radius: 9px; font-size: 15pt; font-weight: bold; min-height: 46px; }}
    QPushButton#homenew:hover {{ background: #F3C862; }}
    QPushButton#homenav {{ text-align: left; padding: 0 10px 0 48px; min-height: 46px; border: none; border-radius: 9px; background: transparent; color: {c['text2']}; font-size: 14pt; }}
    QPushButton#homenav:hover {{ background: {c['panel3']}; color: {c['text']}; }}
    QPushButton#homenav:checked {{ background: {c['panel3']}; color: #20B8A0; font-weight: bold; }}
    QPushButton#homelink {{ border: none; background: transparent; color: {c['text2']}; padding: 2px 4px; min-height: 0; }}
    QPushButton#homelink:hover {{ color: {c['gold']}; }}
    QFrame#jobbar {{ background: {c['panel']}; border-top: 1px solid {c['border']}; }}
    QLabel#appTitle {{ font-size: 17pt; font-weight: bold; }}
    QLabel#author {{ color: {c['gold']}; font-style: italic; font-size: 13pt; }}
    QLabel#h2 {{ font-size: 14pt; font-weight: bold; }}
    QLabel#h1 {{ font-size: 20pt; font-weight: bold; }}
    QLabel#h3 {{ font-size: 13pt; font-weight: bold; color: {c['gold']}; padding-top: 4px; }}
    QLabel#muted {{ color: {c['text2']}; }}
    QFrame#vsep {{ color: {c['border']}; max-width: 1px; margin: 4px 4px; }}
    QLabel#gold_note {{ color: {c['gold']}; font-weight: bold; }}
    QLabel#time {{ font-size: 13pt; font-family: Consolas, 'Courier New', monospace; }}
    QLabel#status {{ font-size: 13pt; padding: 3px 10px; border-radius: 8px; }}
    QLabel#status[kind="error"] {{ color: #FFFFFF; background: #C0392B; font-weight: bold; }}
    QLabel#status[kind="warn"] {{ color: #2A1D00; background: {c['gold']}; font-weight: bold; }}
    QLabel#status[kind="ok"] {{ color: #FFFFFF; background: #2E7D4F; font-weight: bold; }}
    QPushButton {{ padding: 6px 14px; border-radius: 8px; border: 1px solid {c['border']}; background: {c['panel3']};
                   min-height: 32px; }}
    QPushButton:hover {{ border-color: {c['gold']}; }}
    QPushButton:pressed {{ background: {c['panel2']}; }}
    QPushButton:disabled {{ color: {c['text3']}; }}
    QPushButton:checked {{ background: {c['accent']}; color: white; border-color: {c['accent']}; font-weight: bold; }}
    QPushButton#gold {{ background: {c['gold']}; color: #2A1D00; border: none; font-weight: bold; }}
    QPushButton#gold:hover {{ background: #F3C862; }}
    QPushButton#gold:disabled {{ background: {c['panel3']}; color: {c['text3']}; }}
    QPushButton#danger:disabled {{ border-color: {c['border']}; color: {c['text3']}; }}
    QPushButton#goldline {{ border: 1px solid {c['gold']}; color: {c['gold']}; background: transparent; }}
    QPushButton#goldline:hover {{ background: {c['panel3']}; }}
    QPushButton#danger {{ border: 1px solid #E05A5A; color: #E05A5A; background: transparent; }}
    QPushButton#danger:hover {{ background: #4A1B1B; color: #FFB0B0; }}
    QPushButton#cat {{ padding: 5px 12px; border-radius: 6px; text-align: left; border: 1px solid {c['gold']};
                      color: {c['gold']}; font-weight: bold; }}
    QPushButton#ai {{ text-align: left; padding: 10px 14px; background: {c['panel2']}; }}
    QPushButton#ai:hover {{ border-color: {c['gold']}; background: {c['panel3']}; }}
    QPushButton#tpl {{ text-align: left; padding: 8px 14px; background: {c['panel2']}; border-left: 4px solid {c['gold']}; }}
    QPushButton#tpl:hover {{ border-color: {c['gold']}; background: {c['panel3']}; }}
    QPushButton#rail {{ border: none; background: transparent; color: {c['text2']}; padding: 3px 2px;
                        font-size: 11pt; min-height: 36px; }}
    QPushButton#rail:checked {{ color: {c['gold']}; background: {c['panel3']}; font-weight: bold; }}
    QPushButton#menubtn {{ background: transparent; border: none; padding: 4px 10px; min-height: 28px; }}
    QPushButton#menubtn:hover {{ background: {c['panel3']}; }}
    QFrame#libtabs {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 10px; }}
    QPushButton#libtab {{ border: none; background: transparent; padding: 0; min-height: 0; border-radius: 6px; }}
    QPushButton#libtab:hover {{ background: {c['panel3']}; }}
    QPushButton#libtab:checked {{ background: transparent; border: none; }}
    QTreeWidget#libcats {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 10px; padding: 4px 2px; }}
    QTreeWidget#libcats {{ outline: 0; show-decoration-selected: 0; }}
    QTreeWidget#libcats::item {{ padding: 3px 4px; border-radius: 6px; }}
    QTreeWidget#libcats::item:selected {{ background: {c['panel3']}; color: {c['text']}; }}
    QTreeWidget#libcats::item:hover {{ background: {c['panel2']}; }}
    QPushButton#libsmall {{ padding: 2px 9px; min-height: 24px; border-radius: 8px; background: {c['panel2']}; }}
    QPushButton#libsmall:hover {{ border-color: {c['gold']}; background: {c['panel3']}; }}
    QFrame#mixstrip {{ background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: 8px; }}
    QFrame#mixmaster {{ background: {c['panel2']}; border: 1px solid {c['gold']}; border-radius: 8px; }}
    QLineEdit#numcell {{ padding: 2px 6px; min-height: 24px; border-radius: 6px; border: 1px solid {c['border']}; background: {c['panel']}; }}
    QLineEdit#numcell:focus {{ border: 2px solid #20C9B4; }}
    QPushButton#mixmute, QPushButton#mixsolo {{ padding: 0; min-height: 28px; border-radius: 6px; }}
    QPushButton#mixmute:checked {{ background: #C0392B; border-color: #C0392B; color: white; }}
    QPushButton#mixsolo:checked {{ background: {c['gold']}; border-color: {c['gold']}; color: #2A1D00; }}
    QPushButton#helper {{ padding: 0; min-height: 0; border-radius: 8px; background: {c['panel2']}; }}
    QPushButton#helper:hover {{ border-color: #20C9B4; background: {c['panel3']}; }}
    QPushButton#helpergold {{ padding: 0; min-height: 0; border-radius: 8px; border: none; background: {c['gold']}; }}
    QPushButton#helpergold:hover {{ background: #F3C862; }}
    QLineEdit#libsearch {{ padding: 4px 10px; border-radius: 8px; background: {c['panel2']}; border: 1px solid {c['border']}; }}
    QPushButton#tool {{ background: transparent; border: 1px solid transparent; padding: 4px 10px; }}
    QPushButton#tool:hover {{ border-color: {c['border']}; background: {c['panel3']}; }}
    QPushButton#tool:checked {{ background: {c['panel3']}; color: {c['gold']}; border-color: {c['gold']}; }}
    QPushButton#big {{ font-size: 16pt; font-weight: bold; padding: 2px 8px; min-width: 28px; }}
    QPushButton#seg {{ border-radius: 0; padding: 6px 10px; }}
    QPushButton#dest {{ text-align: left; border: 1px solid {c['border']}; border-radius: 10px; background: {c['panel2']}; padding: 0; min-height: 3.5em; }}
    QPushButton#dest:hover {{ border-color: #20C9B4; }}
    QPushButton#dest:checked {{ border: 2px solid #20C9B4; background: rgba(32,201,180,0.18); }}
    QLabel#destname {{ font-size: 14pt; font-weight: bold; background: transparent; }}
    QLabel#destsub {{ color: {c['text2']}; background: transparent; }}
    QLabel#desticon {{ font-size: 18pt; color: #20C9B4; background: transparent; }}
    QLabel#cover {{ background: {c['panel2']}; border-radius: 8px; color: {c['text2']}; }}
    QFrame#bigtabs {{ border-bottom: 1px solid {c['border']}; }}
    QPushButton#bigtab {{ border: none; border-radius: 0; background: transparent; padding: 6px 4px; font-size: 13pt;
                          border-bottom: 3px solid transparent; }}
    QPushButton#bigtab:hover {{ color: {c['gold']}; }}
    QPushButton#bigtab:checked {{ background: transparent; color: #20C9B4; border-bottom: 3px solid #20C9B4; font-weight: bold; }}
    QPushButton#subtab {{ padding: 4px 16px; border-radius: 8px; min-height: 30px; }}
    QPushButton#sechead {{ text-align: left; border: none; border-radius: 6px; background: {c['panel3']}; min-height: 38px; padding: 0; }}
    QPushButton#sechead:hover {{ background: {c['panel2']}; }}
    QLabel#sectitle {{ font-weight: bold; background: transparent; }}
    QFrame#propsec QTableWidget {{ border: none; border-radius: 0; }}
    QPushButton#play {{ border-radius: 26px; min-width: 52px; max-width: 52px; min-height: 52px; max-height: 52px;
                        background: {c['text']}; color: {c['bg']}; font-size: 18pt; border: none; }}
    QToolTip {{ background: {c['panel3']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 6px; }}
    QMenu {{ background: {c['panel2']}; border: 1px solid {c['border']}; padding: 6px; }}
    QMenu::item {{ padding: 8px 24px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {c['accent']}; color: white; }}
    QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 8px; }}
    QTableWidget {{ background: {c['panel2']}; gridline-color: {c['border']}; border: 1px solid {c['border']};
                    border-radius: 6px; }}
    QTableWidget::item {{ padding: 2px 8px; }}
    QTableWidget::item:selected {{ background: rgba(59,130,246,0.32); color: {c['text']}; }}
    QTableWidget::indicator {{ width: 24px; height: 24px; }}
    QTableWidget::indicator:unchecked {{ image: url({unchk}); }}
    QTableWidget::indicator:checked {{ image: url({chk}); }}
    QHeaderView::section {{ background: {c['panel3']}; padding: 6px 8px; border: none;
                            border-bottom: 1px solid {c['border']}; border-right: 1px solid {c['border']}; font-weight: bold; }}
    QLineEdit, QPlainTextEdit, QComboBox {{ background: {c['panel2']}; border: 1px solid {c['border']};
                                            border-radius: 6px; padding: 4px 8px; selection-background-color: {c['accent']}; }}
    QLineEdit:focus, QPlainTextEdit:focus {{ border-color: {c['gold']}; }}
    QComboBox QAbstractItemView {{ background: {c['panel2']}; selection-background-color: {c['accent']}; }}
    QScrollBar:vertical {{ background: transparent; width: 14px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {c['panel3']}; border-radius: 5px; min-height: 30px; }}
    QScrollBar:horizontal {{ background: transparent; height: 14px; margin: 2px; }}
    QScrollBar::handle:horizontal {{ background: {c['panel3']}; border-radius: 5px; min-width: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::handle:hover {{ background: {c['text3']}; }}
    QSplitter::handle {{ background: transparent; }}
    QProgressBar {{ border: 1px solid {c['border']}; border-radius: 6px; text-align: center; background: {c['panel2']}; }}
    QProgressBar::chunk {{ background: {c['gold']}; border-radius: 5px; }}
    QSlider::groove:horizontal {{ height: 6px; background: {c['panel3']}; border-radius: 3px; }}
    QSlider::sub-page:horizontal {{ background: {c['gold']}; border-radius: 3px; }}
    QSlider::handle:horizontal {{ width: 18px; height: 18px; margin: -7px 0; border-radius: 9px; background: {c['text']}; }}
    QListWidget {{ background: transparent; border: none; }}
    QListWidget::item {{ border-radius: 8px; padding: 4px; color: {c['text']}; }}
    QListWidget::item:selected {{ background: {c['panel3']}; border: 1px solid {c['gold']}; color: {c['text']}; }}
    QListWidget::item:hover {{ background: {c['panel3']}; }}
    QScrollArea {{ background: transparent; border: none; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    """
