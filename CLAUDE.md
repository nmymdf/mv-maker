# 影音工坊（原 MV 製作工具）— 給 Claude 的專案說明

**先讀 https://github.com/nmymdf/READFIRST(README.md 與其他檔案):家族 App 的分工與規則。**
這份只寫這個 App 自己的事。

## ★ 搬家存檔 2026-12-30(接手的人先讀這一段)

### 現在做到哪裡
| 版本 | 在哪裡 | 狀態 |
|---|---|---|
| **v6.1.0** | `main`、`exe` 分支 | 已發布,12/26 已把 zip 傳給 Archie(372,426,822 bytes,SHA256 對過) |
| **v6.2.0 剪片助手** | **`wip59` 分支,還沒合併到 `main`** | 程式寫完、測試通過;**沒有打包、沒有發布、Archie 還沒試過** |

- 所以 `main` 的程式是 v6.1,但這份說明已經寫到 v6.2。要看或接著改 v6.2,先切到 `wip59`(它包含 `main` 的全部內容)。
- **推 `main` = 打包 + 發布**。每一次都要 Archie 明白說可以(v6.1 那次的「好」已經用掉了)。只改文件時 commit 加 `[skip ci]`。
- 開發分過兩個對話,最早是「MP4 生成」,另一個是排程「影音工坊每日自動加強」。12/30 核對過分支:兩邊的程式都已在 `main`,只有 v6.2 還在 `wip59`。
  - `dev`:只比 `main` 多一行「v5.6.0 已發布」的說明,這次補進本檔。**舊的,不要在上面接著做**。
  - `gputest`、`fetch-*`:一次性的測試與下載工作,不用合併。`assets*`、`testmedia`:下載結果。
  - `ffmpeg-bin`、`exe` **不能刪**(打包和一鍵更新要用)。
- 兩個舊排程(每日自動加強到 12/18、Filmora 介面＋GPU)都已停用,沒有影音工坊的排程在跑。

### v6.2.0 還沒做完的(照這個順序)
1. **打包進 exe 的 AI 引擎還沒驗證。** `build.yml` 已加「抓引擎」和 `--add-data "llm;llm"`,但這個 workflow 只在推 `main` 時跑,一次都沒跑過。
   要確認:打包後 `_internal/llm/llama-server.exe` 真的在、`localai.find_engine()` 在 exe 裡找得到、開得起來、關程式後不留下行程。
   已經確認的只有「用 Python 跑」:`test-ai.yml` 在 Windows + 4B 兩次都成功(引擎 b13810 Vulkan 版,約 31MB,約 3 秒開好,答對,沒有殘留行程)。
2. **26B 沒有在 Archie 的電腦用影音工坊跑過**（他電腦的速度是大總管轉述的，見最下面「本機 AI 換成 26B」）。太慢就老實告訴他，**不要自己換別的模型**。
3. **在程式裡下載模型**(14.4GB、續傳、核對 sha256)沒有真的從頭下載過一次。HuggingFace 在雲端遇過 429(太多次要求)。他也可以直接選已經有的檔案。
4. **雲端說明書還是 v6.1**：要補的兩章草稿 2027-01-01 寫好了（專案檔案「說明書草稿」，文字同 `data/manual/manual.md`），**發布 v6.2 時才放上線**。程式裡的說明書已補好文字和剪片助手截圖（`tools/manual_shots.py` 有 assistant 這一張）。
5. v6.2 完整 smoke 只跑過深色 1600×1000(含匯出,沒有錯);淺色 1366×768 只跑過 `s_v62`。`tools/fuzz.py` 2027-01-01 用分支的程式跑過：快速鍵三組各 200 步、剪片助手（`AV_FUZZ_AI=1`）四組 45 步，都沒有問題；防手震、語音轉字幕、歌詞對時間、智慧濾鏡、改錯字、翻英文沒有放進助手亂按（要模型或很久）。
6. 授權文字 2027-01-01 補好：官方壓縮檔只附 LLVM OpenMP 的，沒有 llama.cpp 自己的，所以放在 `data/licenses/llama.cpp/`，`tools/get_engine.py` 會一起放進 `llm/`；說明書「遇到問題怎麼辦」最下面有寫。**換引擎版本時要重看授權。**
7. 剪片助手沒有語音輸入,只能打字;9B 看圖片沒有測(雲端記憶體不夠),分類照片繼續用 CLIP。
8. 範例的姓名、住的地區 2027-01-01 換成虛構的（陽光爸爸、星星、花蓮…；作者 ArchieKUO 是署名，保留）。以後新的範例也用虛構的。
9. `README.md` 的功能和數量 2027-01-01 更新過；數量不算「無」。

### 下一步
1. 先問 Archie 可不可以把 v6.2 推到 `main` 打包(12/30 問過,他先請我存檔,**還沒有答應**)。
2. 他答應後:`git merge --ff-only origin/wip59` 進 `main` → 推 → 等 CI(約 50 分鐘)→ 驗證上面第 1 點 → 合併 zip、對 SHA256 → 直接傳到對話。
3. 補雲端說明書;請他試剪片助手,記下 9B 回答要幾秒、匯出時 AI 有沒有讓位、右下角小卡片會不會太煩。
4. 還在等他:**說明 → 顯示卡狀態 → 複製這一頁**,貼回來才知道他的電腦實際怎麼分工(很早就請過,還沒收到)。
5. 沒有趕的新功能;想到的放 `docs/TODO.md`(F11、F79 是隨時可加的)。

### Archie 決定過的事(不要重問)
**本機 AI(12/30)**
- 電腦上**只有一個模型**：2027-01-01 Archie 說「紫微、小管家、影音工坊的本機 AI 都確定換成 Gemma 4 26B」＝ `gemma-4-26B_q4_0-it.gguf`（14,439,363,584 bytes），三個程式共用，不重複下載。以前的千問 9B 檔案是他的，**不要刪、不要動**；下面寫 9B 的成績都是以前的。
- 小管家和紫微永遠不上網。影音工坊需要上網時,**連線之前先告訴剪片的人**連到哪裡、會不會送出東西,同意才連;預設也不自動看新版。
- **AI 只提議,他按了才動**。他覺得這點還可以商榷,說「先這樣做」;他沒有再說之前不要改成自動動手。
- **匯出時 AI 先讓位**,匯出完再回來。
- AI「要成為助力,不要變成阻力」;新手卡住時要自己出來協助,甚至幫忙做。所有提醒要能一次關掉(使用指引開關)。

**做影片**
- 他給一個資料夾,Claude 只能在那個路徑裡工作,交出 App 能打開的 `.avproj`,他自己改、自己輸出。**Claude 用的每個技巧,App 裡都要有**。
- App 自己的自動剪輯(不靠 AI)也要做到一樣好。歌詞一定要對準歌。照片**不能只是一張一張放**,要有運鏡、3D、柔光、轉場。
- 不付 API 的錢:只用 Claude Pro(交換包、複製貼上)和本機 AI。
- 只用合法來源;不從 Suno 背後抓 MP3。素材用 CC0、官方 API 或程式自己畫。

**App 的樣子**
- 照 Filmora(他用得很熟,「經典」版面),工作區要大、字的大小可以調;左右寬度比例照 Filmora。
- 時間軸上能顯示的都要畫出真正的樣子。素材縮圖每張不同、要好看、滑鼠移上去會動。
- 要能在**別人的電腦**用:自動看顯示卡(任何廠牌、高低階)和記憶體來分工,盡量用顯示卡。
- 使用指引要教**剪片技巧和方法**,不是介紹「這裡是素材區」。

### 他不喜歡的、失敗過的
- 首頁空空的、只有靜止圖片、按了沒帶他進去做 → v6.1 改成九格會動的影片,按下去直接開始做。
- 範本「陽春」、每款長得像、畫面鈍、按鈕被切、一直捲 → 改版前先看下面版本紀錄怎麼解決的。
- 讓 AI 直接寫時間軸指令:9B 六題有兩次把照片全部刪掉。→ **AI 只能從功能清單挑**,由程式說明、執行、核對,片段不見自動還原。
- 讓 AI 自己多加步驟或編數字 → `said()`:話裡沒有的就丟掉。
- 小模型寫的歌詞、旁白只能當草稿,要感人的用 Claude。改錯字一定逐句給人打勾(規則 + 9B 是 46/50,不是全對)。
- 功能名稱的片段(「AI」「3D」)拿來比對會聽錯 → 只比對完整名稱和 WORDS 的說法。
- 剛產生配樂就「剪接點對拍」會失敗 → 要先等拍子分析完。
- ffmpeg 9 讓 GTX 10 系列不能用顯示卡匯出 → 固定 8.1。
- 兩個執行緒同時用 OpenCV 偵測器、或同時開 OpenGL,Windows 上程式會直接關掉 → 要上鎖。

### 怎麼測剪片助手
- 考試:`AV_LLM_EXE=引擎 AV_LLM_MODEL=模型 python tools/eval_assistant.py`。12/30 成績(含程式規則):9B 100/103(舊題 29/29、新題 38/38、沒看過的 33/36)、4B 95/103。
  不接模型只靠規則是 68/103(22/29、33/38、13/36)。改 WORDS、FNS 或提示詞以後要重考。
- 改錯字考試 `tools/eval_typos.py`、實際畫面截圖 `tools/shot_assistant.py`(都在 `wip59`)。
- 環境變數不會留到下一個指令,每次都要一起寫。

## 這是什麼
Windows 多軌剪輯軟體「影音工坊」(參考 Filmora / 剪映):多軌時間軸、轉場、濾鏡、特效、文字花字、關鍵影格、變速倒轉定格、
子母畫面、綠幕/人像去背、只剪音樂模式、本機 AI(人聲分離、語音辨識字幕、歌詞自動對時間、節拍、自動調色、防手震、
人臉追蹤裁切、靜音/場景偵測、文字轉語音)、Claude(AI 交換包 + API)、一鍵做 MV。比例 16:9 / 9:16 / 1:1 / 4:3 / 3:4 / 21:9。
入口 `main.py` → `studio.app.main`。舊的 MV 製作工具程式碼在 `mvmaker/`(引擎函式仍被共用)。Archie(舊文件寫的「爸爸」就是他)自己用,也要能在別人的電腦上用。

## 分工
- Windows:爸爸與他的 Claude,本 repo `main` 分支。
- **iPhone 版:不需要**。

## 技術(影音工坊 studio/)
- `model.py` 專案/軌道/片段/復原;`engine.py` 合成引擎(預覽與輸出共用);`fx.py` 濾鏡特效轉場混合;`text.py` 花字;
  `audio.py` 混音(ffmpeg filter graph,含自動降低背景音樂);`export.py` 多核心分段輸出;`proxy.py` 倒轉/防手震暫存檔;
  `ai_local.py` 本機 AI(模型第一次用時從 GitHub / HuggingFace 下載到 %LOCALAPPDATA%\影音工坊\models);
  `ai_claude.py` 交換包/API/剪輯指令;`timeline.py` 時間軸;`preview.py` 預覽;`props.py` 屬性表(Excel 式);
  `library.py` 左邊面板;`audiomode.py` 只剪音樂;`app.py`+`app_actions.py`+`app_ai.py` 主視窗;`smoke.py` 自動測試。
- 本機測試:`QT_QPA_PLATFORM=offscreen AV_SMOKE=1 AV_DEMO=範例資料夾 AV_EXPORT_TEST=1 AV_AI_TEST=1 python main.py`

## 舊版技術(mvmaker/)
- Python 3.12 + PySide6(介面)、OpenCV / Pillow / numpy(畫面合成)、ffmpeg(讀影片、編碼輸出)。
- `mvmaker/core.py`:資料、時間格式、歌詞檔、時間軸規劃(`build_plan`),`VERSION` 在這裡。
- `mvmaker/media.py`:照片動態、影片讀取、字幕、`Composer`(依時間產生畫面)、`export`。
- `mvmaker/autopick.py`:自動挑片段(清楚、亮度、晃動、人臉、換場景)。
- `mvmaker/ui_table.py`:Excel 式表格,整個 App 只用這一種輸入方式。
- `mvmaker/app.py`:主畫面。`mvmaker/smoke.py`:自動測試截圖。

## 爸爸的介面規則(一定要遵守)
- 繁體中文、大字(13pt 以上)、作者「作者:ArchieKUO」金色斜體 + 版本號在右上角。
- 輸入像 Excel:平常只顯示文字,正在輸入的那一格才出現下拉;點一下或 Tab 開始輸入;下拉要再點一下或按 ↓ 才打開,↑↓ 不換值;Enter 確定並跳下一格;滾輪絕對不能改值;空白輸入列在最下面,填完自動存;錯誤標紅不存。
- 數字靠右;批次動作先勾選再按按鈕;刪除前確認;不跳大的輸入視窗。
- 顏色跟著 Windows 深色/淺色模式。版面要對齊、置中、完整。
- 改畫面前先給爸爸看示意圖。

## 打包與交付
- push 到 `main` → GitHub Actions(`.github/workflows/build.yml`)在 Windows 上:測試(含實際輸出 MP4)→ PyInstaller 打包資料夾版 → 再用打包好的 exe 測一次 → 壓成 `AVStudio_v版本.zip`(v0.1.x 是 `MVMaker_v版本.zip`)放到 `exe` 分支(超過 95MB 會切成 `.part00`、`.part01`…,下載後用 `cat` 合併並對照 `SHA256.txt`)。
- 交付:把 zip 下載後直接傳到對話給爸爸,不要只給連結。檔名一定帶版本號。
- 範例素材用 `python tools/make_demo.py 資料夾`(會產生歌、影片、照片、歌詞、語音)。

## 目前狀態(每次改版更新)
- v0.1.0:第一版。選歌、匯入歌詞、邊聽邊標記、素材表(開始/結束/秒數/星號/原音)、自動挑片段、風格設定、預覽播放、輸出橫直式 MP4、專案自動存檔(存在歌曲旁邊 `歌名.MV專案.json`)。
- v0.1.1:txt 歌詞沒有時間 → 匯入時依字數先平均排上時間(灰色斜體 = 估計,標記或手改後變正式);播放器改成 `mvmaker/player.py`:Qt 播放器 2.5 秒沒動就自動改用 ffplay(環境變數 `MV_FFPLAY=1` 可強制);狀態列放大,警告黃底、錯誤紅底。
- v0.2.0(2026-12-02 交付):改成「影音工坊」多軌剪輯軟體(見上)。exe 名稱 AVStudio.exe,zip 名稱 AVStudio_v版本.zip(約 276MB)。
- v0.3.0:速度曲線(`speed.py`,9 種預設 + 拖曳編輯)、音量線(時間軸「音量線」模式)、進階調色(`color.py`:曲線、HSL、色輪、LUT 10 種內建 + .cube、色彩比對、美顏、天空替換;右邊「調色」分頁 `colorpanel.py`)、
  調整圖層(kind="adjust")、進出場動畫(影片照片貼圖)、關鍵影格緩動、逐字跳色字幕、磁吸主軌(插入)、群組、分割畫面、全螢幕預覽、4K 預覽代理檔、
  AI:畫質增強(data/realesr-general-x4v3.onnx)、影片去背 RVM、AI 人聲降噪(data/sh.rnnn arnndn)、平滑慢動作(minterpolate)、動態追蹤、精華短片、更多 Claude 翻譯任務;
  貼圖 30 種(`stickers.py`)、範本 8 種(`templates.py`)、錄螢幕(gdigrab)、錄鏡頭。主視窗新動作在 `app_more.py`。
- v0.3.1:顯示卡加速(`gpu.py`,爸爸是 GTX 1050 Ti 4GB):AI 模型用 onnxruntime-directml(DXGI 找顯示卡,選 VRAM 最大的非 Intel;出錯自動改 CPU);
  語音辨識用 CUDA:第一次用時問爸爸要不要下載約 1GB(只從 PyPI 的 nvidia-cublas-cu12 12.9.1.4 / nvidia-cudnn-cu12 9.10.2.21 抓需要的 DLL,
  cuDNN 版本必須等於 ctranslate2 4.9.1 內附的 cudnn64_9.dll,所以 workflow 固定 ctranslate2==4.9.1),存到 %LOCALAPPDATA%\影音工坊\cuda;
  輸出預設「自動」用 NVENC/QSV/AMF,分段直接用顯示卡編碼、最後不再重新編碼(以前選顯示卡最後還是用 CPU 重編);編碼器開不起來就改 CPU。
  畫面合成仍是 CPU。說明視窗最下面有顯示卡狀態。CI 沒有顯示卡,GPU 路徑沒在 CI 測過。
- v0.4.0:大量模板與素材(全部程式即時畫,沒有外部檔案):`elements.py` 元素 105 種(kind="element",光效/粒子/邊框/箭頭標示/裝飾/背景);
  `cards.py` 字卡 68 種(kind="card",片頭標題/電影片頭/電影片尾名單(片尾畫面縮小名單會先縮小下面畫面)/人名條/地點日期/倒數章節/說明標註/社群提醒/引言,
  text 一行一個欄位);`textanim.py` 逐字進場 26、逐字出場 18、循環 22(+整句動畫,Clip.text_loop,`text.render_text_anim`);
  `fx2.py` 轉場 +42(共 72)、特效 +37(共 57)、濾鏡 +32 分類(共 53);`sfx.py` 音效 56 種(合成 wav);
  `templates.py` 風格範本 30 + 一鍵成片 15(`build_quick`);`subs.py` 字幕檔 SRT/VTT/LRC/ASS/TXT 與批次處理、`subpanel.py` 右邊字幕表(Excel 式,字幕表打開時上方區域自動變高);
  左邊新頁 音效/字卡/元素,分類用「分類：全部 ▾」選單按鈕,`library.AnimGrid` 滑鼠移上去播放動畫。
