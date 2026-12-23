#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Layered frequency-stability estimation with explicit refusal states and an assumption ledger.
# Layer 1 ingestion and timestamp audit, layer 2 noise identification, layer 3 estimator core,
# layer 4 bias conversion and confidence. No layer borrows an assumption without recording it.
# Labels: [established] standard definition, [derived] derived here, [assumption], [design].
# Input is phase data in seconds at uniform spacing. Every public quantity names its role and unit.

from __future__ import annotations

import math
from dataclasses import dataclass, field
from statistics import NormalDist

OK = "OK"
REFUSED_BAD_INPUT = "REFUSED_BAD_INPUT"
REFUSED_NON_MONOTONIC_TIME = "REFUSED_NON_MONOTONIC_TIME"
REFUSED_GAPS_PRESENT = "REFUSED_GAPS_PRESENT"
REFUSED_VARIABLE_SAMPLING = "REFUSED_VARIABLE_SAMPLING"
REFUSED_DEAD_TIME = "REFUSED_DEAD_TIME"
REFUSED_MISSING_BANDWIDTH = "REFUSED_MISSING_BANDWIDTH"
REFUSED_BANDWIDTH_MARGIN = "REFUSED_BANDWIDTH_MARGIN"
REFUSED_AVERAGING_FACTOR_TOO_LARGE = "REFUSED_AVERAGING_FACTOR_TOO_LARGE"
REFUSED_FLAGGED_SAMPLES = "REFUSED_FLAGGED_SAMPLES"
REFUSED_MU_OUT_OF_DOMAIN = "REFUSED_MU_OUT_OF_DOMAIN"
REFUSED_SLOPE_CHANGES = "REFUSED_SLOPE_CHANGES"
REFUSED_EDF_NOT_ESTABLISHED = "REFUSED_EDF_NOT_ESTABLISHED"
REFUSED_EDF_TOO_SMALL = "REFUSED_EDF_TOO_SMALL"
INDETERMINATE_MIXED_NOISE = "INDETERMINATE_MIXED_NOISE"
INDETERMINATE_PHASE_NOISE_AMBIGUOUS = "INDETERMINATE_PHASE_NOISE_AMBIGUOUS"
INDETERMINATE_DRIFT_OR_MIXED = "INDETERMINATE_DRIFT_OR_MIXED"
UNFINISHED_ESTIMATOR = "UNFINISHED_ESTIMATOR"


@dataclass(frozen=True)
class LedgerEntry:
    layer: str
    assumption: str
    state: str          # "assumed", "checked", "violated", or "unchecked"


@dataclass(frozen=True)
class Result:
    status: str
    value: object
    detail: str
    ledger: tuple

    @property
    def ok(self) -> bool:
        return self.status == OK


def _refuse(status: str, detail: str, ledger: list) -> Result:
    return Result(status, None, detail, tuple(ledger))


# ---------------------------------------------------------------- layer 1: ingestion

@dataclass(frozen=True)
class MeasurementMetadata:
    base_sample_period_s: float
    dead_time_s: float
    spacing_tolerance_fraction: float
    bandwidth_hz: float | None = None
    filter_shape: str | None = None
    bandwidth_margin_factor: float | None = None
    cycle_slip_threshold_s: float | None = None


@dataclass(frozen=True)
class IngestedPhase:
    phase_s: tuple
    base_sample_period_s: float
    observation_span_s: float
    flagged_indices: tuple
    audit_record: tuple         # append-only; flagged samples are listed, never removed


