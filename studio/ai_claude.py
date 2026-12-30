"""和 Claude 合作：
1. AI 交換包：把專案摘要和縮圖打包成 zip，拖到 claude.ai 對話裡（用 Pro 訂閱，不另外花錢），
   Claude 回一個 JSON 檔，程式「匯入 AI 回覆」就照著改。
2. 直接連 Claude API（要自己的 API 金鑰）：一樣的內容直接送出，自動套用。

兩種方式都用同一套「剪輯指令」（下面的 OPS 說明）。
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import urllib.request
import zipfile

import cv2
import numpy as np

from .model import Clip, Project, new_id, split_clip
from .text import TEXT_STYLES

OPS_DOC = """回覆格式：只回一個 JSON 物件 {"ops": [...], "message": "給使用者看的說明（繁體中文）"}
（寫歌的工作再多一個 "song": {"title", "style", "lyrics"}）。
可用的剪輯指令（時間單位都是秒；clip 是片段編號）：
- {"op":"move","clip":"編號","start":秒,"track":"軌道編號(可省略)"}        移動片段
- {"op":"trim","clip":"編號","src_in":原始檔開始秒數,"dur":長度}           修剪
- {"op":"delete","clip":"編號"}                                           刪除
- {"op":"split","clip":"編號","t":時間軸秒數}                              剪開
- {"op":"set","clip":"編號","props":{屬性:值}}                             改屬性
    可改的屬性：speed, volume, mute, fade_in, fade_out, x, y, scale, rotation, opacity, motion,
    filter, effect, trans, trans_dur, text, font_size, color, text_in, text_out, star
    motion 可用：無、慢慢放大、慢慢縮小、左移、右移、上移、下移、搖晃、呼吸
    trans（進場轉場）可用：淡入淡出、黑場過渡、白場過渡、左滑入、右滑入、圓形展開、放大進入、模糊過渡…
- {"op":"sequence","track":"軌道編號","clips":["編號",...],"start":0}       依順序首尾相接排好
- {"op":"add_text","text":"文字","start":秒,"dur":秒,"style":"花字樣式","y":-0.35~0.4}
    花字樣式可用：""" + "、".join(TEXT_STYLES) + """
