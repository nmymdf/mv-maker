"""新手卡住時，助手自己出來問一句（v6.2）。

原則：不擋畫面、不搶鍵盤；一次只問一件事，都是「按一下就幫你做好」；同一件事說「不用」這次就不再問，說兩次以後都不問；
右下角「使用指引」關掉就完全不出來。忙著做事（有在動、在播放、在匯出）時不打擾。"""
from __future__ import annotations

import json
import re
import time

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from . import assistant as S

GAP = 90                # 兩次出現至少隔幾秒


def _c(*names):
    return [S.Call(S.FN[n]) for n in names]


class Tip(QFrame):
    """右下角的小卡片。"""

    def __init__(self, win):
        super().__init__(win)
        self.setObjectName("helptip")
        self.setFocusPolicy(Qt.NoFocus)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 12, 16, 14)
        v.setSpacing(8)
        t = QLabel("需要幫忙嗎？")
        t.setObjectName("guidetitle")
        v.addWidget(t)
        self.text = QLabel()
        self.text.setWordWrap(True)
        v.addWidget(self.text)
        self.row = QHBoxLayout()
        self.row.setSpacing(8)
        v.addLayout(self.row)
        self.hide()

    def show_for(self, text, buttons, bottom):
        self.text.setText(text)
        while self.row.count():
            w = self.row.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        for b in buttons:
            self.row.addWidget(b)
        self.row.addStretch(1)
        self.bottom = bottom
        self.place()
        self.show()
        self.raise_()

    def place(self):
        win = self.parentWidget()
        W = min(max(int(self.fontMetrics().height() * 21), 340), win.width() - 40)
        self.setFixedWidth(W)
        self.text.setFixedWidth(W - 32)
        self.text.setMinimumHeight(self.text.heightForWidth(W - 32))
        H = self.layout().totalSizeHint().height()
        self.setGeometry(win.width() - W - 18, max(10, self.bottom - H - 12), W, H)


