"""把 DXF 的每個配置（圖紙）轉成 PNG 與 PDF。用法：python preview.py 圖.dxf [輸出資料夾] [--dpi 150] [--pdf] [--pdf-each]
--pdf 整套合成一個檔，--pdf-each 一張一個檔，紙張都是實際大小。
線寬、虛線和文字遮罩照出圖的樣子畫。本機沒有微軟正黑體，預覽時換成 Arial Unicode，不會改到 DXF。"""
import argparse, io, re
from pathlib import Path
import matplotlib
from PIL import Image
matplotlib.use("Agg"); matplotlib.rcParams["pdf.compression"] = 9
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from ezdxf.addons.drawing import RenderContext, config
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
from ezdxf_fix import Masked, Pipe
from handoff_check import read
import xrefs

def render(path, out, dpi=150, pdf=False, only=None, each=False):
    doc = read(path); out = Path(out); out.mkdir(parents=True, exist_ok=True); made = []; [print(f"外部參照 {n} 找不到 {p}，圖上會少這一塊") for n, p in xrefs.load(doc, path)]; book = PdfPages(out/f"{Path(path).stem}.pdf") if pdf else None
    for st in doc.styles: st.dxf.font = "Arial Unicode.ttf"; st.dxf.discard("bigfont")
    for m in doc.query("MTEXT"):
        if "\\f" in m.text or "\\F" in m.text:
            m.text = re.sub(r"\\[fF][^;]*;", "", m.text)
    for i, name in enumerate(doc.layout_names_in_taborder()):
        if name == "Model" or (only and only not in name): continue
        lay = doc.paperspace(name); w, h = lay.dxf.paper_width, lay.dxf.paper_height
        if lay.dxf.plot_rotation in (1, 3): w, h = h, w
        w, h = (w, h) if w > 10 else (420, 297)
        fig = plt.figure(figsize=(w/25.4, h/25.4)); ax = fig.add_axes([0, 0, 1, 1])
        cfg = config.Configuration(background_policy=config.BackgroundPolicy.WHITE, color_policy=config.ColorPolicy.COLOR, lineweight_scaling=72/25.4, min_lineweight=.2)  # 線寬是 mm，matplotlib 要的是點
        pipe = Pipe(MatplotlibBackend(ax)); pipe.follow = not doc.header.get("$PSLTSCALE", 1); Masked(RenderContext(doc), pipe, cfg).draw_layout(lay, finalize=False)
        ax.set_aspect("equal"); ax.autoscale(False); ax.set_xlim(0, w); ax.set_ylim(0, h); ax.axis("off")
        safe = f"{i:02d}_" + "".join(c if c.isalnum() or c in "-_" else "_" for c in name)
        raw = io.BytesIO(); fig.savefig(raw, format="png", dpi=dpi, facecolor="white")
        Image.open(raw).convert("RGB").quantize(64, dither=Image.Dither.NONE).save(out/f"{safe}.png", optimize=True); made.append(str(out/f"{safe}.png"))  # 64 色就夠，檔案只剩三分之一
        if book: book.savefig(fig, facecolor="white")
        if each: fig.savefig(out/f"{safe}.pdf", facecolor="white"); made.append(str(out/f"{safe}.pdf"))
        plt.close(fig)
    if book: book.close(); made.append(str(out/f"{Path(path).stem}.pdf"))
    return made

if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("dxf"); a.add_argument("out", nargs="?", default="preview"); a.add_argument("--dpi", type=int, default=150); a.add_argument("--pdf", action="store_true"); a.add_argument("--pdf-each", action="store_true"); a.add_argument("--only")
    a = a.parse_args(); print("\n".join(render(a.dxf, a.out, a.dpi, a.pdf, a.only, a.pdf_each)))
