"""下載「爆款」範本示範用的主題照片。
來源：WordPress 官方免費照片庫 (wordpress.org/photos)，全部 CC0（公眾領域，可自由使用、可放進軟體）。
用它公開的 REST API（/wp-json/wp/v2/photos），每個主題抓幾張中尺寸（1024）照片。
在 GitHub Actions 上跑（雲端開發環境連不到外網），結果放到 assets2 分支，看過再挑進 data/demo_photos/。"""
import io
import json
import os
import sys
import urllib.parse
import urllib.request

from PIL import Image

API = "https://wordpress.org/photos/wp-json/wp/v2/photos"
UA = {"User-Agent": "AVStudio-demo-fetch/1.0 (github.com/nmymdf/mv-maker)"}

# 主題代號: (搜尋字, 要幾張)
THEMES = {
    "birthday": ("birthday", 5), "cake": ("cake candles", 3), "xmas": ("christmas", 5),
    "newyear": ("fireworks", 4), "wedding": ("wedding", 5), "couple": ("couple", 5),
    "family": ("family", 5), "kids": ("children playing", 5), "baby": ("baby", 4),
    "grandpa": ("grandmother", 4), "friends": ("friends", 5), "dog": ("dog", 5), "cat": ("cat", 4),
    "food": ("food plate", 5), "cafe": ("coffee cup", 4), "dessert": ("dessert", 3),
    "sport": ("running", 4), "dance": ("dance", 4), "fashion": ("fashion portrait", 5),
    "selfie": ("smiling woman", 5), "man": ("man portrait", 4), "travel": ("travel", 5),
    "mountain": ("mountain", 4), "beach": ("beach", 5), "city": ("city street", 5),
    "night": ("city night", 4), "concert": ("concert", 4), "vintage": ("vintage", 4),
    "flowers": ("flowers", 4), "graduation": ("graduation", 4), "car": ("car", 3),
    "school": ("school", 3), "autumn": ("autumn leaves", 3), "snow": ("snow", 3),
    "temple": ("temple", 3), "market": ("night market", 3), "bike": ("bicycle", 3),
}


def get(url, timeout=60):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()


def main(out):
    os.makedirs(out, exist_ok=True)
    src = []
    total = 0
    sheet = []
    for key, (q, n) in THEMES.items():
        url = API + "?" + urllib.parse.urlencode({"search": q, "per_page": 20, "_embed": 1})
        try:
            items = json.loads(get(url))
        except Exception as ex:
            print("FAIL search", key, ex)
            continue
        got = 0
        for it in items:
            if got >= n:
                break
            try:
                med = it["_embedded"]["wp:featuredmedia"][0]
                sizes = med.get("media_details", {}).get("sizes", {})
                pick = None
                for k in ("1536x1536", "large", "medium_large", "full"):
                    if k in sizes:
                        pick = sizes[k]["source_url"]
                        break
                pick = pick or med["source_url"]
                im = Image.open(io.BytesIO(get(pick))).convert("RGB")
                w, h = im.size
                if min(w, h) < 600:
                    continue
                im.thumbnail((1600, 1600), Image.LANCZOS)
                name = f"h_{key}_{got + 1}"
                im.save(os.path.join(out, name + ".jpg"), quality=86, optimize=True)
                desc = ""
                try:
                    desc = (it.get("content", {}).get("rendered", "") or "").replace("\n", " ")
                    import re
                    desc = re.sub(r"<[^>]+>", "", desc).strip()[:120]
                except Exception:
                    pass
                src.append(f"{name}.jpg\t{it.get('link', '')}\tCC0\t{desc}")
                sheet.append((name, im.copy()))
                got += 1
                total += 1
                print("ok", name, im.size, desc[:60])
            except Exception as ex:
                print("skip", key, ex)
        print(f"== {key}: {got}/{n}")
    with open(os.path.join(out, "來源.txt"), "w", encoding="utf-8") as f:
        f.write("WordPress Photo Directory (wordpress.org/photos)，CC0 公眾領域授權\n")
        f.write("\n".join(src) + "\n")
    # 縮圖總表，方便挑
    if sheet:
        tw, th, cols = 240, 160, 8
        rows = (len(sheet) + cols - 1) // cols
        from PIL import ImageDraw
        cs = Image.new("RGB", (cols * tw, rows * (th + 18)), (20, 20, 20))
        d = ImageDraw.Draw(cs)
        for i, (name, im) in enumerate(sheet):
            t = im.copy()
            t.thumbnail((tw, th))
            x, y = (i % cols) * tw, (i // cols) * (th + 18)
            cs.paste(t, (x + (tw - t.width) // 2, y + (th - t.height) // 2))
            d.text((x + 4, y + th + 2), name, fill=(255, 220, 120))
        cs.save(os.path.join(out, "_總表.jpg"), quality=80)
    print("total", total)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "out")
