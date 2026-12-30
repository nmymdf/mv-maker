"""v0.3 的主視窗動作：貼圖、範本、調整圖層、分割畫面、錄螢幕、錄鏡頭、群組、全螢幕預覽、磁吸主軌。"""
from __future__ import annotations

import os
import subprocess
import sys
import time

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QPixmap, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import QFileDialog, QMenu, QMessageBox, QInputDialog, QLabel, QWidget, QVBoxLayout

from mvmaker.media import probe, tool, popen

from . import proxy
from .model import Clip, new_id
from .timeline import fmt_tc

SPLIT_LAYOUTS = {
    "左右兩格": [(-0.25, 0, 0.5, 1.0), (0.25, 0, 0.5, 1.0)],
    "上下兩格": [(0, -0.25, 1.0, 0.5), (0, 0.25, 1.0, 0.5)],
    "三格（左大右二）": [(-0.25, 0, 0.5, 1.0), (0.25, -0.25, 0.5, 0.5), (0.25, 0.25, 0.5, 0.5)],
    "三格（直排）": [(-1 / 3, 0, 1 / 3, 1.0), (0, 0, 1 / 3, 1.0), (1 / 3, 0, 1 / 3, 1.0)],
    "四格": [(-0.25, -0.25, 0.5, 0.5), (0.25, -0.25, 0.5, 0.5), (-0.25, 0.25, 0.5, 0.5), (0.25, 0.25, 0.5, 0.5)],
    "子母畫面（右下小窗）": [(0, 0, 1.0, 1.0), (0.3, 0.28, 0.32, 0.32)],
}


def _plain_lyrics(path):
    """純文字歌詞（沒有時間標記）→ 句子清單；有時間標記或不是 txt 就回傳 None。"""
    if not path.lower().endswith(".txt"):
        return None
    try:
        text = open(path, encoding="utf-8-sig").read()
    except Exception:
        return None
    import re as _re
    if _re.search(r"\d+:\d{2}", text):
        return None
    from .songwriter import singable_lines
    lines = singable_lines(text)
    return lines or None


def _rows_from_starts(lines, starts, total, ends=None):
    res = None
    if isinstance(starts, tuple) and len(starts) == 3:  # auto_lyrics(chars=True) 回傳 (開始, 結束, 逐字時間)
        starts, ends, res = starts
    elif isinstance(starts, tuple):                    # auto_lyrics(spans=True) 回傳 (開始, 結束)
        starts, ends = starts
    known = [(i, t) for i, t in enumerate(starts) if t is not None]
    if not known:
        return None
    st = list(starts)
    # 沒對到的句子：在前後對到的句子之間平均分
    for i in range(len(st)):
        if st[i] is None:
            prev = max([k for k in known if k[0] < i], default=(-1, 0.0), key=lambda k: k[0])
            nxt = min([k for k in known if k[0] > i], default=(len(st), total), key=lambda k: k[0])
            st[i] = prev[1] + (nxt[1] - prev[1]) * (i - prev[0]) / max(1, nxt[0] - prev[0])
    rows = []
    for i, t in enumerate(st):
        end = st[i + 1] if i + 1 < len(st) else min(total, t + 6)
        end = min(end, t + 8)
        if ends and i < len(ends) and ends[i] is not None and starts[i] is not None:
            end = min(end, ends[i])                    # 唱完就收（間奏不掛字）
        if end - t > 0.3:
            row = {"start": float(t), "end": float(end), "text": lines[i]}
            if res and i < len(res) and res[i]:
                from .lyricsync import words_of
                row["words"] = words_of(lines[i], res[i])     # 逐字時間 → 字幕卡拉OK填色
            rows.append(row)
    return rows or None


def _style_for(t: dict) -> str:
    """範本 → 配樂風格"""
    cat = t.get("cat", "")
    desc = t.get("desc", "")
    name_desc = desc + t.get("sfx_set", "")
    if "聖誕" in name_desc:
        return "聖誕鈴聲"
    if any(k in name_desc for k in ("新春", "過年", "拜年", "紅包", "恭喜發財", "尾牙", "春酒")):
        return "新春喜氣"
    if "新生兒" in desc or "搖籃" in desc:
        return "搖籃曲"
    if "河燈" in desc:
        return "東方古風"
    if "藍調" in desc or ("公路" in desc and "大看板" in desc):
        return "藍調搖擺"
    if "電影預告" in desc:
        return "電影史詩"
    if "幻燈機" in desc:
        return "懷舊華爾茲"
    if "長廊" in desc and "木框照片" in desc:
        return "感人鋼琴"
    if "上色" in desc and "老照片" in desc:
        return "感人鋼琴"
    if "翻牌" in desc and "出發看板" in desc:
        return "輕快流行"
    if "限時動態" in desc:
        return "輕快流行"
    if "腳踏車" in desc or "單車" in desc:
        return "輕快流行"
    if "紙船" in desc:
        return "可愛童趣"
    if "燈塔" in desc:
        return "感人鋼琴"
    if "冰封" in desc or "冰塊" in desc:
        return "感人鋼琴"
    if "冰淇淋" in desc:
        return "可愛童趣"
    if "衝浪" in desc or "雷鬼" in desc or "海島" in desc:
        return "雷鬼假期"
    if "音樂盒" in desc or "照相館" in desc:
        return "懷舊華爾茲"
    if "明年年份" in desc or "願望清單" in desc:
        return "新年倒數"
    if "行李提領" in desc or "手搖飲" in desc or "爆米花" in desc:
        return "輕快流行"
    if any(k in desc for k in ("新幹線", "溫泉", "泡湯", "繪馬", "神社", "拉麵", "風鈴")):
        return "日本和風"
    if any(k in desc for k in ("保齡球", "迪斯可", "霓虹燈", "飛鏢")):
        return "迪斯可派對"
    if any(k in desc for k in ("母親節", "父親節", "教師節")):
        return "溫馨木吉他"
    if any(k in desc for k in ("湯圓", "冬至", "毛線", "溫泉", "泡湯")):
        return "溫馨木吉他"
    if any(k in desc for k in ("露營", "營火", "入厝", "新居")):
        return "溫馨木吉他"
    if any(k in desc for k in ("情人節", "告白", "紀念日", "戀愛", "婚禮", "喜帖", "金婚", "摩天輪")):
        return "浪漫情歌"
    if any(k in desc for k in ("運動會", "衝線", "終點")):
        return "熱血搖滾"
    if any(k in desc for k in ("登山", "健行", "爬山", "夜市", "小吃", "機窗", "靠窗")):
        return "輕快流行"
    if "露天電影院" in desc:
        return "感人鋼琴"
    if any(k in desc for k in ("轉盤", "抽獎", "尾牙", "地球儀", "環遊")):
        return "輕快流行"
    if "百葉窗" in desc:
        return "溫馨木吉他"
    if "福」字" in desc:
        return "新春喜氣"
    if "立體方塊" in desc:
        return "輕快流行"
    if "餅乾" in desc or "烘焙" in desc:
        return "溫馨木吉他"
    if "千紙鶴" in desc:
        return "感人鋼琴"
    if "沙漏" in desc:
        return "感人鋼琴"
    if "螢火蟲" in desc:
        return "溫馨木吉他"
    if "鞦韆" in desc or "跳房子" in desc or "發芽" in desc or "小火車" in desc:
        return "可愛童趣"
    if "溜冰" in desc:
        return "輕快流行"
    if "極光" in desc:
        return "電影史詩"
    if "郵筒" in desc or "便當" in desc or "壽司" in desc:
        return "溫馨木吉他"
    if "野餐" in desc:
        return "巴薩諾瓦"
    if "許願池" in desc:
        return "感人鋼琴"
    if "收銀台" in desc or "超市" in desc:
        return "輕快流行"
    if "雪地" in desc and "腳印" in desc:
        return "感人鋼琴"
    if "蒲公英" in desc:
        return "感人鋼琴"
    if "投籃" in desc:
        return "熱血搖滾"
    if "公寓" in desc or "萬家燈火" in desc:
        return "溫馨木吉他"
    if "吐司" in desc:
        return "輕快流行"
    if "魔術" in desc:
        return "可愛童趣"
    if "洗衣機" in desc:
        return "輕快流行"
    if "打字機" in desc:
        return "復古 Lo-fi"
    if "販賣機" in desc:
        return "輕快流行"
    if "映像管" in desc or "老電視" in desc:
        return "懷舊華爾茲"
    if "拉霸機" in desc:
        return "電子卡點"
    if "書桌" in desc and "檯燈" in desc:
        return "復古 Lo-fi"
    if "望遠鏡" in desc:
        return "輕快流行"
    if "後照鏡" in desc:
        return "溫馨木吉他"
    if "旋轉木馬" in desc or "彩虹" in desc:
        return "可愛童趣"
    if "電腦桌面" in desc:
        return "復古 Lo-fi"
    if "檔案櫃" in desc or "抽屜" in desc:
        return "溫馨木吉他"
    if any(k in desc for k in ("嘻哈", "街舞", "滑板", "饒舌", "球場", "大螢幕")):
        return "嘻哈節奏"
    if any(k in desc for k in ("畫展", "油畫", "畫架", "藝術", "鋼琴", "美術館")):
        return "古典弦樂"
    if any(k in desc for k in ("暗房", "下雨", "雨天")):
        return "復古 Lo-fi" if "暗房" in desc else "感人鋼琴"
    if any(k in desc for k in ("默片", "老電影", "老歌", "華爾茲", "舞會", "懷舊金曲")):
        return "懷舊華爾茲"
    if any(k in desc for k in ("生日", "畢業")):
        return "輕快流行"
    if any(k in desc for k in ("跨年", "倒數", "煙火")):
        return "新年倒數"
    if any(k in desc for k in ("古風", "國風", "武俠", "山水", "中秋", "繪馬", "神社")):
        return "東方古風"
    if any(k in desc for k in ("寶寶", "寶貝", "孩子", "萌寵", "寵物", "童年")):
        return "可愛童趣"
    if any(k in desc for k in ("熱血", "搖滾", "比賽", "球賽")):
        return "熱血搖滾"
    if any(k in desc for k in ("Glow", "換裝", "換一套", "Phonk")):
        return "電子卡點"
    if any(k in desc for k in ("KTV", "下午茶", "爵士")):
        return "爵士咖啡"
    if any(k in desc for k in ("海邊", "海灘", "夏天", "度假")):
        return "夏日海灘"
    if any(k in desc for k in ("日記", "拍立得", "咖啡")):
        return "復古 Lo-fi"
    if any(k in cat for k in ("慢動作", "回憶", "婚禮", "復古", "節日", "今昔")):
        return "感人鋼琴"
    if any(k in cat for k in ("電影", "史詩")):
        return "電影史詩"
    if any(k in cat for k in ("速度", "卡點", "爆款", "派對", "運動", "花俏", "科技")):
        return "電子卡點"
    if any(k in cat for k in ("Vlog", "生活", "停格")):
        return "溫馨木吉他"
    if "日記" in t.get("desc", ""):
        return "復古 Lo-fi"
    return "輕快流行"


