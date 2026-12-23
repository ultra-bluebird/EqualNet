#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Hypothetical model: water-fed reservoirs as stored energy, and a line of pyramid sites as a
# sparse phased array feeding a galactic-communication beacon. Every scenario value is a
# caller-supplied hypothesis input. Nothing here is evidence that pyramids did this.
# Labels: [established] standard physics, [hypothesis] user hypothesis, [assumption].

from __future__ import annotations

import math
from dataclasses import dataclass

RHO_WATER = 1000.0     # kg/m3 [established]
G = 9.80665            # m/s2 [established]
KB = 1.380649e-23
SECONDS_PER_DAY = 86400.0


def _pos(name: str, v: float) -> float:
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v <= 0:
        raise ValueError(f"{name} must be finite and above zero, got {v!r}")
    return float(v)


def _frac(name: str, v: float) -> float:
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not (0 < v <= 1):
        raise ValueError(f"{name} must be in (0, 1], got {v!r}")
    return float(v)


@dataclass(frozen=True)
class Scenario:
    name: str
    head_m: float                 # fall height from reservoir to turbine [hypothesis input]
    reservoir_area_m2: float      # [hypothesis input]
    reservoir_depth_m: float      # usable stored depth [hypothesis input]
    turbine_efficiency: float     # hydraulic to electric [assumption]
    transmitter_w: float          # radiated power fed to the array
    transmitter_efficiency: float # electric to radiated [assumption]
    n_elements: int
    element_gain: float           # linear gain of one element [hypothesis input]
    array_efficiency: float       # coherence and feed losses [assumption]
    inflow_m3_s: float            # steady refill inflow [hypothesis input]
    duty_cycle: float             # fraction of time transmitting


def hydraulic_power_w(flow_m3_s: float, head_m: float, efficiency: float) -> float:
    return RHO_WATER * G * _pos("flow", flow_m3_s) * _pos("head", head_m) * _frac("efficiency", efficiency)


def flow_for_power_m3_s(power_w: float, head_m: float, efficiency: float) -> float:
    return _pos("power", power_w) / (RHO_WATER * G * _pos("head", head_m) * _frac("efficiency", efficiency))


def stored_energy_j(volume_m3: float, head_m: float, efficiency: float) -> float:
    return RHO_WATER * G * _pos("volume", volume_m3) * _pos("head", head_m) * _frac("efficiency", efficiency)


def stone_potential_energy_j(mass_kg: float, centre_of_mass_height_m: float) -> float:
    # Work already spent to raise the mass. It is not extractable without taking the structure apart.
    return _pos("mass", mass_kg) * G * _pos("height", centre_of_mass_height_m)


def array_gain(n: int, element_gain: float, efficiency: float) -> float:
    if not isinstance(n, int) or n < 1:
        raise ValueError("n must be a positive integer")
    return n * _pos("element_gain", element_gain) * _frac("efficiency", efficiency)


def beamwidth_rad(wavelength_m: float, baseline_m: float) -> float:
    return _pos("wavelength_m", wavelength_m) / _pos("baseline_m", baseline_m)


def received_power_w(eirp_w: float, distance_m: float, rx_area_m2: float) -> float:
    return _pos("eirp_w", eirp_w) / (4 * math.pi * _pos("distance_m", distance_m) ** 2) * _pos("rx_area_m2", rx_area_m2)