- {"op":"subtitles","lines":[{"start":秒,"end":秒,"text":"字"}],"style":"經典白字"}   整批字幕（會取代字幕軌）
- {"op":"marker","t":秒,"label":"說明"}
不要編造不存在的片段編號。"""

SYSTEM = ("你是影片剪輯助理，幫一位長輩用「影音工坊」剪影片。依照素材內容和使用者的要求，"
          "用剪輯指令修改時間軸。所有文字用繁體中文。\n" + OPS_DOC)

TASKS = {
    "智慧挑片段": "看每段素材的畫面，刪掉模糊、晃動、沒有意義的片段，保留有人物、表情、風景的好畫面，並排出有起承轉合的順序。",
    "依歌詞配畫面": "依照歌詞的意思配上最適合的畫面（例如唱到海就放海邊的片段），每句歌詞對應的時間放相符的素材。",
    "寫片頭片尾": "依照內容想一個好聽的片頭標題和片尾字幕，用 add_text 加上去，片頭 3~4 秒、片尾 4 秒。",
    "寫 YouTube 標題說明": "依照內容寫 YouTube 的標題（3 個選擇）、說明文字和 10 個標籤，放在 message 裡，不用改時間軸。",
    "翻譯字幕成英文": "把字幕軌的每一句翻成英文，用 subtitles 指令，每句改成「中文\\n英文」兩行。",
    "翻譯字幕成日文": "把字幕軌的每一句翻成日文，用 subtitles 指令，每句改成「中文\\n日文」兩行。",
    "翻譯字幕成韓文": "把字幕軌的每一句翻成韓文，用 subtitles 指令，每句改成「中文\\n韓文」兩行。",
    "只要英文字幕": "把字幕軌的每一句翻成自然的英文，用 subtitles 指令，只留英文。",
    "字幕改錯字、加標點": "檢查字幕軌每一句的錯字、同音字（語音辨識常見的錯），補上適當的標點，用 subtitles 指令改正。",
    "依影片寫歌詞（Suno）": "看懂影片的畫面和字幕，為這支影片寫一首歌（主題、人物、地點、心情要跟畫面相符），"
                       "長度配合影片長度。放在回覆的 song 欄位：{\"title\": 歌名, \"style\": Suno 風格提示詞（英文、逗號分隔、120 字元內）, "
                       "\"lyrics\": 歌詞（用 [Verse 1] [Chorus] [Bridge] [Outro] 段落標籤，押韻、口語自然、中文用繁體字）}。不用改時間軸（ops 給空的）。",
    "寫故事旁白": "看懂影片的畫面，把它寫成一個溫暖的小故事：依畫面分成幾段（每段約 6~12 秒、配合片段的時間），"
             "每段一句 10~20 字的旁白，用 add_text 放在畫面下方（y 約 0.33、style 用「經典白字」），不要蓋到片頭片尾的字；"
             "完整的故事全文寫在 message 裡（可以拿去錄旁白或配音）。",
    "改這一段": "只改「要改的範圍」（專案.json 的 focus：片段編號和時間）裡的片段，範圍外的片段一個都不要動。"
            "依照使用者的要求調整這一段（例如換快一點、換順序、換轉場、加字、刪掉不好的）。",
    "選配樂風格建議": "依照畫面內容建議適合的配樂風格、速度（BPM）與情緒，寫在 message 裡，不用改時間軸。",
    "用說的剪片": "",
}


# ---------------------------------------------------------------- 專案摘要
def project_summary(p: Project) -> dict:
    tracks = [{"id": t.id, "kind": t.kind, "name": t.name} for t in p.tracks]
    clips = []
    for c in sorted(p.clips, key=lambda c: (p.track_index(c.track), c.start)):
        d = {"id": c.id, "track": c.track, "kind": c.kind, "start": round(c.start, 2), "dur": round(c.dur, 2)}
        if c.kind in ("video", "audio", "photo"):
            d["file"] = os.path.basename(c.path)
        if c.kind in ("video", "audio"):
            d["src_in"] = round(c.src_in, 2)
            d["src_len"] = round(c.src_len, 2)
        if c.kind == "text":
            d["text"] = c.text
        if c.speed != 1:
            d["speed"] = c.speed
        clips.append(d)
    return {"ratio": p.ratio, "duration": round(p.duration(), 2), "tracks": tracks, "clips": clips,
            "markers": [{"t": m.t, "label": m.label} for m in p.markers]}


def contact_sheets(p: Project, max_clips=60) -> list[tuple[str, bytes]]:
    """每段影片 / 照片做一張縮圖格（影片取 4 張），標上片段編號。"""
    from .engine import load_picture
    from mvmaker.media import video_frame, fit_cover
    tiles = []
    for c in sorted([c for c in p.clips if c.kind in ("video", "photo")], key=lambda c: c.start)[:max_clips]:
        imgs = []
        if c.kind == "photo":
            imgs = [fit_cover(load_picture(c.path, 600)[:, :, :3], 240, 135)]
        else:
            span = c.src_span()
            for k in range(4):
                f = video_frame(c.path, c.src_in + (k + 0.5) / 4 * span, 360)
                if f is not None:
                    imgs.append(fit_cover(f, 240, 135))
        if not imgs:
            continue
        row = np.hstack(imgs + [np.zeros((135, 240, 3), np.uint8)] * (4 - len(imgs)))
        bar = np.full((34, row.shape[1], 3), 30, np.uint8)
        label = f"{c.id}  {c.kind}  {os.path.basename(c.path)[:28]}  @{c.start:.1f}s  {c.dur:.1f}s"
        cv2.putText(bar, label.encode("ascii", "replace").decode(), (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                    (255, 220, 120), 1, cv2.LINE_AA)
        tiles.append(np.vstack([bar, row]))
    sheets = []
    for i in range(0, len(tiles), 6):
        sheet = np.vstack(tiles[i:i + 6])
        ok, buf = cv2.imencode(".jpg", cv2.cvtColor(sheet, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 82])
        sheets.append((f"縮圖_{i // 6 + 1}.jpg", buf.tobytes()))
    return sheets


def lyrics_text(p: Project) -> str:
    tr = p.subtitle_track().id
    rows = []
    for c in sorted([c for c in p.clips if c.track == tr and c.kind == "text"], key=lambda c: c.start):
        rows.append(f"{c.start:7.2f}–{c.end:7.2f}  {c.text.replace(chr(10), ' / ')}")
    return "\n".join(rows)


# ---------------------------------------------------------------- 交換包
def focus_of(p: Project, clip_ids, t: float | None = None) -> dict | None:
    """「改這一段」的範圍：選取的片段；沒選就用播放位置那一刻在畫面上的片段（不含字幕、音樂）。"""
    ids = [c.id for c in p.clips if c.id in set(clip_ids or [])]
    if not ids and t is not None:
        ids = [c.id for c in p.clips if c.start - 0.01 <= t < c.end and c.kind in ("video", "photo", "text", "card", "sticker", "element")
               and c.track != p.subtitle_track().id]
    if not ids:
        return None
    cs = [p.clip(i) for i in ids]
    return {"clips": ids, "start": round(min(c.start for c in cs), 2), "end": round(max(c.end for c in cs), 2)}


def task_text(task: str, request: str, focus: dict | None = None) -> str:
    instr = TASKS.get(task, "") + ("\n使用者的要求：" + request if request else "")
    if focus:
        instr += (f"\n要改的範圍：{focus['start']:.1f} 秒到 {focus['end']:.1f} 秒，片段 " + "、".join(focus["clips"]) +
                  "（只改這些片段，其他不要動）")
    return instr


def make_exchange_pack(p: Project, task: str, request: str, out_zip: str, focus: dict | None = None) -> str:
    summary = project_summary(p)
    if focus:
        summary["focus"] = focus
    sheets = contact_sheets(p)
    instr = task_text(task, request, focus)
    readme = (
        "【給 Claude】這是「影音工坊」匯出的 AI 交換包。\n"
        f"工作：{task}\n{instr}\n\n"
        "專案內容在 專案.json（片段編號、時間），畫面在 縮圖_*.jpg（每列是一個片段，標著編號），"
        "字幕在 字幕.txt。\n\n" + OPS_DOC +
        "\n\n請把回覆做成一個檔案「AI回覆.json」讓使用者下載，使用者會在影音工坊按「匯入 AI 回覆」。\n"
    )
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("請先讀我.txt", readme)
        z.writestr("專案.json", json.dumps(summary, ensure_ascii=False, indent=1))
        z.writestr("字幕.txt", lyrics_text(p) or "（沒有字幕）")
        for name, data in sheets:
            z.writestr(name, data)
    return out_zip


def parse_reply(text: str) -> dict:
    """從回覆文字裡找出 JSON（允許前後有說明文字或 ```json 區塊）。"""
    text = text.strip().lstrip("﻿")
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if m:
        text = m.group(1)
    else:
        a, b = text.find("{"), text.rfind("}")
        if a >= 0 and b > a:
            text = text[a:b + 1]
    d = json.loads(text)
    if isinstance(d, list):
        d = {"ops": d}
    return d


# ---------------------------------------------------------------- 套用指令
SETTABLE = {"speed", "volume", "mute", "fade_in", "fade_out", "x", "y", "scale", "rotation", "opacity", "motion",
            "filter", "effect", "trans", "trans_dur", "text", "font_size", "color", "text_in", "text_out",
            "filter_amount", "brightness", "contrast", "saturation", "temperature"}


CLIP_OPS = ("move", "trim", "delete", "split", "set")


def song_of(reply: dict) -> dict | None:
    """回覆裡 Claude 寫的歌（song 欄位，或 message 裡「歌名：／風格：／歌詞：」）。"""
    sg = reply.get("song")
    if isinstance(sg, dict) and str(sg.get("lyrics", "")).strip():
        return {"title": str(sg.get("title", "")).strip() or "Claude 寫的歌", "style": str(sg.get("style", "")).strip(),
                "lyrics": str(sg["lyrics"]).strip()}
    msg = str(reply.get("message", ""))
    if "歌詞" in msg and ("歌名" in msg or "風格" in msg):
        try:
            from .songwriter import parse_any
            return parse_any(msg)
        except Exception:
            return None
    return None


def apply_ops(p: Project, reply: dict, focus: dict | None = None) -> list[str]:
    """套用 Claude 的剪輯指令。focus（改這一段）：範圍外的片段不會被動到。"""
    msgs = []
    if reply.get("message"):
        msgs.append(str(reply["message"]))
    keep = set(focus["clips"]) if focus else None
    skipped = 0
    for op in reply.get("ops", []):
        if keep is not None:
            if op.get("op") in CLIP_OPS and op.get("clip") not in keep:
                skipped += 1
                continue
            if op.get("op") == "sequence":
                op = dict(op, clips=[x for x in op.get("clips", []) if x in keep])
                if "start" not in op:
                    op["start"] = focus["start"]
            if op.get("op") == "subtitles":
                skipped += 1
                continue
        try:
            _apply(p, op, msgs)
        except Exception as ex:
            msgs.append(f"略過一個指令（{op.get('op')}）：{ex}")
    if skipped:
        msgs.append(f"有 {skipped} 個指令要動範圍外的片段，已略過（只改這一段）")
    return msgs


def _apply(p: Project, op: dict, msgs: list):
    kind = op.get("op")
    c = p.clip(op.get("clip", "")) if op.get("clip") else None
    if kind in ("move", "trim", "delete", "split", "set") and c is None:
        raise ValueError("找不到片段")
    if kind == "move":
        c.start = max(0.0, float(op["start"]))
        if op.get("track") and p.track(op["track"]):
            c.track = op["track"]
    elif kind == "trim":
        if "src_in" in op:
            c.src_in = max(0.0, float(op["src_in"]))
        if "dur" in op:
            c.dur = max(0.1, float(op["dur"]))
    elif kind == "delete":
        p.clips = [x for x in p.clips if x.id != c.id]
    elif kind == "split":
        split_clip(p, c, float(op["t"]))
    elif kind == "set":
        for k, v in (op.get("props") or {}).items():
            if k in SETTABLE and hasattr(c, k):
                cur = getattr(c, k)
                setattr(c, k, type(cur)(v) if not isinstance(cur, bool) else bool(v))
    elif kind == "sequence":
        t = float(op.get("start", 0))
        tid = op.get("track")
        for cid in op.get("clips", []):
            x = p.clip(cid)
            if not x:
                continue
            x.start = t
            if tid and p.track(tid):
                x.track = tid
            t += x.dur
    elif kind == "add_text":
        tr = p.subtitle_track()
        cl = Clip("text", tr.id, float(op.get("start", 0)), float(op.get("dur", 3)), text=str(op.get("text", "")))
        cl.y = float(op.get("y", 0.0))
        _style(cl, op.get("style"))
        tr2 = p.find_free_track("text", cl.start, cl.dur, tr.id)
        cl.track = tr2.id
        p.clips.append(cl)
    elif kind == "subtitles":
        tr = p.subtitle_track()
        p.clips = [x for x in p.clips if not (x.track == tr.id and x.kind == "text")]
        for ln in op.get("lines", []):
            s, e = float(ln["start"]), float(ln["end"])
            if e <= s:
                continue
            cl = Clip("text", tr.id, s, e - s, text=str(ln.get("text", "")), y=0.36, font_size=60)
            _style(cl, op.get("style") or "經典白字")
            p.clips.append(cl)
    elif kind == "marker":
        from .model import Marker
        p.markers.append(Marker(float(op["t"]), str(op.get("label", ""))))
    elif kind == "message":
        msgs.append(str(op.get("text", "")))


def _style(c: Clip, name):
    st = TEXT_STYLES.get(name or "", None)
    if st:
        for k, v in st.items():
            if hasattr(c, k):
                setattr(c, k, v)
        c.text_style = name


# ---------------------------------------------------------------- API
def call_api(p: Project, task: str, request: str, api_key: str, model: str = "claude-sonnet-5-5",
             progress=None, cancelled=lambda: False, log=None, focus: dict | None = None) -> dict:
    if not api_key:
        raise RuntimeError("還沒有填 Claude API 金鑰（設定 → AI）")
    from . import netgate
    netgate.check("claude")
    if log:
        log("整理素材縮圖…")
    sheets = contact_sheets(p, 40)
    content = []
    for name, data in sheets[:8]:
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": base64.b64encode(data).decode()}})
    instr = task_text(task, request, focus)
    content.append({"type": "text", "text": f"工作：{task}\n{instr}\n\n專案：\n" +
                    json.dumps(project_summary(p), ensure_ascii=False) + "\n\n字幕：\n" + (lyrics_text(p) or "（沒有）")})
    body = {"model": model, "max_tokens": 8000, "system": SYSTEM, "messages": [{"role": "user", "content": content}]}
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(body).encode("utf-8"),
                                 headers={"x-api-key": api_key, "anthropic-version": "2023-06-01",
                                          "content-type": "application/json"})
    if log:
        log("Claude 思考中…")
    if progress:
        progress(0.3)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            res = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:300]
        raise RuntimeError(f"Claude API 錯誤 {e.code}：{detail}")
    text = "".join(b.get("text", "") for b in res.get("content", []) if b.get("type") == "text")
    if progress:
        progress(1.0)
    usage = res.get("usage", {})
    reply = parse_reply(text)
    reply["_usage"] = usage
    return reply
