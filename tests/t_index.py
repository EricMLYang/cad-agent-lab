"""大圖改一次，索引只換改過的那幾列（index.patch）。結果要跟整份重建一模一樣，不然後面讀到的就是錯的；做不到的要說做不到，不能硬換。"""

import json, os, random, shutil, sqlite3, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from collections import defaultdict
from pathlib import Path

R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp()).resolve()
os.environ["CAD_CACHE"] = str(T / "快取")
sys.path.insert(0, str(R / "tools"))
import dxf_diff, graft, index, vault
from records import Dxf

r = []


def say(ok, name, more=""):
    r.append(bool(ok))
    print("OK " if ok else "錯 ", name, more if not ok else "")


def dump(p):
    """索引裡的每一列、每一條線、單位和圖框。第幾列不算，那只在一份索引裡有意義。"""
    c = sqlite3.connect(index.CACHE / index.noted(p)["db"])
    c.row_factory = sqlite3.Row
    seg = c.execute("select v from big where k = 'seg'").fetchone()[0]
    first, G = {}, defaultdict(list)
    for q in map(dict, c.execute("select * from obj order by id")):
        k = q["ref"], q["handle"]
        a, i, up = q.pop("a"), q.pop("id"), q.pop("parent")
        up = up and up - first.setdefault(k, i) if up else first.setdefault(k, i) and None
        G[k].append((up, seg[a * 32 : (a + q["n"]) * 32], q))
    M = {k: json.dumps(json.loads(v), sort_keys=True) for k, v in c.execute("select k, v from meta") if k != "seconds"}
    c.close()
    return dict(G), {k: sorted(v) for k, v in M.items()}  # 圖層統計的順序會跟著列的順序變


def change(p, do):
    """用真的改圖流程改一次，回傳（前一版, 後一版, 比對的結果）。"""
    a = Dxf.open(p)
    vault.write(p, a.data)
    index.Index.open(p)
    doc = vault.parse(a.sealed())
    do(doc.modelspace())
    n = graft.save(a, doc)
    vault.write(p, n)
    return a, (b := Dxf(n)), dxf_diff.compare(a, b)


def shake(m):
    """隨便挑三個：字換長短，其他的移一下。"""
    for e in random.sample(list(m), 3):
        t = e.dxftype()
        if t == "TEXT":
            e.dxf.text = random.choice([e.dxf.text.replace("2", "3"), e.dxf.text + "1", "甲"])
        elif t == "MTEXT":
            e.text = e.text.replace("1", "7") + random.choice(["", "x"])
        elif hasattr(e, "translate"):
            e.translate(0.5, 0.25, 0)


random.seed(20261230)
bad = []
for c in ("01_house/opus56", "02_channel/opus56_r2", "04_site_drainage/opus56"):
    for i in range(3):
        d = T / f"{c[:2]}_{i}"
        d.mkdir()
        [shutil.copy(x, d) for x in (R / "cases" / c).glob("base*.d*")]
        p = d / "圖.dxf"
        shutil.copy(R / "cases" / c / "output.dxf", p)
        A = change(p, shake)
        if not index.patch(p, *A):
            bad.append((c, i, "沒有換成"))
            continue
        x = dump(p)
        index.Index.open(p, fresh=True)
        [f.unlink() for f in index.CACHE.glob("*.db")]
        index.Index.open(p, fresh=True)
        y = dump(p)
        if x != y:
            bad.append(
                (
                    c,
                    i,
                    [k for k in x[0].keys() | y[0].keys() if x[0].get(k) != y[0].get(k)][:3],
                    [k for k in y[1] if x[1].get(k) != y[1][k]],
                )
            )
say(not bad, "三套圖各隨機改三次：只換幾列，跟整份重建一模一樣", bad)

p = T / "加" / "圖.dxf"
p.parent.mkdir()
shutil.copy(R / "cases/01_house/opus56/output.dxf", p)
A = change(p, lambda m: m.add_line((0, 0), (1, 1)))
say(not index.patch(p, *A), "有加東西的，說做不到，照舊整份重建")
A = change(p, lambda m: [e.set_dxf_attrib("text", e.dxf.text + "改") for e in m.query("TEXT")[:1]])
p.write_bytes(p.read_bytes() + b"")
[f.unlink() for f in index.CACHE.glob("*.db")]
say(not index.patch(p, *A), "改之前的索引已經不在，也說做不到")

print(f"{sum(r)}/{len(r)}")
sys.exit(sum(r) != len(r))
