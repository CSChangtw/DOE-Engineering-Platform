"""Checks that a design can support its intended model."""

from itertools import combinations
from typing import Any

import numpy as np

from app.doe_engine.errors import DOEError
from app.doe_engine.rank import model_rank


def quadratic_model_matrix(coded: np.ndarray) -> np.ndarray:
    """Columns: intercept, linear, two-factor interactions, pure quadratic."""
    k = coded.shape[1]
    columns = [np.ones(len(coded))]
    columns += [coded[:, i] for i in range(k)]
    columns += [coded[:, i] * coded[:, j] for i, j in combinations(range(k), 2)]
    columns += [coded[:, i] ** 2 for i in range(k)]
    return np.column_stack(columns)


def quadratic_diagnostics(
    coded: np.ndarray, replicates: int, blocks: int = 1
) -> tuple[dict[str, Any], list[str]]:
    """Diagnose one replicate of a design for the full second-order model."""
    return model_diagnostics(
        quadratic_model_matrix(coded), coded, replicates, blocks,
        model="quadratic", advice="請增加中心點或調整設計。",
    )


def model_diagnostics(
    matrix: np.ndarray,
    coded: np.ndarray,
    replicates: int,
    blocks: int,
    *,
    model: str,
    advice: str,
) -> tuple[dict[str, Any], list[str]]:
    """Diagnose one replicate of a design; reject it if the model is not estimable."""
    terms = matrix.shape[1]
    rank = model_rank(matrix)
    if rank < terms:
        raise DOEError(
            "DOE_RANK_DEFICIENT",
            f"設計矩陣秩不足，無法估計指定的模型；{advice}",
            rank=rank,
            model_terms=terms,
        )
    total = len(coded) * replicates
    distinct = len(np.unique(np.round(coded, 9), axis=0))
    # Pooled within-block repeats plus, for replicated designs, repeats across
    # replicates. Block effects use up (blocks - 1) of them.
    pure_error = total - distinct - (blocks - 1)
    diagnostics = {
        "model": model,
        "model_terms": terms,
        "rank": rank,
        "condition_number": float(np.linalg.cond(matrix)),
        "residual_df": total - terms - (blocks - 1),
        "lack_of_fit_df": distinct - terms,
        "pure_error_df": pure_error,
    }
    warnings = []
    if pure_error == 0:
        warnings.append("沒有重複點，無法估計純誤差，也無法執行失適性檢定。")
    if distinct == terms:
        warnings.append("相異設計點數等於模型項數，無法執行失適性檢定。")
    if diagnostics["residual_df"] < 1:
        warnings.append("沒有殘差自由度，無法做統計檢定；請增加中心點或整組重複次數。")
    return diagnostics, warnings
