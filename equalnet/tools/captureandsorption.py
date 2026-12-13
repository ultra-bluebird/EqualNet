"""Langmuir isotherm fitting, flow-capture scaling, and a mucus sourcing gate.

Usage: python captureandsorption.py ROOT [--only isotherm capture sourcing]
Exit codes: 0 all checks passed, 1 a check failed, 2 the input data was malformed.
All numeric data are synthetic or illustrative; no measured isotherm or flume data were available.
"""
import argparse
import math
import sys
from pathlib import Path
from typing import Any, Optional

import numpy as np
import yaml


class DataError(ValueError):
    """Raised when input data is malformed."""


def loadyaml(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as err:
        raise DataError(f"cannot read {path}: {err}") from err


def langmuir(ce: np.ndarray, qmax: float, b: float) -> np.ndarray:
    return qmax * b * ce / (1.0 + b * ce)


def fitlangmuir_core(ce: np.ndarray, q: np.ndarray) -> tuple:
    def best(logs: np.ndarray) -> tuple:
        top = None
        for lb in logs:
            f = 10.0 ** lb * ce / (1.0 + 10.0 ** lb * ce)
            qmax = float(f @ q / (f @ f))
            sse = float(np.sum((q - qmax * f) ** 2))
            if top is None or sse < top[0]:
                top = (sse, qmax, lb)
        return top
    sse, qmax, lb = best(np.linspace(-6.0, 6.0, 2401))
    sse, qmax, lb = best(np.linspace(lb - 0.01, lb + 0.01, 201))
    return qmax, lb, sse


def fitlangmuir(ce: np.ndarray, q: np.ndarray) -> dict:
    """Least squares fit of q = qmax b ce / (1 + b ce). Units of qmax follow q; units of b follow 1/ce.

    The stability check refits without the top third of concentrations. A qmax that moves more than
    20 percent is not a reliable capacity, because the curve has not levelled off in the tested range.
    """
    ce, q = np.asarray(ce, float), np.asarray(q, float)
    if len(ce) != len(q) or len(ce) < 5:
        raise DataError("need at least five paired points")
    if np.any(ce <= 0) or np.any(q < 0):
        raise DataError("need ce > 0 and q >= 0")
    qmax, lb, sse = fitlangmuir_core(ce, q)
    ss = float(np.sum((q - q.mean()) ** 2))
    b = 10.0 ** lb
    keep = max(5, int(len(ce) * 2 / 3))
    order = np.argsort(ce)[:keep]
    ratio = None
    if keep < len(ce):
        ratio = fitlangmuir_core(ce[order], q[order])[0] / qmax
    return {"qmax": qmax, "b": b, "r2": 1.0 if ss == 0 else 1.0 - sse / ss,
            "qmaxratiowithouttop": ratio,
            "stable": bool(ratio is not None and 0.8 <= ratio <= 1.25),
            "atgridedge": bool(abs(abs(lb) - 6.0) < 0.05)}


def runisotherm() -> list:
    results = []
    ce = np.geomspace(0.1, 50.0, 12)
    fit = fitlangmuir(ce, langmuir(ce, 5.0, 0.5))
    results.append(("a noise-free Langmuir curve is recovered and judged stable", abs(fit["qmax"] - 5.0) < 1e-3 and abs(fit["b"] - 0.5) < 1e-3 and fit["stable"], {k: (round(v, 4) if isinstance(v, float) else v) for k, v in fit.items()}))
    qmaxes = []
    for top in (10.0, 100.0, 1000.0):
        c = np.geomspace(0.1, top, 12)
        qmaxes.append(fitlangmuir(c, 2.0 * np.sqrt(c)))
    grow = [round(f["qmax"], 2) for f in qmaxes]
    results.append(("for a non-saturating curve the fitted qmax keeps rising with the tested range", grow[0] < grow[1] < grow[2] and grow[2] > 2.0 * grow[0], grow))
    results.append(("the same curves are flagged as unstable", not any(f["stable"] for f in qmaxes), [round(f["qmaxratiowithouttop"], 3) for f in qmaxes]))
    for name, call in {"too few points": lambda: fitlangmuir([1, 2], [1, 2]), "non-positive ce": lambda: fitlangmuir([0, 1, 2, 3, 4], [1, 2, 3, 4, 5])}.items():
        try:
            call()
            rejected = False
        except DataError:
            rejected = True
        results.append((name + " rejected", rejected, None))
    return results


def capturedistance(q: float, ucap: float) -> float:
    """Distance at which a point sink on a wall draws water at speed ucap, in the units of q over ucap, square-rooted."""
    if q <= 0 or ucap <= 0:
        raise DataError("flow rate and capture speed must be positive")
    return math.sqrt(q / (2.0 * math.pi * ucap))


def speedat(q: float, r: float) -> float:
    if q <= 0 or r <= 0:
        raise DataError("flow rate and distance must be positive")
    return q / (2.0 * math.pi * r * r)


def mincoraldistance(q: float, ucap: float, usafe: float) -> float:
    if usafe <= 0:
        raise DataError("the tolerated speed must be positive")
    return math.sqrt(q / (2.0 * math.pi * usafe))


def runcapture() -> list:
    results = []
    r = capturedistance(1000.0, 1.0)
    results.append(("1 L per second and a 1 cm per second capture speed gives about 12.6 cm", abs(r - 12.615) < 0.01, round(r, 3)))
    results.append(("the speed at the capture distance equals the capture speed", abs(speedat(1000.0, r) - 1.0) < 1e-9, None))
    results.append(("quadrupling the flow rate doubles the capture distance", abs(capturedistance(4000.0, 1.0) / r - 2.0) < 1e-9, None))
    results.append(("a coral tolerating a tenth of the capture speed needs about 40 cm clearance", abs(mincoraldistance(1000.0, 1.0, 0.1) - 39.89) < 0.05, round(mincoraldistance(1000.0, 1.0, 0.1), 2)))
    for name, call in {"zero flow": lambda: capturedistance(0.0, 1.0), "zero tolerated speed": lambda: mincoraldistance(1.0, 1.0, 0.0)}.items():
        try:
            call()
            rejected = False
        except DataError:
            rejected = True
        results.append((name + " rejected", rejected, None))
    return results


def sourcinggate(option: dict) -> str:
    """Return blocked or needsreview. It never approves a sourcing route."""
    if option["animalinvolvement"] in ("live", "captured") and option["welfareevidence"] == "unresolved":
        return "blocked"
    return "needsreview"


def runsourcing(doc: dict) -> list:
    results = []
    gates = {o["optionid"]: sourcinggate(o) for o in doc["options"]}
    results.append(("routes involving animals are blocked while welfare evidence is unresolved", gates["livestimulation"] == "blocked" and gates["netharvest"] == "blocked", gates))
    results.append(("a route with no animals is listed", any(o["animalinvolvement"] == "none" for o in doc["options"]), None))
    results.append(("no route is approved by the gate", "approved" not in gates.values(), None))
    resolved = dict(doc["options"][0], welfareevidence="resolved")
    results.append(("resolved welfare evidence only moves a route to human review", sourcinggate(resolved) == "needsreview", sourcinggate(resolved)))
    return results


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Isotherm, flow capture scaling, and mucus sourcing checks.")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--only", nargs="+", choices=("isotherm", "capture", "sourcing"))
    args = parser.parse_args(argv)
    wanted = set(args.only or ("isotherm", "capture", "sourcing"))
    root = Path(args.root)
    results = []
    try:
        if "isotherm" in wanted:
            results += [("isotherm: " + a, b, c) for a, b, c in runisotherm()]
        if "capture" in wanted:
            results += [("capture: " + a, b, c) for a, b, c in runcapture()]
        if "sourcing" in wanted:
            results += [("sourcing: " + a, b, c) for a, b, c in runsourcing(loadyaml(root / "examples" / "mucussourcing.yaml"))]
    except (DataError, KeyError, TypeError) as err:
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
