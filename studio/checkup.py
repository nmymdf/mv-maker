"""AI 健檢（v5.9）：把整支影片看一遍，列出哪裡有問題，可以自動修的一次修好。

使用的人不用知道該按哪一顆 AI 按鈕：scan() 在背景執行緒跑（只讀專案的複本），回傳 Finding 清單；
app_edit.ai_checkup 顯示清單、問要不要修，再呼叫原本各自的功能修，合成一次復原。
不會自動刪東西：拍糊、重複、曝光救不回來的只列出來並選起來，要不要刪由人決定。"""
import os
from dataclasses import dataclass, field

from .model import Project


@dataclass
class Finding:
    key: str                     # light / color / haze / noise / soft / tilt / bars / face / ratio / gap / long / short / loud / duck / end / fast / safe
    title: str                   # 給人看的一句話
    ids: list = field(default_factory=list)
    fix: bool = True             # 能不能自動修
    data: dict = field(default_factory=dict)
    t: float = 0.0               # 第一個出現的時間


READ_MAX = 9.0                   # 一秒超過幾個字就來不及看
SPAN_OK = 1.5                    # 音樂和畫面結尾差幾秒以內算剛好


def mmss(t):
    t = max(0, int(t))
    return f"{t // 60}:{t % 60:02d}"


def _pic(c, side=480):
    from .engine import frozen_frame, load_picture
    if c.kind == "video":
        return frozen_frame(c.path, round(c.src_in + min(1.0, c.dur * 0.4), 2), side)
    return load_picture(c.path, side)


def visual_gaps(p: Project):
    """主畫面沒有東西（黑畫面）的時間 [(開始, 結束)]。"""
    spans = sorted((c.start, c.end) for c in p.clips if c.kind in ("photo", "video", "color", "card") or
                   (c.kind == "element" and c.blend == "一般"))
    out, t = [], 0.0
    for a, b in spans:
        if a - t > 0.3:
            out.append((round(t, 2), round(a, 2)))
        t = max(t, b)
    return out


def music_clips(p: Project):
    def nm(c):
        tr = p.track(c.track)
        return tr.name if tr else ""
    cs = [c for c in p.clips if c.kind == "audio" and not c.mute and not c.linked
          and not any(k in nm(c) for k in ("旁白", "音效", "配音"))]
    songs = {c.path for c in cs if c.dur >= 8.0}          # 同一首歌剪成幾段（配長度時中間接起來）也都算
    return [c for c in cs if c.path in songs]


_LOOK: dict = {}                 # 看過的畫面記起來：改了時間軸再看一次，只要看新的


def look(c) -> dict:
    """看一個畫面：亮度、顏色、霧、雜點、清楚、歪、黑邊、人臉（只看原本的檔案，同一個檔案只看一次）。"""
    import cv2
    import numpy as np
    from mvmaker.autopick import _dhash
    from .app_edit import EditActions as E, bar_crop, blur_ratio, tilt_angle
    key = (c.path, os.path.getmtime(c.path), (round(c.src_in, 1), round(c.src_span(), 1)) if c.kind == "video" else 0)
    if key in _LOOK:
        return _LOOK[key]
    img = _pic(c)[:, :, :3]
    face = E._face_box(c.path) if c.kind == "photo" else None
    info = E.light_info(img, face)
    r = {"expo": E.exposure_bad(info), "light": E.light_need(img, face, c.path if c.kind == "photo" else ""), "color": E.wb_cast(img),
         "haze": E.haze_plan(E.haze_info(img)), "blur": blur_ratio(img), "noise": E.denoise_plan(E.noise_level(_pic(c, 960))),
         "tilt": tilt_angle(_pic(c, 720)), "face": face}
    if c.kind == "video":
        from .engine import frozen_frame
        fr = [frozen_frame(c.path, round(c.src_in + c.src_span() * u, 2), 480) for u in (0.2, 0.5, 0.8)]
    else:
        fr = [img]
    r["bars"] = bar_crop(fr)
    r["hash"] = (_dhash(img), cv2.resize(img, (8, 8), interpolation=cv2.INTER_AREA).astype(np.int16))
    while len(_LOOK) > 3000:
        _LOOK.pop(next(iter(_LOOK)))
    _LOOK[key] = r
    return r


