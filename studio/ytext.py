"""歌詞 MV 匯出後自動寫 YouTube 文字（v5.8）：標題、說明、完整歌詞、章節時間、照片出處、標籤。

章節照 YouTube 的規則：第一個 00:00、至少 3 個、每個至少 10 秒；以「換照片的地方」那一句歌詞當章節名。
照片出處：素材資料夾裡有「出處紀錄.csv / 照片出處.txt / 來源.txt」就整理進說明欄。
"""
import csv
import os
from collections import Counter

LYRIC_MV = "影音工坊 歌詞 MV"
CREDIT_FILES = ("出處紀錄.csv", "照片出處.csv", "照片出處.txt", "出處.txt", "來源.txt", "credits.txt")


def is_lyric_mv(p) -> bool:
    return (getattr(p, "made_by", "") or "").startswith(LYRIC_MV)


def _mmss(t):
    t = int(max(0, t))
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}:{t % 60:02d}"


def _short(s, n=16):
    s = s.replace("\n", "").strip()
    for p in "，、？！；：,":
        if p in s and s.index(p) >= 3:
            s = s[:s.index(p)]
            break
    return s if len(s) <= n else s[:n] + "…"


def lyric_rows(p):
    """字幕軌上的歌詞（開始時間, 文字），照時間排好。"""
    try:
        tid = p.subtitle_track().id
    except Exception:
        tid = None
    rows = [(c.start, c.text.replace("\n", "")) for c in p.clips
            if c.kind == "text" and (c.track == tid or getattr(c, "name", "") == "字幕") and c.text.strip()]
    return sorted(rows)


def chapters(p, rows=None, max_n=12):
    """[(秒, 名稱)]：換照片的地方。不夠 3 個（或歌太短）回傳 []。"""
    rows = rows if rows is not None else lyric_rows(p)
    if not rows:
        return []
    main = p.main_track().id
    cuts = sorted({round(c.start, 2) for c in p.clips if c.track == main and c.kind in ("photo", "video")})
    pts = []
    first = rows[0][0]
    if first >= 5:
        pts.append((0.0, "片頭"))
    for t in cuts:
        r = next(((a, s) for a, s in rows if a >= t - 0.2), None)
        if r is None:
            continue
        a = 0.0 if not pts and r[0] < 5 else r[0]
        if pts and a - pts[-1][0] < 10:
            continue
        if any(x[1] == _short(r[1]) for x in pts):
            continue
        pts.append((a, _short(r[1])))
    if pts and pts[0][0] > 0:
        pts[0] = (0.0, pts[0][1])
    if len(pts) > max_n:                      # 太多：平均挑
        keep = [pts[round(i * (len(pts) - 1) / (max_n - 1))] for i in range(max_n)]
        pts = list(dict.fromkeys(keep))
    return pts if len(pts) >= 3 else []


def photo_credits(folders):
    """在素材資料夾找出處檔，整理成「照片：作者（網站）、…」。"""
    seen, lines = set(), []
    for d in folders:
        for name in CREDIT_FILES:
            f = os.path.join(d, name)
            if f in seen or not os.path.exists(f):
                continue
            seen.add(f)
            try:
                if f.lower().endswith(".csv"):
                    with open(f, encoding="utf-8-sig", newline="") as fh:
                        rd = csv.DictReader(fh)
                        who = Counter()
                        for row in rd:
                            k = next((x for x in row if x and ("攝影" in x or "作者" in x or "出處" == x.strip())), None)
                            src = next((row[x] for x in row if x and "來源" in x and row[x]), "")
                            if k and row.get(k):
                                who[(row[k].strip(), src.strip())] += 1
                        if who:
                            sites = sorted({s for (_, s) in who if s})
                            names = "、".join(dict.fromkeys(n for (n, _) in who))
                            lines.append(f"照片：{names}" + (f"（{'、'.join(sites)}）" if sites else ""))
                else:
                    txt = open(f, encoding="utf-8-sig", errors="ignore").read().strip()
                    if txt:
                        lines.append(txt)
            except Exception:
                continue
    return lines


def _plain(s):
    return "".join(ch for ch in s if ch.isalnum())


def key_lines(lyrics):
    """歌裡最重要的句子：一直重複的（副歌），或被別句包含很多次的（像「應無所住而生其心」）。最多 6 句。"""
    plain = [_plain(l) for l in lyrics]
    score = Counter()
    for i, a in enumerate(plain):
        if len(a) < 3:
            continue
        n = sum(1 for j, b in enumerate(plain) if j != i and a in b)
        if n:
            score[lyrics[i]] += n
    out = [s for s, _ in score.most_common()]
    # 最後一句常是全曲重點：沒有重複的歌，用最後一句的第一段
    if not out and lyrics:
        out = [lyrics[-1]]
    return list(dict.fromkeys(out))[:6]


def build_text(p, author="ArchieKUO"):
    rows = lyric_rows(p)
    title = (p.name or "").strip() or "歌詞 MV"
    lyrics = [s for _, s in rows]
    cnt = Counter(lyrics)
    keys = key_lines(lyrics)
    hook = keys[0] if keys else (lyrics[0] if lyrics else "")
    chap = chapters(p, rows)
    song = next((c.path for c in p.clips if c.kind == "audio" and c.path), "")
    folders = list(dict.fromkeys(os.path.dirname(m) for m in (p.media or []) if m))
    credits = photo_credits(folders)
    yt_title = f"{title}｜{_short(hook, 18)}" if hook and _short(hook, 18) != title else title
    if author:
        yt_title += f"｜{author}"
    out = ["【標題】", yt_title, "", "【說明】", f"《{title}》", ""]
    if hook:
        out += [hook, ""]
    if chap:
        out.append("━━━━━━━━━━━━")
        out += [f"{_mmss(t)} {n}" for t, n in chap]
        out += ["━━━━━━━━━━━━", ""]
    out += ["歌詞："] + lyrics + [""]
    if credits:
        out += credits + [""]
    if author:
        out.append(f"影片：{author}（用影音工坊製作）")
    tags = [title] + [_short(s, 12) for s in keys[:6]] + ["歌詞MV", "MV"]
    tags = list(dict.fromkeys(t for t in tags if t))
    out += ["", " ".join("#" + t.replace(" ", "") for t in tags[:8]), "", "【標籤（逗號分開，貼到 YouTube 標籤欄）】",
            ", ".join(tags + ([author] if author else []))]
    if song:
        out += ["", "（歌曲如果是用 AI 做的，上傳時「變造或合成內容」選「是」比較安全。）"]
    return "\n".join(out) + "\n"


def write_extras(p, video_path, author="ArchieKUO", log=None):
    """影片旁邊寫「_YouTube說明.txt」和「_封面.jpg」。回傳寫好的檔案。"""
    base = os.path.splitext(video_path)[0]
    done = []
    txt = base + "_YouTube說明.txt"
    with open(txt, "w", encoding="utf-8-sig") as f:
        f.write(build_text(p, author))
    done.append(txt)
    try:
        from .cover import make_cover
        jpg = base + "_封面.jpg"
        pc = p.copy()
        pc.clips = [c for c in pc.clips if c.kind not in ("text", "card")]     # 封面不要字幕疊在後面
        make_cover(pc, jpg, title=p.name or "", short=720)
        done.append(jpg)
    except Exception as ex:
        if log:
            log(f"封面沒做成（{ex}）")
    return done
