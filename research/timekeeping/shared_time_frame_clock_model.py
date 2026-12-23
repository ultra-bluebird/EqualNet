#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Shared time frame and clock-drift declarations.
# Labels: [established] standard definition or formula, [assumption], [design] proposal.
# TDB follows the IAU 2006 Resolution B3 linear definition from TCB. Clock error growth uses
# standard noise-type scalings. All clock numbers in examples are caller-supplied placeholders.

from __future__ import annotations

import math
from dataclasses import dataclass

C = 299792458.0                  # m/s [established]
LB = 1.550519768e-8              # defining constant, IAU 2006 B3 [established]
T0_JD = 2443144.5003725          # defining constant, IAU 2006 B3 [established]
TDB0_S = -6.55e-5                # defining constant, IAU 2006 B3, seconds [established]
IAU_W0 = 62636856.0              # nominal geoid potential, m2/s2 [established convention]
SECONDS_PER_DAY = 86400.0
SECONDS_PER_YEAR = 31557600.0


def _nonneg(name: str, v: float) -> float:
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v < 0:
        raise ValueError(f"{name} must be finite and not negative, got {v!r}")
    return float(v)


def _pos(name: str, v: float) -> float:
    if _nonneg(name, v) == 0:
        raise ValueError(f"{name} must be above zero")
    return float(v)


def tdb_minus_tcb_s(jd_tcb: float) -> float:
    if not math.isfinite(jd_tcb):
        raise ValueError("jd_tcb must be finite")
    return -LB * (jd_tcb - T0_JD) * SECONDS_PER_DAY + TDB0_S


def proper_rate_offset(potential_m2_s2: float, speed_m_s: float) -> float:
    # Fractional rate of a clock's proper time against coordinate time, weak-field first order:
    # d(tau)/d(t) - 1 = -(U / c^2) - v^2 / (2 c^2), with U the positive potential magnitude.
    u = _nonneg("potential_m2_s2", potential_m2_s2)
    v = _nonneg("speed_m_s", speed_m_s)
    return -(u / C ** 2) - v ** 2 / (2 * C ** 2)


def light_time_error_s(position_sigma_m: float) -> float:
    # Comparing clocks at two places needs the path length. Position error sets the floor.
    return _nonneg("position_sigma_m", position_sigma_m) / C


@dataclass(frozen=True)
class ClockDeclaration:
    node_id: str
    scale: str                    # time scale the offsets refer to, for example "TDB"
    x0_s: float                   # time offset at the declaration epoch
    sigma_x0_s: float
    y0: float                     # fractional frequency offset
    sigma_y0: float               # frequency knowledge uncertainty (systematic floor)
    drift_per_s: float            # linear fractional-frequency drift
    sigma_drift_per_s: float
    white_fm_h: float             # Allan deviation = h / sqrt(tau), tau in seconds
    rwfm_k: float                 # Allan deviation = k * sqrt(tau), random-walk frequency noise
    valid_for_s: float            # span over which the declaring node stands behind the model

    def __post_init__(self) -> None:
        if not self.node_id or not self.scale:
            raise ValueError("node_id and scale are required")
        for name in ("sigma_x0_s", "sigma_y0", "sigma_drift_per_s", "white_fm_h", "rwfm_k"):
            _nonneg(name, getattr(self, name))
        _pos("valid_for_s", self.valid_for_s)
        for name in ("x0_s", "y0", "drift_per_s"):
            if not math.isfinite(getattr(self, name)):
                raise ValueError(f"{name} must be finite")


