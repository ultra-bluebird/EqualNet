# SPDX-License-Identifier: MIT OR Apache-2.0
"""Coarsened exact matching with a within-stratum permutation test.

Aggregate analysis only. A single stakeholder cannot support a statistical
claim; min_group must come from a declared threshold. Use synthetic data in
examples. Never feed person-level scores.
"""
from __future__ import annotations

import random
from collections import defaultdict
from typing import Sequence


def _strata(rows: Sequence[dict], keys: Sequence[str]) -> dict:
    s = defaultdict(lambda: {1: [], 0: []})
    for r in rows:
        if r["exposed"] not in (0, 1) or r["event"] not in (0, 1):
            raise ValueError("exposed and event must be 0 or 1")
        s[tuple(r[k] for k in keys)][r["exposed"]].append(r["event"])
    return {k: v for k, v in s.items() if v[1] and v[0]}


def _rd(strata: dict) -> float:
    total = sum(len(v[1]) for v in strata.values())
    return sum((len(v[1]) / total) * (sum(v[1]) / len(v[1]) - sum(v[0]) / len(v[0]))
               for v in strata.values())


def cem_effect(rows: Sequence[dict], covariate_keys: Sequence[str],
               min_group: int, n_perm: int = 2000, seed: int = 0
               ) -> tuple[float, float, int, int]:
    """Return (risk difference, permutation p, matched exposed, matched comparison)."""
    if min_group < 2:
        raise ValueError("min_group must be at least 2")
    strata = _strata(rows, covariate_keys)
    n1 = sum(len(v[1]) for v in strata.values())
    n0 = sum(len(v[0]) for v in strata.values())
    if n1 < min_group or n0 < min_group:
        raise ValueError("insufficient matched units; no statistical claim possible")
    obs = _rd(strata)
    rng = random.Random(seed)
    hits = 0
    for _ in range(n_perm):
        perm = {}
        for k, v in strata.items():
            pool = v[1] + v[0]
            rng.shuffle(pool)
            perm[k] = {1: pool[:len(v[1])], 0: pool[len(v[1]):]}
        if abs(_rd(perm)) >= abs(obs) - 1e-12:
            hits += 1
    return obs, (hits + 1) / (n_perm + 1), n1, n0
