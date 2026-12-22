"""字幕檔：讀 SRT / VTT / LRC / ASS / TXT，存 SRT / VTT / LRC / TXT；字幕的批次處理。

字幕 = 字幕軌上的文字片段（第一行原文，第二行可放翻譯）。
"""
from __future__ import annotations

import os
import re

from .model import Clip, Project

FILE_FILTER = "字幕檔 (*.srt *.vtt *.lrc *.ass *.ssa *.txt)"


# ---------------------------------------------------------------- 讀檔
def _read(path):
    for enc in ("utf-8-sig", "utf-16", "big5", "gb18030", "utf-8"):
        try:
            with open(path, encoding=enc) as f:
                return f.read()
        except (UnicodeError, UnicodeDecodeError):
            continue
    with open(path, encoding="utf-8", errors="ignore") as f:
        return f.read()


def _ts(s: str) -> float:
    s = s.strip().replace(",", ".")
    parts = s.split(":")
    try:
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        return float(parts[0])
    except ValueError:
        return -1.0


def parse(path: str) -> list[tuple[float, float, str]]:
    """回傳 [(開始, 結束, 文字)]，依時間排序。"""
    text = _read(path)
    ext = os.path.splitext(path)[1].lower()
    if ext in (".srt", ".vtt") or "-->" in text:
        out = _parse_srt(text)
    elif ext in (".ass", ".ssa"):
        out = _parse_ass(text)
    elif ext == ".lrc" or re.search(r"^\[\d+:\d+", text, re.M):
        out = _parse_lrc(text)
    else:
        out = _parse_txt(text)
    out = [(round(a, 3), round(max(b, a + 0.3), 3), t) for a, b, t in out if t.strip() and a >= 0]
    return sorted(out, key=lambda x: x[0])


def _parse_srt(text):
    out = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n"))
    for b in blocks:
        lines = [l for l in b.strip().split("\n") if l.strip() and not l.strip().upper().startswith("WEBVTT")]
        for i, l in enumerate(lines):
            if "-->" in l:
                a, _, rest = l.partition("-->")
                bpart = rest.strip().split(" ")[0]
                body = "\n".join(lines[i + 1:])
                body = re.sub(r"<[^>]+>", "", body)
                body = re.sub(r"\{[^}]*\}", "", body)
                out.append((_ts(a), _ts(bpart), body.strip()))
                break
    return out


def _parse_ass(text):
    out = []
    fmt = None
    for line in text.splitlines():
        if line.startswith("Format:") and fmt is None and "Text" in line:
            fmt = [x.strip() for x in line[7:].split(",")]
        if line.startswith("Dialogue:"):
            fields = line[9:].split(",", (len(fmt) - 1) if fmt else 9)
            f = dict(zip(fmt or ["Layer", "Start", "End", "Style", "Name", "MarginL", "MarginR", "MarginV", "Effect", "Text"],
                         [x.strip() for x in fields]))
            body = re.sub(r"\{[^}]*\}", "", f.get("Text", "")).replace("\\N", "\n").replace("\\n", "\n")
            out.append((_ts(f.get("Start", "0")), _ts(f.get("End", "0")), body))
    return out


def _parse_lrc(text):
    items = []
    for line in text.splitlines():
        tags = re.findall(r"\[(\d+:\d+(?:[.:]\d+)?)\]", line)
        body = re.sub(r"\[[^\]]*\]", "", line).strip()
        for t in tags:
            items.append((_ts(t.replace(":", ":", 1)), body))
    items.sort()
    out = []
    for i, (t, body) in enumerate(items):
        end = items[i + 1][0] if i + 1 < len(items) else t + 4.0
        if body:
            out.append((t, min(end, t + 8.0), body))
    return out


def _parse_txt(text):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    out = []
    t = 0.0
    for l in lines:
        d = max(1.5, min(6.0, len(l) * 0.28))
        out.append((t, t + d, l))
        t += d
    return out


