"""D04, D05, D07 and D08 designs, and the reading of fitted surfaces."""

from itertools import combinations, combinations_with_replacement, product

import numpy as np
import pytest

from app.doe_engine.base import DesignRequest
from app.doe_engine.errors import DOEError
from app.doe_engine.registry import generate_design
from app.doe_engine.uniform import discrepancy, lattice
from app.statistics.surface import canonical_analysis, steepest_path
from tests.test_statistics import A, B, chem, reference

close = pytest.approx


def make(method, spec, **options):
    return generate_design(method, DesignRequest(spec, options, 7))


def error(method, spec, **options):
    with pytest.raises(DOEError) as caught:
        make(method, spec, **options)
    return caught.value.code


def numeric(k):
    return [{"name": "ABCDEFGH"[i], "low": 10, "high": 20} for i in range(k)]


CURING = {"name": "養護", "type": "categorical", "levels": ["水養", "蒸養", "氣乾"]}


def coded(result):
    return np.array([list(run["coded"].values()) for run in result.runs])


def quadratic(x):
    pairs = [x[:, i] * x[:, j] for i, j in combinations(range(x.shape[1]), 2)]
    return np.column_stack([np.ones(len(x)), x, *pairs, x**2])


# --- D04 ---


def test_orthogonal_axial_distances_match_published_tables():
    # Squared axial distance for (factors, fraction, center points), from tables of second-order
    # orthogonal designs, e.g. Montgomery's exercises and Chinese DOE textbooks.
    published = {(2, 0, 1): 1.0, (2, 0, 2): 1.160, (2, 0, 3): 1.317, (3, 0, 1): 1.476,
                 (3, 0, 3): 1.831, (4, 0, 1): 2.0, (4, 0, 3): 2.392, (5, 1, 1): 2.392}
    for (k, fraction, centers), squared in published.items():
        design = make("D04", numeric(k), fraction=fraction, center_points=centers)
        assert design.metadata["alpha"] ** 2 == close(squared, abs=3e-3)


@pytest.mark.parametrize("k", range(2, 9))
@pytest.mark.parametrize("order", [1, 2])
def test_regression_designs_are_orthogonal(k, order):
    design = make("D04", numeric(k), order=order, replicates=2)
    check = design.metadata["orthogonality"]
    assert check["orthogonal"] and check["condition_number"] == close(1)
    assert check["rank"] == len(check["terms"])
    x = coded(design)
    if order == 2:
        columns = quadratic(x)[:, 1:]
        assert np.abs(np.corrcoef(columns, rowvar=False) - np.eye(columns.shape[1])).max() < 1e-9
        assert max(run["actual"]["A"] for run in design.runs) == 20  # nothing outside low/high
    xtx = np.array(check["xtx"])
    assert xtx[0, 0] == len(x) and np.allclose(xtx, np.diag(np.diag(xtx)))


def test_orthogonality_check_finds_a_design_that_is_not():
    from app.doe_engine.orthogonal_regression import orthogonality

    rotatable = make("D10", numeric(3)).runs
    check = orthogonality(["A", "B", "C"], rotatable, 2, True)
    squares = coded(make("D10", numeric(3))) ** 2
    expected = np.abs(np.corrcoef(squares, rowvar=False) - np.eye(3)).max()
    assert not check["orthogonal"] and check["max_off_diagonal"] == close(expected)


def test_orthogonal_regression_rejections():
    assert error("D04", numeric(3), order=3) == "DOE_INVALID_INPUT"
    assert error("D04", numeric(3), order=1, scaling="inscribed") == "DOE_INVALID_INPUT"
    assert error("D04", numeric(4), fraction=1) == "DOE_INVALID_INPUT"
    assert error("D04", [*numeric(2), CURING]) == "DOE_INVALID_INPUT"
    aliased = make("D04", numeric(4), order=1)
    assert aliased.metadata["resolution"] == 4 and aliased.metadata["alias_chains"]
    assert aliased.metadata["suggested_model"]["include_interactions"] is False


# --- D05 ---


def region_average(x_of, k):
    """The model's moment matrix by brute force on a fine midpoint grid."""
    axis = (np.arange(200) + 0.5) / 100 - 1
    grid = np.array(list(product(axis, repeat=k)))
    f = x_of(grid)
    return f.T @ f / len(f)


