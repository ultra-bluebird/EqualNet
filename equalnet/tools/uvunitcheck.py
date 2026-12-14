"""Advisory unit analysis for the spectral action score and the UV index scale.

Design proposal. It reports what the supplied numbers imply and which unit readings would make them consistent.
It chooses nothing. The host's unit assignment is the evidence needed. It measures and controls nothing.

Spectral action score. The supplied scores for the same effective dose differ by a factor near 7,900 when the
dose is written in mJ per cm2 (179) or J per cm2 (0.0226). A linear score would change by 1,000. Both numbers fit
a power law s = H^p with p close to 1.30, and 1000^1.3 is about 7,943. That reading (an inference, not a stated
fact) explains the conflict: a power of a dimensional quantity depends on the unit unless it is divided by a
reference dose H0, giving s = (H / H0)^p. The supplied numbers correspond to H0 = 1 in whichever unit was used.
The reference dose at which the full caps give exactly the daily maximum is solved below.

Erythema reference. The CIE erythema reference action spectrum is 1 from 250 to 298 nm, 10^(0.094 (298 - wl)) from
298 to 328 nm, and 10^(0.015 (140 - wl)) from 328 to 400 nm. Below 250 nm it is not defined, and 1 is assumed here.
Band averages assume a flat spectrum, which is only illustrative.

UV index. UVI = 40 m2/W times the erythemally weighted irradiance, so one UV index is 25 mW/m2, which is
2.5 microwatts per cm2, or 2.5e-3 mJ per cm2 per second.

Usage:
  python uvunitcheck.py
Exit codes: 0 every check passed, 1 a check failed.
"""
import math
import sys

CAPS = {"UVA": 100.0, "UVB": 50.0, "UVC": 10.0}
BANDS = {"UVC": (100.0, 280.0), "UVB": (280.0, 315.0), "UVA": (315.0, 400.0)}
H_EFF = 54.1
SCORE_MJ = 179.0
SCORE_J = 0.0226
DAILYMAX = 0.8
LAMBDA = 1.3
UVI_MJ_PER_CM2_S = 2.5e-3
MEANINGS = {
    "as stated, 0.02 J per cm2 per s per index": 20.0,
    "0.02 J per m2 per s per index": 2.0e-3,
    "0.02 mJ per cm2 per s per index": 0.02,
    "0.02 J per s per index over 0.8 m2": 0.02 / (0.8 * 1e4) * 1000.0,
    "standard, 25 mW per m2 per index": UVI_MJ_PER_CM2_S,
}


def positive(*values) -> None:
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0 for v in values):
        raise ValueError("values must be finite and positive")


def score(h_eff: float, h0: float, lam: float = LAMBDA) -> float:
    positive(h_eff, h0, lam)
    return (h_eff / h0) ** lam


def reference_dose_for(h_eff: float, smax: float, lam: float = LAMBDA) -> float:
    positive(h_eff, smax, lam)
    return h_eff / smax ** (1 / lam)


def erythema_weight(wl: float) -> float:
    if not math.isfinite(wl) or wl <= 0:
        raise ValueError("wavelength must be finite and positive")
    if wl <= 298:
        return 1.0
    if wl <= 328:
        return 10 ** (0.094 * (298 - wl))
    if wl <= 400:
        return 10 ** (0.015 * (140 - wl))
    return 0.0


def band_weight(low: float, high: float, step: float = 0.1) -> float:
    count = int(round((high - low) / step))
    return sum(erythema_weight(low + (i + 0.5) * step) for i in range(count)) / count


def rate(uvi: float, meaning: str) -> float:
    positive(uvi)
    return uvi * MEANINGS[meaning]


def seconds_to(cap_mj_cm2: float, uvi: float, meaning: str) -> float:
    positive(cap_mj_cm2)
    return cap_mj_cm2 / rate(uvi, meaning)


