"""F150：下載素材區縮圖用的漂亮照片（橫式、風景旅行人物），CC0。
來源：WordPress 官方免費照片庫 (wordpress.org/photos) 公開 REST API。在 GitHub Actions 上跑，結果放 assets3 分支，人工挑過再放進 data/demo_photos/。"""
import io
import json
import os
import sys
import urllib.parse
import urllib.request

from PIL import Image, ImageDraw, ImageOps

API = "https://wordpress.org/photos/wp-json/wp/v2/photos"
UA = {"User-Agent": "AVStudio-demo-fetch/1.0 (github.com/nmymdf/mv-maker)"}
THEMES = ["lavender field", "sunset beach", "waterfall", "hot air balloon", "northern lights", "milky way", "snow mountain",
          "tropical island", "tulips", "cherry blossom", "desert dunes", "neon lights", "skyline", "butterfly", "horse",
          "tiger", "surfer", "coral reef", "eiffel tower", "venice", "santorini", "lighthouse", "foggy forest", "autumn road",
          "fruits", "colorful houses", "dancer", "bicycle", "bridge night", "sports car", "parrot", "lake reflection",
          "japan temple", "lanterns", "train", "castle", "sunflower", "peacock", "canyon", "city sunset"]
PER = 6


def get(url, timeout=60):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()


def main(out):
    os.makedirs(out, exist_ok=True)
    src, sheet, seen = [], [], set()
    for q in THEMES:
        key = q.replace(" ", "")
        try:
            items = json.loads(get(API + "?" + urllib.parse.urlencode({"search": q, "per_page": 40, "_embed": 1})))
        except Exception as ex:
            print("FAIL search", q, ex)
            continue
        got = 0
        for it in items:
            if got >= PER:
                break
            if it.get("link") in seen:
                continue
            try:
                med = it["_embedded"]["wp:featuredmedia"][0]
                det = med.get("media_details", {})
                if det.get("width", 0) < det.get("height", 1) * 1.25:      # 只要橫式
                    continue
                sizes = det.get("sizes", {})
                url = next((sizes[k]["source_url"] for k in ("large", "1536x1536", "medium_large") if k in sizes), med["source_url"])
                im = ImageOps.exif_transpose(Image.open(io.BytesIO(get(url)))).convert("RGB")
                if im.width < 900 or im.width < im.height * 1.25:
                    continue
                im.thumbnail((960, 960), Image.LANCZOS)
                name = f"n_{key}_{got + 1}"
                im.save(os.path.join(out, name + ".jpg"), quality=84, optimize=True)
                src.append(f"{name}.jpg\t{it.get('link', '')}\tCC0")
                seen.add(it.get("link"))
                sheet.append((name, im.resize((240, 135))))
                got += 1
            except Exception as ex:
                print("skip", q, ex)
        print(q, got, flush=True)
    with open(os.path.join(out, "sources.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(src))
    cols = 8
    im = Image.new("RGB", (cols * 245, (len(sheet) // cols + 1) * 155))
    d = ImageDraw.Draw(im)
    for i, (n, t) in enumerate(sheet):
        x, y = i % cols * 245, i // cols * 155
        im.paste(t, (x, y))
        d.text((x, y + 137), n, fill="white")
    im.save(os.path.join(out, "sheet.jpg"), quality=85)


if __name__ == "__main__":
    main(sys.argv[1])
