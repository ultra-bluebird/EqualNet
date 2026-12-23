#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Screening for pyramid-role hypotheses. Each hypothesis needs a stated signature, a kill test, and a rival
# ordinary explanation. Quantitative screens use standard physics and caller inputs only.
# Labels: [established] standard physics, [assumption], [hypothesis]. Nothing here is evidence for or against
# any archaeological claim. It bounds what a physical mechanism could do and lists what observation would separate
# a hypothesis from its ordinary rival.

from __future__ import annotations

import math
from dataclasses import dataclass

C = 299792458.0
KB = 1.380649e-23
G = 9.80665
RHO_WATER = 1000.0
LATENT_HEAT_J_PER_KG = 2.45e6      # evaporation near 20 C [established]
LIGHT_YEAR_M = 9.4607304725808e15
SECONDS_PER_YEAR = 31557600.0
SECONDS_PER_DAY = 86400.0


def _pos(name: str, v: float) -> float:
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v <= 0:
        raise ValueError(f"{name} must be finite and above zero, got {v!r}")
    return float(v)


# ---------------------------------------------------------------- distance and detectability

def one_way_delay_years(distance_light_years: float) -> float:
    return _pos("distance_light_years", distance_light_years)     # light covers one light-year per year


def rx_power_w(eirp_w: float, distance_m: float, area_m2: float) -> float:
    return _pos("eirp_w", eirp_w) / (4 * math.pi * _pos("distance_m", distance_m) ** 2) * _pos("area_m2", area_m2)


def coherent_time_for_snr_s(eirp_w: float, distance_m: float, area_m2: float, noise_temp_k: float, snr: float = 1.0) -> float:
    # Matched-filter energy detection of a steady tone: snr = P_rx * t / (k T). Ignores drift and bandwidth limits.
    return _pos("snr", snr) * KB * _pos("noise_temp_k", noise_temp_k) / rx_power_w(eirp_w, distance_m, area_m2)


def min_pulse_energy_j(distance_m: float, area_m2: float, noise_temp_k: float, transmit_gain: float, snr: float = 1.0) -> float:
    # Energy per pulse at which received energy equals snr * k T: E G A / (4 pi d^2) = snr k T.
    return snr * KB * _pos("noise_temp_k", noise_temp_k) * 4 * math.pi * _pos("distance_m", distance_m) ** 2 / (
        _pos("area_m2", area_m2) * _pos("transmit_gain", transmit_gain))


# ---------------------------------------------------------------- water and energy

def stored_hydraulic_energy_j(volume_m3: float, head_m: float, efficiency: float) -> float:
    if not 0 < efficiency <= 1:
        raise ValueError("efficiency must be in (0, 1]")
    return RHO_WATER * G * _pos("volume_m3", volume_m3) * _pos("head_m", head_m) * efficiency


def evaporation_lift_efficiency(head_m: float) -> float:
    # Fraction of the latent heat that equals the potential energy of the same mass lifted head_m: g h / L_v [derived].
    return G * _pos("head_m", head_m) / LATENT_HEAT_J_PER_KG


def evaporative_flux_w_m2(et_mm_per_day: float) -> float:
    return _pos("et_mm_per_day", et_mm_per_day) * LATENT_HEAT_J_PER_KG / SECONDS_PER_DAY      # 1 mm = 1 kg/m2


def distillation_power_w(litres_per_day: float, people: int) -> float:
    return _pos("litres_per_day", litres_per_day) * people * LATENT_HEAT_J_PER_KG / SECONDS_PER_DAY


def thermal_diffusion_time_s(length_m: float, conductivity_w_mk: float, density_kg_m3: float, specific_heat_j_kgk: float) -> float:
    alpha = _pos("k", conductivity_w_mk) / (_pos("rho", density_kg_m3) * _pos("cp", specific_heat_j_kgk))
    return _pos("length_m", length_m) ** 2 / alpha


