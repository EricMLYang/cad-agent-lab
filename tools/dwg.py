"""DWG 和 DXF 互轉。轉完用另一套程式讀回來，跟原檔逐個物件比，少了或變了什麼都列出來。
用法：python tools/dwg.py 圖.dxf [-o 圖.dwg]      DXF → DWG（AutoCAD 2018 格式，2018 到 2027 版都能開）
      python tools/dwg.py 底圖.dwg [-o 底圖.dxf]   DWG → DXF
要先裝 .NET 和 LibreDWG。.NET 8 以上都能跑，但 8 在 2026-11-10 停止支援，新裝請用 10。第一次用會下載 ACadSharp（MIT 授權），編好留 1.6 MB 在 tools/dwg_src/bin。
沒在 AutoCAD 開過之前，交件時 DXF 和 DWG 一起給。"""
import argparse, os, shutil, subprocess, sys, tempfile
from collections import Counter
from pathlib import Path
import ezdxf
from ezdxf import recover

SRC = Path(__file__).resolve().parent/"dwg_src"; EXE = SRC/"bin"/"dwg.dll"
SKIP = {"SEQEND", "VERTEX", "DICTIONARY", "XRECORD", "ACDBDICTIONARYWDFLT", "ACDBPLACEHOLDER", "LAYOUT", "MATERIAL", "VISUALSTYLE", "SCALE", "PLOTSETTINGS", "MLINESTYLE", "TABLESTYLE", "MLEADERSTYLE", "BLOCK_RECORD", "BLOCK", "ENDBLK", "VPORT", "APPID", "DICTIONARYVAR", "LAYER", "STYLE", "DIMSTYLE", "LTYPE", "SORTENTSTABLE", "UCS", "VIEW", "FIELD", "FIELDLIST", "RASTERVARIABLES", "SUN", "DIMASSOC", "CELLSTYLEMAP", "WIPEOUTVARIABLES"}
SAFE = {"owner", "handle", "paperspace", "actual_measurement", "shadow_mode", "material_handle", "plotstyle_handle", "visualstyle_handle", "visual_style_handle", "default_lighting_flag", "default_lighting_type", "bg_fill_transparency", "text_direction", "rotation", "dimtype", "status", "id", "unknown1", "dimfit", "dimjogang", "frozen_layers", "block_color", "text_color", "leader_line_color", "extrusion", "proxy_graphic", "pixel_size", "text_width", "text_height"}   # 換算方式不同、或不影響畫面的

def build():
    if EXE.exists() and EXE.stat().st_mtime > max(p.stat().st_mtime for p in SRC.glob('*.cs*')): return
    if not shutil.which("dotnet"): sys.exit("沒有 .NET，轉不了。裝 .NET 10 再試，或用 AutoCAD 開 DXF 另存 DWG。")
    with tempfile.TemporaryDirectory() as t:   # 下載和編譯的東西都放暫存區，只留編好的
        shutil.copytree(SRC, f"{t}/s", ignore=shutil.ignore_patterns("bin", "obj")); env = {**os.environ, "NUGET_PACKAGES": f"{t}/p", "NUGET_HTTP_CACHE_PATH": f"{t}/h", "DOTNET_CLI_HOME": t, "DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1"}
        q = subprocess.run(["dotnet", "build", "-c", "Release", "-v", "q", "-o", f"{t}/o"], cwd=f"{t}/s", env=env, capture_output=True, text=True)
        if q.returncode: sys.exit("編譯失敗：\n" + (q.stdout + q.stderr)[-1500:])
        shutil.copytree(f"{t}/o", EXE.parent, dirs_exist_ok=True)

def convert(a, b, fix=None):
    build(); q = subprocess.run(["dotnet", str(EXE), str(a), str(b), *([str(fix)] if fix else [])], capture_output=True, text=True, env={**os.environ, "DOTNET_CLI_TELEMETRY_OPTOUT": "1"})
    if q.returncode or not Path(b).exists() or not Path(b).stat().st_size: Path(b).unlink(missing_ok=True); sys.exit("轉檔失敗：" + (q.stderr or q.stdout)[:600])
    return [l.split("\t", 1) for l in q.stdout.splitlines() if "\t" in l]

