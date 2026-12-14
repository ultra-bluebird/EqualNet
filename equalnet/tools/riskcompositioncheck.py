"""Advisory comparison of risk composition models and per-corridor budgets.

Design proposal. It computes numbers under stated models and does not choose one. Which model applies, and
what the soft margin means, are the host's decisions. Nothing here measures or controls any real system.

Models for the chance that at least one corridor event happens, given each corridor's own risk r:
  additive       min(1, sum r). This is the upper Frechet bound, reached only when events never overlap.
  independent    1 - product of (1 - r).
  comonotone     max r. This is the lower Frechet bound, reached only when events are perfectly aligned.
  clayton, gumbel  exchangeable Archimedean copulas with dependence set by Kendall's tau. Event i is
                 U_i <= r_i, so P(none) is the alternating sum over corridor subsets of psi(sum phi(r_i)).
Frechet bounds hold for every model: max(r) <= P(any) <= min(1, sum r). Kendall's tau runs from 0 up to 0.99
because the closed forms overflow in floating point beyond that. The Gumbel copula is checked against its
closed form for two corridors only and is not simulated here.

Budgets. For N corridors the equal budget is the per-corridor risk at which P(any) equals the ceiling. A
weighted allocation scales host-given corridor weights. Weights describe corridors, never beings. The equal
split is the default and any unequal weights are the host's explicit choice.

The soft margin has two candidate readings that the table shows side by side: a warning band under the
ceiling (target ceiling minus margin) and a tolerance above it (ceiling plus margin). Neither is adopted.

Usage:
  python riskcompositioncheck.py [--trials N]
Exit codes: 0 every check passed, 1 a check failed, 2 a usage error.
"""
import argparse
import math
import sys

import numpy as np

CEILING = 0.30
MARGIN = 0.05
MAXTAU = 0.99
TAUGRID = (0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 0.99)


def validate(risks) -> None:
    if not risks or any(isinstance(r, bool) or not isinstance(r, (int, float)) or not math.isfinite(r) or r < 0 or r > 1 for r in risks):
        raise ValueError("risks must be a non-empty list of finite numbers in [0, 1]")


def additive(risks) -> float:
    validate(risks)
    return min(1.0, sum(risks))


def independent(risks) -> float:
    validate(risks)
    none = 1.0
    for r in risks:
        none *= 1.0 - r
    return 1.0 - none


def comonotone(risks) -> float:
    validate(risks)
    return max(risks)


def theta(family: str, tau: float) -> float:
    if family not in ("clayton", "gumbel") or not 0 < tau <= MAXTAU:
        raise ValueError(f"family must be clayton or gumbel and tau in (0, {MAXTAU}]")
    return 2 * tau / (1 - tau) if family == "clayton" else 1 / (1 - tau)


def phi(family: str, t: float, th: float) -> float:
    return t ** (-th) - 1 if family == "clayton" else (-math.log(t)) ** th


def psi(family: str, s: float, th: float) -> float:
    return (1 + s) ** (-1 / th) if family == "clayton" else math.exp(-(s ** (1 / th)))


def copula(risks, family: str, tau: float) -> float:
    validate(risks)
    if tau == 0:
        return independent(risks)
    th = theta(family, tau)
    live = [r for r in risks if r > 0]
    try:
        values = [phi(family, r, th) if r < 1 else 0.0 for r in live]
        none = 0.0
        for mask in range(1 << len(live)):
            total = sum(v for i, v in enumerate(values) if mask >> i & 1)
            none += (-1) ** bin(mask).count("1") * psi(family, total, th)
    except OverflowError:
        raise ValueError("outside the numeric range of this checker")
    return 1.0 - none


def pany(model: str, risks, tau: float = 0.0) -> float:
    if model == "additive":
        return additive(risks)
    if model == "independent":
        return independent(risks)
    if model == "comonotone":
        return comonotone(risks)
    return copula(risks, model, tau)


