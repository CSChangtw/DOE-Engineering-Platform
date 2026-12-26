"""Fractional factorial, Taguchi and mixture designs, their models and published examples."""

import csv
from itertools import combinations
from pathlib import Path

import numpy as np
import pytest
from pyDOE3 import get_orthogonal_array

from app.doe_engine.base import DesignRequest
from app.doe_engine.errors import DOEError
from app.doe_engine.fractional_factorial import _WORDS, defining_words
from app.doe_engine.registry import generate_design
from app.doe_engine.taguchi import ARRAYS, column_levels, preferred_columns
from app.statistics.regression import MIXTURE_LINEAR, FactorData, fit_model
from app.statistics.signal_to_noise import analyse_levels, signal_to_noise

close = pytest.approx


def make(method, spec, **options):
    return generate_design(method, DesignRequest(spec, options, 7))


def error(method, spec, **options):
    with pytest.raises(DOEError) as caught:
        make(method, spec, **options)
    return caught.value


def two_level(k):
    return [{"name": "ABCDEFGHJK"[i], "low": 0, "high": 1} for i in range(k)]


def leveled(*counts):
    return [{"name": f"F{i}", "levels": list(range(n))} for i, n in enumerate(counts)]


def mix(*bounds):
    return [
        {"name": f"x{i + 1}", "type": "mixture", "low": low, "high": high}
        for i, (low, high) in enumerate(bounds)
    ]


def reference(case):
    path = Path(__file__).parent / "reference" / "reference.csv"
    with path.open() as file:
        return {name: float(value) for key, name, value in csv.reader(file) if key == case}


# --- D02 ---


@pytest.mark.parametrize(("k", "p"), list(_WORDS))
def test_fractions_have_the_stated_alias_structure(k, p):
    result = make("D02", two_level(k), fraction=p, randomize=False)
    signs = np.array([list(run["coded"].values()) for run in result.runs])
    assert len(signs) == len(np.unique(signs, axis=0)) == 2 ** (k - p)
    assert np.array_equal(signs.T @ signs, len(signs) * np.eye(k))
    names = [f["name"] for f in two_level(k)]

    def column(effect):
        return signs[:, [names.index(name) for name in effect.split("×")]].prod(axis=1)

    chains = result.metadata["alias_chains"]
    # Effects share a column exactly when they are listed together (up to sign: all +).
    columns = [column(chain[0]) for chain in chains]
    for chain, own in zip(chains, columns, strict=True):
        assert all(np.array_equal(column(effect), own) for effect in chain)
    gram = np.array(columns) @ np.array(columns).T
    assert np.array_equal(gram, len(signs) * np.eye(len(columns)))
    assert sum(map(len, chains)) == k + k * (k - 1) // 2
    assert all((column(word) == 1).all() for word in result.metadata["defining_relation"])
    assert result.metadata["resolution"] == min(map(len, defining_words(k, p)))


def test_published_resolutions():
    # Montgomery, Design and Analysis of Experiments, table 8.14.
    published = {(3, 1): 3, (4, 1): 4, (5, 1): 5, (5, 2): 3, (6, 1): 6, (6, 2): 4, (6, 3): 3,
                 (7, 1): 7, (7, 2): 4, (7, 3): 4, (7, 4): 3, (8, 2): 5, (8, 3): 4, (8, 4): 4,
                 (9, 2): 6, (9, 3): 4, (9, 4): 4, (9, 5): 3, (10, 3): 5, (10, 4): 4,
                 (10, 5): 4, (10, 6): 3}
    assert {key: len(defining_words(*key)[0]) for key in published} == published


def test_fraction_defaults_and_settings():
    assert make("D02", two_level(7)).metadata["fraction"] == 3  # 16 runs, resolution IV
    assert make("D02", two_level(3)).metadata["resolution"] == 3
    spec = [*two_level(3), {"name": "養護", "type": "categorical", "levels": ["水", "蒸氣"]}]
    result = make("D02", spec)
    assert {run["actual"]["養護"] for run in result.runs} == {"水", "蒸氣"}
    assert "養護" not in result.runs[0]["coded"]
    assert error("D02", spec, center_points=2).code == "DOE_INVALID_INPUT"
    centered = make("D02", two_level(4), center_points=3)
    assert [r["actual"]["A"] for r in centered.runs if r["point_type"] == "center"] == [0.5] * 3
    assert error("D02", two_level(4), fraction=2).details["available"] == [1]
    assert error("D02", leveled(2, 2, 3)).code == "DOE_INVALID_INPUT"
    assert error("D02", two_level(2)).code == "DOE_INVALID_INPUT"


# --- D03 ---


