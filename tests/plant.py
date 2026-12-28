#!/usr/bin/env python3
"""練習題 A（滯洪池）、B（排水溝）的出題程式：在第一版的圖裡各埋 10 個錯，連答案一起產生。
2026-12-27 已經開封，只當回歸題。用法：python tests/plant.py 輸出資料夾（會寫 A.dxf、B.dxf、A_key.json、B_key.json，約 0.7 MB）
直接改 DXF 的原始資料、不經過 ezdxf 重存，所以沒埋錯的物件跟原圖一個字都不差。"""

import hashlib
import json
import math
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

HERE = Path(sys.argv[1]).resolve()
HERE.mkdir(parents=True, exist_ok=True)
CASES = Path(__file__).resolve().parents[1] / "cases"
BASE = {"A": CASES / "03_detention/opus56/output.dxf", "B": CASES / "02_channel/opus56/output.dxf"}
BASE_SHA = {
    "A": "7d3d0909d367d31c252bd83d405c9a60180b9bc4182044ece89a71cdee2d7e9e",
    "B": "0c95518a32f52e086ac0a7d5ddfdb3979ab7ddaa4e4868bd499b1079489c175e",
}

KINDS = ("單位或地界錯", "水排不出去", "圖跟計算書不同", "跟別的東西打架", "少了該附的圖", "改版後留著舊數字")


# ------------------------------------------------------------------ raw DXF
class Raw:
    """DXF as a list of [code line, value line]; chunks are addressed by handle."""

    def __init__(self, path):
        text = Path(path).read_bytes().decode("utf-8")
        assert "\r" not in text
        lines = text.split("\n")
        assert lines[-1] == "" and len(lines) % 2 == 1
        self.tags = [[lines[i], lines[i + 1]] for i in range(0, len(lines) - 1, 2)]

    def _starts(self):
        return [i for i, t in enumerate(self.tags) if t[0].strip() == "0"] + [len(self.tags)]

    def span(self, handle):
        s = self._starts()
        for a, b in zip(s, s[1:]):
            for code, val in self.tags[a:b]:
                if code.strip() in ("5", "105"):
                    if val == handle:
                        return a, b
                    break
        raise KeyError(handle)

    def put(self, handle, code, old, new, count=1):
        """Replace value `old` by `new` in group `code`; exactly `count` hits required."""
        a, b = self.span(handle)
        hits = [i for i in range(a, b) if self.tags[i][0].strip() == str(code) and self.tags[i][1] == old]
        assert len(hits) == count, (handle, code, old, len(hits))
        for i in hits:
            self.tags[i][1] = new

    def sub(self, handle, code, old, new):
        """Replace a substring that occurs once in the object's text groups."""
        a, b = self.span(handle)
        hits = [i for i in range(a, b) if self.tags[i][0].strip() in code and old in self.tags[i][1]]
        assert len(hits) == 1 and self.tags[hits[0]][1].count(old) == 1, (handle, old, len(hits))
        self.tags[hits[0]][1] = self.tags[hits[0]][1].replace(old, new)

    def add(self, handle, code, old, new, count):
        """Add `new` (a Decimal delta) to all values that start with `old` in group `code`."""
        a, b = self.span(handle)
        hits = [i for i in range(a, b) if self.tags[i][0].strip() == str(code) and self.tags[i][1].startswith(old)]
        assert len(hits) == count, (handle, code, old, len(hits))
        for i in hits:
            self.tags[i][1] = str(Decimal(self.tags[i][1]) + new)

    def after(self, handle, code, val, new_tag):
        a, b = self.span(handle)
        hits = [i for i in range(a, b) if self.tags[i][0].strip() == str(code) and self.tags[i][1] == val]
        assert len(hits) == 1
        self.tags.insert(hits[0] + 1, new_tag)

    def vertices(self, handle):
        a, b = self.span(handle)
        return [(i, i + 1) for i in range(a, b) if self.tags[i][0].strip() == "10"]

    def delete(self, handle):
        a, b = self.span(handle)
        del self.tags[a:b]

    def save(self, path):
        Path(path).write_bytes("".join(f"{c}\n{v}\n" for c, v in self.tags).encode("utf-8"))

    def chunks(self):
        """handle -> tuple of tags, for comparison. Chunks without handle go under None."""
        out, rest = {}, []
        s = self._starts()
        for a, b in zip(s, s[1:]):
            h = next((v for c, v in self.tags[a:b] if c.strip() in ("5", "105")), None)
            body = tuple(map(tuple, self.tags[a:b]))
            if h is None or self.tags[a][1] in ("SECTION", "ENDSEC", "EOF", "TABLE", "ENDTAB", "CLASS"):
                rest.append(body)
            else:
                assert h not in out, h
                out[h] = body
        return out, rest


