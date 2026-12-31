# 設計引擎（D01–D10）

```python
from app.doe_engine.base import DesignRequest
from app.doe_engine.registry import generate_design

result = generate_design("ccd", DesignRequest(
    factors=[
        {"name": "水膠比", "type": "continuous", "low": 0.35, "high": 0.50},
        {"name": "爐石粉取代率", "type": "continuous", "low": 0.20, "high": 0.60},
    ],
    options={"center_points": 5, "alpha": "rotatable"},
    random_seed=20261225,
))
result.runs      # 每列含 run_order、std_order、replicate、point_type、coded、actual
result.metadata  # 種子、引擎版本、診斷資訊、warnings
```

請求不合法時拋出 `DOEError`，`code` 為 SRS 7.7 的錯誤代碼。HTTP 介面見 `API.md`。

## 方法

| ID（別名） | 因子 | 專用選項 |
|---|---|---|
| D00 `recorded` | 1 個以上；連續或類別 | `runs` |
| D01 `full_factorial` | 1 個以上；連續（`levels` 或 `low`/`high`）、類別（`levels`） | 無 |
| D02 `fractional_factorial` | 3–10 個，每個因子兩個水準；連續（`low`/`high`）或類別 | `fraction`、`center_points`（預設 0，因子須全為連續） |
| D03 `taguchi` | 每個因子 2–5 個水準，連續或類別 | `array`、`columns`、`level_order` |
| D04 `orthogonal_regression` | 2–8 個連續因子 | `order`、`center_points`（預設 3）、`fraction`、`scaling` |
| D05 `polynomial_regression` | 1–8 個，連續（可指定 `levels`）或類別 | `model`、`interactions`、`criterion`、`runs`、`repeats`、`candidate_levels` |
| D06 `mixture` | 3–8 個配方成分 | `design`、`total`、`degree`、`model`、`center_points`、`axial_points`、`edge_points` |
| D07 `uniform` | 2–8 個，連續（可指定 `levels`）或類別 | `runs`、`construction` |
| D08 `rsm` | 2–8 個連續因子 | `stage`、`design`、`center_points`、`fraction`、`scaling` |
| D09 `bbd` | 3–7 個連續因子 | `center_points`（預設 3） |
| D10 `ccd` | 2–8 個連續因子 | `center_points`（預設 5）、`alpha`、`scaling`、`fraction` |

- `alpha`：`rotatable`（預設，F^¼，F 為因子點數）、`spherical`（√k）、`face`（1）或不超過 10 的正數。
- `scaling`：`circumscribed`（預設，`low`/`high` 為因子點，軸點會超出）或 `inscribed`（整個設計縮進 `low`/`high` 內）。使用 `inscribed` 時，編碼值與實際值的換算以 `metadata["coding"]` 為準。
- `fraction`：k=5–8 可用 1，k=8 另可用 2；皆為解析度 V 以上。

### D00 登錄既有試驗

- 用於已經做過或文獻中的試驗。`runs` 為每組的因子值，例如 `[{"水膠比": 0.24, "砂率": 32}, …]`；系統照原樣與原順序保存，不產生、不移動也不隨機化。
- 每個因子至少要有兩個不同的值；類別因子的值必須是已設定的水準。相同配比出現多次時，視為獨立重複的試驗。
- 編碼值以登錄的最小與最大值為 −1 與 +1。`metadata["suggested_model"]` 是保留 3 個以上殘差自由度時，這些組合能估計的最大模型。
- 因子互相混淆、數值超出因子範圍，或組合不符合因子之間的限制時，只提出警告，不會拒絕。
- 不支援配方成分，也不是十種設計方法之一。AI 助理不可代為登錄。

### D02 部分因子

- `fraction` 為 p，試驗次數是 2^(k−p)。預設採用解析度 IV 以上的最小設計；3 個因子只能到解析度 III。
- `metadata` 記錄 `resolution`、`generators`、`defining_relation` 與 `alias_chains`。同一組混淆的效應無法分辨，只列到二因子交互作用。

### D03 田口直交表

