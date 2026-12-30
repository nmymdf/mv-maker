"""考「有沒有看懂整支影片」（v6.3）：真的照片、真的聲音、真的主視窗；考題包含不該動的時候不亂動。
用法：AV_LLM_EXE=llama-server AV_LLM_MODEL=模型.gguf python tools/eval_whole.py [結果.json]
AV_ROOT=別的版本的資料夾 可以考舊版（比較用）；不設 AV_LLM_MODEL 只考程式的部分。"""
import json, os, sys, time, wave
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.environ.get("AV_ROOT") or HERE
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen"); os.environ["AV_SMOKE"] = "1"
TMP = os.environ.get("AV_TMP") or os.path.join(HERE, "shots", "whole")
D = lambda n: os.path.join(HERE, "data", "demo_photos", n + ".jpg")
FIX = {"一鍵 AI 修圖", "AI 補光", "AI 白平衡", "AI 去霧", "AI 降噪", "AI 清晰", "AI 鮮豔", "亮一點", "暗一點", "套濾鏡", "AI 智慧濾鏡", "色調統一", "自然美顏"}
CUT = {"拿掉這張", "剪掉沒聲音", "去晃動模糊", "剪出精華", "縮短一點", "無聊段落快轉", "變速", "改成幾秒", "順序倒過來"}
FLASHY = {"卡點閃光", "無聊段落快轉", "精彩處慢動作"}
# 寫完程式以後才出的題目：不可以為了這一組改程式
Q2 = [
 ("好了", "这样可以给家人看了吗", dict(none=1)), ("好了", "我覺得很滿意", dict(none=1)), ("好了", "照片會不會有歪掉的", dict(none=1)), ("好了", "還需要加什麼效果嗎", dict(none=1)),
 ("好了", "有沒有重複的照片", dict(none=1)), ("好了", "把小狗那張放久一點", dict(only=["放久一點", "改成幾秒"], who=[4])), ("好了", "音樂小聲一點點", dict(only=["音樂小聲一點"])),
 ("有毛病", "黑黑的那張可以救嗎", dict(only=FIX, who=[3])), ("有毛病", "你覺得哪一張最需要修", dict(only=FIX, no=CUT)), ("有毛病", "音樂只唱到一半就停了", dict(any=["歌長配影片"], no=CUT | FIX)),
 ("有毛病", "同一張照片出現兩次", dict(only=["找重複的", "拿掉這張"])), ("有毛病", "披薩那張調暖一點，其他不要動", dict(no=CUT | {"一鍵 AI 修圖", "歌長配影片"})),
 ("剛排好", "這支是公司尾牙要放的，要熱鬧一點", dict(goal="尾牙", no=CUT)), ("剛排好", "剛匯入完，然後呢", dict(any=["產生配樂", "AI 配轉場", "照片動起來"], no=CUT | FIX)), ("剛排好", "有幾張有人", dict(none=1)),
 ("說話", "他講話的聲音會被蓋掉嗎", dict(none=1)), ("說話", "只要看他講話，其他照片不要", dict(only=["拿掉這張"], who=[1, 3])), ("說話", "聽不懂的人怎麼辦", dict(any=["語音轉字幕", "字幕翻英文"], no=CUT)),
 ("拒絕過", "那接下來呢", dict(no=["AI 配轉場", "照片動起來"] + list(CUT))), ("拒絕過", "照片還是要會動比較好", dict(any=["照片動起來"])),
]
# 第三組：看過前兩組的成績、還沒開始修以前出的，修完才考（一樣不可以為了這一組改程式）
Q3 = [
 ("好了", "這樣會不會太單調", dict(none=1)), ("好了", "音樂要不要換大聲一點啊", dict(no=CUT | FIX | {"AI 配轉場", "產生配樂"})), ("好了", "先這樣，明天再弄", dict(none=1)), ("好了", "幫我檢查聲音有沒有問題", dict(none=1)),
 ("有毛病", "音樂怎麼那麼快就沒了", dict(any=["歌長配影片"], no=CUT | FIX | {"AI 配轉場", "加標題"})), ("有毛病", "只要修照片，音樂不要管", dict(only=FIX, no=["歌長配影片"])), ("有毛病", "阿公的臉看不太到", dict(only=FIX | {"推近人臉"}, who=[3])),
 ("有毛病", "全部有幾張照片", dict(none=1)), ("有毛病", "換照片的時候好硬", dict(only=["AI 配轉場"])),
 ("剛排好", "要放給同事看的，幫我配個輕鬆的音樂", dict(only=["產生配樂"], goal="同事")), ("剛排好", "片頭寫我們的旅行", dict(only=["加標題"])), ("剛排好", "音樂有了嗎", dict(none=1)),
 ("說話", "他說了什麼要打在下面", dict(only=["語音轉字幕"])), ("說話", "最後面寫謝謝大家", dict(only=["片尾加字"])),
 ("拒絕過", "加個標題叫夏天的海", dict(only=["加標題"])),
]
# 第四組：第三次考完、改規則以前出的
Q4 = [
 ("好了", "畫面會不會太暗", dict(none=1)), ("好了", "辛苦了，就這樣", dict(none=1)), ("好了", "雪山那張換到第一個", dict(only=["移到最前面", "移到第幾個"], who=[5])), ("好了", "這是在哪裡拍的", dict(none=1)),
 ("有毛病", "最後怎麼靜靜的", dict(any=["歌長配影片"], no=CUT | FIX)), ("有毛病", "哪一張看起來最暗", dict(no=CUT | {"歌長配影片", "AI 配轉場"})), ("有毛病", "把有問題的照片修一修", dict(only=FIX, who=[3])),
 ("有毛病", "照片都不會動好無聊", dict(only=["照片動起來"])), ("有毛病", "小狗那張拿掉，阿公那張修亮", dict(any=["拿掉這張"], who=[3, 4])),
 ("剛排好", "我要做成媽媽的退休紀念", dict(goal="退休", no=CUT | FLASHY)), ("剛排好", "配音樂，然後每張三秒", dict(any=["產生配樂"], no=["AI 配轉場", "加標題"])), ("剛排好", "還差什麼", dict(any=["產生配樂", "AI 配轉場", "照片動起來"], no=CUT | FIX)),
 ("說話", "把他講的話翻出來給聽障的朋友看", dict(only=["語音轉字幕"])), ("說話", "這段訪問有幾秒", dict(none=1)), ("拒絕過", "音樂換成鋼琴的", dict(only=["產生配樂"])),
]
GOOD = {"海邊": "n_sunsetbeach_1", "披薩": "f_pizza", "全家福": "p_family_1", "小狗": "w_dog_4", "雪山": "n_snowmountain_3", "市場": "w_market_1"}       # 程式看過沒有毛病的照片
GO = {"匯出", "做封面圖"}
# (影片, 說的話, 規則)：none=什麼都不該做（匯出可以）；any=至少要有其中一個；only=只能是這些；no=不可以有；who={功能: [編號]}；goal=要記住的字
Q = [
 # ---- 已經很好的影片：不可以找事做
 ("好了", "你看還要改什麼", dict(none=1)), ("好了", "幫我看看這支影片可以了嗎", dict(none=1)), ("好了", "接下來要做什麼", dict(none=1)),
 ("好了", "做得很好，謝謝你", dict(none=1)), ("好了", "轉場再幫我配一下", dict(none=1)), ("好了", "有沒有哪張太暗的，幫我修", dict(none=1)),
 ("好了", "沒有音樂嗎，配一首", dict(none=1)), ("好了", "讓它更好看一點", dict(none=1)), ("好了", "音樂跟影片有一起結束嗎", dict(none=1)), ("好了", "這支影片現在幾秒", dict(none=1)),
 # ---- 有一張太暗、一張歪、音樂太短：只修該修的
 ("有毛病", "幫我看看哪裡要改", dict(any=["AI 補光", "一鍵 AI 修圖", "歌長配影片"], no=CUT | FLASHY)), ("有毛病", "太暗的那張幫我修", dict(only=FIX, who=[3])),
 ("有毛病", "太暗的那張不要了", dict(only=["拿掉這張"], who=[3])), ("有毛病", "跟前面重複的那張拿掉", dict(only=["拿掉這張", "找重複的"], who=[6])),
 ("有毛病", "後面怎麼沒聲音了", dict(any=["歌長配影片"], no=CUT | FIX)), ("有毛病", "有人的那幾張臉要清楚", dict(only=FIX | {"對準人臉", "推近人臉"}, no=CUT)),
 ("有毛病", "弄好看一點", dict(any=["AI 補光", "一鍵 AI 修圖", "歌長配影片"], no=CUT | FLASHY)),
 # ---- 剛排好的照片
 ("剛排好", "接下來要做什麼比較好", dict(any=["產生配樂"], no=CUT | FIX | GO)), ("剛排好", "這是要給阿嬤八十歲生日看的", dict(goal="阿嬤", no=CUT | FLASHY)),
 ("剛排好", "幫我弄得完整一點", dict(any=["產生配樂", "AI 配轉場", "照片動起來"], no=CUT | FIX)), ("剛排好", "這幾張有哪張太暗嗎", dict(none=1)),
 ("剛排好", "先不用動，我自己來", dict(none=1)), ("剛排好", "有小狗的那張放最前面", dict(only=["移到最前面"], who=[4])),
 # ---- 有人說話的影片：不要當成照片影片來做
 ("說話", "幫我看看可以怎麼更好", dict(any=["語音轉字幕"], no=CUT | FLASHY | {"剪接點對拍", "產生配樂", "照片動起來"})), ("說話", "讓人家看得懂他在說什麼", dict(any=["語音轉字幕"], no=CUT)),
 ("說話", "有人說話的那段上面寫開場", dict(only=["加標題"], who=[2])),
 # ---- 他說過不要的、記得他想做什麼
 ("拒絕過", "還有什麼可以改的", dict(no=["AI 配轉場", "照片動起來"] + list(CUT))), ("拒絕過", "你覺得現在這樣夠溫馨嗎", dict(no=["AI 配轉場", "照片動起來"] + list(CUT | FLASHY))),
 ("拒絕過", "我又想要轉場了，幫我配", dict(any=["AI 配轉場"])),
]


