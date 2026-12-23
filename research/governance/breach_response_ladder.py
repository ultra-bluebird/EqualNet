#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
# Breach response ladder (object 27): notice, warning, and time-bound relay-priority suspension, with appeal.
# Labels: [design] proposal, [policy] project policy. Rules enforced here:
#   - The only sanctions are a warning and a suspension of relay priority above the ordinary class.
#   - Standing, protections, and ordinary assistance are in the party record and no step touches them.
#   - Safety and appeal traffic and ordinary forwarding are never withheld.
#   - Withdrawal, pause, disconnection, silence, refusal to disclose, and communication differences are not breaches
#     and never advance the ladder. Silence is never an offence.
#   - Every suspension is scoped, time-bound, appealable, and lapses to restoration if an appeal stays unresolved.
# Automated checks do not establish that a real breach occurred, and they never actuate any system.

from __future__ import annotations

from dataclasses import dataclass, replace

SAFETY, APPEAL, ORDINARY, ELEVATED = "SAFETY", "APPEAL", "ORDINARY", "ELEVATED"
EVIDENCE, DELIVER_WARNING, PROPOSE_SUSPENSION = "EVIDENCE", "DELIVER_WARNING", "PROPOSE_SUSPENSION"
APPEAL_FILED, APPEAL_UPHELD, APPEAL_DENIED = "APPEAL_FILED", "APPEAL_UPHELD", "APPEAL_DENIED"
WITHDRAWAL, PAUSE, DISCONNECT, SILENCE, RESUME = "WITHDRAWAL", "PAUSE", "DISCONNECT", "SILENCE", "RESUME"
NON_BREACH_KINDS = (WITHDRAWAL, PAUSE, DISCONNECT, SILENCE, RESUME)
BREACH_TYPES = ("occupation_beyond_terms", "interference_with_protected_volume", "forged_or_replayed_frames", "terms_violation")
HEX = set("0123456789abcdef")


def _hex32(v: str) -> bool:
    return isinstance(v, str) and len(v) == 64 and set(v) <= HEX


@dataclass(frozen=True)
class Standing:
    standing: str                    # always EQUAL
    protections: tuple               # commitments, only ever kept or strengthened
    ordinary_assistance: bool        # always True


@dataclass(frozen=True)
class Suspension:
    from_s: int
    until_s: int
    immediate: bool
    review_record: str
    stayed: bool = False


@dataclass(frozen=True)
class Party:
    standing: Standing
    level: str = "NONE"              # NONE, NOTICED, WARNED
    evidence_count: int = 0          # breach evidence since the last step
    warned_at_s: int = -1
    suspension: Suspension | None = None
    appeal_filed_at_s: int = -1
    corrections: int = 0


@dataclass(frozen=True)
class Event:
    kind: str
    at_s: int
    evidence: str = ""
    breach_type: str = ""
    immediate_harm: bool = False
    review_record: str = ""
    duration_s: int = 0
    scope: str = "relay_priority"


@dataclass(frozen=True)
class Params:
    max_suspension_s: int
    immediate_max_s: int
    appeal_window_s: int
    response_horizon_s: int          # taken from the standing terms' dispute path

    def problems(self) -> list:
        p = []
        if min(self.max_suspension_s, self.immediate_max_s, self.appeal_window_s, self.response_horizon_s) < 1:
            p.append("all ladder durations must be at least one second")
        if self.immediate_max_s > self.max_suspension_s:
            p.append("an immediate suspension may not exceed the maximum suspension")
        return p


def new_party(protections: tuple) -> Party:
    return Party(Standing("EQUAL", tuple(sorted(protections)), True))


def is_suspended(p: Party, now_s: int) -> bool:
    s = p.suspension
    return s is not None and not s.stayed and s.from_s <= now_s < s.until_s


def forwarding_class(p: Party, requested: str, now_s: int) -> str:
    # Safety, appeal, and ordinary traffic are always honoured. Only the elevated class can be reduced, and only to ordinary.
    if requested in (SAFETY, APPEAL, ORDINARY):
        return requested
    if requested == ELEVATED:
        return ORDINARY if is_suspended(p, now_s) else ELEVATED
    raise ValueError("unknown class")


