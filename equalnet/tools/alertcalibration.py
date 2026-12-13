"""Checks for jellyfish welfare evidence, entanglement alert calibration, and the drag-deficit model.

Usage: python alertcalibration.py ROOT [--only welfare calibration drag]
Exit codes: 0 all checks passed, 1 a check failed, 2 the input data was malformed.
"""
import argparse
import copy
import math
import statistics
import sys
from pathlib import Path
from typing import Any, Optional

import numpy as np
import yaml

KINDS = ("labstatement", "review", "journal", "surveygap")
POSITIONS = ("absentcns", "presentcns", "neutral")
CLASSES = ("established", "supplied", "assumed", "design")


class DataError(ValueError):
    """Raised when input data is malformed."""


def loadyaml(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as err:
        raise DataError(f"cannot read {path}: {err}") from err


def wilsonupper(correct: int, total: int, z: float = 1.96) -> float:
    if total <= 0 or correct < 0 or correct > total:
        raise DataError("invalid counts")
    p = correct / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return centre + half


def checkwelfare(doc: dict) -> list:
    errs = []
    seen = set()
    for rec in doc["records"]:
        if rec["genus"] in seen:
            errs.append("duplicate genus " + rec["genus"])
        seen.add(rec["genus"])
        for st in rec["statements"]:
            if st["sourcekind"] not in KINDS or st["position"] not in POSITIONS or st["claimclass"] not in CLASSES:
                errs.append(rec["genus"] + " has an unknown source kind, position, or claim class")
            if st["sourcekind"] in ("review", "journal") and not str(st.get("sourceurl") or "").startswith("https://"):
                errs.append(rec["genus"] + " a published source needs an https address")
            if st["claimsabsence"] and st["claimclass"] == "established":
                errs.append(rec["genus"] + " an absence claim cannot be established without physiology evidence")
            if st["sourcekind"] == "surveygap" and st["claimclass"] in ("established", "supplied"):
                errs.append(rec["genus"] + " a survey gap is not evidence")
    return errs


def welfaregate(rec: dict) -> dict:
    """The gate never returns a clearance. Evidence here cannot show that no welfare concern exists."""
    positions = {s["position"] for s in rec["statements"]}
    return {
        "gate": "unresolved",
        "sourcesconflict": {"absentcns", "presentcns"} <= positions,
        "needssource": [s["text"][:60] for s in rec["statements"] if s["sourcekind"] == "labstatement" and not s.get("sourceurl")],
        "sourcekinds": sorted({s["sourcekind"] for s in rec["statements"]}),
    }


def runwelfare(doc: dict) -> list:
    results = []
    errs = checkwelfare(doc)
    results.append(("welfare records are well formed", not errs, errs))
    gates = {r["genus"]: welfaregate(r) for r in doc["records"]}
    results.append(("every genus stays unresolved", all(g["gate"] == "unresolved" for g in gates.values()), {k: v["gate"] for k, v in gates.items()}))
    results.append(("conflicting Aurelia sources are flagged, not resolved", gates["aurelia"]["sourcesconflict"] and gates["aurelia"]["needssource"] != [], gates["aurelia"]))
    results.append(("genera with no source found are listed as gaps", all(gates[g]["sourcekinds"] == ["surveygap"] for g in ("chrysaora", "mastigias")), None))
    bad = copy.deepcopy(doc)
    bad["records"][0]["statements"][0]["claimclass"] = "established"
    results.append(("an established absence claim is rejected", bool(checkwelfare(bad)), None))
    gap = copy.deepcopy(doc)
    gap["records"][2]["statements"][0]["claimclass"] = "supplied"
    results.append(("a survey gap presented as evidence is rejected", bool(checkwelfare(gap)), None))
    return results


def firstalert(deficits: np.ndarray, k: float, h: float, start: int = 0) -> Optional[int]:
    s = 0.0
    for i in range(start, len(deficits)):
        s = max(0.0, s + float(deficits[i]) - k)
        if s > h:
            return i
    return None


def simulate(nruns: int, length: int, onset: int, shift: float, sigma: float, seed: int) -> tuple:
    rng = np.random.default_rng(seed)
    base = rng.normal(0.0, sigma, size=(nruns, length))
    event = rng.normal(0.0, sigma, size=(nruns, length))
    event[:, onset:] += shift
    return base, event


def calibrate(base: np.ndarray, event: np.ndarray, onset: int, window: int, k: float, h: float) -> dict:
    length = base.shape[1]
    falsealarms = sum(firstalert(row, k, h) is not None for row in base)
    pfalse = falsealarms / len(base)
    detected, delays, early = 0, [], 0
    for row in event:
        hit = firstalert(row, k, h)
        if hit is None:
            continue
        if hit < onset:
            early += 1
        elif hit <= onset + window:
            detected += 1
            delays.append(hit - onset)
    rate = 0.0 if pfalse == 0 else (-math.log(1 - pfalse) / length * 1000 if pfalse < 1 else float("inf"))
    return {"pfalse": pfalse, "pfalseupper": wilsonupper(falsealarms, len(base)), "falserate1000": rate, "pdetect": detected / len(event), "mediandelay": statistics.median(delays) if delays else None, "early": early}


def runcalibration() -> list:
    results = []
    onset, window, length, shift, sigma = 500, 300, 2000, 0.2, 0.1
    base, event = simulate(200, length, onset, shift, sigma, seed=11)
    table = {}
    for k in (0.05, 0.10, 0.15):
        for h in (0.5, 1.0, 2.0, 3.0):
            table[(k, h)] = calibrate(base, event, onset, window, k, h)
    mono = True
    for k in (0.05, 0.10, 0.15):
        for a, b in ((0.5, 1.0), (1.0, 2.0), (2.0, 3.0)):
            mono &= table[(k, b)]["pfalse"] <= table[(k, a)]["pfalse"]
    results.append(("a higher threshold never raises the false alarm probability", mono, None))
    early = {f"k{k}h{h}": v["early"] for (k, h), v in table.items() if v["early"] > 0}
    results.append(("detection counts only runs with no earlier false alarm, so it can rise with the threshold", table[(0.05, 1.0)]["pdetect"] > table[(0.05, 0.5)]["pdetect"], early))
    kk, hh = 0.10, 1.0
    approx = hh / (shift - kk)
    got = table[(kk, hh)]["mediandelay"]
    results.append(("median delay is near the first-order estimate h over drift", got is not None and 0.6 * approx <= got <= 2.0 * approx, {"estimate": round(approx, 1), "simulated": got}))
    results.append(("a larger slack lowers false alarms at the same threshold", table[(0.15, 1.0)]["pfalse"] <= table[(0.05, 1.0)]["pfalse"], None))
    candidates = sorted(key for key, v in table.items() if v["pfalseupper"] <= 0.05 and v["pdetect"] >= 0.9)
    results.append(("operating points meeting placeholder targets are listed, not chosen", True, candidates))
    results.append(("calibration table", True, {f"k{k}h{h}": {kk2: (round(vv, 3) if isinstance(vv, float) else vv) for kk2, vv in v.items()} for (k, h), v in table.items()}))
    return results


def impliedphi(d: float, n: float = 2.0, tau: float = 1.0) -> float:
    if not (0.0 <= d < 1.0) or n <= 0 or tau <= 0:
        raise DataError("need 0 <= d < 1, n > 0, tau > 0")
    return tau * (1.0 - d) ** (-n) - 1.0


def fitexponent(pairs: list) -> float:
    xs, ys = [], []
    for d, phi in pairs:
        if not (0.0 < d < 1.0) or phi <= -1.0:
            raise DataError("each pair needs 0 < d < 1 and phi > -1")
        xs.append(-math.log(1.0 - d))
        ys.append(math.log(1.0 + phi))
    if len(xs) < 3:
        raise DataError("at least three pairs are needed")
    return sum(x * y for x, y in zip(xs, ys)) / sum(x * x for x in xs)


def runthedrag() -> list:
    results = []
    expected = {0.1: 0.2346, 0.2: 0.5625, 0.3: 1.0408}
    results.append(("the model reproduces the earlier table", all(abs(impliedphi(d) - v) < 5e-4 for d, v in expected.items()), {d: round(impliedphi(d), 4) for d in expected}))
    sens = {f"n{n}tau{t}": round(impliedphi(0.2, n, t), 4) for n in (1.0, 1.5, 2.0) for t in (1.0, 0.9)}
    results.append(("sensitivity at a deficit of 0.2", sens["n1.0tau1.0"] < sens["n1.5tau1.0"] < sens["n2.0tau1.0"] and sens["n2.0tau0.9"] < sens["n2.0tau1.0"], sens))
    for truth in (2.0, 1.6):
        pairs = [(d, impliedphi(d, truth)) for d in (0.05, 0.1, 0.2, 0.3)]
        results.append((f"exponent {truth} is recovered from consistent data", abs(fitexponent(pairs) - truth) < 1e-9, round(fitexponent(pairs), 6)))
    noisy = [(0.1, 0.2346 * 1.05), (0.2, 0.5625 * 0.95), (0.3, 1.0408 * 1.02), (0.15, 0.3817)]
    fit = fitexponent(noisy)
    results.append(("a fit from slightly noisy pairs stays close to 2", 1.8 < fit < 2.2, round(fit, 3)))
    for bad in (lambda: impliedphi(1.0), lambda: fitexponent([(0.1, 0.2)])):
        try:
            bad()
            rejected = False
        except DataError:
            rejected = True
        results.append(("invalid input rejected", rejected, None))
    return results


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Jellyfish welfare evidence, entanglement alert calibration, and drag model checks.")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--only", nargs="+", choices=("welfare", "calibration", "drag"))
    args = parser.parse_args(argv)
    wanted = set(args.only or ("welfare", "calibration", "drag"))
    root = Path(args.root)
    results = []
    try:
        if "welfare" in wanted:
            results += [("welfare: " + n, ok, d) for n, ok, d in runwelfare(loadyaml(root / "examples" / "jellyfishwelfare.yaml"))]
        if "calibration" in wanted:
            results += [("calibration: " + n, ok, d) for n, ok, d in runcalibration()]
        if "drag" in wanted:
            results += [("drag: " + n, ok, d) for n, ok, d in runthedrag()]
    except (DataError, KeyError, TypeError) as err:
        print(f"data error: {err}", file=sys.stderr)
        return 2
    problems = 0
    for name, ok, detail in results:
        problems += not ok
        shown = "" if detail in (None, [], {}) else " " + str(detail)
        print(("pass " if ok else "FAIL ") + name + shown)
    print("problems", problems)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
