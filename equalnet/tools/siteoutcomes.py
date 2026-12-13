"""Site-outcome model checks for kelp survival and seagrass seed survival.

Fits a binomial logistic model to site-level counts, reports overdispersion and
leave-one-site-out skill, and flags designs with too few sites per predictor.
All data here are synthetic; no real multi-site outcome table was available.

Usage: python siteoutcomes.py [--only recovery smallsites validation]
Exit codes: 0 all checks passed, 1 a check failed, 2 the input data was malformed.
"""
import argparse
import sys
from typing import Optional

import numpy as np

MINSITESPERPREDICTOR = 10


class DataError(ValueError):
    """Raised when input data is malformed."""


def checkinputs(x: np.ndarray, y: np.ndarray, n: np.ndarray) -> None:
    if x.ndim != 2 or len(x) != len(y) or len(y) != len(n):
        raise DataError("x, y and n must line up")
    if np.any(n <= 0) or np.any(y < 0) or np.any(y > n):
        raise DataError("need n > 0 and 0 <= y <= n")
    if not np.all(np.isfinite(x)):
        raise DataError("x must be finite")


def fitbinomial(x: np.ndarray, y: np.ndarray, n: np.ndarray, maxiter: int = 100, ridge: float = 1e-8) -> dict:
    """Iteratively reweighted least squares. x must include an intercept column."""
    checkinputs(x, y, n)
    rows, cols = x.shape
    if rows <= cols:
        raise DataError("need more sites than parameters")
    beta = np.zeros(cols)
    converged = False
    for _ in range(maxiter):
        eta = np.clip(x @ beta, -35.0, 35.0)
        mu = np.clip(1.0 / (1.0 + np.exp(-eta)), 1e-9, 1 - 1e-9)
        w = np.maximum(n * mu * (1 - mu), 1e-9)
        z = eta + (y / n - mu) / (mu * (1 - mu))
        xtwx = x.T @ (x * w[:, None]) + ridge * np.eye(cols)
        new = np.linalg.solve(xtwx, x.T @ (w * z))
        if np.max(np.abs(new - beta)) < 1e-10:
            beta, converged = new, True
            break
        beta = new
    eta = np.clip(x @ beta, -35.0, 35.0)
    mu = np.clip(1.0 / (1.0 + np.exp(-eta)), 1e-9, 1 - 1e-9)
    w = np.maximum(n * mu * (1 - mu), 1e-9)
    cov = np.linalg.inv(x.T @ (x * w[:, None]) + ridge * np.eye(cols))
    pearson = np.sum((y - n * mu) ** 2 / (n * mu * (1 - mu)))
    return {"beta": beta, "se": np.sqrt(np.diag(cov)), "converged": converged,
            "separation": bool(np.max(np.abs(beta)) > 15), "dispersion": pearson / (rows - cols)}


def loso(x: np.ndarray, y: np.ndarray, n: np.ndarray) -> Optional[float]:
    """Leave-one-site-out skill: one minus model error over error of the pooled proportion."""
    rows = len(y)
    errm, errb = 0.0, 0.0
    for i in range(rows):
        keep = np.arange(rows) != i
        try:
            fit = fitbinomial(x[keep], y[keep], n[keep])
        except DataError:
            return None
        if fit["separation"] or not fit["converged"]:
            return None
        pred = 1.0 / (1.0 + np.exp(-float(np.clip(x[i] @ fit["beta"], -35.0, 35.0))))
        base = y[keep].sum() / n[keep].sum()
        obs = y[i] / n[i]
        errm += (obs - pred) ** 2
        errb += (obs - base) ** 2
    return None if errb == 0 else 1.0 - errm / errb


def adequacy(sites: int, predictors: int) -> dict:
    if sites < 1 or predictors < 1:
        raise DataError("sites and predictors must be positive")
    ratio = sites / predictors
    return {"sitesperpredictor": round(ratio, 2), "adequate": ratio >= MINSITESPERPREDICTOR}


