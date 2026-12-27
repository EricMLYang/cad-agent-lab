"""交接檢查和審圖頁：碰到不認得的物件不能當掉；字被視窗切到要報；現在最好的兩套圖每一項都要是 0；審圖頁不能漏掉物件。"""
import json, sys, tempfile, ezdxf; from pathlib import Path
R = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R/"tools")); from handoff_check import check; import review_page
T = Path(tempfile.mkdtemp()); ok = n = 0
def want(name, cond, show=""):
    global ok, n; n += 1; ok += bool(cond); print("OK " if cond else "錯 ", name, show)
D = R/"cases/03_detention/opus56_r2/output.dxf"; d = ezdxf.readfile(D); own = d.modelspace().layout_key; t = D.read_text(encoding="utf-8"); i = t.index("  2\nENTITIES\n") + 13   # 塞三條 Civil 3D 管線和一個代理物件
ent = lambda name, h, sub: f"  0\n{name}\n  5\n{h}\n330\n{own}\n100\nAcDbEntity\n  8\nC-PIPE\n100\n{sub}\n"
(T/"a.dxf").write_text(t[:i] + "".join(ent("AECC_PIPE", f"FFFF{k:02X}", "AeccDbPipe") for k in range(3)) + ent("ACAD_PROXY_ENTITY", "FFFFA0", "AcDbProxyEntity\n 90\n498\n 91\n500\n 70\n0") + t[i:], encoding="utf-8")
r = check(T/"a.dxf", False); want("不認得的物件：不當掉，列出幾個", r["unknown_entities"] == {"AECC_PIPE": 3, "ACAD_PROXY_ENTITY": 1}, r["unknown_entities"])
v = next(v for v in d.paperspace(d.layout_names_in_taborder()[1]).query("VIEWPORT") if v.dxf.id != 1); c = v.dxf.view_center_point; v.dxf.view_center_point = (c[0] + 8, c[1]); d.saveas(T/"b.dxf"); r = check(T/"b.dxf", False); want("視窗往右移 8 m：有字被切到", r["text_cut"] > 0, r["text_cut"])
for c in ("02_channel", "03_detention"):
    r = check(R/f"cases/{c}/opus56_r2/output.dxf", False); bad = {k: r[k] for k in ("audit_errors", "undefined_layers", "on_layer_0", "not_bylayer_color", "dims_typed_over", "text_below_2mm", "text_overlaps", "text_cut", "text_struck") if r[k]}; want(f"{c} 現在的版本每一項都是 0", not bad, bad)
data, warn = review_page.build(D, json.loads((D.parent/"review.json").read_text(encoding="utf-8"))); lost = [c for c in data["checks"] if not c[0] and "視窗外" not in c[1]]; want("審圖頁沒有漏掉物件，題目引用的字都在圖上", not lost and not warn, (lost, warn))
print(f"{ok}/{n}")