- 可用：L4(2^3)、L8(2^7)、L9(3^4)、L12(2^11)、L16(2^15)、L16(4^5)、L18(2^1×3^7)、L25(5^6)、L27(3^13)。`array` 預設 `auto`，選能容納所有因子的最小直交表。
- `columns` 可依因子順序指定欄號。未指定時，優先選主效應不與二因子交互作用混淆的欄位；因子較多時無法避免。
- `level_order`：`given` 以因子 `levels` 的順序作為水準 1、2、3；`sorted` 將數值由小到大排列。以 API 或網頁建立時預設 `given`，與文獻的水準表一致；直接呼叫引擎時預設 `sorted`，讓舊設計能重現。
- 不支援虛擬水準、外側直交表與點線圖指定交互作用。

### D04 迴歸正交設計

- `order`：1 為二水準設計加中心點；2（預設）為中央合成設計，軸點距離取 α² = (√(F·N) − F)/2，使平方項扣除平均後也互相正交。F 為因子點數，N 為總次數。
- 二次設計預設 `scaling=inscribed`：`low`／`high` 就是最外側的試驗點，不會超出。
- `metadata["orthogonality"]` 記錄模型項、XᵀX、標準化後的最大非對角項、矩陣秩與條件數。
- 依設計值判斷正交；實際配比與設計不同時，正交性會略為降低，請看分析結果的 VIF。

### D05 多項式迴歸設計