- v0.4.1:修正「範本」頁按鈕沒反應(一鍵成片與風格範本的副檔名判斷 set+set 錯誤);時間軸空白時套風格範本會問要不要把素材依序排上去;換範本會先拿掉上一個範本加的片頭片尾元素(Clip.auto="範本")不再越疊越多;smoke 新增 s_ui_buttons 真的去按範本頁按鈕。
- v0.5.0(爸爸說「操作超鈍、不像 Filmora」後的大改):
  預覽改背景執行緒 `render.py`(RenderWorker,只算最新要求;播放/拖曳用 0.6 倍低解析度,停 0.22 秒補清晰;專案用 p_rev 版本號才 deepcopy);
  時間軸:←→ 有選片段就移動片段(Shift 1 秒,Ctrl 改移播放頭)、↑↓ 跳剪接點、點空白選取(app.sel_gap)按 Delete 接起來、
  軌道標頭第 4 顆垃圾桶刪軌、最下面「＋ 加軌道」列、拖到最下面開新軌、右鍵標頭軌道選單、工具列改 Filmora 式(復原重做/分割/刪除/波紋/裁切/變速/倒轉/定格/分離音訊/標記 + 縮放滑桿,滑桿滾輪無效);
  左邊全部改 `fxgrid.FxGrid`(會動的縮圖,背景 StripWorker 用 `demo.py` 真引擎算 10 張循環;點一下中間 DemoView 示範、雙擊套用、拖到片段上套用;素材點一下也預覽);
  `demo.py` 三張程式畫的示範照片(cache/demo_v1);版面「版面 ▾」預設/大預覽/大時間軸/大素材區、隱藏左右、記住分隔線(QSettings layout_sizes);
  字體大小 最小~特大(theme._scale_pt 連 px 留白一起縮,預設「小」0.86)、介面縮放 QT_SCALE_FACTOR(重開生效);
  輸出:一鍵預設 PRESETS、位元率 BITRATES、聲音品質、MKV、只要聲音(AUDIO_ONLY)、480p;修正輸出解析度被改回專案值的 bug;
  素材清單拖曳修好(setMovement(Static) 會關掉 dragEnabled,要在之後再開);複製效果/貼上效果(Ctrl+Alt+C/V);一鍵成片後清掉空軌並重新編號;
  smoke 加看門狗(AV_STEP_LIMIT/AV_TOTAL_LIMIT)與進度檔、s_v5_ui 模擬真人操作。
- v0.6.0(爸爸說範本「很陽春、沒有專業範本的 feel」):`tpl2.py` 範本引擎 2.0,43 個專業範本 13 類(PRO / PRO_CATS),
  每個是分鏡劇本 P(...):slots(幾拍,("C3",4)=拼貼)、moves(關鍵影格運鏡 move_keys)、trans(轉場, 拍數)、hits(閃白/閃黑/震動/故障/RGB/光速線/漏光,放在影片 5 軌)、
  speeds(speed.PRESETS 變速)、grade(濾鏡/LUT/對比…)、overlays(元素+混合)、frame、pre/title/outro 字卡、words 大字卡點(片頭播完才出現)、chapter;
  build_pro(...) 清掉時間軸重排,片段 auto="專業範本";一鍵完成聰明準備 smart_analyze(影片 analyze_video 找精彩段 best_window、照片分數/人臉/dhash/EXIF 時間)+ smart_order;
  範本頁「一鍵成片」分頁改用 PRO(kind="pro",app_more.pro_film),舊 QUICK 還在程式裡;demo.py 示範照片增加到 8 張(samples_all)。
- v0.7.0(爸爸要「音樂節奏、字幕、放大縮小、最新酷炫畫面」):`fx3.py` 14 種節拍脈衝特效(PULSES,接在 fx.apply_effect、加進 EFFECTS)+ dir_blur/zoom_blur;
  引擎動態模糊 Clip.motion_blur(關鍵影格快速移動時方向/縮放模糊);tpl2 新增分割 S2/S3、四宮格 G4、子母畫面 PIP(_layout_slot、_cover_crop)、
  P(pulse=(效果, 每幾拍), mblur, sub_style, sub_anim, lyric),節拍脈衝 = 影片 5 軌很短的調整圖層,重擊改到 6 軌,疊加 6+k、畫框 12;
  PRO 增加到 62 個(新類別 分割拼貼、歌詞 MV),舊範本照類別補脈衝;add_subtitles(歌詞大字置中或下方卡拉OK,whisper 逐字時間轉 _word_marks);
  pro_film:素材有 .lrc/.srt/.vtt/.ass(或同名 txt)就當字幕,沒有就問要不要 AI 聽歌詞(transcribe small)。smoke 的 confirm 對「歌詞」回 False。
- v2.0.0:專業字型 + AI 立體 + 素材包。`tools/get_fonts.py` 從 google/fonts 抓 15 套 OFL 字型到 data/fonts(不進 git,workflow 先跑再打包;約 72MB),
  `fonts.py`(BUNDLE、可變字重用 "path#weight"、truetype)、text/cards/stickers 都用它,TEXT_STYLES +10;
  `ai3d.py`:AI 3D 照片(MiDaS small onnx,ai_local MODELS "midas",深度快取 cache/depth_v1,Clip.photo3d/photo3d_amount)、
  AI 人物特效(u2netp/RVM 遮罩,Clip.person_fx/person_color);特效頁兩個新分段(kind photo3d/person,demo 人物用畫的剪影),第一次用 ensure_model 下載;
  tpl2 範本 p3d(電影/旅行/回憶/婚禮/簡約/歌詞/復古 每 2 張照片一次 3D);`packs.py` 素材包(預設 %LOCALAPPDATA%\影音工坊\素材包,QSettings pack_dir),
  元素頁「我的素材包」(kind pack),tpl2 overlays 檔名關鍵字相符就改用真實影片(濾色、靜音、太短就重複接)。smoke s_v2_ai / s_v2_pack。
- v2.1.0:音樂頁 `songpanel.py`(SongPanel/SongForm Excel 式)+ `songwriter.py`:請 Claude 寫歌(JSON title/style/lyrics,存 %LOCALAPPDATA%\影音工坊\songs.json)、
  下載資料夾新歌(QStandardPaths Download,AV_DOWNLOADS 測試用,每 5 秒掃,最近 7 天),加入時寫過的歌詞存成歌旁同名 .txt。
  **不從 Suno 背後抓 MP3**:Suno 無公開 API,2026/9/3 起下載有次數限制,繞過會違反條款。pro_film 會找歌旁同名 .lrc/.srt/.vtt/.ass/.txt,
  純文字歌詞用 ai_local.auto_lyrics 對時間(_plain_lyrics/_rows_from_starts)。tpl2 花俏系 20 個(_FLASHY,PRO_CATS 第一個),P(person=(效果, 每幾張, 顏色), p3d=);
  packs.RECOMMEND 推薦下載選單。smoke s_v21_song。
- v3.0.0:**做法一**(爸爸在對話給資料夾,Claude 做專案檔,爸爸用 App 改、輸出;只用 Pro,不用 API):
  專案檔 .avproj 相對路徑 "./…"、內附檔案 "sfx:名稱"/"data:fonts/…"(model._rel_paths/_abs_paths/_sym_path),Project.note/made_by,
  檔案選單「開啟 Claude 做的專案…」;`tools/claude_build.py`(和 App 自動成片同一套)、`tools/dump_vocab.py`→docs/VOCAB.md、
  docs/PROJECT_FORMAT.md、docs/CLAUDE_MAKES_VIDEO.md。寫歌改「複製請求/貼上結果」,API 按鈕有金鑰才出現。
  `music.py` 強拍/段落/副歌/爆點(快取);tpl2 build_pro(mus=, sfx=True):副歌剪快前奏剪慢、重擊只在強拍、爆點、自動音效軌(_add_sfx,_SFX_SETS)。
  `signature.py` 招牌鏡頭 8 種(Clip.sig/sig_text/sig_t/sig_n,engine 在 clip_layer 後呼叫,定格用 freeze_time)+轉場 4 種;
  tpl2 P(sig=[(名稱,每幾段,[字])], sig_open=),人物類自動換到有人臉的素材;招牌鏡頭 12 個範本(_SIGNATURE,PRO_CATS 第一)。
  `autodirector.py`(pick_template/chorus_best/unify_color/day_chapters/trim_to)+`autopanel.py` 範本頁「★ 自動成片」;所有專業範本都會做收尾。
  人臉改 YuNet(data/face_yunet.onnx,用記憶體載入避中文路徑)+笑臉 data/haarcascade_smile.xml;示範改真實照片 data/demo_photos(Pexels 16 張,
  由一次性 workflow assets.yml 在 fetch-assets 分支下載)。smoke s_v3;看門狗逾時會印出各執行緒卡在哪。
- v3.1.0(爸爸:「這次厲害很多」):tpl2「爆款卡點」12 款(_HOT,PRO_CATS 第一):P(**extra) 新增 velocity=True(影片閃進/閃出/子彈時間輪流+動態模糊)、
  restart=True(色彩重啟:黑白調整圖層到第一次副歌/爆點)、intro="旋轉進入";pulse 每拍一次。build_pro 素材不夠時輪流再用到歌結束
  (fill_to,影片重複用換段落 reuse),素材多時跟歌一起結束;沒標題不放片頭字卡。`accel.py` 硬體自動分工:hwplan.json(CPU/RAM/DXGI 顯示卡、
  OpenCL 與 CPU 實測模糊縮放變形、u2netp DirectML vs CPU 實測、輸出段數 workers);engine/fx/fx2/fx3/signature/ai3d/color 的
  GaussianBlur/resize/warpAffine/warpPerspective/remap 改走 _acc(出錯自動退回 CPU);export 子行程也讀同一份;說明視窗顯示分工。
  測試素材:tools/get_test_media.py(Mixkit 影片 36 段+音樂 10 首,只做測試與示範,不放進 App)在 fetch-testmedia 分支 → testmedia 分支。smoke s_v31。

- v3.2.0(爸爸:「範本要全面、每款素材不同、要有爆款單元」):左邊新頁「爆款」(library._page_hot,FxGrid kind="hot")。
  `scenes.py` 28 種爆款場景(一段用好幾張素材畫整個畫面:照片牆滾動/九宮格卡點/照片牆拉近/雜誌拼貼/拍立得相簿/相機取景框/日記本/VHS/
  停格動畫/照片翻書/今昔對比/變身對比/年度進度條/倒數計時/十二個月/文字快閃/多重宇宙/名字速度/底片膠卷/手機相簿/三格分屏/雙重曝光/
  照片散落/回憶倒帶/心形拼貼/年份翻牌/時光軸/照片放射),Clip.scene/scene_media/scene_text(| 分段)/scene_beat/scene_faces,
  engine.clip_layer 遇到 scene 呼叫 scenes.render(照片調色快取要跳過場景);隨機用 crc32(c.id) 不用 hash(多核心輸出要一致)。
  `hot.py` 67 款 13 類(HOT/HOT_CATS,H(...) = tpl2.P + theme 示範主題),slots 新語法 ("SC:場景", 拍數[, 張數[, 字]]),
  字裡 {title}{year}{next}{prev}{then} 會換掉;scenes.ONCE(倒數/翻牌/進度條…)只在第一輪;第一段是場景就不疊片頭字卡;第一段從 0 秒開始。
  原本爆款卡點 12 款也列在爆款頁(PRO 裡類別不動,smoke 檢查 PRO_CATS[0]=="爆款卡點")。範本頁不再列 hot 範本。
  剪同款 `hotpanel.py`:示範畫面下面(fxgrid.DemoView.hot_panel)格子可拖素材、自動放素材、★ 做成影片 → app_more.hot_film(照格子順序,不 smart_order)。
  示範素材:data/demo_photos 新增 w_主題_N.jpg 75 張(WordPress 免費照片庫 CC0,官方 REST API,tools/get_demo_media2.py + assets2.yml → assets2 分支,
  人工挑過改名,960px)+ Pexels 家人/畢業(get_demo_media.py);demo.themed(theme, 名稱, n) 每款打亂順序都不同,專業範本示範也依類別挑主題。
  屬性表 R_SCENE 可改場景與字。smoke s_v32。
- v3.3.0(爸爸:「歸類、自己慢慢增加修正、做到限制就停、下次自己再開始」→ docs/TODO.md 待辦清單,照順序做):
  場景影片會動(scenes._live_frame:VideoSource 放在 eng.sources key "id|scene|path",一個場景最多 6 段 _MAX_LIVE;**Engine 用完一定要 close**,
  不然 ffmpeg 行程會一直累積到記憶體爆掉);屬性表 PropTable._scene_rows 動態列 scene_m:N / scene_m:new(選素材、📁 選其他檔案、拿掉這張);
  hot.need_hint 建議素材;一鍵更新 `updater.py`(exe 分支 latest.json ← tools/write_latest.py;Range 讀 zip 目錄比 CRC,只抓有改的檔案,
  %LOCALAPPDATA%\影音工坊\更新暫存,套用更新.ps1 等 App 關掉再 Copy-Item、重開;auto_check_update 一天一次只在狀態列說);
  autosave _safe_write(暫存檔 + os.replace,每 5 分鐘 .bak,restore_session 壞了改讀 .bak);小螢幕 apply_layout 預設 top 0.66;
  時間軸 beat_marks(背景 music.analyze,8 秒以上音樂,不含旁白/音效軌)畫在尺規下緣並加入吸附點;場景片段縮圖一格一張素材;
  `cover.py` 封面圖(挑最清楚+人臉的一格、標題大字);輸出預設「抖音 / Shorts / Reels（直式）」(_ratio 只提醒不自動改比例);
  示範照片再補 Pexels 人像 p_fashion/p_selfie/p_man/p_kids/p_bride。smoke s_v33。
- v3.4.0(自己照 TODO 做):`musicgen.py` 配樂產生器 6 種風格(和弦+合成鼓+貝斯+鋪底+琶音,前奏/主歌/副歌/尾奏,seed 固定)，
  音樂頁「♪ 產生配樂」(app_more.make_music,存 %LOCALAPPDATA%\影音工坊\配樂),pro_film 沒音樂時問一次(_style_for 依範本類別選風格);
  tpl2.pick_best + 素材頁「★ 挑最好的照片」(選取起來);scenes 直式版面(min(W,H) 當尺寸)、加速(_paper/_wood 快取、_drop 依 crc 快取旋轉+小圖陰影、
  _text 只畫字的範圍、_ac 允許負座標);ffmpeg 固定在 ffmpeg-bin 分支(一鍵更新不重抓);素材頁按鈕改 grid。開發中途改推 dev 分支(main 才會打包)。smoke s_v34。
- v3.4.1:爆款頁搜尋(library.hot_search)、剪同款接受檔案總管拖放、產生的配樂(檔名「配樂_」開頭)不問 AI 歌詞、_style_for 依說明字更準、
  latest.json 加 notes(tools/write_latest.py 從 app_actions 說明文字抓「【vX.Y 新功能】」)更新前顯示、ffmpeg-bin 大檔切 90MB 存、
  claude_build --gen-music。v3.3→v3.4 實測一鍵更新只下載約 12MB(AVStudio.exe 11MB)。
- v3.5.0:scenes 再加 6 種(漫畫分格 _halftone 網點+對話框、報紙頭條、音樂播放器、聊天對話、旅行路線(程式畫地圖+二次曲線航線+飛機,ONCE)、拼圖),
  共 34 種;hot 範本 73 款;musicgen 副歌主旋律(五聲音階 2 小節動機、強拍對齊和弦音);updater 先測安裝資料夾能不能寫(Program Files 會失敗)。
- v3.6.0(爸爸說「繼續」,示意圖之前已給):右邊第 4 分頁「◆ 關鍵影格」`kfpanel.py`(KfLane 小時間軸:四列大小/位置/旋轉/透明,◆ 點跳、拖改時間;
  KfTable(ExcelTable):勾選/時間/大小%/左右/上下/旋轉°/透明%/快慢,空白列打時間新增,超出範圍標紅;快慢按鈕套勾選或全部;一鍵動作用 tpl2.move_keys),
  prop_stack index 4、tab 3,切到這頁右邊暫時加寬到 520(_kf_hs 還原)並隱藏 kf_wrap/right_hint;model.EASES 加「衝過頭再回來」「慢慢停下」;
  「速度曲線」分頁改名「變速」;scenes 再加 6 種(月曆翻頁、放大鏡、電影票根、霓虹招牌、照片堆疊、明信片)共 40;hot 79 款;
  scenes.render 也替換 {year} 等;霓虹光暈小圖模糊;剪同款右鍵選單;smoke s_v32 檢查範本用到的 LUT/濾鏡/元素/轉場/場景名稱都存在,s_v36。
- v3.7.0:剪同款「▶ 預覽」(demo kind "hotmy",name="範本|crc",素材放 demo.MY_MEDIA,不動時間軸);輸出 ExportSettings.also「同時輸出其他比例」
  (app.ALSO_RATIOS,done 串接下一支,copy 專案改 ratio,檔名加 _直式/_方形);fxgrid 我的最愛(右鍵,QSettings favs_kind,名字前加 ★)與最近用過
  (recent_kind,fx_apply/hot_film 記錄,最多 12),分類列多「★ 我的最愛」「最近用過」;scenes 再加 4 種(蛋糕蠟燭、星空許願、護照蓋章、電影海報)共 44,hot 83 款。
