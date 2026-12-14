"""Advisory arithmetic for the receipt allowance and the clock error budget.

Design proposal. No delay logs were supplied, so every delay distribution below is an assumed family and every rate is a
table over assumptions, not a measurement. Nothing here reads a log, contacts a relay or sets a clock.
Allowance. The fixed allowance is a worst-case geometric light time plus a relay delay quantile plus a margin, and it is
the same for every voter so that distance cannot change validity. The light time comes from the agency range of 54.6 to
400.2 million km. The relay part is a delay in the store-and-forward chain, which no geometry fixes, so it needs logs. A
budget b for relay delay plus margin covers a quantile q only when P(delay <= b) >= q. The distribution-free upper
confidence bound for a quantile uses the order statistics: the k-th smallest of n samples bounds the q-quantile from
above with confidence 1 - alpha when P(Binomial(n, q) <= k - 1) >= 1 - alpha. With no exceedance in n samples,
(1 - p)^n <= alpha bounds the exceedance probability p.
Clock budget. A clock that gains r microseconds a day drifts r times days. A sinusoidal rate of amplitude r over a
period P adds an offset of amplitude r P / (2 pi). Rates are the NIST values for a clock on the Martian areoid against one
on the Earth geoid: 477.60 microseconds a day on average, 226.80 amplitude over a Martian year, about 40 over roughly 15.8
years, with residual uncertainty about 0.1 microseconds a day. The areoid constant itself is not in this budget.

Usage:
  python allowancebudget.py
Exit codes: 0 every check passed, 1 a check failed.
"""
import math
import sys

import numpy as np
from scipy import stats

C = 299_792_458
NEAR_MKM, FAR_MKM = 54.6, 400.2
RATE, AMPLITUDE, MODULATION, RESIDUAL = 477.60, 226.80, 40.0, 0.1
MARTIAN_YEAR_DAYS, MODULATION_YEARS, SYNODIC_DAYS, YEAR_DAYS = 686.98, 15.8, 779.94, 365.25
SEED = 20261213


def light_minutes(million_km: float) -> float:
    if not (isinstance(million_km, (int, float)) and math.isfinite(million_km) and million_km > 0):
        raise ValueError("distance must be a positive number of million kilometres")
    return million_km * 1e9 / C / 60.0


def allowance(light_min: float, relay_min: float, margin_min: float) -> float:
    if min(light_min, relay_min, margin_min) < 0:
        raise ValueError("components must not be negative")
    return light_min + relay_min + margin_min


def quantile(family: str, q: float, **p) -> float:
    if not 0 < q < 1:
        raise ValueError("q must be between 0 and 1")
    if family == "exponential":
        return -p["mean"] * math.log(1 - q)
    if family == "gamma":
        return float(stats.gamma.ppf(q, a=p["shape"], scale=p["mean"] / p["shape"]))
    if family == "lognormal":
        return p["median"] * math.exp(p["sigma"] * stats.norm.ppf(q))
    raise ValueError("unknown family")


def coverage(family: str, budget: float, **p) -> float:
    if family == "exponential":
        return 1 - math.exp(-budget / p["mean"])
    if family == "gamma":
        return float(stats.gamma.cdf(budget, a=p["shape"], scale=p["mean"] / p["shape"]))
    if family == "lognormal":
        return float(stats.norm.cdf(math.log(budget / p["median"]) / p["sigma"]))
    raise ValueError("unknown family")


def samples_needed(p: float, alpha: float) -> int:
    if not (0 < p < 1 and 0 < alpha < 1):
        raise ValueError("p and alpha must be between 0 and 1")
    return math.ceil(math.log(alpha) / math.log(1 - p))


def order_index(n: int, q: float, alpha: float):
    if n < 1 or not (0 < q < 1 and 0 < alpha < 1):
        raise ValueError("need n >= 1 and q and alpha between 0 and 1")
    ks = np.arange(1, n + 1)
    ok = np.flatnonzero(stats.binom.cdf(ks - 1, n, q) >= 1 - alpha)
    return int(ks[ok[0]]) if ok.size else None


