"""背景工作：一次做一件（AI、輸出、處理檔案），有進度條和取消。"""
from __future__ import annotations

import traceback

from PySide6.QtCore import QObject, QThread, Signal, QRunnable, QThreadPool
from PySide6.QtGui import QImage


class Worker(QThread):
    progress = Signal(float)
    log = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, args, kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            kw = dict(self.kwargs)
            import inspect
            sig = inspect.signature(self.fn).parameters
            if "progress" in sig:
                kw["progress"] = self.progress.emit
            if "cancelled" in sig:
                kw["cancelled"] = lambda: self._cancel
            if "log" in sig:
                kw["log"] = self.log.emit
            self.done.emit(self.fn(*self.args, **kw))
        except Exception as ex:
            traceback.print_exc()
            msg = str(ex) or ex.__class__.__name__
            self.failed.emit("已取消" if self._cancel or "取消" in msg or ex.__class__.__name__ == "Cancelled" else msg)


class JobRunner(QObject):
    """排隊執行背景工作。"""
    started = Signal(str)
    progress = Signal(float)
    message = Signal(str)
    finished = Signal(bool, str)        # 成功?, 訊息
    busy_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.queue = []
        self.cur: Worker | None = None
        self.cur_title = ""

    def busy(self) -> bool:
        return self.cur is not None

    def run(self, title, fn, *args, on_done=None, on_fail=None, **kwargs):
        self.queue.append((title, fn, args, kwargs, on_done, on_fail))
        if not self.cur:
            self._next()

    def _next(self):
        if not self.queue:
            self.busy_changed.emit(False)
            return
        title, fn, args, kwargs, on_done, on_fail = self.queue.pop(0)
        w = Worker(fn, args, kwargs)
        self.cur, self.cur_title = w, title
        w.progress.connect(self.progress.emit)
        w.log.connect(self.message.emit)

        def ok(res):
            try:
                if on_done:
                    on_done(res)
                self.finished.emit(True, f"{title}：完成")
            except Exception as ex:
                traceback.print_exc()
                self.finished.emit(False, f"{title}：{ex}")

        def bad(msg):
            if on_fail:
                try:
                    on_fail(msg)
                except Exception:
                    pass
            self.finished.emit(False, f"{title}：{msg}")

        w.done.connect(ok)
        w.failed.connect(bad)
        w.finished.connect(self._worker_done)
        self.busy_changed.emit(True)
        self.started.emit(title)
        w.start()

    def _worker_done(self):
        self.cur = None
        self._next()

    def cancel(self):
        if self.cur:
            self.cur.cancel()
        self.queue.clear()


# ---------------------------------------------------------------- 縮圖 / 波形（背景載入）
class _Bridge(QObject):
    ready = Signal(object, object)


class _Job(QRunnable):
    def __init__(self, key, fn, bridge):
        super().__init__()
        self.key, self.fn, self.bridge = key, fn, bridge

    def run(self):
        try:
            res = self.fn()
        except Exception:
            res = None
        try:
            self.bridge.ready.emit(self.key, res)
        except RuntimeError:
            pass


class AsyncCache(QObject):
    """key -> 結果；沒有就排背景工作，好了發 updated。"""
    updated = Signal(object)

    def __init__(self, threads=2, parent=None):
        super().__init__(parent)
        self.data = {}
        self.pending = set()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(threads)
        self.bridge = _Bridge()
        self.bridge.ready.connect(self._ready)

    def get(self, key, fn):
        if key in self.data:
            return self.data[key]
        if key not in self.pending:
            self.pending.add(key)
            self.pool.start(_Job(key, fn, self.bridge))
        return None

    def _ready(self, key, res):
        self.pending.discard(key)
        self.data[key] = res
        self.updated.emit(key)

    def clear(self):
        self.pool.clear()


def np_qimage(arr) -> QImage:
    h, w = arr.shape[:2]
    if arr.ndim == 3 and arr.shape[2] == 4:
        return QImage(arr.data, w, h, 4 * w, QImage.Format_RGBA8888).copy()
    return QImage(arr.data, w, h, 3 * w, QImage.Format_RGB888).copy()