- v3.8.0:`mytpl.py` 我的範本(%LOCALAPPDATA%\影音工坊\我的範本,時間軸素材換成 "slot:N",套用時照片/影片互換會調 src_in;檔案選單存/用/刪);
  音樂頁「♪ 剪接點對齊拍子」(app_more.snap_cuts_to_beats,主軌 ±0.45 秒,強拍優先);`projtools.py`:all_files/missing_files(不算 sfx:/data: 內附)、
  relink(資料夾內同檔名)、pack(專案+素材複製到「名稱_打包/素材」)、preflight(輸出前:找不到檔案=不能輸出;黑畫面/沒聲音/音樂太早結束/太短=提醒);
  開專案有缺檔會問要不要找;scenes 再加 4 種(黑膠唱片、電視牆、郵票、便利貼牆)共 48,hot 87 款。smoke s_v371。
- v3.9.0:scenes 再加 4 種(拍貼機、遊戲升級、相框牆(固定對稱版面,最多 5 框)、手寫信(依照片位置自動換行))共 52,hot 91 款;郵票照片改暖色。
- v3.10.0:scenes 再加 4 種(晾衣繩、場記板 _slate、收藏卡 _holo 彩虹反光+翻面、火車窗景 _train_parts 車廂遮罩快取)共 56,hot 95 款;
  musicgen 再加 熱血搖滾(音色 dist、鼓 rock)/可愛童趣(bell、bouncy)/東方古風(zheng)共 9 種,app_more._style_for 依說明字選;
  sfx 再加 13 種(共 69,新的接在最後,sfx_path 檔名用索引所以只能加在後面);tpl2._SFX_SETS 加「復古介面」「寶貝成長」;
  stickers 再加 10 種可愛貼圖(共 40,sticker_path 也用索引,只能加在最後);
  `fx4.py` 轉場 6 種(TRANSITIONS4,fx.transition 在 transition2 之後呼叫)共 82。
  HOT_CATS 加「寶貝成長」(泡泡、蠟筆塗鴉、身高尺、獎狀、生日派對、玩具積木 場景共 62,hot 101);P(grow=True) build_pro 依 _shot_time 排序,
  場景字 {dates} → tpl2.date_labels(跨年「2019 年」、同年「3 月」,讀不到用「1 歲|2 歲…」);
  孩子/家庭範本 tpl2.smile_ends(笑臉最好的放第一張、第二好的放最後,app_more._pro_film 不是剪同款時才套)。smoke s_v40。
  旅行:`places.py`(照片 EXIF GPS → 最近城市,內建 CITIES 約 190 個,80 公里內才算),場景字 {places:預設}(tpl2.fill_places,
  build_pro 和 scenes.render 都換),autodirector.day_chapters 章節寫城市;HOT_CATS 加「旅行回憶」(登機證、行李箱貼紙、火車票;底片樣張在復古介面;場景共 66,hot 105);
  smoke 檢查每款爆款的類別都在 HOT_CATS 裡(之前「相框牆」類別不在清單裡,改到照片牆)。
  卡拉OK填色:engine._karaoke_chars(依 c.words 算唱到第幾個字含小數)+_karaoke_fill(用 text.char_layout 每行每字位置填色);
  add_subtitles 非歌詞範本有逐字時間時 逐字跳色→卡拉OK填色,字幕 86 號字、黑邊 0.09;subs.remove_fillers/tidy_all + 字幕表工具選單兩個新項目。
  KTV:tpl2.ktv_pairs(有逐字時間的兩句併成兩行一段)、add_countdown(第一句與間奏 4 秒以上後的句子前 ● 倒數,「倒數」文字軌,不進字幕表);
  export.export_video_safe(失敗自動改 CPU、少核心再試一次,app 輸出都用它)。
  速度:scenes.cover 取 16 倍數快取再裁切(縮放動畫不重算縮圖);accel.big_blur(sigma≥6 先縮小再模糊),fx4._mblur 用 cv2.blur。
- v3.11.0:歌詞對時間 ai_local.lyric_ends/snap_lyrics(auto_lyrics(spans=True) 回傳 (開始, 結束),拍點校正、唱完 0.6 秒收、間奏不掛字);
  tpl2.add_mv_glow(歌詞 MV/只有照片:整首淡散景、副歌疊華麗光,影片 11 軌);輸出加速:fx.composite 改 8 位元 cv2.blendLinear(_blend8)、
  color.apply_lut 打包 32 位元查表(_packed)、engine 運鏡關鍵影格照片也用調色快取(_KF_COLOR 才重算)、elements.is_soft 柔和光效半解析度畫(base=2);
  fx2.noise_field 快取雜訊、_grid 快取唯讀;特效加速(半色調向量化等);花字 +18(TEXT_STYLES 45);cards 新分類「祝福賀卡」6 張。smoke s_v311。
- v3.12.0:AI 自動剪輯補強:mvmaker/autopick.analyze_detail(每秒 6 張看手震:phaseCorrelate 整體移動、對齊後差異沒變小=人在動不算;
  扣掉約 1 秒平均=平順運鏡不算;相對清楚度 sharp_ref 75 百分位;聲音大小;記憶體快取),analyze_video 分數改用 sample_score;
  bad_ranges(晃動 SHAKE_BAD=3.0 / 模糊 BLUR_REL=0.33 / 太暗(整支暗不算))→ app_ai.ai_cut_bad + cut_source_ranges(一鍵AI 頁新按鈕);
  scenes 再加 4 種(視訊通話、雜誌封面 _MAG_CACHE、社群貼文、新聞快報)共 70,hot 109 款(視訊想你、社群爆讚、新聞直擊、雜誌封面人物)。smoke s_v312。
- v3.13.0(dev 累積,12/8 已發 2 版,12/9 發布):音效 +6(共 74,新爆款場景自動配自己的音效)、fx4 轉場 +4(共 86)、場景 +3(早安圖/KTV 畫面/天氣預報 共 73)、
  musicgen 爵士咖啡/夏日海灘(共 11)、祝福賀卡 +6;elements +18(共 123,節慶/可愛/音樂,`_soft_spot`、`_rot_pts`、`_BULBS`);
  hot 新春紅包/聖誕燈串/演唱會應援(115 款);app_edit.ripple_trim(Q/W 剪映式刪左右並接上)、split_all_tracks(Ctrl+Shift+B)、app.select_side(Ctrl+Shift+←→);
  autodirector.holiday_of/detect_holiday(只看 EXIF,tpl2.exif_time)→ pick_template 節日範本(HOLIDAY_TPL);
  場景 聖誕卡片/紅包袋開封/新春春聯/禮物開箱(共 77)+ hot 聖誕賀卡/紅包開好運/新春春聯/驚喜禮物(119 款);scenes._latin 0x2000 以上符號改用中文字型(Bebas 沒有 ♥★);scenes._dr:在不透明整張畫面上用混合模式畫(PIL 在 RGBA 圖上預設是取代,
  半透明會變實心;AV_SCENE_NOBLEND=1 可關掉比較);subs.split_long(語音字幕照逐字時間切句,直式一行 11 字);hot._TAG_WORDS 英文標籤翻中文;
  stickers +10 節慶(共 50)、sfx 雪橇鈴鐺/鞭炮(共 76)、P(sfx_set=) 節日音效組(_SFX_SETS 新春/聖誕)、musicgen 聖誕鈴聲(sleigh)/新春喜氣(festive,_gong)共 13 種。smoke s_v313。
  再加:musicgen 新年倒數(drums="countdown",_crash,副歌前一小節衝刺,共 14);場景 天燈祈福/元宵燈會(_glow_sprite、_lantern_sky,共 79)+ hot 天燈許願/元宵團圓(121 款);
  smoke s_v313 用 demo.build("hotmy") 建 6 款節日範本並用 Engine 畫一格(用完 close)。
- v3.13.0~v3.14.0(dev,12/9 發布為 v3.14.0):元素 +18(123)、節慶貼圖 10(50)、音效 76、配樂 15 種(聖誕鈴聲/新春喜氣/新年倒數/浪漫情歌 ballad 鼓+_snap)、
  scenes 共 83(早安圖/KTV/天氣預報/聖誕卡片/紅包袋開封/新春春聯/禮物開箱/天燈祈福/元宵燈會/愛心信封/夾娃娃機(_claw_machine 快取)/煙火夜空(_skyline 快取)/畢業紀念冊),
  hot 125 款;scenes._dr 半透明混合;tpl2 場景段不疊 words 大字;autodirector.detect_holiday;快速鍵 Q/W、Ctrl+Shift+B、Ctrl+Shift+←/→、J/K/L(app_edit.shuttle)、
  Ctrl+↑↓(volume_step);cards 祝福賀卡 14 張(字卡 82);stickers 54(_shine 半透明疊上去,快取 stickers_v3);smoke s_v313/s_v314。
- v3.15.0(12/9 發布,含 v3.13/v3.14):scenes 康乃馨花束(_carnation/_bouquet/_pink_bg/_heart_img 快取)、金牌老爸(_medal_parts/_gold_rays)、中秋賞月(_moon_sky/_moon_disk/_cloud_img/_mooncake_plate/_osmanthus)、教室黑板(_chalkboard/_chalk_text)共 87;hot 母親節花束/金牌老爸/中秋團圓/謝謝老師(129 款),中秋→東方古風、教師節→溫馨木吉他;
  app_more._style_for 母親節/父親節→溫馨木吉他;app_edit.swap_neighbor(Alt+Shift+←/→,轉場 trans 留在原位、linked 聲音跟著)、default_transition(Ctrl+T 淡入淡出);sfx 粉筆寫字(77);cards 教師節快樂(83);autodirector.holiday_of 加 情人節/母親節/父親節/中秋(_MOON)/教師節;smoke s_v315。
- v3.16.0(12/9 第 2 版):scenes 囍帖喜宴(_wedding_bg/_xi_cover 兩扇門 cos 壓扁打開)、毛孩日記(_pet_bg/_paw_img/_bone_img)、家族樹(_tree_img/_TREE_POS/_tree_slots,ONCE,字:標題|名字…)共 90;
  hot 囍帖喜宴/毛孩日記/我們這一家(132 款);tpl2 三個場景的音效;_style_for 婚禮/喜帖/金婚→浪漫情歌;app_edit.audio_fade_toggle(Ctrl+Alt+F);smoke s_v316。
- v3.17.0(dev,12/10 發布):scenes 露營營火(_camp_bg/_tent_img/_flame/_logs_img,_gsp 快取光點)、沙灘寫字(_beach_bg,numpy 海水/浪花/濕沙,浪在每張 0.8 打上來、下一張 0.16 退)、
  櫻花樹下(_sakura_bg 遞迴樹枝+花、_petal_pts)、雪花水晶球(_globe_bg/_globe_base/_globe_glass)共 94;hot 露營夜話/沙灘寫字/櫻花季/冬日水晶球(136 款),hot._TAG_WORDS 補中文;tpl2 三場景音效;_style_for 露營/營火→溫馨木吉他;
  app_edit.dur_step(Ctrl+Shift+↑↓ 片段長短 0.5 秒、同軌後面跟著移、linked 聲音一起);smoke s_v317。
- v3.17.0(dev,12/10 發布):scenes 露營營火/沙灘寫字/櫻花樹下/雪花水晶球/終點衝線(_trk 跑道幾何、_stadium_bg、_bib_card 背號、_tape 彩帶)/頒獎台(_award_bg 倒影、_podium_geo,三張一組)/新居入厝(_house_bg、_door_leaf)共 97;
  hot 露營夜話/沙灘寫字/櫻花季/冬日水晶球/運動會衝線/頒獎典禮/喬遷新居(139 款);sfx 起跑槍/哨聲(79);_style_for 運動會/衝線→熱血搖滾;
  app_edit.dur_step(Ctrl+Shift+↑↓)、dur_match(Ctrl+Alt+L,共用 _set_dur_ripple);smoke s_v317。
- v3.17.0(dev,12/9 已發 2 版,12/10 發布):scenes 露營營火/沙灘寫字/櫻花樹下/雪花水晶球/終點衝線/頒獎台/新居入厝/登山攻頂(_hike_geo/_hike_path/_hike_bg/_hiker/_flag)/夜市(_market_geo/_market_bg)共 99;
  hot 141 款(登頂紀念、夜市美食…);sfx 起跑槍/哨聲/鐵捲門(共 80);musicgen 懷舊華爾茲(drums="waltz" 三拍子 bpb=3、timbre "accordion",共 16);
  fx4 轉場 鐵捲門/疊影溶解/幻燈機換片/放大鏡穿越(共 90);elements 紙飛機/熱氣球/夜市燈泡串(共 126);快速鍵 Ctrl+Shift+↑↓(dur_step)、Ctrl+Alt+L(dur_match)、Ctrl+Alt+R(reverse_order);smoke s_v317/s_v3172。
- v3.17.0(12/10 發布,上面幾行 dev 紀錄的總和):scenes 露營營火/沙灘寫字/櫻花樹下/雪花水晶球/終點衝線/頒獎台/新居入厝/登山攻頂/夜市/暗房沖洗(_safelight 整張染紅、_darkroom_slot 晾片繩)/
  雨天窗邊(_rain_room 玻璃挖空、霧=縮小模糊、擦乾淨遮罩+霧上寫字遮罩)/摩天輪(_wheel_geo/_wheel_bg)共 102;hot 144 款;sfx 起跑槍/哨聲/鐵捲門(80);musicgen 懷舊華爾茲(16);
  fx4 轉場 90;elements 紙飛機/熱氣球/夜市燈泡串/玻璃雨滴(127);快速鍵 Ctrl+Shift+↑↓(dur_step)、Ctrl+Alt+L(dur_match)、Ctrl+Alt+R/H(倒過來/打亂,_sel_run/_reorder);smoke s_v317/s_v3172/s_v3173。
  再加(12/9 晚):scenes 書法卷軸(_ink_geo/_ink_bg/_ink_paper/_ink_field 墨暈遮罩/_brush_char/_brush_put 由上往下出現+墨暈/_seal_img/_brush_layout 橫式直排右到左)、
  咖啡拉花(_cafe_geo/_cafe_bg/_foam/_heart_mask/_latte 拿鐵色/_swirl 攪拌 remap)、畫布油畫(_easel_geo/_studio_bg/_stroke_field 筆觸順序依面積排名/_canvas_tex/_oil)、鋼琴琴譜(_piano_geo/_piano_bg/_note_sprite)、露天電影院(_drivein_geo/_drivein_bg/_beam/_leader)、手機鎖定畫面(_notif_card/_lock_icon)、飛機窗景(_plane_geo/_cabin 窗挖空/_cloud_layer)、瓶中信(_dusk_sea/_bottle_img/_parchment)共 110;
  hot 墨香書法/咖啡時光/我的畫展/鋼琴演奏會/露天電影院/家人訊息/靠窗的位子/瓶中信(152 款);sfx 毛筆書寫/倒咖啡/放映機(83);musicgen 古典弦樂(timbre strings/pizz,共 17);hot._TAG_WORDS temple/dessert;app_edit.auto_motion_toggle(Ctrl+Alt+M,_AUTO_MOVES)、transition_to_all(Ctrl+Alt+T);花字 +4(TEXT_STYLES 51);fx4 墨水暈開/漩渦攪拌(轉場 92);elements 梅花飄落/音符飄浮(129);smoke s_v3174。
- v3.18.0(12/11 發布):scenes 萬花筒(_polar_grid 快取,remap 鏡射 8 瓣)、馬賽克翻牌(_mosaic_grid,每塊 cos 翻牌,縫 gap_k)、海底泡泡(_sea_bg/_fish)共 113;
  hot 萬花筒/馬賽克翻牌/海底泡泡(155 款);sfx 咕嚕氣泡/方塊翻牌(85);elements 小魚游過(130);app_edit.sort_by_time(Ctrl+Alt+O,tpl2._shot_time);smoke s_v318。
- v3.19.0(12/11 第 2 版):scenes 熱氣球(_balloon_sky/_balloon_img 快取/_burner_flame)、捷運站牌(_MRT_COLS/_MRT_EN,站名自動縮放、牌寬依字長)、寶寶誕生卡(_baby_bg/_baby_card)共 116;
  hot 熱氣球之旅/捷運一日遊/寶寶誕生卡(158 款);sfx 熱氣球噴火/捷運到站(87);app_edit.loudness_match(Ctrl+Alt+U,audio.loudness_db 有快取);smoke s_v319。
- v3.20.0(沒單獨發布,12/12 跟 v3.21 一起):scenes 公路看板(_road_geo/_road_bg/_proj 透視投影/_bill_chrome)、老爺鐘(_clock_wall/_clock_ring/_hand)、回憶收據(_receipt_img/_counter_bg)共 119;
  hot 公路旅行/時光老爺鐘/回憶收據(161 款);sfx 收據列印/汽車駛過(89);app_edit.fit_to_music(Ctrl+Alt+E,_sel_run+_set_dur_ripple);smoke s_v320。
- v3.21.0(12/12 發布,含 v3.20):scenes 美術館展覽(_gallery_geo/_gallery_wall/_gallery_floor 可捲動木地板/_gold_frame/_spot_layer/_placard,紅絨繩欄杆)、
  默片字卡(_intertitle 黑底雙框字卡/_film_grain/_vignette,16 格閃爍刮痕灰塵、光圈 iris 打開)、電梯開門(_lift_geo/_lift_bg 門挖空/_steel_door 髮絲紋,樓層燈 nF)共 122;
  hot 我的美術館(照片牆)/老派默片(復古介面)/步步高升(寶貝成長)(164 款);sfx 電梯到達/鋼琴滑音(91);
  app_edit.select_duplicates(Ctrl+Alt+W,dhash+8×8 顏色都接近才算重複,保留第一次出現的,_dup_hash 快取);smoke s_v321。
