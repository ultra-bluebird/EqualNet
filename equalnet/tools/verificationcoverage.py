"""Advisory verification-coverage matrix: which invariants have independent checks, and a name-collision lint.

Design proposal. The project's real coverage document was not available, so this ships no data about it. It reads a
matrix the host supplies and reports, per invariant, whether two independent checks exist under a chosen policy.
Every check has a kind (formal, property, runtime or compile), a tool, a target (the code under test), an oracle
(the source of the expected behaviour) and a name.
Policies, from loosest to strictest. lenient: two checks are independent when their kinds differ. standard: the
kinds, tools and names all differ. strict: standard, plus different oracles, and a check whose name is used under
more than one invariant is shared and counts for none of them. An invariant that the host marks as not listed has the
state unknown, which is different from none: nothing is known about it.
Name lint. Two check names that are equal once case, underscores and hyphens are removed, or that differ by one
character after that, are reported as collisions, because one can silently stand in for the other.
Direction. More invariants with an independent pair means more coverage. Counts under a looser policy never replace
counts under a stricter one.

Usage:
  python verificationcoverage.py [--matrix PATH] [--policy lenient|standard|strict] [--selftest]
Exit codes: 0 success, 1 a self-test failed, 2 a usage or input error.
"""
import argparse
import re
import sys
from itertools import combinations
from pathlib import Path

import yaml

KINDS = ("formal", "property", "runtime", "compile")
POLICIES = ("lenient", "standard", "strict")
MAXBYTES = 500_000


def normalize(name: str) -> str:
    return re.sub(r"[_\-\s]", "", name).lower()


