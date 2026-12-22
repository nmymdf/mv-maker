"""自動挑片段：看畫面清楚、明亮、穩定、有沒有人臉，避開換場景的地方。"""
from __future__ import annotations

import os
import subprocess
import threading

import cv2
import numpy as np

from .core import Clip, DEFAULT_PHOTO_SEC
from .media import load_image, popen, probe, tool

AW, AH = 320, 180      # 分析用小畫面
SAMPLE_FPS = 2


def _face_detector():
    return _cascade("haarcascade_frontalface_default.xml")


_SMILE = None
_YUNET = None
# OpenCV 的偵測器不能兩個執行緒同時用（會寫壞記憶體，Windows 上整個 App 直接關掉）：全部排隊用
_DET_LOCK = threading.RLock()


class _Locked:
    """包一層：detectMultiScale 一次只讓一個執行緒用。"""

    def __init__(self, det):
        self._det = det

    def detectMultiScale(self, *a, **k):
        with _DET_LOCK:
            return self._det.detectMultiScale(*a, **k)


def _yunet_detect(bgr):
    """YuNet 找臉（設定大小和偵測要一起鎖住）。"""
    with _DET_LOCK:
        _YUNET.setInputSize((bgr.shape[1], bgr.shape[0]))
        return _YUNET.detect(bgr)[1]