class MoreActions:
    # ---------------------------------------------------------------- 顯示卡加速（語音辨識）
    def offer_cuda(self, then) -> bool:
        """有 NVIDIA 顯示卡但還沒下載加速檔：問一次。回傳 True 表示要先下載（下載完會自動繼續）。"""
        from . import gpu
        from PySide6.QtCore import QSettings
        if os.environ.get("AV_SMOKE") or getattr(self, "_cuda_skip", False):
            return False
        try:
            if gpu.cuda_ready() or gpu.cuda_failed() or gpu.nvidia_count() <= 0:
                return False
        except Exception:
            return False
        st = QSettings("ArchieKUO", "AVStudio")
        if st.value("cuda_never", False, type=bool):
            return False
        ad = next((a for a in gpu.adapters() if a["vendor"] == "NVIDIA"), None)
        box = QMessageBox(self)
        box.setWindowTitle("語音辨識用顯示卡加速")
        box.setText(f"偵測到 NVIDIA 顯示卡（{ad['name'] if ad else 'NVIDIA'}）。\n\n"
                    f"語音辨識可以改用顯示卡，大約快 3 倍，但要先下載 NVIDIA 的加速檔（約 {gpu.CUDA_SIZE_MB // 100 / 10:.1f} GB），"
                    "只要下載一次。\n會連到 PyPI（NVIDIA 官方套件），不會送出你的任何資料。\n\n下載完會自動繼續；如果顯示卡不能用，會自動改回 CPU。")
        b_yes = box.addButton("下載並使用顯示卡", QMessageBox.AcceptRole)
        b_cpu = box.addButton("這次先用 CPU", QMessageBox.RejectRole)
        b_never = box.addButton("不要再問", QMessageBox.DestructiveRole)
        box.setDefaultButton(b_yes)
        box.exec()
        if box.clickedButton() is b_never:
            st.setValue("cuda_never", True)
            return False
        if box.clickedButton() is not b_yes:
            self._cuda_skip = True
            return False
        from . import netgate
        netgate.grant("cuda")                                # 上面那一格已經說清楚要下載什麼、也同意了

        def done(_r):
            self.say("顯示卡加速檔下載完成", "ok")
            then()

        def fail(msg):
            self._cuda_skip = True
            self.say("下載沒有完成，這次先用 CPU", "warn")

        self.jobs.run("下載顯示卡加速檔", gpu.download_cuda, on_done=done, on_fail=fail)
        return True

    def gpu_info_text(self) -> str:
        from . import gpu
        from .ai_local import LAST_DEVICE
        from .export import hw_encoder, HW_DEFAULT
        enc = hw_encoder(HW_DEFAULT)
        from .accel import summary_lines
        lines = ["【硬體自動分工】"] + ["・" + x for x in summary_lines()] + ["", f"顯示卡：{gpu.summary()}",
                 f"AI 模型（去背、人聲分離、畫質增強）：{gpu.ort_providers()[1]}",
                 f"影片編碼：{('顯示卡（' + enc + '）') if enc else 'CPU'}",
                 f"預覽畫面：{'顯示卡幫忙放照片影片' if getattr(getattr(self, 'renderer', None), 'gl_on', False) else 'CPU'}"]
        if gpu.nvidia_count() > 0:
            if gpu.cuda_failed():
                lines.append("語音辨識：CPU（顯示卡試過不能用）")
            elif gpu.cuda_ready():
                lines.append("語音辨識：顯示卡")
            else:
                lines.append("語音辨識：CPU（第一次用時可以下載顯示卡加速檔）")
        else:
            lines.append("語音辨識：CPU")
        return "\n".join(lines)

    # ---------------------------------------------------------------- 共用
    def set_many(self, values: dict):
        cs = [c for c in self.selected_clips() if c.kind in ("video", "photo")]
        if not cs:
            self.say("先在時間軸上點選片段", "warn")
            return
        self.checkpoint()
        for c in cs:
            for k, v in values.items():
                setattr(c, k, v)
        self.after_edit(audio=False)
        self.say(f"{len(cs)} 個片段已套用（右邊可以調強度）", "ok")

    def set_curve(self, name):
        from . import speed
        cs = [c for c in self.selected_clips() if c.kind in ("video", "audio")]
        if not cs:
            return
        self.checkpoint()
        for c in cs:
            speed.apply_preset(c, name)
        self.after_edit()
        self.say(f"速度曲線：{name}（右邊「速度曲線」分頁可以拖曳調整）")

    def _top_free_video(self, start, dur):
        """疊加物放的軌道：最上面空著的影片軌（不用主軌）。"""
        vids = [t for t in self.p.tracks if t.kind == "video" and not t.locked]
        main = self.p.main_track().id
        for t in vids:
            if t.id != main and self.p.free_at(t.id, start, dur):
                return t
        return self.p.add_track("video")

    # ---------------------------------------------------------------- 貼圖
    def add_sticker(self, name, path=None):
        from .stickers import sticker_path
        path = path or sticker_path(name)
        self.checkpoint()
        t = self.playhead
        tr = self._top_free_video(t, 3.0)
        c = Clip("photo", tr.id, round(t, 3), 3.0, path, name=name, scale=0.28, fit="完整顯示",
                 anim_in="彈出", anim_out="淡出")
        self.p.clips.append(c)
        self.select([c.id])
        self.after_edit(audio=False)
        self.say(f"已加入貼圖「{name}」。在預覽畫面上可以拖曳位置、拉角落放大縮小。")

    def add_own_sticker(self):
        path, _ = QFileDialog.getOpenFileName(self, "選擇圖片", self._start_dir(), "圖片 (*.png *.webp *.gif *.jpg *.jpeg)")
        if path:
            self.add_sticker(os.path.splitext(os.path.basename(path))[0], path)

    # ---------------------------------------------------------------- v0.4：元素、字卡、音效、字幕、一鍵成片
    def add_element(self, name):
        from . import elements
        self.checkpoint()
        t = self.playhead
        bg = elements.is_background(name)
        dur = 5.0
        if bg:
            tr = self.p.main_track()
            if not self.p.free_at(tr.id, t, dur):
                tr = self._top_free_video(t, dur)
        else:
            tr = self._top_free_video(t, dur)
        c = Clip("element", tr.id, round(t, 3), dur, elem=name, name=name)
        self.p.clips.append(c)
        self.select([c.id])
        self.after_edit(audio=False)
        self.say(f"已加入元素「{name}」，拉長短決定出現多久；右邊可以換顏色。")

    def add_card(self, name):
        from . import cards
        from .templates import find_free_track_for
        self.checkpoint()
        t = self.playhead
        d = cards.default_dur(name)
        tr = find_free_track_for(self.p, "text", t, d)
        c = Clip("card", tr.id, round(t, 3), d, card=name, text=cards.sample_text(name), name=name)
        self.p.clips.append(c)
        self.select([c.id])
        self.after_edit(audio=False)
        self.say(f"已加入字卡「{name}」：右邊「文字內容」一行一個欄位，改成你要的字。")

    def add_sfx(self, name):
        from . import sfx
        from mvmaker.media import probe
        path = sfx.sfx_path(name)
        self.checkpoint()
        t = self.playhead
        d = round(probe(path)["duration"] or 1.0, 3)
        tr = None
        for x in self.p.tracks:
            if x.kind == "audio" and not x.locked and self.p.free_at(x.id, t, d) and x.name != "音樂":
                tr = x
                break
        if tr is None:
            tr = self.p.add_track("audio")
        c = Clip("audio", tr.id, round(t, 3), d, path, name="音效：" + name, src_len=d)
        self.p.clips.append(c)
        self.select([c.id])
        self.after_edit()
        self.say(f"已加入音效「{name}」")

    def preview_sfx(self, name):
        from . import sfx
        try:
            from PySide6.QtMultimedia import QSoundEffect
            from PySide6.QtCore import QUrl
            if not hasattr(self, "_sfx_player"):
                self._sfx_player = QSoundEffect(self)
            self._sfx_player.setSource(QUrl.fromLocalFile(sfx.sfx_path(name)))
            self._sfx_player.setVolume(0.8)
            self._sfx_player.play()
        except Exception:
            pass

    def open_subs(self):
        self.show_right("subs")

    def quick_film(self, name):
        from .templates import QUICK, build_quick
        from mvmaker.core import IMAGE_EXT, VIDEO_EXT
        sel = self.library.selected_media() if hasattr(self.library, "selected_media") else []
        media = [m for m in (sel or self.p.media) if os.path.splitext(m)[1].lower() in (IMAGE_EXT | VIDEO_EXT)]
        if not media:
            self.say("先在左邊「素材」匯入照片或影片（可以先選取要用的），再點一鍵成片", "warn")
            return
        music = next((m for m in self.p.media if os.path.splitext(m)[1].lower() in (".mp3", ".wav", ".m4a", ".flac",
                                                                                     ".aac", ".ogg")), None)
        title, ok = QInputDialog.getText(self, f"一鍵成片：{name}", f"用 {len(media)} 個素材做成「{name}」。\n"
                                         + (f"配樂：{os.path.basename(music)}\n" if music else "（素材裡沒有音樂，不加配樂）\n")
                                         + "\n影片標題：", text=self.p.name or "我們的故事")
        if not ok:
            return
        if self.p.clips and not self.confirm("一鍵成片會重新排好整條時間軸（現在的內容可以按復原找回）。要繼續嗎？"):
            return
        q = QUICK[name]
        items = list(media)

        def job(progress, cancelled, log):
            from mvmaker.media import probe as _probe
            durs = {}
            for i, m in enumerate(items):
                if os.path.splitext(m)[1].lower() in VIDEO_EXT:
                    try:
                        durs[m] = _probe(m)["duration"]
                    except Exception:
                        durs[m] = 0
                progress(0.3 * (i + 1) / len(items))
            beats = None
            if music and q.get("beat"):
                try:
                    from .ai_local import detect_beats
                    log("找音樂的節拍…")
                    r = detect_beats(music)
                    beats = r[1] if isinstance(r, tuple) else r
                except Exception:
                    beats = None
            return durs, beats

        def done(res):
            durs, beats = res
            self.checkpoint()
            n = build_quick(self.p, name, items, music, title.strip(), beats=beats, durations=durs)
            self.sel = []
            self.after_edit()
            self.timeline.zoom_fit()
            self.say(f"「{name}」做好了：{n} 個素材，長度 {fmt_tc(self.p.duration())}。每一段都可以再改。", "ok")

        self.jobs.run("一鍵成片", job, on_done=done)

    def pro_film(self, name):
        """專業範本：用素材做成整支影片（自動挑精彩片段、依拍攝時間排、對準人臉、跟著節拍）。"""
        from .tpl2 import PRO
        from .ai_local import has_model
        if PRO[name].get("p3d") and not has_model("midas") and not getattr(self, "_skip_3d_ask", False):
            # 這個範本會用 AI 3D 照片：先問要不要下載模型（不要也可以做，只是沒有立體效果）
            self._skip_3d_ask = True
            if self.confirm("這個範本會把照片做成「AI 3D 立體推鏡」，要先下載 AI 模型（約 66MB，只要一次）。\n"
                            "要下載嗎？（選否也可以做，只是照片不會有立體效果）"):
                self.ensure_model("midas", lambda: self.pro_film(name), "AI 3D 照片")
                return
        self._pro_film(name)

    # ---------------------------------------------------------------- 一鍵更新
    def auto_check_update(self):
        """開程式 8 秒後在背景看有沒有新版（一天最多一次）；有的話只在下面狀態列說一聲。"""
        import time as _t
        if self.cfg.net != "可以自動看有沒有新版":            # Archie 12/30：要上網一定先告訴剪片的人
            return
        last = float(self.qs.value("update_checked", 0) or 0)
        if _t.time() - last < 20 * 3600:
            return
        self.qs.setValue("update_checked", _t.time())
        import threading
        from . import updater
        from .model import VERSION

        def bg():
            info = updater.latest()
            if updater.is_newer(info, VERSION):
                self._new_version = info
                QTimer.singleShot(0, lambda: self.say(f"有新版 v{info['version']}：按左上「檔案 ▾ → ★ 更新到新版」，"
                                                      "只下載有改的部分，好了會自動重開。", "ok"))
        threading.Thread(target=bg, daemon=True).start()

    def check_update(self):
        from . import updater
        from .model import VERSION
        from . import netgate
        try:
            netgate.check("update")
        except netgate.Refused as ex:
            return self.say(str(ex), "warn")
        inst = updater.install_dir()

        def job(progress, cancelled, log):
            log("看網路上的最新版…")
            info = updater.latest()
            if not updater.is_newer(info, VERSION):
                return {"none": info}
            if not inst:
                return {"info": info, "src": True}
            try:            # 安裝資料夾能不能寫（放在 Program Files 之類的要系統管理員權限，蓋不過去）
                tp = os.path.join(inst, "_寫入測試.tmp")
                with open(tp, "w") as f:
                    f.write("1")
                os.remove(tp)
            except OSError:
                return {"info": info, "ro": True}
            rem = updater.Remote(info)
            log("讀新版的檔案清單…")
            ents = updater.central_dir(rem)
            log("比對電腦裡的檔案…")
            need = updater.plan(ents, inst, lambda f: progress(0.2 * f), cancelled)
            return {"info": info, "need": need, "rem": rem}

        def done(r):
            if "none" in r:
                if r["none"] is None:
                    self.say("連不上更新網站，請確認網路後再試", "warn")
                else:
                    self.say(f"已經是最新版 v{VERSION}", "ok")
                return
            info = r["info"]
            self._new_version = info
            if r.get("ro"):
                self.say(f"有新版 v{info['version']}，但影音工坊放在不能寫入的資料夾（例如 Program Files），沒辦法自動更新。"
                         "把整個影音工坊資料夾搬到 D:\\ 或「文件」裡再更新，或下載新版 zip。", "warn")
                return
            if r.get("src"):
                self.say(f"有新版 v{info['version']}（用原始碼執行時不能自動更新）", "warn")
                return
            need = r["need"]
            mb = sum(e["csize"] for e in need) / 1e6
            if not need:
                self.say("檔案都已經是最新的", "ok")
                return
            notes = "\n".join(info.get("notes") or [])
            if len(notes) > 600:
                notes = notes[:600] + "…"
            if not self.confirm(f"有新版 v{info['version']}（現在是 v{VERSION}）。\n\n"
                                + (f"新版有什麼：\n{notes}\n\n" if notes else "")
                                + f"要更新 {len(need)} 個檔案，下載大約 {max(1, round(mb))} MB。\n"
                                "下載好會自動關掉影音工坊、換上新版、再重新打開（專案會先存好）。\n\n要更新嗎？"):
                return
            self._download_update(r["rem"], need, info)

        self.jobs.run("檢查新版本", job, on_done=done)

    def _download_update(self, rem, need, info):
        import shutil
        from . import updater
        st = updater.staging_dir()

        def job(progress, cancelled, log):
            if os.path.isdir(st):
                shutil.rmtree(st, ignore_errors=True)
            os.makedirs(st, exist_ok=True)
            updater.download(rem, need, st, progress, cancelled, log)
            return st

        def done(st_):
            self.autosave()
            ps = updater.apply_script(st_, updater.install_dir(), os.getpid())
            self.say(f"新版 v{info['version']} 下載好了，馬上重新打開…", "ok")
            updater.run_script(ps)
            QTimer.singleShot(600, self.close)

        self.jobs.run(f"下載新版 v{info['version']}", job, on_done=done)

    # ---------------------------------------------------------------- 剪接點對齊拍子
    def snap_cuts_to_beats(self):
        """主軌上每一個剪接點，移到最近的音樂拍子（±0.45 秒內；強拍優先），後面的片段跟著移（波紋）。"""
        bm = self.timeline.beat_marks()
        if len(bm) < 4:
            self.say("時間軸上要有一段 8 秒以上的音樂，而且節拍分析好了（上面尺規出現金色小點）才能對齊", "warn")
            return
        mt = self.p.main_track()
        cs = sorted([c for c in self.p.clips if c.track == mt.id], key=lambda c: c.start)
        if len(cs) < 2:
            self.say("主軌（影片 1）上至少要有兩段才有剪接點", "warn")
            return
        self.checkpoint()
        beats = [t for t, _ in bm]
        strong = [t for t, s in bm if s]
        moved = 0
        shift = 0.0
        for i, c in enumerate(cs):
            c.start = round(c.start + shift, 4)
            if i == len(cs) - 1:
                break
            cut = c.end
            nxt = cs[i + 1]
            if abs(nxt.start + shift - cut) > 0.05:      # 中間有空白就不動
                continue
            cand = [b for b in strong if abs(b - cut) <= 0.45] or [b for b in beats if abs(b - cut) <= 0.45]
            if not cand:
                continue
            b = min(cand, key=lambda x: abs(x - cut))
            d = b - cut
            new_dur = c.dur + d
            if new_dur < 0.3:
                continue
            if c.kind == "video" and c.src_len:
                avail = c.src_len - c.src_in
                if new_dur * c.speed > avail + 1e-3:
                    continue                          # 影片後面沒有畫面了，不拉長
            c.dur = round(new_dur, 4)
            shift += d
            if abs(d) > 0.01:
                moved += 1
        self.after_edit()
        self.say(f"對齊好了：{moved} 個剪接點移到拍子上（後面的片段跟著移；不滿意按復原）", "ok")

    # ---------------------------------------------------------------- 配樂產生器
    def _music_path(self, style, secs, seed):
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "影音工坊", "配樂", f"配樂_{style.replace(' ', '')}_{int(secs)}秒_{seed}.wav")

    def make_music(self, style=None, then=None, secs=None):
        """產生一首背景音樂，加到素材；時間軸上還沒有音樂就直接放上去。"""
        from PySide6.QtWidgets import QInputDialog
        from . import musicgen
        if style is None:
            items = [f"{n}　（{musicgen.STYLES[n][5]}）" for n in musicgen.NAMES]
            pick, ok = QInputDialog.getItem(self, "產生配樂", "選一種風格：", items, 0, False)
            if not ok:
                return
            style = musicgen.NAMES[items.index(pick)]
        if secs is None:
            secs = max(30.0, self.p.duration() + 1.0 if self.p.clips else 60.0)
        import random as _r
        seed = _r.randint(1, 9999)
        path = self._music_path(style, secs, seed)

        def job(progress, cancelled, log):
            log(f"產生「{style}」配樂（{int(secs)} 秒）…")
            return musicgen.write(style, secs, path, seed)

        def done(p_):
            if p_ not in self.p.media:
                self.p.media.append(p_)
            self.library.refresh_media()
            if then:
                then(p_)
                return
            if not any(c.kind == "audio" and c.dur >= 8 for c in self.p.clips):
                self.checkpoint()
                at = next((t for t in self.p.tracks if t.kind == "audio" and not any(k in t.name for k in ("旁白", "音效"))),
                          None) or self.p.add_track("audio")
                from mvmaker.media import probe
                d = probe(p_)["duration"] or secs
                from .model import Clip
                self.p.clips.append(Clip("audio", at.id, 0.0, round(min(d, max(self.p.duration(), 1.0)) if self.p.clips
                                                                    else d, 3), p_, name=os.path.basename(p_),
                                         src_len=d, fade_out=2.0))
                self.after_edit()
                self.say(f"配樂「{style}」做好了，已經放到時間軸（不喜歡按復原，再產生一首會不一樣）", "ok")
            else:
                self.say(f"配樂「{style}」做好了，在左邊「音樂」清單裡（時間軸上已經有音樂，沒有放上去）", "ok")

        self.jobs.run("產生配樂", job, on_done=done)

    def pick_best_media(self):
        """照片挑選助手：一大堆照片影片裡，挑出最好的幾張（選取起來，範本、剪同款就會用選取的）。"""
        from PySide6.QtWidgets import QInputDialog
        from mvmaker.core import IMAGE_EXT, VIDEO_EXT
        media = [m for m in self.p.media if os.path.splitext(m)[1].lower() in (IMAGE_EXT | VIDEO_EXT)]
        if len(media) < 4:
            self.say("素材太少（4 個以上才需要挑）。先在「素材」匯入照片影片或整個資料夾。", "warn")
            return
        n, ok = QInputDialog.getInt(self, "挑最好的照片", f"素材共 {len(media)} 個，要挑幾個？", min(30, len(media)),
                                    2, len(media), 1)
        if not ok:
            return

        def job(progress, cancelled, log):
            from .tpl2 import smart_analyze
            log("一張一張看：清不清楚、亮度、有沒有人臉和笑臉、有沒有連拍重複…")
            return smart_analyze(media, progress, cancelled, log)

        def done(info):
            from .tpl2 import pick_best
            best = pick_best(media, info, n)
            lst = self.library.media_list
            lst.clearSelection()
            for i in range(lst.count()):
                it = lst.item(i)
                if it.data(Qt.UserRole) in best:
                    it.setSelected(True)
            self.library.show_page("素材")
            self.say(f"挑好了 {len(best)} 個（已經選取起來）：現在點範本、爆款或剪同款「自動放素材」，就只用這些。", "ok")

        self.jobs.run("挑最好的照片", job, on_done=done)

    # ---------------------------------------------------------------- v4.13：影片精靈
    def wizard_open(self):
        """一鍵AI 頁「影片精靈」：右邊出現精靈（Excel 式設定 + 每段勾選 + ★ 做成影片）。"""
        self.show_right("wizard")

    def lyric_mv_open(self):
        """影片精靈，種類先選好「歌詞 MV」。"""
        from .wizard import ROWS
        self.show_right("wizard")
        f = self.wizard_panel.form
        f.set_value([r[0] for r in ROWS].index("kind"), "value", "歌詞 MV")
        f.refresh()

    def wizard_scan(self, folder):
        from . import wizard as WZ
        pnl = self.wizard_panel

        def job(progress, cancelled, log):
            log(f"看資料夾：{os.path.basename(folder)}…")
            media, music = WZ.scan_folder(folder)
            log(f"讀 {len(media)} 個照片影片的拍攝時間和地點…")
            return WZ.quick_info(media, folder, progress, cancelled), music

        def done(res):
            items, music = res
            pnl.set_scan(items, music)
            if not items:
                self.say("這個資料夾（含子資料夾）裡沒有照片或影片", "warn")
            else:
                self.say(f"看完了：{len(items)} 個照片影片，分成 {len(pnl.segs.segs)} 段。不要的那段取消勾選，"
                         "再按「★ 做成影片」。", "ok")

        self.jobs.run("影片精靈：看素材", job, on_done=done)

    def wizard_topics(self):
        """影片精靈「依照片內容（AI）」：看每張照片是人物、風景、美食…，再分段。"""
        from . import smartfilter
        pnl = self.wizard_panel
        todo = [x for x in pnl.items if "topic" not in x]
        if not todo:
            return
        if not smartfilter.ready():
            self.say("找不到 AI 看照片的資料，改用其他分段方式", "warn")
            return
        paths = [x["path"] for x in todo]

        def job(progress, cancelled, log):
            log(f"AI 看 {len(paths)} 個照片影片是什麼內容…")
            out = {}
            for i, pth in enumerate(paths):
                if cancelled():
                    break
                try:
                    out[pth] = smartfilter.topic(pth)
                except Exception:
                    out[pth] = "其他"
                progress((i + 1) / len(paths))
            return out

        def done(res):
            for x in pnl.items:
                if x["path"] in (res or {}):
                    x["topic"] = res[x["path"]]
            if res and len(res) == len(paths):
                pnl.resegment()
                self.say("照內容分好了：" + "、".join(f"{s['label']} {s['n']}" for s in pnl.segs.segs), "ok")

        self.ensure_model("clip", lambda: self.jobs.run("AI 看照片內容", job, on_done=done), "依照片內容分段")

    def wizard_make(self):
        from . import wizard as WZ
        from . import autodirector as AD
        pnl = self.wizard_panel
        f = pnl.form.form
        if not f.get("folder") or not pnl.items:
            self.say("先在「資料夾」選一個資料夾", "warn")
            return
        segs = pnl.used_segments()
        if not segs:
            self.say("每一段都沒有勾選：至少勾一段", "warn")
            return
        title = f.get("title") or os.path.basename(f["folder"].rstrip("/\\"))
        if f["kind"] == "歌詞 MV":
            used = [m for sg in segs for m in sg["items"]]
            self.add_to_library(used + pnl.music)
            self.lyric_mv(used, WZ.pick_music(f["music"], pnl.music), f.get("title") or "",
                          WZ.RATIOS.get(f["ratio"], "16:9"), f["folder"], f["fix"] == "要", f["style"])
            return
        seg_of = {}
        for k, sg in enumerate(segs):
            for m in sg["items"]:
                seg_of[m] = (k, sg["label"], sg["where"] if f["split"] == "依拍攝時間" else "")
        used = [m for sg in segs for m in sg["items"]]
        # 素材庫：用到的照片影片和資料夾裡的音樂
        self.add_to_library(used + pnl.music)
        music = WZ.pick_music(f["music"], pnl.music)
        length = "跟歌一樣長" if f["length"] == "跟音樂一樣長" else f["length"]
        wiz = {"segs": [list(sg["items"]) for sg in segs], "music": music, "split": f["split"],
               "chapters": f["seg_title"] == "要", "seg_of": seg_of, "fix": f["fix"] == "要",
               "ratio": WZ.RATIOS.get(f["ratio"], "16:9"),
               "tpl": WZ.pick_template_for(f["kind"], f["style"], seed=len(used))}
        auto = {"style": f["style"], "length": length, "title": title}
        want = AD.target_length(length, 0.0)
        if music is None and f["music"] != "不要音樂":
            # 沒有找到歌（或選了產生配樂）：照影片種類產生一首，長度配合要的長度
            st = WZ.KIND_DEFAULTS.get(f["kind"], WZ.KIND_DEFAULTS["其他"])[2]
            secs = want if want > 0 else min(300.0, max(45.0, len(used) * 2.4))

            def then(path):
                wiz["music"] = path
                self._pro_film(None, auto=auto, wiz=wiz)
            self.make_music(st, then=then, secs=secs + 2.0)
            return
        self._pro_film(None, auto=auto, wiz=wiz)

    def lyric_mv(self, media, song, title="", ratio="16:9", folder=None, fix=False, style=""):
        """歌詞 MV 一鍵完成：歌 + 歌詞（歌旁邊同名 .txt，或資料夾裡唯一的 .txt）+ 照片。"""
        from mvmaker.core import IMAGE_EXT
        from . import lyricmv
        photos = [m for m in media if (os.path.splitext(m)[1].lower() in IMAGE_EXT or lyricmv._is_video(m))
                  and not os.path.splitext(m)[0].endswith("_封面")]          # 上次匯出做的封面不要當素材
        if not song:
            self.say("歌詞 MV 要有一首歌：把歌（mp3）放進資料夾，或在「音樂」選下載資料夾最新的歌", "warn")
            return
        if not photos:
            self.say("歌詞 MV 要有照片或影片：資料夾裡沒有找到", "warn")
            return
        lf, lines = lyricmv.find_lyrics(song, folder)
        if not lines:
            name = os.path.splitext(os.path.basename(song))[0]
            self.say(f"找不到歌詞：請把歌詞存成「{name}.txt」放在歌旁邊（一行一句），再按一次", "warn")
            return
        if self.offer_cuda(lambda: self.lyric_mv(media, song, title, ratio, folder, fix, style)):
            return
        if self.p.clips and not self.confirm("做歌詞 MV：時間軸會換成新的（可以按復原）。要繼續嗎？"):
            return
        from .app_edit import EditActions

        def job(progress, cancelled, log):
            from .ai_local import auto_lyrics
            from .tpl2 import smart_analyze
            from mvmaker.media import probe as _pb
            total = _pb(song)["duration"] or 0
            log(f"AI 正在把 {len(lines)} 句歌詞逐字對準歌聲（第一次要下載模型，可以先去喝杯茶）…")
            r = auto_lyrics(song, lines, "auto", True, lambda f: progress(f * 0.8), cancelled, log, chars=True)
            sync = r[2] if isinstance(r, tuple) and len(r) == 3 else [None] * len(lines)
            if not any(sync):
                # 逐字沒對上：用每句開始時間做成平均分的逐字時間
                st, en = (r[0], r[1]) if isinstance(r, tuple) else (r, None)
                sync = []
                for i, t in enumerate(st):
                    if t is None:
                        sync.append(None)
                        continue
                    e = (en[i] if en and en[i] else t + 4) - 0.5
                    n = max(1, len(lines[i]))
                    sync.append({"t0": t, "t1": e, "chars": [[t + (e - t) * k / n, t + (e - t) * (k + 1) / n]
                                                              for k in range(n)]})
            log("挑照片、看人臉…")
            info = smart_analyze(photos, lambda f: progress(0.8 + f * 0.15), cancelled, log)
            p = lyricmv.build(photos, song, lines, sync, total, ratio, title, info=info,
                              face_box=EditActions._face_box, face_crop=EditActions._face_crop_for, log=log, style=style)
            try:
                from . import autodirector as AD
                AD.unify_color(p, info, 0.6)
            except Exception:
                pass
            progress(1.0)
            return p, sum(1 for x in sync if x)

        def done(res):
            p, n = res
            self.pause()
            self.checkpoint()
            p.media = list(dict.fromkeys(self.p.media + p.media))
            self.p = p
            self.new_token()
            self.sel, self.in_out, self.playhead = [], None, 0.0
            self.audio_sig = ""
            self.refresh_all()
            self.timeline.zoom_fit()
            if fix:
                try:
                    self.ai_autofix_toggle()
                except Exception:
                    pass
            self.say(f"歌詞 MV 做好了（{p.note}）：{n}/{len(lines)} 句字幕逐字對好。想換別的感覺：在影片精靈改「風格」再做一次。", "ok")

        self.jobs.run("歌詞 MV", job, on_done=done)
        self.say("歌詞 MV：AI 先聽歌對歌詞，再排照片（要幾分鐘）")

    def hot_film(self, name, media=None):
        try:
            from .fxgrid import add_recent
            add_recent("hot", name)
        except Exception:
            pass
        """爆款範本：media = 剪同款格子裡排好的素材（照格子順序，不重新排）；None = 用全部素材。"""
        self._hot_media = list(media) if media else None
        self.pro_film(name)

    def auto_film(self, style="自動（依音樂挑）", length="跟歌一樣長", title=""):
        """自動成片 3.0：電腦看音樂和素材，自己挑範本、排好、統一色調、副歌放精華（不用 AI 金鑰）。"""
        self._pro_film(None, auto={"style": style, "length": length, "title": title or self.p.name or "我們的故事"})

    def _pro_film(self, name, auto=None, wiz=None):
        """wiz（影片精靈）：{"segs": [[素材…], …] 每段照順序, "music": 路徑或 None, "split": 分段方式,
        "chapters": True/False, "seg_of": {素材: (第幾段, 段名, 小字)}, "fix": AI 修圖, "ratio": 比例}。"""
        from .tpl2 import PRO, build_pro, smart_analyze, smart_order
        from mvmaker.core import IMAGE_EXT, VIDEO_EXT
        sel = self.library.selected_media() if hasattr(self.library, "selected_media") else []
        fixed = getattr(self, "_hot_media", None)        # 剪同款：照格子順序
        self._hot_media = None
        if fixed:
            sel = fixed
        if wiz:
            sel, fixed = [m for seg in wiz["segs"] for m in seg], None
        media = [m for m in (sel or self.p.media) if os.path.splitext(m)[1].lower() in (IMAGE_EXT | VIDEO_EXT)]
        if not media:
            self.say("先在左邊「素材」匯入照片或影片（可以先選取要用的），再點專業範本", "warn")
            return
        music = next((m for m in self.p.media if os.path.splitext(m)[1].lower() in (".mp3", ".wav", ".m4a", ".flac",
                                                                                     ".aac", ".ogg")), None)
        if wiz:
            music = wiz.get("music")
        if not music and not getattr(self, "_music_asked", False) and not auto:
            self._music_asked = True
            from .tpl2 import PRO
            st = _style_for(PRO[name]) if name in PRO else "輕快流行"
            if self.confirm(f"素材裡沒有音樂。要先自動產生一首「{st}」配樂嗎？\n（電腦自己做的，沒有版權問題；選否就用範本預設的節奏，沒有聲音）"):
                self._hot_media = fixed
                self.make_music(st, then=lambda _p: self._pro_film(name, auto),
                                secs=min(240.0, max(45.0, len(media) * 2.2)))
                return
        if auto:
            title, ok = auto["title"], True
        else:
            title, ok = QInputDialog.getText(self, f"專業範本：{name}",
                                             f"用 {len(media)} 個素材做成「{name}」（{PRO[name]['desc']}）。\n"
                                             + (f"配樂：{os.path.basename(music)}（會跟著節拍剪）\n" if music
                                                else "（素材裡沒有音樂：用範本預設的節奏）\n")
                                             + "會自動挑影片最精彩的段落、依拍攝時間排好、對準人臉。\n\n影片標題：",
                                             text=self.p.name or "我們的故事")
        if not ok:
            return
        if self.p.clips and not self.confirm("會重新排好整條時間軸（現在的內容可以按復原找回）。要繼續嗎？"):
            return
        items = list(media)
        lib_media = self.p.media + ([music] if wiz and music and music not in self.p.media else [])
        # 字幕：素材裡有歌詞 / 字幕檔就直接用；沒有的話可以讓 AI 聽歌詞
        lyric_file = next((m for m in lib_media if os.path.splitext(m)[1].lower() in (".lrc", ".srt", ".vtt", ".ass")
                           and (not wiz or (music and os.path.dirname(m) == os.path.dirname(music)))), None)
        if not lyric_file:
            lyric_file = next((m for m in lib_media if m.lower().endswith(".txt")
                               and music and os.path.splitext(os.path.basename(m))[0] in os.path.basename(music)), None)
        if not lyric_file and music:
            # 歌旁邊的同名歌詞檔（音樂頁加入 Suno 新歌時會存一份 .txt）
            for ext in (".lrc", ".srt", ".vtt", ".ass", ".txt"):
                if os.path.exists(os.path.splitext(music)[0] + ext):
                    lyric_file = os.path.splitext(music)[0] + ext
                    break
        want_ai_subs = False
        if music and not lyric_file and not os.path.basename(music).startswith("配樂_") and not wiz:   # 產生的配樂沒有人聲
            want_ai_subs = self.confirm("要讓 AI 聽配樂裡的歌詞，自動加上會跟著歌聲變色的字幕嗎？\n"
                                        "（第一次要下載語音模型；整首歌大約 1~3 分鐘）")

        def job(progress, cancelled, log):
            from mvmaker.media import probe as _probe
            durs = {}
            for m in items:
                if os.path.splitext(m)[1].lower() in VIDEO_EXT:
                    try:
                        durs[m] = _probe(m)["duration"]
                    except Exception:
                        durs[m] = 0
            log("看每個素材，找最精彩的片段…")
            smart = smart_analyze(items, lambda f: progress(0.75 * f), cancelled, log)
            beats = None
            mus = None
            if music:
                try:
                    from .music import analyze as _analyze_music
                    log("分析音樂：節拍、強拍、副歌…")
                    mus = _analyze_music(music)
                    beats = mus.beats
                except Exception:
                    try:
                        from .ai_local import detect_beats
                        r = detect_beats(music)
                        beats = r[1] if isinstance(r, tuple) else r
                    except Exception:
                        beats = None
            rows = None
            if lyric_file and music and _plain_lyrics(lyric_file):
                # 只有歌詞、沒有時間（例如 Claude 寫的歌）：用 AI 聽歌，把每一句對到唱的時間
                try:
                    from .ai_local import auto_lyrics
                    from mvmaker.media import probe as _pb
                    lines = _plain_lyrics(lyric_file)
                    log("AI 正在把歌詞對準歌聲（可以先去喝杯茶）…")
                    starts = auto_lyrics(music, lines, "auto", True, None, cancelled, log, chars=True)
                    total = _pb(music)["duration"] or 0
                    rows = _rows_from_starts(lines, starts, total)
                except Exception as ex:
                    log(f"歌詞對時間失敗，改成平均排：{ex}")
                    rows = None
            if lyric_file and rows is None:
                try:
                    from .subs import parse
                    rows = [{"start": a, "end": b, "text": t} for a, b, t in parse(lyric_file)]
                except Exception:
                    rows = None
            elif want_ai_subs:
                try:
                    from .ai_local import transcribe
                    log("AI 正在聽歌詞（可以先去喝杯茶）…")
                    rows = transcribe(music, "zh", "small", words=True, cancelled=cancelled, log=log)
                except Exception as ex:
                    log(f"聽歌詞失敗：{ex}")
                    rows = None
            progress(1.0)
            return durs, beats, smart, rows, mus

        def done(res):
            nonlocal name
            durs, beats, smart, rows, mus = res
            if wiz:            # 影片精靈：一段一段照順序，每段裡面拿掉重複和太糊的
                order = [m for seg in wiz["segs"] for m in smart_order(seg, smart, by_time=False)]
            else:
                order = list(items) if fixed else smart_order(items, smart)
            self.checkpoint()
            if wiz and wiz.get("ratio") and wiz["ratio"] != self.p.ratio:
                self.p.ratio = wiz["ratio"]
            if auto:
                from .autodirector import pick_template
                name = (wiz or {}).get("tpl") or pick_template(mus, bool(rows), auto["style"], smart or {}, seed=len(items))
            from .tpl2 import smile_ends, wants_smile_ends
            if not fixed and name in PRO and wants_smile_ends(PRO[name]):
                order = smile_ends(order, smart or {})
            n = build_pro(self.p, name, order, music, title.strip(), beats=beats, durations=durs, smart=smart,
                          subs=rows, mus=mus)
            # ---- 導演的收尾（每個範本都做）：副歌放精華、統一色調、跨天加章節
            from . import autodirector as AD
            n_sw = AD.chorus_best(self.p, smart or {}, mus)
            n_col = AD.unify_color(self.p, smart or {})
            if not wiz or (wiz["chapters"] and wiz["split"] == "依日期和地點"):
                n_day = AD.day_chapters(self.p, smart or {})
            elif wiz["chapters"] and wiz["split"] in ("依子資料夾", "依拍攝時間", "依照片內容（AI）"):
                from .wizard import seg_chapters
                n_day = seg_chapters(self.p, wiz["seg_of"])
            else:
                n_day = 0
            if auto and auto["length"] != "跟歌一樣長":
                AD.trim_to(self.p, AD.target_length(auto["length"], self.p.duration()))
            if wiz:
                self.refresh_all()
            extra = "、".join(x for x in [f"副歌換上 {n_sw} 張精華" if n_sw else "",
                                          f"統一 {n_col} 段色調" if n_col else "",
                                          (f"加了 {n_day} 個章節標題" if wiz else f"加了 {n_day} 個「第幾天」章節")
                                          if n_day else ""] if x)
            self.sel = []
            self.close_demo()                                   # 做好了：中間換回自己的影片（以前還停在示範畫面）
            self.after_edit()
            self.set_playhead(0.0)
            self.timeline.zoom_fit()
            if wiz and wiz.get("fix"):
                n0 = len(self.hist.undo_stack)
                try:
                    self.ai_autofix_toggle()
                except Exception:
                    pass
                del self.hist.undo_stack[n0:]                   # AI 修圖跟做影片合成一次復原
            skipped = len(items) - len(order)
            self.say((f"自動挑了「{name}」範本：" if auto else f"「{name}」做好了：") + f"用了 {n} 個素材"
                     + (f"（跳過 {skipped} 張重複或太糊的）" if skipped > 0 else "")
                     + (f"，加了 {len(rows)} 句字幕" if rows else "")
                     + (f"，{extra}" if extra else "")
                     + f"，長度 {fmt_tc(self.p.duration())}。按空白鍵播放；每一段都可以再改。", "ok")

        self.jobs.run("專業範本", job, on_done=done)

    # ---------------------------------------------------------------- 範本
    def apply_template(self, name):
        from .templates import apply_template
        from mvmaker.core import IMAGE_EXT, VIDEO_EXT
        if not any(c.kind in ("video", "photo") for c in self.p.clips):
            sel = self.library.selected_media() if hasattr(self.library, "selected_media") else []
            media = [m for m in (sel or self.p.media) if os.path.splitext(m)[1].lower() in (IMAGE_EXT | VIDEO_EXT)]
            if not media:
                self.say("風格範本要先有照片或影片：請先在左邊「素材」匯入照片、影片", "warn")
                QMessageBox.information(self, f"範本：{name}",
                                        "時間軸上還沒有照片或影片。\n\n請先在左邊「素材」匯入照片、影片，"
                                        "再點一次這個範本。\n\n（或用上面的「一鍵成片」，會自動排好整支影片）")
                return
            if not self.confirm(f"時間軸上還沒有照片或影片。\n\n要把素材裡的 {len(media)} 個照片影片"
                                f"依序排到時間軸，再套用「{name}」嗎？"):
                return
            self.append_media(media)
        # 上一個範本的片頭文字，換範本時沿用
        prev = ""
        for c in self.p.clips:
            if c.auto == "範本" and c.kind == "card" and c.start < 0.01:
                prev = (c.text or "").split("\n")[0]
                break
        title, ok = QInputDialog.getText(self, f"範本：{name}", "片頭標題（可以空白）：", text=prev or self.p.name or "")
        if not ok:
            return
        self.checkpoint()
        n = apply_template(self.p, name, title.strip())
        self.after_edit()
        self.set_playhead(0.0)
        self.render_sync()
        self.say(f"已套用「{name}」範本到 {n} 個片段，並加上片頭片尾。按空白鍵播放看看；不喜歡可以按復原或直接點別的範本。", "ok")

    # ---------------------------------------------------------------- 示範與套用（左邊會動的格子）
    def show_demo(self, kind, name):
        if self.p.mode != "video":
            return
        if self.playing:
            self.pause()
        self.center_stack.setCurrentIndex(2)
        self.demo_view.show_demo(kind, name)
        hp = self.demo_view.hot_panel
        if kind == "hot" and self.hot_mine == self.proj_token and any(hp.slots):
            hp.preview_mine()                            # 從首頁選好照片進來的：換哪一款都直接看自己的照片

    def close_demo(self):
        if self.center_stack.currentIndex() == 2:
            self.demo_view.timer.stop()
            from .fxgrid import worker
            worker().cancel_demo()
            self.center_stack.setCurrentIndex(1 if self.p.mode == "audio" else 0)
            if getattr(self, "_vs_saved", None) and self.right_mode not in ("subs", "wizard"):
                self.vsplit.setSizes(self._vs_saved)      # 從首頁進來時放大的預覽，還原
                self._vs_saved = None
            self.render_now()

    FX_KEYS = {"sig": "sig", "photo3d": "photo3d", "person": "person_fx", "trans": "trans", "filter": "filter", "effect": "effect", "motion": "motion",
               "anim_in": "anim_in", "anim_out": "anim_out", "text_in": "text_in", "text_out": "text_out",
               "text_loop": "text_loop"}

    # ------------------------------------------------------------ 素材包
    def pack_choose_dir(self):
        from PySide6.QtWidgets import QFileDialog
        from . import packs
        d = QFileDialog.getExistingDirectory(self, "選素材包資料夾（放漏光、灰塵、散景等影片）", packs.pack_dir())
        if d:
            packs.set_dir(d)
            self.qs.setValue("pack_dir", d)
            self.library.refresh_packs()

    def pack_open_dir(self):
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        from . import packs
        QDesktopServices.openUrl(QUrl.fromLocalFile(packs.pack_dir()))

    def add_pack(self, name, t=None, track=None):
        from . import packs
        path = packs.by_label(name)
        if not path:
            self.say(f"找不到素材包影片「{name}」，按 ⟳ 重新讀取。", "warn")
            return
        t = self.playhead if t is None else t
        d = packs.duration(path) or 5.0
        dur = min(d, 10.0)
        self.checkpoint()
        tr = self.p.track(track) if track else None
        if not (tr and tr.kind == "video" and self.p.free_at(tr.id, t, dur)):
            tr = self._top_free_video(t, dur)
        cs = packs.overlay_clips(tr.id, path, t, dur)
        self.p.clips.extend(cs)
        self.select([c.id for c in cs])
        self.after_edit(audio=False)
        self.say(f"已疊上「{name}」（濾色混合：黑色變透明）。右邊可以調透明度、換混合方式。")

    def ensure_model(self, name, then, label):
        """AI 模型還沒下載：先下載（有進度），好了再做 then()。"""
        from .ai_local import has_model, model_path
        if has_model(name):
            then()
            return
        from . import netgate
        try:
            netgate.check("model", label)                    # 要上網：說清楚連到哪、會不會送出東西，同意才下載
        except netgate.Refused as ex:
            self.say(f"{label}：{ex}", "warn")
            return

        def job(progress, cancelled, log):
            log(f"下載 AI 模型：{label}…")
            model_path(name, progress)
            return True

        def done(_):
            try:
                import threading
                from .accel import plan
                threading.Thread(target=lambda: plan(force=True), daemon=True).start()   # 有模型了：重量 AI 用顯示卡還是 CPU
            except Exception:
                pass
            then()

        self.jobs.run(f"下載 {label} 模型", job, on_done=done)

    def fx_apply_label(self, kind):
        if kind == "photo3d":
            return "✓ 套用到選取的照片", "只對照片有效。沒選照片時，套用到播放位置那一張。"
        if kind == "person":
            return "✓ 套用到選取的片段", "照片和影片都可以，畫面裡要有人。"
        if kind == "sig":
            return "✓ 套用到選取的片段", "照片和影片都可以；右邊屬性可以改上面的字。"
        if kind == "media":
            return "＋ 加到播放位置", "雙擊素材也可以加入，或直接拖到時間軸上想放的位置。"
        if kind in ("trans", "filter", "effect", "motion", "anim_in", "anim_out"):
            return "✓ 套用到選取的片段", "沒選片段時，套用到播放位置那一段。也可以把左邊的格子直接拖到片段上。"
        if kind in ("text_in", "text_out", "text_loop"):
            return "✓ 套用到選取的文字", "沒選文字時，會在播放位置加一段新文字。"
        if kind == "style":
            return "＋ 加文字 / 換樣式", "有選文字就換成這個樣式，沒有就在播放位置加一段新文字。"
        if kind in ("sticker", "card", "element", "pack"):
            return "＋ 加到播放位置", "也可以把左邊的格子拖到時間軸上想放的位置。"
        if kind == "template":
            return "✓ 套用這個範本", "會套用到時間軸上全部的照片影片，並加上片頭片尾（可以按復原）。"
        if kind == "hot":
            return "✦ 用我的素材做這一款", "用「素材」裡的照片影片和音樂做成這一款；左邊下面「剪同款」可以自己排每一格放哪張。"
        if kind in ("quick", "pro"):
            return "✦ 用我的素材做這支影片", "用「素材」裡的照片影片和音樂自動排好整支影片：挑精彩片段、跟著節拍、對準人臉。"
        return "✓ 套用", ""

    def _targets_for(self, kind, clip=None):
        """套用的對象：指定的片段 > 選取的片段 > 播放位置上的片段。"""
        text = kind in ("text_in", "text_out", "text_loop", "style")
        if kind == "photo3d":
            ok = lambda c: c.kind == "photo"
        elif kind in ("person", "sig"):
            ok = lambda c: c.kind in ("video", "photo")
        elif text:
            ok = lambda c: c.kind == "text"
        elif kind in ("trans", "anim_in", "anim_out"):
            ok = lambda c: c.is_visual() and c.kind not in ("text", "card", "adjust")
        else:
            ok = lambda c: c.kind in ("video", "photo", "color")
        if clip is not None:
            return [clip] if ok(clip) else []
        cs = [c for c in self.selected_clips() if ok(c)]
        if cs:
            return cs
        t = self.playhead
        under = [c for c in self.p.clips if ok(c) and c.start - 1e-6 <= t < c.end]
        if under:
            # 最上面那一層
            order = {tr.id: i for i, tr in enumerate(self.p.tracks)}
            return [min(under, key=lambda c: order.get(c.track, 99))]
        return []

    def fx_apply(self, kind, name, t=None, track=None, clip=None):
        """左邊格子雙擊 / 示範畫面的「套用」/ 拖到時間軸。"""
        try:
            from .fxgrid import add_recent
            add_recent("hot" if kind == "hotmy" else kind, name.split("|")[0])
        except Exception:
            pass
        if t is not None:
            self.set_playhead(t)
        if kind == "trans" and clip is None and not self.sel and getattr(self, "sel_trans", "") and self.trans_clip():
            self.apply_trans_at(name, self.trans_clip())        # v4.17：選著轉場小方塊時雙擊 = 換種類
            return
        if kind == "sig":
            from .signature import NEEDS_PERSON
            if name in NEEDS_PERSON and not getattr(self, "_model_ok", {}).get("person"):
                def go_sig():
                    self._model_ok = dict(getattr(self, "_model_ok", {}), person=True)
                    self.fx_apply(kind, name, None, track, clip)
                self.ensure_model("u2netp", go_sig, "AI 人物去背")
                return
        if kind in ("photo3d", "person") and not getattr(self, "_model_ok", {}).get(kind):
            need = "midas" if kind == "photo3d" else "u2netp"
            lab = "AI 3D 照片" if kind == "photo3d" else "AI 人物特效"

            def go():
                self._model_ok = dict(getattr(self, "_model_ok", {}), **{kind: True})
                self.fx_apply(kind, name, None, track, clip)
            self.ensure_model(need, go, lab)
            return
        if kind in self.FX_KEYS:
            cs = self._targets_for(kind, clip)
            if not cs:
                if kind.startswith("text"):
                    self.add_text("金色質感", "在這裡輸入文字")
                    cs = self.selected_clips()
                else:
                    self.say("先在時間軸上點選片段（或把格子拖到片段上）", "warn")
                    return
            self.checkpoint()
            for c in cs:
                if kind == "trans" and name != "無":
                    self.new_trans(c, name)
                    continue
                setattr(c, self.FX_KEYS[kind], name)
            self.after_edit(audio=False)
            self.select([c.id for c in cs])
            self.say(f"{len(cs)} 個片段套用「{name}」", "ok")
        elif kind == "style":
            cs = self._targets_for(kind, clip)
            if cs and (clip is not None or self.selected_clips()):
                from .text import TEXT_STYLES
                self.checkpoint()
                for c in cs:
                    for k, v in TEXT_STYLES.get(name, {}).items():
                        if hasattr(c, k):
                            setattr(c, k, v)
                    c.text_style = name
                self.after_edit(audio=False)
                self.say(f"{len(cs)} 段文字換成「{name}」", "ok")
            else:
                self.add_text(name)
        elif kind == "sticker":
            self.add_sticker(name)
        elif kind == "card":
            self.add_card(name)
        elif kind == "element":
            self.add_element(name)
        elif kind == "pack":
            self.add_pack(name, t, track)
            return
        elif kind == "template":
            self.apply_template(name)
        elif kind == "quick":
            self.quick_film(name)
        elif kind == "hot":
            self.hot_film(name)
        elif kind == "pro":
            self.pro_film(name)
        elif kind == "media":
            self.add_media_at([name], t, track)
            return
        if track and kind in ("sticker", "card", "element"):
            # 拖到指定的軌道：放得下就放那一軌
            c = self.primary_clip()
            tr = self.p.track(track)
            if c and tr and tr.kind == ("text" if kind == "card" else "video") and \
                    self.p.free_at(tr.id, c.start, c.dur, {c.id}):
                c.track = tr.id
                self.after_edit(audio=False)

    # ---------------------------------------------------------------- 調整圖層
    def add_adjustment_layer(self):
        self.checkpoint()
        t = self.playhead
        dur = 5.0
        tr = self._top_free_video(t, dur)
        c = Clip("adjust", tr.id, round(t, 3), dur, name="調整圖層", filter="電影感", filter_amount=0.8)
        self.p.clips.append(c)
        self.select([c.id])
        self.after_edit(audio=False)
        self.say("已加入調整圖層：拉長短決定範圍，右邊可以換濾鏡、調色、加特效，下面的畫面都會一起變。")

    # ---------------------------------------------------------------- 分割畫面
    def split_screen_menu(self):
        m = QMenu(self)
        for name in SPLIT_LAYOUTS:
            m.addAction(name, lambda n=name: self.split_screen(n))
        m.exec(self.cursor().pos())

    def split_screen(self, name):
        lay = SPLIT_LAYOUTS[name]
        cs = [c for c in self.selected_clips() if c.kind in ("video", "photo")]
        if len(cs) < 2:
            self.say(f"先按住 Ctrl 選 {len(lay)} 個影片或照片（同一時間播放的），再選分割畫面", "warn")
            return
        cs = cs[:len(lay)]
        self.checkpoint()
        t0 = min(c.start for c in cs)
        dur = min(c.dur for c in cs)
        from .engine import media_dims
        W, H = self.p.size(1080)
        vids = [t for t in self.p.tracks if t.kind == "video"]
        need = len(cs) - len(vids)
        for _ in range(max(0, need)):
            self.p.add_track("video")
        vids = [t for t in self.p.tracks if t.kind == "video"]
        main_first = list(reversed(vids))
        for i, (c, (x, y, w, h)) in enumerate(zip(cs, lay)):
            c.start = round(t0, 3)
            c.dur = round(dur, 3)
            c.track = main_first[i].id
            vw, vh = media_dims(c)
            # 填滿格子：先算「填滿整個畫面」的縮放，再換成格子大小
            cover_full = max(W / vw, H / vh)
            cover_cell = max(W * w / vw, H * h / vh)
            c.fit = "填滿"
            c.scale = round(cover_cell / cover_full, 4)
            c.x, c.y = round(x, 4), round(y, 4)
            # 超出格子的部分裁掉
            dw, dh = vw * cover_cell, vh * cover_cell
            cx = max(0.0, (dw - W * w) / 2 / dw)
            cy = max(0.0, (dh - H * h) / 2 / dh)
            c.crop_l = c.crop_r = round(cx, 4)
            c.crop_t = c.crop_b = round(cy, 4)
            c.keyframes = []
            c.motion = "無"
        # 確認沒有重疊；有的話放到新的軌道
        for c in cs:
            if not self.p.free_at(c.track, c.start, c.dur, {c.id}):
                c.track = self.p.add_track("video").id
        self.select([c.id for c in cs])
        self.after_edit()
        self.say(f"分割畫面：{name}。每一格都可以點選後再調位置、大小。", "ok")

    # ---------------------------------------------------------------- 錄螢幕（ffmpeg gdigrab）
    def toggle_screen_record(self):
        if getattr(self, "_screen_rec", None):
            proc, path = self._screen_rec
            self._screen_rec = None
            try:
                proc.stdin.write(b"q")
                proc.stdin.flush()
                proc.wait(timeout=8)
            except Exception:
                proc.kill()
            self.library.set_screen_recording("screen", False)
            self.showNormal()
            QTimer.singleShot(500, lambda: self._add_recording(path, "錄螢幕"))
            return
        if sys.platform != "win32":
            self.say("錄螢幕只支援 Windows", "warn")
            return
        if QMessageBox.question(self, "錄螢幕", "按「是」開始錄整個螢幕（包含電腦聲音以外的畫面）。\n"
                                "錄好後回到影音工坊，按「■ 停止錄螢幕」。\n\n影音工坊會先縮到工作列。") != QMessageBox.Yes:
            return
        path = os.path.join(proxy.cache_dir(), f"錄螢幕_{time.strftime('%Y%m%d_%H%M%S')}.mp4")
        args = [tool("ffmpeg"), "-y", "-v", "error", "-f", "gdigrab", "-framerate", "30", "-draw_mouse", "1",
                "-i", "desktop"]
        mic = self._dshow_audio()
        if mic:
            args += ["-f", "dshow", "-i", f"audio={mic}"]
        args += ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p",
                 "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2"]
        if mic:
            args += ["-c:a", "aac", "-b:a", "160k"]
        args.append(path)
        proc = popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self._screen_rec = (proc, path)
        self.library.set_screen_recording("screen", True)
        self.say("● 錄螢幕中…回到影音工坊按「■ 停止錄螢幕」結束", "warn")
        QTimer.singleShot(600, self.showMinimized)

    def _dshow_audio(self) -> str:
        """找麥克風名稱（給 ffmpeg dshow 用）"""
        try:
            from mvmaker.media import run
            r = run([tool("ffmpeg"), "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
                    capture_output=True)
            txt = r.stderr.decode("utf-8", "ignore")
            for line in txt.splitlines():
                if "(audio)" in line and '"' in line:
                    return line.split('"')[1]
        except Exception:
            pass
        return ""

    # ---------------------------------------------------------------- 錄鏡頭（Qt 攝影機）
    def toggle_cam_record(self):
        if getattr(self, "_cam_rec", None):
            sess, cam, inp, rec, path, win = self._cam_rec
            self._cam_rec = None
            rec.stop()
            cam.stop()
            win.close()
            self.library.set_screen_recording("cam", False)
            QTimer.singleShot(1200, lambda: self._add_recording(path, "錄鏡頭"))
            return
        try:
            from PySide6.QtMultimedia import (QMediaCaptureSession, QCamera, QAudioInput, QMediaRecorder,
                                              QMediaFormat, QMediaDevices)
            from PySide6.QtMultimediaWidgets import QVideoWidget
        except Exception as ex:
            self.say(f"這台電腦不能錄影：{ex}", "error")
            return
        if not QMediaDevices.videoInputs():
            self.say("找不到攝影機", "error")
            return
        path = os.path.join(proxy.cache_dir(), f"錄鏡頭_{time.strftime('%Y%m%d_%H%M%S')}.mp4")
        sess = QMediaCaptureSession(self)
        cam = QCamera(QMediaDevices.defaultVideoInput(), self)
        sess.setCamera(cam)
        inp = None
        if QMediaDevices.audioInputs():
            inp = QAudioInput(QMediaDevices.defaultAudioInput(), self)
            sess.setAudioInput(inp)
        win = QWidget(self, Qt.Window)
        win.setWindowTitle("錄鏡頭（按主視窗的「■ 停止錄鏡頭」結束）")
        wl = QVBoxLayout(win)
        vw = QVideoWidget()
        wl.addWidget(vw)
        win.resize(640, 400)
        sess.setVideoOutput(vw)
        rec = QMediaRecorder(self)
        fmt = QMediaFormat()
        fmt.setFileFormat(QMediaFormat.FileFormat.MPEG4)
        fmt.setVideoCodec(QMediaFormat.VideoCodec.H264)
        fmt.setAudioCodec(QMediaFormat.AudioCodec.AAC)
        rec.setMediaFormat(fmt)
        rec.setQuality(QMediaRecorder.Quality.HighQuality)
        rec.setOutputLocation(QUrl.fromLocalFile(path))
        sess.setRecorder(rec)
        rec.errorOccurred.connect(lambda e, msg: self.say(f"錄影錯誤：{msg}", "error"))
        cam.start()
        win.show()
        rec.record()
        self._cam_rec = (sess, cam, inp, rec, path, win)
        self.library.set_screen_recording("cam", True)
        self.say("● 錄鏡頭中…按「■ 停止錄鏡頭」結束", "warn")

    def _add_recording(self, path, name):
        if not os.path.exists(path) or os.path.getsize(path) < 5000:
            self.say("沒有錄到東西", "warn")
            return
        if path not in self.p.media:
            self.p.media.append(path)
        self.library.refresh_media()
        self.add_media_at([path], self.playhead, None)
        self.say(f"{name}完成，已經加到時間軸", "ok")

    # ---------------------------------------------------------------- 群組
    def group_selected(self):
        cs = self.selected_clips()
        if len(cs) < 2:
            self.say("按住 Ctrl 選兩個以上的片段，再組成群組", "warn")
            return
        self.checkpoint()
        g = new_id()
        for c in cs:
            c.group = g
        self.after_edit(audio=False)
        self.say(f"{len(cs)} 個片段組成群組：點其中一個就會一起選取、一起移動", "ok")

    def ungroup_selected(self):
        cs = self.selected_clips()
        if not any(c.group for c in cs):
            return
        self.checkpoint()
        for c in cs:
            c.group = ""
        self.after_edit(audio=False)
        self.say("已取消群組")

    def expand_groups(self, ids):
        groups = {c.group for cid in ids if (c := self.p.clip(cid)) and c.group}
        if not groups:
            return ids
        return list(dict.fromkeys(list(ids) + [c.id for c in self.p.clips if c.group in groups]))

    # ---------------------------------------------------------------- 音量線
    def toggle_vol_mode(self):
        self.vol_mode = not self.vol_mode
        self.b_vol.setChecked(self.vol_mode)
        self.timeline.viewport().update()
        if self.vol_mode:
            self.say("音量線：在聲音片段上點一下加點，拖曳上下改音量，右鍵刪點。再按一次「音量線」回到一般剪輯。")

    def clear_vol_points(self):
        cs = [c for c in self.selected_clips() if c.vol_points]
        if not cs:
            return
        self.checkpoint()
        for c in cs:
            c.vol_points = []
        self.after_edit()

    # ---------------------------------------------------------------- 磁吸主軌
    def toggle_magnetic(self):
        self.magnetic = not getattr(self, "magnetic", False)
        if hasattr(self, "b_magnet"):
            self.b_magnet.setChecked(self.magnetic)
        if self.magnetic:
            self.checkpoint()
            self.p.pack_track(self.p.main_track().id)
            self.after_edit()
            self.say("磁吸主軌：最下面的影片軌會自動接在一起，拖曳就是插入", "ok")
        else:
            self.say("磁吸主軌關閉：片段可以放在任何位置")

    # ---------------------------------------------------------------- 全螢幕預覽
    def fullscreen_preview(self):
        if getattr(self, "_fs", None):
            self._fs.close()
            return
        win = QLabel()
        win.setAlignment(Qt.AlignCenter)
        win.setStyleSheet("background:black;")
        win.setWindowTitle("全螢幕預覽（Esc 離開，空白鍵播放 / 暫停）")
        self._fs = win

        def upd():
            if not self._fs:
                return
            img = self.canvas.img
            if img is not None:
                pm = QPixmap.fromImage(img).scaled(win.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                win.setPixmap(pm)

        timer = QTimer(win)
        timer.timeout.connect(upd)
        timer.start(33)
        QShortcut(QKeySequence(Qt.Key_Escape), win, activated=win.close)
        QShortcut(QKeySequence(Qt.Key_Space), win, activated=self.toggle_play)

        def closed(_=None):
            self._fs = None
        win.destroyed.connect(closed)
        win.setAttribute(Qt.WA_DeleteOnClose)
        win.showFullScreen()