@pytest.mark.parametrize("name", list(ARRAYS))
def test_arrays_match_published_tables(name):
    array = np.array(ARRAYS[name])
    # Every pair of columns holds every combination of levels equally often.
    for i, j in combinations(range(array.shape[1]), 2):
        levels = column_levels(name)
        _, counts = np.unique(array[:, [i, j]], axis=0, return_counts=True)
        assert len(counts) == levels[i] * levels[j] and len(set(counts)) == 1
    # pyDOE3 stores L18 with its first two columns merged into one of six levels.
    other = {"L18(2^1×3^7)": "L18(6^1 3^6)", "L27(3^13)": "L27(2^1 3^12)"}.get(name, name)
    if name.startswith("L18"):
        array = np.column_stack([array[:, 0] * 3 + array[:, 1], array[:, 2:]])
    assert np.array_equal(array, get_orthogonal_array(other))


@pytest.mark.parametrize(
    ("counts", "array"),
    [((2, 2, 2), "L4"), ((2,) * 4, "L8"), ((3, 3, 3, 3), "L9"), ((2,) * 9, "L12"),
     ((2,) * 13, "L16(2"), ((4,) * 5, "L16(4"), ((2, 3, 3), "L18"), ((5,) * 6, "L25"),
     ((3,) * 8, "L27")],
)
def test_the_smallest_array_that_fits_is_used(counts, array):
    result = make("taguchi", leveled(*counts), randomize=False)
    assert result.metadata["array"].startswith(array)
    table = np.array(ARRAYS[result.metadata["array"]])
    columns = list(result.metadata["columns"].values())
    actual = np.array([list(run["actual"].values()) for run in result.runs])
    assert np.array_equal(actual, table[:, [c - 1 for c in columns]])


@pytest.mark.parametrize(
    ("array", "factors"), [("L8(2^7)", 4), ("L16(2^15)", 5), ("L16(2^15)", 8), ("L27(3^13)", 4)]
)
def test_few_factors_stay_clear_of_interactions(array, factors):
    table = np.array(ARRAYS[array])[:, [c - 1 for c in preferred_columns(array, factors)[:factors]]]
    for i in range(factors):
        for j, k in combinations([x for x in range(factors) if x != i], 2):
            _, counts = np.unique(table[:, [i, j, k]], axis=0, return_counts=True)
            assert len(counts) == (table.max() + 1) ** 3 and len(set(counts)) == 1


def test_array_choice_errors():
    assert error("D03", leveled(2, 6)).code == "DOE_INFEASIBLE_DESIGN"
    assert error("D03", leveled(3, 3), array="L8(2^7)").code == "DOE_INFEASIBLE_DESIGN"
    assert error("D03", leveled(3, 3), array="L99").code == "DOE_INVALID_INPUT"
    chosen = make("D03", leveled(3, 3), array="L9(3^4)", columns=[4, 2])
    assert chosen.metadata["columns"] == {"F0": 4, "F1": 2}
    for columns in ([1], [1, 1], [0, 1], [1, 9], [1, True], [1, [2]], "12"):
        failure = error("D03", leveled(3, 3), array="L9(3^4)", columns=columns)
        assert failure.code == "DOE_INVALID_INPUT"
    saturated = make("D03", leveled(3, 3, 3, 3)).metadata["warnings"]
    assert any("自由度" in warning for warning in saturated)


L9 = [dict(zip("ABC", row, strict=True)) for row in np.array(ARRAYS["L9(3^4)"])[:, [0, 1, 2]] + 1]
REPEATS = [
    [41.2, 42.0, 40.3], [45.1, 44.2, 46.0], [39.9, 41.5, 40.8], [50.2, 49.1, 51.3],
    [47.7, 48.8, 46.9], [44.4, 43.0, 45.5], [52.6, 53.9, 51.8], [55.0, 54.1, 56.2],
    [49.5, 48.1, 50.4],
]


def test_signal_to_noise_matches_r():
    expected = reference("l9")
    for goal in ("larger", "smaller", "nominal"):
        ours = [signal_to_noise(row, goal) for row in REPEATS]
        assert ours == close([expected[f"{goal}{i}"] for i in range(1, 10)], rel=1e-9)
    settings = [{k: int(v) for k, v in row.items()} for row in L9]
    result = analyse_levels(list("ABC"), settings, REPEATS, "larger")
    assert [row["ss"] for row in result["anova"][:4]] == close(
        [expected[f"ss{i}"] for i in range(1, 5)], rel=1e-7
    )
    assert [row["p"] for row in result["anova"][:3]] == close(
        [expected[f"p{i}"] for i in range(1, 4)], rel=1e-7
    )
    assert sum(row["contribution"] for row in result["anova"][:4]) == close(100)
    assert list(result["optimum"]["settings"].values()) == [
        expected[f"best{i}"] for i in (1, 2, 3)
    ]
    assert result["optimum"]["signal_to_noise"] == close(expected["predicted"], rel=1e-9)
    assert sorted(factor["rank"] for factor in result["factors"]) == [1, 2, 3]


