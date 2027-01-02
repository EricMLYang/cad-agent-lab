"""DWG 和 DXF 互轉。轉完用另一套程式讀回來，跟原檔逐個物件比，少了或變了什麼都列出來。
用法：python cad.py dwg 圖.dxf [-o 圖.dwg]        DXF → DWG（AutoCAD 2018 格式，2018 到 2027 版都能開）
      python cad.py dwg 底圖.dwg [-o 底圖.dxf]    DWG → DXF
要有 .NET 和 LibreDWG，沒有就跑 python cad.py doctor --get。.NET 8、9 在 2026-11-10 停止安全更新，這台電腦有 10 就會自動用 10 跑。第一次用會下載 ACadSharp（MIT 授權），編好留 1.6 MB 在 tools/dwg_src/bin。
沒在 AutoCAD 開過之前，交件時 DXF 和 DWG 一起給。"""

import argparse, hashlib, os, shutil, subprocess, sys, tempfile, threading, zlib
from collections import Counter
from pathlib import Path
import ezdxf
from ezdxf import recover
from ezdxf.entities import Dictionary, Dimension, DXFEntity
import domain, outfit
from records import Bad, gone, sniff, wording

SRC = Path(__file__).resolve().parent / "dwg_src"
EXE = SRC / "bin" / "dwg.dll"
MARK = SRC / "bin" / "原始碼.txt"  # 照哪一份原始碼編的
LONG = 600  # 一張圖最多轉幾秒。100 MB 的要半分鐘
SKIP = {
    "SEQEND",
    "VERTEX",
    "DICTIONARY",
    "XRECORD",
    "ACDBDICTIONARYWDFLT",
    "ACDBPLACEHOLDER",
    "LAYOUT",
    "MATERIAL",
    "VISUALSTYLE",
    "SCALE",
    "PLOTSETTINGS",
    "MLINESTYLE",
    "TABLESTYLE",
    "MLEADERSTYLE",
    "BLOCK_RECORD",
    "BLOCK",
    "ENDBLK",
    "VPORT",
    "APPID",
    "DICTIONARYVAR",
    "LAYER",
    "STYLE",
    "DIMSTYLE",
    "LTYPE",
    "SORTENTSTABLE",
    "UCS",
    "VIEW",
    "FIELD",
    "FIELDLIST",
    "RASTERVARIABLES",
    "SUN",
    "DIMASSOC",
    "CELLSTYLEMAP",
    "WIPEOUTVARIABLES",
}
SAFE = {
    "owner",
    "handle",
    "paperspace",
    "actual_measurement",
    "shadow_mode",
    "material_handle",
    "plotstyle_handle",
    "visualstyle_handle",
    "visual_style_handle",
    "default_lighting_flag",
    "default_lighting_type",
    "bg_fill_transparency",
    "text_direction",
    "rotation",
    "dimtype",
    "status",
    "id",
    "unknown1",
    "dimfit",
    "dimjogang",
    "frozen_layers",
    "block_color",
    "text_color",
    "leader_line_color",  # 這兩個在 facts() 換算成同一種寫法再比
    "extrusion",
    "proxy_graphic",
    "pixel_size",
    "text_width",
    "text_height",
    "count_boundary_points",
    "image_def_reactor_handle",
}  # 換算方式不同、或不影響畫面的


def built():
    """轉檔程式編好了沒：看原始碼的指紋，不看時間。git 抓下來的檔時間都是剛剛，解壓縮的又是很久以前。"""
    return EXE.exists() and MARK.is_file() and MARK.read_text(encoding="utf-8") == source()


def source():
    return hashlib.sha256(b"".join(wording(f).encode() for f in sorted(SRC.glob("*.cs*")))).hexdigest()


