"""Advisory comparison of transit models for the time a clearing substance takes to fall to a remaining fraction.

Design proposal. Three survival models are compared on a common footing, the mean and the spread (coefficient
of variation, cv) of the time a unit spends in the system:
  exponential       S(t) = exp(-t / mean). This is first-order clearance and has cv = 1 (assumption: well mixed).
  gamma             S(t) = Q(a, t a / mean) with shape a = 1 / cv^2, where Q is the regularised upper incomplete gamma.
  hypoexponential   two compartments in series. It can only represent cv from 1/sqrt(2) up to 1, so a published
                    spread below 0.707 cannot be matched by two stages and is reported as not representable.
All three scale with the mean, so the time to a remaining fraction is mean times a number that depends only on cv.
That makes the largest mean transit that still exits in a given time a one-line result per model.

What this does and does not use. The summary values below are published whole-gut and colonic transit figures for
marker passage in healthy adults. They describe how long markers take to pass the gut. They are not measured
clearance of any substance, which may be absorbed or retained. The spreads are inferred, and each inference is
named in its label. No individual-level transit data was found, so the models are matched to summaries and are
not fitted. The function fit_models compares the models by AIC on host-supplied samples, and it is tested here
only on simulated samples.

Usage:
  python transitmodelcheck.py [--samples FILE]
FILE holds one transit time in hours per line. Exit codes: 0 every check passed, 1 a check failed, 2 a usage error.
"""
import argparse
import math
import sys

import numpy as np
from scipy import optimize, special, stats

TARGET = 1e-3
EXITHOURS = 12.0
CAPHOURS = 120.0
ROOTHALF = math.sqrt(0.5)
CASES = (
    ("colonic markers, mean 35 h, upper limit 72 h read as mean + 2 SD", 35.0, (72.0 - 35.0) / 2 / 35.0),
    ("capsule whole gut, range 10 to 73 h read as mean +/- 2 SD", 41.5, (73.0 - 10.0) / 4 / 41.5),
)
SWEEP = (0.3, 0.5, ROOTHALF, 0.85, 1.0)
MODELS = ("exponential", "gamma", "hypoexponential")


def surv(model: str, t: float, mean: float, cv: float = 1.0) -> float:
    if not (math.isfinite(t) and t >= 0 and math.isfinite(mean) and mean > 0 and math.isfinite(cv) and cv > 0):
        raise ValueError("t must be finite and not negative, and mean and cv finite and positive")
    if model == "exponential":
        return math.exp(-t / mean)
    if model == "gamma":
        a = 1 / cv ** 2
        return float(special.gammaincc(a, t * a / mean))
    if model == "hypoexponential":
        if cv > 1 + 1e-12 or cv < ROOTHALF - 1e-9:
            raise ValueError("two stages represent only cv from 0.7071 to 1")
        if cv >= 1 - 1e-9:
            return math.exp(-t / mean)
        product = (mean ** 2 - (cv * mean) ** 2) / 2
        root = math.sqrt(max(mean ** 2 - 4 * product, 0.0))
        m1, m2 = (mean + root) / 2, (mean - root) / 2
        if m1 - m2 < 1e-6 * mean:
            m = mean / 2
            return math.exp(-t / m) * (1 + t / m)
        return (m1 * math.exp(-t / m1) - m2 * math.exp(-t / m2)) / (m1 - m2)
    raise ValueError("unknown model")


def time_to(model: str, fraction: float, mean: float, cv: float = 1.0) -> float:
    if not 0 < fraction < 1:
        raise ValueError("fraction must be in (0, 1)")
    if model == "exponential":
        return mean * math.log(1 / fraction)
    if model == "gamma":
        a = 1 / cv ** 2
        return mean / a * float(special.gammainccinv(a, fraction))
    return optimize.brentq(lambda t: surv(model, t, mean, cv) - fraction, 0.0, 100 * mean, xtol=1e-12)


def representable(model: str, cv: float) -> bool:
    return model != "hypoexponential" or ROOTHALF - 1e-9 <= cv <= 1 + 1e-12


def hypo_logpdf(x, m1: float, m2: float):
    if abs(m1 - m2) < 1e-6 * max(m1, m2):
        m = (m1 + m2) / 2
        return np.log(x) - x / m - 2 * math.log(m)
    return np.log(np.maximum((np.exp(-x / m1) - np.exp(-x / m2)) / (m1 - m2), 1e-300))


def fit_models(samples) -> dict:
    x = np.asarray(samples, dtype=float)
    if x.ndim != 1 or len(x) < 30 or not np.all(np.isfinite(x)) or np.any(x <= 0):
        raise ValueError("need at least 30 finite, positive transit times")
    n = len(x)
    mean = float(x.mean())
    loglik = {"exponential": -n * math.log(mean) - n}
    a, _, scale = stats.gamma.fit(x, floc=0)
    loglik["gamma"] = float(np.sum(stats.gamma.logpdf(x, a, 0, scale)))
    cv = float(x.std() / mean)
    start = [math.log(mean / 2 * (1 + math.sqrt(max(2 * min(max(cv, ROOTHALF), 1) ** 2 - 1, 0)))), math.log(mean / 2 * (1 - math.sqrt(max(2 * min(max(cv, ROOTHALF), 1) ** 2 - 1, 0))) + 1e-6)]
    best = optimize.minimize(lambda p: -float(np.sum(hypo_logpdf(x, math.exp(p[0]), math.exp(p[1])))), start, method="Nelder-Mead", options={"xatol": 1e-6, "fatol": 1e-9, "maxiter": 2000})
    loglik["hypoexponential"] = -float(best.fun)
    free = {"exponential": 1, "gamma": 2, "hypoexponential": 2}
    return {"aic": {m: 2 * free[m] - 2 * loglik[m] for m in MODELS}, "gamma shape": float(a), "mean": mean}


