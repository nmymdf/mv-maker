"""下載測試 / 做示範影片用的真實素材（Mixkit 免費授權：可以用在影片作品裡；不放進 App 裡散布）。
在 GitHub Actions 跑（雲端開發環境連不到 Mixkit），結果推到 testmedia 分支。"""
import os
import re
import subprocess
import sys
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
VIDEO_PAGES = ["party", "dancing", "travel", "skateboarding", "surfing", "city-at-night", "running", "beach", "family"]
MUSIC_PAGES = ["mood/energetic", "electronic", "tag/sports", "tag/summer"]


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()


def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def main(out):
    os.makedirs(os.path.join(out, "videos"), exist_ok=True)
    os.makedirs(os.path.join(out, "music"), exist_ok=True)
    ff = ffmpeg()
    seen = set()
    for pg in VIDEO_PAGES:
        try:
            html = get(f"https://mixkit.co/free-stock-video/{pg}/").decode("utf-8", "ignore")
        except Exception as ex:
            print("page fail", pg, ex)
            continue
        ids = list(dict.fromkeys(re.findall(r"assets\.mixkit\.co/videos/(\d+)/\1-360\.mp4", html)))[:4]
        for vid in ids:
            if vid in seen:
                continue
            seen.add(vid)
            dst = os.path.join(out, "videos", f"{pg}_{vid}.mp4")
            for q in ("720", "1080", "360"):
                try:
                    data = get(f"https://assets.mixkit.co/videos/{vid}/{vid}-{q}.mp4")
                    tmp = dst + ".src.mp4"
                    open(tmp, "wb").write(data)
                    # 只留前 8 秒、720p、無聲，檔案小
                    subprocess.run([ff, "-y", "-v", "error", "-i", tmp, "-t", "8", "-an", "-vf",
                                    "scale='min(1280,iw)':-2", "-c:v", "libx264", "-crf", "24", "-preset", "veryfast",
                                    dst], check=True)
                    os.remove(tmp)
                    print("video ok", pg, vid, q)
                    break
                except Exception as ex:
                    print("video try fail", vid, q, ex)
    n = 0
    for pg in MUSIC_PAGES:
        try:
            html = get(f"https://mixkit.co/free-stock-music/{pg}/").decode("utf-8", "ignore")
        except Exception as ex:
            print("music page fail", pg, ex)
            continue
        urls = list(dict.fromkeys(re.findall(r"https://assets\.mixkit\.co/music/[^\"'\s<>]+?\.mp3", html)))
        print(pg, "mp3 links", len(urls))
        for u in urls[:3]:
            name = re.sub(r"[^\w\-]", "_", u.split("/")[-1])
            try:
                open(os.path.join(out, "music", name), "wb").write(get(u))
                print("music ok", u)
                n += 1
            except Exception as ex:
                print("music fail", u, ex)
    print("music total", n)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "testmedia")
