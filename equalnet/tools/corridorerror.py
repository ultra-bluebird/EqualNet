"""Propagation of sensor error and calibration bias into a residual and an accept or reject decision.

Placeholder residual for one plane: r = |x - c| / w, where x is the measured value, c the corridor centre
and w its half-width, so r <= 1 is inside the corridor and a smaller r is better. The accept rule is
r_measured <= 1 - g, where g >= 0 is a guard band. The plane definition is a stand-in, not a project
specification. All numbers are synthetic.

Usage: python corridorerror.py [--only analytic bias planes validation]
Exit codes: 0 all checks passed, 1 a check failed, 2 the input data was malformed.
"""
import argparse
import math
import sys
from typing import Optional

import numpy as np


class DataError(ValueError):
    """Raised when input data is malformed."""


def phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def pacceptplane(r: float, sigma: float, guard: float, bias_sd: float = 0.0, n: int = 1) -> float:
    """Probability that a plane whose true normalized offset is r passes the accept rule.

    The error has a noise part that averages down over n readings and a calibration bias that does not.
    """
    if r < 0 or sigma <= 0 and bias_sd <= 0 or sigma < 0 or bias_sd < 0 or not (0.0 <= guard < 1.0) or n < 1:
        raise DataError("need r >= 0, a positive total error, 0 <= guard < 1 and n >= 1")
    s = math.sqrt(sigma * sigma / n + bias_sd * bias_sd)
    limit = 1.0 - guard
    return phi((limit - r) / s) - phi((-limit - r) / s)


def simulate(r: float, sigma: float, guard: float, bias_sd: float, n: int, runs: int, seed: int) -> tuple:
    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0, sigma / math.sqrt(n), size=runs)
    bias = rng.normal(0.0, bias_sd, size=runs)
    measured = np.abs(r + noise + bias)
    p = float(np.mean(measured <= 1.0 - guard))
    return p, math.sqrt(max(p * (1 - p), 1e-12) / runs)


def runanalytic() -> list:
    results = []
    cases = [(0.9, 0.1, 0.0), (1.1, 0.1, 0.0), (1.1, 0.1, 0.1), (0.5, 0.2, 0.05)]
    worst = 0.0
    for r, sigma, g in cases:
        mc, se = simulate(r, sigma, g, 0.0, 1, 400000, 7)
        worst = max(worst, abs(mc - pacceptplane(r, sigma, g)) / se)
    results.append(("simulated acceptance matches the closed form within four standard errors", worst < 4.0, {"worst z": round(worst, 2)}))
    floor = float(np.mean(np.abs(np.random.default_rng(3).normal(0.0, 0.1, 400000))))
    results.append(("a true residual of zero is measured as about 0.8 sigma on average, so measured r has a noise floor", abs(floor - 0.1 * math.sqrt(2 / math.pi)) < 0.001, round(floor, 4)))
    table = {}
    for sigma in (0.05, 0.1, 0.2):
        for g in (0.0, 0.05, 0.1):
            table[f"sigma{sigma}guard{g}"] = {"false accept at r=1.1": round(pacceptplane(1.1, sigma, g), 4), "false reject at r=0.9": round(1 - pacceptplane(0.9, sigma, g), 4)}
    results.append(("trade-off between false accepts and false rejects", True, table))
    mono = all(pacceptplane(1.1, s, g2) <= pacceptplane(1.1, s, g1) and pacceptplane(0.9, s, g2) <= pacceptplane(0.9, s, g1)
               for s in (0.05, 0.1, 0.2) for g1, g2 in ((0.0, 0.05), (0.05, 0.1)))
    results.append(("a larger guard band lowers both acceptance of violations and acceptance of compliant planes", mono, None))
    return results


def runbias() -> list:
    results = []
    sigma, bias_sd, guard = 0.1, 0.1, 0.0
    ps = {n: pacceptplane(1.1, sigma, guard, bias_sd, n) for n in (1, 4, 16, 64)}
    floor = phi((1.0 - 1.1) / bias_sd)
    results.append(("averaging more readings levels off at the calibration bias floor", abs(ps[64] - floor) < 0.01 and ps[1] > ps[4] > ps[16] > ps[64], {"floor": round(floor, 4), **{n: round(v, 4) for n, v in ps.items()}}))
    noise_only = pacceptplane(1.1, sigma, guard, 0.0, 64)
    results.append(("without bias the same averaging drives false accepts toward zero", noise_only < 0.001, round(noise_only, 6)))
    mc, se = simulate(1.1, sigma, guard, bias_sd, 16, 400000, 9)
    results.append(("the simulation with bias matches the closed form", abs(mc - ps[16]) < 4 * se, {"simulated": round(mc, 4), "closed form": round(ps[16], 4)}))
    return results


def runplanes() -> list:
    results = []
    sigma, guard = 0.1, 0.0
    per = pacceptplane(0.9, sigma, guard)
    rej = {k: 1 - per ** k for k in (1, 3, 5, 10)}
    results.append(("with every plane required to pass, false rejects of a compliant system grow with the plane count", rej[1] < rej[3] < rej[5] < rej[10], {k: round(v, 3) for k, v in rej.items()}))
    rng = np.random.default_rng(13)
    r = np.full((200000, 5), 0.9)
    meas = np.abs(r + rng.normal(0.0, sigma, size=r.shape))
    mc = float(np.mean(np.any(meas > 1.0 - guard, axis=1)))
    results.append(("the five-plane false reject rate matches the product formula", abs(mc - rej[5]) < 0.005, {"simulated": round(mc, 4), "formula": round(rej[5], 4)}))
    return results


def runvalidation() -> list:
    results = []
    cases = {
        "negative offset": lambda: pacceptplane(-0.1, 0.1, 0.0),
        "zero error": lambda: pacceptplane(1.0, 0.0, 0.0, 0.0),
        "guard of one": lambda: pacceptplane(1.0, 0.1, 1.0),
        "zero readings": lambda: pacceptplane(1.0, 0.1, 0.0, 0.0, 0),
        "negative bias": lambda: pacceptplane(1.0, 0.1, 0.0, -0.1),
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
    parser = argparse.ArgumentParser(description="Sensor error propagation into residuals and decisions.")
    parser.add_argument("--only", nargs="+", choices=("analytic", "bias", "planes", "validation"))
    args = parser.parse_args(argv)
    wanted = set(args.only or ("analytic", "bias", "planes", "validation"))
    table = {"analytic": runanalytic, "bias": runbias, "planes": runplanes, "validation": runvalidation}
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
