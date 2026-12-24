"""歌詞逐字對時間 2.0（v5.7）

做法（做「見如來」時試出來的，1087 個字有 1067 個直接對上）：
1. 歌（最好是分離出來的人聲）切成 24 秒一段、每段往後移 14 秒，互相重疊。
2. 每一段聽寫時，把「這一段大概在唱的那幾句歌詞」當提示給 Whisper，
   它就會用歌詞裡的字（不會把「住色」聽成「注射」）。邊聽邊往下追：上一段唱到第幾句，下一段就從那裡開始提示。
3. 每段只取中間那一塊（頭尾 5 秒跟別段重疊，比較不準），拼成整首的「聽到的字＋時間」。
4. 歌詞的每個字跟聽到的字用拼音（不分聲調）做動態規劃對齊：同字最好、同音次之、相近音再次之。
5. 對到的字用聽到的時間，沒對到的在前後對到的字之間平均分。

回傳每一句 {"t0", "t1", "chars": [[開始, 結束], ...]}（chars 跟句子的每個字一一對應，標點跟前一個字同時）。
"""
import re

WIN, STEP, EDGE = 24.0, 14.0, 5.0
MAX_CHAR = 0.9                  # 一個字最多唱 0.9 秒（拖長音的字不要把後面整句拖走）
_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


def is_char(ch: str) -> bool:
    """要對時間的字：中文字、英文字母、數字（標點不算）。"""
    return bool(_CJK.match(ch)) or ch.isalnum()


try:
    from pypinyin import lazy_pinyin as _lp

    def _py(ch):
        if not _CJK.match(ch):
            return ch.lower()
        try:
            return _lp(ch)[0]
        except Exception:
            return ch
except Exception:                                   # 沒有 pypinyin：只比字
    def _py(ch):
        return ch.lower()


def _cost(a_ch, a_py, b_ch, b_py):
    if a_ch == b_ch:
        return 0.0
    if a_py == b_py:
        return 0.2
    if a_py[:2] == b_py[:2] or a_py[-2:] == b_py[-2:]:
        return 0.65
    return 1.2


def align_chars(lyric: list[str], heard: list[tuple[float, float, str]], local: bool = False) -> list[int | None]:
    """lyric：歌詞字（只含要對時間的字）；heard：(開始, 結束, 字)。回傳每個歌詞字對到 heard 的第幾個（對不到 None）。
    動態規劃（像 Needleman-Wunsch），跳過歌詞字 1.0、跳過聽到的字 0.6（Whisper 常多聽出字）。
    local=True：聽到的只是一小段，歌詞前面、後面沒唱到的部分不扣分（只找這一段對在歌詞哪裡）。"""
    import numpy as np
    n, m = len(lyric), len(heard)
    if not n or not m:
        return [None] * n
    A = [_py(c) for c in lyric]
    B = [_py(h[2]) for h in heard]
    D = np.empty((n + 1, m + 1), np.float32)
    P = np.zeros((n + 1, m + 1), np.int8)
    D[0, :] = np.arange(m + 1) * 0.6
    D[:, 0] = 0.0 if local else np.arange(n + 1) * 1.0
    for i in range(1, n + 1):
        ai, ac = A[i - 1], lyric[i - 1]
        prev, cur = D[i - 1], D[i]
        for j in range(1, m + 1):
            d1 = prev[j - 1] + _cost(ac, ai, heard[j - 1][2], B[j - 1])
            d2 = prev[j] + 1.0
            d3 = cur[j - 1] + 0.6
            if d1 <= d2 and d1 <= d3:
                cur[j], P[i, j] = d1, 1
            elif d2 <= d3:
                cur[j], P[i, j] = d2, 2
            else:
                cur[j], P[i, j] = d3, 3
    out = [None] * n
    i, j = n, m
    if local:                                       # 後面沒唱到的歌詞不扣分：從最好的結尾開始往回找
        i = int(np.argmin(D[:, m]))
    while i > 0 and j > 0:
        p = P[i, j]
        if p == 1:
            if _cost(lyric[i - 1], A[i - 1], heard[j - 1][2], B[j - 1]) < 1.0:
                out[i - 1] = j - 1
            i, j = i - 1, j - 1
        elif p == 2:
            i -= 1
        else:
            j -= 1
    return out


def _prompt(lines, k, nchars=170):
    s, i = "", max(0, k - 1)
    while i < len(lines) and len(s) < nchars:
        s += lines[i] + "，"
        i += 1
    return s[:nchars]


def _line_of(lines):
    """每個要對時間的字屬於哪一句。"""
    owner, flat = [], []
    for li, l in enumerate(lines):
        for ch in l:
            if is_char(ch):
                owner.append(li)
                flat.append(ch)
    return flat, owner


