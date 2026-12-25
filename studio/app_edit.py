"""照 Filmora 使用手冊補齊的剪輯動作（插入 / 覆蓋 / 修剪到播放頭 / 旋轉 90 / 裁切比例 / 顏色標籤 /
自動接合 / 剪下 / 跳到片段頭尾 / 上下一個標記 / 選上下一個片段 / 換軌 / 上下一個關鍵影格 …）。"""
from __future__ import annotations

import copy
import math
import os
import time

from PySide6.QtWidgets import QMenu

from .model import Clip, Marker, split_clip, ripple_delete, partner_of, starts_of, follow_links

MARK_COLORS = [("紅", "#E5484D"), ("橘", "#F08C2E"), ("黃", "#E8C547"), ("綠", "#46A758"),
               ("青", "#2EB5C8"), ("藍", "#3E7BEA"), ("紫", "#8E4EC6"), ("灰", "#8B8D98")]



def blur_ratio(img) -> float:
    """拍糊程度（越小越糊）：原尺寸的細紋量 ÷ 縮成一半後的細紋量。清楚的照片約 0.35 以上，
    失焦／手震的約 0.1~0.2；跟照片內容（有沒有藍天白牆）關係不大。img 是 RGB。"""
    import cv2
    import numpy as np
    g = cv2.cvtColor(np.ascontiguousarray(img), cv2.COLOR_RGB2GRAY)
    h, w = g.shape
    s = 480 / max(h, w)
    if s < 1:
        g = cv2.resize(g, (max(2, int(w * s)), max(2, int(h * s))), interpolation=cv2.INTER_AREA)
    g = g.astype(np.float32)
    a = float(cv2.Laplacian(g, cv2.CV_32F).var())
    b = float(cv2.Laplacian(cv2.resize(g, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA), cv2.CV_32F).var())
    if b < 1.0:                                   # 整張幾乎一樣顏色：不算糊
        return 1.0
    return a / b


def tilt_angle(img):
    """照片歪了幾度（AI 找地平線、海平面、桌面、屋簷這種長的橫線）：回傳度數（正 = 右邊往下斜），
    找不到夠長、方向又一致的橫線，或本來就很正（< 0.5°）、斜太多（> 4.5°，大概是透視或故意的）→ None。img 是 RGB。"""
    import cv2
    import numpy as np
    g = cv2.cvtColor(np.ascontiguousarray(img[:, :, :3]), cv2.COLOR_RGB2GRAY)
    h, w = g.shape
    s = 640 / max(h, w)
    if s < 1:
        g = cv2.resize(g, (max(2, int(w * s)), max(2, int(h * s))), interpolation=cv2.INTER_AREA)
    h, w = g.shape
    if min(h, w) < 40:
        return None
    g = cv2.GaussianBlur(g, (0, 0), 1.2)
    ed = cv2.Canny(g, 40, 120)
    ls = cv2.HoughLinesP(ed, 1, np.pi / 720, threshold=max(30, int(w * 0.12)), minLineLength=w * 0.3, maxLineGap=w * 0.03)
    if ls is None:
        return None
    angs, lens = [], []
    for x1, y1, x2, y2 in np.asarray(ls).reshape(-1, 4):
        dx, dy = float(x2 - x1), float(y2 - y1)
        if dx < 0:
            dx, dy = -dx, -dy
        a = math.degrees(math.atan2(dy, dx))
        if abs(a) <= 10.0:
            angs.append(a)
            lens.append(math.hypot(dx, dy))
    if not angs:
        return None
    angs, lens = np.array(angs), np.array(lens)
    o = np.argsort(angs)
    cum = np.cumsum(lens[o])
    med = float(angs[o][int(np.searchsorted(cum, cum[-1] / 2))])        # 依長度加權的中位數
    sd = float(np.sqrt(np.average((angs - med) ** 2, weights=lens)))
    if sd > 1.3:                                   # 橫線方向不一致 → 是透視（往遠處收）不是拍歪
        return None
    near = np.abs(angs - med) <= 1.0
    if lens[near].max() < w * 0.4 or lens[near].sum() < w * 0.9 or lens[near].sum() < lens.sum() * 0.6:
        return None
    a = float(np.average(angs[near], weights=lens[near]))
    if abs(a) < 0.5 or abs(a) > 4.5:
        return None
    return a


