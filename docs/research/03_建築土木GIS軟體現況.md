# 建築 / BIM / 土木 / 水利 / GIS 軟體：agent 現在做得到什麼（截至 2026-12-26）

> 機器整理（Claude Opus 5.6 上網查，2026-12-26），沒有執業人員看過。引用前請回原始連結確認。

> **證據等級**：〔官方〕軟體商或模型商的文件；〔廠商自述〕開發者或賣方自己說的成效；〔獨立測試〕第三方親手跑過；〔論文〕；〔社群示範〕；〔媒體報導〕含第三方整理文；〔只讀到摘要〕沒能打開原文。加 **†** 表示作者自己賣同類工具，測試多半一題一跑、沒人重現。沒寫日期的頁面都是 2026-12-26 讀取。
> 「底稿」指 2026-12-09 的一份舊整理，沒有收進這個 repo；這裡只寫新增或要更正的部分。
> 三個詞先講清楚：**MCP** 是讓 AI 用固定格式呼叫軟體功能的共通接口；**BIM** 是帶屬性的 3D 建築模型；**IFC** 是 BIM 的公開交換格式。

## 1. 介面現況：agent 從哪裡進去、能不能建幾何

### Takeaway

多數主要建築軟體在 2026 年有了官方 AI 介面，但確定能「畫出新東西」的只有 Rhino、SketchUp、Vectorworks、MicroStation、STAAD、IfcOpenShell；Archicad 說法不一。Revit 與 AutoCAD / Civil 3D 的官方介面到 12 月仍不能畫牆、不能畫線，要靠社群外掛。

### Cited Findings

