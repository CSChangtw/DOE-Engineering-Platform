"""Replication, blocking and randomization shared by the design engines."""

import secrets
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.doe_engine.base import DesignRequest, DesignResult
from app.doe_engine.errors import DOEError
from app.doe_engine.options import get_choice, get_int

ENGINE_VERSION = "1.5.0"
MAX_SEED = 2**32 - 1


@dataclass
class Point:
    """One treatment combination, in standard order, before replication."""

    point_type: str
    coded: dict[str, float]
    actual: dict[str, Any]


def _resolve_seed(seed: int | None) -> int:
    if seed is None:
        return secrets.randbelow(MAX_SEED + 1)
    if not isinstance(seed, int) or isinstance(seed, bool) or not 0 <= seed <= MAX_SEED:
        raise DOEError(
            "DOE_INVALID_INPUT", "亂數種子必須是 0 到 4294967295 的整數。", random_seed=seed
        )
    return seed


def assemble(
    method_id: str,
    request: DesignRequest,
    points: list[Point],
    metadata: dict[str, Any],
    warnings: list[str],
) -> DesignResult:
    """Replicate the points, assign the run order, and record what is needed to reproduce it.

    A replicate is an independent repeat of the whole design (a separate batch).
    Several specimens cast from one batch are not replicates.
    """
    replicates = get_int(request.options, "replicates", 1, 1)
    blocking = get_choice(request.options, "blocking", None, (None, "replicate"))
    randomize = get_choice(request.options, "randomize", True, (True, False))
    if blocking and replicates < 2:
        raise DOEError("DOE_INVALID_INPUT", "以重複作為區集時，重複次數至少為 2。")

    size = len(points)
    total = size * replicates
    seed = None
    if randomize:
        # The legacy RandomState stream is frozen by NumPy, so a seed keeps
        # giving the same run order after a NumPy upgrade.
        seed = _resolve_seed(request.random_seed)
        rng = np.random.RandomState(seed)
        if blocking:
            order = [r * size + int(i) for r in range(replicates) for i in rng.permutation(size)]
        else:
            order = [int(i) for i in rng.permutation(total)]
    else:
        order = list(range(total))
        warnings = [*warnings, "未隨機化：時間或環境的趨勢可能與因子效應混淆。"]

    runs = []
    for run_order, index in enumerate(order, start=1):
        replicate, position = divmod(index, size)
        point = points[position]
        run = {
            "run_order": run_order,
            "std_order": index + 1,
            "replicate": replicate + 1,
            "point_type": point.point_type,
            "coded": dict(point.coded),
            "actual": dict(point.actual),
        }
        if blocking:
            run["block"] = replicate + 1
        runs.append(run)

    return DesignResult(
        method_id=method_id,
        runs=runs,
        metadata={
            "engine_version": ENGINE_VERSION,
            "design_size": total,
            "replicates": replicates,
            "blocking": blocking,
            "randomize": randomize,
            "random_seed": seed,
            **metadata,
            "warnings": warnings,
        },
    )