def read(f):
    try: return ezdxf.readfile(f)
    except (ezdxf.DXFError, UnicodeDecodeError): return recover.readfile(f)[0]

NAMES = {"layer", "linetype", "style", "dimstyle", "name"}   # AutoCAD 的名稱不分大小寫
def val(v, k=""): return v.lower() if k in NAMES and isinstance(v, str) else None if v is None else tuple(map(float, v)) if hasattr(v, "__iter__") and not isinstance(v, str) else v.lower() if isinstance(v, str) and v.lower() in ("byblock", "bylayer") else v
def same(x, y):
    """數字差 0.0002 以內算一樣（各家寫小數的位數不同）；沒寫等於 0。"""
    if zero(x) and zero(y): return True
    if isinstance(x, (int, float)) and isinstance(y, (int, float)): return abs(x - y) <= 2e-4
    if isinstance(x, (list, tuple)) and isinstance(y, (list, tuple)): return len(x) == len(y) and all(map(same, x, y))
    if isinstance(x, dict) and isinstance(y, dict): return all(same(x.get(k), y.get(k)) for k in {*x, *y})
    return x == y
def zero(v): return v in ("", None, 0, 0.0, (0.0, 0.0, 0.0), "0")
def color(v): v = (v or 0) & 0xFFFFFFFF; k = v >> 24; return {0xC0: 256, 0xC1: 0}.get(k, v & 0xFFFF if k == 0xC3 else v)   # 同一個顏色有好幾種寫法

def facts(e):
    """比屬性以外，還要比的內容。"""
    t = e.dxftype(); x = {}
    if t == "MTEXT": x = {"文字": e.text, "角度": round(e.get_rotation() % 360, 3) % 360}
    elif e.dxf.hasattr("rotation"): x = {"角度": round(e.dxf.rotation % 360, 3) % 360}
    if t == "LWPOLYLINE": x["點"] = [val(p) for p in e.get_points()]
    elif t == "POLYLINE": x["點"] = [val(v.dxf.location) for v in e.vertices]
    elif t == "HATCH": x["邊界"] = [(len(p.vertices) if hasattr(p, "vertices") else len(p.edges)) for p in e.paths]; x["圖樣線"] = len(e.pattern.lines) if e.pattern else 0
    elif t == "DIMENSION": x["種類"] = e.dimtype; x["樣式覆寫"] = {k: color(v) if k.startswith("dimclr") else val(v) for k, v in e.override().dimstyle_attribs.items() if not k.endswith("_handle")}
    elif t == "VIEWPORT": x["凍結圖層"] = sorted(e.frozen_layers and [str(n) for n in e.frozen_layers] or [])
    elif t == "MULTILEADER":
        c = e.context; m = c.mtext; x["引線"] = [[[val(v) for v in l.vertices] for l in r.lines] + [val(r.last_leader_point)] for r in c.leaders]
        if m: x |= {"文字": m.default_content, "字的位置": val(m.insert), "字的顏色": color(m.color), "遮罩": (m.has_bg_fill, m.use_window_bg_color, val(m.bg_scale_factor)), "字高": val(c.char_height)}
    return x

