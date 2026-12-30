"""剪片助手的文字工作（v6.2，全部在本機）：改字幕錯字、翻譯、片名、旁白、歌詞草稿、看懂錯誤。

改錯字有把關（safe_fix）：字數一樣、換掉的字讀音要一樣或很像、換的字不能太多 —— AI 想改寫句子就不算數。"""
from __future__ import annotations

import json
import re

from .assistant import tw

BATCH = 6
_P = re.compile(r"[\s，。！？、；：,.!?;:「」『』（）()…~～\-—\"'“”]")

FIX_SYS = ("你是字幕校對。字幕是電腦聽出來的，常常把同音字聽錯，例如「在」和「再」、「的」和「得」、「因該」要改「應該」。\n"
           "一句一句看：照整句的意思，哪個字用錯就換成同音的正確字。不要改寫、不要加字減字、不要動口語和標點。沒錯的不要列。\n"
           "例子：\n1 我們現在再家裡等你\n2 他跑得好快\n3 這個因該不貴吧\n→ {\"fix\":[{\"i\":1,\"t\":\"我們現在在家裡等你\"},{\"i\":3,\"t\":\"這個應該不貴吧\"}]}")
FIX_SCHEMA = {"type": "object", "properties": {"fix": {"type": "array", "maxItems": BATCH, "items": {
    "type": "object", "properties": {"i": {"type": "integer"}, "t": {"type": "string", "maxLength": 80}}, "required": ["i", "t"], "additionalProperties": False}}},
    "required": ["fix"], "additionalProperties": False}


def _sound(ch):
    try:
        from pypinyin import Style, pinyin
        return {re.sub(r"\d", "", x) for x in pinyin(ch, style=Style.TONE3, heteronym=True)[0]}
    except Exception:
        return {ch}


_NEAR = [("zh", "z"), ("ch", "c"), ("sh", "s"), ("ng", "n"), ("l", "n"), ("f", "h"), ("r", "l")]


def _near(a, b) -> bool:
    A, B = _sound(a), _sound(b)
    if A & B:
        return True

    def soft(xs):
        out = set()
        for x in xs:
            for p, q in _NEAR:
                x = x.replace(p, q) if p != "l" and p != "r" and p != "f" else (q + x[1:] if x.startswith(p) else x)
            out.add(x)
        return out
    return bool(soft(A) & soft(B))


def safe_fix(old: str, new: str) -> str:
    """可以接受的改法回傳新句子（標點、空白、換行照原本的），不行回空字串。"""
    new = tw(new.strip())
    if "臺" not in old:
        new = new.replace("臺", "台")
    a, b = _P.sub("", old), _P.sub("", new)
    if a == b or len(a) != len(b) or not a:
        return ""
    diff = [(x, y) for x, y in zip(a, b) if x != y]
    if len(diff) > max(2, len(a) * 0.35) or not all(_near(x, y) for x, y in diff):
        return ""
    it = iter(b)
    return "".join(ch if _P.match(ch) else next(it) for ch in old)