def synthetic(rng: np.random.Generator, sites: int, trials: int, beta: np.ndarray) -> tuple:
    cov = rng.normal(size=(sites, len(beta) - 1))
    x = np.column_stack([np.ones(sites), cov])
    p = 1.0 / (1.0 + np.exp(-(x @ beta)))
    n = np.full(sites, trials)
    return x, rng.binomial(n, p).astype(float), n.astype(float)


def runrecovery() -> list:
    results = []
    truth = np.array([-1.0, -0.8, 0.5, -0.3])
    rng = np.random.default_rng(21)
    x, y, n = synthetic(rng, 300, 50, truth)
    fit = fitbinomial(x, y, n)
    err = float(np.max(np.abs(fit["beta"] - truth)))
    results.append(("known coefficients are recovered from 300 sites", fit["converged"] and err < 0.12, {"max error": round(err, 3)}))
    results.append(("data from the fitted model show no overdispersion", 0.8 < fit["dispersion"] < 1.25, round(fit["dispersion"], 3)))
    skill = loso(x, y, n)
    results.append(("leave-one-site-out skill is clearly positive when effects exist", skill is not None and skill > 0.3, None if skill is None else round(skill, 3)))
    xn, yn, nn = synthetic(np.random.default_rng(22), 300, 50, np.array([-1.0, 0.0, 0.0, 0.0]))
    nullskill = loso(xn, yn, nn)
    results.append(("leave-one-site-out skill is near zero when there are no effects", nullskill is not None and nullskill < 0.05, None if nullskill is None else round(nullskill, 3)))
    return results


def runsmallsites() -> list:
    results = []
    results.append(("six sites with three predictors is flagged as inadequate", not adequacy(6, 3)["adequate"], adequacy(6, 3)))
    results.append(("eight sites with three predictors is flagged as inadequate", not adequacy(8, 3)["adequate"], adequacy(8, 3)))
    results.append(("300 sites with three predictors is adequate", adequacy(300, 3)["adequate"], adequacy(300, 3)))
    truth = np.array([-3.0, -0.8, 0.5, -0.3])
    rng = np.random.default_rng(31)
    unusable, skills = 0, []
    reps = 150
    for _ in range(reps):
        x, y, n = synthetic(rng, 6, 100, truth)
        skill = loso(x, y, n)
        if skill is None:
            unusable += 1
        else:
            skills.append(skill)
    summary = {"unusable": unusable / reps, "median skill": round(float(np.median(skills)), 3) if skills else None, "share below zero": round(float(np.mean(np.array(skills) < 0)), 3) if skills else None}
    results.append(("with six sites the real effects are usually not recoverable out of sample", bool(skills) and float(np.median(skills)) < 0.3, summary))
    return results


def runvalidation() -> list:
    results = []
    cases = {
        "survivors above trials": lambda: fitbinomial(np.ones((5, 1)), np.array([6.0] * 5), np.array([5.0] * 5)),
        "zero trials": lambda: fitbinomial(np.ones((5, 1)), np.zeros(5), np.zeros(5)),
        "more parameters than sites": lambda: fitbinomial(np.ones((2, 3)), np.ones(2), np.full(2, 5.0)),
        "zero sites": lambda: adequacy(0, 3),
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
    parser = argparse.ArgumentParser(description="Site outcome model checks on synthetic data.")
    parser.add_argument("--only", nargs="+", choices=("recovery", "smallsites", "validation"))
    args = parser.parse_args(argv)
    wanted = set(args.only or ("recovery", "smallsites", "validation"))
    results = []
    try:
        if "recovery" in wanted:
            results += [("recovery: " + a, b, c) for a, b, c in runrecovery()]
        if "smallsites" in wanted:
            results += [("smallsites: " + a, b, c) for a, b, c in runsmallsites()]
        if "validation" in wanted:
            results += [("validation: " + a, b, c) for a, b, c in runvalidation()]
    except (DataError, np.linalg.LinAlgError) as err:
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