def build(dotnet=None):
    """編轉檔程式，只在第一次用、或原始碼改過的時候。dotnet 不寫就用這台電腦裡有 SDK 的那一個。"""
    if built():
        return
    from ledger import queue

    if not (dotnet := dotnet or outfit.sdk()):
        raise Bad(f"沒有 .NET，DWG 和 DXF 轉不了。{outfit.how('.NET')}，或請人用 AutoCAD 另存成 DXF")
    with queue(SRC / "build", 300):  # 好幾張圖同時轉，只要編一次
        if not built():
            _build(dotnet)


def _build(dotnet):
    with tempfile.TemporaryDirectory() as t:  # 下載和編譯的東西都放暫存區，只留編好的
        shutil.copytree(SRC, f"{t}/s", ignore=shutil.ignore_patterns("bin", "obj"))
        env = {
            **os.environ,
            "NUGET_PACKAGES": f"{t}/p",
            "NUGET_HTTP_CACHE_PATH": f"{t}/h",
            "DOTNET_CLI_HOME": t,
            "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
            "DOTNET_NOLOGO": "1",
            "DOTNET_CLI_USE_MSBUILD_SERVER": "0",
            # 家目錄是新的，它每次都當成第一次用：會把這個暫存路徑寫進使用者永久的 PATH，還會裝一張開發用的憑證。兩樣都不要
            "DOTNET_ADD_GLOBAL_TOOLS_TO_PATH": "0",
            "DOTNET_GENERATE_ASPNET_CERTIFICATE": "0",
        }
        q = subprocess.run(
            # 後面兩個：編完不要留背景程式。留著會佔住暫存檔，Windows 上刪不掉
            [
                dotnet,
                "build",
                "-c",
                "Release",
                "-v",
                "q",
                "-o",
                f"{t}/o",
                "-nodeReuse:false",
                "-p:UseSharedCompilation=false",
            ],
            cwd=f"{t}/s",
            env=env,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
        if q.returncode:
            raise Bad("轉檔程式編譯失敗：\n" + (q.stdout + q.stderr)[-1500:])
        shutil.copytree(f"{t}/o", EXE.parent, dirs_exist_ok=True)
        MARK.write_text(source(), encoding="utf-8")


def convert(a, b, fix=None):
    build()
    dotnet, v = outfit.runtime()
    if not dotnet:
        raise Bad(f"沒有 .NET，DWG 和 DXF 轉不了。{outfit.how('.NET')}，或請人用 AutoCAD 另存成 DXF")
    try:
        q = subprocess.run(
            [dotnet, str(EXE), str(a), str(b), *([str(fix)] if fix else [])],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "DOTNET_CLI_TELEMETRY_OPTOUT": "1"},
            timeout=LONG,
        )
    except subprocess.TimeoutExpired:  # run() 已經把它關掉了
        gone(b)
        raise Bad(
            f"{Path(a).name} 轉了 {LONG // 60} 分鐘還沒好，先停掉。多半是檔案裡堆了很多沒用到的東西，請對方在 AutoCAD 打 PURGE 清過再存，或另存成 2018 的 DXF"
        ) from None
    if q.returncode or not Path(b).exists() or not Path(b).stat().st_size:
        gone(b)
        why = (q.stderr or q.stdout).split("\n   at ")[0].replace("Unhandled exception.", "").strip()
        raise Bad(
            f"{Path(a).name} 轉檔失敗，檔案可能不完整，或是這套程式不認得的版本。請對方重傳，或在 AutoCAD 另存成 2018 的 DXF。原本的訊息：{why[:300]}"
        )
    return [l.split("\t", 1) for l in q.stdout.splitlines() if "\t" in l]


