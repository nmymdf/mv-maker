"""AI 智慧濾鏡（v5.9）：AI 先看懂照片內容（食物、夜景、人像、風景、海邊、雪景……），再自動挑適合的濾鏡。

用 CLIP 影像模型（Xenova/clip-vit-base-patch32 量化版，約 89MB，第一次用時從 HuggingFace 下載）把照片變成向量，
跟 data/clip_cats.npz 裡每個類別的「文字向量」比（tools/make_clip_cats.py 事先算好），最像的類別就是照片內容。
不夠確定（分數太接近）的照片不動。濾鏡強度預設 0.55，看起來自然；影片看中間那一格。
"""
import os
import threading

import numpy as np

MODEL_URL = "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main/onnx/vision_model_quantized.onnx"
MODEL_FILE = "clip_b32_vision_q.onnx"
MODEL_SIZE = 89_000_000
AMOUNT = 0.55
MIN_PROB = 0.30          # 最像的類別機率要超過這個
MIN_GAP = 0.06           # 而且要比第二名高這麼多才算確定

# (類別, 英文描述（CLIP 看得懂）, 濾鏡, 強度倍率)
CATS = [
    ("美食", ["a photo of delicious food on a plate", "a photo of a meal at a restaurant", "a close-up photo of a dish"], "美食", 1.0),
    ("甜點", ["a photo of a dessert, cake or ice cream", "a photo of sweet pastries"], "甜點", 1.0),
    ("咖啡", ["a photo of a cup of coffee or tea", "a photo of a latte in a cafe"], "咖啡", 1.0),
    ("夜景", ["a photo of a city at night with lights", "a night street with neon lights", "a night view of buildings"], "夜景", 1.0),
    ("夕陽", ["a photo of a sunset", "a photo of a sunrise sky", "golden hour light over the horizon"], "黃金時刻", 0.9),
    ("雪景", ["a photo of snow and a winter landscape", "a snowy mountain", "people playing in the snow"], "雪景", 1.0),
    ("海邊", ["a photo of a beach and the sea", "a photo of the ocean and blue water", "a tropical island beach"], "海洋", 0.9),
    ("山景", ["a photo of mountains and a valley", "a scenic landscape with hills and sky", "a mountain lake landscape"], "藍天", 0.8),
    ("森林", ["a photo of a forest with green trees", "a garden with green plants", "a green park"], "綠意", 0.9),
    ("花", ["a close-up photo of flowers", "a field of blooming flowers", "cherry blossoms"], "日系清新", 0.9),
    ("秋天", ["a photo of autumn leaves", "red and yellow fall foliage"], "金秋", 1.0),
    ("人像", ["a portrait photo of a person", "a close-up photo of a face", "a selfie photo"], "柔光人像", 0.8),
    ("合照", ["a group photo of family or friends", "people smiling together for a photo"], "暖陽", 0.7),
    ("孩子", ["a photo of a baby", "a photo of a young child playing"], "日系清新", 0.8),
    ("寵物", ["a photo of a dog", "a photo of a cat", "a cute pet"], "暖陽", 0.8),
    ("城市", ["a photo of a city street in daytime", "tall buildings in a downtown street"], "電影感", 0.7),
    ("古蹟", ["a photo of a temple or a buddha statue", "an old historic building", "a traditional shrine"], "電影感", 0.8),
    ("星空", ["a photo of the starry night sky", "the milky way over mountains", "the northern lights aurora in the sky"], "午夜藍", 0.7),
    ("熱氣球", ["hot air balloons flying in the sky"], "暖陽", 0.7),
    ("室內", ["a photo taken indoors in a room", "a living room or a restaurant interior"], "暖陽", 0.6),
    ("黑白", ["a black and white photo", "an old monochrome photograph"], "", 0.0),     # 已經是黑白：不動
]
FILTER_OF = {k: (f, a) for k, _p, f, a in CATS}

_LOCK = threading.Lock()
_STATE = {}
_CACHE = {}


def cats_file():
    from .ai_local import data_file
    return data_file("clip_cats.npz")


def ready() -> bool:
    """類別向量在不在（模型第一次用時才下載）。"""
    return bool(cats_file())


def has_model() -> bool:
    from .ai_local import has_model as _h
    return _h("clip")


def model_path(progress=None):
    from . import ai_local
    return ai_local.model_path("clip", progress)


def _load(progress=None):
    with _LOCK:
        if "sess" not in _STATE:
            from .ai_local import _Session
            z = np.load(cats_file())
            _STATE["names"] = [str(x) for x in z["names"]]
            _STATE["vecs"] = z["vecs"].astype(np.float32)
            _STATE["sess"] = _Session(model_path(progress))
    return _STATE


_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], np.float32)
_STD = np.array([0.26862954, 0.26130258, 0.27577711], np.float32)


