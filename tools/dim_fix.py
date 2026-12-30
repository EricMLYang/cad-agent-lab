"""ezdxf 1.4.5 畫標註、存檔的三個毛病在這裡補，會畫標註、會存檔的都要先載入（kit、stretch、graft…）。前兩個拿事務所的標註樣式來畫就會中：
1. 樣式寫著 DIMRND = 0 是「不取整」，它當成「取到整數」，1.05 會印成 1。AutoCAD 存的樣式都有寫這個 0。
2. 後綴只寫「mm」、沒有寫 <> 的，AutoCAD 會接在數字後面，它直接當掉。
3. 在 Windows 存檔，每一行的結尾跟 Mac 存的不一樣（CRLF、LF）：同一支程式畫的圖，兩台電腦的指紋會不同；混在原檔裡，沒動到的也會變。"""

from ezdxf.document import Drawing
from ezdxf.math import xround
from ezdxf.render import dim_base, dim_curved


def post(text, dimpost):
    return dimpost.replace("<>", text, 1) if "<>" in dimpost else text + dimpost


dim_base.xround = dim_curved.xround = lambda value, rounding=0: xround(value, rounding) if rounding else value
for m in (dim_base, dim_curved):
    if hasattr(m, "apply_dimpost"):
        m.apply_dimpost = post


def save(self, encoding=None, fmt="asc", _old=Drawing.save):
    if not fmt.startswith("asc"):
        return _old(self, encoding, fmt)
    code = encoding or self.output_encoding
    with open(self.filename, "w", encoding=code, errors="dxfreplace", newline="\n") as f:
        self.write(f, fmt=fmt)


Drawing.save = save
