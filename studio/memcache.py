"""依「佔多少記憶體」淘汰的快取（v5.9）。

以前照片快取只數張數（48 張），4K 時一張就 25~37MB，調好色的圖更是一直累積不清：
照片很多的影片匯出時每個分段行程會吃掉好幾 GB。現在每個行程有總預算（依電腦記憶體和同時輸出的段數算），
超過就丟掉最久沒用的。用法和 lru_cache 一樣：@byte_lru("pic", 0.4)。"""
import functools
import threading
from collections import OrderedDict

_BUDGET = None


def budget_mb() -> int:
    """這個行程所有影像快取加起來的上限（MB）：電腦記憶體的 1/4 平分給同時輸出的段數，150~1500。"""
    global _BUDGET
    if _BUDGET is None:
        ram, n = 8.0, 1
        try:
            import json
            import multiprocessing
            from . import accel
            ram = float(accel._ram_gb() or 8.0)
            if multiprocessing.parent_process() is not None:          # 匯出的分段行程：幾段同時算就平分
                with open(accel._plan_file(), encoding="utf-8") as f:   # 只讀量好的結果，不在這裡重新量
                    n = max(1, int(json.load(f).get("workers") or 1))
        except Exception:
            n = max(n, 2)
        _BUDGET = int(max(150, min(1500, ram * 1024 / 4 / n)))
    return _BUDGET


def nbytes(o) -> int:
    if hasattr(o, "nbytes"):
        base = getattr(o, "base", None)
        return max(int(o.nbytes), int(getattr(base, "nbytes", 0) or 0))
    if isinstance(o, (tuple, list)):
        return sum(nbytes(x) for x in o)
    return 0


class ByteDict:
    """像 dict 的 get / []=，超過 share × 預算就丟掉最久沒用的（至少留一個）。"""

    def __init__(self, share: float, maxcount: int = 400):
        self.share, self.maxcount = share, maxcount
        self.d: OrderedDict = OrderedDict()
        self.size = 0
        self.lock = threading.RLock()

    def get(self, k, default=None):
        with self.lock:
            v = self.d.get(k)
            if v is None:
                return default
            self.d.move_to_end(k)
            return v[0]

    def __setitem__(self, k, v):
        n = nbytes(v)
        cap = budget_mb() * 1024 * 1024 * self.share
        with self.lock:
            old = self.d.pop(k, None)
            if old:
                self.size -= old[1]
            self.d[k] = (v, n)
            self.size += n
            while len(self.d) > 1 and (self.size > cap or len(self.d) > self.maxcount):
                self.size -= self.d.popitem(last=False)[1][1]

    def __contains__(self, k):
        return k in self.d

    def __len__(self):
        return len(self.d)

    def clear(self):
        with self.lock:
            self.d.clear()
            self.size = 0


def byte_lru(share: float, maxcount: int = 400):
    def deco(fn):
        cache = ByteDict(share, maxcount)

        @functools.wraps(fn)
        def f(*a):
            v = cache.get(a)
            if v is None:
                v = fn(*a)
                cache[a] = v
            return v
        f.cache_clear = cache.clear
        f.cache = cache
        return f
    return deco
