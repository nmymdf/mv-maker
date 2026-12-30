"""音樂頁：請 Claude 寫歌（歌詞 + Suno 風格提示詞），以及從「下載」資料夾找到 Suno 新歌、自動配上寫好的歌詞。

Suno 沒有公開 API，而且 2026/9/3 起下載有次數限制，所以不從背後抓歌：
使用者在 Suno 網站正常下載 → 這裡發現下載資料夾的新歌 → 加入素材，寫過的歌詞存成同名 .txt（一鍵成片會用 AI 對時間）。
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

STYLES = ["溫馨民謠", "抒情流行", "輕快流行", "中國風", "禪意空靈", "台語老歌", "搖滾", "電子舞曲", "爵士", "鄉村吉他",
          "R&B", "嘻哈饒舌", "兒歌童謠", "史詩電影配樂", "Lo-fi 輕音樂"]
LANGS = ["國語", "台語", "英語", "粵語", "日語", "國台語混合"]
SINGERS = ["男女對唱", "男聲", "女聲", "合唱", "童聲", "純音樂（沒有人聲）"]
LENGTHS = ["約 2 分鐘", "約 3 分鐘", "約 4 分鐘", "約 6 分鐘"]
AUDIO_EXT = (".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac")
SUNO_URL = "https://suno.com/create"

SYSTEM = """你是專業華語作詞人，也熟悉 Suno AI 的寫法。依照使用者的主題寫一首完整的歌。
只回傳 JSON，不要其他文字：{"title": 歌名, "style": Suno 風格提示詞, "lyrics": 歌詞}
- style：英文為主、逗號分隔、120 字元內（曲風、樂器、速度、情緒、人聲，例如 "warm acoustic folk, male and female duet, gentle guitar, 80 bpm, nostalgic"）。
- lyrics：用 Suno 段落標籤 [Intro] [Verse 1] [Pre-Chorus] [Chorus] [Verse 2] [Bridge] [Outro]；對唱用 [Male] [Female] [Duet] 標在段落前。
  歌詞要押韻、口語自然、有畫面、副歌好記可以重複；中文一律繁體字。台語用台灣常用的漢字寫法。
