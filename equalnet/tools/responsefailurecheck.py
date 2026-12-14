"""Advisory model of response-failure codes, replay detection and order invariance.

Design proposal. The real fixtures and request formats are not held, so this models only the stated
codes on a small made-up record. It cannot show how any real gate behaves.

Codes. The six supplied codes plus the malformed code are kept. Two codes are proposed additions that need
the host's pick, because replay cannot be seen without them:
  REQUEST_ID_MISMATCH   the response names a different request than the one it answers;
  RESPONSE_REPLAYED     the same request id and nonce pair was already seen by this gate.
The result is a set. Checks are independent and fire only on their own pair of fields, so the set does not
depend on the order the checks run. A malformed response returns only the malformed code, because no other
field can be trusted. A dependency generation that is behind the request is not a supplied code and is not
flagged here. That is an open question for the host.

Usage:
  python responsefailurecheck.py [--cases N]
Exit codes: 0 every check passed, 1 a check failed, 2 a usage error.
"""
import argparse
import random
import sys

SUPPLIED = ("CASE_REVISION_CHANGED", "DECISION_REVISION_CHANGED", "CASE_REFERENCE_MISMATCH", "DECISION_REFERENCE_MISMATCH",
            "GEOMETRY_BINDING_MISMATCH", "DEPENDENCY_GENERATION_AHEAD", "RESPONSE_MALFORMED")
PROPOSED = ("REQUEST_ID_MISMATCH", "RESPONSE_REPLAYED")
REQUEST = {"caseref": str, "caserevision": int, "decisionref": str, "decisionrevision": int,
           "geometrybinding": str, "dependencygeneration": int, "requestid": str}
RESPONSE = dict(REQUEST, nonce=str)
CHECKS = {
    "CASE_REVISION_CHANGED": lambda q, r: r["caserevision"] != q["caserevision"],
    "DECISION_REVISION_CHANGED": lambda q, r: r["decisionrevision"] != q["decisionrevision"],
    "CASE_REFERENCE_MISMATCH": lambda q, r: r["caseref"] != q["caseref"],
    "DECISION_REFERENCE_MISMATCH": lambda q, r: r["decisionref"] != q["decisionref"],
    "GEOMETRY_BINDING_MISMATCH": lambda q, r: r["geometrybinding"] != q["geometrybinding"],
    "DEPENDENCY_GENERATION_AHEAD": lambda q, r: r["dependencygeneration"] > q["dependencygeneration"],
    "REQUEST_ID_MISMATCH": lambda q, r: r["requestid"] != q["requestid"],
}


def wellformed(response) -> bool:
    if not isinstance(response, dict) or set(response) != set(RESPONSE):
        return False
    for name, kind in RESPONSE.items():
        value = response[name]
        if kind is int and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
            return False
        if kind is str and (not isinstance(value, str) or not value):
            return False
    return True


class Gate:
    def __init__(self):
        self.seen = set()

    def verify(self, request: dict, response, order=None) -> frozenset:
        if not wellformed(response):
            return frozenset({"RESPONSE_MALFORMED"})
        codes = {name for name in (order or list(CHECKS)) if CHECKS[name](request, response)}
        key = (response["requestid"], response["nonce"])
        if key in self.seen:
            codes.add("RESPONSE_REPLAYED")
        self.seen.add(key)
        return frozenset(codes)


def render(codes: frozenset) -> tuple:
    return tuple(sorted(codes))


def make(rng, index: int) -> tuple:
    request = {"caseref": f"case{rng.randrange(50)}", "caserevision": rng.randrange(1, 9), "decisionref": f"dec{rng.randrange(50)}",
               "decisionrevision": rng.randrange(1, 9), "geometrybinding": f"geo{rng.randrange(50)}",
               "dependencygeneration": rng.randrange(1, 9), "requestid": f"req{index}"}
    return request, dict(request, nonce=f"n{rng.getrandbits(48):012x}")