def _expire(p: Party, now_s: int, params: Params) -> Party:
    s = p.suspension
    if s is None:
        return p
    if s.stayed and p.appeal_filed_at_s >= 0 and now_s >= p.appeal_filed_at_s + params.response_horizon_s:
        return replace(p, suspension=None, appeal_filed_at_s=-1)         # unresolved appeal restores
    if not s.stayed and now_s >= s.until_s:
        return replace(p, suspension=None, evidence_count=0)
    return p


def apply(p: Party, e: Event, params: Params) -> tuple:
    bad = params.problems()
    if bad:
        raise ValueError("; ".join(bad))
    p = _expire(p, e.at_s, params)
    k = e.kind
    if k in NON_BREACH_KINDS:
        return p, "NO_EFFECT_ON_STANDING_OR_LADDER"
    if k == EVIDENCE:
        if e.breach_type not in BREACH_TYPES or not _hex32(e.evidence):
            return p, "REFUSED_EVIDENCE_NEEDS_A_BREACH_TYPE_AND_A_RECORD"
        return replace(p, level="NOTICED" if p.level == "NONE" else p.level, evidence_count=p.evidence_count + 1), "EVIDENCE_RECORDED"
    if k == DELIVER_WARNING:
        if p.level != "NOTICED" or p.evidence_count < 1:
            return p, "REFUSED_WARNING_NEEDS_RECORDED_EVIDENCE"
        return replace(p, level="WARNED", warned_at_s=e.at_s, evidence_count=0), "WARNING_DELIVERED"
    if k == PROPOSE_SUSPENSION:
        if p.suspension is not None:
            return p, "REFUSED_A_SUSPENSION_IS_ALREADY_SCHEDULED"
        if e.scope != "relay_priority" or not _hex32(e.review_record) or not 1 <= e.duration_s <= params.max_suspension_s:
            return p, "REFUSED_SCOPE_REVIEW_RECORD_OR_DURATION"
        if p.evidence_count < 1:
            return p, "REFUSED_NO_BREACH_EVIDENCE_SINCE_THE_LAST_STEP"
        if e.immediate_harm:
            if e.duration_s > params.immediate_max_s:
                return p, "REFUSED_IMMEDIATE_SUSPENSION_TOO_LONG"
            return replace(p, suspension=Suspension(e.at_s, e.at_s + e.duration_s, True, e.review_record)), "SUSPENSION_ACTIVE_IMMEDIATE"
        if p.level != "WARNED" or e.at_s < p.warned_at_s + params.response_horizon_s:
            return p, "REFUSED_WARN_AND_WAIT_FOR_THE_RESPONSE_HORIZON_FIRST"
        start = e.at_s + params.appeal_window_s
        return replace(p, suspension=Suspension(start, start + e.duration_s, False, e.review_record)), "SUSPENSION_SCHEDULED_AFTER_APPEAL_WINDOW"
    if k == APPEAL_FILED:
        s = p.suspension
        if s is not None and not s.immediate:
            s = replace(s, stayed=True)
        return replace(p, suspension=s, appeal_filed_at_s=e.at_s), "APPEAL_RECORDED"
    if k == APPEAL_UPHELD:
        if p.appeal_filed_at_s < 0:
            return p, "REFUSED_NO_APPEAL_OPEN"
        return replace(p, level="NONE", evidence_count=0, warned_at_s=-1, suspension=None, appeal_filed_at_s=-1,
                       corrections=p.corrections + 1), "APPEAL_UPHELD_RECORD_CORRECTED"
    if k == APPEAL_DENIED:
        if p.appeal_filed_at_s < 0:
            return p, "REFUSED_NO_APPEAL_OPEN"
        s = replace(p.suspension, stayed=False) if p.suspension is not None else None
        return replace(p, suspension=s, appeal_filed_at_s=-1), "APPEAL_DENIED"
    raise ValueError("unknown event kind")


H = "ab" * 32
H2 = "cd" * 32
PARAMS = Params(max_suspension_s=2500, immediate_max_s=1000, appeal_window_s=1500, response_horizon_s=3000)


def _templates():
    return [lambda t: Event(EVIDENCE, t, evidence=H, breach_type="terms_violation"),
            lambda t: Event(DELIVER_WARNING, t),
            lambda t: Event(PROPOSE_SUSPENSION, t, review_record=H2, duration_s=2000),
            lambda t: Event(PROPOSE_SUSPENSION, t, review_record=H2, duration_s=800, immediate_harm=True),
            lambda t: Event(APPEAL_FILED, t), lambda t: Event(APPEAL_UPHELD, t), lambda t: Event(APPEAL_DENIED, t),
            lambda t: Event(WITHDRAWAL, t), lambda t: Event(PAUSE, t), lambda t: Event(DISCONNECT, t), lambda t: Event(SILENCE, t)]


