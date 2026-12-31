"""以前真的漏過的錯（docs/錯誤清單.md），不是我們埋的。拿當時那張圖，什麼都不準備，看審圖頁自己會不會講。
講法有三種：出成一題、寫明「沒有算」、說少了哪張圖。只要有講，看的人就不會以為查過了。"""

import shutil, sys, tempfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))

MISS = {  # 圖: {清單第幾列: (漏掉什麼, 要在哪裡看到, 要看到的字)}
    "02_channel/opus56": {
        12: ("洩水孔比設計水位低會倒灌", "沒算", ["沒算到：", "洩水孔的高度"]),
        13: ("空溝會不會浮起來", "題目", ["會不會浮起來"]),
        14: ("新溝底比現況溝底高", "題目", ["新溝底比現況高"]),
        15: ("起點的溝底差 28 cm", "題目", ["溝底往下掉 28 cm"]),
    },
    "03_detention/opus56": {
        3: ("溝頂比旁邊的地面高", "沒算", ["沒算到：溝裝不裝得下", "排水溝的縱斷面", "排水路縱斷面圖"]),
        4: ("平台的雨水沒有交代", "題目", ["平台自己的雨水"]),
        5: ("淤砂面跟孔底同高，又沒有攔污", "題目", ["剛好到孔口底", "塞住"]),
        6: ("緩坡段幾乎滿溝", "沒算", ["沒算到：溝裝不裝得下"]),
        7: ("沒有集水分區", "題目", ["沒有集水分區"]),
    },
}


def page(case):
    import review_page as rp

    with tempfile.TemporaryDirectory() as t:
        shutil.copy(R / "cases" / case / "output.dxf", Path(t, "圖.dxf"))
        d = rp.make(Path(t, "圖.dxf"))[1]
    return {
        "題目": "\n".join([q["q"] for q in d["items"]] + [f for q in d["items"] for f in q.get("facts", [])]),
        "沒算": "\n".join([*d["look"], *(s for ok, s in d["checks"] if not ok)]),
    }


if __name__ == "__main__":
    r = []
    with ProcessPoolExecutor(2) as X:
        for (case, L), P in zip(MISS.items(), X.map(page, MISS)):
            for n, (what, where, words) in L.items():
                r.append(all(w in P[where] for w in words))
                print("OK " if r[-1] else "錯 ", f"第 {n} 列　{what}：{'會出題' if where == '題目' else '會說沒有算'}")
    print(f"{sum(r)}/{len(r)}")
    sys.exit(not all(r))
