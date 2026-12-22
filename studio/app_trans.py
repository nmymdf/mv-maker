"""v4.17（F148-2）轉場用法照 Filmora：拖到兩段的接縫、接縫上的轉場小方塊、點它右邊改種類/長度。

- 時間軸（timeline.py）畫小方塊、拖曳時接縫發亮、拉小方塊右邊改長度。
- 這裡是主視窗的動作：選轉場、右邊屬性、套用到全部接縫、拿掉、右鍵選單。
- 轉場還是存在「後面那一段」的 trans / trans_dur（引擎不用改），屬性表「進場轉場」也照舊可以改。
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMenu

TRANS_MIN, TRANS_MAX = 0.1, 5.0


def seam_clips(p, track_id=None) -> list:
    """有接縫的片段（前面緊接著另一段）：轉場可以放在這裡。照時間排。"""
    out = []
    for t in p.tracks:
        if t.kind != "video" or (track_id and t.id != track_id):
            continue
        for c in p.track_clips(t.id):
            if c.is_visual() and c.kind not in ("text", "card", "adjust") and c.start > 0.01 and p.prev_adjacent(c):
                out.append(c)
    return out


def _r2(v: float) -> float:
    """取到小數 2 位、只捨不入（不會超過最長）。"""
    import math
    return math.floor(v * 100 + 1e-6) / 100


POS = {"上一段的結尾": 1.0, "正中間": 0.5, "下一段的開頭": 0.0}


def pos_name(at: float) -> str:
    for n, v in POS.items():
        if abs(at - v) < 0.02:
            return n
    return f"接縫前 {at * 100:.0f}%"


def rooms(p, c) -> tuple[float, float]:
    """接縫前面、後面各可以用幾秒（前後兩段的長度，扣掉它們另一頭的轉場）。"""
    prev = p.prev_adjacent(c)
    before = 0.0
    if prev is not None:
        sp = p.trans_span(prev)
        before = prev.dur - max(0.0, (sp[1] - prev.start) if sp else 0.0)
    after = c.dur
    for n in p.track_clips(c.track):
        if n.start > c.start and n.trans_at > 0 and p.prev_adjacent(n) is c:
            sp = p.trans_span(n)
            if sp:
                after = c.dur - max(0.0, n.start - sp[0])
    return max(0.05, before), max(0.05, after)


def max_trans(p, c, at: float | None = None) -> float:
    """這個接縫的轉場最長幾秒：前面不超過前一段、後面不超過這一段。"""
    prev = p.prev_adjacent(c)
    at = c.trans_at if at is None else at
    if prev is None:
        at = 0.0
    before, after = rooms(p, c)
    m = TRANS_MAX
    if at < 1:
        m = min(m, after / (1 - at))
    if at > 0:
        m = min(m, before / at)
    elif prev is not None:
        m = min(m, prev.dur)
    return max(TRANS_MIN, m)


class TransActions:
    sel_trans = ""          # 選到的轉場（存在哪一段：clip id）

    def trans_clip(self):
        c = self.p.clip(self.sel_trans) if self.sel_trans else None
        if c is None or not c.trans or c.trans == "無":
            return None
        return c

    def select_trans(self, cid: str, seek: bool = True):
        """點時間軸上的轉場小方塊：選它，右邊變成「轉場」。"""
        c = self.p.clip(cid)
        if c is None:
            return
        self.sel = []
        self.sel_gap = None
        self.sel_track = ""
        self.sel_trans = cid
        if seek:
            # 播放頭放到轉場中間，預覽就看得到轉場的樣子
            sp = self.p.trans_span(c)
            if sp:
                self.set_playhead((sp[0] + min(sp[1], c.end)) / 2)
        self.timeline.viewport().update()
        if self.right_mode != "props":
            self.show_right("props")
        else:
            self.refresh_props()

    def show_trans_props(self, c) -> bool:
        """refresh_props 呼叫：有選轉場就顯示轉場的屬性，回傳 True。"""
        if c is None:
            return False
        prev = self.p.prev_adjacent(c)
        self.props.set_targets("transition", [c])
        self.right_title.setText("轉場")
        a = (prev.name or os.path.basename(prev.path) or "上一段") if prev else "開頭（黑畫面）" if c.start <= 0.01 else "前面"
        self.trans_info.setText(f"{a}  →  {c.name or '這一段'}")
        self.trans_info.show()
        pm = None
        try:
            from PySide6.QtGui import QPixmap
            im = self.timeline.pics.trans(prev, c, c.trans, 0, 1, 144)      # 自己的前後兩段正在換的樣子
            if im is not None:
                pm = QPixmap.fromImage(im)
            else:
                it = self.library.trans_grid._items.get(c.trans)
                pm = it.icon().pixmap(320, 180) if it is not None else None
        except Exception:
            pm = None
        if pm is not None and not pm.isNull():
            self.trans_pic.setPixmap(pm.scaled(self.trans_pic.width() or 300, 170, Qt.KeepAspectRatio,
                                               Qt.SmoothTransformation))
            self.trans_pic.show()
        else:
            self.trans_pic.hide()
        self.trans_wrap.show()
        self.right_hint.setText(f"長度最多 {max_trans(self.p, c):.1f} 秒。在時間軸上直接拉轉場的左右兩邊也可以改；"
                                "按 Delete 拿掉；換種類可以從左邊「轉場」頁拖過去。")
        return True

    def trans_after_change(self, c):
        """屬性表改了長度：超過能用的長度就改回最長。"""
        m = max_trans(self.p, c)
        if c.trans_dur > m:
            c.trans_dur = _r2(m)
            self.say(f"轉場最長只能 {m:.1f} 秒（前後兩段比較短的那一段）", "warn")

    def remove_trans(self, cid: str | None = None):
        c = self.p.clip(cid) if cid else self.trans_clip()
        if c is None or not c.trans or c.trans == "無":
            self.say("先點時間軸上的轉場", "warn")
            return
        self.checkpoint()
        old = c.trans
        c.trans, c.trans_at = "無", 0.0
        self.sel_trans = ""
        self.after_edit(audio=False)
        self.select([c.id])
        self.say(f"拿掉了轉場「{old}」", "ok")

    def trans_to_all_seams(self, cid: str | None = None):
        """把這個轉場（種類和長度）放到同一軌的每一個接縫。"""
        c = self.p.clip(cid) if cid else self.trans_clip()
        if c is None:
            self.say("先點時間軸上的轉場", "warn")
            return
        cs = seam_clips(self.p, c.track)
        if not cs:
            return
        self.checkpoint()
        n = 0
        for o in cs:
            o.trans, o.trans_at = c.trans, c.trans_at
            o.trans_dur = _r2(min(c.trans_dur, max_trans(self.p, o)))
            n += 1
        self.after_edit(audio=False)
        self.timeline.viewport().update()
        self.say(f"這一軌 {n} 個接縫都用「{c.trans}」（{c.trans_dur:g} 秒）", "ok")

    def apply_trans_at(self, name: str, c, at: float | None = None):
        """從左邊轉場頁拖到接縫／轉場框上：放上去並選起來。at：1＝上一段結尾、0.5＝正中間、0＝下一段開頭。"""
        if c is None:
            self.say("把轉場拖到兩段影片中間的接縫（會先亮出要放的位置）", "warn")
            return
        self.checkpoint()
        if at is None:                      # 只是換種類：位置照舊；新加的放正中間
            at = c.trans_at if c.trans not in ("", "無", None) else 0.5
        if self.p.prev_adjacent(c) is None:
            at = 0.0
        c.trans, c.trans_at = name, at
        if c.trans_dur <= 0:
            c.trans_dur = 1.0
        c.trans_dur = _r2(min(c.trans_dur, max_trans(self.p, c)))
        try:
            from .fxgrid import add_recent
            add_recent("trans", name)
        except Exception:
            pass
        self.after_edit(audio=False)
        self.select_trans(c.id)
        self.say(f"放上轉場「{name}」：{pos_name(at)}，{c.trans_dur:g} 秒（拉左右兩邊改長短）", "ok")

    def new_trans(self, c, name: str, dur: float | None = None):
        """幫一個片段加（或換）轉場：新加的放在接縫正中間，已經有的位置不動；長度不超過放得下的。"""
        if c.trans in ("", "無", None):
            c.trans_at = 0.5 if self.p.prev_adjacent(c) is not None else 0.0
        c.trans = name
        if dur is not None:
            c.trans_dur = dur
        elif c.trans_dur <= 0:
            c.trans_dur = 1.0
        c.trans_dur = _r2(max(TRANS_MIN, min(c.trans_dur, max_trans(self.p, c))))

    def set_trans_dur(self, c, dur: float):
        c.trans_dur = _r2(max(TRANS_MIN, min(max_trans(self.p, c), dur)))

    def set_trans_pos(self, at: float, c=None):
        """改轉場放在哪裡（上一段結尾／正中間／下一段開頭）。"""
        c = c or self.trans_clip()
        if c is None:
            return
        self.checkpoint()
        c.trans_at = at
        self.set_trans_dur(c, c.trans_dur)
        self.after_edit(audio=False)
        self.select_trans(c.id)
        self.say(f"轉場放在{pos_name(at)}（{c.trans_dur:g} 秒）", "ok")

    def drag_trans(self, c, d, dt: float):
        """在時間軸上拉轉場左右兩邊：放正中間的兩邊一起變長短；其他的只動拉的那一邊。"""
        left = d["side"] == "left"
        grow = -dt if left else dt
        extra = d.get("extra", 0.0)
        dur0, at0 = d["dur0"] + (extra if grow > 0 else 0.0), d["at0"]
        if abs(at0 - 0.5) < 0.02:
            c.trans_at = 0.5
            self.set_trans_dur(c, dur0 + 2 * grow)
            return
        before, after = rooms(self.p, c)
        pre, post = dur0 * at0, dur0 * (1 - at0)
        if left:
            pre = max(0.0, min(before, pre + grow))
            pre = max(pre, TRANS_MIN - post)
        else:
            post = max(0.0, min(after, post + grow))
            post = max(post, TRANS_MIN - pre)
        tot = max(TRANS_MIN, min(TRANS_MAX, pre + post))
        c.trans_at = round(pre / max(1e-6, pre + post), 4)
        for v in POS.values():                    # 差一點點就對齊到三個固定位置
            if abs(c.trans_at - v) < 0.03:
                c.trans_at = v
        self.set_trans_dur(c, tot)

    def trans_menu(self, c, gpos):
        """轉場小方塊按右鍵。"""
        self.select_trans(c.id, seek=False)
        m = QMenu(self)
        sub = m.addMenu("換成…")
        try:
            from .fxgrid import recents as recent_names
            rec = [n for n in recent_names("trans") if n != c.trans][:6]
        except Exception:
            rec = []
        from . import fx
        common = ["淡入淡出", "黑場過渡", "白場過渡", "向左推", "向左滑入", "圓形展開", "縮放模糊", "疊影溶解"]
        for n in dict.fromkeys(rec + [x for x in common if x in fx.TRANSITIONS and x != c.trans]):
            sub.addAction(n, lambda n=n: self.apply_trans_at(n, c))
        ps = m.addMenu("放在…")
        for n, v in POS.items():
            a = ps.addAction(n, lambda v=v: self.set_trans_pos(v, c))
            a.setCheckable(True)
            a.setChecked(abs(c.trans_at - v) < 0.02)
        m.addAction("套用到這一軌全部接縫", lambda: self.trans_to_all_seams(c.id))
        m.addSeparator()
        m.addAction("拿掉這個轉場　Delete", lambda: self.remove_trans(c.id))
        m.exec(gpos)
