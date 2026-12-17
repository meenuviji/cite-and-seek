"""Interval estimates for small-sample reporting (decision 17).

Proportions (hit@k, abstention, validity, label shares) get a 95% Wilson
interval. Means of per-question scores (recall@k, MRR) are not proportions, so
they get a fixed-seed percentile bootstrap interval instead.
"""

import math

import numpy as np

Z_95 = 1.959963984540054
BOOTSTRAP_SEED = 2026
BOOTSTRAP_RESAMPLES = 10_000


def wilson(successes: int, n: int, z: float = Z_95) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = successes / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return (max(0.0, centre - half), min(1.0, centre + half))


def bootstrap_mean(values: list[float], seed: int = BOOTSTRAP_SEED,
                   resamples: int = BOOTSTRAP_RESAMPLES) -> tuple[float, float]:
    if not values:
        return (0.0, 1.0)
    data = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    means = data[rng.integers(0, len(data), size=(resamples, len(data)))].mean(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return (float(low), float(high))


def proportion(successes: int, n: int) -> dict:
    low, high = wilson(successes, n)
    return {"count": successes, "n": n, "rate": successes / n if n else None,
            "ci95": [low, high], "interval": "wilson"}


def newcombe_paired(both: int, only_first: int, only_second: int, neither: int,
                    z: float = Z_95) -> dict:
    """Difference of two paired proportions, first minus second, with Newcombe's
    hybrid score interval (Newcombe 1998, Statistics in Medicine 17:2635, method 10).

    Built from the Wilson interval of each proportion and the phi correlation of
    the 2x2 table; when ad > bc the numerator of phi is max(ad - bc - n/2, 0).
    phi is 0 when a margin is empty (e.g. one variant never correct).
    """
    a, b, c, d = both, only_first, only_second, neither
    n = a + b + c + d
    if n == 0:
        return {"n": 0, "difference": None, "ci95": [-1.0, 1.0], "interval": "newcombe_paired_score"}
    p1, p2 = (a + b) / n, (a + c) / n
    l1, u1 = wilson(a + b, n, z)
    l2, u2 = wilson(a + c, n, z)
    margins = (a + b) * (c + d) * (a + c) * (b + d)
    cross = a * d - b * c
    if margins == 0:
        phi = 0.0
    else:
        numerator = max(cross - n / 2, 0.0) if cross > 0 else cross
        phi = numerator / math.sqrt(margins)
    diff = p1 - p2
    lower = diff - math.sqrt(max(0.0, (p1 - l1) ** 2 - 2 * phi * (p1 - l1) * (u2 - p2) + (u2 - p2) ** 2))
    upper = diff + math.sqrt(max(0.0, (u1 - p1) ** 2 - 2 * phi * (u1 - p1) * (p2 - l2) + (p2 - l2) ** 2))
    return {"n": n, "difference": diff, "ci95": [max(-1.0, lower), min(1.0, upper)],
            "counts": {"both": a, "only_first": b, "only_second": c, "neither": d},
            "interval": "newcombe_paired_score"}


def mean_with_ci(values: list[float]) -> dict:
    low, high = bootstrap_mean(values)
    return {"n": len(values), "mean": sum(values) / len(values) if values else None,
            "ci95": [low, high], "interval": f"bootstrap_percentile_seed{BOOTSTRAP_SEED}_{BOOTSTRAP_RESAMPLES}"}
