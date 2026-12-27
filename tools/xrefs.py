"""外部參照（把別人的底圖掛進我們的圖）。
AutoCAD 只看得到 DWG 的外部參照，掛 DXF 會是空白，所以圖裡掛的一律是 .dwg；我們的工具讀旁邊同名的 .dxf，沒有才現轉。"""
import tempfile
from pathlib import Path
from ezdxf import xref

def blocks(doc): return [b for b in doc.blocks if b.block is not None and (b.block.is_xref or b.block.is_xref_overlay)]
def path_of(b): return b.block.dxf.get("xref_path", "").replace("\\", "/")

def find(host, b):
    """外部參照的檔在哪：照寫的路徑找，再找同一個資料夾。有同名的 DXF 先用 DXF。"""
    here = Path(host).resolve().parent; p = Path(path_of(b))
    return next((q for r in (here/p, here/p.name) for q in (r.with_suffix(".dxf"), r) if q.is_file()), None)

def open_ref(f):
    from handoff_check import read
    if f.suffix.lower() != ".dwg": return read(f)
    import dwg
    with tempfile.TemporaryDirectory() as t: dwg.convert(f, f"{t}/a.dxf"); return read(f"{t}/a.dxf")

def load(doc, host):
    """把外部參照的內容放進記憶體裡的圖，給看圖和檢查用；不要拿去存檔。回傳找不到的 [(名稱, 路徑)]。"""
    lost = []
    for b in blocks(doc):
        f = find(host, b)
        if f is None: lost.append((b.name, path_of(b))); continue
        d = open_ref(f); b.block.dxf.xref_path = str(f); b.block.dxf.flags |= 4; xref.embed(b, load_fn=lambda _: d); b.block.dxf.flags &= ~(4 | 8 | 16)
    return lost

def attach(doc, name, dwg, insert=(0, 0), scale=1.0, rotation=0.0, layer="G-XREF"):
    """掛底圖。dwg 寫相對路徑（跟我們的圖放在同一個資料夾），整包搬走才不會斷。"""
    if not str(dwg).lower().endswith(".dwg"): raise ValueError("要掛 DWG，AutoCAD 看不到 DXF 的外部參照")
    if layer not in doc.layers: doc.layers.add(layer, color=8).description = "外部參照：底圖"
    e = xref.attach(doc, block_name=name, filename=str(dwg), insert=insert, scale=scale, rotation=rotation, overlay=True); e.dxf.layer = layer; return e
