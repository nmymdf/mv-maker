"""右邊的「剪片助手」（v6.2）：打字說想做什麼 → 看它要做什麼 → 按「好，做」→ 不喜歡按「改回」。

沒有本機 AI 也能用（簡單的話程式自己聽得懂）；裝了模型以後長句子、好幾件事一起說也可以。全部在這台電腦裡，不上網。"""
from __future__ import annotations

import os

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from . import aitext, assistant as S, localai

HOLD = "跟我說想做什麼，例如：阿嬤的臉太暗"


def _btn(text, fn, gold=False, tip=""):
    b = QPushButton(text)
    b.setObjectName("guidegold" if gold else "guidebtn")
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    b.setToolTip(tip)
    b.clicked.connect(lambda _=False: fn())
    return b


def _lab(text, obj=""):
    l = QLabel(text)
    l.setWordWrap(True)
    l.setTextFormat(Qt.PlainText)
    if obj:
        l.setObjectName(obj)
    return l


class Ask(QLineEdit):
    def event(self, e):
        # 打字時 S、Q、空白鍵…是給這一格的，不要變成剪輯快速鍵
        if e.type() == QEvent.ShortcutOverride and not (e.modifiers() & (Qt.ControlModifier | Qt.AltModifier)):
            e.accept()
            return True
        return super().event(e)


class Row(QWidget):
    """一排按鈕，放不下就換行（字不會被切掉）。"""

    def __init__(self, bs):
        super().__init__()
        self.bs = bs
        for b in bs:
            b.setParent(self)
        sp = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._lay(max(60, w), False)

    def sizeHint(self):
        return QSize(120, self._lay(max(self.width(), 200), False))

    def minimumSizeHint(self):
        return QSize(60, self._lay(max(self.width(), 60), False))

    def _lay(self, W, put=True):
        x = y = h = 0
        for b in self.bs:
            s = b.sizeHint()
            w = min(s.width(), max(60, W))
            if x and x + w > W:
                x, y = 0, y + h + 6
            if put:
                b.setGeometry(x, y, w, s.height())
            x, h = x + w + 6, s.height()
        return y + h

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._lay(self.width())
        if e.size().width() != e.oldSize().width():
            self.updateGeometry()


class Check(QWidget):
    """打勾的一列：字會換行（QCheckBox 自己不會），點字也可以打勾。"""

    def __init__(self, text):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        self.box = QCheckBox()
        self.box.setChecked(True)
        self.box.setFocusPolicy(Qt.NoFocus)
        h.addWidget(self.box, 0, Qt.AlignTop)
        self.lab = _lab(text)
        h.addWidget(self.lab, 1)

    def isChecked(self):
        return self.box.isChecked()

    def setChecked(self, v):
        self.box.setChecked(v)

    def mousePressEvent(self, e):
        self.box.toggle()


class Card(QFrame):
    def __init__(self, obj="aicard"):
        super().__init__()
        self.setObjectName(obj)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(12, 9, 12, 10)
        self.v.setSpacing(6)

    def add(self, w):
        self.v.addWidget(w)
        return w

    def clear(self):
        while self.v.count():
            w = self.v.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()


