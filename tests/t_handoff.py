"""交接檢查和審圖頁：碰到不認得的物件不能當掉；字被視窗切到要報；現在最好的兩套圖每一項都要是 0；審圖頁不能漏掉物件。"""
import json, sys, tempfile, ezdxf; from pathlib import Path
R = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R/"tools")); from handoff_check import check; import review_page
T = Path(tempfile.mkdtemp()); ok = n = 0
def want(name, cond, show=""):
    global ok, n; n += 1; ok += bool(cond); print("OK " if cond else "錯 ", name, show)
D = R/"cases/03_detention/opus56_r2/output.dxf"; d = ezdxf.readfile(D); own = d.modelspace().layout_key; t = D.read_text(encoding="utf-8"); i = t.index("  2\nENTITIES\n") + 13   # 塞三條 Civil 3D 管線和一個代理物件
ent = lambda name, h, sub: f"  0\n{name}\n  5\n{h}\n330\n{own}\n100\nAcDbEntity\n  8\nC-PIPE\n100\n{sub}\n"
(T/"a.dxf").write_text(t[:i] + "".join(ent("AECC_PIPE", f"FFFF{k:02X}", "AeccDbPipe") for k in range(3)) + ent("ACAD_PROXY_ENTITY", "FFFFA0", "AcDbProxyEntity\n 90\n498\n 91\n500\n 70\n0") + t[i:], encoding="utf-8")
r = check(T/"a.dxf"); want("不認得的物件：不當掉，列出幾個", r["unknown_entities"] == {"AECC_PIPE": 3, "ACAD_PROXY_ENTITY": 1}, r["unknown_entities"])
v = next(v for v in d.paperspace(d.layout_names_in_taborder()[1]).query("VIEWPORT") if v.dxf.id != 1); c = v.dxf.view_center_point; v.dxf.view_center_point = (c[0] + 8, c[1]); d.saveas(T/"b.dxf"); r = check(T/"b.dxf"); want("視窗往右移 8 m：有字被切到，也有字整個看不到", r["text_cut"] > 0 and r["text_hidden"] > 0, (r["text_cut"], r["text_hidden"]))
for c in ("02_channel/opus56_r2", "03_detention/opus56_r2", "04_site_drainage/opus56"):
    r = check(R/f"cases/{c}/output.dxf"); bad = {k: r[k] for k in ("audit_errors", "undefined_layers", "on_layer_0", "not_bylayer_color", "dims_typed_over", "text_below_2mm", "text_overlaps", "text_cut", "text_hidden", "text_struck", "text_upside_down", "lines_cut", "current_styles", "plot_setup", "swc_format") if r[k]}; want(f"{c} 現在的版本每一項都是 0", not bad, bad)
d = ezdxf.readfile(D); d.header["$DIMSTYLE"] = "ISO-25"; d.header["$TEXTSTYLE"] = "Standard"; d.layers.get("排水設施").color = 150; l = d.paperspace(d.layout_names_in_taborder()[1]); l.dxf.current_style_sheet = ""; d.saveas(T/"c.dxf"); r = check(T/"c.dxf")
want("樣式指錯、溝的顏色不對、沒設出圖型式：都要報", len(r["current_styles"]) == 2 and len(r["plot_setup"]) == 1 and len(r["swc_format"]) == 1 and "150" in r["swc_format"][0], (r["current_styles"], r["plot_setup"], r["swc_format"]))
r = check(R/"cases/03_detention/opus56/output.dxf"); want("第一版圖名拆成兩行，水保格式照樣查得到", len(r["swc_format"] or []) >= 3, r["swc_format"])
d = ezdxf.readfile(D); q = list(d.modelspace().query("DIMENSION")); q[0].dxf.text = "3.50"; q[1].dxf.text = "H"; q[2].dxf.text = "<> (淨寬)"; d.saveas(T/"d.dxf"); want("手打的尺寸數字要報，代號 H 和「量到的數字加說明」不報", check(T/"d.dxf")["dims_typed_over"] == 1)
r = check(R/"cases/02_channel/opus56_r2/output.dxf"); want("不是水保配置圖就不查", r["swc_format"] is None and r["swc_sheets"] is None)
want("水保案的圖名不是統一圖名：每一張都報", len(check(D)["swc_sheets"]) == 4)
d = ezdxf.readfile(D)
for a, b in zip(d.layout_names_in_taborder()[1:], ("D-01 水土保持設施配置圖", "D-02 永久性滯洪池設計圖", "D-03 永久性沉砂池設計圖", "D-04 排水系統設計圖")): d.layouts.rename(a, b)
d.saveas(T/"e.dxf"); r = check(T/"e.dxf")["swc_sheets"]; want("改成統一圖名就不報；設計圖裡有 1:300 的縱斷面，比規定的 1/200 小，要報", len(r) == 1 and "D-04" in r[0] and "1:300" in r[0], r)
data, warn = review_page.build(D, json.loads((D.parent/"review.json").read_text(encoding="utf-8"))); lost = [c for c in data["checks"] if not c[0] and "視窗外" not in c[1]]; want("審圖頁沒有漏掉物件，題目引用的字都在圖上", not lost and not warn, (lost, warn))
print(f"{ok}/{n}")
