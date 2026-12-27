"""比對工具的測試：同一檔比自己要全部沒動；圖塊裡、尺寸畫面、圖層設定、單位各改一處都要報；第一輪六次改圖的結果要跟以前一樣。"""
import sys, json, tempfile, ezdxf; from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools")); from dxf_diff import diff
R = str(Path(__file__).resolve().parents[1]) + "/"; T = tempfile.mkdtemp() + "/t.dxf"; ok = 0; n = 0
def want(name, cond, show=""):
    global ok, n; n += 1; ok += bool(cond); print("OK " if cond else "錯 ", name, show)
D = R + "cases/03_detention/opus56/output.dxf"; C = R + "cases/02_channel/opus56/output.dxf"
for f in (D, C, R + "cases/01_house/gpt63/output.dxf"):
    r = diff(f, f); want("跟自己比，全部沒動 " + f[-30:], not (r["changed"] or r["deleted"] or r["added"] or r["settings_changed"]), (r["before"], r["in_blocks"]["before"]))
def edit(src, fn): d = ezdxf.readfile(src); fn(d); d.saveas(T); return diff(src, T)
def circ(d): next(e for b in d.blocks if not b.is_any_layout and not b.name.startswith("*") for e in b if e.dxftype() in ("CIRCLE", "LWPOLYLINE", "LINE")).translate(0.05, 0, 0)
r = edit(D, circ); want("圖塊裡移一個物件", r["changed"] == 1 and r["in_blocks"]["changed"] == 1 and not r["added"] and not r["deleted"], r["changed_list"])
def dimtext(d):
    e = d.modelspace().query("DIMENSION")[3]; t = next(x for x in d.blocks[e.dxf.geometry] if x.dxftype() in ("MTEXT", "TEXT")); t.text = "9.99" if t.dxftype() == "MTEXT" else t.dxf.__setattr__("text", "9.99")
r = edit(D, dimtext); want("偷改尺寸畫面上的數字", r["changed"] == 1 and "DIMENSION" in r["changed_list"][0], r["changed_list"])
r = edit(D, lambda d: d.layers.get("C-DRAN").off()); want("關掉一個圖層", len(r["settings_changed"]) == 1 and not r["changed"], r["settings_changed"])
r = edit(D, lambda d: d.header.__setitem__("$INSUNITS", 4)); want("改單位", len(r["settings_changed"]) == 1, r["settings_changed"])
r = edit(D, lambda d: d.styles.get("JHENGHEI").dxf.__setattr__("font", "arial.ttf") if "JHENGHEI" in d.styles else list(d.styles)[0].dxf.__setattr__("font", "arial.ttf")); want("改字型", len(r["settings_changed"]) == 1, r["settings_changed"])
def four(d):
    m = d.modelspace(); m.query("LINE")[0].translate(1, 0, 0); m.delete_entity(m.query("CIRCLE")[0]); m.add_line((0, 0), (1, 1)); m.query("MTEXT")[0].text = "改"
r = edit(D, four); want("移一個、刪一個、加一個、改一個字", (r["changed"], r["deleted"], r["added"]) == (2, 1, 1), (r["changed"], r["deleted"], r["added"]))
for x, need in (("01_window", None), ("02_drop", None), ("03_pond", None)):
    for m in ("opus56", "gpt63"):
        old = json.load(open(R + f"edits/{x}/{m}/diff.json")); hum = json.load(open(R + f"edits/{x}/human.json")); hum = hum if isinstance(hum, list) else list(hum.get("handles", hum)); r = diff(R + f"edits/{x}/before.dxf", R + f"edits/{x}/{m}/edited.dxf", hum)
        want(f"第一輪 {x}/{m}", (old["changed"], old["deleted"], old["added"]) == (r["changed"] - r["in_blocks"]["changed"], r["deleted"] - r["in_blocks"]["deleted"], r["added"] - r["in_blocks"]["added"]) and not r["protected_broken"], ((old["changed"], old["deleted"], old["added"]), (r["changed"], r["deleted"], r["added"]), r["in_blocks"], r["settings_changed"][:2]))
print(f"{ok}/{n}")