_ADV = "好|很|真|太|超|非常|不|比|滿|有點|這麼|那麼|更|特別|蠻"
_VERB = "玩吃跑跳唱笑哭說講走睡長寫畫拍煮做過飛游穿想看聽打開覺變"
RULES = [            # 有規律的同音字：程式抓比 AI 準（不需要模型）
    (r"因該", "應該"), (r"以經", "已經"), (r"阿[罵馬嘛]", "阿嬤"), (r"(?<=[我你妳他她它您咱])門(?!口|票|外|前|後|牌|鈴|鎖|戶|診)", "們"), (r"(?<=孩子|朋友|同學|老師|大人|客人)門(?!口|票)", "們"),
    (rf"(?<=[{_VERB}])的(?=(?:{_ADV})[\u4e00-\u9fff])(?!好[吃看喝聽玩像]|好朋友|好日子|好處|好人|很多|很少|不是|不只|不見|不同|不對|太太|真正|真的)", "得"),
    (r"(?<=[我你妳他她它們])得(?!到|了|去|走|回|先|要|等|趕|想|自己|知|很|好|意|獎|第|分|罪|把|跟|在|再|快)", "的"),
    (r"(?<![現正實存所好就都還人住站坐放不])在(?=見|一次|多|試|說一|看一|帶你|帶我|帶大|接再|也不|來一|一起(?:來|回|去))", "再"),
    (r"(?:(?<=現在)|(?<=現)|(?<=正)|(?<=實)|(?<=爸)|(?<=媽)|(?<=們)|(?<=我)|(?<=你)|(?<=他)|(?<=她)|(?<=都))再(?=[洗吃睡看家這那路車裡公學煮玩拍等哪海山外樓門旁上下忙做打唱跳寫畫花台東西南北飯醫])(?!看一|等一|做一|玩一|吃一|說|來)", "在"),
    (r"做(?=高鐵|火車|公車|捷運|船|飛機|計程車|遊覽車|車(?!子的)|纜車|下來|這裡|這邊|那邊|在(?:椅|地|沙發|旁|前|後|車)|月子)", "坐"),
    (r"坐(?=飯|菜|功課|家事|生意|人(?!少)|夢|蛋糕|手工|好(?:了|事|準))", "做"), (r"越來月", "越來越"), (r"長受|常壽(?!命)", "長壽"), (r"(?<=在)那(?=裡(?:啊|呢|嗎|$))", "哪"),
    (r"必竟", "畢竟"), (r"既使", "即使"), (r"既然如次", "既然如此"), (r"在接在厲", "再接再厲"), (r"以後在說", "以後再說"), (r"一但", "一旦"), (r"不家思索", "不假思索"), (r"迫不急待", "迫不及待"),
]


def rule_fix(line: str) -> str:
    """規則抓得到的同音字；沒改就回原句。"""
    for rx, to in RULES:
        line = re.sub(rx, to, line)
    return line


def fix_prompt(lines) -> str:
    return "\n".join(f"{i} {t.replace(chr(10), ' ')}" for i, t in enumerate(lines, 1)) + "\n→"


def fix_parse(lines, out) -> dict:
    """{第幾句（0 起）: 新句子}"""
    try:
        fs = json.loads(out).get("fix", [])
    except ValueError:
        return {}
    r = {}
    for f in fs:
        i = int(f.get("i", 0)) - 1
        if 0 <= i < len(lines) and (s := safe_fix(lines[i], f.get("t", ""))):
            r[i] = s
    return r


LANGS = {"英文": "自然、口語的英文", "日文": "自然的日文", "韓文": "自然的韓文"}


def trans_sys(lang) -> str:
    return (f"你是字幕翻譯。把每一句台灣中文字幕翻成{LANGS[lang]}，短、好唸，一句對一句，句數一定一樣，不要解釋。"
            "台灣家人的稱呼要翻對：阿嬤=Grandma、阿公=Grandpa、姑姑/阿姨=Auntie。")


def trans_schema(n) -> dict:
    return {"type": "object", "properties": {"t": {"type": "array", "minItems": n, "maxItems": n, "items": {"type": "string", "maxLength": 160}}},
            "required": ["t"], "additionalProperties": False}


WRITE_SYS = ("你是影片剪輯軟體裡的寫作助手，用台灣的繁體中文，口語、真誠、具體，寫看得到的畫面，不要成語堆疊、不要口號、不要喊口號式的結尾。"
             "只寫資料裡有的事，沒有的地名、人名、日期不要編。只給成品，不要說明。")
WRITE = {
    "想片名": ("想 3 個片名，每個 14 個字以內，一行一個，不要編號。", 120),
    "寫旁白": ("依照畫面順序寫旁白，一行一句，每句 10 到 20 個字，句數和畫面段數差不多（最多 8 句），連起來是一個溫暖的小故事。", 320),
    "寫歌詞": ("寫一首歌的草稿：先寫 [Verse] 四行，再寫 [Chorus] 四行，每行 7 到 12 個字，口語，每兩行押韻。", 320),
}


