"""模擬接手的人在 AutoCAD 改過圖：搬家具、改字、改屬性、加雲形線與意見、刪一個物件。改過的 handle 存成 human.json。"""

import json, math
from pathlib import Path
import ezdxf

R = Path(__file__).resolve().parents[1]


def cloud(ms, x0, y0, x1, y1, r, note, h, style):
    if "G-REVC" not in ms.doc.layers:
        ms.doc.layers.add("G-REVC", color=1)
    p = []
    for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        n = max(2, round(math.dist(a, b) / r))
        p += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n, 0.5) for i in range(n)]
    c = ms.add_lwpolyline(p, format="xyb", close=True, dxfattribs={"layer": "G-REVC"})
    t = ms.add_mtext(
        note,
        dxfattribs={
            "layer": "G-REVC",
            "char_height": h,
            "style": style,
            "insert": (x0, y1 + 2.2 * h),
            "attachment_point": 1,
        },
    )
    return [c.dxf.handle, t.dxf.handle]


def go(case, out, fn):
    d = ezdxf.readfile(R / f"cases/{case}/opus56/output.dxf")
    g = lambda h: d.entitydb[h]
    hs = fn(d, g)
    d.saveas(R / f"edits/{out}/before.dxf")
    (R / f"edits/{out}/human.json").write_text(json.dumps(hs))
    print(out, hs)


def e1(d, g):
    g("4A4").translate(0, 350, 0)
    g("833").dxf.text = "佛堂"
    g("87C").translate(0, -400, 0)
    d.modelspace().delete_entity(g("880"))
    return ["4A4", "833", "87C"] + cloud(
        d.modelspace(), 27300, 6100, 29600, 7950, 300, "儲藏室改佛堂，插座位置再議", 250, "MSJH"
    )


def e2(d, g):
    g("F5").translate(-1.5, 1.0, 0)
    g("49B").dxf.text = "濾料 400×400×300"
    return ["F5", "49B"] + cloud(
        d.modelspace(), 251428, 2751806, 251446, 2751812, 1.5, "鄰地水管位置待確認", 1.25, "MSJH"
    )


def e3(d, g):
    g("124").translate(0, 3, 0)
    g("17D").text = "既有野溪（已向河川單位申請套圖）"
    g("842").attribs[0].dxf.text = "池頂（牆頂）EL. 103.00 覆核"
    return ["124", "17D", "842"] + cloud(d.modelspace(), 3, 22, 8, 27, 0.8, "此處有既有大樹，保留", 0.5, "JHENGHEI")


go("01_house", "01_window", e1)
go("02_channel", "02_drop", e2)
go("03_detention", "03_pond", e3)