def hydraulic_lag_s(distance_m: float, diffusivity_m2_s: float) -> float:
    # Aquifer head response over a distance: t ~ L^2 / D, with D = transmissivity / storativity.
    return _pos("distance_m", distance_m) ** 2 / _pos("diffusivity_m2_s", diffusivity_m2_s)


# ---------------------------------------------------------------- optics, acoustics, geometry

def fresnel_unpolarized(n: float, incidence_deg: float) -> float:
    # Air to a dielectric of index n, average of the two polarizations [established].
    ti = math.radians(incidence_deg)
    if not 0 <= incidence_deg < 90:
        raise ValueError("incidence must be in [0, 90) degrees")
    st = math.sin(ti) / _pos("n", n)
    ct = math.sqrt(1 - st * st)
    ci = math.cos(ti)
    rs = ((ci - n * ct) / (ci + n * ct)) ** 2
    rp = ((ct - n * ci) / (ct + n * ci)) ** 2
    return (rs + rp) / 2


def quarter_wave_hz(sound_speed_m_s: float, length_m: float) -> float:
    return _pos("sound_speed_m_s", sound_speed_m_s) / (4 * _pos("length_m", length_m))


def alignment_for_phase_m(phase_rad: float, frequency_hz: float) -> float:
    return C * _pos("phase_rad", phase_rad) / (2 * math.pi * _pos("frequency_hz", frequency_hz))


def level_difference_m(slope: float, baseline_m: float) -> float:
    return _pos("slope", slope) * _pos("baseline_m", baseline_m)


# ---------------------------------------------------------------- registry

EVIDENCE_CLASSES = ("archival_records", "survey_geometry", "material_analysis", "hydrogeology", "flow_wear", "experiment")


@dataclass(frozen=True)
class Hypothesis:
    key: str
    signature: str
    kill_test: str
    rival_explanation: str
    evidence_class: str
    screens: tuple


REGISTRY = (
    Hypothesis("aquifer_clock", "mineral lines showing controlled level ranges, not flood chaos",
               "channel gradients and deposits show only drainage or quarrying use", "drainage, quarrying, or groundwater tracking the Nile",
               "hydrogeology", ("hydraulic_lag", "thermal_diffusion")),
    Hypothesis("hydraulic_beacon_charger", "wear patterns from cyclic flow, valve seats, and repeated impact",
               "no flow wear beyond construction transport", "construction transport and ordinary irrigation",
               "flow_wear", ("stored_energy", "evaporation_lift", "pulse_energy")),
    Hypothesis("periphyton_sensor", "patterned biofilm mineralization in sheltered channel sections",
               "deposits match ordinary algae growth with no electrode-like spacing or material selection",
               "ordinary algal growth", "material_analysis", ()),
    Hypothesis("evapotranspiration_modulator", "channel layouts that maximize wet surface area near thermal boundaries",
               "water distribution matches agriculture and transport alone", "agriculture and transport",
               "survey_geometry", ("evaporative_flux", "thermal_plume_detectability")),
    Hypothesis("water_mirror_heliostat", "canal segments aligned for specular reflection rather than navigation",
               "alignments are explained by floodplain slope and harbour access", "floodplain slope and harbour access",
               "survey_geometry", ("fresnel",)),
    Hypothesis("resonant_listener", "chamber dimensions tuned to water column resonance across plausible fill levels",
               "dimensions match structural or funerary constraints with no acoustic advantage", "structural and funerary constraints",
               "survey_geometry", ("resonance",)),
    Hypothesis("custodian_life_support", "separated clean and waste water paths with repeated maintenance access",
               "no separation of water qualities and no long term habitation support", "workforce, ritual, and maintenance use",
               "archival_records", ("distillation",)),
    Hypothesis("floodplain_aperture", "inter-site alignments more precise than local ritual or surveying needs",
               "precision falls within ordinary surveying error once terrain is modelled", "ordinary surveying and ritual alignment",
               "survey_geometry", ("timing_precision",)),
    Hypothesis("stone_electrochemical_store", "salt concentration gradients, corrosion couples, and conductive mineral paths between unlike stones",
               "chemistry matches groundwater exposure with no paired material design", "groundwater weathering",
               "material_analysis", ()),
    Hypothesis("watershed_governance", "records linking water allocation, calendar marks, and territorial decisions in one system",
               "administrative records separate water, calendar, and territory with no shared registry", "ordinary administration",
               "archival_records", ()),
)


