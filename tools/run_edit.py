"""python tools/run_edit.py <工作區> <題,題> <模型> ：給 DXF 和一句話，開新會話去改。"""
import shutil, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.argv, args = [sys.argv[0], sys.argv[1]], sys.argv[1:]
from run_draw import PY, R, SHORT, W, run
PROMPT = """你是製圖人員。這個資料夾的 drawing.dxf 是別人交過來、已經有人在 AutoCAD 改過的圖。主管看著圖跟你說：

「{say}」

請直接在這張圖上改，存成 edited.dxf。只改該改的，其他人改過的東西（雲形線、文字、移動過的物件）和沒交代的物件都要保持原樣，物件的 handle 也要留著，不要整張重畫。另外寫 changes.md：改了哪些地方、哪些是你判斷要連動改的、還有什麼要主管決定。

改之前和改之後都用 `{py} preview.py 檔名.dxf 資料夾` 轉成 PNG 打開來看。
規則：只用這個資料夾裡的檔案，不要讀其他資料夾，不要上網，不要安裝套件，中途不能問人。Python 請用 {py}（已裝 ezdxf、numpy、scipy、shapely、matplotlib）。完成後用幾句話回覆。"""
def one(j):
    c, m = j; tag = f"edit_{c}_{SHORT[m]}"; ws = W/tag; ws.mkdir()
    shutil.copy(R/f"edits/{c}/before.dxf", ws/"drawing.dxf"); shutil.copy(R/"tools/preview.py", ws); run(ws, m, PROMPT.format(say=(R/f"edits/{c}/say.txt").read_text().strip(), py=PY), tag)
with ThreadPoolExecutor(3) as ex: list(ex.map(one, [(c, args[2]) for c in args[1].split(",")]))
