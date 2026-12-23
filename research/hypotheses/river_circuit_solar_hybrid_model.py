#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Hypothetical hybrid model: a network of river reaches beside pyramid sites, plus solar collection.
# Tests the hypothesis that connecting river circuits yields a power source. The loop-closure check
# shows why connection alone cannot: only head drop and solar input supply energy.
# Every scenario value is a caller input. Labels: [established] physics, [hypothesis], [assumption].

from __future__ import annotations

import math
from dataclasses import dataclass

RHO_WATER = 1000.0   # kg/m3 [established]
G = 9.80665          # m/s2 [established]


def _pos(name: str, v: float) -> float:
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v <= 0:
        raise ValueError(f"{name} must be finite and above zero, got {v!r}")
    return float(v)


def _frac(name: str, v: float, allow_zero: bool = False) -> float:
    low_ok = v >= 0 if allow_zero else v > 0
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not (low_ok and v <= 1):
        raise ValueError(f"{name} must be a fraction in {'[0' if allow_zero else '(0'}, 1], got {v!r}")
    return float(v)


@dataclass(frozen=True)
class Reach:
    name: str
    upstream: str
    downstream: str
    length_km: float
    slope_m_per_km: float     # water-surface slope, positive downstream [input]
    flow_m3_s: float          # discharge available in the reach [input]

    def drop_m(self) -> float:
        return _pos("length_km", self.length_km) * _pos("slope_m_per_km", self.slope_m_per_km)


def reach_power_w(r: Reach, turbine_efficiency: float, environmental_flow_fraction: float) -> float:
    # Part of the flow stays in the river for the ecosystem and is never used for power.
    usable = _pos("flow", r.flow_m3_s) * (1 - _frac("environmental_flow_fraction", environmental_flow_fraction, True))
    return RHO_WATER * G * usable * r.drop_m() * _frac("turbine_efficiency", turbine_efficiency)


def network_power_w(reaches: list[Reach], turbine_efficiency: float, environmental_flow_fraction: float) -> float:
    return sum(reach_power_w(r, turbine_efficiency, environmental_flow_fraction) for r in reaches)


def loop_closure_error_m(reaches: list[Reach], cycle: list[str]) -> float:
    # Walk a closed node list. Going downstream adds the drop, going upstream subtracts it.
    # A nonzero sum means inconsistent data. It is never an energy source.
    if len(cycle) < 3 or cycle[0] != cycle[-1]:
        raise ValueError("cycle must return to its first node and have at least two reaches")
    lookup = {(r.upstream, r.downstream): r for r in reaches}
    total = 0.0
    for a, b in zip(cycle, cycle[1:]):
        if (a, b) in lookup:
            total += lookup[(a, b)].drop_m()
        elif (b, a) in lookup:
            total -= lookup[(b, a)].drop_m()
        else:
            raise ValueError(f"no reach between {a} and {b}")
    return total


def solar_average_power_w(area_m2: float, ghi_kwh_m2_day: float, pv_efficiency: float) -> float:
    mean_irradiance = _pos("ghi", ghi_kwh_m2_day) * 1000.0 / 24.0
    return _pos("area", area_m2) * mean_irradiance * _frac("pv_efficiency", pv_efficiency)


def solar_area_for_power_m2(power_w: float, ghi_kwh_m2_day: float, pv_efficiency: float) -> float:
    return _pos("power", power_w) / (_pos("ghi", ghi_kwh_m2_day) * 1000.0 / 24.0 * _frac("pv_efficiency", pv_efficiency))


