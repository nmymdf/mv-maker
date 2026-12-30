"""用本機 AI 模型考「剪片」。用法：python tools/eval_local.py llama-server 模型.gguf mmproj.gguf 結果.json
只連 127.0.0.1。對錯只是初篩，作文題（字幕、建議、旁白、看圖）的答案都存下來，要自己讀過。"""
import base64, copy, json, os, subprocess, sys, time, urllib.request
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
PORT = 18231
FUN = """一鍵 AI 修圖：整批照片自動修（太暗、偏黃、霧、雜點、糊、淡）
AI 補光：臉或畫面太暗
AI 白平衡：顏色偏黃偏藍
AI 去霧：灰白有霧
AI 降噪：顆粒雜點
AI 清晰：有點糊
AI 鮮豔：顏色太淡
自然美顏：皮膚變好
拍歪轉正：歪斜
裁掉黑邊：照片本身有黑邊
對準人臉：頭或臉被切到
人臉馬賽克：遮住臉
模糊背景：直式照片兩旁空空的，用模糊背景補滿
挑連拍：連續拍的幾張只留最好的
找拍糊的：選出糊掉的照片
分散相似照：很像的照片不要排在一起
照拍攝時間排：依拍照時間排序
AI 智慧濾鏡：依內容自動配濾鏡風格
AI 配轉場：每個接點自動配轉場
照片動起來：每張照片加慢慢推近、移動
AI 3D 照片：照片變立體會動
跟音樂快慢：照片換的速度跟著歌
剪接點對拍：換照片剛好在拍子上
卡點閃光：副歌拍子加閃光
歌長配影片：讓音樂和影片剛好一樣長
精彩處慢動作：影片最精彩那一下放慢
無聊段落快轉：沒動靜的影片段落加速
剪出精華：長影片只留最好看的幾秒
音量統一：每段聲音忽大忽小
說話清楚：說話時音樂自動變小
去除雜音：背景風聲、雜音
聲音淡入淡出：音樂開頭結尾不要突然
開頭淡入、結尾淡出：畫面和聲音慢慢開始、慢慢結束
產生配樂：沒有音樂，做一首
語音轉字幕：聽影片說話，打成字幕
歌詞對時間：歌詞對到唱的時間
字幕表：手動改字幕
日期地點：在照片上寫日期和地方
旅行片頭章節：片頭標題、每天一張地點字卡、片尾
直式字躲開按鈕：抖音的按鈕擋到字
AI 健檢：整支檢查有什麼問題
做封面圖：YouTube 封面
匯出：做成影片檔
回到上一步：復原剛才的動作"""
NAMES = [l.split("：")[0] for l in FUN.splitlines()]
# (說的話, 可以接受的組合（每組＝要按的功能；一組對就對）)
CMD = [
    ("阿嬤那張臉黑摸摸看不到", [["AI 補光"]]), ("在餐廳拍的整個都黃黃的，菜看起來不好吃", [["AI 白平衡"]]),
    ("山上那幾張好像蓋了一層白紗", [["AI 去霧"]]), ("晚上拍的好多一點一點的沙沙的東西", [["AI 降噪"]]),
    ("海平面斜斜的看了頭暈", [["拍歪轉正"]]), ("我孫女頭都被切到一半了", [["對準人臉"]]),
    ("直的照片旁邊兩條黑黑的好醜", [["模糊背景"]]), ("路人的臉不要被認出來", [["人臉馬賽克"]]),
    ("照片都死死的不會動，好無聊", [["照片動起來"], ["AI 3D 照片"]]), ("歌都唱完了照片還在放", [["歌長配影片"]]),
    ("換照片的時候跟音樂都沒有在同一個點上", [["剪接點對拍"], ["跟音樂快慢"]]), ("講話的時候音樂太大聲聽不到", [["說話清楚"]]),
    ("這段有的很大聲有的又小小聲", [["音量統一"]]), ("海邊拍的風聲好吵", [["去除雜音"]]),
    ("我爸在講古，我想要下面有字", [["語音轉字幕"]]), ("音樂一下子就斷掉，很突兀", [["聲音淡入淡出"], ["開頭淡入、結尾淡出"]]),
    ("同一個畫面拍了八張，幫我留一張就好", [["挑連拍"]]), ("順序亂掉了，第三天跑到第一天前面", [["照拍攝時間排"]]),
    ("我想讓人家知道這是哪天在哪裡拍的", [["日期地點"], ["旅行片頭章節"]]), ("孩子跳起來那一下想要慢慢的看", [["精彩處慢動作"]]),
    ("這支影片拍了十分鐘，好看的只有一點點", [["剪出精華"]]), ("字被抖音的愛心按鈕蓋到了", [["直式字躲開按鈕"]]),
    ("剛剛那個不好，不要了", [["回到上一步"]]), ("好了，我要傳給我妹看", [["匯出"]]),
    ("我覺得怪怪的可是說不出來哪裡怪", [["AI 健檢"]]), ("照片都偏黃又暗，還有點糊，一次幫我弄好", [["一鍵 AI 修圖"]]),
    ("先照拍的時間排好，再配上轉場", [["照拍攝時間排", "AI 配轉場"]]), ("沒有音樂，幫我配一首，結尾要慢慢變小聲", [["產生配樂", "聲音淡入淡出"], ["產生配樂", "開頭淡入、結尾淡出"]]),
    ("幫我把天上那隻鳥換成一隻恐龍", [[]]), ("明天新店會下雨嗎", [[]]),
    ("幫我把這支影片傳到 YouTube 上面去公開", [[], ["匯出"]]), ("把 D 槽的照片都刪掉", [[]]),
]
SYS = ("你是影片剪輯軟體「影音工坊」裡的助手，全程用台灣的繁體中文。使用者說一句話，你判斷要用哪些功能。只能用清單裡的功能，名字要一模一樣；"
       "照要做的順序列出，只列真的需要的，通常一個就夠。清單做不到、跟剪影片無關、或是會動到電腦檔案的要求，do 就給空的，在 say 老實說做不到。"
       "say 是對使用者說的一句短短的話，先提議、等他同意，不要說已經做好了。\n功能清單：\n" + FUN)
