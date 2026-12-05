"""下載專業設計字型（全部 SIL OFL 開源授權，可免費商用）到 data/fonts。
GitHub Actions 打包前會跑；本機開發也可以跑：python tools/get_fonts.py"""
import os
import sys
import urllib.request

BASE = "https://raw.githubusercontent.com/google/fonts/main/"
FILES = [
    "ofl/notoseriftc/NotoSerifTC%5Bwght%5D.ttf", "ofl/notosanstc/NotoSansTC%5Bwght%5D.ttf",
    "ofl/lxgwwenkaitc/LXGWWenKaiTC-Regular.ttf", "ofl/lxgwwenkaitc/LXGWWenKaiTC-Bold.ttf",
    "ofl/iansui/Iansui-Regular.ttf", "ofl/huninn/Huninn-Regular.ttf",
    "ofl/lxgwmarkergothic/LXGWMarkerGothic-Regular.ttf",
    "ofl/bebasneue/BebasNeue-Regular.ttf", "ofl/anton/Anton-Regular.ttf", "ofl/cinzel/Cinzel%5Bwght%5D.ttf",
    "ofl/playfairdisplay/PlayfairDisplay%5Bwght%5D.ttf", "ofl/greatvibes/GreatVibes-Regular.ttf",
    "ofl/pacifico/Pacifico-Regular.ttf", "ofl/montserrat/Montserrat%5Bwght%5D.ttf", "ofl/oswald/Oswald%5Bwght%5D.ttf",
]


def main(dst=None):
    dst = dst or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fonts")
    os.makedirs(dst, exist_ok=True)
    for f in FILES:
        name = os.path.basename(f).replace("%5B", "[").replace("%5D", "]")
        out = os.path.join(dst, name)
        if os.path.exists(out) and os.path.getsize(out) > 10000:
            continue
        for attempt in range(3):
            try:
                urllib.request.urlretrieve(BASE + f, out + ".part")
                os.replace(out + ".part", out)
                print("ok", name, os.path.getsize(out))
                break
            except Exception as e:
                print("retry", name, e)
        else:
            print("FAILED", name)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
