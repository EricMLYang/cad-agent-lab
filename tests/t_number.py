"""每一項檢查都要「有錯抓得到、沒錯不吭聲」。在沒埋錯的圖上改一個地方，看程式說什麼。"""
import re, sys, tempfile, ezdxf; from pathlib import Path
R = str(Path(__file__).resolve().parents[1]) + "/"; sys.path.insert(0, R + "tools"); import number_check as n
TMP = tempfile.mkdtemp() + "/t.dxf"
def case(name, dxf, need, change, want):
    d = ezdxf.readfile(R + dxf); base = set(n.check(R + dxf, R + need)[0]); change(d); d.saveas(TMP); new = [b for b in n.check(TMP, R + need)[0] if b not in base]
    ok = any(re.search(want, b) for b in new); print("OK " if ok else "錯 ", name, "｜", new[:2] if new else "沒有報"); return ok
def settext(d, h, a, b):
    e = d.entitydb[h]
    if e.dxftype() == "MTEXT": assert a in e.text, (h, e.text); e.text = e.text.replace(a, b)
    elif e.dxftype() == "MULTILEADER": c = e.context.mtext; assert a in c.default_content, c.default_content; c.default_content = c.default_content.replace(a, b)
    else: assert a in e.dxf.text, (h, e.dxf.text); e.dxf.text = e.dxf.text.replace(a, b)
def swap(d, a, b):
    """改模型裡第一個寫著 a 的字（圖重畫後物件編號會變，所以照內容找）。"""
    e = next(e for e in d.modelspace().query("TEXT MTEXT") if a in (e.text if e.dxftype() == "MTEXT" else e.dxf.text)); settext(d, e.dxf.handle, a, b)
C, CN = "cases/02_channel/opus56/output.dxf", "cases/02_channel/input"; G = "cases/02_channel/gpt63/output.dxf"; D, DN = "cases/03_detention/opus56/output.dxf", "cases/03_detention/input"; H, HN = "cases/01_house/opus56/output.dxf", "cases/01_house/input"; B, BN = "cases/04_site_drainage/opus56/output.dxf", "cases/04_site_drainage/input"
T = [("坡度標錯", C, CN, lambda d: settext(d, "24D", "1/400", "1/300"), "1/300|1/400"), ("設計溝底一格寫錯", C, CN, lambda d: settext(d, "285", "12.220", "12.280"), "坡|逆"), ("設計溝底一格寫錯（另一份圖）", G, CN, lambda d: settext(d, "1D2", "12.220", "12.280"), "坡|逆"),
     ("現況溝底跟測量檔不同", C, CN, lambda d: settext(d, "294", "11.92", "11.29"), "survey.csv"), ("牆頂少 10 公分", C, CN, lambda d: settext(d, "286", "14.020", "13.920"), "其他格都是|減"), ("座標寫錯", C, CN, lambda d: settext(d, "E4", "251376.085", "251376.805"), "測量檔最近"),
     ("鋼筋間距改大", C, CN, lambda d: settext(d, "532", "D13@200", "D13@250"), "鋼筋"), ("主筋寫成 D10", G, CN, lambda d: settext(d, "331", "D13@200", "D10@200"), "主筋是 D13"), ("標高寫錯", C, CN, lambda d: [a.dxf.__setattr__("text", a.dxf.text.replace("11.520", "11.250")) for e in d.modelspace().query("INSERT") if e.dxf.handle == "247" or "11.520" in "".join(x.dxf.text for x in e.attribs) for a in e.attribs], "標高|EL"),
     ("算式算錯", H, HN, lambda d: settext(d, "D18", "178.9", "187.9"), "算式"), ("比較不成立", D, DN, lambda d: settext(d, "857", "60 m³ ≥ 55", "50 m³ ≥ 55"), "不成立|算式"), ("提到沒有的圖號", D, DN, lambda d: settext(d, "884", "D-02", "D-05"), "D-05"),
     ("視窗比例跟圖名不同", D, DN, lambda d: [v.dxf.__setattr__("view_height", v.dxf.view_height * 1.25) for v in d.paperspace("D-02 滯洪沉砂池平面圖").query("VIEWPORT") if v.dxf.handle == "81A"], "比例|視窗是"), ("座標標註沒有點", D, DN, lambda d: settext(d, "168", "(14, 42)", "(14, 24)"), "座標標註"), ("池底標錯", D, DN, lambda d: settext(d, "127", "100.00", "100.50"), "池底"),
     ("平面圖的坡度跟縱斷面不同", B, BN, lambda d: swap(d, "U30 溝　i=1.75%", "U30 溝　i=1.57%"), "同一段"), ("一張圖兩條縱斷面，第二條坡度標錯", B, BN, lambda d: swap(d, "i=1.75%　L=40.08 m\\PQ", "i=1.57%　L=40.08 m\\PQ"), "1.57% 跟資料列"), ("一張圖兩條縱斷面，第二條溝底寫錯", B, BN, lambda d: swap(d, "23.10", "23.01"), "23.01|1.75%"),
     ("陰井地面高只改了縱斷面", B, BN, lambda d: swap(d, "23.30", "23.35"), "B2 的地面高.*23.35（D-02"), ("陰井地面高只改了坐標表", B, BN, lambda d: next(e for e in d.paperspace(d.layout_names_in_taborder()[1]).query("TEXT") if e.dxf.text == "23.30").dxf.__setattr__("text", "23.35"), "B2 的地面高.*23.35（D-01"),
     ("陰井溝底只改了平面圖的引線", B, BN, lambda d: settext(d, next(e for e in d.modelspace().query("MULTILEADER") if "陰井 B2" in e.context.mtext.default_content).dxf.handle, "22.72", "22.70"), "B2 的底高.*22.70（D-01"),
     ("陰井井底跟縱斷面的資料列不一樣", B, BN, lambda d: settext(d, next(e for e in d.modelspace().query("MULTILEADER") if "B2 井底" in e.context.mtext.default_content).dxf.handle, "22.35", "22.57"), "B2 的井底.*22.57（D-03")]
r = [case(*t) for t in T]
for c in ("01_house", "02_channel", "03_detention", "04_site_drainage"):   # 沒改過的圖不能亂報。第一輪的滯洪池真的有一個錯，留著當回歸題
    for f in sorted(Path(R, "cases", c).glob("*/output.dxf")):
        bad = n.check(str(f), R + f"cases/{c}/input")[0]; want = ["154 個測點"] if f.parent.name == "opus56" and c == "03_detention" else []; ok = len(bad) == len(want) and all(w in b for w, b in zip(want, bad)); r.append(ok); print("OK " if ok else "錯 ", "原圖", c, f.parent.name, bad[:2])
print(f"{sum(r)}/{len(r)}")