def test_signal_to_noise_by_hand():
    assert signal_to_noise([10, 10], "larger") == close(20)
    assert signal_to_noise([0.1, 0.1], "smaller") == close(20)
    assert signal_to_noise([9, 11], "nominal") == close(10 * np.log10(50))
    for values, goal in (([1, 0], "larger"), ([0, 0], "smaller"), ([-1, 2], "smaller"),
                         ([5, 5], "nominal"), ([5], "nominal")):
        with pytest.raises(DOEError):
            signal_to_noise(values, goal)
    with pytest.raises(DOEError) as caught:
        analyse_levels(["A", "B"], [{"A": 1, "B": 1}, {"A": 2, "B": 2}, {"A": 1, "B": 2}],
                       [[1, 2]] * 3, "larger")
    assert caught.value.code == "DOE_RANK_DEFICIENT"


# --- D06 ---


def points(result, kind=None, key="actual"):
    return np.array(
        [list(r[key].values()) for r in result.runs if kind in (None, r["point_type"])]
    )


@pytest.mark.parametrize(("q", "degree", "count"), [(3, 2, 6), (3, 3, 10), (4, 2, 10), (5, 3, 35)])
def test_simplex_lattice(q, degree, count):
    result = make("D06", mix(*[(0, 1)] * q), degree=degree, center_points=0)
    found = points(result)
    assert len(found) == len(np.unique(found, axis=0)) == count
    assert found.sum(axis=1) == close(1)
    assert np.allclose(found * degree, np.round(found * degree))


def test_simplex_centroid_with_bounds_and_total():
    # Binder of 400 kg: at least 200 cement, 40 slag, 0 fly ash.
    spec = mix((200, 360), (40, 200), (0, 160))
    result = make("D06", spec, design="simplex_centroid", total=400, center_points=0,
                  model="special_cubic")
    found = points(result)
    assert len(found) == 7 and found.sum(axis=1) == close(400)
    assert (found >= [200, 40, 0]).all() and (found <= [360, 200, 160]).all()
    assert result.metadata["coding"]["x1"] == {"center": 200, "unit": 160}
    assert points(result, key="coded").sum(axis=1) == close(1)


def test_extreme_vertices_match_mclean_and_anderson():
    # Flare experiment, Technometrics 8 (1966): magnesium, sodium nitrate, strontium
    # nitrate, binder. Published vertices.
    spec = mix((0.40, 0.60), (0.10, 0.50), (0.10, 0.50), (0.03, 0.08))
    result = make("D06", spec, design="extreme_vertices", center_points=1, randomize=False)
    published = {
        (0.40, 0.10, 0.47, 0.03), (0.40, 0.10, 0.42, 0.08), (0.60, 0.10, 0.27, 0.03),
        (0.60, 0.10, 0.22, 0.08), (0.40, 0.47, 0.10, 0.03), (0.40, 0.42, 0.10, 0.08),
        (0.60, 0.27, 0.10, 0.03), (0.60, 0.22, 0.10, 0.08),
    }
    assert {tuple(np.round(row, 9)) for row in points(result, "vertex")} == published
    assert points(result, "center")[0] == close([0.5, 0.2225, 0.2225, 0.055])
    assert len(points(result, "edge")) == 12  # the region has six faces and twelve edges


def test_extreme_vertices_of_a_plain_simplex_are_its_corners():
    result = make("D06", mix(*[(0, 1)] * 4), design="extreme_vertices", center_points=0)
    assert np.array_equal(np.sort(points(result, "vertex"), axis=0)[-1], np.ones(4))
    assert len(points(result, "vertex")) == 4 and len(points(result, "edge")) == 6


@pytest.mark.parametrize("seed", range(6))
def test_random_regions(seed):
    """Every point satisfies the bounds and the total, whatever the region."""
    rng = np.random.default_rng(seed)
    q = int(rng.integers(3, 7))
    low = rng.uniform(0, 0.8 / q, q)
    high = np.minimum(low + rng.uniform(0.1, 0.6, q), 1)
    if high.sum() <= 1.02:
        high = np.minimum(high + 0.3, 1)
    result = make("D06", mix(*zip(low.tolist(), high.tolist(), strict=True)),
                  design="extreme_vertices", model="linear")
    found = points(result)
    assert found.sum(axis=1) == close(1, abs=1e-9)
    assert (found >= low - 1e-9).all() and (found <= high + 1e-9).all()
    vertices = points(result, "vertex")
    on_bound = np.isclose(vertices, low) | np.isclose(vertices, high)
    assert (on_bound.sum(axis=1) >= q - 1).all()