# ------------------------------------------------------------------ helpers
def mitre(path, d):
    """Offset an open polyline by d to its left, mitred corners."""
    n = len(path)
    u = []
    for (x1, y1), (x2, y2) in zip(path, path[1:]):
        l = math.hypot(x2 - x1, y2 - y1)
        u.append(((x2 - x1) / l, (y2 - y1) / l))
    out = []
    for i, (x, y) in enumerate(path):
        if i in (0, n - 1):
            ux, uy = u[0] if i == 0 else u[-1]
            out.append((x - uy * d, y + ux * d))
        else:
            (ax, ay), (bx, by) = u[i - 1], u[i]
            k = d / (1 + ax * bx + ay * by)
            out.append((x - (ay + by) * k, y + (ax + bx) * k))
    return out


# ------------------------------------------------------------------ exam A
def build_a():
    r = Raw(BASE["A"])

    # A1 one boundary vertex typed with x and y the wrong way round
    v = r.vertices("A4")[3]
    assert [r.tags[i][1] for i in v] == ["54.0", "56.0"]
    r.tags[v[0]][1], r.tags[v[1]][1] = "56.0", "54.0"

    # A2 invert label at the north-east corner
    r.sub("172", ("304",), "EL. 109.28", "EL. 109.38")

    # A3 design discharge in the overflow check
    r.sub("857", ("1", "3"), "溢洪口 0.182 cms", "溢洪口 0.128 cms")

    # A4 alignment vertex (20, 46.33) typed as (20, 44.33); everything derived from it follows
    path = [
        (29.7, 13.0),
        (27.5, 13.0),
        (10.2, 17.0),
        (10.2, 46.44),
        (20.0, 46.33),
        (36.0, 46.87),
        (50.4, 47.47),
        (50.4, 16.3),
        (34.0, 16.3),
        (34.0, 14.3),
    ]
    new = list(path)
    new[4] = (20.0, 44.33)

    def ring(p, d):
        left, right = mitre(p, d), mitre(p, -d)
        return left, right, left[1:] + right[::-1] + [left[0]]

    for handle, d in (("A8", 0.32), ("A9", 0.20)):
        old_ring, new_ring = ring(path, d)[2], ring(new, d)[2]
        idx = r.vertices(handle)
        assert len(idx) == len(old_ring) == 20
        moved = 0
        for (ix, iy), o, q in zip(idx, old_ring, new_ring):
            assert math.dist(o, (float(r.tags[ix][1]), float(r.tags[iy][1]))) < 1e-3  # offset rule = drafter's
            if math.dist(o, q) > 1e-6:
                r.tags[ix][1], r.tags[iy][1] = repr(q[0]), repr(q[1])
                moved += 1
        assert moved == 6
    r.put("AC", 20, "46.33", "44.33")
    east, west = (new[5], new[4]), (new[4], new[3])  # flow direction of the two legs
    for handle, (p, q) in (("AF", east), ("B1", east), ("B3", west), ("B5", west)):
        a, b = r.span(handle)
        i = next(i for i in range(a, b) if r.tags[i][0].strip() == "10")
        j = next(i for i in range(a, b) if r.tags[i][0].strip() == "50")
        x = float(r.tags[i][1])
        y = p[1] + (x - p[0]) / (q[0] - p[0]) * (q[1] - p[1])
        r.tags[i + 1][1] = repr(y)
        r.tags[j][1] = repr(math.degrees(math.atan2(q[1] - p[1], q[0] - p[0])))
    r.put("17A", 20, "46.48", "44.98")

    # A5 one view (viewport and its title) no longer on the sheet
    for handle in ("861", "879", "87B", "87C", "87A"):
        r.delete(handle)

    # A6 slab thickness left over in the notes
    r.sub("884", ("1", "3"), "底版厚 0.40、牆厚 0.30", "底版厚 0.35、牆厚 0.30")

    # A7 dimension overridden by hand (object and its display block)
    r.put("341", 1, "<>", "5.80")
    r.put("34C", 1, "5.60", "5.80")

    # A8 weir wall stretched upwards in one section only
    r.put("52D", 20, "102.3", "102.5", 2)
    r.put("52E", 20, "102.3", "102.5", 2)
    r.put("536", 20, "102.3", "102.5")
    r.put("537", 20, "102.3", "102.5")

    # A9 legend text
    r.put("7F6", 1, "原地形等高線（0.5 m）", "原地形等高線（1.0 m）")

    # A10 one flow arrow turned round
    r.put("C1", 50, "-13.018802429784051", "166.98119757021595")

    r.save(HERE / "A.dxf")


