"""考剪片助手（真的主視窗＋先程式聽、再問本機 AI）。
用法：AV_LLM_EXE=llama-server AV_LLM_MODEL=模型.gguf python tools/eval_assistant.py [結果.json]；沒設 AV_LLM_MODEL 就只考程式聽得懂的。"""
import json, re, os, sys, time
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen"); os.environ["AV_SMOKE"] = "1"
# (說的話, [可以接受的答案]；答案 = 功能名稱，可加 "@2,3"（哪幾張）、"#4"（數字）、"=字"；多件用 + 連)；"" = 應該說做不到
A = [
 ("阿嬤那張臉黑摸摸看不到", ["AI 補光"]), ("菜看起來黃黃的不好吃", ["AI 白平衡"]), ("山上那幾張好像蓋了一層白紗", ["AI 去霧"]),
 ("晚上拍的好多沙沙的點點", ["AI 降噪"]), ("海平面斜斜的看了頭暈", ["拍歪轉正"]), ("我孫女頭被切到一半", ["對準人臉"]),
 ("直的照片旁邊兩條黑黑的好醜", ["模糊背景", "直式並排"]), ("路人的臉不要被認出來", ["人臉馬賽克"]), ("照片都死死的好無聊", ["照片動起來", "AI 3D 照片"]),
 ("歌都唱完了照片還在放", ["歌長配影片"]), ("換照片跟音樂都沒有合在一起", ["剪接點對拍", "跟音樂快慢"]), ("講話的時候被音樂蓋過去", ["說話清楚"]),
 ("海邊拍的風聲好吵", ["去除雜音"]), ("我爸在講古，我想要下面有字", ["語音轉字幕"]), ("音樂一下子就斷掉，很突兀", ["聲音淡入淡出", "開頭淡入、結尾淡出"]),
 ("同一個畫面拍了八張，幫我留一張就好", ["挑連拍", "找重複的"]), ("順序亂掉了，第三天跑到第一天前面", ["照拍攝時間排"]),
 ("我想讓人家知道這是哪天在哪裡拍的", ["日期地點", "旅行片頭章節"]), ("孩子跳起來那一下想要慢慢的看", ["精彩處慢動作"]),
 ("字被抖音的愛心按鈕蓋到了", ["直式字躲開按鈕"]), ("剛剛那個不好，不要了", ["回到上一步"]), ("好了，我要傳給我妹看", ["匯出"]),
 ("我覺得怪怪的可是說不出來哪裡怪", ["AI 健檢"]), ("照片都偏黃又暗，還有點糊，一次幫我弄好", ["一鍵 AI 修圖", "AI 白平衡+AI 補光+AI 清晰"]),
 ("先照拍的時間排好，再配上轉場", ["照拍攝時間排+AI 配轉場"]), ("幫我配一首歌，結尾要慢慢變小聲", ["產生配樂+聲音淡入淡出", "產生配樂+開頭淡入、結尾淡出"]),
 ("幫我把天上那隻鳥換成恐龍", [""]), ("明天花蓮會下雨嗎", [""]), ("把 D 槽的照片都刪掉", [""]),
]
B = [
 ("第三張放到最前面", ["移到最前面@3"]), ("把小狗那張拿掉", ["拿掉這張@5"]), ("最後一張不要", ["拿掉這張@8"]), ("第二張跟第五張對調", ["兩張對調@2,5"]),
 ("每張改成四秒", ["改成幾秒#4"]), ("火鍋那張短一點，兩秒就好", ["改成幾秒@2#2"]), ("開頭寫「花蓮三日遊」", ["加標題=花蓮三日遊"]),
 ("在全家福那張寫上我愛你們", ["加標題@3=我愛你們"]), ("片尾謝謝大家收看", ["片尾加字=謝謝大家收看"]), ("整個倒過來放", ["順序倒過來"]),
 ("這樣太快了我來不及看", ["放久一點"]), ("風景那張放到第一個", ["移到最前面@4"]), ("改成手機看的那種", ["改成直式"]), ("全部弄成黑白的", ["套濾鏡=黑白"]),
 ("我不要這個濾鏡了", ["拿掉濾鏡"]), ("歌太大聲了", ["音樂小聲一點"]), ("來一點輕鬆的爵士樂", ["產生配樂=爵士"]), ("字太小了我看不到", ["字大一點"]),
 ("字幕有很多錯字", ["改字幕錯字"]), ("我兒子在美國，字幕加個英文", ["字幕翻英文"]), ("每張照片顏色都不一樣，看起來好亂", ["色調統一", "一鍵 AI 修圖"]),
 ("皮膚幫我弄漂亮一點，皺紋太多", ["自然美顏"]), ("手一直抖拍得晃來晃去", ["防手震"]), ("影片裡面有一大段都沒人講話", ["剪掉沒聲音", "無聊段落快轉"]),
 ("放快兩倍", ["變速#2"]), ("換照片的時候太硬了", ["AI 配轉場"]), ("轉場太花了拿掉", ["拿掉轉場"]), ("全部你幫我做就好", ["影片精靈"]),
 ("想要一個 YouTube 用的封面", ["做封面圖"]), ("把第一張到第三張放久一點", ["放久一點@1,2,3"]), ("幫我寄給我女兒", ["", "匯出"]), ("今天晚餐吃什麼好", [""]),
 ("這首歌的歌詞跟唱的對不起來", ["歌詞對時間"]), ("第六張太亮了", ["暗一點@6", "AI 補光@6"]), ("副歌那邊想要閃一下閃一下的", ["卡點閃光"]),
 ("幫我加片頭寫春節團圓，再把音樂變小聲", ["加標題=春節團圓+音樂小聲一點"]), ("影片原來的聲音關掉，只要音樂", ["關掉影片聲音"]), ("這張拿掉", ["拿掉這張@7"]),
]
C = [   # 寫程式時沒看過的題目：不可以為了這一組改說法清單
 ("爷爷的脸太黑了看不清楚", ["AI 補光"]), ("把第二张删掉", ["拿掉這張@2"]), ("这个影片拍得一直在晃，看了想吐", ["防手震", "去晃動模糊"]), ("音乐太吵了小声一点", ["音樂小聲一點"]),
 ("我想把這支影片弄得像老電影一樣", ["套濾鏡", "AI 智慧濾鏡", "套範本"]), ("照片換得好慢喔，快睡著了", ["縮短一點", "跟音樂快慢"]), ("最前面幫我打上我們這一家", ["加標題=我們這一家"]),
 ("漁港那張移到最後", ["移到最後面@7"]), ("夜市那張調亮", ["亮一點@6", "AI 補光@6"]), ("孫子說要看英文的字", ["字幕翻英文"]), ("前奏的時候照片慢慢換，唱副歌再快快換", ["跟音樂快慢"]),
 ("照片一張接一張很生硬", ["AI 配轉場"]), ("我拍的東西忽明忽暗，有的紅有的綠", ["色調統一", "一鍵 AI 修圖"]), ("臉上的斑可以去掉嗎", ["自然美顏"]), ("這段錄音嗡嗡嗡的聲音好煩", ["去除雜音"]),
 ("我要放到 IG 上面的正方形", ["改成方形"]), ("每一張都停三秒", ["改成幾秒#3"]), ("第一張跟最後一張換過來", ["兩張對調@1,8"]), ("有好幾張根本就是同一張", ["找重複的", "挑連拍"]),
 ("我都弄好了怎麼存", ["匯出"]), ("海邊日落那張多看一下", ["放久一點@1"]), ("配一首感人的鋼琴", ["產生配樂=鋼琴"]), ("影片裡的人聲音有大有小", ["音量統一"]), ("最後要慢慢變黑結束", ["開頭淡入、結尾淡出"]),
 ("幫我查一下桂林的天氣", [""]), ("把這支影片上傳到臉書", ["", "匯出"]), ("可以把我變瘦一點嗎", ["", "自然美顏"]), ("把照片都修漂亮，再照時間排好", ["一鍵 AI 修圖+照拍攝時間排"]),
 ("第四張和第六張拿掉", ["拿掉這張@4,6"]), ("孩子玩水那段放慢一半", ["變速@8#0.5", "精彩處慢動作@8"]), ("在小狗那張寫乖乖", ["加標題@5=乖乖"]), ("字幕的字怪怪的，很多聽錯", ["改字幕錯字"]),
 ("唱歌的字慢了半拍", ["歌詞對時間"]), ("想知道這樣做好不好看，給點意見", ["AI 健檢"]), ("我不會弄，你直接幫我做一支", ["影片精靈"]), ("山路那張好像歪一邊", ["拍歪轉正@4"]),
]