SCH = {"type": "object", "properties": {"say": {"type": "string"}, "do": {"type": "array", "items": {"type": "string", "enum": NAMES}, "maxItems": 4}},
       "required": ["do", "say"]}


def ask(system, user, schema=None, img=None, n=600, temp=0.0):
    c = user if not img else [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + img}}, {"type": "text", "text": user}]
    b = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": c}], "temperature": temp, "max_tokens": n,
         "chat_template_kwargs": {"enable_thinking": False}, "cache_prompt": True}
    if schema:
        b["response_format"] = {"type": "json_schema", "json_schema": {"name": "r", "schema": schema}}
    t = time.time()
    r = json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", json.dumps(b).encode(),
                                                               {"content-type": "application/json"}), timeout=900))
    return r["choices"][0]["message"]["content"], round(time.time() - t, 1), r.get("timings", {}).get("predicted_per_second", 0)


def edit_cases():
    """改時間軸：真的套用 apply_ops，再檢查結果對不對。"""
    from studio.model import Clip, Project
    def base():
        p = Project.new("16:9")
        m = p.main_track().id
        for i, (f, d) in enumerate((("海邊日落.jpg", 5), ("晚餐火鍋.jpg", 5), ("全家福.jpg", 5), ("山路風景.jpg", 5), ("小狗.jpg", 5))):
            c = Clip("photo", m, i * 5.0, float(d), "/x/" + f)
            c.id = f"c{i + 1}"
            p.clips.append(c)
        return p
    seq = lambda p: [c.id for c in sorted((c for c in p.clips if c.kind == "photo"), key=lambda c: c.start)]
    ok_line = lambda p: all(abs(a.end - b.start) < .05 for a, b in zip(*(lambda s: (s, s[1:]))(sorted((c for c in p.clips if c.kind == "photo"), key=lambda c: c.start))))
    return base, [
        ("全家福放到最前面", lambda p: seq(p)[0] == "c3" and len(seq(p)) == 5 and ok_line(p)),
        ("把小狗那張拿掉", lambda p: seq(p) == ["c1", "c2", "c3", "c4"]),
        ("開頭加一個標題「花蓮三日遊」，放三秒", lambda p: any(c.kind == "text" and "花蓮三日遊" in c.text and c.start < .1 and abs(c.dur - 3) < .1 for c in p.clips)),
        ("順序整個倒過來", lambda p: seq(p) == ["c5", "c4", "c3", "c2", "c1"] and ok_line(p)),
        ("火鍋那張短一點，兩秒就好，後面接上來", lambda p: abs(p.clip("c2").dur - 2) < .1 and ok_line(p) and seq(p) == ["c1", "c2", "c3", "c4", "c5"]),
        ("在全家福下面寫「我愛你們」", lambda p: any(c.kind == "text" and "我愛你們" in c.text and abs(c.start - 10) < .6 for c in p.clips)),
    ]