def text(b, name="圖.dwg"):
    """DWG 的內容 → DXF 的內容。轉過的留一份壓縮的在暫存區，同一個檔不用再轉；轉檔程式改過就重轉。"""
    from index import CACHE, settle, tidy

    sniff(b, name)
    code = b"".join(f.read_bytes() for f in sorted(SRC.glob("*.cs*")))
    f = CACHE / f"{hashlib.sha256(code + b).hexdigest()[:20]}.dxf.z"
    if f.is_file():
        os.utime(f)
        return zlib.decompress(f.read_bytes())
    with tempfile.TemporaryDirectory() as t:
        p, q = Path(t, Path(name).stem[:40] + ".dwg"), Path(t, "a.dxf")
        p.write_bytes(b)
        convert(p, q)
        out = q.read_bytes()
    CACHE.mkdir(parents=True, exist_ok=True)
    half = f.with_suffix(f".{os.getpid()}.{threading.get_ident()}")  # 同一個程式裡兩條線程同時讀同一張，也不能撞名
    try:
        half.write_bytes(zlib.compress(out, 1))
        settle(half, f)
    except OSError:  # 留不下來沒關係，下次再轉一次
        gone(half)
    tidy(f)
    return out


def read(f):
    try:
        return ezdxf.readfile(f)
    except (ezdxf.DXFError, UnicodeDecodeError):
        return recover.readfile(f)[0]


NAMES = {"layer", "linetype", "style", "dimstyle", "name"}  # AutoCAD 的名稱不分大小寫


def val(v, k=""):
    return (
        v.lower()
        if k in NAMES and isinstance(v, str)
        else None
        if v is None
        else tuple(map(float, v))
        if hasattr(v, "__iter__") and not isinstance(v, str)
        else v.lower()
        if isinstance(v, str) and v.lower() in ("byblock", "bylayer")
        else v
    )


def same(x, y):
    """數字差 0.0002 以內算一樣（各家寫小數的位數不同）；沒寫等於 0。"""
    if zero(x) and zero(y):
        return True
    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
        return abs(x - y) <= 2e-4
    if isinstance(x, (list, tuple)) and isinstance(y, (list, tuple)):
        return len(x) == len(y) and all(map(same, x, y))
    if isinstance(x, dict) and isinstance(y, dict):
        return all(same(x.get(k), y.get(k)) for k in {*x, *y})
    return x == y


def zero(v):
    return v in ("", None, 0, 0.0, (0.0, 0.0, 0.0), "0")


def color(v):
    v = (v or 0) & 0xFFFFFFFF
    k = v >> 24
    return {0xC0: 256, 0xC1: 0}.get(k, v & 0xFFFF if k == 0xC3 else v)  # 同一個顏色有好幾種寫法


def facts(e):
    """比屬性以外，還要比的內容。"""
    t = e.dxftype()
    x = {}
    if t == "MTEXT":
        x = {"文字": e.text, "角度": round(e.get_rotation() % 360, 3) % 360}
    elif e.dxf.hasattr("rotation"):
        x = {"角度": round(e.dxf.rotation % 360, 3) % 360}
    if t == "LWPOLYLINE":
        x["點"] = [val(p) for p in e.get_points()]
    elif t == "POLYLINE":
        x["點"] = [val(v.dxf.location) for v in e.vertices]
    elif t == "HATCH":
        x["邊界"] = [(len(p.vertices) if hasattr(p, "vertices") else len(p.edges)) for p in e.paths]
        x["圖樣線"] = len(e.pattern.lines) if e.pattern else 0
    elif t == "DIMENSION":
        x["種類"] = e.dimtype
        x["樣式覆寫"] = {
            k: color(v) if k.startswith("dimclr") else val(v)
            for k, v in e.override().dimstyle_attribs.items()
            if not k.endswith("_handle")
        }
    elif t == "VIEWPORT":
        x["凍結圖層"] = sorted(e.frozen_layers and [str(n) for n in e.frozen_layers] or [])
    elif t == "MULTILEADER":
        c = e.context
        m = c.mtext
        x["引線"] = [[[val(v) for v in l.vertices] for l in r.lines] + [val(r.last_leader_point)] for r in c.leaders]
        x["線的顏色"] = color(e.dxf.get_default("leader_line_color"))
        if m:
            x |= {
                "文字": m.default_content,
                "字的位置": val(m.insert),
                "字的顏色": color(m.color),
                "遮罩": (m.has_bg_fill, m.use_window_bg_color, val(m.bg_scale_factor)),
                "字高": val(c.char_height),
            }
    return x