@pytest.mark.parametrize("runs", [6, 7, 8])
@pytest.mark.parametrize("criterion", ["D", "I"])
def test_optimal_designs_are_the_best_of_all(runs, criterion):
    """Two factors on a 3 × 3 grid: every possible design is compared."""
    x = quadratic(np.array(list(product((-1, 0, 1), repeat=2)), dtype=float))
    moments = region_average(quadratic, 2)
    chosen = np.array(list(combinations_with_replacement(range(9), runs)))
    information = np.einsum("nri,nrj->nij", x[chosen], x[chosen])
    determinants = np.linalg.det(information)
    keep = determinants > 1e-6
    design = make("D05", numeric(2), runs=runs, repeats=0, criterion=criterion)
    ours = quadratic(coded(design))
    if criterion == "D":
        assert np.linalg.det(ours.T @ ours) == close(determinants[keep].max())
    else:
        inverse = np.linalg.inv(information[keep])
        best = np.einsum("nij,ji->n", inverse, moments).min()
        found = design.metadata["optimality"]["average_variance"]
        assert found == close(best, rel=1e-4)
        assert np.trace(np.linalg.inv(ours.T @ ours) @ moments) == close(found, rel=1e-4)


def test_optimal_cubic_in_one_factor():
    # The continuous D-optimal cubic design has its points at ±1 and ±1/√5 = ±0.447.
    design = make("D05", numeric(1), model="cubic", runs=4, repeats=0, candidate_levels=21)
    assert sorted(coded(design)[:, 0]) == close([-1, -0.4, 0.4, 1], abs=0.11)
    assert design.metadata["suggested_model"]["type"] == "cubic"


def test_optimal_design_with_categorical_and_fixed_levels():
    spec = [{"name": "水膠比", "levels": [0.3, 0.35, 0.5]}, *numeric(1), CURING]
    design = make("D05", spec)
    assert {run["actual"]["水膠比"] for run in design.runs} <= {0.3, 0.35, 0.5}
    assert {run["actual"]["養護"] for run in design.runs} == set(CURING["levels"])
    assert "養護" not in design.runs[0]["coded"]
    assert design.metadata["diagnostics"]["model_terms"] == 12
    assert design.metadata["diagnostics"]["pure_error_df"] >= 3
    again = generate_design("D05", DesignRequest(spec, {}, 99))
    key = "std_order"

    def ordered(result):
        return [r["actual"] for r in sorted(result.runs, key=lambda r: r[key])]

    assert ordered(design) == ordered(again)  # the seed only changes the run order


def test_optimal_design_rejections():
    two = [{"name": "x", "levels": [1, 2]}, *numeric(1)]
    assert error("D05", two) == "DOE_RANK_DEFICIENT"
    assert make("D05", two, model="linear").runs
    assert error("D05", numeric(3), runs=12) == "DOE_INFEASIBLE_DESIGN"
    assert error("D05", numeric(8), candidate_levels=5) == "DOE_INFEASIBLE_DESIGN"
    assert error("D05", numeric(2), model="special_cubic") == "DOE_INVALID_INPUT"


# --- D07 ---


def star_discrepancy(table):
    n, k = table.shape
    x = (2 * table - 1) / (2 * n)
    corners = np.array(list(product(*(np.r_[np.unique(x[:, j]), 1] for j in range(k)))))
    volume = corners.prod(axis=1)
    opened = (x[None] < corners[:, None]).all(axis=2).mean(axis=1)
    closed = (x[None] <= corners[:, None]).all(axis=2).mean(axis=1)
    return max((volume - opened).max(), (closed - volume).max())


def test_u_tables_match_published_discrepancies():
    # L∞ star discrepancies of the recommended columns, from Fang's U table usage tables.
    published = {(5, (1, 2)): 0.3100, (5, (1, 2, 4)): 0.4570, (7, (1, 3)): 0.2398,
                 (7, (1, 2, 3)): 0.3721}
    for (runs, generators), value in published.items():
        assert star_discrepancy(lattice(runs, generators, False)) == close(value, abs=1e-4)
    assert star_discrepancy(lattice(9, (1, 3), True)) == close(0.1574, abs=1e-4)


