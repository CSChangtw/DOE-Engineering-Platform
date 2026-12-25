from collections.abc import Sequence
from typing import Any

import numpy as np


def describe(batches: Sequence[Sequence[float]]) -> dict[str, Any]:
    """Describe batch means, plus the pooled specimen scatter within batches."""
    means = np.array([np.mean(values) for values in batches])
    deviation = float(means.std(ddof=1)) if len(means) > 1 else None
    within_df = sum(len(values) - 1 for values in batches)
    within_ss = sum(float(((np.asarray(v) - np.mean(v)) ** 2).sum()) for v in batches)
    mean = float(means.mean())
    q1, median, q3 = (float(q) for q in np.percentile(means, [25, 50, 75]))
    return {
        "batches": len(batches),
        "specimens": sum(len(values) for values in batches),
        "mean": mean,
        "std": deviation,
        "cv_percent": deviation / mean * 100 if deviation is not None and mean > 0 else None,
        "min": float(means.min()),
        "q1": q1,
        "median": median,
        "q3": q3,
        "max": float(means.max()),
        "within_batch_std": (within_ss / within_df) ** 0.5 if within_df else None,
        "within_batch_df": within_df,
    }