def _prep(rgb):
    """CLIP 的前處理：短邊縮到 224（bicubic）、中間裁 224×224、正規化。"""
    import cv2
    h, w = rgb.shape[:2]
    s = 224 / min(h, w)
    im = cv2.resize(rgb, (max(224, round(w * s)), max(224, round(h * s))), interpolation=cv2.INTER_CUBIC)
    y0, x0 = (im.shape[0] - 224) // 2, (im.shape[1] - 224) // 2
    im = im[y0:y0 + 224, x0:x0 + 224].astype(np.float32) / 255.0
    im = (im - _MEAN) / _STD
    return im.transpose(2, 0, 1)[None]


def classify_rgb(rgb, progress=None):
    """回傳 [(類別, 機率)]（高到低）。"""
    st = _load(progress)
    emb = st["sess"].run(None, {"pixel_values": _prep(rgb)})[0][0].astype(np.float32)
    emb /= np.linalg.norm(emb) + 1e-8
    logits = 100.0 * st["vecs"] @ emb
    p = np.exp(logits - logits.max())
    p /= p.sum()
    order = np.argsort(-p)
    return [(st["names"][i], float(p[i])) for i in order]


def media_rgb(path, t=None):
    """照片：整張；影片：中間那一格（或指定秒數）。回傳 RGB（短邊約 336）。"""
    import cv2
    from mvmaker.core import IMAGE_EXT
    if os.path.splitext(path)[1].lower() in IMAGE_EXT:
        from mvmaker.media import load_image
        try:
            im = load_image(path, 800)
        except Exception:
            return None
    else:
        from mvmaker.media import probe, video_frame
        d = probe(path).get("duration") or 0
        im = video_frame(path, t if t is not None else d / 2, 800)
        if im is None:
            return None
    h, w = im.shape[:2]
    s = 336 / max(1, min(h, w))
    if s < 1:
        im = cv2.resize(im, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(im[:, :, :3])


def classify(path, t=None, progress=None):
    """(類別, 機率, 第二名機率)。看不懂回傳 (None, 0, 0)。有快取。"""
    try:
        key = (path, os.path.getmtime(path), t)
    except OSError:
        return None, 0.0, 0.0
    if key in _CACHE:
        return _CACHE[key]
    rgb = media_rgb(path, t)
    if rgb is None:
        return None, 0.0, 0.0
    r = classify_rgb(rgb, progress)
    out = (r[0][0], r[0][1], r[1][1] if len(r) > 1 else 0.0)
    _CACHE[key] = out
    return out


# 依內容分段、找照片用的大類（把上面的細類合起來，比較不會分錯）
GROUPS = {"人物": ["人像", "合照", "孩子"], "風景": ["山景", "海邊", "森林", "花", "秋天", "雪景", "夕陽", "星空", "熱氣球"],
          "城市與古蹟": ["城市", "夜景", "古蹟"], "美食": ["美食", "甜點", "咖啡"], "寵物": ["寵物"], "其他": ["室內", "黑白"]}
GROUP_MIN = 0.42
FACE_MIN = 0.11          # 最大的臉佔畫面高度多少以上算「人物」照
_TOPIC = {}


def _face_h(rgb) -> float:
    try:
        from mvmaker.autopick import detect_faces
        return max([b[3] for b in detect_faces(rgb)], default=0) / max(1, rgb.shape[0])
    except Exception:
        return 0.0


def topic(path, t=None, progress=None) -> str:
    """照片／影片屬於哪一大類（同一類的機率加起來，最高的要過 GROUP_MIN，不然算「其他」）。"""
    try:
        key = (path, os.path.getmtime(path), t)
    except OSError:
        return "其他"
    if key not in _TOPIC:
        rgb = media_rgb(path, t)
        if rgb is None:
            return "其他"
        p = dict(classify_rgb(rgb, progress))
        g = {name: sum(p.get(c, 0.0) for c in cs) for name, cs in GROUPS.items()}
        best = max(g, key=g.get)
        out = best if g[best] >= GROUP_MIN else "其他"
        if out not in ("人物", "寵物") and not (out == "美食" and g[best] > 0.8) and _face_h(rgb) >= FACE_MIN:
            out = "人物"                   # CLIP 對「人」比較沒把握：畫面裡有明顯的臉就是人物
        _TOPIC[key] = out
    return _TOPIC[key]


def pick(path, t=None, progress=None):
    """這張照片要用哪個濾鏡：(濾鏡, 強度, 類別)；不夠確定或不適合加濾鏡 → (None, 0, 類別)。"""
    cat, p1, p2 = classify(path, t, progress)
    if not cat or p1 < MIN_PROB or p1 - p2 < MIN_GAP:
        return None, 0.0, cat
    f, a = FILTER_OF.get(cat, ("", 0))
    if not f or a <= 0:
        return None, 0.0, cat
    return f, round(AMOUNT * a, 2), cat