- `model`：`linear`、`quadratic`（預設）或 `cubic`（各連續因子加三次項，不含混合三次項）；`interactions` 預設 true。
- `criterion`：`D`（預設，係數估計最準）或 `I`（整個範圍的平均預測變異最小）。
- `runs` 含重複點，預設為模型項數 + 3 + `repeats`；`repeats` 預設 3，用來估計純誤差。上限 200 次。
- 候選點為各因子等間距水準的所有組合，`candidate_levels` 預設 3（三次模型為 5）；因子有 `levels` 時只用指定的水準。候選組合上限 20,000。
- 以逐點交換法從多個起始設計搜尋，得到的是找到的最佳解，不保證是全域最佳。相同輸入得到相同的試驗點，`random_seed` 只影響試驗順序。
- 有因子之間的限制時，見「[因子之間的限制](#因子之間的限制)」。

### D06 配方設計

- 因子 `type` 為 `mixture`，給 `low` 與 `high`（最少與最多用量）。所有成分合計等於 `total`（預設 1）。
- `design`：`simplex_lattice`（單體格子，預設，`degree` 1–4）、`simplex_centroid`（單體形心）、`extreme_vertices`（極端頂點，含各邊中點）。
- 上限使可行範圍不是完整單體時，前兩種會拒絕，請改用 `extreme_vertices`。
- `model`：`linear`、`quadratic`（預設）、`special_cubic`，用來確認試驗點足以估計該模型。
- 編碼值為 L-虛擬成分：`實際值 = 下限 + (total − 下限總和) × 編碼值`。
- 要同時研究水膠比、養護等其他因子時，用下列的合併設計。

#### 配方與製程合併（`design: "combined"`）

請求中除了配方成分還有其他因子時，自動採用此設計。至少三個成分與一個其他因子（連續或類別），合計最多 8 個。只有兩種膠結材時，直接把取代率當成連續因子即可。

- `model` 與上述相同，指配方部分；`quadratic` 與 `special_cubic` 另含其他連續因子的平方項。
- `interactions`（預設 true）：包含每個成分×每個其他因子，以及其他因子彼此的交互作用。二次模型即 Kowalski、Cornell 與 Vining（2000）提出的形式，項數比兩組完整模型相乘少很多。
- `criterion`、`runs`、`repeats` 與 D05 相同。
- 候選點為配方範圍的頂點、各邊中點、中心與內部點，搭配其他因子三個等間距水準（或指定的 `levels`）的所有組合。組合超過 20,000 個時，依序不使用內部點與各邊中點。
- 可以套用成分之間，以及其他因子之間的限制；專案不接受把兩者混在同一個限制。

### D07 均勻設計

- `runs`：4–100，且至少為因子數 + 2；預設為因子數的 3 倍（至少 6）。
- `construction`：
  - `u_table`、`u_star`：以好格子點法構造的 U 表與 U* 表，欄位選中心化 L2 偏差最小的組合。`metadata["uniformity"]` 記錄表名與生成元。
  - `optimized`：以搜尋產生，**不是標準 U 表**。因子指定了 `levels` 或含類別因子時採用，可用不等間距水準；試驗次數必須是各水準數的公倍數。
  - `auto`（預設）：能用 U 表時取兩者中偏差較小的，否則用搜尋。
- 記錄中心化與環繞 L2 偏差、同規模隨機設計的平均偏差，以及因子間最大相關係數。
- 均勻設計不保證正交，也沒有重複點；需要純誤差時請增加 `replicates`。

### D08 反應曲面法

- `stage=first_order`：二水準設計加中心點（預設 4），用來找改善方向與檢查曲率。
- `stage=second_order`（預設）：`design` 為 `ccd`（可旋轉）、`ccd_face`（面心）或 `bbd`，矩陣與 D09、D10 相同。
- 分析時會提供最陡路徑與駐點分析，見 `ANALYSIS.md`。

## 共用選項

- `replicates`（預設 1）：整組設計的獨立重複，亦即獨立拌次。同一拌次的多個試體不算重複。
- `blocking`：`"replicate"` 以每次重複為一個區集，並在區集內隨機化。
- `randomize`（預設 true）：未提供種子時自動產生並記錄。
- `max_runs`（預設且最大 10000）：超過即拒絕。

未列出的選項一律拒絕，不會默默忽略。

## 可行限制

連續因子可加 `limit_min`、`limit_max` 表示材料或施工的實際界限。CCD 軸點超出界限時拒絕產生設計；未設定界限但軸點超出 `low`/`high` 時，會在 `warnings` 列出實際值。

## 因子之間的限制

`DesignRequest.constraints` 是線性限制的清單，以實際單位表示 `low ≤ Σ 倍數 × 因子 ≤ high`，例如 `{"terms": {"爐石粉": 1, "飛灰": 1}, "high": 60}`。至少兩個數值因子、至少一個界限，最多 10 個。

| 方法 | 做法 |
|---|---|
| D05 | 移除不符合的候選點，並加入格點線與限制界限的交點，讓設計能用到可行範圍的邊角；剩下的組合不足以估計模型時拒絕（`DOE_RANK_DEFICIENT`）；I 準則改為對可行範圍平均 |
| D06 `extreme_vertices` | 重新計算可行範圍的頂點與各邊中點 |
| D07（`auto`） | 一般的均勻設計若有不符合的點，改在可行範圍內選點，使與可行範圍的能量距離最小；連續因子取編碼 0.1 的倍數，各水準次數不一定相同。不是標準 U 表 |
| 其他方法與選項 | 試驗點固定，有任何一點不符合就拒絕。不會自行刪除試驗點，因為這會破壞正交性等性質 |

- 套用的限制記在 `metadata["constraints"]`。限制含有未選入設計的因子時無法檢查，會列在 `warnings`。
- 合計必須等於固定值時請用配方設計。不支援非線性限制（例如兩因子相乘）與類別因子的條件。
- 合併設計也適用：配方範圍重新計算頂點，其他因子的組合則移除不符合的候選點。
- 因子多、限制多時搜尋較久；8 個因子、10 個限制約需十多秒。

## 驗證依據

- 全因子、BBD（k=3–5）、CCD（k=2–5）與獨立套件 pyDOE3 逐點比對。
- BBD k=6、7 採 Box 與 Behnken（1960）的三因子區組，共 48 與 56 個邊點；pyDOE3 在此處用另一種構造，因此改以點數、正交性及配對平衡檢查。
- 部分因子的產生方式以窮舉搜尋確認為最小混淆，解析度與 Montgomery 教科書的表一致；混淆關係由矩陣逐一檢查。
- 直交表與 pyDOE3 逐格比對，並檢查任兩欄的平衡。
- 極端頂點以 McLean 與 Anderson（1966）的照明彈案例比對 8 個頂點；另以隨機範圍檢查所有點都符合上下限與總量。
- 迴歸正交設計的軸點距離與教科書的表一致；2–8 個因子的正交性另以相關係數矩陣檢查。
- D-optimal 與 I-optimal：兩因子二次模型、6–8 次試驗時，與所有可能的設計逐一比較，確認為最佳。
- U 表以 L∞ 偏差對照方開泰發表的使用表：U5、U7 與 U*9(9²) 相符。部分偶數次的 U* 表，發表值使用的評比方式無法重現，因此只驗證構造方式與均勻性，欄位可能與書上的使用表不同。
- 可旋轉 α 對照公開值，並檢查四階動差條件；部分因子檢查主效應與二因子交互作用互不混淆。
