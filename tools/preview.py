"""把 DXF 的每個配置（圖紙）轉成 PNG 與 PDF。用法：python preview.py 圖.dxf [輸出資料夾] [--dpi 150] [--pdf]
本機沒有微軟正黑體，預覽時換成 Arial Unicode，不會改到 DXF。"""
import argparse, sys
from pathlib import Path
import ezdxf, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from ezdxf.addons.drawing import Frontend, RenderContext, config
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

def render(path, out, dpi=150, pdf=False, only=None):
    doc = ezdxf.readfile(path); out = Path(out); out.mkdir(parents=True, exist_ok=True); made = []
    for st in doc.styles: st.dxf.font = "Arial Unicode.ttf"; st.dxf.discard("bigfont")
    for m in doc.query("MTEXT"):
        if "\\f" in m.text or "\\F" in m.text:
            import re; m.text = re.sub(r"\\[fF][^;]*;", "", m.text)
    for i, name in enumerate(doc.layout_names_in_taborder()):
        if name == "Model" or (only and only not in name): continue
        lay = doc.paperspace(name); w, h = lay.dxf.paper_width, lay.dxf.paper_height
        if lay.dxf.plot_rotation in (1, 3): w, h = h, w
        w, h = (w, h) if w > 10 else (420, 297)
        fig = plt.figure(figsize=(w/25.4, h/25.4)); ax = fig.add_axes([0, 0, 1, 1])
        cfg = config.Configuration(background_policy=config.BackgroundPolicy.WHITE, color_policy=config.ColorPolicy.BLACK if False else config.ColorPolicy.COLOR, lineweight_scaling=1.0)
        Frontend(RenderContext(doc), MatplotlibBackend(ax), config=cfg).draw_layout(lay, finalize=False)
        l, b = lay.dxf.get("plot_origin_x_offset", 0), 0
        ax.set_aspect("equal"); ax.autoscale(False); ax.set_xlim(0, w); ax.set_ylim(0, h); ax.axis("off")
        safe = f"{i:02d}_" + "".join(c if c.isalnum() or c in "-_" else "_" for c in name)
        fig.savefig(out/f"{safe}.png", dpi=dpi, facecolor="white"); made.append(str(out/f"{safe}.png"))
        if pdf: fig.savefig(out/f"{safe}.pdf", facecolor="white")
        plt.close(fig)
    return made

if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("dxf"); a.add_argument("out", nargs="?", default="preview"); a.add_argument("--dpi", type=int, default=150); a.add_argument("--pdf", action="store_true"); a.add_argument("--only")
    a = a.parse_args(); print("\n".join(render(a.dxf, a.out, a.dpi, a.pdf, a.only)))