# ---------------------------------------------------------------- 存檔
def _fmt(t: float, sep=","):
    t = max(0.0, t)
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f"{h:02d}:{m:02d}:{int(s):02d}{sep}{int(round((s - int(s)) * 1000)) % 1000:03d}"


def write(path: str, items: list[tuple[float, float, str]], offset: float = 0.0):
    ext = os.path.splitext(path)[1].lower()
    rows = [(a - offset, b - offset, t) for a, b, t in items if b - offset > 0]
    if ext == ".vtt":
        body = "WEBVTT\n\n" + "\n".join(f"{_fmt(a, '.')} --> {_fmt(b, '.')}\n{t}\n" for a, b, t in rows)
    elif ext == ".lrc":
        body = "\n".join(f"[{int(a // 60):02d}:{a % 60:05.2f}]{t.replace(chr(10), ' ')}" for a, b, t in rows)
    elif ext == ".txt":
        body = "\n".join(t.replace("\n", " ") for a, b, t in rows)
    else:
        body = "\n".join(f"{i + 1}\n{_fmt(a)} --> {_fmt(b)}\n{t}\n" for i, (a, b, t) in enumerate(rows))
    with open(path, "w", encoding="utf-8-sig" if ext in (".srt", ".txt") else "utf-8") as f:
        f.write(body)
    return path


# ---------------------------------------------------------------- 專案裡的字幕
def items_of(p: Project) -> list[Clip]:
    tr = p.subtitle_track()
    return sorted([c for c in p.clips if c.track == tr.id and c.kind == "text"], key=lambda c: c.start)


def as_tuples(p: Project):
    return [(c.start, c.end, c.text) for c in items_of(p)]


def style_from(p: Project) -> Clip | None:
    cs = items_of(p)
    return cs[0] if cs else None


def new_sub(p: Project, start: float, end: float, text: str, like: Clip | None = None) -> Clip:
    from .text import TEXT_STYLES
    tr = p.subtitle_track()
    c = Clip("text", tr.id, round(start, 3), round(max(0.3, end - start), 3), text=text, name="字幕")
    if like is not None:
        for k in ("font", "font_size", "color", "stroke_color", "stroke_w", "shadow", "box", "box_color", "box_opacity",
                  "bold", "italic", "align", "line_space", "letter_space", "glow", "text_style", "x", "y", "text_in",
                  "text_out", "text_loop", "hl_color"):
            setattr(c, k, getattr(like, k))
    else:
        for k, v in TEXT_STYLES["經典白字"].items():
            setattr(c, k, v)
        c.font_size = 60
        c.y = 0.38
    return c


def import_file(p: Project, path: str, replace=True) -> int:
    rows = parse(path)
    like = style_from(p)
    if replace:
        ids = {c.id for c in items_of(p)}
        p.clips = [c for c in p.clips if c.id not in ids]
    for a, b, t in rows:
        p.clips.append(new_sub(p, a, b, t, like))
    fix_overlaps(p)
    return len(rows)


def fix_overlaps(p: Project):
    cs = items_of(p)
    for a, b in zip(cs, cs[1:]):
        if a.end > b.start:
            a.dur = round(max(0.2, b.start - a.start), 3)


def fill_gaps(p: Project, cs: list[Clip] | None = None, max_gap: float = 1.5) -> int:
    """Filmora「自動填滿空白」：兩句中間很短的空白（1.5 秒內）補滿，前一句延長到下一句開始；比較長的停頓不動。"""
    ids = {c.id for c in cs} if cs else None
    n = 0
    rows = items_of(p)
    for a, b in zip(rows, rows[1:]):
        gap = b.start - a.end
        if 0.01 < gap <= max_gap and (ids is None or a.id in ids):
            a.dur = round(b.start - a.start, 3)
            n += 1
    return n


def shift(cs: list[Clip], sec: float):
    for c in cs:
        c.start = round(max(0.0, c.start + sec), 3)


