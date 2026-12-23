#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Node-local power sufficiency: what share of a host star's output a receiver,
# archive, and relay need. Labels: [established] constant or formula, [assumption],
# [design] proposal. All load and efficiency values are caller inputs.

from __future__ import annotations

import math
from dataclasses import dataclass

L_SUN_W = 3.828e26          # IAU nominal solar luminosity [established]
AU_M = 1.495978707e11       # astronomical unit [established]
SECONDS_PER_YEAR = 31557600.0


def _positive(name: str, value: float) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and above zero, got {value!r}")
    return float(value)


def _nonnegative(name: str, value: float) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be finite and not negative, got {value!r}")
    return float(value)


@dataclass(frozen=True)
class NodeLoads:
    receiver_w: float
    cryogenic_w: float
    compute_w: float
    storage_w: float
    housekeeping_w: float
    relay_tx_electric_w: float
    tx_duty_cycle: float

    def __post_init__(self) -> None:
        for name in ("receiver_w", "cryogenic_w", "compute_w", "storage_w",
                     "housekeeping_w", "relay_tx_electric_w"):
            _nonnegative(name, getattr(self, name))
        duty = _nonnegative("tx_duty_cycle", self.tx_duty_cycle)
        if not 0 < duty <= 1:
            raise ValueError("tx_duty_cycle must be in (0, 1]")

    def average_power_w(self) -> float:
        return (self.receiver_w + self.cryogenic_w + self.compute_w + self.storage_w
                + self.housekeeping_w + self.relay_tx_electric_w * self.tx_duty_cycle)


def electric_from_radiated(radiated_w: float, wallplug_efficiency: float) -> float:
    if not 0 < wallplug_efficiency <= 1:
        raise ValueError("wallplug_efficiency must be in (0, 1]")
    return _nonnegative("radiated_w", radiated_w) / wallplug_efficiency


def stellar_flux_w_m2(luminosity_w: float, distance_m: float) -> float:
    return _positive("luminosity_w", luminosity_w) / (4 * math.pi * _positive("distance_m", distance_m) ** 2)


def equal_insolation_distance_m(luminosity_solar: float) -> float:
    # Distance where flux equals Earth's. A convenience for comparison, not a habitability claim.
    return math.sqrt(_positive("luminosity_solar", luminosity_solar)) * AU_M


def collector_area_m2(power_w: float, flux_w_m2: float, conversion_efficiency: float,
                      design_margin: float = 1.0) -> float:
    if not 0 < conversion_efficiency <= 1:
        raise ValueError("conversion_efficiency must be in (0, 1]")
    if design_margin < 1:
        raise ValueError("design_margin must be at least 1")
    return _nonnegative("power_w", power_w) * design_margin / (
        _positive("flux_w_m2", flux_w_m2) * conversion_efficiency)


def energy_per_delivered_bit_j(average_power_w: float, delivered_bps: float) -> float:
    return _nonnegative("average_power_w", average_power_w) / _positive("delivered_bps", delivered_bps)


def node_report(name: str, loads: NodeLoads, luminosity_solar: float, distance_m: float,
                conversion_efficiency: float, design_margin: float = 1.0,
                delivered_bps: float | None = None) -> dict:
    lum_w = _positive("luminosity_solar", luminosity_solar) * L_SUN_W
    flux = stellar_flux_w_m2(lum_w, distance_m)
    power = loads.average_power_w()
    area = collector_area_m2(power, flux, conversion_efficiency, design_margin)
    sphere = 4 * math.pi * distance_m ** 2
    report = {
        "name": name,
        "average_power_w": power,
        "stellar_flux_w_m2": flux,
        "collector_area_m2": area,
        "fraction_of_stellar_luminosity": power / lum_w,
        "collector_share_of_orbit_sphere": area / sphere,
        "needs_review": ["orbit and volume vacancy is not assumed",
                         "effect on any existing life or ecosystem is unknown"],
    }
    if delivered_bps is not None:
        report["energy_per_delivered_bit_j"] = energy_per_delivered_bit_j(power, delivered_bps)
    return report


def luminosity_sweep(loads: NodeLoads, luminosities_solar, conversion_efficiency: float,
                     design_margin: float = 1.0) -> list[dict]:
    rows = []
    for lum in luminosities_solar:
        rows.append(node_report(f"L={lum:g} solar", loads, lum,
                                equal_insolation_distance_m(lum), conversion_efficiency, design_margin))
    return rows


def format_report(r: dict) -> str:
    lines = [f"node: {r['name']}",
             f"  average power: {r['average_power_w']:.4g} W",
             f"  stellar flux at node: {r['stellar_flux_w_m2']:.4g} W/m2",
             f"  collector area: {r['collector_area_m2']:.4g} m2",
             f"  fraction of stellar luminosity: {r['fraction_of_stellar_luminosity']:.4g}",
             f"  collector share of orbit sphere: {r['collector_share_of_orbit_sphere']:.4g}"]
    if "energy_per_delivered_bit_j" in r:
        lines.append(f"  energy per delivered bit: {r['energy_per_delivered_bit_j']:.4g} J")
    lines.append("  needs review: " + "; ".join(r["needs_review"]))
    return "\n".join(lines)


def run_checks() -> list[tuple[str, bool]]:
    out = []
    flux = stellar_flux_w_m2(L_SUN_W, AU_M)
    out.append(("solar flux at 1 AU near 1361 W/m2", abs(flux - 1361) / 1361 < 0.005))
    area = collector_area_m2(1.0e9, flux, 0.2)
    out.append(("1 GW at 20 percent needs near 3.67e6 m2", abs(area - 3.67e6) / 3.67e6 < 0.01))
    out.append(("1 GW is near 2.6e-18 of solar luminosity", abs(1.0e9 / L_SUN_W - 2.61e-18) / 2.61e-18 < 0.01))
    loads = NodeLoads(1e3, 2e3, 5e3, 1e3, 1e3, 3.0e5, 0.01)
    out.append(("average power equals sum with duty weighting", abs(loads.average_power_w() - (1e3+2e3+5e3+1e3+1e3+3.0e3)) < 1e-6))
    rows = luminosity_sweep(loads, [1.0, 0.01, 1e-4], 0.2)
    out.append(("equal-insolation sweep gives equal flux",
                all(abs(r["stellar_flux_w_m2"] - flux) / flux < 1e-9 for r in rows)))
    out.append(("fraction of luminosity grows as luminosity falls",
                rows[0]["fraction_of_stellar_luminosity"] < rows[1]["fraction_of_stellar_luminosity"]
                < rows[2]["fraction_of_stellar_luminosity"]))
    failed = False
    try:
        NodeLoads(-1, 0, 0, 0, 0, 0, 0.5)
    except ValueError:
        failed = True
    out.append(("negative load rejected", failed))
    return out


def main() -> int:
    results = run_checks()
    bad = [n for n, ok in results if not ok]
    loads = NodeLoads(receiver_w=1.0e3, cryogenic_w=2.0e3, compute_w=5.0e3, storage_w=1.0e3,
                      housekeeping_w=1.0e3,
                      relay_tx_electric_w=electric_from_radiated(1.0e6, 0.3), tx_duty_cycle=0.01)
    print("ILLUSTRATIVE LOADS (caller-supplied placeholders, not data)")
    for row in luminosity_sweep(loads, [1.0, 0.01, 1.0e-4], 0.2, 1.5):
        print(format_report(row))
    print("all checks passed" if not bad else "failed: " + "; ".join(bad))
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