# LibreDWG 會把圖層的這幾個色號讀成別的。2027-01-02 做 255 個圖層，一個一色，同一份 DWG 給 ACadSharp 和 OpenCAD Studio 讀都對，只有它錯這五個
MISREAD = {(38, 178), (76, 176), (127, 174), (165, 172), (255, 5)}


def solid(e):
    """實體的幾何資料，新的是位元組、舊的是字。"""
    return bytes(e.sab) if e.sab else " ".join(" ".join(e.sat).split())


def compare(a, b, limit=12, libre=False):
    """a 是原檔，b 是讀回來的。用物件編號對，回傳 (不同的地方, 物件數)。讀回來沒寫的，原值是 0 或規定的預設值才算一樣。
    libre：b 是 LibreDWG 讀的，它自己會讀錯的不算我們寫錯。"""
    out = Counter()
    ex = {}
    n = 0

    def add(k, h="", *v):
        out[k] += 1
        ex.setdefault(k, (h, *(str(x)[:60] for x in v)))

    for h, e in a.entitydb.items():
        t = e.dxftype()
        if t in SKIP or not hasattr(e, "dxf") or not e.dxf.hasattr("layer") and t not in ("ATTRIB", "ATTDEF"):
            continue
        n += 1
        o = b.entitydb.get(h)
        if o is None or o.dxftype() != t:
            add(f"{t} 不見了", h)
            continue
        A, O = e.dxfattribs(), o.dxfattribs()
        for k in {*A, *O} - SAFE:
            dv = e.dxf.dxf_default_value(k) if e.dxf.is_supported(k) else None
            x, y = val(A.get(k, dv), k), val(O.get(k, dv), k)
            if k == "color" and A.get("true_color") is not None and A["true_color"] == O.get("true_color"):
                continue  # 有真彩色時，色號只是備用
            if k in ("uid", "flags") and hasattr(e, "sab"):
                continue  # 實體的識別碼，不是形狀；形狀在下面比
            if k == "align_point":  # 一個字在 DWG 裡只有一個高程，跟插入點共用；靠左下的字，對齊點沒有用
                if not any(v.get(c) for v in (A, O) for c in ("halign", "valign")):
                    continue
                x, y = (v and (*v[:2], 0.0) for v in (x, y))
            if k == "line_spacing_factor":
                x, y = (v or 1.0 for v in (x, y))  # 沒寫就是 1.0
            if k == "flags" and t == "SPLINE":
                x, y = ((v or 0) & 7 for v in (x, y))  # 8 只是註明在同一平面
            if k == "transparency":
                x, y = (None if v == 0x20000FF else v for v in (x, y))  # 完全不透明，跟沒寫一樣
            if not same(x, y) and not (k not in O and zero(x)):
                add(f"{t} 的 {k} 變了", h, x, y)
        if hasattr(e, "sab") and (p := solid(e)) != (q := solid(o)) and (type(p) is type(q) or not (p and q)):
            add(f"{t} 的形狀資料變了", h)
        X, Y = facts(e), facts(o)
        for k in X:
            if not same(X[k], Y.get(k)):
                add(f"{t} 的{k}變了", h, X[k], Y.get(k))
    for name in ("layers", "styles", "dimstyles", "linetypes"):
        A, B = getattr(a, name), getattr(b, name)
        for s in A:
            k = s.dxf.name
            if k not in B:
                add(f"{name} 少了", k)
                continue
            q = B.get(k)
            P, Q = s.dxfattribs(), q.dxfattribs()
            for p in {*P, *Q} - SAFE - {"flags", "dimtxsty_handle"} - {x for x in {*P, *Q} if x.endswith("_handle")}:
                dv = s.dxf.dxf_default_value(p) if s.dxf.is_supported(p) else None
                x, y = P.get(p, dv), Q.get(p, dv)
                x, y = (color(x), color(y)) if p.startswith("dimclr") else (val(x, p), val(y, p))
                if p == "dimtxsty":
                    x, y = ((v or "Standard").lower() for v in (x, y))  # 沒寫字型就是 Standard
                if libre and name == "layers" and p == "color" and (abs(x), abs(y)) in MISREAD:
                    continue
                if p == "color" and P.get("true_color") is not None and P["true_color"] == Q.get("true_color"):
                    continue  # 有真彩色時，色號只是備用
                if not same(x, y) and not (p not in Q and zero(x)) and not (p == "plot" and {x, y} == {None, 1}):
                    add(f"{name} 的 {p} 變了", k, x, y)
            if name == "layers" and (s.is_off(), s.is_frozen(), s.is_locked()) != (
                q.is_off(),
                q.is_frozen(),
                q.is_locked(),
            ):
                add("圖層的開關變了", k)
    if a.layout_names_in_taborder() != b.layout_names_in_taborder():
        add("配置不同", "", a.layout_names_in_taborder(), b.layout_names_in_taborder())
    for l in a.layouts:
        if l.name not in b.layout_names():
            continue
        m = b.layouts.get(l.name)
        g = lambda s: [e.dxf.handle for e in s if e.dxftype() != "VIEWPORT"]
        if g(l) != g(m):
            add(f"{l.name} 的上下順序變了")
        for k in (
            "paper_size",
            "plot_configuration_file",
            "current_style_sheet",
            "plot_rotation",
            "scale_numerator",
            "scale_denominator",
        ):
            if l.name != "Model" and not same(l.dxf.get(k), m.dxf.get(k)):
                add(f"配置的 {k} 變了", l.name, l.dxf.get(k), m.dxf.get(k))
    ref = lambda d: {
        b.name: (b.block.dxf.get("xref_path", ""), b.block.dxf.flags & 12)
        for b in d.blocks
        if b.block is not None and b.block.dxf.flags & 12
    }
    if ref(a) != ref(b):
        add("外部參照變了", "", ref(a), ref(b))
    for k in ("$INSUNITS", "$LTSCALE", "$PSLTSCALE", "$MEASUREMENT", "$DIMSTYLE", "$TEXTSTYLE", "$CLAYER"):
        if not same(a.header.get(k), b.header.get(k)):
            add(f"檔頭 {k} 變了", "", a.header.get(k), b.header.get(k))
    return [
        f"{c} 個 {k}" + (f"（像 {'：'.join(map(str, ex[k]))}）" if any(ex[k]) else "")
        for k, c in out.most_common(limit)
    ] + ([f"還有 {len(out) - limit} 種"] if len(out) > limit else []), n