def test_centered_discrepancy_formula():
    table = lattice(7, (1, 3), False)
    x = (2 * table - 1) / 14
    d = np.abs(x - 0.5)
    one = np.prod(1 + d / 2 - d**2 / 2, axis=1).sum()
    two = sum(
        np.prod(1 + d[i] / 2 + d[j] / 2 - np.abs(x[i] - x[j]) / 2)
        for i in range(7) for j in range(7)
    )
    assert discrepancy(table, [7, 7]) == close(np.sqrt((13 / 12) ** 2 - 2 / 7 * one + two / 49))


@pytest.mark.parametrize(("k", "runs"), [(2, 7), (3, 9), (4, 12), (5, 20), (8, 31)])
def test_uniform_designs(k, runs):
    design = make("uniform", numeric(k), runs=runs, randomize=False)
    details = design.metadata["uniformity"]
    assert details["table"].endswith(f"{runs}({runs}^{k})")
    actual = np.array([list(run["actual"].values()) for run in design.runs])
    for column in actual.T:  # every factor takes each of n equally spaced settings once
        assert np.sort(column) == close(np.linspace(10, 20, runs))
    star = details["construction"] == "u_star"
    table = lattice(runs, tuple(details["generators"]), star)
    assert np.round((actual - 10) / 10 * (runs - 1)) + 1 == close(table)
    assert details["centered_l2"] < details["random_centered_l2"]


def test_uniform_design_with_own_levels_is_not_called_a_u_table():
    spec = [{"name": "齡期", "levels": [7, 28, 56, 91]}, *numeric(2), CURING]
    design = make("D07", spec)
    details = design.metadata["uniformity"]
    assert details["construction"] == "optimized" and details["table"] is None
    assert len(design.runs) == 12
    ages = [run["actual"]["齡期"] for run in design.runs]
    assert all(ages.count(age) == 3 for age in (7, 28, 56, 91))
    assert sorted({run["coded"]["齡期"] for run in design.runs}) == close([-1, -0.5, 1 / 6, 1])
    assert details["centered_l2"] < details["random_centered_l2"]
    assert error("D07", spec, runs=13) == "DOE_INFEASIBLE_DESIGN"
    assert error("D07", spec, construction="u_table") == "DOE_INVALID_INPUT"


def test_uniform_design_limits():
    assert error("D07", numeric(3), runs=6, construction="u_table") == "DOE_INFEASIBLE_DESIGN"
    assert make("D07", numeric(3), runs=6).metadata["uniformity"]["table"] == "U*6(6^3)"
    assert error("D07", numeric(3), runs=101) == "DOE_INFEASIBLE_DESIGN"
    small = make("D07", numeric(3), runs=9).metadata
    assert small["suggested_model"] == {"type": "linear", "include_interactions": False}
    assert any("不足以估計" in warning for warning in small["warnings"])
    large = make("D07", numeric(3), runs=30).metadata
    assert large["suggested_model"] == {"type": "quadratic", "include_interactions": True}


# --- D08 ---


def test_response_surface_stages():
    first = make("D08", numeric(3), stage="first_order")
    assert [run["point_type"] for run in first.runs].count("center") == 4
    assert first.metadata["suggested_model"] == {"type": "linear", "include_interactions": True}
    for kind, method, options in (("ccd", "D10", {}), ("bbd", "D09", {}),
                                  ("ccd_face", "D10", {"alpha": "face"})):
        second = make("D08", numeric(3), design=kind)
        assert second.method_id == "D08" and second.runs == make(method, numeric(3), **options).runs
    assert error("D08", numeric(3), stage="first_order", design="bbd") == "DOE_INVALID_INPUT"
    assert error("D08", numeric(3), design="bbd", scaling="inscribed") == "DOE_INVALID_INPUT"
    assert error("D08", [*numeric(2), CURING]) == "DOE_INVALID_INPUT"


def observations(columns, coding):
    return [
        {
            "coded": dict(zip(columns, row, strict=True)),
            "actual": {
                n: coding[n]["center"] + coding[n]["unit"] * v
                for n, v in zip(columns, row, strict=True)
            },
        }
        for row in zip(*columns.values(), strict=True)
    ]


