"""背景預覽：畫面在另一個執行緒算，視窗永遠不卡。
只處理「最新」的要求，算不及的舊要求直接丟掉（Filmora 也是這樣）。"""
from __future__ import annotations

import copy
import threading
import time
import traceback

from PySide6.QtCore import QThread, Signal

from .jobs import np_qimage


class RenderWorker(QThread):
    # QImage、畫布大小、時間、是否為快速（低解析度）畫面
    ready = Signal(object, object, float, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cv = threading.Condition()
        self._req = None          # (rev, project 快照, t, short, fast)
        self._stop = False
        self._engines = {}        # (W,H,bg) -> Engine
        self._rev = -1
        self._p = None
        self.busy = False
        self.last_ms = 0.0

    # 主執行緒呼叫
    def request(self, rev, project, t, short, seq=0):
        with self._cv:
            snap = None
            if rev != self._rev or self._p is None:
                snap = copy.deepcopy(project)
            self._req = (rev, snap, float(t), int(short), int(seq))
            self._cv.notify()

    def stop(self):
        if not self.isRunning():
            return
        with self._cv:
            self._stop = True
            self._cv.notify()
        self.wait(3000)
        for e in self._engines.values():
            try:
                e.close()
            except Exception:
                pass
        self._engines = {}

    def _engine(self, W, H):
        from .engine import Engine
        from . import fx
        key = (W, H)
        e = self._engines.get(key)
        if e is None:
            # 最多留兩個（快速、清晰）
            if len(self._engines) >= 2:
                for k in list(self._engines):
                    try:
                        self._engines.pop(k).close()
                    except Exception:
                        pass
            e = Engine(self._p, W, H, 30, preview=True)
            self._engines[key] = e
        e.p = self._p
        e.bg = fx.hex_rgb(self._p.bg_color)
        return e

    def run(self):
        while True:
            with self._cv:
                while self._req is None and not self._stop:
                    self._cv.wait()
                if self._stop:
                    return
                rev, snap, t, short, seq = self._req
                self._req = None
                if snap is not None:
                    self._p, self._rev = snap, rev
            self.busy = True
            try:
                W, H = self._p.size(short)
                eng = self._engine(W, H)
                a = time.perf_counter()
                arr = eng.frame(t)
                self.last_ms = (time.perf_counter() - a) * 1000
                img = np_qimage(arr)
                # 已經有更新的要求就不送舊的畫面（避免畫面倒退）
                with self._cv:
                    stale = self._req is not None and self._req[1] is not None
                if not stale:
                    self.ready.emit(img, (W, H), t, seq)
            except Exception:
                traceback.print_exc()
            finally:
                self.busy = False