def scan(p: Project, skip: dict | None = None, progress=lambda f: None, cancelled=lambda: False, log=lambda m: None) -> list:
    """skip = {"fixed": 已經用 AI 修過的片段 id, …}（記號不存在專案檔裡，由主視窗給）。"""
    from .app_edit import EditActions as E, safe_shift
    from .audio import loudness_db
    from .engine import media_dims
    skip = skip or {}
    locked = {t.id for t in p.tracks if t.locked}
    out: list[Finding] = []
    first = lambda ids: min((p.clip(i).start for i in ids), default=0.0)

    def add(key, title, ids=(), fix=True, t=None, **data):
        ids = list(ids)
        out.append(Finding(key, title, ids, fix, data, first(ids) if t is None else t))

    vis = [c for c in p.clips if c.kind in ("photo", "video") and c.path and c.track not in locked and c.scene in ("", "無")]
    miss = [c for c in vis if not os.path.exists(c.path)]
    if miss:
        add("missing", f"{len(miss)} 個檔案找不到了（檔案 ▸ 找回不見的素材）", [c.id for c in miss], fix=False)
    vis = [c for c in vis if os.path.exists(c.path)]
    W, H = p.size(360)
    ar = W / max(1, H)
    hit = {k: [] for k in ("light", "color", "haze", "noise", "soft", "tilt", "bars", "face", "ratio", "blur", "expo", "dup")}
    bars, seen = {}, []
    main = p.main_track().id
    for i, c in enumerate(sorted(vis, key=lambda c: c.start)):
        if cancelled():
            return []
        progress(0.75 * i / max(1, len(vis)))
        try:
            r = look(c)
        except Exception as ex:
            log(f"看不懂 {os.path.basename(c.path)}：{ex}")
            continue
        big = c.track == main or c.scale >= 0.95
        if r["expo"]:
            hit["expo"].append(c.id)
            continue
        if r["blur"] < 0.2:
            hit["blur"].append(c.id)
        if big and any(bin(r["hash"][0] ^ o[0]).count("1") <= 5 and float(abs(r["hash"][1] - o[1]).mean()) < 14 for o in seen):
            hit["dup"].append(c.id)
        elif big:
            seen.append(r["hash"])
        if c.id not in skip.get("fixed", ()):
            for k in ("light", "color", "haze", "noise"):
                if r[k] and not (k == "light" and (c.shadows or c.highlights or c.brightness)):
                    hit[k].append(c.id)
        cropped = c.crop_l or c.crop_t or c.crop_r or c.crop_b
        if r["bars"] and not cropped:
            hit["bars"].append(c.id)
            bars[c.id] = r["bars"]
        if r["tilt"] is not None and abs(r["tilt"]) >= 0.8 and abs(c.rotation) < 0.01 and c.id not in skip.get("level", ()):
            hit["tilt"].append(c.id)
        if big and (c.fit or "填滿") == "填滿" and not cropped and not r["bars"]:
            try:
                vw, vh = media_dims(c)
            except Exception:
                continue
            q = (vw / max(1, vh)) / ar
            if q < 0.62 or q > 1.75:                       # 直的放橫的：填滿只看得到一小條，改模糊背景才看得到全部
                hit["ratio"].append(c.id)
            elif r["face"] and c.kind == "photo" and E._face_crop_for(r["face"], vw / max(1, vh), ar):
                hit["face"].append(c.id)
    n = lambda k: len(hit[k])
    fixable = list(dict.fromkeys(hit["light"] + hit["color"] + hit["haze"] + hit["noise"]))
    if fixable:
        parts = [f"{t} {n(k)}" for k, t in (("light", "太暗或逆光"), ("color", "顏色偏黃偏藍"), ("haze", "霧霧的"), ("noise", "顆粒多")) if hit[k]]
        add("light", f"{len(fixable)} 個畫面可以修得更好（{'、'.join(parts)}）", fixable, by={k: hit[k] for k in ("light", "color", "haze", "noise") if hit[k]})
    if hit["tilt"]:
        add("tilt", f"{n('tilt')} 個畫面拍歪了", hit["tilt"])
    if hit["bars"]:
        add("bars", f"{n('bars')} 個畫面四邊有黑邊", hit["bars"], crops=bars)
    if hit["ratio"]:
        add("ratio", f"{n('ratio')} 個{'直式' if ar > 1 else '橫式'}畫面被裁掉很多，看不到全部", hit["ratio"])
    if hit["face"]:
        add("face", f"{n('face')} 張照片的人臉太靠邊或被切到", hit["face"])

    # ---- 時間軸
    end = max((c.end for c in p.clips if c.kind in ("photo", "video", "card")), default=0.0)
    gaps = visual_gaps(p)
    if gaps:
        # 只有主軌、後面沒有字和別的軌要對時間，才自動接起來
        safe = not any(c.start >= gaps[0][0] - 0.1 and c.track != main and c.kind != "audio" for c in p.clips)
        add("gap", f"{len(gaps)} 段黑畫面（{mmss(gaps[0][0])} 開始，{gaps[0][1] - gaps[0][0]:.1f} 秒）", t=gaps[0][0], fix=safe and main not in locked)
    blink = [c.id for c in vis if c.dur < 0.15]
    if blink:
        add("blink", f"{len(blink)} 段太短，看起來像閃一下", blink, fix=False)

    # ---- 聲音
    progress(0.8)
    mus = music_clips(p)
    talk = [c for c in p.clips if c.kind == "video" and not c.mute and c.volume > 0.05 and os.path.exists(c.path)]
    voice = [c for c in p.clips if c.kind == "audio" and not c.mute and (c.linked or (p.track(c.track) and "旁白" in p.track(c.track).name))]
    if mus and end > 0:
        me = max(c.end for c in mus)
        if me > end + SPAN_OK:
            add("long", f"音樂比畫面長 {me - end:.0f} 秒（最後會是黑畫面）", t=end)
        elif me < end - max(SPAN_OK, 3.0):
            add("long", f"音樂在 {mmss(me)} 就沒了，後面 {end - me:.0f} 秒沒有音樂", t=me)
    elif not mus and not talk and not voice and end > 0:
        add("silent", "整支影片沒有聲音（音訊 ▸ 產生配樂）", fix=False)
    db = {}
    for i, c in enumerate(talk + voice):
        if cancelled():
            return []
        progress(0.8 + 0.18 * i / max(1, len(talk) + len(voice)))
        try:
            v = loudness_db(c.path, c.src_in, max(0.4, c.src_span()))
        except Exception:
            v = None
        if v is not None and v > -50:
            import math
            db[c.id] = v + 20 * math.log10(max(0.01, c.volume))
    if len(db) >= 2 and max(db.values()) - min(db.values()) > 9:
        add("loud", f"影片聲音忽大忽小（差 {max(db.values()) - min(db.values()):.0f} 分貝）", list(db))
    if mus and voice:
        tr = {c.track for c in mus if p.track(c.track) and not p.track(c.track).duck
              and any(v.start < c.end and v.end > c.start for v in voice)}
        if tr:
            add("duck", "說話時音樂沒有變小，會聽不清楚", tracks=list(tr), t=min(v.start for v in voice))

    # ---- 字
    subs = p.track_clips(p.subtitle_track().id)
    fast = {}
    for k, c in enumerate(subs):
        m = len("".join(c.text.split())) if c.kind == "text" else 0
        if m >= 6 and m / max(0.1, c.dur) > READ_MAX and not c.words:
            room = (subs[k + 1].start if k + 1 < len(subs) else max(end, c.end)) - c.start
            fast[c.id] = round(min(m / 7.0, max(c.dur, room - 0.05)), 2)
    if fast:
        can = {i: d for i, d in fast.items() if d > p.clip(i).dur + 0.05}
        add("fast", f"{len(fast)} 句字幕太快，來不及看", list(fast), fix=bool(can), durs=can)
    if H > W * 1.3:
        import numpy as np
        from .text import render_text
        w2, h2 = p.size(540)
        cov = []
        for c in p.clips:
            if c.kind != "text" or c.track in locked or c.keyframes or not c.text.strip() or c.id in skip.get("safe", ()):
                continue
            try:
                a = render_text(c, min(w2, h2))[:, :, 3]
                ys, xs = np.nonzero(a > 24)
                s = c.scale or 1.0
                cx, cy = w2 / 2 + c.x * w2, h2 / 2 + c.y * h2
                box = (cx + (xs.min() - a.shape[1] / 2) * s, cy + (ys.min() - a.shape[0] / 2) * s,
                       cx + (xs.max() - a.shape[1] / 2) * s, cy + (ys.max() - a.shape[0] / 2) * s)
                dx, dy = safe_shift(box, w2, h2)
                if abs(dx) > 1 or abs(dy) > 1:
                    cov.append(c.id)
            except Exception:
                continue
        if cov:
            add("safe", f"{len(cov)} 段字會被抖音／Shorts 的按鈕擋住", cov)

    # ---- 收尾
    tail = [c for c in p.clips if c.kind in ("photo", "video", "card") and c.end > end - 0.05]
    if end > 8 and tail and all(c.anim_out in ("", "無") and c.kind != "card" for c in tail) \
            and not any(c.kind == "element" and "黑" in c.elem and c.end > end - 0.1 for c in p.clips):
        mt = [c for c in mus if c.end > end - 0.5]
        if not mt or all(c.fade_out < 0.5 for c in mt):
            add("end", "結尾突然停掉，沒有慢慢淡出", t=end)

    # ---- 要不要刪由人決定
    if hit["expo"]:
        add("expo", f"{n('expo')} 個畫面幾乎全黑或整片白掉", hit["expo"], fix=False)
    if hit["blur"]:
        add("blur", f"{n('blur')} 個畫面拍糊了", hit["blur"], fix=False)
    if hit["dup"]:
        add("dup", f"{n('dup')} 個畫面跟別張幾乎一樣", hit["dup"], fix=False)
    progress(1.0)
    return out


def report(fs: list) -> str:
    """清單文字：可以自動修的在前面。"""
    can, no = [f for f in fs if f.fix], [f for f in fs if not f.fix]
    s = ""
    if can:
        s += "可以自動修好的：\n" + "\n".join(f"　• {f.title}" for f in can)
    if no:
        s += ("\n\n" if can else "") + "要你自己決定的（不會自動刪）：\n" + "\n".join(f"　• {f.title}" for f in no)
    return s
