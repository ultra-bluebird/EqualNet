# SPDX-License-Identifier: MIT OR Apache-2.0
"""Baseline-derived anomaly limits. No default multipliers or quantiles.

k, q, pct and min_samples must come from declared thresholds in
policy/protection/forensics-thresholds.aln (proposed). Callers load them with
require_declared() from shell_load_baseline.
"""
from __future__ import annotations

import math
import random
from typing import Callable, Sequence

import numpy as np

D2_N2 = 1.128  # established control-chart constant for moving range of 2


def _clean(x: Sequence[float], min_samples: int) -> np.ndarray:
    a = np.asarray(x, dtype=float)
    if a.ndim != 1 or not np.all(np.isfinite(a)):
        raise ValueError("baseline must be finite and one-dimensional")
    if min_samples < 3 or len(a) < min_samples:
        raise ValueError("baseline too short for the declared min_samples")
    return a


def imr_sigma(baseline: Sequence[float], min_samples: int) -> tuple[float, float]:
    a = _clean(baseline, min_samples)
    mr = np.abs(np.diff(a)).mean()
    return float(a.mean()), float(mr / D2_N2)


def imr_limits(baseline: Sequence[float], k: float,
               min_samples: int) -> tuple[float, float]:
    if not math.isfinite(k) or k <= 0:
        raise ValueError("k must be positive and finite")
    c, s = imr_sigma(baseline, min_samples)
    return c - k * s, c + k * s


def quantile_limit(baseline: Sequence[float], q: float, min_samples: int,
                   n_boot: int = 1000, seed: int = 0,
                   ci: float = 0.95) -> tuple[float, float, float]:
    """Upper empirical quantile with a bootstrap confidence interval."""
    if not (0.0 < q < 1.0):
        raise ValueError("q must be in (0,1)")
    a = _clean(baseline, min_samples)
    rng = np.random.default_rng(seed)
    est = float(np.quantile(a, q))
    boots = np.quantile(rng.choice(a, size=(n_boot, len(a))), q, axis=1)
    lo = float(np.quantile(boots, (1 - ci) / 2))
    hi = float(np.quantile(boots, 1 - (1 - ci) / 2))
    return est, lo, hi


def fixed_percent_limit(baseline: Sequence[float], pct: float,
                        min_samples: int) -> float:
    if not math.isfinite(pct) or pct <= 0:
        raise ValueError("pct must be positive and finite")
    return float(_clean(baseline, min_samples).mean() * (1 + pct / 100.0))


def rule_rates(rule: Callable[[float], bool], healthy: Sequence[float],
               shifted: Sequence[float]) -> tuple[float, float]:
    """(false-alarm rate on healthy data, detection rate on shifted data)."""
    fa = sum(rule(v) for v in healthy) / len(healthy)
    det = sum(rule(v) for v in shifted) / len(shifted)
    return fa, det


def synthetic_series(n: int, mean: float, sd: float, seed: int) -> list[float]:
    rng = random.Random(seed)
    return [rng.gauss(mean, sd) for _ in range(n)]
