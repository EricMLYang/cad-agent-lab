"""視窗轉過角度的圖（把斜的基地轉正）。整張模型轉一個角度、視窗再轉回來，印出來跟原本一樣，檢查的結果也要一樣。"""
import json, math, re, sys, tempfile; from concurrent.futures import ProcessPoolExecutor; from pathlib import Path; import ezdxf
R = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(R/"tools")); import handoff_check as hc, number_check as nc
A = 23.0; KEYS = ("text_below_2mm", "text_overlaps", "text_hidden", "lines_cut", "text_cut", "text_upside_down", "text_struck"); C = ("01_house/opus56", "02_channel/opus56", "03_detention/gpt63", "01_house/gpt63", "02_channel/gpt63", "03_detention/opus56_r2"); E = ("01_window", "02_drop")
def turn(src, dst, back=True):
    d = ezdxf.readfile(src); [e.rotate_z(math.radians(A)) for e in d.modelspace()]
    for l in d.layouts:
        for v in l.query("VIEWPORT") if l.name != "Model" and back else (): v.dxf.view_twist_angle = 360 - A
    d.saveas(dst); return dst
def job(c):
    f = R/"cases"/c/"output.dxf" if "/" in c else R/"edits"/c/"before.dxf"; t = Path(tempfile.mkdtemp())/"t.dxf"; a, b = hc.check(f), hc.check(turn(f, t)); return c, {k: a[k] for k in KEYS}, {k: b[k] for k in KEYS}, [l["texts"] for l in a["layouts"]] == [l["texts"] for l in b["layouts"]], sorted(map(str, a["text_struck_examples"])) == sorted(map(str, b["text_struck_examples"]))

if __name__ == "__main__":
    r = []
    def say(ok, name, more=""): r.append(bool(ok)); print("OK " if ok else "錯 ", name, more if not ok else "")
    with ProcessPoolExecutor(4) as p: out = list(p.map(job, C + E))
    for c, a, b, n, s in out: say(a == b and n and s, f"{c}：轉 {A:g}° 再轉回來，七種檢查和字數都一樣", {k: (a[k], b[k]) for k in KEYS if a[k] != b[k]} or (n, s))
    say(sum(v for _, a, *_ in out for v in a.values()) > 20, "拿來比的圖本來就有毛病，不是 0 對 0", [a for _, a, *_ in out])
    T = Path(tempfile.mkdtemp()); f = R/"cases/03_detention/opus56_r2/output.dxf"; q = hc.check(turn(f, T/"no.dxf", back=False)); say(q["text_hidden"] + q["text_cut"] > 20, "視窗沒轉回來的，要報", (q["text_hidden"], q["text_cut"]))
    # 上下顛倒和切一半：基地斜 200°，視窗轉 -200° 看成正的。字跟著基地轉的才讀得順
    d = ezdxf.new("R2018"); d.header["$INSUNITS"] = 6; m = d.modelspace(); a = math.radians(200); at = lambda x, y: (250000 + x*math.cos(a) - y*math.sin(a), 2750000 + x*math.sin(a) + y*math.cos(a)); d.layers.add("T")
    for t, x, y, rot in (("順的", 10, 10, 200), ("顛倒的", 10, 20, 0), ("被切一半的字", 38, 5, 200), ("外面的", 60, 5, 200)): m.add_text(t, height=1, rotation=rot, dxfattribs={"layer": "T", "insert": at(x, y)})
    c = at(20, 15); t = -a; v = d.paperspace("Layout1").add_viewport(center=(150, 150), size=(200, 150), view_center_point=(c[0]*math.cos(t) - c[1]*math.sin(t), c[0]*math.sin(t) + c[1]*math.cos(t)), view_height=30); v.dxf.view_twist_angle = 160; d.saveas(T/"up.dxf"); q = hc.check(T/"up.dxf")
    say([x[1] for x in q["text_upside_down_examples"]] == ["顛倒的"] and [x[1] for x in q["text_cut_examples"]] == ["被切一半的字"] and q["text_hidden_examples"] == ["外面的"], "轉過的視窗裡，顛倒、切一半、在外面的字各報一個", (q["text_upside_down_examples"], q["text_cut_examples"], q["text_hidden_examples"]))
    # 指北針：TWD97 坐標，視窗轉 -23°，圖紙上的指北針也要轉 -23°
    def compass(rot, n):
        d = ezdxf.new("R2018"); d.header["$INSUNITS"] = 6; b = d.blocks.new("NORTH"); b.add_line((0, 0), (0, 10)); m = d.modelspace(); m.add_line((250000, 2750000), (250050, 2750020)); l = d.paperspace("Layout1"); t = math.radians(-A); x, y = 250025, 2750010
        v = l.add_viewport(center=(150, 150), size=(200, 150), view_center_point=(x*math.cos(t) - y*math.sin(t), x*math.sin(t) + y*math.cos(t)), view_height=60); v.dxf.view_twist_angle = -A; l.add_blockref("NORTH", (240, 250), dxfattribs={"rotation": rot}); d.saveas(T/n); return [x for x in nc.check(T/n)[0] if "指北針" in x], nc.check(T/n)[1]["指北針"]
    good, bad = compass(-A, "n1.dxf"), compass(0, "n2.dxf"); say(good == ([], 1) and len(bad[0]) == 1 and "-23.0" in bad[0][0], "視窗轉過的圖，指北針跟著轉的不報，沒轉的報", (good, bad))
    print(f"{sum(r)}/{len(r)}"); sys.exit(sum(r) != len(r))
