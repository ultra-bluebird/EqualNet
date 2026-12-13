"""Checks for the essential lifeform registry, honeybee hazard records, and plankton size spectra.

Usage: python essentialecology.py ROOT [--only registry hazards spectra]
Exit codes: 0 all checks passed, 1 a check failed, 2 the input data was malformed.
"""
import argparse
import copy
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Optional

import yaml
from jsonschema import Draft202012Validator

BLOCKEDKEYS = {"value", "usefulness", "worth", "importance", "rank", "score", "priority", "order", "position", "servicevalue"}
BLOCKEDWORDS = re.compile(r"\b(valuable|worth|useful|usefulness|economic value|service value|important to humans|benefit to humans)\b", re.I)


class DataError(ValueError):
    """Raised when input data is malformed."""


def loadtext(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as err:
        raise DataError(f"cannot read {path}: {err}") from err


def loadyaml(path: Path) -> Any:
    try:
        return yaml.safe_load(loadtext(path))
    except yaml.YAMLError as err:
        raise DataError(f"cannot parse {path}: {err}") from err


def blockedkeys(obj: Any, path: str = "") -> list:
    hits = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if str(key).lower() in BLOCKEDKEYS:
                hits.append(path + "/" + str(key))
            hits.extend(blockedkeys(value, path + "/" + str(key)))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            hits.extend(blockedkeys(value, path + "/" + str(i)))
    return hits


def checkregistry(validator: Draft202012Validator, doc: dict) -> list:
    errs = [e.message for e in validator.iter_errors(doc)]
    if errs:
        return errs
    errs.extend("ranking field " + h for h in blockedkeys(doc))
    ids = [e["taxonid"] for e in doc["entries"]]
    if len(set(ids)) != len(ids):
        errs.append("duplicate taxon")
    for entry in doc["entries"]:
        for role in entry["roles"]:
            if BLOCKEDWORDS.search(role["description"]):
                errs.append(entry["taxonid"] + " role " + role["roleid"] + " uses value language")
    return errs


def lossconsistency(rec: dict) -> Optional[str]:
    if "deadcolonies" in rec:
        computed = rec["deadcolonies"] / rec["totalcolonies"]
        if abs(computed - rec["lossfraction"]) > 0.0005:
            return f"{rec['recordid']} stated {rec['lossfraction']} but counts give {computed:.4f}"
    return None


def tagreport(tag: dict, refs: dict, guideline: float) -> dict:
    out = {"aboveguideline": tag["massmg"] > guideline}
    ref = refs.get(tag["species"])
    if ref is None:
        out["fractionofload"] = None
        out["note"] = "no load reference for this species"
        return out
    computed = tag["massmg"] * tag["tagsperbee"] / ref
    out["fractionofload"] = round(computed, 4)
    stated = tag.get("statedfractionofload")
    if stated is not None and abs(stated - computed) > 0.1:
        out["note"] = f"stated fraction {stated} disagrees with the computed {computed:.4f}"
    return out


def judgeproposal(prop: dict, tags: dict, guideline: float) -> str:
    """Return blocked or needsreview. It never returns approved, since welfare review is a human step."""
    if prop["kind"] == "hivesensor":
        return "needsreview"
    if not prop["alternativesconsidered"]:
        return "blocked"
    tag = tags[prop["tagref"]]
    if tag["massmg"] > guideline and not str(prop.get("justification", "")).strip():
        return "blocked"
    return "needsreview"


def runregistry(validator: Draft202012Validator, doc: dict) -> list:
    results = []
    errs = checkregistry(validator, doc)
    results.append(("registry is well formed and free of ranking language", not errs, errs))
    if errs:
        return results
    def mutated(fn) -> bool:
        copy_ = copy.deepcopy(doc)
        fn(copy_)
        return bool(checkregistry(validator, copy_))
    results.append(("a ranking field is rejected", mutated(lambda d: d["entries"][0].update(rank=1)), None))
    results.append(("value language in a role is rejected", mutated(lambda d: d["entries"][0]["roles"][0].update(description="A very valuable pollination service to people")), None))
    results.append(("a sourced claim without a source is rejected", mutated(lambda d: d["entries"][0]["roles"][1].pop("sourceurl")), None))
    results.append(("changed tension note is rejected", mutated(lambda d: d["entries"][0].update(tensionnote="Roles show worth")), None))
    results.append(("conditional standing is rejected", mutated(lambda d: d["entries"][0].update(standing="conditional")), None))
    return results


def runhazards(doc: dict) -> list:
    results = []
    problems = [p for p in (lossconsistency(r) for r in doc["lossrecords"]) if p]
    results.append(("loss records agree with their own counts", not problems, problems))
    results.append(("loss records carry a comparability warning", any("must not be compared" in n for n in doc["surveynotes"]), None))
    refs = {r["species"]: r["massmg"] for r in doc["loadreferences"]}
    reports = {t["tagid"]: tagreport(t, refs, doc["guidelinemg"]) for t in doc["tags"]}
    results.append(("tag burden report", True, reports))
    results.append(("a stated load fraction that disagrees with the masses is flagged", "disagrees" in reports["pchip"].get("note", ""), reports["pchip"]))
    tags = {t["tagid"]: t for t in doc["tags"]}
    for prop in doc["proposals"]:
        got = judgeproposal(prop, tags, doc["guidelinemg"])
        results.append(("proposal " + prop["proposalid"], got == prop["expect"], got))
    return results


def spectrum(edges: list, counts: list, volumes: list, minparticles: int = 5) -> dict:
    """Fit log10 of normalized biovolume against log10 of the geometric bin midpoint."""
    if not (len(edges) - 1 == len(counts) == len(volumes)):
        raise DataError("edges, counts and volumes must line up")
    xs, ys = [], []
    for i in range(len(counts)):
        lo, hi = edges[i], edges[i + 1]
        if lo <= 0 or hi <= lo or volumes[i] < 0:
            raise DataError("bin edges must be positive and increasing, volumes not negative")
        if counts[i] < minparticles or volumes[i] == 0:
            continue
        xs.append(math.log10(math.sqrt(lo * hi)))
        ys.append(math.log10(volumes[i] / (hi - lo)))
    if len(xs) < 5:
        raise DataError("at least five usable bins are needed")
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    intercept = my - slope * mx
    ss = sum((y - my) ** 2 for y in ys)
    resid = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys))
    return {"slope": slope, "intercept": intercept, "r2": 1.0 if ss == 0 else 1 - resid / ss, "bins": n}