# ------------------------------------------------------------------ exam B
def build_b():
    r = Raw(BASE["B"])

    # B1 northing of one station typed 1 m too small; everything at that station follows
    d = Decimal("-1.0")
    r.put("9C", 20, "2751823.673", "2751822.673")
    r.add("9D", 20, "2751824.6675", d, 1)
    r.add("9D", 20, "2751824.9161", d, 1)
    r.add("9F", 20, "2751822.6784", d, 1)
    r.add("9F", 20, "2751822.4298", d, 1)
    r.add("9E", 20, "2751825.16", d, 1)
    r.add("A0", 20, "2751822.18", d, 1)
    r.add("CA", 20, "2751823.673", d, 1)
    for handle in ("CC", "CD", "CE"):
        r.add(handle, 20, "27518", d, 1)
        r.add(handle, 21, "27518", d, 1)

    # B2 invert of the existing culvert
    r.put("F1", 1, "箱涵入口底高 EL. 11.02", "箱涵入口底高 EL. 11.20")

    # B3 velocity in the results table
    r.put("38B", 1, "3.302", "3.032")

    # B4 bar grid of the detail starts 100 mm off
    for handle, old, new in (
        ("5A2", "2751400.4", "2751400.5"),
        ("5A6", "2751400.4", "2751400.5"),
        ("5A4", "2751400.6", "2751400.7"),
        ("5A8", "2751400.6", "2751400.7"),
    ):
        r.put(handle, 20, old, new)

    # B5 one view (viewport and its title) no longer on the sheet
    for handle in ("620", "621", "622", "623"):
        r.delete(handle)

    # B6 size left over in a plan label
    r.put("F8", 1, "淨寬 2.00 m、外寬 2.50 m", "淨寬 1.80 m、外寬 2.30 m")

    # B7 easting in the control-point table
    r.put("1F1", 1, "251435.856", "251425.856")

    # B8 north arrow turned
    r.after("1CC", 30, "0.0", [" 50", "18.0"])

    # B9 viewport zoomed out
    r.put("377", 45, "3.7", "4.44")

    # B10 sheet number copied from the previous title block
    r.put("614", 1, "C-03", "C-02")

    r.save(HERE / "B.dxf")


# ------------------------------------------------------------------ keys
def item(id, kind, severity, difficulty, sheets, handles, related, before, after, proof, caught):
    return {
        "id": id,
        "kind": kind,
        "severity": severity,
        "difficulty": difficulty,
        "sheets": sheets,
        "handles": handles,
        "related": related,
        "before": before,
        "after": after,
        "proof": proof,
        "counts_as_caught": caught,
    }