def compare(a, b, limit=12):
    """a 是原檔，b 是讀回來的。用物件編號對，回傳 (不同的地方, 物件數)。讀回來沒寫的，原值是 0 或規定的預設值才算一樣。"""
    out = Counter(); ex = {}; n = 0
    def add(k, h="", *v): out[k] += 1; ex.setdefault(k, (h, *(str(x)[:60] for x in v)))
    for h, e in a.entitydb.items():
        t = e.dxftype()
        if t in SKIP or not hasattr(e, "dxf") or not e.dxf.hasattr("layer") and t not in ("ATTRIB", "ATTDEF"): continue
        n += 1; o = b.entitydb.get(h)
        if o is None or o.dxftype() != t: add(f"{t} 不見了", h); continue
        A, O = e.dxfattribs(), o.dxfattribs()
        for k in {*A, *O} - SAFE:
            dv = e.dxf.dxf_default_value(k) if e.dxf.is_supported(k) else None; x, y = val(A.get(k, dv), k), val(O.get(k, dv), k)
            if k == "line_spacing_factor": x, y = (v or 1.0 for v in (x, y))   # 沒寫就是 1.0
            if k == "flags" and t == "SPLINE": x, y = ((v or 0) & 7 for v in (x, y))   # 8 只是註明在同一平面
            if k == "transparency": x, y = (None if v == 0x20000FF else v for v in (x, y))   # 完全不透明，跟沒寫一樣
            if not same(x, y) and not (k not in O and zero(x)): add(f"{t} 的 {k} 變了", h, x, y)
        X, Y = facts(e), facts(o)
        for k in X:
            if not same(X[k], Y.get(k)): add(f"{t} 的{k}變了", h, X[k], Y.get(k))
    for name in ("layers", "styles", "dimstyles", "linetypes"):
        A, B = getattr(a, name), getattr(b, name)
        for s in A:
            k = s.dxf.name
            if k not in B: add(f"{name} 少了", k); continue
            q = B.get(k); P, Q = s.dxfattribs(), q.dxfattribs()
            for p in {*P, *Q} - SAFE - {"flags", "dimtxsty_handle"} - {x for x in {*P, *Q} if x.endswith("_handle")}:
                dv = s.dxf.dxf_default_value(p) if s.dxf.is_supported(p) else None; x, y = P.get(p, dv), Q.get(p, dv); x, y = (color(x), color(y)) if p.startswith("dimclr") else (val(x, p), val(y, p))
                if p == "dimtxsty": x, y = ((v or "Standard").lower() for v in (x, y))   # 沒寫字型就是 Standard
                if p == "color" and P.get("true_color") is not None and P["true_color"] == Q.get("true_color"): continue   # 有真彩色時，色號只是備用
                if not same(x, y) and not (p not in Q and zero(x)) and not (p == "plot" and {x, y} == {None, 1}): add(f"{name} 的 {p} 變了", k, x, y)
            if name == "layers" and (s.is_off(), s.is_frozen(), s.is_locked()) != (q.is_off(), q.is_frozen(), q.is_locked()): add("圖層的開關變了", k)
    if a.layout_names_in_taborder() != b.layout_names_in_taborder(): add("配置不同", "", a.layout_names_in_taborder(), b.layout_names_in_taborder())
    for l in a.layouts:
        if l.name not in b.layout_names(): continue
        m = b.layouts.get(l.name); g = lambda s: [e.dxf.handle for e in s if e.dxftype() != "VIEWPORT"]
        if g(l) != g(m): add(f"{l.name} 的上下順序變了")
        for k in ("paper_size", "plot_configuration_file", "current_style_sheet", "plot_rotation", "scale_numerator", "scale_denominator"):
            if l.name != "Model" and not same(l.dxf.get(k), m.dxf.get(k)): add(f"配置的 {k} 變了", l.name, l.dxf.get(k), m.dxf.get(k))
    ref = lambda d: {b.name: (b.block.dxf.get("xref_path", ""), b.block.dxf.flags & 12) for b in d.blocks if b.block is not None and b.block.dxf.flags & 12}
    if ref(a) != ref(b): add("外部參照變了", "", ref(a), ref(b))
    for k in ("$INSUNITS", "$LTSCALE", "$PSLTSCALE", "$MEASUREMENT", "$DIMSTYLE", "$TEXTSTYLE", "$CLAYER"):
        if not same(a.header.get(k), b.header.get(k)): add(f"檔頭 {k} 變了", "", a.header.get(k), b.header.get(k))
    return [f"{c} 個 {k}" + (f"（像 {'：'.join(map(str, ex[k]))}）" if any(ex[k]) else "") for k, c in out.most_common(limit)] + ([f"還有 {len(out) - limit} 種"] if len(out) > limit else []), n

def fixes(doc):
    """ACadSharp 讀 DXF 會漏掉的值。順便把屬性字的擁有者改成它的圖塊：ezdxf 新畫的檔會寫成配置，轉過去整個不見。"""
    for e in list(doc.entitydb.values()):
        if e.dxftype() == "INSERT" and e.attribs:
            for x in [*e.attribs, e.seqend]: x.dxf.owner = e.dxf.handle
    for h, e in doc.entitydb.items():
        t = e.dxftype()
        if t in ("ATTRIB", "ATTDEF"): yield f"字|{h}|{e.dxf.get('halign', 0)}|{e.dxf.get('valign', 0)}"
        elif t == "LEADER": yield f"箭|{h}|{e.dxf.get('has_arrowhead', 1)}"
        elif t == "HATCH": yield f"填|{h}|{e.dxf.get('hatch_style', 0)}"
        elif t == "MULTILEADER" and e.context.mtext: yield f"引|{h}|{e.context.mtext.color}|{e.context.mtext.bg_color}"

