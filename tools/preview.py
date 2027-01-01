"""把 DXF 的每個配置（圖紙）轉成 PNG 與 PDF。用法：python cad.py preview 圖.dxf [輸出資料夾] [--dpi 150] [--pdf] [--pdf-each] [--only D-01]
--pdf 整套合成一個檔，--pdf-each 一張一個檔，紙張都是實際大小。
線寬、虛線和文字遮罩照出圖的樣子畫。預覽時字型換成這台電腦有的中文字型，不會改到 DXF。"""

import argparse, io, json, os, sys, tempfile
from pathlib import Path
from index import font_list

font_list()  # 要在載入 matplotlib 之前
import matplotlib
from PIL import Image

matplotlib.use("Agg")
matplotlib.rcParams["pdf.compression"] = 9
import matplotlib.pyplot as plt
from matplotlib.backends import backend_pdf
from ezdxf.addons.drawing import RenderContext, config
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
from ezdxf_fix import Masked, Pipe, chinese, small
from handoff_check import read, substitute
from records import Dxf, spread
import pages, xrefs


def ready(path, got=None):
    """讀圖，換成這台電腦有的字型，行距照真 CAD 撐開。回傳 (圖, 找不到的外部參照)。圖框在模型空間的，一個圖框排成一張（got 是已經找好的）。"""
    doc = read(path)
    pages.lay_out(doc, path, got)
    lost = xrefs.load(doc, path)
    substitute(doc, chinese())
    return doc, lost


# matplotlib 加一筆就重算一次範圍的那幾個函式。3.11 把 _update_patch_lim 改了名，不存在的名字不會有人說，所以測試會查
LIMITS = [k for k in ("_update_patch_lim", "_update_patch_limits", "_update_line_limits", "_update_collection_limits", "_update_image_limits", "update_datalim") if hasattr(matplotlib.axes.Axes, k)]  # fmt: skip


EACH = (
    0.8e9,
    38,
)  # 一個程序要的記憶體：起碼這麼多，DXF 每 1 個位元組再加幾個。2027-01-02 量的：0.6 MB 的圖 825 MB，45 MB 的圖 2,535 MB


def draw(doc, name):
    """一張圖紙畫成 matplotlib 的圖，大小跟紙一樣。"""
    lay = doc.paperspace(name)
    x, y, w, h = pages.paper(lay.dxf)
    fig = plt.figure(figsize=(w / 25.4, h / 25.4))
    ax = fig.add_axes([0, 0, 1, 1])
    for k in LIMITS:
        setattr(ax, k, lambda *a, **k: None)  # 紙張大小是固定的，不用每加一筆就重算範圍，省一半時間
    dot = ax.scatter
    ax.scatter = lambda x, y, *a, **k: dot(x, y, *a, **k) if len(x) else None  # 每一批線它都再放一層點，多半是空的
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
    ax.set_xlim(x, x + w)
    ax.set_ylim(y, y + h)
    ax.axis("off")
    return fig


def path_ops(path, transform, clip=None, simplify=None, sketch=None):
    """PDF 裡的坐標寫到小數三位（0.0004 mm）就夠，原本寫六位，檔案會大四成。"""
    O = backend_pdf.Op
    code = [O.moveto.value, O.lineto.value, b"", O.curveto.value, O.closepath.value]
    s = backend_pdf._path.convert_to_string(path, transform, clip, simplify, sketch, 3, code, True)
    return [backend_pdf.Verbatim(s)]


backend_pdf.PdfFile.pathOperations = staticmethod(path_ops)


def join(parts, out, names):
    """一張一個檔的 PDF 接成一份。每一張可以分開、同時畫，不用有一個程式把整套重畫一遍。
    圖名寫在 Keywords：別人在 PDF 上加註解寄回來，才知道哪一頁是哪一張。"""
    from pypdf import PdfWriter

    w = PdfWriter()
    [w.append(p) for p in parts]
    w.add_metadata({"/Creator": "cad.py preview", "/Keywords": json.dumps({"sheets": names})})
    w.write(out)
    return str(out)


def one(job):
    """轉一張。png、pdf 是要寫到哪裡，不要的給 None。自己讀檔，可以跟別張同時跑。"""
    path, png, pdf, name, dpi = job
    doc, _ = ready(path)
    fig = draw(doc, name)
    if png:
        raw = io.BytesIO()
        fig.savefig(raw, format="png", dpi=dpi, facecolor="white")
        small(Image.open(raw)).save(png, optimize=True)
    if pdf:
        fig.savefig(pdf, facecolor="white")
    plt.close(fig)
    return [f for f in (png, pdf) if f]


def ram():
    """這台電腦的記憶體有多少，位元組。問不到就當 8 GB。"""
    try:
        if sys.platform == "win32":
            import ctypes

            class S(ctypes.Structure):
                _fields_ = [
                    ("n", ctypes.c_ulong),
                    ("load", ctypes.c_ulong),
                    *((k, ctypes.c_ulonglong) for k in "abcdefg"),
                ]

            q = S(n=ctypes.sizeof(S))
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(q))
            return q.a or 8e9
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, OSError, ValueError):
        return 8e9


def most(path):
    """可以同時轉幾張：每一張都要自己讀一次整份圖，圖大又一起開，記憶體會不夠。最多用掉一半。
    照攤開成 DXF 的大小算，DWG 壓縮過，看它的大小會低估四、五倍。"""
    return max(1, int(ram() / 2 / (EACH[0] + EACH[1] * len(Dxf.open(path).data))))


def book(path, out, names):
    """整套圖合成一份 PDF，不做圖片。交件用這個。"""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        jobs = [(str(path), None, str(Path(t) / f"{i}.pdf"), n, 150) for i, n in enumerate(names)]
        return join([f for L in spread(one, jobs, most=most(path)) for f in L], out, names)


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
    word = lambda i, n: f"{i:02d}_" + "".join(c if c.isalnum() or c in "-_" else "_" for c in n)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        at = out if each else Path(t)  # 只要合成一份的，單張的不放輸出資料夾：那裡可能有他以前留的同名檔
        jobs = [
            (str(path), str(out / f"{word(i, n)}.png"), str(at / f"{word(i, n)}.pdf") if each or pdf else None, n, dpi)
            for i, n in names
        ]
        made = [f for L in spread(one, jobs, most=most(path)) for f in L]
        if pdf and names:
            L = [f for f in made if f.endswith(".pdf")]
            whole = join(L, out / f"{Path(path).stem}.pdf", [n for _, n in names])
            made = [f for f in made if each or f not in L] + [whole]
    return made


def cli(argv=None):
    a = argparse.ArgumentParser(
        prog="cad.py preview", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    a.add_argument("dxf", metavar="圖", help="DXF 或 DWG")
    a.add_argument("out", nargs="?", metavar="輸出資料夾", help="不寫就放圖旁邊的 preview")
    a.add_argument("--out", dest="to", metavar="資料夾", help="同上，寫成選項也可以")
    a.add_argument("--dpi", type=int, default=150, help="一吋幾點，不寫是 150")
    a.add_argument("--pdf", action="store_true", help="整套合成一個 PDF，實際大小")
    a.add_argument("--pdf-each", action="store_true", help="一張一個 PDF")
    a.add_argument("--only", metavar="D-01", help="只轉這一張")
    a = a.parse_args(argv)
    print(
        "\n".join(
            render(a.dxf, a.to or a.out or Path(a.dxf).resolve().parent / "preview", a.dpi, a.pdf, a.only, a.pdf_each)
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(cli())