def phicoefficient(r: float, anyp: float) -> float:
    return ((2 * r - anyp) - r * r) / (r * (1 - r))


def solve(fn, target: float, hi: float) -> float:
    if fn(hi) < target:
        return hi
    lo = 0.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if fn(mid) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def equal_budget(n: int, model: str, target: float = CEILING, tau: float = 0.0) -> float:
    if not isinstance(n, int) or n < 1 or not 0 < target < 1:
        raise ValueError("n must be a positive integer and the target in (0, 1)")
    if model == "additive":
        return target / n
    if model == "independent":
        return 1 - (1 - target) ** (1 / n)
    if model == "comonotone":
        return target
    return solve(lambda b: copula([b] * n, model, tau), target, 1.0)


def allocate(weights, model: str, target: float = CEILING, tau: float = 0.0) -> list:
    if not weights or any(isinstance(w, bool) or not isinstance(w, (int, float)) or not math.isfinite(w) or w <= 0 for w in weights):
        raise ValueError("weights must be finite and positive")
    scale = solve(lambda s: pany(model, [min(1.0, s * w) for w in weights], tau), target, 1.0 / max(weights))
    return [scale * w for w in weights]


def simulate(budgets, model: str, tau: float, trials: int, seed: int) -> float:
    rng = np.random.default_rng(seed)
    count = len(budgets)
    if model == "independent":
        u = rng.random((trials, count))
    elif model == "clayton":
        th = theta("clayton", tau)
        v = rng.gamma(1 / th, 1.0, size=(trials, 1))
        u = (1 + rng.exponential(1.0, size=(trials, count)) / v) ** (-1 / th)
    else:
        raise ValueError("only independent and clayton are simulated")
    return float(np.mean((u < np.array(budgets)).any(axis=1)))