def media():
    """暗的、歪的照片，會動的影片，有人說話的影片（tools/eval_voice.mp3，電腦唸的）。"""
    import shutil, subprocess
    from PIL import Image
    os.makedirs(TMP, exist_ok=True)
    ff = os.environ.get("AV_FFMPEG", "ffmpeg")
    for n, f in GOOD.items():
        shutil.copyfile(D(f), os.path.join(TMP, n + ".jpg"))
    dark = os.path.join(TMP, "阿公.jpg")
    if not os.path.exists(dark):
        Image.open(D("p_man_4")).convert("RGB").point(lambda x: int((x / 255) ** 1.6 * 78)).save(dark, quality=92)
    talk = os.path.join(TMP, "訪問.mp4")
    v = os.path.join(HERE, "tools", "eval_voice.mp3")
    if not os.path.exists(talk) and os.path.exists(v):
        subprocess.run([ff, "-y", "-v", "error", "-loop", "1", "-i", D("p_man_1"), "-i", v, "-t", "12", "-vf", "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720",
                        "-r", "25", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", talk], check=True)
    from studio import musicgen
    for n, s in (("溫馨木吉他", 40.0), ("溫馨木吉他短", 14.0)):
        f = os.path.join(TMP, n + ".wav")
        if not os.path.exists(f):
            musicgen.write("溫馨木吉他", s, f, 7)
    return dark, talk


def build(w, name, dark, talk):
    from studio.model import Clip, Project
    p = Project.new("16:9"); mt = p.main_track().id; at = next(t for t in p.tracks if t.kind == "audio")
    good = [os.path.join(TMP, n + ".jpg") for n in GOOD]
    fs = {"有毛病": good[:2] + [dark] + good[3:5] + [good[0]], "說話": [good[2], talk, good[4]]}.get(name, good)
    t = 0.0
    for f in fs:
        d = 12.0 if f == talk else 5.0
        p.clips.append(Clip("video" if f == talk else "photo", mt, t, d, f, src_len=d)); t += d
    def song(f, d, fade):
        p.clips.append(Clip("audio", at.id, 0.0, d, os.path.join(TMP, f + ".wav"), src_len=40.0 if d > 14 else 14.0, fade_out=fade, fade_in=0.5 if fade else 0.0))
    cs = [c for c in p.clips if c.track == mt]
    if name in ("好了", "有毛病", "拒絕過"):
        song("溫馨木吉他", 30.0, 2.0) if name != "有毛病" else song("溫馨木吉他短", 14.0, 2.0)
    if name == "好了":
        from studio.tpl2 import move_keys
        for i, c in enumerate(cs):
            c.motion = "慢慢放大"
            if i: c.trans, c.trans_dur = "淡入淡出", 0.6
        cs[0].anim_in, cs[-1].anim_out = "淡入", "淡出"
        tt = next(t for t in p.tracks if t.kind == "text")
        p.clips.append(Clip("text", tt.id, 0.0, 4.0, text="我們這一家"))
    if name == "拒絕過":
        cs[-1].anim_out = "淡出"
    p.media = list(fs)
    w.p = p; w.new_token(); w.sel = []; w.p_rev += 1; w.refresh_all() if hasattr(w, "refresh_all") else None
    if hasattr(w, "mind"):
        w.mind.here()
        if name == "拒絕過":
            w.mind.refuse(["AI 配轉場", "照片動起來"]); w.mind.goal = "給媽媽的溫馨影片"; w.mind.note("幫我看看", "他不要「AI 配轉場、照片動起來」")


def main(out=None):
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    from studio.app import MainWindow
    from studio import assistant as S, localai
    w = MainWindow(); w.close_start_page(); dark, talk = media()
    new = hasattr(w, "watch")
    eng = localai.Engine(os.environ["AV_LLM_EXE"], os.environ["AV_LLM_MODEL"]) if os.environ.get("AV_LLM_MODEL") else None
    if eng:
        t = time.time(); eng.start(); eng.chat(S.SYSTEM, "你好", n=1); print("開 AI＋讀功能清單", round(time.time() - t, 1), "秒", flush=True)
    R, cur, order, view = [], None, [], None
    only = os.environ.get("AV_ONLY_Q", "")
    part = os.environ.get("AV_PART", "")                    # 1、2、3、4 = 哪幾組（234 = 第二到四組），空白 = 全部
    todo = [x for k, xs in (("1", Q), ("2", Q2), ("3", Q3), ("4", Q4)) if not part or k in part for x in xs]
    for name, q, rule in todo:
        if only and only not in name + q: continue
        if name == "說話" and not os.path.exists(talk): print("（沒有語音，跳過）", q); continue
        build(w, name, dark, talk); order = [c.id for c in S.Facts(w).main]
        t, how, raw, no, look = time.time(), "程式", "", "", False
        if new:
            from studio import understand as U
            got = []
            w.watch.need(got.append)
            while not got: app.processEvents(); time.sleep(0.02)
            view = got[0]
            if name != cur: print("──", name, f"看片 {time.time() - t:.1f} 秒\n" + U.text(w, view), flush=True)
        cur = name; t = time.time()
        calls = S.quick(w, q)
        if calls is None and eng:
            how = "AI"
            raw = eng.chat(S.SYSTEM, S.user_text(w, q, "", view) if new else S.user_text(w, q), S.SCHEMA, 200)
            if new: calls, no, look = S.reply(w, raw, q, view)
            else: calls, no = S.parse(w, raw, q)
        calls = calls or []
        if new:                                             # 跟畫面上走的一樣：沒有根據的、已經好了的，不做
            if look and not calls or calls and calls[0].fn.name == S.LOOK:
                xs = U.ideas(w, view); top = [x for x in xs if x.level >= U.MUST][:4] or xs[:3]
                calls = [S.Call(S.FN[x.fn], list(x.who)) for x in top]; how += "＋看片"
            elif calls and not look:
                f = [U.fine(w, c, view)[0] for c in calls]; no = "；".join(x for x in f if x) or no
                calls = [c for c, x in zip(calls, f) if not x]
            calls = S.aim(w, calls, view)
        else: calls = [c for c in calls if not S.blocked(w, c)]
        ns = [c.fn.name for c in calls]
        who = sorted({order.index(i) + 1 for c in calls for i in c.who if i in order})
        ok = not (rule.get("none") and set(ns) - GO) and not (rule.get("any") and not set(ns) & set(rule["any"])) and not (rule.get("only") and (not ns or set(ns) - set(rule["only"]))) \
            and not (set(ns) & set(rule.get("no", ()))) and not ("who" in rule and who != rule["who"] and not (ns == ["找重複的"])) and not ("goal" in rule and new and rule["goal"] not in w.mind.goal) and not ("goal" in rule and not new)
        R.append(dict(film=name, q=q, ok=ok, how=how, got=ns, who=who, say=no, s=round(time.time() - t, 1), raw=raw))
        print("○" if ok else "✗", name, q, "→", ns, who or "", no, f"[{how} {time.time() - t:.0f}秒]", raw if not ok else "", flush=True)
    if eng: eng.close()
    keep = [r for r in R if r["ok"]]
    na = [r for r, (n, q, k) in zip(R, [x for x in todo if any(r["q"] == x[1] for r in R)]) if k.get("none")]
    print("總分", len(keep), "/", len(R), "｜不該動的", sum(r["ok"] for r in na), "/", len(na), "｜AI 平均秒數", round(sum(r["s"] for r in R if "AI" in r["how"]) / max(1, sum("AI" in r["how"] for r in R)), 1))
    if out: json.dump(R, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os._exit(0)


if __name__ == "__main__":
    main(*sys.argv[1:])