def synthetic(slope: float, nbins: int = 8) -> tuple:
    edges = [1e-6 * 2 ** k for k in range(nbins + 1)]
    volumes = [(math.sqrt(edges[i] * edges[i + 1]) ** slope) * (edges[i + 1] - edges[i]) for i in range(nbins)]
    return edges, [100] * nbins, volumes


def runspectra() -> list:
    results = []
    for target in (-1.0, -1.4):
        edges, counts, volumes = synthetic(target)
        fit = spectrum(edges, counts, volumes)
        results.append((f"synthetic slope {target} is recovered", abs(fit["slope"] - target) < 1e-9 and fit["r2"] > 0.999999, round(fit["slope"], 6)))
    edges, counts, volumes = synthetic(-1.0, 9)
    counts[-1], volumes[-1] = 2, volumes[-1] * 50
    kept = spectrum(edges, counts, volumes)
    dropped_ok = abs(kept["slope"] + 1.0) < 1e-9 and kept["bins"] == 8
    results.append(("a sparse noisy bin is excluded by the particle threshold", dropped_ok, kept["bins"]))
    biased = spectrum(edges, counts, volumes, minparticles=1)
    results.append(("without the threshold the same bin biases the slope", abs(biased["slope"] + 1.0) > 0.05, round(biased["slope"], 4)))
    try:
        spectrum(*synthetic(-1.0, 4))
        rejected = False
    except DataError:
        rejected = True
    results.append(("too few bins rejected", rejected, None))
    return results


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Essential lifeform registry, honeybee hazard, and size spectrum checks.")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--only", nargs="+", choices=("registry", "hazards", "spectra"))
    args = parser.parse_args(argv)
    wanted = set(args.only or ("registry", "hazards", "spectra"))
    root = Path(args.root)
    results = []
    try:
        if "registry" in wanted:
            schema = json.loads(loadtext(root / "schema" / "essentiallifeform.json"))
            Draft202012Validator.check_schema(schema)
            results += [("registry: " + n, ok, d) for n, ok, d in runregistry(Draft202012Validator(schema), loadyaml(root / "examples" / "essentiallifeforms.yaml"))]
        if "hazards" in wanted:
            results += [("hazards: " + n, ok, d) for n, ok, d in runhazards(loadyaml(root / "examples" / "honeybeehazards.yaml"))]
        if "spectra" in wanted:
            results += [("spectra: " + n, ok, d) for n, ok, d in runspectra()]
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