- 長度照使用者要求（2 分鐘約 2 段主歌 + 2 次副歌；6 分鐘再多一段主歌、橋段、副歌重複）。"""


def blank_form() -> dict:
    return {"topic": "", "style": STYLES[0], "lang": LANGS[0], "singer": SINGERS[0], "length": LENGTHS[1], "extra": ""}


def _store_file() -> str:
    from . import proxy
    d = os.path.dirname(proxy.cache_dir())
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "songs.json")


def load_songs() -> list[dict]:
    try:
        with open(_store_file(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_song(song: dict):
    songs = [s for s in load_songs() if s.get("title") != song.get("title")]
    songs.insert(0, dict(song, time=time.time()))
    with open(_store_file(), "w", encoding="utf-8") as f:
        json.dump(songs[:200], f, ensure_ascii=False, indent=1)


def request_text(form: dict) -> str:
    """給 Claude 對話（Pro 免費）用的請求：貼到 Claude，回覆再貼回 App。"""
    return (SYSTEM.replace("只回傳 JSON，不要其他文字：", "請用這個格式回覆（可以直接整段複製回影音工坊）：") +
            "\n\n這首歌的條件：\n" +
            f"主題：{form.get('topic') or '（自由發揮）'}\n曲風：{form.get('style')}\n語言：{form.get('lang')}\n"
            f"人聲：{form.get('singer')}\n長度：{form.get('length')}\n其他要求：{form.get('extra') or '無'}\n\n"
            "回覆格式範例：\n歌名：……\n風格：……\n歌詞：\n[Verse 1]\n……")


def parse_any(text: str) -> dict:
    """貼回來的內容：JSON，或「歌名：／風格：／歌詞：」格式，或只有歌詞。"""
    text = (text or "").strip()
    if not text:
        raise RuntimeError("剪貼簿是空的：先在 Claude 對話裡複製寫好的歌")
    try:
        return parse_reply(text)
    except Exception:
        pass
    title = style = ""
    lines = text.splitlines()
    body = []
    in_lyrics = False
    for ln in lines:
        t = re.sub(r"\*\*([^*]*)\*\*", r"\1", ln).strip().strip("*").strip()
        m1 = re.match(r"^(歌名|標題|Title)\s*[:：]\s*(.*)$", t, re.I)
        m2 = re.match(r"^(風格|曲風|Style(?: of Music)?)\s*[:：]\s*(.*)$", t, re.I)
        m3 = re.match(r"^(歌詞|Lyrics)\s*[:：]\s*(.*)$", t, re.I)
        if m1 and not in_lyrics:
            title = m1.group(2).strip("*「」\"' ")
        elif m2 and not in_lyrics:
            style = m2.group(2).strip("* ")
        elif m3:
            in_lyrics = True
            if m3.group(2):
                body.append(m3.group(2))
        elif in_lyrics or (not m1 and not m2 and (title or style or t.startswith("["))):
            in_lyrics = True
            body.append(ln.rstrip())
        elif not title and not style:
            body.append(ln.rstrip())
    lyrics = "\n".join(body).strip()
    if not singable_lines(lyrics):
        raise RuntimeError("看不出歌詞：請把 Claude 寫好的整段歌（歌名、風格、歌詞）一起複製")
    if not title:
        title = singable_lines(lyrics)[0][:12]
    return {"title": title, "style": style, "lyrics": lyrics}


def parse_reply(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise RuntimeError("Claude 回覆看不懂，請再按一次")
    d = json.loads(m.group(0))
    for k in ("title", "style", "lyrics"):
        d[k] = str(d.get(k, "")).strip()
    if not d["lyrics"]:
        raise RuntimeError("Claude 沒有寫出歌詞，請再按一次")
    return d


def write_song(form: dict, api_key: str, model: str, log=None) -> dict:
    if not api_key:
        raise RuntimeError("還沒有填 Claude API 金鑰（右上「設定」→ AI → Claude API 金鑰）")
    req_text = (f"主題：{form.get('topic') or '（自由發揮）'}\n曲風：{form.get('style')}\n語言：{form.get('lang')}\n"
                f"人聲：{form.get('singer')}\n長度：{form.get('length')}\n其他要求：{form.get('extra') or '無'}")
    body = {"model": model, "max_tokens": 4000, "system": SYSTEM, "messages": [{"role": "user", "content": req_text}]}
    from . import netgate
    netgate.check("claude_song")
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(body).encode("utf-8"),
                                 headers={"x-api-key": api_key, "anthropic-version": "2023-06-01",
                                          "content-type": "application/json"})
    if log:
        log("Claude 正在寫歌…")
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            res = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Claude API 錯誤 {e.code}：{e.read().decode('utf-8', 'ignore')[:200]}")
    text = "".join(b.get("text", "") for b in res.get("content", []) if b.get("type") == "text")
    song = parse_reply(text)
    song["form"] = form
    save_song(song)
    return song


# ---------------------------------------------------------------- 歌詞整理
_TAG = re.compile(r"^\s*[\[【(（].*?[\]】)）]\s*$")


def singable_lines(lyrics: str) -> list[str]:
    """拿掉 [Verse] 這類標籤與空行，只留要唱的句子（給字幕用）。"""
    out = []
    for ln in lyrics.splitlines():
        ln = re.sub(r"[\[【][^\]】]*[\]】]", "", ln).strip()
        if ln and not _TAG.match(ln):
            out.append(ln)
    return out


def _norm(s: str) -> str:
    s = os.path.splitext(os.path.basename(s))[0].lower()
    s = re.sub(r"\(\d+\)|\s*-\s*suno.*$|\bv\d\b", "", s)
    return re.sub(r"[\s_\-.,，。()（）\[\]【】'\"!?！？]", "", s)


def match_song(audio_path: str, songs: list[dict] | None = None) -> dict | None:
    """下載的歌（檔名通常就是歌名）→ 之前請 Claude 寫的那首。"""
    n = _norm(audio_path)
    if not n:
        return None
    for s in songs if songs is not None else load_songs():
        t = _norm(s.get("title", ""))
        if t and (t in n or n in t):
            return s
    return None


def write_lyrics_txt(audio_path: str, song: dict) -> str | None:
    """在歌旁邊存同名 .txt（只有要唱的句子）；一鍵成片會讀它並用 AI 對時間。"""
    lines = singable_lines(song.get("lyrics", ""))
    if not lines:
        return None
    out = os.path.splitext(audio_path)[0] + ".txt"
    try:
        with open(out, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except OSError:
        return None
    return out


# ---------------------------------------------------------------- 下載資料夾
def downloads_dir() -> str:
    try:
        from PySide6.QtCore import QStandardPaths
        d = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        if d:
            return d
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Downloads")


def recent_audio(folder: str | None = None, days: float = 7.0, limit: int = 30) -> list[str]:
    """下載資料夾裡最近幾天的歌（新的在前）；還在下載中的不算。"""
    d = folder or os.environ.get("AV_DOWNLOADS") or downloads_dir()
    out = []
    now = time.time()
    try:
        for f in os.listdir(d):
            p = os.path.join(d, f)
            if os.path.splitext(f)[1].lower() in AUDIO_EXT and os.path.isfile(p):
                mt = os.path.getmtime(p)
                if now - mt < days * 86400 and os.path.getsize(p) > 50_000:
                    out.append((mt, p))
    except OSError:
        return []
    return [p for _, p in sorted(out, reverse=True)[:limit]]
