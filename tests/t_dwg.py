"""DWG 轉檔：轉過去再讀回來要全部一樣；而且比對的程式真的抓得到掉東西。沒裝 .NET 就跳過。"""
import shutil, subprocess, sys, tempfile; from pathlib import Path
R = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R/"tools")); import dwg
if not shutil.which("dotnet") or not shutil.which("dwg2dxf"): print("沒裝 .NET 或 LibreDWG，跳過\n0/0"); sys.exit()
T = Path(tempfile.mkdtemp()); ok = n = 0
def want(name, cond, show=""):
    global ok, n; n += 1; ok += bool(cond); print("OK " if cond else "錯 ", name, show)
def run(src, out): q = subprocess.run([sys.executable, str(R/"tools"/"dwg.py"), str(src), "-o", str(out)], capture_output=True, text=True); return q.returncode, q.stdout + q.stderr
D = R/"cases/03_detention/opus56_r2/output.dxf"; c, o = run(D, T/"a.dwg"); want("新的滯洪池：全部一樣，多重引線都在", c == 0 and "全部一樣" in o, o[-200:]); want("DWG 比 DXF 小一半以上", (T/"a.dwg").stat().st_size < D.stat().st_size/2)
c, o = run(R/"cases/02_channel/opus56/output.dxf", T/"b.dwg"); want("舊排水溝：舊式引線的箭頭留著，檔頭指錯會換掉並回報", c == 0 and "全部一樣" in o and "ISO-25" in o, o[-300:])
c, o = run(T/"a.dwg", T/"c.dxf"); a = dwg.read(D); bad, _ = dwg.compare(a, dwg.read(T/"c.dxf")); want("DWG 轉回 DXF：兩套程式讀到的數量一樣，內容跟原檔一樣", c == 0 and "都一樣" in o and not bad, (o[-160:], bad[:3]))
def broken(f): b = dwg.read(D); f(b); b.saveas(T/"x.dxf"); return dwg.compare(a, dwg.read(T/"x.dxf"))[0]
M = lambda b: b.modelspace()
def swap(b): l = b.paperspace(b.layout_names_in_taborder()[1]); e = l.query("MTEXT")[0]; l.unlink_entity(e); l.add_entity(e)
for name, f, word in (("少一條多重引線", lambda b: M(b).delete_entity(M(b).query("MULTILEADER")[3]), "MULTILEADER 不見"), ("屬性字的靠右不見", lambda b: next(x for i in M(b).query("INSERT") for x in i.attribs if x.dxf.halign == 2).dxf.set("halign", 0), "halign"), ("引線文字變純黑", lambda b: setattr(M(b).query("MULTILEADER")[0].context.mtext, "color", -1040187392), "字的顏色"), ("尺寸換了樣式", lambda b: M(b).query("DIMENSION")[0].dxf.set("dimstyle", "D20"), "dimstyle"), ("圖層顏色變了", lambda b: b.layers.get("排水設施").dxf.set("color", 7), "color"), ("上下順序變了", swap, "上下順序"), ("視窗少凍結一個圖層", lambda b: setattr(next(v for v in b.paperspace(b.layout_names_in_taborder()[1]).query("VIEWPORT") if v.frozen_layers), "frozen_layers", []), "凍結圖層")):
    r = broken(f); want("抓得到：" + name, len(r) >= 1 and any(word in x for x in r), r[:2])
print(f"{ok}/{n}")
