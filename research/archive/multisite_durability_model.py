#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Multi-site durability for an erasure-coded or replicated archive, with correlated shocks and audit-and-repair.
# Labels: [established] standard formula, [derived] derived here, [assumption], [design].
# Every hazard rate is a caller input with a provenance string. The module supplies none.

from __future__ import annotations

import math
import random
from dataclasses import dataclass


def _nonneg(name: str, v: float) -> float:
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v < 0:
        raise ValueError(f"{name} must be finite and not negative, got {v!r}")
    return float(v)


@dataclass(frozen=True)
class Hazards:
    media_loss_per_year: float          # independent loss of one stored copy
    site_loss_per_year: float           # independent loss of one whole site
    regional_shock_per_year: float      # removes every site in a region at once
    institution_shock_per_year: float   # removes every site run by one institution at once
    provenance: str

    def __post_init__(self) -> None:
        for name in ("media_loss_per_year", "site_loss_per_year", "regional_shock_per_year",
                     "institution_shock_per_year"):
            _nonneg(name, getattr(self, name))
        if not self.provenance.strip():
            raise ValueError("provenance is required for hazard rates")


@dataclass(frozen=True)
class Placement:
    site: str
    region: str
    institution: str


def structural_check(placements: list, k: int) -> dict:
    # A single regional or institutional shock removes every shard in its group. If any group holds more
    # than n - k shards, that one event destroys the data regardless of any other parameter [derived].
    n = len(placements)
    if not 1 <= k <= n:
        raise ValueError("k must be between 1 and the number of shards")
    if len({p.site for p in placements}) != n:
        raise ValueError("every shard needs its own site")
    groups = {}
    for p in placements:
        groups.setdefault(("region", p.region), []).append(p.site)
        groups.setdefault(("institution", p.institution), []).append(p.site)
    worst = max(len(v) for v in groups.values())
    fatal = sorted(f"{kind}:{name}" for (kind, name), v in groups.items() if len(v) > n - k)
    return {"shards": n, "needed": k, "tolerated_losses": n - k, "largest_shared_group": worst,
            "single_shock_fatal": bool(fatal), "fatal_groups": fatal}


def no_repair_loss_probability(n: int, k: int, per_shard_loss_rate: float, years: float) -> float:
    # Independent shards, no repair: loss when fewer than k of n survive. Binomial [established].
    s = math.exp(-_nonneg("per_shard_loss_rate", per_shard_loss_rate) * _nonneg("years", years))
    alive_ok = sum(math.comb(n, j) * s ** j * (1 - s) ** (n - j) for j in range(k, n + 1))
    return max(0.0, 1.0 - alive_ok)


def markov_loss_probability(n: int, k: int, per_shard_loss_rate: float, audit_interval_years: float,
                            intervals: int, repair_success: float) -> float:
    # Exact for independent shards. Each interval every live shard survives with probability q. At the audit,
    # if at least k shards remain, repair restores all n with probability repair_success [derived].
    q = math.exp(-_nonneg("per_shard_loss_rate", per_shard_loss_rate) * _nonneg("audit_interval_years", audit_interval_years))
    if not 0 <= repair_success <= 1:
        raise ValueError("repair_success must be in [0, 1]")
    dist = [0.0] * (n + 1)
    dist[n] = 1.0
    lost = 0.0
    for _ in range(intervals):
        nxt = [0.0] * (n + 1)
        for s, ps in enumerate(dist):
            if ps == 0.0:
                continue
            for j in range(s + 1):
                pj = ps * math.comb(s, j) * q ** j * (1 - q) ** (s - j)
                if j < k:
                    lost += pj
                else:
                    nxt[n] += pj * repair_success
                    nxt[j] += pj * (1 - repair_success)
        dist = nxt
    return min(1.0, lost)


def wilson_interval(successes: int, trials: int, z: float = 1.96) -> tuple:
    if trials <= 0:
        raise ValueError("trials must be positive")
    p = successes / trials
    d = 1 + z * z / trials
    centre = (p + z * z / (2 * trials)) / d
    half = z * math.sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials)) / d
    return max(0.0, centre - half), min(1.0, centre + half)