def listen(audio, lines, model, sr=16000, progress=None, cancelled=lambda: False, log=None, trad=None):
    """一段一段聽，回傳 [(開始, 結束, 字)]。audio 是 16kHz 單聲道 float32。"""
    import numpy as np
    total = len(audio) / sr
    flat, owner = _line_of(lines)
    heard, cur = [], 0
    starts = []
    st = 0.0
    while st < total - 0.5:
        starts.append(st)
        st += STEP
    for k, st in enumerate(starts):
        if cancelled():
            raise RuntimeError("已取消")
        en = min(total, st + WIN)
        seg = audio[int(st * sr):int(en * sr)]
        if seg.size < sr // 2 or float(np.abs(seg).max()) < 1e-3:
            continue
        segs, _ = model.transcribe(seg, language="zh", word_timestamps=True, vad_filter=False, beam_size=5,
                                   initial_prompt=_prompt(lines, cur), condition_on_previous_text=False)
        lo = st + EDGE if k else 0.0
        hi = st + WIN - EDGE if k < len(starts) - 1 else 1e9
        got = []
        for s in segs:
            for w in (s.words or []):
                word = trad(w.word) if trad else w.word
                if any(x in word for x in ("字幕", "訂閱", "點贊")):
                    continue
                cs = [c for c in word if is_char(c)]
                if not cs:
                    continue
                a, b = st + w.start, st + w.end
                if not (lo <= (a + b) / 2 < hi):
                    continue
                for i, c in enumerate(cs):
                    got.append((a + (b - a) * i / len(cs), a + (b - a) * (i + 1) / len(cs), c))
        heard += got
        # 追蹤唱到第幾句：拿這段聽到的字對附近的歌詞
        if got and flat:
            i0 = next((i for i, o in enumerate(owner) if o >= max(0, cur - 3)), 0)
            i1 = next((i for i, o in enumerate(owner) if o > cur + 16), len(flat))
            mt = align_chars(flat[i0:i1], got, local=True)
            # 只看同字或同音的對法（近音可能是巧合），而且要連續對上好幾個字才算
            good = [i0 + i for i, x in enumerate(mt)
                    if x is not None and (flat[i0 + i] == got[x][2] or _py(flat[i0 + i]) == _py(got[x][2]))]
            if len(good) >= 3:
                cur = max(cur, owner[good[-3]])
        if progress:
            progress(min(0.99, (k + 1) / len(starts)))
        if log and k % 4 == 3:
            log(f"對歌詞中…已聽到第 {cur + 1} 句（共 {len(lines)} 句）")
    heard.sort()
    return heard


def char_times(lines, heard):
    """歌詞每個字的時間。回傳 (每句 dict 或 None, 對上的字數, 總字數)。"""
    flat, owner = _line_of(lines)
    if not flat:
        return [None] * len(lines), 0, 0
    mt = align_chars(flat, heard)
    n = len(flat)
    T = [None] * n
    for i, j in enumerate(mt):
        if j is not None:
            T[i] = [float(heard[j][0]), float(heard[j][1])]
    known = [i for i in range(n) if T[i]]
    ok = len(known)
    if not known:
        return [None] * len(lines), 0, n
    # 沒對到的字：在前後對到的字之間平均分
    for a, b in zip(known, known[1:]):
        if b - a > 1:
            t0, t1 = T[a][1], T[b][0]
            for q in range(a + 1, b):
                u0 = (q - a - 1) / (b - a - 1)
                u1 = (q - a) / (b - a - 1)
                T[q] = [t0 + (t1 - t0) * u0, t0 + (t1 - t0) * u1]
    for q in range(known[0]):
        T[q] = list(T[known[0]])
    for q in range(known[-1] + 1, n):
        T[q] = list(T[known[-1]])
    # 每一句：要有對上的字才算（整句都沒對上 = None，交給呼叫的地方內插）
    res, k = [], 0
    for li, l in enumerate(lines):
        idx = [i for i, o in enumerate(owner) if o == li]
        if not idx or not any(mt[i] is not None for i in idx):
            res.append(None)
            continue
        cs, last, qi = [], None, 0
        for ch in l:
            if is_char(ch):
                a, b = T[idx[qi]]
                b = min(b, a + MAX_CHAR)
                cs.append([a, b])
                last = b
                qi += 1
            else:
                t = last if last is not None else T[idx[0]][0]
                cs.append([t, t])
        res.append({"t0": cs[0][0], "t1": max(c[1] for c in cs), "chars": cs})
    return res, ok, n


def sync(song, lines, size="small", use_vocals=True, progress=None, cancelled=lambda: False, log=None):
    """整首歌詞逐字對時間。回傳 (每句結果, 對上比例)。"""
    from . import ai_local
    try:
        from .gpu import whisper_size
        size = whisper_size(size)              # "auto"：依顯示卡/記憶體挑 medium / small / base
    except Exception:
        size = "small" if size == "auto" else size
    if log:
        log(f"歌詞對時間用 {size} 模型")
    src = song
    if use_vocals:
        try:
            src, _ = ai_local.separate_vocals(song, (lambda f: progress(f * 0.35)) if progress else None, cancelled, log)
        except Exception as ex:
            if log:
                log(f"人聲分離失敗，直接用原曲（{ex}）")
    audio = ai_local.load_pcm(src, 16000, True)
    model = ai_local.whisper_model(size, log)
    if log:
        log("AI 一段一段聽歌，把歌詞逐字對準歌聲…")
    heard = listen(audio, lines, model, progress=(lambda f: progress(0.35 + f * 0.6)) if progress else None,
                   cancelled=cancelled, log=log, trad=ai_local.to_traditional)
    res, ok, n = char_times(lines, heard)
    if log and n:
        log(f"歌詞對時間：{n} 個字裡 {ok} 個直接對上歌聲（{ok * 100 // max(1, n)}%）")
    if progress:
        progress(1.0)
    return res, (ok / n if n else 0.0)


def words_of(line: str, r: dict) -> list[dict]:
    """轉成語音辨識的 words 格式（每個字一筆），給字幕卡拉OK填色用。"""
    out = []
    for ch, (a, b) in zip(line, r["chars"]):
        if is_char(ch):
            out.append({"start": a, "end": b, "word": ch})
        elif out:
            out[-1]["word"] += ch
    return out
