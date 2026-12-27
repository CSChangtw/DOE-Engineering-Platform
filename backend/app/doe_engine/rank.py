"""How many terms of a model a set of runs can tell apart."""

import numpy as np

# Settings are stored rounded, which can make two identical columns differ by about 1e-9.
TOLERANCE = 1e-8


def model_rank(matrix: np.ndarray) -> int:
    return int(np.linalg.matrix_rank(matrix, rtol=TOLERANCE))