def fixes(doc):
    """ACadSharp 讀 DXF 會漏掉的值。順便把屬性字的擁有者改成它的圖塊：ezdxf 新畫的檔會寫成配置，轉過去整個不見。"""
    for e in list(doc.entitydb.values()):
        if e.dxftype() == "INSERT" and e.attribs:
            for x in [*e.attribs, e.seqend]:
                x.dxf.owner = e.dxf.handle
    for h, e in doc.entitydb.items():
        t = e.dxftype()
        if t in ("ATTRIB", "ATTDEF"):
            yield f"字|{h}|{e.dxf.get('halign', 0)}|{e.dxf.get('valign', 0)}"
        elif t == "LEADER":
            yield f"箭|{h}|{e.dxf.get('has_arrowhead', 1)}"
        elif t == "HATCH":
            yield f"填|{h}|{e.dxf.get('hatch_style', 0)}"
        elif t == "MULTILEADER":
            yield f"線|{h}|{e.dxf.get_default('leader_line_color')}"
            if e.context.mtext:
                yield f"引|{h}|{e.context.mtext.color}|{e.context.mtext.bg_color}"


def header(doc):
    """檔頭指到不存在的樣式就寫不出 DWG，換成圖上用最多的那個，並回報。"""
    for var, table, q, k in (
        ("$DIMSTYLE", doc.dimstyles, "DIMENSION", "dimstyle"),
        ("$TEXTSTYLE", doc.styles, "TEXT MTEXT", "style"),
        ("$CLAYER", doc.layers, "", ""),
    ):
        old = doc.header.get(var, "")
        if old in table:
            continue
        used = Counter(e.dxf.get(k, "Standard") for l in doc.layouts for e in l.query(q)) if q else Counter(["0"])
        new = next((n for n, _ in used.most_common() if n in table), "0" if not q else "Standard")
        doc.header[var] = new
        yield f"檔頭 {var} 指到不存在的「{old}」，DWG 裡改成「{new}」。DXF 也該改"