def test_canonical_analysis_matches_r_and_rsm():
    coding = {"a": {"center": 85, "unit": 5}, "b": {"center": 175, "unit": 5}}
    result = chem() | {"coding": coding}
    reading = canonical_analysis(result, observations({"a": A, "b": B}, coding))
    expected = reference("canonical")
    assert reading["coded"] == close({k: expected[k] for k in "ab"}, rel=1e-7)
    assert reading["predicted"] == close(expected["predicted"], rel=1e-9)
    values = [axis["eigenvalue"] for axis in reading["axes"]]
    assert values == close([expected["eigen1"], expected["eigen2"]], rel=1e-7)
    # Published in the vignette of the R package rsm.
    assert values == close([-1.3186949, -0.9233027], abs=1e-6)
    assert reading["nature"] == "maximum" and reading["inside"] and not reading["ridge"]


def test_canonical_analysis_of_other_shapes():
    grid = observations(
        {"a": [-1, 1, -1, 1, 0], "b": [-1, -1, 1, 1, 0]},
        coding := {"a": {"center": 0, "unit": 1}, "b": {"center": 0, "unit": 1}},
    )

    def reading(a, b, ab, aa, bb):
        terms = {"截距": 5, "a": a, "b": b, "a×b": ab, "a²": aa, "b²": bb}
        rows = [{"term": k, "estimate": v} for k, v in terms.items()]
        result = {"coefficients": rows, "terms": list(terms)[1:], "coding": coding}
        return canonical_analysis(result, grid)

    assert reading(0, 0, 0, 1, 2)["nature"] == "minimum"
    assert reading(0, 0, 4, 1, 1)["nature"] == "saddle"
    far = reading(4, 0, 0, -1, -1)
    assert far["coded"] == close({"a": 2, "b": 0}) and not far["inside"]
    assert far["predicted"] == close(9)
    assert reading(1, 1, 0, -1, -0.01)["ridge"]
    assert reading(1, 1, 0, -1, 0) is None


def test_steepest_path_by_hand():
    # Montgomery, section 11.2: y = 40.44 + 0.775 x1 + 0.325 x2, time 35 ± 5, temperature 155 ± 5.
    coding = {"t": {"center": 35, "unit": 5}, "T": {"center": 155, "unit": 5}}
    rows = observations({"t": [-1, 1, -1, 1, 0], "T": [-1, -1, 1, 1, 0]}, coding)
    result = {
        "coefficients": [
            {"term": "截距", "estimate": 40.44, "p": 0},
            {"term": "t", "estimate": 0.775, "p": 0.001},
            {"term": "T", "estimate": 0.325, "p": 0.02},
        ],
        "terms": ["t", "T"],
        "coding": coding,
    }
    factors = [{"name": "t"}, {"name": "T", "limit_min": 153}]
    path = steepest_path(result, rows, factors)
    assert path["base_factor"] == "t" and path["significant"]
    # Published: one step of 5 minutes goes with 0.42 × 5 = 2.1 degrees.
    assert path["ascent"][2]["settings"] == close({"t": 40, "T": 157.1}, abs=0.01)
    assert path["ascent"][2]["predicted"] == close(40.44 + 0.775 + 0.325**2 / 0.775)
    assert [point["inside"] for point in path["ascent"]] == [True] * 3 + [False] * 4
    assert len(path["descent"]) == 2  # the next step would fall below 153 degrees


def test_steepest_path_keeps_amounts_from_turning_negative():
    def descent(center):
        coding = {"a": {"center": center, "unit": 10}}
        rows = observations({"a": [-1, 0, 1]}, coding)
        coefficients = [{"term": "截距", "estimate": 1, "p": 0},
                        {"term": "a", "estimate": 1, "p": 0.01}]
        result = {"coefficients": coefficients, "terms": ["a"], "coding": coding}
        path = steepest_path(result, rows, [{"name": "a"}])["descent"]
        return [point["settings"]["a"] for point in path]

    assert descent(12) == [12, 7, 2]
    assert descent(0) == [0, -5, -10, -15, -20, -25, -30]  # tested below zero: no such limit
