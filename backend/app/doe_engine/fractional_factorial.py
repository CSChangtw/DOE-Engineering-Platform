"""D02 two-level fractional factorial designs, with their alias structure."""

from itertools import combinations, product
from math import prod
from typing import Any

from app.doe_engine.assembly import Point, assemble
from app.doe_engine.base import DesignEngine, DesignRequest, DesignResult
from app.doe_engine.errors import DOEError
from app.doe_engine.factors import ContinuousFactor, check_names, parse_continuous
from app.doe_engine.full_factorial import factor_levels
from app.doe_engine.options import check_known, check_size, get_int

MIN_FACTORS, MAX_FACTORS = 3, 10

# (factors, p) -> for each added factor, the base factors (A, B, ...) multiplied to give it.
# All are minimum aberration designs, confirmed by exhaustive search over the possible words.
_WORDS = {
    (3, 1): "AB",
    (4, 1): "ABC",
    (5, 1): "ABCD",
    (5, 2): "AB AC",
    (6, 1): "ABCDE",
    (6, 2): "ABC BCD",
    (6, 3): "AB AC BC",
    (7, 1): "ABCDEF",
    (7, 2): "ABCD ABDE",
    (7, 3): "ABC BCD ACD",
    (7, 4): "AB AC BC ABC",
    (8, 1): "ABCDEFG",
    (8, 2): "ABCD ABEF",
    (8, 3): "ABC ABD BCDE",
    (8, 4): "BCD ACD ABC ABD",
    (9, 1): "ABCDEFGH",
    (9, 2): "ACDFG BCEFG",
    (9, 3): "ABCD ACEF CDEF",
    (9, 4): "BCDE ACDE ABDE ABCE",
    (9, 5): "ABC BCD ACD ABD ABCD",
    (10, 1): "ABCDEFGHI",
    (10, 2): "ABCDE ABCFGH",
    (10, 3): "ABCG BCDE ACDF",
    (10, 4): "BCDF ACDF ABDE ABCE",
    (10, 5): "ABCD ABCE ABDE ACDE BCDE",
    (10, 6): "ABC BCD ACD ABD ABCD AB",
}
Word = frozenset[int]


def generators(k: int, fraction: int) -> list[tuple[int, ...]]:
    return [
        tuple("ABCDEFGHI".index(letter) for letter in word)
        for word in _WORDS[(k, fraction)].split()
    ]


def defining_words(k: int, fraction: int) -> list[Word]:
    """Every product of factors that is constant over the design, shortest first."""
    words: list[Word] = [frozenset()]
    for i, generator in enumerate(generators(k, fraction)):
        added = frozenset(generator) | {k - fraction + i}
        words += [word ^ added for word in words]
    return sorted(words[1:], key=lambda word: (len(word), sorted(word)))


def list_fractions() -> list[dict[str, Any]]:
    return [
        {
            "factors": k,
            "fraction": p,
            "runs": 2 ** (k - p),
            "resolution": len(defining_words(k, p)[0]),
        }
        for k, p in _WORDS
    ]


def alias_chains(k: int, words: list[Word]) -> list[list[Word]]:
    """Main effects and two-factor interactions grouped by the column they share."""
    effects = [frozenset(c) for size in (1, 2) for c in combinations(range(k), size)]
    chains, seen = [], set()
    for effect in effects:
        if effect not in seen:
            others = {effect ^ word for word in words}
            chain = [effect, *(e for e in effects if e in others)]
            seen.update(chain)
            chains.append(chain)
    return chains


def default_fraction(k: int) -> int:
    """The smallest design that keeps main effects clear of two-factor interactions."""
    clear = [p for (n, p) in _WORDS if n == k and len(defining_words(k, p)[0]) >= 4]
    return max(clear, default=1)


