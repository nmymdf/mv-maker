"""自動測試：建立範例專案、各畫面截圖、實際輸出、AI 功能測試，寫報告。
環境變數：AV_SMOKE=1、AV_DEMO=範例資料夾、AV_SHOTS=截圖資料夾、AV_SIZE=1600x1000、
AV_EXPORT_TEST=1（輸出影片/音樂）、AV_AI_TEST=1（節拍、人聲分離、語音辨識）"""
import os
import time
import traceback

from PySide6.QtCore import QTimer

from .model import Clip, Project


def build_demo(w, demo):
    p = Project.new("16:9")
    v1 = next(t for t in p.tracks if t.name == "影片 1")
    v2 = next(t for t in p.tracks if t.name == "影片 2")
    tx = p.tracks[0]
    mu = next(t for t in p.tracks if t.name == "音樂")
    j = lambda f: os.path.join(demo, f)
    from mvmaker.media import probe
    p.media = [j(f) for f in sorted(os.listdir(demo)) if f.split(".")[-1].lower() in ("mp4", "jpg", "png", "mp3", "wav")]
    p.clips = [
        Clip("video", v1.id, 0, 4, j("clip1.mp4"), name="clip1.mp4", src_in=1, src_len=15, filter="電影感", motion="慢慢放大"),
        Clip("photo", v1.id, 4, 4, j("p2.jpg"), name="p2.jpg", trans="圓形展開", trans_dur=1.0, filter="暖陽", motion="左移"),
        Clip("video", v1.id, 8, 4, j("clip2_portrait.mp4"), name="clip2_portrait.mp4", src_len=8, fit="完整顯示", trans="向左推", speed=2.0),
        Clip("photo", v1.id, 12, 6, j("p3.jpg"), name="p3.jpg", trans="淡入淡出", effect="夢幻光暈"),
        Clip("photo", v2.id, 2, 6, j("p1.jpg"), name="p1.jpg", scale=0.3, x=0.3, y=-0.28, trans="放大進入",
             keyframes=[{"t": 0, "x": 0.3, "y": -0.28, "scale": 0.3, "rotation": 0, "opacity": 1},
                        {"t": 6, "x": -0.3, "y": -0.28, "scale": 0.35, "rotation": 15, "opacity": 1}]),
        Clip("text", tx.id, 0.5, 5, text="回到此刻\n聽心如初", y=0.3, text_in="打字機", font_size=80,
             color="grad:#FFF3B0:#C8901C", stroke_color="#4A3000", stroke_w=0.05, bold=True, text_style="金色質感"),
        Clip("text", tx.id, 6, 5, text="Lucy 一家回台", y=0.36, text_in="彈出", box=True, box_color="#C0392B",
             box_opacity=0.92, font_size=64, text_style="新聞標題"),
        Clip("audio", mu.id, 0, 18, j("song.mp3"), name="song.mp3", src_len=probe(j("song.mp3"))["duration"], fade_out=2),
    ]
    p.name = "測試專案"
    w.p = p
    w.refresh_all()
    w.timeline.zoom_fit()


