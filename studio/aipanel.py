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
        self.before = ""                # 剛才做了什麼（下一句「再亮一點」才聽得懂）
        self.warmed = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.state = _lab("", "muted")
        v.addWidget(self.state)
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
        self.tools = Row([_btn("找問題", app.ai_checkup, tip="AI 健檢：整支看一遍，列出問題"),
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
        if self.dl:
            t = f"正在下載 AI 模型 {self.dl.percent}%，可以繼續剪片"
        elif p == "還沒有 AI 模型":
            t = "簡單的話我現在就聽得懂。裝了本機 AI 會更聰明"
        elif p:
            t = "簡單的話我聽得懂（" + p + "）"
        else:
            t = {"準備": "正在把 AI 叫起來，第一次要等一下", "想": "正在想…", "讓位": "正在匯出影片，AI 先讓出電腦"}.get(ai.state, "不上網，全部在這台電腦裡")
        self.state.setText(t)
        if getattr(self, "b_setup", None) is None:
            self.b_setup = _btn("裝本機 AI", self.setup_card)
            self.layout().insertWidget(1, self.b_setup, 0, Qt.AlignLeft)
        self.b_setup.setVisible(p == "還沒有 AI 模型" and not self.dl)
        self.b_send.setText("停" if self.job else "問")

    def opened(self):
        """打開這一頁時：先把 AI 叫起來，第一句就不用等。"""
        self.refresh()
        if not self.warmed and self.app.ai.ready():
            self.warmed = True
            self.app.ai.ask(S.SYSTEM, "你好", lambda _v: self.refresh(), lambda _m: None, n=1)

    # ------------------------------------------------ 聽
    def send(self):
        if self.job:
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
        if calls is not None:
            return self.propose(calls)
        if not a.ai.ready():
            return self.choices(q)
        if a.jobs.busy() and self.app._ai_held:
            return self.choices(q, "正在匯出影片，AI 先讓出電腦")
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
            cs, no = S.parse(a, out, q)
            if cs:
                self.propose(cs)
            elif no:
                self.tell(S.tw(no))
            else:
                self.choices(q)

        def fail(msg):
            end()
            if msg == "停止了":
                self.tell("好，停了。")
            else:
                self.choices(q, msg)
        self.job = a.ai.ask(S.SYSTEM, S.user_text(a, q, self.before), done, fail, S.SCHEMA, 160)
        self.refresh()

    def choices(self, q, why=""):
        """聽不太懂：給最像的幾個自己挑，不要亂做。"""
        g = S.guess(self.app, q)
        if g:
            c = self.tell((why + "。\n" if why else "") + "你是說這幾個嗎？按一下我就說明要怎麼做：")
            c.add(Row([_btn(x.fn.name, lambda x=x: self.propose([x]), tip=x.fn.desc) for x in g]))
        else:
            self.tell((why + "。" if why else "") + "這句我沒聽懂。換個說法試試，說「看到什麼」最清楚，例如「臉太暗」「換太快」「音樂太大聲」。",
                      [_btn("看我會做什麼", self.show_all)])

    def show_all(self):
        self.tell("我會做這些：\n" + "\n".join(f"‧ {f.name}：{f.desc.split('（')[0]}" for f in S.FNS))

    # ------------------------------------------------ 提議 → 做 → 改回
    def propose(self, calls, lead=""):
        a = self.app
        self._drop()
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
            if c.fn.name not in asked:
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

    def _no(self, card, text="好，不做。"):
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
            bs = []
            if changed and good != ["回到上一步"]:
                rev = a.p_rev

                def undo():
                    if a.p_rev != rev:
                        return a.say("後來又改過別的了，請按 Ctrl+Z 一步一步改回", "warn")
                    a.undo()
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
    def need_ai(self) -> bool:
        p = self.app.ai.problem()
        if not p:
            return True
        self.tell("這一項要用本機 AI。" + ("" if p == "還沒有 AI 模型" else p + "。"),
                  [_btn("裝本機 AI", self.setup_card, gold=True), _btn("改請 Claude 幫忙", lambda: self.app.library.show_ai("Claude"))])
        return False

    def write(self, kind):
        a = self.app
        if self.job:
            return
        if not S.Facts(a).main:
            return self.tell("時間軸上還沒有照片或影片，我不知道要寫什麼。")
        self.me(kind)
        if not self.need_ai():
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
            bs = [_btn("複製", lambda: (QApplication.clipboard().setText(out), a.say("複製好了", "ok")))]
            lines = [x.strip() for x in out.splitlines() if x.strip()]
            if kind == "想片名":
                bs = [_btn(x[:16], lambda x=x: self.propose([S.Call(S.FN["加標題"], [], 4.0, x)]), tip="放在片頭") for x in lines[:3]] + bs
            elif kind == "寫旁白":
                bs.append(_btn("當字幕放上去", lambda: self.put_lines(lines)))
            bs.append(_btn("再寫一次", lambda: self.write(kind)))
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

    def fix_subs(self):
        """改字幕錯字：先用規則、再用 AI，列出來打勾才改。"""
        a = self.app
        cs = sorted(S.Facts(a).subs or S.Facts(a).titles, key=lambda c: c.start)
        if not cs:
            return self.tell("還沒有字幕可以看。")
        if self.job:
            return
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
            return finish("（裝了本機 AI 可以找得更仔細）")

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

    def translate(self, lang="英文"):
        a = self.app
        import json
        cs = sorted(S.Facts(a).subs or S.Facts(a).titles, key=lambda c: c.start)
        cs = [c for c in cs if "\n" not in c.text.strip()]
        if self.job:
            return
        if not cs:
            return self.tell("沒有可以翻的字幕（已經是兩行的不會再翻）。")
        self.me(f"字幕翻{lang}")
        if not self.need_ai():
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
    def setup_card(self):
        name, size = next(iter(localai.CATALOG.values()))
        self.tell(f"整台電腦只要一個 AI 模型：{name}（{size / 1e9:.1f} GB）。\n小管家、紫微斗數也用同一個檔案，裝一次大家都能用；放在：\n{localai.shared_dir()}\n\n"
                  "裝好以後不用網路，你的照片和影片不會離開這台電腦。",
                  [_btn("我已經有了，選檔案", self.pick_model, gold=True), _btn(f"下載（{size / 1e9:.1f} GB）", self.download)])

    def pick_model(self):
        f, _ = QFileDialog.getOpenFileName(self, "選 AI 模型檔", os.path.expanduser("~"), "AI 模型 (*.gguf)")
        if f:
            self.app.cfg.brain = os.path.normpath(f)
            self.app.qs.setValue("settings", self.app.settings_json())
            self.tell(f"好，用這一個：{localai.model_name(f)}。")
            self.warmed = False
            self.opened()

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
                lab.setText("AI 裝好了，檔案也核對過是官方的。現在可以說長一點的話，或一次說好幾件事。")
                a.say("本機 AI 裝好了", "ok")
                self.warmed = False
                if self.isVisible():
                    self.opened()
            self.refresh()
        d.progress.connect(prog)
        d.ended.connect(end)
        d.start()