def counts(f):
    """只掃過去，不載入：底圖展開常常上百 MB。"""
    n = Counter()
    sec = typ = ""
    with open(f, encoding="utf-8", errors="replace") as fh:
        for c in fh:
            v = next(fh, "").strip()
            c = c.strip()
            if c == "0":
                typ = v
                n[(sec, typ)] += sec in ("ENTITIES", "BLOCKS") and typ not in ("ENDSEC", "SEQEND", "BLOCK", "ENDBLK")
            elif c == "2" and typ == "SECTION":
                sec = v
    return +n


class _NoAngle:
    """寫檔時跳過角度那一行。"""

    def __init__(s, w):
        s.w = w

    def __getattr__(s, k):
        return getattr(s.w, k)

    def write_tag(s, tag):
        if tag.code != 50:
            s.w.write_tag(tag)


def _aligned(e, w, whole=Dimension.export_entity):
    """ezdxf 存「對齊標註」時多寫一行角度 0，ACadSharp 看到角度就當成水平標註，斜的 3.16 變成 3.00。"""
    whole(e, _NoAngle(w) if e.dxftype() == "DIMENSION" and e.dimtype == 1 else w)


Dimension.export_entity = _aligned


def libre(src, out):
    """用 LibreDWG（跟我們寫檔的不同家）把 DWG 讀成 DXF。沒裝、讀不出來回傳 False。
    它在 Windows 上打不開中文的檔名和資料夾，所以抄一份英文檔名的，在那個資料夾裡面跑。"""
    other = shutil.which("dwg2dxf")
    if not other:
        return False
    with tempfile.TemporaryDirectory() as t:
        Path(t, "a.dwg").write_bytes(Path(src).read_bytes())
        subprocess.run([other, "-y", "-o", "b.dxf", "a.dwg"], cwd=t, capture_output=True)
        b = Path(t, "b.dxf")
        if not b.exists() or not b.stat().st_size:
            return False
        Path(out).write_bytes(b.read_bytes())
    return True


LOST = "沒有帶過來"  # to_dwg 說的「改了什麼」裡有這幾個字，就是東西少了，交件時要告訴收件的人
DGN = "ACAD_DGNLINESTYLECOMP"  # 從 MicroStation（DGN）貼過來的線型，零件全堆在這個字典


def undgn(doc):
    """拿掉 DGN 線型的零件，回傳幾筆。ACadSharp 3.8.67 寫不出它們，讀 DXF 的字典又要筆數平方的時間：12 萬筆要 20 秒。DWG 那個方向在 Program.cs 拿掉。"""
    junk = doc.rootdict.get(DGN)
    if not isinstance(junk, Dictionary):
        return 0
    n = len(junk)
    for e in [e for _, e in junk.items() if isinstance(e, DXFEntity)]:
        e.destroy()
    doc.rootdict.discard(DGN)
    junk.destroy()
    doc.objects.purge()
    doc.entitydb.purge()
    return n