class Helper(QObject):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        try:
            self.never = dict(json.loads(app.qs.value("helper_no", "{}") or "{}"))      # 事情 → 說過幾次不用
        except Exception:
            self.never = {}
        self.muted = set()              # 這次開著不再問的
        self.tip = None
        self.key = ""
        self.last = time.time() - GAP + 15
        self.sig, self.still = None, time.time()
        self.warns, self.undos = [], []
        self.fail = None
        self.job = ""
        self.done = 0                   # 幫過幾次（熟了就少問）
        self.timer = QTimer(self, interval=1000, timeout=self.tick)
        self.timer.start()

    # ------------------------------------------------ 從主視窗聽到的事
    def on_say(self, msg, kind):
        if kind == "warn" and not self._helping():
            self.warns = [w for w in self.warns if time.time() - w[0] < 60] + [(time.time(), msg)]

    def on_undo(self):
        self.undos = [t for t in self.undos if time.time() - t < 20] + [time.time()]

    def on_job(self, title):
        self.job = title

    def on_job_end(self, ok, msg):
        if not ok and "取消" not in msg and "停止" not in msg and not self._helping():
            self.fail = (self.job, msg)

    def _helping(self):
        p = getattr(self.app, "ai_panel", None)
        return p is not None and p.run.running

    # ------------------------------------------------ 該不該出來
    def _idle(self) -> float:
        a = self.app
        s = (a.p_rev, tuple(a.sel), round(a.playhead, 2), a.right_mode, a.library.stack.currentIndex(), len(a.p.media), a.finder.text(),
             a.ai_panel.edit.text() if a.ai_panel else "")
        if s != self.sig:
            self.sig, self.still = s, time.time()
        return time.time() - self.still

    def offer(self):
        """(代號, 說的話, 按鈕字, 做什麼) 或 None。做什麼 = 助手的工作清單，或 fn()。"""
        a, now, idle = self.app, time.time(), self._idle()
        if self.fail:
            t, m = self.fail
            self.fail = None
            return "fail", f"剛才「{t}」沒有做完。要我看看是怎麼回事嗎？", "好，看一下", lambda: self._panel(lambda p: p.explain(t, m))
        if len(self.undos) >= 4 and now - self.undos[-1] > 1.5:
            self.undos = []
            return "undo", "做出來的好像不是你要的？直接用說的告訴我想要什麼樣子，我來做。", "跟助手說", lambda: self._panel(lambda p: p.edit.setFocus())
        w = [m for _, m in self.warns]
        if len(w) >= 2:
            if sum(bool(re.search(r"先.{0,8}(選|點)", m)) for m in w) >= 2 and S.Facts(a).pics:
                self.warns = []
                return "select", "這個功能要先在時間軸點片段才能用。要我先把照片和影片全部選起來嗎？", "好，全部選", self._select_all
            if sum(bool(re.search(r"音樂", m)) for m in w) >= 2 and not S.Facts(a).music and S.Facts(a).main:
                self.warns = []
                return "music", "這個功能要先有音樂。要我依影片長度做一首配樂嗎？", "好，做一首", _c("產生配樂")
        if a.start_page_open():
            return None
        if a.p.media and not a.p.clips and idle > 25:
            return "place", f"{len(a.p.media)} 個素材還在左邊，還沒放進影片。要我依拍攝時間幫你排好嗎？", "好，幫我排", _c("排上時間軸", "照拍攝時間排")
        f = S.Facts(a)
        v = a.watch.fresh()                                 # 背景已經把整支看過了才說話；沒看完、沒有根據就不打擾
        if v is None or idle < 45 or self.done >= 3:
            return None
        from . import understand as U
        xs = U.ideas(a, v)
        must = [x for x in xs if x.level >= U.MUST]
        if len(f.photos) >= 4 and not f.music and not f.trans and not f.made and not any(c.keyframes for c in f.photos):
            pick = [x for x in xs if x.fn in ("產生配樂", "照片動起來", "AI 配轉場", "開頭淡入、結尾淡出")]
            if len(pick) >= 2:
                return "finish", f"照片都排好了。要我接著幫你做「{'、'.join(x.fn for x in pick)}」嗎？", "好，幫我做", _c(*[x.fn for x in pick])
        if must:
            return "better", "整支看過了：" + "；".join(x.why for x in must[:2]) + "。要不要看我建議怎麼改？", "好，看一下", lambda: self._panel(lambda p: p.review())
        return None

    def tick(self):
        a = self.app
        if self.tip is not None and self.tip.isVisible():
            if not a.guide.on or (a.jobs.busy() and self.key != "fail"):
                self.close()
            return
        self._idle()
        if not a.guide.on or not a.isVisible() or a.jobs.busy() or a.playing or a.export_page_open() or self._helping() or a.guide.running \
                or getattr(a, "_modal", 0):
            return
        urgent = self.fail or len(self.undos) >= 4 or len(self.warns) >= 2
        if time.time() - self.last < (8 if urgent else GAP):
            return
        o = self.offer()
        if o and o[0] not in self.muted and self.never.get(o[0], 0) < 2:
            self.show(*o)

    # ------------------------------------------------ 出來、收起來
    def show(self, key, text, yes, act):
        from .aipanel import _btn
        a = self.app
        self.key, self.last = key, time.time()
        if a.right_mode == "assistant" and not a.start_page_open():      # 助手已經開著：直接在那裡說，不要擋到打字的地方
            box = {}

            def end(fn):
                box["c"].clear()
                box["c"].hide()
                fn()
            box["c"] = a.ai_panel.tell(text, [_btn(yes, lambda: end(lambda: self.yes(act)), gold=True), _btn("不用", lambda: end(self.no))])
            return
        if self.tip is None:
            self.tip = Tip(a)
        bar = a.status.window().findChild(QFrame, "jobbar")
        bottom = bar.mapTo(a, bar.rect().topLeft()).y() if bar else a.height() - 60
        self.tip.show_for(text, [_btn(yes, lambda: self.yes(act), gold=True), _btn("不用", self.no)], bottom)

    def close(self):
        if self.tip is not None:
            self.tip.hide()

    def no(self):
        self.close()
        self.muted.add(self.key)
        self.never[self.key] = self.never.get(self.key, 0) + 1
        self.app.qs.setValue("helper_no", json.dumps(self.never))

    def yes(self, act):
        self.close()
        self.done += 1
        self.last = time.time()
        self.never.pop(self.key, None)
        if callable(act):
            return act()
        self._panel(lambda p: p.go([c for c in act], p.tell("好，我來做。")))      # 已經說明過要做什麼、也按了「好」

    def _panel(self, fn):
        self.app.open_assistant()
        fn(self.app.ai_panel)

    def _select_all(self):
        a = self.app
        cs = S.Facts(a).pics
        a.select([c.id for c in cs])
        a.say(f"選好 {len(cs)} 段了，再按一次剛才的功能就可以", "ok")
