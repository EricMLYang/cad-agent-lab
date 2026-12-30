"""審查紀錄讀成一條一條：PDF、Word、ODT、Excel、文字檔，各種編號都要讀得到；時間、地點、出席、頁碼不能當成意見。
裡面的人名、工程都是編的。"""

import contextlib, os, sys, tempfile, zipfile
import tidy  # noqa: F401  暫存的東西跑完自己收
from html import escape
from pathlib import Path

T = Path(tempfile.mkdtemp(prefix="minutes_"))
os.environ["CAD_CACHE"] = str(T / "cache")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import minutes
from records import Bad

good = n = 0


def t(name, ok, more=""):
    global good, n
    n, good = n + 1, good + bool(ok)
    if not ok:
        print("錯 ", name, str(more)[:700])


def text(name, s, code="utf-8"):
    f = T / name
    f.write_bytes(s.encode(code))
    return f


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def docx(name, L, table=()):
    """L 是 (字, 第幾層編號或 None)。編號用 Word 自己的，字裡面看不到。"""
    fmt = [("taiwaneseCountingThousand", "%1、"), ("taiwaneseCountingThousand", "(%2)"), ("decimal", "%3.")]
    num = "".join(f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{a}"/><w:lvlText w:val="{b}"/></w:lvl>' for i, (a, b) in enumerate(fmt))  # fmt: skip
    p = lambda x, k: f'<w:p><w:pPr>{"" if k is None else f"""<w:numPr><w:ilvl w:val="{k}"/><w:numId w:val="1"/></w:numPr>"""}</w:pPr><w:r><w:t>{escape(x)}</w:t></w:r></w:p>'  # fmt: skip
    rows = "".join("<w:tr>" + "".join(f"<w:tc>{p(c, None)}</w:tc>" for c in r) + "</w:tr>" for r in table)
    body = "".join(p(*x) for x in L) + (f"<w:tbl>{rows}</w:tbl>" if table else "")
    with zipfile.ZipFile(T / name, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{body}</w:body></w:document>")
        z.writestr("word/numbering.xml", f'<w:numbering {W}><w:abstractNum w:abstractNumId="0">{num}</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>')  # fmt: skip
    return T / name


def odt(name, who):
    """who 是 [(誰, [意見])]，用 LibreOffice 的自動編號。"""
    N = 'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"'
    li = lambda s: f"<text:list-item>{s}</text:list-item>"
    p = lambda s: f"<text:p>{escape(s)}</text:p>"
    L = "".join(li(p(a) + "<text:list>" + "".join(li(p(x)) for x in b) + "</text:list>") for a, b in who)
    x = (
        f'<office:document-content {N}><office:automatic-styles><text:list-style style:name="L1">'
        '<text:list-level-style-number text:level="1" style:num-prefix="(" style:num-suffix=")" style:num-format="一, 二, 三, ..."/>'
        '<text:list-level-style-number text:level="2" style:num-suffix="." style:num-format="1"/></text:list-style></office:automatic-styles>'
        f'<office:body><office:text><text:p>一、時間：某日上午</text:p><text:p>二、審查意見：</text:p><text:list text:style-name="L1">{L}</text:list></office:text></office:body></office:document-content>'
    )
    with zipfile.ZipFile(T / name, "w") as z:
        z.writestr("content.xml", x)
    return T / name


see = lambda M: [(q["who"], q["no"], q["say"]) for q in M["items"]]

# ---- 機關的會議紀錄 ----
A = """「甲社區排水改善工程」細部設計審查會議紀錄
一、時間：115 年 5 月 6 日上午 10 時
二、地點：某局 3 樓會議室
三、主持人：林科長            記錄：陳技士
四、出（列）席單位人員：如簽到簿
五、審查意見：
（一）王委員大明：
１．圖號 A-12 縱斷面圖，請補充既有溝底高程，並確認與下游
    銜接處有沒有逆坡。
2.本案集水井共 1
  2 座，請統一編號：
 (1) 平面圖與縱斷面圖不一致。
 (2) 詳圖漏列 MH-3。
3、護岸高 1.5 公尺以上者，請補充穩定分析。
（二）水利工程科：本科無意見。
（三）李技正小華：預算書之單價偏高，請重新訪價。
                    1/2
六、結論：請設計單位依各委員意見逐項修正並列表回復，並於 115 年 5 月 20 日前提送修正後書圖。
七、散會：上午 11 時 30 分
"""
M = minutes.read(text("紀錄.txt", A))
t("一般的紀錄：5 條、誰講的都對", [x[:2] for x in see(M)] == [("王委員大明", "1"), ("王委員大明", "2"), ("王委員大明", "3"), ("水利工程科", ""), ("李技正小華", "")], see(M))  # fmt: skip
t("折行的接回來，全形數字也認得", M["items"][0]["say"] == "圖號 A-12 縱斷面圖，請補充既有溝底高程，並確認與下游銜接處有沒有逆坡。", M["items"][0])  # fmt: skip
t("裡面的 (1)(2) 跟著那一條", M["items"][1]["say"].count("\n") == 2 and "MH-3" in M["items"][1]["say"], M["items"][1])
t("無意見的認得，有意見的不會認錯", [q["nil"] for q in M["items"]] == [False, False, False, True, False], M["items"])
t("工程名稱和期限讀得到", M["jobs"] == ["甲社區排水改善工程"] and "115 年 5 月 20 日前" in M["due"][0], (M["jobs"], M["due"]))  # fmt: skip
t("時間、地點、主持人、出席、頁碼、散會不是意見", not any(w in q["say"] for q in M["items"] for w in ("會議室", "簽到", "1/2", "11 時")), see(M))  # fmt: skip
t("Big5 存的一樣", see(minutes.read(text("紀錄big5.txt", A, "cp950"))) == see(M))

# ---- 好幾個工程、好幾種寫法 ----
B = """陸、報告議題與意見：
一、王委員
案由一、甲溪水環境改善計畫（第二期）
 1. 請說明前期成果。
案由二、乙溪水環境改善計畫
 1. 圖 LA-01 請標示樹種。
 2. 無其他意見。
二、李委員
案由一、甲溪水環境改善計畫(第二期)
 1.固床工過密，請再考量。
案由二、乙溪水環境改善計畫
 1. 建議增加告示牌。
三、主席結論：請依委員意見修正。
"""
M = minutes.read(text("兩案.txt", B))
t("同一個案由算同一個工程", len(M["jobs"]) == 2 and [q["job"] for q in M["items"]] == [0, 1, 1, 0, 1], M)
t("主席結論是結論，不是意見", [q["say"] for q in M["end"]] == ["請依委員意見修正。"] and len(M["items"]) == 5, M["end"])
C = "審查意見\n王委員大明：①請補充護岸剖面圖。②圖 A-05 比例請修正。\n李委員：1.請補充抗浮計算。2.人孔蓋請改用防滑型。3.無。\n"
M = minutes.read(text("一段.txt", C))
t("一段裡面自己編 1. 2. 3. 的拆開", [x[:2] for x in see(M)][-3:] == [("李委員", "1"), ("李委員", "2"), ("李委員", "3")], see(M))  # fmt: skip
D = "王技師：圖 A-12 請補尺寸\n還有 A-13 的比例不對\n說明第 3 條請刪掉\n"
t("沒有編號，一行就是一條", len(see(minutes.read(text("訊息.txt", D)))) == 3, see(minutes.read(T / "訊息.txt")))
E = "四、審查意見：\n(一) 圖說部分：\n1. 圖 A-02 請加指北。\n2. 圖例不全。\n(二) 計算書部分：\n1. 請補充流量計算。\n"
M = minutes.read(text("分類.txt", E))
t("「圖說部分」是小標，不是一條意見", see(M) == [("圖說部分", "1", "圖 A-02 請加指北。"), ("圖說部分", "2", "圖例不全。"), ("計算書部分", "1", "請補充流量計算。")], see(M))  # fmt: skip

# ---- Word 和 ODT 的自動編號 ----
f = docx(
    "紀錄（綉）.docx",
    [("乙社區排水工程審查會議紀錄", None), ("時間：某日", 0), ("審查意見：", 0), ("王委員：", 1), ("圖 D-01 請標示坐標。", 2), ("請補充抗浮計算。", 2), ("李委員：", 1), ("同意本次修正。", 2), ("結論：請依意見修正。", 0)],
)  # fmt: skip
M = minutes.read(f)
t("Word 自動編號的也讀得到", [x[:2] for x in see(M)] == [("王委員", "1"), ("王委員", "2"), ("李委員", "1")] and len(M["end"]) == 1, (see(M), M["end"]))  # fmt: skip
M = minutes.read(
    odt("紀錄.odt", [("王委員：", ["圖 D-01 請標示坐標。", "請補充抗浮計算。"]), ("水利科：", ["無意見。"])])
)
t("ODT 自動編號的也讀得到", [x[:2] for x in see(M)] == [("王委員", "1"), ("王委員", "2"), ("水利科", "1")], see(M))

# ---- 表格 ----
rows = [("項次", "審查意見", "辦理情形", "圖號"), ("王委員大明", "", "", ""), ("1", "請補充剖面圖。", "已補充。", "D-02"), ("李委員", "", "", ""), ("1", "管徑不符。", "", "")]  # fmt: skip
M = minutes.read(docx("回覆表.docx", [("回覆對照表", None)], rows))
t("寫好的回覆表：誰、意見、回覆、圖號都在", [(q["who"], q["no"], q["reply"], q["sheet"]) for q in M["replies"]] == [("王委員大明", "1", "已補充。", "D-02"), ("李委員", "1", "", "")] and not M["items"], M)  # fmt: skip
M = minutes.read(docx("空表.docx", [("意見表", None)], [r[:3] if r[0] != "1" else (r[0], r[1], "") for r in rows]))
t("還沒有人回的表：就是要回的意見", len(M["items"]) == 2 and not M["replies"], M)
f = text("意見.csv", "項次,審查單位,審查意見\r\n1,水利科,圖 D-03 比例請修正\r\n2,工務科,無意見\r\n", "cp950")
M = minutes.read(f)
t(
    "Excel 存的 CSV（Big5）",
    [(q["who"], q["nil"]) for q in M["items"]] == [("水利科", False), ("工務科", True)],
    M["items"],
)
with zipfile.ZipFile(T / "意見.xlsx", "w") as z:
    c = lambda r, k, x: f'<c r="{"ABC"[k]}{r}" t="inlineStr"><is><t>{x}</t></is></c>'
    L = [("編號", "審查意見", "處理情形"), ("1", "圖 D-01 請加指北", "已加註"), ("2", "圖例不全", "已補充")]
    z.writestr("xl/worksheets/sheet1.xml", "<worksheet><sheetData>" + "".join(f'<row r="{i}">' + "".join(c(i, k, x) for k, x in enumerate(r)) + "</row>" for i, r in enumerate(L, 1)) + "</sheetData></worksheet>")  # fmt: skip
t("Excel 的回覆表", [q["reply"] for q in minutes.read(T / "意見.xlsx")["replies"]] == ["已加註", "已補充"])


# ---- 別的機關的寫法（真的紀錄上看過的版面，字是編的） ----
def got(name, s):
    M = minutes.read(text(name, s))
    return M, [(q["who"], q["no"], q["say"]) for q in M["items"]]


M, L = got("專家.txt", "丙社區治理工程專家審查會議紀錄\n一、審查意見：\n(一)專家甲：\n1.請補充護岸基礎深度。\n2.圖 C-03 剖面線請加粗。\n(二)專家乙：\n1.請說明植栽樹種。\n二、結論：請修正後再送。\n")  # fmt: skip
t("寫「專家甲」不寫委員的", [x[:2] for x in L] == [("專家甲", "1"), ("專家甲", "2"), ("專家乙", "1")], L)
M, L = got("兩層.txt", "一、審查意見：\n(一)王委員：\n1.圖 A-02 請修正：\n(1)比例不符。\n(2)缺指北。\n2.請補充說明。\n")
t("(1)(2) 掛在上面那一條底下", len(L) == 2 and "比例不符" in L[0][2] and "缺指北" in L[0][2], L)
M, L = got("沒編號的大標.txt", "審查意見\n甲委員：\n1. 圖 A-02 請補指北。\n乙委員：\n1. 無意見。\n二、結論：請於 115 年 1 月 15 日前提送。\n")  # fmt: skip
t("大標沒有編號，後面的「二、結論：…」也不是乙委員講的", [x[0] for x in L] == ["甲委員", "乙委員"] and "1 月 15 日" in M["end"][0]["say"], (L, M["end"]))  # fmt: skip
M, L = got("符號.txt", "審查意見\n趙委員：\n● 請補充排水剖面。\n● 圖 B-01 坐標請標示。\n錢委員：\n● 預算請重新檢討。\n")
t("沒有號碼、用圓點的", [x[0] for x in L] == ["趙委員", "趙委員", "錢委員"], L)
M, L = got(
    "從五開始.txt", "四、審查意見：\n(一)水利科：\n5.圖 D-01 請補充溝底高程。\n6.圖 D-02 請補充坡度。\n五、散會。\n"
)
t("號碼從 5 開始的不會漏，也不說前面漏了", [x[1] for x in L] == ["5", "6"] and not any("接不上" in x for x in M["note"]), (L, M["note"]))  # fmt: skip
M, L = got(
    "缺號.txt", "四、審查意見：\n(一)水利科：\n1.圖 D-01 請補充溝底高程。\n2.請補充坡度。\n4.請補充斷面。\n五、散會。\n"
)
t("中間跳號的會說", any("接不上" in x and "第 3 條" in x for x in M["note"]), M["note"])
t("好好的紀錄，自己檢查的不吭聲", not minutes.read(T / "紀錄.txt")["note"], minutes.read(T / "紀錄.txt")["note"])
X = minutes.read(T / "紀錄.txt")
cut = {**X, "items": [q for q in X["items"] if "單價偏高" not in q["say"]]}
left = minutes.missed(minutes.lines(T / "紀錄.txt")[0], cut)
t("少收一條，拿原文對得出來是哪一條", len(left) == 1 and "單價偏高" in left[0][1], left)

M, L = got(
    "出席表.txt",
    "三、主持人：甲召集人\n四、參加單位及人員：\n審 王委員小明 王小明\n治山課 李大同\n五、受託單位報告：（略）\n六、委員及各單位意見：\n王委員小明：\n1. 請補充排水剖面。\n治山課：\n1. 請補充便道位置。\n會議結論：\n1.請修正後再送。\n",
)
t("出席名單、（略）不是意見", [x[0] for x in L] == ["王委員小明", "治山課"], L)
M, L = got(
    "方括號.txt",
    "伍、審查意見：\n【王委員小明】\n(一) 請補充溝底高程。\n(二) 請補充坡度\n【現場民眾】\n里長無意見。\n【某某工程顧問有限公司】\n本案建議保留既有樹木。\n六、會議結論：\n(1)請依意見修正。\n",
)
t("【名字】自己一行的是標題", [x[0] for x in L] == ["王委員小明", "王委員小明", "現場民眾", "某某工程顧問有限公司"], L)
t("「伍」後面接「六、會議結論」還是同一層", [q["say"] for q in M["end"]] == ["請依意見修正。"], M["end"])
M, L = got(
    "團體.txt",
    "五、審查意見：\n洪委員：\n(一) 請補充比較圖。\n(二) 樹穴請再考量。\n社團法人某某環境保護聯盟 張小華\n(一) 用地部分：\n1.量體不宜大。\n2.開挖風險高，請檢討。\n(二) 改善部分：\n1.請保留喬木。\n林業機關：\n(一) 前次審查委員：「建議邀請民間團體參與。」是否採納，請回應。\n",
)
t("民間團體的名字沒有冒號也認得", [x[0][:2] for x in L] == ["洪委", "洪委", "社團", "社團", "社團", "林業"], L)
t("「前次審查委員：」是引用上一次，不是這次誰講的", "前次審查委員" in L[-1][2] and "是否採納" in L[-1][2], L[-1])
M, L = got(
    "結論在前面.txt",
    "某某亭整修工程細部設計審查會議紀錄\n壹、時間：某日\n伍、會議結論：\n修正後通過，請依意見修正。\n陸、散會：上午 10 時\n主持人 甲分署長：\n1.間距請給設計單位參考。\n乙委員：\n1.圖號 A2-2 請加註厚度。\n2.請補充單價分析。\n預算組 丙技正：\n預算書部分：\n1. 工程編號有誤，請更正。\n設計圖說部分：\n1. 圖號 A3-1 未標示高度。\n",
)
t("先寫結論、散會，意見附在後面的", [x[1] for x in L] == ["1", "1", "2", "1", "1"] and "修正後通過" in M["end"][0]["say"], (L, M["end"]))  # fmt: skip
M, L = got(
    "報告.txt",
    "陸、主辦單位報告：\n一、設計於上月審查未通過，本次再審，請各委員提供意見。\n二、通過後十五日內提送預算書。\n柒、審查意見\n甲分署長\n一、請依委員意見修正。\n乙委員\n一、圖號 A102：\n①水塔應標示規格。\n②請繪製詳圖。\n二、圖號 A103：\n①請補充尺寸。\n②請補充防鏽。\n三、圖號 A104：\n請加註名稱。\n捌、會議結論：\n一、修正後通過。\n",
)
t(
    "「主辦單位報告」底下的不是意見，也不說漏了",
    {x[0] for x in L} == {"甲分署長", "乙委員"} and not M["note"],
    (L, M["note"]),
)
t("圖號當小標的，底下每一條都記得是哪一張", [q.get("part") for q in M["items"] if q["no"] == "(2)"] == ["圖號 A102", "圖號 A103"], M["items"])  # fmt: skip
M, L = got(
    "說明在前.txt",
    "柒、委員意見：\n一、謝委員\n(一) 評估報告：查本次結果，尚無提出變更需求，僅提供相關建議。\n1. 圖一請更正為文中六。\n2. 圖資請更新到最新年度。\n(二) 附冊：\n1. 加蓋段請依程序辦理。\n二、林委員\n1. 請補充維護費用。\n",
)
t("「(一) 評估報告：說明…」底下的 1. 2. 各算一條", [x[1] for x in L] == ["", "1", "2", "1", "1"], L)
M, L = got(
    "引用計畫.txt",
    "一、審查意見：\n(一)保育科：\n1.護欄規格是否符合需求，經會後洽本分署「某某調查監測及危害防治計畫」委辦廠商討論研析，結果如下：\n(1)間距建議改為 2.5cm。\n(2)不需要護套。\n2.材質請再查明。\n",
)
t("一句話裡引用了某某計畫，不是另一個工程", len(L) == 2 and "護欄規格" in L[0][2] and "護套" in L[0][2], L)
P = [(k, l) for k in (1, 2, 3) for l in ("某某署某某分署", *{1: ("伍、審查意見：", "王委員：", "1. 請補充斷面，水位線下施作基礎，而水位線上"), 2: ("施作護坡。", "2. 請補充等高線。"), 3: ("3. 請補充坡度。",)}[k])]  # fmt: skip
Q = minutes.parse(P)["items"]
t("每頁最上面的機關名稱不會插進內文", [q["say"] for q in Q] == ["請補充斷面，水位線下施作基礎，而水位線上施作護坡。", "請補充等高線。", "請補充坡度。"], Q)  # fmt: skip

M, L = got(
    "三個附件.txt",
    "一、時間：某日\n五、結論：請依審查意見(如後附)修正。\n六、散會時間：下午 3 時\n附件一、分局審查意見\n(一) 圖 S-02 請補鋼筋間距。\n(二) 單價請再查明。\n附件二、公務機關審查意見\n(一) 某某鄉公所：\n1. 請設置告示牌。\n附件三、委員審查意見\n(一) 水理計算請補充。\n(二) 生態檢核宜考量。\n",
)
t(
    "附件的「委員審查意見」沒有寫名字，也記得是委員講的",
    [x[0] for x in L] == ["分局", "分局", "某某鄉公所", "委員", "委員"],
    L,
)
M, L = got("照片.txt", "審查意見：\n王委員：\n1. 請補高程。\n照片描述 : 現場會勘\n照片說明：會議情形\n")
t("最後面附的照片說明不會黏到最後一條", [x[2] for x in L] == ["請補高程。"], L)
M, L = got(
    "平台會議.txt",
    "討論事項：\n案由一：有關某某野溪整治等二件工程提案規劃情形，提請討論。\n說明：\n一、請分局簡要報告現地災因。\n二、報告順序：\n1、上游打石坑野溪整治工程\n2、下游土地公坑野溪整治工程\n討論過程：\n一、上游打石坑野溪整治工程\n某某社區大學甲小明研究員：\n1. 固床工請考量必要性。\n愛鄉協進會乙小華理事：\n1. 請補充生態資料。\n綠野協會東區分會丙小英小組長；\n1. 請避開汛期。\n某某林場丁大同場長：\n本場有保育類，請用友善工法。\n二、下游土地公坑野溪整治工程\n某某育幼院 戊小美秘書\n1. 請說明為何要轉彎。\n某某大學流域生態保育研究中心暨環境教育推廣中心 己小強專任助理\n1. 請再現勘確認。\n結論：\n一、修正後辦理。\n",
)
t("理事、秘書、場長、助理都認得，冒號打成分號、單位名字很長的也是", [x[0][-4:] for x in L] == ["明研究員", "乙小華理事"[-4:], "英小組長", "丁大同場長"[-4:], "戊小美秘書"[-4:], "專任助理"], L)  # fmt: skip
t("案由、說明、報告順序列的工程名稱不是意見", len(L) == 6 and M["jobs"] == ["上游打石坑野溪整治工程", "下游土地公坑野溪整治工程"], (L, M["jobs"]))  # fmt: skip
t("兩個工程的意見分得開", [q["job"] for q in M["items"]] == [0, 0, 0, 0, 1, 1], M["items"])
M, L = got(
    "案由沒編號.txt",
    "案由：「某某隧道工程計畫」第 6 次審查會議\n一、各計畫書格式請統一。\n討論意見：\n王委員：\n1. 請補充監測計畫。\n",
)
t("「案由：」沒有編號的，底下列的也不是意見", [x[0] for x in L] == ["王委員"], L)
R = "{}委員：\n(一) 通案建議\n1. 請補植栽表。\n2. 請補說明。\n(二) 甲溪水環境改善計畫\n1. 請補水質資料。\n(三) 乙溪水環境改善計畫-生態綠廊營造\n1. 請補具體構想。\n2. 請補期程。\n"
M, L = got("每個人都分計畫.txt", "柒、委員意見：\n" + R.format("王") + R.format("李") + "陳委員：\n(一) 乙溪水環境改善計畫-生態綠廊營造\n1. 請減少人工設施。\n(二) 模擬圖太粗糙。\n(三) 名稱請再酌。\n")  # fmt: skip
t("每個人底下都有的計畫名稱是小標，1. 2. 各算一條", [x[0][0] for x in L] == ["王"] * 5 + ["李"] * 5 + ["陳"] * 3, L)
t("小標有的是工程、有的不是，號碼接得上就不說漏了", not M["note"], M["note"])
M, L = got("少了一段.txt", "柒、委員意見：\n" + R.format("王").replace("(三)", "(四)"))
t("小標真的跳號的，還是會說", any("王委員第 3 條" in x for x in M["note"]), M["note"])

# ---- 表格 ----
three = [("第 1 頁", [["", "審查意見", "辦理情形"], ["一", "王委員小明", ""], ["(一)", "通案建議", ""], ["1", "請補植栽表。", "已補充。"], ["(二)", "某某溪水環境改善計畫", ""], ["1", "期程請修正。", "已修正。"]]), ("第 2 頁", [["", "審查意見", "辦理情形"], ["二", "李委員小華", ""], ["(一)", "圖說請統一。", "已統一。"], ["(二)", "圖名比例", ""]])]  # fmt: skip
Q = minutes.table(three)
t("編號那一欄沒有欄名：「一｜王委員｜」是標題，不是一條意見", [(q["who"], q["no"], q.get("part", "")) for q in Q] == [("王委員小明", "1", "通案建議"), ("王委員小明", "1", "某某溪水環境改善計畫"), ("李委員小華", "(一)", "")], Q)  # fmt: skip
t("換頁第一列是人名，不會黏到上一頁最後一條", Q[1]["say"] == "期程請修正。", Q)
blank = [("第 1 頁", [["項次", "審查意見", "辦理情形"], ["1", "圖名比例", ""], ["2", "請補充施工計畫", ""]])]
t("還沒有回的表，短短的意見不會被當成標題", [q["say"] for q in minutes.table(blank)] == ["圖名比例", "請補充施工計畫"], minutes.table(blank))  # fmt: skip
one = [("第 1 頁", [["委員", "審查意見", "處理情形"], ["王委員", "1.溝底高程不符，請更正。\n2.請補指北針\n3.樹種是否合宜？", "1.已更正。\n2.已補充。\n3.已洽設計者。"], ["李委員", "請補比例尺", "已補充"]])]  # fmt: skip
Q = minutes.table(one)
t("一位委員一格、裡面寫了 1. 2. 3. 的，拆開而且回覆對得上", [(q["who"], q["no"], q["reply"]) for q in Q] == [("王委員", "1", "已更正。"), ("王委員", "2", "已補充。"), ("王委員", "3", "已洽設計者。"), ("李委員", "", "已補充")], Q)  # fmt: skip
one[0][1][1][2] = "都已修正"
t("回覆沒有照著編號的，每一條都帶整段", [q["reply"] for q in minutes.table(one)][:3] == ["都已修正"] * 3)
two = [("第 1 頁", [["審查意見", "辦理情形"], ["(一) 莊立委小華", ""], ["設計圖說", ""], ["1. 請補剖面。", "已補充"], ["(二) 市民 1：", ""], ["1. 路燈請照步道。", "遵照辦理"], ["六、主席結論", ""], ["請納入修正。", "遵照辦理"]])]  # fmt: skip
Q = minutes.table(two)
t("只有一格的列是名字、小標，不是意見", [(q["who"], q["no"]) for q in Q][:2] == [("莊立委小華", "1"), ("市民 1", "1")] and Q[0]["part"] == "設計圖說" and Q[-1]["who"] == "結論", Q)  # fmt: skip
t("有項次的也認得；湊巧每兩個字都找得到的，不算表格", minutes.inside("12請補剖面已補充", "12\n請補剖面\n已補充\n") and not minutes.inside("請補充尺寸說明排水", "請補\n充尺\n寸說\n明排\n水溝\n排水\n"))  # fmt: skip
t("左右兩欄抽成同一行，認得出是表格裡的", minutes.inside("請補剖面已補充", "請補剖面\n已補充\n") and not minutes.inside("請補剖面還有一條沒收", "請補剖面\n已補充\n"))  # fmt: skip
import ledger, pdftable, pypdf  # noqa: E402

was = ledger.pages, pdftable.tables, pypdf.PdfReader
ledger.pages = lambda f: [("", "三、審查意見：\n審查意見 辦理情形\n(一) 莊立委小華\n1. 請補剖面。 已補充\n2.灘地請種植物，請注意維護。\n六、結論：\n1. 請於 114 年 3 月 3 日前提送。\n第 1 頁")]  # fmt: skip
pdftable.tables = lambda pdf, f: [("第 1 頁", two[0][1][:2] + [["1. 請補剖面。", "已補充"]])]
pypdf.PdfReader = lambda f: type("P", (), {"pages": [0]})()
M = minutes.read(text("假的.pdf", "x"))
ledger.pages, pdftable.tables, pypdf.PdfReader = was
t("表格漏掉的一列會說出來，不會跟著表格不見", len(M["replies"]) == 1 and any("灘地請種植物" in x for x in M["note"]), M)
ledger.pages = lambda f: [("", "各審查委員及單位意見\n「某某溪水環境改善工程」細部設計預算書圖初稿審查\n審查意見 辦理情形\n(一) 莊立委小華\n1. 請補剖面。 已補充\n第 1 頁")]  # fmt: skip
pdftable.tables = lambda pdf, f: [("第 1 頁", [["審查意見", "辦理情形"], ["1. 請補剖面。", "已補充"], ["2. 請補指北。", "已補充"], ["3. 請補坡度。", "已補充"], ["4. 請補高程。", "已補充"]])]  # fmt: skip
pypdf.PdfReader = lambda f: type("P", (), {"pages": [0]})()
N = minutes.read(text("寫好的回覆表.pdf", "x"))
ledger.pages, pdftable.tables, pypdf.PdfReader = was
t("寫好的回覆表上面有工程名稱，不會變成「只有 1 條的新意見」", not N["items"] and len(N["replies"]) == 4, N)
t("表格下面的結論還是讀得到", any("3 月 3 日" in x for x in M["due"]), M["due"])

# ---- 真的 PDF（Windows 和 Mac 的 poppler 都走一次） ----
import outfit  # noqa: E402

zh = next((f for f in ("C:/Windows/Fonts/msjh.ttc", "/System/Library/Fonts/STHeiti Medium.ttc") if Path(f).is_file()), "")  # fmt: skip
if zh and outfit.works("poppler"):
    import matplotlib

    matplotlib.use("Agg")
    matplotlib.rcParams["pdf.fonttype"] = 42
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.font_manager import FontProperties

    F = FontProperties(fname=zh)
    P1 = ["某某社區排水改善工程細部設計審查會議紀錄", "壹、時間：115 年 1 月 5 日上午 10 時", "參、審查意見：", "一、甲委員小明：", "(一) 圖 D-01、02 請補充溝底高程。", "(二) 陰井 B2 溝底 22.72 請改為 22.70，", "      相關圖說請一併修正。", "二、水利科：", "(一) 預算書管徑與圖說不符，請更正。"]  # fmt: skip
    P2 = [["項次", "審查意見", "辦理情形"], ["1", "圖 D-03 請補指北針", "已補充"], ["2", "滯洪池體積請再確認", "遵照辦理"]]  # fmt: skip

    def real(name, lines):
        """第 1 頁一條一條，第 2 頁一張表、下面接結論。lines：表格有沒有畫線；有畫的，左邊再加公文的裝訂線。"""
        with PdfPages(T / name) as pdf:
            for page in (1, 2):
                fig = plt.figure(figsize=(8.27, 11.69))
                ax = fig.add_axes([0, 0, 1, 1])
                ax.set(xlim=(0, 1), ylim=(0, 1))
                ax.axis("off")
                put = lambda x, y, s: ax.text(x, y, s, fontproperties=F, fontsize=12)
                if page == 1:
                    for i, s in enumerate(P1):
                        put(0.1 + 0.03 * (s[0] == "("), 0.9 - 0.04 * i, s)
                else:
                    X, Y = [0.1, 0.2, 0.6, 0.9], [0.9, 0.86, 0.82, 0.78]
                    for y, r in zip(Y, P2):
                        for x, c in zip(X, r):
                            put(x + 0.01, y - 0.028, c)
                    if lines:
                        [ax.plot([X[0], X[-1]], [y, y], "k", lw=0.6) for y in Y]
                        [ax.plot([x, x], [Y[0], Y[-1]], "k", lw=0.6) for x in X]
                        ax.plot([0.04, 0.04], [0.05, 0.95], "k", lw=0.6)
                    put(0.1, 0.7, "伍、結論：")
                    put(0.13, 0.66, "一、請於 115 年 1 月 20 日前列表回復。")
                pdf.savefig(fig)
                plt.close(fig)
        return minutes.read(T / name)

    for name, lines in (("框線.pdf", True), ("沒框線.pdf", False)):
        M = real(name, lines)
        t(f"{name}：一條一條、斷行接得回來", [(q["who"], q["no"]) for q in M["items"]] == [("甲委員小明", "(一)"), ("甲委員小明", "(二)"), ("水利科", "(一)")] and M["items"][1]["say"].endswith("相關圖說請一併修正。"), M["items"])  # fmt: skip
        t(f"{name}：表格只到最後一列，結論不會被吸進去", [(q["say"], q["reply"]) for q in M["replies"]] == [(P2[1][1], P2[1][2]), (P2[2][1], P2[2][2])], M["replies"])  # fmt: skip
        t(f"{name}：表格下面的期限讀得到，沒有亂說漏了", any("1 月 20 日" in x for x in M["due"]) and not M["note"], (M["due"], M["note"]))  # fmt: skip
else:
    print("略過真的 PDF（這台電腦沒有 poppler，或沒有中文字型）")

# ---- 讀不到的要說 ----
for name, make in (("沒有意見", lambda: text("公告.txt", "停車場施工公告\n請改道行駛\n" * 0 + "OK\n")), ("壞的 Word", lambda: text("壞.docx", "不是壓縮檔"))):  # fmt: skip
    try:
        r = minutes.read(make())
        t(f"{name}：要說讀不到", False, r)
    except Bad as e:
        t(f"{name}：要說讀不到", "找不到" in str(e) or "打不開" in str(e), e)
with contextlib.suppress(Exception):
    minutes.read(text("舊.doc", "x"))
print(f"{good}/{n}")
