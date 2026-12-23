#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Three-valued claim routing (object 29): A_execute, A_review, A_blocked.
# Labels: [design] proposal, [policy] project policy. Conformance tests use synthetic gate states only.
# Rules enforced here:
#   - Routing is a pure function of hard-gate states. A failed gate cannot be offset by any other gate or by any benefit.
#   - A gate passes or fails only with an evidence record and a valid-until time. Anything else is unknown.
#   - Unknown never executes. Unknown with no failure goes to review. Review is not denial.
#   - Review candidates are never scored, ranked, or tuned. The queue order depends only on identifiers and a salt.
#   - A_execute means execution-eligible. It needs a separate human authorization record. This code never actuates.

from __future__ import annotations

import hashlib
from dataclasses import dataclass

PASS, UNKNOWN, FAIL = "PASS", "UNKNOWN", "FAIL"
EXECUTE, REVIEW, BLOCKED = "A_execute", "A_review", "A_blocked"
RANK = {FAIL: 0, UNKNOWN: 1, PASS: 2}
SET_OF = {FAIL: BLOCKED, UNKNOWN: REVIEW, PASS: EXECUTE}
REQUIRED_GATES = ("vacancy", "standing_terms", "proportionality", "protections", "consent", "legal_basis")
FORBIDDEN_WORDS = ("rank", "score", "tier", "priority", "worth", "merit", "usefulness", "benefit", "grade", "rating")
HEX = set("0123456789abcdef")


def _hex32(v) -> bool:
    return isinstance(v, str) and len(v) == 64 and set(v) <= HEX


@dataclass(frozen=True)
class Gate:
    name: str
    state: str
    reason: str
    evidence: str            # commitment to the evidence record, or empty
    valid_until_s: int


@dataclass(frozen=True)
class Routing:
    set_name: str
    gate_states: tuple       # (name, effective state, note) in the required order
    human_authorization_required: bool
    effects: str = "none"


def effective(g: Gate, now_s: int) -> tuple:
    if g.name not in REQUIRED_GATES:
        raise ValueError(f"unknown gate {g.name}")
    if g.state not in RANK:
        raise ValueError("gate state must be PASS, UNKNOWN, or FAIL")
    if g.state == UNKNOWN:
        return UNKNOWN, g.reason
    if not _hex32(g.evidence) or not g.reason:
        return UNKNOWN, "a pass or fail needs an evidence record and a reason"
    if now_s > g.valid_until_s:
        return UNKNOWN, "evidence is stale"
    return g.state, g.reason


def route(gates: tuple, now_s: int) -> Routing:
    seen = {}
    for g in gates:
        if g.name in seen:
            raise ValueError(f"duplicate gate {g.name}")
        seen[g.name] = effective(g, now_s)
    rows = tuple((n, *seen.get(n, (UNKNOWN, "mandatory gate missing"))) for n in REQUIRED_GATES)
    worst = min((r[1] for r in rows), key=lambda s: RANK[s])
    return Routing(SET_OF[worst], rows, SET_OF[worst] == EXECUTE)


def review_queue(routings: dict, salt: bytes) -> list:
    # Only identifiers and a salt decide the order. Gate contents, sizes, and benefits are never read [design].
    ids = [k for k, v in routings.items() if v.set_name == REVIEW]
    return sorted(ids, key=lambda k: hashlib.sha256(salt + k.encode()).digest())


def authorize(r: Routing, human_record: str) -> str:
    if r.set_name != EXECUTE:
        return "REFUSED_NOT_EXECUTION_ELIGIBLE"
    if not _hex32(human_record):
        return "REFUSED_NEEDS_A_HUMAN_AUTHORIZATION_RECORD"
    return "AUTHORIZATION_RECORDED_NO_ACTION_TAKEN_BY_THIS_CODE"


def reroute_with_evidence(gates: tuple, updates: tuple, now_s: int) -> Routing:
    by = {g.name: g for g in gates}
    for u in updates:
        if u.name not in by:
            raise ValueError("update for a gate that is not on the claim")
        if u.state != UNKNOWN and not _hex32(u.evidence):
            raise ValueError("a changed gate needs a new evidence record")
        by[u.name] = u
    return route(tuple(by.values()), now_s)


# ---------------------------------------------------------------- adaptors from objects 21, 23, 25, 26

def gate_vacancy(finding: str, evidence: str, valid_until_s: int) -> Gate:
    m = {"VACANT": PASS, "UNKNOWN_SEND_TO_REVIEW": UNKNOWN, "NOT_VACANT": FAIL}
    return Gate("vacancy", m[finding], f"vacancy finding {finding}", evidence, valid_until_s)


def gate_terms(status: str, flags: tuple, evidence: str, valid_until_s: int) -> Gate:
    if status in ("VALID", "RENEWED"):
        state = UNKNOWN if "DISPUTE_WINDOW_OPEN_OR_IN_FLIGHT" in flags else PASS
    elif status == "LAPSED":
        state = FAIL
    else:
        state = UNKNOWN
    return Gate("standing_terms", state, f"terms status {status}", evidence, valid_until_s)


