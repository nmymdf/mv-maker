"""下載示範用的真實照片（Pexels，免費可商用、不用標示來源；只當左邊效果示範的底圖）。
在 GitHub Actions 上跑（雲端開發環境連不到 Pexels），結果放 data/demo_photos/。"""
import io
import os
import sys
import urllib.request

from PIL import Image

PHOTOS = {
    # 檔名: Pexels 照片編號
    "p_woman_forest": 1816225, "p_man_sunset": 1970020, "p_woman_curly": 1848565, "p_woman_smile": 1068207,
    "p_woman_park": 1764564, "p_two_women": 1670952, "p_hiker_sunrise": 11588968, "p_beach_feet": 3050596,
    "l_lake_sunrise": 2437296, "l_moraine": 4555893, "l_alpine": 2918595, "l_blossom_lake": 3380604,
    "l_palm_sunset": 2016068, "l_tropical": 1867660, "c_prague_night": 3079712, "c_seoul_neon": 2128042,
    "f_pizza": 6223229, "f_dish": 6605784,
    # v3.2 爆款示範：家人、畢業、狗
    "p_family_1": 36731559, "p_family_2": 36731557, "p_family_3": 36731497, "p_family_4": 36731532,
    "p_graduation_1": 38395597, "p_graduation_2": 32067327, "p_graduation_3": 32787072, "p_graduation_4": 34787376,
    "h_dog_9": 2836734,
    # v3.3 候選人像（看過再挑）
    "x_1055691": 1055691,
    "x_5821482": 5821482,
    "x_2380795": 2380795,
    "x_2836486": 2836486,
    "x_916361": 916361,
    "x_1187822": 1187822,
    "x_2422287": 2422287,
    "x_27101021": 27101021,
    "x_1580273": 1580273,
    "x_1072036": 1072036,
    "x_16243972": 16243972,
    "x_1622817": 1622817,
    "x_1727015": 1727015,
    "x_3310695": 3310695,
    "x_3496542": 3496542,
    "x_1553783": 1553783,
    "x_1486064": 1486064,
    "x_4380970": 4380970,
    "x_2884572": 2884572,
    "x_6372640": 6372640,
    "x_3277188": 3277188,
    "x_1004642": 1004642,
    "x_944002": 944002,
    "x_1496647": 1496647,
}


def main(out):
    os.makedirs(out, exist_ok=True)
    ok = 0
    for name, pid in PHOTOS.items():
        url = f"https://images.pexels.com/photos/{pid}/pexels-photo-{pid}.jpeg?auto=compress&cs=tinysrgb&w=1600"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 AVStudio"})
            data = urllib.request.urlopen(req, timeout=60).read()
            im = Image.open(io.BytesIO(data)).convert("RGB")
            im.thumbnail((1600, 1600), Image.LANCZOS)
            im.save(os.path.join(out, name + ".jpg"), quality=86, optimize=True)
            print("ok", name, im.size)
            ok += 1
        except Exception as ex:
            print("FAIL", name, pid, ex)
    print(f"{ok}/{len(PHOTOS)}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/demo_photos")