def _settings(factor: dict[str, Any]) -> tuple[Any, Any]:
    if factor.get("type", "continuous") == "continuous" and factor.get("low") is not None:
        parsed = parse_continuous(factor)
        return parsed.low, parsed.high
    levels = factor_levels(factor)
    if len(levels) != 2:
        raise DOEError(
            "DOE_INVALID_INPUT", "二水準部分因子設計的每個因子必須剛好兩個水準。",
            factor=factor["name"], levels=levels,
        )
    return levels[0], levels[1]


def _alias_structure(
    names: list[str], k: int, fraction: int, added: list[tuple[int, ...]]
) -> tuple[dict[str, Any], list[str]]:
    words = defining_words(k, fraction)
    resolution = len(words[0])

    def label(word: Word) -> str:
        return "×".join(names[i] for i in sorted(word))

    chains = [[label(effect) for effect in chain] for chain in alias_chains(k, words)]
    warnings = []
    if resolution == 3:
        warnings.append(
            "解析度 III：主效應與二因子交互作用混淆。只適合初步篩選，"
            "重要因子請再做試驗確認。"
        )
    elif resolution == 4:
        warnings.append(
            "解析度 IV：主效應不受二因子交互作用影響，但部分二因子交互作用彼此混淆，"
            "無法分辨是哪一個造成。"
        )
    return {
        "resolution": resolution,
        "generators": [
            f"{names[k - fraction + i]} = {label(frozenset(word))}" for i, word in enumerate(added)
        ],
        "defining_relation": [label(word) for word in words],
        "alias_chains": chains,
    }, warnings


def two_level_design(
    method_id: str, request: DesignRequest, fraction: int, center_points: int
) -> DesignResult:
    """A 2^(k-fraction) design with center points. A full factorial has no alias structure."""
    options = request.options
    names = [factor["name"] for factor in request.factors]
    settings = [_settings(factor) for factor in request.factors]
    k = len(names)
    if fraction and (k, fraction) not in _WORDS:
        raise DOEError(
            "DOE_INVALID_INPUT", "此因子數沒有這種部分因子設計。", factors=k,
            fraction=fraction, available=[p for (n, p) in _WORDS if n == k],
        )
    scales = {
        name: ContinuousFactor(name, *pair)
        for name, pair in zip(names, settings, strict=True)
        if not isinstance(pair[0], str)
    }
    if center_points and len(scales) < k:
        raise DOEError("DOE_INVALID_INPUT", "含類別因子的設計沒有中心點。")
    base = k - fraction
    check_size(options, 2**base + center_points)

    added = generators(k, fraction) if fraction else []
    points = []
    for row in product((-1, 1), repeat=base):
        signs = (*row, *(prod(row[i] for i in word) for word in added))
        actual = {
            name: pair[(sign + 1) // 2]
            for name, pair, sign in zip(names, settings, signs, strict=True)
        }
        coded = {n: float(s) for n, s in zip(names, signs, strict=True) if n in scales}
        points.append(Point("factorial", coded, actual))
    center = {name: scale.to_actual(0) for name, scale in scales.items()}
    points += [
        Point("center", dict.fromkeys(names, 0.0), center) for _ in range(center_points)
    ]

    metadata: dict[str, Any] = {"fraction": fraction, "center_points": center_points}
    warnings = []
    if fraction:
        details, warnings = _alias_structure(names, k, fraction, added)
        metadata |= details
    if get_int(options, "replicates", 1, 1) == 1 and center_points < 2:
        warnings.append("沒有重複點，無法估計純誤差，也無法執行失適性檢定。")
    return assemble(method_id, request, points, metadata, warnings)


class FractionalFactorialEngine(DesignEngine):
    method_id = "D02"

    def generate(self, request: DesignRequest) -> DesignResult:
        options = request.options
        check_known(options, {"fraction", "center_points"})
        check_names(request.factors, minimum=MIN_FACTORS, maximum=MAX_FACTORS)
        fraction = get_int(options, "fraction", default_fraction(len(request.factors)), 1)
        return two_level_design(
            self.method_id, request, fraction, get_int(options, "center_points", 0, 0)
        )