- v3.22.0(12/12 第 2 版):scenes 扭蛋機(_gacha_geo/_gacha_bg/_gacha_machine 快取/_capsule 掀蓋/_gacha_card)、球場大螢幕(_jumbo_geo/_jumbo_bg/_led_mask/_crowd/_ticker_img 跑馬燈,拍子閃燈、觀眾跳)、
  風箏(_kite_sky/_kite_img 菱形照片,尾巴蝴蝶結、線)共 125;hot 扭蛋驚喜/球場大螢幕/風箏飛揚(167 款);sfx 扭蛋轉動/球場歡呼(93);
  musicgen 嘻哈節奏(drums="boombap",共 18);_style_for 嘻哈/球場→嘻哈節奏、美術館→古典弦樂、老電影→懷舊華爾茲;smoke s_v322。
- v3.23.0(dev,12/12 已發 2 版,下次發布):scenes 冰箱門(_fridge_bg/_magnet/_MAG_COLS/_fridge_card)、剪紙窗花(_lattice_bg/_papercut(D,var) numpy 極座標剪紙 2 倍超取樣/_vert_text 直排)、
  書架翻書(_shelf_bg 回傳 (圖, 書位置)/_book_page/封面 cos 壓扁往左翻)共 128;hot 冰箱上的回憶/新春窗花/書架上的故事(170 款),HOLIDAY_TPL 新春加新春窗花;
  sfx 磁鐵吸附/剪刀剪紙(95);app_edit.transition_mix(Ctrl+Alt+Y,_MIX_TRANS 12 種輪流、每按換一組);修正 sfx 電梯到達 NaN(sfx._REV 修正過的音效快取檔名加 _rN);很小的畫面:fx.apply_effect/transition 16px 以下出錯就退回、elements.render 48px 以下放大畫、scenes.render 72px 以下放大畫;smoke s_v323(含全部音效沒有 NaN、17×9 特效轉場元素)。
- v3.23.0~v3.24.0(dev,12/12 已發 2 版,下次發布):scenes 冰箱門/剪紙窗花/書架翻書/幸運轉盤(_wheel_bg 從轉盤中心放射、_wheel_disk/_wheel_rim/_pointer_img 快取)/
  百葉窗(_blinds_room 窗戶挖空、_pot_plant 盆栽畫在葉片前面)/地球儀(_globe_tex 週期函數大陸、_globe_maps 正射投影+傾斜+打光、_globe_img 用 cv2.remap BORDER_WRAP 轉)共 131;
  hot 冰箱上的回憶/新春窗花/書架上的故事/幸運大轉盤/窗外的風景/環遊世界(173 款);sfx 磁鐵吸附/剪刀剪紙/轉盤轉動/拉百葉窗(97);
  app_edit.transition_mix(Ctrl+Alt+Y)、transition_clear(Ctrl+Alt+X);sfx._REV 修過的音效換快取檔名;smoke s_v323/s_v324(含 ast 檢查小工具函式撞名)。
- v3.25.0(dev):scenes 氣球照片(_bal2_sky/_bal2_img)、時光膠囊(_tcap_bg/_tin_box)共 133;hot 氣球帶著飛/時光膠囊(175 款);smoke s_v325。**新的小工具函式要取獨特名字**(smoke 會抓撞名)。
- v3.26.0(dev):scenes 電腦桌面(_pc_desk/_pc_window/_pc_bevel/_pc_cursor)、檔案抽屜(_drw_room/_drw_front)共 135;hot 懷舊電腦桌面/回憶抽屜(177 款);sfx 抽屜拉開/懷舊開機(99);smoke s_v326。
- v3.23.0~v3.27.0(dev,12/12 已發 2 版,12/13 跟著發布):scenes 冰箱門/剪紙窗花/書架翻書/幸運轉盤/百葉窗/地球儀/氣球照片/時光膠囊/電腦桌面/檔案抽屜/旋轉木馬(_carou_bg/_carou_parts)/彩虹橋(_rainbow_bg/_RB7/_rb_star)共 137;
  hot 179 款(v3.27 童年旋轉木馬/彩虹滑梯);sfx 共 101(v3.27 旋轉木馬/彩虹滑音);快速鍵 Ctrl+Alt+Y(轉場輪流)、Ctrl+Alt+X(拿掉轉場)、Ctrl+Alt+N(app_edit.color_unify 色調統一,Clip._unify 記錄可拿掉);smoke s_v323~s_v327。
- v3.23.0~v3.28.0(12/13 發布):scenes 共 139(…旋轉木馬/彩虹橋/望遠鏡(_bino_geo/_bino_mask 快取/_bino_reticle)/後照鏡(_car_bg/_mirror_geo));hot 181 款;sfx 103(望遠鏡對焦/方向燈);smoke s_v323~s_v328。
- v3.29.0(12/13 第 2 版,跟 v3.30 一起發布):scenes 拉霸機(_slot_geo/_slot_bulbs/_slot_casino_bg/_slot_body 機身挖空窗口、轉筒 _back 停下彈一下)、書桌檯燈(_desk_geo/_desk_top_bg 上視木桌+咖啡+鉛筆+便條紙+燈罩/_desk_warm 暖光倍率快取 cv2.multiply、便條紙字由左到右寫出)共 141;
  hot 拉霸機中大獎(生活 Vlog)/深夜書桌(年度回顧)(183 款);sfx 拉霸機/檯燈開關(105);_style_for 拉霸機→電子卡點、書桌檯燈→復古 Lo-fi;
  app_edit.bookend_fade(Ctrl+Alt+B:開頭 0 秒的照片影片 anim_in 淡入、最後結束的 anim_out 淡出+文字 text_out 淡出、音樂 fade_in 1/fade_out 2 秒,再按拿掉);smoke s_v329。
- v3.30.0(12/13 第 2 版):scenes 自動販賣機(_vend_geo/_vend_cell 3×3 商品格/_vend_bg 夜街+機身快取;選到的格子閃黃框→掉到取物口→照片卡 _back 彈出:橫式機器在左、卡片飛到右邊,直式卡片在中間+背景變暗)、
  老電視轉台(_crt_geo/_crt_room 壁紙+木櫃+電視外殼快取/_crt_mask 圓角暗角掃描線;轉台雪花+滾動黑條、CH 號碼、旋鈕轉一格、螢幕內老字幕)共 143;
  hot 販賣機開心(生活 Vlog)/老電視頻道(復古介面)(185 款);sfx 販賣機掉落/轉台雜訊(107);_style_for 販賣機→輕快流行、映像管/老電視→懷舊華爾茲;smoke s_v330。
- v3.31.0(dev):穩定度:Pillow 13 會檢查 rectangle 座標(x1<x0 或 y1<y0 直接 ValueError,浮點數四捨五入也會踩到)→ 修 回憶收據條碼(整數座標)、露天電影院 21:9 柱子;
  **新的場景畫矩形時座標先轉整數並確定右下 ≥ 左上**。速度:金牌老爸放射光改用快取角度場 _medal_theta(166→53ms/格,拿掉 _gold_rays)。smoke s_v331 掃全部場景 4 種比例 × 素材 1/3/7 張 × 頭尾時間。
- v3.32.0(dev,12/13 已發 2 版,下次跟 v3.31 一起發布):scenes 滾筒洗衣機(_wash_geo/_wash_room/_wash_mask,旋轉多張平均=動態模糊、水波泡泡、面板 DONE)、復古打字機(_tw_geo/_tw_desk/_tw_body/_tw_paper,紙往左移、打完彈回中間)共 145;
  hot 洗衣機轉轉/打字機情書(187 款);sfx 洗衣機/打字機(109);smoke s_v332。
- v3.33.0(dev,12/13 已發 2 版,下次發布):scenes 烤吐司機(_tst_geo/_tst_kitchen/_tst_body/_tst_slice 吐司形遮罩+烤色邊)、魔術帽(_mh_geo/_mh_stage 布幕聚光燈+帽沿後半/_mh_hat 帽身+帽沿前半蓋住照片下緣/_mh_card)共 147;
  hot 早安吐司(生活 Vlog)/魔術表演(寶貝成長)(189 款);sfx 吐司彈出/魔術變身(111);_style_for 吐司→輕快流行、魔術→可愛童趣;
  app_edit.smart_durations(Ctrl+Alt+P 照片依人臉數+細節量調長短,總長不變,_smartdur 還原);smoke s_v333。
- v3.34.0(dev):速度 scenes._opaque(_dr 不透明檢查記在圖上 _av_opq=(w,h,id(im.im)),之後只看四角;putalpha 挖圓角會重掃),玩具積木 1080p 快 3 倍,畫面逐像素相同;
  _tst_slice 快取(_TST_CACHE);smoke s_v334。
- v3.35.0(dev,12/13 已發 2 版,下次發布):scenes 公寓窗燈(_apt_geo/_apt_win/_apt_city/_apt_neighbors/_apt_big 窗簾大窗)、投籃機(_hoop_geo/_hoop_room/_hoop_ball 快取/_hoop_ring 前後半圈)共 149;
  hot 萬家燈火/投籃高手(191 款);sfx 窗燈亮起/投籃進球(113);app_edit.rainbow_order(Ctrl+Alt+I 依顏色排彩虹,_rainbow_key);smoke s_v335。
- v3.36.0(dev,12/13 已發 2 版,下次發布):scenes 公園鞦韆(_swg_geo/_swg_park/_swg_card,V 字繩、擺幅兩端大中間停)、蒲公英許願(_dnd_geo/_dnd_meadow/_dnd_fluff/_dnd_seed)共 151;
  hot 盪鞦韆/蒲公英的願望(193 款);sfx 鞦韆吱呀/吹蒲公英(115);_style_for 鞦韆→可愛童趣、蒲公英→感人鋼琴;smoke s_v336。
- v3.37.0(dev,12/13 已發 2 版,下次發布):scenes 時光沙漏(_hgl_geo/_hgl_bg/_hgl_parts 玻璃泡遮罩+前景,沙堆裡是照片,先變回沙再翻轉)、螢火蟲瓶(_ffj_geo/_ffj_bg/_ffj_jar)共 153;
  hot 時光沙漏/夏夜螢火蟲(195 款);sfx 沙漏流沙/螢火蟲夜(117);_style_for 沙漏→感人鋼琴、螢火蟲→溫馨木吉他;smoke s_v337。
  (本機 smoke 沒有 data/fonts 時 s_v3174 花字檢查會失敗,CI 會先抓字型,不算錯)
- v3.38.0(dev,12/13 已發 2 版,下次發布):scenes 溫暖壁爐(_frp_geo/_frp_room/_frp_fire,金框 _gold_frame)、堆雪人(_snm_geo/_snm_bg)共 155;
  hot 溫暖壁爐(節日祝福,HOLIDAY_TPL 聖誕)/堆雪人(寶貝成長)(197 款);sfx 壁爐柴火/雪球啪(119);smoke s_v338。
- v3.31.0~v3.39.0(12/14 發布):scenes 滾筒洗衣機/復古打字機/烤吐司機/魔術帽/公寓窗燈/投籃機/公園鞦韆/蒲公英許願/時光沙漏/螢火蟲瓶/溫暖壁爐/堆雪人/聖誕樹吊飾(_xtr_*)共 156;
  hot 198 款;sfx 120;快速鍵 Ctrl+Alt+P(smart_durations)、Ctrl+Alt+I(rainbow_order)、Ctrl+Alt+A(trans_sfx_toggle 轉場配音效,「轉場音效」軌 auto="轉場音效");
  v3.31 smoke s_v331 掃全部場景各比例;v3.34 scenes._dr 不透明檢查快取;smoke s_v331~s_v339。
- v3.40.0(12/14 第 2 版):scenes 薑餅屋(_gbh_geo/_gbh_bg/_gbh_curtain,窗簾拉開/拉上、軟糖燈、煙囪煙)、雪橇送禮(_slg_geo/_slg_bg/_slg_sleigh/_slg_box,禮物落地彈出照片卡、上一張被擠走)共 158;
  hot 甜蜜薑餅屋/雪橇送禮物(200 款,HOLIDAY_TPL 聖誕);sfx 窗簾拉開/禮物打開(122);smoke s_v340。
- v3.41.0(dev,12/14 已發 2 版,下次發布):scenes 跨年水晶球(_nyb_geo/_nyb_bg/_nyb_ball,球整段慢慢降、看板倒數、落地煙火彩紙)共 159;hot 水晶球倒數(201 款,HOLIDAY_TPL 跨年);sfx 跨年歡呼(123);smoke s_v341。
- v3.42.0(dev,12/14 已發 2 版,下次發布):scenes 冬至湯圓(_tgy_geo/_tgy_bg/_tgy_ball/_tgy_rim/_tgy_photo,照片湯圓從碗裡冒出、換張掉回碗裡+漣漪、熱氣)、毛線編織(_knt_geo/_knt_tile/_knit_arr/_knt_knit/_knt_bg/_knt_ball,由下往上織出照片再變清楚)共 161;hot 冬至湯圓/暖暖毛線(203 款);sfx 湯圓下鍋/織毛線(125);_style_for 湯圓/冬至/毛線→溫馨木吉他;smoke s_v342。
- v3.43.0(dev,12/14 已發 2 版,下次跟 v3.41/v3.42 一起發布):scenes 跳格子(_hop_geo/_hop_bg/_hop_stone/_hop_thumb)、溜冰場(_ice_geo/_ice_path/_ice_mask/_ice_bg/_ice_photo/_ice_trail)、雪地足跡(_snw_*)共 164;
  hot 跳房子/冰上圓舞曲/雪地腳印(206 款);sfx 丟石子/冰刀滑行/踩雪(128);快速鍵 Ctrl+Alt+J(app_edit.select_blurry 找拍糊照片,blur_ratio 原尺寸÷半尺寸 Laplacian 變異數,跟內容無關);smoke s_v343。
- v3.44.0(dev,12/14 已發 2 版,下次發布,含 v3.41~v3.43):畫面填法「模糊背景」(engine._blur_fill,props.FITS;Ctrl+Alt+Q app_edit.blur_fill_toggle 沒選就找比例不合的);Ctrl+Alt+Z date_place_toggle(EXIF 日期+GPS 城市小字,「日期地點」軌);
  scenes 極光之夜(_aur_geo/_aur_bg/_aur_layer/_aur_glow,湖面倒影)、聖誕倒數月曆(_adv_*,24 門 _ADV_ORDER)共 166;hot 極光許願/聖誕倒數月曆(208 款,_style_for 極光→電影史詩,HOLIDAY_TPL 聖誕);sfx 極光閃爍(129);smoke s_v344。
- v3.45.0(dev,12/14 已發 2 版,下次跟 v3.41~v3.44 一起發布):Ctrl+Shift+F app_edit.face_crop_toggle(_face_box YuNet 快取、_face_crop_for 填滿時只裁離人臉遠的一邊,_facecrop 再按還原);
  scenes 聖誕襪(_stk_geo/_stk_slots/_stk_sock/_stk_bg/_stk_thumb)、許願池(_wsh_geo/_wsh_stones Voronoi/_wsh_bg/_wsh_coin/_wsh_rest,漣漪 remap)、
  超市結帳(_chk_geo/_chk_bg/_chk_belt/_chk_card)共 169;hot 聖誕襪驚喜(HOLIDAY_TPL 聖誕)/許願池/結帳嗶一下(211 款);sfx 硬幣許願/襪子驚喜/條碼嗶(132);smoke s_v345。
- v3.46.0(12/15 發布,含 v3.41~v3.45):Ctrl+Shift+K app_edit.highlight_trim_toggle(超過 HL_MIN 9 秒的影片 analyze_video → _best_part 找平均分數最高、不跨換場景的 HL_KEEP 6 秒,
  apply_highlights 改 src_in+_set_dur_ripple,linked 聲音跟著,Clip._hl 記原本、再按改回);scenes 郵筒寄信(_mbx_geo/_mbx_bg 磚牆/_mbx_box 台灣綠紅郵筒/_mbx_stamp 齒孔郵票/_mbx_mark 郵戳/_mbx_card)、
  野餐時光(_pcn_geo/_pcn_bg 草地+格子墊+野餐籃水果/_pcn_leaf+_pcn_light 樹葉光影/_pcn_card 拍立得)、空中纜車(_gdl_geo/_gdl_y 鋼索/_gdl_bg 山+霧+鐵塔/_gdl_frame 車廂挖窗/_gdl_cabin/_gdl_mini,吊臂為支點晃)、刮刮樂(_scr_geo/_scr_bg/_scr_card/_scr_path 之字路線/_scr_mask 刮開遮罩 40 格快取/_scr_silver/_scr_coin/_scr_stamp)、拍立得顯影(_ins_geo/_ins_bg/_ins_cam 出片口/_ins_dev RGB 不同速度顯影/_ins_card)共 174;
  hot 寄一張明信片(旅行回憶)/野餐時光(生活 Vlog)/空中纜車(旅行回憶)/幸運刮刮樂(節日祝福,HOLIDAY_TPL 新春)/拍立得顯影(生活 Vlog)(216 款);sfx 郵戳蓋章/照片輕放/纜車進站/刮刮樂/拍立得出片(137);fx4 刮開轉場(_scratch_field 之字順序場)、fx4 墨水暈開改名墨滴暈開(跟 fx2 撞名、以前用不到;smoke 檢查轉場/特效不重名;fx.EFFECTS 的節拍縮放只列一次)共 93;musicgen 巴薩諾瓦(drums="bossa":鼓邊兩小節節奏、低音 1/2.5/3/4.5 拍、七和弦,共 19);_style_for 郵筒→溫馨木吉他、野餐→巴薩諾瓦(纜車描述有「登山」→輕快流行);
  Ctrl+Shift+P app_edit.face_push_toggle(_face_push_keys:照片填滿時依人臉位置算推近關鍵影格,放大 1.12~1.35、位移限制不露黑邊,臉被切掉的回 None 改一般慢推,Clip._facepush 再按拿掉);smoke s_v346。
