"""Titan-style advisory metrics: descriptive, range-checked, read-only.

It reads one YAML file with a before and an after shard row and, optionally, a supplier SKO row and
code metadata, checks every value against its range, computes descriptive numbers, and asks the Lua
policy in equalnet/policy/titanrules.lua for an advisory posture (allow, hold or deny). It never
rewards, ranks, accepts or acts, writes no files, and opens no network connection. The numbers describe
submitted research and code artifacts, never a being. Missing evidence is shown as unresolved, not as a
number. K, E and R are reported separately and never combined.

Input fields (all ranges are inclusive):
  before, after: shardid (1 to 64 letters, digits, . _ -), vt, kscore_0to1, escore_0to1, rscore_0to1 (0 to 1)
  sko (optional): kscore_0to1, escore_0to1, rscore_0to1 (0 to 1)
  code (optional): ffi_boundary_count (integer 0 to 1000000), guard_coverage_ratio (0 to 1),
                   incidents_linked (integer 0 to 1000000)
Metric direction: K and E higher is more favourable (assumption from the supplied material); R, vt,
rkernelperf, rcodeguard and rresearchtighten higher means more risk. The caps and weights below are
placeholders taken from the supplied code and are printed with every report.

Usage:
  python titanadvisory.py INPUT [--root ROOT]
  python titanadvisory.py --selftest
Exit codes: 0 when a report is printed (any posture), 1 when a self-test fails, 2 for unreadable input
or a usage error.
"""
import argparse
import copy
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

MAXBYTES = 100_000
MAXCOUNT = 1_000_000
FFI_CAP = 50
INCIDENT_CAP = 10
WEIGHT = 0.5
POLICY_TIMEOUT = 20
IDPATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
TOP = ("before", "after", "sko", "code")
UNITTEXT = "a finite number from 0 to 1"


class InputError(ValueError):
    """Raised when the input file cannot be read."""


