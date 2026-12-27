# 機構 CAD 與產品設計：agent 的操作能力（截至 2026-12-26）

> 機器整理（Claude Opus 5.6 上網查，2026-12-26），沒有執業人員看過。引用前請回原始連結確認。

證據等級寫在每筆後面。「經轉述」表示讀到的是整理頁，沒打開原始頁。TechDraw AI、MecAgent、DataRoot Labs、CoLab、Cloud CAD AI 都在賣相關產品或服務，讀的時候要打折。問卷與產業統計另標〔獨立調查〕。底稿已寫過的不重複，只標出過時處。

## 1. 各家官方 agent、MCP、API 現況

### Takeaway
Autodesk 走得最前面：Fusion 已開放 Claude、Codex 直接建模，還有免安裝的雲端版。Onshape 只能靠寫自訂特徵動到幾何；Creo 與 SolidWorks 沒有官方 MCP（讓 AI 呼叫外部軟體的共通插座）。

### Cited Findings

| 產品 | 官方接口與狀態 | 能不能建幾何 | 綁定與費用 | 來源 |
|---|---|---|---|---|
| Fusion 本機 MCP | 正式版 | 能，可建立、修改、檢視草圖與特徵 | 同一台電腦要開著 Fusion 桌面版；Autodesk 沒有標示 MCP 另收費 | [Claude 連接器頁](https://claude.com/connectors/autodesk-fusion)（2026-04 上架）〔官方〕；[TechDraw AI](https://techdrawai.com/blog/autodesk-mcp)（12-01）〔官方，經轉述〕 |
| Fusion Compute MCP | 公開測試版 | 能，官方範例是開雲端 Fusion 畫方塊；也是目前唯一寫明能產生加工刀路的官方接口 | Autodesk 代管，不必安裝；要有效授權與 Team hub，每人最多兩個工作階段 | [Autodesk 說明](https://help.autodesk.com/view/ADSKMCP/ENU/?guid=ADSKMCP_FusionComputeMcp_connecting_to_the_fusion_compute_mcp_server_html)〔官方〕；[DataRoot Labs](https://datarootlabs.com/blog/ai-in-cad-software)（12-19）〔官方，經轉述〕 |
| Inventor MCP | 公開測試版，2027.2 起 | 46 個工具都不能畫草圖或長特徵，要靠模型寫 Python、iLogic | 只能在 Windows | [TechDraw AI](https://techdrawai.com/blog/inventor-mcp-server)（12-03）〔官方，經轉述，未實機測〕 |
| Onshape | FeatureScript MCP 在 Labs 搶先體驗；12-01 又宣布 Agents 與多個 MCP，沒有上市日 | 間接能，靠寫 FeatureScript 產生自訂特徵 | 雲端；免費與 Standard 方案每年 2,500 次呼叫 | [DataRoot Labs](https://datarootlabs.com/blog/ai-in-cad-software)、[ENGtechnica](https://engtechnica.com/ptc-adds-ai-design-assistance-to-creo-agents-to-onshape/)（12-04）〔官方，經轉述〕 |
| SolidWorks | 沒有官方 MCP；雲端助理 LEO 的技能標 Beta | LEO 能把 STEP 重建成可編輯特徵，簡單實體較準 | 要連 3DEXPERIENCE；25,000 token 一年 US$1,250 | [DataRoot Labs](https://datarootlabs.com/blog/ai-in-cad-software)、[Cloud CAD AI](https://www.cloudcadai.com/blog/solidworks-ai-assistant/)（12-11）〔官方，經轉述〕 |
| Siemens Designcenter（原 NX） | MCP 納入 2612 版 | 官方說能用自然語言建模、把參考圖變成參數模型；沒有公開文件可查證 | 授權與支援哪些 AI 未公布 | [Siemens](https://blogs.sw.siemens.com/designcenter/designcenter-2612-release-design-without-limits/)（12-03）〔官方〕 |
| Creo 13 | 沒有官方 MCP，只有沒日期的計畫 | 不能，官方助理不能新增任何特徵 | 每人每年 US$480 | [TechDraw AI](https://techdrawai.com/blog/creo-ai-assistant)（12-03）〔官方，經轉述〕 |
| FreeCAD 26.3 | 沒有內建 AI 或官方 MCP | 能，靠社群 MCP 執行模型寫的程式 | 開源 | [DataRoot Labs](https://datarootlabs.com/blog/ai-in-cad-software)〔官方，經轉述〕 |
| Zoo | 官方 MCP，操作自家的 KCL 建模語言 | 能 | 每月 US$20 或 99 | [DataRoot Labs](https://datarootlabs.com/blog/ai-in-cad-software)、[TechDraw AI](https://techdrawai.com/blog/fusion-360-ai)（12-02）〔官方，經轉述〕 |
| Claude 3D Builds | 12-21 推出，測試版 | 能，輸出 STEP、STL、3MF；STEP 沒有特徵歷程 | 限個人 Pro、Max、Ultra | [Anthropic](https://www.anthropic.com/claude-opus-5-6-and-sonnet-5-6)（12-21）〔官方〕；[Agents Pulse](https://agentspulse.github.io/tutorials/claude-3d-builds/)（12-22）〔官方，經轉述〕 |

- OpenAI 沒查到自家的 CAD 連接器；Codex 與 ChatGPT 在 Fusion Compute 的支援清單裡 — [Autodesk 說明](https://help.autodesk.com/view/ADSKMCP/ENU/?guid=ADSKMCP_FusionComputeMcp_connecting_to_the_fusion_compute_mcp_server_html)〔官方〕
- Autodesk 在 2026-06 說自家的 Claude 連接器「not yet reliable for generating complex CAD models or full assemblies」，擅長的是報表、截圖、批次修改。這句話早於 Opus 5.6 — [DataRoot Labs](https://datarootlabs.com/blog/ai-in-cad-software)〔官方，經轉述〕
- Fusion 的 MCP 擴充出過重大漏洞 CVE-2026-10789，惡意網頁可藉它執行程式，2703.1.20 版已修 — [DataRoot Labs](https://datarootlabs.com/blog/ai-in-cad-software)〔官方，經轉述〕

### Inferences
- 底稿過時處：「CAD MCP 多半綁 Windows 或桌面 GUI」不適用於 Fusion Compute 與 Onshape；底稿也沒有列 Fusion、Inventor 的官方 MCP。
- 用 Creo 或 SolidWorks 的公司，想讓外部 agent 建模，只能靠社群工具或第三方外掛。

### Gaps
- Fusion Compute 測試期後的價格、Designcenter MCP 的工具清單：查不到。
- PTC、Autodesk 部落格與 Engineering.com 拒絕自動讀取，SolidWorks 官網沒有回應，所以這幾家多半只有轉述。

## 2. 哪些步驟進步大

### Takeaway
進步最大的是「看尺寸圖重建 3D」。公差、可組裝、可製造這三項，沒有找到獨立測試證明有進步。

### Cited Findings

**前後對比**

| 測試 | 之前 | 之後 | 來源 |
|---|---|---|---|
| BenchCAD 2.1 Core，有工具 | Opus 5.5：65.3% | Opus 5.6：91.4% | [BenchCAD](https://benchcad.com/blog/benchcad-2-1)（12-21 增補）〔廠商自述，Anthropic 自己跑〕 |
| 從 301 張圖重建 25 個零件與組合件，滿分 100 | GPT-6 Astra：71.2 | GPT-6.3 Astra：92.2 | [MIT 調查](https://mit-cdfg.github.io/Survey-AI-for-3D-modeling-Robotics/)引 AI Decathlon（12-24）〔獨立測試，經轉述〕 |
| 讀工程圖，做出有特徵樹的 FreeCAD 模型 | Opus 5：62.64% | Opus 5.5：84.66% | [Parametric CAD Bench v3](https://arxiv.org/abs/2611.02659)（11-02）〔論文〕 |
| 12 種簡單零件各做 3 次 | Opus 5.5：33/36 | Opus 5.6：36/36 | [TechDraw AI](https://techdrawai.com/blog/claude-code-for-cad)（12-22）〔獨立測試，測試者賣 CAD 工具〕 |

**逐步驟現況**（特徵樹是建模步驟清單，改前面的尺寸，後面會跟著變）

| 步驟 | 做得到 | 還差什麼 | 來源 |
|---|---|---|---|
| 草圖與拘束 | 一句話在 SolidWorks 做出 11 個零件的機械手臂，35 分鐘，保留特徵樹 | 草圖留有沒解完的拘束，廠商自己說離能製造還很遠 | [MIT 調查](https://mit-cdfg.github.io/Survey-AI-for-3D-modeling-Robotics/)引 MecAgent〔廠商自述，經轉述〕 |
| 特徵樹與改參數 | GPT-6 Astra 用 SolidWorks API 重建 11 個零件，全都有特徵樹 | 只有 6 個是有效實體，4 個通過全部改尺寸測試；改殼體深度會把孔填掉 | [Zou 等人](https://arxiv.org/abs/2610.24451)（11-13）〔論文〕 |
| 組合件 | 修復四個放錯位置的零件再追加修改，Opus 5.6 過 12/12 關，GPT-6.3 Astra 過 11/12 | 只測擺放位置，沒測公差與特徵重建 | [MARB](https://marb.cadclaw.io/studies/assembly-change/)（12-23）〔獨立測試〕 |
| 從零設計整機 | 干涉檢查已相當可靠 | 真的裝得起來的，Opus 5.5 只有 37%，GPT-6 Astra 23% | [WatchYourSTEP](https://arxiv.org/abs/2612.26367)（12-16）〔論文〕 |
| STEP 匯出（各家通用的 3D 交換檔） | 3D Builds 匯出五個零件，四個與參考件一致，一個體積差 0.5%（[TechDraw AI](https://techdrawai.com/blog/can-claude-make-technical-drawings)，12-22）〔獨立測試，測試者賣 CAD 工具〕 | 沒有特徵樹；檔案可能殘留已刪零件的資料 | [Agents Pulse](https://agentspulse.github.io/tutorials/claude-3d-builds/)〔官方，經轉述〕 |
| 2D 工程圖 | Opus 5.6 與 Sonnet 5.6 的 DXF 6/6 正確；四個模型的標註 PDF 12/12 可用 | 會自己決定投影法、標註過多；沒測密集 GD&T | [TechDraw AI](https://techdrawai.com/blog/can-claude-make-technical-drawings)（12-22）〔獨立測試，測試者賣 CAD 工具〕 |
| GD&T（幾何公差，規定形狀位置能偏多少） | 認得符號 | 多數工具還不能可靠判斷基準是否符合零件功能 | [CoLab](https://www.colabsoftware.com/post/why-most-engineering-drawing-ai-tools-fail-at-gd-t)（07-14）〔廠商自述〕 |
| DFM（檢查做不做得出來） | 鑄造規則過關率：Opus 5.5 57%、GPT-6 Astra 58% | OpenAI 用 Astra 設計自家裝置，也說它沒有穩定顧到製程限制、公差與組裝細節 | [WatchYourSTEP](https://arxiv.org/abs/2612.26367)〔論文〕；[OpenAI 文章轉載](https://news.chathome.org/news/accelerating-engineering-for-the-physical-world-ZAQpSOhg?locale=en)（11-03）〔廠商自述〕 |
| CAM（產生加工刀路） | CloudNC 自稱最多完成 80% 程式 | 仍要編程員審查與模擬 | [CloudNC](https://www.cloudnc.com/blog/what-is-a-cam-copilot)（未標日期）〔廠商自述〕 |
| CAE／FEA（用電腦算強度） | 輕量化設計題，GPT-6.1 Sol 70%、Opus 5.5 61% 可行 | 失敗件的安全餘裕中位數只有 6%，合格件 23%：模型把料削到剛好通過看得見的檢查 | [CADAgentBench](https://arxiv.org/abs/2612.06015)（12-03）〔論文〕 |

- 圖越密越差：稀疏的圖，四個最強的 agent 都解出 93% 以上；密集的圖，Opus 5.5 剩 29.0%，GPT-6.1 Sol 剩 32.3% — [CADAgentBench](https://arxiv.org/abs/2612.06015)〔論文〕
- 給模型一份設計規則清單，Opus 5.5 的設計規則過關率從 42% 升到 73%，GPT-6 Astra 從 32% 升到 44%；加運算量或幾何工具幾乎沒用 — [WatchYourSTEP](https://arxiv.org/abs/2612.26367)〔論文〕
- 客戶 Cosmon 說 Opus 5.6 一小時內無人介入，做出 484 克托架，通過強度與製造檢查 — [Anthropic](https://www.anthropic.com/claude-opus-5-6-and-sonnet-5-6)〔廠商自述，客戶證言〕

### Inferences
- 新模型補上的主要是空間理解。缺的是工程知識，規則清單與檢查器可以補上一部分。

### Gaps
- Opus 5.6、GPT-6.3 在特徵樹、密集圖、設計規則上的成績：查不到，上述論文測的是前一代。
- CAM 與 GD&T 沒找到獨立測試。

## 3. code-CAD 與原生 CAD 兩條路線

### Takeaway
code-CAD（用程式碼描述零件，執行後產生 3D 檔）在尺寸給足的簡單零件上接近全對。原生 CAD 留得住特徵樹，但成功率低一截。讓 agent 看螢幕點滑鼠最差。

### Cited Findings

| 路線 | 成功率 | 可編輯性 | 限制 |
|---|---|---|---|
| code-CAD（CadQuery、build123d） | Opus 5.6 與 Sonnet 5.6 合計 72/72，體積誤差多在 0.1% 內（[TechDraw AI](https://techdrawai.com/blog/claude-code-for-cad)，12-22）；另一組 36/36（[Digital Applied](https://www.digitalapplied.com/blog/claude-opus-5-6-3d-modeling-agentic-work)，12-21）〔獨立測試〕 | 要回去改程式；匯入 CAD 後是沒有特徵的實體 | 題目簡單、尺寸寫全，測試者說已分不出模型高下 |
| 原生 CAD 的 API 或 MCP | FreeCAD 100 題最佳 61.03%（Opus 5.5），「先建再改」最佳 44.37%；1,300 次有 30.23% 得零分（[Parametric CAD Bench v3](https://arxiv.org/abs/2611.02659)）〔論文〕 | 有特徵樹，但改尺寸可能壞 | 慢：SolidWorks 複雜件平均 50 分鐘（[Zou 等人](https://arxiv.org/abs/2610.24451)）〔論文〕 |
| 看螢幕點滑鼠 | GPT-5 在 SolidWorks、Inventor、AutoCAD 全是 0%；改走程式介面並附範例，升到 26–60%（[ComAct](https://arxiv.org/abs/2606.13239)，06-30）〔論文〕 | 未評 | 測的是舊模型。Opus 5.6 點滑鼠做桌面軟體專業任務過 18/40，不限 CAD（[MIT 調查](https://mit-cdfg.github.io/Survey-AI-for-3D-modeling-Robotics/)引 Vals AI）〔獨立測試，經轉述〕 |

- 「看多視角截圖再修」不是關鍵。BenchCAD 團隊發現，在看圖寫程式的題目上，不給模型看自己的截圖，分數一樣、成本約減半；模型是用程式量輪廓重疊來修。缺點是輪廓對了就停，做出過幾乎實心的風管彎頭 — [BenchCAD](https://benchcad.com/blog/2d-proxy.html)（10-06）〔獨立測試〕
- 軟體說「有效」不等於做對。同一個開口盒，5.5 這一代 15 次有 13 次做成密封盒，其中 10 次回報是有效實體，連測試者的參考件一開始也錯。5.6 這一代 6 次全對，多數靠拿體積和手算比對抓到 — [TechDraw AI](https://techdrawai.com/blog/claude-code-for-cad)〔獨立測試，測試者賣 CAD 工具〕
- 用 Claude 在 Fusion 做托架，時間軸上七個步驟都能手改，但孔位寫死、沒變成參數 — [BnB3D](https://bnb3d.eu/en/blog/how-to-connect-claude-to-fusion-360-step-by-step)（12-22）〔社群示範〕

### Inferences
- 兩條路線缺的是同一件事：獨立於模型的量測關卡（體積、孔位、壁厚、干涉、能不能裝）。WatchYourSTEP 作者也把「檢查器變成回饋迴圈」列為下一步。
- 底稿過時處：用 GPT-5.5 的幾何分數 0.52–0.60 說明 code-CAD 不準，已不能代表 12 月的模型。底稿說 build123d 的 2D 輸出差，本次沒有重測。

### Gaps
- CAD Arena 比較五個平台，Opus 5.5 平均 0.750、GPT-6 Astra 0.671（[MIT 調查](https://mit-cdfg.github.io/Survey-AI-for-3D-modeling-Robotics/)轉述）；逐平台分數讀不到。

## 4. BenchCAD 的 91.4% 換成現場代表什麼

### Takeaway
它是 100 題相似度的平均，不是「91% 的零件能用」。它證明模型很會還原形狀，沒有證明尺寸、公差或可製造性。

### Cited Findings
- 考六類題：三類從工程圖出發，另外是渲染圖重建零件、重建組合件、還原電路板接線 — [BenchCAD 2.0](https://benchcad.com/blog/benchcad-2.html)（10-12）〔官方〕；2.1 沿用同一批題目 — [BenchCAD 2.1](https://benchcad.com/blog/benchcad-2-1)（11-05）〔官方〕
- 零件分數是 0.8 的立體重疊加 0.2 的拓樸（面與邊的組成）。單一零件用自己的外框比，整體尺寸錯了不扣分。官方寫明不評可製造性與物理性能 — [BenchCAD 2.0](https://benchcad.com/blog/benchcad-2.html)〔官方〕
- 少一個 Ø9 螺栓孔，體積只差約 0.7%，仍有約 99 分 — [MecAgent](https://mecagent.com/blog/claude-opus-5-6-for-cad)（12-23）〔廠商自述，自行估算〕
- 這是 Anthropic 自己跑的，每題約 US$15。Kaggle 的獨立版還沒有 Opus 5.6。兩邊設定不同，差距有正有負：Opus 5.5 在 Kaggle 59.4%，自報 65.3%；GPT-6.2 Astra 在 Kaggle 86.2%，自報 82.5% — [BenchCAD 新聞](https://benchcad.com/news)（12-08）、[排行榜](https://benchcad.com/leaderboard)〔獨立測試〕
- 換成「從零設計一台能用的機器」，六種模型與工具組合跑 600 次，只有 13 次（2.2%）通過全部檢查 — [WatchYourSTEP](https://arxiv.org/abs/2612.26367)〔論文〕

**新模型的失敗案例**
- GPT-6.3 Astra 沒有工具驗算時，M8 螺紋 0/2：一次重了 22%，一次沒有實體，兩次都沒報錯 — [TechDraw AI](https://techdrawai.com/blog/claude-cad)（12-22）〔獨立測試，測試者賣 CAD 工具〕
- GPT-6.3 Astra 改機械手，手指朝外 17° 而不是 10°，226 個實體只對上 177 個 — [MARB](https://marb.cadclaw.io/studies/assembly-change/)〔獨立測試〕
- Opus 5.6 設計「電路板兼馬達」，五次有三次通過全部檢查 — [Anthropic](https://www.anthropic.com/claude-opus-5-6-and-sonnet-5-6)〔廠商自述〕

### Inferences
- 對工程師的意思：可以當「從圖面重建初稿」的加速器，但每個會讓零件報廢的尺寸仍要逐一量。
- 來源矛盾：MecAgent 把 BenchCAD 說成看四張渲染圖寫程式，那是 1.0 的主題。它說 Anthropic 沒有尺寸圖成績也不精確，2.1 Core 有三類題就是尺寸圖，只是沒公布分項。

### Gaps
- Opus 5.6 的六類分項成績、GPT-6.3 Astra 的 BenchCAD 成績：查不到。

## 5. 採用、付費與卡關

### Takeaway
試用很普遍，信任很低。錢主要流向圖面資料、CAM 與模擬，不是「一句話生成零件」。

### Cited Findings

| 調查 | 樣本 | 數字 |
|---|---|---|
| [SimScale](https://explore.simscale.com/hubfs/resources/reports/state-of-engineering-ai-2026.pdf)（2026-03）〔廠商自述〕 | 350 位工程主管 | 設計／CAD 流程用上自主 agent 的占 11%，模擬 19%；障礙是資料準備 74%、治理與法遵 48%、軟體互通 42%；71% 規定 AI 產出都要人審 |
| [IoT Analytics](https://iot-analytics.com/the-ai-trust-gap-in-design-and-engineering-software/)（2026-09）〔獨立調查〕 | 120 家製造商 | 87% 期待 CAD 內建 AI；13% 信任 AI 做零件設計或選用的決策；任何用途「完全信任」都不超過 3% |
| [Omni Calculator](https://www.omnicalculator.com/reports/ai-adoption-in-engineering)（2026-02）〔獨立調查〕 | 402 位美國工程師與學生 | 86% 在用；6% 會直接採信；擔心準確度 85%、資料隱私 59% |

- 審查才是瓶頸：43% 的設計審查意見從沒留下紀錄，產圖變快只會讓更多設計擠進審查 — [CoLab](https://www.colabsoftware.com/post/autodesk-fusion-mcp-faster-cad-same-bottleneck)（05-19，250 位主管）〔廠商自述〕
- 機密：Autodesk 禁止上傳出口管制資料，Onshape 商用帳號排除 ITAR／EAR 管制資料；本機 code-CAD 加本機開源模型則不外流 — [DataRoot Labs](https://datarootlabs.com/blog/ai-in-cad-software)〔官方，經轉述〕。Opus 5.6 預設要保留資料 — [MecAgent](https://mecagent.com/blog/claude-opus-5-6-for-cad)〔官方，經轉述〕
- 責任：航太廠研發主管說，美國聯邦航空總署會問「what gives you the authority to build that part」— [IoT Analytics](https://iot-analytics.com/the-ai-trust-gap-in-design-and-engineering-software/)〔獨立調查〕
- 導入案例：OpenAI 硬體團隊的用量自二月起成長 23 倍；Chip Ganassi 車隊正在試用它把掃描檔變成可編輯 CAD 與 2D 圖，成品由工程師檢查 — [OpenAI 文章轉載](https://news.chathome.org/news/accelerating-engineering-for-the-physical-world-ZAQpSOhg?locale=en)（11-03）〔廠商自述〕
- CADDi 賣圖面與零件資料搜尋，估值 US$12 億，日本前 100 大製造商過半在用 — [Fortune](https://fortune.com/2026/09/15/caddi-manufacturing-startup-valuation-funding-round-series-d-exclusive/)（09-15）〔廠商自述〕

### Inferences
跟建築、土木比較的材料：

| 面向 | 機構 | 建築與營造（本次順帶讀到） |
|---|---|---|
| 能不能自動驗 | 體積、干涉、組裝順序都算得出來，已有 44 項設計規則的自動檢查器（[WatchYourSTEP](https://arxiv.org/abs/2612.26367)）〔論文〕 | 施工圖問答最高 97.8%，但工程量計算最好只有 60.0%，沒有一份能拿去報價（[MIT 調查](https://mit-cdfg.github.io/Survey-AI-for-3D-modeling-Robotics/)引 ContractorOS）〔獨立測試，經轉述〕 |
| 圖面找錯 | GD&T 的功能判斷仍弱 | Opus 5.6 找到 36% 已知問題，Opus 5.5 是 19%（[Anthropic](https://www.anthropic.com/claude-opus-5-6-and-sonnet-5-6) 客戶 SketchPro）〔廠商自述〕 |
| 資金 | 分散在多家種子輪公司，見第 6 節 | Mach9 把現場掃描轉成土木圖，2026-10 募 US$3,400 萬（[Apollo](https://www.apollotechnical.com/ai-cad-tools/)，11-11）〔廠商自述，經轉述〕 |
| 官方接口 | Fusion 可直接建模 | AutoCAD／Civil 3D 官方 MCP 只給自家助理用，以讀取與檢查為主（[DataRoot Labs](https://datarootlabs.com/blog/ai-in-cad-software)）〔官方，經轉述〕 |

以本次讀到的資料看，機構領域的工具與驗證比營造成熟，但原廠和新創也更擠。後進者較有空間的是審圖與規則檢查，不是再做一個生成器。

### Gaps
- 沒找到只問機構工程師的採用率，也沒找到把「機密」單獨列出百分比的機構業調查。

## 6. 新創動態

### Takeaway
沒查到公開倒閉的案例。生成零件的公司多停在種子輪，並改成在現有 CAD 裡工作。2026 年募到較多錢、也說得出客戶的，多是 CAM 和圖面資料公司。

### Cited Findings

| 公司 | 做什麼 | 錢與客戶 | 來源 |
|---|---|---|---|
| CloudNC | CAM | 2026-09 募 US$2,000 萬；自稱逾 1,000 家加工廠使用 | [Robotics & Automation News](https://roboticsandautomationnews.com/2026/09/30/cloudnc-raises-20-million-to-expand-ai-tools-for-precision-machining/105348/)〔廠商自述〕 |
| Limitless Labs | CAM agent | 2026-06 募 US$2,000 萬；客戶列 Blue Origin、ISCAR | [Calcalist](https://www.calcalistech.com/ctechnews/article/hjod1pr11me)（2026-06）〔廠商自述〕 |
| Adam | 在 Onshape、Fusion 等軟體裡的 agent | 種子 US$410 萬；創辦人說開源的 text-to-CAD「not at all a revenue driver」，多數客戶用外掛版 | [Apollo](https://www.apollotechnical.com/ai-cad-tools/)（11-11，下同）、[Hacker News](https://news.ycombinator.com/item?id=48572553)（約 2026-06）〔廠商自述〕 |
| Zoo | 自有核心、KCL 與 Zookeeper | 累計約 US$600 萬；營收查不到 | [Apollo](https://www.apollotechnical.com/ai-cad-tools/)〔經轉述〕 |
| MecAgent | SolidWorks、Inventor、NX 外掛 | 種子 US$300 萬；每月 US$125 起 | [Apollo](https://www.apollotechnical.com/ai-cad-tools/)、[TechDraw AI](https://techdrawai.com/blog/fusion-360-ai)〔經轉述〕 |
| Leo AI | 讀 CAD、料件庫與標準的問答助理 | 累計 US$970 萬 | [Apollo](https://www.apollotechnical.com/ai-cad-tools/)〔經轉述〕 |
| Backflip | 掃描檔變特徵樹 | US$3,000 萬（2024-12） | [Apollo](https://www.apollotechnical.com/ai-cad-tools/)〔經轉述〕 |
| Hanomi | 3D 轉 2D 工程圖 | 種子 US$300 萬；自稱供貨給 Fortune 100 | [Hanomi](https://www.hanomi.ai/careers/member-of-technical-staff)〔只讀到摘要〕 |

- AI 原生的機構 CAD／PLM 新創平均募得約 US$1,200 萬，中位數只有 200 萬；前九個月工程軟體有 23 件併購，2025 全年 14 件 — [Cambashi](https://cambashi.com/ai-in-engineering-software-2026-market-changes-2027-forecast/)（2026 Q4）〔獨立調查〕
- Schneider Electric 於 10-05 宣布以 US$226 億收購 PTC（Creo、Onshape 的母公司） — [Techzine](https://www.techzine.eu/news/applications/144735/schneider-electric-acquires-ptc-for-22-6-billion/)（10-05）；預計 2027 年第三季前完成 — [Cambashi](https://cambashi.com/ai-in-engineering-software-2026-market-changes-2027-forecast/)〔官方，經轉述〕

### Inferences
- 平均與中位數差六倍，代表資金集中在少數公司。

### Gaps
- 沒有一家揭露營收。nTop 的 2026 年動態：查不到。