def propagate(d: ClockDeclaration, dt_s: float) -> dict:
    # Predicted offset x0 + y0 dt + D dt^2 / 2. Independent error terms combine in quadrature
    # [assumption]. White FM gives h sqrt(dt); random-walk FM gives k dt^(3/2).
    dt = _nonneg("dt_s", dt_s)
    terms = {
        "initial_offset": d.sigma_x0_s,
        "frequency_knowledge": d.sigma_y0 * dt,
        "drift_knowledge": d.sigma_drift_per_s * dt ** 2 / 2,
        "white_fm": d.white_fm_h * math.sqrt(dt),
        "random_walk_fm": d.rwfm_k * dt ** 1.5,
    }
    sigma = math.sqrt(sum(t * t for t in terms.values()))
    return {"offset_s": d.x0_s + d.y0 * dt + d.drift_per_s * dt ** 2 / 2,
            "sigma_s": sigma, "terms_s": terms,
            "outside_declared_validity": dt > d.valid_for_s}


def time_until_sigma_exceeds(d: ClockDeclaration, limit_s: float, max_s: float = 3.2e11) -> float | None:
    # Every term grows with dt, so bisection on a log scale is valid.
    _pos("limit_s", limit_s)
    if propagate(d, 0.0)["sigma_s"] > limit_s:
        return 0.0
    if propagate(d, max_s)["sigma_s"] <= limit_s:
        return None
    lo, hi = 1.0, max_s
    for _ in range(100):
        mid = math.sqrt(lo * hi)
        if propagate(d, mid)["sigma_s"] > limit_s:
            hi = mid
        else:
            lo = mid
    return hi


def cross_check(predicted_offset_s: float, sigma_pred_s: float, observed_residual_s: float,
                sigma_obs_s: float, z_limit: float = 3.0) -> dict:
    # Compare a declared clock prediction with an independent reference such as a pulsar ensemble.
    s = math.sqrt(_nonneg("sigma_pred_s", sigma_pred_s) ** 2 + _nonneg("sigma_obs_s", sigma_obs_s) ** 2)
    if s == 0:
        raise ValueError("combined sigma is zero")
    z = (observed_residual_s - predicted_offset_s) / s
    return {"z": z, "consistent": abs(z) <= _pos("z_limit", z_limit)}


def consensus(estimates: list[tuple[str, float, float]], max_weight: float = 0.5,
              z_reject: float = 4.0) -> dict:
    # Shared reading of one reference event from several nodes. No node can hold more than
    # max_weight of the result [design]. A flagged estimate is excluded from this reading only;
    # it stays on record and carries no penalty to the node's standing.
    if len(estimates) < 2:
        raise ValueError("at least two estimates are needed")
    if not 0 < max_weight <= 1:
        raise ValueError("max_weight must be in (0, 1]")
    for name, x, s in estimates:
        if not (math.isfinite(x) and math.isfinite(s) and s > 0):
            raise ValueError(f"invalid estimate from {name}")
    excluded = []
    kept = list(estimates)
    if len(estimates) >= 3:
        # Median-based screen, so one far outlier cannot hide itself by shifting the centre [design].
        values = sorted(e[1] for e in estimates)
        mid = len(values) // 2
        median = values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2
        kept = []
        for name, x, s in estimates:
            (excluded if abs(x - median) / s > z_reject else kept).append((name, x, s))
    if len(kept) * max_weight < 1 - 1e-12:
        raise ValueError("max_weight is too small for the number of kept estimates")
    raw = {name: 1 / s ** 2 for name, _, s in kept}
    total = sum(raw.values())
    weights = {n: v / total for n, v in raw.items()}
    for _ in range(len(kept) + 1):
        over = [n for n, w in weights.items() if w > max_weight + 1e-15]
        if not over:
            break
        fixed = {n: max_weight for n in over}
        rest = {n: raw[n] for n in weights if n not in fixed}
        left = 1 - max_weight * len(fixed)
        rest_total = sum(rest.values())
        weights = {**fixed, **{n: left * v / rest_total for n, v in rest.items()}}
    data = {name: (x, s) for name, x, s in kept}
    mean = sum(weights[n] * data[n][0] for n in weights)
    sigma = math.sqrt(sum((weights[n] * data[n][1]) ** 2 for n in weights))
    return {"offset_s": mean, "sigma_s": sigma, "weights": weights,
            "excluded_this_reading": [e[0] for e in excluded]}


