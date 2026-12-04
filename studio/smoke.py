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

    # 進度檔 + 看門狗：某一步卡住超過時間就寫 FAIL 並結束（不會讓 CI 一直等）
    import threading
    prog = os.path.join(out, f"progress_{tag}.txt")
    state = {"name": "start", "t": time.time()}
    t_start = time.time()

    def watchdog():
        while True:
            time.sleep(5)
            if time.time() - state["t"] > int(os.environ.get("AV_STEP_LIMIT", "600")) or \
                    time.time() - t_start > int(os.environ.get("AV_TOTAL_LIMIT", "2400")):
                try:
                    open(os.path.join(out, f"report_{tag}.txt"), "w", encoding="utf-8").write(
                        "\n".join(report + [f"FAIL timeout at step {state['name']}"]))
                except Exception:
                    pass
                os._exit(3)
    threading.Thread(target=watchdog, daemon=True).start()

    def step(fn):
        def f():
            state["name"], state["t"] = getattr(fn, "__name__", "?"), time.time()
            try:
                with open(prog, "a", encoding="utf-8") as fp:
                    fp.write(f"{time.time() - t_start:7.1f}s {state['name']}\n")
            except Exception:
                pass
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

    # ---------------------------------------------------------------- v0.3
    def s_color_tab():
        w.set_mode("video")
        w.show_right("props")
        v = next(c for c in w.p.clips if c.kind == "video")
        v.curves = {"rgb": [[0, 0], [0.3, 0.22], [0.7, 0.82], [1, 1]], "b": [[0, 0.05], [1, 0.95]]}
        v.wheels = {"暗部": [0.3, 0.2, 0], "亮部": [-0.2, -0.3, 0.1]}
        v.hsl = {"紅": [0.2, 0.3, 0]}
        w.select([v.id])
        w.set_prop_tab(1)
        w.set_playhead(1.0)

    def s_speed_tab():
        v = next(c for c in w.p.clips if c.kind == "video")
        from . import speed
        speed.apply_preset(v, "英雄時刻")
        w.after_edit()
        w.select([v.id])
        w.set_prop_tab(2)

    def s_back_props():
        w.set_prop_tab(0)

    def s_v3_test():
        from . import speed, color
        from .templates import apply_template
        from .engine import Engine
        res = []
        p = w.p
        v = next(c for c in p.clips if c.kind == "video")
        res.append(f"curve dur={v.dur:.2f} span={v.src_span():.2f}")
        # 調整圖層、貼圖、LUT、天空、美顏、逐字跳色、動畫
        w.set_playhead(1.0)
        w.add_adjustment_layer()
        adj = next(c for c in p.clips if c.kind == "adjust")
        adj.filter, adj.saturation = "黑白", -0.5
        w.add_sticker("愛心")
        st = next(c for c in p.clips if c.name == "愛心")
        ph = next(c for c in p.clips if c.kind == "photo" and c.name == "p2.jpg")
        ph.lut, ph.lut_amount, ph.beauty_smooth, ph.sky = "日落", 0.8, 0.5, "藍天白雲"
        ph.anim_in = "放大出現"
        tx = next(c for c in p.clips if c.kind == "text")
        tx.text_in = "逐字跳色"
        mus = next(c for c in p.clips if c.kind == "audio")
        mus.vol_points = [[0, 1.0], [3, 0.3], [6, 1.0]]
        eng = Engine(p, 640, 360, 30, False)
        for t in (0.5, 1.5, 4.2, 5.5, 9.0):
            fr = eng.frame(t)
            assert fr.shape == (360, 640, 3)
        eng.close()
        res.append("frames ok")
        # 群組、磁吸
        w.select([st.id, tx.id])
        w.group_selected()
        w.select([st.id])
        res.append(f"group={len(w.sel) == 2}")
        main = p.main_track().id
        mains = p.track_clips(main)
        mains[1].start += 3.0
        w.toggle_magnetic()
        gaps = [round(b.start - a.end, 3) for a, b in zip(p.track_clips(main), p.track_clips(main)[1:])]
        res.append(f"magnetic gaps={gaps}")
        w.toggle_magnetic()
        # 分割畫面
        w.select([c.id for c in p.clips if c.kind in ("video", "photo")][:4])
        n0 = len(p.clips)
        w.split_screen("四格")
        res.append(f"split ok={len(p.clips) == n0}")
        w.undo()
        # 範本
        apply_template(p, "溫馨家庭", "測試片頭")
        res.append(f"template texts={sum(1 for c in p.clips if c.kind == 'text')}")
        w.after_edit()
        report.append("v3 " + " ".join(res))
        if "False" in " ".join(res) or any(g != 0 for g in gaps):
            report.append("FAIL v3")

    def s_v3_ai():
        try:
            from . import gpu
            import onnxruntime as ort
            report.append(f"gpu adapters={gpu.adapters()} err={gpu._STATE.get('adapters_error', '')} "
                          f"ort={ort.get_available_providers()} use={gpu.ort_providers()[1]} nv={gpu.nvidia_count()}")
            report.append("gpu info: " + w.gpu_info_text().replace(chr(10), " | "))
        except Exception:
            report.append("gpu FAIL " + traceback.format_exc()[-400:])
        if not os.environ.get("AV_AI_TEST"):
            return
        import cv2
        import numpy as np
        from . import ai_local, audio, color
        img = cv2.cvtColor(cv2.imread(os.path.join(demo, "p1.jpg")), cv2.COLOR_BGR2RGB)
        try:
            t = time.time()
            up = ai_local.Upscaler()
            small = cv2.resize(img, (200, 120))
            big = up.upscale(small, 800)
            report.append(f"upscale ok {big.shape} {time.time() - t:.1f}s")
        except Exception:
            report.append("upscale FAIL " + traceback.format_exc()[-400:])
        try:
            vm = ai_local.VideoMatter()
            m = vm.mask(img, 0.0)
            m = vm.mask(img, 0.04)
            report.append(f"rvm ok {m.shape} {int(m.mean())}")
        except Exception:
            report.append("rvm FAIL " + traceback.format_exc()[-400:])
        try:
            tr = ai_local.motion_track(os.path.join(demo, "clip1.mp4"), 1, 3, (0.4, 0.4, 0.2, 0.2))
            report.append(f"track ok {len(tr)}")
        except Exception:
            report.append("track FAIL " + traceback.format_exc()[-400:])
        try:
            hr = ai_local.highlight_reel(os.path.join(demo, "clip1.mp4"), 6)
            report.append(f"reel ok {hr}")
        except Exception:
            report.append("reel FAIL " + traceback.format_exc()[-400:])
        try:
            m = color.make_match([img], [color.apply_lut(img, "日落")])
            out = color.apply_match(img, m)
            report.append(f"match ok {out.shape}")
        except Exception:
            report.append("match FAIL " + traceback.format_exc()[-400:])
        try:
            report.append(f"rnnoise model={bool(audio._rnnoise_model())}")
            from .proxy import make_slow
            from .model import Clip
            c = Clip("video", "", 0, 4, os.path.join(demo, "clip1.mp4"), src_in=1, speed=0.5, src_len=15)
            t = time.time()
            make_slow(c, 30)
            report.append(f"smooth slow ok {time.time() - t:.1f}s")
        except Exception:
            report.append("slow FAIL " + traceback.format_exc()[-400:])

    # ---------------------------------------------------------------- v0.4
    def s_subs():
        srt = os.path.join(out, "test.srt")
        with open(srt, "w", encoding="utf-8") as f:
            f.write("1\n00:00:00,500 --> 00:00:02,500\n今天天氣很好\nThe weather is nice\n\n"
                    "2\n00:00:03,000 --> 00:00:05,000\n我們一起去公園散步\n\n"
                    "3\n00:00:05,500 --> 00:00:07,500\n這是一句非常非常長的字幕需要自動斷行\n")
        from . import subs
        w.checkpoint()
        n = subs.import_file(w.p, srt, True)
        w.after_edit()
        w.show_right("subs")
        w.sub_panel.table.checked = {c.id for c in w.sub_panel.table.rows[:2]}
        w.sub_panel.table.refresh()
        w.sub_panel.update_count()
        report.append(f"subs import={n}")

    def s_subs_ops():
        from . import subs
        sp = w.sub_panel
        rows0 = len(sp.table.rows)
        sp.auto_break()
        sp._shift(0.5)
        sp.merge()
        merged = len(sp.table.rows)
        sp.table.checked = {sp.table.rows[0].id}
        sp.split()
        split = len(sp.table.rows)
        sp._style("黃字黑邊")
        sp.e_find.setText("公園")
        sp.e_repl.setText("海邊")
        sp.do_replace()
        # 表格直接改時間、改字、空白列新增
        ok1 = sp.table.set_value(0, "end", "00:09.90") is False      # 跟下一句重疊 → 不存
        ok2 = sp.table.set_value(0, "text", "改過的字幕")
        n0 = len(sp.table.rows)
        sp.table.set_value(len(sp.table.rows), "text", "新增的一句")
        sp.reload()
        added = len(sp.table.rows) == n0 + 1
        out_srt = os.path.join(out, "out.srt")
        subs.write(out_srt, subs.as_tuples(w.p))
        back = subs.parse(out_srt)
        report.append(f"subs ops rows={rows0}->{merged}->{split} reject_overlap={ok1} edit={ok2} added={added} "
                      f"roundtrip={len(back) == len(sp.table.rows)} replace={'海邊' in ''.join(t for _, _, t in back)}")
        if not (ok1 and ok2 and added and len(back) == len(sp.table.rows)):
            report.append("FAIL subs")

    def s_v4_test():
        from . import elements, cards, textanim, templates, sfx
        from .engine import Engine
        res = []
        w.show_right("props")
        p = w.p
        w.set_playhead(1.0)
        w.add_element("愛心飄落")
        w.add_element("漸層流動夕陽")
        w.add_card("電影主標題")
        w.add_card("簡約線條")
        w.add_sfx("咻短")
        tx = next(c for c in p.clips if c.kind == "text")
        tx.text_in, tx.text_out, tx.text_loop = "逐字彈跳落下", "逐字飛散", "波浪"
        eng = Engine(p, 640, 360, 30, False)
        for t in (0.3, 1.2, 2.5, 4.0, 6.0):
            assert eng.frame(t).shape == (360, 640, 3)
        eng.close()
        res.append("frames ok")
        # 一鍵成片（全部 15 種都排一次）
        media = [m for m in p.media if os.path.splitext(m)[1].lower() in (".jpg", ".png", ".mp4", ".mov")]
        from mvmaker.media import probe
        durs = {m: probe(m)["duration"] for m in media if m.endswith(".mp4")}
        song = next((m for m in p.media if m.endswith(".mp3")), None)
        bad = []
        import copy
        for qn in templates.QUICK:
            pp = copy.deepcopy(p)
            try:
                templates.build_quick(pp, qn, media, song, "測試", beats=[i * 0.5 for i in range(120)], durations=durs)
                e2 = Engine(pp, 320, 180, 30, True)
                D = pp.duration()
                for t in (0.2, D * 0.5, D - 0.3):
                    e2.frame(t)
                e2.close()
            except Exception:
                bad.append(qn)
                report.append("quick FAIL " + qn + " " + traceback.format_exc()[-300:])
        res.append(f"quick bad={bad}")
        # 留下「電影預告片」給後面的輸出測試
        w.checkpoint()
        templates.build_quick(p, "電影預告片", media, song, "影音工坊", durations=durs)
        tx2 = next((c for c in p.clips if c.kind == "text"), None)
        w.after_edit()
        w.timeline.zoom_fit()
        res.append(f"clips={len(p.clips)} dur={p.duration():.1f}")
        res.append(f"counts elem={len(elements.ELEMENTS)} cards={len(cards.CARDS)} in={len(textanim.ALL_IN)} "
                   f"out={len(textanim.ALL_OUT)} loop={len(textanim.ALL_LOOP)} sfx={len(sfx.SFX)} "
                   f"tpl={len(templates.TEMPLATES)} quick={len(templates.QUICK)}")
        report.append("v4 " + " ".join(res))
        if bad:
            report.append("FAIL v4")

    def s_ui_buttons():
        """真的去按左邊「範本」頁的按鈕（不是直接呼叫函式），確認按了有反應。"""
        import copy
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        from .templates import QUICK
        res = []
        saved = copy.deepcopy(w.p)
        old_get, old_info, old_conf, old_run = QInputDialog.getText, QMessageBox.information, w.confirm, w.jobs.run
        QInputDialog.getText = staticmethod(lambda *a, **k: ("按鈕測試", True))
        QMessageBox.information = staticmethod(lambda *a, **k: None)
        w.confirm = lambda t: True
        w.jobs.run = lambda title, job, on_done=None, **k: on_done(job(lambda *_: None, lambda: False, lambda *_: None))
        try:
            btns = w.library.tpl_btns
            for n in list(btns)[:3]:
                btns[n].click()
            ok1 = w.status.text().startswith("已套用")
            n_cards = sum(1 for c in w.p.clips if c.auto == "範本" and c.kind == "card")
            res.append(f"template_btn={ok1} cards={n_cards}")
            # 空白時間軸：自動把素材排上去
            from .model import Project
            media = list(saved.media)
            w.p = Project.new("16:9")
            w.p.media = media
            w.refresh_all()
            btns["溫馨家庭"].click()
            ok2 = w.status.text().startswith("已套用") and any(c.kind in ("video", "photo") for c in w.p.clips)
            res.append(f"template_empty={ok2}")
            bad = []
            for qn in QUICK:
                w.quick_film(qn)
                if "做好了" not in w.status.text():
                    bad.append(qn)
            res.append(f"quick_btn_bad={bad}")
            if not ok1 or not ok2 or n_cards > 2 or bad:
                report.append("FAIL ui_buttons")
        finally:
            QInputDialog.getText, QMessageBox.information, w.confirm, w.jobs.run = old_get, old_info, old_conf, old_run
            w.p = saved
            w.refresh_all()
        report.append("ui " + " ".join(res))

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
            (11400, s_edit_test), (12000, s_claude_test),
            (12200, s_color_tab), (12800, shot("14_color")), (13000, s_speed_tab), (13600, shot("15_speed")),
            (13800, s_back_props), (13900, s_lib("貼圖")), (14500, shot("16_stickers")), (14700, s_lib("範本")),
            (15100, shot("17_templates")), (15300, s_v3_test), (15400, s_ui_buttons), (16000, shot("18_v3_timeline")),
            (16200, s_lib("音效")), (16700, shot("19_sfx")), (16900, s_lib("字卡")), (19000, shot("20_cards")),
            (19200, s_lib("元素")), (21600, shot("21_elements")), (21800, s_lib("範本")), (22300, shot("22_templates")),
            (22500, s_lib("濾鏡")), (23200, shot("23_filters")),
            (23400, s_subs), (24000, shot("24_subs")), (24200, s_subs_ops), (24800, shot("25_subs_ops")),
            (25000, s_v4_test), (27000, shot("26_quick_film")),
            (27200, s_export_test), (27400, s_ai_test), (27600, s_v3_ai), (27800, finish)]
    # 一步一步照順序做（前一步做完才排下一步，長時間的步驟不會讓後面的順序亂掉）
    seq = list(plan)

    def run_next(i=0, prev_ms=0):
        if i >= len(seq):
            return
        ms, fn = seq[i]

        def go():
            step(fn)()
            run_next(i + 1, ms)
        QTimer.singleShot(max(0, ms - prev_ms), go)
    run_next()