def run(samples_path=None) -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    print("case | cv | model | hours to 1e-3 | remaining at 12 h | remaining at 120 h")
    for label, mean, cv in CASES:
        for model in MODELS:
            if not representable(model, cv):
                print(f"{label} | {cv:.3f} | {model} | not representable with two stages | |")
                continue
            print(f"{label} | {cv:.3f} | {model} | {time_to(model, TARGET, mean, cv):.0f} | {surv(model, EXITHOURS, mean, cv):.4g} | {surv(model, CAPHOURS, mean, cv):.3g}")
    print("cv | exponential, gamma, hypoexponential: hours to 1e-3 per hour of mean | largest mean in hours that still exits to 1e-3 by 12 h")
    ratios = {}
    for cv in SWEEP:
        ratios[cv] = {m: time_to(m, TARGET, 1.0, cv) for m in MODELS if representable(m, cv)}
        print(f"{cv:.4f} | " + ", ".join(f"{m} {r:.3f}" for m, r in ratios[cv].items()) + " | " + ", ".join(f"{m} {EXITHOURS / r:.2f}" for m, r in ratios[cv].items()))
    print(f"the supplied central scenario of 247 h to 1e-3 implies a first-order mean of {247 / math.log(1 / TARGET):.1f} h")
    expect("first-order time to 1e-3 is ln(1000) times the mean", abs(time_to("exponential", TARGET, 1.0) - math.log(1000)) < 1e-12)
    expect("gamma with cv 1 equals first-order", abs(time_to("gamma", TARGET, 7.0, 1.0) - time_to("exponential", TARGET, 7.0)) < 1e-6)
    expect("two stages with equal rates equal a gamma of shape 2", abs(time_to("hypoexponential", TARGET, 9.0, ROOTHALF) - time_to("gamma", TARGET, 9.0, ROOTHALF)) < 1e-6)
    expect("the gamma closed form agrees with root finding", abs(time_to("gamma", TARGET, 5.0, 0.5) - optimize.brentq(lambda t: surv("gamma", t, 5.0, 0.5) - TARGET, 0, 500, xtol=1e-12)) < 1e-6)
    expect("a smaller spread shortens the time to 1e-3 for the same mean", all(ratios[a]["gamma"] < ratios[b]["gamma"] for a, b in zip(SWEEP, SWEEP[1:])))
    expect("the largest mean that exits in 12 h is 1.737 h first-order and below 12 h for every model and cv", abs(EXITHOURS / ratios[1.0]["exponential"] - 1.7373) < 1e-3 and all(EXITHOURS / r < EXITHOURS for row in ratios.values() for r in row.values()))
    expect("no model exits to 1e-3 in 12 h at the published means", all(surv(m, EXITHOURS, mean, cv) > 0.01 for _, mean, cv in CASES for m in MODELS if representable(m, cv)))
    expect("for the colonic case the gamma match reaches 1e-3 near the 120 h cap and first-order takes about twice as long", abs(time_to("gamma", TARGET, 35.0, CASES[0][2]) - CAPHOURS) < 6 and time_to("exponential", TARGET, 35.0) > 1.9 * time_to("gamma", TARGET, 35.0, CASES[0][2]))
    expect("bad inputs are refused", all(_raises(c) for c in (lambda: surv("gamma", -1, 5, 0.5), lambda: surv("hypoexponential", 5, 5, 0.5), lambda: time_to("gamma", 1.5, 5, 0.5), lambda: fit_models([1.0] * 10))))
    rng = np.random.default_rng(20261213)
    gamma_fit = fit_models(rng.gamma(3.0, 35.0 / 3.0, 2000))
    expect("AIC prefers gamma on gamma-shaped simulated times", gamma_fit["aic"]["gamma"] < min(gamma_fit["aic"]["exponential"], gamma_fit["aic"]["hypoexponential"]) and abs(gamma_fit["gamma shape"] - 3.0) < 0.4, f"shape {gamma_fit['gamma shape']:.2f}")
    hypo_fit = fit_models(rng.exponential(30.0, 2000) + rng.exponential(8.0, 2000))
    expect("AIC prefers two stages over first-order on two-stage simulated times", hypo_fit["aic"]["hypoexponential"] < hypo_fit["aic"]["exponential"] - 10)
    expo_fit = fit_models(rng.exponential(30.0, 2000))
    expect("first-order is within 4 AIC of the best on first-order simulated times", expo_fit["aic"]["exponential"] - min(expo_fit["aic"].values()) <= 4 and abs(expo_fit["gamma shape"] - 1.0) < 0.15, f"shape {expo_fit['gamma shape']:.2f}")
    if samples_path:
        with open(samples_path, encoding="utf-8") as handle:
            fitted = fit_models([float(line) for line in handle if line.strip()])
        print("AIC on supplied samples:", {k: round(v, 1) for k, v in fitted["aic"].items()})
    failed = results.count(False)
    print("problems", failed)
    return 1 if failed else 0


def _raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory transit model comparison.")
    parser.add_argument("--samples")
    args = parser.parse_args(argv)
    try:
        return run(args.samples)
    except (OSError, ValueError) as err:
        print(f"cannot use the samples: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
