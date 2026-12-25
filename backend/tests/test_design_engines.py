from collections import Counter
from itertools import combinations, product

import numpy as np
import pytest
from pyDOE3 import bbdesign, ccdesign, fullfact

from app.doe_engine.base import DesignRequest
from app.doe_engine.box_behnken import edge_points
from app.doe_engine.central_composite import _GENERATORS, factorial_points
from app.doe_engine.errors import DOEError
from app.doe_engine.registry import generate_design

SEED = 20261225


def factors(k):
    return [{"name": f"X{i}", "type": "continuous", "low": 10, "high": 20} for i in range(k)]


def make(method, spec, seed=SEED, **options):
    return generate_design(method, DesignRequest(spec, options, seed))


def matrix(result, key="coded"):
    return np.array([list(run[key].values()) for run in result.runs], dtype=float)


def rows(array):
    """Order-independent view of a design, keeping duplicate rows."""
    return Counter(tuple(float(x) + 0.0 for x in row) for row in np.round(array, 6))


def error(method, spec, **options):
    with pytest.raises(DOEError) as caught:
        make(method, spec, **options)
    return caught.value


# --- Independent reference: pyDOE3 ---


@pytest.mark.parametrize("levels", [[2, 2, 2], [3, 3], [2, 3, 4]])
def test_full_factorial_matches_pydoe3(levels):
    spec = [{"name": f"X{i}", "levels": list(range(n))} for i, n in enumerate(levels)]
    assert rows(matrix(make("D01", spec), "actual")) == rows(fullfact(levels))


@pytest.mark.parametrize("k", [3, 4, 5])
def test_bbd_matches_pydoe3(k):
    result = make("bbd", factors(k), center_points=3)
    assert rows(matrix(result)) == rows(bbdesign(k, center=3))


@pytest.mark.parametrize("k", [2, 3, 4, 5])
@pytest.mark.parametrize(("alpha", "face"), [("rotatable", "ccc"), ("face", "ccf")])
def test_ccd_matches_pydoe3(k, alpha, face):
    result = make("ccd", factors(k), alpha=alpha, center_points=5)
    expected = ccdesign(k, center=(0, 5), alpha="rotatable", face=face)
    assert rows(matrix(result)) == rows(expected)


# --- Published properties ---


@pytest.mark.parametrize(("k", "count"), [(3, 12), (4, 24), (5, 40), (6, 48), (7, 56)])
def test_bbd_published_sizes_and_moments(k, count):
    points = np.array(edge_points(k))
    assert len(points) == len(np.unique(points, axis=0)) == count
    assert not points.sum(axis=0).any()
    gram = points.T @ points
    assert np.array_equal(gram, np.eye(k) * gram[0, 0])


def test_bbd_seven_factor_blocks_cover_each_pair_once():
    blocks = {tuple(np.flatnonzero(point)) for point in edge_points(7)}
    pairs = Counter(pair for block in blocks for pair in combinations(block, 2))
    assert len(blocks) == 7
    assert set(pairs.values()) == {1} and len(pairs) == 21


@pytest.mark.parametrize(
    ("k", "alpha"), [(2, 1.414214), (3, 1.681793), (4, 2.0), (5, 2.378414)]
)
def test_ccd_published_rotatable_alpha(k, alpha):
    assert make("ccd", factors(k)).metadata["alpha"] == pytest.approx(alpha, abs=1e-6)


@pytest.mark.parametrize(("k", "fraction"), sorted(_GENERATORS))
def test_ccd_fractions_have_resolution_v(k, fraction):
    points = np.array(factorial_points(k, fraction))
    assert len(np.unique(points, axis=0)) == 2 ** (k - fraction)
    effects = [points[:, i] for i in range(k)]
    effects += [points[:, i] * points[:, j] for i, j in combinations(range(k), 2)]
    effects = np.column_stack([np.ones(len(points)), *effects])
    assert np.array_equal(effects.T @ effects, np.eye(effects.shape[1]) * len(points))


def test_ccd_is_rotatable():
    points = matrix(make("ccd", factors(5), fraction=1))
    assert (points[:, 0] ** 4).sum() == pytest.approx(
        3 * (points[:, 0] ** 2 * points[:, 1] ** 2).sum()
    )


# --- Actual values, replication, randomization ---


def test_srs_full_factorial_example():
    spec = [{"factor_id": "A", "name": "水膠比", "type": "continuous", "levels": [0.35, 0.4, 0.45]}]
    result = make("full_factorial", spec, replicates=2, randomize=True)
    assert result.metadata["design_size"] == 6
    assert Counter(run["actual"]["水膠比"] for run in result.runs) == {0.35: 2, 0.4: 2, 0.45: 2}
    assert {run["coded"]["水膠比"] for run in result.runs} == {-1, 0, 1}


def test_srs_ccd_example():
    spec = [
        {"name": "水膠比", "type": "continuous", "low": 0.35, "high": 0.50},
        {"name": "爐石粉取代率", "type": "continuous", "low": 0.20, "high": 0.60},
    ]
    result = make("ccd", spec, center_points=5, alpha="rotatable", randomize=True)
    assert result.metadata["design_size"] == 13
    assert Counter(r["point_type"] for r in result.runs) == {
        "factorial": 4, "axial": 4, "center": 5,
    }
    values = matrix(result, "actual")
    assert values[:, 0].min() == pytest.approx(0.425 - 2**0.5 * 0.075)
    assert values[:, 1].max() == pytest.approx(0.4 + 2**0.5 * 0.2)
    assert result.metadata["diagnostics"] | {"condition_number": None} == {
        "model": "quadratic", "model_terms": 6, "rank": 6, "condition_number": None,
        "residual_df": 7, "lack_of_fit_df": 3, "pure_error_df": 4,
    }
    assert sum("軸點" in w for w in result.metadata["warnings"]) == 2


