"""把 DXF 的每個配置（圖紙）轉成 PNG 與 PDF。用法：python cad.py preview 圖.dxf [輸出資料夾] [--dpi 150] [--pdf] [--pdf-each] [--only D-01]
--pdf 整套合成一個檔，--pdf-each 一張一個檔，紙張都是實際大小。
線寬、虛線和文字遮罩照出圖的樣子畫。預覽時字型換成這台電腦有的中文字型，不會改到 DXF。"""

import argparse, sys, io, re
from pathlib import Path
import matplotlib
from PIL import Image

matplotlib.use("Agg")
matplotlib.rcParams["pdf.compression"] = 9
import matplotlib.pyplot as plt
from matplotlib.backends import backend_pdf
from ezdxf.addons.drawing import RenderContext, config
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
from ezdxf_fix import Masked, Pipe, chinese, small
from handoff_check import pitch, read
from records import spread
import pages, xrefs


def ready(path, got=None):
    """讀圖，換成這台電腦有的字型，行距照真 CAD 撐開。回傳 (圖, 找不到的外部參照)。圖框在模型空間的，一個圖框排成一張（got 是已經找好的）。"""
    doc = read(path)
    pages.lay_out(doc, path, got)
    lost = xrefs.load(doc, path)
    ch = chinese()
    for st in doc.styles:
        st.dxf.font = ch or st.dxf.font
        st.dxf.discard("bigfont")
    for m in doc.query("MTEXT"):
        if m.dxf.get("line_spacing_style", 1) == 1:
            m.dxf.line_spacing_factor = min(
                4, pitch(m.text, 1, m.dxf.get("line_spacing_factor", 1)) * 0.6
            )  # 行距「至少」遇到中文，真 CAD 會撐開
        if "\\f" in m.text or "\\F" in m.text:
            m.text = re.sub(r"\\[fF][^;]*;", "", m.text)
    for m in (e.context.mtext for e in doc.query("MULTILEADER") if e.context.mtext):
        if m.line_spacing_style == 1:
            m.line_spacing_factor = min(4, pitch(m.default_content, 1, m.line_spacing_factor) * 0.6)
    return doc, lost


def draw(doc, name):
    """一張圖紙畫成 matplotlib 的圖，大小跟紙一樣。"""
    lay = doc.paperspace(name)
    w, h = lay.dxf.paper_width, lay.dxf.paper_height
    if lay.dxf.plot_rotation in (1, 3):
        w, h = h, w
    w, h = (w, h) if w > 10 else (420, 297)
    fig = plt.figure(figsize=(w / 25.4, h / 25.4))
    ax = fig.add_axes([0, 0, 1, 1])
    for k in ("_update_patch_lim", "_update_line_limits", "update_datalim"):
        setattr(ax, k, lambda *a, **k: None)  # 紙張大小是固定的，不用每加一筆就重算範圍，省一半時間
    cfg = config.Configuration(
        background_policy=config.BackgroundPolicy.WHITE,
        color_policy=config.ColorPolicy.COLOR,
        lineweight_scaling=72 / 25.4,
        min_lineweight=0.2,
    )  # 線寬是 mm，matplotlib 要的是點
    pipe = Pipe(MatplotlibBackend(ax))
    pipe.follow = not doc.header.get("$PSLTSCALE", 1)
    Masked(RenderContext(doc), pipe, cfg).draw_layout(lay, finalize=False)
    ax.set_aspect("equal")
    ax.autoscale(False)
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    return fig


def path_ops(path, transform, clip=None, simplify=None, sketch=None):
    """PDF 裡的坐標寫到小數三位（0.0004 mm）就夠，原本寫六位，檔案會大四成。"""
    O = backend_pdf.Op
    code = [O.moveto.value, O.lineto.value, b"", O.curveto.value, O.closepath.value]
    s = backend_pdf._path.convert_to_string(path, transform, clip, simplify, sketch, 3, code, True)
    return [backend_pdf.Verbatim(s)]


backend_pdf.PdfFile.pathOperations = staticmethod(path_ops)


def one(job):
    """轉一張，或把整套裝成一個 PDF（names 是全部的圖名）。自己讀檔，可以跟別張同時跑。"""
    path, out, names, dpi, each = job
    doc, _ = ready(path)
    made = []
    if isinstance(names, list):
        with backend_pdf.PdfPages(out) as book:
            for n in names:
                fig = draw(doc, n)
                book.savefig(fig, facecolor="white")
                plt.close(fig)
        return [str(out)]
    fig = draw(doc, names)
    raw = io.BytesIO()
    fig.savefig(raw, format="png", dpi=dpi, facecolor="white")
    small(Image.open(raw)).save(f"{out}.png", optimize=True)
    made.append(f"{out}.png")
    if each:
        fig.savefig(f"{out}.pdf", facecolor="white")
        made.append(f"{out}.pdf")
    plt.close(fig)
    return made


def render(path, out, dpi=150, pdf=False, only=None, each=False, exact=False):
    """exact：only 要跟圖名完全一樣，不是有包含就算。每張圖紙同時轉；檔很大時少開幾個，免得記憶體不夠。"""
    doc = read(path)
    got = pages.find(path)
    pages.lay_out(doc, path, got)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    refs = xrefs.load(doc, path)
    [print(xrefs.missing(path, n, p) + "。這張圖上會少這一塊", file=sys.stderr) for n, p in refs]
    names = [
        (i, n)
        for i, n in enumerate(doc.layout_names_in_taborder())
        if n != "Model" and (not only or (only == n if exact else only in n))
    ]
    jobs = [
        (str(path), str(out / (f"{i:02d}_" + "".join(c if c.isalnum() or c in "-_" else "_" for c in n))), n, dpi, each)
        for i, n in names
    ] + ([(str(path), str(out / f"{Path(path).stem}.pdf"), [n for _, n in names], dpi, False)] if pdf else [])
    return [f for made in spread(one, jobs, most=max(1, int(60e6 / max(1, Path(path).stat().st_size)))) for f in made]


def cli(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py preview", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("dxf", metavar="圖", help="DXF 或 DWG")
    a.add_argument("out", nargs="?", metavar="輸出資料夾", help="不寫就放圖旁邊的 preview")
    a.add_argument("--dpi", type=int, default=150, help="一吋幾點，不寫是 150")
    a.add_argument("--pdf", action="store_true", help="整套合成一個 PDF，實際大小")
    a.add_argument("--pdf-each", action="store_true", help="一張一個 PDF")
    a.add_argument("--only", metavar="D-01", help="只轉這一張")
    a = a.parse_args(argv)
    print("\n".join(render(a.dxf, a.out or Path(a.dxf).resolve().parent / "preview", a.dpi, a.pdf, a.only, a.pdf_each)))
    return 0


if __name__ == "__main__":
    sys.exit(cli())
