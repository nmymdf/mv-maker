"""產生 AI 智慧濾鏡用的「類別文字向量」data/clip_cats.npz（開發時跑一次，結果放進 repo）。

用 CLIP（Xenova/clip-vit-base-patch32，HuggingFace）的文字模型把每個類別的英文描述變成向量；
App 只需要下載影像模型（約 89MB），拿照片的向量跟這些比，就知道照片是食物、夜景、人像……
用法：python tools/make_clip_cats.py 模型資料夾（裡面要有 text_model_quantized.onnx、tokenizer.json）
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from studio.smartfilter import CATS  # noqa: E402


def main(d):
    import onnxruntime as ort
    from tokenizers import Tokenizer
    tok = Tokenizer.from_file(os.path.join(d, "tokenizer.json"))
    sess = ort.InferenceSession(os.path.join(d, "text_model_quantized.onnx"))
    names, vecs = [], []
    for key, prompts, _f, _a in CATS:
        ids = [tok.encode(p).ids[:77] for p in prompts]
        L = max(len(x) for x in ids)
        arr = np.array([x + [x[-1]] * (L - len(x)) for x in ids], np.int64)   # 補最後一個 token（eos）
        emb = sess.run(None, {"input_ids": arr})[0].astype(np.float32)
        emb /= np.linalg.norm(emb, axis=1, keepdims=True)
        v = emb.mean(0)
        v /= np.linalg.norm(v)
        names.append(key)
        vecs.append(v)
    out = os.path.join(os.path.dirname(__file__), "..", "data", "clip_cats.npz")
    np.savez_compressed(out, names=np.array(names), vecs=np.stack(vecs).astype(np.float16))
    print("寫好", out, len(names), "類")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
