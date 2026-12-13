"""Counterexample search and comparison of aggregate and per-plane residual rules.

Residual direction: a smaller residual is better. The aggregate rule is V = sum(w_j r_j^2) with
V_next <= V + eps. The per-plane rule is r_next_j^2 <= r_j^2 + eps_j for every plane j.
The ceiling rule is r_j <= B_j at every step. All data are synthetic.

Usage: python planeresiduals.py [--only counterexamples masking drift validation]
Exit codes: 0 all checks passed, 1 a check failed, 2 the input data was malformed.
"""
import argparse
import sys
from typing import Optional

import numpy as np

TOL = 1e-12


class DataError(ValueError):
    """Raised when input data is malformed."""


def check(w, r0, r1, eps) -> tuple:
    w, r0, r1, eps = (np.asarray(a, float) for a in (w, r0, r1, eps))
    if not (w.shape == r0.shape == r1.shape) or w.ndim != 1 or len(w) == 0:
        raise DataError("w, r0 and r1 must be equal-length vectors")
    if np.any(w < 0) or np.any(r0 < 0) or np.any(r1 < 0) or np.any(eps < 0):
        raise DataError("weights, residuals and slack must not be negative")
    return w, r0, r1, eps


def aggregateok(w, r0, r1, eps: float) -> bool:
    w, r0, r1, e = check(w, r0, r1, [eps])
    return bool(np.sum(w * r1 ** 2) <= np.sum(w * r0 ** 2) + e[0] + TOL)


def perplaneok(r0, r1, epsj) -> bool:
    _, r0, r1, e = check(np.ones(len(r0)), r0, r1, epsj)
    return bool(np.all(r1 ** 2 <= r0 ** 2 + e + TOL))


def ceilingok(r1, ceilings) -> bool:
    r1, c = np.asarray(r1, float), np.asarray(ceilings, float)
    if r1.shape != c.shape or np.any(c < 0) or np.any(r1 < 0):
        raise DataError("residuals and ceilings must be equal-length and not negative")
    return bool(np.all(r1 <= c + TOL))


def runcounterexamples() -> list:
    results = []
    w, r0, r1 = [1.0, 1.0], [1.0, 0.1], [0.5, 0.8]
    results.append(("improvement in one plane masks an eightfold rise in another under the aggregate rule", aggregateok(w, r0, r1, 0.0) and not perplaneok(r0, r1, [0.0, 0.0]), {"aggregate": aggregateok(w, r0, r1, 0.0), "per-plane": perplaneok(r0, r1, [0.0, 0.0])}))
    results.append(("a zero-weight plane is unconstrained by the aggregate rule", aggregateok([1.0, 0.0], [0.2, 0.2], [0.1, 5.0], 0.0) and not perplaneok([0.2, 0.2], [0.1, 5.0], [0.0, 0.0]), None))
    exact = aggregateok([1 / 3] * 3, [0.5] * 3, [float(np.sqrt(0.75)), 0.0, 0.0], 0.0)
    results.append(("one plane can jump from 0.5 to about 0.87 while two fall to zero, and the aggregate rule with no slack accepts it", exact and not perplaneok([0.5] * 3, [float(np.sqrt(0.75)), 0.0, 0.0], [0.0] * 3), None))
    rng = np.random.default_rng(3)
    implied = True
    cases = 0
    for _ in range(20000):
        k = int(rng.integers(2, 7))
        wt = rng.random(k) + 0.01
        a = rng.random(k)
        b = rng.random(k)
        ej = rng.random(k) * 0.05
        if perplaneok(a, b, ej):
            cases += 1
            implied &= aggregateok(wt, a, b, float(np.sum(wt * ej)))
    results.append(("any per-plane pass implies the aggregate pass with eps equal to the weighted sum of eps_j", implied and cases > 100, {"per-plane passes tested": cases}))
    return results