def run_smoke(app, w):
    demo = os.environ.get("AV_DEMO", "")
    out = os.environ.get("AV_SHOTS", "shots")
    os.makedirs(out, exist_ok=True)
    size = os.environ.get("AV_SIZE", "1600x1000").split("x")
    w.resize(int(size[0]), int(size[1]))
    w.show()
    tag = os.environ.get("AV_THEME", "dark") + f"_{size[0]}x{size[1]}"
    report = []

    def shot(name):
        def f():
            w.render_now()
            w.grab().save(os.path.join(out, f"{tag}_{name}.png"))
        return f

    def step(fn):
        def f():
            try:
                fn()
            except Exception:
                report.append("FAIL step\n" + traceback.format_exc())
        return f

    def s_demo():
        if demo:
            build_demo(w, demo)
        w.set_playhead(5.0)

    def s_select():
        w.select([w.p.clips[1].id])
        w.set_playhead(5.0)

    def s_text():
        w.select([c.id for c in w.p.clips if c.kind == "text"][:1])
        w.set_playhead(2.5)

    def s_pip():
        w.select([w.p.clips[4].id])
        w.set_playhead(4.0)

    def s_lib(name):
        return lambda: w.library.show_page(name)

    def s_export():
        w.show_right("export")

    def s_settings():
        w.show_right("settings")

    def s_audio():
        w.show_right("props")
        w.set_mode("audio")
        w.in_out = (3.0, 7.5)
        w.wave.update()

    def s_ratio(r):
        def f():
            w.set_mode("video")
            w.set_ratio(r)
            w.select([])
            w.set_playhead(6.5)
        return f

    def s_edit_test():
        # 剪開、復原、複製貼上、分離音訊、定格、變速
        n0 = len(w.p.clips)
        w.select([w.p.clips[0].id])
        w.set_playhead(2.0)
        w.split_at_playhead()
        ok1 = len(w.p.clips) == n0 + 1
        w.undo()
        ok2 = len(w.p.clips) == n0
        w.select([w.p.clips[0].id])
        w.copy()
        w.set_playhead(30)
        w.paste()
        ok3 = len(w.p.clips) == n0 + 1
        w.undo()
        w.select([w.p.clips[0].id])
        w.detach_audio()
        ok4 = any(c.kind == "audio" and c.linked for c in w.p.clips)
        w.undo()
        w.set_playhead(1.5)
        w.select([w.p.clips[0].id])
        w.set_speed(0.5)
        ok5 = abs(w.p.clips[0].dur - 8.0) < 0.01
        w.undo()
        w.freeze_frame()
        ok6 = any(c.freeze for c in w.p.clips)
        w.undo()
        report.append(f"edit split={ok1} undo={ok2} paste={ok3} detach={ok4} speed={ok5} freeze={ok6}")
        if not all([ok1, ok2, ok3, ok4, ok5, ok6]):
            report.append("FAIL edit")

    def s_export_test():
        if not os.environ.get("AV_EXPORT_TEST"):
            return
        from . import export
        from mvmaker.media import probe
        try:
            from PySide6.QtMultimedia import QMediaPlayer
            QMediaPlayer()
            report.append("multimedia ok")
        except Exception as ex:
            report.append(f"multimedia FAIL {ex}")
        p = w.p.copy()
        p.ratio = "16:9"
        for r in ("16:9", "9:16", "1:1"):
            p.ratio = r
            t = time.time()
            f = export.export_video(p, os.path.join(out, f"test_{r.replace(':', 'x')}.mp4"), resolution="720p",
                                    log=lambda m: None)
            i = probe(f)
            report.append(f"export {r} ok {i['width']}x{i['height']} {i['duration']:.1f}s audio={i['has_audio']} "
                          f"{time.time() - t:.1f}s")
        f = export.export_audio(p, os.path.join(out, "test.mp3"), "MP3")
        report.append(f"audio export ok {probe(f)['duration']:.1f}s")

    def s_ai_test():
        if not os.environ.get("AV_AI_TEST"):
            return
        from . import ai_local
        try:
            bpm, beats = ai_local.detect_beats(os.path.join(demo, "song.mp3"))
            report.append(f"beats ok {bpm} {len(beats)}")
        except Exception:
            report.append("beats FAIL " + traceback.format_exc()[-300:])
        try:
            t = time.time()
            v, i = ai_local.separate_vocals(os.path.join(demo, "song.mp3"))
            report.append(f"separate ok {time.time() - t:.1f}s")
        except Exception:
            report.append("separate FAIL " + traceback.format_exc()[-400:])
        try:
            import cv2
            seg = ai_local.PersonSegmenter()
            img = cv2.cvtColor(cv2.imread(os.path.join(demo, "p1.jpg")), cv2.COLOR_BGR2RGB)
            m = seg.mask(img)
            report.append(f"segment ok {m.shape}")
        except Exception:
            report.append("segment FAIL " + traceback.format_exc()[-400:])
        sp = os.path.join(demo, "speech.wav")
        if os.path.exists(sp):
            try:
                t = time.time()
                segs = ai_local.transcribe(sp, "zh", "base")
                txt = "".join(s["text"] for s in segs)
                report.append(f"whisper ok {time.time() - t:.1f}s: {txt[:60]}")
                times = ai_local.align_lyrics(["今天天氣很好", "我們一起去公園散步"], segs, 10)
                report.append(f"align {times}")
            except Exception:
                report.append("whisper FAIL " + traceback.format_exc()[-400:])
        try:
            p = ai_local.tts("你好，歡迎收看", "曉臻（台灣女聲）")
            report.append(f"tts ok {os.path.getsize(p)}")
        except Exception as ex:
            report.append(f"tts note {ex}"[:200])

    def s_claude_test():
        from .ai_claude import make_exchange_pack, apply_ops, parse_reply
        z = make_exchange_pack(w.p, "智慧挑片段", "測試", os.path.join(out, "pack.zip"))
        rep = parse_reply('說明```json\n{"ops":[{"op":"add_text","text":"片頭","start":0,"dur":3,"style":"金色質感"},'
                          '{"op":"set","clip":"%s","props":{"filter":"黑白"}}],"message":"好了"}\n```' % w.p.clips[0].id)
        msgs = apply_ops(w.p, rep)
        ok = w.p.clips[0].filter == "黑白" and any(c.text == "片頭" for c in w.p.clips)
        report.append(f"claude pack={os.path.getsize(z)} ops={ok} msg={msgs}")
        if not ok:
            report.append("FAIL claude ops")

    def finish():
        open(os.path.join(out, f"report_{tag}.txt"), "w", encoding="utf-8").write("\n".join(report) or "ok")
        app.quit()

    plan = [(300, s_demo), (1800, shot("01_main")), (2000, s_select), (2600, shot("02_photo_props")),
            (2800, s_text), (3400, shot("03_text")), (3600, s_pip), (4200, shot("04_pip")),
            (4400, s_lib("文字")), (4800, shot("05_text_lib")), (5000, s_lib("轉場")), (5400, shot("06_trans")),
            (5600, s_lib("濾鏡")), (6200, shot("07_filters")), (6400, s_lib("一鍵\nAI")), (6800, shot("08_ai")),
            (7000, s_export), (7400, shot("09_export")), (7600, s_settings), (8000, shot("10_settings")),
            (8200, s_audio), (8800, shot("11_audio_mode")), (9000, s_ratio("9:16")), (9800, shot("12_portrait")),
            (10000, s_ratio("1:1")), (10800, shot("13_square")), (11000, s_ratio("16:9")),
            (11400, s_edit_test), (12000, s_claude_test), (12400, s_export_test), (12600, s_ai_test), (12800, finish)]
    for ms, fn in plan:
        QTimer.singleShot(ms, step(fn))