def test_mixture_rejections():
    third = (0.0, 0.3)
    assert error("D06", mix(third, third, third)).code == "DOE_INFEASIBLE_DESIGN"
    assert error("D06", mix((0.4, 1), (0.4, 1), (0.2, 1))).code == "DOE_INFEASIBLE_DESIGN"
    # Upper bounds cut the simplex, so a lattice would leave the region.
    cut = mix((0, 0.5), (0, 1), (0, 1))
    assert "極端頂點" in error("D06", cut).message
    assert make("D06", cut, design="extreme_vertices").runs
    assert error("D06", mix((0, 1), (0, 1), (0, 1)), degree=1).code == "DOE_RANK_DEFICIENT"
    assert make("D06", mix((0, 1), (0, 1), (0, 1)), degree=1, model="linear").runs
    assert error("D06", two_level(3)).code == "DOE_INVALID_INPUT"
    assert error("D06", mix((0, 1), (0, 1))).code == "DOE_INVALID_INPUT"
    assert error("D06", mix((-0.1, 1), (0, 1), (0, 1))).code == "DOE_INVALID_FACTOR_RANGE"
    assert error("D06", mix((0, 2), (0, 1), (0, 1))).code == "DOE_INVALID_FACTOR_RANGE"
    assert error("D06", mix((0, 1), (0, 1), (0, 1)), edge_points=True).code == "DOE_INVALID_INPUT"
    for method in ("D01", "D02", "D03", "D09", "D10"):
        assert error(method, mix((0, 1), (0, 1), (0, 1))).code == "DOE_INVALID_INPUT"


def check_mixture(result, case, crossed):
    expected = reference(case)
    rows = result["coefficients"]
    count = len(rows)
    assert [r["estimate"] for r in rows] == close([expected[f"coef{i + 1}"] for i in range(count)],
                                                  rel=1e-7)
    assert [r["std_error"] for r in rows] == close([expected[f"se{i + 1}"] for i in range(count)],
                                                   rel=1e-7)
    assert [r["p"] for r in rows[-crossed:]] == close(
        [expected[f"cross_p{i + 1}"] for i in range(crossed)], rel=1e-7
    )
    anova = {row["source"]: row for row in result["anova"]}
    for name, source in (("linear", MIXTURE_LINEAR), ("model", "模型")):
        assert [anova[source][key] for key in ("ss", "df", "p")] == close(
            [expected[f"{name}_{key}"] for key in ("ss", "df", "p")], rel=1e-7
        )
    summary = result["summary"]
    assert [anova["殘差"]["ss"], summary["r2"], summary["adjusted_r2"],
            result["cross_validation"]["predicted_r2"], summary["aic"], summary["bic"]] == close(
        [expected[key] for key in ("residual_ss", "r2", "adj_r2", "pred_r2", "aic", "bic")],
        rel=1e-7,
    )


YARN_A = [1, 1, .5, .5, .5, 0, 0, 0, 0, 0, 0, 0, .5, .5, .5]
YARN_B = [0, 0, .5, .5, .5, 1, 1, .5, .5, .5, 0, 0, 0, 0, 0]
YARN_Y = [11.0, 12.4, 15.0, 14.8, 16.1, 8.8, 10.0, 10.0, 9.7, 11.8, 16.8, 16.0, 17.7, 16.4, 16.6]


def test_yarn_matches_r_and_cornell():
    c = [1 - a - b for a, b in zip(YARN_A, YARN_B, strict=True)]
    factors = [FactorData(n, x, component=True) for n, x in (("a", YARN_A), ("b", YARN_B), ("c", c))]
    cells = [f"{a} {b}" for a, b in zip(YARN_A, YARN_B, strict=True)]
    result = fit_model(factors, YARN_Y, cells, mixture="quadratic")
    check_mixture(result, "yarn", 3)
    published = [11.7, 9.4, 16.4, 19.0, 11.4, -9.6]
    assert [round(r["estimate"], 1) for r in result["coefficients"]] == published
    assert result["coefficients"][0]["p"] is None and result["coefficients"][0]["vif"] is None
    assert result["lack_of_fit"]["pure_error"]["df"] == 9


def test_special_cubic_with_blocks_matches_r():
    rows = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (.5, .5, 0), (.5, 0, .5), (0, .5, .5),
            (1 / 3, 1 / 3, 1 / 3)] * 2
    y = [30.1, 42.3, 25.7, 41.0, 33.9, 30.2, 44.5, 31.6, 43.1, 27.9, 41.5, 35.8, 32.6, 45.2]
    factors = [FactorData(n, [row[i] for row in rows], component=True) for i, n in enumerate("abc")]
    result = fit_model(factors, y, [str(r) for r in rows], [1] * 7 + [2] * 7,
                       mixture="special_cubic")
    check_mixture(result, "cubic", 4)
