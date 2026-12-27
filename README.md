# cad-agent-lab：給文件，讓 AI agent 畫 CAD，再用口說微調

想知道兩件事：現在的 agent 畫建築、水利、水土保持的圖能到什麼程度；畫完能不能交給用 AutoCAD 的人接手。

2026-12-27 第一次測，模型是 Claude Opus 5.6 和 GPT-6.3 Astra。全部是合成的題目，每題每個模型只跑一次。

## 結果

| 問題 | 答案 |
|---|---|
| 給需求和測量資料，能不能從零畫出整套圖？ | **能，到「可以拿來審的初稿」。** 三題共 10 張圖，兩個模型都一次交齊，沒有人中途幫忙。Opus 5.6 每套 10–12 分鐘、約 US$3；GPT-6.3 每套約 6 分鐘 |
| 量出來對不對？ | 我驗算的項目都對：軸線與柱、溝底高、正常水深、池體尺寸、等高線 |
| 文件有矛盾，它會不會說？ | 藏了 4 個，**兩個模型都全部說出來**，包括一個題目沒提示的（排放孔口太大，等於沒有滯洪效果） |
| 用一句口語，能不能改別人改過的圖？ | **能。** 6 次都改對，圖、尺寸、表格、說明文字一起改，約 3–4 分鐘。先前人工改過的 14 個物件，一個都沒被動到 |
| AutoCAD 打得開嗎？ | **還沒有人在 AutoCAD 裡開過。** ezdxf 讀檔檢查 0 錯誤，LibreDWG 也能轉成 DWG。這是下一步要人做的，請看 [接手檢查單](docs/AutoCAD接手檢查單.md) |

這代表題目清楚、資料乾淨時，瓶頸已經不在畫圖。**不代表**真實案件也行：真的底圖很亂、需求會漏、圖幾十張，這裡都還沒測，也還沒有執業的人看過這些圖。

## 看圖

DXF 可以直接下載用 AutoCAD 開。

| 題目 | Opus 5.6 | GPT-6.3 |
|---|---|---|
| **01 兩層住宅**：平面 ×2、剖面、門窗表 | [DXF](cases/01_house/opus56/output.dxf)・[筆記](cases/01_house/opus56/notes.md)<br>![](cases/01_house/opus56/preview/01_A-01_一樓平面圖.png) | [DXF](cases/01_house/gpt63/output.dxf)・[筆記](cases/01_house/gpt63/notes.md)<br>![](cases/01_house/gpt63/preview/01_A-01_一樓平面圖.png) |
| **02 排水溝改善 200 m**：平面、縱斷面、標準斷面與配筋 | [DXF](cases/02_channel/opus56/output.dxf)・[筆記](cases/02_channel/opus56/notes.md)<br>![](cases/02_channel/opus56/preview/02_C-02_縱斷面圖.png) | [DXF](cases/02_channel/gpt63/output.dxf)・[筆記](cases/02_channel/gpt63/notes.md)<br>![](cases/02_channel/gpt63/preview/02_C-02_縱斷面圖.png) |
| **03 山坡地滯洪沉砂池**：配置、池體平面、剖面 | [DXF](cases/03_detention/opus56/output.dxf)・[筆記](cases/03_detention/opus56/notes.md)<br>![](cases/03_detention/opus56/preview/01_D-01_排水與水土保持設施配置平面圖.png) | [DXF](cases/03_detention/gpt63/output.dxf)・[筆記](cases/03_detention/gpt63/notes.md)<br>![](cases/03_detention/gpt63/preview/01_D-01_排水與水土保持設施配置平面圖.png) |

題目在 `cases/*/input/`，交圖標準在 [`common/cad-standard.md`](common/cad-standard.md)。

## 口說微調

底圖是 Opus 5.6 第一輪的圖，先用程式模擬接手的人改過（搬家具、改字、加雲形線、刪物件），再開一個新的會話，只給它 DXF 和這句話：