def merge(p: Project, cs: list[Clip]) -> Clip | None:
    cs = sorted(cs, key=lambda c: c.start)
    if len(cs) < 2:
        return None
    first = cs[0]
    rows = []
    for k in range(2):
        parts = [c.text.split("\n")[k].strip() for c in cs if len(c.text.split("\n")) > k]
        if parts:
            rows.append(_join(parts))
    first.text = "\n".join(rows)
    first.dur = round(cs[-1].end - first.start, 3)
    first.words = []
    ids = {c.id for c in cs[1:]}
    p.clips = [c for c in p.clips if c.id not in ids]
    return first


PUNCT = "，。！？；、,.!?;"


def _join(parts):
    out = ""
    for p_ in parts:
        if out and out[-1].isascii() and out[-1].isalnum() and p_[:1].isascii() and p_[:1].isalnum():
            out += " "
        out += p_
    return out


def split_one(p: Project, c: Clip) -> Clip | None:
    """在中間附近的標點（沒有就正中間）把一句拆成兩句，時間依字數分。"""
    t = c.text.split("\n")[0]
    if len(t) < 2:
        return None
    mid = len(t) // 2
    cut = None
    for d in range(0, len(t) // 2):
        for k in (mid + d, mid - d):
            if 0 < k < len(t) and t[k - 1] in PUNCT:
                cut = k
                break
        if cut:
            break
    cut = cut or mid
    a, b = t[:cut].strip(), t[cut:].strip()
    if not a or not b:
        return None
    ratio = len(a) / max(1, len(a) + len(b))
    da = round(c.dur * ratio, 3)
    second_line = c.text.split("\n")[1:]
    c2 = new_sub(p, c.start + da, c.end, b, c)
    c.text = a
    c.dur = max(0.2, da)
    c.words = []
    if second_line:
        c.text += "\n" + second_line[0]
    p.clips.append(c2)
    return c2


def auto_break(cs: list[Clip], max_chars: int = 16):
    """太長的字幕自動斷成兩行（在標點或中間）。"""
    n = 0
    for c in cs:
        lines = c.text.split("\n")
        if len(lines) >= 2 or len(lines[0]) <= max_chars:
            continue
        t = lines[0]
        mid = len(t) // 2
        best = mid
        for d in range(0, mid):
            for k in (mid + d, mid - d):
                if 0 < k < len(t) and t[k - 1] in PUNCT + " ":
                    best = k
                    break
            else:
                continue
            break
        c.text = t[:best].rstrip() + "\n" + t[best:].lstrip()
        n += 1
    return n


def find_replace(cs: list[Clip], find: str, repl: str) -> int:
    n = 0
    for c in cs:
        if find and find in c.text:
            n += c.text.count(find)
            c.text = c.text.replace(find, repl)
    return n


def strip_punct(cs: list[Clip]) -> int:
    n = 0
    for c in cs:
        t = re.sub(r"[，。、；,.;]+$", "", c.text, flags=re.M)
        if t != c.text:
            c.text = t
            n += 1
    return n


def to_traditional(cs: list[Clip]) -> int:
    from .ai_local import to_traditional as tt
    n = 0
    for c in cs:
        t = tt(c.text)
        if t != c.text:
            c.text = t
            n += 1
    return n


_FILLERS = r"(嗯+|呃+|額+|欸+|誒+|啊+|阿+|喔+|噢+|哦+|恩+|那個|就是說|然後呢|然後)"


def remove_fillers(cs: list[Clip]) -> int:
    """去掉口頭禪、贅字（嗯、呃、啊、欸、那個…）：只拿掉句子開頭、結尾、或單獨一個字的，不動句子中間的正常用字。"""
    n = 0
    for c in cs:
        t0 = c.text
        lines = []
        for l in t0.split("\n"):
            x = l.strip()
            for _ in range(3):
                x2 = re.sub(r"^" + _FILLERS + r"[，、,\s]*", "", x)
                x2 = re.sub(r"[，、,\s]*(嗯+|呃+|額+|欸+|誒+|恩+)$", "", x2)
                x2 = re.sub(r"[，、,\s]+(嗯+|呃+|額+|欸+|誒+|恩+)[，、,\s]+", "，", x2)
                if x2 == x:
                    break
                x = x2
            if x:
                lines.append(x)
        t = "\n".join(lines)
        if t and t != t0:
            c.text = t
            if getattr(c, "words", None):
                c.words = []            # 字變了，逐字時間對不上：改成平均填色
            n += 1
    return n


def tidy_all(cs: list[Clip], max_chars: int) -> dict:
    """一鍵整理：簡轉繁、去贅字、去句尾標點、太長自動斷行、樣式統一成第一句。回傳每一步改了幾句。"""
    out = {}
    try:
        out["繁體"] = to_traditional(cs)
    except Exception:
        out["繁體"] = 0
    out["贅字"] = remove_fillers(cs)
    out["標點"] = strip_punct(cs)
    out["斷行"] = auto_break(cs, max_chars)
    if cs:
        first = cs[0]
        keys = ("font", "font_size", "color", "stroke_color", "stroke_w", "shadow", "box", "box_color", "box_opacity",
                "bold", "italic", "align", "x", "y", "glow", "text_style")
        k = 0
        for c in cs[1:]:
            ch = False
            for key in keys:
                if hasattr(first, key) and getattr(c, key, None) != getattr(first, key):
                    setattr(c, key, getattr(first, key))
                    ch = True
            k += ch
        out["樣式"] = k
    return out


def split_long(segs: list, max_chars: int = 16, max_dur: float = 6.5) -> list:
    """語音辨識的一句太長（超過兩行或太久）→ 照逐字時間切成好幾句：優先在標點、停頓的地方切。
    segs = [{start, end, text, words?: [{word, start, end}]}]，回傳同樣格式（每句最多兩行）。"""
    out = []
    lim = max(4, max_chars) * 2
    for s in segs:
        txt = (s.get("text") or "").strip()
        dur = float(s["end"]) - float(s["start"])
        if _wlen(txt) <= lim and dur <= max_dur:
            out.append(s)
            continue
        ws = [w for w in (s.get("words") or []) if (w.get("word") or "").strip()]
        if ws:
            cur = []
            for j, w in enumerate(ws):
                cur.append(w)
                ln = _wlen("".join(x["word"] for x in cur).strip())
                nxt = ws[j + 1] if j + 1 < len(ws) else None
                gap = (float(nxt["start"]) - float(w["end"])) if nxt else 0.0
                span = float(w["end"]) - float(cur[0]["start"])
                end_p = w["word"].strip()[-1:] in PUNCT
                if nxt is not None and (ln >= lim or span >= max_dur or
                                        (ln >= max_chars * 0.8 and (end_p or gap >= 0.35))):
                    out.append(_chunk(cur))
                    cur = []
            if cur:
                if out and _wlen("".join(x["word"] for x in cur).strip()) <= 2 and out[-1].get("_auto"):
                    prev = out.pop()
                    out.append(_chunk(prev["words"] + cur))       # 最後剩一兩個字：併回上一句
                else:
                    out.append(_chunk(cur))
            continue
        # 沒有逐字時間：照標點切，時間照字數分
        parts, buf = [], ""
        for ch in txt:
            buf += ch
            if (ch in PUNCT and len(buf) >= max_chars * 0.8) or len(buf) >= lim:
                parts.append(buf.strip())
                buf = ""
        if buf.strip():
            parts.append(buf.strip())
        tot = sum(len(p) for p in parts) or 1
        t = float(s["start"])
        for p in parts:
            d = dur * len(p) / tot
            out.append({"start": t, "end": t + d, "text": p})
            t += d
    return out


def _wlen(t: str) -> float:
    """字幕寬度（中文字 = 1，英文字母、空白 = 0.55）。"""
    return sum(0.55 if ord(ch) < 0x2E80 else 1.0 for ch in t)


def _chunk(ws: list) -> dict:
    text = "".join(x["word"] for x in ws).strip()      # Whisper 的英文字前面自帶空白，中文沒有
    return {"start": float(ws[0]["start"]), "end": float(ws[-1]["end"]), "text": text, "words": list(ws),
            "_auto": True}
