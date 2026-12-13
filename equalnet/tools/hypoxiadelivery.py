"""Checks for the hypoxia trigger, the oxygen refuge fraction, and dilution-limited probiotic delivery.

Usage: python hypoxiadelivery.py ROOT [--only trigger refuge delivery]
Exit codes: 0 all checks passed, 1 a check failed, 2 the input data was malformed.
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


def binomtail(n: int, p: float, k: int) -> float:
    if n < 1 or not (0.0 <= p <= 1.0) or not (0 <= k <= n):
        raise DataError("need n >= 1, 0 <= p <= 1, 0 <= k <= n")
    return 1.0 - sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k))


def clustertrigger(pos: np.ndarray, layer: np.ndarray, det: np.ndarray, k: int, r: float, samelayer: bool = True) -> bool:
    idx = np.flatnonzero(det)
    if len(idx) < k:
        return False
    points, layers = pos[idx], layer[idx]
    dist = np.sqrt(((points[:, None, :] - points[None, :, :]) ** 2).sum(axis=2))
    near = dist <= r
    if samelayer:
        near = near & (layers[:, None] == layers[None, :])
    return bool((near.sum(axis=1) >= k).any())


def simulate(n: int, p: float, k: int, r: float, layers: int, trials: int, seed: int, pocket: Optional[tuple] = None, q: float = 0.8, samelayer: bool = True) -> tuple:
    """Return the trigger rate and its standard error. A pocket is (x, y, radius, layer index)."""
    rng = np.random.default_rng(seed)
    pos = rng.random((trials, n, 2))
    layer = rng.integers(0, layers, size=(trials, n))
    prob = np.full((trials, n), p)
    if pocket is not None:
        cx, cy, rad, lay = pocket
        inside = (((pos[:, :, 0] - cx) ** 2 + (pos[:, :, 1] - cy) ** 2) <= rad ** 2) & (layer == lay)
        prob = np.where(inside, q, p)
    det = rng.random((trials, n)) < prob
    hits = sum(clustertrigger(pos[t], layer[t], det[t], k, r, samelayer) for t in range(trials))
    rate = hits / trials
    return rate, math.sqrt(max(rate * (1 - rate), 1e-12) / trials)


def runtrigger() -> list:
    results = []
    a, b = binomtail(40, 0.05, 3), binomtail(10, 0.05, 3)
    results.append(("analytic values match the earlier figures", abs(a - 0.323) < 0.003 and abs(b - 0.0115) < 0.0005, {"3 of 40": round(a, 4), "3 of 10": round(b, 4)}))
    rate, se = simulate(40, 0.05, 3, r=2.0, layers=3, trials=20000, seed=5, samelayer=False)
    results.append(("with no spatial limit the simulation matches the binomial", abs(rate - a) < 4 * se, {"simulated": round(rate, 4), "se": round(se, 4)}))
    coh, cse = simulate(40, 0.05, 3, r=0.25, layers=3, trials=20000, seed=6)
    results.append(("a same-layer neighbourhood rule lowers false triggers", coh + 4 * cse < a, {"coherent": round(coh, 4), "global": round(a, 4)}))
    pocket = (0.5, 0.5, 0.3, 1)
    pg, pgse = simulate(40, 0.05, 3, r=2.0, layers=3, trials=5000, seed=7, pocket=pocket, samelayer=False)
    pc, pcse = simulate(40, 0.05, 3, r=0.25, layers=3, trials=5000, seed=7, pocket=pocket)
    results.append(("on the same sensor layout the coherent rule trades power for fewer false triggers", pc < pg, {"global power": round(pg, 3), "coherent power": round(pc, 3)}))
    for bad in (lambda: binomtail(0, 0.05, 1), lambda: binomtail(10, 1.5, 1)):
        try:
            bad()
            rejected = False
        except DataError:
            rejected = True
        results.append(("invalid input rejected", rejected, None))
    return results


def refugefraction(o2: list, volume: list, theta: float) -> float:
    if len(o2) != len(volume) or not o2:
        raise DataError("o2 and volume must be the same non-empty length")
    if any(v < 0 for v in volume) or sum(volume) <= 0 or theta < 0:
        raise DataError("volumes must be non-negative with a positive total, and theta not negative")
    return sum(v for x, v in zip(o2, volume) if x >= theta) / sum(volume)


def runrefuge(doc: dict) -> list:
    results = []
    o2 = [layer["o2"] for layer in doc["profile"]]
    vol = [layer["volume"] for layer in doc["profile"]]
    table = {}
    for t in doc["thresholds"]:
        low, high = t["mean"] - t["se"], t["mean"] + t["se"]
        table[t["thresholdid"]] = {"theta": t["mean"], "refuge": refugefraction(o2, vol, t["mean"]),
                                    "lower": refugefraction(o2, vol, high), "upper": refugefraction(o2, vol, low)}
    conventional = refugefraction(o2, vol, doc["conventionalthreshold"])
    results.append(("refuge fractions by threshold", True, {k: (round(v["lower"], 2), round(v["refuge"], 2), round(v["upper"], 2)) for k, v in table.items()}))
    results.append(("the conventional 2 mg per litre line gives 0.8 on the synthetic profile", abs(conventional - 0.8) < 1e-12, conventional))
    results.append(("a fish sublethal threshold gives a smaller refuge than the conventional line", table["fishsublethal"]["refuge"] < conventional, round(table["fishsublethal"]["refuge"], 2)))
    results.append(("each interval brackets its point value", all(v["lower"] <= v["refuge"] <= v["upper"] for v in table.values()), None))
    results.append(("data gaps for other taxa are stated", len(doc["gaps"]) >= 2, doc["gaps"]))
    try:
        refugefraction([1.0], [1.0, 2.0], 2.0)
        rejected = False
    except DataError:
        rejected = True
    results.append(("mismatched profile rejected", rejected, None))
    return results


def cells(volumeml: float, conc: float) -> float:
    if volumeml < 0 or conc < 0:
        raise DataError("volume and concentration must not be negative")
    return volumeml * conc


def finalconc(totalcells: float, volumeml: float) -> float:
    if volumeml <= 0:
        raise DataError("volume must be positive")
    return totalcells / volumeml


def rundelivery(doc: dict) -> list:
    results = []
    pay = doc["payload"]
    carried = cells(pay["volumeml"], pay["conc"])
    openwater = finalconc(carried, doc["envelopes"][0]["volumeml"])
    results.append(("5 mL at 1e8 per mL in one cubic metre gives about 500 per mL", abs(openwater - 500.0) < 1e-6, openwater))
    target = doc["targets"][0]["conc"]
    reach = {e["envelopeid"]: finalconc(carried, e["volumeml"]) for e in doc["envelopes"]}
    results.append(("concentration reached in each envelope", True, {k: f"{v:.3g}" for k, v in reach.items()}))
    maxvol = carried / target
    results.append(("largest volume the payload can bring to the bag target", abs(maxvol - 50.0) < 1e-9, maxvol))
    results.append(("only the near-colony envelope reaches the target", reach["nearcolony"] >= target and reach["bag"] < target and reach["openwater"] < target, None))
    ratios = {}
    for reg in doc["regimens"]:
        if reg["setting"] != "field":
            continue
        dosecells = cells(reg["doseml"], reg["conc"])
        total = reg["doseml"] * reg["dosesperweek"] * reg["weeks"]
        ratios[reg["regimenid"]] = {"payloadshareofonedose": carried / dosecells, "totalvolumeml": total,
                                     "payloadvolumecapml": pay["maxpayloadgrams"] / pay["densitygpermlassumed"],
                                     "capshareoftotalvolume": (pay["maxpayloadgrams"] / pay["densitygpermlassumed"]) / total}
    ok = abs(ratios["fieldsyringe"]["totalvolumeml"] - 1170.0) < 1e-9 and abs(ratios["fieldsyringe"]["payloadshareofonedose"] - 5 / 30) < 1e-9
    results.append(("one payload is a fraction of a single published dose, and the regimen needs many doses", ok, {k: {a: round(b, 4) for a, b in v.items()} for k, v in ratios.items()}))
    try:
        finalconc(1.0, 0.0)
        rejected = False
    except DataError:
        rejected = True
    results.append(("zero volume rejected", rejected, None))
    return results


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Hypoxia trigger, oxygen refuge fraction, and probiotic delivery checks.")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--only", nargs="+", choices=("trigger", "refuge", "delivery"))
    args = parser.parse_args(argv)
    wanted = set(args.only or ("trigger", "refuge", "delivery"))
    root = Path(args.root)
    results = []
    try:
        if "trigger" in wanted:
            results += [("trigger: " + n, ok, d) for n, ok, d in runtrigger()]
        if "refuge" in wanted:
            results += [("refuge: " + n, ok, d) for n, ok, d in runrefuge(loadyaml(root / "examples" / "oxygenthresholds.yaml"))]
        if "delivery" in wanted:
            results += [("delivery: " + n, ok, d) for n, ok, d in rundelivery(loadyaml(root / "examples" / "probioticdelivery.yaml"))]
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