| 說了什麼 | 它連帶改了什麼 | 改後 |
|---|---|---|
| 「客廳南邊那扇大窗改成三米寬，中心不要動……二樓主臥那扇不用改喔」 | 發現兩扇窗共用編號 W1，另開 W7；牆、填充、尺寸、門窗表數量、窗立面、客廳窗地比 | [Opus](edits/01_window/opus56/edited.dxf)・[GPT](edits/01_window/gpt63/edited.dxf) |
| 「跌水往下游移二十米……終點那個高程不能動，下游坡度你重算」 | 坡度變 1/133.3，水深、流速重算；縱斷面、資料列、平面、索引圖、座標表、詳圖、標準斷面、說明。**兩個都提醒跌水會跟轉折點撞在一起** | [Opus](edits/02_drop/opus56/edited.dxf)・[GPT](edits/02_drop/gpt63/edited.dxf) |
| 「池子往西邊加長一米……配置圖的顏色要照水保署的格式」 | 滯洪量 216 → 230.4 m³；集水坑、剖切線、溝、等高線、剖面跟著移。**兩個都說只多 0.4 m³，而且孔口的問題還在** | [Opus](edits/03_pond/opus56/edited.dxf)・[GPT](edits/03_pond/gpt63/edited.dxf) |

每一份都附 `changes.md`（改了什麼、哪些要人決定）和 `diff.json`（逐一比對每個物件有沒有被動到）。

## 還不夠好的地方

看圖和量圖找到的，都不是檔案檢查抓得出來的：

- **GPT-6.3 的圖比較精簡。** 住宅平面只標軸線尺寸，沒標門窗和內牆位置，照這張蓋不出來。Opus 5.6 標了三到四道。
- **GPT-6.3 的等高線沒有帶高程**（Z 都是 0），在 Civil 3D 裡做不了地形面；填充也沒有綁住邊界，改牆時不會跟著動。Opus 5.6 兩樣都有做。
- **面積是普通文字。** 改牆之後不會自己更新。GPT-6.3 的玄關 8.06 m² 是它自己劃的範圍，圖上沒畫界線，只寫在筆記裡。
- **Opus 5.6 寫錯一個小數字**：水保圖說明寫「154 個測點」，實際是 156 個。第二輪兩個模型都沒發現。
- **標註不會自動跟著物件。** 數字是 CAD 量的，但沒有綁在牆線上，用 STRETCH 要把標註一起框進去。
- 尺寸 0.30 這種短的，數字會貼到界線；換成微軟正黑體後要再看一次。

## 自己用

需要 [uv](https://docs.astral.sh/uv/) 和 Claude Code（或 Codex）。

```bash
uv venv --python 3.12 .venv && uv pip install ezdxf matplotlib numpy scipy shapely
```

在這個資料夾開 Claude Code，直接說就好，規則寫在 [`AGENTS.md`](AGENTS.md)：

- 新畫：「照 work/我的案子/ 裡的文件畫圖」（文件至少要有：要畫哪些圖、尺寸或測量資料、比例）
- 微調：「work/我的案子/output.dxf，把東側的溝往外移 50 公分」
- AutoCAD 改過後另存 DXF 放回來，就可以接著說

`work/` 不會進 git。**這是公開的 repo，真實案件只放 `work/`。**

## 怎麼測的

判分規則都在看到圖之前就寫好、先 commit：[第一輪](checks/rules.md)、[第二輪](checks/edit_rules.md)。模型在隔離資料夾裡作答，看不到規則和答案。看圖的部分由 Claude 判斷，出題的也是 Claude，只能當初篩。

| 檔案 | 做什麼 |
|---|---|
| `tools/handoff_check.py` | 交接檢查：圖層、單位、標註、圖塊、比例、字高、壓字、能不能轉 DWG |
| `tools/dxf_diff.py` | 前後兩版逐一比對物件 |
| `tools/preview.py` | DXF 轉 PNG、PDF |
| `tools/run_draw.py`、`run_edit.py` | 重跑第一輪、第二輪 |
| `results.json` | 每次的時間、花費和模型最後的回覆 |

背景研究在 [`docs/research/`](docs/research/README.md)：兩個模型的 CAD 能力、各家軟體開放到哪裡、台灣送審圖說常見缺失。
