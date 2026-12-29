# 領域包：換一種專業，只換這裡

`tools/` 只懂圖檔：讀、改、比、查、審。**該附什麼圖、規定寫了什麼、哪些錯算嚴重、要問負責人什麼，都在這裡。** 換一種專業、一個縣市或一家事務所，加一個資料夾就好，程式不用動。

| 包 | 管什麼 | 還沒有的 |
|---|---|---|
| [`tw-base`](tw-base/pack.toml) | 看懂台灣的圖：圖層怎麼認、同一個東西有哪些叫法、官方地形圖編碼、坐標系 | 台灣事務所的真實底圖沒試過 |
| [`tw-site-drainage`](tw-site-drainage/pack.toml)（預設） | 建築基地排水：該附的圖、圖名、比例、要問的事、放水要讀的寫法 | 逕流量怎麼算、歷線演算 |
| [`tw-soil-water`](tw-soil-water/pack.toml) | 山坡地水土保持計畫：圖名、比例、設施的圖層和顏色 | 水理、泥砂和穩定的公式 |
| [`tw-architecture`](tw-architecture/pack.toml) | 建築平面：找東西、認圖層、問問題 | **建築技術規則**，不能拿來查法規 |

每一包都是 agent 照公開文件整理的，**還沒有技師看過**。

## 換一包

```bash
python cad.py domain work/案子                    # 現在用哪幾包、為什麼、動手前要讀什麼
python cad.py --domain tw-soil-water check 圖.dxf  # 只這一次換
```

要一直用，寫在案子的 `case.toml`：`domains = ["tw-soil-water"]`。可以疊好幾包，後面的蓋前面的，照「國家 → 專業 → 縣市 → 事務所 → 案子」排。沒寫就用 `pyproject.toml` 裡 `[tool.cad]` 的預設。

## 一包會改變什麼

| 寫在 `pack.toml` 的 | 哪裡會用到 |
|---|---|
| `words` 同一個東西的各種叫法 | `find` 找「集水井」也找得到「陰井」 |
| `layer`、`codes`、`grid` | `map`、`base` 認得出圖層、坐標系和單位 |
| `use` 怎麼看待底圖上的東西 | `check` 知道什麼不能撞、什麼可以接 |
| `sheet`、`rule`、`source` | `check` 查少了哪張圖；`know` 查規定，附出處 |
| `severe`、`ask` | 審圖頁一定要問到的事。`when` 是圖上有哪些字才問，`by` 是程式查過哪一種就不用再問人，`unless` 是整套圖都找不到這些字才問（像有池子卻沒提地下水位），`see` 是帶他到圖上哪裡看，`source` 是為什麼要問 |
| `pour` | 放水：圖上的「孔口 φ12 cm」是哪一個數字、有哪些叫法、沒寫時用什麼常用值 |
| `checks` 自己寫的檢查 | `check` 一起跑 |

## 做一包新的

1. `python cad.py domain new 代號`，會放在 `work/domains/`，不進 git。事務所自己的習慣放那裡就好；要公開的才搬到這個資料夾。好幾台電腦要共用，就把環境變數 `CAD_DOMAINS` 設成共用的資料夾，新的包會建在那裡。
2. 照 `pack.toml` 裡的註解填，用不到的整段刪掉。看得懂的例子是 `tw-soil-water`，它也有自己寫的檢查 `checks.py`。
3. **有數字的規定都要有出處**：哪份文件、哪個機關、哪一天、哪一頁。`python cad.py domain check 代號` 會查，缺一個就不過。
4. 找一張真的圖跑 `map`、`check`、`review`，看圖層認得對不對、有沒有誤報。跟水有關的再跑 `pour`：讀不到的數字它會列出來，也會說補哪一行。
5. 出處超過 180 天沒再對過會提醒。

**別人給的包，先看過再放進來。** 包裡的 `checks.py` 是程式，跑 `check` 就會執行。
