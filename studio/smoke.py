"""自動測試：建立範例專案、各畫面截圖、實際輸出、AI 功能測試，寫報告。
環境變數：AV_SMOKE=1、AV_DEMO=範例資料夾、AV_SHOTS=截圖資料夾、AV_SIZE=1600x1000、
AV_EXPORT_TEST=1（輸出影片/音樂）、AV_AI_TEST=1（節拍、人聲分離、語音辨識）"""
import json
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
            w.render_sync()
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
                try:
                    import faulthandler
                    faulthandler.dump_traceback(all_threads=True)     # 卡在哪裡印出來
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

    # 自動測試沒有人按「可以上網嗎」：只有 AV_AI_TEST 才准下載，不然一律當作「不要」（以前會停在視窗前面不動）
    real_confirm = w.confirm
    w.confirm = lambda t, *k: bool(os.environ.get("AV_AI_TEST")) if str(t).startswith("這一步要上網") else real_confirm(t, *k)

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
        try:
            from .fxgrid import worker
            worker().set_paused(True)
        except Exception:
            pass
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
        w.confirm = lambda t: "歌詞" not in t and "下載" not in t   # 自動測試不跑 AI 聽歌詞 / 不下載模型
        w.jobs.run = lambda title, job, on_done=None, **k: on_done(job(lambda *_: None, lambda: False, lambda *_: None))
        try:
            from .templates import TEMPLATES
            for n in list(TEMPLATES)[:3]:
                w.library.tpl_grid.activate.emit("template", n)
            ok1 = w.status.text().startswith("已套用")
            n_cards = sum(1 for c in w.p.clips if c.auto == "範本" and c.kind == "card")
            res.append(f"template_btn={ok1} cards={n_cards}")
            # 空白時間軸：自動把素材排上去
            from .model import Project
            media = list(saved.media)
            w.p = Project.new("16:9")
            w.p.media = media
            w.refresh_all()
            w.library.tpl_grid.activate.emit("template", "溫馨家庭")
            ok2 = w.status.text().startswith("已套用") and any(c.kind in ("video", "photo") for c in w.p.clips)
            res.append(f"template_empty={ok2}")
            bad = []
            for qn in QUICK:
                w.library.quick_grid.activate.emit("quick", qn)
                if "做好了" not in w.status.text():
                    bad.append(qn)
            res.append(f"quick_btn_bad={bad}")
            # 專業範本：按鈕（前 4 個走完整流程）+ 全部直接排一次並算畫面
            from .tpl2 import PRO, build_pro
            from .engine import Engine
            pbad = []
            for pn in list(PRO)[:4]:
                w.library.pro_grid.activate.emit("pro", pn)
                if "做好了" not in w.status.text():
                    pbad.append(pn)
            # 有歌詞檔：一鍵成片自動加字幕
            lrc = os.path.join(out, "測試歌詞.lrc")
            with open(lrc, "w", encoding="utf-8") as fp:
                fp.write("[00:01.00]回到此刻\n[00:04.00]聽心如初\n[00:07.00]我們的歌\n")
            w.p.media.append(lrc)
            w.library.pro_grid.activate.emit("pro", "歌詞MV 卡點")
            nsub = sum(1 for c in w.p.clips if c.track == w.p.subtitle_track().id and c.kind == "text")
            res.append(f"lyric_subs={nsub}")
            if nsub < 3:
                pbad.append("lyric_subs")
            w.p.media.remove(lrc)
            for pn in PRO:
                try:
                    pp = copy.deepcopy(w.p)
                    build_pro(pp, pn, list(media), None, "測試")
                    e = Engine(pp, 160, 90, 30, True)
                    D = pp.duration()
                    for f in (0.1, 0.5, 0.9):
                        e.frame(D * f)
                    e.close()
                except Exception:
                    pbad.append(pn + ":" + traceback.format_exc()[-200:])
            res.append(f"pro_bad={pbad} pro_n={len(PRO)}")
            bad += pbad
            if not ok1 or not ok2 or n_cards > 2 or bad:
                report.append("FAIL ui_buttons")
        finally:
            QInputDialog.getText, QMessageBox.information, w.confirm, w.jobs.run = old_get, old_info, old_conf, old_run
            w.p = saved
            w.refresh_all()
        report.append("ui " + " ".join(res))

    def s_v5_ui():
        """v0.5：模擬真人操作（拖放、方向鍵、空白、軌道、左邊格子、示範、版面、輸出設定）。"""
        import copy
        from PySide6.QtCore import Qt, QPoint, QMimeData, QByteArray, QPointF
        from PySide6.QtGui import QDropEvent
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QMessageBox
        res, bad = [], []
        saved = copy.deepcopy(w.p)
        old_conf = w.confirm
        w.confirm = lambda t: True
        tl = w.timeline
        try:
            p = w.p
            v1 = p.main_track()
            # 1) 素材清單可以拖曳
            ml = w.library.media_list
            if not ml.dragEnabled():
                bad.append("media_drag")
            # 2) 模擬把素材放到時間軸（拖放事件）
            n0 = len(p.clips)
            md = QMimeData()
            jpg = next(m for m in p.media if m.endswith(".jpg"))
            md.setData("application/x-av-media", QByteArray(jpg.encode("utf-8")))
            row = [r for r in tl.rows() if r[0].id == v1.id][0]
            pos = QPointF(tl.t2x(p.duration() + 1.0), row[1] + row[2] / 2)
            ev = QDropEvent(pos, Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier)
            tl.dropEvent(ev)
            if len(w.p.clips) != n0 + 1:
                bad.append("drop_media")
            # 3) 刪除中間片段 → 點空白 → Delete 接起來
            cs = w.p.track_clips(v1.id)
            w.select([cs[1].id])
            w.delete_selected()
            row = [r for r in tl.rows() if r[0].id == v1.id][0]
            gap_t = (cs[0].end + w.p.track_clips(v1.id)[1].start) / 2
            QTest.mouseClick(tl.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(int(tl.t2x(gap_t)), int(row[1] + row[2] / 2)))
            if not w.sel_gap:
                bad.append("gap_select")
            QTest.keyClick(tl, Qt.Key_Delete)
            cs2 = w.p.track_clips(v1.id)
            if any(abs(b.start - a.end) > 0.01 for a, b in zip(cs2[:2], cs2[1:2])):
                bad.append("gap_close")
            # 4) 方向鍵移動片段（Shift = 1 秒）
            c = cs2[-1]
            w.select([c.id])
            s0 = c.start
            tl.setFocus()
            QTest.keyClick(tl, Qt.Key_Right, Qt.ShiftModifier)
            if abs(c.start - (s0 + 1)) > 1e-3:
                bad.append("arrow_move")
            QTest.keyClick(tl, Qt.Key_Left, Qt.ShiftModifier)
            # 5) S 剪開
            w.select([])
            w.set_playhead(c.start + c.dur / 2)
            n1 = len(w.p.clips)
            QTest.keyClick(tl, Qt.Key_S)
            if len(w.p.clips) <= n1:
                bad.append("split_key")
            # 6) 加軌道、刪軌道（標頭垃圾桶）
            nt = len(w.p.tracks)
            w._add_track("video")
            newt = next(t for t in w.p.tracks if t.kind == "video")
            row = [r for r in tl.rows() if r[0].id == newt.id][0]
            QTest.mouseClick(tl.viewport(), Qt.LeftButton, Qt.NoModifier, tl._header_icons(row[1], row[2])[3].center().toPoint())
            if len(w.p.tracks) != nt:
                bad.append("track_add_del")
            # 7) 左邊格子：每一種雙擊套用 + 拖到片段上
            ph = next(x for x in w.p.clips if x.kind == "photo")
            w.select([ph.id])
            for g, k, n in [(w.library.trans_grid, "trans", "向左推"), (w.library.filter_grid, "filter", "電影感"),
                            (w.library.effect_grids[0], "effect", "故障"), (w.library.effect_grids[1], "motion", "慢慢放大")]:
                w.select([ph.id])
                g.activate.emit(k, n)
                if getattr(ph, k) != n:
                    bad.append("apply_" + k)
            ph2 = next(x for x in w.p.clips if x.kind == "photo" and x.id != ph.id)
            md = QMimeData()
            md.setData("application/x-av-fx", QByteArray("effect\n老電影".encode("utf-8")))
            row = [r for r in tl.rows() if r[0].id == ph2.track][0]
            tl.dropEvent(QDropEvent(QPointF(tl.t2x(ph2.start + ph2.dur / 2), row[1] + row[2] / 2), Qt.CopyAction, md,
                                    Qt.LeftButton, Qt.NoModifier))
            if ph2.effect != "老電影":
                bad.append("drop_fx")
            nclips = len(w.p.clips)
            w.select([])
            for g, k, n in [(w.library.card_grid, "card", "電影主標題"), (w.library.elem_grid, "element", "愛心飄落"),
                            (w.library.sticker_grid, "sticker", "愛心"), (w.library.text_grids[0], "style", "金色質感")]:
                g.activate.emit(k, n)
            if len(w.p.clips) != nclips + 4:
                bad.append(f"add_items {len(w.p.clips) - nclips}")
            tx = next(x for x in w.p.clips if x.kind == "text")
            w.select([tx.id])
            w.library.text_grids[1].activate.emit("text_in", "逐字彈跳落下")
            if tx.text_in != "逐字彈跳落下":
                bad.append("text_in")
            # 8) 示範：要算出畫面
            w.show_demo("trans", "圓形展開")
            t0 = time.time()
            while len(w.demo_view.frames) < 3 and time.time() - t0 < 30:
                app.processEvents()
                time.sleep(0.02)
            res.append(f"demo_frames={len(w.demo_view.frames)}")
            if len(w.demo_view.frames) < 3:
                bad.append("demo")
            w.close_demo()
            mp4 = next(m for m in w.p.media if m.endswith(".mp4"))
            w.show_demo("media", mp4)
            t0 = time.time()
            while len(w.demo_view.frames) < 3 and time.time() - t0 < 30:
                app.processEvents()
                time.sleep(0.02)
            res.append(f"media_preview={len(w.demo_view.frames)}")
            if len(w.demo_view.frames) < 3:
                bad.append("media_preview")
            w.close_demo()
            # 複製效果 / 貼上效果
            w.select([ph.id])
            w.copy_fx()
            ph3 = next(x for x in w.p.clips if x.kind in ("photo", "video") and x.id != ph.id)
            w.select([ph3.id])
            w.paste_fx()
            if ph3.filter != ph.filter or ph3.effect != ph.effect:
                bad.append("paste_fx")
            # 9) 縮圖會動：至少有一些格子算好了
            from . import fxgrid
            t0 = time.time()
            while len(fxgrid._STILLS) < 6 and time.time() - t0 < 30:
                app.processEvents()
                time.sleep(0.05)
            res.append(f"stills={len(fxgrid._STILLS)}")
            if len(fxgrid._STILLS) < 6:
                bad.append("stills")
            # 10) 版面、字體
            for n in ("大預覽", "大時間軸", "大素材區", "預設"):
                w.apply_layout(n)
            w.set_font_size("較小")
            w.set_font_size("小")
            # 11) 輸出設定：預設會改解析度，手改會保留
            w.show_right("export")
            pt = w.export_page.table
            keys = [r[0] if r else None for r in pt.rows]
            pt.set_value(keys.index("preset"), "value", "YouTube 4K")
            app.processEvents()
            pt.set_value(keys.index("resolution"), "value", "720p")
            app.processEvents()
            w.show_right("export")
            if w.exp.resolution != "720p" or w.exp.preset != "自訂":
                bad.append(f"export_settings {w.exp.resolution} {w.exp.preset}")
            w.show_right("props")
            # 12) 復原很多次不會壞
            for _ in range(30):
                w.undo()
            for _ in range(30):
                w.redo()
            # 13) 背景預覽有畫面
            w.set_playhead(1.0)
            t0 = time.time()
            seq = w._req_seq
            while w._shown_seq < seq and time.time() - t0 < 10:
                app.processEvents()
                time.sleep(0.02)
            if w._shown_seq < seq:
                bad.append("bg_render")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        finally:
            w.confirm = old_conf
            w.p = saved
            w.sel = []
            w.refresh_all()
        res.append(f"bad={bad}")
        report.append("v5ui " + " ".join(res))
        if bad:
            report.append("FAIL v5ui")

    def s_v5_edit():
        """照 Filmora 手冊補的剪輯動作。"""
        import copy
        from PySide6.QtCore import Qt, QPoint
        from PySide6.QtTest import QTest
        bad = []
        saved = copy.deepcopy(w.p)
        try:
            p = w.p
            main = p.main_track().id
            jpg = next(m for m in p.media if m.endswith(".jpg"))
            cs = p.track_clips(main)
            # 插入：後面往後推
            w.select([])
            w.sel_track = ""
            w.set_playhead(cs[1].start)
            after = [c.start for c in p.track_clips(main) if c.start >= cs[1].start - 1e-6]
            w.insert_media([jpg])
            pushed = [c.start for c in w.p.track_clips(main) if c.id not in w.sel and c.start >= cs[1].start - 1e-6]
            if not pushed or abs(min(pushed) - (min(after) + 4.0)) > 0.05:
                bad.append(f"insert {after[:2]} {pushed[:2]}")
            # 覆蓋：長度不變
            d0 = w.p.duration()
            w.set_playhead(0.5)
            w.overwrite_media([jpg])
            if w.p.duration() > d0 + 0.01:
                bad.append("overwrite_len")
            if any(not w.p.free_at(c.track, c.start, c.dur, {c.id}) for c in w.p.track_clips(main)):
                bad.append("overwrite_overlap")
            # 修剪到播放位置
            c = w.p.track_clips(main)[-1]
            w.select([c.id])
            w.set_playhead(c.start + 1.0)
            e0 = c.end
            w.trim_to_playhead("end")
            c2 = next((x for x in w.p.track_clips(main) if abs(x.start - c.start) < 1e-3), None)
            if not c2 or abs(c2.end - (c.start + 1.0)) > 0.01:
                bad.append("trim_end")
            # 旋轉、裁切比例、顏色標籤
            ph = next(x for x in w.p.clips if x.kind == "photo")
            w.select([ph.id])
            w.rotate90(1)
            w.crop_ratio("1:1")
            w.set_color_mark("#E5484D")
            if ph.rotation % 360 != 90 or not (ph.crop_l or ph.crop_t) or ph.color_label != "#E5484D":
                bad.append("rotate_crop_mark")
            # 自動接合：刪除不留空白
            w.ripple = False
            w.toggle_auto_ripple()
            cs = w.p.track_clips(main)
            w.select([cs[1].id])
            w.delete_selected()
            cs2 = w.p.track_clips(main)
            if abs(cs2[1].start - cs2[0].end) > 0.01:
                bad.append("auto_ripple")
            w.toggle_auto_ripple()
            # Ctrl + 拉右邊 = 變速
            tl = w.timeline
            v = next(x for x in w.p.clips if x.kind == "video" and x.track == main)
            w.select([v.id])
            tl.set_zoom(60.0)
            tl.xoff = max(0.0, v.start - 1.0)
            tl.update_scroll()
            vs = tl.verticalScrollBar()
            vs.setValue(0)
            row = [r for r in tl.rows() if r[0].id == main][0]
            from .timeline import RULER_H
            if row[1] + row[2] > tl.viewport().height():
                vs.setValue(int(row[1] + row[2] - tl.viewport().height() + 4))
            row = [r for r in tl.rows() if r[0].id == main][0]
            x1 = int(tl.t2x(v.end)) - 3
            y = int(row[1] + row[2] / 2)
            sp0, du0 = v.speed, v.dur
            free_after = min([o.start for o in w.p.track_clips(main) if o.start >= v.end - 1e-6], default=1e9)
            QTest.mousePress(tl.viewport(), Qt.LeftButton, Qt.ControlModifier, QPoint(x1, y))
            QTest.mouseMove(tl.viewport(), QPoint(x1 - max(8, int(du0 * tl.pps * 0.4)), y))
            QTest.mouseRelease(tl.viewport(), Qt.LeftButton, Qt.ControlModifier, QPoint(x1 - max(8, int(du0 * tl.pps * 0.4)), y))
            if not v.speed > sp0 * 1.2:
                hit = tl.clip_at(QPoint(x1, y))
                bad.append(f"ctrl_speed {sp0}->{v.speed} x1={x1} y={y} vh={tl.viewport().height()} hit={hit[1]} "
                           f"pps={tl.pps:.1f} dur={du0:.2f}")
            # 換軌、剪下貼上
            n = len(w.p.clips)
            w.select([ph.id])
            w.cut()
            w.paste()
            if len(w.p.clips) != n:
                bad.append("cut_paste")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        finally:
            w.ripple = False
            w.p = saved
            w.sel = []
            w.refresh_all()
        report.append(f"v5edit bad={bad}")
        if bad:
            report.append("FAIL v5edit")

    def s_v2_ai():
        """v2.0：專業字型、AI 3D 照片、AI 人物特效（AV_AI_TEST 才下載模型）。"""
        import numpy as np
        res, bad = [], []
        try:
            from .fonts import bundled
            from .text import TEXT_STYLES
            nf = len(bundled())
            res.append(f"fonts={nf}")
            # 示範照片真的存在而且不是一片黑（Windows 中文路徑 cv2.imwrite 會靜靜失敗）
            from . import demo as _demo
            from .engine import load_picture as _lp
            stds = [float(_lp(pth, 200).std()) for pth in _demo.samples_all()]
            res.append(f"demo_std_min={min(stds):.1f}")
            if min(stds) < 8:
                bad.append("demo_samples")
            from mvmaker.autopick import _face_detector
            if _face_detector() is None:
                bad.append("face_detector")
            if os.environ.get("AV_REQUIRE_FONTS") and nf < 15:
                bad.append("fonts")
            if os.environ.get("AV_AI_TEST"):
                from .ai_local import model_path
                from . import ai3d, demo
                from .model import Clip, Project
                from .engine import Engine
                model_path("midas")
                model_path("u2netp")
                p = Project.new("16:9")
                ph = demo.samples_all()[3]
                c = Clip("photo", p.main_track().id, 0, 3.0, ph, photo3d="3D推近", photo3d_amount=1.5)
                p.clips.append(c)
                e = Engine(p, 480, 270, 30, False)
                f0, f1 = e.frame(0.05), e.frame(2.9)
                diff3d = float(np.abs(f0.astype(int) - f1.astype(int)).mean())
                c.photo3d = "無"
                c.person_fx = "人物描邊"
                e2 = Engine(p, 480, 270, 30, False)
                e2.frame(1.0)
                e.close()
                e2.close()
                img, a = demo._person_sample(320, 180)
                outs = [ai3d.person_fx(img, a, m, 0.5) for m in ai3d.PERSON_FX[1:]]
                pdiff = min(float(np.abs(o.astype(int) - img.astype(int)).mean()) for o in outs)
                res.append(f"photo3d_diff={diff3d:.1f} person_min_diff={pdiff:.2f} err={ai3d.LAST_ERROR[0]!r}")
                if diff3d < 1.0:
                    try:
                        import cv2 as _cv
                        dd = ai3d.depth_of(np.zeros((200, 300, 3), np.uint8) + 128)
                        res.append(f"direct_depth={dd.shape}")
                    except Exception as ex:
                        res.append(f"direct_err={type(ex).__name__}:{str(ex)[:200]}")
                    from .ai_local import model_path as _mp
                    _p = _mp("midas")
                    res.append(f"model={os.path.getsize(_p)} {open(_p, 'rb').read(16)!r}")
                if diff3d < 1.0:
                    bad.append("photo3d")
                if pdiff <= 0.0:
                    bad.append("person_fx")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-400:])
        report.append("v2ai " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v2ai")

    def s_v2_pack():
        """v2.0：素材包（真實光效影片）——列出、示範、疊上去、專業範本自動改用。"""
        import tempfile, subprocess
        import numpy as np
        from mvmaker.media import tool
        from . import packs, demo
        bad = []
        try:
            d = tempfile.mkdtemp(prefix="avpack_")
            vid = os.path.join(d, "漏光 light leak 01.mp4")
            subprocess.run([tool("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i",
                            "color=c=0xFF8020:s=320x180:d=2.5,fade=in:0:20,fade=out:st=1.6:d=0.9",
                            "-pix_fmt", "yuv420p", vid], check=True)
            old = packs._cfg["dir"]
            packs.set_dir(d)
            w.library.refresh_packs()
            n = w.library.pack_grid.count()
            if n != 1:
                bad.append(f"grid={n}")
            if packs.match("漏光暖橘") != vid:
                bad.append("match")
            p, t0, t1 = demo.build("pack", packs.label(vid))
            if not any(c.kind == "video" and c.blend == "濾色" for c in p.clips):
                bad.append("demo")
            before = len(w.p.clips)
            w.set_playhead(0.5)
            w.fx_apply("pack", packs.label(vid))
            added = [c for c in w.p.clips if c.path == vid]
            if len(w.p.clips) <= before or not added or not added[0].mute:
                bad.append("apply")
            w.render_sync()
            from .tpl2 import PRO
            film = next(nm for nm, t in PRO.items() if any("漏光" in o[0] for o in t["overlays"]))
            from .tpl2 import build_pro
            from .library import media_kind
            meds = [m for m in w.p.media if media_kind(m) in ("video", "photo")][:6]
            build_pro(w.p, film, meds or [demo.samples_all()[i] for i in range(4)], None, "測試")
            w.after_edit()
            used = [c for c in w.p.clips if c.path == vid and c.auto == "專業範本"]
            if not used:
                bad.append("pro_overlay")
            w.render_sync()
            report.append(f"v2pack film={film} real_overlays={len(used)} bad={bad}")
            packs.set_dir(old)
            w.library.refresh_packs()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-400:])
            report.append(f"v2pack bad={bad}")
        if bad:
            report.append("FAIL v2pack")

    def s_v21_song():
        """v2.1：音樂頁（下載資料夾新歌 + 寫過的歌詞配對）、花俏系範本、素材包推薦清單。"""
        import tempfile, shutil
        bad = []
        try:
            from . import songwriter as SW, packs
            from .tpl2 import PRO, PRO_CATS, build_pro
            from .app_more import _plain_lyrics, _rows_from_starts
            d = tempfile.mkdtemp(prefix="avdl_")
            os.environ["AV_DOWNLOADS"] = d
            src = next(m for m in w.p.media if m.lower().endswith(".mp3"))
            dst = os.path.join(d, "測試好歌 (1).mp3")
            shutil.copyfile(src, dst)
            SW.save_song({"title": "測試好歌", "style": "folk", "lyrics": "[Verse 1]\n第一句歌詞\n第二句歌詞\n[Chorus]\n副歌"})
            if not SW.match_song(dst):
                bad.append("match")
            sp = w.library.song_panel
            sp.scan()
            if sp.new_list.count() != 1:
                bad.append(f"list={sp.new_list.count()}")
            sp.add_selected()
            txt = os.path.splitext(dst)[0] + ".txt"
            if dst not in w.p.media or not os.path.exists(txt):
                bad.append("add")
            if _plain_lyrics(txt) != ["第一句歌詞", "第二句歌詞", "副歌"]:
                bad.append("plain")
            rows = _rows_from_starts(["a", "b", "c"], [1.0, None, 5.0], 10.0)
            if not rows or abs(rows[1]["start"] - 3.0) > 0.01:
                bad.append("rows")
            if sp.form.set_value(1, "value", "亂打") or not sp.form.set_value(1, "value", "中國風"):
                bad.append("form")
            if "花俏系" not in PRO_CATS[:3] or sum(1 for t in PRO.values() if t["cat"] == "花俏系") < 20:
                bad.append("flashy")
            meds = [m for m in w.p.media if os.path.splitext(m)[1].lower() in (".jpg", ".png", ".mp4")][:5]
            build_pro(w.p, "人物跳出", meds, None, "測試")
            if not any(c.person_fx not in ("", "無") for c in w.p.clips):
                bad.append("person_slot")
            w.after_edit()
            w.render_sync()
            if len(packs.RECOMMEND) < 6:
                bad.append("recommend")
            os.environ.pop("AV_DOWNLOADS", None)
        except Exception:
            bad.append("exception " + traceback.format_exc()[-400:])
        report.append(f"v21 bad={bad}")
        if bad:
            report.append("FAIL v21")

    def s_v3():
        """v3.0：相對路徑專案檔、開啟 Claude 做的專案、免費寫歌、音樂分析、招牌鏡頭、新轉場、音效、自動成片。"""
        import tempfile, shutil
        import numpy as np
        bad, res = [], []
        w.confirm = lambda t: "歌詞" not in t and "下載" not in t      # 自動回答確認視窗
        try:
            from .model import Project, Clip
            from . import songwriter as SW, music, signature, demo, autodirector as AD
            from .engine import Engine
            from .tpl2 import PRO, build_pro
            song0 = next((m for m in w.p.media if m.lower().endswith(".mp3")), None)
            meds0 = [m for m in w.p.media if os.path.splitext(m)[1].lower() in (".jpg", ".png", ".mp4")][:6]
            # 1) 相對路徑 + 開啟 Claude 做的專案
            d = tempfile.mkdtemp(prefix="avclaude_")
            ph = os.path.join(d, "照片", "a.jpg")
            os.makedirs(os.path.dirname(ph))
            shutil.copyfile(demo.samples_all()[0], ph)
            p = Project.new("16:9")
            p.media = [ph]
            p.clips.append(Clip("photo", p.main_track().id, 0, 3, ph, sig="拍立得掉落"))
            p.note, p.made_by = "Claude 做的測試", "Claude"
            proj = os.path.join(d, "成品.avproj")
            open(proj, "w", encoding="utf-8").write(p.to_json(d))
            if '"./照片/a.jpg"' not in open(proj, encoding="utf-8").read():
                bad.append("relpath")
            moved = d + "_搬家"
            shutil.move(d, moved)
            w.open_claude_project(moved)
            if not w.p.clips or not os.path.exists(w.p.clips[0].path):
                bad.append("open_claude")
            # 2) 免費寫歌：貼回來的格式
            sg = SW.parse_any("歌名：測試\n風格：folk\n歌詞：\n[Verse]\n第一句")
            if sg["title"] != "測試" or "第一句" not in sg["lyrics"]:
                bad.append("parse_song")
            # 3) 音樂分析
            song = song0
            mus = None
            if song:
                mus = music.analyze(song)
                res.append(f"bpm={mus.bpm} sections={len(mus.sections)} downbeats={len(mus.downbeats)}")
                if not mus.sections or not mus.downbeats:
                    bad.append("music")
            # 4) 招牌鏡頭與新轉場都畫得出來、而且真的有變化
            real = demo.real_photos()
            res.append(f"real_photos={len(real)}")
            if os.environ.get("AV_REQUIRE_FONTS") and len(real) < 16:
                bad.append("real_photos")
            src = (real or demo.samples_all())[0]
            for nm in signature.NAMES[1:]:
                q = Project.new("16:9")
                q.clips.append(Clip("photo", q.main_track().id, 0, 3, src, sig=nm))
                e = Engine(q, 320, 180, 30, True)
                tt = 0.4 if nm == "分屏卡點" else 2.5
                f1 = e.frame(tt)
                q.clips[0].sig = "無"
                f0 = e.frame(tt)
                e.close()
                if float(np.abs(f1.astype(int) - f0.astype(int)).mean()) < 0.5 and nm not in signature.NEEDS_PERSON:
                    bad.append("sig:" + nm)
            for tr in signature.TRANSITIONS:
                q = Project.new("16:9")
                m = q.main_track().id
                q.clips += [Clip("photo", m, 0, 2, src), Clip("photo", m, 2, 2, demo.samples_all()[1], trans=tr,
                                                              trans_dur=1.0)]
                e = Engine(q, 320, 180, 30, True)
                e.frame(2.5)
                e.close()
            # 5) 招牌範本：有招牌鏡頭、有音效
            meds = meds0
            build_pro(w.p, "招牌大秀", meds + real[:6], song, "測試", beats=mus.beats if mus else None, mus=mus)
            n_sig = sum(1 for c in w.p.clips if c.sig not in ("", "無"))
            n_sfx = sum(1 for c in w.p.clips if c.name.startswith("音效"))
            res.append(f"sig={n_sig} sfx={n_sfx}")
            if n_sig < 1 or n_sfx < 3:
                bad.append("sig_tpl")
            w.after_edit()
            w.render_sync()
            # 6) 自動成片 3.0
            if PRO.get(AD.pick_template(mus, False, "自動（依音樂挑）", {}, 1)) is None:
                bad.append("pick")
            w.p.media = meds0 + ([song0] if song0 else [])
            w.auto_film("招牌鏡頭", "約 30 秒", "自動測試")
            dur = w.p.duration()
            res.append(f"auto_dur={dur:.1f}")
            if not w.p.clips or dur > 31.5:
                bad.append("auto_film")
            w.render_sync()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append("v3 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v3")

    def s_v31():
        """v3.1：硬體自動分工、爆款卡點（速度卡點、色彩重啟）、歌比素材長時素材輪流用。"""
        bad, res = [], []
        w.confirm = lambda t: "歌詞" not in t and "下載" not in t
        try:
            from . import accel, music
            from .tpl2 import PRO, PRO_CATS, build_pro
            from mvmaker.media import probe
            lines = accel.summary_lines()
            res.append(f"workers={accel.export_workers()} ocl={accel._STATE['ocl']}")
            if len(lines) < 3:
                bad.append("accel")
            # accel 的影像運算和 cv2 一樣
            import numpy as np, cv2
            img = (np.random.default_rng(0).random((400, 700, 3)) * 255).astype(np.uint8)
            if not np.array_equal(accel.resize(img, (350, 200)), cv2.resize(img, (350, 200))):
                bad.append("accel_resize")
            if PRO_CATS[0] != "爆款卡點" or sum(1 for t in PRO.values() if t["cat"] == "爆款卡點") < 12:
                bad.append("hot")
            song = next((m for m in w.p.media if m.lower().endswith(".mp3")), None)
            vids = [m for m in w.p.media if m.lower().endswith(".mp4")]
            if song and vids:
                mus = music.analyze(song)
                durs = {v: probe(v)["duration"] for v in vids}
                build_pro(w.p, "速度卡點", vids, song, "", beats=mus.beats, durations=durs, mus=mus)
                n_curve = sum(1 for c in w.p.clips if c.kind == "video" and c.speed_curve)
                md = probe(song)["duration"]
                res.append(f"velocity_curves={n_curve} dur={w.p.duration():.1f}/{md:.1f}")
                if n_curve < 2:
                    bad.append("velocity")
                if md > 8 and w.p.duration() < md - 6:
                    bad.append("fill")
                w.after_edit()
                w.render_sync()
                build_pro(w.p, "色彩重啟卡點", vids, song, "", beats=mus.beats, durations=durs, mus=mus)
                if not any(c.name == "色彩重啟" and c.filter == "黑白" for c in w.p.clips):
                    bad.append("restart")
                w.after_edit()
                w.render_sync()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append("v31 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v31")

    def s_v32():
        """v3.2：爆款範本（13 類、場景引擎、剪同款）。"""
        bad, res = [], []
        w.confirm = lambda t: "歌詞" not in t and "下載" not in t
        try:
            from . import hot, scenes
            from .tpl2 import PRO, build_pro
            from .engine import Engine
            from .model import Project, Clip
            from mvmaker.media import probe
            res.append(f"hot={len(hot.HOT)} cats={len(hot.HOT_CATS)} scenes={len(scenes.SCENES)}")
            if len(hot.HOT) < 60 or len(hot.HOT_CATS) < 13:
                bad.append("count")
            # 範本用到的 LUT、濾鏡、元素、轉場、場景名稱都要存在（打錯字就會默默沒效果）
            from . import color as _c, fx as _fx, elements as _el
            for n_, t_ in hot.HOT.items():
                g_ = t_["grade"]
                if g_.get("lut") and g_["lut"] not in _c.BUILTIN_LUTS:
                    bad.append(f"lut {n_}")
                if g_.get("filter") and g_["filter"] not in _fx.FILTERS:
                    bad.append(f"filter {n_}")
                bad += [f"el {n_}" for e_, _, _ in t_["overlays"] if e_ not in _el.ELEMENTS]
                bad += [f"tr {n_}" for tr_, _ in t_["trans"] if tr_ not in _fx.TRANSITIONS]
                bad += [f"sc {n_}" for s_ in t_["slots"] if isinstance(s_, tuple) and str(s_[0]).startswith("SC:")
                        and s_[0][3:] not in scenes.SCENES]
            imgs = [m for m in w.p.media if m.lower().endswith((".jpg", ".png"))]
            vids = [m for m in w.p.media if m.lower().endswith(".mp4")]
            song = next((m for m in w.p.media if m.lower().endswith(".mp3")), None)
            media = (imgs + vids) or imgs
            # 每個場景都畫得出來（橫式、直式、很小的縮圖）
            for (W_, H_) in ((320, 180), (180, 320), (96, 54)):
                for nm in scenes.SCENES:
                    pp = Project()
                    pp.clips.append(Clip("photo", pp.main_track().id, 0, 4, media[0], scene=nm, scene_media=media,
                                         scene_beat=0.4))
                    e = Engine(pp, W_, H_, 30, preview=True)
                    for t_ in (0.1, 1.9, 3.9):
                        if scenes._FX[nm] is None or e.frame(t_).max() < 10:
                            bad.append(f"scene_black {nm} {W_}x{H_}")
                            break
                    e.close()
            # 每一款都做得出來
            durs = {v: probe(v)["duration"] for v in vids}
            n_ok = 0
            for k, nm in enumerate(hot.HOT):
                pp = Project.new("16:9")
                n = build_pro(pp, nm, media, song if k % 3 == 0 else None, "測試", durations=durs)
                if n <= 0 or pp.duration() < 2:
                    bad.append("build " + nm)
                    continue
                if k % 9 == 0:
                    e = Engine(pp, 320, 180, 30, preview=True)
                    e.frame(min(3.0, pp.duration() / 2))
                    e.close()
                n_ok += 1
            res.append(f"built={n_ok}")
            # 專案存檔：場景素材用相對路徑，讀回來一樣
            pp = Project.new("16:9")
            build_pro(pp, "九宮格卡點", media, None, "")
            base = os.path.dirname(media[0])
            txt = pp.to_json(base)
            import json as _json
            sm = [c for c in _json.loads(txt)["clips"] if c.get("scene") not in (None, "", "無")]
            first = (sm[0].get("scene_media") or ["?"])[0] if sm else "?"
            res.append(f"scene_media0={first[:40]}")
            if os.path.isabs(first) and os.path.dirname(first) == base:
                bad.append("relpath")
            p2 = Project.from_json(txt, base)
            sc = [c for c in p2.clips if c.scene not in ("", "無")]
            if not sc or not all(os.path.exists(m) for m in sc[0].scene_media):
                bad.append("roundtrip")
            # 介面：爆款頁、示範、剪同款
            w.library.show_page("爆款")
            g = w.library.hot_grid
            it = g._items["跨年倒數"]
            g.itemClicked.emit(it)
            hp = w.demo_view.hot_panel
            if not hp.isVisible() or hp.name != "跨年倒數":
                bad.append("panel")
            hp.auto_fill()
            filled = sum(1 for x in hp.slots if x)
            res.append(f"slots={filled}/{len(hp.slots)}")
            if filled < 2:
                bad.append("auto_fill")
            hp.swap(0, 1)
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append("v32 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v32")

    def s_v33():
        """v3.3：場景裡的影片會動、屬性表換場景素材、一鍵更新（只下載有改的檔案）、自動存檔不怕當機。"""
        bad, res = [], []
        try:
            import tempfile, zipfile
            from . import updater, scenes
            from .engine import Engine
            from .model import Project, Clip
            vids = [m for m in w.p.media if m.lower().endswith(".mp4")]
            imgs = [m for m in w.p.media if m.lower().endswith((".jpg", ".png"))]
            if vids:
                pp = Project()
                pp.clips.append(Clip("photo", pp.main_track().id, 0, 4, vids[0], scene="九宮格卡點",
                                     scene_media=vids + imgs, scene_beat=0.3))
                e = Engine(pp, 320, 180, 30, preview=False)
                a = e.frame(3.0).astype(int)
                b = e.frame(3.5).astype(int)
                live = sum(1 for k in e.sources if "|scene|" in k)
                e.close()
                res.append(f"live={live} diff={abs(a - b).mean():.1f}")
                if live < 1:
                    bad.append("live_video")
            # 屬性表：場景素材一列一張，可以換
            c = next((c for c in w.p.clips if c.kind in ("photo", "video")), None)
            if c and imgs:
                w.checkpoint()
                c.scene, c.scene_media = "九宮格卡點", list(imgs[:2])
                w.sel = [c.id]
                w.after_edit()
                w.show_right("props") if hasattr(w, "show_right") else None
                w.refresh_props()
                pt = w.props
                if pt is not None:
                    keys = [r[0] for r in pt.rows]
                    if "scene_m:0" not in keys or "scene_m:new" not in keys:
                        bad.append("scene_rows")
                    i = keys.index("scene_m:new")
                    pt.set_value(i, "value", os.path.basename(imgs[-1]))
                    if len(c.scene_media) != 3:
                        bad.append("scene_add")
                w.undo()
            # 一鍵更新：自己做一個「新版」zip，用假的下載測只抓有改的檔案
            tmp = tempfile.mkdtemp()
            inst = os.path.join(tmp, "inst")
            os.makedirs(os.path.join(inst, "_internal"))
            for n, txt in (("a.txt", "same"), ("_internal/b.txt", "old"), ("c.txt", "same2")):
                open(os.path.join(inst, n), "w").write(txt)
            zp = os.path.join(tmp, "AVStudio_v9.9.9.zip")
            with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("AVStudio/a.txt", "same")
                z.writestr("AVStudio/_internal/b.txt", "new content")
                z.writestr("AVStudio/c.txt", "same2")
                z.writestr("AVStudio/d.txt", "brand new")
            data = open(zp, "rb").read()
            half = len(data) // 2
            parts = {"p0": data[:half], "p1": data[half:]}
            old_get = updater._get
            updater._get = lambda url, rng=None, timeout=60: (parts[url.rsplit("/", 1)[1]][rng[0]:rng[1] + 1]
                                                               if rng else b"")
            try:
                rem = updater.Remote({"version": "9.9.9", "parts": [["p0", half], ["p1", len(data) - half]]})
                ents = updater.central_dir(rem)
                need = updater.plan(ents, inst)
                names = sorted(updater._rel(x["name"]) for x in need)
                st = os.path.join(tmp, "stage")
                updater.download(rem, need, st)
                ok = (names == ["_internal/b.txt", "d.txt"]
                      and open(os.path.join(st, "_internal", "b.txt")).read() == "new content")
                res.append(f"update_need={names}")
                if not ok:
                    bad.append("update")
                ps = updater.apply_script(st, inst, os.getpid())
                if not os.path.exists(ps):
                    bad.append("ps1")
            finally:
                updater._get = old_get
            if not updater.is_newer({"version": "10.0.0"}, "3.3.0") or updater.is_newer({"version": "3.2.9"}, "3.3.0"):
                bad.append("vcompare")
            # 封面圖
            try:
                from .cover import make_cover
                cp = os.path.join(tmp, "封面.jpg")
                if w.p.clips:
                    make_cover(w.p, cp, None, "測試封面")
                    if not os.path.exists(cp) or os.path.getsize(cp) < 5000:
                        bad.append("cover")
            except Exception:
                bad.append("cover " + traceback.format_exc()[-200:])
            # 時間軸節拍點（背景分析好以後才有）
            import time as _tm
            t_end = _tm.time() + 30
            bm = w.timeline.beat_marks()
            while not bm and _tm.time() < t_end and any(c.kind == "audio" and c.dur >= 8 for c in w.p.clips):
                _tm.sleep(0.5)
                bm = w.timeline.beat_marks()
            res.append(f"beats={len(bm)}")
            # 自動存檔：先寫暫存檔再換（寫到一半當機也不會壞）
            sp = os.path.join(tmp, "x.avproj")
            w._safe_write(sp, "1")
            w._safe_write(sp, "2", keep_bak=True)
            if open(sp).read() != "2" or open(sp + ".bak").read() != "1":
                bad.append("safe_write")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append("v33 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v33")

    def s_v34():
        """v3.4：配樂產生器、照片挑選助手、直式場景。"""
        bad, res = [], []
        try:
            import tempfile
            from . import musicgen, scenes
            from .tpl2 import pick_best, smart_analyze
            from .engine import Engine
            from .model import Project, Clip
            tmp = tempfile.mkdtemp()
            for st in musicgen.NAMES:
                out = musicgen.write(st, 12, os.path.join(tmp, f"{len(res)}.wav"), 3)
                from mvmaker.media import probe
                d = probe(out)["duration"]
                res.append(f"{st}:{d:.0f}s")
                if not (11 <= d <= 15):
                    bad.append("music " + st)
            imgs = [m for m in w.p.media if m.lower().endswith((".jpg", ".png"))]
            if len(imgs) >= 3:
                info = smart_analyze(imgs)
                best = pick_best(imgs, info, 2)
                res.append(f"best={len(best)}")
                if len(best) != 2:
                    bad.append("pick_best")
            for nm in scenes.SCENES:          # 直式不出錯、不全黑
                pp = Project.new("9:16")
                pp.clips.append(Clip("photo", pp.main_track().id, 0, 4, imgs[0], scene=nm, scene_media=imgs,
                                     scene_beat=0.4))
                e = Engine(pp, 180, 320, 30, preview=True)
                if e.frame(3.0).max() < 10:
                    bad.append("v_black " + nm)
                e.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append("v34 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v34")

    def s_v36():
        """v3.6：關鍵影格分頁（小時間軸、Excel 表、快慢、一鍵動作）、新場景、剪同款右鍵。"""
        bad, res = [], []
        w.confirm = lambda t: True
        try:
            c = next((c for c in w.p.clips if c.kind in ("photo", "video")), None)
            if c:
                w.sel = [c.id]
                w.after_edit()
                w.show_right("props")
                w.set_prop_tab(3)
                kp = w.kf_panel
                if w.prop_stack.currentWidget() is not kp:
                    bad.append("tab")
                old = list(c.keyframes)
                kp.apply_action("推近")
                n1 = len(c.keyframes)
                w.set_playhead(c.start + c.dur / 2)
                kp.add_here()
                n2 = len(c.keyframes)
                kp.table.set_check(0, "chk", True)
                kp.set_ease("衝過頭再回來")
                eases = [k.get("ease") for k in sorted(c.keyframes, key=lambda k: k["t"])]
                # 表格改數字：第 2 列大小 150%
                kp.table.set_value(1, "scale", "150%")
                sc = sorted(c.keyframes, key=lambda k: k["t"])[1]["scale"]
                bad_val = kp.table.set_value(1, "opacity", "300")      # 超過範圍要擋下來
                kp.delete_checked()
                n3 = len(c.keyframes)
                res.append(f"kf {n1}->{n2}->{n3} ease0={eases[0]} scale={sc}")
                if n1 < 2 or n2 != n1 + 1 or n3 != n2 - 1 or eases[0] != "衝過頭再回來" or abs(sc - 1.5) > 1e-6 or bad_val:
                    bad.append("kf")
                from .model import _ease
                if not (1.0 < max(_ease(f / 20, "衝過頭再回來") for f in range(21)) < 1.2):
                    bad.append("ease_back")
                c.keyframes = old
                w.set_prop_tab(0)
                w.after_edit()
            # v3.7：我的最愛、剪同款預覽、同時輸出其他比例
            from . import fxgrid, demo
            g = w.library.hot_grid
            n0 = next(iter(g._items))
            g._set_fav(n0, True)
            if n0 not in fxgrid.favorites("hot") or not g._items[n0].text().startswith("★"):
                bad.append("fav")
            g._set_fav(n0, False)
            imgs = [m for m in w.p.media if m.lower().endswith((".jpg", ".png"))]
            if imgs:
                demo.MY_MEDIA["九宮格卡點|t"] = imgs[:4]
                p_, t0_, t1_ = demo.build("hotmy", "九宮格卡點|t")
                if not p_.clips or t1_ <= t0_:
                    bad.append("hotmy")
            from .app import ALSO_RATIOS
            if ALSO_RATIOS["直式＋方形都要"] != ["9:16", "1:1"]:
                bad.append("also")
            from . import scenes
            res.append(f"scenes={len(scenes.SCENES)}")
            if len(scenes.SCENES) < 40:
                bad.append("scenes")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append("v36 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v36")

    def s_v371():
        """v3.7.1：我的範本（存、套用）、剪接點對齊拍子。"""
        bad, res = [], []
        w.confirm = lambda t: True
        try:
            import tempfile
            from . import mytpl
            old_env = os.environ.get("LOCALAPPDATA")
            os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
            try:
                imgs = [m for m in w.p.media if m.lower().endswith((".jpg", ".png"))]
                if w.p.clips and imgs:
                    snap = w.p.copy()
                    path, n = mytpl.save(w.p, "測試範本")
                    p2 = mytpl.apply("測試範本", list(reversed(imgs)))
                    res.append(f"mytpl slots={n} clips={len(snap.clips)}->{len(p2.clips)}")
                    if n < 1 or len(p2.clips) != len(snap.clips) or "測試範本" not in mytpl.names():
                        bad.append("mytpl")
                    if any(isinstance(c.path, str) and c.path.startswith("slot:") for c in p2.clips):
                        bad.append("slot_left")
            finally:
                if old_env is None:
                    os.environ.pop("LOCALAPPDATA", None)
                else:
                    os.environ["LOCALAPPDATA"] = old_env
            from . import projtools
            fl = projtools.all_files(w.p)
            errs, warns = projtools.preflight(w.p)
            res.append(f"files={len(fl)} pre={len(errs)}/{len(warns)}")
            if errs:
                bad.append("preflight " + errs[0])
            tmpd = tempfile.mkdtemp()
            pth, n = projtools.pack(w.p, tmpd, "打包測試")
            if not os.path.exists(pth) or n < 1:
                bad.append("pack")
            # 對齊拍子（有音樂時）
            if len(w.timeline.beat_marks()) >= 4:
                w.snap_cuts_to_beats()
                w.undo()
                res.append("snap ok")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append("v371 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v371")

    def s_v40():
        """v3.10：晾衣繩、場記板、收藏卡、火車窗景會動、橫直式都有畫面。"""
        bad, res = [], []
        try:
            from . import scenes, hot
            from .engine import Engine
            res.append(f"scenes={len(scenes.SCENES)} hot={len(hot.HOT)}")
            if len(scenes.SCENES) < 66 or len(hot.HOT) < 105:
                bad.append("count")
            from . import sfx, musicgen
            res.append(f"sfx={len(sfx.SFX)} music={len(musicgen.NAMES)}")
            from . import stickers as _st
            if len(sfx.SFX) < 69 or len(musicgen.NAMES) < 9 or len(_st.STICKERS) < 40:
                bad.append("sfx/music count")
            import numpy as np
            from . import fx as _fx
            from .fx4 import TRANSITIONS4
            A_ = np.zeros((90, 160, 3), np.uint8)
            B_ = np.full((90, 160, 3), 200, np.uint8)
            a_ = np.full((90, 160), 255, np.uint8)
            for tr_ in TRANSITIONS4:
                if tr_ not in _fx.TRANSITIONS:
                    bad.append("tr list " + tr_)
                r0, _a0 = _fx.transition(tr_, (A_, a_), (B_, a_), 0.02, 160, 90)
                r1, _a1 = _fx.transition(tr_, (A_, a_), (B_, a_), 0.98, 160, 90)
                if r0.shape != (90, 160, 3) or r1.mean() < r0.mean() + 50:
                    bad.append("tr " + tr_)
            for n_ in ("小熊", "恐龍", "獎牌", "長大了"):
                if not os.path.getsize(_st.sticker_path(n_)) > 2000:
                    bad.append("sticker " + n_)
            for n_ in ("倒帶", "定格重擊", "煙火", "升級音", "音樂盒", "泡泡破"):
                if not os.path.getsize(sfx.sfx_path(n_)) > 10000:
                    bad.append("sfx " + n_)
            imgs = [m for m in w.p.media if m.lower().endswith((".jpg", ".png"))]
            lost_ = [n_ for n_, t_ in hot.HOT.items() if t_["cat"] not in hot.HOT_CATS]
            if lost_:
                bad.append("cat missing " + ",".join(lost_))
            if "寶貝成長" not in hot.HOT_CATS or len([n_ for n_, t_ in hot.HOT.items() if t_["cat"] == "寶貝成長"]) < 4:
                bad.append("kids cat")
            import tempfile as _tf
            from PIL import Image as _Im
            from .tpl2 import date_labels
            dd_ = _tf.mkdtemp()
            ps_ = []
            for k_, dt_ in enumerate(("2019:05:01 10:00:00", "2021:03:02 10:00:00")):
                im_ = _Im.new("RGB", (32, 32))
                ex_ = im_.getexif()
                ex_[306] = dt_
                ps_.append(os.path.join(dd_, f"{k_}.jpg"))
                im_.save(ps_[-1], exif=ex_)
            from .tpl2 import smile_ends, wants_smile_ends, PRO as _PRO
            inf_ = {"a": {"kind": "photo", "face": (0.5, 0.5), "score": 1}, "b": {"kind": "photo", "face": (0.5, 0.5),
                    "score": 1, "smile": True}, "c": {"kind": "photo", "score": 2}, "d": {"kind": "photo",
                    "face": (0.5, 0.5), "score": 1.2}}
            if smile_ends(list("abcd"), inf_) != ["b", "a", "c", "d"] or not wants_smile_ends(_PRO["泡泡寶貝"]) \
                    or wants_smile_ends(_PRO["長高了"]):
                bad.append("smile_ends")
            from .engine import Engine as _E
            ck_ = Clip("text", "x", 0, 4, text="一二三四")
            ck_.words = [[0.5, 2], [1.5, 4]]
            kc_ = [_E._karaoke_chars(ck_, t_, 4) for t_ in (0.2, 0.9, 1.6, 3.9)]
            if not (kc_[0] == 0 and 0 < kc_[1] < 2 and 2 < kc_[2] < 4 and kc_[3] == 4):
                bad.append(f"karaoke {kc_}")
            from . import export as _ex
            calls_ = []
            real_ = _ex.export_video

            def fake_(*a, **kw):
                calls_.append((a[6] if len(a) > 6 else kw.get("hw"), kw.get("workers")))
                if len(calls_) == 1:
                    raise RuntimeError("測試：第一次失敗")
                return "ok"
            _ex.export_video = fake_
            try:
                r_ = _ex.export_video_safe(None, "", "MP4", "720p", 30, "高", "自動（有顯示卡就用）", 0, 1, log=lambda m: None)
            finally:
                _ex.export_video = real_
            if r_ != "ok" or len(calls_) != 2 or calls_[1][0] != "不使用":
                bad.append(f"export retry {calls_}")
            from .tpl2 import ktv_pairs
            w_ = [{"word": "ab", "start": 0, "end": 1}]
            kp_ = ktv_pairs([{"start": 0, "end": 1, "text": "ab", "words": w_}, {"start": 1.2, "end": 2, "text": "cd", "words": w_},
                             {"start": 9, "end": 10, "text": "ef", "words": w_}])
            if [r_["text"] for r_ in kp_] != ["ab\ncd", "ef"]:
                bad.append("ktv_pairs")
            from .tpl2 import add_countdown
            pc_ = Project()
            if add_countdown(pc_, [{"start": 5, "end": 6, "text": "a"}, {"start": 6.5, "end": 7, "text": "b"},
                                   {"start": 15, "end": 16, "text": "c"}], 0.5) != 2 \
                    or len([c_ for c_ in pc_.clips if c_.name == "KTV 倒數"]) != 8:
                bad.append("countdown")
            from . import subs as _subs
            cs_ = [Clip("text", "s", 0, 1, text=t_) for t_ in ("嗯，今天天氣很好", "我很開心，嗯，真的", "大家好啊")]
            _subs.remove_fillers(cs_)
            if [c_.text for c_ in cs_] != ["今天天氣很好", "我很開心，真的", "大家好啊"]:
                bad.append("fillers " + str([c_.text for c_ in cs_]))
            r_ = _subs.tidy_all(cs_, 22)
            if "斷行" not in r_:
                bad.append("tidy")
            from .places import nearest as _near
            from .tpl2 import fill_places
            if _near(35.68, 139.76) != "東京" or _near(25.03, 121.56) != "台北" or _near(0.0, -30.0) is not None \
                    or fill_places("{places:甲|乙}", ps_) != "甲|乙":
                bad.append("places")
            if date_labels(ps_) != "2019 年|2021 年":
                bad.append("date_labels " + date_labels(ps_))
            for nm in ("晾衣繩", "場記板", "收藏卡", "火車窗景", "泡泡", "蠟筆塗鴉", "身高尺", "獎狀", "生日派對", "玩具積木", "登機證", "行李箱貼紙", "火車票", "底片樣張"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    pp = Project()
                    pp.clips.append(Clip("photo", pp.main_track().id, 0, 4, imgs[0], scene=nm, scene_media=imgs,
                                         scene_beat=0.4))
                    e = Engine(pp, W_, H_, 30, preview=True)
                    try:
                        f1, f2 = e.frame(0.3).astype(int), e.frame(2.2).astype(int)
                    finally:
                        e.close()
                    if f1.max() < 10 or f2.max() < 10 or abs(f1 - f2).mean() < 2:
                        bad.append(f"{nm} {W_}x{H_}")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append("v40 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v40")

    def s_v311():
        """v3.11：歌詞對時間（拍點校正、間奏不掛字）、歌詞 MV 副歌光效、特效加速後畫面正常。"""
        bad = []
        try:
            from .ai_local import snap_lyrics, lyric_ends
            st_, en_ = snap_lyrics([1.05, 3.0, None, 20.0], [2.6, None, None, 22.0], [1.0, 2.0, 3.1, 20.5], 30)
            if st_[0] != 0.88 or en_[0] != 2.93 or en_[1] > 9.0 or st_[2] is not None or en_[3] != 22.0:
                bad.append(f"snap {st_} {en_}")
            segs_ = [{"start": 1.0, "end": 2.0, "text": "你好嗎", "words": [{"start": 1.0, "end": 2.0, "word": "你好嗎"}]},
                     {"start": 10.0, "end": 11.0, "text": "很好", "words": [{"start": 10.0, "end": 11.0, "word": "很好"}]}]
            le_ = lyric_ends(["你好嗎", "很好"], segs_, [1.0, 10.0], 20)
            if not (le_[0] and 2.4 < le_[0] < 2.8 and le_[1] and 11.4 < le_[1] < 11.8):
                bad.append(f"ends {le_}")
            from .app_more import _rows_from_starts
            rr_ = _rows_from_starts(["a", "b"], ([1.0, 10.0], [3.0, 12.0]), 20)
            if not rr_ or rr_[0]["end"] != 3.0:
                bad.append(f"rows {rr_}")
            from .tpl2 import add_mv_glow, PRO
            from .music import Music
            mu_ = Music(sections=[[0, 8, "前奏", 0.1], [8, 20, "副歌", 0.8]], duration=20)
            pg_ = Project()
            tp_ = dict(next(t_ for t_ in PRO.values() if t_.get("lyric")), overlays=[])
            n_ = add_mv_glow(pg_, tp_, ["a.jpg", "b.jpg"], mu_, 0, 20, pg_.add_track("video"))
            names_ = [c_.name for c_ in pg_.clips]
            if n_ != 2 or names_ != ["動態光效", "副歌光效"] or pg_.clips[1].start != 8:
                bad.append(f"glow {names_}")
            if add_mv_glow(Project(), dict(tp_, lyric=False), ["a.mp4"], mu_, 0, 20, pg_.tracks[0]) != 0:
                bad.append("glow video")
            import numpy as np
            from . import fx as _fx
            from .fx2 import noise_field
            if not np.array_equal(noise_field(90, 160, 5), noise_field(90, 160, 5)) or \
                    np.array_equal(noise_field(90, 160, 5), noise_field(90, 160, 6)):
                bad.append("noise")
            im_ = (np.indices((180, 320)).sum(0) % 255).astype(np.uint8)
            im_ = np.dstack([im_, 255 - im_, im_ // 2])
            for n_ in ("半色調網點", "夜視鏡", "復古相機", "老電影", "VHS 錄影帶", "卡通"):
                o_ = _fx.apply_effect(im_, n_, 0.4, 3)
                if o_.shape != im_.shape or o_.dtype != np.uint8 or o_.std() < 5:
                    bad.append("fx " + n_)
            # 8 位元混合 = 原本浮點數算法（誤差 ≤ 1）
            r_ = np.random.default_rng(3)
            for md_ in ("一般", "濾色", "正片疊底", "疊加", "變亮", "加亮", "差異"):
                cv_ = r_.integers(0, 255, (40, 60, 3)).astype(np.uint8)
                tp8_ = r_.integers(0, 255, (40, 60, 3)).astype(np.uint8)
                al_ = np.zeros((40, 60), np.uint8)
                al_[5:30, 10:50] = r_.integers(0, 255, (25, 40))
                ref_ = cv_.astype(np.float32)
                aa_ = (al_.astype(np.float32) * 0.7 / 255)[..., None]
                ref_ = ref_ * (1 - aa_) + np.clip(_fx._blend(ref_, tp8_.astype(np.float32), md_), 0, 255) * aa_
                _fx.composite(cv_, tp8_, al_, md_, 0.7)
                if np.abs(cv_.astype(int) - ref_.astype(int)).max() > 1:
                    bad.append("composite " + md_)
            from . import color as _co
            t64_ = _co._lut64("日落")[0]
            q_ = (im_ >> 2).astype(np.int32)
            if not np.array_equal(_co.apply_lut(im_, "日落"), t64_[q_[..., 2] * 4096 + q_[..., 1] * 64 + q_[..., 0]]):
                bad.append("lut")
            from . import elements as _el
            if not _el.is_soft("散景光斑暖") or _el.is_soft("金粉") or _el.is_soft("光線掃過"):
                bad.append("soft")
            from .engine import Engine as _E2
            pk_ = Project()
            ph_ = [m for m in w.p.media if m.lower().endswith(".jpg")][0]
            ck_ = Clip("photo", pk_.main_track().id, 0, 4, ph_, lut="日落", lut_amount=0.8,
                       keyframes=[{"t": 0, "scale": 1.0}, {"t": 4, "scale": 1.2}])
            pk_.clips.append(ck_)
            e_ = _E2(pk_, 320, 180, 30, preview=False)
            try:
                e_.frame(0.5)
                e_.frame(1.0)
                if ck_.id not in e_._grade_cache:
                    bad.append("grade cache kf")
            finally:
                e_.close()
            from . import cards as _cd
            from .text import TEXT_STYLES as _TS
            if len(_cd.names("祝福賀卡")) < 6 or "祝福賀卡" not in _cd.CATS or len(_TS) < 45:
                bad.append("cards/styles count")
            for n_ in _cd.names("祝福賀卡"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    a_ = _cd.render(n_, 2.5, 5, W_, H_)[..., 3]
                    ys_, xs_ = np.nonzero(a_ > 128)
                    if len(xs_) < 200 or abs((xs_.min() + xs_.max()) / 2 - W_ / 2) > W_ * 0.12:
                        bad.append(f"card {n_} {W_}x{H_}")
            o_ = _el.render("金粉", 1.0, 3, 320, 180)
            m_ = o_[..., 3] > 128
            if o_.shape != (180, 320, 4) or not m_.any() or o_[..., 2][m_].mean() < 40:
                bad.append("glow color")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v311 bad={bad}")
        if bad:
            report.append("FAIL v311")

    def s_v312():
        """v3.12：AI 找出晃動／模糊段落（平順運鏡、人在動不算晃），剪掉並接上來；精彩段分數避開手震。"""
        bad = []
        try:
            import subprocess
            import tempfile
            import numpy as np
            import cv2
            from mvmaker.media import tool
            from mvmaker.autopick import bad_ranges, analyze_video
            rng_ = np.random.default_rng(5)
            base_ = cv2.GaussianBlur(rng_.integers(0, 255, (330, 520, 3)).astype(np.uint8), (0, 0), 2)
            for k_ in range(40):
                cv2.circle(base_, tuple(int(v) for v in rng_.integers(0, 500, 2)), int(rng_.integers(8, 40)),
                           tuple(int(v) for v in rng_.integers(0, 255, 3)), -1)
            vp_ = os.path.join(tempfile.gettempdir(), "av_smoke_shake.mp4")
            pr_ = subprocess.Popen([tool("ffmpeg"), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
                                    "-s", "400x240", "-r", "24", "-i", "-", "-pix_fmt", "yuv420p", vp_],
                                   stdin=subprocess.PIPE)
            for i_ in range(24 * 12):
                t_ = i_ / 24
                dx_, dy_ = 40 + int(t_ * 4), 40                 # 0~4 秒：平順平移（不算晃）
                if 4 <= t_ < 7:
                    dx_, dy_ = 56 + int(rng_.normal(0, 9)), 40 + int(rng_.normal(0, 9))
                dx_, dy_ = max(0, min(118, dx_)), max(0, min(88, dy_))
                f_ = base_[dy_:dy_ + 240, dx_:dx_ + 400].copy()
                cv2.circle(f_, (int(200 + 120 * np.sin(t_ * 3)), 120), 30, (255, 255, 255), -1)   # 畫面裡的東西在動
                if 7 <= t_ < 9:
                    f_ = cv2.GaussianBlur(f_, (0, 0), 7)                                         # 失焦
                pr_.stdin.write(np.ascontiguousarray(f_).tobytes())
            pr_.stdin.close()
            pr_.wait()
            br_ = bad_ranges(vp_)
            ok_ = len(br_) >= 1 and abs(br_[0][0] - 4) <= 0.6 and abs(br_[-1][1] - 9) <= 0.6 and \
                all(not (a_ < 3.5) for a_, b_, _ in br_)
            if not ok_:
                bad.append(f"bad_ranges {br_}")
            sc_, cuts_, dur_ = analyze_video(vp_)
            good_ = np.mean([s_ for t_, s_ in sc_ if t_ < 3.5])
            shaky_ = np.mean([s_ for t_, s_ in sc_ if 4.5 <= t_ < 6.5])
            if not good_ > shaky_ + 0.8:
                bad.append(f"score good={good_:.2f} shaky={shaky_:.2f}")
            # 時間軸剪掉：12 秒影片從 2 秒放、src_in=1 → 剪掉來源 4~9 秒 → 剩 6 秒，後面的照片往前接
            saved_ = w.p
            pp_ = Project()
            mt_ = pp_.main_track().id
            cv_ = Clip("video", mt_, 2, 11, vp_, src_in=1, src_len=12)
            ph_ = Clip("photo", mt_, 13, 3, [m for m in saved_.media if m.lower().endswith(".jpg")][0])
            pp_.clips += [cv_, ph_]
            w.p = pp_
            try:
                n_, rm_ = w.cut_source_ranges({cv_.id: br_})
                vids_ = sorted([c_ for c_ in pp_.clips if c_.kind == "video"], key=lambda c_: c_.start)
                tot_ = sum(c_.dur for c_ in vids_)
                ph2_ = next(c_ for c_ in pp_.clips if c_.kind == "photo")
                if n_ < 1 or abs(tot_ - (11 - rm_)) > 0.05 or abs(ph2_.start - (13 - rm_)) > 0.05 or \
                        len(vids_) != 2 or abs(vids_[1].src_in - br_[-1][1]) > 0.05:
                    bad.append(f"cut n={n_} rm={rm_} tot={tot_} ph={ph2_.start} v={[(c_.start, c_.src_in, c_.dur) for c_ in vids_]}")
            finally:
                w.p = saved_
                w.refresh_all()
            try:
                os.remove(vp_)
            except OSError:
                pass
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        try:
            import numpy as np
            from . import scenes as _scn, hot as _hot
            if len(_scn.SCENES) < 73 or len(_hot.HOT) < 112:
                bad.append(f"count {len(_scn.SCENES)} {len(_hot.HOT)}")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("視訊通話", "雜誌封面", "社群貼文", "新聞快報", "早安圖", "KTV 畫面", "天氣預報"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.2, 2.5, 5.5):
                        cx_ = _scn.Ctx(phs_, W_, H_, lt_, 6, 0.5, _scn.SCENES[n_][1].replace("{title}", "測試"), 3)
                        o_ = _scn._FX[n_](cx_)
                        if o_.shape[:2] != (H_, W_) or o_.std() < 8:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_ in ("社群爆讚", "新聞直擊", "雜誌封面人物", "視訊想你", "早安祝福", "旅遊氣象", "KTV 伴唱帶"):
                if n_ not in _hot.HOT or _hot.HOT[n_]["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
            from . import sfx as _sx
            from .tpl2 import build_pro as _bp
            from . import cards as _cd2
            if len(_cd2.names("祝福賀卡")) < 12 or "中秋節快樂" not in _cd2.CARDS:
                bad.append("cards v313")
            from . import musicgen as _mg
            from .app_more import _style_for
            if len(_mg.NAMES) < 11 or _style_for(_hot.HOT["KTV 伴唱帶"]) != "爵士咖啡":
                bad.append("music styles")
            for st_ in ("爵士咖啡", "夏日海灘"):
                x_ = _mg.generate(st_, 12, 2)
                if not (x_.ndim == 2 and x_.shape[1] == 2 and 0.03 < float(np.sqrt((x_ ** 2).mean())) < 0.6):
                    bad.append("music " + st_)
            if len(_sx.SFX) < 74 or list(_sx.SFX).index("完成打勾") != 73:
                bad.append(f"sfx {len(_sx.SFX)}")
            for n_, want_ in (("新聞直擊", "音效：新聞片頭"), ("雜誌封面人物", "音效：相機連拍")):
                pz_ = Project.new("16:9")
                _bp(pz_, n_, phs_ * 4, None, "測試")
                if want_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx in " + n_)
        except Exception:
            bad.append("exception2 " + traceback.format_exc()[-500:])
        report.append(f"v312 bad={bad}")
        if bad:
            report.append("FAIL v312")

    def s_v313():
        """v3.13：新元素 18 種（直式橫式都畫得出來）、Q / W 刪左右並接上、Ctrl+Shift+B 每軌分割、節慶範本。"""
        bad = []
        try:
            import numpy as np
            from . import elements as _el, hot as _hot
            new_ = ["光圈呼吸", "稜鏡彩虹", "舞台光束", "紅包飄落", "金幣灑落", "雪花冰晶", "銀杏葉", "蝴蝶飛舞", "星星飄落",
                    "聖誕燈串", "跑馬燈框", "燈籠搖擺", "聖誕彩球", "音樂等化器", "定位點脈衝", "對焦框", "漸層流動金色", "波點背景"]
            if len(_el.ELEMENTS) < 123:
                bad.append(f"elements {len(_el.ELEMENTS)}")
            for n_ in new_:
                for (W_, H_) in ((320, 180), (180, 320)):
                    o_ = _el.render(n_, 1.3, 5, W_, H_)
                    if o_.shape != (H_, W_, 4) or o_[..., 3].max() < 60:
                        bad.append(f"el {n_} {W_}x{H_}")
            for n_ in ("新春紅包", "聖誕燈串", "演唱會應援", "聖誕賀卡", "紅包開好運", "新春春聯", "驚喜禮物"):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS or any(o[0] not in _el.ELEMENTS for o in t_["overlays"]):
                    bad.append("hot " + n_)
            # 節慶場景：聖誕卡片、紅包袋開封（直式橫式、各時間點都畫得出來）；建議素材不能有英文標籤
            from . import scenes as _scn
            phs2_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("聖誕卡片", "紅包袋開封", "新春春聯", "禮物開箱"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.8, 1.5, 3.0, 5.8):
                        o_ = _scn._FX[n_](_scn.Ctx(phs2_, W_, H_, lt_, 6, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 8:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_ in _hot.HOT:
                if any(ch_.isascii() and ch_.isalpha() for ch_ in _hot.need_hint(n_).replace("建議素材", "")):
                    bad.append("hint " + n_)
                    break
            # 半透明的框真的是半透明（不是變全黑）
            from PIL import Image as _Im
            im_ = _Im.new("RGBA", (8, 8), (200, 0, 0, 255))
            _scn._dr(im_).rectangle([0, 0, 7, 7], fill=(0, 0, 0, 128))
            if not (90 <= im_.getpixel((3, 3))[0] <= 110):
                bad.append("blend")
            # 語音字幕太長自動切句（照逐字時間、標點），每句最多兩行
            from .subs import split_long as _sl
            from .app_ai import _wrap_sub as _ws
            t_ = "今天我們一家人一起去海邊玩，天氣非常好，大家都很開心，晚上還吃了好吃的海鮮大餐，真是美好的一天"
            ws_ = [{"word": ch_, "start": i_ * 0.2, "end": i_ * 0.2 + 0.18} for i_, ch_ in enumerate(t_)]
            out_ = _sl([{"start": 0, "end": len(t_) * 0.2, "text": t_, "words": ws_}], 11)
            if len(out_) < 3 or any(len(_ws(o["text"], 11)) > 2 or max(len(x) for x in _ws(o["text"], 11)) > 14 for o in out_) \
                    or "".join(o["text"] for o in out_) != t_ or any(o["end"] <= o["start"] for o in out_):
                bad.append(f"split_long {[o['text'] for o in out_]}")
            from .tpl2 import build_pro as _bp3
            pz_ = Project.new("9:16")
            _bp3(pz_, "紅包開好運", phs2_ * 3, None, "測試")
            if "音效：金幣" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx 紅包")
            # Q / W：主軌三段 0~4、4~8、8~12，播放位置 6
            saved_ = w.p
            pp_ = Project()
            mt_ = pp_.main_track().id
            phs_ = [m for m in saved_.media if m.lower().endswith(".jpg")] or [saved_.media[0]]
            a_, b_, c_ = (Clip("photo", mt_, i_ * 4, 4, phs_[0]) for i_ in range(3))
            pp_.clips += [a_, b_, c_]
            w.p = pp_
            mag_ = w.magnetic
            w.magnetic = False
            try:
                w.sel = []
                w.set_playhead(6)
                w.ripple_trim("end")              # 第二段剩 4~6，第三段往前接到 6
                st_ = sorted((round(x.start, 2), round(x.dur, 2)) for x in pp_.clips)
                if st_ != [(0, 4), (4, 2), (6, 4)]:
                    bad.append(f"W {st_}")
                w.set_playhead(5)
                w.ripple_trim("start")            # 第二段 4~5 刪掉，剩 1 秒從 4 開始，第三段到 5
                st_ = sorted((round(x.start, 2), round(x.dur, 2)) for x in pp_.clips)
                if st_ != [(0, 4), (4, 1), (5, 4)] or abs(w.playhead - 4) > 0.01:
                    bad.append(f"Q {st_} ph={w.playhead}")
                tx_ = pp_.add_track("video")
                pp_.clips.append(Clip("photo", tx_.id, 0, 9, phs_[0]))
                w.sel = [a_.id]
                w.set_playhead(2)
                w.split_all_tracks()
                if len(pp_.clips) != 6 or w.sel != [a_.id]:
                    bad.append(f"split all {len(pp_.clips)} {w.sel}")
                w.select([])
                w.set_playhead(4)
                w.select_side(True)
                want_ = {x.id for x in pp_.clips if x.start >= 4 - 1e-3}
                if set(w.sel) != want_ or not want_:
                    bad.append(f"select_side all {len(w.sel)} {len(want_)}")
                w.select([a_.id])
                w.select_side(False)
                want_ = {x.id for x in pp_.clips if x.track == mt_ and x.end <= 4 + 1e-3}
                if set(w.sel) != want_ or not want_:
                    bad.append(f"select_side track {len(w.sel)} {len(want_)}")
            finally:
                w.magnetic = mag_
                w.p = saved_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        try:
            import tempfile
            import datetime as _dt
            import numpy as np
            from . import hot as _hot
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            from PIL import Image as _Im
            from . import autodirector as _ad
            import numpy as np
            if _ad.holiday_of(_dt.datetime(2026, 12, 24)) != "聖誕" or _ad.holiday_of(_dt.datetime(2027, 1, 1)) != "跨年" \
                    or _ad.holiday_of(_dt.datetime(2027, 2, 8)) != "新春" or _ad.holiday_of(_dt.datetime(2026, 7, 1)):
                bad.append("holiday_of")
            td_ = tempfile.mkdtemp()
            ps_ = []
            for i_, d_ in enumerate(["2025:12:24 19:00:00", "2025:12:25 10:00:00", "2025:12:24 20:00:00", "2025:11:02 10:00:00"]):
                im_ = _Im.new("RGB", (64, 48), (200, 30, 30))
                ex_ = im_.getexif()
                ex_[306] = d_
                pth_ = os.path.join(td_, f"x{i_}.jpg")
                im_.save(pth_, exif=ex_)
                ps_.append(pth_)
            pth_ = os.path.join(td_, "noexif.jpg")
            _Im.new("RGB", (64, 48)).save(pth_)
            if _ad.detect_holiday(ps_) != "聖誕" or _ad.detect_holiday(ps_[2:] + [pth_]) != "":
                bad.append("detect_holiday")
            if _ad.pick_template(None, False, "自動（依音樂挑）", {q_: {} for q_ in ps_}, 1) not in _ad.HOLIDAY_TPL["聖誕"]:
                bad.append("pick holiday")
            import shutil
            shutil.rmtree(td_, ignore_errors=True)
            # 節慶貼圖、音效、配樂（貼圖、音效檔名用索引，只能加在最後）
            from . import stickers as _st, sfx as _sx, musicgen as _mg
            from .app_more import _style_for
            from .tpl2 import build_pro as _bp
            if len(_st.STICKERS) < 50 or _st.STICKERS.index("長大了") != 39 or _st.STICKERS.index("聖誕快樂") != 49:
                bad.append(f"stickers {len(_st.STICKERS)}")
            for n_ in _st.STICKERS[40:]:
                im_ = _st._draw(n_)
                al_ = np.array(im_.split()[3])
                ys_, xs_ = np.nonzero(al_ > 30)
                if im_.size != (512, 512) or len(xs_) < 3000 or xs_.min() < 1 or ys_.max() > 510:
                    bad.append("sticker " + n_)
            if list(_sx.SFX).index("完成打勾") != 73 or list(_sx.SFX)[74:76] != ["雪橇鈴鐺", "鞭炮"]:
                bad.append("sfx order")
            for st_ in ("聖誕鈴聲", "新春喜氣"):
                x_ = _mg.generate(st_, 12, 2)
                if not (x_.ndim == 2 and 0.03 < float(np.sqrt((x_ ** 2).mean())) < 0.6) or not np.isfinite(x_).all():
                    bad.append("music " + st_)
            if _style_for(_hot.HOT["新春紅包"]) != "新春喜氣" or _style_for(_hot.HOT["聖誕燈串"]) != "聖誕鈴聲":
                bad.append("style_for")
            for n_, want_ in (("新春紅包", "音效：鞭炮"), ("聖誕燈串", "音效：雪橇鈴鐺")):
                pz_ = Project.new("16:9")
                _bp(pz_, n_, phs_ * 4, None, "測試")
                if want_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx in " + n_)
            # v3.13 元宵：天燈祈福、元宵燈會場景（直式橫式）、配樂「新年倒數」、剪同款預覽用新節日場景真的畫得出來
            from . import scenes as _scn, demo as _dm
            phs2_ = phs_
            for n_ in ("天燈祈福", "元宵燈會"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.9, 2.2, 4.1, 7.5):
                        o_ = _scn._FX[n_](_scn.Ctx(phs2_, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 8:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            x_ = _mg.generate("新年倒數", 30, 3)
            if not (x_.ndim == 2 and 0.03 < float(np.sqrt((x_ ** 2).mean())) < 0.6) or not np.isfinite(x_).all():
                bad.append("music 新年倒數")
            if _style_for(_hot.HOT["跨年倒數"]) != "新年倒數" or _style_for(_hot.HOT["生日快樂"]) != "輕快流行":
                bad.append("style_for 跨年")
            from .engine import Engine as _Eg
            for n_ in ("聖誕賀卡", "紅包開好運", "新春春聯", "驚喜禮物", "天燈許願", "元宵團圓"):
                if _hot.HOT.get(n_, {}).get("cat") not in _hot.HOT_CATS:
                    bad.append("hot cat " + n_)
                    continue
                _dm.MY_MEDIA[n_ + "|t"] = phs2_[:4]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_ or t1_ <= t0_:
                    bad.append("hotmy " + n_)
                    continue
                e_ = _Eg(p_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(sc_[0].start + 1.2)
                    if fr_.shape != (180, 320, 3) or fr_.std() < 8:
                        bad.append("hotmy frame " + n_)
                finally:
                    e_.close()
        except Exception:
            bad.append("exception2 " + traceback.format_exc()[-500:])
        report.append(f"v313 bad={bad}")
        if bad:
            report.append("FAIL v313")

    def s_v314():
        """v3.14：情人節信封、夾娃娃機場景（直式橫式）＋範本與音效、J/K/L、Ctrl+↑↓ 音量。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("愛心信封", "夾娃娃機", "煙火夜空", "畢業紀念冊"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.8, 1.4, 2.0, 2.6, 3.5, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 8:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_, sfx_ in (("情人節告白", "音效：愛心彈出"), ("夾娃娃驚喜", "音效：八位元跳"), ("煙火跨年", "音效：煙火"), ("青春畢業冊", "音效：翻頁")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("9:16")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:4]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                e_ = _Eg(p_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(sc_[0].start + 1.5)
                    if fr_.shape != (180, 320, 3) or fr_.std() < 8:
                        bad.append("hotmy frame " + n_)
                finally:
                    e_.close()
            import numpy as np
            from . import cards as _cd
            for n_ in ("情人節快樂", "元宵節快樂"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    o_ = _cd.render(n_, 2.5, 5.0, W_, H_)
                    if o_.shape != (H_, W_, 4) or o_[..., 3].max() < 200:
                        bad.append(f"card {n_} {W_}x{H_}")
            from . import stickers as _st
            if _st.STICKERS[-4:] != ["玫瑰", "愛心氣球", "情書", "我愛你"] or _st.STICKERS.index("聖誕快樂") != 49:
                bad.append("stickers v314")
            if _st._draw("小熊").getpixel((145, 320))[3] != 255:       # 腮紅不能把臉挖成半透明
                bad.append("sticker blush")
            from . import musicgen as _mg
            from .app_more import _style_for
            x_ = _mg.generate("浪漫情歌", 20, 3)
            if not (x_.ndim == 2 and 0.03 < float(np.sqrt((x_ ** 2).mean())) < 0.6) or not np.isfinite(x_).all():
                bad.append("music 浪漫情歌")
            if _style_for(_hot.HOT["情人節告白"]) != "浪漫情歌" or _style_for(_hot.HOT["夾娃娃驚喜"]) != "可愛童趣":
                bad.append("style_for v314")
            # Ctrl+↑↓ 音量：連按只算一次復原；J 倒退 5 秒
            saved_ = w.p
            pp_ = Project()
            c_ = Clip("video", pp_.main_track().id, 0, 12, [m for m in saved_.media if m.lower().endswith(".mp4")][0])
            pp_.clips.append(c_)
            w.p = pp_
            from .model import History as _Hi
            hist_ = w.hist
            w.hist = _Hi()
            try:
                w.select([c_.id])
                n0_ = len(w.hist.undo_stack)
                w.volume_step(1)
                w.volume_step(1)
                w.volume_step(-1)
                if abs(c_.volume - 1.1) > 1e-6 or len(w.hist.undo_stack) != n0_ + 1:
                    bad.append(f"volume {c_.volume} {len(w.hist.undo_stack) - n0_}")
                w.set_playhead(8)
                w.shuttle(-1)
                if abs(w.playhead - 3) > 0.01:
                    bad.append(f"J {w.playhead}")
                w.shuttle(0)
                if w.playing:
                    bad.append("K")
                sn_ = w.snapping
                w.toggle_snap_key()
                if w.snapping == sn_ or (hasattr(w, "b_snap") and w.b_snap.isChecked() != w.snapping):
                    bad.append("N snap")
                w.toggle_snap_key()
            finally:
                w.hist = hist_
                w.p = saved_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v314 bad={bad}")
        if bad:
            report.append("FAIL v314")

    def s_v315():
        """v3.15：母親節康乃馨、金牌老爸場景（直式橫式）＋範本音效配樂、Alt+Shift+←/→ 交換片段。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("康乃馨花束", "金牌老爸", "中秋賞月", "教室黑板"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.8, 1.4, 2.6, 5.5, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 8:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            from .app_more import _style_for
            for n_, sfx_ in (("母親節花束", "音效：可愛叮咚"), ("金牌老爸", "音效：魔法閃亮"), ("中秋團圓", "音效：鈴聲"), ("謝謝老師", "音效：完成打勾")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                if _style_for(t_) != ("東方古風" if n_ == "中秋團圓" else "溫馨木吉他"):
                    bad.append("style_for " + n_)
                pz_ = Project.new("9:16")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:4]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                e_ = _Eg(p_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(sc_[0].start + 1.5)
                    if fr_.shape != (180, 320, 3) or fr_.std() < 8:
                        bad.append("hotmy frame " + n_)
                finally:
                    e_.close()
            import numpy as np
            from . import cards as _cd
            for (W_, H_) in ((320, 180), (180, 320)):
                o_ = _cd.render("教師節快樂", 2.5, 5.0, W_, H_)
                if o_.shape != (H_, W_, 4) or o_[..., 3].max() < 200:
                    bad.append(f"card 教師節快樂 {W_}x{H_}")
            from . import sfx as _sx
            x_ = _sx.SFX["粉筆寫字"][1]()
            if list(_sx.SFX).index("粉筆寫字") != 76 or not np.isfinite(x_).all() or float(np.abs(x_).max()) < 0.1:
                bad.append("sfx 粉筆寫字")
            import datetime as _dt
            from . import autodirector as _ad
            from .tpl2 import PRO as _PRO
            for d_, h_ in (((2026, 5, 10), "母親節"), ((2026, 5, 7), "母親節"), ((2027, 5, 9), "母親節"), ((2026, 8, 8), "父親節"),
                           ((2026, 9, 25), "中秋"), ((2025, 10, 5), "中秋"), ((2026, 9, 28), "教師節"), ((2026, 2, 14), "情人節"),
                           ((2026, 5, 20), ""), ((2026, 7, 1), "")):
                if _ad.holiday_of(_dt.datetime(*d_, 15, 0)) != h_:
                    bad.append(f"holiday {d_} {_ad.holiday_of(_dt.datetime(*d_, 15, 0))}")
            for h_, ns_ in _ad.HOLIDAY_TPL.items():
                if not any(n_ in _PRO for n_ in ns_):
                    bad.append("HOLIDAY_TPL " + h_)
            # Alt+Shift+← / →：交換片段，空白保留、轉場留在原位、只要一次復原
            saved_ = w.p
            pp_ = Project()
            tid_ = pp_.main_track().id
            a_ = Clip("photo", tid_, 0, 2, phs_[0])
            b_ = Clip("photo", tid_, 2.5, 3, phs_[-1])
            b_.trans = "溶解"
            pp_.clips += [a_, b_]
            w.p = pp_
            from .model import History as _Hi
            hist_ = w.hist
            w.hist = _Hi()
            try:
                w.select([b_.id])
                n0_ = len(w.hist.undo_stack)
                w.swap_neighbor(-1)
                if (abs(b_.start) > 1e-6 or abs(a_.start - 3.5) > 1e-6 or a_.trans != "溶解" or b_.trans != "無"
                        or len(w.hist.undo_stack) != n0_ + 1):
                    bad.append(f"swap {a_.start} {b_.start} {a_.trans}")
                w.swap_neighbor(-1)                       # 已經是第一個：不動
                if abs(b_.start) > 1e-6:
                    bad.append("swap first")
                # Ctrl+T：沒選片段 → 播放位置最近的剪接點加淡入淡出
                w.sel = []
                a_.trans = "無"
                w.set_playhead(3.3)
                w.default_transition()
                if a_.trans != "淡入淡出" or b_.trans != "無":
                    bad.append(f"ctrl+t {a_.trans} {b_.trans}")
            finally:
                w.hist = hist_
                w.p = saved_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v315 bad={bad}")
        if bad:
            report.append("FAIL v315")

    def s_v316():
        """v3.16：囍帖喜宴、毛孩日記、家族樹場景（直式橫式）＋範本音效配樂、Ctrl+Alt+F 聲音淡入淡出。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            from .app_more import _style_for
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("囍帖喜宴", "毛孩日記", "家族樹"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.8, 1.4, 2.6, 5.5, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 8:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            if "家族樹" not in _scn.ONCE:
                bad.append("ONCE 家族樹")
            for n_, sfx_, st_ in (("囍帖喜宴", "音效：掌聲", "浪漫情歌"), ("毛孩日記", "音效：可愛叮咚", "可愛童趣"),
                                  ("我們這一家", "音效：啵", None)):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                if st_ and _style_for(t_) != st_:
                    bad.append(f"style_for {n_} {_style_for(t_)}")
                pz_ = Project.new("9:16")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                e_ = _Eg(p_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(sc_[0].start + 2.5)
                    if fr_.shape != (180, 320, 3) or fr_.std() < 8:
                        bad.append("hotmy frame " + n_)
                finally:
                    e_.close()
            # Ctrl+Alt+F：聲音淡入淡出（再按一次拿掉），一次復原
            saved_ = w.p
            pp_ = Project()
            tid_ = pp_.main_track().id
            vids_ = [m for m in w.p.media if m.lower().endswith((".mp4", ".mov", ".mp3", ".wav", ".m4a"))]
            a_ = Clip("audio" if vids_ and vids_[0].lower().endswith((".mp3", ".wav", ".m4a")) else "video", tid_, 0, 6,
                      vids_[0] if vids_ else phs_[0], src_len=30)
            pp_.clips.append(a_)
            w.p = pp_
            from .model import History as _Hi
            hist_ = w.hist
            w.hist = _Hi()
            try:
                if a_.has_audio():
                    w.select([a_.id])
                    n0_ = len(w.hist.undo_stack)
                    w.audio_fade_toggle()
                    if abs(a_.fade_in - 1.0) > 1e-6 or abs(a_.fade_out - 1.0) > 1e-6 or len(w.hist.undo_stack) != n0_ + 1:
                        bad.append(f"fade on {a_.fade_in} {a_.fade_out}")
                    w.audio_fade_toggle()
                    if a_.fade_in or a_.fade_out:
                        bad.append("fade off")
                else:
                    bad.append("fade: no audio clip")
            finally:
                w.hist = hist_
                w.p = saved_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v316 bad={bad}")
        if bad:
            report.append("FAIL v316")

    def s_v317():
        """v3.17：露營營火、沙灘寫字、櫻花樹下場景（直式橫式）＋範本音效配樂、Ctrl+Shift+↑↓ 片段長短（後面跟著移）。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            from .app_more import _style_for
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("露營營火", "沙灘寫字", "櫻花樹下", "雪花水晶球", "終點衝線", "頒獎台", "新居入厝"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.8, 1.4, 2.6, 5.5, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 8:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            from . import sfx as _sx7
            if list(_sx7.SFX)[77:79] != ["起跑槍", "哨聲"]:
                bad.append("sfx order 起跑槍 哨聲")
            for n_, sfx_, st_ in (("露營夜話", "音效：營火劈啪", "溫馨木吉他"), ("沙灘寫字", "音效：海浪", "夏日海灘"),
                                  ("櫻花季", "音效：鳥叫", None), ("冬日水晶球", "音效：雪橇鈴鐺", "聖誕鈴聲"),
                                  ("運動會衝線", "音效：起跑槍", "熱血搖滾"), ("頒獎典禮", "音效：掌聲", None),
                                  ("喬遷新居", "音效：門鈴", "溫馨木吉他")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                if st_ and _style_for(t_) != st_:
                    bad.append(f"style_for {n_} {_style_for(t_)}")
                pz_ = Project.new("9:16")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                e_ = _Eg(p_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(sc_[0].start + 2.5)
                    if fr_.shape != (180, 320, 3) or fr_.std() < 8:
                        bad.append("hotmy frame " + n_)
                finally:
                    e_.close()
            # Ctrl+Shift+↑↓：片段長短 0.5 秒，後面跟著移；連按一次復原；影片不超過原始長度
            saved_ = w.p
            pp_ = Project()
            tid_ = pp_.main_track().id
            a_ = Clip("photo", tid_, 0, 3, phs_[0])
            b_ = Clip("photo", tid_, 3, 3, phs_[-1])
            v_ = Clip("video", tid_, 6, 4, phs_[0], src_len=5)
            pp_.clips += [a_, b_, v_]
            w.p = pp_
            from .model import History as _Hi
            hist_ = w.hist
            w.hist = _Hi()
            try:
                w.select([a_.id])
                n0_ = len(w.hist.undo_stack)
                w.dur_step(1)
                w.dur_step(1)
                if abs(a_.dur - 4.0) > 1e-6 or abs(b_.start - 4.0) > 1e-6 or abs(v_.start - 7.0) > 1e-6 or len(w.hist.undo_stack) != n0_ + 1:
                    bad.append(f"dur_step + {a_.dur} {b_.start} {v_.start}")
                w.dur_step(-1)
                if abs(a_.dur - 3.5) > 1e-6 or abs(b_.start - 3.5) > 1e-6:
                    bad.append(f"dur_step - {a_.dur} {b_.start}")
                w._dur_step = None
                w.select([v_.id])
                for _ in range(4):
                    w.dur_step(1)
                if v_.dur > 5.0 + 1e-6:
                    bad.append(f"dur_step video over src {v_.dur}")
                # Ctrl+Alt+L：都跟第一個點的一樣長（後面跟著移、影片不超過原始長度）
                b_.dur, b_.start, v_.start, v_.dur, a_.dur = 3, 3.5, 6.5, 2, 3.5
                w.sel = [b_.id, a_.id, v_.id]
                n1_ = len(w.hist.undo_stack)
                w.dur_match()
                if abs(a_.dur - 3.0) > 1e-6 or abs(b_.start - 3.0) > 1e-6 or abs(v_.start - 6.0) > 1e-6 \
                        or abs(v_.dur - 3.0) > 1e-6 or len(w.hist.undo_stack) != n1_ + 1:
                    bad.append(f"dur_match {a_.dur} {b_.start} {v_.start} {v_.dur}")
                b_.dur = 9
                w.sel = [b_.id, v_.id]
                w.dur_match()
                if v_.dur > 5.0 + 1e-6:
                    bad.append(f"dur_match video over src {v_.dur}")
            finally:
                w.hist = hist_
                w.p = saved_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v317 bad={bad}")
        if bad:
            report.append("FAIL v317")

    def s_v3172():
        """v3.17（續）：登山攻頂、夜市場景＋範本音效配樂、鐵捲門音效、懷舊華爾茲（三拍子）、Ctrl+Alt+R 順序倒過來。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, musicgen as _mg, sfx as _sx
            from .tpl2 import build_pro as _bp, PRO as _PRO
            from .engine import Engine as _Eg
            from .app_more import _style_for
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("登山攻頂", "夜市"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.8, 1.4, 2.6, 5.5, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 8:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            from . import fx as _fx7
            import numpy as _np7
            for tn_ in ("鐵捲門", "疊影溶解", "幻燈機換片", "放大鏡穿越"):
                if tn_ not in _fx7.TRANSITIONS:
                    bad.append("transition missing " + tn_)
                    continue
                for (W_, H_) in ((160, 90), (90, 160)):
                    A_ = _np7.full((H_, W_, 3), 40, _np7.uint8)
                    B_ = _np7.full((H_, W_, 3), 200, _np7.uint8)
                    al_ = _np7.full((H_, W_), 255, _np7.uint8)
                    for pp7 in (0.0, 0.3, 0.7, 1.0):
                        r_, a7 = _fx7.transition(tn_, (A_, al_), (B_, al_), pp7, W_, H_)
                        if r_.shape != (H_, W_, 3) or a7.shape != (H_, W_):
                            bad.append(f"transition {tn_} shape")
                    r_, a7 = _fx7.transition(tn_, (A_, al_), (B_, al_), 1.0, W_, H_)
                    if abs(float(r_.mean()) - 200) > 25:
                        bad.append(f"transition {tn_} end {r_.mean():.0f}")
            from . import elements as _el7
            for en_ in ("紙飛機", "熱氣球", "夜市燈泡串"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    o_ = _el7.render(en_, 2.3, 6, W_, H_)
                    if o_.shape != (H_, W_, 4) or o_[..., 3].max() < 200:
                        bad.append(f"element {en_} {W_}x{H_}")
            if list(_sx.SFX)[79:80] != ["鐵捲門"]:
                bad.append("sfx order 鐵捲門")
            if _sx.SFX["鐵捲門"][1]().shape[1] != 2:
                bad.append("sfx 鐵捲門 shape")
            # 懷舊華爾茲：三拍子（一小節 3 拍），長度對
            st_ = _mg.STYLES.get("懷舊華爾茲")
            if not st_ or st_[3] != "waltz":
                bad.append("musicgen waltz missing")
            else:
                a_ = _mg.generate("懷舊華爾茲", 10, 2)
                if a_.ndim != 2 or a_.shape[1] != 2 or abs(a_.shape[0] / _mg.SR - 12.0) > 2.5 or float(abs(a_).max()) < 0.2:
                    bad.append(f"musicgen waltz audio {a_.shape}")
            for n_ in ("阿公阿嬤", "黑白經典"):
                if _style_for(_PRO[n_]) != "懷舊華爾茲":
                    bad.append("style_for " + n_)
            for n_, sfx_, sty_ in (("登頂紀念", "音效：腳步聲", "輕快流行"), ("夜市美食", "音效：鐵捲門", "輕快流行")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                if _style_for(t_) != sty_:
                    bad.append(f"style_for {n_} {_style_for(t_)}")
                pz_ = Project.new("9:16")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                e_ = _Eg(p_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(sc_[0].start + 2.5)
                    if fr_.shape != (180, 320, 3) or fr_.std() < 8:
                        bad.append("hotmy frame " + n_)
                finally:
                    e_.close()
            # Ctrl+Alt+R：連續片段順序倒過來（空白、轉場留在原位、分離的聲音跟著走、一次復原）
            saved_ = w.p
            pp_ = Project()
            tid_ = pp_.main_track().id
            a_ = Clip("photo", tid_, 0, 2, phs_[0])
            b_ = Clip("photo", tid_, 2.5, 3, phs_[-1])
            c_ = Clip("photo", tid_, 5.5, 1, phs_[0])
            d_ = Clip("photo", tid_, 8, 2, phs_[0])
            b_.trans, b_.trans_dur = "淡入淡出", 0.5
            pp_.clips += [a_, b_, c_, d_]
            w.p = pp_
            from .model import History as _Hi
            hist_ = w.hist
            w.hist = _Hi()
            try:
                w.sel = [a_.id, b_.id, c_.id]
                n0_ = len(w.hist.undo_stack)
                w.reverse_order()
                if not (abs(c_.start - 0) < 1e-6 and abs(b_.start - 1.5) < 1e-6 and abs(a_.start - 4.5) < 1e-6
                        and abs(d_.start - 8) < 1e-6 and len(w.hist.undo_stack) == n0_ + 1):
                    bad.append(f"reverse_order {a_.start} {b_.start} {c_.start} {d_.start}")
                if b_.trans != "淡入淡出" or (b_.trans_dur or 0) != 0.5:
                    # 第 2 個位置的轉場留在原位 → 現在在第 2 個位置的是 b_ 本身（3 個倒過來中間不變）
                    bad.append(f"reverse_order trans {b_.trans}")
                w.sel = [c_.id, a_.id]                   # 中間夾著 b_ → 不做
                w.reverse_order()
                if abs(c_.start) > 1e-6 or abs(a_.start - 4.5) > 1e-6:
                    bad.append("reverse_order non-contiguous should refuse")
            finally:
                w.hist = hist_
                w.p = saved_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v3172 bad={bad}")
        if bad:
            report.append("FAIL v3172")

    def s_v3173():
        """v3.17（續 2）：暗房沖洗、雨天窗邊場景＋範本音效配樂、Ctrl+Alt+H 打亂順序。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            from .app_more import _style_for
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("暗房沖洗", "雨天窗邊", "摩天輪"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.9, 1.2, 1.5, 1.9, 3.1, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            from . import elements as _el8
            for (W_, H_) in ((320, 180), (180, 320)):
                o_ = _el8.render("玻璃雨滴", 2.3, 6, W_, H_)
                if o_.shape != (H_, W_, 4) or o_[..., 3].max() < 200:
                    bad.append(f"element 玻璃雨滴 {W_}x{H_}")
            # 暗房：顯影時整張偏紅、開燈後不偏紅
            o_ = _scn._FX["暗房沖洗"](_scn.Ctx(phs_ * 2, 320, 180, 8 / max(1, min(6, len(phs_ * 2))) * 0.3, 8, 0.5, "", 3)).astype(float)
            if not (o_[..., 0].mean() > o_[..., 1].mean() * 2.0):
                bad.append("darkroom not red")
            nd_ = max(1, min(6, len(phs_ * 2)))
            o_ = _scn._FX["暗房沖洗"](_scn.Ctx(phs_ * 2, 320, 180, 8 / nd_ * 0.78, 8, 0.5, "", 3)).astype(float)
            if o_[..., 0].mean() > o_[..., 1].mean() * 1.6:
                bad.append("darkroom lights-on still red")
            for n_, sfx_, sty_ in (("暗房顯影", "音效：點擊", "復古 Lo-fi"), ("雨天窗邊", "音效：雨聲", "感人鋼琴"),
                                   ("摩天輪約會", "音效：魔法閃亮", "浪漫情歌")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                if _style_for(t_) != sty_:
                    bad.append(f"style_for {n_} {_style_for(t_)}")
                if "雨天" not in _hot.need_hint(n_) and n_ == "雨天窗邊":
                    bad.append("need_hint rain")
                pz_ = Project.new("9:16")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                e_ = _Eg(p_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(sc_[0].start + 2.5)
                    if fr_.shape != (180, 320, 3) or fr_.std() < 6:
                        bad.append("hotmy frame " + n_)
                finally:
                    e_.close()
            # Ctrl+Alt+H：打亂順序（一定和原本不同、空白轉場留原位、一次復原、夾著沒選的不做）
            saved_ = w.p
            pp_ = Project()
            tid_ = pp_.main_track().id
            cl_ = [Clip("photo", tid_, k * 2.5, 1 + k * 0.25, phs_[0]) for k in range(4)]
            cl_[1].trans, cl_[1].trans_dur = "淡入淡出", 0.5
            pp_.clips += cl_
            w.p = pp_
            from .model import History as _Hi
            hist_ = w.hist
            w.hist = _Hi()
            try:
                ids0_ = [c_.id for c_ in sorted(cl_, key=lambda c_: c_.start)]
                w.sel = [c_.id for c_ in cl_]
                n0_ = len(w.hist.undo_stack)
                w.shuffle_order()
                now_ = sorted(cl_, key=lambda c_: c_.start)
                if [c_.id for c_ in now_] == ids0_ or len(w.hist.undo_stack) != n0_ + 1:
                    bad.append("shuffle_order same / undo")
                if abs(now_[0].start) > 1e-6 or now_[1].trans != "淡入淡出":
                    bad.append(f"shuffle_order layout {now_[0].start} {now_[1].trans}")
                for a_, b_ in zip(now_, now_[1:]):
                    gap_ = b_.start - a_.end
                    if gap_ < -1e-6:
                        bad.append("shuffle_order overlap")
                if abs(sum(b_.start - a_.end for a_, b_ in zip(now_, now_[1:])) - 3.75) > 1e-3:
                    bad.append("shuffle_order gaps changed")
                st_ = [c_.start for c_ in cl_]
                w.sel = [now_[0].id, now_[2].id]
                w.shuffle_order()
                if [c_.start for c_ in cl_] != st_:
                    bad.append("shuffle_order non-contiguous should refuse")
            finally:
                w.hist = hist_
                w.p = saved_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v3173 bad={bad}")
        if bad:
            report.append("FAIL v3173")

    def s_v3174():
        """v3.17（續 3）：書法卷軸、咖啡拉花、畫布油畫、鋼琴琴譜、露天電影院場景＋範本音效配樂、古典弦樂、Ctrl+Alt+M 照片運鏡。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sfx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            from .app_more import _style_for
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("書法卷軸", "咖啡拉花", "畫布油畫", "鋼琴琴譜", "露天電影院", "手機鎖定畫面", "飛機窗景", "瓶中信"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            from . import elements as _el9, fx as _fx9
            for n_ in ("梅花飄落", "音符飄浮"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    o_ = _el9.render(n_, 2.3, 6, W_, H_)
                    if o_.shape != (H_, W_, 4) or o_[..., 3].max() < 200:
                        bad.append(f"element {n_} {W_}x{H_}")
            for n_ in ("墨水暈開", "漩渦攪拌"):
                if n_ not in _fx9.TRANSITIONS:
                    bad.append("transition " + n_)
            from .text import TEXT_STYLES as _TS, render_text as _rt
            for n_ in ("書法墨字", "咖啡手寫", "銀幕字幕", "琴鍵金字"):
                c_ = Clip("text", "t", 0, 4, text="測試 Test")
                for k_, v_ in _TS.get(n_, {}).items():
                    setattr(c_, k_, v_)
                a_ = _rt(c_, 360) if n_ in _TS else None
                if a_ is None or a_[..., 3].max() < 200 or "font" not in _TS[n_]:
                    bad.append("text style " + n_)
            for n_ in ("毛筆書寫", "倒咖啡", "放映機"):
                a_ = _sfx.SFX[n_][1]()
                if a_.ndim != 2 or a_.shape[0] < 20000 or abs(a_).max() < 0.1:
                    bad.append("sfx " + n_)
            if list(_sfx.SFX).index("鐵捲門") != 79:
                bad.append("sfx order changed")
            from . import musicgen as _mg2
            a_ = _mg2.generate("古典弦樂", 10, 2)
            if "古典弦樂" not in _mg2.NAMES or a_.shape[1] != 2 or abs(a_).max() < 0.3 or abs(a_).max() > 0.9:
                bad.append("musicgen 古典弦樂")
            for n_, sfx_, sty_ in (("墨香書法", "音效：毛筆書寫", "東方古風"), ("咖啡時光", "音效：倒咖啡", "爵士咖啡"),
                                   ("我的畫展", "音效：魔法閃亮", "古典弦樂"),
                                   ("鋼琴演奏會", "音效：翻頁", "古典弦樂"),
                                   ("露天電影院", "音效：放映機", "感人鋼琴"),
                                   ("家人訊息", "音效：通知音", None),
                                   ("靠窗的位子", "音效：開啟", "輕快流行"), ("瓶中信", "音效：啵", None)):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                if sty_ and _style_for(t_) != sty_:
                    bad.append(f"style_for {n_} {_style_for(t_)}")
                if "temple" in _hot.need_hint(n_) or "dessert" in _hot.need_hint(n_):
                    bad.append("need_hint english " + n_)
                pz_ = Project.new("9:16")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                e_ = _Eg(p_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(sc_[0].start + 2.5)
                    if fr_.shape != (180, 320, 3) or fr_.std() < 6:
                        bad.append("hotmy frame " + n_)
                finally:
                    e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Alt+M：照片加運鏡（不同的、已有關鍵影格不動、一次復原、全部都有再按 → 拿掉）
        try:
            from .model import History as _Hi
            saved_ = w.p
            hist_ = w.hist
            pp_ = Project()
            tid_ = pp_.main_track().id
            phs_ = [m for m in saved_.media if m.lower().endswith(".jpg")] or [saved_.media[0]]
            cl_ = [Clip("photo", tid_, k * 3.0, 3.0, phs_[0]) for k in range(4)]
            cl_[2].keyframes = [{"t": 0.0, "ease": "線性", "scale": 1.5}]
            pp_.clips += cl_
            w.p = pp_
            w.hist = _Hi()
            try:
                w.sel = [c_.id for c_ in cl_]
                n0_ = len(w.hist.undo_stack)
                w.auto_motion_toggle()
                if len(w.hist.undo_stack) != n0_ + 1:
                    bad.append("auto_motion undo")
                if cl_[2].keyframes != [{"t": 0.0, "ease": "線性", "scale": 1.5}]:
                    bad.append("auto_motion touched existing keys")
                ks_ = [str(c_.keyframes) for c_ in (cl_[0], cl_[1], cl_[3])]
                if any(not c_.keyframes for c_ in cl_) or len(set(ks_)) != 3:
                    bad.append("auto_motion not varied")
                if any(abs(c_.keyframes[-1]["t"] - c_.dur) > 1e-3 for c_ in (cl_[0], cl_[1], cl_[3])):
                    bad.append("auto_motion last key time")
                conf_ = w.confirm
                w.confirm = lambda t_: True
                try:
                    w.auto_motion_toggle()                              # 全部都有 → 確認後拿掉
                finally:
                    w.confirm = conf_
                if any(c_.keyframes for c_ in cl_):
                    bad.append("auto_motion remove")
            finally:
                w.hist = hist_
                w.p = saved_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("auto_motion exception " + traceback.format_exc()[-400:])
        # Ctrl+Alt+T：轉場套用到全部
        try:
            from .model import History as _Hi
            saved_ = w.p
            hist_ = w.hist
            pp_ = Project()
            tid_ = pp_.main_track().id
            phs_ = [m for m in saved_.media if m.lower().endswith(".jpg")] or [saved_.media[0]]
            cl_ = [Clip("photo", tid_, k * 3.0, 3.0, phs_[0]) for k in range(4)]
            cl_[1].trans, cl_[1].trans_dur = "墨水暈開", 0.8
            pp_.clips += cl_
            w.p = pp_
            w.hist = _Hi()
            try:
                w.sel = [cl_[1].id]
                n0_ = len(w.hist.undo_stack)
                w.transition_to_all()
                if [c_.trans for c_ in cl_[1:]] != ["墨水暈開"] * 3 or len(w.hist.undo_stack) != n0_ + 1:
                    bad.append(f"transition_to_all {[c_.trans for c_ in cl_]}")
                if cl_[0].trans not in ("", "無"):
                    bad.append("transition_to_all first clip")
            finally:
                w.hist = hist_
                w.p = saved_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("transition_to_all exception " + traceback.format_exc()[-400:])
        report.append(f"v3174 bad={bad}")
        if bad:
            report.append("FAIL v3174")

    def s_v318():
        """v3.18：萬花筒、馬賽克翻牌、海底泡泡場景＋範本音效、小魚游過、Ctrl+Alt+O 依拍攝時間排。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sfx, elements as _el
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("萬花筒", "馬賽克翻牌", "海底泡泡"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((320, 180), (180, 320)):
                o_ = _el.render("小魚游過", 2.3, 6, W_, H_)
                if o_.shape != (H_, W_, 4) or o_[..., 3].max() < 200:
                    bad.append(f"element 小魚游過 {W_}x{H_}")
            for n_ in ("咕嚕氣泡", "方塊翻牌"):
                a_ = _sfx.SFX[n_][1]()
                if a_.ndim != 2 or a_.shape[0] < 20000 or abs(a_).max() < 0.1:
                    bad.append("sfx " + n_)
            if list(_sfx.SFX).index("放映機") != 82 or list(_sfx.SFX).index("方塊翻牌") != 84:
                bad.append("sfx order changed")
            for n_, sfx_ in (("萬花筒", "音效：魔法閃亮"), ("馬賽克翻牌", "音效：方塊翻牌"), ("海底泡泡", "音效：咕嚕氣泡")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("9:16")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                e_ = _Eg(p_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(sc_[0].start + 2.5)
                    if fr_.shape != (180, 320, 3) or fr_.std() < 6:
                        bad.append("hotmy frame " + n_)
                finally:
                    e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Alt+O：依拍攝時間排（用檔案時間；只選一個 = 整軌；一次復原）
        try:
            import shutil as _sh, tempfile as _tf
            from .model import History as _Hi
            saved_ = w.p
            hist_ = w.hist
            src_ = ([m for m in saved_.media if m.lower().endswith(".jpg")] or [saved_.media[0]])[0]
            td_ = _tf.mkdtemp(prefix="av_sort_")
            fs_ = []
            for k in range(3):
                f_ = os.path.join(td_, f"s{k}.jpg")
                _sh.copy(src_, f_)
                os.utime(f_, (1_600_000_000 + (3 - k) * 1000,) * 2)   # s0 最新、s2 最舊（EXIF 沒有時用檔案時間）
                fs_.append(f_)
            from .tpl2 import _shot_time as _st
            exif_ = len({_st(f_) for f_ in fs_}) == 1                     # 範例照片有 EXIF 的話三張一樣 → 只檢查不壞
            pp_ = Project()
            tid_ = pp_.main_track().id
            cl_ = [Clip("photo", tid_, k * 3.0, 3.0, fs_[k]) for k in range(3)]
            cl_[1].trans, cl_[1].trans_dur = "淡入淡出", 0.5
            pp_.clips += cl_
            w.p = pp_
            w.hist = _Hi()
            try:
                w.sel = [cl_[0].id]
                n0_ = len(w.hist.undo_stack)
                w.sort_by_time()
                order_ = [c_.path for c_ in sorted(cl_, key=lambda c_: c_.start)]
                if not exif_:
                    if order_ != list(reversed(fs_)) or len(w.hist.undo_stack) != n0_ + 1:
                        bad.append(f"sort_by_time order {order_}")
                    srt_ = sorted(cl_, key=lambda c_: c_.start)
                    if srt_[1].trans != "淡入淡出" or srt_[0].trans not in ("", "無"):
                        bad.append("sort_by_time transitions moved")
                    if [round(c_.start, 3) for c_ in srt_] != [0.0, 3.0, 6.0]:
                        bad.append("sort_by_time starts")
            finally:
                w.hist = hist_
                w.p = saved_
                w.sel = []
                w.refresh_all()
                _sh.rmtree(td_, ignore_errors=True)
        except Exception:
            bad.append("sort_by_time exception " + traceback.format_exc()[-400:])
        report.append(f"v318 bad={bad}")
        if bad:
            report.append("FAIL v318")

    def s_v319():
        """v3.19：熱氣球、捷運站牌、寶寶誕生卡場景＋範本音效、熱氣球噴火／捷運到站、Ctrl+Alt+U 音量統一。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sfx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("熱氣球", "捷運站牌", "寶寶誕生卡"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_ in ("熱氣球噴火", "捷運到站"):
                a_ = _sfx.SFX[n_][1]()
                if a_.ndim != 2 or a_.shape[0] < 20000 or abs(a_).max() < 0.1:
                    bad.append("sfx " + n_)
            if list(_sfx.SFX).index("方塊翻牌") != 84 or list(_sfx.SFX).index("捷運到站") != 86:
                bad.append("sfx order changed")
            for n_, sc_n, sfx_ in (("熱氣球之旅", "熱氣球", "音效：熱氣球噴火"), ("捷運一日遊", "捷運站牌", "音效：捷運到站"),
                                   ("寶寶誕生卡", "寶寶誕生卡", "音效：音樂盒")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("9:16")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                e_ = _Eg(p_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(sc_[0].start + 2.5)
                    if fr_.shape != (180, 320, 3) or fr_.std() < 6:
                        bad.append("hotmy frame " + n_)
                finally:
                    e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Alt+U：同一段聲音、音量 100% 和 25% → 統一後兩段一樣（中間值 50%），一次復原
        try:
            from .model import History as _Hi
            aud_ = [m for m in w.p.media if m.lower().endswith((".mp3", ".wav", ".m4a"))]
            if aud_:
                saved_, hist_ = w.p, w.hist
                pp_ = Project()
                tk_ = [t_ for t_ in pp_.tracks if t_.kind == "audio"]
                tid_ = tk_[0].id if tk_ else pp_.main_track().id
                a1_ = Clip("audio", tid_, 0.0, 6.0, aud_[0])
                a2_ = Clip("audio", tid_, 6.0, 6.0, aud_[0])
                a1_.src_in = a2_.src_in = 2.0
                a2_.volume = 0.25
                pp_.clips += [a1_, a2_]
                w.p, w.hist = pp_, _Hi()
                try:
                    w.sel = [a1_.id, a2_.id]
                    n0_ = len(w.hist.undo_stack)
                    w.loudness_match()
                    if abs(a1_.volume - a2_.volume) > 0.03 or not (0.4 <= a1_.volume <= 0.6):
                        bad.append(f"loudness_match {a1_.volume} {a2_.volume}")
                    if len(w.hist.undo_stack) != n0_ + 1:
                        bad.append("loudness_match undo")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                    w.refresh_all()
        except Exception:
            bad.append("loudness exception " + traceback.format_exc()[-400:])
        report.append(f"v319 bad={bad}")
        if bad:
            report.append("FAIL v319")

    def s_v320():
        """v3.20：公路看板、老爺鐘、回憶收據場景＋範本音效、收據列印／汽車駛過、Ctrl+Alt+E 照片填滿到音樂結束。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sfx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("公路看板", "老爺鐘", "回憶收據"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_ in ("收據列印", "汽車駛過"):
                a_ = _sfx.SFX[n_][1]()
                if a_.ndim != 2 or a_.shape[1] != 2 or a_.shape[0] < 20000 or abs(a_).max() < 0.1:
                    bad.append("sfx " + n_)
            if list(_sfx.SFX).index("捷運到站") != 86 or list(_sfx.SFX).index("汽車駛過") != 88:
                bad.append("sfx order changed")
            for n_, sc_n, sfx_ in (("公路旅行", "公路看板", "音效：汽車駛過"), ("時光老爺鐘", "老爺鐘", "音效：時鐘滴答"),
                                   ("回憶收據", "回憶收據", "音效：收據列印")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("9:16")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                e_ = _Eg(p_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(sc_[0].start + 2.5)
                    if fr_.shape != (180, 320, 3) or fr_.std() < 6:
                        bad.append("hotmy frame " + n_)
                finally:
                    e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Alt+E：三張照片＋影片＋20 秒音樂 → 最後一段剛好在 20 秒結束，影片長度不變，一次復原
        try:
            from .model import History as _Hi
            aud_ = [m for m in w.p.media if m.lower().endswith((".mp3", ".wav", ".m4a"))]
            vid_ = [m for m in w.p.media if m.lower().endswith((".mp4", ".mov"))]
            if aud_:
                saved_, hist_ = w.p, w.hist
                pp_ = Project()
                mt_ = pp_.main_track().id
                at_ = pp_.add_track("audio").id
                cs_ = []
                t0_ = 0.0
                for k_ in range(3):
                    c_ = Clip("photo", mt_, t0_, 3.0, phs_[k_ % len(phs_)])
                    cs_.append(c_)
                    t0_ += 3.0
                if vid_:
                    v_ = Clip("video", mt_, t0_, 2.0, vid_[0])
                    v_.src_len = 10.0
                    cs_.append(v_)
                    t0_ += 2.0
                mu_ = Clip("audio", at_, 0.0, 20.0, aud_[0])
                pp_.clips += cs_ + [mu_]
                w.p, w.hist = pp_, _Hi()
                try:
                    w.sel = [cs_[0].id]
                    n0_ = len(w.hist.undo_stack)
                    w.fit_to_music()
                    last_ = max(x_.end for x_ in cs_)
                    if abs(last_ - 20.0) > 0.02:
                        bad.append(f"fit_to_music end {last_}")
                    if vid_ and abs(cs_[-1].dur - 2.0) > 1e-3:
                        bad.append("fit_to_music video dur changed")
                    if len(w.hist.undo_stack) != n0_ + 1:
                        bad.append("fit_to_music undo")
                    srt_ = sorted(cs_, key=lambda x_: x_.start)
                    if any(abs(b_.start - a_.end) > 1e-3 for a_, b_ in zip(srt_, srt_[1:])):
                        bad.append("fit_to_music gaps")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                    w.refresh_all()
        except Exception:
            bad.append("fit exception " + traceback.format_exc()[-400:])
        report.append(f"v320 bad={bad}")
        if bad:
            report.append("FAIL v320")

    def s_v321():
        """v3.21：美術館展覽、默片字卡、電梯開門場景＋範本音效、電梯到達／鋼琴滑音、Ctrl+Alt+W 找重複照片。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sfx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("美術館展覽", "默片字卡", "電梯開門"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_ in ("電梯到達", "鋼琴滑音"):
                a_ = _sfx.SFX[n_][1]()
                if a_.ndim != 2 or a_.shape[1] != 2 or a_.shape[0] < 20000 or abs(a_).max() < 0.1:
                    bad.append("sfx " + n_)
            if list(_sfx.SFX).index("汽車駛過") != 88 or list(_sfx.SFX).index("鋼琴滑音") != 90:
                bad.append("sfx order changed")
            for n_, sc_n, sfx_ in (("我的美術館", "美術館展覽", "音效：腳步聲"), ("老派默片", "默片字卡", "音效：鋼琴滑音"),
                                   ("步步高升", "電梯開門", "音效：電梯到達")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("9:16")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                e_ = _Eg(p_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(sc_[0].start + 2.5)
                    if fr_.shape != (180, 320, 3) or fr_.std() < 6:
                        bad.append("hotmy frame " + n_)
                finally:
                    e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Alt+W：同一張照片放三次＋另一張 → 選到後面兩次，不選第一次和不同的
        try:
            from .model import History as _Hi
            if len(phs_) >= 2:
                saved_, hist_ = w.p, w.hist
                pp_ = Project()
                mt_ = pp_.main_track().id
                cs_ = [Clip("photo", mt_, k_ * 2.0, 2.0, p_) for k_, p_ in enumerate([phs_[0], phs_[1], phs_[0], phs_[0]])]
                pp_.clips += cs_
                w.p, w.hist = pp_, _Hi()
                try:
                    w.sel = []
                    w.select_duplicates()
                    if sorted(w.sel) != sorted([cs_[2].id, cs_[3].id]):
                        bad.append(f"select_duplicates {len(w.sel)}")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                    w.refresh_all()
        except Exception:
            bad.append("dup exception " + traceback.format_exc()[-400:])
        report.append(f"v321 bad={bad}")
        if bad:
            report.append("FAIL v321")

    def s_v322():
        """v3.22：扭蛋機、球場大螢幕、風箏場景＋範本音效、扭蛋轉動／球場歡呼、配樂 嘻哈節奏。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sfx, musicgen as _mg
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            from .app_more import _style_for as _sf
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("扭蛋機", "球場大螢幕", "風箏"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_ in ("扭蛋轉動", "球場歡呼"):
                a_ = _sfx.SFX[n_][1]()
                if a_.ndim != 2 or a_.shape[1] != 2 or a_.shape[0] < 20000 or abs(a_).max() < 0.1:
                    bad.append("sfx " + n_)
            if list(_sfx.SFX).index("鋼琴滑音") != 90 or list(_sfx.SFX).index("球場歡呼") != 92:
                bad.append("sfx order changed")
            st_ = _mg.generate("嘻哈節奏", 10, 2)
            if st_.ndim != 2 or st_.std() < 0.02:
                bad.append("musicgen 嘻哈節奏")
            if _sf(_hot.HOT["球場大螢幕"]) != "嘻哈節奏" or _sf(_hot.HOT["老派默片"]) != "懷舊華爾茲" \
                    or _sf(_hot.HOT["我的美術館"]) != "古典弦樂":
                bad.append("style_for")
            for n_, sc_n, sfx_ in (("扭蛋驚喜", "扭蛋機", "音效：扭蛋轉動"), ("球場大螢幕", "球場大螢幕", "音效：球場歡呼"),
                                   ("風箏飛揚", "風箏", "音效：風聲")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("9:16")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                e_ = _Eg(p_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(sc_[0].start + 2.5)
                    if fr_.shape != (180, 320, 3) or fr_.std() < 6:
                        bad.append("hotmy frame " + n_)
                finally:
                    e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v322 bad={bad}")
        if bad:
            report.append("FAIL v322")

    def s_v323():
        """v3.23：冰箱門、剪紙窗花、書架翻書場景＋範本音效、磁鐵吸附／剪刀剪紙、Ctrl+Alt+Y 轉場輪流。"""
        bad = []
        try:
            import numpy as np
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sfx, musicgen as _mg
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            from .app_more import _style_for as _sf
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("冰箱門", "剪紙窗花", "書架翻書"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_ in ("磁鐵吸附", "剪刀剪紙"):
                a_ = _sfx.SFX[n_][1]()
                if a_.ndim != 2 or a_.shape[1] != 2 or a_.shape[0] < 10000 or abs(a_).max() < 0.1:
                    bad.append("sfx " + n_)
            for n_, (c_, f_) in _sfx.SFX.items():                  # 每個音效都不能有 NaN（v3.21 電梯到達曾經壞掉）
                a_ = f_()
                if not np.isfinite(a_).all() or abs(a_).max() < 0.05:
                    bad.append("sfx bad " + n_)
            if list(_sfx.SFX).index("球場歡呼") != 92 or list(_sfx.SFX).index("剪刀剪紙") != 94:
                bad.append("sfx order changed")
            from . import autodirector as _ad
            if "新春窗花" not in _ad.HOLIDAY_TPL["新春"]:
                bad.append("holiday 新春窗花")
            if _sf(_hot.HOT["新春窗花"]) != "新春喜氣":
                bad.append("style_for 新春窗花")
            for n_, sc_n, sfx_ in (("冰箱上的回憶", "冰箱門", "音效：磁鐵吸附"), ("新春窗花", "剪紙窗花", "音效：剪刀剪紙"),
                                   ("書架上的故事", "書架翻書", "音效：翻頁")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("9:16")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                e_ = _Eg(p_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(sc_[0].start + 2.5)
                    if fr_.shape != (180, 320, 3) or fr_.std() < 6:
                        bad.append("hotmy frame " + n_)
                finally:
                    e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # 很小的畫面：特效、轉場、元素都不能出錯（縮圖、縮到很小的子母畫面）
        try:
            import numpy as np
            from . import fx as _fx, elements as _el
            for (W_, H_) in ((17, 9), (9, 17)):
                im_ = np.random.default_rng(1).integers(0, 255, (H_, W_, 3), dtype=np.uint8)
                a_ = np.full((H_, W_), 255, np.uint8)
                for n_ in _fx.TRANSITIONS:
                    r_ = _fx.transition(n_, (im_, a_), (im_[::-1].copy(), a_), 0.5, W_, H_)
                    if r_[0].shape[:2] != (H_, W_):
                        bad.append("tiny trans " + n_)
                for n_ in _fx.EFFECTS:
                    if _fx.apply_effect(im_.copy(), n_, 0.5, 2.0).shape != im_.shape:
                        bad.append("tiny effect " + n_)
                for n_ in _el.ELEMENTS:
                    if _el.render(n_, 0.5, 2.0, W_, H_).shape[:2] != (H_, W_):
                        bad.append("tiny element " + n_)
        except Exception:
            bad.append("tiny exception " + traceback.format_exc()[-400:])
        # Ctrl+Alt+Y：每個接點換不同轉場
        try:
            from .model import History as _Hi
            saved_ = w.p
            hist_ = w.hist
            pp_ = Project()
            tid_ = pp_.main_track().id
            phs_ = [m for m in saved_.media if m.lower().endswith(".jpg")] or [saved_.media[0]]
            cl_ = [Clip("photo", tid_, k * 3.0, 3.0, phs_[0]) for k in range(5)]
            pp_.clips += cl_
            w.p = pp_
            w.hist = _Hi()
            try:
                w.sel = [cl_[2].id]
                n0_ = len(w.hist.undo_stack)
                w.transition_mix()
                t1_ = [c_.trans for c_ in cl_[1:]]
                if cl_[0].trans not in ("", "無") or len(set(t1_)) < 3 or len(w.hist.undo_stack) != n0_ + 1:
                    bad.append(f"transition_mix {[c_.trans for c_ in cl_]}")
                if any(a_ == b_ for a_, b_ in zip(t1_, t1_[1:])):
                    bad.append("transition_mix neighbors same")
                w.transition_mix()
                if [c_.trans for c_ in cl_[1:]] == t1_:
                    bad.append("transition_mix second press same")
                if any(c_.trans_dur > 0.61 for c_ in cl_[1:]):
                    bad.append("transition_mix dur")
            finally:
                w.hist = hist_
                w.p = saved_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("transition_mix exception " + traceback.format_exc()[-400:])
        report.append(f"v323 bad={bad}")
        if bad:
            report.append("FAIL v323")

    def s_v324():
        """v3.24：幸運轉盤、百葉窗、地球儀場景＋範本音效、轉盤轉動／拉百葉窗、Ctrl+Alt+X 拿掉轉場。"""
        bad = []
        try:
            import numpy as np
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sfx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            from .app_more import _style_for as _sf
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("幸運轉盤", "百葉窗", "地球儀"):
                for (W_, H_) in ((320, 180), (180, 320), (17, 9)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, "台北|東京|首爾", 3)) if W_ > 72 else None
                        if o_ is not None and (o_.shape[:2] != (H_, W_) or o_.std() < 6):
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_ in ("轉盤轉動", "拉百葉窗"):
                a_ = _sfx.SFX[n_][1]()
                if a_.ndim != 2 or a_.shape[1] != 2 or a_.shape[0] < 10000 or abs(a_).max() < 0.1 or not np.isfinite(a_).all():
                    bad.append("sfx " + n_)
            if list(_sfx.SFX).index("剪刀剪紙") != 94 or list(_sfx.SFX).index("拉百葉窗") != 96:
                bad.append("sfx order changed")
            if _sf(_hot.HOT["環遊世界"]) != "輕快流行" or _sf(_hot.HOT["窗外的風景"]) != "溫馨木吉他":
                bad.append("style_for v324")
            for n_, sc_n, sfx_ in (("幸運大轉盤", "幸運轉盤", "音效：轉盤轉動"), ("窗外的風景", "百葉窗", "音效：拉百葉窗"),
                                   ("環遊世界", "地球儀", "音效：啵")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("9:16")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                for (W_, H_) in ((320, 180), (18, 10)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {n_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Alt+X：拿掉轉場
        try:
            from .model import History as _Hi
            saved_ = w.p
            hist_ = w.hist
            pp_ = Project()
            tid_ = pp_.main_track().id
            phs_ = [m for m in saved_.media if m.lower().endswith(".jpg")] or [saved_.media[0]]
            cl_ = [Clip("photo", tid_, k * 3.0, 3.0, phs_[0]) for k in range(5)]
            pp_.clips += cl_
            w.p = pp_
            w.hist = _Hi()
            try:
                w.sel = [cl_[2].id]
                w.transition_mix()
                n0_ = len(w.hist.undo_stack)
                w.sel = [cl_[1].id, cl_[2].id]
                w.transition_clear()
                if cl_[1].trans != "無" or cl_[2].trans != "無" or cl_[3].trans in ("", "無") or len(w.hist.undo_stack) != n0_ + 1:
                    bad.append(f"transition_clear sel {[c_.trans for c_ in cl_]}")
                w.sel = [cl_[0].id]
                w.transition_clear()
                if any(c_.trans not in ("", "無") for c_ in cl_):
                    bad.append(f"transition_clear track {[c_.trans for c_ in cl_]}")
                n1_ = len(w.hist.undo_stack)
                w.transition_clear()                      # 沒有轉場：不加復原
                if len(w.hist.undo_stack) != n1_:
                    bad.append("transition_clear empty undo")
            finally:
                w.hist = hist_
                w.p = saved_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("transition_clear exception " + traceback.format_exc()[-400:])
        # 小工具函式不能撞名（v3.21 _vignette、v3.22 _capsule、v3.24 _wheel_bg/_globe_bg 都蓋掉過舊的，舊場景就壞了）
        try:
            import ast as _ast
            for mod_ in ("scenes", "elements", "fx", "fx2", "fx3", "fx4", "cards", "stickers", "sfx", "musicgen", "tpl2"):
                fp_ = os.path.join(os.path.dirname(os.path.abspath(__file__)), mod_ + ".py")
                if not os.path.exists(fp_):
                    continue
                tree_ = _ast.parse(open(fp_, encoding="utf-8").read())
                seen_ = {}
                for nd_ in tree_.body:
                    if isinstance(nd_, (_ast.FunctionDef, _ast.ClassDef)):
                        deco_ = bool(nd_.decorator_list) and all(
                            isinstance(d_, _ast.Call) and getattr(d_.func, "id", "") in ("_sc", "_s", "_reg", "_el", "_card", "_st")
                            for d_ in nd_.decorator_list)
                        seen_.setdefault(nd_.name, []).append(deco_)
                for nm_, ds_ in seen_.items():
                    if len(ds_) > 1 and not all(ds_):
                        bad.append(f"duplicate def {mod_}.{nm_}")
        except Exception:
            bad.append("dup check exception " + traceback.format_exc()[-300:])
        report.append(f"v324 bad={bad}")
        if bad:
            report.append("FAIL v324")

    def s_v325():
        """v3.25：氣球照片、時光膠囊場景＋範本音效。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("氣球照片", "時光膠囊"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_, sc_n, sfx_ in (("氣球帶著飛", "氣球照片", "音效：上升嗖"), ("時光膠囊", "時光膠囊", "音效：魔法閃亮")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("16:9")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {n_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v325 bad={bad}")
        if bad:
            report.append("FAIL v325")

    def s_v326():
        """v3.26：電腦桌面、檔案抽屜場景＋範本音效、新音效沒有 NaN。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np6
            for n_ in ("抽屜拉開", "懷舊開機"):
                a_ = _sx.SFX[n_][1]()
                if _np6.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append("sfx bad " + n_)
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("電腦桌面", "檔案抽屜"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_, sc_n, sfx_ in (("懷舊電腦桌面", "電腦桌面", "音效：懷舊開機"), ("回憶抽屜", "檔案抽屜", "音效：抽屜拉開")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("16:9")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {n_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v326 bad={bad}")
        if bad:
            report.append("FAIL v326")

    def s_v327():
        """v3.27：旋轉木馬、彩虹橋場景＋範本音效、新音效沒有 NaN。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np7
            for n_ in ("旋轉木馬", "彩虹滑音"):
                a_ = _sx.SFX[n_][1]()
                if _np7.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append("sfx bad " + n_)
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("旋轉木馬", "彩虹橋"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_, sc_n, sfx_ in (("童年旋轉木馬", "旋轉木馬", "音效：旋轉木馬"), ("彩虹滑梯", "彩虹橋", "音效：彩虹滑音")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("16:9")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {n_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Alt+N：色調統一（三張明暗冷暖不同的圖 → 往中間靠；再按一次拿掉）
        try:
            from .model import History as _Hi
            import tempfile as _tf
            import numpy as _npn
            from PIL import Image as _PI
            td_ = _tf.mkdtemp(prefix="avs_unify_")
            ps_ = []
            for k_, col_ in enumerate(((40, 40, 60), (128, 120, 110), (230, 200, 150), (120, 128, 140))):
                f_ = os.path.join(td_, f"u{k_}.png")
                arr_ = _npn.zeros((90, 160, 3), _npn.uint8) + _npn.array(col_, _npn.uint8)
                arr_[::7] = 255 - arr_[::7]
                _PI.fromarray(arr_).save(f_)
                ps_.append(f_)
            saved_, hist_ = w.p, w.hist
            pp_ = Project()
            tid_ = pp_.main_track().id
            cl_ = [Clip("photo", tid_, k * 3.0, 3.0, ps_[k]) for k in range(4)]
            pp_.clips += cl_
            w.p, w.hist = pp_, _Hi()
            try:
                w.sel = [cl_[1].id]
                w.color_unify()
                if not (cl_[0].brightness > 0.01 and cl_[2].brightness < -0.01 and cl_[2].temperature < -0.01):
                    bad.append(f"color_unify {[(c_.brightness, c_.temperature) for c_ in cl_]}")
                w.color_unify()
                if any(abs(c_.brightness) > 1e-6 or abs(c_.temperature) > 1e-6 for c_ in cl_):
                    bad.append(f"color_unify undo {[(c_.brightness, c_.temperature) for c_ in cl_]}")
            finally:
                w.p, w.hist = saved_, hist_
                w.sel = []
                w.refresh_all()
                import shutil as _sh
                _sh.rmtree(td_, ignore_errors=True)
        except Exception:
            bad.append("color_unify exception " + traceback.format_exc()[-400:])
        report.append(f"v327 bad={bad}")
        if bad:
            report.append("FAIL v327")

    def s_v328():
        """v3.28：望遠鏡、後照鏡場景＋範本音效、新音效沒有 NaN。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np8
            for n_ in ("望遠鏡對焦", "方向燈"):
                a_ = _sx.SFX[n_][1]()
                if _np8.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append("sfx bad " + n_)
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("望遠鏡", "後照鏡"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_, sc_n, sfx_ in (("望遠鏡看你", "望遠鏡", "音效：望遠鏡對焦"), ("後照鏡回憶", "後照鏡", "音效：方向燈")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("16:9")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {n_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v328 bad={bad}")
        if bad:
            report.append("FAIL v328")

    def s_v329():
        """v3.29：拉霸機、書桌檯燈場景＋範本音效、新音效沒有 NaN。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np9
            for n_ in ("拉霸機", "檯燈開關"):
                a_ = _sx.SFX[n_][1]()
                if _np9.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append("sfx bad " + n_)
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("拉霸機", "書桌檯燈"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_, sc_n, sfx_ in (("拉霸機中大獎", "拉霸機", "音效：拉霸機"), ("深夜書桌", "書桌檯燈", "音效：檯燈開關")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("16:9")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {n_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Alt+B：開頭淡入、結尾淡出到黑畫面（再按一次拿掉），並真的畫出黑畫面
        try:
            from .model import History as _Hi
            from .engine import Engine as _Eg9
            saved_, hist_ = w.p, w.hist
            pp_ = Project()
            tid_ = pp_.main_track().id
            phs9_ = [m for m in saved_.media if m.lower().endswith(".jpg")] or [saved_.media[0]]
            cl_ = [Clip("photo", tid_, k * 3.0, 3.0, phs9_[k % len(phs9_)]) for k in range(3)]
            mus_ = [m for m in saved_.media if m.lower().endswith(".mp3")]
            mt_ = next((t_ for t_ in pp_.tracks if t_.name == "音樂"), None)
            if mus_ and mt_:
                cl_.append(Clip("audio", mt_.id, 0, 9.0, mus_[0], name="song.mp3", src_len=20))
            pp_.clips += cl_
            w.p, w.hist = pp_, _Hi()
            try:
                w.bookend_fade()
                if not (cl_[0].anim_in == "淡入" and cl_[2].anim_out == "淡出" and cl_[1].anim_in == "無"):
                    bad.append(f"bookend {[(c_.anim_in, c_.anim_out) for c_ in cl_[:3]]}")
                if mus_ and mt_ and not (cl_[3].fade_in > 0.5 and cl_[3].fade_out > 1.5):
                    bad.append("bookend audio")
                e_ = _Eg9(pp_, 160, 90, 30, False)
                try:
                    f0_, f1_, fm_ = e_.frame(0.02), e_.frame(8.98), e_.frame(4.5)
                    if f0_.mean() > 20 or f1_.mean() > 20 or fm_.mean() < 25:
                        bad.append(f"bookend frames {f0_.mean():.0f} {f1_.mean():.0f} {fm_.mean():.0f}")
                finally:
                    e_.close()
                w.bookend_fade()
                if cl_[0].anim_in != "無" or cl_[2].anim_out != "無" or (mus_ and mt_ and cl_[3].fade_in > 0):
                    bad.append("bookend off")
            finally:
                w.p, w.hist = saved_, hist_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("bookend exception " + traceback.format_exc()[-400:])
        report.append(f"v329 bad={bad}")
        if bad:
            report.append("FAIL v329")

    def s_v330():
        """v3.30：自動販賣機、老電視轉台場景＋範本音效、新音效沒有 NaN。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np30
            for n_ in ("販賣機掉落", "轉台雜訊"):
                a_ = _sx.SFX[n_][1]()
                if _np30.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append("sfx bad " + n_)
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("自動販賣機", "老電視轉台"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_, sc_n, sfx_ in (("販賣機開心", "自動販賣機", "音效：販賣機掉落"), ("老電視頻道", "老電視轉台", "音效：轉台雜訊")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("16:9")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {n_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v330 bad={bad}")
        if bad:
            report.append("FAIL v330")

    def s_v331():
        """v3.31：所有爆款場景在各種比例（含 21:9、4:3、方形）、素材 1/3/7 張、頭尾時間都畫得出來（Pillow 13 座標檢查會讓舊程式出錯）。"""
        bad = []
        try:
            from . import scenes as _scn
            import time as _t31
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            t0_ = _t31.time()
            for n_ in _scn.SCENES:
                f_ = _scn._FX.get(n_)
                if f_ is None:
                    bad.append("no fx " + n_)
                    continue
                for (W_, H_) in ((420, 180), (144, 256), (200, 200), (240, 180)):
                    for nm_ in (1, 3, 7):
                        for lt_ in (0.0, 1.3, 4.6, 7.99):
                            try:
                                o_ = f_(_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                                if o_.shape[:2] != (H_, W_):
                                    bad.append(f"shape {n_} {W_}x{H_}")
                            except Exception as ex_:
                                bad.append(f"{n_} {W_}x{H_} n={nm_} t={lt_} {type(ex_).__name__}: {str(ex_)[:80]}")
                                break
            report.append(f"v331 sweep {len(_scn.SCENES)} scenes {(_t31.time() - t0_):.0f}s")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v331 bad={bad[:12]}")
        if bad:
            report.append("FAIL v331")

    def s_v332():
        """v3.32：滾筒洗衣機、復古打字機場景＋範本音效、新音效沒有 NaN。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np32
            for n_ in ("洗衣機", "打字機"):
                a_ = _sx.SFX[n_][1]()
                if _np32.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append("sfx bad " + n_)
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("滾筒洗衣機", "復古打字機"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_, sc_n, sfx_ in (("洗衣機轉轉", "滾筒洗衣機", "音效：洗衣機"), ("打字機情書", "復古打字機", "音效：打字機")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("16:9")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {n_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v332 bad={bad}")
        if bad:
            report.append("FAIL v332")

    def s_v333():
        """v3.33：烤吐司機、魔術帽場景＋範本音效、新音效沒有 NaN。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np33
            for n_ in ("吐司彈出", "魔術變身"):
                a_ = _sx.SFX[n_][1]()
                if _np33.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append("sfx bad " + n_)
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("烤吐司機", "魔術帽"):
                for (W_, H_) in ((320, 180), (180, 320)):
                    for lt_ in (0.1, 0.5, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_, sc_n, sfx_ in (("早安吐司", "烤吐司機", "音效：吐司彈出"), ("魔術表演", "魔術帽", "音效：魔術變身")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("16:9")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {n_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Alt+P：照片智慧長度（總長度不變、人多細節多的比較長；再按一次回原本）
        try:
            from .model import History as _Hi3
            saved_, hist_ = w.p, w.hist
            pp_ = Project()
            tid_ = pp_.main_track().id
            dp_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            cand_ = sorted(os.path.join(dp_, f) for f in os.listdir(dp_) if f.endswith(".jpg"))[:6] if os.path.isdir(dp_) else []
            phs3_ = cand_ or [m for m in saved_.media if m.lower().endswith(".jpg")]
            cl_ = [Clip("photo", tid_, k * 3.0, 3.0, phs3_[k % len(phs3_)]) for k in range(6)]
            pp_.clips += cl_
            w.p, w.hist = pp_, _Hi3()
            try:
                w.sel = [cl_[0].id]
                w.smart_durations()
                tot_ = sum(c_.dur for c_ in cl_)
                if abs(tot_ - 18.0) > 0.08:
                    bad.append(f"smartdur total {tot_:.2f}")
                if any(abs(cl_[k + 1].start - cl_[k].end) > 0.002 for k in range(5)):
                    bad.append("smartdur gaps")
                if len(set(phs3_[:6])) >= 3 and max(c_.dur for c_ in cl_) - min(c_.dur for c_ in cl_) < 0.1:
                    bad.append(f"smartdur same {[round(c_.dur, 2) for c_ in cl_]}")
                report.append(f"v333 smartdur {[round(c_.dur, 2) for c_ in cl_]}")
                w.sel = [cl_[0].id]
                w.smart_durations()
                if any(abs(c_.dur - 3.0) > 0.02 for c_ in cl_):
                    bad.append(f"smartdur undo {[round(c_.dur, 2) for c_ in cl_]}")
            finally:
                w.p, w.hist = saved_, hist_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("smartdur exception " + traceback.format_exc()[-400:])
        report.append(f"v333 bad={bad}")
        if bad:
            report.append("FAIL v333")

    def s_v334():
        """v3.34：_dr 不透明檢查有記憶（快），但被 putalpha 挖成圓形後要重新判斷；吐司片有快取。"""
        bad = []
        try:
            from . import scenes as _scn
            from PIL import Image as _I34, ImageDraw as _D34
            im_ = _I34.new("RGBA", (64, 40), (10, 20, 30, 255))
            if not (_scn._opaque(im_) and _scn._opaque(im_)):
                bad.append("opaque first")
            mk_ = _I34.new("L", (64, 40), 0)
            _D34.Draw(mk_).ellipse([4, 4, 60, 36], fill=255)
            im_.putalpha(mk_)
            if _scn._opaque(im_):
                bad.append("opaque after putalpha")
            im2_ = im_.copy()
            if _scn._opaque(im2_):
                bad.append("opaque copy")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            x_ = _scn.Ctx(phs_, 320, 180, 1.0, 4, 0.5, "", 3)
            a_, b_ = _scn._tst_slice(x_, 0, 80, 78), _scn._tst_slice(x_, 0, 80, 78)
            if a_ is not b_ or a_.size != (80, 78):
                bad.append("toast cache")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-400:])
        report.append(f"v334 bad={bad}")
        if bad:
            report.append("FAIL v334")

    def s_v335():
        """v3.35：公寓窗燈、投籃機場景＋範本音效、新音效沒有 NaN；Ctrl+Alt+I 彩虹排序。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np35
            for n_ in ("窗燈亮起", "投籃進球"):
                a_ = _sx.SFX[n_][1]()
                if _np35.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append("sfx bad " + n_)
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("公寓窗燈", "投籃機"):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180)):
                    for lt_ in (0.05, 0.3, 0.6, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_, sc_n, sfx_ in (("萬家燈火", "公寓窗燈", "音效：窗燈亮起"), ("投籃高手", "投籃機", "音效：投籃進球")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("16:9")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {n_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Alt+I：彩虹排序（做幾張純色圖：藍、紅、灰、綠、黃 → 紅黃綠藍灰）
        try:
            from .model import History as _Hi35
            from PIL import Image as _I35
            import tempfile as _tf35
            td_ = _tf35.mkdtemp(prefix="av_rb_")
            cols_ = {"blue": (40, 80, 230), "red": (230, 40, 40), "gray": (128, 128, 128), "green": (40, 200, 60), "yellow": (240, 220, 40)}
            paths_ = {}
            for k_, c_ in cols_.items():
                paths_[k_] = os.path.join(td_, k_ + ".png")
                _I35.new("RGB", (64, 48), c_).save(paths_[k_])
            saved_, hist_ = w.p, w.hist
            pp_ = Project()
            tid_ = pp_.main_track().id
            names_ = ["blue", "red", "gray", "green", "yellow"]
            cl_ = [Clip("photo", tid_, k * 2.0, 2.0, paths_[nm_]) for k, nm_ in enumerate(names_)]
            pp_.clips += cl_
            w.p, w.hist = pp_, _Hi35()
            try:
                w.sel = [cl_[0].id]
                w.rainbow_order()
                got_ = [os.path.basename(c_.path)[:-4] for c_ in sorted(cl_, key=lambda c_: c_.start)]
                if got_ != ["red", "yellow", "green", "blue", "gray"]:
                    bad.append(f"rainbow {got_}")
                if any(abs(a_.start - k * 2.0) > 0.002 for k, a_ in enumerate(sorted(cl_, key=lambda c_: c_.start))):
                    bad.append("rainbow gaps")
                report.append(f"v335 rainbow {got_}")
            finally:
                w.p, w.hist = saved_, hist_
                w.sel = []
                w.refresh_all()
                import shutil as _sh35
                _sh35.rmtree(td_, ignore_errors=True)
        except Exception:
            bad.append("rainbow exception " + traceback.format_exc()[-400:])
        report.append(f"v335 bad={bad}")
        if bad:
            report.append("FAIL v335")

    def s_v336():
        """v3.36：公園鞦韆、蒲公英許願場景＋範本音效、新音效沒有 NaN。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np36
            for n_ in ("鞦韆吱呀", "吹蒲公英"):
                a_ = _sx.SFX[n_][1]()
                if _np36.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append("sfx bad " + n_)
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("公園鞦韆", "蒲公英許願"):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180)):
                    for lt_ in (0.0, 0.3, 0.6, 1.2, 1.7, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_, sc_n, sfx_ in (("盪鞦韆", "公園鞦韆", "音效：鞦韆吱呀"), ("蒲公英的願望", "蒲公英許願", "音效：吹蒲公英")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("16:9")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {n_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v336 bad={bad}")
        if bad:
            report.append("FAIL v336")

    def s_v337():
        """v3.37：時光沙漏、螢火蟲瓶場景＋範本音效、新音效沒有 NaN。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np37
            for n_ in ("沙漏流沙", "螢火蟲夜"):
                a_ = _sx.SFX[n_][1]()
                if _np37.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append("sfx bad " + n_)
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("時光沙漏", "螢火蟲瓶"):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180)):
                    for lt_ in (0.0, 0.3, 0.6, 1.2, 1.7, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_, sc_n, sfx_ in (("時光沙漏", "時光沙漏", "音效：沙漏流沙"), ("夏夜螢火蟲", "螢火蟲瓶", "音效：螢火蟲夜")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("16:9")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {n_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v337 bad={bad}")
        if bad:
            report.append("FAIL v337")

    def s_v338():
        """v3.38：溫暖壁爐、堆雪人場景＋範本音效、新音效沒有 NaN。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np38
            for n_ in ("壁爐柴火", "雪球啪"):
                a_ = _sx.SFX[n_][1]()
                if _np38.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append("sfx bad " + n_)
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for n_ in ("溫暖壁爐", "堆雪人"):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180)):
                    for lt_ in (0.0, 0.3, 0.6, 1.2, 1.7, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[n_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[n_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {n_} {W_}x{H_} {lt_}")
            for n_, sc_n, sfx_ in (("溫暖壁爐", "溫暖壁爐", "音效：壁爐柴火"), ("堆雪人", "堆雪人", "音效：雪球啪")):
                t_ = _hot.HOT.get(n_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append("hot " + n_)
                    continue
                pz_ = Project.new("16:9")
                _bp(pz_, n_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx " + n_)
                if sc_n not in [getattr(c_, "scene", "") for c_ in pz_.clips]:
                    bad.append("scene missing " + n_)
                _dm.MY_MEDIA[n_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", n_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy " + n_)
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {n_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v338 bad={bad}")
        if bad:
            report.append("FAIL v338")

    def s_v339():
        """v3.39：聖誕樹吊飾場景＋範本音效、新音效沒有 NaN；Ctrl+Alt+A 轉場配音效（加上、再按拿掉）。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np39
            a_ = _sx.SFX["吊飾叮噹"][1]()
            if _np39.isnan(a_).any() or abs(a_).max() < 0.05:
                bad.append("sfx bad")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200)):
                for lt_ in (0.0, 0.3, 0.6, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                    o_ = _scn._FX["聖誕樹吊飾"](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES["聖誕樹吊飾"][1], 3))
                    if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                        bad.append(f"scene {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("掛滿聖誕樹")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            else:
                pz_ = Project.new("16:9")
                _bp(pz_, "掛滿聖誕樹", phs_ * 3, None, "測試")
                if "音效：吊飾叮噹" not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx in tpl")
                _dm.MY_MEDIA["掛滿聖誕樹|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", "掛滿聖誕樹|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append("hotmy")
                else:
                    for (W_, H_) in ((180, 320), (10, 18)):
                        e_ = _Eg(p_, W_, H_, 30, False)
                        try:
                            fr_ = e_.frame(sc_[0].start + 2.5)
                            if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                                bad.append(f"hotmy frame {W_}")
                        finally:
                            e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Alt+A：轉場配音效
        try:
            from .model import History as _Hi39
            saved_, hist_ = w.p, w.hist
            pp_ = Project()
            tid_ = pp_.main_track().id
            ph_ = ([m for m in saved_.media if m.lower().endswith(".jpg")] or [saved_.media[0]])[0]
            cl_ = [Clip("photo", tid_, k * 2.0, 2.0, ph_) for k in range(5)]
            for c_, tn_ in zip(cl_[1:], ("光速線", "淡入淡出", "左滑入", "無")):
                c_.trans, c_.trans_dur = tn_, 0.5
            pp_.clips += cl_
            w.p, w.hist = pp_, _Hi39()
            try:
                w.sel = [cl_[0].id]
                w.trans_sfx_toggle()
                got_ = sorted((round(c_.start, 2), c_.name) for c_ in pp_.clips if getattr(c_, "auto", "") == "轉場音效")
                if [g_[1] for g_ in got_] != ["音效：咻長", "音效：掃過", "音效：咻短"]:
                    bad.append(f"tsfx {got_}")
                if any(not (k_ * 2.0 - 0.2 <= g_[0] <= k_ * 2.0) for k_, g_ in zip((1, 2, 3), got_)):
                    bad.append(f"tsfx time {got_}")
                ntr_ = len(pp_.tracks)
                w.trans_sfx_toggle()
                if any(getattr(c_, "auto", "") == "轉場音效" for c_ in w.p.clips) or len(w.p.tracks) != ntr_ - 1:
                    bad.append("tsfx remove")
                report.append(f"v339 tsfx {got_}")
            finally:
                w.p, w.hist = saved_, hist_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("tsfx exception " + traceback.format_exc()[-400:])
        report.append(f"v339 bad={bad}")
        if bad:
            report.append("FAIL v339")

    def s_v340():
        """v3.40：薑餅屋／雪橇送禮場景（各種比例、各個時間點）、兩個範本與自動音效、新音效沒有 NaN、節日範本有列進去。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx, autodirector as _ad
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np40
            for sn_ in ("窗簾拉開", "禮物打開"):
                a_ = _sx.SFX[sn_][1]()
                if _np40.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append(f"sfx {sn_}")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for scn_ in ("薑餅屋", "雪橇送禮"):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[scn_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[scn_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {scn_} {W_}x{H_} {lt_}")
            for tn_, sfx_ in (("甜蜜薑餅屋", "音效：窗簾拉開"), ("雪橇送禮物", "音效：禮物打開")):
                t_ = _hot.HOT.get(tn_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append(f"hot {tn_}")
                    continue
                if tn_ not in _ad.HOLIDAY_TPL.get("聖誕", []):
                    bad.append(f"holiday {tn_}")
                pz_ = Project.new("16:9")
                _bp(pz_, tn_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append(f"sfx in tpl {tn_}")
                _dm.MY_MEDIA[tn_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", tn_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append(f"hotmy {tn_}")
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {tn_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v340 bad={bad}")
        if bad:
            report.append("FAIL v340")

    def s_v341():
        """v3.41：跨年水晶球場景（各種比例、各個時間點）、兩個範本與自動音效、新音效沒有 NaN、節日範本有列進去。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx, autodirector as _ad
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np41
            for sn_ in ("跨年歡呼",):
                a_ = _sx.SFX[sn_][1]()
                if _np41.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append(f"sfx {sn_}")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for scn_ in ("跨年水晶球",):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[scn_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[scn_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {scn_} {W_}x{H_} {lt_}")
            for tn_, sfx_ in (("水晶球倒數", "音效：跨年歡呼"),):
                t_ = _hot.HOT.get(tn_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append(f"hot {tn_}")
                    continue
                if tn_ not in _ad.HOLIDAY_TPL.get("跨年", []):
                    bad.append(f"holiday {tn_}")
                pz_ = Project.new("16:9")
                _bp(pz_, tn_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append(f"sfx in tpl {tn_}")
                _dm.MY_MEDIA[tn_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", tn_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append(f"hotmy {tn_}")
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {tn_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v341 bad={bad}")
        if bad:
            report.append("FAIL v341")

    def s_v342():
        """v3.42：冬至湯圓、毛線編織場景（各種比例、各個時間點）、兩個範本與自動音效、新音效沒有 NaN、節日範本有列進去。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx, autodirector as _ad
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np42
            for sn_ in ("湯圓下鍋", "織毛線"):
                a_ = _sx.SFX[sn_][1]()
                if _np42.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append(f"sfx {sn_}")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for scn_ in ("冬至湯圓", "毛線編織"):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[scn_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[scn_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {scn_} {W_}x{H_} {lt_}")
            for tn_, sfx_ in (("冬至湯圓", "音效：湯圓下鍋"), ("暖暖毛線", "音效：織毛線")):
                t_ = _hot.HOT.get(tn_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append(f"hot {tn_}")
                    continue
                from .app_more import _style_for as _sf42
                if _sf42(t_) != "溫馨木吉他":
                    bad.append(f"style {tn_}")
                pz_ = Project.new("16:9")
                _bp(pz_, tn_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append(f"sfx in tpl {tn_}")
                _dm.MY_MEDIA[tn_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", tn_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append(f"hotmy {tn_}")
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {tn_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v342 bad={bad}")
        if bad:
            report.append("FAIL v342")

    def s_v343():
        """v3.43：跳格子、溜冰場、雪地足跡場景（各種比例、各個時間點）、兩個範本與自動音效、新音效沒有 NaN、節日範本有列進去。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx, autodirector as _ad
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np43
            for sn_ in ("丟石子", "冰刀滑行", "踩雪"):
                a_ = _sx.SFX[sn_][1]()
                if _np43.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append(f"sfx {sn_}")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for scn_ in ("跳格子", "溜冰場", "雪地足跡"):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX[scn_](_scn.Ctx(phs_ * 2, W_, H_, lt_, 8, 0.5, _scn.SCENES[scn_][1], 3))
                        if o_.shape[:2] != (H_, W_) or o_.std() < 6:
                            bad.append(f"scene {scn_} {W_}x{H_} {lt_}")
            for tn_, sfx_, st_ in (("跳房子", "音效：丟石子", "可愛童趣"), ("冰上圓舞曲", "音效：冰刀滑行", "輕快流行"), ("雪地腳印", "音效：踩雪", "感人鋼琴")):
                t_ = _hot.HOT.get(tn_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append(f"hot {tn_}")
                    continue
                from .app_more import _style_for as _sf43
                if _sf43(t_) != st_:
                    bad.append(f"style {tn_}")
                pz_ = Project.new("16:9")
                _bp(pz_, tn_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append(f"sfx in tpl {tn_}")
                _dm.MY_MEDIA[tn_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", tn_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append(f"hotmy {tn_}")
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {tn_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Alt+J：一張清楚照片放兩次＋同一張模糊過的 → 只選到模糊的那張
        try:
            from .model import History as _Hi43
            import cv2 as _cv43
            from PIL import Image as _Im43
            src_ = phs_[0]
            arr_ = _cv43.imread(src_)
            if arr_ is not None:
                bp_ = os.path.join(out, "blur_test.jpg")
                _cv43.imwrite(bp_, _cv43.GaussianBlur(arr_, (0, 0), 3 * arr_.shape[1] / 960))
                saved_, hist_ = w.p, w.hist
                pp_ = Project()
                mt_ = pp_.main_track().id
                cs_ = [Clip("photo", mt_, k_ * 2.0, 2.0, p_) for k_, p_ in enumerate([src_, phs_[-1], bp_, src_])]
                pp_.clips += cs_
                w.p, w.hist = pp_, _Hi43()
                try:
                    w.sel = []
                    w.select_blurry()
                    if sorted(w.sel) != [cs_[2].id]:
                        bad.append(f"select_blurry {len(w.sel)}")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                    w.refresh_all()
        except Exception:
            bad.append("blur exception " + traceback.format_exc()[-400:])
        report.append(f"v343 bad={bad}")
        if bad:
            report.append("FAIL v343")

    def s_v344():
        """v3.44：極光之夜場景（各種比例、各個時間點）、範本＋自動音效、新音效沒有 NaN；
        畫面填法「模糊背景」（直式照片放橫式：兩邊是模糊的同一張，不是黑的）＋ Ctrl+Alt+Q 只改比例不合的照片。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            import numpy as _np44
            a_ = _sx.SFX["極光閃爍"][1]()
            if _np44.isnan(a_).any() or abs(a_).max() < 0.05:
                bad.append("sfx 極光閃爍")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for scn_ in ("極光之夜", "聖誕倒數月曆"):
                for nm_ in (1, 3, 7):
                    for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (40, 24)):
                        for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 4.4, 7.9):
                            o_ = _scn._FX[scn_](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES[scn_][1], 3))
                            if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                                bad.append(f"scene {scn_} {nm_} {W_}x{H_} {lt_}")
            from .autodirector import HOLIDAY_TPL as _HT44
            if "聖誕倒數月曆" not in _HT44["聖誕"]:
                bad.append("holiday 聖誕倒數月曆")
            for tn_, sfx_, st_ in (("極光許願", "音效：極光閃爍", "電影史詩"), ("聖誕倒數月曆", "音效：禮物打開", "聖誕鈴聲")):
                t_ = _hot.HOT.get(tn_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append(f"hot {tn_}")
                    continue
                from .app_more import _style_for as _sf44
                if _sf44(t_) != st_:
                    bad.append(f"style {tn_}")
                pz_ = Project.new("16:9")
                _bp(pz_, tn_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append(f"sfx in tpl {tn_}")
                _dm.MY_MEDIA[tn_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", tn_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append(f"hotmy {tn_}")
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {tn_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # 模糊背景：做一張直式照片，放進 16:9 → 左右兩邊不是黑的；Ctrl+Alt+Q 只改直式那張，再按改回填滿
        try:
            from .model import History as _Hi44
            from .engine import Engine as _Eg44
            from PIL import Image as _Im44
            import numpy as _np44b
            src_ = next((m for m in w.p.media if m.lower().endswith(".jpg")), None)
            if src_:
                im_ = _Im44.open(src_).convert("RGB")
                pw_, ph_ = im_.size
                tall_ = os.path.join(out, "tall_test.jpg")
                im_.crop((pw_ // 2 - ph_ // 3, 0, pw_ // 2 + ph_ // 3, ph_)).save(tall_)
                pp_ = Project.new("16:9")
                mt_ = pp_.main_track().id
                ca_ = Clip("photo", mt_, 0.0, 2.0, tall_, fit="模糊背景")
                pp_.clips.append(ca_)
                e_ = _Eg44(pp_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(1.0)
                finally:
                    e_.close()
                side_ = fr_[:, :40].astype(_np44b.float32)
                if side_.mean() < 12 or fr_.shape != (180, 320, 3):
                    bad.append(f"blur fill side {side_.mean():.1f}")
                ca_.fit = "填滿"
                cb_ = Clip("photo", mt_, 2.0, 2.0, src_ if _Im44.open(src_).size[0] > _Im44.open(src_).size[1] * 1.5 else tall_)
                pp_.clips.append(cb_)
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pp_, _Hi44()
                try:
                    w.sel = []
                    w.blur_fill_toggle()
                    exp_ = "模糊背景"
                    if ca_.fit != exp_:
                        bad.append(f"blur_fill_toggle {ca_.fit}")
                    if cb_.path == src_ and cb_.fit != "填滿":
                        bad.append("blur_fill_toggle 橫的也改了")
                    w.blur_fill_toggle()
                    if ca_.fit != "填滿":
                        bad.append(f"blur_fill_toggle off {ca_.fit}")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                    w.refresh_all()
        except Exception:
            bad.append("blurfill exception " + traceback.format_exc()[-400:])
        # Ctrl+Alt+Z：兩張同一天東京＋一張台北＋一張沒 EXIF → 2 個小字（同一天同地點只寫一次），再按拿掉
        try:
            from .model import History as _Hi44z
            from PIL import Image as _Im44z
            from PIL.TiffImagePlugin import IFDRational as _R44
            fs_ = []
            for k_, (dt_, lat_, lon_) in enumerate((("2024:07:15 10:00:00", 35.68, 139.69), ("2024:07:15 12:00:00", 35.68, 139.69),
                                                    ("2024:08:02 09:00:00", 25.04, 121.56), (None, None, None))):
                im_ = _Im44z.new("RGB", (320, 240), (60 + k_ * 40, 90, 140))
                ex_ = _Im44z.Exif()
                if dt_:
                    ex_[306] = dt_
                    ex_[0x8825] = {1: "N", 2: (_R44(int(lat_)), _R44(int(round(lat_ % 1 * 60))), _R44(0)),
                                   3: "E", 4: (_R44(int(lon_)), _R44(int(round(lon_ % 1 * 60))), _R44(0))}
                f_ = os.path.join(out, f"gps_{k_}.jpg")
                im_.save(f_, exif=ex_)
                fs_.append(f_)
            pp_ = Project.new("16:9")
            mt_ = pp_.main_track().id
            pp_.clips += [Clip("photo", mt_, k_ * 2.0, 2.0, f_) for k_, f_ in enumerate(fs_)]
            saved_, hist_ = w.p, w.hist
            w.p, w.hist = pp_, _Hi44z()
            try:
                w.sel = []
                w.date_place_toggle()
                tx_ = sorted([c_ for c_ in pp_.clips if getattr(c_, "auto", "") == "日期地點"], key=lambda c_: c_.start)
                if [c_.text for c_ in tx_] != ["7 月 15 日  ·  東京", "8 月 2 日  ·  台北"]:
                    bad.append(f"date_place {[c_.text for c_ in tx_]}")
                if tx_ and not (tx_[0].start < 0.5 and tx_[1].start > 3.9):
                    bad.append(f"date_place time {tx_[0].start} {tx_[1].start}")
                from .engine import Engine as _Eg44z
                e_ = _Eg44z(pp_, 320, 180, 30, False)
                try:
                    fr_ = e_.frame(1.5)
                    if fr_[:40].std() < 3:
                        bad.append("date_place not drawn")
                finally:
                    e_.close()
                w.date_place_toggle()
                if any(getattr(c_, "auto", "") == "日期地點" for c_ in pp_.clips) or any(t_.name == "日期地點" for t_ in pp_.tracks):
                    bad.append("date_place off")
            finally:
                w.p, w.hist = saved_, hist_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("date_place exception " + traceback.format_exc()[-400:])
        report.append(f"v344 bad={bad}")
        if bad:
            report.append("FAIL v344")

    def s_v345():
        """v3.45：聖誕襪、許願池場景（各種比例、張數、時間點）、範本＋自動音效、新音效沒有 NaN、配樂風格、聖誕節日推薦。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            from .app_more import _style_for as _sf45
            from .autodirector import HOLIDAY_TPL as _HT45
            import numpy as _np45
            for nm_ in ("硬幣許願", "襪子驚喜", "條碼嗶"):
                a_ = _sx.SFX[nm_][1]()
                if _np45.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append(f"sfx {nm_}")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for scn_ in ("聖誕襪", "許願池", "超市結帳"):
                for nm_ in (1, 3, 7):
                    for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (40, 24)):
                        for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 4.4, 7.9):
                            o_ = _scn._FX[scn_](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES[scn_][1], 3))
                            if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                                bad.append(f"scene {scn_} {nm_} {W_}x{H_} {lt_}")
            if "聖誕襪驚喜" not in _HT45["聖誕"]:
                bad.append("holiday 聖誕襪驚喜")
            for tn_, sfx_, st_ in (("聖誕襪驚喜", "音效：襪子驚喜", "聖誕鈴聲"), ("許願池", "音效：硬幣許願", "感人鋼琴"),
                                   ("結帳嗶一下", "音效：條碼嗶", "輕快流行")):
                t_ = _hot.HOT.get(tn_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append(f"hot {tn_}")
                    continue
                if _sf45(t_) != st_:
                    bad.append(f"style {tn_} {_sf45(t_)}")
                pz_ = Project.new("16:9")
                _bp(pz_, tn_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append(f"sfx in tpl {tn_}")
                _dm.MY_MEDIA[tn_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", tn_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append(f"hotmy {tn_}")
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {tn_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Shift+F：直式人像照片放 16:9 → 原本切到頭，對準人臉後裁掉下面；再按改回置中
        try:
            from .model import History as _Hi45
            bride_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos", "p_bride_1.jpg")
            if os.path.exists(bride_):
                pp_ = Project.new("16:9")
                mt_ = pp_.main_track().id
                cf_ = Clip("photo", mt_, 0.0, 2.0, bride_)
                cg_ = Clip("photo", mt_, 2.0, 2.0, bride_, crop_l=0.1)          # 手動裁過的不動
                pp_.clips += [cf_, cg_]
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pp_, _Hi45()
                try:
                    w.sel = []
                    w.face_crop_toggle()
                    if not (cf_.crop_b > 0.3 and cf_.crop_t == 0):
                        bad.append(f"face_crop {cf_.crop_t} {cf_.crop_b}")
                    if (cg_.crop_l, cg_.crop_b) != (0.1, 0.0):
                        bad.append("face_crop 改到手動裁切")
                    w.face_crop_toggle()
                    if cf_.crop_b or cf_.crop_t:
                        bad.append("face_crop off")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                    w.refresh_all()
            from .app_edit import EditActions as _EA45
            if _EA45._face_crop_for((0.4, 0.0, 0.6, 0.3), 0.75, 16 / 9) is None or _EA45._face_crop_for((0.4, 0.4, 0.6, 0.6), 1.0, 1.0) is not None:
                bad.append("face_crop_for")
        except Exception:
            bad.append("facecrop exception " + traceback.format_exc()[-400:])
        report.append(f"v345 bad={bad}")
        if bad:
            report.append("FAIL v345")

    def s_v346():
        """v3.46：郵筒寄信、野餐時光場景（各種比例、張數、時間點）、範本＋自動音效、新音效、配樂風格；Ctrl+Shift+K 長影片只留精華。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            from .app_more import _style_for as _sf46
            import numpy as _np46
            for nm_ in ("郵戳蓋章", "照片輕放", "纜車進站", "刮刮樂", "拍立得出片"):
                a_ = _sx.SFX[nm_][1]()
                if _np46.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append(f"sfx {nm_}")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for scn_ in ("郵筒寄信", "野餐時光", "空中纜車", "刮刮樂", "拍立得顯影"):
                for nm_ in (1, 3, 7):
                    for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (40, 24)):
                        for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 4.4, 7.9):
                            o_ = _scn._FX[scn_](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES[scn_][1], 3))
                            if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                                bad.append(f"scene {scn_} {nm_} {W_}x{H_} {lt_}")
            for tn_, sfx_, st_ in (("寄一張明信片", "音效：郵戳蓋章", "溫馨木吉他"), ("野餐時光", "音效：照片輕放", "巴薩諾瓦"),
                                   ("空中纜車", "音效：纜車進站", "輕快流行"), ("幸運刮刮樂", "音效：刮刮樂", "新春喜氣"),
                                   ("拍立得顯影", "音效：拍立得出片", "復古 Lo-fi")):
                t_ = _hot.HOT.get(tn_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append(f"hot {tn_}")
                    continue
                if _sf46(t_) != st_:
                    bad.append(f"style {tn_} {_sf46(t_)}")
                pz_ = Project.new("16:9")
                _bp(pz_, tn_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append(f"sfx in tpl {tn_}")
                _dm.MY_MEDIA[tn_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", tn_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append(f"hotmy {tn_}")
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {tn_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Shift+K：找最好的一段（_best_part）、套用後只剩 6 秒、後面接上、再按改回
        try:
            from .app_edit import EditActions as _EA46
            from .model import History as _Hi46
            sc46 = [(t_ / 2, 0.2) for t_ in range(40)]
            sc46[20:26] = [(t_ / 2, 0.9) for t_ in range(20, 26)]          # 10~13 秒最好
            b46 = _EA46._best_part(sc46, [], 0.0, 20.0, 3.0)
            if b46 is None or not (9.5 <= b46 <= 10.5):
                bad.append(f"best_part {b46}")
            bc46 = _EA46._best_part(sc46, [11.5], 0.0, 20.0, 3.0)
            if bc46 is None or 8.8 < bc46 < 11.2:
                bad.append("best_part cut")
            if _EA46._best_part(sc46, [], 0.0, 3.0, 3.0) is not None:
                bad.append("best_part short")
            vid46 = os.path.join(demo, "clip1.mp4")
            if os.path.exists(vid46):
                pp_ = Project.new("16:9")
                mt_ = pp_.main_track().id
                cv_ = Clip("video", mt_, 0.0, 14.0, vid46, src_in=0.5, src_len=15)
                cn_ = Clip("photo", mt_, 14.0, 3.0, phs_[0])
                cs_ = Clip("video", mt_, 17.0, 4.0, vid46, src_len=15)        # 短的不動
                pp_.clips += [cv_, cn_, cs_]
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pp_, _Hi46()
                try:
                    w.sel = []
                    n46 = w.apply_highlights({cv_.id: 5.0, cs_.id: 1.0})
                    if n46 != 1 or abs(cv_.dur - 6.0) > 1e-6 or abs(cv_.src_in - 5.0) > 1e-6 or abs(cn_.start - 6.0) > 1e-6 \
                            or cs_.dur != 4.0:
                        bad.append(f"highlight apply {n46} {cv_.dur} {cv_.src_in} {cn_.start}")
                    w.highlight_trim_toggle()                                  # 再按 → 改回
                    if abs(cv_.dur - 14.0) > 1e-6 or abs(cv_.src_in - 0.5) > 1e-6 or abs(cn_.start - 14.0) > 1e-6:
                        bad.append(f"highlight undo {cv_.dur} {cv_.src_in} {cn_.start}")
                    from mvmaker.autopick import analyze_video as _av46
                    scd_, cud_, _d46 = _av46(vid46)
                    st46 = _EA46._best_part(scd_, cud_, 0.5, 14.5, 6.0)
                    if st46 is None or not (0.5 <= st46 <= 8.5):
                        bad.append(f"best_part real {st46}")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                    w.refresh_all()
        except Exception:
            bad.append("highlight exception " + traceback.format_exc()[-400:])
        # Ctrl+Shift+P：推近人臉（放大後人臉往中間、不露黑邊；再按拿掉）
        try:
            from .app_edit import EditActions as _EA46p
            from .model import History as _Hi46p
            k46 = _EA46p._face_push_keys((0.6, 0.2, 0.8, 0.45), 1600, 900, (0, 0, 0, 0), 640, 360, 4.0)
            if not k46 or not (k46[1]["scale"] > 1.1 and k46[1]["x"] < 0 and abs(k46[1]["x"]) <= (k46[1]["scale"] - 1) / 2 + 1e-6):
                bad.append(f"face_push_keys {k46}")
            if _EA46p._face_push_keys((0.4, -0.5, 0.6, -0.1), 900, 1600, (0, 0, 0, 0), 640, 360, 4.0) is not None:
                bad.append("face_push out of frame")
            pp_ = Project.new("9:16")
            mt_ = pp_.main_track().id
            fz_ = [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos", n_)
                   for n_ in ("p_fashion_4.jpg", "p_bride_1.jpg")]
            c1_ = Clip("photo", mt_, 0.0, 3.0, fz_[0] if os.path.exists(fz_[0]) else phs_[0])
            c2_ = Clip("photo", mt_, 3.0, 3.0, phs_[0])
            c3_ = Clip("photo", mt_, 6.0, 3.0, phs_[0], keyframes=[dict(t=0, scale=2.0)])     # 有關鍵影格的不動
            pp_.clips += [c1_, c2_, c3_]
            saved_, hist_ = w.p, w.hist
            w.p, w.hist = pp_, _Hi46p()
            try:
                w.sel = []
                w.face_push_toggle()
                if len(c1_.keyframes) != 2 or len(c2_.keyframes) != 2 or c3_.keyframes != [dict(t=0, scale=2.0)]:
                    bad.append(f"face_push apply {c1_.keyframes} {c3_.keyframes}")
                if os.path.exists(fz_[0]) and abs(c1_.keyframes[1]["x"]) + abs(c1_.keyframes[1]["y"]) < 0.01:
                    bad.append(f"face_push no pan {c1_.keyframes}")
                from .engine import Engine as _Eg46p
                e_ = _Eg46p(pp_, 180, 320, 30, False)
                try:
                    fr_ = e_.frame(2.9)
                    if fr_[:, :2].mean() < 3 or fr_[:, -2:].mean() < 3:
                        bad.append("face_push black edge")
                finally:
                    e_.close()
                w.face_push_toggle()
                if c1_.keyframes or c2_.keyframes or not c3_.keyframes:
                    bad.append("face_push off")
            finally:
                w.p, w.hist = saved_, hist_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("facepush exception " + traceback.format_exc()[-400:])
        # 轉場：名字不能重複（墨滴暈開改名）、刮開轉場頭尾、直式
        try:
            from . import fx as _fx46
            dup46 = sorted({n_ for n_ in _fx46.TRANSITIONS if _fx46.TRANSITIONS.count(n_) > 1}) + \
                sorted({n_ for n_ in _fx46.EFFECTS if _fx46.EFFECTS.count(n_) > 1})
            if dup46:
                bad.append(f"transition dup {dup46}")
            for n_ in ("刮開轉場", "墨滴暈開"):
                if n_ not in _fx46.TRANSITIONS:
                    bad.append("transition " + n_)
                    continue
                for (W_, H_) in ((320, 180), (180, 320), (12, 9)):
                    A_ = _np46.zeros((H_, W_, 3), _np46.uint8)
                    B_ = _np46.full((H_, W_, 3), 200, _np46.uint8)
                    for p_ in (0.0, 0.5, 1.0):
                        r_ = _fx46.transition(n_, (A_, None), (B_, None), p_, W_, H_)
                        rgb_ = r_[0]
                        if rgb_.shape != (H_, W_, 3):
                            bad.append(f"transition {n_} shape")
                        elif W_ > 100 and p_ == 0.0 and rgb_.mean() > 30:
                            bad.append(f"transition {n_} start {rgb_.mean()}")
                        elif W_ > 100 and p_ == 1.0 and rgb_.mean() < 170:
                            bad.append(f"transition {n_} end {rgb_.mean()}")
                        elif W_ > 100 and p_ == 0.5 and not (30 < rgb_.mean() < 190):
                            bad.append(f"transition {n_} mid {rgb_.mean()}")
        except Exception:
            bad.append("transition exception " + traceback.format_exc()[-300:])
        # 配樂「巴薩諾瓦」：產生得出來、有聲音、沒有 NaN、長度對
        try:
            from . import musicgen as _mg46
            st46 = _mg46.generate("巴薩諾瓦", 12, 3)
            if _np46.isnan(st46).any() or abs(st46).max() < 0.1 or st46.shape[0] < 12 * 44100 * 0.9 or len(_mg46.NAMES) < 19:
                bad.append(f"musicgen 巴薩諾瓦 {st46.shape} {len(_mg46.NAMES)}")
        except Exception:
            bad.append("musicgen exception " + traceback.format_exc()[-300:])
        try:
            from .autodirector import HOLIDAY_TPL as _HT46
            if "幸運刮刮樂" not in _HT46["新春"]:
                bad.append("holiday 幸運刮刮樂")
        except Exception:
            bad.append("holiday exception")
        report.append(f"v346 bad={bad}")
        if bad:
            report.append("FAIL v346")

    def s_v347():
        """v3.47：愛心便當、飛機畫愛心場景（各種比例、張數、時間點）、範本＋自動音效、新音效；Ctrl+Shift+T 照片跟著音樂快慢。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            from .app_more import _style_for as _sf47
            from .autodirector import HOLIDAY_TPL as _HT47
            import numpy as _np47
            for nm_ in ("便當開蓋", "螺旋槳飛機"):
                a_ = _sx.SFX[nm_][1]()
                if _np47.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append(f"sfx {nm_}")
            if "飛機畫愛心" not in _HT47["情人節"]:
                bad.append("holiday")
            from . import fx as _fx47
            if "雲朵穿越" not in _fx47.TRANSITIONS:
                bad.append("trans list")
            for (W_, H_) in ((320, 180), (180, 320), (17, 9)):
                A_ = _np47.full((H_, W_, 3), 40, _np47.uint8)
                B_ = _np47.full((H_, W_, 3), 200, _np47.uint8)
                al_ = _np47.full((H_, W_), 255, _np47.uint8)
                for p_ in (0.0, 0.3, 0.5, 1.0):
                    rgb_ = _fx47.transition("雲朵穿越", (A_, al_), (B_, al_), p_, W_, H_)[0]
                    if rgb_.shape[:2] != (H_, W_):
                        bad.append(f"trans {W_} {p_}")
                    if W_ > 100 and p_ == 1.0 and abs(float(rgb_.mean()) - 200) > 3:
                        bad.append(f"trans end {rgb_.mean()}")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for scn_ in ("愛心便當", "飛機畫愛心"):
                for nm_ in (1, 3, 7):
                    for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (40, 24)):
                        for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 4.4, 7.9):
                            o_ = _scn._FX[scn_](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES[scn_][1], 3))
                            if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                                bad.append(f"scene {scn_} {nm_} {W_}x{H_} {lt_}")
            for tn_, sfx_, st_ in (("愛心便當", "音效：便當開蓋", "溫馨木吉他"), ("飛機畫愛心", "音效：螺旋槳飛機", "浪漫情歌")):
                t_ = _hot.HOT.get(tn_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS:
                    bad.append(f"hot {tn_}")
                    continue
                if _sf47(t_) != st_:
                    bad.append(f"style {tn_} {_sf47(t_)}")
                pz_ = Project.new("16:9")
                _bp(pz_, tn_, phs_ * 3, None, "測試")
                if sfx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append(f"sfx in tpl {tn_}")
                _dm.MY_MEDIA[tn_ + "|t"] = phs_[:5]
                p_, t0_, t1_ = _dm.build("hotmy", tn_ + "|t")
                sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
                if not sc_:
                    bad.append(f"hotmy {tn_}")
                    continue
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {tn_} {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Shift+T：照片跟著音樂快慢（剪接點在拍子上、副歌比前奏短、影片不動、再按改回、一次復原）
        try:
            from .model import History as _Hi47
            from .music import analyze as _an47
            aud_ = [m for m in w.p.media if m.lower().endswith((".mp3", ".wav", ".m4a"))]
            vid_ = [m for m in w.p.media if m.lower().endswith((".mp4", ".mov"))]
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            if aud_:
                m47 = _an47(aud_[0])
                saved_, hist_ = w.p, w.hist
                pp_ = Project()
                mt_ = pp_.main_track().id
                at_ = pp_.add_track("audio").id
                cs_ = []
                t0_ = 0.0
                for k_ in range(10):
                    if k_ == 3 and vid_:
                        c_ = Clip("video", mt_, t0_, 2.0, vid_[0])
                        c_.src_len = 10.0
                    else:
                        c_ = Clip("photo", mt_, t0_, 3.0, phs_[k_ % len(phs_)])
                    cs_.append(c_)
                    t0_ += c_.dur
                mu_ = Clip("audio", at_, 0.0, 20.0, aud_[0])
                pp_.clips += cs_ + [mu_]
                w.p, w.hist = pp_, _Hi47()
                try:
                    w.sel = [cs_[0].id]
                    n0_ = len(w.hist.undo_stack)
                    w.rhythm_durations()
                    if len(w.hist.undo_stack) != n0_ + 1:
                        bad.append("rhythm undo")
                    phc_ = [c_ for c_ in cs_ if c_.kind == "photo"]
                    beats_ = m47.beats
                    per_ = 60.0 / m47.bpm
                    for c_ in phc_:
                        if c_.end < beats_[-1] - 0.05 and min(abs(b_ - c_.end) for b_ in beats_) > 0.06:
                            bad.append(f"rhythm off-beat {c_.end:.2f}")
                            break
                    ch_ = [c_ for c_ in phc_ if m47.section_at(c_.start) == "副歌"]
                    it_ = [c_ for c_ in phc_ if m47.section_at(c_.start) == "前奏"]
                    if ch_ and it_ and not (max(c_.dur for c_ in ch_) < min(c_.dur for c_ in it_)):
                        bad.append("rhythm chorus not faster")
                    if vid_ and abs(cs_[3].dur - 2.0) > 1e-3:
                        bad.append("rhythm video changed")
                    srt_ = sorted(cs_, key=lambda x_: x_.start)
                    if any(abs(b_.start - a_.end) > 1e-3 for a_, b_ in zip(srt_, srt_[1:])):
                        bad.append("rhythm gaps")
                    if min(c_.dur for c_ in phc_) < 0.5 - 1e-6 or not (per_ * 1.5 < min(c_.dur for c_ in phc_)):
                        bad.append(f"rhythm min {min(c_.dur for c_ in phc_)}")
                    w.rhythm_durations()                                   # 再按 → 改回
                    if any(abs(c_.dur - 3.0) > 1e-3 for c_ in phc_) or abs(cs_[-1].start - (26.0 if vid_ else 27.0)) > 1e-3:
                        bad.append(f"rhythm restore {[round(c_.dur, 2) for c_ in phc_]}")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                    w.refresh_all()
        except Exception:
            bad.append("rhythm exception " + traceback.format_exc()[-400:])
        report.append(f"v347 bad={bad}")
        if bad:
            report.append("FAIL v347")

    def s_v348():
        """v3.48：圍爐火鍋場景（各種比例、張數、時間點）、範本＋自動音效（新春節日）、新音效。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            from .app_more import _style_for as _sf48
            from .autodirector import HOLIDAY_TPL as _HT48
            import numpy as _np48
            a_ = _sx.SFX["火鍋滾滾"][1]()
            if _np48.isnan(a_).any() or abs(a_).max() < 0.05:
                bad.append("sfx")
            if "圍爐火鍋" not in _HT48["新春"]:
                bad.append("holiday")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (40, 24)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 4.4, 7.9):
                        o_ = _scn._FX["圍爐火鍋"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["圍爐火鍋"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("圍爐火鍋")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf48(t_) != "新春喜氣":
                bad.append("hot")
            pz_ = Project.new("16:9")
            _bp(pz_, "圍爐火鍋", phs_ * 3, None, "測試")
            if "音效：火鍋滾滾" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            _dm.MY_MEDIA["圍爐火鍋|t"] = phs_[:5]
            p_, t0_, t1_ = _dm.build("hotmy", "圍爐火鍋|t")
            sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
            if not sc_:
                bad.append("hotmy")
            else:
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v348 bad={bad}")
        if bad:
            report.append("FAIL v348")

    def s_v349():
        """v3.49：音樂盒場景（各種比例、張數、時間點）、範本＋自動音效、配樂風格、新音效。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            from .app_more import _style_for as _sf49
            import numpy as _np49
            a_ = _sx.SFX["音樂盒旋律"][1]()
            if _np49.isnan(a_).any() or abs(a_).max() < 0.05 or list(_sx.SFX).index("音樂盒") >= list(_sx.SFX).index("火鍋滾滾"):
                bad.append("sfx")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (40, 24)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 4.4, 7.9):
                        o_ = _scn._FX["音樂盒"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["音樂盒"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("音樂盒回憶")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf49(t_) != "懷舊華爾茲":
                bad.append("hot")
            pz_ = Project.new("16:9")
            _bp(pz_, "音樂盒回憶", phs_ * 3, None, "測試")
            if "音效：音樂盒旋律" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            _dm.MY_MEDIA["音樂盒回憶|t"] = phs_[:5]
            p_, t0_, t1_ = _dm.build("hotmy", "音樂盒回憶|t")
            sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
            if not sc_:
                bad.append("hotmy")
            else:
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {W_}")
                    finally:
                        e_.close()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v349 bad={bad}")
        if bad:
            report.append("FAIL v349")

    def s_v350():
        """v3.50：迴轉壽司場景（各種比例、張數、時間點）、範本＋自動音效、配樂風格、新音效；Ctrl+Shift+H 卡點閃光。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            from .app_more import _style_for as _sf50
            from .music import Music as _Mu
            import numpy as _np50
            a_ = _sx.SFX["壽司轉盤"][1]()
            if _np50.isnan(a_).any() or abs(a_).max() < 0.05 or "壽司轉盤" not in _sx.SFX:
                bad.append("sfx")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (40, 24)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 4.4, 7.9):
                        o_ = _scn._FX["迴轉壽司"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["迴轉壽司"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("迴轉壽司")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf50(t_) != "溫馨木吉他":
                bad.append("hot")
            pz_ = Project.new("16:9")
            _bp(pz_, "迴轉壽司", phs_ * 3, None, "測試")
            if "音效：壽司轉盤" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            _dm.MY_MEDIA["迴轉壽司|t"] = phs_[:5]
            p_, t0_, t1_ = _dm.build("hotmy", "迴轉壽司|t")
            sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
            if not sc_:
                bad.append("hotmy")
            else:
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {W_}")
                    finally:
                        e_.close()
            # 卡點閃光：假音樂（前奏 0~8、副歌 8~24、尾奏 24~30，每 0.5 秒一拍、每 2 秒強拍，爆點 8 秒）
            mu_ = _Mu(bpm=120, beats=[k * 0.5 for k in range(60)], downbeats=[k * 2.0 for k in range(15)],
                      bars=[k * 2.0 for k in range(15)], energy=[0.3] * 4 + [0.9] * 8 + [0.3] * 3,
                      sections=[[0, 8, "前奏", 0.3], [8, 24, "副歌", 0.9], [24, 30, "尾奏", 0.3]], drops=[8.0], duration=30)
            fp_ = w._flash_points(mu_, [4.0, 10.0, 10.9, 14.0], lambda t: t, lambda s: s, 0.0, 30.0)
            ts_ = [t for t, _ in fp_]
            if not fp_ or any(t < 7.9 or t > 24.1 for t in ts_) or 8.0 not in ts_ or 10.0 not in ts_ \
                    or any(b_ - a_ < 0.9 for a_, b_ in zip(ts_, ts_[1:])) or 4.0 in ts_:
                bad.append(f"flash points {fp_}")
            n0_ = len(w.p.clips)
            w.flash_beats_toggle()
            mine_ = [c_ for c_ in w.p.clips if getattr(c_, "auto", "") == "卡點閃光"]
            has_mus_ = any(c_.kind == "audio" and c_.dur >= 8 for c_ in w.p.clips)
            if has_mus_ and mine_:
                trk_ = w.p.track(mine_[0].track)
                if trk_ is None or trk_.name != "卡點閃光" or w.p.tracks.index(trk_) != next(
                        k_ for k_, t_ in enumerate(w.p.tracks) if t_.kind == "video"):
                    bad.append("flash track")
                w.flash_beats_toggle()
                if any(getattr(c_, "auto", "") == "卡點閃光" for c_ in w.p.clips) or any(t_.name == "卡點閃光" for t_ in w.p.tracks):
                    bad.append("flash remove")
            if len(w.p.clips) != n0_:
                bad.append("flash count")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v350 bad={bad}")
        if bad:
            report.append("FAIL v350")

    def s_v351():
        """v3.51：湖邊釣魚場景（各種比例、張數、時間點）、範本＋自動音效、配樂風格、新音效；Ctrl+Shift+E 音樂長度自動配影片。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, demo as _dm, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            from .app_more import _style_for as _sf51
            from .music import Music as _Mu
            import numpy as _np51
            a_ = _sx.SFX["釣魚上鉤"][1]()
            if _np51.isnan(a_).any() or abs(a_).max() < 0.05 or "釣魚上鉤" not in _sx.SFX:
                bad.append("sfx")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (40, 24)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 3.8, 4.4, 7.9):
                        o_ = _scn._FX["湖邊釣魚"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["湖邊釣魚"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("湖邊釣魚")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf51(t_) != "溫馨木吉他":
                bad.append("hot")
            pz_ = Project.new("16:9")
            _bp(pz_, "湖邊釣魚", phs_ * 3, None, "測試")
            if "音效：釣魚上鉤" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            _dm.MY_MEDIA["湖邊釣魚|t"] = phs_[:5]
            p_, t0_, t1_ = _dm.build("hotmy", "湖邊釣魚|t")
            sc_ = [c_ for c_ in p_.clips if getattr(c_, "scene", "無") != "無"]
            if not sc_:
                bad.append("hotmy")
            else:
                for (W_, H_) in ((180, 320), (10, 18)):
                    e_ = _Eg(p_, W_, H_, 30, False)
                    try:
                        fr_ = e_.frame(sc_[0].start + 2.5)
                        if fr_.shape != (H_, W_, 3) or (W_ > 100 and fr_.std() < 6):
                            bad.append(f"hotmy frame {W_}")
                    finally:
                        e_.close()
            # 音樂接剪：假音樂 60 秒（每 2 秒一小節；前奏 0~8、主歌 8~24、副歌 24~40、主歌 40~52、尾奏 52~60）
            sec_ = [[0, 8, "前奏", 0.3], [8, 24, "主歌", 0.5], [24, 40, "副歌", 0.9], [40, 52, "主歌", 0.5], [52, 60, "尾奏", 0.3]]
            en_ = [next(e for a, b, _l, e in sec_ if a <= k * 2.0 < b) for k in range(30)]
            mu_ = _Mu(bpm=120, beats=[k * 0.5 for k in range(120)], downbeats=[k * 2.0 for k in range(30)],
                      bars=[k * 2.0 for k in range(30)], energy=en_, sections=sec_, drops=[24.0], duration=60)
            cut_ = w._remix_cut(mu_, 0.0, 60.0, 44.0)
            if not cut_ or cut_[0] >= cut_[1] or cut_[0] < 4 or cut_[1] > 54 or not (0 <= cut_[2] < 4.01) \
                    or abs((60 - (cut_[1] - cut_[0])) - 44.0 - cut_[2]) > 0.01:
                bad.append(f"remix cut {cut_}")
            if w._remix_cut(mu_, 0.0, 60.0, 59.8) is not None:
                bad.append("remix tiny")
            # 實際按：音樂比影片長才會動
            snap_ = w.p.to_json() if hasattr(w.p, "to_json") else None
            n0_ = len(w.p.clips)
            mus_ = [c_ for c_ in w.p.clips if c_.kind == "audio" and c_.dur >= 8]
            vis_ = [c_ for c_ in w.p.clips if c_.is_visual() and c_.kind in ("photo", "video")]
            if mus_ and vis_:
                mc_ = max(mus_, key=lambda c_: c_.dur)
                vend_ = max(c_.end for c_ in vis_)
                if mc_.end > vend_ + 3 and mc_.start < vend_ - 6:
                    w.music_remix_toggle()
                    heads_ = [c_ for c_ in w.p.clips if getattr(c_, "_remix", None)]
                    if not heads_:
                        bad.append("remix none")
                    else:
                        ends_ = max(c_.end for c_ in w.p.clips if c_.kind == "audio" and (c_ is heads_[0] or getattr(c_, "_remix_of", None)))
                        vend2_ = max(c_.end for c_ in w.p.clips if c_.is_visual() and c_.kind in ("photo", "video"))
                        if abs(ends_ - vend2_) > 0.1:
                            bad.append(f"remix end {ends_} {vend2_}")
                    w.music_remix_toggle()
                    if any(getattr(c_, "_remix", None) or getattr(c_, "_remix_of", None) for c_ in w.p.clips) or len(w.p.clips) != n0_:
                        bad.append("remix undo")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v351 bad={bad}")
        if bad:
            report.append("FAIL v351")

    def s_v352():
        """v3.52：尾牙抽獎場景（各種比例、張數、時間點）、範本＋自動音效、配樂風格、新音效；Ctrl+Shift+L 拍歪的照片自動轉正。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .engine import Engine as _Eg
            from .app_more import _style_for as _sf52
            from .app_edit import tilt_angle as _ta, level_zoom as _lz
            import numpy as _np52, math as _m52, tempfile as _tf52
            from PIL import Image as _I52
            a_ = _sx.SFX["抽獎機"][1]()
            if _np52.isnan(a_).any() or abs(a_).max() < 0.05 or "抽獎機" not in _sx.SFX:
                bad.append("sfx")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 3.8, 4.4, 7.9):
                        o_ = _scn._FX["尾牙抽獎"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["尾牙抽獎"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("尾牙抽獎")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf52(t_) != "新春喜氣":
                bad.append("hot")
            pz_ = Project.new("9:16")
            _bp(pz_, "尾牙抽獎", phs_ * 3, None, "測試")
            if "音效：抽獎機" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            # 歪掉的照片：做一張海平面斜 3 度的圖
            def _mk(a, Wd=960, Hd=640):
                yy, xx = _np52.mgrid[0:Hd, 0:Wd]
                im = _np52.zeros((Hd, Wd, 3), _np52.uint8)
                im[:] = (120, 170, 230)
                im[yy > Hd * 0.55 + _m52.tan(_m52.radians(a)) * (xx - Wd / 2)] = (30, 60, 110)
                return im
            for a0_, want_ in ((0.0, None), (3.0, 3.0), (-2.0, -2.0), (12.0, None)):
                r_ = _ta(_mk(a0_))
                if (want_ is None) != (r_ is None) or (r_ is not None and abs(r_ - want_) > 0.4):
                    bad.append(f"tilt {a0_} {r_}")
            if abs(_lz(0, 16, 9) - 1) > 1e-6 or not (1.08 < _lz(3, 16, 9) < 1.1):
                bad.append("zoom")
            td_ = _tf52.mkdtemp(prefix="avtilt_")
            pth_ = os.path.join(td_, "tilt.jpg")
            _I52.fromarray(_mk(3.0)).save(pth_, quality=92)
            vt_ = [t for t in w.p.tracks if t.kind == "video"][0].id
            end_ = max([c_.end for c_ in w.p.clips] + [0.0])
            cl_ = Clip("photo", vt_, end_ + 1, 3, pth_, name="tilt.jpg")
            w.p.clips.append(cl_)
            w.select([cl_.id])
            w.level_horizon_toggle()
            if not getattr(cl_, "_level", None) or abs(cl_.rotation + 3.0) > 0.4 or cl_.scale < 1.05:
                bad.append(f"level {cl_.rotation} {cl_.scale}")
            else:
                pq_ = Project.new("16:9")
                pq_.clips = [Clip("photo", pq_.tracks[0].id, 0, 3, pth_, rotation=cl_.rotation, scale=cl_.scale)]
                e_ = _Eg(pq_, 480, 270, 30, False)
                try:
                    fr_ = e_.frame(1.0)
                    if _ta(fr_) is not None:
                        bad.append(f"still tilted {_ta(fr_)}")
                    if fr_[:3, :3].max() < 40 or fr_[-3:, -3:].max() < 20:    # 四個角不能露黑邊
                        bad.append("black corner")
                finally:
                    e_.close()
            w.level_horizon_toggle()
            if getattr(cl_, "_level", None) or abs(cl_.rotation) > 1e-6 or abs(cl_.scale - 1) > 1e-3:
                bad.append("level undo")
            w.p.clips = [c_ for c_ in w.p.clips if c_ is not cl_]
            w.select([])
            w.after_edit()
            try:
                import shutil as _sh52
                _sh52.rmtree(td_, ignore_errors=True)
            except Exception:
                pass
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v352 bad={bad}")
        if bad:
            report.append("FAIL v352")

    def s_v353():
        """v3.53：許願繪馬場景（各種比例、張數、時間點）、範本＋自動音效、配樂風格、新音效。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf53
            import numpy as _np53
            a_ = _sx.SFX["神社參拜"][1]()
            if _np53.isnan(a_).any() or abs(a_).max() < 0.05 or list(_sx.SFX).index("神社參拜") != 144:
                bad.append("sfx")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 3.8, 4.4, 7.9):
                        o_ = _scn._FX["許願繪馬"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["許願繪馬"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("許願繪馬")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf53(t_) != "日本和風":
                bad.append("hot")
            pz_ = Project.new("16:9")
            _bp(pz_, "許願繪馬", phs_ * 3, None, "測試")
            if "音效：神社參拜" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v353 bad={bad}")
        if bad:
            report.append("FAIL v353")

    def s_v354():
        """v3.54：保齡球全倒、泡湯溫泉場景（各種比例、張數、時間點）、範本＋自動音效、配樂風格、新音效；Ctrl+Shift+D 連拍挑最好的。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf54
            import numpy as _np54
            for sn_ in ("保齡球全倒", "溫泉水聲"):
                a_ = _sx.SFX[sn_][1]()
                if _np54.isnan(a_).any() or abs(a_).max() < 0.05:
                    bad.append("sfx " + sn_)
            if list(_sx.SFX).index("保齡球全倒") != 145 or list(_sx.SFX).index("溫泉水聲") != 146:
                bad.append("sfx order")
            from . import musicgen as _mg54
            st54 = _mg54.generate("迪斯可派對", 12, 3)
            if _np54.isnan(st54).any() or abs(st54).max() < 0.1 or st54.shape[0] < 12 * 44100 * 0.9 or "迪斯可派對" not in _mg54.NAMES:
                bad.append(f"musicgen 迪斯可 {st54.shape}")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 3.8, 4.4, 7.9):
                        for sc_ in ("保齡球全倒", "泡湯溫泉"):
                            o_ = _scn._FX[sc_](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES[sc_][1], 3))
                            if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                                bad.append(f"scene {sc_} {nm_} {W_}x{H_} {lt_}")
            for tn_, sty_, se_ in (("保齡球全倒", "迪斯可派對", "保齡球全倒"), ("泡湯溫泉", "日本和風", "溫泉水聲")):
                t_ = _hot.HOT.get(tn_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf54(t_) != sty_:
                    bad.append("hot " + tn_)
                pz_ = Project.new("16:9")
                _bp(pz_, tn_, phs_ * 3, None, "測試")
                if "音效：" + se_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx in tpl " + tn_)
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Shift+D：清楚原圖、同一張模糊、同一張移一點變暗、不同照片 → 選到模糊和變暗那兩張（留下清楚的）
        try:
            from .model import History as _Hi54
            import cv2 as _cv54
            import numpy as _n54
            src_ = phs_[0]
            arr_ = _cv54.imread(src_)
            if arr_ is not None:
                bp_ = os.path.join(out, "burst_blur.jpg")
                dp_ = os.path.join(out, "burst_dark.jpg")
                sh_ = max(2, arr_.shape[1] // 160)
                _cv54.imwrite(bp_, _cv54.GaussianBlur(arr_, (0, 0), 2.5 * arr_.shape[1] / 640))
                mv_ = _cv54.warpAffine(arr_, _n54.float32([[1, 0, sh_], [0, 1, sh_ // 2]]), (arr_.shape[1], arr_.shape[0]),
                                       borderMode=_cv54.BORDER_REFLECT)
                _cv54.imwrite(dp_, (mv_ * 0.5).astype(_n54.uint8))
                other_ = [m for m in phs_ if m != src_]
                saved_, hist_ = w.p, w.hist
                pp_ = Project()
                mt_ = pp_.main_track().id
                lst_ = [bp_, src_, dp_] + other_[:1]
                cs_ = [Clip("photo", mt_, k_ * 2.0, 2.0, p_) for k_, p_ in enumerate(lst_)]
                pp_.clips += cs_
                w.p, w.hist = pp_, _Hi54()
                try:
                    w.sel = []
                    w.burst_best()
                    if sorted(w.sel) != sorted([cs_[0].id, cs_[2].id]):
                        bad.append(f"burst_best {len(w.sel)}")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                    w.refresh_all()
        except Exception:
            bad.append("burst exception " + traceback.format_exc()[-500:])
        report.append(f"v354 bad={bad}")
        if bad:
            report.append("FAIL v354")

    def s_v355():
        """v3.55：射飛鏢場景、範本＋音效；Ctrl+Shift+O 旅行片頭、每天章節、片尾（再按拿掉）。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf55
            import numpy as _np55
            a_ = _sx.SFX["飛鏢命中"][1]()
            if _np55.isnan(a_).any() or abs(a_).max() < 0.05 or list(_sx.SFX).index("飛鏢命中") != 147:
                bad.append("sfx")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 3.8, 4.4, 7.9):
                        o_ = _scn._FX["射飛鏢"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["射飛鏢"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("射飛鏢")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf55(t_) != "迪斯可派對":
                bad.append("hot")
            pz_ = Project.new("16:9")
            _bp(pz_, "射飛鏢", phs_ * 3, None, "測試")
            if "音效：飛鏢命中" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # Ctrl+Shift+O：東京 12/8 兩張、京都 12/10 兩張、沒 EXIF 一張、大阪 12/12 → 片頭、第 3 天、第 5 天、片尾；再按拿掉
        try:
            from .model import History as _Hi55
            from PIL import Image as _Im55
            from PIL.TiffImagePlugin import IFDRational as _R55
            fs_ = []
            for k_, (dt_, lat_, lon_) in enumerate((("2026:12:08 10:00:00", 35.68, 139.76), ("2026:12:08 12:00:00", 35.68, 139.76),
                                                    ("2026:12:10 09:00:00", 35.01, 135.77), ("2026:12:10 15:00:00", 35.01, 135.77),
                                                    (None, None, None), ("2026:12:12 09:00:00", 34.69, 135.5),
                                                    ("2026:12:12 11:00:00", 34.69, 135.5))):
                im_ = _Im55.new("RGB", (320, 240), (60 + k_ * 20, 90, 140))
                ex_ = _Im55.Exif()
                if dt_:
                    ex_[306] = dt_
                    ex_[0x8825] = {1: "N", 2: (_R55(int(lat_)), _R55(int(round(lat_ % 1 * 60))), _R55(0)),
                                   3: "E", 4: (_R55(int(lon_)), _R55(int(round(lon_ % 1 * 60))), _R55(0))}
                f_ = os.path.join(out, f"trip_{k_}.jpg")
                im_.save(f_, exif=ex_)
                fs_.append(f_)
            pp_ = Project.new("9:16")
            mt_ = pp_.main_track().id
            pp_.clips += [Clip("photo", mt_, k_ * 3.0, 3.0, f_) for k_, f_ in enumerate(fs_)]
            saved_, hist_ = w.p, w.hist
            w.p, w.hist = pp_, _Hi55()
            try:
                w.sel = []
                w.travel_titles_toggle()
                tc_ = sorted([c_ for c_ in pp_.clips if getattr(c_, "auto", "") == "旅行字卡"], key=lambda c_: c_.start)
                txt_ = [c_.text for c_ in tc_]
                want_ = ["東京 · 京都之旅\n2026.12.08 – 12.12", "第 3 天 · 京都\n12 月 10 日", "第 5 天 · 大阪\n12 月 12 日",
                         "下一站，再出發\nSEE YOU NEXT TRIP"]
                if txt_ != want_:
                    bad.append(f"travel {txt_}")
                if tc_ and (tc_[0].start > 0.01 or abs(tc_[-1].end - 21.0) > 0.05):
                    bad.append(f"travel time {tc_[0].start} {tc_[-1].end}")
                if any(c_.kind == "photo" and abs(c_.start - k_ * 3.0) > 0.01 for k_, c_ in
                       enumerate(sorted([c_ for c_ in pp_.clips if c_.kind == "photo"], key=lambda c_: c_.start))):
                    bad.append("travel moved photos")
                from .engine import Engine as _Eg55
                e_ = _Eg55(pp_, 180, 320, 30, False)
                try:
                    fr0_ = e_.frame(2.0)
                finally:
                    e_.close()
                w.travel_titles_toggle()
                if any(getattr(c_, "auto", "") == "旅行字卡" for c_ in pp_.clips) or any(t_.name == "旅行字卡" for t_ in pp_.tracks):
                    bad.append("travel off")
                e_ = _Eg55(pp_, 180, 320, 30, False)
                try:
                    fr1_ = e_.frame(2.0)
                finally:
                    e_.close()
                if float(abs(fr0_.astype(int) - fr1_.astype(int)).mean()) < 1.0:
                    bad.append("travel not drawn")
            finally:
                w.p, w.hist = saved_, hist_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("travel exception " + traceback.format_exc()[-500:])
        # 轉場「雪花紛飛」：中間白茫茫、頭尾接近原畫面、各種大小不出錯
        try:
            from . import fx as _fx55
            import numpy as _n55b
            if "雪花紛飛" not in _fx55.TRANSITIONS or len(set(_fx55.TRANSITIONS)) != len(_fx55.TRANSITIONS):
                bad.append("trans list")
            for (W_, H_) in ((320, 180), (180, 320), (17, 9)):
                A_ = _n55b.full((H_, W_, 3), (200, 40, 40), _n55b.uint8)
                B_ = _n55b.full((H_, W_, 3), (40, 40, 200), _n55b.uint8)
                al_ = _n55b.full((H_, W_), 255, _n55b.uint8)
                outs_ = [_fx55.transition("雪花紛飛", (A_, al_), (B_, al_), p_, W_, H_)[0] for p_ in (0.0, 0.5, 1.0)]
                if any(o_.shape[:2] != (H_, W_) for o_ in outs_):
                    bad.append(f"snow shape {W_}")
                elif W_ > 100 and (outs_[1].mean() < 180 or abs(int(outs_[0][..., 0].mean()) - 200) > 12
                                   or abs(int(outs_[2][..., 2].mean()) - 200) > 12):
                    bad.append(f"snow look {W_} {outs_[0].mean():.0f} {outs_[1].mean():.0f} {outs_[2].mean():.0f}")
        except Exception:
            bad.append("snow exception " + traceback.format_exc()[-400:])
        report.append(f"v355 bad={bad}")
        if bad:
            report.append("FAIL v355")

    def s_v356():
        """v3.56：新幹線月台場景（各種比例、張數、時間點）、範本＋自動音效、配樂風格、新音效；站名 {places} 會換掉。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf56
            import numpy as _np56
            a_ = _sx.SFX["新幹線進站"][1]()
            if _np56.isnan(a_).any() or abs(a_).max() < 0.05 or a_.ndim != 2 or list(_sx.SFX).index("新幹線進站") != 148:
                bad.append("sfx")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 3.8, 4.4, 7.9):
                        o_ = _scn._FX["新幹線月台"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["新幹線月台"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("新幹線之旅")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf56(t_) != "日本和風":
                bad.append("hot")
            pz_ = Project.new("16:9")
            _bp(pz_, "新幹線之旅", phs_ * 3, None, "測試")
            if "音效：新幹線進站" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            sc_ = [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "新幹線月台"]
            if not sc_:
                bad.append("no scene clip")
            from . import musicgen as _mg56
            st56 = _mg56.generate("日本和風", 12, 2)
            if _np56.isnan(st56).any() or abs(st56).max() < 0.1 or st56.shape[0] < 12 * 44100 * 0.9:
                bad.append(f"musicgen 日本和風 {st56.shape}")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v356 bad={bad}")
        if bad:
            report.append("FAIL v356")

    def s_v357():
        """v3.57：神社求籤場景（各種比例、張數、時間點）、範本＋自動音效、配樂風格、新音效。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf57
            import numpy as _np57
            a_ = _sx.SFX["搖籤筒"][1]()
            if _np57.isnan(a_).any() or abs(a_).max() < 0.05 or a_.ndim != 2 or list(_sx.SFX).index("搖籤筒") != 149:
                bad.append("sfx")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 3.8, 4.4, 7.9):
                        o_ = _scn._FX["神社求籤"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["神社求籤"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("神社求籤")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf57(t_) != "日本和風":
                bad.append("hot")
            pz_ = Project.new("16:9")
            _bp(pz_, "神社求籤", phs_ * 3, None, "測試")
            if "音效：搖籤筒" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            sc_ = [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "神社求籤"]
            if not sc_:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v357 bad={bad}")
        if bad:
            report.append("FAIL v357")

    def s_v358():
        """v3.58：麻將胡了場景（各種比例、張數、時間點）、範本＋自動音效、配樂風格、新音效。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf58
            import numpy as _np58
            a_ = _sx.SFX["麻將胡牌"][1]()
            if _np58.isnan(a_).any() or abs(a_).max() < 0.05 or a_.ndim != 2 or list(_sx.SFX).index("麻將胡牌") != 150:
                bad.append("sfx")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 3.8, 4.4, 7.9):
                        o_ = _scn._FX["麻將胡了"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["麻將胡了"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("麻將胡了")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf58(t_) != "新春喜氣":
                bad.append("hot")
            pz_ = Project.new("16:9")
            _bp(pz_, "麻將胡了", phs_ * 3, None, "測試")
            if "音效：麻將胡牌" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            sc_ = [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "麻將胡了"]
            if not sc_:
                bad.append("no scene clip")
            from .autodirector import HOLIDAY_TPL as _HT58
            if "麻將胡了" not in _HT58.get("新春", []):
                bad.append("holiday")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v358 bad={bad}")
        if bad:
            report.append("FAIL v358")

    def s_v359():
        """v3.59：Ctrl+Shift+N 精彩瞬間慢動作（曲線點、套用後變長、後面片段跟著移、畫得出來、再按改回）。"""
        bad = []
        try:
            from .app_edit import ramp_points as _rp59, peak_time as _pk59
            from .speed import curve_avg as _ca59, src_offset as _so59
            from .model import History as _Hi59
            pts_ = _rp59(6.0, 3.0, 1.1, 0.35)
            if not pts_ or abs(min(v_ for _u, v_ in pts_) - 0.35) > 1e-6 or not (0.6 < _ca59(pts_) < 0.9):
                bad.append(f"ramp pts {pts_}")
            if _pk59([(0.5, 1), (2.9, 5), (3.1, 5), (5.5, 9)], 0, 6) != 3.1 or _pk59([], 0, 6) != 3.0:
                bad.append("peak_time")
            vids_ = [m for m in w.p.media if m.lower().endswith(".mp4")]
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")]
            if vids_ and phs_:
                from mvmaker.media import probe as _pb59
                ln_ = float(_pb59(vids_[0]).get("duration", 0) or 0)
                pp_ = Project.new("16:9")
                mt_ = pp_.main_track().id
                v_ = Clip("video", mt_, 0.0, min(5.0, ln_ - 0.2), vids_[0])
                v_.src_len = ln_
                ph_ = Clip("photo", mt_, v_.end, 2.0, phs_[0])
                pp_.clips += [v_, ph_]
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pp_, _Hi59()
                try:
                    d0_, s0_ = v_.dur, ph_.start
                    n_ = w.apply_slowmo({v_.id: v_.src_in + v_.dur / 2})
                    if n_ != 1 or not v_.speed_curve or v_.dur < d0_ * 1.2 or abs(ph_.start - v_.end) > 1e-3:
                        bad.append(f"apply {n_} {v_.dur:.2f} {ph_.start:.2f}")
                    if abs(v_.src_span() - d0_) > 0.02 or abs(_so59(v_, v_.dur) - d0_) > 0.05:
                        bad.append(f"span {v_.src_span():.3f}")
                    from .engine import Engine as _Eg59
                    e_ = _Eg59(pp_, 160, 90, 30, False)
                    try:
                        for t_ in (0.2, v_.dur / 2, v_.dur - 0.1):
                            if e_.frame(t_).std() < 2:
                                bad.append(f"frame {t_:.1f}")
                    finally:
                        e_.close()
                    w.sel = []
                    w.slowmo_peak_toggle()
                    if v_.speed_curve or abs(v_.dur - d0_) > 1e-3 or abs(ph_.start - s0_) > 1e-3:
                        bad.append(f"undo {v_.dur:.2f} {ph_.start:.2f}")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                    w.refresh_all()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v359 bad={bad}")
        if bad:
            report.append("FAIL v359")

    def s_v360():
        """v3.60：照片拼字場景（各種比例、張數、時間點、字太長、空字）、範本、跨年節日範本、配樂風格。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf60
            from .autodirector import HOLIDAY_TPL as _HT60
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for txt_ in ("2027|新年快樂|謝謝", "LOVE", "我愛你們全家人|好", " |空白"):
                for nm_ in (1, 3, 7):
                    for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (40, 24), (10, 18)):
                        for lt_ in (0.0, 0.3, 1.2, 1.9, 3.1, 4.4, 7.9):
                            o_ = _scn._FX["照片拼字"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, txt_, 3))
                            if o_.shape[:2] != (H_, W_):
                                bad.append(f"scene {txt_} {nm_} {W_}x{H_} {lt_}")
            o_ = _scn._FX["照片拼字"](_scn.Ctx(phs_, 320, 180, 1.0, 8, 0.5, "2027", 3))
            if o_.std() < 6:
                bad.append("scene blank")
            t_ = _hot.HOT.get("照片拼字")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf60(t_) != "新年倒數" or "照片拼字" not in _HT60.get("跨年", []):
                bad.append("hot")
            pz_ = Project.new("9:16")
            _bp(pz_, "照片拼字", phs_ * 3, None, "測試")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "照片拼字"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v360 bad={bad}")
        if bad:
            report.append("FAIL v360")

    def s_v361():
        """v3.61：轉場「電視關機」（頭尾是原畫面、中間黑、各種大小不出錯、名稱不重複）；行李轉盤場景、範本、音效。"""
        bad = []
        try:
            from . import fx as _fx61
            import numpy as _n61
            if "電視關機" not in _fx61.TRANSITIONS or len(set(_fx61.TRANSITIONS)) != len(_fx61.TRANSITIONS):
                bad.append("list")
            for (W_, H_) in ((320, 180), (180, 320), (17, 9), (9, 17)):
                A_ = _n61.full((H_, W_, 3), (200, 40, 40), _n61.uint8)
                B_ = _n61.full((H_, W_, 3), (40, 40, 200), _n61.uint8)
                al_ = _n61.full((H_, W_), 255, _n61.uint8)
                outs_ = [_fx61.transition("電視關機", (A_, al_), (B_, al_), p_, W_, H_)[0] for p_ in (0.0, 0.3, 0.5, 1.0)]
                if any(o_.shape[:2] != (H_, W_) for o_ in outs_):
                    bad.append(f"shape {W_}")
                elif W_ > 100 and (abs(int(outs_[0][..., 0].mean()) - 200) > 12 or outs_[2].mean() > 20
                                   or abs(int(outs_[3][..., 2].mean()) - 200) > 12 or outs_[1].mean() > 120):
                    bad.append(f"look {W_} {[round(float(o_.mean())) for o_ in outs_]}")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        # 行李轉盤場景、範本、音效、配樂
        try:
            from . import scenes as _scn, hot as _hot, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf61
            import numpy as _np61b
            a_ = _sx.SFX["行李轉盤"][1]()
            if _np61b.isnan(a_).any() or abs(a_).max() < 0.05 or list(_sx.SFX).index("行李轉盤") != 151:
                bad.append("sfx")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 3.8, 4.4, 7.9):
                        o_ = _scn._FX["行李轉盤"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["行李轉盤"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("行李轉盤")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf61(t_) != "輕快流行":
                bad.append("hot")
            pz_ = Project.new("16:9")
            _bp(pz_, "行李轉盤", phs_ * 3, None, "測試")
            if "音效：行李轉盤" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
        except Exception:
            bad.append("bag exception " + traceback.format_exc()[-500:])
        report.append(f"v361 bad={bad}")
        if bad:
            report.append("FAIL v361")

    def s_v362():
        """v3.62：Ctrl+Shift+J AI 配轉場（一樣的→疊影溶解、換一天→黑場過渡、亮暗差很多→閃白、接影片→縮放模糊）。"""
        bad = []
        try:
            from .model import History as _Hi62
            from PIL import Image as _Im62
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")]
            vids_ = [m for m in w.p.media if m.lower().endswith(".mp4")]
            fs_ = []
            for k_, (dt_, col_) in enumerate((("2026:12:08 10:00:00", (90, 120, 160)), ("2026:12:10 10:00:00", (200, 80, 60)))):
                im_ = _Im62.new("RGB", (320, 240), col_)
                ex_ = _Im62.Exif()
                ex_[306] = dt_
                f_ = os.path.join(out, f"strans_{k_}.jpg")
                im_.save(f_, exif=ex_)
                fs_.append(f_)
            white_ = os.path.join(out, "strans_white.jpg")
            _Im62.new("RGB", (320, 240), (252, 252, 252)).save(white_)
            if phs_ and vids_:
                pp_ = Project.new("16:9")
                mt_ = pp_.main_track().id
                lst_ = [("photo", fs_[0]), ("photo", fs_[0]), ("photo", fs_[1]), ("photo", phs_[0]), ("video", vids_[0]), ("photo", white_)]
                cs_ = [Clip(k_, mt_, j_ * 2.0, 2.0, p_) for j_, (k_, p_) in enumerate(lst_)]
                pp_.clips += cs_
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pp_, _Hi62()
                try:
                    w.sel = []
                    w.smart_transitions()
                    got_ = [c_.trans for c_ in cs_[1:]]
                    want_ = ["疊影溶解", "黑場過渡", None, "縮放模糊", "閃白"]
                    if any(wv_ and wv_ != gv_ for wv_, gv_ in zip(want_, got_)) or cs_[0].trans not in ("", "無"):
                        bad.append(f"trans {got_}")
                    if any(c_.trans_dur > 0.8 + 1e-6 for c_ in cs_[1:]):
                        bad.append("dur")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                    w.refresh_all()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v362 bad={bad}")
        if bad:
            report.append("FAIL v362")

    def s_v363():
        """v3.63：拉麵店場景（各種比例、張數、時間點）、範本＋自動音效、配樂風格、新音效。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, sfx as _sx
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf63
            import numpy as _np63
            a_ = _sx.SFX["吸麵條"][1]()
            if _np63.isnan(a_).any() or abs(a_).max() < 0.05 or a_.ndim != 2 or list(_sx.SFX).index("吸麵條") != 152:
                bad.append("sfx")
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 3.8, 4.4, 7.9):
                        o_ = _scn._FX["拉麵店"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["拉麵店"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("拉麵店")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf63(t_) != "日本和風":
                bad.append("hot")
            pz_ = Project.new("16:9")
            _bp(pz_, "拉麵店", phs_ * 3, None, "測試")
            if "音效：吸麵條" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            sc_ = [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "拉麵店"]
            if not sc_:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v363 bad={bad}")
        if bad:
            report.append("FAIL v363")

    def s_v364():
        """v3.64：聖誕花圈場景（各種比例、張數、時間點）、範本＋自動音效、配樂風格、聖誕節日範本。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot, autodirector as _ad64
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf64
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.3, 0.7, 1.2, 1.9, 3.1, 3.8, 4.4, 7.9):
                        o_ = _scn._FX["聖誕花圈"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["聖誕花圈"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("聖誕花圈")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf64(t_) != "聖誕鈴聲":
                bad.append("hot")
            if "聖誕花圈" not in _ad64.HOLIDAY_TPL["聖誕"]:
                bad.append("holiday")
            pz_ = Project.new("9:16")
            _bp(pz_, "聖誕花圈", phs_ * 3, None, "測試")
            if "音效：門鈴" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "聖誕花圈"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v364 bad={bad}")
        if bad:
            report.append("FAIL v364")

    def s_v365():
        """v3.65：Ctrl+Shift+A AI 補光（逆光→暗部提亮壓亮部、太暗→提亮、正常不動、再按拿掉）＋老照相館場景／範本／音效。"""
        bad = []
        try:
            import numpy as _np65
            from .model import History as _Hi65
            from PIL import Image as _Im65
            from . import scenes as _scn, hot as _hot, autodirector as _ad65, sfx as _sfx65
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf65
            a_ = _np65.full((240, 320, 3), 90, _np65.uint8)
            a_[:70] = 245
            a_[90:220, 90:230] = 45
            fs_ = {}
            for k_, arr_ in (("back", a_), ("dark", _np65.full((240, 320, 3), 35, _np65.uint8)),
                             ("ok", _np65.full((240, 320, 3), 135, _np65.uint8))):
                f_ = os.path.join(out, f"light_{k_}.png")
                _Im65.fromarray(arr_).save(f_)
                fs_[k_] = f_
            pp_ = Project.new("16:9")
            mt_ = pp_.main_track().id
            cs_ = [Clip("photo", mt_, j_ * 2.0, 2.0, fs_[k_]) for j_, k_ in enumerate(("back", "dark", "ok"))]
            pp_.clips += cs_
            saved_, hist_ = w.p, w.hist
            w.p, w.hist = pp_, _Hi65()
            try:
                w.sel = []
                w.backlight_fix_toggle()
                b_, d_, o_ = cs_
                if not (b_.shadows >= 0.4 and b_.highlights < 0):
                    bad.append(f"back {b_.shadows} {b_.highlights}")
                if not (d_.shadows > 0 and d_.brightness > 0):
                    bad.append(f"dark {d_.shadows} {d_.brightness}")
                if o_.shadows or o_.highlights or o_.brightness:
                    bad.append("ok changed")
                w.backlight_fix_toggle()
                if any(abs(c_.shadows) + abs(c_.highlights) + abs(c_.brightness) > 1e-6 for c_ in cs_):
                    bad.append("undo")
            finally:
                w.p, w.hist = saved_, hist_
                w.sel = []
                w.refresh_all()
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.9, 2.7, 3.1, 4.4, 7.9):
                        o_ = _scn._FX["老照相館"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["老照相館"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("老照相館")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf65(t_) != "懷舊華爾茲":
                bad.append("hot")
            if "老照相館" not in _ad65.HOLIDAY_TPL["新春"]:
                bad.append("holiday")
            x_ = _sfx65.SFX["鎂光燈"][1]()
            if _np65.isnan(x_).any() or abs(x_).max() < 0.1:
                bad.append("sfx")
            pz_ = Project.new("9:16")
            _bp(pz_, "老照相館", phs_ * 3, None, "測試")
            if "音效：鎂光燈" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v365 bad={bad}")
        if bad:
            report.append("FAIL v365")

    def s_v366():
        """v3.66：珍珠奶茶場景（各種比例、張數、時間點）、範本來杯珍奶＋自動音效、配樂風格。"""
        bad = []
        try:
            import numpy as _np66
            from . import scenes as _scn, hot as _hot, sfx as _sfx66
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf66
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 1.9, 2.7, 3.1, 4.4, 7.9):
                        o_ = _scn._FX["珍珠奶茶"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["珍珠奶茶"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            t_ = _hot.HOT.get("來杯珍奶")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf66(t_) != "輕快流行":
                bad.append("hot")
            x_ = _sfx66.SFX["珍奶戳吸管"][1]()
            if _np66.isnan(x_).any() or abs(x_).max() < 0.1:
                bad.append("sfx")
            pz_ = Project.new("16:9")
            _bp(pz_, "來杯珍奶", phs_ * 3, None, "測試")
            if "音效：珍奶戳吸管" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "珍珠奶茶"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v366 bad={bad}")
        if bad:
            report.append("FAIL v366")

    def s_v367():
        """v3.67：Ctrl+Shift+V 分散相似照片（真的照片＋改一點點的複本）、爆米花場景（各種比例、張數、時間點）、範本＋音效＋配樂。"""
        bad = []
        try:
            import numpy as _np67
            from PIL import Image as _Im67
            from . import scenes as _scn, hot as _hot, sfx as _sfx67, app_edit as _ae67
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf67
            from .model import History as _Hi67
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            # 兩組「很像」的照片：A A' A'' B C（A' 是 A 稍微調亮、A'' 是 A 平移幾個像素）
            from .demo import samples_all as _sa67
            src_ = [f_ for f_ in _sa67() if f_.lower().endswith(".jpg")][:3]
            if len(src_) >= 3:
                a_ = _np67.asarray(_Im67.open(src_[0]).convert("RGB").resize((320, 240)))
                fs_ = []
                for k_, arr_ in enumerate((a_, _np67.clip(a_.astype(int) + 12, 0, 255).astype(_np67.uint8), _np67.roll(a_, 3, 1),
                                           _np67.asarray(_Im67.open(src_[1]).convert("RGB").resize((320, 240))),
                                           _np67.asarray(_Im67.open(src_[2]).convert("RGB").resize((320, 240))))):
                    f_ = os.path.join(out, f"spread_{k_}.png")
                    _Im67.fromarray(arr_).save(f_)
                    fs_.append(f_)
                infos_ = [_ae67.spread_info(f_) for f_ in fs_]
                if _ae67.similar_pairs(infos_) < 2:
                    bad.append(f"pairs {_ae67.similar_pairs(infos_)}")
                pp_ = Project.new("16:9")
                mt_ = pp_.main_track().id
                cs_ = [Clip("photo", mt_, j_ * 2.0, 2.0, f_) for j_, f_ in enumerate(fs_)]
                pp_.clips += cs_
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pp_, _Hi67()
                try:
                    w.sel = [cs_[0].id]
                    w.spread_similar()
                    seq_ = sorted(cs_, key=lambda c_: c_.start)
                    new_ = [infos_[cs_.index(c_)] for c_ in seq_]
                    if _ae67.similar_pairs(new_) != 0:
                        bad.append("still similar " + str([cs_.index(c_) for c_ in seq_]))
                    if seq_[0] is not cs_[0] or abs(seq_[-1].end - 10.0) > 1e-6:
                        bad.append("order/len")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                    w.refresh_all()
            if _ae67.spread_similar_plan([None, None, None]) != [0, 1, 2]:
                bad.append("plan none")
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.1, 0.3, 0.6, 1.3, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX["爆米花"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["爆米花"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            from . import fx as _fx67
            if "拉鍊拉開" not in _fx67.TRANSITIONS:
                bad.append("zip not listed")
            for (W_, H_) in ((320, 180), (180, 320), (17, 9)):
                A_ = _np67.full((H_, W_, 3), 40, _np67.uint8)
                B_ = _np67.full((H_, W_, 3), 220, _np67.uint8)
                al_ = _np67.full((H_, W_), 255, _np67.uint8)
                for p_ in (0.0, 0.3, 0.6, 0.99, 1.0):
                    r_ = _fx67.transition("拉鍊拉開", (A_, al_), (B_, al_), p_, W_, H_)
                    rgb_ = r_[0] if isinstance(r_, tuple) else r_
                    if rgb_ is None or rgb_.shape[:2] != (H_, W_):
                        bad.append(f"zip {W_}x{H_} {p_}")
                    elif p_ == 1.0 and W_ > 100 and abs(float(rgb_.mean()) - 220) > 3:
                        bad.append(f"zip end {rgb_.mean()}")
            t_ = _hot.HOT.get("電影爆米花")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf67(t_) != "輕快流行":
                bad.append("hot")
            x_ = _sfx67.SFX["爆米花"][1]()
            if _np67.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            pz_ = Project.new("9:16")
            _bp(pz_, "電影爆米花", phs_ * 3, None, "測試")
            if "音效：爆米花" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "爆米花"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v367 bad={bad}")
        if bad:
            report.append("FAIL v367")

    def s_v368():
        """v3.68：種子開花場景（各種比例、張數、時間點）、範本＋音效＋配樂。"""
        bad = []
        try:
            import numpy as _np68
            from . import scenes as _scn, hot as _hot, sfx as _sfx68
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf68
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.1, 0.3, 0.6, 1.3, 1.9, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX["種子開花"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["種子開花"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (2560, 1080)):
                g_ = _scn._sdl_geo(W_, H_)
                if g_["fy"] - g_["pr"] * 1.5 < 0 or g_["fy"] + g_["pr"] * 1.2 > g_["top"]:
                    bad.append(f"geo {W_}x{H_}")
            from . import fx as _fx68
            if "花瓣飄過" not in _fx68.TRANSITIONS:
                bad.append("petal not listed")
            for (W_, H_) in ((320, 180), (180, 320), (17, 9)):
                A_ = _np68.full((H_, W_, 3), 40, _np68.uint8)
                B_ = _np68.full((H_, W_, 3), 220, _np68.uint8)
                al_ = _np68.full((H_, W_), 255, _np68.uint8)
                for p_ in (0.0, 0.3, 0.6, 0.99, 1.0):
                    r_ = _fx68.transition("花瓣飄過", (A_, al_), (B_, al_), p_, W_, H_)
                    rgb_ = r_[0] if isinstance(r_, tuple) else r_
                    if rgb_ is None or rgb_.shape[:2] != (H_, W_):
                        bad.append(f"petal {W_}x{H_} {p_}")
                    elif p_ == 1.0 and W_ > 100 and abs(float(rgb_.mean()) - 220) > 3:
                        bad.append(f"petal end {rgb_.mean()}")
            t_ = _hot.HOT.get("種子開花")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf68(t_) != "可愛童趣":
                bad.append("hot")
            x_ = _sfx68.SFX["發芽開花"][1]()
            if _np68.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            pz_ = Project.new("9:16")
            _bp(pz_, "種子開花", phs_ * 3, None, "測試")
            if "音效：發芽開花" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "種子開花"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v368 bad={bad}")
        if bad:
            report.append("FAIL v368")

    def s_v369():
        """v3.69：Ctrl+Shift+U 曝光壞掉的照片、玩具小火車場景（各種比例、張數、時間點）、範本＋音效＋配樂、泡泡升起轉場。"""
        bad = []
        try:
            import numpy as _np69
            from . import scenes as _scn, hot as _hot, sfx as _sfx69, fx as _fx69
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf69
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.1, 0.5, 0.9, 1.3, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX["玩具小火車"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["玩具小火車"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (2560, 1080)):
                g_ = _scn._trn_geo(W_, H_)
                if g_["cy"] - g_["pw"] * 0.5 < 0 or g_["cy"] + g_["pw"] * 0.5 > g_["ty"] or g_["ty"] > H_ * 0.95:
                    bad.append(f"geo {W_}x{H_}")
            if "泡泡升起" not in _fx69.TRANSITIONS:
                bad.append("bubble not listed")
            for (W_, H_) in ((320, 180), (180, 320), (17, 9)):
                A_ = _np69.full((H_, W_, 3), 40, _np69.uint8)
                B_ = _np69.full((H_, W_, 3), 220, _np69.uint8)
                al_ = _np69.full((H_, W_), 255, _np69.uint8)
                for p_ in (0.0, 0.3, 0.6, 0.99, 1.0):
                    r_ = _fx69.transition("泡泡升起", (A_, al_), (B_, al_), p_, W_, H_)
                    rgb_ = r_[0] if isinstance(r_, tuple) else r_
                    if rgb_ is None or rgb_.shape[:2] != (H_, W_):
                        bad.append(f"bubble {W_}x{H_} {p_}")
                    elif p_ >= 0.99 and W_ > 100 and abs(float(rgb_.mean()) - 220) > 3:
                        bad.append(f"bubble end {p_} {rgb_.mean()}")
                    elif p_ == 0.0 and W_ > 100 and abs(float(rgb_.mean()) - 40) > 3:
                        bad.append(f"bubble start {rgb_.mean()}")
            t_ = _hot.HOT.get("玩具小火車")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf69(t_) != "可愛童趣":
                bad.append("hot")
            x_ = _sfx69.SFX["玩具火車"][1]()
            if _np69.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            # Ctrl+Shift+U 曝光壞掉的照片
            from .model import History as _Hi69
            from PIL import Image as _Im69
            fs_ = {}
            rng_ = _np69.random.default_rng(5)
            for k_, arr_ in (("black", rng_.integers(0, 14, (240, 320, 3)).astype(_np69.uint8)),
                             ("white", _np69.full((240, 320, 3), 252, _np69.uint8)),
                             ("dim", _np69.full((240, 320, 3), 45, _np69.uint8)),
                             ("ok", rng_.integers(60, 200, (240, 320, 3)).astype(_np69.uint8))):
                f_ = os.path.join(out, f"expo_{k_}.png")
                _Im69.fromarray(arr_).save(f_)
                fs_[k_] = f_
            pe_ = Project.new("16:9")
            mt_ = pe_.main_track().id
            ce_ = [Clip("photo", mt_, j_ * 2.0, 2.0, fs_[k_]) for j_, k_ in enumerate(("black", "white", "dim", "ok"))]
            pe_.clips += ce_
            saved_, hist_ = w.p, w.hist
            w.p, w.hist = pe_, _Hi69()
            try:
                w.sel = []
                w.select_bad_exposure()
                if sorted(w.sel) != sorted([ce_[0].id, ce_[1].id]):
                    bad.append(f"expo sel {[c_.path[-9:] for c_ in ce_ if c_.id in w.sel]}")
            finally:
                w.p, w.hist = saved_, hist_
                w.sel = []
                w.refresh_all()
            pz_ = Project.new("16:9")
            _bp(pz_, "玩具小火車", phs_ * 3, None, "測試")
            if "音效：玩具火車" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "玩具小火車"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v369 bad={bad}")
        if bad:
            report.append("FAIL v369")

    def s_v370():
        """v3.70：摺紙對摺轉場、千紙鶴場景（各種比例、張數、時間點、版面不重疊）、範本＋音效＋配樂、Ctrl+Shift+I 無聊段落快轉。"""
        bad = []
        try:
            import numpy as _np70
            from . import scenes as _scn, hot as _hot, sfx as _sfx70
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf70
            from .app_edit import dull_span as _ds70, span_points as _sp70
            from .speed import curve_avg as _ca70
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.3, 0.9, 1.3, 1.7, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["千紙鶴"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["千紙鶴"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080)):
                g_ = _scn._ori_geo(W_, H_)
                top_ = g_["cy"] - g_["ph"] / 2 - g_["b"]
                l_, r_ = W_ / 2 - g_["pw"] / 2 - g_["b"], W_ / 2 + g_["pw"] / 2 + g_["b"]
                if top_ < H_ * 0.03 or g_["ty"] + g_["fs"] * 0.6 > H_:
                    bad.append(f"geo v {W_}x{H_}")
                if any(l_ - g_["cs"] * 0.55 < x_ < r_ + g_["cs"] * 0.55 for x_ in g_["xs"]):
                    bad.append(f"geo strings {W_}x{H_}")
                if any(y_ < g_["ty"] + g_["fs"] for y_ in g_["gy"]):
                    bad.append(f"geo garland {W_}x{H_}")
            from . import fx as _fx70
            if "摺紙對摺" not in _fx70.TRANSITIONS:
                bad.append("fold not listed")
            for (W_, H_) in ((320, 180), (180, 320), (17, 9)):
                A_ = _np70.full((H_, W_, 3), 40, _np70.uint8)
                B_ = _np70.full((H_, W_, 3), 220, _np70.uint8)
                al_ = _np70.full((H_, W_), 255, _np70.uint8)
                for p_ in (0.0, 0.2, 0.5, 0.8, 1.0):
                    r_ = _fx70.transition("摺紙對摺", (A_, al_), (B_, al_), p_, W_, H_)
                    rgb_ = r_[0] if isinstance(r_, tuple) else r_
                    if rgb_ is None or rgb_.shape[:2] != (H_, W_):
                        bad.append(f"fold {W_}x{H_} {p_}")
                    elif p_ == 1.0 and abs(float(rgb_.mean()) - 220) > 1:
                        bad.append(f"fold end {rgb_.mean()}")
                    elif p_ == 0.0 and abs(float(rgb_.mean()) - 40) > 1:
                        bad.append(f"fold start {rgb_.mean()}")
            t_ = _hot.HOT.get("千紙鶴祝福")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf70(t_) != "感人鋼琴":
                bad.append("hot")
            x_ = _sfx70.SFX["紙鶴展翅"][1]()
            if _np70.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            pz_ = Project.new("16:9")
            _bp(pz_, "千紙鶴祝福", phs_ * 3, None, "測試")
            if "音效：紙鶴展翅" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "千紙鶴"]:
                bad.append("no scene clip")
            # 無聊段：取樣 (秒, 清楚, 亮度, 手震, 人臉, 變化, 聲音)
            smp_ = [(k_ / 6, 100, 120, 0.2, 0, (1.0 if 3 <= k_ / 6 <= 7 else 12.0), (0.1 if 3 <= k_ / 6 <= 7 else 0.8)) for k_ in range(0, 61)]
            ab_ = _ds70(smp_, 0.0, 10.0)
            if not ab_ or abs(ab_[0] - 3) > 0.3 or abs(ab_[1] - 7) > 0.3:
                bad.append(f"dull_span {ab_}")
            if _ds70([(k_ / 6, 100, 120, 0.2, 0, 12.0, 0.8) for k_ in range(61)], 0.0, 10.0) is not None:
                bad.append("dull busy")
            if _ds70([(k_ / 6, 100, 120, 0.2, 1, 1.0, 0.1) for k_ in range(61)], 0.0, 10.0) is not None:
                bad.append("dull face")
            pts_ = _sp70(10.0, 3.0, 7.0, 3.0)
            nd_ = 10.0 / _ca70(pts_)
            if not pts_ or not (6.6 < nd_ < 8.0):
                bad.append(f"span_points {nd_}")
            vids_ = [m for m in w.p.media if m.lower().endswith(".mp4")]
            if vids_:
                from .model import History as _Hi70
                pv_ = Project.new("16:9")
                mt_ = pv_.main_track().id
                cv_ = Clip("video", mt_, 0.0, 6.0, vids_[0])
                ca_ = Clip("photo", mt_, 6.0, 2.0, phs_[0])
                pv_.clips += [cv_, ca_]
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pv_, _Hi70()
                try:
                    n_, sv_ = w.apply_dull_speed({cv_.id: (cv_.src_in + 1.0, cv_.src_in + 4.5)})
                    if n_ != 1 or not (1.5 < sv_ < 2.8) or abs(ca_.start - cv_.dur) > 0.02:
                        bad.append(f"dull apply {n_} {sv_} {ca_.start} {cv_.dur}")
                    w.sel = []
                    w.dull_speed_toggle()                  # 再按改回
                    if cv_.speed_curve or abs(cv_.dur - 6.0) > 0.02 or abs(ca_.start - 6.0) > 0.02:
                        bad.append(f"dull undo {cv_.dur} {ca_.start}")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                    w.refresh_all()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v370 bad={bad}")
        if bad:
            report.append("FAIL v370")

    def s_v3_71():
        """v3.71：Ctrl+Shift+W 裁黑邊、新年願望清單場景（各種比例、張數、時間點、版面不超出紙）、範本＋音效＋配樂＋跨年節日範本。"""
        bad = []
        try:
            import numpy as _np71
            from . import scenes as _scn, hot as _hot, sfx as _sfx71, autodirector as _ad71
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf71
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX["新年願望清單"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["新年願望清單"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080)):
                g_ = _scn._wsl_geo(W_, H_)
                px0_, py0_, px1_, py1_ = g_["paper"]
                cx_, cy_ = g_["pc"]
                ph_ = g_["pw"] * 0.75 + g_["pw"] * 0.25
                if cx_ - g_["pw"] / 2 < px0_ or cx_ + g_["pw"] / 2 > px1_ or cy_ - ph_ / 2 < py0_ or cy_ + ph_ / 2 > py1_ + 2:
                    bad.append(f"geo photo {W_}x{H_}")
                if not g_["land"] and cy_ - ph_ / 2 < g_["ly1"] - 2:
                    bad.append(f"geo overlap {W_}x{H_}")
                if g_["land"] and cx_ - g_["pw"] / 2 < g_["lx1"]:
                    bad.append(f"geo overlap {W_}x{H_}")
            t_ = _hot.HOT.get("新年願望清單")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf71(t_) != "新年倒數":
                bad.append("hot")
            if "新年願望清單" not in _ad71.HOLIDAY_TPL.get("跨年", []):
                bad.append("holiday")
            x_ = _sfx71.SFX["筆打勾"][1]()
            if _np71.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            pz_ = Project.new("16:9")
            _bp(pz_, "新年願望清單", phs_ * 3, None, "測試")
            if "音效：筆打勾" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "新年願望清單"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        try:                                               # Ctrl+Shift+W 裁黑邊
            import numpy as _np71b
            from PIL import Image as _Im71
            from .app_edit import bar_crop as _bc71
            from .model import History as _Hi71
            rng_ = _np71b.random.default_rng(7)
            lb_ = rng_.integers(40, 220, (270, 480, 3)).astype(_np71b.uint8)
            lb_[:34] = 3
            lb_[-34:] = 5
            pb_ = rng_.integers(40, 220, (270, 480, 3)).astype(_np71b.uint8)
            pb_[:, :150] = 0
            pb_[:, -150:] = 6
            sky_ = rng_.integers(40, 220, (270, 480, 3)).astype(_np71b.uint8)
            sky_[:60] = 4                                  # 只有上面暗（夜空）不算
            r1_, r2_, r3_ = _bc71([lb_]), _bc71([pb_]), _bc71([sky_])
            if not r1_ or abs(r1_[1] - 0.13) > 0.02 or r1_[0] or not r2_ or abs(r2_[0] - 0.316) > 0.02 or r3_ is not None \
                    or _bc71([_np71b.zeros((270, 480, 3), _np71b.uint8)]) is not None:
                bad.append(f"bar_crop {r1_} {r2_} {r3_}")
            f_ = os.path.join(out, "bars_lb.png")
            _Im71.fromarray(lb_).save(f_)
            pb2_ = Project.new("16:9")
            cb_ = Clip("photo", pb2_.main_track().id, 0.0, 2.0, f_)
            pb2_.clips.append(cb_)
            saved_, hist_ = w.p, w.hist
            w.p, w.hist = pb2_, _Hi71()
            try:
                if w.apply_bar_crop({cb_.id: r1_}) != 1 or abs(cb_.crop_t - r1_[1]) > 1e-6:
                    bad.append("bar apply")
                w.sel = []
                w.black_bars_toggle()                      # 再按改回
                if cb_.crop_t or cb_.crop_b:
                    bad.append("bar undo")
            finally:
                w.p, w.hist = saved_, hist_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("bars exception " + traceback.format_exc()[-400:])
        report.append(f"v3_71 bad={bad}")
        if bad:
            report.append("FAIL v3_71")

    def s_v372():
        """v3.72：立體賀卡場景（橫式左右打開、很高的直式上下打開；各種比例、張數、時間點、版面不超出）、範本＋音效＋聖誕節日範本。"""
        bad = []
        try:
            import numpy as _np72
            from . import scenes as _scn, hot as _hot, sfx as _sfx72, autodirector as _ad72
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf72
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 4.4, 7.9):
                        o_ = _scn._FX["立體賀卡"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["立體賀卡"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080)):
                g_ = _scn._puc_geo(W_, H_)
                if g_["vert"]:
                    ok_ = g_["cy"] - g_["vh"] > H_ * 0.03 and g_["vw"] < W_ and g_["ty"] + g_["fs"] * 0.6 < H_ \
                        and g_["ph"] < g_["vh"] * 2 * 0.5
                else:
                    ok_ = g_["cy"] - g_["ch"] / 2 > 0 and g_["ow"] < W_ and g_["ty"] + g_["fs"] * 0.6 < H_ \
                        and g_["pcy"] + g_["ph"] / 2 < g_["ty"] - g_["fs"] * 0.5
                if not ok_:
                    bad.append(f"geo {W_}x{H_}")
            if not _scn._puc_geo(1080, 1920)["vert"] or _scn._puc_geo(1920, 1080)["vert"]:
                bad.append("vert flag")
            t_ = _hot.HOT.get("立體賀卡")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf72(t_) != "聖誕鈴聲":
                bad.append("hot")
            if "立體賀卡" not in _ad72.HOLIDAY_TPL.get("聖誕", []):
                bad.append("holiday")
            x_ = _sfx72.SFX["賀卡打開"][1]()
            if _np72.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2 or _sfx72.SFX["賀卡打開"][0] not in _sfx72.CATS:
                bad.append("sfx")
            pz_ = Project.new("9:16")
            _bp(pz_, "立體賀卡", phs_ * 3, None, "測試")
            if "音效：賀卡打開" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "立體賀卡"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v372 bad={bad}")
        if bad:
            report.append("FAIL v372")

    def s_v373():
        """v3.73：烤餅乾場景（各種比例、張數、時間點、餅乾和盤子不重疊）、範本＋音效＋配樂。"""
        bad = []
        try:
            import numpy as _np73
            from . import scenes as _scn, hot as _hot, sfx as _sfx73
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf73
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["烤餅乾"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["烤餅乾"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080)):
                g_ = _scn._cky_geo(W_, H_)
                cx_, cy_ = g_["c"]
                px_, py_, pr_ = g_["plate"]
                D_ = g_["D"]
                if g_["land"]:
                    ok_ = cx_ + D_ * 0.63 < px_ - pr_ and px_ + pr_ < W_ and cy_ - D_ * 0.59 > 0
                else:
                    ok_ = g_["ty"] + g_["fs"] * 0.6 < py_ - pr_ and py_ + pr_ < H_ and cy_ - D_ * 0.59 > 0
                if not ok_ or pr_ < min(W_, H_) * 0.12:
                    bad.append(f"geo {W_}x{H_}")
            t_ = _hot.HOT.get("一起烤餅乾")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf73(t_) != "溫馨木吉他":
                bad.append("hot")
            x_ = _sfx73.SFX["烤餅乾"][1]()
            if _np73.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            pz_ = Project.new("16:9")
            _bp(pz_, "一起烤餅乾", phs_ * 3, None, "測試")
            if "音效：烤餅乾" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "烤餅乾"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v373 bad={bad}")
        if bad:
            report.append("FAIL v373")

    def s_v374():
        """v3.74：Ctrl+Shift+Q 直式字幕安全範圍（safe_shift 計算、真的移動、橫式不動、再按改回）。"""
        bad = []
        try:
            from .app_edit import safe_shift as _ss74
            from .model import History as _Hi74
            if _ss74((100, 300, 400, 400), 540, 960) != (0.0, 0.0):
                bad.append("ss center")
            dx_, dy_ = _ss74((100, 860, 400, 930), 540, 960)
            if dx_ != 0 or not (930 + dy_ <= 960 * 0.77 + 0.01) or dy_ >= 0:
                bad.append(f"ss bottom {dx_} {dy_}")
            dx_, dy_ = _ss74((200, 600, 520, 700), 540, 960)
            if not (520 + dx_ <= 540 * 0.85 + 0.01):
                bad.append(f"ss right {dx_}")
            dx_, dy_ = _ss74((100, 20, 400, 80), 540, 960)
            if dy_ <= 0:
                bad.append("ss top")
            pq_ = Project.new("9:16")
            tt_ = pq_.add_track("text") if hasattr(pq_, "add_track") else None
            tid_ = tt_.id if tt_ is not None and hasattr(tt_, "id") else pq_.main_track().id
            low_ = Clip("text", tid_, 0.0, 3.0)
            low_.text, low_.y = "測試字幕在很下面", 0.42
            mid_ = Clip("text", tid_, 3.0, 3.0)
            mid_.text, mid_.y = "中間的字", 0.0
            pq_.clips += [low_, mid_]
            saved_, hist_ = w.p, w.hist
            w.p, w.hist = pq_, _Hi74()
            try:
                w.sel = []
                w.safe_zone_toggle()
                if not (low_.y < 0.27) or abs(mid_.y) > 1e-6:
                    bad.append(f"safe move {low_.y} {mid_.y}")
                w.safe_zone_toggle()
                if abs(low_.y - 0.42) > 1e-6:
                    bad.append(f"safe undo {low_.y}")
                ph_ = Project.new("16:9")
                lh_ = Clip("text", ph_.main_track().id, 0.0, 3.0)
                lh_.text, lh_.y = "橫式", 0.42
                ph_.clips.append(lh_)
                w.p = ph_
                w.safe_zone_toggle()
                if abs(lh_.y - 0.42) > 1e-6:
                    bad.append("safe landscape moved")
            finally:
                w.p, w.hist = saved_, hist_
                w.sel = []
                w.refresh_all()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v374 bad={bad}")
        if bad:
            report.append("FAIL v374")

    def s_v375():
        """v3.75：照片方塊、福到了 場景（各種比例、張數、時間點、方塊不碰到字、菱形在畫面內）、範本＋音效＋配樂＋節日。"""
        bad = []
        try:
            import numpy as _np75
            from . import scenes as _scn, hot as _hot, sfx as _sfx75, autodirector as _ad75
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf75
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for sc_ in ("照片方塊", "福到了"):
                for nm_ in (1, 3, 7):
                    for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                        for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                            o_ = _scn._FX[sc_](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES[sc_][1], 3))
                            if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                                bad.append(f"{sc_} {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080)):
                g_ = _scn._cube_geo(W_, H_)
                for yaw_ in (0.0, 0.4, 0.785):
                    x0_, y0_, x1_, y1_ = _scn._cube_bbox(g_, yaw_)
                    if x0_ < 0 or x1_ > W_ or y0_ < 0 or y1_ + g_["S"] * 0.02 > g_["ty"] - g_["fs"] * 0.5:
                        bad.append(f"cube geo {W_}x{H_} {yaw_}")
                f_ = _scn._fu_geo(W_, H_)
                cx_, cy_ = f_["c"]
                D_ = f_["D"]
                if cx_ - D_ / 2 < 0 or cx_ + D_ / 2 > W_ or cy_ - D_ / 2 < H_ * 0.08 or cy_ + D_ / 2 > f_["ty"] - f_["fs"] * 0.4 \
                        or f_["ty"] + f_["fs"] * 0.5 > H_:
                    bad.append(f"fu geo {W_}x{H_}")
            for nm_, sty_ in (("照片方塊", "輕快流行"), ("福到了", "新春喜氣")):
                t_ = _hot.HOT.get(nm_)
                if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf75(t_) != sty_:
                    bad.append("hot " + nm_)
            if "福到了" not in _ad75.HOLIDAY_TPL["新春"]:
                bad.append("holiday")
            for nm_ in ("方塊翻轉", "福到了"):
                x_ = _sfx75.SFX[nm_][1]()
                if _np75.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                    bad.append("sfx " + nm_)
            for tn_, sn_, fx_ in (("照片方塊", "照片方塊", "方塊翻轉"), ("福到了", "福到了", "福到了")):
                pz_ = Project.new("16:9")
                _bp(pz_, tn_, phs_ * 3, None, "測試")
                if "音效：" + fx_ not in [c_.name for c_ in pz_.clips]:
                    bad.append("sfx in tpl " + tn_)
                if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == sn_]:
                    bad.append("no scene clip " + tn_)
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v375 bad={bad}")
        if bad:
            report.append("FAIL v375")

    def s_v376():
        """v3.76：衝浪板場景（各種比例、張數、時間點、板子插在沙上、字在畫面內不碰板子）、範本＋音效、配樂雷鬼假期。"""
        bad = []
        try:
            import numpy as _np76
            from . import scenes as _scn, hot as _hot, sfx as _sfx76, musicgen as _mg76
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf76
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["衝浪板"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["衝浪板"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080)):
                g_ = _scn._srf_geo(W_, H_)
                top_ = g_["base"] - g_["bh"] * 0.88
                bx0_, bx1_ = g_["cx"] - g_["bw"] / 2, g_["cx"] + g_["bw"] / 2
                if not (g_["sand"] < g_["base"] < H_) or top_ < 0 or bx0_ < 0 or bx1_ > W_:
                    bad.append(f"geo board {W_}x{H_}")
                if g_["land"]:
                    ok_ = g_["tx"] - g_["tw"] / 2 > bx1_ and g_["tx"] + g_["tw"] / 2 <= W_ * 1.001
                else:
                    ok_ = g_["ty"] + g_["fs"] * 0.6 < top_ and g_["ty"] - g_["fs"] * 0.6 > 0
                if not ok_:
                    bad.append(f"geo text {W_}x{H_}")
            t_ = _hot.HOT.get("衝浪假期")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf76(t_) != "雷鬼假期":
                bad.append("hot")
            x_ = _sfx76.SFX["衝浪板"][1]()
            if _np76.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            st_ = _mg76.generate("雷鬼假期", 12, 3)
            if _np76.isnan(st_).any() or abs(st_).max() < 0.1 or st_.shape[0] < 12 * 44100 * 0.9 or "雷鬼假期" not in _mg76.NAMES:
                bad.append("music")
            pz_ = Project.new("9:16")
            _bp(pz_, "衝浪假期", phs_ * 3, None, "測試")
            if "音效：衝浪板" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "衝浪板"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v376 bad={bad}")
        if bad:
            report.append("FAIL v376")

    def s_v377():
        """v3.77：Ctrl+Shift+Y 文字卡拍子（snap_text_times 計算、真的移動、字幕軌不動、再按改回）。"""
        bad = []
        try:
            from .app_edit import snap_text_times as _st77
            from .model import History as _Hi77
            bt_ = [k * 0.5 for k in range(40)]
            sg_ = [k * 2.0 for k in range(10)]
            r_ = _st77([(1.9, 2.2), (5.2, 0.3), (12.0, 1.0), (30.0, 2.0)], bt_, sg_)
            if r_[0] != (2.0, 2.0) or abs(r_[1][0] - 5.0) > 1e-6 or r_[1][1] < 0.4 or r_[2] != (12.0, 1.0) or r_[3] != (30.0, 2.0):
                bad.append(f"calc {r_}")
            pq_ = Project.new("16:9")
            tt_ = pq_.add_track("text")
            a_ = Clip("text", tt_.id, 1.85, 2.3)
            a_.text = "標題"
            s_ = Clip("text", pq_.subtitle_track().id, 1.85, 2.3)
            s_.text = "字幕"
            pq_.clips += [a_, s_]
            saved_, hist_, bm_ = w.p, w.hist, w.timeline.beat_marks
            w.p, w.hist = pq_, _Hi77()
            w.timeline.beat_marks = lambda: [(t_, abs(t_ % 2.0) < 1e-6) for t_ in bt_]
            try:
                w.sel = []
                w.text_beat_toggle()
                if (a_.start, a_.dur) != (2.0, 2.0) or (s_.start, s_.dur) != (1.85, 2.3):
                    bad.append(f"toggle on {(a_.start, a_.dur)} {(s_.start, s_.dur)}")
                w.text_beat_toggle()
                if (a_.start, a_.dur) != (1.85, 2.3):
                    bad.append("toggle off")
            finally:
                w.p, w.hist = saved_, hist_
                del w.timeline.beat_marks
                w.sel = []
                w.after_edit()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v377 bad={bad}")
        if bad:
            report.append("FAIL v377")

    def s_v378():
        """v3.78：熱可可場景（各比例、張數、時間點、杯子在畫面內、字不碰照片和杯子）、範本＋音效、熱氣蒸散轉場。"""
        bad = []
        try:
            import numpy as _np78
            from . import scenes as _scn, hot as _hot, sfx as _sfx78, fx as _fx78
            from .tpl2 import build_pro as _bp
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["熱可可"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["熱可可"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080)):
                g_ = _scn._hcc_geo(W_, H_)
                mug_, _ry, hx_ = _scn._hcc_mug(g_["mw"])
                ml_ = g_["mcx"] - hx_ - g_["mw"] / 2
                mr_ = g_["mcx"] + g_["mw"] / 2
                cw_, ch_ = g_["pw"] * 1.1, g_["pw"] * 1.0
                cl_, cr_ = g_["pcx"] - cw_ / 2, g_["pcx"] + cw_ / 2
                ct_, cb_ = g_["pcy"] - ch_ / 2, g_["pcy"] + ch_ / 2
                if ml_ < 0 or mr_ > W_ or g_["mbase"] > H_ or g_["mtop"] < 0:
                    bad.append(f"geo mug {W_}x{H_}")
                if cl_ < 0 or cr_ > W_ or ct_ < 0 or cb_ > H_:
                    bad.append(f"geo card {W_}x{H_}")
                tl_, tr_ = g_["tx"] - g_["tw"] / 2, g_["tx"] + g_["tw"] / 2
                tt_, tb_ = g_["ty"] - g_["fs"] * 0.6, g_["ty"] + g_["fs"] * 0.6
                if tl_ < 0 or tr_ > W_ or tb_ > H_ or tt_ < cb_:
                    bad.append(f"geo text {W_}x{H_}")
                if g_["land"] and tl_ < mr_:
                    bad.append(f"geo text-mug {W_}x{H_}")
                if not g_["land"] and tb_ > g_["mtop"]:
                    bad.append(f"geo text-mug {W_}x{H_}")
            t_ = _hot.HOT.get("暖暖熱可可")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            x_ = _sfx78.SFX["熱可可"][1]()
            if _np78.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            pz_ = Project.new("9:16")
            _bp(pz_, "暖暖熱可可", phs_ * 3, None, "測試")
            if "音效：熱可可" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "熱可可"]:
                bad.append("no scene clip")
            if "熱氣蒸散" not in _fx78.TRANSITIONS or len(set(_fx78.TRANSITIONS)) != len(_fx78.TRANSITIONS):
                bad.append("transition list")
            for (W_, H_) in ((64, 36), (36, 64), (17, 9)):
                A_ = _np78.random.default_rng(1).integers(0, 255, (H_, W_, 3)).astype(_np78.uint8)
                B_ = _np78.zeros((H_, W_, 3), _np78.uint8)
                a_ = _np78.full((H_, W_), 255, _np78.uint8)
                for p_ in (0.0, 0.3, 0.5, 0.8, 1.0):
                    r_ = _fx78.transition("熱氣蒸散", (A_, a_), (B_, a_), p_, W_, H_)
                    rr_ = r_[0] if isinstance(r_, tuple) else r_
                    if rr_ is None or rr_.shape[:2] != (H_, W_):
                        bad.append(f"trans {W_}x{H_} {p_}")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v378 bad={bad}")
        if bad:
            report.append("FAIL v378")

    def s_v379():
        """v3.79：雨中撐傘場景（各比例、張數、時間點、傘在畫面內、字不碰傘）、範本＋音效。"""
        bad = []
        try:
            import numpy as _np79
            from . import scenes as _scn, hot as _hot, sfx as _sfx79
            from .tpl2 import build_pro as _bp
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["雨中撐傘"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["雨中撐傘"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080)):
                g_ = _scn._umb_geo(W_, H_)
                l_, r_ = g_["cx"] - g_["cw"] / 2, g_["cx"] + g_["cw"] / 2
                b_ = g_["top"] + g_["ch"] * 1.12
                if l_ < 0 or r_ > W_ or g_["top"] < 0 or g_["hb"] > H_:
                    bad.append(f"geo umbrella {W_}x{H_}")
                tl_, tr_ = g_["tx"] - g_["tw"] / 2, g_["tx"] + g_["tw"] / 2
                tt_, tb_ = g_["ty"] - g_["fs"] * 0.6, g_["ty"] + g_["fs"] * 0.6
                if tl_ < 0 or tr_ > W_ or tb_ > H_ or tt_ < 0:
                    bad.append(f"geo text {W_}x{H_}")
                if (g_["land"] and tl_ < r_) or (not g_["land"] and tt_ < g_["hb"]):
                    bad.append(f"geo text-umbrella {W_}x{H_}")
            t_ = _hot.HOT.get("雨中撐傘")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            x_ = _sfx79.SFX["撐傘"][1]()
            if _np79.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            pz_ = Project.new("16:9")
            _bp(pz_, "雨中撐傘", phs_ * 3, None, "測試")
            if "音效：撐傘" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "雨中撐傘"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v379 bad={bad}")
        if bad:
            report.append("FAIL v379")

    def s_v380():
        """v3.80：冰淇淋甜筒場景（各比例、張數、時間點、甜筒在畫面內、字不碰甜筒）、範本＋音效。"""
        bad = []
        try:
            import numpy as _np80
            from . import scenes as _scn, hot as _hot, sfx as _sfx80
            from .tpl2 import build_pro as _bp
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["冰淇淋甜筒"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["冰淇淋甜筒"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080)):
                g_ = _scn._icc_geo(W_, H_)
                l_, r_ = g_["cx"] - g_["r"], g_["cx"] + g_["r"]
                if l_ < 0 or r_ > W_ or g_["cy"] - g_["r"] < H_ * 0.08 or g_["counter"] > H_:
                    bad.append(f"geo cone {W_}x{H_}")
                tl_, tr_ = g_["tx"] - g_["tw"] / 2, g_["tx"] + g_["tw"] / 2
                tt_, tb_ = g_["ty"] - g_["fs"] * 0.6, g_["ty"] + g_["fs"] * 0.6
                if tl_ < 0 or tr_ > W_ or tb_ > H_ or tt_ < 0:
                    bad.append(f"geo text {W_}x{H_}")
                if (g_["land"] and tl_ < r_) or (not g_["land"] and tt_ < g_["counter"]):
                    bad.append(f"geo text-cone {W_}x{H_}")
            t_ = _hot.HOT.get("甜筒冰淇淋")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            x_ = _sfx80.SFX["冰淇淋"][1]()
            if _np80.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            pz_ = Project.new("16:9")
            _bp(pz_, "甜筒冰淇淋", phs_ * 3, None, "測試")
            if "音效：冰淇淋" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "冰淇淋甜筒"]:
                bad.append("no scene clip")
            from . import fx as _fx80
            if "融化滴落" not in _fx80.TRANSITIONS or len(set(_fx80.TRANSITIONS)) != len(_fx80.TRANSITIONS):
                bad.append("transition list")
            for (W_, H_) in ((64, 36), (36, 64), (17, 9), (3, 2)):
                A_ = _np80.random.default_rng(1).integers(0, 255, (H_, W_, 3)).astype(_np80.uint8)
                B_ = _np80.zeros((H_, W_, 3), _np80.uint8)
                a_ = _np80.full((H_, W_), 255, _np80.uint8)
                for p_ in (0.0, 0.3, 0.5, 0.8, 1.0):
                    r_ = _fx80.transition("融化滴落", (A_, a_), (B_, a_), p_, W_, H_)
                    rr_ = r_[0] if isinstance(r_, tuple) else r_
                    if rr_ is None or rr_.shape[:2] != (H_, W_):
                        bad.append(f"trans {W_}x{H_} {p_}")
                    elif p_ == 1.0 and rr_[..., :3].max() > 0:
                        bad.append(f"trans end {W_}x{H_}")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v380 bad={bad}")
        if bad:
            report.append("FAIL v380")

    def s_v3101():
        """v3.101：年度報告場景（各比例、時間點；統計從照片 EXIF/GPS 算）、範本＋音效。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot
            from .tpl2 import build_pro as _bp
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            txt_ = _scn.SCENES["年度報告"][1].replace("{year}", "2026")
            for nm_ in (1, 3, 8):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.5, 1.9, 2.1, 4.1, 6.1, 8.1, 10.1, 11.9):
                        o_ = _scn._FX["年度報告"](_scn.Ctx((phs_ * 8)[:nm_], W_, H_, lt_, 12, 0.5, txt_, 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            n_, pl_, mo_, kn_ = _scn._yrp_stats(phs_ * 2)
            if n_ != len(phs_ * 2) or len(mo_) != 12:
                bad.append(f"stats {n_} {len(mo_)}")
            t_ = _hot.HOT.get("年度報告")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            pz_ = Project.new("9:16")
            _bp(pz_, "年度報告", phs_ * 3, None, "測試")
            if "音效：啵" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if len([c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "年度報告"]) != 1:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v3101 bad={bad}")
        if bad:
            report.append("FAIL v3101")

    def s_v397():
        """v3.97：電影預告場景（各比例、張數、時間點；最後一段是片尾字；字卡段是黑畫面）、範本＋音效。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf97
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 6):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["電影預告"](_scn.Ctx((phs_ * 6)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["電影預告"][1], 3))
                        if o_.shape[:2] != (H_, W_):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            card_ = _scn._FX["電影預告"](_scn.Ctx(phs_[:1] * 3, 320, 180, 0.6, 12, 0.5, "一|二|三|片尾", 3))
            shot_ = _scn._FX["電影預告"](_scn.Ctx(phs_[:1] * 3, 320, 180, 3.0, 12, 0.5, "一|二|三|片尾", 3))
            if not (card_.mean() < 25 < shot_.mean() or shot_.std() > card_.std() * 1.5):
                bad.append(f"card/shot {card_.mean():.1f} {shot_.mean():.1f}")
            if shot_[:10].max() > 10:                               # 寬銀幕上下黑邊
                bad.append("letterbox")
            t_ = _hot.HOT.get("電影預告片")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf97(t_) != "電影史詩":
                bad.append("hot")
            pz_ = Project.new("16:9")
            _bp(pz_, "電影預告片", phs_ * 3, None, "測試")
            if "音效：電影重低音" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "電影預告"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        try:                                                     # v3.98：景點地名
            from .places import nearest as _nr98, CITIES as _C98
            if _nr98(25.109, 121.845) != "九份" or _nr98(25.033, 121.565) != "台北" or _nr98(43.34, 142.38) != "富良野" \
                    or len({c_[0] for c_ in _C98}) != len(_C98):
                bad.append("places 98")
        except Exception:
            bad.append("places exception " + traceback.format_exc()[-300:])
        try:                                                     # v3.99：元素 彩紙砲
            from . import elements as _el99
            if "彩紙砲" not in _el99.ELEMENTS:
                bad.append("element missing")
            else:
                for (W_, H_) in ((320, 180), (180, 320), (40, 24), (10, 18)):
                    for t_ in (0.0, 0.3, 1.0, 2.0, 2.6, 3.3):
                        o_ = _el99.render("彩紙砲", t_, 6, W_, H_)
                        if o_.shape != (H_, W_, 4):
                            bad.append(f"element shape {W_}x{H_}")
                if _el99.render("彩紙砲", 0.8, 6, 320, 180)[:, :, 3].mean() < 2:
                    bad.append("element empty")
        except Exception:
            bad.append("element exception " + traceback.format_exc()[-300:])
        try:                                                     # v3.100：配樂 搖籃曲
            import numpy as _np100
            from . import musicgen as _mg100, hot as _hot100
            from .app_more import _style_for as _sf100
            st_ = _mg100.generate("搖籃曲", 12, 2)
            if _np100.isnan(st_).any() or abs(st_).max() < 0.1 or "搖籃曲" not in _mg100.NAMES:
                bad.append("musicgen 搖籃曲")
            if _sf100(_hot100.HOT["寶寶誕生卡"]) != "搖籃曲":
                bad.append("style 寶寶誕生卡")
        except Exception:
            bad.append("lullaby exception " + traceback.format_exc()[-300:])
        report.append(f"v397 bad={bad}")
        if bad:
            report.append("FAIL v397")

    def s_v396():
        """v3.96：形狀卡點場景（各比例、張數、時間點、6 種形狀都畫得出來、字和形狀不重疊）、範本＋音效。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot
            from .tpl2 import build_pro as _bp
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 8):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["形狀卡點"](_scn.Ctx((phs_ * 8)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["形狀卡點"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for k_ in _scn._SHP_KINDS:
                pts_ = _scn._shp_poly(k_, 100, 100, 50, 0.3)
                if len(pts_) < 4 or max(abs(p_[0] - 100) for p_ in pts_) > 56 or max(abs(p_[1] - 100) for p_ in pts_) > 58:
                    bad.append(f"shape {k_}")
            t_ = _hot.HOT.get("形狀卡點")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            pz_ = Project.new("9:16")
            _bp(pz_, "形狀卡點", phs_ * 3, None, "測試")
            if "音效：啵" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "形狀卡點"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v396 bad={bad}")
        if bad:
            report.append("FAIL v396")

    def s_v395():
        """v3.95：幻燈片場景（各比例、張數、時間點、布幕在畫面內、字在布幕和放映機之間）、範本＋音效。"""
        bad = []
        try:
            import numpy as _np95
            from . import scenes as _scn, hot as _hot, sfx as _sfx95
            from .tpl2 import build_pro as _bp
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 9):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.1, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["幻燈片"](_scn.Ctx((phs_ * 9)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["幻燈片"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080), (1080, 1350)):
                g_ = _scn._sld_geo(W_, H_)
                if g_["cx"] - g_["sw"] / 2 < 0 or g_["cx"] + g_["sw"] / 2 > W_ or g_["cy"] - g_["sh"] / 2 < H_ * 0.03:
                    bad.append(f"geo screen {W_}x{H_}")
                if not (g_["cy"] + g_["sh"] / 2 < g_["ty"] - g_["fs"] * 0.5 and g_["ty"] + g_["fs"] * 0.5 < g_["py"] - g_["S"] * 0.05):
                    bad.append(f"geo text {W_}x{H_}")
            t_ = _hot.HOT.get("老幻燈片")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            x_ = _sfx95.SFX["幻燈機"][1]()
            if _np95.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            pz_ = Project.new("16:9")
            _bp(pz_, "老幻燈片", phs_ * 3, None, "測試")
            if "音效：幻燈機" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "幻燈片"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v395 bad={bad}")
        if bad:
            report.append("FAIL v395")

    def s_v394():
        """v3.94：回憶上色場景（各比例、張數、時間點、老照片→彩色真的變、卡片在畫面內）、範本＋音效。"""
        bad = []
        try:
            import numpy as _np94
            from . import scenes as _scn, hot as _hot
            from .tpl2 import build_pro as _bp
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            txt_ = _scn.SCENES["回憶上色"][1].replace("{then}", "1988").replace("{year}", "2026")
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["回憶上色"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, txt_, 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            a_ = _scn._FX["回憶上色"](_scn.Ctx(phs_[:1], 320, 180, 0.2, 8, 0.5, txt_, 3)).astype(_np94.float32)
            b_ = _scn._FX["回憶上色"](_scn.Ctx(phs_[:1], 320, 180, 7.5, 8, 0.5, txt_, 3)).astype(_np94.float32)
            def sat_(im_):                                       # 顏色變化（老照片只有一種色調 → 小）
                r_ = im_[30:120, 80:240].reshape(-1, 3) + 1.0
                ch_ = _np94.stack([r_[:, 0] / r_.sum(1), r_[:, 2] / r_.sum(1)], 1)
                return float(ch_.std(0).sum())
            if not sat_(a_) < sat_(b_):
                bad.append(f"colorize {sat_(a_):.1f} {sat_(b_):.1f}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080), (1080, 1350)):
                g_ = _scn._clr_geo(W_, H_)
                if g_["cx"] - g_["cw"] * 0.52 < 0 or g_["cx"] + g_["cw"] * 0.52 > W_ or g_["cy"] - g_["ch"] * 0.52 < 0 or \
                        g_["ty"] - g_["fs"] * 0.6 < g_["cy"] + g_["ch"] * 0.52 or g_["ty"] + g_["fs"] * 0.6 > H_:
                    bad.append(f"geo {W_}x{H_}")
            t_ = _hot.HOT.get("回憶上色")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            pz_ = Project.new("16:9")
            _bp(pz_, "回憶上色", phs_ * 3, None, "測試")
            if "音效：魔術變身" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "回憶上色"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v394 bad={bad}")
        if bad:
            report.append("FAIL v394")

    def s_v393():
        """v3.93：Alt+Shift+P 直式照片並排（pair_crop 計算、真的並排、總長度不變、Engine 畫出來左右都有東西、再按改回）。"""
        bad = []
        try:
            from .model import History as _Hi93
            from .app_edit import EditActions as _EA93
            from .engine import Engine as _Eng93
            cl_, ct_, cr_, cb_, sc_ = _EA93.pair_crop(0.75, 16 / 18, None)
            if abs((1 - ct_ - cb_) - 0.75 / (16 / 18)) > 1e-3 or abs(sc_ - 1 / (1 - ct_ - cb_)) > 1e-3 or cl_ or cr_:
                bad.append(f"pair_crop tall {ct_} {cb_} {sc_}")
            cl_, ct_, cr_, cb_, sc_ = _EA93.pair_crop(0.8, 0.667, (0.0, 0.1, 0.3, 0.4))
            if not (cl_ == 0.0 and cr_ > 0 and sc_ == 1.0):
                bad.append(f"pair_crop wide {cl_} {cr_} {sc_}")
            dph_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            names_ = ["p_fashion_2", "p_bride_1", "l_alpine", "p_man_1", "p_selfie_2", "p_woman_park"]
            fs_ = [os.path.join(dph_, n_ + ".jpg") for n_ in names_]
            if all(os.path.exists(f_) for f_ in fs_):
                pq_ = Project.new("16:9")
                tid_ = pq_.main_track().id
                for k_, f_ in enumerate(fs_):
                    c_ = Clip("photo", tid_, k_ * 2.0, 2.0, f_)
                    c_.trans = "淡入淡出" if k_ else "無"
                    pq_.clips.append(c_)
                n_tr_ = len(pq_.tracks)
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pq_, _Hi93()
                try:
                    w.sel = []
                    w.portrait_pair_toggle()
                    paired_ = [c_ for c_ in pq_.clips if getattr(c_, "_pair", None)]
                    if len(paired_) != 4 or abs(pq_.duration() - 12.0) > 1e-6:
                        bad.append(f"pair count {len(paired_)} dur {pq_.duration()}")
                    W_, H_ = pq_.size(360)
                    eng_ = _Eng93(pq_, W_, H_)
                    try:
                        fr_ = eng_.frame(1.0)
                        if fr_[:, :W_ // 2 - 4].std() < 10 or fr_[:, W_ // 2 + 4:].std() < 10 or fr_[:, -6:].mean() < 8 or fr_[:, :6].mean() < 8:
                            bad.append("pair render")
                        fr2_ = eng_.frame(10.3)                       # 轉場出去時右邊不是黑的
                        if fr2_[:, W_ * 3 // 4].mean() < 15:
                            bad.append("pair exit black")
                    finally:
                        eng_.close()
                    w.portrait_pair_toggle()
                    if any(getattr(c_, "_pair", None) for c_ in pq_.clips) or len(pq_.tracks) != n_tr_ or \
                            [(c_.start, c_.dur, c_.x) for c_ in pq_.clips] != [(k_ * 2.0, 2.0, 0.0) for k_ in range(6)]:
                        bad.append("pair undo")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
            else:
                report.append("v393 note: 沒有示範照片，只測計算")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v393 bad={bad}")
        if bad:
            report.append("FAIL v393")

    def s_v392():
        """v3.92：出發看板場景（各比例、張數、時間點、看板和照片不重疊、在畫面內）、範本＋音效。"""
        bad = []
        try:
            import numpy as _np92
            from . import scenes as _scn, hot as _hot, sfx as _sfx92
            from .tpl2 import build_pro as _bp
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["出發看板"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["出發看板"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080), (1080, 1350)):
                g_ = _scn._sfb_geo(W_, H_)
                bx0_, by0_, bx1_, by1_ = g_["b"]
                l_, r_ = g_["cx"] - g_["cw"] / 2, g_["cx"] + g_["cw"] / 2
                t0_, b0_ = g_["cy"] - g_["ch"] / 2, g_["cy"] + g_["ch"] / 2
                if l_ < 0 or r_ > W_ or t0_ < 0 or b0_ > H_ or bx1_ > W_ or by1_ > H_:
                    bad.append(f"geo out {W_}x{H_}")
                if not (l_ >= bx1_ or t0_ >= by1_):
                    bad.append(f"geo overlap {W_}x{H_}")
                if g_["ty"] + g_["fs"] * 0.6 > H_:
                    bad.append(f"geo text {W_}x{H_}")
            t_ = _hot.HOT.get("機場出發")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            x_ = _sfx92.SFX["翻牌看板"][1]()
            if _np92.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            pz_ = Project.new("16:9")
            _bp(pz_, "機場出發", phs_ * 3, None, "測試")
            if "音效：翻牌看板" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "出發看板"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v392 bad={bad}")
        if bad:
            report.append("FAIL v392")

    def s_v390():
        """v3.90：轉場「彩紙噴發」（各大小、頭尾、中間有彩紙、最後回到下一段）。"""
        bad = []
        try:
            import numpy as _np90
            from . import fx as _fx90
            if "彩紙噴發" not in _fx90.TRANSITIONS:
                bad.append("not listed")
            for (W_, H_) in ((17, 9), (9, 17), (320, 180), (180, 320), (200, 200)):
                A_ = _np90.zeros((H_, W_, 3), _np90.uint8)
                B_ = _np90.full((H_, W_, 3), 128, _np90.uint8)
                for p_ in (0.0, 0.2, 0.5, 0.8, 1.0):
                    r_ = _fx90.transition("彩紙噴發", (A_, None), (B_, None), p_, W_, H_)
                    if r_[0].shape != (H_, W_, 3):
                        bad.append(f"shape {W_}x{H_} {p_}")
                if W_ >= 180:
                    mid_ = _fx90.transition("彩紙噴發", (A_, None), (B_, None), 0.5, W_, H_)[0]
                    if (_np90.abs(mid_.astype(int) - mid_.mean(axis=(0, 1)).astype(int)).sum(2) > 60).mean() < 0.02:
                        bad.append(f"no confetti {W_}x{H_}")
                    end_ = _fx90.transition("彩紙噴發", (A_, None), (B_, None), 1.0, W_, H_)[0]
                    if abs(float(end_.mean()) - 128) > 3:
                        bad.append(f"end {W_}x{H_} {end_.mean():.1f}")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        try:                                                     # v3.91：配樂 藍調搖擺
            import numpy as _np91
            from . import musicgen as _mg91, hot as _hot91
            from .app_more import _style_for as _sf91
            st_ = _mg91.generate("藍調搖擺", 14, 2)
            if _np91.isnan(st_).any() or abs(st_).max() < 0.1 or st_.shape[0] < 14 * 44100 * 0.9 or "藍調搖擺" not in _mg91.NAMES:
                bad.append(f"musicgen 藍調搖擺 {st_.shape}")
            if _sf91(_hot91.HOT["公路旅行"]) != "藍調搖擺":
                bad.append("style 公路旅行")
        except Exception:
            bad.append("blues exception " + traceback.format_exc()[-300:])
        report.append(f"v390 bad={bad}")
        if bad:
            report.append("FAIL v390")

    def s_v389():
        """v3.89：Alt+Shift+B 人像自動美顏（有人臉的才加、風景不動、自己調過的不動、再按拿掉）。"""
        bad = []
        try:
            from .model import History as _Hi89
            dph_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            fs_ = [os.path.join(dph_, n_) for n_ in ("p_selfie_1.jpg", "l_moraine.jpg", "p_woman_smile.jpg")]
            if all(os.path.exists(f_) for f_ in fs_):
                pq_ = Project.new("16:9")
                tid_ = pq_.main_track().id
                cs_ = [Clip("photo", tid_, k_ * 2.0, 2.0, f_) for k_, f_ in enumerate(fs_)]
                cs_[2].beauty_smooth = 0.8                       # 自己調過的不動
                pq_.clips += cs_
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pq_, _Hi89()
                try:
                    w.sel = []
                    w.beauty_toggle()
                    if not (cs_[0].beauty_smooth > 0.2 and cs_[0].beauty_white > 0.05):
                        bad.append(f"face not beautified {cs_[0].beauty_smooth}")
                    if cs_[1].beauty_smooth or cs_[1].beauty_white:
                        bad.append("landscape beautified")
                    if cs_[2].beauty_smooth != 0.8 or cs_[2].beauty_white:
                        bad.append("manual changed")
                    w.beauty_toggle()
                    if cs_[0].beauty_smooth or cs_[0].beauty_white or cs_[2].beauty_smooth != 0.8:
                        bad.append("beauty undo")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
            else:
                report.append("v389 note: 沒有示範照片")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v389 bad={bad}")
        if bad:
            report.append("FAIL v389")

    def s_v41():
        """v4.1：Alt+Shift+W AI 白平衡（偏黃的拉回、夕陽與正常照片不動、自己的冷暖保留、再按拿掉）。"""
        bad = []
        try:
            import numpy as _np41
            import tempfile as _tf41
            from PIL import Image as _Im41
            from .model import History as _Hi41
            from .app_edit import EditActions as _EA41
            from .engine import load_picture as _lp41
            from . import fx as _fx41
            dph_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            src_ = os.path.join(dph_, "p_family_1.jpg")
            oks_ = [os.path.join(dph_, n_) for n_ in ("p_man_1.jpg", "w_snow_2.jpg", "w_cafe_2.jpg")]
            sun_ = os.path.join(dph_, "w_couple_1.jpg")
            if os.path.exists(src_) and all(os.path.exists(f_) for f_ in oks_ + [sun_]):
                td_ = _tf41.mkdtemp(prefix="av_wb_")
                im_ = _np41.asarray(_Im41.open(src_).convert("RGB")).astype(_np41.float32)
                ylw_ = os.path.join(td_, "yellow.jpg")
                _Im41.fromarray(_np41.clip(im_ * _np41.array([1.1, 1.0, 0.75]), 0, 255).astype(_np41.uint8)).save(ylw_, quality=92)
                grn_ = os.path.join(td_, "green.jpg")
                _Im41.fromarray(_np41.clip(im_ * _np41.array([0.92, 1.08, 0.9]), 0, 255).astype(_np41.uint8)).save(grn_, quality=92)
                for f_ in oks_ + [sun_]:
                    if _EA41.wb_cast(_lp41(f_, 300)) is not None:
                        bad.append("natural photo changed " + os.path.basename(f_))
                pl_ = _EA41.wb_cast(_lp41(ylw_, 300))
                if not pl_ or pl_[0] > -0.2:
                    bad.append(f"yellow not found {pl_}")
                else:                                            # 校正後要比原本中性很多
                    img_ = _np41.ascontiguousarray(_lp41(ylw_, 300)[:, :, :3])
                    prm_ = _fx41.clip_color_params(Clip("photo", "x", 0, 1, ylw_))
                    prm_["temperature"], prm_["tint"] = pl_
                    out_ = _fx41.apply_color(img_, prm_)
                    def _rb(a_):
                        a_ = a_.astype(_np41.float32)
                        return float(a_[..., 0].mean() - a_[..., 2].mean())
                    if not _rb(out_) < _rb(img_) * 0.55:
                        bad.append(f"yellow not fixed {_rb(img_):.1f}->{_rb(out_):.1f}")
                pq_ = Project.new("16:9")
                tid_ = pq_.main_track().id
                cs_ = [Clip("photo", tid_, k_ * 2.0, 2.0, f_) for k_, f_ in enumerate([ylw_, grn_, oks_[0], sun_])]
                cs_[0].temperature = 0.1                         # 自己調過的冷暖：加上去，再按要回到 0.1
                pq_.clips += cs_
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pq_, _Hi41()
                try:
                    w.sel = []
                    w.white_balance_toggle()
                    if not cs_[0].temperature < -0.1:
                        bad.append(f"yellow clip temp {cs_[0].temperature}")
                    if not cs_[1].tint > 0.1:
                        bad.append(f"green clip tint {cs_[1].tint}")
                    if cs_[2].temperature or cs_[2].tint or cs_[3].temperature or cs_[3].tint:
                        bad.append("natural clip changed")
                    w.white_balance_toggle()
                    if abs(cs_[0].temperature - 0.1) > 1e-6 or abs(cs_[0].tint) > 1e-6 or abs(cs_[1].tint) > 1e-6:
                        bad.append(f"wb undo {cs_[0].temperature} {cs_[1].tint}")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                import shutil as _sh41
                _sh41.rmtree(td_, ignore_errors=True)
            else:
                report.append("v41 note: 沒有示範照片")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v41 bad={bad}")
        if bad:
            report.append("FAIL v41")

    def s_v41b():
        """v4.1：照片長廊場景（各比例、張數、時間點；停下來時照片在畫面正中間、左右對稱）、範本＋音效。"""
        bad = []
        try:
            import numpy as _np41b
            from . import scenes as _scn, hot as _hot
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf41
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7, 12):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.3, 0.9, 1.6, 2.4, 3.3, 4.1, 5.9, 7.99, 8.0):
                        o_ = _scn._FX["照片長廊"](_scn.Ctx((phs_ * 12)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["照片長廊"][1], 3))
                        if o_.shape[:2] != (H_, W_):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((320, 180), (180, 320)):
                ctx_ = lambda lt_: _scn.Ctx(phs_[:1] * 4, W_, H_, lt_, 20, 0.5, "一|二|三|四", 3)
                hold_ = _scn._FX["照片長廊"](ctx_(2.5)).astype(_np41b.float32)     # 第一張停下來看（q=0.5）
                walk_ = _scn._FX["照片長廊"](ctx_(0.4)).astype(_np41b.float32)     # 還在走
                c_ = hold_[int(H_ * 0.3):int(H_ * 0.55), int(W_ * 0.4):int(W_ * 0.6)]
                c2_ = walk_[int(H_ * 0.3):int(H_ * 0.55), int(W_ * 0.4):int(W_ * 0.6)]
                if not _np41b.abs(c_ - c2_).mean() > 12:
                    bad.append(f"no card in middle {W_}x{H_} {_np41b.abs(c_ - c2_).mean():.1f}")
                # 卡片左右對稱：卡片外框（暗木頭）在中線兩邊一樣寬
                row_ = hold_[int(H_ * 0.42)].mean(axis=1)
                dk_ = _np41b.where(row_ < 120)[0]
                if len(dk_) >= 2 and abs((dk_.min() + dk_.max()) / 2 - W_ / 2) > W_ * 0.04:
                    bad.append(f"card not centered {W_}x{H_} {dk_.min()} {dk_.max()}")
            t_ = _hot.HOT.get("回憶長廊")
            if not t_ or t_["cat"] not in _hot.HOT_CATS or _sf41(t_) != "感人鋼琴":
                bad.append("hot")
            pz_ = Project.new("16:9")
            _bp(pz_, "回憶長廊", phs_ * 3, None, "測試")
            nms_ = [c_.name for c_ in pz_.clips]
            if "音效：叮" not in nms_ or "音效：腳步聲" not in nms_:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "照片長廊"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v41b bad={bad}")
        if bad:
            report.append("FAIL v41b")

    def s_v410():
        """v4.10：Alt+Shift+A 一鍵 AI 修圖（霧的去霧、顆粒的降噪、淡的鮮豔、乾淨的不動；只多一次復原；再按全部拿掉）。"""
        bad = []
        try:
            import numpy as _np410
            import tempfile as _tf410
            from PIL import Image as _Im410
            from .model import History as _Hi410
            dph_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            src_ = os.path.join(dph_, "p_kids_3.jpg")
            if os.path.exists(src_):
                td_ = _tf410.mkdtemp(prefix="av_fix_")
                im_ = _np410.asarray(_Im410.open(src_).convert("RGB"))
                gr_ = im_.mean(axis=2, keepdims=True)
                hz_ = (im_.astype(_np410.float32) * 0.55 + 0.45 * _np410.array([215, 220, 225])).astype(_np410.uint8)
                rg_ = _np410.random.default_rng(5)
                nz_ = _np410.clip(im_.astype(_np410.float32) + rg_.normal(0, 12, im_.shape[:2])[:, :, None], 0, 255).astype(_np410.uint8)
                dl_ = (im_ * 0.25 + gr_ * 0.75).astype(_np410.uint8)
                fs_ = []
                for nm_, a_ in (("hazy.png", hz_), ("noisy.png", nz_), ("dull.png", dl_)):
                    f_ = os.path.join(td_, nm_)
                    _Im410.fromarray(a_).save(f_)
                    fs_.append(f_)
                pq_ = Project.new("16:9")
                tid_ = pq_.main_track().id
                cs_ = [Clip("photo", tid_, k_ * 2.0, 2.0, f_) for k_, f_ in enumerate(fs_ + [src_])]
                pq_.clips += cs_
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pq_, _Hi410()
                try:
                    w.sel = []
                    w.ai_autofix_toggle()
                    if len(w.hist.undo_stack) != 1:
                        bad.append(f"undo steps {len(w.hist.undo_stack)}")
                    if not getattr(cs_[0], "_haze", None):
                        bad.append("hazy not fixed")
                    if not cs_[1].pdenoise > 0.2:
                        bad.append("noisy not denoised")
                    if not cs_[2].saturation > 0.05:
                        bad.append("dull not vivid")
                    if getattr(cs_[1], "_sharp", None) is not None:
                        bad.append("noisy sharpened")
                    marks_ = ("_wb", "_haze", "_light", "_pdn", "_sharp", "_vivid")
                    if any(getattr(cs_[3], m_, None) not in (None, ()) for m_ in marks_):
                        bad.append("clean photo changed " + str([m_ for m_ in marks_ if getattr(cs_[3], m_, None) not in (None, ())]))
                    w.ai_autofix_toggle()
                    if any(getattr(c_, m_, None) not in (None, ()) for c_ in cs_ for m_ in marks_):
                        bad.append("not removed")
                    if cs_[1].pdenoise or abs(cs_[2].saturation) > 1e-6 or abs(cs_[0].contrast) > 1e-6:
                        bad.append("values not restored")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                import shutil as _sh410
                _sh410.rmtree(td_, ignore_errors=True)
            else:
                report.append("v410 note: 沒有示範照片")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v410 bad={bad}")
        if bad:
            report.append("FAIL v410")

    def s_v418():
        """v4.18（F149 第二階段）：常用轉場、影片調色在顯示卡上算 — 畫面要跟 CPU 一樣，做不到的轉場交回 CPU。"""
        res, bad = [], []
        try:
            import copy as _cp418
            import numpy as _np418
            from .engine import Engine as _En418
            from . import glcomp as _gl418, app_trans as _at418
            p_ = _cp418.deepcopy(w.p)
            seams_ = _at418.seam_clips(p_)
            names_ = ["淡入淡出", "向左推", "圓形展開", "放大進入", "黑場過渡", "百葉窗", "故障過渡", "右滑入"]
            for i_, c_ in enumerate(seams_):
                c_.trans = names_[i_ % len(names_)]
                c_.trans_dur = min(1.0, max(0.3, c_.dur * 0.4))
            for c_ in p_.clips:
                if c_.kind == "video":
                    c_.brightness, c_.saturation, c_.vignette, c_.contrast = 0.08, 0.3, 0.4, 0.15
                    c_.lut, c_.lut_amount = "電影青橙", 0.7
            res.append(f"seams={len(seams_)}")
            if not _gl418.grade_of({"brightness": 0.1, "contrast": 0, "highlights": 0, "shadows": 0, "temperature": 0,
                                    "tint": 0, "saturation": 0.2, "vignette": 0, "special": None}):
                bad.append("grade_of")
            if _gl418.grade_of({"special": "sepia"}) is not None:
                bad.append("grade_of special")
            old_ = os.environ.get("AV_GL")
            os.environ["AV_GL"] = "1"
            a_, b_ = _En418(p_, 480, 270, 30), _En418(p_, 480, 270, 30)
            try:
                on_ = b_.enable_gl()
                res.append(f"gl={on_}")
                dm_, n_ = 0.0, 0
                for c_ in seams_[:8]:
                    for f_ in (0.2, 0.5, 0.8):
                        t_ = c_.start + c_.trans_dur * f_
                        d_ = float(_np418.abs(a_.frame(t_).astype(int) - b_.frame(t_).astype(int)).mean())
                        if d_ > 2.5:
                            res.append(f"[{c_.trans}@{t_:.2f}={d_:.0f}]")
                        dm_ = max(dm_, d_)
                        n_ += 1
                vids_ = [c_ for c_ in p_.clips if c_.kind == "video"]
                for c_ in vids_[:4]:
                    t_ = c_.start + c_.dur * 0.6
                    d_ = float(_np418.abs(a_.frame(t_).astype(int) - b_.frame(t_).astype(int)).mean())
                    dm_ = max(dm_, d_)
                res.append(f"frames={n_} maxdiff={dm_:.2f} videos={len(vids_)}")
                if on_:
                    st_ = b_.gl.stats if b_.gl else {}
                    res.append(f"trans={st_.get('trans', 0)}")
                    if dm_ > 2.5 or b_.gl_failed:
                        bad.append(f"diff={dm_:.2f} failed={b_.gl_failed}")
                        try:
                            open(os.path.join(out, "v418_project.json"), "w", encoding="utf-8").write(p_.to_json())
                        except Exception:
                            pass
                    if seams_ and not st_.get("trans"):
                        bad.append("no gl transitions")
            finally:
                a_.close()
                b_.close()
                if old_ is None:
                    os.environ.pop("AV_GL", None)
                else:
                    os.environ["AV_GL"] = old_
            r_ = _gl418.bench_and_check(320, 180)
            res.append(f"bench={r_.get('diff_grade')}/{r_.get('diff_trans')}")
            if r_.get("diff_trans") is not None and (r_["diff_trans"] >= 2 or r_["diff_grade"] >= 2):
                bad.append("bench")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-700:])
        report.append("v418 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v418")

    def s_v419():
        """v4.19（F149 第三階段）：所有混合模式、只有調色的調整圖層也在顯示卡上做 — 畫面要跟 CPU 一樣。"""
        res, bad = [], []
        try:
            import copy as _cp419
            import numpy as _np419
            from .engine import Engine as _En419
            from .model import Clip as _Cl419
            from . import glcomp as _gl419, fx as _fx419
            p_ = _cp419.deepcopy(w.p)
            vis_ = [c_ for c_ in p_.clips if c_.kind in ("video", "photo")]
            modes_ = list(_gl419.XBLENDS)
            for i_, c_ in enumerate(vis_[1:]):
                c_.blend = modes_[i_ % len(modes_)]
            end_ = max([c_.end for c_ in p_.clips] + [1.0])
            tr_ = p_.add_track("video")
            p_.tracks.remove(tr_)
            p_.tracks.insert(0, tr_)
            adj_ = _Cl419("adjust", tr_.id, 0.0, end_)
            adj_.brightness, adj_.contrast, adj_.saturation, adj_.vignette, adj_.opacity = 0.05, 0.2, -0.3, 0.3, 0.8
            p_.clips.append(adj_)
            if set(_gl419.ALL_BLENDS) != set(_fx419.BLENDS):
                bad.append("blends")
            old_ = os.environ.get("AV_GL")
            os.environ["AV_GL"] = "1"
            a_, b_ = _En419(p_, 480, 270, 30), _En419(p_, 480, 270, 30)
            try:
                on_ = b_.enable_gl()
                res.append(f"gl={on_} modes={len(modes_)}")
                dm_, n_ = 0.0, 0
                for c_ in vis_[:10]:
                    t_ = c_.start + c_.dur * 0.55
                    d_ = float(_np419.abs(a_.frame(t_).astype(int) - b_.frame(t_).astype(int)).mean())
                    if d_ > 2.5:
                        res.append(f"[{c_.blend}@{t_:.2f}={d_:.1f}]")
                    dm_ = max(dm_, d_)
                    n_ += 1
                res.append(f"frames={n_} maxdiff={dm_:.2f}")
                if on_:
                    st_ = b_.gl.stats if b_.gl else {}
                    res.append(f"adjust={st_.get('adjust', 0)} snap={st_.get('snap', 0)}")
                    if dm_ > 2.5 or b_.gl_failed:
                        bad.append(f"diff={dm_:.2f} failed={b_.gl_failed}")
                    if n_ and not st_.get("adjust"):
                        bad.append("no gl adjust")
                    if len(vis_) > 1 and not st_.get("snap"):
                        bad.append("no gl xblend")
            finally:
                a_.close()
                b_.close()
            # 遮罩轉場（直向百葉窗、愛心展開、像素溶解…）
            from . import app_trans as _at419
            q_ = _cp419.deepcopy(w.p)
            seams_ = _at419.seam_clips(q_)
            mn_ = list(_gl419.MASK_FX2 + _gl419.MASK_FX) + ["閃黑", "頁面滑出", "四塊分割", "對角分割"]
            for i_, c_ in enumerate(seams_):
                c_.trans = mn_[(i_ * 5) % len(mn_)]
                c_.trans_dur = min(1.0, max(0.3, c_.dur * 0.4))
            os.environ["AV_GL"] = "1"
            a_, b_ = _En419(q_, 480, 270, 30), _En419(q_, 480, 270, 30)
            try:
                on_ = b_.enable_gl()
                dm_ = 0.0
                for c_ in seams_[:8]:
                    for f_ in (0.25, 0.6):
                        t_ = c_.start + c_.trans_dur * f_
                        d_ = float(_np419.abs(a_.frame(t_).astype(int) - b_.frame(t_).astype(int)).mean())
                        if d_ > 2.5:
                            res.append(f"[{c_.trans}@{t_:.2f}={d_:.1f}]")
                        dm_ = max(dm_, d_)
                st_ = b_.gl.stats if (on_ and b_.gl) else {}
                res.append(f"mask_trans={st_.get('trans', 0)} maxdiff2={dm_:.2f}")
                if on_ and (dm_ > 2.5 or b_.gl_failed or (seams_ and not st_.get("trans"))):
                    bad.append(f"mask trans diff={dm_:.2f} failed={b_.gl_failed}")
            finally:
                a_.close()
                b_.close()
            # 模糊背景（直式畫面放橫的照片影片）：底圖和照片都在顯示卡上疊
            r_ = _cp419.deepcopy(w.p)
            vs_ = [c_ for c_ in r_.clips if c_.kind in ("video", "photo")]
            for c_ in vs_:
                c_.fit = "模糊背景"
            a_, b_ = _En419(r_, 270, 480, 30), _En419(r_, 270, 480, 30)
            try:
                on_ = b_.enable_gl()
                dm_ = 0.0
                for c_ in vs_[:8]:
                    t_ = c_.start + c_.dur * 0.5
                    d_ = float(_np419.abs(a_.frame(t_).astype(int) - b_.frame(t_).astype(int)).mean())
                    dm_ = max(dm_, d_)
                st_ = b_.gl.stats if (on_ and b_.gl) else {}
                res.append(f"blurfill draws={st_.get('draw', 0)} maxdiff3={dm_:.2f}")
                if on_ and (dm_ > 2.5 or b_.gl_failed or not st_.get("draw")):
                    bad.append(f"blurfill diff={dm_:.2f} failed={b_.gl_failed}")
            finally:
                a_.close()
                b_.close()
                if old_ is None:
                    os.environ.pop("AV_GL", None)
                else:
                    os.environ["AV_GL"] = old_
        except Exception:
            bad.append("exception " + traceback.format_exc()[-700:])
        report.append("v419 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v419")

    def s_v422():
        """v4.22（F149）：畫面在顯示卡上直接轉 YUV 4:2:0 交給編碼器 — 跟 CPU 轉的一樣，輸出的影片也正常。"""
        bad, res = [], []
        old_ = os.environ.get("AV_GL")
        try:
            import copy as _cp422
            import shutil
            import tempfile as _tf422
            import numpy as _np422
            from .engine import Engine as _En422
            from . import glcomp as _gl422, export as _ex422
            p_ = _cp422.deepcopy(w.p)
            os.environ["AV_GL"] = "1"
            a_, b_ = _En422(p_, 480, 270, 30), _En422(p_, 480, 270, 30)
            try:
                on_ = b_.enable_gl()
                res.append(f"gl={on_} yuv={_ex422.use_yuv(b_, 480, 270)}")
                dm_ = 0.0
                vis_ = [c_ for c_ in p_.clips if c_.kind in ("video", "photo")][:8]
                for c_ in vis_:
                    t_ = c_.start + c_.dur * 0.4
                    ya_ = _np422.frombuffer(_gl422.rgb_to_i420(a_.frame(t_)), _np422.uint8).astype(int)
                    yb_ = _np422.frombuffer(b_.frame_yuv(t_), _np422.uint8).astype(int)
                    if len(ya_) != len(yb_) or len(yb_) != 480 * 270 * 3 // 2:
                        bad.append(f"len {len(ya_)} {len(yb_)}")
                        break
                    dm_ = max(dm_, float(_np422.abs(ya_ - yb_).mean()))
                res.append(f"frames={len(vis_)} gpu_yuv={getattr(b_, 'gl_yuv', 0)} maxdiff={dm_:.2f}")
                if on_ and (dm_ > 2.5 or b_.gl_failed or (vis_ and not getattr(b_, "gl_yuv", 0))):
                    bad.append(f"yuv diff={dm_:.2f} failed={b_.gl_failed}")
            finally:
                a_.close()
                b_.close()
            # 真的輸出一小段（yuv420p 進 ffmpeg）
            if on_:
                d_ = _tf422.mkdtemp()
                out_ = os.path.join(d_, "yuv.mp4")
                try:
                    pr_ = _ex422._render_one_inline(p_.to_json(), 320, 180, 30, 0, 20, out_, 23, None,
                                                   None, lambda: False, 20)
                    ok_ = os.path.exists(out_) and os.path.getsize(out_) > 1000
                    res.append(f"export ok={ok_} yuv_frames={int((pr_ or {}).get('__yuv__', 0))}")
                    if not ok_ or not (pr_ or {}).get("__yuv__"):
                        bad.append("export yuv")
                finally:
                    shutil.rmtree(d_, ignore_errors=True)
        except Exception:
            bad.append("exception " + traceback.format_exc()[-700:])
        finally:
            if old_ is None:
                os.environ.pop("AV_GL", None)
            else:
                os.environ["AV_GL"] = old_
        report.append("v422 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v422")

    def s_v422b():
        """v4.22（F149）：預覽也用顯示卡 — 預覽畫面跟 CPU 一樣；設定「不使用」就不用。"""
        bad, res = [], []
        old_ = os.environ.get("AV_GL_PREVIEW")
        try:
            import copy as _cp422b
            import numpy as _np422b
            from .engine import Engine as _En422b
            from .render import RenderWorker as _RW422b
            p_ = _cp422b.deepcopy(w.p)
            rw_ = _RW422b()
            rw_.force_gl = True
            rw_._p = p_
            W_, H_ = p_.size(360)
            b_ = rw_._engine(W_, H_)
            a_ = _En422b(p_, W_, H_, 30, preview=True)
            try:
                res.append(f"gl_on={rw_.gl_on}")
                dm_ = 0.0
                vis_ = [c_ for c_ in p_.clips if c_.kind in ("video", "photo")][:8]
                for c_ in vis_:
                    t_ = c_.start + c_.dur * 0.6
                    dm_ = max(dm_, float(_np422b.abs(a_.frame(t_).astype(int) - b_.frame(t_).astype(int)).mean()))
                st_ = b_.gl.stats if b_.gl else {}
                res.append(f"frames={len(vis_)} draws={st_.get('draw', 0)} maxdiff={dm_:.2f}")
                if rw_.gl_on and (dm_ > 2.5 or b_.gl_failed or (vis_ and not st_.get("draw"))):
                    bad.append(f"preview diff={dm_:.2f}")
                can_ = False                 # 這台真的開得起 OpenGL 嗎（CI 的 Windows 開不起來）
                try:
                    from .glcomp import GLCompositor as _GLC422b
                    _g_ = _GLC422b(16, 16)
                    _g_.release()
                    can_ = True
                except Exception:
                    pass
                if can_ and not rw_.gl_on:
                    bad.append("preview gl not on")
            finally:
                a_.close()
                rw_._close_all()
            # 設定「不使用」→ 預覽不用顯示卡
            rw2_ = _RW422b()
            rw2_._p = p_
            rw2_.use_gl = False
            e2_ = rw2_._engine(W_, H_)
            res.append(f"off_gl={e2_.gl is not None}")
            if e2_.gl is not None:
                bad.append("use_gl=False still gl")
            rw2_._close_all()
            if not hasattr(w.renderer, "use_gl"):
                bad.append("no renderer.use_gl")
            if "預覽畫面" not in w.gpu_info_text():
                bad.append("gpu info")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-700:])
        finally:
            if old_ is None:
                os.environ.pop("AV_GL_PREVIEW", None)
            else:
                os.environ["AV_GL_PREVIEW"] = old_
        report.append("v422b " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v422b")

    def s_v55():
        """v5.5：F153 混音台（左右、總音量、限制器、一鍵、一次復原、打錯不存、滾輪不改值、音量表）；F152 匯出清單（真的匯出 3 支、同名、錯字、停止）。"""
        bad, res = [], []
        try:
            import tempfile as _tf55, numpy as _np55
            from PySide6.QtCore import QPoint as _QP55, QPointF as _QF55, Qt as _Q55
            from PySide6.QtGui import QWheelEvent as _WE55
            from . import mixer as _mx55, audio as _au55, exportqueue as _eq55
            # ---- 數字
            for tx_, v_ in (("-6", -6.0), ("+3.5 dB", 3.5), ("沒聲音", -40.0), ("99", None), ("abc", None), ("nan", None), ("", None)):
                if _mx55.parse_db(tx_) != v_:
                    bad.append(f"db {tx_} {_mx55.parse_db(tx_)}")
            for tx_, v_ in (("中", 0.0), ("左 30", -0.3), ("右20", 0.2), ("-50", -0.5), ("右 200", None), ("哈", None)):
                if _mx55.parse_pan(tx_) != v_:
                    bad.append(f"pan {tx_} {_mx55.parse_pan(tx_)}")
            if _mx55.db_gain(-40) != 0 or abs(_mx55.gain_db(_mx55.db_gain(-7.3)) + 7.3) > 0.02:
                bad.append("gain")
            # ---- 真的混音：左右、總音量、太大聲壓住
            p_ = Project.new("16:9")
            mus_ = next(t for t in p_.tracks if t.name == "音樂")
            song_ = next((c.path for c in w.p.clips if c.kind == "audio" and os.path.exists(c.path)), None)
            d_ = _tf55.mkdtemp()
            if song_:
                p_.clips.append(Clip("audio", mus_.id, 0, 3, song_))
                f_ = os.path.join(d_, "a.wav")

                def lv_():
                    _au55.render_audio(p_, f_)
                    return _mx55.envelope_of(f_).max(axis=0)
                a0_ = lv_()
                mus_.pan = -1.0
                a1_ = lv_()
                if a1_[1] > 0.002 or abs(a1_[0] - a0_[0]) > 0.02:
                    bad.append(f"pan mix {a0_} {a1_}")
                mus_.pan, p_.master_volume = 0.0, 0.5
                a2_ = lv_()
                if abs(a2_[0] * 2 - a0_[0]) > 0.02:
                    bad.append(f"master {a2_} {a0_}")
                p_.master_volume = 40.0
                a3_ = lv_()
                if a3_.max() > 0.985:
                    bad.append(f"limiter {a3_}")
                p_.limiter = False
                if lv_().max() < 0.985:
                    bad.append("limiter off")
                env_ = _mx55.track_envelope(p_, mus_.id)
                if abs(env_.max() - a0_.max()) > 0.06 or len(env_) < 55:
                    bad.append(f"env {env_.max():.2f} {a0_.max():.2f} {len(env_)}")
                q_ = Project.from_json(p_.to_json())
                if q_.limiter or q_.master_volume != 40.0:
                    bad.append("save")
            # ---- 人臉偵測：四個執行緒同時用不能當掉、結果要一樣（以前 Windows 會整個關掉）
            import threading as _th55
            import cv2 as _cv55
            from mvmaker import autopick as _ap55
            from . import demo as _dm55
            fs_ = [x for x in _dm55._show_files() if os.path.basename(x).startswith("p_")][:4]
            ims_ = [_cv55.cvtColor(_cv55.imdecode(_np55.fromfile(x, _np55.uint8), 1), _cv55.COLOR_BGR2RGB) for x in fs_]
            ims_ = [_cv55.resize(x, (200 + 60 * i, 160 + 40 * i)) for i, x in enumerate(ims_)]
            want_ = [_ap55.detect_faces(x) for x in ims_]
            diff_ = []

            def hit_(k):
                for n in range(25):
                    i = (k + n) % len(ims_)
                    if _ap55.detect_faces(ims_[i]) != want_[i]:
                        diff_.append(i)
                    _ap55.faces(_cv55.cvtColor(ims_[i], _cv55.COLOR_RGB2GRAY))
            ths_ = [_th55.Thread(target=hit_, args=(k,)) for k in range(4)]
            [x.start() for x in ths_]
            [x.join() for x in ths_]
            if diff_:
                bad.append(f"face threads {len(diff_)}")
            # ---- 混音台畫面
            keep_ = w.p.to_json()
            w.show_right("mixer")
            app.processEvents()
            m_ = w.mixer_panel
            if not m_.strips or w.prop_stack.currentWidget() is not m_ or not w.kf_wrap.isHidden():
                bad.append("mixer open")
            res.append(f"strips={len(m_.strips)}")
            s_ = m_.strips[0]
            n0_ = len(w.hist.undo_stack)
            for k_ in (-3.0, -8.0, -12.0):                    # 拉一次＝一個復原
                s_.fader._set(k_)
            s_.fader.released.emit()
            if len(w.hist.undo_stack) != n0_ + 1 or abs(_mx55.gain_db(s_.vol()) + 12) > 0.05 or s_.num.text() != "-12.0":
                bad.append(f"drag undo {len(w.hist.undo_stack) - n0_} {s_.num.text()}")
            y0_ = s_.vol()
            app.sendEvent(s_.fader, _WE55(_QF55(5, 5), _QF55(5, 5), _QP55(0, 0), _QP55(0, 120), _Q55.NoButton, _Q55.NoModifier,
                                          _Q55.NoScrollPhase, False))
            if s_.vol() != y0_:
                bad.append("wheel")
            s_.num.setText("abc")
            if s_.num.commit() or s_.vol() != y0_ or "4A1B1B" not in s_.num.styleSheet():
                bad.append("bad number saved")
            s_.num.bad = False
            s_.num.setText("-6")
            s_.num.commit()
            s_.pan.setText("右 30")
            s_.pan.commit()
            if abs(s_.panv() - 0.3) > 1e-6 or abs(s_.vol() - 0.5) > 0.01:
                bad.append("cell save")
            w.undo()
            app.processEvents()
            if abs(m_.strips[0].panv()) > 1e-6 or w.right_mode != "mixer":
                bad.append("undo")
            for k_ in ("voice", "music", "level", "zero"):
                m_.preset(k_)
                t0_ = time.time()
                while m_._want_level and time.time() - t0_ < 40:
                    app.processEvents()
                    time.sleep(0.02)
                if m_._want_level:
                    bad.append("level timeout")
            if any(x.vol() != 1.0 or x.panv() for x in m_.strips + [m_.master]):
                bad.append("zero")
            m_.set_flag(m_.strips[0].tid, "solo", True)
            for k_ in range(3):
                m_.feed(1.0, True, 0.5, 0.4)
            if len(m_.strips) > 1 and max(m_.strips[1].fader.lv.v) > -90:
                bad.append("solo meter")
            for b_ in m_.quick:
                if b_.isVisible() and b_.name_lbl.width() < b_.name_lbl.sizeHint().width():
                    bad.append("cut " + b_.text())
            w.meter.lv.feed(0.9, 0.3)
            shot("55_mixer")()
            from .app import OverflowRow as _OR55              # 換字體大小後，時間軸工具列的字不能被切掉
            for fs_ in ("特大", "標準"):
                w.set_font_size(fs_, save=False)
                t0_ = time.time()
                while time.time() - t0_ < 0.4:
                    app.processEvents()
                for r_ in w.findChildren(_OR55):
                    bad += [f"toolbar cut {fs_} {x_.text()}" for x_ in r_.left if x_.isVisible() and hasattr(x_, "text")
                            and x_.width() < x_.sizeHint().width()]
            on_ = w.meter.isHidden()
            w.toggle_meter()
            if w.meter.isHidden() == on_:
                bad.append("meter toggle")
            w.toggle_meter()
            m_.stop()
            w.p = Project.from_json(keep_)
            w.refresh_all()
            w.show_right("props")
            # ---- 匯出清單
            w.exp.folder = d_
            w.exp.resolution, w.exp.fps = "480p", 30
            w.open_export_page()
            pg_ = w.export_page
            pg_.pick_dest(0)
            w.exp.resolution = "480p"
            pg_.show_tab(1)
            q_ = pg_.queue
            q_.items.clear()
            old_p_ = w.p
            sm_ = Project.new("16:9")                          # 短短的專案，真的匯出
            ph_ = [x for x in old_p_.media if x.lower().endswith((".jpg", ".png"))]
            sm_.name = "清單測試"
            sm_.clips.append(Clip("photo", sm_.main_track().id, 0, 1.0, ph_[0]))
            if song_:
                sm_.clips.append(Clip("audio", next(t for t in sm_.tracks if t.name == "音樂").id, 0, 1.0, song_))
            fp_ = os.path.join(d_, "別的專案.avproj")
            open(fp_, "w", encoding="utf-8").write(sm_.to_json())
            w.p = sm_
            w.new_token()
            w.refresh_all()
            a_ = q_.add("")
            b_ = q_.add("", say=False)
            T_ = q_.table
            T_.commit_text(1, _eq55.C_DEST, "抖音 / Shorts")
            b_["cfg"].resolution = "480p"
            c_ = q_.add(fp_, say=False)
            T_.commit_text(2, _eq55.C_DEST, "只要聲音")
            app.processEvents()
            if b_["ratio"] != "9:16" or b_["name"] != "清單測試_直式" or not q_.is_audio(c_) or c_["pname"] != "別的專案":
                bad.append(f"queue rows {b_['ratio']} {b_['name']} {c_['pname']}")
            if T_.rowCount() != 4 or not T_.item(3, _eq55.C_PROJ).text().startswith("＋") or T_.item(3, _eq55.C_NAME).text():
                bad.append("blank row")
            T_.commit_text(1, _eq55.C_NAME, "a:b")
            app.processEvents()
            if "要匯出 2 支" not in q_.foot.text():
                bad.append("count " + q_.foot.text())
            if T_.columnWidth(_eq55.C_NAME) < 200:
                bad.append(f"name narrow {T_.columnWidth(_eq55.C_NAME)}")
            if b_["name"] != "清單測試_直式" or (1, _eq55.C_NAME) not in T_.errors or q_.row_state(b_) != "bad":
                bad.append("bad name")
            T_.commit_text(1, _eq55.C_NAME, a_["name"])
            app.processEvents()
            if (1, _eq55.C_NAME) not in T_.errors:
                bad.append("same name")
            a_["on"], c_["on"] = False, False
            q_.move(-1)                                        # 錯誤要跟著那一支走
            if q_.items[0] is not b_ or (0, _eq55.C_NAME) not in T_.errors or (1, _eq55.C_NAME) in T_.errors:
                bad.append("error follows")
            T_.commit_text(0, _eq55.C_NAME, "直的")
            app.processEvents()
            if T_.errors or b_["name"] != "直的":
                bad.append("fix name")
            T_.commit_text(3, _eq55.C_PROJ, _eq55.NONE)         # 空白列點開又離開：不能多一支
            app.processEvents()
            if len(q_.items) != 3:
                bad.append("blank adds")
            # 改了專案 → 快照跟著改；換了專案 → 不能跟著變
            sm_.clips[0].dur = 1.2
            q_.sync_live()
            w.p = old_p_
            w.new_token()
            w.refresh_all()
            q_.load()
            if abs(q_.project(a_).clips[0].dur - 1.2) > 1e-6 or q_.live(a_) or q_.project(a_).name != "清單測試":
                bad.append("snapshot")
            q_.items.append(dict(q_._new(fp_, q_._cfg(), "16:9"), name="壞的", on=True))
            q_.items[-1]["src"] = os.path.join(d_, "沒有這個.avproj")
            q_._check_all(True)
            app.processEvents()
            if q_.row_state(q_.items[-1]) != "bad" or "3 支" not in q_.b_go.text():
                bad.append(f"missing file {q_.b_go.text()}")
            shot("55_queue")()
            if os.environ.get("AV_EXPORT_TEST") or os.environ.get("AV_ONLY"):
                if pg_.state != "edit":
                    bad.append("state0")
                q_.start()
                if pg_.state != "run" or not q_.running or pg_.b_back.isEnabled():
                    bad.append("run state")
                t0_ = time.time()
                while q_.running and time.time() - t0_ < 150:
                    app.processEvents()
                    time.sleep(0.02)
                st_ = [x["state"] for x in q_.items]
                if st_[:3] != ["done"] * 3 or st_[3] == "done" or pg_.state != "edit":
                    bad.append(f"queue run {st_} {[x['msg'] for x in q_.items]}")
                from mvmaker.media import probe as _pb55
                wh_ = [(_pb55(x["out"]).get("width"), _pb55(x["out"]).get("height")) for x in q_.items[:2] if x["out"]]
                if len(wh_) == 2 and not (wh_[0][0] < wh_[0][1] and wh_[1][0] > wh_[1][1]):
                    bad.append(f"sizes {wh_}")
                if not q_.items[2]["out"].endswith(".mp3") or os.path.getsize(q_.items[2]["out"]) < 1000:
                    bad.append("mp3")
                res.append(f"queue 3 in {time.time() - t0_:.0f}s")
            # 存起來再讀
            n_ = len(q_.items)
            q_._save()
            q2_ = _eq55.QueuePage(pg_)
            if len(q2_.items) != n_ - 1:                        # 找不到檔案的那一支不留
                bad.append(f"reload {len(q2_.items)}/{n_}")
            q2_._tick.stop()
            q2_.deleteLater()
            q_._check_all(True)
            asked_ = []
            old_cf_ = w.confirm
            w.confirm = lambda t: bool(asked_.append(t)) or len(asked_) > 1      # 第一次按取消、第二次確定
            q_.delete_checked()
            if len(q_.items) != n_:
                bad.append("delete without yes")
            q_.delete_checked()
            w.confirm = old_cf_
            if q_.items or not asked_:
                bad.append("delete")
            q_.items.clear()
            q_.changed()
            pg_.show_tab(0)
            w.close_export_page()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-1100:])
        report.append("v55 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v55")

    def s_v54():
        """v5.4：圖表數據字卡（各比例、時間、怪資料）、字幕補滿空白、剪同款列不把示範擠小、字幕表 / 精靈不放用不到的按鈕。"""
        bad, res = [], []
        try:
            import numpy as _np54
            from . import cards as _cd54, charts as _ch54, subs as _sb54
            ns_ = _cd54.names("圖表數據")
            if len(ns_) != 6:
                bad.append(f"charts {ns_}")
            odd_ = ["", "只有標題", "亂打\n沒有數字\n：：", "負\nA -5\nB 3\nC 0", "全零\nA 0\nB 0", "多\n" + "\n".join(f"項目{q} {q * 1.5}" for q in range(20)),
                    "很長\n這個名字真的非常非常非常長 123,456,789.25 公里", "%\n達成 135%"]
            for n_ in ns_:
                for (W_, H_) in ((320, 180), (180, 320), (200, 200), (420, 180), (40, 24), (17, 9)):
                    for t_ in (0.0, 0.8, 2.5, 4.99):
                        for x_ in ([_cd54.sample_text(n_)] + (odd_ if W_ == 320 else [])):
                            o_ = _cd54.render(n_, t_, 5.0, W_, H_, x_)
                            if o_.shape != (H_, W_, 4):
                                bad.append(f"shape {n_}")
                if _cd54.render(n_, 2.5, 5.0, 640, 360)[:, :, 3].mean() < 60:
                    bad.append("empty " + n_)
            r_ = _ch54.parse_rows(["1月 3,200 元", "存款：-300.5元", "沒有", "12"])
            if [(a, b, c) for a, b, c, _d in r_] != [("1月", 3200.0, "元"), ("存款", -300.5, "元"), ("第 3 項", 12.0, "")]:
                bad.append(f"parse {r_}")
            # 字幕補滿空白：短的補、長停頓不動
            p_ = Project.new("16:9")
            for a_, b_ in ((0, 1), (1.4, 2), (5, 6)):
                p_.clips.append(_sb54.new_sub(p_, a_, b_, "字"))
            if _sb54.fill_gaps(p_) != 1 or abs(_sb54.items_of(p_)[0].end - 1.4) > 0.01 or abs(_sb54.items_of(p_)[1].end - 2) > 0.01:
                bad.append("fill gaps")
            # 剪同款：示範畫面要夠大、左邊素材區不能被擠窄
            w.show_right("props")
            w.apply_layout("預設")
            app.processEvents()
            lw_ = w.library.width()
            w.library.show_page("爆款")
            w.show_demo("hot", next(iter(w.library.hot_grid._items)))
            for _ in range(5):
                app.processEvents()
            res.append(f"lib {lw_}->{w.library.width()} demo {w.demo_view.screen.width()}x{w.demo_view.screen.height()} panel {w.demo_view.hot_panel.height()}")
            if w.width() >= 1500 and w.library.width() < lw_ - 30:
                bad.append("library squeezed")
            if w.demo_view.hot_panel.height() > 190:
                bad.append("hot panel too tall")
            shot("54_hot_demo")()
            w.demo_view.close_demo()
            ph_ = next((c for c in w.p.clips if c.kind in ("photo", "video")), None)
            if ph_:
                w.select([ph_.id])
            for m_ in ("subs", "wizard", "mixer", "settings"):
                w.show_right(m_)
                app.processEvents()
                if not w.kf_wrap.isHidden():
                    bad.append("kf buttons in " + m_)
                if m_ == "subs":
                    from .library import CardButton as _CB54
                    for b_ in w.sub_panel.cards.buttons:
                        if b_.isVisible() and b_.name_lbl.width() < b_.name_lbl.sizeHint().width():
                            bad.append("cut " + b_.text())
                    shot("54_subs")()
            w.show_right("props")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-900:])
        report.append("v54 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v54")

    def s_v53():
        """v5.3（F150）：素材區省空間：縮圖卡剛好排滿、每格照片不同、滑鼠移上去才動、按鈕一行三張卡、字沒被切掉。"""
        bad, res = [], []
        try:
            from . import library as _lb53, fxgrid as _fg53, demo as _dm53, fx
            lib_ = w.library
            # 照片：每一頁相鄰的格子都不同、轉場前後兩張不同、照片真的存在
            for kind_, names_ in (("trans", [n for n in fx.TRANSITIONS if n != "無"]), ("filter", [n for n in fx.FILTERS if n != "無"]),
                                  ("effect", [n for n in fx.EFFECTS if n != "無"])):
                ph_ = [_dm53.show_photo(kind_, n) for n in names_]
                if any(a == b for a, b in zip(ph_, ph_[1:])) or len(set(ph_)) < min(len(ph_), 40):
                    bad.append(f"same photo {kind_} {len(set(ph_))}")
                if not all(os.path.exists(x) for x in ph_):
                    bad.append("photo missing " + kind_)
            if any(_dm53.show_photo("trans", n) == _dm53.show_photo("trans", n, 1) for n in fx.TRANSITIONS if n != "無"):
                bad.append("trans same pair")
            miss_ = [n for n in _dm53._SHOW + _dm53._SHOW_PEOPLE if not any(os.path.basename(p) == n + ".jpg" for p in _dm53._show_files())]
            if miss_:
                bad.append(f"missing {miss_}")
            # 代表畫面不是整片黑 / 白
            r_ = _dm53.Renderer(3)
            try:
                for kind_, n_ in (("trans", "黑場過渡"), ("trans", "白場過渡"), ("filter", "黑白"), ("style", "經典白字"),
                                  ("text_in", "打字機"), ("sticker", "愛心"), ("card", "大標題淡入")):
                    im_ = r_.still(kind_, n_, 240, 135)
                    if im_.shape != (135, 240, 3) or im_.std() < 8:
                        bad.append(f"still {kind_} {n_} {im_.std():.0f}")
            finally:
                r_.close()
            # 版面：格子排滿、沒有大黃字、按鈕卡片字沒被切掉
            for pg_ in ("轉場", "濾鏡", "文字", "貼圖", "爆款", "音效", "素材", "音樂", "一鍵\nAI"):
                lib_.show_page(pg_)
                app.processEvents()
                for g_ in lib_.stack.currentWidget().findChildren(_fg53.CardList):
                    if g_.isVisible() and g_.width() > 260:
                        used_ = g_.cols * g_.gridSize().width()
                        if g_.cols < 2 or g_.viewport().width() - used_ > g_.gridSize().width() * 0.4:
                            bad.append(f"grid {pg_.strip()} {g_.cols}x{g_.gridSize().width()} / {g_.viewport().width()}")
                        if pg_ == "轉場":
                            res.append(f"cols={g_.cols}")
                for b_ in lib_.stack.currentWidget().findChildren(_lb53.CardButton):
                    if b_.isVisible() and (b_.height() < b_.name_lbl.sizeHint().height() or b_.name_lbl.width() < b_.name_lbl.sizeHint().width()):
                        bad.append(f"card {b_.text()} {b_.width()}x{b_.height()}")
            if not (_lb53.HelperGrid and lib_.b_rec.text() == "錄音旁白"):
                bad.append("b_rec")
            lib_.set_recording(True)
            if lib_.b_rec.text() != "停止錄音":
                bad.append("rec text")
            lib_.set_recording(False)
            # 滑鼠移上去才播
            lib_.show_page("轉場")
            app.processEvents()
            g_ = lib_.trans_grid
            n_ = next(iter(g_._items))
            if g_._timer.isActive():
                bad.append("moving without hover")
            g_._set_hover(n_)
            t0_ = time.time()
            while (("trans", n_) not in _fg53._STRIPS) and time.time() - t0_ < 20:
                app.processEvents()
                time.sleep(0.02)
            if ("trans", n_) not in _fg53._STRIPS or not g_._timer.isActive():
                bad.append("hover strip")
            g_._set_hover("")
            if g_._timer.isActive():
                bad.append("hover stop")
            # AI 頁分類會捲到那一組
            tp_ = lib_.tab_pages[lib_.pages["一鍵\nAI"][0]]
            lib_.show_page("一鍵\nAI")
            app.processEvents()
            tp_.select(0, "畫面")
            if lib_.ai_scroll.verticalScrollBar().value() <= 0:
                bad.append("ai jump")
            shot("53_ai_cards")()
            tp_.select(0, "全部")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-900:])
        report.append("v53 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v53")

    def s_v52():
        """v5.2：等化器、聲音對齊、章節進度條、去閃爍、軌道遮罩（Filmora 有、以前沒有的）。"""
        bad, res = [], []
        try:
            import copy as _cp52, tempfile as _tf52, wave as _wv52
            import numpy as _np52
            from .model import Clip as _C52, Marker as _M52
            from .engine import Engine as _E52
            from . import audio as _au52, app_edit as _ae52, chapters as _ch52
            p_ = _cp52.deepcopy(w.p)
            # 等化器：每一種都能混音
            mus_ = next((c for c in p_.clips if c.kind == "audio"), None)
            if mus_:
                for eq_ in list(_au52.EQS)[1:4]:
                    mus_.eq = eq_
                    out_ = os.path.join(_tf52.mkdtemp(), "eq.wav")
                    _au52.render_audio(p_, out_, None, 0, 2.0)
                    if not os.path.exists(out_) or os.path.getsize(out_) < 1000:
                        bad.append("eq " + eq_)
                mus_.eq = "無"
            # 聲音對齊：同一段亂數聲音，一段晚 4.37 秒開始
            d_ = _tf52.mkdtemp()
            rng_ = _np52.random.default_rng(1)
            sr_ = 22050
            sig_ = _np52.zeros(sr_ * 25, _np52.float32)
            k_ = 0
            while k_ < len(sig_) - 6000:
                L_ = int(rng_.integers(500, 6000))
                sig_[k_:k_ + L_] += (rng_.random(L_) - 0.5) * rng_.random() * _np52.hanning(L_)
                k_ += int(rng_.integers(1000, 15000))

            def _wr52(path_, x_):
                f_ = _wv52.open(path_, "wb")
                f_.setnchannels(1)
                f_.setsampwidth(2)
                f_.setframerate(sr_)
                f_.writeframes((_np52.clip(x_, -1, 1) * 32000).astype(_np52.int16).tobytes())
                f_.close()
            _wr52(os.path.join(d_, "a.wav"), sig_)
            _wr52(os.path.join(d_, "b.wav"), sig_[int(4.37 * sr_):] * 0.5)
            a_ = _C52("audio", "t", 2.0, 20, os.path.join(d_, "a.wav"))
            b_ = _C52("audio", "t", 0, 15, os.path.join(d_, "b.wav"))
            off_ = _ae52.sync_offset(a_, b_)
            res.append(f"sync={off_}")
            if off_ is None or abs(off_ - 4.37) > 0.02:
                bad.append(f"sync {off_}")
            # 章節進度條
            p2_ = _cp52.deepcopy(w.p)
            p2_.markers = [_M52(0, "開場"), _M52(p2_.duration() / 2, "第二段")]
            e1_ = _E52(p2_, 320, 180, 30, False)
            f1_ = e1_.frame(p2_.duration() * 0.6)
            e1_.close()
            p2_.chapter_bar = True
            e2_ = _E52(p2_, 320, 180, 30, False)
            f2_ = e2_.frame(p2_.duration() * 0.6)
            e2_.close()
            diff_ = _np52.abs(f1_.astype(int) - f2_.astype(int)).mean(axis=(1, 2))
            if diff_[-20:].mean() < 5 or diff_[:100].mean() > 0.5:
                bad.append("chapter bar")
            if [n for _t, n in _ch52.chapter_list(p2_)] != ["開場", "第二段"]:
                bad.append("chapter list")
            # 去閃爍（影片）
            v_ = next((c for c in p_.clips if c.kind == "video"), None)
            if v_:
                v_.deflicker = True
                e3_ = _E52(p_, 320, 180, 30, False)
                fr_ = e3_.frame(v_.start + min(1.0, v_.dur / 2))
                e3_.close()
                if fr_.max() == 0:
                    bad.append("deflicker black")
            # 軌道遮罩：照片用上面的文字當遮罩 → 字以外的地方看到背景（黑）
            p3_ = _cp52.deepcopy(w.p)
            ph_ = next(c for c in p3_.clips if c.kind == "photo")
            t3_ = ph_.start + ph_.dur / 2
            for c in list(p3_.clips):
                if c is not ph_ and c.kind != "audio" and c.start <= t3_ < c.end:
                    p3_.clips.remove(c)
            # 照片放最上面的影片軌，文字放在正上方那一軌（最下面的文字軌；前面的測試可能多加了軌道）
            top_v_ = [tr for tr in p3_.tracks if tr.kind == "video"][0]
            txt_tr_ = [tr for tr in p3_.tracks if tr.kind == "text"][-1]
            top_v_.hidden = txt_tr_.hidden = False
            ph_.track = top_v_.id
            p3_.clips.append(_C52("text", txt_tr_.id, ph_.start, ph_.dur, text="遮罩", font_size=400))
            ph_.matte = "上一軌的形狀"
            e4_ = _E52(p3_, 320, 180, 30, False)
            fm_ = e4_.frame(t3_)
            e4_.close()
            ph_.matte = "無"
            e5_ = _E52(p3_, 320, 180, 30, False)
            fn_ = e5_.frame(t3_)
            e5_.close()
            dark_ = float((fm_.max(axis=2) < 8).mean())
            res.append(f"matte_dark={dark_:.2f}")
            if not (0.3 < dark_ < 0.98) or _np52.array_equal(fm_, fn_):
                bad.append(f"matte {dark_:.2f}")
            # 音樂接長：歌比影片短 → 副歌重複，結尾對齊影片；再按接回
            from . import music as _mu52
            vis_ = [c for c in w.p.clips if c.is_visual() and c.kind in ("photo", "video")]
            mus_ = [c for c in w.p.clips if c.kind == "audio" and c.dur >= 8 and c.path and os.path.exists(c.path)]
            if vis_ and mus_:
                keep_ = _cp52.deepcopy(w.p.clips)
                mc_ = max(mus_, key=lambda c: c.dur)
                vend_ = max(c.end for c in vis_)
                mc_.start, mc_.src_in = 0.0, 0.0
                mc_.dur = 14.0 if vend_ < 30 else round(vend_ * 0.5, 3)
                L_ = mc_.dur
                sec_ = [[0, L_ * 0.3, "主歌", 0.5], [L_ * 0.3, L_ * 0.7, "副歌", 0.9], [L_ * 0.7, L_, "尾奏", 0.3]]
                fake_ = _mu52.Music(bpm=120, beats=[k * 0.5 for k in range(int(L_ * 2))],
                                    downbeats=[k * 2.0 for k in range(int(L_ / 2))], bars=[k * 2.0 for k in range(int(L_ / 2))],
                                    energy=[0.5] * int(L_ / 2), sections=sec_, drops=[], duration=L_)
                old_an_ = _mu52.analyze
                _mu52.analyze = lambda *_a, **_k: fake_
                n0_ = len(w.p.clips)
                try:
                    if vend_ <= mc_.end + 1:
                        res.append(f"extend skip {vend_:.1f}")
                    else:
                        w.music_remix_toggle()
                        parts_ = [c for c in w.p.clips if getattr(c, "_remix_of", None) == mc_.id]
                        ends_ = max([mc_.end] + [c.end for c in parts_])
                        gaps_ = sorted([mc_] + parts_, key=lambda c: c.start)
                        cont_ = all(abs(a.end - b.start) < 0.01 for a, b in zip(gaps_, gaps_[1:]))
                        res.append(f"extend={len(parts_)} end={ends_:.2f}/{vend_:.2f}")
                        if not parts_ or abs(ends_ - vend_) > 0.1 or not cont_:
                            bad.append(f"extend {len(parts_)} {ends_} {vend_} {cont_}")
                        w.music_remix_toggle()
                        if len(w.p.clips) != n0_ or abs(mc_.dur - L_) > 0.01:
                            bad.append("extend undo")
                finally:
                    _mu52.analyze = old_an_
                    w.p.clips = keep_
                    w.after_edit()
            # 屬性表和小幫手
            from .props import rows_for as _rf52
            if not {"eq", "deflicker", "matte"} <= {r[0] for r in _rf52("video")}:
                bad.append("props rows")
            if not callable(getattr(w, "audio_sync", None)):
                bad.append("audio_sync")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-900:])
        report.append("v52 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v52")

    def s_v421():
        """v4.21（F148-4）：匯出頁（整頁、左邊要放到哪裡、中間設定、右邊摘要、輸出前檢查、進度、完成）。"""
        bad, res = [], []
        try:
            import tempfile as _tf421
            from . import exportpage as _ep421
            w.show_right("props")
            w.open_export_page()
            app.processEvents()
            pg_ = w.export_page
            if not w.export_page_open():
                bad.append("not open")
            if w.p.mode == "video" and sum(b.isVisibleTo(pg_) for b in pg_.dest_btns) != len(_ep421.DESTS):
                bad.append("dests")
            pg_.pick_dest([d[0] for d in _ep421.DESTS].index("YouTube"))
            if w.exp.preset != "YouTube 1080p" or w.exp.resolution != "1080p":
                bad.append(f"youtube {w.exp.preset} {w.exp.resolution}")
            pg_.pick_dest([d[0] for d in _ep421.DESTS].index("GIF 動圖"))
            if w.exp.fmt != "GIF 動圖" or not pg_.target_path().endswith(".gif"):
                bad.append("gif")
            pg_.pick_dest(0)
            if w.exp.fmt == "GIF 動圖":
                bad.append("back to mp4")
            keys_ = [r[0] for r in pg_.table.rows]
            if pg_.table.set_value(keys_.index("filename"), "value", "a/b") is not False:
                bad.append("bad name saved")
            if pg_.table.set_value(keys_.index("folder"), "value", "/沒有這個資料夾") is not False:
                bad.append("bad folder saved")
            tmp_ = _tf421.mkdtemp()
            w.exp.folder = tmp_
            pg_.table.set_value(keys_.index("filename"), "value", "測試匯出")
            app.processEvents()
            if w.exp.filename != "測試匯出":
                bad.append(f"name {w.exp.filename}")
            pg_.refresh()
            for k_, l_ in pg_.sum_labels.items():
                if k_ != "顯示卡" and not l_.text():
                    bad.append("summary " + k_)
            if "MB" not in pg_.foot.text():
                bad.append("foot")
            t_ = time.time()
            while time.time() - t_ < 20 and not pg_._info:
                app.processEvents()
                time.sleep(0.05)
            res.append("cover=" + ("ok" if pg_._info.get("img") is not None else "none"))
            res.append("gpu=" + pg_._info.get("gpu", "")[:30])
            shot("47_export_page")()
            # 真的匯出 1 秒（480p）
            w.in_out = (0.0, 1.0)
            w.exp.range = "選取範圍（入點到出點）"
            w.exp.resolution = "480p"
            w.exp.also = "不要"
            pg_.refresh()
            pg_.start()
            if pg_.state != "run":
                bad.append("not running " + pg_.check.text()[:120])
            t_ = time.time()
            while pg_.state == "run" and time.time() - t_ < 180:
                app.processEvents()
                time.sleep(0.05)
            res.append(f"state={pg_.state} {pg_.run_lab.text()[:60]}")
            out_ = os.path.join(tmp_, "測試匯出.mp4")
            if pg_.state != "done" or not os.path.exists(out_) or os.path.getsize(out_) < 1000:
                bad.append("export failed")
            shot("48_export_done")()
            if not w.qs.value("export_speed", 0):
                bad.append("speed not saved")
            w.close_export_page()
            if w.export_page_open():
                bad.append("close")
            w.exp.range = "全部"
            w.in_out = None
        except Exception:
            bad.append("exception " + traceback.format_exc()[-900:])
        report.append("v421 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v421")

    def s_v420():
        """v4.20（F148-3）：右邊屬性分區（大分頁、小分頁、可收起來的區塊、拉桿＋數字、◆）。"""
        bad, res = [], []
        try:
            from . import propsui as _pu418
            ph_ = next((c for c in w.p.clips if c.kind == "photo"), None)
            if ph_ is None:
                bad.append("no photo")
            else:
                w.show_right("props")
                if w.b_view.isChecked():
                    w.b_view.setChecked(False)
                    w._toggle_props_view()
                w.select([ph_.id])
                app.processEvents()
                nav_ = w.prop_nav
                res.append("tabs=" + "/".join(nav_.tabs()))
                if nav_.tabs()[:3] != ["照片", "調色", "動畫"] or nav_.isHidden():
                    bad.append("tabs")
                if w.props_page.currentWidget() is not w.section_panel:
                    bad.append("not sections")
                titles_ = [x.title for x in w.section_panel.sections]
                res.append("secs=" + ",".join(titles_))
                if titles_[:3] != ["片段", "變形", "合成"]:
                    bad.append("sec order")
                tr_ = next(x for x in w.section_panel.sections if x.title == "變形")
                if not tr_.table.sliders:
                    bad.append("no slider")
                # 在分區表裡打數字：大小 150%
                r_ = next(i for i, k in enumerate(tr_.table.idx) if w.props.rows[k][0] == "scale")
                w.checkpoint()
                if tr_.table.set_value(r_, "value", "150") is False:
                    bad.append("set scale")
                app.processEvents()
                ph_ = w.p.clip(ph_.id)
                if abs(ph_.scale - 1.5) > 1e-6:
                    bad.append(f"scale {ph_.scale}")
                if tr_.table.set_value(r_, "value", "99999") is not False:
                    bad.append("bad value saved")
                if "150" not in tr_.table.cell_text(r_, "value"):
                    bad.append("cell text")
                # 區塊的勾：取消＝回到預設，再勾＝還原
                tr_.check.setChecked(False)
                w.section_panel.toggle_section(tr_, False)
                ph_ = w.p.clip(ph_.id)
                if abs(ph_.scale - 1.0) > 1e-6:
                    bad.append("toggle off")
                tr_ = next(x for x in w.section_panel.sections if x.title == "變形")
                w.section_panel.toggle_section(tr_, True)
                ph_ = w.p.clip(ph_.id)
                if abs(ph_.scale - 1.5) > 1e-6:
                    bad.append("toggle on")
                mo_ = next(x for x in w.section_panel.sections if x.title == "動態效果")
                w.section_panel.toggle_section(mo_, False)
                if w.p.clip(ph_.id).motion != "無":
                    bad.append("motion off")
                w.section_panel.toggle_section(mo_, True)
                if w.p.clip(ph_.id).motion == "無":
                    bad.append("motion on")
                # 切分頁
                nav_.pick("調色", "基本")
                app.processEvents()
                ct_ = [x.title for x in w.section_panel.sections]
                if ct_[:2] != ["濾鏡", "調整"]:
                    bad.append(f"color tab {ct_} {nav_.tab} {nav_.current()[0]} {w.props_page.currentWidget() is w.section_panel}")
                nav_.pick_sub("曲線・HSL・色輪")
                if w.prop_tab != 1 or w.prop_stack.currentIndex() != 1:
                    bad.append("color panel")
                nav_.pick("AI")
                if w.props_page.currentWidget() is not w.ai_props or len(w.ai_props.inner.buttons) < 10:
                    bad.append("ai page")
                nav_.pick("照片", "基本")
                w.set_prop_tab(3)
                if nav_.tab != "動畫" or w.prop_stack.currentIndex() != 4:
                    bad.append("kf sync")
                w.set_prop_tab(0)
                app.processEvents()
                if w.props_page.currentWidget() is not w.section_panel:
                    bad.append("back to sections")
                # 跳到裁切
                if not w.focus_prop_key("crop_l"):
                    bad.append("focus crop")
                app.processEvents()
                nav_.pick("照片", "基本")
                w.section_panel.verticalScrollBar().setValue(0)
                app.processEvents()
                shot("46_props_sections")()
                # 完整表格看法
                w.b_view.setChecked(True)
                w._toggle_props_view()
                if w.props_page.currentWidget() is not w.props or not nav_.isHidden():
                    bad.append("table view")
                w.b_view.setChecked(False)
                w._toggle_props_view()
                # 其他種類也有分頁
                for k_ in ("text", "video", "audio"):
                    c_ = next((c for c in w.p.clips if c.kind == k_), None)
                    if c_:
                        w.select([c_.id])
                        app.processEvents()
                        if nav_.isHidden() or not w.section_panel.sections:
                            bad.append("kind " + k_)
                # 每一種片段：屬性表裡每一項都在某一區（不會不見）
                from .props import rows_for as _rf418
                for k_, lay_ in _pu418.LAYOUT.items():
                    keys_ = {kk for _n, subs_ in lay_ for _s, (_p, secs_) in subs_.items() for sec_ in secs_ for kk in sec_[1]}
                    miss_ = [r[0] for r in _rf418(k_) if r[0] != "§" and r[0] not in keys_]
                    if miss_:
                        bad.append(f"missing {k_}: {miss_}")
                w.undo()
                w.select([])
            # 拿掉的按鈕、區塊不能變成獨立的小視窗
            from PySide6.QtWidgets import QApplication as _QA418
            app.processEvents()
            tops_ = [type(t_).__name__ for t_ in _QA418.topLevelWidgets() if t_.isVisible() and t_ is not w]
            if tops_:
                bad.append(f"stray windows {tops_}")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-900:])
        report.append("v420 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v420")

    def s_v56():
        """v5.6（F155）：時間軸畫出每一種的樣子；轉場放三個位置、左右都能拉、縮小也抓得到、兩段都會動。"""
        bad, res = [], []
        old_ = w.p
        pps0_, xoff0_ = w.timeline.pps, w.timeline.xoff
        try:
            import numpy as _np56
            from PySide6.QtCore import QPoint as _QP56, QPointF as _QF56, QEvent as _QE56, Qt as _Qt56
            from PySide6.QtGui import QMouseEvent as _ME56
            from .model import Project as _P56, Clip as _C56
            from .engine import Engine as _E56
            from .stickers import sticker_path as _sp56
            from . import app_trans as _at56, tlpics as _tp56
            files_ = [os.path.join(demo, x) for x in sorted(os.listdir(demo))]
            ph_ = [f for f in files_ if f.lower().endswith((".jpg", ".png"))][:3]
            vid_ = next((f for f in files_ if f.lower().endswith(".mp4")), None)
            p_ = _P56()
            tx_ = p_.add_track("text")
            top_, ad_, ma_ = (p_.add_track("video") for _ in range(3))
            p_.tracks = [tx_, top_, ad_, ma_]
            p_.clips = [_C56("photo", ma_.id, 0, 4, ph_[0], name="A"), _C56("photo", ma_.id, 4, 4, ph_[1 % len(ph_)], name="B"),
                        _C56("photo", ma_.id, 8, 6, ph_[-1], name="C", scene="照片牆滾動", scene_media=list(ph_)),
                        _C56("photo", ma_.id, 14, 4, ph_[0], name="D", filter="黑白"),
                        _C56("text", tx_.id, 0, 4, text="你好", text_style="金色質感"),
                        _C56("card", tx_.id, 5, 5, card="雙線框標題", text="標題"),
                        _C56("photo", top_.id, 0, 3, _sp56("愛心"), name="愛心", fit="完整顯示"),
                        _C56("element", top_.id, 4, 4, elem="灰塵粒子"), _C56("element", top_.id, 9, 4, elem="漏光暖橘"),
                        _C56("adjust", ad_.id, 0, 4, effect="老電影"), _C56("adjust", ad_.id, 5, 4, filter="復古")]
            w.p = p_
            w.new_token() if hasattr(w, "new_token") else None
            w.sel = []
            w.pause()
            w.after_edit()
            b_ = p_.clips[1]
            tl_ = w.timeline
            w.apply_trans_at("向左推", b_, 0.5)
            w.set_trans_dur(b_, 1.0)
            tl_.xoff, tl_.pps = 0.0, 40.0

            def wait_(sec=40):
                t0_ = time.time()
                while time.time() - t0_ < sec:
                    tl_.viewport().repaint()
                    app.processEvents()
                    time.sleep(0.02)
                    if tl_.pics.idle() and tl_.pics.data:
                        break
            wait_()
            nd_ = {k[0] for k, v in tl_.pics.data.items() if v is not None}
            res.append(f"pics={len(tl_.pics.data)} kinds={''.join(sorted(nd_))}")
            if {"s", "e", "f", "a", "x"} - nd_:
                bad.append(f"missing pics {sorted({'s', 'e', 'f', 'a', 'x'} - nd_)}")
            none_ = [k[0] for k, v in tl_.pics.data.items() if v is None]
            if none_:
                bad.append(f"empty pics {none_[:5]}")
            shot("56_timeline_pictures")()
            # 引擎：正中間＝接縫前就開始換；開頭＝接縫前不動；結尾＝到接縫就換完
            e_ = _E56(p_, 320, 180, 30)
            try:
                for tr_ in (top_, ad_, tx_):
                    tr_.hidden = True

                def fr_(t_, at_, name_="向左推"):
                    b_.trans, b_.trans_at = name_, at_
                    return e_.frame(t_).astype(int)
                A_, B_ = fr_(3.0, 0.0, "無"), fr_(5.0, 0.0, "無")
                df_ = lambda a, b: float(_np56.abs(a - b).mean())
                if df_(fr_(3.7, 0.5), A_) < 2:
                    bad.append("center not started before seam")
                if df_(fr_(3.7, 0.0), A_) > 1.5:
                    bad.append("start pos moved early")
                if df_(fr_(4.02, 1.0), B_) > 3:
                    bad.append("end pos not finished at seam")
                if df_(fr_(4.7, 0.5), B_) > 1.5:
                    bad.append("center too long")
                m1_, m2_ = fr_(3.995, 0.5), fr_(4.005, 0.5)
                if df_(m1_, m2_) > df_(m2_, fr_(4.015, 0.5)) * 1.6 + 1.5:      # 跟旁邊同樣長的時間比，不能突然跳
                    bad.append(f"jump at seam {df_(m1_, m2_):.1f}")
                old_gl_ = os.environ.get("AV_GL")          # 顯示卡算的要跟 CPU 一樣
                os.environ["AV_GL"] = "1"
                g_ = _E56(p_, 320, 180, 30)
                try:
                    if g_.enable_gl():
                        for nm_ in ("淡入淡出", "圓形展開", "向左推"):
                            for t_ in (3.7, 4.2):
                                c0_ = fr_(t_, 0.5, nm_)
                                d_ = df_(g_.frame(t_).astype(int), c0_)
                                if d_ > 2.5 or g_.gl_failed:
                                    bad.append(f"gl {nm_} {t_} {d_:.1f}")
                        res.append("gl")
                finally:
                    g_.close()
                    os.environ.pop("AV_GL") if old_gl_ is None else os.environ.update(AV_GL=old_gl_)
                if vid_:                    # 影片剪掉的前面還有畫面：轉場先開始時會動，不會停住
                    v_ = _C56("video", ma_.id, 4, 3, vid_, src_in=3.0, src_len=15.0)
                    f1_, f2_ = e_.clip_layer(v_, 3.2)[0].astype(int), e_.clip_layer(v_, 3.9)[0].astype(int)
                    if df_(f1_, f2_) < 0.05:
                        bad.append("video head not moving")
            finally:
                e_.close()
                for tr_ in (top_, ad_, tx_):
                    tr_.hidden = False
            # 用滑鼠拉：時間軸縮到很小也要抓得到左右兩邊
            row_ = next(r for r in tl_.rows() if r[0].id == ma_.id)
            y_ = int(row_[1] + row_[2] * 0.6)
            vp_ = tl_.viewport()

            def drag_(x0, x1):
                for typ_, x_, bt_, bs_ in ([(_QE56.MouseButtonPress, x0, _Qt56.LeftButton, _Qt56.LeftButton)]
                                           + [(_QE56.MouseMove, x0 + (x1 - x0) * k / 6, _Qt56.NoButton, _Qt56.LeftButton) for k in range(1, 7)]
                                           + [(_QE56.MouseButtonRelease, x1, _Qt56.LeftButton, _Qt56.NoButton)]):
                    pt_ = _QP56(int(x_), y_)
                    app.sendEvent(vp_, _ME56(typ_, _QF56(pt_), _QF56(vp_.mapToGlobal(pt_)), bt_, bs_, _Qt56.NoModifier))
                app.processEvents()
            for pps_ in (6.0, 12.0, 40.0, 120.0):
                for side_ in ("left", "right"):
                    for at_ in (0.0, 0.5, 1.0):
                        b_.trans, b_.trans_at, b_.trans_dur = "淡入淡出", at_, 1.0
                        tl_.xoff, tl_.pps = 0.0, pps_
                        q_ = tl_.trans_rect(b_, row_[1], row_[2])
                        x_ = q_.left() if side_ == "left" else q_.right()
                        hit_ = tl_.trans_at(_QP56(int(round(x_)), y_))
                        if hit_ != (b_, side_):
                            bad.append(f"handle {pps_} {side_} {at_} {hit_[1]}")
                            continue
                        d_ = max(12, pps_ * 0.5)
                        drag_(x_, x_ + (-d_ if side_ == "left" else d_))
                        if not b_.trans_dur > 1.05:
                            bad.append(f"longer {pps_} {side_} {at_} {b_.trans_dur}")
                        if b_.trans_dur > _at56.max_trans(p_, b_) + 0.011:
                            bad.append(f"over max {b_.trans_dur}")
                        if at_ == 0.5 and b_.trans_at != 0.5:
                            bad.append(f"center moved {b_.trans_at}")
            tl_.pps = 40.0
            b_.trans_at, b_.trans_dur = 0.5, 2.0
            q_ = tl_.trans_rect(b_, row_[1], row_[2])
            drag_(q_.right(), q_.right() - 20)
            if not b_.trans_dur < 1.2:
                bad.append(f"shorter {b_.trans_dur}")
            w.undo()
            b_ = w.p.clip(b_.id)
            if abs(b_.trans_dur - 2.0) > 0.01:
                bad.append(f"undo {b_.trans_dur}")
            # 拖進來：接縫左邊／上面／右邊
            sx_ = tl_.t2x(b_.start)
            for dx_, want_ in ((-40, 1.0), (0, 0.5), (40, 0.0)):
                c_, at_ = tl_.seam_drop(_QP56(int(sx_ + dx_), y_))
                if c_ is not b_ or at_ != want_:
                    bad.append(f"drop {dx_} {at_}")
                tl_.trans_drop = (b_.id, at_, "圓形展開")
                tl_.viewport().repaint()
            tl_.trans_drop = None
            from .app import OverflowRow as _OR56      # 工具列的字不能被擠到（v5.5 開程式後字體才套好，會窄幾個像素）
            for r_ in w.findChildren(_OR56):
                bad += [f"toolbar cut {x.text()} {x.width()}<{x.sizeHint().width()} row {r_.width()}" for x in r_.findChildren(type(w.b_vol))
                        if x.isVisible() and x.width() < x.sizeHint().width()]
            # 右邊屬性「放在」；拿掉轉場
            w.select_trans(b_.id)
            r_ = next(i for i, r in enumerate(w.props.rows) if r[0] == "trans_at")
            if w.props.set_value(r_, "value", "上一段的結尾") is False or b_.trans_at != 1.0:
                bad.append(f"props pos {b_.trans_at}")
            if w.props.cell_text(r_, "value") != "上一段的結尾" or w.props.set_value(r_, "value", "亂打") is not False:
                bad.append("props pos text")
            app.processEvents()
            shot("56_transition")()
            # 淺色、直式也畫得出來
            w.p.ratio = "9:16"
            w.after_edit()
            wait_()
            shot("56_vertical")()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-900:])
        finally:
            w.p = old_
            w.sel, w.sel_trans = [], ""
            w.timeline.pps, w.timeline.xoff = pps0_, xoff0_
            w.timeline.trans_drop = None
            w.hist.undo_stack.clear()
            w.refresh_all()
        report.append("v56 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v56")

    def s_v417():
        """v4.17（F148-2）：轉場拖到接縫、接縫上的小方塊、點它右邊改種類/長度、套用到全部接縫、拿掉。"""
        bad, res = [], []
        try:
            from PySide6.QtCore import QPoint as _QP417
            from . import app_trans as _at417
            p_ = w.p
            seams_ = _at417.seam_clips(p_)
            res.append(f"seams={len(seams_)}")
            if not seams_:
                bad.append("no seams")
            else:
                c_ = seams_[0]
                tl_ = w.timeline
                w.timeline.ensure_visible(c_.start)
                app.processEvents()
                row_ = next(r for r in tl_.rows() if r[0].id == c_.track)
                pt_ = _QP417(int(tl_.t2x(c_.start)) + 4, int(row_[1] + row_[2] / 2))
                if tl_.seam_at(pt_) is not c_:
                    bad.append("seam_at")
                w.apply_trans_at("淡入淡出", c_, 0.5)
                rc_ = tl_.trans_rect(c_, row_[1], row_[2])
                pt_ = _QP417(int(rc_.center().x()), int(row_[1] + row_[2] / 2))
                if c_.trans != "淡入淡出" or w.sel_trans != c_.id or w.props.kind != "transition":
                    bad.append(f"apply {c_.trans} {w.sel_trans} {w.props.kind}")
                if not w.trans_wrap.isVisible() or w.right_title.text() != "轉場":
                    bad.append("panel")
                hit_, where_ = tl_.trans_at(pt_)
                if hit_ is not c_ or where_ != "body":
                    bad.append(f"trans_at {where_}")
                # 長度：太長標紅不存
                r_ = next(i for i, r in enumerate(w.props.rows) if r[0] == "trans_dur")
                if w.props.set_value(r_, "value", "99") is not False and c_.trans_dur > 5:
                    bad.append("dur too long saved")
                if w.props.set_value(r_, "value", "0.6") is False:
                    bad.append("dur 0.6")
                app.processEvents()
                if abs(c_.trans_dur - 0.6) > 1e-6:
                    bad.append(f"dur {c_.trans_dur}")
                w.set_trans_dur(c_, 100)
                if c_.trans_dur > _at417.max_trans(p_, c_) + 1e-6:
                    bad.append("max")
                w.set_trans_dur(c_, 0.8)
                shot("45_transition")()
                # 換種類：選著小方塊時在轉場頁雙擊
                w.fx_apply("trans", "黑場過渡")
                if c_.trans != "黑場過渡":
                    bad.append("swap")
                w.trans_to_all_seams()
                same_ = [o for o in _at417.seam_clips(p_, c_.track) if o.trans == "黑場過渡"]
                res.append(f"all={len(same_)}")
                if len(same_) != len(_at417.seam_clips(p_, c_.track)):
                    bad.append("all seams")
                w.select_trans(c_.id)
                w.delete_selected()
                if c_.trans != "無" or w.sel_trans:
                    bad.append("delete")
                w.undo()
                if (w.p.clip(c_.id) or c_).trans != "黑場過渡":
                    bad.append("undo")
                w.select([])
        except Exception:
            bad.append("exception " + traceback.format_exc()[-700:])
        report.append("v417 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v417")

    def s_v416():
        """v4.16：顯示卡（OpenGL）放照片影片、疊畫面 — 畫面要跟 CPU 一樣；開不起來或出錯要退回 CPU。"""
        res, bad = [], []
        try:
            import numpy as _np416
            from .engine import Engine as _En416
            from . import glcomp as _gl416, accel as _ac416
            r_ = _gl416.bench_and_check(320, 180)
            res.append(f"bench={r_.get('diff')}/{r_.get('why', '')}")
            if "diff" in r_ and r_["diff"] >= 2:
                bad.append(f"bench diff {r_['diff']}")
            if not callable(getattr(_ac416, "gl_ok", None)):
                bad.append("gl_ok")
            old_ = os.environ.get("AV_GL")
            os.environ["AV_GL"] = "1"
            a_, b_ = _En416(w.p, 480, 270, 30), _En416(w.p, 480, 270, 30)
            try:
                on_ = b_.enable_gl()
                res.append(f"gl={on_}")
                dur_ = max(1.0, w.p.duration())
                dm_ = 0.0
                for k_ in range(12):
                    t_ = dur_ * k_ / 12
                    d_ = float(_np416.abs(a_.frame(t_).astype(int) - b_.frame(t_).astype(int)).mean())
                    dm_ = max(dm_, d_)
                res.append(f"maxdiff={dm_:.2f}")
                if on_ and (dm_ > 2.5 or b_.gl_failed):
                    bad.append(f"gl frames diff={dm_:.2f} failed={b_.gl_failed}")
                if on_:
                    res.append(f"draws={b_.gl.stats['draw'] if b_.gl else '-'}")
                    # 出錯要退回 CPU：故意弄壞
                    def _boom(*_a):
                        raise RuntimeError("test")
                    b_.gl.to_cpu = b_.gl.draw = _boom
                    b_.gl.where = "gpu"
                    fr_ = b_.frame(dur_ * 0.3)
                    if fr_.shape != (270, 480, 3) or b_.gl is not None or not b_.gl_failed:
                        bad.append("fallback")
            finally:
                a_.close()
                b_.close()
                if old_ is None:
                    os.environ.pop("AV_GL", None)
                else:
                    os.environ["AV_GL"] = old_
            os.environ["AV_GL"] = "0"
            e_ = _En416(w.p, 320, 180, 30)
            if e_.enable_gl():
                bad.append("AV_GL=0 still on")
            e_.close()
            if old_ is None:
                os.environ.pop("AV_GL", None)
            else:
                os.environ["AV_GL"] = old_
            if not any("OpenGL" in x for x in _ac416.summary_lines()):
                bad.append("summary")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-700:])
        report.append("v416 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v416")

    def s_v415():
        """v4.15：Filmora 式素材區（9 個大分頁、左邊分類欄、搜尋）、依螢幕自動放大、輸出速度報告。"""
        bad, res = [], []
        try:
            from . import library as _lb415, app as _ap415, export as _ex415, fx as _fx415
            from .engine import Engine as _En415
            lib_ = w.library
            names_ = [lib_.group.button(i).name for i in range(len(lib_.tab_pages))]
            if names_ != ["媒體", "音訊", "標題", "轉場", "效果", "濾鏡", "貼圖", "範本", "AI"]:
                bad.append(f"tabs {names_}")
            for old_ in ("素材", "爆款", "音樂", "音效", "文字", "字卡", "轉場", "濾鏡", "特效", "元素", "貼圖", "範本", "一鍵\nAI"):
                if old_ not in lib_.pages:
                    bad.append("old page " + old_.replace("\n", ""))
                    continue
                lib_.show_page(old_)
                app.processEvents()
                ti_, ei_ = lib_.pages[old_]
                tp_ = lib_.tab_pages[ti_]
                if lib_.stack.currentIndex() != ti_ or tp_.stack.currentWidget() is None:
                    bad.append("show " + old_)
            # 轉場分類：每個轉場剛好一類
            tc_ = _lb415.transition_cats()
            alln_ = [n_ for v_ in tc_.values() for n_ in v_]
            if sorted(alln_) != sorted(n_ for n_ in _fx415.TRANSITIONS if n_ != "無") or len(alln_) != len(set(alln_)):
                bad.append("trans cats")
            res.append("transcats=" + ",".join(f"{k_}{len(v_)}" for k_, v_ in tc_.items()))
            # 分類＋搜尋
            lib_.show_page("轉場")
            tp_ = lib_.tab_pages[lib_.pages["轉場"][0]]
            g_ = tp_.entries[0]["grid"]
            tp_.select(0, "基礎溶解")
            vis_ = {n_ for n_, it_ in g_._items.items() if not it_.isHidden()}
            if vis_ != set(tc_["基礎溶解"]):
                bad.append("cat filter")
            tp_.search.setText("淡")
            vis_ = {n_ for n_, it_ in g_._items.items() if not it_.isHidden()}
            if not vis_ or any("淡" not in n_ for n_ in vis_):
                bad.append("search")
            tp_.search.setText("")
            tp_.select(0, "全部")
            if any(it_.isHidden() for it_ in g_._items.values()):
                bad.append("all")
            shot("44_library_trans")()
            # 每一頁的格子沒有被擠到看不見
            for tp2_ in lib_.tab_pages:
                if tp2_.tree.width() > lib_.width() * 0.6:
                    bad.append("tree too wide " + tp2_.name)
            # 上面的選單（Filmora 式）：按鈕在、選單裡用到的功能都在
            for b_ in ("b_file", "b_menu_edit", "b_menu_tools", "b_menu_view", "b_menu_help"):
                if not getattr(w, b_, None) or not getattr(w, b_).isVisible():
                    bad.append("menu " + b_)
            for m_ in ("undo", "redo", "cut", "copy", "paste", "duplicate", "delete_selected", "split_at_playhead", "select_all",
                       "copy_fx", "paste_fx", "wizard_open", "ai_autofix_toggle", "open_subs", "make_music",
                       "snap_cuts_to_beats", "pick_best_media", "show_help", "check_update"):
                if not callable(getattr(w, m_, None)):
                    bad.append("menu fn " + m_)
            # 依螢幕自動放大
            if _ap415.auto_zoom(2560, 1440) != "1.5" or _ap415.auto_zoom(1920, 1080) != "" or _ap415.auto_zoom(3840, 2160) != "2":
                bad.append("auto zoom")
            if _ap415.Settings().font_size != "標準" or _ap415.Settings().ui_zoom != "自動（依螢幕）":
                bad.append("defaults")
            # 輸出速度報告
            e_ = _En415(w.p, 320, 180, 30)
            e_.prof = {}
            try:
                for k_ in range(6):
                    e_.frame(1.0 + k_ * 0.5)
            finally:
                e_.close()
            res.append("prof=" + ",".join(sorted(e_.prof)))
            if not e_.prof:
                bad.append("prof empty")
            rep_ = _ex415.speed_report([{"甲": 3.0, "乙": 1.0}, {"甲": 1.0}], 5)
            if rep_[0][0] != "甲" or rep_[0][2] != 80 or "甲 80%" not in _ex415.speed_text(rep_):
                bad.append(f"report {rep_}")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-700:])
        report.append("v415 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v415")

    def s_v414():
        """v4.14：顯示卡分工（每種運算分開判斷）、編碼器開不起來的中文原因、720p 以上影片用顯示卡解碼。"""
        bad = []
        try:
            from . import accel as _ac414, export as _ex414, engine as _en414
            if "610" not in _ex414.hw_reason_text("[h264_nvenc] The minimum required Nvidia driver for nvenc is 610.00 or newer"):
                bad.append("reason nvidia")
            if _ex414.hw_reason_text("[h264_qsv @ 0x5] Error creating a MFX session: -9.").startswith("["):
                bad.append("reason strip")
            old_ = dict(_ac414._STATE)
            try:
                import numpy as _np414
                im_ = _np414.zeros((720, 1280, 3), _np414.uint8)
                _ac414._STATE.update(ocl=True, ops={"blur": True, "resize": False})
                if not _ac414._use(im_, "blur") or _ac414._use(im_, "resize") or _ac414._use(im_, "warp"):
                    bad.append("ops")
                _ac414._STATE.update(ocl=False)
                if _ac414._use(im_, "blur"):
                    bad.append("ocl off")
                r_ = _ac414.resize(im_, (64, 36))
                if r_.shape != (36, 64, 3):
                    bad.append("resize")
            finally:
                _ac414._STATE.clear()
                _ac414._STATE.update(old_)
            ls_ = _ac414.summary_lines()
            if not ls_ or not any("CPU" in x for x in ls_):
                bad.append("summary")
            if _en414.HWDEC_MIN_PX > 1280 * 720:
                bad.append("hwdec")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v414 bad={bad}")
        if bad:
            report.append("FAIL v414")

    def s_v413():
        """v4.13：影片精靈（分段 4 種、影片種類帶出預設、面板、做成影片：取消勾選的段不用、長度、章節、比例、一次復原）。"""
        bad, res = [], []
        old_run, old_conf = w.jobs.run, w.confirm
        saved_, hist_ = w.p, w.hist
        try:
            import shutil as _sh413
            from PIL import Image as _Im413
            from PIL.TiffImagePlugin import IFDRational as _R413
            from . import wizard as _WZ
            from .model import History as _Hi413
            dph_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            srcs_ = sorted(f_ for f_ in os.listdir(dph_) if f_.endswith(".jpg"))[:9]
            root_ = os.path.join(out, "wizard_test")
            _sh413.rmtree(root_, ignore_errors=True)
            plan_ = [("1 開工", "2026:12:08", 43.06, 141.35), ("2 施工", "2026:12:09", 43.19, 140.99),
                     ("3 完成", "2026:12:10", 43.06, 141.35)]
            for k_, f_ in enumerate(srcs_):
                sub_, day_, lat_, lon_ = plan_[k_ // 3]
                os.makedirs(os.path.join(root_, sub_), exist_ok=True)
                im_ = _Im413.open(os.path.join(dph_, f_)).convert("RGB")
                ex_ = _Im413.Exif()
                ex_[306] = f"{day_} {9 + (k_ % 3) * 4:02d}:00:00"         # 9 點、13 點、17 點（隔 4 小時）
                ex_[0x8825] = {1: "N", 2: (_R413(int(lat_)), _R413(int(round(lat_ % 1 * 60))), _R413(0)),
                               3: "E", 4: (_R413(int(lon_)), _R413(int(round(lon_ % 1 * 60))), _R413(0))}
                im_.save(os.path.join(root_, sub_, f"p{k_}.jpg"), exif=ex_)
            song_ = os.path.join(demo, "song.mp3") if demo else ""
            if song_ and os.path.exists(song_):
                _sh413.copy(song_, os.path.join(root_, "song.mp3"))
            media_, music_ = _WZ.scan_folder(root_)
            items_ = _WZ.quick_info(media_, root_)
            segs_ = {m_: _WZ.make_segments(items_, m_) for m_ in _WZ.SPLITS}
            res.append("segs=" + ",".join(f"{len(v_)}" for v_ in segs_.values()))
            if len(media_) != 9 or len(music_) != (1 if song_ else 0):
                bad.append(f"scan {len(media_)} {len(music_)}")
            d_ = segs_["依日期和地點"]
            if [x_["label"] for x_ in d_] != ["第一天", "第二天", "第三天"] or d_[0]["where"] != "札幌" or d_[1]["where"] != "小樽":
                bad.append("by day " + str([(x_["label"], x_["where"]) for x_ in d_]))
            if [x_["label"] for x_ in segs_["依子資料夾"]] != ["1 開工", "2 施工", "3 完成"]:
                bad.append("by folder")
            if len(segs_["依拍攝時間"]) != 9 and len(segs_["依拍攝時間"]) != 3:
                bad.append(f"by time {len(segs_['依拍攝時間'])}")
            if len(segs_["不分段"]) != 1 or segs_["不分段"][0]["n"] != 9:
                bad.append("none")
            # ---- 面板
            w.p, w.hist = Project.new("16:9"), _Hi413()
            w.refresh_all()
            w.jobs.run = lambda title, job, *a, on_done=None, **k: on_done(job(lambda *_: None, lambda: False, lambda *_: None))
            w.confirm = lambda t: True
            w.library.show_page("一鍵\nAI")
            w.library.wizard_btn.click()
            app.processEvents()
            pnl_ = w.wizard_panel
            if w.right_mode != "wizard" or w.prop_stack.currentIndex() != 5 or not pnl_.isVisible():
                bad.append("panel")
            pnl_.set_folder(root_)
            app.processEvents()
            if len(pnl_.items) != 9 or len(pnl_.segs.segs) != 3:
                bad.append(f"panel scan {len(pnl_.items)} {len(pnl_.segs.segs)}")
            fm_ = pnl_.form
            rk_ = [k_ for k_, *_ in _WZ.ROWS]
            fm_.commit_text(rk_.index("kind"), 1, "工作專案")
            for _ in range(5):
                app.processEvents()
            if fm_.form["split"] != "依子資料夾" or fm_.form["style"] != "簡約質感" or pnl_.segs.segs[0]["label"] != "1 開工":
                bad.append(f"kind defaults {fm_.form['split']} {fm_.form['style']}")
            fm_.commit_text(rk_.index("length"), 1, "約 30 秒")
            fm_.commit_text(rk_.index("ratio"), 1, "9:16 直式")
            fm_.commit_text(rk_.index("title"), 1, "工程紀錄")
            fm_.commit_text(rk_.index("length"), 1, "約 99 分鐘")       # 選項以外：標紅不存
            for _ in range(5):
                app.processEvents()
            if fm_.form["length"] != "約 30 秒" or not fm_.errors:
                bad.append("form validate")
            fm_.errors.clear()
            fm_.refresh()
            pnl_.segs.segs[2]["use"] = False
            pnl_.segs.refresh()
            pnl_._update_info()
            sg_ = pnl_.segs
            need_ = sum(sg_.columnWidth(i_) for i_ in range(sg_.columnCount()) if not sg_.isColumnHidden(i_))
            if need_ > sg_.viewport().width() + 2 or sg_.columnWidth(2) < 40:
                bad.append(f"seg table too wide {need_}>{sg_.viewport().width()} where={sg_.columnWidth(2)}")
            shot("42_wizard")()
            w.wizard_make()
            app.processEvents()
            paths_ = {c_.path for c_ in w.p.clips if c_.kind in ("photo", "video")}
            dur_ = w.p.duration()
            res.append(f"clips={len(w.p.clips)} dur={dur_:.1f} ratio={w.p.ratio}")
            if not paths_ or any("3 完成" in x_ for x_ in paths_):
                bad.append("unchecked seg used")
            if dur_ > 31.5 or dur_ < 5:
                bad.append(f"dur {dur_:.1f}")
            if w.p.ratio != "9:16":
                bad.append("ratio")
            chs_ = [c_.text for c_ in w.p.clips if c_.kind == "card" and "施工" in (c_.text or "") or
                    c_.kind == "card" and "開工" in (c_.text or "")]
            if len(chs_) != 1:
                bad.append(f"chapters once {chs_}")
            if not any(c_.kind == "card" and "2 施工" in (c_.text or "") for c_ in w.p.clips):
                bad.append("chapter " + str([c_.text for c_ in w.p.clips if c_.kind == "card"]))
            if not any(c_.kind == "audio" for c_ in w.p.clips):
                bad.append("music")
            if any(c_.kind in ("text", "card") and any(k_ in (c_.text or "") for k_ in ("好吃", "必點")) for c_ in w.p.clips):
                bad.append("wrong template words")
            from .tpl2 import PRO as _PRO413
            for k_ in _WZ.KINDS:                                  # 每種影片種類挑到的範本都沒有別種的字
                st_ = _WZ.KIND_DEFAULTS[k_][1]
                for sd_ in range(6):
                    t_ = _WZ.pick_template_for(k_, st_, sd_)
                    if t_ and _PRO413[t_].get("words") and t_ not in _WZ.KIND_FAVORITE.get(k_, []):
                        bad.append(f"tpl {k_} {t_}")
            w.render_sync()
            shot("43_wizard_done")()
            w.undo()
            if w.p.clips or w.p.ratio != "16:9":
                bad.append(f"undo {len(w.p.clips)} {w.p.ratio}")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-700:])
        finally:
            w.jobs.run, w.confirm = old_run, old_conf
            w.p, w.hist = saved_, hist_
            w.refresh_all()
            w.show_right("props")
        report.append("v413 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v413")

    def s_v412():
        """v4.12：一鍵AI 頁的小幫手按鈕（每顆都接到主視窗的功能、名字和快速鍵沒被切掉、兩欄一樣寬、按了不會壞）。"""
        bad = []
        try:
            from . import library as _lb412
            w.library.show_page("一鍵\nAI")
            app.processEvents()
            btns = w.library.helper_btns
            n_ = sum(len(it) for _t, it in _lb412.HELPERS)
            if len(btns) != n_:
                bad.append(f"count {len(btns)}/{n_}")
            w.library.show_ai("全部")
            app.processEvents()
            for name_, b_ in btns.items():
                if not b_.isEnabled():
                    bad.append("disabled " + name_)
                if b_.isVisible():
                    need_ = max(b_.name_lbl.sizeHint().width(), b_.key_lbl.sizeHint().width()) + b_._ip + 6
                    vr_ = b_.visibleRegion().boundingRect()
                    if b_.width() < need_ + 8 or (vr_.height() > 0 and vr_.width() < b_.width()):
                        bad.append(f"cut {name_} {b_.width()}<{need_}")
            ws_ = {b_.width() for b_ in btns.values() if b_.isVisible()}
            if len(ws_) > 1 and max(ws_) - min(ws_) > 2:
                bad.append(f"widths {sorted(ws_)}")
            from PySide6.QtWidgets import QScrollArea as _SA412, QWidget
            sa_ = [x for x in w.library.findChildren(_SA412) if x.widget() is not None and x.widget().isAncestorOf(btns["AI 補光"])]
            if sa_:
                if sa_[0].widget().width() > sa_[0].viewport().width() + 1:
                    bad.append(f"page too wide {sa_[0].widget().width()}>{sa_[0].viewport().width()}")
                    for ch_ in sa_[0].widget().findChildren(QWidget):
                        if ch_.parent() is sa_[0].widget() and ch_.minimumSizeHint().width() > sa_[0].viewport().width():
                            bad.append(f"wide {type(ch_).__name__} {getattr(ch_, 'text', lambda: '')()!r} {ch_.minimumSizeHint().width()}")
            shot("41_ai_helpers")()
            for nm_ in ("AI 白平衡", "卡點閃光"):          # 按兩次（套用、改回）不會出錯
                btns[nm_].click()
                app.processEvents()
                btns[nm_].click()
                app.processEvents()
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v412 bad={bad}")
        if bad:
            report.append("FAIL v412")

    def s_v411():
        """v4.11：流星劃過轉場（各比例大小、頭尾等於前後兩段、中間有亮光、很小的畫面不壞、名字不重複）。"""
        bad = []
        try:
            import numpy as _np411
            from . import fx as _fx411
            if _fx411.TRANSITIONS.count("流星劃過") != 1:
                bad.append("name")
            for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (17, 9), (8, 8)):
                A_ = _np411.full((H_, W_, 3), 40, _np411.uint8)
                B_ = _np411.full((H_, W_, 3), 90, _np411.uint8)
                a_ = _np411.full((H_, W_), 255, _np411.uint8)
                for p_ in (0.0, 0.3, 0.5, 0.7, 1.0):
                    r_, al_ = _fx411.transition("流星劃過", (A_, a_), (B_, a_), p_, W_, H_)
                    if r_.shape != (H_, W_, 3) or al_.shape != (H_, W_):
                        bad.append(f"shape {W_}x{H_} {p_}")
                    elif min(W_, H_) >= 100:
                        if p_ == 0.0 and abs(float(r_.mean()) - 40) > 2:
                            bad.append(f"start {r_.mean():.0f}")
                        if p_ == 1.0 and abs(float(r_.mean()) - 90) > 2:
                            bad.append(f"end {r_.mean():.0f}")
                        if p_ == 0.5 and not r_.max() > 200:
                            bad.append(f"no meteor {r_.max()}")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v411 bad={bad}")
        if bad:
            report.append("FAIL v411")

    def s_v49():
        """v4.9：散景光斑轉場（各比例大小、頭尾等於前後兩段、中間有光斑、很小的畫面不壞、名字不重複）。"""
        bad = []
        try:
            import numpy as _np49
            from . import fx as _fx49
            if "散景光斑" not in _fx49.TRANSITIONS or _fx49.TRANSITIONS.count("散景光斑") != 1:
                bad.append("name")
            for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (17, 9), (8, 8)):
                A_ = _np49.full((H_, W_, 3), 40, _np49.uint8)
                B_ = _np49.full((H_, W_, 3), 90, _np49.uint8)
                a_ = _np49.full((H_, W_), 255, _np49.uint8)
                for p_ in (0.0, 0.2, 0.5, 0.8, 1.0):
                    r_, al_ = _fx49.transition("散景光斑", (A_, a_), (B_, a_), p_, W_, H_)
                    if r_.shape != (H_, W_, 3) or al_.shape != (H_, W_):
                        bad.append(f"shape {W_}x{H_} {p_}")
                    elif min(W_, H_) >= 100:
                        if p_ == 0.0 and abs(float(r_.mean()) - 40) > 2:
                            bad.append(f"start {r_.mean():.0f}")
                        if p_ == 1.0 and abs(float(r_.mean()) - 90) > 2:
                            bad.append(f"end {r_.mean():.0f}")
                        if p_ == 0.5 and not r_.max() > 140:
                            bad.append(f"no bokeh {r_.max()}")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v49 bad={bad}")
        if bad:
            report.append("FAIL v49")

    def s_v48():
        """v4.8：Alt+Shift+V AI 鮮豔（淡的加、鮮豔的/黑白/夜景不動、人像少加、自己調過的與套濾鏡的不動、再按拿掉）。"""
        bad = []
        try:
            import numpy as _np48
            import tempfile as _tf48
            from PIL import Image as _Im48
            from .model import History as _Hi48
            from .app_edit import EditActions as _EA48
            dph_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            src_ = os.path.join(dph_, "p_kids_3.jpg")
            if os.path.exists(src_):
                td_ = _tf48.mkdtemp(prefix="av_viv_")
                im_ = _np48.asarray(_Im48.open(src_).convert("RGB"))
                gr_ = im_.mean(axis=2, keepdims=True)
                dull_ = (im_ * 0.25 + gr_ * 0.75).astype(_np48.uint8)
                bw_ = _np48.repeat(gr_, 3, axis=2).astype(_np48.uint8)
                dk_ = (dull_ * 0.15).astype(_np48.uint8)
                if _EA48.vivid_plan(_EA48.vivid_info(im_)) is not None:
                    bad.append("vivid photo planned")
                pl_ = _EA48.vivid_plan(_EA48.vivid_info(dull_))
                if not pl_ or not 0.1 <= pl_ <= 0.28:
                    bad.append(f"dull plan {pl_}")
                if _EA48.vivid_plan(_EA48.vivid_info(bw_)) is not None or _EA48.vivid_plan(_EA48.vivid_info(dk_)) is not None:
                    bad.append("bw/night planned")
                if _EA48.vivid_info(_np48.zeros((2, 2, 3), _np48.uint8)) is not None or _EA48.vivid_plan(None) is not None:
                    bad.append("tiny/none")
                sk_ = _np48.zeros((60, 60, 3), _np48.uint8) + _np48.array([200, 160, 140], _np48.uint8)
                sk_ = (sk_ * 0.55 + sk_.mean(axis=2, keepdims=True) * 0.45).astype(_np48.uint8)
                ld_ = (sk_ * 0 + _np48.array([150, 170, 160], _np48.uint8)).astype(_np48.uint8)
                ps_, pl2_ = _EA48.vivid_plan(_EA48.vivid_info(sk_)), _EA48.vivid_plan(_EA48.vivid_info(ld_))
                if ps_ and pl2_ and ps_ >= pl2_:
                    bad.append(f"skin not less {ps_} {pl2_}")
                df_ = os.path.join(td_, "dull.jpg")
                _Im48.fromarray(dull_).save(df_, quality=92)
                pq_ = Project.new("16:9")
                tid_ = pq_.main_track().id
                cs_ = [Clip("photo", tid_, k_ * 2.0, 2.0, f_) for k_, f_ in enumerate([df_, src_, df_, df_])]
                cs_[2].saturation = -0.3                         # 自己調過的不動
                cs_[3].filter = "黑白" if "黑白" in __import__("studio.fx", fromlist=["x"]).FILTERS else list(__import__("studio.fx", fromlist=["x"]).FILTERS)[1]
                pq_.clips += cs_
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pq_, _Hi48()
                try:
                    w.sel = []
                    w.vivid_toggle()
                    if not (cs_[0].saturation >= 0.1 and cs_[1].saturation == 0 and cs_[2].saturation == -0.3 and cs_[3].saturation == 0):
                        bad.append(f"plan {[c_.saturation for c_ in cs_]}")
                    w.vivid_toggle()
                    if abs(cs_[0].saturation) > 1e-6 or cs_[2].saturation != -0.3:
                        bad.append(f"undo {cs_[0].saturation}")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                import shutil as _sh48
                _sh48.rmtree(td_, ignore_errors=True)
            else:
                report.append("v48 note: 沒有示範照片")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v48 bad={bad}")
        if bad:
            report.append("FAIL v48")

    def s_v47():
        """v4.7：河燈祈福場景（各比例、張數、時間點；燈箱在畫面內、左右置中）、範本＋音效＋配樂風格。"""
        bad = []
        try:
            from . import scenes as _scn, hot as _hot
            from .tpl2 import build_pro as _bp
            from .app_more import _style_for as _sf47
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7, 12):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.3, 0.9, 1.6, 3.3, 5.9, 7.99, 8.0):
                        o_ = _scn._FX["河燈祈福"](_scn.Ctx((phs_ * 12)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["河燈祈福"][1], 3))
                        if o_.shape[:2] != (H_, W_):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((320, 180), (180, 320), (256, 256), (420, 180)):
                g_ = _scn._rvl_geo(W_, H_)
                if not (g_["top"] > H_ * 0.12 and g_["bw"] * 1.22 <= W_ * 0.9 and g_["fy"] < H_ * 0.9 and g_["top"] > g_["hy"] * 0.2):
                    bad.append(f"lantern outside {W_}x{H_}")
            t_ = _hot.HOT.get("河燈祈福")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            elif _sf47(t_) != "東方古風":
                bad.append("music style")
            pz_ = Project.new("9:16")
            _bp(pz_, "河燈祈福", phs_ * 3, None, "測試")
            if "音效：紙船漂流" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "河燈祈福"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v47 bad={bad}")
        if bad:
            report.append("FAIL v47")

    def s_v46():
        """v4.6：Alt+Shift+N AI 降噪（有顆粒的加、乾淨的不動、自己調過的不動、再按拿掉；降噪真的變乾淨、邊緣不糊、很小的畫面不壞）。"""
        bad = []
        try:
            import numpy as _np46
            import tempfile as _tf46
            from PIL import Image as _Im46
            from .model import History as _Hi46
            from .app_edit import EditActions as _EA46
            from . import fx as _fx46
            dph_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            src_ = os.path.join(dph_, "p_family_1.jpg")
            for sz_ in ((1, 1), (5, 7), (9, 16)):
                o_ = _fx46.denoise_img(_np46.full(sz_ + (3,), 120, _np46.uint8), 0.8)
                if o_.shape != sz_ + (3,):
                    bad.append(f"tiny {sz_}")
            if os.path.exists(src_):
                td_ = _tf46.mkdtemp(prefix="av_dn_")
                im_ = _np46.asarray(_Im46.open(src_).convert("RGB"))
                rg_ = _np46.random.default_rng(7)
                nz_ = _np46.clip(im_.astype(_np46.float32) + rg_.normal(0, 12, im_.shape[:2])[:, :, None]
                                 + rg_.normal(0, 9, im_.shape), 0, 255).astype(_np46.uint8)
                nzf_ = os.path.join(td_, "noisy.png")
                _Im46.fromarray(nz_).save(nzf_)
                ps_ = lambda a_, b_: 10 * _np46.log10(255.0 ** 2 / _np46.mean((a_.astype(float) - b_.astype(float)) ** 2))
                if _EA46.denoise_plan(_EA46.noise_level(im_)) is not None:
                    bad.append("clean photo planned")
                amt_ = _EA46.denoise_plan(_EA46.noise_level(nz_))
                if not amt_:
                    bad.append("noisy not planned")
                else:
                    c0_ = Clip("photo", "t", 0, 2, nzf_)
                    c0_.pdenoise = amt_
                    out_ = _fx46.apply_color(nz_, _fx46.clip_color_params(c0_))
                    if not ps_(out_, im_) > ps_(nz_, im_) + 4:
                        bad.append(f"denoise weak {ps_(nz_, im_):.1f}->{ps_(out_, im_):.1f}")
                    if _EA46.denoise_plan(_EA46.noise_level(out_)) and _EA46.noise_level(out_) > _EA46.noise_level(nz_) * 0.5:
                        bad.append("still noisy")
                    if abs(float(out_.mean()) - float(nz_.mean())) > 3:
                        bad.append("brightness changed")
                if ps_(_fx46.denoise_img(im_, 0.5), im_) < 34:
                    bad.append("clean photo too soft")
                pq_ = Project.new("9:16")
                tid_ = pq_.main_track().id
                cs_ = [Clip("photo", tid_, k_ * 2.0, 2.0, f_) for k_, f_ in enumerate([nzf_, src_, nzf_])]
                cs_[2].pdenoise = 0.1                            # 自己調過的不動
                pq_.clips += cs_
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pq_, _Hi46()
                try:
                    w.sel = []
                    w.ai_denoise_toggle()
                    if not cs_[0].pdenoise >= 0.25 or cs_[1].pdenoise or abs(cs_[2].pdenoise - 0.1) > 1e-6:
                        bad.append(f"plan {cs_[0].pdenoise} {cs_[1].pdenoise} {cs_[2].pdenoise}")
                    w.ai_denoise_toggle()
                    if cs_[0].pdenoise or abs(cs_[2].pdenoise - 0.1) > 1e-6:
                        bad.append(f"undo {cs_[0].pdenoise}")
                    d_ = cs_[0].to_dict() if hasattr(cs_[0], "to_dict") else None
                    if d_ is not None and "pdenoise" not in d_:
                        bad.append("not saved")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                import shutil as _sh46
                _sh46.rmtree(td_, ignore_errors=True)
            else:
                report.append("v46 note: 沒有示範照片")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v46 bad={bad}")
        if bad:
            report.append("FAIL v46")

    def s_v45():
        """v4.5：夏日風鈴場景（各比例、張數、時間點；照片卡左右置中、在畫面內）、範本＋音效。"""
        bad = []
        try:
            import numpy as _np45
            from . import scenes as _scn, hot as _hot, sfx as _sfx45
            from .tpl2 import build_pro as _bp
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7, 12):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.3, 0.9, 1.6, 3.3, 5.9, 7.99, 8.0):
                        o_ = _scn._FX["夏日風鈴"](_scn.Ctx((phs_ * 12)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["夏日風鈴"][1], 3))
                        if o_.shape[:2] != (H_, W_):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((320, 180), (180, 320), (256, 256)):
                g_ = _scn._frn_geo(W_, H_)
                if not (g_["top"] + g_["ch"] <= H_ * 0.96 and g_["cw"] <= W_ * 0.85):
                    bad.append(f"card outside {W_}x{H_}")
            x_ = _sfx45.SFX["夏日風鈴"][1]()
            if _np45.isnan(x_).any() or not 0.1 < float(_np45.abs(x_).max()) <= 1.0:
                bad.append("sfx")
            t_ = _hot.HOT.get("夏日風鈴")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            pz_ = Project.new("9:16")
            _bp(pz_, "夏日風鈴", phs_ * 3, None, "測試")
            if "音效：夏日風鈴" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "夏日風鈴"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v45 bad={bad}")
        if bad:
            report.append("FAIL v45")

    def s_v44():
        """v4.4：Alt+Shift+H AI 去霧（有霧的拉回、清楚的/很亮的/偏黃沙灘不動、再按拿掉、自己的調整保留）。"""
        bad = []
        try:
            import numpy as _np44
            import tempfile as _tf44
            from PIL import Image as _Im44
            from .model import History as _Hi44
            from .app_edit import EditActions as _EA44
            from . import fx as _fx44
            dph_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            src_ = os.path.join(dph_, "p_family_1.jpg")
            if os.path.exists(src_):
                td_ = _tf44.mkdtemp(prefix="av_haze_")
                im_ = _np44.asarray(_Im44.open(src_).convert("RGB"))
                hz_ = (im_.astype(_np44.float32) * 0.55 + 0.45 * _np44.array([215, 220, 225])).astype(_np44.uint8)
                hzf_ = os.path.join(td_, "hazy.jpg")
                _Im44.fromarray(hz_).save(hzf_, quality=92)
                sand_ = (im_.astype(_np44.float32) * 0.5 + 0.5 * _np44.array([235, 205, 160])).astype(_np44.uint8)
                sandf_ = os.path.join(td_, "sand.jpg")
                _Im44.fromarray(sand_).save(sandf_, quality=92)
                if _EA44.haze_plan(_EA44.haze_info(im_)) is not None:
                    bad.append("clear photo planned")
                pl_ = _EA44.haze_plan(_EA44.haze_info(hz_))
                if not pl_:
                    bad.append("hazy not planned")
                else:
                    c0_ = Clip("photo", "t", 0, 2, hzf_)
                    c0_.brightness, c0_.contrast, c0_.saturation = pl_
                    out_ = _fx44.apply_color(hz_, _fx44.clip_color_params(c0_))
                    lo0_, lo1_ = _np44.percentile(hz_.mean(axis=2), 2), _np44.percentile(out_.mean(axis=2), 2)
                    if not (lo1_ < lo0_ - 40 and out_.mean() > 60):
                        bad.append(f"dehaze weak/dark {lo0_:.0f}->{lo1_:.0f} mean {out_.mean():.0f}")
                    if _EA44.haze_plan(_EA44.haze_info(out_)) is not None:
                        bad.append("still hazy after")
                if _EA44.haze_plan(_EA44.haze_info(sand_)) is not None:
                    bad.append("warm sand planned")
                if _EA44.haze_info(_np44.zeros((5, 5, 3), _np44.uint8)) is not None or _EA44.haze_plan(None) is not None:
                    bad.append("tiny/none")
                pq_ = Project.new("9:16")
                tid_ = pq_.main_track().id
                cs_ = [Clip("photo", tid_, k_ * 2.0, 2.0, f_) for k_, f_ in enumerate([hzf_, src_, sandf_, hzf_])]
                cs_[3].saturation = 0.1                          # 自己調過的保留
                pq_.clips += cs_
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pq_, _Hi44()
                try:
                    w.sel = []
                    w.dehaze_toggle()
                    if not (cs_[0].contrast > 0.1 and cs_[0].brightness < 0 and cs_[0].saturation > 0):
                        bad.append(f"hazy clip {cs_[0].brightness} {cs_[0].contrast} {cs_[0].saturation}")
                    if any(abs(getattr(cs_[i_], k_)) > 1e-6 for i_ in (1, 2) for k_ in ("brightness", "contrast", "saturation")):
                        bad.append("clear/sand changed")
                    if not cs_[3].saturation > 0.1:
                        bad.append("own adjust clip not dehazed")
                    w.dehaze_toggle()
                    if any(abs(getattr(cs_[0], k_)) > 1e-6 for k_ in ("brightness", "contrast", "saturation")) \
                            or abs(cs_[3].saturation - 0.1) > 1e-6 or cs_[3].contrast or cs_[3].brightness:
                        bad.append(f"undo {cs_[0].contrast} {cs_[3].saturation}")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                import shutil as _sh44
                _sh44.rmtree(td_, ignore_errors=True)
            else:
                report.append("v44 note: 沒有示範照片")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v44 bad={bad}")
        if bad:
            report.append("FAIL v44")

    def s_v43():
        """v4.3：Alt+Shift+S AI 清晰（有點糊的加銳利、清楚的不動、雜訊多的不動、自己調過的不動、再按拿掉）。"""
        bad = []
        try:
            import numpy as _np43
            import cv2 as _cv43
            import tempfile as _tf43
            from PIL import Image as _Im43
            from .model import History as _Hi43
            from .app_edit import EditActions as _EA43, blur_ratio as _br43
            dph_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            src_ = os.path.join(dph_, "p_family_1.jpg")
            if os.path.exists(src_):
                td_ = _tf43.mkdtemp(prefix="av_sharp_")
                im_ = _np43.asarray(_Im43.open(src_).convert("RGB"))
                soft_ = os.path.join(td_, "soft.jpg")
                _Im43.fromarray(_cv43.GaussianBlur(im_, (0, 0), 1.6)).save(soft_, quality=92)
                noisy_ = os.path.join(td_, "noisy.jpg")
                rng_ = _np43.random.default_rng(43)
                nz_ = _cv43.GaussianBlur(im_, (0, 0), 1.6).astype(_np43.float32) * 0.5 + rng_.normal(0, 12, im_.shape)
                _Im43.fromarray(_np43.clip(nz_, 0, 255).astype(_np43.uint8)).save(noisy_, quality=95)
                sim_ = _np43.asarray(_Im43.open(soft_).convert("RGB"))
                if _EA43.sharpen_plan(_br43(im_), _EA43.noise_level(im_)) is not None:
                    bad.append("sharp photo planned")
                if not _EA43.sharpen_plan(_br43(sim_), _EA43.noise_level(sim_)):
                    bad.append("soft photo not planned")
                if _EA43.noise_level(_np43.full((50, 80, 3), 128, _np43.uint8)) > 0.5 or _EA43.noise_level(im_[:4, :4]) != 0.0:
                    bad.append("noise flat/tiny")
                pq_ = Project.new("16:9")
                tid_ = pq_.main_track().id
                cs_ = [Clip("photo", tid_, k_ * 2.0, 2.0, f_) for k_, f_ in enumerate([soft_, src_, noisy_, soft_])]
                cs_[3].sharpen = 0.2                             # 自己調過的不動
                pq_.clips += cs_
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pq_, _Hi43()
                try:
                    w.sel = []
                    w.ai_sharpen_toggle()
                    if not 0.18 <= cs_[0].sharpen <= _EA43.SHARP_MAX:
                        bad.append(f"soft clip {cs_[0].sharpen}")
                    if cs_[1].sharpen or cs_[2].sharpen or abs(cs_[3].sharpen - 0.2) > 1e-6:
                        bad.append(f"others changed {cs_[1].sharpen} {cs_[2].sharpen} {cs_[3].sharpen}")
                    w.ai_sharpen_toggle()
                    if cs_[0].sharpen or abs(cs_[3].sharpen - 0.2) > 1e-6:
                        bad.append(f"undo {cs_[0].sharpen} {cs_[3].sharpen}")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                import shutil as _sh43
                _sh43.rmtree(td_, ignore_errors=True)
            else:
                report.append("v43 note: 沒有示範照片")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v43 bad={bad}")
        if bad:
            report.append("FAIL v43")

    def s_v42():
        """v4.2：撲克魔術場景（各比例、張數、時間點；翻面後牌在正中間、左右對稱）、範本＋音效。"""
        bad = []
        try:
            import numpy as _np42
            from . import scenes as _scn, hot as _hot
            from .tpl2 import build_pro as _bp
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7, 12):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.3, 0.9, 1.6, 3.3, 5.9, 7.99, 8.0):
                        o_ = _scn._FX["撲克魔術"](_scn.Ctx((phs_ * 12)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["撲克魔術"][1], 3))
                        if o_.shape[:2] != (H_, W_):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((320, 180), (180, 320)):
                o_ = _scn._FX["撲克魔術"](_scn.Ctx(phs_[:1] * 4, W_, H_, 3.0, 20, 0.5, "一|二|三|四", 3)).astype(_np42.float32)
                g_ = _scn._pkr_geo(W_, H_)
                row_ = o_[int(g_["cy"] - g_["ch"] * 0.46)].mean(axis=1)   # 白色牌邊
                wh_ = _np42.where(row_ > 200)[0]
                if len(wh_) < 2 or abs((wh_.min() + wh_.max()) / 2 - W_ / 2) > W_ * 0.04:
                    bad.append(f"card not centered {W_}x{H_}")
            t_ = _hot.HOT.get("撲克魔術")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            pz_ = Project.new("16:9")
            _bp(pz_, "撲克魔術", phs_ * 3, None, "測試")
            nms_ = [c_.name for c_ in pz_.clips]
            if "音效：方塊翻牌" not in nms_:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "撲克魔術"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v42 bad={bad}")
        if bad:
            report.append("FAIL v42")

    def s_v388():
        """v3.88：限時動態場景（各比例、張數、時間點、手機畫面在畫面內且是 9:16）、範本＋音效。"""
        bad = []
        try:
            import numpy as _np88
            from . import scenes as _scn, hot as _hot, sfx as _sfx88
            from .tpl2 import build_pro as _bp
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 9):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.1, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["限時動態"](_scn.Ctx((phs_ * 9)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["限時動態"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080), (1080, 1350)):
                g_ = _scn._sty_geo(W_, H_)
                if g_["px"] < 0 or g_["py"] < 0 or g_["px"] + g_["PW"] > W_ or g_["py"] + g_["PH"] > H_:
                    bad.append(f"geo out {W_}x{H_}")
                if not g_["full"] and abs(g_["PW"] / g_["PH"] - 9 / 16) > 0.01:
                    bad.append(f"geo ratio {W_}x{H_}")
            t_ = _hot.HOT.get("限時動態")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            x_ = _sfx88.SFX["按讚愛心"][1]()
            if _np88.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            pz_ = Project.new("9:16")
            _bp(pz_, "限時動態", phs_ * 3, None, "測試")
            if "音效：按讚愛心" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "限時動態"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v388 bad={bad}")
        if bad:
            report.append("FAIL v388")

    def s_v387():
        """v3.87：Alt+Shift+M AI 人臉馬賽克（face_track、face_boxes_at 時間換算、Engine 畫出來臉被蓋住、模糊、拿掉）。"""
        bad = []
        try:
            import tempfile as _tf87
            from .model import History as _Hi87
            from .engine import Engine as _Eng87, face_boxes_at as _fb87, apply_face_mosaic as _am87
            from mvmaker.autopick import detect_faces as _df87
            from mvmaker.media import tool, run
            import numpy as _np87
            cv_ = Clip("video", "t", 0.0, 2.0, "x.mp4", src_in=1.0)
            cv_.face_track = [[1.0, [[0.1, 0.1, 0.1, 0.1]]], [1.5, [[0.5, 0.5, 0.1, 0.1]]], [2.9, [[0.8, 0.8, 0.1, 0.1]]]]
            if _fb87(cv_, 0.5) != [[0.5, 0.5, 0.1, 0.1]] or _fb87(cv_, 1.0) != []:
                bad.append(f"boxes_at {_fb87(cv_, 0.5)} {_fb87(cv_, 1.0)}")
            cv_.reverse = True                                  # 倒轉：第 0.1 秒 = 來源 2.9 秒
            if _fb87(cv_, 0.1) != [[0.8, 0.8, 0.1, 0.1]]:
                bad.append(f"boxes_at reverse {_fb87(cv_, 0.1)}")
            img_ = _np87.random.RandomState(3).randint(0, 255, (100, 100, 3)).astype(_np87.uint8)
            o_ = _am87(img_, [[0.4, 0.4, 0.2, 0.2]])
            if o_ is img_ or not (o_[45:55, 45:55].std() < img_[45:55, 45:55].std() * 0.7) or not _np87.array_equal(o_[:20], img_[:20]):
                bad.append("apply mosaic")
            dph_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            ph_ = os.path.join(dph_, "p_selfie_2.jpg")
            fam_ = os.path.join(dph_, "p_family_2.jpg")
            if os.path.exists(ph_) and os.path.exists(fam_):
                td_ = _tf87.mkdtemp(prefix="av87_")
                vid_ = os.path.join(td_, "facevid.mp4")
                run([tool("ffmpeg"), "-y", "-v", "error", "-loop", "1", "-i", fam_, "-t", "3", "-vf",
                     "scale=1280:-2,crop=960:540:'(iw-960)*t/3':0,format=yuv420p", "-r", "25", vid_], capture_output=True)
                pq_ = Project.new("16:9")
                tid_ = pq_.main_track().id
                c1_ = Clip("photo", tid_, 0.0, 2.0, ph_)
                c2_ = Clip("video", tid_, 2.0, 2.0, vid_, src_in=0.5)
                pq_.clips += [c1_, c2_]
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pq_, _Hi87()
                try:
                    w.sel = [c1_.id, c2_.id]
                    w.face_mosaic_toggle()
                    if c1_.face_mosaic != "馬賽克" or not c1_.face_track or not any(e_[1] for e_ in c2_.face_track):
                        bad.append(f"mosaic on {c1_.face_mosaic} {len(c1_.face_track)} {len(c2_.face_track)}")
                    W_, H_ = pq_.size(540)
                    eng_ = _Eng87(pq_, W_, H_)
                    try:
                        for t_ in (1.0, 2.5, 3.6):
                            fr_ = eng_.frame(t_)
                            if _df87(fr_):
                                bad.append(f"face visible {t_}")
                    finally:
                        eng_.close()
                    w.face_mosaic_toggle()
                    if c1_.face_mosaic != "模糊":
                        bad.append("blur mode")
                    eng_ = _Eng87(pq_, W_, H_)
                    try:
                        if _df87(eng_.frame(1.0)):
                            bad.append("face visible blur")
                    finally:
                        eng_.close()
                    w.face_mosaic_toggle()
                    if c1_.face_mosaic != "無" or c1_.face_track:
                        bad.append("mosaic off")
                finally:
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                try:
                    os.remove(vid_)
                    os.rmdir(td_)
                except OSError:
                    pass
            else:
                report.append("v387 note: 沒有示範照片，只測計算")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v387 bad={bad}")
        if bad:
            report.append("FAIL v387")

    def s_v386():
        """v3.86：Alt+Shift+F 臉部對齊（face_align_solve 數學、真的對齊：用 Engine 畫出來再找眼睛、不露黑邊、再按改回）。"""
        bad = []
        try:
            import math as _m86
            from .app_edit import EditActions as _EA86
            from .model import History as _Hi86
            from .engine import Engine as _Eng86
            from mvmaker.autopick import detect_eyes as _de86
            # 數學：眼睛已經在目標、水平、照片剛好蓋滿 → 不用動
            x_, y_, s_, r_, sm_ = _EA86.face_align_solve(((0.45, 0.42), (0.55, 0.42)), 1600, 900, (0, 0, 0, 0), 1600, 900)
            if abs(x_) > 1e-3 or abs(y_) > 1e-3 or abs(s_ - 1) > 0.01 or abs(r_) > 1e-3:
                bad.append(f"solve identity {x_} {y_} {s_} {r_}")
            x_, y_, s_, r_, sm_ = _EA86.face_align_solve(((0.2, 0.3), (0.3, 0.35)), 1600, 900, (0, 0, 0, 0), 1600, 900)
            if not (-17 < r_ < -14 and s_ >= sm_ >= 1.0):
                bad.append(f"solve tilt {r_} {s_} {sm_}")
            dph_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            names_ = ["p_selfie_1", "p_graduation_2", "p_woman_smile", "p_bride_1", "p_selfie_4"]
            fs_ = [os.path.join(dph_, n_ + ".jpg") for n_ in names_]
            if all(os.path.exists(f_) for f_ in fs_) and _EA86 is not None:
                for ratio_ in ("16:9", "9:16"):
                    pq_ = Project.new(ratio_)
                    tid_ = pq_.main_track().id
                    pq_.clips += [Clip("photo", tid_, k_ * 2.0, 2.0, f_) for k_, f_ in enumerate(fs_)]
                    saved_, hist_ = w.p, w.hist
                    w.p, w.hist = pq_, _Hi86()
                    try:
                        w.sel = []
                        w.face_align_toggle()
                        moved_ = [c_ for c_ in pq_.clips if getattr(c_, "_align", None)]
                        if len(moved_) < 3:
                            bad.append(f"align {ratio_} only {len(moved_)}")
                        W_, H_ = pq_.size(540)
                        eng_ = _Eng86(pq_, W_, H_)
                        try:
                            for c_ in moved_:
                                fr_ = eng_.frame(c_.start + 1.0)
                                if min(fr_[0].max(), fr_[-1].max(), fr_[:, 0].max(), fr_[:, -1].max()) < 8:
                                    bad.append(f"black edge {ratio_} {os.path.basename(c_.path)}")
                                e_ = _de86(fr_)
                                if e_ is None:
                                    continue
                                mx_, my_ = (e_[0][0] + e_[1][0]) / 2 / W_, (e_[0][1] + e_[1][1]) / 2 / H_
                                if abs(mx_ - 0.5) > 0.04 or abs(my_ - 0.42) > 0.04:
                                    bad.append(f"eyes {ratio_} {os.path.basename(c_.path)} ({mx_:.2f},{my_:.2f})")
                        finally:
                            eng_.close()
                        w.face_align_toggle()
                        if any(getattr(c_, "_align", None) or abs(c_.scale - 1) > 1e-6 or abs(c_.rotation) > 1e-6 for c_ in pq_.clips):
                            bad.append(f"align undo {ratio_}")
                    finally:
                        w.p, w.hist = saved_, hist_
                        w.sel = []
            else:
                report.append("v386 note: 沒有示範照片或 YuNet，只測數學")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v386 bad={bad}")
        if bad:
            report.append("FAIL v386")

    def s_v385():
        """v3.85：單車兜風場景（各比例、張數、時間點、看板/車/字位置）、範本＋音效；聲音接點去爆音（declick_edges、實際混音剪點不跳）。"""
        bad = []
        try:
            import numpy as _np85
            import wave as _wv85
            from . import scenes as _scn, hot as _hot, sfx as _sfx85, audio as _au85
            from .tpl2 import build_pro as _bp
            from mvmaker.media import tool, run
            import tempfile as _tf85
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["單車兜風"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["單車兜風"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080), (1080, 1350)):
                g_ = _scn._byc_geo(W_, H_)
                l_, r_ = g_["cx"] - g_["cw"] / 2, g_["cx"] + g_["cw"] / 2
                t0_, b0_ = g_["cy"] - g_["ch"] / 2, g_["cy"] + g_["ch"] / 2
                if l_ < 0 or r_ > W_ or t0_ < H_ * 0.03 or b0_ > g_["fb"]:
                    bad.append(f"geo card {W_}x{H_}")
                top_ = g_["wy"] - g_["R"] * 3.1                 # 安全帽頂
                if top_ < b0_ - g_["R"] * 0.2 and abs(g_["bx"] - g_["cx"]) < g_["cw"] / 2:
                    bad.append(f"geo bike under card {W_}x{H_}")
                if g_["bx"] - g_["R"] * 2.3 < 0 or g_["bx"] + g_["R"] * 2.3 > W_:
                    bad.append(f"geo bike {W_}x{H_}")
                if g_["ty"] + g_["fs"] * 0.6 > H_ or g_["ty"] - g_["fs"] * 0.6 < g_["wy"] + g_["R"]:
                    bad.append(f"geo text {W_}x{H_}")
            t_ = _hot.HOT.get("單車兜風")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            x_ = _sfx85.SFX["單車鈴鐺"][1]()
            if _np85.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            pz_ = Project.new("9:16")
            _bp(pz_, "單車兜風", phs_ * 3, None, "測試")
            if "音效：單車鈴鐺" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "單車兜風"]:
                bad.append("no scene clip")
            # 去爆音：剪在中間的頭尾加、同一段連續切開的接點不加；實際混音剪點不會跳
            pa_ = Project.new("16:9")
            ta_ = pa_.add_track("audio")
            td_ = _tf85.mkdtemp(prefix="av85_")
            sw_ = os.path.join(td_, "_sine85.wav")
            run([tool("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=440:d=6", "-ac", "2", sw_], capture_output=True)
            pa_.clips += [Clip("audio", ta_.id, 0.0, 1.0013, sw_, src_in=0.1), Clip("audio", ta_.id, 1.0013, 1.0, sw_, src_in=3.3005),
                          Clip("audio", ta_.id, 2.0013, 1.0, sw_, src_in=4.0), Clip("audio", ta_.id, 3.0013, 1.0, sw_, src_in=5.0)]
            dk_ = _au85.declick_edges(pa_.clips)
            want_ = [(True, True), (True, True), (True, False), (False, True)]
            if [dk_.get(c_.id) for c_ in pa_.clips] != want_:
                bad.append(f"declick edges {[dk_.get(c_.id) for c_ in pa_.clips]}")
            ow_ = os.path.join(td_, "_dk85.wav")
            _au85.render_audio(pa_, ow_)
            with _wv85.open(ow_) as f_:
                sr_ = f_.getframerate()
                a_ = _np85.frombuffer(f_.readframes(f_.getnframes()), _np85.int16).reshape(-1, 2)[:, 0] / 32768
            df_ = _np85.abs(_np85.diff(a_))
            normal_ = df_[int(0.5 * sr_):int(0.6 * sr_)].max()
            if df_[int(0.99 * sr_):int(1.03 * sr_)].max() > normal_ * 2.5:
                bad.append(f"declick jump {df_[int(0.99 * sr_):int(1.03 * sr_)].max():.3f} vs {normal_:.3f}")
            for f_ in (sw_, ow_):
                try:
                    os.remove(f_)
                except OSError:
                    pass
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v385 bad={bad}")
        if bad:
            report.append("FAIL v385")

    def s_v384():
        """v3.84：紙船漂流場景（各比例、張數、時間點、照片在水面上方、字在畫面內）、範本＋音效。"""
        bad = []
        try:
            import numpy as _np84
            from . import scenes as _scn, hot as _hot, sfx as _sfx84
            from .tpl2 import build_pro as _bp
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["紙船漂流"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["紙船漂流"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080), (1080, 1350)):
                g_ = _scn._pbt_geo(W_, H_)
                l_, r_ = g_["cx"] - g_["cw"] / 2, g_["cx"] + g_["cw"] / 2
                t0_, b0_ = g_["cy"] - g_["ch"] / 2, g_["cy"] + g_["ch"] / 2
                if l_ < 0 or r_ > W_ or t0_ < H_ * 0.03 or b0_ > g_["by"] - g_["bw"] * 0.28 * 1.75:
                    bad.append(f"geo card {W_}x{H_}")
                if g_["ty"] + g_["fs"] * 0.6 > H_ or g_["ty"] - g_["fs"] * 0.6 < g_["by"]:
                    bad.append(f"geo text {W_}x{H_}")
            t_ = _hot.HOT.get("紙船漂流")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            x_ = _sfx84.SFX["紙船漂流"][1]()
            if _np84.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            pz_ = Project.new("9:16")
            _bp(pz_, "紙船漂流", phs_ * 3, None, "測試")
            if "音效：紙船漂流" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "紙船漂流"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v384 bad={bad}")
        if bad:
            report.append("FAIL v384")

    def s_v383():
        """v3.83：燈塔夜航場景（各比例、張數、時間點、照片/字/燈塔不重疊）、範本＋音效。"""
        bad = []
        try:
            import numpy as _np83
            from . import scenes as _scn, hot as _hot, sfx as _sfx83
            from .tpl2 import build_pro as _bp
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["燈塔夜航"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["燈塔夜航"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080), (1080, 1350)):
                g_ = _scn._lth_geo(W_, H_)
                l_, r_ = g_["cx"] - g_["cw"] / 2, g_["cx"] + g_["cw"] / 2
                t0_, b0_ = g_["cy"] - g_["ch"] / 2, g_["cy"] + g_["ch"] / 2
                if l_ < 0 or r_ > W_ or t0_ < H_ * 0.04 or b0_ > g_["hy"]:
                    bad.append(f"geo card {W_}x{H_}")
                tl_, tr_ = g_["tx"] - g_["tw"] / 2, g_["tx"] + g_["tw"] / 2
                tt_, tb_ = g_["ty"] - g_["fs"] * 0.6, g_["ty"] + g_["fs"] * 0.6
                if tl_ < 0 or tr_ > W_ or tb_ > H_ or tt_ < b0_:
                    bad.append(f"geo text {W_}x{H_}")
                rl_, rt_, rr_, rb_ = _scn._lth_room(g_)
                if not (rr_ < l_ or rt_ > b0_) or rr_ > tl_ and rb_ > tt_ and rt_ < tb_:
                    bad.append(f"geo lighthouse {W_}x{H_}")
            from . import fx as _fx83
            if "燈塔光掃" not in _fx83.TRANSITIONS:
                bad.append("trans list")
            for (W_, H_) in ((64, 36), (36, 64), (10, 8)):
                A_ = (_np83.full((H_, W_, 3), 40, _np83.uint8), _np83.full((H_, W_), 255, _np83.uint8))
                B_ = (_np83.full((H_, W_, 3), 200, _np83.uint8), _np83.full((H_, W_), 255, _np83.uint8))
                r0_ = _fx83.transition("燈塔光掃", A_, B_, 0.0, W_, H_)[0]
                r1_ = _fx83.transition("燈塔光掃", A_, B_, 1.0, W_, H_)[0]
                rm_ = _fx83.transition("燈塔光掃", A_, B_, 0.5, W_, H_)[0]
                if r0_.shape[:2] != (H_, W_) or abs(float(r0_.mean()) - 40) > 3 or abs(float(r1_.mean()) - 200) > 3 or not (45 < rm_.mean() < 230):
                    bad.append(f"trans {W_}x{H_}")
            t_ = _hot.HOT.get("燈塔夜航")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            x_ = _sfx83.SFX["燈塔霧笛"][1]()
            if _np83.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            pz_ = Project.new("16:9")
            _bp(pz_, "燈塔夜航", phs_ * 3, None, "測試")
            if "音效：燈塔霧笛" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "燈塔夜航"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v383 bad={bad}")
        if bad:
            report.append("FAIL v383")

    def s_v382():
        """v3.82：冰封回憶場景（各比例、張數、時間點、照片在畫面內、字不碰照片）、範本＋音效。"""
        bad = []
        try:
            import numpy as _np82
            from . import scenes as _scn, hot as _hot, sfx as _sfx82
            from .tpl2 import build_pro as _bp
            phs_ = [m for m in w.p.media if m.lower().endswith(".jpg")] or [w.p.media[0]]
            for nm_ in (1, 3, 7):
                for (W_, H_) in ((320, 180), (180, 320), (420, 180), (200, 200), (160, 200), (240, 180), (40, 24), (10, 18)):
                    for lt_ in (0.0, 0.2, 0.5, 0.9, 1.3, 2.1, 3.1, 3.7, 4.4, 7.9):
                        o_ = _scn._FX["冰封回憶"](_scn.Ctx((phs_ * 7)[:nm_], W_, H_, lt_, 8, 0.5, _scn.SCENES["冰封回憶"][1], 3))
                        if o_.shape[:2] != (H_, W_) or (W_ > 100 and o_.std() < 6):
                            bad.append(f"scene {nm_} {W_}x{H_} {lt_}")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (1080, 1440), (1440, 1080), (2560, 1080)):
                g_ = _scn._frz_geo(W_, H_)
                l_, r_ = g_["cx"] - g_["cw"] / 2, g_["cx"] + g_["cw"] / 2
                t0_, b0_ = g_["cy"] - g_["ch"] / 2, g_["cy"] + g_["ch"] / 2
                if l_ < 0 or r_ > W_ or t0_ < H_ * 0.06 or b0_ > H_ * 0.9:
                    bad.append(f"geo card {W_}x{H_}")
                tl_, tr_ = g_["tx"] - g_["tw"] / 2, g_["tx"] + g_["tw"] / 2
                tt_, tb_ = g_["ty"] - g_["fs"] * 0.6, g_["ty"] + g_["fs"] * 0.6
                if tl_ < 0 or tr_ > W_ or tb_ > H_ or tt_ < 0:
                    bad.append(f"geo text {W_}x{H_}")
                if (g_["land"] and tl_ < r_) or (not g_["land"] and tt_ < b0_):
                    bad.append(f"geo text-card {W_}x{H_}")
            t_ = _hot.HOT.get("冰封回憶")
            if not t_ or t_["cat"] not in _hot.HOT_CATS:
                bad.append("hot")
            x_ = _sfx82.SFX["冰塊碎裂"][1]()
            if _np82.isnan(x_).any() or abs(x_).max() < 0.1 or x_.ndim != 2:
                bad.append("sfx")
            pz_ = Project.new("16:9")
            _bp(pz_, "冰封回憶", phs_ * 3, None, "測試")
            if "音效：冰塊碎裂" not in [c_.name for c_ in pz_.clips]:
                bad.append("sfx in tpl")
            if not [c_ for c_ in pz_.clips if getattr(c_, "scene", "") == "冰封回憶"]:
                bad.append("no scene clip")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v382 bad={bad}")
        if bad:
            report.append("FAIL v382")

    def s_v381():
        """v3.81：字卡「冬至快樂」（橫直式畫得出來、不是空的、字在畫面內）、冬至節日偵測（當天比聖誕優先）。"""
        bad = []
        try:
            import numpy as _np81
            import datetime as _dt81
            from . import cards as _cd81, autodirector as _ad81
            from .tpl2 import PRO as _PRO81
            if "冬至快樂" not in _cd81.CARDS:
                bad.append("card missing")
            for (W_, H_) in ((1920, 1080), (1080, 1920), (1080, 1080), (64, 36)):
                for t_ in (0.0, 0.6, 1.5, 3.0, 4.9):
                    o_ = _cd81.render("冬至快樂", t_, 5.0, W_, H_)
                    if o_.shape != (H_, W_, 4):
                        bad.append(f"card shape {W_}x{H_}")
                    elif W_ > 100 and t_ >= 1.5:
                        al_ = o_[..., 3]
                        ys_, xs_ = _np81.nonzero(al_ > 40)
                        if len(xs_) < 500:
                            bad.append(f"card empty {W_}x{H_} {t_}")
                        elif xs_.min() < 2 or xs_.max() > W_ - 3 or ys_.max() > H_ - 3:
                            bad.append(f"card edge {W_}x{H_} {t_}")
                        elif abs((xs_.min() + xs_.max()) / 2 - W_ / 2) > W_ * 0.03:
                            bad.append(f"card center {W_}x{H_} {t_}")
            for d_, h_ in (((2026, 12, 22), "冬至"), ((2025, 12, 21), "冬至"), ((2026, 12, 21), "聖誕"), ((2026, 12, 25), "聖誕"),
                           ((2027, 12, 22), "冬至"), ((2026, 12, 18), "")):
                if _ad81.holiday_of(_dt81.datetime(*d_, 15, 0)) != h_:
                    bad.append(f"holiday {d_}")
            if not all(n_ in _PRO81 for n_ in _ad81.HOLIDAY_TPL.get("冬至", ["x"])):
                bad.append("HOLIDAY_TPL 冬至")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v381 bad={bad}")
        if bad:
            report.append("FAIL v381")

    def s_v57():
        """v5.7：歌詞逐字對時間 2.0（同音字、多聽的字、漏聽的字）、歌詞 MV 一鍵完成、顯示卡自動分工。"""
        bad, res = [], []
        try:
            import glob as _g57, os as _os57
            from . import lyricsync as _ls57, lyricmv as _lm57, gpu as _gp57, wizard as _wz57
            from .engine import Engine as _E57
            # 1) 對齊：「住」聽成「注」（同音）、多聽一個「啊」、漏聽「心」
            L = ["應無所住而生其心", "如夢幻泡影"]
            heard, t = [], 10.0
            for ch in "應無所注而生其啊" + "如夢幻泡影":
                heard.append((t, t + 0.3, ch))
                t += 0.32
            r, ok, n = _ls57.char_times(L, heard)
            res.append(f"align {ok}/{n}")
            if not r[0] or len(r[0]["chars"]) != len(L[0]) or ok < n - 2:
                bad.append("align")
            elif not (r[0]["chars"][3][0] > r[0]["chars"][2][0] and r[1]["t0"] > r[0]["t0"]):
                bad.append("order")
            w57 = _ls57.words_of(L[0], r[0])
            if len(w57) != 8:
                bad.append(f"words {len(w57)}")
            # 2) 歌詞 MV：示範照片 + 假的逐字時間
            ph = sorted(_g57.glob(_os57.path.join(_os57.path.dirname(__file__), "..", "data", "demo_photos", "*.jpg")))[:8]
            song = next((m for m in w.p.media if m.lower().endswith((".mp3", ".wav", ".m4a"))), None)
            if ph and song:
                lines = ["第一句歌詞在這裡", "第二句", "副歌重複的句子", "第四句歌詞", "副歌重複的句子"]
                sync = []
                for i, l in enumerate(lines):
                    a = 3.0 + i * 3.0
                    sync.append({"t0": a, "t1": a + 2.4, "chars": [[a + k * 0.3, a + k * 0.3 + 0.28] for k in range(len(l))]})
                for ratio in ("16:9", "9:16"):
                    p57 = _lm57.build(ph, song, lines, sync, 20.0, ratio, "測試歌", info={})
                    phs = [c for c in p57.clips if c.kind == "photo"]
                    txt = [c for c in p57.clips if c.kind == "text" and c.words]
                    big = [c for c in txt if c.text_style == "金字宋體"]
                    res.append(f"mv{ratio} photos={len(phs)} subs={len(txt)} big={len(big)}")
                    if not phs or any(not c.photo3d for c in phs) or len(txt) != 5 or len(big) != 2:
                        bad.append("mv " + ratio)
                    if any(c.trans not in _lm57.SOFT_TRANS for c in phs[1:]):
                        bad.append("trans")
                    e57 = _E57(p57, 320, 180 if ratio == "16:9" else 568, 30, preview=True)
                    try:
                        f57 = e57.frame(7.0)
                        if f57 is None or f57.mean() < 3:
                            bad.append("frame")
                    finally:
                        e57.close()
                if _lm57.read_lines.__doc__ is None:
                    bad.append("doc")
            if "歌詞 MV" not in _wz57.KINDS or "歌詞 MV" not in _wz57.KIND_DEFAULTS:
                bad.append("wizard kind")
            # 3) 顯示卡分工
            if not _gp57.is_discrete({"name": "Intel(R) Arc(TM) A770", "vendor": "Intel", "vram_mb": 16000}):
                bad.append("arc")
            if _gp57.is_discrete({"name": "AMD Radeon(TM) Graphics", "vendor": "AMD", "vram_mb": 512}):
                bad.append("igpu")
            if sorted(_gp57.encoder_order()) != ["amf", "nvenc", "qsv"]:
                bad.append("enc order")
            if _gp57.whisper_size("auto") not in ("base", "small", "medium") or _gp57.whisper_size("medium") != "medium":
                bad.append("whisper size")
            from .glcomp import tex_budget_mb as _tb57
            if not 192 <= _tb57() <= 3072:
                bad.append("tex budget")
            from .accel import summary_lines as _sl57
            if not any("語音辨識" in x for x in _sl57()):
                bad.append("summary")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-600:])
        report.append("v57 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v57")

    def s_v59():
        """v5.9：AI 智慧濾鏡（類別資料、對應的濾鏡都存在、不確定不動、套用/再按拿掉、自己套過的不動；有模型時真的分類）。"""
        bad = []
        try:
            from . import smartfilter as _sf59
            from .model import History as _Hi59
            from . import fx as _fx59
            import numpy as _np59
            if not _sf59.ready():
                bad.append("no clip_cats.npz")
            else:
                z_ = _np59.load(_sf59.cats_file())
                nm_ = [str(x) for x in z_["names"]]
                if nm_ != [k for k, *_ in _sf59.CATS] or z_["vecs"].shape != (len(nm_), 512):
                    bad.append(f"cats mismatch {len(nm_)} {z_['vecs'].shape}")
            for k_, _p, f_, a_ in _sf59.CATS:
                if f_ and f_ not in _fx59.FILTERS:
                    bad.append(f"filter missing {f_}")
            if "clip" not in __import__("studio.ai_local", fromlist=["x"]).MODELS:
                bad.append("model not registered")
            old_cl_ = _sf59.classify
            try:
                _sf59.classify = lambda p, t=None, progress=None: ("美食", 0.8, 0.1)
                if _sf59.pick("x")[0] != "美食":
                    bad.append("pick food")
                _sf59.classify = lambda p, t=None, progress=None: ("美食", 0.35, 0.33)
                if _sf59.pick("x")[0] is not None:
                    bad.append("unsure picked")
                _sf59.classify = lambda p, t=None, progress=None: ("黑白", 0.9, 0.05)
                if _sf59.pick("x")[0] is not None:
                    bad.append("bw picked")
            finally:
                _sf59.classify = old_cl_
            dph_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            ph_ = [os.path.join(dph_, n_) for n_ in ("w_food_4.jpg", "w_snow_2.jpg", "w_beach_3.jpg")]
            if all(os.path.exists(x_) for x_ in ph_):
                pq_ = Project.new("16:9")
                tid_ = pq_.main_track().id
                cs_ = [Clip("photo", tid_, k_ * 2.0, 2.0, f_) for k_, f_ in enumerate(ph_)]
                cs_[2].filter = "復古"                            # 自己套過的不動
                pq_.clips += cs_
                fake_ = {ph_[0]: ("美食", 0.55, "美食"), ph_[1]: ("雪景", 0.55, "雪景"), ph_[2]: ("海洋", 0.5, "海邊")}
                old_pk_, old_run_, old_em_ = _sf59.pick, w.jobs.run, w.ensure_model
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pq_, _Hi59()
                try:
                    _sf59.pick = lambda p, t=None, progress=None: fake_[p]
                    w.jobs.run = lambda title, job, *a, on_done=None, **k: on_done(job(lambda *_: None, lambda: False, lambda *_: None))
                    w.ensure_model = lambda name, then, label: then()
                    w.sel = []
                    w.smart_filter_toggle()
                    if [c_.filter for c_ in cs_] != ["美食", "雪景", "復古"] or cs_[0].filter_amount != 0.55:
                        bad.append(f"apply {[c_.filter for c_ in cs_]}")
                    w.smart_filter_toggle()
                    if [c_.filter for c_ in cs_] != ["無", "無", "復古"]:
                        bad.append(f"remove {[c_.filter for c_ in cs_]}")
                finally:
                    _sf59.pick, w.jobs.run, w.ensure_model = old_pk_, old_run_, old_em_
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                from .ai_local import has_model as _hm59
                if _hm59("clip"):                                 # 本機有模型才真的分類（CI 不下載）
                    real_ = [_sf59.classify(p_)[0] for p_ in ph_]
                    if real_ != ["美食", "雪景", "海邊"]:
                        bad.append(f"real classify {real_}")
                else:
                    report.append("v59 note: 沒有 CLIP 模型，跳過真的分類")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v59 bad={bad}")
        if bad:
            report.append("FAIL v59")

    def s_v59b():
        """v5.9：Claude 交換包新工作（依影片寫歌詞、寫故事旁白、改這一段）：範圍、範圍外不動、歌存到音樂頁、交換包內容。"""
        bad = []
        try:
            import json as _js59
            import tempfile as _tf59
            import zipfile as _zf59
            from . import ai_claude as _ac59
            from . import songwriter as _sw59
            from .model import History as _Hi59b
            for k_ in ("依影片寫歌詞（Suno）", "寫故事旁白", "改這一段"):
                if k_ not in _ac59.TASKS:
                    bad.append("task " + k_)
            pq_ = Project.new("16:9")
            tid_ = pq_.main_track().id
            dph_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            ph_ = sorted(x_ for x_ in os.listdir(dph_) if x_.endswith(".jpg"))[:4] if os.path.isdir(dph_) else []
            cs_ = [Clip("photo", tid_, k_ * 3.0, 3.0, os.path.join(dph_, f_)) for k_, f_ in enumerate(ph_)]
            pq_.clips += cs_
            if len(cs_) == 4:
                fo_ = _ac59.focus_of(pq_, [], 4.0)
                if not fo_ or fo_["clips"] != [cs_[1].id] or fo_["start"] != 3.0:
                    bad.append(f"focus playhead {fo_}")
                fo2_ = _ac59.focus_of(pq_, [cs_[2].id, cs_[3].id])
                if fo2_["clips"] != [cs_[2].id, cs_[3].id] or fo2_["end"] != 12.0:
                    bad.append(f"focus sel {fo2_}")
                if _ac59.focus_of(pq_, [], 99.0) is not None:
                    bad.append("focus empty")
                td_ = _tf59.mkdtemp(prefix="av_cl59_")
                zp_ = _ac59.make_exchange_pack(pq_, "改這一段", "換快一點", os.path.join(td_, "p.zip"), fo2_)
                with _zf59.ZipFile(zp_) as z_:
                    js_ = _js59.loads(z_.read("專案.json").decode("utf-8"))
                    rd_ = z_.read("請先讀我.txt").decode("utf-8")
                if js_.get("focus") != fo2_ or "只改這些片段" not in rd_:
                    bad.append("pack focus")
                cp_ = pq_.copy()
                rep_ = {"ops": [{"op": "set", "clip": cs_[0].id, "props": {"speed": 2}},
                                {"op": "set", "clip": cs_[2].id, "props": {"filter": "復古"}},
                                {"op": "delete", "clip": cs_[1].id}], "message": "好了"}
                ms_ = _ac59.apply_ops(cp_, _js59.loads(_js59.dumps(rep_)), fo2_)
                if cp_.clip(cs_[0].id).speed != 1 or cp_.clip(cs_[1].id) is None or cp_.clip(cs_[2].id).filter != "復古" \
                        or not any("範圍外" in m_ for m_ in ms_):
                    bad.append(f"apply focus {ms_}")
                sg_ = _ac59.song_of({"ops": [], "song": {"title": "桂林遊", "style": "folk", "lyrics": "[Verse 1]\n山水好\n"}})
                if not sg_ or sg_["title"] != "桂林遊":
                    bad.append("song_of json")
                sg2_ = _ac59.song_of({"message": "歌名：小河\n風格：ballad\n歌詞：\n[Verse 1]\n小河彎彎\n流過家門"})
                if not sg2_ or sg2_["title"] != "小河":
                    bad.append(f"song_of msg {sg2_}")
                if _ac59.song_of({"message": "剪好了"}) is not None:
                    bad.append("song_of none")
                # 匯入回覆：寫歌（不改時間軸）→ 存到音樂頁；改這一段 → 範圍外不動
                from PySide6.QtWidgets import QFileDialog as _QFD59, QMessageBox as _QMB59
                rp_ = os.path.join(td_, "AI回覆.json")
                old_open_, old_info_, old_save_ = _QFD59.getOpenFileName, _QMB59.information, _sw59.save_song
                saved_songs_ = []
                saved_, hist_ = w.p, w.hist
                w.p, w.hist = pq_, _Hi59b()
                try:
                    _QFD59.getOpenFileName = staticmethod(lambda *a_, **k_: (rp_, ""))
                    _QMB59.information = staticmethod(lambda *a_, **k_: None)
                    _sw59.save_song = lambda s_: saved_songs_.append(s_)
                    with open(rp_, "w", encoding="utf-8") as f_:
                        _js59.dump({"ops": [], "song": {"title": "桂林遊", "style": "folk", "lyrics": "[Verse 1]\n山水好"}}, f_, ensure_ascii=False)
                    w.claude_import()
                    if not saved_songs_ or saved_songs_[0]["title"] != "桂林遊":
                        bad.append("import song")
                    sp_ = getattr(w.library, "song_panel", None)
                    if sp_ is not None and "桂林遊" not in sp_.out.toPlainText():
                        bad.append("song panel")
                    w.sel = [cs_[2].id] if hasattr(w, "sel") else []
                    w.playhead = 7.0
                    w.sel = []
                    w.claude_focus("改這一段")                      # 沒選：播放位置 7 秒 → 第 3 張
                    if w._focus_now() is None or w._focus_now()["clips"] != [cs_[2].id]:
                        bad.append(f"app focus {w._focus_now()}")
                    with open(rp_, "w", encoding="utf-8") as f_:
                        _js59.dump(rep_, f_, ensure_ascii=False)
                    w.claude_import()
                    if pq_.clip(cs_[0].id).speed != 1 or pq_.clip(cs_[2].id).filter != "復古" or pq_.clip(cs_[1].id) is None:
                        bad.append("import focus")
                    w.claude_focus("寫故事旁白")
                    if w._focus_now() is not None:
                        bad.append("focus not cleared")
                finally:
                    _QFD59.getOpenFileName, _QMB59.information, _sw59.save_song = old_open_, old_info_, old_save_
                    w.p, w.hist = saved_, hist_
                    w.sel = []
                import shutil as _sh59
                _sh59.rmtree(td_, ignore_errors=True)
        except Exception:
            bad.append("exception " + traceback.format_exc()[-500:])
        report.append(f"v59b bad={bad}")
        if bad:
            report.append("FAIL v59b")

    def s_v59c():
        """v5.9：說明視窗（不超過螢幕、可捲動、搜尋、按鍵拆欄）、剪開後動作接續、分離的聲音跟著影片、空的復原點、改速度不疊在一起。"""
        bad = []
        try:
            import numpy as _np5c
            from . import model as _m5c
            from .engine import Engine as _En5c
            w.show_help()
            h_ = w._help_win
            if h_.height() > 1100 or len(h_.pages) < 40:
                bad.append(f"help size {h_.height()} pages {len(h_.pages)}")
            txt_ = "".join(h_._plain(i_) for i_, p_ in enumerate(h_.pages) if p_[1] == "說明書")
            if len(txt_) < 2500 or "![" in txt_ or "**" in txt_ or "匯出" not in txt_:
                bad.append(f"manual text {len(txt_)}")
            import re as _re5c
            md_ = "".join(p_[3] for p_ in h_.pages if p_[2] == "md")
            from .helpview import manual_dir as _mdir5c
            for im_ in _re5c.findall(r"!\\[.*?\\]\\((.+?)\\)", md_):
                if not os.path.exists(os.path.join(_mdir5c(), im_)):
                    bad.append("manual image " + im_)
            w.show_keys()
            if "****" in h_._html(h_.cur):
                bad.append("keys split")
            h_.search.setText("慢動作")
            vis_ = [t_.child(k_).text(0) for t_ in h_.groups.values() for k_ in range(t_.childCount()) if not t_.child(k_).isHidden()]
            if "自己剪" not in vis_ or not h_.view.textCursor().hasSelection():
                bad.append(f"search {vis_[:4]}")
            h_.search.clear()
            w.open_help("顯示卡")
            if "影片編碼" not in h_.view.toPlainText():
                bad.append("gpu page")
            shot_ = os.path.join(out, f"{tag}_help.png")
            h_.grab().save(shot_)
            h_.hide()

            # 剪開後畫面跟沒剪一樣
            dp_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos", "w_beach_3.jpg")
            if os.path.exists(dp_):
                def fr_(p_, ts_):
                    e_ = _En5c(p_, 160, 90)
                    try:
                        return [e_.frame(t_).copy().astype(int) for t_ in ts_]
                    finally:
                        e_.close()
                kf_ = [{"t": 0.5, "x": 0, "y": 0, "scale": 1.0, "rotation": 0, "opacity": 1},
                       {"t": 3.5, "x": 0.2, "y": 0.1, "scale": 1.5, "rotation": 20, "opacity": 0.6}]
                mk_ = {"運鏡": dict(motion="慢慢放大"), "影格": dict(keyframes=kf_), "進出場": dict(anim_in="淡入", anim_out="淡出"),
                       "卡拉OK": None, "字": None}
                for n_, kw_ in mk_.items():
                    p_ = Project.new("16:9")
                    if kw_ is None:
                        c_ = Clip("text", p_.subtitle_track().id, 0, 4, text="回到此刻", font_size=120,
                                  text_in="卡拉OK填色" if n_ == "卡拉OK" else "淡入",
                                  words=[[0.3, 1], [1.2, 2], [2.4, 3], [3.2, 4]] if n_ == "卡拉OK" else [])
                    else:
                        c_ = Clip("photo", p_.main_track().id, 0, 4, dp_, **kw_)
                    p_.clips = [c_]
                    ts_ = [0.2, 1.4, 1.95, 2.05, 2.8, 3.9]
                    a_ = fr_(p_, ts_)
                    r_ = _m5c.split_clip(p_, c_, 2.0)
                    b_ = fr_(p_, ts_)
                    p_ = Project.from_json(p_.to_json())                  # 存檔再開也一樣
                    c2_ = fr_(p_, ts_)
                    d_ = max(float(_np5c.abs(x_ - y_).mean()) for x_, y_ in zip(a_ + a_, b_ + c2_))
                    if d_ > 3.0:
                        bad.append(f"split {n_} {d_:.1f}")
                    if n_ == "運鏡":                                       # 只剩前半：自己獨立，出場、運鏡照自己的長度
                        p_.clips = [x_ for x_ in p_.clips if x_.id != r_.id]
                        if _m5c.joint_of(p_, p_.clips[0]) != (False, False):
                            bad.append("joint after delete")

            # 分離的聲音跟著影片；改速度、長短不會疊在一起、不會對不上
            from .model import History as _Hi5c
            vp_ = os.path.join(demo, "clip1.mp4") if demo else ""
            if vp_ and os.path.exists(vp_):
                saved_, hist_, sel_ = w.p, w.hist, list(w.sel)
                p_ = Project.new("16:9")
                w.p, w.hist = p_, _Hi5c()
                try:
                    vt_ = p_.main_track().id
                    p_.clips = [Clip("video", vt_, k_ * 3.0, 3.0, vp_, src_in=1.0 + k_, src_len=15) for k_ in range(3)]
                    ids_ = [c_.id for c_ in p_.clips]
                    w.sel = list(ids_)
                    w.detach_audio()
                    au_ = {c_.linked: c_ for c_ in p_.clips if c_.kind == "audio"}

                    def ok_(msg_):
                        q_ = w.p
                        cs_ = q_.track_clips(vt_)
                        for x_, y_ in zip(cs_, cs_[1:]):
                            if y_.start < x_.end - 0.02:
                                bad.append(msg_ + " overlap")
                        for a__ in (c_ for c_ in q_.clips if c_.kind == "audio"):
                            v__ = q_.clip(a__.linked) if a__.linked else None
                            if v__ and abs((a__.start - a__.src_in / a__.speed) - (v__.start - v__.src_in / v__.speed)) > 0.05:
                                bad.append(msg_ + " sync")
                    if len(au_) == 3:
                        w.sel = [c_.id for c_ in p_.clips]
                        w.dur_step(1)
                        ok_("dur_step")
                        w.sel = [ids_[0]]
                        w.set_speed(0.5)
                        ok_("speed")
                        w.sel = []
                        w.set_playhead(w.p.clip(ids_[1]).start + 1.0)
                        w.sel = [ids_[1]]
                        w.ripple_trim("start")
                        ok_("Q")
                        n_a = sum(c_.kind == "audio" for c_ in w.p.clips)
                        w.sel = [w.p.track_clips(vt_)[0].id]
                        w.delete_selected(True)
                        ok_("ripple delete")
                        if sum(c_.kind == "audio" for c_ in w.p.clips) != n_a - 1:
                            bad.append("ripple delete audio")
                        w.sel = [c_.id for c_ in w.p.clips]
                        w.copy()
                        w.set_playhead(w.p.duration() + 1)
                        w.paste()
                        if not all(w.p.clip(w.p.clip(i_).linked) for i_ in w.sel):
                            bad.append("paste link")
                        n_ = len(w.p.clips)
                        w.checkpoint()                                    # 空的復原點：按一次復原就要回到貼上以前
                        w.undo()
                        if len(w.p.clips) == n_:
                            bad.append("empty undo")
                    else:
                        report.append("v59c note: 示範影片沒有聲音")
                finally:
                    w.p, w.hist, w.sel = saved_, hist_, [x_ for x_ in sel_ if saved_.clip(x_)]
        except Exception:
            bad.append("exception " + traceback.format_exc()[-700:])
        report.append(f"v59c bad={bad}")
        if bad:
            report.append("FAIL v59c")

    def s_v59d():
        """v5.9：歌詞 MV 風格（用到的字、轉場、光效、濾鏡都存在；每種都做得出來、同一軌不重疊；看歌詞自動挑；影片精靈選單）、快取有記憶體上限。"""
        bad = []
        try:
            import numpy as _np5d
            from . import lyricmv as _lm5, elements as _el5, fx as _fx5, textanim as _ta5
            from .text import TEXT_STYLES as _ts5
            from .engine import Engine as _En5d
            ls_ = ["風輕輕吹過海面", "我們一起往前走", "想念在每個夜裡", "我們一起往前走"]
            sy_ = [{"t0": 6 + i_ * 5.0, "t1": 9.0 + i_ * 5.0, "chars": [[6 + i_ * 5 + k_ * .4, 6.4 + i_ * 5 + k_ * .4] for k_ in range(len(l_))]}
                   for i_, l_ in enumerate(ls_)]
            ph_ = [os.path.join(demo, f_) for f_ in ("p1.jpg", "p2.jpg", "p3.jpg")]
            sg_ = os.path.join(demo, "song.mp3")
            for n_, s_ in _lm5.MV_STYLES.items():
                miss_ = [x_ for x_ in (s_["lyric"], s_["chorus"], s_["title"]) if x_ not in _ts5]
                miss_ += [x_ for x_ in s_["trans"] if x_ not in _fx5.TRANSITIONS]
                miss_ += [x_[0] for x_ in list(s_["light"]) + [s_["link"], s_["air"]] if x_[0] not in _el5.ELEMENTS]
                miss_ += [s_["filter"][0]] if s_["filter"][0] not in _fx5.FILTERS else []
                miss_ += [s_["frame"]] if s_["frame"] and s_["frame"] not in _el5.ELEMENTS else []
                miss_ += [s_["title_in"]] if s_["title_in"] not in _ta5.CHAR_IN else []
                if miss_:
                    bad.append(f"{n_} missing {miss_}")
                    continue
                p_ = _lm5.build(ph_, sg_, ls_, sy_, 30.0, "16:9", "測試", style=n_)
                for t_ in p_.tracks:
                    q_ = p_.track_clips(t_.id)
                    if t_.id != p_.main_track().id and any(b_.start < a_.end - 0.02 for a_, b_ in zip(q_, q_[1:])):
                        bad.append(f"{n_} overlap {t_.name}")
                e_ = _En5d(p_, 320, 180)
                try:
                    if float(_np5d.asarray(e_.frame(12.0)).mean()) < 4:
                        bad.append(f"{n_} black")
                finally:
                    e_.close()
            for want_, tx_ in (("禪意金光", ["應無所住而生其心", "如來說法", "菩薩慈悲"]), ("浪漫花瓣", ["想你的夜", "牽手擁抱", "永遠相愛"]),
                               ("復古底片", ["小時候阿嬤的家", "那年的時光"]), ("禪意金光", ["啦啦啦"])):
                if _lm5.pick_style(tx_) != want_:
                    bad.append(f"pick {want_} -> {_lm5.pick_style(tx_)}")
            from .memcache import ByteDict as _BD5, budget_mb as _bm5
            d_ = _BD5(0.1)
            for i_ in range(60):
                d_[i_] = _np5d.zeros((1000, 1500, 3), _np5d.uint8)
            if d_.size > _bm5() * 1024 * 1024 * 0.1 + 4_500_000 or 59 not in d_ or 0 in d_:
                bad.append(f"memcache {d_.size}")
            fm_ = w.wizard_panel.form if hasattr(w, "wizard_panel") else None
            if fm_ is not None:
                old_ = dict(fm_.form)
                fm_.form["kind"] = "歌詞 MV"
                r_ = next((i_ for i_ in range(fm_.rowCount()) if fm_.item(i_, 0) and fm_.item(i_, 0).text() == "風格"), None)
                if r_ is not None and "霓虹都市" not in fm_.options_for(r_, fm_.col_at(r_, 1)):
                    bad.append("wizard style options")
                fm_.form.clear()
                fm_.form.update(old_)
            else:
                report.append("v59d note: no wizard panel")
            # 依照片內容分段、AI 找照片（假的分類；CI 不下載模型）
            from . import wizard as _wz5, smartfilter as _sf5
            its_ = [{"path": f"x{i_}.jpg", "time": 1000.0 + i_, "sub": "", "kind": "photo", "place": "", "topic": t_}
                    for i_, t_ in enumerate(["風景", "美食", "風景", "人物", "美食", "寵物", "人物"])]
            sg5_ = _wz5.make_segments(its_, _wz5.TOPIC)
            if [(x_["label"], x_["n"]) for x_ in sg5_] != [("人物", 2), ("風景", 2), ("美食", 2), ("其他", 1)]:
                bad.append(f"topic segs {[(x_['label'], x_['n']) for x_ in sg5_]}")
            if {c_ for g_ in _sf5.GROUPS.values() for c_ in g_} != {c_[0] for c_ in _sf5.CATS}:
                bad.append("groups/cats mismatch")
            old5_ = (_sf5.topic, w.jobs.run, w.ensure_model, w.p, list(w.sel))
            try:
                p5_ = Project.new("16:9")
                p5_.clips = [Clip("photo", p5_.main_track().id, i_ * 2.0, 2.0, f_) for i_, f_ in enumerate(ph_)]
                w.p = p5_
                _sf5.topic = lambda path, t=None, progress=None: "美食" if path == ph_[1] else "風景"
                w.jobs.run = lambda title, job, *a, on_done=None, **k: on_done(job(lambda *_: None, lambda: False, lambda *_: None))
                w.ensure_model = lambda name, then, label: then()
                w.select_topic("美食")
                if w.sel != [p5_.clips[1].id]:
                    bad.append(f"select_topic {w.sel}")
            finally:
                _sf5.topic, w.jobs.run, w.ensure_model, w.p, w.sel = old5_
        except Exception:
            bad.append("exception " + traceback.format_exc()[-700:])
        report.append(f"v59d bad={bad}")
        if bad:
            report.append("FAIL v59d")

    def s_v59e():
        """v5.9：AI 健檢：問題很多的影片找得到、修得好、一次復原；好的影片不亂報；夜景／黑底／正常人臉不當成太暗、黑底不當黑邊。"""
        bad = []
        try:
            import tempfile as _tf5e
            import shutil as _sh5e
            import numpy as _np5e
            from PIL import Image as _I5e
            from . import checkup as _ck5
            from .app_edit import EditActions as _E5e, bar_crop as _bc5e
            from .model import History as _Hi5e
            from .engine import load_picture as _lp5e
            dp_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            g_ = lambda n_: os.path.join(dp_, n_ + ".jpg")
            if not os.path.exists(g_("w_beach_3")):
                report.append("v59e note: 沒有示範照片")
            else:
                # 不該動的：夜景、黑底、機窗、膚色深但曝光正常的人臉
                for n_ in ("c_prague_night", "w_birthday_3", "n_neonlights_2", "p_man_1", "p_woman_park", "w_couple_1", "w_cat_1"):
                    im_ = _lp5e(g_(n_), 480)[:, :, :3]
                    if _E5e.light_need(im_, _E5e._face_box(g_(n_))):
                        bad.append("light fp " + n_)
                if _bc5e([_lp5e(g_("w_birthday_3"), 480)[:, :, :3]]):
                    bad.append("bars fp")
                td_ = _tf5e.mkdtemp(prefix="av_ck_")
                sv_ = lambda n_, a_: (_I5e.fromarray(a_.astype(_np5e.uint8)).save(os.path.join(td_, n_), quality=95), os.path.join(td_, n_))[1]
                b_ = _lp5e(g_("w_beach_3"), 960)[:, :, :3].astype(_np5e.float32)
                tl_ = _lp5e(g_("n_tulips_4"), 960)[:, :, :3].astype(_np5e.float32)
                dark_ = sv_("dark.jpg", 255 * (b_ / 255) ** 1.3 * 0.28)
                k_ = int(tl_.shape[0] * 0.14)
                bars_ = sv_("bars.jpg", _np5e.pad(tl_, ((k_, k_), (0, 0), (0, 0))))
                sg_ = os.path.join(demo, "song.mp3")
                p_ = Project.new("16:9")
                v_ = p_.main_track().id
                mu_ = next(t_ for t_ in p_.tracks if t_.name == "音樂").id
                p_.clips = [Clip("photo", v_, 0.0, 3.0, dark_), Clip("photo", v_, 3.0, 3.0, bars_),
                            Clip("photo", v_, 8.0, 3.0, g_("p_man_1")), Clip("photo", v_, 11.0, 3.0, g_("w_cafe_1")),
                            Clip("photo", v_, 14.0, 3.0, g_("w_cafe_1")), Clip("audio", mu_, 0.0, 20.0, sg_, src_len=20.0)]
                fs_ = _ck5.scan(p_)
                ks_ = {f_.key: f_ for f_ in fs_}
                for want_ in ("light", "bars", "ratio", "gap", "long", "end", "dup"):
                    if want_ not in ks_:
                        bad.append("miss " + want_)
                if "light" in ks_ and ks_["light"].ids != [p_.clips[0].id]:
                    bad.append(f"light ids {len(ks_['light'].ids)}")
                saved_, hist_, sel_ = w.p, w.hist, list(w.sel)
                w.p, w.hist = p_, _Hi5e()
                old_ = (w.jobs.run, w.confirm)
                asked_ = []
                try:
                    w.jobs.run = lambda title, job, *a, on_done=None, **k: on_done(job(lambda *_: None, lambda: False, lambda *_: None))
                    w.confirm = lambda t_: bool(asked_.append(t_)) or True
                    js_ = p_.to_json()
                    ids_ = [c_.id for c_ in p_.clips]
                    w.sel = []
                    w.ai_checkup()
                    if not asked_ or "可以自動修好的" not in asked_[0]:
                        bad.append("no list")
                    q_ = w.p
                    if not (q_.clip(ids_[0]).brightness > 0 or q_.clip(ids_[0]).shadows > 0):
                        bad.append("dark not fixed")
                    if not q_.clip(ids_[1]).crop_t or q_.clip(ids_[2]).fit != "模糊背景" or _ck5.visual_gaps(q_):
                        bad.append("bars/ratio/gap not fixed")
                    ve_ = max(c_.end for c_ in q_.clips if c_.kind == "photo")
                    ae_ = max(c_.end for c_ in q_.clips if c_.kind == "audio")
                    if abs(ve_ - ae_) > 1.6:
                        bad.append(f"music {ae_:.1f} vs {ve_:.1f}")
                    if ids_[4] not in w.sel:
                        bad.append("dup not selected")
                    sk_ = {"fixed": {c_.id for c_ in q_.clips if any(getattr(c_, m_, None) not in (None, ()) for m_, _, _ in w.AUTOFIX_STEPS)}}
                    left_ = [f_.key for f_ in _ck5.scan(q_, sk_) if f_.fix]
                    if left_:
                        bad.append(f"left after fix {left_} v={ve_:.2f} a={ae_:.2f} {[(c_.kind, c_.start, c_.dur, c_.fade_out) for c_ in q_.clips]}")
                    w.undo()
                    if w.p.to_dict()["clips"] != Project.from_json(js_).to_dict()["clips"]:
                        bad.append("one undo")
                finally:
                    w.jobs.run, w.confirm = old_
                    w.p, w.hist, w.sel = saved_, hist_, [x_ for x_ in sel_ if saved_.clip(x_)]
                _sh5e.rmtree(td_, ignore_errors=True)
        except Exception:
            bad.append("exception " + traceback.format_exc()[-700:])
        report.append(f"v59e bad={bad}")
        if bad:
            report.append("FAIL v59e")

    def s_v59f():
        """v5.9：使用指引（提醒、技巧步驟卡、總開關）、開始畫面、想做什麼搜尋、AI 常用頁、換影片前先存好。"""
        bad = []
        saved_, hist_, sel_, tok_ = w.p, w.hist, list(w.sel), w.proj_token
        conf_, rec_, gs_, on_ = w.confirm, w.qs.value("recent", "[]"), json.dumps(w.guide.state), w.cfg.guide
        try:
            from . import guide as _g59, finder as _f59
            from .model import History as _H59
            g_ = w.guide
            w.confirm = lambda t_: True
            dp_ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_photos")
            ph_ = [os.path.join(dp_, n_ + ".jpg") for n_ in ("w_beach_3", "w_cafe_1", "w_temple_3", "w_snow_2", "n_tulips_4", "p_man_1")]
            ph_ = [f_ for f_ in ph_ if os.path.exists(f_)] or [os.path.join(demo, "p1.jpg")]
            p_ = Project.new("16:9")
            p_.clips = [Clip("photo", p_.main_track().id, k_ * 4.0, 4.0, ph_[k_ % len(ph_)]) for k_ in range(6)]
            sg_ = os.path.join(demo, "song.mp3")
            p_.clips.append(Clip("audio", next(t_ for t_ in p_.tracks if t_.name == "音樂").id, 0.0, 20.0, sg_, src_len=20.0))
            w.p, w.hist, w.sel = p_, _H59(), []
            w.new_token()
            w.refresh_all()
            if w.export_page_open():
                w.close_export_page()
            g_.state, g_.cur, g_.hint = {"seen": {}, "learned": []}, "", ""
            g_.set_on(True)
            # 每個技巧：步驟的功能都存在、條件不會出錯
            keys_ = [t_.key for t_ in _g59.TRICKS]
            if len(keys_) != len(set(keys_)):
                bad.append("dup key")
            fx_ = _g59.Facts(w)
            for t_ in _g59.TRICKS:
                t_.when(fx_)
                for s_ in t_.steps:
                    if isinstance(s_.act, str) and not callable(getattr(w, s_.act, None)):
                        bad.append(f"no action {t_.key} {s_.act}")
                    if s_.done is not None:
                        s_.done(w)
            # 選到照片 → 提醒；看過 3 次就換成技巧
            g_.until = 0
            w.select([p_.clips[0].id])
            g_.until = 0
            g_.tick()
            if g_.stack.currentIndex() != 1 or g_.text.full != _g59.HINTS["photo"]:
                bad.append(f"hint {g_.text.full!r}")
            g_.state["seen"]["photo"] = 9
            g_.hint = ""
            w.select([p_.clips[1].id])
            g_.until = 0
            g_.tick()
            if g_.text.full != _g59.TRICK["rhythm"].line or g_.b_teach.isHidden():
                bad.append(f"line {g_.text.full!r}")
            # 步驟卡：一起做 → 全部打勾、一次復原、選取回到原本的
            g_.teach()
            app.processEvents()
            if not g_.card_open() or g_.card.b_all is None:
                bad.append("card")
            js_ = w.p.to_json()
            g_.do_all(_g59.TRICK["rhythm"])
            t0_ = time.time()
            while g_.running and time.time() - t0_ < 60:
                app.processEvents()
                time.sleep(0.02)
            if not all(g_.step_done(s_) for s_ in _g59.TRICK["rhythm"].steps) or w.sel != [p_.clips[1].id]:
                bad.append("do all")
            if any(b_.isEnabled() for b_ in g_.card.step_btns):
                bad.append("done buttons still on")
            w.undo()
            if w.p.to_dict()["clips"] != Project.from_json(js_).to_dict()["clips"]:
                bad.append("one undo")
            g_.show_all()
            app.processEvents()
            shot("59_guide_list")()
            g_.card.show_trick(_g59.TRICK["rhythm"])
            shot("59_guide_card")()
            g_.learned("rhythm")
            if "rhythm" in [t_.key for t_ in g_.fitting()]:
                bad.append("learned comes back")
            # 總開關：提醒、技巧、步驟卡全部不見，而且記得
            g_.show_all()
            g_.switch.click()
            for i_ in (p_.clips[2].id, p_.clips[3].id):
                if w.p.clip(i_):
                    w.select([i_])
                g_.until = 0
                g_.tick()
                if g_.stack.currentIndex() != 0:
                    bad.append("still talking after off")
            if g_.card_open() or w.cfg.guide or json.loads(w.qs.value("settings"))["guide"]:
                bad.append("switch off")
            w.show_right("settings")
            r_ = next(i_ for i_, x_ in enumerate(w.props.rows) if x_[0] == "guide")
            w.props.set_check(r_, "value", True)
            if not g_.on or not g_.switch.isChecked():
                bad.append("settings switch")
            w.show_right("props")
            # 想做什麼：平常的說法找得到
            idx_ = _f59.build_index(w)
            names_ = {x_[0] for x_ in idx_}
            for k_ in _f59.WORDS:
                if k_ not in names_:
                    bad.append("words without action " + k_)
            for q_, want_ in (("臉太暗", "AI 補光"), ("頭被切掉", "對準人臉"), ("音樂太長", "歌長配影片"), ("怎麼上字幕", "語音轉字幕"),
                              ("去掉雜音", "AI 人聲降噪"), ("照片順序", "照拍攝時間排"), ("傳到LINE", "匯出"), ("不要提醒", "使用指引 開／關"),
                              ("歪歪的", "拍歪轉正"), ("沒有音樂", "產生配樂")):
                hit_ = [x_[0] for x_ in _f59.search(idx_, q_)]
                if not hit_ or hit_[0] != want_:
                    bad.append(f"find {q_} {hit_[:2]}")
            w.finder.setText("混音")
            w.finder.refresh()
            if not w.finder.hits or not w.finder.pop.isVisible():
                bad.append("finder list")
            w.finder.run(0)
            if w.right_mode != "mixer" or w.finder.text() or w.finder.pop.isVisible():
                bad.append("finder run")
            w.show_right("props")
            # AI 常用頁沒有字被切掉
            w.library.show_page("一鍵\nAI")
            app.processEvents()
            if w.library.ai_stack.currentIndex() != 0:
                bad.append("ai front")
            for n_, b_ in w.library.ai_front_btns.items():
                if b_.name_lbl.width() < b_.name_lbl.sizeHint().width():
                    bad.append("cut " + n_)
            # 開始畫面：做到一半的先存好，才開新的
            w.show_start_page()
            app.processEvents()
            shot("59_start")()
            if not w.start_page_open() or not w.start_page.recents or w.start_page.recents[0][2] is not None:
                bad.append("start page")
            n_ = len(w.p.clips)
            w.start_way("templates")
            w.start_page_open() and bad.append("templates open")
            if not w.p.clips:
                bad.append("templates lost clips")
            w.start_way("blank")
            if w.start_page_open() or w.p.clips:
                bad.append("start way")
            f_ = json.loads(w.qs.value("recent"))[0]
            if not os.path.exists(f_) or len(Project.from_json(open(f_, encoding="utf-8").read(), os.path.dirname(f_)).clips) != n_:
                bad.append("stash")
            w.show_start_page()
            w.start_continue(f_)
            if w.start_page_open() or len(w.p.clips) != n_:
                bad.append("continue")
            os.remove(f_)
        except Exception:
            bad.append("exception " + traceback.format_exc()[-900:])
        finally:
            w.confirm = conf_
            w.qs.setValue("recent", rec_)
            w.guide.state = json.loads(gs_)
            w.guide.save()
            w.guide.set_on(on_)
            w.close_start_page()
            w.p, w.hist, w.sel, w.proj_token = saved_, hist_, [x_ for x_ in sel_ if saved_.clip(x_)], tok_
            w.library.show_page("素材")
            w.refresh_all()
        report.append(f"v59f bad={bad}")
        if bad:
            report.append("FAIL v59f")

    def s_v62():
        """v6.2 剪片助手：聽得懂、先問才做、一次復原、片段不會不見；AI 亂回也不會壞；上網前一定先問；新手卡住會出來。"""
        from PySide6.QtWidgets import QApplication
        import ast, copy as _c62, glob as _g62, re as _re62, time as _t62
        from . import aitext as _T, assistant as _S, localai as _L, netgate as _N
        from .model import Project as _P62
        bad = []
        p_ = w.ai_panel
        saved_, hist_, sel_, tok_ = w.p, _c62.copy(w.hist), list(w.sel), w.proj_token
        ask_, ready_, conf_, prob_, no_, on_ = w.ai.ask, w.ai.ready, w.confirm, w.ai.problem, dict(w.helper.never), w.cfg.guide

        def wait(ok, secs=60):
            e_ = _t62.time() + secs
            while _t62.time() < e_ and not ok():
                app.processEvents()
                _t62.sleep(0.01)
            return ok()
        busy = lambda: w.jobs.busy() or p_.run.running
        try:
            from .ai_local import data_file
            ph = [os.path.abspath(data_file(os.path.join("demo_photos", n + ".jpg"))) for n in ("w_beach_3", "f_dish", "p_family_1", "l_alpine", "w_dog_2", "n_lanterns_4")]
            w.p = _P62.new("16:9")
            w.p.media = list(ph)
            w.new_token()
            w.append_media(ph)
            w.select([])
            w.confirm = lambda *a, **k: True
            main = lambda: [c.path for c in _S.Facts(w).main]
            w.ai.ready, w.ai.problem = (lambda: False), (lambda: "還沒有 AI 模型")
            w.open_assistant()
            app.processEvents()
            if w.right_mode != "assistant" or not p_.isVisible() or not p_.bad_new.isVisible() or p_.sw.isEnabled():
                bad.append("panel")

            def say(q, do=True):
                p_.ask(q)
                wait(lambda: not p_.job)                     # 會先把整支影片看一遍
                if not p_.pending:
                    bad.append("no proposal: " + q)
                    return []
                c_, b_ = p_.pending
                if do:
                    p_.go([x for x, _ in b_], c_)
                    wait(lambda: not busy())
                return [x.fn.name for x, _ in b_]
            j0 = w.p.to_json()
            if say("照片都死死的不會動", False) != ["照片動起來"] or w.p.to_json() != j0:
                bad.append("changed before OK")
            n0 = len(w.hist.undo_stack)
            say("照片都死死的不會動")
            if not all(c.keyframes for c in _S.Facts(w).photos):
                bad.append("motion")
            say("把第三张拿掉")                                  # 簡體字也聽得懂
            if main() != ph[:2] + ph[3:]:
                bad.append(f"delete {len(main())}")
            say("最後一張放到最前面")
            if main() != [ph[5]] + ph[:2] + ph[3:5]:
                bad.append("move")
            say("每張改成三秒")
            if any(abs(c.dur - 3) > 0.01 for c in _S.Facts(w).main):
                bad.append("durations")
            say("片尾寫「謝謝大家」")
            if not any(c.kind == "text" and "謝謝大家" in c.text for c in w.p.clips):
                bad.append("end text")
            if len(w.hist.undo_stack) != n0 + 5:
                bad.append(f"undo points {len(w.hist.undo_stack) - n0}")
            nm = say("歌跟照片沒有對拍")
            if nm != ["產生配樂", "剪接點對拍"] or not _S.Facts(w).music:
                bad.append(f"chain {nm}")
            if "剪接點對拍" not in p_.before or w.right_mode != "assistant":
                bad.append(f"after chain {p_.before} {w.right_mode}")
            wait(lambda: False, 0.5)
            shot("62_assistant")()
            for _ in range(6):
                w.undo()
            if w.p.to_json() != j0:
                bad.append(f"undo all {len(w.hist.undo_stack)} {n0}")
            # 每一個功能：叫得到、沒東西時說得出原因、不會當掉
            for f_ in _S.FNS:
                if isinstance(f_.run, str) and not callable(getattr(w, f_.run, None)):
                    bad.append("no method " + f_.name)
                c_ = _S.Call(f_, [], 2.0, "測試")
                _S.blocked(w, c_)
                _S.describe(w, c_)
            miss = [n for n in _S.WORDS if n not in _S.FN] + [n for k, v in _S.NEXT.items() for n in (k, *v) if n not in _S.FN]
            if miss:
                bad.append(f"names {miss}")
            for q_ in ("明天會下雨嗎", "把 D 槽的照片都刪掉", "幫我把天上的鳥換成恐龍"):
                if _S.quick(w, q_):
                    bad.append("quick should not know " + q_)
            # AI 亂回：不存在的功能、亂編號、不是 JSON、多加沒說的事 → 都不可以動到影片
            for out_ in ('{"do":[{"f":"刪光光"}]}', "哈囉", '{"do":[{"f":"拿掉這張","who":[99]}]}', '{"do":[{"f":"改成幾秒","n":3}]}', '{"do":[]}'):
                cs_, _no = _S.parse(w, out_, "照片很漂亮")
                if [c for c in cs_ if not _S.blocked(w, c)]:
                    bad.append("bad reply accepted " + out_)
            w.ai.ready, w.ai.problem = (lambda: True), (lambda: "")
            w.ai.ask = lambda s, u, done, fail=None, schema=None, n=0, temp=0, on_text=None: done(
                '{"do":[{"f":"照片動起來"},{"f":"加標題","t":"我們這一家"}]}' if schema is _S.SCHEMA else
                '{"fix":[{"i":1,"t":"完全改寫的句子不可以算數"}]}' if schema is _T.FIX_SCHEMA else "晨光裡的家\n海邊的一天\n一起慢慢走")
            if say("讓照片活起來，然後最前面打上我們這一家") != ["照片動起來", "加標題"]:
                bad.append(f"ai two steps {p_.pending and [x.fn.name for x, _ in p_.pending[1]]} {_S.blocked(w, _S.Call(_S.FN['照片動起來']))}")
            p_.write("想片名")
            app.processEvents()
            w.select([_S.Facts(w).main[1].id])
            app.processEvents()
            if w.right_mode != "assistant" or w.prop_stack.currentWidget() is not p_ or w.right_title.text() != "剪片助手":
                bad.append("panel lost after title")
            # 改錯字：規則＋把關
            tr_ = w.p.subtitle_track().id
            from .model import Clip as _C62
            for i_, t_ in enumerate(("我們現在再海邊", "因該很好吃吧", "孩子玩的好開心", "今天天氣很好", "謝謝大家", "明天再看")):
                w.p.clips.append(_C62("text", tr_, i_ * 3.0, 2.5, text=t_))
            w.after_edit()
            p_.fix_subs()
            app.processEvents()
            if [_T.rule_fix(t) for t in ("因該很好吃吧", "孩子玩的好開心", "明天再看", "我們的家")] != ["應該很好吃吧", "孩子玩得好開心", "明天再看", "我們的家"]:
                bad.append("rules")
            if _T.safe_fix("我們去海邊", "他們去山上") or _T.safe_fix("我門走，", "我們走") != "我們走，":
                bad.append("safe_fix")
            wait(lambda: False, 0.5)
            shot("62_text")()
            # 片段不見就自動還原
            f_ = _S.FN["亮一點"]
            keep_, f_.run = f_.run, lambda a, cs, n, t: (a.checkpoint(), a.p.clips.clear(), a.after_edit())
            j1 = w.p.to_json()
            try:
                p_.go([_S.Call(f_)], p_.tell("x"))
                wait(lambda: not busy())
            finally:
                f_.run = keep_
            if w.p.to_json() != j1:
                bad.append("lost clips not restored")
            # 上網：每個連網的地方都要先問；選「全部不要」就一律不連
            here_ = os.path.dirname(os.path.abspath(__file__))
            for path_ in _g62.glob(os.path.join(here_, "*.py")):
                src_ = open(path_, encoding="utf-8").read()
                for fn_ in ast.walk(ast.parse(src_)):
                    if isinstance(fn_, (ast.FunctionDef, ast.AsyncFunctionDef)) and not os.path.basename(path_).startswith("smoke"):
                        seg_ = ast.get_source_segment(src_, fn_) or ""
                        if _re62.search(r"urlopen\(|edge_tts\.Communicate|requests\.(get|post)", seg_) and "netgate.check(" not in seg_ and "async def go" not in seg_[:20]:
                            bad.append(f"no net check {os.path.basename(path_)}:{fn_.name}")
            asked = []
            w.confirm = lambda t, *a, **k: (asked.append(t), False)[1]
            _N._ok.clear()
            try:
                _N.check("tts")
                bad.append("net not refused")
            except _N.Refused:
                pass
            if not asked or "微軟" not in asked[0] or "會送出你輸入的那段文字" not in asked[0]:
                bad.append("net text")
            _N.off = True
            try:
                _N.check("model")
                bad.append("offline mode leaks")
            except _N.Refused:
                pass
            _N.off = False
            if len(asked) != 1:
                bad.append("offline mode should not ask")
            # 新手卡住：素材沒排、一直復原、一直要先選、工作失敗
            h_ = w.helper
            w.cfg.guide = True
            h_.muted, h_.never, h_.undos, h_.warns, h_.fail = set(), {}, [], [], None
            w.show_right("props")
            w.p = _P62.new("16:9")
            w.p.media = list(ph)
            w.refresh_all()
            h_._idle()
            h_.still = _t62.time() - 60
            o_ = h_.offer()
            if not o_ or o_[0] != "place":
                bad.append(f"offer place {o_ and o_[0]}")
            else:
                h_.show(*o_)
                app.processEvents()
                g_ = h_.tip.geometry()
                if not h_.tip.isVisible() or not w.rect().contains(g_) or g_.height() < 90:
                    bad.append(f"tip {g_}")
                shot("62_tip")()
                h_.yes(o_[3])
                wait(lambda: not busy())
                if len(main()) != len(ph):
                    bad.append("tip did not place")
            for _ in range(2):
                h_.show("x", "測試", "好", lambda: None)
                h_.no()
            if h_.never.get("x") != 2 or "x" not in h_.muted:
                bad.append("never")
            for _ in range(4):
                h_.on_undo()
            h_.undos = [t - 3 for t in h_.undos]
            if (h_.offer() or [0])[0] != "undo":
                bad.append("offer undo")
            h_.on_say("先在時間軸上點選片段", "warn")
            h_.on_say("先選影片或聲音片段", "warn")
            if (h_.offer() or [0])[0] != "select":
                bad.append("offer select")
            h_.on_job("防手震")
            h_.on_job_end(False, "[Errno 28] No space left on device")
            o_ = h_.offer()
            if not o_ or o_[0] != "fail" or "硬碟" not in _T.explain("[Errno 28] No space left on device")[0]:
                bad.append("offer fail")
            # 匯出時 AI 讓位
            w._ai_job("輸出影片")
            if not w.ai.held:
                bad.append("hold")
            w._ai_job_end(True, "")
            if w.ai.held:
                bad.append("release")
            w.copy_report("防手震", "C:\\Users\\abc\\照片\\x.mp4 壞了")
            if "abc" in QApplication.clipboard().text() or "防手震" not in QApplication.clipboard().text():
                bad.append("report privacy")
            # 真的模型（有設定時才測）
            w.ai.ask, w.ai.ready, w.ai.problem = ask_, ready_, prob_
            use_ = w.cfg.use_brain
            w.cfg.use_brain = True
            if os.environ.get("AV_LLM_MODEL") and w.ai.ready():
                got = {}
                w.ai.ask(_S.SYSTEM, _S.user_text(w, "先照拍的時間排好，再配上轉場"), lambda v: got.update(v=v), lambda m: got.update(v="失敗 " + m), _S.SCHEMA, 160)
                wait(lambda: got, 400)
                report.append(f"v62 real ai {got.get('v')} boot={w.ai.boot_secs:.1f}s")
                if not _S.parse(w, got.get("v", ""), "先照拍的時間排好，再配上轉場")[0]:
                    bad.append("real ai")
                w.ai.hold()
                wait(lambda: not (w.ai.engine and w.ai.engine.alive()), 15)
                if w.ai.engine and w.ai.engine.alive():
                    bad.append("engine still running while exporting")
                w.ai.release()
            w.cfg.use_brain = use_
        except Exception:
            bad.append("exception " + traceback.format_exc()[-1500:])
        finally:
            w.ai.ask, w.ai.ready, w.ai.problem, w.confirm, w.cfg.guide, _N.off = ask_, ready_, prob_, conf_, on_, False
            w.helper.never, w.helper.fail, w.helper.warns, w.helper.undos = no_, None, [], []
            w.helper.close()
            w.p, w.hist, w.sel, w.proj_token = saved_, hist_, [x_ for x_ in sel_ if saved_.clip(x_)], tok_
            w.show_right("props")
            w.refresh_all()
        report.append(f"v62 bad={bad}")
        if bad:
            report.append("FAIL v62")

    def s_v63():
        """v6.3 看懂整支影片：先看再動手；已經好的不動；說過不要的不再提；記得想做成什麼；AI 沒有根據的建議不算。"""
        import copy as _c63, json as _j63, tempfile as _tf63, time as _t63
        from PIL import Image as _I63
        from . import assistant as _S, understand as _U
        from .ai_local import data_file
        from .model import Clip as _C63, Project as _P63
        bad = []
        p_ = w.ai_panel or (w.show_right("assistant"), w.ai_panel)[1]
        saved_, hist_, sel_, tok_ = w.p, _c63.copy(w.hist), list(w.sel), w.proj_token
        ask_, ready_, conf_, prob_, on_ = w.ai.ask, w.ai.ready, w.confirm, w.ai.problem, w.cfg.guide

        def wait(ok, secs=60):
            e_ = _t63.time() + secs
            while _t63.time() < e_ and not ok():
                app.processEvents()
                _t63.sleep(0.01)
            return ok()
        still = lambda: not (w.jobs.busy() or p_.run.running or p_.job)
        said = lambda: p_.list.itemAt(p_.list.count() - 2).widget().v.itemAt(0).widget().text()
        names = lambda: [c.fn.name for c, _b in p_.pending[1]] if p_.pending else []
        try:
            ph = [os.path.abspath(data_file(os.path.join("demo_photos", n + ".jpg"))) for n in ("n_sunsetbeach_1", "f_pizza", "p_family_1", "w_dog_4", "n_snowmountain_3", "w_market_1")]
            dark = os.path.join(_tf63.mkdtemp(), "阿公.jpg")
            _I63.open(os.path.abspath(data_file(os.path.join("demo_photos", "p_man_4.jpg")))).convert("RGB").point(lambda x: int((x / 255) ** 1.6 * 78)).save(dark, quality=92)
            w.confirm = lambda *a, **k: True

            def film(fs, done=False):
                w.p = _P63.new("16:9")
                w.new_token()
                mt = w.p.main_track().id
                for i, f in enumerate(fs):
                    c = _C63("photo", mt, i * 5.0, 5.0, f, src_len=5.0)
                    if done:
                        c.motion = "慢慢放大"
                        if i:
                            c.trans, c.trans_dur = "淡入淡出", 0.6
                    w.p.clips.append(c)
                if done:
                    from . import musicgen
                    f = os.path.join(os.path.dirname(dark), "歌.wav")
                    if not os.path.exists(f):
                        musicgen.write("溫馨木吉他", 40.0, f, 7)
                    w.p.clips[0].anim_in, w.p.clips[-1].anim_out = "淡入", "淡出"
                    at = next(t for t in w.p.tracks if t.kind == "audio")
                    w.p.clips.append(_C63("audio", at.id, 0.0, len(fs) * 5.0, f, src_len=40.0, fade_out=2.0))
                w.sel = []
                w.p_rev += 1
                w.refresh_all()
                w.open_assistant()
            w.ai.ready, w.ai.problem = (lambda: False), (lambda: "還沒有 AI 模型")
            # 已經很好的影片：不找事做、不亂動
            film(ph, True)
            j0 = w.p.to_json()
            p_.ask("你看哪裡可以更好")
            wait(still)
            if p_.pending or "很好" not in said():
                bad.append(f"good film {names()} {said()}")
            for q_, t_ in (("幫我配轉場", "已經有轉場"), ("配個音樂", "已經有音樂"), ("臉太暗了", "沒有找到太暗")):
                p_.ask(q_)
                wait(still)
                if p_.pending or t_ not in said():
                    bad.append(f"should not touch: {q_} {names()} {said()}")
            if w.p.to_json() != j0:
                bad.append("good film changed")
            # 只有一張太暗、沒有音樂：說得出是哪一張、只修那一張
            film(ph[:2] + [dark] + ph[3:])
            p_.ask("你看哪裡可以更好")
            wait(still)
            if not {"AI 補光", "產生配樂"} <= set(names()):
                bad.append(f"ideas {names()}")
            else:
                c_ = next(c for c, _b in p_.pending[1] if c.fn.name == "AI 補光")
                if [w.p.clip(i).path for i in c_.who] != [dark]:
                    bad.append("dark who")
            shot("63_review")()
            # 說不要 → 記住，不再提；自己又說要 → 可以
            no_ = names()
            p_._no(p_.pending[0])
            if any(x.fn in no_ for x in _U.ideas(w, w.watch.fresh())):
                bad.append("asked again after no")
            p_.ask("臉太暗了")
            wait(still)
            if names() != ["AI 補光"] or "AI 補光" in w.mind.no:
                bad.append(f"want again {names()} {w.mind.no}")
            c_, b_ = p_.pending
            p_.go([x for x, _ in b_], c_)
            wait(still)
            if sum(bool(getattr(c, "_light", None)) for c in w.p.clips) != 1:
                bad.append("fixed more than needed")
            # AI 的回覆要有根據；記得想做成什麼（復原、存檔都還在）
            film(ph, True)
            box = []
            w.watch.need(box.append)
            wait(lambda: box)
            v_ = box[0]
            r_ = lambda d, q: _S.reply(w, _j63.dumps(d, ensure_ascii=False), q, v_)
            if r_({"ask": "請你看", "do": [{"f": "卡點閃光"}, {"f": "拿掉這張", "who": [2]}]}, "弄好一點")[0]:
                bad.append("no evidence accepted")
            # 「使用本機 AI 模型」開關：預設關、關著完全不載入；打開用一次會等下一批、做完自動關；正在想的時候關掉也馬上放掉
            from . import localai as _LA63
            from .app import Settings as _St63
            if _St63().use_brain:
                bad.append("brain should default off")
            made_, eng_, fe_, fm_, ram_ = [], _LA63.Engine, _LA63.find_engine, _LA63.find_model, _LA63.free_ram

            class _Eng63:
                def __init__(self, exe, model):
                    self.model, self.up = model, False
                    made_.append(self)

                def start(self, stopped=None, wait=0):
                    self.up = True

                def alive(self):
                    return self.up

                def close(self):
                    self.up = False

                def chat(self, system, user, schema, n, temp, stopped, cb=None):
                    e_ = _t63.time() + (30 if user == "很久" else 0.05)
                    while _t63.time() < e_:
                        if stopped():
                            raise _LA63.Stopped()
                        _t63.sleep(0.01)
                    return "好"
            use63_, box_ = w.cfg.use_brain, []
            w.ai.ready, w.ai.problem = ready_, prob_
            try:
                _LA63.Engine, _LA63.find_engine, _LA63.find_model, _LA63.free_ram = _Eng63, (lambda: "x"), (lambda c="": __file__), (lambda: 1 << 40)
                w.set_brain(False)
                w.ai.ask("s", "u", box_.append, box_.append)
                if w.ai.ready() or w.ai.problem() != _LA63.OFF or box_ != [_LA63.OFF] or made_:
                    bad.append(f"off still loads {box_} {len(made_)}")
                box_.clear()
                w.set_brain(True, once=True)
                w.ai.ask("s", "一", lambda v: (box_.append(v), w.ai.ask("s", "二", box_.append, box_.append)), box_.append)
                wait(lambda: len(box_) == 2, 10)
                if box_ != ["好", "好"] or len(made_) != 1 or not made_[0].up:
                    bad.append(f"once batches {box_} {len(made_)}")
                wait(lambda: not made_[0].up, 10)
                if made_[0].up or w.ai.on() or w.cfg.use_brain:
                    bad.append("once did not close")
                w.set_brain(True)
                if not _j63.loads(w.qs.value("settings")).get("use_brain"):
                    bad.append("switch not kept")
                box_.clear()
                w.ai.ask("s", "很久", box_.append, box_.append)
                wait(lambda: len(made_) == 2 and made_[1].up, 10)
                w.set_brain(False)
                wait(lambda: box_ and not made_[1].up, 10)
                if made_[1].up or box_ != ["停止了"] or w.ai.state != "休息":
                    bad.append(f"off while thinking {box_} {w.ai.state}")
                # 畫面：關著按「想片名」才問 → 打開寫完自動關 → 片名留著；「再想幾個」再打開一次；自己按開關、打開先不關
                from PySide6.QtWidgets import QPushButton as _PB63

                def push(t_):
                    wait(lambda: False, 0.3)                 # 剛放上去的卡片要等畫面排好
                    b_ = [x for x in p_.findChildren(_PB63) if x.text() == t_ and x.isVisibleTo(p_)]
                    if b_:
                        b_[-1].click()
                    else:
                        bad.append("no button " + t_)
                    return bool(b_)

                def shut():
                    return wait(lambda: not made_[-1].up and not w.ai.on() and not p_.sw.isChecked(), 10) or (not made_[-1].up and not p_.sw.isChecked())
                w.show_right("assistant")
                clips_, w.p.clips = w.p.clips, [_C63("photo", w.p.main_track().id, 0, 5.0, ph[0], src_len=5.0)]
                w.refresh_all()
                n_ = len(made_)
                p_.opened()
                if p_.sw.isChecked() or "沒有載入" not in p_.state.text() or len(made_) != n_:
                    bad.append("switch row off " + p_.state.text())
                p_.write("想片名")
                if p_.job or len(made_) != n_ or "現在是關著的" not in said():
                    bad.append("off should ask first " + said())
                push("打開，寫完自動關")
                if not p_.sw.isChecked() or w.cfg.use_brain:
                    bad.append("once switch look")
                wait(lambda: not p_.job, 10)
                shut()
                if made_[-1].up or p_.sw.isChecked() or len(made_) != n_ + 1:
                    bad.append("ui once not closed")
                push("再想幾個")
                wait(lambda: not p_.job, 10)
                shut()
                if len(made_) != n_ + 2 or made_[-1].up or p_.sw.isChecked():
                    bad.append(f"again {len(made_) - n_}")
                if push("用這個") and not p_.pending:
                    bad.append("use title")
                p_._drop()
                p_.write("寫歌詞")
                push("不用了")
                if p_.job or w.ai.on():
                    bad.append("no thanks")
                p_.write("寫旁白")
                push("打開，先不關")
                wait(lambda: not p_.job, 10)
                wait(lambda: False, 2)
                if not made_[-1].up or not p_.sw.isChecked() or not w.cfg.use_brain:
                    bad.append("keep open closed itself")
                p_.sw.click()
                shut()
                if made_[-1].up or w.cfg.use_brain or p_.sw_lab.text() != "關":
                    bad.append("switch click off")
                w.ai.hold()                                  # 正在匯出時按打開：不會載入，也不會一直開著
                k_ = len(made_)
                p_.write("寫歌詞")
                push("打開，寫完自動關")
                wait(lambda: not w.ai.on(), 5)
                if w.ai.on() or len(made_) != k_ or p_.job or w.ai.state != "讓位":
                    bad.append("open while exporting")
                w.ai.release()
                # 找不到模型檔：開關變灰不能按、寫原因、直接選檔案；選好接著問；硬碟接回來自己恢復
                brain7_ = w.cfg.brain
                _LA63.find_model = lambda c="": c if c == __file__ else ""
                for br_, txt_, vis_, hid_, bt_ in (("", "還沒選模型檔", p_.bad_new, p_.bad_lost, "選檔案"), ("E:\\AI\\x.gguf", "找不到模型檔", p_.bad_lost, p_.bad_new, "重新選檔案")):
                    w.cfg.brain = br_
                    p_._recheck()
                    tells_, tell_ = [], p_.tell
                    p_.tell = lambda *a, **k: (tells_.append(a[0]), tell_(*a, **k))[-1]
                    p_.opened()
                    p_.opened()
                    p_.sw.click()
                    if p_.sw.isEnabled() or p_.sw.isChecked() or w.cfg.use_brain or p_.sw_lab.text() != "不能開" or p_.state.text() != txt_ or not vis_.isVisibleTo(p_) or hid_.isVisibleTo(p_):
                        bad.append("switch without model " + p_.state.text())
                    p_.tell = tell_
                    if len(tells_) != (1 if br_ else 0):
                        bad.append(f"model nag {tells_}")
                    pick_, p_.pick_model = p_.pick_model, lambda: (setattr(w.cfg, "brain", __file__), p_.refresh(), True)[-1]
                    p_.write("想片名")
                    if p_.job or txt_ not in said():
                        bad.append("no model card " + said())
                    push(bt_)
                    p_.pick_model = pick_
                    if "現在是關著的" not in said() or not p_.sw.isEnabled() or p_.sw_lab.text() != "關":
                        bad.append("after pick " + said())
                w.cfg.brain = "E:\\AI\\x.gguf"
                p_._recheck()
                _LA63.find_model = lambda c="": __file__
                p_._recheck()
                if not p_.sw.isEnabled() or p_.bad_lost.isVisibleTo(p_):
                    bad.append("disk back")
                w.cfg.brain = brain7_
                w.p.clips = clips_
                w.refresh_all()
            finally:
                _LA63.Engine, _LA63.find_engine, _LA63.find_model, _LA63.free_ram = eng_, fe_, fm_, ram_
                w.ai.engine = None
                w.set_brain(use63_)
                w.ai.ready, w.ai.problem = (lambda: False), (lambda: "還沒有 AI 模型")
            # 模型檔放在別的硬碟：選一次就記住、存檔重讀還在；檔案不見了照實說，不叫人重新下載
            from PySide6.QtWidgets import QFileDialog as _FD63
            from . import localai as _L63
            brain_, get_, env63_ = w.cfg.brain, _FD63.getOpenFileName, os.environ.pop("AV_LLM_MODEL", None)
            far_ = os.path.join(_tf63.mkdtemp(), "別的硬碟", "Qwen3.5-9B-Q4_K_M.gguf")
            os.makedirs(os.path.dirname(far_))
            try:
                for head_, ok_ in ((b"abcd", False), (b"GGUF", True)):
                    open(far_, "wb").write(head_ + bytes(64))
                    w.cfg.brain = ""
                    _FD63.getOpenFileName = staticmethod(lambda *a, **k: (far_, ""))
                    p_.pick_model()
                    if (w.cfg.brain == os.path.normpath(far_)) != ok_:
                        bad.append(f"pick model {ok_}")
                if _j63.loads(w.qs.value("settings")).get("brain") != os.path.normpath(far_) or _L63.find_model(w.cfg.brain) != os.path.normpath(far_):
                    bad.append("model place not kept")
                os.remove(far_)
                fake_, w.ai.problem, eng7_, _L63.find_engine = w.ai.problem, prob_, _L63.find_engine, lambda: "x"
                p_.refresh()
                w.ai.problem, _L63.find_engine = fake_, eng7_
                if p_.state.text() != "找不到模型檔" or "別的硬碟" not in p_.path_lab.text().replace("\u200b", ""):
                    bad.append("missing model " + p_.state.text() + p_.path_lab.text())
            finally:
                w.cfg.brain, _FD63.getOpenFileName = brain_, get_
                w.qs.setValue("settings", w.settings_json())
                if env63_ is not None:
                    os.environ["AV_LLM_MODEL"] = env63_
            # 照片「完整顯示」（旁邊留黑）又有轉場：顯示卡和一般算法要一樣（v6.1 黑邊會出現灰色殘影）
            from .engine import Engine as _E63
            old_gl = os.environ.get("AV_GL")
            os.environ["AV_GL"] = "1"
            try:
                for tn_ in ("淡入淡出", "左滑入", "向左推", "直向百葉窗"):
                    q63 = _P63.new("16:9")
                    m63 = q63.main_track().id
                    q63.clips += [_C63("photo", m63, 0, 5.0, ph[0], src_len=5.0), _C63("photo", m63, 5.0, 5.0, dark, src_len=5.0, trans=tn_, trans_dur=1.0)]
                    for c_ in q63.clips:
                        c_.fit, c_.scale = "完整顯示", 0.8
                    ea_, eb_ = _E63(q63, 480, 270, 30), _E63(q63, 480, 270, 30)
                    if eb_.enable_gl():
                        d_ = max(float(abs(ea_.frame(t).astype(int) - eb_.frame(t).astype(int)).mean()) for t in (5.2, 5.5, 5.8))
                        if d_ > 2.5 or eb_.gl_failed:
                            bad.append(f"gl letterbox {tn_} {d_:.1f}")
                    ea_.close()
                    eb_.close()
            finally:
                os.environ.pop("AV_GL", None) if old_gl is None else os.environ.__setitem__("AV_GL", old_gl)
            # 背景工作在問上網、主視窗同時也要用：不可以互等到凍住；縮圖缺模型不跳出來問
            import threading as _th63
            from . import netgate as _N63
            seen_, ok0_ = [], dict(_N63._ok)
            _N63._ok.clear()

            def conf63(t, *a):
                try:
                    _N63.check("model")
                    seen_.append("沒擋")
                except _N63.Busy:
                    seen_.append("先不連")
                return False
            w.confirm = conf63

            def bg63():
                try:
                    _N63.check("model")
                except _N63.Refused:
                    seen_.append("不要")
            th_ = _th63.Thread(target=bg63, daemon=True)
            th_.start()
            wait(lambda: not th_.is_alive(), 10)
            if seen_ != ["先不連", "不要"]:
                bad.append(f"net ask {seen_}")
            _N63._ok.update(ok0_)
            w.confirm = lambda *a, **k: True
            if r_({"ask": "聊天", "do": [{"f": "一鍵 AI 修圖"}]}, "謝謝你")[0]:
                bad.append("thanks → edit")
            for q_, d_, x_ in (("後面怎麼沒聲音了", ["AI 補光", "歌長配影片"], ["歌長配影片"]), ("第二張上面寫開場", ["加標題", "語音轉字幕"], ["加標題"]),
                              ("轉場跟音樂都要", ["AI 配轉場", "產生配樂"], ["AI 配轉場", "產生配樂"]), ("給人看的，要完整", ["產生配樂", "AI 配轉場"], ["產生配樂", "AI 配轉場"])):
                g_ = [c.fn.name for c in r_({"ask": "指定", "do": [{"f": n, "t": "開場"} if n == "加標題" else {"f": n} for n in d_]}, q_)[0]]
                if g_ != x_:
                    bad.append(f"extra work: {q_} {g_}")     # 沒請它做的不要順手多做
            for q_, x_ in (("這是要給阿嬤八十歲生日看的", "阿嬤"), ("這支是公司尾牙要放的，要熱鬧一點", "尾牙"), ("把它傳給我女兒", ""), ("有小狗的那張放最前面", ""), ("給點意見", "")):
                if (x_ not in _S.purpose(q_)) if x_ else _S.purpose(q_):
                    bad.append(f"purpose {q_} {_S.purpose(q_)}")
            if r_({"ask": "指定", "do": [{"f": "AI 健檢"}], "no": "目前無法把鳥換成恐龍"}, "鳥換成恐龍")[0]:
                bad.append("can't → other work")
            if [c.fn.name for c in r_({"ask": "聊天", "do": [], "no": "可以按「匯出」"}, "我都弄好了怎麼存")[0]] != ["匯出"]:
                bad.append("how to save")
            if [c.fn.name for c in r_({"ask": "指定", "do": [{"f": "改成幾秒", "who": [1], "n": 8}]}, "第一張多看一下")[0]] != ["放久一點"]:
                bad.append("made-up seconds")
            if r_({"ask": "請你看", "do": [], "no": "沒有太暗的"}, "這幾張有哪張太暗嗎") != ([], "沒有太暗的", False):
                bad.append("question → work")
            r_({"ask": "聊天", "do": [], "no": "好", "goal": "給阿嬤過生日"}, "這是要給阿嬤過生日的")
            w.checkpoint()
            w.p.clips[1].dur = 4.0
            w.after_edit()
            w.undo()
            if w.mind.goal != "給阿嬤過生日" or _P63.from_json(w.p.to_json()).goal != "給阿嬤過生日":
                bad.append(f"goal {w.mind.goal}")
            r_({"ask": "聊天", "do": [], "goal": "公司尾牙"}, "很好看")
            if w.mind.goal != "給阿嬤過生日":
                bad.append("made-up goal")
            t_ = _S.user_text(w, "你好", "", v_)
            if "阿嬤過生日" not in t_ or os.path.dirname(ph[0]) in t_ or len(t_) > 1500:
                bad.append(f"text {len(t_)}")
            # 看到一半又改了影片：不會用到舊的
            w.p_rev += 1
            if w.watch.fresh() is not None:
                bad.append("stale view")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-1500:])
        finally:
            w.ai.ask, w.ai.ready, w.ai.problem, w.confirm, w.cfg.guide = ask_, ready_, prob_, conf_, on_
            w.p, w.hist, w.sel, w.proj_token = saved_, hist_, [x_ for x_ in sel_ if saved_.clip(x_)], tok_
            w.show_right("props")
            w.refresh_all()
        report.append(f"v63 bad={bad}")
        if bad:
            report.append("FAIL v63")

    def s_v61():
        """v6.1 首頁：九格示範影片真的在播、離開就停；每一格都真的按下去，看有沒有帶到、做到。"""
        import copy as _c61, glob as _g61, shutil, tempfile, time as _t61
        from PySide6.QtGui import QFont, QFontMetrics
        from PySide6.QtWidgets import QFileDialog as _QF
        from . import startpage as _sp
        bad = []
        saved_, hist_, sel_, tok_ = w.p, _c61.copy(w.hist), list(w.sel), w.proj_token
        rec_, conf_, ens_, sub_ = w.qs.value("recent", "[]"), w.confirm, w.ensure_model, w.ai_subtitles
        q1, q2, mdir_ = _QF.getOpenFileNames, _QF.getExistingDirectory, w.qs.value("media_dir", "")
        made = []
        try:
            w.confirm = lambda *a, **k: True
            here = os.path.join(os.path.dirname(__file__), "..", "data", "demo_photos")
            if not os.path.isdir(here):
                from .ai_local import data_file
                here = data_file("demo_photos")
            ph = [os.path.abspath(f) for f in sorted(_g61.glob(os.path.join(here, "*.jpg")))[:7]]
            folder = tempfile.mkdtemp()
            for f in ph[:4]:
                shutil.copy(f, folder)
            w.show_start_page()
            pg = w.start_page
            pg.pics.clear()
            pg.load()
            seen = {k: set() for k in pg.cards}
            lit = {k: set() for k in pg.cards}
            t0 = _t61.time()
            longest = max(pg.steps[k]["dur"] for k in pg.cards)
            while _t61.time() - t0 < 40 and not (all(len(lit[k]) == 3 for k in lit) and _t61.time() - t0 > longest):
                app.processEvents()
                _t61.sleep(0.01)
                for k, c in pg.cards.items():
                    if c.frames:
                        seen[k].add(round(c.t, 2))
                        lit[k].add(c.step())
            for k in seen:
                if len(seen[k]) < 12:
                    bad.append(f"not playing {k} {len(seen[k])}")
                if len(lit[k]) != 3:
                    bad.append(f"steps {k} {lit[k]}")
            report.append(f"v61 frames={ {k: len(v) for k, v in seen.items()} } in {_t61.time() - t0:.1f}s")
            shot("61_home")()
            if w.p.clips and (not pg.rows or pg.rows[0].img is None):
                bad.append("recent picture")
            if w.b_export.isVisible() or w.b_layout.isVisible():
                bad.append("edit buttons on home")
            # 版面：不重疊、不超出、字放得下
            cs = list(pg.cards.values()) + pg.rows
            for i_, a_ in enumerate(cs):
                if a_.geometry().right() > pg.body.width():
                    bad.append("card outside")
                for b_ in cs[i_ + 1:]:
                    if a_.geometry().intersects(b_.geometry()):
                        bad.append("cards overlap")
            for c in pg.cards.values():
                f_ = QFont(c.font())
                f_.setPointSizeF(f_.pointSizeF() * 0.96)
                f_.setBold(True)
                if QFontMetrics(f_).horizontalAdvance(" › ".join(c.steps)) + 40 > c.width():
                    bad.append("step text cut " + c.key)
            # 我的影片
            pg.nav["films"].click()
            app.processEvents()
            if pg.views.currentIndex() != 1 or len(pg.all_rows) < 1 or pg.reel.on:
                bad.append("films page")
            shot("61_films")()
            pg.nav["home"].click()
            # 取消選檔：留在首頁、什麼都沒變
            _QF.getOpenFileNames = staticmethod(lambda *a, **k: ([], ""))
            _QF.getExistingDirectory = staticmethod(lambda *a, **k: "")
            before = w.p
            for c in pg.cards.values():
                c.click()
                if not w.start_page_open() or w.p is not before:
                    bad.append("cancel " + c.key)
            _QF.getOpenFileNames = staticmethod(lambda *a, **k: (list(ph), ""))
            _QF.getExistingDirectory = staticmethod(lambda *a, **k: folder)
            called = []
            w.ensure_model = lambda name, then, label: (called.append(name), then())
            w.ai_subtitles = lambda: called.append("subs")

            def wait(ok, secs=40):
                e_ = _t61.time() + secs
                while _t61.time() < e_ and not ok():
                    app.processEvents()
                    _t61.sleep(0.02)
                return ok()
            for k, c in pg.cards.items():
                w.show_start_page()
                app.processEvents()
                c.click()
                app.processEvents()
                made += json.loads(w.qs.value("recent", "[]") or "[]")
                if w.start_page_open() or not w.b_export.isVisible():
                    bad.append("not opened " + k)
                n_ = len([x for x in w.p.clips if x.kind == "photo"])
                if k in ("photos", "mv"):
                    f_ = w.wizard_panel.form.form
                    if w.right_mode != "wizard" or f_["folder"] != folder or (f_["kind"] == "歌詞 MV") != (k == "mv"):
                        bad.append(f"wizard {k} {f_['kind']}")
                    if not wait(lambda: not w.jobs.busy()):
                        bad.append("scan " + k)
                elif k in ("hot", "vertical", "greet"):
                    hp_, dv_ = w.demo_view.hot_panel, w.demo_view
                    if w.center_stack.currentIndex() != 2 or dv_.kind != "hotmy" or sum(1 for x in hp_.slots if x) != len(ph):
                        bad.append(f"template {k} {dv_.kind} {hp_.slots}")
                    if (w.p.ratio == "9:16") != (k == "vertical"):
                        bad.append(f"ratio {k} {w.p.ratio}")
                    if not wait(lambda: len(dv_.frames) > 3):
                        bad.append("preview " + k)
                    if (dv_.frames[0].height() > dv_.frames[0].width()) != (k == "vertical"):
                        bad.append("preview ratio " + k)
                    if k == "hot":                       # 換別款：還是看自己的照片
                        w.show_demo("hot", "九宮格卡點")
                        if dv_.kind != "hotmy" or not dv_.name.startswith("九宮格卡點"):
                            bad.append(f"switch template {dv_.kind} {dv_.name}")
                        wait(lambda: len(dv_.frames) > 12)
                    shot("61_go_" + k)()
                elif n_ != len(ph):
                    bad.append(f"clips {k} {n_}")
                if k == "photo3d" and ("midas" not in called or not all(x.photo3d != "無" for x in w.p.clips if x.kind == "photo")):
                    bad.append("photo3d")
                if k == "subs" and "subs" not in called:
                    bad.append("subs")
                if k == "fix":
                    wait(lambda: not w.jobs.busy())
                    report.append(f"v61 fix: {w.status.text()[:60]}")
                if k in ("photo3d", "fix", "edit"):
                    shot("61_go_" + k)()
            # 真的按「做成影片」：直式、時間軸有東西、放大的預覽還原
            w.show_start_page()
            pg.cards["vertical"].click()
            v0_ = w._vs_saved
            w._music_asked = True
            from PySide6.QtWidgets import QInputDialog as _QI
            gt_ = _QI.getText
            _QI.getText = staticmethod(lambda *a, **k: ("測試", True))
            try:
                w.demo_view.hot_panel.make()
                if not wait(lambda: len(w.p.clips) > 5 and not w.jobs.busy(), 90):
                    bad.append("make film")
            finally:
                _QI.getText = gt_
            if w.p.ratio != "9:16" or w._vs_saved or w.center_stack.currentIndex() != 0:
                bad.append(f"after make {w.p.ratio} {w._vs_saved} {v0_} {w.center_stack.currentIndex()}")
            shot("61_made")()
            w.show_start_page()
            pg.nav["tpl"].click()
            if w.start_page_open():
                bad.append("nav templates")
            w.show_start_page()
            pg.nav["tips"].click()
            if w.start_page_open() or w.library.stack.currentWidget() is not w.guide.card:
                bad.append("nav tips")
            app.processEvents()
            _t61.sleep(0.6)
            f0 = [c.frames for c in pg.cards.values()]
            wait(lambda: False, 0.6)
            if [c.frames for c in pg.cards.values()] != f0:
                bad.append("still playing after leaving")
        except Exception:
            bad.append("exception " + traceback.format_exc()[-1200:])
        finally:
            _QF.getOpenFileNames, _QF.getExistingDirectory = q1, q2
            w.confirm, w.ensure_model, w.ai_subtitles = conf_, ens_, sub_
            keep_ = set(json.loads(rec_ or "[]"))
            for f_ in set(made) - keep_:
                try:
                    os.remove(f_)
                except OSError:
                    pass
            w.qs.setValue("recent", rec_)
            w.qs.setValue("media_dir", mdir_)
            w.close_demo()
            w.close_start_page()
            w.p, w.hist, w.sel, w.proj_token = saved_, hist_, [x_ for x_ in sel_ if saved_.clip(x_)], tok_
            w.show_right("props")
            w.library.show_page("素材")
            w.refresh_all()
        report.append(f"v61 bad={bad}")
        if bad:
            report.append("FAIL v61")

    def s_v58():
        """v5.8：歌詞 MV 可以放影片、匯出後自動寫 YouTube 說明（章節、歌詞、出處、標籤）和封面。"""
        bad, res = [], []
        try:
            import glob as _g58, os as _os58, tempfile as _tf58, shutil as _sh58
            from . import lyricmv as _lm58, ytext as _yt58
            d58 = _tf58.mkdtemp()
            ph = sorted(_g58.glob(_os58.path.join(_os58.path.dirname(__file__), "..", "data", "demo_photos", "*.jpg")))[:6]
            for f in ph:
                _sh58.copy(f, d58)
            ph = sorted(_g58.glob(_os58.path.join(d58, "*.jpg")))
            vids = [m for m in w.p.media if m.lower().endswith((".mp4", ".mov"))][:1]
            song = next((m for m in w.p.media if m.lower().endswith((".mp3", ".wav", ".m4a"))), None)
            with open(_os58.path.join(d58, "出處紀錄.csv"), "w", encoding="utf-8-sig") as f:
                f.write("檔名,標題,來源,授權,攝影／出處,出處網址\na.jpg,A,Unsplash,免費可用,王小明,https://x\nb.jpg,B,Unsplash,免費可用,Lee,https://y\n")
            if ph and song:
                lines = [f"第{i + 1}句歌詞，在這裡" for i in range(24)] + ["副歌重複的句子"] * 3
                sync, t = [], 4.0
                for l in lines:
                    sync.append({"t0": t, "t1": t + 3.0, "chars": [[t + k * 0.2, t + k * 0.2 + 0.18] for k in range(len(l))]})
                    t += 3.6
                total = t + 4
                media = ph + vids
                p58 = _lm58.build(media, song, lines, sync, total, "16:9", "測試之歌", info={})
                vc = [c for c in p58.clips if c.kind == "video"]
                res.append(f"clips={len(p58.clips)} video={len(vc)}")
                if vids and (not vc or not vc[0].mute):
                    bad.append("video")
                if not _yt58.is_lyric_mv(p58) or not _yt58.is_lyric_mv(p58.copy()):
                    bad.append("made_by")
                txt = _yt58.build_text(p58)
                chap = _yt58.chapters(p58)
                res.append(f"chap={len(chap)}")
                if len(chap) < 3 or chap[0][0] != 0 or any(b0[0] - a0[0] < 10 for a0, b0 in zip(chap, chap[1:])):
                    bad.append(f"chapters {chap[:4]}")
                for need in ("【標題】", "測試之歌", "歌詞：", "第1句歌詞", "王小明", "Unsplash", "#測試之歌", "00:00"):
                    if need not in txt:
                        bad.append("text " + need)
                vp = _os58.path.join(d58, "測試之歌.mp4")
                open(vp, "wb").close()
                files = _yt58.write_extras(p58, vp)
                res.append("files=" + ",".join(_os58.path.basename(f) for f in files))
                if not any(f.endswith("_YouTube說明.txt") for f in files) or not any(f.endswith("_封面.jpg") for f in files):
                    bad.append("extras")
            _sh58.rmtree(d58, ignore_errors=True)
        except Exception:
            bad.append("exception " + traceback.format_exc()[-600:])
        report.append("v58 " + " ".join(res) + f" bad={bad}")
        if bad:
            report.append("FAIL v58")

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
            (15100, shot("17_templates")), (15300, s_v3_test), (15400, s_ui_buttons), (15500, s_v5_ui), (15550, s_v5_edit), (15600, s_v2_ai), (15800, s_v2_pack), (15900, s_v21_song), (15910, s_v3), (15915, s_v31), (15916, s_v32), (15917, shot("28_hot")), (15918, s_v33), (15919, s_v34), (15920, s_v36), (15921, shot("29_keyframes")), (15922, s_v371), (15923, s_v40), (15924, s_v311), (15925, s_v312), (15926, s_v313), (15927, s_v314), (15928, s_v315), (15929, s_v316), (15929, s_v317), (15929, s_v3172), (15929, s_v3173), (15929, s_v3174), (15929, s_v318), (15929, s_v319), (15929, s_v320), (15929, s_v321), (15929, s_v322), (15929, s_v323), (15929, s_v324), (15929, s_v325), (15929, s_v326), (15929, s_v327), (15929, s_v328), (15929, s_v329), (15929, s_v330), (15929, s_v331), (15929, s_v332), (15929, s_v333), (15929, s_v334), (15929, s_v335), (15929, s_v336), (15929, s_v337), (15929, s_v338), (15929, s_v339), (15929, s_v340), (15929, s_v341), (15929, s_v342), (15929, s_v343), (15929, s_v344), (15929, s_v345), (15929, s_v346), (15929, s_v347), (15929, s_v348), (15929, s_v349), (15929, s_v350), (15929, s_v351), (15929, s_v352), (15929, s_v353), (15929, s_v354), (15929, s_v355), (15929, s_v356), (15929, s_v357), (15929, s_v358), (15929, s_v359), (15929, s_v360), (15929, s_v361), (15929, s_v362), (15929, s_v363), (15929, s_v364), (15929, s_v365), (15929, s_v366), (15929, s_v367), (15929, s_v368), (15929, s_v369), (15929, s_v370), (15929, s_v3_71), (15929, s_v372), (15929, s_v373), (15929, s_v374), (15929, s_v375), (15929, s_v376), (15929, s_v378), (15929, s_v379), (15929, s_v377), (15929, s_v380), (15929, s_v381), (15929, s_v382), (15929, s_v383), (15929, s_v384), (15929, s_v385), (15929, s_v386), (15929, s_v387), (15929, s_v388), (15929, s_v389), (15929, s_v390), (15929, s_v392), (15929, s_v393), (15929, s_v394), (15929, s_v395), (15929, s_v396), (15929, s_v397), (15929, s_v3101), (15929, s_v41), (15929, s_v41b), (15929, s_v42), (15929, s_v43), (15929, s_v44), (15929, s_v45), (15929, s_v46), (15929, s_v47), (15929, s_v48), (15929, s_v49), (15929, s_v410), (15929, s_v411), (15929, s_v412), (15929, s_v413), (15929, s_v414), (15929, s_v415), (15929, s_v416), (15929, s_v417), (15929, s_v418), (15929, s_v419), (15929, s_v420), (15929, s_v421), (15929, s_v52), (15929, s_v53), (15929, s_v54), (15929, s_v55), (15929, s_v56), (15929, s_v57), (15929, s_v58), (15929, s_v59), (15929, s_v59b), (15929, s_v59c), (15929, s_v59d), (15929, s_v59e), (15929, s_v59f), (15929, s_v61), (15929, s_v62), (15929, s_v63), (15929, s_v422), (15929, s_v422b), (15920, s_lib("音樂")), (15950, shot("27_music")), (16000, shot("18_v3_timeline")),
            (16200, s_lib("音效")), (16700, shot("19_sfx")), (16900, s_lib("字卡")), (19000, shot("20_cards")),
            (19200, s_lib("元素")), (21600, shot("21_elements")), (21800, s_lib("範本")), (22300, shot("22_templates")),
            (22500, s_lib("濾鏡")), (23200, shot("23_filters")),
            (23400, s_subs), (24000, shot("24_subs")), (24200, s_subs_ops), (24800, shot("25_subs_ops")),
            (25000, s_v4_test), (27000, shot("26_quick_film")),
            (27200, s_export_test), (27400, s_ai_test), (27600, s_v3_ai), (27800, finish)]
    # 一步一步照順序做（前一步做完才排下一步，長時間的步驟不會讓後面的順序亂掉）
    seq = list(plan)
    only_ = os.environ.get("AV_ONLY", "").strip()        # 開發用：只跑指定的檢查（逗號分隔函式名），例 AV_ONLY=s_v41
    if only_:
        want_ = set(x.strip() for x in only_.split(","))
        seq = [plan[0]] + [x for x in plan[1:-1] if getattr(x[1], "__name__", "") in want_] + [plan[-1]]

    def run_next(i=0, prev_ms=0):
        if i >= len(seq):
            return
        ms, fn = seq[i]

        def go():
            step(fn)()
            run_next(i + 1, ms)
        QTimer.singleShot(max(0, ms - prev_ms), go)
    run_next()
