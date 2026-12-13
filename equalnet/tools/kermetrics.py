"""Checks on the K, E and R metric semantics, with interval reporting.

Metric directions: K higher is better (definition not supplied), E higher is better, R lower is better.
E is taken as 1 - R_max, where R_max is the largest residual over planes. All data are synthetic.

Usage: python kermetrics.py [--only consistency dependence uncertainty validation]
Exit codes: 0 all checks passed, 1 a check failed, 2 the input data was malformed.
"""
import argparse
import sys
from statistics import NormalDist
from typing import Optional

import numpy as np


class DataError(ValueError):
    """Raised when input data is malformed."""


def impliede(rlow: float, rhigh: float) -> tuple:
    if not (0.0 <= rlow <= rhigh <= 1.0):
        raise DataError("need 0 <= rlow <= rhigh <= 1")
    return 1.0 - rhigh, 1.0 - rlow


def consistency(e: float, rlow: float, rhigh: float, tol: float = 0.005) -> dict:
    low, high = impliede(rlow, rhigh)
    gap = 0.0 if low - tol <= e <= high + tol else (e - high if e > high else e - low)
    return {"impliedErange": (round(low, 3), round(high, 3)), "impliedRmaxfromE": round(1.0 - e, 3), "gap": round(gap, 3), "consistent": gap == 0.0}


def planeintervals(data: np.ndarray, z: float = 1.96) -> tuple:
    data = np.asarray(data, float)
    if data.ndim != 2 or data.shape[1] < 3:
        raise DataError("need a planes-by-samples array with at least three samples")
    if np.any(data < 0) or not np.all(np.isfinite(data)):
        raise DataError("residual samples must be finite and not negative")
    mean = data.mean(axis=1)
    se = data.std(axis=1, ddof=1) / np.sqrt(data.shape[1])
    return mean, mean - z * se, mean + z * se


def unionrmax(data: np.ndarray, alpha: float = 0.05) -> dict:
    """Conservative interval for R_max: the largest lower bound to the largest upper bound over planes.

    Each plane uses a Bonferroni-adjusted normal interval so the planes are covered together at 1 - alpha.
    """
    data = np.asarray(data, float)
    if data.ndim != 2 or not (0.0 < alpha < 1.0):
        raise DataError("need a planes-by-samples array and 0 < alpha < 1")
    z = NormalDist().inv_cdf(1.0 - alpha / (2.0 * data.shape[0]))
    mean, low, high = planeintervals(data, z)
    lo, hi = float(max(low.max(), 0.0)), float(min(high.max(), 1.0))
    return {"rmax": float(mean.max()), "low": lo, "high": hi, "e": 1.0 - float(mean.max()), "elow": 1.0 - hi, "ehigh": 1.0 - lo}


def bootstrapemax(data: np.ndarray, rng: np.random.Generator, reps: int = 300, level: float = 0.95) -> tuple:
    data = np.asarray(data, float)
    k, n = data.shape
    idx = rng.integers(0, n, size=(reps, n))
    means = data[:, idx].mean(axis=2)
    boots = means.max(axis=0)
    a = (1 - level) / 2
    return float(np.quantile(boots, a)), float(np.quantile(boots, 1 - a))


def rundconsistency() -> list:
    results = []
    c = consistency(0.91, 0.11, 0.14)
    results.append(("the supplied figures disagree: E = 0.91 would need R_max = 0.09, below the reported R range", not c["consistent"] and c["gap"] > 0.01, c))
    results.append(("E near 0.86 to 0.89 would be consistent with R between 0.11 and 0.14", consistency(0.875, 0.11, 0.14)["consistent"], None))
    return results


def rundependence() -> list:
    results = []
    rng = np.random.default_rng(8)
    r = rng.uniform(0.0, 0.3, size=(20000, 5))
    e = 1.0 - r.max(axis=1)
    corr_max = float(np.corrcoef(e, r.max(axis=1))[0, 1])
    corr_mean = float(np.corrcoef(e, r.mean(axis=1))[0, 1])
    results.append(("E is a deterministic function of R_max, so their correlation is exactly minus one", abs(corr_max + 1.0) < 1e-9, round(corr_max, 6)))
    results.append(("E is strongly but not perfectly related to the mean residual", -0.95 < corr_mean < -0.3, round(corr_mean, 3)))
    return results


def rununcertainty() -> list:
    results = []
    k, n, sd, true = 5, 30, 0.05, 0.10
    rng = np.random.default_rng(12)
    maxes, covered_union, covered_boot, widths_u, widths_b = [], 0, 0, [], []
    reps = 400
    for _ in range(reps):
        data = rng.normal(true, sd, size=(k, n)).clip(min=0.0)
        u = unionrmax(data)
        maxes.append(u["rmax"])
        covered_union += u["low"] <= true <= u["high"]
        lo, hi = bootstrapemax(data, rng)
        covered_boot += lo <= true <= hi
        widths_u.append(u["high"] - u["low"])
        widths_b.append(hi - lo)
    bias = float(np.mean(maxes)) - true
    results.append(("the largest of several noisy residuals is biased upward, so E is biased downward", 0.005 < bias < 0.02, {"bias in R_max": round(bias, 4), "bias in E": round(-bias, 4)}))
    cu, cb = covered_union / reps, covered_boot / reps
    results.append(("the adjusted union interval covers the true R_max at least 95 percent of the time", cu >= 0.95, {"union coverage": round(cu, 3), "mean width": round(float(np.mean(widths_u)), 4)}))
    results.append(("a naive percentile bootstrap of the maximum under-covers and is not recommended", cb < 0.9, {"bootstrap coverage": round(cb, 3), "mean width": round(float(np.mean(widths_b)), 4)}))
    data = rng.normal(true, sd, size=(k, n)).clip(min=0.0)
    u = unionrmax(data)
    results.append(("E is reported as an interval mirrored from R_max", abs(u["elow"] - (1 - u["high"])) < 1e-12 and u["elow"] <= u["e"] <= u["ehigh"], {k2: round(v, 3) for k2, v in u.items()}))
    return results


def runvalidation() -> list:
    results = []
    cases = {
        "R range outside 0 to 1": lambda: impliede(0.2, 1.5),
        "inverted R range": lambda: impliede(0.3, 0.1),
        "too few samples": lambda: planeintervals(np.ones((3, 2))),
        "negative residuals": lambda: planeintervals(-np.ones((3, 5))),
    }
    for name, call in cases.items():
        try:
            call()
            rejected = False
        except DataError:
            rejected = True
        results.append((name + " rejected", rejected, None))
    return results


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="K, E and R metric semantics checks on synthetic data.")
    parser.add_argument("--only", nargs="+", choices=("consistency", "dependence", "uncertainty", "validation"))
    args = parser.parse_args(argv)
    wanted = set(args.only or ("consistency", "dependence", "uncertainty", "validation"))
    table = {"consistency": rundconsistency, "dependence": rundependence, "uncertainty": rununcertainty, "validation": runvalidation}
    results = []
    try:
        for key, fn in table.items():
            if key in wanted:
                results += [(key + ": " + a, b, c) for a, b, c in fn()]
    except DataError as err:
        print(f"data error: {err}", file=sys.stderr)
        return 2
    problems = 0
    for name, ok, detail in results:
        problems += not bool(ok)
        shown = "" if detail is None or (isinstance(detail, (list, dict)) and not detail) else " " + str(detail)
        print(("pass " if ok else "FAIL ") + name + shown)
    print("problems", problems)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
