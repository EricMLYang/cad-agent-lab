"""每一項檢查都要「有錯抓得到、沒錯不吭聲」。在沒埋錯的圖上改一個地方，看程式說什麼。"""
import os, re, sys, tempfile, ezdxf; from concurrent.futures import ProcessPoolExecutor; from multiprocessing import get_context; from pathlib import Path
R = str(Path(__file__).resolve().parents[1]) + "/"; sys.path.insert(0, R + "tools"); import number_check as n
TMP = tempfile.mkdtemp() + "/t.dxf"
def case(i):
    name, dxf, need, change, want = T[i]; tmp = f"{TMP}{os.getpid()}.dxf"; d = ezdxf.readfile(R + dxf); base = set(clean(dxf, need)); change(d); d.saveas(tmp); new = [b for b in n.check(tmp, R + need)[0] if b not in base]
    ok = any(re.search(want, b) for b in new); return ok, ("OK " if ok else "錯 ", name, "｜", new[:2] if new else "沒有報")
seen = {}
def clean(dxf, need):  # 沒改過的圖本來就會報的
    if dxf not in seen: seen[dxf] = n.check(R + dxf, R + need)[0]
    return seen[dxf]
def settext(d, h, a, b):
    e = d.entitydb[h]
    if e.dxftype() == "MTEXT": assert a in e.text, (h, e.text); e.text = e.text.replace(a, b)
    elif e.dxftype() == "MULTILEADER": c = e.context.mtext; assert a in c.default_content, c.default_content; c.default_content = c.default_content.replace(a, b)
    else: assert a in e.dxf.text, (h, e.dxf.text); e.dxf.text = e.dxf.text.replace(a, b)
def swap(d, a, b):
    """改模型裡第一個寫著 a 的字（圖重畫後物件編號會變，所以照內容找）。"""
    e = next(e for e in d.modelspace().query("TEXT MTEXT") if a in (e.text if e.dxftype() == "MTEXT" else e.dxf.text)); settext(d, e.dxf.handle, a, b)
def bar_in_hole(d): m = d.modelspace(); h = next(e for e in m.query("CIRCLE") if abs(e.dxf.radius - .0375) < 1e-4); min((e for e in m.query("CIRCLE") if e.dxf.layer == "C-RBAR"), key=lambda e: e.dxf.center.distance(h.dxf.center)).dxf.center = h.dxf.center
R2 = "cases/02_channel/opus56_r2/output.dxf"; C, CN = "cases/02_channel/opus56/output.dxf", "cases/02_channel/input"; G = "cases/02_channel/gpt63/output.dxf"; D, DN = "cases/03_detention/opus56/output.dxf", "cases/03_detention/input"; H, HN = "cases/01_house/opus56/output.dxf", "cases/01_house/input"; B, BN = "cases/04_site_drainage/opus56/output.dxf", "cases/04_site_drainage/input"
T = [("坡度標錯", C, CN, lambda d: settext(d, "24D", "1/400", "1/300"), "1/300|1/400"), ("設計溝底一格寫錯", C, CN, lambda d: settext(d, "285", "12.220", "12.280"), "坡|逆"), ("設計溝底一格寫錯（另一份圖）", G, CN, lambda d: settext(d, "1D2", "12.220", "12.280"), "坡|逆"),
     ("現況溝底跟測量檔不同", C, CN, lambda d: settext(d, "294", "11.92", "11.29"), "survey.csv"), ("牆頂少 10 公分", C, CN, lambda d: settext(d, "286", "14.020", "13.920"), "其他格都是|減"), ("座標寫錯", C, CN, lambda d: settext(d, "E4", "251376.085", "251376.805"), "測量檔最近"),
     ("鋼筋間距改大", C, CN, lambda d: settext(d, "532", "D13@200", "D13@250"), "鋼筋"), ("主筋寫成 D10", G, CN, lambda d: settext(d, "331", "D13@200", "D10@200"), "主筋是 D13"), ("標高寫錯", C, CN, lambda d: [a.dxf.__setattr__("text", a.dxf.text.replace("11.520", "11.250")) for e in d.modelspace().query("INSERT") if e.dxf.handle == "247" or "11.520" in "".join(x.dxf.text for x in e.attribs) for a in e.attribs], "標高|EL"),
     ("算式算錯", H, HN, lambda d: settext(d, "D18", "178.9", "187.9"), "算式"), ("比較不成立", D, DN, lambda d: settext(d, "857", "60 m³ ≥ 55", "50 m³ ≥ 55"), "不成立|算式"), ("提到沒有的圖號", D, DN, lambda d: settext(d, "884", "D-02", "D-05"), "D-05"),
     ("視窗比例跟圖名不同", D, DN, lambda d: [v.dxf.__setattr__("view_height", v.dxf.view_height * 1.25) for v in d.paperspace("D-02 滯洪沉砂池平面圖").query("VIEWPORT") if v.dxf.handle == "81A"], "比例|視窗是"), ("座標標註沒有點", D, DN, lambda d: settext(d, "168", "(14, 42)", "(14, 24)"), "座標標註"), ("池底標錯", D, DN, lambda d: settext(d, "127", "100.00", "100.50"), "池底"),
     ("平面圖的坡度跟縱斷面不同", B, BN, lambda d: swap(d, "U30 溝　i=1.75%", "U30 溝　i=1.57%"), "同一段"), ("一張圖兩條縱斷面，第二條坡度標錯", B, BN, lambda d: swap(d, "i=1.75%　L=40.08 m\\PQ", "i=1.57%　L=40.08 m\\PQ"), "1.57% 跟資料列"), ("一張圖兩條縱斷面，第二條溝底寫錯", B, BN, lambda d: swap(d, "23.10", "23.01"), "23.01|1.75%"),
     ("陰井地面高只改了縱斷面", B, BN, lambda d: swap(d, "23.30", "23.35"), "B2 的地面高.*23.35（D-02"), ("陰井地面高只改了坐標表", B, BN, lambda d: next(e for e in d.paperspace(d.layout_names_in_taborder()[1]).query("TEXT") if e.dxf.text == "23.30").dxf.__setattr__("text", "23.35"), "B2 的地面高.*23.35（D-01"),
     ("陰井溝底只改了平面圖的引線", B, BN, lambda d: settext(d, next(e for e in d.modelspace().query("MULTILEADER") if "陰井 B2" in e.context.mtext.default_content).dxf.handle, "22.72", "22.70"), "B2 的底高.*22.70（D-01"),
     ("陰井井底跟縱斷面的資料列不一樣", B, BN, lambda d: settext(d, next(e for e in d.modelspace().query("MULTILEADER") if "B2 井底" in e.context.mtext.default_content).dxf.handle, "22.35", "22.57"), "B2 的井底.*22.57（D-03"),
     ("流速數字顛倒，沒有福祿數可以對", B, BN, lambda d: swap(d, "V=1.36", "V=1.63"), "流速寫 1.63"), ("水深數字顛倒", B, BN, lambda d: swap(d, "水深 0.14　V", "水深 0.41　V"), "水深 0.41"), ("表格裡的流速顛倒，名稱在左邊", R2, CN, lambda d: next(e for e in d.paperspace("C-02 縱斷面圖").query("TEXT") if e.dxf.text == "3.30").dxf.__setattr__("text", "3.03"), "流速.*3.03"),
     ("說明裡的流速寫錯", "cases/03_detention/opus56_r2/output.dxf", DN, lambda d: settext(d, next(e for l in d.layouts for e in l.query("MTEXT") if "流速 1.4 m/s" in e.text).dxf.handle, "流速 1.4 m/s", "流速 4.1 m/s"), "流速.*4.1"),
     ("底圖轉了 11.4 度，指北針沒跟著轉", B, BN, lambda d: next(e for e in d.paperspace("D-01 基地排水平面配置圖").query("INSERT") if e.dxf.name == "NORTH").dxf.__setattr__("rotation", 0), "指北針轉了 0.0°.*-11.4"),
     ("鋼筋剛好排在洩水孔的位置（另一份圖）", G, CN, bar_in_hole, "鋼筋從 75 mm 的孔")]
