"""Fit first-order and alternative kinetics to biodegradation curves and compare t90.

Biodegradation is a percentage of theoretical carbon converted to CO2, so larger is more degraded.
The first-order model with a 100 percent plateau gives t90 = ln(10) / k. The alternatives allow a free
plateau, a lag phase, or two rate phases. All data in the checks are synthetic; no laboratory curves
were available.

Usage: python degradationkinetics.py [--only fits validation]
Exit codes: 0 all checks passed, 1 a check failed, 2 the input data was malformed.
"""
import argparse
import math
import sys
from typing import Callable, Optional

import numpy as np
from scipy.optimize import least_squares

TARGET = 90.0


class DataError(ValueError):
    """Raised when input data is malformed."""


def m1(t, k):
    return 100.0 * (1.0 - np.exp(-k * t))


def m1a(t, a, k):
    return a * (1.0 - np.exp(-k * t))


def m2(t, a, k, lam):
    return a * (1.0 - np.exp(-k * np.clip(t - lam, 0.0, None)))


def m3(t, a1, k1, a2, k2):
    return a1 * (1.0 - np.exp(-k1 * t)) + a2 * (1.0 - np.exp(-k2 * t))


def plateau(name: str, p) -> float:
    if name == "M1":
        return 100.0
    if name == "M3":
        return p[0] + p[2]
    return p[0]


MODELS = {
    "M1": (m1, 1, [(1e-5,), (5.0,)], [[0.005], [0.02], [0.05], [0.2]]),
    "M1A": (m1a, 2, [(1.0, 1e-5), (120.0, 5.0)], [[a, k] for a in (60.0, 90.0, 100.0) for k in (0.01, 0.05, 0.2)]),
    "M2": (m2, 3, [(1.0, 1e-5, 0.0), (120.0, 5.0, 120.0)], [[a, k, lam] for a in (60.0, 95.0) for k in (0.02, 0.1) for lam in (0.0, 10.0, 30.0)]),
    "M3": (m3, 4, [(0.0, 1e-5, 0.0, 1e-5), (120.0, 5.0, 120.0, 5.0)], [[a1, k1, a2, k2] for a1 in (30.0, 60.0) for a2 in (30.0, 60.0) for k1 in (0.1, 0.3) for k2 in (0.005, 0.02)]),
}


def checkcurve(t, y) -> tuple:
    t, y = np.asarray(t, float), np.asarray(y, float)
    if t.ndim != 1 or t.shape != y.shape or len(t) < 8:
        raise DataError("need at least eight paired time and percentage values")
    if not (np.all(np.isfinite(t)) and np.all(np.isfinite(y))):
        raise DataError("values must be finite")
    if np.any(t < 0) or np.any(np.diff(t) <= 0):
        raise DataError("times must be non-negative and increasing")
    if np.any(y < -10.0) or np.any(y > 120.0):
        raise DataError("percentages must lie between -10 and 120")
    return t, y


def fitmodel(name: str, t: np.ndarray, y: np.ndarray) -> dict:
    func, nparams, bounds, starts = MODELS[name]
    best = None
    for start in starts:
        try:
            res = least_squares(lambda p: func(t, *p) - y, start, bounds=bounds)
        except ValueError:
            continue
        if best is None or res.cost < best.cost:
            best = res
    if best is None:
        raise DataError("no fit could be started")
    sse = float(2.0 * best.cost)
    n, kk = len(t), nparams + 1
    aicc = n * math.log(max(sse, 1e-12) / n) + 2 * kk + (2 * kk * (kk + 1)) / max(n - kk - 1, 1)
    p = list(best.x)
    return {"name": name, "params": p, "sse": sse, "aicc": aicc, "t90": t90(name, p)}


