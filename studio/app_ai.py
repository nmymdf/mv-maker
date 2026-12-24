"""主視窗的 AI 動作。"""
from __future__ import annotations

import copy
import os
import random

from PySide6.QtWidgets import QFileDialog, QMessageBox

from mvmaker.core import parse_lyrics_text, AUDIO_EXT
from mvmaker.media import probe

from . import proxy
from .library import media_kind
from .model import Project, Clip, Marker, split_clip, ripple_delete, new_id
from .text import TEXT_STYLES


class AIActions:
    # ---------------------------------------------------------------- 共用
    def _song_clip(self) -> Clip | None:
        c = self.primary_clip()
        if c and c.kind == "audio":
            return c
        mus = [c for c in self.p.clips if c.kind == "audio"]
        return max(mus, key=lambda c: c.dur) if mus else None

    def _subtitle_lines(self):
        tr = self.p.subtitle_track()
        return sorted([c for c in self.p.clips if c.kind == "text" and c.track == tr.id], key=lambda c: c.start)

    def _need(self, cond, msg):
        if not cond:
            self.say(msg, "warn")
        return cond

    # ---------------------------------------------------------------- 歌詞自動對時間
    def ai_lyrics(self):
        if self.offer_cuda(self.ai_lyrics):
            return
        song = self._song_clip()
        if not self._need(song, "先把歌曲加到音樂軌"):
            return
        lines = self._subtitle_lines()
        if not lines:
            path, _ = QFileDialog.getOpenFileName(self, "選歌詞檔（txt 或 lrc）", self._start_dir(), "歌詞 (*.txt *.lrc)")
            if not path:
                return
            from .app_actions import read_text
            texts = [l.text for l in parse_lyrics_text(read_text(path)) if l.text.strip()]
        else:
            texts = [c.text.replace("\n", " ") for c in lines]
        if not texts:
            return
        model = {"快速（base）": "base", "標準（small）": "small", "準確（medium）": "medium"}.get(self.cfg.whisper, "small")
        path = song.path

        def job(progress, cancelled, log):
            from .ai_local import auto_lyrics
            return auto_lyrics(path, texts, model, True, progress, cancelled, log, chars=True)

        def done(times):
            ends, res = None, None
            if isinstance(times, tuple) and len(times) == 3:
                times, ends, res = times
            elif isinstance(times, tuple):
                times, ends = times
            self.checkpoint()
            tr = self.p.subtitle_track()
            self.p.clips = [c for c in self.p.clips if not (c.kind == "text" and c.track == tr.id)]
            base = song.start - song.src_in / max(0.01, song.speed)
            ts = [(t if t is not None else None) for t in times]
            style = lines[0] if lines else None
            for i, (txt, t) in enumerate(zip(texts, ts)):
                if t is None:
                    continue
                st = base + t / song.speed
                nxt = next((x for x in ts[i + 1:] if x is not None), None)
                end = base + nxt / song.speed if nxt is not None else st + 5
                if ends and ends[i] is not None:
                    end = min(end, base + ends[i] / song.speed)      # 唱完就收，間奏不掛字
                c = Clip("text", tr.id, round(st, 2), round(max(0.5, min(end - st, 9.0) - 0.05), 2), text=txt,
                         y=0.36, font_size=64, text_in="淡入", text_out="淡出")
                if style:
                    for k in ("font", "font_size", "color", "stroke_color", "stroke_w", "shadow", "box", "box_color",
                              "box_opacity", "bold", "glow", "y", "text_in", "text_out", "text_style"):
                        setattr(c, k, getattr(style, k))
                else:
                    for k, v in TEXT_STYLES["經典白字"].items():
                        setattr(c, k, v)
                if res and i < len(res) and res[i]:
                    # 有逐字時間：唱到哪個字就填色（卡拉OK）
                    marks = []
                    for k, (ch, (ca, cb)) in enumerate(zip(txt, res[i]["chars"])):
                        marks.append([round(max(0.0, base + ca / song.speed - st), 3), k + 1])
                    c.words = marks
                    c.text_in = "卡拉OK填色"
                self.p.clips.append(c)
            self.after_edit(audio=False)
            n = sum(1 for t in ts if t is not None)
            self.say(f"歌詞對好時間了（{n}/{len(texts)} 句）。播放看看，有偏差可以直接拖字幕。", "ok")

        self.jobs.run("歌詞自動對時間", job, on_done=done)
        self.say("歌詞自動對時間：先分離人聲，再聽歌詞（第一次要下載模型，請稍候）")

    # ---------------------------------------------------------------- 語音轉字幕
    def ai_subtitles(self):
        if self.offer_cuda(self.ai_subtitles):
            return
        c = self.primary_clip()
        if not (c and c.has_audio()):
            cand = [x for x in self.p.clips if x.kind == "video" and probe(x.path)["has_audio"] and not x.mute]
            cand += [x for x in self.p.clips if x.kind == "audio"]
            c = cand[0] if cand else None
        if not self._need(c, "先選一段有人說話的影片或聲音"):
            return
        cc = copy.deepcopy(c)
        model = {"快速（base）": "base", "標準（small）": "small", "準確（medium）": "medium"}.get(self.cfg.whisper, "small")

        def job(progress, cancelled, log):
            from .ai_local import transcribe
            from mvmaker.media import run, tool
            wav = proxy.key_path(("seg", cc.path, cc.src_in, cc.dur, cc.speed), ".wav")
            if not os.path.exists(wav):
                run([tool("ffmpeg"), "-y", "-v", "error", "-ss", f"{cc.src_in:.3f}", "-t", f"{cc.src_span():.3f}",
                     "-i", cc.path, "-vn", "-ac", "1", "-ar", "16000", wav], capture_output=True)
            return transcribe(wav, None, model, words=True, progress=progress, cancelled=cancelled, log=log)

        def done(segs):
            self.checkpoint()
            tr = self.p.subtitle_track()
            n = 0
            from .subs import split_long
            tall = self.p.ratio in ("9:16", "3:4")
            mc = 11 if tall else 16                      # 一行最多幾個字（直式比較窄）
            for s in split_long(segs, mc):
                st = cc.start + s["start"] / cc.speed
                en = cc.start + s["end"] / cc.speed
                if not s["text"]:
                    continue
                lines = _wrap_sub(s["text"], mc)
                cl = Clip("text", tr.id, round(st, 2), round(max(0.4, en - st), 2), text="\n".join(lines),
                          y=0.38, font_size=56, text_in="淡入", text_out="淡出")
                for k, v in TEXT_STYLES["經典白字"].items():
                    setattr(cl, k, v)
                # v3.13：大字、黑邊清楚；兩行往上一點；直式避開抖音／Reels 下面的按鈕
                cl.font_size = 86 if not tall else 80
                cl.stroke_w = max(getattr(cl, "stroke_w", 0.0) or 0.0, 0.09)
                cl.y = (0.31 if len(lines) > 1 else 0.36) - (0.07 if tall else 0.0)
                cl.words = [[round(t / cc.speed, 3), k] for t, k in _word_marks(s, cl.text)]
                if not self.p.free_at(tr.id, cl.start, cl.dur):
                    cl.track = self.p.find_free_track("text", cl.start, cl.dur).id
                self.p.clips.append(cl)
                n += 1
            self.after_edit(audio=False)
            self.say(f"產生 {n} 句字幕。點字幕可以改字。", "ok")

        self.jobs.run("語音自動產生字幕", job, on_done=done)

    # ---------------------------------------------------------------- 人聲分離
    def ai_separate(self):
        c = self.primary_clip()
        if not (c and c.has_audio()):
            c = self._song_clip()
        if not self._need(c, "先選要分離的歌曲"):
            return
        cc = copy.deepcopy(c)

        def job(progress, cancelled, log):
            from .ai_local import separate_vocals
            return separate_vocals(cc.path, progress, cancelled, log)

        def done(res):
            voc, ins = res
            self.checkpoint()
            orig = self.p.clip(cc.id)
            new = []
            for path, name in ((ins, "伴奏"), (voc, "人聲")):
                tr = self.p.find_free_track("audio", cc.start, cc.dur)
                n = Clip("audio", tr.id, cc.start, cc.dur, path, name=f"{name}：{os.path.basename(cc.path)}",
                         src_in=cc.src_in, src_len=probe(path)["duration"], speed=cc.speed, volume=cc.volume)
                self.p.clips.append(n)
                new.append(n.id)
                if path not in self.p.media:
                    self.p.media.append(path)
            if orig:
                orig.mute = True
            self.library.refresh_media()
            self.select(new)
            self.after_edit()
            self.say("已分成「伴奏」和「人聲」兩軌，原本的片段改成靜音。只要伴奏（卡拉OK）就把人聲那軌刪掉。", "ok")

        self.jobs.run("人聲 / 伴奏分離", job, on_done=done)

    # ---------------------------------------------------------------- 靜音段落
    def ai_silence(self):
        cs = [c for c in self.selected_clips() if c.has_audio()]
        if not self._need(cs, "先選要處理的影片或聲音片段"):
            return
        items = [copy.deepcopy(c) for c in cs]

        def job(progress, cancelled, log):
            from .ai_local import detect_silence
            out = {}
            for i, c in enumerate(items):
                out[c.id] = detect_silence(c.path, c.src_in, c.src_span())
                progress((i + 1) / len(items))
            return out

        def done(res):
            self.checkpoint()
            removed = 0.0
            for cid, sil in res.items():
                c = self.p.clip(cid)
                if not c or not sil:
                    continue
                cuts = []
                for a, b in sil:
                    a2, b2 = c.start + (a + 0.15) / c.speed, c.start + (b - 0.15) / c.speed
                    if b2 - a2 > 0.3:
                        cuts.append((a2, b2))
                for a, b in reversed(cuts):
                    cur = next((x for x in self.p.clips if x.track == c.track and x.start <= a < x.end), None)
                    if not cur:
                        continue
                    r = split_clip(self.p, cur, a)
                    if not r:
                        continue
                    r2 = split_clip(self.p, r, min(b, r.end - 0.06))
                    ripple_delete(self.p, {r.id})
                    removed += b - a
            self.after_edit()
            self.say(f"刪掉安靜的段落，共縮短 {removed:.1f} 秒", "ok")

        self.jobs.run("刪除沒聲音的段落", job, on_done=done)

    # ---------------------------------------------------------------- v3.12：去掉晃動／模糊的段落
    def ai_cut_bad(self):
        """選取的影片（沒選就是主軌全部影片）找出手震、糊掉、太暗的地方，剪掉並把後面接上來。"""
        cs = [c for c in self.selected_clips() if c.kind == "video"] or \
             [c for c in self.p.clips if c.kind == "video" and c.track == self.p.main_track().id]
        cs = [c for c in cs if not c.reverse and not c.speed_curve]
        if not self._need(cs, "先選要處理的影片（倒轉、變速曲線的片段不處理）"):
            return
        items = [copy.deepcopy(c) for c in cs]

        def job(progress, cancelled, log):
            from mvmaker.autopick import bad_ranges
            out = {}
            for i, c in enumerate(items):
                if cancelled():
                    break
                log(f"看哪裡晃、哪裡糊：{os.path.basename(c.path)}")
                out[c.id] = bad_ranges(c.path, c.src_in, c.src_in + c.src_span(), cancelled=cancelled,
                                       progress=lambda f, i=i: progress((i + f) / len(items)))
                progress((i + 1) / len(items))
            return out

        def done(res):
            n, removed = self.cut_source_ranges(res)
            if not n:
                self.say("沒有找到明顯晃動、模糊或太暗的段落", "ok")
                return
            self.say(f"剪掉 {n} 段晃動 / 模糊 / 太暗的地方，共縮短 {removed:.1f} 秒（不滿意按 Ctrl+Z 復原）", "ok")

        self.jobs.run("去掉晃動、模糊的段落", job, on_done=done)

    def cut_source_ranges(self, res: dict) -> tuple[int, float]:
        """res = {片段 id: [(來源開始, 來源結束, …)]} → 在時間軸上剪掉這些來源時間（波紋刪除）。"""
        self.checkpoint()
        n, removed = 0, 0.0
        for cid, rngs in res.items():
            c = self.p.clip(cid)
            if not c or not rngs:
                continue
            spd = c.speed or 1.0
            src0, src1 = c.src_in, c.src_in + c.src_span()
            cuts = []
            for r in rngs:
                a, b = max(r[0], src0), min(r[1], src1)
                if b - a < 0.3:
                    continue
                a2, b2 = c.start + (a - src0) / spd, c.start + (b - src0) / spd
                cuts.append((a2, b2))
            # 剪掉之後片段太短（整段都不好）就保留最好的那一點，不整個刪光
            keep = (c.end - c.start) - sum(b - a for a, b in cuts)
            if cuts and keep < 0.8:
                continue
            tr = c.track
            for a, b in reversed(cuts):
                cur = next((x for x in self.p.clips if x.track == tr and x.start - 1e-6 <= a < x.end), None)
                if not cur:
                    continue
                if a - cur.start < 0.05:
                    r1 = cur
                else:
                    r1 = split_clip(self.p, cur, a)
                if not r1:
                    continue
                if b < r1.end - 0.05:
                    split_clip(self.p, r1, b)
                ripple_delete(self.p, {r1.id})
                n += 1
                removed += b - a
        self.after_edit()
        return n, removed

    # ---------------------------------------------------------------- 節拍
    def ai_beats(self):
        song = self._song_clip()
        if not self._need(song, "先把音樂加到音樂軌"):
            return
        cc = copy.deepcopy(song)

        def job(progress, cancelled, log):
            from .ai_local import detect_beats
            return detect_beats(cc.path, cc.src_in, cc.src_span())

        def done(res):
            bpm, beats = res
            if not beats:
                self.say("偵測不到節拍", "warn")
                return
            self.checkpoint()
            tl = [cc.start + (b - cc.src_in) / cc.speed for b in beats]
            self.p.markers = [m for m in self.p.markers if not m.label.startswith("拍")]
            for i, t in enumerate(tl):
                if i % 4 == 0:
                    self.p.markers.append(Marker(round(t, 3), f"拍{i // 4 + 1}", "#5FD3A3"))
            # 主影片軌的片段對齊節拍
            tr = self.p.first_track("video")
            vis = self.p.track_clips(tr.id)
            if vis:
                interval = 60.0 / bpm
                t = tl[0] if tl[0] < 2 else 0.0
                t = max(0.0, t)
                for c in vis:
                    want = c.dur
                    n = max(2, round(want / interval / 2) * 2)      # 偶數拍
                    nd = n * interval
                    if c.kind == "video" and c.src_len:
                        nd = min(nd, (c.src_len - c.src_in) / c.speed)
                    c.start = round(t, 3)
                    c.dur = round(nd, 3)
                    t += nd
            self.after_edit()
            self.say(f"節拍 {bpm:.0f} BPM。已在時間軸標出每小節，影片 1 的片段都對齊拍子了。", "ok")

        self.jobs.run("跟著節拍剪", job, on_done=done)

    # ---------------------------------------------------------------- 調色 / 防手震 / 裁切 / 場景
    def ai_autocolor(self):
        cs = [c for c in self.selected_clips() if c.kind in ("video", "photo")]
        if not self._need(cs, "先選要調色的影片或照片"):
            return
        items = [copy.deepcopy(c) for c in cs]

        def job(progress):
            from .ai_local import auto_color, sample_frames
            from .engine import load_picture
            out = {}
            for i, c in enumerate(items):
                frames = [load_picture(c.path, 600)[:, :, :3]] if c.kind == "photo" else \
                    sample_frames(c.path, c.src_in, c.src_span(), 4)
                out[c.id] = auto_color(frames)
                progress((i + 1) / len(items))
            return out

        def done(res):
            self.checkpoint()
            for cid, prm in res.items():
                c = self.p.clip(cid)
                if c:
                    for k, v in prm.items():
                        setattr(c, k, v)
            self.after_edit(audio=False)
            self.say(f"{len(res)} 個片段自動調色完成（可以在右邊微調）", "ok")

        self.jobs.run("自動調色", job, on_done=done)

    def ai_stabilize(self):
        cs = [c for c in self.selected_clips() if c.kind == "video"]
        if not self._need(cs, "先選要防手震的影片"):
            return
        paths = list(dict.fromkeys(c.path for c in cs))

        def job(progress, cancelled, log):
            out = {}
            for i, p in enumerate(paths):
                log(f"防手震：{os.path.basename(p)}（{i + 1}/{len(paths)}）")
                out[p] = proxy.stabilize(p)
                progress((i + 1) / len(paths))
            return out

        def done(res):
            self.checkpoint()
            for c in self.p.clips:
                if c.kind == "video" and c.path in res:
                    c.stabilized = res[c.path]
            self.after_edit(audio=False)
            self.say("防手震完成", "ok")

        self.jobs.run("防手震", job, on_done=done)

    def ai_reframe(self):
        cs = [c for c in self.selected_clips() if c.kind == "video"]
        if not self._need(cs, "先選要跟著人臉的影片（直式畫面最有用）"):
            return
        items = [copy.deepcopy(c) for c in cs]
        W, H = self.p.size(1080)

        def job(progress):
            from .ai_local import face_track
            from .engine import media_dims
            out = {}
            for i, c in enumerate(items):
                tr = face_track(c.path, c.src_in, c.src_span(), 2.0)
                vw, vh = media_dims(c)
                s = max(W / vw, H / vh) * c.scale
                dw = vw * s
                lim = max(0.0, (dw - W) / 2 / W)
                kfs = []
                for t, fx_, fy in tr:
                    x = -(fx_ - 0.5) * dw / W
                    x = max(-lim, min(lim, x))
                    kfs.append({"t": round(t / c.speed, 2), "x": round(x, 4), "y": c.y, "scale": c.scale,
                                "rotation": c.rotation, "opacity": c.opacity})
                out[c.id] = kfs
                progress((i + 1) / len(items))
            return out

        def done(res):
            self.checkpoint()
            for cid, kfs in res.items():
                c = self.p.clip(cid)
                if c and kfs:
                    c.keyframes = kfs
                    c.fit = "填滿"
            self.after_edit(audio=False)
            self.say("已加上人臉追蹤的移動（關鍵影格），播放看看", "ok")

        self.jobs.run("人臉追蹤裁切", job, on_done=done)

    def ai_scenes(self):
        cs = [c for c in self.selected_clips() if c.kind == "video"]
        if not self._need(cs, "先選要切段的長影片"):
            return
        items = [copy.deepcopy(c) for c in cs]

        def job(progress):
            from .ai_local import detect_scenes
            out = {}
            for i, c in enumerate(items):
                out[c.id] = detect_scenes(c.path, c.src_in, c.src_span())
                progress((i + 1) / len(items))
            return out

        def done(res):
            self.checkpoint()
            n = 0
            for cid, ts in res.items():
                c0 = self.p.clip(cid)
                if not c0:
                    continue
                base = c0.start
                for t in sorted(ts):
                    tt = base + t / c0.speed
                    cur = next((x for x in self.p.clips if x.track == c0.track and x.start + 0.3 < tt < x.end - 0.3), None)
                    if cur and split_clip(self.p, cur, tt):
                        n += 1
            self.after_edit()
            self.say(f"在換場景的地方剪開 {n} 刀", "ok")

        self.jobs.run("場景偵測切段", job, on_done=done)

    def ai_highlights(self):
        cs = [c for c in self.selected_clips() if c.kind == "video"] or \
             [c for c in self.p.clips if c.kind == "video" and c.track == self.p.first_track("video").id]
        if not self._need(cs, "先選長影片（或把影片放到影片 1）"):
            return
        items = [copy.deepcopy(c) for c in cs]

        def job(progress, cancelled, log):
            from mvmaker.autopick import analyze_video, pick_segments
            out = []
            for i, c in enumerate(items):
                log(f"分析：{os.path.basename(c.path)}")
                scored, cuts, dur = analyze_video(c.path, cancelled)
                n = max(1, int(dur // 25) + 1)
                segs = pick_segments(scored, cuts, dur, 5.0, n)
                out.append((c, segs))
                progress((i + 1) / len(items))
            return out

        def done(res):
            self.checkpoint()
            ids = {c.id for c, _ in res}
            tr = res[0][0].track
            t = min(c.start for c, _ in res)
            self.p.clips = [c for c in self.p.clips if c.id not in ids]
            new = []
            for c, segs in res:
                for a, b, sc in segs:
                    n = Clip("video", tr, round(t, 3), round(b - a, 3), c.path, name=c.name, src_in=a,
                             src_len=c.src_len, trans="淡入淡出" if new else "無")
                    self.p.clips.append(n)
                    new.append(n.id)
                    t += b - a
            self.select(new)
            self.after_edit()
            self.say(f"挑出 {len(new)} 段精彩片段", "ok")

        self.jobs.run("智慧挑片段", job, on_done=done)

    # ---------------------------------------------------------------- v0.3：精華短片（長片 → 短片）
    def ai_highlight_reel(self, target=None, vertical=None):
        cs = [c for c in self.selected_clips() if c.kind == "video"] or \
             [c for c in self.p.clips if c.kind == "video"]
        if not self._need(cs, "先把長影片放到時間軸（或選取它）"):
            return
        if target is None:
            from PySide6.QtWidgets import QInputDialog
            opts = ["15 秒", "30 秒", "60 秒", "90 秒", "3 分鐘"]
            sel, ok = QInputDialog.getItem(self, "精華短片", "要剪成多長？", opts, 1, False)
            if not ok:
                return
            target = {"15 秒": 15, "30 秒": 30, "60 秒": 60, "90 秒": 90, "3 分鐘": 180}[sel]
        items = [copy.deepcopy(c) for c in cs]
        total_src = sum(c.src_span() for c in items)

        def job(progress, cancelled, log):
            from .ai_local import highlight_reel
            out = []
            for i, c in enumerate(items):
                log(f"找精彩片段：{os.path.basename(c.path)}")
                share = target * c.src_span() / max(0.1, total_src)
                segs = highlight_reel(c.path, max(3.0, share), c.src_in, c.src_span(),
                                      progress=lambda f, i=i: progress((i + f) / len(items)), cancelled=cancelled)
                out.append((c, segs))
            return out

        def done(res):
            self.checkpoint()
            ids = {c.id for c, _ in res}
            tr = res[0][0].track
            self.p.clips = [c for c in self.p.clips if c.id not in ids]
            t = 0.0
            new = []
            for c, segs in res:
                for a, b in segs:
                    n = Clip("video", tr, round(t, 3), round(b - a, 3), c.path, name=c.name, src_in=a,
                             src_len=c.src_len, trans="淡入淡出" if new else "無", trans_dur=0.4)
                    self.p.clips.append(n)
                    new.append(n.id)
                    t += b - a
            self.select(new)
            self.after_edit()
            self.say(f"剪成 {len(new)} 段、約 {int(t)} 秒的精華短片。要直式可以按上面 9:16，再用「人臉追蹤裁切」。", "ok")

        self.jobs.run("精華短片", job, on_done=done)

    # ---------------------------------------------------------------- 畫質增強
    def ai_enhance(self):
        cs = [c for c in self.selected_clips() if c.kind in ("video", "photo")]
        if not self._need(cs, "先選要增強畫質的照片或影片"):
            return
        items = [copy.deepcopy(c) for c in cs]
        if any(c.kind == "video" for c in items):
            tot = sum(c.src_span() for c in items if c.kind == "video")
            if QMessageBox.question(self, "畫質增強", f"影片要一格一格放大，{int(tot)} 秒的影片大約要算 "
                                    f"{max(1, int(tot * 2))} 分鐘以上。要開始嗎？") != QMessageBox.Yes:
                return

        def job(progress, cancelled, log):
            from .ai_local import enhance_photo, enhance_video
            out = {}
            for i, c in enumerate(items):
                log(f"畫質增強：{os.path.basename(c.path)}（{i + 1}/{len(items)}）")
                if c.kind == "photo":
                    out[c.id] = enhance_photo(c.path)
                else:
                    out[c.id] = enhance_video(c.path, c.src_in, c.src_span(), 1920,
                                              progress=lambda f, i=i: progress((i + f) / len(items)), cancelled=cancelled)
                progress((i + 1) / len(items))
            return out

        def done(res):
            self.checkpoint()
            for cid, path in res.items():
                c = self.p.clip(cid)
                if c:
                    c.enhanced = path
            self.after_edit(audio=False)
            self.say(f"{len(res)} 個片段畫質增強完成", "ok")

        self.jobs.run("畫質增強", job, on_done=done)

    # ---------------------------------------------------------------- 平滑慢動作（光流補影格）
    def ai_smooth_slow(self, cs=None):
        cs = cs or [c for c in self.selected_clips() if c.kind == "video"]
        cs = [c for c in cs if c.speed < 0.99 and not c.speed_curve]
        if not self._need(cs, "先選速度慢於 1 倍的影片（右邊「速度」改成 0.5 之類）"):
            return
        items = [copy.deepcopy(c) for c in cs]

        def job(progress, cancelled, log):
            for i, c in enumerate(items):
                log(f"補影格：{os.path.basename(c.path)}（{i + 1}/{len(items)}）")
                proxy.make_slow(c, int(self.p.fps or 30))
                progress((i + 1) / len(items))
            return [c.id for c in items]

        def done(ids):
            self.checkpoint()
            for cid in ids:
                c = self.p.clip(cid)
                if c:
                    c.smooth_slow = True
            self.after_edit(audio=False)
            self.say("平滑慢動作完成", "ok")

        self.jobs.run("平滑慢動作", job, on_done=done)

    # ---------------------------------------------------------------- 動態追蹤（文字 / 貼圖跟著東西動）
    def ai_motion_track(self):
        sel = self.selected_clips()
        over = [c for c in sel if c.kind in ("text", "photo", "color")]
        vids = [c for c in sel if c.kind == "video"]
        if not vids:
            t = self.playhead
            vids = [c for c in self.p.clips if c.kind == "video" and c.start <= t < c.end]
        if not self._need(over and vids, "同時選「要跟著動的文字或貼圖」和「影片」（按住 Ctrl 點選），"
                                         "並把文字先放在要追蹤的東西上面"):
            return
        o, v = over[0], vids[0]
        W, H = self.p.size(720)
        from .engine import media_dims
        vw, vh = media_dims(v)
        s = max(W / vw, H / vh) * v.scale
        # 追蹤框：疊加物目前位置附近（換算成影片畫面座標）
        cx = 0.5 + (o.x - v.x) * W / (vw * s)
        cy = 0.5 + (o.y - v.y) * H / (vh * s)
        box = (max(0, cx - 0.06), max(0, cy - 0.08), 0.12, 0.16)
        vc, oc = copy.deepcopy(v), copy.deepcopy(o)

        def job(progress, cancelled):
            from .ai_local import motion_track
            t0 = vc.src_in + max(0.0, oc.start - vc.start) * vc.speed
            span = min(oc.dur, vc.end - oc.start) * vc.speed
            return motion_track(vc.path, t0, span, box, 10.0, progress, cancelled)

        def done(tr):
            if not tr:
                self.say("追蹤不到，換一個比較明顯的東西試試", "warn")
                return
            self.checkpoint()
            ox0, oy0 = tr[0][1], tr[0][2]
            kfs = []
            for t, x, y in tr[::2]:
                kfs.append({"t": round(t / vc.speed, 2), "x": round(o.x + (x - ox0) * vw * s / W, 4),
                            "y": round(o.y + (y - oy0) * vh * s / H, 4), "scale": o.scale, "rotation": o.rotation,
                            "opacity": o.opacity, "ease": "線性"})
            o.keyframes = kfs
            self.after_edit(audio=False)
            self.say(f"追蹤完成（{len(kfs)} 個關鍵影格），文字會跟著東西移動", "ok")

        self.jobs.run("動態追蹤", job, on_done=done)

    # ---------------------------------------------------------------- 色彩比對
    def ai_color_match(self):
        cs = [c for c in self.selected_clips() if c.kind in ("video", "photo")]
        if not self._need(cs, "先選要調色的片段"):
            return
        self._match_targets = [c.id for c in cs]
        self.say("現在在時間軸上點「參考片段」（要學它的顏色）", "warn")
        self._pick_ref = True

    def finish_color_match(self, ref: Clip):
        self._pick_ref = False
        ids = getattr(self, "_match_targets", [])
        items = [copy.deepcopy(c) for cid in ids if (c := self.p.clip(cid)) and c.id != ref.id]
        if not items or ref.kind not in ("video", "photo"):
            self.say("參考片段要是影片或照片", "warn")
            return
        rc = copy.deepcopy(ref)

        def frames(c):
            from .ai_local import sample_frames
            from .engine import load_picture
            return [load_picture(c.path, 600)[:, :, :3]] if c.kind == "photo" else sample_frames(c.path, c.src_in, c.src_span(), 4)

        def job(progress):
            from .color import make_match
            rf = frames(rc)
            out = {}
            for i, c in enumerate(items):
                out[c.id] = make_match(frames(c), rf)
                progress((i + 1) / len(items))
            return out

        def done(res):
            self.checkpoint()
            for cid, m in res.items():
                c = self.p.clip(cid)
                if c:
                    c.match = m
            self.after_edit(audio=False)
            self.say(f"{len(res)} 個片段已經配成參考片段的顏色", "ok")

        self.jobs.run("色彩比對", job, on_done=done)

    # ---------------------------------------------------------------- 預覽代理檔
    def make_proxies(self, paths=None, quiet=False):
        from .proxy import needs_preview_proxy, make_preview_proxy, existing, preview_key
        paths = paths or list(dict.fromkeys(c.path for c in self.p.clips if c.kind == "video"))
        todo = [p for p in paths if not existing(preview_key(p)) and needs_preview_proxy(p)]
        if not todo:
            if not quiet:
                self.say("沒有需要做代理檔的大影片（4K 才需要）", "ok")
            return

        def job(progress, cancelled, log):
            for i, p in enumerate(todo):
                log(f"做預覽代理檔：{os.path.basename(p)}（{i + 1}/{len(todo)}）")
                make_preview_proxy(p)
                progress((i + 1) / len(todo))
            return len(todo)

        def done(n):
            self._eng_key = None
            self.render_timer.start()
            self.say(f"{n} 個大影片做好預覽代理檔，預覽會比較順（輸出還是用原檔）", "ok")

        self.jobs.run("預覽代理檔", job, on_done=done)

    # ---------------------------------------------------------------- 文字轉語音
    def ai_tts(self, text, voice):
        text = (text or "").strip()
        if not self._need(text, "先輸入要唸的文字"):
            return
        t0 = self.playhead

        def job():
            from .ai_local import tts
            return tts(text, voice)

        def done(path):
            self.checkpoint()
            d = probe(path)["duration"] or 3
            tr = next((t for t in self.p.tracks if t.kind == "audio" and t.name == "旁白"), None)
            if not tr or not self.p.free_at(tr.id, t0, d):
                tr = self.p.find_free_track("audio", t0, d)
            c = Clip("audio", tr.id, t0, d, path, name="旁白：" + text[:12], src_len=d)
            self.p.clips.append(c)
            self.select([c.id])
            self.after_edit()
            self.say("旁白已加到時間軸（音樂軌會自動降低音量）", "ok")

        self.jobs.run("文字轉語音", job, on_done=done)

    # ---------------------------------------------------------------- 一鍵做 MV
    def ai_mv(self):
        song = self._song_clip()
        song_path = song.path if song else ""
        if not song_path:
            song_path, _ = QFileDialog.getOpenFileName(self, "一鍵做 MV：選歌曲", self._start_dir(),
                                                       "音樂 (" + " ".join("*" + e for e in AUDIO_EXT) + ")")
            if not song_path:
                return
        lines = [c.text.replace("\n", " ") for c in self._subtitle_lines()]
        if not lines:
            lp, _ = QFileDialog.getOpenFileName(self, "選歌詞檔（沒有可以按取消）", os.path.dirname(song_path),
                                                "歌詞 (*.txt *.lrc)")
            if lp:
                from .app_actions import read_text
                ll = parse_lyrics_text(read_text(lp))
                lines = [l.text for l in ll if l.text.strip()]
                lrc_times = [l.time for l in ll if l.text.strip()]
            else:
                lrc_times = []
        else:
            lrc_times = [c.start for c in self._subtitle_lines()]
        media = [m for m in self.p.media if media_kind(m) in ("photo", "video")]
        if not media:
            d = QFileDialog.getExistingDirectory(self, "選照片和影片的資料夾", self._start_dir())
            if not d:
                return
            media = sorted([os.path.join(d, f) for f in os.listdir(d) if media_kind(f) in ("photo", "video")],
                           key=lambda p: (os.path.getmtime(p), p.lower()))
        if not media:
            self.say("沒有照片或影片", "warn")
            return
        if self.p.clips and not self.confirm("一鍵做 MV 會重新排好整條時間軸（現在的內容會被取代，可以按復原找回）。要繼續嗎？"):
            return
        model = {"快速（base）": "base", "標準（small）": "small", "準確（medium）": "medium"}.get(self.cfg.whisper, "small")
        ratio = self.p.ratio
        need_align = bool(lines) and (not lrc_times or any(t is None for t in lrc_times))

        def job(progress, cancelled, log):
            from .ai_local import detect_beats, auto_lyrics
            dur = probe(song_path)["duration"]
            times = list(lrc_times)
            if need_align:
                log("對歌詞時間…")
                try:
                    times = auto_lyrics(song_path, lines, model, True, lambda f: progress(f * 0.6), cancelled, log)
                except Exception as ex:
                    log(f"歌詞對時間失敗，改用平均分配（{ex}）")
                    times = [dur * (0.06 + 0.88 * i / max(1, len(lines))) for i in range(len(lines))]
            log("偵測節拍…")
            bpm, beats = detect_beats(song_path)
            progress(0.7)
            log("挑選畫面…")
            from mvmaker.autopick import analyze_video, pick_segments
            vids = [m for m in media if media_kind(m) == "video"]
            picks = {}
            for i, v in enumerate(vids):
                scored, cuts, vd = analyze_video(v, cancelled)
                picks[v] = pick_segments(scored, cuts, vd, 6.0, max(1, int(vd // 20) + 1)) or [(0, min(vd, 6), 0)]
                progress(0.7 + 0.25 * (i + 1) / max(1, len(vids)))
            return dur, times, bpm, beats, picks

        def done(res):
            dur, times, bpm, beats, picks = res
            self.checkpoint()
            p = Project.new(ratio)
            p.name = os.path.splitext(os.path.basename(song_path))[0]
            p.media = list(dict.fromkeys(self.p.media + media + [song_path]))
            tx = p.tracks[0]
            v1 = next(t for t in p.tracks if t.name == "影片 1")
            mu = next(t for t in p.tracks if t.name == "音樂")
            p.clips.append(Clip("audio", mu.id, 0, dur, song_path, name=os.path.basename(song_path), src_len=dur,
                                fade_out=3.0))
            # 素材清單（影片挑過的片段 + 照片）
            items = []
            for m in media:
                if media_kind(m) == "photo":
                    items.append(("photo", m, 0.0, 0.0))
                else:
                    for a, b, _ in picks.get(m, []):
                        items.append(("video", m, a, b))
            interval = 60.0 / bpm if bpm else 0.5
            bar = interval * 4
            motions = ["慢慢放大", "左移", "慢慢縮小", "右移", "左上放大", "上移"]
            transes = ["淡入淡出", "淡入淡出", "模糊過渡", "淡入淡出", "左滑入", "縮放模糊", "閃白", "圓形展開"]
            chorus = _chorus_spans(lines, times, dur)
            t = 0.0
            k = 0
            rnd = random.Random(7)
            while t < dur - 0.5 and items:
                kind, path, a, b = items[k % len(items)]
                in_ch = any(x <= t < y for x, y in chorus)
                bars = 1 if in_ch else 2
                d = bar * bars if bar > 1.2 else bar * bars * 2
                if kind == "video":
                    d = min(d, b - a) if b - a > 1 else d
                d = min(d, dur - t)
                c = Clip(kind, v1.id, round(t, 3), round(d, 3), path, name=os.path.basename(path),
                         src_in=a if kind == "video" else 0.0,
                         src_len=probe(path)["duration"] if kind == "video" else 0.0, mute=True,
                         motion=motions[k % len(motions)] if kind == "photo" else "無", motion_amount=0.12,
                         trans=("淡入淡出" if k == 0 else transes[rnd.randrange(len(transes))]) if True else "無",
                         trans_dur=min(0.8, d / 3))
                if k == 0:
                    c.trans = "黑場過渡"
                    c.trans_dur = 1.2
                p.clips.append(c)
                t += d
                k += 1
            # 字幕
            for i, (txt, st) in enumerate(zip(lines, times)):
                if st is None:
                    continue
                nxt = next((x for x in times[i + 1:] if x is not None), dur)
                c = Clip("text", tx.id, round(st, 2), round(max(0.6, min(nxt - st, 9) - 0.05), 2), text=txt,
                         y=0.36 if ratio != "9:16" else 0.3, font_size=64, text_in="淡入", text_out="淡出")
                for kk, v in TEXT_STYLES["經典白字"].items():
                    setattr(c, kk, v)
                p.clips.append(c)
            # 片頭標題
            title = Clip("text", p.add_track("text").id, 0.3, min(4.0, max(2.0, (times[0] if times and times[0] else 5) - 0.5)),
                         text=p.name, font_size=110, text_in="放大出現", text_out="淡出", y=-0.05)
            for kk, v in TEXT_STYLES["金色質感"].items():
                setattr(title, kk, v)
            p.clips.append(title)
            self.p = p
            self.new_token()
            self.sel, self.in_out, self.playhead = [], None, 0.0
            self.audio_sig = ""
            self.refresh_all()
            self.timeline.zoom_fit()
            self.say(f"MV 完成！{k} 個畫面、{len([x for x in times if x is not None])} 句字幕，節拍 {bpm:.0f} BPM。"
                     "按播放預覽，滿意就按右上角「輸出影片」。", "ok")

        self.jobs.run("一鍵做 MV", job, on_done=done)

    # ---------------------------------------------------------------- Claude
    def claude_focus(self, task):
        """「改這一段」：選取的片段（沒選 = 播放位置那一刻的畫面）。其他工作回傳 None。"""
        if task != "改這一段":
            self._claude_focus = None
            return None
        from .ai_claude import focus_of
        f = focus_of(self.p, [c.id for c in self.selected_clips()], self.playhead)
        self._claude_focus = (self.proj_token, f) if f else None
        return f

    def _focus_now(self):
        f = getattr(self, "_claude_focus", None)
        return f[1] if f and f[0] == self.proj_token else None

    def claude_song(self, reply):
        """Claude 寫的歌：存到音樂頁（可以複製到 Suno），下載資料夾的新歌會自動配上歌詞。"""
        from .ai_claude import song_of
        sg = song_of(reply)
        if not sg:
            return None
        from . import songwriter as SW
        SW.save_song(sg)
        sp = getattr(getattr(self, "library", None), "song_panel", None)
        if sp is not None:
            sp.show_song(sg)
        return sg

    def claude_pack(self, task, req):
        if not self.p.clips:
            self.say("時間軸上還沒有東西", "warn")
            return
        focus = self.claude_focus(task)
        if task == "改這一段" and not focus:
            self.say("先在時間軸選要改的片段（或把播放位置移到那一段）", "warn")
            return
        path, _ = QFileDialog.getSaveFileName(self, "存 AI 交換包", os.path.join(self._start_dir("out_dir"),
                                                                              f"AI交換包_{self.p.name}.zip"), "zip (*.zip)")
        if not path:
            return
        snap = self.p.copy()

        def job():
            from .ai_claude import make_exchange_pack
            return make_exchange_pack(snap, task, req, path, focus)

        def done(res):
            self.last_out = res
            self.b_open.show()
            QMessageBox.information(self, "AI 交換包", "已存好：\n" + res + "\n\n下一步：\n"
                                    "1. 打開 claude.ai，把這個 zip 拖進對話。\n"
                                    "2. 跟 Claude 說「請照交換包裡的說明幫我剪」。\n"
                                    "3. Claude 會給你「AI回覆.json」，下載後回到這裡按「② 匯入 AI 回覆」。")

        self.jobs.run("匯出 AI 交換包", job, on_done=done)

    def claude_import(self):
        path, _ = QFileDialog.getOpenFileName(self, "匯入 AI 回覆", self._start_dir("out_dir"), "AI 回覆 (*.json *.txt)")
        if not path:
            return
        from .ai_claude import parse_reply, apply_ops
        from .app_actions import read_text
        try:
            reply = parse_reply(read_text(path))
        except Exception as ex:
            self.say(f"看不懂這個檔案：{ex}", "error")
            return
        sg = self.claude_song(reply)
        n = len(reply.get("ops", []))
        if n:
            self.checkpoint()
        msgs = apply_ops(self.p, reply, self._focus_now())
        if n:
            self.after_edit()
            self.timeline.update_scroll()
        if msgs:
            QMessageBox.information(self, "Claude 的說明", "\n\n".join(msgs))
        if sg:
            self.say(f"收到 Claude 寫的歌「{sg['title']}」：已放到「音樂」頁，按「複製歌詞」「複製風格」貼到 Suno", "ok")
        else:
            self.say(f"已套用 Claude 的 {n} 個剪輯動作（不滿意可以按復原）", "ok")

    def claude_api(self, task, req):
        if not self.cfg.api_key:
            self.say("還沒有填 Claude API 金鑰（右上角「設定」）。沒有金鑰可以用「① 匯出 AI 交換包」。", "warn")
            self.show_right("settings")
            return
        focus = self.claude_focus(task)
        if task == "改這一段" and not focus:
            self.say("先在時間軸選要改的片段（或把播放位置移到那一段）", "warn")
            return
        snap = self.p.copy()
        key, model = self.cfg.api_key, self.cfg.model

        def job(progress, cancelled, log):
            from .ai_claude import call_api
            return call_api(snap, task, req, key, model, progress, cancelled, log, focus)

        def done(reply):
            from .ai_claude import apply_ops
            self.claude_song(reply)
            self.checkpoint()
            msgs = apply_ops(self.p, reply, focus)
            self.after_edit()
            u = reply.get("_usage", {})
            if msgs:
                QMessageBox.information(self, "Claude 的說明", "\n\n".join(msgs))
            self.say(f"Claude 完成 {len(reply.get('ops', []))} 個動作（用了 {u.get('input_tokens', 0) + u.get('output_tokens', 0):,} tokens）", "ok")

        self.jobs.run("Claude", job, on_done=done)


def _wrap_sub(text, n=18):
    text = text.strip()
    if len(text) <= n:
        return [text]
    mid = len(text) // 2
    for d in range(max(1, len(text) // 4)):
        for i in (mid - d, mid + d):
            if 0 < i < len(text) and text[i] in " ，,。、！？":
                return [text[:i].strip(" ，,"), text[i:].strip(" ，,")]
    return [text[:mid], text[mid:]]


def _chorus_spans(lines, times, dur):
    """重複的歌詞 = 副歌。"""
    import re
    cnt = {}
    for l in lines:
        k = re.sub(r"\W", "", l)
        cnt[k] = cnt.get(k, 0) + 1
    out = []
    for i, (l, t) in enumerate(zip(lines, times)):
        if t is None or cnt.get(re.sub(r"\W", "", l), 0) < 2:
            continue
        nxt = next((x for x in times[i + 1:] if x is not None), dur)
        if out and t - out[-1][1] < 3:
            out[-1] = (out[-1][0], nxt)
        else:
            out.append((t, nxt))
    return out


def _word_marks(seg: dict, text: str) -> list:
    """Whisper 每個字的時間 → [(片段內秒數, 已唱到第幾個字)]，給「逐字跳色」用。"""
    ws = seg.get("words") or []
    if not ws:
        return []
    flat = text.replace("\n", "")
    marks = []
    k = 0
    for w in ws:
        n = len("".join(ch for ch in w["word"] if not ch.isspace()))
        if n <= 0:
            continue
        k = min(len(flat), k + n)
        marks.append([round(max(0.0, w["start"] - seg["start"]), 3), k])
    return marks
