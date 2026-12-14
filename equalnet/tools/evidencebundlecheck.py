"""Advisory model of evidence bundles, basis-order promotion and a promotion-only freshness gate.

Design proposal. Nothing here is adopted, and every choice marked open waits for the host.

Bundles    A bundle is a set of tags and a set of supersession edges (old, new). Merge is set union.
           Replacing a tag adds the new tag and an edge and keeps the old tag, so nothing is removed.
           Capability by inclusion (required tags are all present) is monotone under merge. A floor on
           the number of tags ever recorded is also monotone. A count of active tags (tags with no
           outgoing edge) is not monotone, so it is measured and never used as a capability.
           Two replicas that are each acyclic can merge into a supersession cycle. That is reported as an
           open finding: it leaves inclusion intact and leaves the active set undefined for the cycle.
Order      Four bases form a partial order: synthetic below inferred below empirical, and synthetic below
           source_policy. Inferred and source_policy are incomparable, as are source_policy and empirical.
           A promotion needs a matching record with a reference and a revision. Lateral moves are denied,
           a move down needs a retraction record, a promotion never edits claim_limits, the log only
           grows, and a move is denied if the claim's label would change. The label-to-basis map is an
           open proposal for the host to pick. Self-description has no basis on this order.
Freshness  f = exp(-dt / tau) gates a promotion request only and can defer it. It cannot be applied to an
           existing integration, which is always retained. tau and the minimum freshness are unresolved,
           so the gate has no default for either. The tau estimate assumes a constant retraction rate and
           needs a retraction log that is not held. The estimator is shown on simulated data only.

This is a seeded random test, not Hypothesis or proptest. The real record formats are not held.

Usage:
  python evidencebundlecheck.py [--pairs N] [--triples N]
Exit codes: 0 every check passed, 1 a check failed, 2 a usage error.
"""
import argparse
import math
import random
import sys
from dataclasses import dataclass

UNIVERSE = tuple("abcdefgh")
BASES = ("synthetic", "inferred", "empirical", "source_policy")
COVERS = {("synthetic", "inferred"), ("inferred", "empirical"), ("synthetic", "source_policy")}
UPWARD = {("synthetic", "inferred"), ("inferred", "empirical"), ("synthetic", "empirical"), ("synthetic", "source_policy")}
LABELBASES = {
    "evidence": {"inferred", "empirical"},
    "assumption": {"synthetic", "inferred"},
    "selfdescription": set(),
    "designproposal": {"synthetic"},
    "projectpolicy": {"source_policy"},
    "law": {"source_policy"},
}
PRIMARY = ("primarytext", "officialregister")


@dataclass(frozen=True)
class Bundle:
    tags: frozenset = frozenset()
    edges: frozenset = frozenset()


def merge(a: Bundle, b: Bundle) -> Bundle:
    return Bundle(a.tags | b.tags, a.edges | b.edges)


def reaches(edges, start, goal) -> bool:
    stack, seen = [start], set()
    while stack:
        node = stack.pop()
        if node == goal:
            return True
        if node not in seen:
            seen.add(node)
            stack.extend(new for old, new in edges if old == node)
    return False


def has_cycle(edges) -> bool:
    return any(reaches(edges, new, old) for old, new in edges)


def replace(bundle: Bundle, old: str, new: str) -> Bundle:
    if old not in bundle.tags or old == new or reaches(bundle.edges, new, old):
        raise ValueError("replacement refused")
    return Bundle(bundle.tags | {new}, bundle.edges | {(old, new)})


def active(bundle: Bundle) -> frozenset:
    return bundle.tags - {old for old, _ in bundle.edges}


def inclusion(bundle, required) -> bool:
    return required <= bundle.tags


def floor(bundle, required, minimum) -> bool:
    return required <= bundle.tags and len(bundle.tags) >= minimum


def activecount(bundle, minimum) -> bool:
    return len(active(bundle)) >= minimum


def random_bundle(rng, ops: int = 6) -> Bundle:
    bundle = Bundle()
    for _ in range(rng.randint(0, ops)):
        if bundle.tags and rng.random() < 0.4:
            old, new = rng.choice(sorted(bundle.tags)), rng.choice(UNIVERSE)
            try:
                bundle = replace(bundle, old, new)
            except ValueError:
                pass
        else:
            bundle = Bundle(bundle.tags | {rng.choice(UNIVERSE)}, bundle.edges)
    return bundle