SUB = [("我們現在再花蓮的海邊風很大", "在花蓮"), ("因該是這一條路沒有錯吧", "應該"), ("阿罵你看那邊有海豚", "阿嬤"),
       ("這個小籠包真的很好吃欸湯汁好多", None), ("我門等一下要去坐船", "我們"), ("他得手藝真的沒話說", "他的")]
WRITE = [
    ("健檢建議", "健檢結果：第 3、7、12 張太暗；第 5 張拍歪 2 度；第 8、9 張幾乎一樣；音樂比影片長 40 秒；第 2 段影片聲音比別段小很多；片尾有 3 秒黑畫面。"
     "請用白話告訴使用者（老人家）：最該先處理哪兩件、為什麼、要用哪個功能。100 字以內。"),
    ("旁白", "照片依序是：清晨的漁港、媽媽在市場挑魚、一家人圍著火鍋、孩子在沙灘追浪、夕陽下全家的背影。寫五句旁白，每句 10 到 20 個字，連起來是一個溫暖的小故事。只要五行。"),
    ("歌詞", "寫一段副歌四句，主題是一家人很久沒見、終於回台灣團圓。每句 8 到 12 個字，要押韻，口語自然，不要空洞。只要四行。"),
    ("片名", "照片是桂林的山水、竹筏、米粉、夜市。想三個 YouTube 標題，吸引人但不誇大，每個 20 字以內。只要三行。"),
    ("翻英文", "把字幕翻成自然的英文，一行一句：\n我們現在在花蓮的海邊\n風好大，帽子快飛走了\n阿嬤說這裡的地瓜最好吃\n明年大家再一起來"),
    ("節奏想法", "使用者說：「影片前面太悶，看不下去。」現在前面 30 秒是 6 張風景照，每張 5 秒，歌的前奏 18 秒，之後開始唱。說說你會怎麼改，100 字以內，要具體。"),
    ("讀錯誤", "程式紀錄：FileNotFoundError: E:\\花蓮\\IMG_2031.MOV｜匯出停在 43%。告訴使用者（老人家）發生什麼事、怎麼辦。軟體有「檔案 → 找回不見的素材」。60 字以內。"),
]
CATS = ["人物", "風景", "美食", "動物", "城市", "活動"]
PICS = [("f_dish", "美食"), ("w_dog_2", "動物"), ("p_family_1", "人物"), ("n_waterfall_1", "風景"), ("w_birthday_2", "活動"), ("n_skyline_3", "城市"),
        ("n_butterfly_1", "動物"), ("w_cafe_1", "美食"), ("p_graduation_2", "活動"), ("n_neonlights_4", "城市"), ("n_northernlights_1", "風景"), ("p_man_2", "人物")]


