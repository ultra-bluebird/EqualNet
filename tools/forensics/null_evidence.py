# SPDX-License-Identifier: MIT OR Apache-2.0
"""What a clean forensic result can and cannot rule out.

All inputs are caller-supplied. Nothing here declares pi, f, or Beta counts.
Documented detections come from caught cases, so Beta counts built from them
bias detection power upward; treat outputs as sensitivity analysis, not as
measured probabilities.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np


def beta_params(detected: int, missed: int, a0: float, b0: float) -> tuple[float, float]:
    if detected < 0 or missed < 0 or a0 <= 0 or b0 <= 0:
        raise ValueError("invalid counts or prior")
    return a0 + detected, b0 + missed


@dataclass(frozen=True)
class Posterior:
    prior: float
    mean: float
    lo: float
    hi: float


def posterior_h6(prior: float, a: float, b: float, m_tests: int,
                 evasion_f: float, fp_rate: float, draws: int = 20000,
                 seed: int = 0, interval: tuple[float, float] = (0.05, 0.95)
                 ) -> Posterior:
    """P(H6 | all m tests null).

    P(null|H6) = f + (1-f)(1-d)^m  with d ~ Beta(a,b), tests treated as
    independent given not-evading. P(null|not H6) = 1 - fp_rate.
    """
    for name, v in (("prior", prior), ("evasion_f", evasion_f),
                    ("fp_rate", fp_rate)):
        if not (math.isfinite(v) and 0.0 <= v <= 1.0):
            raise ValueError(f"{name} must be in [0,1]")
    if prior in (0.0, 1.0) or fp_rate >= 1.0:
        raise ValueError("degenerate prior or fp_rate")
    if a <= 0 or b <= 0 or m_tests < 1:
        raise ValueError("invalid Beta parameters or m_tests")
    rng = np.random.default_rng(seed)
    d = rng.beta(a, b, size=draws)
    p_h = evasion_f + (1 - evasion_f) * (1 - d) ** m_tests
    p_n = 1.0 - fp_rate
    post = p_h * prior / (p_h * prior + p_n * (1 - prior))
    return Posterior(prior, float(post.mean()),
                     float(np.quantile(post, interval[0])),
                     float(np.quantile(post, interval[1])))


def prior_sweep(priors: Sequence[float], **kw) -> list[Posterior]:
    return [posterior_h6(p, **kw) for p in priors]