- v3.47.0(12/15 第 2 版):Ctrl+Shift+T app_edit.rhythm_durations(照片跟著音樂快慢:_rhythm_beats 副歌/能量高 2 拍、一般 4 拍、前奏尾奏/輕 8 拍,_rhythm_plan 結束對齊拍子,Clip._rhythm 再按還原);
  scenes 愛心便當(_bto_geo/_bto_bg/_bto_baran/_bto_lid)、飛機畫愛心(_skw_geo/_skw_pt/_skw_bg/_skw_plane/_skw_heart_mask/_skw_trail)共 176;hot 愛心便當(生活 Vlog)/飛機畫愛心(節日祝福,HOLIDAY_TPL 情人節)(218 款);
  sfx 便當開蓋/螺旋槳飛機(139);fx4 雲朵穿越(_cloud_field/_zoom,轉場 94);smoke s_v347。本機環境要先 pip install pyside6 pillow-heif opencc-python-reimplemented。
- v3.48.0(dev,12/15 已發 2 版,下次發布):scenes 圍爐火鍋(_hpt_geo/_hpt_bg/_hpt_plate/_hpt_steam)共 177;hot 圍爐火鍋(節日祝福,HOLIDAY_TPL 新春)(219 款);sfx 火鍋滾滾(140);smoke s_v348。
- v3.48.0~v3.49.0(dev,12/15 已發 2 版,下次發布):scenes 圍爐火鍋(_hpt_*)、音樂盒(_mbx2_geo/_mbx2_bg/_mbx2_box/_mbx2_lid/_mbx2_dancer/_mbx2_note)共 178;hot 圍爐火鍋/音樂盒回憶(220 款);
  sfx 火鍋滾滾/音樂盒旋律(141,舊的「音樂盒」不動);_style_for 音樂盒→懷舊華爾茲;smoke s_v348/s_v349。
- v3.50.0(dev,12/15 已發 2 版,下次跟 v3.48/v3.49 一起發布):Ctrl+Shift+H app_edit.flash_beats_toggle(副歌/爆點強拍白光閃,_flash_points,「卡點閃光」軌 auto="卡點閃光",再按拿掉);
  scenes 迴轉壽司(_sus_geo/_sus_bg/_sus_plate/_sus_rice/_sus_topping)共 179;hot 迴轉壽司(生活 Vlog,221 款);sfx 壽司轉盤(142);_style_for 壽司→溫馨木吉他;smoke s_v350。
- v3.48.0~v3.51.0(dev,12/15 已發 2 版,下次發布):scenes 圍爐火鍋(_hpt_*)/音樂盒(_mbx2_*)/迴轉壽司(_sus_*)/湖邊釣魚(_fsh_geo/_fsh_bg 湖景倒影/_fsh_water 水下半透明/_fsh_basket 竹簍前後兩半/_fsh_rod 二次曲線彎竿;浮標→咬→拉起水花→晃→收進竹簍)共 180;
  hot 222 款;sfx 火鍋滾滾/音樂盒旋律/壽司轉盤/釣魚上鉤(143);Ctrl+Shift+H app_edit.flash_beats_toggle(卡點閃光);
  Ctrl+Shift+E app_edit.music_remix_toggle(_remix_cut:在音樂中間拿掉整數小節,頭 4 秒尾 6 秒保留,挑段落邊界/同段落/力度接近、不把副歌全拿掉;
  音樂切成兩段(第二段 _remix_of),剩不到 2 小節:最後是照片就拉長(_remix_ext),不然淡出;再按接回);smoke s_v348~s_v351。
- v3.52.0(dev,12/15 已發 2 版,下次跟 v3.48~v3.51 一起發布):Ctrl+Shift+L app_edit.level_horizon_toggle(tilt_angle 霍夫找長橫線、透視不算、0.5~4.5° 才轉;level_zoom 放大不露黑邊;Clip._level 再按改回);
  scenes 尾牙抽獎(_wy_geo/_wy_bg/_wy_drum)共 181;hot 尾牙抽獎(節日祝福,223 款);sfx 抽獎機(144);_style_for 尾牙/春酒→新春喜氣;smoke s_v352。
- v3.53.0(dev,下次跟 v3.48~v3.52 一起發布):scenes 許願繪馬(_ema_geo/_ema_plate/_ema_bg/_ema_slots)共 182;hot 許願繪馬(節日祝福,224 款);sfx 神社參拜(145);_style_for 繪馬/神社→東方古風;smoke s_v353。
- v3.54.0(12/16 跟 v3.61 一起發布):Ctrl+Shift+D app_edit.burst_best(連拍挑最好的:burst_info/burst_same 同軌相連 dhash≤13+亮度正規化色塊/burst_rank 組內相對清楚度+亮度+人臉+笑臉,其他選起來);
  scenes 保齡球全倒(_bwl_geo/_bwl_pt 透視/_bwl_bg 多球道/_bwl_pin/_bwl_ball)、泡湯溫泉(_onsen_geo/_onsen_bg/_onsen_frame/_onsen_duck,水下倒影)共 184;
  hot 保齡球全倒(生活 Vlog)/泡湯溫泉(旅行回憶)(226 款);sfx 保齡球全倒/溫泉水聲(147);musicgen 迪斯可派對(drums="disco",共 20);_style_for 保齡球/霓虹燈→迪斯可派對、溫泉→溫馨木吉他;smoke s_v354。
- v3.55.0(12/16 跟 v3.61 一起發布):Ctrl+Shift+O app_edit.travel_titles_toggle(travel_plan:EXIF 時間+GPS 城市 → 片頭 雙線框標題/每天 地圖釘地點「第 N 天 · 城市」/片尾 謝謝觀看,「旅行字卡」軌 auto="旅行字卡",再按拿掉);
  scenes 射飛鏢(_dart_geo/_dart_board/_dart_bg/_dart_sprite/_dart_hit)共 185;hot 射飛鏢(生活 Vlog,227 款);sfx 飛鏢命中(148);fx4 雪花紛飛(_snow_flakes,轉場 95);_style_for 飛鏢→迪斯可派對;smoke s_v355。
- v3.56.0(12/16 跟 v3.61 一起發布):scenes 新幹線月台(_skn_geo/_skn_bg/_skn_nose,車窗是照片、第 3 窗放大、站名牌)共 186;hot 新幹線之旅(旅行回憶,228 款,{places:東京});
  sfx 新幹線進站(149,自己回傳立體聲左右移動);musicgen 日本和風(drums="taiko",都節音階,共 21);_style_for 新幹線/溫泉/繪馬/神社→日本和風;smoke s_v356。smoke 檢查音效位置改用 list(SFX).index(名稱)(以前用 [-1],加新音效就壞)。
- v3.57.0(12/16 跟 v3.61 一起發布):scenes 神社求籤(_omk_geo/_omk_bg/_omk_box/_omk_stick/_omk_paper,_OMK_RANK)共 187;hot 神社求籤(節日祝福,229 款);sfx 搖籤筒(150);smoke s_v357。
- v3.58.0(12/16 跟 v3.61 一起發布):scenes 麻將胡了(_mj_geo/_mj_bg/_mj_tile_back/_mj_tile_face/_mj_tile_char,_MJ_CALL)共 188;hot 麻將胡了(節日祝福,230 款,HOLIDAY_TPL 新春);sfx 麻將胡牌(151);smoke s_v358。
- v3.59.0(12/16 跟 v3.61 一起發布):Ctrl+Shift+N app_edit.slowmo_peak_toggle(peak_time/ramp_points/apply_slowmo:精彩瞬間減速 0.35 倍再加速,來源長度不變、後面跟著移,Clip._ramp 再按改回);smoke s_v359。
- v3.60.0(12/16 跟 v3.61 一起發布):scenes 照片拼字(_pzw_cells/_pzw_mosaic,第一段字拼成格子、拉近換整張照片)共 189;hot 照片拼字(節日祝福,231 款,HOLIDAY_TPL 跨年);_style_for 明年年份→新年倒數;smoke s_v360。
- v3.61.0(12/16 發布,含 v3.48~v3.60):fx4 電視關機(_crt_squash/_crt_off,轉場 96);scenes 行李轉盤(_bag_geo/_bag_bg/_bag_case/_bag_tag)共 190;hot 行李轉盤(旅行回憶,232 款);sfx 行李轉盤(152);_style_for 行李提領→輕快流行;smoke s_v361。
- v3.62.0(dev):Ctrl+Shift+J app_edit.smart_transitions(trans_feature/pick_transition:換一天黑場、相似疊影、亮暗差閃白、接影片縮放模糊);smoke s_v362。
- v3.63.0(dev):scenes 拉麵店(_rmn_geo/_rmn_bg/_rmn_bowl)共 191;hot 拉麵店(生活 Vlog,233 款);sfx 吸麵條(153);_style_for 拉麵→日本和風;smoke s_v363。
- v3.64.0(12/16 第 2 版,含 v3.62/v3.63):scenes 聖誕花圈(_wrt_geo/_wrt_bg 雙開紅門+壁燈+積雪/_wrt_ring 松枝花圈+蝴蝶結快取,翻一圈換照片、小燈閃、金緞帶字、飄雪)共 192;hot 聖誕花圈(節日祝福,234 款,HOLIDAY_TPL 聖誕,音效用「門鈴」);smoke s_v364。
- v3.65.0(dev,12/16 已發 2 版,下次發布):Ctrl+Shift+A app_edit.backlight_fix_toggle(AI 補光:light_info/light_plan 逆光/太暗/過曝 → 暗部/亮部/亮度,Clip._light 再按拿掉);
  scenes 老照相館(_phs_geo/_phs_bg/_phs_card/_phs_shadow/_phs_sepia/_phs_put_card)共 193;hot 老照相館(節日祝福,235 款,HOLIDAY_TPL 新春);sfx 鎂光燈(154);_style_for 照相館→懷舊華爾茲;smoke s_v365。
- v3.66.0(dev,12/16 已發 2 版,下次跟 v3.65 一起發布):scenes 珍珠奶茶(_bbt_geo/_bbt_bg/_bbt_cup/_bbt_straw/_bbt_put_cup)共 194;hot 來杯珍奶(生活 Vlog,236 款);sfx 珍奶戳吸管(155);_style_for 手搖飲→輕快流行;smoke s_v366。
- v3.67.0(dev,12/16 已發 2 版,下次跟 v3.65/v3.66 一起發布):Ctrl+Shift+V app_edit.spread_similar(分散相似照片:spread_info/spread_similar_plan/similar_pairs,保持原順序);
  scenes 爆米花(_pop_geo/_pop_bg/_pop_kern/_pop_bucket/_pop_card)共 195;hot 電影爆米花(生活 Vlog,237 款);sfx 爆米花(156);_style_for 爆米花→輕快流行;fx4 拉鍊拉開(_zipper,轉場 97);smoke s_v367。
- v3.68.0(dev,12/16 已發 2 版,下次跟 v3.65~v3.67 一起發布):scenes 種子開花(_sdl_geo/_sdl_bg 窗台/_sdl_pot/_sdl_flower 花瓣快取/_sdl_leaf/_sdl_plant 莖二次曲線+葉子+花苞+花心照片+木牌)共 196;hot 種子開花(寶貝成長,238 款);sfx 發芽開花(157);fx4 花瓣飄過(_petal_cloud,轉場 98);_style_for 發芽→可愛童趣;smoke s_v368。
- v3.69.0(dev,12/16 已發 2 版,下次跟 v3.65~v3.68 一起發布):Ctrl+Shift+U app_edit.select_bad_exposure(exposure_bad 用 light_info:全黑/大半白掉才算,_expo_bad 快取);scenes 玩具小火車(_trn_geo/_trn_bg 遊戲房條紋壁紙+三角旗+木地板+木軌道/_trn_loco/_trn_wheel 輻條會轉/_trn_polaroid;車廂停中間照片跳起來放大+手寫字,煙一團一團)共 197;hot 玩具小火車(寶貝成長,239 款);sfx 玩具火車(158);fx4 泡泡升起(_bubble_set,轉場 99);_style_for 小火車→可愛童趣;smoke s_v369。
- v3.70.0(dev):scenes 千紙鶴(_ori_geo/_ori_bg/_ori_crane 快取/_ori_paper/_ori_card/_ori_put;紙鶴飛進→攤開色紙→翻面照片+字→摺回飛走,直式下面橫花串)共 198;hot 千紙鶴祝福(節日祝福,240 款);
  sfx 紙鶴展翅(159);fx4 摺紙對摺(轉場 100);Ctrl+Shift+I app_edit.dull_speed_toggle(dull_span 不動+安靜+沒人臉 2.5 秒以上 → span_points 3 倍速,Clip._dull 再按改回);smoke s_v370。
- v3.71.0(dev):scenes 新年願望清單(_wsl_geo/_wsl_bg/_wsl_polaroid/_wsl_check;第一段標題,一條打勾+螢光筆+換照片)共 199;hot 新年願望清單(節日祝福,241 款,HOLIDAY_TPL 跨年);sfx 筆打勾(160);_style_for 願望清單→新年倒數;
  Ctrl+Shift+W app_edit.black_bars_toggle(bar_crop 成對黑邊 → crop_l/t/r/b,Clip._bars 再按改回);smoke s_v3_71(s_v371 是 v3.7.1 的,smoke 函式名別撞)。
- v3.72.0(dev):scenes 立體賀卡(_puc_geo 橫式左右打開/很高直式 vert 上下打開 _puc_vert/_puc_bg/_puc_page/_puc_tree)共 200;hot 立體賀卡(節日祝福,242 款,HOLIDAY_TPL 聖誕);sfx 賀卡打開(161);smoke s_v372。
- v3.73.0(dev):scenes 烤餅乾(_cky_geo/_cky_mask/_cky_edge 用 cv2.erode/_cky_cookie/_cky_bg/_cky_cutter)共 201;hot 一起烤餅乾(生活 Vlog,243 款);sfx 烤餅乾(162);_style_for 餅乾→溫馨木吉他;smoke s_v373。
- v3.73.0(12/17 發布,含 v3.65~v3.72):Ctrl+Shift+A AI 補光、Ctrl+Shift+V 分散相似照片、Ctrl+Shift+U 曝光壞掉、Ctrl+Shift+I 無聊段落快轉、Ctrl+Shift+W 裁黑邊;
  scenes 老照相館/珍珠奶茶/爆米花/種子開花/玩具小火車/千紙鶴/新年願望清單/立體賀卡/烤餅乾 共 201;hot 243 款;sfx 162;fx4 拉鍊拉開/花瓣飄過/泡泡升起/摺紙對摺(轉場 100)。
- v3.74.0(dev):Ctrl+Shift+Q app_edit.safe_zone_toggle(safe_shift 直式字幕躲開抖音/Shorts 介面:下 23%、上 9%、右 15%;render_text alpha 框;Clip._safe 再按改回);smoke s_v374。
- v3.75.0(12/17 第 2 版,含 v3.74):scenes 照片方塊(_cube_geo/_cube_bg/_cube_tex/_cube_lid/_cube_pts/_cube_draw 透視貼圖 warpPerspective 只算範圍內/_cube_bbox)、福到了(_fu_geo/_fu_bg 朱紅大門門釘/_fu_lantern/_fu_mask/_fu_card 倒福/_fu_photo/_fu_sparks,翻面用橫向壓扁)共 203;
  hot 照片方塊(照片牆)/福到了(節日祝福,HOLIDAY_TPL 新春)(245 款);sfx 方塊翻轉/福到了(164);_style_for 立體方塊→輕快流行、福字→新春喜氣;smoke s_v375。
- v3.76.0(dev,12/17 已發 2 版,下次發布):scenes 衝浪板(_srf_geo/_srf_bg 夕陽海灘/_srf_mask/_srf_board/_srf_put 插沙+沙堆影子)共 204;hot 衝浪假期(旅行回憶,246 款);sfx 衝浪板(165);
  musicgen 雷鬼假期(drums="reggae" One Drop/副歌每拍大鼓、timbre "organ" 風琴、主旋律用 accordion 當口風琴,共 22);_style_for 衝浪/雷鬼/海島→雷鬼假期;smoke s_v376。
- v3.77.0(dev):Ctrl+Shift+Y app_edit.text_beat_toggle(snap_text_times:文字開始/結束對齊 timeline.beat_marks ±0.35 秒、強拍優先,字幕/倒數軌不動,Clip._tbeat 再按改回);smoke s_v377。
- v3.78.0(dev,12/17 已發 2 版,下次跟 v3.76/v3.77 一起發布):scenes 熱可可(_hcc_geo/_hcc_bg 下雪窗+木桌/_hcc_mug 杯把在左/_hcc_wisp 熱氣/_hcc_card/_hcc_put)共 205;hot 暖暖熱可可(生活 Vlog,247 款);sfx 熱可可(166);fx4 熱氣蒸散(_steam_field,轉場 101);smoke s_v378。
- v3.79.0(dev,下次跟 v3.76~v3.78 一起發布):scenes 雨中撐傘(_umb_geo/_umb_bg 雨夜街頭光點倒影/_umb_mask 花邊傘面/_umb_canopy 照片+分片明暗+傘骨/_umb_draw J 形把手)共 206;hot 雨中撐傘(生活 Vlog,248 款);sfx 撐傘(167);smoke s_v379。
- v3.80.0(dev,12/17 已發 2 版,下次跟 v3.76~v3.79 一起發布):scenes 冰淇淋甜筒(_icc_geo/_icc_bg 粉白遮雨棚+薄荷櫃台/_icc_cone 格紋甜筒/_icc_mask 球+裙邊+滴(drip 0~8)/_icc_shade/_icc_scoop;掉下來壓扁回彈、糖粒噴、櫻桃、舊的被挖走)共 207;
  hot 甜筒冰淇淋(生活 Vlog,249 款);sfx 冰淇淋(168);fx4 融化滴落(_drip_front 直條圓頭滴,轉場 102);_style_for 冰淇淋→可愛童趣;
  速度:雨中撐傘 _umb_shade/_umb_edge 快取+cv2.erode(1080p 528→80ms/格);smoke s_v380。
