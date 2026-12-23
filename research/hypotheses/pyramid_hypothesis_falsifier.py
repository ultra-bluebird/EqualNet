#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Falsification structure for the river, solar, storage, and array hypothesis.
# Each layer has its own requirement and failure criterion. Layers are combined only if every one passes.
# Labels: [established] standard physics, [derived] derived here, [assumption], [design].
# All permitted ranges come from the caller with provenance. Nothing here supplies a range.

from __future__ import annotations

import math
import random
from dataclasses import dataclass

RHO = 1000.0     # kg/m3 [established]
G = 9.80665      # m/s2 [established]


def _pos(name: str, v: float) -> float:
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v <= 0:
        raise ValueError(f"{name} must be finite and above zero, got {v!r}")
    return float(v)


def _frac(name: str, v: float) -> float:
    if not (isinstance(v, (int, float)) and 0 < v <= 1):
        raise ValueError(f"{name} must be in (0, 1], got {v!r}")
    return float(v)


# ---------------------------------------------------------------- hydraulic network, heads at nodes

@dataclass(frozen=True)
class Reach:
    name: str
    from_node: str
    to_node: str
    conductance: float      # Q = conductance * sign(dh) * sqrt(|dh|), a Chezy-type law [assumption]


def reach_flow(r: Reach, heads: dict) -> float:
    dh = heads[r.from_node] - heads[r.to_node]
    return r.conductance * math.copysign(math.sqrt(abs(dh)), dh)


def solve_heads(reaches: list, fixed_heads: dict, inflows: dict, tolerance: float = 1e-12,
                max_sweeps: int = 20000) -> dict:
    # Node heads are the unknowns, so the loop law holds by construction. Mass balance at every
    # free node: external inflow equals the sum of outflows through its reaches.
    nodes = {n for r in reaches for n in (r.from_node, r.to_node)}
    if not set(fixed_heads) <= nodes:
        raise ValueError("fixed head given for an unknown node")
    if not fixed_heads:
        raise ValueError("at least one fixed head is needed")
    heads = {n: fixed_heads.get(n, sum(fixed_heads.values()) / len(fixed_heads)) for n in nodes}
    free = sorted(nodes - set(fixed_heads))
    for r in reaches:
        _pos("conductance", r.conductance)
    for _ in range(max_sweeps):
        change = 0.0
        for n in free:
            def residual(h: float) -> float:
                total = 0.0
                for r in reaches:
                    if r.from_node == n:
                        dh = h - heads[r.to_node]
                        total += r.conductance * math.copysign(math.sqrt(abs(dh)), dh)
                    elif r.to_node == n:
                        dh = h - heads[r.from_node]
                        total += r.conductance * math.copysign(math.sqrt(abs(dh)), dh)
                return total - inflows.get(n, 0.0)
            lo, hi = min(heads.values()) - 1.0, max(heads.values()) + 1.0
            while residual(lo) > 0:
                lo -= 2 * (hi - lo)
            while residual(hi) < 0:
                hi += 2 * (hi - lo)
            for _ in range(200):
                mid = (lo + hi) / 2
                if residual(mid) > 0:
                    hi = mid
                else:
                    lo = mid
            new = (lo + hi) / 2
            change = max(change, abs(new - heads[n]))
            heads[n] = new
        if change < tolerance:
            return heads
    raise RuntimeError("head solver did not converge")


def mass_balance_residual(reaches: list, heads: dict, inflows: dict, free_nodes: list) -> float:
    worst = 0.0
    for n in free_nodes:
        out = sum(reach_flow(r, heads) for r in reaches if r.from_node == n) \
            - sum(reach_flow(r, heads) for r in reaches if r.to_node == n)
        worst = max(worst, abs(out - inflows.get(n, 0.0)))
    return worst


def dissipated_power_w(reaches: list, heads: dict) -> float:
    # Sum of rho g Q dh over reaches. For fixed boundary heads this equals rho g Q_in (H_in - H_out):
    # loops redistribute flow and head loss but add no energy.
    return sum(RHO * G * reach_flow(r, heads) * (heads[r.from_node] - heads[r.to_node]) for r in reaches)


# ---------------------------------------------------------------- extraction regimes

