"""Checks against base R (tests/reference/reference.R) and published results."""

import csv
from pathlib import Path

import pytest

from app.doe_engine.errors import DOEError
from app.statistics.descriptive import describe
from app.statistics.regression import FactorData, fit_model

A = [-1, -1, 1, 1, 0, 0, 0, 0, 0, 0, 1.414, -1.414, 0, 0]
B = [-1, 1, -1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 1.414, -1.414]
CHEM_Y = [80.5, 81.5, 82.0, 83.5, 83.9, 84.3, 84.0, 79.7, 79.8, 79.5, 78.4, 75.6, 78.5, 77.0]
G = ["P"] * 6 + ["Q"] * 5 + ["R"] * 6
X = [-1, -1, 0, 0, 1, 1, -1, 0, 0, 1, 1, -1, -1, 0, 0, 1, 1]
MIXED_Y = [41.2, 40.1, 45.3, 46.6, 47.9, 48.8, 38.5, 44.1, 42.7, 49.9, 51.2,
           35.0, 36.4, 39.9, 41.3, 40.2, 38.7]


def label(*columns):
    return [str(row) for row in zip(*columns, strict=True)]


def chem(y=CHEM_Y, **options):
    factors = [FactorData("a", A), FactorData("b", B)]
    return fit_model(factors, y, label(A, B), [1] * 7 + [2] * 7, **options)


def mixed():
    # Same column order as R: g, x, g:x, x².
    factors = [FactorData("g", G, categorical=True), FactorData("x", X)]
    return fit_model(factors, MIXED_Y, label(G, X))


def polynomial():
    a = [-1, -1, -0.5, -0.5, 0, 0, 0.5, 0.5, 1, 1, 0, -1]
    b = [-1, 1] * 6
    y = [12.1, 15.3, 18.9, 20.2, 19.8, 22.5, 18.1, 21.7, 21.9, 26.8, 20.4, 14.6]
    return fit_model([FactorData("a", a), FactorData("b", b, categorical=True)], y, label(a, b), degree=3)


def reference(case):
    path = Path(__file__).parent / "reference" / "reference.csv"
    with path.open() as file:
        return {name: float(value) for key, name, value in csv.reader(file) if key == case}


def flatten(result):
    """Name every result the way reference.R does."""
    values = {}

    def number(prefix, items):
        values.update({f"{prefix}{i}": item for i, item in enumerate(items, start=1)})

    coefficients = result["coefficients"]
    number("coef", [c["estimate"] for c in coefficients])
    number("se", [c["std_error"] for c in coefficients])
    number("p", [c["p"] for c in coefficients])
    number("ci_low", [c["ci_low"] for c in coefficients])
    number("vif", [c["vif"] for c in coefficients[1:]])
    anova = {row["source"]: row for row in result["anova"]}
    number("term_ss", [anova[name]["ss"] for name in result["terms"]])
    number("term_df", [anova[name]["df"] for name in result["terms"]])
    number("term_p", [anova[name]["p"] for name in result["terms"]])
    values.update({f"model_{key}": anova["模型"][key] for key in ("ss", "df", "f", "p")})
    lack = result["lack_of_fit"]
    values.update({f"lof_{key}": lack["lack_of_fit"][key] for key in ("ss", "df", "f", "p")})
    values.update({f"pe_{key}": lack["pure_error"][key] for key in ("ss", "df")})
    values.update({f"residual_{key}": anova["殘差"][key] for key in ("ss", "df")})
    summary = result["summary"]
    values.update({key: summary[key] for key in ("rmse", "r2", "aic", "bic")})
    values["adj_r2"] = summary["adjusted_r2"]
    values["pred_r2"] = result["cross_validation"]["predicted_r2"]
    diagnostics = result["diagnostics"]
    number("cook", [o["cooks_distance"] for o in diagnostics["observations"]])
    number("rstudent", [o["externally_studentized"] for o in diagnostics["observations"]])
    number("score", [o["normal_score"] for o in diagnostics["observations"]])
    values["shapiro_w"] = diagnostics["normality"]["statistic"]
    values["shapiro_p"] = diagnostics["normality"]["p"]
    values["bp"] = diagnostics["equal_variance"]["statistic"]
    values["bp_p"] = diagnostics["equal_variance"]["p"]
    return values


@pytest.mark.parametrize(("case", "fit"), [("chem", chem), ("mixed", mixed), ("polynomial", polynomial)])
def test_matches_r(case, fit):
    expected = reference(case)
    actual = flatten(fit())
    assert set(actual) == set(expected)
    for name, value in expected.items():
        assert actual[name] == pytest.approx(value, rel=1e-7, abs=1e-10), name


def test_anova_sums_of_squares_add_up():
    rows = {row["source"]: row for row in chem()["anova"]}
    for key in ("ss", "df"):
        parts = sum(rows[name][key] for name in ("區集", "模型", "殘差"))
        assert parts == pytest.approx(rows["總和（校正）"][key])


def test_linear_model_without_interactions():
    result = chem(degree=1, interactions=False)
    assert result["terms"] == ["a", "b"]
    assert any("失適性顯著" in warning for warning in result["warnings"])


def test_single_replicate_has_no_pure_error():
    x = [-1, 0, 1, 2]
    result = fit_model([FactorData("x", x)], [1, 2.1, 2.9, 4.2], label(x), degree=1)
    assert result["lack_of_fit"]["pure_error"] is None
    assert "純誤差" in result["lack_of_fit"]["note"]


def test_exact_fit_reports_no_tests():
    result = chem([10 + a + 2 * b for a, b in zip(A, B, strict=True)])
    assert all(c["p"] is None for c in result["coefficients"])
    assert any("完全吻合" in warning for warning in result["warnings"])


def test_identical_replicates_give_no_lack_of_fit_test():
    x = [-1, -1, 0, 0, 1, 1]
    result = fit_model([FactorData("x", x)], [1, 1, 5, 5, 2, 2], label(x), degree=1)
    assert result["lack_of_fit"]["lack_of_fit"]["p"] is None
    assert "完全相同" in result["lack_of_fit"]["note"]


@pytest.mark.parametrize(
    ("x", "y", "code"),
    [
        ([1, 1, 1, 1], [1, 2, 3, 4], "DOE_RANK_DEFICIENT"),
        ([-1, -1, 1, 1], [1, 2, 3, 4], "DOE_RANK_DEFICIENT"),
        ([-1, 0, 1], [1, 2, 4], "DOE_MODEL_INVALID"),
        ([-1, 0, 1, 1], [5, 5, 5, 5], "DOE_ANALYSIS_FAILED"),
    ],
)
def test_unusable_data_is_rejected(x, y, code):
    with pytest.raises(DOEError) as caught:
        fit_model([FactorData("x", x)], y, label(x))
    assert caught.value.code == code


def test_too_many_model_columns_is_rejected():
    values = list(range(300))
    with pytest.raises(DOEError) as caught:
        fit_model([FactorData("g", values, categorical=True)], values, label(values))
    assert caught.value.code == "DOE_MODEL_INVALID"


def test_describe_separates_batch_and_specimen_scatter():
    result = describe([[10, 12], [20, 22], [31]])
    assert (result["batches"], result["specimens"]) == (3, 5)
    assert result["mean"] == pytest.approx((11 + 21 + 31) / 3)
    assert result["std"] == pytest.approx(10)
    assert result["within_batch_std"] == pytest.approx(2**0.5)
    assert result["within_batch_df"] == 2