def test_inscribed_ccd_stays_in_range_and_coding_recovers_actual():
    result = make("ccd", factors(3), scaling="inscribed")
    actual = matrix(result, "actual")
    assert actual.min() == 10 and actual.max() == 20
    coding = result.metadata["coding"]["X0"]
    assert np.allclose(coding["center"] + coding["unit"] * matrix(result)[:, 0], actual[:, 0])


def test_categorical_levels():
    spec = [
        {"name": "養護", "type": "categorical", "levels": ["水養", "蒸養"]},
        {"name": "W/B", "levels": [0.3, 0.4]},
    ]
    result = make("D01", spec)
    combos = {tuple(run["actual"].values()) for run in result.runs}
    assert combos == set(product(["水養", "蒸養"], [0.3, 0.4]))
    assert all(list(run["coded"]) == ["W/B"] for run in result.runs)


def test_same_seed_reproduces_order_and_missing_seed_is_recorded():
    first, second = make("bbd", factors(3)), make("bbd", factors(3))
    assert first == second
    assert first.runs != make("bbd", factors(3), seed=1).runs
    unseeded = make("bbd", factors(3), seed=None)
    assert make("bbd", factors(3), seed=unseeded.metadata["random_seed"]) == unseeded


def test_run_order_for_known_seed_is_frozen():
    spec = [{"name": "A", "levels": [1, 2]}, {"name": "B", "levels": [1, 2, 3]}]
    order = [run["std_order"] for run in make("D01", spec, seed=42).runs]
    assert order == [1, 2, 6, 3, 5, 4]


def test_blocks_are_complete_replicates():
    result = make("bbd", factors(3), replicates=2, blocking="replicate")
    assert [run["block"] for run in result.runs] == [1] * 15 + [2] * 15
    halves = matrix(result)
    assert rows(halves[:15]) == rows(halves[15:])
    # 30 runs - 13 distinct points - 1 block contrast
    assert result.metadata["diagnostics"]["pure_error_df"] == 16


def test_unrandomized_design_keeps_standard_order_and_warns():
    result = make("ccd", factors(2), randomize=False)
    assert [run["std_order"] for run in result.runs] == list(range(1, 14))
    assert result.metadata["random_seed"] is None
    assert any("未隨機化" in warning for warning in result.metadata["warnings"])


# --- Rejected requests ---


def test_axial_points_outside_limits_are_rejected():
    spec = factors(2)
    spec[0]["limit_min"] = 9
    assert error("ccd", spec).code == "DOE_INFEASIBLE_DESIGN"
    assert make("ccd", spec, alpha="face").metadata["design_size"] == 13
    assert make("ccd", spec, scaling="inscribed").metadata["design_size"] == 13


def test_design_without_center_points_is_rank_deficient():
    assert error("ccd", factors(2), center_points=0).code == "DOE_RANK_DEFICIENT"
    assert error("bbd", factors(3), center_points=0).code == "DOE_RANK_DEFICIENT"


@pytest.mark.parametrize("method", ["ccd", "bbd", "D01"])
def test_reversed_range_is_rejected(method):
    spec = factors(3)
    spec[1] |= {"low": 0.5, "high": 0.35}
    caught = error(method, spec)
    assert caught.code == "DOE_INVALID_FACTOR_RANGE"
    assert caught.details["factor"] == "X1"


def test_oversized_design_is_rejected_before_building():
    spec = [{"name": f"X{i}", "levels": list(range(10))} for i in range(30)]
    assert error("D01", spec).code == "DOE_INFEASIBLE_DESIGN"
    assert error("bbd", factors(3), max_runs=14).code == "DOE_INFEASIBLE_DESIGN"


@pytest.mark.parametrize(
    ("method", "spec", "options"),
    [
        ("bbd", factors(2), {}),
        ("bbd", factors(8), {}),
        ("ccd", factors(1), {}),
        ("ccd", factors(4), {"fraction": 1}),
        ("ccd", factors(2), {"alpha": "typo"}),
        ("ccd", factors(2), {"alpha": -1}),
        ("ccd", factors(2), {"alpha": 10**400}),
        ("ccd", factors(2), {"max_runs": 10_001}),
        ("ccd", factors(2), {"centre_points": 5}),
        ("ccd", factors(2), {"replicates": 0}),
        ("ccd", factors(2), {"replicates": True}),
        ("ccd", factors(2), {"blocking": "replicate"}),
        ("ccd", [{"name": "A", "type": "categorical", "levels": ["a", "b"]}, *factors(1)], {}),
        ("D01", [], {}),
        ("D01", factors(1) * 2, {}),
        ("D01", [{"name": "A", "levels": [1]}], {}),
        ("D01", [{"name": "A", "levels": [1, 1.0]}], {}),
        ("D01", [{"name": "A", "levels": [1, float("nan")]}], {}),
        ("D01", [{"name": "A", "type": "mixture", "levels": [0.1, 0.2]}], {}),
    ],
)
def test_invalid_input_is_rejected(method, spec, options):
    assert error(method, spec, **options).code == "DOE_INVALID_INPUT"


@pytest.mark.parametrize("seed", [-1, 2**32, 1.5, True])
def test_invalid_seed_is_rejected(seed):
    with pytest.raises(DOEError):
        make("bbd", factors(3), seed=seed)


@pytest.mark.parametrize("method", ["D06", "taguchi", "nope"])
def test_unimplemented_method_is_rejected(method):
    assert error(method, factors(3)).code == "DOE_METHOD_NOT_SUPPORTED"
