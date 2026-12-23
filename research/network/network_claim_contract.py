#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Network claim contract: a claim is accepted for review only when every quantity that decides it is
# stated together, and detection, decoding, and authentication are separate levels.
# Also separate bounds per energy mechanism, and detection thresholds in power and aperture.
# Labels: [established] standard formula, [design] proposal. All inputs come from the caller.

from __future__ import annotations

import math
from dataclasses import dataclass

BOLTZMANN = 1.380649e-23

REQUIRED_CLAIM_FIELDS = ("distance_m", "wavelength_m", "transmit_aperture_m", "receive_aperture_m",
                         "transmit_power_w", "integration_time_s", "background_power_w",
                         "false_alarm_rate", "bits_per_second")
LOSS_TERMS = ("pointing", "polarization", "atmosphere", "scintillation", "dust_extinction",
              "detector_dark_counts", "search_trials")
LEVELS = ("detected", "decoded", "authenticated")
DERATE_TERMS = ("tilt_cosine", "shading", "soiling", "conversion", "storage_round_trip")


@dataclass(frozen=True)
class ClaimResult:
    status: str                 # "OK" or "INCOMPLETE_NETWORK_CLAIM" or "INCONSISTENT_NETWORK_CLAIM"
    missing: tuple
    problems: tuple
    level_supported: str | None


def _number(claim: dict, key: str) -> bool:
    v = claim.get(key)
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def validate_network_claim(claim: dict) -> ClaimResult:
    missing, problems = [], []
    for key in REQUIRED_CLAIM_FIELDS:
        if not _number(claim, key):
            missing.append(key)
    if not missing:
        for key in ("distance_m", "wavelength_m", "transmit_aperture_m", "receive_aperture_m",
                    "transmit_power_w", "integration_time_s"):
            if claim[key] <= 0:
                problems.append(f"{key} must be above zero")
        if claim["background_power_w"] < 0 or claim["bits_per_second"] < 0:
            problems.append("background_power_w and bits_per_second must not be negative")
        if not 0 < claim["false_alarm_rate"] < 1:
            problems.append("false_alarm_rate must be in (0, 1)")
    losses = claim.get("loss_terms", {})
    for term in LOSS_TERMS:
        entry = losses.get(term) if isinstance(losses, dict) else None
        valid = isinstance(entry, dict) and (
            (_number(entry, "value_db")) or
            (isinstance(entry.get("not_applicable"), str) and entry["not_applicable"].strip()))
        if not valid:
            missing.append(f"loss_terms.{term}")
    level = claim.get("claim_level")
    if level not in LEVELS:
        missing.append("claim_level")
    else:
        if level in ("decoded", "authenticated"):
            if not (isinstance(claim.get("coding_scheme"), str) and claim["coding_scheme"].strip()):
                missing.append("coding_scheme")
            ber = claim.get("bit_error_rate")
            if not (isinstance(ber, (int, float)) and 0 < ber < 1):
                missing.append("bit_error_rate")
            if _number(claim, "bits_per_second") and claim["bits_per_second"] == 0:
                problems.append("a decoded claim cannot state zero bits per second")
        if level == "authenticated":
            ref = claim.get("authentication_succession_reference")
            if not (isinstance(ref, str) and ref.strip()):
                missing.append("authentication_succession_reference")
    if missing:
        return ClaimResult("INCOMPLETE_NETWORK_CLAIM", tuple(missing), tuple(problems), None)
    if problems:
        return ClaimResult("INCONSISTENT_NETWORK_CLAIM", (), tuple(problems), None)
    return ClaimResult("OK", (), (), level)


def solar_footprint_bound_w(area_m2: float, mean_irradiance_w_m2: float, derates: dict) -> dict:
    # Upper bound for one mechanism only. Each derate is a stated fraction in (0, 1]; none is defaulted.
    if not (area_m2 > 0 and mean_irradiance_w_m2 > 0):
        raise ValueError("area_m2 and mean_irradiance_w_m2 must be above zero")
    missing = [t for t in DERATE_TERMS if t not in derates]
    if missing:
        raise ValueError(f"missing derate terms: {missing}")
    product = 1.0
    for term in DERATE_TERMS:
        f = derates[term]
        if not (isinstance(f, (int, float)) and 0 < f <= 1):
            raise ValueError(f"{term} must be in (0, 1]")
        product *= f
    return {"bound_w": area_m2 * mean_irradiance_w_m2 * product, "derate_product": product}


def _gain(aperture_m: float, wavelength_m: float, efficiency: float) -> float:
    if not (aperture_m > 0 and wavelength_m > 0 and 0 < efficiency <= 1):
        raise ValueError("aperture, wavelength, and efficiency must be valid")
    return efficiency * (math.pi * aperture_m / wavelength_m) ** 2


def narrowband_snr(power_w: float, distance_m: float, bandwidth_hz: float, noise_temp_k: float,
                   wavelength_m: float, transmit_aperture_m: float, aperture_efficiency: float,
                   receive_area_m2: float) -> float:
    received = power_w * _gain(transmit_aperture_m, wavelength_m, aperture_efficiency) / (4 * math.pi * distance_m ** 2) * receive_area_m2
    return received / (BOLTZMANN * noise_temp_k * bandwidth_hz)