def t90(name: str, p) -> Optional[float]:
    func = MODELS[name][0]
    if plateau(name, p) <= TARGET:
        return None
    lo, hi = 0.0, 1.0
    while func(np.array([hi]), *p)[0] < TARGET:
        hi *= 2.0
        if hi > 1e7:
            return None
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if func(np.array([mid]), *p)[0] < TARGET:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def fitall(t, y) -> dict:
    t, y = checkcurve(t, y)
    fits = {name: fitmodel(name, t, y) for name in MODELS}
    fits["selected"] = min((f for f in fits.values()), key=lambda f: f["aicc"])["name"]
    return fits


def synth(func: Callable, params, seed: int, sd: float = 2.0) -> tuple:
    rng = np.random.default_rng(seed)
    t = np.linspace(0.0, 180.0, 25)
    return t, func(t, *params) + rng.normal(0.0, sd, size=len(t))


def runfits() -> list:
    results = []
    t, y = synth(m1, [0.02], 1)
    f = fitall(t, y)
    closed = math.log(10.0) / f["M1"]["params"][0]
    results.append(("first-order data: t90 from the root search matches ln(10)/k", abs(f["M1"]["t90"] - closed) < 1e-3, {"k": round(f["M1"]["params"][0], 4), "t90": round(f["M1"]["t90"], 1), "truth": round(math.log(10) / 0.02, 1)}))
    results.append(("first-order data: a first-order model is selected", f["selected"] in ("M1", "M1A") and abs(f["M1"]["t90"] / (math.log(10) / 0.02) - 1.0) < 0.08, f["selected"]))
    truth2 = 20.0 - math.log(1.0 - 0.9 / 0.95) / 0.04
    t, y = synth(m2, [95.0, 0.04, 20.0], 2)
    f = fitall(t, y)
    err1 = abs(f["M1"]["t90"] / truth2 - 1.0) if f["M1"]["t90"] else None
    results.append(("lag data: the lag model is selected clearly over plain first order", f["selected"] == "M2" and f["M1"]["aicc"] - f["M2"]["aicc"] > 10.0, {"selected": f["selected"], "delta aicc": round(f["M1"]["aicc"] - f["M2"]["aicc"], 1)}))
    results.append(("lag data: forcing plain first order misstates t90", err1 is not None and err1 > 0.1, {"truth": round(truth2, 1), "M1": None if f["M1"]["t90"] is None else round(f["M1"]["t90"], 1), "selected": None if f[f["selected"]]["t90"] is None else round(f[f["selected"]]["t90"], 1)}))
    t, y = synth(m1a, [85.0, 0.03], 3)
    f = fitall(t, y)
    results.append(("plateau below 90 percent: the selected model reports no t90 while forced first order reports one", f[f["selected"]]["t90"] is None and f["M1"]["t90"] is not None, {"selected": f["selected"], "forced M1 t90": round(f["M1"]["t90"], 1)}))
    t, y = synth(m3, [50.0, 0.15, 45.0, 0.01], 4)
    f = fitall(t, y)
    results.append(("two-phase data: first order is rejected in favour of a richer model", f["selected"] != "M1" and f["M1"]["aicc"] - f[f["selected"]]["aicc"] > 10.0, {"selected": f["selected"], "delta aicc": round(f["M1"]["aicc"] - f[f["selected"]]["aicc"], 1)}))
    return results


def runvalidation() -> list:
    results = []
    good_t = np.linspace(0, 100, 10)
    good_y = np.linspace(0, 80, 10)
    cases = {
        "too few points": lambda: checkcurve([0, 1, 2], [0, 1, 2]),
        "non-increasing times": lambda: checkcurve([0, 1, 1, 2, 3, 4, 5, 6], good_y[:8]),
        "percentage out of range": lambda: checkcurve(good_t, good_y * 3),
        "non-finite value": lambda: checkcurve(good_t, np.append(good_y[:-1], np.nan)),
        "negative time": lambda: checkcurve(good_t - 5, good_y),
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
    parser = argparse.ArgumentParser(description="Biodegradation kinetics checks on synthetic data.")
    parser.add_argument("--only", nargs="+", choices=("fits", "validation"))
    args = parser.parse_args(argv)
    wanted = set(args.only or ("fits", "validation"))
    table = {"fits": runfits, "validation": runvalidation}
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