def burst_info(img) -> dict:
    """連拍比較用：明暗結構指紋、亮度正規化後的小色塊、清楚度（Laplacian 變異數）、亮度、人臉數、有沒有笑。"""
    import cv2
    import numpy as np
    from mvmaker.autopick import _dhash, detect_faces, smile_detector
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    small = cv2.resize(img, (8, 8), interpolation=cv2.INTER_AREA).astype(np.float32)
    col = small / max(1.0, float(small.mean()))
    d = {"hash": _dhash(img), "col": col, "sharp": float(cv2.Laplacian(g, cv2.CV_64F).var()),
         "bright": float(g.mean()), "faces": 0, "smile": False}
    try:
        fs = detect_faces(img)
        d["faces"] = int(len(fs))
        sd = smile_detector()
        if sd is not None:
            for (x, y, fw, fh) in fs[:3]:
                x, y = max(0, int(x)), max(0, int(y))
                roi = g[y + fh // 2:y + fh, x:x + fw]
                if roi.size and len(sd.detectMultiScale(roi, 1.7, 20, minSize=(max(1, fw // 4), max(1, fh // 8)))):
                    d["smile"] = True
                    break
    except Exception:
        pass
    return d


def burst_same(a: dict, b: dict, loose=False) -> bool:
    """兩張是不是同一組連拍：明暗結構差不多（允許一點點移動），顏色分布（不管整體亮暗）也接近。"""
    lim = 18 if loose else 13
    if bin(a["hash"] ^ b["hash"]).count("1") > lim:
        return False
    return float(abs(a["col"] - b["col"]).mean()) < (0.2 if loose else 0.16)


_SPREAD_CACHE: dict = {}


def spread_info(path):
    """分散相似照片用的指紋：明暗結構 dhash＋亮度正規化的 8×8 色塊（快取，跟檔案修改時間綁在一起）。讀不到回 None。"""
    import cv2
    import numpy as np
    from mvmaker.autopick import _dhash
    from .scenes import _raw
    try:
        key = (path, os.path.getmtime(path))
    except OSError:
        return None
    if key in _SPREAD_CACHE:
        return _SPREAD_CACHE[key]
    try:
        img = np.ascontiguousarray(_raw(path, 160)[:, :, :3])
        small = cv2.resize(img, (8, 8), interpolation=cv2.INTER_AREA).astype(np.float32)
        d = {"hash": _dhash(img), "col": small / max(1.0, float(small.mean()))}
    except Exception:
        d = None
    if len(_SPREAD_CACHE) > 600:
        _SPREAD_CACHE.clear()
    _SPREAD_CACHE[key] = d
    return d


def spread_similar_plan(infos: list) -> list:
    """infos = 每個片段的指紋（None = 不比，例如字卡）。回傳新順序（索引）：
    盡量照原本順序，但相鄰兩個不要太像（同一場景連拍、同一個地方拍好幾張）。
    做法：每次從還沒放的裡面，挑「最前面、而且跟上一個不像」的；找不到就放最前面那個。"""
    def like(a, b):
        if a is None or b is None:
            return False
        return burst_same(a, b, loose=True)
    rest = list(range(len(infos)))
    out = []
    while rest:
        pick = rest[0]
        if out:
            for j in rest[:12]:                     # 只往後看 12 個，順序不會被打得太亂
                if not like(infos[out[-1]], infos[j]):
                    pick = j
                    break
        out.append(pick)
        rest.remove(pick)
    return out


def similar_pairs(infos: list, order=None) -> int:
    """依順序相鄰的片段裡，有幾對太像。"""
    order = order if order is not None else list(range(len(infos)))
    return sum(1 for a, b in zip(order, order[1:])
               if infos[a] is not None and infos[b] is not None and burst_same(infos[a], infos[b], loose=True))


def burst_rank(infos: list) -> list:
    """一組連拍裡每張的分數：清楚度（跟這組最清楚的比）、亮度接近適中、人臉數、笑臉。"""
    import math
    top = max(math.log1p(max(0.0, i["sharp"])) for i in infos) or 1.0
    out = []
    for i in infos:
        s = 2.0 * math.log1p(max(0.0, i["sharp"])) / top
        s += 1.0 - min(1.0, abs(i["bright"] - 125) / 100.0)
        s += 0.35 * min(3, i["faces"]) + (0.6 if i["smile"] else 0.0)
        out.append(s)
    return out


def travel_plan(items, total: float) -> list:
    """旅行字卡怎麼放。items = [(開始, 結束, 檔案)]（主軌照順序）。回傳 [(開始, 長度, 字卡名稱, 字)]。
    片頭：城市（照出現順序最多 2 個，太長直式會超出）＋日期範圍；換一天：第 N 天 · 城市／月 日；片尾：下一站，再出發。"""
    from .tpl2 import exif_time
    try:
        from .places import place_of
    except Exception:
        place_of = None
    rows = []
    for a, b, path in sorted(items):
        try:
            dt = exif_time(path)
        except Exception:
            dt = None
        city = None
        if place_of is not None:
            try:
                city = place_of(path)
            except Exception:
                city = None
        rows.append((a, b, dt, city))
    cities = []
    for _a, _b, _d, cty in rows:
        if cty and cty not in cities:
            cities.append(cty)
    days = sorted({d.date() for _a, _b, d, _c in rows if d is not None})
    title = (" · ".join(cities[:2]) + "之旅") if cities else "我們的旅行"
    if days:
        d0, d1 = days[0], days[-1]
        if d0 == d1:
            sub = f"{d0.year}.{d0.month:02d}.{d0.day:02d}"
        elif d0.year == d1.year:
            sub = f"{d0.year}.{d0.month:02d}.{d0.day:02d} – {d1.month:02d}.{d1.day:02d}"
        else:
            sub = f"{d0.year}.{d0.month:02d}.{d0.day:02d} – {d1.year}.{d1.month:02d}.{d1.day:02d}"
    else:
        sub = "TRAVEL DIARY"
    total = max(total, max((b for _a, b, _d, _c in rows), default=0.0))
    head = min(4.0, max(1.5, total * 0.25))
    plan = [(0.0, head, "雙線框標題", f"{title}\n{sub}")]
    if len(days) >= 2:
        seen = {days[0]}
        for a, b, dt, cty in rows:
            if dt is None or dt.date() in seen:
                continue
            seen.add(dt.date())
            if a < head + 0.5 or a > total - 4.0:
                continue
            n = (dt.date() - days[0]).days + 1
            plan.append((a + 0.1, min(3.0, max(1.2, b - a - 0.1)), "地圖釘地點",
                         f"第 {n} 天" + (f" · {cty}" if cty else "") + f"\n{dt.month} 月 {dt.day} 日"))
    tail = min(3.5, max(1.5, total * 0.2))
    if total - tail > head + 0.5:
        plan.append((total - tail, tail, "謝謝觀看", "下一站，再出發\nSEE YOU NEXT TRIP"))
    return plan


def peak_time(scored, t0: float, t1: float):
    """在來源 t0~t1 之間（頭尾各留 15%）找分數最高的時間；沒有取樣 → 中間。"""
    if t1 - t0 < 1.0:
        return None
    a, b = t0 + (t1 - t0) * 0.15, t1 - (t1 - t0) * 0.15
    pts = [(t, s) for t, s in (scored or []) if a <= t <= b]
    if not pts:
        return (t0 + t1) / 2
    best = max(s for _t, s in pts)
    near = [t for t, s in pts if s >= best - 1e-6]
    return near[len(near) // 2]


def ramp_points(span: float, peak: float, slow_src: float, slow: float):
    """速度曲線點（輸出時間 0~1）：一般速度 → 在來源 peak 前後 slow_src 秒慢到 slow 倍 → 回一般速度。
    兩邊各留一點過渡（速度曲線本身會平滑內插）。"""
    if span < 2.0:
        return []
    L = min(slow_src, span * 0.4)
    a = max(span * 0.08, min(span * 0.92 - L, peak - L / 2))
    return span_points(span, a, a + L, slow)


def span_points(span: float, a: float, b: float, slow: float):
    """速度曲線點（輸出時間 0~1）：來源 0~a 一般速度、a~b 變成 slow 倍、b~結尾一般速度（slow > 1 = 加速）。"""
    if span <= 0 or b <= a:
        return []
    a, b = max(0.0, a), min(span, b)
    L = b - a
    d1, d2, d3 = a, L / slow, span - b
    T = d1 + d2 + d3
    e = min(0.06, d1 / T * 0.5, d3 / T * 0.5)
    u1, u2 = d1 / T, (d1 + d2) / T
    pts = [[0.0, 1.0], [max(0.0, u1 - e), 1.0], [min(u2, u1 + e), slow], [max(u1, u2 - e), slow], [min(1.0, u2 + e), 1.0], [1.0, 1.0]]
    out = []
    for u, v in pts:
        if out and u <= out[-1][0] + 1e-4:
            continue
        out.append([round(u, 4), v])
    return out


def dull_span(samples, t0: float, t1: float, min_len: float = 2.5):
    """影片來源 t0~t1 裡最長的「無聊段」：畫面幾乎沒動、沒什麼聲音、沒有人臉（等人、對著風景不動、空拍走路…）。
    samples = autopick.analyze_detail 的取樣 (秒, 清楚, 亮度, 手震, 人臉, 變化, 聲音)。
    回傳 (開始, 結束)（來源秒數，頭尾各留 0.6 秒不加速）或 None。"""
    pts = [s for s in (samples or []) if t0 + 0.6 <= s[0] <= t1 - 0.6]
    if len(pts) < 3:
        return None
    best, run = None, []
    gap = max(0.4, min(1.2, (pts[-1][0] - pts[0][0]) / max(1, len(pts) - 1) * 2.5))
    for s in pts + [None]:
        dull = s is not None and s[5] < 3.0 and s[6] < 0.3 and s[4] == 0
        if dull and (not run or s[0] - run[-1][0] <= gap):
            run.append(s)
            continue
        if len(run) >= 2:
            a, b = run[0][0], run[-1][0]
            if b - a >= min_len and (best is None or b - a > best[1] - best[0]):
                best = (a, b)
        run = [s] if dull else []
    return best


def bar_crop(frames):
    """找影片／照片四邊的黑邊（橫式影片轉直式、老電影、螢幕錄影常見）。frames = 幾張 RGB 畫面（同一支影片不同時間），
    每一張那一邊都是黑的才算，而且要上下（左右）一對差不多寬。回傳 (左, 上, 右, 下) 比例（2%~35% 才算，不然 0），全部沒有 → None。"""
    import numpy as np
    res = None
    for f in frames or []:
        if f is None or f.ndim < 2 or f.shape[0] < 16 or f.shape[1] < 16:
            return None
        g = f[:, :, :3].mean(axis=2) if f.ndim == 3 else f.astype(np.float32)
        H, W = g.shape

        def run(lines):
            k = 0
            for ln in lines:
                if float(ln.mean()) < 18 and float(np.percentile(ln, 97)) < 42:
                    k += 1
                else:
                    break
            return k
        n_ = [run(g[:, x] for x in range(W)), run(g[y] for y in range(H)),
              run(g[:, x] for x in range(W - 1, -1, -1)), run(g[y] for y in range(H - 1, -1, -1))]
        # 真的黑邊：黑邊的線一結束，整條都是畫面；黑色背景（黑底的蛋糕、機窗）只有中間一小塊亮，不能裁
        edge = []
        for i_ in range(4):
            best = 0.0
            for q_ in (3, max(4, int((W if i_ % 2 == 0 else H) * 0.03))):
                k_ = n_[i_] + q_
                ln = (g[:, min(W - 1, k_)], g[min(H - 1, k_)], g[:, max(0, W - 1 - k_)], g[max(0, H - 1 - k_)])[i_]
                core = ln[n_[1]:len(ln) - n_[3]] if i_ % 2 == 0 else ln[n_[0]:len(ln) - n_[2]]
                best = max(best, float((core > 26).mean()) if len(core) else 0.0)
            edge.append(best)
        for a_, b_ in ((0, 2), (1, 3)):                      # 一對黑邊：至少一邊很清楚、另一邊也不能只有一小塊
            if max(edge[a_], edge[b_]) < 0.45 or min(edge[a_], edge[b_]) < 0.12:
                n_[a_] = n_[b_] = 0
        cur = (n_[0] / W, n_[1] / H, n_[2] / W, n_[3] / H)
        res = cur if res is None else tuple(min(a, b) for a, b in zip(res, cur))
    if res is None:
        return None
    if res[0] + res[2] > 0.9 or res[1] + res[3] > 0.9:                 # 整張都黑（片頭黑畫面）不算
        return None
    out = [round(v + 0.004, 4) if 0.02 <= v <= 0.35 else 0.0 for v in res]
    for a, b in ((0, 2), (1, 3)):                                        # 黑邊是上下（左右）一對、差不多寬才算（暗暗的夜空、地板不算）
        if not (out[a] and out[b] and abs(out[a] - out[b]) < 0.05):
            out[a] = out[b] = 0.0
    return tuple(out) if any(out) else None


SAFE_BOTTOM = 0.77   # 直式短影音：下面約 23% 被說明文字、音樂名稱擋住
SAFE_TOP = 0.09      # 上面約 9% 是「追蹤中／為你推薦」
SAFE_RIGHT = 0.85    # 右邊按讚、留言、分享按鈕（畫面中段以下）


def snap_text_times(spans, beats, strong, tol=0.35, min_dur=0.4):
    """文字卡拍子：每段 (開始, 長度) 的開始和結束都移到最近的拍子（tol 秒內；強拍優先），長度至少 min_dur。
    回傳新的 [(開始, 長度)]；找不到拍子的那一邊不動。"""
    def near(t):
        c_ = [b for b in strong if abs(b - t) <= tol] or [b for b in beats if abs(b - t) <= tol]
        return min(c_, key=lambda b: abs(b - t)) if c_ else t
    out = []
    for st, du in spans:
        s2 = max(0.0, near(st))
        e2 = near(st + du)
        if e2 - s2 < min_dur:
            e2 = s2 + max(min_dur, du)
        out.append((round(s2, 4), round(e2 - s2, 4)))
    return out


def safe_shift(box, W, H):
    """字的範圍 box=(左, 上, 右, 下)（像素）→ 要移多少 (dx, dy) 才會避開抖音／Shorts／Reels 介面擋住的地方。
    下面、上面優先；右邊按鈕只看畫面 45% 以下。字太大放不下就盡量。不用移 → (0, 0)。"""
    l, t, r, b = box
    dx = dy = 0.0
    hgt = b - t
    if b > H * SAFE_BOTTOM:
        dy = H * SAFE_BOTTOM - b
    if t + dy < H * SAFE_TOP:
        dy = H * SAFE_TOP - t if hgt < H * (SAFE_BOTTOM - SAFE_TOP) else dy
    if r > W * SAFE_RIGHT and b + dy > H * 0.45:
        dx = W * SAFE_RIGHT - r
        if l + dx < W * 0.03:
            dx = min(0.0, W * 0.03 - l)
    return dx, dy


_TRANS_ROTATE = ["向左推", "亮度溶解", "光暈過渡"]


def trans_feature(c):
    """轉場要用的畫面特徵：明暗結構指紋、平均亮度、亮度正規化的小色塊、拍攝日期（照片 EXIF）。讀不到 → None。"""
    try:
        import cv2
        import numpy as np
        from mvmaker.autopick import _dhash
        from .engine import load_picture, frozen_frame
        if c.kind == "video":
            img = frozen_frame(c.path, round(c.src_in + c.src_span() / 2, 2), 160)
        else:
            img = load_picture(c.path, 160)
        img = img[:, :, :3]
        small = cv2.resize(img, (8, 8), interpolation=cv2.INTER_AREA).astype(np.float32)
        day = None
        if c.kind == "photo":
            from .tpl2 import exif_time
            dt = exif_time(c.path)
            day = dt.date() if dt else None
        return {"hash": _dhash(img), "lum": float(small.mean()), "col": small / max(1.0, float(small.mean())), "day": day}
    except Exception:
        return None


def pick_transition(fa, fb, kind_b: str, k: int):
    """依前後畫面挑轉場 → (名稱, 秒數)。"""
    if fa and fb:
        if fa["day"] and fb["day"] and fa["day"] != fb["day"]:
            return "黑場過渡", 0.8
        if bin(fa["hash"] ^ fb["hash"]).count("1") <= 14 and float(abs(fa["col"] - fb["col"]).mean()) < 0.18:
            return "疊影溶解", 0.6
        if abs(fa["lum"] - fb["lum"]) > 70:
            return "閃白", 0.35
    if kind_b == "video":
        return "縮放模糊", 0.4
    return _TRANS_ROTATE[k % len(_TRANS_ROTATE)], 0.5


def level_zoom(angle, W, H):
    """照片轉 angle 度後要放大多少倍，四個角才不會露出黑邊（畫面 W×H、照片原本剛好填滿）。"""
    t = math.radians(abs(angle))
    r = max(W / max(1, H), H / max(1, W))
    return math.cos(t) + r * math.sin(t)

def source_path_of(c):
    """影片真正讀的檔案（防手震過的用新檔；倒轉的用原檔，時間在 face_boxes_at 換算）。"""
    if getattr(c, "reverse", False):
        return c.path
    try:
        from .engine import source_path
        return source_path(c)
    except Exception:
        return c.path


class EditActions:
    # ------------------------------------------------------------ 素材：插入 / 覆蓋 / 加到最後 / 新軌道
    def _media_clips(self, paths, t, track_id):
        out = []
        for path in paths:
            c = self.make_clip(path, t, track_id)
            if c:
                out.append(c)
                t = c.end
        return out

    def _target_track(self, kind="video"):
        if self.sel_track and self.p.track(self.sel_track) and self.p.track(self.sel_track).kind == kind:
            return self.p.track(self.sel_track)
        return self.p.main_track() if kind == "video" else self.p.first_track(kind)

    def insert_media(self, paths):
        """插入：放在播放位置，同一軌後面的片段往後推。"""
        from .library import media_kind
        paths = [x for x in paths if media_kind(x)]
        if not paths:
            return
        kind = "audio" if all(media_kind(x) == "audio" for x in paths) else "video"
        tr = self._target_track(kind)
        if tr.locked:
            self.say("這一軌已鎖定", "warn")
            return
        self.checkpoint()
        t = self.playhead
        # 播放頭在片段中間：先剪開
        for c in list(self.p.track_clips(tr.id)):
            if c.start + 0.05 < t < c.end - 0.05:
                split_clip(self.p, c, t)
        cs = self._media_clips(paths, t, tr.id)
        total = sum(c.dur for c in cs)
        before = starts_of(self.p)
        for c in self.p.clips:
            if c.track == tr.id and c.start >= t - 0.02:
                c.start = round(c.start + total, 3)
        follow_links(self.p, before)
        for c in cs:
            c.track = tr.id
            self.p.clips.append(c)
        self._add_to_media(paths)
        self.select([c.id for c in cs])
        self.after_edit()
        self.say(f"已插入 {len(cs)} 個片段，後面的片段往後移 {total:.1f} 秒", "ok")

    def overwrite_media(self, paths):
        """覆蓋：放在播放位置，蓋掉原本那一段。"""
        from .library import media_kind
        paths = [x for x in paths if media_kind(x)]
        if not paths:
            return
        kind = "audio" if all(media_kind(x) == "audio" for x in paths) else "video"
        tr = self._target_track(kind)
        if tr.locked:
            self.say("這一軌已鎖定", "warn")
            return
        self.checkpoint()
        t = self.playhead
        cs = self._media_clips(paths, t, tr.id)
        a, b = t, t + sum(c.dur for c in cs)
        self._clear_range(tr.id, a, b)
        for c in cs:
            c.track = tr.id
            self.p.clips.append(c)
        self._add_to_media(paths)
        self.select([c.id for c in cs])
        self.after_edit()
        self.say(f"已覆蓋 {b - a:.1f} 秒", "ok")

    def _clear_range(self, tid, a, b):
        """把一軌上 a~b 的內容清掉（片段會被剪開）。"""
        for c in list(self.p.track_clips(tid)):
            if c.end <= a + 1e-6 or c.start >= b - 1e-6:
                continue
            if c.start < a - 0.05:
                r = split_clip(self.p, c, a)
                c = r or c
            if c.end > b + 0.05:
                split_clip(self.p, c, b)
            self.p.clips = [x for x in self.p.clips if x.id != c.id]

    def media_new_track(self, paths):
        from .library import media_kind
        paths = [x for x in paths if media_kind(x)]
        if not paths:
            return
        kind = "audio" if all(media_kind(x) == "audio" for x in paths) else "video"
        self.checkpoint()
        tr = self.p.add_track(kind)
        cs = self._media_clips(paths, self.playhead, tr.id)
        for c in cs:
            c.track = tr.id
            self.p.clips.append(c)
        self._add_to_media(paths)
        self.select([c.id for c in cs])
        self.after_edit()
        self.say(f"放在新的「{tr.name}」", "ok")

    def _add_to_media(self, paths):
        changed = False
        for x in paths:
            if x not in self.p.media:
                self.p.media.append(x)
                changed = True
        if changed:
            self.library.refresh_media()

    # ------------------------------------------------------------ 修剪 / 剪下 / 接起來
    def _clips_or_under(self):
        cs = self.selected_clips()
        if cs:
            return cs
        t = self.playhead
        main = self.p.main_track().id
        return [c for c in self.p.clips if c.track == main and c.start < t < c.end]

    def trim_to_playhead(self, side):
        """修剪開頭到播放頭（side=start）或結尾到播放頭（side=end）。"""
        t = self.playhead
        cs = [c for c in self._clips_or_under() if c.start + 0.05 < t < c.end - 0.05]
        if not cs:
            self.say("播放位置要在片段上", "warn")
            return
        self.checkpoint()
        for c in cs:
            r = split_clip(self.p, c, t)
            if not r:
                continue
            gone = c if side == "start" else r
            part = partner_of(self.p, gone)              # 分離的聲音也剪掉同一段
            drop = {gone.id} | ({part.id} if part and part.kind == "audio" else set())
            self.p.clips = [x for x in self.p.clips if x.id not in drop]
            if self.ripple and side == "start":
                # 自動接合：後面的往前補
                d = t - c.start
                before = starts_of(self.p)
                for x in self.p.clips:
                    if x.track == c.track and x.start >= t - 0.02:
                        x.start = round(x.start - d, 3)
                follow_links(self.p, before)
        self.sel = [x for x in self.sel if self.p.clip(x)]
        self.after_edit()
        self.say("已修剪到播放位置", "ok")

    def ripple_trim(self, side):
        """剪映式 Q / W：刪掉播放位置左邊（Q）或右邊（W）那一段，後面的片段自動往前接。"""
        t = self.playhead
        cs = [c for c in self._clips_or_under() if c.start + 0.05 < t < c.end - 0.05]
        cs = [c for c in cs if not (self.p.track(c.track) and self.p.track(c.track).locked)]
        if not cs:
            self.say("播放位置要在片段上（Q 刪左邊、W 刪右邊）", "warn")
            return
        self.checkpoint()
        new_t = t
        for c in sorted(cs, key=lambda c: -c.start):
            c0, e0 = c.start, c.end
            r = split_clip(self.p, c, t)
            if not r:
                continue
            gone, keep = (c, r) if side == "start" else (r, c)
            part = partner_of(self.p, gone)              # 分離的聲音也剪掉同一段
            drop = {gone.id} | ({part.id} if part and part.kind == "audio" else set())
            self.p.clips = [x for x in self.p.clips if x.id not in drop]
            before = starts_of(self.p)
            d = (t - c0) if side == "start" else (e0 - t)
            if side == "start":
                keep.start = round(c0, 3)
                new_t = min(new_t, c0)
                edge = t
            else:
                edge = e0
            for x in self.p.clips:
                if x.track == c.track and x.id != keep.id and x.start >= edge - 0.02:
                    x.start = round(max(0.0, x.start - d), 3)
            follow_links(self.p, before)
        self.sel = [x for x in self.sel if self.p.clip(x)]
        if side == "start":
            self.set_playhead(new_t)
        self.after_edit()
        self.say("已刪掉播放位置" + ("左邊" if side == "start" else "右邊") + "，後面自動接上", "ok")

    def split_all_tracks(self):
        """Ctrl+Shift+B：不管選了什麼，播放位置上每一軌（沒鎖的）都一起剪開。"""
        keep = list(self.sel)
        self.sel = []
        try:
            self.split_at_playhead()
        finally:
            self.sel = [x for x in keep if self.p.clip(x)]

    def cut(self):
        if not self.sel:
            return
        self.copy()
        self.delete_selected(self.ripple)
        self.say("已剪下：移動播放位置後按 Ctrl+V 貼上")

    def close_gaps_selected(self):
        """選取的片段之間的空白都接起來（每一軌各自接）。"""
        cs = self.selected_clips()
        if len(cs) < 2:
            tid = cs[0].track if cs else (self.sel_track or self.p.main_track().id)
            self.close_all_gaps(tid)
            return
        self.checkpoint()
        before = starts_of(self.p)
        for tid in {c.track for c in cs}:
            mine = sorted([c for c in cs if c.track == tid], key=lambda c: c.start)
            # 中間夾著沒選的片段也一起接，不然後面那段會疊到它上面
            mine = [c for c in self.p.track_clips(tid) if mine[0].start <= c.start <= mine[-1].start]
            t = mine[0].start
            for c in mine:
                c.start = round(t, 3)
                t = c.end
        follow_links(self.p, before)
        self.after_edit()
        self.say("選取片段之間的空白都接起來了", "ok")

    def toggle_auto_ripple(self):
        self.ripple = not self.ripple
        if hasattr(self, "b_ripple"):
            self.b_ripple.setChecked(self.ripple)
        self.say("後面自動往前接：" + ("開（刪除、修剪後，後面的片段自動往前接）" if self.ripple else "關"), "ok")

    # ------------------------------------------------------------ 旋轉 / 裁切比例 / 靜音
    def rotate90(self, d):
        cs = [c for c in self.selected_clips() if c.is_visual()]
        if not cs:
            self.say("先選影片或照片", "warn")
            return
        self.checkpoint()
        for c in cs:
            c.rotation = round(((c.rotation + d * 90) + 180) % 360 - 180, 2)
        self.after_edit(audio=False)

    def crop_ratio(self, ratio):
        """裁切成固定比例（置中）。"""
        cs = [c for c in self.selected_clips() if c.kind in ("video", "photo")]
        if not cs:
            self.say("先選影片或照片", "warn")
            return
        from mvmaker.media import probe
        self.checkpoint()
        for c in cs:
            if ratio == "原比例":
                c.crop_l = c.crop_r = c.crop_t = c.crop_b = 0.0
                continue
            try:
                if c.kind == "photo":
                    from .engine import load_picture
                    h, w = load_picture(c.path, 800).shape[:2]
                else:
                    info = probe(c.path)
                    w, h = info["width"] or 16, info["height"] or 9
            except Exception:
                w, h = 16, 9
            rw, rh = (int(x) for x in ratio.split(":"))
            want = rw / rh
            have = w / h
            c.crop_l = c.crop_r = c.crop_t = c.crop_b = 0.0
            if have > want:
                cut = (1 - want / have) / 2
                c.crop_l = c.crop_r = round(cut, 4)
            else:
                cut = (1 - have / want) / 2
                c.crop_t = c.crop_b = round(cut, 4)
        self.after_edit(audio=False)
        self.say(f"已裁切成 {ratio}", "ok")

    def mute_selected(self):
        cs = [c for c in self.selected_clips() if c.has_audio()]
        if not cs:
            return
        self.checkpoint()
        on = not all(c.mute for c in cs)
        for c in cs:
            c.mute = on
        self.after_edit()
        self.say("靜音" if on else "取消靜音")

    def volume_step(self, d):
        """Ctrl+↑ / ↓：選取片段音量大一點 / 小一點（每次 10%，0~300%）。連按只算一次復原。"""
        cs = [c for c in self.selected_clips() if c.has_audio()]
        if not cs:
            self.say("先在時間軸上點選有聲音的片段", "warn")
            return
        key = tuple(c.id for c in cs)
        now = time.time()
        if getattr(self, "_vol_step", None) != key or now - getattr(self, "_vol_t", 0) > 1.5:
            self.checkpoint()
        self._vol_step, self._vol_t = key, now
        for c in cs:
            c.volume = round(max(0.0, min(3.0, c.volume + 0.1 * d)), 2)
            if d > 0 and c.mute:
                c.mute = False
        self.after_edit()
        self.say(f"音量 {int(round(cs[0].volume * 100))}%")

    def loudness_match(self):
        """Ctrl+Alt+U：選取片段的音量統一（量每段聽起來多大聲，調到一樣大聲；只選一個 = 同一軌全部）。
        以大家的中間值為準，音量 10%~300%；靜音或沒聲音的片段不動；一次復原。"""
        from .audio import loudness_db
        cs = [c for c in self.selected_clips() if c.has_audio() and not c.mute and c.path]
        if len(cs) == 1:
            cs = [c for c in self.p.clips if c.track == cs[0].track and c.has_audio() and not c.mute and c.path]
        if len(cs) < 2:
            self.say("先選兩個以上有聲音的片段（Ctrl+點選），或只選一個 = 同一軌全部", "warn")
            return
        self.say(f"正在量 {len(cs)} 段的音量…")
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.processEvents()
        except Exception:
            pass
        raw = {}
        for c in cs:
            db = loudness_db(c.path, c.src_in, max(0.4, c.src_span()))
            if db is not None:
                raw[c.id] = db
        if len(raw) < 2:
            self.say("量不到聲音（片段太短或沒有聲音）", "warn")
            return
        import math as _m
        eff = sorted(raw[c.id] + 20 * _m.log10(max(0.01, c.volume)) for c in cs if c.id in raw)
        target = eff[len(eff) // 2] if len(eff) % 2 else (eff[len(eff) // 2 - 1] + eff[len(eff) // 2]) / 2
        self.checkpoint()
        changed = 0
        for c in cs:
            if c.id not in raw:
                continue
            nv = round(max(0.1, min(3.0, 10 ** ((target - raw[c.id]) / 20))), 2)
            if abs(nv - c.volume) >= 0.01:
                c.volume = nv
                changed += 1
        self.after_edit()
        self.say(f"音量統一好了：{changed} 段有調整（以中間值為準，Ctrl+Z 復原）" if changed else "這些片段本來就差不多大聲")

    def dur_step(self, d):
        """Ctrl+Shift+↑ / ↓：選取片段長 / 短 0.5 秒，同一軌後面的片段跟著往後推 / 往前接（排照片很快）。
        影片、聲音不能超過原始檔長度；最短 0.2 秒。連按只算一次復原。"""
        cs = [c for c in self.selected_clips() if not (self.p.track(c.track) and self.p.track(c.track).locked)]
        if not cs:
            self.say("先在時間軸上點選片段（Ctrl+Shift+↑ 長 0.5 秒、↓ 短 0.5 秒）", "warn")
            return
        key = tuple(c.id for c in cs)
        now = time.time()
        if getattr(self, "_dur_step", None) != key or now - getattr(self, "_dur_t", 0) > 1.5:
            self.checkpoint()
        self._dur_step, self._dur_t = key, now
        ids = {c.id for c in cs}
        changed = 0
        for c in sorted(cs, key=lambda c: -c.start):
            if self._set_dur_ripple(c, c.dur + 0.5 * d, ids):
                changed += 1
        self.after_edit()
        if changed:
            self.say(f"片段長度 {cs[0].dur:.1f} 秒（後面的片段跟著移）")
        else:
            self.say("已經是最長 / 最短了", "warn")

    def _set_dur_ripple(self, c, nd, ids):
        """把片段 c 改成 nd 秒，同一軌後面的片段（和它們分離的聲音）跟著移。影片聲音不超過原始檔。回傳有沒有改。"""
        o = partner_of(self.p, c)
        if c.kind == "audio" and o is not None and o.id not in ids:
            c, o = o, c                  # 只選了分離的聲音：影片和聲音要一樣長，從影片那一軌改（後面的片段才會讓開）
        elif c.kind == "audio" and o is not None:
            return False                 # 影片和它分離的聲音都選了：改影片那一段時會一起改，不要改兩次（後面會對不上）
        before = starts_of(self.p)
        old_end, old_dur = c.end, c.dur
        nd = max(0.2, round(nd, 3))
        if c.src_len > 0 and c.kind in ("video", "audio") and c.dur > 0 and nd > old_dur:
            rate = c.src_span() / c.dur
            avail = (c.src_len - c.src_in) if not c.reverse else c.src_len
            if rate > 0:
                nd = min(nd, max(old_dur, round(avail / rate, 3)))
        delta = round(nd - old_dur, 3)
        if abs(delta) < 1e-6:
            return False
        c.dur = nd
        # 分離出去的聲音（同時開始、一樣長）一起改
        for x in self.p.clips:
            if x.id != c.id and (x.linked == c.id or c.linked == x.id) and abs(x.start - c.start) < 1e-3 \
                    and abs(x.dur - old_dur) < 1e-3:
                x.dur = nd
        for x in self.p.clips:
            if x.track == c.track and x.id != c.id and x.start >= old_end - 0.02:
                x.start = round(max(0.0, x.start + delta), 3)
        follow_links(self.p, before)
        return True

    def dur_match(self):
        """Ctrl+Alt+L：選取的片段長度都改成跟「第一個點的」一樣（排照片投影片一樣長；後面的片段跟著移）。"""
        cs = [c for c in self.selected_clips() if not (self.p.track(c.track) and self.p.track(c.track).locked)]
        if len(cs) < 2:
            self.say("先選兩個以上的片段（Ctrl+點選），第一個點的長度會套到其他片段", "warn")
            return
        first = next((c for c in cs if c.id == (self.sel[0] if self.sel else None)), cs[0])
        self.checkpoint()
        ids = {c.id for c in cs}
        n = 0
        short = 0
        for c in sorted(cs, key=lambda c: -c.start):
            if c is first:
                continue
            if self._set_dur_ripple(c, first.dur, ids):
                n += 1
            if abs(c.dur - first.dur) > 1e-3:
                short += 1
        self.after_edit()
        msg = f"{n} 個片段改成 {first.dur:.1f} 秒（後面的片段跟著移）"
        if short:
            msg += f"；{short} 個影片／聲音原始檔不夠長，改到最長"
        self.say(msg, "warn" if short else "")

    def audio_fade_toggle(self):
        """Ctrl+Alt+F：選取片段的聲音淡入淡出 1 秒（片段短就用三分之一長度）；再按一次拿掉。"""
        cs = [c for c in self.selected_clips() if c.has_audio()]
        if not cs:
            self.say("先在時間軸上點選有聲音的片段", "warn")
            return
        on = all(c.fade_in > 0.05 and c.fade_out > 0.05 for c in cs)
        self.checkpoint()
        for c in cs:
            v = 0.0 if on else round(min(1.0, c.dur / 3), 2)
            c.fade_in = c.fade_out = v
        self.after_edit()
        self.say("已拿掉聲音淡入淡出" if on else f"聲音淡入淡出 {len(cs)} 個片段（再按一次 Ctrl+Alt+F 拿掉）")

    _AUTO_MOVES = ("慢推", "左飄", "拉遠", "右飄", "上搖", "推近", "下搖", "呼吸")

    def auto_motion_toggle(self):
        """Ctrl+Alt+M：選取的照片每張加不同的慢慢運鏡（推近、拉遠、左右飄、上下搖輪流）。
        已經有關鍵影格的照片不動；全部都有了再按一次 → 確認後拿掉。"""
        from .tpl2 import move_keys
        import random as _rd
        cs = sorted([c for c in self.selected_clips() if c.kind == "photo"], key=lambda c: (c.track, c.start))
        if not cs:
            self.say("先在時間軸上點選照片片段（可以 Ctrl+A 全選）", "warn")
            return
        todo = [c for c in cs if not c.keyframes]
        if not todo:
            if not self.confirm(f"拿掉 {len(cs)} 張照片的運鏡（關鍵影格）嗎？"):
                return
            self.checkpoint()
            for c in cs:
                c.keyframes = []
            self.after_edit(audio=False)
            self.say(f"已拿掉 {len(cs)} 張照片的運鏡")
            return
        self.checkpoint()
        k0 = sum(1 for c in self.p.clips if c.kind == "photo" and c.keyframes) % len(self._AUTO_MOVES)
        for j, c in enumerate(todo):
            name = self._AUTO_MOVES[(k0 + j) % len(self._AUTO_MOVES)]
            base = {k: getattr(c, k) for k in ("x", "y", "scale", "rotation", "opacity")}
            ks = move_keys(name, c.dur, _rd.Random(j))
            c.keyframes = [dict(base, **k) for k in ks]
        self.after_edit(audio=False)
        skip = len(cs) - len(todo)
        self.say(f"{len(todo)} 張照片加了運鏡（推近、拉遠、左右飄輪流）" + (f"，{skip} 張已經有關鍵影格沒動" if skip else "")
                 + "；全部都有了再按一次 Ctrl+Alt+M 可以拿掉")

    def shuttle(self, k):
        """J / K / L：J 倒退 5 秒（播放中就接著播）、K 暫停、L 播放。"""
        if k == 0:
            self.pause()
        elif k > 0:
            if not (self.playing or self.want_play):
                self.play()
        else:
            was = self.playing
            if was:
                self.pause()
            self.set_playhead(max(0.0, self.playhead - 5))
            if was:
                self.play()

    # ------------------------------------------------------------ 顏色標籤 / 彩色標記
    def set_color_mark(self, color):
        cs = self.selected_clips()
        if not cs:
            self.say("先選片段", "warn")
            return
        self.checkpoint()
        for c in cs:
            c.color_label = color
        self.after_edit(audio=False, refresh_props=False)

    def select_same_mark(self):
        c = self.primary_clip()
        if not c or not c.color_label:
            self.say("先選一個有顏色標籤的片段", "warn")
            return
        self.select([x.id for x in self.p.clips if x.color_label == c.color_label])

    def color_mark_menu(self, m: QMenu):
        sub = m.addMenu("顏色標籤")
        for name, col in MARK_COLORS:
            sub.addAction(f"● {name}", lambda col=col: self.set_color_mark(col))
        sub.addAction("清除", lambda: self.set_color_mark(""))
        sub.addSeparator()
        sub.addAction("選取相同顏色的片段", self.select_same_mark)

    def add_color_marker(self, i):
        name, col = MARK_COLORS[i]
        self.checkpoint()
        self.p.markers.append(Marker(round(self.playhead, 3), f"{name}色標記", col))
        self.after_edit(audio=False)

    # ------------------------------------------------------------ 移動 / 跳轉 / 選取
    def goto_clip_edge(self, end):
        c = self.primary_clip()
        if c:
            self.set_playhead(c.end if end else c.start)
            self.timeline.ensure_visible(self.playhead)

    def goto_marker(self, n):
        ms = sorted(m.t for m in self.p.markers)
        t = self.playhead
        nxt = next((x for x in ms if x > t + 1e-3), None) if n > 0 else \
            next((x for x in reversed(ms) if x < t - 1e-3), None)
        if nxt is not None:
            self.set_playhead(nxt)
            self.timeline.ensure_visible(nxt)

    def select_neighbor(self, n):
        c = self.primary_clip()
        if not c:
            main = self.p.main_track().id
            cs = self.p.track_clips(main)
            if cs:
                self.select([cs[0].id])
            return
        cs = self.p.track_clips(c.track)
        i = next((k for k, x in enumerate(cs) if x.id == c.id), 0) + n
        if 0 <= i < len(cs):
            self.select([cs[i].id])
            self.set_playhead(cs[i].start)
            self.timeline.ensure_visible(cs[i].start)

    def swap_neighbor(self, n):
        """Alt+Shift+← / →：選取的片段和同一軌前一個 / 後一個片段交換位置（排照片順序很快；中間空白保留）。"""
        c = self.primary_clip()
        if not c:
            self.say("先在時間軸上點選一個片段", "warn")
            return
        tr = self.p.track(c.track)
        if tr is not None and getattr(tr, "locked", False):
            self.say("這一軌鎖住了", "warn")
            return
        cs = self.p.track_clips(c.track)
        i = next((k for k, x in enumerate(cs) if x.id == c.id), None)
        j = None if i is None else i + n
        if j is None or not (0 <= j < len(cs)):
            self.say("已經是第一個 / 最後一個片段", "warn")
            return
        o = cs[j]
        if (c.group and c.group == o.group) or c.group or o.group:
            self.say("群組裡的片段不能交換（先 Ctrl+Alt+G 取消群組）", "warn")
            return
        a, b = (o, c) if n < 0 else (c, o)          # a 在前、b 在後
        gap = round(b.start - a.end, 3)
        s0 = a.start
        self.checkpoint()
        na, nb = round(s0 + b.dur + max(0.0, gap), 3), round(s0, 3)
        for x, ns in ((a, na), (b, nb)):              # 分離出來的聲音跟著一起移
            lk = self.p.clip(x.linked) if x.linked else None
            if lk is not None and lk.track != x.track:
                lk.start = round(max(0.0, lk.start + ns - x.start), 3)
        a.start, b.start = na, nb
        # 轉場留在原來的位置（第一個的進場、接縫的轉場不跟著跑）
        a.trans, b.trans = b.trans, a.trans
        a.trans_dur, b.trans_dur = b.trans_dur, a.trans_dur
        a.trans_at, b.trans_at = b.trans_at, a.trans_at
        self.after_edit()
        self.set_playhead(c.start)
        self.timeline.ensure_visible(c.start)
        self.say("已和" + ("前" if n < 0 else "後") + "一個片段交換位置", "ok")

    def _sel_run(self):
        """同一軌選取的連續片段（給倒過來、打亂用）；不行就說原因並回傳 None。"""
        hint = "先選同一軌兩個以上連在一起的片段（Ctrl+點選或 Ctrl+Shift+→）"
        c = self.primary_clip()
        if not c:
            self.say(hint, "warn")
            return None
        tr = self.p.track(c.track)
        if tr is not None and getattr(tr, "locked", False):
            self.say("這一軌鎖住了", "warn")
            return None
        ids = set(self.sel)
        cs = self.p.track_clips(c.track)
        idx = [k for k, x in enumerate(cs) if x.id in ids]
        if len(idx) < 2:
            self.say(hint, "warn")
            return None
        if idx != list(range(idx[0], idx[-1] + 1)):
            self.say("選取的片段中間夾著沒選的片段，先選連在一起的", "warn")
            return None
        seq = [cs[k] for k in idx]
        if any(x.group for x in seq):
            self.say("群組裡的片段不能換順序（先 Ctrl+Alt+G 取消群組）", "warn")
            return None
        return seq

    def _reorder(self, seq, order):
        """把連續片段 seq 改成 order 的順序（order 是 seq 裡片段的新排列）。
        中間空白、轉場留在原來的位置，分離出來的聲音跟著走；一次復原。"""
        gaps = [round(max(0.0, b.start - a.end), 3) for a, b in zip(seq, seq[1:])]
        trans = [(x.trans, x.trans_dur, x.trans_at) for x in seq]
        self.checkpoint()
        t = seq[0].start
        for k, x in enumerate(order):
            ns = round(t, 3)
            lk = self.p.clip(x.linked) if x.linked else None
            if lk is not None and lk.track != x.track:
                lk.start = round(max(0.0, lk.start + ns - x.start), 3)
            x.start = ns
            x.trans, x.trans_dur, x.trans_at = trans[k]
            t = ns + x.dur + (gaps[k] if k < len(gaps) else 0.0)
        self.after_edit()

    def reverse_order(self):
        """Ctrl+Alt+R：同一軌選取的連續片段順序倒過來（照片投影片倒著排；中間空白、轉場留在原位，分離的聲音跟著走）。"""
        seq = self._sel_run()
        if not seq:
            return
        self._reorder(seq, list(reversed(seq)))
        self.say(f"{len(seq)} 個片段順序倒過來了", "ok")

    def shuffle_order(self):
        """Ctrl+Alt+H：同一軌選取的連續片段隨機打亂順序（每按一次都不一樣、一定和原本不同；空白、轉場留在原位）。"""
        import random
        seq = self._sel_run()
        if not seq:
            return
        order = list(seq)
        for _ in range(20):
            random.shuffle(order)
            if [x.id for x in order] != [x.id for x in seq]:
                break
        self._reorder(seq, order)
        self.say(f"{len(seq)} 個片段打亂順序了（不喜歡再按一次 Ctrl+Alt+H，或 Ctrl+Z 復原）", "ok")

    def sort_by_time(self):
        """Ctrl+Alt+O：同一軌選取的連續片段依拍攝時間排（照片讀 EXIF，沒有就用檔案時間；早的在前）。
        只選一個 → 同一軌全部連續片段。空白、轉場留在原位，分離的聲音跟著；一次復原。"""
        from .tpl2 import _shot_time
        c = self.primary_clip()
        if c is not None and len([x for x in self.selected_clips() if x.track == c.track]) == 1:
            cs = self.p.track_clips(c.track)
            if len(cs) >= 2:
                self.sel = [x.id for x in cs]
        seq = self._sel_run()
        if not seq:
            return
        keys = {}
        for x in seq:
            try:
                keys[x.id] = _shot_time(x.path) if x.path and os.path.exists(x.path) else float("inf")
            except Exception:
                keys[x.id] = float("inf")
        order = sorted(seq, key=lambda x: (keys[x.id], seq.index(x)))
        if [x.id for x in order] == [x.id for x in seq]:
            self.say("已經是照拍攝時間排好的順序", "ok")
            return
        self._reorder(seq, order)
        self.say(f"{len(seq)} 個片段依拍攝時間排好了（Ctrl+Z 復原）", "ok")

    @staticmethod
    def _rainbow_key(path):
        """照片／影片的主要顏色 → 排序用的 (組, 值)：彩色的照色相（紅→橙→黃→綠→藍→紫），灰灰的放最後照亮度。"""
        import cv2
        import numpy as np
        from .scenes import _raw
        img = _raw(path, 96)
        hsv = cv2.cvtColor(np.ascontiguousarray(img[:, :, :3]), cv2.COLOR_RGB2HSV).reshape(-1, 3).astype(np.float32)
        h = hsv[:, 0] * (np.pi / 90.0)            # OpenCV 色相 0~180 → 弧度
        sat, val = hsv[:, 1] / 255.0, hsv[:, 2] / 255.0
        w = sat * val
        w = w * (val > 0.15)
        if float(w.mean()) < 0.12:
            return (1, -float(val.mean()))
        ang = math.atan2(float((np.sin(h) * w).sum()), float((np.cos(h) * w).sum()))
        hue = (math.degrees(ang) + 360.0 + 12.0) % 360.0     # 稍微偏紅的紫紅也算紅（排最前面）
        return (0, hue)

    def rainbow_order(self):
        """Ctrl+Alt+I：同一軌選取的連續片段依照片顏色排成彩虹（紅→橙→黃→綠→藍→紫，灰灰的放最後）。
        只選一個 → 同一軌全部。空白、轉場留在原位，分離的聲音跟著；一次復原。"""
        c = self.primary_clip()
        if c is not None and len([x for x in self.selected_clips() if x.track == c.track]) == 1:
            cs = self.p.track_clips(c.track)
            if len(cs) >= 2:
                self.sel = [x.id for x in cs]
        seq = self._sel_run()
        if not seq:
            return
        keys = {}
        for x in seq:
            try:
                keys[x.id] = self._rainbow_key(x.path) if x.kind in ("photo", "video") and x.path and os.path.exists(x.path) \
                    else (2, 0.0)
            except Exception:
                keys[x.id] = (2, 0.0)
        order = sorted(seq, key=lambda x: (keys[x.id], seq.index(x)))
        if [x.id for x in order] == [x.id for x in seq]:
            self.say("已經是照顏色排好的順序", "ok")
            return
        self._reorder(seq, order)
        self.say(f"{len(seq)} 個片段依顏色排成彩虹（紅→橙→黃→綠→藍→紫；Ctrl+Z 復原）", "ok")

    def spread_similar(self):
        """Ctrl+Shift+V：同一軌選取的連續片段（只選一個 = 同一軌全部），太像的照片（同一個地方連拍好幾張）不要排在一起，
        盡量保持原本的先後順序。空白、轉場留在原位，分離的聲音跟著；一次復原。"""
        c = self.primary_clip()
        if c is not None and len([x for x in self.selected_clips() if x.track == c.track]) == 1:
            cs = self.p.track_clips(c.track)
            if len(cs) >= 2:
                self.sel = [x.id for x in cs]
        seq = self._sel_run()
        if not seq:
            return
        infos = [spread_info(x.path) if x.kind == "photo" and x.path and os.path.exists(x.path) else None for x in seq]
        before = similar_pairs(infos)
        if not before:
            self.say("沒有太像的照片排在一起", "ok")
            return
        order_i = spread_similar_plan(infos)
        after = similar_pairs(infos, order_i)
        if after >= before or order_i == list(range(len(seq))):
            self.say(f"有 {before} 對很像的照片相鄰，但照片太少分不開（可以刪掉幾張連拍，Ctrl+Shift+D 挑最好的）", "warn")
            return
        self._reorder(seq, [seq[k] for k in order_i])
        self.say(f"很像的照片分開了：相鄰太像的從 {before} 對變 {after} 對（Ctrl+Z 復原）", "ok")

    def fit_to_music(self):
        """Ctrl+Alt+E：同一軌選取的連續片段（只選一個 = 同一軌全部）裡的照片／字卡等平均拉長或縮短，
        讓最後一段剛好在音樂結束時結束（影片長度不動；每張最短 0.5 秒）。中間空白不動，分離的聲音跟著；一次復原。"""
        c = self.primary_clip()
        if c is not None and len([x for x in self.selected_clips() if x.track == c.track]) == 1:
            cs = self.p.track_clips(c.track)
            if len(cs) >= 2:
                self.sel = [x.id for x in cs]
        seq = self._sel_run()
        if not seq:
            return
        ids = {x.id for x in seq}
        mus = [x for x in self.p.clips if x.kind == "audio" and x.id not in ids and x.dur >= 8.0
               and not (x.linked and x.linked in ids)]
        if not mus:
            self.say("時間軸上沒有音樂（8 秒以上的聲音片段），先把歌放到音樂軌", "warn")
            return
        target = max(x.end for x in mus)
        flex = [x for x in seq if x.kind not in ("video", "audio")]
        if not flex:
            self.say("選取的都是影片，影片長度不能改（先選照片或字卡）", "warn")
            return
        cur = seq[-1].end
        need = target - cur
        if abs(need) < 0.05:
            self.say("已經剛好在音樂結束時結束", "ok")
            return
        tot = sum(x.dur for x in flex)
        new_tot = tot + need
        if new_tot < 0.5 * len(flex):
            self.say(f"音樂太短：{len(flex)} 張照片每張最短 0.5 秒也超過，請少選幾張", "warn")
            return
        k = new_tot / tot
        self.checkpoint()
        for x in sorted(flex, key=lambda x: -x.start):
            self._set_dur_ripple(x, max(0.5, x.dur * k), ids)
        # 四捨五入的誤差補在最後一張可以改的
        rest = round(target - seq[-1].end, 3)
        if abs(rest) > 1e-3:
            last = max(flex, key=lambda x: x.start)
            self._set_dur_ripple(last, max(0.5, last.dur + rest), ids)
        self.after_edit()
        self.say(f"{len(flex)} 張照片每張約 {flex[0].dur:.1f} 秒，剛好在音樂結束 {target:.1f} 秒時結束（Ctrl+Z 復原）", "ok")

    def select_duplicates(self):
        """Ctrl+Alt+W：找時間軸上重複或幾乎一樣的照片／影片畫面（連拍、同一張放兩次），
        選起來（保留第一次出現的），可以直接按 Delete 刪掉。只看沒鎖住的軌道。"""
        from mvmaker.autopick import _dhash
        from .engine import load_picture, frozen_frame
        locked = {tr.id for tr in self.p.tracks if getattr(tr, "locked", False)}
        cs = sorted([c for c in self.p.clips if c.kind in ("photo", "video") and c.path and c.track not in locked
                     and os.path.exists(c.path)], key=lambda c: (c.start, c.track))
        if len(cs) < 2:
            self.say("時間軸上的照片／影片少於兩個，沒有重複可找", "warn")
            return
        cache = getattr(self, "_dup_hash", None)
        if cache is None:
            cache = self._dup_hash = {}
        seen, dup = [], []
        for c in cs:
            key = (c.path, round(c.src_in, 1) if c.kind == "video" else 0)
            h = cache.get(key)
            if h is None:
                try:
                    img = frozen_frame(c.path, round(c.src_in + min(1.0, c.dur * 0.3), 2), 160) if c.kind == "video" \
                        else load_picture(c.path, 160)
                    import cv2
                    import numpy as np
                    h = (_dhash(img[:, :, :3]), cv2.resize(img[:, :, :3], (8, 8), interpolation=cv2.INTER_AREA).astype(np.int16))
                except Exception:
                    h = None
                cache[key] = h
            if h is None:
                continue
            # 明暗結構（dhash）一樣，顏色也要接近才算重複（只看結構的話，同構圖不同顏色會被當成一樣）
            if any(bin(h[0] ^ o[0]).count("1") <= 5 and float(abs(h[1] - o[1]).mean()) < 14 for o in seen):
                dup.append(c.id)
            else:
                seen.append(h)
        if not dup:
            self.say(f"檢查了 {len(cs)} 個片段，沒有重複的照片", "ok")
            return
        self.select(dup)
        self.say(f"找到 {len(dup)} 個重複（或幾乎一樣）的片段，已經選起來：要刪掉就按 Delete（Shift+Delete 刪掉並接上）", "warn")

    def select_blurry(self):
        """Ctrl+Alt+J：找時間軸上拍糊（失焦、手震）的照片／影片畫面，選起來，可以直接按 Delete 刪掉。
        看「細節」不看內容：把畫面縮成一半再比較細紋，清楚的照片細紋多、糊掉的照片細紋幾乎沒有
        （藍天、白牆這種本來就沒細節的不會被當成糊）。只看沒鎖住的軌道。"""
        from .engine import load_picture, frozen_frame
        import cv2
        import numpy as np
        locked = {tr.id for tr in self.p.tracks if getattr(tr, "locked", False)}
        cs = sorted([c for c in self.p.clips if c.kind in ("photo", "video") and c.path and c.track not in locked
                     and os.path.exists(c.path)], key=lambda c: (c.start, c.track))
        if not cs:
            self.say("時間軸上沒有照片／影片可以檢查", "warn")
            return
        cache = getattr(self, "_blur_score", None)
        if cache is None:
            cache = self._blur_score = {}
        scores = {}
        for c in cs:
            key = (c.path, round(c.src_in, 1) if c.kind == "video" else 0)
            r = cache.get(key)
            if r is None:
                try:
                    img = frozen_frame(c.path, round(c.src_in + min(1.0, c.dur * 0.4), 2), 480) if c.kind == "video" \
                        else load_picture(c.path, 480)
                    r = blur_ratio(img[:, :, :3])
                except Exception:
                    r = -1.0
                cache[key] = r
            if r >= 0:
                scores[c.id] = r
        if not scores:
            self.say("讀不到照片，沒辦法檢查", "warn")
            return
        med = float(np.median(list(scores.values())))
        bad = [cid for cid, r in scores.items() if r < 0.2 or (r < 0.3 and r < med * 0.5)]
        if not bad:
            self.say(f"檢查了 {len(scores)} 個片段，都很清楚，沒有拍糊的", "ok")
            return
        self.select(bad)
        self.say(f"找到 {len(bad)} 個拍糊（失焦或手震）的片段，已經選起來：要刪掉就按 Delete（Shift+Delete 刪掉並接上）", "warn")

    @staticmethod
    def exposure_bad(info):
        """依 light_info 判斷是不是「救不回來」的曝光：回傳 "太暗"／"過曝"，還可以用回 None。
        太暗 = 平均很暗而且大部分是黑的（AI 補光提亮也只會一片雜訊）；過曝 = 大半張都白掉（細節已經沒有了）。"""
        mean, dark, hot, subj, back = info
        if mean < 0.1 and dark > 0.7:
            return "太暗"
        if hot > 0.5 and mean > 0.82:
            return "過曝"
        return None

    def black_bars_toggle(self):
        """Ctrl+Shift+W：自動裁掉黑邊。影片或照片四邊有黑框（直式影片放進橫式、老電影上下黑邊、截圖錄影的黑邊），
        找出來裁掉，畫面自動放大填好。有選片段就做選取的，沒選就做全部照片／影片；已經手動裁切的不動；再按一次改回。一次復原。"""
        p = self.p
        locked = {tr.id for tr in p.tracks if getattr(tr, "locked", False)}
        sel = [c for c in p.clips if c.id in self.sel] if self.sel else []
        cand = [c for c in (sel or p.clips) if c.kind in ("photo", "video") and c.track not in locked and c.scene in ("", "無")]
        done = [c for c in cand if getattr(c, "_bars", None)]
        if done:
            self.checkpoint()
            for c in done:
                if (c.crop_l, c.crop_t, c.crop_r, c.crop_b) == c._bars:
                    c.crop_l = c.crop_t = c.crop_r = c.crop_b = 0.0
                c._bars = None
            self.after_edit()
            self.say(f"{len(done)} 段改回沒裁黑邊", "ok")
            return
        todo = [c for c in cand if not (c.crop_l or c.crop_t or c.crop_r or c.crop_b)]
        if not todo:
            self.say("沒有可以檢查的照片或影片（已經手動裁切過的不動）", "warn")
            return
        items = [(c.id, c.kind, c.path, c.src_in, c.src_span()) for c in todo]

        def job(progress, cancelled, log):
            from .engine import load_picture, frozen_frame
            out = {}
            for k, (cid, kind, path, t0, span) in enumerate(items):
                if cancelled():
                    break
                try:
                    if kind == "photo":
                        fr = [load_picture(path, 480)]
                    else:
                        fr = [frozen_frame(path, round(t0 + span * u, 2), 480) for u in (0.2, 0.5, 0.8)]
                    out[cid] = bar_crop(fr)
                except Exception:
                    out[cid] = None
                progress((k + 1) / len(items))
            return out

        def done_(res):
            n = self.apply_bar_crop(res)
            if not n:
                self.say("沒有找到有黑邊的照片或影片", "warn")
                return
            self.say(f"{n} 段裁掉黑邊、畫面放大填好（再按一次 Ctrl+Shift+W 改回）", "ok")

        self.jobs.run("找黑邊", job, on_done=done_)

    def apply_bar_crop(self, res: dict) -> int:
        """res = {片段 id: (左, 上, 右, 下) 或 None}：設定裁切，記住（再按改回）。"""
        todo = [(self.p.clip(cid), cr) for cid, cr in res.items() if cr]
        todo = [(c, cr) for c, cr in todo if c is not None and not (c.crop_l or c.crop_t or c.crop_r or c.crop_b)]
        if not todo:
            return 0
        self.checkpoint()
        for c, cr in todo:
            c.crop_l, c.crop_t, c.crop_r, c.crop_b = cr
            c._bars = tuple(cr)
        self.after_edit()
        return len(todo)

    def text_beat_toggle(self):
        """Ctrl+Shift+Y：文字卡拍子：標題、字卡、大字的出現和消失都對齊音樂拍子（±0.35 秒內，強拍優先）。
        有選就做選取的文字，沒選就做全部文字（字幕表的字幕不動）；再按一次改回。一次復原。"""
        p = self.p
        locked = {tr.id for tr in p.tracks if getattr(tr, "locked", False)}
        sel = [c for c in p.clips if c.id in self.sel] if self.sel else []
        subt = {tr.id for tr in p.tracks if tr.kind == "text" and tr.name in ("字幕", "倒數")}
        cand = [c for c in (sel or p.clips) if c.kind == "text" and c.track not in locked and c.track not in subt
                and c.text.strip()]
        done = [c for c in cand if getattr(c, "_tbeat", None)]
        if done:
            self.checkpoint()
            for c in done:
                c.start, c.dur = c._tbeat
                c._tbeat = None
            self.after_edit()
            self.say(f"{len(done)} 段文字改回原本的時間", "ok")
            return
        if not cand:
            self.say("時間軸上沒有標題／文字可以對齊拍子", "warn")
            return
        bm = self.timeline.beat_marks()
        if len(bm) < 4:
            self.say("時間軸上要有一段 8 秒以上的音樂，而且節拍分析好了（上面尺規出現金色小點）才能對齊", "warn")
            return
        beats = [t for t, _ in bm]
        strong = [t for t, s_ in bm if s_]
        new = snap_text_times([(c.start, c.dur) for c in cand], beats, strong)
        ch = [(c, st, du) for c, (st, du) in zip(cand, new) if abs(st - c.start) > 0.005 or abs(du - c.dur) > 0.005]
        if not ch:
            self.say("文字本來就在拍子上了", "ok")
            return
        self.checkpoint()
        for c, st, du in ch:
            c._tbeat = (c.start, c.dur)
            c.start, c.dur = st, du
        self.after_edit()
        self.say(f"{len(ch)} 段文字的出現和消失對齊到拍子上（再按一次 Ctrl+Shift+Y 改回）", "ok")

    def safe_zone_toggle(self):
        """Ctrl+Shift+Q：直式影片的字（字幕、標題）自動躲開抖音／Shorts／Reels 介面會擋住的地方
        （下面說明文字、右邊按讚按鈕、上面標籤）。有選片段就做選取的，沒選就做全部文字；有關鍵影格的不動；再按一次改回。一次復原。"""
        p = self.p
        locked = {tr.id for tr in p.tracks if getattr(tr, "locked", False)}
        sel = [c for c in p.clips if c.id in self.sel] if self.sel else []
        cand = [c for c in (sel or p.clips) if c.kind == "text" and c.track not in locked and not c.keyframes and c.text.strip()]
        done = [c for c in cand if getattr(c, "_safe", None)]
        if done:
            self.checkpoint()
            for c in done:
                c.x, c.y = c._safe
                c._safe = None
            self.after_edit()
            self.say(f"{len(done)} 段文字改回原本位置", "ok")
            return
        W, H = p.size(540)
        if H < W * 1.3:
            self.say("這個功能是給直式（9:16）影片用的：橫式影片不會被手機介面擋住", "warn")
            return
        import numpy as np
        from .text import render_text
        moves = []
        for c in cand:
            try:
                src = render_text(c, min(W, H))
            except Exception:
                continue
            if src is None or src.ndim != 3 or src.shape[2] < 4:
                continue
            ys, xs = np.nonzero(src[:, :, 3] > 24)
            if not len(xs):
                continue
            s_ = c.scale or 1.0
            h, w = src.shape[:2]
            cx, cy = W / 2 + c.x * W, H / 2 + c.y * H
            box = (cx + (xs.min() - w / 2) * s_, cy + (ys.min() - h / 2) * s_, cx + (xs.max() - w / 2) * s_, cy + (ys.max() - h / 2) * s_)
            dx, dy = safe_shift(box, W, H)
            if abs(dx) > 1 or abs(dy) > 1:
                moves.append((c, dx / W, dy / H))
        if not moves:
            self.say("文字都在安全範圍內，不會被手機介面擋住", "ok")
            return
        self.checkpoint()
        for c, ddx, ddy in moves:
            c._safe = (c.x, c.y)
            c.x = round(c.x + ddx, 4)
            c.y = round(c.y + ddy, 4)
        self.after_edit()
        self.say(f"{len(moves)} 段文字移到手機介面不會擋住的地方（再按一次 Ctrl+Shift+Q 改回）", "ok")

    def select_bad_exposure(self):
        """Ctrl+Shift+U：找時間軸上曝光壞掉（幾乎全黑、大半白掉）的照片／影片畫面，選起來，可以直接按 Delete 刪掉。
        只是有點暗、有點亮的不算（那種用 Ctrl+Shift+A AI 補光就好）。只看沒鎖住的軌道。"""
        from .engine import load_picture, frozen_frame
        locked = {tr.id for tr in self.p.tracks if getattr(tr, "locked", False)}
        cs = sorted([c for c in self.p.clips if c.kind in ("photo", "video") and c.path and c.track not in locked
                     and os.path.exists(c.path)], key=lambda c: (c.start, c.track))
        if not cs:
            self.say("時間軸上沒有照片／影片可以檢查", "warn")
            return
        cache = getattr(self, "_expo_bad", None)
        if cache is None:
            cache = self._expo_bad = {}
        bad, kinds, n = [], {}, 0
        for c in cs:
            key = (c.path, round(c.src_in, 1) if c.kind == "video" else 0, os.path.getmtime(c.path))
            if key not in cache:
                try:
                    img = frozen_frame(c.path, round(c.src_in + min(1.0, c.dur * 0.4), 2), 320) if c.kind == "video" \
                        else load_picture(c.path, 320)
                    cache[key] = self.exposure_bad(self.light_info(img[:, :, :3]))
                except Exception:
                    cache[key] = "?"
            r = cache[key]
            if r == "?":
                continue
            n += 1
            if r:
                bad.append(c.id)
                kinds[r] = kinds.get(r, 0) + 1
        if not n:
            self.say("讀不到照片，沒辦法檢查", "warn")
            return
        if not bad:
            self.say(f"檢查了 {n} 個片段，曝光都還可以（有點暗、有點亮的可以按 Ctrl+Shift+A AI 補光）", "ok")
            return
        self.select(bad)
        parts = "、".join(f"{k} {v} 個" for k, v in kinds.items())
        self.say(f"找到 {len(bad)} 個曝光壞掉的片段（{parts}），已經選起來：要刪掉就按 Delete（Shift+Delete 刪掉並接上）", "warn")

    def burst_best(self):
        """Ctrl+Shift+D：連拍挑最好的一張。時間軸上前後相連、幾乎一樣的照片（連拍）分成一組，
        每組留下最清楚、亮度最好、人臉最多（笑臉更好）的那張，其他的選起來，按 Shift+Delete 就刪掉並接上。
        跟 Ctrl+Alt+W 不同：那個保留第一張，這個保留「拍得最好」的那張。只看沒鎖住的軌道。"""
        from .engine import load_picture
        locked = {tr.id for tr in self.p.tracks if getattr(tr, "locked", False)}
        cs = sorted([c for c in self.p.clips if c.kind == "photo" and c.path and c.track not in locked
                     and os.path.exists(c.path)], key=lambda c: (c.track, c.start))
        if len(cs) < 2:
            self.say("時間軸上的照片少於兩張，沒有連拍可挑", "warn")
            return
        cache = getattr(self, "_burst_info", None)
        if cache is None:
            cache = self._burst_info = {}
        info = {}
        for c in cs:
            r = cache.get(c.path)
            if r is None:
                try:
                    r = burst_info(load_picture(c.path, 640)[:, :, :3])
                except Exception:
                    r = False
                cache[c.path] = r
            if r:
                info[c.id] = r
        groups, cur = [], []
        for c in cs:
            r = info.get(c.id)
            if r is None:
                if len(cur) > 1:
                    groups.append(cur)
                cur = []
                continue
            if cur:
                prev = cur[-1]
                first = cur[0]
                if prev.track == c.track and burst_same(info[prev.id], r) and burst_same(info[first.id], r, loose=True):
                    cur.append(c)
                    continue
                if len(cur) > 1:
                    groups.append(cur)
            cur = [c]
        if len(cur) > 1:
            groups.append(cur)
        if not groups:
            self.say(f"檢查了 {len(cs)} 張照片，沒有找到連拍（前後幾乎一樣的照片）", "ok")
            return
        drop = []
        for gp in groups:
            sc = burst_rank([info[c.id] for c in gp])
            best = max(range(len(gp)), key=lambda k: sc[k])
            drop += [c.id for k, c in enumerate(gp) if k != best]
        self.select(drop)
        self.say(f"找到 {len(groups)} 組連拍，每組留下拍得最好的一張（最清楚、亮度好、笑臉），其他 {len(drop)} 張已經選起來："
                 "按 Shift+Delete 刪掉並接上（Delete 只刪掉）", "warn")

    def blur_fill_toggle(self):
        """Ctrl+Alt+Q：直式照片放在橫式影片（或橫的放直式）兩邊會黑黑的 → 改成「模糊背景」：
        照片完整顯示，旁邊用同一張放大模糊填滿（剪映的背景模糊）。有選片段就只改選取的，沒選就找全部比例不合的照片／影片。
        全部都已經是模糊背景 → 再按一次改回「填滿」。一次復原。"""
        from .engine import media_dims
        p = self.p
        locked = {tr.id for tr in p.tracks if getattr(tr, "locked", False)}
        sel = [c for c in p.clips if c.id in self.sel] if self.sel else []
        cand = [c for c in (sel or p.clips) if c.kind in ("photo", "video") and c.track not in locked
                and c.scene in ("", "無")]
        if not sel:
            W, H = p.size(360)
            ar = W / max(1, H)
            keep = []
            for c in cand:
                try:
                    vw, vh = media_dims(c)
                except Exception:
                    continue
                r = (vw / max(1, vh)) / ar
                if r < 0.85 or r > 1.18:      # 比例差很多才算（4:3 放 16:9 也算）
                    keep.append(c)
            cand = keep
        if not cand:
            self.say("沒有比例不合的照片／影片（選取片段再按 Ctrl+Alt+Q 也可以）", "warn")
            return
        on = all(c.fit == "模糊背景" for c in cand)
        self.checkpoint()
        for c in cand:
            c.fit = "填滿" if on else "模糊背景"
        self.after_edit()
        self.say(f"{len(cand)} 個片段改回填滿" if on else
                 f"{len(cand)} 個片段改成模糊背景：照片完整顯示，旁邊用同一張模糊填滿（再按一次改回填滿）", "ok")

    @staticmethod
    def _face_box(path):
        """照片裡人臉（大的幾張合起來）的範圍，0~1 的 (左, 上, 右, 下)；找不到人臉 → None。有快取。"""
        cache = EditActions.__dict__.get("_FACE_BOX_CACHE")
        if cache is None:
            cache = {}
            setattr(EditActions, "_FACE_BOX_CACHE", cache)
        try:
            key = (path, os.path.getmtime(path))
        except Exception:
            return None
        if key in cache:
            return cache[key]
        box = None
        try:
            from PIL import Image as _I, ImageOps as _IO
            import numpy as _n
            from mvmaker.autopick import detect_faces
            with _I.open(path) as im:
                im = _IO.exif_transpose(im).convert("RGB")
                im.thumbnail((640, 640))
                arr = _n.asarray(im)
            fs = detect_faces(arr)
            if fs:
                big = fs[0][2] * fs[0][3]
                fs = [f for f in fs[:4] if f[2] * f[3] >= big * 0.25]
                h, w = arr.shape[:2]
                x0 = min(f[0] for f in fs) / w
                y0 = min(f[1] for f in fs) / h
                x1 = max(f[0] + f[2] for f in fs) / w
                y1 = max(f[1] + f[3] for f in fs) / h
                fh = y1 - y0
                box = (max(0.0, x0), max(0.0, y0 - fh * 0.35), min(1.0, x1), min(1.0, y1 + fh * 0.15))   # 頭髮、下巴也算進去
        except Exception:
            box = None
        cache[key] = box
        return box

    @staticmethod
    def _face_crop_for(box, ar_photo, ar_frame):
        """照片填滿畫面時，讓人臉在畫面裡：回傳 (crop_l, crop_t, crop_r, crop_b)。
        只裁掉離人臉遠的那一邊（留下的部分以人臉為中心），縮放不變；不用裁 → None。"""
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        if ar_photo < ar_frame * 0.98:                 # 照片比較高：上下有一段看不到
            v = ar_photo / ar_frame                    # 看得到的高度（照片高度的幾成）
            half = max(v / 2, min(cy, 1 - cy))
            t, b = max(0.0, cy - half), max(0.0, 1 - (cy + half))
            if t < 0.02 and b < 0.02:
                return None
            return (0.0, round(t, 4), 0.0, round(b, 4))
        if ar_photo > ar_frame * 1.02:                 # 照片比較寬：左右有一段看不到
            v = ar_frame / ar_photo
            half = max(v / 2, min(cx, 1 - cx))
            l_, r_ = max(0.0, cx - half), max(0.0, 1 - (cx + half))
            if l_ < 0.02 and r_ < 0.02:
                return None
            return (round(l_, 4), 0.0, round(r_, 4), 0.0)
        return None

    def face_crop_toggle(self):
        """Ctrl+Shift+F：照片「填滿」畫面時上下（或左右）會被切掉，常常切到頭 → 自動找人臉，讓人臉留在畫面中間附近。
        有選片段就只改選取的，沒選就看全部照片；已經手動裁切過的不動。全部都已經對準過 → 再按一次拿掉（改回原本置中）。一次復原。"""
        from .engine import media_dims
        p = self.p
        locked = {tr.id for tr in p.tracks if getattr(tr, "locked", False)}
        sel = [c for c in p.clips if c.id in self.sel] if self.sel else []
        cand = [c for c in (sel or p.clips) if c.kind == "photo" and c.track not in locked and c.scene in ("", "無")
                and (c.fit or "填滿") == "填滿"]
        done = [c for c in cand if getattr(c, "_facecrop", None)]
        if done:
            self.checkpoint()
            for c in done:
                if (c.crop_l, c.crop_t, c.crop_r, c.crop_b) == c._facecrop:
                    c.crop_l = c.crop_t = c.crop_r = c.crop_b = 0.0
                c._facecrop = None
            self.after_edit()
            self.say(f"{len(done)} 張照片改回原本置中", "ok")
            return
        W, H = p.size(360)
        ar = W / max(1, H)
        todo = []
        nf = 0
        for c in cand:
            if c.crop_l or c.crop_t or c.crop_r or c.crop_b:
                continue
            try:
                vw, vh = media_dims(c)
            except Exception:
                continue
            box = self._face_box(c.path)
            if box is None:
                continue
            nf += 1
            cr = self._face_crop_for(box, vw / max(1, vh), ar)
            if cr:
                todo.append((c, cr))
        if not todo:
            self.say("沒有需要調的照片：" + ("人臉本來就在畫面裡" if nf else "找不到有人臉、而且會被切掉的照片"), "warn")
            return
        self.checkpoint()
        for c, cr in todo:
            c.crop_l, c.crop_t, c.crop_r, c.crop_b = cr
            c._facecrop = cr
        self.after_edit()
        self.say(f"{len(todo)} 張照片對準人臉：填滿畫面時不會再切到頭（再按一次改回置中）", "ok")

    # ---------------------------------------------------------------- v3.46：照片慢慢推向人臉
    @staticmethod
    def _face_push_keys(box, vw, vh, crop, W, H, dur):
        """照片「填滿」畫面時，慢慢推近到人臉的關鍵影格（只回傳 t / scale / x / y 的變化量）；推不了 → None。
        box = 人臉 0~1 範圍（照片座標）、crop = (左, 上, 右, 下)。放大後不會露出黑邊。"""
        cl, ct, cr, cb = crop
        cw_, ch_ = max(1e-3, 1 - cl - cr), max(1e-3, 1 - ct - cb)
        base = max(W / vw, H / vh)
        Pw, Ph = vw * cw_ * base / W, vh * ch_ * base / H           # 照片在畫面上的大小（畫面寬高的幾倍）
        if Pw < 0.999 or Ph < 0.999:
            return None
        fx, fy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        X = 0.5 + ((fx - cl) / cw_ - 0.5) * Pw
        Y = 0.5 + ((fy - ct) / ch_ - 0.5) * Ph
        if not (0.0 <= X <= 1.0 and 0.0 <= Y <= 1.0):
            return None
        fh = (box[3] - box[1]) / ch_ * Ph
        s1 = max(1.12, min(1.35, 0.55 / max(0.05, fh)))
        mx, my = max(0.0, (s1 * Pw - 1) / 2), max(0.0, (s1 * Ph - 1) / 2)
        x1 = max(-mx, min(mx, (X - 0.5) * (0.25 - s1)))
        y1 = max(-my, min(my, (Y - 0.5) * (0.25 - s1) - 0.04))
        return [dict(t=0.0, ease="慢進慢出", scale=1.02, x=0.0, y=0.0),
                dict(t=round(max(0.1, dur), 3), ease="慢進慢出", scale=round(s1, 4), x=round(x1, 4), y=round(y1, 4))]

    def face_push_toggle(self):
        """Ctrl+Shift+P：照片慢慢推近到人臉（找不到人臉的照片就一般慢推）。有選片段就只做選取的，沒選就看全部照片；
        已經有關鍵影格的不動。全部都做過了 → 再按一次拿掉。一次復原。"""
        from .engine import media_dims
        p = self.p
        locked = {tr.id for tr in p.tracks if getattr(tr, "locked", False)}
        sel = [c for c in p.clips if c.id in self.sel] if self.sel else []
        cand = [c for c in (sel or p.clips) if c.kind == "photo" and c.track not in locked and c.scene in ("", "無")
                and (c.fit or "填滿") == "填滿"]
        done = [c for c in cand if getattr(c, "_facepush", None) and c.keyframes]
        todo = [c for c in cand if not c.keyframes]
        if done and not todo:
            self.checkpoint()
            for c in done:
                c.keyframes = []
                c._facepush = None
            self.after_edit(audio=False)
            self.say(f"{len(done)} 張照片拿掉推近人臉的運鏡", "ok")
            return
        if not todo:
            self.say("沒有可以加運鏡的照片（已經有關鍵影格的不動；「完整顯示」的照片不做）", "warn")
            return
        W, H = p.size(360)
        plan, nf = [], 0
        for c in todo:
            ks = None
            box = self._face_box(c.path)
            if box is not None:
                try:
                    vw, vh = media_dims(c)
                    ks = self._face_push_keys(box, vw, vh, (c.crop_l, c.crop_t, c.crop_r, c.crop_b), W, H, c.dur)
                except Exception:
                    ks = None
            if ks:
                nf += 1
            else:
                ks = [dict(t=0.0, ease="線性", scale=1.02, x=0.0, y=0.0), dict(t=round(c.dur, 3), ease="線性", scale=1.1, x=0.0, y=0.0)]
            plan.append((c, ks))
        self.checkpoint()
        for c, ks in plan:
            base = {k: getattr(c, k) for k in ("x", "y", "scale", "rotation", "opacity")}
            c.keyframes = [dict(base, t=k["t"], ease=k["ease"], scale=round(base["scale"] * k["scale"], 4),
                                x=round(base["x"] + k["x"], 4), y=round(base["y"] + k["y"], 4)) for k in ks]
            c._facepush = True
        self.after_edit(audio=False)
        self.say(f"{len(plan)} 張照片加了運鏡：{nf} 張慢慢推近人臉" + (f"，{len(plan) - nf} 張沒有人臉就一般慢推" if len(plan) > nf else "")
                 + "（再按一次 Ctrl+Shift+P 拿掉；人臉被切掉的照片先按 Ctrl+Shift+F 對準人臉）", "ok")

    # ---------------------------------------------------------------- v3.86：臉部對齊（孩子長大影片）
    FA_TARGET = (0.5, 0.42)  # 兩眼中間放在畫面的這裡（左右、上下 0~1）
    FA_MAXZ = 3.0            # 最多放大幾倍（再大就太糊，不對齊這張）

    @staticmethod
    def _eye_marks(path):
        """照片裡最大那張臉的兩隻眼睛，0~1 的 ((左眼 x, y), (右眼 x, y))（照片座標、左邊那隻在前）；找不到 → None。有快取。"""
        cache = EditActions.__dict__.get("_EYE_CACHE")
        if cache is None:
            cache = {}
            setattr(EditActions, "_EYE_CACHE", cache)
        try:
            key = (path, os.path.getmtime(path))
        except Exception:
            return None
        if key in cache:
            return cache[key]
        res = None
        try:
            from PIL import Image as _I, ImageOps as _IO
            import numpy as _n
            from mvmaker.autopick import detect_eyes
            with _I.open(path) as im:
                im = _IO.exif_transpose(im).convert("RGB")
                im.thumbnail((800, 800))
                arr = _n.asarray(im)
            e = detect_eyes(arr)
            if e:
                h, w = arr.shape[:2]
                res = ((e[0][0] / w, e[0][1] / h), (e[1][0] / w, e[1][1] / h))
        except Exception:
            res = None
        cache[key] = res
        return res

    @staticmethod
    def face_align_solve(eyes, vw, vh, crop, W, H, dist=None, target=None):
        """算一張「填滿」照片要怎麼放，兩眼中間才會在 target、兩眼水平、兩眼距離 = dist（畫面像素）。
        回傳 (x, y, scale, rotation, 最小 scale)：最小 scale = 眼睛放在 target 又不露出黑邊最少要放大多少。
        dist=None → 用這張不放大時的眼距。座標跟 engine 一樣：照片先依 max(W/vw, H/vh) 放大，再裁切、縮放、繞中心轉。"""
        tx, ty = target or EditActions.FA_TARGET
        cl, ct, cr, cb = crop
        b = max(W / max(1, vw), H / max(1, vh))
        Iw, Ih = vw * max(1e-3, 1 - cl - cr) * b, vh * max(1e-3, 1 - ct - cb) * b
        (lx, ly), (rx, ry) = eyes
        pl = ((lx - cl) * vw * b, (ly - ct) * vh * b)
        pr = ((rx - cl) * vw * b, (ry - ct) * vh * b)
        ex, ey = pr[0] - pl[0], pr[1] - pl[1]
        el = max(1e-3, math.hypot(ex, ey))
        th = math.atan2(ey, ex)
        th = max(-0.6, min(0.6, th))
        mx, my = (pl[0] + pr[0]) / 2, (pl[1] + pr[1]) / 2
        T = (tx * W, ty * H)
        ca, sa = math.cos(th), math.sin(th)
        smin = 0.0
        for qx, qy in ((0, 0), (W, 0), (0, H), (W, H)):       # 畫面四個角都要落在照片裡
            dx, dy = qx - T[0], qy - T[1]
            # R⁻¹：engine 用 getRotationMatrix2D(-rot)，rot = -θ → 轉 θ；反轉換轉 -θ
            vx, vy = ca * dx + sa * dy, -sa * dx + ca * dy
            for v, m_, size in ((vx, mx, Iw), (vy, my, Ih)):
                if v > 0:
                    smin = max(smin, v / max(1e-3, size - m_))
                elif v < 0:
                    smin = max(smin, -v / max(1e-3, m_))
        sc_ = (dist / el) if dist else 1.0
        sc_ = max(sc_, smin * 1.004)                          # 多一點點，邊緣不會有 1 像素的暗線
        # 照片中心在畫面上的位置：C = T - A(m - c)，A = sc·[[cos, sin], [-sin, cos]]（OpenCV 的角度 = -rot = θ）
        ux, uy = mx - Iw / 2, my - Ih / 2
        Cx = T[0] - sc_ * (ca * ux + sa * uy)
        Cy = T[1] - sc_ * (-sa * ux + ca * uy)
        return (round((Cx - W / 2) / W, 4), round((Cy - H / 2) / H, 4), round(sc_, 4), round(-math.degrees(th), 2), smin)

    def face_align_toggle(self):
        """Alt+Shift+F：臉部對齊（孩子長大、一年一張的影片）——每張照片的兩眼放在畫面同一個地方、一樣大、轉成水平，
        換照片時臉不會跳來跳去。選取的照片（只選一張 = 同一軌全部；沒選 = 全部）；有關鍵影格、動態、場景的不動，
        找不到眼睛或要放大太多的跳過。照片一定蓋滿畫面不露黑邊。記在片段上 _align，再按一次改回。一次復原。"""
        from .engine import media_dims
        p = self.p
        locked = {tr.id for tr in p.tracks if getattr(tr, "locked", False)}
        sel = [c for c in p.clips if c.id in self.sel] if self.sel else []
        if len(sel) == 1:
            sel = [c for c in p.track_clips(sel[0].track)]
        cand = [c for c in (sel or p.clips) if c.kind == "photo" and c.track not in locked and c.scene in ("", "無", None)
                and c.path and os.path.exists(c.path)]
        done = [c for c in cand if getattr(c, "_align", None)]
        if done:
            self.checkpoint()
            for c in done:
                c.x, c.y, c.scale, c.rotation = c._align
                c._align = None
            self.after_edit(audio=False)
            self.say(f"{len(done)} 張照片改回原本的位置（Ctrl+Z 復原）", "ok")
            return
        todo = [c for c in cand if not c.keyframes and (c.motion in ("", "無", None)) and (c.fit or "填滿") == "填滿"]
        if not todo:
            self.say("沒有可以對齊的照片（要「填滿」、沒有關鍵影格和動態的照片）", "warn")
            return
        W, H = p.size(720)
        info = []
        for c in todo:
            e = self._eye_marks(c.path)
            if not e:
                continue
            try:
                vw, vh = media_dims(c)
            except Exception:
                continue
            crop = (c.crop_l, c.crop_t, c.crop_r, c.crop_b)
            x0, y0, s0, r0, smin = self.face_align_solve(e, vw, vh, crop, W, H)
            b = max(W / max(1, vw), H / max(1, vh))
            el = math.hypot((e[1][0] - e[0][0]) * vw * b, (e[1][1] - e[0][1]) * vh * b)
            info.append((c, e, vw, vh, crop, el, smin))
        if len(info) < 2:
            self.say("找得到眼睛的照片不到兩張，沒辦法對齊（側臉、太小的臉找不到）", "warn")
            return
        need = sorted(el * max(1.0, smin) for (_, _, _, _, _, el, smin) in info)
        dist = need[len(need) // 2]                          # 大部分照片都能用的眼距（中位數）
        dist = max(dist, W * 0.06)
        self.checkpoint()
        n, skip = 0, len(todo) - len(info)
        for (c, e, vw, vh, crop, el, smin) in info:
            x_, y_, s_, r_, _ = self.face_align_solve(e, vw, vh, crop, W, H, dist=dist)
            if s_ > self.FA_MAXZ:
                skip += 1
                continue
            c._align = (c.x, c.y, c.scale, c.rotation)
            c.x, c.y, c.scale, c.rotation = x_, y_, s_, r_
            n += 1
        self.after_edit(audio=False)
        self.say(f"{n} 張照片的臉對齊了（兩眼在同一個位置、一樣大、轉正）" + (f"，{skip} 張找不到眼睛或要放大太多跳過" if skip else "")
                 + "（再按一次 Alt+Shift+F 改回，Ctrl+Z 復原）", "ok")

    # ---------------------------------------------------------------- v3.87：AI 人臉馬賽克
    def face_mosaic_toggle(self):
        """Alt+Shift+M：選取的照片／影片自動找出所有人臉打上馬賽克（影片每秒看 8 張、臉移動也跟著蓋）；
        臉的位置記在片段上（face_track），輸出、多核心都一樣。再按一次換成「模糊」，第三次拿掉。一次復原。"""
        from mvmaker.autopick import face_track
        sel = [c for c in self.selected_clips() if c.kind in ("photo", "video") and c.path and os.path.exists(c.path)
               and not (self.p.track(c.track) and getattr(self.p.track(c.track), "locked", False))]
        if not sel:
            self.say("先選要打馬賽克的照片或影片（路人、小朋友的臉）", "warn")
            return
        on = [c for c in sel if c.face_mosaic not in ("", "無")]
        if on and len(on) == len(sel):
            self.checkpoint()
            if all(c.face_mosaic == "馬賽克" for c in on):
                for c in on:
                    c.face_mosaic = "模糊"
                self.after_edit(audio=False)
                self.say(f"{len(on)} 個片段的臉改成模糊（再按一次 Alt+Shift+M 拿掉）", "ok")
                return
            for c in on:
                c.face_mosaic, c.face_track = "無", []
            self.after_edit(audio=False)
            self.say(f"拿掉 {len(on)} 個片段的人臉馬賽克（Ctrl+Z 復原）", "ok")
            return
        self.say("AI 正在找人臉…", "info")
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.processEvents()
        except Exception:
            pass
        plans, nf = {}, 0
        for c in sel:
            if c.face_mosaic not in ("", "無"):
                continue
            try:
                if c.kind == "video":
                    tr = face_track(source_path_of(c), True, c.src_in, c.src_in + c.src_span())
                else:
                    tr = face_track(c.path, False)
            except Exception:
                tr = []
            if any(e[1] for e in tr):
                plans[c.id] = tr
                nf += max(len(e[1]) for e in tr)
        if not plans:
            self.say("選取的片段裡找不到人臉（太小、側臉或背對鏡頭找不到）", "warn")
            return
        self.checkpoint()
        for c in sel:
            if c.id in plans:
                c.face_track = plans[c.id]
                c.face_mosaic = "馬賽克"
        self.after_edit(audio=False)
        self.say(f"{len(plans)} 個片段的人臉打上馬賽克（最多 {nf} 張臉；再按一次 Alt+Shift+M 改成模糊，第三次拿掉）", "ok")

    # ---------------------------------------------------------------- v3.89：人像自動美顏
    BEAUTY = (0.4, 0.12)     # 磨皮、提亮（輕輕的，看起來自然）

    def _portrait_face(self, c):
        """片段裡最大的臉有多高（0~1）；沒有人臉 → 0。照片用 _face_box，影片看片段 30% 的那一格。"""
        if c.kind == "photo":
            b = self._face_box(c.path)
            return (b[3] - b[1]) if b else 0.0
        cache = EditActions.__dict__.get("_PFACE_CACHE")
        if cache is None:
            cache = {}
            setattr(EditActions, "_PFACE_CACHE", cache)
        key = (c.path, round(c.src_in, 1), round(c.dur, 1))
        if key not in cache:
            v = 0.0
            try:
                from .engine import frozen_frame
                from mvmaker.autopick import detect_faces
                fr = frozen_frame(c.path, round(c.src_in + min(1.5, c.src_span() * 0.3), 2), 640)
                fs = detect_faces(fr[:, :, :3])
                if fs:
                    v = fs[0][3] / max(1, fr.shape[0])
            except Exception:
                v = 0.0
            cache[key] = v
        return cache[key]

    def beauty_toggle(self):
        """Alt+Shift+B：人像自動美顏——有人臉（臉夠大）的照片／影片自動加輕輕的磨皮和提亮（只動皮膚的顏色範圍），
        風景、沒有人的不動；自己調過美顏的不動。選取的（沒選 = 全部）。記在片段上 _beauty，再按一次拿掉。一次復原。"""
        sel = [c for c in self.selected_clips() if c.kind in ("photo", "video")]
        if not sel:
            sel = [c for c in self.p.clips if c.kind in ("photo", "video")]
        sel = [c for c in sel if c.path and os.path.exists(c.path) and c.scene in ("", "無", None)
               and not (self.p.track(c.track) and getattr(self.p.track(c.track), "locked", False))]
        done = [c for c in sel if getattr(c, "_beauty", None)]
        if done:
            self.checkpoint()
            for c in done:
                c.beauty_smooth, c.beauty_white = c._beauty
                c._beauty = None
            self.after_edit(audio=False)
            self.say(f"拿掉 {len(done)} 個片段的自動美顏（Ctrl+Z 復原）", "ok")
            return
        todo = [c for c in sel if c.beauty_smooth <= 0.01 and c.beauty_white <= 0.01]
        hit = [c for c in todo if self._portrait_face(c) >= 0.08]
        if not hit:
            self.say("選取的片段裡沒有夠大的人臉（風景、遠遠的人不用美顏）", "warn")
            return
        self.checkpoint()
        for c in hit:
            c._beauty = (c.beauty_smooth, c.beauty_white)
            big = min(1.0, self._portrait_face(c) / 0.25)        # 臉越大（近拍）磨皮多一點
            c.beauty_smooth = round(self.BEAUTY[0] * (0.6 + 0.4 * big), 3)
            c.beauty_white = self.BEAUTY[1]
        self.after_edit(audio=False)
        self.say(f"{len(hit)} 個有人臉的片段加了自然美顏（磨皮、提亮；再按一次 Alt+Shift+B 拿掉）", "ok")

    # ---------------------------------------------------------------- v4.1：AI 白平衡（偏黃、偏藍、偏綠自動校正）
    WB_KEEP = 0.8           # 超過的部分校正 80%：留一點原本的氣氛（室內暖光、陰天冷調不會變得死白）

    @staticmethod
    def wb_cast(img):
        """看一張畫面偏什麼色：只看「應該是灰白」的地方（不太鮮豔、不太暗不太亮），平均起來的紅藍差、綠色多寡。
        回傳 (冷暖調整, 色調調整)（跟片段的「冷暖」「色調」同單位，加上去就會變中性）；顏色本來就很鮮豔（灰白的地方太少）、
        或幾乎沒偏色 → None。夕陽、霓虹這種整張都是顏色的會被跳過。"""
        import cv2
        import numpy as np
        sm = cv2.resize(img[:, :, :3], (128, 128), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        lum = sm.mean(axis=2)
        mid = (lum > 0.2) & (lum < 0.95)
        if mid.mean() < 0.08 or lum.mean() < 0.3:            # 夜景、很暗的不動（燈光的顏色就是氣氛）
            return None
        avg = sm[mid].mean(axis=0)                          # 先用整張平均粗估偏色，拉回來再找「灰白」的地方
        nm = sm * (avg.mean() / np.maximum(avg, 0.02))       # （偏色很重時，白牆看起來是黃的，不拉回來會被當成鮮豔）
        mx, mn = nm.max(axis=2), nm.min(axis=2)
        sat = (mx - mn) / np.maximum(mx, 0.04)
        m = (lum > 0.3) & (lum < 0.95) & (sat < 0.2)
        m[:64] &= ~(sm[:64, :, 2] - sm[:64, :, 0] > 0.03)    # 上半部偏藍的是天空，不算
        if m.mean() < 0.2:                                   # 灰白的地方太少 = 本來就滿是顏色（花、霓虹），不動
            return None
        r, g, b = (float(sm[..., i][m].mean()) for i in range(3))
        ok = sm.max(axis=2) < 0.985                          # 最亮的地方（白色的東西）也要偏同一邊才算
        if ok.mean() < 0.3:
            return None
        wp = ok & (lum >= np.percentile(lum[ok], 97))
        r2, g2, b2 = (float(sm[..., i][wp].mean()) for i in range(3))
        w1, w2 = r - b, r2 - b2
        g1, g2_ = g - (r + b) / 2, g2 - (r2 + b2) / 2
        warm = min(w1, w2, key=abs) if w1 * w2 > 0 else 0.0  # >0 偏黃／橘，<0 偏藍（兩種看法取小的）
        green = min(g1, g2_, key=abs) if g1 * g2_ > 0 else 0.0   # >0 偏綠，<0 偏洋紅
        top = sm[:42]
        if warm > 0 and float((top[..., 0] - top[..., 2]).mean()) > 0.15 and float(top.mean()) > 0.4:
            warm = 0.0                                       # 上面是橘紅色的亮天空 = 夕陽、日出，暖色留著
        # 留一段「本來就這樣」的範圍：食物、木頭、皮膚本來就偏暖，所以暖的放寬；超過的部分才校正
        ex_w = warm - 0.12 if warm > 0.12 else (warm + 0.07 if warm < -0.07 else 0.0)
        ex_g = green - 0.035 if green > 0.035 else (green + 0.035 if green < -0.035 else 0.0)
        k = EditActions.WB_KEEP
        dt = max(-0.5, min(0.5, -ex_w / 0.24 * k))          # fx._lut：冷暖 1 → 紅 +0.12、藍 -0.12
        dn = max(-0.4, min(0.4, ex_g / 0.14 * k))           # 色調 1 → 綠 -0.10、紅藍 +0.04
        if abs(dt) < 0.06 and abs(dn) < 0.06:
            return None
        return round(dt, 3), round(dn, 3)

    def white_balance_toggle(self):
        """Alt+Shift+W：AI 白平衡——選取的照片／影片（沒選 = 全部）看「應該是白色、灰色」的地方偏什麼顏色：
        室內燈泡拍的偏黃、陰影下偏藍、日光燈偏綠 → 自動調「冷暖／色調」變自然（保留一點原本的氣氛）。
        夕陽、霓虹這種本來就滿是顏色的不動。記在片段上 _wb，再按一次拿掉。一次復原。"""
        from .engine import load_picture, frozen_frame
        sel = [c for c in self.selected_clips() if c.kind in ("photo", "video")]
        if not sel:
            sel = [c for c in self.p.clips if c.kind in ("photo", "video")]
        sel = [c for c in sel if c.path and os.path.exists(c.path) and getattr(c, "scene", "無") in ("", "無", None)
               and not (self.p.track(c.track) and getattr(self.p.track(c.track), "locked", False))]
        if not sel:
            self.say("沒有照片或影片可以調白平衡", "warn")
            return
        done = [c for c in sel if getattr(c, "_wb", None)]
        if done:
            self.checkpoint()
            for c in done:
                dt, dn = c._wb
                c.temperature = round(c.temperature - dt, 3)
                c.tint = round(c.tint - dn, 3)
                c._wb = None
            self.after_edit(audio=False)
            self.say(f"拿掉 {len(done)} 個片段的 AI 白平衡（Ctrl+Z 復原）", "ok")
            return
        cache = EditActions.__dict__.get("_WB_CACHE")
        if cache is None:
            cache = {}
            setattr(EditActions, "_WB_CACHE", cache)
        plans = {}
        for c in sel:
            key = (c.path, round(c.src_in, 1) if c.kind == "video" else 0)
            if key not in cache:
                try:
                    img = frozen_frame(c.path, round(c.src_in + min(1.0, c.dur * 0.3), 2), 200) if c.kind == "video" \
                        else load_picture(c.path, 200)
                    cache[key] = self.wb_cast(img)
                except Exception:
                    cache[key] = None
            if cache[key]:
                plans[c.id] = cache[key]
        if not plans:
            self.say("選取的畫面顏色都很自然，不用調白平衡", "ok")
            return
        self.checkpoint()
        nw = nc = ng = 0
        for c in sel:
            pl = plans.get(c.id)
            if not pl:
                continue
            dt, dn = pl
            c.temperature = round(max(-1.0, min(1.0, c.temperature + dt)), 3)
            c.tint = round(max(-1.0, min(1.0, c.tint + dn)), 3)
            c._wb = pl
            if abs(dt) >= abs(dn) * 0.6:
                if dt < 0:
                    nw += 1
                else:
                    nc += 1
            else:
                ng += 1
        self.after_edit(audio=False)
        parts = [s for s, k in (("偏黃 %d" % nw, nw), ("偏藍 %d" % nc, nc), ("偏綠／偏紫 %d" % ng, ng)) if k]
        self.say(f"AI 白平衡 {len(plans)} 個片段（{'、'.join(parts)}；再按 Alt+Shift+W 拿掉，Ctrl+Z 復原）", "ok")

    # ---------------------------------------------------------------- v4.3：AI 清晰（有點糊的加銳利，雜訊多的不加）
    SHARP_OK = 0.34         # blur_ratio 到這裡就算清楚，不用加
    SHARP_MAX = 0.55        # 銳利最多加到這裡（再多邊緣會出白邊）
    NOISE_MAX = 5.5         # 雜訊比這個多（夜景、暗處高感光）：加銳利只會讓顆粒更明顯，不加

    @staticmethod
    def noise_level(img):
        """估計畫面的雜訊大小（0~255 的標準差；乾淨的照片約 1~3，暗處高感光約 6 以上）。
        用 3×3 的「二次差分」只看最細的顆粒（Immerkær 方法），邊緣很強的地方不算，才不會把細節當雜訊。img 是 RGB。"""
        import cv2
        import numpy as np
        g = cv2.cvtColor(np.ascontiguousarray(img[:, :, :3]), cv2.COLOR_RGB2GRAY)
        h, w = g.shape
        s = 960 / max(h, w)
        if s < 1:
            g = cv2.resize(g, (max(3, int(w * s)), max(3, int(h * s))), interpolation=cv2.INTER_AREA)
        if min(g.shape) < 8:
            return 0.0
        g = g.astype(np.float32)
        k = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.float32)
        d = np.abs(cv2.filter2D(g, cv2.CV_32F, k))[1:-1, 1:-1]
        gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)[1:-1, 1:-1]
        gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)[1:-1, 1:-1]
        mag = np.abs(gx) + np.abs(gy)
        flat = mag < np.percentile(mag, 60)                  # 只看平坦的地方（天空、牆、皮膚）
        if flat.mean() < 0.05:
            return 0.0
        out = float(np.sqrt(np.pi / 2) * d[flat].mean() / 6.0)
        # 雜訊是整張都有；毛、草、布紋只有某些地方有 → 切成小塊，看比較乾淨的那幾塊（避免把細節當雜訊抹掉）
        bs = max(16, min(d.shape) // 12)
        cells = [float(d[y:y + bs, x:x + bs].mean()) for y in range(0, d.shape[0] - bs + 1, bs)
                 for x in range(0, d.shape[1] - bs + 1, bs)]
        lum = [float(g[y + 1:y + bs + 1, x + 1:x + bs + 1].mean()) for y in range(0, d.shape[0] - bs + 1, bs)
               for x in range(0, d.shape[1] - bs + 1, bs)]
        cells = [v for v, l in zip(cells, lum) if 12 < l < 243]     # 全黑、全白的地方雜訊被切掉了，不準
        if len(cells) >= 12:
            out = min(out, float(np.sqrt(np.pi / 2) * np.percentile(cells, 10) / 6.0) * 1.2)
        return out

    @classmethod
    def sharpen_plan(cls, ratio, noise):
        """依拍糊程度（blur_ratio）與雜訊決定要加多少銳利（0~SHARP_MAX）；不用加 → None。
        越糊加越多；但糊到看不出東西（< 0.06）救不回來，只加一點點；雜訊多的不加。"""
        if ratio is None or ratio < 0 or ratio >= cls.SHARP_OK or noise > cls.NOISE_MAX:
            return None
        k = min(1.0, (cls.SHARP_OK - ratio) / 0.2)
        if ratio < 0.06:
            k = 0.4
        amt = 0.18 + (cls.SHARP_MAX - 0.18) * k
        amt *= 1.0 - 0.5 * max(0.0, (noise - 3.0) / (cls.NOISE_MAX - 3.0))   # 有一點雜訊就少加一點
        return round(min(cls.SHARP_MAX, amt), 3)

    def ai_sharpen_toggle(self):
        """Alt+Shift+S：AI 清晰——選取的照片／影片（沒選 = 全部）看拍得清不清楚：有點糊（對焦不準、手機放大拍、舊照片翻拍）
        自動加「銳利」，越糊加越多；本來就清楚的、雜訊很多的（夜景、暗處）不動，自己調過銳利的也不動。
        記在片段上 _sharp，再按一次拿掉。一次復原。"""
        from .engine import load_picture, frozen_frame
        sel = [c for c in self.selected_clips() if c.kind in ("photo", "video")]
        if not sel:
            sel = [c for c in self.p.clips if c.kind in ("photo", "video")]
        sel = [c for c in sel if c.path and os.path.exists(c.path) and getattr(c, "scene", "無") in ("", "無", None)
               and not (self.p.track(c.track) and getattr(self.p.track(c.track), "locked", False))]
        if not sel:
            self.say("沒有照片或影片可以變清晰", "warn")
            return
        done = [c for c in sel if getattr(c, "_sharp", None) is not None]
        if done:
            self.checkpoint()
            for c in done:
                c.sharpen = c._sharp
                c._sharp = None
            self.after_edit(audio=False)
            self.say(f"拿掉 {len(done)} 個片段的 AI 清晰（Ctrl+Z 復原）", "ok")
            return
        cache = EditActions.__dict__.get("_SHARP_CACHE")
        if cache is None:
            cache = {}
            setattr(EditActions, "_SHARP_CACHE", cache)
        plans, noisy = {}, 0
        for c in sel:
            if c.sharpen > 0.01:
                continue
            key = (c.path, round(c.src_in, 1) if c.kind == "video" else 0)
            if key not in cache:
                try:
                    img = frozen_frame(c.path, round(c.src_in + min(1.0, c.dur * 0.4), 2), 960) if c.kind == "video" \
                        else load_picture(c.path, 960)
                    cache[key] = (blur_ratio(img[:, :, :3]), self.noise_level(img))
                except Exception:
                    cache[key] = (-1.0, 0.0)
            r, n = cache[key]
            amt = self.sharpen_plan(r, n)
            if amt:
                plans[c.id] = amt
            elif 0 <= r < self.SHARP_OK and n > self.NOISE_MAX:
                noisy += 1
        if not plans:
            msg = "選取的畫面都很清楚，不用加銳利"
            if noisy:
                msg += f"（{noisy} 個有點糊但雜訊多，加銳利會更粗，沒動）"
            self.say(msg, "ok")
            return
        self.checkpoint()
        for c in sel:
            if c.id in plans:
                c._sharp = c.sharpen
                c.sharpen = plans[c.id]
        self.after_edit(audio=False)
        extra = f"；{noisy} 個雜訊多的沒動" if noisy else ""
        self.say(f"AI 清晰：{len(plans)} 個有點糊的片段加了銳利{extra}（再按 Alt+Shift+S 拿掉，Ctrl+Z 復原）", "ok")

    # ---------------------------------------------------------------- v4.4：AI 去霧（霧濛濛、灰灰白白的照片拉回清楚）
    HAZE_DARK = 0.30        # 暗通道（每點 RGB 最小值再取附近最小）中位數超過這個才算有霧
    HAZE_BLACK = 0.16       # 最暗的 2% 還比這個亮 = 黑色被霧蓋成灰色
    HAZE_RANGE = 0.70       # 亮暗範圍（2%~98%）比這個窄才算灰濛濛
    HAZE_WARM = 0.04        # 霧的顏色紅比藍多這麼多以上 = 偏黃，不是霧（沙灘、黃土）

    @staticmethod
    def haze_info(img):
        """看一張畫面有沒有霧：回傳 (暗通道中位數, 最暗 2%, 最亮 98%, 平均飽和度, 平均亮度, 霧的顏色偏暖多少)，都是 0~1。
        霧的顏色 = 暗通道最亮 1% 的地方（遠方天空／霧最濃）的平均顏色，霧是灰白偏藍；偏黃的通常是沙灘、黃土、暖色牆。img 是 RGB。"""
        import cv2
        import numpy as np
        a = np.ascontiguousarray(img[:, :, :3])
        h, w = a.shape[:2]
        s = 240 / max(h, w)
        if s < 1:
            a = cv2.resize(a, (max(4, int(w * s)), max(4, int(h * s))), interpolation=cv2.INTER_AREA)
        if min(a.shape[:2]) < 8:
            return None
        f = a.astype(np.float32) / 255.0
        dark = cv2.erode(f.min(axis=2), np.ones((7, 7), np.uint8))
        lum = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
        lo, hi = np.percentile(lum, (2, 98))
        sat = cv2.cvtColor(a, cv2.COLOR_RGB2HSV)[:, :, 1].astype(np.float32).mean() / 255.0
        top = dark >= np.percentile(dark, 99)
        air = f[top].mean(axis=0) if top.any() else f.reshape(-1, 3).mean(axis=0)
        return (float(np.median(dark)), float(lo), float(hi), float(sat), float(lum.mean()), float(air[0] - air[2]))

    @classmethod
    def haze_plan(cls, info):
        """依 haze_info 決定去霧要調多少：回傳 (亮度, 對比, 飽和) 的調整量；沒霧回 None。
        把最暗 2% 拉回接近黑（0.05）、最亮的不超過原本太多，用 fx._lut 的公式反推「亮度＋對比」；
        越灰的加越多飽和。很暗的（夜景）、本來就有黑有白的、雪地（最暗也很亮但很白很平）都不動。"""
        import math
        if not info:
            return None
        dark, lo, hi, sat, mean, warm = info
        rng = hi - lo
        if dark < cls.HAZE_DARK or lo < cls.HAZE_BLACK or rng > cls.HAZE_RANGE or rng < 0.12:
            return None
        if mean > 0.74 or (hi > 0.97 and sat < 0.06):   # 刻意拍得很亮的（白牆婚紗）、雪地：不是霧
            return None
        if sat > 0.30 or warm > cls.HAZE_WARM:            # 顏色還很鮮豔、或「霧」偏黃（沙灘、黃土、暖色調）：不是霧
            return None
        tl, th = 0.06, min(0.97, hi + 0.05)
        k = min(1.5, (th - tl) / max(1e-3, rng))
        if k < 1.08:
            return None
        b = ((tl - 0.5) / k + 0.5 - lo) / 0.4
        c = 4 * math.atan(k) / math.pi - 1
        ds = 0.08 + 0.22 * max(0.0, min(1.0, (0.35 - sat) / 0.3))
        return round(max(-0.3, min(0.0, b)), 3), round(max(0.0, min(0.26, c)), 3), round(ds, 3)

    def dehaze_toggle(self):
        """Alt+Shift+H：AI 去霧——選取的照片／影片（沒選 = 全部）看有沒有霧（山上、海邊、隔著玻璃、逆光起霧、褪色舊照）：
        黑色被蓋成灰色、整張灰灰白白的，自動調「亮度／對比／飽和」拉回清楚。清楚的、夜景、雪地不動。
        記在片段上 _haze，再按一次拿掉。一次復原。"""
        from .engine import load_picture, frozen_frame
        sel = [c for c in self.selected_clips() if c.kind in ("photo", "video")]
        if not sel:
            sel = [c for c in self.p.clips if c.kind in ("photo", "video")]
        sel = [c for c in sel if c.path and os.path.exists(c.path) and getattr(c, "scene", "無") in ("", "無", None)
               and not (self.p.track(c.track) and getattr(self.p.track(c.track), "locked", False))]
        if not sel:
            self.say("沒有照片或影片可以去霧", "warn")
            return
        done = [c for c in sel if getattr(c, "_haze", None)]
        if done:
            self.checkpoint()
            for c in done:
                db, dc, ds = c._haze
                c.brightness = round(c.brightness - db, 3)
                c.contrast = round(c.contrast - dc, 3)
                c.saturation = round(c.saturation - ds, 3)
                c._haze = None
            self.after_edit(audio=False)
            self.say(f"拿掉 {len(done)} 個片段的 AI 去霧（Ctrl+Z 復原）", "ok")
            return
        cache = EditActions.__dict__.get("_HAZE_CACHE")
        if cache is None:
            cache = {}
            setattr(EditActions, "_HAZE_CACHE", cache)
        plans = {}
        for c in sel:
            key = (c.path, round(c.src_in, 1) if c.kind == "video" else 0)
            if key not in cache:
                try:
                    img = frozen_frame(c.path, round(c.src_in + min(1.0, c.dur * 0.4), 2), 240) if c.kind == "video" \
                        else load_picture(c.path, 240)
                    cache[key] = self.haze_plan(self.haze_info(img))
                except Exception:
                    cache[key] = None
            if cache[key]:
                plans[c.id] = cache[key]
        if not plans:
            self.say("選取的畫面都很清楚，沒有霧", "ok")
            return
        self.checkpoint()
        for c in sel:
            pl = plans.get(c.id)
            if not pl:
                continue
            db, dc, ds = pl
            nb = max(-1.0, min(1.0, c.brightness + db))
            nc = max(-1.0, min(1.0, c.contrast + dc))
            ns = max(-1.0, min(1.0, c.saturation + ds))
            c._haze = (round(nb - c.brightness, 3), round(nc - c.contrast, 3), round(ns - c.saturation, 3))
            c.brightness, c.contrast, c.saturation = round(nb, 3), round(nc, 3), round(ns, 3)
        self.after_edit(audio=False)
        self.say(f"AI 去霧：{len(plans)} 個霧濛濛的片段拉回清楚（再按 Alt+Shift+H 拿掉，Ctrl+Z 復原）", "ok")

    # ---------------------------------------------------------------- v4.6：AI 降噪（夜景、暗處的顆粒）
    DN_MIN = 3.0            # noise_level 到這裡才算有顆粒（乾淨的照片約 0.5~2）
    DN_FULL = 11.0          # 到這裡用最強

    @classmethod
    def denoise_plan(cls, noise):
        """依雜訊大小（noise_level，960px 看）決定畫面降噪強度 0.25~1；乾淨的回 None。"""
        if noise is None or noise < cls.DN_MIN:
            return None
        k = (noise - cls.DN_MIN) / (cls.DN_FULL - cls.DN_MIN)
        return round(max(0.25, min(1.0, 0.25 + 0.75 * k)), 2)

    def ai_denoise_toggle(self):
        """Alt+Shift+N：AI 降噪——選取的照片／影片（沒選 = 全部）看有沒有顆粒（夜景、室內暗處、演唱會、舊手機）：
        有顆粒的自動加「畫面降噪」，顆粒越多加越多（顏色斑點整個去掉、亮度顆粒抹平但邊緣不糊）；乾淨的不動，自己調過降噪的也不動。
        記在片段上 _pdn，再按一次拿掉。一次復原。"""
        from .engine import load_picture, frozen_frame
        sel = [c for c in self.selected_clips() if c.kind in ("photo", "video")]
        if not sel:
            sel = [c for c in self.p.clips if c.kind in ("photo", "video")]
        sel = [c for c in sel if c.path and os.path.exists(c.path) and getattr(c, "scene", "無") in ("", "無", None)
               and not (self.p.track(c.track) and getattr(self.p.track(c.track), "locked", False))]
        if not sel:
            self.say("沒有照片或影片可以降噪", "warn")
            return
        done = [c for c in sel if getattr(c, "_pdn", None) is not None]
        if done:
            self.checkpoint()
            for c in done:
                c.pdenoise = c._pdn
                c._pdn = None
            self.after_edit(audio=False)
            self.say(f"拿掉 {len(done)} 個片段的 AI 降噪（Ctrl+Z 復原）", "ok")
            return
        cache = EditActions.__dict__.get("_DN_CACHE")
        if cache is None:
            cache = {}
            setattr(EditActions, "_DN_CACHE", cache)
        plans = {}
        for c in sel:
            if getattr(c, "pdenoise", 0.0) > 0.01:
                continue
            key = (c.path, round(c.src_in, 1) if c.kind == "video" else 0)
            if key not in cache:
                try:
                    img = frozen_frame(c.path, round(c.src_in + min(1.0, c.dur * 0.4), 2), 960) if c.kind == "video" \
                        else load_picture(c.path, 960)
                    cache[key] = self.noise_level(img)
                except Exception:
                    cache[key] = None
            amt = self.denoise_plan(cache[key])
            if amt:
                plans[c.id] = amt
        if not plans:
            self.say("選取的畫面都很乾淨，沒有顆粒，不用降噪", "ok")
            return
        self.checkpoint()
        for c in sel:
            if c.id in plans:
                c._pdn = c.pdenoise
                c.pdenoise = plans[c.id]
        self.after_edit(audio=False)
        self.say(f"AI 降噪：{len(plans)} 個有顆粒的片段變乾淨（再按 Alt+Shift+N 拿掉，Ctrl+Z 復原）", "ok")

    # ---------------------------------------------------------------- v4.8：AI 鮮豔（灰灰淡淡的照片顏色變漂亮）
    VIV_MAX_SAT = 0.22      # 平均飽和度比這個低才算「灰灰淡淡」
    VIV_BW = 0.05           # 比這個低 = 黑白／老照片（故意的），不動

    @staticmethod
    def vivid_info(img):
        """看顏色鮮不鮮豔：回傳 (平均飽和度, 平均亮度, 皮膚色佔多少)，都是 0~1。img 是 RGB。"""
        import cv2
        import numpy as np
        a = np.ascontiguousarray(img[:, :, :3])
        h, w = a.shape[:2]
        s = 240 / max(h, w)
        if s < 1:
            a = cv2.resize(a, (max(4, int(w * s)), max(4, int(h * s))), interpolation=cv2.INTER_AREA)
        if min(a.shape[:2]) < 4:
            return None
        hsv = cv2.cvtColor(a, cv2.COLOR_RGB2HSV)
        hh, ss, vv = hsv[:, :, 0], hsv[:, :, 1].astype(np.float32) / 255.0, hsv[:, :, 2].astype(np.float32) / 255.0
        skin = ((hh <= 25) | (hh >= 172)) & (ss > 0.12) & (ss < 0.65) & (vv > 0.25)
        return float(ss.mean()), float(vv.mean()), float(skin.mean())

    @classmethod
    def vivid_plan(cls, info):
        """依 vivid_info 決定飽和度加多少（0.1~0.28）；不用加回 None。越淡加越多；皮膚多的（人像）少加，免得臉變紅；
        黑白、夜景（太暗加了只會更多雜色）、本來就鮮豔的不動。"""
        if not info:
            return None
        sat, lum, skin = info
        if sat < cls.VIV_BW or sat >= cls.VIV_MAX_SAT or lum < 0.12:
            return None
        amt = 0.12 + 0.16 * min(1.0, (cls.VIV_MAX_SAT - sat) / 0.15)
        amt *= 1.0 - 0.45 * min(1.0, skin / 0.3)
        return round(max(0.1, min(0.28, amt)), 3)

    def vivid_toggle(self):
        """Alt+Shift+V：AI 鮮豔——選取的照片／影片（沒選 = 全部）看顏色：陰天、逆光、舊手機拍得「灰灰淡淡」的，
        自動加飽和度讓顏色漂亮（越淡加越多；人像少加，臉不會紅）；黑白照、夜景、本來就鮮豔的不動，自己調過飽和度的也不動。
        記在片段上 _vivid，再按一次拿掉。一次復原。"""
        from .engine import load_picture, frozen_frame
        sel = [c for c in self.selected_clips() if c.kind in ("photo", "video")]
        if not sel:
            sel = [c for c in self.p.clips if c.kind in ("photo", "video")]
        sel = [c for c in sel if c.path and os.path.exists(c.path) and getattr(c, "scene", "無") in ("", "無", None)
               and not (self.p.track(c.track) and getattr(self.p.track(c.track), "locked", False))]
        if not sel:
            self.say("沒有照片或影片可以調鮮豔", "warn")
            return
        done = [c for c in sel if getattr(c, "_vivid", None) is not None]
        if done:
            self.checkpoint()
            for c in done:
                c.saturation = round(c.saturation - c._vivid, 3)
                c._vivid = None
            self.after_edit(audio=False)
            self.say(f"拿掉 {len(done)} 個片段的 AI 鮮豔（Ctrl+Z 復原）", "ok")
            return
        cache = EditActions.__dict__.get("_VIV_CACHE")
        if cache is None:
            cache = {}
            setattr(EditActions, "_VIV_CACHE", cache)
        plans = {}
        for c in sel:
            if abs(c.saturation) > 0.01 or getattr(c, "_haze", None) or c.filter not in ("", "無", None):
                continue                                      # 自己調過、去霧加過、套了濾鏡的不動
            key = (c.path, round(c.src_in, 1) if c.kind == "video" else 0)
            if key not in cache:
                try:
                    img = frozen_frame(c.path, round(c.src_in + min(1.0, c.dur * 0.4), 2), 240) if c.kind == "video" \
                        else load_picture(c.path, 240)
                    cache[key] = self.vivid_plan(self.vivid_info(img))
                except Exception:
                    cache[key] = None
            if cache[key]:
                plans[c.id] = cache[key]
        if not plans:
            self.say("選取的畫面顏色都很好（或是黑白、夜景、自己調過），不用加鮮豔", "ok")
            return
        self.checkpoint()
        for c in sel:
            if c.id in plans:
                ns = max(-1.0, min(1.0, c.saturation + plans[c.id]))
                c._vivid = round(ns - c.saturation, 3)
                c.saturation = round(ns, 3)
        self.after_edit(audio=False)
        self.say(f"AI 鮮豔：{len(plans)} 個灰灰淡淡的片段顏色變漂亮（再按 Alt+Shift+V 拿掉，Ctrl+Z 復原）", "ok")

    def select_topic(self, name):
        """工具 ▸ AI 找照片：把時間軸上某一類（人物、風景、美食…）的照片影片都選起來，接著可以刪、換濾鏡、搬位置。"""
        from . import smartfilter
        cs = [c for c in self.p.clips if c.kind in ("photo", "video") and c.path and os.path.exists(c.path)
              and getattr(c, "scene", "無") in ("", "無", None)]
        if not cs:
            self.say("時間軸上沒有照片或影片", "warn")
            return
        items = [(c.id, c.path, round(c.src_in + min(1.0, c.dur * 0.4), 2) if c.kind == "video" else None) for c in cs]

        def job(progress, cancelled, log):
            log("AI 看照片內容…")
            hit = []
            for i, (cid, path, t) in enumerate(items):
                if cancelled():
                    break
                try:
                    if smartfilter.topic(path, t) == name:
                        hit.append(cid)
                except Exception as ex:
                    log(f"看不懂 {os.path.basename(path)}：{ex}")
                progress((i + 1) / len(items))
            return hit

        def done_(hit):
            hit = [i for i in hit or [] if self.p.clip(i)]
            if not hit:
                self.say(f"時間軸上沒有找到「{name}」的照片", "ok")
                return
            self.select(hit)
            self.say(f"找到 {len(hit)} 個「{name}」，都選起來了", "ok")

        self.ensure_model("clip", lambda: self.jobs.run("AI 找照片", job, on_done=done_), "AI 找照片")

    # ---------------------------------------------------------------- v5.9：AI 智慧濾鏡（看懂照片內容挑濾鏡）
    def smart_filter_toggle(self):
        """Alt+Shift+C：AI 智慧濾鏡——AI 先看懂每張照片／影片是什麼（美食、夜景、人像、海邊、雪景、花、寵物、古蹟……），
        再套上適合的濾鏡（強度約一半，看起來自然）。看不出來、已經是黑白、自己套過濾鏡或 LUT 的不動。
        第一次用要下載 AI 模型（約 89MB）。記在片段上 _sfilter，再按一次拿掉。一次復原。"""
        from . import smartfilter
        sel = [c for c in self.selected_clips() if c.kind in ("photo", "video")]
        if not sel:
            sel = [c for c in self.p.clips if c.kind in ("photo", "video")]
        sel = [c for c in sel if c.path and os.path.exists(c.path) and getattr(c, "scene", "無") in ("", "無", None)
               and not (self.p.track(c.track) and getattr(self.p.track(c.track), "locked", False))]
        if not sel:
            self.say("沒有照片或影片可以套智慧濾鏡", "warn")
            return
        done = [c for c in sel if getattr(c, "_sfilter", None)]
        if done:
            self.checkpoint()
            for c in done:
                c.filter, c.filter_amount = c._sfilter
                c._sfilter = None
            self.after_edit(audio=False)
            self.say(f"拿掉 {len(done)} 個片段的 AI 智慧濾鏡（Ctrl+Z 復原）", "ok")
            return
        if not smartfilter.ready():
            self.say("找不到 AI 智慧濾鏡的類別資料（data/clip_cats.npz）", "error")
            return
        todo = [c for c in sel if c.filter in ("", "無", None) and not getattr(c, "lut", "")]
        if not todo:
            self.say("選取的片段都已經套了濾鏡或 LUT，不用再套", "ok")
            return
        items = [(c.id, c.path, round(c.src_in + min(1.0, c.dur * 0.4), 2) if c.kind == "video" else None) for c in todo]

        def job(progress, cancelled, log):
            log("AI 看照片內容…")
            out = {}
            for i, (cid, path, t) in enumerate(items):
                if cancelled():
                    break
                try:
                    out[cid] = smartfilter.pick(path, t)
                except Exception as ex:
                    log(f"看不懂 {os.path.basename(path)}：{ex}")
                progress((i + 1) / len(items))
            return out

        def done_(res):
            if not res:
                return
            plans = {cid: r for cid, r in res.items() if r and r[0]}
            if not plans:
                self.say("AI 看不太出這些照片是什麼（或已經是黑白），沒有套濾鏡", "ok")
                return
            self.checkpoint()
            cats = {}
            for c in self.p.clips:
                if c.id in plans and c.filter in ("", "無", None):
                    f, a, cat = plans[c.id]
                    c._sfilter = (c.filter or "無", c.filter_amount)
                    c.filter, c.filter_amount = f, a
                    cats[cat] = cats.get(cat, 0) + 1
            self.after_edit(audio=False)
            txt = "、".join(f"{k} {v}" for k, v in sorted(cats.items(), key=lambda x: -x[1])[:5])
            self.say(f"AI 智慧濾鏡：{sum(cats.values())} 個片段套上適合的濾鏡（{txt}；再按 Alt+Shift+C 拿掉，Ctrl+Z 復原）", "ok")

        self.ensure_model("clip", lambda: self.jobs.run("AI 智慧濾鏡", job, on_done=done_), "AI 智慧濾鏡")

    # ---------------------------------------------------------------- v4.10：一鍵 AI 修圖（白平衡＋去霧＋補光＋降噪＋清晰＋鮮豔）
    AUTOFIX_STEPS = (("_wb", "white_balance_toggle", "白平衡"), ("_haze", "dehaze_toggle", "去霧"),
                     ("_light", "backlight_fix_toggle", "補光"), ("_pdn", "ai_denoise_toggle", "降噪"),
                     ("_sharp", "ai_sharpen_toggle", "清晰"), ("_vivid", "vivid_toggle", "鮮豔"))

    def ai_autofix_toggle(self):
        """Alt+Shift+A：一鍵 AI 修圖——選取的照片／影片（沒選 = 全部）一次做完 AI 白平衡、去霧、補光、降噪、清晰、鮮豔，
        每一樣都只動需要的（各自的判斷跟單獨按快速鍵一樣；順序是先校正顏色、再亮度、再顆粒、最後銳利和鮮豔）。
        整個算一次復原；再按一次全部拿掉。"""
        sel = [c for c in self.selected_clips() if c.kind in ("photo", "video")]
        if not sel:
            sel = [c for c in self.p.clips if c.kind in ("photo", "video")]
        if not sel:
            self.say("沒有照片或影片可以修", "warn")
            return
        n0 = len(self.hist.undo_stack)
        sel_ids = list(getattr(self, "sel", []) or [])
        fixed = any(getattr(c, m, None) not in (None, ()) for c in sel for m, _, _ in self.AUTOFIX_STEPS)
        done = []
        for mark, fn, label in self.AUTOFIX_STEPS:
            has = any(getattr(c, mark, None) not in (None, ()) for c in sel)
            if fixed != has:                      # 拿掉時只按有做過的；修圖時跳過已經做過的（不然會變成拿掉）
                continue
            before = len(self.hist.undo_stack)
            try:
                getattr(self, fn)()
            except Exception:
                continue
            finally:
                if hasattr(self, "sel"):
                    self.sel = list(sel_ids)
            if len(self.hist.undo_stack) > before:
                done.append(label)
        if len(self.hist.undo_stack) > n0 + 1:    # 合成一次復原
            del self.hist.undo_stack[n0 + 1:]
        if fixed:
            self.say(f"拿掉一鍵 AI 修圖（{'、'.join(done) or '沒有'}；Ctrl+Z 復原）", "ok")
        elif done:
            n = sum(1 for c in sel if any(getattr(c, m, None) not in (None, ()) for m, _, _ in self.AUTOFIX_STEPS))
            self.say(f"一鍵 AI 修圖：{n} 個片段修好了（{'、'.join(done)}；再按 Alt+Shift+A 全部拿掉，Ctrl+Z 一次復原）", "ok")
        else:
            self.say("選取的照片和影片都很好，不用修", "ok")

    # ---------------------------------------------------------------- v5.9：AI 健檢（看整支影片，找問題，一次修好）
    def ai_checkup(self):
        """工具 ▸ AI 健檢：把整支影片看一遍（畫面、聲音、字幕、收尾），列出問題，同意就一次修好（一次復原）。
        拍糊、重複、救不回來的不會自動刪，只選起來給你看。"""
        from . import checkup
        if not self.p.clips:
            self.say("時間軸上還沒有東西可以檢查", "warn")
            return
        cs = self.p.clips
        skip = {"fixed": {c.id for c in cs if any(getattr(c, m, None) not in (None, ()) for m, _, _ in self.AUTOFIX_STEPS)},
                "level": {c.id for c in cs if getattr(c, "_level", None)}, "safe": {c.id for c in cs if getattr(c, "_safe", None)}}
        snap, token = self.p.copy(), self.p.to_json()

        def job(progress, cancelled, log):
            log("AI 正在把整支影片看一遍…")
            return checkup.scan(snap, skip, progress, cancelled, log)

        def done_(fs):
            if self.p.to_json() != token:
                self.say("檢查的時候影片有改過，請再按一次 AI 健檢", "warn")
                return
            if not fs:
                self.say("AI 健檢：整支影片看完了，沒有找到問題", "ok")
                return
            can = [f for f in fs if f.fix]
            if can and self.confirm(checkup.report(fs) + "\n\n要把可以修的一次修好嗎？（不滿意按 Ctrl+Z 就全部改回）"):
                names = self.apply_checkup(can)
                msg = f"AI 健檢：修好 {len(names)} 項"
            elif can:
                return
            else:
                self.confirm(checkup.report(fs))
                msg = "AI 健檢：沒有可以自動修的"
            rest = [i for f in fs if f.key in ("expo", "blur", "dup") for i in f.ids if self.p.clip(i)]
            if rest:
                rest = list(dict.fromkeys(rest))
                self.select(rest)
                msg += f"。另外 {len(rest)} 個拍糊、重複或救不回來的已經選起來，不要的話按 Shift+Delete"
            self.say(msg, "ok")

        self.jobs.run("AI 健檢", job, on_done=done_)

    def apply_checkup(self, fs) -> list:
        """照 AI 健檢的結果修（都用原本各自的功能），合成一次復原。回傳修好的項目。"""
        n0 = len(self.hist.undo_stack)
        keep = list(self.sel)
        self.checkpoint()
        done = []
        by = {f.key: f for f in fs}

        def run(key, fn, sel=True):
            f = by.get(key)
            if f is None:
                return
            ids = [i for i in f.ids if self.p.clip(i)]
            if sel and not ids:
                return
            before = self.p.to_json()
            self.sel = ids if sel else []
            try:
                fn(f)
            except Exception as ex:
                print("checkup fix", key, ex)
            if self.p.to_json() != before:
                done.append(f.title)

        def ratio(f):
            for i in f.ids:
                self.p.clip(i).fit = "模糊背景"
            self.after_edit()

        def duck(f):
            for t in f.data.get("tracks", []):
                if self.p.track(t):
                    self.p.track(t).duck = True
            self.after_edit()

        def fast(f):
            for i, d in f.data.get("durs", {}).items():
                if self.p.clip(i):
                    self.p.clip(i).dur = d
            self.after_edit()
        run("bars", lambda f: self.apply_bar_crop(f.data.get("crops", {})))
        run("tilt", lambda f: self.level_horizon_toggle())
        run("ratio", ratio)
        run("face", lambda f: self.face_crop_toggle())
        run("light", lambda f: self.ai_autofix_toggle())
        run("gap", lambda f: self.close_all_gaps(self.p.main_track().id), sel=False)
        run("loud", lambda f: self.loudness_match())
        run("duck", duck, sel=False)
        run("fast", fast)
        run("safe", lambda f: self.safe_zone_toggle())
        run("long", lambda f: self.music_remix_toggle(), sel=False)      # 長度都定了以後才配音樂、收尾
        run("end", lambda f: self.bookend_fade(), sel=False)
        self.sel = [i for i in keep if self.p.clip(i)]
        if len(self.hist.undo_stack) > n0 + 1:
            del self.hist.undo_stack[n0 + 1:]
        self.after_edit()
        return done

    # ---------------------------------------------------------------- v3.93：直式照片兩兩並排
    PAIR_TRACK = "直式並排"

    @staticmethod
    def pair_crop(aspect, target, face=None):
        """一張直式照片（寬/高 = aspect）要剛好填滿半個畫面（寬/高 = target）：回傳 (crop_l, crop_t, crop_r, crop_b, scale)。
        「完整顯示」時照片高度剛好是畫面高：比半個畫面窄 → 上下裁掉再放大；比較寬 → 左右裁掉。face = 人臉範圍，裁的時候不切到臉。"""
        fx_, fy_ = 0.5, 0.4
        if face:
            fx_, fy_ = (face[0] + face[2]) / 2, (face[1] + face[3]) / 2
        if aspect < target:
            k = aspect / target                                  # 留下的高度
            ct = max(0.0, min(1 - k, fy_ - k / 2))
            return 0.0, round(ct, 4), 0.0, round(1 - k - ct, 4), round(1 / k, 4)
        k = target / aspect                                      # 留下的寬度
        cl = max(0.0, min(1 - k, fx_ - k / 2))
        return round(cl, 4), 0.0, round(1 - k - cl, 4), 0.0, 1.0

    def portrait_pair_toggle(self):
        """Alt+Shift+P：橫式影片裡的直式照片兩張兩張並排（左右各半，不再切掉頭或兩邊模糊）。主軌上連在一起的直式照片
        兩兩一組：第一張放左邊、時間變成兩張加起來，第二張搬到上面的「直式並排」軌放右邊；人臉不會被裁掉。總長度不變。
        有關鍵影格、場景、裁切過的不動。再按一次改回。一次復原。"""
        from .engine import media_dims
        p = self.p
        W, H = p.size(720)
        mine = [c for c in p.clips if getattr(c, "_pair", None)]
        if mine:
            self.checkpoint()
            for c in sorted(mine, key=lambda c: 0 if c._pair.get("side") == "L" else 1):
                d = c._pair
                c.dur, c.fit, c.scale, c.x, c.y = d["dur"], d["fit"], d["scale"], d["x"], d["y"]
                c.crop_l, c.crop_t, c.crop_r, c.crop_b = d["crop"]
                if d.get("side") == "R":
                    c.track, c.start, c.trans, c.trans_dur = d["track"], d["start"], d["trans"], d["trans_dur"]
                    c.trans_at = d.get("trans_at", 0.0)
                    c.anim_out = d.get("anim_out", c.anim_out)
                c._pair = None
            for tr in list(p.tracks):
                if tr.name == self.PAIR_TRACK and not p.track_clips(tr.id):
                    p.tracks = [t for t in p.tracks if t.id != tr.id]
            self.after_edit(audio=False)
            self.say(f"{len(mine)} 張直式照片改回一張一張（Ctrl+Z 復原）", "ok")
            return
        if W / max(1, H) < 1.3:
            self.say("直式照片並排只用在橫式影片（16:9、4:3、21:9）", "warn")
            return
        mt = p.main_track()
        target = (W / 2) / H

        def ok(c):
            if c.kind != "photo" or c.scene not in ("", "無", None) or c.keyframes or not c.path or not os.path.exists(c.path):
                return None
            if c.crop_l or c.crop_t or c.crop_r or c.crop_b or (c.fit or "填滿") not in ("填滿", "完整顯示", "模糊背景"):
                return None
            try:
                vw, vh = media_dims(c)
            except Exception:
                return None
            a = vw / max(1, vh)
            return a if a <= 0.85 else None
        cs = sorted(p.track_clips(mt.id), key=lambda c: c.start) if mt else []
        pairs, k = [], 0
        while k < len(cs) - 1:
            A, B = cs[k], cs[k + 1]
            aA, aB = ok(A), ok(B)
            if aA and aB and abs(A.start + A.dur - B.start) < 0.02:
                pairs.append((A, aA, B, aB))
                k += 2
            else:
                k += 1
        if not pairs:
            self.say("主軌上沒有連在一起的兩張直式照片（要兩張直式照片排在一起才能並排）", "warn")
            return
        self.checkpoint()
        tr = next((t for t in p.tracks if t.name == self.PAIR_TRACK), None)
        if tr is None:
            tr = p.add_track("video")
            tr.name = self.PAIR_TRACK
        for A, aA, B, aB in pairs:
            dA, dB = A.dur, B.dur
            A._pair = dict(side="L", dur=A.dur, fit=A.fit, scale=A.scale, x=A.x, y=A.y, crop=(A.crop_l, A.crop_t, A.crop_r, A.crop_b))
            B._pair = dict(side="R", dur=B.dur, fit=B.fit, scale=B.scale, x=B.x, y=B.y, crop=(B.crop_l, B.crop_t, B.crop_r, B.crop_b),
                           track=B.track, start=B.start, trans=B.trans, trans_dur=B.trans_dur, trans_at=B.trans_at, anim_out=B.anim_out)
            for c, a, xx in ((A, aA, -0.25), (B, aB, 0.25)):
                cl, ct, cr, cb, sc = self.pair_crop(a, target, self._face_box(c.path))
                c.crop_l, c.crop_t, c.crop_r, c.crop_b = cl, ct, cr, cb
                c.fit, c.scale, c.x, c.y = "完整顯示", round(sc * 1.006, 4), xx, 0.0     # 多一點點，邊緣不會有 1 像素的暗線
            A.dur = round(dA + dB, 3)
            B.track, B.start, B.dur = tr.id, A.start, A.dur
            B.trans, B.trans_dur, B.trans_at = A.trans, A.trans_dur, 0.0
        lefts = {A.id for A, _, _, _ in pairs}
        for A, _, B, _ in pairs:                                 # 後面接一般片段而且有轉場：右邊那張留到轉場做完、淡出
            nx = next((c for c in cs if abs(c.start - (A.start + A.dur)) < 0.02), None)
            if nx is not None and nx.id not in lefts and nx.trans not in ("", "無", None):
                B.dur = round(B.dur + min(nx.trans_dur * (1 - nx.trans_at), nx.dur), 3)
                B.anim_out = "淡出"
        self.after_edit(audio=False)
        self.say(f"{len(pairs) * 2} 張直式照片兩兩並排（左右各半；總長度不變；再按一次 Alt+Shift+P 改回）", "ok")

    # ---------------------------------------------------------------- v3.46：長影片只留精華
    HL_KEEP = 6.0          # 留下幾秒（時間軸上的秒數）
    HL_MIN = 9.0           # 時間軸上超過幾秒才處理

    @staticmethod
    def _best_part(scored, cuts, a, b, need):
        """scored = [(來源秒, 分數)]：在 a~b 之間找平均分數最高、不跨換場景的 need 秒 → 開始秒數（找不到 None）。"""
        if b - a <= need + 0.05:
            return None
        pts = [(t, s) for t, s in scored if a - 1e-6 <= t < b]
        if not pts:
            return None
        best = None
        starts = sorted({max(a, min(b - need, t)) for t, _ in pts} | {a, b - need})
        for t0 in starts:
            t1 = t0 + need
            if any(t0 + 0.3 < c < t1 - 0.3 for c in cuts):
                continue
            vs = [s for t, s in pts if t0 - 1e-6 <= t < t1]
            if not vs:
                continue
            v = sum(vs) / len(vs) - 0.02 * abs((t0 - a) / max(1e-6, b - a - need) - 0.5)   # 一樣好就挑中間的
            if best is None or v > best[0] + 1e-9:
                best = (v, t0)
        return None if best is None else round(best[1], 3)

    def highlight_trim_toggle(self):
        """Ctrl+Shift+K：很長的影片（超過 9 秒）只留下最精彩、最清楚、不晃的 6 秒（後面的片段跟著往前接）。
        有選片段就只做選取的，沒選就做主軌全部影片；已經做過的再按一次改回原本長度。一次復原。"""
        p = self.p
        locked = {tr.id for tr in p.tracks if getattr(tr, "locked", False)}
        sel = [c for c in p.clips if c.id in self.sel] if self.sel else []
        pool = sel or [c for c in p.clips if c.track == p.main_track().id]
        cand = [c for c in pool if c.kind == "video" and c.track not in locked and not c.reverse
                and not c.speed_curve and c.scene in ("", "無")]
        done = [c for c in cand if getattr(c, "_hl", None)]
        if done:
            self.checkpoint()
            for c in sorted(done, key=lambda c: -c.start):
                old_in, old_dur = c._hl
                ids = {c.id}
                for x in p.clips:
                    if x.id != c.id and (x.linked == c.id or c.linked == x.id) and abs(x.start - c.start) < 1e-3 \
                            and abs(x.dur - c.dur) < 1e-3 and abs(x.src_in - c.src_in) < 1e-3:
                        x.src_in = old_in
                c.src_in = old_in
                self._set_dur_ripple(c, old_dur, ids)
                c._hl = None
            self.after_edit()
            self.say(f"{len(done)} 段影片改回原本長度", "ok")
            return
        todo = [c for c in cand if c.dur > self.HL_MIN + 1e-6]
        if not todo:
            self.say(f"沒有超過 {self.HL_MIN:.0f} 秒的影片（先選要只留精華的影片）", "warn")
            return
        items = [copy.deepcopy(c) for c in todo]

        def job(progress, cancelled, log):
            from mvmaker.autopick import analyze_video
            out = {}
            for i, c in enumerate(items):
                if cancelled():
                    break
                log(f"找最精彩的一段：{os.path.basename(c.path)}")
                scored, cuts, _dur = analyze_video(c.path, cancelled,
                                                   lambda f, i=i: progress((i + f) / len(items)))
                need = self.HL_KEEP * (c.speed or 1.0)
                out[c.id] = self._best_part(scored, cuts, c.src_in, c.src_in + c.src_span(), need)
                progress((i + 1) / len(items))
            return out

        def done_(res):
            n = self.apply_highlights(res)
            if not n:
                self.say("找不到可以縮短的影片", "warn")
                return
            self.say(f"{n} 段影片只留下最精彩的 {self.HL_KEEP:.0f} 秒（再按一次 Ctrl+Shift+K 改回原本長度）", "ok")

        self.jobs.run("長影片只留精華", job, on_done=done_)

    RAMP_SLOW = 0.35          # 精彩瞬間慢到幾倍
    RAMP_SRC = 1.1            # 慢動作那段在原始影片裡多長（秒）

    def slowmo_peak_toggle(self):
        """Ctrl+Shift+N：精彩瞬間自動慢動作（剪映「曲線變速」的自動版）。AI 看每段影片最精彩的那一刻
        （清楚、有動作、有人臉、熱鬧），在那一刻前後慢慢減速到 0.35 倍、再加速回原本速度；影片內容不少，只是變長一點，
        後面的片段跟著往後移。有選片段就做選取的，沒選就做主軌全部影片；再按一次改回原本。一次復原。"""
        p = self.p
        locked = {tr.id for tr in p.tracks if getattr(tr, "locked", False)}
        sel = [c for c in p.clips if c.id in self.sel] if self.sel else []
        pool = sel or [c for c in p.clips if c.track == p.main_track().id]
        sep = {x.linked for x in p.clips if x.linked} | {c.id for c in p.clips if c.linked and c.kind == "video"}
        cand = [c for c in pool if c.kind == "video" and c.track not in locked and not c.reverse and c.scene in ("", "無")]
        done = [c for c in cand if getattr(c, "_ramp", None)]
        if done:
            self.checkpoint()
            for c in sorted(done, key=lambda c: -c.start):
                curve, name, dur = c._ramp
                c.speed_curve, c.curve_name = curve, name
                self._set_dur_ripple(c, dur, {c.id})
                c._ramp = None
            self.after_edit()
            self.say(f"{len(done)} 段影片改回原本速度", "ok")
            return
        todo = [c for c in cand if not c.speed_curve and c.id not in sep and c.src_span() >= 2.5]
        if not todo:
            self.say("沒有可以加慢動作的影片（要 2.5 秒以上、還沒有變速曲線、聲音沒有分離出去）", "warn")
            return
        items = [copy.deepcopy(c) for c in todo]

        def job(progress, cancelled, log):
            from mvmaker.autopick import analyze_video
            out = {}
            for i, c in enumerate(items):
                if cancelled():
                    break
                log(f"找最精彩的一刻：{os.path.basename(c.path)}")
                scored, _cuts, _dur = analyze_video(c.path, cancelled, lambda f, i=i: progress((i + f) / len(items)))
                out[c.id] = peak_time(scored, c.src_in, c.src_in + c.src_span())
                progress((i + 1) / len(items))
            return out

        def done_(res):
            n = self.apply_slowmo(res)
            if not n:
                self.say("找不到可以加慢動作的影片", "warn")
                return
            self.say(f"{n} 段影片的精彩瞬間加了慢動作（再按一次 Ctrl+Shift+N 改回原本速度）", "ok")

        self.jobs.run("精彩瞬間慢動作", job, on_done=done_)

    DULL_FAST = 3.0           # 無聊段加速幾倍

    def dull_speed_toggle(self):
        """Ctrl+Shift+I：影片裡無聊的地方自動快轉（剪映「智慧變速」的省時間版）。AI 找每段影片最長一段
        畫面幾乎沒動、沒聲音、沒人臉的地方（2.5 秒以上），那段變 3 倍速、前後慢慢加減速，其他部分原速；
        影片變短，後面片段跟著往前接。有選片段就做選取的，沒選就做主軌全部影片；再按一次改回原本。一次復原。"""
        p = self.p
        locked = {tr.id for tr in p.tracks if getattr(tr, "locked", False)}
        sel = [c for c in p.clips if c.id in self.sel] if self.sel else []
        pool = sel or [c for c in p.clips if c.track == p.main_track().id]
        sep = {x.linked for x in p.clips if x.linked} | {c.id for c in p.clips if c.linked and c.kind == "video"}
        cand = [c for c in pool if c.kind == "video" and c.track not in locked and not c.reverse and c.scene in ("", "無")]
        done = [c for c in cand if getattr(c, "_dull", None)]
        if done:
            self.checkpoint()
            for c in sorted(done, key=lambda c: -c.start):
                curve, name, dur = c._dull
                c.speed_curve, c.curve_name = curve, name
                self._set_dur_ripple(c, dur, {c.id})
                c._dull = None
            self.after_edit()
            self.say(f"{len(done)} 段影片改回原本速度", "ok")
            return
        todo = [c for c in cand if not c.speed_curve and c.id not in sep and c.src_span() >= 5.0]
        if not todo:
            self.say("沒有可以快轉的影片（要 5 秒以上、還沒有變速曲線、聲音沒有分離出去）", "warn")
            return
        items = [copy.deepcopy(c) for c in todo]

        def job(progress, cancelled, log):
            from mvmaker.autopick import analyze_detail
            out = {}
            for i, c in enumerate(items):
                if cancelled():
                    break
                log(f"找沒在動的地方：{os.path.basename(c.path)}")
                d = analyze_detail(c.path, cancelled, lambda f, i=i: progress((i + f) / len(items)))
                out[c.id] = dull_span(d["samples"], c.src_in, c.src_in + c.src_span())
                progress((i + 1) / len(items))
            return out

        def done_(res):
            n, saved = self.apply_dull_speed(res)
            if not n:
                self.say("影片裡沒有找到很無聊（不動又安靜）的段落，不用快轉", "warn")
                return
            self.say(f"{n} 段影片的無聊段落改成 {self.DULL_FAST:.0f} 倍速，少了 {saved:.1f} 秒（再按一次 Ctrl+Shift+I 改回）", "ok")

        self.jobs.run("無聊段落快轉", job, on_done=done_)

    def apply_dull_speed(self, res: dict):
        """res = {片段 id: (來源開始, 來源結束) 或 None}：那段加速，記住原本的。回傳 (幾段, 少了幾秒)。"""
        from .speed import curve_avg
        self.checkpoint()
        n, saved = 0, 0.0
        for cid, ab in sorted(res.items(), key=lambda kv: -(self.p.clip(kv[0]).start if self.p.clip(kv[0]) else 0)):
            c = self.p.clip(cid)
            if c is None or not ab or c.speed_curve:
                continue
            span = c.src_span()
            pts = span_points(span, ab[0] - c.src_in, ab[1] - c.src_in, self.DULL_FAST)
            if not pts:
                continue
            old = ([], c.curve_name, c.dur)
            c.speed_curve = pts
            c.curve_name = "無聊段快轉"
            nd = span / max(0.01, (c.speed or 1.0) * curve_avg(pts))
            if self._set_dur_ripple(c, nd, {c.id}):
                c._dull = old
                n += 1
                saved += old[2] - c.dur
            else:
                c.speed_curve, c.curve_name = [], old[1]
        self.after_edit()
        return n, saved

    def apply_slowmo(self, res: dict) -> int:
        """res = {片段 id: 最精彩那一刻的來源秒數}：套上減速再加速的曲線，來源內容不變、長度變長，記住原本的。"""
        from .speed import curve_avg
        self.checkpoint()
        n = 0
        for cid, tp in sorted(res.items(), key=lambda kv: -(self.p.clip(kv[0]).start if self.p.clip(kv[0]) else 0)):
            c = self.p.clip(cid)
            if c is None or tp is None or c.speed_curve:
                continue
            span = c.src_span()
            pts = ramp_points(span, (tp - c.src_in), self.RAMP_SRC, self.RAMP_SLOW)
            if not pts:
                continue
            old = ([], c.curve_name, c.dur)
            c.speed_curve = pts
            c.curve_name = "精彩慢動作"
            nd = span / max(0.01, (c.speed or 1.0) * curve_avg(pts))
            if self._set_dur_ripple(c, nd, {c.id}):
                c._ramp = old
                n += 1
            else:
                c.speed_curve, c.curve_name = [], old[1]
        self.after_edit()
        return n

    def apply_highlights(self, res: dict) -> int:
        """res = {片段 id: 新的來源開始秒數}：改成只留 HL_KEEP 秒，記住原本的（再按改回）。"""
        self.checkpoint()
        n = 0
        for cid, t0 in sorted(res.items(), key=lambda kv: -(self.p.clip(kv[0]).start if self.p.clip(kv[0]) else 0)):
            c = self.p.clip(cid)
            if c is None or t0 is None or c.dur <= self.HL_MIN:
                continue
            old = (c.src_in, c.dur)
            for x in self.p.clips:
                if x.id != c.id and (x.linked == c.id or c.linked == x.id) and abs(x.start - c.start) < 1e-3 \
                        and abs(x.dur - c.dur) < 1e-3 and abs(x.src_in - c.src_in) < 1e-3:
                    x.src_in = t0
            c.src_in = t0
            if self._set_dur_ripple(c, self.HL_KEEP, {c.id}):
                c._hl = old
                n += 1
        self.after_edit()
        return n

    @staticmethod
    def _date_place_label(path, with_year=True):
        """照片的「日期 · 地點」：EXIF 拍攝時間（沒有就不寫日期，檔案時間不準）＋ GPS 最近的城市。都沒有 → 空字串。"""
        from .tpl2 import exif_time
        parts = []
        try:
            d = exif_time(path)
        except Exception:
            d = None
        if d is not None:
            parts.append(f"{d.year} 年 {d.month} 月 {d.day} 日" if with_year else f"{d.month} 月 {d.day} 日")
        try:
            from .places import place_of
            city = place_of(path)
        except Exception:
            city = None
        if city:
            parts.append(city)
        return "  ·  ".join(parts)

    def date_place_toggle(self):
        """Ctrl+Alt+Z：照片上方自動加「拍攝日期 · 城市」小字（讀照片 EXIF 時間與 GPS，不連網）。
        同一天同一個地方連續好幾張只在第一張出現一次（最多 3.5 秒）；放在獨立的「日期地點」文字軌，再按一次拿掉。
        有選片段就只做選取的（只選一個 = 同一軌全部），沒選 = 主軌全部。一次復原。"""
        from .model import Clip
        p = self.p
        mine = [c for c in p.clips if getattr(c, "auto", "") == "日期地點"]
        if mine:
            self.checkpoint()
            ids = {c.id for c in mine}
            tids = {c.track for c in mine}
            p.clips = [c for c in p.clips if c.id not in ids]
            for tid in tids:
                tr = p.track(tid)
                if tr is not None and tr.name == "日期地點" and not p.track_clips(tid):
                    p.tracks = [t for t in p.tracks if t.id != tid]
            self.after_edit()
            self.say(f"拿掉 {len(mine)} 個日期地點小字（再按 Ctrl+Alt+Z 重新加）", "ok")
            return
        sel = sorted([c for c in self.selected_clips() if c.kind in ("photo", "video")], key=lambda c: c.start)
        if len(sel) == 1:
            sel = [c for c in p.track_clips(sel[0].track) if c.kind in ("photo", "video")]
        if not sel:
            sel = [c for c in p.track_clips(p.main_track().id) if c.kind in ("photo", "video")]
        sel = [c for c in sel if c.path and os.path.exists(c.path) and c.scene in ("", "無")]
        from .tpl2 import exif_time
        years = set()
        for c in sel:
            try:
                d = exif_time(c.path)
            except Exception:
                d = None
            if d is not None:
                years.add(d.year)
        labs = [(c, self._date_place_label(c.path, with_year=len(years) != 1)) for c in sel]
        runs = []                                   # [(開始, 結束, 字)]
        for c, lab in labs:
            if not lab:
                continue
            if runs and runs[-1][2] == lab and c.start - runs[-1][1] < 0.05:
                runs[-1][1] = c.end
            else:
                runs.append([c.start, c.end, lab])
        if not runs:
            self.say("照片裡沒有拍攝日期或 GPS（手機原始照片才有；從 LINE、臉書存下來的通常被拿掉了）", "warn")
            return
        self.checkpoint()
        tr = p.add_track("text")
        tr.name = "日期地點"
        tall = p.ratio in ("9:16", "3:4")
        for a, b, lab in runs:
            c = Clip("text", tr.id, round(a + 0.15, 3), round(max(1.0, min(3.5, b - a - 0.2)), 3), text=lab, name="日期地點")
            c.font_size = 58
            c.color = "#FFFFFF"
            c.stroke_color = "#000000"
            c.stroke_w = 0.08
            c.shadow = True
            c.y = -0.34 if tall else -0.4
            c.text_in = "淡入"
            c.text_out = "淡出"
            c.auto = "日期地點"
            p.clips.append(c)
        self.after_edit()
        self.say(f"加了 {len(runs)} 個「日期 · 地點」小字（在「日期地點」軌，點一下可以改字；再按 Ctrl+Alt+Z 拿掉）", "ok")

    def travel_titles_toggle(self):
        """Ctrl+Shift+O：旅行影片一鍵片頭、每天章節、片尾。讀主軌照片／影片的 EXIF 拍攝時間和 GPS 城市（不連網）：
        片頭「東京 · 京都之旅／2026.12.08 – 12.18」、換一天的第一張加「第 2 天 · 京都／12 月 10 日」、最後「下一站，再出發」（謝謝觀看字卡）。
        都是透明字卡疊在畫面上（不會擠開影片），放在「旅行字卡」軌，點一下可以改字；再按一次拿掉。一次復原。"""
        from .model import Clip
        p = self.p
        mine = [c for c in p.clips if getattr(c, "auto", "") == "旅行字卡"]
        if mine:
            self.checkpoint()
            ids = {c.id for c in mine}
            tids = {c.track for c in mine}
            p.clips = [c for c in p.clips if c.id not in ids]
            for tid in tids:
                tr = p.track(tid)
                if tr is not None and tr.name == "旅行字卡" and not p.track_clips(tid):
                    p.tracks = [t for t in p.tracks if t.id != tid]
            self.after_edit(audio=False)
            self.say(f"拿掉 {len(mine)} 張旅行字卡（再按 Ctrl+Shift+O 重新加）", "ok")
            return
        cs = [c for c in p.track_clips(p.main_track().id) if c.kind in ("photo", "video") and c.path and os.path.exists(c.path)]
        if not cs:
            self.say("主軌上沒有照片／影片，沒辦法做旅行片頭", "warn")
            return
        plan = travel_plan([(c.start, c.end, c.path) for c in cs], p.duration())
        self.checkpoint()
        tr = p.add_track("text")
        tr.name = "旅行字卡"
        for (t, d, card, text) in plan:
            c = Clip("card", tr.id, round(t, 3), round(d, 3), card=card, text=text, name=card)
            c.auto = "旅行字卡"
            p.clips.append(c)
        self.after_edit(audio=False)
        nd = sum(1 for x in plan if x[2] == "地圖釘地點")
        self.say("加了旅行片頭、片尾" + (f"和 {nd} 個每天的章節" if nd else "") +
                 "（在「旅行字卡」軌，點一下可以改字；再按 Ctrl+Shift+O 拿掉）", "ok")

    def default_transition(self):
        """Ctrl+T（和 Filmora 一樣）：選取的片段加「淡入淡出」轉場；沒選就加在播放位置最近的主軌剪接點。
        已經有轉場的不動；連按一次就好，一次復原。"""
        cs = [c for c in self.selected_clips() if c.is_visual() and c.start > 0.01]
        if not cs:
            main = self.p.main_track().id
            cand = [c for c in self.p.track_clips(main) if c.start > 0.01 and c.is_visual()]
            if cand:
                c = min(cand, key=lambda c: abs(c.start - self.playhead))
                if abs(c.start - self.playhead) <= 2.0:
                    cs = [c]
        cs = [c for c in cs if c.trans in ("", "無")]
        if not cs:
            self.say("播放位置附近沒有可以加轉場的剪接點（或已經有轉場）", "warn")
            return
        self.checkpoint()
        for c in cs:
            self.new_trans(c, "淡入淡出", round(max(0.2, min(0.8, c.dur * 0.4, c.trans_dur or 0.6)), 2))
        self.after_edit(audio=False)
        self.say(f"加上轉場「淡入淡出」（{len(cs)} 個剪接點）", "ok")

    def transition_to_all(self):
        """Ctrl+Alt+T（Filmora 的「套用到全部」）：把選取片段裡第一個有轉場的那一種，套到其他選取的片段；
        只選一個有轉場的片段 → 套到同一軌的全部片段。一次復原。"""
        sel = sorted([c for c in self.selected_clips() if c.is_visual()], key=lambda c: c.start)
        src = next((c for c in sel if c.trans not in ("", "無")), None)
        if src is None:
            self.say("先選一個已經有轉場的片段（可以先按 Ctrl+T 或在左邊「轉場」套一個）", "warn")
            return
        targets = [c for c in sel if c is not src]
        if not targets:
            targets = [c for c in self.p.track_clips(src.track) if c is not src and c.is_visual()]
        targets = [c for c in targets if c.start > 0.01 and (c.trans != src.trans or abs(c.trans_dur - src.trans_dur) > 1e-3)]
        if not targets:
            self.say("其他片段已經是同一種轉場了", "warn")
            return
        self.checkpoint()
        for c in targets:
            c.trans, c.trans_at = src.trans, src.trans_at
            self.new_trans(c, src.trans, round(max(0.1, min(src.trans_dur, c.dur * 0.5)), 2))
        self.after_edit(audio=False)
        self.say(f"轉場「{src.trans}」套到 {len(targets)} 個片段（Ctrl+Z 復原）", "ok")

    _MIX_TRANS = ["淡入淡出", "亮度溶解", "光暈過渡", "模糊過渡", "疊影溶解", "左滑入", "放大進入", "漏光過渡",
                  "圓形展開", "右擦除", "模糊推移", "推擠縮放"]

    def transition_mix(self):
        """Ctrl+Alt+Y：選取的片段（只選一個 = 同一軌全部）每個接點換不同的柔和轉場（輪流、不重複相鄰）；
        每按一次換一組。第一個在 0 秒的片段不加。一次復原。"""
        sel = sorted([c for c in self.selected_clips() if c.is_visual()], key=lambda c: c.start)
        if len(sel) == 1:
            sel = [c for c in self.p.track_clips(sel[0].track) if c.is_visual()]
        sel = [c for c in sel if not (self.p.track(c.track) and getattr(self.p.track(c.track), "locked", False))]
        targets = [c for c in sel if c.start > 0.01]
        if not targets:
            self.say("先選要加轉場的片段（只選一個 = 同一軌全部；第一個 0 秒的片段不用轉場）", "warn")
            return
        self._mix_k = (getattr(self, "_mix_k", -1) + 1) % len(self._MIX_TRANS)
        self.checkpoint()
        names = []
        for j, c in enumerate(targets):
            name = self._MIX_TRANS[(self._mix_k + j * 5) % len(self._MIX_TRANS)]
            self.new_trans(c, name, round(max(0.1, min(0.6, c.dur * 0.4)), 2))
            names.append(name)
        self.after_edit(audio=False)
        kinds = len(set(names))
        self.say(f"{len(targets)} 個片段加了 {kinds} 種不同的轉場（再按 Ctrl+Alt+Y 換一組，Ctrl+Z 復原）", "ok")

    @staticmethod
    def light_info(img, face=None):
        """看一張畫面的光線：回傳 (平均亮度, 太暗的比例, 過曝的比例, 主角亮度, 背景亮度)，都是 0~1。
        主角 = 人臉範圍（face 0~1 的 (左, 上, 右, 下)），沒有人臉就用畫面中間偏下；背景 = 上面 1/4。"""
        import cv2
        import numpy as np
        sm = cv2.resize(img[:, :, :3], (96, 96), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        lum = sm.mean(axis=2)
        mean = float(lum.mean())
        dark = float((lum < 0.16).mean())
        hot = float((lum > 0.94).mean())
        if face:
            x0, y0, x1, y1 = [int(max(0, min(96, v * 96))) for v in face]
            if x1 - x0 < 3 or y1 - y0 < 3:
                face = None
        if face:
            subj = float(lum[y0:y1, x0:x1].mean())
        else:
            subj = float(lum[38:84, 24:72].mean())
        back = float(lum[:24].mean())
        return mean, dark, hot, subj, back

    @staticmethod
    def light_plan(info, has_face=False):
        """依 light_info 決定要怎麼補光：回傳 (暗部, 亮部, 亮度) 的調整量；不用調回 None。
        逆光（主角比天空暗很多）→ 暗部大提亮＋壓亮部；整張太暗 → 暗部＋亮度；天空過曝 → 壓亮部。"""
        mean, dark, hot, subj, back = info
        dsh = dhi = dbr = 0.0
        ratio = subj / max(0.02, back)
        if back > 0.5 and subj < 0.42 and ratio < (0.72 if has_face else 0.6):
            k = min(1.0, (0.72 - ratio) / 0.4 + 0.3)
            dsh = 0.4 + 0.4 * k
            dhi = -(0.15 + 0.15 * k)
        elif mean < 0.3 or dark > 0.35:
            dsh = min(0.5, 0.2 + (0.3 - mean) * 1.2 + max(0.0, dark - 0.35))
            dbr = min(0.1, max(0.03, (0.36 - mean) * 0.3))
        if hot > 0.08 and dhi == 0:
            dhi = -min(0.35, 0.12 + hot)
        if abs(dsh) < 0.05 and abs(dhi) < 0.05 and abs(dbr) < 0.02:
            return None
        return round(dsh, 3), round(dhi, 3), round(dbr, 3)

    @staticmethod
    def light_keep(img, info, face=None) -> bool:
        """光線雖然暗，但不該動：夜景燈光、夕陽剪影、黑底的主角（蛋糕、摩天輪）、曝光正常的人臉（膚色深不等於臉太暗）。"""
        import cv2
        import numpy as np
        mean, dark, hot, subj, back = info
        sm = cv2.resize(img[:, :, :3], (96, 96), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        lum = sm.mean(axis=2)
        if face:
            x0, y0, x1, y1 = [int(max(0, min(96, v * 96))) for v in face]
            y0 += int((y1 - y0) * 0.25)                     # 上面是頭髮，不看
            f = lum[y0:y1, x0:x1]
            if f.size >= 9:                                 # 看臉上最亮的地方（額頭、鼻子、臉頰的反光）：有打到光就是曝光正常
                return float(np.percentile(f, 92)) >= 0.42
        p99 = float(np.percentile(lum, 99))
        p90 = float(np.percentile(lum, 90))
        if p99 >= 0.62 and (mean < 0.36 or dark > 0.3) and not (back > 0.5 and subj < 0.2):
            return True                                     # 有亮的地方、其他很暗：夜景、黑底、剪影，暗是故意的
        top = sm[:40].reshape(-1, 3).mean(axis=0)
        if top[0] - top[2] > 0.12 and back > 0.3:           # 天空偏橘：夕陽剪影
            return True
        if back > 0.5 and hot <= 0.08 and (subj >= 0.22 or p90 < 0.62):
            return True                                     # 沒有人臉：主角本來就是深色的東西（黑狗、葉子），不是逆光
        return False

    @classmethod
    def light_need(cls, img, face=None, path=""):
        """這張畫面要不要補光：回傳 light_plan 的結果，不用補回 None。"""
        info = cls.light_info(img, face)
        pl = cls.light_plan(info, bool(face))
        if not pl:
            return None
        if pl[0] > 0 and path:                              # 有下載過「看懂照片」的模型：夜景、星空、夕陽一定不動
            try:
                from . import smartfilter
                if smartfilter.has_model() and smartfilter.classify(path)[0] in ("夜景", "星空", "夕陽", "黑白"):
                    return None
            except Exception:
                pass
        if pl[0] > 0 and cls.light_keep(img, info, face):
            return None
        if pl[0] <= 0 and info[2] < 0.25:                   # 只有一點點白（白牆、白衣服、天空一角）：不用壓
            return None
        return pl

    def backlight_fix_toggle(self):
        """Ctrl+Shift+A：AI 補光——選取的照片／影片（沒選 = 全部）看光線：逆光人臉變暗、整張太暗、天空過曝，
        自動調「暗部／亮部／亮度」。記在片段上 _light，再按一次拿掉。一次復原。"""
        from .engine import load_picture, frozen_frame
        sel = [c for c in self.selected_clips() if c.kind in ("photo", "video")]
        if not sel:
            sel = [c for c in self.p.clips if c.kind in ("photo", "video")]
        sel = [c for c in sel if c.path and os.path.exists(c.path) and getattr(c, "scene", "無") in ("", "無", None)
               and not (self.p.track(c.track) and getattr(self.p.track(c.track), "locked", False))]
        if not sel:
            self.say("沒有照片或影片可以補光", "warn")
            return
        done = [c for c in sel if getattr(c, "_light", None)]
        if done:                                            # 有補過光的 → 這次是拿掉
            self.checkpoint()
            for c in done:
                dsh, dhi, dbr = c._light
                c.shadows = round(c.shadows - dsh, 3)
                c.highlights = round(c.highlights - dhi, 3)
                c.brightness = round(c.brightness - dbr, 3)
                c._light = None
            self.after_edit(audio=False)
            self.say(f"拿掉 {len(done)} 個片段的 AI 補光（Ctrl+Z 復原）", "ok")
            return
        cache = EditActions.__dict__.get("_LIGHT_CACHE")
        if cache is None:
            cache = {}
            setattr(EditActions, "_LIGHT_CACHE", cache)
        plans = {}
        nb = nd = nh = 0
        for c in sel:
            if getattr(c, "_light", None):
                continue
            key = (c.path, round(c.src_in, 1) if c.kind == "video" else 0)
            if key not in cache:
                try:
                    if c.kind == "video":
                        img = frozen_frame(c.path, round(c.src_in + min(1.0, c.dur * 0.3), 2), 200)
                        face = None
                    else:
                        img = load_picture(c.path, 200)
                        face = self._face_box(c.path)
                    cache[key] = self.light_need(img, face, c.path if c.kind == "photo" else "")
                except Exception:
                    cache[key] = None
            pl = cache[key]
            if pl:
                plans[c.id] = pl
        if not plans:
            self.say("選取的畫面光線都正常，不用補光", "ok")
            return
        self.checkpoint()
        for c in sel:
            pl = plans.get(c.id)
            if not pl:
                continue
            dsh, dhi, dbr = pl
            c.shadows = round(max(-1.0, min(1.0, c.shadows + dsh)), 3)
            c.highlights = round(max(-1.0, min(1.0, c.highlights + dhi)), 3)
            c.brightness = round(max(-1.0, min(1.0, c.brightness + dbr)), 3)
            c._light = pl
            if dsh >= 0.4 and dhi < 0:
                nb += 1
            elif dsh > 0:
                nd += 1
            else:
                nh += 1
        self.after_edit(audio=False)
        parts = [s for s, k in (("逆光 %d" % nb, nb), ("太暗 %d" % nd, nd), ("過曝 %d" % nh, nh)) if k]
        self.say(f"AI 補光 {len(plans)} 個片段（{'、'.join(parts)}；再按 Ctrl+Shift+A 拿掉，Ctrl+Z 復原）", "ok")

    def smart_transitions(self):
        """Ctrl+Shift+J：AI 依前後兩段畫面挑轉場（不是亂配）：換一天 → 黑場過渡（像換章節）、
        幾乎一樣的兩張 → 疊影溶解、亮暗差很多 → 閃白、接到影片 → 縮放模糊、其他 → 推移／亮度溶解／光暈輪流。
        有選片段就做選取的（只選一個 = 同一軌全部），沒選 = 主軌。一次復原；Ctrl+Alt+X 可以全部拿掉。"""
        sel = sorted([c for c in self.selected_clips() if c.is_visual()], key=lambda c: c.start)
        if len(sel) == 1:
            sel = [c for c in self.p.track_clips(sel[0].track) if c.is_visual()]
        if not sel:
            sel = [c for c in self.p.track_clips(self.p.main_track().id) if c.is_visual()]
        sel = [c for c in sel if not (self.p.track(c.track) and getattr(self.p.track(c.track), "locked", False))]
        by_track = {}
        for c in sel:
            by_track.setdefault(c.track, []).append(c)
        pairs = []
        for tid, cs in by_track.items():
            allc = sorted([c for c in self.p.track_clips(tid) if c.is_visual()], key=lambda c: c.start)
            ids = {c.id for c in cs}
            for a, b in zip(allc, allc[1:]):
                if b.id in ids and abs(b.start - a.end) < 0.06 and a.kind in ("photo", "video") and b.kind in ("photo", "video"):
                    pairs.append((a, b))
        if not pairs:
            self.say("沒有相連的照片／影片可以加轉場（先選片段，只選一個 = 同一軌全部）", "warn")
            return
        cache = getattr(self, "_strans", None)
        if cache is None:
            cache = self._strans = {}

        def feat(c):
            key = (c.path, round(c.src_in + c.src_span() / 2, 1) if c.kind == "video" else 0)
            if key not in cache:
                cache[key] = trans_feature(c)
            return cache[key]

        self.checkpoint()
        counts = {}
        k_other = 0
        for a, b in pairs:
            name, dur = pick_transition(feat(a), feat(b), b.kind, k_other)
            if name in _TRANS_ROTATE:
                k_other += 1
            self.new_trans(b, name, round(max(0.1, min(dur, a.dur * 0.4, b.dur * 0.4)), 2))
            counts[name] = counts.get(name, 0) + 1
        self.after_edit(audio=False)
        txt = "、".join(f"{k} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1]))
        self.say(f"{len(pairs)} 個接點依畫面配好轉場：{txt}（Ctrl+Z 復原，Ctrl+Alt+X 全部拿掉）", "ok")

    def transition_clear(self):
        """Ctrl+Alt+X：拿掉選取片段的轉場（只選一個 = 同一軌全部；鎖住的軌道不動）。一次復原。"""
        sel = sorted([c for c in self.selected_clips() if c.is_visual()], key=lambda c: c.start)
        if len(sel) == 1:
            sel = [c for c in self.p.track_clips(sel[0].track) if c.is_visual()]
        sel = [c for c in sel if not (self.p.track(c.track) and getattr(self.p.track(c.track), "locked", False))]
        targets = [c for c in sel if c.trans not in ("", "無")]
        if not targets:
            self.say("選取的片段沒有轉場（只選一個 = 看同一軌全部）", "warn")
            return
        self.checkpoint()
        for c in targets:
            c.trans = "無"
        self.after_edit(audio=False)
        self.say(f"拿掉 {len(targets)} 個轉場（Ctrl+Z 復原）", "ok")

    # 轉場名稱關鍵字 → 音效（快的「咻長／甩動」、滑動擦除「咻短」、柔和溶解「掃過」小聲）
    _TSFX_RULES = [(("光速", "縮放", "推擠", "甩", "旋轉", "穿越", "漩渦", "故障", "閃"), "咻長", 0.42),
                   (("翻", "方塊", "鐵捲門", "百葉"), "方塊翻牌", 0.38),
                   (("上", "升"), "上升嗖", 0.38), (("下", "降", "掉"), "下降嗖", 0.38),
                   (("滑", "擦", "推", "左", "右", "拉"), "咻短", 0.40),
                   (("淡", "溶解", "光暈", "模糊", "漏光", "疊影", "亮度", "墨"), "掃過", 0.28)]

    @classmethod
    def _trans_sfx_for(cls, name):
        for keys, snd, vol in cls._TSFX_RULES:
            if any(k in name for k in keys):
                return snd, vol
        return "咻高亮", 0.32

    def trans_sfx_toggle(self):
        """Ctrl+Alt+A：選取片段（只選一個 = 同一軌全部）有轉場的地方自動配「咻」音效（依轉場種類挑）；
        放在獨立的「轉場音效」軌，再按一次拿掉。一次復原。"""
        from .model import Clip
        from . import sfx as _sfx
        from mvmaker.media import probe
        p = self.p
        mine = [c for c in p.clips if getattr(c, "auto", "") == "轉場音效"]
        if mine:
            self.checkpoint()
            ids = {c.id for c in mine}
            tids = {c.track for c in mine}
            p.clips = [c for c in p.clips if c.id not in ids]
            for tid in tids:
                tr = p.track(tid)
                if tr is not None and tr.name == "轉場音效" and not p.track_clips(tid):
                    p.tracks = [t for t in p.tracks if t.id != tid]
            self.after_edit()
            self.say(f"拿掉 {len(mine)} 個轉場音效（再按 Ctrl+Alt+A 重新加）", "ok")
            return
        sel = sorted([c for c in self.selected_clips() if c.is_visual()], key=lambda c: c.start)
        if len(sel) == 1:
            sel = [c for c in p.track_clips(sel[0].track) if c.is_visual()]
        if not sel:
            sel = [c for c in p.clips if c.is_visual()]
        pts = sorted({round(c.start, 3): c.trans for c in sel
                      if c.trans not in ("", "無") and c.start > 0.05}.items())
        if not pts:
            self.say("選取的片段沒有轉場（先按 Ctrl+T 或 Ctrl+Alt+Y 加轉場，再按 Ctrl+Alt+A）", "warn")
            return
        self.checkpoint()
        tr = p.add_track("audio")
        tr.name = "轉場音效"
        n, last = 0, -9.0
        lens = {}
        for t, name in pts:
            if t - last < 0.4:                       # 太密就跳過，不要吵
                continue
            snd, vol = self._trans_sfx_for(name)
            try:
                path = _sfx.sfx_path(snd)
                if path not in lens:
                    lens[path] = float(probe(path)["duration"] or 0.6)
            except Exception:
                continue
            d = lens[path]
            st = round(max(0.0, t - min(0.15, d * 0.3)), 3)
            c = Clip("audio", tr.id, st, round(min(d, 2.0), 3), path, name="音效：" + snd, src_len=d, volume=vol)
            c.auto = "轉場音效"
            p.clips.append(c)
            last, n = t, n + 1
        self.after_edit()
        self.say(f"{n} 個轉場配上「咻」音效（在「轉場音效」軌；再按 Ctrl+Alt+A 拿掉，Ctrl+Z 復原）", "ok")

    def bookend_fade(self):
        """Ctrl+Alt+B：整支影片開頭從黑畫面淡入、結尾淡出到黑畫面，音樂開頭淡入 1 秒、結尾淡出 2 秒；再按一次拿掉。
        開頭 = 從 0 秒開始的照片／影片，結尾 = 在最後結束的照片／影片和文字（鎖住的軌道不動）。一次復原。"""
        p = self.p
        end = p.duration()
        if end <= 0.1:
            self.say("時間軸上還沒有東西", "warn")
            return
        ok = lambda c: not getattr(p.track(c.track), "locked", False) if p.track(c.track) else True
        vis = [c for c in p.clips if c.kind in ("video", "photo") and ok(c)]
        heads = [c for c in vis if c.start < 0.05]
        tails = [c for c in vis if c.end > end - 0.05]
        texts = [c for c in p.clips if c.kind == "text" and c.end > end - 0.05 and ok(c)]
        auds = [c for c in p.clips if c.kind == "audio" and ok(c) and c.dur >= 3 and not (c.name or "").startswith("音效")]
        a_head = [c for c in auds if c.start < 0.05]
        a_tail = [c for c in auds if c.end > end - 0.05]
        if not (heads or tails or a_head or a_tail):
            self.say("找不到在開頭或結尾的照片、影片、音樂", "warn")
            return
        on = (all(c.anim_in == "淡入" for c in heads) and all(c.anim_out == "淡出" for c in tails)
              and all(c.fade_in >= 0.9 for c in a_head) and all(c.fade_out >= 1.9 for c in a_tail))
        self.checkpoint()
        for c in heads:
            c.anim_in = "無" if on else "淡入"
        for c in tails:
            c.anim_out = "無" if on else "淡出"
        for c in texts:
            if on and c.text_out == "淡出" and getattr(c, "_bookend", False):
                c.text_out = "無"
            elif not on and c.text_out in ("", "無"):
                c.text_out = "淡出"
                c._bookend = True
        for c in a_head:
            c.fade_in = 0.0 if on else round(min(1.0, c.dur / 3), 2)
        for c in a_tail:
            c.fade_out = 0.0 if on else round(min(2.0, c.dur / 3), 2)
        self.after_edit()
        self.say("已拿掉開頭結尾淡入淡出" if on else
                 "開頭從黑畫面淡入、結尾淡出到黑畫面，音樂也淡入淡出（再按一次 Ctrl+Alt+B 拿掉）", "ok")

    def color_unify(self):
        """Ctrl+Alt+N：選取的照片／影片（只選一個 = 同一軌全部）亮度、冷暖往中間值靠（不同相機、不同時間拍的看起來一致）。
        再按一次 = 拿掉這次加的調整（記在片段上 _unify）。一次復原。"""
        from .engine import load_picture, frozen_frame
        import cv2
        import numpy as np
        sel = sorted([c for c in self.selected_clips() if c.kind in ("photo", "video")], key=lambda c: c.start)
        if len(sel) == 1:
            sel = [c for c in self.p.track_clips(sel[0].track) if c.kind in ("photo", "video")]
        sel = [c for c in sel if c.path and os.path.exists(c.path)
               and not (self.p.track(c.track) and getattr(self.p.track(c.track), "locked", False))]
        if not sel:
            self.say("先選照片或影片片段（只選一個 = 同一軌全部）", "warn")
            return
        done = [c for c in sel if getattr(c, "_unify", None)]
        if done and len(done) == len(sel):
            self.checkpoint()
            for c in done:
                db, dt = c._unify
                c.brightness = round(c.brightness - db, 3)
                c.temperature = round(c.temperature - dt, 3)
                c._unify = None
            self.after_edit(audio=False)
            self.say(f"拿掉 {len(done)} 個片段的色調統一（Ctrl+Z 復原）", "ok")
            return
        if len(sel) < 3:
            self.say("色調統一要三個以上的照片／影片才看得出中間值", "warn")
            return
        cache = getattr(self, "_tone_cache", None)
        if cache is None:
            cache = self._tone_cache = {}
        tones = {}
        for c in sel:
            key = (c.path, round(c.src_in, 1) if c.kind == "video" else 0)
            v = cache.get(key)
            if v is None:
                try:
                    img = frozen_frame(c.path, round(c.src_in + min(1.0, c.dur * 0.3), 2), 160) if c.kind == "video" \
                        else load_picture(c.path, 160)
                    sm = cv2.resize(img[:, :, :3], (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)
                    v = (float(sm.mean() / 255), float((sm[..., 0].mean() - sm[..., 2].mean()) / 255))
                except Exception:
                    v = False
                cache[key] = v
            if v:
                tones[c.id] = v
        if len(tones) < 3:
            self.say("讀不到足夠的畫面（要三個以上）", "warn")
            return
        ls_ = sorted(v[0] for v in tones.values())
        ws_ = sorted(v[1] for v in tones.values())
        tl, tw = ls_[len(ls_) // 2], ws_[len(ws_) // 2]
        self.checkpoint()
        n = 0
        for c in sel:
            if c.id not in tones or getattr(c, "_unify", None):
                continue
            lum, warm = tones[c.id]
            db = round(max(-0.15, min(0.15, (tl - lum) * 0.7)), 3)
            dt = round(max(-0.2, min(0.2, (tw - warm) * 1.4)), 3)
            if abs(db) <= 0.01 and abs(dt) <= 0.01:
                continue
            c.brightness = round(c.brightness + db, 3)
            c.temperature = round(c.temperature + dt, 3)
            c._unify = (db, dt)
            n += 1
        self.after_edit(audio=False)
        if n:
            self.say(f"{n} 個片段的亮度、冷暖調得一致了（再按 Ctrl+Alt+N 拿掉，Ctrl+Z 復原）", "ok")
        else:
            self.say("選取的片段色調本來就很一致，不用調", "ok")

    def _photo_weight(self, path):
        """智慧長度用：照片「值得看多久」的分數（人臉越多、細節越多越久）。有快取。"""
        cache = getattr(self, "_pw_cache", None)
        if cache is None:
            cache = self._pw_cache = {}
        v = cache.get(path)
        if v is not None:
            return v
        try:
            from .engine import load_picture
            import cv2
            from mvmaker.autopick import detect_faces
            img = load_picture(path, 320)[:, :, :3]
            g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
            edges = float((cv2.Canny(g, 80, 160) > 0).mean())
            nf = len([f for f in detect_faces(img) if f[2] * f[3] >= img.shape[0] * img.shape[1] * 0.004])
            v = (edges, nf)
        except Exception:
            v = (0.0, 0)
        cache[path] = v
        return v

    def smart_durations(self):
        """Ctrl+Alt+P：選取的照片（只選一個 = 同一軌全部）依內容調長短：人多的大合照、細節多的風景看久一點，
        簡單的畫面短一點；照片加起來的總長度不變（不會跟音樂對不上）。再按一次 = 回到原本的長度。一次復原。"""
        sel = [c for c in self.selected_clips() if c.kind == "photo"]
        if len(sel) == 1:
            sel = [c for c in self.p.track_clips(sel[0].track) if c.kind == "photo"]
        sel = [c for c in sel if c.path and os.path.exists(c.path) and not c.group
               and not (self.p.track(c.track) and getattr(self.p.track(c.track), "locked", False))]
        if not sel:
            self.say("先選照片片段（只選一個 = 同一軌全部照片）", "warn")
            return
        ids = {c.id for c in sel}
        done = [c for c in sel if getattr(c, "_smartdur", None)]
        if done and len(done) == len(sel):
            self.checkpoint()
            for c in sorted(done, key=lambda c: -c.start):
                self._set_dur_ripple(c, c._smartdur, ids)
                c._smartdur = None
            self.after_edit()
            self.say(f"{len(done)} 張照片回到原本的長度（Ctrl+Z 復原）", "ok")
            return
        if len(sel) < 3:
            self.say("智慧長度要三張以上的照片才比得出來", "warn")
            return
        ws = {c.id: self._photo_weight(c.path) for c in sel}
        eds = sorted(v[0] for v in ws.values())
        med = max(1e-3, eds[len(eds) // 2])
        score = {}
        for c in sel:
            e, nf = ws[c.id]
            score[c.id] = 1.0 + 0.22 * min(nf, 5) + 0.35 * max(-1.0, min(1.5, e / med - 1.0))
        tot = sum(c.dur for c in sel)
        avg = tot / len(sel)
        raw = {c.id: score[c.id] for c in sel}
        k = tot / sum(raw[c.id] * 1.0 for c in sel) if sel else 1
        new = {}
        for c in sel:
            new[c.id] = max(max(0.6, avg * 0.6), min(avg * 1.8, raw[c.id] * k))
        # 夾住上下限後再補回總長（照可以動的比例分）
        for _ in range(4):
            diff = tot - sum(new.values())
            if abs(diff) < 1e-3:
                break
            room = [c for c in sel if (diff > 0 and new[c.id] < avg * 1.8 - 1e-3) or
                    (diff < 0 and new[c.id] > max(0.6, avg * 0.6) + 1e-3)]
            if not room:
                break
            for c in room:
                new[c.id] = max(max(0.6, avg * 0.6), min(avg * 1.8, new[c.id] + diff / len(room)))
        if max(abs(new[c.id] - c.dur) for c in sel) < 0.15:
            self.say("這些照片內容差不多，長度不用調", "ok")
            return
        self.checkpoint()
        for c in sorted(sel, key=lambda c: -c.start):
            old = c.dur
            if self._set_dur_ripple(c, round(new[c.id], 2), ids):
                c._smartdur = old
        self.after_edit()
        lo, hi = min(c.dur for c in sel), max(c.dur for c in sel)
        self.say(f"{len(sel)} 張照片依內容調長短（{lo:.1f}~{hi:.1f} 秒，人多、細節多的久一點；總長度不變。"
                 "再按 Ctrl+Alt+P 回原本長度）", "ok")

    @staticmethod
    def _rhythm_beats(energy, section):
        """這段音樂一張照片放幾拍：副歌或很強 2 拍、一般 4 拍、前奏尾奏或很輕 8 拍。"""
        if section == "副歌" or energy >= 0.72:
            return 2
        if section in ("前奏", "尾奏") or energy < 0.35:
            return 8
        return 4

    @staticmethod
    def _rhythm_plan(m, starts_fn, n, mus_off, speed=1.0):
        """算每張照片的長度。m = music.Music；starts_fn() 回傳現在這張的開始（時間軸秒）；
        mus_off = 時間軸秒 → 音樂秒 的差（音樂秒 = (時間軸秒 - 開始) * 速度 + 原始起點）。回傳 list[秒]。"""
        import bisect
        beats = list(m.beats or [])
        per = 60.0 / m.bpm if m.bpm and m.bpm > 20 else 0.5
        out = []
        t = starts_fn(0)
        for k in range(n):
            tm = mus_off(t)
            nb = EditActions._rhythm_beats(m.energy_at(tm), m.section_at(tm))
            if beats and beats[0] - per <= tm <= beats[-1]:
                i = bisect.bisect_left(beats, tm - per * 0.3)
                j = i + nb
                end_m = beats[j] if j < len(beats) else beats[-1] + (j - len(beats) + 1) * per
            else:
                end_m = tm + nb * per
            d = max(0.5, (end_m - tm) / max(0.05, speed))
            out.append(round(d, 3))
            t += d
        return out

    def rhythm_durations(self):
        """Ctrl+Shift+T：照片跟著音樂快慢 —— 副歌（音樂強）每張 2 拍、主歌 4 拍、前奏尾奏 8 拍，結束都剛好落在拍子上，
        後面的片段跟著移。只動照片／字卡（影片不動）；選取的照片（只選一個 = 同一軌全部）。再按一次 = 回原本長度。一次復原。"""
        sel = [c for c in self.selected_clips() if c.kind == "photo"]
        if len(sel) == 1:
            sel = [c for c in self.p.track_clips(sel[0].track) if c.kind == "photo"]
        if not sel:
            mt = self.p.main_track()
            sel = [c for c in self.p.track_clips(mt.id) if c.kind == "photo"] if mt else []
        sel = [c for c in sel if not c.group and not (self.p.track(c.track) and getattr(self.p.track(c.track), "locked", False))]
        if not sel:
            self.say("先選照片片段（只選一個 = 同一軌全部照片）", "warn")
            return
        sel.sort(key=lambda c: c.start)
        ids = {c.id for c in sel}
        done = [c for c in sel if getattr(c, "_rhythm", None)]
        if done and len(done) == len(sel):
            self.checkpoint()
            for c in sorted(done, key=lambda c: -c.start):
                self._set_dur_ripple(c, c._rhythm, ids)
                c._rhythm = None
            self.after_edit()
            self.say(f"{len(done)} 張照片回到原本的長度（Ctrl+Z 復原）", "ok")
            return
        mus = [x for x in self.p.clips if x.kind == "audio" and x.dur >= 8.0 and x.path and os.path.exists(x.path)
               and not x.mute and x.id not in ids]
        mus = [x for x in mus if not any(k in (self.p.track(x.track).name if self.p.track(x.track) else "")
                                         for k in ("旁白", "音效", "配音"))]
        if not mus:
            self.say("時間軸上沒有音樂（8 秒以上的聲音片段），先把歌放到音樂軌", "warn")
            return
        mc = max(mus, key=lambda x: x.dur)
        try:
            from .music import analyze
            m = analyze(mc.path)
        except Exception as e:
            self.say(f"音樂分析失敗：{e}", "err")
            return
        if not m.beats:
            self.say("這首音樂找不到拍子，沒辦法跟著快慢", "warn")
            return
        sp = mc.speed or 1.0

        def off(t):
            return (t - mc.start) * sp + mc.src_in

        self.checkpoint()
        olds = {c.id: c.dur for c in sel}
        # 一張一張往後算（前面改長短，後面的開始會跟著移）
        for c in sel:
            d = self._rhythm_plan(m, lambda k, c=c: c.start, 1, off, sp)[0]
            self._set_dur_ripple(c, d, ids)
            c._rhythm = olds[c.id]
        self.after_edit()
        fast = sum(1 for c in sel if c.dur < 60.0 / max(20, m.bpm) * 3 / sp)
        self.say(f"{len(sel)} 張照片跟著音樂快慢排好了（副歌快、前奏慢，{fast} 張快切；剪接點都在拍子上。"
                 "再按 Ctrl+Shift+T 回原本長度）", "ok")

    FLASH_TRACK = "卡點閃光"

    @staticmethod
    def _flash_points(m, cuts, off, back, t0, t1):
        """卡點閃光的時間（時間軸秒數）：副歌／爆點／能量高的地方。剪接點在強拍上 → 閃在剪接點；
        那一段沒有剪接點 → 每小節強拍閃一次。前奏、尾奏不閃，兩次至少隔 0.9 秒。回傳 [(秒, 強度 0~1)]。"""
        import numpy as np
        hot = lambda s: (m.section_at(s) == "副歌" or m.energy_at(s) >= 0.72) and m.section_at(s) not in ("前奏", "尾奏")
        drops = [back(d) for d in (m.drops or [])]
        pts = []
        for t in cuts:                                           # 剪接點剛好在強拍上
            s = off(t)
            if hot(s) and m.is_downbeat(s, 0.12):
                pts.append((t, 1.0 if any(abs(t - d) < 0.3 for d in drops) else 0.8))
        cut_bars = {int(np.searchsorted(m.bars, off(t), side="right")) for t, _ in pts} if m.bars else set()
        for db in m.downbeats:                                   # 沒剪接點的副歌小節：強拍閃
            t = back(db)
            if not (t0 + 0.05 <= t <= t1 - 0.25) or not hot(db):
                continue
            if int(np.searchsorted(m.bars, db, side="right")) in cut_bars:
                continue
            pts.append((t, 0.55))
        for d in drops:                                          # 爆點一定閃（最亮）
            if t0 + 0.05 <= d <= t1 - 0.25:
                pts.append((d, 1.0))
        pts.sort()
        out = []
        for t, a in pts:
            if out and t - out[-1][0] < 0.9:
                if a > out[-1][1]:
                    out[-1] = (t, a)
                continue
            out.append((round(t, 3), a))
        return out

    def flash_beats_toggle(self):
        """Ctrl+Shift+H：副歌卡點閃光 —— AI 聽音樂，在副歌、爆點的強拍（剪接點在強拍上就閃在剪接點）加一下白光閃，
        爆點最亮；放在最上面的「卡點閃光」軌（片段 auto="卡點閃光"）。再按一次拿掉。一次復原。"""
        from .model import Clip
        p = self.p
        mine = [c for c in p.clips if getattr(c, "auto", "") == self.FLASH_TRACK]
        if mine:
            self.checkpoint()
            ids = {c.id for c in mine}
            tids = {c.track for c in mine}
            p.clips = [c for c in p.clips if c.id not in ids]
            for tid in tids:
                tr = p.track(tid)
                if tr is not None and tr.name == self.FLASH_TRACK and not p.track_clips(tid):
                    p.tracks = [t for t in p.tracks if t.id != tid]
            self.after_edit(audio=False)
            self.say(f"拿掉 {len(mine)} 個卡點閃光（再按 Ctrl+Shift+H 重新加）", "ok")
            return
        vis = [c for c in p.clips if c.is_visual() and c.kind in ("photo", "video")]
        if not vis:
            self.say("時間軸上還沒有照片或影片", "warn")
            return
        mus = [x for x in p.clips if x.kind == "audio" and x.dur >= 8.0 and x.path and os.path.exists(x.path) and not x.mute]
        mus = [x for x in mus if not any(k in (p.track(x.track).name if p.track(x.track) else "")
                                         for k in ("旁白", "音效", "配音"))]
        if not mus:
            self.say("時間軸上沒有音樂（8 秒以上的聲音片段），先把歌放到音樂軌", "warn")
            return
        mc = max(mus, key=lambda x: x.dur)
        try:
            from .music import analyze
            m = analyze(mc.path)
        except Exception as e:
            self.say(f"音樂分析失敗：{e}", "err")
            return
        if not m.downbeats:
            self.say("這首音樂找不到拍子，沒辦法卡點", "warn")
            return
        sp = mc.speed or 1.0
        off = lambda t: (t - mc.start) * sp + mc.src_in
        back = lambda s: (s - mc.src_in) / sp + mc.start
        t0 = max(mc.start, min(c.start for c in vis))
        t1 = min(mc.end, max(c.end for c in vis))
        mt = p.main_track()
        cuts = sorted({round(c.start, 3) for c in vis if (mt is None or c.track == mt.id) and t0 + 0.05 < c.start < t1 - 0.05})
        pts = self._flash_points(m, cuts, off, back, t0, t1)
        if not pts:
            self.say("這段音樂沒有副歌或爆點（音樂太平），沒有加閃光", "warn")
            return
        self.checkpoint()
        tr = p.add_track("video")
        tr.name = self.FLASH_TRACK
        for t, a in pts:
            d = round(min(0.26, 0.14 + 0.12 * a), 3)
            c = Clip("color", tr.id, round(max(0.0, t - 0.02), 3), d, "", fill_color="#FFFFFF", name="閃光")
            c.blend = "濾色"
            c.keyframes = [{"t": 0.0, "ease": "慢出", "opacity": round(0.45 + 0.45 * a, 3)},
                           {"t": d, "ease": "慢進慢出", "opacity": 0.0}]
            c.auto = self.FLASH_TRACK
            p.clips.append(c)
        self.after_edit(audio=False)
        nd = sum(1 for _, a in pts if a >= 1.0)
        self.say(f"副歌和爆點加了 {len(pts)} 個卡點閃光（{nd} 個爆點最亮；在「卡點閃光」軌。再按 Ctrl+Shift+H 拿掉，Ctrl+Z 復原）", "ok")

    REMIX_TAG = "音樂接剪"

    @staticmethod
    def _remix_cut(m, s0, s1, need):
        """音樂自動接剪：在音樂 [s0, s1]（音樂秒）中間拿掉整數小節，讓剩下的長度 ≥ need 且最接近，
        頭 4 秒、尾 6 秒（歌的結尾）一定留著。接的地方挑：剪點在段落開頭、前後段落一樣、力度接近。
        回傳 (a, b, 剩多出來的秒數) —— 保留 [s0, a) + [b, s1]；找不到回 None。"""
        bars = [b for b in (m.bars or []) if s0 + 4.0 <= b <= s1 - 6.0]
        if len(bars) < 2:
            return None
        excess = (s1 - s0) - need
        if excess < 0.5:
            return None
        bar_len = (bars[-1] - bars[0]) / max(1, len(bars) - 1)
        starts = [a for a, _b, _l, _e in (m.sections or [])]
        near_sec = lambda t: min((abs(t - s) for s in starts), default=99.0) < bar_len * 0.5
        chs = [(max(s0, a_), min(s1, b_)) for a_, b_, l_, _e in (m.sections or []) if l_ == "副歌" and b_ > s0 and a_ < s1]
        ch_all = sum(b_ - a_ for a_, b_ in chs)

        def ch_left(a, b):                                       # 拿掉 [a, b) 之後還剩多少副歌
            return ch_all - sum(max(0.0, min(b, y) - max(a, x_)) for x_, y in chs)

        best = None
        for i, a in enumerate(bars):
            for b in bars[i + 1:]:
                L = b - a
                if L > excess + 0.05:
                    break
                left = excess - L
                sc = left / max(0.3, bar_len) * 1.2
                sc += abs(m.energy_at(a - 0.3) - m.energy_at(b + 0.3)) * 3.0
                sc += 0.0 if m.section_at(a - 0.3) == m.section_at(b - 0.3) else 0.6
                sc += (0.0 if near_sec(a) else 0.5) + (0.0 if near_sec(b) else 0.5)
                if ch_all > 1.0 and ch_left(a, b) < 1.0:              # 副歌全部被拿掉 → 很不好
                    sc += 3.0
                if best is None or sc < best[0]:
                    best = (sc, a, b, left)
        if best is None:
            return None
        return round(best[1], 3), round(best[2], 3), round(max(0.0, best[3]), 3)

    # ---------------------------------------------------------------- v3.52：歪掉的照片自動轉正
    def level_horizon_toggle(self):
        """Ctrl+Shift+L：照片拍歪了（海平面、地平線、桌面斜斜的）→ AI 找出畫面裡長的橫線，自動轉正並放大一點點（不露黑邊）。
        有選片段就只看選取的，沒選就看全部照片／影片；全部都轉正過 → 再按一次改回原本。一次復原。"""
        from .engine import load_picture, frozen_frame
        p = self.p
        locked = {tr.id for tr in p.tracks if getattr(tr, "locked", False)}
        sel = [c for c in p.clips if c.id in self.sel] if self.sel else []
        cand = [c for c in (sel or p.clips) if c.kind in ("photo", "video") and c.track not in locked
                and c.scene in ("", "無") and c.path and os.path.exists(c.path)]
        done = [c for c in cand if getattr(c, "_level", None)]
        if done:
            self.checkpoint()
            for c in done:
                d, k = c._level
                c.rotation = round(c.rotation - d, 3)
                c.scale = round(c.scale / k, 4)
                for kf in (c.keyframes or []):
                    if "rotation" in kf:
                        kf["rotation"] = round(kf["rotation"] - d, 3)
                    if "scale" in kf:
                        kf["scale"] = round(kf["scale"] / k, 4)
                c._level = None
            self.after_edit()
            self.say(f"{len(done)} 個片段改回原本的角度", "ok")
            return
        cache = getattr(self, "_tilt_cache", None)
        if cache is None:
            cache = self._tilt_cache = {}
        W, H = p.size(360)
        todo = []
        for c in cand:
            if abs(c.rotation) > 0.01:                   # 自己轉過的不動
                continue
            key = (c.path, round(c.src_in, 1) if c.kind == "video" else 0)
            if key not in cache:
                try:
                    img = frozen_frame(c.path, round(c.src_in + min(1.0, c.dur * 0.4), 2), 720) if c.kind == "video" \
                        else load_picture(c.path, 720)
                    cache[key] = tilt_angle(img)
                except Exception:
                    cache[key] = None
            a = cache[key]
            if a is not None:
                todo.append((c, a))
        if not todo:
            self.say(f"檢查了 {len(cand)} 個片段，都很正，不用轉", "ok")
            return
        self.checkpoint()
        for c, a in todo:
            d = round(-a, 3)
            k = round(level_zoom(a, W, H) if (c.fit or "填滿") == "填滿" else 1.0, 4)
            c.rotation = round(c.rotation + d, 3)
            c.scale = round(c.scale * k, 4)
            for kf in (c.keyframes or []):
                if "rotation" in kf:
                    kf["rotation"] = round(kf["rotation"] + d, 3)
                if "scale" in kf:
                    kf["scale"] = round(kf["scale"] * k, 4)
            c._level = (d, k)
        self.after_edit()
        self.say(f"{len(todo)} 個拍歪的片段自動轉正了（再按一次改回原本）", "ok")

    def music_remix_toggle(self):
        """Ctrl+Shift+E：音樂長度自動配影片（像 Filmora 的音樂自動重組）—— 歌比影片長時，AI 在歌的中間挑小節接得最順的地方，
        拿掉整數小節，讓歌「自然的結尾」剛好在影片結束時唱完，不用硬生生淡出。剩下不到 2 小節的差：最後一張是照片就拉長，
        不然在影片結束時淡出。再按一次接回原本整首。一次復原。"""
        p = self.p
        parts = [c for c in p.clips if getattr(c, "_remix_of", None)]
        heads = [c for c in p.clips if getattr(c, "_remix", None)]
        if heads:
            self.checkpoint()
            rm = {c.id for c in parts}
            p.clips = [c for c in p.clips if c.id not in rm]
            for c in heads:
                c.src_in, c.dur, c.fade_in, c.fade_out = c._remix
                c._remix = None
            for c in p.clips:
                if getattr(c, "_remix_ext", None):
                    self._set_dur_ripple(c, c._remix_ext, {c.id})
                    c._remix_ext = None
            self.after_edit()
            self.say("音樂接回原本整首（再按 Ctrl+Shift+E 重新配長度）", "ok")
            return
        vis = [c for c in p.clips if c.is_visual() and c.kind in ("photo", "video")]
        if not vis:
            self.say("時間軸上還沒有照片或影片", "warn")
            return
        mus = [x for x in p.clips if x.kind == "audio" and x.dur >= 8.0 and x.path and os.path.exists(x.path) and not x.mute]
        mus = [x for x in mus if not any(k in (p.track(x.track).name if p.track(x.track) else "")
                                         for k in ("旁白", "音效", "配音"))]
        if not mus:
            self.say("時間軸上沒有音樂（8 秒以上的聲音片段），先把歌放到音樂軌", "warn")
            return
        mc = max(mus, key=lambda x: x.dur)
        vend = max(c.end for c in vis)
        if mc.end < vend - 0.3:
            return self._music_extend(mc, vend)       # v5.2：歌比影片短 → 把副歌（或中段）重複，自然接長
        if mc.end <= vend + 0.3:
            self.say("音樂長度剛好，不用剪", "warn")
            return
        if mc.start >= vend - 4.0:
            self.say("音樂開始得太晚，沒辦法配影片長度", "warn")
            return
        try:
            from .music import analyze
            m = analyze(mc.path)
        except Exception as e:
            self.say(f"音樂分析失敗：{e}", "err")
            return
        sp = mc.speed or 1.0
        s0, s1 = mc.src_in, mc.src_in + mc.dur * sp
        need = (vend - mc.start) * sp
        cut = self._remix_cut(m, s0, s1, need) if (m.bars and not mc.reverse and not mc.speed_curve) else None
        self.checkpoint()
        old = (mc.src_in, mc.dur, mc.fade_in, mc.fade_out)
        ext = None
        if cut is None:
            mc.dur = round(vend - mc.start, 3)
            mc.fade_out = round(min(2.0, mc.dur / 3), 3)
            mc._remix = old
            how = "找不到好接的小節，改在影片結束時淡出"
        else:
            a, b, left = cut
            d1 = round((a - s0) / sp, 3)
            import copy as _cp
            from .model import new_id
            tail = _cp.deepcopy(mc)
            tail.id = new_id()
            tail.keyframes = []
            tail.start = round(mc.start + d1, 3)
            tail.dur = round((s1 - b) / sp, 3)
            tail.src_in = round(b, 3)
            tail.fade_in = 0.04
            tail.fade_out = old[3]
            tail._remix_of = mc.id
            mc.dur = d1
            mc.fade_out = 0.04
            mc._remix = old
            p.clips.append(tail)
            over = round(tail.end - vend, 3)
            mt = p.main_track()
            last = max((c for c in vis if mt is None or c.track == mt.id), key=lambda c: c.end, default=None)
            if over > 0.05 and last is not None and last.kind == "photo" and abs(last.end - vend) < 0.05:
                ext = last.dur
                self._set_dur_ripple(last, round(last.dur + over, 3), {last.id})
                last._remix_ext = ext
                how = f"最後一張照片拉長 {over:.1f} 秒等歌唱完"
            elif over > 0.05:
                tail.dur = round(max(0.5, tail.dur - over), 3)
                tail.fade_out = round(min(2.0, max(0.5, tail.dur / 3)), 3)
                how = f"結尾差 {over:.1f} 秒，在影片結束時淡出"
            else:
                how = "歌剛好唱完"
            how = f"中間拿掉 {(b - a) / sp:.1f} 秒（{self._fmt_t(a)}→{self._fmt_t(b)} 接起來），" + how
        self.after_edit()
        self.say(f"音樂配好影片長度：{how}（再按 Ctrl+Shift+E 接回整首，Ctrl+Z 復原）", "ok")

    def _music_extend(self, mc, vend):
        """v5.2（Filmora「AI 音樂延長」）：歌比影片短時，把副歌（沒有就挑中段）整數小節重複接上，
        結尾照原本的歌唱完；多出來一點就在影片結束時淡出。再按 Ctrl+Shift+E 接回原本。"""
        import copy as _cp
        import math
        from .model import new_id
        if mc.reverse or mc.speed_curve:
            self.say("倒轉或有速度曲線的音樂沒辦法接長", "warn")
            return
        try:
            from .music import analyze
            m = analyze(mc.path)
        except Exception as e:
            self.say(f"音樂分析失敗：{e}", "err")
            return
        sp = mc.speed or 1.0
        s0, s1 = mc.src_in, mc.src_in + mc.dur * sp
        need = (vend - mc.start) * sp
        bars = [b for b in (m.bars or []) if s0 + 3.0 <= b <= s1 - 5.0]
        if len(bars) < 3:
            self.say("這首歌太短或聽不出小節，沒辦法自然接長（可以改成讓照片配合音樂：Ctrl+Alt+E）", "warn")
            return
        snap = lambda x: min(bars, key=lambda b: abs(b - x))
        L0 = L1 = None
        for a, b, lab, _e in m.sections or []:
            if lab == "副歌" and a >= s0 + 3.0 and b <= s1 - 2.0 and b - a >= 6.0:
                L0, L1 = snap(a), snap(b)
                if L1 - L0 >= 6.0:
                    break
                L0 = L1 = None
        if L0 is None:
            L0, L1 = snap(s0 + (s1 - s0) * 0.35), snap(s0 + (s1 - s0) * 0.75)
        if L1 - L0 < 4.0:
            self.say("找不到夠長的段落可以重複", "warn")
            return
        short = need - (s1 - s0)
        k = max(1, math.ceil(short / (L1 - L0)))
        self.checkpoint()
        old = (mc.src_in, mc.dur, mc.fade_in, mc.fade_out)
        mc._remix = old
        mc.dur = round((L1 - s0) / sp, 3)
        mc.fade_out = 0.03
        t = mc.start + mc.dur
        pieces = [(L0, L1)] * k + [(L1, s1)]
        last = None
        made = []
        for a, b in pieces:
            c2 = _cp.deepcopy(mc)
            c2.id = new_id()
            c2.keyframes = []
            c2.vol_points = []
            c2.start, c2.src_in, c2.dur = round(t, 3), round(a, 3), round((b - a) / sp, 3)
            c2.fade_in, c2.fade_out = 0.03, 0.03
            c2._remix = None
            c2._remix_of = mc.id
            self.p.clips.append(c2)
            t += c2.dur
            last = c2
            made.append(c2)
        over = t - vend
        how = f"副歌（{self._fmt_t(L0)}→{self._fmt_t(L1)}）多唱 {k} 次"
        while over > 0.05 and len(made) > 1 and made[-1].dur - over < 0.5:
            over -= made[-1].dur                      # 多出來比最後一段還長 → 整段拿掉，再修前一段
            self.p.clips.remove(made.pop())
            last = made[-1]
        if over > 0.05:
            last.dur = round(max(0.5, last.dur - over), 3)
            last.fade_out = round(min(2.5, max(0.5, last.dur / 3)), 3)
            how += f"，在影片結束時淡出"
        else:
            last.fade_out = old[3]
            how += "，歌剛好唱完"
        self.after_edit()
        self.say(f"音樂接長到配好影片：{how}（再按 Ctrl+Shift+E 接回原本，Ctrl+Z 復原）", "ok")

    @staticmethod
    def _fmt_t(s):
        s = max(0.0, float(s))
        return f"{int(s // 60)}:{int(s % 60):02d}"

    def nudge_track(self, n):
        """Alt+↑ / Alt+↓：選取的片段移到上一軌 / 下一軌。"""
        cs = self.selected_clips()
        if not cs:
            return
        rows = self.timeline.tracks()
        ids = {c.id for c in cs}
        moves = {}
        for c in cs:
            i = next((k for k, t in enumerate(rows) if t.id == c.track), None)
            j = None if i is None else i + n
            if j is None or not (0 <= j < len(rows)):
                self.say("已經是最上面 / 最下面的軌道", "warn")
                return
            tr = rows[j]
            from .timeline import kind_track
            if tr.kind != kind_track(c.kind) or tr.locked or not self.p.free_at(tr.id, c.start, c.dur, ids):
                self.say("那一軌放不下（種類不同、鎖定或有片段擋住）", "warn")
                return
            moves[c.id] = tr.id
        self.checkpoint()
        for c in cs:
            c.track = moves[c.id]
        self.after_edit()

    def goto_keyframe(self, n):
        c = self.primary_clip()
        if not c or not c.keyframes:
            return
        ts = sorted(c.start + k["t"] for k in c.keyframes)
        t = self.playhead
        nxt = next((x for x in ts if x > t + 1e-3), None) if n > 0 else \
            next((x for x in reversed(ts) if x < t - 1e-3), None)
        if nxt is not None:
            self.set_playhead(nxt)

    def select_clip_range(self):
        """X：把播放位置上的片段設成入點到出點。"""
        cs = self._clips_or_under()
        if cs:
            c = cs[0]
            self.in_out = (c.start, c.end)
            self.timeline.viewport().update()
            self.say(f"範圍：{c.start:.2f} ~ {c.end:.2f} 秒")

    def clear_in_out(self):
        self.in_out = None
        self.timeline.viewport().update()

    def rename_clip(self):
        c = self.primary_clip()
        if c:
            self.show_right("props")
            self.focus_prop_key("name")

    def reveal_clip(self):
        c = self.primary_clip()
        if c and c.path:
            self.open_location(c.path)

    # ---------------------------------------------------------------- v5.2 聲音對齊（Filmora「同步音訊」）
    def audio_sync(self):
        """選兩段以上有聲音的片段：第一段當基準，其他照聲音波形自動對齊（外接錄音、兩台相機）。"""
        cs = [c for c in self.selected_clips() if c.has_audio() and c.path]
        if len(cs) < 2:
            self.say("先選兩段以上有聲音的片段（第一段當基準，例如影片＋另外錄的聲音）", "warn")
            return
        ref = cs[0]
        done, skipped = 0, 0
        self.checkpoint()
        for c in cs[1:]:
            lag = sync_offset(ref, c)
            if lag is None:
                skipped += 1
                continue
            new_start = ref.start + lag
            if new_start < 0:                     # 前面多出來的剪掉
                c.src_in += -new_start * max(0.01, c.speed)
                c.dur = max(0.1, c.dur + new_start)
                new_start = 0.0
            c.start = round(new_start, 3)
            if not self.p.free_at(c.track, c.start, c.dur, {c.id}):       # 對齊後會疊到別的片段：換一條空的軌
                c.track = self.p.find_free_track(self.p.track(c.track).kind, c.start, c.dur).id
            done += 1
        if not done:
            self.cancel_checkpoint()
            self.say("聽不出兩段聲音哪裡一樣（可能不是同一個時候錄的）", "warn")
            return
        self.after_edit()
        self.say(f"對齊了 {done} 段聲音" + (f"，{skipped} 段聽不出來沒動" if skipped else "") + "（按復原可以改回）", "ok")


SYNC_SR = 8000          # 對齊用的取樣率
SYNC_HZ = 100           # 聲音起伏曲線每秒幾點
SYNC_MAX = 60.0         # 最多看前面幾秒


def _onset_env(c) -> "np.ndarray | None":
    """片段聲音的「起伏」曲線（每秒 100 點，只看變大的地方）：不同麥克風音色不同，但拍手、說話開頭的位置一樣。"""
    import numpy as np
    from .audio import load_pcm
    span = min(c.src_span(), SYNC_MAX)
    if span < 1.0:
        return None
    a = load_pcm(c.path, SYNC_SR, True, c.src_in, span)
    n = len(a) // (SYNC_SR // SYNC_HZ)
    if n < SYNC_HZ:
        return None
    e = np.abs(a[:n * (SYNC_SR // SYNC_HZ)]).reshape(n, -1).mean(axis=1)
    e = np.log1p(e * 50)
    d = np.maximum(0, np.diff(e, prepend=e[0]))
    d -= d.mean()
    s = d.std()
    return d / s if s > 1e-6 else None


def sync_offset(ref, c):
    """c 的開頭應該放在 ref 開頭後面幾秒（可能是負的）；聽不出來回傳 None。"""
    import numpy as np
    a, b = _onset_env(ref), _onset_env(c)
    if a is None or b is None:
        return None
    n = len(a) + len(b) - 1
    m = 1 << (n - 1).bit_length()
    corr = np.fft.irfft(np.fft.rfft(a, m) * np.conj(np.fft.rfft(b, m)), m)
    # corr[k] = sum a[i+k] b[i]（k 可以是負的，在陣列最後面）
    lags = np.concatenate([np.arange(0, len(a)), np.arange(-(len(b) - 1), 0)])
    vals = np.concatenate([corr[:len(a)], corr[m - (len(b) - 1):]])
    i = int(np.argmax(vals))
    best = vals[i]
    # 要明顯比其他位置高才算（比第二高的山頭高 30% 以上、而且有一定相關）
    mask = np.abs(lags - lags[i]) > SYNC_HZ * 0.5
    second = vals[mask].max() if mask.any() else 0
    if best <= 0 or best < 1.3 * max(second, 1e-9) or best / min(len(a), len(b)) < 0.08:
        return None
    lag = lags[i] / SYNC_HZ
    # 片段自己的速度：來源秒 → 時間軸秒
    return lag / max(0.01, ref.speed)