def isnumber(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def unit(value) -> bool:
    return isnumber(value) and math.isfinite(value) and 0.0 <= value <= 1.0


def count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= MAXCOUNT


def identifier(value) -> bool:
    return isinstance(value, str) and bool(IDPATTERN.match(value))


def clamp01(value: float) -> float:
    return min(1.0, max(0.0, value))


ROWSPEC = {
    "shardid": (identifier, "1 to 64 letters, digits, dot, underscore or hyphen"),
    "vt": (unit, UNITTEXT),
    "kscore_0to1": (unit, UNITTEXT),
    "escore_0to1": (unit, UNITTEXT),
    "rscore_0to1": (unit, UNITTEXT),
}
SKOSPEC = {key: (unit, UNITTEXT) for key in ("kscore_0to1", "escore_0to1", "rscore_0to1")}
CODESPEC = {
    "ffi_boundary_count": (count, "an integer from 0 to 1000000"),
    "guard_coverage_ratio": (unit, UNITTEXT),
    "incidents_linked": (count, "an integer from 0 to 1000000"),
}


def specproblems(name: str, block, spec: dict) -> list:
    if not isinstance(block, dict):
        return [f"{name} must be a mapping"]
    problems = [f"{name} has unknown field {str(key)!r}" for key in block if key not in spec]
    for key, (check, text) in spec.items():
        if key not in block:
            problems.append(f"{name}.{key} is missing")
        elif not check(block[key]):
            problems.append(f"{name}.{key} must be {text}")
    return problems


def validate(doc) -> list:
    if not isinstance(doc, dict):
        return ["input must be a mapping"]
    problems = [f"unknown top-level field {str(key)!r}" for key in doc if key not in TOP]
    problems += specproblems("before", doc.get("before"), ROWSPEC)
    problems += specproblems("after", doc.get("after"), ROWSPEC)
    if doc.get("sko") is not None:
        problems += specproblems("sko", doc["sko"], SKOSPEC)
    if doc.get("code") is not None:
        problems += specproblems("code", doc["code"], CODESPEC)
    return problems


def metrics(doc: dict) -> dict:
    before, after = doc["before"], doc["after"]
    out = {
        "k": after["kscore_0to1"], "e": after["escore_0to1"], "r": after["rscore_0to1"],
        "vt_before": before["vt"], "vt_after": after["vt"],
        "rresearchtighten": clamp01(after["vt"] - before["vt"]),
        "rkernelperf": None, "rcodeguard": None, "sko": None,
    }
    code = doc.get("code")
    if code is not None:
        guard = 1.0 - code["guard_coverage_ratio"]
        ffi = clamp01(code["ffi_boundary_count"] / FFI_CAP)
        incident = clamp01(code["incidents_linked"] / INCIDENT_CAP)
        out["rkernelperf"] = clamp01(WEIGHT * guard + WEIGHT * incident)
        out["rcodeguard"] = clamp01(WEIGHT * ffi + WEIGHT * guard)
    sko = doc.get("sko")
    if sko is not None:
        out["sko"] = (sko["kscore_0to1"], sko["escore_0to1"], sko["rscore_0to1"])
    return out


def yesno(flag: bool) -> str:
    return "yes" if flag else "no"


def factsfor(doc, problems: list) -> dict:
    ok = not problems
    same = ok and doc["before"]["shardid"] == doc["after"]["shardid"]
    return {
        "requestkind": "report",
        "rangesok": yesno(ok),
        "idsmatch": yesno(same),
        "hassko": yesno(ok and doc.get("sko") is not None),
        "hascode": yesno(ok and doc.get("code") is not None),
        "vtrose": yesno(ok and doc["after"]["vt"] > doc["before"]["vt"]),
    }


def runpolicy(root: Path, facts: dict) -> tuple:
    if shutil.which("lua") is None:
        return "hold", ["Lua is not installed, so the policy rules were not evaluated."]
    text = "".join(f"{key}={value}\n" for key, value in facts.items())
    try:
        done = subprocess.run(["lua", "equalnet/lua/titanrun.lua"], cwd=root, input=text, capture_output=True,
                              text=True, timeout=POLICY_TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired) as err:
        return "hold", [f"The policy could not be run: {str(err)[:100]}"]
    decision = None
    reasons = []
    for line in done.stdout.splitlines():
        if line.startswith("decision="):
            decision = line[len("decision="):]
        elif line.startswith("reason="):
            reasons.append(line[len("reason="):])
    if done.returncode != 0 or decision not in ("allow", "hold", "deny"):
        return "hold", ["The policy output could not be read, so the result is held."]
    return decision, reasons


def number(value) -> str:
    return "unresolved" if value is None else f"{value:.4f}"


def render(shardid: str, decision: str, reasons: list, found) -> str:
    lines = [
        "## Titan-style advisory report", "",
        f"Shard: {shardid}",
        f"Posture: {decision}. Advisory only: nothing here is rewarded, ranked, accepted or acted on.", "",
        "Reasons:",
    ]
    lines += [f"- {reason}" for reason in reasons]
    if found is not None:
        sko = found["sko"]
        lines += [
            "", "| Item | Value | Direction |", "|---|---|---|",
            f"| K (after) | {number(found['k'])} | higher is more favourable (assumption) |",
            f"| E (after) | {number(found['e'])} | higher is more favourable (assumption) |",
            f"| R (after) | {number(found['r'])} | higher is more risk |",
            f"| vt before | {number(found['vt_before'])} | higher is more risk |",
            f"| vt after | {number(found['vt_after'])} | higher is more risk |",
            f"| rresearchtighten | {number(found['rresearchtighten'])} | 0 means vt did not rise; higher is more risk |",
            f"| rkernelperf | {number(found['rkernelperf'])} | higher is more risk |",
            f"| rcodeguard | {number(found['rcodeguard'])} | higher is more risk |",
            f"| supplier SKO K, E, R | {'unresolved' if sko is None else ', '.join(f'{v:.4f}' for v in sko)} | as supplied; not scored |",
            "", "Each row stands alone. A better value in one row never offsets a worse value in another.",
            f"Placeholders (assumptions, not calibrated): ffi cap {FFI_CAP}, incident cap {INCIDENT_CAP}, weights {WEIGHT}.",
        ]
    lines += ["", "These numbers describe submitted artifacts, not any being. They establish no consent, legal authority, "
              "ecological validity or psychological continuity."]
    return "\n".join(lines) + "\n"


def analyse(doc, root: Path) -> str:
    problems = validate(doc)
    facts = factsfor(doc, problems)
    decision, reasons = runpolicy(root, facts)
    reasons = reasons + [f"Input problem: {problem}" for problem in problems[:10]]
    ready = not problems and facts["idsmatch"] == "yes" and decision != "deny"
    shardid = doc["after"]["shardid"] if not problems else "unknown"
    return render(shardid, decision, reasons, metrics(doc) if ready else None)


def loaddoc(path: Path):
    try:
        if path.stat().st_size > MAXBYTES:
            raise InputError(f"input is larger than {MAXBYTES} bytes")
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError) as err:
        raise InputError(str(err)[:200]) from err


