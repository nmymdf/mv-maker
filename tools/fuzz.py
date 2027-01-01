"""亂按測試：用真的主視窗隨機呼叫快速鍵 / 功能幾百次，每一步檢查專案有沒有壞掉。
用法：QT_QPA_PLATFORM=offscreen AV_SMOKE=1 python tools/fuzz.py 範例資料夾 [亂數種子] [步數]
AV_FUZZ_AI=1：只亂按剪片助手（隨機一到兩件工作，走助手真正的執行流程，不載入模型）。
檢查：例外、時間/長度不合理、編號重複、同一軌重疊、來源超出範圍、存檔再讀不一樣、按一次復原要回到原樣、任一時間都畫得出來。"""
import json
import math
import os
import random
import re
import sys
import traceback

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["AV_SMOKE"] = "1"

SKIP = {"toggle_play", "save", "save_as", "open_project", "new_project", "import_media", "reveal_clip", "show_help", "fullscreen_preview",
        "snapshot", "toggle_record", "shuttle", "ai_motion_track", "ai_stabilize", "rename_clip", "focus_crop", "smart_filter_toggle",
        "undo", "redo", "_speed_menu", "ai_color_match"}


def problems(p, old_overlaps):
    out = []
    ids = [c.id for c in p.clips]
    if len(set(ids)) != len(ids):
        out.append("編號重複")
    tr = {t.id for t in p.tracks}
    for c in p.clips:
        for k in ("start", "dur", "src_in", "speed", "trans_dur", "volume", "scale", "x", "y"):
            v = getattr(c, k, 0)
            if isinstance(v, float) and not math.isfinite(v):
                out.append(f"{c.kind}.{k}={v}")
        if c.start < -1e-6 or c.dur < 0.03:
            out.append(f"{c.kind} start={c.start:.3f} dur={c.dur:.3f}")
        if c.track not in tr:
            out.append(f"{c.kind} 軌道不存在")
        if c.kind in ("video", "audio") and c.src_len and not c.freeze and not c.reverse and not getattr(c, "speed_curve", None):
            if c.src_in < -0.01 or c.src_in + c.dur * c.speed > c.src_len + 0.12:
                out.append(f"{c.kind} 來源超出 in={c.src_in:.2f} dur={c.dur:.2f} sp={c.speed:.2f} len={c.src_len:.2f}")
    for a in p.clips:                              # 分離的聲音要跟影片對得上（來源時間差一樣）
        v = p.clip(a.linked) if a.linked and a.kind == "audio" else None
        if v and v.kind == "video" and (a.id, v.id) in SYNC and abs(sync_err(a, v)) > 0.06:
            out.append(f"聲音和影片對不上 {sync_err(a, v):.2f} 秒")
    ov = overlaps(p)
    if ov - old_overlaps:
        out.append(f"新的重疊 {sorted(ov - old_overlaps)[:3]}")
    return out


SYNC = set()


def sync_err(a, v):
    if a.reverse or v.reverse or a.speed_curve or v.speed_curve or abs(a.speed - v.speed) > 1e-3:
        return 0.0
    return (a.start - a.src_in / a.speed) - (v.start - v.src_in / v.speed)


def note_sync(p):
    SYNC.clear()
    for a in p.clips:
        v = p.clip(a.linked) if a.linked and a.kind == "audio" else None
        if v and v.kind == "video" and abs(sync_err(a, v)) < 0.02:
            SYNC.add((a.id, v.id))


def overlaps(p):
    s = set()
    for t in p.tracks:
        cs = sorted((c for c in p.clips if c.track == t.id), key=lambda c: c.start)
        for a, b in zip(cs, cs[1:]):
            if b.start < a.start + a.dur - 0.02:
                s.add((t.name, a.kind + "/" + a.id, b.kind + "/" + b.id))
    return s


def strip(js):
    d = json.loads(js)
    for k in ("path", "mode"):
        d.pop(k, None)
    return d