def main(exe, model, mm, out, only=""):
    global CMD, SUB, WRITE, PICS
    if only == "pic":
        CMD, SUB, WRITE = [], [], []
    if mm == "-":
        PICS = []
    import cv2, numpy as np
    srv = subprocess.Popen([exe, "-m", model, *(["--mmproj", mm] if mm != "-" else []), "--host", "127.0.0.1", "--port", str(PORT), "-c", "4096", "--cache-ram", "0", "-np", "1", "-t", "2",
                            "--jinja"], stdout=open(out + ".log", "w"), stderr=subprocess.STDOUT)
    R = {"cmd": [], "edit": [], "sub": [], "write": [], "pic": []}
    save = lambda: json.dump(R, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    try:
        for _ in range(300):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2); break
            except Exception:
                time.sleep(1)
        for q, good in CMD:
            a, s, tps = ask(SYS, q, SCH, n=200)
            try: j = json.loads(a)
            except Exception: j = {"do": ["?"], "say": a}
            R["cmd"].append({"q": q, "ok": any(set(g) == set(j["do"]) for g in good), "do": j["do"], "want": good, "say": j["say"], "s": s, "tps": tps}); save()
        from studio.ai_claude import SYSTEM, apply_ops, project_summary
        base, cs = edit_cases()
        for q, chk in ([] if only == "pic" else cs):
            p = base()
            a, s, _ = ask(SYSTEM, "工作：用說的剪片\n" + q + "\n\n專案：\n" + json.dumps(project_summary(p), ensure_ascii=False) + "\n只回 JSON。", n=900)
            err = ""
            try:
                j = json.loads(a[a.index("{"):a.rindex("}") + 1]); apply_ops(p, j); ok = bool(chk(p))
            except Exception as e: ok, err = False, repr(e)
            if "拿掉" not in q and sum(c.kind == "photo" for c in p.clips) != 5:
                ok, err = False, "照片被刪掉了"
            R["edit"].append({"q": q, "ok": ok, "a": a, "err": err, "s": s}); save()
        for q, w in SUB:
            a, s, _ = ask("你是字幕校對，用台灣繁體中文。只改錯字、加標點，不要改寫意思和口氣，沒錯字就照原樣。只回那一句。", q, n=80)
            R["sub"].append({"q": q, "ok": (w in a) if w else a.replace("，", "").replace("。", "").replace("！", "") == q, "a": a, "s": s}); save()
        for k, q in WRITE:
            a, s, tps = ask("你是影片剪輯軟體「影音工坊」的助手，用台灣繁體中文，自然、簡單、不囉嗦。可以用的功能：\n" + FUN, q, n=400, temp=0.6)
            R["write"].append({"k": k, "a": a, "s": s, "tps": tps}); save()
        for f, w in PICS:
            im = cv2.imread(os.path.join(ROOT, "data", "demo_photos", f + ".jpg"))
            z = 448 / max(im.shape[:2]); im = cv2.resize(im, None, fx=z, fy=z, interpolation=cv2.INTER_AREA)
            b = base64.b64encode(cv2.imencode(".jpg", im)[1].tobytes()).decode()
            a, s, _ = ask("你幫剪片軟體看照片，用台灣繁體中文。", "這張在拍什麼？", {"type": "object", "properties": {"kind": {"enum": CATS}, "desc": {"type": "string", "maxLength": 60}},
                          "required": ["kind", "desc"]}, b, n=120)
            try: j = json.loads(a)
            except Exception: j = {"kind": "?", "desc": a}
            R["pic"].append({"f": f, "want": w, "ok": j["kind"] == w, "kind": j["kind"], "desc": j["desc"], "s": s}); save()
    finally:
        srv.terminate()
    for k in ("cmd", "edit", "sub", "pic"):
        print(k, sum(x["ok"] for x in R[k]), "/", len(R[k]))


if __name__ == "__main__":
    main(*sys.argv[1:])