r = []
with ProcessPoolExecutor(5, mp_context=get_context("fork")) as ex:
    for ok, show in ex.map(case, range(len(T))): r.append(ok); print(*show)
def note(name, texts, want):
    """只有文字的小圖，看水理那一項說什麼。"""
    d = ezdxf.new("R2018"); d.header["$INSUNITS"] = 6; [d.modelspace().add_mtext(t, dxfattribs={"insert": (0, -5*i)}) for i, t in enumerate(texts)]; d.saveas(TMP); bad = n.check(TMP)[0]; ok = len(bad) == want; print("OK " if ok else "錯 ", name, "｜", bad[:2] if bad else "沒有報"); return ok
SEC = ("U30 溝，n=0.015", "i=0.63%\\PQ=0.045 cms　水深 0.16　V=0.96 m/s", "i=1.75%\\PQ=0.042 cms　水深 0.10　V=1.36 m/s"); W40 = "i=0.50%\\PQ=0.070 cms　水深 0.18　V=0.98 m/s"
r += [note("兩段都對，不報", SEC, 0), note("另一段是 U40 溝，圖上有寫", (*SEC, "U40 溝", W40), 0), note("另一段比較寬，圖上沒寫寬度，自己對得起來就不報", (*SEC, W40), 0), note("只有一段，還對不起來：可能不是矩形溝，不猜", (SEC[0], SEC[1].replace("0.96", "1.96")), 0), note("放流口只寫流速，不比", (*SEC, "放流口流速約 3.1 m/s"), 0), note("三段裡有一段流速寫錯", (*SEC, "i=0.71%\\PQ=0.042 cms　水深 0.14　V=0.89 m/s"), 1)]
for c in ("01_house", "02_channel", "03_detention", "04_site_drainage"):   # 沒改過的圖不能亂報。第一輪的滯洪池真的有一個錯，留著當回歸題
    for f in sorted(Path(R, "cases", c).glob("*/output.dxf")):
        bad = n.check(str(f), R + f"cases/{c}/input")[0]; want = ["154 個測點"] if f.parent.name == "opus56" and c == "03_detention" else []; ok = len(bad) == len(want) and all(w in b for w, b in zip(want, bad)); r.append(ok); print("OK " if ok else "錯 ", "原圖", c, f.parent.name, bad[:2])
print(f"{sum(r)}/{len(r)}")
