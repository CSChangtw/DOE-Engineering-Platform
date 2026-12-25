# 設計引擎（D01、D09、D10）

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
| D09 `bbd` | 3–7 個連續因子 | `center_points`（預設 3） |
| D10 `ccd` | 2–8 個連續因子 | `center_points`（預設 5）、`alpha`、`scaling`、`fraction` |

- `alpha`：`rotatable`（預設，F^¼，F 為因子點數）、`spherical`（√k）、`face`（1）或不超過 10 的正數。
- `scaling`：`circumscribed`（預設，`low`/`high` 為因子點，軸點會超出）或 `inscribed`（整個設計縮進 `low`/`high` 內）。使用 `inscribed` 時，編碼值與實際值的換算以 `metadata["coding"]` 為準。
- `fraction`：k=5–8 可用 1，k=8 另可用 2；皆為解析度 V 以上。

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
- 可旋轉 α 對照公開值，並檢查四階動差條件；部分因子檢查主效應與二因子交互作用互不混淆。
