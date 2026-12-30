"""主視窗的各種動作：素材、剪輯、AI、專案、輸出。（MainWindow 繼承這個）"""
from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
import time
import traceback
from dataclasses import asdict

from PySide6.QtCore import Qt, QTimer, QUrl, QPoint
from PySide6.QtGui import QCursor, QDesktopServices
from PySide6.QtWidgets import QFileDialog, QMessageBox, QMenu, QApplication

from mvmaker.core import parse_lyrics_text, fmt_time, IMAGE_EXT, VIDEO_EXT, AUDIO_EXT
from mvmaker.media import probe

from . import proxy, fx
from .library import media_kind
from .model import (Project, Clip, Track, Marker, RATIOS, RESOLUTIONS, split_clip, ripple_delete, starts_of, follow_links, partner_of, retime_clip,
                    interp_keyframes, new_id, APP_NAME)
from .text import TEXT_STYLES

MEDIA_FILTER = "影音素材 (" + " ".join("*" + e for e in sorted(IMAGE_EXT | VIDEO_EXT | AUDIO_EXT)) + ")"
PHOTO_SEC = 4.0


class Actions:
    # ================================================================ 素材
    def _start_dir(self, key="media_dir"):
        return self.qs.value(key, "") or os.path.expanduser("~")

    def import_media(self):
        files, _ = QFileDialog.getOpenFileNames(self, "匯入素材", self._start_dir(), MEDIA_FILTER)
        if files:
            self.qs.setValue("media_dir", os.path.dirname(files[0]))
            self.add_to_library(files)

    def import_folder(self):
        d = QFileDialog.getExistingDirectory(self, "匯入整個資料夾", self._start_dir())
        if not d:
            return
        self.qs.setValue("media_dir", d)
        files = sorted([os.path.join(d, f) for f in os.listdir(d) if media_kind(f)],
                       key=lambda p: (os.path.getmtime(p), p.lower()))
        if not files:
            self.say("這個資料夾裡沒有影片、照片或音樂", "warn")
            return
        self.add_to_library(files)

    def add_to_library(self, files):
        n = 0
        for f in files:
            if media_kind(f) and f not in self.p.media:
                self.p.media.append(f)
                n += 1
        self.library.refresh_media()
        self.save_timer.start()
        self.say(f"素材庫加入 {n} 個檔案。雙擊或拖到時間軸就能使用。" if n else "這些檔案已經在素材庫裡了")

    def remove_media(self, paths):
        self.p.media = [m for m in self.p.media if m not in paths]
        self.library.refresh_media()
        self.save_timer.start()

    def open_location(self, path):
        if not path:
            return
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def make_clip(self, path, start, track_id="") -> Clip | None:
        k = media_kind(path)
        if not k:
            return None
        if k == "photo":
            c = Clip("photo", "", start, PHOTO_SEC, path, name=os.path.basename(path))
        else:
            info = probe(path)
            d = info["duration"] or 5.0
            c = Clip(k, "", start, d, path, name=os.path.basename(path), src_len=d)
            if k == "video" and not info["width"]:
                c.kind = "audio"
        tkind = "video" if c.kind in ("video", "photo") else "audio"
        tr = self.p.find_free_track(tkind, start, c.dur, track_id or None)
        c.track = tr.id
        return c

    def add_media_at(self, paths, t=None, track_id=None):
        paths = [p for p in paths if media_kind(p)]
        if not paths:
            return
        self.checkpoint()
        for p in paths:
            if p not in self.p.media:
                self.p.media.append(p)
        t = self.playhead if t is None else t
        new = []
        # 指定的軌道種類不合就忽略
        for p in paths:
            c = self.make_clip(p, t, track_id or "")
            if not c:
                continue
            tr = self.p.track(track_id) if track_id else None
            if tr and tr.kind != kind_of_clip(c):
                c.track = self.p.find_free_track(kind_of_clip(c), t, c.dur).id
            self.p.clips.append(c)
            new.append(c.id)
            t = c.end
        self.library.refresh_media()
        self.select(new)
        self.after_edit()
        self.say(f"加入 {len(new)} 個片段")

    def append_media(self, paths):
        """依序接在主影片軌（或音訊軌）的最後面。"""
        self.checkpoint()
        new = []
        for p in paths:
            k = media_kind(p)
            if not k:
                continue
            tk = "audio" if k == "audio" else "video"
            tr = self.p.first_track(tk)
            end = max((c.end for c in self.p.track_clips(tr.id)), default=0.0)
            c = self.make_clip(p, end, tr.id)
            c.track = tr.id
            self.p.clips.append(c)
            new.append(c.id)
        self.select(new)
        self.after_edit()

    def add_text(self, style="經典白字", text="在這裡輸入文字", dur=4.0):
        self.checkpoint()
        tr = self.p.find_free_track("text", self.playhead, dur)
        c = Clip("text", tr.id, self.playhead, dur, text=text)
        st = TEXT_STYLES.get(style, {})
        for k, v in st.items():
            setattr(c, k, v)
        c.text_style = style
        self.p.clips.append(c)
        self.select([c.id])
        self.after_edit(audio=False)
        self.say("已加入文字。右邊「文字內容」可以改字（Shift+Enter 換行）")

    def add_color(self):
        self.checkpoint()
        tr = self.p.find_free_track("video", self.playhead, 3.0)
        c = Clip("color", tr.id, self.playhead, 3.0, fill_color="#000000", name="色塊")
        self.p.clips.append(c)
        self.select([c.id])
        self.after_edit(audio=False)

    # ================================================================ 錄音旁白
    def toggle_record(self):
        if getattr(self, "_rec", None):
            self._stop_record()
            return
        try:
            from PySide6.QtMultimedia import QMediaCaptureSession, QAudioInput, QMediaRecorder, QMediaFormat, QMediaDevices
        except Exception as ex:
            self.say(f"這台電腦不能錄音：{ex}", "error")
            return
        if not QMediaDevices.audioInputs():
            self.say("找不到麥克風，請先接上麥克風或耳機麥克風", "error")
            return
        path = os.path.join(proxy.cache_dir(), f"旁白_{time.strftime('%Y%m%d_%H%M%S')}.m4a")
        sess = QMediaCaptureSession(self)
        inp = QAudioInput(QMediaDevices.defaultAudioInput(), self)
        sess.setAudioInput(inp)
        rec = QMediaRecorder(self)
        fmt = QMediaFormat()
        fmt.setFileFormat(QMediaFormat.FileFormat.Mpeg4Audio)
        fmt.setAudioCodec(QMediaFormat.AudioCodec.AAC)
        rec.setMediaFormat(fmt)
        rec.setQuality(QMediaRecorder.Quality.HighQuality)
        rec.setOutputLocation(QUrl.fromLocalFile(path))
        sess.setRecorder(rec)
        rec.errorOccurred.connect(lambda e, msg: self.say(f"錄音錯誤：{msg}", "error"))
        self._rec = (sess, inp, rec, path, self.playhead)
        rec.record()
        self.library.set_recording(True)
        self.say("● 錄音中…對著麥克風說話，影片會一起播放。再按一次「停止錄音」結束。", "warn")
        if self.p.duration() > self.playhead + 0.1:
            self.play()

    def _stop_record(self):
        sess, inp, rec, path, t0 = self._rec
        self._rec = None
        rec.stop()
        self.pause()
        self.library.set_recording(False)

        def add():
            if not os.path.exists(path) or os.path.getsize(path) < 2000:
                self.say("沒有錄到聲音", "warn")
                return
            d = probe(path)["duration"] or 1.0
            self.checkpoint()
            tr = next((t for t in self.p.tracks if t.kind == "audio" and t.name == "旁白"), None)
            if not tr or not self.p.free_at(tr.id, t0, d):
                tr = self.p.find_free_track("audio", t0, d)
            c = Clip("audio", tr.id, t0, d, path, name="錄音旁白", src_len=d)
            self.p.clips.append(c)
            self.p.media.append(path)
            self.library.refresh_media()
            self.select([c.id])
            self.after_edit()
            self.say(f"已加入 {d:.1f} 秒的錄音旁白（背景音樂會自動降低）", "ok")

        QTimer.singleShot(800, add)

    # ================================================================ 字幕
    def import_subtitles(self):
        path, _ = QFileDialog.getOpenFileName(self, "匯入字幕", self._start_dir(), "字幕 (*.srt *.lrc *.txt)")
        if not path:
            return
        text = read_text(path)
        lines = parse_srt(text) if path.lower().endswith(".srt") else None
        self.checkpoint()
        tr = self.p.subtitle_track()
        if lines is None:
            ll = parse_lyrics_text(text)
            timed = [l for l in ll if l.time is not None]
            if timed:
                lines = []
                for i, l in enumerate(ll):
                    if l.time is None or not l.text.strip():
                        continue
                    nxt = next((x.time for x in ll[i + 1:] if x.time is not None), l.time + 5)
                    lines.append((l.time, min(nxt, l.time + 10), l.text))
            else:
                # 沒有時間：先依字數平均排進目前長度（之後可以用 AI 對時間）
                total = self.p.duration() or len(ll) * 4.0
                texts = [l.text for l in ll if l.text.strip()]
                w = [len(t) + 4 for t in texts]
                tsum = sum(w) or 1
                t = total * 0.06
                lines = []
                for txt, ww in zip(texts, w):
                    d = (total * 0.9) * ww / tsum
                    lines.append((t, t + d * 0.95, txt))
                    t += d
                self.say("字幕檔沒有時間，先平均排好。可以按「一鍵 AI → 歌詞自動對時間」對準歌聲。", "warn")
        for s, e, txt in lines:
            c = Clip("text", tr.id, s, max(0.3, e - s), text=txt, y=0.36, font_size=60, text_in="淡入", text_out="淡出")
            for k, v in TEXT_STYLES["經典白字"].items():
                setattr(c, k, v)
            if not self.p.free_at(tr.id, c.start, c.dur):
                c.track = self.p.find_free_track("text", c.start, c.dur).id
            self.p.clips.append(c)
        warn = self.status.property("kind") == "warn" and "沒有時間" in self.status.text()
        self.after_edit(audio=False)
        if not warn:
            self.say(f"匯入 {len(lines)} 句字幕", "ok")

    def export_srt(self):
        tr = self.p.subtitle_track()
        clips = [c for c in self.p.clips if c.kind == "text" and c.track == tr.id]
        if not clips:
            self.say("字幕軌沒有字幕", "warn")
            return
        path, _ = QFileDialog.getSaveFileName(self, "匯出字幕", os.path.join(self._start_dir("out_dir"), self.p.name + ".srt"),
                                              "SRT 字幕 (*.srt)")
        if not path:
            return
        with open(path, "w", encoding="utf-8-sig") as f:
            for i, c in enumerate(sorted(clips, key=lambda c: c.start), 1):
                f.write(f"{i}\n{srt_time(c.start)} --> {srt_time(c.end)}\n{c.text}\n\n")
        self.say(f"已匯出字幕：{os.path.basename(path)}", "ok")

    # ================================================================ 剪輯
    def selected_clips(self):
        return [c for cid in self.sel if (c := self.p.clip(cid))]

    def split_at_playhead(self):
        t = self.playhead
        targets = self.selected_clips() or [c for c in self.p.clips if c.start < t < c.end and
                                             not (self.p.track(c.track) and self.p.track(c.track).locked)]
        if self.p.mode == "audio" and not self.sel:
            targets = [c for c in targets if c.has_audio()]
        targets = [c for c in targets if c.start + 0.05 < t < c.end - 0.05]
        if not targets:
            self.say("播放位置上沒有可以剪開的片段", "warn")
            return
        self.checkpoint()
        done = set()
        new = []
        for c in targets:
            if c.id in done:
                continue
            r = split_clip(self.p, c, t)
            done.add(c.id)
            if c.linked:
                done.add(c.linked)
            if r:
                new.append(r.id)
        self.after_edit()
        self.say(f"剪開 {len(new)} 個片段")

    def close_gap(self, gap=None):
        """把空白接起來：同一軌後面的片段往前移。"""
        gap = gap or self.sel_gap
        if not gap:
            return
        tid, a, b = gap
        tr = self.p.track(tid)
        if tr and tr.locked:
            self.say("這一軌已鎖定", "warn")
            return
        d = b - a
        self.checkpoint()
        before = starts_of(self.p)
        moved = {c.id for c in self.p.clips if c.track == tid and c.start >= b - 0.02}
        for c in self.p.clips:
            if c.id in moved:
                c.start = round(c.start - d, 3)
        follow_links(self.p, before)                 # 分離出來的聲音跟著走
        self.sel_gap = None
        self.after_edit()
        self.say(f"已接上：後面 {len(moved)} 個片段往前移 {d:.1f} 秒", "ok")

    def close_all_gaps(self, tid=None):
        """整軌的空白都接起來。"""
        tid = tid or self.sel_track or self.p.main_track().id
        self.checkpoint()
        before = starts_of(self.p)
        t = 0.0
        for c in self.p.track_clips(tid):
            if c.start > t + 1e-3:
                c.start = round(t, 3)
            t = c.end
        follow_links(self.p, before)
        self.after_edit()
        self.say("這一軌的空白都接起來了", "ok")

    def arrow(self, n, big):
        """方向鍵：有選片段就移動片段，沒有就移動播放位置。"""
        cs = [c for c in self.selected_clips() if not (self.p.track(c.track) and self.p.track(c.track).locked)]
        if not cs or self.p.mode != "video":
            if big:
                self.set_playhead(self.playhead + n)
            else:
                self.step(n)
            return
        d = n * (1.0 if big else 1.0 / self.p.fps)
        if min(c.start for c in cs) + d < -1e-6:
            d = -min(c.start for c in cs)
        ids = {c.id for c in cs}
        if not all(self.p.free_at(c.track, c.start + d, c.dur, ids) for c in cs):
            self.say("前面（後面）有別的片段擋住了", "warn")
            return
        if abs(d) < 1e-9:
            return
        # 連續按方向鍵只算一次復原
        if getattr(self, "_nudge_ids", None) != ids:
            self.checkpoint()
            self._nudge_ids = ids
        for c in cs:
            c.start = round(c.start + d, 4)
        QTimer.singleShot(800, lambda: setattr(self, "_nudge_ids", None))
        self.after_edit(refresh_props=False)
        self.say(f"移動片段到 {cs[0].start:.2f} 秒（Ctrl+← → 移動播放位置）")

    def jump_edit(self, n):
        """↑ ↓：跳到上一個 / 下一個剪接點。"""
        pts = sorted({0.0} | {round(c.start, 3) for c in self.p.clips} | {round(c.end, 3) for c in self.p.clips})
        t = self.playhead
        if n > 0:
            nxt = next((x for x in pts if x > t + 1e-3), None)
        else:
            nxt = next((x for x in reversed(pts) if x < t - 1e-3), None)
        if nxt is not None:
            self.set_playhead(nxt)
            self.timeline.ensure_visible(nxt)

    def close_gaps_or_gap(self):
        if self.sel_gap:
            self.close_gap()
        else:
            self.close_gaps_selected()

    def delete_selected(self, ripple=False):
        ripple = ripple or self.ripple
        ids = set(self.sel)
        if not ids and getattr(self, "sel_trans", "") and self.trans_clip() is not None:
            self.remove_trans()                 # v4.17：選到的是轉場小方塊
            return
        if not ids and self.sel_gap:
            self.close_gap()
            return
        if not ids:
            self.say("先點選要刪除的片段（或點片段中間的空白）", "warn")
            return
        self.checkpoint()
        if ripple:
            ripple_delete(self.p, ids)
        else:
            self.p.clips = [c for c in self.p.clips if c.id not in ids]
        for c in self.p.clips:
            if c.linked in ids:
                c.linked = ""
                if c.kind == "video":
                    c.mute = False
        self.sel = []
        self.after_edit()

    FX_FIELDS = ("motion", "motion_amount", "filter", "filter_amount", "brightness", "contrast", "saturation",
                 "temperature", "tint", "highlights", "shadows", "sharpen", "pdenoise", "blur", "vignette", "grain", "effect",
                 "trans", "trans_dur", "trans_at", "anim_in", "anim_out", "lut", "lut_amount", "curves", "hsl", "wheels",
                 "beauty_smooth", "beauty_white", "blend", "mask", "mask_size", "mask_feather", "mask_invert")
    TEXT_FX_FIELDS = ("font", "font_size", "color", "stroke_color", "stroke_w", "shadow", "box", "box_color",
                      "box_opacity", "bold", "italic", "align", "line_space", "letter_space", "text_in", "text_out",
                      "text_loop", "text_style", "glow", "hl_color")

    def copy_fx(self):
        """複製效果（濾鏡、調色、特效、轉場、動畫；文字是樣式和動畫）。"""
        c = self.primary_clip()
        if not c:
            self.say("先選一個片段", "warn")
            return
        keys = self.TEXT_FX_FIELDS if c.kind == "text" else self.FX_FIELDS
        self._fx_clip = (c.kind == "text", {k: copy.deepcopy(getattr(c, k)) for k in keys if hasattr(c, k)})
        self.say("已複製效果：選別的片段，按右鍵「貼上效果」（Ctrl+Alt+V）", "ok")

    def paste_fx(self):
        fxc = getattr(self, "_fx_clip", None)
        if not fxc:
            self.say("還沒有複製效果（右鍵「複製效果」）", "warn")
            return
        is_text, vals = fxc
        cs = [c for c in self.selected_clips() if (c.kind == "text") == is_text and c.kind not in ("audio",)]
        if not cs:
            self.say("選的片段種類不一樣（文字的效果只能貼到文字）", "warn")
            return
        self.checkpoint()
        for c in cs:
            for k, v in vals.items():
                if hasattr(c, k):
                    setattr(c, k, copy.deepcopy(v))
        self.after_edit(audio=False)
        self.say(f"{len(cs)} 個片段貼上效果", "ok")

    def copy(self):
        cs = self.selected_clips()
        if not cs:
            return
        t0 = min(c.start for c in cs)
        self.clipboard = [dict(asdict(c), start=c.start - t0) for c in cs]
        self.say(f"已複製 {len(cs)} 個片段，移動播放位置後按 Ctrl+V 貼上")

    def paste(self):
        if not self.clipboard:
            return
        self.checkpoint()
        new, back = [], {}
        for d in self.clipboard:
            c = Clip(**{k: copy.deepcopy(v) for k, v in d.items() if k in Clip.__dataclass_fields__})
            c.id = new_id()
            back[d.get("id")] = c
            c.linked = ""
            c.start = self.playhead + d["start"]
            tk = kind_of_clip(c)
            tr = self.p.track(c.track)
            if not tr or not self.p.free_at(c.track, c.start, c.dur):
                c.track = self.p.find_free_track(tk, c.start, c.dur, c.track if tr else None).id
            self.p.clips.append(c)
            new.append(c.id)
        for d in self.clipboard:                     # 影片和分離的聲音一起貼：新的兩段也連在一起；只貼影片就恢復它自己的聲音
            c = back.get(d.get("id"))
            if c is not None and d.get("linked"):
                o = back.get(d["linked"])
                if o is not None:
                    c.linked = o.id
                elif c.kind == "video":
                    c.mute = False
        self.select(new)
        self.after_edit()

    def duplicate(self):
        cs = self.selected_clips()
        if not cs:
            return
        self.copy()
        self.playhead = max(c.end for c in cs)
        self.paste()

    def detach_audio(self):
        cs = [c for c in self.selected_clips() if c.kind == "video"]
        if not cs:
            self.say("先選一段影片", "warn")
            return
        self.checkpoint()
        n = 0
        for c in cs:
            if not probe(c.path)["has_audio"] or c.linked:
                continue
            tr = self.p.find_free_track("audio", c.start, c.dur)
            a = Clip("audio", tr.id, c.start, c.dur, c.path, name="（音訊）" + os.path.basename(c.path),
                     src_in=c.src_in, src_len=c.src_len, speed=c.speed, volume=c.volume, reverse=c.reverse)
            a.linked, c.linked = c.id, a.id
            c.mute = True
            self.p.clips.append(a)
            n += 1
        self.after_edit()
        self.say(f"分離出 {n} 段音訊（移到音訊軌，可以單獨調整）" if n else "這段影片沒有聲音或已經分離過了")

    def freeze_frame(self, secs=2.0):
        t = self.playhead
        c = next((c for c in self.selected_clips() if c.kind == "video" and c.start <= t < c.end), None) or \
            next((c for c in self.p.clips if c.kind == "video" and c.start <= t < c.end), None)
        if not c:
            self.say("播放位置要在影片上才能定格", "warn")
            return
        self.checkpoint()
        right = split_clip(self.p, c, t) if c.start + 0.05 < t < c.end - 0.05 else None
        if right is None:                             # 太靠近片段頭尾剪不開：對齊到頭（整段往後推）或尾
            t = c.start if t < c.start + c.dur / 2 else c.end
        if c.speed_curve or c.reverse:
            from .speed import src_offset
            k = right if right else c
            lt = 0.0 if right else t - c.start
            off = src_offset(k, lt) if k.speed_curve else lt * k.speed
            src_t = k.src_in + (k.src_span() - off if k.reverse else off)
        else:
            src_t = c.src_in + (t - c.start) * c.speed
        before = starts_of(self.p)
        for o in self.p.clips:
            if o.track == c.track and o.start >= t - 0.02:
                o.start = round(o.start + secs, 3)
        follow_links(self.p, before)
        fz = Clip("video", c.track, t, secs, c.path, name="定格", src_in=src_t, src_len=c.src_len, freeze=True,
                  x=c.x, y=c.y, scale=c.scale, filter=c.filter, fit=c.fit)
        self.p.clips.append(fz)
        self.select([fz.id])
        self.after_edit()
        self.say(f"已加入 {secs:g} 秒定格畫面，後面的片段往後移")

    def set_speed(self, v):
        cs = [c for c in self.selected_clips() if c.kind in ("video", "audio")]
        if not cs:
            self.say("先選影片或聲音片段", "warn")
            return
        self.checkpoint()
        ids = {c.id for c in cs}
        for c in cs:
            o = partner_of(self.p, c)
            if c.kind == "audio" and o is not None and o.id in ids:
                continue                              # 影片那一段會一起改
            nd = c.dur * c.speed / v
            if o is not None:
                o.speed = v
            c.speed = v
            retime_clip(self.p, c, nd, scale=True)
        self.after_edit()
        self.say(f"速度改成 {v:g} 倍")

    def set_on_selected(self, key, value):
        cs = self.selected_clips()
        if key == "trans":
            cs = [c for c in cs if c.is_visual()]
        elif key in ("filter", "effect", "motion", "bg_remove"):
            cs = [c for c in cs if c.kind in ("video", "photo", "color")]
        elif key in ("sky", "beauty_smooth", "beauty_white"):
            cs = [c for c in cs if c.kind in ("video", "photo")]
        elif key in ("denoise", "denoise_ai"):
            cs = [c for c in cs if c.has_audio()]
        if not cs:
            self.say("先在時間軸上點選片段", "warn")
            return
        self.checkpoint()
        for c in cs:
            setattr(c, key, value)
        self.after_edit(audio=key in ("denoise", "denoise_ai"))
        self.say(f"{len(cs)} 個片段套用：{value if not isinstance(value, bool) else '開啟'}")

    def apply_to_all(self, key):
        c = self.primary_clip()
        val = getattr(c, key) if c else None
        if not c or val in (None, "無"):
            self.say("先選一個已經設定好的片段，再按「套用到全部」", "warn")
            return
        self.checkpoint()
        n = 0
        for o in self.p.clips:
            if o.kind in ("video", "photo") and (key != "trans" or o.start > 0.01):
                setattr(o, key, val)
                n += 1
        self.after_edit(audio=False)
        self.say(f"{n} 個片段都套用「{val}」")

    def add_keyframe(self):
        c = self.primary_clip()
        if not c or not c.is_visual():
            return
        lt = self.playhead - c.start
        if not 0 <= lt <= c.dur:
            self.say("播放位置要在這個片段上", "warn")
            return
        self.checkpoint()
        cur = interp_keyframes(c, lt)
        kf = [k for k in c.keyframes if abs(k["t"] - lt) > 0.05]
        if not c.keyframes:
            # 第一次：片段開頭也記一格，才會有變化
            if lt > 0.05:
                kf.append(dict(t=0.0, **{k: getattr(c, k) for k in ("x", "y", "scale", "rotation", "opacity")}))
        kf.append(dict(t=round(lt, 3), **cur))
        c.keyframes = sorted(kf, key=lambda k: k["t"])
        self.after_edit(audio=False)
        self.say(f"加入關鍵影格（共 {len(c.keyframes)} 個）。移動播放位置，在畫面上拖曳或改數值，再加下一個。")

    def clear_keyframes(self):
        c = self.primary_clip()
        if c and c.keyframes:
            self.checkpoint()
            c.keyframes = []
            self.after_edit(audio=False)

    def reset_props(self):
        cs = self.selected_clips()
        if not cs:
            return
        self.checkpoint()
        for c in cs:
            for k, v in dict(x=0.0, y=0.0, scale=1.0, rotation=0.0, opacity=1.0, flip_h=False, flip_v=False,
                             crop_l=0.0, crop_t=0.0, crop_r=0.0, crop_b=0.0, filter="無", brightness=0.0,
                             contrast=0.0, saturation=0.0, temperature=0.0, tint=0.0, highlights=0.0, shadows=0.0,
                             sharpen=0.0, blur=0.0, vignette=0.0, grain=0.0, effect="無", motion="無",
                             keyframes=[]).items():
                if c.kind == "text" and k in ("y",):
                    continue
                setattr(c, k, v)
        self.after_edit(audio=False)

    def add_marker(self):
        self.checkpoint()
        self.p.markers.append(Marker(round(self.playhead, 3), f"標記 {len(self.p.markers) + 1}"))
        self.after_edit(audio=False)

    def set_in_out(self, which):
        t = self.playhead
        a, b = self.in_out or (0.0, self.p.duration())
        if which == 0:
            a = t
        else:
            b = t
        if b <= a:
            b = min(self.p.duration(), a + 1)
        self.in_out = (a, b)
        self.timeline.viewport().update()
        self.wave.update()
        self.say(f"範圍：{fmt_time(a)} – {fmt_time(b)}（輸出時可以只輸出這段）")

    def range_op(self, op):
        """對選取範圍做事（只剪音樂模式；影片模式也可以用入點出點）。"""
        if not self.in_out:
            self.say("先在波形上拖曳選出範圍", "warn")
            return
        a, b = self.in_out
        audio_only = self.p.mode == "audio"
        clips = [c for c in self.p.clips if (c.has_audio() or not audio_only) and c.end > a and c.start < b]
        if not clips:
            return
        self.checkpoint()
        if op in ("delete", "keep", "silence"):
            for t in (a, b):
                for c in list(self.p.clips):
                    if (c.has_audio() or not audio_only) and c.start + 0.02 < t < c.end - 0.02:
                        split_clip(self.p, c, t)
            inside = [c for c in self.p.clips if (c.has_audio() or not audio_only) and c.start >= a - 0.02 and c.end <= b + 0.02]
            if op == "delete":
                ids = {c.id for c in inside}
                self.p.clips = [c for c in self.p.clips if c.id not in ids]
                for c in self.p.clips:
                    if (c.has_audio() or not audio_only) and c.start >= b - 0.02:
                        c.start -= (b - a)
                self.in_out = None
                self.playhead = a
            elif op == "keep":
                ids = {c.id for c in self.p.clips if (c.has_audio() or not audio_only) and (c.end <= a + 0.02 or c.start >= b - 0.02)}
                self.p.clips = [c for c in self.p.clips if c.id not in ids]
                for c in self.p.clips:
                    if c.has_audio() or not audio_only:
                        c.start -= a
                self.in_out = None
                self.playhead = 0.0
            else:
                for c in inside:
                    c.mute = True
        elif op in ("fade_in", "fade_out"):
            for c in clips:
                if op == "fade_in":
                    c.fade_in = round(min(c.dur, max(0.1, b - max(a, c.start))), 2)
                else:
                    c.fade_out = round(min(c.dur, max(0.1, min(b, c.end) - a)), 2)
        self.after_edit()
        self.say({"delete": "已刪除選取範圍", "keep": "只保留選取範圍", "silence": "選取範圍已靜音",
                  "fade_in": "已加淡入", "fade_out": "已加淡出"}[op])

    def append_song(self):
        path, _ = QFileDialog.getOpenFileName(self, "接上另一首", self._start_dir(),
                                              "音樂 (" + " ".join("*" + e for e in AUDIO_EXT) + ")")
        if path:
            self.append_media([path])

    def set_ratio(self, r):
        if r == self.p.ratio:
            return
        self.checkpoint()
        self.p.ratio = r
        self.refresh_all()
        self.say(f"畫面比例改成 {r}")

    def set_mode(self, mode, quiet=False):
        if self.p.mode != mode:
            self.p.mode = mode
            self.save_timer.start()
        audio = mode == "audio"
        self.mode_group.button(1 if audio else 0).setChecked(True)
        self.center_stack.setCurrentIndex(1 if audio else 0)
        self.timeline.visible_kinds = {"audio"} if audio else None
        self.timeline.update_scroll()
        for b in self.ratio_btns.values():
            b.setVisible(not audio and not self.compact_top)
        for name in ("裁切", "定格", "分離音訊"):
            if name in getattr(self, "tl_btns", {}):
                self.tl_btns[name]._force_hidden = audio       # 一排按鈕放不下時也照這個
                self.tl_btns[name].setVisible(not audio)
                row = self.tl_btns[name].parentWidget()
                if hasattr(row, "_refit"):                       # v5.6：叫出來以後要重新算放不放得下（以前全部擠在一起、字被切）
                    row._refit()
        self.b_magnet.setVisible(not audio)
        self.b_more_ratio.setVisible(not audio)
        if audio:
            self.library.show_page("音樂")
            if not quiet:
                self.say("只剪音樂：在波形上拖曳選範圍，用下面的按鈕剪；完成按右上角「輸出」存成音樂檔")
        if audio and self.sel:
            # 只留聲音片段的選取，右邊屬性跟著更新
            keep = [cid for cid in self.sel if (c := self.p.clip(cid)) and c.kind == "audio"]
            self.select(keep)
        if self.right_mode == "export":
            self.show_right("export")
        self.render_timer.start()

    def _check_reverse(self):
        from .engine import reverse_ready
        for c in self.p.clips:
            if c.kind == "video" and c.reverse and not reverse_ready(c):
                key = proxy.reverse_key(c)
                if key in getattr(self, "_rev_pending", set()):
                    continue
                self._rev_pending = getattr(self, "_rev_pending", set()) | {key}
                cc = copy.deepcopy(c)
                self.jobs.run("倒轉影片", proxy.make_reverse, cc,
                              on_done=lambda _r: (setattr(self, "audio_sig", ""), self.render_timer.start()))
            if c.kind == "video" and c.smooth_slow and c.speed < 0.99 and not c.speed_curve \
                    and not proxy.existing(proxy.slow_key(c)):
                key = proxy.slow_key(c)
                if key in getattr(self, "_rev_pending", set()):
                    continue
                self._rev_pending = getattr(self, "_rev_pending", set()) | {key}
                cc = copy.deepcopy(c)
                self.jobs.run("平滑慢動作（補影格）", proxy.make_slow, cc, int(self.p.fps or 30),
                              on_done=lambda _r: (setattr(self, "_eng_key", None), self.render_timer.start()))

    # ================================================================ 選單
    def _file_menu(self):
        m = QMenu(self)
        m.addAction("回到首頁", self.show_start_page)
        m.addAction("新專案　Ctrl+N", self.new_project)
        m.addAction("開啟專案…　Ctrl+O", self.open_project)
        m.addAction("開啟 Claude 做的專案…", self.open_claude_project)
        rec = m.addMenu("最近的專案")
        for p in json.loads(self.qs.value("recent", "[]") or "[]")[:8]:
            rec.addAction(p, lambda p=p: self.load_project(p))
        m.addSeparator()
        m.addAction("儲存　Ctrl+S", self.save)
        m.addAction("另存新檔…", self.save_as)
        m.addSeparator()
        m.addAction("匯入素材…　Ctrl+I", self.import_media)
        m.addAction("匯入資料夾…", self.import_folder)
        m.addAction("匯入字幕 / 歌詞…", self.import_subtitles)
        m.addAction("匯入 MV 製作工具的專案…", self.import_mvmaker)
        m.addSeparator()
        m.addAction("錄螢幕", self.toggle_screen_record)
        m.addAction("錄鏡頭", self.toggle_cam_record)
        m.addSeparator()
        m.addAction("加入色塊", self.add_color)
        m.addAction("加入調整圖層", self.add_adjustment_layer)
        m.addAction("輸出…　Ctrl+E", lambda: self.show_right("export"))
        m.addAction("截圖目前畫面", self.snapshot)
        m.addAction("做封面圖（YouTube 縮圖）…", self.make_cover)
        m.addAction("找回不見的素材…", self.relink_media)
        m.addAction("打包專案（帶到別台電腦）…", self.pack_project)
        m.addSeparator()
        m.addAction("★ 把這支影片存成我的範本…", self.save_my_template)
        from . import mytpl
        sub = m.addMenu("用我的範本做新影片")
        nms = mytpl.names()
        for n in nms:
            sub.addAction(n, lambda n=n: self.use_my_template(n))
        if nms:
            sub.addSeparator()
            dm = sub.addMenu("刪除我的範本")
            for n in nms:
                dm.addAction(n, lambda n=n: self.delete_my_template(n))
        else:
            sub.addAction("（還沒有：先做好一支影片，按上面「存成我的範本」）").setEnabled(False)
        m.addSeparator()
        nv = getattr(self, "_new_version", None)
        m.addAction(f"★ 更新到新版 v{nv['version']}…" if nv else "檢查新版本…", self.check_update)
        m.addAction("使用說明", self.show_help)
        m.addAction("鍵盤快速鍵說明", self.show_keys)
        m.exec(self.b_file.mapToGlobal(QPoint(0, self.b_file.height())))

    def _ratio_menu(self):
        m = QMenu(self)
        for r in RATIOS:
            a = m.addAction(r + ("　（目前）" if r == self.p.ratio else ""), lambda r=r: self.set_ratio(r))
        m.exec(self.b_more_ratio.mapToGlobal(QPoint(0, self.b_more_ratio.height())))
        self.refresh_all()

    def _speed_menu(self):
        m = QMenu(self)
        for v in (0.1, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0, 8.0, 10.0):
            m.addAction(f"{v:g} 倍" + ("（慢動作）" if v < 1 else "（快轉）" if v > 1 else "（正常）"),
                        lambda v=v: self.set_speed(v))
        m.addSeparator()
        m.addAction("倒轉播放（開 / 關）", self.toggle_reverse)
        m.exec(QCursorPos())

    def toggle_reverse(self):
        cs = [c for c in self.selected_clips() if c.kind in ("video", "audio")]
        if not cs:
            self.say("先選影片或聲音片段", "warn")
            return
        self.checkpoint()
        for c in cs:
            c.reverse = not c.reverse
        self.after_edit()
        self.say("倒轉播放：" + ("開啟（影片需要處理一下）" if cs[0].reverse else "關閉"))

    def _track_menu(self):
        m = QMenu(self)
        m.addAction("加影片軌", lambda: self._add_track("video"))
        m.addAction("加音訊軌", lambda: self._add_track("audio"))
        m.addAction("加文字軌", lambda: self._add_track("text"))
        m.addSeparator()
        if self.sel_track:
            t = self.p.track(self.sel_track)
            if t:
                m.addAction(f"「{t.name}」的空白全部接起來", lambda: self.close_all_gaps(t.id))
                m.addAction(f"刪除「{t.name}」（連同片段）", self._del_track)
        m.exec(QCursorPos())

    def _add_track(self, kind):
        self.checkpoint()
        self.p.add_track(kind)
        self.after_edit(audio=False)

    def _del_track(self):
        t = self.p.track(self.sel_track)
        if not t:
            return
        n = len(self.p.track_clips(t.id))
        if t.kind == "video" and sum(1 for x in self.p.tracks if x.kind == "video") <= 1:
            self.say("至少要留一條影片軌", "warn")
            return
        msg = f"「{t.name}」上有 {n} 個片段，確定要整軌刪除嗎？" if n else f"確定要刪除空的「{t.name}」嗎？"
        if not self.confirm(msg):
            return
        self.checkpoint()
        self.p.clips = [c for c in self.p.clips if c.track != t.id]
        self.p.tracks = [x for x in self.p.tracks if x.id != t.id]
        self.sel_track = ""
        self.after_edit()

    def _clip_menu(self, c, gpos, t, tid):
        m = QMenu(self)
        if c:
            m.addAction("分割（播放位置）　S", self.split_at_playhead)
            m.addAction("修剪開頭到播放位置　Alt+[", lambda: self.trim_to_playhead("start"))
            m.addAction("修剪結尾到播放位置　Alt+]", lambda: self.trim_to_playhead("end"))
            m.addAction("刪除　Delete", lambda: self.delete_selected())
            m.addAction("刪除並接上（後面往前接）　Shift+Delete", lambda: self.delete_selected(True))
            if len(self.sel) > 1:
                m.addAction("選取片段之間的空白接起來　Alt+Delete", self.close_gaps_selected)
            m.addSeparator()
            m.addAction("剪下　Ctrl+X", self.cut)
            m.addAction("複製　Ctrl+C", self.copy)
            m.addAction("貼上　Ctrl+V", self.paste)
            m.addAction("再複製一份", self.duplicate)
            m.addAction("複製效果（Ctrl+Alt+C）", self.copy_fx)
            if getattr(self, "_fx_clip", None):
                m.addAction("貼上效果（Ctrl+Alt+V）", self.paste_fx)
            m.addSeparator()
            if c.kind in ("video", "audio"):
                sp = m.addMenu("變速")
                for v in (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0):
                    sp.addAction(f"{v:g} 倍", lambda v=v: self.set_speed(v))
                m.addAction("倒轉播放（開 / 關）", self.toggle_reverse)
                cv = m.addMenu("速度曲線")
                from . import speed as _sp
                for name in _sp.PRESETS:
                    cv.addAction(name, lambda n=name: self.set_curve(n))
            if c.kind == "video":
                m.addAction("分離音訊", self.detach_audio)
                m.addAction("定格畫面（播放位置）", self.freeze_frame)
                m.addAction("防手震", self.ai_stabilize)
                m.addAction("自動調色", self.ai_autocolor)
                m.addAction("平滑慢動作", self.ai_smooth_slow)
            if c.kind in ("video", "photo"):
                m.addAction("畫質增強（AI）", self.ai_enhance)
                m.addAction("色彩比對…", self.ai_color_match)
                m.addAction("調色…", lambda: self.set_prop_tab(1))
            if c.is_visual():
                ro = m.addMenu("旋轉 / 裁切")
                ro.addAction("順時針旋轉 90°　Ctrl+Alt+→", lambda: self.rotate90(1))
                ro.addAction("逆時針旋轉 90°　Ctrl+Alt+←", lambda: self.rotate90(-1))
                if c.kind in ("video", "photo"):
                    ro.addSeparator()
                    for r in ("16:9", "9:16", "1:1", "4:3", "3:4", "原比例"):
                        ro.addAction(f"裁切成 {r}", lambda r=r: self.crop_ratio(r))
                    ro.addAction("自訂裁切…　Alt+C", self.focus_crop)
                tr = m.addMenu("轉場")
                for name in fx.TRANSITIONS:
                    tr.addAction(name, lambda n=name: self.set_on_selected("trans", n))
                mo = m.addMenu("動態（放大縮小）")
                for name in fx.MOTIONS:
                    mo.addAction(name, lambda n=name: self.set_on_selected("motion", n))
                m.addAction("加關鍵影格", self.add_keyframe)
            if c.has_audio():
                m.addAction("降噪", lambda: self.set_on_selected("denoise", True))
                m.addAction("AI 人聲降噪", lambda: self.set_on_selected("denoise_ai", True))
                if c.vol_points:
                    m.addAction("清除音量線", self.clear_vol_points)
                m.addAction("人聲 / 伴奏分離", self.ai_separate)
            m.addSeparator()
            if len(self.sel) > 1:
                m.addAction("組成群組（一起移動）", self.group_selected)
            if c.group:
                m.addAction("取消群組", self.ungroup_selected)
            self.color_mark_menu(m)
            if c.has_audio():
                m.addAction("靜音 / 取消靜音　Ctrl+Shift+M", self.mute_selected)
            if c.path:
                m.addAction("開啟檔案位置　Ctrl+Shift+R", lambda: self.open_location(c.path))
        else:
            if self.sel_gap:
                m.addAction(f"刪除空白（後面往前接上 {self.sel_gap[2] - self.sel_gap[1]:.1f} 秒）", self.close_gap)
            if tid:
                m.addAction("這一軌的空白全部接起來", lambda: self.close_all_gaps(tid))
            m.addAction("貼上", self.paste)
            m.addAction("在這裡加文字", lambda: (self.set_playhead(t), self.add_text()))
            m.addAction("在這裡加標記", lambda: (self.set_playhead(t), self.add_marker()))
        m.exec(gpos)

    def show_keys(self):
        """快速鍵（和 Filmora 一樣的按法）。"""
        self.open_help("快速鍵")

    def show_help(self):
        """F1：說明視窗（說明書、快速鍵、新功能、顯示卡狀態，可以捲動、搜尋）。"""
        self.open_help("說明書")

    def open_help(self, page="說明書"):
        from .helpview import HelpWindow
        if getattr(self, "_help_win", None) is None:
            self._help_win = HelpWindow(self)
        self._help_win.open_page(page)

    def open_help_at(self, name):
        """打開說明書的某一章（或章裡的小標題）。"""
        self.open_help("說明書")
        self._help_win.open_at(name)

    def key_rows(self):
        rows = [
            ("播放", "空白鍵 播放/暫停　Ctrl+/ 停止　Home / End 開頭 / 結尾　, / . 上一格 / 下一格"),
            ("", "J 倒退 5 秒　K 暫停　L 播放　Ctrl+↑ / ↓ 選取片段音量大 / 小 10%　N 拖曳貼齊開 / 關"),
            ("", "Ctrl+Alt+F 選取片段聲音淡入淡出 1 秒（再按一次拿掉）　Ctrl+Shift+↑ / ↓ 選取片段長 / 短 0.5 秒（後面跟著移）"),
            ("", "Ctrl+Alt+L 選取的片段都改成跟第一個點的一樣長（後面跟著移）　Ctrl+Alt+R 選取的連續片段順序倒過來"),
            ("", "Ctrl+Alt+H 選取的連續片段打亂順序（每按一次都不一樣）　Ctrl+Alt+M 選取的照片加運鏡（推近、拉遠、左右飄輪流）"),
            ("", "Shift+← / → 前後 1 秒　↑ / ↓ 上一個 / 下一個剪接點　Shift+↑ / ↓ 上一個 / 下一個標記"),
            ("", "Shift+Home / End 到選取片段的頭 / 尾　Alt+Enter 或 F11 全螢幕　Ctrl+Alt+S 截圖"),
            ("剪輯", "S 或 Ctrl+B 分割　Delete 刪除（點空白也可以）　Shift+Delete 刪除並接上　Alt+Delete 接起空白"),
            ("", "Alt+[ 修剪開頭到播放位置　Alt+] 修剪結尾到播放位置　Ctrl+拉片段邊緣 = 改速度"),
            ("", "Q / W 刪掉播放位置左邊 / 右邊並自動接上（剪映）　Ctrl+Shift+B 每一軌一起分割"),
            ("", "Ctrl+X / C / V 剪下 / 複製 / 貼上　Ctrl+D 再複製一份　Ctrl+Alt+C / V 複製 / 貼上效果"),
            ("移動", "← / → 有選片段：移動片段一格（沒選：播放位置）　Shift 一次 1 秒　Alt+← / → 微調片段"),
            ("", "Alt+↑ / ↓ 片段換到上一軌 / 下一軌　Ctrl+← / → 選上一個 / 下一個片段　Ctrl+A 全選"),
            ("", "Ctrl+Shift+→ / ← 選播放位置後面 / 前面的全部片段（有選片段就只選那一軌）"),
            ("", "Alt+Shift+← / → 選取的片段和前一個 / 後一個片段交換位置（排照片順序）　Ctrl+T 加轉場（淡入淡出）"),
            ("", "Ctrl+Alt+T 轉場套用到全部（選取的片段，或只選一個就套到同一軌全部）　Ctrl+Alt+Y 每個接點換不同的轉場"),
            ("", "Ctrl+Alt+X 拿掉選取片段的轉場（只選一個 = 同一軌全部）"),
            ("", "Ctrl+Alt+A 有轉場的地方自動配「咻」音效（依轉場種類挑；放在「轉場音效」軌，再按一次拿掉）"),
            ("", "Ctrl+Alt+B 整支影片開頭從黑畫面淡入、結尾淡出到黑畫面，音樂也淡入淡出（再按一次拿掉）"),
            ("", "Ctrl+Alt+P 照片智慧長度：人多、細節多的看久一點，簡單的短一點（總長度不變；再按一次回原本）"),
            ("", "Ctrl+Alt+I 選取的連續片段依照片顏色排成彩虹：紅→橙→黃→綠→藍→紫（只選一個 = 同一軌全部）"),
            ("", "Ctrl+Alt+N 選取片段色調統一（亮度、冷暖往中間靠；再按一次拿掉）"),
            ("", "Ctrl+Alt+O 選取的連續片段依拍攝時間排（早的在前；只選一個 = 同一軌全部）"),
            ("", "Ctrl+Alt+U 選取片段音量統一（量每段多大聲，調成一樣大聲；只選一個 = 同一軌全部）"),
            ("", "Ctrl+Alt+W 找出時間軸上重複（幾乎一樣）的照片，選起來後按 Delete 就能刪"),
            ("", "Ctrl+Alt+J 找出時間軸上拍糊（失焦、手震）的照片，選起來後按 Delete 就能刪"),
            ("", "Ctrl+Shift+Q 直式影片的字躲開抖音／Shorts／Reels 介面會擋住的地方（再按改回）"),
            ("", "Ctrl+Shift+W 自動裁掉影片／照片四邊的黑邊，畫面放大填好（再按改回）"),
            ("", "Ctrl+Shift+I 影片裡不動又安靜的無聊段落自動快轉 3 倍（再按改回）"),
            ("", "Ctrl+Shift+U 找出曝光壞掉（幾乎全黑、大半白掉）的照片，選起來後按 Delete 就能刪"),
            ("", "Ctrl+Shift+D 連拍挑最好的一張：前後幾乎一樣的照片一組，留下最清楚、笑得最好的，其他選起來按 Shift+Delete 刪掉"),
            ("", "Ctrl+Shift+O 旅行片頭、每天章節、片尾：讀照片的日期和 GPS 城市，自動寫「東京 · 京都之旅」「第 2 天」（再按一次拿掉）"),
            ("", "Ctrl+Shift+N 精彩瞬間慢動作：AI 找每段影片最精彩的一刻，前後慢慢減速再加速回來（沒選就看主軌；再按一次改回）"),
            ("", "Ctrl+Shift+A AI 補光：逆光的人臉提亮、太暗的整張提亮、天空過曝壓下來（沒選 = 全部；再按一次拿掉）"),
            ("", "Ctrl+Shift+V 很像的照片（同一個地方連拍好幾張）不要排在一起，盡量保持原本順序（只選一個 = 同一軌全部）"),
            ("", "Ctrl+Shift+J AI 配轉場：看前後兩段畫面挑轉場（換一天用黑場、很像的用疊影、亮暗差很多用閃白；沒選就看主軌）"),
            ("", "Ctrl+Alt+Q 直式照片放橫式影片（或反過來）兩邊不再黑黑的：改成模糊背景（再按一次改回填滿）"),
            ("", "Ctrl+Alt+Z 照片上方自動加「拍攝日期 · 城市」小字（讀照片裡的時間和 GPS；再按一次拿掉）"),
            ("", "Ctrl+Shift+F 照片填滿畫面時自動對準人臉，不會再切到頭（沒選就看全部照片；再按一次改回置中）"),
            ("", "Ctrl+Shift+K 很長的影片只留最精彩、最清楚、不晃的 6 秒，後面自動接上（沒選就看主軌；再按一次改回）"),
            ("", "Ctrl+Shift+P 照片慢慢推近人臉（沒有人臉的就一般慢推；沒選就看全部照片；再按一次拿掉）"),
            ("", "Alt+Shift+B 人像自動美顏：有人臉的照片／影片自動加輕輕的磨皮和提亮，風景不動（沒選 = 全部；再按一次拿掉）"),
            ("", "Alt+Shift+A 一鍵 AI 修圖：白平衡、去霧、補光、降噪、清晰、鮮豔一次做完，每樣只動需要的（沒選 = 全部；一次復原；再按一次全部拿掉）"),
            ("", "Alt+Shift+N AI 降噪：夜景、室內暗處、演唱會拍出來的顆粒和紅綠斑點自動變乾淨，邊緣不糊（乾淨的不動；沒選 = 全部；再按一次拿掉）"),
            ("", "Alt+Shift+C AI 智慧濾鏡：AI 看懂照片／影片是美食、夜景、人像、海邊、雪景、花、寵物、古蹟…，自動套適合的濾鏡（強度一半、自然；看不出來的、黑白的、自己套過濾鏡的不動；第一次用下載約 89MB 模型；沒選 = 全部；再按一次拿掉）"),
            ("", "Alt+Shift+V AI 鮮豔：陰天、逆光拍得灰灰淡淡的照片／影片自動加飽和度，人像少加臉不會紅（黑白照、夜景、本來就鮮豔的不動；沒選 = 全部；再按一次拿掉）"),
            ("", "Alt+Shift+W AI 白平衡：室內燈拍得黃黃的、陰天拍得藍藍的、日光燈綠綠的，自動調回自然的顏色（夕陽、夜景不動；沒選 = 全部；再按一次拿掉）"),
            ("", "Alt+Shift+M AI 人臉馬賽克：選取的照片／影片自動找出人臉打馬賽克，影片裡臉會動也跟著蓋（再按一次改成模糊，第三次拿掉）"),
            ("", "Alt+Shift+P 橫式影片裡的直式照片兩張兩張並排（左右各半、不切到臉；總長度不變；再按一次改回）"),
            ("", "Alt+Shift+F 臉部對齊：每張照片的兩隻眼睛放在畫面同一個地方、一樣大、轉正（孩子長大影片；只選一張 = 同一軌全部；再按一次改回）"),
            ("", "Ctrl+Shift+H 副歌卡點閃光：副歌、爆點的強拍加一下白光閃，放在「卡點閃光」軌（再按一次拿掉）"),
            ("", "Ctrl+Shift+L 拍歪的照片自動轉正：AI 找海平面、地平線這種長橫線，轉正並放大一點不露黑邊（沒選就看全部；再按一次改回）"),
            ("", "Ctrl+Shift+E 音樂長度自動配影片：歌太長時 AI 從中間拿掉接得最順的小節，歌的結尾剛好在影片結束時唱完（再按一次接回整首）"),
            ("", "Ctrl+Shift+T 照片跟著音樂快慢：副歌每張 2 拍、主歌 4 拍、前奏尾奏 8 拍，剪接點都在拍子上（再按一次回原本）"),
            ("", "Ctrl+Alt+E 選取的照片平均拉長／縮短，剛好在音樂結束時結束（只選一個 = 同一軌全部；影片不動）"),
            ("工具", "Alt+C 裁切　Ctrl+Alt+→ / ← 旋轉 90°　Ctrl+R 變速　Alt+F 定格　Ctrl+Alt+D 分離音訊"),
            ("", "Ctrl+Shift+M 靜音　Alt+S 防手震　Ctrl+Shift+C 調色　Alt+M 色彩比對　Alt+X 動態追蹤"),
            ("", "Ctrl+G 群組　Ctrl+Alt+G 取消群組　Ctrl+Shift+G 綠幕去背　[ / ] 上一個 / 下一個關鍵影格"),
            ("標記", "M 加標記　Alt+1~8 彩色標記　I / O 入點 / 出點　X 選片段範圍　Shift+X 或 Ctrl+Shift+X 清除範圍"),
            ("素材", "Shift+I 插入（後面往後推）　Shift+O 覆蓋　Alt+R 錄旁白　Ctrl+I 匯入"),
            ("檔案", "Ctrl+N 新專案　Ctrl+O 開啟　Ctrl+S 儲存　Ctrl+Shift+S 另存　Ctrl+E 輸出　F2 改名　F1 說明　Ctrl+F 打字找功能"),
            ("時間軸", "Ctrl+= / Ctrl+- 放大 / 縮小　Shift+Z 或 Ctrl+0 整條放進畫面　Ctrl+滾輪 縮放"),
        ]
        return rows

    def help_text(self):
        """舊的文字說明＋每一版的新功能（tools/write_latest.py 也從這裡抓「新功能」）。"""
        return "\n".join([
            "【剪一支影片】",
            "1. 左邊「素材」按「＋ 匯入素材」，把影片、照片、音樂加進來。",
            "2. 雙擊素材（或拖到下面的軌道）就會放到時間軸。",
            "3. 時間軸上拖曳片段可以移動；拉片段的左右邊可以修剪長短。",
            "4. 紅線是播放位置，按「✂ 剪開」在紅線處剪開，選取後按 Delete 刪除。",
            "5. 點片段，右邊可以調位置、大小、速度、音量、濾鏡、轉場…",
            "6. 在預覽畫面上可以直接拖曳片段、拉角落放大縮小、拉上面的金色圓點旋轉。",
            "7. 左邊「文字」點一個樣式加字幕；「轉場」「濾鏡」「特效」先選片段再點。",
            "8. 按右上角「輸出影片」，選格式後按「開始輸出…」。",
            "",
            "【一鍵做 MV】左邊「一鍵AI」→「一鍵做 MV」，選歌、歌詞、照片資料夾，自動排好。",
            "【只剪音樂】上方按「只剪音樂」，在波形上拖曳選範圍來剪。",
            "【做錯了】按時間軸上面的 ↶ 復原（Ctrl+Z）。專案會自動存檔。",
            "",
            "【v6.2 新功能】",
            "‧ 剪片助手：用平常的話說，例如「阿嬤的臉太暗」「每張停四秒」「第三張放到最前面」。它先說要做什麼，按「好，做」才動手，不喜歡按「改回」。",
            "‧ 全部在這台電腦裡，不上網。簡單的話馬上聽得懂；裝了本機 AI 模型（跟小管家共用同一個），長句子、一次說好幾件事也可以。",
            "‧ 「使用本機 AI 模型」開關在助手最上面，平常關著、不占顯示卡。按「想片名」「寫旁白」「寫歌詞」「翻英文」時才問要不要打開，寫完自動關；也可以自己按開關。",
            "‧ 打開方式：最上面「想做什麼」打字後選「問剪片助手」，或「工具」選單、左邊「AI」分頁。",
            "‧ 改字幕錯字、字幕翻英文、想片名、寫旁白、寫歌詞，都可以在本機做；改錯字會列出來，打勾的才改。",
            "‧ 卡住的時候助手會自己問要不要幫忙：素材忘了排、一直提示要先選、一直復原、工作沒做完。不想看就關掉右下角「使用指引」。",
            "‧ 工作沒做完時用白話說原因；還可以把狀況整理成一段文字，貼給 Claude 修。",
            "‧ 上網前一定先問：說清楚連到哪裡、會不會送出東西。以前每天自動看新版，現在改成你同意才看（設定 → 上網）。",
            "‧ 匯出影片時 AI 會先讓出電腦，匯出完再回來。",
            "",
            "【v6.1 新功能】",
            "‧ 全新首頁：九種影片各有一段會播放的示範，從放照片、製作過程到完成，看一眼就知道會做出什麼；按下去就帶您開始做。",
            "‧ 按「照片變立體」「照片一鍵變漂亮」「說話變字幕」：選好檔案，程式直接幫您做，不用再找按鈕。",
            "‧ 按「套流行範本」「抖音直式短片」「節日祝福影片」：選好照片，馬上看到自己的照片放進範本的樣子，喜歡再做成影片。",
            "‧ 按「★ 做成影片」做好後，中間直接換成您的影片，不會停在示範畫面；直式影片的範本預覽也直接是直式。",
            "‧ 首頁左邊固定選單：新影片、我的影片（有縮圖）、全部範本、學技巧、說明書。",
            "",
            "【v6.0 新功能】",
            "‧ 使用指引：最下面一行會提醒「現在這個怎麼用」，也會看你的影片教技巧；按「教我怎麼做」打開步驟卡，",
            "  可以一步一步做，也可以一起做，不喜歡按一次 Ctrl+Z 全部改回。一共 32 個技巧，學會的可以不再提醒。",
            "‧ 右下角「使用指引」開關：按一下，全部提醒和技巧都關掉，下次打開也維持關著。設定、「說明」選單也有同一個開關。",
            "‧ 最上面「想做什麼」：用平常的話打字就找得到功能，例如「臉太暗」「音樂太長」「怎麼上字幕」（Ctrl+F）。",
            "‧ 開始畫面：打開先選要做哪一種影片，下面可以繼續上次的。換做別支影片時，做到一半的會自動先存好。",
            "‧ AI 分頁先列最常用的和「照片影片有什麼問題」；全部功能按「全部 AI 功能」。",
            "‧ 時間軸工具列：「波紋刪除」改叫「刪除並接上」，三個對齊的按鈕收成「對齊與接合」，復原、重做寫出字來。",
            "‧ AI 健檢（工具選單）：把整支影片看一遍，列出太暗、拍歪、黑邊、黑畫面、直式照片被裁掉、聲音忽大忽小、音樂太長或太短、",
            "  字幕太快、結尾突然停……按確定一次修好，Ctrl+Z 一次改回。拍糊、重複的只選起來，不會自動刪。",
            "‧ AI 判斷準很多：夜景、夕陽剪影、黑底的照片不會再被硬調亮；膚色較深的人不會被當成臉太暗；草地、毛髮不會被當成雜訊抹掉。",
            "‧ 使用說明書：按 F1 打開，有圖、可以捲動、可以搜尋；「說明」選單也能直接看快速鍵、新功能、顯示卡狀態。",
            "‧ 照片很多的影片匯出穩很多：以前每張 4K 照片會多佔約 85MB 記憶體、一直不還，現在有上限，不會越做越慢或當掉。",
            "‧ 剪開更順：有運鏡、關鍵影格、卡拉OK字幕的片段剪開後，動作會接著走，不會跳回去從頭開始。",
            "‧ 分離出來的聲音會一直跟著影片：改長短、變速、Q/W、刪除並接上、插入素材都一起動，不會對不上。",
            "‧ 變慢動作或拉長片段時，後面的片段會自己讓開，不會疊在一起。",
            "‧ 歌詞 MV 有 6 種風格：禪意金光、清新民謠、浪漫花瓣、復古底片、霓虹都市、電影黑邊；選「自動」會看歌詞內容挑。",
            "‧ 影片精靈可以「依照片內容（AI）」分段：自動分成人物、風景、城市與古蹟、美食、寵物。",
            "‧ 工具 ▸ AI 找照片：把時間軸上的美食、人物、風景……照片一次全部選起來。",
            "‧ 字幕表的時間不會再被切成「00:00…」；按 Ctrl+Z 不會再有按了沒反應的時候。",
            "‧ AI 智慧濾鏡（Alt+Shift+C，一鍵 AI 頁「照片小幫手」）：AI 先看懂每張照片是什麼——美食、甜點、咖啡、夜景、夕陽、",
            "  雪景、海邊、山景、花、秋天、人像、合照、寵物、古蹟、星空……再自動套上適合的濾鏡（強度一半，看起來自然）。",
            "  看不出來的、黑白照、自己套過濾鏡的不動；再按一次拿掉。第一次用要下載 AI 模型（約 89MB，只要一次）。",
            "‧ Claude（一鍵 AI 頁最下面）多三種工作：",
            "  「依影片寫歌詞（Suno）」Claude 看懂影片畫面寫一首歌，匯入回覆後歌會出現在「音樂」頁，按「複製歌詞」「複製風格」貼到 Suno；",
            "    在 Suno 下載後，下載資料夾的新歌會自動配上這份歌詞。",
            "  「寫故事旁白」Claude 把影片寫成一個小故事，每段一句旁白字幕放在畫面下方，全文可以拿去錄旁白。",
            "  「改這一段」先選要改的片段（沒選 = 播放位置那一段），寫想怎麼改；Claude 只會改這一段，其他地方保證不動。",
            "",
            "【v5.8 新功能】",
            "‧ 歌詞 MV 匯出後，影片旁邊自動多兩個檔：「_YouTube說明.txt」（標題、說明、章節時間、完整歌詞、照片出處、標籤，",
            "  打開複製貼上就能發布）和「_封面.jpg」（挑最好看的一格加大標題）。",
            "  照片出處：素材資料夾裡放「出處紀錄.csv」或「照片出處.txt」，會自動整理進說明。",
            "‧ 歌詞 MV 也能放影片：自動挑影片裡最精彩、不晃的那幾秒，影片原音關掉（歌在唱）；太短的影片會放慢一點。",
            "",
            "【v5.7 新功能】",
            "‧ 歌詞對時間準很多：AI 把歌詞當提示、一小段一小段聽，再一個字一個字對（同音字也認得），",
            "  字幕唱到哪個字就填成金色。用在「AI 歌詞對時間」、自動成片、影片精靈。",
            "‧ 影片精靈新種類「歌詞 MV」：資料夾放歌、歌詞（跟歌同名的 .txt，一行一句）和照片，按一下就做好：",
            "  逐字卡拉OK字幕（重複的副歌用大金字）、每張照片 AI 3D 動態、柔光轉場、配合亮暗的光效、直的照片依人臉裁好、片頭片尾。",
            "‧ 任何顯示卡都自動分工：分得出獨立顯示卡和內建顯示卡（Intel Arc 也算獨顯），筆電有兩張時自動設定用高效能那張；",
            "  影片編碼先試自己廠牌的（NVIDIA/AMD/Intel）；語音辨識依顯示卡記憶體選模型（大的更準）；",
            "  顯示記憶體小的電腦會少開幾段、少放貼圖，不會塞爆。「說明」視窗最下面看得到這台電腦怎麼分工。",
            "",
            "【v5.6 新功能】",
            "‧ 時間軸直接看得到樣子：文字、字卡、貼圖、灰塵櫻花煙火、效果、濾鏡、範本都畫出圖案，效果和濾鏡套在你自己的照片上。",
            "‧ 轉場框裡是你前後兩段正在換的樣子，每一種都不同，不再全部是同一個圖示。",
            "‧ 轉場長短直接拉：左邊、右邊都能拉，框裡會顯示幾秒；時間軸縮得很小也抓得到。",
            "‧ 轉場放哪裡看得到：拖到接縫左邊＝上一段的結尾、接縫上＝正中間、接縫右邊＝下一段的開頭，放開前會先亮出來。",
            "  之後想改：點轉場，右邊「放在」換一個，或在轉場上按右鍵。以前做的專案，轉場位置不變。",
            "‧ 換場時兩段影片都會繼續動，不會先停在一張畫面上（影片前後要有剪掉的部分可以用）。",
            "‧ 修正：開專案後，時間軸上面那排按鈕有時會擠在一起、字被切到。",
            "",
            "【v5.5 新功能】",
            "‧ 一次匯出好幾支：匯出頁上面「匯出清單」，按「＋ 加入這一支」，同一支可以列好幾種（YouTube、直式、LINE、只要聲音），也可以加別的專案檔。",
            "  勾選後按「開始匯出」就一支接一支做完；檔名打錯或找不到檔案的會標紅、不會匯出，其他照樣做。清單關掉再開還在。",
            "‧ 音量表：時間軸右邊窄窄一條，播放時跟著跳，綠＝剛好、黃＝偏大、紅＝快破音。不想看可以在「檢視」關掉。",
            "‧ 混音台：點音量表（或「檢視」→「混音台」），一軌一條拉桿，也可以直接打數字；「左右」讓聲音偏一邊，「靜」不出聲，「獨」只聽這一軌。",
            "  一鍵調好：說話清楚、音樂為主、各軌一樣大、全部回到 0。播放中調整，放開滑鼠後會重新混音再接著播。",
            "‧ 修正：匯出頁挑封面時，偶爾會讓程式突然關掉的問題。",
            "",
            "【v5.4 新功能】",
            "‧ 會動的圖表：標題 ▸ 字卡 ▸「圖表數據」6 種（長條圖、排行榜、圓餅圖、折線圖、進度圓環、數字跳動）；右邊改字，第一行標題，下面一行一筆「名稱 數字」，負數自動變紅。",
            "‧ 字幕表：按鈕改成有圖示的小卡片；工具 ▸「補滿空白」讓兩句中間不會閃一下。",
            "‧ 剪同款：格子和按鈕排緊，示範畫面變大，左邊素材區不會再被擠窄。",
            "‧ 素材區重新排緊（v5.3）：縮圖小一點、一排放更多張，每個縮圖用不同的漂亮照片，滑鼠移上去才播放；按鈕改成一行三張小卡片。",
            "",
            "【v5.3 新功能】",
            "‧ 左邊素材區重新排緊（像 Filmora）：縮圖小一點、一排放更多張、剛好排滿；大黃字提示拿掉，「套用全部」縮小放在搜尋框旁邊。",
            "‧ 每個縮圖都用不同的漂亮照片（新增 59 張免費 CC0：熱氣球、極光、珊瑚、威尼斯、櫻花…）；轉場是兩張不同照片正在換，文字和貼圖用深色底。",
            "‧ 縮圖平常不動，滑鼠移上去才播放；算過的會存起來，下次打開馬上看得到。",
            "‧ 字幕表、匯入字幕檔、AI 聽寫字幕，還有 AI 頁、素材頁、音樂頁的按鈕，都改成有小圖示的卡片，一行三張。",
            "‧ AI 頁左邊有分類（修畫面、人臉整理、聲音、畫面…），點一下就跳到那一組；「自動成片」按搜尋框旁邊的 ★ 打開。",
            "",
            "【v5.2 新功能】",
            "‧ （照 Filmora 補上以前沒有、又不用花錢的功能）",
            "‧ 等化器：選音樂或聲音片段，右邊「音訊」→「等化器」：人聲清晰、低音加強、去掉嗡嗡聲、收音機、演唱會現場…",
            "‧ 聲音對齊（Alt+Shift+Y）：手機和相機各錄一段，選兩段按一下，照聲音自動對齊時間（一鍵AI 頁「音樂小幫手」也有）。",
            "‧ 音樂接長：歌比影片短時按 Ctrl+Shift+E，副歌自動多唱幾次、結尾照原本的歌唱完（歌太長時還是照舊在中間剪短）。",
            "‧ 章節進度條：匯出設定「章節進度條：加在畫面最下面」，依標記或章節字卡在下面畫一段一段的進度條和章節名稱。",
            "‧ 去閃爍：日光燈下拍的影片一閃一閃，右邊「修飾」→「去閃爍」打勾。",
            "‧ 軌道遮罩：右邊「合成」→「軌道遮罩」，用正上方那一軌的文字或圖形當形狀，只露出形狀裡面的畫面。",
            "",
            "【v5.1 新功能】",
            "‧ （v4.15～v4.22 的總整理）",
            "‧ 整個畫面改成 Filmora 的樣子，字和按鈕變大；大螢幕（例如 2560×1440）自動放大，「版面 ▾」或設定可以自己調。",
            "‧ 左邊素材區：上面 9 個大圖示分頁（媒體、音訊、標題、轉場、效果、濾鏡、貼圖、範本、AI），左邊分類、上面搜尋。",
            "‧ 轉場：從轉場頁拖到兩段中間的接縫；接縫上的青綠小方塊點一下就能改種類、長度，也可以套用到全部接縫或拿掉。",
            "‧ 右邊屬性：大分頁＋小分頁、可以收起來的區塊（勾＝開關）、拉桿＋數字、◇ 記關鍵影格、AI 分頁；右上角可換回「完整表格」。",
            "‧ 匯出：整頁的匯出畫面，左邊選要放到哪裡，中間直接改檔名和資料夾，右邊封面、預估大小時間、輸出前檢查，進度可以停止。",
            "‧ 顯示卡幫忙算畫面：放照片影片、44 種轉場、調色、混合模式、預覽，都在顯示卡上做（量過比較快才用，出問題自動改回 CPU）。",
            "",
            "【v4.22 新功能】",
            "‧ 顯示卡幫更多忙：輸出時畫面在顯示卡上直接轉成影片格式再交給編碼器（只拿回一半的資料，CPU 不用再轉一次）。",
            "‧ 預覽畫面也讓顯示卡放照片影片、疊畫面、做常用轉場（這台量過比較快才用；匯出設定「算畫面用顯示卡：不使用」就全部不用）。",
            "‧ 說明視窗最下面多寫「預覽畫面」用的是顯示卡還是 CPU。",
            "",
            "【v4.21 新功能】",
            "‧ 按右上角「匯出」不再是小表格：整個畫面換成匯出頁（跟 Filmora 一樣），按「← 回到剪輯」回來。",
            "‧ 左邊選要放到哪裡（存到電腦、YouTube、抖音、Facebook/IG、LINE、電視、高畫質保存、只要聲音、GIF），設定自動帶好。",
            "‧ 中間可以直接打檔名、選保存的資料夾（不用再跳存檔視窗）；右邊有封面、尺寸、時長、預估大小和時間、顯示卡幫忙做什麼、輸出前檢查。",
            "‧ 匯出時這一頁顯示進度、已花時間、還要多久，可以停止；完成後按「打開資料夾」。匯出設定會記住，下次打開還在。",
            "",
            "【v4.20 新功能】",
            "‧ 右邊屬性改成 Filmora 的樣子：上面大分頁（照片／影片、音訊、調色、變速、動畫、AI），下面小分頁（基本／遮罩／修飾）。",
            "‧ 每一區（變形、合成、裁切、動態效果…）點標題可以收起來／打開；前面的勾＝打開或關掉（取消勾回到預設，再勾回來還原）。",
            "‧ 數字旁邊有拉桿可以拖，也可以直接打數字（Enter 跳下一格，最後一格會跳到下一區）；滑鼠滾輪不會改到值。",
            "‧ 每一列右邊的 ◇ 點一下＝在播放位置記一個關鍵影格（◆＝這裡已經有）。AI 分頁可以直接按照片小幫手。",
            "‧ 右上角「完整表格」可以換回原本一整張表的看法。",
            "",
            "【v4.19 新功能】",
            "‧ 顯示卡再多做一些：全部 9 種混合模式（變亮、變暗、加亮、差異、疊加、柔光也可以了）、",
            "  只有調色的「調整圖層」、再 19 種轉場（直向百葉窗、棋盤格、愛心/星形展開、時鐘擦除、墨水暈開、煙霧溶解、",
            "  方格擴散、圓點、斜線條、十字展開、波浪、三角擦除、像素溶解、顆粒溶解、閃黑、頁面滑出、四塊分割、對角分割，共 44 種）、「模糊背景」照片影片，輸出時都在顯示卡上疊。",
            "",
            "【v4.18 新功能】",
            "‧ 顯示卡幫忙的事變多了：常用的 25 種轉場（淡入淡出、黑場/白場、閃白、滑入、推、擦除、圓形、菱形、放大/縮小/旋轉進入、百葉窗、開門）",
            "  和影片的調色（亮度、對比、亮部暗部、色溫、色調、飽和、暗角、10 種內建調色表 LUT）輸出時都在顯示卡上算，畫面跟 CPU 算的一樣。",
            "  比較特別的轉場、特效、爆款場景還是 CPU 算；開程式時會重新比一次（約幾秒），出問題自動改回 CPU。",
            "",
            "【v4.17 新功能】",
            "‧ 轉場用法跟 Filmora 一樣：從左邊「轉場」頁把縮圖拖到時間軸上兩段影片中間的接縫（接縫會發亮），放開就套用。",
            "‧ 接縫上會出現轉場框：點它，右邊變成「轉場」，可以改種類、長度，或按「套用到全部接縫」「拿掉這個轉場」。",
            "‧ 小方塊右邊那條線可以拖，直接改轉場長度；選著小方塊按 Delete 拿掉、右鍵有選單；選著小方塊時在轉場頁雙擊就換成那一種。",
            "",
            "【v4.16 新功能】",
            "‧ 輸出時「放照片影片到畫面上、一層一層疊起來」改用顯示卡（OpenGL）算，CPU 輕鬆很多。",
            "  第一次開程式會先比一次：畫面跟 CPU 算的一樣、而且比較快才用；出任何問題自動改回 CPU，影片一定輸出得出來。",
            "  匯出設定「算畫面用顯示卡」可以選「不使用」。說明視窗最下面看得到這台電腦有沒有用。",
            "",
            "【v4.15 新功能】",
            "‧ 左邊素材區改成 Filmora 的樣子：上面 9 個大圖示分頁（媒體、音訊、標題、轉場、效果、濾鏡、貼圖、範本、AI），",
            "  每一頁左邊是分類（點了展開，有我的最愛、最近用過），上面可以搜尋；轉場也分好類了（基礎溶解、推移、擦除、3D…）。",
            "‧ 字和按鈕變大：預設字體「標準」，大螢幕（例如 2560×1440）自動放大到跟 Filmora 差不多；「版面 ▾」或設定裡可以自己調（介面縮放到 200%）。",
            "‧ 縮圖變大；左邊素材區預設寬一點；右上角「輸出影片」改叫「匯出」。",
            "‧ 輸出完成時會說「最花時間」的是哪幾樣（例如 元素「太陽光束」45%），想輸出快一點可以從那裡下手。",
            "",
            "【v4.14 新功能】",
            "‧ 輸出時讓顯示卡多幫忙：內附的 ffmpeg 換成 8.1 版，GTX 10 系列（例如 GTX 1050 Ti）也能用顯示卡壓縮影片（NVENC）；",
            "  720p 以上的影片素材改用顯示卡解碼；模糊、縮放、移動旋轉、扭曲每一種分開量，顯示卡比較快的就交給顯示卡。",
            "‧ 顯示卡編碼器開不起來時，會直接說原因（例如「NVIDIA 顯示卡驅動程式要 570 版以上」）。說明視窗最下面看得到各項分工。",
            "",
            "【v4.13 新功能】",
            "‧ 影片精靈：左邊「一鍵AI」頁最上面的金色按鈕。選一個資料夾（旅遊、家庭聚會、生日、婚禮、孩子成長、工作專案、活動紀錄…），",
            "  右邊一格一格選：影片種類、分段方式（依日期和地點／依子資料夾／依拍攝時間／不分段）、長度、比例、風格、音樂、片名。",
            "  自動看素材、分段（不要的那段取消勾選），按「★ 做成影片」：照分段排好、每段加標題、跟著音樂節拍、剪成要的長度、AI 修圖，",
            "  放在時間軸上可以再自己改；Ctrl+Z 一次就回到做之前。沒有音樂會照影片種類自動產生配樂。",
            "",
            "【v4.12 新功能】",
            "‧ 左邊「一鍵AI」頁最上面多了「照片小幫手」和「音樂小幫手」：以前只能按快速鍵的 AI 功能（補光、白平衡、美顏、臉部對齊、",
            "  人臉馬賽克、挑連拍、卡點閃光、音樂配影片長度…）現在都有按鈕，按一下套用、再按一下改回，按鈕下面的小字就是快速鍵。",
            "‧ 「一鍵AI」頁比較窄的時候按鈕自動排成一欄，字不會被切掉。",
            "",
            "【v4.11 新功能】",
            "‧ 新轉場「流星劃過」：一顆流星拖著長尾巴從左上劃到右下，旁邊撒小星光，劃過的地方就換成下一段（共 106 種轉場）。",
            "",
            "【v4.10 新功能】",
            "‧ 新快速鍵 Alt+Shift+A 一鍵 AI 修圖：選好照片和影片（沒選 = 全部）按一下，AI 白平衡、去霧、補光、降噪、清晰、鮮豔一次做完，",
            "  每一樣都只修需要修的（偏黃的才校色、有霧的才去霧、有顆粒的才降噪、有點糊又不吵的才加銳利…），乾淨漂亮的照片不動。",
            "  Ctrl+Z 一次就全部復原；再按一次 Alt+Shift+A 全部拿掉。",
            "",
            "【v4.9 新功能】",
            "‧ 新轉場「散景光斑」（共 105 種）：像相機失焦拍夜景的光點，一顆顆圓圓的暖色光斑浮出來、畫面變朦朧，",
            "  最亮的時候換到下一段，光斑再慢慢淡掉、畫面對焦回來。婚禮、生日、聖誕、浪漫的影片很適合。",
            "",
            "【v4.8 新功能】",
            "‧ 新快速鍵 Alt+Shift+V AI 鮮豔：陰天、逆光、舊手機拍得「灰灰淡淡」的照片和影片，AI 看出顏色有多淡，",
            "  自動加飽和度讓顏色漂亮（越淡加越多；人像少加一點，臉不會變紅）；黑白照、夜景、本來就鮮豔的、自己調過或套了濾鏡的不動。",
            "  沒選 = 全部，再按一次拿掉。",
            "",
            "【v4.7 新功能】",
            "‧ 爆款新場景「河燈祈福」＋範本「河燈祈福」（節日祝福，共 264 款）：月光下的夜晚河面漂著一盞盞蓮花小河燈，",
            "  一盞大的紙燈箱河燈漂到中間，燈箱上透著燭光的就是照片，水裡有搖晃的倒影、上面寫一句（願平安、想念你…），",
            "  看完往右漂走、下一盞從左邊漂進來（有水聲；配樂自動選東方古風）。",
            "",
            "【v4.6 新功能】",
            "‧ 新快速鍵 Alt+Shift+N AI 降噪：夜景、室內暗處、演唱會、舊手機拍出來「沙沙的顆粒、紅紅綠綠的斑點」，",
            "  AI 看出顆粒有多少，自動加「畫面降噪」（顆粒越多加越多；顏色斑點整個去掉，人臉、文字的邊緣不會糊）；乾淨的照片不動。",
            "  沒選 = 全部，再按一次拿掉。右邊屬性「濾鏡與調色」多一列「畫面降噪」可以自己調。",
            "",
            "【v4.5 新功能】",
            "‧ 爆款新場景「夏日風鈴」＋範本「夏日風鈴」（生活 Vlog，共 263 款）：夏天的屋簷下掛著玻璃風鈴（金魚、小花），",
            "  下面吊著一張和紙照片卡跟著風輕輕擺，換張時一陣風「叮鈴」吹來、照片卡翻到下一張，下面寫一句。新音效「夏日風鈴」。",
            "",
            "【v4.4 新功能】",
            "‧ 新快速鍵 Alt+Shift+H AI 去霧：山上、海邊、隔著玻璃、起霧天拍的「灰灰白白、霧濛濛」照片和影片，",
            "  AI 看出霧有多濃，自動調亮度、對比、飽和把黑色拉回來、顏色變清楚；本來就清楚的、夜景、雪地、沙灘不動。再按一次拿掉。",
            "",
            "【v4.3 新功能】",
            "‧ 新快速鍵 Alt+Shift+S AI 清晰：對焦有點不準、手機放大拍、翻拍舊照片這種「有點糊」的照片和影片，",
            "  AI 看出糊的程度自動加「銳利」（越糊加越多）；本來就清楚的不動，夜景、暗處雜訊多的也不動（加了顆粒會更明顯）。再按一次拿掉。",
            "",
            "【v4.2 新功能】",
            "‧ 爆款新場景「撲克魔術」＋範本「撲克魔術」（生活 Vlog，共 262 款）：魔術師的綠絨布桌、一把扇形撲克牌，",
            "  一張牌飛到正中間「啪」翻面，牌面就是照片（角落有 A♥、K♠），金色星光一閃、下面寫一句話，看完牌飛走換下一張。",
            "",
            "【v4.1 新功能】",
            "‧ 新快速鍵 Alt+Shift+W AI 白平衡：室內燈泡拍得黃黃的、陰天陰影下藍藍的、日光燈下綠綠的照片和影片，",
            "  AI 找出畫面裡「應該是白色、灰色」的地方，自動把顏色調回自然（留一點原本的氣氛）；夕陽、夜景、霓虹這種本來就很多顏色的不動。",
            "  沒選 = 全部，再按一次拿掉。",
            "‧ 爆款新場景「照片長廊」＋範本「回憶長廊」（照片牆，共 261 款）：走在溫暖的長廊裡，兩邊牆上掛著木框照片，",
            "  走到下一張就停下來，照片從牆上飄出來轉正放大到眼前、下面小牌子寫一句話，看完飄回牆上繼續往前走（有腳步聲）。",
            "",
            "【v4.0 新功能】",
            "‧ 這一版是 v3.76～v3.101 的總和（12/16～12/18 每天加的），重點：",
            "‧ 照片小幫手新快速鍵：Alt+Shift+F 臉部對齊（孩子長大影片，每張的眼睛在同一個位置）、Alt+Shift+M AI 人臉馬賽克（影片會跟著蓋）、",
            "  Alt+Shift+B 自然美顏、Alt+Shift+P 直式照片兩張並排（橫式影片）、Ctrl+Shift+Y 文字卡對拍子。",
            "‧ 聲音更乾淨：剪在聲音中間的地方自動去掉「啪」一聲。",
            "‧ 爆款新場景 15 個（共 218、範本 260 款）：年度報告（照片算出的年度統計，年底最適合）、回憶上色、幻燈片、出發看板、",
            "  限時動態、電影預告、形狀卡點、單車兜風、紙船漂流、燈塔夜航、冰封回憶、甜筒冰淇淋、雨中撐傘、熱可可、衝浪板。",
            "‧ 新配樂：搖籃曲、藍調搖擺、雷鬼假期（共 24 種）；新轉場：彩紙噴發、燈塔光掃、融化滴落、熱氣蒸散（共 104）；",
            "  新元素：彩紙砲；音效 175 種；字卡「冬至快樂」；照片 GPS 認得的地名 191 個（九份、淡水、礁溪、清境…）。",
            "",
            "【v3.101 新功能】",
            "‧ 爆款新場景「年度報告」＋範本「年度報告」（年度回顧，共 260 款）：年底最適合！6 張彩色卡片——年份大字、",
            "  「這一年留下了 N 個回憶」（數字跳上去）、「去了幾個地方」（照片 GPS 自動認城市）、「最常出門的月份」（照片拍攝月份的長條圖）、",
            "  年度最愛的一張、「明年繼續精彩」。數字都是從你的照片真的算出來的。",
            "",
            "【v3.100 新功能】",
            "‧ 新配樂「搖籃曲」（音樂頁「♪ 產生配樂」，共 24 種）：音樂盒般的鐘琴三拍子、輕輕的低音、沒有鼓，寶寶、滿月、週歲最適合；",
            "  範本「寶寶誕生卡」沒有音樂時會自動用它。",
            "",
            "【v3.99 新功能】",
            "‧ 新元素「彩紙砲」（元素頁 → 粒子，共 131 種）：兩邊下角的彩紙砲每 3 秒「砰」一聲噴出滿滿彩紙，翻面、轉圈、慢慢飄下來，",
            "  疊在生日、畢業、過年的照片上最熱鬧（可以換主色）。",
            "",
            "【v3.98 新功能】",
            "‧ 照片有 GPS 時認得的地名從 153 個增加到 191 個：台灣常去的景點（九份、淡水、北投、礁溪、清境、合歡山、鹿港、溪頭、",
            "  奮起湖、安平、旗津、小琉球、恆春、知本、池上、三仙台、七星潭…）和北海道富良野、美瑛、白川鄉、石垣島等，旅行字卡、日期地點更準。",
            "",
            "【v3.97 新功能】",
            "‧ 爆款新場景「電影預告」＋範本「電影預告片」（電影大片，共 259 款）：像電影預告片——黑畫面一句大字（字距很開、慢慢放大）、",
            "  再接寬銀幕的照片（上下黑邊、電影調色、一道光掃過），每句「轟」一聲重低音，最後「敬請期待 COMING SOON」。",
            "",
            "【v3.96 新功能】",
            "‧ 爆款新場景「形狀卡點」＋範本「形狀卡點」（蒙版變裝，共 258 款）：亮色背景上，照片放在大大的圓形、愛心、星星、六角形裡輪流出現，",
            "  白框＋彩色影子，跟著拍子蹦一下，形狀轉一圈縮掉、下一個顏色從中間擴散出來，上面一個大字。",
            "",
            "【v3.95 新功能】",
            "‧ 爆款新場景「幻燈片」＋範本「老幻燈片」（停格翻頁，共 257 款）：暗暗的客廳，老式幻燈機的光束打到拉下來的布幕上（光裡有灰塵在飄），",
            "  換片「喀嚓」一聲、舊片推出去、新片推進來，先模糊再對焦清楚，下面寫「No.01 一句話」。新音效「幻燈機」（共 175）。",
            "",
            "【v3.94 新功能】",
            "‧ 爆款新場景「回憶上色」＋範本「回憶上色」（今昔對比，共 256 款）：照片先變成泛黃的老照片（顆粒、刮痕、右下角橘色的相機日期），",
            "  顏色從中間像墨水一樣暈開，整張變回鮮豔的彩色、日期變成今年，再寫一句。爸媽年輕時的照片、老照片最有感覺。",
            "",
            "【v3.93 新功能】",
            "‧ 新快速鍵 Alt+Shift+P 直式照片並排：手機直著拍的照片放進橫式影片，兩邊不再空空的或被切掉頭——",
            "  連在一起的兩張直式照片自動左右並排（各佔一半、AI 避開人臉來裁），轉場也會一起做；總長度不變，再按一次改回。",
            "",
            "【v3.92 新功能】",
            "‧ 爆款新場景「出發看板」＋範本「機場出發」（旅行回憶，共 255 款）：機場的翻牌看板「啪啦啪啦」翻出每一班的時間、目的地、登機門，",
            "  輪到哪一班那一排就亮起來閃「登機中」，旁邊的照片換成那個地方；照片有 GPS 會自動換成真的城市。新音效「翻牌看板」（共 174）。",
            "",
            "【v3.91 新功能】",
            "‧ 新配樂「藍調搖擺」（音樂頁「♪ 產生配樂」，共 23 種）：十二小節藍調、三連音搖擺節奏、吉他七和弦短刷、Boogie 走路低音，",
            "  開車兜風、老朋友聚會、懷舊酒館的感覺；範本「公路旅行」沒有音樂時會自動用它。",
            "",
            "【v3.90 新功能】",
            "‧ 新轉場「彩紙噴發」（共 104）：兩邊下角的彩紙砲「砰」一聲噴出滿滿的彩紙，會翻面、轉圈、慢慢飄下來，",
            "  彩紙最多的時候換成下一段（生日、畢業、婚禮、過年最適合）。",
            "",
            "【v3.89 新功能】",
            "‧ 新快速鍵 Alt+Shift+B 人像自動美顏：AI 找出有人臉的照片和影片，自動加輕輕的磨皮和提亮（只動皮膚），",
            "  風景、遠遠的人不動，自己調過美顏的也不動；再按一次拿掉。",
            "",
            "【v3.88 新功能】",
            "‧ 爆款新場景「限時動態」＋範本「限時動態」（生活 Vlog，共 254 款）：像手機的限時動態，最上面一格一格的進度條、頭像和名字，",
            "  照片填滿慢慢推近，跳出白底文字貼紙，愛心變紅、小愛心往上飄，像點一下切到下一張；直式短影音最好看（橫式會放一個直式畫面在中間）。",
            "  新音效「按讚愛心」（共 173）。",
            "",
            "【v3.87 新功能】",
            "‧ 新快速鍵 Alt+Shift+M AI 人臉馬賽克：選好照片或影片按一下，AI 自動找出畫面裡所有人臉打上馬賽克（路人、別人家的小朋友），",
            "  影片裡的人走動也會跟著蓋住；再按一次改成柔和的模糊，第三次拿掉。輸出影片也一樣有。",
            "",
            "【v3.86 新功能】",
            "‧ 新快速鍵 Alt+Shift+F 臉部對齊（做「孩子長大」「一年一張」影片最好用）：AI 找每張照片的兩隻眼睛，",
            "  自動放大、移動、轉正，讓每張的眼睛都在畫面同一個地方、一樣大，換照片時臉不會跳來跳去；照片一定蓋滿畫面不露黑邊。",
            "  找不到眼睛（側臉、太小）的照片不動。再按一次改回。",
            "",
            "【v3.85 新功能】",
            "‧ 爆款新場景「單車兜風」＋範本「單車兜風」（旅行回憶，共 253 款）：鄉間小路上騎著腳踏車，天空、山丘、柵欄一層層往後捲，",
            "  輪子和踏板跟著轉；路邊的照片看板一塊塊經過，經過時停一下寫一句。新音效「單車鈴鐺」（共 172，叮鈴叮鈴＋飛輪答答答）。",
            "‧ 聲音更乾淨：聲音剪在中間的地方（分割、裁切過的音樂和影片原音）自動加極短的淡入淡出，不會再「啪」一聲；",
            "  同一段聲音連續切開的接點不加，聽起來跟沒切一樣。",
            "",
            "【v3.84 新功能】",
            "‧ 爆款新場景「紙船漂流」＋範本「紙船漂流」（寶貝成長，共 252 款）：白天的小河上，一艘紙船漂進來，桅杆上掛著小小的照片旗子，",
            "  船停在中間時照片長大成相片卡、寫一句，再縮回去漂走，下一艘不同顏色的紙船漂進來。新音效「紙船漂流」（共 171，水聲＋水滴）。",
            "",
            "【v3.83 新功能】",
            "‧ 爆款新場景「燈塔夜航」＋範本「燈塔夜航」（生活 Vlog，共 251 款）：夜晚的海邊，紅白條紋燈塔的光繞著轉，",
            "  掃到暗暗的照片時照片「亮」起來、暖光一閃，寫一句；光轉走後慢慢暗下去換下一張。新音效「燈塔霧笛」（共 170）。",
            "‧ 新轉場「燈塔光掃」（共 103）：一道暖黃色的光從左邊射出來由上往下掃，光掃過的地方變成下一段。",
            "",
            "【v3.82 新功能】",
            "‧ 爆款新場景「冰封回憶」＋範本「冰封回憶」（生活 Vlog，共 250 款）：冰藍色冰洞裡，照片被凍在結霜的冰塊裡，「喀」一聲裂開、",
            "  碎冰往下掉，露出清楚的照片；下一張前霜又從四邊爬上來把照片凍住。新音效「冰塊碎裂」（共 169，喀啦、嘩啦叮叮）。",
            "",
            "【v3.81 新功能】",
            "‧ 新字卡「冬至快樂」（祝福賀卡，共 84）：一碗紅豆湯彈上來，湯圓一顆一顆跳進碗裡、冒熱氣，「冬至快樂」字一個一個跳出來。",
            "‧ 自動成片認得冬至：照片大多在冬至當天拍的，會自動挑「冬至湯圓」或「暖暖毛線」範本。",
            "",
            "【v3.80 新功能】",
            "‧ 爆款新場景「冰淇淋甜筒」＋範本「甜筒冰淇淋」（生活 Vlog，共 249 款）：粉色條紋遮雨棚的冰淇淋店，一球冰淇淋「咚」地掉在餅乾甜筒上彈一下，",
            "  冰淇淋球裡就是照片，彩色糖粒噴出來、慢慢融化往下滴，頂上一顆櫻桃；下一張時舊的那球被挖走。新音效「冰淇淋」（共 168，啵～咚、沙啦啦）。",
            "‧ 新轉場「融化滴落」（共 102）：下一段像冰淇淋融化一樣，從上面一條一條圓圓的往下滴、流下來蓋住畫面。",
            "‧ 「雨中撐傘」場景畫得快 6 倍（輸出比較快）。",
            "",
            "【v3.79 新功能】",
            "‧ 爆款新場景「雨中撐傘」＋範本「雨中撐傘」（生活 Vlog，共 248 款）：下雨的夜晚街頭，一把傘「啪」地撐開，傘面就是照片，",
            "  雨滴打在傘上濺起來，下一張時舊的傘被風吹走、新的傘再撐開，地上有倒影和漣漪。新音效「撐傘」（共 167，咻～啪、滴滴答答）。",
            "",
            "【v3.78 新功能】",
            "‧ 爆款新場景「熱可可」＋範本「暖暖熱可可」（生活 Vlog，共 247 款）：下雪的窗邊一杯冒熱氣的紅色馬克杯，棉花糖「咚」掉進去，",
            "  照片跟著熱氣從杯口飄上來變成拍立得，上一張像熱氣一樣往上飄走，窗上小燈一閃一閃。新音效「熱可可」（共 166，咚～叮叮）。",
            "‧ 新轉場「熱氣蒸散」（共 101）：畫面像熱空氣一樣波動，暖白色蒸氣從下面冒上來，散開時換到下一段。",
            "",
            "【v3.77 新功能】",
            "‧ 新快速鍵 Ctrl+Shift+Y 文字卡拍子：標題、字卡、大字的出現和消失自動對齊音樂拍子（強拍優先，前後 0.35 秒內），",
            "  字跟著節奏跳出來更有感覺。有選就做選取的文字，沒選就做全部（字幕軌不動）。再按一次改回。",
            "",
            "【v3.76 新功能】",
            "‧ 爆款新場景「衝浪板」＋範本「衝浪假期」（旅行回憶，共 246 款）：夕陽海灘上一塊塊衝浪板滑進來插在沙灘上，板子上印的就是照片，",
            "  沙子噴起來、舊的板子往旁邊排。新音效「衝浪板」（共 165，唰～噗）。",
            "‧ 新配樂風格「雷鬼假期」（共 22 種）：吉他 2、4 拍短刷、風琴反拍、口風琴旋律、One Drop 鼓；海島、衝浪範本自動用它。",
            "",
            "【v3.75 新功能】",
            "‧ 爆款新場景「照片方塊」（照片牆）：柔和散景裡一顆照片做成的立體方塊浮在半空，每一面一張照片，播完就轉 90 度換下一面。",
            "‧ 爆款新場景「福到了」（節日祝福，過年照片自動成片也會挑到）：紅色大門上倒貼的菱形福字一翻面就變成照片，金粉灑出來、",
            "  寫一句祝福，兩邊紅燈籠晃呀晃。場景共 203、爆款範本共 245 款；新音效「方塊翻轉」「福到了」（共 164）。",
            "",
            "【v3.74 新功能】",
            "‧ 新快速鍵 Ctrl+Shift+Q 字幕躲開手機介面：直式影片放到抖音／Shorts／Reels 時，下面的說明文字、右邊的按讚按鈕、上面的標籤",
            "  會擋住字。按一下，太下面、太右邊、太上面的字幕和標題自動移到安全的地方（有關鍵影格的不動）。再按一次改回。",
            "",
            "【v3.73 新功能】",
            "‧ 爆款新場景「烤餅乾」（共 201）＋範本「一起烤餅乾」（生活 Vlog，共 243 款）：撒了麵粉的木砧板上，愛心、星星、小樹形狀的",
            "  餅乾模壓下去再拿起來，壓出來的餅乾裡就是照片，白色糖霜畫一圈、寫一句，烤好的餅乾一片片放到旁邊盤子上。",
            "  新音效「烤餅乾」（共 162，咚～啵～烤箱叮），配樂溫馨木吉他。",
            "",
            "【v3.72 新功能】",
            "‧ 爆款新場景「立體賀卡」（共 200）＋範本「立體賀卡」（節日祝福，共 242 款，聖誕節照片自動成片也會挑到）：",
            "  溫暖燈光下一張賀卡慢慢打開，照片和小松樹、金色星星跟著立起來，下面寫一句祝福，再闔上打開下一張；",
            "  直式（手機）是上下打開，照片比較大。字的第一段寫在封面。新音效「賀卡打開」（共 161，像音樂卡片的叮鈴鈴），配樂聖誕鈴聲。",
            "",
            "【v3.71 新功能】",
            "‧ 爆款新場景「新年願望清單」（共 199）＋範本「新年願望清單」（節日祝福，共 241 款，跨年的照片自動成片也會挑到）：",
            "  木桌上一本線圈筆記本寫著明年的願望清單，一條一條打勾、螢光筆畫過去，旁邊用紙膠帶貼上照片，一條換一張。",
            "  字的第一段是標題（{next} 會自動變成明年），後面一條一個願望。新音效「筆打勾」（共 160），配樂新年倒數。",
            "‧ 新快速鍵 Ctrl+Shift+W 自動裁掉黑邊：直式影片放進橫式、老電影上下黑邊、錄影截圖的黑框，找出來裁掉、畫面放大填好。",
            "  上下（左右）一對黑邊才算，只是天空比較暗的照片不會被裁。再按一次改回。",
            "",
            "【v3.70 新功能】",
            "‧ 爆款新場景「千紙鶴」（共 198）＋範本「千紙鶴祝福」（節日祝福，共 240 款）：暖暖的房間掛滿一串串彩色千紙鶴，",
            "  一隻紙鶴拍著翅膀飛到中間、攤開成色紙，翻過來是照片，下面寫一句祝福，再摺回紙鶴飛走。新音效「紙鶴展翅」（共 159），配樂感人鋼琴。",
            "‧ 新快速鍵 Ctrl+Shift+I 無聊段落自動快轉：影片裡畫面不動、又沒聲音沒人臉的地方（2.5 秒以上，例如等人、鏡頭放著沒動），",
            "  自動變 3 倍速、前後慢慢加減速，其他地方原速，後面片段跟著往前接。再按一次改回原本。",
            "‧ 新轉場「摺紙對摺」（共 100）：畫面像一張紙，右半邊往左摺過去看到米白紙背，下一段再從摺起來的樣子攤開。",
            "",
            "【v3.69 新功能】",
            "‧ 爆款新場景「玩具小火車」（共 197）＋範本「玩具小火車」（寶貝成長，共 239 款）：遊戲房的木軌道上，紅色小火車拉著彩色車廂開進來，",
            "  每節車廂載一張拍立得，停下來時照片跳起來放大、下面手寫一句，再嘟嘟開往下一站。新音效「玩具火車」（共 158），配樂可愛童趣。",
            "‧ 新轉場「泡泡升起」（共 99）：一顆顆泡泡從下面冒上來，泡泡裡面就是下一段，最後泡泡變大連成一片換過去。",
            "‧ 新快速鍵 Ctrl+Shift+U 找出曝光壞掉的照片：口袋誤拍幾乎全黑、對著太陽大半白掉的照片／影片會被選起來，按 Delete 就能刪",
            "  （只是有點暗、有點亮的不算，那種按 Ctrl+Shift+A AI 補光就好）。",
            "",
            "【v3.68 新功能】",
            "‧ 爆款新場景「種子開花」（共 196）＋範本「種子開花」（寶貝成長，共 238 款）：陽光灑進來的窗台，陶土花盆裡小芽冒出來、",
            "  長高、長出兩片葉子，花苞打開，花心是一張圓形照片，小木牌寫一句，下一盆滑進來。新音效「發芽開花」（共 157），配樂可愛童趣。",
            "‧ 新轉場「花瓣飄過」（共 98）：一陣風把粉紅花瓣從左吹到右，花瓣最密的地方換成下一段，花瓣邊轉邊飄走。",
            "",
            "【v3.67 新功能】",
            "‧ 新快速鍵 Ctrl+Shift+V 分散相似照片：同一個地方連拍好幾張、排在一起看起來很重複，按一下就把很像的拆開，",
            "  其他照片的先後順序盡量不動（只選一個 = 同一軌全部；轉場、空白留在原位，Ctrl+Z 復原）。",
            "‧ 爆款新場景「爆米花」（共 195）＋範本「電影爆米花」（生活 Vlog，共 237 款）：電影院大廳紅絨布幕、跑馬燈招牌燈泡一圈圈跑，",
            "  紅白條紋爆米花桶「砰砰」噴出爆米花，照片卡從爆米花堆裡彈出來，招牌寫一句。新音效「爆米花」（共 156），配樂輕快流行。",
            "‧ 新轉場「拉鍊拉開」（共 97）：拉鍊從上面拉到下面，前一段從中間裂成 V 字往兩邊分開（邊上一排金屬齒），露出下一段。",
            "",
            "【v3.66 新功能】",
            "‧ 爆款新場景「珍珠奶茶」（共 194）＋範本「來杯珍奶」（生活 Vlog，共 236 款）：手搖飲料店櫃台，一杯杯珍奶滑進來，",
            "  杯子上的貼紙是照片，粗吸管「啵」一聲戳進封膜、珍珠彈一下，小黑板寫一句。新音效「珍奶戳吸管」（共 155），配樂輕快流行。",
            "",
            "【v3.65 新功能】",
            "‧ 新快速鍵 Ctrl+Shift+A AI 補光：看每張照片／影片的光線——逆光人臉黑黑的會把暗部提亮、亮的天空壓下來，",
            "  整張太暗的提亮，天空過曝的壓下來，正常的不動（沒選 = 全部；再按一次拿掉，Ctrl+Z 也能復原）。",
            "‧ 爆款新場景「老照相館」（共 193）＋範本「老照相館」（節日祝福，共 235 款）：布幕背景、紅絨布簾、木頭老相機，",
            "  鎂光燈「噗」一閃冒煙，照片在相紙卡的橢圓框裡從泛黃慢慢顯出顏色。新音效「鎂光燈」（共 154），配樂懷舊華爾茲，過年照片自動成片也會挑到。",
            "",
            "【v3.64 新功能】",
            "‧ 爆款新場景「聖誕花圈」（共 192）＋範本「聖誕花圈」（節日祝福，共 234 款）：雪夜裡紅色大門掛著松枝花圈，",
            "  照片在花圈中間、小燈一閃一閃，花圈翻一圈換下一張，金色緞帶寫一句，外面飄雪。聖誕節照片自動成片也會挑到它。",
            "",
            "【v3.63 新功能】",
            "‧ 爆款新場景「拉麵店」（共 191）＋範本「拉麵店」（生活 Vlog，共 233 款）：從上面看一大碗拉麵（叉燒、溏心蛋、魚板、海苔），",
            "  筷子夾起麵、熱氣冒上來，照片從熱氣裡浮出來變大、木牌寫一句。新音效「吸麵條」（共 153）套範本時自動配，配樂日本和風。",
            "",
            "【v3.62 新功能】",
            "‧ 新快速鍵 Ctrl+Shift+J AI 配轉場：看前後兩段畫面來挑轉場，不是亂配——換了一天用「黑場過渡」像換章節、",
            "  很像的兩張用「疊影溶解」、一亮一暗差很多用「閃白」、接到影片用「縮放模糊」，其他推移、亮度溶解、光暈輪流。沒選就做主軌。",
            "",
            "【v3.61 新功能】",
            "‧ 新轉場「電視關機」（共 96）：像老電視關掉一樣，畫面上下壓扁成一條亮線、縮成一個亮點熄掉，再從亮點打開下一段。",
            "‧ 爆款新場景「行李轉盤」（共 190）＋範本「行李轉盤」（旅行回憶，共 232 款）：機場行李提領區，彩色行李箱在輸送帶上轉過來，",
            "  中間那個停下打開、照片從箱子裡彈出來、行李吊牌寫一句（照片有 GPS 會寫城市）。新音效「行李轉盤」（共 152）套範本時自動配。",
            "",
            "【v3.60 新功能】",
            "‧ 爆款新場景「照片拼字」（共 189）＋範本「照片拼字」（節日祝福，共 231 款）：好多張小照片一格一格跳出來，拼成大大的明年年份，",
            "  再拉近其中一格變成整張照片、寫一句，再拉遠回到拼字；第一段字可以改成名字、LOVE、生日歲數。跨年拍的照片「★ 自動成片」也會選到它。",
            "",
            "【v3.59 新功能】",
            "‧ 新快速鍵 Ctrl+Shift+N 精彩瞬間慢動作：AI 看每段影片最精彩的一刻（清楚、有動作、有人臉、熱鬧），",
            "  在那一刻前後慢慢減速到 0.35 倍、再加速回原本速度，像剪映的曲線變速；影片內容不少只是變長，後面的片段自動往後移。",
            "  沒選就做主軌全部影片，再按一次改回原本速度。",
            "",
            "【v3.58 新功能】",
            "‧ 爆款新場景「麻將胡了」（共 188）＋範本「麻將胡了」（節日祝福，共 230 款）：過年的綠色麻將桌，一排萬字牌裡藏著照片牌，",
            "  一張牌滑到中間變大、翻過來是照片，大紅字「胡！」「自摸！」跳出來、下面寫一句。新音效「麻將胡牌」（共 151）套範本時自動配，",
            "  配樂新春喜氣；過年拍的照片用「★ 自動成片」也可能自動選到它。",
            "",
            "【v3.57 新功能】",
            "‧ 爆款新場景「神社求籤」（共 187）＋範本「神社求籤」（節日祝福，共 229 款）：六角籤筒搖一搖、倒過來掉出一支籤，",
            "  籤紙打開是紅字「大吉」、照片和一句話，蓋上紅色印章，再折起來綁到注連繩上。新音效「搖籤筒」（共 150）套範本時自動配，配樂日本和風。",
            "",
            "【v3.56 新功能】",
            "‧ 爆款新場景「新幹線月台」（共 186）＋範本「新幹線之旅」（旅行回憶，共 228 款）：白色子彈列車滑進月台停下，每個車窗都是照片，",
            "  中間車窗放大成大照片，上面站名牌寫一句；照片有 GPS 的話站名牌自動寫拍照的城市（東京、京都、大阪…），再縮回去列車開走。",
            "  新音效「新幹線進站」（叮咚提示音＋列車滑進站，共 149）套範本時自動配。",
            "‧ 新配樂風格「日本和風」（共 21 種）：琴彈日本都節音階、太鼓「咚、咚咚」和鼓邊「咔」；新幹線、泡湯溫泉、許願繪馬範本自動用它。",
            "",
            "【v3.55 新功能】",
            "‧ 新快速鍵 Ctrl+Shift+O 旅行片頭、每天章節、片尾：讀照片裡的拍攝日期和 GPS 城市（不用連網），",
            "  開頭自動放「東京 · 京都之旅／2026.12.08 – 12.18」，換一天的第一張放「第 3 天 · 京都」，最後放「下一站，再出發」。",
            "  都是透明字卡疊在畫面上，不會擠開照片；點一下可以改字，再按一次拿掉。",
            "‧ 爆款新場景「射飛鏢」（共 185）＋範本「射飛鏢」（生活 Vlog，共 227 款）：酒吧木牆上的飛鏢靶，飛鏢咻一聲正中紅心、跳出 BULLSEYE，",
            "  命中的地方冒出圓形照片飛到旁邊變成大照片卡、寫一句。新音效「飛鏢命中」（共 148）套範本時自動配，配樂迪斯可派對。",
            "‧ 新轉場「雪花紛飛」（共 95）：大雪從上面飄下來越下越密，白茫茫一片時換到下一段，雪再慢慢變稀，冬天、聖誕影片很適合。",
            "",
            "【v3.54 新功能】",
            "‧ 新快速鍵 Ctrl+Shift+D 連拍挑最好的一張：時間軸上前後幾乎一樣的照片（連拍）自動分成一組，",
            "  每組留下最清楚、亮度最好、笑得最開心的那張，其他的選起來，按 Shift+Delete 就刪掉並接上。",
            "‧ 爆款新場景「保齡球全倒」（共 183）＋範本「保齡球全倒」（生活 Vlog）：霓虹保齡球館，球滾過去撞倒十支球瓶，",
            "  大螢幕閃金色 STRIKE! 再播出照片、寫一句，記分格一格一格打 X。新音效「保齡球全倒」套範本時自動配。",
            "‧ 爆款新場景「泡湯溫泉」（共 184）＋範本「泡湯溫泉」（旅行回憶，共 226 款）：雪夜露天溫泉，照片從冒熱氣的水裡浮上來，",
            "  水面有倒影和漣漪，木牌寫一句再沉回去，小黃鴨慢慢漂過。新音效「溫泉水聲」（共 147）套範本時自動配，配樂溫馨木吉他。",
            "‧ 新配樂風格「迪斯可派對」（共 20 種）：大鼓每拍、反拍開鈸、拍手、八度跳躍的貝斯，霓虹燈派對感；保齡球範本自動用它。",
            "",
            "【v3.53 新功能】",
            "‧ 爆款新場景「許願繪馬」（共 182）＋範本「許願繪馬」（節日祝福，共 224 款）：新年到神社參拜，大木牌用紅繩盪下來晃一晃，",
            "  木牌上是照片、下面毛筆字寫願望，再掛回木架變小木牌，架子越掛越滿。新音效「神社參拜」（搖鈴＋拍手兩下，共 145）套範本時自動配，配樂東方古風。",
            "",
            "【v3.52 新功能】",
            "‧ 新快速鍵 Ctrl+Shift+L 拍歪的照片自動轉正：AI 找照片裡的海平面、地平線、桌面這種長長的橫線，",
            "  算出歪了幾度，自動轉正並放大一點點，四個角不會露出黑邊；透視（往遠處收）的線不會被當成歪。再按一次改回原本。",
            "‧ 爆款新場景「尾牙抽獎」（共 181）＋範本「尾牙抽獎」（節日祝福，共 223 款）：紅布幕舞台，木頭八角抽獎機喀啦喀啦轉，",
            "  掉出金球滾進盤子，金球飛起來「砰」變成金框得獎照片，彩紙金光、紅布條寫一句。新音效「抽獎機」（共 144）套範本時自動配，配樂新春喜氣。",
            "",
            "【v3.51 新功能】",
            "‧ 新快速鍵 Ctrl+Shift+E 音樂長度自動配影片：歌比影片長時，AI 聽音樂的小節和段落，從歌的中間拿掉接起來最順的幾小節，",
            "  讓歌「自然的結尾」剛好在影片結束時唱完，不用硬生生淡出；差一點點就把最後一張照片拉長等歌唱完。再按一次接回整首。",
            "‧ 爆款新場景「湖邊釣魚」（共 180）＋範本「湖邊釣魚」（生活 Vlog，共 222 款）：清晨湖邊浮標一上一下，魚一咬沉下去，",
            "  用力一拉照片從水裡被釣上來、水花四濺，掛著晃一晃寫一句，再收進竹簍，竹簍越裝越滿。新音效「釣魚上鉤」（共 143）套範本時自動配。",
            "",
            "【v3.50 新功能】",
            "‧ 新快速鍵 Ctrl+Shift+H 副歌卡點閃光：AI 聽音樂，在副歌和爆點的強拍（剪接點剛好在強拍上就閃在剪接點）加一下白光閃，",
            "  爆點最亮、前奏尾奏不閃；放在最上面的「卡點閃光」軌，再按一次全部拿掉。",
            "‧ 爆款新場景「迴轉壽司」（共 179）＋範本「迴轉壽司」（生活 Vlog，共 221 款）：壽司店吧台的輸送帶轉過來，照片是壽司上的配料，",
            "  轉到中間停下、照片浮起來變大、木牌寫一句，再放回盤子轉走。新音效「壽司轉盤」（共 142）套範本時自動配。",
            "",
            "【v3.49 新功能】",
            "‧ 爆款新場景「音樂盒」（共 178）＋範本「音樂盒回憶」（年度回顧，共 220 款）：梳妝台上的木頭音樂盒，盒蓋慢慢打開，",
            "  蓋子裡的金框是一張照片，小芭蕾舞者在盒子裡轉圈、音符飄出來，下面金色字寫一句；蓋上再打開換下一張。配樂自動選懷舊華爾茲。",
            "‧ 新音效「音樂盒旋律」（共 141）：套範本時自動配。",
            "",
            "【v3.48 新功能】",
            "‧ 爆款新場景「圍爐火鍋」（共 177）＋範本「圍爐火鍋」（節日祝福，共 219 款）：從上面看的圓桌，紅白鴛鴦火鍋咕嘟咕嘟冒泡冒煙，",
            "  盤子一盤盤送上來、每盤是一張照片，再從熱氣裡浮到中間變大、紅布條寫一句；過年的照片自動推薦。",
            "‧ 新音效「火鍋滾滾」（共 140）：套範本時自動配。",
            "",
            "【v3.47 新功能】",
            "‧ 新快速鍵 Ctrl+Shift+T 照片跟著音樂快慢：AI 聽音樂的段落和力度，副歌每張照片 2 拍（快切）、主歌 4 拍、",
            "  前奏尾奏 8 拍（慢慢看），每個剪接點都剛好落在拍子上，後面的片段跟著移；影片不動，再按一次回原本長度。",
            "‧ 爆款新場景「愛心便當」＋範本「愛心便當」（生活 Vlog）：木桌上紅白格子餐巾和漆器便當盒，蓋子掀開，",
            "  每張照片落進一格、綠色葉片隔開，再拿起來變大寫一句，便當越裝越滿；配樂自動選「溫馨木吉他」。",
            "‧ 爆款新場景「飛機畫愛心」（共 176）＋範本「飛機畫愛心」（節日祝福，共 218 款）：小飛機拉著白煙在藍天畫愛心，",
            "  照片在愛心裡浮現、寫一句白字，風一吹飄走；情人節的照片自動推薦，配樂自動選「浪漫情歌」。",
            "‧ 新轉場「雲朵穿越」（共 94）：畫面往前推進白雲裡，雲散開就是下一段，像飛機穿過雲層。",
            "‧ 新音效「便當開蓋」「螺旋槳飛機」（共 139）：套範本時自動配。",
            "",
            "【v3.46 新功能】",
            "‧ 新快速鍵 Ctrl+Shift+K 長影片只留精華：超過 9 秒的影片，AI 自動找出最清楚、不晃、最精彩的 6 秒留下來，",
            "  後面的片段自動往前接；沒選片段就看主軌全部影片，再按一次改回原本長度。",
            "‧ 新快速鍵 Ctrl+Shift+P 推近人臉：照片自動找人臉，慢慢放大並把人臉移到畫面中間（剪映的智慧運鏡），",
            "  不會露出黑邊；沒有人臉的照片就一般慢推，已經有關鍵影格的不動，再按一次拿掉。",
            "‧ 爆款新場景「郵筒寄信」＋範本「寄一張明信片」（旅行回憶）：街角的紅綠郵筒，每張照片變成貼郵票的明信片飛進來，",
            "  「咚」蓋上郵戳、寫一句手寫字，看完縮小投進郵筒；配樂自動選「溫馨木吉他」。",
            "‧ 爆款新場景「野餐時光」＋範本「野餐時光」（生活 Vlog）：從上面看的紅白格子野餐墊，",
            "  照片像拍立得一樣輕輕放下來，樹葉光影在上面晃，看完縮到旁邊越放越多；配樂自動選新的「巴薩諾瓦」。",
            "‧ 爆款新場景「空中纜車」＋範本「空中纜車」（旅行回憶）：藍天綠山之間，每張照片坐在一台纜車的大窗戶裡，",
            "  沿著鋼索滑進來、停下來輕輕晃，看完再滑走，遠方小纜車慢慢移動。",
            "‧ 爆款新場景「刮刮樂」＋範本「幸運刮刮樂」（節日祝福）：照片藏在刮刮卡銀色塗層下，",
            "  金幣一行一行刮開，「中獎」印章蓋下去、寫上獎項；過年的照片自動推薦。",
            "‧ 爆款新場景「拍立得顯影」（共 174）＋範本「拍立得顯影」（生活 Vlog，共 216 款）：閃光燈一閃「喀嚓」，",
            "  照片從粉色拍立得相機吐出來，飛到旁邊慢慢顯影浮出顏色，寫一句手寫字，一張張疊起來。",
            "‧ 新音效「郵戳蓋章」「照片輕放」「纜車進站」「刮刮樂」「拍立得出片」（共 137）：套範本時自動配。",
            "‧ 轉場新增「刮開轉場」（共 93）：像刮刮樂一樣，前一段被一行一行刮掉、露出下一段；",
            "  原本清單裡有兩個「墨水暈開」，第二個其實用不到，改名「墨滴暈開」（像墨滴進水裡，有一圈墨邊），兩種都能用了。",
            "‧ 配樂新增「巴薩諾瓦」（共 19 種）：尼龍吉他七和弦、鼓邊敲擊、沙鈴、一拍半的低音，野餐、咖啡、午後都適合。",
            "",
            "【v3.45 新功能】",
            "‧ 新快速鍵 Ctrl+Shift+F 照片對準人臉：直式人像照片放進橫式影片（或反過來）填滿畫面時，以前常常切到頭，",
            "  現在自動找出人臉、讓人臉留在畫面裡；沒選片段就看全部照片，手動裁切過的不動，再按一次改回置中。",
            "‧ 爆款新場景「聖誕襪」＋範本「聖誕襪驚喜」（節日祝福）：壁爐架上掛一排聖誕襪，每張照片時一隻襪子抖一抖，",
            "  照片從襪子裡跳出來，看完縮回去，襪口露出小照片；聖誕節照片自動推薦。",
            "‧ 爆款新場景「許願池」＋範本「許願池」（生活 Vlog）：從上面看的石砌水池，每張丟一枚硬幣，",
            "  漣漪一圈圈散開、照片在水裡浮現，水光粼粼，池底硬幣越來越多；配樂自動選「感人鋼琴」。",
            "‧ 爆款新場景「超市結帳」（共 169）＋範本「結帳嗶一下」（生活 Vlog，共 211 款）：照片像商品在輸送帶上滑到收銀台，",
            "  紅光一掃「嗶」亮綠燈，照片跳起來變大，看完滑進購物袋，價格螢幕跳號；配樂自動選「輕快流行」。",
            "‧ 新音效「硬幣許願」「襪子驚喜」「條碼嗶」（共 132）：套範本時自動配。",
            "",
            "【v3.44 新功能】",
            "‧ 畫面填法多一種「模糊背景」：直式照片放在橫式影片裡，兩邊不再是黑的，用同一張照片放大模糊填滿（剪映的背景模糊）。",
            "  右邊屬性表「畫面填法」選「模糊背景」，或按新快速鍵 Ctrl+Alt+Q：沒選片段就自動找出比例不合的照片／影片一次改好，再按一次改回填滿。",
            "‧ 新快速鍵 Ctrl+Alt+Z 自動加「日期 · 地點」：讀照片裡的拍攝時間和 GPS，在畫面上方寫「2024 年 7 月 15 日 · 東京」，",
            "  同一天同一個地方只寫一次；放在「日期地點」文字軌，點一下可以改字，再按一次拿掉（不連網）。",
            "‧ 爆款新場景「極光之夜」＋範本「極光許願」（旅行回憶）：雪山湖邊的夜空，綠色紫色的極光像布簾一樣飄，",
            "  照片在極光裡慢慢亮起來，湖面倒映著極光和照片，偶爾流星劃過；配樂自動選「電影史詩」。",
            "‧ 爆款新場景「聖誕倒數月曆」（共 166）＋範本「聖誕倒數月曆」（節日祝福，共 208 款）：24 個小門的倒數月曆，",
            "  每張照片打開一扇門、金粉噴出來，照片從門裡跳出來變大，看完縮回門裡，最後一張是 24 號；聖誕節照片自動推薦。",
            "‧ 新音效「極光閃爍」（共 129）：套範本時每張照片亮起來自動配「叮鈴～」。",
            "",
            "【v3.43 新功能】",
            "‧ 新快速鍵 Ctrl+Alt+J 找出拍糊的照片：失焦、手震的照片／影片會被選起來，按 Delete 就能刪（藍天白牆這種本來就沒細節的不會被當成糊）。",
            "‧ 爆款新場景「跳格子」＋範本「跳房子」（寶貝成長）：水泥地上的粉筆跳房子，小石頭丟進格子「喀喀」彈一下，",
            "  照片從那一格跳出來變大，看完縮回格子貼好，格子越貼越多張；粉筆字。",
            "‧ 爆款新場景「溜冰場」＋範本「冰上圓舞曲」（生活 Vlog）：冰刀在冰上畫出圓角框、愛心、橢圓，冰屑噴起來，",
            "  框裡結霜的照片慢慢變清楚，冰上留下一道道刻痕。",
            "‧ 爆款新場景「雪地足跡」（共 164）＋範本「雪地腳印」（旅行回憶，共 206 款）：一串腳印一步一步走過雪地，",
            "  走到的地方雪被撥開露出照片，看完又下雪蓋起來，下一串從另一邊走來。",
            "‧ 新音效「丟石子」「冰刀滑行」「踩雪」（共 128）：套範本自動對準每次換張。",
            "",
            "【v3.42 新功能】",
            "‧ 爆款新場景「冬至湯圓」＋範本「冬至湯圓」（節日祝福）：一碗熱騰騰的甜湯、紅白湯圓浮浮沉沉，",
            "  照片變成圓滾滾的湯圓從碗裡冒出來，換張時「咚」掉回碗裡；配樂自動選溫馨木吉他。",
            "‧ 爆款新場景「毛線編織」（共 161）＋範本「暖暖毛線」（生活 Vlog，共 203 款）：照片由下往上一排一排用毛線織出來，",
            "  兩根棒針跟著跑、毛線球滾著放線，織好變回清楚的照片，下一張直接織在上面。",
            "‧ 新音效「湯圓下鍋」「織毛線」（共 125）：套範本自動對準每次換張。",
            "",
            "【v3.41 新功能】",
            "‧ 爆款新場景「跨年水晶球」（共 159）＋範本「水晶球倒數」（節日祝福，共 201 款）：大樓上的水晶球慢慢降下來、看板倒數 5、4、3、2、1，",
            "  照片放金框一張張跳出，最後一張水晶球落地，滿天煙火＋彩紙；跨年拍的照片自動成片也可能選到它。",
            "‧ 新音效「跨年歡呼」（共 123）：碰一聲＋大家一起歡呼，套範本自動對準水晶球落地，每張還有倒數嗶聲。",
            "",
            "【v3.40 新功能】",
            "‧ 爆款新場景「薑餅屋」「雪橇送禮」（共 158）＋範本「甜蜜薑餅屋」「雪橇送禮物」（節日祝福，共 200 款）：",
            "  薑餅屋的窗簾「唰」拉開、窗裡是照片，屋頂軟糖燈一閃一閃、煙囪冒煙；雪橇麋鹿剪影飛過大月亮丟下禮物，落地打開變成照片卡。",
            "‧ 新音效「窗簾拉開」「禮物打開」（共 122），套範本會自動對準畫面配好；聖誕節拍的照片自動成片也可能選到這兩款。",
            "",
            "【v3.39 新功能】",
            "‧ 爆款新場景「聖誕樹吊飾」（共 156）＋範本「掛滿聖誕樹」（節日祝福，共 198 款）：大大的圓形吊飾照片垂下來輕輕晃，",
            "  看完縮小飛到聖誕樹上掛好「叮～」，樹上越掛越多、燈串一閃一閃；照片是聖誕節拍的，自動成片也可能選到它。",
            "‧ 新音效「吊飾叮噹」（共 120）。",
            "‧ 新快速鍵 Ctrl+Alt+A 轉場配音效：有轉場的地方自動加「咻」（快的轉場用長咻、滑動用短咻、柔和溶解用輕輕的掃過），",
            "  放在獨立的「轉場音效」軌，不要再按一次就拿掉。",
            "",
            "【v3.38 新功能】",
            "‧ 爆款新場景 2 種（共 155）＋範本（共 197 款）：溫暖壁爐（節日祝福：冬夜客廳的壁爐，爐火一閃一閃、聖誕襪和燈串，壁爐上的金色相框換照片）、",
            "  堆雪人（寶貝成長：下雪的傍晚，雪人的肚子是一張圓形照片，雪球「啪」一下打過來就換下一張）。",
            "‧ 新音效 2 種（共 119）：壁爐柴火、雪球啪；照片是聖誕節拍的，自動成片也可能選到「溫暖壁爐」。",
            "",
            "【v3.37 新功能】",
            "‧ 爆款新場景 2 種（共 153）＋範本（共 195 款）：時光沙漏（年度回顧：木桌上的老沙漏，流下來的沙堆成一張照片，沙流完翻過來換下一張）、",
            "  夏夜螢火蟲（生活 Vlog：夏夜森林裡的玻璃罐，螢火蟲飛進罐子把照片照亮，飛走後換下一張）。",
            "‧ 新音效 2 種（共 117）：沙漏流沙、螢火蟲夜；兩個新範本會自動配上音效。",
            "",
            "【v3.36 新功能】",
            "‧ 爆款新場景 2 種（共 151）＋範本（共 193 款）：盪鞦韆（寶貝成長：照片掛在公園鞦韆上盪來盪去，停下來看清楚，盪到最高換下一張）、",
            "  蒲公英的願望（生活 Vlog：黃昏草地上的蒲公英，毛球裡是圓形照片，輕輕一吹散成種子飛走）。",
            "‧ 新音效 2 種（共 115）：鞦韆吱呀、吹蒲公英；兩個新範本會自動配上音效。",
            "",
            "【v3.35 新功能】",
            "‧ 爆款新場景 2 種（共 149）＋範本（共 191 款）：萬家燈火（生活 Vlog：夜晚公寓的窗戶一扇一扇亮起，照片從窗裡放大到掛窗簾的大窗）、",
            "  投籃高手（寶貝成長：電玩場投籃機，籃球「唰」一聲進籃、分數加一，籃板螢幕換成照片、燈泡跑馬燈）。",
            "‧ 新音效 2 種（共 113）：窗燈亮起、投籃進球；兩個新範本會自動配上音效。",
            "‧ 新快速鍵 Ctrl+Alt+I 彩虹排序：選取的照片依顏色排成紅→橙→黃→綠→藍→紫，照片牆、快閃很好看（Ctrl+Z 復原）。",
            "",
            "【v3.34 新功能】",
            "‧ 速度：爆款場景畫面裡畫很多半透明小東西的（玩具積木、夜市…）在 1080p 每格快最多 3 倍，預覽和輸出都更快；畫出來的樣子完全一樣。",
            "‧ 速度：早安吐司的照片吐司會記住，不用每格重算。",
            "",
            "【v3.33 新功能】",
            "‧ 爆款新場景 2 種（共 147）＋範本（共 189 款）：早安吐司（生活 Vlog：壓下烤吐司機把手，「叮」一聲照片吐司跳出來還冒熱氣）、",
            "  魔術表演（寶貝成長：舞台聚光燈下魔杖點一下魔術帽，冒煙後照片從帽子裡升起、星星繞著閃）。",
            "‧ 新音效 2 種（共 111）：吐司彈出、魔術變身；兩個新範本會自動配上音效。",
            "‧ 新快速鍵 Ctrl+Alt+P 照片智慧長度：人多的大合照、細節多的風景看久一點，簡單的畫面短一點，總長度不變（再按一次回原本）。",
            "",
            "【v3.32 新功能】",
            "‧ 爆款新場景 2 種（共 145）＋範本（共 187 款）：洗衣機轉轉（生活 Vlog：照片在洗衣機圓門裡轉啊轉、泡泡水波，停下來顯示 DONE）、",
            "  打字機情書（復古介面：老打字機把紙捲上來露出照片，下面一個字一個字打出來，「叮」一聲換下一張）。",
            "‧ 新音效 2 種（共 109）：洗衣機、打字機；兩個新範本會自動配上音效。",
            "",
            "【v3.31 新功能】",
            "‧ 穩定度：爆款場景「回憶收據」「露天電影院（21:9 超寬畫面）」在某些情況會出錯變黑畫面，已修好；全部 143 種場景每一版都自動檢查各種比例。",
            "‧ 速度：「金牌老爸」背景光芒改用更快的算法，每格快 3 倍。",
            "",
            "【v3.30 新功能】",
            "‧ 爆款新場景 2 種（共 143）＋範本（共 185 款）：販賣機開心（生活 Vlog：夜晚發光的自動販賣機，照片是一格格商品，選到的掉下去、照片卡彈出來變大）、",
            "  老電視頻道（復古介面：懷舊客廳的映像管電視，轉台時雪花雜訊、綠色頻道號碼，老字幕一句話）。",
            "‧ 新音效 2 種（共 107）：販賣機掉落、轉台雜訊；兩個新範本會自動配上音效。",
            "",
            "【v3.29 新功能】",
            "‧ 爆款新場景 2 種（共 141）＋範本（共 183 款）：拉霸機中大獎（生活 Vlog：把手一拉，照片在窗口轉起來、停下來燈全部閃，金牌寫一句話）、",
            "  深夜書桌（年度回顧：檯燈「喀」一聲亮起，照片一張張滑到書桌上疊起來，便條紙上一字一字寫出一句話）。",
            "‧ 新音效 2 種（共 105）：拉霸機（拉桿、轉筒、中獎鈴）、檯燈開關；兩個新範本會自動配上音效。",
            "‧ 新快速鍵 Ctrl+Alt+B：整支影片開頭從黑畫面淡入、結尾淡出到黑畫面，音樂也跟著淡入淡出（再按一次拿掉）。",
            "",
            "【v3.28 新功能】",
            "‧ 爆款新場景 2 種（共 139）＋範本（共 181 款，都在「旅行回憶」）：望遠鏡看你（從雙筒望遠鏡看出去，畫面甩過來、轉一下對焦變清楚）、",
            "  後照鏡回憶（開車上路，窗外的路一直往後跑，後照鏡裡一張張回憶滑過去）。",
            "‧ 新音效 2 種（共 103）：望遠鏡對焦（轉輪喀喀聲）、方向燈（滴答滴答）；兩個新範本會自動配上音效。",
            "",
            "【v3.27 新功能】",
            "‧ 爆款新場景 2 種（共 137）＋範本（共 179 款）：童年旋轉木馬（傍晚遊樂園，照片掛在旋轉木馬上轉一圈，轉到前面停下來變亮）、",
            "  彩虹滑梯（藍天白雲一道大彩虹，照片沿著彩虹滑上來、停在中間，再滑下去，後面拖著小星星）。",
            "‧ 新音效 2 種（共 101）：旋轉木馬（遊樂園風琴小旋律）、彩虹滑音；兩個新範本會自動配上，沒音樂時配樂選「可愛童趣」。",
            "‧ 快速鍵 Ctrl+Alt+N 色調統一：選取的照片／影片（只選一個 = 同一軌全部）亮度、冷暖往中間靠，不同相機拍的看起來一致；再按一次拿掉。",
            "",
            "【v3.26 新功能】",
            "‧ 爆款新場景 2 種（共 135）＋範本（共 177 款）：懷舊電腦桌面（滑鼠點兩下，視窗一個個跳出來打開照片，狀態列寫一句話）、",
            "  回憶抽屜（木頭檔案櫃的抽屜一格格拉開，照片從檔案夾裡抽出來變大，抽屜標籤寫季節）。",
            "‧ 新音效 2 種（共 99）：抽屜拉開、懷舊開機；兩個新範本會自動配上。",
            "",
            "【v3.25 新功能】",
            "‧ 爆款新場景 2 種（共 133）＋範本（共 175 款）：氣球帶著飛（藍天白雲，一串彩色氣球綁著照片飛上來、輕輕搖擺）、",
            "  時光膠囊（草地上挖出鐵盒，打開冒金光，照片一張張飛出來、看過的排在上面）。",
            "‧ 穩定度：自動測試會檢查程式裡的小工具有沒有撞名（以前撞名會讓舊的場景壞掉）。",
            "",
            "【v3.24 新功能】",
            "‧ 爆款新場景 3 種（共 131）＋範本（共 173 款）：幸運大轉盤（彩色轉盤越轉越慢停下、燈泡閃，照片卡彈出來、紅彩帶一句話）、",
            "  窗外的風景（房間裡的百葉窗葉片轉開，窗外就是照片，陽光一條條照在牆上）、環遊世界（會轉的地球儀停下、圖釘插下去，照片彈出來寫城市）。",
            "‧ 音效新增「轉盤轉動」「拉百葉窗」（共 97）。",
            "‧ 快速鍵 Ctrl+Alt+X：拿掉選取片段的轉場（只選一個 = 同一軌全部），一次復原。",
            "",
            "【v3.23 新功能】",
            "‧ 爆款新場景 3 種（共 128）＋範本（共 170 款）：冰箱上的回憶（照片用彩色磁鐵貼在冰箱門上，便利貼手寫一句話）、",
            "  新春窗花（木窗格上紅色剪紙窗花轉開，中間圓圈是照片，紅布條金色直排字）、書架上的故事（書架上一本書飛出來打開，右頁照片、左頁一句話）。",
            "‧ 音效新增「磁鐵吸附」「剪刀剪紙」（共 95）。",
            "‧ 快速鍵 Ctrl+Alt+Y：選取的片段每個接點換不同的柔和轉場（只選一個 = 同一軌全部），再按一次換一組。",
            "‧ 修正：音效「電梯到達」以前可能變成雜音，已修好。",
            "",
            "【v3.22 新功能】",
            "‧ 爆款新場景 3 種（共 125）＋範本（共 167 款）：扭蛋驚喜（轉一下扭蛋機，扭蛋滾出來打開，照片跳出來變成大卡片）、",
            "  球場大螢幕（晚上球場，觀眾揮手機燈，大螢幕 LIVE 播照片、下面跑馬燈）、風箏飛揚（藍天草地，風箏的面就是照片，彩帶尾巴隨風擺）。",
            "‧ 配樂新增「嘻哈節奏」（共 18 種）；音效新增「扭蛋轉動」「球場歡呼」（共 93）。",
            "",
            "【v3.21 新功能】",
            "‧ 爆款新場景 3 種（共 122）＋範本（共 164 款）：我的美術館（照片裱在金框裡、聚光燈，旁邊作品小卡，換張像走到下一幅畫）、",
            "  老派默片（黑白泛黃老電影，先出字卡再用圓形光圈打開照片，閃爍刮痕）、步步高升（電梯樓層燈往上跳，「叮」門打開裡面是照片）。",
            "‧ 快速鍵 Ctrl+Alt+W：找出時間軸上重複或幾乎一樣的照片（連拍、放了兩次），選起來後按 Delete 就能刪。",
            "‧ 音效新增「電梯到達」「鋼琴滑音」（共 91）。",
            "",
            "【v3.20 新功能】",
            "‧ 爆款新場景 3 種（共 119）＋範本（共 161 款）：公路旅行（黃昏公路一直往前開，路邊大看板從遠處越來越近，看板上是照片和一句話）、",
            "  時光老爺鐘（木頭牆上的老爺鐘，鐘面就是照片、鐘擺左右擺，換張時指針快轉好幾圈，旁邊銅牌一句話，放在「今昔對比」）、",
            "  回憶收據（收據機印出收據：照片、品項是你的一句話、合計「無價」、日期條碼，印好撕下飛走再印下一張）。",
            "‧ 快速鍵 Ctrl+Alt+E：選好的照片平均拉長或縮短，剛好在音樂結束時結束（只選一個就整軌；影片長度不動）。",
            "‧ 音效新增「收據列印」「汽車駛過」（共 89）。",
            "",
            "【v3.19 新功能】",
            "‧ 爆款新場景 3 種（共 116）＋範本（共 158 款）：熱氣球之旅（清晨天空，彩色熱氣球升上來，籃子下面掛著照片輕輕晃，",
            "  燃燒器會噴火，換張時往上飛走）、捷運一日遊（照片滿版，上面捷運路線圖一站一站亮，下面滑出站名牌，換張像列車進站）、",
            "  寶寶誕生卡（粉嫩出生卡 Welcome Baby、圓角照片、月亮小腳印、一句話和日期，換張時卡片翻一下，放在「寶貝成長」）。",
            "‧ 快速鍵 Ctrl+Alt+U：選好的片段音量統一（自動量每段聽起來多大聲，調成一樣大聲；只選一個就整軌一起調）。",
            "‧ 音效新增「熱氣球噴火」「捷運到站」（共 87）。",
            "",
            "【v3.18 新功能】",
            "‧ 爆款新場景 3 種（共 113）＋範本（共 155 款）：萬花筒（整個畫面變成會轉的萬花筒，轉著轉著從中間打開變回清楚的照片）、",
            "  馬賽克翻牌（畫面切成小方塊一塊一塊翻牌換照片，翻完縫合起來，下面一條字幕）、海底泡泡（藍色海底、海草搖、小魚游，",
            "  照片包在大泡泡裡浮上來，換張時「啵」一聲破掉，放在「寶貝成長」）。",
            "‧ 快速鍵 Ctrl+Alt+O：選好的連續片段依拍攝時間排（照片讀拍照日期，早的在前；只選一個就排整軌）。",
            "‧ 音效新增「咕嚕氣泡」「方塊翻牌」（共 85）；元素新增「小魚游過」（共 130）。",
            "",
            "【v3.17 新功能】",
            "‧ 爆款新場景 8 種（共 110）＋範本（共 152 款）：靠窗的位子（飛機機窗外是照片風景、雲飄過，換張時遮光板拉下再推上）、",
            "  瓶中信（黃昏的海上玻璃瓶「啵」一聲打開，泛黃信紙飛出來攤開，上面是照片和手寫的話）、家人訊息（手機鎖定畫面，照片當桌布，家人的訊息通知一則一則滑下來，",
            "  橫式右邊還有大字）、露天電影院（星空下膠卷片頭 3、2、1，放映機光束打到大銀幕，",
            "  照片在銀幕上微微閃爍、下面白色電影字幕，前面一排車子剪影）、鋼琴演奏會（黑色鋼琴譜架上照片像琴譜一樣翻頁，琴鍵跟著節拍按下發金光、",
            "  音符飄上去）、我的畫展（畫架上畫筆一筆一筆把照片畫成油畫，畫完銅牌浮出一句話，配新的「古典弦樂」）、墨香書法（卷軸打開，照片像墨滴進水裡暈開出現，毛筆一字一字寫出",
            "  直排書法祝福、蓋紅色印章，梅花瓣飄落，配東方古風）、咖啡時光（俯看咖啡桌，奶泡先拉出愛心，照片像拉花一樣浮現在",
            "  奶泡上，牛皮紙小卡手寫一句，換張時湯匙攪一圈，配爵士咖啡）。音效新增「毛筆書寫」「倒咖啡」「放映機」（共 83）。",
            "‧ 快速鍵 Ctrl+Alt+T：轉場「套用到全部」（選好的片段裡第一個有轉場的那一種，套到其他選取的片段；只選一個就套到同一軌全部）。",
            "‧ 快速鍵 Ctrl+Alt+M：選好的照片每張加不同的慢慢運鏡（推近、拉遠、左右飄、上下搖輪流；已經有關鍵影格的不動，",
            "  全部都有了再按一次，確認後拿掉）。",
            "‧ 轉場新增 2 種（共 92）：墨水暈開（像墨滴進水裡從中間暈開）、漩渦攪拌（像湯匙攪咖啡捲進去再轉出來）。",
            "‧ 元素新增 2 種（共 129）：梅花飄落、音符飄浮（金色音符一邊搖一邊往上飄）。",
            "‧ 花字新增 4 種（共 51）：書法墨字、咖啡手寫、銀幕字幕、琴鍵金字。",
            "‧ 配樂新風格「古典弦樂」（撥弦分解和弦、小提琴揉弦主旋律、大提琴長音，共 17 種）。",
            "‧ 爆款新場景 3 種（共 102）＋範本（共 144 款）：暗房顯影（紅色安全燈下相紙泡在顯影盤裡，照片一點一點浮現，",
            "  「喀」一聲開燈照片拿起來變彩色、白邊寫一句話，再夾到晾片繩上，配復古 Lo-fi）、雨天窗邊（玻璃起霧、雨滴滑下，",
            "  手指擦出一塊看到窗外的照片，霧上一字一字寫出一句話，窗台熱可可冒煙，配雨聲和感人鋼琴）、",
            "  摩天輪約會（黃昏的摩天輪慢慢轉、燈泡一閃一閃，車廂窗戶裡是照片，輪到的車廂發光、照片飛出來放大寫一句話）。",
            "‧ 快速鍵 Ctrl+Alt+H：同一軌選好的連續片段打亂順序（每按一次都不一樣，Ctrl+Z 復原）。",
            "‧ 爆款新場景 2 種（共 99）＋範本（共 141 款）：登頂紀念（清晨的山，小人沿著步道一路往上走，每到一站跳出一張拍立得、",
            "  插上小紅旗，山頂插大旗、彩紙）、夜市美食（燈泡招牌一閃一閃、紅白遮雨棚、紅燈籠，鐵捲門「刷」一聲拉上去露出照片，",
            "  熱湯冒煙）。音效新增「鐵捲門」（共 80）。",
            "‧ 轉場新增 4 種（共 90）：鐵捲門、疊影溶解、幻燈機換片、放大鏡穿越。元素新增 紙飛機、熱氣球、夜市燈泡串、玻璃雨滴（共 127）。",
            "‧ 配樂新風格「懷舊華爾茲」（手風琴三拍子 蹦－恰－恰，共 16 種）：阿公阿嬤、黑白默片範本自動用它。",
            "‧ 快速鍵 Ctrl+Alt+R：同一軌選好的連續片段順序倒過來（空白和轉場留在原位）。",
            "‧ 運動會單元：爆款場景「終點衝線」（照片像選手從遠方衝過來、撞斷終點彩帶、計時板停在成績、彩紙噴出，",
            "  配起跑槍／掌聲／哨聲和熱血搖滾）、「頒獎台」（第三、第二、第一名照片依序彈上台，冠軍戴金牌、光芒轉動）。",
            "  爆款「運動會衝線」「頒獎典禮」（寶貝成長類）；音效新增 起跑槍、哨聲（共 79）。",
            "‧ 爆款「喬遷新居」（生活 Vlog）：新房子木門打開、暖光照出來、門裡是新家照片，木匾金字、紅對聯「入厝大吉」、",
            "  紅燈籠輕晃，配門鈴、鞭炮和溫馨木吉他。場景共 97 種、爆款範本共 139 款。",
            "‧ 快速鍵 Ctrl+Alt+L：選好幾個片段（Ctrl+點選），全部改成跟第一個點的一樣長，後面的片段自動跟著移。",
            "‧ 爆款新場景 4 種（共 94）＋範本（共 136 款）：冬日水晶球（照片在水晶球裡，換張時球搖一下、雪在球裡轉起來，",
            "  木頭底座金牌寫一句話，配聖誕鈴聲）、露營夜話（星空營地、營火跳動火星飄、帳篷暖光、一串小燈泡，",
            "  照片像拍立得被火光照亮，配溫馨木吉他）、沙灘寫字（照片放在沙灘上，手指一字一字寫，海浪打上來把字沖掉，",
            "  退下去換下一張，配夏日海灘）、櫻花季（兩邊櫻花樹枝開滿花、花瓣一直飄，白色圓角相框照片慢慢換）。",
            "‧ 快速鍵 Ctrl+Shift+↑ / ↓：選取片段長 / 短 0.5 秒，同一軌後面的片段自動跟著移（排照片投影片很快）。",
            "",
            "【v3.16 新功能】",
            "‧ 爆款新場景 3 種（共 90）＋範本（共 132 款）：囍帖喜宴（大紅喜帖雙囍兩扇門打開，金框照片一張張換、金字祝福、花瓣金粉；",
            "  婚禮、結婚紀念、金婚都適合，自動配浪漫情歌）、毛孩日記（腳印一步一步走過、照片白邊相框彈進來、骨頭名牌寫一句話、",
            "  小愛心冒出來，狗狗貓咪都適合）、我們這一家（一棵大樹長出來，家人照片一張一張掛上樹枝，可以寫每個人的名字）。",
            "‧ 快速鍵 Ctrl+Alt+F：選取片段的聲音淡入淡出 1 秒（再按一次拿掉）。",
            "",
            "【v3.15 新功能】",
            "‧ 爆款新場景 4 種（共 87）＋範本（共 129 款）：母親節花束（粉紅愛心相框、兩邊康乃馨花束搖、花瓣飄、手寫祝福）、",
            "  金牌老爸（父親節頒獎：大金牌擺盪進來、照片在金牌中間、光芒轉、紅緞帶寫祝福；也適合表揚老師、得獎）、",
            "  中秋團圓（照片在滿月裡浮現、雲飄過、桂花枝和月餅、金字祝福，配東方古風配樂）、",
            "  謝謝老師（照片用磁鐵吸在黑板上，粉筆一字一字寫謝詞、畫星星和蘋果）。",
            "‧ 母親節、父親節、教師節範本自動配「溫馨木吉他」配樂和音效；音效再加「粉筆寫字」（共 77 種）；",
            "  祝福賀卡再加「教師節快樂」（打開的書、蘋果掉下來彈一下，共 83 張字卡）。",
            "‧ ★ 自動成片看照片拍攝日期：情人節、母親節、父親節、中秋、教師節拍的照片會自動用對應的節日範本。",
            "‧ 快速鍵 Alt+Shift+← / →：選取的片段和前一個 / 後一個交換位置（排照片順序很快，轉場留在原位）；",
            "  Ctrl+T：選取的片段（沒選就是播放位置最近的剪接點）加上「淡入淡出」轉場。",
            "",
            "【v3.14 新功能】",
            "‧ 爆款新場景 4 種（共 83）＋範本（共 125 款）：情人節告白（粉紅信封、愛心封蠟啵一聲彈開，照片從信裡抽出來）、",
            "  夾娃娃驚喜（爪子抓起扭蛋丟進出口，扭蛋打開照片彈出來）、煙火跨年（城市夜空一發煙火炸開，照片在中間亮起來）、",
            "  青春畢業冊（攤開畢業紀念冊，大照片一張張換，麥克筆一字一字寫留言）。",
            "‧ 配樂風格「浪漫情歌」（電鋼琴慢情歌＋彈指，共 15 種），情人節、告白、紀念日範本自動用。",
            "‧ 祝福賀卡再加 2 張：情人節快樂、元宵節快樂（共 82 張字卡）；貼圖再加 4 種：玫瑰、愛心氣球、情書、我愛你（共 54）。",
            "‧ 小熊、小兔的腮紅、愛心和氣球的反光不再變成半透明的洞。",
            "‧ 快速鍵：J 倒退 5 秒、K 暫停、L 播放；Ctrl+↑ / ↓ 選取片段音量大 / 小 10%（連按只要復原一次）；N 吸附開 / 關。",
            "‧ 爆款場景那一段不再疊上大字卡點（場景裡自己有字，不會被蓋住）。",
            "‧ 元素再加 18 種（共 123）：紅燈籠搖擺、紅包飄落、金幣灑落、聖誕燈串、聖誕彩球、冰晶雪花、銀杏葉、蝴蝶、星星、",
            "  舞台光束、稜鏡彩虹、光圈呼吸、跑馬燈框、音樂等化器、定位點、對焦框、金色流動背景、波點背景。",
            "‧ 爆款範本新款：新春紅包、聖誕燈串、演唱會應援、早安祝福、KTV 伴唱帶、旅遊氣象、",
            "  聖誕賀卡（雪夜裡打開卡片，一頁照片一頁手寫祝福）、紅包開好運（紅包打開抽出照片、金幣灑下）、",
            "  新春春聯（紅春聯展開、金字一個個亮、中間全家福）、驚喜禮物（禮物盒蓋子彈飛、照片升起、彩紙噴出）",
            "  天燈許願（平溪夜空，一張照片一盞天燈帶著願望升上去）、元宵團圓（滿月、大紅燈籠圓窗放全家福，轉一圈換一張）",
            "  （爆款 121 款、場景 79 種）。",
            "‧ 爆款場景裡半透明的框、陰影、光點改成真的半透明（以前會變成實心黑塊），天氣預報、遊戲升級、早安圖…看起來更精緻。",
            "‧ 一鍵AI ▸ 語音字幕：一句太長會照說話的停頓、標點自動切成好幾句（每句最多兩行）；字變大、黑邊更清楚，",
            "  直式影片字幕自動往上移，不會被抖音／Reels 的按鈕擋住。",
            "‧ ★ 自動成片會看照片的拍攝日期：聖誕節、跨年、過年拍的照片自動用節日範本。",
            "‧ 時間軸新快速鍵（和剪映一樣）：Q 刪掉播放位置左邊、W 刪掉右邊，後面自動接上；Ctrl+Shift+B 每一軌一起分割；",
            "  Ctrl+Shift+→ / ← 選播放位置後面 / 前面的全部片段（要整段往後挪很方便）。",
            "‧ 音效再加 6 種（共 74）、轉場再加 4 種（共 86）、配樂風格「爵士咖啡」「夏日海灘」（共 11 種）、",
            "  祝福賀卡再加 6 張（父親節、中秋節、早安、晚安、謝謝你、新婚囍）。",
            "‧ 節慶貼圖 10 種（聖誕樹、聖誕帽、雪人、鈴鐺、紅包、燈籠、福、鞭炮…）、音效「雪橇鈴鐺」「鞭炮」、",
            "  配樂風格「聖誕鈴聲」「新春喜氣」；過年、聖誕範本會自動配上這些聲音。",
            "‧ VHS 錄影帶、回憶倒帶、今昔對比的 ▶ ◀ 符號不再變成方框；VHS 直式日期時間不再疊在一起。",
            "‧ 配樂風格「新年倒數」：鼓聲越打越密衝到副歌、大鈸爆開（共 14 種），跨年倒數範本自動用。",
            "",
            "【v3.12 新功能】",
            "‧ 一鍵AI ▸「去掉晃動／模糊的段落」：選取的影片（沒選就是主軌）自動剪掉手震、失焦糊掉、太暗的地方，後面接上來",
            "  （慢慢平移的運鏡、畫面裡的人在跳舞跑步都不算晃；整支都是夜景也不會被當成太暗；不滿意按 Ctrl+Z）。",
            "‧ 自動挑精彩片段更準：分得出「鏡頭在抖」和「人在動」，有笑聲歡呼的地方加分，糊掉的地方扣分",
            "  （一鍵成片、專業範本、爆款、精華短片、智慧挑片段都用這個）。",
            "‧ 爆款場景再加 4 種（共 70）：視訊通話、雜誌封面、社群貼文、新聞快報；爆款範本 109 款",
            "  （新款：視訊想你、社群爆讚、新聞直擊、雜誌封面人物）。",
            "",
            "【v3.11 新功能】",
            "‧ 歌詞自動對時間更準：字幕對到拍子、比歌聲早一點點出現；每句唱完就收起來，間奏不會一直掛著字。",
            "‧ 歌詞 MV／只有照片的影片：副歌一到自動疊上比較華麗的光（彩色散景、星光、金粉、光暈、極光輪流）。",
            "‧ 輸出影片快約 1.8 倍（疊圖、調色、光效都加速）；最慢的特效（半色調網點、夜視鏡、復古相機、老電影、",
            "  VHS、卡通）快 3~10 倍。",
            "‧ 花字再加 18 種：爆款黃字、抖音霓虹、糖果/薄荷/夕陽/海洋漸層、紫色夢幻、冰雪藍白、火焰橘紅、黑金奢華、",
            "  漫畫爆炸、復古霓虹黃、粉筆字、綠底/藍底/黃底/粉底字卡、長輩大字。",
            "‧ 字卡新分類「祝福賀卡」：生日快樂、新年快樂、母親節快樂、恭喜畢業、結婚紀念、聖誕快樂（橫式直式都置中）。",
            "",
            "【v3.10 新功能】",
            "‧ 再加 4 種爆款場景：晾衣繩（拍立得用木夾子夾在繩子上）、場記板（「啪」一聲開拍）、收藏卡（翻面登場、彩虹反光）、",
            "  火車窗景（窗外風景往後跑、跑馬燈下一站）；爆款範本 95 款。",
            "‧ 配樂再加 3 種風格：熱血搖滾、可愛童趣、東方古風（共 9 種）。",
            "‧ 音效再加 13 種：倒帶、按讚、訊息傳送、定格重擊、八位元跳、升級音、煙火、腳步聲、蟲鳴夜晚、",
            "  可愛叮咚、泡泡破、玩具吱吱、音樂盒（共 69 種）。",
            "‧ 貼圖再加 10 種：小熊、小兔、小鴨、恐龍、棒棒糖、獎牌、小腳印、寶貝、好可愛、長大了（共 40 種）。",
            "‧ 轉場再加 6 種：拉伸過渡、模糊上滑、模糊左滑、色塊掃過、霓虹掃光、縮小卡片（共 82 種）。",
            "‧ 爆款頁新分類「寶貝成長」：泡泡寶貝、蠟筆童年、長高了（照片自動照拍攝日期排、標上年份）、寶貝獎狀、",
            "  寶貝生日派對、積木寶貝；新場景 泡泡、蠟筆塗鴉、身高尺、獎狀、生日派對、玩具積木（共 62 種），爆款範本 101 款。",
            "‧ 孩子、家人的範本：笑得最開心、最清楚的照片會自動放在第一張，第二好的放最後一張。",
            "‧ 爆款頁新分類「旅行回憶」：登機出發（登機證）、行李箱貼紙、火車票之旅，加上原本的旅行路線、護照足跡、明信片、",
            "  火車旅行；復古介面加「底片樣張」（紅筆圈出最好的一張再推進去）。場景共 66 種，爆款範本 105 款。",
            "  照片裡有 GPS（手機拍的通常有），會自動寫上城市名；一鍵成片跨好幾天時，「第二天」章節也會寫上當天的城市。",
            "‧ 唱歌 MV：「卡拉OK填色」照每個字唱的時間一點一點填色；AI 聽歌詞做的字幕自動變成 KTV 樣子：",
            "  兩句一起出現（上下兩行），唱完上面那行換填下面那行；前奏和間奏後面有 ● ● ● ● 倒數，一拍少一顆。",
            "  新文字樣式：KTV 藍邊、KTV 紅邊、KTV 霓虹（唱過的字自動變色）。",
            "‧ 照片運鏡更聰明：左右飄、上下搖會停在人臉那一邊；很寬的全景照片沒有人時改用平移。",
            "‧ 字幕：預設字更大、黑邊更清楚；字幕表「工具 ▾」新增「★ 一鍵整理」（簡轉繁、去贅字、去句尾標點、",
            "  太長自動斷行、樣式統一）和「去掉贅字（嗯、呃、啊、那個…）」。",
            "‧ 輸出更穩：萬一輸出失敗，會自動改用比較穩的方式（CPU、少用幾個核心）再試一次。",
            "‧ 爆款場景、模糊類轉場預覽更順（最慢的幾個快了 5~10 倍）。",
            "",
            "【v3.9 新功能】",
            "‧ 再加 4 種爆款場景：拍貼機（閃光拍四格）、遊戲升級（像素化、分數、LEVEL UP!）、相框牆（對稱掛相框）、",
            "  手寫信（一個字一個字寫出來，太長自動換行）；爆款範本 91 款（拍貼機、電玩升級、相框牆、手寫情書）。",
            "",
            "【v3.8 新功能】",
            "‧ 我的範本：自己做好一支喜歡的影片，按「檔案 ▾ → ★ 把這支影片存成我的範本」；下次換一批照片，",
            "  按「檔案 ▾ → 用我的範本做新影片」就做出一模一樣的節奏、轉場、字（照片多的話用選取的那些）。",
            "‧ 音樂頁「♪ 剪接點對齊拍子」：主軌每個剪接點自動挪到最近的拍子上（強拍優先），整支影片跟著音樂走。",
            "‧ 輸出前檢查：有檔案找不到就先不輸出；有黑畫面、沒聲音、音樂太早結束、片段太短會先提醒您。",
            "‧ 「檔案 ▾ → 找回不見的素材…」：照片搬了資料夾，選新的資料夾就自動找回（開專案時也會問）。",
            "‧ 「檔案 ▾ → 打包專案（帶到別台電腦）…」：專案和所有用到的照片影片音樂複製到一個資料夾。",
            "‧ 再加 4 種爆款場景：黑膠唱片、電視牆、郵票、便利貼牆；爆款範本 87 款。",
            "",
            "【v3.7 新功能】",
            "‧ 剪同款「▶ 預覽」：素材放進格子後，先在上面的示範畫面用自己的照片看效果，滿意再按「★ 做成影片」。",
            "‧ 輸出設定「同時輸出其他比例」：一次輸出橫式＋直式（抖音）＋方形（IG），照片會自動照比例重新填滿。",
            "‧ 我的最愛：所有會動的格子（爆款、範本、轉場、濾鏡、特效…）按右鍵「★ 加到我的最愛」；分類選「★ 我的最愛」或「最近用過」。",
            "‧ 再加 4 種爆款場景：蛋糕蠟燭、星空許願、護照蓋章、電影海報；爆款範本 83 款。",
            "‧ 關鍵影格分頁：播放時小時間軸的紅線跟著跑。",
            "",
            "【v3.6 新功能】",
            "‧ 右邊新分頁「◆ 關鍵影格」：上面是這個片段的小時間軸（◆ 點一下跳過去、左右拖改時間），",
            "  中間是關鍵影格表（像 Excel：時間、大小、左右、上下、旋轉、透明、快慢都能直接改，最下面空白列打時間就新增），",
            "  下面是快慢按鈕（慢進慢出、直線、彈跳、衝過頭、慢慢停；套用到勾選的，沒勾就全部）、在播放位置加一個、勾選的刪除、一鍵動作。",
            "‧ 再加 6 種爆款場景：月曆翻頁、放大鏡、電影票根、霓虹招牌、照片堆疊、明信片；爆款範本 79 款。",
            "‧ 剪同款格子按右鍵：換成別張、往前往後移、清空這格。",
            "‧ 「速度曲線」分頁改名「變速」。",
            "",
            "【v3.5 新功能】",
            "‧ 新爆款場景 6 種：漫畫分格（網點、對話框）、報紙頭條（號外）、音樂播放器、聊天對話、旅行路線（地圖飛機）、拼圖；爆款範本增加到 73 款。",
            "‧ 配樂產生器副歌加上主旋律，聽起來更像一首歌。",
            "‧ 一鍵更新：影音工坊放在不能寫入的資料夾時，會先告訴您怎麼辦。",
            "",
            "【v3.4 新功能】",
            "‧ v3.4.1：爆款頁可以搜尋範本（打「生日」「九宮格」…）；剪同款格子可以直接從檔案總管拖照片進來；",
            "  產生的配樂不會再問要不要 AI 聽歌詞；範本自動配的配樂風格更準；一鍵更新前會先告訴您新版有什麼。",
            "‧ 音樂頁「♪ 產生配樂」：電腦自己做背景音樂（輕快流行、感人鋼琴、電子卡點、電影史詩、復古 Lo-fi、溫馨木吉他），",
            "  長度跟影片一樣，沒有版權問題；用範本時素材裡沒有音樂，也會問要不要自動產生一首。",
            "‧ 素材頁「★ 挑最好的照片」：照片很多時，自動挑最清楚、有人臉笑臉、不重複（連拍只留最好一張）的幾張，選取起來給範本用。",
            "‧ 直式（9:16，抖音）的爆款場景重新排版：拼貼、拍立得、散落、放射不再跑出畫面。",
            "‧ 爆款場景畫面加速（輸出更快）；素材頁「資料夾」按鈕在小螢幕被切掉的問題修好。",
            "",
            "【v3.3 新功能】",
            "‧ 一鍵更新：左上「檔案 ▾ → 檢查新版本」，有新版只下載有改的檔案，下載好自動關掉、換新、重新打開。",
            "  開程式時也會自己看一下（一天一次），有新版在下面狀態列告訴您。",
            "‧ 爆款場景裡的影片會動（照片牆、九宮格、取景框…格子裡的影片照常播放）。",
            "‧ 點場景片段，右邊屬性表會列出它用的每一張素材，可以換、可以加、可以拿掉；字的欄位有範例。",
            "‧ 剪同款會告訴您建議放什麼素材（例如：照片兩兩一組、影片效果最好）。",
            "‧ 時間軸上方有金色小點＝音樂的節拍（大點是強拍），拖片段會自動吸到拍子上，手動卡點更容易。",
            "‧ 檔案 →「做封面圖（YouTube 縮圖）」：自動挑最好看的一格，加上專案名稱大字。",
            "‧ 輸出新增「抖音 / Shorts / Reels（直式）」設定。",
            "‧ 自動存檔更安全：先寫暫存檔再換，每 5 分鐘多留一份備份；當機、停電也救得回來。",
            "‧ 小螢幕（1366×768）預設版面：預覽畫面比較大。示範照片再補人像、孩子、時尚。",
            "",
            "【v3.2 新功能】",
            "‧ 左邊新頁「爆款」：照剪映、CapCut、抖音、Filmora 最紅的格式，13 類 67 款：",
            "  熱門卡點、速度卡點、慢動作、照片牆、復古介面、今昔對比、停格翻頁、年度回顧、節日祝福、生活 Vlog、文字快閃、電影大片、蒙版變裝。",
            "‧ 新的「場景」畫面（一段用好幾張素材）：3D 照片牆、九宮格卡點、照片牆拉近、雜誌拼貼、拍立得相簿、相機取景框、日記本、",
            "  VHS 錄影帶、停格動畫、照片翻書、今昔對比、變身對比、年度進度條、倒數計時、十二個月、文字快閃、多重宇宙、名字速度、",
            "  底片膠卷、手機相簿、三格分屏、雙重曝光、照片散落、回憶倒帶、心形拼貼、年份翻牌、時光軸、照片放射（共 28 種）。",
            "‧ 每一款的示範都用不同主題的照片（生日用蛋糕、聖誕用聖誕樹、美食用美食…）。",
            "‧ 剪同款：點一款看示範，示範下面有格子，把素材拖進格子（或按「自動放素材」），按「★ 做成影片」，照格子順序做。",
            "‧ 做好的影片每一段都還能改：點場景片段，右邊可以改上面的字（用 | 分段）。",
            "",
            "【v3.1 新功能】",
            "‧ 範本頁新分類「爆款卡點」12 款（放最前面），照剪映、Filmora 最紅的手法，每一拍都有動作：",
            "  速度卡點、黑閃卡點、定格滑動卡點、色彩重啟卡點、3D 卡點相冊、發光卡點、抖動閃白卡點、變色卡點、",
            "  蒙版開場卡點、故障速度卡點、慢動作美感、甩鏡卡點。",
            "‧ 歌比素材長：素材會輪流再用（影片換不同段落），一直剪到歌結束；素材比歌多：跟著歌一起結束。",
            "‧ 硬體自動分工：開程式時量這台電腦（CPU、記憶體、顯示卡），模糊縮放變形、AI 去背都實測誰快用誰，",
            "  輸出時同時算幾段也自動決定。結果在這個說明視窗最下面。",
            "",
            "【v3.0 新功能】",
            "‧ 招牌鏡頭（特效 →「招牌鏡頭」）：字在人物後面、定格人物介紹、拍立得掉落、雜誌封面、手機畫面框、分屏卡點、人物分身、寬銀幕開場。",
            "  右邊屬性可以改上面的字。新轉場：撕紙、穿越照片、相機快門、條帶分屏。",
            "‧ 範本頁新分類「招牌鏡頭」12 個（放最前面）：主角介紹、字在人後、拍立得回憶、雜誌大片、社群貼文、分屏節奏、分身舞者、電影開場…",
            "‧ 範本會自動配音效：轉場「咻」、重擊「碰」、大字「啵」、定格「咔嚓」；音效在獨立的「音效」軌，不要可以整條靜音。",
            "‧ 更準的卡點：分析強拍、副歌、爆點。前奏剪慢、副歌剪快，重擊只放在強拍，爆點大爆發。",
            "‧ ★ 自動成片（範本頁最上面）：電腦看音樂自己挑範本、副歌放笑臉和最清楚的畫面、統一色調、跨天自動加「第幾天」章節。不用 AI 金鑰。",
            "‧ 人臉偵測換成更準的 YuNet，還會認笑臉。左邊示範改用真實照片。",
            "‧ 檔案 →「開啟 Claude 做的專案…」：在 Claude 對話裡加入素材資料夾請 Claude 做影片，做好的專案在這裡打開修改、輸出。",
            "  專案檔改用相對路徑，資料夾搬家、換磁碟機也打得開。",
            "‧ 音樂頁寫歌改成免費：① 複製請求貼到 Claude 對話（用 Pro）→ ② 把寫好的歌貼回來。付費 API 按鈕預設隱藏。",
            "",
            "【v2.1 新功能】",
            "‧ 音樂頁「Suno 新歌」：在 Suno 網站按下載，新歌會自動出現在清單裡，按「＋ 加入素材」。",
            "  之前請 Claude 寫的歌詞會自動配上，一鍵成片時 AI 會把每一句對準歌聲。",
            "‧ 音樂頁「請 Claude 寫歌」：填主題、曲風、語言、人聲、長度，按「寫歌詞」；寫好按複製，貼到 Suno（要 Claude API 金鑰）。",
            "‧ 範本頁新分類「花俏系」20 個（放在最前面）：霓虹卡點、大字震撼、3D 立體相簿、人物跳出、故障炫光、光速轉場、漫畫分格、歌詞閃耀…",
            "‧ 元素 → 我的素材包：「推薦下載 ▾」直接打開 Mixkit / Pexels 免費光效影片。",
            "",
            "【v2.0 新功能】",
            "‧ 專業設計字型 15 套（Google Fonts，免費可商用）：思源宋體、思源黑體、霞鶩文楷、芫荽、粉圓、霞鶩漫黑，",
            "  英文 Bebas Neue、Anton、Cinzel、Playfair、Great Vibes、Pacifico…。文字樣式多了電影宋體、金字宋體、文青手寫、英文電影等 10 種。",
            "‧ AI 3D 照片（特效 →「AI 3D 照片」）：AI 算出照片的遠近，前景背景分開移動，像剪映的 3D 推鏡。",
            "  電影感、旅行、回憶、婚禮等專業範本會自動用在照片上。第一次用要下載 AI 模型（約 66MB）。",
            "‧ AI 人物特效（特效 →「AI 人物特效」）：人物描邊、霓虹外框、發光、背景黑白 / 模糊 / 變暗、人物放大跳出、殘影。",
            "‧ 素材包（元素 →「我的素材包」）：把網路下載的真實光效影片（Pexels、Mixkit 搜尋 light leak、dust、bokeh）放進資料夾，",
            "  就能直接疊到畫面上（黑色自動透明）；專業範本也會自動改用這些真實光效，比程式畫的更自然。",
            "",
            "【v0.7 新功能】",
            "‧ 專業範本增加到 62 個：新增「分割拼貼」（兩格、三格直條、四宮格、子母畫面）和「歌詞 MV」類，",
            "  每一拍都有節拍特效（放射模糊、閃光、色差、殘影、黑白閃、彩色閃、故障條…），快速運鏡會自動加動態模糊。",
            "‧ 一鍵成片自動加字幕：素材裡有歌詞檔（.lrc / .srt）就直接用；沒有的話可以讓 AI 聽歌詞，字幕會跟著歌聲變色。",
            "‧ 特效裡多了 14 種「節拍」特效可以自己用；片段屬性多了「動態模糊」。",
            "",
            "【v0.6 新功能】",
            "‧ 範本 →「一鍵成片」換成 43 個專業範本（13 類）：每一段都有運鏡、變速、節拍重擊（閃白、震動、故障、光速線）、照片拼貼、大字卡點，",
            "  整支加調色、漏光、灰塵、散景、電影黑邊、片頭序列、片尾名單。點一下中間就播放示範。",
            "‧ 一鍵成片會自動挑影片最精彩的段落、照片依拍攝時間排好、跳過重複和太糊的、直式畫面對準人臉、跟著音樂節拍剪。",
            "",
            "【v0.5 新功能】",
            "‧ 左邊每一格（轉場、濾鏡、特效、字卡、元素、貼圖、文字動畫、範本）都會動，點一下中間播放示範，雙擊套用，也可以拖到時間軸。",
            "‧ 點左邊的素材，中間就預覽；拖到時間軸任何位置都可以，拖到最下面的空白會開新軌道。",
            "‧ 時間軸：方向鍵移動片段；點片段中間的空白按 Delete 接起來；軌道右邊的垃圾桶刪除軌道；最下面「＋ 加軌道」。",
            "‧ 右上角「版面 ▾」：預設 / 大預覽 / 大時間軸 / 大素材區、隱藏左右面板、字體大小、介面縮放。分隔線都能拖。",
            "‧ 預覽改在背景算，不會卡住；播放時先用低畫質，停下來再變清楚。預覽畫質在播放鍵右邊。",
            "‧ 輸出：一鍵預設（YouTube、手機、高畫質保存…）、解析度到 4K、每秒張數、位元率、聲音品質、MKV、只輸出 MP3 / WAV。",
            "",
            "【v0.4 新功能】",
            "‧ 左邊「字卡」：片頭標題、電影片頭、電影片尾名單、人名條、地點日期、倒數章節、說明標註、社群提醒、引言（68 種）。",
            "‧ 左邊「元素」：會動的光效、粒子、邊框、箭頭標示、裝飾、動態背景（105 種）。",
            "‧ 左邊「音效」：56 種音效，點一下試聽、雙擊加入。",
            "‧ 文字動畫：逐字進場、逐字出場、循環動畫（一直動），在文字的屬性裡選。",
            "‧ 左邊「範本」：一鍵成片（15 種，自動排成整支影片）＋風格範本（30 種）。",
            "‧ 左邊「文字」→「字幕表」：像 Excel 一樣整批編輯字幕，匯入匯出 SRT、合併、拆開、提早延後、換樣式。",
            "‧ 轉場 72 種、特效 57 種、濾鏡 53 種（有分類）。",
            "",
            ])

    def confirm(self, text) -> bool:
        mb = QMessageBox(self)
        mb.setWindowTitle("確認")
        mb.setText(text)
        yes = mb.addButton("確定", QMessageBox.AcceptRole)
        mb.addButton("取消", QMessageBox.RejectRole)
        mb.exec()
        return mb.clickedButton() == yes

    # ================================================================ 復原
    def undo(self):
        self.helper.on_undo()
        p = self.hist.undo(self.p)
        if p:
            p.mode, p.path = self.p.mode, self.p.path      # 模式和存檔位置不算在復原裡
            self.p = p
            self.after_undo()
            self.say("已復原")

    def redo(self):
        p = self.hist.redo(self.p)
        if p:
            p.mode, p.path = self.p.mode, self.p.path
            self.p = p
            self.after_undo()
            self.say("已重做")

    def after_undo(self):
        self.sel = [cid for cid in self.sel if self.p.clip(cid)]
        self.audio_sig = ""
        self.refresh_all()
        if self.right_mode == "subs":
            self.sub_panel.reload()
        self.save_timer.start()

    # ================================================================ 專案
    def autosave_path(self):
        return os.path.join(os.path.dirname(proxy.cache_dir()), "自動存檔.avproj")

    @staticmethod
    def _safe_write(path, data, keep_bak=False):
        """先寫到暫存檔再換掉（寫到一半當機或停電，原本的檔案不會壞）。"""
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(data)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        if keep_bak and os.path.exists(path):
            try:
                os.replace(path, path + ".bak")
            except OSError:
                pass
        os.replace(tmp, path)

    def autosave(self):
        try:
            data = self.p.to_json()
            if self.p.clips or not os.path.exists(self.autosave_path()):
                import time as _t
                # 每 5 分鐘留一份上一版（萬一這一版有問題還能找回）
                bak = self.autosave_path() + ".bak"
                old = not os.path.exists(bak) or _t.time() - os.path.getmtime(bak) > 300
                self._safe_write(self.autosave_path(), data, keep_bak=old)
            if self.p.path and self.cfg.autosave:
                base = os.path.dirname(self.p.path)
                self._safe_write(self.p.path, self.p.to_json(base) if self.p.path.endswith(".avproj") else data)
        except OSError:
            pass

    def restore_session(self):
        path = self.autosave_path()
        if os.environ.get("AV_SMOKE"):
            return
        for cand in (path, path + ".bak"):
            if not os.path.exists(cand):
                continue
            try:
                self.p = Project.from_json(open(cand, encoding="utf-8").read())
                if cand.endswith(".bak"):
                    self._restored_from_bak = True
                return
            except Exception:
                continue
        self.p = Project.new()

    def new_token(self):
        """換了一個專案（開新的、開舊檔）：匯出清單用這個分辨「現在開著的還是不是同一支」。"""
        import uuid
        self.proj_token = uuid.uuid4().hex[:12]
        self.qs.setValue("proj_token", self.proj_token)

    def new_project(self):
        if self.p.clips and not self.confirm("開新專案？現在這一支會先存好，在「檔案 → 最近的專案」找得到。"):
            return
        self.fresh_project()

    def stash_project(self) -> str:
        """要換成別支影片以前：做到一半、還沒存成檔案的，自動存進「影音工坊專案」並列進最近的專案。
        （自動存檔只有一份，換了新的一支就會被蓋掉。）"""
        if not self.p.clips:
            return ""
        try:
            if self.p.path:
                now = self.p.to_json(os.path.dirname(os.path.abspath(self.p.path)))
                try:
                    same = open(self.p.path, encoding="utf-8").read() == now
                except OSError:
                    same = False
                if same or self.cfg.autosave:           # 關掉自動存檔的人：不動他的檔案，另外存一份
                    if not same:
                        self._safe_write(self.p.path, now)
                    self._remember(self.p.path)
                    return self.p.path
            import time as _t
            d = os.path.join(os.path.dirname(self.autosave_path()), "影音工坊專案")
            os.makedirs(d, exist_ok=True)
            nm = self.p.name if self.p.name not in ("", "未命名專案") else "做到一半的影片"
            nm = re.sub(r'[\\/:*?"<>|]+', "", nm).strip() or "影片"
            path = unique(os.path.join(d, f"{nm} {_t.strftime('%m月%d日 %H點%M分')}.avproj"))
            self._safe_write(path, self.p.to_json(d))
            self._remember(path)
            return path
        except OSError as ex:
            self.say(f"存不了現在這一支：{ex}", "error")
            return ""

    def fresh_project(self):
        """開一支空的（現在這一支先存好）。"""
        self.stash_project()
        self.pause()
        self.checkpoint()
        self.p = Project.new(self.p.ratio)
        self.new_token()
        self.sel, self.in_out, self.playhead = [], None, 0.0
        self.audio_sig = ""
        self.refresh_all()
        self.save_timer.start()

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(self, "開啟專案", self._start_dir("proj_dir"), "影音工坊專案 (*.avproj)")
        if path:
            self.load_project(path)

    def open_claude_project(self, folder=None):
        """選您給 Claude 的資料夾，列出 Claude 放在裡面的專案（新的在前），點一下打開。"""
        if not folder:
            folder = QFileDialog.getExistingDirectory(self, "選您給 Claude 的資料夾", self._start_dir("claude_dir"))
        if not folder:
            return
        self.qs.setValue("claude_dir", folder)
        found = []
        for root, dirs, files in os.walk(folder):
            if root[len(folder):].count(os.sep) > 1:
                dirs[:] = []
                continue
            for f in files:
                if f.lower().endswith(".avproj"):
                    found.append(os.path.join(root, f))
        if not found:
            self.say("這個資料夾裡還沒有專案。在 Claude 對話裡加入這個資料夾，請 Claude 做影片。", "warn")
            return
        found.sort(key=lambda p: -os.path.getmtime(p))
        if len(found) == 1:
            self.load_project(found[0])
            return
        import time as _t
        m = QMenu(self)
        for p in found[:20]:
            info = ""
            try:
                d = json.loads(open(p, encoding="utf-8").read())
                info = "　" + (d.get("note", "")[:24] or "")
                info = ("　🤖" if d.get("made_by") == "Claude" else "") + info
            except Exception:
                pass
            when = _t.strftime("%m/%d %H:%M", _t.localtime(os.path.getmtime(p)))
            m.addAction(f"{when}　{os.path.relpath(p, folder)}{info}", lambda p=p: self.load_project(p))
        m.exec(QCursor.pos())

    def load_project(self, path):
        self.stash_project()                 # 現在這一支先存好（同一個檔案再開一次也不會掉修改）
        try:
            p = Project.from_json(open(path, encoding="utf-8").read(), os.path.dirname(os.path.abspath(path)))
        except Exception as ex:
            self.say(f"開不了專案：{ex}", "error")
            return
        self.pause()
        self.close_start_page()
        self.checkpoint()
        p.path = path
        self.p = p
        self.new_token()
        self.sel, self.in_out, self.playhead = [], None, 0.0
        self.audio_sig = ""
        self._remember(path)
        missing = [c.path for c in p.clips if c.path and not os.path.exists(c.path)]
        self.refresh_all()
        self.timeline.zoom_fit()
        self.say(f"已開啟：{os.path.basename(path)}" + (f"（有 {len(missing)} 個檔案找不到）" if missing else "")
                 + (f"　說明：{p.note[:60]}" if p.note else ""), "warn" if missing else "ok")
        from . import projtools
        if projtools.missing_files(p) and self.confirm(
                f"這個專案有 {len(projtools.missing_files(p))} 個照片影片找不到（可能搬了資料夾）。\n"
                "要選一個資料夾讓我找找看嗎？（會連子資料夾一起找同檔名的檔案）"):
            self.relink_media()

    def save(self):
        if not self.p.path:
            return self.save_as()
        try:
            with open(self.p.path, "w", encoding="utf-8") as f:
                f.write(self.p.to_json(os.path.dirname(os.path.abspath(self.p.path))))
            self._remember(self.p.path)
            self.say(f"已儲存：{os.path.basename(self.p.path)}", "ok")
        except OSError as ex:
            self.say(f"存檔失敗：{ex}", "error")

    def save_as(self):
        path, _ = QFileDialog.getSaveFileName(self, "另存專案", os.path.join(self._start_dir("proj_dir"), self.p.name + ".avproj"),
                                              "影音工坊專案 (*.avproj)")
        if not path:
            return
        if not path.endswith(".avproj"):
            path += ".avproj"
        self.qs.setValue("proj_dir", os.path.dirname(path))
        self.p.path = path
        if self.p.name == "未命名專案":
            self.p.name = os.path.splitext(os.path.basename(path))[0]
        self.save()
        self.refresh_all()

    def _remember(self, path):
        rec = [p for p in json.loads(self.qs.value("recent", "[]") or "[]") if p != path]
        self.qs.setValue("recent", json.dumps([path] + rec[:9], ensure_ascii=False))

    def import_mvmaker(self):
        path, _ = QFileDialog.getOpenFileName(self, "匯入 MV 製作工具專案", self._start_dir(), "MV 專案 (*.MV專案.json *.json)")
        if not path:
            return
        from mvmaker.core import Project as MVP, build_plan, lyric_spans
        try:
            mp = MVP.from_json(open(path, encoding="utf-8").read())
        except Exception as ex:
            self.say(f"讀不到：{ex}", "error")
            return
        self.checkpoint()
        p = Project.new("16:9" if mp.style.orientation == "16:9" else "9:16")
        v1 = next(t for t in p.tracks if t.kind == "video" and t.name == "影片 1")
        mu = next(t for t in p.tracks if t.kind == "audio")
        tx = p.tracks[0]
        if mp.song:
            p.clips.append(Clip("audio", mu.id, 0, mp.song_duration, mp.song, name=os.path.basename(mp.song),
                                src_len=mp.song_duration))
        for seg in build_plan(mp):
            c = seg.clip
            k = c.kind
            cl = Clip(k, v1.id, seg.t0, seg.dur, c.path, name=os.path.basename(c.path), src_in=seg.src_start,
                      src_len=probe(c.path)["duration"] if k == "video" else 0, motion=seg.motion if k == "photo" else "無",
                      trans="淡入淡出" if seg.t0 > 0 else "無", mute=not c.keep_audio)
            p.clips.append(cl)
        for s, e, text in lyric_spans(mp.lyrics, mp.song_duration):
            cl = Clip("text", tx.id, s, e - s, text=text, y=0.36, font_size=mp.style.font_size)
            p.clips.append(cl)
        p.media = list(dict.fromkeys([c.path for c in p.clips if c.path]))
        self.p = p
        self.refresh_all()
        self.timeline.zoom_fit()
        self.say("已匯入 MV 製作工具的專案", "ok")

    # ================================================================ 輸出
    def do_export(self):
        if self.jobs.busy():
            self.say("還有工作在進行，請稍候", "warn")
            return
        if self.p.duration() <= 0:
            self.say("時間軸是空的", "warn")
            return
        from . import projtools
        _a, _b = (self.in_out if (self.exp.range != "全部" and self.in_out) else (0.0, self.p.duration()))
        errs, warns = projtools.preflight(self.p, _a, _b)
        if errs:
            self.say("不能輸出：" + "；".join(errs), "error")
            return
        if warns and not self.confirm("輸出前檢查，有幾件事提醒您：\n\n・" + "\n・".join(warns) +
                                      "\n\n要照樣輸出嗎？（按否可以先回去改）"):
            return
        audio = self.p.mode == "audio"
        from .export import VIDEO_FORMATS, AUDIO_ONLY, BITRATES, AUDIO_BITRATES
        from .audio import AUDIO_FORMATS
        afmt = self.exp.afmt
        if not audio and self.exp.fmt in AUDIO_ONLY:
            audio, afmt = True, AUDIO_ONLY[self.exp.fmt]
        ext = AUDIO_FORMATS[afmt][0] if audio else VIDEO_FORMATS[self.exp.fmt]["ext"]
        base = self.p.name if self.p.name != "未命名專案" else "影音工坊"
        tag = "" if audio else f"_{self.p.ratio.replace(':', 'x')}_{self.exp.resolution}"
        d = self._start_dir("out_dir")
        sug = unique(os.path.join(d, f"{base}{tag}_v1{ext}"))
        path, _ = QFileDialog.getSaveFileName(self, "輸出", sug, f"*{ext}")
        if not path:
            return
        if not path.lower().endswith(ext):
            path += ext
        self.export_start(path)

    def export_plan(self, exp=None, mode=None):
        """輸出用的格式：(只要聲音?, 聲音格式, 副檔名)。"""
        from .export import VIDEO_FORMATS, AUDIO_ONLY
        from .audio import AUDIO_FORMATS
        exp = exp or self.exp
        audio = (mode or self.p.mode) == "audio"
        afmt = exp.afmt
        if not audio and exp.fmt in AUDIO_ONLY:
            audio, afmt = True, AUDIO_ONLY[exp.fmt]
        ext = AUDIO_FORMATS[afmt][0] if audio else VIDEO_FORMATS[exp.fmt]["ext"]
        return audio, afmt, ext

    def _export_gl(self, exp):
        """「算畫面用顯示卡」— 輸出的子行程會照環境變數（v4.16）。"""
        self.renderer.use_gl = getattr(self.exp, "gl", "") != "不使用"
        if getattr(exp, "gl", "") == "不使用":
            os.environ["AV_GL"] = "0"
        elif os.environ.get("AV_GL") == "0":
            os.environ.pop("AV_GL", None)

    def export_job(self, p, exp, path, a, b, title, on_done, on_fail):
        """輸出一支（匯出清單用）：p 是複本，照 exp 的設定存到 path。"""
        from . import export as ex
        audio, afmt, _ext = self.export_plan(exp, p.mode)
        p.chapter_bar = getattr(exp, "chapter_bar", "不要") != "不要" and not audio
        self._export_gl(exp)
        if audio:
            self.jobs.run(title, ex.export_audio, p, path, afmt, a, b, on_done=on_done, on_fail=on_fail)
        else:
            self.jobs.run(title, ex.export_video_safe, p, path, exp.fmt, exp.resolution, int(exp.fps), exp.quality, exp.hw, a, b,
                          on_done=on_done, on_fail=on_fail, bitrate=ex.BITRATES.get(exp.bitrate),
                          abitrate=ex.AUDIO_BITRATES.get(exp.abitrate, "256k"))

    def export_start(self, path, on_all=None, on_fail=None):
        """v4.21：開始輸出到 path（匯出頁和舊的存檔對話框共用）。on_all(檔案清單, 秒數) 全部好了時呼叫。"""
        from .export import BITRATES, AUDIO_BITRATES
        audio, afmt, ext = self.export_plan()
        self.qs.setValue("out_dir", os.path.dirname(path))
        a, b = (self.in_out if (self.exp.range != "全部" and self.in_out) else (0.0, self.p.duration()))
        snap = self.p.copy()
        snap.chapter_bar = getattr(self.exp, "chapter_bar", "不要") != "不要" and not audio
        self.pause()
        t0 = time.time()
        from . import export as ex
        self._export_gl(self.exp)

        from .app import ALSO_RATIOS
        extra = [r for r in ALSO_RATIOS.get(getattr(self.exp, "also", "不要"), []) if r != self.p.ratio] if not audio else []
        outs = []

        def done(res):
            self.last_out = res
            self.b_open.show()
            outs.append(res)
            if extra:
                r = extra.pop(0)
                snap2 = self.p.copy()
                snap2.chapter_bar = snap.chapter_bar
                snap2.ratio = r            # 照片影片會自己照新比例填滿（和按上面比例按鈕一樣）
                nm = {"9:16": "直式", "1:1": "方形", "16:9": "橫式"}.get(r, r.replace(":", "x"))
                p2 = unique(os.path.splitext(path)[0] + f"_{nm}{ext}")
                self.say(f"第 {len(outs)} 支好了，接著輸出{nm}版（{r}）…", "ok")
                self.jobs.run(f"輸出{nm}版", ex.export_video_safe, snap2, p2, self.exp.fmt, self.exp.resolution, int(self.exp.fps),
                              self.exp.quality, self.exp.hw, a, b, on_done=done, on_fail=on_fail,
                              bitrate=BITRATES.get(self.exp.bitrate), abitrate=AUDIO_BITRATES.get(self.exp.abitrate, "256k"))
                return
            names = "、".join(os.path.basename(x) for x in outs)
            st = ex.speed_text(ex.LAST_REPORT, 3) if not audio else ""
            self.say(f"輸出完成：{names}（{(time.time() - t0) / 60:.1f} 分鐘）"
                     + (f"。最花時間：{st}" if st else ""), "ok")
            if on_all:
                on_all(list(outs), time.time() - t0)
            # v5.8：歌詞 MV 匯出好了，旁邊順便寫 YouTube 說明（標題、章節、歌詞、出處、標籤）和封面圖
            from . import ytext
            if not audio and outs and ytext.is_lyric_mv(snap):
                def _yt(progress, cancelled, log):
                    return ytext.write_extras(snap, outs[0], log=log)

                def _yt_done(files):
                    self.say("YouTube 說明和封面也做好了：" + "、".join(os.path.basename(f) for f in files)
                             + "（在影片旁邊，打開說明檔複製貼上就好）", "ok")
                self.jobs.run("YouTube 說明", _yt, on_done=_yt_done)

        if audio:
            self.jobs.run("輸出音樂", ex.export_audio, snap, path, afmt, a, b, on_done=done, on_fail=on_fail)
        else:
            self.jobs.run("輸出影片", ex.export_video_safe, snap, path, self.exp.fmt, self.exp.resolution, int(self.exp.fps),
                          self.exp.quality, self.exp.hw, a, b, on_done=done, on_fail=on_fail,
                          bitrate=BITRATES.get(self.exp.bitrate), abitrate=AUDIO_BITRATES.get(self.exp.abitrate, "256k"))

    def snapshot(self):
        path, _ = QFileDialog.getSaveFileName(self, "存成圖片",
                                              unique(os.path.join(self._start_dir("out_dir"), f"截圖_{int(self.playhead)}s.png")),
                                              "圖片 (*.png *.jpg)")
        if path:
            from .export import snapshot
            snapshot(self.p, self.playhead, path)
            self.last_out = path
            self.b_open.show()
            self.say(f"已存圖片：{os.path.basename(path)}", "ok")

    # ---------------------------------------------------------------- 專案工具
    def relink_media(self):
        from . import projtools
        miss = projtools.missing_files(self.p)
        if not miss:
            self.say("所有素材都找得到，不用找", "ok")
            return
        start = os.path.dirname(miss[0])
        while start and not os.path.isdir(start):
            nxt = os.path.dirname(start)
            if nxt == start:
                break
            start = nxt
        d = QFileDialog.getExistingDirectory(self, f"有 {len(miss)} 個檔案不見了：選要找的資料夾（含子資料夾）",
                                             start if os.path.isdir(start or "") else self._start_dir("media_dir"))
        if not d:
            return
        self.say("找檔案中…", "info")
        QApplication.processEvents()
        p, ok, left = projtools.relink(self.p, d)
        if not ok:
            self.say(f"在「{os.path.basename(d) or d}」裡沒找到同檔名的檔案（還缺 {left} 個）", "warn")
            return
        self.checkpoint()
        p.media = [m for m in p.media if os.path.exists(m)] + \
            [c.path for c in p.clips if c.path and os.path.exists(c.path) and c.path not in p.media
             and c.kind in ("photo", "video", "audio")]
        p.media = list(dict.fromkeys(p.media))
        self.p = p
        self.audio_sig = ""
        self.refresh_all()
        self.say(f"找回 {ok} 個檔案" + (f"，還缺 {left} 個（可以再選別的資料夾）" if left else "，全部都找到了"),
                 "warn" if left else "ok")

    def pack_project(self):
        from . import projtools
        if not self.p.clips:
            self.say("時間軸是空的", "warn")
            return
        files = [f for f in projtools.all_files(self.p) if os.path.exists(f)]
        mb = sum(os.path.getsize(f) for f in files) / 1e6
        d = QFileDialog.getExistingDirectory(self, f"打包到哪裡？（會建一個新資料夾，約 {mb:.0f} MB）",
                                             self._start_dir("out_dir"))
        if not d:
            return
        name = (self.p.name if self.p.name != "未命名專案" else "影音工坊專案") + "_打包"
        k, nm = 1, name
        while os.path.exists(os.path.join(d, nm)):
            k += 1
            nm = f"{name}{k}"
        self.say(f"打包中…（{len(files)} 個檔案）", "info")
        QApplication.processEvents()
        try:
            path, n = projtools.pack(self.p, d, nm)
        except Exception as ex:
            self.say(f"打包失敗：{ex}", "error")
            return
        self.say(f"打包好了：{nm}（{n} 個檔案）。整個資料夾複製到別台電腦，用「檔案 ▾ → 開啟專案」打開 {os.path.basename(path)}", "ok")

    # ---------------------------------------------------------------- 我的範本
    def save_my_template(self):
        from PySide6.QtWidgets import QInputDialog
        from . import mytpl
        if not any(c.kind in ("photo", "video") for c in self.p.clips):
            self.say("時間軸上還沒有照片或影片", "warn")
            return
        nm0 = self.p.name if self.p.name != "未命名專案" else "我的範本"
        name, ok = QInputDialog.getText(self, "存成我的範本", "範本名稱：", text=nm0)
        if not ok or not name.strip():
            return
        if name.strip() in mytpl.names() and not self.confirm(f"已經有「{name.strip()}」了，要蓋過去嗎？"):
            return
        path, n = mytpl.save(self.p, name.strip())
        self.say(f"存好了：我的範本「{name.strip()}」（{n} 格素材）。下次按「檔案 ▾ → 用我的範本做新影片」，"
                 "換一批照片就做出一樣的影片。", "ok")

    def use_my_template(self, name):
        from mvmaker.core import IMAGE_EXT, VIDEO_EXT
        from . import mytpl
        sel = self.library.selected_media() if hasattr(self.library, "selected_media") else []
        media = [m for m in (sel or self.p.media) if os.path.splitext(m)[1].lower() in (IMAGE_EXT | VIDEO_EXT)]
        if not media:
            self.say("先在左邊「素材」匯入照片影片（可以先選取要用的），再用我的範本", "warn")
            return
        need = mytpl.info(name).get("slots", 0)
        if self.p.clips and not self.confirm(f"用我的範本「{name}」做新影片：時間軸會換成新的（可以按復原）。\n"
                                             f"範本有 {need} 格，您的素材 {len(media)} 個" +
                                             ("（不夠的會輪流用）" if len(media) < need else "") + "。要繼續嗎？"):
            return
        try:
            p = mytpl.apply(name, media)
        except Exception as ex:
            self.say(f"我的範本用不了：{ex}", "error")
            return
        self.pause()
        self.checkpoint()
        p.ratio = p.ratio or self.p.ratio
        p.path = None
        p.media = list(dict.fromkeys(self.p.media + p.media))
        self.p = p
        self.new_token()
        self.sel, self.in_out, self.playhead = [], None, 0.0
        self.audio_sig = ""
        self.refresh_all()
        self.timeline.zoom_fit()
        self.say(f"用我的範本「{name}」做好了（{len(media)} 個素材放進 {need} 格）。每一段都還能改。", "ok")

    def delete_my_template(self, name):
        from . import mytpl
        if self.confirm(f"刪除我的範本「{name}」？（只刪範本，不會刪到照片影片）"):
            mytpl.delete(name)
            self.say(f"已刪除我的範本「{name}」", "ok")

    def make_cover(self):
        """自動挑最好看的一格＋專案名稱大字，存成封面圖（播放頭停在想要的畫面就用那一格）。"""
        if not self.p.clips:
            self.say("時間軸上還沒有東西", "warn")
            return
        name = (self.p.name or "").strip()
        if name in ("", "未命名專案"):
            name = ""
        path, _ = QFileDialog.getSaveFileName(self, "存封面圖", unique(os.path.join(self._start_dir("out_dir"),
                                                                                   f"{name or '影片'}_封面.jpg")),
                                              "圖片 (*.jpg)")
        if not path:
            return
        use_head = 0.05 < self.playhead < self.p.duration() - 0.05 and getattr(self, "_cover_from_head", False)

        def job(progress, cancelled, log):
            from .cover import make_cover
            log("挑最好看的一格…" if not use_head else "用播放頭的畫面…")
            return make_cover(self.p, path, self.playhead if use_head else None, name)

        def done(t):
            self.last_out = path
            self.b_open.show()
            self.say(f"封面圖存好了：{os.path.basename(path)}（用 {fmt_time(t)} 的畫面"
                     + ("，標題用專案名稱" if name else "；專案名稱填了會自動放大字標題") + "）", "ok")

        self.jobs.run("做封面圖", job, on_done=done)

    # ================================================================ 背景工作狀態
    def _job_started(self, title):
        self.progress.setValue(0)
        self.say(f"{title}…")

    def _job_busy(self, busy):
        try:
            from .fxgrid import worker
            worker().set_paused(busy)
            self.timeline.pics.set_paused(busy)
        except Exception:
            pass
        self.progress.setVisible(busy)
        self.b_cancel.setVisible(busy)

    def _job_finished(self, ok, msg):
        if not ok:
            self.say(msg, "warn" if "取消" in msg else "error")
        elif not self.status.text().startswith("輸出完成") and not self.status.property("kind") == "ok":
            self.say(msg, "ok")

    def cancel_job(self):
        if self.confirm("確定要取消目前的工作嗎？"):
            self.jobs.cancel()

    def closeEvent(self, e):
        if self.jobs.busy() and not self.confirm("還有工作在進行，確定要關閉嗎？"):
            e.ignore()
            return
        self._closing = True
        self.jobs.cancel()
        self.ai.stop()
        self.watch.stop()
        self.autosave()
        self.pause()
        if self.player:
            self.player.close()
        if self._eng:
            self._eng.close()
        self.renderer.stop()
        if self.start_page is not None:
            self.start_page.shutdown()
        self.meter_timer.stop()
        self.mixer_panel.stop()
        self.timeline.pics.stop()
        from .fxgrid import shutdown
        shutdown()
        super().closeEvent(e)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        proj = [f for f in files if f.endswith(".avproj")]
        if proj:
            self.load_project(proj[0])
            return
        media = []
        for f in files:
            if os.path.isdir(f):
                media += sorted(os.path.join(f, x) for x in os.listdir(f) if media_kind(x))
            elif media_kind(f):
                media.append(f)
        if media:
            self.close_start_page()
            self.add_to_library(media)


# ---------------------------------------------------------------- 小工具
def kind_of_clip(c: Clip) -> str:
    if c.kind == "card":
        return "text"
    return "video" if c.kind in ("video", "photo", "color", "adjust", "element") else c.kind


def QCursorPos():
    from PySide6.QtGui import QCursor
    return QCursor.pos()


def unique(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    base = re.sub(r"_v\d+$", "", base)
    n = 2
    while os.path.exists(f"{base}_v{n}{ext}"):
        n += 1
    return f"{base}_v{n}{ext}"


def read_text(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-16", "cp950", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "ignore")


def srt_time(t):
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f"{h:02d}:{m:02d}:{int(s):02d},{int(round((s - int(s)) * 1000)) % 1000:03d}"


def parse_srt(text):
    out = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", block)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        s = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        e = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        lines = block[m.end():].strip().split("\n")
        out.append((s, e, "\n".join(l for l in lines if l.strip())))
    return out