def material(app) -> str:
    """給 AI 的資料：檔名、拍攝日期、城市、畫面內容分類、字幕（不含照片本身和完整路徑）。"""
    import os
    from .guide import Facts
    f = Facts(app)
    rows = []
    try:
        from . import places
        from .tpl2 import exif_time
        from .smartfilter import topic
        from .ai_local import has_model
    except Exception:
        places = None
    import datetime
    for i, c in enumerate(f.main[:24], 1):
        nm = os.path.splitext(os.path.basename(c.path or ""))[0]
        bits = [nm if re.search(r"[\u4e00-\u9fff]", nm) else ""]
        if c.kind == "photo" and c.path and os.path.exists(c.path) and places:
            try:
                t = exif_time(c.path)
                bits.append(datetime.datetime.fromtimestamp(t).strftime("%-m 月 %-d 日") if t and os.name != "nt" else
                            (lambda d: f"{d.month} 月 {d.day} 日")(datetime.datetime.fromtimestamp(t)) if t else "")
            except Exception:
                pass
            for fn in (lambda: places.place_of(c.path), lambda: topic(c.path) if has_model("clip") else ""):
                try:
                    bits.append(fn() or "")
                except Exception:
                    pass
        s = "、".join(b for b in bits if b)
        rows.append(f"{i} {s or ('影片' if c.kind == 'video' else '照片')}")
    subs = " / ".join(c.text.replace("\n", " ") for c in f.subs[:20])
    titles = " / ".join(c.text.replace("\n", " ") for c in f.titles[:4])
    return (f"專案名稱：{app.p.name}\n" if app.p.name not in ("", "未命名專案") else "") + "畫面依序：\n" + "\n".join(rows) \
        + (f"\n標題：{titles}" if titles else "") + (f"\n字幕：{subs}" if subs else "")


# ---------------------------------------------------------------- 工作失敗：先用程式認得的說法，再問 AI
KNOWN = [
    (r"No such file|FileNotFound|找不到.*檔|cannot open|不存在", "有一個照片或影片的檔案找不到了，可能搬家、改名，或隨身碟拔掉了。", "找回不見的素材", "relink_media"),
    (r"No space left|磁碟空間|disk full|ENOSPC", "硬碟滿了，存不下。先清出一些空間，或在匯出頁把「保存至」改到別顆硬碟。", "打開匯出頁", "_go_export"),
    (r"Permission denied|拒絕存取|Access is denied|WinError 5|WinError 32", "這個檔案正被別的程式打開，或這個資料夾不能寫入。把播放器關掉，或換一個資料夾再試一次。", "打開匯出頁", "_go_export"),
    (r"MemoryError|out of memory|記憶體不夠|CUDA.*memory|allocate", "電腦的記憶體不夠了。先關掉一些程式（瀏覽器最吃記憶體）再試一次。", "", ""),
    (r"上網|urlopen|getaddrinfo|timed out|連不上|SSL|HTTP Error|Max retries|ConnectionError", "網路連不上，或你選了不要上網。這一步需要網路，其他功能不受影響。", "", ""),
    (r"Invalid data found|moov atom|could not find codec|損壞|不能解碼", "有一個影片或聲音的檔案壞掉、沒有錄完，或格式太特別，讀不出來。換一個檔案就可以。", "找出有問題的素材", "relink_media"),
]


def explain(msg) -> tuple:
    """(白話說明, 按鈕, 方法)；不認得回 ("", "", "")。"""
    for rx, say, b, m in KNOWN:
        if re.search(rx, msg or "", re.I):
            return say, b, m
    return "", "", ""


EXPLAIN_SYS = ("你是影片剪輯軟體「影音工坊」的助手。使用者是長輩，看不懂程式的錯誤訊息。"
               "用兩句白話說：大概發生什麼事、可以先試什麼。不確定就老實說不確定。不要用英文和專有名詞，不要叫他重灌電腦。60 字以內。")
