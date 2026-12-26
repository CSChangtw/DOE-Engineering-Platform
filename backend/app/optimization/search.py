"""Search the tested region for the best compromise and the Pareto front."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.optimize import differential_evolution, minimize
from scipy.stats import qmc

from app.optimization.desirability import Goal, overall

SCREEN_POINTS = 1024
REFINED_COMBINATIONS = 4
FRONT_SIZE = 60
_FEASIBLE = 1e-9


@dataclass
class Problem:
    """Evaluate criteria at coded points, for one combination of categorical levels at a time.

    evaluate(points, combination) returns one column per goal. Points farther from the
    center than `reach` (squared coded distance) are extrapolation and not allowed.
    `mixture` marks the coordinates that are components, if any: they must sum to one, and do
    not count towards the distance. `linear` holds (matrix, bounds)
    of further limits matrix · x <= bounds.
    """

    goals: list[Goal]
    evaluate: Callable[[np.ndarray, Any], np.ndarray]
    low: np.ndarray
    high: np.ndarray
    reach: float
    combinations: list[Any]
    mixture: np.ndarray | None = None
    linear: tuple[np.ndarray, np.ndarray] | None = None

    def distance(self, points: np.ndarray) -> np.ndarray:
        process = points if self.mixture is None else points[:, ~self.mixture]
        return (process**2).sum(axis=1)

    def repair(self, points: np.ndarray) -> np.ndarray:
        """Bring points into the box and, for a mixture, onto the plane where they sum to one.

        Each component moves in proportion to the room it has left. Feasible points stay put,
        so every feasible mix can be reached.
        """
        points = np.clip(points, self.low, self.high)
        if self.mixture is None:
            return points
        excess = points[:, self.mixture].sum(axis=1, keepdims=True) - 1
        room = np.where(excess > 0, points - self.low, self.high - points) * self.mixture
        available = room.sum(axis=1, keepdims=True)
        share = np.divide(excess, available, out=np.zeros_like(excess), where=available > 0)
        return np.clip(points - share * room, self.low, self.high)

    def violation(self, points: np.ndarray, values: np.ndarray) -> np.ndarray:
        distance = self.distance(points)
        total = np.maximum(distance - self.reach, 0) / max(self.reach, 1e-12)
        if self.linear is not None:
            matrix, bounds = self.linear
            total = total + np.maximum(points @ matrix.T - bounds, 0).sum(axis=1)
        for goal, column in zip(self.goals, values.T, strict=True):
            if not goal.is_objective:
                total = total + goal.violation(column)
        return np.where(np.isfinite(values).all(axis=1), total, np.inf)

    def score(self, points: np.ndarray, combination: Any) -> np.ndarray:
        """Lower is better: infeasible > 2, unacceptable 1 to 2, otherwise minus desirability."""
        values = self.evaluate(points, combination)
        violation = self.violation(points, values)
        values = np.where(np.isfinite(values), values, 0)
        shortfall = sum(
            goal.shortfall(column)
            for goal, column in zip(self.goals, values.T, strict=True)
            if goal.is_objective
        )
        desirability = overall(self.goals, values)
        # The tiny distance term settles ties in favour of settings near the center.
        good = -desirability + 1e-7 * (points**2).sum(axis=1)
        unacceptable = 1 + shortfall / (1 + shortfall)
        with np.errstate(invalid="ignore"):
            infeasible = np.where(np.isinf(violation), 4, 2 + violation / (1 + violation))
        return np.where(
            violation > _FEASIBLE, infeasible, np.where(shortfall > 0, unacceptable, good)
        )


def _screen(problem: Problem, seed: int) -> np.ndarray:
    dimensions = len(problem.low)
    sample = qmc.Sobol(dimensions, seed=seed).random(SCREEN_POINTS)
    return problem.repair(problem.low + sample * (problem.high - problem.low))


def best_point(problem: Problem, seed: int) -> tuple[np.ndarray, Any, float]:
    """Global search: screen every combination, then refine the most promising ones."""
    points = _screen(problem, seed)
    screened = sorted(
        range(len(problem.combinations)),
        key=lambda i: problem.score(points, problem.combinations[i]).min(),
    )
    free = problem.high > problem.low
    best = (np.inf, points[0], problem.combinations[0])
    for index in screened[:REFINED_COMBINATIONS]:
        combination = problem.combinations[index]

        def score(free_values: np.ndarray, combination: Any = combination) -> np.ndarray:
            columns = np.atleast_2d(free_values.T)
            full = np.tile(problem.low, (len(columns), 1))
            full[:, free] = columns
            return problem.score(problem.repair(full), combination)

        scores = problem.score(points, combination)
        start = points[int(scores.argmin())]
        if free.any():
            bounds = list(zip(problem.low[free], problem.high[free], strict=True))
            found = differential_evolution(
                score, bounds, x0=start[free], rng=seed, vectorized=True, updating="deferred",
                popsize=12, maxiter=150, tol=1e-8, polish=False,
            )
            polished = minimize(
                lambda x: float(score(x)[0]), found.x, method="Nelder-Mead", bounds=bounds,
                options={"xatol": 1e-7, "fatol": 1e-10, "maxiter": 2000},
            )
            choice = polished.x if polished.fun < found.fun else found.x
            start = problem.low.copy()
            start[free] = choice
            start = problem.repair(start[None])[0]
        value = float(problem.score(start[None], combination)[0])
        if value < best[0]:
            best = (value, start, combination)
    return best[1], best[2], best[0]


def nondominated(losses: np.ndarray) -> np.ndarray:
    """Mask of rows for which no other row is at least as good everywhere and better somewhere."""
    keep = np.ones(len(losses), dtype=bool)
    for i, row in enumerate(losses):
        if keep[i]:
            dominated = (losses >= row).all(axis=1) & (losses > row).any(axis=1)
            keep &= ~dominated
    return keep


def _spread(losses: np.ndarray, size: int) -> np.ndarray:
    """Pick well-separated rows, always keeping the best row of every objective."""
    if len(losses) <= size:
        return np.arange(len(losses))
    span = np.ptp(losses, axis=0)
    scaled = (losses - losses.min(axis=0)) / np.where(span > 0, span, 1)
    chosen = list(dict.fromkeys(int(i) for i in scaled.argmin(axis=0)))
    distance = np.min([((scaled - scaled[i]) ** 2).sum(axis=1) for i in chosen], axis=0)
    while len(chosen) < size:
        chosen.append(int(distance.argmax()))
        distance = np.minimum(distance, ((scaled - scaled[chosen[-1]]) ** 2).sum(axis=1))
    return np.array(chosen)


def pareto_front(
    problem: Problem, seed: int, include: tuple[np.ndarray, Any]
) -> list[tuple[np.ndarray, Any]]:
    """Approximate front among acceptable points, improved by local random search."""
    objectives = [i for i, goal in enumerate(problem.goals) if goal.is_objective]
    if len(objectives) < 2:
        return []
    rng = np.random.default_rng(seed)
    width = problem.high - problem.low

    def keep_best(points: np.ndarray, labels: np.ndarray) -> tuple[np.ndarray, ...]:
        losses = np.full((len(points), len(objectives)), np.inf)
        for index, combination in enumerate(problem.combinations):
            rows = np.flatnonzero(labels == index)
            if len(rows):
                values = problem.evaluate(points[rows], combination)
                usable = problem.score(points[rows], combination) < 1
                for j, goal in enumerate(objectives):
                    loss = problem.goals[goal].loss(values[:, goal])
                    losses[rows, j] = np.where(usable, loss, np.inf)
        usable = np.isfinite(losses).all(axis=1)
        points, labels, losses = points[usable], labels[usable], losses[usable]
        # Rounding merges points whose trade-off is the same for all practical purposes.
        span = np.ptp(losses, axis=0) if len(losses) else np.ones(len(objectives))
        rounded = np.round(losses / np.where(span > 0, span, 1), 6)
        _, unique = np.unique(rounded, axis=0, return_index=True)
        points, labels, losses = points[unique], labels[unique], losses[unique]
        mask = nondominated(losses)
        points, labels, losses = points[mask], labels[mask], losses[mask]
        chosen = _spread(losses, 4 * FRONT_SIZE)
        return points[chosen], labels[chosen], losses[chosen]

    screen = _screen(problem, seed)
    count = len(problem.combinations)
    points = np.vstack([include[0][None], np.tile(screen, (count, 1))])
    labels = np.concatenate(
        [[problem.combinations.index(include[1])], np.repeat(np.arange(count), len(screen))]
    )
    points, labels, losses = keep_best(points, labels)
    for step in np.geomspace(0.15, 0.003, 14):
        repeats = max(1, 1200 // max(len(points), 1))
        moved = np.repeat(points, repeats, axis=0)
        moved = problem.repair(moved + rng.normal(size=moved.shape) * step * width)
        # Pull points that left the tested region back to its edge.
        shrink = np.sqrt(np.minimum(1, problem.reach / np.maximum(problem.distance(moved), 1e-12)))
        process = slice(None) if problem.mixture is None else ~problem.mixture
        moved[:, process] *= shrink[:, None]
        points, labels, losses = keep_best(
            np.vstack([points, problem.repair(moved)]),
            np.concatenate([labels, np.repeat(labels, repeats)]),
        )
    chosen = _spread(losses, FRONT_SIZE)
    chosen = chosen[np.argsort(losses[chosen, 0], kind="stable")]
    return [(points[i], problem.combinations[labels[i]]) for i in chosen]