def gate_proportionality(status: str, evidence: str, valid_until_s: int) -> Gate:
    state = PASS if status in ("PROPORTIONATE", "NO_OCCUPATION") else UNKNOWN      # never a failure: review, not denial
    return Gate("proportionality", state, f"proportionality {status}", evidence, valid_until_s)


def gate_protections(required: frozenset, planned, evidence: str, valid_until_s: int) -> Gate:
    if planned is None:
        return Gate("protections", UNKNOWN, "no protection plan stated", evidence, valid_until_s)
    state = PASS if frozenset(planned) >= required else FAIL
    return Gate("protections", state, "plan covers the required forms" if state == PASS else "plan omits required forms", evidence, valid_until_s)


def gate_consent(state: str, evidence: str, valid_until_s: int) -> Gate:
    m = {"valid": PASS, "revoked": FAIL, "missing": UNKNOWN, "stale": UNKNOWN, "contradictory": UNKNOWN}
    return Gate("consent", m[state], f"consent {state}", evidence, valid_until_s)


def gate_legal(state: str, jurisdiction: str, evidence: str, valid_until_s: int) -> Gate:
    m = {"authorised": PASS, "prohibited": FAIL, "unclear": UNKNOWN}
    return Gate("legal_basis", m[state], f"{state} under {jurisdiction}", evidence, valid_until_s)


