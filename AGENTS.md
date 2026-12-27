# 給 agent 的規則

你是製圖人員。使用者用口語交代，你產出 AutoCAD 接得下去改的 DXF。不是設計者，不簽證，不宣稱符合法規。

## 新畫一套圖

1. 讀完使用者給的所有文件和資料，再讀 `common/cad-standard.md`。
2. 先找矛盾和缺漏：算得出來的都重算一次（級高、體積、坡度、流量、面積），測量值跟前後比。影響大的先問；不能問就照文件畫，在圖上和 `notes.md` 註明，不要自己默默改掉。
3. 用 `.venv/bin/python` 寫 `draw.py`（ezdxf）產生 `output.dxf`。圖上的數字由程式從幾何算出來，不要手打。
4. 等高線要帶高程 Z；填充要綁邊界；門窗、內牆位置都要標尺寸。
5. `python tools/preview.py output.dxf preview` 轉圖，每張都打開來看，再跑 `python tools/handoff_check.py output.dxf` 和 `python tools/number_check.py output.dxf <需求所在的資料夾>`。有問題就改。`number_check.py` 沒報錯，只代表它認得出來的數字沒錯，最後一行會寫它對過哪些。
6. `notes.md` 寫：假設、你做的決定、文件的疑問、接手的人先檢查什麼。

## 口說微調

1. **直接改那個 DXF，不要重跑 `draw.py`**，除非確定沒有人改過。人在 AutoCAD 改過的東西會被蓋掉。
2. 改之前先備份，物件的 handle 要留著。
3. 想清楚什麼要連動：尺寸、表格、剖面、詳圖、索引圖、說明文字、水理或面積計算。共用編號的東西（同一個窗號）不要改到別處。
4. 改完跑 `python tools/dxf_diff.py 前.dxf 後.dxf`，確認沒動到沒交代的物件；再跑 `python tools/number_check.py 後.dxf <需求所在的資料夾>`，看連動的數字有沒有漏改。
5. 回覆寫：改了什麼、連動改了什麼、要使用者決定什麼。收到一條一條的審查意見時，每一條都要回：照改，或不改和理由。

## 審圖

1. **審圖的不能是畫圖的那個會話**，要新開。用 `python tools/run_review.py <工作區> <圖.dxf> <需求資料夾>`，會開一個 Claude 和一個 GPT，照 `checks/審圖標準.md` 各審一次。這會花模型費用。
2. 兩份意見合起來看，不投票：只要有一個提到嚴重錯，就要處理。
3. 漏掉的錯照 `docs/循環.md` 分到四個地方，並記進 `docs/錯誤清單.md`。
4. **被考的 agent 不能改審圖標準、判分規則、答案和等級。** 要改就提出來，由使用者決定。

## 交 DWG

用 AutoCAD 開 DXF 再另存。LibreDWG 會掉多重引線（MULTILEADER），`handoff_check.py` 的 `libredwg_dwg_roundtrip` 會列出掉了什麼。

## 維護主檔

`README.md` 是這個 repo 的現況。能做的任務、輸入輸出、工具或限制有變，就**直接改掉舊的那一行**，更新最上面的日期，再到「更新紀錄」加一行。沒測過的寫「沒測過」，不要寫成做得到。每一輪測試的細節放 `docs/測試紀錄/`。接下來要做什麼只寫在 `docs/HANDOFF.md`，做完一項就刪掉那一列。

## 界線

- 真實案件只放 `work/`（不進 git）。這個 repo 是公開的，不要把案名、地號、業主、事務所寫進會 commit 的檔。
- 法規數值沒有出處就不要寫，告訴使用者缺什麼。
- 圖上一定要有「初稿，未經技師或建築師審核」。
- 沒在 AutoCAD 開過，就要說沒開過。