def merge_properties(pairs: int, triples: int, seed: int) -> dict:
    rng = random.Random(seed)
    keys = ("commutative", "idempotent", "tags lost", "edges lost", "edge endpoint missing", "replica cycles", "merged cycles",
            "inclusion not monotone", "floor not monotone", "active count not monotone", "associative")
    found = dict.fromkeys(keys, 0)
    for _ in range(pairs):
        a, b = random_bundle(rng), random_bundle(rng)
        m = merge(a, b)
        found["commutative"] += m != merge(b, a)
        found["idempotent"] += merge(a, a) != a
        found["tags lost"] += not (a.tags <= m.tags and b.tags <= m.tags)
        found["edges lost"] += not (a.edges <= m.edges and b.edges <= m.edges)
        found["edge endpoint missing"] += any(o not in a.tags or n not in a.tags for o, n in a.edges)
        found["replica cycles"] += has_cycle(a.edges)
        found["merged cycles"] += has_cycle(m.edges)
        required = frozenset(rng.sample(sorted(a.tags), min(len(a.tags), rng.randint(1, 3))))
        minimum, count = rng.randint(1, 8), rng.randint(1, 4)
        found["inclusion not monotone"] += inclusion(a, required) and not inclusion(m, required)
        found["floor not monotone"] += floor(a, required, minimum) and not floor(m, required, minimum)
        found["active count not monotone"] += (activecount(a, count) or activecount(b, count)) and not activecount(m, count) and (activecount(a, count) and not activecount(m, count) or activecount(b, count) and not activecount(m, count))
    for _ in range(triples):
        a, b, c = random_bundle(rng), random_bundle(rng), random_bundle(rng)
        found["associative"] += merge(merge(a, b), c) != merge(a, merge(b, c))
    return found


def closure(pairs) -> set:
    result = set(pairs)
    while True:
        extra = {(a, d) for a, b in result for c, d in result if b == c} - result
        if not extra:
            return result
        result |= extra


LESS = closure(COVERS)


def promote(claim: dict, target: str, record, log: tuple):
    def deny(reason):
        return claim, "denied", reason, log

    if target not in BASES or claim.get("basis") not in BASES or claim.get("label") not in LABELBASES:
        return deny("unknown basis or label")
    if not isinstance(record, dict):
        return deny("no record")
    if "claim_limits" in record:
        return deny("a promotion never edits claim_limits")
    for key in ("kind", "claimid", "tobasis", "reference", "revision"):
        if not isinstance(record.get(key), str) or not record[key].strip():
            return deny(f"record field {key} is missing")
    if record["claimid"] != claim["id"] or record["tobasis"] != target:
        return deny("record does not match")
    origin = claim["basis"]
    up, down = (origin, target) in LESS, (target, origin) in LESS
    if not (up or down):
        return deny("lateral move")
    if origin not in LABELBASES[claim["label"]] or target not in LABELBASES[claim["label"]]:
        return deny("the label would change")
    if up and record["kind"] != "promotion":
        return deny("a move up needs a promotion record")
    if down and record["kind"] != "retraction":
        return deny("a move down needs a retraction record")
    entry = (claim["id"], origin, target, record["kind"], record["reference"], record["revision"])
    return {**claim, "basis": target}, "accepted", "ok", log + (entry,)


def lawlabel(sourcekind: str) -> str:
    return "law" if sourcekind in PRIMARY else "supplied"


def transition_table() -> list:
    rows = []
    for label, allowed in LABELBASES.items():
        for origin in BASES:
            for target in BASES:
                for kind in ("promotion", "retraction"):
                    claim = {"id": "c", "label": label, "basis": origin, "claim_limits": {"scope": "s"}}
                    record = {"kind": kind, "claimid": "c", "tobasis": target, "reference": "r", "revision": "v"}
                    accepted = promote(claim, target, record, ())[1] == "accepted"
                    expected = origin in allowed and target in allowed and (((origin, target) in UPWARD and kind == "promotion") or ((target, origin) in UPWARD and kind == "retraction"))
                    rows.append((label, origin, target, kind, accepted, expected))
    return rows


@dataclass(frozen=True)
class PromotionRequest:
    evidenceid: str
    observed: float
    basis: str


@dataclass(frozen=True)
class Integration:
    name: str


def freshness(dt: float, tau: float) -> float:
    if not (math.isfinite(dt) and dt >= 0 and math.isfinite(tau) and tau > 0):
        raise ValueError("dt must be finite and not negative, and tau finite and positive")
    return math.exp(-dt / tau)


def gate(request, now: float, tau: float, minimum: float) -> str:
    if not isinstance(request, PromotionRequest):
        raise TypeError("only a promotion request can be gated")
    if not 0 < minimum <= 1:
        raise ValueError("the minimum freshness must be in (0, 1]")
    return "promote" if freshness(now - request.observed, tau) >= minimum else "defer"


def integration_status(item: Integration) -> str:
    return "retained"


def estimate_tau(records: list, resamples: int = 1000, seed: int = 0) -> tuple:
    def point(sample):
        events = sum(1 for _, retracted in sample if retracted)
        total = sum(age for age, _ in sample)
        if events == 0 or total <= 0:
            raise ValueError("no retraction events or no exposure, so tau cannot be estimated")
        return total / events

    estimate, rng, count, values = point(records), random.Random(seed), len(records), []
    for _ in range(resamples):
        try:
            values.append(point([records[rng.randrange(count)] for _ in range(count)]))
        except ValueError:
            continue
    values.sort()
    return estimate, values[int(0.025 * len(values))], values[int(0.975 * len(values)) - 1]