def ask_helper(w, app, R):
    """剪片助手隨機做一到兩件事；回傳前等它做完。"""
    import time
    from studio import assistant as S
    slow = {"防手震", "語音轉字幕", "歌詞對時間", "AI 智慧濾鏡", "改字幕錯字", "字幕翻英文"}      # 要下載模型或算很久，另外測
    fns = [f for f in S.FNS if f.name not in {"回到上一步", S.LOOK} | slow and not f.go]
    calls = []
    for f in R.sample(fns, R.choice([1, 1, 2])):
        pool = [c.id for c in S.pool(w, f)] if f.on != "none" else [c.id for c in w.p.clips]
        who = R.sample(pool, min(len(pool), R.randint(1, 3))) if pool and (f.need == "one" or R.random() < 0.5) else []
        calls.append(S.Call(f, who, R.choice([None, 0.5, 1, 2, 3, 4, 10, 30]) if "n" in f.takes else None, R.choice(["測試", "謝謝大家"]) if "t" in f.takes else ""))
    AI_LOG[:] = [(c.fn.name, len(c.who), c.n) for c in calls]
    got = []
    w.ai_panel.run.run(calls, lambda *a: got.append(a))
    end = time.time() + 20
    while not got and time.time() < end:
        app.processEvents()
        time.sleep(0.005)
    if not got:
        raise RuntimeError(f"助手 20 秒沒有做完 {AI_LOG}")
    for n, why in got[0][1]:
        if "Error" in why or "object" in why or "argument" in why:
            raise RuntimeError(f"助手做「{n}」出錯：{why}")
    AI_DONE.append(len(got[0][0]))


AI_LOG, AI_DONE = [], []


