# 影音工坊 專案檔（.avproj）規格

給 Claude 在對話裡幫爸爸做影片時照著寫。App 用「檔案 → 開啟 Claude 做的專案…」打開，每一段都能改，改好自己輸出。

## 規則（一定要遵守）
1. **只在爸爸給的資料夾裡做事**。專案檔存在那個資料夾裡，檔名 `Claude做的_月日_時分.avproj`（或爸爸指定的名字）。
2. **路徑一律寫 `"./相對路徑"`**（相對專案檔所在資料夾，斜線用 `/`），例如 `"./照片/IMG_0012.jpg"`。資料夾搬家、換磁碟機也打得開。
3. **最好的做法是用程式產生**，不要手寫 JSON：
   `python tools/claude_build.py <資料夾> [--template 範本] [--style 風格] [--length 約 1 分鐘] [--title 標題] [--ratio 9:16]`
   它跟 App 的「★ 自動成片」是同一套程式（看素材、看音樂、挑範本、副歌放精華、統一色調、章節、音效）。
   想要更細的調整：在 Python 裡 `Project.from_json(text, 資料夾)` 讀回來，改 `p.clips`，再 `p.to_json(資料夾)` 存回去。
4. 名稱（轉場、特效、濾鏡、文字樣式、字卡、元素、音效、範本…）只能用 `docs/VOCAB.md` 裡有的；打錯 App 會當成「無」。
   改了程式要重產：`python tools/dump_vocab.py`。
5. 寫上 `"made_by": "Claude"` 和 `"note"`（一兩句說明做法），App 開啟時會顯示。

## 結構
```json
{
  "name": "桂林之旅", "aspect": "16:9", "width": 1920, "height": 1080, "fps": 30,
  "made_by": "Claude", "note": "範本「拍立得回憶」，副歌放笑臉照片",
  "media": ["./照片/a.jpg", "./歌/桂林好風光.mp3"],
  "tracks": [{"id": "v1", "kind": "video", "name": "影片 1"}, {"id": "a1", "kind": "audio", "name": "音樂"}],
  "clips": [
    {"kind": "photo", "track": "v1", "start": 0.0, "dur": 3.2, "path": "./照片/a.jpg",
     "trans": "撕紙", "trans_dur": 0.6, "sig": "拍立得掉落", "sig_text": "那年夏天",
     "keyframes": [{"t": 0, "scale": 1.0}, {"t": 3.2, "scale": 1.08}]},
    {"kind": "audio", "track": "a1", "start": 0.0, "dur": 180.0, "path": "./歌/桂林好風光.mp3", "volume": 1.0}
  ]
}
```
- `kind`：video / photo / audio / text / card / element / sticker / color / adjust。
- 時間都是秒。`start` = 在時間軸上的開始，`dur` = 長度；影片另外有 `src_in`（從原檔第幾秒開始）、`speed`。
- 軌道：影片軌編號越大越上層；字卡、文字放 text 軌；音效放另一條 audio 軌。
- 完整欄位見 `docs/VOCAB.md` 最後的「Clip 欄位」，預設值見 `studio/model.py` 的 `Clip`。

## 常用招式對照（我在對話裡會做的，App 裡都有）
| 想做的效果 | 欄位 |
|---|---|
| 照片推拉運鏡 | `keyframes`（t, scale, x, y, rot, opacity） |
| 轉場 | 後一段的 `trans`、`trans_dur`、`trans_at`（0＝從後一段開頭開始、0.5＝接縫正中間、1＝到接縫剛好換完；不寫＝0） |
| 招牌鏡頭 | `sig`、`sig_text`、`sig_t`、`sig_n` |
| 爆款場景（v3.2） | `scene`、`scene_media`（素材清單，可用 "./相對路徑"）、`scene_text`（用 \| 分段）、`scene_beat`（一拍秒數）、`scene_faces`（每張的人臉位置 [x,y]） |
| AI 3D 照片 / 人物特效 | `photo3d`、`photo3d_amount` / `person_fx`、`person_color` |
| 濾鏡、調色 | `filter`、`filter_amount`、`lut`、`brightness`、`contrast`、`saturation`、`temperature` |
| 變速、倒轉、定格 | `speed`、`curve_name`、`reverse`、`freeze` |
| 字幕、大字 | kind=text：`text`、`text_style`、`text_in`、`text_out`、`text_loop` |
| 片頭片尾字卡 | kind=card：`card`、`text`（一行一個欄位） |
| 光效、粒子、邊框 | kind=element：`elem`、`blend`、`opacity` |
| 音效 | kind=audio，`path` = `studio.sfx.sfx_path(名稱)` 產生的 wav（用程式建專案時自動處理） |