def optimal_drop_channel_limited(total_head_m: float) -> float:
    # If channel flow follows Q = k sqrt(remaining head), power h * sqrt(H - h) peaks at h = 2H/3 [derived].
    return 2.0 * _pos("total_head_m", total_head_m) / 3.0


def power_channel_limited_w(channel_k: float, total_head_m: float, drop_m: float, efficiency: float) -> float:
    if not 0 < drop_m < total_head_m:
        raise ValueError("drop must be between 0 and the total head")
    q = _pos("channel_k", channel_k) * math.sqrt(total_head_m - drop_m)
    return RHO * G * _frac("efficiency", efficiency) * drop_m * q


def naive_power_w(channel_k: float, total_head_m: float, efficiency: float) -> float:
    return RHO * G * efficiency * channel_k * math.sqrt(total_head_m) * total_head_m


def power_release_limited_w(flow_m3_s: float, drop_m: float, efficiency: float) -> float:
    return RHO * G * _frac("efficiency", efficiency) * _pos("flow", flow_m3_s) * _pos("drop", drop_m)


def flow_for_power_m3_s(power_w: float, drop_m: float, efficiency: float) -> float:
    return _pos("power_w", power_w) / (RHO * G * _frac("efficiency", efficiency) * _pos("drop", drop_m))


def backwater_length_m(weir_height_m: float, slope: float) -> float:
    # Rough length over which a weir raises the water, h / S. The true curve is longer [assumption].
    return _pos("weir_height_m", weir_height_m) / _pos("slope", slope)


# ---------------------------------------------------------------- solar resource

@dataclass(frozen=True)
class SolarSite:
    land_area_m2: float
    dc_density_w_per_m2_land: float     # rated DC power per square metre of total land, with provenance
    performance_ratio: float
    monthly_ghi_kwh_m2_day: tuple       # twelve values, no defaults


def monthly_mean_power_w(s: SolarSite) -> list:
    if len(s.monthly_ghi_kwh_m2_day) != 12:
        raise ValueError("twelve monthly irradiation values are required")
    _pos("land_area_m2", s.land_area_m2)
    _pos("dc_density", s.dc_density_w_per_m2_land)
    _frac("performance_ratio", s.performance_ratio)
    return [s.land_area_m2 * s.dc_density_w_per_m2_land * (_pos("ghi", g) / 24.0) * s.performance_ratio
            for g in s.monthly_ghi_kwh_m2_day]


def land_for_firm_load_m2(load_w: float, dc_density: float, performance_ratio: float, worst_month_ghi: float) -> float:
    return _pos("load_w", load_w) / (_pos("dc_density", dc_density) * (_pos("ghi", worst_month_ghi) / 24.0)
                                    * _frac("performance_ratio", performance_ratio))


# ---------------------------------------------------------------- storage, array

def reservoir_energy_capacity_j(area_m2: float, head_m: float, round_trip: float) -> float:
    # Stored depth d costs head: energy = rho g eta A d (H - d/2), largest at d = H, giving rho g eta A H^2 / 2 [derived].
    return RHO * G * _frac("round_trip", round_trip) * _pos("area_m2", area_m2) * _pos("head_m", head_m) ** 2 / 2.0


def reservoir_area_for_energy_m2(energy_j: float, head_m: float, round_trip: float) -> float:
    return 2.0 * _pos("energy_j", energy_j) / (RHO * G * _frac("round_trip", round_trip) * _pos("head_m", head_m) ** 2)


def timing_tolerance_s(phase_budget_rad: float, frequency_hz: float) -> float:
    return _pos("phase_budget_rad", phase_budget_rad) / (2 * math.pi * _pos("frequency_hz", frequency_hz))


def grating_lobe_count(spacing_m: float, wavelength_m: float) -> int:
    # Uniform spacing, broadside steering: lobes at sin(theta) = n * wavelength / spacing inside the visible range.
    return 2 * int(math.floor(_pos("spacing_m", spacing_m) / _pos("wavelength_m", wavelength_m))) + 1


# ---------------------------------------------------------------- layers, inverse design, controls

@dataclass(frozen=True)
class LayerRequirement:
    layer: str
    required: float
    unit: str
    permitted_max: float | None
    provenance: str

    def verdict(self) -> str:
        if self.permitted_max is None:
            return "UNRESOLVED_NO_PERMITTED_RANGE"
        return "PASS" if self.required <= self.permitted_max else "FAIL"


