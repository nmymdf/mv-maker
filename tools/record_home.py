"""錄真的首頁（一格一格算，不掉格）：python tools/record_home.py 範例資料夾 輸出.mp4 [截圖.jpg]"""
import json, os, subprocess, sys, time
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["AV_SMOKE"] = "1"


def main(demo, out, still=None):
    import cv2, numpy as np, tempfile
    from PySide6.QtGui import QFont, QImage
    from PySide6.QtWidgets import QApplication, QFileDialog
    app = QApplication([])
    f = QFont("Noto Sans CJK TC"); f.setPointSize(13); app.setFont(f); app.setStyle("Fusion")
    from studio.app import MainWindow, apply_theme
    from studio.model import Clip, Project
    from studio import startpage as sp
    apply_theme(app, True, 1.0)
    w = MainWindow(); w.resize(1700, 956); w.show()
    ph = lambda n: os.path.abspath(os.path.join(ROOT, "data", "demo_photos", n + ".jpg"))
    tmp, rec = tempfile.mkdtemp(), []
    old = w.qs.value("recent", "[]")
    for nm, pic, d in (("桂林旅行", "l_alpine", 312), ("家庭聚會", "f_dish", 185), ("花蓮三日", "w_beach_3", 246)):
        p = Project.new("16:9"); p.name = nm
        p.clips = [Clip("photo", p.main_track().id, 0.0, float(d), ph(pic))]
        q = os.path.join(tmp, nm + ".avproj"); open(q, "w", encoding="utf-8").write(p.to_json()); rec.append(q)
    w.qs.setValue("recent", json.dumps(rec)); w.p = Project.new("16:9")
    w.show_start_page(); pg = w.start_page; pg.pics.clear(); pg.load()
    t = time.time()
    while time.time() - t < 3: app.processEvents(); time.sleep(.01)
    pg.watch.stop(); pg.reel.play(False); time.sleep(.3); app.processEvents()
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1700x956", "-r", "20", "-i", "-",
                           "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    def snap():
        im = w.grab().toImage().convertToFormat(QImage.Format_RGB888)
        a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 3]
        ff.stdin.write(a.tobytes()); return im
    data = {k: sp.load_reel(os.path.join(pg.dir, k + ".mp4")) for k in pg.cards}
    for i in range(240):
        for k, c in pg.cards.items():
            fs = data[k]; j = i % len(fs)
            c.set_frame(sp._qimg(sp._cover(cv2.imdecode(np.frombuffer(fs[j], np.uint8), 1), *pg.reel.sizes[k])), j / 20)
        im = snap()
        if i == 175 and still: im.save(still, quality=90)
    names = ["w_beach_3", "n_hotairballoon_4", "w_temple_3", "w_cafe_1", "n_tulips_4", "l_alpine", "f_dish", "w_snow_2", "l_blossom_lake"]
    QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([ph(n) for n in names], ""))
    pg.cards["hot"].click()
    dv = w.demo_view
    t = time.time()
    while time.time() - t < 120 and (not dv.frames or len(dv.frames) < dv.total): app.processEvents(); time.sleep(.01)
    t = time.time()
    while time.time() - t < 6: app.processEvents(); time.sleep(.01)      # 左邊縮圖也算好
    dv.timer.stop()
    for i in range(150):
        dv.screen.set_image(dv.frames[int(i * 12 / 20) % len(dv.frames)]); app.processEvents(); snap()
    ff.stdin.close(); ff.wait(); w.qs.setValue("recent", old); w.qs.sync(); pg.shutdown(); os._exit(0)


if __name__ == "__main__":
    main(*sys.argv[1:])
