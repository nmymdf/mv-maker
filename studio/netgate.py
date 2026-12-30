"""上網前一定先告訴剪片的人（v6.2，Archie 12/30 的規則）。

程式裡每一個會連網的地方，連之前都要呼叫 check(代號)。還沒得到同意就當場問（在背景工作裡也會先停下來等回答）；
說「不要」就丟出 Refused，什麼都不會送出去。smoke 會掃原始碼：有人加了連網卻沒有先 check 就算測試失敗。
設定「上網」可以選「全部不要」，那就連問都不問，一律不連。"""
from __future__ import annotations

import threading
import time

# 代號 → (要做什麼, 連到哪裡, 會送出什麼, 同意一次管多久：秒，0 = 每次都問)
ITEMS = {
    "model": ("下載 AI 模型（只要一次，之後不用網路）", "GitHub／HuggingFace", "不會送出你的照片、影片或文字", 3600),
    "whisper": ("下載「聽聲音」的 AI 模型（只要一次，之後不用網路）", "HuggingFace", "不會送出你的聲音或影片", 3600),
    "cuda": ("下載顯示卡加速檔（約 1 GB，只要一次）", "PyPI（NVIDIA 官方套件）", "不會送出任何資料", 3600),
    "brain": ("下載剪片助手的 AI 模型（只要一次，之後不用網路）", "HuggingFace", "不會送出任何資料", 6 * 3600),
    "update": ("看有沒有新版、下載更新", "GitHub", "不會送出你的照片、影片或文字", 3600),
    "tts": ("用網路上的聲音把文字唸出來", "微軟的語音服務", "會送出你輸入的那段文字", 0),
    "claude": ("把這支影片交給 Claude 看", "Anthropic（Claude API）", "會送出影片縮圖、字幕和你寫的要求", 0),
    "claude_song": ("請 Claude 寫歌", "Anthropic（Claude API）", "會送出你寫的歌曲要求", 0),
}


class Refused(RuntimeError):
    pass


class Busy(Refused):
    """上一個「可以上網嗎」還沒回答，這次先不連（主視窗不可以停下來等，會整個卡死）。"""


_ok: dict = {}
_ask = None                     # fn(代號, 補充說明) -> bool；主視窗設定，任何執行緒都可以呼叫
_told = None                    # fn(代號)：正在連網時在畫面上說一聲
_lock = threading.Lock()
off = False                     # 設定「全部不要上網」


def setup(ask, told=None):
    global _ask, _told
    _ask, _told = ask, told


def grant(key):
    """剛剛已經問過、對方同意了（例如下載模型的確認）。"""
    _ok[key] = time.time() + max(120, ITEMS[key][3])


def text(key, extra="") -> str:
    what, where, sends, _ = ITEMS[key]
    return f"這一步要上網\n\n要做的事：{what}{'　' + extra if extra else ''}\n連到哪裡：{where}\n會不會送出東西：{sends}\n\n可以上網嗎？"


def check(key, extra=""):
    """連網之前呼叫。沒有主視窗（命令列工具）時不擋。"""
    if off:
        raise Refused("設定裡選了「全部不要上網」，所以沒有連網。要用這個功能，請到「設定 → 上網」改成「每次先問我」")
    if _ask is None:
        return
    if _ok.get(key, 0) < time.time():
        # 背景工作握著鎖等主視窗回答；主視窗再來等這個鎖，兩邊互等就凍住了 → 主視窗拿不到就先不連
        if not _lock.acquire(blocking=threading.current_thread() is not threading.main_thread()):
            raise Busy("上一個要不要上網的問題還沒回答，先回答那一個再試一次")
        try:
            if _ok.get(key, 0) < time.time():
                if not _ask(key, extra):
                    raise Refused("你選了不要上網，所以沒有做這一步")
                if ITEMS[key][3]:
                    grant(key)
        finally:
            _lock.release()
    if _told:
        _told(key)
