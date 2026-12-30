"""python tools/run_edit.py <工作區> <題或資料夾,…> <模型> ：給 DXF 和一句話，開新會話去改。
題是 edits/ 底下的名稱；也可以直接給資料夾，裡面要有 before.dxf 和 say.txt（口語指令或審查意見），有「需求」資料夾就一起帶上。"""

import shutil, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from run_draw import PY, R, kit, nick, run

PROMPT = """先跑 `{py} cad.py can 改圖`，照它印的做。drawing.dxf 是別人交過來、已經有人在 AutoCAD 改過的圖。主管看著圖跟你說：

「{say}」

先用 cad.py 的 map、find、what 看懂要改的地方和它牽動什麼，再用 cad.py edit 直接改 drawing.dxf（它會自己存版本，動到範圍外會擋下來），改好複製一份成 edited.dxf。只改該改的，其他人改過的東西（雲形線、文字、移動過的物件）和沒交代的物件都要保持原樣，物件的 handle 也要留著，不要整張重畫。另外寫 changes.md：改了哪些地方、哪些是你判斷要連動改的、還有什麼要主管決定。如果主管給的是一條一條的審查意見，每一條都要回：照改，或不改和理由。

改之前和改之後都要看圖：`{py} cad.py look drawing.dxf 位置` 切小圖，或 `{py} cad.py preview drawing.dxf 資料夾` 轉整張。交之前跑 `{py} cad.py check drawing.dxf`。
規則：只用這個資料夾裡的檔案，不要讀其他資料夾，不要上網，不要安裝套件，中途不能問人。Python 請用 {py}（已裝 ezdxf、numpy、scipy、shapely、matplotlib）。完成後用幾句話回覆。"""


def one(j):
    W, c, m = j
    src = R / "edits" / c if (R / "edits" / c).is_dir() else Path(c).resolve()
    tag = f"edit_{src.name}_{nick(m)}"
    ws = W / tag
    ws.mkdir(parents=True)
    shutil.copy(src / "before.dxf", ws / "drawing.dxf")
    kit(ws)
    if (src / "需求").is_dir():
        shutil.copytree(src / "需求", ws / "需求")
    run(ws, m, PROMPT.format(say=(src / "say.txt").read_text(encoding="utf-8").strip(), py=PY), tag, W)


if __name__ == "__main__":
    W = Path(sys.argv[1]).resolve()
    W.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, [(W, c, sys.argv[3]) for c in sys.argv[2].split(",")]))
