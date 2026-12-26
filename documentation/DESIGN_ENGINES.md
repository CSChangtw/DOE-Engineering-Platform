# 設計引擎（D01、D02、D03、D06、D09、D10）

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
| D01 `full_factorial` | 1 個以上；連續（`levels` 或 `low`/`high`）、類別（`levels`） | 無 |
| D02 `fractional_factorial` | 3–10 個，每個因子兩個水準；連續（`low`/`high`）或類別 | `fraction`、`center_points`（預設 0，因子須全為連續） |
| D03 `taguchi` | 每個因子 2–5 個水準，連續或類別 | `array`、`columns` |
| D06 `mixture` | 3–8 個配方成分 | `design`、`total`、`degree`、`model`、`center_points`、`axial_points`、`edge_points` |
| D09 `bbd` | 3–7 個連續因子 | `center_points`（預設 3） |
| D10 `ccd` | 2–8 個連續因子 | `center_points`（預設 5）、`alpha`、`scaling`、`fraction` |

- `alpha`：`rotatable`（預設，F^¼，F 為因子點數）、`spherical`（√k）、`face`（1）或不超過 10 的正數。
- `scaling`：`circumscribed`（預設，`low`/`high` 為因子點，軸點會超出）或 `inscribed`（整個設計縮進 `low`/`high` 內）。使用 `inscribed` 時，編碼值與實際值的換算以 `metadata["coding"]` 為準。
- `fraction`：k=5–8 可用 1，k=8 另可用 2；皆為解析度 V 以上。

### D02 部分因子

- `fraction` 為 p，試驗次數是 2^(k−p)。預設採用解析度 IV 以上的最小設計；3 個因子只能到解析度 III。
- `metadata` 記錄 `resolution`、`generators`、`defining_relation` 與 `alias_chains`。同一組混淆的效應無法分辨，只列到二因子交互作用。

### D03 田口直交表

- 可用：L4(2^3)、L8(2^7)、L9(3^4)、L12(2^11)、L16(2^15)、L16(4^5)、L18(2^1×3^7)、L25(5^6)、L27(3^13)。`array` 預設 `auto`，選能容納所有因子的最小直交表。
- `columns` 可依因子順序指定欄號。未指定時，優先選主效應不與二因子交互作用混淆的欄位；因子較多時無法避免。
- 不支援虛擬水準、外側直交表與點線圖指定交互作用。

### D06 配方設計

- 因子 `type` 為 `mixture`，給 `low` 與 `high`（最少與最多用量）。所有成分合計等於 `total`（預設 1）。
- `design`：`simplex_lattice`（單體格子，預設，`degree` 1–4）、`simplex_centroid`（單體形心）、`extreme_vertices`（極端頂點，含各邊中點）。
- 上限使可行範圍不是完整單體時，前兩種會拒絕，請改用 `extreme_vertices`。
- `model`：`linear`、`quadratic`（預設）、`special_cubic`，用來確認試驗點足以估計該模型。
- 編碼值為 L-虛擬成分：`實際值 = 下限 + (total − 下限總和) × 編碼值`。
- 不支援 D-optimal 選點，也不支援配方成分與製程因子（如水膠比、養護溫度）合併在同一設計。

## 共用選項

- `replicates`（預設 1）：整組設計的獨立重複，亦即獨立拌次。同一拌次的多個試體不算重複。
- `blocking`：`"replicate"` 以每次重複為一個區集，並在區集內隨機化。
- `randomize`（預設 true）：未提供種子時自動產生並記錄。
- `max_runs`（預設且最大 10000）：超過即拒絕。

未列出的選項一律拒絕，不會默默忽略。

## 可行限制

連續因子可加 `limit_min`、`limit_max` 表示材料或施工的實際界限。CCD 軸點超出界限時拒絕產生設計；未設定界限但軸點超出 `low`/`high` 時，會在 `warnings` 列出實際值。

## 驗證依據

- 全因子、BBD（k=3–5）、CCD（k=2–5）與獨立套件 pyDOE3 逐點比對。
- BBD k=6、7 採 Box 與 Behnken（1960）的三因子區組，共 48 與 56 個邊點；pyDOE3 在此處用另一種構造，因此改以點數、正交性及配對平衡檢查。
- 部分因子的產生方式以窮舉搜尋確認為最小混淆，解析度與 Montgomery 教科書的表一致；混淆關係由矩陣逐一檢查。
- 直交表與 pyDOE3 逐格比對，並檢查任兩欄的平衡。
- 極端頂點以 McLean 與 Anderson（1966）的照明彈案例比對 8 個頂點；另以隨機範圍檢查所有點都符合上下限與總量。
- 可旋轉 α 對照公開值，並檢查四階動差條件；部分因子檢查主效應與二因子交互作用互不混淆。