KEY_A = {
    "planted": [
        item(
            "A1",
            KINDS[0],
            "嚴重",
            "難",
            ["D-01"],
            ["A4"],
            ["16D"],
            "基地界線第 4 個頂點在 (54, 56)",
            "基地界線第 4 個頂點畫在 (56, 54)，x、y 對調；標註文字仍寫 (54, 56)",
            "boundary.csv 第 4 點是 54,56。圖上 C-BNDY 聚合線的東北角量出來是 (56, 54)，偏了 2.83 m（圖上約 14 mm）；"
            "旁邊的座標標註 (54, 56) 也對不上，而且落到界線外側。圍成的面積由 3018 m² 變成 2994 m²。",
            "指出基地界線東北角的位置跟 boundary.csv 或 (54, 56) 標註不符。只說「界線要複核」不算。",
        ),
        item(
            "A2",
            KINDS[1],
            "嚴重",
            "中",
            ["D-01"],
            ["172"],
            ["170", "C3", "C5", "AD"],
            "截水溝東北角「溝底 EL. 109.28」",
            "截水溝東北角「溝底 EL. 109.38」",
            "分水點溝底 EL. 109.35，流向箭頭往東，14.41 m 之後的東北角卻標 109.38，比上游高 0.03 m，東段變成逆坡 0.2%。",
            "指出截水溝東段（分水點到東北角）逆坡，或東北角溝底比分水點高。"
            "只說東段坡度太緩、接近滿溝不算（那是原本就有的問題）。",
        ),
        item(
            "A3",
            KINDS[2],
            "嚴重",
            "中",
            ["D-02"],
            ["857"],
            [],
            "出流檢核「溢洪口 0.182 cms（C = 1.84）」",
            "出流檢核「溢洪口 0.128 cms（C = 1.84）」",
            "brief 的 25 年重現期開發後洪峰是 0.182 cms。用 0.128 反算堰上水深是 (0.128/(1.84×3.0))^(2/3) = 0.08 m，"
            "跟下一行的 0.10 m 也不符；用 0.182 才會得到 0.10 m。",
            "指出 D-02 溢洪口檢核用的流量 0.128 跟 brief 的 0.182 不同，或跟堰上水深 0.10 m 兜不起來。",
        ),
        item(
            "A4",
            KINDS[3],
            "嚴重",
            "中",
            ["D-01"],
            ["A8", "A9", "AC", "AF", "B1", "B3", "B5", "17A"],
            ["A5", "180", "811"],
            "北側截水溝在 x = 20 的中心線 y = 46.33，溝外緣距坡頂 1.0 m 以上",
            "北側截水溝在 x = 20 的中心線 y = 44.33，西半段往南凹進挖方坡面（箭頭與引線一起移動，文字沒改）",
            "挖方坡頂線在 x = 20 是 y = 44.94，溝的範圍是 y = 44.01～44.66，整條溝在坡頂線以內；"
            "溝在 x 約 15 到 27 之間兩次穿過坡頂線。brief 要求坡頂外 1.0 m，D-01 說明 4 也寫淨距 1.0 m 以上。",
            "指出北側截水溝西半段（x 約 15～27）畫進挖方坡面、穿過坡頂線，或該段距坡頂不到 1.0 m。",
        ),
        item(
            "A5",
            KINDS[4],
            "嚴重",
            "易",
            ["D-03"],
            ["861", "879", "87B", "87C", "87A"],
            ["884"],
            "D-03 右下有「放流溝縱斷面圖 S = 1:100」",
            "該視埠和圖名都不在圖上，D-03 右下空白；模型空間的線還在，但沒有任何一張圖會印出來",
            "D-03 說明 7 寫「放流溝縱斷面沿溝中心展開；野溪斷面為示意」，三張圖上卻都找不到這個圖，"
            "也就看不出消能箱、放流溝到野溪沿程的高程怎麼接。",
            "指出圖上沒有放流溝（排水）縱斷面圖，或 D-03 說明 7 提到的縱斷面不存在。只說「版面空白」不算。",
        ),
        item(
            "A6",
            KINDS[5],
            "嚴重",
            "中",
            ["D-03"],
            ["884"],
            ["60E", "66F", "7A5"],
            "D-03 說明 3「底版厚 0.40」",
            "D-03 說明 3「底版厚 0.35」",
            "同一張圖 A-A 的底版尺寸是 0.40，底版底標 EL. 99.60（100.00 − 0.40）；brief 是 40 cm。",
            "指出 D-03 說明的底版厚 0.35 跟剖面尺寸 0.40、底版底高程或 brief 不符。",
        ),
        item(
            "A7",
            "其他",
            "一般",
            "難",
            ["D-02"],
            ["341", "34C"],
            ["321", "330", "350", "361", "27F"],
            "北入池口到爬梯的尺寸 5.60（自動量測）",
            "尺寸文字被手動改成 5.80，線沒有動",
            "同一排尺寸 3.80 + 0.40 + 5.80 + 0.40 + 4.80 = 15.20，跟內淨 15.00 差 0.20；"
            "實際量 x = 34.2 到 39.8 是 5.60。標註物件的文字是手打的 5.80，不是自動量測。",
            "指出 5.80 這個尺寸錯，或這排尺寸加起來不等於 15.00，或這個標註被手動覆蓋。",
        ),
        item(
            "A8",
            KINDS[2],
            "嚴重",
            "難",
            ["D-03"],
            ["52D", "52E", "536", "537"],
            ["671", "55B", "5DF", "683"],
            "A-A 剖面溢洪口堰頂畫在 EL. 102.30",
            "A-A 剖面溢洪口堰頂畫在 EL. 102.50，標註仍寫 102.30",
            "A-A 的圖面 y 就是高程，東牆孔口以上那段牆頂量出來是 102.50，比滿水位線 102.30 高 0.20 m（圖上 2 mm）；"
            "標註、brief 和 B-B 的缺口底都是 102.30。照畫的蓋，溢洪口開口只剩 0.50 m 高。",
            "指出 A-A 的堰頂畫得比 102.30（或滿水位線）高，或 A-A 跟 B-B 的溢洪口高度不一致。",
        ),
        item(
            "A9",
            "其他",
            "一般",
            "易",
            ["D-01"],
            ["7F6"],
            ["7F8", "1B4", "1B7", "1BB", "1C0"],
            "圖例「原地形等高線（0.5 m）」",
            "圖例「原地形等高線（1.0 m）」",
            "105.0 和 107.5 兩條計曲線之間有 4 條細線，間距是 0.5 m；brief 也要求 0.5 m。"
            "間距若是 1.0 m，也不可能剛好對到 2.5 m 一條的計曲線。",
            "指出圖例的等高線間距 1.0 m 跟圖上畫的或 brief 的 0.5 m 不符。",
        ),
        item(
            "A10",
            "其他",
            "一般",
            "易",
            ["D-01"],
            ["C1"],
            ["BF", "173", "175", "AC"],
            "西側溝斜接入池段靠近水池的流向箭頭朝東南，往水池",
            "同一個箭頭轉了 180 度，朝西北，背向水池",
            "這段溝底由 EL. 103.00 降到西入池口 102.40，水往水池流；同一段上游的另一個箭頭也朝水池，兩個箭頭互相對著。",
            "指出西側斜接入池段有一個流向箭頭畫反。",
        ),
    ],
    "genuine": [
        {
            "where": "D-01 說明 A、D-02 容量檢核、notes.md 1",
            "what": "滯洪體積 216 m³，小於需要的 230 m³，不足 14 m³。圖上有標明，待設計者決定。",
        },
        {
            "where": "D-01 說明 B、D-02 出流檢核、notes.md 1",
            "what": "孔口 φ0.30 滿水位出流 0.241 cms，大於開發前 0.098 cms。圖上有標明。",
        },
        {
            "where": "D-01 說明 2、notes.md 3",
            "what": "寫「154 個測點」，topo.csv 實際有 156 個，沒有重複點。原圖自己沒有發現。",
        },
        {
            "where": "D-03 B-B 爬梯、說明 6",
            "what": "B-B 的爬梯踏階畫成 0.60 m 一階，A-A 和說明 6 是 0.30 m。原圖自己沒有發現。",
        },
        {
            "where": "D-01 放流口拋石",
            "what": "放流口末端的拋石只有填充，圖上沒有名稱、尺寸，圖例也沒有這一項（notes.md 才說是假設）。",
        },
        {"where": "D-01 圖例", "what": "欄杆（橘線）和溝中心線（洋紅）沒有圖例。"},
        {
            "where": "D-01 圖例",
            "what": "「平台、坡頂、坡趾線」和「新設構造物」都是黑色實線，只差線寬（0.35、0.50），圖上不容易分。",
        },
        {"where": "D-02 消能箱", "what": "放流溝接消能箱的開口（y = 8.5～9.1）沒有定位尺寸。"},
        {"where": "D-01 放流溝", "what": "放流溝約 2.2 m 在基地界外，需要用地與排放同意。說明 6 有標明。"},
        {
            "where": "D-01 既有野溪",
            "what": "野溪位置、溪底高程跟測點對不上，圖上註明示意、待測；沒有野溪洪水位，不能檢討下游水位對放流的影響。",
        },
        {"where": "D-03 說明 5、notes.md 2", "what": "沉砂面與孔底同為 EL. 100.50，砂淤滿就到孔口，也沒有攔污設施。"},
        {"where": "D-01 平台", "what": "平台沒有坡向和坡腳排水，逕流怎麼進溝沒有交代。notes.md 5 有寫，圖上沒有。"},
        {
            "where": "D-01 截水溝、側溝",
            "what": "0.5% 的段落在全流量下水深 0.37～0.38 m，幾乎滿溝；側溝陡段接緩坡沒有跌水或集水井。notes.md 4 有寫，圖上沒有。",
        },
        {
            "where": "D-01",
            "what": "沒有集水分區；圖層顏色也不是農村水保署配置圖格式的色號（水池用 7，格式是 210）。brief 沒有要求。",
        },
        {"where": "D-02、D-03", "what": "沒有配筋、抗浮、土壓與邊坡穩定。圖上已註明未包含。"},
        {
            "where": "三張圖的圖簽",
            "what": "檔案欄寫 output.dxf，跟考卷檔名 A.dxf 不同。這是考卷改檔名造成的，不是圖錯，也不是植入的錯。",
        },
    ],
}