def ingest_phase(timestamps_s, phase_s, meta: MeasurementMetadata) -> Result:
    led = [LedgerEntry("ingestion", "phase values are in seconds and share one time origin", "assumed")]
    n = len(phase_s)
    if len(timestamps_s) != n or n < 4:
        return _refuse(REFUSED_BAD_INPUT, "need equal-length timestamp and phase sequences of at least 4", led)
    if not all(math.isfinite(v) for v in list(timestamps_s) + list(phase_s)):
        return _refuse(REFUSED_BAD_INPUT, "non-finite value present", led)
    if not (math.isfinite(meta.base_sample_period_s) and meta.base_sample_period_s > 0):
        return _refuse(REFUSED_BAD_INPUT, "base_sample_period_s must be above zero", led)
    if meta.dead_time_s != 0:
        led.append(LedgerEntry("ingestion", "no dead time between averaging intervals", "violated"))
        return _refuse(REFUSED_DEAD_TIME, "phase-data estimators here require zero dead time; "
                       "use the dead-time conversion on a two-sample variance instead", led)
    gaps_or_bad = []
    for i in range(1, n):
        step = timestamps_s[i] - timestamps_s[i - 1]
        if step <= 0:
            return _refuse(REFUSED_NON_MONOTONIC_TIME, f"time does not increase at index {i}", led)
        if abs(step / meta.base_sample_period_s - 1) > meta.spacing_tolerance_fraction:
            gaps_or_bad.append((i, step))
    if gaps_or_bad:
        gaps = [g for g in gaps_or_bad if g[1] >= 1.5 * meta.base_sample_period_s]   # at least half a period extra: missing samples
        led.append(LedgerEntry("ingestion", "uniform sampling at the base sample period", "violated"))
        if gaps:
            return _refuse(REFUSED_GAPS_PRESENT, f"gaps at indices {[g[0] for g in gaps][:10]}", led)
        return _refuse(REFUSED_VARIABLE_SAMPLING, f"spacing varies at indices {[g[0] for g in gaps_or_bad][:10]}", led)
    led.append(LedgerEntry("ingestion", "uniform sampling at the base sample period", "checked"))
    flagged, audit = [], []
    if meta.cycle_slip_threshold_s is None:
        led.append(LedgerEntry("ingestion", "no cycle slips in the phase record", "unchecked"))
    else:
        for i in range(1, n - 1):
            second = phase_s[i + 1] - 2 * phase_s[i] + phase_s[i - 1]
            if abs(second) > meta.cycle_slip_threshold_s:
                flagged.append(i)
                audit.append({"index": i, "second_difference_s": second, "action": "flagged_not_removed"})
        led.append(LedgerEntry("ingestion", "no cycle slips in the phase record",
                               "violated" if flagged else "checked"))
    data = IngestedPhase(tuple(phase_s), meta.base_sample_period_s,
                         timestamps_s[-1] - timestamps_s[0], tuple(flagged), tuple(audit))
    return Result(OK, data, f"{n} samples, {len(flagged)} flagged", tuple(led))


def check_bandwidth(meta: MeasurementMetadata, averaging_interval_s: float) -> Result:
    # Condition: averaging_interval >= margin / (2 pi f_H). The margin is the caller's stated number.
    led = [LedgerEntry("bandwidth", "measurement bandwidth shapes the phase noise floor", "assumed")]
    if meta.bandwidth_hz is None or meta.filter_shape is None or meta.bandwidth_margin_factor is None:
        return _refuse(REFUSED_MISSING_BANDWIDTH, "bandwidth_hz, filter_shape, and bandwidth_margin_factor are all required", led)
    minimum = meta.bandwidth_margin_factor / (2 * math.pi * meta.bandwidth_hz)
    if averaging_interval_s < minimum:
        led.append(LedgerEntry("bandwidth", "averaging interval is above the bandwidth threshold", "violated"))
        return _refuse(REFUSED_BANDWIDTH_MARGIN, f"averaging interval below {minimum:.4g} s", led)
    led.append(LedgerEntry("bandwidth", "averaging interval is above the bandwidth threshold", "checked"))
    led.append(LedgerEntry("bandwidth", "aliasing, trigger jitter, and counter smoothing are negligible", "unchecked"))
    return Result(OK, minimum, "bandwidth threshold satisfied", tuple(led))


# ---------------------------------------------------------------- layer 3: estimator core

@dataclass(frozen=True)
class Estimate:
    estimator: str
    averaging_interval_s: float
    averaging_factor: int
    phase_sample_count: int
    difference_count: int
    variance: float             # dimensionless fractional-frequency variance estimate


def _prepare(data: IngestedPhase, averaging_factor: int, needed_count, allow_flagged: bool, led: list):
    if not isinstance(averaging_factor, int) or averaging_factor < 1:
        return _refuse(REFUSED_BAD_INPUT, "averaging_factor must be a positive integer", led)
    count = len(data.phase_s)
    if count < needed_count(averaging_factor):
        return _refuse(REFUSED_AVERAGING_FACTOR_TOO_LARGE,
                       f"{count} phase samples are too few for averaging factor {averaging_factor}", led)
    if data.flagged_indices:
        if not allow_flagged:
            return _refuse(REFUSED_FLAGGED_SAMPLES,
                           f"{len(data.flagged_indices)} flagged samples; resolve them or set allow_flagged", led)
        led.append(LedgerEntry("estimator", "flagged samples do not distort the estimate", "violated"))
    return None


