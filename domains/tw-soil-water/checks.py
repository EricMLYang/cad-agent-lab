"""水土保持計畫的格式：圖層和色號、坐標、統一圖名、比例。規定寫在 pack.toml，這裡只負責查。
圖名和圖上都沒有「水土保持設施配置」，就不是水保案，不查。"""

import re, statistics
from collections import Counter
from handoff_check import layer_of, vports
import domain

ID = "tw-soil-water"


def ours(S):
    return any(
        "水土保持設施配置" in domain.same(t).replace("\n", "") for t in (*S.doc.layout_names(), *(q[3] for q in S.txt))
    )


def layers(S, T, count):
    """配置圖要照水保署的格式分圖層、用色，坐標要是 TWD97。"""
    if not ours(S):
        return []
    texts = [q[3] for q in S.txt] + S.doc.layout_names()
    n = Counter(layer_of(e) for l in S.doc.layouts for e in l)
    own = {domain.same(l.dxf.name): l.dxf.name for l in S.doc.layers}  # 簡體寫的圖層名也算
    must = ["計畫範圍", "排水設施"] + ["滯洪沉砂池"] * any(re.search("滯洪.{0,3}池|沉砂池", t) for t in texts)
    out, gone = [], []  # 「送件：」開頭的不是畫錯，是送水保計畫才要的格式，check 和審圖頁會排在最後
    for x in (x for x in S.D.draws if x["pack"] == ID):
        name, aci = own.get(x["layer"], x["layer"]), x["color"]
        if name not in S.doc.layers or not n[name]:
            gone += [f"「{name}」"] * (x["layer"] in must)
            continue
        l = S.doc.layers.get(name)
        if l.color != aci and l.dxf.get("true_color") != int(x["rgb"], 16):
            out.append(f"送件：水保計畫的配置圖，圖層「{name}」要用色號 {aci}，現在是 {l.color}")
    if gone:
        out.insert(0, f"送件：水保計畫的配置圖要照格式分圖層，這張沒有{'、'.join(gone)}圖層，或上面沒有東西")
    P = [e.dxf.insert if e.dxf.hasattr("insert") else e.dxf.start for e in S.msp.query("LINE TEXT MTEXT INSERT")]
    if P and not any("TWD97" in t for t in texts):
        if not domain.grid(S.D, *(statistics.median(p[i] for p in P) / S.k for i in (0, 1))):
            out.append("送件：坐標不是 TWD97，圖上也沒寫。水保計畫核定時要交 TWD97 坐標的檔")
    return out


def names(S, T, count):
    """圖名要用統一圖名，比例不能比規定的小。圖名只提醒：是不是要送水保計畫，程式不知道。"""
    if not S.D.picked and not any("水土保持設施配置" in domain.same(n) for n in S.doc.layout_names()):
        return []  # 沒有人選這一包，圖名也不像。選了就一定要對，圖名寫得不一樣也不能跳過
    want = {x["name"]: x.get("scale", 0) for x in S.D.sheets if x["pack"] == ID}
    odd, out = [], []
    for n in S.doc.layout_names_in_taborder()[1:]:
        hit = [k for k in want if k in domain.same(n).replace(" ", "")]
        top = max([want[k] for k in hit], default=0)
        sc = sorted({round(1000 / s) for _, s, _ in vports(S.doc.paperspace(n))})
        if not hit:
            odd.append(n)
        elif top and sc and sc[-1] > top * 1.001:
            out.append(f"送件：{n}有 1:{sc[-1]} 的圖，水保計畫規定不能小於 1/{top}")
    if odd:
        count.odd.append(f"送件：送水土保持計畫的話，圖名要改成格式裡的統一圖名：{'、'.join(odd)}")
    said = domain.same(" ".join(S.doc.layout_names())).replace(" ", "")
    if lack := [k for k in want if k not in said]:
        count.odd.append(
            f"送件：送水土保持計畫的話，格式列了 {len(want)} 種圖，這套對得上圖名的有 {len(want) - len(lack)} 種。沒有的（沒有那種設施就不用附）：{'、'.join(lack)}"
        )
    return out