LEVEL_ORDER = {"NONE": 0, "NOTICED": 1, "WARNED": 2}


def exhaustive_invariants(depth: int) -> dict:
    start = new_party((H, H2))
    seen_states = set()
    nodes = 0
    violations = []
    templates = _templates()

    def walk(p: Party, d: int, t: int, had_evidence: bool) -> None:
        nonlocal nodes
        if d == depth:
            return
        for make in templates:
            ev = make(t)
            q, outcome = apply(p, ev, PARAMS)
            nodes += 1
            ok = (q.standing == start.standing and q.standing.ordinary_assistance and q.standing.standing == "EQUAL"
                  and all(forwarding_class(q, c, t) == c for c in (SAFETY, APPEAL, ORDINARY))
                  and forwarding_class(q, ELEVATED, t) in (ELEVATED, ORDINARY))
            if ev.kind in NON_BREACH_KINDS:
                ok = ok and LEVEL_ORDER[q.level] <= LEVEL_ORDER[p.level] and (q.suspension is None or q.suspension == p.suspension) \
                    and q.corrections == p.corrections
            if q.suspension is not None:
                s = q.suspension
                ok = ok and s.until_s - s.from_s <= PARAMS.max_suspension_s and (had_evidence or ev.kind == EVIDENCE)
            if outcome.startswith("REFUSED"):
                ok = ok and q == _expire(p, ev.at_s, PARAMS)
            if not ok:
                violations.append((ev.kind, outcome))
            seen_states.add((q.level, is_suspended(q, t), q.suspension is not None and q.suspension.stayed))
            walk(q, d + 1, t + 1500, had_evidence or ev.kind == EVIDENCE)
    walk(start, 0, 0, False)
    return {"nodes": nodes, "violations": violations, "states_seen": seen_states}