def runmasking() -> list:
    results = []
    rng = np.random.default_rng(11)
    summary = {}
    for k in (2, 3, 5):
        n = 200000
        a = rng.random((n, k))
        b = rng.random((n, k))
        w = np.full(k, 1.0 / k)
        eps = 0.01
        agg = np.sum(w * b ** 2, axis=1) <= np.sum(w * a ** 2, axis=1) + eps
        per = np.all(b ** 2 <= a ** 2 + eps, axis=1)
        masked = agg & ~per
        summary[k] = {"aggregate pass": round(float(agg.mean()), 3), "per-plane pass": round(float(per.mean()), 3),
                      "masked harm share of aggregate passes": round(float(masked.sum() / agg.sum()), 3),
                      "per-plane pass but aggregate fail": int((per & ~agg).sum())}
    results.append(("masked harm is common among aggregate passes", all(v["masked harm share of aggregate passes"] > 0.2 for v in summary.values()), summary))
    results.append(("no transition passes per-plane and fails aggregate", all(v["per-plane pass but aggregate fail"] == 0 for v in summary.values()), None))
    return results


def rundrift() -> list:
    results = []
    steps, eps = 100, 0.01
    r = np.array([0.0, 0.0])
    for _ in range(steps):
        nxt = np.array([np.sqrt(r[0] ** 2 + eps), r[1]])
        if not (perplaneok(r, nxt, [eps, eps]) and aggregateok([0.5, 0.5], r, nxt, eps)):
            raise DataError("the constructed ratchet step should pass both stepwise rules")
        r = nxt
    results.append(("a stepwise bound alone lets a plane ratchet upward", abs(r[0] - 1.0) < 1e-9, {"residual after 100 steps": round(float(r[0]), 3)}))
    ceilings = [0.3, 0.3]
    results.append(("a fixed ceiling rejects the state the ratchet reaches", not ceilingok(r, ceilings), None))
    rng = np.random.default_rng(5)
    w = np.full(3, 1.0 / 3)
    start = np.full(3, 0.5)
    bound = float(np.sqrt(np.sum(w * start ** 2) / w[0]))
    cur, peak = start.copy(), 0.0
    for _ in range(4000):
        prop = np.clip(cur + rng.normal(0, 0.05, 3), 0.0, 1.0)
        if aggregateok(w, cur, prop, 0.0):
            cur = prop
            peak = max(peak, float(cur.max()))
    results.append(("under the aggregate rule with no slack a plane can rise above its start but not past sqrt(V0/w)", 0.5 < peak <= bound + 1e-9, {"start": 0.5, "peak": round(peak, 3), "bound": round(bound, 3)}))
    cur, peak = start.copy(), 0.0
    for _ in range(4000):
        prop = np.clip(cur + rng.normal(0, 0.05, 3), 0.0, 1.0)
        if perplaneok(cur, prop, [0.0, 0.0, 0.0]):
            cur = prop
            peak = max(peak, float(cur.max()))
    results.append(("under the per-plane rule with no slack no plane rises above its start", peak <= 0.5 + 1e-9, {"peak": round(peak, 3)}))
    return results


def runvalidation() -> list:
    results = []
    cases = {
        "length mismatch": lambda: aggregateok([1.0], [0.1, 0.2], [0.1, 0.2], 0.0),
        "negative weight": lambda: aggregateok([-1.0], [0.1], [0.1], 0.0),
        "negative slack": lambda: perplaneok([0.1], [0.1], [-0.1]),
        "empty": lambda: aggregateok([], [], [], 0.0),
        "ceiling mismatch": lambda: ceilingok([0.1], [0.1, 0.2]),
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
    parser = argparse.ArgumentParser(description="Aggregate versus per-plane residual rule checks.")
    parser.add_argument("--only", nargs="+", choices=("counterexamples", "masking", "drift", "validation"))
    args = parser.parse_args(argv)
    wanted = set(args.only or ("counterexamples", "masking", "drift", "validation"))
    table = {"counterexamples": runcounterexamples, "masking": runmasking, "drift": rundrift, "validation": runvalidation}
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
