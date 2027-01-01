"""替使用說明書拍畫面（真的主視窗 + 示範照片）。用法：python tools/manual_shots.py 範例資料夾 輸出資料夾"""
import os
import sys
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["AV_SMOKE"] = "1"


def assistant_shot(w, wait, shot):
    """剪片助手：拍照用的假引擎（不載入模型），讓開關顯示「關」；句子由程式自己聽懂。"""
    from studio import localai as L
    old = L.find_engine, L.find_model, L.free_ram
    L.find_engine, L.find_model, L.free_ram = (lambda: "x"), (lambda c="": "x"), (lambda: 1 << 40)
    w.set_brain(False)
    w.open_assistant()
    w.ai_panel.ask("照片都死死的不會動")
    shot("assistant", 3)
    L.find_engine, L.find_model, L.free_ram = old


def main(demo, out):
    os.makedirs(out, exist_ok=True)
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    from PySide6.QtGui import QFont
    f = QFont("Noto Sans CJK TC")
    f.setPointSize(13)
    app.setFont(f)
    app.setStyle("Fusion")
    from studio.app import MainWindow, apply_theme
    from studio.model import Clip, Project
    from mvmaker.media import probe
    apply_theme(app, True, 1.0)
    w = MainWindow()
    w.guide.on or w.guide.set_on(True)
    w.resize(1680, 1000)
    w.show()
    ph = lambda n: os.path.join(ROOT, "data", "demo_photos", n + ".jpg")
    p = Project.new("16:9")
    p.name = "全家出遊"
    v1 = p.main_track().id
    tx = p.subtitle_track().id
    mu = next(t for t in p.tracks if t.kind == "audio").id
    song = os.path.join(demo, "song.mp3")
    names = ["n_hotairballoon_4", "w_beach_3", "w_cafe_1", "w_temple_3", "w_snow_2", "n_tulips_4"]
    for k, n in enumerate(names):
        c = Clip("photo", v1, k * 4.0, 4.0, ph(n), name=n + ".jpg", motion="慢慢放大" if k % 2 == 0 else "左移")
        if k:
            c.trans, c.trans_dur, c.trans_at = ["淡入淡出", "圓形展開", "疊影溶解", "向左推", "淡入淡出"][k - 1], 1.0, 0.5
        p.clips.append(c)
    p.clips.append(Clip("text", tx, 0.4, 4.2, text="全家一起去旅行", y=0.3, font_size=110, bold=True, color="#FFE9A8"))
    p.clips.append(Clip("text", tx, 8.2, 3.4, text="午後的一杯咖啡", y=0.36, font_size=72))
    p.clips.append(Clip("audio", mu, 0, 24, song, name="song.mp3", src_len=probe(song)["duration"], fade_out=2))
    p.media = [ph(n) for n in names] + [os.path.join(demo, "clip1.mp4"), song]
    w.p = p
    w.refresh_all()
    w.timeline.zoom_fit()

    def wait(s=1.5):
        t = time.time()
        while time.time() - t < s:
            app.processEvents()
            time.sleep(0.01)

    def shot(name, s=2.0, wd=None):
        wait(s)
        w.render_sync()
        wait(0.3)
        (wd or w).grab().save(os.path.join(out, name + ".png"))
        print(name, flush=True)

    w.set_playhead(2.2)
    w.library.show_page("素材") if "素材" in w.library.pages else None
    w.select([p.clips[0].id])
    shot("main", 6)
    for pg, nm in (() if len(sys.argv) > 3 else (("轉場", "lib_trans"), ("濾鏡", "lib_filter"), ("爆款", "lib_hot"), ("一鍵\nAI", "lib_ai"), ("音樂", "lib_music"), ("文字", "lib_text"))):
        if pg in w.library.pages:
            w.library.show_page(pg)
            shot(nm, 14 if pg != "一鍵\nAI" else 2)
        else:
            print("沒有", pg, list(w.library.pages))
    w.library.show_page("一鍵\nAI")
    w.guide.close_card()
    w.library.show_page("素材")
    w.guide.show_now()
    w.guide.until = 0
    shot("guide")
    w.guide.close_card()
    w.show_right("wizard")
    shot("wizard")
    w.show_right("props")
    w.select([next(c.id for c in p.clips if c.kind == "text")])
    shot("props_text")
    w.show_right("subs")
    shot("subs")
    w.show_right("mixer")
    shot("mixer")
    w.show_right("props")
    assistant_shot(w, wait, shot)
    w.show_right("props")
    w.show_right("export")
    shot("export", 5)
    os._exit(0)


main(sys.argv[1], sys.argv[2])