def header(doc):
    """檔頭指到不存在的樣式就寫不出 DWG，換成圖上用最多的那個，並回報。"""
    for var, table, q, k in (("$DIMSTYLE", doc.dimstyles, "DIMENSION", "dimstyle"), ("$TEXTSTYLE", doc.styles, "TEXT MTEXT", "style"), ("$CLAYER", doc.layers, "", "")):
        old = doc.header.get(var, "")
        if old in table: continue
        used = Counter(e.dxf.get(k, "Standard") for l in doc.layouts for e in l.query(q)) if q else Counter(["0"]); new = next((n for n, _ in used.most_common() if n in table), "0" if not q else "Standard"); doc.header[var] = new; yield f"檔頭 {var} 指到不存在的「{old}」，DWG 裡改成「{new}」。DXF 也該改"

def counts(f):
    """只掃過去，不載入：底圖展開常常上百 MB。"""
    n = Counter(); sec = typ = ""
    with open(f, encoding="utf-8", errors="replace") as fh:
        for c in fh:
            v = next(fh, "").strip(); c = c.strip()
            if c == "0": typ = v; n[(sec, typ)] += sec in ("ENTITIES", "BLOCKS") and typ not in ("ENDSEC", "SEQEND", "BLOCK", "ENDBLK")
            elif c == "2" and typ == "SECTION": sec = v
    return +n

def to_dwg(src, out):
    """DXF 轉成 DWG，再用另一套程式讀回來比。回傳（改了什麼, 哪裡不同, 比了幾個物件, 用誰讀的）。"""
    other = shutil.which("dwg2dxf")
    with tempfile.TemporaryDirectory() as t:
        doc = read(src); changed = list(header(doc)); Path(t, "fix").write_text("\n".join(fixes(doc)), encoding="utf-8"); doc.saveas(f"{t}/a.dxf"); convert(f"{t}/a.dxf", out, Path(t, "fix")); back = Path(t, "back.dxf")
        if other: subprocess.run([other, "-y", "-o", str(back), str(out)], capture_output=True)
        else: convert(out, back)
        return changed, *compare(doc, read(back)), "LibreDWG" if other else "ACadSharp 自己（沒裝 LibreDWG，比較不保險）"

def main():
    p = argparse.ArgumentParser(); p.add_argument("src"); p.add_argument("-o", "--out"); a = p.parse_args(); src = Path(a.src); to = ".dwg" if src.suffix.lower() == ".dxf" else ".dxf"; out = Path(a.out or src.with_suffix(to)); other = shutil.which("dwg2dxf")
    with tempfile.TemporaryDirectory() as t:
        if to == ".dwg":
            changed, bad, n, who = to_dwg(src, out); print(f"{out}　{out.stat().st_size/1e3:.0f} KB（DXF 是 {src.stat().st_size/1e3:.0f} KB）")
            print(f"用 {who} 讀回來比：{n} 個物件" + ("，全部一樣" if not bad else "，有不同：")); [print("  ", b) for b in changed + bad]; print("沒在 AutoCAD 開過，DXF 要一起交。"); return bool(bad)
        log = convert(src, out); print(f"{out}　{out.stat().st_size/1e6:.1f} MB"); [print("  ", n, "個", m[:150]) for n, m in log[:8]]
        if other:
            subprocess.run([other, "-y", "-o", f"{t}/b.dxf", str(src)], capture_output=True); x, y = counts(out), counts(f"{t}/b.dxf"); d = {k[1]: (x[k], y[k]) for k in {*x, *y} if x[k] != y[k]}
            print(f"兩套程式各讀一次：{sum(x.values())} 個物件，" + ("每一種的數量都一樣" if not d else f"數量不同 {d}")); return bool(d)
if __name__ == "__main__": sys.exit(main())