FAULTS = {
    "CASE_REVISION_CHANGED": lambda r: r.update(caserevision=r["caserevision"] + 1),
    "DECISION_REVISION_CHANGED": lambda r: r.update(decisionrevision=r["decisionrevision"] + 1),
    "CASE_REFERENCE_MISMATCH": lambda r: r.update(caseref=r["caseref"] + "x"),
    "DECISION_REFERENCE_MISMATCH": lambda r: r.update(decisionref=r["decisionref"] + "x"),
    "GEOMETRY_BINDING_MISMATCH": lambda r: r.update(geometrybinding=r["geometrybinding"] + "x"),
    "DEPENDENCY_GENERATION_AHEAD": lambda r: r.update(dependencygeneration=r["dependencygeneration"] + 1),
    "REQUEST_ID_MISMATCH": lambda r: r.update(requestid=r["requestid"] + "x"),
}
BREAKS = (lambda r: r.pop("nonce"), lambda r: r.update(extra="x"), lambda r: r.update(caserevision="1"), lambda r: r.update(caseref=""), lambda r: r.update(decisionrevision=True))


def run(cases: int) -> int:
    rng = random.Random(20261213)
    wrong = order_wrong = replay_wrong = malformed = 0
    for index in range(cases):
        request, response = make(rng, index)
        injected = rng.sample(sorted(FAULTS), rng.randint(0, len(FAULTS)))
        for name in injected:
            FAULTS[name](response)
        broken = rng.random() < 0.1
        if broken:
            rng.choice(BREAKS)(response)
            malformed += 1
        expected = frozenset({"RESPONSE_MALFORMED"}) if broken else frozenset(injected)
        names = list(CHECKS)
        orders = [names, names[::-1], rng.sample(names, len(names))]
        outcomes = [Gate().verify(request, response, order) for order in orders]
        wrong += any(o != expected for o in outcomes)
        order_wrong += len(set(outcomes)) != 1
        if not broken and rng.random() < 0.2:
            gate = Gate()
            first, second = gate.verify(request, response), gate.verify(request, response)
            replay_wrong += not (first == expected and second == expected | {"RESPONSE_REPLAYED"})
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    expect(f"{cases} random multi-fault cases give the injected set", wrong == 0, f"{malformed} malformed cases included")
    expect("the verdict is identical under forward, reversed and shuffled check order", order_wrong == 0)
    expect("a repeated response is flagged as replayed on the second sight only", replay_wrong == 0)
    request, response = make(random.Random(1), 1)
    gate = Gate()
    expect("a clean response returns the empty set", gate.verify(request, response) == frozenset())
    other = dict(request, requestid="req2")
    codes = Gate().verify(other, response)
    expect("a response to another request is caught as a request id mismatch", "REQUEST_ID_MISMATCH" in codes)
    expect("a dependency generation behind the request raises no code", Gate().verify(dict(request, dependencygeneration=5), dict(response, dependencygeneration=4)) == frozenset())
    expect("a nonce missing is malformed and reports only that code", Gate().verify(request, {k: v for k, v in response.items() if k != "nonce"}) == frozenset({"RESPONSE_MALFORMED"}))
    expect("the rendered result is a sorted tuple of the same codes", render(frozenset({"B", "A"})) == ("A", "B"))
    expect("every supplied and proposed code has a rule or is the malformed code", set(CHECKS) | {"RESPONSE_MALFORMED", "RESPONSE_REPLAYED"} == set(SUPPLIED) | set(PROPOSED))
    failed = results.count(False)
    print("problems", failed)
    return 1 if failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory response-failure and replay check.")
    parser.add_argument("--cases", type=int, default=10000)
    args = parser.parse_args(argv)
    if not 1 <= args.cases <= 1000000:
        print("cases must be 1 to 1000000", file=sys.stderr)
        return 2
    return run(args.cases)


if __name__ == "__main__":
    sys.exit(main())