def _load_yunet():
    global _YUNET
    with _DET_LOCK:
        if _YUNET is not None:
            return
        got = False
        try:
            from .media import _app_dir
            for d in (os.path.join(_app_dir(), "data"),
                      os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")):
                p = os.path.join(d, "face_yunet.onnx")
                if os.path.exists(p) and hasattr(cv2, "FaceDetectorYN"):
                    buf = np.frombuffer(open(p, "rb").read(), np.uint8)      # 用記憶體載入：中文路徑也可以
                    got = cv2.FaceDetectorYN.create("onnx", buf, np.array([], np.uint8), (320, 320), 0.85, 0.3, 50)
                    break
        except Exception:
            got = False
        _YUNET = got


def detect_faces(rgb):
    """人臉框 [(x, y, w, h), …]（大的在前）。有 YuNet 模型（data/face_yunet.onnx）用它，準很多；否則用 Haar。"""
    _load_yunet()
    if rgb.ndim == 2:
        rgb = cv2.cvtColor(rgb, cv2.COLOR_GRAY2RGB)
    if _YUNET:
        try:
            bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
            fs = _yunet_detect(bgr)
            if fs is None:
                return []
            out = [tuple(int(v) for v in f[:4]) for f in fs if f[2] >= 16 and f[3] >= 16]
            return sorted(out, key=lambda r: -r[2] * r[3])
        except Exception:
            pass
    det = _face_detector()
    if det is None:
        return []
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    fs = det.detectMultiScale(g, 1.15, 5, minSize=(24, 24))
    return sorted([tuple(int(v) for v in r) for r in fs], key=lambda r: -r[2] * r[3])


def detect_eyes(rgb):
    """最大那張臉的兩隻眼睛（畫面像素）：((左邊那隻 x, y), (右邊那隻 x, y))；要 YuNet（data/face_yunet.onnx），沒有或找不到 → None。"""
    detect_faces(rgb[:8, :8] if rgb.ndim == 3 and rgb.shape[0] >= 8 and rgb.shape[1] >= 8 else rgb)   # 確定 YuNet 載入了
    if not _YUNET:
        return None
    try:
        if rgb.ndim == 2:
            rgb = cv2.cvtColor(rgb, cv2.COLOR_GRAY2RGB)
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        fs = _yunet_detect(bgr)
        if fs is None or not len(fs):
            return None
        f = max(fs, key=lambda r: r[2] * r[3])
        if f[2] < 16 or f[3] < 16:
            return None
        a, b = (float(f[4]), float(f[5])), (float(f[6]), float(f[7]))
        return (a, b) if a[0] <= b[0] else (b, a)
    except Exception:
        return None


def face_track(path: str, is_video: bool, t0: float = 0.0, t1: float | None = None, fps: float = 8.0,
               cancelled=lambda: False) -> list:
    """找出照片／影片每個時間點的人臉（給人臉馬賽克用）：[[來源秒, [[左, 上, 寬, 高], …]], …]，0~1 比例。
    影片在 t0~t1 每秒 fps 張（640 寬，小臉也找得到）；照片只有一筆（秒數 0）。"""
    def boxes(rgb):
        h, w = rgb.shape[:2]
        return [[round(x / w, 4), round(y / h, 4), round(bw / w, 4), round(bh / h, 4)] for (x, y, bw, bh) in detect_faces(rgb)[:12]]
    detect_faces(np.zeros((8, 8, 3), np.uint8))
    if _YUNET:                                  # 打馬賽克寧可多蓋：低頭、側一點的臉也要找到（0.85 → 0.72）
        try:
            _YUNET.setScoreThreshold(0.72)
        except Exception:
            pass
    try:
        return _face_track(path, is_video, t0, t1, fps, cancelled, boxes)
    finally:
        if _YUNET:
            try:
                _YUNET.setScoreThreshold(0.85)
            except Exception:
                pass


def _face_track(path, is_video, t0, t1, fps, cancelled, boxes):
    if not is_video:
        from PIL import Image, ImageOps
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((1000, 1000))
            return [[0.0, boxes(np.asarray(im))]]
    info = probe(path)
    w, h = info["width"] or 16, info["height"] or 9
    aw = 640 if w >= h else max(2, int(640 * w / h) // 2 * 2)
    ah = max(2, int(aw * h / w) // 2 * 2)
    t1 = info["duration"] if t1 is None else t1
    dur = max(0.1, t1 - t0 + 0.3)
    proc = popen([tool("ffmpeg"), "-v", "error", "-ss", f"{max(0.0, t0 - 0.15):.3f}", "-t", f"{dur:.3f}", "-i", path, "-an",
                  "-vf", f"fps={fps},scale={aw}:{ah}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    out, k, n = [], 0, aw * ah * 3
    try:
        while not cancelled():
            buf = proc.stdout.read(n)
            if len(buf) < n:
                break
            out.append([round(max(0.0, t0 - 0.15) + k / fps, 3), boxes(np.frombuffer(buf, np.uint8).reshape(ah, aw, 3))])
            k += 1
    finally:
        try:
            proc.kill()
            proc.wait()
        except Exception:
            pass
    return out


def smile_detector():
    global _SMILE
    if _SMILE is None:
        _SMILE = _cascade("haarcascade_smile.xml") or False
    return _SMILE or None


def _cascade(fname):
    if not hasattr(cv2, "CascadeClassifier"):   # 有些 OpenCV 版本沒有人臉辨識：就不算人臉分數
        return None
    names = [fname]
    dirs = []
    try:
        dirs.append(cv2.data.haarcascades)
    except Exception:
        pass
    from .media import _app_dir
    dirs += [os.path.join(_app_dir(), "data"), _app_dir()]
    for d in dirs:
        p = os.path.join(d, names[0])
        if os.path.exists(p):
            try:
                det = cv2.CascadeClassifier(p)
            except Exception:
                return None
            if not det.empty():
                return _Locked(det)
            # Windows：OpenCV 讀不了中文路徑（例如解壓到「影音工坊」資料夾），複製到英文路徑再讀
            import shutil
            import tempfile
            for tmpd in (tempfile.gettempdir(), os.environ.get("PUBLIC", ""), os.environ.get("ProgramData", "")):
                if not tmpd:
                    continue
                try:
                    q = os.path.join(tmpd, "avstudio_" + names[0])
                    shutil.copyfile(p, q)
                    det = cv2.CascadeClassifier(q)
                    if not det.empty():
                        return _Locked(det)
                except Exception:
                    continue
    return None


_FACE = None


def faces(gray) -> int:
    global _FACE
    if _FACE is None:
        _FACE = _face_detector() or False
    if not _FACE:
        return 0
    try:
        found = _FACE.detectMultiScale(gray, 1.15, 5, minSize=(18, 18))
    except Exception:
        return 0
    return len(found)


def _quality(gray) -> tuple[float, float]:
    sharp = cv2.Laplacian(gray, cv2.CV_64F).var()
    bright = float(gray.mean())
    return sharp, bright


MOTION_FPS = 6          # 看晃動用的取樣（手震是很快的抖動，每秒 2 張看不出來）
_DETAIL_CACHE: dict = {}


def _global_shift(a, b, win=None):
    """兩張小畫面（float32 灰階）整體移動了多少（像素）。
    只有「整張畫面一起移」才算鏡頭移動：對齊後差異要明顯變小，不然是畫面裡的人在動（跳舞、跑步），回傳 (0, 0)。
    畫面完全不同（換場景）回傳 None。"""
    try:
        (dx, dy), resp = cv2.phaseCorrelate(a * win, b * win) if win is not None else cv2.phaseCorrelate(a, b)
    except Exception:
        return None
    if resp < 0.04:
        return None
    if abs(dx) + abs(dy) < 0.6:
        return float(dx), float(dy)
    h, w = a.shape
    my, mx = max(2, h // 8), max(2, w // 8)
    m = np.float32([[1, 0, dx], [0, 1, dy]])
    al = cv2.warpAffine(a, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    raw = float(np.mean(np.abs(b[my:-my, mx:-mx] - a[my:-my, mx:-mx])))
    ali = float(np.mean(np.abs(b[my:-my, mx:-mx] - al[my:-my, mx:-mx])))
    if raw < 1e-3 or ali > raw * 0.7:
        return 0.0, 0.0
    return float(dx), float(dy)


def analyze_detail(path: str, cancelled=lambda: False, progress=None) -> dict:
    """詳細分析一支影片（每 0.5 秒一筆）：清楚度、亮度、手震（鏡頭抖動）、畫面動態、人臉數、聲音大小、換場景。
    手震 = 鏡頭整體移動扣掉平順的運鏡（慢慢平移不算晃）。結果記在記憶體，同一個檔案不重算。"""
    try:
        st = os.stat(path)
        key = (os.path.abspath(path), st.st_mtime, st.st_size)
    except OSError:
        key = None
    if key and key in _DETAIL_CACHE:
        return _DETAIL_CACHE[key]
    info = probe(path)
    dur = info["duration"]
    w, h = info["width"] or 16, info["height"] or 9
    if w >= h:
        aw, ah = AW, max(2, int(AW * h / w) // 2 * 2)
    else:
        ah, aw = AW, max(2, int(AW * w / h) // 2 * 2)
    proc = popen([tool("ffmpeg"), "-v", "error", "-i", path, "-an",
                  "-vf", f"fps={MOTION_FPS},scale={aw}:{ah}", "-pix_fmt", "gray",
                  "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n = aw * ah
    per = max(1, MOTION_FPS // SAMPLE_FPS)
    frames_sharp, frames_shift, frames_diff = [], [], []
    samples, cuts = [], []
    prev, prevf, prev_hist = None, None, None
    win = None
    k = 0
    try:
        while True:
            if cancelled():
                break
            buf = proc.stdout.read(n)
            if len(buf) < n:
                break
            g = np.frombuffer(buf, np.uint8).reshape(ah, aw)
            gf = g.astype(np.float32)
            if win is None:
                win = cv2.createHanningWindow((aw, ah), cv2.CV_32F)
            frames_sharp.append(cv2.Laplacian(g, cv2.CV_64F).var())
            if prevf is not None:
                frames_shift.append(_global_shift(prevf, gf, win))
                frames_diff.append(float(np.mean(cv2.absdiff(g, prev))))
            else:
                frames_shift.append((0.0, 0.0))
                frames_diff.append(0.0)
            if k % per == 0:
                t = k / MOTION_FPS
                hist = cv2.calcHist([g], [0], None, [32], [0, 256])
                cv2.normalize(hist, hist)
                if prev_hist is not None and cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA) > 0.45:
                    cuts.append(t)
                nf = faces(g) if (k // per) % 2 == 0 else (samples[-1][4] if samples else 0)
                samples.append([t, 0.0, float(g.mean()), 0.0, nf, 0.0, 0.0])
                prev_hist = hist
            prev, prevf = g, gf
            k += 1
            if progress and dur and k % 30 == 0:
                progress(min(1.0, k / MOTION_FPS / dur))
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()
    # 手震：每格的整體移動扣掉前後約 1 秒的平均（平順運鏡），剩下的抖動大小
    sh = np.array([(s if s is not None else (np.nan, np.nan)) for s in frames_shift], np.float64).reshape(-1, 2)
    jit = np.zeros(len(sh))
    if len(sh) >= 3:
        good = ~np.isnan(sh[:, 0])
        v = np.where(good[:, None], sh, 0.0)
        kk = MOTION_FPS
        ker = np.ones(kk) / kk
        cnt = np.convolve(good.astype(float), ker, "same") + 1e-6
        smx = np.convolve(v[:, 0], ker, "same") / cnt
        smy = np.convolve(v[:, 1], ker, "same") / cnt
        jit = np.hypot(v[:, 0] - smx, v[:, 1] - smy) * good
        jit = jit * (320.0 / max(aw, ah))
    sharp = np.array(frames_sharp, np.float64)
    diff = np.array(frames_diff, np.float64)
    for i, s in enumerate(samples):
        a, b = i * per, min(len(sharp), i * per + per)
        if b <= a:
            continue
        s[1] = float(np.median(sharp[a:b]))
        s[3] = float(np.mean(jit[a:b]))
        s[5] = float(np.mean(diff[a:b]))
    # 聲音大小（笑聲、歡呼、音樂高潮）：每 0.5 秒的音量，0~1
    if info.get("has_audio") and samples and not cancelled():
        try:
            from studio.audio import load_pcm
            pcm = load_pcm(path, 8000, True)
            seg = int(8000 / SAMPLE_FPS)
            loud = np.array([float(np.sqrt(np.mean(pcm[i * seg:(i + 1) * seg] ** 2) + 1e-12))
                             for i in range(len(samples))])
            if loud.size and loud.max() > 1e-4:
                loud = loud / (np.percentile(loud, 95) + 1e-9)
                for s, l in zip(samples, loud):
                    s[6] = float(min(1.5, l))
        except Exception:
            pass
    sh_ref = float(np.percentile(sharp, 75)) if len(sharp) else 1.0
    d = {"samples": samples, "cuts": cuts, "dur": dur, "sharp_ref": max(1e-6, sh_ref),
         "has_audio": bool(info.get("has_audio"))}
    if key and not cancelled():
        if len(_DETAIL_CACHE) > 64:
            _DETAIL_CACHE.clear()
        _DETAIL_CACHE[key] = d
    return d


SHAKE_BAD = 3.0          # 抖動超過這個（320 寬的小畫面，平均像素）= 明顯手震
BLUR_REL = 0.33          # 清楚度不到這支影片平常的 1/3 = 糊掉（失焦、甩鏡）
DARK = 28


def sample_score(s, sharp_ref) -> float:
    t, sharp, bright, jit, nf, diff, loud = s
    rel = min(1.2, sharp / sharp_ref)
    sc = 0.0
    sc += min(1.0, sharp / 150.0) * 1.2 + min(1.0, rel) * 0.8          # 清楚（本身清楚 + 比這支影片平常清楚）
    sc += 1.0 - min(1.0, abs(bright - 125) / 100.0)                     # 亮度適中
    if bright < 35 or bright > 235:
        sc -= 2.0                                                       # 太暗 / 過曝
    sc -= min(2.2, max(0.0, jit - 0.8) / 1.2)                           # 手震（平順運鏡不扣）
    if rel < BLUR_REL:
        sc -= 1.0                                                       # 糊掉
    sc += min(2, nf) * 0.9                                              # 有人臉
    sc += 0.45 * min(1.0, max(0.0, diff - 2.0) / 10.0)                  # 有動作（不是完全靜止）
    sc -= 0.6 * max(0.0, diff - 40.0) / 20.0                            # 畫面亂閃
    sc += 0.6 * min(1.0, loud)                                          # 熱鬧（笑聲、歡呼）
    return sc


def analyze_video(path: str, cancelled=lambda: False, progress=None):
    """回傳每個取樣點 [(秒, 分數)] 與換場景的秒數。
    分數看：清楚、亮度、手震（扣掉平順運鏡）、糊掉、人臉、有動作、熱鬧的聲音。"""
    d = analyze_detail(path, cancelled, progress)
    scored = [(s[0], sample_score(s, d["sharp_ref"])) for s in d["samples"]]
    return scored, d["cuts"], d["dur"]


def bad_ranges(path: str, t0: float = 0.0, t1: float | None = None, min_len: float = 0.8,
               cancelled=lambda: False, progress=None, detail=None) -> list[tuple[float, float, str]]:
    """找出影片裡「晃動 / 糊掉 / 太暗」的段落 → [(開始秒, 結束秒, 原因)]（來源時間，在 t0~t1 範圍內）。"""
    d = detail or analyze_detail(path, cancelled, progress)
    ss = d["samples"]
    if not ss:
        return []
    step = 1.0 / SAMPLE_FPS
    t1 = d["dur"] if t1 is None else t1
    med_b = float(np.median([s[2] for s in ss]))
    why = []
    for s in ss:
        t, sharp, bright, jit, nf, diff, loud = s
        r = ""
        if jit >= SHAKE_BAD:
            r = "晃動"
        elif sharp / d["sharp_ref"] < BLUR_REL and sharp < 120:
            r = "模糊"
        elif bright < 6 or (bright < DARK and bright < med_b * 0.45):     # 整支都暗（夜景、派對）不算
            r = "太暗"
        why.append(r)
    # 單獨一格好的夾在壞的中間也算壞（避免切得太碎）；單獨一格壞的不算
    for i in range(1, len(why) - 1):
        if not why[i] and why[i - 1] and why[i + 1]:
            why[i] = why[i - 1]
    out = []
    i = 0
    while i < len(why):
        if not why[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(why) and why[j + 1]:
            j += 1
        a, b = ss[i][0], ss[j][0] + step
        if b - a >= min_len:
            a, b = max(a, t0), min(b, t1, d["dur"])
            if b - a >= min_len:
                from collections import Counter
                out.append((round(a, 2), round(b, 2), Counter(why[i:j + 1]).most_common(1)[0][0]))
        i = j + 1
    return out


def pick_segments(scored, cuts, dur, seg_len: float, count: int):
    """挑 count 段分數最高、互不重疊、不跨換場景的片段。"""
    if not scored or dur <= 0:
        return []
    seg_len = min(seg_len, dur)
    step = 1.0 / SAMPLE_FPS
    win = max(1, int(seg_len * SAMPLE_FPS))
    vals = np.array([s for _, s in scored])
    cands = []
    for i in range(0, max(1, len(vals) - win + 1)):
        t0 = i * step
        t1 = t0 + seg_len
        if t1 > dur + 0.01:
            break
        if any(t0 + 0.3 < c < t1 - 0.3 for c in cuts):
            continue
        cands.append((float(vals[i:i + win].mean()), t0))
    cands.sort(reverse=True)
    chosen = []
    for score, t0 in cands:
        if score < 0.6 and chosen:
            break
        if all(abs(t0 - c) >= seg_len + 1.0 for _, c in chosen):
            chosen.append((score, t0))
        if len(chosen) >= count:
            break
    chosen.sort(key=lambda x: x[1])
    return [(t0, min(dur, t0 + seg_len), sc) for sc, t0 in chosen]


def _dhash(img) -> int:
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    g = cv2.resize(g, (9, 8), interpolation=cv2.INTER_AREA)
    bits = (g[:, 1:] > g[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def photo_score(path: str):
    img = load_image(path, 640)
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    sharp, bright = _quality(g)
    s = min(1.0, sharp / 150.0) * 2 + 1.0 - min(1.0, abs(bright - 125) / 100.0)
    s += min(2, faces(cv2.resize(g, (AW, int(AW * g.shape[0] / g.shape[1]))))) * 0.9
    return s, _dhash(img)


def auto_pick(clips: list[Clip], song_len: float, seg_len: float = 5.0,
              progress=None, cancelled=lambda: False, log=None) -> list[Clip]:
    """把素材表重新整理成建議的片段清單（照片去重複、影片挑好片段）。"""
    photos = [c for c in clips if c.kind == "photo"]
    # 每個原始影片只分析一次（同一個檔案可能已被切成多段）
    vids, seen = [], set()
    for c in clips:
        if c.kind == "video" and c.path not in seen:
            seen.add(c.path)
            vids.append(c)
    starred_paths = {c.path for c in clips if c.star}

    total_steps = len(photos) + len(vids) * 10 or 1
    done = 0

    def step(n=1):
        nonlocal done
        done += n
        if progress:
            progress(min(1.0, done / total_steps))

    # 照片：去掉幾乎一樣的，只留分數最高的
    kept_photos = []
    hashes = []
    for c in photos:
        if cancelled():
            return clips
        try:
            s, hsh = photo_score(c.path)
        except Exception:
            step()
            continue
        dup = None
        for i, (h2, s2, _) in enumerate(hashes):
            if bin(hsh ^ h2).count("1") <= 6:
                dup = i
                break
        if dup is None:
            hashes.append((hsh, s, c))
        elif s > hashes[dup][1]:
            hashes[dup] = (hsh, s, c)
        step()
    kept_photos = [c for _, s, c in hashes if s > 0.3 or c.star]
    keep_set = {id(c) for c in kept_photos}
    kept_photos = [c for c in photos if id(c) in keep_set]

    # 影片需要多少秒
    photo_time = sum(c.seconds or DEFAULT_PHOTO_SEC for c in kept_photos)
    need = max(0.0, (song_len or 0) - photo_time) if song_len else None

    analyses = []
    for c in vids:
        if cancelled():
            return clips
        if log:
            log(f"分析影片：{os.path.basename(c.path)}")
        base = done
        scored, cuts, dur = analyze_video(
            c.path, cancelled,
            lambda f: progress and progress(min(1.0, (base + f * 10) / total_steps)))
        analyses.append((c, scored, cuts, dur))
        step(10)

    total_vid = sum(a[3] for a in analyses) or 1
    picked: list[Clip] = []
    for c, scored, cuts, dur in analyses:
        if need is None:
            count = max(1, int(dur // 30) + 1)
        else:
            count = max(1, round(need * dur / total_vid / seg_len))
        count = min(count, max(1, int(dur // seg_len)))
        segs = pick_segments(scored, cuts, dur, seg_len, count)
        if not segs and dur > 0:
            segs = [(0.0, min(dur, seg_len), 0)]
        for t0, t1, _ in segs:
            picked.append(Clip(c.path, "video", round(t0, 1), round(t1, 1), None,
                               star=c.path in starred_paths, keep_audio=c.keep_audio))

    # 依檔案原本順序（通常是拍攝順序）合併照片和影片片段
    order = {}
    for i, c in enumerate(clips):
        order.setdefault(c.path, i)
    merged = kept_photos + picked
    merged.sort(key=lambda c: (order.get(c.path, 0), c.start or 0))
    if progress:
        progress(1.0)
    return merged