def combine_layers(requirements: list) -> dict:
    verdicts = {r.layer: r.verdict() for r in requirements}
    if all(v == "PASS" for v in verdicts.values()):
        return {"status": "ALL_LAYERS_PASS", "verdicts": verdicts}
    return {"status": "REFUSED_COMBINATION", "verdicts": verdicts}


def negative_control(pyramid_score: float, score_of_subset, pool: list, subset_size: int,
                     trials: int, seed: int, alpha: float = 0.05) -> dict:
    # Same pipeline on random site sets drawn from the same pool. Reports where the pyramid set ranks.
    rng = random.Random(seed)
    scores = [score_of_subset(rng.sample(pool, subset_size)) for _ in range(trials)]
    mean = sum(scores) / trials
    std = math.sqrt(sum((s - mean) ** 2 for s in scores) / trials)
    below = sum(1 for s in scores if s < pyramid_score) + 0.5 * sum(1 for s in scores if s == pyramid_score)
    percentile = below / trials
    if std < 1e-12 * max(1.0, abs(mean)):
        status = "NO_DISCRIMINATION"
    elif percentile < alpha / 2 or percentile > 1 - alpha / 2:
        status = "DISTINCT_FROM_RANDOM_SETS"
    else:
        status = "WITHIN_CHANCE"
    return {"status": status, "percentile": percentile, "control_mean": mean, "control_std": std, "trials": trials}