def to_dwg(src, out):
    """DXF 轉成 DWG，再用另一套程式讀回來比。回傳（改了什麼, 哪裡不同, 比了幾個物件, 用誰讀的）。"""
    with tempfile.TemporaryDirectory() as t:
        doc = read(src)
        n = undgn(doc)
        changed = [
            *header(doc),
            *([f"{n} 筆 DGN 線型的零件{LOST}，那幾種線型在 AutoCAD 可能變成實線"] if n else []),
        ]  # 拿掉的要說
        Path(t, "fix").write_text("\n".join(fixes(doc)), encoding="utf-8")
        doc.saveas(f"{t}/a.dxf")
        convert(f"{t}/a.dxf", out, Path(t, "fix"))
        back, who = Path(t, "back.dxf"), "LibreDWG"
        if not libre(out, back):
            convert(out, back)
            who = f"ACadSharp 自己（{'LibreDWG 讀不出來' if shutil.which('dwg2dxf') else '沒裝 LibreDWG'}，比較不保險）"
        return changed, *compare(doc, read(back), libre=who == "LibreDWG"), who


def to_dxf(src, out):
    """DWG 轉成 DXF，再用另一套程式讀一次原檔，比每一種物件的數量。回傳（轉檔程式的提醒, 幾個物件, 哪一種數量不同；沒裝另一套是 None）。"""
    with tempfile.TemporaryDirectory() as t:
        # 先讀進來，放到暫存區再轉：他在 AutoCAD 開著的檔，Windows 上 .NET 直接去開會被擋
        a = Path(t, "a.dwg")
        a.write_bytes(Path(src).read_bytes())
        log = convert(a, out)
        x, b = counts(out), Path(t, "b.dxf")
        if not shutil.which("dwg2dxf"):
            return log, sum(x.values()), None
        y = counts(b) if libre(a, b) else Counter()
    return log, sum(x.values()), {k[1]: (x[k], y[k]) for k in {*x, *y} if x[k] != y[k]}


def cli(argv=None):
    p = argparse.ArgumentParser(
        prog="cad.py dwg", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("src", metavar="圖", help=".dxf 轉成 .dwg，.dwg 轉成 .dxf")
    p.add_argument("-o", "--out", help="存到哪裡。不寫就放原檔旁邊；原檔在案子的 需求/ 裡，就放案子的資料夾")
    a = p.parse_args(argv)
    src = Path(a.src)
    if not src.is_file():
        print(f"找不到 {src}", file=sys.stderr)
        return 2
    to = ".dwg" if src.suffix.lower() == ".dxf" else ".dxf"
    out = Path(a.out or (domain.origin(src) or src.parent) / (src.stem + to))
    if to == ".dwg":
        changed, bad, n, who = to_dwg(src, out)
        print(f"{out}　{out.stat().st_size / 1e3:.0f} KB（DXF 是 {src.stat().st_size / 1e3:.0f} KB）")
        print(f"用 {who} 讀回來比：{n} 個物件" + ("，全部一樣" if not bad else "，有不同："))
        [print("  ", b) for b in changed + bad]
        print("沒在 AutoCAD 開過，DXF 要一起交。")
        return bool(bad)
    if out.exists() and not a.out:  # 那一份可能已經改過了
        print(f"已經有 {out} 了，怕蓋掉改過的，沒有轉。真的要重轉就加 -o", file=sys.stderr)
        return 2
    log, n, d = to_dxf(src, out)
    print(f"{out}　{out.stat().st_size / 1e6:.1f} MB")
    print(told(n, d))
    if log:
        print("轉檔程式的提醒（多半是看不到的設定）：")
        [print("  ", k, "個", m[:150]) for k, m in log[:8]]
    return bool(d)


def told(n, d):
    return f"{n:,} 個物件" + (
        "。沒裝 LibreDWG，沒有用另一套程式核對有沒有少"
        if d is None
        else "，兩套程式各讀一次，每一種的數量都一樣"
        if not d
        else "，**兩套程式讀到的數量不同**：" + "、".join(f"{k} {a} 個和 {b} 個" for k, (a, b) in d.items())
    )


if __name__ == "__main__":
    sys.exit(cli())
