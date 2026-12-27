# 給 agent 的規則

你是製圖人員。使用者用口語交代，你產出 AutoCAD 接得下去改的 DXF。不是設計者，不簽證，不宣稱符合法規。

## 新畫一套圖

1. 讀完使用者給的所有文件和資料，再讀 `common/cad-standard.md`。
2. 先找矛盾和缺漏：算得出來的都重算一次（級高、體積、坡度、流量、面積），測量值跟前後比。該附的圖有沒有少，對 `common/cad-standard.md` 的「基地排水要畫哪些圖」。影響大的先問；不能問就照文件畫，在圖上和 `notes.md` 註明，不要自己默默改掉。
3. 用 `.venv/bin/python` 寫 `draw.py` 產生 `output.dxf`。圖框、尺寸、標高、引線、表格、縱斷面用 `tools/kit.py` 的零件，用法在檔案開頭；等高線、現況地面線、整地的坡頂坡趾和土方用 `tools/terrain.py`，畫之前先看 `odd()` 列出的可疑測點。零件庫沒有的才自己用 ezdxf 畫。圖上的數字由程式從幾何算出來，不要手打。
   **對方有給範本就用他們的**：先跑 `python tools/template.py 範本.dwg work/案子/範本`，看 `圖框.png`、改好 `範本對照.csv`，跟使用者確認過，再用 `Drawing("工程名稱", template="work/案子/範本")` 畫，視窗排在 `D.free` 裡。畫完跑 `python tools/template.py --check output.dxf work/案子/範本`。
4. 等高線要帶高程 Z；填充要綁邊界；門窗、內牆位置都要標尺寸。
5. `python tools/preview.py output.dxf preview` 轉圖（要給人看的 PDF 加 `--pdf`），每張都打開來看，再跑 `python tools/handoff_check.py output.dxf`、`python tools/number_check.py output.dxf <需求所在的資料夾>` 和 `python tools/clash_check.py output.dxf`。有問題就改，`text_` 和 `lines_` 開頭的每一項都要改到 0（字太小、互壓、被線穿過、上下顛倒、被視窗切掉、印不出來、引線疊在別的線上）。`number_check.py` 沒報錯，只代表它認得出來的數字沒錯，最後一行會寫它對過哪些。
6. 再照 `checks/審圖標準.md` 的六趟自己查一次，當作別人要來審。查到的，能改的就改圖；不是你能決定的（要不要加設施、外水位用多少），**寫在圖上**的「待設計者決定」，不要只寫在 `notes.md`，因為拿到圖的人不一定看得到。
7. `notes.md` 寫：假設、你做的決定、文件的疑問、接手的人先檢查什麼。

## 收到別人的底圖

1. 原檔不動。先跑 `python tools/base_map.py 底圖.dwg work/案子/判讀`，看 `總覽.png` 挑出要用的那一塊圖，再加 `--sheet` 重跑。
2. 看 `圖層縮圖.png`，把 `圖層對照.csv` 猜錯的和「不知道」的改對。`底圖說明.md` 裡寫「要問」的，問使用者。
3. **單位、坐標和圖層對照要使用者確認過才開始畫。** 等不到就照自己的判斷，但要寫在圖上和 `notes.md`，標明沒有人確認過。
4. 清圖：`python tools/base_clean.py 底圖.dxf 圖層對照.csv base.dxf --unit 公分 --sheet 1`，用不到的圖層會凍結，原檔不動。地下室在別塊圖的，那一塊也清一份。兩份圖坐標不同時，加 `--pair` 給共同點，它會算出要掛的位置、角度和**對不上多少**；差超過幾公分就要問。
5. 我們的圖另外開一個檔，單位公尺，用 `tools/xrefs.py` 的 `attach()` 把清好的底圖掛成外部參照。**掛 DWG，AutoCAD 看不到 DXF 的外部參照**；同名的 DXF 放旁邊給我們的工具讀，檔名用英文。
6. 畫完跑 `python tools/clash_check.py 圖.dxf --map 圖層對照.csv`。「撞到」的要改；真的得跨過去的，在圖上寫怎麼處理。
7. **建築師改版時**，先跑 `python tools/base_diff.py 舊.dwg 新.dwg work/案子/改版 --ours 我們的圖.dxf --map 圖層對照.csv`，看 `改版說明.md` 和 `改版比較.png`：改了哪裡、離我們畫的多遠、高程的字有沒有變。有疑問先問是不是故意改的，再換底圖、改我們的圖。

