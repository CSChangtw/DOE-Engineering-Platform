"""D03 Taguchi designs on standard orthogonal arrays.

In every array, each pair of columns contains every combination of levels equally often.
Column and row order follow the published tables.
"""

from itertools import product
from typing import Any

from app.doe_engine.assembly import Point, assemble
from app.doe_engine.base import DesignEngine, DesignRequest, DesignResult
from app.doe_engine.errors import DOEError
from app.doe_engine.factors import ContinuousFactor, check_names, is_number
from app.doe_engine.full_factorial import factor_levels
from app.doe_engine.options import check_known, check_size, get_choice, get_int

Array = list[tuple[int, ...]]


def _two_level(bits: int) -> Array:
    """The published tables number columns so that the first one changes most slowly."""
    size = 2**bits
    return [
        tuple(
            sum((row >> (bits - 1 - i)) & 1 for i in range(bits) if column >> i & 1) % 2
            for column in range(1, size)
        )
        for row in range(size)
    ]


def _linear(levels: int, columns: list[tuple[int, ...]]) -> Array:
    """Each column is a linear combination, modulo a prime, of the base columns."""
    return [
        tuple(sum(c * x for c, x in zip(column, row, strict=True)) % levels for column in columns)
        for row in product(range(levels), repeat=len(columns[0]))
    ]


def _parse(text: str) -> Array:
    return [tuple(int(level) for level in row) for row in text.split()]


# Multiplication by the two other nonzero elements of the four-element field.
_W, _W2 = (0, 2, 3, 1), (0, 3, 1, 2)

ARRAYS: dict[str, Array] = {
    "L4(2^3)": _two_level(2),
    "L8(2^7)": _two_level(3),
    "L9(3^4)": _linear(3, [(1, 0), (0, 1), (1, 1), (2, 1)]),
    "L12(2^11)": _parse(
        "00000000000 00000111111 00111000111 01011011001 01101101010 01110110100 "
        "10110011010 10101110001 10011101100 11100001101 11010100011 11001010110"
    ),
    "L16(2^15)": _two_level(4),
    "L16(4^5)": [
        (a, b, a ^ b, _W[a] ^ b, _W2[a] ^ b) for a, b in product(range(4), repeat=2)
    ],
    "L18(2^1×3^7)": _parse(
        "00000000 00111111 00222222 01001122 01112200 01220011 02010212 02121020 02202101 "
        "10022110 10100221 10211002 11012021 11120102 11201210 12021201 12102012 12210120"
    ),
    "L25(5^6)": _linear(5, [(1, 0), (0, 1), (1, 1), (2, 1), (3, 1), (4, 1)]),
    "L27(3^13)": _linear(
        3,
        [(1, 0, 0), (0, 1, 0), (1, 1, 0), (2, 1, 0), (0, 0, 1), (1, 0, 1), (2, 0, 1),
         (0, 1, 1), (1, 1, 1), (2, 1, 1), (0, 2, 1), (1, 2, 1), (2, 2, 1)],
    ),
}


# Order in which columns are used, so that few factors stay clear of two-factor interactions
# where the array allows it. Other arrays use their columns from left to right.
_PREFERRED = {
    "L8(2^7)": [1, 2, 4, 7, 3, 5, 6],
    "L27(3^13)": [1, 2, 5, 9, 10, 12, 13, 3, 4, 6, 7, 8, 11],
}


def column_levels(name: str) -> list[int]:
    return [max(column) + 1 for column in zip(*ARRAYS[name], strict=True)]


def preferred_columns(name: str, factors: int) -> list[int]:
    if name == "L16(2^15)":
        # Up to 5 factors: resolution V. Up to 8: resolution IV.
        first = [1, 2, 4, 8, 15] if factors <= 5 else [1, 2, 4, 8, 7, 11, 13, 14]
        return first + [c for c in range(1, 16) if c not in first]
    return _PREFERRED.get(name) or list(range(1, len(ARRAYS[name][0]) + 1))


def list_arrays() -> list[dict[str, Any]]:
    return [
        {"name": name, "runs": len(array), "column_levels": column_levels(name)}
        for name, array in ARRAYS.items()
    ]