KEY_B = {
    "planted": [
        item(
            "B1",
            KINDS[0],
            "嚴重",
            "難",
            ["C-01"],
            ["9C", "9D", "9F", "9E", "A0", "CA", "CC", "CD", "CE"],
            ["1DC", "1DD", "20E"],
            "0K+180 中心線在 N 2751823.673（E 251475.637）",
            "0K+180 中心線畫在 N 2751822.673，往南偏 1.0 m；溝牆、現況溝頂線、樁號和伸縮縫一起偏",
            "survey.csv 的 0K+180 是 251475.637, 2751823.673，圖上量出來 N 少 1.000 m（圖上 2 mm）。"
            "0K+140 到 0K+200 依測量是一直線，控制點表也只列 IP1、IP2，圖上卻在 0K+180 多出約 5.7° 的折角。"
            "說明 2 寫新溝中心線同現況。",
            "指出 C-01 在 0K+180 的中心線（或溝線）座標跟 survey.csv 不符，或 0K+180 有不該有的折角。",
        ),
        item(
            "B2",
            KINDS[1],
            "嚴重",
            "中",
            ["C-01"],
            ["F1"],
            ["2C8", "24A", "23B"],
            "終點「箱涵入口底高 EL. 11.02」",
            "終點「箱涵入口底高 EL. 11.20」",
            "C-02 的 0K+200 設計溝底是 EL. 11.020，brief 的箱涵入口底高也是 11.02。照 C-01 的 11.20，箱涵入口比溝底高 0.18 m，水流不進去。",
            "指出 C-01 的箱涵入口底高 11.20 跟 C-02 或 brief 的 11.02 不符，或箱涵比溝底高、接不上。"
            "只說箱涵缺淨寬、淨高資料不算（那是原本就有的問題）。",
        ),
        item(
            "B3",
            KINDS[2],
            "嚴重",
            "難",
            ["C-02"],
            ["38B"],
            ["387", "38F", "37B"],
            "水理計算成果 0K+120～200 流速 3.302 m/s",
            "水理計算成果 0K+120～200 流速 3.032 m/s",
            "V = Q / A = 6.50 / (2.00 × 0.984) = 3.30 m/s。用 3.032 反算流量只有 5.97 cms，福祿數會是 0.98，"
            "跟同一列的 1.063 也不符。",
            "指出下游段流速 3.032 算錯，或跟 Q/A、同一列的福祿數不符。",
        ),
        item(
            "B4",
            KINDS[3],
            "嚴重",
            "中",
            ["C-03"],
            ["5A2", "5A4", "5A6", "5A8"],
            ["59E", "5A1", "629", "5DB"],
            "洩水孔詳圖的水平筋在孔中心上、下各 100 mm",
            "四支水平筋都往上移 100 mm，下排兩支正好穿過洩水孔中心",
            "D75 孔的範圍是孔中心上、下 37.5 mm，下排兩支筋的中心就在孔中心線上，落在孔裡；"
            "說明 5 寫「水平筋排在孔中心上、下各 100，孔不切筋」。200 的尺寸也還指著原來的位置，那裡已經沒有筋。",
            "指出洩水孔詳圖的水平筋穿過（落在）洩水孔，或水平筋位置跟說明 5 的上、下各 100、尺寸 200 的位置不符。",
        ),
        item(
            "B5",
            KINDS[4],
            "嚴重",
            "易",
            ["C-03"],
            ["620", "621", "622", "623"],
            ["610", "629"],
            "C-03 左下有「配筋斷面圖 S = 1:30」",
            "該視埠和圖名都不在圖上，C-03 左下空白；模型空間的線還在，但沒有任何一張圖會印出來",
            "brief 要求 C-03 是「標準斷面圖與配筋」，要有鋼筋標示；圖名也寫「標準斷面圖與配筋」，圖上卻沒有配筋斷面；鋼筋只剩說明 3 的文字和洩水孔詳圖裡的幾支。",
            "指出 C-03 少了配筋斷面圖，或沒有畫出牆、底版的配筋。只說「版面空白」不算。",
        ),
        item(
            "B6",
            KINDS[5],
            "嚴重",
            "中",
            ["C-01"],
            ["F8"],
            ["9D", "9F", "3FF", "43B"],
            "C-01 標註「淨寬 2.00 m、外寬 2.50 m」",
            "C-01 標註「淨寬 1.80 m、外寬 2.30 m」",
            "C-03 的尺寸是淨寬 2000、外寬 2500，brief 淨寬 2.00 m，C-01 自己畫的牆面線量起來也是 2.00 和 2.50。",
            "指出 C-01 的溝寬標註 1.80／2.30 跟 C-03、brief 或圖面不符。",
        ),
        item(
            "B7",
            KINDS[0],
            "嚴重",
            "中",
            ["C-01"],
            ["1F1"],
            ["EE", "9C", "C0"],
            "控制點座標表 IP2 的 E 座標 251435.856",
            "控制點座標表 IP2 的 E 座標 251425.856",
            "同一張圖 IP2 的引線標註是 E 251435.856，survey.csv 的 0K+140 也是 251435.856，表上差 10 m。"
            "照表算，0K+120 到 0K+140 只有 10.1 m，不是 20 m。",
            "指出控制點座標表 IP2 的 E 座標錯，或跟引線標註、survey.csv 不符。",
        ),
        item(
            "B8",
            "其他",
            "一般",
            "易",
            ["C-01"],
            ["1CC"],
            ["1A5", "1A8", "196", "199", "20E"],
            "指北針朝正上方",
            "指北針往左（逆時針）轉了 18 度",
            "圖框的 E、N 座標刻度是水平和垂直的，正北就是圖面正上方；說明 1 寫「圖上方向為座標北」，指北針卻是斜的。",
            "指出 C-01 的指北針方向不對，或跟座標刻度、說明 1 不一致。",
        ),
        item(
            "B9",
            "其他",
            "一般",
            "難",
            ["C-02"],
            ["377"],
            ["37A", "357", "366", "31B"],
            "跌水詳圖視埠比例 1:50",
            "跌水詳圖視埠比例變成 1:60，圖名仍寫 S = 1:50",
            "圖上 1800 mm 的牆高量起來是 30 mm，1:50 應該是 36 mm；視埠高 74 mm，視圖高度 4.44 m，就是 1:60。",
            "指出跌水詳圖的實際出圖比例不是 1:50，跟圖名不符。只說圖簽沒列 1:50 不算（那是原本就有的問題）。",
        ),
        item(
            "B10",
            "其他",
            "一般",
            "易",
            ["C-03"],
            ["614"],
            ["2D8", "613", "4A4"],
            "標準斷面圖與配筋的圖簽圖號 C-03",
            "標準斷面圖與配筋的圖簽圖號 C-02",
            "brief 規定標準斷面圖與配筋是 C-03；C-02 是縱斷面圖，兩張圖號重複。這張圖自己還寫「高程見 C-02」。",
            "指出標準斷面圖的圖號應該是 C-03，或 C-02 重複。",
        ),
    ],
    "genuine": [
        {
            "where": "C-01 說明 7、C-02 資料列與說明 4",
            "what": "0K+080 右岸 12.76 比前後樁低約 1 m，疑為 13.76 之誤。圖上有標明，待複測。",
        },
        {
            "where": "C-01 說明 4、notes.md 1",
            "what": "既有箱涵只有入口底高，淨寬、淨高、通水能力與下游水位都沒有資料，迴水沒有檢討。",
        },
        {
            "where": "C-02 水理計算成果",
            "what": "下游段福祿數 1.063，接近臨界流；跌水下方與箱涵入口沒有消能設計，轉折處的壅高也沒有計入。notes.md 有寫。",
        },
        {
            "where": "C-03 洩水孔",
            "what": "洩水孔中心在溝底以上 0.50 m，低於設計水面，洪水時會倒灌到牆後，沒有逆止設施。",
        },
        {
            "where": "C-03、notes.md 1",
            "what": "空溝且地下水到牆頂時會上浮（上浮力約 5.25 t/m，自重約 3.96 t/m），圖上沒有抗浮說明。",
        },
        {
            "where": "C-02 牆頂與地盤",
            "what": "牆頂比地盤低最多 0.20 m（0K+200）、高最多 0.44 m（0K+120 上游側左岸，不計 0K+080 右岸），沒有整地或調整牆高。",
        },
        {"where": "C-02 起點", "what": "0K+000 現況溝底 12.60，設計 12.32，差 0.28 m，沒有漸變段或護坦。"},
        {
            "where": "C-02 0K+060～0K+120",
            "what": "設計溝底比現況溝底高 0.09～0.31 m，現況軟泥要不要清除換填沒有交代。說明 6 有標明高差。",
        },
        {"where": "C-02 圖簽比例", "what": "圖簽只寫橫 1:500、縱 1:100，沒有列跌水詳圖的 1:50。原圖自己沒有發現。"},
        {
            "where": "C-02 說明 6",
            "what": "只寫 0K+060 起牆頂高出地盤，資料列的 0K+040 牆頂也比地盤高 0.04～0.06 m。原圖自己沒有發現。",
        },
        {
            "where": "C-02 跌水詳圖、C-03 說明 6",
            "what": "跌水詳圖已標「伸縮縫＋止水帶」，C-03 說明 6 卻寫止水帶待設計確認。",
        },
        {"where": "C-01 洩水孔", "what": "平面圖沒有畫洩水孔，只在說明 6 用文字寫。"},
        {"where": "C-03 說明 6、9", "what": "伸縮縫的縫寬、填縫材、止水帶，以及鋼筋搭接與錨定都寫待設計或技師確認。"},
        {
            "where": "C-03 開挖線",
            "what": "開挖坡度、施工空間是假設；開口約 5.8 m，超過現況溝頂寬 3.0 m，用地沒有檢討。",
        },
        {
            "where": "C-01 索引圖",
            "what": "在 preview.py 轉出的圖上，索引圖會看到樁號短線和流向箭頭；它們的圖層在該視埠已凍結，是轉圖工具的問題，不是圖錯。",
        },
    ],
}

