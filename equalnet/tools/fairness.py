import copy
import json
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

SOURCES = ("selfreported", "observed", "literature", "proxy")


def checkbeing(item):
    errors = []
    for key in ("burden", "need"):
        rng = item.get(key)
        if not isinstance(rng, dict) or set(rng) != {"low", "high"}:
            errors.append(key + " needs low and high")
        elif not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in rng.values()):
            errors.append(key + " must be numeric")
        elif rng["low"] > rng["high"]:
            errors.append(key + " low exceeds high")
    if errors:
        return errors
    if item["burden"]["low"] < 0:
        errors.append("burden must not be negative")
    if item["need"]["low"] <= 0:
        errors.append("need must be positive")
    if not isinstance(item.get("unit"), str) or not item["unit"]:
        errors.append("unit required")
    if item.get("needsource") not in SOURCES:
        errors.append("needsource must be one of " + ", ".join(SOURCES))
    return errors


def ratiointerval(item):
    return (item["burden"]["low"] / item["need"]["high"], item["burden"]["high"] / item["need"]["low"])


def analyze(beings, floor, threshold):
    if len(beings) < 2:
        raise ValueError("at least two beings are needed")
    units = {b["unit"] for b in beings}
    if len(units) != 1:
        raise ValueError("burden and need must share one unit across beings")
    for b in beings:
        errs = checkbeing(b)
        if errs:
            raise ValueError(b.get("being", "?") + ": " + "; ".join(errs))
    ratios = {b["being"]: ratiointerval(b) for b in beings}
    highs = [hi for _, hi in ratios.values()]
    lows = [lo for lo, _ in ratios.values()]
    dmax = max(highs) - min(lows)
    dmin = max(0.0, max(lows) - min(highs))
    if dmin > threshold:
        disparity = "robustdisparity"
    elif dmax > threshold:
        disparity = "possibledisparity"
    else:
        disparity = "withinthreshold"
    floors = {}
    for name, (lo, hi) in ratios.items():
        floors[name] = "certainbreach" if lo >= floor else ("possiblebreach" if hi >= floor else "clear")
    return {"ratios": ratios, "dmin": dmin, "dmax": dmax, "disparity": disparity, "floors": floors}


def schemacheck(validator, profile):
    return [e.message for e in validator.iter_errors(profile)]


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    schema = json.loads((root / "schema" / "hypotheticalprofile.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    data = yaml.safe_load((root / "examples" / "hypotheticalandfairnesscases.yaml").read_text(encoding="utf-8"))
    problems = 0
    for profile in data["profiles"]:
        errs = schemacheck(validator, profile)
        problems += bool(errs)
        print(("FAIL " if errs else "pass ") + "profile " + profile["entryid"], errs)
    base = data["profiles"][0]
    negatives = []
    assumed = copy.deepcopy(base)
    assumed["capacitystatement"] = "canfeelpain"
    negatives.append(("asserted capacity rejected", assumed))
    nounknowns = copy.deepcopy(base)
    nounknowns["unknowns"] = []
    negatives.append(("empty unknowns rejected", nounknowns))
    nocondition = copy.deepcopy(base)
    del nocondition["baselines"][0]["condition"]
    negatives.append(("baseline without condition rejected", nocondition))
    unequal = copy.deepcopy(base)
    unequal["standing"] = "conditional"
    negatives.append(("non-equal standing rejected", unequal))
    for name, profile in negatives:
        rejected = bool(schemacheck(validator, profile))
        problems += not rejected
        print(("pass " if rejected else "FAIL ") + name)
    results = {}
    for case in data["fairnesscases"]:
        res = analyze(case["beings"], case["floor"], case["threshold"])
        results[case["name"]] = res
        print(case["name"], "dmin", round(res["dmin"], 4), "dmax", round(res["dmax"], 4), res["disparity"], res["floors"])
    expected = [
        ("point values give D 0.2", abs(results["pointvalues"]["dmax"] - 0.2) < 1e-12 and abs(results["pointvalues"]["dmin"] - 0.2) < 1e-12),
        ("ranges overlap so disparity not ruled in", results["uncertainranges"]["dmin"] == 0.0 and abs(results["uncertainranges"]["dmax"] - 0.3) < 1e-12),
        ("equal ratios at the floor give D 0 and certain breach", results["equalbutlethal"]["dmax"] == 0.0 and set(results["equalbutlethal"]["floors"].values()) == {"certainbreach"}),
    ]
    for name, ok in expected:
        problems += not ok
        print(("pass " if ok else "FAIL ") + name)
    bad = {"being": "x", "burden": {"low": 1, "high": 2}, "need": {"low": 0, "high": 1}, "unit": "needunits", "needsource": "observed"}
    rejected = bool(checkbeing(bad))
    problems += not rejected
    print(("pass " if rejected else "FAIL ") + "zero need rejected")
    print("problems", problems)
    sys.exit(1 if problems else 0)


main()
