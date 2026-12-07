"""專案工具：找回不見的素材、打包專案（帶到別台電腦）、輸出前檢查。"""
import os
import shutil

from .model import Project

_SKIP_KEYS = {"app", "version", "name", "note", "made_by"}


def _is_file_str(s):
    if not isinstance(s, str) or len(s) < 4:
        return False
    p = s.split("#")[0]
    if os.path.splitext(p)[1] == "" or "\n" in p:
        return False
    return os.path.isabs(p) or (("/" in p or "\\" in p or "." in p) and os.path.isfile(p))


def _walk(o, fn, key="", top=True):
    """把 dict/list 裡每個像檔案路徑的字串丟給 fn，傳回換過的新物件（專案檔本身的 path 不算）。"""
    if isinstance(o, dict) and top:
        return {k: (v if k in _SKIP_KEYS or k == "path" else _walk(v, fn, k, False)) for k, v in o.items()}
    if isinstance(o, dict):
        return {k: (v if k in _SKIP_KEYS else _walk(v, fn, k, False)) for k, v in o.items()}
    if isinstance(o, list):
        return [_walk(v, fn, key, False) for v in o]
    if _is_file_str(o):
        return fn(o)
    return o


def all_files(p: Project):
    """專案用到的所有檔案（不重複，照出現順序）。"""
    out = []
    _walk(p.to_dict(), lambda s: (out.append(s.split("#")[0]), s)[1])
    return list(dict.fromkeys(out))


def missing_files(p: Project):
    from .model import _sym_path
    return [f for f in all_files(p) if not os.path.exists(f) and not _sym_path(f)]


def relink(p: Project, folder: str, limit=60000):
    """在 folder（含子資料夾）找同檔名的檔案，換掉找不到的路徑。傳回 (新專案, 找回幾個, 還缺幾個)。"""
    miss = missing_files(p)
    if not miss:
        return p, 0, 0
    want = {os.path.basename(m).lower() for m in miss}
    index, n = {}, 0
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in ("$recycle.bin", "windows")]
        for f in files:
            n += 1
            lf = f.lower()
            if lf in want and lf not in index:
                index[lf] = os.path.join(root, f)
        if n > limit or len(index) == len(want):
            break
    fixed = {}

    def fn(s):
        base, _, w = s.partition("#")
        if os.path.exists(base):
            return s
        hit = index.get(os.path.basename(base).lower())
        if hit:
            fixed[base] = hit
            return hit + (("#" + w) if w else "")
        return s

    d = _walk(p.to_dict(), fn)
    np_ = Project.from_dict(d)
    np_.path = p.path
    return np_, len(fixed), len(miss) - len(fixed)


def pack(p: Project, folder: str, name: str):
    """把專案和用到的檔案複製到 folder/name/（素材放在「素材」子資料夾），傳回專案檔路徑與檔案數。
    App 內附的音效字型不複製（換電腦一樣有）。"""
    from .model import _sym_path
    dest = os.path.join(folder, name)
    media_dir = os.path.join(dest, "素材")
    os.makedirs(media_dir, exist_ok=True)
    mapping, used = {}, set()

    def fn(s):
        base, _, w = s.partition("#")
        if _sym_path(base) or not os.path.exists(base):
            return s
        if base not in mapping:
            fn0 = os.path.basename(base)
            stem, ext = os.path.splitext(fn0)
            k, out = 1, fn0
            while out.lower() in used:
                k += 1
                out = f"{stem}_{k}{ext}"
            used.add(out.lower())
            target = os.path.join(media_dir, out)
            if not (os.path.exists(target) and os.path.getsize(target) == os.path.getsize(base)):
                shutil.copy2(base, target)
            mapping[base] = target
        return mapping[base] + (("#" + w) if w else "")

    d = _walk(p.to_dict(), fn)
    np_ = Project.from_dict(d)
    path = os.path.join(dest, f"{name}.avproj")
    with open(path, "w", encoding="utf-8") as f:
        f.write(np_.to_json(dest))
    return path, len(mapping)


def preflight(p: Project, a=0.0, b=None):
    """輸出前檢查。傳回 (錯誤清單, 提醒清單)。錯誤 = 不能輸出；提醒 = 可以輸出但最好看一下。"""
    errs, warns = [], []
    b = p.duration() if b is None else b
    if b - a <= 0:
        errs.append("時間軸是空的")
        return errs, warns
    miss = missing_files(p)
    if miss:
        errs.append(f"有 {len(miss)} 個檔案找不到（例如 {os.path.basename(miss[0])}）。"
                    "請按「檔案 ▾ → 找回不見的素材…」")
    if getattr(p, "mode", "") == "audio":
        return errs, warns
    vis = [c for c in p.clips if c.kind not in ("audio", "adjust")]
    # 主畫面空白（黑畫面）
    cover = sorted((max(a, c.start), min(b, c.end)) for c in vis
                   if c.start < b and c.end > a)
    t, gaps = a, []
    for s, e in cover:
        if s - t > 0.3:
            gaps.append((t, s))
        t = max(t, e)
    if b - t > 0.3:
        gaps.append((t, b))
    if gaps:
        g = gaps[0]
        warns.append(f"有 {len(gaps)} 段黑畫面（例如 {_mmss(g[0])}～{_mmss(g[1])}）")
    auds = [c for c in p.clips if c.kind in ("audio", "video") and not getattr(c, "mute", False)]
    if not auds:
        warns.append("整支影片沒有聲音")
    else:
        aud_end = max(c.end for c in p.clips if c.kind == "audio") if \
            any(c.kind == "audio" for c in p.clips) else None
        if aud_end is not None and b - aud_end > 3:
            warns.append(f"音樂在 {_mmss(aud_end)} 就結束了，後面 {b - aud_end:.0f} 秒沒有音樂")
    short = [c for c in vis if c.kind in ("photo", "video") and c.dur < 0.15]
    if short:
        warns.append(f"有 {len(short)} 段太短（不到 0.15 秒，看起來像閃一下）")
    return errs, warns


def _mmss(t):
    t = max(0, int(round(t)))
    return f"{t // 60}:{t % 60:02d}"
