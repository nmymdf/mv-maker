"""Claude 在對話裡幫爸爸做影片用的工具（不需要開視窗）。

用法：
    python tools/claude_build.py <素材資料夾> [--template 範本名稱 | --style 風格] [--length 跟歌一樣長|約 1 分鐘|約 30 秒]
                                 [--title 標題] [--ratio 16:9|9:16|1:1] [--lyrics auto|none] [--out 檔名.avproj]

做的事和 App 的「★ 自動成片」完全一樣（同一套程式）：
看素材（清晰度、人臉、笑臉、時間、色調）→ 看音樂（節拍、強拍、副歌）→ 挑範本 → 排好 → 副歌放精華 → 統一色調 → 跨天章節 → 音效。
結果存成 <資料夾>/Claude做的_日期時間.avproj（路徑全部用 "./相對路徑"），爸爸用「檔案 → 開啟 Claude 做的專案」打開修改、輸出。
只讀寫這個資料夾（和 App 自己的暫存資料夾），其他地方都不碰。
"""
from __future__ import annotations

import argparse
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--template", default="")
    ap.add_argument("--style", default="自動（依音樂挑）")
    ap.add_argument("--length", default="跟歌一樣長")
    ap.add_argument("--title", default="")
    ap.add_argument("--ratio", default="16:9")
    ap.add_argument("--lyrics", default="auto", choices=["auto", "none"])
    ap.add_argument("--note", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--gen-music", default="", help="資料夾沒有音樂時產生配樂：輕快流行/感人鋼琴/電子卡點/電影史詩/復古 Lo-fi/溫馨木吉他/auto")
    a = ap.parse_args()

    from mvmaker.core import IMAGE_EXT, VIDEO_EXT
    from studio.model import Project
    from studio.tpl2 import build_pro, smart_analyze, smart_order, PRO
    from studio import music as MU, autodirector as AD
    from studio.app_more import _plain_lyrics, _rows_from_starts

    folder = os.path.abspath(a.folder)
    files = []
    for root, dirs, fs in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for f in sorted(fs):
            files.append(os.path.join(root, f))
    vis = [f for f in files if os.path.splitext(f)[1].lower() in IMAGE_EXT | VIDEO_EXT]
    songs = [f for f in files if os.path.splitext(f)[1].lower() in (".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg")]
    if not vis:
        print("資料夾裡沒有照片或影片")
        return 1
    music = songs[0] if songs else None
    if not music and a.gen_music:
        # 產生配樂（存在同一個資料夾裡：只動爸爸給的路徑）
        from studio import musicgen
        st = a.gen_music
        if st == "auto" or st not in musicgen.STYLES:
            from studio.app_more import _style_for
            st = _style_for(PRO[a.template]) if a.template in PRO else "輕快流行"
        secs = min(240.0, max(45.0, len(vis) * 2.2))
        music = musicgen.write(st, secs, os.path.join(folder, f"配樂_{st.replace(' ', '')}.wav"), 1)
        print(f"沒有音樂：產生配樂「{st}」{secs:.0f} 秒")
    print(f"素材 {len(vis)} 個，配樂：{os.path.basename(music) if music else '（沒有）'}")

    from mvmaker.media import probe
    durs = {m: (probe(m)["duration"] or 0) for m in vis if os.path.splitext(m)[1].lower() in VIDEO_EXT}
    smart = smart_analyze(vis, None, lambda: False, print)
    order = smart_order(vis, smart)
    mus = MU.analyze(music) if music else None
    rows = None
    if music and not os.path.basename(music).startswith("配樂_"):     # 產生的配樂沒有人聲
        side = next((os.path.splitext(music)[0] + e for e in (".lrc", ".srt", ".vtt", ".ass", ".txt")
                     if os.path.exists(os.path.splitext(music)[0] + e)), None)
        if side and _plain_lyrics(side):
            if a.lyrics == "auto":
                from studio.ai_local import auto_lyrics
                lines = _plain_lyrics(side)
                print("AI 把歌詞對準歌聲…")
                rows = _rows_from_starts(lines, auto_lyrics(music, lines, "small", True, None, lambda: False, print, spans=True),
                                         mus.duration if mus else 0)
        elif side:
            from studio.subs import parse
            rows = [{"start": x, "end": y, "text": t} for x, y, t in parse(side)]
        elif a.lyrics == "auto":
            try:
                from studio.ai_local import transcribe
                print("AI 聽歌詞…")
                rows = transcribe(music, "zh", "small", words=True, log=print)
            except Exception as ex:
                print("聽歌詞失敗：", ex)
    name = a.template if a.template in PRO else AD.pick_template(mus, bool(rows), a.style, smart, len(vis))
    title = a.title or os.path.basename(folder)
    p = Project.new(a.ratio)
    p.name = title
    p.media = vis + songs
    n = build_pro(p, name, order, music, title, beats=mus.beats if mus else None, durations=durs, smart=smart,
                  subs=rows, mus=mus)
    sw = AD.chorus_best(p, smart, mus)
    col = AD.unify_color(p, smart)
    day = AD.day_chapters(p, smart)
    if a.length != "跟歌一樣長":
        AD.trim_to(p, AD.target_length(a.length, p.duration()))
    p.made_by = "Claude"
    p.note = a.note or f"範本「{name}」，{n} 個素材，副歌換 {sw} 張、統一 {col} 段色調、{day} 個章節"
    out = a.out or f"Claude做的_{datetime.datetime.now():%m%d_%H%M}.avproj"
    out = os.path.join(folder, os.path.basename(out))
    with open(out, "w", encoding="utf-8") as f:
        f.write(p.to_json(folder))
    print(f"完成：{out}\n範本：{name}　長度 {p.duration():.1f} 秒　{len(p.clips)} 個片段\n{p.note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