def threshold_transmit_power_w(target_snr: float, distance_m: float, bandwidth_hz: float, noise_temp_k: float,
                               wavelength_m: float, transmit_aperture_m: float, aperture_efficiency: float,
                               receive_area_m2: float) -> float:
    # Detection threshold only. Decoding and authentication need their own thresholds.
    return target_snr * BOLTZMANN * noise_temp_k * bandwidth_hz * 4 * math.pi * distance_m ** 2 / (
        _gain(transmit_aperture_m, wavelength_m, aperture_efficiency) * receive_area_m2)


def threshold_transmit_aperture_m(target_snr: float, power_w: float, distance_m: float, bandwidth_hz: float,
                                  noise_temp_k: float, wavelength_m: float, aperture_efficiency: float,
                                  receive_area_m2: float) -> float:
    needed_gain = target_snr * BOLTZMANN * noise_temp_k * bandwidth_hz * 4 * math.pi * distance_m ** 2 / (power_w * receive_area_m2)
    return wavelength_m / math.pi * math.sqrt(needed_gain / aperture_efficiency)


def _full_claim(level: str) -> dict:
    claim = {"distance_m": 4.0e16, "wavelength_m": 1.0e-6, "transmit_aperture_m": 10.0,
             "receive_aperture_m": 10.0, "transmit_power_w": 1.0e6, "integration_time_s": 1.0,
             "background_power_w": 0.0, "false_alarm_rate": 1e-9, "bits_per_second": 100.0,
             "claim_level": level,
             "loss_terms": {t: {"value_db": 1.0} for t in LOSS_TERMS}}
    claim["loss_terms"]["dust_extinction"] = {"not_applicable": "path length and dust column not modeled in this claim"}
    if level in ("decoded", "authenticated"):
        claim["coding_scheme"] = "stated scheme"
        claim["bit_error_rate"] = 1e-5
    if level == "authenticated":
        claim["authentication_succession_reference"] = "stated succession plan"
    return claim


def run_checks() -> list:
    out = []
    out.append(("complete detected claim is accepted", validate_network_claim(_full_claim("detected")).status == "OK"))
    out.append(("complete decoded claim is accepted", validate_network_claim(_full_claim("decoded")).level_supported == "decoded"))
    c = _full_claim("detected")
    del c["integration_time_s"]
    r = validate_network_claim(c)
    out.append(("missing integration time is incomplete", r.status == "INCOMPLETE_NETWORK_CLAIM" and "integration_time_s" in r.missing))
    c = _full_claim("detected")
    del c["loss_terms"]["pointing"]
    out.append(("missing loss term is incomplete", "loss_terms.pointing" in validate_network_claim(c).missing))
    c = _full_claim("decoded")
    del c["coding_scheme"]
    out.append(("decoded claim needs a coding scheme", "coding_scheme" in validate_network_claim(c).missing))
    c = _full_claim("authenticated")
    del c["authentication_succession_reference"]
    out.append(("authenticated claim needs a succession reference", "authentication_succession_reference" in validate_network_claim(c).missing))
    c = _full_claim("decoded")
    c["bits_per_second"] = 0.0
    out.append(("decoded claim with zero bits per second is inconsistent", validate_network_claim(c).status == "INCONSISTENT_NETWORK_CLAIM"))
    c = _full_claim("detected")
    c["false_alarm_rate"] = 0.0
    out.append(("false alarm rate of zero is rejected", validate_network_claim(c).status == "INCONSISTENT_NETWORK_CLAIM"))
    full = {t: 0.9 for t in DERATE_TERMS}
    b = solar_footprint_bound_w(1.0e6, 229.0, full)
    out.append(("solar bound equals area times irradiance times derate product",
                abs(b["bound_w"] - 1.0e6 * 229.0 * 0.9 ** 5) < 1e-6))
    short = dict(full)
    del short["soiling"]
    try:
        solar_footprint_bound_w(1.0e6, 229.0, short)
        raised = False
    except ValueError:
        raised = True
    out.append(("missing derate term is refused", raised))
    args = dict(distance_m=4.0e16, bandwidth_hz=1.0, noise_temp_k=20.0, wavelength_m=0.21,
                aperture_efficiency=0.6, receive_area_m2=1.0e4)
    p = threshold_transmit_power_w(1.0, transmit_aperture_m=100.0, **args)
    out.append(("threshold power reproduces the target SNR",
                abs(narrowband_snr(p, args["distance_m"], args["bandwidth_hz"], args["noise_temp_k"], args["wavelength_m"],
                                   100.0, args["aperture_efficiency"], args["receive_area_m2"]) - 1.0) < 1e-9))
    d = threshold_transmit_aperture_m(1.0, p, **args)
    out.append(("threshold aperture inverts the threshold power", abs(d - 100.0) < 1e-6))
    out.append(("threshold power falls as aperture grows",
                threshold_transmit_power_w(1.0, transmit_aperture_m=200.0, **args) < p))
    return out


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