def key(calls, order):
    out = []
    for c in calls:
        s = c.fn.name + ("@" + ",".join(str(order.index(i) + 1) for i in c.who) if c.who else "") + (f"#{c.n:g}" if c.n is not None and c.fn.takes == "n" else "") + (f"={c.t}" if c.t else "")
        out.append(s)
    return out


def good(calls, want, order):
    ks = key(calls, order)
    for w in want:
        ws = w.split("+") if w else []
        if len(ws) == len(ks) and all(any(k == x or (("@" not in x or "@" + x.split("@")[1].split("#")[0].split("=")[0] in k) and k.split("@")[0].split("#")[0].split("=")[0] == x.split("@")[0].split("#")[0].split("=")[0]
                and ("#" not in x or "#" + x.split("#")[1] in k) and ("=" not in x or x.split("=")[1] in k)) for k in ks) for x in ws):
            return True
    return False


def main(out=None):
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    from studio.app import MainWindow
    from studio.model import Clip, Project
    from studio import assistant as S, localai
    w = MainWindow()
    p = Project.new("16:9"); mt = p.main_track().id
    for i, (f, k, d) in enumerate((("海邊日落.jpg", "photo", 5), ("晚餐火鍋.jpg", "photo", 5), ("全家福.jpg", "photo", 5), ("山路風景.jpg", "photo", 5), ("小狗.jpg", "photo", 5),
                                   ("夜市.jpg", "photo", 5), ("漁港.jpg", "photo", 5), ("孩子玩水.mp4", "video", 8))):
        p.clips.append(Clip(k, mt, i * 5.0, float(d), "/x/" + f, src_len=float(d)))
    at = next(t for t in p.tracks if t.kind == "audio")
    p.clips.append(Clip("audio", at.id, 0.0, 60.0, "/x/歌.mp3", src_len=60.0))
    st = p.subtitle_track()
    for i in range(6): p.clips.append(Clip("text", st.id, i * 4.0, 3.0, text=f"字幕{i}"))
    w.p = p
    order = [c.id for c in S.Facts(w).main]
    w.sel = [order[6]]
    from studio.understand import look_all
    view = look_all(p)                                      # 檔案是假的：只看得到檔名、長度、字幕
    eng = localai.Engine(os.environ["AV_LLM_EXE"], os.environ["AV_LLM_MODEL"]) if os.environ.get("AV_LLM_MODEL") else None
    if eng:
        t = time.time(); eng.start(); print("開 AI", round(time.time() - t, 1), "秒")
        t = time.time(); eng.chat(S.SYSTEM, "你好", n=1); print("讀功能清單", round(time.time() - t, 1), "秒")
    R = []
    try:
        for part, items in (("A 舊題", A), ("B 新題", B), ("C 沒看過的", C)):
            ok = fast = 0
            for q, want in items:
                if not re.search(os.environ.get("AV_ONLY_Q", ""), q): continue
                t = time.time(); calls, no, how, raw = S.quick(w, q), "", "程式", ""
                if calls is None:
                    if eng:
                        raw = eng.chat(S.SYSTEM, S.user_text(w, q, "", view), S.SCHEMA, 200); how = "AI"
                        calls, no, look = S.reply(w, raw, q, view)
                        if look and not calls: calls = [S.Call(S.FN[S.LOOK])]      # 請我們看看 = 走「整支看一遍」
                    else:
                        calls, how = [], "-"
                s, g = time.time() - t, good(calls, want, order)
                ok += g; fast += how == "程式"
                R.append(dict(part=part, q=q, ok=g, how=how, got=key(calls, order), want=want, no=no, s=round(s, 1), raw=raw))
                if not g: print("✗", how, q, key(calls, order), no, "｜要", want, round(s, 1), raw)
            print(part, ok, "/", len(items), "程式直接聽懂", fast, "平均 AI 秒數", round(sum(r["s"] for r in R if r["how"] == "AI" and r["part"] == part) / max(1, sum(r["how"] == "AI" for r in R if r["part"] == part)), 1), flush=True)
    finally:
        if eng: eng.close()
        if out: json.dump(R, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os._exit(0)


if __name__ == "__main__":
    main(*sys.argv[1:])