def main():
    demo = sys.argv[1]
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    steps = int(sys.argv[3]) if len(sys.argv) > 3 else 200
    R = random.Random(seed)
    from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMenu, QMessageBox
    app = QApplication(sys.argv[:1])
    from studio.app import MainWindow
    from studio.app import apply_theme
    from studio.smoke import build_demo
    from studio.engine import Engine
    from studio.model import Project
    apply_theme(app, True, 1.0)
    for n in ("information", "warning", "critical", "question"):
        setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.Yes))
    QMessageBox.exec = lambda self: QMessageBox.Yes
    QMenu.exec = lambda self, *a: None
    QInputDialog.getText = staticmethod(lambda *a, **k: ("測試", True))
    QInputDialog.getItem = staticmethod(lambda *a, **k: ("", False))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: ("", ""))
    QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([], ""))
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: "")
    w = MainWindow()
    w.resize(1600, 1000)
    w.show()
    errs = []
    sys.excepthook = lambda *a: errs.append("".join(traceback.format_exception(*a))[-900:])

    def run(title, job, *a, on_done=None, **k):
        r = job(lambda *_: None, lambda: False, lambda *_: None)
        if on_done:
            on_done(r)
    w.jobs.run = run
    w.ensure_model = lambda name, then, label: None
    w.confirm = lambda t: R.random() < 0.7
    build_demo(w, demo)
    src = open(os.path.join(os.path.dirname(__file__), "..", "studio", "app.py"), encoding="utf-8").read()
    ops = []
    for m in re.finditer(r'^        sc\("([^"]+)",\s*(.+?)\)\s*(#.*)?$', src, re.M):
        body = m.group(2)
        nm = re.search(r"self\.(\w+)", body)
        if not nm or nm.group(1) in SKIP or "timeline" in body or "show_right" in body:
            continue
        ops.append((f"{m.group(1)} {nm.group(1)}", eval(body, {"self": w})))
    from studio import fx, props
    from studio.scenes import SCENES
    trs, effs = [x for x in fx.TRANSITIONS], list(fx.EFFECTS)

    def rnd_edit():
        c = R.choice(w.p.clips)
        w.checkpoint()
        k = R.choice(["speed", "scale", "reverse", "filter", "effect", "trans", "fit", "opacity"])
        if k == "trans":
            if c.kind in ("video", "photo"):
                w.new_trans(c, R.choice(trs), R.choice([0.3, 0.8, 1.5]))
        elif k in ("filter", "effect"):
            setattr(c, k, R.choice(list(fx.FILTERS) if k == "filter" else effs))
        elif k == "fit":
            c.fit = R.choice(props.FITS)
        elif k == "scale":
            c.scale = R.choice([0.4, 1.0, 1.6])
        elif k == "opacity":
            c.opacity = R.random()
        elif k == "reverse" and c.kind == "video":
            c.reverse = False
        w.after_edit()
    ops += [("改屬性", rnd_edit)] * 8 + [("Ctrl+V paste", w.paste)] * 2
    ops += [("分離聲音", w.detach_audio)] * 3 + [("定格", w.freeze_frame)]
    ops += [(f"速度 {v}", lambda v=v: w.set_speed(v)) for v in (0.5, 1.5, 3.0)]
    ops += [("右邊欄位改長度", lambda: w.sel and (w.props.load(w.primary_clip()), w.props._save_value("dur", "2.5")))] if hasattr(w.props, "_save_value") else []
    del SCENES
    if os.environ.get("AV_FUZZ_AI"):
        ops = [("剪片助手", lambda: ask_helper(w, app, R))]
    found = {}
    log = []
    good = w.p.to_json()
    for i in range(steps):
        if not w.p.clips or len(w.p.clips) > 60:
            build_demo(w, demo)
        ids = [c.id for c in w.p.clips]
        r = R.random()
        w.select([] if r < 0.15 else (R.sample(ids, 1) if r < 0.6 else R.sample(ids, min(len(ids), R.randint(2, 5))) if r < 0.85 else ids))
        w.set_playhead(R.random() * max(0.1, w.p.duration()))
        name, fn = R.choice(ops)
        before, nb = w.p.to_json(), len(w.hist.undo_stack)
        ov = overlaps(w.p)
        note_sync(w.p)
        sel = [(w.p.clip(x).kind) for x in w.sel if w.p.clip(x)]
        log.append(name)
        errs.clear()
        bad = []
        try:
            fn()
            for _ in range(3):
                app.processEvents()
        except Exception:
            bad.append("例外 " + traceback.format_exc()[-900:])
        bad += ["Qt 例外 " + e for e in errs]
        bad += problems(w.p, ov)
        after = w.p.to_json()
        try:
            if strip(Project.from_json(after).to_json()) != strip(after):
                bad.append("存檔再讀不一樣")
        except Exception:
            bad.append("讀檔例外 " + traceback.format_exc()[-400:])
        n2 = len(w.hist.undo_stack)
        if strip(after) != strip(before):
            if R.random() < 0.7:
                w.undo()
                if strip(w.p.to_json()) != strip(before):
                    a, b = strip(w.p.to_json()), strip(before)
                    df = [k for k in b if a.get(k) != b.get(k)]
                    det = ""
                    if "clips" in df:
                        ca, cb = {c["id"]: c for c in a["clips"]}, {c["id"]: c for c in b["clips"]}
                        det = str([(k, ca[x].get(k), cb[x].get(k)) for x in cb if x in ca for k in cb[x] if ca[x].get(k) != cb[x].get(k)][:4])
                    bad.append(f"復原一次沒回到原樣 {df} {det}")
                w.redo() if w.hist.redo_stack else None
                if strip(w.p.to_json()) != strip(after):
                    bad.append("重做後不一樣")
        if i % 25 == 0:
            print(f'  步 {i} 記憶體 {int(open("/proc/self/statm").read().split()[1]) * 4 // 1024} MB 片段 {len(w.p.clips)} 復原 {len(w.hist.undo_stack)}', flush=True)
        if i % 6 == 0:
            eng = Engine(w.p, 160, 90, preview=True)
            try:
                for _ in range(3):
                    f = eng.frame(R.random() * max(0.1, w.p.duration()))
                    if f is None or f.shape[:2] != (90, 160):
                        bad.append("畫面大小不對")
            except Exception:
                bad.append("畫面例外 " + traceback.format_exc()[-900:])
            finally:
                eng.close()
        if bad:
            for b in bad:
                key = name + "｜" + re.sub(r"[\d.]+", "#", b)[:90]
                if key not in found:
                    found[key] = (i, sel, b)
                    print(f"#{i} {name} {AI_LOG or ''} 選取={sel[:6]}\n    {b[:900]}", flush=True)
            if any("例外" not in b for b in bad):
                w.p = Project.from_json(good)
                w.refresh_all()
        if not problems(w.p, set()):
            good = w.p.to_json()
    print(f"種子 {seed}：{steps} 步，找到 {len(found)} 種問題" + (f"（助手真的做了 {sum(AI_DONE)} 件）" if AI_DONE else ""))
    for k, (i, sel, b) in found.items():
        print(f"--- #{i} {k.split('｜')[0]} 選取={sel}\n    {b}")
    os._exit(0)


if __name__ == "__main__":
    main()