| 軟體 | 介面與狀態 | 能建幾何嗎 | 綁什麼 | 來源 |
|---|---|---|---|---|
| Revit 2027.2 起 | 官方 MCP，技術預覽（功能隨時會改），39 個工具，其中 28 個標為實驗性 | **不能**建牆、樓板、門、族群。能改參數、移動、刪除，能建圖紙、視圖、明細表，能匯出 IFC。內建 Assistant 也不能照文字建模 | Windows，Revit 要開著；列名的 client 是 Claude Desktop、Cursor | [工具清單](https://help.autodesk.com/cloudhelp/ENU/ADSKMCP-RevitMcp/files/revitmcp_tools.html)、[2026-09-29 更新](https://blog.autodesk.io/revit-mcp-server-update/)〔官方〕；[系統需求，2026-11-27](https://techdrawai.com/blog/connect-claude-to-revit)、[Assistant 能力，2026-12-11](https://aibimtool.com/blog/revit-2027)〔媒體報導†〕 |
| AutoCAD / Civil 3D | 官方 MCP，公開測試，7 個工具 | **沒有**畫新幾何的工具。9 月版能管圖層與系統變數；11 月版能改顏色、線型、線寬，以及 Civil 3D 曲面的名稱、樣式、建置設定 | Windows；唯一 client 是 Autodesk Assistant，Claude 接不上 | [工具表](https://help.autodesk.com/view/ADSKMCP/ENU/?guid=autocadcivil3dmcp_tools)、[版本說明 2026-09 / 11](https://help.autodesk.com/cloudhelp/ENU/ADSKMCP-AutoCADCivil3DMcp/files/autocadcivil3dmcp_relnotes.html)、[總覽](https://help.autodesk.com/cloudhelp/ENU/ADSKMCP-AutoCADCivil3DMcp/files/ADSKMCP_AutoCADCivil3DMcp_autodesk_autocad_civil_3d_mcp_html.html)〔官方〕 |
| Civil 3D（社群） | 多個開源 MCP＋外掛 | **能**：曲面、路線、縱斷面、corridor（沿路線掃出的道路模型）、橫斷面、管網、土方。放坡（Grading）物件說法不一：medmonie、Unified 寫 API 碰不到，Sacred-G 卻列有放坡工具 | Windows＋授權；各自只驗過特定版本 | [medmonie 0.33.0](https://github.com/medmonie/civil3d-mcp)、[Unified（只支援 2027）](https://github.com/michaelwachter20/Civil3d-MCP-Unified)、[Sacred-G（只驗過 2026）](https://github.com/Sacred-G/Civil3D-mcp)〔社群示範〕 |
| Autodesk Forma / Assistant | 現行 Assistant 已在 Forma 供應；AU 2026（9/15–17）只預告下一代，2027 才推出。Civil 3D 會成為 Forma 連線端，無日期 | 官方 MCP 清單沒有 Forma | 雲端 | [Autodesk，2026-09-15](https://adsknews.autodesk.com/en/news/autodesk-forma-ai-aec-connected-workflows-2026/)〔官方〕；[AU 整理](https://www.constructionindustry.ai/product/autodesk-university-2026-forma-revit-construction-agents/)〔媒體報導〕；[MCP 清單](https://help.autodesk.com/view/ADSKMCP/ENU/)〔官方〕 |
| Rhino / Grasshopper | McNeel 官方 RhinoAI（MIT 授權）；Rhino 8 外掛，Rhino 9（10 月底）內建 | **能**：跑 Python 與指令、放 Grasshopper 元件並接線 | Windows、Apple 晶片 Mac | [GitHub](https://github.com/mcneel/RhinoAI)〔官方〕；[Archicoder，2026-10-21](https://archicoder.com/posts/rhino-mcp-ai-agents-in-rhino-and-grasshopper/)〔媒體報導〕 |
| SketchUp | Trimble 官方 Claude connector（2026-04-28） | **只能建新檔**，不能開或改既有 .skp；到 12/13 仍是第 1 版 | 雲端，不挑作業系統 | [Trimble，2026-05-08](https://sketchup.trimble.com/en/blog/article/sketchup-claude-connector)〔官方〕；[MeltFlex，2026-12-13](https://www.meltflexai.com/blog/connect-claude-to-sketchup)〔媒體報導†〕 |
| Archicad 30 | 官方 MCP（Beta），限 Collaborate / Max 方案 | **說法不一**：官方工具頁沒有建立元素；Graphisoft 人員曾預告 10、11 月底推出，北歐代理商稱 11 月起內建 Assistant 可搶先建牆、柱、樑、板。免費社群外掛 Tapir 能建 | Archicad 要開著 | [工具頁](https://help.graphisoft.com/AC/30/INT/Topics/001_GettingHelp/AI_Assistant/SupportedMCPTools.html)〔官方〕；[Nordic BIM](https://www.nordicbim.com/en/products/archicad/ai)〔廠商自述〕；[MeltFlex，2026-11-07](https://www.meltflexai.com/blog/connect-claude-to-archicad)〔媒體報導†〕 |
| Vectorworks 2027 | 官方 MCP 公開測試（2026-11-24），訂閱戶申請制 | **能**讀、建立、編輯物件 | 本機執行 | [Vectorworks](https://www.vectorworks.net/newsroom/2027-update-2)〔官方〕 |
| Tekla | 官方 Model Assistant（Preview）；查不到官方 MCP | 高風險動作會先請人確認；建模範圍沒讀到 | — | [Tekla 說明](https://support.tekla.com/doc/tekla-structures/2026/mod_tekla_model_assistant)〔只讀到摘要〕 |
| Bentley | MicroStation MCP（技術預覽）、STAAD.Pro MCP；OpenRoads 只有操作指引型 Copilot；OpenSite+ 停在 2025-10 公告的限量供應，之後查不到新狀態 | MicroStation、STAAD **能**建能改 | STAAD 綁 Windows | [Bentley MCP 頁](https://www.bentley.com/en/infrastructure-ai/mcp-servers/)〔官方〕；[Tresca，2026-11-23](https://tresca.app/assistants/bentley-copilot/)〔媒體報導〕 |
| IFC | IfcOpenShell 官方 IfcMCP | **能**新建模型、改元素、算量、出圖 | 不用開 BIM 軟體。文件寫用 pip 安裝，但 12/26 查 PyPI 沒有 ifcmcp，可能要從原始碼裝 | [文件](https://docs.ifcopenshell.org/ifcmcp.html)〔官方〕 |
| QGIS | 查不到官方 agent；社群 MCP 有 126 個工具 | 能跑分析、改樣式、執行 Python。41 題自測，接此 MCP 的 Sonnet 5.5 只拿 24.9 分（滿分 100） | QGIS 要開著 | [TerraLab，2026-09-26](https://terra-lab.ai/blog/qgis-mcp)〔獨立測試†〕 |
| ArcGIS Pro 3.7 | 內建 Assistant（Beta）；查不到官方 Pro MCP。Esri 的 MCP 在 Location Platform 與 Enterprise 已正式供應 | 官方能做部分軟體內動作、寫 ArcPy，多步驟流程還不能一次交辦。社群外掛 [ArcGIS-Pro-MCP](https://github.com/Knight60/ArcGIS-Pro-MCP) 可跑任意 ArcPy〔只讀到摘要〕 | — | [Stake & Paper，2026-10-13](https://stakeandpaper.com/news/maps-get-an-ai-co-pilot-with-conditions)〔媒體報導〕；[Esri，2026-11](https://www.esri.com/arcgis-blog/products/arcgis/geoai/whats-new-in-geospatial-ai-november-2026)〔只讀到摘要〕 |
| BricsCAD / GstarCAD / ZWCAD | BricsCAD V27 有問答式 Assist；GstarCAD 只有預告；ZWCAD 文件沒有 AI 功能 | 沒查到官方 agent 介面；社群有 bricscad-mcp 0.3.0（2026-12-09） | — | [CADAlternative，2026-12-18](https://cadalternative.com/blog/ai-in-cad-2026-documented-vs-announced/)〔媒體報導〕；[PyPI](https://pypi.org/project/bricscad-mcp/)〔社群示範〕 |

**模型商的官方 connector（連接器，在 AI 端一鍵安裝的那種）**

- Anthropic：2026-04-28 推出 Fusion、Blender、SketchUp 等 connector（[Anthropic](https://claude.com/changelog/creative-tool-connectors)〔官方〕）。12/25 的目錄另有 Bentley OpenSTAAD，沒有 Revit、AutoCAD、Rhino、Archicad（[MeltFlex](https://www.meltflexai.com/blog/claude-connectors-architects-interior-designers)〔媒體報導†〕）。
- OpenAI：建築相關只查到 Autodesk Product Help 外掛，唯讀、只查說明文件（[OpenAI](https://openai.com/business/plugins/autodesk-product-help/)〔官方〕）。

**對底稿的更正**

| 底稿說法 | 12 月底的狀況 |
|---|---|
| AutoCAD Assistant 不能建形狀、不能編輯物件 | 仍不能建形狀，但 11 月版已能改物件屬性（來源同上表） |
| 最強模型圖層 F1 約 60 | 那是 GPT-6 Astra；圖層最高的是 GLM-5.3-Flash 70.8（見第 4 節） |
| Claude 會把 mm 圖宣告成公尺 | Opus 5.6、Sonnet 5.6 合計四次都設對；Opus 5.5 兩次錯一次，該 MCP 伺服器預設仍是公尺（[MeltFlex，2026-12-22](https://www.meltflexai.com/blog/connect-claude-to-autocad)〔獨立測試†〕） |

### Inferences

- 〔推論〕Revit 官方不開放建牆，比較像產品選擇，不是模型做不到：換成有完整寫入權的社群 MCP，就有開發者自稱做出 327 道原生牆（見第 2 節）。
- 〔推論〕Mac、不開視窗的環境，走得通的是檔案與函式庫（DXF、IFC、rhino3dm、SWMM / HEC 文字檔）。Revit、Civil 3D 與 AutoCAD 的官方 MCP 都要有 Windows 機器。

### Gaps

- Autodesk 自己的文件互相矛盾：總覽頁說 AutoCAD 端唯讀，版本說明卻寫可改圖層與屬性。
- Civil 3D 放坡物件能不能用 API 操作：Autodesk 的 [.NET 限制頁（2024 版）](https://help.autodesk.com/cloudhelp/2024/ENU/Civil3D-DevGuide/files/GUID-DD447A5A-DF8B-4905-8BFC-4CBFA1C7C121.htm)〔官方〕沒提到放坡，要實機試才知道。
- OpenSite+ 有沒有 MCP：[Engineering.com](https://www.engineering.com/what-mcp-could-mean-for-infrastructure-ai/) 說已推出〔只讀到摘要〕，Bentley 的 MCP 頁沒列。
- Autodesk 的 InfoWorks Hydraulic Modeling MCP：4 月說「coming soon」（[APS，2026-04-15](https://aps.autodesk.com/blog/building-agentic-ai-whats-new-autodesk-platform-services)〔官方〕），現在[說明網站](https://help.autodesk.com/view/ADSKMCP/ENU/)選單有名字、清單沒有，狀態不明。
- SketchUp 據報另有內建 agent、ChatGPT 版 connector 還沒推出（[Dezeen，2026-12-17](https://www.dezeen.com/2026/12/17/ai-agents-trimble-dimensions/)〔只讀到摘要〕），能力不明。

## 2. 新一代模型的實測：成功與失敗長什麼樣

### Takeaway

Opus 5.6（12/21）與 GPT-6.3 Astra（12/11）太新，找到的建築類測試都是小樣本。看得到的進步：Opus 5.6 把單位設對了，GPT-6.3 會看自己的截圖改圖，審圖平均分也比前一代高約 4–5 分（見第 4 節 RedlineBench）。沒找到在真的 Revit、Civil 3D 裡測這兩個模型的文章。

### Cited Findings

| 任務 | 模型 | 做到什麼 | 還要人處理什麼 | 來源 |
|---|---|---|---|---|
| 文字 → 兩房平面圖 DXF | Opus 5.6 | 4.2 分鐘、49 次工具呼叫、US$1.98；面積與牆相符 | 題目給中心線尺寸，圖上標到牆面；沒跑「需求驗證」工具；圖框畫在模型空間、沒有出圖配置頁 | [MeltFlex，2026-12-22](https://www.meltflexai.com/blog/connect-claude-to-autocad)〔獨立測試†〕 |
| 同一題 | GPT-6.3 Astra | 約 5 分鐘、48 次、約 US$1.40；看預覽後自己改掉門扇打架 | 浴室沒開窗；同樣沒有配置頁 | [MeltFlex，2026-12-14](https://www.meltflexai.com/blog/connect-chatgpt-to-autocad)〔獨立測試†〕 |
| 平面圖 → 3D 住宅草圖（非施工圖），跑 3 次 | Opus 5.6 | 11–12 分鐘、約 US$3；三棟樓梯都能走（Opus 5.5 只有一棟） | 一次把標 12 ft 的車庫畫成約 20 ft | [MeltFlex，2026-12-22](https://www.meltflexai.com/blog/claude-house-design)〔獨立測試†〕 |
| 讀 IFC 出房間表 | GPT-6.3 Astra | 房間、家具全對；抓出兩種面積定義差 138.16 對 120.30 m² | 床頭靠分戶牆，設計判斷不足 | [MeltFlex，2026-12-14](https://www.meltflexai.com/blog/connect-chatgpt-to-revit)〔獨立測試†〕 |
| 一張截圖 → 16 戶 Revit 模型 | GPT-6 Astra＋社群 MCP | 327 道原生牆、162 門、98 窗，79 分鐘 | 外掛開發者自述，未經查核 | [AEC Magazine，2026-10-11](https://aecmag.com/featured/gpt-6-astra-and-the-future-of-bim-modelling/)〔社群示範〕 |
| Revit 公寓、小屋、詳圖 | GPT-6 Astra | 詳圖初稿約 20 分鐘、US$10 | 冰箱放在走道上；小屋做成 DirectShape（只有外形、不能當牆編輯）；詳圖骨架與材料要改 | 同上〔社群示範〕 |
| Grasshopper 百葉亭（2026-05） | Claude Code＋官方 Rhino MCP | 分段做可行，完成 1,500 個方案的最佳化 | 一次要一大張定義，會「跑得動但做錯事」；外掛的執行鈕要人按 | [Archicoder](https://archicoder.com/posts/rhino-mcp-ai-agents-in-rhino-and-grasshopper/)〔社群示範〕 |
| 施工圖找錯 | Opus 5.6 | 客戶稱找到已知問題的 **36%**（Opus 5.5 為 19%） | 還漏 64%；做法未公開 | [Anthropic，2026-12-21](https://www.anthropic.com/claude/opus)〔廠商自述〕 |
| 簡單平面圖埋 10 個錯 | Opus 5.6 對 5.5 | 寬鬆計分兩者都是 10；要求明確指出門柱重疊時 10 對 8，5.6 還說出約 150、250 mm | 只跑一次、圖很乾淨，計分也用 Opus 5.6 | [note.com，2026-12-23](https://note.com/tk_ax/n/n775d06a5564b?hl=en)〔獨立測試〕 |
| 40 張圖埋 14 個缺失 | GPT-6 Astra | 找到 13 個；23 條意見 21 條成立 | — | AEC Magazine，同上〔媒體報導〕 |
| 312 張施工圖找門窗、衛浴、樓梯 | Opus 5.5 / GPT-6 Astra | F1（找對與漏抓合併計分，滿分 1）0.878 / 0.851 | 雙開門只有 0.43 / 0.50、樓梯 0.52 / 0.44；每張 12 / 8.7 分鐘、US$4.29 / 2.12 | [Kamai，2026-11 版](https://github.com/KamaiEnterprises/aec-geometric-bench)〔廠商自述，自家產品 0.963〕 |
| DXF → 多層 IFC | Sonnet 4.5 | 牆、柱、門、窗、板可轉 | 圖層要乾淨、平面要正交；樓梯不產生；沒有精度數字 | [ISARC 2026，臺灣大學](http://www.iaarc.org/publications/fulltext/ISARC2026_1432.pdf)〔論文〕 |

- AEC Magazine 的總評：證據「has yet to demonstrate that it's reliable enough to establish a production saving」（同上）。

### Inferences

- 〔推論〕成功的案例都有明確數字、輸出可被程式檢查、檔案格式開放。失敗集中在走道、淨距、門扇這類空間判斷，以及標註與圖形矛盾時各跑各的。
- 〔推論〕同一個 Opus 5.6，審圖成績有 36%、73%、10/10 三種，可能是圖的複雜度與計分方式不同；36% 沒公布做法，無法確認。不能拿簡單圖的滿分對外宣稱。

### Gaps

- 查不到「AI 出圖加人修」對「純人工」的工時對照。
- 上表 Opus 5.6、GPT-6.3 的平面圖測試是在 Mac 上直接寫 DXF，不是操作 AutoCAD。

## 3. 土木水利專屬：每一項的能力邊界

### Takeaway

證據最扎實的是「agent＋水理引擎」：SWMM 有論文和數字，HEC-RAS 有多個開源專案。整地與道路有商品和社群工具，但沒有獨立驗證。**沉砂池等水土保持設施，查不到能自動設計或出圖的 agent、論文或商品；審查端則已有臺北市的 AI 預審（見本節 Gaps）。**

### Cited Findings

| 工作 | 代表 | 做得到 | 邊界 | 來源 |
|---|---|---|---|---|
| 整地、土方平衡 | Level AI（Civil 3D 外掛）；Bentley OpenSite+ | 宅地、道路、擋土牆高、滯洪池；案例稱 1,500 塊建地、23 座滯洪池、65 萬立方碼挖填平衡；另一案初步設計時數少約 25%。OpenSite+ 稱可一鍵比較上千個整地方案、算基地逕流 | 全是廠商說法，沒寫是否由工程師定案 | [功能頁](https://www.allsite.ai/level-ai)、[案例，2026-01～12](https://www.allsite.ai/case-studies)〔廠商自述〕；[AEC Magazine，2025-12-02](https://aecmag.com/ai/bentley-systems-shapes-its-ai-future/)〔媒體報導〕 |
| 縱橫斷面、corridor、土方 | 社群 Civil 3D MCP | 建縱斷面、變坡點、corridor、橫斷面圖、體積 | 多為自述；其中一版稱挖填與手算相符，仍是 Alpha | [nasr95](https://github.com/nasr95/autocad-civil3d-mcp)〔社群示範〕，另見第 1 節 |
| 下水道模型率定（調參數貼近實測）與改善設計 | SWMM-ACE | 6 項任務 × 11 種模型設定（含 GPT-6.2 Astra，無 Claude）：成功 **36/66**；固定工具版 17/66；只給模型不給工具 2/66 | 最難的一項沒有一次成功；只測一個合流管網、每組跑一次 | [arXiv，2026-12-22](https://arxiv.org/html/2612.36099)〔論文〕 |
| 管徑、坡度、渠底高 | InfoWorks ICM Network Design | 依降雨強度曲線自動選管並說明理由；Assistant 可用 SQL 改模型 | 計算是規則引擎，不是 AI；不處理環狀管網與雙出口節點 | [Smart Water Magazine，2026-10-23](https://smartwatermagazine.com/news/autodesk-water/automation-without-losing-control-whats-new-infoworks-icm-network-design)〔廠商自述〕 |
| SWMM 建模 | Agentic SWMM | 從地形找出水口 → 產輸入檔 → 執行 → 稽核；峰值與手動操作三位有效數字相同 | 管網組裝與率定還是 Alpha，論文沒驗證 | [MDPI，2026-06-09](https://www.mdpi.com/3042-8831/1/1/5)〔論文〕 |
| 滯洪池 | Delta Hydro `design_detention_basin` | 開給 Claude / ChatGPT 呼叫；水庫演算，可配孔口、堰、涵管 | 一次一座池；無第三方驗證；帳號仍要候補 | [Delta Hydro，2026-10-08](https://deltahydro.tech/tools/detention-pond-calculator/)〔廠商自述〕 |
| HEC-RAS | ras-commander 0.128.0 | Python 改曼寧值與計畫檔、背景產 2D 網格、執行、讀結果；支援 Claude Code 與 Codex | 要求執照工程師負責；快速引擎標明不得用於法規送審 | [GitHub](https://github.com/gpt-cmdr/ras-commander)、[PyPI，2026-12-20](https://pypi.org/project/ras-commander/)〔廠商自述〕 |
| HEC-RAS 全自動 | RAS Agent | 從集水區做到 10–500 年淹水圖；伊利諾州 316 個流域已建 184 個網格 | 只供測試，沒有用在任何交付成果 | [rasagent.com](https://rasagent.com/)〔廠商自述〕 |
| HEC-RAS 改既有模型 | Agentic HEC-RAS v0.1 | 改邊界條件、執行、比較 | 不能建地形、網格、斷面；執行要 Windows | [Glama](https://glama.ai/mcp/servers/Zhonghao1995/Agentic-HEC-RAS)〔社群示範〕 |
| HEC-HMS | hms-commander 0.7.0 | 改損失參數、批次執行、取峰值 | Beta，多半只在官方範例測過 | [GitHub](https://github.com/gpt-cmdr/hms-commander)、[PyPI，2026-12-20](https://pypi.org/project/hms-commander/)〔廠商自述〕 |
| 邊坡、大地有限元素 | GeoFEM-Bench，Opus 5.5 | 54 題平均 0.79；答得出來的 44 題 0.97；三題邊坡滿分（其中一題是修正參考值後） | 10 題逾時，含擋土牆土壓題；現地案例只有 0.56。12-19 補測 GPT-6.3 Astra 0.94；但換成只給工地資料、要自己選參數的 GeoFEM-Bench+，Opus 5.6 只有 0.48、GPT-6.3 Astra 0.41 | [arXiv，2026-12-06](https://arxiv.org/html/2612.09252)〔論文〕 |
| 邊坡極限平衡軟體 | Rocscience RSInsight Agent Mode | 開檔、改模型；RS3 可切網格、計算、讀結果 | 只在自家 Windows 程式內。Slide2 能不能由 AI 啟動計算，說法不一：[官方 6 月清單](https://www.rocscience.com/learning/engineering-at-the-speed-of-thought-how-rsinsight-agent-mode-automates-model-creation-across-the-rocscience-ecosystem)寫不能，Tresca 寫能 | [Tresca，2026-11-04](https://tresca.app/tools/rs2-slide/)〔媒體報導〕 |

### Inferences

- 〔推論〕**包在模型外的流程影響很大。** 三篇論文方向一致：SWMM-ACE 用同一批模型，成功率從 3.0% 到 54.5%；HydroMind 固定模型只換流程，不成立的主張從 30% 降到 5%（[arXiv，2026-11-15](https://arxiv.org/abs/2611.23323)〔論文，只讀到摘要〕）；Vibe Building 若改由 LLM 取代物理引擎當裁判，放行的設計有 58.43% 不合格（[arXiv，2026-10-06](https://arxiv.org/abs/2610.08156)〔論文，只讀到摘要〕）。
- 〔推論〕「結構化規格 → 固定程式計算 → 自動檢查」的做法與上述結論同方向；水保設施的自動設計與出圖沒看到有人做，但審查端已有公部門系統，不能說整塊是空白。

### Gaps

- 水保設施的「查不到」只靠中、英文各一次搜尋，證據偏弱，不能當成市場空白。中文只找到防汛監測與預警類 AI。另外查到臺北市的水保計畫 AI 預審：55 項檢核、逾 2,600 件，技師送件前也能先跑（[工商時報，2026-11-04](https://www.ctee.com.tw/news/20261104701545-431202)〔媒體報導〕）；那是審查，不會設計或出圖。
- LLM agent 做一般道路路線與土方設計的論文查不到。搜到最接近的 [TriPhase，2026-09](https://arxiv.org/abs/2609.19350)〔只讀到摘要〕是**風場道路**的路網最佳化，而且沒有用 LLM。
- SWMM 多代理率定論文 [Call my agents](https://iwaponline.com/wst/article/doi/10.2166/wst.2026.365/113873/Call-my-agents-multi-agent-LLM-based-calibration)〔只讀到摘要〕，成效數字沒讀到。
- 查不到 Opus 5.6 或 GPT-6.3 操作 HEC-RAS、HEC-HMS、SWMM、Civil 3D 的測試。

## 4. AEC benchmark（標準題庫評測）：2026 下半年的結果

### Takeaway

**有這兩個新模型分數的建築題庫，只查到審圖類的 RedlineBench，兩者幾乎同分（約 73–74）。** 出圖、改 BIM、土木、GIS 題庫最新只到 GPT-6 Astra、6.1 Sol 與 Opus 5.5，有些更舊。共同結論：讀乾淨的單張圖、照著描已經很強；改設計、維持一致性、數複雜符號仍弱。

### Cited Findings

| 題庫 | 測什麼 | 最佳成績 | 模型新舊 |
|---|---|---|---|
| [RedlineBench](https://redlinebench.benfeicht.com/)，[分數檔，2026-12-22](https://github.com/Feichtb/redlinebench)〔獨立測試〕 | 審圖：一套美國住宅圖 34 張＋規範 11 頁，55 個已知問題，誤報倒扣 | GPT-6.3 Astra 73.9、Opus 5.6 73.0（各 3 次平均，範圍重疊）；前一代 Opus 5.5 68.8、GPT-6.2 Astra 68.5 | **有兩個新模型**；只有一個案子、人工計分，題目公開過，模型可能看過 |
| [CADFlow，2026-12-24](https://arxiv.org/html/2612.41332)〔論文〕 | 130 項 FreeCAD / KiCad 實作，建築 28、土木 14 | GPT-6 Astra 71.93、GPT-6.1 Sol 69.22、Opus 5.5 66.11 | 上一代；由 GPT-6 Astra 當評審 |
| [CivilCADBench](https://arxiv.org/html/2611.28853)〔論文〕，[榜單，2026-11-27](https://github.com/AgentiCivil/CivilCADBench) | 橋梁隧道圖重畫、改設計 | 單頁重畫 91.2；圖層最高 70.8；**改設計最高只寫對 49.1%** | 8 個模型，沒有 Claude |
| [AEC-Geometric-Bench，2026-11 版](https://github.com/KamaiEnterprises/aec-geometric-bench)〔廠商自述〕 | 施工圖找門窗、牆、面積 | 通用模型最高 Opus 5.5，0.878 | 上一代 |
| [BIBIMBAP，2026-10-13](https://arxiv.org/html/2611.09933)〔論文〕 | IFC 增刪改查 100 題 | Opus 4.6 50.2%、GPT-5.4 31.3% | 更舊 |
| [BIM-Edit，2026-06](https://arxiv.org/html/2606.20146)〔論文〕 | IFC 編輯 324 題 | 49.5 分；完全做對的不到 3.5% | 更舊 |
| [GISAgentBench，2026-08-03](https://arxiv.org/abs/2608.01645)〔論文，只讀到摘要〕 | 多步驟 GIS 349 題 | 嚴格計分 32.7% | 更舊 |
| [MMArch，2026-08-10](https://arxiv.org/html/2608.09281)〔論文〕 | 建築土木圖文推理 1,212 題 | GPT-5.5 51.7%；專業人員 94.6% | 更舊 |

- DrawingVQA、AEC-Bench 查不到新模型成績；LED-BENCH 到 12/21 仍沒測過 GPT-6 系列（[MecAgent](https://mecagent.com/blog/gpt-6-3-astra-for-cad)〔媒體報導†〕）。
- Opus 5.6 常被引用的 91.4% 是 BenchCAD 2.1：Anthropic 自己跑、有工具、題目是**機構件**，不評 2D 圖的尺寸與公差（[MecAgent，2026-12-23](https://mecagent.com/blog/claude-opus-5-6-for-cad)〔媒體報導†〕）。

### Inferences

- 〔推論〕各題庫計分方式不同，分數不能互比；91.4% 也不能拿來推論 Opus 5.6 的土木建築能力。

### Gaps

- 沒查到專門考排水圖、整地圖、水保圖說或台灣規範的題庫。最接近的是 CADFlow 一題帶排水管的擋土平台，有模型把出水口埋進地形裡；CivilCADBench 明講不檢查結構安全與法規。

## 5. 為什麼土木與建築更難，或更容易

### Takeaway

難在「意義不在看得到的線條裡」和「軟體沒開門」，不全是模型不夠聰明。容易的是有文字格式、又有引擎可以對答案的工作，例如水理計算。

### Cited Findings

| 因素 | 影響 | 證據 |
|---|---|---|
| 2D 圖面慣例 | 難 | 印出來看不到圖層：GPT-6 Astra 幾何 95.5、圖層 59.9（CivilCADBench，見第 4 節〔論文〕） |
| 跨圖一致、衍生數值 | 難 | 沒有模型能把一半該改的數值寫對；整套重畫時 8 個模型有 5 個比單頁掉 19–29 分，最強兩個只掉 3–5 分（同上） |
| 元素互相依附 | 難 | 改完 IFC 後關係是否仍完整，是所有模型最弱的一項；Opus 4.6 刪除只成功 18.9%（BIBIMBAP，見第 4 節〔論文〕）。Revit「is a composition system, not a computational geometry engine」（[AEC Magazine，2026-03-07](https://aecmag.com/features/the-agentic-future-of-bim/)〔媒體報導〕） |
| API 沒開 | 難 | 「MCP can only perform actions that the Archicad API exposes」（[Graphisoft](https://help.graphisoft.com/AC/30/INT/Topics/001_GettingHelp/AI_Assistant/LimitationsMCP.html)〔官方〕）；Revit 官方工具不能建牆；兩個社群專案說 Civil 3D 放坡物件碰不到（見第 1 節） |
| 格式封閉 | 難 | Opus 5.5 直接讀 RVT，57 道牆數成 32；同模型的 IFC 全對（[TechDraw，2026-10～11](https://techdrawai.com/blog/connect-claude-to-revit)〔獨立測試†〕）。Autodesk 的 AEC 資料 API 10/6 起，超出額度每 5 MB 收 1 個 token（計費點數）（[AEC Magazine，2026-10-27](https://aecmag.com/ai/autodesk-beyond-the-seat-the-meter/)〔媒體報導〕） |
| 綁 Windows 桌面程式 | 難 | 一段只讀不寫的程式，約一分鐘就讓 Revit 整個關閉，攔不住（[BIMLOGIQ，2026-11-13](https://bimlogiq.com/docs/articles/connecting-coding-agents-to-revit.html)〔廠商自述〕） |
| 單位與座標 | 難 | MCP 伺服器預設公尺，模型沒叫對工具就錯（第 1 節）；Autodesk 到 AU 2026 才宣布 Forma、Revit、Civil 3D 共用定位引擎，減少手動轉座標（第 1 節〔官方〕） |
| 走哪種介面 | 差很多 | 抽樣題組裡，GPT-6.1 Sol 用 MCP＋程式 68.41 分，只能點滑鼠時 42.98（CADFlow，見第 4 節〔論文〕） |
| 有引擎可驗算 | 容易 | GeoFEM-Bench 答得出來的題 0.97；SWMM-ACE 加上幾何與預算檢查後，水理達標的設計有 76.7% 通過驗收，固定工具版只有 9.1%（見第 3 節〔論文〕） |
| 領域本身 | 差距小 | 同一套評測裡，各模型平均：建築 40.6、土木 41.1、廠房配置 41.3、電路 45.7（CADFlow） |

### Inferences

- 〔推論〕CADFlow 的領域差距只有約 5 分，所以「土木建築特別難」大半來自介面、格式與圖面慣例，不是幾何本身。但該文沒寫出機構件的分數，這點還不算定論。
- 〔推論〕小團隊避開 Revit / Civil 3D 即時操控、走開放檔案加檢查器比較划算；值得做成工具的是圖層語意、跨圖數值、規範查表這三塊。

### Gaps

- 查不到用同一模型、同一計分法直接比較「土木建築對 Blender」的研究。
- Graphisoft 員工在論壇說，較早的模型用建牆這類工具不可靠，所以第一波先不開放（[社群討論](https://community.graphisoft.com/t5/AI-solutions/Limitations-of-Archicad-30-MCP/td-p/717362)〔只讀到摘要〕）。若屬實，是「難在模型」的反證。