def gooddoc() -> dict:
    row = {"shardid": "shardone", "vt": 0.90, "kscore_0to1": 0.90, "escore_0to1": 0.90, "rscore_0to1": 0.12}
    return {
        "before": dict(row), "after": {**row, "vt": 0.89},
        "sko": {"kscore_0to1": 0.95, "escore_0to1": 0.92, "rscore_0to1": 0.10},
        "code": {"ffi_boundary_count": 5, "guard_coverage_ratio": 0.9, "incidents_linked": 0},
    }


def mutated(path: tuple, value) -> dict:
    doc = copy.deepcopy(gooddoc())
    node = doc
    for part in path[:-1]:
        node = node[part]
    node[path[-1]] = value
    return doc


def selftest() -> int:
    failed = 0

    def report(name: str, ok: bool, detail: str = "") -> None:
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + name + (" " + detail if detail else ""))

    report("a valid input has no problems", validate(gooddoc()) == [])
    found = metrics(gooddoc())
    report("vt falling gives rresearchtighten 0", found["rresearchtighten"] == 0.0)
    report("rkernelperf matches the worked values", abs(found["rkernelperf"] - 0.05) < 1e-9, str(found["rkernelperf"]))
    report("rcodeguard matches the worked values", abs(found["rcodeguard"] - 0.10) < 1e-9, str(found["rcodeguard"]))
    risen = metrics(mutated(("after", "vt"), 0.95))
    report("vt rising is reported as a positive rresearchtighten", abs(risen["rresearchtighten"] - 0.05) < 1e-9)
    bad = [
        (("after", "vt"), float("nan")), (("after", "vt"), float("inf")), (("after", "vt"), -0.1),
        (("after", "kscore_0to1"), 1.1), (("after", "rscore_0to1"), True), (("before", "vt"), "0.5"),
        (("sko", "escore_0to1"), 2), (("code", "ffi_boundary_count"), 3.5), (("code", "incidents_linked"), -1),
        (("code", "guard_coverage_ratio"), 1.2), (("before", "shardid"), "bad id!"), (("reward",), 1),
    ]
    for path, value in bad:
        report(f"refuses {path[-1]} = {value!r}", bool(validate(mutated(path, value))))
    report("refuses a missing mapping", bool(validate({"before": gooddoc()["before"]})))
    report("refuses a non-mapping input", bool(validate([1, 2])))
    different = mutated(("after", "shardid"), "shardtwo")
    report("different shard ids are flagged", factsfor(different, validate(different))["idsmatch"] == "no")
    absent = gooddoc()
    del absent["sko"]
    report("a missing SKO is unresolved, not a number", metrics(absent)["sko"] is None and factsfor(absent, validate(absent))["hassko"] == "no")

    root = Path(".")
    if shutil.which("lua") is None or not (root / "equalnet/lua/titanrun.lua").exists():
        print("skipped policy cases: Lua or the policy files are not available")
    else:
        full = factsfor(gooddoc(), [])
        cases = [
            ("a complete input is allowed", full, "allow"),
            ("a reward request is denied", {**full, "requestkind": "reward"}, "deny"),
            ("out-of-range input is denied", {**full, "rangesok": "no"}, "deny"),
            ("mismatched shards are denied", {**full, "idsmatch": "no"}, "deny"),
            ("a missing SKO is held", {**full, "hassko": "no"}, "hold"),
            ("missing code metadata is held", {**full, "hascode": "no"}, "hold"),
        ]
        for name, facts, expected in cases:
            decision, _ = runpolicy(root, facts)
            report("policy: " + name, decision == expected, f"got {decision}")
        decision, reasons = runpolicy(root, {**full, "vtrose": "yes"})
        report("policy: a rising vt is flagged", decision == "allow" and any("rose" in r for r in reasons))
    print("problems", failed)
    return 1 if failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Read-only Titan-style advisory metrics.")
    parser.add_argument("input", nargs="?")
    parser.add_argument("--root", default=".")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if not args.input:
        parser.print_usage(sys.stderr)
        return 2
    try:
        doc = loaddoc(Path(args.input))
    except InputError as err:
        print(f"input error: {err}", file=sys.stderr)
        return 2
    print(analyse(doc, Path(args.root)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