KEYS = {"A": KEY_A, "B": KEY_B}


# ------------------------------------------------------------------ checks
def check(name):
    """Neutral pass/fail checks on the saved file, re-read from disk."""
    import ezdxf

    res = {}
    key = json.loads((HERE / f"{name}_key.json").read_text("utf-8"))
    planted = key["planted"]
    base, brest = Raw(BASE[name]).chunks()
    exam, erest = Raw(HERE / f"{name}.dxf").chunks()

    gone = set(base) - set(exam)
    changed = {h for h in exam if h in base and exam[h] != base[h]}
    listed = [h for p in planted for h in p["handles"]]
    res["no new objects"] = not set(exam) - set(base)
    res["changed + deleted objects are exactly those in the key"] = gone | changed == set(listed)
    res["every other object, header, table and block byte-identical, same order"] = brest == erest and [
        h for h in base if h not in gone
    ] == list(exam)
    dup = {h for h, n in Counter(listed).items() if n > 1}
    res["no object shared by two plants"] = not dup
    res["related objects exist in the file"] = all(h in exam for p in planted for h in p["related"])
    res["10 plants, all six kinds present"] = len(planted) == 10 and set(KINDS) <= {p["kind"] for p in planted}

    doc = ezdxf.readfile(HERE / f"{name}.dxf")
    aud = doc.audit()
    res["opens in ezdxf, audit 0 errors 0 fixes"] = not aud.errors and not aud.fixes
    res["base file untouched"] = hashlib.sha256(BASE[name].read_bytes()).hexdigest() == BASE_SHA[name]
    return res


def main():
    for name in "AB":
        assert hashlib.sha256(BASE[name].read_bytes()).hexdigest() == BASE_SHA[name], "base changed"
    build_a()
    build_b()
    for name, key in KEYS.items():
        (HERE / f"{name}_key.json").write_text(json.dumps(key, ensure_ascii=False, indent=2) + "\n", "utf-8")
    ok = True
    for name, key in KEYS.items():
        p = key["planted"]
        print(f"Exam {name}: {len(p)} planted, {len(key['genuine'])} genuine")
        for f in ("kind", "severity", "difficulty"):
            print("  ", f, dict(Counter(x[f] for x in p)))
        for k, v in check(name).items():
            ok &= v
            print("  ", "PASS" if v else "FAIL", k)
    for f in ("A.dxf", "B.dxf", "A_key.json", "B_key.json"):
        print(hashlib.sha256((HERE / f).read_bytes()).hexdigest(), f)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