def run_checks() -> list:
    out = []
    one = [Reach("a", "N0", "N1", 2.0)]
    h = solve_heads(one, {"N0": 10.0, "N1": 6.0}, {})
    out.append(("single reach flow equals k sqrt(dh)", abs(reach_flow(one[0], h) - 2.0 * 2.0) < 1e-12))

    par = [Reach("a", "A", "B", 1.0), Reach("b", "A", "B", 1.0)]
    hp = solve_heads(par, {"A": 4.0, "B": 0.0}, {})
    out.append(("equal parallel reaches split the flow equally", abs(reach_flow(par[0], hp) - reach_flow(par[1], hp)) < 1e-12))
    par2 = [Reach("a", "A", "B", 1.0), Reach("b", "A", "B", 3.0)]
    hp2 = solve_heads(par2, {"A": 4.0, "B": 0.0}, {})
    out.append(("unequal parallel reaches split by conductance", abs(reach_flow(par2[1], hp2) / reach_flow(par2[0], hp2) - 3.0) < 1e-9))

    tri = [Reach("ab", "A", "B", 1.0), Reach("bc", "B", "C", 2.0), Reach("ac", "A", "C", 0.5)]
    fixed = {"A": 10.0, "C": 0.0}
    ht = solve_heads(tri, fixed, {})
    out.append(("mass balance holds at the free node", mass_balance_residual(tri, ht, {}, ["B"]) < 1e-9))
    q_in = reach_flow(tri[0], ht) + reach_flow(tri[2], ht)
    out.append(("loops add no energy: dissipated power equals rho g Q_in dH",
                abs(dissipated_power_w(tri, ht) - RHO * G * q_in * 10.0) / (RHO * G * q_in * 10.0) < 1e-9))
    hi = solve_heads(tri, fixed, {"B": 0.7})
    out.append(("an external inflow is balanced", mass_balance_residual(tri, hi, {"B": 0.7}, ["B"]) < 1e-9))

    total_head = 4.6
    k = 3.0
    best = max((power_channel_limited_w(k, total_head, total_head * i / 10000, 1.0), total_head * i / 10000)
               for i in range(1, 10000))
    out.append(("scan peaks near two thirds of the head", abs(best[1] - optimal_drop_channel_limited(total_head)) < 1e-3))
    ratio = power_channel_limited_w(k, total_head, optimal_drop_channel_limited(total_head), 1.0) / naive_power_w(k, total_head, 1.0)
    out.append(("channel-limited power is 2/(3 sqrt 3) of the naive value", abs(ratio - 2 / (3 * math.sqrt(3))) < 1e-12))
    out.append(("backwater of a 1 m weir at 7.2e-5 slope is about 13.9 km", abs(backwater_length_m(1.0, 7.2e-5) - 13888.9) < 1.0))

    area = reservoir_area_for_energy_m2(0.131e9 * 3600, 4.6, 0.75)
    out.append(("0.131 GWh at 4.6 m head needs about 6 km2", abs(area / 1e6 - 6.06) < 0.05))
    out.append(("capacity and area formulas invert each other",
                abs(reservoir_energy_capacity_j(area, 4.6, 0.75) - 0.131e9 * 3600) < 1.0))

    s = SolarSite(1e6, 35.0, 0.8, (5.5,) * 12)
    out.append(("1 km2 at 35 W/m2 land density and 5.5 kWh/m2/day gives about 6.4 MW",
                abs(monthly_mean_power_w(s)[0] - 6.417e6) < 2e4))
    refused = False
    try:
        monthly_mean_power_w(SolarSite(1e6, 35.0, 0.8, (5.5,) * 11))
    except ValueError:
        refused = True
    out.append(("fewer than twelve months is refused", refused))
    out.append(("worst month sets the land requirement",
                land_for_firm_load_m2(1e7, 35.0, 0.8, 1.95) > land_for_firm_load_m2(1e7, 35.0, 0.8, 5.5)))

    out.append(("0.1 rad at 1.42 GHz needs about 11.2 ps", abs(timing_tolerance_s(0.1, 1.42e9) * 1e12 - 11.2) < 0.1))
    out.append(("2.1 km spacing at 0.21 m has 20001 lobes", grating_lobe_count(2100.0, 0.21) == 20001))

    reqs = [LayerRequirement("water", 500.0, "m3/s", 1251.0, "stated gauge value"),
            LayerRequirement("solar", 4.4, "km2", None, "none supplied")]
    out.append(("an unresolved layer blocks combination", combine_layers(reqs)["status"] == "REFUSED_COMBINATION"))
    reqs[1] = LayerRequirement("solar", 4.4, "km2", 10.0, "stated land area")
    out.append(("all layers passing allows combination", combine_layers(reqs)["status"] == "ALL_LAYERS_PASS"))
    reqs[1] = LayerRequirement("solar", 40.0, "km2", 10.0, "stated land area")
    out.append(("one failing layer blocks combination", combine_layers(reqs)["verdicts"]["solar"] == "FAIL"))

    pool = list(range(200))
    flat = negative_control(5.0, lambda sites: 5.0, pool, 31, 500, 1)
    out.append(("a river-only score gives no discrimination", flat["status"] == "NO_DISCRIMINATION"))
    noisy = negative_control(0.0, lambda sites: sum(sites) / len(sites), pool, 31, 2000, 2)
    out.append(("an extreme set is flagged as distinct", noisy["status"] == "DISTINCT_FROM_RANDOM_SETS"))
    mid = negative_control(99.5, lambda sites: sum(sites) / len(sites), pool, 31, 2000, 3)
    out.append(("a typical set is within chance", mid["status"] == "WITHIN_CHANCE"))
    return out


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    giza = (2.16, 2.88, 4.05, 5.14, 5.96, 6.65, 6.30, 5.82, 4.77, 3.44, 2.36, 1.95)
    print("INVERSE DESIGN for 10 MW firm (placeholders marked; no permitted ranges supplied for storage or array)")
    land = land_for_firm_load_m2(1e7, 35.0, 0.8, min(giza))
    flow = flow_for_power_m3_s(1e7, 4.6, 0.8)
    area = reservoir_area_for_energy_m2(1e7 * 12 * 3600, 4.6, 0.75)
    print(f"  solar land for worst month: {land / 1e6:.3g} km2 (35 W/m2 land density, performance ratio 0.8)")
    print(f"  hydro flow if all 4.6 m is one release-limited drop: {flow:.3g} m3/s, before any environmental share")
    print(f"  12 h storage reservoir area at 4.6 m head: {area / 1e6:.3g} km2")
    print(f"  grid mean of monthly series: {sum(giza) / 12:.3g} kWh/m2/day")
    reqs = [LayerRequirement("water", flow, "m3/s", 1251.0, "stated gauge discharge near Cairo, an upper bound only"),
            LayerRequirement("solar", land / 1e6, "km2", None, "none supplied"),
            LayerRequirement("storage", area / 1e6, "km2", None, "none supplied"),
            LayerRequirement("array_timing", timing_tolerance_s(0.1, 1.42e9) * 1e12, "ps", None, "none supplied")]
    print("  combination:", combine_layers(reqs))
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