def distance(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def lint_names(names) -> list:
    unique = sorted(set(names))
    found = []
    for a, b in combinations(unique, 2):
        na, nb = normalize(a), normalize(b)
        if na == nb:
            found.append((a, b, "identical once case and underscores are removed"))
        elif min(len(na), len(nb)) >= 8 and distance(na, nb) == 1:
            found.append((a, b, "differ by one character"))
    return found


def validate(matrix) -> list:
    if not isinstance(matrix, dict) or not isinstance(matrix.get("invariants"), list) or not matrix["invariants"]:
        raise ValueError("the matrix needs a non-empty invariants list")
    seen = set()
    for inv in matrix["invariants"]:
        if not isinstance(inv, dict) or not isinstance(inv.get("name"), str) or not inv["name"] or inv["name"] in seen:
            raise ValueError("every invariant needs a unique name")
        seen.add(inv["name"])
        if not isinstance(inv.get("listed"), bool) or not isinstance(inv.get("checks", []), list):
            raise ValueError(f"{inv['name']}: listed must be true or false and checks a list")
        for check in inv.get("checks", []):
            if not isinstance(check, dict) or check.get("kind") not in KINDS or not all(isinstance(check.get(k), str) and check[k] for k in ("name", "tool", "target", "oracle")):
                raise ValueError(f"{inv['name']}: every check needs a name, tool, target, oracle and a kind in {KINDS}")
    return matrix["invariants"]


def sharedchecks(invariants) -> set:
    owners = {}
    for inv in invariants:
        for check in inv.get("checks", []):
            owners.setdefault(check["name"], set()).add(inv["name"])
    return {name for name, who in owners.items() if len(who) > 1}


def independent(a: dict, b: dict, policy: str) -> bool:
    if a["kind"] == b["kind"]:
        return False
    if policy == "lenient":
        return True
    if a["tool"] == b["tool"] or a["name"] == b["name"]:
        return False
    return policy == "standard" or a["oracle"] != b["oracle"]


def state(inv: dict, policy: str, shared: set) -> str:
    if not inv["listed"] and not inv.get("checks"):
        return "unknown"
    checks = [c for c in inv.get("checks", []) if not (policy == "strict" and c["name"] in shared)]
    if not checks:
        return "none"
    if len(checks) == 1:
        return "single"
    return "independent" if any(independent(a, b, policy) for a, b in combinations(checks, 2)) else "dependent"


def summary(invariants, policy: str) -> dict:
    shared = sharedchecks(invariants)
    states = {inv["name"]: state(inv, policy, shared) for inv in invariants}
    return {"states": states, "independent": sum(v == "independent" for v in states.values()), "total": len(states)}


def report(invariants) -> None:
    names = [c["name"] for inv in invariants for c in inv.get("checks", [])]
    print("invariant | checks | " + " | ".join(POLICIES))
    results = {p: summary(invariants, p) for p in POLICIES}
    for inv in invariants:
        print(f"{inv['name']} | {len(inv.get('checks', []))} | " + " | ".join(results[p]["states"][inv["name"]] for p in POLICIES))
    for p in POLICIES:
        print(f"policy {p}: {results[p]['independent']} of {results[p]['total']} invariants have two independent checks")
    for a, b, why in lint_names(names):
        print(f"name lint: {a} and {b} {why}")
    for name in sorted(sharedchecks(invariants)):
        print(f"shared check: {name} is used under more than one invariant")


def fixture() -> list:
    def check(name, kind, tool, oracle="spec one", target="validator"):
        return {"name": name, "kind": kind, "tool": tool, "target": target, "oracle": oracle}

    return [
        {"name": "harmfreeness", "listed": True, "checks": [check("verify_validator_harmfreeness", "formal", "kani"), check("verify_validator_harm_freeness", "runtime", "assert")]},
        {"name": "consensusgate", "listed": True, "checks": [check("verify_consensus_and_gate", "formal", "kani", "spec two"), check("gate_property_test", "property", "proptest", "spec three")]},
        {"name": "gatepolicy", "listed": True, "checks": [check("verify_consensus_and_gate", "formal", "kani", "spec two")]},
        {"name": "norollback", "listed": False, "checks": []},
        {"name": "emptylisted", "listed": True, "checks": []},
    ]


def selftest() -> int:
    failed = 0

    def expect(label, ok):
        nonlocal failed
        failed += not ok
        print(("pass " if ok else "FAIL ") + label)

    inv = fixture()
    lenient, standard, strict = (summary(inv, p)["states"] for p in POLICIES)
    expect("lenient counts different kinds as independent", lenient["harmfreeness"] == "independent" and lenient["consensusgate"] == "independent")
    expect("standard also needs different tools and names", standard["harmfreeness"] == "independent")
    expect("strict needs different oracles, so a shared oracle makes the pair dependent", strict["harmfreeness"] == "dependent")
    expect("strict drops a check shared between invariants", strict["consensusgate"] == "single" and strict["gatepolicy"] == "none" and standard["gatepolicy"] == "single")
    expect("an invariant that is not listed is unknown and not none", lenient["norollback"] == "unknown" and lenient["emptylisted"] == "none")
    expect("counts never rise as the policy tightens", summary(inv, "strict")["independent"] <= summary(inv, "standard")["independent"] <= summary(inv, "lenient")["independent"])
    lint = lint_names(["verify_validator_harmfreeness", "verify_validator_harm_freeness", "verify_consensus_and_gate", "gate_property_test"])
    expect("the underscore collision is reported", len(lint) == 1 and "identical" in lint[0][2])
    expect("a one-character difference is reported and a short name is not", len(lint_names(["verify_gate_check_a", "verify_gate_check_b"])) == 1 and lint_names(["ab", "ac"]) == [])
    expect("shared checks are found", sharedchecks(inv) == {"verify_consensus_and_gate"})
    expect("two checks of the same kind are never independent", not independent({"kind": "formal", "tool": "a", "name": "x", "oracle": "o"}, {"kind": "formal", "tool": "b", "name": "y", "oracle": "p"}, "lenient"))
    bad = [{"invariants": []}, {"invariants": [{"name": "a", "listed": True, "checks": [{"name": "x", "kind": "magic", "tool": "t", "target": "g", "oracle": "o"}]}]}, {"invariants": [{"name": "a", "listed": True}, {"name": "a", "listed": True}]}, "text"]
    expect("malformed matrices are refused", all(_raises(lambda m=m: validate(m)) for m in bad))
    print("problems", failed)
    return 1 if failed else 0


def _raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory verification-coverage matrix.")
    parser.add_argument("--matrix")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if not args.matrix:
        parser.print_help()
        return 2
    try:
        path = Path(args.matrix)
        if path.stat().st_size > MAXBYTES:
            raise ValueError("the file is too large")
        report(validate(yaml.safe_load(path.read_text(encoding="utf-8"))))
    except (OSError, yaml.YAMLError, ValueError) as err:
        print(f"input error: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