def registry_problems() -> list:
    problems = []
    keys = [h.key for h in REGISTRY]
    if len(set(keys)) != len(keys):
        problems.append("duplicate keys")
    for h in REGISTRY:
        for name in ("signature", "kill_test", "rival_explanation"):
            if not getattr(h, name).strip():
                problems.append(f"{h.key}: {name} is empty")
        if h.signature.strip() == h.kill_test.strip():
            problems.append(f"{h.key}: signature and kill test must differ")
        if h.evidence_class not in EVIDENCE_CLASSES:
            problems.append(f"{h.key}: unknown evidence class")
    return problems


def run_checks() -> list:
    out = []
    out.append(("registry has ten complete entries", len(REGISTRY) == 10 and registry_problems() == []))
    out.append(("one-way delay in years equals the distance in light-years", one_way_delay_years(2.5e6) == 2.5e6))
    d = 2.5e6 * LIGHT_YEAR_M
    out.append(("2.5 million light-years is about 2.37e22 m", abs(d / 2.365e22 - 1) < 0.001))
    out.append(("received power falls with the square of distance", abs(rx_power_w(1e6, 2e3, 1.0) / rx_power_w(1e6, 1e3, 1.0) - 0.25) < 1e-12))
    t = coherent_time_for_snr_s(1e14, d, 1e4, 20.0)
    out.append(("100 TW EIRP at Andromeda needs a few weeks of coherent integration", 1.5e6 < t < 3.0e6))
    thermal = coherent_time_for_snr_s(1.3e7, d, 1e4, 20.0)
    out.append(("a 13 MW isotropic modulation needs hundreds of thousands of years", 1e5 * SECONDS_PER_YEAR < thermal < 1e6 * SECONDS_PER_YEAR))
    e0 = min_pulse_energy_j(d, 1e4, 20.0, 1.0)
    out.append(("an isotropic detectable pulse needs about 1.9e20 J", abs(e0 / 1.93e20 - 1) < 0.03))
    out.append(("pulse energy falls in proportion to transmit gain", abs(min_pulse_energy_j(d, 1e4, 20.0, 1e7) * 1e7 / e0 - 1) < 1e-9))
    stored = stored_hydraulic_energy_j(1e6, 10.0, 1.0)
    out.append(("1e6 m3 raised 10 m holds about 9.8e10 J", abs(stored / 9.80665e10 - 1) < 1e-9))
    out.append(("evaporation lifts water with efficiency about 4e-5 at 10 m", abs(evaporation_lift_efficiency(10.0) - 4.0e-5) < 1e-6))
    out.append(("5 mm/day of evapotranspiration is about 142 W/m2", abs(evaporative_flux_w_m2(5.0) - 141.8) < 0.5))
    out.append(("5 L per person per day needs about 142 W of distillation heat", abs(distillation_power_w(5.0, 1) - 141.8) < 0.5))
    out.append(("limestone 10 m diffusion time is about 3 years", 2.5 < thermal_diffusion_time_s(10.0, 2.0, 2300.0, 900.0) / SECONDS_PER_YEAR < 4.0))
    out.append(("diffusion time scales with length squared",
                abs(thermal_diffusion_time_s(20.0, 2.0, 2300.0, 900.0) / thermal_diffusion_time_s(10.0, 2.0, 2300.0, 900.0) - 4.0) < 1e-12))
    out.append(("hydraulic lag scales with distance squared", abs(hydraulic_lag_s(200.0, 1e-2) / hydraulic_lag_s(100.0, 1e-2) - 4.0) < 1e-12))
    out.append(("limestone at normal incidence reflects about 5 percent", abs(fresnel_unpolarized(1.6, 0.0) - 0.0533) < 0.001))
    out.append(("water at normal incidence reflects about 2 percent", abs(fresnel_unpolarized(1.33, 0.0) - 0.0200) < 0.001))
    out.append(("reflectance rises toward grazing incidence", fresnel_unpolarized(1.33, 85.0) > fresnel_unpolarized(1.33, 60.0) > fresnel_unpolarized(1.33, 0.0)))
    out.append(("reflectance approaches one near 90 degrees", fresnel_unpolarized(1.33, 89.9) > 0.9))
    out.append(("quarter-wave of a 30 m air column is about 2.9 Hz", abs(quarter_wave_hz(343.0, 30.0) - 2.858) < 0.01))
    out.append(("shorter columns resonate higher", quarter_wave_hz(343.0, 10.0) > quarter_wave_hz(343.0, 20.0)))
    out.append(("0.1 rad at 1.42 GHz is about 3.4 mm of path", abs(alignment_for_phase_m(0.1, 1.42e9) * 1000 - 3.36) < 0.05))
    out.append(("a 7.2e-5 water slope over 2 km differs by 0.144 m", abs(level_difference_m(7.2e-5, 2000.0) - 0.144) < 1e-9))
    out.append(("invalid inputs are refused", _raises(lambda: fresnel_unpolarized(1.5, 90.0)) and _raises(lambda: stored_hydraulic_energy_j(1.0, 1.0, 1.5))))
    return out


