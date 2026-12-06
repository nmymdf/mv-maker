# Claude 在對話裡幫爸爸做影片（做法一）

1. 爸爸在 Claude 桌面版「＋ → 加入資料夾」只加入素材資料夾（例如 `E:\桂林之旅`），跟 Claude 說「做影片」。
   **只碰這個資料夾**：讀素材、寫回專案檔；其他地方一律不碰。
2. Claude 用 `device_list_dir` 看清單，`device_stage_files` 把素材複製到雲端工作區
   （一次最多 50 個檔、單檔 400MB；影片太大就先挑要用的，或請爸爸先用 App 的「代理檔」）。
3. 在雲端工作區（clone 這個 repo）跑：
   `python tools/claude_build.py /mnt/user-data/uploads/<資料夾> --title … [--template …] [--length …] [--ratio …]`
   需要時再用 Python 讀回 `.avproj` 細修（看過素材畫面後換順序、改字卡文字、指定招牌鏡頭）。名稱查 `docs/VOCAB.md`。
4. 用 `studio.export` 先輸出一支小的預覽 MP4 傳到對話給爸爸看（可選）。
5. 把 `.avproj` 寫回爸爸的資料夾（`device_commit_files`）。路徑全是 `./相對路徑`，內附字型與音效是 `data:` / `sfx:` 名稱，
   在爸爸電腦上會自動找到。
6. 爸爸：影音工坊「檔案 → 開啟 Claude 做的專案…」→ 選那個資料夾 → 修改 → 輸出。

規格：`docs/PROJECT_FORMAT.md`。只用 Pro 訂閱，不用 API 金鑰。


## v3.4：資料夾沒有音樂
加 `--gen-music auto`（或指定風格：輕快流行、感人鋼琴、電子卡點、電影史詩、復古 Lo-fi、溫馨木吉他），會在爸爸給的資料夾裡產生 `配樂_風格.wav` 再做專案。產生的配樂沒有人聲，不要跑歌詞辨識（--lyrics none）。
爆款範本（docs/VOCAB.md「爆款範本」）也可以用 --template 指定，例如 `--template 跨年倒數`。
