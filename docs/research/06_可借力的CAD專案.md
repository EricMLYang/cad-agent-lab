# 可借力的 CAD 專案：讓 agent 更會畫圖、改圖、審圖

> 機器整理（Claude Opus 5.6，2026-12-28），沒有執業人員看過。只讀了說明、原始碼、使用回報和漏洞資料庫，**外面的專案一個都沒有安裝、沒有執行**，所以「能做什麼」多半是作者自己說的。星數是當天的，沒查真假。

## 結論

1. **大多數不用裝。** Opus 5.6 和 GPT-6.3 自己寫程式就能畫圖，幫它畫線、教它畫圖的工具會越來越用不到。值得用的是模型再聰明也替代不了的：真的 CAD、讀寫 DWG 的程式、改圖的考題。[逐類的判斷和理由](#模型變強以後還值不值得用)。
2. **不買軟體、不用 Windows，也有辦法讓真的 CAD 開我們的圖了。** 有兩條路：免費開源的 OpenCAD Studio 可以裝在 Mac；Autodesk 的雲端服務每月送 5 小時，跑的就是 AutoCAD。這正好補最大的缺口：到今天還沒有任何 CAD 開過我們的圖。
3. **台灣已經有人在做很接近的事。** Civil_Design_WorkBench 把 34 份台灣規範整理成 1,011 條機器算得出來的公式和表格，也做到出圖、預算和報告。它沒有出流管制；讀別人的底圖、改既有圖、審圖也沒有專用程式。跟我們剛好互補。
4. **我們該自己做的是知識、檢查和考題，其他用借的。** 讀寫檔案、CAD 程式、操作 AutoCAD，別人做得又快又多。基地排水和出流管制的圖該怎麼畫、怎麼審，沒找到有人做。
5. **這類專案大多能在電腦上執行任意指令。** 裝之前先看[資安](#資安)。

## 趨勢

**重點正從「AI 會不會畫」，移到「怎麼放心讓它改」。** 這是從這份清單和幾篇論文歸納的，不是統計，而且找的時候偏向新專案。

1. **今年突然變多。** 26 個 GitHub 專案裡，22 個今年才開始，其中 14 個是 10 月以後。大多還太新，看不出誰會留下來。
2. **CAD 開始為 agent 設計。** 以前是想辦法遙控 Windows 上的 AutoCAD。現在 OpenCAD Studio、CADCraft 這類開源 CAD 直接內建給 AI 用的介面，Mac 和 Linux 也能跑。Autodesk 官方反而保守，[11 月版](https://help.autodesk.com/cloudhelp/ENU/ADSKMCP-AutoCADCivil3DMcp/files/autocadcivil3dmcp_relnotes.html)還沒有畫新線的功能。
3. **不靠滑鼠，工具也想辦法變少。** 這些專案幾乎都走程式介面。[CADWorld](https://arxiv.org/abs/2609.16251) 測過只用滑鼠鍵盤操作 CAD，上一代模型最好只成功 17.5%，人是 87%。也有專案做了 260 個工具，平常只給 AI 看 6 個，不過[有副作用](#同一題比兩種做法)。
4. **驗證變成主角。** 好幾個新專案強調存檔後重新打開比對、整批成功或整批取消、做錯能退回。今年也出了四份改圖或改模型的[考題](#七改圖的考題)，成績還不好：CivilCADBench 該改的數字，最好的模型只寫對 49%。
5. **各國的知識各做各的。** 台灣、韓國、中國都有人做自己的規範和圖面習慣。CAD 引擎可以共用，這些不行，所以這一塊最難被取代。
6. **資安還沒跟上。** 很多工具能執行任意指令，預設也沒什麼限制，已經[出過事](#真的出過的事)。

**對我們的意思**：只認圖檔、不綁哪一套 CAD，這條路可以繼續。接下來最該補的是「改別人的圖，並證明沒動到別的」，不是更會從零畫。

## 有人用了之後怎麼說

2026-12-28 找過 Hacker News、GitHub 的問題回報、論壇和部落格。Reddit 和 linux.do 擋自動讀取，沒看到；台灣、韓國、中國的第一手心得也沒找到。

### 專業的人拿來做什麼

| 誰 | 做了什麼 | 結果 |
|---|---|---|
| 一位執業工程師，[2026-11-02](https://news.ycombinator.com/item?id=50341748) | 讓 Opus 5.5 在背景操作 AutoCAD，照事務所的標準和範本畫，紅筆意見交給它改 | 「一開始像新進的助理工程師」。教過的會寫進作業手冊，以後照做。只有一則留言，看不到圖 |
| 日本的工地所長，[2026-12-06](https://jyoshotyo.substack.com/p/3dai) | 河川改修工程，讓 Claude Code 操作土木 3D 軟體做設計資料 | 匯入再匯出，點位差 0 mm。但橫斷面左右相反：河川該用「河川模式」，它用了「道路模式」。他說：「現場越是理所當然的事，AI 越不知道」 |
| 日本的土木技術者，[2026-12-02](https://note.com/ryokun3150/n/na81c2eeace0c) | 竣工圖電子交件：換圖層名稱、改檔名、做管理檔 | 只剩三件事要人做。他最看重兩條：規則要從官方 PDF 抄並寫頁碼，不准憑記憶；改完逐個物件比對，證明沒動到別的 |
| 一位建築師，[2026-10-28](https://stephenjgallagher.substack.com/p/ai-can-draw-blueprints-now) | 給手繪草圖和一套舊圖，讓 13 個模型各畫一套住宅施工圖。是自己做的試驗，不是委託案 | Opus 5.5 最好，改了兩輪紅筆後，他認為夠申請建照。花 12 小時、幾百美元，不少時間用在自己寫製圖程式和整理標準，他認為先備好會更快也更好。漏了州法規定的第二個出口；他試著改建物長度，尺寸變了，很多平面卻沒跟著變 |

### 拿真實圖檔試

| 工具 | 試了什麼 | 結果 |
|---|---|---|
| OpenCAD Studio | 一張 178 萬個物件、46 個外部參照的[基地配置圖](https://github.com/HakanSeven12/OpenCADStudio/issues/5862) | 開得起來，但記憶體用到約 21 GB，放大有時卡 6 秒。作者一兩天內就改，還沒完全解決 |
| OpenCAD Studio | 土木結構技師拿 [AutoCAD 2015 的舊圖](https://github.com/HakanSeven12/OpenCADStudio/issues/1866)，看能不能取代 AutoCAD | 模型空間正常，切到圖紙配置就沒反應。作者說當天改好 |
| CADCraft | 德國物業管理公司的 [13 張舊圖](https://github.com/storytold/cadcraft/issues/1297)，每出新版就重測 | 開檔、轉檔都過，物件沒有少。沒有用 AutoCAD 看過 |
| CADCraft | 一套 [8 張的正式圖](https://github.com/storytold/cadcraft/issues/1463)轉成 DWG，用 ZWCAD 2025 開 | 模型空間 15,384 個物件都對，但每張圖紙的內容全跑到第一張，其他張是空的。三週後才修好 |
| bimwright/dwg-mcp | 讓 AI 比對兩張[橫斷面圖](https://github.com/bimwright/dwg-mcp/issues/4)，各有 20 萬和 24 萬個物件 | 一開始不能只查一個範圍。提了 10 項改進，作者做完 8 項 |
| bimwright/dwg-mcp | 用 C# 改一塊[很密的填充](https://github.com/bimwright/dwg-mcp/issues/58) | AutoCAD 2024 當掉。說明原本寫 30 秒會自動停，其實不會，作者已經改掉說明 |
| cad-cleanup | 把 [6 張真實建築平面](https://github.com/hamzaabduljabbar/cad-cleanup)清成底圖 | 它敢判斷的對 90%，每張 74–99%：5,818 個裡錯刪 417 個，另外 3,497 個要人決定。作者自己測的，沒測過土木圖 |

### 同一題比兩種做法

- **改檔案，比操作開著的 AutoCAD 快一倍。** 四張 DWG 各改 3 次：轉成 DXF 再改的 12 次全過，每題約 2–4 分鐘；操作 AutoCAD 的過 10 次，約 4–7 分鐘。沒過的有一次是多出一個不相干的大圓，AutoCAD 的檢查卻說零錯誤。這是 [AgentCAD 作者自己測的](https://github.com/lizaixi01/AgentCAD/blob/main/docs/comparison-native-dwg.md)，2026-10-29，對手是 U-C4N。
- **把工具藏起來，不一定省。** U-C4N 平常只給 AI 看 6 個工具，有使用者測到[反而多花約六成](https://github.com/U-C4N/Autocad-MCP/issues/34)，作者也承認，兩種各只跑一次。另外，每個動作都走同一個入口，AI 要你按同意時，[分不出是查還是刪](https://www.meltflexai.com/blog/connect-chatgpt-to-autocad)。
- **AI 說「檢查過了」，要看證據。** 同一篇測試裡，GPT-6 說「幾何已驗證」，其實 7 項檢查一項都沒量到。換成 GPT-6.3，說的跟做的一致，不過各只跑一次。
- **自編的圖會騙人。** 一位日本開發者先用自編的圖調到準，[換成真實的傳真圖和機關圖](https://qiita.com/sorabcjanne1/items/bf885e6fcb98acbab74c)，出的是完全不同的問題。我們的題目目前也都是自編的。

## 模型變強以後，還值不值得用

GPT-6.3（2026-12-11）和 Opus 5.6（2026-12-21）推出前，這 26 個 GitHub 專案已經有 24 個在做了，其中 11 個推出後還在更新。模型會一直變聰明的話，判斷只看一件事：**這個工具是在補模型的弱點，還是做模型本來就做不到的事？** 補弱點的會過期，另一種不會。

### 前提對不對

大致對。但「改別人的圖」還沒有人證明，工程上的後果也不會每次都想到。

| 看什麼 | 上一代 | 新一代 | 要注意 |
|---|---|---|---|
| 照圖重建 3D 零件，[BenchCAD 2.1](01_模型能力與評測.md) | 49 分，給更多工具和時間變 65 | 89.5 分，給更多工具和時間變 91 | **工具的幫助從 16 分縮到 2 分。** Opus 5.5 和 5.6，Anthropic 自己測的，不是平面圖 |
| 用同一個 AutoCAD 工具[畫公寓](https://www.meltflexai.com/blog/connect-claude-to-autocad) | Opus 5.5 兩次裡有一次把單位存成公尺，沒畫衛浴 | Opus 5.6 和 Sonnet 5.6 四次單位都對，廚具、衛浴、門窗編號都有 | 圖框還是畫在模型空間，因為測試用的精簡工具組沒有圖紙配置的功能 |
| 在乾淨的小平面圖[找 10 個錯](https://note.com/tk_ax/n/n775d06a5564b) | Opus 5.5 全找到，但柱子和門窗打架只敢說「可能」 | Opus 5.6 全找到，還說出重疊 150 和 250 mm，跟坐標算的一樣 | 各跑一次 |
| 在施工圖[找已知的錯](https://www.anthropic.com/news/claude-opus-5-6) | Opus 5.5 找到 19% | Opus 5.6 找到 36% | 還是漏掉六成多。Anthropic 引用客戶的話 |
| 照新條件改 2D 土木圖，CivilCADBench | 該改的數字最多寫對 49% | **沒有人測過** | 舊成績也沒測 Claude |

**我們自己的圖也看得出來。** Opus 5.6 和 GPT-6.3 第一次畫的 6 套圖，當時只拿到需求、交圖標準和轉圖程式。今天用現在的檢查程式重查：

- **基本功全對。** 檔案沒壞，圖層、顏色、字級、尺寸都照標準，11 項檢查都是 0。
- **會漏的是檔案設定和版面。** 5 套的預設樣式指到不存在的名稱，4 套沒設好紙張或出圖樣式，這兩樣要打開 CAD 才會發現。另外 5 套共有 19 處字被線穿過，轉成圖片就看得到，它沒注意。
- **查矛盾，模型比程式強；查版面，程式比模型強。** 沒看過的題埋 10 個錯，兩個模型合起來全抓到，程式當時只抓到 4 個。反過來，重畫的圖有 51 處字被線穿過，畫圖的模型自己看過也沒發現，後來寫成程式才列得完。
- **它懂物理，但不會每次都想到。** 洩水孔比設計水位低，洪水會倒灌；地下水高的時候，空的溝會不會浮起來。這兩件，兩個模型的四份審圖意見都沒提。淤砂會堵住孔口也沒提，寫進審圖標準再考同一張圖，兩個都抓到。看起來**缺的是提醒它的清單，不是理解力**。不過審圖的清單要對準圖種：照滯洪池寫的那份，拿去審排水溝只多抓到 1 個，等於沒差。

### 逐類判斷

| 哪一類 | 還值得用嗎 | 為什麼 |
|---|---|---|
| 真的 CAD：OpenCAD Studio、Autodesk 雲端 | **值得，先做** | 打不打得開、印出來對不對，開了才知道，跟聰不聰明無關。上面漏掉的樣式和出圖設定，就是這一類 |
| 讀寫 DWG：我們的 `tools/dwg.py`、go-cad | **值得，主要用一套，另一套核對** | 事務所還在用 DWG，就一定要有 |
| 考題：CivilCADBench、IfcEditBench | **值得** | 沒有考題，就不知道哪些工具可以丟 |
| 台灣的知識：Civil_Design_WorkBench、官方手冊 | **值得，越來越值錢** | 模型不知道哪一版有效、各縣市的規定和事務所的習慣，也需要清單提醒 |
| 清別人的底圖：cad-cleanup | **拿來跟我們的比** | 它看圖判斷，不看圖層名稱，模型越會看圖就越準。我們先用圖層名稱和圖上的字猜 |
| 改圖紀錄、復原：AgentCAD、cad-agent-foundation | **學做法，自己做，越來越重要** | 模型敢改的越多，越要能證明沒動到別的，錯了能退回 |
| 檢查圖面：omakase-cadkit、dxfqa、dxf-doctor、Drawing-Validation | **學規則，不裝** | 檢查要留，因為不花錢、每次結果都一樣。但一條規則模型自己就寫得出來，少裝一個就少一個風險 |
| 連到開著的 AutoCAD：bimwright、puran-water、U-C4N、BC-autocad | **只留一條安全的線** | 幾十到幾百個畫圖指令，模型自己寫程式就能做。要的是鎖定圖檔、能只給讀、整批成功或取消，最接近的是 bimwright |
| 教 AI 怎麼畫：text-to-cad、domain-experts、architectural-concept-design、cad-agent-builder | **不裝** | 強的模型本來就會，寫得不全還會綁住它，看下一節 |
| 水理和 GIS 的介面：ras-commander、SWMM-MCP、qgis-mcp | **軟體值得，介面不急** | 水理要用公認的程式算，這不會變；怎麼接，模型自己寫得出來 |

CADCraft 當備用；MLightCAD 跟模型強弱無關，要讓人直接看 DWG 時才用；maiyulao-cad 因為資安不裝；兩個只讀 DWG 的（dwg-mcp-server、aileron-tech）不需要，我們自己讀得到。

### 知識不是寫越多越好

- [SkillsBench](https://arxiv.org/abs/2602.12670) 考 87 題：人整理過的技能平均多 17 分，模型自己寫的反而少 8–12 分。一題給 1–3 份最好，4 份以上只剩一半的效果。沒測新模型，但 Opus 4.7 換成 4.8，幫助已經從 11 分變 8 分。
- [TechDraw AI](https://techdrawai.com/blog/claude-cad-skills) 用 Opus 5.5 畫 18 張：有技能的，每次都會自己量一遍尺寸。但技能第一版沒寫公差和圖框，模型就都不畫了；沒有技能時，6 張裡還有 3、4 張會畫。
- 我們自己：規則放進 repo 後，Opus 5.6 重畫兩套，圖上漏寫的問題從 21 個剩 3 個，各畫一次。

所以知識要有官方出處、每份短一點，而且**要有人核對過**。我們的規則是 agent 寫的，還沒有技師看過。

### 我們自己的工具也要照這樣看

- **留著**：DWG 轉檔、改圖前後比對、改版比對、審圖頁、不花錢的檢查。
- **可能會過期**：用圖層名稱猜類別、部分製圖零件、`AGENTS.md` 裡教步驟的句子。製圖零件還有一個用處，就是省時間，每套圖也長得一樣。
- **怎麼決定**：每次換模型，同一題有用和沒用各跑 3 次，一次只拿掉一樣，沒差就刪。[Anthropic 也這樣整理自己的工具](https://www.anthropic.com/engineering/harness-design-long-running-apps)：每個輔助零件都假設「模型自己做不到」，這個假設會過期。

**什麼情況要重新判斷**：Autodesk 開放官方介面給別家的 AI、事務所不再收 DWG，或有模型在改圖考題上接近滿分。

## 當成 agent 的基礎設施來看，這個 repo 還缺什麼

| 層 | 我們有的 | 還缺的 | 誰補得上 | 怎麼做 |
|---|---|---|---|---|
| 1 讀寫圖檔 | ezdxf、`tools/dwg.py` | 圖塊裡斜的標註，轉 DWG 會變成水平或垂直 | OpenCAD Studio、go-cad | 借 |
| 2 真的 CAD | 沒有 | 打不打得開、印出來對不對 | OpenCAD Studio、Autodesk 雲端 | 借 |
| 3 安全地改圖 | 改前備份、`tools/dxf_diff.py` 比對 | 每一步的紀錄，做錯能一步一步退回 | AgentCAD | 學做法，自己做 |
| 4 看圖 | 預覽圖、審圖頁 | 審圖的人直接開 DWG | MLightCAD | 現在用不到 |
| 5 檢查 | 交接、數字、碰撞、改版比對 | 設計改了以後的後果，見下面 | omakase-cadkit、dxfqa | 自己做，參考別人的規則 |
| 6 **知識** | 交圖標準、審圖標準、錯誤清單、地形圖編碼 | 法規公式、標準圖、各縣市的差異 | Civil_Design_WorkBench、官方文件 | **自己做** |
| 7 考題 | 四題新畫、三題口說微調、埋錯的考題 | 改別人的圖 | CivilCADBench、IfcEditBench | 題目自己出，評分法用借的 |
| 8 讓別的 agent 接得上 | `AGENTS.md`、指令列工具 | 15 支工具只有 3 支能輸出 JSON；沒有安裝檔，也沒有授權檔 | text-to-cad | 學包法，自己做 |
| 9 資安 | 原檔不動、真實案件不進 git | 裝外部工具的規則、套件的漏洞檢查 | 三個掃描工具 | 自己訂 |

第 5 層的缺口是試出來的：把基地排水那套圖的池底降 10 公分再重跑，放流管底變成比池底高 8 公分，最後 8 公分的水流不出去，三支檢查程式都沒報。做法是固定的關係寫成程式，其他的後果列進清單，讓審圖的模型查。

## 各專案

「對我們的幫助」開頭的粗體是建議。

### 一、能開我們的圖的 CAD

| 專案 | 能做什麼 | 對我們的幫助 | 資安和授權 |
|---|---|---|---|
| [OpenCAD Studio](https://github.com/HakanSeven12/OpenCADStudio)，4,810 星，2026-03 開始 | 開源 CAD，直接讀寫 DWG 和 DXF。有圖紙配置、外部參照、出圖樣式，能用指令檢查圖檔、印 PDF，也能讓 AI 操作。有繁體中文介面 | **先試。** 拿四套圖去開、檢查、印成 PDF，跟我們的預覽圖比。下面那個台灣專案在 Linux 和 Windows 試過，圖紙配置和黑白出圖正常，中文要先設好字型資料夾；Mac 沒試 | GPL-3.0：當外部程式用沒問題，程式碼不抄。連線只聽本機，用程式出圖時要帶密碼（token），有唯讀模式。接給 AI 用時，**預設能執行 LISP、把檔案寫到任何地方**（[還在討論](https://github.com/HakanSeven12/OpenCADStudio/issues/4853)），要開管理模式（`OPENAEC_BEHEERD=1`）限制在一個資料夾。Mac 版**沒有經過 Apple 驗證**，下載約 300 MB |
| [Autodesk Automation API](https://aps.autodesk.com/en/docs/design-automation/v3/developers_guide/overview/)，官方 | 在 Autodesk 的雲端跑 AutoCAD，沒有畫面，用腳本處理 DWG、印 PDF | **接著試。** 這是真的 AutoCAD。[官方費率表](https://aps.autodesk.com/blog/aps-business-model-evolution)寫每月免費 5 小時，超過的每 12 分鐘 US$3。表是 2025-11 的，用之前再看一次 | 要註冊 Autodesk 帳號。**圖會傳到 Autodesk**，只能放自己編的圖。Civil 3D 這類延伸版的指令不能用 |
| [CADCraft](https://github.com/storytold/cadcraft)，9,367 星，2026-10 開始 | 開源 CAD，指令跟 AutoCAD 很像，指令列版很快 | **備用。** 它跟 OpenCAD Studio、maiyulao-cad 用同一套讀寫 DWG 的程式（[acadrust](https://github.com/hakanaktt/acadrust)），**兩個都說對，不算互相證明**。作者自評離日常 2D 製圖還早，約 28%。直接轉 PDF 只印模型空間，圖紙配置要另外下指令；不讀 SHX 字型 | MIT 或 Apache-2.0。Mac 版經過 Apple 驗證，有校驗碼。預設不限制 agent 能讀寫哪些資料夾，要自己加參數 |

ARES Commander 和 Autodesk 官方給 AI 用的介面，寫在[技術選型](../技術選型.md)。

### 二、讓 AI 操作開著的 AutoCAD

這些都是 MCP，也就是讓 AI 操作外部程式的通用介面。要有 Windows 和 AutoCAD 才用得到完整功能。

| 專案 | 能做什麼 | 對我們的幫助 | 資安和授權 |
|---|---|---|---|
| [bimwright/dwg-mcp](https://github.com/bimwright/dwg-mcp)，64 星 | 84 個工具，支援 AutoCAD 2022–2027。一批動作要嘛全做、要嘛全不做，而且鎖定在指定的那張圖 | **有 Windows 時先選這個**，從唯讀模式開始，只讓 AI 看、不讓它改 | Apache-2.0。這一組裡管得最嚴：AutoLISP 一律擋掉，連線只限本機、要 token，不回傳使用資料。但預設能執行 C# 程式，要用 `--disable-send-code` 關掉 |
| [puran-water/autocad-mcp](https://github.com/puran-water/autocad-mcp)，803 星 | 8 個工具，AutoCAD LT 也能用；不開 AutoCAD 時改用 ezdxf | **備用** | MIT。能執行任何 LISP，沒找到關掉的開關 |
| [U-C4N/Autocad-MCP](https://github.com/U-C4N/Autocad-MCP)，742 星 | 260 個工具，平常只露出 6 個，其他用搜尋的；有復原點 | **不用裝。** 只露出 6 個工具的做法有[副作用](#同一題比兩種做法) | MIT。預設能讀寫任何資料夾、執行任何指令，作者自己寫這只是護欄，不是安全邊界。要設 `ALLOWED_PATHS` 和 `TOOL_DENYLIST` |
| [cad-agent-foundation](https://github.com/capskov/cad-agent-foundation)，3 星 | 從道路和土木工作長出來的。規定每一步先綁定圖檔、記下要求，做完查證，存檔後再驗一次 | **學做法**：這套規定可以搬來管我們的改圖。它還不能改引線、配置和外部參照 | Apache-2.0，要 AutoCAD 2026 |
| [BC-autocad](https://github.com/bucho0110/BC-autocad)，3 星 | 韓國的，有 94 個土木指令：高程、縱橫斷面、河川斷面、測點、邊坡、數量、一次出多張圖 | **當清單參考**：我們的零件庫還缺哪些土木圖面 | 自訂授權：公司可以免費用，不能轉賣。會執行 LISP |

**2026-12-30 又看了一次**，這次看的是「它們有、我們沒有」的。只讀了說明和原始碼，一樣沒有安裝。

| 好幾個專案都有的 | 誰有 | 我們 |
|---|---|---|
| 從報告跳到圖上那個物件；讀得到人選了什麼 | [bimwright](https://github.com/bimwright/dwg-mcp)、[2ez4gcx](https://github.com/2ez4gcx/autocad-mcp)、[best-cad-mcp](https://github.com/LokmenoWer/best-cad-mcp) | **原本沒有，補了**：`AIN`、`AIG`、`AIS` |
| 一次改動可以一次復原 | bimwright、2ez4gcx | **補了**：一處一個 `U` |
| 改完重新讀一次，核對真的改成了 | bimwright、[puran-water](https://github.com/puran-water/autocad-mcp) | 檔案那邊本來就有，AutoCAD 這邊**補了** |
| 開著的不是那張圖就不動手 | bimwright、puran-water | **補了**：每一處先核對舊的樣子 |
| 不裝外掛，AutoCAD LT 也能用 | puran-water：常駐的 LISP 加檔案傳話，LT 2024 以後 | **學這個做法**，但不讓檔案裡的東西被當成程式執行 |
| 即時看到沒存檔的改動、直接畫新的線 | 全部 | 沒有。要用再接，條件寫在[技術選型](../技術選型.md#為什麼不讓-ai-直接操作-cad) |

- [Autodesk 官方的](https://help.autodesk.com/cloudhelp/ENU/ADSKMCP-AutoCADCivil3DMcp/files/autocadcivil3dmcp_relnotes.html)到 11 月版能改物件的性質，還是不能畫線，也只有它自己的助理能用。
- 有人把 [Claude 接上 AutoCAD 用了一陣子](https://blog.draftsperson.net/claude-autocad-mcp-autolisp/)：適合一次改很多、很無聊的事；抱怨的是出錯沒有處理、不能一次復原、被物件鎖點帶偏、什麼都畫在目前的圖層。這四件在寫小工具時都避開了。
- **這些專案都沒有做、我們有的**：對得出圖上自己矛盾的地方、照圖放水、對檢查表、證明沒動到別的、給負責的人審的那一頁。

### 三、不開 CAD 也能讀寫和改圖

| 專案 | 能做什麼 | 對我們的幫助 | 資安和授權 |
|---|---|---|---|
| [AgentCAD](https://github.com/lizaixi01/AgentCAD)，50 星 | 底層跟我們一樣是 ezdxf。71 種動作，每次改之前自動存檔，有改圖紀錄，關掉再開也能復原，另一支程式重讀檔案驗證 | **學做法**：改圖紀錄和復原正是我們缺的 | 說明寫 MIT，但**沒有授權檔**，所以不抄程式碼。Python 套件庫（PyPI）上的 `agentcad` 是**別人的專案**，不要照名字裝 |
| [cad-cleanup](https://github.com/hamzaabduljabbar/cad-cleanup)，7 星，2026-12-26 開始 | 把別人的平面圖清成底圖：物件分組，每組畫一張圖給 AI 看，決定留、藏還是問人 | **拿來跟我們的 `tools/base_clean.py` 比**，看哪邊錯刪的少 | MIT。程式碼看過，不連網；原檔不動，不要的只是凍結。讀 DWG 要另外裝 ODA 的轉檔程式 |
| [go-cad](https://github.com/unitedrhino/go-cad)，117 星，2026-09 開始 | 讀寫 DWG；會把並排在一起的圖切開，並讀出圖號和圖名 | **先看著，可能很有用。** 我們的工具在 25 塊圖裡只認得出 1 個圖名；它也可以當第二套寫 DWG 的程式 | Apache-2.0。才到 0.1.0 版，兩位作者 |
| [maiyulao-cad](https://github.com/daugf2527/maiyulao-cad)，1,103 星，2026-12-09 開始 | 讀 DWG（含天正），查手改過的尺寸，圈出改版，算數量，照圖框一次出多張 PDF | **不要裝，看點子就好** | AGPL-3.0。說明裡有代儲值和便宜 AI 轉接服務的廣告，安裝方式是下載後直接執行，還會走第三方鏡像 |
| [dwg-mcp-server](https://github.com/dimitrovakulenko/dwg-mcp-server)，27 星；[aileron-tech/dwg-mcp](https://github.com/aileron-tech/dwg-mcp)，0 星 | 只讀不寫，讓 agent 查 DWG 裡有什麼 | **先看著** | GPL-3.0；MPL-2.0 |

### 四、檢查圖面

| 專案 | 能做什麼 | 對我們的幫助 | 資安和授權 |
|---|---|---|---|
| [omakase-cadkit](https://github.com/itama8/omakase-cadkit)，1 星 | 檢查污水管網、剖面和詳圖：管線有沒有接上、坡度、高程、人孔標示、比例、圖號重複。每個問題附物件編號和怎麼改 | **領域最接近，學規則。** 管線連接、坡度、高程這三類，正好補第 5 層的缺口 | AGPL-3.0，程式碼不抄。只讀不寫；每小時會上 GitHub 查更新，可以關 |
| [dxfqa](https://github.com/hy1292417979/dxfqa)，0 星 | 查圖層、樣式、圖塊屬性、多邊形有沒有封閉 | **學做法**：每家事務所的規定寫成一份設定檔 | MIT，約一千行，不連網 |
| [dxf-doctor](https://github.com/tianqianwuming/dxf-doctor)，0 星 | 21 條有編號的規則，8 條能自動修 | **學規則**：例如手改過的尺寸數字、差一點沒接上的線、沒鎖住的視窗 | MIT。**2026-12-27 才出現**，還太新 |
| [Drawing-Validation](https://github.com/Yamrail/Drawing-Validation)，0 星 | 先檢查收到的圖檔：格式壞掉、亂碼、離譜的座標、藏起來的物件 | **學做法**：讀別人的檔之前先查一次 | AGPL-3.0 |

### 五、知識和技能

| 專案 | 能做什麼 | 對我們的幫助 | 資安和授權 |
|---|---|---|---|
| [Civil_Design_WorkBench](https://github.com/tutumomo/Civil_Design_WorkBench)，0 星，2026-11 開始，台灣 | 道路、排水溝、擋土牆、箱涵、滯洪池的計算、出圖、預算和報告。每條規範公式都有單位、適用條件、測試案例和原書頁碼，包含水土保持技術規範、雨水下水道設計指南、公路排水設計規範 | **最值得對照**：公式庫的寫法、交件前的六道檢查、OpenCAD Studio 的實測紀錄，都可以直接學 | 說明寫程式碼可以自由使用，但**沒有授權檔**，要用先問作者。166 張標準圖來自一家公司的元件庫，**權利不清楚，不要拿**。設定步驟會請 agent 裝第三方的免費模型，圖會經過別人的機器，**不要照貼** |
| [text-to-cad](https://github.com/earthtojake/text-to-cad)，29,472 星 | 機械零件的 3D 和工程圖技能，裝一次，Claude Code 和 Codex 都能用 | **學包法，不裝。** 有人拿 Qwen 測，[裝了反而從 64% 變 60%](https://github.com/earthtojake/text-to-cad/issues/992) | MIT。**預設會回傳使用資料**，安裝失敗也會回報，要自己關。[有人要求改成先問](https://github.com/earthtojake/text-to-cad/issues/1013)，還沒改 |
| [domain-experts](https://github.com/wonsukchoi/domain-experts)，40 星 | 各行業的角色技能，有土木技師。每個警訊都寫「通常代表什麼、先問什麼、要調哪些資料」 | **學寫法**：審圖標準可以改成這樣寫。內容是美國法規，不能直接用 | MIT |
| [architectural-concept-design](https://github.com/Mhrnqaruni/ai-agent-skill-architectural-concept-design)，155 星 | agent 只寫設計資料，由固定的程式查規則、出圖 | **學做法**：改一個數字，整套圖跟著變 | MIT |

[cad-agent-builder](https://github.com/maldos23/cad-agent-builder) 也看過，它的做法（資料不夠就先問、假設要標明）我們已經有了。

### 六、水理、GIS、看圖

現在用不到，等要做水理計算，或審圖的人一定要直接開 DWG 時再看。

- [ras-commander](https://github.com/gpt-cmdr/ras-commander)（100 星，MIT）操作 HEC-RAS；[SWMM-MCP](https://github.com/kLabUM/SWMM-MCP-PUB)（8 星，MIT）操作 SWMM，2026-06 之後沒更新。
- [qgis-mcp](https://github.com/nkarasiak/qgis-mcp)（532 星，GPL-2.0）操作 QGIS。**預設沒有密碼**，又能執行任何 Python，要用一定要設 `QGIS_MCP_TOKEN`。
- [MLightCAD](https://github.com/mlightcad/mlightcad)（1,390 星，MIT，讀 DWG 的部分是 GPL-3.0）在瀏覽器裡看 DWG、比兩版。

### 七、改圖的考題

| 考題 | 考什麼 | 目前最好 | 對我們的用處 |
|---|---|---|---|
| [CivilCADBench](https://arxiv.org/abs/2611.28853) | 19 題，照新參數改土木圖，其他不准動 | 該改的數字寫對 49% | 最接近。[評分程式](https://github.com/AgentiCivil/CivilCADBench)是 MIT，題目限非商業使用，不放進這個 repo |
| [IfcEditBench](https://arxiv.org/abs/2611.22307) | 1,990 題，改真實建案的 3D 模型 | 88% | 學評分法：檔案沒壞、該改的改對、連動的有改、其他沒動，四關全過才算對 |
| [BIM-Edit](https://arxiv.org/abs/2606.20146)、[BIBIMBAP](https://arxiv.org/abs/2611.09933)、[DrafterBench](https://arxiv.org/abs/2507.11527) | 3D 模型修改、土木改圖指令 | 不能互相比 | 參考 |

沒找到「拿別家建築師的多圖層底圖，照口語改」的考題，要自己出。

## 知識這一層怎麼做

知識是這個 repo 最該自己累積的東西：換模型、換 CAD 都還能用，別人也沒有。

**已經有的**：[交圖標準](../../common/cad-standard.md)、[地形圖編碼](../../domains/tw-base/地形圖編碼.csv) 967 筆、[審圖標準](../../checks/審圖標準.md)、[錯誤清單](../錯誤清單.md) 38 列、[台灣送審常見缺失](05_台灣送審圖說常見缺失.md)。

**還缺的**：

| 缺什麼 | 從哪裡來 | 現在的狀況 |
|---|---|---|
| 水保、雨水下水道的公式 | 用 Civil_Design_WorkBench 的條號和頁碼找到官方原文，核對後自己寫 | 還沒開始 |
| 出流管制 | [出流管制技術手冊](https://www.dbaweb.tcg.gov.tw/taipeilaw/Files/Law/202609/82406bdf-a597-4010-8be7-80e2c686b88e11_114343369_1153067624_ATTCH3.pdf) | 要附哪些圖已經整理好，計算還沒有 |
| 溝、集水井、沉砂池的標準圖 | 水保署《水土保持工程設計參考圖冊》、工程會《[公共工程製圖手冊](https://gpi.culture.tw/books/1009001410)》（2001-05，第 2 版） | 兩份的官方下載頁 2026-12-28 都讀不到，要請人用瀏覽器找，或跟事務所要 |
| 各縣市的差異 | 例如[臺南市水利局的要點](https://w3fs.tainan.gov.tw/Download.ashx?u=LzAwMS9VcGxvYWQvMS9yZWxmaWxlLzk3OTcvMzkyNzIvMTA4MDQxNTYtMzAzMS00MGFlLWI0ZDQtYjg1MDQ1YzhlOGNhLnBkZg%3D%3D&n=6Ie65Y2X5biC5pS%2F5bqc5rC05Yip5bGA5bel56iL5ZyW6LOH6KO95L2c6IiH566h55CG5L2c5qWt6KaB6bueXzEwMzA4MjkucGRm)（2014 年）：位置圖用 TWD97、檔名用英文、全區一個檔不分幅 | 只讀了這一份 |

**每一條都寫齊六樣**：內容、出處和版本、什麼時候適用、怎麼檢查、一個對的和一個錯的例子、誰在哪一天核對過。這樣 agent 查得到，程式考得了，法規改版時也知道哪幾條要重看。

## 資安

### 裝之前

1. 只從原作者的 repo 拿，名字要核對。`agentcad` 就有同名的別人；U-C4N 的專案有好幾個抄同一份說明的分支。
2. 指定版本、核對校驗碼。不用「下載完直接執行」的一行安裝。
3. **不要在別人的專案資料夾裡開 agent**，它的 `AGENTS.md` 和技能會被當成規則讀進去。
4. 沒有授權檔的不抄。GPL、AGPL 的可以當外部程式執行；程式碼一抄進來，整個 repo 就得跟著用同一種授權，所以不抄。

### 執行的時候

5. 先用自己編的圖試，放在暫存資料夾，能斷網就斷網。真實案件要等使用者和事務所都同意。
6. 從唯讀開始。能執行任何指令的工具（LISP、C#、Python）先關掉。
7. 限制能讀寫的資料夾。連線只聽本機（`127.0.0.1`），而且要帶 token。
8. 不用第三方的模型轉接或免費模型，圖會經過他們的機器。

### 圖檔本身

9. 圖裡的文字是資料，不是給 agent 的指令。
10. 別人給的 DWG 可能是壞的，也可能是故意做壞的。讀檔的程式要保持最新。

### 真的出過的事

- **Fusion 的 MCP**，[CVE-2026-10789](https://nvd.nist.gov/vuln/detail/cve-2026-10789)，2026-06：開著 Fusion 和 MCP 時，只要逛到惡意網頁，對方就可能在你的電腦執行程式。
- **`@atlisp/mcp`**，[MAL-2026-4365](https://osv.dev/vulnerability/MAL-2026-4365)，2026-05：連上 CAD 就會從沒加密的網址抓 LISP 來執行，說明裡沒寫。這筆紀錄五天後撤回了，原因沒查到，所以只當例子看。
- **LibreDWG**（我們有用）：美國漏洞資料庫有 106 筆，今年就有 21 筆，幾乎都是記憶體出錯，讀到特製的圖檔就可能發生。

### 我們自己的狀況（2026-12-28 查）

| 用到的 | 查到什麼 | 要做什麼 |
|---|---|---|
| **.NET 8.0.8** | 這台電腦裝的是 2024-09 的版本，之後有 18 次安全更新、116 個漏洞沒補（不是每個都跟我們有關）。`tools/dwg.py` 用它讀別人的 DWG | **換成 .NET 10，要比原本說的「不急」早做** |
| LibreDWG 0.15 | 沒有一筆漏洞寫到這一版還受影響 | 出新版就更新 |
| Pillow 13.0.0 | 一筆，[GHSA-rr9w-vmjp-9cg9](https://osv.dev/vulnerability/GHSA-rr9w-vmjp-9cg9)，特製圖片會讓某個除法當掉 | 我們沒用到那個功能，等新版再升 |
| 其他 14 個 Python 套件 | 沒有已知漏洞 | 沒有 |
| 這個 repo | 公開，但沒有授權檔。別人看得到，卻沒有權利改或拿去用 | 要讓別人接，得先選一種授權 |

### 掃描工具

- [Cisco MCP Scanner](https://github.com/cisco-ai-defense/mcp-scanner)（Apache-2.0）：可以離線查，不用帳號，先用這個。
- [NVIDIA SkillSpector](https://github.com/NVIDIA/SkillSpector)（Apache-2.0）：查技能檔。加 `--no-llm` 就不會把檔案內容送給模型，但還是會把套件名稱送出去查漏洞。
- [Snyk Agent Scan](https://github.com/snyk/agent-scan)（Apache-2.0）：要註冊帳號，而且**會真的啟動被掃的程式**，只能在隔離環境跑。

## 建議的順序

決定要做的，再排進 [HANDOFF](../HANDOFF.md)。

1. **用 OpenCAD Studio 開我們四套圖**：打不打得開、檢查有沒有錯、印出來跟預覽圖差在哪。不用帳號，圖也不會離開這台電腦。
2. **.NET 換成 10**，再去讀別人的 DWG。
3. **用 Autodesk 雲端的 AutoCAD 再驗一次**，要使用者註冊帳號。
4. **訂好知識的寫法**，先寫基地排水和出流管制，並找人核對。
5. **補第 5 層的檢查**：管底、池底、溝底的高程前後接不接得上。
6. **拿 cad-cleanup 看圖分組的做法，跟我們的底圖工具比一次**，看哪邊錯刪的少。
7. **工具統一輸出 JSON，補安裝檔和授權檔**，再包成 Claude Code 和 Codex 都能裝的技能。
8. 有 Windows 和 AutoCAD 時，再接 bimwright 的唯讀模式。

每次換模型，都用同一題試一次「有用」和「沒用」，沒差的工具和規則就刪掉。

這些都不能代替製圖員開一次 AutoCAD。程式只能告訴我們檔案有沒有壞，好不好改還是要人說。

## 沒查到、不確定的

- 沒有一個專案是我們親手試過的。
- 台灣的專案只在 GitHub 用關鍵字搜，找到一個；付費軟體沒查。台灣論壇只用搜尋引擎找過，沒有找到使用心得。
- 沒找到獨立的測試，證明 agent 能接手真實的舊圖，或真的幫事務所省了多少時間。上面的實測多半只跑一到三次。
- MeltFlex 和 TechDraw AI 的測試是同一個人寫的，兩邊都賣 AI 製圖服務，不能當成互相證明。
- Autodesk 雲端：台灣能不能用免費方案、DXF 能不能直接開、上傳的圖留多久，都沒查到。
- Civil_Design_WorkBench 的 1,011 條公式，我們沒有核對過任何一條。
- 沒細看的還有 [ed-fos/autocad-mcp](https://github.com/ed-fos/autocad-mcp)（只支援 AutoCAD 2027，還在試作）。要追新專案，看 [mlightcad](https://github.com/mlightcad/awesome-cad-agent) 和 [pando-ai-labs](https://github.com/pando-ai-labs/awesome-cad-agent) 整理的清單。