- v3.81.0(dev,下次跟 v3.76~v3.80 一起發布):cards 冬至快樂(祝福賀卡,字卡 84);autodirector.holiday_of 冬至(_SOLSTICE 台灣日期,當天比聖誕優先)、HOLIDAY_TPL 冬至→冬至湯圓/暖暖毛線;smoke s_v381。
- v3.82.0(dev,下次跟 v3.76~v3.81 一起發布):scenes 冰封回憶(_frz_geo/_frz_bg 冰洞冰柱積雪/_frz_cells 原尺寸 Voronoi 碎片/_frz_frost 霜紋+斜光/_frz_frozen/_frz_cracks;凍住→裂痕長出→碎片掉在照片前面→下一張前霜從四邊爬上)共 208;
  hot 冰封回憶(生活 Vlog,250 款);sfx 冰塊碎裂(169);_style_for 冰封→感人鋼琴;smoke s_v382。
- v3.83.0(dev,下次跟 v3.76~v3.82 一起發布):scenes 燈塔夜航(_lth_geo/_lth_room/_lth_bg/_lth_beam 兩道光 3D 旋轉投影,lt=t_hit 光正對照片)共 209;hot 燈塔夜航(生活 Vlog,251 款);sfx 燈塔霧笛(170);fx4 燈塔光掃(_beam_angle,轉場 103);_style_for 燈塔→感人鋼琴;smoke s_v383。
- v3.84.0(dev,下次跟 v3.76~v3.83 一起發布):scenes 紙船漂流(_pbt_geo/_pbt_bg 小河遠山樹叢荷葉快取/_pbt_boat 側面紙船+倒影/_PBT_COLS;船漂進→照片旗子長大成相片卡→縮回漂走)共 210;hot 紙船漂流(寶貝成長,252 款);sfx 紙船漂流(171);_style_for 紙船→可愛童趣;smoke s_v384。
- v3.85.0(dev,下次跟 v3.76~v3.84 一起發布):audio.declick_edges(剪在聲音中間的頭尾 12ms 淡入淡出,連續切開的接點不加,AV_NODECLICK=1 關);
  scenes 單車兜風(_byc_geo/_byc_layers 三層可捲背景/_byc_scroll/_byc_draw 腳踏車+騎士 IK)共 211;hot 單車兜風(旅行回憶,253 款);sfx 單車鈴鐺(172);_style_for 腳踏車/單車→輕快流行;smoke s_v385。
- v3.86.0(dev,下次跟 v3.76~v3.85 一起發布):Alt+Shift+F app_edit.face_align_toggle(臉部對齊:autopick.detect_eyes YuNet 眼睛、_eye_marks、face_align_solve 兩眼中間到 FA_TARGET、水平、眼距中位數、四角反推 smin 不露黑邊、FA_MAXZ 3,Clip._align 再按改回);smoke s_v386。
- v3.87.0(dev,下次跟 v3.76~v3.86 一起發布):Alt+Shift+M app_edit.face_mosaic_toggle(AI 人臉馬賽克:autopick.face_track 門檻 0.72、Clip.face_mosaic/face_track 存專案、
  engine.face_boxes_at(來源秒,倒轉換算,±0.2 秒)/apply_face_mosaic(裁切前,馬賽克/模糊),照片調色快取 key 含 face_mosaic;馬賽克→模糊→拿掉);smoke s_v387。
- v3.88.0(dev,下次跟 v3.76~v3.87 一起發布):scenes 限時動態(_sty_geo 直式全畫面/其他比例中間 9:16 手機畫面、_sty_shade/_sty_mask/_sty_photo,進度條/頭像/貼紙/愛心飄)共 212;hot 限時動態(生活 Vlog,254 款);sfx 按讚愛心(173);smoke s_v388。
- v3.89.0(dev,下次跟 v3.76~v3.88 一起發布):Alt+Shift+B app_edit.beauty_toggle(人像自動美顏:_portrait_face 臉高≥8%,磨皮 0.24~0.4+提亮 0.12,Clip._beauty 再按拿掉);smoke s_v389。
- v3.90.0(dev,下次跟 v3.76~v3.89 一起發布):fx4 彩紙噴發(_confetti_set/_CONF_COLS,阻力+重力拋物線、翻面、最後縮小消失,轉場 104);smoke s_v390。
- v3.91.0(dev,下次跟 v3.76~v3.90 一起發布):musicgen 藍調搖擺(drums="shuffle" 12 小節、三連音搖擺、Boogie 低音,共 23 種);_style_for 藍調/公路大看板→藍調搖擺;smoke 在 s_v390 裡。
- v3.92.0(dev,下次跟 v3.76~v3.91 一起發布):scenes 出發看板(_sfb_geo/_sfb_bg/_sfb_glyph/_sfb_cell 翻牌/_sfb_row,{places} 場景內也換)共 213;hot 機場出發(旅行回憶,255 款);sfx 翻牌看板(174);smoke s_v392。
- v3.93.0(dev,下次跟 v3.76~v3.92 一起發布):Alt+Shift+P app_edit.portrait_pair_toggle(直式照片兩兩並排:pair_crop 完整顯示+裁切放大剛好半個畫面、右張到「直式並排」軌、轉場出去時右張延長淡出,Clip._pair 再按改回);smoke s_v393。
- v3.94.0(dev,下次跟 v3.76~v3.93 一起發布):scenes 回憶上色(_clr_geo/_clr_bg/_clr_field/_clr_aged/_clr_old,老照片→墨水暈開上色)共 214;hot 回憶上色(今昔對比,256 款);_style_for→感人鋼琴;smoke s_v394。
- v3.95.0(dev,下次跟 v3.76~v3.94 一起發布):scenes 幻燈片(_sld_geo/_sld_room,光束灰塵、推片、對焦、片匣)共 215;hot 老幻燈片(停格翻頁,257 款);sfx 幻燈機(175);smoke s_v395。
- v3.96.0(dev,下次跟 v3.76~v3.95 一起發布):scenes 形狀卡點(_SHP_BG/_SHP_KINDS/_shp_poly)共 216;hot 形狀卡點(蒙版變裝,258 款);smoke s_v396。
- v3.97.0(dev,下次跟 v3.76~v3.96 一起發布):scenes 電影預告(_trl_grade_lut,字卡/寬銀幕/片尾)共 217;hot 電影預告片(電影大片,259 款);smoke s_v397。
- v3.98.0(dev,下次跟 v3.76~v3.97 一起發布):places.CITIES 191 個(台灣景點 28、日韓 10);smoke 在 s_v397 裡。
- v3.99.0(dev,下次跟 v3.76~v3.98 一起發布):elements 彩紙砲(粒子,用 fx4._confetti_set,共 131);smoke 在 s_v397 裡。
- v3.100.0(dev,下次跟 v3.76~v3.99 一起發布):musicgen 搖籃曲(drums="lullaby" 三拍、無鼓,共 24 種);_style_for 新生兒→搖籃曲;smoke 在 s_v397 裡。
- v3.101.0(dev,下次跟 v3.76~v3.100 一起發布):scenes 年度報告(_yrp_stats 專案照片統計 EXIF/GPS、_yrp_bg、6 張卡片)共 218;hot 年度報告(年度回顧,260 款);smoke s_v3101。
- v4.0.0(12/18 發布,含 v3.76~v3.101):Alt+Shift+F 臉部對齊、Alt+Shift+M 人臉馬賽克、Alt+Shift+B 美顏、Alt+Shift+P 直式並排、Ctrl+Shift+Y 文字卡拍子;聲音接點去爆音;
  scenes 共 218(+15)、hot 260、sfx 175、轉場 104、元素 131、配樂 24、places 191;說明裡【v4.0 新功能】是給一鍵更新看的總整理。示意圖 docs/mockups/ai_helpers_panel.png 等 Archie 看(F129)。
- v4.1.0(12/18 第 2 版):Alt+Shift+W app_edit.white_balance_toggle(AI 白平衡:wb_cast 灰白像素+最亮白色兩種看法一致才校正,夕陽/夜景/很鮮豔的不動,Clip._wb 再按拿掉);
  scenes 照片長廊(_hal_geo/_hal_rays/_hal_bg/_hal_quad/_hal_frame_pic,3D 長廊走路、照片從牆上飄出來)共 219;hot 回憶長廊(照片牆,261 款);
  smoke 可用 AV_ONLY=s_v41,s_v41b 只跑指定檢查(開發用);smoke s_v41/s_v41b。
- v4.2.0(dev,12/18 已發 2 版,下次發布):scenes 撲克魔術(_pkr_geo/_pkr_bg/_pkr_suit 形狀畫花色不靠字型/_pkr_back/_pkr_face/_pkr_fan 扇形牌堆快取;飛起→翻面→星光→飛走,最後一張留著)共 220;hot 撲克魔術(生活 Vlog,262 款);音效用方塊翻牌/魔術變身;smoke s_v42。
- v4.3.0(dev,下次跟 v4.2 一起發布):Alt+Shift+S app_edit.ai_sharpen_toggle(AI 清晰:blur_ratio 有點糊 + noise_level Immerkær 雜訊估計 → sharpen_plan 加 sharpen 0.18~0.55,清楚/雜訊多/自己調過不動,Clip._sharp 再按拿掉);smoke s_v43。
- v4.4.0(dev,12/18 已發 2 版,下次發布):Alt+Shift+H app_edit.dehaze_toggle(AI 去霧:haze_info 暗通道中位數/最暗 2%/亮暗範圍/飽和/平均亮度/霧的顏色偏暖,haze_plan 用 fx._lut 公式反推亮度+對比把最暗拉回 0.06、加飽和;很亮的/雪地/偏黃沙灘/鮮豔的不動;Clip._haze 再按拿掉);smoke s_v44。
- v4.5.0(dev,下次跟 v4.2~v4.4 一起發布):scenes 夏日風鈴(_frn_geo/_frn_bg 屋簷藍天遠山樹叢快取/_frn_bell 玻璃風鈴金魚或小花/_frn_card 和紙照片卡,整組以掛勾為支點 rotate 擺動、換張一陣風+卡片橫向壓扁翻面)共 221;hot 夏日風鈴(生活 Vlog,263 款);sfx 夏日風鈴(176);_style_for 風鈴→日本和風;smoke s_v45。
- v4.6.0(dev,下次跟 v4.2~v4.5 一起發布):Alt+Shift+N app_edit.ai_denoise_toggle(AI 降噪:noise_level→denoise_plan 0.25~1,DN_MIN 3、DN_FULL 11;fx.denoise_img 色彩通道半解析度模糊+亮度 bilateralFilter(空間範圍依畫面大小縮),apply_color 一開始做;Clip.pdenoise(聲音降噪是 denoise),屬性表「畫面降噪」、FX_FIELDS;Clip._pdn 再按拿掉);smoke s_v46。
- v4.7.0(dev,下次跟 v4.2~v4.6 一起發布):scenes 河燈祈福(_rvl_geo/_rvl_bg/_rvl_lotus/_rvl_box/_rvl_small,夜河月光、蓮花座紙燈箱、倒影逐行搖)共 222;hot 河燈祈福(節日祝福,264 款);音效用紙船漂流;_style_for 河燈→東方古風;smoke s_v47。
- v4.8.0(dev,下次跟 v4.2~v4.7 一起發布):Alt+Shift+V app_edit.vivid_toggle(AI 鮮豔:vivid_info/vivid_plan,VIV_MAX_SAT 0.22、VIV_BW 0.05、皮膚多少加;自己調過飽和/去霧過/套濾鏡的不動;Clip._vivid 再按拿掉);smoke s_v48。
- v4.9.0(dev,下次跟 v4.2~v4.8 一起發布):fx4 散景光斑(_bokeh_set/_BOKEH_COLS,1/4 解析度畫光斑+濾色,轉場 105);smoke s_v49。
- v4.10.0(dev,下次跟 v4.2~v4.9 一起發布):Alt+Shift+A app_edit.ai_autofix_toggle(一鍵 AI 修圖:AUTOFIX_STEPS (_wb 白平衡、_haze 去霧、_light 補光、_pdn 降噪、_sharp 清晰、_vivid 鮮豔) 依序呼叫各 toggle,已做過的跳過、undo_stack 合成一次、再按全部拿掉);smoke s_v410。
- v4.2.0~v4.11.0(dev,12/18 已發 2 版,**還沒發布**,下次一起推 main):scenes 撲克魔術/夏日風鈴/河燈祈福 共 222、hot 264 款、sfx 176;
  AI 快速鍵 Alt+Shift+S 清晰、Alt+Shift+H 去霧、Alt+Shift+N 降噪(Clip.pdenoise,屬性表「畫面降噪」)、Alt+Shift+V 鮮豔、Alt+Shift+A 一鍵 AI 修圖(AUTOFIX_STEPS 一次做完、一次復原);
  fx4 轉場 散景光斑(v4.9)、流星劃過(v4.11,_meteor_field)共 106;smoke s_v42~s_v411。
- v4.12.0(12/18 Archie 回來說「可以動手」後發布,含 v4.2~v4.11):F129 一鍵AI 頁最上面「照片小幫手：修畫面 / 人臉整理」「音樂小幫手」
  (library.HELPERS (名字, 快速鍵, 主視窗方法, 說明)、HelperButton 名字+下面灰色小字快速鍵、HelperGrid 放得下兩欄否則一欄,各組用全部按鈕算一樣寬;
  原本按鈕往下移);修正一鍵AI 頁被長按鈕撐寬右邊被切掉(① 交換包/③ API/精華短片 改兩行);smoke s_v412(按鈕都接到功能、沒被切、頁面不超寬)。
- v4.13.0(dev):F145 影片精靈 `wizard.py`(Archie 看過示意圖 docs/mockups/video_wizard.png 說可以動手):一鍵AI 頁最上面金色「影片精靈」→ show_right("wizard")
  (prop_stack index 5,上方區域暫時變高 0.7,跟字幕表共用 _vs_saved);WizardForm(Excel 式 ROWS:資料夾(最近用過+📁 選資料夾…)/影片種類 KINDS/分段方式 SPLITS/長度/比例/風格 AD.STYLES/音樂 MUSICS/片名/每段標題/AI 修圖,
  換種類帶出 KIND_DEFAULTS 分段+風格)、SegTable(段/日期(窄時隱藏)/地點/張數/用 勾選)、scan_folder(含子資料夾)+quick_info(EXIF 時間、GPS 城市、子資料夾)+make_segments
  (依日期 >12 天改依月份、依子資料夾、依拍攝時間隔 2 小時、不分段);app_more.wizard_scan/wizard_make → _pro_film(wiz=):每段各自 smart_order(不跨段)、ratio、
  pick_template_for(有固定大字的範本只給 KIND_FAVORITE 對的種類)、章節:依日期用 day_chapters、子資料夾/時間用 wizard.seg_chapters(每段只一次)、AI 修圖 ai_autofix_toggle 併成一次復原;
  沒歌就照種類 make_music(長度=要的長度);autodirector.target_length 加 3/5 分鐘。smoke s_v413。
- v4.14.0:GPU 盡量幫忙。**ffmpeg 換回 8.1**(ffmpeg-bin 分支 BtbN n8.1 win64 gpl shared,avcodec-62):ffmpeg 9 的 NVENC 用 SDK 13.1 要驅動 610+,
  GTX 10 系列(Pascal)最高 580 驅動 → 9 版永遠開不起 NVENC(Archie 的 GTX 1050 Ti 驅動 582.78);8.1 用 SDK 13.0 只要 570+。workflow 備用下載也改 n8.1。
  export.HW_REASON/hw_reason_text(ffmpeg 錯誤 → 中文原因,顯示在輸出狀態);engine.HWDEC_MIN_PX 720p 以上就 -hwaccel auto;
  accel 量測 v3:_bench_ops 模糊/縮放/移動旋轉/扭曲分開量,快 1.1 倍以上就交給顯示卡(_STATE["ops"]、_use(img, op)),summary_lines 列各項。smoke s_v414。
