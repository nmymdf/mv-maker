"""主視窗：剪片助手、上網前先告知、把狀況整理給 Claude（v6.2）。"""
from __future__ import annotations

import os
import re
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication

from . import netgate


class _Asker(QObject):
    """背景工作要上網：到主執行緒問，等回答。"""
    ask = Signal(object)

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.ask.connect(self._do, Qt.QueuedConnection)
        self.main = threading.get_ident()

    def _do(self, box):
        try:
            box["ok"] = bool(self.app.confirm(box["text"]))
        finally:
            box["ev"].set()

    def __call__(self, key, extra="") -> bool:
        text = netgate.text(key, extra)
        if threading.get_ident() == self.main:
            return bool(self.app.confirm(text))
        box = {"text": text, "ev": threading.Event(), "ok": False}
        self.ask.emit(box)
        while not box["ev"].wait(0.5):
            if getattr(self.app, "_closing", False):
                return False
        return box["ok"]


# 這些工作自己也要載入模型、吃顯示卡：剪片助手沒在想就先關掉讓出來（下次問再開）
HEAVY = ("字幕", "歌詞", "伴奏", "畫質增強", "慢動作", "MV", "成片", "專業範本", "防手震", "去背")


class HelpActions:
    def init_ai(self):
        from .helper import Helper
        from .localai import LocalAI
        self.ai_panel = None
        self.ai = LocalAI(self, lambda: getattr(self.cfg, "brain", ""), lambda: self.cfg.use_brain)
        self._asker = _Asker(self)
        netgate.setup(self._asker)
        self.net_changed()
        from .understand import Mind, Watcher
        self.mind = Mind(self)
        self.watch = Watcher(self)
        self.helper = Helper(self)
        self.jobs.started.connect(self._ai_job)
        self.jobs.finished.connect(self._ai_job_end)
        self._ai_held = False

    def set_brain(self, on, once=False):
        """「使用本機 AI 模型」開關。once＝打開來用這一次，做完自動關（不記進設定）。關掉就馬上把記憶體和顯示卡還出來。"""
        if not (on and once):
            self.cfg.use_brain = bool(on)
            self.qs.setValue("settings", self.settings_json())
        self.ai.switch(on, once)

    def net_changed(self):
        netgate.off = getattr(self.cfg, "net", "") == "全部不要上網"

    # 匯出影片時 AI 先讓位；匯出完自己回來
    def _ai_job(self, title):
        self.helper.on_job(title)
        if title.startswith("輸出") and not self._ai_held:
            self._ai_held = True
            self.ai.hold()
        elif any(k in title for k in HEAVY):
            self.ai.rest()

    def _ai_job_end(self, ok, msg):
        self.helper.on_job_end(ok, msg)
        if self._ai_held:
            self._ai_held = False
            self.ai.release()
            if self.ai_panel is not None:
                self.ai_panel.refresh()

    def open_assistant(self, q=""):
        """剪片助手（工具選單、AI 頁、最上面「想做什麼」最後一列）。"""
        if self.export_page_open():
            if self.export_page.state == "run":
                return self.say("正在匯出影片，AI 先讓出電腦；匯出好了再問我", "warn")
            self.close_export_page()
        self.show_right("assistant")
        if q:
            self.ai_panel.ask(q)
        else:
            self.ai_panel.edit.setFocus(Qt.ShortcutFocusReason)

    def ai_fix_subs(self):
        self.open_assistant()
        self.ai_panel.fix_subs()

    def ai_translate_subs(self):
        self.open_assistant()
        self.ai_panel.translate("英文")

    def _go_export(self):
        self.show_right("export")

    def copy_report(self, title="", msg=""):
        """把狀況整理成一段文字放到剪貼簿：貼給 Claude 就知道要修哪裡。不含照片、影片內容和完整路徑。"""
        import platform
        import sys
        from .guide import Facts
        from .localai import find_model, model_name
        from .model import VERSION
        f = Facts(self)
        hide = lambda s: re.sub(r"[A-Za-z]:\\[^\n\"']*\\|/(?:[^/\s\"']+/)+", "…\\\\", s or "")
        kinds = {}
        for c in self.p.clips:
            kinds[c.kind] = kinds.get(c.kind, 0) + 1
        lines = [f"影音工坊 v{VERSION}　狀況報告　{time.strftime('%Y-%m-%d %H:%M')}", f"電腦：{platform.platform()}　Python {sys.version.split()[0]}",
                 f"影片：{self.p.ratio}，{self.p.duration():.0f} 秒，{', '.join(f'{k} {n}' for k, n in kinds.items())}；主軌 {len(f.main)} 段",
                 f"本機 AI：{model_name(find_model(self.cfg.brain)) or '沒有'}（{'開' if self.ai.on() else '關'}，{self.ai.state}）"]
        if title:
            lines += [f"做到一半失敗的工作：{title}", f"訊息：{hide(msg)[-1500:]}"]
        lines.append(f"最後一行訊息：{hide(self.status.text())}")
        try:
            lines.append(hide(self.gpu_info_text())[:1500])
        except Exception:
            pass
        lines.append("請幫我看是什麼問題、程式要改哪裡。")
        QApplication.clipboard().setText("\n".join(lines))
        self.say("狀況整理好了，已經複製。到 Claude 的對話按 Ctrl+V 貼上就可以", "ok")
