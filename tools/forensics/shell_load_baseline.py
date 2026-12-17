# SPDX-License-Identifier: MIT OR Apache-2.0
"""Shell-load baseline, factorial isolation and hang-lag analysis.

Estimation only. No verdicts are produced while a threshold is UNRESOLVED.
Hashing is injected: pass the project's cc256 function as hash_fn.
"""
from __future__ import annotations

import csv
import itertools
import json
import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

import numpy as np


class ThresholdUnresolved(Exception):
    pass


def load_thresholds(path: str | Path) -> dict:
    """Read thresholds derived from the policy artifact (JSON export).

    Expected: {"hang_lag_s": {"status": "UNRESOLVED"|"DECLARED", "value": float}}
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("thresholds must be an object")
    return data


def require_declared(thresholds: dict, key: str) -> float:
    entry = thresholds.get(key)
    if not isinstance(entry, dict) or entry.get("status") != "DECLARED":
        raise ThresholdUnresolved(f"{key} is not declared; estimation only")
    v = entry.get("value")
    if not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{key} has a non-finite value")
    return float(v)


@dataclass(frozen=True)
class Run:
    run_id: str
    n_files: float
    ext_on: int
    t_explorer: float
    t_sys: float

    @property
    def rho(self) -> float:
        return self.t_explorer / self.t_sys


def read_runs(path: str | Path) -> list[Run]:
    runs = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            r = Run(
                row["run_id"],
                float(row["n_files"]),
                int(row["ext_on"]),
                float(row["t_explorer"]),
                float(row["t_sys"]),
            )
            vals = (r.n_files, r.t_explorer, r.t_sys)
            if not all(math.isfinite(v) for v in vals) or r.t_sys <= 0:
                raise ValueError(f"invalid run {r.run_id}")
            if r.ext_on not in (0, 1) or r.n_files < 0 or r.t_explorer < 0:
                raise ValueError(f"invalid run {r.run_id}")
            runs.append(r)
    return runs


@dataclass(frozen=True)
class Fit:
    names: tuple[str, ...]
    beta: tuple[float, ...]
    se: tuple[float, ...]
    t: tuple[float, ...]
    dof: int
    sigma2: float


def fit_rho(runs: Sequence[Run]) -> Fit:
    """OLS: rho = b0 + b1 n + b2 x + b3 x n."""
    if len(runs) < 6:
        raise ValueError("need at least 6 runs")
    n = np.array([r.n_files for r in runs])
    x = np.array([r.ext_on for r in runs], dtype=float)
    y = np.array([r.rho for r in runs])
    X = np.column_stack([np.ones_like(n), n, x, x * n])
    if np.linalg.matrix_rank(X) < 4:
        raise ValueError("design is rank-deficient")
    xtx_inv = np.linalg.inv(X.T @ X)
    beta = xtx_inv @ X.T @ y
    resid = y - X @ beta
    dof = len(y) - 4
    sigma2 = float(resid @ resid) / dof
    se = np.sqrt(np.diag(xtx_inv) * sigma2)
    t = np.divide(beta, se, out=np.zeros_like(beta), where=se > 0)
    return Fit(
        ("b0_intercept", "b1_slope_n", "b2_ext_shift", "b3_ext_slope_change"),
        tuple(map(float, beta)),
        tuple(map(float, se)),
        tuple(map(float, t)),
        dof,
        sigma2,
    )


def fractional_factorial() -> list[dict[str, int]]:
    """2^(5-2), generators D=AB, E=AC. Levels are -1/+1."""
    rows = []
    for a, b, c in itertools.product((-1, 1), repeat=3):
        rows.append({"A_ext": a, "B_profile": b, "C_hardware": c,
                     "D_network": a * b, "E_archive": a * c})
    return rows


def main_effects(design: Sequence[dict[str, int]],
                 response: Sequence[float]) -> dict[str, float]:
    if len(design) != len(response):
        raise ValueError("design and response length differ")
    if not all(math.isfinite(v) for v in response):
        raise ValueError("non-finite response")
    out = {}
    for k in design[0]:
        hi = [y for d, y in zip(design, response) if d[k] == 1]
        lo = [y for d, y in zip(design, response) if d[k] == -1]
        out[k] = sum(hi) / len(hi) - sum(lo) / len(lo)
    return out


def point_biserial(values: Sequence[float], flags: Sequence[int]) -> float:
    v = np.asarray(values, dtype=float)
    f = np.asarray(flags, dtype=float)
    if v.std() == 0 or f.std() == 0:
        return 0.0
    return float(np.corrcoef(v, f)[0, 1])


def permutation_p(values: Sequence[float], flags: Sequence[int],
                  iters: int = 2000, seed: int = 0) -> tuple[float, float]:
    """Two-sided permutation p-value for the point-biserial statistic."""
    rng = random.Random(seed)
    obs = point_biserial(values, flags)
    fl = list(flags)
    hits = 0
    for _ in range(iters):
        rng.shuffle(fl)
        if abs(point_biserial(values, fl)) >= abs(obs) - 1e-12:
            hits += 1
    return obs, (hits + 1) / (iters + 1)


def manifest(files: Sequence[str | Path],
             hash_fn: Callable[[bytes], str]) -> list[dict]:
    """Per-file manifest. hash_fn must be the project's cc256 function."""
    out = []
    for p in files:
        data = Path(p).read_bytes()
        out.append({"path": Path(p).name, "bytes": len(data),
                    "digest": hash_fn(data)})
    return out