- v4.15.0(F148-1,Archie 12/20 說動手):左邊素材區 Filmora 式:library.LibTabButton(程式畫圖示 _tab_icon,選到青綠 _TAB_COL+底線)9 個分頁 媒體/音訊/標題/轉場/效果/濾鏡/貼圖/範本/AI,
  LibTabPage(左 QTreeWidget#libcats 側欄:每項 全部/★我的最愛/最近用過/分類,選到的才展開;上面 QLineEdit#libsearch 搜尋=分類∩名字;右邊放舊頁);舊 13 頁照舊建(self.old_pages),
  _tidy_old_pages 藏舊頁的標題/分段/分類選單(_fx_page 新增 w.switch/w.picks/w.segw/w.cat_stack/w.title_lab/w.head_row);_tab_spec 對應表;show_page(舊頁名) → self.pages[舊名]=(分頁, 項目);
  transition_cats() 依名字關鍵字分 10 類+其他。app.auto_zoom(依主螢幕寬:≥2400→1.5、≥2000→1.25、≥3400→2;建立 QApplication 前用 GetSystemMetrics),
  UI_ZOOM 加 自動/150/175/200%,預設 字體「標準」、介面縮放「自動（依螢幕）」(ui_v415 一次性把舊預設「小」「跟 Windows 一樣」改掉);layout_sizes_v415(舊版面不沿用),預設左邊 0.4;
  fxgrid.THUMB 132×74;「輸出影片」→「匯出」。輸出速度報告:Engine.prof/_prof_add/prof_label(爆款場景/元素/字卡/文字/照片影片(特效)/轉場分開),子行程回傳 prof,
  export.speed_report/speed_text/LAST_REPORT,輸出完成訊息加「最花時間」。smoke s_v415。還沒做:上面選單 檔案/編輯/工具/檢視/說明。
- v4.16.0(dev,不打包):F149 第一階段 `glcomp.py`(moderngl 離屏 OpenGL;GLLayer 來源+2×3 矩陣、貼圖快取 key=c.id 同大小改內容、縮小 <0.6 用 mipmap;混合 一般/濾色/正片疊底 跟 fx.composite 同公式;
  moderngl 的 enable 要用 moderngl.BLEND 不是 GL 數字)。Engine.enable_gl(只 preview=False;accel.gl_ok() 或 AV_GL=1;AV_GL=0 關)、frame→_frame(t, gl):畫布在 CPU/GPU 之間搬(clear 只有背景色時不上傳),
  clip_layer(gl=True) 可以就回傳 GLLayer;轉場/招牌鏡頭/調整圖層/字卡縮小/要做動態模糊的那格/模糊背景 → CPU;出錯整格 CPU 重算並關掉 gl。
  accel plan v4 "gl"=bench_and_check(1920,1080)(畫面差 <2、不是軟體模擬、比 CPU 快);匯出設定 gl「算畫面用顯示卡」;export LAST_GL;workflow 加 moderngl、--collect-all glcontext。smoke s_v416。
- v4.17.0(dev,不打包):F148-2 轉場照 Filmora `app_trans.py`(TransActions mixin:sel_trans、select_trans(播放頭到轉場中間)、show_trans_props(props kind "transition":種類/長度,太長標紅不存)、
  remove_trans、trans_to_all_seams(同一軌,長度不超過 max_trans=前後兩段較短)、apply_trans_at、trans_menu 右鍵);timeline trans_marker/trans_at(body/edge)/seam_at、_paint_trans 青綠小方塊+蝴蝶結,
  拖轉場時接縫亮(trans_drop),拉右邊線 drag mode "trans_dur";右邊 trans_info/trans_pic/trans_wrap 兩顆按鈕;Delete 選著轉場=拿掉;選著轉場時轉場頁雙擊=換種類。轉場仍存在後一段 c.trans。smoke s_v417。
- v4.18.0(dev,不打包):F149 GPU 第二階段:glcomp._TFS 轉場 shader(TRANS 25 種,照 fx._transition 公式;A/B 先用 draw(target=) 畫進兩張 RGBA 圖層再混合,fetch 手動雙線性外面=0 跟 warpAffine 一樣)、
  grade_of(prm, c) 影片調色(_lut 查表 256×1 貼圖/飽和/暗角/3D 調色表 LUT texture3d 在 _FS 裡;special/模糊/銳利/顆粒/降噪/天空/曲線HSL色輪比對美顏/特效/去背 交回 CPU;**取樣器單元在 __init__ 固定(tex 0、lut 1、lut3 4),不同種類放同單元整個畫不出來也不報錯**),engine clip_layer gl_grade、_frame 轉場 GL 路徑;
  bench_and_check 也比 diff_grade/diff_trans,accel plan v5;smoke s_v418。**分支判斷(像 p<0.5)在 Python 算好當 uniform 傳(first_half),shader 裡 float32 在 0.5 附近會判斷不同**;沒用到的 uniform 會被拿掉,設值會 KeyError。
- v4.19.0(dev,還沒發布,Archie 說先不要打包):F149 第三階段:glcomp 全部 9 種混合(XBLENDS 變亮/變暗/加亮/差異/疊加/柔光 用 _snap_base 複製畫布當 basetex、shader xblend 照 fx._blend8)、
  只有調色的調整圖層(engine._adjust_gl → GLCompositor.adjust)、遮罩轉場 15 種(kind 15:MASK_FX2 用 fx2._MIXCAP 只拿 _mix 的遮罩、MASK_FX 像素/顆粒溶解同一個亂數;閃黑 16、頁面滑出 17、四塊分割 18、對角分割 19(fetch2 只取一塊),共 44 種在顯示卡)、
  模糊背景(GLLayer.under 底圖,_blur_fill(copy=False),不透明+一般混合+沒有顯示卡調色才做);smoke s_v419。
- v4.20.0(dev,不打包,Archie 12/20 說可以動手):F148-3 右邊屬性 Filmora 式 `propsui.py`:LAYOUT(依片段種類:大分頁→小分頁→(頁種類 sec/color/speed/kf/ai, 區塊));區塊 S(標題, 欄位, 開關 None/"def"/(欄位, 關的值));
  PropNav(大分頁 bigtab+小分頁 subtab,select_page/find_key)、SectionPanel(QScrollArea,load 同簽名只 refresh、收合記 QSettings props_open、jump_from Enter 跳下一區、toggle_section 取消勾=回預設且記住、再勾還原)、
  SecTable(ExcelTable:名稱|拉桿 NoWheelSlider|數字|◇◆,非數字列跨兩格;顯示/檢查/存檔全交給 PropTable 同一列 → 輸入方式同一種)、ai_page(照片小幫手)。
  app:props_page(CurrentStack:section_panel/props/ai_props)放在 prop_stack index 0;b_view「完整表格」(QSettings props_view 分區/表格);_apply_nav、focus_prop_key、set_prop_tab(sync=);PropTable.refresh → app._props_refreshed。
  smoke s_v420(含每種片段 rows_for 的每一項都有放在某一區)。
- v4.21.0(dev,不打包,Archie 12/21 說可以動手):F148-4 匯出頁 `exportpage.py`(ExportPage:app.main_stack 第 2 頁,show_right("export")/Ctrl+E/匯出按鈕 → open_export_page;
  DESTS 9 個要放到哪裡(一鍵預設+另外設定),中間 PropTable("export") 多了「存檔」檔名/保存至(export_folders 最近資料夾+📁 選資料夾…,不存在/壞檔名標紅不存),
  右邊封面(背景執行緒 cover.best_time n=8)、摘要、gpu_text、projtools.preflight(錯誤不能按匯出)、_ratio 不合給「畫面改成 9:16」按鈕;
  狀態 edit/run/done:進度、已花/還要、停止(jobs.cancel)、打開資料夾;export_speed(QSettings)記速度給預估時間;ExportSettings filename/folder/dest,export_cfg 記住(檔名每次重取)。
  app_actions.do_export 拆成 export_plan/export_start(path, on_all, on_fail)。smoke s_v421(真的匯出 1 秒 480p)。
- v4.22.0(dev,不打包):F149 收尾:glcomp.read_yuv(_YFS/_UVFS:畫面在顯示卡上轉 YUV 4:2:0 BT.601 有限範圍,跟 ffmpeg swscale 差 0.05,
  U/V 2×2 平均)、rgb_to_i420(CPU 同公式,cv2.transform+INTER_AREA;cv2 的 COLOR_RGB2YUV_I420 不是平均,不要用);Engine.frame_yuv(最後在 CPU 的格子也送上去轉);
  export.use_yuv(gl 有開、寬高雙數、accel.gl_yuv_ok)→ _Encoder in_fmt "yuv420p",prof "__yuv__";bench_and_check 加 diff_yuv/yuv_ms,accel plan v6;
  預覽也用顯示卡:RenderWorker._try_gl(accel.gl_ok_now 不等量測、use_gl 跟匯出設定「算畫面用顯示卡」、AV_GL_PREVIEW=0 關;測試用 RenderWorker.force_gl,不用環境變數開),
  Engine.enable_gl(allow_preview, checked),GL 資源只在預覽執行緒放掉(_close_all);說明視窗「預覽畫面」。smoke s_v422/s_v422b。
- v5.1.0(12/21 發布,Archie:「可以 V5.1 版了」,含 v4.15~v4.22):Filmora 式介面四步(素材區、轉場接縫、右邊屬性分區、匯出頁)+ 顯示卡算畫面(放照片影片/轉場 44/調色/混合/YUV/預覽);
  說明裡【v5.1 新功能】是一鍵更新看的總整理。
  打包時修正:engine.apply_face_mosaic 模糊橢圓參數要整數(OpenCV 4.14);預覽顯示卡不再跟著 AV_GL/AV_GL_PREVIEW=1 開(兩條執行緒同時開 OpenGL 在 Windows 會當,測試改用 RenderWorker.force_gl);
  CI 的 Windows 開不起 OpenGL(GL 測試會自己跳過);smoke 開 faulthandler、workflow 失敗時印出 progress/report。zip 約 338MB(4 個 part)。
- v5.2.0(12/21 第 2 版發布,Archie:「免費做得到的 Filmora 功能現在就做」):audio.EQS 等化器 10 種(Clip.eq,_clip_chain 加在 atrim 前;propsui AUDIOEQ);
  Alt+Shift+Y app_edit.audio_sync(_onset_env/sync_offset:8kHz 起音包絡 FFT 互相關,不明確回 None);`chapters.py` 章節進度條(chapter_list 標記→章節/倒數字卡/旅行字卡,
  Project.chapter_bar,匯出設定 chapter_bar,engine 最後畫);Clip.deflicker(VideoSource vf deflicker);Clip.matte 軌道遮罩(engine.MATTES/_find_mattes/matte_alpha,正上方軌當形狀);
  Ctrl+Shift+E 歌比影片短 → app_edit._music_extend(副歌對齊小節重複 k 次+原本結尾,多的修掉淡出,_remix/_remix_of 再按接回);smoke s_v52。
- v5.3.0(dev,F150,Archie 12/22 說可以動手):素材區省空間:fxgrid.CardList(一排幾張依寬度算 CELL_MIN/CELL_MAX,剛好排滿)+CardDelegate(圓角圖、一行名字、選到青綠框、最愛 ★);
  FxGrid 平常只顯示一張代表畫面(_STILLS,StripWorker "still" → demo.Renderer.still,存 cache/thumb_版本/,smoke 不用快取),滑鼠移上去才算 10 張動畫(_STRIPS,_set_hover);
  demo._SHOW 挑過的橫式照片 + show_photo(kind, name, k)(依在那一頁的順序選,相鄰不同;轉場 k=1 第二張)、_dark 文字/貼圖/進出場深色底、_PLAIN_ONES 不好看的不用、_FACES 補齊;
  data/demo_photos 新增 n_*.jpg 59 張(WordPress CC0,tools/get_demo_media3.py + assets3.yml → assets3 分支,人工挑過);
  library.CardButton(圖示 _card_icon 程式畫 + 名字 + 快速鍵小字,自己記高度 _h 因為樣式表會蓋掉 minimumHeight)/HelperGrid(一行三張,放不下 2、1 張;4 顆排 4 或 2×2),HelperButton 繼承它;
  頁面 w.lib_buttons = 搜尋框旁邊的小按鈕(套用全部/＋自己的圖/★ 自動成片/＋加入);只有一項的分頁側欄直接列分類(setRootIndex);AI 頁分類 ai_heads/ai_jump。smoke s_v53。
- v5.4.0(12/22 發布,Archie:「還有要改的嗎?一起做一做再打包」,含 v5.3):`charts.py` 圖表數據字卡 6 種(字卡 90;parse_rows「名稱 數字 單位」,負數紅,單一數列用重點色、圓餅用 CATCOL 固定順序、超過 6 項併成其他;cards.py 最後才 import);
  subs.fill_gaps(工具 ▸ 補滿空白,1.5 秒內);字幕表按鈕改 HelperGrid 4 欄;剪同款說明移到格子下面(以前直排擠小示範畫面);字幕表/精靈/設定不顯示關鍵影格按鈕;
  fxgrid.CardList 捲軸固定顯示(AsNeeded 時 Qt 多扣一次捲軸寬,少一欄)。smoke s_v54。
- v5.5.0(12/22 第 2 版發布,F152/F153,Archie 看過示意圖說可以動手):`mixer.py` MeterBar(時間軸右邊,app.master_env=預覽混音檔的音量,AudioPrep 算好;_meter_tick 20 次/秒)、
  MixerPanel(prop_stack index 6,show_right("mixer"):Strip/Fader(-40~+12dB,拉到底=沒聲音)/NumCell(Excel 式一格)/一鍵 preset/EnvWorker 背景單獨算每一軌 track_envelope),
  Track.pan、Project.master_pan/limiter,audio.pan_filter;begin/commit 一次拉動一個復原,app.remix_soon 播放中重新混音接著播;preview.AUDIO_KEYS;舊的 preview_*.wav 會清掉。
  `exportqueue.py` 匯出清單(ExportPage.body 兩頁,show_tab;QueuePage.items 存 QSettings export_queue,目前專案存快照 data_dir/匯出清單/ID.avproj,app.proj_token 分辨還是不是同一個專案,
  **換成另一個專案(開新、開檔、整支重做)要呼叫 new_token()**;QueueTable 錯誤跟著那一支走(bad)、最下面空白列選專案就加;app.export_job 一支、export_plan(exp, mode));exportpage.apply_dest 共用;
  「抖音 / Shorts / Reels」按鈕改短成「抖音 / Shorts」(F154);app.OverflowRow 字體變了會重新算(LayoutRequest),工具列字不再被切。
  **OpenCV 偵測器(YuNet、Haar)和 ONNX 模型不能兩個執行緒同時用**(Windows 會記憶體寫壞、App 直接關掉):autopick._DET_LOCK/_Locked、ai_local._Session._lock。smoke s_v55。
- v5.6.0(12/23 發布,F155,Archie 12/22 看過示意圖說可以動手):時間軸畫出真正的樣子 `tlpics.py`(TimelinePics.get(slot,key,fn) + PicWorker 背景執行緒,用真的 Engine 算:job_solo 文字/字卡/貼圖去背裁切、
  job_element、job_frame 效果/濾鏡/範本場景/動態(影片用 _frozen 取一格、_calm 關掉 AI)、job_trans 前後兩段正在換;signature() 內容改了才重算,播放/拖曳/匯出時 sync() 先停);
  timeline._paint_look/_paint_label(tag_of 青綠小標籤)、_paint_trans_box;**轉場位置 Clip.trans_at**(比例:0=下一段開頭(舊專案、範本)、0.5=正中間(手動加的預設)、1=上一段結尾),
  Project.trans_span(c) 算範圍;engine._frame 播前一段時就開始換(early/ta/tb/tp),clip_layer lt<0 用 _head_room(影片剪掉的前面)繼續動;加轉場一律用 app.new_trans(c, name, dur),不要直接設 c.trans;
  時間軸 trans_rect(縮小時至少 30px)、trans_at 回 left/right/body、seam_drop(±12px 正中間)、app_trans.drag_trans(正中間兩邊一起、其他只動一邊)、rooms/max_trans;屬性「放在」。
  修正 OverflowRow:set_mode 會把按鈕叫出來卻沒重算 → row._refit()。smoke s_v56。
- v5.7.0(Archie 12/24 說「開始做吧」):`lyricsync.py` 歌詞逐字對時間 2.0(24 秒一段、每段移 14 秒,提示=從上一段唱到的那句開始的歌詞,
  只取每段中間;align_chars 拼音 DP(同字 0、同音 0.2、近音 0.65、跳歌詞 1.0、跳聽到 0.6);char_times 沒對到的字內插、一字最多 0.9 秒;
  sync → (每句 {t0,t1,chars}, 對上比例));ai_local.auto_lyrics 先用它(對上 ≥40%)、不行用 _auto_lyrics_old,chars=True 回傳逐字,LAST_SYNC;
  size="auto"→gpu.whisper_size(NVIDIA CUDA+VRAM≥5GB medium、RAM<6GB base、其他 small);app_more._rows_from_starts 有逐字就給 words(卡拉OK)、
  app_ai 歌詞對時間有逐字就 c.words+卡拉OK填色。`lyricmv.py` 歌詞 MV(plan_segments 換照片對在句子開始前 1.2 秒、照片多挑分數高的;
  photo3d 有臉推近/風景左右環繞、SOFT_TRANS、亮的配太陽光束暗的金粉/散景、漏光金色、灰塵粒子、直的照片用 EditActions._face_box/_face_crop_for 裁、
  重複的句子=副歌用金字宋體大字、片頭片尾+作者金色斜體;find_lyrics 歌旁同名 txt/lrc/srt 或資料夾唯一 txt);wizard KINDS「歌詞 MV」→ app_more.lyric_mv。
  顯示卡:gpu.is_discrete(VRAM≥2GB、Intel Arc、NVIDIA≥900MB)、best_adapter 獨顯優先、prefer_high_performance(筆電多張顯示卡:HKCU UserGpuPreferences GpuPreference=2,只在打包版)、
  whisper int8_float16 優先(新卡)、encoder_order 跟廠牌;accel plan v7 workers 也看 VRAM(顯示卡合成每段約 0.9GB)、summary_lines 加顯示卡種類/語音辨識/編碼順序/貼圖預算;
  glcomp.tex_budget_mb 貼圖快取依 VRAM 1/3。smoke s_v57。
- v5.8.0(Archie 12/24 說動手):`ytext.py` 歌詞 MV(Project.made_by 開頭「影音工坊 歌詞 MV」)匯出後 export_start.done 背景寫「_YouTube說明.txt」
  (key_lines:被別句包含/重複的句子當重點、chapters:換照片處那句當章節、00:00 開始、≥3 個、相隔 ≥10 秒、最多 12、photo_credits 讀素材資料夾 出處紀錄.csv/照片出處.txt、標籤)
  和「_封面.jpg」(cover.make_cover,拿掉 text/card 再找最好的一格);lyricmv 可放影片(_video_clip:tpl2.best_window 挑精彩段、太短放慢最多 0.5 倍、mute;撐不住一段的影片不用),
  app_more.lyric_mv 素材不含上次的「_封面」圖。smoke s_v58。
- v6.0.0(12/25 Archie:「好 請打包 v6.0」;開發時叫 v5.9,沒有單獨發布 v5.9):F124 `smartfilter.py` AI 智慧濾鏡 Alt+Shift+C(app_edit.smart_filter_toggle,Clip._sfilter 再按還原):CLIP 影像模型
  (ai_local MODELS "clip",Xenova/clip-vit-base-patch32 vision_model_quantized.onnx 89MB,HuggingFace,第一次用 ensure_model 下載),
  類別文字向量 data/clip_cats.npz(tools/make_clip_cats.py 用文字模型事先算,改 CATS 一定要重跑),CATS (類別, 英文描述, 濾鏡, 強度倍率),
  MIN_PROB 0.30 / MIN_GAP 0.06 不確定不動、黑白不動、有 filter 或 lut 的不動,AMOUNT 0.55;
  F146 ai_claude TASKS 加「依影片寫歌詞（Suno）」(回覆 song 欄位 → app_ai.claude_song 存 songwriter.save_song、音樂頁顯示)、「寫故事旁白」、
  「改這一段」(focus_of 選取或播放位置的片段、task_text、交換包 專案.json focus;apply_ops(focus) 範圍外的 move/trim/delete/split/set 和 subtitles 略過;
  app._claude_focus 記 (proj_token, focus));smoke s_v59/s_v59b(CI 沒模型只測假分類)。
  再加(12/25,Archie:「token 還 3 小時,請努力加強」「同時寫使用說明書」):
  **說明書** 雲端版 Claude Docs(https://claude.ai/artifact/F2y1pkTKHaeL5eygwQKcuq)和 data/manual/manual.md+jpg 同一份內容,**改功能時兩邊都要改**,截圖用 tools/manual_shots.py;
  `helpview.py` HelpWindow(F1;app.open_help("說明書"/"快速鍵"/"新功能"/"顯示卡"),內容 app.key_rows()/help_text()/gpu_info_text());以前 QMessageBox 放 945 行、高 58,425px,看不到下面。
  `tools/fuzz.py` 亂按測試(隨機呼叫快速鍵,檢查重疊/聲音對不上/存檔/復原;一次只跑一個行程,會吃 2GB);抓到並修好:
  model.partner_of/starts_of/follow_links(分離的聲音跟著影片移)、retime_clip(改長度/速度時後面讓開)、unstack_audio(after_edit 呼叫)、接點容許 0.02 秒、History.undo 跳過空的復原點、ripple_delete 連分離聲音;
  剪開接續:Clip.part/joint_in/joint_out,model.joint_of,engine._joint_view(兩半還接在一起就用原本那段的時間算運鏡/進出場/場景/字卡/卡拉OK),關鍵影格 "part"(快慢曲線的一段);
  `memcache.py` byte_lru/ByteDict(照記憶體大小淘汰,**快取大圖一律用這個,不要用 lru_cache 數張數**):load_picture/frozen_frame/_grade_cache/_bfill/_pcache/scenes._raw/text._render_cached;
  lyricmv.MV_STYLES 6 種+pick_style(看歌詞);smartfilter.GROUPS/topic(大類+人臉)→ wizard SPLITS「依照片內容（AI）」、app_edit.select_topic;smoke s_v59c/s_v59d。
  AI 健檢 `checkup.py`(scan 在背景跑專案複本 → Finding(key,title,ids,fix,data);report 清單文字)、app_edit.ai_checkup/apply_checkup(工具選單;用原本各自的 toggle 修、合成一次復原;拍糊/重複/曝光壞掉只選起來不刪);
  判斷修準:EditActions.light_need(=light_plan+light_keep:夜景/剪影/黑底/臉上有反光就不動;有 CLIP 模型時夜景/星空/夕陽不動)**補光一律用 light_need,不要直接用 light_plan**、
  noise_level 看最乾淨的 10% 小塊(毛草布紋不算雜訊)、bar_crop 黑邊內側要整條是畫面(黑底主角不算)。180 張示範照片誤判 補光 62→12(有模型 6)、雜訊 23→5、黑邊 5→1;smoke s_v59e。
  使用指引 `guide.py`(Archie 12/25 說請動手):HINTS 選到/打開什麼就說一句(看過 3 次不再說)、TRICKS 32 個技巧(when(Facts) 看目前內容適不適合;Step.act 主視窗方法、sel、done、go;**再按會改回的功能一定要給 done**)、
  GuideCard 放在 library.stack(點上面分頁就回來)、do_all 合成一次復原;總開關 cfg.guide(右下角 Switch、說明選單、設定,都走 Guide.set_on);下面一行 = 訊息(say)和指引輪流(Guide.said 決定訊息留幾秒,status.text() 照舊)。
  `finder.py` 最上面「想做什麼」(Ctrl+F):WORDS 平常的說法 → 功能名稱,**加新功能時順便加一行**;點別的地方就放開鍵盤。`startpage.py` 開始畫面(main_stack 一頁,開程式和「檔案 → 開始畫面」);
  換做別支影片前 stash_project() 先存好(影音工坊專案 資料夾+最近的專案)。AI 頁 ai_stack:0 常用、1 全部(show_ai(分類))。b_snap/b_magnet/b_ripple 現在是 QAction(對齊與接合選單)。
  小螢幕(<1540)比例收成一顆「16:9 ▾」(compact_top)。smoke s_v59f。
- v6.1.0(Archie 12/26:「首頁太空洞」→ 看過會動的示意圖後說「看起來還不錯…真的要能帶你進去做…要是影片動畫」):`startpage.py` 重寫成 Filmora 式首頁:
  左邊 NavButton 選單(首頁/我的影片/全部範本/學技巧/說明書、＋新影片),中間 CARDS 9 格 FilmCard 播 data/home/*.mp4(tools/make_home.py 產生,steps.json 是三個步驟開始的秒數),
  Reel 一條背景執行緒輪流算 9 格(先轉成 jpg 放記憶體、縮到剛好大小、busy = 還沒畫完就跳過;看不到首頁就停),字和陰影 _overlay 只畫一次;RecentCard 有縮圖(project_picture)。
  app.start_way(k):**先選檔案(取消就留在首頁)再開新的**,photos/mv → 精靈已填好資料夾、hot/vertical/greet → _start_template 用自己的照片預覽(hot_mine=proj_token 時換哪一款都看自己的照片,_vs_saved 預覽放大)、
  photo3d/fix/subs 直接做、edit 排上時間軸;_home_top 首頁藏剪輯按鈕。demo.MY_RATIO 剪同款預覽照專案比例;_pro_film 做好會 close_demo。smoke s_v61(9 格都在播、每格真的按下去、真的做一支直式)。
- v6.2.0(**在 `wip59` 分支,還沒合併到 main、還沒打包**;Archie 12/30:「可以做的全部動手做,local AI 要成為助力」「新手卡住時 AI 也要跳出來協助,甚至幫忙作業」):剪片助手。
  `assistant.py` FNS 約 70 種工作(Fn:主視窗方法或小動作、on 對什麼做、mark 做過的記號、need、cuts)、quick()(程式先聽:WORDS 說法只對上一個功能才算)、SYSTEM/SCHEMA/parse(本機 AI 只能挑功能;said() 數字和字話裡沒有就丟掉)、
  blocked/describe(照實說,不用 AI 的句子)、chain(沒音樂先配樂)、Runner(一次復原、片段不見自動還原、對拍前等拍子分析);**加新功能要在 FNS 加一行、WORDS 加說法**,考試 tools/eval_assistant.py(9B 100/103,4B 95/103)。
  `localai.py` 引擎 llama-server(打包在 _internal/llm,tools/get_engine.py 抓 Vulkan 版;只連 127.0.0.1、每次換鑰匙、--offline、Windows job object 跟著關)、LocalAI(用到才開、10 分鐘沒用就關、匯出 hold/release)、
  模型**和小管家共用** %LOCALAPPDATA%\\LocalButler\\models(9B 優先,cfg.brain 可自選)、Download(續傳、核對 sha256)。`aipanel.py` 右邊面板(prop_stack index 7、show_right("assistant");開著時 select/refresh_props 不換頁)。
  `aitext.py` 改錯字(RULES 同音字規則+AI+safe_fix 讀音把關)、翻譯、片名旁白歌詞、explain 錯誤白話。`helper.py` 新手卡住(素材沒排/一直要先選/一直復原/工作失敗/照片排好卻停住)右下角小卡片,跟使用指引同一個開關。
  `netgate.py` **每個連網的地方連之前都要 check(代號)**(smoke 掃原始碼),設定「上網」三種;auto_check_update 預設不連。`app_help.py` HelpActions。whisper 已下載就 local_files_only。
  smoke s_v62(AV_LLM_EXE/AV_LLM_MODEL 有設就用真模型);.github/workflows/test-ai.yml 推 wip59 時在 Windows 用 4B 真的測。
- 看懂整支影片(開發中,在 `claude/project-thread-71vbwz` 分支,接在 v6.2 後面;Archie 12/30:「全面性的了解,而不是片面的去處理」「很多會本末倒置、畫蛇添足」):
  `understand.py`:Watcher(背景看片,改過、手停下來才看;播放/匯出不看;`need(fn)` 等看完)、look_all → View(每段內容/人臉/日期地點/有沒有人說話/毛病、副歌、拍子、像哪一種影片)、
  Mind(app.mind:goal 想做成什麼 → 存在 Project.goal、no 說過不要的、log 最近幾句)、ideas() **有根據的建議(理由是程式量到的)**、fine() 已經好了就照實說不動、text() 給 9B 看的整支影片。
  assistant.reply() 用 View 核對 AI 的回覆:「請你看」只能從 ideas 挑、「聊天」不動手、goal 他真的說過才記;is_open() 沒說哪裡的話直接走 aipanel.review();aim() 沒說哪一張的修圖直接指到有問題的那幾張。
  **加新功能時:會不會「其實不用做」?會的話在 fine() 和 CHECK 加一行;要主動建議的在 ideas() 加一行。** checkup.look() 有快取,同一個檔案只看一次。
  考試 `tools/eval_whole.py`(真的照片、聲音;Q 寫程式時看過、Q2 沒看過,不可以為了 Q2 改程式);test-ai.yml 改成在 Windows 用 9B 分五份同時考。smoke s_v63。
- 上網的界線(Archie 12/30):**可以下載,不可以把素材、影音、個人資料傳出去**。12/30 看過程式碼,會送出內容的只有三個,都會先問:① 直接請 Claude(要自己填 API 金鑰):送縮圖、檔名、時間軸、字幕、要求;
  ② 請 Claude 寫歌(同一把金鑰):送主題和曲風;③ 線上語音(edge-tts):送要唸的那段文字,不同意就改用 Windows 內建聲音。交換包、狀況報告只存在電腦或剪貼簿,他自己貼出去才會離開。要不要拿掉①②③等 Archie 決定。
- 看懂整支影片，12/30 晚的結果（還在 `claude/project-thread-71vbwz` 分支，沒有合併、沒有打包）：
  - 9B（和 Archie 電腦同一個檔案）在 Windows 只用 CPU：`eval_whole.py` 73/79（四組 28/29、19/20、14/15、12/15；v6.2 考同一份是 12、12、9、11，共 44/79。**第四組才是真的沒看過的：12 對 11，差不多**；進步主要在「不該動時不亂動」和「找得到是哪一張」），舊考卷 `eval_assistant.py` 99/103（v6.2 是 100/103）。
    一題 5~40 秒，看雲端電腦快慢；Q2~Q4 都看過答案了，下次要出新題才算「沒看過」。
  - Archie 電腦實測（小管家專案回報，1050 Ti）：載入 10 秒、短問題第一個字 1.4 秒、附長資料 33 秒、每秒 6.4 個字、顯示卡記憶體 3,871/4,096 MB。→ 影片先在背景看好存著、讓 AI 先讀好（`_warm`）、回答限短、程式聽得懂的不問 AI；**給 AI 看的字越少越好**。
  - **不要把建議的功能名稱列給 AI 看**：它會不管人家說什麼都順手全加上去（舊考卷掉到 84/103）。`understand.text()` 只寫事實，建議由程式 `ideas()` 挑；`only_asked()` 一句話只做一件事；`purpose()` 補記影片做給誰。
  - 還會錯的：「音樂換成鋼琴的」（現在會說已經有音樂了）、「最後怎麼靜靜的」、「只要看他講話，其他照片不要」、「我不會弄，你直接幫我做一支」。
  - 模型檔放哪裡都可以（Archie 放在 E 槽）：不翻硬碟，助手面板「我已經有了，選檔案」選一次就記在設定 `brain`；檔案不見了照實說，不叫人重新下載。
- 修好兩個 v6.1／v6.2 就有的問題：① 背景在問「可以上網嗎」、主視窗同時也要用模型 → 互等到整個凍住（`netgate.check` 主執行緒拿不到鎖就丟 Busy）；縮圖、示範缺去背模型不再跳出來問（`Engine.may_ask`）。
  ② 照片「完整顯示」又有轉場，用顯示卡匯出時黑邊會有灰色殘影（glcomp `zero_out`）。
- 完整 smoke 12/30 分三份跑過，只剩 v3174 花字（本機沒有下載字型，CI 會先抓）。**分開跑時每一份都要帶前面的 s_select…s_v3_test、`f`、`<lambda>`，單步時限設 1500 秒以上**（s_v32 要 5~10 分鐘）。
- 「使用本機 AI 模型」開關(Archie 12/30:「同意設一個開關,有需要的時候再開」→ **預設關**):`Settings.use_brain`、`app.set_brain(on, once)`、`LocalAI.on/switch/_once_end`、`localai.OFF`。
  關著完全不載入;once=打開用這一次,後面沒有下一批了就自動關;正在想的時候關掉也馬上放掉記憶體和顯示卡。畫面 12/30 做好(Archie 看過示意圖 7 說「可以動手」):`aipanel` 最上面 swbox(flip/refresh)、`need_ai(what, again)` 關著才問的卡片
  (打開，寫完自動關／打開，先不關／改請 Claude 幫忙／不用了)、`listen()` 聽不懂的那句「打開 AI 再聽一次」、改錯字「打開 AI 再看一次」。**新的 AI 工作一律走 need_ai(what, again)，做完或沒用到都要 `ai._once_end()`；不可以自己提醒人打開。**
  說明書 manual.md 已寫,雲端說明書還沒(跟 v6.2 其他兩章一起補)。測試在 smoke s_v63(假引擎),還沒在 Archie 的電腦用真的 9B 開關過。
- 找不到模型檔(Archie 看過示意圖 8 說「同意」):開關變灰不能按、寫「還沒選模型檔」或「找不到模型檔」+路徑,下面直接「選檔案」(`bad_new`/`bad_lost`,`_recheck` 3 秒看一次那一個檔案,硬碟接回來自己恢復);
  `need_ai` 選好檔案接著問要不要打開。以前的「裝本機 AI」按鈕和 setup_card 拿掉了。他同時說「六點二版就先不要產出」= **不打包、不發布**。示意圖在 docs/mockups。
- 本機 AI 換成 26B（2027-01-01，在 `claude/project-thread-71vbwz` 分支，沒有合併、沒有打包）：
  - 官方來源 https://huggingface.co/google/gemma-4-26B-A4B-it-qat-q4_0-gguf（Google，QAT q4_0，Apache 2.0，sha256 3eca3b8f…eca51d，和雲端實際下載的相符）。`localai.CATALOG/SHA/URL/NEED`；自動找只認這一個檔名和大小，資料夾裡別的模型不碰，要用得自己選。
  - 記憶體門檻 `NEED` 13.3 GB（大總管轉述 Archie 電腦實測），不夠就說還剩多少、不載入。`AV_LLM_NEED`、`AV_LLM_ARGS` 只給測試用。
  - 讓位：`hold()`／關開關時 `_kill()` 直接關引擎，正在想也一樣（真的 26B 量到 0.3 秒）；`app_help.HEAVY` 字幕、歌詞、伴奏、去背…開始時 `rest()` 先關；剪片時空著的記憶體少於 1.5 GB、AI 沒在想就關（`LOW_RAM`）。
  - 16 GB 的雲端電腦要加 `AV_LLM_ARGS="--no-repack"` 才跑得動（不加會把模型另外複製一份，記憶體爆掉）；每秒約 5 個字、讀 20 token。一次只能跑一份考試。
  - Archie 電腦實測（i7-8700、GTX 1050 Ti，大總管轉述）：載入 19.2 秒、短問題 1.0 秒開口、讀 2,515 token 75.9 秒、每秒 13.1 個字、顯示卡記憶體 3,910 MB。
  - 26B 考試（真的模型，照原本的題目和提示詞，沒有為它改程式；成績 `docs/eval/whole_26B.json`）：`eval_whole.py` **73/79**（四組 28/29、18/20、14/15、13/15；9B 是 28、19、14、12，也是 73），不該動的 28/28 都沒亂動；`eval_assistant.py` 在 Windows 98/103（9B 99）。在 16 GB 雲端電腦平均一題 12 秒、最久 28 秒。
    **26B 的毛病：話說對了，卻沒有挑功能**（「音樂在 14 秒就結束了」「可以用 AI 補光」，下面沒有按鈕可以按），錯的六題有四題是這樣；要改就改 `assistant.reply()`，改完要出新題才算數。
  - Windows 測試機（沒有顯示卡）：真的 26B 開得起來（第一次 42 秒）、會讓位、關掉後沒有殘留行程。**沒有在有顯示卡的電腦測過影音工坊的讓位**（行程整個關掉，顯示卡記憶體由 Windows 收回）。