def upper_quantile_bound(samples, q: float, alpha: float):
    xs = np.sort(np.asarray(samples, dtype=float))
    k = order_index(len(xs), q, alpha)
    return None if k is None else float(xs[k - 1])


def drift_s(rate_us_per_day: float, days: float) -> float:
    return rate_us_per_day * 1e-6 * days


def days_to(threshold_s: float, rate_us_per_day: float) -> float:
    if threshold_s <= 0 or rate_us_per_day <= 0:
        raise ValueError("threshold and rate must be positive")
    return threshold_s / (rate_us_per_day * 1e-6)


def periodic_s(amplitude_us_per_day: float, period_days: float) -> float:
    return amplitude_us_per_day * 1e-6 * period_days / (2 * math.pi)


def main() -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    near, far = light_minutes(NEAR_MKM), light_minutes(FAR_MKM)
    print(f"light time: {near:.3f} min at {NEAR_MKM} million km, {far:.3f} min at {FAR_MKM} million km; round trip {2 * near:.1f} to {2 * far:.1f} min")
    print(f"supplied allowance 22.2 + 5 + 2.8 = {allowance(22.2, 5, 2.8):.1f} min; with the unrounded light time {allowance(far, 5, 2.8):.3f} min")
    budget = 5 + 2.8
    print(f"budget for relay delay plus margin {budget} min. assumed delay family | q 0.99 | q 0.999 | q 0.9999 | P(delay within budget)")
    families = [("exponential", {"mean": 0.5}), ("exponential", {"mean": 1.0}), ("exponential", {"mean": 2.0}), ("gamma", {"mean": 2.0, "shape": 2.0}),
                ("lognormal", {"median": 1.0, "sigma": 0.5}), ("lognormal", {"median": 1.0, "sigma": 1.0}), ("lognormal", {"median": 1.0, "sigma": 1.5})]
    for fam, p in families:
        print(f"{fam} {p} | " + " | ".join(f"{quantile(fam, q, **p):.2f}" for q in (0.99, 0.999, 0.9999)) + f" | {coverage(fam, budget, **p):.6f}")
    print(f"largest exponential mean whose 99.9th percentile fits the budget: {budget / -math.log(0.001):.3f} min; 99.99th: {budget / -math.log(0.0001):.3f} min")
    print(f"samples with zero exceedances of the budget needed to show exceedance below 0.001 with 95% confidence: {samples_needed(1e-3, 0.05)}; below 0.0001: {samples_needed(1e-4, 0.05)}")
    print("clock error budget | rate us/day | 1 day | 30 days | 365.25 days | 779.94 days (one synodic period), in seconds")
    for name, rate in (("secular rate", RATE), ("residual uncertainty", RESIDUAL)):
        print(f"{name} | {rate} | " + " | ".join(f"{drift_s(rate, d):.3g}" for d in (1, 30, YEAR_DAYS, SYNODIC_DAYS)))
    print(f"periodic offset amplitude, rate amplitude {AMPLITUDE} over a Martian year: {periodic_s(AMPLITUDE, MARTIAN_YEAR_DAYS):.4f} s; {MODULATION} over {MODULATION_YEARS} years: {periodic_s(MODULATION, MODULATION_YEARS * YEAR_DAYS):.4f} s")
    print("uncorrected, days until the offset reaches | 1 ms | 0.3 s (the attestation tolerance assumed earlier) | 1 s | 30 min allowance")
    print("| " + " | ".join(f"{days_to(t, RATE):.1f}" for t in (1e-3, 0.3, 1.0, 1800.0)))
    expect("the nearest and farthest ranges give about 3.0 and 22.2 minutes one way", abs(near - 3.035) < 0.001 and abs(far - 22.248) < 0.001)
    expect("22.2 + 5 + 2.8 is 30 minutes, and with the unrounded light time it is 30.05", abs(allowance(22.2, 5, 2.8) - 30.0) < 1e-9 and abs(allowance(far, 5, 2.8) - 30.048) < 0.001)
    expect("the margin of 2.8 minutes is 168 seconds, about 450 times the clock drift over a whole synodic period", abs(2.8 * 60 / drift_s(RATE, SYNODIC_DAYS) - 451) < 2)
    expect("the secular rate drifts 0.174 seconds a year and 0.373 seconds per synodic period", abs(drift_s(RATE, YEAR_DAYS) - 0.1744) < 0.0005 and abs(drift_s(RATE, SYNODIC_DAYS) - 0.3725) < 0.0005)
    expect("the periodic offsets are about 25 and 37 milliseconds", abs(periodic_s(AMPLITUDE, MARTIAN_YEAR_DAYS) - 0.0248) < 0.0002 and abs(periodic_s(MODULATION, MODULATION_YEARS * YEAR_DAYS) - 0.0367) < 0.0002)
    expect("an uncorrected clock reaches 0.3 s after about 628 days and 1 s after about 2,094 days", abs(days_to(0.3, RATE) - 628.1) < 0.2 and abs(days_to(1.0, RATE) - 2093.8) < 0.5)
    expect("the residual uncertainty over a year is about 37 microseconds", abs(drift_s(RESIDUAL, YEAR_DAYS) - 3.65e-5) < 1e-7)
    expect("the exponential quantile and coverage agree", abs(coverage("exponential", quantile("exponential", 0.999, mean=2.0), mean=2.0) - 0.999) < 1e-12)
    expect("the gamma and lognormal quantiles invert their coverage", abs(coverage("gamma", quantile("gamma", 0.999, mean=2.0, shape=2.0), mean=2.0, shape=2.0) - 0.999) < 1e-9 and abs(coverage("lognormal", quantile("lognormal", 0.999, median=1.0, sigma=1.0), median=1.0, sigma=1.0) - 0.999) < 1e-9)
    expect("a heavy lognormal tail does not fit the 7.8 minute budget at the 99.9th percentile while a light exponential does", quantile("lognormal", 0.999, median=1.0, sigma=1.5) > budget > quantile("exponential", 0.999, mean=1.0))
    expect("2,995 clean samples bound the exceedance below 0.001 at 95% confidence", samples_needed(1e-3, 0.05) == 2995 and (1 - 1e-3) ** 2995 <= 0.05 < (1 - 1e-3) ** 2994)
    expect("too few samples give no bound", upper_quantile_bound(np.arange(50.0), 0.999, 0.05) is None and order_index(2995, 0.999, 0.05) == 2995)
    rng = np.random.default_rng(SEED)
    true_q, trials, n = quantile("exponential", 0.99, mean=1.0), 600, 500
    k = order_index(n, 0.99, 0.05)
    held = sum(np.sort(rng.exponential(1.0, n))[k - 1] >= true_q for _ in range(trials)) / trials
    expect("the order-statistic bound covers the true 99th percentile in at least 94% of 600 synthetic trials", held >= 0.94, f"covered {held:.3f}, index {k} of {n}")
    bad = (lambda: light_minutes(0), lambda: allowance(-1, 0, 0), lambda: quantile("weibull", 0.5), lambda: quantile("exponential", 1.0, mean=1), lambda: samples_needed(0, 0.05), lambda: days_to(0, 1), lambda: order_index(0, 0.5, 0.05))
    expect("bad inputs are refused", all(_raises(c) for c in bad))
    failed = results.count(False)
    print("problems", failed)
    return 1 if failed else 0


def _raises(call) -> bool:
    try:
        call()
    except (ValueError, KeyError):
        return True
    return False


if __name__ == "__main__":
    sys.exit(main())