def simulate_loss(placements: list, k: int, h: Hazards, audit_interval_years: float,
                  horizon_years: float, repair_success: float, trials: int, seed: int) -> dict:
    # Monte Carlo with correlated shocks. Per interval, each region and each institution is shocked with its own
    # probability, and each shard fails independently from media and site hazards [assumption: shocks independent].
    info = structural_check(placements, k)
    n = len(placements)
    intervals = int(math.ceil(horizon_years / audit_interval_years))
    p_media_site = 1 - math.exp(-(h.media_loss_per_year + h.site_loss_per_year) * audit_interval_years)
    p_region = 1 - math.exp(-h.regional_shock_per_year * audit_interval_years)
    p_inst = 1 - math.exp(-h.institution_shock_per_year * audit_interval_years)
    regions = sorted({p.region for p in placements})
    insts = sorted({p.institution for p in placements})
    rng = random.Random(seed)
    losses = 0
    for _ in range(trials):
        alive = [True] * n
        for _ in range(intervals):
            hit_r = {r for r in regions if rng.random() < p_region}
            hit_i = {i for i in insts if rng.random() < p_inst}
            for idx, p in enumerate(placements):
                if alive[idx] and (rng.random() < p_media_site or p.region in hit_r or p.institution in hit_i):
                    alive[idx] = False
            survivors = sum(alive)
            if survivors < k:
                losses += 1
                break
            if survivors < n and rng.random() < repair_success:
                alive = [True] * n
    lo, hi = wilson_interval(losses, trials)
    return {"loss_probability": losses / trials, "interval_95": (lo, hi), "trials": trials,
            "intervals": intervals, "structure": info, "provenance": h.provenance}


def run_checks() -> list:
    out = []
    spread = [Placement(f"s{i}", f"r{i % 3}", f"i{i % 3}") for i in range(6)]
    info = structural_check(spread, 3)
    out.append(("six shards over three groups with k=3 tolerate a group loss", not info["single_shock_fatal"] and info["largest_shared_group"] == 2))
    clustered = [Placement(f"s{i}", "r0", f"i{i}") for i in range(6)]
    out.append(("one region holding all shards is single-shock fatal", structural_check(clustered, 3)["single_shock_fatal"]))
    out.append(("replication needs a group larger than n-1 to be fatal",
                not structural_check([Placement("a", "r1", "i1"), Placement("b", "r2", "i2")], 1)["single_shock_fatal"]))
    bad = False
    try:
        structural_check([Placement("a", "r", "i"), Placement("a", "r", "i")], 1)
    except ValueError:
        bad = True
    out.append(("duplicate sites are refused", bad))

    direct = no_repair_loss_probability(5, 3, 0.1, 10.0)
    s = math.exp(-1.0)
    manual = 1 - sum(math.comb(5, j) * s ** j * (1 - s) ** (5 - j) for j in range(3, 6))
    out.append(("no-repair loss equals the binomial", abs(direct - manual) < 1e-15))
    one_interval = markov_loss_probability(5, 3, 0.1, 10.0, 1, 0.0)
    out.append(("one-interval Markov loss equals the no-repair binomial", abs(one_interval - direct) < 1e-12))
    r0 = markov_loss_probability(6, 3, 0.05, 1.0, 50, 0.0)
    r1 = markov_loss_probability(6, 3, 0.05, 1.0, 50, 1.0)
    out.append(("repair lowers the loss probability", r1 < r0))
    out.append(("no-repair Markov over many intervals matches the closed form",
                abs(r0 - no_repair_loss_probability(6, 3, 0.05, 50.0)) < 1e-12))

    plain = Hazards(0.02, 0.01, 0.0, 0.0, "test inputs, not data")
    exact = markov_loss_probability(6, 3, 0.03, 1.0, 20, 0.9)
    sim = simulate_loss(spread, 3, plain, 1.0, 20.0, 0.9, 6000, 11)
    out.append(("simulation without shocks agrees with the exact Markov value",
                sim["interval_95"][0] - 0.01 <= exact <= sim["interval_95"][1] + 0.01))
    shocked = simulate_loss(spread, 3, Hazards(0.02, 0.01, 0.01, 0.01, "test inputs, not data"), 1.0, 20.0, 0.9, 6000, 12)
    out.append(("correlated shocks raise the loss probability", shocked["loss_probability"] > sim["loss_probability"]))
    clust = simulate_loss(clustered, 3, Hazards(0.0, 0.0, 0.02, 0.0, "test inputs, not data"), 1.0, 20.0, 1.0, 4000, 13)
    expected = 1 - math.exp(-0.02 * 20)
    out.append(("one shared region loses data at about the regional shock rate",
                abs(clust["loss_probability"] - expected) < 0.04))
    lo, hi = wilson_interval(50, 100)
    out.append(("Wilson interval brackets the sample proportion", lo < 0.5 < hi))
    refused = False
    try:
        Hazards(0.1, 0.1, 0.0, 0.0, " ")
    except ValueError:
        refused = True
    out.append(("hazards without provenance are refused", refused))
    return out


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    print("EXAMPLE (all hazard rates are test inputs, not data)")
    sites = [Placement(f"site{i}", f"region{i % 4}", f"institution{i % 3}") for i in range(8)]
    h = Hazards(0.01, 0.005, 0.002, 0.005, "illustrative placeholders")
    for k in (6, 5, 4):
        r = simulate_loss(sites, k, h, 1.0, 100.0, 0.9, 3000, 99)
        print(f"  8 shards, any {k} suffice: loss over 100 years about {r['loss_probability']:.3g} "
              f"(95% {r['interval_95'][0]:.3g} to {r['interval_95'][1]:.3g}); single-shock fatal: {r['structure']['single_shock_fatal']}")
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