def run_checks() -> list[tuple[str, bool]]:
    out = []
    out.append(("TDB minus TCB at T0 equals TDB0", abs(tdb_minus_tcb_s(T0_JD) - TDB0_S) < 1e-15))
    out.append(("TDB minus TCB near -23.9 s at JD 2461000", abs(tdb_minus_tcb_s(2461000.0) + 23.92) < 0.02))
    out.append(("geoid rate offset near 6.969e-10", abs(IAU_W0 / C ** 2 - 6.96929e-10) / 6.96929e-10 < 1e-5))
    out.append(("proper rate offset negative", proper_rate_offset(IAU_W0, 465.0) < 0))
    d = ClockDeclaration("example", "TDB", 0.0, 1e-9, 0.0, 2.5e-18, 0.0, 1e-32, 2e-16, 0.0, 3.2e10)
    p = propagate(d, 1000 * SECONDS_PER_YEAR)
    out.append(("frequency-knowledge term near 7.9e-8 s at 1000 years",
                abs(p["terms_s"]["frequency_knowledge"] - 7.89e-8) / 7.89e-8 < 0.01))
    out.append(("white FM term equals h sqrt(dt)", abs(p["terms_s"]["white_fm"] - 2e-16 * math.sqrt(1000 * SECONDS_PER_YEAR)) < 1e-18))
    out.append(("sigma grows with time", propagate(d, 1e6)["sigma_s"] < propagate(d, 1e9)["sigma_s"]))
    t = time_until_sigma_exceeds(d, 1e-7)
    out.append(("time to 100 nanoseconds is finite and consistent",
                t is not None and abs(propagate(d, t)["sigma_s"] - 1e-7) / 1e-7 < 1e-6))
    out.append(("unreachable limit returns None", time_until_sigma_exceeds(d, 1.0) is None))
    out.append(("validity flag set beyond span", propagate(d, 4e10)["outside_declared_validity"]))
    out.append(("light-time error for 1 AU near 499 s", abs(light_time_error_s(1.495978707e11) - 499.0) < 0.1))
    c = consensus([("a", 1.0e-6, 1e-7), ("b", 1.1e-6, 2e-7), ("c", 0.9e-6, 2e-7)], max_weight=0.5)
    out.append(("consensus weights sum to one and respect cap",
                abs(sum(c["weights"].values()) - 1) < 1e-12 and max(c["weights"].values()) <= 0.5 + 1e-12))
    c2 = consensus([("a", 1.0e-6, 1e-7), ("b", 1.05e-6, 1e-7), ("c", 1.0e-6, 1e-7), ("far", 9.0e-6, 1e-7)])
    out.append(("outlier excluded from the reading", "far" in c2["excluded_this_reading"]))
    out.append(("cross-check flags a large residual", not cross_check(0.0, 1e-9, 1e-6, 1e-9)["consistent"]))
    rejected = False
    try:
        propagate(d, -1.0)
    except ValueError:
        rejected = True
    out.append(("negative interval rejected", rejected))
    return out


def main() -> int:
    failures = [n for n, ok in run_checks() if not ok]
    d = ClockDeclaration("example", "TDB", 0.0, 1.0e-9, 0.0, 2.5e-18, 0.0, 1.0e-32, 2.0e-16, 0.0, 3.2e10)
    print("EXAMPLE CLOCK (placeholders; frequency floor and white-FM level are illustrative)")
    for years in (1, 10, 100, 1000):
        r = propagate(d, years * SECONDS_PER_YEAR)
        print(f"after {years} years: sigma {r['sigma_s']:.3g} s")
    t = time_until_sigma_exceeds(d, 1.0e-7)
    print("time until sigma exceeds 100 nanoseconds (years):", None if t is None else f"{t / SECONDS_PER_YEAR:.4g}")
    print("TDB minus TCB at JD 2461000:", f"{tdb_minus_tcb_s(2461000.0):.4f} s")
    print("all checks passed" if not failures else "failed: " + "; ".join(failures))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