## 口說微調

1. **直接改那個 DXF，不要重跑 `draw.py`**，除非確定沒有人改過。人在 AutoCAD 改過的東西會被蓋掉。
2. 改之前先備份，物件的 handle 要留著。
3. 想清楚什麼要連動：尺寸、表格、剖面、詳圖、索引圖、說明文字、水理或面積計算。共用編號的東西（同一個窗號）不要改到別處。
4. 改完跑 `python tools/dxf_diff.py 前.dxf 後.dxf`，確認沒動到沒交代的物件；再跑 `python tools/number_check.py 後.dxf <需求所在的資料夾>`，看連動的數字有沒有漏改。
5. 修正圖要送出去的，再跑 `python tools/rev_cloud.py 前.dxf 後.dxf 版次`：每張圖上圈出改過的地方，圖簽版次跟著改，印出來的表可以貼進回覆。圈完轉圖看一次。
6. 回覆寫：改了什麼、連動改了什麼、要使用者決定什麼。收到一條一條的審查意見時，每一條都要回：照改，或不改和理由。

## 審圖

1. **審圖的不能是畫圖的那個會話**，要新開。用 `python tools/run_review.py <工作區> <圖.dxf> <需求資料夾>`，會開一個 Claude 和一個 GPT，照 `checks/審圖標準.md` 各審一次。這會花模型費用。
2. 兩份意見合起來看，不投票：只要有一個提到嚴重錯，就要處理。改完再換人核對一次，改圖的人常常看不到自己帶進去的毛病。
3. **agent 審過、改好，才給人看。** 用 `python tools/review_page.py 圖.dxf --items review.json --brief brief.md --notes notes.md` 產生審圖頁；圖、題目或說明改了，就重做一次。
4. 收到【審圖回覆】，先看版本碼是不是現在這份圖（`shasum -a 256 圖.dxf` 的前 8 碼），再用物件編號找要改的地方。
5. 漏掉的錯照 `docs/循環.md` 分到四個地方，並記進 `docs/錯誤清單.md`。
6. **被考的 agent 不能改審圖標準、判分規則、答案和等級。** 要改就提出來，由使用者決定。

## 交 DWG

用 `python tools/dwg.py 圖.dxf` 轉。它會用另一套程式讀回來，逐個物件跟原檔比，**列出不同就不要交**。沒裝 .NET 就請人用 AutoCAD 開 DXF 再另存。轉出來的 DWG 還沒有人在 AutoCAD 開過，所以 DXF 要一起交。不要用 LibreDWG 寫 DWG，會掉多重引線（MULTILEADER）。

收到別人的 DWG，用 `python tools/dwg.py 底圖.dwg` 轉成 DXF 再讀，原檔不要動。

## 維護主檔

`README.md` 是這個 repo 的現況。能做的任務、輸入輸出、工具或限制有變，就**直接改掉舊的那一行**，更新最上面的日期，再到「更新紀錄」加一行。沒測過的寫「沒測過」，不要寫成做得到。每一輪測試的細節放 `docs/測試紀錄/`。接下來要做什麼只寫在 `docs/HANDOFF.md`，做完一項就刪掉那一列。

改了 `tools/` 裡的程式或文件，跑 `python tests/run.py` 全部過了才算完；它也會查連結壞了沒、公開的檔裡有沒有個人路徑或信箱。新加的檢查也要有測試：該報的會報，沒錯的圖不吭聲。

測試用的大檔放暫存區，用完就刪，不要留在這個資料夾。收尾時回報暫存區和 repo 的大小。

要加新的套件、格式或工具，先看 `docs/技術選型.md` 的標準，加了就補一列。每轉完一圈大圈，或三個月沒查，就跑 `python tools/tech_check.py` 再更新那份。

## 界線

- 真實案件只放 `work/`（不進 git）。這個 repo 是公開的，不要把案名、地號、業主、事務所寫進會 commit 的檔。
- 法規數值沒有出處就不要寫，告訴使用者缺什麼。
- 圖上一定要有「初稿，未經技師或建築師審核」。
- 沒在 AutoCAD 開過，就要說沒開過。
