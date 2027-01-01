# Windows 實測回報｜2027-01-01

測試版本為 `d42cd6c`。讀圖、搜尋、版本比對、指定改圖、審圖網頁和預覽在這台電腦可用。**`cad.py real` 呼叫 AutoCAD LT 後逾時，未完成自動出圖。** 本次沒有重測後續提交。

- Windows NT 10.0.26300，PowerShell，專案虛擬環境 Python 3.15.2，ezdxf 1.4.5。
- AutoCAD LT 2026、.NET 10.0.16、LibreDWG 0.15、Poppler 26.09.0。
- [首輪 67 組結果](suite.csv) 與 [16 項操作紀錄](operations.csv) 保留結束碼或檢查數及耗時。操作與套件同時跑，秒數僅供參考。案件副本、原始日誌與可識別資料未上傳。

## 首輪與重測

`tests/run.py -j 6` 耗時 725 秒，結束碼 1。首輪 **65/67 組通過**，含模組載入一組（62/62）及 66 支測試。以下兩組各自重跑，未覆蓋首輪紀錄。

| 測試 | 首輪 | 重測與限制 |
|---|---|---|
| about | 59/60，DWG 試改路徑斷言失敗 | TEMP 和 TMP 指向獨立可寫目錄後 60/60。原路徑含反斜線接小寫 u，可能觸發字串檢查，原因未確定。放在改圖產生的巢狀 Git 版本庫內會觸發保護。 |
| realcad | 在公用目錄建立暫存資料夾時遇到 WinError 5 | 僅在測試程序把 PUBLIC 指向可寫目錄後 12/12，真機開檔仍略過。 |

首輪和重測共有五則略過訊息，涵蓋 CAD 載入、走訪意見清單、拖放到審圖.cmd、真機回存及開檔。不能據此認定桌面整合全部通過。

## AutoCAD 交叉驗證

| 測試 | 結果 |
|---|---|
| repo 的 real，輸入另製的單頁全圖 DXF | accoreconsole.exe 在 600 秒後 TimeoutExpired，未取得完整檢核和列印結果。 |
| 獨立 Core Console 腳本，同一份單頁 DXF | AUDIT 指出視埠 #72E 有兩項錯誤，未修復。這份副本另加了配置，尚無法判定錯誤是否與逾時有關。 |
| 獨立 Core Console 腳本，正式修訂版 DXF | 另存 DWG 前及重開後兩次 AUDIT 均零錯誤。回讀 DXF 比對 418 個物件，增刪修改皆為零。 |

建議先在 real 的開檔、AUDIT、回存與列印步驟保留逾時前的輸出，再用已通過 AUDIT 的圖重測。第三方 DWG 匯入曾回報樣式、尺寸關聯警告，物件數相同仍須核對顯示與關聯。

## 功能驗證

- 用版本差異和同檔比對交叉驗證。另在副本移動一個文字物件，確認只有指定物件變動。
- 內建排水溝範例共列出 12 項要改，對照答案，10 處刻意錯誤找到 8 處，另 4 處原已存在。漏掉 0K+180 溝線偏移及跨圖溝寬矛盾。此比例僅適用本範例。
- check 找到圖面問題時結束碼為 1。pour 在缺溝底、樁號與池底資料時回傳 0 但未執行計算，完整排水範例則跑完六段檢查。判讀時要看訊息內容。

## 在 PowerShell 重測

在測試版本的 repo 根目錄執行。使用獨立視窗，關閉後暫存路徑設定即失效。實圖部分請用自己的副本，以下公開範例可驗證基本流程。

~~~powershell
$env:PYTHONUTF8 = '1'
$p = '.venv/Scripts/python.exe'
& $p cad.py doctor
& $p tests/run.py -j 6
& $p cad.py check '範例/排水溝（故意畫錯）.dxf'
& $p cad.py pour cases/04_site_drainage/opus56/output.dxf

$tmp = (New-Item -ItemType Directory -Force work/windows-retest-temp).FullName
$env:TEMP = $env:TMP = $tmp
& $p tests/run.py about -j 1
$env:PUBLIC = $tmp
& $p tests/run.py realcad -j 1
~~~

有安裝 AutoCAD LT 時，可另以 `& $p cad.py real work/sample.dxf --out work/real-output` 測試，將 sample.dxf 換成實際副本。此流程與上方單元測試分開判讀。