def assign_columns(name: str, counts: list[int]) -> list[int] | None:
    """A column (from 1) for each factor's number of levels, or None if they do not fit."""
    levels = column_levels(name)
    free = preferred_columns(name, len(counts))
    chosen = []
    for count in counts:
        column = next((c for c in free if levels[c - 1] == count), None)
        if column is None:
            return None
        free = [c for c in free if c != column]
        chosen.append(column)
    return chosen


class TaguchiEngine(DesignEngine):
    method_id = "D03"

    def generate(self, request: DesignRequest) -> DesignResult:
        options = request.options
        check_known(options, {"array", "columns", "level_order"})
        check_names(request.factors, minimum=2)
        names = [factor["name"] for factor in request.factors]
        levels = [factor_levels(factor) for factor in request.factors]
        if get_choice(options, "level_order", "sorted", ("sorted", "given")) == "given":
            # Level 1 of the array is the first level the user listed, as in published tables.
            levels = [
                list(factor["levels"]) if factor.get("levels") else values
                for factor, values in zip(request.factors, levels, strict=True)
            ]
        counts = [len(values) for values in levels]
        array, columns = self._choose(options, counts)
        table = ARRAYS[array]
        check_size(options, len(table))

        scales = {
            name: ContinuousFactor(name, min(values), max(values))
            for name, values in zip(names, levels, strict=True)
            if is_number(values[0])
        }
        points = []
        for row in table:
            actual = {
                name: values[row[column - 1]]
                for name, values, column in zip(names, levels, columns, strict=True)
            }
            coded = {name: scale.to_coded(actual[name]) for name, scale in scales.items()}
            points.append(Point("factorial", coded, actual))

        warnings = [
            (
                "直交表用來估計主效應；二因子交互作用可能與主效應混淆。分析假設交互作用不大，"
                "選出的組合請做確認試驗。"
            )
        ]
        replicates = get_int(options, "replicates", 1, 1)
        free = len(table) - 1 - sum(count - 1 for count in counts)
        if replicates == 1 and free == 0:
            warnings.append(
                "所有自由度都用於估計因子，沒有誤差自由度，無法做 F 檢定；"
                "請增加整組重複次數，或改用較大的直交表。"
            )
        return assemble(
            self.method_id,
            request,
            points,
            {
                "array": array,
                "columns": dict(zip(names, columns, strict=True)),
                "levels": dict(zip(names, levels, strict=True)),
            },
            warnings,
        )

    def _choose(self, options: dict[str, Any], counts: list[int]) -> tuple[str, list[int]]:
        wanted, columns = options.get("array", "auto"), options.get("columns")
        if wanted != "auto" and wanted not in ARRAYS:
            raise DOEError(
                "DOE_INVALID_INPUT", "沒有這個直交表。", array=wanted, available=list(ARRAYS)
            )
        if columns is not None:
            if wanted == "auto":
                raise DOEError("DOE_INVALID_INPUT", "指定欄位時也要指定直交表。")
            available = column_levels(wanted)
            valid = (
                isinstance(columns, list)
                and len(columns) == len(counts) == len({str(c) for c in columns})
                and all(type(c) is int and 1 <= c <= len(available) for c in columns)
            )
            if not valid or any(
                available[c - 1] != n for c, n in zip(columns, counts, strict=True)
            ):
                raise DOEError(
                    "DOE_INVALID_INPUT",
                    "每個因子須指定一個不重複、且水準數相同的欄位。",
                    columns=columns, factor_levels=counts, column_levels=available,
                )
            return wanted, columns
        names = list(ARRAYS) if wanted == "auto" else [wanted]
        for name in sorted(names, key=lambda name: len(ARRAYS[name])):
            if chosen := assign_columns(name, counts):
                return name, chosen
        raise DOEError(
            "DOE_INFEASIBLE_DESIGN",
            "因子的水準數無法配入直交表；請調整水準數，或改用全因子設計。",
            factor_levels=counts,
            arrays={name: column_levels(name) for name in names},
        )