def daily_balance(load_w: float, hydro_w: float, solar_mean_w: float, daylight_h: float,
                  round_trip_efficiency: float) -> dict:
    # Constant load. Hydro runs all day. Solar mean power is delivered only during daylight.
    # Daytime surplus charges storage, which covers the night deficit.
    _pos("load_w", load_w)
    if not 0 < _pos("daylight_h", daylight_h) < 24:
        raise ValueError("daylight_h must be between 0 and 24")
    rt = _frac("round_trip_efficiency", round_trip_efficiency)
    night_h = 24.0 - daylight_h
    solar_day_w = solar_mean_w * 24.0 / daylight_h
    night_deficit_j = max(load_w - hydro_w, 0.0) * night_h * 3600.0
    day_surplus_j = max(solar_day_w + hydro_w - load_w, 0.0) * daylight_h * 3600.0
    stored_needed_j = night_deficit_j / rt
    day_deficit_j = max(load_w - hydro_w - solar_day_w, 0.0) * daylight_h * 3600.0
    return {"night_deficit_gwh": night_deficit_j / 3.6e12,
            "storage_charge_needed_gwh": stored_needed_j / 3.6e12,
            "daytime_surplus_gwh": day_surplus_j / 3.6e12,
            "daytime_shortfall_gwh": day_deficit_j / 3.6e12,
            "meets_load": day_deficit_j == 0 and day_surplus_j >= stored_needed_j}


def reservoir_volume_m3(energy_j: float, head_m: float, efficiency: float) -> float:
    return _pos("energy", energy_j) / (RHO_WATER * G * _pos("head", head_m) * _frac("efficiency", efficiency))


def run_checks() -> list[tuple[str, bool]]:
    out = []
    reaches = [Reach("r1", "A", "B", 20.0, 0.072, 100.0), Reach("r2", "B", "C", 20.0, 0.072, 100.0),
               Reach("direct", "A", "C", 40.0, 0.072, 100.0)]
    out.append(("consistent loop closes to zero", abs(loop_closure_error_m(reaches, ["A", "B", "C", "A"])) < 1e-12))
    bad = reaches[:2] + [Reach("direct", "A", "C", 40.0, 0.080, 100.0)]
    out.append(("inconsistent data shows nonzero closure", abs(loop_closure_error_m(bad, ["A", "B", "C", "A"])) > 0.1))
    p = reach_power_w(Reach("t", "A", "B", 64.0, 0.072, 100.0), 0.8, 0.0)
    out.append(("64 km at 7.2 cm/km and 100 m3/s near 3.6 MW", abs(p - 3.61e6) / 3.61e6 < 0.01))
    out.append(("environmental flow halves usable power",
                abs(reach_power_w(Reach("t", "A", "B", 64.0, 0.072, 100.0), 0.8, 0.5) - p / 2) < 1.0))
    a = solar_area_for_power_m2(10e6, 5.5, 0.2)
    out.append(("10 MW mean solar at 5.5 kWh/m2/day and 0.2 needs near 0.22 km2", abs(a - 2.18e5) / 2.18e5 < 0.01))
    out.append(("solar round trip", abs(solar_average_power_w(a, 5.5, 0.2) - 10e6) < 1.0))
    rejected = False
    try:
        reach_power_w(Reach("t", "A", "B", 1.0, 0.07, -1.0), 0.8, 0.0)
    except ValueError:
        rejected = True
    out.append(("negative flow rejected", rejected))
    return out


def main() -> int:
    failures = [n for n, ok in run_checks() if not ok]
    print("HYPOTHETICAL INPUTS (placeholders; flows are not measurements of an extinct branch)")
    for q in (10.0, 100.0, 500.0):
        chain = [Reach(f"seg{i}", f"N{i}", f"N{i+1}", 64.0 / 4, 0.072, q) for i in range(4)]
        hydro = network_power_w(chain, 0.8, 0.5)
        solar_mean = solar_average_power_w(1.0e6, 5.5, 0.2)
        bal = daily_balance(load_w=10.0e6, hydro_w=hydro, solar_mean_w=solar_mean,
                            daylight_h=12.0, round_trip_efficiency=0.75)
        print(f"flow {q:g} m3/s: hydro {hydro/1e6:.3g} MW, solar mean (1 km2) {solar_mean/1e6:.3g} MW, "
              f"storage charge {bal['storage_charge_needed_gwh']:.3g} GWh, meets 10 MW load {bal['meets_load']}")
    print("all checks passed" if not failures else "failed: " + "; ".join(failures))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
