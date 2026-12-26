"""首頁 9 個會動的示範（放照片 → 製作過程 → 完成），都用影音工坊自己的引擎算。
用法：AV_MODELS=模型資料夾 python tools/make_home.py 輸出資料夾 [只做哪幾個…]
每個輸出 名稱.mp4 + 名稱.jpg（封面）+ steps.json（第幾秒進到第幾步，首頁的步驟文字跟著亮）。"""
import json
import math
import os
import subprocess
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from studio.model import Clip, Project                      # noqa: E402
from studio.engine import Engine                            # noqa: E402

FPS = 20
PH = os.path.join(ROOT, "data", "demo_photos")
P = lambda n: os.path.join(PH, n + ".jpg")
GOLD, TEAL, DARK = (232, 184, 74), (46, 196, 166), (24, 26, 32)


# ---------------------------------------------------------------- 小工具
def ease(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def back(x):
    x = min(1.0, max(0.0, x))
    return 1 + 2.2 * (x - 1) ** 3 + 1.2 * (x - 1) ** 2


def seg(t, a, b):
    return min(1.0, max(0.0, (t - a) / (b - a)))


_IM = {}


def cover(name, w, h, cy=0.5, cx=0.5):
    k = (name, w, h, cy, cx)
    if k not in _IM:
        im = cv2.cvtColor(cv2.imread(P(name) if not os.path.isabs(name) else name), cv2.COLOR_BGR2RGB)
        s = max(w / im.shape[1], h / im.shape[0])
        im = cv2.resize(im, (max(w, round(im.shape[1] * s)), max(h, round(im.shape[0] * s))), interpolation=cv2.INTER_AREA)
        x, y = round((im.shape[1] - w) * cx), round((im.shape[0] - h) * cy)
        _IM[k] = im[y:y + h, x:x + w]
    return _IM[k]


def rmask(w, h, r):
    m = np.zeros((h * 4, w * 4), np.uint8)
    r *= 4
    cv2.rectangle(m, (r, 0), (w * 4 - r, h * 4), 255, -1)
    cv2.rectangle(m, (0, r), (w * 4, h * 4 - r), 255, -1)
    for x in (r, w * 4 - r):
        for y in (r, h * 4 - r):
            cv2.circle(m, (x, y), r, 255, -1)
    return cv2.resize(m, (w, h), interpolation=cv2.INTER_AREA)


def put(cv, im, x, y, ang=0.0, s=1.0, a=1.0, r=8, border=0, shadow=True):
    """把一張小圖（中心 x,y）貼上去：圓角、白邊、影子、旋轉。"""
    if a <= 0.01 or s <= 0.01:
        return
    h, w = im.shape[:2]
    if border:
        b = np.full((h + 2 * border, w + 2 * border, 3), 250, np.uint8)
        b[border:-border, border:-border] = im
        im, h, w = b, h + 2 * border, w + 2 * border
    m = rmask(w, h, r) if r else np.full((h, w), 255, np.uint8)
    M = cv2.getRotationMatrix2D((w / 2, h / 2), ang, s)
    M[0, 2] += x - w / 2
    M[1, 2] += y - h / 2
    H, W = cv.shape[:2]
    mm = cv2.warpAffine(m, M, (W, H), flags=cv2.INTER_AREA)
    if shadow:
        M2 = M.copy()
        M2[1, 2] += 6
        sh = cv2.GaussianBlur(cv2.warpAffine(m, M2, (W, H)), (0, 0), 9)
        k = 1 - (sh.astype(np.float32) / 255 * 0.5 * a)[..., None]
        cv[:] = (cv * k).astype(np.uint8)
    pic = cv2.warpAffine(im, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    k = (mm.astype(np.float32) / 255 * a)[..., None]
    cv[:] = (cv * (1 - k) + pic * k).astype(np.uint8)


def desk(name, W, H):
    """製作過程的底：完成畫面模糊變暗。"""
    k = ("desk", name, W, H)
    if k not in _IM:
        b = cv2.GaussianBlur(cover(name, W, H), (0, 0), W / 28)
        _IM[k] = (b * 0.32 + np.array(DARK) * 0.55).astype(np.uint8)
    return _IM[k].copy()


def box(cv, x0, y0, x1, y1, col, r=5):
    x0, y0, x1, y1 = map(int, (x0, y0, x1, y1))
    if x1 - x0 < 2 or y1 - y0 < 2:
        return
    put(cv, np.full((y1 - y0, x1 - x0, 3), col, np.uint8), (x0 + x1) / 2, (y0 + y1) / 2, r=min(r, (y1 - y0) // 2, (x1 - x0) // 2), shadow=False)


def wave(cv, x0, x1, yc, amp, col, t=0.0, upto=1.0, step=7, live=False):
    n = int((x1 - x0) / step)
    for i in range(n):
        if i / n > upto:
            break
        v = abs(math.sin(i * 0.9) * 0.5 + math.sin(i * 0.37 + 1) * 0.35 + math.sin(i * 2.1) * 0.25)
        if live:
            v *= 0.45 + 0.55 * abs(math.sin(t * 6 + i * 0.5))
        hh = max(2, amp * min(1, v))
        x = int(x0 + i * step)
        cv2.line(cv, (x, int(yc - hh)), (x, int(yc + hh)), col, max(2, step // 2), cv2.LINE_AA)


def mix(a, b, k):
    return cv2.addWeighted(b, k, a, 1 - k, 0)


class Film:
    def __init__(self, p, W, H):
        self.e = Engine(p, W, H, 30, preview=False)

    def __call__(self, t):
        return self.e.frame(t)[:, :, :3].copy()


def film_photos(names, d, trans, title="", style="金色質感", motions=("慢慢放大",), ratio="16:9", elem=None, td=0.7, size=190, y=-0.03, **kw):
    p = Project.new(ratio)
    v = p.main_track().id
    for k, n in enumerate(names):
        c = Clip("photo", v, round(k * d, 3), d, P(n))
        for a, b in kw.items():
            setattr(c, a, b)
        c.motion = motions[k % len(motions)]
        if k:
            c.trans, c.trans_dur = trans[(k - 1) % len(trans)], td
        p.clips.append(c)
    if elem:
        e = Clip("element", p.add_track("video").id, 0, len(names) * d, elem=elem)
        e.blend, e.opacity = "濾色", 0.7
        p.clips.append(e)
    if title:
        from studio.text import TEXT_STYLES
        c = Clip("text", p.subtitle_track().id, 0.25, d * 1.05, text=title, font_size=size, y=y)
        for a, b in TEXT_STYLES[style].items():
            if hasattr(c, a):
                setattr(c, a, b)
        c.text_in, c.text_out = "逐字模糊聚焦", "淡出"
        p.clips.append(c)
    return p


# ---------------------------------------------------------------- 9 個示範：回傳 (總秒數, [每一步開始秒], 畫一格的函式)
def photos(W, H):
    ns = ["n_hotairballoon_3", "n_japantemple_3", "l_moraine", "n_venice_5", "n_tulips_4", "n_sunsetbeach_5", "n_castle_6", "n_tropicalisland_4"]
    f = Film(film_photos(["n_hotairballoon_3", "l_moraine", "n_japantemple_3", "n_venice_5", "n_sunsetbeach_5"], 1.5,
                         ["縮放模糊", "淡入淡出", "向左推", "淡入淡出"], "世界那麼大", photo3d="3D推近", photo3d_amount=1.2), W, H)
    cw, ch = int(W * .205), int(W * .205 * .66)

    def fr(t):
        if t >= 3.4:
            return f(t - 3.4 + 0.1)
        cv = desk(ns[0], W, H)
        y1, tw = H * .47, W * .92 / 8
        for i, n in enumerate(ns):
            a = back(seg(t, .08 * i, .08 * i + .55))
            gx, gy = W * (.17 + .22 * (i % 4)), H * (.22 + .30 * (i // 4))
            sx, sy = W * (.5 + 1.1 * math.cos(i * 2.4)), H * (.5 + 1.4 * math.sin(i * 2.4))
            m = ease(seg(t, 1.45 + .03 * i, 2.05 + .03 * i))
            x, y = sx + (gx - sx) * a, sy + (gy - sy) * a
            x, y = x + (W * .04 + tw * (i + .5) - x) * m, y + (y1 - y) * m
            w2, h2 = int(cw + (tw - 4 - cw) * m), int(ch + (H * .17 - ch) * m)
            put(cv, cover(n, w2, h2), x, y, (1 - m) * ((i * 37 % 13) - 6 + (1 - a) * 40), r=6, border=0 if m > .4 else 5)
        k = seg(t, 2.15, 2.8)
        if k > 0:
            box(cv, W * .04, H * .59, W * (.04 + .92 * k), H * .70, (30, 96, 78), 7)
            wave(cv, W * .05, W * .95, H * .645, H * .042, (110, 226, 186), upto=k)
            for i in range(1, 8):
                s = back(seg(t, 2.3 + .05 * i, 2.55 + .05 * i))
                if s > 0:
                    r = int(H * .034 * s)
                    x = int(W * .04 + tw * i)
                    box(cv, x - r, y1 - r, x + r, y1 + r, TEAL, 5)
            x = int(W * (.04 + .92 * seg(t, 2.6, 3.4)))
            cv2.line(cv, (x, int(H * .34)), (x, int(H * .72)), (255, 82, 82), 3, cv2.LINE_AA)
        if t > 3.1:
            cv = mix(cv, f(.1), ease(seg(t, 3.1, 3.4)))
        return cv
    return 10.6, [0, 1.45, 3.2], fr


def mv(W, H):
    from studio import lyricmv
    L = ["晨光慢慢醒來", "帶我走向大海", "把昨天輕輕放開"]
    sy, t0 = [], 3.0
    for l in L:
        sy.append({"t0": t0, "t1": t0 + 2.0, "chars": [(t0 + i * 1.9 / len(l), t0 + (i + 1) * 1.9 / len(l)) for i in range(len(l))]})
        t0 += 2.5
    p = lyricmv.build([P("l_lake_sunrise"), P("n_sunsetbeach_5")], os.path.join("/tmp/demo", "song.mp3"), L, sy, 13.0, style="禪意金光", title="晨光")
    for c in p.clips:
        if c.kind == "text":
            c.y, c.font_size = -.06, int(c.font_size * 1.45)
    p.clips = [c for c in p.clips if c.name not in ("片名", "副標", "作者") and c.kind != "audio"]
    f = Film(p, W, H)
    from PIL import Image, ImageDraw
    from studio.text import _font, default_font
    F = _font(default_font(True), int(H * .085))

    def fr(t):
        if t >= 2.5:
            return f(2.75 + t - 2.5)
        cv = desk("n_sunsetbeach_5", W, H)
        a = back(seg(t, 0, .5))
        put(cv, cover("l_lake_sunrise", int(H * .42), int(H * .42)), W * .22, H * .36, r=int(H * .20), s=a, ang=-t * 60)
        cv2.circle(cv, (int(W * .22), int(H * .36)), max(1, int(H * .035 * a)), DARK, -1, cv2.LINE_AA)
        wave(cv, W * .40, W * .94, H * .22, H * .11, GOLD, t, seg(t, .2, 1.0), step=max(6, W // 70), live=True)
        im = Image.fromarray(cv)
        d = ImageDraw.Draw(im)
        for i, l in enumerate(L):
            k = ease(seg(t, .8 + .3 * i, 1.2 + .3 * i))
            if k > 0:
                on = seg(t, 1.3 + .35 * i, 1.6 + .35 * i) > 0
                c = GOLD if on else (150, 155, 165)
                d.text((W * .40 + (1 - k) * 40, H * (.42 + .115 * i)), l, font=F, fill=tuple(int(v * k) for v in c))
        cv = np.array(im)
        return mix(cv, f(2.75), ease(seg(t, 2.2, 2.5))) if t > 2.2 else cv
    return 9.4, [0, 1.2, 2.3], fr


def hot(W, H):
    from studio import demo
    R = demo.Renderer()
    it = [("照片牆拉近", .03), ("環遊世界", .37), ("拍立得相簿", .16), ("櫻花季", .32), ("霓虹夜晚", .53), ("我的美術館", .34)]
    D = 1.35

    def fr(t):
        k = int(t / D) % len(it)
        n, a = it[k]
        u = t - k * D
        L = max(8.0, R.duration("hot", n)) if k >= 0 else 8
        im = R.frame("hot", n, W, H, a + u / L)[:, :, :3].copy()
        if u < .22:                                      # 換範本：滑進來
            q = ease(u / .22)
            n0, a0 = it[k - 1]
            o = R.frame("hot", n0, W, H, a0 + D / L)[:, :, :3]
            x = int(W * q)
            im = np.hstack([o[:, x:], im[:, :x]]) if 0 < x < W else im
        return im
    return D * len(it), [0, D * 2, D * 4], fr


def photo3d(W, H):
    ns = [("n_hotairballoon_4", "3D環繞"), ("w_travel_2", "3D左右"), ("n_japantemple_1", "3D推近")]
    p = Project.new("16:9")
    for k, (n, m) in enumerate(ns):
        c = Clip("photo", p.main_track().id, k * 2.4, 2.4, P(n), photo3d=m, photo3d_amount=2.0)
        if k:
            c.trans, c.trans_dur = "淡入淡出", .4
        p.clips.append(c)
    f = Film(p, W, H)
    from studio import ai3d
    names = [n for n in dir(ai3d) if "depth" in n.lower()]
    im0 = cover(ns[0][0], W, H)
    dep = getattr(ai3d, "depth_of", None) or getattr(ai3d, "depth", None)
    d = dep(cv2.cvtColor(cv2.imread(P(ns[0][0])), cv2.COLOR_BGR2RGB)) if dep else None
    if d is None:
        print("depth fn?", names)
        d = np.tile(np.linspace(0, 1, 90)[:, None], (1, 160)).astype(np.float32)
    d = np.asarray(d, np.float32)
    d = (d - d.min()) / max(1e-6, d.max() - d.min())
    ih, iw = cv2.imread(P(ns[0][0])).shape[:2]
    s = max(W / iw, H / ih)
    dd = cv2.resize(d, (round(iw * s), round(ih * s)))
    y, x = (dd.shape[0] - H) // 2, (dd.shape[1] - W) // 2
    dcol = cv2.cvtColor(cv2.applyColorMap((dd[y:y + H, x:x + W] * 255).astype(np.uint8), cv2.COLORMAP_VIRIDIS), cv2.COLOR_BGR2RGB)

    def fr(t):
        if t < .7:
            return im0.copy()
        if t < 2.0:                                      # 掃描線：看出遠近
            q = seg(t, .7, 1.45)
            cv = im0.copy()
            x = int(W * q)
            if x:
                cv[:, :x] = cv2.addWeighted(im0, .3, dcol, .7, 0)[:, :x]
            if q < 1:
                cv2.line(cv, (x, 0), (x, H), GOLD, 4, cv2.LINE_AA)
            return mix(cv, f(0), ease(seg(t, 1.7, 2.0)))
        return f(min(7.15, t - 2.0))
    return 9.1, [0, .7, 1.8], fr


def fix(W, H):
    """真的用 App 的「一鍵 AI 修圖」去修，不是假的前後對照。"""
    from PySide6.QtWidgets import QApplication
    os.environ["AV_SMOKE"] = "1"
    app = QApplication.instance() or QApplication([])
    from studio.app import MainWindow
    import time
    w = MainWindow()
    os.makedirs("/tmp/homefix", exist_ok=True)

    def bad(n, fn):
        im = cv2.imread(P(n)).astype(np.float32) / 255
        q = f"/tmp/homefix/{n}.jpg"
        cv2.imwrite(q, np.clip(fn(im) * 255, 0, 255).astype(np.uint8), [1, 95])
        return q
    fs = [bad("p_woman_park", lambda i: i * .5 + .40), bad("w_cafe_1", lambda i: i * np.array([.70, .95, 1.05])),
          bad("n_skyline_1", lambda i: i * .5 + .40)]
    p = Project.new("16:9")
    for k, q in enumerate(fs):
        p.clips.append(Clip("photo", p.main_track().id, k * 2.0, 2.0, q, crop_b=.08 if k == 0 else 0))
    b4 = [Film(Project.from_json(p.to_json()), W, H)(k * 2 + 1.0) for k in range(3)]
    w.p, w.sel = p, []
    w.refresh_all()
    w.ai_autofix_toggle()
    t0 = time.time()
    while w.jobs.busy() and time.time() - t0 < 60:
        app.processEvents()
        time.sleep(.02)
    print("fix:", w.status.text(), [(c.brightness, c.shadows, c.temperature, c.contrast, c.saturation) for c in w.p.clips])
    g = Film(w.p, W, H)
    af = [g(k * 2 + 1.0) for k in range(3)]

    def fr(t):
        k = min(2, int(t / 2.9))
        u = t - k * 2.9
        q = ease(seg(u, .7, 1.7))
        x = int(W * q)
        cv = b4[k].copy()
        if x:
            cv[:, :x] = af[k][:, :x]
        if 0 < q < 1:
            cv2.line(cv, (x, 0), (x, H), GOLD, 4, cv2.LINE_AA)
            r = int(H * .055)
            cv2.circle(cv, (x, int(H * .42)), r, GOLD, -1, cv2.LINE_AA)
            for s_ in (-1, 1):
                cv2.line(cv, (x + s_ * r // 2, int(H * .42)), (x + s_ * r // 5, int(H * .42) - r // 3), DARK, 3, cv2.LINE_AA)
                cv2.line(cv, (x + s_ * r // 2, int(H * .42)), (x + s_ * r // 5, int(H * .42) + r // 3), DARK, 3, cv2.LINE_AA)
        if k and u < .25:
            cv = mix(af[k - 1], cv, u / .25)
        return cv
    return 8.7, [0, .7, 1.7], fr


def vertical(W, H):
    from studio.tpl2 import build_pro
    ph, pw = int(H * .94), int(H * .94 * 9 / 16)
    p = Project.new("9:16")
    build_pro(p, "發光卡點", [P(n) for n in ("p_fashion_2", "p_fashion_5", "p_fashion_4", "p_woman_smile", "p_fashion_8", "p_fashion_7", "p_fashion_3", "p_selfie_3")], None, "", beats=None)
    f = Film(p, pw // 2 * 2, ph // 2 * 2)
    wide = cover("p_selfie_1", int(W * .86), int(H * .72))
    phone = np.full((ph + 14, pw + 14, 3), 12, np.uint8)

    def fr(t):
        fx = f(1.0 + max(0, t - 2.2))
        if t < 2.2:
            cv = desk("n_neonlights_5", W, H)
            put(cv, wide, W / 2, H * .43, r=10, a=ease(seg(t, 0, .4)) * (1 - seg(t, 1.7, 2.0)))
            q = ease(seg(t, .5, 1.2))
            x = W * (.18 + .45 * q)
            h2 = H * .72
            w2 = h2 * 9 / 16
            if .4 < t < 1.9:
                x0, x1, y0, y1 = int(x - w2 / 2), int(x + w2 / 2), int(H * .43 - h2 / 2), int(H * .43 + h2 / 2)
                c = cv.copy()
                c[y0:y1, :max(0, x0)] //= 3
                c[y0:y1, x1:] //= 3
                cv = c
                cv2.rectangle(cv, (x0, y0), (x1, y1), GOLD, 4, cv2.LINE_AA)
            if t > 1.8:
                q = ease(seg(t, 1.8, 2.2))
                put(cv, phone, W / 2, H / 2, r=20, a=q)
                put(cv, fx, W / 2, H / 2, r=15, a=q, shadow=False)
            return cv
        b = cv2.GaussianBlur(cv2.resize(fx[fx.shape[0] // 3:fx.shape[0] * 2 // 3], (W // 8, H // 8)), (0, 0), 5)
        cv = (cv2.resize(b, (W, H)) * .55).astype(np.uint8)
        put(cv, phone, W / 2, H / 2, r=20)
        put(cv, fx, W / 2, H / 2, r=15, shadow=False)
        return cv
    return 8.6, [0, .5, 1.9], fr


def greet(W, H):
    from studio import demo
    R = demo.Renderer()
    it = [("聖誕賀卡", .2), ("紅包開好運", .1), ("中秋團圓", .42), ("吹蠟燭", .33), ("母親節花束", .25)]
    D = 1.7

    def fr(t):
        k = int(t / D) % len(it)
        n, a = it[k]
        u = t - k * D
        L = max(8.0, R.duration("hot", n))
        im = R.frame("hot", n, W, H, a + u / L)[:, :, :3].copy()
        if u < .3:
            n0, a0 = it[k - 1]
            im = mix(R.frame("hot", n0, W, H, a0 + D / L)[:, :, :3], im, u / .3)
        return im
    return D * len(it), [0, D, D * 2.5], fr


def subs(W, H):
    from PIL import Image, ImageDraw
    from studio.text import _font, default_font
    F = _font(default_font(True), int(H * .115))
    L = [("大家好，我是小美", "p_selfie_5"), ("今天教大家泡咖啡", "p_selfie_5"), ("三個步驟就完成", "p_selfie_5")]
    p = film_photos(["p_selfie_5"], 9.0, ["無"], motions=("慢慢放大",))
    f = Film(p, W, H)

    def fr(t):
        cv = f(t)
        k = min(2, int(t / 2.8))
        u = t - k * 2.8
        txt = L[k][0]
        n = int(len(txt) * seg(u, .5, 2.1))
        wave(cv, W * .06, W * .40, H * .17, H * .085, TEAL, t, 1.0, step=max(6, W // 80), live=True)
        if n:
            im = Image.fromarray(cv)
            d = ImageDraw.Draw(im)
            w0 = d.textlength(txt, font=F)
            x, y = (W - w0) / 2, H * .37
            for i, ch in enumerate(txt[:n]):
                d.text((x, y), ch, font=F, fill=GOLD if i >= n - 2 and n < len(txt) else (255, 255, 255), stroke_width=max(2, H // 90), stroke_fill=(10, 10, 14))
                x += d.textlength(ch, font=F)
            cv = np.array(im)
        return cv
    return 8.4, [0, .5, 2.2], fr


def edit(W, H):
    ns = ["n_train_6", "n_venice_3", "n_bicycle_5", "n_lavenderfield_2", "n_sunflower_5"]
    f = Film(film_photos(ns, 1.6, ["縮放模糊", "向左推", "淡入淡出", "光暈過渡"], td=.6), W, H)
    x0, y0, tw, th = W * .03, H * .43, W * .94 / 5, H * .13

    def fr(t):
        ft = min(7.9, t * .92)
        cv = f(ft)
        g = np.linspace(0, 1, H)[:, None, None]
        cv = (cv * (1 - np.clip((g - .32) * 5, 0, .72))).astype(np.uint8)
        for i, n in enumerate(ns):
            a = back(seg(t, .08 * i, .4 + .08 * i))
            put(cv, cover(n, int(tw - 5), int(th)), x0 + tw * (i + .5), y0 + th / 2 + (1 - a) * H * .4, r=6)
            if i:
                s = back(seg(t, 1.2 + .3 * i, 1.5 + .3 * i))
                r = int(H * .036 * max(0, s))
                if r > 1:
                    box(cv, x0 + tw * i - r, y0 + th / 2 - r, x0 + tw * i + r, y0 + th / 2 + r, TEAL, 5)
        x = int(x0 + tw * 5 * ft / 8)
        cv2.line(cv, (x, int(y0 - H * .05)), (x, int(y0 + th + 6)), (255, 82, 82), 3, cv2.LINE_AA)
        cv2.circle(cv, (x, int(y0 - H * .05)), max(4, H // 60), (255, 82, 82), -1, cv2.LINE_AA)
        return cv
    return 8.6, [0, 1.4, 3.2], fr


ALL = {"photos": photos, "mv": mv, "hot": hot, "photo3d": photo3d, "fix": fix, "vertical": vertical, "greet": greet, "subs": subs, "edit": edit}
SIZE = {"photos": (960, 540)}
POSTER = {"photos": 4.6, "mv": 4.2, "hot": .3, "photo3d": 4.0, "fix": 1.15, "vertical": 4.0, "greet": 2.6, "subs": 1.9, "edit": 3.4}

if __name__ == "__main__":
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    sj = os.path.join(out, "steps.json")
    info = json.load(open(sj)) if os.path.exists(sj) else {}
    for k in sys.argv[2:] or ALL:
        W, H = SIZE.get(k, (640, 360))
        D, steps, fr = ALL[k](W, H)
        n = int(D * FPS)
        ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                               "-c:v", "libx264", "-crf", "24", "-preset", "slow", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                               os.path.join(out, k + ".mp4")], stdin=subprocess.PIPE)
        for i in range(n):
            im = fr(i / FPS)
            if i == int(POSTER[k] * FPS):
                cv2.imwrite(os.path.join(out, k + ".jpg"), cv2.cvtColor(im, cv2.COLOR_RGB2BGR), [1, 88])
            ff.stdin.write(np.ascontiguousarray(im[:, :, :3]).tobytes())
        ff.stdin.close()
        ff.wait()
        info[k] = {"dur": D, "steps": steps}
        json.dump(info, open(sj, "w"))
        print(k, n, os.path.getsize(os.path.join(out, k + ".mp4")) // 1024, "KB", flush=True)
    os._exit(0)