def run(trials: int) -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    two = [CEILING, CEILING]
    print(f"two corridors at {CEILING}: additive {additive(two):.3f}, independent {independent(two):.3f}, comonotone {comonotone(two):.3f}")
    print("tau | clayton P(any) | clayton phi | gumbel P(any) | gumbel phi")
    rows = {}
    for tau in TAUGRID:
        rows[tau] = {f: copula(two, f, tau) for f in ("clayton", "gumbel")}
        print(f"{tau} | " + " | ".join(f"{rows[tau][f]:.4f} | {phicoefficient(CEILING, rows[tau][f]):.3f}" for f in ("clayton", "gumbel")))
    for target, name in ((CEILING + MARGIN, "ceiling plus margin"), (CEILING - MARGIN, "ceiling minus margin")):
        for family in ("clayton", "gumbel"):
            low, high = 0.0, MAXTAU
            met = copula(two, family, high) <= target
            for _ in range(60):
                mid = (low + high) / 2
                if copula(two, family, mid) > target:
                    low = mid
                else:
                    high = mid
            print(f"smallest tau for two corridors at {CEILING} to reach {target:.2f} ({name}), {family}: " + (f"{high:.3f}" if met else f"not reached by tau {MAXTAU}"))
    lower, upper = max(two), min(1.0, sum(two))
    expect("every copula value lies within the Frechet bounds", all(lower - 1e-12 <= v <= upper + 1e-12 for r in rows.values() for v in r.values()))
    expect("P(any) falls as tau rises", all(rows[a][f] >= rows[b][f] for a, b in zip(TAUGRID, TAUGRID[1:]) for f in ("clayton", "gumbel")))
    expect("tau 0 equals the independent value and tau 0.99 is near the ceiling", abs(rows[0.0]["clayton"] - 0.51) < 1e-12 and all(0.30 <= rows[0.99][f] < 0.31 for f in ("clayton", "gumbel")))
    theta_c, theta_g = theta("clayton", 0.5), theta("gumbel", 0.5)
    closed_c = 0.6 - (2 * CEILING ** -theta_c - 1) ** (-1 / theta_c)
    closed_g = 0.6 - math.exp(-(2 * (-math.log(CEILING)) ** theta_g) ** (1 / theta_g))
    expect("the general routine matches both two-corridor closed forms", abs(copula(two, "clayton", 0.5) - closed_c) < 1e-12 and abs(copula(two, "gumbel", 0.5) - closed_g) < 1e-12)
    expect("only perfect alignment reaches the ceiling, so no model with tau below 1 stays within it", all(rows[t][f] > CEILING for t in TAUGRID for f in ("clayton", "gumbel")))
    expect("bad inputs are refused", all(_raises(lambda c=c: c()) for c in (lambda: independent([1.5]), lambda: copula(two, "clayton", 0.995), lambda: allocate([1, 0], "independent"), lambda: equal_budget(0, "independent"), lambda: copula(two, "frank", 0.5))))
    print("N | additive | independent | clayton tau 0.5 | gumbel tau 0.5 | independent warn at 0.25 | additive warn at 0.25")
    budgets = {}
    for n in range(2, 9):
        budgets[n] = (equal_budget(n, "additive"), equal_budget(n, "independent"), equal_budget(n, "clayton", tau=0.5), equal_budget(n, "gumbel", tau=0.5),
                      equal_budget(n, "independent", CEILING - MARGIN), equal_budget(n, "additive", CEILING - MARGIN))
        print(f"{n} | " + " | ".join(f"{b:.4f}" for b in budgets[n]))
    expect("two corridors give 0.15 additive and 0.1633 independent", abs(budgets[2][0] - 0.15) < 1e-12 and abs(budgets[2][1] - 0.16334) < 1e-4)
    expect("each budget is below the ceiling and does not rise when a corridor is added", all(all(budgets[n + 1][i] <= budgets[n][i] + 1e-12 for i in range(6)) for n in range(2, 8)) and all(b <= CEILING for row in budgets.values() for b in row))
    expect("each equal budget reproduces the ceiling under its own model", all(abs(pany(m, [budgets[n][i]] * n, 0.5) - CEILING) < 1e-9 for n in range(2, 9) for i, m in enumerate(("additive", "independent", "clayton", "gumbel"))))
    expect("a copula budget lies between the independent and comonotone budgets", all(budgets[n][1] <= budgets[n][2] <= CEILING and budgets[n][1] <= budgets[n][3] <= CEILING for n in range(2, 9)))
    weighted = allocate([1.0, 2.0, 3.0], "independent")
    expect("a weighted allocation keeps the ratios and meets the ceiling", abs(weighted[1] / weighted[0] - 2) < 1e-9 and abs(independent(weighted) - CEILING) < 1e-9)
    expect("equal weights give the equal budget", abs(allocate([1.0] * 4, "clayton", tau=0.5)[0] - budgets[4][2]) < 1e-9)
    errors = []
    for n in range(2, 9):
        se = 4 * math.sqrt(CEILING * (1 - CEILING) / trials) + 1e-4
        errors.append(abs(simulate([budgets[n][1]] * n, "independent", 0.0, trials, 20261213 + n) - CEILING) <= se)
        if n in (2, 4, 8):
            errors.append(abs(simulate([budgets[n][2]] * n, "clayton", 0.5, trials, 20261213 + n) - CEILING) <= se)
    expect(f"simulation matches the ceiling at the independent and clayton budgets ({trials} trials each)", all(errors), f"{len(errors)} runs")
    check = [0.2, 0.2, 0.2]
    expect("simulation matches the clayton formula for three corridors", abs(simulate(check, "clayton", 0.5, trials, 7) - copula(check, "clayton", 0.5)) <= 4 * 0.5 / math.sqrt(trials))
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
    parser = argparse.ArgumentParser(description="Advisory risk composition and budget check.")
    parser.add_argument("--trials", type=int, default=300000)
    args = parser.parse_args(argv)
    if not 1000 <= args.trials <= 5000000:
        print("trials must be 1000 to 5000000", file=sys.stderr)
        return 2
    return run(args.trials)


if __name__ == "__main__":
    sys.exit(main())