def main() -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    p_mj = math.log(SCORE_MJ) / math.log(H_EFF)
    p_j = math.log(SCORE_J) / math.log(H_EFF / 1000)
    print(f"exponent implied by the supplied scores: {p_mj:.4f} (mJ per cm2) and {p_j:.4f} (J per cm2)")
    print(f"ratio of the two supplied scores {SCORE_MJ / SCORE_J:.0f}; 1000^{LAMBDA} = {1000 ** LAMBDA:.0f}")
    h0 = reference_dose_for(H_EFF, DAILYMAX)
    print(f"reference dose at which the full caps give exactly {DAILYMAX}: {h0:.1f} mJ per cm2")
    print("reference dose H0 in mJ per cm2 | score at the full caps | multiple of the daily maximum")
    for value in (1.0, 10.0, h0, 100.0, 1000.0):
        s = score(H_EFF, value)
        print(f"{value:.1f} | {s:.4g} | {s / DAILYMAX:.3g}")
    weights = {band: band_weight(*edges) for band, edges in BANDS.items()}
    reference = sum(CAPS[b] * weights[b] for b in CAPS)
    print("flat-spectrum band weights: " + ", ".join(f"{b} {w:.4f}" for b, w in weights.items()) + f"; effective dose at the caps {reference:.1f} mJ per cm2 against the supplied {H_EFF}")
    print("meaning of the 0.02 | rate per index in mJ per cm2 per s | multiple of standard | seconds to 50 mJ per cm2 at index 1, 3, 6, 11")
    for meaning, factor in MEANINGS.items():
        print(f"{meaning} | {factor:.3g} | {factor / UVI_MJ_PER_CM2_S:.3g} | " + ", ".join(f"{seconds_to(50.0, u, meaning):.4g}" for u in (1, 3, 6, 11)))
    expect("the two supplied scores fit one exponent near 1.30", abs(p_mj - p_j) < 0.01 and abs(p_mj - LAMBDA) < 0.01)
    expect("the unit change alone explains the factor of about 7,900", abs(SCORE_MJ / SCORE_J / 1000 ** LAMBDA - 1) < 0.01)
    expect("the supplied scores are 224 times over and 35 times under the daily maximum", abs(SCORE_MJ / DAILYMAX - 224) < 1 and abs(DAILYMAX / SCORE_J - 35.4) < 0.1)
    expect("a reference dose of 1 gives the supplied scores in either unit", abs(score(H_EFF, 1.0) - SCORE_MJ) / SCORE_MJ < 0.01 and abs(score(H_EFF / 1000, 1.0) - SCORE_J) / SCORE_J < 0.01)
    expect("the solved reference dose gives exactly the daily maximum", abs(score(H_EFF, h0) - DAILYMAX) < 1e-12)
    expect("the erythema weighting is continuous at 298 and 328 nm", abs(erythema_weight(298.0) - erythema_weight(298.0000001)) < 1e-6 and abs(erythema_weight(328.0) / erythema_weight(328.0000001) - 1) < 1e-3)
    expect("flat-spectrum band weights fall with wavelength and the caps give about 42 against 54.1", weights["UVC"] == 1.0 and 0.6 < weights["UVB"] < 0.7 and 0.001 < weights["UVA"] < 0.003 and 35 < reference < 50)
    expect("the stated 0.02 is 8,000 times the standard and the area reading equals the standard", abs(MEANINGS["as stated, 0.02 J per cm2 per s per index"] / UVI_MJ_PER_CM2_S - 8000) < 1e-6 and abs(MEANINGS["0.02 J per s per index over 0.8 m2"] - UVI_MJ_PER_CM2_S) < 1e-12)
    expect("the stated scale reaches the UVB cap in under a second at index 3, the standard in about 1.9 hours", seconds_to(50.0, 3, "as stated, 0.02 J per cm2 per s per index") < 1 and abs(seconds_to(50.0, 3, "standard, 25 mW per m2 per index") / 3600 - 1.852) < 0.01)
    expect("bad inputs are refused", all(_raises(c) for c in (lambda: score(0, 1), lambda: score(1, -1), lambda: reference_dose_for(1, 0), lambda: erythema_weight(float("nan")), lambda: rate(-1, "standard, 25 mW per m2 per index"))))
    failed = results.count(False)
    print("problems", failed)
    return 1 if failed else 0


def _raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


if __name__ == "__main__":
    sys.exit(main())