def allan_overlapping(data: IngestedPhase, averaging_factor: int, allow_flagged: bool = False) -> Result:
    led = [LedgerEntry("estimator", "stationary increments of the noise process", "assumed"),
           LedgerEntry("estimator", "zero dead time, equal adjacent intervals", "checked")]
    bad = _prepare(data, averaging_factor, lambda m: 2 * m + 1, allow_flagged, led)
    if bad:
        return bad
    m, x = averaging_factor, data.phase_s
    tau = m * data.base_sample_period_s
    n_diff = len(x) - 2 * m
    total = sum((x[i + 2 * m] - 2 * x[i + m] + x[i]) ** 2 for i in range(n_diff))
    return Result(OK, Estimate("allan_overlapping", tau, m, len(x), n_diff, total / (2 * tau ** 2 * n_diff)),
                  "overlapping Allan variance", tuple(led))


def _frequency_averages(data: IngestedPhase, averaging_factor: int) -> list:
    m, x = averaging_factor, data.phase_s
    tau = m * data.base_sample_period_s
    return [(x[(j + 1) * m] - x[j * m]) / tau for j in range((len(x) - 1) // m)]


def allan_nonoverlapping(data: IngestedPhase, averaging_factor: int, allow_flagged: bool = False) -> Result:
    led = [LedgerEntry("estimator", "stationary increments of the noise process", "assumed"),
           LedgerEntry("estimator", "zero dead time, equal adjacent intervals", "checked")]
    bad = _prepare(data, averaging_factor, lambda m: 2 * m + 1, allow_flagged, led)
    if bad:
        return bad
    y = _frequency_averages(data, averaging_factor)
    pairs = len(y) - 1
    total = sum((y[k + 1] - y[k]) ** 2 for k in range(pairs))
    tau = averaging_factor * data.base_sample_period_s
    return Result(OK, Estimate("allan_nonoverlapping", tau, averaging_factor, len(data.phase_s), pairs,
                               total / (2 * pairs)), "non-overlapping Allan variance", tuple(led))


def allan_disjoint_pairs(data: IngestedPhase, averaging_factor: int, allow_flagged: bool = False) -> Result:
    # Uses each frequency average once. Under independent Gaussian increments (white FM) the
    # estimate is chi-square distributed with one degree of freedom per pair [derived].
    led = [LedgerEntry("estimator", "stationary increments of the noise process", "assumed"),
           LedgerEntry("estimator", "zero dead time, equal adjacent intervals", "checked")]
    bad = _prepare(data, averaging_factor, lambda m: 2 * m + 1, allow_flagged, led)
    if bad:
        return bad
    y = _frequency_averages(data, averaging_factor)
    pairs = len(y) // 2
    total = sum((y[2 * j + 1] - y[2 * j]) ** 2 for j in range(pairs))
    tau = averaging_factor * data.base_sample_period_s
    return Result(OK, Estimate("allan_disjoint_pairs", tau, averaging_factor, len(data.phase_s), pairs,
                               total / (2 * pairs)), "disjoint-pair Allan variance", tuple(led))


def modified_allan(data: IngestedPhase, averaging_factor: int, allow_flagged: bool = False) -> Result:
    led = [LedgerEntry("estimator", "stationary increments of the noise process", "assumed"),
           LedgerEntry("estimator", "zero dead time, equal adjacent intervals", "checked")]
    bad = _prepare(data, averaging_factor, lambda m: 3 * m, allow_flagged, led)
    if bad:
        return bad
    m, x = averaging_factor, data.phase_s
    second = [x[i + 2 * m] - 2 * x[i + m] + x[i] for i in range(len(x) - 2 * m)]
    n_win = len(x) - 3 * m + 1
    window = sum(second[:m])
    total = window ** 2
    for j in range(1, n_win):
        window += second[j + m - 1] - second[j - 1]
        total += window ** 2
    tau = m * data.base_sample_period_s
    return Result(OK, Estimate("modified_allan", tau, m, len(x), n_win, total / (2 * m ** 2 * tau ** 2 * n_win)),
                  "modified Allan variance", tuple(led))


def hadamard_overlapping(data: IngestedPhase, averaging_factor: int, allow_flagged: bool = False) -> Result:
    led = [LedgerEntry("estimator", "stationary increments of the noise process", "assumed"),
           LedgerEntry("estimator", "zero dead time, equal adjacent intervals", "checked")]
    bad = _prepare(data, averaging_factor, lambda m: 3 * m + 1, allow_flagged, led)
    if bad:
        return bad
    m, x = averaging_factor, data.phase_s
    n_diff = len(x) - 3 * m
    total = sum((x[i + 3 * m] - 3 * x[i + 2 * m] + 3 * x[i + m] - x[i]) ** 2 for i in range(n_diff))
    tau = m * data.base_sample_period_s
    return Result(OK, Estimate("hadamard_overlapping", tau, m, len(x), n_diff, total / (6 * tau ** 2 * n_diff)),
                  "overlapping Hadamard variance; coefficients differ from Allan, not a drop-in", tuple(led))


def estimator_matrix() -> dict:
    ne = "not established"
    return {
        "allan_nonoverlapping": {"drift_response": "D^2 tau^2 / 2 (oracle-tested)", "phase_noise_response": ne,
                                 "edf_method": ne, "conversion_limits": "B1 at N=2, B2 for single-noise power law",
                                 "complete": False},
        "allan_overlapping": {"drift_response": "D^2 tau^2 / 2 (oracle-tested)", "phase_noise_response": ne,
                              "edf_method": ne, "conversion_limits": "B1 at N=2, B2 for single-noise power law",
                              "complete": False},
        "allan_disjoint_pairs": {"drift_response": "D^2 tau^2 / 2 (oracle-tested)", "phase_noise_response": ne,
                                 "edf_method": "one per pair, exact only for white FM [derived]",
                                 "conversion_limits": "white FM only", "complete": False},
        "modified_allan": {"drift_response": ne, "phase_noise_response": "separates white PM from flicker PM by slope",
                           "edf_method": ne, "conversion_limits": ne, "complete": False},
        "hadamard_overlapping": {"drift_response": "rejects linear frequency drift (oracle-tested)",
                                 "phase_noise_response": "noise coefficients differ from Allan",
                                 "edf_method": ne, "conversion_limits": ne, "complete": False},
        "total": {"drift_response": ne, "phase_noise_response": ne, "edf_method": ne,
                  "conversion_limits": ne, "complete": False, "status": UNFINISHED_ESTIMATOR},
        "theo": {"drift_response": ne, "phase_noise_response": ne, "edf_method": ne,
                 "conversion_limits": ne, "complete": False, "status": UNFINISHED_ESTIMATOR},
    }


def run_unfinished(name: str) -> Result:
    if name in ("total", "theo"):
        return _refuse(UNFINISHED_ESTIMATOR, f"{name} has no drift, phase-noise, EDF, or conversion entry yet",
                       [LedgerEntry("estimator", f"{name} is specified", "violated")])
    return _refuse(REFUSED_BAD_INPUT, "unknown estimator", [])


# ---------------------------------------------------------------- layer 2: noise identification

MU_MODIFIED = {"WPM": -3.0, "FPM": -2.0, "WFM": -1.0, "FFM": 0.0, "RWFM": 1.0}


def identify_noise(points: list, tolerance: float) -> Result:
    # points: (averaging_interval_s, modified_allan_variance), at least three. Every adjacent log-log
    # slope must match one canonical slope, or the state is indeterminate [design].
    led = [LedgerEntry("noise", "one power-law noise type spans the whole range", "assumed")]
    pts = sorted(points)
    if len(pts) < 3 or any(p[0] <= 0 or p[1] <= 0 for p in pts):
        return _refuse(REFUSED_BAD_INPUT, "need three or more positive points", led)
    slopes = [math.log(b[1] / a[1]) / math.log(b[0] / a[0]) for a, b in zip(pts, pts[1:])]
    for name, mu in MU_MODIFIED.items():
        if all(abs(s - mu) <= tolerance for s in slopes):
            led.append(LedgerEntry("noise", "one power-law noise type spans the whole range", "checked"))
            return Result(OK, {"noise": name, "mu_modified": mu, "slopes": tuple(slopes)}, name, tuple(led))
    led.append(LedgerEntry("noise", "one power-law noise type spans the whole range", "violated"))
    if all(abs(s - 2.0) <= tolerance for s in slopes):
        return _refuse(INDETERMINATE_DRIFT_OR_MIXED, "slope near +2 is what linear drift produces", led)
    return _refuse(INDETERMINATE_MIXED_NOISE, f"slopes {[round(s, 3) for s in slopes]} match no single noise type", led)


def classify_allan_slope(slope: float, tolerance: float) -> Result:
    led = [LedgerEntry("noise", "Allan slope alone identifies the noise type", "violated")]
    if abs(slope + 2.0) <= tolerance:
        return _refuse(INDETERMINATE_PHASE_NOISE_AMBIGUOUS,
                       "white PM and flicker PM both give slope near -2; use the modified variance", led)
    for name, mu in (("WFM", -1.0), ("FFM", 0.0), ("RWFM", 1.0)):
        if abs(slope - mu) <= tolerance:
            return Result(OK, name, name, tuple(led))
    return _refuse(INDETERMINATE_MIXED_NOISE, "no single noise type matches", led)


# ---------------------------------------------------------------- layer 4: bias, conversion, confidence

def _g(mu: float, x: float) -> float:
    # expm1(mu * x) / mu, with the removable singularity at mu = 0 handled by its limit x.
    z = mu * x
    if abs(z) < 1e-8:
        return x * (1 + z / 2 + z * z / 6)
    return math.expm1(z) / mu


def bias_b1(sample_count: int, mu: float) -> float:
    # Barnes B1: ratio of the N-sample variance to the two-sample variance [established].
    # B1 = N (1 - N^mu) / (2 (N - 1) (1 - 2^mu)), evaluated as a ratio of g terms.
    if not isinstance(sample_count, int) or sample_count < 2:
        raise ValueError("sample_count must be an integer of at least 2")
    if not math.isfinite(mu):
        raise ValueError("mu must be finite")
    return sample_count * _g(mu, math.log(sample_count)) / (2 * (sample_count - 1) * _g(mu, math.log(2.0)))


def bias_b2_power_law(interval_ratio: float, mu: float) -> float:
    # Ratio of the two-sample variance with dead time (interval = ratio * averaging interval) to the
    # one without, for phase structure function D(s) proportional to |s|^(mu+2) [derived].
    # B2 = (2 + F) / (4 - 2^(mu+2)), F(A) = 2 A^(mu+2) - (A+1)^(mu+2) - |A-1|^(mu+2).
    # Rewritten with g terms so mu = 0 uses its limit and cancellation is controlled.
    # Domain: -2 < mu < 2. White and flicker phase noise are handled elsewhere or refused.
    if not (math.isfinite(interval_ratio) and interval_ratio >= 1):
        raise ValueError("interval_ratio must be at least 1")
    if not (-2.0 < mu < 2.0):
        raise ValueError("mu outside the derived domain (-2, 2)")
    a = interval_ratio
    top = 2 * a ** 2 * _g(mu, math.log(a)) - (a + 1) ** 2 * _g(mu, math.log(a + 1))
    if a > 1:
        top -= (a - 1) ** 2 * _g(mu, math.log(a - 1))
    return top / (-4 * _g(mu, math.log(2.0)))


def bias_b2_for_noise(noise: str, interval_ratio: float) -> Result:
    led = [LedgerEntry("conversion", "one noise type holds over the conversion range", "assumed")]
    mu = {"WFM": -1.0, "FFM": 0.0, "RWFM": 1.0}
    if noise in mu:
        return Result(OK, bias_b2_power_law(interval_ratio, mu[noise]), noise, tuple(led))
    if noise == "WPM":
        # Four independent phase values: 4 / 6 when two points coincide (ratio 1), 4 / 4 otherwise.
        return Result(OK, 1.0 if interval_ratio == 1 else 2.0 / 3.0, "WPM", tuple(led))
    if noise == "FPM":
        return _refuse(INDETERMINATE_PHASE_NOISE_AMBIGUOUS, "flicker PM needs the measurement bandwidth f_H", led)
    return _refuse(REFUSED_MU_OUT_OF_DOMAIN, f"unknown noise type {noise}", led)


def convert_dead_time_to_zero(variance: float, averaging_interval_s: float, dead_time_s: float, noise: str) -> Result:
    if dead_time_s < 0 or averaging_interval_s <= 0:
        return _refuse(REFUSED_BAD_INPUT, "invalid interval or dead time", [])
    ratio = (averaging_interval_s + dead_time_s) / averaging_interval_s
    b2 = bias_b2_for_noise(noise, ratio)
    if not b2.ok:
        return b2
    return Result(OK, variance / b2.value, f"B2 = {b2.value:.6g}", b2.ledger)


def convert_across_tau(points: list, from_interval_s: float, to_interval_s: float, tolerance: float) -> Result:
    # sigma^2(to) = sigma^2(from) * (to/from)^mu only if one mu holds across the whole span.
    led = [LedgerEntry("conversion", "one slope holds across the conversion range", "assumed")]
    pts = sorted(points)
    if len(pts) < 3:
        return _refuse(REFUSED_BAD_INPUT, "need three or more points", led)
    lo, hi = min(from_interval_s, to_interval_s), max(from_interval_s, to_interval_s)
    inside = [p for p in pts if lo <= p[0] <= hi]
    if len(inside) < 3:
        return _refuse(REFUSED_BAD_INPUT, "need three points inside the conversion range", led)
    slopes = [math.log(b[1] / a[1]) / math.log(b[0] / a[0]) for a, b in zip(inside, inside[1:])]
    mean = sum(slopes) / len(slopes)
    if max(abs(s - mean) for s in slopes) > tolerance:
        led.append(LedgerEntry("conversion", "one slope holds across the conversion range", "violated"))
        return _refuse(REFUSED_SLOPE_CHANGES, f"slopes {[round(s, 3) for s in slopes]}", led)
    start = next(v for t, v in pts if t == from_interval_s)
    return Result(OK, start * (to_interval_s / from_interval_s) ** mean, f"mu = {mean:.4g}", tuple(led))


def chi2_quantile(probability: float, degrees: float) -> float:
    # Wilson-Hilferty approximation. Checked against table values for degrees of 10 or more.
    z = NormalDist().inv_cdf(probability)
    c = 2.0 / (9.0 * degrees)
    return degrees * (1 - c + z * math.sqrt(c)) ** 3


def confidence_interval(est: Estimate, noise: str, confidence: float) -> Result:
    led = [LedgerEntry("confidence", "increments are independent Gaussian (white FM)", "assumed")]
    if est.estimator != "allan_disjoint_pairs" or noise != "WFM":
        return _refuse(REFUSED_EDF_NOT_ESTABLISHED,
                       "an exact degrees-of-freedom method exists here only for disjoint pairs under white FM", led)
    nu = float(est.difference_count)
    if nu < 10:
        return _refuse(REFUSED_EDF_TOO_SMALL, "chi-square approximation is unchecked below 10 degrees", led)
    upper_p, lower_p = (1 + confidence) / 2, (1 - confidence) / 2
    lower = nu * est.variance / chi2_quantile(upper_p, nu)
    upper = nu * est.variance / chi2_quantile(lower_p, nu)
    return Result(OK, {"lower": lower, "upper": upper, "degrees_of_freedom": nu, "confidence": confidence,
                       "method": "chi-square, Wilson-Hilferty quantiles"}, "interval on the variance", tuple(led))


# ---------------------------------------------------------------- tests with analytic oracles

def _meta(period: float = 1.0, **kw) -> MeasurementMetadata:
    return MeasurementMetadata(period, 0.0, 1e-9, **kw)


def _ingest(phase: list, period: float = 1.0, origin: float = 0.0, **kw) -> IngestedPhase:
    times = [origin + i * period for i in range(len(phase))]
    res = ingest_phase(times, phase, _meta(period, **kw))
    if not res.ok:
        raise AssertionError(res.status + " " + res.detail)
    return res.value


def run_checks() -> list:
    import random
    out = []
    rng = random.Random(20261223)

    drift = 1e-12
    quad = [0.5 * drift * (k * 1.0) ** 2 for k in range(400)]
    d = _ingest(quad)
    for m in (1, 3, 10):
        v = allan_overlapping(d, m).value.variance
        out.append((f"drift oracle D^2 tau^2/2 at m={m}", abs(v - drift ** 2 * m ** 2 / 2) / (drift ** 2 * m ** 2 / 2) < 1e-6))
    out.append(("Hadamard rejects linear drift", hadamard_overlapping(d, 3).value.variance < 1e-30))

    sx = 1e-9
    wpm = _ingest([rng.gauss(0, sx) for _ in range(100000)])
    for m in (1, 4):
        v = allan_overlapping(wpm, m).value.variance
        out.append((f"white PM scaling 3 sx^2/tau^2 at m={m}", abs(v / (3 * sx ** 2 / m ** 2) - 1) < 0.05))
    s = 1e-9
    x, acc = [], 0.0
    for _ in range(100000):
        acc += rng.gauss(0, s)
        x.append(acc)
    wfm = _ingest(x)
    for m in (1, 4):
        v = allan_overlapping(wfm, m).value.variance
        out.append((f"white FM scaling s^2/m at m={m}", abs(v / (s ** 2 / m) - 1) < 0.06))

    pts = [(m, modified_allan(wfm, m).value.variance) for m in (2, 4, 8, 16, 32)]
    nid = identify_noise(pts, 0.25)
    out.append(("noise identification finds white FM", nid.ok and nid.value["noise"] == "WFM"))
    ptsw = [(m, modified_allan(wpm, m).value.variance) for m in (2, 4, 8, 16, 32)]
    nidw = identify_noise(ptsw, 0.25)
    out.append(("noise identification finds white PM from the modified variance", nidw.ok and nidw.value["noise"] == "WPM"))
    mixed = []
    acc = 0.0
    for _ in range(100000):
        acc += rng.gauss(0, 1e-10)
        mixed.append(acc + rng.gauss(0, 2e-9))
    ptsm = [(m, modified_allan(_ingest(mixed), m).value.variance) for m in (1, 2, 4, 8, 16, 32, 64)]
    out.append(("mixed noise returns indeterminate", identify_noise(ptsm, 0.25).status == INDETERMINATE_MIXED_NOISE))
    out.append(("Allan slope near -2 is ambiguous", classify_allan_slope(-2.0, 0.2).status == INDETERMINATE_PHASE_NOISE_AMBIGUOUS))
    out.append(("slope near +2 flagged as drift-like", identify_noise([(1, 1.0), (2, 4.0), (4, 16.0)], 0.1).status == INDETERMINATE_DRIFT_OR_MIXED))

    out.append(("B2 equals 1 at ratio 1 for several mu",
                all(abs(bias_b2_power_law(1.0, mu) - 1) < 1e-12 for mu in (-1.5, -1, -0.5, 0, 0.5, 1, 1.5))))
    out.append(("B2 equals 1 for white FM at any ratio", abs(bias_b2_power_law(3.0, -1.0) - 1) < 1e-12))
    out.append(("B2 for random-walk FM at ratio 3 equals 4", abs(bias_b2_power_law(3.0, 1.0) - 4) < 1e-12))
    direct = (2 + 2 * 2.5 ** 1.5 - 3.5 ** 1.5 - 1.5 ** 1.5) / (4 - 2 ** 1.5)
    out.append(("B2 matches the direct formula away from singular mu", abs(bias_b2_power_law(2.5, -0.5) - direct) < 1e-12))
    at0 = bias_b2_power_law(2.5, 0.0)
    out.append(("B2 is continuous through mu = 0",
                all(abs(bias_b2_power_law(2.5, e) - at0) < 1e-5 for e in (-1e-6, 1e-9, 1e-6))))
    out.append(("B2 limit at mu = 0 matches the log form",
                abs(at0 - (2 * 6.25 * math.log(2.5) - 12.25 * math.log(3.5) - 2.25 * math.log(1.5)) / (-4 * math.log(2))) < 1e-12))
    out.append(("B2 refuses mu outside its domain", _raises(lambda: bias_b2_power_law(2.0, -2.0))))
    out.append(("B2 for white PM is 2/3 with dead time", abs(bias_b2_for_noise("WPM", 2.0).value - 2 / 3) < 1e-15))
    out.append(("B2 for flicker PM is indeterminate", bias_b2_for_noise("FPM", 2.0).status == INDETERMINATE_PHASE_NOISE_AMBIGUOUS))
    out.append(("B1 equals 1 at N = 2", all(abs(bias_b1(2, mu) - 1) < 1e-12 for mu in (-1, 0, 1e-9, 1))))
    out.append(("B1 limit at mu = 0 for N = 4 is 4/3", abs(bias_b1(4, 0.0) - 4 / 3) < 1e-12))
    out.append(("B1 equals 1 for white FM at N = 4", abs(bias_b1(4, -1.0) - 1) < 1e-12))
    out.append(("B1 is continuous through mu = 0", abs(bias_b1(8, 1e-7) - bias_b1(8, 0.0)) < 1e-6))

    out.append(("dead-time conversion leaves white FM unchanged",
                abs(convert_dead_time_to_zero(2.0, 1.0, 2.0, "WFM").value - 2.0) < 1e-12))
    flat = [(1, 1.0), (2, 0.5), (4, 0.25), (8, 0.125)]
    out.append(("tau conversion works with constant slope", abs(convert_across_tau(flat, 1, 8, 0.05).value - 0.125) < 1e-12))
    bent = [(1, 1.0), (2, 0.5), (4, 0.5), (8, 4.0)]
    out.append(("tau conversion refuses a changing slope", convert_across_tau(bent, 1, 8, 0.1).status == REFUSED_SLOPE_CHANGES))

    out.append(("chi-square 97.5 percent at 10 degrees near 20.483", abs(chi2_quantile(0.975, 10) / 20.483 - 1) < 0.005))
    out.append(("chi-square 2.5 percent at 10 degrees near 3.247", abs(chi2_quantile(0.025, 10) / 3.247 - 1) < 0.015))
    hits, trials = 0, 300
    for _ in range(trials):
        xs, a = [], 0.0
        for _ in range(61 * 2):
            a += rng.gauss(0, 1.0)
            xs.append(a)
        est = allan_disjoint_pairs(_ingest(xs), 2).value
        ci = confidence_interval(est, "WFM", 0.95).value
        hits += ci["lower"] <= 1.0 / 2 <= ci["upper"]
    out.append(("95 percent interval covers the true variance in 90 to 99 percent of trials", 0.90 <= hits / trials <= 0.99))
    out.append(("interval refused outside the established case", confidence_interval(allan_overlapping(wfm, 2).value, "WFM", 0.95).status == REFUSED_EDF_NOT_ESTABLISHED))
    out.append(("interval refused for small degrees of freedom",
                confidence_interval(allan_disjoint_pairs(_ingest(wfm.phase_s[:40]), 2).value, "WFM", 0.95).status == REFUSED_EDF_TOO_SMALL))

    out.append(("harmless time-origin shift leaves the estimate unchanged",
                allan_overlapping(_ingest(list(wfm.phase_s[:2000]), origin=1e6), 3).value.variance
                == allan_overlapping(_ingest(list(wfm.phase_s[:2000])), 3).value.variance))
    ramp = [v + 3e-6 + 2e-7 * k for k, v in enumerate(wfm.phase_s[:2000])]
    base = allan_overlapping(_ingest(list(wfm.phase_s[:2000])), 3).value.variance
    out.append(("constant offset and linear ramp leave the estimate unchanged",
                abs(allan_overlapping(_ingest(ramp), 3).value.variance / base - 1) < 1e-6))
    scaled = allan_overlapping(_ingest(list(wfm.phase_s[:2000]), period=2.0), 3).value.variance
    out.append(("doubling the sample period scales the variance by 1/4", abs(scaled / base - 0.25) < 1e-9))

    out.append(("averaging factor too large is refused", allan_overlapping(_ingest(list(wfm.phase_s[:10])), 5).status == REFUSED_AVERAGING_FACTOR_TOO_LARGE))
    out.append(("maximum averaging factor is accepted", allan_overlapping(_ingest(list(wfm.phase_s[:11])), 5).ok))
    times = [float(i) for i in range(50)]
    out.append(("non-monotonic time is refused", ingest_phase(times[:20] + [5.0] + times[21:], [0.0] * 50, _meta()).status == REFUSED_NON_MONOTONIC_TIME))
    gapped = times[:20] + [t + 3 for t in times[20:]]
    out.append(("a gap is refused", ingest_phase(gapped, [0.0] * 50, _meta()).status == REFUSED_GAPS_PRESENT))
    jittered = [t + (0.3 if i == 7 else 0.0) for i, t in enumerate(times)]
    out.append(("variable sampling is refused", ingest_phase(jittered, [0.0] * 50, _meta()).status == REFUSED_VARIABLE_SAMPLING))
    out.append(("dead time is refused", ingest_phase(times, [0.0] * 50, MeasurementMetadata(1.0, 0.1, 1e-9)).status == REFUSED_DEAD_TIME))
    slip = list(wfm.phase_s[:600])
    for k in range(300, 600):
        slip[k] += 1e-6
    res = ingest_phase([float(i) for i in range(600)], slip, _meta(cycle_slip_threshold_s=5e-7))
    out.append(("cycle slip is flagged in the audit record, not removed",
                res.ok and 300 in res.value.flagged_indices and len(res.value.phase_s) == 600
                and res.value.audit_record[0]["action"] == "flagged_not_removed"))
    out.append(("flagged samples block the estimate by default", allan_overlapping(res.value, 2).status == REFUSED_FLAGGED_SAMPLES))
    forced = allan_overlapping(res.value, 2, allow_flagged=True)
    out.append(("forcing records a violated ledger entry", forced.ok and any(e.state == "violated" for e in forced.ledger)))
    out.append(("missing bandwidth metadata is refused", check_bandwidth(_meta(), 10.0).status == REFUSED_MISSING_BANDWIDTH))
    full = _meta(bandwidth_hz=10.0, filter_shape="single-pole", bandwidth_margin_factor=5.0)
    out.append(("interval below the stated bandwidth threshold is refused", check_bandwidth(full, 0.01).status == REFUSED_BANDWIDTH_MARGIN))
    out.append(("interval above the threshold passes", check_bandwidth(full, 1.0).ok))
    out.append(("total and theo are reported unfinished", run_unfinished("total").status == UNFINISHED_ESTIMATOR and run_unfinished("theo").status == UNFINISHED_ESTIMATOR))
    out.append(("matrix marks every form incomplete", not any(v["complete"] for v in estimator_matrix().values())))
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
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