def run(pairs: int, triples: int) -> int:
    results = []

    def expect(label, ok, detail=""):
        results.append(bool(ok))
        print(("pass " if ok else "FAIL ") + label + (f" ({detail})" if detail else ""))

    stats = merge_properties(pairs, triples, 20261213)
    for name in ("commutative", "idempotent", "tags lost", "edges lost", "edge endpoint missing", "replica cycles", "inclusion not monotone", "floor not monotone"):
        expect(f"{pairs} pairs: zero violations of {name}", stats[name] == 0)
    expect(f"{triples} triples: merge is associative", stats["associative"] == 0)
    expect("a count of active tags is not monotone, with counterexamples", stats["active count not monotone"] > 0, f"{stats['active count not monotone']} of {pairs} pairs lose it")
    expect("two acyclic replicas can merge into a supersession cycle", stats["merged cycles"] > 0, f"{stats['merged cycles']} of {pairs} merges, held as open")
    first = Bundle(frozenset("ab"), frozenset({("a", "b")}))
    second = Bundle(frozenset("ab"), frozenset({("b", "a")}))
    expect("a hand-built concurrent replacement forms a cycle but keeps both tags", has_cycle(merge(first, second).edges) and merge(first, second).tags == frozenset("ab") and not active(merge(first, second)))
    expect("the basis order is a partial order", all((a, a) not in LESS for a in BASES) and all((b, a) not in LESS for a, b in LESS) and LESS == UPWARD)
    expect("incomparable pairs stay incomparable", all((a, b) not in LESS and (b, a) not in LESS for a, b in (("inferred", "source_policy"), ("source_policy", "empirical"))))
    rows = transition_table()
    expect(f"the transition table of {len(rows)} rows has no counterexample", all(accepted == expected for *_, accepted, expected in rows), f"{sum(r[4] for r in rows)} rows accepted")
    claim = {"id": "c", "label": "evidence", "basis": "inferred", "claim_limits": {"scope": "s"}}
    good = {"kind": "promotion", "claimid": "c", "tobasis": "empirical", "reference": "r", "revision": "v"}
    moved, outcome, _, log = promote(claim, "empirical", good, ())
    expect("an accepted promotion appends to the log and leaves claim_limits equal", outcome == "accepted" and len(log) == 1 and moved["claim_limits"] == claim["claim_limits"])
    expect("a record that touches claim_limits is denied", promote(claim, "empirical", {**good, "claim_limits": {}}, ())[1] == "denied")
    expect("a record with no revision is denied", promote(claim, "empirical", {**good, "revision": " "}, ())[1] == "denied")
    expect("a move down with a promotion record is denied", promote(moved, "inferred", {**good, "tobasis": "inferred"}, log)[1] == "denied")
    expect("the log is kept when a move is denied", promote(moved, "inferred", {**good, "tobasis": "inferred"}, log)[3] == log)
    expect("only a primary source keeps the law label", lawlabel("primarytext") == "law" and lawlabel("secondary") == "supplied")
    old, fresh = PromotionRequest("e", 0.0, "inferred"), PromotionRequest("e", 99.0, "inferred")
    expect("the gate defers old evidence and promotes fresh evidence", gate(old, 100.0, 10.0, 0.5) == "defer" and gate(fresh, 100.0, 10.0, 0.5) == "promote")
    expect("the gate refuses an existing integration by type", _raises(TypeError, lambda: gate(Integration("x"), 100.0, 10.0, 0.5)) and integration_status(Integration("x")) == "retained")
    expect("freshness refuses a negative age and a non-finite tau", _raises(ValueError, lambda: freshness(-1.0, 10.0)) and _raises(ValueError, lambda: freshness(1.0, float("inf"))))
    rng = random.Random(20261213)
    records = []
    for _ in range(500):
        life, censor = rng.expovariate(1 / 30), rng.uniform(5, 90)
        records.append((min(life, censor), life <= censor))
    estimate, low, high = estimate_tau(records)
    expect("a simulated tau of 30 is recovered within a quarter with an interval around it", abs(estimate - 30) < 7.5 and low < estimate < high, f"estimate {estimate:.1f}, interval {low:.1f} to {high:.1f}")
    expect("an estimate with no events is refused", _raises(ValueError, lambda: estimate_tau([(5.0, False)])))
    print("freshness at tau 7, 30, 90 days for ages 1, 7, 30, 90 days:")
    for tau in (7, 30, 90):
        print(f"tau {tau}: " + ", ".join(f"{freshness(dt, tau):.3f}" for dt in (1, 7, 30, 90)))
    failed = results.count(False)
    print("problems", failed)
    return 1 if failed else 0


def _raises(kind, call) -> bool:
    try:
        call()
    except kind:
        return True
    return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Advisory evidence bundle, order and freshness checks.")
    parser.add_argument("--pairs", type=int, default=100000)
    parser.add_argument("--triples", type=int, default=10000)
    args = parser.parse_args(argv)
    if not 1 <= args.pairs <= 1000000 or not 1 <= args.triples <= 1000000:
        print("pairs and triples must be 1 to 1000000", file=sys.stderr)
        return 2
    return run(args.pairs, args.triples)


if __name__ == "__main__":
    sys.exit(main())