class AssistantPanel(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.run = S.Runner(app)
        self.job = None                 # 正在想的那一件
        self.pending = None             # 還沒回答的提議
        self.asked_q = ""               # 這個提議是回答哪一句話
        self.before = ""                # 剛才做了什麼（下一句「再亮一點」才聽得懂）
        self.warmed = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        from .guide import Switch
        self.swbox = QFrame()                                # 最上面：「使用本機 AI 模型」開關（平常關著）
        self.swbox.setObjectName("aiswitch")
        bx = QVBoxLayout(self.swbox)
        bx.setContentsMargins(12, 8, 12, 8)
        bx.setSpacing(6)
        h = QHBoxLayout()
        h.setSpacing(8)
        bx.addLayout(h)
        t = QVBoxLayout()
        t.setSpacing(1)
        self.sw_name = _lab("使用本機 AI 模型")
        t.addWidget(self.sw_name)
        self.state = _lab("", "muted")
        t.addWidget(self.state)
        h.addLayout(t, 1)
        self.sw = Switch()
        self.sw.clicked.connect(self.flip)
        h.addWidget(self.sw)
        self.sw_lab = QLabel("關")
        self.sw_lab.setObjectName("aistep")
        h.addWidget(self.sw_lab)
        size = next(iter(localai.CATALOG.values()))[1]       # 找不到模型檔：開關變灰，原因和「選檔案」直接放在下面
        tip = "整台電腦只要一個 AI 模型，小管家也用同一個檔案。選一次就記住"
        self.bad_new = Row([_btn("選檔案", self.pick_model, gold=True, tip=tip),
                            _btn(f"下載（{size / 1e9:.1f} GB）", self.download, tip="還沒有這個檔案才要下載；裝好以後不用網路")])
        self.bad_lost = QWidget()
        lv = QVBoxLayout(self.bad_lost)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(6)
        self.path_lab = _lab("", "muted")
        lv.addWidget(self.path_lab)
        lv.addWidget(Row([_btn("重新選檔案", self.pick_model, gold=True, tip=tip)]))
        bx.addWidget(self.bad_new)
        bx.addWidget(self.bad_lost)
        self.seen_p, self.told_lost = None, ""
        self.look = QTimer(self, interval=3000, timeout=self._recheck)      # 硬碟接回來就自己恢復（只看那一個檔案，不翻硬碟）
        self.look.start()
        v.addWidget(self.swbox)
        self.sc = QScrollArea()
        self.sc.setWidgetResizable(True)
        self.sc.setFrameShape(QFrame.NoFrame)
        self.sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w = QWidget()
        self.list = QVBoxLayout(w)
        self.list.setContentsMargins(0, 0, 8, 0)
        self.list.setSpacing(8)
        self.list.addStretch(1)
        self.sc.setWidget(w)
        self.sc.verticalScrollBar().rangeChanged.connect(lambda _a, b: self.sc.verticalScrollBar().setValue(b))
        v.addWidget(self.sc, 1)
        self.tools = Row([_btn("找問題", lambda: (self._drop(), self.me("找問題"), self.review("找問題")), tip="整支看一遍，只說真的可以更好的地方"),
                          _btn("改錯字", app.ai_fix_subs, tip="字幕的錯字、同音字，列出來打勾才改"), _btn("翻英文", app.ai_translate_subs, tip="字幕變成中英兩行"),
                          _btn("想片名", lambda: self.write("想片名")), _btn("寫旁白", lambda: self.write("寫旁白")), _btn("寫歌詞", lambda: self.write("寫歌詞"))])
        v.addWidget(self.tools)
        h = QHBoxLayout()
        h.setSpacing(6)
        self.edit = Ask()
        self.edit.setObjectName("findbox")
        self.edit.setPlaceholderText(HOLD)
        self.edit.setClearButtonEnabled(True)
        self.edit.returnPressed.connect(self.send)
        h.addWidget(self.edit, 1)
        self.b_send = _btn("問", self.send, gold=True)
        h.addWidget(self.b_send)
        v.addLayout(h)
        app.ai.changed.connect(self.refresh)
        self.dl = None
        self.hello()
        self.refresh()

    # ------------------------------------------------ 外觀
    def _put(self, w):
        self.list.insertWidget(self.list.count() - 1, w)
        while self.list.count() > 42:                       # 只留最近的，不會越來越慢
            x = self.list.takeAt(0).widget()
            if x:
                x.deleteLater()
        return w

    def me(self, text):
        c = Card("askme")
        c.add(_lab(text))
        self._put(c)

    def tell(self, text, buttons=()):
        c = Card()
        c.add(_lab(text))
        if buttons:
            c.add(Row(list(buttons)))
        return self._put(c)

    def hello(self):
        self.tell("你好，我是剪片助手。用平常說話的方式跟我說就可以，例如：\n"
                  "‧ 阿嬤的臉太暗\n‧ 每張停四秒\n‧ 第三張放到最前面\n‧ 沒有音樂，幫我配一首，結尾慢慢變小聲\n"
                  "我會先說要做什麼，你按「好，做」才動手；不喜歡按「改回」。")

    def refresh(self):
        ai = self.app.ai
        p = ai.problem()
        self.seen_p = p
        on, off = not p, p == localai.OFF
        lost = bool(p) and p.startswith("找不到")
        if self.dl:
            t = f"正在下載 AI 模型 {self.dl.percent}%，可以繼續剪片"
        elif p == localai.OFF:
            t = "沒有載入，不占顯示卡"
        elif p:
            t = "找不到模型檔" if lost else "還沒選模型檔" if p == "還沒有 AI 模型" else p
        elif ai.state == "讓位":
            t = "正在匯出影片，先讓出電腦"
        elif ai.state == "準備":
            t = f"正在打開，{self._secs()}"
        elif ai.once:
            t = "正在寫，寫完自動關"
        else:
            t = "正在想…" if ai.state == "想" else "開著，全部在這台電腦裡" if ai.state == "可以" else "開著，要用時才載入"
        self.state.setText(t)
        self.sw.setChecked(on)
        self.sw_lab.setText("開" if on else "關" if off else "不能開")
        for w in (self.sw, self.sw_name, self.sw_lab):
            w.setEnabled(on or off)
        self.bad_new.setVisible(p == "還沒有 AI 模型" and not self.dl)
        self.bad_lost.setVisible(lost and not self.dl)
        if lost:                                             # 零寬空白：很長的路徑也能換行
            self.path_lab.setText("".join(c + ("\u200b" if c in "\\/_- " else "") for c in self.app.cfg.brain))
        self.state.setObjectName("muted" if on or off or self.dl else "aiwarn")
        look = "true" if on else "false" if off else "bad"
        if self.swbox.property("on") != look:
            self.swbox.setProperty("on", look)
            for w in (self.swbox, self.state):
                w.style().unpolish(w)
                w.style().polish(w)
        self.b_send.setText("停" if self.job else "問")

    def _secs(self):
        n = self.app.ai.boot_secs
        return f"大約要等 {max(1, round(n))} 秒" if n else "大約要等 20 秒"

    def _recheck(self):
        if self.isVisible() and not self.dl and self.app.ai.problem() != self.seen_p:
            self.refresh()

    def flip(self):
        """自己按開關：開就一直開著，關就馬上把記憶體和顯示卡還出來。"""
        a, on = self.app, self.sw.isChecked()
        self.warmed = False
        if on and a.ai.problem() not in ("", localai.OFF):   # 檔案剛好不見了：變灰，不能假裝打開了
            return self.refresh()
        a.set_brain(on)
        if on:
            self.opened()

    def opened(self):
        """打開這一頁時：開關開著才先把 AI 叫起來，第一句就不用等。"""
        self.refresh()
        if self.seen_p.startswith("找不到") and self.told_lost != self.app.cfg.brain:      # 只說一次，不一直提醒
            self.told_lost = self.app.cfg.brain
            self.tell("AI 模型檔可能搬家了，或那顆硬碟沒有接上。\n硬碟接回去就會自己恢復，不用重選；搬家了才要重選。")
        if not self.warmed and self.app.cfg.use_brain and self.app.ai.ready():
            self.warmed = True
            self.app.ai.ask(S.SYSTEM, "你好", lambda _v: (self.refresh(), self._warm()), lambda _m: None, n=1)

    def _warm(self):
        """AI 先讀好這支影片，使用者打第一句話時就不用等它讀。"""
        a = self.app
        if a.p.clips and a.cfg.use_brain and a.ai.ready() and self.isVisible():
            a.watch.need(lambda v: None if self.job or a.ai.busy() or a.jobs.busy() else a.ai.ask(S.SYSTEM, S.user_text(a, "你好", "", v), lambda _v: None, lambda _m: None, n=1))

    # ------------------------------------------------ 聽
    def send(self):
        if self.job:
            if self.job.get("look"):                         # 還在看影片：不等了
                self.app.watch.forget()
                self.job["end"]()
                self.job = None
                return self.refresh()
            self.app.ai.cancel(self.job)
            return
        q = self.edit.text().strip()
        if q:
            self.edit.clear()
            self.ask(q)

    def ask(self, q):
        if self.job or self.run.running:
            return
        a = self.app
        self._drop()
        self.me(q)
        calls = S.quick(a, q)
        if calls and calls[0].fn.name == S.LOOK:
            return self.review(q)
        if calls is not None:
            from .understand import CHECK
            if a.p.clips and any(c.fn.name in CHECK and not c.who for c in calls):
                return self._look(lambda _v: self.propose(calls, q=q))     # 先看過整支，才知道真的要動哪幾張、或不用動
            return self.propose(calls, q=q)
        if not a.ai.ready():
            return self.choices(q)
        if a.jobs.busy() and self.app._ai_held:
            return self.choices(q, "正在匯出影片，AI 先讓出電腦")
        if a.p.clips and a.watch.fresh() is None:                # 動手以前先看懂整支影片
            return self._look(lambda v: self.think(q, v))
        self.think(q, a.watch.fresh())

    def _look(self, then):
        """把整支影片看一遍再往下做（看過的有記住，通常馬上就好）。"""
        a = self.app
        v = a.watch.fresh()
        if v is not None:
            return then(v)
        c = self.tell("我先把整支影片看一遍…")
        lab = c.v.itemAt(0).widget()
        tick = QTimer(c, interval=400)
        tick.timeout.connect(lambda: lab.setText(f"我先把整支影片看一遍… {a.watch.percent}%"))
        tick.start()
        me = self.job = {"look": True}

        def got(v):
            if self.job is not me:
                return
            tick.stop()
            c.hide()
            c.deleteLater()
            self.job = None
            self.refresh()
            then(v)
        me["end"] = lambda: (tick.stop(), lab.setText("好，停了。"))
        a.watch.need(got)
        self.refresh()

    def review(self, q=""):
        """「幫我看看哪裡可以更好」：整支看過，只說真的有根據的；沒有就說很好，不找事做。"""
        a = self.app
        if self.job or self.run.running:
            return
        if not a.p.clips and not a.p.media:
            return self.tell("還沒有照片或影片。先按左邊「媒體」的「匯入素材」。")

        def got(v):
            from . import understand as U
            xs = U.ideas(a, v)
            rest = [f.title for f in v.finds if f.key in ("gap", "missing", "fast", "blink", "expo")]
            if rest:                                         # 助手沒有直接的功能、AI 健檢會修或要自己看的
                self.tell("整支看過了，要先注意：\n" + "\n".join("‧ " + t for t in rest), [_btn("看詳細、能修的一起修", a.ai_checkup)])
                if not xs:
                    return
            if not xs:
                a.mind.note(q, "看過了，沒有要改的")
                return self.tell("整支看過了，沒有找到需要改的地方，現在這樣就很好。" + (f"\n（你說過不要「{'、'.join(a.mind.here().no)}」，我就沒有再提。）" if a.mind.here().no else ""), [_btn("去匯出", lambda: self.propose([S.Call(S.FN["匯出"])]))])
            top = [x for x in xs if x.level >= U.MUST][:4] or xs[:3]
            self.propose([S.Call(S.FN[x.fn], list(x.who)) for x in top], "整支看過了，這幾個地方可以更好：" if len(top) > 1 else "整支看過了，只有一個地方可以更好：",
                         why={x.fn: x.why for x in top}, q=q)
        self._look(got)

    def think(self, q, view):
        a = self.app
        c = self.tell("我想一下…")
        lab = c.v.itemAt(0).widget()
        n = {"k": 0}
        tick = QTimer(c, interval=1000)
        tick.timeout.connect(lambda: (n.__setitem__("k", n["k"] + 1), lab.setText(
            ("正在把 AI 叫起來…" if a.ai.state == "準備" else "我想一下…") + f" {n['k']} 秒")))
        tick.start()

        def end():
            tick.stop()
            c.hide()
            c.deleteLater()
            self.job = None
            self.refresh()

        def done(out):
            end()
            cs, no, look = S.reply(a, out, q, view)
            if cs:
                from .understand import ideas
                self.propose(cs, "整支看過了，這樣會更好：" if look else "", q=q, why={x.fn: x.why for x in ideas(a, view)} if look and view else None)
            elif look:
                self.review(q)
            elif no:
                a.mind.note(q, "聊了一下")
                self.tell(S.tw(no))
            else:
                self.choices(q)

        def fail(msg):
            end()
            if msg == "停止了":
                self.tell("好，停了。")
            else:
                self.choices(q, msg)
        self.job = a.ai.ask(S.SYSTEM, S.user_text(a, q, self.before, view), done, fail, S.SCHEMA, 160)
        self.refresh()

    def choices(self, q, why=""):
        """聽不太懂：給最像的幾個自己挑，不要亂做。開關關著時，多一顆「打開 AI 再聽一次」。"""
        g = S.guess(self.app, q)
        more = [_btn("打開 AI 再聽一次", lambda: self.listen(q), tip="聽完自動關")] if self.app.ai.problem() == localai.OFF else []
        if g:
            c = self.tell((why + "。\n" if why else "") + "你是說這幾個嗎？按一下我就說明要怎麼做：")
            c.add(Row([_btn(x.fn.name, lambda x=x: self.propose([x]), tip=x.fn.desc) for x in g] + more))
        else:
            self.tell((why + "。" if why else "") + "這句我沒聽懂。換個說法試試，說「看到什麼」最清楚，例如「臉太暗」「換太快」「音樂太大聲」。",
                      [_btn("看我會做什麼", self.show_all)] + more)

    def listen(self, q):
        """程式聽不懂的那一句：打開 AI 聽這一次，聽完自動關。"""
        a = self.app
        if self.job or self.run.running:
            return

        def go(v):
            self._open(True)
            self.think(q, v)
            a.ai._once_end()
        self._look(go) if a.p.clips else go(None)

    def show_all(self):
        self.tell("我會做這些：\n" + "\n".join(f"‧ {f.name}：{f.desc.split('（')[0]}" for f in S.FNS))

    # ------------------------------------------------ 提議 → 做 → 改回
    def propose(self, calls, lead="", why=None, q="", sure=False):
        """why = 每一件的理由（程式看到的事實）；sure = 已經說過不需要，他還是要。"""
        a = self.app
        self._drop()
        reason, v = why or {}, a.watch.fresh()
        if v is not None and not reason and not sure:            # 他說要做的，其實已經好了：照實說，不亂動
            from .understand import fine
            say, keep = [], []
            for c in calls:
                t, alt = fine(a, c, v)
                (say.append((c, t, alt)) if t else keep.append(c))
            if say and not keep:
                a.mind.note(q, "看過了，不需要")
                bs = [_btn("還是要做", lambda: self.propose(calls, q=q, sure=True))] if any(self._can(c) for c, _t, _a in say) else []
                bs += [_btn("改成「" + alt + "」", lambda alt=alt: self.propose([S.Call(S.FN[alt])], q=q)) for _c, _t, alt in say if alt and not S.blocked(a, S.Call(S.FN[alt]))]
                return self.tell("\n".join(t + "。" for _c, t, _a in say), bs)
            calls = keep or calls
            if say:
                lead = lead or "；".join(f"{t}，{c.fn.name}就不用做" for c, t, _a in say) + "。其他的我會這樣做："
        calls = S.aim(a, calls, v)
        a.mind.want([c.fn.name for c in calls] if not reason else [])
        self.asked_q = q
        asked = {c.fn.name for c in calls}
        calls = S.chain(a, calls)
        rows, ok = [], []
        for c in calls:
            why = S.blocked(a, c)
            if why and any(x.fn.name in ("產生配樂", "排上時間軸") for x in ok):
                why = ""                                     # 前一步做完就有了
            rows.append((c, why))
            if not why:
                ok.append(c)
        if not ok:
            c, why = rows[0]
            extra = []
            if why.startswith("還沒有字幕"):
                extra = [_btn("先把說話變字幕", lambda: self.propose([S.Call(S.FN["語音轉字幕"])]))]
            elif why == "已經做過了":
                extra = [_btn("改回上一步", lambda: self.propose([S.Call(S.FN["回到上一步"])]))]
            return self.tell(f"{c.fn.name}：{why}。", extra)
        if len(ok) == 1 and ok[0].fn.go:                     # 只是打開一頁：不用問
            self.tell(f"好，打開「{ok[0].fn.name}」。")
            return self.run.one(ok[0])
        card = self._put(Card())
        card.add(_lab(lead or ("我會這樣做：" if len(ok) == 1 else "我會照順序做：")))
        boxes = []
        for c, why in rows:
            name, who = S.describe(a, c)
            if why:
                card.add(_lab(f"✕ {c.fn.name}：{why}", "muted"))
                continue
            if c.fn.name in reason:
                who = reason[c.fn.name]
            elif c.fn.name not in asked:
                who = "還沒有音樂，先做一首" if c.fn.name == "產生配樂" else "素材還沒放進影片，先排好"
            text = name + (f"\n{who}" if who else "")
            if len(ok) == 1:
                card.add(_lab(text, "aistep"))
                boxes.append((c, None))
            else:
                b = Check(text)
                b.setChecked(True)
                card.add(b)
                boxes.append((c, b))
        if any(c.fn.cuts for c in ok):
            card.add(_lab("只是從影片裡拿掉，電腦裡的檔案不會刪。", "muted"))
        row = Row([_btn("好，做", lambda: self.go([c for c, b in boxes if b is None or b.isChecked()], card), gold=True),
                   _btn("不要", lambda: self._no(card))])
        card.add(row)
        self.pending = (card, boxes)
        return card

    def _drop(self):
        """說了新的事：上一個還沒回答的提議就不算了（免得按到過期的）。"""
        if self.pending:
            try:
                self._no(self.pending[0], "（這個沒有做）")
            except RuntimeError:
                pass
            self.pending = None

    def _can(self, c) -> bool:
        """「還是要做」有沒有用：修圖類的功能只動有問題的，再按也不會變。"""
        return c.fn.name in ("AI 配轉場", "產生配樂", "開頭淡入、結尾淡出", "語音轉字幕") and not S.blocked(self.app, c)

    def _no(self, card, text="好，不做。"):
        if self.pending and text == "好，不做。":                 # 記住他不要的，之後不再提
            names = [c.fn.name for c, _b in self.pending[1]]
            self.app.mind.refuse(names)
            self.app.mind.note(self.asked_q, "他不要「" + "、".join(names) + "」")
        card.clear()
        card.add(_lab(text, "muted"))
        self.pending = None

    def go(self, calls, card):
        if not calls or self.run.running:
            return
        a = self.app
        self.pending = None
        card.clear()
        lab = card.add(_lab("正在做…"))
        token, snap = a.proj_token, a.p.to_json()

        def step(i):
            lab.setText(f"正在做：{calls[i].fn.name}" + (f"（{i + 1}／{len(calls)}）" if len(calls) > 1 else "") + "…")

        def done(good, bad, back):
            if a.right_mode != "assistant" and not any(c.fn.go for c in calls) and not a.start_page_open() and not a.export_page_open():
                a.show_right("assistant")                    # 加字這類功能會跳到屬性頁：回到助手，話才接得下去
            try:
                card.clear()
            except RuntimeError:
                return
            if back:
                return card.add(_lab(bad[0][1] + "。", "aistep"))
            changed = a.p.to_json() != snap and a.proj_token == token
            if good:
                card.add(_lab(f"做好了：{'、'.join(good)}" if changed or calls[0].fn.name == "回到上一步" else
                              f"看過了，{'、'.join(good)}：沒有需要改的地方。", "aistep"))
            for n, why in bad:
                card.add(_lab(f"{n}：{why}", "muted"))
            self.before = "、".join(good)
            if good:
                a.mind.note(self.asked_q, "做了" + self.before)
            bs = []
            if changed and good != ["回到上一步"]:
                rev = a.p_rev

                def undo():
                    if a.p_rev != rev:
                        return a.say("後來又改過別的了，請按 Ctrl+Z 一步一步改回", "warn")
                    a.undo()
                    a.mind.refuse(good)
                    a.mind.note(self.asked_q, "做完他改回來了")
                    card.clear()
                    card.add(_lab("已經改回原來的樣子。", "muted"))
                bs.append(_btn("改回", undo))
                for n in (S.NEXT.get(good[-1]) or ())[:2]:
                    c = S.Call(S.FN[n])
                    if n not in good and not S.blocked(a, c):
                        bs.append(_btn("接著：" + n, lambda c=c: self.propose([c])))
            if bs:
                card.add(Row(bs))
        self.run.run(calls, done, step)

    # ------------------------------------------------ 文字工作
    def _open(self, once):
        a = self.app
        if not a.ai.on():
            a.set_brain(True, once)
        elif not once and not a.cfg.use_brain:
            a.set_brain(True)

    def need_ai(self, what="這一項", again=None) -> bool:
        """要用本機 AI 的工作：可以用就 True；關著就問要不要打開（按了才問，不會自己提醒）。again＝打開以後接著做。"""
        p = self.app.ai.problem()
        if not p:
            return True
        if p == localai.OFF and again:
            c = Card()
            c.add(_lab(f"{what}要用本機 AI，現在是關著的。", "aistep"))
            c.add(_lab(f"打開{self._secs()}。", "muted"))

            def go(once):
                if self.job or self.run.running:
                    return
                c.hide()
                c.deleteLater()
                self._open(once)
                again()
                self.app.ai._once_end()                      # 沒有真的用到（例如正在匯出）也要關回去

            def no():
                c.clear()
                c.add(_lab("好，不用。", "muted"))
            c.add(Row([_btn("打開，寫完自動關", lambda: go(True), gold=True), _btn("打開，先不關", lambda: go(False)),
                       _btn("改請 Claude 幫忙", lambda: self.app.library.show_ai("Claude")), _btn("不用了", no)]))
            self._put(c)
            return False
        self.refresh()
        claude = _btn("改請 Claude 幫忙", lambda: self.app.library.show_ai("Claude"))
        if p != "還沒有 AI 模型" and not p.startswith("找不到"):
            self.tell(f"{what}要用本機 AI。{p}。", [claude])
            return False
        c = Card()
        c.add(_lab(f"{what}要用本機 AI，但{'找不到模型檔' if p.startswith('找不到') else '還沒選模型檔'}。", "aistep"))
        c.add(_lab("選好檔案，就會接著問你要不要打開。", "muted"))

        def pick():
            if self.job or self.run.running or not self.pick_model():
                return
            c.hide()
            c.deleteLater()
            if again:
                again()

        def no():
            c.clear()
            c.add(_lab("好，不用。", "muted"))
        c.add(Row([_btn("重新選檔案" if p.startswith("找不到") else "選檔案", pick, gold=True), claude, _btn("不用了", no)]))
        self._put(c)
        return False

    def write(self, kind, me=True):
        a = self.app
        if self.job:
            return
        if not S.Facts(a).main:
            return self.tell("時間軸上還沒有照片或影片，我不知道要寫什麼。")
        if me:
            self.me(kind)
        if not self.need_ai(kind, lambda: self.write(kind, False)):
            return
        prompt, n = aitext.WRITE[kind]
        c = self.tell("我看一下影片裡有什麼…")
        lab = c.v.itemAt(0).widget()

        def text(s):
            lab.setText(S.tw(s))

        def done(out):
            self.job = None
            self.refresh()
            out = S.tw(out).strip()
            lab.setText(out)
            lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
            once = a.ai.once                                 # 這次寫完就關：按「再…」也是打開再寫一次、寫完又關
            bs = [_btn("複製", lambda: (QApplication.clipboard().setText(out), a.say("複製好了", "ok")))]
            lines = [x.strip() for x in out.splitlines() if x.strip()]
            if kind == "想片名":
                lab.setText("想了幾個，按「用這個」就放到片頭：")
                for x in lines[:5]:
                    r = QWidget()
                    rh = QHBoxLayout(r)
                    rh.setContentsMargins(0, 0, 0, 0)
                    rh.addWidget(_lab(x), 1)
                    rh.addWidget(_btn("用這個", lambda x=x: self.propose([S.Call(S.FN["加標題"], [], 4.0, x)]), tip="放在片頭"), 0, Qt.AlignTop)
                    c.add(r)
            elif kind == "寫旁白":
                bs.append(_btn("當字幕放上去", lambda: self.put_lines(lines)))

            def more():
                if not self.job and not self.run.running:
                    if once and a.ai.problem() == localai.OFF:
                        self._open(True)
                    self.write(kind)
                    a.ai._once_end()
            bs.append(_btn("再想幾個" if kind == "想片名" else "再寫一次", more))
            c.add(Row(bs))
            c.add(_lab("這是草稿，記得自己看過。", "muted"))

        def fail(m):
            self.job = None
            self.refresh()
            lab.setText("好，停了。" if m == "停止了" else m)
        self.job = a.ai.ask(aitext.WRITE_SYS, aitext.material(a) + "\n\n" + prompt, done, fail, n=n, temp=0.7, on_text=text)
        self.refresh()

    def put_lines(self, lines):
        """旁白一句配一段畫面，放在字幕軌。"""
        a = self.app
        from . import subs
        main = S.Facts(a).main
        if not main or not lines:
            return
        a.checkpoint()
        last = None
        k = len(main) / len(lines)
        for i, t in enumerate(lines):
            c0, c1 = main[min(len(main) - 1, int(i * k))], main[min(len(main) - 1, max(int(i * k), int((i + 1) * k) - 1))]
            c = subs.new_sub(a.p, c0.start + 0.2, max(c0.start + 1.5, c1.end - 0.2), t, last)
            a.p.clips.append(c)
            last = c
        a.after_edit(audio=False)
        a.say(f"{len(lines)} 句旁白放到字幕了（不喜歡按 Ctrl+Z）", "ok")

    def fix_subs(self, me=True):
        """改字幕錯字：先用規則、再用 AI，列出來打勾才改。"""
        a = self.app
        cs = sorted(S.Facts(a).subs or S.Facts(a).titles, key=lambda c: c.start)
        if not cs:
            return self.tell("還沒有字幕可以看。")
        if self.job:
            return
        if me:
            self.me("改字幕錯字")
        ids, old = [c.id for c in cs], [c.text for c in cs]
        new = [aitext.rule_fix(t) for t in old]
        c = self.tell("正在看字幕…")
        lab = c.v.itemAt(0).widget()

        def finish(note=""):
            self.job = None
            self.refresh()
            c.clear()
            todo = [(i, o, n) for i, o, n in zip(ids, old, new) if o != n]
            if not todo:
                return c.add(_lab(f"{len(old)} 句看完了，沒有找到錯字。" + note))
            c.add(_lab(f"{len(old)} 句看完了，這幾句好像有錯。不對的把勾拿掉：" + note))
            bx = []
            for i, o, n in todo:
                b = Check(f"{o.strip()}\n→ {n.strip()}")
                b.setChecked(True)
                c.add(b)
                bx.append((i, o, n, b))

            def ok():
                pick = [(i, o, n) for i, o, n, b in bx if b.isChecked()]
                a.checkpoint()
                k = 0
                for i, o, n in pick:
                    x = a.p.clip(i)
                    if x is not None and x.text == o:        # 後來自己改過的不動
                        x.text = n
                        k += 1
                a.after_edit(audio=False)
                if a.right_mode == "subs":
                    a.sub_panel.reload()
                c.clear()
                c.add(_lab(f"改好 {k} 句（不喜歡按 Ctrl+Z）。", "aistep"))
            c.add(Row([_btn("改這些", ok, gold=True), _btn("不要", lambda: self._no(c))]))
        if not a.ai.ready():
            off = a.ai.problem() == localai.OFF
            finish("（先用規則看過。打開本機 AI 可以找得更仔細）" if off else "（裝了本機 AI 可以找得更仔細）")
            if off:
                def again():
                    if not self.job and not self.run.running:
                        c.hide()
                        c.deleteLater()
                        self._open(True)
                        self.fix_subs(False)
                        a.ai._once_end()
                c.add(Row([_btn("打開 AI 再看一次", again, tip="看完自動關")]))
            return

        def go(k):
            if k >= len(new):
                return finish()
            lab.setText(f"正在看字幕 {k + 1}／{len(new)}…")
            part = new[k:k + aitext.BATCH]

            def done(out):
                for i, t in aitext.fix_parse(part, out).items():
                    new[k + i] = t
                go(k + aitext.BATCH)
            self.job = a.ai.ask(aitext.FIX_SYS, aitext.fix_prompt(part), done, lambda m: finish("（只看到一半：" + m + "）"), aitext.FIX_SCHEMA, 300)
            self.refresh()
        go(0)

    def translate(self, lang="英文", me=True):
        a = self.app
        import json
        cs = sorted(S.Facts(a).subs or S.Facts(a).titles, key=lambda c: c.start)
        cs = [c for c in cs if "\n" not in c.text.strip()]
        if self.job:
            return
        if not cs:
            return self.tell("沒有可以翻的字幕（已經是兩行的不會再翻）。")
        if me:
            self.me(f"字幕翻{lang}")
        if not self.need_ai("翻字幕", lambda: self.translate(lang, False)):
            return
        ids, old, new = [c.id for c in cs], [c.text.strip() for c in cs], []
        c = self.tell("正在翻…")
        lab = c.v.itemAt(0).widget()

        def finish(note=""):
            self.job = None
            self.refresh()
            c.clear()
            if not new:
                return c.add(_lab("好，停了。" if "停止" in note else "沒有翻成功。" + note))
            c.add(_lab(f"翻好 {len(new)} 句，前幾句是：\n" + "\n".join(f"{o}\n{n}" for o, n in list(zip(old, new))[:3]) + note))

            def ok():
                a.checkpoint()
                k = 0
                for i, o, n in zip(ids, old, new):
                    x = a.p.clip(i)
                    if x is not None and x.text.strip() == o:
                        x.text, x.words = f"{o}\n{n}", []
                        k += 1
                a.after_edit(audio=False)
                if a.right_mode == "subs":
                    a.sub_panel.reload()
                c.clear()
                c.add(_lab(f"{k} 句變成中文＋{lang}兩行了（不喜歡按 Ctrl+Z）。", "aistep"))
            c.add(Row([_btn("放上去", ok, gold=True), _btn("不要", lambda: self._no(c))]))

        def go(k):
            if k >= len(old):
                return finish()
            lab.setText(f"正在翻 {k + 1}／{len(old)}…")
            part = old[k:k + aitext.BATCH]

            def done(out):
                try:
                    r = [str(x).strip() for x in json.loads(out)["t"]]
                except (ValueError, KeyError):
                    r = []
                if len(r) != len(part) or not all(r):
                    return finish("\n（後面的沒翻完）")
                new.extend(r)
                go(k + aitext.BATCH)
            self.job = a.ai.ask(aitext.trans_sys(lang), "\n".join(f"{i} {t}" for i, t in enumerate(part, 1)), done,
                                lambda m: finish(f"\n（{m}）"), aitext.trans_schema(len(part)), 500)
            self.refresh()
        go(0)

    def explain(self, title, msg):
        """工作沒有做完：用白話說發生什麼事、可以怎麼辦。"""
        a = self.app
        say, b, meth = aitext.explain(msg)
        rep = _btn("複製給 Claude 看", lambda: a.copy_report(title, msg), tip="把狀況整理成一段文字，貼到 Claude 對話，請它修程式")
        if say:
            bs = [_btn(b, getattr(a, meth), gold=True)] if b else []
            return self.tell(f"「{title}」沒有做完。\n{say}", bs + [rep])
        if not a.ai.ready():
            return self.tell(f"「{title}」沒有做完：{msg[:120]}\n先存檔、關掉再開一次試試；還是不行，就把狀況貼給 Claude。", [rep])
        c = self.tell(f"「{title}」沒有做完，我看一下原因…", [rep])
        lab = c.v.itemAt(0).widget()

        def done(out):
            self.job = None
            self.refresh()
            lab.setText(f"「{title}」沒有做完。\n{S.tw(out)}\n（這是我猜的，不一定對）")

        def fail(_m):
            self.job = None
            self.refresh()
            lab.setText(f"「{title}」沒有做完：{msg[:120]}")
        if self.job is None:
            self.job = a.ai.ask(aitext.EXPLAIN_SYS, f"工作：{title}\n訊息：{msg[-600:]}", done, fail, n=120)

    # ------------------------------------------------ 裝模型
    def _how(self):
        return "現在可以說長一點的話，或一次說好幾件事。" if self.app.cfg.use_brain else "\n平常關著，不占電腦；要寫東西時按了才問你要不要打開，也可以自己按最上面的開關。"

    def pick_model(self):
        old = os.path.dirname(self.app.cfg.brain or "")
        f, _ = QFileDialog.getOpenFileName(self, "選 AI 模型檔", old if os.path.isdir(old) else os.path.expanduser("~"), "AI 模型 (*.gguf)")
        if f and not localai.is_model(f):
            self.tell(f"「{os.path.basename(f)}」不是能用的 AI 模型檔，請選 gemma-4-26B_q4_0-it.gguf。", [_btn("再選一次", self.pick_model)])
            return False
        if f:
            self.app.cfg.brain = os.path.normpath(f)
            self.app.qs.setValue("settings", self.app.settings_json())
            self.tell(f"好，用這一個：{localai.model_name(f)}。" + self._how())
            self.warmed = False
            self.opened()
        return bool(f)

    def download(self):
        a = self.app
        from . import netgate
        if self.dl:
            return
        name = next(iter(localai.CATALOG))
        size = localai.CATALOG[name][1]
        try:
            netgate.check("brain", f"{size / 1e9:.1f} GB")
        except netgate.Refused as ex:
            return self.tell(str(ex) + "。")
        c = self.tell("準備下載…")
        lab = c.v.itemAt(0).widget()
        self.dl = d = localai.Download(name, self)
        stop = c.add(Row([_btn("暫停下載", d.stop)]))

        def prog(p):
            lab.setText(f"正在下載 AI 模型：{p}%　可以繼續剪片，不用等。")
            self.refresh()

        def end(err):
            self.dl = None
            stop.hide()
            if err:
                lab.setText(err)
                c.add(Row([_btn("繼續下載", self.download)]))
            else:
                lab.setText("AI 裝好了，檔案也核對過是官方的。" + self._how())
                a.say("本機 AI 裝好了", "ok")
                self.warmed = False
                if self.isVisible():
                    self.opened()
            self.refresh()
        d.progress.connect(prog)
        d.ended.connect(end)
        d.start()