def no_ranking_audit(obj, path: str = "") -> list:
    found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if any(w in str(k).lower() for w in FORBIDDEN_WORDS):
                found.append(f"{path}/{k}")
            found += no_ranking_audit(v, f"{path}/{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            found += no_ranking_audit(v, f"{path}[{i}]")
    elif isinstance(obj, str) and any(w in obj.lower() for w in FORBIDDEN_WORDS):
        found.append(f"{path}='{obj}'")
    return found


H = "ab" * 32
H2 = "cd" * 32
LATER = 10 ** 9


def _all(states: tuple) -> tuple:
    return tuple(Gate(n, s, "test", H if s != UNKNOWN else "", LATER) for n, s in zip(REQUIRED_GATES, states))


def run_checks() -> list:
    import itertools
    import inspect
    out = []
    counts = {EXECUTE: 0, REVIEW: 0, BLOCKED: 0}
    exact_one = True
    monotone = True
    for combo in itertools.product((FAIL, UNKNOWN, PASS), repeat=len(REQUIRED_GATES)):
        r = route(_all(combo), 0)
        counts[r.set_name] += 1
        has_fail, has_unknown = FAIL in combo, UNKNOWN in combo
        exact_one &= r.set_name == (BLOCKED if has_fail else REVIEW if has_unknown else EXECUTE)
        for i, s in enumerate(combo):
            if s != PASS:
                better = list(combo)
                better[i] = PASS if s == UNKNOWN else UNKNOWN
                monotone &= {BLOCKED: 0, REVIEW: 1, EXECUTE: 2}[route(_all(tuple(better)), 0).set_name] >= {BLOCKED: 0, REVIEW: 1, EXECUTE: 2}[r.set_name]
    out.append(("729 gate combinations fall into exactly one set by the failure and unknown rule", exact_one and sum(counts.values()) == 729))
    out.append(("one combination executes, 63 go to review, 665 are blocked", counts == {EXECUTE: 1, REVIEW: 63, BLOCKED: 665}))
    out.append(("improving any gate never lowers the routing", monotone))
    out.append(("route takes only gates and a time, so no benefit or score can offset a failure", list(inspect.signature(route).parameters) == ["gates", "now_s"]))
    r = route(_all((PASS, PASS, PASS, PASS, PASS, FAIL)), 0)
    out.append(("one failed gate blocks even when every other gate passes", r.set_name == BLOCKED and not r.human_authorization_required))
    out.append(("an unknown gate never executes", route(_all((PASS, PASS, PASS, PASS, PASS, UNKNOWN)), 0).set_name == REVIEW))
    out.append(("a pass without an evidence record is treated as unknown", route((Gate("vacancy", PASS, "x", "", LATER),) + _all((PASS,) * 6)[1:], 0).gate_states[0][1] == UNKNOWN))
    out.append(("a fail without an evidence record is treated as unknown, not as a block", route((Gate("vacancy", FAIL, "x", "", LATER),) + _all((PASS,) * 6)[1:], 0).set_name == REVIEW))
    out.append(("stale evidence reverts a pass to unknown", route(_all((PASS,) * 6), LATER + 1).set_name == REVIEW))
    out.append(("stale evidence reverts a fail to unknown", route(_all((FAIL,) + (PASS,) * 5), LATER + 1).set_name == REVIEW))
    out.append(("missing mandatory gates count as unknown", route(_all((PASS,) * 6)[:4], 0).set_name == REVIEW))
    out.append(("an unknown gate name is refused", _raises(lambda: route((Gate("charisma", PASS, "x", H, LATER),), 0))))
    out.append(("a duplicate gate is refused", _raises(lambda: route((_all((PASS,) * 6)[0], _all((PASS,) * 6)[0]), 0))))

    ok = route(_all((PASS,) * 6), 0)
    out.append(("an execution-eligible claim still needs a human record", authorize(ok, "") .startswith("REFUSED") and authorize(ok, H2).startswith("AUTHORIZATION_RECORDED")))
    out.append(("an unauthorised route never authorizes", authorize(route(_all((UNKNOWN,) * 6), 0), H2).startswith("REFUSED")))
    out.append(("routing declares no effects and the authorization text states nothing was actuated", ok.effects == "none" and "NO_ACTION" in authorize(ok, H2)))

    batch = {f"c{i}": route(_all(c), 0) for i, c in enumerate([(UNKNOWN,) * 6, (PASS,) * 5 + (UNKNOWN,), (UNKNOWN,) + (PASS,) * 5, (PASS,) * 6, (FAIL,) * 6])}
    out.append(("the review queue holds only review candidates", set(review_queue(batch, b"s")) == {"c0", "c1", "c2"}))
    ids = {f"claim-{i}": route(_all((UNKNOWN,) * 6), 0) for i in range(30)}
    ids2 = {k: route(_all((PASS, UNKNOWN, PASS, UNKNOWN, PASS, PASS)), 0) for k in ids}
    out.append(("queue order ignores gate contents", review_queue(ids, b"s") == review_queue(ids2, b"s")))
    out.append(("queue order changes with the salt", review_queue(ids, b"s1") != review_queue(ids, b"s2")))
    out.append(("queue order is a permutation of the review ids", sorted(review_queue(ids, b"s")) == sorted(ids)))
    out.append(("the review queue takes no objective", list(inspect.signature(review_queue).parameters) == ["routings", "salt"]))
    out.append(("outputs carry no ranking terms", no_ranking_audit({"set": ok.set_name, "gates": ok.gate_states}) == []))
    gates = _all((UNKNOWN,) + (PASS,) * 5)
    out.append(("a review claim becomes executable only with a new evidence record for its unknown gate",
                reroute_with_evidence(gates, (Gate("vacancy", PASS, "reviewed", H2, LATER),), 0).set_name == EXECUTE))
    out.append(("an update without evidence is refused", _raises(lambda: reroute_with_evidence(gates, (Gate("vacancy", PASS, "reviewed", "", LATER),), 0))))
    out.append(("an update to unknown needs no evidence", reroute_with_evidence(_all((PASS,) * 6), (Gate("consent", UNKNOWN, "stale", "", LATER),), 0).set_name == REVIEW))
    before = _all((PASS,) * 6)
    route(before, 0)
    out.append(("routing leaves its inputs unchanged", before == _all((PASS,) * 6)))

    out.append(("vacancy adaptor maps the three findings", [gate_vacancy(f, H, LATER).state for f in ("VACANT", "UNKNOWN_SEND_TO_REVIEW", "NOT_VACANT")] == [PASS, UNKNOWN, FAIL]))
    out.append(("terms adaptor holds a claim with a dispute possibly in flight", gate_terms("VALID", ("DISPUTE_WINDOW_OPEN_OR_IN_FLIGHT",), H, LATER).state == UNKNOWN))
    out.append(("terms adaptor passes clean valid terms and renewed terms", gate_terms("VALID", (), H, LATER).state == PASS and gate_terms("RENEWED", (), H, LATER).state == PASS))
    out.append(("terms adaptor maps lapse to blocked-with-no-penalty and disputes to review",
                gate_terms("LAPSED", (), H, LATER).state == FAIL and all(gate_terms(s, (), H, LATER).state == UNKNOWN for s in ("CONTESTED", "UNRESOLVED_DISPUTE", "NOT_YET_VALID", "EXPIRED_WITH_CONTESTED"))))
    out.append(("proportionality never blocks", all(gate_proportionality(s, H, LATER).state != FAIL for s in ("PROPORTIONATE", "WITHIN_NEED_UNCERTAINTY", "EXCEEDS_DEMONSTRATED_NEED", "NO_DEMONSTRATED_NEED", "NO_OCCUPATION"))))
    req = frozenset({"a", "b"})
    out.append(("protections: a missing plan is unknown, a short plan fails, a full plan passes",
                [gate_protections(req, None, H, LATER).state, gate_protections(req, {"a"}, H, LATER).state, gate_protections(req, {"a", "b", "c"}, H, LATER).state] == [UNKNOWN, FAIL, PASS]))
    out.append(("consent: revoked blocks and silence is only unknown", gate_consent("revoked", H, LATER).state == FAIL and gate_consent("missing", H, LATER).state == UNKNOWN))
    out.append(("legal basis: unclear goes to review", gate_legal("unclear", "any", "", LATER).state == UNKNOWN and gate_legal("prohibited", "x", H, LATER).state == FAIL))
    return out


def _raises(fn) -> bool:
    try:
        fn()
    except ValueError:
        return True
    return False


def main() -> int:
    results = run_checks()
    failed = [n for n, ok in results if not ok]
    print("ROUTING over all 729 combinations of six gates: 1 execute, 63 review, 665 blocked")
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
