"""v4.17（F148-2）轉場用法照 Filmora：拖到兩段的接縫、接縫上的轉場小方塊、點它右邊改種類/長度。

- 時間軸（timeline.py）畫小方塊、拖曳時接縫發亮、拉小方塊右邊改長度。
- 這裡是主視窗的動作：選轉場、右邊屬性、套用到全部接縫、拿掉、右鍵選單。
- 轉場還是存在「後面那一段」的 trans / trans_dur（引擎不用改），屬性表「進場轉場」也照舊可以改。
"""
from __future__ import annotations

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


def max_trans(p, c) -> float:
    """這個接縫的轉場最長幾秒：不超過後面這段、也不超過前面那段。"""
    prev = p.prev_adjacent(c)
    m = c.dur
    if prev is not None:
        m = min(m, prev.dur)
    return max(TRANS_MIN, min(TRANS_MAX, m))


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
            self.set_playhead(c.start + min(c.trans_dur, c.dur) / 2)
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
        a = (prev.name if prev and prev.name else "開頭（黑畫面）") if prev or c.start <= 0.01 else "前面"
        self.trans_info.setText(f"{a}  →  {c.name or '這一段'}")
        self.trans_info.show()
        try:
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
        self.right_hint.setText(f"長度最多 {max_trans(self.p, c):.1f} 秒。也可以在時間軸上拉小方塊的右邊改長度；"
                                "按 Delete 拿掉；換種類可以從左邊「轉場」頁拖到小方塊上。")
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
            self.say("先點時間軸上的轉場小方塊", "warn")
            return
        self.checkpoint()
        old = c.trans
        c.trans = "無"
        self.sel_trans = ""
        self.after_edit(audio=False)
        self.select([c.id])
        self.say(f"拿掉了轉場「{old}」", "ok")

    def trans_to_all_seams(self, cid: str | None = None):
        """把這個轉場（種類和長度）放到同一軌的每一個接縫。"""
        c = self.p.clip(cid) if cid else self.trans_clip()
        if c is None:
            self.say("先點時間軸上的轉場小方塊", "warn")
            return
        cs = seam_clips(self.p, c.track)
        if not cs:
            return
        self.checkpoint()
        n = 0
        for o in cs:
            o.trans = c.trans
            o.trans_dur = _r2(min(c.trans_dur, max_trans(self.p, o)))
            n += 1
        self.after_edit(audio=False)
        self.timeline.viewport().update()
        self.say(f"這一軌 {n} 個接縫都用「{c.trans}」（{c.trans_dur:g} 秒）", "ok")

    def apply_trans_at(self, name: str, c):
        """從左邊轉場頁拖到接縫／小方塊上：放上去並選起來。"""
        if c is None:
            self.say("把轉場拖到兩段影片中間的接縫（接縫會發亮）", "warn")
            return
        self.checkpoint()
        c.trans = name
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
        self.say(f"接縫放上轉場「{name}」（{c.trans_dur:g} 秒）", "ok")

    def set_trans_dur(self, c, dur: float):
        c.trans_dur = _r2(max(TRANS_MIN, min(max_trans(self.p, c), dur)))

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
        m.addAction("套用到這一軌全部接縫", lambda: self.trans_to_all_seams(c.id))
        m.addSeparator()
        m.addAction("拿掉這個轉場　Delete", lambda: self.remove_trans(c.id))
        m.exec(gpos)