def evaluate(s: Scenario, wavelength_m: float, baseline_m: float, distance_m: float,
             rx_area_m2: float, noise_temp_k: float, bandwidth_hz: float) -> dict:
    volume = _pos("area", s.reservoir_area_m2) * _pos("depth", s.reservoir_depth_m)
    stored = stored_energy_j(volume, s.head_m, s.turbine_efficiency)
    electric_load = s.transmitter_w / _frac("transmitter_efficiency", s.transmitter_efficiency)
    avg_load = electric_load * _frac("duty_cycle", s.duty_cycle)
    runtime_h = stored / avg_load / 3600.0
    refill_power = hydraulic_power_w(s.inflow_m3_s, s.head_m, s.turbine_efficiency)
    sustained = refill_power >= avg_load
    gain = array_gain(s.n_elements, s.element_gain, s.array_efficiency)
    eirp = s.transmitter_w * gain
    rx = received_power_w(eirp, distance_m, rx_area_m2)
    noise = KB * _pos("noise_temp_k", noise_temp_k) * _pos("bandwidth_hz", bandwidth_hz)
    return {
        "scenario": s.name,
        "stored_energy_gwh": stored / 3.6e12,
        "average_electric_load_w": avg_load,
        "runtime_hours_from_storage": runtime_h,
        "flow_for_load_m3_s": flow_for_power_m3_s(avg_load, s.head_m, s.turbine_efficiency),
        "refill_power_w": refill_power,
        "sustained_by_inflow": sustained,
        "array_gain": gain,
        "beamwidth_rad": beamwidth_rad(wavelength_m, baseline_m),
        "eirp_w": eirp,
        "rx_power_w": rx,
        "snr": rx / noise,
    }


def run_checks() -> list[tuple[str, bool]]:
    out = []
    out.append(("1 m3/s over 100 m at 100 percent is near 0.981 MW",
                abs(hydraulic_power_w(1.0, 100.0, 1.0) - 0.98066e6) < 50))
    q = flow_for_power_m3_s(1.0e7, 60.0, 0.8)
    out.append(("10 MW at 60 m and 0.8 needs near 21.2 m3/s", abs(q - 21.24) < 0.05))
    out.append(("round trip power from flow", abs(hydraulic_power_w(q, 60.0, 0.8) - 1.0e7) < 1.0))
    e = stone_potential_energy_j(5.9e9, 36.7)
    out.append(("stone potential energy near 2.1e12 J", abs(e - 2.12e12) / 2.12e12 < 0.01))
    out.append(("array gain scales with elements", array_gain(31, 1e3, 1.0) == 31 * array_gain(1, 1e3, 1.0)))
    out.append(("beamwidth narrows with baseline", beamwidth_rad(0.21, 64e3) < beamwidth_rad(0.21, 1e3)))
    bad = False
    try:
        hydraulic_power_w(-1.0, 10.0, 0.5)
    except ValueError:
        bad = True
    out.append(("negative flow rejected", bad))
    return out


def main() -> int:
    failures = [n for n, ok in run_checks() if not ok]
    scenarios = [
        Scenario("small", 30.0, 5.0e5, 7.0, 0.8, 1.0e6, 0.3, 31, 1.0e3, 0.5, 5.0, 0.1),
        Scenario("medium", 60.0, 1.0e6, 7.0, 0.8, 1.0e7, 0.3, 31, 1.0e3, 0.5, 30.0, 0.1),
        Scenario("large", 60.0, 1.0e7, 7.0, 0.8, 1.0e8, 0.3, 31, 1.0e3, 0.5, 300.0, 0.1),
    ]
    print("HYPOTHETICAL SCENARIOS (all inputs are placeholders, not measurements)")
    for s in scenarios:
        r = evaluate(s, wavelength_m=0.21, baseline_m=64.0e3, distance_m=4.0e16,
                     rx_area_m2=1.0e4, noise_temp_k=20.0, bandwidth_hz=1.0)
        print(f"{r['scenario']}: stored {r['stored_energy_gwh']:.3g} GWh, load {r['average_electric_load_w']:.3g} W, "
              f"runtime {r['runtime_hours_from_storage']:.3g} h, flow for load {r['flow_for_load_m3_s']:.3g} m3/s, "
              f"sustained by inflow {r['sustained_by_inflow']}, array gain {r['array_gain']:.3g}, "
              f"beamwidth {r['beamwidth_rad']:.3g} rad, EIRP {r['eirp_w']:.3g} W, snr at Proxima {r['snr']:.3g}")
    print("stone potential energy (already spent, not extractable):",
          f"{stone_potential_energy_j(5.9e9, 36.7):.3g} J")
    print("all checks passed" if not failures else "failed: " + "; ".join(failures))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