def _raises(fn) -> bool:
    try:
        fn()
    except ValueError:
        return True
    return False


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    d = 2.5e6 * LIGHT_YEAR_M
    print("SCREENS (area 1e4 m2, receiver 20 K; every other number is an illustrative caller input)")
    print(f"  one-way light delay at 2.5 million light-years: {one_way_delay_years(2.5e6):.3g} years")
    print(f"  steady 100 TW EIRP: coherent integration to SNR 1 = {coherent_time_for_snr_s(1e14, d, 1e4, 20.0) / SECONDS_PER_DAY:.3g} days")
    et = evaporative_flux_w_m2(5.0)
    plume = et * 1e5
    print(f"  evapotranspiration 5 mm/day = {et:.3g} W/m2; over 1e5 m2 = {plume / 1e6:.3g} MW")
    print(f"  that plume as an isotropic signal: integration to SNR 1 = {coherent_time_for_snr_s(plume, d, 1e4, 20.0) / SECONDS_PER_YEAR:.3g} years")
    e = min_pulse_energy_j(d, 1e4, 20.0, 1.0)
    stored = stored_hydraulic_energy_j(1e6, 10.0, 1.0)
    print(f"  isotropic pulse detectable at Andromeda: {e:.3g} J; stored hydraulic energy for 1e6 m3 at 10 m: {stored:.3g} J")
    print(f"  transmit gain needed for that stored energy to suffice: {e / stored:.3g}")
    print(f"  evaporation lift efficiency at 10 m: {evaporation_lift_efficiency(10.0):.2g}")
    print(f"  reflectance, limestone n=1.6 at 0 deg: {fresnel_unpolarized(1.6, 0.0):.3f}; water n=1.33 at 0, 70, 85 deg: "
          f"{fresnel_unpolarized(1.33, 0.0):.3f}, {fresnel_unpolarized(1.33, 70.0):.3f}, {fresnel_unpolarized(1.33, 85.0):.3f}")
    print(f"  alignment for 0.1 rad at 1.42 GHz: {alignment_for_phase_m(0.1, 1.42e9) * 1000:.3g} mm; water-level difference over 2 km at 7.2e-5 slope: {level_difference_m(7.2e-5, 2000.0) * 1000:.3g} mm")
    print(f"  limestone thermal diffusion time over 10 m and 50 m: {thermal_diffusion_time_s(10.0, 2.0, 2300.0, 900.0) / SECONDS_PER_YEAR:.3g} and {thermal_diffusion_time_s(50.0, 2.0, 2300.0, 900.0) / SECONDS_PER_YEAR:.3g} years (k, rho, cp are assumed)")
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