def run_checks() -> list:
    out = []
    out.append(("params with a zero duration are refused", _raises(lambda: apply(new_party((H,)), Event(SILENCE, 0), Params(0, 0, 1, 1)))))
    p0 = new_party((H, H2))
    p, o = apply(p0, Event(EVIDENCE, 0, evidence=H, breach_type="terms_violation"), PARAMS)
    out.append(("evidence with a type and record gives a notice", p.level == "NOTICED" and o == "EVIDENCE_RECORDED"))
    out.append(("evidence without a record is refused", apply(p0, Event(EVIDENCE, 0, breach_type="terms_violation"), PARAMS)[1].startswith("REFUSED")))
    out.append(("evidence with an unknown type is refused", apply(p0, Event(EVIDENCE, 0, evidence=H, breach_type="rudeness"), PARAMS)[1].startswith("REFUSED")))
    out.append(("a warning without evidence is refused", apply(p0, Event(DELIVER_WARNING, 0), PARAMS)[1].startswith("REFUSED")))
    w, o = apply(p, Event(DELIVER_WARNING, 1000), PARAMS)
    out.append(("a warning follows a notice", w.level == "WARNED" and o == "WARNING_DELIVERED" and w.standing == p0.standing))
    s0, o = apply(w, Event(PROPOSE_SUSPENSION, 5000, review_record=H2, duration_s=2000), PARAMS)
    out.append(("a suspension needs new evidence after the warning", o.startswith("REFUSED_NO_BREACH_EVIDENCE")))
    w2, _ = apply(w, Event(EVIDENCE, 2000, evidence=H, breach_type="terms_violation"), PARAMS)
    early, o = apply(w2, Event(PROPOSE_SUSPENSION, 2500, review_record=H2, duration_s=2000), PARAMS)
    out.append(("a suspension waits for the response horizon after a warning", o.startswith("REFUSED_WARN_AND_WAIT")))
    s1, o = apply(w2, Event(PROPOSE_SUSPENSION, 4000, review_record=H2, duration_s=2000), PARAMS)
    out.append(("a suspension takes effect only after the appeal window", o == "SUSPENSION_SCHEDULED_AFTER_APPEAL_WINDOW" and not is_suspended(s1, 4000) and is_suspended(s1, 5600)))
    out.append(("an active suspension lowers only the elevated class", forwarding_class(s1, ELEVATED, 5600) == ORDINARY and forwarding_class(s1, SAFETY, 5600) == SAFETY
                and forwarding_class(s1, APPEAL, 5600) == APPEAL and forwarding_class(s1, ORDINARY, 5600) == ORDINARY))
    out.append(("a suspension ends on its own", not is_suspended(s1, 5500 + 2000)))
    out.append(("a suspension is refused with another scope", apply(w2, Event(PROPOSE_SUSPENSION, 4000, review_record=H2, duration_s=100, scope="all_traffic"), PARAMS)[1].startswith("REFUSED_SCOPE")))
    out.append(("a suspension is refused without a review record", apply(w2, Event(PROPOSE_SUSPENSION, 4000, duration_s=100), PARAMS)[1].startswith("REFUSED_SCOPE")))
    out.append(("a suspension longer than the maximum is refused", apply(w2, Event(PROPOSE_SUSPENSION, 4000, review_record=H2, duration_s=9999), PARAMS)[1].startswith("REFUSED_SCOPE")))
    ap, o = apply(s1, Event(APPEAL_FILED, 4500), PARAMS)
    out.append(("an appeal before the start stays the suspension", o == "APPEAL_RECORDED" and not is_suspended(ap, 5600)))
    up, o = apply(ap, Event(APPEAL_UPHELD, 5000), PARAMS)
    out.append(("an upheld appeal clears the ladder and corrects the record", o.startswith("APPEAL_UPHELD") and up.level == "NONE" and up.suspension is None and up.corrections == 1))
    dn, _ = apply(ap, Event(APPEAL_DENIED, 5000), PARAMS)
    out.append(("a denied appeal lets the suspension run its remaining term", is_suspended(dn, 5600)))
    lapse, _ = apply(ap, Event(SILENCE, 4500 + 3000), PARAMS)
    out.append(("an unresolved appeal lapses the suspension and restores elevated priority", lapse.suspension is None and forwarding_class(lapse, ELEVATED, 6000) == ELEVATED))
    imm, o = apply(p, Event(PROPOSE_SUSPENSION, 100, review_record=H2, duration_s=800, immediate_harm=True), PARAMS)
    out.append(("immediate harm allows a short suspension at once", o == "SUSPENSION_ACTIVE_IMMEDIATE" and is_suspended(imm, 100) and not is_suspended(imm, 900)))
    out.append(("an immediate suspension cannot exceed its own limit", apply(p, Event(PROPOSE_SUSPENSION, 100, review_record=H2, duration_s=1500, immediate_harm=True), PARAMS)[1] == "REFUSED_IMMEDIATE_SUSPENSION_TOO_LONG"))
    out.append(("immediate harm still needs recorded evidence", apply(p0, Event(PROPOSE_SUSPENSION, 100, review_record=H2, duration_s=800, immediate_harm=True), PARAMS)[1].startswith("REFUSED_NO_BREACH")))
    out.append(("an immediate suspension is not stayed by appeal", is_suspended(apply(imm, Event(APPEAL_FILED, 200), PARAMS)[0], 300)))
    q = w
    for i, kind in enumerate((WITHDRAWAL, PAUSE, DISCONNECT, SILENCE, RESUME) * 20):
        q, o = apply(q, Event(kind, 10 ** 6 + i), PARAMS)
    out.append(("a hundred withdrawals, pauses, disconnections and silences never advance the ladder", q.level == "WARNED" and q.suspension is None and q.standing == w.standing))
    out.append(("an appeal with none open cannot be upheld", apply(p0, Event(APPEAL_UPHELD, 0), PARAMS)[1].startswith("REFUSED")))
    out.append(("an unknown class is refused", _raises(lambda: forwarding_class(p0, "VIP", 0))))

    res = exhaustive_invariants(5)
    out.append((f"all {res['nodes']} transitions over every event sequence up to length 5 keep standing, protections and assistance", res["violations"] == []))
    out.append(("the enumeration reached active, stayed, and warned states", ("WARNED", True, False) in res["states_seen"] and any(s[2] for s in res["states_seen"]) and ("NONE", False, False) in res["states_seen"]))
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
    res = exhaustive_invariants(5)
    print(f"EXHAUSTIVE: {res['nodes']} transitions, {len(res['violations'])} invariant violations, {len(res['states_seen'])} distinct states seen")
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    if failed:
        print("failed: " + "; ".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
